"""Mastermind B1 Task 18: the shared per-contract valuation of a short option (pure)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.claude.eval.valuation import expiry_close, expiry_value, risk_unit_days, rules_value

D0 = date(2026, 11, 2)
EXP = date(2026, 12, 4)


def _closes(start: float, step: float, days: int = 40) -> dict[date, float]:
    return {D0 + timedelta(days=i): start + step * i for i in range(days)}


def test_expiry_value_is_premium_less_intrinsic() -> None:
    closes = {EXP: 90.0}
    assert expiry_value(2.0, 95.0, "P", EXP, closes) == pytest.approx(-300.0)
    assert expiry_value(2.0, 95.0, "P", EXP, {EXP: 100.0}) == pytest.approx(200.0)


def test_a_missing_expiry_bar_is_never_papered_over() -> None:
    assert expiry_close({EXP - timedelta(days=1): 99.0}, EXP) is None
    holiday = {EXP - timedelta(days=1): 99.0, EXP + timedelta(days=3): 98.0}
    assert expiry_close(holiday, EXP) == 99.0


def test_the_rules_path_takes_profit_at_the_line() -> None:
    out = rules_value(
        2.0, 95.0, "P", D0, EXP, 30.0, _closes(100.0, 0.5), profit_pct=50.0, loss_multiple=0.0
    )
    assert out is not None
    value, exit_day = out
    assert value == pytest.approx(100.0, abs=15.0)  # about half the $200 premium
    assert exit_day < EXP


def test_the_rules_path_stops_a_leveraged_loss_at_its_line() -> None:
    out = rules_value(
        2.0, 95.0, "P", D0, EXP, 30.0, _closes(100.0, -1.0), profit_pct=50.0, loss_multiple=2.0
    )
    assert out is not None and out[0] <= -200.0 and out[1] < EXP


def test_no_iv_or_no_settled_expiry_means_no_rules_value() -> None:
    assert (
        rules_value(
            2.0, 95.0, "P", D0, EXP, None, _closes(100.0, 0.0), profit_pct=50.0, loss_multiple=0.0
        )
        is None
    )
    assert (
        rules_value(2.0, 95.0, "P", D0, EXP, 30.0, {D0: 100.0}, profit_pct=50.0, loss_multiple=0.0)
        is None
    )


def test_risk_unit_days_scale_with_days_held() -> None:
    one = risk_unit_days(95.0, 30.0, D0, EXP, D0 + timedelta(days=1))
    ten = risk_unit_days(95.0, 30.0, D0, EXP, D0 + timedelta(days=10))
    assert one > 0 and ten == pytest.approx(10 * one)
    assert risk_unit_days(95.0, None, D0, EXP, EXP) == 0.0
