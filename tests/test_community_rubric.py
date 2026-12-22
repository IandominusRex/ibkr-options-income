"""W-14: the rubric (src/community/rubric.py), its readers in book.py, the verdict's ADD gate and the
report's "Current universe" section. Every figure is synthetic; nothing touches the network."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from src.common.config import CommunityRubricCfg
from src.community import book, metrics, report, rubric, verdict
from src.community.schemas import (
    ScanReport,
    TickerFacts,
    TickerReport,
    TickerTally,
    UniverseRow,
    Verdict,
)
from src.storage.models import RiskVerdictRow

CFG = CommunityRubricCfg()
OK = {
    "vol_1y_pct": 30.0,
    "worst_fall_1y_pct": 20.0,
    "move_days_1y": 1.0,
    "market_cap": 200e9,
    "ocf_ttm": 5e9,
    "fcf_ttm": 4e9,
}


def facts(**kw: object) -> TickerFacts:
    return TickerFacts(symbol=str(kw.pop("symbol", "AAA")), **{**OK, **kw})  # type: ignore[arg-type]


def level(f: TickerFacts, name: str, **kw: object) -> str:
    _, rows = rubric.market_verdict(f, cfg=CFG, **kw)  # type: ignore[arg-type]
    return next(r.level for r in rows if r.name == name)


def member(f: TickerFacts, **kw: object):
    args: dict[str, object] = {
        "tradable": (0.5, 80),
        "active": 0.5,
        "les_names": set(),
        "cfg": CFG,
    }
    return rubric.member_verdict(f, **{**args, **kw})  # type: ignore[arg-type]


def test_a_sound_name_is_a_keep() -> None:
    v, rows = member(facts())
    assert v == "KEEP" and all(r.level == "keep" for r in rows)


def test_vol_60_keeps_and_80_1_removes() -> None:
    assert level(facts(vol_1y_pct=60.0), "volatility") == "keep"
    assert level(facts(vol_1y_pct=60.1), "volatility") == "watch"
    assert level(facts(vol_1y_pct=80.0), "volatility") == "watch"
    assert level(facts(vol_1y_pct=80.1), "volatility") == "remove"


def test_fall_50_keeps_and_65_1_removes() -> None:
    assert level(facts(worst_fall_1y_pct=50.0), "worst fall") == "keep"
    assert level(facts(worst_fall_1y_pct=65.0), "worst fall") == "watch"
    assert level(facts(worst_fall_1y_pct=65.1), "worst fall") == "remove"


def test_move_days_8_keeps_and_21_removes() -> None:
    assert level(facts(move_days_1y=8), "big-move days") == "keep"
    assert level(facts(move_days_1y=9), "big-move days") == "watch"
    assert level(facts(move_days_1y=20), "big-move days") == "watch"
    assert level(facts(move_days_1y=21), "big-move days") == "remove"


def test_size_50b_keeps_and_under_10b_removes() -> None:
    assert level(facts(market_cap=50e9), "size") == "keep"
    assert level(facts(market_cap=49.9e9), "size") == "watch"
    assert level(facts(market_cap=10e9), "size") == "watch"
    assert level(facts(market_cap=9.9e9), "size") == "remove"
    assert level(facts(market_cap=None, is_etf=True), "size") == "keep"  # an unlevered fund


def test_profitability_rows() -> None:
    assert level(facts(ocf_ttm=1.0), "profitability") == "keep"
    assert level(facts(ocf_ttm=-1.0, fcf_ttm=-1.0), "profitability") == "remove"
    assert level(facts(ocf_ttm=-1.0, fcf_ttm=2.0), "profitability") == "watch"
    assert level(facts(ocf_ttm=0.0), "profitability") == "watch"
    assert level(facts(ocf_ttm=None), "profitability") == "unmeasured"
    assert level(facts(ocf_ttm=None, is_etf=True), "profitability") == "keep"


def test_a_leveraged_fund_outside_the_les_is_a_remove() -> None:
    f = facts(symbol="XYZ3", is_etf=True, leveraged=True)
    assert level(f, "leverage") == "remove"


def test_an_les_name_passes_the_leverage_row() -> None:
    f = facts(symbol="TQQQ", is_etf=True, leveraged=True)
    assert level(f, "leverage", les_names={"TQQQ"}) == "keep"
    v, _ = member(f, les_names={"TQQQ"})
    assert v == "KEEP"


def test_tradability_boundaries() -> None:
    f = facts()
    for tradable, expect in (
        ((0.20, 60), "keep"),
        ((0.19, 60), "watch"),
        ((0.0, 60), "remove"),
        ((0.9, 49), "unmeasured"),
        ((None, 0), "unmeasured"),
    ):
        _, rows = member(f, tradable=tradable)
        assert next(r.level for r in rows if r.name == "tradability") == expect, tradable


def test_fewer_than_50_rows_is_unmeasured() -> None:
    _, rows = member(facts(), tradable=(0.0, 49))
    tradability = next(r for r in rows if r.name == "tradability")
    assert tradability.level == "unmeasured"
    _, rows = member(facts(), tradable=(0.0, 50))
    assert next(r for r in rows if r.name == "tradability").text.startswith("0% over the 14 days")


def test_activity_boundaries() -> None:
    f = facts()
    for active, expect in ((0.10, "keep"), (0.09, "watch"), (0.0, "remove"), (None, "unmeasured")):
        _, rows = member(f, active=active)
        assert next(r.level for r in rows if r.name == "activity") == expect, active


def test_any_unmeasured_row_caps_at_watch() -> None:
    v, _ = member(facts(vol_1y_pct=None))
    assert v == "WATCH"
    v, _ = member(facts(), tradable=(None, 0))
    assert v == "WATCH"


def test_a_remove_row_wins_over_unmeasured() -> None:
    v, _ = member(facts(vol_1y_pct=None, move_days_1y=30))
    assert v == "REMOVE"


def test_a_candidate_needs_the_market_rubric_for_add() -> None:
    rules = verdict.Rules(
        checks=verdict.CommunityChecksCfg(),
        max_spread_pct=10.0,
        min_open_interest=100,
        min_iv_rv=1.05,
        earnings_blackout_days=14,
        name_cap_pct=10.0,
        large_cap_pct=25.0,
        risk_units_cap_pct=5.0,
    )

    def base(**kw: object) -> TickerFacts:
        return facts(
            price=100.0,
            realized_vol_pct=25.0,
            max_daily_move_pct=3.0,
            below_high_pct=10.0,
            dollar_volume=1e9,
            has_options=True,
            spread_pct=2.0,
            open_interest=900,
            collateral_pct=5.0,
            iv_pct=40.0,
            iv_rv=1.6,
            risk_units_pct=1.0,
            dte=21,
            next_earnings=date(2027, 3, 1),
            days_to_earnings=60,
            **kw,
        )

    def verdict_of(f: TickerFacts) -> Verdict:
        return verdict.baseline(f, rules, rubric=CFG).verdict

    assert verdict_of(base()) is Verdict.ADD
    assert verdict.baseline(base(), rules, rubric=CFG).reasons == [verdict.ADD_LABEL]
    assert verdict_of(base(vol_1y_pct=70.0)) is Verdict.WATCH  # a rubric WATCH caps at WATCH
    assert verdict_of(base(vol_1y_pct=None)) is Verdict.WATCH  # unmeasured is never a pass
    assert verdict_of(base(move_days_1y=25)) is Verdict.TOO_RISKY  # a REMOVE row
    # without a rubric the old behaviour stands
    assert verdict.baseline(base(vol_1y_pct=70.0), rules).verdict is Verdict.ADD


def _scan(rows: list[UniverseRow], tickers: list[TickerReport] | None = None) -> ScanReport:
    now = datetime(2026, 12, 11, 17, 30, tzinfo=UTC)
    return ScanReport(
        day=date(2026, 12, 11),
        generated_at=now,
        since=now - timedelta(days=7),
        tickers=tickers or [],
        universe=rows,
    )


def _row(symbol: str, f: TickerFacts, *, keeps: bool = False, **kw: object) -> UniverseRow:
    v, rows = member(f, **kw)
    return UniverseRow(
        symbol=symbol,
        verdict=v,
        rows=[{"name": r.name, "level": r.level, "text": r.text} for r in rows],  # type: ignore[misc]
        kept_by_operator=keeps,
        line=rubric.line(v, rows),
    )


def test_hood_shows_remove_kept_by_operator() -> None:
    cfg = CommunityRubricCfg(operator_keeps=["hood"])
    assert cfg.operator_keeps == ["HOOD"]
    row = _row("HOOD", facts(symbol="HOOD", move_days_1y=22), keeps="HOOD" in cfg.operator_keeps)
    assert row.verdict == "REMOVE"
    text = report.render_markdown(_scan([row]))
    assert "REMOVE (kept by operator)" in text
    assert "22 days of 8%+ moves" in text


def test_the_section_lists_every_member() -> None:
    rows = [
        _row("KEEPER", facts()),
        _row("WATCHED", facts(vol_1y_pct=70.0)),
        _row("DROPPED", facts(vol_1y_pct=90.0)),
    ]
    text = report.render_markdown(_scan(rows))
    assert "## Current universe" in text
    for symbol in ("KEEPER", "WATCHED", "DROPPED"):
        assert f"**{symbol}**" in text
    assert text.index("**DROPPED**") < text.index("**WATCHED**") < text.index("**KEEPER**")


def test_no_universe_means_no_section() -> None:
    assert "## Current universe" not in report.render_markdown(_scan([]))


def test_the_add_label_is_renamed() -> None:
    f = facts()
    ticker = TickerReport(
        tally=TickerTally(symbol="NEW"),
        facts=f.model_copy(update={"symbol": "NEW"}),
        baseline=verdict.Baseline(verdict=Verdict.ADD, reasons=[verdict.ADD_LABEL]),
    )
    text = report.render_markdown(_scan([], [ticker]))
    assert "passes the rubric, liquidity and IV/RV" in text
    assert "passes every check" not in text


def test_the_one_year_figures_from_daily_bars() -> None:
    closes = [100.0] * 100 + [50.0] * 100 + [100.0] * 100  # a -50% day, then a +100% day
    bars = pd.DataFrame(
        {"Close": closes, "Volume": [1e6] * 300}, index=pd.date_range("2025-01-01", periods=300)
    )
    f = TickerFacts(symbol="Z")
    metrics.price_facts(f, bars, 20, move_day_pct=8.0)
    assert f.worst_fall_1y_pct == pytest.approx(50.0)
    assert f.move_days_1y == 2.0  # both jumps are over 8% in log terms
    assert f.vol_1y_pct and f.vol_1y_pct > 0


def test_under_a_year_of_bars_is_unmeasured() -> None:
    bars = pd.DataFrame({"Close": [100.0] * 120, "Volume": [1e6] * 120})
    f = TickerFacts(symbol="Z")
    metrics.price_facts(f, bars, 20)
    assert f.vol_1y_pct is None and f.worst_fall_1y_pct is None and f.move_days_1y is None
    assert any("1-year" in n for n in f.notes)


def _seed(
    db,
    symbol: str,
    n: int,
    *,
    spread: float,
    oi: int,
    reasons: list[str],
    stage="generator",
    at: datetime | None = None,
) -> None:
    with db() as s:
        for i in range(n):
            s.add(
                RiskVerdictRow(
                    candidate_id=f"{symbol}{stage}{i}{len(reasons)}{spread}",
                    symbol=symbol,
                    verdict="reject",
                    stage=stage,
                    reasons=reasons,
                    liquidity={"bid": 1.0, "ask": 1.1, "spread_pct": spread, "open_interest": oi},
                    created_at=at or datetime.now(UTC).replace(tzinfo=None),
                )
            )


def test_wheel_tradability_counts_in_band_rows_that_pass_the_liquidity_rule(db) -> None:
    _seed(db, "AAA", 30, spread=3.0, oi=500, reasons=[])  # passes
    _seed(db, "AAA", 10, spread=25.0, oi=500, reasons=["illiquid_spread_wide"])  # in band, fails
    _seed(db, "AAA", 40, spread=3.0, oi=500, reasons=["delta_out_of_range"])  # out of band
    _seed(db, "AAA", 5, spread=3.0, oi=500, reasons=["dte_out_of_range"])  # out of band
    _seed(db, "BBB", 3, spread=3.0, oi=50, reasons=[])  # open interest too low
    got = book.wheel_tradability(["aaa", "BBB", "CCC"])
    assert got["AAA"] == (0.75, 40)
    assert got["BBB"] == (0.0, 3)
    assert got["CCC"] == (None, 0)


def test_gate_activity_is_the_share_of_sessions_with_a_risk_gate_row(db) -> None:
    now = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)
    days = [now - timedelta(days=d) for d in (0, 1, 4, 5)]  # Fri, Thu, Mon, Sun(skipped)
    for i, day in enumerate(days):
        _seed(
            db,
            "AAA",
            1,
            spread=1.0,
            oi=1,
            reasons=[f"r{i}"],
            stage="risk_gate",
            at=day.replace(tzinfo=None),
        )
    _seed(
        db, "BBB", 1, spread=1.0, oi=1, reasons=[], stage="risk_gate", at=now.replace(tzinfo=None)
    )
    got = book.gate_activity(["AAA", "BBB", "CCC"], 30, now=now)
    assert got["AAA"] == 1.0  # the three weekday sessions on record
    assert got["BBB"] == pytest.approx(1 / 3)
    assert got["CCC"] == 0.0
    assert book.gate_activity(["AAA"], 30, now=now + timedelta(days=400)) == {"AAA": None}
