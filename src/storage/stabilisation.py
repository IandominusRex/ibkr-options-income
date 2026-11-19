"""The daily R6 mandate state, as the EOD run stores it (Run 2 foundations Task 13; Task 18 adds
the P7 stabilisation gate's own table to this module).

``save_mandate_day`` upserts one ``mandate_days`` row per ET session (a second EOD call the same
day replaces it); ``mandate_days(since)`` reads them back oldest first. Deterministic tier: imports
no enrichment and no reporting (``MandateState`` is a plain type in ``src.common.scoreboard_types``).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from src.common.scoreboard_types import MandateState
from src.storage.db import session_scope
from src.storage.models import MandateDayRow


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
