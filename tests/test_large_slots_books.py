"""Large-position slots count every book (Run 2 foundations Task 10, R-B4; Mastermind §6A P4 d).

The wheel's positions already hold the manual shares; the value book's stock enters through
``value_exposure().by_name``; the LES book's shares (``les_exposure().by_name``, at leverage through
``leverage_of``) did not, so a held TQQQ/SOXL position took no slot. The gate and the generator both
pass the sum to ``seed_budgets(extra_exposure=...)``, so the sizer and the gate cannot disagree.
An unreadable LES book adds nothing here (the envelope already fails closed on it).
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.common.books import LesExposure
from src.common.config import get_config
from src.common.market_hours import today_et
from src.common.schemas import (
    AccountSnapshot,
    FundamentalStats,
    IVStats,
    OptionQuote,
    OptionRight,
    TechnicalStats,
    Verdict,
)
from src.common.universe import invalidate_universe_cache
from src.engine.risk_engine import validate_candidates
from src.strategies.cash_secured_put import screen_csp_candidates
from tests.test_engine import _account
from tests.test_regime_sizing_integration import _book, _csp, set_portfolio

NLV = 500_000.0
EXPIRY = today_et() + timedelta(days=21)
# 10% of $500k is the ticker-collateral threshold ($50,000); two slots, 25% ($125,000) the ceiling.
LES_TQQQ = 70_000.0  # above the threshold: an LES holding that takes a slot


@pytest.fixture(autouse=True)
def _universe(monkeypatch):
    cfg = get_config()
    monkeypatch.setattr(
        cfg,
        "universe",
        {
            "would_own": ["BAC", "TQQQ"],
            "actively_wheeling": ["BAC", "TQQQ"],
            "sectors": {"BAC": "financials", "TQQQ": "tech"},
            "leveraged_etfs": ["TQQQ"],
        },
    )
    invalidate_universe_cache()
    yield
    invalidate_universe_cache()


def _les(monkeypatch, by_name: dict[str, float], *, readable: bool = True) -> None:
    book = LesExposure(by_name=by_name, shares={k: 1.0 for k in by_name}, readable=readable)
    monkeypatch.setattr("src.engine.risk_engine.les_exposure", lambda *a, **k: book)
    monkeypatch.setattr("src.strategies.cash_secured_put.les_exposure", lambda *a, **k: book)


def _gate(cands, positions):
    acct = _account(net_liq=NLV, cash=400_000.0)
    return {v.candidate_id: v for v in validate_candidates(cands, acct, positions)}


def _screen(positions, *, strike: float = 520.0):
    return screen_csp_candidates(
        "BAC",
        [
            OptionQuote(
                underlying="BAC",
                right=OptionRight.PUT,
                strike=strike,
                expiry=EXPIRY,
                bid=3.0,
                ask=3.1,
                delta=-0.25,
                open_interest=500,
                volume=100,
            )
        ],
        AccountSnapshot(
            account="DU1",
            net_liquidation=NLV,
            total_cash=400_000.0,
            buying_power=400_000.0,
            maintenance_margin=0.0,
            excess_liquidity=400_000.0,
        ),
        IVStats(symbol="BAC", iv_rank=50.0, current_iv=35.0, hv_30=20.0),
        TechnicalStats(symbol="BAC", price=560.0),
        FundamentalStats(symbol="BAC", quality_flag=True),
        positions=positions,
    )


def test_les_shares_take_a_large_slot(monkeypatch):
    # max_large_positions is 2: one name large in the wheel's book, one more in the LES book.
    set_portfolio(monkeypatch, max_large_positions=2)
    held = _book(60_000, "BIGA")  # $60,000 of CSP collateral: over the $50,000 threshold
    cand = _csp("a", "BAC", collateral=55_000.0, current_iv=20.0)  # a lot that needs a slot
    _les(monkeypatch, {})
    assert _gate([cand], held)["a"].verdict == Verdict.PASS  # one slot left
    _les(monkeypatch, {"TQQQ": LES_TQQQ})
    got = _gate([cand], held)["a"]
    assert got.verdict == Verdict.REJECT and "large_position_slot_full" in got.reasons


def test_a_small_les_holding_takes_no_slot(monkeypatch):
    set_portfolio(monkeypatch, max_large_positions=2)
    cand = _csp("a", "BAC", collateral=55_000.0, current_iv=20.0)
    _les(monkeypatch, {"TQQQ": 40_000.0})  # under the $50,000 threshold
    assert _gate([cand], _book(60_000, "BIGA"))["a"].verdict == Verdict.PASS


def test_an_unreadable_les_book_adds_nothing_here(monkeypatch):
    # the envelope fails closed on an unreadable LES book; the slot count does not guess
    set_portfolio(monkeypatch, max_large_positions=2)
    cand = _csp("a", "BAC", collateral=55_000.0, current_iv=20.0)
    _les(monkeypatch, {"TQQQ": LES_TQQQ}, readable=False)
    assert _gate([cand], _book(60_000, "BIGA"))["a"].verdict == Verdict.PASS


def test_the_generator_and_the_gate_agree(monkeypatch):
    set_portfolio(monkeypatch, max_large_positions=2)
    held = _book(60_000, "BIGA")
    _les(monkeypatch, {})
    free = _screen(held)  # a $52,000 lot needs a slot, and one is free
    assert free.passed and free.passed[0].contracts >= 1
    _les(monkeypatch, {"TQQQ": LES_TQQQ})
    full = _screen(held)  # the LES holding took the second slot: the generator sizes it to 0
    assert full.passed == [] and full.rejected
    # the gate refuses the same lot for the same reason
    lot = free.passed[0]
    got = _gate([lot], held)[lot.candidate_id]
    assert got.verdict == Verdict.REJECT and "large_position_slot_full" in got.reasons
