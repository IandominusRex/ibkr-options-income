"""Mastermind B1 Task 24: the cut reads its rung; live startup, breaker and EOD demotion (R-G6).

The sender passes a plain bool into ``cut_applies``; the engine imports nothing new. Startup, the
intraday cycle and the EOD run each demote and send one notice."""

from __future__ import annotations

import inspect
import json
from datetime import date, datetime, timedelta

import pytest

from src.common.config import ClaudeCutCfg, get_config
from src.engine.regime_limits import cut_applies
from src.notify import approval_service
from src.orchestrator import eod_report
from src.storage import claude_rungs as cr
from src.storage import run_boundary
from src.storage.models import DecisionEpisodeRow, SizingActionRow
from src.storage.system_settings import get_setting_strict, set_halted, set_setting
from tests.test_claude_cut import _csp, _Harness, _review
from tests.test_episodes import (
    BOUNDARY_AT,
    DAY,
    _entry,
    _outcome,
    _roll_setup,
    _rows,
)
from tests.test_episodes import _review as _stored_review

CFG = ClaudeCutCfg()


@pytest.fixture(autouse=True)
def _trading_db(db):  # noqa: ANN001
    return db


@pytest.fixture()
def h(db, monkeypatch) -> _Harness:  # noqa: ANN001
    monkeypatch.setitem(get_config().risk, "claude_cut", {})  # the shipped defaults
    return _Harness(db, monkeypatch)


@pytest.fixture()
def notices(monkeypatch) -> list[str]:  # noqa: ANN001
    sent: list[str] = []

    async def fake(text: str, *, thread: str = "account") -> bool:
        sent.append(text)
        return True

    import src.notify.notices as notices_mod

    monkeypatch.setattr(notices_mod, "send_notice", fake)
    return sent


def _live(monkeypatch) -> None:  # noqa: ANN001
    cfg = cr.get_config().model_copy(deep=True)
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: True))
    monkeypatch.setattr(cr, "get_config", lambda: cfg)


# --------------------------------------------------------------------------- #
# The cut reads its rung
# --------------------------------------------------------------------------- #


def test_cut_applies_checks_the_rung_first() -> None:
    kw = {"zeroed_today": 0, "reviewed_today": 0, "cfg": CFG}
    assert cut_applies(is_live=False, **kw) == (True, None)  # the default: unchanged
    assert cut_applies(is_live=False, rung_applied=True, **kw) == (True, None)
    assert cut_applies(is_live=False, rung_applied=False, **kw) == (False, "rung_r0")
    # first: before record-only (live) and before the breaker
    assert cut_applies(is_live=True, rung_applied=False, **kw) == (False, "rung_r0")
    tripped = {"zeroed_today": 9, "reviewed_today": 9, "cfg": CFG}
    assert cut_applies(is_live=False, rung_applied=False, **tripped) == (False, "rung_r0")
    assert cut_applies(is_live=False, **tripped) == (False, "breaker")


async def test_a_cut_at_r0_is_recorded_not_applied(h) -> None:  # noqa: ANN001
    assert cr.demote("cut", source="operator", reason="test") is True
    assert await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)]) is True
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10  # the system's own size goes out
    assert h.actions("claude_cut") == []
    (row,) = h.actions("claude_cut_unapplied")
    assert row.reason.startswith("rung_r0:")
    assert "Claude suggested 3" in row.reason and (
        row.deterministic_contracts,
        row.sent_contracts,
    ) == (
        10,
        10,
    )


async def test_a_cut_to_zero_at_r0_still_sends_the_order(h) -> None:  # noqa: ANN001
    cr.demote("cut", source="breaker", reason="test")
    await h.queue([_csp("c1", contracts=5)], [_review("c1", 0)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 5
    (row,) = h.actions("claude_cut_unapplied")
    assert row.reason.startswith("rung_r0:") and "Claude suggested 0" in row.reason


async def test_a_cut_at_r1_applies_as_before(h) -> None:  # noqa: ANN001
    assert cr.get_rung("cut").rung == "R1"  # unstored: the shipped rung
    assert await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)]) is True
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 3
    (row,) = h.actions("claude_cut")
    assert (row.deterministic_contracts, row.sent_contracts) == (10, 3)
    assert h.actions("claude_cut_unapplied") == []


async def test_an_unreadable_rung_row_reads_r0_in_the_sender(h, monkeypatch) -> None:  # noqa: ANN001
    def boom(key: str) -> str | None:
        raise RuntimeError("db gone")

    monkeypatch.setattr(cr, "get_setting_strict", boom)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)])
    (order,) = h.orders()
    assert (
        order.snapshot["contracts"] == 10
    )  # an authority record that cannot be read grants nothing


# --------------------------------------------------------------------------- #
# Live startup
# --------------------------------------------------------------------------- #


async def test_live_startup_demotes_and_notifies(monkeypatch, notices) -> None:  # noqa: ANN001
    _live(monkeypatch)
    assert await approval_service._enforce_live_rungs_at_startup() == ["cut"]
    assert cr.get_rung("cut").rung == "R0" and cr.get_rung("cut").source == "startup"
    assert notices == ["Live startup: Claude rung(s) cut demoted to R0 (no evidence or apply_live)"]
    assert await approval_service._enforce_live_rungs_at_startup() == []  # nothing left to demote
    assert len(notices) == 1


async def test_paper_startup_demotes_nothing_and_says_nothing(notices) -> None:  # noqa: ANN001
    assert await approval_service._enforce_live_rungs_at_startup() == []
    assert cr.get_rung("cut").rung == "R1" and notices == []


def test_the_service_checks_the_rungs_right_after_the_autonomy_evidence() -> None:
    src = inspect.getsource(approval_service._run_service)
    assert src.index("enforce_live_autonomy_evidence(") < src.index(
        "_enforce_live_rungs_at_startup("
    )


# --------------------------------------------------------------------------- #
# Breakers
# --------------------------------------------------------------------------- #


async def test_a_breaker_halt_demotes_on_the_next_cycle(notices) -> None:  # noqa: ANN001
    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    assert await approval_service._demote_rungs_on_breaker() == []  # nothing tripped
    assert notices == []
    set_halted(True, "Daily mark-to-market loss", source="breaker")
    assert await approval_service._demote_rungs_on_breaker() == ["repair"]
    assert cr.get_rung("repair").rung == "R0" and cr.get_rung("repair").source == "breaker"
    assert cr.get_rung("cut").rung == "R1"  # reducing: kept
    assert notices == ["Breaker: Claude rung(s) repair demoted to R0"]
    assert await approval_service._demote_rungs_on_breaker() == []  # idempotent, one notice
    assert len(notices) == 1


def test_the_intraday_loop_syncs_breaker_demotions_every_cycle() -> None:
    src = inspect.getsource(approval_service._intraday_scan_loop)
    assert "_demote_rungs_on_breaker()" in src
    assert src.index("_demote_rungs_on_breaker()") < src.index("# 2. Fresh scan")


# --------------------------------------------------------------------------- #
# The EOD run
# --------------------------------------------------------------------------- #

TODAY = date(2026, 12, 31)


def _boundary() -> None:
    run_boundary.mark_boundary(2, BOUNDARY_AT, 588_867.0, "Run 1 liquidated")


def _seed_entry(
    db,  # noqa: ANN001
    n: int,
    *,
    baseline_value: float = 200.0,
    claude_value: float = 0.0,
    applied: bool = True,
    cluster_day: date | None = None,
    claude_pick: str = "0",
) -> None:
    """One resolved entry episode on its own ET day: the baseline sends 2 contracts and earns
    *baseline_value*, Claude's cut to 0 earns *claude_value*."""
    day = cluster_day or date(2026, 11, 19) + timedelta(days=n)
    with db() as s:
        s.add(
            DecisionEpisodeRow(
                episode_key=f"entry:c{n}:{day.isoformat()}",
                kind="entry",
                run=2,
                day=day,
                cluster=day.isoformat(),
                underlying="XYZ",
                ref=f"c{n}",
                baseline="2",
                claude_pick=claude_pick,
                dumb_pick="2",
                skip_pick="0",
                size=2,
                inputs={"applied": applied},
                window={},
                menu={
                    "0": [claude_value, claude_value],
                    "1": [baseline_value / 2, baseline_value / 2],
                    "2": [baseline_value, baseline_value],
                },
                ru=10.0,
                resolved_at=datetime(2026, 12, 1),
            )
        )


async def test_the_eod_demotes_on_the_posterior(db, notices) -> None:  # noqa: ANN001
    _boundary()
    for n in range(25):  # Claude's cut lost against the baseline every time
        _seed_entry(db, n)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["cut"]
    state = cr.get_rung("cut")
    assert state.rung == "R0" and state.source == "posterior"
    (text,) = notices
    assert "cut" in text and "P(effect < 0)" in text and "25 clusters" in text


async def test_the_eod_does_not_demote_under_twenty_clusters(db, notices) -> None:  # noqa: ANN001
    _boundary()
    for n in range(19):
        _seed_entry(db, n)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("cut").rung == "R1" and notices == []


async def test_days_where_claude_agreed_are_not_zero_effect_clusters(db, notices) -> None:  # noqa: ANN001
    """Review I4: the pre-registered rule counts applications (a cut is a cluster with an effect).
    Twenty review days with three tiny losing cuts among them is three clusters, not twenty."""
    _boundary()
    for n in range(20):
        if n < 3:
            _seed_entry(db, n, baseline_value=1.0)  # a cut costing $1 against the baseline
        else:
            _seed_entry(db, n, claude_pick="2")  # Claude agreed with the baseline: no effect
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("cut").rung == "R1" and notices == []


async def test_twenty_departing_clusters_that_mostly_lose_still_demote(db, notices) -> None:  # noqa: ANN001
    _boundary()
    for n in range(20):
        _seed_entry(db, n, baseline_value=100.0 if n < 17 else -100.0)  # 17 losing cuts, 3 saves
        _seed_entry(
            db, n + 100, claude_pick="2", cluster_day=date(2026, 11, 19) + timedelta(days=n)
        )
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["cut"]
    assert cr.get_rung("cut").source == "posterior"


async def test_the_eod_does_not_demote_a_lever_that_wins(db, notices) -> None:  # noqa: ANN001
    _boundary()
    for n in range(25):
        _seed_entry(db, n, baseline_value=100.0, claude_value=150.0)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("cut").rung == "R1"


async def test_the_eod_tail_rule(db, notices) -> None:  # noqa: ANN001
    _boundary()
    _seed_entry(db, 0, baseline_value=3_000.0)  # one applied cut losing $3,000 vs the baseline
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["cut"]
    assert cr.get_rung("cut").source == "tail"
    (text,) = notices
    assert "$3,000" in text and "$2,500" in text


async def test_a_loss_that_was_not_applied_does_not_trip_the_tail(db, notices) -> None:  # noqa: ANN001
    _boundary()
    _seed_entry(db, 0, baseline_value=3_000.0, applied=False)  # recorded, never sent
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("cut").rung == "R1" and notices == []


async def test_the_eod_reads_the_configured_tail_limit(db, notices, monkeypatch) -> None:  # noqa: ANN001
    _boundary()
    _seed_entry(db, 0, baseline_value=3_000.0)
    monkeypatch.setattr(get_config().claude.rungs, "tail_demotion_usd", 5_000.0)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []


async def test_the_eod_demotes_a_changing_lever_on_a_breaker(db, notices) -> None:  # noqa: ANN001
    _boundary()
    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    set_halted(True, "Daily mark-to-market loss", source="breaker")
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["repair"]
    assert notices == ["Breaker: Claude rung(s) repair demoted to R0"]


async def test_without_a_run_two_boundary_the_eod_reads_no_record(db, notices) -> None:  # noqa: ANN001
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("cut").rung == "R1"


async def test_the_exits_lever_is_not_touched_while_it_is_r0(db, notices) -> None:  # noqa: ANN001
    _boundary()
    assert cr.get_rung("exits").rung == "R0"
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert get_setting_strict("claude_rung:exits") is None  # nothing was written for it


def test_the_eod_run_checks_the_rungs_after_the_episodes_are_valued() -> None:
    src = inspect.getsource(eod_report.run)
    assert src.index("resolve_episodes(") < src.index("_demote_rungs_from_the_record(")


# --------------------------------------------------------------------------- #
# inputs["applied"]
# --------------------------------------------------------------------------- #


def _action(db, cid: str, kind: str, deterministic: int, sent: int) -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            SizingActionRow(
                candidate_id=cid,
                underlying="XYZ",
                strategy="cash_secured_put",
                right="P",
                strike=95.0,
                expiry=date(2026, 12, 4),
                premium=2.0,
                kind=kind,
                regime="normal",
                deterministic_contracts=deterministic,
                sent_contracts=sent,
                reason="x",
                action_day=DAY,
                record_key=f"{cid}:{kind}",
            )
        )


def test_an_entry_episode_records_whether_the_cut_was_applied(db) -> None:  # noqa: ANN001
    from src.claude.eval.episodes import record_episodes

    _boundary()
    for cid, symbol in (("applied", "AAA"), ("recorded", "BBB"), ("kept", "CCC"), ("none", "DDD")):
        _entry(db, cid, symbol=symbol, contracts=3)
        _stored_review(db, cid, max_contracts=1, outcome_id=_outcome(db, ref="r1"))
    _action(db, "applied", "claude_cut", 3, 1)  # sent below the deterministic size
    _action(db, "recorded", "claude_cut_unapplied", 3, 3)  # a record-only cut (live, or R0)
    _action(db, "kept", "claude_cut", 3, 3)  # a later review kept the deterministic size
    assert record_episodes(DAY) == 4
    applied = {r.ref: r.inputs["applied"] for r in _rows(db)}
    assert applied == {"applied": True, "recorded": False, "kept": False, "none": False}


def test_a_roll_episode_is_never_applied_in_b1(db) -> None:  # noqa: ANN001
    from src.claude.eval.episodes import record_episodes

    _boundary()
    _roll_setup(db)
    assert record_episodes(DAY) == 1
    (row,) = _rows(db)
    assert row.kind == "roll" and row.inputs["applied"] is False


def test_a_cut_on_another_day_is_not_this_days_applied(db) -> None:  # noqa: ANN001
    from src.claude.eval.episodes import record_episodes

    _boundary()
    _entry(db, "c1")
    _stored_review(db, "c1", max_contracts=1, outcome_id=_outcome(db))
    with db() as s:
        s.add(
            SizingActionRow(
                candidate_id="c1",
                underlying="XYZ",
                strategy="cash_secured_put",
                right="P",
                strike=95.0,
                expiry=date(2026, 12, 4),
                premium=2.0,
                kind="claude_cut",
                regime="normal",
                deterministic_contracts=3,
                sent_contracts=1,
                reason="x",
                action_day=DAY - timedelta(days=1),
                record_key="c1:yesterday",
            )
        )
    record_episodes(DAY)
    (row,) = _rows(db)
    assert row.inputs["applied"] is False


def test_the_applied_flag_reaches_the_loaded_episode(db) -> None:  # noqa: ANN001
    from src.claude.eval.episodes import load_all, worst_applied_loss

    _seed_entry(db, 0, baseline_value=300.0, applied=True)
    _seed_entry(db, 1, baseline_value=900.0, applied=False)
    loaded = load_all("entry", date(2026, 11, 1), TODAY)
    assert [item.applied for item in loaded] == [True, False]
    assert worst_applied_loss(loaded) == 300.0  # the unapplied $900 is not an applied loss
    assert worst_applied_loss([]) is None
    assert worst_applied_loss(loaded[1:]) is None
