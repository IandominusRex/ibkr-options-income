"""Run 2 foundations Task 11: share origin from the assignment code and the ref (R-C1, lesson N2)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from src.storage import share_origin as so
from src.storage.models import BrokerExecutionRow, CandidateRow, FillRow
from tests.fixtures.run1_executions import load_run1_executions

LIQUIDATION_START = datetime(2026, 11, 18, 18, 0)
AFTER_LIQUIDATION = datetime(2026, 11, 18, 18, 54)


@pytest.fixture()
def run1(db):
    load_run1_executions(db)
    return db


def _by_origin(lots: list[so.Lot]) -> dict[str, float]:
    out: dict[str, float] = {}
    for lot in lots:
        out[lot.origin] = out.get(lot.origin, 0.0) + lot.qty
    return out


def test_the_oct_26_googl_assignment_is_wheel(run1) -> None:
    lots = so.open_lots(["GOOGL"], as_of=LIQUIDATION_START)["GOOGL"]
    wheel = [lot for lot in lots if lot.origin == "wheel"]
    assert sorted((lot.qty, lot.cost) for lot in wheel) == [(100.0, 345.0), (100.0, 350.0)]
    # the Sep 23 buy is manual; the Flex twins 219-222 (superseded) add nothing
    assert _by_origin(lots) == {"manual": 300.0, "wheel": 200.0}


def test_a_buy_with_no_ref_is_manual(run1) -> None:
    lots = so.open_lots(["NVDA"], as_of=datetime(2026, 10, 8))["NVDA"]
    assert _by_origin(lots) == {"manual": 500.0}


def test_the_hims_long_put_exercise_reduces_lots_fifo_and_assignments_are_wheel(run1) -> None:
    lots = so.open_lots(["HIMS"], as_of=LIQUIDATION_START)["HIMS"]
    assert _by_origin(lots) == {"wheel": 2000.0}
    # the exercise sell and the assignment net: the sold flow takes the covering buy's origin
    flows = so.stock_flows(datetime(2026, 10, 1), datetime(2026, 11, 10))
    assert {f.origin for f in flows if f.symbol == "HIMS"} == {"wheel"}
    assert round(sum(f.cash for f in flows if f.symbol == "HIMS"), 2) == pytest.approx(
        -56000.0, abs=1
    )


def test_the_run_1_liquidation_splits_by_origin(run1) -> None:
    before = so.open_lots(as_of=LIQUIDATION_START)
    assert so.open_lots(as_of=AFTER_LIQUIDATION) == {}
    sold: dict[tuple[str, str], float] = {}
    for f in so.stock_flows(LIQUIDATION_START, AFTER_LIQUIDATION):
        if f.qty < 0:
            sold[(f.symbol, f.origin)] = sold.get((f.symbol, f.origin), 0.0) - f.qty
    wheel = {k[0]: v for k, v in sold.items() if k[1] == "wheel"}
    manual = {k[0]: v for k, v in sold.items() if k[1] == "manual"}
    assert wheel == {"GOOGL": 200.0, "HIMS": 2000.0, "PLTR": 300.0, "NVDA": 300.0, "MARA": 1000.0}
    assert manual == {"AMD": 300.0, "BAC": 1000.0, "GOOGL": 300.0, "NVDA": 500.0, "SOXL": 500.0}
    assert sum(sold.values()) == sum(sum(lot.qty for lot in v) for v in before.values())


def _stock(
    s,
    n: int,
    when: datetime,
    qty: float,
    *,
    ref: str | None = None,
    book: str = "manual",
    codes: str = "O",
    symbol: str = "XYZ",
    price: float = 10.0,
) -> None:
    s.add(
        BrokerExecutionRow(
            dedupe_key=f"syn-{n}",
            source_kind="exec",
            source="live",
            trade_time=when,
            trade_date=when.date(),
            contract_ident=f"STK:{symbol}:USD",
            underlying=symbol,
            sec_type="STK",
            currency="USD",
            quantity=qty,
            price=price,
            proceeds=-qty * price,
            commission=-1.0,
            codes=codes,
            book=book,
            order_ref=ref,
        )
    )


def test_a_value_or_les_ref_keeps_its_book_and_a_manual_ref_is_manual(db) -> None:
    t0 = datetime(2026, 11, 20, 14, 0)
    with db() as s:
        _stock(s, 1, t0, 10, ref="value:7", book="value", symbol="AAA")
        _stock(s, 2, t0, 10, ref="les:3", book="les", symbol="BBB")
        _stock(s, 3, t0, 10, ref="manual:12", symbol="CCC")
        _stock(s, 4, t0, 10, ref="hedge:5", book="hedge", symbol="DDD")
    got = so.shares_by_origin()
    assert got == {
        "AAA": {"value": 10.0},
        "BBB": {"les": 10.0},
        "CCC": {"manual": 10.0},
        "DDD": {"hedge": 10.0},
    }


def test_a_tws_sell_takes_wheel_and_manual_fifo_but_never_value(db) -> None:
    t = datetime(2026, 11, 20, 14, 0)
    with db() as s:
        s.add(
            CandidateRow(
                candidate_id="c1",
                run_id="r",
                strategy="cash_secured_put",
                underlying="XYZ",
                right="P",
                strike=9.0,
                expiry=date(2026, 11, 20),
                payload={},
            )
        )
        s.add(
            FillRow(
                order_id=1, candidate_id="c1", action="SELL", filled_qty=1, avg_price=1, filled_at=t
            )
        )
        _stock(s, 1, t, 100)  # manual, oldest
        _stock(s, 2, t + timedelta(minutes=1), 100, ref="value:1", book="value")
        _stock(s, 3, t + timedelta(minutes=2), 100, codes="A;O")  # the assignment
        s.add(
            BrokerExecutionRow(
                dedupe_key="syn-opt",
                source_kind="exec",
                source="live",
                trade_time=t + timedelta(minutes=2),
                trade_date=t.date(),
                contract_ident="OPT:XYZ",
                underlying="XYZ",
                sec_type="OPT",
                right="P",
                strike=9.0,
                expiry=date(2026, 11, 20),
                currency="USD",
                quantity=1,
                price=0.0,
                proceeds=0.0,
                codes="A;C",
                book="manual",
            )
        )
        _stock(s, 4, t + timedelta(minutes=3), -150)  # a TWS sell, no ref
    got = so.shares_by_origin(["XYZ"])["XYZ"]
    assert got == {"value": 100.0, "wheel": 50.0}


def test_a_repair_sell_takes_wheel_first_and_a_value_sell_only_value(db) -> None:
    t = datetime(2026, 11, 20, 14, 0)
    with db() as s:
        _stock(s, 1, t, 100)  # manual
        _stock(s, 2, t + timedelta(minutes=1), 100, ref="value:1", book="value")
        _stock(s, 3, t + timedelta(minutes=2), -40, ref="value:2", book="value")
    assert so.shares_by_origin(["XYZ"])["XYZ"] == {"manual": 100.0, "value": 60.0}


def test_option_book_reclaims_a_manual_tagged_wheel_option() -> None:
    def row(book: str, day: date, strike: float = 12.0) -> BrokerExecutionRow:
        return BrokerExecutionRow(
            underlying="MARA",
            sec_type="OPT",
            right="P",
            strike=strike,
            expiry=date(2026, 7, 17),
            trade_date=day,
            book=book,
        )

    key = ("MARA", "P", 12.0, date(2026, 7, 17))
    wheel = {key}
    days = {key: {date(2026, 6, 24)}}
    assert so.option_book(row("manual", date(2026, 6, 24)), wheel, days) == "wheel"
    assert so.option_book(row("manual", date(2026, 6, 25)), wheel, days) == "manual"
    assert so.option_book(row("manual", date(2026, 6, 24), strike=13.0), wheel, days) == "manual"
    assert so.option_book(row("manual", date(2026, 6, 24)), wheel) == "wheel"
    assert so.option_book(row("system", date(2026, 6, 24)), set()) == "wheel"
    assert so.option_book(row("spreads", date(2026, 6, 24)), wheel) == "spreads"


def test_a_split_scales_the_open_lots(db) -> None:
    from src.storage.models import BrokerCorporateActionRow

    with db() as s:
        _stock(s, 1, datetime(2026, 11, 20, 14, 0), 10, price=100.0)
        s.add(
            BrokerCorporateActionRow(
                dedupe_key="split-1",
                event_date=date(2026, 11, 21),
                underlying="XYZ",
                description="XYZ SPLIT 2 FOR 1",
                source="flex",
            )
        )
    (lot,) = so.open_lots(["XYZ"])["XYZ"]
    assert (lot.qty, lot.cost) == (20.0, 50.0)


def test_a_sale_at_the_boundary_instant_is_not_a_flow(db) -> None:
    """A11-F01: ``open_lots(as_of=since)`` already holds a sale at the boundary instant as sold, so a
    flow window that also counted it would book its cash as Run 2 profit."""
    boundary = datetime(2026, 11, 20, 14, 0)
    with db() as s:
        _stock(s, 1, boundary - timedelta(hours=1), 10, symbol="AAA")
        _stock(s, 2, boundary, -10, symbol="AAA")  # sold at the boundary instant
        _stock(s, 3, boundary + timedelta(minutes=5), 5, symbol="BBB")  # after it: a flow
    assert so.open_lots(["AAA"], as_of=boundary) == {}  # the sale is already in the lots' state
    flows = so.stock_flows(boundary, boundary + timedelta(hours=1))
    assert [(f.symbol, f.qty) for f in flows] == [("BBB", 5.0)]
