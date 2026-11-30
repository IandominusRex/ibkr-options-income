"""The plan input's availability log and today's opened contracts per name (Mastermind B2 Task 6;
spec §10.1, D1). Deterministic tier: reads and writes the trading DB only, imports no enrichment.

``attribution`` splits a combined cut between the two inputs, plan first and then the review on
the remainder (§10.1). ``opened_today`` is what a ``hold`` cap is charged against: contracts of
cash-secured puts on the name in orders created today (ET) that are queued, working or filled.
``record`` writes one ``plan_cap_records`` row (idempotent per candidate, phase and day). A lot the
sender holds back while an amendment is pending (the pause, R-C8) writes a ``queue`` row with
``why="paused"`` and ``with_plan == deterministic``, so no contract is attributed to either input;
the day's next ``queue`` record for the candidate replaces it.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.schemas import OrderState
from src.storage.models import OrderRow, PlanCapRecordRow

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_COUNTED = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.FILLED, OrderState.PARTIAL)


def attribution(
    deterministic: int, review_cut: int, with_plan: int, plan_room: int | None
) -> tuple[int, int]:
    """``(plan_attr, review_attr)``: the contracts the plan takes first (``deterministic`` less
    ``min(deterministic, plan_room)``), then what the review takes from the remainder. Their sum
    is ``deterministic - with_plan``."""
    after_plan = deterministic if plan_room is None else min(deterministic, max(0, plan_room))
    plan_attr = deterministic - after_plan
    return plan_attr, max(0, after_plan - with_plan)


def _et_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC)
    return start.replace(tzinfo=None), (start + timedelta(days=1)).replace(tzinfo=None)


def opened_today(
    session: Session, names: Iterable[str], day: date, *, exclude: Iterable[int] = ()
) -> dict[str, int]:
    """Contracts of new cash-secured puts per name (upper-cased) in orders created on ET *day*
    that are queued, submitted, partly or fully filled, leaving out the order ids in *exclude*
    (the order being sent). A roll's new leg is not counted."""
    wanted = {n.upper() for n in names}
    start, end = _et_bounds(day)
    skip = set(exclude)
    out: dict[str, int] = defaultdict(int)
    for oid, snap in session.execute(
        select(OrderRow.id, OrderRow.snapshot).where(
            OrderRow.created_at >= start,
            OrderRow.created_at < end,
            OrderRow.state.in_(_COUNTED),
        )
    ):
        if oid in skip:
            continue
        s = snap or {}
        sym = str(s.get("underlying") or "").upper()
        if sym in wanted and s.get("strategy") == "cash_secured_put" and not s.get("roll_from"):
            out[sym] += int(s.get("contracts") or 0)
    return dict(out)


@dataclass(frozen=True, slots=True)
class PlanCapRecord:
    day: date
    phase: str  # queue | send
    candidate_id: str
    underlying: str
    deterministic: int
    plan_stance: str | None
    plan_cap: int | None
    plan_room: int | None
    brief_id: int | None
    review_backend: str | None
    review_cut: int
    with_plan: int
    applied: bool
    why: str | None = None


def record(rec: PlanCapRecord, session: Session) -> None:
    """Write *rec* once per (candidate, phase, ET day); a later call that day updates the row."""
    plan_attr, review_attr = attribution(
        rec.deterministic, rec.review_cut, rec.with_plan, rec.plan_room
    )
    row = session.scalar(
        select(PlanCapRecordRow).where(
            PlanCapRecordRow.candidate_id == rec.candidate_id[:64],
            PlanCapRecordRow.phase == rec.phase,
            PlanCapRecordRow.day == rec.day,
        )
    )
    if row is None:
        row = PlanCapRecordRow(candidate_id=rec.candidate_id[:64], phase=rec.phase, day=rec.day)
        session.add(row)
    row.underlying = rec.underlying.upper()[:16]
    row.deterministic = rec.deterministic
    row.plan_state = "plan" if rec.plan_stance is not None else "none"
    row.plan_stance = rec.plan_stance
    row.plan_cap = rec.plan_cap
    row.plan_room = rec.plan_room
    row.brief_id = rec.brief_id
    row.review_backend = rec.review_backend
    row.review_cut = rec.review_cut
    row.with_plan = rec.with_plan
    row.plan_attr = plan_attr
    row.review_attr = review_attr
    row.applied = rec.applied
    row.why = (rec.why or None) and str(rec.why)[:24]
