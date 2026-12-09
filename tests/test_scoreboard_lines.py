"""Run 2 foundations Task 14: the scoreboard headline, the protection-status line, the EOD order."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.common.scoreboard_types import MandateState
from src.notify import formatters as fm
from src.reporting.scoreboard import Scoreboard
from src.storage import envelope_switches as sw
from src.storage.models import RiskVerdictDailyRow

TODAY = date(2026, 11, 20)


def _board(**kw) -> Scoreboard:
    base = dict(
        run=2,
        start=date(2026, 11, 18),
        today=TODAY,
        nlv_usd=595_000.0,
        return_pct=1.2,
        bench_return_pct=0.8,
        excess_pct=0.4,
        drawdown_pct=0.6,
        bench_drawdown_pct=0.4,
        mandate=MandateState("in", None, 0.62, 20, 0.6, 0.4),
    )
    base.update(kw)
    return Scoreboard(**base)  # type: ignore[arg-type]


def test_the_headline_leads_with_return_drawdown_mandate() -> None:
    lines = fm.format_scoreboard_lines(_board())
    assert lines[:3] == [
        "NLV +1.2% vs 50/50 +0.8% (excess +0.4 pts)",
        "Drawdown 0.6% (benchmark 0.4%)",
        "Against the market: within limits (beta 0.62 over 20 sessions)",
    ]
    breach = _board(
        drawdown_pct=5.0,
        bench_drawdown_pct=3.0,
        mandate=MandateState("breach", "drawdown", None, None, 5.0, 3.0),
    )
    assert fm.format_scoreboard_lines(breach)[2] == (
        "Against the market: OVER THE LIMIT, has fallen further than the market "
        "(drawdown 5.0% vs 1.1 x 3.0% + 1.0)"
    )
    beta = _board(mandate=MandateState("breach", "beta", 1.3, 20, 0.6, 0.4))
    assert fm.format_scoreboard_lines(beta)[2] == (
        "Against the market: OVER THE LIMIT, swings more than the market "
        "(beta 1.30 over 20 sessions, above 1.0)"
    )


def test_an_unmeasured_run_says_so_and_a_negative_return_carries_a_minus() -> None:
    lines = fm.format_scoreboard_lines(Scoreboard(None, None, TODAY))
    assert lines[0].startswith("NLV not measured") and lines[2] == "Against the market: not measured yet"
    down = fm.format_scoreboard_lines(_board(return_pct=-2.0, excess_pct=-2.8))
    assert down[0] == "NLV −2.0% vs 50/50 +0.8% (excess −2.8 pts)"
    no_beta = fm.format_scoreboard_lines(
        _board(mandate=MandateState("in", None, None, None, 0.6, 0.4))
    )
    assert no_beta[2] == "Against the market: within limits (beta not measured)"


def test_premium_is_secondary_and_labelled() -> None:
    from tests.test_eod import _make_eod_summary

    lines = fm.format_scoreboard_lines(_board())
    text = fm.format_eod_summary(
        _make_eod_summary(realized_pnl=142.5), None, scoreboard=lines, protection="PROTECT"
    )
    label = "premium booked (assignments book zero)"
    assert label in text and "+$142" in text
    assert text.index(fm._md(lines[0])) < text.index("PROTECT") < text.index(label)
    # without a scoreboard the message reads as before, the premium line still labelled
    assert label in fm.format_eod_summary(_make_eod_summary(), None)


@pytest.fixture()
def _db(db):
    return db


def test_protection_status_lists_every_protection(_db) -> None:
    sw.set_switch("stacking_rule", "on", source="cli")
    sw.set_switch("slow_breaker", "15", source="cli")
    with _db() as s:
        s.add(
            RiskVerdictDailyRow(
                day=date(2026, 11, 10), stage="risk_gate", reason="shock_budget", n=3
            )
        )
        s.add(
            RiskVerdictDailyRow(day=date(2026, 11, 12), stage="risk_gate", reason="s20_budget", n=1)
        )
        s.add(
            RiskVerdictDailyRow(
                day=date(2026, 11, 9), stage="generator", reason="stacking_halve", n=2
            )
        )
    items = sw.protection_statuses()
    assert [i.name for i in items] == [
        "envelope enforce",
        "slow breaker",
        "stacking rule",
        "group cap",
        "leveraged sleeve",
        "repair proposals",
        "hedge bridge",
        "LES",
    ]
    by = {i.name: i for i in items}
    assert by["stacking rule"].value == "on" and by["stacking rule"].last_fired == date(2026, 11, 9)
    assert by["stacking rule"].changed_at is not None
    assert by["slow breaker"].value == "on (15%)"
    assert by["envelope enforce"].value == "record" and by["envelope enforce"].changed_at is None
    assert by["envelope enforce"].last_fired == date(2026, 11, 12)
    assert by["group cap"].value == "off" and by["group cap"].last_fired is None
    assert by["LES"].value == "record" and by["repair proposals"].value == "on"
    assert by["hedge bridge"].value == "off" and by["hedge bridge"].last_fired is None


def test_protection_fires_read_the_recent_verdicts_too_and_the_other_records(_db) -> None:
    import json

    from src.storage.models import LesSignalRow, RepairProposalRow, RiskVerdictRow
    from src.storage.system_settings import set_setting

    with _db() as s:
        s.add(
            RiskVerdictRow(
                candidate_id="c1",
                verdict="reject",
                reasons=["tech_linked_cap"],
                stage="risk_gate",
                created_at=datetime(2026, 11, 19, 15, 0),
            )
        )
        s.add(
            RepairProposalRow(
                day=date(2026, 11, 18), kind="trim", symbol="X", detail="",
                s10_before=1.0, s10_after=1.0, uew_before=1.0, uew_after=1.0,
                s10_limit=1.0, uew_limit=1.0, payload={},
            )
        )  # fmt: skip
        s.add(
            LesSignalRow(
                asof=date(2026, 11, 17), index_symbol="QQQ", trend_up=False, pullback=False,
                washout=False, trend_break=True, tier_pct=0.0, reasons=[],
            )
        )  # fmt: skip
    set_setting(
        "slow_breaker_tripped",
        json.dumps({"tripped": True, "at": "2026-11-16T15:00:00+00:00"}),
    )
    by = {i.name: i for i in sw.protection_statuses()}
    assert by["group cap"].last_fired == date(2026, 11, 19)
    assert by["repair proposals"].last_fired == date(2026, 11, 18)
    assert by["LES"].last_fired == date(2026, 11, 17)
    assert by["slow breaker"].last_fired == date(2026, 11, 16)


def test_the_protection_line_names_state_and_dates() -> None:
    items = [
        sw.ProtectionStatus(
            "envelope enforce", "on", datetime(2026, 11, 19, 5, 8, tzinfo=UTC), date(2026, 11, 12)
        ),
        sw.ProtectionStatus("group cap", "off", None, None),
    ]
    text = fm.format_protection_status(items)
    assert (
        "envelope enforce: on" in text and "changed Nov 19" in text and "last fired Nov 12" in text
    )
    assert "group cap: off" in text and "last fired never" in text
