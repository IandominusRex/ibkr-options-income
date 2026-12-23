"""Tests for Phase 7: Execution Engine.

All IB and Telegram calls are mocked — no TWS or live Telegram API needed.
DB tests use tmp_path + SQLite so they never touch production state.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.common.market_hours import today_et
from src.common.schemas import (
    AccountSnapshot,
    ApprovalStatus,
    OptionQuote,
    OptionRight,
    OrderState,
    PositionSnapshot,
    ScoreCard,
    Strategy,
    TradeCandidate,
    Verdict,
)
from src.execution.order_builder import build_limit_order
from src.storage.models import ApprovalRow, FillRow, OrderRow

# The send-time re-gate (src/execution/approval.py) recomputes DTE from `expiry` against
# today_et() (exchange time), not the local wall-clock date — anchor fixtures there so the
# cumulative-regate DTE window test holds regardless of local timezone (see "keep expiry
# consistent with dte at run time" below).
_TODAY = today_et()

# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def _make_candidate(
    candidate_id: str = "cand-001",
    underlying: str = "AAPL",
    strategy: Strategy = Strategy.CASH_SECURED_PUT,
    premium: float = 1.55,
    roc_pct: float = 1.8,
    annualized_yield_pct: float = 22.0,
    contracts: int = 1,
    collateral: float = 3_800.0,
    delta: float = -0.25,  # negative for PUT (IBKR convention)
    dte: int = 30,
    current_iv: float | None = None,
) -> TradeCandidate:
    scores = ScoreCard(
        symbol=underlying,
        iv_score=75.0,
        technical_score=65.0,
        fundamental_score=80.0,
        liquidity_score=88.0,
        assignment_safety_score=72.0,
    )
    return TradeCandidate(
        candidate_id=candidate_id,
        strategy=strategy,
        underlying=underlying,
        right=OptionRight.PUT,
        strike=185.0,
        expiry=_TODAY + timedelta(days=dte),  # keep expiry consistent with dte at run time
        contracts=contracts,
        premium=premium,
        collateral=collateral,
        roc_pct=roc_pct,
        annualized_yield_pct=annualized_yield_pct,
        breakeven=183.45,
        prob_otm=0.75,
        delta=delta,
        iv_rank=68.0,
        current_iv=current_iv,
        dte=dte,
        scores=scores,
        blended_score=77.2,
    )


def _make_quote(bid: float | None = 1.50, ask: float | None = 1.60) -> OptionQuote:
    return OptionQuote(
        underlying="AAPL",
        right=OptionRight.PUT,
        strike=185.0,
        expiry=_TODAY + timedelta(days=30),
        bid=bid,
        ask=ask,
    )


def _make_account() -> AccountSnapshot:
    return AccountSnapshot(
        account="DU123456",
        net_liquidation=200_000.0,
        total_cash=150_000.0,
        buying_power=120_000.0,
        maintenance_margin=10_000.0,
        excess_liquidity=110_000.0,
    )


def _db_setup(tmp_path, monkeypatch) -> None:
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()


@pytest.fixture(autouse=True)
def _no_network_fundamentals(monkeypatch):
    """`process_queued_orders`'s Phase 1 re-fetches earnings via `get_fundamental_stats`
    (2026-09-11 fix) — a real network/yfinance boundary. Default every test in this file to a
    fast, deterministic "no known earnings" result so the 14+ tests that exercise that path
    don't silently start making real network calls; a test that specifically exercises the
    fresh-earnings behavior overrides this with its own `monkeypatch.setattr` afterward."""
    from src.common.schemas import FundamentalStats

    monkeypatch.setattr(
        "src.execution.approval.get_fundamental_stats",
        lambda symbol: FundamentalStats(symbol=symbol),
    )


# --------------------------------------------------------------------------- #
# order_builder
# --------------------------------------------------------------------------- #


def test_build_limit_order_penny_tick_below_3():
    """Sub-$3 premium uses $0.01 ticks (penny pilot): mid 1.523 → 1.52."""
    quote = _make_quote(bid=1.446, ask=1.60)  # mid = 1.523
    order = build_limit_order(_make_candidate(), quote)
    assert order.lmtPrice == 1.52


def test_build_limit_order_nickel_tick_at_or_above_3():
    """Premium >= $3 uses $0.05 ticks: mid 3.53 → 3.55."""
    quote = _make_quote(bid=3.51, ask=3.55)  # mid = 3.53
    order = build_limit_order(_make_candidate(), quote)
    assert order.lmtPrice == 3.55


def test_build_limit_order_exact_tick_unchanged():
    """Mid of 1.50 exactly should stay 1.50."""
    quote = _make_quote(bid=1.40, ask=1.60)  # mid = 1.50
    order = build_limit_order(_make_candidate(), quote)
    assert order.lmtPrice == 1.50


def test_build_limit_order_raises_on_no_mid_both_none():
    quote = _make_quote(bid=None, ask=None)
    with pytest.raises(ValueError, match="No mid price"):
        build_limit_order(_make_candidate(), quote)


def test_build_limit_order_raises_on_no_mid_missing_ask():
    quote = _make_quote(bid=1.50, ask=None)
    with pytest.raises(ValueError, match="No mid price"):
        build_limit_order(_make_candidate(), quote)


def test_build_limit_order_is_sell_day():
    quote = _make_quote()
    order = build_limit_order(_make_candidate(), quote)
    assert order.action == "SELL"
    assert order.tif == "DAY"


def test_build_limit_order_uses_candidate_contracts():
    quote = _make_quote()
    order = build_limit_order(_make_candidate(contracts=3), quote)
    assert order.totalQuantity == 3


# --------------------------------------------------------------------------- #
# order_builder — reprice_limit (chase logic)
# --------------------------------------------------------------------------- #


def test_reprice_sell_steps_toward_bid():
    from src.execution.order_builder import reprice_limit

    # mid 1.52, bid 1.44 → step 0.34 of (1.52-1.44) → 1.52-0.0272=1.4928 → 1.49
    assert reprice_limit("SELL", 1.52, bid=1.44, ask=1.60, step_pct=0.34) == 1.49


def test_reprice_sell_honors_premium_floor():
    from src.execution.order_builder import reprice_limit

    # A floor at 1.50 clamps the down-step (which would otherwise land at 1.49).
    assert reprice_limit("SELL", 1.52, bid=1.44, ask=1.60, step_pct=0.34, floor=1.50) == 1.50


def test_reprice_sell_none_when_already_at_floor():
    from src.execution.order_builder import reprice_limit

    # Current limit already at the floor → no improving move.
    assert reprice_limit("SELL", 1.50, bid=1.44, ask=1.60, step_pct=0.34, floor=1.50) is None


def test_reprice_sell_none_when_bid_not_below_limit():
    from src.execution.order_builder import reprice_limit

    assert reprice_limit("SELL", 1.50, bid=1.50, ask=1.60, step_pct=0.34) is None
    assert reprice_limit("SELL", 1.50, bid=None, ask=1.60, step_pct=0.34) is None


def test_reprice_buy_steps_toward_ask_with_ceiling():
    from src.execution.order_builder import reprice_limit

    # 1.00 toward ask 1.20, step 0.5 → 1.10; ceiling 1.05 clamps to 1.05.
    assert reprice_limit("BUY", 1.00, bid=0.90, ask=1.20, step_pct=0.5) == 1.10
    assert reprice_limit("BUY", 1.00, bid=0.90, ask=1.20, step_pct=0.5, ceiling=1.05) == 1.05


def test_reprice_never_rounds_under_its_floor_or_over_its_ceiling():
    """Review M-1: tick rounding is to the nearest tick, so a step whose target cleared the floor
    could still land up to half a tick under it. Mid 3.10, bid 2.90, ask 3.30, 3% cap: the
    floor is 3.007; a 3.0125 target rounds to 3.00, a limit under the cap."""
    from src.execution.order_builder import concession_floor, reprice_limit

    cap = concession_floor(3.10, 2.90, 3.30, 3.0, 0.0)
    assert cap == pytest.approx(3.007)
    # 3.05 -> a quarter of the way to the bid is 3.0125; nearest tick is 3.00 (under the cap).
    # The next tick up, 3.05, is where it already stands: no improving move, the chase stops.
    assert reprice_limit("SELL", 3.05, bid=2.90, ask=3.30, step_pct=0.25, floor=cap) is None
    # From further up the same target steps to the first tick at or above the cap.
    assert reprice_limit("SELL", 3.30, bid=2.90, ask=3.30, step_pct=0.9, floor=cap) == 3.05
    # Below $3.00 the tick is a cent: a floor of 1.994 lands on 2.00, not 1.99.
    assert reprice_limit("SELL", 2.10, bid=1.90, ask=2.30, step_pct=0.9, floor=1.994) == 2.00
    # A limit exactly on a tick that equals the floor is kept, not pushed up.
    assert reprice_limit("SELL", 1.52, bid=1.44, ask=1.60, step_pct=0.34, floor=1.50) == 1.50
    # The BUY side is symmetric: never rounded over its ceiling.
    assert reprice_limit("BUY", 2.00, bid=1.90, ask=2.60, step_pct=0.5, ceiling=2.296) == 2.29
    assert reprice_limit("BUY", 3.20, bid=3.00, ask=3.60, step_pct=0.5, ceiling=3.396) == 3.35
    assert reprice_limit("BUY", 3.35, bid=3.00, ask=3.60, step_pct=0.1, ceiling=3.396) is None


def test_concession_floor_is_the_highest_of_the_three_floors():
    from src.execution.order_builder import concession_floor

    # cap floor 2.00 * 0.97 = 1.94; bid + a quarter of the spread = 1.80 + 0.10 = 1.90; premium 1.24
    assert concession_floor(2.00, 1.80, 2.20, 3.0, 1.24) == pytest.approx(1.94)
    # a high fresh bid lifts the second floor over the cap floor
    assert concession_floor(2.00, 1.96, 2.04, 3.0, 0.0) == pytest.approx(1.98)
    # the premium floor wins when it is highest
    assert concession_floor(2.00, 1.80, 2.20, 3.0, 1.99) == pytest.approx(1.99)
    # a 0% cap never lets the limit go under where it started
    assert concession_floor(2.00, 1.80, 2.20, 0.0, 0.0) == pytest.approx(2.00)


def test_reprice_rejects_bad_step_pct():
    from src.execution.order_builder import reprice_limit

    assert reprice_limit("SELL", 1.52, bid=1.44, ask=1.60, step_pct=0.0) is None
    assert reprice_limit("SELL", 1.52, bid=1.44, ask=1.60, step_pct=1.5) is None


# --------------------------------------------------------------------------- #
# executor — execute_candidate
# --------------------------------------------------------------------------- #


def _make_mock_ib(filled: bool = True, fill_qty: float = 1.0, avg_price: float = 1.52) -> MagicMock:
    mock_ib = MagicMock()

    qualified = MagicMock()
    qualified.conId = 12345678
    mock_ib.qualifyContractsAsync = AsyncMock(return_value=[qualified])

    ticker = MagicMock()
    # A 7.9% market around the same 1.52 mid: inside the send-time spread cap (R1c) that the
    # old 1.44 x 1.60 (10.5%) now trips.
    ticker.bid = 1.46
    ticker.ask = 1.58
    # Live greeks present by default: delta in the CSP range so the send-time re-gate passes,
    # IV available so entry_iv is captured (and the executor's greeks-wait exits immediately).
    # The degradation test overrides modelGreeks=None with a short quote_timeout.
    greeks = MagicMock()
    greeks.delta = -0.20
    greeks.impliedVol = 0.40
    ticker.modelGreeks = greeks
    mock_ib.reqMktData.return_value = ticker
    mock_ib.cancelMktData = MagicMock()

    mock_fill = MagicMock()
    mock_fill.execution.execId = "0001.01.01"
    mock_fill.execution.shares = fill_qty
    mock_fill.execution.avgPrice = avg_price
    mock_fill.commissionReport.commission = 0.65

    mock_trade = MagicMock()
    mock_trade.isDone.return_value = True
    mock_trade.order.orderId = 42
    mock_trade.orderStatus.status = "Filled" if filled else "Inactive"
    mock_trade.orderStatus.filled = fill_qty if filled else 0.0
    mock_trade.orderStatus.avgFillPrice = avg_price if filled else 0.0
    mock_trade.fills = [mock_fill] if filled else []

    mock_ib.placeOrder.return_value = mock_trade
    mock_ib.cancelOrder = MagicMock()
    # The broker's open orders (``settle_terminal`` reads them before any non-fill terminal state is
    # recorded): none by default, so a cancel or a rejection is confirmed gone.
    mock_ib.reqOpenOrdersAsync = AsyncMock(return_value=[])

    return mock_ib


def _make_mock_bot() -> AsyncMock:
    bot = AsyncMock()
    bot.send_message = AsyncMock()
    return bot


async def test_execute_candidate_writes_fill_row(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    from sqlalchemy import select

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib(filled=True, fill_qty=1.0, avg_price=1.52)
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        fills = s.execute(select(FillRow).where(FillRow.order_id == order_id)).scalars().all()
        order_row = s.get(OrderRow, order_id)

    assert len(fills) == 1
    assert fills[0].filled_qty == 1.0
    assert fills[0].avg_price == pytest.approx(1.52)
    assert fills[0].is_live is False
    assert order_row.state == OrderState.FILLED
    assert order_row.filled_qty == 1.0


async def test_execute_candidate_chases_fill_by_repricing(monkeypatch, tmp_path):
    """With chase enabled, an unfilled order is repriced toward the bid then fills."""
    _db_setup(tmp_path, monkeypatch)

    import src.execution.executor as ex_mod
    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.is_live = False
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.reprice_enabled = True
    mock_cfg.execution.reprice_interval_seconds = 0.0  # reprice on the first poll
    mock_cfg.execution.max_reprices = 1
    mock_cfg.execution.reprice_step_pct = 0.34
    # R5: the entry chase reads the entry_chase block (this was `reprice_*` before).
    from src.common.config import EntryChaseCfg

    mock_cfg.execution.entry_chase = EntryChaseCfg.model_construct(
        interval_seconds=0.0,
        max_reprices=1,
        step_pct=0.34,
        timeout_minutes=1.0,
        max_concession_pct=3.0,
        regate_each_reprice=True,
    )
    mock_cfg.execution.quote_timeout_seconds = 10.0
    mock_cfg.risk = {"live_execution": {"min_live_premium_ratio": 0.80}}
    monkeypatch.setattr(ex_mod, "get_config", lambda: mock_cfg)
    monkeypatch.setattr(ex_mod.asyncio, "sleep", AsyncMock())

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    mock_ib = _make_mock_ib(filled=True, fill_qty=1.0, avg_price=1.49)
    # Not done for the first three isDone() checks (while-guard, reprice-guard, and the re-check
    # after the awaited requote), done after.
    calls = {"n": 0}

    def _isdone() -> bool:
        calls["n"] += 1
        return calls["n"] >= 4

    mock_ib.placeOrder.return_value.isDone.side_effect = _isdone
    mock_bot = _make_mock_bot()

    from src.execution.executor import execute_candidate

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    # Two placeOrder calls: the initial mid-price order + one reprice toward the bid.
    assert mock_ib.placeOrder.call_count == 2
    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        assert row.state == OrderState.FILLED
        assert row.limit_price == 1.50  # mid 1.52 stepped down toward bid 1.46 (1.4996)


def test_record_outcome_sets_and_does_not_clobber(monkeypatch, tmp_path):
    """The learning loop records the eventual outcome and never overwrites a set one."""
    _db_setup(tmp_path, monkeypatch)

    from src.claude.memory import FILLED, USER_REJECTED, record_outcome
    from src.storage.db import session_scope
    from src.storage.models import ClaudeMemoryRow

    with session_scope() as s:
        s.add(
            ClaudeMemoryRow(
                scan_date=date.today(),
                underlying="AAPL",
                strategy_type="covered_call",
                recommendation="sell",
                candidate_id="cand-x",
            )
        )

    record_outcome("cand-x", FILLED)
    with session_scope() as s:
        row = s.query(ClaudeMemoryRow).filter_by(candidate_id="cand-x").one()
        assert row.outcome == "filled"
        # record_outcome stamps outcome_date with today_et() (exchange time), not the local
        # wall-clock date.
        assert row.outcome_date == today_et()

    # A later outcome must NOT clobber the recorded one.
    record_outcome("cand-x", USER_REJECTED)
    with session_scope() as s:
        row = s.query(ClaudeMemoryRow).filter_by(candidate_id="cand-x").one()
        assert row.outcome == "filled"

    # Unknown candidate / None are safe no-ops (never raise).
    record_outcome("does-not-exist", FILLED)
    record_outcome(None, FILLED)


async def test_execute_candidate_rejects_roll(monkeypatch, tmp_path):
    """A ROLL delegates to the combo executor, never the single-leg (naked SELL) path.

    With no resolvable short to buy back (mock IB returns 0 positions), the roll is refused
    and nothing is transmitted — the key safety property: a ROLL is never sent as a naked SELL.
    """
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib()
    mock_bot = _make_mock_bot()

    await execute_candidate(
        mock_ib, mock_bot, "99999", order_id, _make_candidate(strategy=Strategy.ROLL)
    )

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
    assert row.state == OrderState.REJECTED
    mock_ib.placeOrder.assert_not_called()
    assert "Roll NOT placed" in mock_bot.send_message.call_args.kwargs["text"]


async def test_execute_candidate_stores_entry_iv(monkeypatch, tmp_path):
    """When the live quote carries greeks, the fill records entry_iv (IV-spike baseline)."""
    _db_setup(tmp_path, monkeypatch)

    from sqlalchemy import select

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib(filled=True, fill_qty=1.0, avg_price=1.52)
    greeks = MagicMock()
    greeks.delta = -0.20  # in CSP range → live re-gate passes
    greeks.impliedVol = 0.42
    mock_ib.reqMktData.return_value.modelGreeks = greeks
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        fill = s.execute(select(FillRow).where(FillRow.order_id == order_id)).scalars().one()
    assert fill.entry_iv == pytest.approx(0.42)


async def test_execute_candidate_sends_telegram_confirmation(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib(filled=True)
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    mock_bot.send_message.assert_called_once()
    call_kwargs = mock_bot.send_message.call_args.kwargs
    assert "AAPL" in call_kwargs["text"]
    assert "Filled" in call_kwargs["text"]


async def test_execute_candidate_marks_rejected_on_ib_reject(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib(filled=False)
    mock_ib.placeOrder.return_value.orderStatus.status = "Inactive"
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)

    assert row.state == OrderState.REJECTED
    mock_bot.send_message.assert_called_once()
    assert "rejected" in mock_bot.send_message.call_args.kwargs["text"].lower()


async def test_execute_candidate_humanizes_live_regate_reasons(monkeypatch, tmp_path):
    """A live-mode re-gate rejection must store/announce humanised reasons, never a
    bare Python list repr like "['live_premium_collapse']" — that string used to
    land verbatim in row.detail (what the web Orders table renders) and in the
    Telegram message and failure notification."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.executor.validate_live_quote",
        lambda candidate, quote, sizing=None: RiskVerdict(
            candidate_id=candidate.candidate_id,
            verdict=Verdict.REJECT,
            reasons=["live_premium_collapse", "live_no_mid"],
        ),
    )

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib(filled=True)
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)

    assert row.state == OrderState.REJECTED
    assert "live_premium_collapse" not in row.detail
    assert "collapsed well below the approved premium" in row.detail
    assert "no live two-sided market" in row.detail

    call_text = mock_bot.send_message.call_args.kwargs["text"]
    assert "live_no_mid" not in call_text
    assert "collapsed well below the approved premium" in call_text


async def test_live_regate_reject_reports_live_vs_approved_numbers(monkeypatch, tmp_path):
    """The re-gate must say what it saw — on 2026-09-30 three rejects gave no live
    bid/ask/delta anywhere, so telling a stale scan quote from a real move took a
    Black-Scholes reconstruction. The real validate_live_quote runs here."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.quote_timeout_seconds = 1.0
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib()
    ticker = mock_ib.reqMktData.return_value
    ticker.bid, ticker.ask = 0.90, 1.00  # mid 0.95 vs approved 1.55 -> collapse
    ticker.modelGreeks.delta = -0.15  # below the 0.20 floor
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
    assert row.state == OrderState.REJECTED
    assert "live mid $0.95 vs approved $1.55" in row.detail
    assert "live Δ 0.15 vs approved 0.25" in row.detail
    mock_ib.placeOrder.assert_not_called()


async def test_fetch_quote_treats_nan_bid_as_missing(monkeypatch):
    """A fresh ib_async ticker starts at NaN, not None — a NaN bid must not count as a
    quote or leak into the OptionQuote the re-gate and the order builder read."""
    mock_cfg = MagicMock()
    mock_cfg.execution.quote_timeout_seconds = 0.3
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    from src.execution.executor import _fetch_quote

    mock_ib = _make_mock_ib()
    ticker = mock_ib.reqMktData.return_value
    ticker.bid = float("nan")
    ticker.ask = 1.60

    quote, _ = await _fetch_quote(mock_ib, _make_candidate())
    assert quote.bid is None
    assert quote.ask == 1.60


async def test_execute_candidate_marks_rejected_on_qualify_failure(monkeypatch, tmp_path):
    """Qualification failure must mark the order REJECTED without re-raising."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.quote_timeout_seconds = 5.0
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib()
    # Return empty list — qualification failure
    mock_ib.qualifyContractsAsync = AsyncMock(return_value=[])
    mock_bot = _make_mock_bot()

    # Must NOT raise — executor handles the exception gracefully to protect the approval loop.
    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
    assert row.state == OrderState.REJECTED


async def test_a_qualify_that_never_answers_sends_no_order(monkeypatch, tmp_path):
    """Audit O4-F05: the Gateway is up and silent. The qualify is bounded, the order is
    REJECTED and nothing reaches ``placeOrder`` (a timeout never leads to an order)."""
    import asyncio

    import src.ibkr.contracts as contracts

    monkeypatch.setattr(contracts, "QUALIFY_TIMEOUT_SECONDS", 0.05)
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.quote_timeout_seconds = 5.0
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    async def _never(*_a, **_k):
        await asyncio.Event().wait()

    mock_ib = _make_mock_ib()
    mock_ib.qualifyContractsAsync = _never
    await asyncio.wait_for(
        execute_candidate(mock_ib, _make_mock_bot(), "99999", order_id, _make_candidate()),
        timeout=10,
    )

    mock_ib.placeOrder.assert_not_called()
    with dbmod.session_scope() as s:
        assert s.get(OrderRow, order_id).state == OrderState.REJECTED


# --------------------------------------------------------------------------- #
# approval — process_queued_orders
# --------------------------------------------------------------------------- #


def _insert_queued_order(
    session,
    candidate_id: str = "cand-001",
    expires_at: datetime | None = None,
) -> tuple[int, int]:
    """Insert an ApprovalRow + QUEUED OrderRow; return (approval_id, order_id)."""
    if expires_at is None:
        expires_at = datetime.now(UTC) + timedelta(hours=1)
    approval = ApprovalRow(
        candidate_id=candidate_id,
        status=ApprovalStatus.APPROVED,
        expires_at=expires_at,
    )
    session.add(approval)
    session.flush()
    order = OrderRow(
        candidate_id=candidate_id,
        approval_id=approval.id,
        state=OrderState.QUEUED,
    )
    session.add(order)
    session.flush()
    return approval.id, order.id


def _insert_candidate_row(session, candidate: TradeCandidate) -> None:
    from src.storage.models import CandidateRow

    row = CandidateRow(
        candidate_id=candidate.candidate_id,
        run_id="run-test",
        strategy=candidate.strategy.value,
        underlying=candidate.underlying,
        right=candidate.right.value,
        strike=candidate.strike,
        expiry=candidate.expiry,
        blended_score=candidate.blended_score,
        payload=candidate.model_dump(mode="json"),
    )
    session.add(row)


async def test_process_queued_orders_expires_ttl(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)

    expired_at = datetime.now(UTC) - timedelta(minutes=5)
    with dbmod.session_scope() as session:
        approval_id, order_id = _insert_queued_order(session, "cand-ttl", expires_at=expired_at)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=_make_account())
    )

    await process_queued_orders(mock_ib, mock_bot, "99999")

    with dbmod.session_scope() as s:
        approval = s.get(ApprovalRow, approval_id)
        order = s.get(OrderRow, order_id)

    assert approval.status == ApprovalStatus.EXPIRED
    assert order.state == OrderState.CANCELLED
    assert order.detail == "TTL expired"


async def test_process_queued_orders_defers_outside_rth(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = True
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: False)

    with dbmod.session_scope() as session:
        _, order_id = _insert_queued_order(session, "cand-rth")

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_ib.accountSummary.return_value = []
    mock_ib.portfolio.return_value = []
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    with dbmod.session_scope() as s:
        order = s.get(OrderRow, order_id)

    # Must still be QUEUED — deferred, not cancelled
    assert order.state == OrderState.QUEUED


async def test_process_queued_orders_cancels_if_candidate_not_found(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    account_snap = _make_account()
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    with dbmod.session_scope() as session:
        # Insert order but no CandidateRow
        _, order_id = _insert_queued_order(session, "missing-cand")

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    with dbmod.session_scope() as s:
        order = s.get(OrderRow, order_id)

    assert order.state == OrderState.CANCELLED
    assert "not found" in (order.detail or "").lower()


async def test_process_queued_orders_cancels_if_revalidation_fails(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    account_snap = _make_account()
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    from src.common.schemas import RiskVerdict

    mock_verdict = RiskVerdict(
        candidate_id="cand-001",
        verdict=Verdict.REJECT,
        reasons=["margin_limit"],
    )
    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [mock_verdict],
    )

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    with dbmod.session_scope() as s:
        order = s.get(OrderRow, order_id)

    assert order.state == OrderState.CANCELLED
    assert "Re-validation failed" in (order.detail or "")


async def test_a_dedupe_pre_gate_cancel_says_what_actually_displaced_the_order(
    monkeypatch, tmp_path
):
    """I1: the re-gate keeps the per-symbol dedupe ON; the message must stay honest.

    The batch here is the pending-order queue, so a `dedupe_pre_gate` reject means another
    *approved* order on the same underlying outranked this one — not "a better strike from a
    fresh scan won", which is what the scan-side humanised label for this code says. The bare
    code says nothing at all. The cancellation message names the real cause; the verdict and
    the gate call itself are untouched.
    """
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(
                candidate_id="cand-001", verdict=Verdict.REJECT, reasons=["dedupe_pre_gate"]
            )
        ],
    )

    sent: list[dict] = []

    async def _capture(kind, **kwargs):
        sent.append({"kind": kind, **kwargs})

    monkeypatch.setattr("src.notify.sender.send_order_notification", _capture)

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    await process_queued_orders(mock_ib, AsyncMock(), "99999")

    with dbmod.session_scope() as s:
        detail = s.get(OrderRow, order_id).detail or ""

    assert "Re-validation failed" in detail
    assert "dedupe_pre_gate" in detail  # the raw code stays in the audit record
    assert "another approved order on the same underlying outranked this one" in detail
    assert sent and "another approved order on the same underlying" in sent[0]["failure_reason"]


async def test_a_non_dedupe_cancel_message_is_unchanged(monkeypatch, tmp_path):
    """The clarifying clause is scoped to the one reason that needs it."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id="cand-001", verdict=Verdict.REJECT, reasons=["margin_limit"])
        ],
    )

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    await process_queued_orders(mock_ib, AsyncMock(), "99999")

    with dbmod.session_scope() as s:
        detail = s.get(OrderRow, order_id).detail or ""

    assert detail == "Re-validation failed: ['margin_limit']"


async def test_process_queued_orders_calls_execute_for_valid_order(monkeypatch, tmp_path):
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    account_snap = _make_account()
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    from src.common.schemas import RiskVerdict

    mock_verdict = RiskVerdict(candidate_id="cand-001", verdict=Verdict.PASS, reasons=[])
    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [mock_verdict],
    )

    executed: list[tuple] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append((order_id, candidate.candidate_id))

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    assert len(executed) == 1
    assert executed[0][0] == order_id
    assert executed[0][1] == candidate.candidate_id


async def test_process_queued_orders_cumulative_regate_rejects_second(monkeypatch, tmp_path):
    """Two same-ticker QUEUED orders are re-validated as a BATCH: the first fits the per-ticker
    cap, the second breaches it cumulatively and is cancelled (cumulative-aware send-time gate)."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    # D1: concentration is now measured in RISK UNITS (collateral x IV x sqrt(DTE/365)), not
    # raw collateral. net-liq 100k -> max_ticker_risk = 5% of 100k = 5,000 risk units. Two
    # AAPL CSPs @ 10,000 collateral / 100% IV / 28 DTE ~= 2,770 risk units each (10000 * 1.00 *
    # sqrt(28/365)): the first fits (2,770 <= 5,000) and is charged; the cumulative second
    # (~5,540) breaches the cap. 10,000 collateral sits exactly AT (not over) the 10,000
    # large-position threshold (10% of 100k), so neither consumes the large slot — the ticker
    # risk cap is what binds. Use the REAL risk engine (not a monkeypatched stub).
    account_snap = AccountSnapshot(
        account="DU1",
        net_liquidation=100_000.0,
        total_cash=100_000.0,
        buying_power=90_000.0,
        maintenance_margin=0.0,
        excess_liquidity=90_000.0,
    )
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    c1 = _make_candidate(
        "c1", underlying="AAPL", collateral=10_000.0, current_iv=100.0, dte=28
    ).model_copy(update={"blended_score": 90.0})
    c2 = _make_candidate(
        "c2", underlying="AAPL", collateral=10_000.0, current_iv=100.0, dte=28
    ).model_copy(update={"blended_score": 80.0})
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, c1)
        _insert_candidate_row(session, c2)
        _, oid1 = _insert_queued_order(session, "c1")
        _, oid2 = _insert_queued_order(session, "c2")

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU1"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    # Highest-score order executes; the second is cancelled for the cumulative breach.
    assert executed == [oid1]
    with dbmod.session_scope() as s:
        assert s.get(OrderRow, oid2).state == OrderState.CANCELLED
        assert "Re-validation failed" in (s.get(OrderRow, oid2).detail or "")


async def test_process_queued_orders_uses_a_fresh_earnings_date_not_the_frozen_one(
    monkeypatch, tmp_path
):
    """STATUS.md's former "overnight stale data" gap: a Friday-approved trade executing
    Monday morning must not lean on the scan-time frozen `next_earnings` — a fresh
    `get_fundamental_stats` call must feed the earnings-blackout check. The frozen candidate
    snapshot carries no earnings date at all (as if unknown at scan time); the fresh fetch
    reveals one that falls inside the option's life, which the REAL risk engine must reject."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    from src.common.schemas import FundamentalStats

    fresh_earnings_date = _TODAY + timedelta(days=10)  # inside the 30-DTE option's life
    monkeypatch.setattr(
        "src.execution.approval.get_fundamental_stats",
        lambda symbol: FundamentalStats(symbol=symbol, next_earnings=fresh_earnings_date),
    )

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    # Real risk engine — no mocked validate_candidates — so the earnings-blackout check
    # actually runs against whatever `candidate.next_earnings` carries at re-validation time.
    candidate = _make_candidate(dte=30)  # frozen next_earnings defaults to None
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    assert executed == []
    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        assert row.state == OrderState.CANCELLED
        assert "earnings_blackout" in (row.detail or "")


async def test_process_queued_orders_rejects_covered_call_without_enough_shares(
    monkeypatch, tmp_path
):
    """STATUS.md's former "share ownership at execution" gap: shares sold (manually, or by an
    assignment the reconciler hasn't caught yet) between scan and execution must not let a
    covered call through as a naked short. 100 shares covers 1 contract; the queued order
    wants 2."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr(
        "src.execution.approval.get_positions",
        lambda ib: [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=100.0, avg_cost=175.0)
        ],
    )

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id=c.candidate_id, verdict=Verdict.PASS, reasons=[])
            for c in candidates
        ],
    )

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate(strategy=Strategy.COVERED_CALL, contracts=2)
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    assert executed == []
    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        assert row.state == OrderState.CANCELLED
        assert "insufficient_shares" in (row.detail or "")


async def test_process_queued_orders_allows_covered_call_with_enough_shares(monkeypatch, tmp_path):
    """Sanity check alongside the rejection test above: a well-covered call is not a false
    positive of the new share-coverage re-check."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr(
        "src.execution.approval.get_positions",
        lambda ib: [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=200.0, avg_cost=175.0)
        ],
    )

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id=c.candidate_id, verdict=Verdict.PASS, reasons=[])
            for c in candidates
        ],
    )

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate(strategy=Strategy.COVERED_CALL, contracts=2)
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    assert executed == [order_id]


async def test_process_queued_orders_two_covered_calls_same_underlying_second_rejected(
    monkeypatch, tmp_path
):
    """The share-coverage re-check must be cumulative WITHIN the batch, not just against the
    static position snapshot: two QUEUED covered calls on the same underlying (approved from
    different scan cycles — CC is never deduped at the risk gate) must not both execute when
    the book only covers one of them."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    # 100 shares -> 1 contract of capacity, shared across both queued orders.
    monkeypatch.setattr(
        "src.execution.approval.get_positions",
        lambda ib: [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=100.0, avg_cost=175.0)
        ],
    )

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id=c.candidate_id, verdict=Verdict.PASS, reasons=[])
            for c in candidates
        ],
    )

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    c1 = _make_candidate(
        "c1", underlying="AAPL", strategy=Strategy.COVERED_CALL, contracts=1
    ).model_copy(update={"blended_score": 90.0})
    c2 = _make_candidate(
        "c2", underlying="AAPL", strategy=Strategy.COVERED_CALL, contracts=1
    ).model_copy(update={"blended_score": 80.0})
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, c1)
        _insert_candidate_row(session, c2)
        _, oid1 = _insert_queued_order(session, "c1")
        _, oid2 = _insert_queued_order(session, "c2")

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU1"]
    mock_bot = AsyncMock()

    await process_queued_orders(mock_ib, mock_bot, "99999")

    assert executed == [oid1]
    with dbmod.session_scope() as s:
        row = s.get(OrderRow, oid2)
        assert row.state == OrderState.CANCELLED
        assert "insufficient_shares" in (row.detail or "")


async def test_process_queued_orders_skips_when_halted(monkeypatch, tmp_path):
    """Kill switch engaged → no order is executed and the QUEUED order is left intact."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.storage.system_settings import set_halted

    set_halted(True, "manual halt")

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    await process_queued_orders(MagicMock(), AsyncMock(), "99999")

    assert executed == []
    with dbmod.session_scope() as s:
        assert s.get(OrderRow, order_id).state == OrderState.QUEUED  # untouched, resumes on /resume


async def test_process_queued_orders_auto_trips_halt_on_mark_based_loss(monkeypatch, tmp_path):
    """D3: a mark-to-market loss vs. yesterday's snapshot auto-engages the kill switch and
    skips execution — the wiring now uses ``mark_based_loss``, not FillRow cashflow (a day
    that sells premium into a real drawdown used to read as a profit and never trip)."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.common.schemas import PositionSnapshot
    from src.storage.positions import save_position_snapshot
    from src.storage.system_settings import get_halt_reason, is_halted

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    # Net liq 100k, real config default 3% mark-to-market loss floor = $3,000. A $6,000
    # unrealized-P&L drop vs. yesterday's snapshot breaches it even though no fill occurred.
    account_snap = AccountSnapshot(
        account="DU1",
        net_liquidation=100_000.0,
        total_cash=100_000.0,
        buying_power=90_000.0,
        maintenance_margin=0.0,
        excess_liquidity=90_000.0,
    )
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    today_positions = [
        PositionSnapshot(
            symbol="AAPL",
            sec_type="STK",
            position=100,
            avg_cost=200.0,
            underlying="AAPL",
            unrealized_pnl=-6_000.0,
        )
    ]
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: today_positions)

    save_position_snapshot(
        date.today() - timedelta(days=1),
        [
            PositionSnapshot(
                symbol="AAPL",
                sec_type="STK",
                position=100,
                avg_cost=200.0,
                underlying="AAPL",
                unrealized_pnl=0.0,
            )
        ],
    )

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU1"]
    await process_queued_orders(mock_ib, AsyncMock(), "99999")

    assert executed == []
    assert is_halted()
    assert "mark-to-market loss" in get_halt_reason()


async def test_process_queued_orders_auto_trips_halt_on_drawdown(monkeypatch, tmp_path):
    """D3: a slow bleed below the trailing high-water mark also auto-engages the kill switch,
    via ``drawdown_breached`` — this is the "no single day trips it" case."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.storage.system_settings import (
        get_halt_reason,
        get_halt_source,
        is_halted,
    )
    from tests.conftest import seed_net_liq_high

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.secrets.telegram_thread_scan = "2"
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)

    # Seed a window high of 200k; today's net liq of 170k is a 15% drawdown vs. the real
    # config's 10% cap — no single day's mark-to-market delta needs to trip for this to fire.
    seed_net_liq_high(200_000.0)
    account_snap = AccountSnapshot(
        account="DU1",
        net_liquidation=170_000.0,
        total_cash=170_000.0,
        buying_power=150_000.0,
        maintenance_margin=0.0,
        excess_liquidity=150_000.0,
    )
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async", AsyncMock(return_value=account_snap)
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: [])

    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate()
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _insert_queued_order(session, candidate.candidate_id)

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU1"]
    bot = AsyncMock()
    await process_queued_orders(mock_ib, bot, "99999")

    assert executed == []
    assert is_halted()
    assert "3-session high" in get_halt_reason()
    assert get_halt_source() == "breaker"
    # 2026-10-12: the alert went only to the main chat and was missed; the scan thread, where
    # the skipped cycles show, gets it too.
    # A 15% drawdown also starts the P5 (b) escalation (Run 2 foundations Task 19), whose one notice
    # goes to the main chat; the halt alert itself still goes to both.
    sent = bot.send_message.call_args_list
    escalation = [c for c in sent if str(c.kwargs.get("text", "")).startswith("Escalation ON")]
    assert [c.kwargs.get("message_thread_id") for c in escalation] == [None]
    threads = [c.kwargs.get("message_thread_id") for c in sent if c not in escalation]
    assert threads == [None, 2]


async def test_execute_candidate_no_greeks_entry_iv_none(monkeypatch, tmp_path):
    """When model greeks never stream in, the order still fills (degradation) and entry_iv
    is recorded as None rather than blocking."""
    _db_setup(tmp_path, monkeypatch)

    from sqlalchemy import select

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.quote_timeout_seconds = 0.2  # short greeks wait → fast degradation
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    # R3 (week review): an opening put now needs a live IBKR delta at send time, in paper too
    # (test_a_csp_without_a_live_ibkr_delta_is_refused_in_paper). This test is about the
    # degradation the rule's key still allows, so it turns the rule off.
    from src.common.config import get_config
    from src.execution.executor import execute_candidate

    risk = get_config().risk
    live_block = {**risk["live_execution"], "require_ibkr_delta_at_send": False}
    monkeypatch.setattr(get_config(), "risk", {**risk, "live_execution": live_block})

    mock_ib = _make_mock_ib(filled=True)
    mock_ib.reqMktData.return_value.modelGreeks = None  # greeks never arrive
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        fill = s.execute(select(FillRow).where(FillRow.order_id == order_id)).scalars().one()
    assert fill.entry_iv is None
    assert fill.action == "SELL"


# --------------------------------------------------------------------------- #
# order_builder — bid=0 / ask>0 (P1-04)
# --------------------------------------------------------------------------- #


def test_build_limit_order_bid_zero_ask_positive():
    """bid=0.00 on a far-OTM option is valid; mid should be computed as ask/2."""
    from src.execution.order_builder import build_limit_order

    quote = _make_quote(bid=0.0, ask=0.10)
    order = build_limit_order(_make_candidate(), quote)
    # mid = (0.0 + 0.10) / 2 = 0.05, tick-rounded to 0.05
    assert order.lmtPrice == pytest.approx(0.05)
    assert order.action == "SELL"


def test_build_limit_order_none_bid_still_works():
    """bid=None with a valid ask should use 0 as the effective bid."""
    from src.execution.order_builder import build_limit_order

    quote = _make_quote(bid=None, ask=0.20)
    order = build_limit_order(_make_candidate(), quote)
    assert order.lmtPrice == pytest.approx(0.10)


# --------------------------------------------------------------------------- #
# approval — concurrent double-execution prevention (P0-11)
# --------------------------------------------------------------------------- #


async def test_process_button_concurrent_calls_produce_one_order(monkeypatch, tmp_path):
    """Two concurrent _process_button calls for the same PENDING approval must result in
    exactly one OrderRow — not two. This is the TOCTOU double-execution bug (P0-01).

    We simulate the race by calling _process_button twice in sequence (SQLite won't let two
    true concurrent writers in a unit test), but the UniqueConstraint on OrderRow.approval_id
    prevents the second insert from succeeding even when both reads see PENDING.
    """
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.storage.models import ApprovalRow

    # Insert a PENDING approval.
    with dbmod.session_scope() as session:
        approval = ApprovalRow(
            candidate_id="double-exec",
            status=ApprovalStatus.PENDING,
            chat_id="99999",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        session.add(approval)
        session.flush()
        approval_id = approval.id

    from src.notify.approval_service import _process_button

    # First call — should succeed and create an OrderRow.
    found1, text1, _ = _process_button(approval_id, "approve")
    assert found1 is True
    assert "queued" in text1.lower()

    # Second call — approval is now APPROVED, must be idempotent.
    found2, text2, _ = _process_button(approval_id, "approve")
    assert found2 is True
    assert "Already" in text2

    # Exactly one OrderRow must exist for this approval.
    with dbmod.session_scope() as s:
        from sqlalchemy import select

        orders = (
            s.execute(select(OrderRow).where(OrderRow.approval_id == approval_id)).scalars().all()
        )
    assert len(orders) == 1
    assert orders[0].state == OrderState.QUEUED


# --------------------------------------------------------------------------- #
# approval — frozen approved snapshot (N2a)
# --------------------------------------------------------------------------- #


def test_load_candidate_prefers_frozen_snapshot(monkeypatch, tmp_path):
    """N2a: execution runs the frozen approved snapshot, never a re-scan-mutated CandidateRow.

    A 15-min re-scan overwrites the CandidateRow payload (here: contracts 1 -> 5). The OrderRow
    carries the snapshot frozen at approval time, so _load_candidate must return the approved
    size (1), not the drifted re-scan size (5). Legacy orders with no snapshot fall back.
    """
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.execution.approval import _load_candidate
    from src.storage.models import CandidateRow, OrderRow

    def _crow(cid: str, payload_contracts: int) -> CandidateRow:
        drifted = _make_candidate(candidate_id=cid, contracts=payload_contracts)
        return CandidateRow(
            candidate_id=cid,
            run_id="rescan",
            strategy=drifted.strategy.value,
            underlying=drifted.underlying,
            right=drifted.right.value,
            strike=drifted.strike,
            expiry=drifted.expiry,
            blended_score=drifted.blended_score,
            payload=drifted.model_dump(mode="json"),
        )

    approved = _make_candidate(candidate_id="freeze-1", contracts=1)

    with dbmod.session_scope() as s:
        # freeze-1: CandidateRow drifted to 5, order snapshot frozen at 1.
        s.add(_crow("freeze-1", 5))
        order = OrderRow(
            candidate_id="freeze-1",
            approval_id=1,
            state=OrderState.QUEUED,
            snapshot=approved.model_dump(mode="json"),
        )
        s.add(order)
        # freeze-2: legacy order, no snapshot -> falls back to CandidateRow payload (5).
        s.add(_crow("freeze-2", 5))
        legacy = OrderRow(candidate_id="freeze-2", approval_id=2, state=OrderState.QUEUED)
        s.add(legacy)
        s.flush()

        loaded = _load_candidate(s, order)
        assert loaded is not None
        assert loaded.contracts == 1  # frozen approval, not the drifted re-scan size

        fallback = _load_candidate(s, legacy)
        assert fallback is not None
        assert fallback.contracts == 5  # legacy fallback to CandidateRow


def test_process_button_freezes_approval_snapshot_onto_order(monkeypatch, tmp_path):
    """N2a: a manual Approve copies the snapshot frozen on the approval onto the new OrderRow."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.notify.approval_service import _process_button
    from src.storage.models import ApprovalRow, OrderRow

    cand = _make_candidate(candidate_id="frozen-approve", contracts=3)
    with dbmod.session_scope() as s:
        approval = ApprovalRow(
            candidate_id="frozen-approve",
            status=ApprovalStatus.PENDING,
            chat_id="1",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            snapshot=cand.model_dump(mode="json"),
        )
        s.add(approval)
        s.flush()
        approval_id = approval.id

    found, text, _ = _process_button(approval_id, "approve")
    assert found is True
    assert "queued" in text.lower()

    with dbmod.session_scope() as s:
        from sqlalchemy import select

        order = s.execute(select(OrderRow).where(OrderRow.approval_id == approval_id)).scalar_one()
        assert order.snapshot is not None
        assert order.snapshot["contracts"] == 3


@pytest.mark.parametrize("is_live", [False, True])
def test_process_button_stamps_the_order_with_the_process_mode(monkeypatch, tmp_path, is_live):
    """Final review I1: autonomy evidence is counted per mode (``OrderRow.is_live``), so a
    manually approved entry order must record the mode it was queued in."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod
    from src.common.config import get_config
    from src.notify.approval_service import _process_button
    from src.storage.models import ApprovalRow, OrderRow

    cfg = get_config()
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: is_live))
    cand = _make_candidate(candidate_id="mode-approve")
    with dbmod.session_scope() as s:
        approval = ApprovalRow(
            candidate_id="mode-approve",
            status=ApprovalStatus.PENDING,
            chat_id="1",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            snapshot=cand.model_dump(mode="json"),
        )
        s.add(approval)
        s.flush()
        approval_id = approval.id

    found, _text, _ = _process_button(approval_id, "approve")
    assert found is True

    with dbmod.session_scope() as s:
        from sqlalchemy import select

        order = s.execute(select(OrderRow).where(OrderRow.approval_id == approval_id)).scalar_one()
        assert order.is_live is is_live


# --------------------------------------------------------------------------- #
# Audit 2026-12-15, Task 2 — an entry order is never recorded terminal without the broker
# --------------------------------------------------------------------------- #


def _entry_cfg(monkeypatch, *, fill_timeout_minutes: float = 1.0, chase: bool = False) -> None:
    import src.execution.executor as ex_mod
    from src.common.config import EntryChaseCfg

    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = fill_timeout_minutes
    cfg.execution.quote_timeout_seconds = 5.0
    cfg.execution.reprice_enabled = chase
    cfg.execution.reprice_interval_seconds = 0.0
    cfg.execution.max_reprices = 1 if chase else 0
    cfg.execution.reprice_step_pct = 0.34
    # R5: an entry reads `entry_chase`, not `reprice_*`. model_construct skips the validators so a
    # test can chase on the first poll (the shipped interval floor is 10 s).
    cfg.execution.entry_chase = EntryChaseCfg.model_construct(
        interval_seconds=0.0,
        max_reprices=1,
        step_pct=0.34,
        timeout_minutes=fill_timeout_minutes,
        max_concession_pct=3.0,
        regate_each_reprice=True,
    )
    cfg.risk = {"live_execution": {"min_live_premium_ratio": 0.80}}
    monkeypatch.setattr(ex_mod, "get_config", lambda: cfg)


def _queued_order() -> int:
    import src.storage.db as dbmod

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        return order.id


def _order_row(order_id: int) -> OrderRow:
    import src.storage.db as dbmod

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        s.expunge(row)
        return row


def _scripted_ib(trade, *, listed: bool) -> MagicMock:
    """The shared fake IB with a steerable trade; the broker lists it (or not) in its open orders."""
    ib = _make_mock_ib(filled=False)
    ib.placeOrder.side_effect = None
    ib.placeOrder.return_value = trade
    ib.reqOpenOrdersAsync = AsyncMock(return_value=[trade] if listed else [])
    return ib


async def test_rejected_modify_keeps_the_entry_row_submitted(monkeypatch, tmp_path):
    """HIMS 2026-10-23: IBKR refuses the re-price, ib_async marks the trade Cancelled, the order is
    still live. The row must stay working (so it keeps blocking a second order) and say why."""
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, chase=True)
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=True)
    sent: list[float] = []

    def place(contract, order):
        sent.append(order.lmtPrice)
        if len(sent) > 1:  # the re-price: IBKR refuses it, the library calls the trade cancelled
            trade.set("Cancelled")
        return trade

    ib.placeOrder.side_effect = place
    bot = _make_mock_bot()

    from src.execution.executor import execute_candidate

    await execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert row.state == OrderState.SUBMITTED
    assert row.detail.startswith("cancel not confirmed")
    assert row.ib_order_id == 42
    bot.send_message.assert_called_once()
    assert "not confirmed" in bot.send_message.call_args.kwargs["text"]


async def test_confirmed_cancel_records_cancelled(monkeypatch, tmp_path):
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, fill_timeout_minutes=0.0)  # the fill deadline is already past
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=False)
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")
    bot = _make_mock_bot()

    from src.execution.executor import execute_candidate

    await execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert row.state == OrderState.CANCELLED
    assert row.detail.startswith("Cancelled/timeout")
    ib.cancelOrder.assert_called()


async def test_a_cancel_the_broker_cannot_confirm_keeps_the_row_submitted(monkeypatch, tmp_path):
    """The lookup itself fails (Gateway flap mid-settle): never ``cancelled``."""
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, fill_timeout_minutes=0.0)
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=False)
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")
    ib.reqOpenOrdersAsync = AsyncMock(side_effect=ConnectionError("gateway flap"))
    bot = _make_mock_bot()

    from src.execution.executor import execute_candidate

    await execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert row.state == OrderState.SUBMITTED
    assert row.detail.startswith("cancel not confirmed")


async def test_a_partial_fill_then_a_rejected_modify_ends_partial(monkeypatch, tmp_path):
    """Review focus 1: the broker fills part, then refuses the next price. The row ends ``partial``
    with the filled quantity, not ``submitted`` with zero, and still says the cancel is unconfirmed."""
    from sqlalchemy import select

    import src.storage.db as dbmod
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, chase=True)
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=True)
    sent: list[float] = []

    def place(contract, order):
        sent.append(order.lmtPrice)
        if len(sent) > 1:
            trade.set("Cancelled", filled=2.0, avg=1.52)
        return trade

    ib.placeOrder.side_effect = place
    bot = _make_mock_bot()

    from src.execution.executor import execute_candidate

    await execute_candidate(ib, bot, "99999", order_id, _make_candidate(contracts=3))

    row = _order_row(order_id)
    assert row.state == OrderState.PARTIAL
    assert row.filled_qty == 2.0
    assert row.detail.startswith("cancel not confirmed")
    with dbmod.session_scope() as s:
        fills = s.execute(select(FillRow).where(FillRow.order_id == order_id)).scalars().all()
    assert [f.filled_qty for f in fills] == [2.0]
    texts = [c.kwargs["text"] for c in bot.send_message.call_args_list]
    assert sum("not confirmed" in x for x in texts) == 1


async def test_a_fill_during_the_requote_is_not_modified(monkeypatch, tmp_path):
    """``placeOrder`` on a done trade asserts. The re-price awaits a fresh quote, and the order can
    fill meanwhile: it must not be modified, and the fill is recorded."""
    import src.execution.executor as ex_mod
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, chase=True)
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=False)

    async def requote(_ib, _contract, _candidate):
        trade.set("Filled", filled=1.0, avg=1.52)  # it fills while the quote is fetched
        return OptionQuote(
            underlying="AAPL",
            right=OptionRight.PUT,
            strike=185.0,
            expiry=_TODAY + timedelta(days=30),
            bid=1.46,
            ask=1.58,
            delta=-0.20,
            iv=0.40,
        )

    monkeypatch.setattr(ex_mod, "_refetch_quote", requote)
    bot = _make_mock_bot()

    await ex_mod.execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    assert ib.placeOrder.call_count == 1  # no modify of a filled order
    row = _order_row(order_id)
    assert row.state == OrderState.FILLED
    assert row.filled_qty == 1.0


async def test_an_exception_after_placement_keeps_the_row_submitted(monkeypatch, tmp_path):
    """A dropped socket after ``placeOrder`` leaves the order at IBKR: REJECTED would be false and
    would let the next scan send a duplicate (O1-F02, A3-F11)."""
    import src.execution.executor as ex_mod
    from tests.order_state_helpers import ScriptedTrade, fast_settle, fast_sleep

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch, chase=True)
    fast_sleep(monkeypatch)
    fast_settle(monkeypatch, "src.execution.executor")
    order_id = _queued_order()
    trade = ScriptedTrade("Submitted")
    ib = _scripted_ib(trade, listed=True)

    async def boom(_ib, _contract, _candidate):
        raise ConnectionError("socket dropped")

    monkeypatch.setattr(ex_mod, "_refetch_quote", boom)
    bot = _make_mock_bot()

    await ex_mod.execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert row.state == OrderState.SUBMITTED
    assert row.detail.startswith("exception after placement")
    assert row.ib_order_id == 42


async def test_an_exception_before_placement_is_still_rejected(monkeypatch, tmp_path):
    import src.execution.executor as ex_mod

    _db_setup(tmp_path, monkeypatch)
    _entry_cfg(monkeypatch)
    order_id = _queued_order()
    ib = _make_mock_ib(filled=True)
    ib.qualifyContractsAsync = AsyncMock(side_effect=RuntimeError("boom"))
    bot = _make_mock_bot()

    await ex_mod.execute_candidate(ib, bot, "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert row.state == OrderState.REJECTED
    assert row.detail == "Execution exception"


async def _run_cc_pass(monkeypatch, tmp_path, *, positions, extra_orders=()):
    """One `process_queued_orders` pass with a queued covered call for 1 contract on AAPL; the
    executor is a stub. Returns (executed ids, the CC's order id)."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr("src.execution.approval.get_config", lambda: mock_cfg)
    monkeypatch.setattr("src.execution.approval.is_rth", lambda: True)
    monkeypatch.setattr(
        "src.execution.approval.get_account_snapshot_async",
        AsyncMock(return_value=_make_account()),
    )
    monkeypatch.setattr("src.execution.approval.get_positions", lambda ib: positions)

    from src.common.schemas import RiskVerdict

    monkeypatch.setattr(
        "src.execution.approval.validate_candidates",
        lambda candidates, account, positions, sizing=None, envelope=None: [
            RiskVerdict(candidate_id=c.candidate_id, verdict=Verdict.PASS, reasons=[])
            for c in candidates
        ],
    )
    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr("src.execution.approval.execute_candidate", mock_execute)

    candidate = _make_candidate(strategy=Strategy.COVERED_CALL, contracts=1)
    with dbmod.session_scope() as session:
        _insert_candidate_row(session, candidate)
        _, order_id = _insert_queued_order(session, candidate.candidate_id)
        session.get(OrderRow, order_id).snapshot = candidate.model_dump(mode="json")
        for state, snapshot in extra_orders:
            session.add(OrderRow(candidate_id="manual:x", state=state, snapshot=snapshot))

    from src.execution.approval import process_queued_orders

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    await process_queued_orders(mock_ib, AsyncMock(), "99999")
    return executed, order_id


def _book_700_with_6_short_calls():
    return [
        PositionSnapshot(symbol="AAPL", sec_type="STK", position=700.0, avg_cost=175.0),
        PositionSnapshot(
            symbol="AAPL C",
            sec_type="OPT",
            position=-6.0,
            avg_cost=1.0,
            right=OptionRight.CALL,
            strike=200.0,
            underlying="AAPL",
        ),
    ]


async def test_a_covered_call_is_refused_while_a_share_sale_is_working(monkeypatch, tmp_path):
    """O1-F01: 700 shares, 6 short calls (one contract spare), a `manual:` sale of 100 shares is
    working at the broker. The call would be written over shares that are leaving."""
    sale = {"strategy": "stock_sell", "underlying": "AAPL", "side": "SELL", "qty": 100}
    executed, order_id = await _run_cc_pass(
        monkeypatch,
        tmp_path,
        positions=_book_700_with_6_short_calls(),
        extra_orders=[(OrderState.SUBMITTED, sale)],
    )
    assert executed == []
    import src.storage.db as dbmod

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
        assert row.state == OrderState.CANCELLED
        assert "insufficient_shares_at_execution" in (row.detail or "")


async def test_a_covered_call_passes_when_no_sale_is_working(monkeypatch, tmp_path):
    """The control for the test above: the same book, no sale in flight, is not a false positive,
    and neither is the order's own row (nor a BUY) counted against itself."""
    buy = {"strategy": "stock_buy", "underlying": "AAPL", "side": "BUY", "qty": 100}
    executed, order_id = await _run_cc_pass(
        monkeypatch,
        tmp_path,
        positions=_book_700_with_6_short_calls(),
        extra_orders=[(OrderState.SUBMITTED, buy)],
    )
    assert executed == [order_id]


async def test_a_covered_call_is_refused_while_another_one_is_working(monkeypatch, tmp_path):
    """The covered calls in flight (a SUBMITTED one the broker has not filled yet) take the spare
    contract; this pass's own queued calls are not counted twice."""
    other = {"strategy": "covered_call", "underlying": "AAPL", "contracts": 1}
    executed, _ = await _run_cc_pass(
        monkeypatch,
        tmp_path,
        positions=_book_700_with_6_short_calls(),
        extra_orders=[(OrderState.SUBMITTED, other)],
    )
    assert executed == []


async def test_no_nested_session_inside_the_write_session(monkeypatch, tmp_path):
    """A3-F04: `record_outcome` and `get_fundamental_stats` open their own sessions. Called from
    inside the pass's write session, the second session's write waits out SQLite's 30 s busy
    timeout on the first's lock, on the event loop. None of them may run while a scope is open."""
    from contextlib import contextmanager

    import src.execution.approval as approval
    import src.storage.db as dbmod
    from src.common.schemas import FundamentalStats, RiskVerdict

    _db_setup(tmp_path, monkeypatch)
    mock_cfg = MagicMock()
    mock_cfg.secrets.ibkr_account = ""
    mock_cfg.execution.transmit_only_in_rth = False
    monkeypatch.setattr(approval, "get_config", lambda: mock_cfg)
    monkeypatch.setattr(approval, "is_rth", lambda: True)
    monkeypatch.setattr(
        approval, "get_account_snapshot_async", AsyncMock(return_value=_make_account())
    )
    monkeypatch.setattr(
        approval,
        "get_positions",
        lambda ib: [PositionSnapshot(symbol="AAPL", sec_type="STK", position=200.0, avg_cost=1.0)],
    )

    depth = {"open": 0}
    real_scope = approval.session_scope

    @contextmanager
    def counted():
        depth["open"] += 1
        try:
            with real_scope() as s:
                yield s
        finally:
            depth["open"] -= 1

    monkeypatch.setattr(approval, "session_scope", counted)
    seen: list[tuple[str, int]] = []
    monkeypatch.setattr(
        approval,
        "record_outcome",
        lambda cid, outcome: seen.append((f"outcome:{outcome}", depth["open"])),
    )

    def earnings(symbol):
        seen.append((f"earnings:{symbol}", depth["open"]))
        return FundamentalStats(symbol=symbol)

    monkeypatch.setattr(approval, "get_fundamental_stats", earnings)

    def gate(candidates, account, positions, sizing=None, envelope=None):
        return [
            RiskVerdict(
                candidate_id=c.candidate_id,
                verdict=Verdict.REJECT if c.strategy == Strategy.CASH_SECURED_PUT else Verdict.PASS,
                reasons=["max_ticker_risk"] if c.strategy == Strategy.CASH_SECURED_PUT else [],
            )
            for c in candidates
        ]

    monkeypatch.setattr(approval, "validate_candidates", gate)
    executed: list[int] = []

    async def mock_execute(ib, bot, chat_id, order_id, candidate, sizing=None, envelope=None):
        executed.append(order_id)

    monkeypatch.setattr(approval, "execute_candidate", mock_execute)

    csp = _make_candidate("csp-1", strategy=Strategy.CASH_SECURED_PUT)
    cc = _make_candidate("cc-1", strategy=Strategy.COVERED_CALL)
    expired = _make_candidate("old-1", underlying="MSFT")
    with dbmod.session_scope() as session:
        for c in (csp, cc, expired):
            _insert_candidate_row(session, c)
        _insert_queued_order(session, "csp-1")
        _, cc_order = _insert_queued_order(session, "cc-1")
        _insert_queued_order(session, "old-1", expires_at=datetime.now(UTC) - timedelta(minutes=5))

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    await approval.process_queued_orders(mock_ib, AsyncMock(), "99999")

    names = [n for n, _ in seen]
    assert "outcome:risk_rejected" in names and "outcome:expired" in names
    assert any(n.startswith("earnings:") for n in names)
    assert executed == [cc_order]
    assert [(n, d) for n, d in seen if d != 0] == []


async def test_send_refuses_a_widened_spread_and_says_so(
    monkeypatch, tmp_path, aapl_on_the_tight_list
):
    """R1c end to end: a fresh market wider than the send-time cap sends nothing, and the
    order's detail names the live spread in plain words."""
    _db_setup(tmp_path, monkeypatch)

    import src.storage.db as dbmod

    mock_cfg = MagicMock()
    mock_cfg.execution.fill_timeout_minutes = 1
    mock_cfg.execution.quote_timeout_seconds = 1.0
    mock_cfg.is_live = False
    monkeypatch.setattr("src.execution.executor.get_config", lambda: mock_cfg)

    with dbmod.session_scope() as session:
        order = OrderRow(candidate_id="cand-001", state=OrderState.QUEUED)
        session.add(order)
        session.flush()
        order_id = order.id

    from src.execution.executor import execute_candidate

    mock_ib = _make_mock_ib()
    ticker = mock_ib.reqMktData.return_value
    ticker.bid, ticker.ask = 1.40, 1.60  # 13.3% against the 10% cap; mid 1.50 clears the floor
    mock_bot = _make_mock_bot()

    await execute_candidate(mock_ib, mock_bot, "99999", order_id, _make_candidate())

    with dbmod.session_scope() as s:
        row = s.get(OrderRow, order_id)
    assert row.state == OrderState.REJECTED
    assert "spread widened" in row.detail
    assert "live spread 13.3%" in row.detail
    mock_ib.placeOrder.assert_not_called()


# --------------------------------------------------------------------------- #
# Week review 2026-12-22, Task 7 (R5) — the entry chase: longer, finer, capped, re-gated
# --------------------------------------------------------------------------- #


class _FakeClock:
    """The chase's clock and nap: ``sleep`` advances the clock, so a 7-minute chase takes no time."""

    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        return self.t

    async def sleep(self, seconds: float = 0, *_a, **_k) -> None:
        import asyncio

        self.t += float(seconds)
        await asyncio.get_running_loop().run_in_executor(None, lambda: None)


def _ticker(bid: float, ask: float, *, delta: float = -0.20, iv: float = 0.40) -> MagicMock:
    t = MagicMock()
    t.bid = bid
    t.ask = ask
    t.modelGreeks = MagicMock()
    t.modelGreeks.delta = delta
    t.modelGreeks.impliedVol = iv
    return t


def _chase_setup(monkeypatch, *, quotes, chase_cfg=None, premium_ratio: float = 0.80):
    """A cancelled-at-the-end entry with a scripted market: ``quotes[0]`` is the placement quote,
    ``quotes[k]`` the fresh one at chase tick k (the last repeats). Returns (ib, trade, clock, sent)
    where ``sent`` records (clock time, limit) at each ``placeOrder``."""
    import src.execution.executor as ex_mod
    from src.common.config import EntryChaseCfg
    from tests.order_state_helpers import ScriptedTrade, fast_settle

    clock = _FakeClock()
    monkeypatch.setattr(ex_mod, "_now", clock.now)
    monkeypatch.setattr(ex_mod.asyncio, "sleep", clock.sleep)
    fast_settle(monkeypatch, "src.execution.executor")
    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = 5
    cfg.execution.quote_timeout_seconds = 5.0
    cfg.execution.reprice_enabled = True
    cfg.execution.reprice_interval_seconds = 45.0
    cfg.execution.max_reprices = 2
    cfg.execution.reprice_step_pct = 0.34
    cfg.execution.entry_chase = chase_cfg or EntryChaseCfg()
    cfg.risk = {"live_execution": {"min_live_premium_ratio": premium_ratio}}
    monkeypatch.setattr(ex_mod, "get_config", lambda: cfg)

    trade = ScriptedTrade("Submitted")
    ib = _make_mock_ib(filled=False)
    tickers = [q if isinstance(q, MagicMock) else _ticker(*q) for q in quotes]
    calls = {"n": 0}

    def _req(*_a, **_k):
        i = min(calls["n"], len(tickers) - 1)
        calls["n"] += 1
        return tickers[i]

    ib.reqMktData.side_effect = _req
    sent: list[tuple[float, float]] = []

    def place(contract, order):
        sent.append((clock.t, float(order.lmtPrice)))
        return trade

    ib.placeOrder.side_effect = place
    ib.reqOpenOrdersAsync = AsyncMock(return_value=[])
    ib.cancelOrder.side_effect = lambda order: trade.set("Cancelled")
    return ib, trade, clock, sent


async def test_the_entry_chase_takes_four_steps_at_forty_seconds(monkeypatch, tmp_path):
    """Shipped block: 40 s apart, four steps, then it waits out 7 minutes and cancels. The market
    falls as it goes, so each step has room (a fixed quote runs into the floor in three)."""
    import src.execution.executor as ex_mod
    from src.common.config import EntryChaseCfg

    _db_setup(tmp_path, monkeypatch)
    ib, trade, clock, sent = _chase_setup(
        monkeypatch,
        quotes=[(1.92, 2.08), (1.90, 2.06), (1.86, 2.02), (1.82, 1.98), (1.78, 1.94)],
        chase_cfg=EntryChaseCfg(max_concession_pct=10.0),
    )
    order_id = _queued_order()

    await ex_mod.execute_candidate(ib, _make_mock_bot(), "99999", order_id, _make_candidate())

    assert len(sent) == 5, sent  # the placement and four steps
    times = [t for t, _ in sent]
    assert times[0] == pytest.approx(0, abs=2)
    for k in range(1, 5):
        assert times[k] == pytest.approx(40.0 * k, abs=3.0), times
    limits = [p for _, p in sent]
    assert limits[0] == 2.00
    assert all(b < a for a, b in zip(limits, limits[1:], strict=False)), limits
    row = _order_row(order_id)
    assert row.state == OrderState.CANCELLED  # waited out and cancelled
    assert clock.t >= 7 * 60  # the seven minutes, not the old five
    assert all(f"step {k}:" in row.detail for k in (1, 2, 3, 4))


async def test_the_concession_cap_binds(monkeypatch, tmp_path):
    """Initial mid 2.00 and a 3% cap: no step goes under 1.94, however far the bid falls."""
    import src.execution.executor as ex_mod
    from src.common.config import EntryChaseCfg

    _db_setup(tmp_path, monkeypatch)
    # Placement 1.92 x 2.08 (mid 2.00). The market then falls a long way (bid 1.50) but the
    # re-gate is off here, so only the floors decide.
    ib, trade, clock, sent = _chase_setup(
        monkeypatch,
        quotes=[(1.92, 2.08), (1.50, 1.60)],
        chase_cfg=EntryChaseCfg(max_concession_pct=3.0, regate_each_reprice=False),
        premium_ratio=0.50,
    )
    order_id = _queued_order()

    await ex_mod.execute_candidate(ib, _make_mock_bot(), "99999", order_id, _make_candidate())

    assert len(sent) >= 2
    assert min(p for _, p in sent) == pytest.approx(1.94)
    assert all(p >= 1.94 for _, p in sent)


async def test_the_premium_floor_still_binds(monkeypatch, tmp_path):
    """0.8 x the approved premium above the cap floor is the floor that holds."""
    import src.execution.executor as ex_mod
    from src.common.config import EntryChaseCfg

    _db_setup(tmp_path, monkeypatch)
    # Approved premium 2.20 x 0.90 = 1.98 sits above the 3% cap floor (1.94).
    ib, trade, clock, sent = _chase_setup(
        monkeypatch,
        quotes=[(1.92, 2.08), (1.50, 1.60)],
        chase_cfg=EntryChaseCfg(max_concession_pct=3.0, regate_each_reprice=False),
        premium_ratio=0.90,
    )
    order_id = _queued_order()

    await ex_mod.execute_candidate(
        ib, _make_mock_bot(), "99999", order_id, _make_candidate(premium=2.20)
    )

    assert len(sent) >= 2
    assert min(p for _, p in sent) == pytest.approx(1.98)


async def test_a_failed_regate_cancels_the_order(monkeypatch, tmp_path):
    """The fresh delta is out of band at step 2: the order is cancelled and there is no step 3."""
    import src.execution.executor as ex_mod

    _db_setup(tmp_path, monkeypatch)
    ib, trade, clock, sent = _chase_setup(
        monkeypatch,
        quotes=[
            (1.92, 2.08),
            (1.90, 2.06),  # step 1: fine
            _ticker(1.88, 2.04, delta=-0.55),  # step 2: delta far outside the band
            (1.86, 2.02),
        ],
    )
    order_id = _queued_order()

    await ex_mod.execute_candidate(ib, _make_mock_bot(), "99999", order_id, _make_candidate())

    assert len(sent) == 2, sent  # the placement and step 1 only
    ib.cancelOrder.assert_called()
    row = _order_row(order_id)
    assert row.state == OrderState.CANCELLED
    assert "chase ended: re-gate refused: live_delta_out_of_range" in row.detail
    assert "step 1:" in row.detail and "step 2:" not in row.detail
    assert clock.t < 7 * 60  # it did not wait out the clock after the chase ended


async def test_each_step_is_logged_with_the_fresh_quote(monkeypatch, tmp_path):
    import src.execution.executor as ex_mod

    _db_setup(tmp_path, monkeypatch)
    ib, trade, clock, sent = _chase_setup(
        monkeypatch, quotes=[(1.92, 2.08), (1.90, 2.06), (1.86, 2.02)]
    )
    order_id = _queued_order()

    await ex_mod.execute_candidate(ib, _make_mock_bot(), "99999", order_id, _make_candidate())

    row = _order_row(order_id)
    assert "step 1: bid=1.90 ask=2.06 spread=" in row.detail
    assert "limit=" in row.detail
    assert "step 2: bid=1.86 ask=2.02" in row.detail
    # The log never grows without bound.
    assert len(row.detail) < 2000


async def test_closes_and_rolls_keep_the_old_chase(monkeypatch, tmp_path):
    """R-4: ``entry_chase`` is for entries. A close still chases on ``execution.reprice_*`` whatever
    the entry block says, and no other executor even names the entry block."""
    from pathlib import Path

    from src.common.config import EntryChaseCfg
    from src.execution.position_manager import CloseReason, close_short_position
    from tests.test_position_manager import _make_close_ib, _make_pos

    # Only the entry executor reads the block (the roll, hedge and stock executors included).
    root = Path(__file__).resolve().parents[1] / "src"
    users = sorted(
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if "entry_chase" in p.read_text() and p.name != "config.py"
    )
    assert users == ["execution/executor.py"], users

    _db_setup(tmp_path, monkeypatch)
    import src.execution.position_manager as pm

    cfg = MagicMock()
    cfg.is_live = False
    cfg.execution.fill_timeout_minutes = 1
    cfg.execution.reprice_enabled = True
    cfg.execution.reprice_interval_seconds = 0.0  # the old key: reprice on the first poll
    cfg.execution.max_reprices = 1
    cfg.execution.reprice_step_pct = 0.5
    # An entry block that would forbid any chase if a close read it.
    cfg.execution.entry_chase = EntryChaseCfg(
        interval_seconds=900, max_reprices=0, timeout_minutes=0.5
    )
    monkeypatch.setattr(pm, "get_config", lambda: cfg)
    monkeypatch.setattr(pm.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(pm, "_refetch_bid_ask", AsyncMock(return_value=(0.38, 0.42)))
    ib = _make_close_ib(filled=True, fill_qty=2.0, avg_price=0.41)
    calls = {"n": 0}

    def _isdone() -> bool:
        calls["n"] += 1
        return calls["n"] >= 4

    ib.placeOrder.return_value.isDone.side_effect = _isdone

    result = await close_short_position(
        ib, _make_pos(), bid=0.38, ask=0.42, reason=CloseReason.PROFIT_TAKE
    )

    assert result.status == "filled"
    assert ib.placeOrder.call_count == 2  # the opening limit and one reprice on reprice_*


async def test_a_bad_entry_chase_block_falls_back_to_the_old_chase(monkeypatch, tmp_path):
    """A value that does not validate switches only the new chase off: an entry then uses
    ``execution.reprice_*`` and ``fill_timeout_minutes`` exactly as before."""
    from src.common.config import ExecutionCfg

    assert ExecutionCfg(entry_chase={"interval_seconds": 1}).entry_chase is None  # below the floor
    assert ExecutionCfg(entry_chase={"max_reprices": 99}).entry_chase is None
    assert ExecutionCfg(entry_chase="nope").entry_chase is None
    assert ExecutionCfg().entry_chase is not None  # absent: the shipped values
    assert ExecutionCfg().entry_chase.interval_seconds == 40

    import src.execution.executor as ex_mod

    _db_setup(tmp_path, monkeypatch)
    ib, trade, clock, sent = _chase_setup(monkeypatch, quotes=[(1.92, 2.08), (1.90, 2.06)])
    cfg = ex_mod.get_config()
    cfg.execution.entry_chase = None  # what a bad block reads as
    order_id = _queued_order()

    await ex_mod.execute_candidate(ib, _make_mock_bot(), "99999", order_id, _make_candidate())

    # The old settings: 45 s apart, two steps, a five-minute timeout.
    assert len(sent) == 3, sent
    assert clock.t >= 5 * 60 and clock.t < 6 * 60
