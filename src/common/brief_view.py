"""Everyone else's read-only window onto the Mastermind (Mastermind B2 Task 5; spec §12, R-B8).

``data/mastermind.db`` opened ``mode=ro`` with plain SQL, the ``plan_view`` pattern; imports only
the standard library and ``src.common.config``. It serves the episode recorder, the API, the
reviewer's plan block, the ``plan_cap`` lever's measurement window and the reports: briefs, plan
items with their text, Claude's views, the guardrail's questions, the paper put budget letters,
the hedge stances and why a run produced nothing. The trading path (engine, execution,
strategies, the hedge package) never names this module (a fence test): it reads ``plan_view``.

Whatever Claude wrote is read only from a row written by the Claude CLI (``backend = 'cli'``)
that did not fail. ``day`` is always an ET session. Timestamps come back as aware UTC. Nothing
here raises: a missing or unreadable file reads as the empty value.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_STANCES = ("add", "hold", "no_adds", "reduce")
_UNREADABLE = "brief_view: mastermind.db unreadable"
# plan day ?'s CLI briefs that did not fail (an amendment is not a brief)
_PLAN_BRIEFS = "FROM mm_briefs WHERE kind = 'brief' AND day = ? AND backend = 'cli' AND failed = 0"
_STAMP_COLUMNS = (  # the order ``_to_stamp`` reads
    "id, kind, day, created_at, model, effort, prompt_version, prompt_hash, context_version, "
    "backend, failed, error"
)


@dataclass(frozen=True, slots=True)
class BriefStamp:
    """One brief or amendment call's identity and measurement stamp. ``day`` is its plan day."""

    brief_id: int
    kind: str  # brief | amend
    day: date
    created_at: datetime
    model: str
    effort: str
    prompt_version: str
    prompt_hash: str
    context_version: str
    backend: str
    failed: bool
    error: str | None


@dataclass(frozen=True, slots=True)
class PlanItemView:
    """One name's item as stored: the lots are Claude's count, not clamped (``plan_view`` clamps
    for the trading path); ``falsifier`` is the stored mapping."""

    symbol: str
    stance: str
    max_new_lots: int
    until_day: date | None
    until_event: str | None
    reasons: tuple[str, ...]
    falsifier: dict[str, Any] | None
    note: str
    brief_id: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class FalsifierView:
    """One stored falsifier of a plan day: the thesis's (``symbol`` None) or a name item's, with
    the key of the level fact it cites in the brief row that stored it (whose level it is)."""

    symbol: str | None
    fact: str  # the fact id the brief showed (positional: it means nothing outside that call)
    key: str  # that fact's semantic key
    direction: str  # above | below
    level: float
    brief_id: int


@dataclass(frozen=True, slots=True)
class QuestionView:
    brief_id: int
    key: str
    symbol: str
    level: float
    resolve_on: date
    market_p: float
    claude_p: float | None
    outcome: int | None  # 1: the close was at or above the level
    resolved_at: datetime | None


@dataclass(frozen=True, slots=True)
class HpLetterView:
    brief_id: int
    day: date
    menu_id: int
    letter: str
    reasons: tuple[str, ...]
    falsifier: dict[str, Any] | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StanceView:
    brief_id: int
    day: date
    stance: str
    menu_id: int | None
    letter: str
    reasons: tuple[str, ...]
    falsifier: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class CheckView:
    """One 08:45 check as stored: the flags (``{symbol, cause, detail}``), every falsifier's
    state (``{fact, state}``: ``fact`` is the brief's positional id) and what could not be read."""

    day: date
    created_at: datetime
    flags: tuple[dict[str, Any], ...]
    falsifiers: tuple[dict[str, Any], ...]
    unmeasured: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RunView:
    kind: str  # brief | check | amend
    day: date
    status: str  # ok | missing | running
    cause: str | None
    started_at: datetime | None = None  # aware UTC; only ``latest_run`` fills the times
    finished_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class HealthView:
    """How one plan day's Mastermind runs stand, for the EOD message's one health line (week
    review Task 21). ``brief`` and ``check`` are the kind's run status (``ok``, ``missing``,
    ``running``) or None for no run; ``brief_cause`` is a missing brief's cause."""

    brief: str | None
    brief_cause: str | None
    late: bool  # the brief's ``ok`` run finished at or after 07:00 ET on the plan day (R-16)
    check: str | None
    amendments: int  # the CLI amendments of the day that did not fail
    amend_cost_usd: float | None  # their summed cost; None when none was measured
    items: int  # the names with an item in the day's plan (``planned_names``)
    grounding_removed: int  # sentences and ids the grounding check removed (see ``health``)


@dataclass(frozen=True, slots=True)
class PlanStat:
    """One plan day's CLI briefs and amendments that did not fail, summed (week review Task 24).

    ``items`` is the brief's own item count (an amendment amends them), ``dropped`` the items and
    sentences the validation and the grounding check removed, by reason, ``no_falsifier`` the items
    kept without a checkable falsifier (stored among the drops, not a drop). ``cost_usd`` and
    ``latency_ms`` are summed over the rows that measured one (None when none did).
    """

    day: date
    items: int
    dropped: dict[str, int]
    no_falsifier: int
    cost_usd: float | None
    latency_ms: int | None


@dataclass(frozen=True, slots=True)
class FlagView:
    """One plan day's 08:45 check as the weekly report reads it: how many flags it raised, by
    cause (``falsifier``, ``print``, ``earnings``, ``gap``), how many of the plan's falsifiers it
    found ``fired``, ``held`` and what it could not read (``premarket``, ``news``)."""

    day: date
    flags: int
    by_cause: dict[str, int]
    fired: int
    held: int
    unmeasured: tuple[str, ...]


_LATE_AFTER = time(7, 0)  # ET on the plan day: the brief that lands after it is late (R-16)
# The ``dropped`` counts of a brief or amendment row that are the grounding check's removals: an
# item dropped for an ungrounded note, a cited id the call did not show, a thesis sentence and
# operator notes it removed.
_GROUNDING_KEYS = ("ungrounded", "invalid_ids", "thesis_sentences", "notes")
GROUNDING_KEYS = _GROUNDING_KEYS  # the weekly issues report reads the same keys

# The brief's positional fact ids and menu refs, which mean nothing outside the call that wrote them.
_BRIEF_IDS = re.compile(r"\b(?:BK|MK|EV|NM|TR|BL|RP|PQ)\d+\b")


def strip_brief_ids(text: str) -> str:
    """*text* with each positional id of a brief (``NM4``, ``EV2``) replaced by ``[ref]``."""
    return _BRIEF_IDS.sub("[ref]", text)


def _path() -> Path:
    url = get_config().mastermind_db_url_abs()
    return Path(url[len("sqlite:///") :] if url.startswith("sqlite:///") else url)


def _rows(sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    """The query's rows on a read-only connection; no file reads as no rows. Raises on an
    unreadable file: every caller catches it and returns its empty value."""
    path = _path()
    if not path.exists():
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _utc(raw: object) -> datetime:
    at = datetime.fromisoformat(str(raw))
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _day(raw: object) -> date:
    return date.fromisoformat(str(raw)[:10])


def _json(raw: object) -> Any:
    return json.loads(raw) if isinstance(raw, str) and raw else None


def _ids(raw: object) -> tuple[str, ...]:
    items = _json(raw)
    return tuple(str(x) for x in items) if isinstance(items, list) else ()


def _mapping(raw: object) -> dict[str, Any] | None:
    value = _json(raw)
    return value if isinstance(value, dict) else None


def latest_window() -> dict[str, str] | None:
    """The measurement window of the newest brief: ``{model, effort, prompt_hash,
    context_version}`` of the newest CLI brief that did not fail (an amendment is not a brief),
    or None."""
    try:
        rows = _rows(
            "SELECT model, effort, prompt_hash, context_version FROM mm_briefs "
            "WHERE kind = 'brief' AND backend = 'cli' AND failed = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1"
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None
    if not rows:
        return None
    model, effort, prompt_hash, context_version = (str(x) for x in rows[0])
    return {
        "model": model,
        "effort": effort,
        "prompt_hash": prompt_hash,
        "context_version": context_version,
    }


def day_state(day: date) -> tuple[str, str | None]:
    """``("plan", None)`` when a CLI brief or amendment for *day* that did not fail stored items,
    else ``("missing", cause)``: the cause of the day's newest brief run, or ``no_plan``."""
    iso = day.isoformat()
    try:
        if _rows(
            "SELECT 1 FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
            "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0 LIMIT 1",
            (iso, iso),
        ):
            return "plan", None
        runs_ = _rows(
            "SELECT cause FROM mm_runs WHERE kind = 'brief' AND day = ? "
            "ORDER BY started_at DESC, id DESC LIMIT 1",
            (iso,),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return "missing", "no_plan"
    cause = runs_[0][0] if runs_ else None
    return "missing", str(cause) if cause else "no_plan"


def plan_items(day: date, names: Iterable[str]) -> list[PlanItemView]:
    """*day*'s plan items for *names*, the newest per symbol (an amendment supersedes the brief),
    ordered by symbol. The rows ``plan_view`` reads: CLI, not failed, a known stance and a plain
    count."""
    wanted = {n.upper() for n in names if n}
    if not wanted:
        return []
    iso = day.isoformat()
    try:
        rows = _rows(
            "SELECT i.symbol, i.stance, i.max_new_lots, i.until_day, i.until_event, i.reasons, "
            "i.falsifier, i.note, i.brief_id, i.created_at "
            "FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
            "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0 "
            "ORDER BY b.created_at, b.id, i.id",
            (iso, iso),
        )
        out: dict[str, PlanItemView] = {}
        for sym, stance, lots, until, event, reasons, falsifier, note, brief_id, at in rows:
            symbol = str(sym).upper()
            if symbol not in wanted or stance not in _STANCES:
                continue
            if not isinstance(lots, int) or lots < 0:
                continue
            out[symbol] = PlanItemView(  # later rows win
                symbol=symbol,
                stance=str(stance),
                max_new_lots=lots,
                until_day=_day(until) if until else None,
                until_event=str(event) if event else None,
                reasons=_ids(reasons),
                falsifier=_mapping(falsifier),
                note=str(note or ""),
                brief_id=int(brief_id),
                created_at=_utc(at),
            )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []
    return [out[s] for s in sorted(out)]


def planned_names(day: date) -> list[str]:
    """The names with an item in plan day *day*'s plan (the rows ``plan_items`` reads), sorted:
    the names a market-wide trigger affects."""
    iso = day.isoformat()
    try:
        rows = _rows(
            "SELECT i.symbol, i.stance, i.max_new_lots "
            "FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
            "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0",
            (iso, iso),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []
    return sorted(
        {
            str(symbol).upper()
            for symbol, stance, lots in rows
            if stance in _STANCES and isinstance(lots, int) and lots >= 0
        }
    )


def _to_stamp(row: tuple[Any, ...]) -> BriefStamp:
    """One ``mm_briefs`` row selected as ``_STAMP_COLUMNS``."""
    return BriefStamp(
        brief_id=int(row[0]),
        kind=str(row[1]),
        day=_day(row[2]),
        created_at=_utc(row[3]),
        model=str(row[4]),
        effort=str(row[5]),
        prompt_version=str(row[6]),
        prompt_hash=str(row[7]),
        context_version=str(row[8]),
        backend=str(row[9]),
        failed=bool(row[10]),
        error=str(row[11]) if row[11] else None,
    )


def _brief_after(day: date) -> BriefStamp | None:
    """The brief that viewed ET day *day*'s rows: a CLI brief, not failed, whose plan day follows
    *day*, written on *day* (ET: the post-close brief) or holding views of *day* (one that
    finished after midnight). Never a later day's brief standing in for one that failed."""
    iso = day.isoformat()
    rows = _rows(
        f"SELECT {_STAMP_COLUMNS} FROM mm_briefs "
        "WHERE kind = 'brief' AND backend = 'cli' AND failed = 0 AND day > ? "
        "ORDER BY day, created_at DESC, id DESC",
        (iso,),
    )
    if not rows:
        return None
    holders = {r[0] for r in _rows("SELECT brief_id FROM mm_views WHERE day = ?", (iso,))}
    for row in rows:
        brief_id, created = int(row[0]), _utc(row[3])
        if brief_id in holders or created.astimezone(_ET).date() == day:
            return _to_stamp(row)
    return None


def brief_by_id(brief_id: int) -> BriefStamp | None:
    """The stamp of the CLI brief or amendment *brief_id* that did not fail, or None."""
    try:
        rows = _rows(
            f"SELECT {_STAMP_COLUMNS} FROM mm_briefs "
            "WHERE id = ? AND backend = 'cli' AND failed = 0",
            (int(brief_id),),
        )
        return _to_stamp(rows[0]) if rows else None
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None


def brief_for_views(day: date) -> BriefStamp | None:
    """The brief whose plan day follows *day* (it holds Claude's views of *day*), or None."""
    try:
        return _brief_after(day)
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None


def views(day: date, kind: str) -> dict[str, tuple[str, tuple[str, ...], int]]:
    """Claude's views of ET day *day*'s menu of *kind* (``blocked`` or ``repair``):
    ``{ref: (pick, reasons, brief_id)}`` from the brief ``brief_for_views`` names; empty when
    there is none."""
    try:
        brief = _brief_after(day)
        if brief is None:
            return {}
        rows = _rows(
            "SELECT ref, pick, reasons FROM mm_views "
            "WHERE brief_id = ? AND day = ? AND kind = ? ORDER BY id",
            (brief.brief_id, day.isoformat(), kind),
        )
        return {str(ref): (str(pick), _ids(why), brief.brief_id) for ref, pick, why in rows}
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return {}


def view_picks(day: date, kind: str) -> dict[int, tuple[str, int]]:
    """:func:`views` keyed by the trading-database row each view is about (``ref_id``, a
    ``sizing_actions`` or ``repair_proposals`` id): ``{ref_id: (pick, brief_id)}``."""
    try:
        brief = _brief_after(day)
        if brief is None:
            return {}
        rows = _rows(
            "SELECT ref_id, pick FROM mm_views "
            "WHERE brief_id = ? AND day = ? AND kind = ? ORDER BY id",
            (brief.brief_id, day.isoformat(), kind),
        )
        return {int(ref_id): (str(pick), brief.brief_id) for ref_id, pick in rows}
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return {}


def plan_brief(day: date) -> BriefStamp | None:
    """The stamp of the newest CLI brief (not an amendment) for plan day *day* that did not fail,
    or None: the call whose thesis :func:`thesis` returns."""
    try:
        rows = _rows(
            f"SELECT {_STAMP_COLUMNS} FROM mm_briefs "
            "WHERE kind = 'brief' AND day = ? AND backend = 'cli' AND failed = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (day.isoformat(),),
        )
        return _to_stamp(rows[0]) if rows else None
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None


def brief_cost(brief_id: int) -> tuple[int | None, float | None] | None:
    """``(latency in ms, cost in USD)`` of CLI brief or amendment *brief_id* that did not fail
    (either may be None: it was not measured), or None when there is no such row."""
    try:
        rows = _rows(
            "SELECT latency_ms, cost_usd FROM mm_briefs "
            "WHERE id = ? AND backend = 'cli' AND failed = 0",
            (int(brief_id),),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None
    if not rows:
        return None
    latency, cost = rows[0]
    return (None if latency is None else int(latency)), (None if cost is None else float(cost))


def check(day: date) -> CheckView | None:
    """The newest 08:45 check recorded for plan day *day*, or None."""
    try:
        rows = _rows(
            "SELECT created_at, flags, falsifiers, unmeasured FROM mm_checks WHERE day = ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (day.isoformat(),),
        )
        if not rows:
            return None
        at, flags, states, unmeasured = rows[0]

        def entries(raw: object) -> tuple[dict[str, Any], ...]:
            found = _json(raw)
            return tuple(e for e in found if isinstance(e, dict)) if isinstance(found, list) else ()

        return CheckView(_day(day), _utc(at), entries(flags), entries(states), _ids(unmeasured))
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None


def day_states(days: Iterable[date]) -> list[tuple[date, str, str | None]]:
    """:func:`day_state` for each of *days*, in the order given: ``(day, state, cause)``."""
    return [(d, *day_state(d)) for d in days]


def has_brief(day: date) -> bool:
    """True when plan day *day* has a CLI brief that did not fail: what an intraday amendment
    amends. False, never raising, when the store cannot be read."""
    try:
        return bool(_rows(f"SELECT 1 {_PLAN_BRIEFS} LIMIT 1", (day.isoformat(),)))
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return False


def amend_budget_spent(day: date) -> bool:
    """True when plan day *day*'s amendment budget leaves an intraday amendment no call: the
    ``amend`` rows that carry trigger ids reach ``mastermind.intraday_amendments_per_day`` or all
    ``amend`` rows reach ``amendments_per_day`` (the governor's own rule, read here with plain
    SQL). The launcher stops polling on it. False, never raising, when the store cannot be read."""
    try:
        cfg = get_config().mastermind
        rows = _rows(
            "SELECT trigger_ids FROM mm_briefs WHERE kind = 'amend' AND day = ?", (day.isoformat(),)
        )
        caused = sum(1 for (raw,) in rows if _json(raw))
        return len(rows) >= cfg.amendments_per_day or caused >= cfg.intraday_amendments_per_day
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return False


def thesis(day: date) -> tuple[str, str | None, bool | None] | None:
    """``(thesis, regime read, would ease)`` of the newest CLI brief for plan day *day* that did
    not fail, or None."""
    try:
        rows = _rows(
            f"SELECT thesis, regime_read, would_ease {_PLAN_BRIEFS} "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (day.isoformat(),),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None
    if not rows:
        return None
    text, read, ease = rows[0]
    return str(text or ""), str(read) if read else None, None if ease is None else bool(ease)


def _falsifier(
    raw: object, facts: dict[str, Any] | None, symbol: str | None, brief_id: int
) -> FalsifierView | None:
    """A stored ``{fact, direction, level}`` with its fact's key, or None when any part is missing
    (an unknown direction, no level, a fact the row did not store)."""
    if not isinstance(raw, dict) or facts is None:
        return None
    fact, direction, level = raw.get("fact"), raw.get("direction"), raw.get("level")
    stored = facts.get(fact) if isinstance(fact, str) else None
    if direction not in ("above", "below") or not isinstance(level, int | float):
        return None
    if isinstance(level, bool) or not isinstance(stored, list) or not stored:
        return None
    return FalsifierView(symbol, str(fact), str(stored[0]), direction, float(level), brief_id)


def falsifiers(day: date) -> list[FalsifierView]:
    """Every falsifier of plan day *day*: the thesis's (the newest CLI brief that did not fail;
    an amendment carries none), then each name's newest item's by symbol (an amendment supersedes
    the brief, as in ``plan_items``)."""
    iso = day.isoformat()
    try:
        found: list[FalsifierView | None] = []
        for brief_id, raw, facts in _rows(
            "SELECT id, falsifiers, facts FROM mm_briefs "
            "WHERE kind = 'brief' AND day = ? AND backend = 'cli' AND failed = 0 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (iso,),
        ):
            entries = _json(raw)
            for entry in entries if isinstance(entries, list) else []:
                found.append(_falsifier(entry, _mapping(facts), None, int(brief_id)))
        newest: dict[str, tuple[object, object, int]] = {}
        for symbol, stance, raw, facts, brief_id in _rows(
            "SELECT i.symbol, i.stance, i.falsifier, b.facts, b.id "
            "FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
            "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0 "
            "ORDER BY b.created_at, b.id, i.id",
            (iso, iso),
        ):
            if stance in _STANCES:
                newest[str(symbol).upper()] = (raw, facts, int(brief_id))  # later rows win
        for symbol in sorted(newest):
            raw, facts, brief_id = newest[symbol]
            found.append(_falsifier(_mapping(raw), _mapping(facts), symbol, brief_id))
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []
    return [f for f in found if f is not None]


def questions(due_on_or_before: date) -> list[QuestionView]:
    """The guardrail's questions that resolve on or before *due_on_or_before*, resolved or not,
    in resolution order."""
    try:
        rows = _rows(
            "SELECT q.brief_id, q.key, q.symbol, q.level, q.resolve_on, q.market_p, q.claude_p, "
            "q.outcome, q.resolved_at "
            "FROM mm_probabilities q JOIN mm_briefs b ON b.id = q.brief_id "
            "WHERE q.resolve_on <= ? AND b.backend = 'cli' AND b.failed = 0 "
            "ORDER BY q.resolve_on, q.id",
            (due_on_or_before.isoformat(),),
        )
        return [
            QuestionView(
                brief_id=int(brief_id),
                key=str(key),
                symbol=str(symbol),
                level=float(level),
                resolve_on=_day(resolve_on),
                market_p=float(market_p),
                claude_p=None if claude_p is None else float(claude_p),
                outcome=None if outcome is None else int(outcome),
                resolved_at=_utc(resolved_at) if resolved_at else None,
            )
            for (
                brief_id,
                key,
                symbol,
                level,
                resolve_on,
                market_p,
                claude_p,
                outcome,
                resolved_at,
            ) in rows
        ]
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []


def hp_letters(day: date) -> list[HpLetterView]:
    """The paper put budget letters for ET day *day*, oldest first."""
    try:
        rows = _rows(
            "SELECT h.brief_id, h.day, h.menu_id, h.letter, h.reasons, h.falsifier, h.created_at "
            "FROM mm_hp_letters h JOIN mm_briefs b ON b.id = h.brief_id "
            "WHERE h.day = ? AND b.backend = 'cli' AND b.failed = 0 "
            "ORDER BY b.created_at, b.id, h.id",
            (day.isoformat(),),
        )
        return [
            HpLetterView(
                brief_id=int(brief_id),
                day=_day(row_day),
                menu_id=int(menu_id),
                letter=str(letter),
                reasons=_ids(reasons),
                falsifier=_mapping(falsifier),
                created_at=_utc(at),
            )
            for brief_id, row_day, menu_id, letter, reasons, falsifier, at in rows
        ]
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []


def stances(day: date) -> list[StanceView]:
    """The hedge stances for ET day *day*, oldest first."""
    try:
        rows = _rows(
            "SELECT s.brief_id, s.day, s.stance, s.menu_id, s.letter, s.reasons, s.falsifier "
            "FROM mm_stances s JOIN mm_briefs b ON b.id = s.brief_id "
            "WHERE s.day = ? AND b.backend = 'cli' AND b.failed = 0 "
            "ORDER BY b.created_at, b.id, s.id",
            (day.isoformat(),),
        )
        return [
            StanceView(
                brief_id=int(brief_id),
                day=_day(row_day),
                stance=str(stance),
                menu_id=None if menu_id is None else int(menu_id),
                letter=str(letter),
                reasons=_ids(reasons),
                falsifier=_mapping(falsifier),
            )
            for brief_id, row_day, stance, menu_id, letter, reasons, falsifier in rows
        ]
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []


def run_status(day: date, kind: str) -> str | None:
    """How plan day *day*'s runs of *kind* stand: ``ok`` when any ended ``ok``, else the status of
    the newest one (``missing`` or ``running``); None when there is no run, no store or it cannot
    be read. The launcher reads it to decide a brief's retry and the watchdog to see a brief that
    never completed (audit Tasks 26 and 27)."""
    try:
        rows = _rows(
            "SELECT status FROM mm_runs WHERE kind = ? AND day = ? "
            "ORDER BY started_at DESC, id DESC",
            (kind, day.isoformat()),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None
    if not rows:
        return None
    statuses = [str(r[0]) for r in rows]
    return "ok" if "ok" in statuses else statuses[0]


def latest_run(day: date, kind: str) -> RunView | None:
    """The newest run of *kind* for plan day *day* (by start, then id), with its times; None when
    there is none, no store, or it cannot be read. The launcher's usage-limit retry reads it
    (week review R-16)."""
    try:
        rows = _rows(
            "SELECT kind, day, status, cause, started_at, finished_at FROM mm_runs "
            "WHERE kind = ? AND day = ? ORDER BY started_at DESC, id DESC LIMIT 1",
            (kind, day.isoformat()),
        )
        if not rows:
            return None
        k, d, status, cause, started, finished = rows[0]
        return RunView(
            str(k),
            _day(d),
            str(status),
            str(cause) if cause else None,
            _utc(started),
            _utc(finished) if finished else None,
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None


def runs(since: date) -> list[RunView]:
    """Every Mastermind run for a day on or after *since*, in day and start order."""
    try:
        rows = _rows(
            "SELECT kind, day, status, cause FROM mm_runs WHERE day >= ? "
            "ORDER BY day, started_at, id",
            (since.isoformat(),),
        )
        return [
            RunView(str(kind), _day(day), str(status), str(cause) if cause else None)
            for kind, day, status, cause in rows
        ]
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []


def health(day: date) -> HealthView | None:
    """How plan day *day*'s Mastermind stands (week review Task 21), or None when the store is
    absent or cannot be read.

    The EOD reports on its own session's plan: the brief written the evening before, that
    morning's check and the day's amendments. ``brief`` is ``ok`` when any brief run ended ``ok``
    (then ``late`` is true when the earliest ``ok`` run finished at or after 07:00 ET on *day*,
    R-16: derived, no stored flag), else the newest brief run's status and cause. Amendments are
    the CLI ``amend`` rows that did not fail, their cost summed over the rows that measured one.
    ``grounding_removed`` sums ``dropped`` over the day's brief and amendment rows that did not
    fail, for the keys ``ungrounded``, ``invalid_ids``, ``thesis_sentences`` and ``notes``.
    """
    iso = day.isoformat()
    try:
        if not _path().exists():
            return None
        runs_ = _rows(
            "SELECT status, cause, finished_at FROM mm_runs WHERE kind = 'brief' AND day = ? "
            "ORDER BY started_at DESC, id DESC",
            (iso,),
        )
        brief = brief_cause = None
        late = False
        if runs_:
            oks = [r for r in runs_ if r[0] == "ok"]
            if oks:
                brief = "ok"
                finished = [_utc(r[2]) for r in oks if r[2]]
                cutoff = datetime.combine(day, _LATE_AFTER, tzinfo=_ET)
                late = bool(finished) and min(finished) >= cutoff
            else:
                brief, brief_cause = str(runs_[0][0]), (str(runs_[0][1]) if runs_[0][1] else None)
        check = run_status(day, "check")
        rows = _rows(
            "SELECT kind, cost_usd, dropped FROM mm_briefs "
            "WHERE day = ? AND backend = 'cli' AND failed = 0",
            (iso,),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return None
    costs = [float(cost) for kind, cost, _ in rows if kind == "amend" and cost is not None]
    removed = 0
    for _, _, raw in rows:
        counts = _mapping(raw) or {}
        removed += sum(
            int(v) for k in _GROUNDING_KEYS if isinstance(v := counts.get(k), int | float)
        )
    return HealthView(
        brief=brief,
        brief_cause=brief_cause,
        late=late,
        check=check,
        amendments=sum(1 for kind, _, _ in rows if kind == "amend"),
        amend_cost_usd=sum(costs) if costs else None,
        items=len(planned_names(day)),
        grounding_removed=removed,
    )


def week_runs(start: date, end: date) -> list[RunView]:
    """Every Mastermind run for a plan day from *start* to *end* inclusive, in day and start
    order, with its start and finish times (the weekly issues report, week review Task 24)."""
    try:
        rows = _rows(
            "SELECT kind, day, status, cause, started_at, finished_at FROM mm_runs "
            "WHERE day >= ? AND day <= ? ORDER BY day, started_at, id",
            (start.isoformat(), end.isoformat()),
        )
        return [
            RunView(
                str(kind),
                _day(day),
                str(status),
                str(cause) if cause else None,
                _utc(started) if started else None,
                _utc(finished) if finished else None,
            )
            for kind, day, status, cause, started, finished in rows
        ]
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []


def week_plans(start: date, end: date) -> list[PlanStat]:
    """One :class:`PlanStat` per plan day from *start* to *end* that has a CLI brief or
    amendment that did not fail, in day order."""
    try:
        rows = _rows(
            "SELECT day, kind, n_items, dropped, cost_usd, latency_ms FROM mm_briefs "
            "WHERE day >= ? AND day <= ? AND backend = 'cli' AND failed = 0 "
            "ORDER BY day, created_at, id",
            (start.isoformat(), end.isoformat()),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []
    days: dict[date, dict[str, Any]] = {}
    for raw_day, kind, n_items, raw_dropped, cost, latency in rows:
        acc = days.setdefault(
            _day(raw_day),
            {"items": 0, "dropped": {}, "no_falsifier": 0, "cost": [], "latency": []},
        )
        if kind == "brief":
            acc["items"] += int(n_items or 0)
        for reason, count in (_mapping(raw_dropped) or {}).items():
            if not isinstance(count, int | float):
                continue
            if reason == "no_falsifier":
                acc["no_falsifier"] += int(count)
            else:
                acc["dropped"][reason] = acc["dropped"].get(reason, 0) + int(count)
        if cost is not None:
            acc["cost"].append(float(cost))
        if latency is not None:
            acc["latency"].append(int(latency))
    return [
        PlanStat(
            day,
            acc["items"],
            acc["dropped"],
            acc["no_falsifier"],
            sum(acc["cost"]) if acc["cost"] else None,
            sum(acc["latency"]) if acc["latency"] else None,
        )
        for day, acc in sorted(days.items())
    ]


def week_flags(start: date, end: date) -> list[FlagView]:
    """The newest 08:45 check of each plan day from *start* to *end* that has one, as a
    :class:`FlagView`, in day order."""
    try:
        rows = _rows(
            "SELECT day, flags, falsifiers, unmeasured FROM mm_checks "
            "WHERE day >= ? AND day <= ? ORDER BY day, created_at, id",
            (start.isoformat(), end.isoformat()),
        )
    except Exception:
        log.warning(_UNREADABLE, exc_info=True)
        return []
    newest: dict[date, tuple[Any, ...]] = {}
    for row in rows:  # ascending: the last row of a day is its newest check
        newest[_day(row[0])] = row
    out: list[FlagView] = []
    for day, (_, flags, states, unmeasured) in sorted(newest.items()):
        flagged = [f for f in (_json(flags) or []) if isinstance(f, dict)]
        by_cause: dict[str, int] = {}
        for f in flagged:
            cause = str(f.get("cause", "?"))
            by_cause[cause] = by_cause.get(cause, 0) + 1
        found = [f for f in (_json(states) or []) if isinstance(f, dict)]
        out.append(
            FlagView(
                day,
                len(flagged),
                by_cause,
                sum(1 for f in found if f.get("state") == "fired"),
                sum(1 for f in found if f.get("state") == "held"),
                _ids(unmeasured),
            )
        )
    return out
