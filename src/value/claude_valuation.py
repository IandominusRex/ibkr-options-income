"""Claude's fair value, computed by Python (spec §8.2; Run 2 Track V, Mastermind spec §10.9).

Claude never returns a fair value, a driver or any number. Python builds a **menu** of five
scenarios per list (``build_menu``): each driver sits at a fixed quantile of a bound Python derives
from the company's own filed history (``bounds_for``), and each scenario's value is Python's own
arithmetic (the two-stage DCF, or the justified P/TBV for banks and insurers; a scenario whose
terminal value is more than 75% of the whole is dropped). Claude chooses a letter, A (bear) to E
(bull), or X for "no view"; the effective fair value is the chosen scenario's value
(``menu_fair_value``), with no cap.

X (and a letter that is not on the menu) names no scenario, so no number moves: its fair value is
Python's own baseline, and Claude's verdict still decides the effective verdict on it, bounded by
Python's price and timing gates (operator ruling O-G2, 2026-11-20; ``effective.effective``). A
missing or malformed reply, a verdict that failed validation and any Ollama reply never reach this
module as an opinion: they mean Python's baseline. Where Python has no fair value there is no
menu, and X has no value to stand on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from src.common.config import ValueRulesCfg
from src.common.value_ai_types import (
    DriverBounds,
    Drivers,
    MenuItemView,
    MenuView,
    Range,
)
from src.value.schemas import ValueScorecard
from src.value.valuation import Dcf

_FINANCIAL = ("bank", "insurer")
HOLD_YEARS = 5  # Claude's growth holds for years 1-5, then fades to terminal by year 10


@dataclass(frozen=True, slots=True)
class ClaudeValue:
    """One list's Claude fair value: the chosen scenario's, computed by Python. For X (or a letter
    that is not on the menu) it is Python's own fair value, which Claude's verdict is then bounded
    by (O-G2); ``drivers`` is empty, because no scenario was chosen. ``fair_value`` is None for a
    scenario Python dropped (``unreliable`` says why), a scenario letter on a list with no menu,
    and X on a list where Python has no fair value: the effective value is then Python's baseline
    and Claude's verdict does not apply."""

    fair_value: float | None
    python_fair_value: float | None = None
    unreliable: str | None = None
    drivers: Drivers = field(default_factory=Drivers)  # the scenario's, Python's; empty for X
    letter: str = "X"


def bounds_for(card: ValueScorecard, list_name: str, rules: ValueRulesCfg) -> DriverBounds | None:
    """The bounds for one list (spec §8.2's table), or None when the history needed to set them
    is missing (then Claude's drivers cannot be used for that list)."""
    if card.lists.get(list_name) is None:
        return None
    c, v = rules.claude, rules.valuation
    floor = v.discount_rate_deep if list_name == "deep_value" else v.discount_rate_growth
    terminal = Range(lo=c.terminal_min, hi=c.terminal_max)
    discount = Range(lo=floor, hi=c.discount_max)
    m = card.metrics
    if card.company_class in _FINANCIAL:
        rote = m.get("rote_median_5y")
        if rote is None or m.get("tbv_ps") is None:
            return None
        band = c.rote_band_pts / 100.0
        return DriverBounds(
            list_name=list_name,
            method="ptbv",
            terminal=terminal,
            discount=discount,
            rote=Range(lo=rote - band, hi=rote + band),
        )
    prefix = "fcf" if list_name == "deep_value" else "gfcf"
    median, best = m.get(f"{prefix}_margin_median_5y"), m.get(f"{prefix}_margin_best_5y")
    if median is None or best is None or m.get("revenue_ps_ttm") is None:
        return None
    band = c.margin_band_pts / 100.0
    realised = card.realised_fcf_ps_cagr if card.realised_fcf_ps_cagr is not None else 0.0
    growth_hi = max(c.growth_floor, min(c.growth_cap, realised + c.growth_over_realised))
    return DriverBounds(
        list_name=list_name,
        method="dcf",
        growth=Range(lo=c.growth_floor, hi=growth_hi),
        terminal=terminal,
        discount=discount,
        margin=Range(lo=median - band, hi=min(median + band, best)),
    )


def two_stage_dcf(
    base: float, growth: float, rate: float, terminal: float, years: int = 10
) -> Dcf | None:
    """Per-share DCF: *growth* for years 1-5, then fading linearly to *terminal* by the last
    year; the terminal value is the last year's cash flow grown once at *terminal* and
    capitalised at (rate - terminal). None when rate <= terminal or the total is not
    positive."""
    if rate <= terminal or years <= HOLD_YEARS:
        return None
    cash, pv = base, 0.0
    for k in range(1, years + 1):
        g = (
            growth
            if k <= HOLD_YEARS
            else growth + (terminal - growth) * (k - HOLD_YEARS) / (years - HOLD_YEARS)
        )
        cash *= 1.0 + g
        pv += cash / (1.0 + rate) ** k
    pv_terminal = cash * (1.0 + terminal) / (rate - terminal) / (1.0 + rate) ** years
    total = pv + pv_terminal
    if total <= 0:
        return None
    return Dcf(value=total, terminal_share=pv_terminal / total)


def _drivers_value(
    card: ValueScorecard, bounds: DriverBounds, kept: Drivers, rules: ValueRulesCfg
) -> tuple[float | None, float | None, str | None]:
    """Python's fair value for one complete driver set: ``(value, terminal_share, unreliable)``.
    The value is the justified P/TBV for banks and insurers and the two-stage DCF otherwise; it is
    still returned beside ``unreliable`` when only the 75% terminal check failed (the caller
    decides whether to keep it). ``unreliable`` is None for a usable value."""
    if bounds.method == "ptbv":
        assert kept.rote is not None and kept.terminal is not None and kept.discount is not None
        tbv = card.metrics.get("tbv_ps")
        assert tbv is not None  # bounds_for refused a name without it
        if kept.rote <= kept.terminal or tbv <= 0 or kept.discount <= kept.terminal:
            return None, None, "ROTE at or below growth"
        return (kept.rote - kept.terminal) / (kept.discount - kept.terminal) * tbv, None, None
    assert kept.margin is not None and kept.growth is not None
    assert kept.terminal is not None and kept.discount is not None
    revenue_ps = card.metrics.get("revenue_ps_ttm")
    assert revenue_ps is not None  # bounds_for refused a name without it
    base = kept.margin * revenue_ps
    out = (
        None
        if base <= 0
        else two_stage_dcf(
            base, kept.growth, kept.discount, kept.terminal, rules.valuation.dcf_years
        )
    )
    if out is None:
        return None, None, "the cash flow is not positive"
    if out.terminal_share > rules.valuation.terminal_value_max_share:
        return out.value, out.terminal_share, "terminal value above 75% of the whole"
    return out.value, out.terminal_share, None


# ── the scenario menu (Run 2 Task 30; Mastermind spec §10.9, rulings R-G2 and R-G3) ────────────

Letter = Literal["A", "B", "C", "D", "E"]
# The five scenarios, bear to bull: each growth, margin and ROTE driver sits at this percentile of
# its bound, the discount rate at one minus it (R-G2).
PCTL: dict[str, float] = {"A": 0.10, "B": 0.30, "C": 0.50, "D": 0.70, "E": 0.90}
_TERMINAL_P: dict[str, float] = {"A": 0.0, "B": 0.0, "C": 0.5, "D": 1.0, "E": 1.0}


@dataclass(frozen=True, slots=True)
class MenuItem:
    """One scenario: its drivers (every one a quantile of a filed-history bound) and Python's
    value for them. ``value`` is None, with ``dropped`` saying why, for a scenario Python's
    validators refuse; it stays on the menu so the record shows it."""

    letter: Letter
    drivers: Drivers
    value: float | None
    dropped: str | None = None


@dataclass(frozen=True, slots=True)
class Menu:
    """One list's menu: items A-E, and Python's own fair value, which is what X ("no view") means.
    X is not an item."""

    list_name: str
    items: tuple[MenuItem, ...]
    python_fair_value: float | None


def quantile(r: Range, p: float) -> float:
    """Linear inside the range: ``lo + p x (hi - lo)`` (R-G2)."""
    return r.lo + p * (r.hi - r.lo)


def _scenario_drivers(bounds: DriverBounds, letter: str) -> Drivers:
    p = PCTL[letter]
    terminal = quantile(bounds.terminal, _TERMINAL_P[letter])
    discount = quantile(bounds.discount, 1.0 - p)
    if bounds.method == "ptbv":
        assert bounds.rote is not None
        return Drivers(rote=quantile(bounds.rote, p), terminal=terminal, discount=discount)
    assert bounds.growth is not None and bounds.margin is not None
    return Drivers(
        growth=quantile(bounds.growth, p),
        terminal=terminal,
        discount=discount,
        margin=quantile(bounds.margin, p),
    )


def build_menu(card: ValueScorecard, list_name: str, rules: ValueRulesCfg) -> Menu | None:
    """The five-scenario menu for one list, built only from the scorecard and the rules; None when
    ``bounds_for`` has no history for the list or Python has no fair value (then X, which has no
    baseline either, is the only answer)."""
    ev = card.lists.get(list_name)
    python_fv = ev.fair_value if ev is not None else None
    bounds = bounds_for(card, list_name, rules)
    if bounds is None or python_fv is None:
        return None
    items: list[MenuItem] = []
    for letter in ("A", "B", "C", "D", "E"):
        drivers = _scenario_drivers(bounds, letter)
        value, _share, unreliable = _drivers_value(card, bounds, drivers, rules)
        items.append(
            MenuItem(
                letter=letter,
                drivers=drivers,
                value=None if unreliable is not None else value,
                dropped=unreliable,
            )
        )
    return Menu(list_name=list_name, items=tuple(items), python_fair_value=python_fv)


def menu_fair_value(
    card: ValueScorecard,
    list_name: str,
    letter: str,
    rules: ValueRulesCfg,
    *,
    menu: Menu | None = None,
) -> ClaudeValue:
    """The effective fair value for the scenario *letter* names, on *card*: that scenario's value,
    computed by Python (the menu is rebuilt from the card, so the value moves with the filed
    inputs). X, or any letter that is not a scenario (A-E), names none: its value is Python's own
    baseline, so no number of Claude's moves and its verdict is bounded by Python's gates on it
    (O-G2). *menu* is the card's menu when the caller already built it."""
    ev = card.lists.get(list_name)
    python_fv = ev.fair_value if ev is not None else None
    if letter not in PCTL:  # X, or a letter the menu does not have
        return ClaudeValue(python_fv, python_fair_value=python_fv, letter=letter)
    built = menu if menu is not None else build_menu(card, list_name, rules)
    if built is None:
        return ClaudeValue(
            None, python_fair_value=python_fv, unreliable="no menu for this list", letter=letter
        )
    item = next(i for i in built.items if i.letter == letter)
    return ClaudeValue(
        item.value,
        python_fair_value=built.python_fair_value,
        unreliable=item.dropped,
        drivers=item.drivers,
        letter=letter,
    )


def menu_view(menu: Menu) -> MenuView:
    """The menu as plain data for the analyst's prompt (``src/value_ai/`` never imports this
    package): each item's letter, Python's value and its drivers by name, and the baseline X
    stands for."""
    return MenuView(
        list_name=menu.list_name,
        items=[
            MenuItemView(
                letter=i.letter,
                value=i.value,
                drivers={k: v for k, v in i.drivers.model_dump().items() if v is not None},
            )
            for i in menu.items
        ],
        python_fair_value=menu.python_fair_value,
    )
