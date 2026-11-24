"""The roll policy's answers and the monitor's live marks (Mastermind B1 Task 5, ruling R-B2).

``roll_answers`` is the one table the fact layer reads for a short's live state:

* kind ``mark`` is the monitor's own read of one short (spot, option mid, delta, IV and the roll
  trigger's state), written at most once per ``claude.facts.roll_mark_minutes`` per short, in RTH;
* kind ``decision`` is what ``roll_pipeline.evaluate_roll`` answered (action, reason, detail), with
  ``source`` ``policy`` (the live path, which may queue an approval) or ``dry_run`` (the same
  decision with nothing queued, run while the alert window is closed).

The only writer is this module, called by the monitor (``handle_roll_trigger``); the EOD retention
step purges rows before the run-boundary floor. Nothing on the trading path reads a row back to
decide anything: the BOOK block (``src/reporting/book_facts.py``) shows them to Claude. Every write
swallows and logs its error: a record must never break the monitor.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import delete, func, select

from src.common.schemas import OptionQuote, PositionSnapshot, RollDecision
from src.storage.db import session_scope
from src.storage.models import RollAnswerRow

log = logging.getLogger(__name__)


def _naive_utc(at: datetime) -> datetime:
    """The column's form: UTC without a tzinfo (a naive value is taken as already UTC)."""
    return at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at


def record_mark(
    pos: PositionSnapshot, quote: OptionQuote, trigger_state: str, *, now: datetime
) -> None:
    """Write one ``mark`` row for *pos* from its live *quote*. ``trigger_state`` is
    ``no_trigger``, ``standing:<action>`` or the trigger's name. Never raises."""
    try:
        with session_scope() as s:
            s.add(
                RollAnswerRow(
                    created_at=_naive_utc(now),
                    kind="mark",
                    position_symbol=pos.symbol[:32],
                    con_id=pos.con_id,
                    underlying=(pos.underlying or pos.symbol)[:16],
                    spot=quote.underlying_price,
                    mid=quote.mid,
                    delta=quote.delta,
                    iv=quote.iv,
                    trigger_state=trigger_state[:40],
                )
            )
    except Exception:
        log.warning("roll_answers: could not record a mark for %s", pos.symbol, exc_info=True)


def record_decision(
    pos: PositionSnapshot,
    decision: RollDecision,
    *,
    source: Literal["policy", "dry_run"],
    approval_id: int | None,
    now: datetime,
) -> int | None:
    """Write one ``decision`` row: what ``evaluate_roll`` answered for *pos*, ``defer`` included,
    and return its id (None when the write failed). A dry run's *approval_id* is always ``None``.
    Never raises."""
    try:
        with session_scope() as s:
            row = RollAnswerRow(
                created_at=_naive_utc(now),
                kind="decision",
                position_symbol=pos.symbol[:32],
                con_id=pos.con_id,
                underlying=(pos.underlying or pos.symbol)[:16],
                action=decision.action[:20],
                reason=decision.reason[:80],
                detail=decision.detail or "",
                source=source,
                approval_id=approval_id,
            )
            s.add(row)
            s.flush()
            return int(row.id)
    except Exception:
        log.warning("roll_answers: could not record a decision for %s", pos.symbol, exc_info=True)
        return None


def _latest(kind: str, con_ids: Iterable[int]) -> dict[int, RollAnswerRow]:
    ids = sorted({int(c) for c in con_ids})
    if not ids:
        return {}
    with session_scope() as s:
        newest = (
            select(func.max(RollAnswerRow.id))
            .where(RollAnswerRow.kind == kind, RollAnswerRow.con_id.in_(ids))
            .group_by(RollAnswerRow.con_id)
        )
        rows = s.scalars(select(RollAnswerRow).where(RollAnswerRow.id.in_(newest))).all()
        return {int(r.con_id): r for r in rows if r.con_id is not None}


def latest_marks(con_ids: Iterable[int]) -> dict[int, RollAnswerRow]:
    """The newest ``mark`` row per contract id, for the ids that have one."""
    return _latest("mark", con_ids)


def latest_decisions(con_ids: Iterable[int]) -> dict[int, RollAnswerRow]:
    """The newest ``decision`` row per contract id, for the ids that have one."""
    return _latest("decision", con_ids)


def decided_since(con_id: int, since: datetime) -> bool:
    """True when a ``decision`` row for *con_id* was written at or after *since*."""
    with session_scope() as s:
        hit = s.scalar(
            select(RollAnswerRow.id)
            .where(
                RollAnswerRow.kind == "decision",
                RollAnswerRow.con_id == con_id,
                RollAnswerRow.created_at >= _naive_utc(since),
            )
            .limit(1)
        )
    return hit is not None


def purge_before(at: datetime) -> int:
    """Delete every row written before *at* (the run-boundary retention floor); the row at *at*
    stays. Returns how many went. Never raises."""
    try:
        with session_scope() as s:
            result = s.execute(
                delete(RollAnswerRow).where(RollAnswerRow.created_at < _naive_utc(at))
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]
    except Exception:
        log.warning("roll_answers: purge failed", exc_info=True)
        return 0
