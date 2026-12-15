"""The kill switch binds and says whether it was stored (audit A3-F07, A3-F09, A3-F10; ruling R-4).

* ``set_halted`` writes its three keys in one transaction, reads them back and raises
  ``HaltNotStored`` on any failure, so ``/halt`` cannot reply "halted" for a halt that is not
  stored; ``is_halted`` reads the flag strictly and fails CLOSED (True, with an error line) when the
  store cannot be read.
* The order pass re-reads the halt before every send.
* A stock BUY is refused while halted (``halted``); a stock SELL, like an option close, is let
  through (R-4).
* The tap handlers hand a long close to a task, so ``/halt`` is not queued behind it.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.common.books import attribute
from src.common.schemas import (
    AccountSnapshot,
    OptionRight,
    OrderState,
    PositionSnapshot,
    RiskVerdict,
    StockOrderIntent,
    Strategy,
    Verdict,
)
from src.common.value_view import ValueHolding
from src.engine.risk_engine import validate_stock_order
from src.storage import system_settings
from src.storage.system_settings import (
    HALT_KEY,
    HALT_REASON_KEY,
    HALT_SOURCE_KEY,
    HaltNotStored,
    get_halt_source,
    get_setting_strict,
    is_halted,
    set_halted,
)

# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #


def test_set_halted_stores_and_reads_back() -> None:
    set_halted(True, "manual /halt")
    assert is_halted()
    assert get_setting_strict(HALT_REASON_KEY) == "manual /halt"
    assert get_halt_source() == "operator"
    set_halted(True, "Daily loss", source="breaker")
    assert get_halt_source() == "breaker"
    set_halted(False)
    assert not is_halted()
    assert get_setting_strict(HALT_REASON_KEY) == "" and get_halt_source() == ""


def test_set_halted_raises_when_the_write_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(system_settings, "session_scope", boom)
    with pytest.raises(HaltNotStored, match="database is locked"):
        set_halted(True, "manual /halt")


def test_set_halted_writes_all_three_keys_or_none(monkeypatch: pytest.MonkeyPatch) -> None:
    real = system_settings._write_setting

    def second_key_fails(s, key, value):
        if key == HALT_SOURCE_KEY:
            raise RuntimeError("disk I/O error")
        real(s, key, value)

    monkeypatch.setattr(system_settings, "_write_setting", second_key_fails)
    with pytest.raises(HaltNotStored):
        set_halted(True, "manual /halt")
    monkeypatch.setattr(system_settings, "_write_setting", real)
    assert not is_halted()  # the flag written before the failing key rolled back with it
    assert get_setting_strict(HALT_KEY) is None


def test_set_halted_raises_when_the_read_back_disagrees(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_settings, "get_setting_strict", lambda key: "false")
    with pytest.raises(HaltNotStored, match="read back"):
        set_halted(True, "manual /halt")


def test_is_halted_fails_closed_on_an_unreadable_store(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(key):
        raise RuntimeError("unable to open database file")

    monkeypatch.setattr(system_settings, "get_setting_strict", boom)
    with caplog.at_level(logging.ERROR, logger=system_settings.log.name):
        assert is_halted() is True
    assert any("could not be read" in r.getMessage() for r in caplog.records)


# --------------------------------------------------------------------------- #
# The halt command says so when it was not stored
# --------------------------------------------------------------------------- #


def _command_update() -> MagicMock:
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    return update


async def test_halt_command_says_not_stored_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.notify import approval_service as svc

    monkeypatch.setattr(svc, "_is_authorized", lambda update: True)
    monkeypatch.setattr(svc, "set_halted", MagicMock(side_effect=HaltNotStored("locked")))
    update = _command_update()
    await svc.handle_halt_command(update, SimpleNamespace(args=["now"]))
    text = update.message.reply_text.await_args.args[0]
    assert "NOT stored" in text and "HALTED" not in text


async def test_halt_command_confirms_a_stored_halt(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.notify import approval_service as svc

    monkeypatch.setattr(svc, "_is_authorized", lambda update: True)
    update = _command_update()
    await svc.handle_halt_command(update, SimpleNamespace(args=["now"]))
    assert "HALTED" in update.message.reply_text.await_args.args[0]
    assert is_halted()


async def test_resume_command_says_not_stored_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.notify import approval_service as svc

    set_halted(True, "manual /halt")
    monkeypatch.setattr(svc, "_is_authorized", lambda update: True)
    monkeypatch.setattr(svc, "set_halted", MagicMock(side_effect=HaltNotStored("locked")))
    update = _command_update()
    await svc.handle_resume_command(update, SimpleNamespace(args=[]))
    text = update.message.reply_text.await_args.args[0]
    assert "NOT stored" in text and "still halted" in text


def test_the_web_halt_command_fails_when_the_halt_is_not_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A web `halt` that is not stored must not be recorded `applied`: the handler's exception
    marks the command failed in the drain."""
    from src.notify.command_drain import HANDLERS

    monkeypatch.setattr(system_settings, "set_halted", MagicMock(side_effect=HaltNotStored("x")))
    command = SimpleNamespace(id=1, payload={"reason": "stop"}, requested_by="owner")
    with pytest.raises(HaltNotStored):
        HANDLERS["halt"](command=command, bot=MagicMock(), chat_id="1")


# --------------------------------------------------------------------------- #
# A stock buy is refused while halted; a sell is not (R-4)
# --------------------------------------------------------------------------- #

ACCOUNT = AccountSnapshot(
    account="DU1",
    net_liquidation=100_000.0,
    total_cash=50_000.0,
    buying_power=80_000.0,
    maintenance_margin=5_000.0,
    excess_liquidity=60_000.0,
)


def test_validate_stock_order_refuses_a_buy_while_halted() -> None:
    buy = StockOrderIntent(side="BUY", symbol="AAPL", qty=5, source="manual", tapped=True)
    verdict = validate_stock_order(
        buy, ACCOUNT, [], envelope=None, mid=180.0, attribution=None, halted=True
    )
    assert "halted" in verdict.reasons and verdict.verdict == Verdict.REJECT
    free = validate_stock_order(buy, ACCOUNT, [], envelope=None, mid=180.0, attribution=None)
    assert "halted" not in free.reasons  # not halted: the envelope decides, as before


def test_validate_stock_order_allows_a_sell_while_halted() -> None:
    att = attribute(100, 100, ValueHolding("GOOGL"))
    for source in ("repair", "manual"):
        sell = StockOrderIntent(
            side="SELL", symbol="GOOGL", qty=50, source=source, ref_id="7", tapped=True
        )
        verdict = validate_stock_order(
            sell, ACCOUNT, [], envelope=None, mid=150.0, attribution=att, halted=True
        )
        assert verdict.verdict == Verdict.PASS, verdict.reasons
    les = StockOrderIntent(side="SELL", symbol="GOOGL", qty=50, source="les")
    verdict = validate_stock_order(
        les, ACCOUNT, [], envelope=None, mid=150.0, attribution=att, les_shares=60, halted=True
    )
    assert verdict.verdict == Verdict.PASS, verdict.reasons


async def test_the_stock_gates_read_the_halt(monkeypatch: pytest.MonkeyPatch) -> None:
    """`gate_book` (decision time and send time both run it) passes the stored halt to the Rules
    Engine: a `/buy` is refused while halted, whatever the envelope says."""
    from src.execution import stock_orders

    async def book(ib, intent, mid):
        return {
            "account": ACCOUNT,
            "positions": [],
            "attribution": None,
            "envelope": None,
            "les_shares": 0.0,
            "manual_shares": None,
        }

    monkeypatch.setattr(stock_orders, "book_for", book)
    buy = StockOrderIntent(side="BUY", symbol="AAPL", qty=5, source="manual", tapped=True)
    set_halted(True, "manual /halt")
    verdict, _ = await stock_orders.gate_book(object(), buy, 180.0)
    assert "halted" in verdict.reasons
    set_halted(False)
    verdict, _ = await stock_orders.gate_book(object(), buy, 180.0)
    assert "halted" not in verdict.reasons


# --------------------------------------------------------------------------- #
# The order pass re-reads the halt before each send
# --------------------------------------------------------------------------- #


def _candidate(cid: str, underlying: str, score: float, strategy: Strategy):
    from tests.test_execution import _make_candidate

    return _make_candidate(cid, underlying=underlying, strategy=strategy).model_copy(
        update={"blended_score": score}
    )


async def _pass(monkeypatch, tmp_path, *, candidates, on_send, before=None):
    """Run `process_queued_orders` over *candidates* (each a covered call or a roll, all passing
    the gate), with a stub executor that calls ``on_send(order_id, n_sent)``. Returns the order
    ids sent, in order, and the (candidate id -> order id) map."""
    import src.execution.approval as approval
    import src.storage.db as dbmod
    from src.storage.models import OrderRow
    from tests.test_execution import (
        _db_setup,
        _insert_candidate_row,
        _insert_queued_order,
        _make_account,
    )

    _db_setup(tmp_path, monkeypatch)
    if before is not None:
        before()  # after the test database is in place
    cfg = MagicMock()
    cfg.secrets.ibkr_account = ""
    cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr(approval, "get_config", lambda: cfg)
    monkeypatch.setattr(approval, "is_rth", lambda: True)
    monkeypatch.setattr(
        approval, "get_account_snapshot_async", AsyncMock(return_value=_make_account())
    )
    positions = [
        PositionSnapshot(symbol=c.underlying, sec_type="STK", position=500.0, avg_cost=1.0)
        for c in candidates
    ]
    monkeypatch.setattr(approval, "get_positions", lambda ib: positions)
    monkeypatch.setattr(
        approval,
        "validate_candidates",
        lambda cands, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id=c.candidate_id, verdict=Verdict.PASS, reasons=[])
            for c in cands
        ],
    )
    sent: list[int] = []

    async def send(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        sent.append(order_id)
        on_send(order_id, len(sent))

    monkeypatch.setattr(approval, "execute_candidate", send)
    ids: dict[str, int] = {}
    with dbmod.session_scope() as session:
        for c in candidates:
            _insert_candidate_row(session, c)
            _, oid = _insert_queued_order(session, c.candidate_id)
            session.get(OrderRow, oid).snapshot = c.model_dump(mode="json")
            ids[c.candidate_id] = oid
    ib = MagicMock()
    ib.managedAccounts.return_value = ["DU1"]
    await approval.process_queued_orders(ib, AsyncMock(), "1")
    return sent, ids


def _row(order_id: int):
    import src.storage.db as dbmod
    from src.storage.models import OrderRow

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        return row.state, row.detail


async def test_a_halt_set_between_claim_and_send_stops_the_rest(monkeypatch, tmp_path) -> None:
    cands = [
        _candidate("cc-a", "AAPL", 90.0, Strategy.COVERED_CALL),
        _candidate("cc-b", "MSFT", 80.0, Strategy.COVERED_CALL),
        _candidate("cc-c", "NVDA", 70.0, Strategy.COVERED_CALL),
    ]

    def halt_after_first(order_id: int, n: int) -> None:
        if n == 1:
            set_halted(True, "manual /halt")

    sent, ids = await _pass(monkeypatch, tmp_path, candidates=cands, on_send=halt_after_first)
    assert sent == [ids["cc-a"]]
    for cid in ("cc-b", "cc-c"):
        assert _row(ids[cid]) == (OrderState.QUEUED, "halted before send")


async def test_a_breaker_halt_stops_the_non_roll_rest_but_not_a_roll(monkeypatch, tmp_path) -> None:
    cands = [
        _candidate("cc-a", "AAPL", 90.0, Strategy.COVERED_CALL),
        _candidate("cc-b", "MSFT", 80.0, Strategy.COVERED_CALL),
        _candidate("roll-c", "NVDA", 70.0, Strategy.ROLL),
    ]

    def breaker_after_first(order_id: int, n: int) -> None:
        if n == 1:
            set_halted(True, "Daily loss $9,000", source="breaker")

    sent, ids = await _pass(monkeypatch, tmp_path, candidates=cands, on_send=breaker_after_first)
    assert sent == [ids["cc-a"], ids["roll-c"]]
    assert _row(ids["cc-b"]) == (OrderState.QUEUED, "halted before send")


async def test_an_operator_halt_between_claim_and_send_stops_a_roll_too(
    monkeypatch, tmp_path
) -> None:
    cands = [
        _candidate("cc-a", "AAPL", 90.0, Strategy.COVERED_CALL),
        _candidate("roll-b", "NVDA", 70.0, Strategy.ROLL),
    ]

    def halt_after_first(order_id: int, n: int) -> None:
        if n == 1:
            set_halted(True, "manual /halt")

    sent, ids = await _pass(monkeypatch, tmp_path, candidates=cands, on_send=halt_after_first)
    assert sent == [ids["cc-a"]]
    assert _row(ids["roll-b"]) == (OrderState.QUEUED, "halted before send")


async def test_a_breaker_halt_still_sends_queued_rolls_one_by_one(monkeypatch, tmp_path) -> None:
    """Review Focus 3: a halted pass whose queue holds rolls sends them (the 2026-10-15 ruling),
    each after its own halt re-read, and leaves the entry QUEUED, untouched."""
    cands = [
        _candidate("roll-a", "AAPL", 90.0, Strategy.ROLL),
        _candidate("roll-b", "MSFT", 80.0, Strategy.ROLL),
        _candidate("cc-c", "NVDA", 70.0, Strategy.COVERED_CALL),
    ]
    reads: list[bool] = []
    real = system_settings.is_halted

    def counting() -> bool:
        reads.append(True)
        return real()

    import src.execution.approval as approval

    monkeypatch.setattr(approval, "is_halted", counting)
    sent, ids = await _pass(
        monkeypatch,
        tmp_path,
        candidates=cands,
        on_send=lambda o, n: None,
        before=lambda: set_halted(True, "Daily loss $9,000", source="breaker"),
    )
    assert sent == [ids["roll-a"], ids["roll-b"]]
    assert _row(ids["cc-c"])[0] == OrderState.QUEUED
    assert len(reads) >= 1 + len(sent)  # the pass top, then once before each send


async def test_an_unreadable_halt_store_is_logged_and_sends_nothing(
    monkeypatch, tmp_path, caplog
) -> None:
    """is_halted fails closed: a store that cannot be read stops the pass, and says why."""
    cands = [_candidate("roll-a", "AAPL", 90.0, Strategy.ROLL)]

    def boom(key):
        raise RuntimeError("unable to open database file")

    monkeypatch.setattr(system_settings, "get_setting_strict", boom)
    with caplog.at_level(logging.ERROR):
        sent, ids = await _pass(monkeypatch, tmp_path, candidates=cands, on_send=lambda o, n: None)
    assert sent == []
    assert any("could not be read" in r.getMessage() for r in caplog.records)
    monkeypatch.undo()


# --------------------------------------------------------------------------- #
# The Close tap returns before the close finishes (A3-F10)
# --------------------------------------------------------------------------- #


def _opt_position():
    from datetime import date

    return PositionSnapshot(
        symbol="GOOGL 260116C00200000",
        sec_type="OPT",
        position=-2.0,
        avg_cost=5.0,
        right=OptionRight.CALL,
        strike=200.0,
        expiry=date(2027, 1, 15),
        underlying="GOOGL",
        con_id=4242,
    )


def _tap(data: str) -> MagicMock:
    update = MagicMock()
    update.callback_query.data = data
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    return update


async def test_close_tap_returns_before_the_close_finishes() -> None:
    from src.notify import approval_service as svc

    release = asyncio.Event()

    async def slow_close(*args, **kwargs):
        await release.wait()
        return MagicMock(status="filled", filled_qty=2.0, avg_price=6.1, detail=None)

    tasks: list[asyncio.Task] = []
    ctx = MagicMock()
    ctx.bot_data = {"ib_exec": MagicMock(), "ib_scan": MagicMock()}
    ctx.application.create_task = lambda coro, **kw: tasks.append(asyncio.ensure_future(coro))
    upd = _tap("close_short:4242")
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_opt_position()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch("src.execution.position_manager.close_short_position", new=slow_close),
    ):
        await asyncio.wait_for(svc.handle_close_short(upd, ctx), timeout=2.0)
        assert len(tasks) == 1 and not tasks[0].done()  # the close is still pending
        release.set()
        await tasks[0]
    assert "Closed 2 of" in upd.callback_query.edit_message_text.await_args.args[0]


async def test_close_tap_reports_a_failed_close() -> None:
    from src.notify import approval_service as svc

    tasks: list[asyncio.Task] = []
    ctx = MagicMock()
    ctx.bot_data = {"ib_exec": MagicMock(), "ib_scan": MagicMock()}
    ctx.application.create_task = lambda coro, **kw: tasks.append(asyncio.ensure_future(coro))
    upd = _tap("close_short:4242")
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_opt_position()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch(
            "src.execution.position_manager.close_short_position",
            new=AsyncMock(side_effect=RuntimeError("socket closed")),
        ),
    ):
        await svc.handle_close_short(upd, ctx)
        await asyncio.gather(*tasks)
    assert "Close failed" in upd.callback_query.edit_message_text.await_args.args[0]


_ = (datetime, timedelta, UTC)
