"""Intraday-loop wiring for the automatic Gateway restart on an Error 10197 block.

The restart mechanics themselves are covered in tests/test_gateway_control.py; this checks
that the loop calls them only for 10197, reports the outcome, and skips the scan-socket
reconnect once a restart has already dropped every socket.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from src.ibkr.market_data import ProbeHealth
from src.ops.gateway_control import RestartOutcome


def _db_setup(tmp_path, monkeypatch) -> None:
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()


def _blocked_texts(bot: AsyncMock) -> list[str]:
    return [
        c.kwargs["text"]
        for c in bot.send_message.call_args_list
        if "Scan blocked" in c.kwargs.get("text", "")
    ]


async def _run_one_blocked_cycle(probe: ProbeHealth, restart_result: tuple[str, bool]):
    """Drive _intraday_scan_loop until the first blocked cycle's notice is sent."""
    import src.notify.approval_service as approval_service

    ib_scan = MagicMock()
    ib_scan.isConnected.return_value = True
    bot = AsyncMock()
    app = SimpleNamespace(bot=bot, bot_data={})
    restart = AsyncMock(return_value=restart_result)
    reconnect = AsyncMock()

    with (
        patch.object(approval_service, "is_rth", return_value=True),
        patch.object(approval_service, "is_halted", return_value=False),
        patch.object(approval_service, "is_new_entry_window", return_value=True),
        patch.object(approval_service, "seconds_until_next_aligned_mark", return_value=0.01),
        patch.object(approval_service, "_check_profit_takes", AsyncMock()),
        patch.object(approval_service, "_check_loss_exits", AsyncMock()),
        patch.object(approval_service, "_update_pending_order_notifications", AsyncMock()),
        patch.object(approval_service, "_restart_gateway", restart),
        patch.object(approval_service, "_force_scan_reconnect", reconnect),
        patch("src.ibkr.market_data.probe_market_data_health", AsyncMock(return_value=probe)),
    ):
        task = asyncio.create_task(approval_service._intraday_scan_loop(app, ib_scan, None, "1"))
        try:
            for _ in range(200):
                if _blocked_texts(bot):
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    texts = _blocked_texts(bot)
    assert texts, "loop never sent a scan-blocked notice"
    text = texts[0]
    return restart, reconnect, text


def _probe(codes: list[int]) -> ProbeHealth:
    return ProbeHealth(
        healthy=False,
        diagnosis="blocked",
        action_hint="do something",
        error_codes=codes,
        probe_symbol="SPY",
        probe_timeout=15.0,
    )


async def test_10197_block_restarts_gateway_and_skips_socket_reconnect(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    restart, reconnect, text = await _run_one_blocked_cycle(
        _probe([10197]), ("Restarted IB Gateway with a fresh login (attempt 1/3 today).", True)
    )
    restart.assert_awaited()
    reconnect.assert_not_awaited()
    assert "Restarted IB Gateway" in text
    assert "Forcing a reconnect" not in text


async def test_10197_block_without_a_restart_still_reconnects(tmp_path, monkeypatch):
    """Cooldown / daily cap / agent not loaded: nothing dropped the socket, so reconnect."""
    _db_setup(tmp_path, monkeypatch)
    restart, reconnect, text = await _run_one_blocked_cycle(
        _probe([10197]), ("Gateway was restarted 5 min ago; holding off.", False)
    )
    restart.assert_awaited()
    reconnect.assert_awaited()
    assert "holding off" in text


async def test_non_10197_block_keeps_the_old_reconnect(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    restart, reconnect, text = await _run_one_blocked_cycle(_probe([1100]), ("unused", True))
    restart.assert_not_awaited()
    reconnect.assert_awaited()
    assert "Forcing a reconnect" in text


async def test_helper_reuses_one_restarter_across_cycles():
    """Cooldown/daily-cap state must survive between cycles, so one instance in bot_data."""
    from src.notify.approval_service import _restart_gateway

    restarter = MagicMock()
    restarter.restart.return_value = RestartOutcome(True, True, "Restarted.", 1)
    bot_data: dict = {"gateway_restarter": restarter}
    assert await _restart_gateway(bot_data) == ("Restarted.", True)
    assert await _restart_gateway(bot_data) == ("Restarted.", True)
    assert restarter.restart.call_count == 2
    assert bot_data["gateway_restarter"] is restarter


async def test_helper_never_raises():
    from src.notify.approval_service import _restart_gateway

    restarter = MagicMock()
    restarter.restart.side_effect = RuntimeError("launchctl exploded")
    msg, attempted = await _restart_gateway({"gateway_restarter": restarter})
    assert attempted is False
    assert "failed unexpectedly" in msg


# --------------------------------------------------------------------------- #
# 2026-12-25: a Gateway that stops answering. Two aborted scans in a row restart it.
# --------------------------------------------------------------------------- #


def _aborted() -> Any:
    from src.orchestrator.scan import ScanResult

    return ScanResult(aborted_unhealthy=True, unreached_symbols=["XLF"])


def _clean(**kw: Any) -> Any:
    from src.orchestrator.scan import ScanResult

    return ScanResult(**kw)


async def _cycles(results: list[Any], *, open_trades: int = 0) -> tuple[Any, Any, list[Any]]:
    """Run one intraday scan per result; ``(restarter, reconnect, the notices' recovery notes)``."""
    import src.notify.approval_service as approval_service

    working = [SimpleNamespace(isDone=lambda: False) for _ in range(open_trades)]
    ib_scan = MagicMock()
    ib_scan.isConnected.return_value = True
    ib_scan.reqAllOpenOrdersAsync = AsyncMock(return_value=working)
    restarter = MagicMock()
    restarter.restart.return_value = RestartOutcome(True, True, "Restarted.", 1)
    bot_data: dict = {"gateway_restarter": restarter}
    blocked, reconnect = AsyncMock(), AsyncMock()
    with (
        patch("src.orchestrator.scan.run_scan", AsyncMock(side_effect=results)),
        patch.object(approval_service, "_update_pending_order_notifications", AsyncMock()),
        patch.object(approval_service, "_notify_scan_blocked", blocked),
        patch.object(approval_service, "_force_scan_reconnect", reconnect),
    ):
        for _ in results:
            await approval_service._run_intraday_scan(ib_scan, AsyncMock(), "1", bot_data)
    return restarter, reconnect, [c.kwargs.get("recovery_note") for c in blocked.await_args_list]


async def test_the_first_aborted_scan_only_reconnects():
    restarter, reconnect, notes = await _cycles([_aborted()])
    restarter.restart.assert_not_called()
    reconnect.assert_awaited_once()
    assert notes == [None]


async def test_the_second_aborted_scan_in_a_row_restarts_the_gateway():
    restarter, reconnect, notes = await _cycles([_aborted(), _aborted()])
    restarter.restart.assert_called_once()
    assert "./ibkr restart" in restarter.restart.call_args.kwargs["cap_advice"]
    reconnect.assert_awaited_once()  # the first cycle's; a restart drops every socket itself
    assert notes == [None, "Restarted."]


async def test_after_a_restart_the_count_starts_again():
    restarter, _, _ = await _cycles([_aborted(), _aborted(), _aborted()])
    restarter.restart.assert_called_once()


async def test_a_clean_scan_resets_the_count():
    restarter, _, _ = await _cycles([_aborted(), _clean(), _aborted()])
    restarter.restart.assert_not_called()


async def test_a_lease_skipped_cycle_is_no_evidence_either_way():
    restarter, _, _ = await _cycles([_aborted(), _clean(lease_skipped=True), _aborted()])
    restarter.restart.assert_called_once()


async def test_no_restart_while_the_broker_shows_a_working_order():
    restarter, reconnect, notes = await _cycles([_aborted(), _aborted()], open_trades=1)
    restarter.restart.assert_not_called()
    assert reconnect.await_count == 2
    assert "1 order(s) still working" in notes[1]


async def test_no_restart_while_the_database_shows_a_working_order():
    with patch("src.storage.orders.count_orders_at_broker", return_value=2):
        restarter, _, notes = await _cycles([_aborted(), _aborted()])
    restarter.restart.assert_not_called()
    assert "2 order(s) still working" in notes[1]


async def test_no_restart_when_the_orders_cannot_be_read():
    with patch("src.storage.orders.count_orders_at_broker", side_effect=RuntimeError("locked")):
        restarter, _, notes = await _cycles([_aborted(), _aborted()])
    restarter.restart.assert_not_called()
    assert "could not check" in notes[1]


def test_only_orders_that_may_be_working_at_the_broker_are_counted():
    from src.common.schemas import OrderState
    from src.storage.db import session_scope
    from src.storage.models import OrderRow
    from src.storage.orders import count_orders_at_broker

    rows = [
        (OrderState.SUBMITTED, None),
        (OrderState.PARTIAL, "cancel not confirmed after 30s"),
        (OrderState.PARTIAL, "rest cancelled"),
        (OrderState.QUEUED, None),
        (OrderState.FILLED, None),
    ]
    with session_scope() as s:
        for i, (state, detail) in enumerate(rows):
            s.add(OrderRow(candidate_id=f"c{i}", state=state, detail=detail, snapshot={}))
    assert count_orders_at_broker() == 2
