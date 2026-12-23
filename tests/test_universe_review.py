"""Run 2 foundations Task 24: the universe review report (R-F1). Read-only, human-read."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from src.reporting import universe_review as ur
from src.storage.models import IVHistoryRow, PriceHistoryRow, RiskVerdictRow

TODAY = date(2026, 11, 19)


def _days(n: int, end: date = TODAY) -> list[date]:
    return [end - timedelta(days=i) for i in range(n - 1, -1, -1)]


def test_the_median_is_the_median_of_the_daily_ratios_over_paired_days() -> None:
    days = _days(150)
    rv = {d: 0.20 for d in days}
    iv = {d: 0.20 * (1.0 + (i % 5) * 0.1) for i, d in enumerate(days)}  # ratios 1.0 .. 1.4
    assert ur.iv_rv_median(iv, rv) == pytest.approx(1.2)
    # fewer than 120 paired days is unmeasured
    assert ur.iv_rv_median({d: iv[d] for d in days[:119]}, rv) is None
    # a day with no HV30 (or a non-positive one) is not paired
    assert ur.iv_rv_median(iv, {d: 0.0 for d in days}) is None


def test_hv30_of_a_known_series() -> None:
    closes = {d: 100.0 * (1.01 if i % 2 else 1.0) for i, d in enumerate(_days(40))}
    hv = ur.hv30_series(closes)
    assert len(hv) == 40 - 1 - 29
    assert all(v > 0 and math.isfinite(v) for v in hv.values())


def test_flags_follow_the_iv_rv_and_liquidity_rules() -> None:
    # 2026-12-23: the liquidity flag reads the share of sessions with a quote within the name's cap
    # (the third argument), not the share of quotes
    assert ur.flags_for(1.02, 0.9, 0.9) == ("iv_rv_below_1_05",)
    assert ur.flags_for(1.30, 0.65, 0.65) == ("liquidity_fail",)
    assert ur.flags_for(1.30, None, None) == ("unmeasured",)
    assert ur.flags_for(1.30, 0.70, 0.70) == ()  # a pass at exactly 70 percent
    assert ur.flags_for(None, 0.9, 0.9) == ("iv_rv_unmeasured",)


def test_liquidity_needs_twenty_quotes_and_seventy_percent_tight() -> None:
    tight = (1.00, 1.05)  # 4.9 percent of the mid
    wide = (1.00, 1.30)  # 26 percent of the mid
    share, counted = ur.liquidity([tight] * 19)
    assert (share, counted) == (None, 19)
    assert ur.flags_for(1.3, share, 1.0) == ("unmeasured",)
    share, counted = ur.liquidity([tight] * 13 + [wide] * 7)
    assert counted == 20 and share == pytest.approx(0.65)
    assert ur.flags_for(1.3, share, share) == ("liquidity_fail",)
    # a quote with no bid or ask, or a crossed one, is not counted
    share, counted = ur.liquidity([tight] * 20 + [(None, 1.0), (1.0, None), (2.0, 1.0)])
    assert counted == 20 and share == 1.0


def test_the_outside_share_check_is_one_third() -> None:
    tech = [f"T{i}" for i in range(12)]
    names = [f"T{i}" for i in range(12)] + [f"O{i}" for i in range(8)]  # 8 of 20 outside
    checks = ur.list_checks(names, tech)
    assert checks["outside_share_ok"] is True
    assert checks["tech_linked_share"] == pytest.approx(0.6)
    names = [f"T{i}" for i in range(14)] + [f"O{i}" for i in range(6)]  # 20 names, 6 outside
    tech = [f"T{i}" for i in range(14)]
    assert ur.list_checks(names, tech)["outside_share_ok"] is False
    assert ur.list_checks([], tech)["outside_share_ok"] is False


def _row(sym, cid, bid, ask, *, reasons=(), stage="generator", at=datetime(2026, 11, 10, 15, 0)):
    return RiskVerdictRow(
        candidate_id=cid,
        run_id="r",
        symbol=sym,
        verdict="reject",
        stage=stage,
        reasons=list(reasons),
        liquidity={"bid": bid, "ask": ask, "spread_pct": None, "open_interest": 500},
        created_at=at,
    )


def test_review_reads_a_name_from_the_database(db, monkeypatch) -> None:
    days = _days(300)
    with db() as s:
        for i, d in enumerate(days):
            # alternating 1 percent moves: a steady HV30 of about 16 percent
            s.add(
                PriceHistoryRow(
                    symbol="AAA",
                    obs_date=d,
                    open=100.0,
                    high=101.0,
                    low=99.0,
                    close=100.0 * (1.01 if i % 2 else 1.0),
                    volume=1.0,
                )
            )
            # IV about the same level as the realised vol: a ratio near 1.02
            s.add(IVHistoryRow(symbol="AAA", obs_date=d, iv=0.1627, flagged=False))
        # a flagged IV row never counts
        s.add(IVHistoryRow(symbol="AAA", obs_date=TODAY + timedelta(days=1), iv=9.0, flagged=True))
        for i in range(20):
            bid, ask = (1.00, 1.05) if i < 13 else (1.00, 1.40)
            s.add(_row("AAA", f"c{i}", bid, ask))
        # rows that are not the gate's in-band quotes never count
        s.add(_row("AAA", "oob", 1.00, 9.0, reasons=["delta_out_of_range"]))
        s.add(_row("AAA", "gate", 1.00, 9.0, stage="risk_gate"))
        s.add(_row("AAA", "old", 1.00, 9.0, at=datetime(2026, 8, 1, 15, 0)))
    monkeypatch.setattr(
        ur, "effective_universe", lambda: {"actively_wheeling": ["AAA"], "indexes": ["AAA", "BBB"]}
    )
    names, checks = ur.review(TODAY)
    by = {n.symbol: n for n in names}
    assert set(by) == {"AAA", "BBB"}
    a = by["AAA"]
    assert a.list_name == "actively_wheeling"
    assert a.iv_rv_median is not None and 0.9 < a.iv_rv_median < 1.2
    assert a.liquidity_quotes == 20 and a.liquidity_share == pytest.approx(0.65)
    # all 20 quotes sit in one ET session and 13 of them are tight: the session is tradable, so
    # the flag (which reads sessions since 2026-12-23) is not raised although 35% of the quotes
    # are wide
    assert a.sessions == 1 and a.session_share == 1.0
    assert "liquidity_fail" not in a.flags
    assert a.beta_spy is None  # no SPY history: the fallback beta is not shown as a measurement
    assert a.wheel_trades == 0 and a.wheel_pnl == 0.0
    assert by["BBB"].list_name == "indexes" and "unmeasured" in by["BBB"].flags
    assert checks["actively_wheeling"] == 1


def test_the_report_module_writes_nothing() -> None:
    text = Path(ur.__file__).read_text()
    for writer in (
        "session.add",
        "session.merge",
        "session.delete",
        "session.commit",
        "src.claude",
    ):
        assert writer not in text


def test_the_script_sorts_flagged_names_first_and_writes_a_file(tmp_path, monkeypatch) -> None:
    from scripts import universe_report as script

    names = [
        ur.NameReview("ZZZ", "watchlist", 1.4, 1.0, 1.1, 0.5, 0.9, 30, 2, 120.0, ()),
        ur.NameReview(
            "BBB",
            "would_own",
            1.0,
            None,
            None,
            None,
            None,
            3,
            0,
            0.0,
            ("iv_rv_below_1_05", "unmeasured"),
        ),
        ur.NameReview("AAA", "indexes", 1.4, 1.0, 1.1, 0.5, 0.9, 30, 0, 0.0, ()),
    ]
    checks = {"actively_wheeling": 3, "outside_share": 0.4, "outside_share_ok": True}
    text = script.render(names, checks, TODAY)
    order = [text.index(f"| {s} |") for s in ("BBB", "AAA", "ZZZ")]
    assert order == sorted(order)
    assert "n/a" in text and "ok" in text

    monkeypatch.setattr(script, "REPORT_DIR", tmp_path / "reports")
    monkeypatch.setattr(script, "review", lambda today: (names, checks))
    assert script.main(["--date", "2026-11-19"]) == 0
    assert (
        (tmp_path / "reports" / "universe_review_2026-11-19.md")
        .read_text()
        .startswith("# Universe")
    )


def test_liquidity_comes_from_the_generator_rows(db) -> None:
    with db() as s:
        for i in range(20):
            s.add(_row("AAA", f"a{i}", 1.00, 1.05))  # 20 tight quotes
        s.add(_row("AAA", "x", 1.00, 1.05, reasons=["dte_out_of_range"]))  # not in band
    quotes = ur._quotes(["AAA", "BBB"], TODAY)
    assert len(quotes["AAA"]) == 20 and "BBB" not in quotes
    share, counted = ur.liquidity(quotes["AAA"])
    assert (share, counted) == (1.0, 20)


def test_a_name_with_only_wide_quotes_fails(db, monkeypatch) -> None:
    with db() as s:
        for i in range(25):
            s.add(_row("WIDE", f"w{i}", 1.00, 1.60))  # 46 percent of the mid
    monkeypatch.setattr(ur, "effective_universe", lambda: {"indexes": ["WIDE"]})
    (name,), _ = ur.review(TODAY)
    assert name.liquidity_share == 0.0 and name.liquidity_quotes == 25
    assert "liquidity_fail" in name.flags
