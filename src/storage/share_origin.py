"""Share origin: which book each open share lot belongs to (Mastermind spec section 6A P4 a, lesson
N2; Run 2 foundations Task 11, ruling R-C1).

The ledger's ``book`` tag is right for the options the system sold and for the value, LES and hedge
orders it tagged by ``orderRef``, but it calls an assigned share ``manual`` (the assignment arrives
from the CSV or Flex feed with no order id). Per symbol, the stock executions in time order build
FIFO lots, each with an origin:

* an ``A``-coded buy whose same-instant option leg is a put the wheel sold (a ``fills`` row joined to
  its candidate: underlying, right, strike, expiry) is **wheel**;
* ``orderRef`` ``value:`` / ``les:`` / ``hedge:`` (or the ledger's book tag) is that book;
* ``manual:`` or no ref is **manual**;
* sells: ``repair:`` takes wheel lots first, then manual; a call assignment (an ``A``-coded sell with a
  same-instant call leg) takes wheel lots first; a sell with no ref (TWS), a ``manual:`` ref or an
  ``Ex``-coded exercise takes the wheel and manual lots FIFO and never a value, LES or hedge lot; a
  ``value:`` / ``les:`` / ``hedge:`` sell takes that book's lots only.
* a sell that finds no lot to take (stock held from before the ledger began, or the put exercise that
  precedes the assignment that covers it) is a deficit: the next buy in the same pool covers it first
  and the sold part of the flow takes that buy's origin, so an exercise and its assignment net.

Read-only (``session_scope`` reads only); deterministic tier: it imports no enrichment. A split
the ledger records as a corporate action scales the lots as ``wheel_shares`` does (``split_ratio``).
Shares held short (a deficit never covered) are not shown by ``open_lots``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.storage.db import session_scope
from src.storage.models import (
    BrokerCorporateActionRow,
    BrokerExecutionRow,
    CandidateRow,
    FillRow,
)
from src.storage.wheel_shares import split_ratio

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

Origin = Literal["wheel", "manual", "value", "les", "hedge"]
ContractKey = tuple[str, str, float, date]  # underlying, right, strike, expiry

_PROTECTED: tuple[Origin, ...] = ("value", "les", "hedge")
_BOOK_ORIGINS: tuple[str, ...] = ("value", "les", "hedge")
_REF_ORIGINS = {"value:": "value", "les:": "les", "hedge:": "hedge"}


@dataclass(frozen=True, slots=True)
class Lot:
    """An open share lot: *cost* is the per-share cost of the buy that opened it."""

    symbol: str
    origin: Origin
    qty: float
    cost: float
    opened_at: datetime


@dataclass(frozen=True, slots=True)
class OriginFlow:
    """One origin's share of a stock execution: signed *qty* and *cash* (proceeds plus
    commission, the ledger's signs: a buy is negative cash)."""

    symbol: str
    origin: Origin
    qty: float
    cash: float
    at: datetime


@dataclass(frozen=True, slots=True)
class WheelContracts:
    """The option contracts the wheel sold (``keys``: SELL fills joined to their candidate) and the
    ET dates it traded each one on (``days``: any fill, SELL or BUY)."""

    keys: frozenset[ContractKey]
    days: Mapping[ContractKey, frozenset[date]]


def wheel_contracts() -> WheelContracts:
    """The wheel's option contracts from the ``fills`` table (the system's own orders)."""
    keys: set[ContractKey] = set()
    days: dict[ContractKey, set[date]] = {}
    with session_scope() as s:
        rows = s.execute(
            select(
                CandidateRow.underlying,
                CandidateRow.right,
                CandidateRow.strike,
                CandidateRow.expiry,
                FillRow.action,
                FillRow.filled_at,
            ).join(CandidateRow, CandidateRow.candidate_id == FillRow.candidate_id)
        ).all()
    for underlying, right, strike, expiry, action, filled_at in rows:
        key: ContractKey = (underlying, right, float(strike), expiry)
        if action == "SELL":
            keys.add(key)
        stamp = filled_at if filled_at.tzinfo else filled_at.replace(tzinfo=UTC)
        days.setdefault(key, set()).add(stamp.astimezone(_ET).date())
    return WheelContracts(frozenset(keys), {k: frozenset(v) for k, v in days.items()})


def option_key(row: BrokerExecutionRow) -> ContractKey | None:
    if row.sec_type != "OPT" or row.right is None or row.strike is None or row.expiry is None:
        return None
    return (row.underlying, row.right, float(row.strike), row.expiry)


def option_book(
    row: BrokerExecutionRow,
    wheel_contracts: set[ContractKey] | frozenset[ContractKey],
    wheel_days: Mapping[ContractKey, Iterable[date]] | None = None,
) -> str:
    """The book of an option execution (R-C1): the ledger's tag, with ``system`` read as the wheel,
    except a ``manual``-tagged row (the CSV and Flex rows of N2) whose contract matches a wheel
    fill is the wheel's. With *wheel_days* (the ET dates the wheel traded each contract) the match
    also needs the row's trade date on one of them; without it the contract alone matches."""
    book = row.book
    if book == "system":
        return "wheel"
    if book != "manual":
        return book
    key = option_key(row)
    if key is None or key not in wheel_contracts:
        return "manual"
    if wheel_days is not None and row.trade_date not in set(wheel_days.get(key, ())):
        return "manual"
    return "wheel"


# ---------------------------------------------------------------- the replay


@dataclass(slots=True)
class _Lot:
    origin: Origin
    qty: float
    cost: float
    opened_at: datetime


@dataclass(slots=True)
class _Flow:
    symbol: str
    origin: Origin
    qty: float
    cash: float
    at: datetime


@dataclass(slots=True)
class _Deficit:
    qty: float  # shares still uncovered (positive)
    flow: _Flow  # the sell's flow for them: qty is negative, cash positive
    pool: str


def _pool(origin: Origin) -> str:
    return origin if origin in _PROTECTED else "free"


def _codes(row: BrokerExecutionRow) -> set[str]:
    return {c for c in (row.codes or "").split(";") if c}


def _ref_origin(row: BrokerExecutionRow) -> Origin | None:
    if row.book in _BOOK_ORIGINS:
        return row.book  # type: ignore[return-value]
    ref = row.order_ref or ""
    for prefix, origin in _REF_ORIGINS.items():
        if ref.startswith(prefix):
            return origin  # type: ignore[return-value]
    return None


def _assignment_legs(
    stock: BrokerExecutionRow, options: Mapping[tuple[str, datetime], list[BrokerExecutionRow]]
) -> list[BrokerExecutionRow]:
    """The ``A``-coded option rows on the stock row's underlying at the same instant."""
    if "A" not in _codes(stock):
        return []
    return [o for o in options.get((stock.underlying, stock.trade_time), []) if "A" in _codes(o)]


def _is_wheel_put(legs: list[BrokerExecutionRow], wheel: frozenset[ContractKey]) -> bool:
    return any(o.right == "P" and option_key(o) in wheel for o in legs)


def _replay(
    symbols: list[str] | None, as_of: datetime | None
) -> tuple[dict[str, list[_Lot]], list[_Flow]]:
    wanted = {s.upper() for s in symbols} if symbols is not None else None
    wheel = wheel_contracts().keys
    with session_scope() as s:
        stock_q = select(BrokerExecutionRow).where(
            BrokerExecutionRow.sec_type == "STK", BrokerExecutionRow.superseded_by.is_(None)
        )
        opt_q = select(BrokerExecutionRow).where(
            BrokerExecutionRow.sec_type == "OPT", BrokerExecutionRow.superseded_by.is_(None)
        )
        act_q = select(BrokerCorporateActionRow)
        if wanted is not None:
            stock_q = stock_q.where(BrokerExecutionRow.underlying.in_(sorted(wanted)))
            opt_q = opt_q.where(BrokerExecutionRow.underlying.in_(sorted(wanted)))
            act_q = act_q.where(BrokerCorporateActionRow.underlying.in_(sorted(wanted)))
        if as_of is not None:
            stock_q = stock_q.where(BrokerExecutionRow.trade_time <= as_of)
        stocks = list(
            s.scalars(stock_q.order_by(BrokerExecutionRow.trade_time, BrokerExecutionRow.id))
        )
        options_all = list(s.scalars(opt_q))
        actions = list(s.scalars(act_q))
        s.expunge_all()
    options: dict[tuple[str, datetime], list[BrokerExecutionRow]] = {}
    for o in options_all:
        options.setdefault((o.underlying, o.trade_time), []).append(o)

    # (when, 0 = split | 1 = execution, id, the execution, the split as (symbol, ratio))
    events: list[
        tuple[datetime, int, int, BrokerExecutionRow | None, tuple[str, float] | None]
    ] = []
    for r in stocks:
        events.append((r.trade_time, 1, r.id, r, None))
    for a in actions:
        ratio = split_ratio(a.description or "")
        if a.underlying and ratio:
            at = datetime.combine(a.event_date, datetime.min.time())
            if as_of is None or at <= as_of:
                events.append((at, 0, a.id, None, (a.underlying, ratio)))
    events.sort(key=lambda e: (e[0], e[1], e[2]))

    lots: dict[str, list[_Lot]] = {}
    deficits: dict[str, list[_Deficit]] = {}
    flows: list[_Flow] = []

    for _, _, _, row, split in events:
        if split is not None:
            split_sym, ratio = split
            for lot in lots.get(split_sym, []):
                lot.qty *= ratio
                lot.cost /= ratio
            for d in deficits.get(split_sym, []):
                d.qty *= ratio
            continue
        if row is None:
            continue
        sym = row.underlying
        qty = float(row.quantity)
        cash = float(row.proceeds) + float(row.commission)
        legs = _assignment_legs(row, options)
        if qty > 0:
            origin = _buy_origin(row, legs, wheel)
            _buy(sym, origin, qty, float(row.price), cash, row.trade_time, lots, deficits, flows)
        elif qty < 0:
            _sell(row, legs, -qty, cash, lots, deficits, flows)
    return lots, flows


def _buy_origin(
    row: BrokerExecutionRow, legs: list[BrokerExecutionRow], wheel: frozenset[ContractKey]
) -> Origin:
    ref = _ref_origin(row)
    if ref is not None:
        return ref
    if _is_wheel_put(legs, wheel):
        return "wheel"
    return "manual"


def _buy(
    sym: str,
    origin: Origin,
    qty: float,
    price: float,
    cash: float,
    at: datetime,
    lots: dict[str, list[_Lot]],
    deficits: dict[str, list[_Deficit]],
    flows: list[_Flow],
) -> None:
    """Cover the pool's deficits first (their sold flow takes this origin), the rest is a lot."""
    left = qty
    pool = _pool(origin)
    for d in list(deficits.get(sym, [])):
        if left <= 0:
            break
        if d.pool != pool:
            continue
        cover = min(left, d.qty)
        share = cover / d.qty
        if cover < d.qty:
            part = _Flow(sym, origin, d.flow.qty * share, d.flow.cash * share, d.flow.at)
            flows.append(part)
            d.flow.qty -= part.qty
            d.flow.cash -= part.cash
        else:
            d.flow.origin = origin
        d.qty -= cover
        left -= cover
        if d.qty <= 1e-9:
            deficits[sym].remove(d)
    flows.append(_Flow(sym, origin, qty, cash, at))
    if left > 1e-9:
        lots.setdefault(sym, []).append(_Lot(origin, left, price, at))


def _sell_order(
    row: BrokerExecutionRow, legs: list[BrokerExecutionRow]
) -> list[tuple[Origin, ...]]:
    """The origin passes a sell takes lots by: each pass is FIFO over its origins together."""
    ref = _ref_origin(row)
    if ref is not None:
        return [(ref,)]
    ref_text = row.order_ref or ""
    call_assignment = any(o.right == "C" for o in legs)
    if call_assignment or ref_text.startswith("repair:"):
        return [("wheel",), ("manual",)]
    return [("wheel", "manual")]


def _sell(
    row: BrokerExecutionRow,
    legs: list[BrokerExecutionRow],
    qty: float,
    cash: float,
    lots: dict[str, list[_Lot]],
    deficits: dict[str, list[_Deficit]],
    flows: list[_Flow],
) -> None:
    sym = row.underlying
    left = qty
    taken: dict[Origin, float] = {}
    for origins in _sell_order(row, legs):
        for lot in lots.get(sym, []):
            if left <= 1e-9:
                break
            if lot.origin not in origins:
                continue
            take = min(lot.qty, left)
            lot.qty -= take
            left -= take
            taken[lot.origin] = taken.get(lot.origin, 0.0) + take
    lots[sym] = [lot for lot in lots.get(sym, []) if lot.qty > 1e-9]
    for origin, amount in taken.items():
        share = amount / qty
        flows.append(_Flow(sym, origin, -amount, cash * share, row.trade_time))
    if left > 1e-9:
        pool_origin: Origin = _sell_order(row, legs)[0][0]
        flow = _Flow(sym, pool_origin, -left, cash * left / qty, row.trade_time)
        flows.append(flow)
        deficits.setdefault(sym, []).append(_Deficit(left, flow, _pool(pool_origin)))


# ---------------------------------------------------------------- the readers


def open_lots(
    symbols: list[str] | None = None, *, as_of: datetime | None = None
) -> dict[str, list[Lot]]:
    """The open lots per symbol, oldest first, as of *as_of* (naive UTC; everything when None)."""
    lots, _ = _replay(symbols, as_of)
    return {
        sym: [Lot(sym, x.origin, x.qty, x.cost, x.opened_at) for x in rows]
        for sym, rows in sorted(lots.items())
        if rows
    }


def shares_by_origin(symbols: list[str] | None = None) -> dict[str, dict[Origin, float]]:
    """The open shares per symbol, split by origin."""
    out: dict[str, dict[Origin, float]] = {}
    for sym, rows in open_lots(symbols).items():
        by: dict[Origin, float] = {}
        for lot in rows:
            by[lot.origin] = by.get(lot.origin, 0.0) + lot.qty
        out[sym] = by
    return out


def stock_flows(since: datetime, until: datetime) -> list[OriginFlow]:
    """Every stock execution's flow in ``(since, until]`` (naive UTC) split by the origin of the
    lots it opened or closed, oldest first. Buys are negative cash, sells positive.

    The window opens after *since*: ``open_lots(as_of=since)`` already holds an execution at that
    very instant (its lots are opened or sold), so a flow at *since* would be counted twice by the
    scoreboard, once as cash and once in the lots held at the start (audit A11-F01)."""
    _, flows = _replay(None, until)
    return sorted(
        (
            OriginFlow(f.symbol, f.origin, f.qty, f.cash, f.at)
            for f in flows
            if since < f.at <= until and abs(f.qty) > 1e-9
        ),
        key=lambda f: (f.at, f.symbol),
    )
