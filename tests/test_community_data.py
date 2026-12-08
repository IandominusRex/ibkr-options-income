"""The two data providers the community scan added: the exchange's symbol list (Nasdaq Trader's
published files) and a yfinance option chain. No test touches the network."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import httpx
import pandas as pd

from src.data import nasdaqtrader_backend
from src.data.nasdaqtrader_backend import NasdaqTraderListedProvider
from src.data.yfinance_backend import YFinanceOptionChainProvider

_NASDAQ = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
NVDA|NVIDIA Corporation - Common Stock|Q|N|N|100|N|N
TQQQ|ProShares UltraPro QQQ|G|N|N|100|Y|N
ZTEST|Test Stock|Q|Y|N|100|N|N
File Creation Time: 1207202621:31|||||||
"""
_OTHER = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
F|Ford Motor Company Common Stock|N|F|N|100|N|F
BRK.B|Berkshire Hathaway Class B|N|BRK.B|N|100|N|BRK.B
ABC$A|Some Preferred|N|ABCpA|N|100|N|ABC-A
SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY
File Creation Time: 1207202621:31||||||
"""


def test_the_symbol_list_leaves_out_test_issues_and_odd_classes(monkeypatch) -> None:
    def get(url: str, **kwargs: object) -> httpx.Response:
        body = _NASDAQ if url.endswith("nasdaqlisted.txt") else _OTHER
        return httpx.Response(200, text=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(nasdaqtrader_backend.httpx, "get", get)
    listed = NasdaqTraderListedProvider().listed()
    assert [(s.symbol, s.is_etf) for s in listed] == [
        ("NVDA", False),
        ("TQQQ", True),
        ("F", False),
        ("SPY", True),
    ]
    assert listed[0].name == "NVIDIA Corporation - Common Stock"


def test_half_a_symbol_list_is_no_symbol_list(monkeypatch) -> None:
    def get(url: str, **kwargs: object) -> httpx.Response:
        status = 200 if url.endswith("nasdaqlisted.txt") else 503
        return httpx.Response(status, text=_NASDAQ, request=httpx.Request("GET", url))

    monkeypatch.setattr(nasdaqtrader_backend.httpx, "get", get)
    assert NasdaqTraderListedProvider().listed() == []


def test_option_chain_reads_zero_quotes_as_unknown(monkeypatch) -> None:
    frame = pd.DataFrame(
        {
            "strike": [95.0, 100.0],
            "bid": [1.0, 0.0],
            "ask": [1.1, 0.0],
            "volume": [12.0, float("nan")],
            "openInterest": [300, 0],
        }
    )
    ticker = SimpleNamespace(
        options=("2026-12-31", "2027-01-15", "junk"),
        option_chain=lambda e: SimpleNamespace(puts=frame),
    )
    monkeypatch.setattr("src.data.yfinance_backend.yf.Ticker", lambda s: ticker)
    provider = YFinanceOptionChainProvider()
    assert provider.expirations("X") == [date(2026, 12, 31), date(2027, 1, 15)]
    live, closed = provider.puts("X", date(2026, 12, 31))
    assert (live.bid, live.ask, live.open_interest, live.volume) == (1.0, 1.1, 300, 12)
    assert (closed.bid, closed.ask, closed.volume, closed.open_interest) == (None, None, None, 0)


def test_option_chain_never_raises(monkeypatch) -> None:
    def boom(symbol: str) -> None:
        raise RuntimeError("yahoo")

    monkeypatch.setattr("src.data.yfinance_backend.yf.Ticker", boom)
    provider = YFinanceOptionChainProvider()
    assert provider.expirations("X") is None  # unread, not "no options"
    assert provider.puts("X", date(2026, 12, 31)) == []
