"""A stuck intraday step cannot stop the rest (audit 2026-12-15, O4-F05; plan Task 15, ruling R-5).

One hung IBKR await in a step the cycle awaits inline parked the whole loop for 2.5 trading
hours. The read-only steps now have a ceiling and are cancelled when they pass it; the steps that
may have an order in flight are never cancelled, they post one "step overdue" alert instead.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import src.notify.approval_service as approval_service
from src.common.config import SchedulerCfg


def _texts(bot: AsyncMock) -> list[str]:
    return [c.kwargs["text"] for c in bot.send_message.call_args_list]


def _step_texts(bot: AsyncMock) -> list[str]:
    return [t for t in _texts(bot) if "Intraday step" in t]


async def test_the_shipped_timeout_is_twelve_minutes() -> None:
    assert SchedulerCfg().intraday_step_timeout_minutes == 12
    with pytest.raises(ValueError):
        SchedulerCfg(intraday_step_timeout_minutes=0)


async def test_run_step_returns_true_for_a_step_that_finishes_in_time() -> None:
    bot = AsyncMock()
    seen: list[str] = []

    async def step() -> None:
        seen.append("ran")

    done = await approval_service._run_step(
        "quick", step(), cancellable=True, timeout_s=5.0, bot=bot, chat_id="1"
    )
    assert done is True and seen == ["ran"] and _step_texts(bot) == []


async def test_run_step_lets_the_steps_own_error_through() -> None:
    """The loop's per-step try/except still decides what a failing step means."""
    bot = AsyncMock()

    async def boom() -> None:
        raise RuntimeError("step failed")

    for cancellable in (True, False):
        with pytest.raises(RuntimeError, match="step failed"):
            await approval_service._run_step(
                "boom", boom(), cancellable=cancellable, timeout_s=5.0, bot=bot, chat_id="1"
            )

    # An error the step raises itself is not a timeout, whatever its type.
    async def times_out() -> None:
        raise TimeoutError("inner")

    with pytest.raises(TimeoutError, match="inner"):
        await approval_service._run_step(
            "inner", times_out(), cancellable=True, timeout_s=5.0, bot=bot, chat_id="1"
        )
    assert _step_texts(bot) == []


async def test_a_cancellable_step_past_its_ceiling_is_cancelled_and_alerted_once() -> None:
    bot = AsyncMock()
    state = {"cancelled": False}

    async def hang() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    done = await asyncio.wait_for(
        approval_service._run_step(
            "hedge quote capture", hang(), cancellable=True, timeout_s=0.05, bot=bot, chat_id="1"
        ),
        timeout=5,
    )
    assert done is False and state["cancelled"] is True
    texts = _step_texts(bot)
    assert len(texts) == 1 and "hedge quote capture" in texts[0] and "cancelled" in texts[0]


async def test_a_slow_order_step_is_not_cancelled_but_alerted() -> None:
    """A profit-take that outlasts the ceiling completes; the operator is told once."""
    bot = AsyncMock()
    finished: list[str] = []

    async def slow_close() -> None:
        await asyncio.sleep(0.25)
        finished.append("done")

    done = await approval_service._run_step(
        "profit-take", slow_close(), cancellable=False, timeout_s=0.05, bot=bot, chat_id="1"
    )
    assert done is True and finished == ["done"]
    texts = _step_texts(bot)
    assert len(texts) == 1 and "profit-take" in texts[0] and "overdue" in texts[0]
    assert "cancelled" not in texts[0].replace("not cancelled", "")


async def test_cancelling_the_loop_is_never_swallowed_by_a_step() -> None:
    """The loop's own shutdown (``task.cancel()``) must get through ``_run_step`` whichever kind
    of step it lands in, including the moment a finished order step drops its timer."""
    bot = AsyncMock()

    async def quick() -> None:
        await asyncio.sleep(0)

    async def many(cancellable: bool) -> None:
        while True:
            await approval_service._run_step(
                "x", quick(), cancellable=cancellable, timeout_s=5.0, bot=bot, chat_id="1"
            )

    for cancellable in (True, False):
        task = asyncio.create_task(many(cancellable))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=2)


async def test_a_failed_alert_never_breaks_the_step() -> None:
    bot = AsyncMock()
    bot.send_message.side_effect = RuntimeError("telegram down")

    async def hang() -> None:
        await asyncio.Event().wait()

    done = await asyncio.wait_for(
        approval_service._run_step(
            "x", hang(), cancellable=True, timeout_s=0.05, bot=bot, chat_id="1"
        ),
        timeout=5,
    )
    assert done is False


# --------------------------------------------------------------------------- loop wiring


async def _run_loop(
    *,
    hang_capture: bool,
    slow_profit_take: bool,
    hang_probe: bool = False,
    exec_up: bool = True,
    seen: dict[str, tuple[object, ...]] | None = None,
) -> tuple[AsyncMock, dict[str, int]]:
    """Drive ``_intraday_scan_loop`` until the position audit (the last read-only step) has run."""
    calls: dict[str, int] = {}

    def counted(name: str, *, hang: bool = False, sleep: float = 0.0) -> AsyncMock:
        async def _impl(*a: object, **_k: object) -> None:
            calls[name] = calls.get(name, 0) + 1
            if seen is not None:
                seen[name] = a
            if hang:
                await asyncio.Event().wait()
            if sleep:
                await asyncio.sleep(sleep)

        return AsyncMock(side_effect=_impl)

    ib_scan = MagicMock()
    ib_scan.isConnected.return_value = True
    ib_exec = MagicMock()
    ib_exec.isConnected.return_value = exec_up
    bot = AsyncMock()
    app = SimpleNamespace(bot=bot, bot_data={})

    patches = [
        patch.object(approval_service, "is_rth", return_value=True),
        patch.object(approval_service, "is_halted", return_value=False),
        patch.object(approval_service, "is_new_entry_window", return_value=hang_probe),
        patch.object(approval_service, "seconds_until_next_aligned_mark", return_value=0.01),
        patch.object(approval_service, "_intraday_step_timeout_s", return_value=0.1),
        patch.object(
            approval_service,
            "_check_profit_takes",
            counted("profit_take", sleep=0.4 if slow_profit_take else 0.0),
        ),
        patch.object(approval_service, "_check_loss_exits", counted("loss_exit")),
        patch.object(approval_service, "run_breaker_check", counted("breaker")),
        patch.object(approval_service, "_demote_rungs_on_breaker", counted("demote")),
        patch.object(approval_service, "reconcile_orphan_fills", counted("reconcile")),
        patch.object(approval_service, "reconcile_external_closes", counted("reconcile_ext")),
        patch("src.execution.capital_release.run_capital_release", counted("release")),
        patch("src.hedge.manager.run_hedge_cycle", counted("hedge")),
        patch("src.hedge.hp.run_hp_cycle", counted("hp")),
        patch("src.storage.mastermind_triggers.detect", MagicMock()),
        patch("src.execution.les.run_les_cycle", counted("les")),
        patch("src.hedge.capture.run_due_capture", counted("capture", hang=hang_capture)),
        patch("src.execution.position_audit.run_position_audit", counted("audit")),
        patch("src.ibkr.market_data.probe_market_data_health", counted("probe", hang=hang_probe)),
    ]
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        task = asyncio.create_task(approval_service._intraday_scan_loop(app, ib_scan, ib_exec, "1"))
        try:
            for _ in range(300):
                if calls.get("audit") and (not hang_probe or _step_texts(bot)):
                    break
                await asyncio.sleep(0.02)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    return bot, calls


async def test_a_hung_read_only_step_is_cancelled_and_the_next_runs(tmp_path, monkeypatch) -> None:
    """A never-ending hedge capture is cancelled at the ceiling; the reconcile step and the
    position audit behind it still run in the same cycle."""
    bot, calls = await _run_loop(hang_capture=True, slow_profit_take=False)
    assert calls["capture"] >= 1
    assert calls.get("reconcile", 0) >= 1 and calls.get("audit", 0) >= 1
    texts = _step_texts(bot)
    assert any("hedge quote capture" in t and "cancelled" in t for t in texts)


async def test_a_slow_order_step_in_the_loop_finishes_and_later_steps_run() -> None:
    bot, calls = await _run_loop(hang_capture=False, slow_profit_take=True)
    # The profit-take ran to completion (0.4 s > the 0.1 s ceiling), then every later step ran.
    assert calls["profit_take"] >= 1 and calls.get("loss_exit", 0) >= 1
    assert calls.get("audit", 0) >= 1
    overdue = [t for t in _step_texts(bot) if "profit-take" in t]
    assert len(overdue) == 1 and "overdue" in overdue[0]


async def test_a_hung_health_probe_skips_the_scan_and_never_hangs_the_loop() -> None:
    """The probe is read-only: past the ceiling it is cancelled, the cycle's scan is skipped
    (nothing is spawned) and the loop goes on to the next mark."""
    with patch.object(approval_service, "_run_intraday_scan", AsyncMock()) as scan:
        bot, calls = await _run_loop(hang_capture=False, slow_profit_take=False, hang_probe=True)
        await asyncio.sleep(0)
    assert calls.get("probe", 0) >= 1
    scan.assert_not_called()
    assert any("data-farm" in t and "cancelled" in t for t in _step_texts(bot))


async def test_a_dropped_exec_connection_reaches_the_closing_steps_as_no_broker() -> None:
    """With orders impossible the profit-take step alerts instead of trying a close that fails."""
    seen: dict[str, tuple[object, ...]] = {}
    await _run_loop(hang_capture=False, slow_profit_take=False, exec_up=False, seen=seen)
    assert [seen[n][1] for n in ("profit_take", "loss_exit", "release")] == [None, None, None]
    seen.clear()
    await _run_loop(hang_capture=False, slow_profit_take=False, seen=seen)
    assert all(seen[n][1] is not None for n in ("profit_take", "loss_exit", "release"))
