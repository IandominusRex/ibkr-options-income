"""Fill recovery after a lost fill event (audit 2026-12-15, Section A, Tasks 5-6).

A3-F03: a recovered roll booked one blended fill for two legs, and an order-id match skipped the
contract check. O4-F09: a ``partial`` row was never topped up, so it stayed ``partial`` after the
rest filled. Task 6: a ``submitted`` entry or roll from an earlier session is ended from the broker's
word, never from the clock.

All IB calls are faked; the DB is the test's own.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.common.schemas import (
    OptionRight,
    OrderState,
    RollOrigin,
    ScoreCard,
    Strategy,
    TradeCandidate,
)
from src.storage.models import CandidateRow, FillRow, OrderRow

_NEW_EXPIRY = date(2027, 2, 19)
_OLD_EXPIRY = date(2027, 1, 15)


def _db_setup(tmp_path, monkeypatch) -> None:
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()


def _fill(
    order_id: int,
    side: str,
    shares: float,
    price: float,
    *,
    strike: float,
    expiry: date,
    exec_id: str,
    right: str = "P",
    symbol: str = "AAPL",
    commission: float | None = None,
) -> Any:
    return SimpleNamespace(
        execution=SimpleNamespace(
            orderId=order_id,
            shares=shares,
            price=price,
            side=side,
            execId=exec_id,
            orderRef="",
            time=None,
        ),
        contract=SimpleNamespace(
            symbol=symbol,
            secType="OPT",
            right=right,
            strike=strike,
            lastTradeDateOrContractMonth=f"{expiry:%Y%m%d}",
        ),
        commissionReport=None if commission is None else SimpleNamespace(commission=commission),
    )


def _ib(fills: list[Any]) -> MagicMock:
    ib = MagicMock()
    ib.reqExecutionsAsync = AsyncMock(return_value=fills)
    return ib


def _entry(s, *, contracts: int = 4, candidate_id: str = "entry-1") -> None:
    s.add(
        CandidateRow(
            candidate_id=candidate_id,
            run_id="r",
            strategy="cash_secured_put",
            underlying="AAPL",
            right="P",
            strike=180.0,
            expiry=_NEW_EXPIRY,
            blended_score=60.0,
            payload={"contracts": contracts},
        )
    )


def _roll_candidate(*, origin_candidate: str | None = "orig-1", contracts: int = 2):
    return TradeCandidate(
        candidate_id="roll:AAPL:P:180:x",
        strategy=Strategy.ROLL,
        underlying="AAPL",
        right=OptionRight.PUT,
        strike=180.0,
        expiry=_NEW_EXPIRY,
        contracts=contracts,
        premium=1.00,
        collateral=180.0 * contracts * 100,
        roc_pct=0.55,
        annualized_yield_pct=14.0,
        breakeven=179.0,
        delta=-0.25,
        dte=60,
        scores=ScoreCard(symbol="AAPL"),
        roll_from=RollOrigin(
            con_id=None,
            candidate_id=origin_candidate,
            strike=185.0,
            expiry=_OLD_EXPIRY,
            right=OptionRight.PUT,
            contracts=contracts,
            chain_id="c",
            seq=1,
            original_expiry=_OLD_EXPIRY,
            old_mid=0.80,
            new_mid=1.80,
        ),
    )


def _seed_roll(
    s, cand: TradeCandidate, *, ib_order_id: int = 77, state: str = OrderState.SUBMITTED
) -> int:
    dump = cand.model_dump(mode="json")
    s.add(
        CandidateRow(
            candidate_id=cand.candidate_id,
            run_id="r",
            strategy="roll",
            underlying=cand.underlying,
            right=cand.right.value,
            strike=cand.strike,
            expiry=cand.expiry,
            blended_score=0.0,
            payload=dump,
        )
    )
    row = OrderRow(
        candidate_id=cand.candidate_id,
        approval_id=1,
        state=state,
        ib_order_id=ib_order_id,
        snapshot=dump,
    )
    s.add(row)
    s.flush()
    return int(row.id)


def _new_leg(order_id: int, shares: float, price: float, exec_id: str) -> Any:
    return _fill(order_id, "SLD", shares, price, strike=180.0, expiry=_NEW_EXPIRY, exec_id=exec_id)


def _old_leg(order_id: int, shares: float, price: float, exec_id: str) -> Any:
    return _fill(order_id, "BOT", shares, price, strike=185.0, expiry=_OLD_EXPIRY, exec_id=exec_id)


# --------------------------------------------------------------------------- #
# Task 5
# --------------------------------------------------------------------------- #
def test_an_order_id_match_still_needs_the_contract() -> None:
    """Order ids restart with the Gateway: an execution that carries the order's id but is another
    contract (or the other side) is not this order's fill."""
    from src.execution.reconciliation import _exec_matches_candidate

    cand = CandidateRow(
        candidate_id="c",
        run_id="r",
        strategy="cash_secured_put",
        underlying="AAPL",
        right="P",
        strike=180.0,
        expiry=_NEW_EXPIRY,
        blended_score=0.0,
        payload={},
    )
    same = _fill(555, "SLD", 2, 2.5, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1")
    assert _exec_matches_candidate(same, cand, 555)
    other_strike = _fill(555, "SLD", 2, 2.5, strike=175.0, expiry=_NEW_EXPIRY, exec_id="e2")
    assert not _exec_matches_candidate(other_strike, cand, 555)
    other_expiry = _fill(555, "SLD", 2, 2.5, strike=180.0, expiry=_OLD_EXPIRY, exec_id="e3")
    assert not _exec_matches_candidate(other_expiry, cand, 555)
    other_right = _fill(
        555, "SLD", 2, 2.5, strike=180.0, expiry=_NEW_EXPIRY, right="C", exec_id="e4"
    )
    assert not _exec_matches_candidate(other_right, cand, 555)
    bought = _fill(555, "BOT", 2, 2.5, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e5")
    assert not _exec_matches_candidate(bought, cand, 555)


async def test_an_execution_with_the_orders_id_on_another_contract_records_nothing(
    tmp_path, monkeypatch
) -> None:
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=2)
        s.add(OrderRow(candidate_id="entry-1", approval_id=1, state="submitted", ib_order_id=555))
    wrong = _fill(555, "SLD", 2, 2.5, strike=175.0, expiry=_NEW_EXPIRY, exec_id="e1")
    bot = AsyncMock()

    await reconcile_orphan_fills(_ib([wrong]), bot, "1")

    with dbmod.session_scope() as s:
        assert s.query(FillRow).count() == 0
        assert s.query(OrderRow).one().state == "submitted"
    bot.send_message.assert_not_awaited()


async def test_a_recovered_roll_writes_two_legs(tmp_path, monkeypatch) -> None:
    """A roll whose fill event was lost: the sale of the new leg and the buy-back of the old one are
    two executions on two contracts. They must not be blended into one SELL (A3-F03)."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    cand = _roll_candidate()
    with dbmod.session_scope() as s:
        oid = _seed_roll(s, cand)
    fills = [_new_leg(77, 2, 1.80, "e-new"), _old_leg(77, 2, 0.80, "e-old")]
    bot = AsyncMock()

    await reconcile_orphan_fills(_ib(fills), bot, "1")

    with dbmod.session_scope() as s:
        order = s.get(OrderRow, oid)
        rows = {f.action: f for f in s.query(FillRow).filter_by(order_id=oid).all()}
        assert order.state == "filled" and order.filled_qty == 2
        assert set(rows) == {"SELL", "BUY"}
        sell, buy = rows["SELL"], rows["BUY"]
        assert sell.candidate_id == cand.candidate_id
        assert (sell.filled_qty, sell.avg_price, sell.ib_exec_id) == (2, 1.80, "e-new")
        assert buy.candidate_id == "orig-1"  # the short the roll closed, as the executor books it
        assert (buy.filled_qty, buy.avg_price, buy.ib_exec_id) == (2, 0.80, "e-old")
        assert buy.close_reason == "roll" and sell.close_reason is None
    bot.send_message.assert_awaited()


async def test_a_recovered_roll_of_a_short_the_system_did_not_sell_books_the_synthetic_close(
    tmp_path, monkeypatch
) -> None:
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills
    from src.storage.roll_chains import synthetic_close_id

    cand = _roll_candidate(origin_candidate=None)
    with dbmod.session_scope() as s:
        oid = _seed_roll(s, cand)

    await reconcile_orphan_fills(
        _ib([_new_leg(77, 2, 1.80, "e-new"), _old_leg(77, 2, 0.80, "e-old")]), AsyncMock(), "1"
    )

    with dbmod.session_scope() as s:
        buy = s.query(FillRow).filter_by(order_id=oid, action="BUY").one()
        assert buy.candidate_id == synthetic_close_id("AAPL", _OLD_EXPIRY, 185.0, "P")


async def test_a_roll_with_only_its_new_leg_seen_books_that_leg_and_stays_partial(
    tmp_path, monkeypatch
) -> None:
    """reqExecutions can return the legs one at a time. What is seen is booked; the other leg is
    added on a later pass, and the order is not ``filled`` until both are in."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    cand = _roll_candidate()
    with dbmod.session_scope() as s:
        oid = _seed_roll(s, cand)
    bot = AsyncMock()
    await reconcile_orphan_fills(_ib([_new_leg(77, 2, 1.80, "e-new")]), bot, "1")
    with dbmod.session_scope() as s:
        assert [f.action for f in s.query(FillRow).filter_by(order_id=oid)] == ["SELL"]
        assert s.get(OrderRow, oid).state == "partial"

    await reconcile_orphan_fills(
        _ib([_new_leg(77, 2, 1.80, "e-new"), _old_leg(77, 2, 0.80, "e-old")]), bot, "1"
    )
    with dbmod.session_scope() as s:
        assert sorted(f.action for f in s.query(FillRow).filter_by(order_id=oid)) == ["BUY", "SELL"]
        assert s.get(OrderRow, oid).state == "filled"


async def test_a_partial_row_is_topped_up_by_exec_id(tmp_path, monkeypatch) -> None:
    """The executor booked the first execution and the order went ``partial`` (its cancel was not
    confirmed). A second execution the executor never saw is booked once; replaying adds nothing."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=4)
        row = OrderRow(
            candidate_id="entry-1",
            approval_id=1,
            state="partial",
            ib_order_id=555,
            filled_qty=2.0,
            avg_fill_price=2.50,
        )
        s.add(row)
        s.flush()
        oid = int(row.id)
        s.add(
            FillRow(
                order_id=oid,
                candidate_id="entry-1",
                action="SELL",
                filled_qty=2.0,
                avg_price=2.50,
                ib_exec_id="e1",
            )
        )
    fills = [
        _fill(555, "SLD", 2, 2.50, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1"),
        _fill(555, "SLD", 1, 2.80, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e2", commission=0.65),
    ]
    bot = AsyncMock()

    await reconcile_orphan_fills(_ib(fills), bot, "1")

    with dbmod.session_scope() as s:
        rows = s.query(FillRow).filter_by(order_id=oid).order_by(FillRow.id).all()
        assert [(f.filled_qty, f.avg_price, f.ib_exec_id) for f in rows] == [
            (2.0, 2.50, "e1"),
            (1.0, pytest.approx(2.80), "e2"),
        ]
        order = s.get(OrderRow, oid)
        assert order.state == "partial" and order.filled_qty == 3.0  # 3 of 4
        assert order.avg_fill_price == pytest.approx((2 * 2.50 + 2.80) / 3)
    bot.send_message.assert_awaited_once()

    await reconcile_orphan_fills(_ib(fills), bot, "1")  # replay: nothing new
    with dbmod.session_scope() as s:
        assert s.query(FillRow).filter_by(order_id=oid).count() == 2
        assert s.get(OrderRow, oid).filled_qty == 3.0
    bot.send_message.assert_awaited_once()


async def test_a_multi_execution_fill_row_is_not_double_counted(tmp_path, monkeypatch) -> None:
    """The executor books one FillRow for a fill that arrived in pieces and keeps only the LAST
    execId on it. The earlier pieces must not look unseen."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=4)
        row = OrderRow(
            candidate_id="entry-1",
            approval_id=1,
            state="partial",
            ib_order_id=555,
            filled_qty=3.0,
            avg_fill_price=2.60,
        )
        s.add(row)
        s.flush()
        oid = int(row.id)
        s.add(
            FillRow(
                order_id=oid,
                candidate_id="entry-1",
                action="SELL",
                filled_qty=3.0,
                avg_price=2.60,
                ib_exec_id="e2",  # the last of e1 (1) and e2 (2)
            )
        )
    fills = [
        _fill(555, "SLD", 1, 2.40, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1"),
        _fill(555, "SLD", 2, 2.70, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e2"),
        _fill(555, "SLD", 1, 3.00, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e3"),
    ]

    await reconcile_orphan_fills(_ib(fills), AsyncMock(), "1")

    with dbmod.session_scope() as s:
        rows = s.query(FillRow).filter_by(order_id=oid).order_by(FillRow.id).all()
        assert [(f.filled_qty, f.ib_exec_id) for f in rows] == [(3.0, "e2"), (1.0, "e3")]
        assert rows[1].avg_price == pytest.approx(3.00)  # e3's own price, not a blend
        order = s.get(OrderRow, oid)
        assert order.state == "filled" and order.filled_qty == 4.0


async def test_a_partial_row_filled_to_its_quantity_becomes_filled(tmp_path, monkeypatch) -> None:
    """O4-F09: ``filled_qty`` reaching ``contracts`` ends the row ``filled``, not ``partial``."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=2)
        row = OrderRow(
            candidate_id="entry-1",
            approval_id=1,
            state="partial",
            ib_order_id=555,
            filled_qty=1.0,
            avg_fill_price=2.50,
        )
        s.add(row)
        s.flush()
        oid = int(row.id)
        s.add(
            FillRow(
                order_id=oid,
                candidate_id="entry-1",
                action="SELL",
                filled_qty=1.0,
                avg_price=2.50,
                ib_exec_id="e1",
            )
        )
    fills = [
        _fill(555, "SLD", 1, 2.50, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1"),
        _fill(555, "SLD", 1, 2.60, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e2"),
    ]

    await reconcile_orphan_fills(_ib(fills), AsyncMock(), "1")

    with dbmod.session_scope() as s:
        order = s.get(OrderRow, oid)
        assert order.state == "filled" and order.filled_qty == 2.0


async def test_a_partial_rolls_other_leg_is_topped_up_too(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    cand = _roll_candidate()
    with dbmod.session_scope() as s:
        oid = _seed_roll(s, cand, state=OrderState.PARTIAL)
        order = s.get(OrderRow, oid)
        order.filled_qty = 1.0
        s.add(
            FillRow(
                order_id=oid,
                candidate_id=cand.candidate_id,
                action="SELL",
                filled_qty=1.0,
                avg_price=1.80,
                ib_exec_id="n1",
            )
        )
        s.add(
            FillRow(
                order_id=oid,
                candidate_id="orig-1",
                action="BUY",
                filled_qty=1.0,
                avg_price=0.80,
                ib_exec_id="o1",
                close_reason="roll",
            )
        )
    fills = [
        _new_leg(77, 1, 1.80, "n1"),
        _old_leg(77, 1, 0.80, "o1"),
        _new_leg(77, 1, 1.90, "n2"),
        _old_leg(77, 1, 0.85, "o2"),
    ]

    await reconcile_orphan_fills(_ib(fills), AsyncMock(), "1")

    with dbmod.session_scope() as s:
        rows = s.query(FillRow).filter_by(order_id=oid).order_by(FillRow.id).all()
        assert [(f.action, f.filled_qty, f.ib_exec_id) for f in rows] == [
            ("SELL", 1.0, "n1"),
            ("BUY", 1.0, "o1"),
            ("SELL", 1.0, "n2"),
            ("BUY", 1.0, "o2"),
        ]
        assert s.get(OrderRow, oid).state == "filled"


async def test_a_stale_executions_time_keeps_a_reused_order_id_out(tmp_path, monkeypatch) -> None:
    """Order ids restart after a Gateway restart: an execution from before this order was placed is
    an earlier order's, even on the same contract."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=2)
        row = OrderRow(
            candidate_id="entry-1",
            approval_id=1,
            state="partial",
            ib_order_id=555,
            filled_qty=1.0,
            avg_fill_price=2.50,
        )
        s.add(row)
        s.flush()
        oid = int(row.id)
        s.add(
            FillRow(
                order_id=oid,
                candidate_id="entry-1",
                action="SELL",
                filled_qty=1.0,
                avg_price=2.50,
                ib_exec_id="e1",
            )
        )
        row.created_at = datetime.now(UTC).replace(tzinfo=None)
    old = _fill(555, "SLD", 1, 2.60, strike=180.0, expiry=_NEW_EXPIRY, exec_id="old")
    old.execution.time = datetime.now(UTC) - timedelta(days=3)
    mine = _fill(555, "SLD", 1, 2.50, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1")
    mine.execution.time = datetime.now(UTC)

    await reconcile_orphan_fills(_ib([old, mine]), AsyncMock(), "1")

    with dbmod.session_scope() as s:
        assert s.query(FillRow).filter_by(order_id=oid).count() == 1
        assert s.get(OrderRow, oid).filled_qty == 1.0


def test_a_manual_stock_order_that_never_reached_the_broker_is_not_requeued(
    tmp_path, monkeypatch
) -> None:
    """``manual:`` is a stock order's ref like ``repair:`` and ``les:`` (``stock_orders.
    STOCK_REF_PREFIXES``). One that died before ``placeOrder`` must be rejected, not reset to
    ``queued``, where the option order poll would read it as a TradeCandidate."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import recover_orphan_orders

    with dbmod.session_scope() as s:
        s.add(OrderRow(candidate_id="manual:7", approval_id=None, state="submitted"))
        s.add(OrderRow(candidate_id="entry-9", approval_id=1, state="submitted"))

    recover_orphan_orders()

    with dbmod.session_scope() as s:
        by_id = {o.candidate_id: o for o in s.query(OrderRow).all()}
        assert by_id["manual:7"].state == "rejected"
        assert by_id["entry-9"].state == "queued"  # an option entry is still retried


# --------------------------------------------------------------------------- #
# Task 6 — a stale ``submitted`` entry or roll is ended from the broker's word
# --------------------------------------------------------------------------- #
_DAY = date(2026, 12, 15)
_YESTERDAY = datetime(2026, 12, 14, 15, 0)  # naive UTC, an earlier ET day
_TODAY_ROW = datetime(2026, 12, 15, 15, 0)  # the same ET day


def _stale_ib(
    *, listed: list[Any] | Exception | None = None, executions: list[Any] | None = None
) -> MagicMock:
    ib = MagicMock()
    ib.reqExecutionsAsync = AsyncMock(return_value=executions or [])
    if isinstance(listed, Exception):
        ib.reqOpenOrdersAsync = AsyncMock(side_effect=listed)
    else:
        ib.reqOpenOrdersAsync = AsyncMock(return_value=listed or [])
    return ib


def _open_at_broker(order_id: int) -> Any:
    return SimpleNamespace(order=SimpleNamespace(orderId=order_id, permId=0))


def _stale_row(
    candidate_id: str = "entry-1",
    ib_order_id: int = 555,
    created_at: datetime = _YESTERDAY,
    state: str = "submitted",
) -> int:
    import src.storage.db as dbmod

    with dbmod.session_scope() as s:
        row = OrderRow(
            candidate_id=candidate_id,
            approval_id=None,
            state=state,
            ib_order_id=ib_order_id,
            created_at=created_at,
        )
        s.add(row)
        s.flush()
        return int(row.id)


def _state_of(order_id: int) -> tuple[str, str | None]:
    import src.storage.db as dbmod

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        return str(row.state), row.detail


async def test_a_stale_entry_row_with_no_execution_and_not_listed_is_cancelled(
    tmp_path, monkeypatch
) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _stale_row()
    moved = await resolve_stale_submitted(_stale_ib(), today=_DAY)

    assert moved == 1
    assert _state_of(oid) == ("cancelled", "not at broker (stale)")


async def test_a_stale_roll_row_is_resolved_the_same_way(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _stale_row("roll:AAPL:P:180:x", 77)
    assert await resolve_stale_submitted(_stale_ib(), today=_DAY) == 1
    assert _state_of(oid)[0] == "cancelled"


async def test_a_stale_row_the_broker_still_lists_stays_submitted(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _stale_row()
    moved = await resolve_stale_submitted(_stale_ib(listed=[_open_at_broker(555)]), today=_DAY)

    assert moved == 0 and _state_of(oid)[0] == "submitted"


async def test_a_stale_row_is_left_when_the_lookup_fails(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    first, second = _stale_row("entry-1", 555), _stale_row("entry-2", 556)
    ib = _stale_ib(listed=ConnectionError("gateway flap"))
    moved = await resolve_stale_submitted(ib, today=_DAY)

    assert moved == 0
    assert _state_of(first)[0] == "submitted" and _state_of(second)[0] == "submitted"
    assert ib.reqOpenOrdersAsync.await_count == 1  # it stops at the first unreadable answer


async def test_a_stale_row_is_left_when_the_executions_cannot_be_read(
    tmp_path, monkeypatch
) -> None:
    """Not listed is not enough: a filled order is not open either. Without the executions it
    cannot be told from one that filled, so it is left."""
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _stale_row()
    ib = _stale_ib()
    ib.reqExecutionsAsync = AsyncMock(side_effect=ConnectionError("down"))

    assert await resolve_stale_submitted(ib, today=_DAY) == 0
    assert _state_of(oid)[0] == "submitted"


async def test_todays_rows_stock_rows_and_close_rows_are_not_touched(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    today_row = _stale_row("entry-t", 601, _TODAY_ROW)  # a DAY order still inside its session
    stock = [_stale_row(f"{p}:1", 600 + i) for i, p in enumerate(("repair", "les", "manual"))]
    close = _stale_row("close:AAPL:20270219:180:P", 610)
    partial = _stale_row("entry-p", 611, state="partial")

    assert await resolve_stale_submitted(_stale_ib(), today=_DAY) == 0

    assert _state_of(today_row)[0] == "submitted"
    assert all(_state_of(i)[0] == "submitted" for i in stock)
    assert _state_of(close)[0] == "submitted"
    assert _state_of(partial)[0] == "partial"


async def test_a_row_with_an_execution_the_recovery_could_not_place_is_left(
    tmp_path, monkeypatch
) -> None:
    """An execution carries this order's id and underlying but was not booked (no candidate row to
    place it on): the order did fill. It is not cancelled, and not called a fill either."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import resolve_stale_submitted

    with dbmod.session_scope() as s:
        _entry(s, contracts=2)
    oid = _stale_row("entry-1", 555)
    seen = _fill(555, "SLD", 2, 2.5, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1")

    assert await resolve_stale_submitted(_stale_ib(executions=[seen]), today=_DAY) == 0
    assert _state_of(oid)[0] == "submitted"

    # another underlying with the same id (a spreads execution on clientId 30) does not hold it
    other = _fill(555, "SLD", 1, 1.0, strike=600.0, expiry=_NEW_EXPIRY, exec_id="x", symbol="SPY")
    assert await resolve_stale_submitted(_stale_ib(executions=[other]), today=_DAY) == 1
    assert _state_of(oid)[0] == "cancelled"


async def test_reconcile_orphan_fills_resolves_a_stale_row_after_recovery(
    tmp_path, monkeypatch
) -> None:
    """The wiring: one pass recovers what filled and then ends what the broker says is gone, so a
    recovered row is never cancelled and a gone one stops blocking its candidate."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        _entry(s, contracts=2, candidate_id="entry-1")
        _entry(s, contracts=2, candidate_id="entry-2")
    filled = _stale_row("entry-1", 555, datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2))
    gone = _stale_row("entry-2", 556, datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2))
    seen = _fill(555, "SLD", 2, 2.5, strike=180.0, expiry=_NEW_EXPIRY, exec_id="e1")

    await reconcile_orphan_fills(_stale_ib(executions=[seen]), AsyncMock(), "1")

    assert _state_of(filled)[0] == "filled"
    assert _state_of(gone) == ("cancelled", "not at broker (stale)")


# --------------------------------------------------------------------------- #
# Section K review: a ``partial`` row whose cancel was never confirmed is settled too
# --------------------------------------------------------------------------- #
_UNCONFIRMED = "cancel not confirmed: the broker's open orders could not be read"
_CLOSE_ID = "close:AAPL:20270219:180:P"


def _marked_row(
    candidate_id: str,
    ib_order_id: int,
    *,
    state: str = "partial",
    created_at: datetime = _YESTERDAY,
    detail: str | None = _UNCONFIRMED,
    snapshot: dict[str, Any] | None = None,
    filled_qty: float = 1.0,
) -> int:
    import src.storage.db as dbmod

    with dbmod.session_scope() as s:
        row = OrderRow(
            candidate_id=candidate_id,
            approval_id=None,
            state=state,
            ib_order_id=ib_order_id,
            created_at=created_at,
            detail=detail,
            snapshot=snapshot,
            filled_qty=filled_qty,
        )
        s.add(row)
        s.flush()
        return int(row.id)


def _cc_snapshot(contracts: int = 2) -> dict[str, Any]:
    return {"underlying": "AAPL", "strategy": "covered_call", "contracts": contracts}


def _working_calls() -> int:
    import src.storage.db as dbmod
    from src.storage.orders import working_short_call_contracts

    with dbmod.session_scope() as s:
        return working_short_call_contracts(s, "AAPL")


async def test_a_stale_partial_close_whose_cancel_was_unconfirmed_is_settled(
    tmp_path, monkeypatch
) -> None:
    """A part-filled buy-to-close whose cancel the broker never confirmed blocked every later close
    of the rest of the short for good (``_close_blocked`` reads the marker, and nothing cleared it).
    From an earlier ET day, with the broker no longer listing it, the marker goes: the fill stands
    (``partial``) and the remainder can be closed."""
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _marked_row(_CLOSE_ID, 701)
    moved = await resolve_stale_submitted(_stale_ib(), today=_DAY)

    state, detail = _state_of(oid)
    assert moved == 1
    assert state == "partial"
    assert detail is not None and not detail.startswith("cancel not confirmed")


async def test_a_stale_partial_covered_call_stops_counting_as_working(
    tmp_path, monkeypatch
) -> None:
    """The same for an entry: a part-filled covered call whose rest the broker no longer lists no
    longer holds its unfilled contracts against the name's shares (a share sale was refused for good)."""
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    _marked_row("cc-1", 702, snapshot=_cc_snapshot(2))
    assert _working_calls() == 1

    assert await resolve_stale_submitted(_stale_ib(), today=_DAY) == 1
    assert _working_calls() == 0


async def test_a_stale_partial_the_broker_lists_or_cannot_answer_for_keeps_its_marker(
    tmp_path, monkeypatch
) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    oid = _marked_row(_CLOSE_ID, 703)
    assert await resolve_stale_submitted(_stale_ib(listed=[_open_at_broker(703)]), today=_DAY) == 0
    assert _state_of(oid) == ("partial", _UNCONFIRMED)

    ib = _stale_ib(listed=ConnectionError("gateway flap"))
    assert await resolve_stale_submitted(ib, today=_DAY) == 0
    assert _state_of(oid) == ("partial", _UNCONFIRMED)


async def test_a_partial_from_today_or_without_the_marker_is_not_touched(
    tmp_path, monkeypatch
) -> None:
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import resolve_stale_submitted

    today_row = _marked_row(_CLOSE_ID, 704, created_at=_TODAY_ROW)
    confirmed = _marked_row("cc-2", 705, detail="part-filled; the rest cancelled")
    stock = _marked_row("manual:9", 706)

    assert await resolve_stale_submitted(_stale_ib(), today=_DAY) == 0
    assert _state_of(today_row) == ("partial", _UNCONFIRMED)
    assert _state_of(confirmed) == ("partial", "part-filled; the rest cancelled")
    assert _state_of(stock) == ("partial", _UNCONFIRMED)


async def test_reconcile_orphan_fills_settles_a_marked_partial_with_nothing_to_recover(
    tmp_path, monkeypatch
) -> None:
    """The wiring: a partial close is never a recovery candidate, so a pass with nothing to recover
    must still reach the resolver."""
    _db_setup(tmp_path, monkeypatch)
    from src.execution.reconciliation import reconcile_orphan_fills

    oid = _marked_row(
        _CLOSE_ID, 707, created_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2)
    )
    await reconcile_orphan_fills(_stale_ib(), AsyncMock(), "1")

    detail = _state_of(oid)[1]
    assert detail is not None and not detail.startswith("cancel not confirmed")


async def test_a_recovered_part_fill_of_a_working_order_keeps_the_marker(
    tmp_path, monkeypatch
) -> None:
    """A ``submitted`` covered call (its cancel unconfirmed, or an exception after placement) that
    reconciliation finds part-filled may still be working for the rest: the recovered ``partial``
    row keeps the marker, so the rest still counts against a share sale (O1-F01)."""
    _db_setup(tmp_path, monkeypatch)
    import src.storage.db as dbmod
    from src.execution.reconciliation import reconcile_orphan_fills

    with dbmod.session_scope() as s:
        s.add(
            CandidateRow(
                candidate_id="cc-3",
                run_id="r",
                strategy="covered_call",
                underlying="AAPL",
                right="C",
                strike=200.0,
                expiry=_NEW_EXPIRY,
                blended_score=60.0,
                payload={"contracts": 2},
            )
        )
    oid = _marked_row(
        "cc-3",
        708,
        state="submitted",
        created_at=datetime.now(UTC).replace(tzinfo=None),
        snapshot=_cc_snapshot(2),
        filled_qty=0.0,
    )
    seen = _fill(708, "SLD", 1, 1.5, strike=200.0, expiry=_NEW_EXPIRY, exec_id="e1", right="C")

    await reconcile_orphan_fills(_stale_ib(executions=[seen]), AsyncMock(), "1")

    state, detail = _state_of(oid)
    assert state == "partial"
    assert detail is not None and detail.startswith("cancel not confirmed")
    assert _working_calls() == 1
