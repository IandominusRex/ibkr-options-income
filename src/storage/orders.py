"""Order-creation idempotency helpers.

The deterministic ``candidate_id`` (hash of strategy/underlying/right/strike/expiry)
means every scan of the same option produces the same id. The 15-minute automated
intraday loop therefore regenerates identical candidates each cycle; without a guard,
each cycle would mint a fresh approval + order and stack a duplicate position on top of
one that is already working or filled (for covered calls — which bypass the cumulative
exposure gates — this ends in naked short calls).

``has_active_order`` is the single chokepoint both order-creation paths consult
(``sender._auto_queue_candidates`` for automated mode, ``approval_service._process_button``
for manual approvals).
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.common.schemas import OrderState, PositionSnapshot, Strategy
from src.storage.db import session_scope
from src.storage.models import CandidateRow, FillRow, OrderRow

_ET = ZoneInfo("America/New_York")

# States in which a prior order for the same candidate makes a new order a duplicate:
# still working (QUEUED/SUBMITTED) or already executed (FILLED/PARTIAL). Terminal
# failures (CANCELLED/REJECTED) are NOT included — a candidate that was TTL-cancelled or
# transiently re-gate-rejected may legitimately be re-proposed on a later scan.
_ACTIVE_ORDER_STATES = (
    OrderState.QUEUED,
    OrderState.SUBMITTED,
    OrderState.FILLED,
    OrderState.PARTIAL,
)


def has_active_order(session: Session, candidate_id: str) -> bool:
    """Return True if an open or already-filled order exists for *candidate_id*.

    Note: this is an application-level check, not atomic across concurrent callers.
    It closes the realistic stacking path (the sequential 15-min loop, and repeat
    manual approvals of the same re-surfaced candidate). The remaining race — two
    concurrent callbacks for two *different* approvals of the same candidate — is
    bounded by ``OrderRow.approval_id`` uniqueness only when they share an approval;
    a partial unique index on ``candidate_id`` would close it fully.
    """
    count = session.execute(
        select(func.count())
        .select_from(OrderRow)
        .where(
            OrderRow.candidate_id == candidate_id,
            OrderRow.state.in_(_ACTIVE_ORDER_STATES),
        )
    ).scalar_one()
    return count > 0


def active_order_for(session: Session, candidate_id: str) -> OrderRow | None:
    """The most recent active order for *candidate_id*, or None.

    The row-level companion to ``has_active_order`` (same active-state set). M5 Task 5.1's
    ``roll_request`` drain handler uses it to link a ``roll_already_working`` receipt to the
    approval the working order came from — ``has_active_order`` answers the yes/no, this
    returns the row whose ``approval_id`` the receipt links to. Ordered newest-first so a
    candidate with a filled order followed by a fresh re-queue still links to the live one.
    """
    return session.execute(
        select(OrderRow)
        .where(
            OrderRow.candidate_id == candidate_id,
            OrderRow.state.in_(_ACTIVE_ORDER_STATES),
        )
        .order_by(OrderRow.created_at.desc(), OrderRow.id.desc())
        .limit(1)
    ).scalar_one_or_none()


# States in which an order may still reach the broker: queued (not sent yet), submitted (working)
# and partial. A PARTIAL row is working only while its cancel is unconfirmed (Section A, ruling
# R-1: the detail starts ``cancel not confirmed``); a partial whose rest the broker confirmed
# cancelled has nothing left in flight.
_WORKING_STATES = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.PARTIAL)
_UNCONFIRMED_CANCEL = "cancel not confirmed"


def count_orders_at_broker() -> int:
    """Orders that may be working at IBKR right now: submitted, or a partial whose cancel is not
    confirmed. A queued order has not been sent; a confirmed partial has nothing left."""
    with session_scope() as s:
        rows = (
            s.query(OrderRow.state, OrderRow.detail)
            .filter(OrderRow.state.in_([OrderState.SUBMITTED, OrderState.PARTIAL]))
            .all()
        )
    return sum(
        1
        for state, detail in rows
        if state == OrderState.SUBMITTED or (detail or "").startswith(_UNCONFIRMED_CANCEL)
    )


def _unfilled(row: OrderRow, total: float) -> float:
    """What *row* may still fill: the whole order less its fills, but nothing for a partial whose
    cancel the broker confirmed (its fills are already positions or shares)."""
    if row.state == OrderState.PARTIAL and not (row.detail or "").startswith(_UNCONFIRMED_CANCEL):
        return 0.0
    return max(0.0, total - float(row.filled_qty or 0.0))


def _working_rows(session: Session, underlying: str) -> list[OrderRow]:
    """The orders that may still reach the broker for *underlying*, with a frozen snapshot."""
    sym = underlying.upper()
    rows = session.execute(select(OrderRow).where(OrderRow.state.in_(_WORKING_STATES))).scalars()
    return [
        r
        for r in rows
        if isinstance(r.snapshot, dict) and str(r.snapshot.get("underlying", "")).upper() == sym
    ]


def working_stock_sell_shares(session: Session, underlying: str) -> float:
    """Shares of *underlying* that stock SELL orders (a ``/sell``, a repair trim, an LES exit)
    may still sell: QUEUED, SUBMITTED, or PARTIAL with an unconfirmed cancel, quantity less
    filled. A covered call is not written over shares that are on their way out (O1-F01)."""
    total = 0.0
    for r in _working_rows(session, underlying):
        snap = r.snapshot or {}
        if str(snap.get("side", "")).upper() == "SELL":
            total += _unfilled(r, float(snap.get("qty") or 0))
    return total


def working_short_call_contracts(
    session: Session,
    underlying: str,
    *,
    exclude_order_id: int | None = None,
    exclude_order_ids: Collection[int] = (),
) -> int:
    """Covered-call contracts of *underlying* that are opening orders still in flight (QUEUED,
    SUBMITTED, or PARTIAL with an unconfirmed cancel), contracts less filled. They are not in the
    broker's positions yet, so a share sale that ignores them can leave the call naked (O1-F01).
    Rolls are left out (a roll swaps one short for another). *exclude_order_id* / *exclude_order_ids*
    leave out the order being sent, or this pass's own batch."""
    skip = set(exclude_order_ids)
    if exclude_order_id is not None:
        skip.add(exclude_order_id)
    total = 0
    for r in _working_rows(session, underlying):
        snap = r.snapshot or {}
        if r.id in skip or snap.get("strategy") != Strategy.COVERED_CALL.value:
            continue
        total += int(_unfilled(r, float(snap.get("contracts") or 0)))
    return total


def open_short_candidate_id(
    session: Session, underlying: str, right: str, strike: float, expiry: date
) -> str | None:
    """The system short a buy-to-close of this exact contract closes, or None.

    A close's ``OrderRow`` carries a synthetic ``close:`` id (the idempotency key), but its
    BUY ``FillRow`` belongs on the candidate that SOLD the contract: the verdict-ledger
    reconciler and ``/pnl/system`` pair a short's fills by ``candidate_id``, so a debit filed
    under the synthetic id is invisible to both (2026-10: five profit-take closes read as
    still open). Picks the most recently sold candidate that is still net short
    (Σ SELL − Σ BUY > 0); None when the system never sold it (a hand-opened short).
    """
    rows = session.execute(
        select(CandidateRow.candidate_id, CandidateRow.strike, FillRow.action, FillRow.filled_qty)
        .join(FillRow, FillRow.candidate_id == CandidateRow.candidate_id)
        .where(
            CandidateRow.underlying == underlying,
            CandidateRow.right == right[:1].upper(),
            CandidateRow.expiry == expiry,
        )
        .order_by(FillRow.filled_at)
    ).all()
    net: dict[str, float] = {}
    for candidate_id, cand_strike, action, qty in rows:
        if abs((cand_strike or 0.0) - strike) >= 1e-3:
            continue
        sign = -1.0 if (action or "SELL").upper() == "BUY" else 1.0
        net[candidate_id] = net.get(candidate_id, 0.0) + sign * (qty or 0.0)
    open_ids = [cid for cid, q in net.items() if q > 0]
    return open_ids[-1] if open_ids else None


def position_opened_at(pos: PositionSnapshot) -> datetime | None:
    """Return when this short option position was opened, or None.

    The latest entry fill for the contract; failing that, the latest working/filled order —
    IBKR reports the position before the executor records its fill (2026-10-01: GOOGL showed
    up two minutes before its FillRow). None for a position with no order on record (e.g.
    opened by hand in TWS). Shared by the intraday monitor's alert policy and the DTE-keyed
    profit-take schedule, so both agree on a position's entry DTE.
    """
    if pos.strike is None or pos.expiry is None or pos.right is None:
        return None
    contract_match = (
        CandidateRow.underlying == (pos.underlying or pos.symbol),
        CandidateRow.strike == pos.strike,
        CandidateRow.expiry == pos.expiry,
        CandidateRow.right == pos.right.value,
    )
    with session_scope() as session:
        row = (
            session.query(FillRow.filled_at)
            .join(CandidateRow, CandidateRow.candidate_id == FillRow.candidate_id)
            .filter(*contract_match, FillRow.action == "SELL")
            .order_by(FillRow.filled_at.desc())
            .first()
        )
        if row is None:
            row = (
                session.query(OrderRow.created_at)
                .join(CandidateRow, CandidateRow.candidate_id == OrderRow.candidate_id)
                .filter(
                    *contract_match,
                    OrderRow.state.in_(
                        [OrderState.SUBMITTED, OrderState.PARTIAL, OrderState.FILLED]
                    ),
                )
                .order_by(OrderRow.created_at.desc())
                .first()
            )
    if row is None or row[0] is None:
        return None
    opened: datetime = row[0]
    return opened if opened.tzinfo else opened.replace(tzinfo=UTC)


def entry_dte(pos: PositionSnapshot, opened_at: datetime | None) -> int | None:
    """The position's DTE on the ET date it was opened, or None when unknown."""
    if opened_at is None or pos.expiry is None:
        return None
    return (pos.expiry - opened_at.astimezone(_ET).date()).days
