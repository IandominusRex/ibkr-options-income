"""The post-close brief, and the call path an amendment shares (Mastermind B2 Task 9; spec
§9.1-9.4; plan R-C1 to R-C3).

One slim ``claude -p`` call from ``mastermind.workdir``, outside the repo, and no other model:
one retry after a timeout, a CLI error or a bad envelope, none after a usage limit except one call
on ``mastermind.degrade_model`` when it is set. The reply is validated section by section and
stored in ``data/mastermind.db`` with its stamp. A missing, failed or unreadable reply stores no
item: the deterministic system runs unchanged, and the day is recorded with its cause.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.claude.cli import CliResult, is_usage_limit, run_claude
from src.common.config import get_config
from src.common.fact_types import Fact, tokens
from src.common.grounding import ground_text
from src.common.market_hours import is_trading_day, next_session, previous_session
from src.mastermind import context, governor, prompts, questions
from src.mastermind.context import BriefInputs
from src.mastermind.plan import (
    Validated,
    validate_falsifiers,
    validate_hedge,
    validate_items,
    validate_probabilities,
    validate_views,
)
from src.mastermind.store import (
    MmBriefRow,
    MmHpLetterRow,
    MmPlanItemRow,
    MmProbabilityRow,
    MmStanceRow,
    MmViewRow,
    mastermind_session,
)

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_RETRYABLE = ("timeout", "cli_error", "bad_envelope")
_REGIME_READS = ("normal", "cautious", "stressed", "crisis")
BLOCKED_MENU = ("sent", "deterministic")
REPAIR_MENU = ("take", "skip")
_MAX_STORED_LOTS = 2**31 - 1  # a count past SQLite's integers would lose the whole plan


class FactBuildTimeout(Exception):
    """The fact build did not finish inside ``mastermind.fact_build_timeout_seconds``."""


def build_with_deadline[T](fn: Callable[[], T], seconds: float) -> T:
    """Run *fn* in a daemon thread and return its result, or raise ``FactBuildTimeout`` once
    *seconds* have passed (an exception *fn* raised is re-raised here). A build that hangs on a
    slow read used to hold the run ``running`` until the launcher killed it, leaving no trace of
    the phase it was in (week review MM-3); the thread is a daemon, so a hung build never keeps
    the one-shot process alive."""
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # handed to the caller's thread
            box["error"] = exc

    worker = threading.Thread(target=target, name="mastermind-facts", daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise FactBuildTimeout(f"the fact build took more than {seconds:g} s")
    if "error" in box:
        raise box["error"]
    value: T = box["value"]
    return value


def build_inputs_logged(run_id: int, kind: str, build: Callable[[], BriefInputs]) -> BriefInputs:
    """The call's inputs, built under the deadline, with the phase line (``facts built``)."""
    started = time.monotonic()
    inputs = build_with_deadline(build, get_config().mastermind.fact_build_timeout_seconds)
    governor.phase(
        run_id,
        kind,
        f"facts built ({len(inputs.facts.facts)} facts, {time.monotonic() - started:.1f} s)",
    )
    return inputs


@dataclass(frozen=True, slots=True)
class Attempt:
    number: int  # 1 or 2
    model: str
    result: CliResult
    cause: str | None  # None: a reply object was read
    reply: dict[str, Any] | None


def parse_reply(text: str) -> dict[str, Any] | None:
    """The reply's JSON object: the whole text, else its first ``{`` to its last ``}``."""
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if not 0 <= start < end:
            return None
        try:
            value = json.loads(text[start : end + 1])
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def _cause(result: CliResult, reply: dict[str, Any] | None) -> str | None:
    if result.error is None:
        return None if reply is not None else "parse"
    return "usage_limit" if is_usage_limit(result.raw) else result.error


def call_model(prompt: str, *, kind: str, calls: int) -> list[Attempt]:
    """Send *prompt*, at most ``min(calls, 1 + brief_retries)`` times (R-C2). One attempt per
    call made, the last one deciding the outcome."""
    cfg = get_config()
    mm = cfg.mastermind
    model = mm.model
    out: list[Attempt] = []
    for number in range(1, min(calls, 1 + mm.brief_retries) + 1):
        result = asyncio.run(
            run_claude(
                prompt,
                cli_command=cfg.claude.cli_command,
                model=model,
                effort=mm.effort,
                timeout_seconds=mm.timeout_seconds,
                cwd=cfg.mastermind_workdir(),
                disallowed_tools=cfg.claude.disallowed_tools,
                slim=cfg.claude.slim_context,
                usage_kind=f"mastermind_{kind}",
            )
        )
        reply = parse_reply(result.text) if result.text is not None else None
        cause = _cause(result, reply)
        out.append(Attempt(number, model, result, cause, reply))
        if cause == "usage_limit" and mm.degrade_model and model != mm.degrade_model:
            model = mm.degrade_model  # another model's own limit: a separate window
        elif cause not in _RETRYABLE:
            break
    return out


def oversize(prompt: str) -> bool:
    """True when *prompt* is larger than ``mastermind.prompt_max_tokens``: it is not sent."""
    return tokens(prompt) > get_config().mastermind.prompt_max_tokens


def _naive_utc(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(tzinfo=None)


def _snapshot(facts: dict[str, Fact]) -> dict[str, list[Any]]:
    return {fid: [f.key, f.text, list(f.values), f.level] for fid, f in facts.items()}


def add_attempts(
    s: Session,
    run_id: int,
    kind: str,
    inputs: BriefInputs,
    prompt: str,
    attempts: Sequence[Attempt],
    now: datetime,
    *,
    names: Sequence[str] = (),
    trigger_ids: Sequence[int] = (),
) -> MmBriefRow | None:
    """One ``mm_briefs`` row per attempt, stamped (R-E5) and dated from the run's *now*. Returns
    the row whose reply was read (the only one not ``failed``), or None."""
    mm = get_config().mastermind
    stored: MmBriefRow | None = None
    for attempt in attempts:
        result = attempt.result
        row = MmBriefRow(
            run_id=run_id,
            kind=kind,
            day=inputs.plan_day,
            created_at=_naive_utc(now),
            attempt=attempt.number,
            backend="cli",
            model=attempt.model,
            effort=mm.effort,
            prompt_version=prompts.PROMPT_VERSION,
            prompt_hash=prompts.prompt_hash(),
            context_version=inputs.facts.context_version,
            latency_ms=result.latency_ms,
            cost_usd=result.cost_usd,
            error=attempt.cause,
            failed=attempt.cause is not None,
            prompt_text=prompt,
            raw_response=result.text if result.text is not None else result.raw or None,
            facts=_snapshot(inputs.facts.facts),
            names=list(names),
            trigger_ids=list(trigger_ids),
        )
        s.add(row)
        s.flush()
        if attempt.cause is None:
            stored = row
    return stored


def add_items(s: Session, row: MmBriefRow, validated: Validated, now: datetime) -> None:
    """The valid items under *row*, and the row's counts of what was dropped, by cause."""
    for item in validated.items:
        s.add(
            MmPlanItemRow(
                brief_id=row.id,
                day=row.day,
                symbol=item.symbol,
                stance=item.stance,
                max_new_lots=min(item.max_new_lots, _MAX_STORED_LOTS),
                until_day=item.until_day,
                until_event=item.until_event,
                reasons=list(item.reasons),
                falsifier=asdict(item.falsifier) if item.falsifier else None,
                note=item.note,
                created_at=_naive_utc(now),
            )
        )
    row.n_items = len(validated.items)
    counts = {
        **validated.dropped,
        "invalid_ids": validated.invalid_ids,
        "no_falsifier": validated.no_falsifier,
    }
    row.dropped = {**(row.dropped or {}), **{k: v for k, v in counts.items() if v}}


def _notes(raw: object, shown: dict[str, Fact]) -> tuple[list[str], int]:
    """The operator notes with every ungrounded sentence removed; the sentences removed."""
    kept: list[str] = []
    dropped = 0
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, str):
            grounded = ground_text(entry, (), shown)
            dropped += grounded.dropped
            if grounded.text:
                kept.append(grounded.text)
    return kept, dropped


def add_hedge(
    s: Session, row: MmBriefRow, inputs: BriefInputs, reply: dict[str, Any], *, amendment: bool
) -> None:
    """The reply's ``hedge`` object, validated against the menu the call was shown (spec §10.6,
    §10.7): the HP letter under *row* for the menu's send day and, in a brief, the C1 stance. An
    amendment stores a letter only when it names one with a shown reason (otherwise the brief's
    letter stands); a brief with no valid answer stores ``N`` and ``none``. Nothing here without a
    menu."""
    hp = inputs.hp
    if hp is None:
        return
    raw = reply.get("hedge")
    if amendment and not (isinstance(raw, Mapping) and "hp_letter" in raw):
        return
    answer = validate_hedge(
        raw, letters={i.letter for i in hp.menu.items}, shown=inputs.facts.facts
    )
    row.dropped = {**(row.dropped or {}), **answer.dropped}
    if amendment and not answer.reasons:
        return
    falsifier = asdict(answer.falsifier) if answer.falsifier else None
    s.add(
        MmHpLetterRow(
            brief_id=row.id,
            day=hp.menu.send_day,
            menu_id=hp.menu.id,
            letter=answer.hp_letter,
            reasons=list(answer.reasons),
            falsifier=falsifier,
        )
    )
    if not amendment:
        s.add(
            MmStanceRow(
                brief_id=row.id,
                day=row.day,
                stance=answer.stance,
                menu_id=hp.menu.id,
                letter=answer.stance_letter,
                reasons=list(answer.reasons),
                falsifier=falsifier,
            )
        )


def _add_plan(
    s: Session, row: MmBriefRow, inputs: BriefInputs, reply: dict[str, Any], now: datetime
) -> None:
    """Every section of a brief's reply, validated against what the call showed (spec §9.3,
    §8.6)."""
    shown = inputs.facts.facts
    falsifiers, bad_falsifiers = validate_falsifiers(reply.get("falsifiers"), shown)
    thesis = reply.get("thesis")
    grounded = ground_text(thesis if isinstance(thesis, str) else "", (), shown)
    opportunities, dropped_opportunities = _notes(reply.get("opportunities"), shown)
    avoids, dropped_avoids = _notes(reply.get("avoids"), shown)
    regime_read = reply.get("regime_read")
    would_ease = reply.get("would_ease")
    row.thesis = grounded.text
    row.regime_read = regime_read if regime_read in _REGIME_READS else None
    row.would_ease = would_ease if isinstance(would_ease, bool) else None
    row.falsifiers = [asdict(f) for f in falsifiers]
    row.notes = {"opportunities": opportunities, "avoids": avoids}
    counts = {
        "bad_falsifier": bad_falsifiers,
        "thesis_sentences": grounded.dropped,
        "notes": dropped_opportunities + dropped_avoids,
    }
    row.dropped = {k: v for k, v in counts.items() if v}
    add_items(
        s,
        row,
        validate_items(reply.get("names"), shown=shown, names=inputs.names, today=inputs.day),
        now,
    )

    blocked = validate_views(
        reply.get("blocked"), menus={ref: BLOCKED_MENU for ref in inputs.blocked}, shown=shown
    )
    repairs = validate_views(
        reply.get("repairs"), menus={ref: REPAIR_MENU for ref in inputs.repairs}, shown=shown
    )
    views = [
        *(("blocked", ref, inputs.blocked[ref].action_id, v) for ref, v in blocked.items()),
        *(("repair", ref, inputs.repairs[ref].proposal_id, v) for ref, v in repairs.items()),
    ]
    for kind, ref, ref_id, (pick, reasons) in views:
        s.add(
            MmViewRow(
                brief_id=row.id,
                day=inputs.day,
                kind=kind,
                ref=ref,
                ref_id=ref_id,
                pick=pick,
                reasons=list(reasons),
            )
        )
    add_hedge(s, row, inputs, reply, amendment=False)
    answers = validate_probabilities(reply.get("probabilities"), inputs.questions)
    for key, question in inputs.questions.items():
        s.add(
            MmProbabilityRow(
                brief_id=row.id,
                key=key,
                symbol=question.symbol,
                level=question.level,
                resolve_on=question.resolve_on,
                market_p=question.market_p,
                claude_p=answers.get(key),
            )
        )


def usable_plan_day(plan_day: date | None, today: date) -> date | None:
    """*plan_day* when a brief run on *today* (ET) may serve it, else None (a warning, never an
    error). It must be a trading session on or after today whose previous session is on or before
    today: today itself (a retry before the open) or the next session after today."""
    if plan_day is None:
        return None
    if is_trading_day(plan_day) and today <= plan_day and previous_session(plan_day) <= today:
        return plan_day
    log.warning(
        "brief: the plan day %s cannot be served from %s: planning the next session as usual",
        plan_day,
        today,
    )
    return None


def run_brief(now: datetime, plan_day: date | None = None) -> int:
    """One post-close brief at *now*, planning the next trading session. It first settles the
    probability questions due by today, whether or not it may call. Returns the run's id.

    *plan_day* is the session a launcher retry asked for (review C-1, 2026-12-23): a retry that
    starts after midnight ET would otherwise plan the session after the one it was asked to plan.
    It is used only when ``usable_plan_day`` accepts it; anything else plans as today.
    """
    at = now if now.tzinfo else now.replace(tzinfo=UTC)
    today = at.astimezone(_ET).date()
    plan_day = usable_plan_day(plan_day, today) or next_session(today)
    run_id = governor.open_run("brief", plan_day, at)
    try:
        questions.resolve(today)
    except Exception:  # the guardrail's record never stops a brief
        log.warning("brief: the due probability questions were not settled", exc_info=True)
    try:
        with mastermind_session() as s:
            calls = governor.calls_left("brief", plan_day, intraday=False, session=s)
        if not calls:
            governor.close_run(run_id, "missing", "budget")
            return run_id
        try:
            inputs = build_inputs_logged(
                run_id, "brief", lambda: context.build_inputs(at, plan_day=plan_day)
            )
        except FactBuildTimeout as exc:
            governor.close_run(run_id, "missing", "facts_timeout", str(exc))
            return run_id
        prompt = prompts.build_brief_prompt(inputs)
        if oversize(prompt):
            governor.close_run(run_id, "missing", "oversize", f"{tokens(prompt)} tokens")
            return run_id
        attempts = call_model(prompt, kind="brief", calls=calls)
        log_reply(run_id, "brief", prompt, attempts)
        with mastermind_session() as s:
            row = add_attempts(s, run_id, "brief", inputs, prompt, attempts, at)
            if row is not None:
                reply = attempts[-1].reply
                assert reply is not None  # the stored attempt read a reply object
                _add_plan(s, row, inputs, reply, at)
                log_validated(run_id, "brief", row)
        governor.phase(run_id, "brief", "stored")
        finish(run_id, attempts)
    except Exception:
        governor.close_run(run_id, "missing", "error")
        raise
    return run_id


def log_reply(run_id: int, kind: str, prompt: str, attempts: Sequence[Attempt]) -> None:
    """The ``prompt sent`` and ``reply`` phase lines of a call that was made."""
    governor.phase(run_id, kind, f"prompt sent ({tokens(prompt)} tokens)")
    last = attempts[-1]
    governor.phase(
        run_id,
        kind,
        f"reply ({last.cause or 'ok'}, {sum(a.result.latency_ms for a in attempts)} ms)",
    )


def log_validated(run_id: int, kind: str, row: MmBriefRow) -> None:
    """The ``validated`` phase line: the items kept and what was dropped, by cause."""
    governor.phase(
        run_id, kind, f"validated ({row.n_items or 0} items, dropped {dict(row.dropped or {})})"
    )


def finish(run_id: int, attempts: Sequence[Attempt]) -> None:
    """Close a run that called the model: ``ok``, or ``missing`` with the last attempt's cause."""
    cause = attempts[-1].cause
    status = "ok" if cause is None else "missing"
    governor.close_run(run_id, status, cause, f"{len(attempts)} call(s)")
