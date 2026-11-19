"""The EOD run's stored daily records for the P7 gate (Run 2 foundations Tasks 13, 16 and 18).

* ``save_mandate_day`` upserts one ``mandate_days`` row per ET session (a second EOD call the same
  day replaces it); ``mandate_days(since)`` reads them back oldest first.
* ``save_canary_day`` / ``canary_days(since)`` (Task 16) do the same for the gate canaries'
  session outcome (``canary_days`` table; the per-canary results ride in the row's JSON).

Deterministic tier: imports no enrichment and no reporting (``MandateState`` is a plain type in
``src.common.scoreboard_types``; ``CanaryResult`` is read through its attributes only).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select

from src.common.scoreboard_types import MandateState
from src.storage.db import session_scope
from src.storage.models import CanaryDayRow, MandateDayRow, StabilisationDayRow


def save_mandate_day(day: date, state: MandateState) -> None:
    """Store *state* for ET *day*, replacing a row already stored for it."""
    with session_scope() as s:
        row = s.scalar(select(MandateDayRow).where(MandateDayRow.day == day))
        if row is None:
            s.add(MandateDayRow(day=day, state=state.state, leg=state.leg, payload=state.as_dict()))
        else:
            row.state = state.state
            row.leg = state.leg
            row.payload = state.as_dict()


def mandate_days(since: date) -> list[tuple[date, str]]:
    """``(day, state)`` for every stored session on or after *since*, oldest first."""
    with session_scope() as s:
        rows = s.execute(
            select(MandateDayRow.day, MandateDayRow.state)
            .where(MandateDayRow.day >= since)
            .order_by(MandateDayRow.day)
        ).all()
    return [(d, st) for d, st in rows]


def save_canary_day(day: date, results: list[Any]) -> str:
    """Store the canaries of ET *day* (replacing a row already stored for it) and return the
    session's outcome, ``pass`` or ``fail`` (R-D2: a failed or unmeasured canary fails the day).
    *results* are ``src.engine.canaries.CanaryResult`` values."""
    outcome = "fail" if any(r.outcome in ("fail", "unmeasured") for r in results) else "pass"
    payload = [
        {
            "name": r.name,
            "outcome": r.outcome,
            "expected": list(r.expected),
            "got": list(r.got),
        }
        for r in results
    ]
    with session_scope() as s:
        row = s.scalar(select(CanaryDayRow).where(CanaryDayRow.day == day))
        if row is None:
            s.add(CanaryDayRow(day=day, outcome=outcome, results=payload))
        else:
            row.outcome = outcome
            row.results = payload
    return outcome


def canary_days(since: date) -> list[tuple[date, str]]:
    """``(day, outcome)`` for every stored canary session on or after *since*, oldest first."""
    with session_scope() as s:
        rows = s.execute(
            select(CanaryDayRow.day, CanaryDayRow.outcome)
            .where(CanaryDayRow.day >= since)
            .order_by(CanaryDayRow.day)
        ).all()
    return [(d, o) for d, o in rows]


def stabilisation_days(since: date) -> list[tuple[date, bool]]:
    """``(day, open)`` for every stored P7 gate session on or after *since*, oldest first (the
    gate's own writer and ``gate_open`` are Task 18)."""
    with session_scope() as s:
        rows = s.execute(
            select(StabilisationDayRow.day, StabilisationDayRow.open)
            .where(StabilisationDayRow.day >= since)
            .order_by(StabilisationDayRow.day)
        ).all()
    return [(d, bool(o)) for d, o in rows]
