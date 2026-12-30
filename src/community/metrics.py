"""What Python measures about one name: price and how hard it moves, size, how much trades, next
earnings, and the cash-secured put the wheel would look at (its spread, open interest, implied
against realised volatility, and the cash one contract ties up).

Data comes from the ``src/data`` providers only, so nothing is written to the trading database
(the analytics layer's price and fundamentals stores do write there, and are not used). Anything
that cannot be measured stays None with a note; nothing here guesses a quote.
"""

from __future__ import annotations

import logging
import math
import queue
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from src.analytics.black_scholes import bs_delta, implied_vol
from src.community.schemas import TickerFacts
from src.data.protocols import (
    FundamentalsProvider,
    ListedSecurity,
    OptionChainProvider,
    OptionRow,
    PriceProvider,
)

log = logging.getLogger(__name__)

_TARGET_DTE = 21
_STRIKES_CHECKED = 3  # out-of-the-money puts nearest the target delta that are compared
_ATM_REACH = 0.1  # the quote nearest the price must be this close, or the chain is too patchy
_LEVERAGED_NAME = re.compile(
    r"\bultra(?:pro|short)\b|\bultra\b(?![\s-]*short)|\b-?[1-9](?:\.\d+)?x\b|\binverse\b"
    r"|\bdaily\b.*\b(?:bull|bear)\b|\bproshares short\b",
    re.I,
)
_OPTION_INCOME_NAME = re.compile(
    r"yieldmax|option income|premium income|buy-?write|covered call|0dte", re.I
)


class _Worker:
    """One daemon thread that runs lookups in turn. yfinance keeps a small database open per thread,
    so a thread per lookup left about two files open each and a long run passed macOS's 256."""

    def __init__(self) -> None:
        self.jobs: queue.SimpleQueue[tuple[Callable[[], Any], queue.SimpleQueue[Any]]] = (
            queue.SimpleQueue()
        )
        threading.Thread(target=self._run, daemon=True, name="community-lookup").start()

    def _run(self) -> None:
        while True:
            fn, answer = self.jobs.get()
            try:
                answer.put((fn(), None))
            except BaseException as exc:  # noqa: BLE001 - handed back to the caller
                answer.put((None, exc))


_worker: _Worker | None = None


def with_timeout[T](fn: Callable[[], T], seconds: float, *, what: str) -> T | None:
    """Run *fn* on the lookup thread and give up after *seconds*: log ``community: <what> timed out``
    and return None (the caller reads that as unmeasured). An exception *fn* raises is raised here.
    No signal is used; a lookup that never returns leaves its thread behind, which cannot keep the
    process alive, and the next lookup starts a new one. The run is one thread, so lookups never
    overlap; each has its own answer queue, so a late answer reaches nobody."""
    global _worker
    if _worker is None:
        _worker = _Worker()
    answer: queue.SimpleQueue[Any] = queue.SimpleQueue()
    _worker.jobs.put((fn, answer))
    try:
        value, error = answer.get(timeout=seconds)
    except queue.Empty:
        _worker = None  # it may never come back: leave it to its lookup
        log.warning("community: %s timed out", what)
        return None
    if error is not None:
        raise error
    return value


@dataclass(frozen=True, slots=True)
class Providers:
    prices: PriceProvider
    fundamentals: FundamentalsProvider
    chains: OptionChainProvider


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


_YEAR = 252  # sessions
_MIN_YEAR_BARS = 200  # fewer than this and the 1-year figures are unmeasured


def year_facts(facts: TickerFacts, closes: pd.Series, move_day_pct: float) -> None:
    """The rubric's 1-year figures from daily closes: annualised vol of the log returns, the worst
    fall from a running high, and the days whose absolute log return passed ``move_day_pct``."""
    year = closes.tail(_YEAR + 1)
    if len(year) < _MIN_YEAR_BARS:
        facts.notes.append("under a year of price history, so the 1-year figures were not measured")
        return
    log_returns = (year / year.shift(1)).dropna().apply(math.log)
    facts.vol_1y_pct = float(log_returns.std() * math.sqrt(_YEAR) * 100)
    facts.worst_fall_1y_pct = float(((1 - year / year.cummax()) * 100).max())
    facts.move_days_1y = float((log_returns.abs() * 100 > move_day_pct).sum())


def price_facts(
    facts: TickerFacts, bars: pd.DataFrame, window: int, move_day_pct: float = 8.0
) -> None:
    """What daily bars alone say: price, swings, distance below the high, money traded."""
    if bars is None or bars.empty or "Close" not in bars:
        facts.notes.append("no price history")
        return
    bars = bars[bars["Close"].notna() & (bars["Close"] > 0)]
    if bars.empty:
        facts.notes.append("no price history")
        return
    closes = bars["Close"].astype(float)
    facts.price = float(closes.iloc[-1])
    facts.below_high_pct = float((1 - facts.price / closes.tail(252).max()) * 100)
    year_facts(facts, closes, move_day_pct)
    moves = closes.pct_change().dropna()
    if not moves.empty:
        facts.max_daily_move_pct = float(moves.tail(60).abs().max() * 100)
    if len(closes) > window:
        log_returns = (closes / closes.shift(1)).dropna().apply(math.log)
        facts.realized_vol_pct = float(log_returns.tail(window).std() * math.sqrt(252) * 100)
    else:
        facts.notes.append("too little price history for volatility")
    if "Volume" in bars:
        traded = (closes * bars["Volume"].astype(float)).tail(20).dropna()
        if not traded.empty:
            facts.dollar_volume = float(traded.mean())


def _next_earnings(calendar: Mapping[str, Any], today: date) -> date | None:
    try:
        for when in calendar.get("Earnings Date") or []:
            day = when.date() if hasattr(when, "date") else when
            if isinstance(day, date) and day >= today:
                return day
    except (TypeError, AttributeError):
        return None
    return None


def _mid(row: OptionRow) -> float | None:
    if row.bid is None or row.ask is None or row.ask < row.bid:
        return None
    return (row.bid + row.ask) / 2


def _is_monthly(day: date) -> bool:
    """The standard monthly: the third Friday. (When the exchange is shut that Friday it expires
    the Thursday; that expiry is not recognised here and falls back to the nearest to 21 days.)"""
    return day.weekday() == 4 and 15 <= day.day <= 21


def _pick_expiry(expiries: list[date], today: date, low: int, high: int) -> date | None:
    """The standard monthly inside the DTE window if there is one (its quotes are the deepest),
    else the expiry nearest 21 days inside it, else the first one past the window's start."""
    ahead = [e for e in expiries if (e - today).days >= low]
    inside = [e for e in ahead if (e - today).days <= high]
    monthly = [e for e in inside if _is_monthly(e)]
    if monthly:
        return min(monthly, key=lambda e: abs((e - today).days - _TARGET_DTE))
    if inside:
        return min(inside, key=lambda e: abs((e - today).days - _TARGET_DTE))
    return min(ahead, default=None)


def _option_facts(
    facts: TickerFacts,
    chains: OptionChainProvider,
    put_rules: Mapping[str, Any],
    today: date,
    market_open: bool,
    timeout_seconds: float = 30.0,
) -> None:
    expiries = with_timeout(
        lambda: chains.expirations(facts.symbol), timeout_seconds, what=f"{facts.symbol} options"
    )
    if expiries is None:  # not read: unknown, never "no options"
        facts.notes.append("the option list could not be read")
        return
    facts.has_options = bool(expiries)
    price = facts.price
    if not expiries or price is None:
        return
    low = int(put_rules.get("dte_min", 7))
    high = int(put_rules.get("dte_max", 28))
    expiry = _pick_expiry(expiries, today, low, high)
    if expiry is None:
        facts.notes.append("no option expiry in the wheel's window")
        return
    facts.expiry = expiry
    facts.dte = dte = (expiry - today).days
    if not market_open:  # after hours the free quotes are stale or partial
        facts.notes.append("the US market was closed or just open, so option prices were not read")
        return
    rows = with_timeout(
        lambda: chains.puts(facts.symbol, expiry),
        timeout_seconds,
        what=f"{facts.symbol} option quotes",
    )
    quoted = [(r, m) for r in rows or [] if (m := _mid(r)) is not None]
    if not quoted:
        facts.notes.append("no live option quotes were posted")
        return
    atm, atm_mid = min(quoted, key=lambda q: abs(q[0].strike - price))
    if abs(atm.strike / price - 1) > _ATM_REACH:
        facts.notes.append("the option quotes were too patchy to use")
        return
    atm_iv = implied_vol(atm_mid, price, atm.strike, dte, "P")
    if atm_iv is not None:
        facts.iv_pct = atm_iv * 100
    target = (float(put_rules.get("delta_min", 0.2)) + float(put_rules.get("delta_max", 0.35))) / 2
    priced: list[tuple[float, OptionRow, float, float]] = []
    for row, mid in quoted:
        if row.strike >= price:
            continue
        iv = implied_vol(mid, price, row.strike, dte, "P") or atm_iv
        delta = bs_delta(price, row.strike, dte, iv, "P") if iv else None
        if delta is None:
            continue
        priced.append((abs(abs(delta) - target), row, delta, mid))
    if not priced:
        facts.notes.append("no out-of-the-money put could be priced")
        return
    # the three strikes nearest the target delta; the tightest spread of them is the one reported
    nearest = sorted(priced, key=lambda p: p[0])[:_STRIKES_CHECKED]
    lo, hi = float(put_rules.get("delta_min", 0.2)), float(put_rules.get("delta_max", 0.35))
    # a strike outside the wheel's delta band is not the put the wheel would look at: it is kept
    # only when none of the three is inside the band
    in_band = [p for p in nearest if lo <= abs(p[2]) <= hi]
    _, row, delta, mid = min(
        in_band or nearest,
        key=lambda p: (((p[1].ask or 0) - (p[1].bid or 0)) / p[3] if p[3] > 0 else math.inf, p[0]),
    )
    facts.strikes_checked = len(nearest)
    facts.best_of_three = len(nearest) > 1
    facts.put_strike = row.strike
    facts.put_delta = delta
    facts.spread_pct = ((row.ask or 0) - (row.bid or 0)) / mid * 100 if mid > 0 else None
    facts.open_interest = row.open_interest
    facts.option_volume = row.volume


def build_facts(
    security: ListedSecurity,
    *,
    providers: Providers,
    risk: Mapping[str, Any],
    leveraged_etfs: set[str],
    nlv: float | None,
    today: date,
    market_open: bool,
    timeout_seconds: float = 30.0,
    move_day_pct: float = 8.0,
    with_options: bool = True,
) -> TickerFacts:
    """Never raises: a failed or hung lookup leaves its figures None with a note."""
    symbol = security.symbol

    def read[T](fn: Callable[[], T], what: str) -> T | None:
        return with_timeout(fn, timeout_seconds, what=f"{symbol} {what}")

    facts = TickerFacts(symbol=symbol, name=security.name.split(" - ")[0], is_etf=security.is_etf)
    try:
        window = int((risk.get("iv") or {}).get("realized_vol_window", 20))
        bars = read(lambda: providers.prices.get_ohlcv(symbol, lookback_days=365), "prices")
        price_facts(facts, bars, window, move_day_pct)
        if market_open and facts.price is not None:  # price the put off the live quote
            facts.price = read(lambda: providers.prices.get_last_price(symbol), "last price") or (
                facts.price
            )
        info = read(lambda: providers.fundamentals.get_info(symbol), "company facts") or {}
        facts.name = str(info.get("longName") or facts.name)[:80]
        facts.sector = info.get("sector")
        facts.industry = info.get("industry")
        facts.category = info.get("category")
        facts.market_cap = _number(info.get("marketCap"))
        facts.ocf_ttm = _number(info.get("operatingCashflow"))
        facts.fcf_ttm = _number(info.get("freeCashflow"))
        category = str(facts.category or "").lower()
        names = f"{security.name} {facts.name}"
        facts.leveraged = symbol in leveraged_etfs or (
            security.is_etf
            and bool(
                _LEVERAGED_NAME.search(names) or "leveraged" in category or "inverse" in category
            )
        )
        facts.option_income_fund = security.is_etf and bool(_OPTION_INCOME_NAME.search(names))
        if not security.is_etf:
            facts.next_earnings = _next_earnings(
                read(lambda: providers.fundamentals.get_calendar(symbol), "calendar") or {}, today
            )
            if facts.next_earnings is not None:
                facts.days_to_earnings = (facts.next_earnings - today).days
        put_rules = risk.get("cash_secured_put") or {}
        if with_options:
            _option_facts(facts, providers.chains, put_rules, today, market_open, timeout_seconds)
    except Exception:  # noqa: BLE001 - one bad name never ends the run
        log.warning("community: facts for %s failed", symbol, exc_info=True)
        facts.notes.append("market data could not be read")

    if facts.price is not None:
        facts.collateral_usd = (facts.put_strike or facts.price) * 100
        if facts.put_strike is None:
            facts.notes.append("cash needed for one put estimated at today's share price")
        if nlv:
            facts.collateral_pct = facts.collateral_usd / nlv * 100
            if facts.iv_pct is not None and facts.dte:
                facts.risk_units_pct = (
                    facts.collateral_pct * facts.iv_pct / 100 * math.sqrt(facts.dte / 365)
                )
    if facts.iv_pct is not None and facts.realized_vol_pct:
        facts.iv_rv = facts.iv_pct / facts.realized_vol_pct
    return facts
