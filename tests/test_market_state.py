"""Mastermind B1 Task 8: the MARKET STATE fact block (deterministic, stored data only)."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pytest

from src.analytics import market_state
from src.analytics.market_state import (
    build_market_block,
    percentile_rank,
    realised_vol,
    relative_strength,
)
from src.common import spreads_view
from src.common.fact_types import DAILY, render_block
from src.common.schemas import IndexRegime, MarketRegime, RegimeInputs, RegimeState
from src.common.spreads_view import GexView
from src.storage.models import BreadthCountRow, IVHistoryRow, PriceHistoryRow
from src.storage.regime_state import save_regime_state

LAST = date(2026, 11, 20)  # a Friday
NOW = datetime(2026, 11, 20, 23, 0, tzinfo=UTC)  # a few hours after that close
N_DAYS = 300
ETFS = ("XLK", "XLF", "XLV", "XLE", "XLI", "XLP", "XLU", "XLY", "XLC", "SMH", "SOXX")


def test_percentile_rank_counts_at_or_below() -> None:
    assert percentile_rank(list(range(200)), 150) == pytest.approx(75.5, abs=0.5)


def test_percentile_rank_needs_126_observations() -> None:
    assert percentile_rank(list(range(125)), 100) is None
    assert percentile_rank(list(range(126)), 100) is not None


def test_percentile_rank_uses_the_last_252() -> None:
    # 100 ancient lows, then 252 values 1000..1251: today's 1125 sits at 126/252
    hist = [0.0] * 100 + [1000.0 + i for i in range(252)]
    assert percentile_rank(hist, 1125.0) == pytest.approx(50.0)


def test_realised_vol_of_a_constant_series_is_zero() -> None:
    assert realised_vol([100.0] * 30) == 0.0
    assert realised_vol([100.0] * 10) is None  # under n + 1 closes


def test_realised_vol_annualises_with_root_252() -> None:
    closes = [100.0 * (1.01 if i % 2 else 1.0) for i in range(30)]
    rv = realised_vol(closes)
    assert rv is not None and rv > 0
    # alternating +-1% log moves: a stdev near 0.01 times sqrt(252)
    assert rv == pytest.approx(0.01 * math.sqrt(252), rel=0.15)


def test_relative_strength_is_the_return_difference_in_points() -> None:
    spy = [100.0] * 20 + [105.0]  # +5% over 20 sessions
    etf = [100.0] * 20 + [112.0]  # +12%
    assert relative_strength(etf, spy) == pytest.approx(7.0)
    assert relative_strength(etf[:10], spy[:10]) is None


def _bars(db, symbol: str, closes: list[float]) -> None:
    with db() as s:
        for i, c in enumerate(closes):
            s.add(
                PriceHistoryRow(
                    symbol=symbol,
                    obs_date=LAST - timedelta(days=len(closes) - 1 - i),
                    open=c,
                    high=c,
                    low=c,
                    close=c,
                )
            )


def _series(start: float, step: float, wobble: float = 0.0) -> list[float]:
    return [start + step * i + (wobble if i % 2 else -wobble) for i in range(N_DAYS)]


def _gex() -> GexView:
    return GexView(
        session_date=LAST,
        as_of=datetime(2026, 11, 20, 20, 0, tzinfo=UTC),
        spot=600.0,
        net_gex=1.5e9,
        regime="positive",
        flip=585.0,
        call_wall=620.0,
        put_wall=570.0,
        expected_move=6.5,
    )


@pytest.fixture()
def market(db, monkeypatch):
    """SPY/QQQ, both vol indices, eleven sector ETFs, SPY/QQQ IV, 300 breadth oscillator
    readings, a regime record and a GEX map: everything the block reads."""
    _bars(db, "SPY", _series(500.0, 0.35, 1.5))
    _bars(db, "QQQ", _series(400.0, 0.30, 1.2))
    _bars(db, "^VIX", _series(15.0, 0.02, 0.6))
    _bars(db, "^VXN", _series(19.0, 0.02, 0.8))
    for i, etf in enumerate(ETFS):
        _bars(db, etf, _series(100.0, 0.02 * (i + 1), 0.4))
    with db() as s:
        for sym in ("SPY", "QQQ"):
            for i in range(N_DAYS):
                s.add(
                    IVHistoryRow(
                        symbol=sym,
                        obs_date=LAST - timedelta(days=N_DAYS - 1 - i),
                        iv=0.15 + 0.0002 * i,
                    )
                )
        for i in range(N_DAYS):
            s.add(
                BreadthCountRow(
                    day=LAST - timedelta(days=N_DAYS - 1 - i),
                    source="tt",
                    adv=60,
                    dec=40,
                    osc=-20.0 + 0.2 * i,
                )
            )

    def _idx(name: str) -> IndexRegime:
        return IndexRegime(
            index=name,  # type: ignore[arg-type]
            base=MarketRegime.NORMAL,
            base_date=LAST,
            since=date(2026, 11, 2),
            base_since=date(2026, 11, 2),
            effective=MarketRegime.CAUTIOUS,
            inputs=RegimeInputs(vol=22.4, term_ratio=0.93, drawdown_52w_pct=6.2),
        )

    save_regime_state(RegimeState(as_of=NOW, spy=_idx("SPY"), qqq=_idx("QQQ")))
    monkeypatch.setattr(spreads_view, "latest_gex_map", _gex)
    return db


def test_the_block_orders_regime_vol_rv_rs_breadth_gex(market) -> None:
    block = build_market_block(NOW)
    keys = [f.key for f in block.facts]
    assert block.name == "MARKET STATE" and block.prefix == "MK" and block.max_age == DAILY
    assert block.as_of is not None and block.as_of.date() == LAST
    assert keys[:6] == ["regime.SPY", "regime.QQQ", "vol.VIX", "vol.VXN", "rv_iv.SPY", "rv_iv.QQQ"]
    rs_keys = [k for k in keys if k.startswith("rs.")]
    assert sorted(k.removeprefix("rs.") for k in rs_keys) == sorted(ETFS)
    assert keys.index("breadth.ndx") > max(keys.index(k) for k in rs_keys)
    assert keys.index("gex.SPY") > keys.index("breadth.ndx")
    # sorted by strength: the strongest-trending ETF (the biggest step) leads
    assert rs_keys[0] == "rs.SOXX"
    texts = {f.key: f.text for f in block.facts}
    assert "cautious" in texts["regime.SPY"] and "VIX" in texts["regime.SPY"]
    assert "pct" in texts["vol.VIX"]
    assert block.note == ""
    assert render_block(block, NOW).startswith("=== MARKET STATE (as of 2026-11-20")


def test_gex_levels_are_python_levels(market) -> None:
    facts = {f.key: f for f in build_market_block(NOW).facts}
    for key, value in (
        ("gex.SPY.flip", 585.0),
        ("gex.SPY.call_wall", 620.0),
        ("gex.SPY.put_wall", 570.0),
    ):
        assert facts[key].level is True
        assert facts[key].values == (value,)
    assert facts["gex.SPY"].level is False


def test_a_missing_source_is_named_in_the_note(market, monkeypatch) -> None:
    monkeypatch.setattr(spreads_view, "latest_gex_map", lambda: None)
    block = build_market_block(NOW)
    assert not any(f.key.startswith("gex") for f in block.facts)
    assert "gex map" in block.note


def test_dropped_inputs_never_appear(market) -> None:
    block = build_market_block(NOW)
    for f in block.facts:
        low = (f.key + " " + f.text).lower()
        assert "hyg" not in low and "lqd" not in low and "skew" not in low


def test_short_history_reads_na_not_a_number(db, monkeypatch) -> None:
    _bars(db, "SPY", _series(500.0, 0.35, 1.5)[:60])
    monkeypatch.setattr(spreads_view, "latest_gex_map", lambda: None)
    block = build_market_block(NOW)
    rs = [f for f in block.facts if f.key.startswith("rs.")]
    assert rs == []  # no ETF bars: no relative strength, never a zero
    assert "relative strength" in block.note


def test_an_empty_database_gives_an_unknown_block(db, monkeypatch) -> None:
    monkeypatch.setattr(spreads_view, "latest_gex_map", lambda: None)
    block = build_market_block(NOW)
    assert block.facts == () and block.as_of is None
    assert render_block(block, NOW).endswith("not shown) ===")


def test_vol_percentile_is_na_under_126_closes(db, monkeypatch) -> None:
    _bars(db, "SPY", _series(500.0, 0.35, 1.5))
    _bars(db, "^VIX", _series(15.0, 0.02, 0.6)[:100])
    monkeypatch.setattr(spreads_view, "latest_gex_map", lambda: None)
    facts = {f.key: f.text for f in build_market_block(NOW).facts}
    assert "n/a" in facts["vol.VIX"]


def test_module_imports_no_enrichment() -> None:
    text = market_state.__file__
    src = open(text, encoding="utf-8").read()
    for banned in ("src.claude", "src.news", "sentiment", "sector_context", "market_conditions"):
        assert f"import {banned}" not in src and f"from {banned}" not in src


# --- spreads_view.latest_gex_map ---------------------------------------------------------------


def test_latest_gex_map_reads_the_newest_row(tmp_path, monkeypatch) -> None:
    import src.spreads.store as st
    from src.spreads.store import record_map

    path = tmp_path / "spreads.db"
    monkeypatch.setattr(st, "_engine", None)
    monkeypatch.setattr(st, "_SessionLocal", None)
    monkeypatch.setattr(st, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(spreads_view, "_path", lambda: path)
    st.init_spreads_db()
    assert spreads_view.latest_gex_map() is None  # a table with no row

    from src.common.schemas import GexLevels

    for hour, flip in ((15, 580.0), (19, 585.0)):
        record_map(
            GexLevels(
                as_of=datetime(2026, 11, 20, hour, 0, tzinfo=UTC),
                spot=600.0,
                net_gex=1.5e9,
                regime="positive",
                flip=flip,
                call_wall=620.0,
                put_wall=570.0,
                expected_move=6.5,
            )
        )
    view = spreads_view.latest_gex_map()
    assert view is not None
    assert view.flip == 585.0 and view.session_date == date(2026, 11, 20)
    assert view.as_of == datetime(2026, 11, 20, 19, 0, tzinfo=UTC)


def test_latest_gex_map_is_none_without_the_file() -> None:
    assert spreads_view.latest_gex_map() is None  # conftest points the view at a missing file


# --- stale regime and stale IV are dated, not shown as current (audit A5-F03) --------------------


def _save_regime(as_of: datetime) -> None:
    def _idx(name: str) -> IndexRegime:
        return IndexRegime(
            index=name,  # type: ignore[arg-type]
            base=MarketRegime.NORMAL,
            base_date=date(2026, 11, 17),
            since=date(2026, 11, 2),
            base_since=date(2026, 11, 2),
            effective=MarketRegime.CRISIS,
            inputs=RegimeInputs(vol=26.2, term_ratio=1.02, drawdown_52w_pct=6.2),
        )

    save_regime_state(RegimeState(as_of=as_of, spy=_idx("SPY"), qqq=_idx("QQQ")))


def test_a_regime_record_older_than_the_last_close_is_dated(market) -> None:
    # two sessions before the newest close (Nov 20): the Wed Nov 18 afternoon
    _save_regime(datetime(2026, 11, 18, 21, 0, tzinfo=UTC))
    block = build_market_block(NOW)
    texts = {f.key: f.text for f in block.facts}
    assert "Nov 18" in texts["regime.SPY"] and "Nov 18" in texts["regime.QQQ"]
    assert "regime record (stale)" in block.note


def test_a_current_regime_record_is_not_flagged(market) -> None:
    block = build_market_block(NOW)  # the fixture's record is from NOW, after the close
    texts = {f.key: f.text for f in block.facts}
    assert "record" not in texts["regime.SPY"]
    assert "stale" not in block.note


def test_a_regime_record_taken_before_the_last_close_is_stale(market) -> None:
    # the audit's case: a record from the middle of the session beside that session's close
    _save_regime(datetime(2026, 11, 20, 16, 45, tzinfo=UTC))
    block = build_market_block(NOW)
    assert "regime record (stale)" in block.note
    assert "Nov 20" in {f.key: f.text for f in block.facts}["regime.SPY"]


def _stale_iv(db, sym: str, *, sessions_behind: int) -> None:
    from sqlalchemy import delete

    from src.common.market_hours import previous_session

    cutoff = LAST
    for _ in range(sessions_behind):
        cutoff = previous_session(cutoff)
    with db() as s:
        s.execute(
            delete(IVHistoryRow).where(IVHistoryRow.symbol == sym, IVHistoryRow.obs_date > cutoff)
        )


def test_rv_iv_prints_the_iv_date_and_drops_the_ratio_when_iv_is_stale(market) -> None:
    _stale_iv(market, "SPY", sessions_behind=2)  # newest SPY IV: Nov 18, the close: Nov 20
    block = build_market_block(NOW)
    facts = {f.key: f for f in block.facts}
    assert "Nov 18" in facts["rv_iv.SPY"].text
    assert "RV/IV" not in facts["rv_iv.SPY"].text
    assert len(facts["rv_iv.SPY"].values) == 2  # realised and implied only, no ratio
    assert "SPY implied vol (stale)" in block.note
    # QQQ's IV is current: dated, with its ratio
    assert "RV/IV" in facts["rv_iv.QQQ"].text and "Nov 20" in facts["rv_iv.QQQ"].text
    assert "QQQ implied vol" not in block.note


def test_iv_one_session_behind_still_shows_the_ratio(market) -> None:
    _stale_iv(market, "SPY", sessions_behind=1)
    facts = {f.key: f for f in build_market_block(NOW).facts}
    assert "Nov 19" in facts["rv_iv.SPY"].text and "RV/IV" in facts["rv_iv.SPY"].text


# --- MM-1: the record taken at the last refresh of the day is not stale (R-15) -------------------


def test_a_15_45_record_is_fresh_after_the_close(market) -> None:
    # the live refresh lands 15:45:04 ET = 20:45:04Z on Nov 20; the block is built at 22:30Z
    _save_regime(datetime(2026, 11, 20, 20, 45, 4, tzinfo=UTC))
    block = build_market_block(datetime(2026, 11, 20, 22, 30, tzinfo=UTC))
    assert "regime record (stale)" not in block.note
    assert "stale" not in block.note


def test_a_15_39_record_is_stale(market) -> None:
    # one minute before the 15:40 line (close less the 15-minute loop and 5 minutes)
    _save_regime(datetime(2026, 11, 20, 20, 39, tzinfo=UTC))
    block = build_market_block(datetime(2026, 11, 20, 22, 30, tzinfo=UTC))
    assert "regime record (stale)" in block.note


def test_a_half_day_uses_its_own_close() -> None:
    half = date(2026, 11, 27)  # the day after Thanksgiving: the close is 13:00 ET = 18:00Z
    fresh_after = market_state._fresh_after(half)
    assert fresh_after == datetime(2026, 11, 27, 17, 40, tzinfo=UTC)
    assert datetime(2026, 11, 27, 17, 45, tzinfo=UTC) >= fresh_after  # 12:45 ET is fresh
    assert datetime(2026, 11, 27, 17, 35, tzinfo=UTC) < fresh_after  # 12:35 ET is not


def test_a_record_from_the_day_before_is_stale(market) -> None:
    _save_regime(datetime(2026, 11, 19, 20, 45, 4, tzinfo=UTC))
    block = build_market_block(datetime(2026, 11, 20, 22, 30, tzinfo=UTC))
    assert "regime record (stale)" in block.note
