"""Claude's fair value, computed by Python (spec §8.2). Pure: no I/O.

Claude never returns a fair value. It returns **drivers** (growth, terminal growth, discount
rate, normalised FCF margin; sustainable ROTE for banks and insurers), each held to a bound
Python derives from the company's own filed history. Python clamps every driver into its bound
(recording the clamp), runs the arithmetic, drops the result as ``unreliable`` when the terminal
value is more than 75% of the whole (the validator of spec §6.5), and caps it at
``clamp_multiple`` (1.5) x Python's own fair value for the list. The capped value is the one
that is used; the uncapped one is kept for the operator to read. Where Python has no fair value,
Claude's cannot be used either.

Run 2 Track V (Mastermind spec §10.9) moves the value verdict from drivers to a **menu**: Python
builds five scenarios per list, each driver at a fixed quantile of the same filed-history bound
(``build_menu``), computes each one's value with the same arithmetic, and Claude chooses a letter,
never a number (Tasks 31-32 wire the letter in and retire the drivers path above).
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
    """One list's Claude fair value. ``fair_value`` is the usable (capped) number, None when
    the drivers were unusable (``unreliable`` says why)."""

    fair_value: float | None
    uncapped: float | None = None
    python_fair_value: float | None = None
    clamp_bound: bool = False  # the 1.5x cap set the value (the breaker counts these)
    unreliable: str | None = None
    clamps: list[str] = field(default_factory=list)  # each driver moved into its bound
    drivers: Drivers = field(default_factory=Drivers)  # after clamping
    terminal_share: float | None = None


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


def clamp_drivers(drivers: Drivers, bounds: DriverBounds) -> tuple[Drivers | None, list[str]]:
    """Each driver the method needs, moved into its bound; None when one is missing (a
    malformed driver set means no Claude fair value, never a guess)."""
    names = (
        ("rote", "terminal", "discount")
        if bounds.method == "ptbv"
        else ("growth", "terminal", "discount", "margin")
    )
    out: dict[str, float] = {}
    clamps: list[str] = []
    for name in names:
        value = getattr(drivers, name)
        bound: Range | None = getattr(bounds, name)
        if value is None or bound is None:
            return None, clamps
        kept = min(max(value, bound.lo), bound.hi)
        if kept != value:
            clamps.append(f"{name} {value:.4f} -> {kept:.4f}")
        out[name] = kept
    return Drivers(**out), clamps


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


def claude_fair_value(
    card: ValueScorecard, list_name: str, drivers: Drivers, rules: ValueRulesCfg
) -> ClaudeValue:
    """Spec §8.2: bound, compute, validate and clamp. Lowering is never capped."""
    ev = card.lists.get(list_name)
    python_fv = ev.fair_value if ev is not None else None
    if python_fv is None:
        return ClaudeValue(None, unreliable="Python has no fair value for this list")
    bounds = bounds_for(card, list_name, rules)
    if bounds is None:
        return ClaudeValue(None, python_fair_value=python_fv, unreliable="no history to bound")
    kept, clamps = clamp_drivers(drivers, bounds)
    if kept is None:
        return ClaudeValue(None, python_fair_value=python_fv, unreliable="a driver is missing")
    uncapped, terminal_share, unreliable = _drivers_value(card, bounds, kept, rules)
    if unreliable is not None:
        return ClaudeValue(
            None,
            uncapped=uncapped,
            python_fair_value=python_fv,
            unreliable=unreliable,
            clamps=clamps,
            drivers=kept,
            terminal_share=terminal_share,
        )
    assert uncapped is not None
    cap = rules.claude.clamp_multiple * python_fv
    return ClaudeValue(
        fair_value=min(uncapped, cap),
        uncapped=uncapped,
        python_fair_value=python_fv,
        clamp_bound=uncapped > cap,
        clamps=clamps,
        drivers=kept,
        terminal_share=terminal_share,
    )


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
