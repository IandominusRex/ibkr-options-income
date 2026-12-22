"""What the robust-RV lane has used, and its kill record (week review W-16; deterministic tier).

A lane lot is an opening order whose frozen snapshot carries a ``vrp_lane`` note. The day's count,
the open collateral and the lots open on each name are read from the orders table and the broker's
positions, as the premium trial's are, so a lot that died unfilled frees its slot and a closed one
frees its collateral with no bookkeeping of its own.

The kill record lives on the existing ``system_settings`` table (no table of its own): the key
``vrp_lane_kill`` holds the reason the lane was turned record-only (absent = not tripped) and
``vrp_lane_reset`` the ET day a human last cleared it. ``killed()`` reads an unreadable record as
tripped. Only a human reset clears the kill (hard lines 5, 6).
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common.market_hours import today_et
from src.common.schemas import OptionRight, OrderState, PositionSnapshot, Strategy
from src.storage.db import session_scope
from src.storage.models import OrderRow, SystemSettingRow
from src.storage.system_settings import get_setting_strict

log = logging.getLogger(__name__)

KILL_KEY = "vrp_lane_kill"
RESET_KEY = "vrp_lane_reset"
UNREADABLE = "unreadable"

_ET = ZoneInfo("America/New_York")
_WORKING = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.PARTIAL)

_Contract = tuple[str, float, date]  # underlying, strike, expiry


@dataclass(frozen=True)
class LaneBook:
    used_today: int  # lane lots queued, working or filled on this ET day
    open_usd: float  # collateral of lane puts still working or still held
    open_by_name: Mapping[str, int]  # lane lots still working or still held, by underlying


def lane_book(
    positions: list[PositionSnapshot], day: date, *, sending: Collection[str] = ()
) -> LaneBook | None:
    """The lane's use on ET *day*, or ``None`` when the record cannot be read (qualify nothing).

    *sending* is given at send time only: the candidate ids of the queued orders being
    re-validated, which must not count against themselves.
    """
    try:
        with session_scope() as session:
            rows = [
                (r.candidate_id, r.state, r.filled_qty or 0.0, r.created_at, dict(r.snapshot or {}))
                for r in session.execute(
                    select(OrderRow).where(OrderRow.close_reason.is_(None)).order_by(OrderRow.id)
                ).scalars()
                if _is_lane_open(r.snapshot)
            ]
        used = 0
        open_usd = 0.0
        by_name: dict[str, int] = {}
        remaining = _short_puts(positions)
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
            name = str(snap["underlying"]).upper()
            if working:
                open_usd += strike * 100.0 * float(snap.get("contracts", 1))
                by_name[name] = by_name.get(name, 0) + 1
                continue
            key = (name, round(strike, 4), _date(snap["expiry"]))
            held = min(filled, remaining.get(key, 0.0))
            if held > 0:
                remaining[key] -= held
                open_usd += strike * 100.0 * held
                by_name[name] = by_name.get(name, 0) + 1
        return LaneBook(used_today=used, open_usd=open_usd, open_by_name=by_name)
    except Exception:
        log.warning("vrp lane: record unreadable — no lane lot this pass", exc_info=True)
        return None


def lane_order_ids(since: date) -> list[str]:
    """Candidate ids of the lane's opening orders that filled, created on or after ET *since*, oldest
    first. Raises when the orders table cannot be read: a caller that sizes the kill must not read an
    unreadable record as an empty one."""
    with session_scope() as session:
        rows = [
            (r.candidate_id, r.created_at)
            for r in session.execute(
                select(OrderRow).where(OrderRow.close_reason.is_(None)).order_by(OrderRow.id)
            ).scalars()
            if _is_lane_open(r.snapshot) and (r.filled_qty or 0.0) > 0
        ]
    kept = [(cid, at) for cid, at in rows if _et_day(at) >= since]
    return [cid for cid, _ in sorted(kept, key=lambda row: row[1])]


def killed() -> str | None:
    """The reason the lane was turned record-only, or None when it is not tripped.

    A record that cannot be read reads ``"unreadable"``: tripped (R-12, fail closed).
    """
    try:
        value = get_setting_strict(KILL_KEY)
    except Exception:
        log.warning("vrp lane: kill record unreadable — reading it as tripped", exc_info=True)
        return UNREADABLE
    if value is None:
        return None
    return value.strip() or "tripped"  # a stored row, even a blank one, is a tripped lane


def killed_on() -> date | None:
    """The ET day the kill was stored (when it last changed), or None when the lane is not tripped or
    the record cannot be read. For the status command only; no decision reads it."""
    try:
        with session_scope() as session:
            row = session.query(SystemSettingRow).filter_by(key=KILL_KEY).first()
            return _et_day(row.updated_at) if row is not None and row.updated_at else None
    except Exception:
        return None


def trip(reason: str) -> None:
    """Turn the lane record-only until a human resets it. An already tripped lane keeps its first
    reason. Raises when the record cannot be written (a caller must know the kill did not store)."""
    with session_scope() as session:
        row = session.query(SystemSettingRow).filter_by(key=KILL_KEY).first()
        if row is None:
            session.add(SystemSettingRow(key=KILL_KEY, value=reason.strip() or "tripped"))


def reset() -> None:
    """Clear the kill and store today's ET date as the reset day (the new loss window opens there).
    Raises when the record cannot be written."""
    today = today_et().isoformat()
    with session_scope() as session:
        row = session.query(SystemSettingRow).filter_by(key=KILL_KEY).first()
        if row is not None:
            session.delete(row)
        stamp = session.query(SystemSettingRow).filter_by(key=RESET_KEY).first()
        if stamp is None:
            session.add(SystemSettingRow(key=RESET_KEY, value=today))
        else:
            stamp.value = today


def last_reset() -> date | None:
    """The ET day a human last reset the kill, or None when none was ever stored or it is unreadable."""
    try:
        raw = get_setting_strict(RESET_KEY)
        return date.fromisoformat(raw) if raw else None
    except Exception:
        return None


def _is_lane_open(snapshot: object) -> bool:
    """A lane lot: an opening put whose frozen snapshot carries a lane note and is not a premium
    trial lot (review I-1, 2026-12-23: a trial lot is the trial's whatever else its note says, so
    rows an earlier build tagged with both stay out of the lane's counts and its kill)."""
    snap = snapshot if isinstance(snapshot, dict) else {}
    return (
        bool(snap.get("vrp_lane"))
        and not snap.get("premium_trial")
        and snap.get("strategy") == Strategy.CASH_SECURED_PUT.value
    )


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
