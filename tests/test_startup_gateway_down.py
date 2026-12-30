"""A service started while the Gateway is down picks the connection up by itself.

Before 2026-12-30 ``AutoReconnect`` was attached only after a connection had succeeded once, so a
service started before the Gateway ran with no scans and no orders until somebody restarted it.
"""

from __future__ import annotations

import asyncio
import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.ibkr.connection import AutoReconnect, connect_or_watch


class _FakeIB:
    """Refuses ``fail_times`` connects, then connects. No mocks of the code under test."""

    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.calls = 0
        self.connected = False
        self.market_data_type: int | None = None
        self.disconnectedEvent = _Event()

    def isConnected(self) -> bool:  # noqa: N802 - ib_async's name
        return self.connected

    async def connectAsync(self, *_a: object, **_k: object) -> None:  # noqa: N802
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionRefusedError("refused")
        self.connected = True

    def reqMarketDataType(self, kind: int) -> None:  # noqa: N802
        self.market_data_type = kind


class _Event:
    def __init__(self) -> None:
        self.handlers: list = []

    def __iadd__(self, fn: object) -> _Event:
        self.handlers.append(fn)
        return self

    def __isub__(self, fn: object) -> _Event:
        self.handlers.remove(fn)
        return self


async def _until(cond, timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.005)


async def _connect(ib: _FakeIB) -> AutoReconnect:
    return await connect_or_watch(
        ib,  # type: ignore[arg-type]
        "127.0.0.1",
        4002,
        14,
        timeout=1.0,
        label="exec",
        market_data_type=2,
        retries=2,
        backoff_base=0.001,
    )


async def test_a_gateway_that_is_down_at_start_is_picked_up_later() -> None:
    ib = _FakeIB(fail_times=3)  # both startup attempts and one more
    rc = await _connect(ib)
    assert not ib.connected  # start-up did not wait for the Gateway
    try:
        await _until(ib.isConnected)
        assert ib.calls == 4 and ib.market_data_type == 2
    finally:
        rc.stop()


async def test_a_gateway_that_is_up_at_start_connects_at_once() -> None:
    ib = _FakeIB(fail_times=0)
    rc = await _connect(ib)
    try:
        assert ib.connected and ib.calls == 1
        await asyncio.sleep(0.02)
        assert ib.calls == 1  # no reconnect loop was started
        assert len(ib.disconnectedEvent.handlers) == 1  # and a later drop is still caught
    finally:
        rc.stop()


async def test_stopping_before_the_gateway_came_back_ends_the_wait() -> None:
    ib = _FakeIB(fail_times=10_000)
    rc = await _connect(ib)
    rc.stop()
    await asyncio.sleep(0.05)
    seen = ib.calls
    await asyncio.sleep(0.05)
    assert ib.calls == seen


async def test_fills_are_recovered_once_when_the_connection_arrives_late() -> None:
    from src.notify import approval_service as svc

    ib = _FakeIB(fail_times=0)
    recover = AsyncMock()
    with patch.object(svc, "_reconcile_fills", new=recover):
        task = asyncio.create_task(
            svc._recover_fills_when_connected(ib, MagicMock(), "1", poll_s=0.005)  # type: ignore[arg-type]
        )
        await asyncio.sleep(0.03)
        recover.assert_not_awaited()
        ib.connected = True
        await asyncio.wait_for(task, timeout=2)
    recover.assert_awaited_once()


async def test_a_failed_late_recovery_does_not_raise() -> None:
    from src.notify import approval_service as svc

    ib = _FakeIB(fail_times=0)
    ib.connected = True
    with patch.object(svc, "_reconcile_fills", new=AsyncMock(side_effect=RuntimeError("socket"))):
        await svc._recover_fills_when_connected(ib, MagicMock(), "1", poll_s=0.005)  # type: ignore[arg-type]


def test_the_service_starts_its_loops_whatever_the_gateway_answers() -> None:
    """``_run_service`` needs Telegram and IBKR, so (as the autonomy enforcement is) the wiring is
    pinned textually: both connections go through ``connect_or_watch`` and no loop is conditional
    on the first connect."""
    from src.notify import approval_service as svc

    src = inspect.getsource(svc._run_service)
    assert src.count("connect_or_watch(") == 2
    assert "connect_with_retry(" not in src
    assert "ib is not None" not in src and "ib_scan is not None" not in src


@pytest.mark.parametrize("down", ["ib_exec", "ib_scan"])
async def test_a_close_tap_with_the_broker_down_says_so(down: str) -> None:
    """A dropped connection lists no positions; that must not read as 'no longer open'."""
    from src.notify import approval_service as svc

    ctx = MagicMock()
    ctx.bot_data = {"ib_exec": MagicMock(), "ib_scan": MagicMock()}
    ctx.bot_data[down].isConnected.return_value = False
    upd = MagicMock()
    upd.callback_query.data = "close_short:4242"
    upd.callback_query.answer = AsyncMock()
    upd.callback_query.edit_message_text = AsyncMock()
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[]),
    ):
        await svc.handle_close_short(upd, ctx)
    text = upd.callback_query.edit_message_text.await_args.args[0]
    assert "Broker not connected" in text


async def test_a_command_sees_no_broker_while_the_connection_is_down() -> None:
    """``roll_request`` on a dropped connection used to answer ``position_not_found``."""
    from src.notify import command_drain
    from src.storage.app_commands import enqueue_command
    from src.storage.db import session_scope

    seen: list[object] = []
    with session_scope() as s:
        enqueue_command(s, kind="probe", payload={}, requested_by="test", confirm_token=None)
    down, up = MagicMock(), MagicMock()
    down.isConnected.return_value = False
    with patch.dict(command_drain.HANDLERS, {"probe": lambda *, ib, **_: seen.append(ib)}):
        await command_drain.drain_once(down, AsyncMock(), "1")
        with session_scope() as s:
            enqueue_command(
                s, kind="probe", payload={"n": 2}, requested_by="test", confirm_token=None
            )
        await command_drain.drain_once(up, AsyncMock(), "1")
    assert seen == [None, up]
