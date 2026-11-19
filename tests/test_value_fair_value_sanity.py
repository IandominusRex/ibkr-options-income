"""Task 29 (Run 2 foundations): the GOOGL / META fair-value fault, and the sanity quarantine.

The diagnosis (plan Progress log, Task 29): the filed inputs are right; the fault is the method. Every
method's base is the trailing-twelve-month FCF less stock compensation, which in the 2026 capex ramp is
a trough (GOOGL's TTM capex is 89% of its operating cash flow against 32% in FY2023), so a profitable
mega-cap values at 0.02-0.04 of its price. The operator's ruling (R-G1, 2026-11-19, option P1 at 50%):
an operating name whose TTM FCF margin is under half its own 5-year median margin takes the cyclical
path's base (the 5-year median margin x TTM revenue). The fixtures are the diagnosis numbers (filed
figures, $ millions), not live data.

O-G2 (operator, 2026-11-20) adds a capex condition: the reset fires only when the margin collapse
coincides with a capex ramp, the TTM capex-to-operating-cash-flow ratio at least
``capex_ramp_min_ratio`` (1.5) times the name's own 5-year median ratio. A deteriorating business,
whose margin falls with a flat capex ratio, is not reset.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.common.config import ValueCfg, get_config
from src.common.value_text import sanity_quarantined
from src.common.value_types import TtmPoint
from src.value import gates
from src.value.scorecard import build_scorecard, normalised_fcf
from tests.value_fixtures import AS_OF, STEADY, financials, inputs

CFG = get_config().value


def _cfg(share: float) -> ValueCfg:
    """The example rules with the base reset at *share*, under an unfrozen label (a changed rule
    under the frozen ``v5`` would be refused, which is the point of the freeze)."""
    valuation = CFG.rules.valuation.model_copy(update={"ttm_margin_min_share": share})
    return CFG.model_copy(
        update={
            "rules": CFG.rules.model_copy(update={"valuation": valuation}),
            "ruleset_version": f"v5-reset-{share}",
        }
    )


# Six fiscal years, newest first, $ millions (the 10-K figures from the Task 29 diagnosis; the sixth
# year is the base of the 5-year FCF-per-share growth); the TTM is the 12 months to 2026-09-30 and the
# share count the Q3 10-Q's diluted count. GOOGL's FY2021 and FY2020 counts are split-adjusted (x20).
GOOGL = {
    "revenue": [402836, 350018, 307394, 282836, 257637, 182527],
    "operating_cash_flow": [164713, 125299, 101746, 91495, 91652, 65124],
    "capital_expenditure": [91447, 52535, 32251, 31485, 24640, 22281],
    "sbc": [24953, 22785, 22460, 19362, 15376, 12991],
    "net_income": [132170, 100118, 73795, 59972, 76033, 40269],
    "shares_diluted": [12230, 12447, 12722, 13159, 13242, 13504],
}
GOOGL_TTM = {
    "revenue": 471098,
    "operating_cash_flow": 179551,
    "capital_expenditure": 159804,
    "sbc": 30409,
}
META = {
    "revenue": [200966, 164501, 134902, 116609, 117929, 85965],
    "operating_cash_flow": [115800, 91328, 71113, 50475, 57683, 38747],
    "capital_expenditure": [69691, 37256, 27045, 31186, 18690, 15163],
    "sbc": [20427, 16690, 14027, 11992, 9164, 6536],
    "net_income": [60458, 62360, 39098, 23200, 39370, 29146],
    "shares_diluted": [2574, 2614, 2629, 2702, 2859, 2888],
}
META_TTM = {
    "revenue": 241605,
    "operating_cash_flow": 133087,
    "capital_expenditure": 104438,
    "sbc": 26943,
}
MSFT = {
    "revenue": [331839, 281724, 245122, 211915, 198270, 168088],
    "operating_cash_flow": [182935, 136162, 118548, 87582, 89035, 76740],
    "capital_expenditure": [115948, 64551, 44477, 28107, 23886, 20622],
    "sbc": [12405, 11974, 10734, 9611, 7502, 6118],
    "net_income": [133749, 101832, 88136, 72361, 72738, 61271],
    "shares_diluted": [7453, 7465, 7469, 7472, 7540, 7608],
}
MSFT_TTM = {
    "revenue": 346445,
    "operating_cash_flow": 195878,
    "capital_expenditure": 135921,
    "sbc": 12556,
}
COMPANIES = {
    "GOOGL": (GOOGL, GOOGL_TTM, 12368, 281.45),
    "META": (META, META_TTM, 2573, 611.79),
    "MSFT": (MSFT, MSFT_TTM, 7446, 502.83),
}


def _card(symbol: str, cfg: ValueCfg = CFG):
    annual, ttm, shares, close = COMPANIES[symbol]
    fin = financials({**STEADY, **annual})  # type: ignore[arg-type]
    for item, value in ttm.items():
        fin.ttm[item] = TtmPoint(value=float(value), end=AS_OF, basis="ytd")
    fin.shares_latest = float(shares)
    return build_scorecard(inputs(symbol=symbol, fin=fin, close=close), cfg), close


@pytest.mark.parametrize("symbol", ["GOOGL", "META"])
def test_googl_and_meta_fair_values_are_sane(symbol: str) -> None:
    card, close = _card(symbol)
    assert card.company_class == "operating" and card.data_quality == "pass"
    for list_name in ("deep_value", "quality_growth"):
        fair = card.lists[list_name].fair_value
        assert fair is not None, (symbol, list_name)
        assert 0.3 <= fair / close <= 3.0, (symbol, list_name, fair / close)


def test_the_fault_reproduces_with_the_base_reset_off() -> None:
    """The same filed inputs on the TTM base: the AI-capex trough values both names at a few
    cents on the dollar (Task 29's diagnosis: GOOGL growth 0.039, META deep 0.020)."""
    googl, g_close = _card("GOOGL", _cfg(0.0))
    meta, m_close = _card("META", _cfg(0.0))
    assert googl.lists["quality_growth"].fair_value / g_close < 0.1
    assert googl.lists["deep_value"].fair_value is None  # the full-SBC base is negative
    assert meta.lists["deep_value"].fair_value / m_close < 0.1


def test_the_reset_takes_the_cyclical_base_and_changes_nothing_else() -> None:
    card, _ = _card("GOOGL")
    m = card.metrics
    # the cyclical path's base: the 5-year median margin x TTM revenue / the diluted count
    assert m["normalised_fcf_ps"] == pytest.approx(m["fcf_margin_median_5y"] * 471098 / 12368)
    assert m["growth_fcf_ps"] == pytest.approx(m["gfcf_margin_median_5y"] * 471098 / 12368)
    assert m["fcf_ttm"] == pytest.approx(
        179551 - 159804
    )  # the filed TTM FCF is untouched ($ millions)


def test_msft_is_the_control_and_stays_on_the_ttm_base() -> None:
    """MSFT's TTM margin is above half its median on both SBC bases, so the reset does not fire:
    the two lists equal the unreset values, and (as the diagnosis recorded) sit under 0.3."""
    on, close = _card("MSFT")
    off, _ = _card("MSFT", _cfg(0.0))
    for list_name in ("deep_value", "quality_growth"):
        assert on.lists[list_name].fair_value == pytest.approx(off.lists[list_name].fair_value)
    assert on.lists["deep_value"].fair_value / close == pytest.approx(0.192, abs=0.02)
    assert on.lists["quality_growth"].fair_value / close == pytest.approx(0.285, abs=0.03)


# ── the base, directly ───────────────────────────────────────────────────────────────────────


def _inputs_for(symbol: str):
    annual, ttm, shares, close = COMPANIES[symbol]
    fin = financials({**STEADY, **annual})  # type: ignore[arg-type]
    for item, value in ttm.items():
        fin.ttm[item] = TtmPoint(value=float(value), end=AS_OF, basis="ytd")
    return inputs(symbol=symbol, fin=fin, close=close)


def _years(symbol: str):
    from src.value import gates

    years, _ = gates.build_years_for(_inputs_for(symbol))
    return years


def test_the_config_default_is_half_and_the_function_default_is_off() -> None:
    assert CFG.rules.valuation.ttm_margin_min_share == 0.5
    i, years = _inputs_for("GOOGL"), _years("GOOGL")
    ttm = normalised_fcf(i, years, "operating", 0.5)  # no share given: the TTM base ($ millions)
    assert ttm == pytest.approx(19747 - 0.5 * 30409, rel=1e-9)
    reset = normalised_fcf(i, years, "operating", 0.5, ttm_margin_min_share=0.5)
    assert reset is not None and reset > 10 * ttm


def test_the_reset_needs_a_positive_median_and_an_operating_name() -> None:
    i, years = _inputs_for("GOOGL"), _years("GOOGL")
    cyclical = normalised_fcf(i, years, "cyclical", 0.5)
    # a cyclical name already takes the median base, whatever the share
    assert normalised_fcf(i, years, "cyclical", 0.5, ttm_margin_min_share=0.5) == cyclical
    # a bank's base is not reset (its method is P/TBV)
    assert normalised_fcf(i, years, "bank", 0.5, ttm_margin_min_share=0.5) == normalised_fcf(
        i, years, "bank", 0.5
    )
    # no positive history to compare: the TTM base stands
    losing = [replace(y, ocf=1.0, capex=2.0) for y in years]
    assert normalised_fcf(i, losing, "operating", 0.5, ttm_margin_min_share=0.5) == normalised_fcf(
        i, losing, "operating", 0.5
    )


def test_a_steady_name_is_untouched() -> None:
    """Steady Co's TTM margin equals its newest year's, near its median: the reset never fires."""
    i = inputs()
    from src.value import gates

    years, _ = gates.build_years_for(i)
    assert normalised_fcf(i, years, "operating", 1.0, ttm_margin_min_share=0.5) == normalised_fcf(
        i, years, "operating", 1.0
    )


# ── the capex condition (O-G2, 2026-11-20) ───────────────────────────────────────────────────


def _capex_ratios(symbol: str) -> tuple[float, float]:
    """(TTM capex / OCF, the 5-year median of the filed years' capex / OCF)."""
    from statistics import median

    annual, ttm, _, _ = COMPANIES[symbol]
    ratios = [
        c / o
        for c, o in zip(
            annual["capital_expenditure"][:5], annual["operating_cash_flow"][:5], strict=True
        )
    ]
    return ttm["capital_expenditure"] / ttm["operating_cash_flow"], median(ratios)


def test_the_capex_condition_holds_for_googl_and_meta_and_the_names_still_reset() -> None:
    """The diagnosis' ramp: GOOGL 89% of OCF against about a third in a normal year, META 78%."""
    assert CFG.rules.valuation.capex_ramp_min_ratio == 1.5
    for symbol, expected_ttm, expected_ratio in (("GOOGL", 0.89, 2.59), ("META", 0.785, 1.92)):
        ttm, med = _capex_ratios(symbol)
        assert ttm == pytest.approx(expected_ttm, abs=0.005)
        assert ttm / med == pytest.approx(expected_ratio, abs=0.01) and ttm >= 1.5 * med
        on, close = _card(symbol)
        off, _ = _card(symbol, _cfg(0.0))
        for list_name in ("deep_value", "quality_growth"):
            fair = on.lists[list_name].fair_value
            assert fair is not None and 0.3 <= fair / close <= 3.0, (symbol, list_name)
            assert off.lists[list_name].fair_value != fair  # the reset is what moved it


def test_msft_the_control_is_unchanged_by_the_capex_condition() -> None:
    """MSFT's TTM margin is 0.58-0.60 of its median (above 50%), so the capex condition is never
    asked: its capex ratio (1.85x the median) would pass it, and the values are the unreset ones."""
    ttm, med = _capex_ratios("MSFT")
    assert ttm / med == pytest.approx(1.85, abs=0.02) and ttm >= 1.5 * med
    on, close = _card("MSFT")
    off, _ = _card("MSFT", _cfg(0.0))
    for list_name in ("deep_value", "quality_growth"):
        assert on.lists[list_name].fair_value == pytest.approx(off.lists[list_name].fair_value)
    assert on.lists["deep_value"].fair_value / close == pytest.approx(0.192, abs=0.02)
    assert on.lists["quality_growth"].fair_value / close == pytest.approx(0.285, abs=0.03)


def _steady(ocf: float, capex: float, **annual: list[float | None]):
    """Steady Co (history: capex about 23% of OCF, margins about 15%) with a collapsed TTM: the
    margin falls under half its median whatever the capex, so only the capex ratio differs."""
    fin = financials(STEADY, **annual)  # type: ignore[arg-type]
    fin.ttm["operating_cash_flow"] = TtmPoint(value=ocf, end=AS_OF, basis="ytd")
    fin.ttm["capital_expenditure"] = TtmPoint(value=capex, end=AS_OF, basis="ytd")
    return inputs(fin=fin)


def _base(i, share=0.5, ratio=1.5, sbc_share=1.0, company_class="operating"):
    years, _ = gates.build_years_for(i)
    return normalised_fcf(i, years, company_class, sbc_share, share, ratio)  # type: ignore[arg-type]


def test_a_margin_collapse_with_a_flat_capex_ratio_is_not_reset() -> None:
    """A deteriorating business: OCF falls to 150 on 1,600 of revenue, capex falls with it (35, the
    same 23% of OCF as its history), so the TTM FCF margin is a third of its median but there is no
    capex ramp. The base stays the TTM one: 150 - 35 - 40 of SBC = 75."""
    i = _steady(ocf=150.0, capex=35.0)
    assert _base(i, share=0.5, ratio=1.5) == pytest.approx(75.0)
    assert _base(i, share=0.5, ratio=0.0) > 150.0  # without the condition it would reset
    assert _base(i, share=0.0) == pytest.approx(75.0)  # and with the reset off it is the TTM base
    # the scorecard agrees: the same fair values as with the whole reset off
    card = build_scorecard(i, CFG)
    off = build_scorecard(i, _cfg(0.0))
    for list_name in ("deep_value", "quality_growth"):
        assert card.lists[list_name].fair_value == pytest.approx(off.lists[list_name].fair_value)


def test_the_same_collapse_with_a_capex_ramp_is_reset() -> None:
    """The same margin collapse, but capex is 87% of OCF (3.7x its own history): the ramp."""
    i = _steady(ocf=150.0, capex=130.0)
    base = _base(i, share=0.5, ratio=1.5)
    assert base is not None and base > 150.0  # the 5-year median margin x 1,600 of revenue
    assert base == pytest.approx(_base(i, share=0.5, ratio=0.0))
    assert _base(i, share=0.0) == pytest.approx(150.0 - 130.0 - 40.0)  # the TTM base: negative


def test_the_ramp_threshold_is_a_multiple_of_the_names_own_median() -> None:
    """History median capex/OCF is 0.233: 1.5x is 0.35. A TTM ratio just under does not reset,
    just over does."""
    under = _steady(ocf=150.0, capex=150.0 * 0.34)
    over = _steady(ocf=150.0, capex=150.0 * 0.36)
    assert _base(under) == pytest.approx(150.0 * 0.66 - 40.0)
    base = _base(over)
    assert base is not None and base > 150.0


def test_no_capex_or_ocf_history_or_a_non_positive_ocf_is_no_ramp() -> None:
    """Fail to the unreset baseline: an unknown or unusable ratio is never a ramp. ``_capex_ramp``
    is asked directly, since a missing history also empties the margin median upstream."""
    from src.value.scorecard import _capex_ramp

    i = _steady(ocf=150.0, capex=130.0)
    years, _ = gates.build_years_for(i)
    assert _capex_ramp(i, years, 1.5) is True  # the baseline case: 0.87 against a 0.23 median
    # the filed years carry no capex, or no OCF, or an OCF that is not positive: no ratio at all
    assert _capex_ramp(i, [replace(y, capex=None) for y in years], 1.5) is False
    assert _capex_ramp(i, [replace(y, ocf=None) for y in years], 1.5) is False
    assert _capex_ramp(i, [replace(y, ocf=0.0) for y in years], 1.5) is False
    assert _capex_ramp(i, [replace(y, ocf=-5.0) for y in years], 1.5) is False
    assert _capex_ramp(i, [], 1.5) is False
    # one usable year is enough history; years with no ratio are skipped, not counted as zero
    mixed = [replace(y, capex=None) for y in years[:4]] + years[4:]
    assert _capex_ramp(i, mixed, 1.5) is True
    # a TTM with no capex, no OCF, or an OCF that is not positive
    for ocf, capex in ((150.0, None), (None, 130.0), (0.0, 130.0), (-20.0, 130.0)):
        j = _steady(ocf=150.0, capex=130.0)
        assert j.financials is not None
        for item, value in (("operating_cash_flow", ocf), ("capital_expenditure", capex)):
            if value is None:
                j.financials.ttm.pop(item)
            else:
                j.financials.ttm[item] = TtmPoint(value=value, end=AS_OF, basis="ytd")
        assert _capex_ramp(j, years, 1.5) is False, (ocf, capex)
        assert _base(j, share=0.5, ratio=1.5) == _base(j, share=0.0), (ocf, capex)


def test_a_history_with_no_capex_at_all_gives_no_ratio_and_so_no_reset() -> None:
    """A median capex/OCF of zero is no ratio to compare with: no reset, not a reset on anything."""
    zero_capex = _steady(ocf=150.0, capex=130.0, capital_expenditure=[0.0, 0.0, 0.0, 0.0, 0.0])
    assert _base(zero_capex, share=0.5, ratio=1.5) == _base(zero_capex, share=0.0)


# ── the sanity quarantine (R-G1 ruling 2) ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("fair", "price", "quarantined"),
    [
        (10.86, 281.45, True),  # GOOGL: 0.039x
        (12.00, 611.79, True),  # META deep value: 0.020x
        (200.57, 611.79, False),  # META growth: 0.33x
        (96.34, 502.83, False),  # MSFT: 0.19x is inside [0.1, 10]
        (10.0, 100.0, False),  # exactly 0.1x: the band is inclusive
        (1000.0, 100.0, False),  # exactly 10x
        (1000.1, 100.0, True),
        (9.9, 100.0, True),
        (None, 100.0, False),  # no fair value: nothing to judge
        (50.0, None, True),  # a fair value with no price cannot be shown to be sane
        (50.0, 0.0, True),
        (-5.0, 100.0, True),
    ],
)
def test_sanity_quarantined(fair, price, quarantined) -> None:
    assert sanity_quarantined(fair, price) is quarantined
