"""One row per Claude review call, with its stamp and what came of it (Mastermind B1 Task 16).

``review_outcomes`` records every candidate review (kind ``review``, ``ref`` = the scan's run id)
and every roll review (kind ``roll``, ``ref`` = the position symbol) the runner made: the R-E5
stamp (model, effort, prompt version and hash, the fact layer's context version, backend), the
cause when no review came back (R-F6: ``no_review``, ``timeout``, ``cli_error``, ``bad_envelope``,
``cli_missing``, ``usage_limit``, ``disabled``), how many reviews were asked for and returned, the
fact snapshot the prompt showed and what grounding removed (``ungrounded`` sentences,
``invalid_ids``), and for a candidate review whether its reviewer was shown today's plan
(``plan_shown``, ``plan_brief_id``; Mastermind B2).

The only writer is this module, called by the scan and the monitor. Nothing on the trading path
reads a row back to decide anything about an order: the measurement (Section F) and the blinded
audit (Section H) read them, and the scan reads ``plan_of`` only to refuse the reuse of a stored
review that read another plan. A write swallows and logs its error: a record must never break a
scan or the monitor. *call* is the runner's ``ReviewCall`` or ``RollCall`` (read by attribute, so
this module imports nothing from the reasoning layer).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from src.storage.db import session_scope
from src.storage.models import ReviewOutcomeRow

log = logging.getLogger(__name__)


def _facts_snapshot(call: Any) -> dict[str, str]:
    return {fid: fact.text for fid, fact in call.ctx.facts.items()}


def _returned(call: Any, kind: str) -> tuple[int, int]:
    if kind == "roll":
        return 1, 1 if call.review is not None else 0
    return int(call.n_requested), len(call.reviews)


def record(call: Any, *, kind: str, ref: str) -> int | None:
    """Write one outcome row for *call* (a ``ReviewCall`` or a ``RollCall``); returns its id, or
    None when the write failed. Never raises."""
    try:
        requested, returned = _returned(call, kind)
        with session_scope() as s:
            row = ReviewOutcomeRow(
                kind=kind,
                ref=str(ref)[:64],
                backend=call.backend,
                model=str(call.model)[:64],
                effort=str(call.effort)[:12],
                prompt_version=str(call.prompt_version)[:16],
                prompt_hash=str(call.prompt_hash)[:12],
                context_version=str(call.ctx.context_version)[:12],
                error=(str(call.error)[:20] if call.error else None),
                n_requested=requested,
                n_returned=returned,
                fact_tokens=int(call.ctx.tokens),
                facts=_facts_snapshot(call),
                ungrounded=int(call.ungrounded),
                invalid_ids=int(call.invalid_ids),
                plan_shown=getattr(call, "plan_shown", None),  # a roll call carries neither
                plan_brief_id=getattr(call, "plan_brief_id", None),
            )
            s.add(row)
            s.flush()
            return int(row.id)
    except Exception:
        log.warning(
            "review_outcomes: could not record a %s outcome for %s", kind, ref, exc_info=True
        )
        return None


def latest_window(kind: str) -> dict[str, str] | None:
    """The newest *kind* row's ``{model, effort, prompt_hash, context_version}`` (the measurement
    window it belongs to, spec 11.1), or None when there is none. Never raises."""
    try:
        with session_scope() as s:
            row = s.scalars(
                select(ReviewOutcomeRow)
                .where(ReviewOutcomeRow.kind == kind)
                .order_by(ReviewOutcomeRow.id.desc())
                .limit(1)
            ).first()
            if row is None:
                return None
            return {
                "model": row.model,
                "effort": row.effort,
                "prompt_hash": row.prompt_hash,
                "context_version": row.context_version,
            }
    except Exception:
        log.warning("review_outcomes: could not read the latest %s window", kind, exc_info=True)
        return None


def plan_of(outcome_id: int | None) -> tuple[bool | None, int | None]:
    """``(plan_shown, plan_brief_id)`` of the outcome row *outcome_id*; ``(None, None)`` when
    there is no such row or it cannot be read. The scan reuses a stored review only when this
    matches the plan its own reviewer would be shown. Never raises."""
    if outcome_id is None:
        return None, None
    try:
        with session_scope() as s:
            row = s.get(ReviewOutcomeRow, outcome_id)
            if row is None:
                return None, None
            return row.plan_shown, row.plan_brief_id
    except Exception:
        log.warning("review_outcomes: could not read the plan of row %s", outcome_id, exc_info=True)
        return None, None


def for_run(run_id: str) -> ReviewOutcomeRow | None:
    """The newest candidate-review outcome of scan *run_id*, or None."""
    try:
        with session_scope() as s:
            row = s.scalars(
                select(ReviewOutcomeRow)
                .where(ReviewOutcomeRow.kind == "review", ReviewOutcomeRow.ref == run_id)
                .order_by(ReviewOutcomeRow.id.desc())
                .limit(1)
            ).first()
            if row is not None:
                s.expunge(row)
            return row
    except Exception:
        log.warning("review_outcomes: could not read the outcome of run %s", run_id, exc_info=True)
        return None
