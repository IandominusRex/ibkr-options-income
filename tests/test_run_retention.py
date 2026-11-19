"""Run 2 foundations Task 5: run-scoped retention and a permanent verdict rollup (R-A6)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from src.storage import run_boundary as rb
from src.storage.db import session_scope
from src.storage.models import (
    EnvelopeSnapshotRow,
    PortfolioSnapshotRow,
    RiskVerdictDailyRow,
    RiskVerdictRow,
)
from src.storage.portfolio_snapshots import prune_portfolio_snapshots
from src.storage.risk_verdicts import purge_old_risk_verdicts, rollup_daily

NOW = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _boundaries() -> None:
    rb.mark_boundary(1, datetime(2026, 6, 22, 20, 0, tzinfo=UTC), 787_576.0)
    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)


def _snap(at: datetime) -> PortfolioSnapshotRow:
    return PortfolioSnapshotRow(
        captured_at=at.replace(tzinfo=None),
        source="monitor",
        account={"net_liquidation": 1.0},
        positions=[],
    )


def _verdict(
    at: datetime, *, stage: str = "generator", reasons: list[str] | None = None, verdict="reject"
) -> RiskVerdictRow:
    return RiskVerdictRow(
        candidate_id="c",
        verdict=verdict,
        stage=stage,
        reasons=reasons or [],
        created_at=at.replace(tzinfo=None),
    )


def _count(model) -> int:
    with session_scope() as s:
        return len(s.execute(select(model)).scalars().all())


def test_snapshots_at_or_after_the_floor_survive_pruning() -> None:
    _boundaries()
    with session_scope() as s:
        s.add_all(
            _snap(datetime(y, m, d, 15, 0))
            for y, m, d in ((2026, 6, 1), (2026, 7, 1), (2026, 11, 19))
        )
    assert prune_portfolio_snapshots(30, now=NOW) == 1
    with session_scope() as s:
        left = sorted(
            r.captured_at.date() for r in s.execute(select(PortfolioSnapshotRow)).scalars()
        )
    assert left == [date(2026, 7, 1), date(2026, 11, 19)]


def test_without_a_boundary_the_day_rule_stands() -> None:
    with session_scope() as s:
        s.add_all(
            _snap(at)
            for at in (NOW - timedelta(days=45), NOW - timedelta(days=31), NOW - timedelta(days=5))
        )
    assert prune_portfolio_snapshots(30, now=NOW) == 2
    assert _count(PortfolioSnapshotRow) == 1


def test_generator_rows_keep_14_days_other_stages_keep_the_run() -> None:
    rb.mark_boundary(1, NOW - timedelta(days=60), 1.0)
    old = NOW - timedelta(days=20)
    with session_scope() as s:
        s.add_all([_verdict(old, stage="generator"), _verdict(old, stage="risk_gate")])
    assert purge_old_risk_verdicts(14, now=NOW) == 1
    with session_scope() as s:
        assert [r.stage for r in s.execute(select(RiskVerdictRow)).scalars()] == ["risk_gate"]


def test_the_daily_rollup_counts_every_reason_before_pruning() -> None:
    day = datetime(2026, 11, 10, 15, 0, tzinfo=UTC)
    with session_scope() as s:
        s.add_all(
            [
                _verdict(day, reasons=["shock_budget"]),
                _verdict(day, reasons=["shock_budget", "iv_rank_low"]),
                _verdict(day, reasons=["iv_rank_low"]),
                _verdict(day, stage="passed", verdict="pass"),
            ]
        )
    assert rollup_daily(date(2026, 11, 11)) == 3
    with session_scope() as s:
        got = {
            (r.day, r.stage, r.reason): r.n
            for r in s.execute(select(RiskVerdictDailyRow)).scalars()
        }
    assert got == {
        (date(2026, 11, 10), "generator", "shock_budget"): 2,
        (date(2026, 11, 10), "generator", "iv_rank_low"): 2,
        (date(2026, 11, 10), "passed", "pass"): 1,
    }
    assert rollup_daily(date(2026, 11, 11)) == 0  # a day already rolled up adds nothing
    assert _count(RiskVerdictDailyRow) == 3
    # today (not yet over) is never rolled up
    with session_scope() as s:
        s.add(_verdict(datetime(2026, 11, 11, 15, 0, tzinfo=UTC), reasons=["x"]))
    assert rollup_daily(date(2026, 11, 11)) == 0


def test_a_failed_rollup_reads_none_and_the_retention_skips_the_purge(monkeypatch) -> None:
    """Review M2: a rollup that failed must not be followed by the purge of its source rows."""
    from src.orchestrator.eod_report import _retention_step
    from src.storage import risk_verdicts as rv

    old = datetime(2026, 11, 10, 15, 0, tzinfo=UTC)
    with session_scope() as s:
        s.add(_verdict(old, reasons=["shock_budget"]))
    with monkeypatch.context() as m:
        m.setattr(rv, "session_scope", lambda: (_ for _ in ()).throw(OSError("locked")))
        assert rollup_daily(date(2026, 11, 11)) is None
    purged: list[int] = []
    monkeypatch.setattr(rv, "rollup_daily", lambda upto: None)
    monkeypatch.setattr(rv, "purge_old_risk_verdicts", lambda *a, **k: purged.append(1) or 0)
    _retention_step(date(2027, 3, 1))
    assert purged == []  # skipped
    assert _count(RiskVerdictRow) == 1
    monkeypatch.setattr(rv, "rollup_daily", lambda upto: 0)  # nothing to roll up: purge runs
    _retention_step(date(2027, 3, 1))
    assert purged == [1]


def test_envelope_snapshots_are_never_pruned() -> None:
    from src.orchestrator.eod_report import _retention_step

    _boundaries()
    with session_scope() as s:
        s.add(
            EnvelopeSnapshotRow(
                captured_at=datetime(2025, 1, 1),
                source="live",
                enforce="on",
                measured=True,
                s10=1.0, s20=1.0, g10=1.0, p20=1.0, t20=1.0, s_smh=1.0, s10_vol10=1.0,
                s10_net=1.0, s20_net=1.0, g10_net=1.0, p20_net=1.0, t20_net=1.0,
                s_smh_net=1.0, s10_vol10_net=1.0, uew=1.0,
            )
        )  # fmt: skip
        s.add(_verdict(datetime(2026, 11, 10, 15, 0, tzinfo=UTC), reasons=["shock_budget"]))
    _retention_step(date(2027, 3, 1))
    assert _count(EnvelopeSnapshotRow) == 1
    assert _count(RiskVerdictDailyRow) == 1  # the step rolled the day up before pruning
