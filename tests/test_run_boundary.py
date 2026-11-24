"""Run 2 foundations Tasks 1-2: run boundaries, the glide reset and anchor, the slow re-window."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.envelope_types import ShockResult
from src.storage import envelope_state as st
from src.storage import envelope_switches as sw
from src.storage import run_boundary as rb
from src.storage import slow_breaker
from src.storage.system_settings import get_setting_strict, set_setting

RUN2_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def test_mark_writes_the_boundary_with_its_et_date() -> None:
    b = rb.mark_boundary(2, RUN2_AT, 588_867.0, "Run 1 liquidated")
    assert (b.run, b.day, b.nlv_usd) == (2, date(2026, 11, 18), 588_867.0)
    assert b.at == RUN2_AT and rb.current() == b


def test_a_boundary_is_never_rewritten_or_out_of_order() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    for run, at in (
        (2, RUN2_AT + timedelta(days=1)),
        (3, RUN2_AT),
        (1, RUN2_AT + timedelta(days=1)),
    ):
        with pytest.raises(ValueError):
            rb.mark_boundary(run, at, 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT.replace(tzinfo=None) + timedelta(days=1), 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT + timedelta(days=1), 0.0)


def test_retention_floor_is_the_previous_runs_start() -> None:
    assert rb.retention_floor() is None
    run1 = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)
    rb.mark_boundary(1, run1, 787_576.0)
    assert rb.retention_floor() == run1
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert rb.retention_floor() == run1


def test_the_cli_marks_only_with_yes_and_show_prints_every_row(capsys) -> None:
    from scripts import run_boundary as cli

    assert cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867"]) == 1
    assert rb.current() is None  # without --yes nothing is written
    assert (
        cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867", "--yes"])
        == 0
    )
    assert cli.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "run 2" in out and "2026-11-18" in out and "588,867" in out


def _flat(s10: float = 0.0, uew: float = 0.0) -> ShockResult:
    return ShockResult(
        s10=s10, s20=2 * s10, g10=s10, p20=2 * s10, t20=s10, s_smh=s10, s10_vol10=s10,
        s10_net=s10, s20_net=2 * s10, g10_net=s10, p20_net=2 * s10, t20_net=s10, s_smh_net=s10,
        s10_vol10_net=s10, uew=uew,
    )  # fmt: skip


def test_the_glide_starts_at_the_run_boundary_flat_at_the_target() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    sw.set_switch("envelope_enforce", "on", source="cli")
    rec = st.start_glide(_flat(0.3, 0.05), date(2026, 11, 20))
    assert rec.start_date == date(2026, 11, 18)
    assert (rec.s10_start, rec.uew_start) == (15.0, 1.25)


def test_reset_glide_removes_the_record_and_the_next_start_rewrites_it() -> None:
    sw.set_switch("envelope_enforce", "on", source="cli")
    old = st.start_glide(_flat(24.0, 1.4), date(2026, 11, 17))
    assert old.s10_start == 24.0
    assert st.reset_glide() == old
    assert st.load_glide() is None and get_setting_strict(st.GLIDE_KEY) is None
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert st.start_glide(_flat(0.0), date(2026, 11, 19)).s10_start == 15.0
    assert st.reset_glide() is not None and st.reset_glide() is None


def test_reset_glide_refuses_above_target_without_the_flag(monkeypatch, capsys) -> None:
    from scripts import envelope as cli

    sw.set_switch("envelope_enforce", "on", source="cli")
    st.start_glide(_flat(24.0, 1.4), date(2026, 11, 17))
    st.save_snapshot(_flat(23.0, 1.3), source="live", enforce="on", measured=True,
                     s10_limit=24.0, uew_limit=1.4, t20_limit=None)  # fmt: skip
    assert cli.main(["reset-glide"]) == 1  # no --yes
    assert cli.main(["reset-glide", "--yes"]) == 1  # live S10 23% > 15% target
    assert st.load_glide() is not None
    assert cli.main(["reset-glide", "--yes", "--allow-above-target"]) == 0
    assert st.load_glide() is None


def test_rewindow_restarts_the_window_without_a_trip() -> None:
    stamp = slow_breaker.rewindow(RUN2_AT)
    assert stamp == RUN2_AT and slow_breaker.reset_at() == RUN2_AT
    assert not slow_breaker.is_tripped()
    state = json.loads(get_setting_strict(slow_breaker.KEY) or "{}")
    assert state["rewindow"] is True


def test_rewindow_refuses_while_tripped() -> None:
    set_setting(slow_breaker.KEY, json.dumps({"tripped": True, "at": "x"}))
    with pytest.raises(ValueError):
        slow_breaker.rewindow(RUN2_AT)
    assert slow_breaker.is_tripped()


def test_the_cli_rewindow_takes_an_instant(capsys) -> None:
    from scripts import envelope as cli

    assert cli.main(["rewindow-slow-breaker", "--at", "2026-11-18T18:53:54Z"]) == 0
    assert slow_breaker.reset_at() == RUN2_AT


RUN1_AT = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)


def test_an_earlier_run_may_be_marked_after_a_later_one() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0, "Run 1 liquidated")
    b1 = rb.mark_boundary(1, RUN1_AT, 787_576.0, "Run 1 start")
    assert (b1.run, b1.day) == (1, date(2026, 6, 22))
    assert [b.run for b in rb.all_boundaries()] == [1, 2]
    assert rb.current() is not None and rb.current().run == 2  # current stays the newest run
    assert rb.retention_floor() == RUN1_AT


def test_an_inserted_run_must_keep_runs_and_instants_in_step() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    with pytest.raises(ValueError, match="already marked"):
        rb.mark_boundary(2, RUN1_AT, 1.0)
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(1, RUN2_AT + timedelta(days=1), 1.0)  # run 1 after run 2's instant
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(1, RUN2_AT, 1.0)  # the same instant
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(3, RUN1_AT, 1.0)  # run 3 before run 2
    assert [b.run for b in rb.all_boundaries()] == [2]
