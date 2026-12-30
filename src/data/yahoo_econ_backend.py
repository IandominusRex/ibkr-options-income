"""Yahoo's economic calendar (through ``yfinance``): the second source of US economic actuals.

Added 2026-12-30: Nasdaq's calendar, the first source, had refused the program since 2026-12-16 and
every release after it stayed without a figure. This one is keyless and reached through the library
the system already uses for prices.

Yahoo names its events its own way ("Core PCE Price Index MM *") and prints bare numbers, so only
the releases in ``_SERIES`` are read, each under the schedule's own title and in its unit. Two
guards keep the map honest:

* every row asks for ``check_previous``: ``src.news.collectors.actual_row`` uses the figure only
  when the row's previous (or revised) reading is the one the schedule printed;
* Yahoo writes 0 for "not out yet" and the library turns it into a blank, so a true 0.0 reading
  cannot be told from a missing one and stays without an actual.

Never raises."""

from __future__ import annotations

import logging
import math
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from src.data.breaker import get_breaker
from src.data.protocols import EconActualItem, EconActualsProvider

log = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")
_PAGE = 100  # the most rows Yahoo returns at once
_MAX_PAGES = 4
_WARN_EVERY_SECONDS = 3600.0
_warned_at: float | None = None

# Yahoo's event name -> (the schedule's title, the unit the schedule prints)
_SERIES: dict[str, tuple[str, str]] = {
    "cpi mm, sa": ("CPI m/m", "%"),
    "cpi yy, nsa": ("CPI y/y", "%"),
    "core cpi mm, sa": ("Core CPI m/m", "%"),
    "core cpi yy, nsa": ("Core CPI y/y", "%"),
    "ppi final demand mm": ("PPI m/m", "%"),
    "ppi exfood/energy mm": ("Core PPI m/m", "%"),
    "core pce price index mm": ("Core PCE Price Index m/m", "%"),
    "retail sales mm": ("Retail Sales m/m", "%"),
    "retail sales ex-autos mm": ("Core Retail Sales m/m", "%"),
    "non-farm payrolls": ("Non-Farm Employment Change", "K"),
    "unemployment rate": ("Unemployment Rate", "%"),
    "average earnings mm": ("Average Hourly Earnings m/m", "%"),
    "initial jobless clm": ("Unemployment Claims", "K"),
    "ism manufacturing pmi": ("ISM Manufacturing PMI", ""),
    "ism n-mfg pmi": ("ISM Services PMI", ""),
    "philly fed business indx": ("Philly Fed Manufacturing Index", ""),
    "consumer confidence": ("CB Consumer Confidence", ""),
    "u mich sentiment prelim": ("Prelim UoM Consumer Sentiment", ""),
    "u mich sentiment final": ("Revised UoM Consumer Sentiment", ""),
    "u mich 1yr inf prelim": ("Prelim UoM Inflation Expectations", "%"),
    "u mich 1yr inf final": ("Revised UoM Inflation Expectations", "%"),
    "gdp advance": ("Advance GDP q/q", "%"),
    "gdp prelim": ("Prelim GDP q/q", "%"),
    "gdp final": ("Final GDP q/q", "%"),
}


def _fetch_day(day: date) -> pd.DataFrame:
    """Every event Yahoo lists for *day* (the one network touch point)."""
    import yfinance as yf

    calendar = yf.Calendars(start=day.isoformat(), end=(day + timedelta(days=1)).isoformat())
    pages: list[pd.DataFrame] = []
    for n in range(_MAX_PAGES):
        page = calendar.get_economic_events_calendar(limit=_PAGE, offset=n * _PAGE)
        if page is None or page.empty:
            break
        pages.append(page)
        if len(page) < _PAGE:
            break
    return pd.concat(pages) if pages else pd.DataFrame()


def _text(value: object, unit: str) -> str | None:
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return f"{x:.0f}K" if unit == "K" else f"{x:g}{unit}"


def _series(event: object) -> tuple[str, str] | None:
    return _SERIES.get(" ".join(str(event).replace("*", " ").lower().split()))


def parse_yahoo_econ(frame: pd.DataFrame, et_day: date) -> list[EconActualItem]:
    out: list[EconActualItem] = []
    for event, row in frame.iterrows():
        series = _series(event)
        at = row.get("Event Time")
        if row.get("Region") != "US" or series is None or not isinstance(at, datetime):
            continue
        if pd.isna(at) or at.tzinfo is None:
            continue
        et = at.astimezone(_ET)
        if et.date() != et_day:
            continue
        title, unit = series
        out.append(
            EconActualItem(
                title=title,
                et_day=et_day,
                et_time=f"{et:%H:%M}",
                actual=_text(row.get("Actual"), unit),
                consensus=_text(row.get("Expected"), unit),
                previous=_text(row.get("Last"), unit),
                revised=_text(row.get("Revised"), unit),
                check_previous=True,
            )
        )
    return out


def _warn(day: date, why: str) -> None:
    """A WARNING at most once an hour, DEBUG between."""
    global _warned_at
    now = time.monotonic()
    if _warned_at is not None and now - _warned_at < _WARN_EVERY_SECONDS:
        log.debug("yahoo economic calendar: %s %s", day, why)
        return
    _warned_at = now
    log.warning("yahoo economic calendar: no data for %s: %s", day, why)


class YahooEconActualsProvider:
    def actuals(self, et_day: date) -> list[EconActualItem]:
        breaker = get_breaker("yahoo_econ")
        if not breaker.allow():
            return []
        try:
            rows = parse_yahoo_econ(_fetch_day(et_day), et_day)
        except Exception as exc:  # noqa: BLE001
            _warn(et_day, f"the request failed ({exc})")
            breaker.record_failure()
            return []
        breaker.record_success()
        return rows


class FirstAnswer:
    """The first source's rows, or the second's for a day on which the first gave none."""

    def __init__(self, first: EconActualsProvider, second: EconActualsProvider) -> None:
        self._first, self._second = first, second

    def actuals(self, et_day: date) -> list[EconActualItem]:
        return self._first.actuals(et_day) or self._second.actuals(et_day)
