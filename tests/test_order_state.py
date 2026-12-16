"""``src/ibkr/order_state.py``: an order is recorded gone only when the broker says so.

ib_async marks a Trade ``Cancelled`` on any non-warning error, including the one IBKR sends for a
refused *price change*, where the order is still live. ``settle_terminal`` therefore never trusts
the library's word for a terminal state: it asks the broker's open orders (audit 2026-12-15, S-1,
rulings R-1 and R-2).
"""

from __future__ import annotations

import ast
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.ibkr.order_state import Settled, broker_lists_order, settle_terminal

_DONE = {"Filled", "Cancelled", "ApiCancelled", "Inactive"}


class FakeTrade:
    """The part of an ib_async ``Trade`` the module reads."""

    def __init__(
        self,
        status: str = "Submitted",
        *,
        filled: float = 0.0,
        order_id: int = 7,
        perm_id: int = 0,
    ) -> None:
        self.order = SimpleNamespace(orderId=order_id, permId=perm_id)
        self.orderStatus = SimpleNamespace(status=status, filled=filled, avgFillPrice=0.0)

    def isDone(self) -> bool:
        return self.orderStatus.status in _DONE


class FakeIB:
    """``cancelOrder`` records the call (and may flip the trade's status); ``reqOpenOrdersAsync``
    answers from *script*, called with the lookup number (1-based): a list of trades, or an
    exception to raise."""

    def __init__(self, script: Any = None, *, on_cancel: Any = None) -> None:
        self.script = script or (lambda n: [])
        self.on_cancel = on_cancel
        self.cancels: list[Any] = []
        self.lookups = 0
        self.in_flight = 0
        self.max_in_flight = 0

    def cancelOrder(self, order: Any) -> None:
        self.cancels.append(order)
        if self.on_cancel is not None:
            self.on_cancel(order)

    async def reqOpenOrdersAsync(self) -> list[Any]:
        self.lookups += 1
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0)
            out = self.script(self.lookups)
            if isinstance(out, BaseException):
                raise out
            return out
        finally:
            self.in_flight -= 1


def _listed(trade: FakeTrade) -> Any:
    return lambda n: [trade]


async def test_settle_confirms_a_filled_trade_without_a_lookup():
    trade = FakeTrade("Filled", filled=3.0)
    ib = FakeIB()
    out = await settle_terminal(ib, trade)
    assert out.confirmed_done is True
    assert out.status == "Filled" and out.filled == 3.0
    assert ib.lookups == 0 and ib.cancels == []


async def test_settle_keeps_a_rejected_modify_as_working():
    """The library says Cancelled (a refused re-price) but the broker still lists the order:
    cancel it for real, and if the broker keeps listing it, do not call it gone."""
    trade = FakeTrade("Submitted", order_id=1020)
    ib = FakeIB(
        _listed(trade), on_cancel=lambda o: setattr(trade.orderStatus, "status", "Cancelled")
    )
    out = await settle_terminal(ib, trade, cancel_wait_s=0.05, poll_s=0.01)
    assert out.confirmed_done is False
    assert "still listed" in out.detail
    assert out.detail.startswith("cancel not confirmed")
    assert len(ib.cancels) == 2  # once for the timeout, once more after the broker still listed it


async def test_settle_cancels_a_library_cancelled_order_the_broker_still_lists_once():
    """A trade the library already reads Cancelled needs no first cancel: the lookup comes first,
    and only a listed order is cancelled."""
    trade = FakeTrade("Cancelled", order_id=1020)
    ib = FakeIB(_listed(trade))
    out = await settle_terminal(ib, trade, cancel_wait_s=0.05, poll_s=0.01)
    assert out.confirmed_done is False and "still listed" in out.detail
    assert len(ib.cancels) == 1


async def test_settle_confirms_a_genuine_cancel_without_sending_another():
    trade = FakeTrade("Cancelled")
    ib = FakeIB()  # the broker lists nothing
    out = await settle_terminal(ib, trade)
    assert out.confirmed_done is True
    assert ib.cancels == [] and ib.lookups == 1


async def test_settle_confirms_when_the_broker_no_longer_lists_it():
    trade = FakeTrade("Cancelled", order_id=9)
    ib = FakeIB(lambda n: [trade] if n == 1 else [])
    out = await settle_terminal(ib, trade, cancel_wait_s=0.5, poll_s=0.01)
    assert out.confirmed_done is True
    assert len(ib.cancels) == 1 and ib.lookups == 2


async def test_settle_polls_the_broker_while_the_cancel_takes_effect():
    """Right after the cancel the broker still lists the order for a moment; the module keeps
    looking until the cancel window ends before it gives up."""
    trade = FakeTrade("Cancelled", order_id=9)
    ib = FakeIB(lambda n: [trade] if n <= 3 else [])
    out = await settle_terminal(ib, trade, cancel_wait_s=1.0, poll_s=0.01)
    assert out.confirmed_done is True
    assert ib.lookups == 4 and len(ib.cancels) == 1


async def test_settle_treats_a_failed_lookup_as_working():
    trade = FakeTrade("Cancelled")
    ib = FakeIB(lambda n: ConnectionError("gateway flap"))
    out = await settle_terminal(ib, trade)
    assert out.confirmed_done is False
    assert out.detail.startswith("cancel not confirmed")
    assert "could not be read" in out.detail
    assert ib.cancels == []  # nothing to cancel against an unknown book


async def test_settle_treats_a_hung_lookup_as_working():
    trade = FakeTrade("Cancelled")

    async def hang() -> list[Any]:
        await asyncio.sleep(3600)
        return []

    ib = FakeIB()
    ib.reqOpenOrdersAsync = hang  # type: ignore[method-assign]
    out = await settle_terminal(ib, trade, lookup_timeout_s=0.05)
    assert out.confirmed_done is False and "could not be read" in out.detail


async def test_settle_reports_a_partial_fill_on_a_rejected_modify():
    """The broker filled part, then refused the next price: the filled quantity must reach the
    caller so the row can end ``partial`` and not ``submitted`` with zero."""
    trade = FakeTrade("Cancelled", filled=2.0)
    ib = FakeIB(_listed(trade))
    out = await settle_terminal(ib, trade, cancel_wait_s=0.05, poll_s=0.01)
    assert out.confirmed_done is False
    assert out.filled == 2.0


async def test_settle_sees_a_fill_that_lands_while_it_cancels():
    trade = FakeTrade("Submitted", filled=0.0)

    def fill(_order: Any) -> None:
        trade.orderStatus.status = "Filled"
        trade.orderStatus.filled = 4.0

    ib = FakeIB(on_cancel=fill)
    out = await settle_terminal(ib, trade, cancel_wait_s=0.5, poll_s=0.01)
    assert out.confirmed_done is True and out.status == "Filled" and out.filled == 4.0
    assert ib.lookups == 0


async def test_settle_waits_for_a_pending_cancel_before_it_asks():
    """A Submitted trade is cancelled and the library's own confirmation is awaited first."""
    trade = FakeTrade("Submitted")
    ib = FakeIB()

    def cancel(_order: Any) -> None:
        trade.orderStatus.status = "PendingCancel"
        asyncio.get_running_loop().call_later(
            0.03, lambda: setattr(trade.orderStatus, "status", "Cancelled")
        )

    ib.on_cancel = cancel
    out = await settle_terminal(ib, trade, cancel_wait_s=1.0, poll_s=0.01)
    assert out.confirmed_done is True and out.status == "Cancelled"
    assert len(ib.cancels) == 1


async def test_broker_lists_order_matches_on_perm_id():
    other = FakeTrade(order_id=99, perm_id=555)
    ib = FakeIB(lambda n: [other])
    assert await broker_lists_order(ib, 7, 555) is True
    assert await broker_lists_order(ib, 7, 556) is False
    assert await broker_lists_order(ib, 99, None) is True


async def test_broker_lists_order_without_an_identifier_is_unknown():
    ib = FakeIB()
    assert await broker_lists_order(ib, 0, None) is None
    assert ib.lookups == 0


async def test_broker_lists_order_is_none_when_the_lookup_fails():
    ib = FakeIB(lambda n: TimeoutError("slow"))
    assert await broker_lists_order(ib, 7, None) is None


async def test_lookups_on_one_connection_never_overlap():
    """ib_async keeps one request slot for ``openOrders``: a second concurrent request would
    orphan the first, which would then read as a failed lookup."""
    ib = FakeIB()
    a, b = await asyncio.gather(broker_lists_order(ib, 1, None), broker_lists_order(ib, 2, None))
    assert (a, b) == (False, False)
    assert ib.max_in_flight == 1


def test_settled_is_a_frozen_record():
    s = Settled(True, "Filled", 1.0, "filled")
    try:
        s.confirmed_done = False  # type: ignore[misc]
    except AttributeError:
        return
    raise AssertionError("Settled must be frozen")


def test_order_state_imports_only_ib_async_and_stdlib():
    path = Path(__file__).resolve().parents[1] / "src" / "ibkr" / "order_state.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    allowed = set(sys.stdlib_module_names) | {"ib_async"}
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.level == 0, "no relative imports"
            found.add(node.module.split(".")[0])
    assert found <= allowed, f"unexpected imports: {sorted(found - allowed)}"
