"""Unit tests for strategy modules. No TWS, no live data — all canned fixtures."""

from __future__ import annotations

import logging
from datetime import date, timedelta

import pytest

from src.common.config import get_config
from src.common.schemas import (
    AccountSnapshot,
    FundamentalStats,
    IVStats,
    OptionQuote,
    OptionRight,
    PositionSnapshot,
    Regime,
    TechnicalStats,
)
from src.strategies._scoring import fundamental_score, make_candidate_id, technical_score
from src.strategies.cash_secured_put import generate_csp_candidates, screen_csp_candidates
from src.strategies.covered_call import (
    generate_cc_candidates,
    screen_cc_candidates,
    uncovered_call_capacity,
)

# Expiries within the [7, 28] DTE window; computed relative to today so tests
# stay green regardless of when they run.
#
# Spread/premium budget to clear ALL three gates for avg_cost=175 stock:
#   spread_pct < 10%  → (ask-bid)/mid < 0.10
#   roc_pct >= 1.0%   → premium >= 1.75
#   ann_yield >= 12%  → premium >= 175 * (12/100) * (24/365) ≈ 1.38
#
# Default bid=2.10 / ask=2.30 gives mid=2.20, spread_pct≈9.1%, roc≈1.26%, ann≈19.1%.

_TODAY = date.today()
_EXPIRY = _TODAY + timedelta(days=24)  # 24 DTE — inside [7, 28] and > the hardcoded
# pos_dte<=21 roll trigger in rolling.py, so it also serves as a "no roll" position expiry.
_EXPIRY_FAR = _TODAY + timedelta(days=27)  # 27 DTE — roll new-leg expiry: > _EXPIRY (so it
# clears the "further out" check) with a day of margin below the dte_max=28 window edge.
_EXPIRY_NEAR = _TODAY + timedelta(days=10)  # 10 DTE — triggers dte<=21 roll condition


# --------------------------------------------------------------------------- #
# Shared fixtures
# --------------------------------------------------------------------------- #


def _call_quote(
    strike: float = 200.0,
    delta: float = 0.28,
    bid: float = 2.10,
    ask: float = 2.30,
    volume: int = 500,
    oi: int = 2000,
    expiry: date = _EXPIRY,
) -> OptionQuote:
    return OptionQuote(
        underlying="AAPL",
        right=OptionRight.CALL,
        strike=strike,
        expiry=expiry,
        bid=bid,
        ask=ask,
        volume=volume,
        open_interest=oi,
        iv=0.28,
        delta=delta,
    )


def _put_quote(
    strike: float = 170.0,
    delta: float = -0.25,
    bid: float = 2.15,  # a 4.5% market (mid 2.20): inside the put's 8% cap (week review R1a)
    ask: float = 2.25,
    volume: int = 500,
    oi: int = 2000,
    expiry: date = _EXPIRY,
) -> OptionQuote:
    return OptionQuote(
        underlying="AAPL",
        right=OptionRight.PUT,
        strike=strike,
        expiry=expiry,
        bid=bid,
        ask=ask,
        volume=volume,
        open_interest=oi,
        iv=0.28,
        delta=delta,
    )


def _long_stock(
    symbol: str = "AAPL", shares: float = 200.0, avg_cost: float = 175.0
) -> PositionSnapshot:
    return PositionSnapshot(symbol=symbol, sec_type="STK", position=shares, avg_cost=avg_cost)


def _account(
    *,
    net_liq: float = 100_000.0,
    cash: float = 70_000.0,
    total_cash: float = 50_000.0,
    buying_power: float = 80_000.0,
) -> AccountSnapshot:
    # `cash` maps to `excess_liquidity` — the post-margin cushion `capital.resolve_caps`
    # actually reads as its deployable-cash basis, not `total_cash`.
    return AccountSnapshot(
        account="DU123456",
        net_liquidation=net_liq,
        total_cash=total_cash,
        buying_power=buying_power,
        maintenance_margin=10_000.0,
        excess_liquidity=cash,
    )


def _iv(symbol: str = "AAPL", rank: float = 65.0) -> IVStats:
    return IVStats(symbol=symbol, current_iv=28.0, iv_rank=rank)


def _tech(
    symbol: str = "AAPL", price: float = 185.0, regime: Regime | None = None
) -> TechnicalStats:
    return TechnicalStats(symbol=symbol, price=price, rsi_14=55.0, regime=regime)


def _fund(quality: bool | None = True, dividend_safe: bool | None = None) -> FundamentalStats:
    return FundamentalStats(symbol="AAPL", quality_flag=quality, dividend_safe=dividend_safe)


# --------------------------------------------------------------------------- #
# _scoring helpers
# --------------------------------------------------------------------------- #


class TestScoringHelpers:
    def test_candidate_id_deterministic(self):
        id1 = make_candidate_id("covered_call", "AAPL", "C", 200.0, _EXPIRY)
        id2 = make_candidate_id("covered_call", "AAPL", "C", 200.0, _EXPIRY)
        assert id1 == id2
        assert len(id1) == 16

    def test_candidate_id_varies_by_strike(self):
        id1 = make_candidate_id("covered_call", "AAPL", "C", 200.0, _EXPIRY)
        id2 = make_candidate_id("covered_call", "AAPL", "C", 205.0, _EXPIRY)
        assert id1 != id2

    def test_fundamental_score_quality_true(self):
        assert fundamental_score(_fund(quality=True)) == 70.0

    def test_fundamental_score_quality_false(self):
        assert fundamental_score(_fund(quality=False)) == 20.0

    def test_fundamental_score_quality_none(self):
        assert fundamental_score(_fund(quality=None)) == 50.0

    def test_fundamental_score_dividend_safe_bonus(self):
        assert fundamental_score(_fund(quality=True, dividend_safe=True)) == 85.0

    # Regime alignment for SHORT premium (N1): we SELL these options, so the favourable
    # regime works against the long side of the contract we wrote.
    #   CSP (PUT):  BULLISH +10 · SIDEWAYS 0 · BEARISH -5
    #   CC  (CALL): BEARISH +10 · SIDEWAYS +10 · BULLISH -5
    @pytest.mark.parametrize(
        ("right", "regime", "expected"),
        [
            ("P", Regime.BULLISH, 60.0),  # CSP: bullish tailwind — favourable
            ("P", Regime.SIDEWAYS, 50.0),  # CSP: neutral
            ("P", Regime.BEARISH, 45.0),  # CSP: bearish headwind — penalised
            ("C", Regime.BEARISH, 60.0),  # CC: bearish — favourable
            ("C", Regime.SIDEWAYS, 60.0),  # CC: range-bound — favourable
            ("C", Regime.BULLISH, 45.0),  # CC: bullish — upside given up, penalised
        ],
    )
    def test_technical_score_regime_matrix(self, right, regime, expected):
        q = _put_quote() if right == "P" else _call_quote()
        score = technical_score(q, _tech(regime=regime))
        assert score == pytest.approx(expected)

    def test_technical_score_no_regime_is_neutral(self):
        assert technical_score(_call_quote(), _tech(regime=None)) == pytest.approx(50.0)
        assert technical_score(_put_quote(), _tech(regime=None)) == pytest.approx(50.0)

    def test_technical_score_clamped(self):
        q = _call_quote()
        score = technical_score(q, _tech())
        assert 0.0 <= score <= 100.0


class TestStrictMid:
    """N10: the strategy generators price premium off strict_mid (no `last` fallback)."""

    def _q(self, **kw) -> OptionQuote:
        base = dict(underlying="AAPL", right=OptionRight.CALL, strike=200.0, expiry=_EXPIRY)
        base.update(kw)
        return OptionQuote(**base)

    def test_strict_mid_two_sided(self):
        assert self._q(bid=2.10, ask=2.30).strict_mid == pytest.approx(2.20)

    def test_strict_mid_none_when_only_last(self):
        q = self._q(bid=None, ask=None, last=2.20)
        assert q.mid == pytest.approx(2.20)  # lenient property falls back to last
        assert q.strict_mid is None  # strict one refuses

    def test_strict_mid_accepts_zero_bid(self):
        assert self._q(bid=0.0, ask=0.10).strict_mid == pytest.approx(0.05)

    def test_cc_generator_rejects_last_only_quote(self):
        # A quote with no live two-sided market (only a stale `last`) must yield no candidate.
        q = _call_quote()
        q = q.model_copy(update={"bid": None, "ask": None, "last": 2.20})
        result = generate_cc_candidates("AAPL", [q], _long_stock(), _iv(), _tech(), _fund())
        assert result == []


# --------------------------------------------------------------------------- #
# Covered call tests
# --------------------------------------------------------------------------- #


class TestCoveredCall:
    def test_empty_quotes_returns_empty(self):
        result = generate_cc_candidates("AAPL", [], _long_stock(), _iv(), _tech(), _fund())
        assert result == []

    def test_short_position_returns_empty(self):
        short_pos = PositionSnapshot(symbol="AAPL", sec_type="STK", position=-100.0, avg_cost=175.0)
        result = generate_cc_candidates("AAPL", [_call_quote()], short_pos, _iv(), _tech(), _fund())
        assert result == []

    def test_zero_position_returns_empty(self):
        zero_pos = PositionSnapshot(symbol="AAPL", sec_type="STK", position=0.0, avg_cost=175.0)
        result = generate_cc_candidates("AAPL", [_call_quote()], zero_pos, _iv(), _tech(), _fund())
        assert result == []

    def test_less_than_100_shares_returns_empty(self):
        small_pos = PositionSnapshot(symbol="AAPL", sec_type="STK", position=50.0, avg_cost=175.0)
        result = generate_cc_candidates("AAPL", [_call_quote()], small_pos, _iv(), _tech(), _fund())
        assert result == []

    def test_contracts_count_200_shares(self):
        result = generate_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(shares=200.0), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].contracts == 2

    def test_contracts_count_350_shares(self):
        result = generate_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(shares=350.0), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].contracts == 3

    def test_existing_short_calls_reduce_contracts(self):
        # 300 shares = 3 coverable contracts; 2 calls already written → only 1 uncovered.
        result = generate_cc_candidates(
            "AAPL",
            [_call_quote()],
            _long_stock(shares=300.0),
            _iv(),
            _tech(),
            _fund(),
            existing_short_calls=2,
        )
        assert len(result) == 1
        assert result[0].contracts == 1

    def test_fully_covered_returns_empty(self):
        # 200 shares = 2 contracts, both already written → nothing left to sell.
        result = generate_cc_candidates(
            "AAPL",
            [_call_quote()],
            _long_stock(shares=200.0),
            _iv(),
            _tech(),
            _fund(),
            existing_short_calls=2,
        )
        assert result == []

    def test_uncovered_call_capacity_matches_the_screen(self):
        """`uncovered_call_capacity` is the same formula `screen_cc_candidates` sizes with,
        extracted for a caller (the execution-time share-coverage re-check) that only needs
        the number."""
        positions = [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=300.0, avg_cost=175.0),
            PositionSnapshot(
                symbol="AAPL  260918C00200000",
                sec_type="OPT",
                position=-2,
                avg_cost=1.0,
                right=OptionRight.CALL,
                strike=200.0,
                underlying="AAPL",
            ),
        ]
        assert uncovered_call_capacity(positions, "AAPL") == 1  # 3 coverable - 2 already written

    def test_uncovered_call_capacity_subtracts_pending_sells_and_working_calls(self):
        """O1-F01: 700 shares and 6 short calls leave 1 contract of room; a share sale in flight
        or a covered call not yet filled each take it."""
        positions = [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=700.0, avg_cost=100.0),
            PositionSnapshot(
                symbol="AAPL C",
                sec_type="OPT",
                position=-6.0,
                avg_cost=1.0,
                right=OptionRight.CALL,
                strike=120.0,
                underlying="AAPL",
            ),
        ]
        assert uncovered_call_capacity(positions, "AAPL") == 1
        assert uncovered_call_capacity(positions, "AAPL", pending_sell_shares=100.0) == 0
        assert uncovered_call_capacity(positions, "AAPL", working_calls=1) == 0
        # a sale of part of a lot (50 shares) takes a whole contract's cover with it
        assert uncovered_call_capacity(positions, "AAPL", pending_sell_shares=50.0) == 0
        assert (
            uncovered_call_capacity(positions, "AAPL", pending_sell_shares=0.0, working_calls=0)
            == 1
        )

    def test_uncovered_call_capacity_ignores_other_underlyings(self):
        positions = [
            PositionSnapshot(symbol="AAPL", sec_type="STK", position=300.0, avg_cost=175.0),
            PositionSnapshot(symbol="MSFT", sec_type="STK", position=1000.0, avg_cost=300.0),
        ]
        assert uncovered_call_capacity(positions, "AAPL") == 3

    def test_uncovered_call_capacity_zero_without_shares(self):
        assert uncovered_call_capacity([], "AAPL") == 0

    def test_breakeven_formula(self):
        avg_cost = 175.0
        quote = _call_quote()  # mid=2.20
        result = generate_cc_candidates(
            "AAPL", [quote], _long_stock(avg_cost=avg_cost), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].breakeven == pytest.approx(avg_cost - quote.mid, abs=1e-4)

    def test_annualized_yield_formula(self):
        avg_cost = 175.0
        quote = _call_quote()  # mid=2.20
        result = generate_cc_candidates(
            "AAPL", [quote], _long_stock(avg_cost=avg_cost), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        c = result[0]
        mid = quote.mid
        expected_roc = (mid / avg_cost) * 100
        expected_ann = expected_roc * (365 / c.dte)
        assert c.roc_pct == pytest.approx(expected_roc, abs=1e-3)
        assert c.annualized_yield_pct == pytest.approx(expected_ann, abs=1e-3)

    def test_collateral_is_cost_basis_per_contract(self):
        avg_cost = 175.0
        result = generate_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(avg_cost=avg_cost), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        # _long_stock defaults to 200 shares → 2 contracts; collateral = avg_cost * contracts * 100
        expected_contracts = result[0].contracts
        assert result[0].collateral == pytest.approx(avg_cost * expected_contracts * 100)

    def test_filters_put_quotes(self):
        result = generate_cc_candidates(
            "AAPL", [_put_quote()], _long_stock(), _iv(), _tech(), _fund()
        )
        assert result == []

    def test_filters_out_of_delta_range(self):
        # delta=0.50 is above the 0.35 max
        quote = _call_quote(delta=0.50)
        result = generate_cc_candidates("AAPL", [quote], _long_stock(), _iv(), _tech(), _fund())
        assert result == []

    def test_filters_below_min_strike_vs_basis(self):
        # strike=170 < avg_cost=175 → rejected by min_strike_vs_basis=1.0
        quote = _call_quote(strike=170.0, delta=0.28)
        result = generate_cc_candidates(
            "AAPL", [quote], _long_stock(avg_cost=175.0), _iv(), _tech(), _fund()
        )
        assert result == []

    def test_income_gate_filters_low_yield(self):
        # bid=ask=0.01 → spread=0% passes liquidity, but roc_pct≈0.006% << 1.0% → filtered
        quote = _call_quote(bid=0.01, ask=0.01)
        result = generate_cc_candidates("AAPL", [quote], _long_stock(), _iv(), _tech(), _fund())
        assert result == []

    def test_sorted_by_roc_desc(self):
        # q1 mid=2.20 → roc≈1.26%; q2 mid=4.30 → roc≈2.46%
        q1 = _call_quote(strike=200.0, bid=2.10, ask=2.30, delta=0.28)
        q2 = _call_quote(strike=205.0, bid=4.10, ask=4.50, delta=0.25)
        result = generate_cc_candidates("AAPL", [q1, q2], _long_stock(), _iv(), _tech(), _fund())
        assert len(result) == 2
        assert result[0].roc_pct >= result[1].roc_pct

    def test_iv_rank_none_scores_neutral_and_tags_card(self):
        # Task 9 (R7): a missing IV rank already passes the IV gate as "data unavailable" —
        # scoring it 0 under IV's 30% weight silently sank the candidate instead. It must
        # score the configured neutral value (default 50, scoring_weights.yaml
        # missing_iv_rank_score) and the gap must be visible on the card via a rationale tag.
        result = generate_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(), _iv(rank=None), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].scores.iv_score == 50.0
        assert "iv_rank_unavailable" in result[0].rationale_tags

    def test_zero_iv_rank_is_real_data_and_scores_zero(self):
        # An iv_rank of 0.0 is real data (bottom of the 52-week range), not a missing value —
        # it must still score 0 and must NOT carry the "data unavailable" tag.
        result = generate_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(), _iv(rank=0.0), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].scores.iv_score == 0.0
        assert "iv_rank_unavailable" not in result[0].rationale_tags

    def test_illiquid_oi_low_is_a_granular_reason_not_the_legacy_code(self):
        # Task 7: a thin-OI reject must carry the precise sub-reason, not the collapsed
        # "illiquid" code, and the candidate's quote microstructure must be attached.
        quote = _call_quote(oi=5)
        result = screen_cc_candidates("AAPL", [quote], _long_stock(), _iv(), _tech(), _fund())
        assert result.passed == []
        assert len(result.rejected) == 1
        cand, reasons = result.rejected[0]
        assert "illiquid_oi_low" in reasons
        assert "illiquid" not in reasons
        assert cand.open_interest == 5


# --------------------------------------------------------------------------- #
# Cash-secured put tests
# --------------------------------------------------------------------------- #


class TestCashSecuredPut:
    def test_symbol_not_in_would_own_returns_empty(self):
        # LABU is in indexes but not in would_own
        result = generate_csp_candidates(
            "LABU", [_put_quote()], _account(), _iv(), _tech(), _fund()
        )
        assert result == []

    def test_symbol_in_would_own_proceeds(self):
        result = generate_csp_candidates(
            "AAPL", [_put_quote()], _account(), _iv(), _tech(), _fund()
        )
        assert len(result) == 1

    def test_collateral_is_strike_times_contracts(self):
        strike = 170.0
        result = generate_csp_candidates(
            "AAPL", [_put_quote(strike=strike)], _account(), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        # collateral = strike * contracts * 100; contracts sized by buying power
        expected_contracts = result[0].contracts
        assert result[0].collateral == pytest.approx(strike * expected_contracts * 100)

    def test_contracts_sized_by_excess_liquidity(self):
        # D1: sizing now calls engine.capital.max_contracts, which sizes to the *binding*
        # constraint rather than to the maximum affordable lot. With the in-code defaults
        # (no portfolio.* keys in config yet — Task 9 adds them), one contract already
        # costs strike*100 = 17,000, which exceeds max_ticker_collateral (10% of net_liq =
        # 10,000) and so consumes the single large-position slot; a second contract
        # (34,000) would breach large_ticker_collateral (25% of net_liq = 25,000). So the
        # binding constraint caps this candidate at 1 contract, not the 3 the old
        # cash/csp-budget-only formula would have proposed.
        result = generate_csp_candidates(
            "AAPL", [_put_quote()], _account(), _iv(), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].contracts == 1

    def test_filters_call_quotes(self):
        result = generate_csp_candidates(
            "AAPL", [_call_quote()], _account(), _iv(), _tech(), _fund()
        )
        assert result == []

    def test_filters_high_abs_delta(self):
        # abs(delta)=0.50 exceeds the 0.35 max
        quote = _put_quote(delta=-0.50)
        result = generate_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result == []

    def test_filters_low_abs_delta(self):
        # abs(delta)=0.05 is below the 0.20 min
        quote = _put_quote(delta=-0.05)
        result = generate_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result == []

    def test_breakeven_formula(self):
        strike = 170.0
        quote = _put_quote(strike=strike)  # mid=2.20
        result = generate_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert len(result) == 1
        assert result[0].breakeven == pytest.approx(strike - quote.mid, abs=1e-4)

    def test_income_gate_filters_low_yield(self):
        # bid=ask=0.01 → roc_pct≈0.006% << 1.0% → filtered
        quote = _put_quote(bid=0.01, ask=0.01)
        result = generate_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result == []

    def test_empty_quotes_returns_empty(self):
        result = generate_csp_candidates("AAPL", [], _account(), _iv(), _tech(), _fund())
        assert result == []

    def test_sorted_by_roc_desc(self):
        # q1 mid=2.20 → roc≈1.29%; q2 mid=4.30 → roc≈2.61%
        # (same mids, markets narrowed to ~4.5% to sit under the put's 8% spread cap, R1a; q2's delta
        # moved off the band edge, which the R2 margin now refuses)
        q1 = _put_quote(strike=170.0, bid=2.15, ask=2.25, delta=-0.25)
        q2 = _put_quote(strike=165.0, bid=4.20, ask=4.40, delta=-0.30)
        result = generate_csp_candidates("AAPL", [q1, q2], _account(), _iv(), _tech(), _fund())
        assert len(result) == 2
        assert result[0].roc_pct >= result[1].roc_pct

    def test_illiquid_oi_low_is_a_granular_reason_not_the_legacy_code(self):
        # Task 7: a thin-OI reject must carry the precise sub-reason, not the collapsed
        # "illiquid" code, and the candidate's quote microstructure must be attached.
        quote = _put_quote(oi=5)
        result = screen_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result.passed == []
        assert len(result.rejected) == 1
        cand, reasons = result.rejected[0]
        assert "illiquid_oi_low" in reasons
        assert "illiquid" not in reasons
        assert cand.open_interest == 5

    def test_csp_spread_cap_boundary(self, aapl_on_the_tight_list):
        # R1a: an opening put's spread is held to cash_secured_put.max_spread_pct (8.0), under
        # the global 10% every other strategy keeps. Exactly 8.00% passes; 8.01% is refused.
        ok = _put_quote(bid=1.92, ask=2.08)  # (0.16 / 2.00) = 8.00%
        assert ok.spread_pct == 8.0
        wide = _put_quote(bid=1.9199, ask=2.0801)  # 8.01%
        assert wide.spread_pct == 8.01
        result = screen_csp_candidates("AAPL", [ok, wide], _account(), _iv(), _tech(), _fund())
        assert [c.quote_bid for c in result.passed] == [1.92]
        (rejected,) = result.rejected
        assert rejected[0].quote_bid == 1.9199
        assert rejected[1].count("illiquid_spread_wide") == 1

    def test_csp_spread_cap_is_one_reason_when_the_global_cap_also_fails(
        self, aapl_on_the_tight_list
    ):
        # 12% fails the global 10% (liquidity_failures) and the CSP's 8%: one reason, not two.
        result = screen_csp_candidates(
            "AAPL", [_put_quote(bid=1.88, ask=2.12)], _account(), _iv(), _tech(), _fund()
        )
        assert result.passed == []
        assert result.rejected[0][1].count("illiquid_spread_wide") == 1

    def test_a_missing_csp_cap_leaves_only_the_global_one(self, monkeypatch):
        cfg = get_config()
        csp = {k: v for k, v in cfg.risk["cash_secured_put"].items() if k != "max_spread_pct"}
        monkeypatch.setattr(cfg, "risk", {**cfg.risk, "cash_secured_put": csp})
        result = screen_csp_candidates(
            "AAPL", [_put_quote(bid=1.9, ask=2.1)], _account(), _iv(), _tech(), _fund()
        )  # 9.76%: over 8 but under the global 10
        assert len(result.passed) == 1

    def test_the_csp_cap_leaves_covered_calls_alone(self):
        # A covered call at 9.09% keeps today's behaviour (the global 10% only).
        calls = screen_cc_candidates(
            "AAPL", [_call_quote()], _long_stock(), _iv(), _tech(), _fund()
        )
        assert _call_quote().spread_pct and _call_quote().spread_pct > 8.0
        assert len(calls.passed) == 1
        assert not any("illiquid_spread_wide" in r for _, r in calls.rejected)

    @staticmethod
    def _delta_reasons(delta: float, greeks_source: str) -> list[str] | None:
        """None when the put passes; else the reasons it was refused with."""
        quote = _put_quote(delta=delta).model_copy(update={"greeks_source": greeks_source})
        result = screen_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        if result.passed:
            return None
        return result.rejected[0][1]

    def test_delta_margin_boundaries_ibkr(self):
        # R2: band 0.20-0.35, margin 0.015 on IBKR greeks -> 0.215 <= |delta| <= 0.335
        assert self._delta_reasons(-0.215, "ibkr") is None
        assert self._delta_reasons(-0.335, "ibkr") is None
        assert self._delta_reasons(-0.2149, "ibkr") == ["delta_out_of_range"]
        assert self._delta_reasons(-0.3351, "ibkr") == ["delta_out_of_range"]

    def test_delta_margin_boundaries_black_scholes(self):
        # 0.025 on a model delta -> 0.225 <= |delta| <= 0.325
        assert self._delta_reasons(-0.225, "black_scholes") is None
        assert self._delta_reasons(-0.325, "black_scholes") is None
        assert self._delta_reasons(-0.2249, "black_scholes") == ["delta_out_of_range"]
        assert self._delta_reasons(-0.3251, "black_scholes") == ["delta_out_of_range"]

    def test_a_missing_margin_key_reads_zero(self, monkeypatch):
        cfg = get_config()
        csp = {
            k: v
            for k, v in cfg.risk["cash_secured_put"].items()
            if not k.startswith("delta_edge_margin")
        }
        monkeypatch.setattr(cfg, "risk", {**cfg.risk, "cash_secured_put": csp})
        assert self._delta_reasons(-0.20, "ibkr") is None
        assert self._delta_reasons(-0.35, "black_scholes") is None
        assert self._delta_reasons(-0.1999, "ibkr") == ["delta_out_of_range"]

    def test_delta_margin_function(self):
        from src.strategies._evaluation import delta_margin

        cfg = {"delta_edge_margin": 0.015, "delta_edge_margin_non_ibkr": 0.025}
        assert delta_margin("ibkr", cfg) == 0.015
        assert delta_margin("black_scholes", cfg) == 0.025
        assert delta_margin("anything-else", cfg) == 0.025
        assert delta_margin("ibkr", {}) == 0.0
        assert delta_margin("black_scholes", {"delta_edge_margin": 0.015}) == 0.0

    def test_iv_rank_none_scores_neutral_and_tags_card(self):
        # Task 9 (R7): same neutral-scoring rule as the CC generator — a missing IV rank
        # scores the configured neutral value (default 50) and tags the card, instead of
        # scoring 0 under IV's 30% weight and silently sinking the candidate.
        result = generate_csp_candidates(
            "AAPL", [_put_quote()], _account(), _iv(rank=None), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].scores.iv_score == 50.0
        assert "iv_rank_unavailable" in result[0].rationale_tags

    def test_zero_iv_rank_is_real_data_and_scores_zero(self):
        # An iv_rank of 0.0 is real data, not a missing value — it must still score 0 and
        # must NOT carry the "data unavailable" tag.
        result = generate_csp_candidates(
            "AAPL", [_put_quote()], _account(), _iv(rank=0.0), _tech(), _fund()
        )
        assert len(result) == 1
        assert result[0].scores.iv_score == 0.0
        assert "iv_rank_unavailable" not in result[0].rationale_tags

    def test_symbolwide_outage_logs_distinct_warning(self, caplog):
        """When IBKR delivers no live market for the ENTIRE chain, that's a data-feed
        outage, not real illiquidity (2026-09-11 root cause: TQQQ/UPRO/AMZN/RKLB scan
        cycles where every quote came back with no bid/ask were silently folded into the
        ordinary 'illiquid' tally, making a data-feed outage indistinguishable from a
        genuinely thin market)."""
        quote = _put_quote(bid=None, ask=None, volume=None, oi=None)
        with caplog.at_level(logging.WARNING, logger="src.strategies.cash_secured_put"):
            result = screen_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result.passed == []
        outage_msgs = [r.message for r in caplog.records if "data-feed outage" in r.message]
        assert outage_msgs, caplog.text

    def test_thin_but_real_market_does_not_log_outage_warning(self, caplog):
        """A genuine thin-liquidity reject (real bid/ask, just below the OI/volume floor)
        must not be mislabeled as a data-feed outage."""
        quote = _put_quote(bid=2.10, ask=2.30, volume=1, oi=1)
        with caplog.at_level(logging.WARNING, logger="src.strategies.cash_secured_put"):
            result = screen_csp_candidates("AAPL", [quote], _account(), _iv(), _tech(), _fund())
        assert result.passed == []
        outage_msgs = [r.message for r in caplog.records if "data-feed outage" in r.message]
        assert not outage_msgs, caplog.text


# --------------------------------------------------------------------------- #
# Rolling tests
# --------------------------------------------------------------------------- #


def _short_call_position(
    strike: float = 200.0,
    expiry: date | None = None,
    delta: float = 0.30,
    contracts: int = 2,
    avg_cost: float = 1.30,
) -> PositionSnapshot:
    return PositionSnapshot(
        symbol="AAPL",
        sec_type="OPT",
        position=float(-contracts),
        avg_cost=avg_cost,
        right=OptionRight.CALL,
        strike=strike,
        expiry=expiry if expiry is not None else _EXPIRY_NEAR,
        delta=delta,
        underlying="AAPL",
    )


def _short_put_position(
    strike: float = 170.0,
    expiry: date | None = None,
    delta: float = -0.25,
    contracts: int = 1,
    avg_cost: float = 1.90,
) -> PositionSnapshot:
    return PositionSnapshot(
        symbol="AAPL",
        sec_type="OPT",
        position=float(-contracts),
        avg_cost=avg_cost,
        right=OptionRight.PUT,
        strike=strike,
        expiry=expiry if expiry is not None else _EXPIRY_NEAR,
        delta=delta,
        underlying="AAPL",
    )


def test_candidates_carry_current_iv_for_risk_unit_sizing(monkeypatch):
    """The gate computes risk units from IV, so the generator must record it."""
    from src.common.schemas import IVStats

    iv_stats = IVStats(symbol="AAPL", current_iv=28.5, iv_rank=55.0, hv_30=22.0)
    result = screen_csp_candidates("AAPL", [_put_quote()], _account(), iv_stats, _tech(), _fund())
    all_cands = result.passed + [c for c, _ in result.rejected]
    assert all_cands, "fixture should produce at least one contract"
    assert all(c.current_iv == 28.5 for c in all_cands)


def test_csp_sizing_trims_to_headroom_rather_than_maxing_out():
    """D1: sizing must not propose a lot the gate will reject outright."""
    from src.common.schemas import IVStats
    from src.strategies.cash_secured_put import screen_csp_candidates

    account = _account(net_liq=300_000.0, cash=100_000.0)
    iv_stats = IVStats(symbol="AAPL", current_iv=28.0, iv_rank=55.0, hv_30=22.0)
    result = screen_csp_candidates(
        "AAPL", [_put_quote()], account, iv_stats, _tech(), _fund(), positions=[]
    )
    for cand in result.passed:
        # deployable cash = 100k - max(20k, 10k) = 80k
        assert cand.collateral <= 80_000.0


def test_csp_high_priced_name_is_sized_to_one_lot_not_rejected():
    """A $650 strike must be trimmed to 1 lot, not sized to the 2 lots the old
    cash/csp-budget-only formula would have proposed.

    Fixture review (2026-08-10): the brief's original fixture (net_liq=300k, cash=100k)
    already produced contracts=1 under the *pre-fix* formula too (cash_n=1, csp_budget_n=2,
    min(10,1,2)=1) — it never exercised the regression. This fixture is deliberately tighter:
    under the pre-fix formula, cash_n=floor(150_000/65_000)=2, csp_budget_n=
    floor(300_000*0.60/65_000)=2, so contracts=min(10,2,2)=2 — a $130,000 (43% of net_liq)
    single-name position. `engine.capital.max_contracts` trims this to 1 lot ($65,000, 21.7%
    of net_liq) because a second lot would exceed the deployable-cash ceiling. The premium is
    set high enough that the contract clears every other gate regardless of contract count
    (ROC/yield/delta/liquidity don't depend on size), so it lands in `.passed` at exactly 1 lot
    — a genuine fit, not the `insufficient_cash` display fallback for a 0-lot reject.
    """
    from src.common.schemas import IVStats
    from src.strategies.cash_secured_put import screen_csp_candidates

    account = _account(net_liq=300_000.0, cash=150_000.0)
    iv_stats = IVStats(symbol="META", current_iv=35.0, iv_rank=60.0, hv_30=28.0)
    quote = _put_quote(strike=650.0, bid=8.00, ask=8.20)  # mid=8.10; roc~1.25%, ann~18.9%
    # D2: spot must be plausible for a 650 strike now that the VRP gate is live — the
    # default `_tech()` spot (185.0) made this put ~465 deep ITM, so its own Black-Scholes
    # fair value (~$462) dwarfed the $8.10 mid and every fixture would fail
    # `premium_below_fair_value` regardless of the sizing logic under test. spot=700 makes
    # the 650 strike a plausible ~30-delta OTM put (fair value ~$3.46, floor ~$3.81 at the
    # required edge), which the $8.10 mid clears with margin.
    result = screen_csp_candidates(
        "META", [quote], account, iv_stats, _tech(price=700.0), _fund(), positions=[]
    )
    assert result.rejected == [], "should clear every gate at the trimmed size, not be flagged"
    assert len(result.passed) == 1
    assert result.passed[0].contracts == 1
