"""The fixed valuation rule for one short option, per contract (Mastermind spec §11.3; Mastermind
B1 Task 18). Moved out of ``sizing_counterfactual._rules_mark`` so the sizing record and the
decision-episode record value a short the same way. Pure: closes in, dollars out.

* ``expiry_value``: premium less intrinsic value at the expiry close (the sensitivity).
* ``rules_value``: walk the daily closes from the action day, price the option each day with
  Black-Scholes at the entry IV, and exit at the system's profit-take line or, for a leveraged
  ETF, its loss line; with no exit, the expiry value (the primary).
* ``risk_unit_days``: ``engine.capital.risk_units`` of one contract times the days it is held
  under the rules path (at least 1).
"""

from __future__ import annotations

from datetime import date

from src.analytics.black_scholes import bs_price
from src.engine.capital import risk_units

OPTION_MULTIPLIER = 100


def intrinsic(strike: float, right: str, spot: float) -> float:
    return max(strike - spot, 0.0) if right == "P" else max(spot - strike, 0.0)


def expiry_close(closes: dict[date, float], expiry: date) -> float | None:
    """The close an option expiring *expiry* settles against: the bar on the expiry, else the last
    bar before it only when a later bar proves the market was shut (a holiday); else None."""
    if expiry in closes:
        return closes[expiry]
    earlier = [d for d in closes if d < expiry]
    later = [d for d in closes if d > expiry]
    if earlier and later:
        return closes[max(earlier)]
    return None


def expiry_value(
    premium: float, strike: float, right: str, expiry: date, closes: dict[date, float]
) -> float | None:
    close = expiry_close(closes, expiry)
    if close is None:
        return None
    return (premium - intrinsic(strike, right, close)) * OPTION_MULTIPLIER


def rules_value(
    premium: float,
    strike: float,
    right: str,
    action_day: date,
    expiry: date,
    entry_iv_pct: float | None,
    closes: dict[date, float],
    *,
    profit_pct: float,
    loss_multiple: float,
) -> tuple[float, date] | None:
    """``(value per contract, exit day)``, or None without an entry IV or a settled expiry."""
    exp_value = expiry_value(premium, strike, right, expiry, closes)
    if exp_value is None or not entry_iv_pct or entry_iv_pct <= 0:
        return None
    iv = entry_iv_pct / 100.0
    for day in sorted(d for d in closes if action_day <= d <= expiry):
        spot = closes[day]
        dte = (expiry - day).days
        price = (
            bs_price(spot, strike, dte, iv, right) if dte > 0 else intrinsic(strike, right, spot)
        )
        if price is None:
            continue
        if price <= (1 - profit_pct / 100.0) * premium:
            return (premium - price) * OPTION_MULTIPLIER, day
        if loss_multiple > 0 and price >= loss_multiple * premium:
            return (premium - price) * OPTION_MULTIPLIER, day
    return exp_value, expiry


def risk_unit_days(
    strike: float, entry_iv_pct: float | None, action_day: date, expiry: date, exit_day: date
) -> float:
    """One contract's risk units (collateral x IV x sqrt(DTE/365)) times the days held; 0 when IV
    is unknown (the episode then carries no risk-unit-days and the report says so)."""
    ru = risk_units(strike * OPTION_MULTIPLIER, entry_iv_pct, (expiry - action_day).days)
    return 0.0 if ru is None else ru * max((exit_day - action_day).days, 1)
