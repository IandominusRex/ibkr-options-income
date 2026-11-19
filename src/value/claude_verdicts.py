"""Accepting Claude's reads, and what they decide (spec §6.7, §8.2, §8.3, §8.5; Run 2 Track V).

``accept`` turns one ``AnalystResult`` into rows: per list, the verdict and the menu letter Claude
chose, the whole scenario menu Python built (every item's drivers and value), and the chosen
scenario's value (``claude_valuation.menu_fair_value``: Python's arithmetic, no cap); the prose;
the kill triggers with their thresholds bounded; and, for a review, the review state on the
re-evaluation. An X letter names no scenario: its value is Python's own baseline, and the verdict
still decides on it (operator ruling O-G2, 2026-11-20). Between filings a re-read may lower
Claude's value, never raise it: a letter whose value (X's is Python's) is higher on the same
accession is refused and the earlier letter kept, with this read's verdict.

``opinions`` reads the latest usable verdict per name and list and rebuilds the menu on
**tonight's** scorecard, so Claude's value moves only when the filed inputs or Python's own
bounds move. Rows written before ruleset v5 (``method == "drivers_v1"``) are kept apart and are no
opinion. An Ollama verdict is never an opinion. ``persist_effective`` writes ``value_effective``
every night. The breaker (spec §8.2) is read from the nightly runs' summaries and, once tripped,
stays tripped until the operator resets it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.config import ValueCfg, ValueRulesCfg
from src.common.value_ai_types import AnalystResult, FilingSection, KillTrigger
from src.common.value_types import ValueFinancials
from src.value import grounding, kill_triggers
from src.value.claude_valuation import ClaudeValue, Menu, build_menu, menu_fair_value
from src.value.effective import ClaudeOpinion, Effective, effective
from src.value.schemas import LISTS, ValueScorecard
from src.value.store import (
    ValueClaudeFactRow,
    ValueClaudeNoteRow,
    ValueClaudeReadRow,
    ValueClaudeStateRow,
    ValueClaudeVerdictRow,
    ValueEffectiveRow,
    ValueKillTriggerRow,
    ValueReevaluationRow,
    ValueRunRow,
)

BREAKER_KEY = "breaker"
METHOD = "menu_v1"  # ``value_claude_verdicts.method`` from ruleset v5; earlier rows are drivers_v1
EXTREME = ("A", "E")  # the letters the breaker watches


@dataclass(slots=True)
class Accepted:
    verdicts: int = 0
    refused: list[str] | None = None  # lists whose verdict was not stored, and why
    kept_earlier: int = 0  # raised between filings: the earlier drivers stand
    triggers: int = 0
    review_state: str | None = None
    facts: int = 0  # grounded facts stored
    dropped: int = 0  # facts that failed grounding (stored, marked ungrounded)


def _latest_verdict(vs: Session, symbol: str, list_name: str) -> ValueClaudeVerdictRow | None:
    return vs.scalars(
        select(ValueClaudeVerdictRow)
        .where(
            ValueClaudeVerdictRow.symbol == symbol,
            ValueClaudeVerdictRow.list_name == list_name,
            ValueClaudeVerdictRow.superseded.is_(False),
            ValueClaudeVerdictRow.backend == "cli",
        )
        .order_by(ValueClaudeVerdictRow.id.desc())
        .limit(1)
    ).first()


def _menu_record(menu: Menu | None, python_fair_value: float | None, reasons: list[str]) -> str:
    """The menu as stored: every item's drivers, Python's value (None where dropped, with why),
    the baseline X stands for, and Claude's reasons (recorded, never checked)."""
    items = (
        [
            {
                "letter": i.letter,
                "value": i.value,
                "dropped": i.dropped,
                "drivers": {k: v for k, v in i.drivers.model_dump().items() if v is not None},
            }
            for i in menu.items
        ]
        if menu is not None
        else []
    )
    return json.dumps(
        {"items": items, "python_fair_value": python_fair_value, "reasons": reasons},
        sort_keys=True,
    )


def bounded_trigger(t: KillTrigger, rules: ValueRulesCfg) -> KillTrigger | None:
    """A trigger with its threshold moved into the menu's range; None when a numeric predicate
    came without a threshold. The fact-based kinds carry none."""
    bound = rules.claude.kill_bounds.get(t.kind)
    if bound is None:
        return KillTrigger(kind=t.kind, threshold=None)
    if t.threshold is None:
        return None
    lo, hi = bound
    return KillTrigger(kind=t.kind, threshold=min(max(t.threshold, lo), hi))


def accept(
    vs: Session,
    read: ValueClaudeReadRow,
    result: AnalystResult,
    card: ValueScorecard,
    cfg: ValueCfg,
    *,
    now: datetime,
    sections: list[FilingSection] | None = None,
    financials: ValueFinancials | None = None,
) -> Accepted:
    """Store one read's outcome. The read row records the call either way; a reply that is None
    (a failure, a malformed reply) stores nothing else: no notes, never a guess. A filing read's
    facts are checked against *sections* (and *financials* for XBRL items) by ``grounding``."""
    call = result.call
    read.read_at, read.model, read.backend = now, call.model, call.backend
    read.latency_ms, read.cost_usd, read.error = call.latency_ms, call.cost_usd, call.error
    read.prompt_version, read.prompt, read.raw = call.prompt_version, call.prompt, call.raw
    read.status = "done" if result.reply is not None else "failed"
    out = Accepted(refused=[])
    reply = result.reply
    if reply is None:
        return out
    rules = cfg.rules
    accn = card.fingerprint.latest_accn
    for call_list in reply.lists:
        if call_list.list_name not in card.lists:
            out.refused = [*(out.refused or []), f"{call_list.list_name}: not on this list"]
            continue
        # The letter picks one of the scenarios Python built: its drivers and value are Python's,
        # never Claude's. X (or a letter whose scenario Python dropped) has no value.
        menu = build_menu(card, call_list.list_name, rules)
        value = menu_fair_value(card, call_list.list_name, call_list.letter, rules, menu=menu)
        letter: str = call_list.letter
        prev = (
            _latest_verdict(vs, read.symbol, call_list.list_name) if call.backend == "cli" else None
        )
        notes: list[str] = []
        before = (
            menu_fair_value(card, call_list.list_name, prev.letter, rules, menu=menu)
            if prev is not None and prev.method == METHOD and prev.letter and prev.accn == accn
            else None
        )
        if before is not None and before.fair_value is not None:
            if value.fair_value is None:
                # between filings a re-read that names a scenario Python dropped (X is never here:
                # its value is Python's own) never wipes out the earlier usable opinion: it stands
                out.refused = [
                    *(out.refused or []),
                    f"{call_list.list_name}: no usable scenario on the same filing; the earlier "
                    "one stands",
                ]
                out.kept_earlier += 1
                continue
            if value.fair_value > before.fair_value:
                value, letter = before, before.letter  # between filings: lower, never raise
                notes.append("raised between filings: the earlier scenario stands")
                out.kept_earlier += 1
        if prev is not None:
            prev.superseded = True
        vs.add(
            ValueClaudeVerdictRow(
                read_id=read.id,
                symbol=read.symbol,
                list_name=call_list.list_name,
                verdict=call_list.verdict,
                why=call_list.why,
                drivers_json=value.drivers.model_dump_json(),
                clamps_json=json.dumps(notes),
                fair_value=value.fair_value,
                uncapped=None,
                python_fair_value=value.python_fair_value,
                clamp_bound=False,
                unreliable=value.unreliable,
                accn=accn,
                fingerprint_key=card.fingerprint.key(),
                backend=call.backend,
                created_at=now,
                method=METHOD,
                letter=letter,
                menu_json=_menu_record(menu, value.python_fair_value, call_list.reasons),
            )
        )
        out.verdicts += 1
    for fact in reply.facts:
        ok, why = grounding.check_fact(fact, sections or [], financials)
        vs.add(
            ValueClaudeFactRow(
                read_id=read.id,
                symbol=read.symbol,
                accn=fact.accn,
                kind=fact.kind,
                value=fact.value,
                unit=fact.unit,
                quote=fact.quote,
                item=fact.item,
                grounded=ok and call.backend == "cli",
                why=why or ("" if call.backend == "cli" else "an Ollama reply is never grounded"),
                created_at=now,
            )
        )
        if ok and call.backend == "cli":
            out.facts += 1
        else:
            out.dropped += 1
    if read.kind == "filing":
        vs.flush()
        return out
    vs.add(
        ValueClaudeNoteRow(
            read_id=read.id,
            symbol=read.symbol,
            profile=reply.profile,
            why_cheap=reply.why_cheap,
            thesis=reply.thesis,
            bear_case=reply.bear_case,
            review_state=reply.review_state,
            review_why=reply.review_why,
            backend=call.backend,
            created_at=now,
        )
    )
    if reply.kill_triggers and call.backend == "cli":
        for old in vs.scalars(
            select(ValueKillTriggerRow).where(
                ValueKillTriggerRow.symbol == read.symbol, ValueKillTriggerRow.active.is_(True)
            )
        ):
            old.active = False  # a new set replaces the old one
        for t in reply.kill_triggers[: rules.claude.max_kill_triggers]:
            kept = bounded_trigger(t, rules)
            if kept is None:
                continue
            vs.add(
                ValueKillTriggerRow(
                    read_id=read.id,
                    symbol=read.symbol,
                    kind=kept.kind,
                    threshold=kept.threshold,
                    chosen_at=now,
                )
            )
            out.triggers += 1
    if reply.review_state is not None and read.reevaluation_id is not None:
        reeval = vs.get(ValueReevaluationRow, read.reevaluation_id)
        if reeval is not None and call.backend == "cli":
            reeval.review_state = reply.review_state
            out.review_state = reply.review_state
    vs.flush()
    return out


def opinions(
    vs: Session, cards: list[ValueScorecard], rules: ValueRulesCfg
) -> dict[tuple[str, str], tuple[ClaudeOpinion, ClaudeValue]]:
    """Every name's latest CLI menu verdict per list, its fair value rebuilt from the stored
    letter on tonight's scorecard (X: Python's own baseline value, so the verdict still decides).
    Ignores the breaker and the live switch: callers decide whether an opinion applies
    (``applies``)."""
    by_symbol = {c.symbol: c for c in cards}
    out: dict[tuple[str, str], tuple[ClaudeOpinion, ClaudeValue]] = {}
    rows = vs.scalars(
        select(ValueClaudeVerdictRow)
        .where(
            ValueClaudeVerdictRow.superseded.is_(False),
            ValueClaudeVerdictRow.backend == "cli",
            ValueClaudeVerdictRow.symbol.in_(list(by_symbol)),
        )
        .order_by(ValueClaudeVerdictRow.id)  # the newest row for a pair wins, deterministically
    )
    for row in rows:
        if row.method != METHOD:
            continue  # a drivers_v1 row (before ruleset v5) is kept apart: no opinion
        value = menu_fair_value(by_symbol[row.symbol], row.list_name, row.letter or "X", rules)
        out[(row.symbol, row.list_name)] = (
            ClaudeOpinion(row.verdict, value.fair_value, row.id),
            value,
        )
    return out


def breaker_state(vs: Session) -> dict[str, Any]:
    row = vs.get(ValueClaudeStateRow, BREAKER_KEY)
    return {"tripped": False} if row is None else json.loads(row.value)


def set_breaker(vs: Session, state: dict[str, Any], now: datetime) -> None:
    row = vs.get(ValueClaudeStateRow, BREAKER_KEY)
    blob = json.dumps(state, sort_keys=True)
    if row is None:
        vs.add(ValueClaudeStateRow(key=BREAKER_KEY, value=blob, updated_at=now))
    else:
        row.value, row.updated_at = blob, now


def applies(vs: Session, cfg: ValueCfg, *, is_live: bool) -> bool:
    """Whether Claude's verdict decides what Stage 3 acts on: paper, or live with
    ``apply_live`` on, and the breaker not tripped (spec §8.2)."""
    if is_live and not cfg.claude.apply_live:
        return False
    return not breaker_state(vs).get("tripped", False)


def night_counts(
    cards: list[ValueScorecard],
    tags: dict[str, str],
    ops: dict[tuple[str, str], tuple[ClaudeOpinion, ClaudeValue]],
    review_above_pct: float,
) -> dict[str, Any]:
    """Tonight's breaker inputs over the trading universe: Claude-decided READYs (opinions
    applied), the baseline's READYs, the menu letters Claude has chosen (X included) and how many
    are extreme (A or E), plus the names behind the READY count (the ``min_ready`` guard counts
    names, not name-nights). A ``drivers_v1`` row is no opinion, so it counts toward nothing."""
    out: dict[str, Any] = {"ready": 0, "baseline_ready": 0, "letters": 0, "extreme": 0}
    ready_names: set[str] = set()
    for card in cards:
        if tags.get(card.symbol) != "trading":
            continue
        for name in LISTS:
            if card.verdict_for(name) == "READY":
                out["baseline_ready"] += 1
            found = ops.get((card.symbol, name))
            if found is None:
                continue
            opinion, value = found
            out["letters"] += 1
            out["extreme"] += int(value.letter in EXTREME)
            eff = effective(card, name, opinion, review_above_pct=review_above_pct)
            if eff.decided_by == "claude" and eff.verdict == "READY":
                out["ready"] += 1
                ready_names.add(card.symbol)
    out["ready_names"] = sorted(ready_names)
    return out


def _since(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        at = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return at.replace(tzinfo=None)


def check_breaker(vs: Session, cfg: ValueCfg, tonight: dict[str, Any], now: datetime) -> bool:
    """Trip the breaker when the last ``sessions`` nights (tonight included) breach either
    leg: Claude's READYs against the baseline's, or its extreme letters' share of the letters. Returns whether it is tripped after tonight. Never resets itself. Once the operator
    has reset it, only nightly runs started after the reset count, so the window that tripped it
    cannot trip it again. The ``min_ready`` guard counts distinct READY names over the window;
    the multiple compares the READY counts as they are."""
    state = breaker_state(vs)
    if state.get("tripped"):
        return True
    b = cfg.claude.breaker
    keys = ("ready", "baseline_ready", "letters", "extreme")
    totals = {k: int(tonight.get(k, 0)) for k in keys}
    names: set[str] = set(tonight.get("ready_names", ()))
    legacy = 0 if "ready_names" in tonight else totals["ready"]  # a night with no names
    query = select(ValueRunRow).where(ValueRunRow.kind == "nightly")
    reset_at = _since(state.get("reset_at"))
    if reset_at is not None:
        query = query.where(ValueRunRow.started_at > reset_at)
    for run in vs.scalars(query.order_by(ValueRunRow.as_of.desc()).limit(b.sessions - 1)):
        night = json.loads(run.summary_json or "{}").get("claude", {})
        for key in keys:
            totals[key] += int(night.get(key, 0))
        if "ready_names" in night:
            names.update(night["ready_names"])
        else:
            legacy += int(night.get("ready", 0))
    distinct_ready = len(names) + legacy
    reason = None
    if (
        distinct_ready >= b.min_ready
        and totals["ready"] > b.ready_multiple * totals["baseline_ready"]
    ):
        reason = (
            f"Claude READY {totals['ready']} > {b.ready_multiple:g} x the baseline's "
            f"{totals['baseline_ready']} over {b.sessions} sessions"
        )
    elif (
        totals["letters"] >= b.min_values
        and totals["extreme"] / totals["letters"] > b.extreme_share_max + 1e-9
    ):
        reason = (
            f"extreme letters (A or E) are {totals['extreme']} of {totals['letters']} "
            f"(> {b.extreme_share_max * 100:g}%) over {b.sessions} sessions"
        )
    if reason is None:
        return False
    set_breaker(vs, {"tripped": True, "since": now.isoformat(), "reason": reason}, now)
    return True


def reset_breaker(vs: Session, now: datetime) -> None:
    set_breaker(vs, {"tripped": False, "reset_at": now.isoformat()}, now)


def persist_effective(
    vs: Session,
    cards: list[ValueScorecard],
    ops: dict[tuple[str, str], tuple[ClaudeOpinion, ClaudeValue]],
    *,
    applied: bool,
    as_of: date,
    now: datetime,
    review_above_pct: float,
) -> dict[tuple[str, str], Effective]:
    """Write ``value_effective`` for every scored name and list; returns it. With *applied*
    False every list keeps Python's baseline (breaker tripped, or live with apply_live off)."""
    out: dict[tuple[str, str], Effective] = {}
    for card in cards:
        for name in LISTS:
            found = ops.get((card.symbol, name)) if applied else None
            eff = effective(
                card, name, found[0] if found else None, review_above_pct=review_above_pct
            )
            out[(card.symbol, name)] = eff
            row = vs.get(ValueEffectiveRow, (card.symbol, name))
            values = dict(
                as_of=as_of,
                verdict=eff.verdict,
                decided_by=eff.decided_by,
                python_verdict=eff.python_verdict,
                claude_verdict=eff.claude_verdict,
                verdict_id=eff.verdict_id,
                fair_value=eff.fair_value,
                entry_ceiling=eff.entry_ceiling,
                margin_of_safety=eff.margin_of_safety,
                mos_review=eff.mos_review,
                updated_at=now,
            )
            if row is None:
                vs.add(ValueEffectiveRow(symbol=card.symbol, list_name=name, **values))
            else:
                for key, value in values.items():
                    setattr(row, key, value)
    return out


def update_kill_triggers(
    vs: Session, cards: list[ValueScorecard], cfg: ValueCfg, as_of: date
) -> dict[str, list[str]]:
    """Evaluate every active kill trigger on tonight's scorecard (spec §8.4) and record the
    result on its row. Returns, per name, the lines of the triggers that are near or fired:
    trigger 6's input for tonight's re-evaluations (spec §7.1)."""
    by_symbol = {c.symbol: c for c in cards}
    out: dict[str, list[str]] = {}
    rows = vs.scalars(
        select(ValueKillTriggerRow).where(
            ValueKillTriggerRow.active.is_(True),
            ValueKillTriggerRow.symbol.in_(list(by_symbol)),
        )
    ).all()
    for t in rows:
        facts = set(
            vs.scalars(
                select(ValueClaudeFactRow.kind).where(
                    ValueClaudeFactRow.symbol == t.symbol,
                    ValueClaudeFactRow.grounded.is_(True),
                    ValueClaudeFactRow.created_at >= t.chosen_at,
                )
            )
        )
        c = kill_triggers.check(
            t.kind,
            t.threshold,
            by_symbol[t.symbol],
            near_pct=cfg.rules.claude.kill_near_pct,
            facts_since=facts,
        )
        t.last_state, t.last_actual, t.last_checked = c.state, c.actual, as_of
        if c.state == "fired" and t.fired_on is None:
            t.fired_on = as_of
        if c.state in ("near", "fired"):
            out.setdefault(t.symbol, []).append(c.line())
    return out
