"""Broker-confirmed terminal order state (audit 2026-12-15, S-1; rulings R-1 and R-2).

ib_async sets a ``Trade`` to ``Cancelled`` on any non-warning error for its order id, including the
error IBKR returns for a refused *modification* (``Duplicate order id``, 2026-10-23: a HIMS roll).
The library's own comment in ``wrapper.error`` says the order is then still live. An executor that
records that state as a cancel lets the next cycle send a second order for the same contract, and
both can fill. The same holds for our own cancel on a slow or dropped socket (``PendingCancel`` is
not ``Cancelled``).

:func:`settle_terminal` is the one routine every executor asks before it records an order as
cancelled or rejected. It never takes the library's word for it:

1. a trade the library reads ``Filled`` is final (no lookup);
2. otherwise it cancels the order if the library still reads it as working, waits ``cancel_wait_s``
   for the library to confirm, then asks the **broker's** open orders (``reqOpenOrdersAsync``,
   bounded at ``lookup_timeout_s``);
3. an order the broker still lists is cancelled once more and the broker's list is read again until
   the order is gone or ``cancel_wait_s`` has passed;
4. ``confirmed_done`` is True only for a filled trade or when the broker's list was read and does not
   hold the order. A failed or timed-out lookup, or an order still listed, is **not** confirmed
   (R-1): the caller keeps the row ``submitted`` (``partial`` when ``filled`` > 0), says
   ``cancel not confirmed`` in its detail and alerts, exactly as ``stock_orders.py`` does.

The waits are module constants, not configuration: they bound one call and size nothing (R-2). No
database access here: the caller owns its row. Imports only ``ib_async`` and the standard library, so
the spreads and hedge executors may use it.
"""

from __future__ import annotations

import asyncio
import logging
import weakref
from dataclasses import dataclass
from typing import Any

from ib_async import OrderStatus

log = logging.getLogger(__name__)

CANCEL_WAIT_SECONDS = 5.0
LOOKUP_TIMEOUT_SECONDS = 10.0
POLL_SECONDS = 0.25

_UNREAD = "cancel not confirmed: the broker's open orders could not be read"
_STILL_LISTED = "cancel not confirmed: still listed at the broker after a second cancel"
_GONE = "the broker no longer lists the order"

# ib_async keeps one request slot per key, and ``reqOpenOrdersAsync`` always uses ``openOrders``: a
# second request while one is in flight replaces the first, which then never resolves. One lookup
# at a time per connection.
_LOOKUP_LOCKS: weakref.WeakKeyDictionary[Any, asyncio.Lock] = weakref.WeakKeyDictionary()


@dataclass(frozen=True)
class Settled:
    """What the broker says about an order that has stopped working.

    ``confirmed_done``: the order is filled, or the broker's open-order list was read and does not
    hold it. ``status`` and ``filled`` are the library's last word (``filled`` is what the caller
    books: a part-fill survives a refused re-price). ``detail`` starts ``cancel not confirmed`` when
    ``confirmed_done`` is False."""

    confirmed_done: bool
    status: str
    filled: float
    detail: str


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _as_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _is_filled(trade: Any) -> bool:
    return str(getattr(trade.orderStatus, "status", "") or "") == OrderStatus.Filled


def _settled(trade: Any, confirmed: bool, detail: str) -> Settled:
    return Settled(
        confirmed_done=confirmed,
        status=str(getattr(trade.orderStatus, "status", "") or ""),
        filled=_as_float(getattr(trade.orderStatus, "filled", 0.0)),
        detail=detail,
    )


def _lookup_lock(ib: Any) -> asyncio.Lock | None:
    try:
        lock = _LOOKUP_LOCKS.get(ib)
        if lock is None:
            lock = _LOOKUP_LOCKS[ib] = asyncio.Lock()
        return lock
    except (
        TypeError
    ):  # not hashable / not weak-referenceable: no serialisation, the lookup still bounds
        return None


async def broker_lists_order(
    ib: Any,
    order_id: int,
    perm_id: int | None,
    *,
    timeout_s: float = LOOKUP_TIMEOUT_SECONDS,
) -> bool | None:
    """True when the broker's open orders hold this order (matched on ``orderId`` or ``permId``),
    False when the list was read and does not, None when it could not be read in ``timeout_s`` (a
    flapping Gateway, a timeout) or the order has no identifier to look for. None is never "gone"."""
    if not order_id and not perm_id:
        return None
    lock = _lookup_lock(ib)
    try:
        if lock is None:
            trades = await asyncio.wait_for(ib.reqOpenOrdersAsync(), timeout=timeout_s)
        else:
            async with lock:
                trades = await asyncio.wait_for(ib.reqOpenOrdersAsync(), timeout=timeout_s)
    except Exception as exc:  # TimeoutError, ConnectionError, a dead socket: all "unknown"
        log.warning(
            "order lookup: the broker's open orders could not be read (%s: %s)",
            type(exc).__name__,
            exc,
        )
        return None
    for trade in trades or []:
        order = getattr(trade, "order", None)
        if order is None:
            continue
        if order_id and _as_int(getattr(order, "orderId", 0)) == order_id:
            return True
        if perm_id and _as_int(getattr(order, "permId", 0)) == perm_id:
            return True
    return False


async def _wait_done(trade: Any, seconds: float, poll_s: float) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while not trade.isDone():
        if loop.time() >= deadline:
            return False
        await asyncio.sleep(poll_s)
    return True


def _cancel(ib: Any, order: Any) -> None:
    """Send ``cancelOrder``; a dropped socket here is logged, never raised: the lookup that follows
    decides what is true."""
    try:
        ib.cancelOrder(order)
    except Exception:
        log.warning("order cancel could not be sent", exc_info=True)


async def _poll_until_gone(
    ib: Any,
    order_id: int,
    perm_id: int | None,
    window_s: float,
    lookup_timeout_s: float,
    poll_s: float,
) -> bool | None:
    """Read the broker's list until the order is gone, the list cannot be read, or the window ends
    with the order still there (True)."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + window_s
    while True:
        listed = await broker_lists_order(ib, order_id, perm_id, timeout_s=lookup_timeout_s)
        if listed is not True:
            return listed
        if loop.time() >= deadline:
            return True
        await asyncio.sleep(poll_s)


async def settle_terminal(
    ib: Any,
    trade: Any,
    *,
    cancel_wait_s: float = CANCEL_WAIT_SECONDS,
    lookup_timeout_s: float = LOOKUP_TIMEOUT_SECONDS,
    poll_s: float = POLL_SECONDS,
) -> Settled:
    """Cancel *trade*'s order if it is still working and report whether the broker confirms it is
    gone. Never raises (task cancellation aside). See the module docstring for the rules."""
    if _is_filled(trade):
        return _settled(trade, True, "filled")
    order = trade.order
    if not trade.isDone():
        _cancel(ib, order)
        await _wait_done(trade, cancel_wait_s, poll_s)
        if _is_filled(trade):
            return _settled(trade, True, "filled while the cancel was in flight")

    order_id = _as_int(getattr(order, "orderId", 0))
    perm_id = _as_int(getattr(order, "permId", 0)) or None
    listed = await broker_lists_order(ib, order_id, perm_id, timeout_s=lookup_timeout_s)
    if listed is True:
        # The library says it is over (a refused re-price sets ``Cancelled``) but the broker holds
        # the order: cancel it for real, then watch the broker's list until it is gone.
        _cancel(ib, order)
        listed = await _poll_until_gone(
            ib, order_id, perm_id, cancel_wait_s, lookup_timeout_s, poll_s
        )
        if listed is True:
            log.warning(
                "order %s (permId %s) is still listed at the broker after a second cancel",
                order_id,
                perm_id,
            )
            return _settled(trade, False, _STILL_LISTED)
    if listed is None:
        return _settled(trade, False, _UNREAD)
    if _is_filled(trade):
        return _settled(trade, True, "filled")
    return _settled(trade, True, _GONE)
