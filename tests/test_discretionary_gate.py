"""Run 2 foundations Task 21: the manual stock source and the 5-point discretionary budget
(Mastermind §6A P4 b-c; rulings R-E1 to R-E3, R10).

``risk_engine.validate_stock_order`` is pure: a manual buy is gated by the envelope (hard) and then
by the budget (soft, a typed reason overrides it); a manual sell is the repair sell rule and never
meets the budget. Nothing here connects to IBKR.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.analytics.shock import measure
from src.common.books import attribute
from src.common.envelope_types import BookLine, EnvelopeRoom, ShockInputs
from src.common.schemas import (
    AccountSnapshot,
    OptionRight,
    PositionSnapshot,
    StockOrderIntent,
    Verdict,
)
from src.common.value_view import ValueHolding
from src.engine import envelope as env
from src.engine.risk_engine import discretionary_budget_reason, validate_stock_order

ACCOUNT = AccountSnapshot(
    account="DU1",
    net_liquidation=100_000.0,
    total_cash=50_000.0,
    buying_power=80_000.0,
    maintenance_margin=5_000.0,
    excess_liquidity=60_000.0,
)


def _inputs(*lines: BookLine) -> ShockInputs:
    return ShockInputs(
        lines=tuple(lines),
        betas={"NVDA": 1.5, "AAPL": 1.2, "QQQ": 1.1, "SPY": 1.0},
        betas_smh={},
        leverage={},
        governing={},
        tech_linked=frozenset(),
        semis=frozenset(),
        nlv=100_000.0,
    )


def _room(inputs: ShockInputs, *, s10_limit: float = 90.0) -> EnvelopeRoom:
    r = measure(inputs)
    return EnvelopeRoom(
        s10_gross=r.s10,
        s10_limit=s10_limit,
        uew=r.uew,
        uew_limit=9.0,
        t20_gross=r.t20,
        t20_limit=None,
        enforce="on",
        measured=True,
    )


def _buy(qty: int, *, reason: str | None = None, tapped: bool = True, sym: str = "NVDA"):
    return StockOrderIntent(
        side="BUY",
        symbol=sym,
        qty=qty,
        source="manual",
        ref_id="3",
        tapped=tapped,
        override_reason=reason,
    )


def _sell(qty: int, *, tapped: bool = True, sym: str = "NVDA"):
    return StockOrderIntent(
        side="SELL", symbol=sym, qty=qty, source="manual", ref_id="4", tapped=tapped
    )


def _qty_for(points: float, *, spot: float = 100.0) -> int:
    """Shares of a beta-1.5 name that add *points* to S10 (1.5 x 10% x spot x qty / NLV)."""
    return round(points / 100.0 * 100_000.0 / (1.5 * 0.10 * spot))


def test_a_manual_buy_inside_the_budget_passes() -> None:
    inputs = _inputs()
    qty = _qty_for(4.0)
    v = validate_stock_order(
        _buy(qty),
        ACCOUNT,
        [],
        envelope=(_room(inputs), inputs),
        mid=100.0,
        attribution=None,
        manual_shares={},
    )
    assert v.verdict == Verdict.PASS, v.reasons
    assert v.candidate_id == "manual:3"


def test_over_budget_needs_an_override() -> None:
    inputs = _inputs()
    qty = _qty_for(5.5)
    kw = {"envelope": (_room(inputs), inputs), "mid": 100.0, "attribution": None}
    over = validate_stock_order(_buy(qty), ACCOUNT, [], manual_shares={}, **kw)
    assert over.reasons == ["discretionary_over_budget"]
    ok = validate_stock_order(
        _buy(qty, reason="earnings drift, sized half"), ACCOUNT, [], manual_shares={}, **kw
    )
    assert ok.verdict == Verdict.PASS, ok.reasons


def test_the_envelope_is_still_hard() -> None:
    inputs = _inputs()
    qty = _qty_for(4.0)
    tight = _room(inputs, s10_limit=2.0)  # the buy takes S10 to 4.0, over the room
    v = validate_stock_order(
        _buy(qty, reason="earnings drift, sized half"),
        ACCOUNT,
        [],
        envelope=(tight, inputs),
        mid=100.0,
        attribution=None,
        manual_shares={},
    )
    assert "shock_budget" in v.reasons and v.verdict == Verdict.REJECT


def test_an_unmeasured_budget_fails_closed() -> None:
    inputs = _inputs()
    v = validate_stock_order(
        _buy(10),
        ACCOUNT,
        [],
        envelope=(_room(inputs), inputs),
        mid=100.0,
        attribution=None,
        manual_shares=None,  # the origin book could not be read
    )
    assert v.reasons == ["discretionary_unmeasured"]
    assert discretionary_budget_reason(None, 5.0, override=True) == "discretionary_unmeasured"
    assert discretionary_budget_reason(5.0, 5.0, override=False) is None
    assert discretionary_budget_reason(5.01, 5.0, override=True) is None


def test_manual_use_counts_only_manual_origin_shares() -> None:
    # 1,000 NVDA at $100 in the book (500 manual-origin, 500... all of it wheel + manual): the
    # use is the S10 of the 500 manual shares, never of the wheel's.
    inputs = _inputs(BookLine("NVDA", "stock", 1000.0, 100.0), BookLine("AAPL", "stock", 50, 200.0))
    use = env.manual_s10_use(inputs, {"NVDA": 500.0})
    only_manual = measure(_inputs(BookLine("NVDA", "stock", 500.0, 100.0))).s10
    assert use == pytest.approx(only_manual, abs=1e-6)
    assert env.manual_s10_use(inputs, {}) == pytest.approx(0.0, abs=1e-9)
    # a name the book holds no stock line for takes no S10; a book that cannot be valued is None
    assert env.manual_s10_use(inputs, {"ZZZZ": 10.0}) == pytest.approx(0.0, abs=1e-9)
    assert env.manual_s10_use(_inputs(BookLine("ZZZZ", "stock", 5.0, 10.0)), {"ZZZZ": 5.0}) is None


def test_manual_use_counts_what_the_buy_adds() -> None:
    inputs = _inputs(BookLine("NVDA", "stock", 1000.0, 100.0))
    qty = _qty_for(3.0)
    # 500 manual-origin shares already (3.75 points at $100 -> would be 7.5 points) plus the buy
    v = validate_stock_order(
        _buy(qty),
        ACCOUNT,
        [],
        envelope=(_room(inputs), inputs),
        mid=100.0,
        attribution=None,
        manual_shares={"NVDA": 200.0},
    )
    # use after = (200 + qty) shares: 3 + 3 = 6 points, over the 5-point budget
    assert v.reasons == ["discretionary_over_budget"]


def _call(sym: str = "NVDA", contracts: int = 2) -> PositionSnapshot:
    return PositionSnapshot(
        symbol=f"{sym} C",
        sec_type="OPT",
        position=-contracts,
        avg_cost=1.0,
        right=OptionRight.CALL,
        strike=200.0,
        underlying=sym,
    )


def test_a_manual_sell_never_takes_value_or_les_or_uncovers_a_call() -> None:
    # broker 400, the wheel's ledger count 300, the value book 100 filled: the wheel's view is 300 - 100
    att = attribute(400, 300, ValueHolding("NVDA", filled=100))
    positions = [_call(contracts=2)]
    # the view is min(300, 400 - 100) = 300; two short calls cover 200, so 100 may go
    uncovers = validate_stock_order(
        _sell(101), ACCOUNT, positions, envelope=None, mid=100.0, attribution=att
    )
    assert uncovers.reasons == ["stock_sell_uncovers_call"]
    not_wheel = validate_stock_order(
        _sell(400), ACCOUNT, positions, envelope=None, mid=100.0, attribution=att
    )
    assert not_wheel.reasons == ["stock_sell_not_wheel_shares"]
    ok = validate_stock_order(
        _sell(100), ACCOUNT, positions, envelope=None, mid=100.0, attribution=att
    )
    assert ok.verdict == Verdict.PASS, ok.reasons
    # broker 400 = W 300 + LES 100: the LES share is set aside, so 301 is more than the wheel's view
    les = attribute(400, 300, ValueHolding("NVDA"), les=100.0)
    assert (
        "stock_sell_not_wheel_shares"
        in validate_stock_order(
            _sell(301), ACCOUNT, [], envelope=None, mid=100.0, attribution=les
        ).reasons
    )
    # a sell is never budget-tested, whatever its size, and needs no envelope
    big = validate_stock_order(
        _sell(100),
        ACCOUNT,
        [],
        envelope=None,
        mid=100.0,
        attribution=attribute(100, 100, ValueHolding("NVDA")),
        manual_shares={"NVDA": 1_000_000.0},
    )
    assert big.verdict == Verdict.PASS


def test_a_manual_order_must_be_tapped() -> None:
    inputs = _inputs()
    buy = validate_stock_order(
        _buy(10, tapped=False),
        ACCOUNT,
        [],
        envelope=(_room(inputs), inputs),
        mid=100.0,
        attribution=None,
        manual_shares={},
    )
    assert "stock_not_tapped" in buy.reasons
    sell = validate_stock_order(
        _sell(10, tapped=False),
        ACCOUNT,
        [],
        envelope=None,
        mid=100.0,
        attribution=attribute(100, 100, ValueHolding("NVDA")),
    )
    assert sell.reasons == ["stock_not_tapped"]


def test_a_manual_order_is_allowed_in_live_through_the_same_gates(monkeypatch) -> None:
    from src.common.config import Config

    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    inputs = _inputs()
    v = validate_stock_order(
        _buy(_qty_for(1.0)),
        ACCOUNT,
        [],
        envelope=(_room(inputs), inputs),
        mid=100.0,
        attribution=None,
        manual_shares={},
    )
    assert v.verdict == Verdict.PASS, v.reasons


def test_the_ref_is_manual_and_the_fill_reconcilers_skip_it() -> None:
    from src.execution.stock_orders import STOCK_REF_PREFIXES, is_stock_order_id

    assert is_stock_order_id("manual:7") is True
    assert "manual:" in STOCK_REF_PREFIXES
    assert is_stock_order_id("repair:7") and is_stock_order_id("les:7")
    assert not is_stock_order_id("a1b2c3")


def test_the_budget_key_ships_five_points() -> None:
    from src.common.config import get_envelope_cfg

    assert get_envelope_cfg().discretionary_budget_points == 5.0


def test_the_budget_canary_rejects(db) -> None:
    from src.engine.canaries import run_canaries, session_outcome
    from tests.test_canaries import _book, _sizing

    acct, inputs, room = _book()
    results = run_canaries(acct, [], (room, inputs), _sizing())
    by = {r.name: r for r in results}
    assert by["discretionary_budget"].outcome == "pass"
    assert by["discretionary_budget"].expected == ("discretionary_over_budget",)
    assert session_outcome(results) == "pass"


# --------------------------------------------------------------------------- the storage


def test_an_intent_is_decided_once_and_expires_after_ten_minutes(db) -> None:
    from src.storage import discretionary as disc

    first = disc.create_intent("BUY", "nvda", 10, "telegram")
    stored = disc.load_intent(first)
    assert stored is not None
    assert (stored.side, stored.symbol, stored.qty, stored.status) == ("BUY", "NVDA", 10, "pending")
    assert stored.requested_by == "telegram"
    # numbers may be written while it is pending; the first terminal status wins
    assert disc.set_status(first, "pending", numbers={"s10_before": 1.0})
    assert disc.set_status(first, "sent", result="filled")
    assert not disc.set_status(first, "cancelled")  # already decided
    done = disc.load_intent(first)
    assert done is not None and done.status == "sent" and done.numbers == {"s10_before": 1.0}
    assert disc.load_intent(9999) is None

    old = disc.create_intent("SELL", "AAPL", 5, "web")
    young = disc.create_intent("SELL", "AAPL", 5, "web")
    from src.storage.db import session_scope
    from src.storage.models import DiscretionaryIntentRow

    with session_scope() as s:
        row = s.get(DiscretionaryIntentRow, old)
        assert row is not None
        row.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=11)
    assert disc.expire_stale(datetime.now(UTC)) == 1
    o, y = disc.load_intent(old), disc.load_intent(young)
    assert o is not None and o.status == "expired" and o.decided_at is not None
    assert y is not None and y.status == "pending"
    assert not disc.set_status(old, "sent")  # an expired intent can never be sent
