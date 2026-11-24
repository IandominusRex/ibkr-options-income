"""Mastermind B1 Task 10: the NAMES fact block (spec §8.4; ruling R-C8)."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import src.common.value_inputs as vi
from src.common.fact_types import DAILY, render_block
from src.reporting.name_facts import atr14, build_names_block, iv_rank
from src.research.store.models import Base, FilingIndexRow, SymbolRow
from src.storage.models import IVHistoryRow, PriceHistoryRow

NOW = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)
LAST = date(2026, 11, 20)  # the newest stored close


def test_iv_rank_min_max() -> None:
    hist = [0.20 + 0.002 * i for i in range(201)]  # 0.20 .. 0.60
    assert iv_rank(hist, 0.40) == pytest.approx(50.0)
    assert iv_rank(hist, 0.70) == 100.0  # a live IV through the range is clamped
    assert iv_rank([0.3] * 200, 0.3) is None  # no range, no rank


def test_iv_rank_needs_126() -> None:
    assert iv_rank([0.2 + 0.001 * i for i in range(125)], 0.25) is None
    assert iv_rank([0.2 + 0.001 * i for i in range(126)], 0.25) is not None


def test_iv_rank_reads_the_last_252_only() -> None:
    hist = [5.0] * 50 + [0.2 + 0.001 * i for i in range(252)]  # the 5.0 spike is older than a year
    assert iv_rank(hist, 0.3) == pytest.approx((0.3 - 0.2) / 0.251 * 100)


def _seed(db, symbol: str, closes: list[float], *, half_range: float = 0.5, ivs=None) -> None:
    with db() as s:
        for i, c in enumerate(closes):
            s.add(
                PriceHistoryRow(
                    symbol=symbol,
                    obs_date=LAST - timedelta(days=len(closes) - 1 - i),
                    open=c,
                    high=c + half_range,
                    low=c - half_range,
                    close=c,
                )
            )
        for i, iv in enumerate(ivs or []):
            s.add(
                IVHistoryRow(symbol=symbol, obs_date=LAST - timedelta(days=len(ivs) - 1 - i), iv=iv)
            )


def _by_key(block) -> dict[str, str]:  # noqa: ANN001
    return {f.key: f.text for f in block.facts}


def test_atr14_reuses_the_technicals_series() -> None:
    import pandas as pd

    n = 40
    bars = pd.DataFrame(
        {"High": [101.0] * n, "Low": [99.0] * n, "Close": [100.0] * n},
        index=pd.date_range("2026-01-01", periods=n),
    )
    assert atr14(bars) == pytest.approx(2.0)
    assert atr14(bars.iloc[:10]) is None


def test_sma_line_reads_points_and_atrs(db) -> None:
    _seed(db, "AAA", [float(i) for i in range(1, 251)], ivs=[0.2 + 0.001 * i for i in range(200)])
    block = build_names_block(NOW, ["AAA"])
    text = _by_key(block)["name.AAA.sma"]
    assert "SMA50 $225.50" in text and "SMA200 $150.50" in text
    assert "+10.9%" in text and "ATR" in text  # (250 - 225.5) / 225.5 = 10.86%
    atr_fact = _by_key(block)["name.AAA.atr"]
    assert "ATR14" in atr_fact
    rank = _by_key(block)["name.AAA.iv_rank"]
    assert "IV rank 100" in rank  # the newest IV is the year's high


def test_supports_are_levels_below_the_close(db) -> None:
    closes = [100.0 + 10.0 * math.sin(i / 6.0) for i in range(123)]  # ends near a crest
    _seed(db, "BBB", closes, half_range=1.0)
    block = build_names_block(NOW, ["BBB"])
    supports = [f for f in block.facts if f.key.startswith("name.BBB.support.")]
    assert 1 <= len(supports) <= 3
    assert all(f.level for f in supports)
    for f in supports:
        assert f.values[0] < closes[-1]
    assert [f.key for f in supports] == [
        f"name.BBB.support.{i}" for i in range(1, len(supports) + 1)
    ]
    levels = [f.values[0] for f in supports]
    assert levels == sorted(levels, reverse=True)  # nearest first


@pytest.fixture()
def research(tmp_path, monkeypatch):
    path = tmp_path / "research.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(SymbolRow(symbol="CCC", cik="0000000009", name="C Co"))
        for accn, form, filed, items in (
            ("old", "8-K", NOW.date() - timedelta(days=45), "5.02"),
            ("new", "8-K", NOW.date() - timedelta(days=10), "2.02,9.01"),
            ("q", "10-Q", NOW.date() - timedelta(days=5), ""),
        ):
            s.add(
                FilingIndexRow(
                    accn=accn,
                    cik="0000000009",
                    form=form,
                    filed=filed,
                    items=items,
                    going_concern=None,
                )
            )
        s.commit()
    monkeypatch.setattr(vi, "_resolve_path", lambda: str(path))
    vi.reset_engine()
    yield path
    vi.reset_engine()


def test_recent_8ks_only(db, research) -> None:
    _seed(db, "CCC", [100.0 + i * 0.1 for i in range(60)])
    block = build_names_block(NOW, ["CCC"])
    eightk = {k: v for k, v in _by_key(block).items() if ".8k." in k}
    assert list(eightk) == ["name.CCC.8k.1"]  # the 45-day-old filing and the 10-Q are left out
    assert "Nov 14" in eightk["name.CCC.8k.1"] and "2.02, 9.01" in eightk["name.CCC.8k.1"]
    assert "8-Ks" not in block.note  # research.db was read


def test_no_research_db_leaves_8ks_out_and_says_so(db, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(vi, "_resolve_path", lambda: str(tmp_path / "absent.db"))
    vi.reset_engine()
    _seed(db, "CCC", [100.0 + i * 0.1 for i in range(60)])
    block = build_names_block(NOW, ["CCC"])
    assert not any(".8k." in f.key for f in block.facts)
    assert "8-Ks" in block.note


def test_a_name_with_no_prices_is_named_in_the_note(db) -> None:
    block = build_names_block(NOW, ["ZZZ"])
    assert block.facts == () and block.as_of is None
    assert "ZZZ" in block.note
    assert render_block(block, NOW).endswith("not shown) ===")


def test_block_shape(db) -> None:
    _seed(db, "AAA", [float(i) for i in range(1, 251)])
    block = build_names_block(NOW, ["AAA"])
    assert block.name == "NAMES" and block.prefix == "NM" and block.max_age == DAILY
    assert block.as_of is not None and block.as_of.date() == LAST
    keys = [f.key for f in block.facts]
    # no stored IV in this test: the rank line is left out and the note says so
    assert keys[:2] == ["name.AAA.atr", "name.AAA.sma"]
    assert "AAA IV rank" in block.note
