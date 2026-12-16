"""Tests for the buy-to-close path (SYSTEM_REVIEW F1).

The auto-close must route through the OrderRow/FillRow lifecycle, cancel on timeout,
and be idempotent at the contract level so the next intraday cycle can't stack a
second buy-to-close on a position whose close is still working.

All IB calls are mocked; the DB uses tmp_path SQLite.
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.common.schemas import CloseReason, OptionRight, OrderState, PositionSnapshot
from src.execution.position_manager import close_candidate_id, close_short_position
from src.storage.models import FillRow, OrderRow

_TODAY = date.today()


def _db_setup(tmp_path, monkeypatch) -> None:
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()


def _mock_cfg(monkeypatch, fill_timeout_minutes: float = 5.0, is_live: bool = False) -> None:
    import src.execution.position_manager as pm

    cfg = MagicMock()
    cfg.is_live = is_live
    cfg.execution.fill_timeout_minutes = fill_timeout_minutes
    monkeypatch.setattr(pm, "get_config", lambda: cfg)
    # Make sleeps instant so the timeout path doesn't really wait.
    monkeypatch.setattr(pm.asyncio, "sleep", AsyncMock())


def _make_pos() -> PositionSnapshot:
    return PositionSnapshot(
        symbol="AAPL  260117P00185000",
        sec_type="OPT",
        position=-2.0,  # short 2 contracts
        avg_cost=1.55,
        right=OptionRight.PUT,
        strike=185.0,
        expiry=_TODAY + timedelta(days=30),
        underlying="AAPL",
    )


def _make_close_ib(
    filled: bool = True, fill_qty: float = 2.0, avg_price: float = 0.40
) -> MagicMock:
    ib = MagicMock()
    qualified = MagicMock()
    qualified.conId = 99999999
    ib.qualifyContractsAsync = AsyncMock(return_value=[qualified])

    fill = MagicMock()
    fill.execution.execId = "0002.02.02"
    fill.commissionReport.commission = 0.65

    trade = MagicMock()
    trade.isDone.return_value = filled  # if not filled → timeout/cancel path
    trade.order.orderId = 77
    trade.orderStatus.filled = fill_qty if filled else 0.0
    trade.orderStatus.avgFillPrice = avg_price if filled else 0.0
    trade.fills = [fill] if filled else []

    ib.placeOrder.return_value = trade
    ib.cancelOrder = MagicMock()
    # The broker's open orders (read by settle_terminal before any non-fill terminal state is
    # recorded): none, so a cancel is confirmed gone.
    ib.reqOpenOrdersAsync = AsyncMock(return_value=[])
    return ib


def test_close_candidate_id_is_deterministic():
    pos = _make_pos()
    assert close_candidate_id(pos) == close_candidate_id(_make_pos())
    assert close_candidate_id(pos).startswith("close:AAPL:")


async def test_a_close_whose_qualify_never_answers_sends_nothing(tmp_path, monkeypatch):
    """Audit O4-F05: a silent Gateway rejects the close row and places no order."""
    import asyncio

    import src.ibkr.contracts as contracts

    monkeypatch.setattr(contracts, "QUALIFY_TIMEOUT_SECONDS", 0.05)
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    ib = _make_close_ib()

    async def _never(*_a, **_k):
        await asyncio.Event().wait()

    ib.qualifyContractsAsync = _never
    result = await asyncio.wait_for(
        close_short_position(ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE),
        timeout=10,
    )

    assert result.status == "error" and result.detail == "qualify_failed"
    ib.placeOrder.assert_not_called()
    from src.storage.db import session_scope

    with session_scope() as s:
        assert [o.state for o in s.query(OrderRow).all()] == [OrderState.REJECTED]


async def test_close_writes_order_and_buy_fill(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    ib = _make_close_ib(filled=True, fill_qty=2.0, avg_price=0.40)

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled"
    assert result.filled_qty == 2.0
    ib.placeOrder.assert_called_once()

    from src.storage.db import session_scope

    with session_scope() as s:
        orders = s.query(OrderRow).all()
        fills = s.query(FillRow).all()
        assert len(orders) == 1
        assert orders[0].state == OrderState.FILLED
        assert len(fills) == 1
        assert fills[0].action == "BUY"  # buy-to-close debit → EOD cashflow sign
        assert fills[0].filled_qty == 2.0
        # The reason is stamped on both rows, so a loss exit is never read as a profit-take.
        assert orders[0].close_reason == "profit_take"
        assert fills[0].close_reason == "profit_take"
        assert orders[0].detail == "buy-to-close (profit_take)"


async def test_close_is_idempotent_no_double_order(tmp_path, monkeypatch):
    """A second close while the first is still active must not place a second order (F1)."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)

    # First close fills.
    ib1 = _make_close_ib(filled=True)
    first = await close_short_position(
        ib1, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert first.status == "filled"

    # Second close on the same contract — a FILLED order is an active order → skipped.
    ib2 = _make_close_ib(filled=True)
    second = await close_short_position(
        ib2, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert second.status == "skipped"
    ib2.placeOrder.assert_not_called()

    from src.storage.db import session_scope

    with session_scope() as s:
        assert s.query(OrderRow).count() == 1


async def test_close_cancels_on_timeout(tmp_path, monkeypatch):
    """No fill before the deadline → cancelOrder called, OrderRow ends CANCELLED (F1)."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)  # deadline already passed
    ib = _make_close_ib(filled=False)

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "working"
    ib.cancelOrder.assert_called_once()

    from src.storage.db import session_scope

    with session_scope() as s:
        orders = s.query(OrderRow).all()
        assert len(orders) == 1
        assert orders[0].state == OrderState.CANCELLED
        assert s.query(FillRow).count() == 0


async def test_close_reprice_steps_toward_ask(tmp_path, monkeypatch):
    """With chase enabled, an unfilled buy-to-close is repriced upward toward the ask (C5)."""
    _db_setup(tmp_path, monkeypatch)
    import src.execution.position_manager as pm

    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = 1
    cfg.execution.reprice_enabled = True
    cfg.execution.reprice_interval_seconds = 0.0  # reprice on the first poll
    cfg.execution.max_reprices = 1
    cfg.execution.reprice_step_pct = 0.5
    monkeypatch.setattr(pm, "get_config", lambda: cfg)
    monkeypatch.setattr(pm.asyncio, "sleep", AsyncMock())
    # Stub _refetch_bid_ask so the reprice step has known bid/ask without calling executor's config.
    monkeypatch.setattr(pm, "_refetch_bid_ask", AsyncMock(return_value=(0.38, 0.42)))

    ib = _make_close_ib(filled=True, fill_qty=2.0, avg_price=0.41)
    # isDone: False×3 (enter loop, reprice guard, re-check after the awaited requote), then True.
    calls: dict[str, int] = {"n": 0}

    def _isdone() -> bool:
        calls["n"] += 1
        return calls["n"] >= 4

    ib.placeOrder.return_value.isDone.side_effect = _isdone

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled"
    # Two placeOrder calls: initial mid-price order + one reprice toward the ask.
    assert ib.placeOrder.call_count == 2

    from src.storage.db import session_scope

    with session_scope() as s:
        row = s.query(OrderRow).first()
        # Initial mid = (0.38+0.42)/2 = 0.40; reprice("BUY", 0.40, ask=0.42, step=0.5) = 0.41.
        assert row.limit_price == pytest.approx(0.41)


async def test_a_capped_close_never_goes_above_the_cap_even_when_chasing(tmp_path, monkeypatch):
    """Review I-2: a capital-release close must never pay more than the entry credit less the
    required profit, at the opening limit or on any reprice step toward the ask."""
    _db_setup(tmp_path, monkeypatch)
    import src.execution.position_manager as pm

    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = 1
    cfg.execution.reprice_enabled = True
    cfg.execution.reprice_interval_seconds = 0.0
    cfg.execution.max_reprices = 5
    cfg.execution.reprice_step_pct = 0.5
    monkeypatch.setattr(pm, "get_config", lambda: cfg)
    monkeypatch.setattr(pm.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(pm, "_refetch_bid_ask", AsyncMock(return_value=(0.92, 1.08)))

    ib = _make_close_ib(filled=True, fill_qty=2.0, avg_price=1.0)
    sent: list[float] = []
    ib.placeOrder.side_effect = lambda _c, order: (
        sent.append(order.lmtPrice) or ib.placeOrder.return_value
    )
    calls = {"n": 0}

    def _isdone() -> bool:
        calls["n"] += 1
        return calls["n"] >= 8  # several polls: every allowed reprice gets its chance

    ib.placeOrder.return_value.isDone.side_effect = _isdone
    # Entry credit 1.00, cap 1.00 less 2% -> 0.98: the 0.92/1.08 mid (1.00) is clamped to it.
    result = await pm.close_short_position(
        ib, _make_pos(), 0.92, 1.08, reason=CloseReason.CAPITAL_RELEASE, max_price=0.985
    )
    assert result.status == "filled"
    assert sent and max(sent) <= 0.98 + 1e-9  # floored to the tick, opening and every reprice
    assert sent[0] == pytest.approx(0.98)


async def test_a_cap_below_the_bid_sends_nothing(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    ib = _make_close_ib()
    result = await close_short_position(
        ib, _make_pos(), 0.92, 1.08, reason=CloseReason.CAPITAL_RELEASE, max_price=0.90
    )
    assert (result.status, result.detail) == ("skipped", "cap_below_bid")
    assert ib.placeOrder.call_count == 0
    from src.storage.db import session_scope

    with session_scope() as s:
        assert s.query(OrderRow).count() == 0


def test_floor_to_tick_never_rounds_up() -> None:
    from src.execution.position_manager import floor_to_tick

    assert floor_to_tick(0.985) == 0.98
    assert floor_to_tick(1.0) == 1.0
    assert floor_to_tick(3.04) == 3.0
    assert floor_to_tick(3.07) == 3.05


# --------------------------------------------------------------------------- #
# Audit 2026-12-15, Task 3 — a close is never recorded terminal without the broker
# --------------------------------------------------------------------------- #
def _steered_close_ib(*, listed: bool):
    from tests.order_state_helpers import ScriptedTrade

    ib = _make_close_ib(filled=False)
    trade = ScriptedTrade("Submitted", order_id=77)
    trade.order.action = "BUY"
    ib.placeOrder.return_value = trade
    ib.placeOrder.side_effect = None
    ib.reqOpenOrdersAsync = AsyncMock(return_value=[trade] if listed else [])
    return ib, trade


def _chase_cfg(monkeypatch, *, timeout: float = 5.0) -> None:
    import src.execution.position_manager as pm

    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = timeout
    cfg.execution.reprice_enabled = True
    cfg.execution.reprice_interval_seconds = 0.0
    cfg.execution.max_reprices = 3
    cfg.execution.reprice_step_pct = 0.5
    monkeypatch.setattr(pm, "get_config", lambda: cfg)
    monkeypatch.setattr(pm, "_refetch_bid_ask", AsyncMock(return_value=(0.38, 0.42)))


async def test_close_rejected_modify_stays_submitted(tmp_path, monkeypatch):
    """A refused re-price reads Cancelled in ib_async while the buy-to-close is live. The row stays
    ``submitted`` so no second buy-to-close goes out and leaves the account long."""
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _chase_cfg(monkeypatch)
    fast_settle(monkeypatch, "src.execution.position_manager")
    alerts: list[str] = []

    async def fake_notice(text, *, thread="account"):
        alerts.append(text)
        return True

    monkeypatch.setattr("src.notify.notices.send_notice", fake_notice)
    ib, trade = _steered_close_ib(listed=True)
    sent: list[float] = []

    def place(contract, order):
        sent.append(order.lmtPrice)
        if len(sent) > 1:
            trade.set("Cancelled")
        return trade

    ib.placeOrder.side_effect = place

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "working" and result.detail == "cancel_not_confirmed"
    from src.storage.db import session_scope

    with session_scope() as s:
        (row,) = s.query(OrderRow).all()
        assert row.state == OrderState.SUBMITTED
        assert row.detail.startswith("cancel not confirmed")
    assert len(alerts) == 1 and "not confirmed" in alerts[0]
    # and the idempotency guard still sees it: a second close of the same short is skipped
    again = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert again.status == "skipped"


async def test_close_unconfirmed_cancel_stays_submitted(tmp_path, monkeypatch):
    """The timeout cancel is sent but the broker's list cannot be read (a Gateway flap)."""
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_settle(monkeypatch, "src.execution.position_manager")
    monkeypatch.setattr("src.notify.notices.send_notice", AsyncMock(return_value=True))
    ib, trade = _steered_close_ib(listed=False)
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")
    ib.reqOpenOrdersAsync = AsyncMock(side_effect=ConnectionError("gateway flap"))

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "working" and result.detail == "cancel_not_confirmed"
    from src.storage.db import session_scope

    with session_scope() as s:
        (row,) = s.query(OrderRow).all()
        assert row.state == OrderState.SUBMITTED


async def test_close_confirmed_cancel_records_cancelled(tmp_path, monkeypatch):
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_settle(monkeypatch, "src.execution.position_manager")
    ib, trade = _steered_close_ib(listed=False)
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "working" and result.detail == "cancelled_no_fill"
    from src.storage.db import session_scope

    with session_scope() as s:
        (row,) = s.query(OrderRow).all()
        assert row.state == OrderState.CANCELLED


async def test_close_part_fill_with_an_unconfirmed_cancel_books_the_fill_and_stays_open(
    tmp_path, monkeypatch
):
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_settle(monkeypatch, "src.execution.position_manager")
    monkeypatch.setattr("src.notify.notices.send_notice", AsyncMock(return_value=True))
    ib, trade = _steered_close_ib(listed=True)
    trade.set("Submitted", filled=1.0, avg=0.40)  # 1 of 2 filled, the rest still working

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "partial" and result.filled_qty == 1.0
    from src.storage.db import session_scope

    with session_scope() as s:
        (row,) = s.query(OrderRow).all()
        assert row.state == OrderState.PARTIAL and row.filled_qty == 1.0
        assert row.detail.startswith("cancel not confirmed")
        (fill,) = s.query(FillRow).all()
        assert fill.action == "BUY" and fill.filled_qty == 1.0


async def test_a_fill_during_the_requote_is_not_modified(tmp_path, monkeypatch):
    """``placeOrder`` on a done trade asserts (2026-11-23 NVDA, 2026-11-30 PLTR): after the awaited
    requote the loop re-checks the trade and records the fill instead of modifying it."""
    import src.execution.position_manager as pm
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _chase_cfg(monkeypatch)
    fast_settle(monkeypatch, "src.execution.position_manager")
    ib, trade = _steered_close_ib(listed=False)

    async def requote(_ib, _contract):
        trade.set("Filled", filled=2.0, avg=0.40)  # fills while the quote is fetched
        return 0.38, 0.42

    monkeypatch.setattr(pm, "_refetch_bid_ask", requote)

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled" and result.filled_qty == 2.0
    assert ib.placeOrder.call_count == 1


# --------------------------------------------------------------------------- #
# Audit 2026-12-15, Task 8 — a part-closed short can be finished (A4-F03, A3-F08, O1-F03)
# --------------------------------------------------------------------------- #
def _pos_of(contracts: float):
    pos = _make_pos()
    return pos.model_copy(update={"position": -float(contracts)})


def _seed_sale(sold: float = 7.0) -> str:
    """The system's own sale of the position `_make_pos` describes (an hour ago)."""
    from datetime import UTC, datetime

    from src.storage.db import session_scope
    from src.storage.models import CandidateRow

    pos = _make_pos()
    cid = "cand-aapl-185p"
    with session_scope() as s:
        s.add(
            CandidateRow(
                candidate_id=cid,
                run_id="r1",
                strategy="csp",
                underlying="AAPL",
                right="P",
                strike=pos.strike,
                expiry=pos.expiry,
                payload={},
            )
        )
        s.add(
            FillRow(
                order_id=1,
                candidate_id=cid,
                action="SELL",
                filled_qty=sold,
                avg_price=1.0,
                filled_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1),
            )
        )
    return cid


def _seed_partial_close(cid: str, *, filled: float, detail: str | None = None) -> None:
    """A close that bought back *filled* contracts and ended ``partial``, as the executor books it."""
    from src.storage.db import session_scope

    with session_scope() as s:
        s.add(
            OrderRow(
                candidate_id=close_candidate_id(_make_pos()),
                state=OrderState.PARTIAL,
                filled_qty=filled,
                avg_fill_price=0.4,
                close_reason="profit_take",
                detail=detail or "buy-to-close (profit_take)",
            )
        )
        s.add(FillRow(order_id=2, candidate_id=cid, action="BUY", filled_qty=filled, avg_price=0.4))


async def test_a_partial_close_does_not_block_the_remainder(tmp_path, monkeypatch):
    """Two of seven bought back and the broker now holds five: the five are closed."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    cid = _seed_sale(7)
    _seed_partial_close(cid, filled=2)
    ib = _make_close_ib(filled=True, fill_qty=5.0, avg_price=0.40)

    result = await close_short_position(
        ib, _pos_of(5), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled" and result.filled_qty == 5.0
    ib.placeOrder.assert_called_once()
    assert ib.placeOrder.call_args[0][1].totalQuantity == 5


async def test_the_remainder_close_never_exceeds_the_broker_position(tmp_path, monkeypatch):
    """Review Focus 4: the remainder is closed once, for what the broker holds, never more."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    cid = _seed_sale(7)
    _seed_partial_close(cid, filled=2)

    ib1 = _make_close_ib(filled=True, fill_qty=5.0, avg_price=0.40)
    first = await close_short_position(
        ib1, _pos_of(5), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert first.status == "filled"
    sent = ib1.placeOrder.call_args[0][1].totalQuantity
    assert sent == 5 and sent <= 5  # the broker's position

    # A second pass on a stale position list that still shows the five: nothing more goes out.
    ib2 = _make_close_ib(filled=True)
    second = await close_short_position(
        ib2, _pos_of(5), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert second.status == "skipped" and second.detail == "already_working"
    ib2.placeOrder.assert_not_called()


async def test_a_partial_close_with_a_stale_position_still_blocks(tmp_path, monkeypatch):
    """The snapshot still shows all seven right after two were bought back: not fresh, no close."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    cid = _seed_sale(7)
    _seed_partial_close(cid, filled=2)
    ib = _make_close_ib(filled=True)

    result = await close_short_position(
        ib, _pos_of(7), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "skipped" and result.detail == "already_working"
    ib.placeOrder.assert_not_called()


async def test_a_partial_close_with_an_unconfirmed_cancel_still_blocks(tmp_path, monkeypatch):
    """The remainder of a part-filled close may STILL FILL at the broker (the cancel was not
    confirmed): a second buy-to-close would leave the account long. Only a partial the broker
    confirmed done frees the remainder."""
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_settle(monkeypatch, "src.execution.position_manager")
    monkeypatch.setattr("src.notify.notices.send_notice", AsyncMock(return_value=True))
    _seed_sale(2)
    ib, trade = _steered_close_ib(listed=True)
    trade.set("Submitted", filled=1.0, avg=0.40)  # 1 of 2 filled, the rest still working

    first = await close_short_position(
        ib, _pos_of(2), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert first.status == "partial" and first.detail == "cancel_not_confirmed"

    # The broker now holds one, consistent with the ledger, yet the order may still fill.
    ib2, _ = _steered_close_ib(listed=True)
    second = await close_short_position(
        ib2, _pos_of(1), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert second.status == "skipped" and second.detail == "already_working"
    ib2.placeOrder.assert_not_called()


async def test_a_confirmed_partial_close_lets_the_remainder_be_closed(tmp_path, monkeypatch):
    """The production path: a part fill with a cancel the broker confirmed ends ``partial`` with an
    ordinary detail; the next pass, on the fresh position, closes what is left."""
    from tests.order_state_helpers import fast_settle

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_settle(monkeypatch, "src.execution.position_manager")
    _seed_sale(2)
    ib, trade = _steered_close_ib(listed=False)
    trade.set("Submitted", filled=1.0, avg=0.40)
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")

    first = await close_short_position(
        ib, _pos_of(2), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert first.status == "partial" and first.detail is None

    ib2 = _make_close_ib(filled=True, fill_qty=1.0, avg_price=0.40)
    second = await close_short_position(
        ib2, _pos_of(1), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )
    assert second.status == "filled"
    assert ib2.placeOrder.call_args[0][1].totalQuantity == 1


@pytest.mark.parametrize("state", [OrderState.QUEUED, OrderState.SUBMITTED])
async def test_a_working_close_blocks_whatever_the_fills(tmp_path, monkeypatch, state):
    from src.storage.db import session_scope

    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _seed_sale(7)
    with session_scope() as s:
        s.add(OrderRow(candidate_id=close_candidate_id(_make_pos()), state=state))
    ib = _make_close_ib(filled=True)

    result = await close_short_position(
        ib, _pos_of(5), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "skipped"
    ib.placeOrder.assert_not_called()


def _seed_roll(state: str, *, strike: float = 185.0, con_id: int | None = None) -> None:
    from src.storage.db import session_scope

    pos = _make_pos()
    with session_scope() as s:
        s.add(
            OrderRow(
                candidate_id="cand-roll-new-leg",
                approval_id=None,
                state=state,
                snapshot={
                    "strategy": "roll",
                    "underlying": "AAPL",
                    "roll_from": {
                        "con_id": con_id,
                        "right": "P",
                        "strike": strike,
                        "expiry": pos.expiry.isoformat(),
                    },
                },
            )
        )


@pytest.mark.parametrize("state", [OrderState.QUEUED, OrderState.SUBMITTED])
async def test_a_close_is_blocked_while_a_roll_of_the_short_is_working(
    tmp_path, monkeypatch, state
):
    """O1-F03: the roll's order row carries the new leg's id, so the close's own id never sees it."""
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _seed_sale(2)
    _seed_roll(state)
    ib = _make_close_ib(filled=True)

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "skipped" and result.detail == "already_working"
    ib.placeOrder.assert_not_called()


async def test_a_roll_is_matched_by_con_id_when_both_sides_have_one(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _seed_sale(2)
    _seed_roll(OrderState.SUBMITTED, strike=999.0, con_id=555)  # the strike text is wrong
    pos = _make_pos().model_copy(update={"con_id": 555})
    ib = _make_close_ib(filled=True)

    result = await close_short_position(ib, pos, bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE)

    assert result.status == "skipped"


async def test_a_roll_of_another_strike_or_one_already_done_does_not_block(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    _mock_cfg(monkeypatch)
    _seed_sale(2)
    _seed_roll(OrderState.SUBMITTED, strike=180.0)  # a different short on the same name
    _seed_roll(OrderState.FILLED)  # this short's roll, finished (the short is gone or re-sold)
    ib = _make_close_ib(filled=True)

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled"
