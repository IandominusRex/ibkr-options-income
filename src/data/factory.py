"""Process-wide factories for the data provider backends.

Read ``config/settings.yaml → data.*`` to pick the active backend for each of the three
Protocols (price / fundamentals / news), instantiate it, and cache the instance for the
life of the process. Analytics/strategies/engine call ``get_price_provider()`` etc. —
never ``yfinance.*`` directly — so a future FMP/Polygon swap is a config change.

The cache is module-level (a single instance per backend per process). Tests that need to
swap a backend monkeypatch the factory directly (or ``get_config.cache_clear()`` after
editing the YAML).
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from src.common.config import get_config
from src.data.protocols import (
    BreadthProvider,
    BulkPriceProvider,
    ClosesProvider,
    DailyBarsProvider,
    EarningsCalendarProvider,
    EconActualsProvider,
    EconScheduleProvider,
    FeedProvider,
    FilingsProvider,
    FundamentalsProvider,
    IntradayPriceProvider,
    ListedSecuritiesProvider,
    NewsProvider,
    NewsSearchProvider,
    OptionChainProvider,
    PriceProvider,
    SymbolDirectoryProvider,
)
from src.data.yfinance_backend import (
    YFinanceBulkPriceProvider,
    YFinanceFundamentalsProvider,
    YFinanceNewsProvider,
    YFinancePriceProvider,
)

if TYPE_CHECKING:
    from src.data.finnhub_backend import FinnhubClient
    from src.data.yfinance_backend import YFinanceEarningsHistory


def _make_price_provider(name: str) -> PriceProvider:
    if name == "yfinance":
        return YFinancePriceProvider()
    if name == "fmp":
        from src.data.fmp_backend import FMPPriceProvider

        return FMPPriceProvider()
    raise ValueError(f"Unknown data.price_provider backend: {name!r}")


def _make_fundamentals_provider(name: str) -> FundamentalsProvider:
    if name == "yfinance":
        return YFinanceFundamentalsProvider()
    if name == "fmp":
        from src.data.fmp_backend import FMPFundamentalsProvider

        return FMPFundamentalsProvider()
    raise ValueError(f"Unknown data.fundamentals_provider backend: {name!r}")


def _make_news_provider(name: str) -> NewsProvider:
    if name == "yfinance":
        return YFinanceNewsProvider()
    if name == "fmp":
        from src.data.fmp_backend import FMPNewsProvider

        return FMPNewsProvider()
    raise ValueError(f"Unknown data.news_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_price_provider() -> PriceProvider:
    """Return the active :class:`PriceProvider` (cached process-wide)."""
    return _make_price_provider(get_config().data.price_provider)


@functools.lru_cache(maxsize=1)
def get_fundamentals_provider() -> FundamentalsProvider:
    """Return the active :class:`FundamentalsProvider` (cached process-wide)."""
    return _make_fundamentals_provider(get_config().data.fundamentals_provider)


@functools.lru_cache(maxsize=1)
def get_news_provider() -> NewsProvider:
    """Return the active :class:`NewsProvider` (cached process-wide)."""
    return _make_news_provider(get_config().data.news_provider)


def _make_news_search_provider(name: str) -> NewsSearchProvider:
    if name == "google_news":
        from src.data.google_news_backend import GoogleNewsSearchProvider

        return GoogleNewsSearchProvider()
    raise ValueError(f"Unknown data.news_search_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_news_search_provider() -> NewsSearchProvider:
    """Return the active :class:`NewsSearchProvider` (cached process-wide).

    Backs Task 11's news-grounded review: the ``=== NEWS ===`` prompt block
    (:mod:`src.claude.news_context`) and the bounded tool-calling research turn
    (:mod:`src.claude.ollama_tools`). Only ``google_news`` (keyless RSS search,
    :mod:`src.data.google_news_backend`) is implemented today.
    """
    return _make_news_search_provider(get_config().data.news_search_provider)


def _make_symbol_directory_provider(name: str) -> SymbolDirectoryProvider:
    if name == "edgar":
        from src.data.edgar_backend import EdgarSymbolDirectoryProvider

        return EdgarSymbolDirectoryProvider()
    raise ValueError(f"Unknown data.symbol_directory_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_symbol_directory_provider() -> SymbolDirectoryProvider:
    """Return the active :class:`SymbolDirectoryProvider` (cached process-wide)."""
    return _make_symbol_directory_provider(get_config().data.symbol_directory_provider)


def _make_filings_provider(name: str) -> FilingsProvider:
    if name == "edgar":
        from src.data.edgar_backend import EdgarFilingsProvider

        return EdgarFilingsProvider()
    raise ValueError(f"Unknown data.filings_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_filings_provider() -> FilingsProvider:
    """Return the active :class:`FilingsProvider` (cached process-wide)."""
    return _make_filings_provider(get_config().data.filings_provider)


def _make_bulk_price_provider(name: str) -> BulkPriceProvider:
    if name == "yfinance":
        return YFinanceBulkPriceProvider()
    if name == "stooq":
        # 4.1 licence gate verdict: not permitted — see docs/web/data-sources.md
        # (2026-09-04). stooq's CSV endpoint now sits behind a JS bot-verification
        # challenge, so no StooqBulkPriceProvider exists. Use "yfinance".
        raise ValueError(
            "data.bulk_price_provider: 'stooq' is not usable (see docs/web/data-sources.md "
            "for the licence check) — set 'yfinance' instead"
        )
    raise ValueError(f"Unknown data.bulk_price_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_bulk_price_provider() -> BulkPriceProvider:
    """Return the active :class:`BulkPriceProvider` (cached process-wide).

    Only ``yfinance`` is implemented — see ``docs/web/data-sources.md`` for why stooq,
    the plan's first choice, was ruled out. The Protocol is what the rest of the system
    depends on, so a future bulk-OHLCV source is a config change, not a rewrite.
    """
    return _make_bulk_price_provider(get_config().data.bulk_price_provider)


@functools.lru_cache(maxsize=1)
def get_feed_provider() -> FeedProvider:
    """RSS/Atom feeds for the news service (stdlib parser, conditional GET)."""
    from src.data.rss_backend import RssFeedProvider

    return RssFeedProvider()


@functools.lru_cache(maxsize=1)
def get_finnhub_client() -> FinnhubClient | None:
    """Finnhub client, or None when FINNHUB_API_KEY is unset (the source is then dormant)."""
    cfg = get_config()
    key = cfg.secrets.finnhub_api_key
    if not key:
        return None
    from src.data.finnhub_backend import FinnhubClient

    return FinnhubClient(key, per_minute=cfg.news.sources.finnhub_per_minute)


@functools.lru_cache(maxsize=1)
def get_econ_schedule_provider() -> EconScheduleProvider:
    name = get_config().data.econ_schedule_provider
    if name == "forexfactory":
        from src.data.forexfactory_backend import ForexFactoryScheduleProvider

        return ForexFactoryScheduleProvider()
    raise ValueError(f"Unknown data.econ_schedule_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_econ_actuals_provider() -> EconActualsProvider:
    cfg = get_config()
    name = cfg.data.econ_actuals_provider
    if name == "nasdaq":
        # Nasdaq's calendar refused the program from 2026-12-16; Yahoo answers when it has nothing.
        from src.data.nasdaq_backend import NasdaqEconActualsProvider
        from src.data.yahoo_econ_backend import FirstAnswer, YahooEconActualsProvider

        return FirstAnswer(
            NasdaqEconActualsProvider(cfg.news.sources.nasdaq_econ_date_offset_days),
            YahooEconActualsProvider(),
        )
    if name == "yahoo":
        from src.data.yahoo_econ_backend import YahooEconActualsProvider

        return YahooEconActualsProvider()
    raise ValueError(f"Unknown data.econ_actuals_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_earnings_calendar_provider() -> EarningsCalendarProvider:
    cfg = get_config()
    name = cfg.data.earnings_calendar_provider
    if name == "nasdaq":
        from src.data.nasdaq_backend import NasdaqEarningsProvider

        return NasdaqEarningsProvider(cfg.news.sources.nasdaq_earnings_date_offset_days)
    raise ValueError(f"Unknown data.earnings_calendar_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_earnings_history() -> YFinanceEarningsHistory:
    from src.data.yfinance_backend import YFinanceEarningsHistory

    return YFinanceEarningsHistory()


@functools.lru_cache(maxsize=1)
def get_breadth_provider() -> BreadthProvider:
    """The Nasdaq-100 advance/decline history (thetrading.tools; risk-envelope Task 10a).

    The only way to reach `src.data.breadth_backend` (asserted by `tests/test_regime_fence.py`).
    """
    from src.data.breadth_backend import TheTradingToolsBreadth

    return TheTradingToolsBreadth()


@functools.lru_cache(maxsize=1)
def get_closes_provider() -> ClosesProvider:
    """Batched daily closes (yfinance), the input to the system's own nightly breadth count."""
    from src.data.yfinance_backend import YFinanceClosesProvider

    return YFinanceClosesProvider()


@functools.lru_cache(maxsize=1)
def get_intraday_price_provider() -> IntradayPriceProvider:
    name = get_config().data.intraday_price_provider
    if name == "yfinance":
        from src.data.yfinance_backend import YFinanceIntradayProvider

        return YFinanceIntradayProvider()
    raise ValueError(f"Unknown data.intraday_price_provider backend: {name!r}")


@functools.lru_cache(maxsize=1)
def get_listed_securities_provider() -> ListedSecuritiesProvider:
    """Every US-listed symbol (Nasdaq Trader's published directory files)."""
    from src.data.nasdaqtrader_backend import NasdaqTraderListedProvider

    return NasdaqTraderListedProvider()


@functools.lru_cache(maxsize=1)
def get_daily_bars_provider() -> DailyBarsProvider:
    """Batched daily close and volume (yfinance): the community scan's market screen."""
    from src.data.yfinance_backend import YFinanceDailyBarsProvider

    return YFinanceDailyBarsProvider()


@functools.lru_cache(maxsize=1)
def get_option_chain_provider() -> OptionChainProvider:
    """Free option chains (yfinance): research and the community scan, never the trading path."""
    from src.data.yfinance_backend import YFinanceOptionChainProvider

    return YFinanceOptionChainProvider()
