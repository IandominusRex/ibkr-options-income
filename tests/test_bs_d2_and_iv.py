"""Mastermind B1 Task 3: N(d2) and implied volatility (pure math)."""

from __future__ import annotations

import math

import pytest

from src.analytics.black_scholes import bs_delta, bs_price, implied_vol, prob_otm_d2


def test_prob_otm_is_n_d2_not_one_minus_delta() -> None:
    p = prob_otm_d2(100.0, 95.0, 30, 0.30, "P")
    delta = bs_delta(100.0, 95.0, 30, 0.30, "P")
    assert p is not None and delta is not None
    assert p == pytest.approx(0.7261, abs=1e-3)
    assert 1 - abs(delta) - p > 0.02  # 1 - |delta| is N(-d1): a different, larger number here


def test_put_and_call_at_the_same_strike_sum_to_one() -> None:
    put = prob_otm_d2(100.0, 100.0, 45, 0.25, "P")
    call = prob_otm_d2(100.0, 100.0, 45, 0.25, "C")
    assert put is not None and call is not None
    assert put + call == pytest.approx(1.0)


@pytest.mark.parametrize("args", [(0, 95, 30, 0.3), (100, 95, 0, 0.3), (100, 95, 30, 0.0)])
def test_degenerate_inputs_give_none(args) -> None:
    assert prob_otm_d2(*args, "P") is None


def test_implied_vol_round_trips_a_price() -> None:
    price = bs_price(100.0, 95.0, 30, 0.42, "P")
    assert price is not None
    iv = implied_vol(price, 100.0, 95.0, 30, "P")
    assert iv is not None and iv == pytest.approx(0.42, abs=1e-3)


def test_implied_vol_refuses_a_price_below_intrinsic() -> None:
    disc = 95.0 * math.exp(-0.05 * 30 / 365) - 80.0
    assert implied_vol(disc - 1.0, 80.0, 95.0, 30, "P") is None
    assert implied_vol(0.0, 100.0, 95.0, 30, "P") is None
