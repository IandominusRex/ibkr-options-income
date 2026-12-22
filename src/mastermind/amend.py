"""Amendments: the pre-open one the 08:45 check asks for and the intraday one a trigger causes
(Mastermind B2 Task 10; spec §9.1; plan R-C5 to R-C7).

An amendment is the brief's call path over the affected names only, answering with items: its
items supersede today's for those names and no others. A market-wide trigger (a regime change, a
breaker, an index shock) affects every name in today's plan; a name move affects its name. The
intraday poll reads the trigger table first and imports the prompt stack only when there is
something to do.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common import brief_view
from src.mastermind import governor, trading_read
from src.mastermind.store import MmBriefRow, mastermind_session
from src.mastermind.trading_read import TriggerView

_ET = ZoneInfo("America/New_York")
# A trigger about the market, not one name: its row names only its subject (an index, nothing for
# a breaker), and it affects every name in the day's plan.
MARKET_WIDE = ("regime", "breaker", "index_shock")


def consumed_trigger_ids(day: date) -> set[int]:
    """Every trigger id an amendment for *day* has taken up."""
    with mastermind_session() as s:
        taken = s.scalars(
            select(MmBriefRow.trigger_ids).where(MmBriefRow.kind == "amend", MmBriefRow.day == day)
        ).all()
    return {int(i) for ids in taken for i in ids or []}


def consumed_trigger_id(day: date) -> int:
    """The newest trigger id an amendment for *day* has taken up (0: none)."""
    return max(consumed_trigger_ids(day), default=0)


def affected(
    triggers: Sequence[TriggerView], planned: Sequence[str]
) -> tuple[list[str], dict[str, str]]:
    """The names *triggers* affect, in order, and each one's causes: every *planned* name for a
    market-wide trigger, its own names for a name move."""
    causes: dict[str, list[str]] = {}
    for trigger in triggers:
        for name in planned if trigger.kind in MARKET_WIDE else trigger.names:
            causes.setdefault(name, []).append(f"{trigger.kind}: {trigger.detail}")
    return list(causes), {name: "; ".join(why) for name, why in causes.items()}


def run_amendment(
    now: datetime,
    names: Sequence[str],
    causes: Mapping[str, str],
    *,
    intraday: bool,
    trigger_ids: Sequence[int] = (),
    answers_after: datetime | None = None,
) -> int:
    """One amendment of today's plan for *names*: its valid items are stored under an ``amend``
    row naming them and the triggers it took up. Returns the run's id.

    The ET day comes from *now*; the rows are stamped ``max(now, answers_after + 1 s)``, so an
    amendment is never dated before the newest trigger it answers (``plan_view.amended_since``
    needs ``created_at`` after the trigger's)."""
    from src.mastermind import brief, context, prompts
    from src.mastermind.plan import validate_items

    at = now if now.tzinfo else now.replace(tzinfo=UTC)
    day = at.astimezone(_ET).date()
    if answers_after is not None:
        after = answers_after if answers_after.tzinfo else answers_after.replace(tzinfo=UTC)
        at = max(at, after + timedelta(seconds=1))
    run_id = governor.open_run("amend", day, at)
    try:
        with mastermind_session() as s:
            calls = governor.calls_left("amend", day, intraday=intraday, session=s)
        if not calls:
            governor.close_run(run_id, "missing", "budget")
            return run_id
        try:
            inputs = brief.build_inputs_logged(
                run_id, "amend", lambda: context.build_amend_inputs(at, names)
            )
        except brief.FactBuildTimeout as exc:
            governor.close_run(run_id, "missing", "facts_timeout", str(exc))
            return run_id
        flagged = {name: causes.get(name, "flagged") for name in inputs.names}
        prompt = prompts.build_amend_prompt(inputs, flagged)
        if brief.oversize(prompt):
            governor.close_run(run_id, "missing", "oversize")
            return run_id
        attempts = brief.call_model(prompt, kind="amend", calls=calls)
        brief.log_reply(run_id, "amend", prompt, attempts)
        with mastermind_session() as s:
            row = brief.add_attempts(
                s,
                run_id,
                "amend",
                inputs,
                prompt,
                attempts,
                at,
                names=inputs.names,
                trigger_ids=trigger_ids,
            )
            if row is not None:
                reply = attempts[-1].reply
                assert reply is not None  # the stored attempt read a reply object
                validated = validate_items(
                    reply.get("names"),
                    shown=inputs.facts.facts,
                    names=inputs.names,
                    today=inputs.day,
                )
                brief.add_items(s, row, validated, at)
                brief.add_hedge(s, row, inputs, reply, amendment=True)
                brief.log_validated(run_id, "amend", row)
        governor.phase(run_id, "amend", "stored")
        brief.finish(run_id, attempts)
    except Exception:
        governor.close_run(run_id, "missing", "error")
        raise
    return run_id


def run_intraday(now: datetime) -> int:
    """The launcher's poll (R-C7): one amendment for the names today's new triggers affect. With
    no brief for today, a spent intraday budget, no new trigger, or none affecting a name, it
    writes nothing and returns 0. An ``index_shock`` trigger is ignored once an amendment has
    taken one up today.

    An amendment amends a brief (spec §9.1, §9.3): on a day with none the triggers stay
    unconsumed and no model is called, so an amendment alone never becomes the day's plan."""
    at = now if now.tzinfo else now.replace(tzinfo=UTC)
    day = at.astimezone(_ET).date()
    if not brief_view.has_brief(day):
        return 0
    # A spent budget opens no run and writes no row (week review MM-2): the check precedes
    # ``open_run``, or every poll of the rest of the day would add a "missing, budget" run.
    with mastermind_session() as s:
        if not governor.calls_left("amend", day, intraday=True, session=s):
            return 0
    consumed = consumed_trigger_ids(day)
    triggers = [t for t in trading_read.triggers_after(max(consumed, default=0)) if t.day == day]
    # One index shock starts one amendment an ET day (R-17): once an amendment has taken up an
    # ``index_shock`` trigger today, later ones are ignored (a name move still amends).
    if any(t.kind == "index_shock" for t in triggers) and any(
        kind == "index_shock" for kind in trading_read.trigger_kinds(consumed).values()
    ):
        triggers = [t for t in triggers if t.kind != "index_shock"]
    if not triggers:
        return 0
    names, causes = affected(triggers, brief_view.planned_names(day))
    if not names:
        return 0
    return run_amendment(
        at,
        names,
        causes,
        intraday=True,
        trigger_ids=[t.trigger_id for t in triggers],
        answers_after=max(t.created_at for t in triggers),
    )
