"""What the premium trial has already used (read only; deterministic tier).

A trial lot is an opening order whose frozen snapshot carries ``premium_trial``. The day's count
and the open collateral are read from the orders table and the broker's positions, so a lot that
died unfilled frees its slot and a closed one frees its collateral with no bookkeeping of its own.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common.schemas import OptionRight, OrderState, PositionSnapshot, Strategy
from src.storage.db import session_scope
from src.storage.models import OrderRow

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_WORKING = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.PARTIAL)

_Contract = tuple[str, float, date]  # underlying, strike, expiry


@dataclass(frozen=True)
class TrialBook:
    used_today: int  # trial lots queued, working or filled on this ET day
    open_usd: float  # collateral of trial puts still working or still held


def trial_book(
    positions: list[PositionSnapshot], day: date, *, sending: Collection[str] = ()
) -> TrialBook | None:
    """The trial's use on ET *day*, or ``None`` when the record cannot be read (waive nothing).

    *sending* is given at send time only: the candidate ids of the queued orders being
    re-validated, which must not count against themselves.
    """
    try:
        with session_scope() as session:
            rows = [
                (r.candidate_id, r.state, r.filled_qty or 0.0, r.created_at, dict(r.snapshot or {}))
                for r in session.execute(
                    select(OrderRow).where(OrderRow.close_reason.is_(None))
                ).scalars()
                if (r.snapshot or {}).get("premium_trial")
                and (r.snapshot or {}).get("strategy") == Strategy.CASH_SECURED_PUT.value
            ]
        used = 0
        open_usd = 0.0
        filled_by_contract: dict[_Contract, float] = {}
        for candidate_id, state, filled, created_at, snap in rows:
            if state == OrderState.QUEUED and candidate_id in sending:
                continue
            working = state in _WORKING
            if not working and filled <= 0:
                continue
            if _date(snap["expiry"]) < day:
                continue  # an expired put holds nothing, whatever state its order was left in
            if _et_day(created_at) == day:
                used += 1
            strike = float(snap["strike"])
            if working:
                open_usd += strike * 100.0 * float(snap.get("contracts", 1))
                continue
            key = (str(snap["underlying"]).upper(), round(strike, 4), _date(snap["expiry"]))
            filled_by_contract[key] = filled_by_contract.get(key, 0.0) + filled
        short = _short_puts(positions)
        for key, filled in filled_by_contract.items():
            open_usd += key[1] * 100.0 * min(filled, short.get(key, 0.0))
        return TrialBook(used_today=used, open_usd=open_usd)
    except Exception:
        log.warning("premium trial: record unreadable — no trial lot this pass", exc_info=True)
        return None


def _short_puts(positions: list[PositionSnapshot]) -> dict[_Contract, float]:
    """Short put contracts held, by contract."""
    short: dict[_Contract, float] = {}
    for p in positions:
        if p.sec_type != "OPT" or p.right != OptionRight.PUT or p.position >= 0:
            continue
        if p.strike is None or p.expiry is None:
            continue
        key = ((p.underlying or p.symbol).upper(), round(p.strike, 4), p.expiry)
        short[key] = short.get(key, 0.0) - p.position
    return short


def _et_day(stamp: datetime) -> date:
    """The ET calendar day of a stored (naive UTC) timestamp."""
    return stamp.replace(tzinfo=UTC).astimezone(_ET).date()


def _date(raw: object) -> date:
    return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
