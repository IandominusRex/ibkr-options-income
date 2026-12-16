"""Share attribution (value book spec §9.2): orderRef through the ledger, the wheel's own count W,
the wheel's view, fail-closed reads and the sell cap. Several of the seven fault drills are pinned
here; tests/test_value_fault_drills.py names all seven."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from src.common.books import attribute, is_value_order_ref, value_sell_cap
from src.common.schemas import PositionSnapshot
from src.common.value_view import ValueHolding
from src.ledger.contracts import stock_contract
from tests.value_book_fixtures import order


def test_the_wheel_sees_min_of_its_count_and_broker_less_value() -> None:
    v = ValueHolding("GOOGL", filled=30, pending_buy=10)
    ok = attribute(130, 100, v)
    assert (ok.wheel_view, ok.unexplained) == (90.0, 0.0)  # a pending buy errs short
    untagged = attribute(160, 130, ValueHolding("GOOGL", filled=30))  # a value fill counted twice
    assert untagged.unexplained == 0 and untagged.wheel_view == 130
    missing = attribute(130, 130, ValueHolding("GOOGL", filled=30))
    assert missing.unexplained == -30 and missing.wheel_view == 100  # errs short
    assert attribute(100, 120, ValueHolding("X")).wheel_view == 100  # never above the broker


def test_an_unreadable_value_db_leaves_the_wheel_only_what_the_broker_confirms() -> None:
    assert attribute(100, 100, None).wheel_view == 100
    assert attribute(130, 100, None).wheel_view == 0  # unexplained shares: no covered call


def test_a_value_sell_never_uncovers_a_wheel_call() -> None:
    assert value_sell_cap(30, 130, 1) == 30
    assert value_sell_cap(30, 120, 1) == 20  # the broker holds 20 fewer than the books say
    assert value_sell_cap(30, 100, 1) == 0
    assert is_value_order_ref("value:12") and not is_value_order_ref("CS:7")


def _exec(qty: float, price: float, when: str, *, ref: str | None = None, exec_id: str):
    from src.common.schemas import ParsedExecution

    return ParsedExecution(
        contract=stock_contract("GOOGL", "USD"),
        trade_time=datetime.fromisoformat(when).replace(tzinfo=UTC),
        quantity=qty,
        price=price,
        proceeds=-qty * price,
        exec_id=exec_id,
        account="U0000001",
        source_kind="exec",
        order_ref=ref,
    )


def test_an_order_ref_round_trips_live_flex_and_ingest(db) -> None:
    """Spec §9.2: IBKR keeps orderRef on every execution; a value fill is tagged by it, never by
    an order id (which collides across clientIds)."""
    from xml.etree import ElementTree

    from src.common.schemas import ParsedStatement
    from src.ledger.flex import _flex_trade
    from src.ledger.ingest import ingest
    from src.ledger.live import fill_to_execution
    from src.storage.models import BrokerExecutionRow
    from src.storage.wheel_shares import wheel_shares

    fill = SimpleNamespace(
        contract=SimpleNamespace(secType="STK", symbol="GOOGL", currency="USD"),
        execution=SimpleNamespace(
            shares=30,
            side="BOT",
            time=datetime(2026, 11, 2, 15, 1, tzinfo=UTC),
            price=150.0,
            execId="v1",
            permId=9,
            orderId=7,
            acctNumber="U0000001",
            orderRef="value:7",
        ),
    )
    live = fill_to_execution(fill)
    assert live is not None and live.order_ref == "value:7"
    el = ElementTree.fromstring(
        '<Trade assetCategory="STK" symbol="GOOGL" currency="USD" quantity="30" '
        'tradePrice="150" dateTime="20261102;100100" ibExecID="v1" orderReference="value:7" '
        'accountId="U0000001"/>'
    )
    flex = _flex_trade(el)
    assert flex is not None and flex.order_ref == "value:7"
    wheel = [
        _exec(100, 140.0, "2026-10-01T15:00:00", exec_id="w1"),  # an assignment at the strike
        _exec(-20, 160.0, "2026-10-20T15:00:00", exec_id="w2"),
    ]
    ingest(ParsedStatement(account="U0000001", executions=[*wheel, live]), source="flex")
    with db() as s:
        books = {r.exec_id: r.book for r in s.scalars(select(BrokerExecutionRow))}
    assert books == {"w1": "manual", "w2": "manual", "v1": "value"}
    w = wheel_shares(["googl"])["GOOGL"]
    assert w.shares == 80 and w.avg_cost == 140.0  # the value fill is not the wheel's


def test_a_flex_only_fill_backfills_the_order_ref_and_retags(db) -> None:
    """Drill: a fill that reached the ledger first without its orderRef is retagged when the
    Flex row carrying it arrives."""
    from src.common.schemas import ParsedStatement
    from src.ledger.ingest import ingest
    from src.storage.models import BrokerExecutionRow

    bare = _exec(30, 150.0, "2026-11-02T15:01:00", exec_id="v1")
    ingest(ParsedStatement(account="U0000001", executions=[bare]), source="csv")
    tagged = bare.model_copy(update={"order_ref": "value:7"})
    ingest(ParsedStatement(account="U0000001", executions=[tagged]), source="flex")
    with db() as s:
        row = s.scalars(select(BrokerExecutionRow)).one()
        assert (row.book, row.order_ref) == ("value", "value:7")


def _pos(symbol: str, qty: float, avg: float = 145.0) -> PositionSnapshot:
    return PositionSnapshot(
        symbol=symbol,
        sec_type="STK",
        position=qty,
        avg_cost=avg,
        market_value=qty * 150.0,
        underlying=symbol,
    )


def test_get_positions_gives_the_wheel_its_own_shares_at_its_own_cost(db, value_book_db) -> None:
    from src.common.schemas import ParsedStatement
    from src.ibkr.portfolio import wheel_view
    from src.ledger.ingest import ingest

    ingest(
        ParsedStatement(
            account="U0000001", executions=[_exec(100, 140.0, "2026-10-01T15:00:00", exec_id="w")]
        ),
        source="flex",
    )
    order("GOOGL", shares=30, filled=30, avg=150.0)
    out = wheel_view([_pos("GOOGL", 130), _pos("MSFT", 50)])
    g = next(p for p in out if p.symbol == "GOOGL")
    assert (g.position, g.avg_cost, g.market_value) == (100.0, 140.0, 15_000.0)
    assert next(p for p in out if p.symbol == "MSFT").position == 50  # not shared: untouched


# --------------------------------------------------------------------------- #
# Shares the ledger cannot yet explain still count as risk (audit A10-F01, plan Task 22, R-10)
# --------------------------------------------------------------------------- #


def _risk_only(positions: list[PositionSnapshot]) -> list[PositionSnapshot]:
    return [p for p in positions if p.risk_only]


def test_unexplained_shares_on_a_shared_name_reach_the_envelope(db, value_book_db) -> None:
    """Friday assignment on a name the value book also holds: the broker has 107, the ledger has
    no assignment row yet (W 0), the value book filled 7. The 100 unexplained shares used to leave
    every risk measure; they are now a risk-only line the shock engine counts."""
    from src.analytics.shock_inputs import build_inputs
    from src.ibkr.portfolio import wheel_view

    order("META", shares=7, filled=7, avg=600.0)
    positions = wheel_view([_pos("META", 107)])
    inputs = build_inputs(
        positions,
        nlv=300_000.0,
        value_by_name={},
        les_by_name={},
        ivs={},
        spots={"META": 150.0},
        beta_map={"META": 1.2, "SPY": 1.0},
        beta_smh_map={},
    )
    shares = sum(
        ln.qty
        for ln in inputs.lines
        if ln.symbol == "META" and ln.kind == "stock" and ln.book != "value"
    )
    assert shares == 100.0


def test_the_risk_only_line_is_the_unexplained_shares_at_the_brokers_cost(
    db, value_book_db
) -> None:
    from src.ibkr.portfolio import wheel_view

    order("META", shares=7, filled=7, avg=600.0)
    out = wheel_view([_pos("META", 107, avg=140.0)])
    [only] = out
    assert only.risk_only is True
    assert (only.position, only.avg_cost) == (100.0, 140.0)
    assert only.market_value == pytest.approx(100 * 150.0)  # the broker's mark, scaled


def test_a_name_with_a_wheel_view_and_unexplained_shares_gets_both_lines(db, value_book_db) -> None:
    from src.common.schemas import ParsedStatement
    from src.ibkr.portfolio import wheel_view
    from src.ledger.ingest import ingest

    ingest(
        ParsedStatement(
            account="U0000001", executions=[_exec(100, 140.0, "2026-10-01T15:00:00", exec_id="w")]
        ),
        source="flex",
    )
    order("GOOGL", shares=30, filled=30, avg=150.0)
    out = wheel_view([_pos("GOOGL", 150)])  # W 100, value 30, 20 unexplained
    view = [p for p in out if not p.risk_only]
    assert [p.position for p in view] == [100.0]
    assert [p.position for p in _risk_only(out)] == [20.0]


def test_a_fully_explained_name_gets_no_risk_only_line(db, value_book_db) -> None:
    from src.common.schemas import ParsedStatement
    from src.ibkr.portfolio import wheel_view
    from src.ledger.ingest import ingest

    ingest(
        ParsedStatement(
            account="U0000001", executions=[_exec(100, 140.0, "2026-10-01T15:00:00", exec_id="w")]
        ),
        source="flex",
    )
    order("GOOGL", shares=30, filled=30, avg=150.0)
    assert _risk_only(wheel_view([_pos("GOOGL", 130)])) == []


def test_risk_only_shares_back_no_covered_call() -> None:
    from src.strategies.covered_call import uncovered_call_capacity

    only = _pos("META", 100).model_copy(update={"risk_only": True})
    assert uncovered_call_capacity([only], "META") == 0
    own = _pos("META", 100)
    assert uncovered_call_capacity([own, only], "META") == 1  # only the wheel's own 100 count


def test_risk_only_shares_are_never_sold_or_trimmed() -> None:
    from src.orchestrator.repair_cards import sellable_shares

    only = _pos("META", 100).model_copy(update={"risk_only": True})
    assert sellable_shares([only]) == {}
    assert sellable_shares([_pos("META", 150), only]) == {"META": 150.0}


def test_a_stock_sell_of_unexplained_shares_is_refused(db, value_book_db) -> None:
    """The gate reads the attribution, not the snapshot's rows: the wheel's view is 0."""
    from src.common.schemas import AccountSnapshot, StockOrderIntent
    from src.engine.risk_engine import validate_stock_order

    att = attribute(107, 0, ValueHolding("META", filled=7))
    assert (att.wheel_view, att.unexplained) == (0.0, 100.0)
    account = AccountSnapshot(
        account="U1",
        net_liquidation=300_000.0,
        total_cash=100_000.0,
        buying_power=200_000.0,
        maintenance_margin=0.0,
        excess_liquidity=100_000.0,
    )
    only = _pos("META", 100).model_copy(update={"risk_only": True})
    sell = StockOrderIntent(
        side="SELL", symbol="META", qty=100, source="repair", ref_id="9", tapped=True
    )
    v = validate_stock_order(sell, account, [only], envelope=None, mid=150.0, attribution=att)
    assert "stock_sell_not_wheel_shares" in v.reasons


def test_the_daily_leg_does_not_double_count_a_share_that_moves_between_the_lines(
    db, monkeypatch
) -> None:
    """The risk-only line and the wheel's view share one holding key in the breaker's mark delta:
    shares the ledger later explains (risk-only to view) change the P&L of neither."""
    from src.execution import circuit_breakers as cb

    base = _pos("META", 107).model_copy(update={"unrealized_pnl": -700.0})
    monkeypatch.setattr(cb, "load_latest_position_snapshot", lambda before=None: [base])
    view = _pos("META", 7).model_copy(update={"unrealized_pnl": -49.0})
    only = _pos("META", 100).model_copy(update={"unrealized_pnl": -651.0, "risk_only": True})
    assert cb._mark_delta([view, only]) == pytest.approx(0.0)


def test_the_portfolio_page_shows_the_whole_holding_of_a_name_with_two_stock_lines() -> None:
    from src.api.routers.portfolio import _group_positions

    view = _pos("META", 7).model_copy(update={"unrealized_pnl": -49.0})
    only = _pos("META", 100).model_copy(update={"unrealized_pnl": -651.0, "risk_only": True})
    [group] = _group_positions([view, only])
    assert group.stock is not None
    assert (group.stock.position, group.stock.unrealized_pnl) == (107.0, -700.0)


def _bad_value_db(monkeypatch, tmp_path) -> None:
    bad = tmp_path / "value.db"
    bad.write_bytes(b"garbage")
    monkeypatch.setattr("src.common.value_view._path", lambda: bad)


def test_unreadable_value_db_drops_unexplained_stock(db, monkeypatch, tmp_path) -> None:
    from src.common.config import get_config
    from src.ibkr.portfolio import wheel_view

    _bad_value_db(monkeypatch, tmp_path)
    monkeypatch.setattr(get_config().value.book, "enabled", True)  # the book is on: every name
    out = wheel_view([_pos("MSFT", 50)])  # W is 0 in an empty ledger: 50 unexplained
    assert [p.position for p in out if not p.risk_only] == []  # none is the wheel's own
    assert [p.position for p in out if p.risk_only] == [50.0]  # but it still counts as risk


def test_with_the_book_off_an_unreadable_value_db_checks_only_the_names_it_may_hold(
    db, monkeypatch, tmp_path
) -> None:
    """Review I-10: book off + value.db unreadable used to put EVERY stock name through the W
    check, so positions vanished from every wheel caller (the wheel failed open on concentration).
    Now only the names in data/value_keep_fresh.json are checked; the wheel's other stock stays."""
    from src.common.config import get_config
    from src.common.value_keep_fresh import write_keep_fresh
    from src.ibkr.portfolio import wheel_view

    assert get_config().value.book.enabled is False
    _bad_value_db(monkeypatch, tmp_path)
    write_keep_fresh(["GOOGL"])
    out = wheel_view([_pos("GOOGL", 130), _pos("MSFT", 50)])
    own = [p for p in out if not p.risk_only]
    assert [p.symbol for p in own] == ["MSFT"]  # GOOGL: 130 unexplained -> none; MSFT untouched
    assert own[0].position == 50
    assert [(p.symbol, p.position) for p in out if p.risk_only] == [("GOOGL", 130.0)]


def test_with_the_book_off_no_keep_fresh_file_means_the_value_book_never_ran(
    db, monkeypatch, tmp_path
) -> None:
    from src.ibkr.portfolio import wheel_view

    _bad_value_db(monkeypatch, tmp_path)  # no value_keep_fresh.json (the fixture's tmp one)
    assert [p.symbol for p in wheel_view([_pos("MSFT", 50)])] == ["MSFT"]


def test_with_the_book_off_an_unreadable_keep_fresh_file_keeps_the_all_names_rule(
    db, monkeypatch, tmp_path
) -> None:
    import src.common.value_keep_fresh as kf
    from src.ibkr.portfolio import wheel_view

    _bad_value_db(monkeypatch, tmp_path)
    kf.KEEP_FRESH_FILE.write_text("not json at all", encoding="utf-8")
    out = wheel_view([_pos("MSFT", 50)])  # neither file readable: fail closed on everything
    assert [p for p in out if not p.risk_only] == []
    assert [p.position for p in out if p.risk_only] == [50.0]


def test_in_live_the_wheel_view_and_the_value_exposure_ignore_a_paper_value_db(
    db, value_book_db, monkeypatch
) -> None:
    """Review I-3: the book runs in paper only, so a paper value.db may never feed live gates."""
    from src.common.books import value_exposure
    from src.common.config import get_config
    from src.ibkr.portfolio import wheel_view

    order("GOOGL", shares=30, filled=30, avg=150.0)
    monkeypatch.setattr(get_config().value.book, "enabled", True)
    paper = wheel_view([_pos("GOOGL", 130)])  # paper: W is 0 in an empty ledger
    assert [p for p in paper if not p.risk_only] == []
    assert [p.position for p in paper if p.risk_only] == [100.0]  # 130 less the value's 30
    assert value_exposure().active is True
    monkeypatch.setattr(get_config().secrets, "live_trading", True)
    assert wheel_view([_pos("GOOGL", 130)])[0].position == 130  # the wheel's own, untouched
    off = value_exposure()
    assert (off.active, off.claim, off.by_name, off.earmarked) == (False, 0.0, {}, 0.0)


def test_a_split_corporate_action_restates_the_wheels_count() -> None:
    from src.storage.wheel_shares import split_ratio

    assert split_ratio("GOOGL(US02079K3059) SPLIT 20 FOR 1 (GOOGL, ...)") == 20.0
    assert split_ratio("XYZ SPLIT 1 FOR 10") == 0.1
    assert split_ratio("XYZ CASH DIVIDEND 0.20 USD") is None


def test_value_exposure_is_nothing_while_the_book_is_off(value_book_db, monkeypatch) -> None:
    from src.common.books import value_exposure
    from src.common.config import get_config

    order("GOOGL", shares=100, filled=100, avg=150.0)
    off = value_exposure()
    assert (off.active, off.claim, off.by_name) == (False, 0.0, {})
    monkeypatch.setattr(get_config().value.book, "enabled", True)
    on = value_exposure()
    assert on.by_name == {"GOOGL": 15_000.0} and on.claim == pytest.approx(11_250.0)
