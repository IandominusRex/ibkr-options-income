"""The expiry and the strikes the community scan reads (W-14 U-3): the standard monthly inside the
wheel's window when there is one, and the tightest-spread of the three strikes nearest the target
delta. Pure functions and a fake chain: no network."""

from __future__ import annotations

from datetime import date

from src.analytics.black_scholes import bs_price
from src.community import metrics
from src.community.schemas import TickerFacts
from src.data.protocols import OptionRow

TODAY = date(2026, 12, 1)  # Tuesday
# December 2026: Fridays 4, 11, 18 (the third), 25.
WEEKLY_11, MONTHLY_18, WEEKLY_25 = date(2026, 12, 11), date(2026, 12, 18), date(2026, 12, 25)


def test_the_monthly_is_chosen_inside_the_window() -> None:
    # the 11th is 10 days out, the 18th (the third Friday) 17, the 25th 24; 21 is the target
    expiries = [WEEKLY_11, MONTHLY_18, WEEKLY_25]
    assert metrics._pick_expiry(expiries, TODAY, 7, 28) == MONTHLY_18
    # the 25th is nearer 21 days than the 11th, yet the monthly still wins
    assert metrics._pick_expiry([WEEKLY_11, WEEKLY_25, MONTHLY_18], TODAY, 7, 28) == MONTHLY_18


def test_a_weekly_is_used_when_no_monthly_fits() -> None:
    assert metrics._pick_expiry([WEEKLY_11, WEEKLY_25], TODAY, 7, 28) == WEEKLY_25
    # a monthly outside the window is not taken
    assert metrics._pick_expiry([WEEKLY_11, MONTHLY_18], TODAY, 7, 12) == WEEKLY_11
    # a third Friday that is missing (a holiday Thursday) falls back to today's choice
    assert metrics._pick_expiry([date(2026, 12, 17), WEEKLY_25], TODAY, 7, 28) == WEEKLY_25
    assert metrics._pick_expiry([], TODAY, 7, 28) is None


class _Chain:
    def __init__(self, rows: list[OptionRow]) -> None:
        self._rows = rows

    def expirations(self, symbol: str) -> list[date]:
        return [MONTHLY_18]

    def puts(self, symbol: str, expiry: date) -> list[OptionRow]:
        return self._rows


def _row(strike: float, spread: float) -> OptionRow:
    mid = bs_price(100.0, strike, 17, 0.40, "P") or 0.0
    return OptionRow(
        strike=strike,
        bid=mid * (1 - spread),
        ask=mid * (1 + spread),
        open_interest=900,
        volume=50,
    )


def test_the_best_of_three_strikes_is_reported() -> None:
    # 100 is the price; 85 is too far out, and of the three nearest delta 0.275 only 95 is tight
    rows = [_row(85, 0.01), _row(90, 0.20), _row(92.5, 0.15), _row(95, 0.02), _row(97.5, 0.15)]
    facts = TickerFacts(symbol="QWE", price=100.0)
    metrics._option_facts(
        facts, _Chain(rows), {"delta_min": 0.2, "delta_max": 0.35}, TODAY, market_open=True
    )
    assert facts.expiry == MONTHLY_18
    assert facts.strikes_checked == 3 and facts.best_of_three is True
    assert facts.put_strike == 95  # the tightest spread of the three nearest the target
    assert facts.spread_pct is not None and facts.spread_pct < 5


def test_one_priceable_strike_is_not_best_of_three() -> None:
    facts = TickerFacts(symbol="QWE", price=100.0)
    metrics._option_facts(
        facts, _Chain([_row(92.5, 0.02)]), {"delta_min": 0.2, "delta_max": 0.35}, TODAY, True
    )
    assert facts.strikes_checked == 1 and facts.best_of_three is False
    assert facts.put_strike == 92.5
    assert TickerFacts(symbol="OLD").strikes_checked == 0  # an old row still loads
