"""The community scan's facts (src/community/metrics.py), Python verdict (verdict.py) and its
read-only view of the book (book.py). Market data comes from fakes; missing data never reads ADD."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd
import pytest

from src.common.config import get_config
from src.community import book, verdict
from src.community.metrics import Providers, build_facts
from src.community.schemas import TickerFacts, Verdict
from src.data.protocols import ListedSecurity, OptionRow

TODAY = date(2026, 12, 11)
EXPIRY = TODAY + timedelta(days=21)
RISK = get_config().risk


def _bars(price: float = 100.0, *, days: int = 260, swing: float = 0.01) -> pd.DataFrame:
    closes = [price * (1 + (swing if i % 2 else -swing)) for i in range(days - 1)] + [price]
    index = pd.date_range(end=TODAY, periods=days, freq="B")
    return pd.DataFrame({"Close": closes, "Volume": [5_000_000] * days}, index=index)


def _puts(price: float = 100.0, *, live: bool = True) -> list[OptionRow]:
    from src.analytics.black_scholes import bs_price

    rows = []
    for step in range(-6, 3):
        strike = price + step * 2.5
        mid = bs_price(price, strike, 21, 0.40, "P") or 0.0
        rows.append(
            OptionRow(
                strike=strike,
                bid=round(mid * 0.98, 4) if live else None,
                ask=round(mid * 1.02, 4) if live else None,
                volume=40,
                open_interest=900,
            )
        )
    return rows


@dataclass
class _Fake:
    bars: pd.DataFrame = field(default_factory=_bars)
    info: dict = field(
        default_factory=lambda: {
            "longName": "Example Technologies Inc.",
            "sector": "Technology",
            "industry": "Software - Infrastructure",
            "marketCap": 50_000_000_000,
        }
    )
    calendar: dict = field(default_factory=lambda: {"Earnings Date": [TODAY + timedelta(days=60)]})
    expiries: list[date] = field(
        default_factory=lambda: [TODAY + timedelta(days=8), EXPIRY]
    )  # neither a third Friday
    chain: list[OptionRow] = field(default_factory=_puts)

    def get_ohlcv(self, symbol: str, lookback_days: int = 365) -> pd.DataFrame:
        return self.bars

    def get_last_price(self, symbol: str) -> float | None:
        return None

    def get_info(self, symbol: str) -> dict:
        return self.info

    def get_calendar(self, symbol: str) -> dict:
        return self.calendar

    def expirations(self, symbol: str) -> list[date]:
        return self.expiries

    def puts(self, symbol: str, expiry: date) -> list[OptionRow]:
        return self.chain


def _facts(
    fake: _Fake | None = None,
    *,
    nlv: float | None = 200_000.0,
    market_open: bool = True,
    **security,
) -> TickerFacts:
    fake = fake or _Fake()
    return build_facts(
        ListedSecurity(symbol="XYZ", name="Example Technologies - Common Stock", **security),
        providers=Providers(prices=fake, fundamentals=fake, chains=fake),
        risk=RISK,
        leveraged_etfs={"TQQQ"},
        nlv=nlv,
        today=TODAY,
        market_open=market_open,
    )


def _verdict(facts: TickerFacts, *, reserved: bool = False):
    return verdict.baseline(facts, verdict.rules_from(get_config()), reserved=reserved)


def test_the_facts_are_measured_from_the_quotes() -> None:
    f = _facts()
    assert f.name == "Example Technologies Inc."
    assert f.price == 100.0
    assert f.expiry == EXPIRY and f.dte == 21  # the wheel's 7-28 day window, nearest 21
    assert f.put_strike is not None and f.put_strike < 100
    assert 0.20 <= abs(f.put_delta or 0) <= 0.35  # the wheel's delta band
    assert f.iv_pct == pytest.approx(40, abs=1.5)
    assert f.spread_pct == pytest.approx(4.0, abs=0.2)
    assert f.collateral_usd == f.put_strike * 100
    assert f.collateral_pct == pytest.approx(f.collateral_usd / 2000)
    assert f.days_to_earnings == 60
    assert f.iv_rv is not None and f.realized_vol_pct is not None
    assert f.dollar_volume == pytest.approx(5e8, rel=0.02)


def test_a_name_that_passes_everything_is_add() -> None:
    result = _verdict(_facts())
    assert result.verdict is Verdict.ADD, result.reasons


def test_quotes_are_not_read_while_the_market_is_closed() -> None:
    """Yahoo shows stale or partial quotes after hours: SPY read 74% implied volatility."""
    f = _facts(market_open=False)
    assert f.has_options and f.iv_pct is None and f.spread_pct is None and f.put_strike is None
    assert any("closed" in n for n in f.notes)
    assert _verdict(f).verdict is Verdict.WATCH


def test_patchy_quotes_far_from_the_price_are_not_used() -> None:
    deep_in_the_money = [r for r in _puts() if r.strike >= 100]
    far = [r.model_copy(update={"strike": r.strike + 30}) for r in deep_in_the_money]
    f = _facts(_Fake(chain=far))
    assert f.iv_pct is None and f.put_strike is None
    assert any("patchy" in n for n in f.notes)


def test_a_fallen_share_price_is_a_watch_not_a_verdict_of_risk_alone() -> None:
    bars = _bars()
    bars.loc[bars.index[10], "Close"] = 260.0
    result = _verdict(_facts(_Fake(bars=bars)))
    assert result.verdict is Verdict.WATCH, result.reasons
    assert any("below its 1-year high" in r for r in result.reasons)


def test_closed_market_quotes_are_never_add() -> None:
    f = _facts(_Fake(chain=_puts(live=False)))
    assert f.iv_pct is None and f.spread_pct is None
    assert f.collateral_usd == 10_000  # estimated at the share price
    assert any("no live option quotes" in n for n in f.notes)
    result = _verdict(f)
    assert result.verdict is Verdict.WATCH
    assert any("option prices could not be read" in r for r in result.reasons)


def test_an_unknown_account_size_is_never_add() -> None:
    result = _verdict(_facts(nlv=None))
    assert result.verdict is Verdict.WATCH
    assert any("account size" in r for r in result.reasons)


def test_no_data_at_all_is_watch_not_add() -> None:
    fake = _Fake(bars=pd.DataFrame(), info={}, calendar={}, expiries=[], chain=[])
    f = _facts(fake)
    assert f.price is None
    assert _verdict(f).verdict is not Verdict.ADD


@pytest.mark.parametrize(
    ("fake", "security", "words"),
    [
        (_Fake(bars=_bars(3.0)), {}, "under $5"),
        (_Fake(info={"marketCap": 500_000_000}), {}, "small company"),
        (_Fake(bars=_bars(swing=0.05)), {}, "swings"),
        (_Fake(info={"category": "Trading--Leveraged Equity"}), {"is_etf": True}, "leveraged"),
        (_Fake(info={"longName": "ProShares UltraShort QQQ"}), {"is_etf": True}, "leveraged"),
    ],
)
def test_too_risky(fake: _Fake, security: dict, words: str) -> None:
    result = _verdict(_facts(fake, **security))
    assert result.verdict is Verdict.TOO_RISKY
    assert any(words in r for r in result.reasons), result.reasons


def test_an_ultra_short_bond_fund_is_not_leveraged() -> None:
    fake = _Fake(info={"longName": "JPMorgan Ultra-Short Income ETF"})
    assert not _facts(fake, is_etf=True).leveraged


@pytest.mark.parametrize(
    ("fake", "words"),
    [
        (_Fake(expiries=[]), "no options"),
        (_Fake(bars=_bars().assign(Volume=1000)), "trade too little"),
        (
            _Fake(chain=[r.model_copy(update={"open_interest": 3}) for r in _puts()]),
            "open interest",
        ),
        (
            _Fake(
                chain=[
                    r.model_copy(update={"ask": (r.bid or 0) * 1.6 if r.bid else None})
                    for r in _puts()
                ]
            ),
            "too wide",
        ),
    ],
)
def test_skip(fake: _Fake, words: str) -> None:
    result = _verdict(_facts(fake))
    assert result.verdict is Verdict.SKIP, result.reasons
    assert any(words in r for r in result.reasons), result.reasons


def test_a_put_bigger_than_the_large_position_cap_is_skip() -> None:
    result = _verdict(_facts(nlv=30_000.0))
    assert result.verdict is Verdict.SKIP
    assert any("tie up" in r for r in result.reasons)


def test_a_put_needing_a_large_slot_is_noted_not_refused() -> None:
    result = _verdict(_facts(nlv=70_000.0))  # about 13% of the account
    assert result.verdict is Verdict.ADD, result.reasons
    assert any("large-position slot" in n for n in result.notes)


def test_earnings_soon_and_cheap_options_are_watch() -> None:
    soon = _Fake(calendar={"Earnings Date": [TODAY + timedelta(days=5)]})
    assert any("earnings in 5 days" in r for r in _verdict(_facts(soon)).reasons)
    calm = _Fake(bars=_bars(swing=0.02))  # realised about 63%, implied 40%
    result = _verdict(_facts(calm))
    assert result.verdict is Verdict.WATCH
    assert any("cheap" in r for r in result.reasons)


def test_the_spreads_underlying_is_never_suggested() -> None:
    result = _verdict(_facts(), reserved=True)
    assert result.verdict is Verdict.SKIP
    assert verdict.suggest_lists(_facts(), reserved=True) == []


def test_suggested_list_and_sector_tag() -> None:
    assert verdict.suggest_lists(_facts()) == ["watchlist", "would_own"]
    assert verdict.suggest_sector(_facts()) == "tech"
    chip = _facts(_Fake(info={"sector": "Technology", "industry": "Semiconductors"}))
    assert verdict.suggest_sector(chip) == "semis"
    fund = _facts(_Fake(info={"category": "Large Blend"}), is_etf=True)
    assert verdict.suggest_lists(fund) == ["indexes", "would_own"]
    assert verdict.suggest_sector(fund) == "index"


def _trading_db() -> sqlite3.Connection:
    path = book.trading_db_path()
    assert path is not None
    return sqlite3.connect(path)


def test_the_universe_marks_include_web_overrides() -> None:
    conn = _trading_db()
    conn.execute(
        "INSERT INTO universe_overrides (symbol, list_name, action, created_at, created_by) "
        "VALUES ('ZZZ', 'watchlist', 'add', '2026-12-01', 'test'), "
        "('AAPL', 'would_own', 'remove', '2026-12-01', 'test')"
    )
    conn.commit()
    conn.close()
    marks = book.universe_marks(get_config().universe)
    assert marks["ZZZ"] == ["watchlist"]
    assert marks["AAPL"] == ["watchlist"]
    assert "actively_wheeling" in marks["NVDA"]


def test_the_account_size_is_read_from_the_latest_snapshot_without_writing() -> None:
    assert book.net_liquidation() is None
    conn = _trading_db()
    for day, value in (("2026-12-09", 150_000.0), ("2026-12-10", 160_000.0)):
        conn.execute(
            "INSERT INTO portfolio_snapshots (captured_at, source, account, positions, created_at) "
            "VALUES (?, 'monitor', ?, '[]', ?)",
            (day, f'{{"net_liquidation": {value}}}', day),
        )
    conn.commit()
    conn.close()
    assert book.net_liquidation() == 160_000.0
    with book.read_only() as ro:
        assert ro is not None
        with pytest.raises(sqlite3.OperationalError):
            ro.execute("DELETE FROM portfolio_snapshots")
