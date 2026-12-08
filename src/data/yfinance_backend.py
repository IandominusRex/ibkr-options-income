"""The active data backend: yfinance.

Each method wraps the exact yfinance call the analytics layer used to make directly
(``yf.Ticker(symbol).info``, ``yf.Ticker(symbol).history(period=...)``,
``yf.Ticker(symbol).news``, ``yf.Ticker(symbol).fast_info["lastPrice"]``). **No behaviour
change** — the wrapper is the existing code in a class. Swapping to FMP/Polygon is a
config change (``config/settings.yaml → data.*``), not a rewrite of every analytics module.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd
import yfinance as yf

from src.data.breaker import get_breaker
from src.data.protocols import OptionRow

log = logging.getLogger(__name__)


def _period_for_lookback(lookback_days: int) -> str:
    """Smallest yfinance period that covers *lookback_days* calendar days.

    The <=365 buckets mirror the previous ``price_data._period_for_gap`` mapping, which no
    caller has ever exceeded, so the wrapped fetch requests exactly the same yfinance period
    the old direct call did. The >365 buckets exist for ``BulkPriceProvider`` (Task 4.1),
    whose documented default is ``lookback_days=400`` — without them, every request past a
    year silently fell back to yfinance's "1y" period and never actually delivered the
    requested lookback.
    """
    if lookback_days <= 5:
        return "5d"
    if lookback_days <= 25:
        return "1mo"
    if lookback_days <= 80:
        return "3mo"
    if lookback_days <= 170:
        return "6mo"
    if lookback_days <= 365:
        return "1y"
    if lookback_days <= 730:
        return "2y"
    if lookback_days <= 1830:
        return "5y"
    if lookback_days <= 3660:
        return "10y"  # the value book's Stage 1b backtest (scripts/value_backtest.py)
    return "max"  # scripts/les_replay.py: daily closes from 1999


class YFinancePriceProvider:
    """``PriceProvider`` backed by yfinance's ``Ticker.history`` and ``fast_info``."""

    def get_ohlcv(self, symbol: str, lookback_days: int = 365) -> pd.DataFrame:
        """Daily OHLCV history for *symbol*.

        Returns yfinance's ``Ticker(symbol).history(period=...)`` frame (ascending, today's
        forming bar included). Callers that want only settled bars exclude today themselves
        (``price_data`` does this before persisting). Empty DataFrame on failure.
        """
        breaker = get_breaker("yfinance_prices")
        if not breaker.allow():
            return pd.DataFrame()
        try:
            period = _period_for_lookback(lookback_days)
            df = yf.Ticker(symbol).history(period=period)
        except Exception:
            log.warning("yfinance_backend: history failed for %s", symbol, exc_info=True)
            breaker.record_failure()
            return pd.DataFrame()
        if df is None:
            breaker.record_failure()
            return pd.DataFrame()
        breaker.record_success()
        return df

    def get_last_price(self, symbol: str) -> float | None:
        """Cheap live quote via yfinance ``fast_info`` — NOT cached, stays current."""
        breaker = get_breaker("yfinance_prices")
        if not breaker.allow():
            return None
        try:
            last = yf.Ticker(symbol).fast_info["lastPrice"]
            if last is None:
                breaker.record_success()
                return None
            breaker.record_success()
            return float(last)
        except Exception:
            breaker.record_failure()
            return None


class YFinanceFundamentalsProvider:
    """``FundamentalsProvider`` backed by yfinance's ``Ticker.info`` and ``Ticker.calendar``."""

    def get_info(self, symbol: str) -> dict:
        """``yf.Ticker(symbol).info`` (or empty dict on failure). Never raises."""
        try:
            return yf.Ticker(symbol).info or {}
        except Exception:
            return {}

    def get_calendar(self, symbol: str) -> dict:
        """``yf.Ticker(symbol).calendar`` (or empty dict on failure). Never raises."""
        try:
            cal = yf.Ticker(symbol).calendar
            return cal or {}
        except Exception:
            return {}


def _count(value: Any) -> int | None:
    return None if value is None or pd.isna(value) else int(value)


def _quote(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return number if number > 0 else None


class YFinanceOptionChainProvider:
    """``OptionChainProvider`` backed by yfinance's ``Ticker.options`` / ``option_chain``.

    Yahoo's quotes are live only while the US options market is open; outside it bid and ask read 0
    (returned here as None). Research and the community scan only: the trading path reads IBKR.
    """

    def __init__(self) -> None:
        self._last: tuple[str, Any] | None = None

    def _ticker(self, symbol: str) -> Any:
        """One object per name, so its expiry list is not downloaded again for the puts."""
        if self._last is None or self._last[0] != symbol:
            self._last = (symbol, yf.Ticker(symbol))
        return self._last[1]

    def expirations(self, symbol: str) -> list[date] | None:
        breaker = get_breaker("yfinance_options")
        if not breaker.allow():
            return None
        try:
            raw = self._ticker(symbol).options or ()
        except Exception:
            breaker.record_failure()
            return None
        breaker.record_success()
        out = []
        for text in raw:
            try:
                out.append(date.fromisoformat(text))
            except ValueError:
                continue
        return out

    def puts(self, symbol: str, expiry: date) -> list[OptionRow]:
        breaker = get_breaker("yfinance_options")
        if not breaker.allow():
            return []
        try:
            frame = self._ticker(symbol).option_chain(expiry.isoformat()).puts
            rows = [
                OptionRow(
                    strike=float(row["strike"]),
                    bid=_quote(row.get("bid")),
                    ask=_quote(row.get("ask")),
                    volume=_count(row.get("volume")),
                    open_interest=_count(row.get("openInterest")),
                )
                for _, row in frame.iterrows()
            ]
        except Exception:
            breaker.record_failure()
            return []
        breaker.record_success()
        return rows


class YFinanceBulkPriceProvider:
    """``BulkPriceProvider`` backed by yfinance's ``Ticker.history``.

    The cold tier's only backend: the 4.1 licence gate ruled stooq out (see
    ``docs/web/data-sources.md``). Wraps the existing :class:`YFinancePriceProvider` so
    the :class:`BulkPriceProvider` Protocol is satisfied; a future bulk source is a
    config change (``data.bulk_price_provider``), not a rewrite.
    """

    def __init__(self, *, provider: YFinancePriceProvider | None = None) -> None:
        self._provider = provider or YFinancePriceProvider()

    def get_daily_bars(self, symbol: str, lookback_days: int = 400) -> pd.DataFrame:
        df = self._provider.get_ohlcv(symbol, lookback_days=lookback_days)
        if df is None or df.empty:
            return pd.DataFrame(
                columns=["Open", "High", "Low", "Close", "Volume"],
                index=pd.DatetimeIndex([], name="Date"),
            )
        # yfinance returns a DatetimeIndex already; ensure the name is set so the
        # shape matches the BulkPriceProvider Protocol's documented contract.
        df.index.name = "Date"
        return df

    def adjusted_closes(
        self, symbols: list[str], period: str
    ) -> dict[str, dict[date, tuple[float, float | None]]]:
        return adjusted_closes(symbols, period)


class YFinanceNewsProvider:
    """``NewsProvider`` backed by yfinance's ``Ticker.news``."""

    def get_headlines(self, symbol: str, limit: int = 50) -> list[dict]:
        """Recent news items for *symbol* (newest first). Empty list on failure.

        yfinance's ``Ticker.news`` already returns newest-first and has no server-side
        ``limit``; *limit* is honoured client-side by truncating the returned list, so the
        shape matches what the existing direct call produced when the caller took all items.
        """
        breaker = get_breaker("yfinance_news")
        if not breaker.allow():
            return []
        try:
            items = yf.Ticker(symbol.upper()).news or []
        except Exception:
            breaker.record_failure()
            return []
        breaker.record_success()
        if limit > 0:
            items = items[:limit]
        return items


class YFinanceEarningsHistory:
    """Past earnings report dates (for the 'last N post-earnings moves' fact, spec §6.1)."""

    def past_report_dates(self, symbol: str, limit: int = 8) -> list[date]:
        try:
            df = yf.Ticker(symbol.upper()).get_earnings_dates(limit=limit + 4)
        except Exception:
            return []
        if df is None or df.empty:
            return []
        today = datetime.now(UTC).date()
        days = sorted({ts.date() for ts in df.index if ts.date() <= today}, reverse=True)
        return days[:limit]


def _download_closes(symbols: list[str], period: str) -> pd.DataFrame:
    """One batched yfinance download of daily bars (the seam tests replace)."""
    return yf.download(
        symbols,
        period=period,
        interval="1d",
        auto_adjust=False,
        progress=False,
        group_by="column",
        threads=True,
    )


def _download_adjusted(symbols: list[str], period: str) -> pd.DataFrame:
    """One batched yfinance download carrying both ``Close`` and ``Adj Close`` (the seam tests
    replace). ``Adj Close`` is what ``auto_adjust=True`` would call ``Close``."""
    return yf.download(
        symbols,
        period=period,
        interval="1d",
        auto_adjust=False,
        progress=False,
        group_by="column",
        threads=True,
    )


def adjusted_closes(
    symbols: list[str], period: str
) -> dict[str, dict[date, tuple[float, float | None]]]:
    """``{symbol: {session date: (adjusted close, unadjusted close)}}`` from one batched download.

    A NaN, non-finite or non-positive value is a missing row. ``{}`` when the breaker is open,
    the download fails or returns nothing. Never raises. The benchmark job's input (Run 2
    foundations Task 12, R-C2).
    """
    if not symbols:
        return {}
    breaker = get_breaker("yfinance_prices")
    if not breaker.allow():
        return {}
    try:
        frame = _download_adjusted(symbols, period)
    except Exception:
        log.warning("yfinance_backend: adjusted closes download failed", exc_info=True)
        breaker.record_failure()
        return {}
    if frame is None or frame.empty:
        breaker.record_failure()
        return {}
    breaker.record_success()
    try:
        adj, raw = frame["Adj Close"], frame["Close"]
    except KeyError:
        return {}
    if isinstance(adj, pd.Series):
        adj, raw = adj.to_frame(symbols[0]), raw.to_frame(symbols[0])
    out: dict[str, dict[date, tuple[float, float | None]]] = {}
    for sym in adj.columns:
        rows: dict[date, tuple[float, float | None]] = {}
        for idx in adj.index:
            a, c = adj.at[idx, sym], raw.at[idx, sym] if sym in raw.columns else float("nan")
            if pd.isna(a) or float(a) <= 0.0 or float(a) == float("inf"):
                continue
            day = idx.date() if hasattr(idx, "date") else idx
            rows[day] = (float(a), float(c) if pd.notna(c) and float(c) > 0.0 else None)
        if rows:
            out[str(sym)] = rows
    return out


def closes(symbols: list[str], days: int = 3) -> dict[date, dict[str, float]]:
    """Daily closes for *symbols* over the last *days* sessions, from one batched download.

    ``{session date: {symbol: close}}``; a NaN, non-finite or non-positive close is a missing close
    (the symbol is absent from that date). Empty dict when the breaker is open, the download fails
    or returns nothing. Never raises. This is the nightly breadth count's input (Task 10a).
    """
    if not symbols:
        return {}
    breaker = get_breaker("yfinance_prices")
    if not breaker.allow():
        return {}
    try:
        frame = _download_closes(symbols, "10d")
    except Exception:
        log.warning("yfinance_backend: closes download failed", exc_info=True)
        breaker.record_failure()
        return {}
    if frame is None or frame.empty:
        breaker.record_failure()
        return {}
    breaker.record_success()
    try:
        close = frame["Close"]
    except KeyError:
        return {}
    if isinstance(close, pd.Series):
        close = close.to_frame(symbols[0])
    out: dict[date, dict[str, float]] = {}
    for idx, row in close.tail(days).iterrows():
        day = idx.date() if hasattr(idx, "date") else idx
        values = {
            str(sym): float(v)
            for sym, v in row.items()
            if pd.notna(v) and float(v) > 0.0 and float(v) != float("inf")
        }
        if values:
            out[day] = values
    return out


def _download_bars(symbols: list[str], period: str) -> pd.DataFrame:
    """Daily bars for the screen's few hundred names, **one request at a time**: the screen shares
    an address with the trading services and must not burst at the source."""
    return yf.download(
        symbols,
        period=period,
        interval="1d",
        auto_adjust=False,
        progress=False,
        group_by="column",
        threads=False,
    )


class YFinanceDailyBarsProvider:
    """``DailyBarsProvider`` backed by one yfinance download, sequential."""

    def daily_bars(self, symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
        if not symbols:
            return {}
        breaker = get_breaker("yfinance_prices")
        if not breaker.allow():
            return {}
        try:
            frame = _download_bars(symbols, period)
            if frame is None or frame.empty:
                breaker.record_failure()
                return {}
            close, volume = frame["Close"], frame["Volume"]
            if isinstance(close, pd.Series):
                close, volume = close.to_frame(symbols[0]), volume.to_frame(symbols[0])
            out: dict[str, pd.DataFrame] = {}
            for symbol in close.columns:
                bars = pd.DataFrame({"Close": close[symbol], "Volume": volume[symbol]})
                bars = bars[bars["Close"].notna() & (bars["Close"] > 0)]
                if not bars.empty:
                    out[str(symbol)] = bars
        except Exception:
            log.warning("yfinance_backend: daily bars download failed", exc_info=True)
            breaker.record_failure()
            return {}
        breaker.record_success()
        return out


class YFinanceClosesProvider:
    """``ClosesProvider`` backed by one batched yfinance download."""

    def closes(self, symbols: list[str], days: int = 3) -> dict[date, dict[str, float]]:
        return closes(symbols, days)


class YFinanceIntradayProvider:
    """``IntradayPriceProvider``: 1-minute bars incl. pre/post market. yfinance futures/index
    quotes can lag ~10 min (spec §6.4) — callers window on bar timestamps, never wall clock."""

    def get_intraday(self, symbol: str, *, interval: str = "1m", days: int = 1) -> pd.DataFrame:
        breaker = get_breaker("yfinance_intraday")
        if not breaker.allow():
            return pd.DataFrame()
        try:
            df = yf.Ticker(symbol).history(
                period=f"{max(1, days)}d", interval=interval, prepost=True
            )
        except Exception:
            breaker.record_failure()
            return pd.DataFrame()
        breaker.record_success()
        return df if df is not None else pd.DataFrame()
