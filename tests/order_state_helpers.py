"""Shared fakes for the executors' broker-confirmation tests (audit 2026-12-15, Section A).

``ScriptedTrade`` is an ib_async ``Trade`` the test steers (status, fill count). ``fast_settle``
gives an executor module's ``settle_terminal`` short waits so a case where the broker keeps
listing an order does not spend the production five seconds. ``fast_sleep`` replaces
``asyncio.sleep`` with one that only yields, for executors whose loops nap for a second.
"""

from __future__ import annotations

import asyncio
import functools
from types import SimpleNamespace
from typing import Any

import pytest

DONE_STATES = {"Filled", "Cancelled", "ApiCancelled", "Inactive"}


class ScriptedTrade:
    """The attributes of an ib_async ``Trade`` the executors read."""

    def __init__(
        self,
        status: str = "Submitted",
        *,
        filled: float = 0.0,
        avg: float = 0.0,
        order_id: int = 42,
        perm_id: int = 0,
    ) -> None:
        self.order = SimpleNamespace(
            orderId=order_id, permId=perm_id, lmtPrice=None, orderRef="", action="SELL"
        )
        self.orderStatus = SimpleNamespace(status=status, filled=filled, avgFillPrice=avg)
        self.fills: list[Any] = []

    def isDone(self) -> bool:
        return self.orderStatus.status in DONE_STATES

    def set(self, status: str, *, filled: float | None = None, avg: float | None = None) -> None:
        self.orderStatus.status = status
        if filled is not None:
            self.orderStatus.filled = filled
        if avg is not None:
            self.orderStatus.avgFillPrice = avg


def fast_settle(monkeypatch: pytest.MonkeyPatch, module_path: str) -> None:
    """Short ``settle_terminal`` waits in *module_path* (its imported name is replaced)."""
    from src.ibkr import order_state

    monkeypatch.setattr(
        f"{module_path}.settle_terminal",
        functools.partial(order_state.settle_terminal, cancel_wait_s=0.05, poll_s=0.005),
    )


def fast_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """``asyncio.sleep`` that only yields to the loop (it is the one module attribute every
    executor and ``order_state`` share, so one patch covers all of them)."""
    real = asyncio.sleep

    async def _nap(_seconds: float = 0, *_a: Any, **_k: Any) -> None:
        await real(0)

    monkeypatch.setattr(asyncio, "sleep", _nap)
