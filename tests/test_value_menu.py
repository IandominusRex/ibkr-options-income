"""Track V: Python builds a five-scenario menu from the filed-history bounds (Run 2 Task 30; spec
§10.9, rulings R-G2 and R-G3). Claude will choose a letter from it (Task 31); nothing here takes a
number from Claude."""

from __future__ import annotations

import pytest

from src.common.config import ValueCfg, get_config
from src.common.value_ai_types import Range
from src.value.claude_valuation import (
    PCTL,
    Menu,
    MenuItem,
    bounds_for,
    build_menu,
    quantile,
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


def _menu(card, list_name: str = "deep_value", rules=RULES) -> Menu:
    menu = build_menu(card, list_name, rules)
    assert menu is not None
    return menu


def test_the_percentiles_and_the_quantile() -> None:
    assert PCTL == {"A": 0.10, "B": 0.30, "C": 0.50, "D": 0.70, "E": 0.90}
    assert quantile(Range(lo=0.0, hi=0.10), 0.3) == pytest.approx(0.03)
    assert quantile(Range(lo=-0.10, hi=0.20), 0.5) == pytest.approx(0.05)
    assert quantile(Range(lo=0.09, hi=0.12), 0.0) == 0.09  # the ends are the bound's own


def test_a_dcf_menu_puts_each_driver_at_its_fixed_quantile() -> None:
    menu = _menu(STEADY)
    bounds = bounds_for(STEADY, "deep_value", RULES)
    assert bounds is not None and bounds.growth and bounds.margin
    assert [i.letter for i in menu.items] == ["A", "B", "C", "D", "E"]
    a, c, e = menu.items[0], menu.items[2], menu.items[4]
    # A: growth and margin at the 10th percentile, discount at the 90th, terminal at the low
    assert a.drivers.growth == pytest.approx(quantile(bounds.growth, 0.10))
    assert a.drivers.margin == pytest.approx(quantile(bounds.margin, 0.10))
    assert a.drivers.discount == pytest.approx(quantile(bounds.discount, 0.90))
    assert a.drivers.terminal == bounds.terminal.lo
    # C: the midpoints
    assert c.drivers.growth == pytest.approx(quantile(bounds.growth, 0.5))
    assert c.drivers.margin == pytest.approx(quantile(bounds.margin, 0.5))
    assert c.drivers.discount == pytest.approx(quantile(bounds.discount, 0.5))
    assert c.drivers.terminal == pytest.approx(quantile(bounds.terminal, 0.5))
    # E: growth and margin at the 90th, discount at the 10th, terminal at the high
    assert e.drivers.growth == pytest.approx(quantile(bounds.growth, 0.90))
    assert e.drivers.discount == pytest.approx(quantile(bounds.discount, 0.10))
    assert e.drivers.terminal == bounds.terminal.hi
    # B takes the low terminal, D the high one (R-G2)
    assert menu.items[1].drivers.terminal == bounds.terminal.lo
    assert menu.items[3].drivers.terminal == bounds.terminal.hi
    assert all(i.drivers.rote is None for i in menu.items)


def test_every_value_is_pythons_dcf_of_the_items_drivers() -> None:
    menu = _menu(STEADY)
    revenue_ps = STEADY.metrics["revenue_ps_ttm"]
    for item in menu.items:
        d = item.drivers
        assert d.margin is not None and d.growth is not None
        assert d.terminal is not None and d.discount is not None
        out = two_stage_dcf(
            d.margin * revenue_ps, d.growth, d.discount, d.terminal, RULES.valuation.dcf_years
        )
        assert out is not None and item.dropped is None
        assert item.value == pytest.approx(out.value)


def test_the_menu_ascends_from_bear_to_bull_and_carries_pythons_baseline() -> None:
    for list_name in ("deep_value", "quality_growth"):
        menu = _menu(STEADY, list_name)
        values = [i.value for i in menu.items]
        assert all(v is not None for v in values)
        assert values == sorted(values)  # A <= B <= C <= D <= E
        assert menu.list_name == list_name
        assert menu.python_fair_value == STEADY.lists[list_name].fair_value


def test_an_item_over_the_terminal_share_is_dropped_and_recorded() -> None:
    tight = RULES.model_copy(
        update={"valuation": RULES.valuation.model_copy(update={"terminal_value_max_share": 0.55})}
    )
    menu = _menu(STEADY, "deep_value", tight)
    by = {i.letter: i for i in menu.items}
    # E's terminal share is 0.60, D's 0.546: only E is over the 55% line
    assert by["E"].value is None
    assert by["E"].dropped == "terminal value above 75% of the whole"
    assert all(by[x].value is not None and by[x].dropped is None for x in "ABCD")
    assert len(menu.items) == 5  # a dropped item stays on the menu, with its drivers, valueless
    assert by["E"].drivers.growth is not None


def test_a_non_positive_base_drops_the_item() -> None:
    loss = STEADY.model_copy(
        update={
            "metrics": {**STEADY.metrics, "fcf_margin_median_5y": -0.5, "fcf_margin_best_5y": -0.4}
        }
    )
    menu = _menu(loss)
    assert all(i.value is None and i.dropped == "the cash flow is not positive" for i in menu.items)


def test_a_bank_menu_uses_rote_and_the_justified_price_to_tbv() -> None:
    menu = _menu(HBR)
    bounds = bounds_for(HBR, "deep_value", RULES)
    assert bounds is not None and bounds.rote is not None
    tbv = HBR.metrics["tbv_ps"]
    for letter, item in zip("ABCDE", menu.items, strict=True):
        p = PCTL[letter]
        assert item.letter == letter
        assert item.drivers.rote == pytest.approx(quantile(bounds.rote, p))
        assert item.drivers.discount == pytest.approx(quantile(bounds.discount, 1.0 - p))
        assert item.drivers.growth is None and item.drivers.margin is None
        rote, term, rate = item.drivers.rote, item.drivers.terminal, item.drivers.discount
        assert rote is not None and term is not None and rate is not None
        assert item.value == pytest.approx((rote - term) / (rate - term) * tbv)
    values = [i.value for i in menu.items]
    assert values == sorted(values)  # type: ignore[type-var]


def test_no_menu_without_bounds_or_a_python_fair_value() -> None:
    assert build_menu(STEADY, "no_such_list", RULES) is None
    no_history = STEADY.model_copy(update={"metrics": {"revenue_ps_ttm": None}})
    assert build_menu(no_history, "deep_value", RULES) is None  # bounds_for refuses it
    none_fair = STEADY.model_copy(
        update={
            "lists": {
                **STEADY.lists,
                "deep_value": STEADY.lists["deep_value"].model_copy(update={"fair_value": None}),
            }
        }
    )
    assert build_menu(none_fair, "deep_value", RULES) is None  # X would have no baseline


def test_x_is_not_an_item_and_the_menu_is_plain_data() -> None:
    menu = _menu(STEADY)
    assert {i.letter for i in menu.items} == {"A", "B", "C", "D", "E"}
    assert isinstance(menu.items[0], MenuItem) and isinstance(menu.items, tuple)
    # nothing on a menu item can carry a number Claude typed: it is built only from the card
    assert set(MenuItem.__dataclass_fields__) == {"letter", "drivers", "value", "dropped"}


def test_the_menu_does_not_read_a_config_switch() -> None:
    off = ValueCfg(**{"claude": {"enabled": False}})
    assert _menu(STEADY, rules=off.rules).items[2].value == _menu(STEADY).items[2].value


def test_menu_view_is_plain_data_for_the_prompt() -> None:
    from src.common.value_ai_types import MenuView
    from src.value.claude_valuation import menu_view

    tight = RULES.model_copy(
        update={"valuation": RULES.valuation.model_copy(update={"terminal_value_max_share": 0.55})}
    )
    menu = _menu(STEADY, "deep_value", tight)
    view = menu_view(menu)
    assert isinstance(view, MenuView) and view.list_name == "deep_value"
    assert view.python_fair_value == menu.python_fair_value
    assert [i.letter for i in view.items] == ["A", "B", "C", "D", "E"]
    assert view.items[4].value is None  # E was dropped: shown as unavailable, not choosable
    assert view.items[2].value == menu.items[2].value
    assert set(view.items[2].drivers) == {"growth", "terminal", "discount", "margin"}
    bank = menu_view(_menu(HBR))
    assert set(bank.items[0].drivers) == {"rote", "terminal", "discount"}  # no unknowns carried
