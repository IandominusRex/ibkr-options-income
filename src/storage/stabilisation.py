"""The EOD run's stored daily records for the P7 gate (Run 2 foundations Tasks 13, 16 and 18).

The gate itself (Task 18, R-D4) is the pure rule in ``src/engine/stabilisation.py``; this module
gathers its inputs (``gate_inputs``), stores one ``stabilisation_days`` row per session
(``save_gate_day``, ``compute_and_save_gate``) and answers ``gate_open()`` / ``gate_status()``: shut
when the newest row is shut, older than 4 calendar days, missing or unreadable, and always in live.

* ``save_mandate_day`` upserts one ``mandate_days`` row per ET session (a second EOD call the same
  day replaces it); ``mandate_days(since)`` reads them back oldest first.
* ``save_canary_day`` / ``canary_days(since)`` (Task 16) do the same for the gate canaries'
  session outcome (``canary_days`` table; the per-canary results ride in the row's JSON).

Deterministic tier: imports no enrichment and no reporting (``MandateState`` is a plain type in
``src.common.scoreboard_types``; ``CanaryResult`` is read through its attributes only).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common.config import get_config
from src.common.market_hours import today_et
from src.common.scoreboard_types import MandateState
from src.engine.stabilisation import GateInputs, GateState, gate_state
from src.storage.db import session_scope
from src.storage.models import (
    CanaryDayRow,
    EnvelopeSnapshotRow,
    MandateDayRow,
    StabilisationDayRow,
)

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
GATE_STALE_DAYS = 4  # a gate row older than this many calendar days is not evidence (R-D4)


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


# --------------------------------------------------------------------------- the P7 gate (Task 18)


def _over_limit_flags(since: date) -> list[bool]:
    """Per ET day on or after *since* that has a measured ``live`` envelope snapshot, whether the
    day's last such snapshot has S10_gross above its own L(t) (a snapshot with no limit on file is
    not over), oldest first."""
    start = datetime(since.year, since.month, since.day, tzinfo=_ET).astimezone(UTC)
    with session_scope() as s:
        rows = s.execute(
            select(
                EnvelopeSnapshotRow.captured_at,
                EnvelopeSnapshotRow.s10,
                EnvelopeSnapshotRow.s10_limit,
            )
            .where(
                EnvelopeSnapshotRow.source == "live",
                EnvelopeSnapshotRow.measured.is_(True),
                EnvelopeSnapshotRow.captured_at >= start.replace(tzinfo=None),
            )
            .order_by(EnvelopeSnapshotRow.captured_at)
        ).all()
    last: dict[date, bool] = {}
    for at, s10, limit in rows:
        day = at.replace(tzinfo=UTC).astimezone(_ET).date()
        if day >= since:
            last[day] = limit is not None and s10 > limit + 1e-9
    return [last[d] for d in sorted(last)]


def gate_inputs(today: date) -> GateInputs:
    """What the gate reads on *today*: the ``envelope_enforce`` switch (its default in live), the live
    flag, S10_gross against L(t) per measured session since the glide started, the stored mandate
    states and canary outcomes. Only sessions on or after the current run boundary's day count; with
    no boundary marked no session counts, so the gate stays shut (``canary_history_short``). A read
    that fails raises: the EOD then stores a shut day (``compute_and_save_gate``)."""
    from src.storage.envelope_state import load_glide
    from src.storage.envelope_switches import get_switch
    from src.storage.run_boundary import current

    boundary = current()
    live = bool(get_config().is_live)
    enforce = get_switch("envelope_enforce")
    if boundary is None:
        return GateInputs(enforce, live, [], [], [])
    glide = load_glide()
    over = (
        _over_limit_flags(max(glide.start_date, boundary.day))
        if glide is not None and glide.start_date <= today
        else []
    )
    mandate = [st for _, st in mandate_days(boundary.day)]
    canaries = [o for _, o in canary_days(boundary.day)]
    return GateInputs(enforce, live, over, mandate, canaries)  # type: ignore[arg-type]


def _inputs_json(inp: GateInputs) -> dict[str, Any]:
    return {
        "enforce": inp.enforce,
        "is_live": inp.is_live,
        "over_limit": list(inp.over_limit),
        "mandate": list(inp.mandate),
        "canaries": list(inp.canaries),
    }


def save_gate_day(day: date, state: GateState, inputs: GateInputs | dict[str, Any]) -> None:
    """Store the gate for ET *day* (replacing a row already stored for it). *inputs* is the
    ``GateInputs`` it was computed from (or its plain dict, ``{}`` when none could be read)."""
    payload = _inputs_json(inputs) if isinstance(inputs, GateInputs) else dict(inputs)
    with session_scope() as s:
        row = s.scalar(select(StabilisationDayRow).where(StabilisationDayRow.day == day))
        if row is None:
            s.add(
                StabilisationDayRow(
                    day=day, open=state.open, reasons=list(state.reasons), inputs=payload
                )
            )
        else:
            row.open = state.open
            row.reasons = list(state.reasons)
            row.inputs = payload


def compute_and_save_gate(day: date) -> GateState:
    """Compute the gate for *day* from ``gate_inputs`` and store it. When the inputs cannot be read
    a shut day is stored (``inputs_unreadable``): an unreadable gate is a shut gate, visibly."""
    try:
        inputs = gate_inputs(day)
    except Exception:
        log.exception("P7 gate: its inputs could not be read, storing a shut day")
        state = GateState(False, ("inputs_unreadable",))
        save_gate_day(day, state, {})
        return state
    state = gate_state(inputs)
    save_gate_day(day, state, inputs)
    return state


def gate_status(today: date | None = None) -> tuple[bool, tuple[str, ...]]:
    """``(open, reasons)`` as a risk-adding switch must read it (R-D4): the newest stored day's
    state, shut when there is none, it is more than ``GATE_STALE_DAYS`` calendar days old, it cannot
    be read, or the process is live (the gate asks for an enforced paper envelope)."""
    try:
        if get_config().is_live:
            return False, ("envelope_not_on",)
        day = today or today_et()
        with session_scope() as s:
            row = s.execute(
                select(
                    StabilisationDayRow.day, StabilisationDayRow.open, StabilisationDayRow.reasons
                )
                .order_by(StabilisationDayRow.day.desc())
                .limit(1)
            ).first()
    except Exception:
        log.warning("P7 gate unreadable: reading it as shut", exc_info=True)
        return False, ("gate_unreadable",)
    if row is None:
        return False, ("no_gate_row",)
    stored_day, is_open, reasons = row
    if (day - stored_day).days > GATE_STALE_DAYS:
        return False, ("gate_row_stale",)
    return bool(is_open), tuple(reasons or ())


def gate_open(today: date | None = None) -> bool:
    """Whether the P7 stabilisation gate is open (Mastermind hard line 12). Plan B's HP application
    and ``set_switch``'s risk-adding values read it."""
    return gate_status(today)[0]
