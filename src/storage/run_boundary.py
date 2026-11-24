"""Run boundaries (Mastermind spec §6A P9, ruling R5; Run 2 foundations Task 1).

A run is a labelled stretch of the paper account's life: Run 1 ended with the liquidation of
2026-11-18, Run 2 started from cash. ``run_boundaries`` holds one row per run start (UTC instant,
ET session date, net liquidation in USD). Every Run 2 report (the scoreboard, the slow window,
the glide anchor, retention) reads it through this module. Deterministic tier: no enrichment
import.

* ``mark_boundary`` refuses a run number already marked, a non-positive NLV, and any row that
  would break the order: across every boundary, runs and instants increase together. An earlier
  run may be marked after a later one (Run 1's start after Run 2's, Mastermind B1 Task 1); a
  boundary is history and is never rewritten.
* ``current`` is the newest boundary (None before the first ``mark``).
* ``retention_floor`` is the start of the run before the current one (else the current one's
  start, else None): history at or after it is never pruned, so the current run plus one is
  always kept (§6A P8, lesson N4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.storage.db import session_scope
from src.storage.models import RunBoundaryRow

_ET = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class RunBoundary:
    run: int
    at: datetime  # aware UTC
    day: date  # ET session date
    nlv_usd: float
    note: str = ""


def _from_row(row: RunBoundaryRow) -> RunBoundary:
    at = row.boundary_at if row.boundary_at.tzinfo else row.boundary_at.replace(tzinfo=UTC)
    return RunBoundary(row.run, at, row.boundary_date, float(row.nlv_usd), row.note or "")


def all_boundaries() -> list[RunBoundary]:
    """Every boundary, oldest first. Raises when the table cannot be read."""
    with session_scope() as s:
        rows = s.execute(select(RunBoundaryRow).order_by(RunBoundaryRow.run)).scalars().all()
        return [_from_row(r) for r in rows]


def current() -> RunBoundary | None:
    rows = all_boundaries()
    return rows[-1] if rows else None


def boundary_for(run: int) -> RunBoundary | None:
    return next((b for b in all_boundaries() if b.run == run), None)


def retention_floor() -> datetime | None:
    """The instant before which history may be pruned: the previous run's start, else the
    current run's, else None (no boundary: the callers keep their day-based retention)."""
    rows = all_boundaries()
    if not rows:
        return None
    return rows[-2].at if len(rows) >= 2 else rows[-1].at


def mark_boundary(run: int, at: datetime, nlv_usd: float, note: str = "") -> RunBoundary:
    """Write run *run*'s boundary. ``ValueError`` when *at* is naive, *nlv_usd* is not positive,
    the run is already marked, or runs and instants would not increase together."""
    if at.tzinfo is None:
        raise ValueError("the boundary instant must carry a timezone")
    if not nlv_usd > 0:
        raise ValueError(f"net liquidation must be positive, got {nlv_usd}")
    at_utc = at.astimezone(UTC)
    rows = all_boundaries()
    if any(b.run == run for b in rows):
        raise ValueError(f"run {run} is already marked: a boundary is never rewritten")
    for b in rows:
        if (b.run < run) != (b.at < at_utc) or b.at == at_utc:
            raise ValueError(
                f"run {run} at {at_utc.isoformat()} breaks the order of run {b.run} at "
                f"{b.at.isoformat()}: runs and instants must increase together"
            )
    with session_scope() as s:
        s.add(
            RunBoundaryRow(
                run=run,
                boundary_at=at_utc.replace(tzinfo=None),
                boundary_date=at_utc.astimezone(_ET).date(),
                nlv_usd=float(nlv_usd),
                note=note,
            )
        )
    out = boundary_for(run)
    assert out is not None
    return out
