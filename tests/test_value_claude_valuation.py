"""Claude's fair value, the chosen menu scenario's value computed by Python (spec §8.2; Run 2
Track V, Mastermind spec §10.9, rulings R-G2 to R-G5)."""

from __future__ import annotations

import pytest

from src.common.config import get_config
from src.common.value_ai_types import Drivers
from src.value.claude_valuation import (
    ClaudeValue,
    bounds_for,
    build_menu,
    menu_fair_value,
    two_stage_dcf,
)
from src.value.scorecard import build_scorecard
from tests.value_fixtures import BANK, financials, inputs

CFG = get_config().value
RULES = CFG.rules
STEADY = build_scorecard(inputs(close=30.0), CFG)  # deep FV 46.85, growth FV 86.87
HBR = build_scorecard(
    inputs(symbol="HBR", fin=financials(BANK), close=40.0, industry="Diversified Banks"), CFG
)


def test_the_bounds_come_from_the_companys_own_history() -> None:
    deep = bounds_for(STEADY, "deep_value", RULES)
    assert deep is not None and deep.method == "dcf"
    assert deep.growth is not None and deep.margin is not None
    # growth: -10% to the lower of 30% and the realised 14.74% CAGR + 5 points
    assert (deep.growth.lo, deep.growth.hi) == (-0.10, pytest.approx(0.19741499781411548))
    # margin: the 5-year median 15.59% +- 5 points, never above the best (16.25%)
    assert deep.margin.lo == pytest.approx(0.10590551181102363)
    assert deep.margin.hi == pytest.approx(0.1625)
    assert (deep.discount.lo, deep.discount.hi) == (0.09, 0.12)  # never below Python's 9%
    growth = bounds_for(STEADY, "quality_growth", RULES)
    assert growth is not None and growth.discount.lo == 0.08  # the growth list's 8%
    assert growth.margin is not None and growth.margin.hi == pytest.approx(0.175)  # half SBC
    bank = bounds_for(HBR, "deep_value", RULES)
    assert bank is not None and bank.method == "ptbv" and bank.rote is not None
    assert (bank.rote.lo, bank.rote.hi) == (
        pytest.approx(0.10025974025974024),
        pytest.approx(0.18025974025974026),
    )


def test_the_two_stage_dcf() -> None:
    # $1 of FCF, 10% for five years then fading to 2.5% by year 10, at 9%.
    out = two_stage_dcf(1.0, 0.10, 0.09, 0.025)
    assert out is not None
    assert out.value == pytest.approx(24.03334204118441)
    assert out.terminal_share == pytest.approx(0.5827978862700297)
    assert two_stage_dcf(1.0, 0.10, 0.025, 0.025) is None  # rate at terminal growth


def _menu(card=STEADY, name="deep_value"):
    menu = build_menu(card, name, RULES)
    assert menu is not None
    return menu


def test_the_effective_value_is_the_chosen_scenarios_python_value() -> None:
    menu = _menu()
    for item in menu.items:
        v = menu_fair_value(STEADY, "deep_value", item.letter, RULES)
        assert isinstance(v, ClaudeValue) and v.letter == item.letter
        assert v.fair_value == pytest.approx(item.value)
        assert v.drivers == item.drivers and v.unreliable is None
        assert v.python_fair_value == pytest.approx(46.853626592284414)


def test_no_cap_applies_an_extreme_scenario_above_one_and_a_half_times_pythons_stands() -> None:
    e = menu_fair_value(STEADY, "deep_value", "E", RULES)
    assert e.fair_value is not None and e.python_fair_value is not None
    assert e.fair_value > 1.5 * e.python_fair_value  # 83.09 against 70.28: the cap is gone
    assert e.fair_value == pytest.approx(_menu().items[4].value)
    assert not hasattr(e, "clamp_bound") and not hasattr(e, "uncapped")


def test_x_and_a_bad_letter_carry_pythons_own_fair_value_never_a_scenarios() -> None:
    """O-G2 (2026-11-20): X is no scenario, so no number of Claude's moves; the fair value the
    verdict is bounded by is Python's own (its baseline), and nothing else changes."""
    for letter in ("X", "F", "", "12.5", "a"):
        v = menu_fair_value(STEADY, "deep_value", letter, RULES)
        assert v.fair_value == pytest.approx(46.853626592284414)  # Python's, not a scenario's
        assert v.python_fair_value == pytest.approx(v.fair_value)
        assert v.drivers == Drivers() and v.unreliable is None and v.letter == letter


def test_a_dropped_scenario_has_no_value_and_says_why() -> None:
    tight = RULES.model_copy(
        update={"valuation": RULES.valuation.model_copy(update={"terminal_value_max_share": 0.55})}
    )
    v = menu_fair_value(STEADY, "deep_value", "E", tight)
    assert v.fair_value is None and v.unreliable == "terminal value above 75% of the whole"
    assert menu_fair_value(STEADY, "deep_value", "D", tight).fair_value is not None


def test_a_bank_is_valued_on_the_justified_price_to_tbv_of_the_scenario() -> None:
    v = menu_fair_value(HBR, "deep_value", "C", RULES)
    item = _menu(HBR).items[2]
    assert item.drivers.rote is not None and item.drivers.terminal is not None
    assert item.drivers.discount is not None
    assert v.fair_value == pytest.approx(
        (item.drivers.rote - item.drivers.terminal)
        / (item.drivers.discount - item.drivers.terminal)
        * 21.5
    )


def test_without_pythons_fair_value_there_is_no_menu_and_no_claude_value() -> None:
    card = STEADY.model_copy(
        update={
            "lists": {
                "deep_value": STEADY.lists["deep_value"].model_copy(update={"fair_value": None})
            }
        }
    )
    v = menu_fair_value(card, "deep_value", "C", RULES)
    assert v.fair_value is None and v.unreliable == "no menu for this list"
    # X has Python's own value to stand on, and Python has none here: no value, so no bound
    assert menu_fair_value(card, "deep_value", "X", RULES).fair_value is None
    assert bounds_for(STEADY, "no_such_list", RULES) is None
