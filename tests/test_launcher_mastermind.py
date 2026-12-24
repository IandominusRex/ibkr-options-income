"""Mastermind B2 Task 12: the launcher schedules the brief, the 08:45 check and the amendment
polls (spec §12; plan R-C7). Pure functions and fake processes only: the launcher is never run
and no process is spawned."""

from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import scripts.start as start
from src.common.config import MastermindCfg
from src.ops.host_power import SleepClock

_ET = ZoneInfo("America/New_York")

# 2026-12-07 is a Monday; 2026-12-04 the Friday before; 2026-12-05 a Saturday; 2026-12-25 a
# full-day holiday on a Friday.
MON = date(2026, 12, 7)
FRI = date(2026, 12, 4)
SAT = date(2026, 12, 5)
XMAS = date(2026, 12, 25)
ON = MastermindCfg(enabled=True)


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=_ET)


class _Proc:
    """A stand-in for subprocess.Popen: controllable poll/terminate/wait/kill."""

    def __init__(self, kind: str = "brief", *, ignores_sigterm: bool = False) -> None:
        self.kind = kind
        self.pid = 4242
        self.terminated = False
        self.killed = False
        self.running = True
        self.returncode = 0
        self._ignores_sigterm = ignores_sigterm

    def poll(self):
        return None if self.running else self.returncode

    def terminate(self):
        self.terminated = True
        if not self._ignores_sigterm:
            self.running = False

    def wait(self, timeout=None):
        if self.running:
            raise start.subprocess.TimeoutExpired(cmd="mastermind", timeout=timeout)
        return self.returncode

    def kill(self):
        self.killed = True
        self.running = False


class _Spawner:
    def __init__(self, **kw: bool) -> None:
        self.started: list[_Proc] = []
        self.plan_days: list[date | None] = []
        self._kw = kw

    def __call__(self, kind: str, plan_day: date | None = None) -> _Proc:
        # a retry passes its plan day by keyword (review C-1); the scheduled spawn passes none
        self.started.append(_Proc(kind, **self._kw))
        self.plan_days.append(plan_day)
        return self.started[-1]

    @property
    def kinds(self) -> list[str]:
        return [p.kind for p in self.started]


@pytest.fixture(autouse=True)
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "data" / "mastermind_scheduler_state.json"
    monkeypatch.setattr(start, "MASTERMIND_STATE_FILE", path)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    return path


def _due(now: datetime, state: dict | None = None, *, poll=None, clock=10_000.0, cfg=ON):
    return start._mastermind_due(now, state or {}, poll, clock, cfg)


def _tick(proc, started, state, poll, now: datetime, clock: float, spawn, cfg=ON, sleep=None):
    return start._mastermind_tick(
        proc,
        started,
        state,
        poll,
        now_et=now,
        now=clock,
        mcfg=cfg,
        start_fn=spawn,
        sleep_clock=sleep,
    )


def test_a_mastermind_run_past_its_timeout_in_wall_clock_is_killed() -> None:
    """R-T4: a run that straddled a sleep is as old as the wall clock says, not the monotonic
    clock, which stops while the Mac sleeps."""
    hung = _Proc(ignores_sigterm=True)
    started = time.time()
    result = start._supervise_mastermind(
        hung, started, ON.run_timeout_minutes, now=started + 16 * 3600
    )
    assert result == (None, None, True)  # the third value: it was killed
    assert hung.terminated and hung.killed


def test_nothing_is_due_while_disabled() -> None:
    spawn = _Spawner()
    for hh, mm in ((8, 45), (12, 0), (17, 30), (23, 0)):
        assert _due(_at(MON, hh, mm), cfg=MastermindCfg()) is None
        proc, *_ = _tick(None, None, {}, None, _at(MON, hh, mm), 1.0, spawn, cfg=MastermindCfg())
        assert proc is None
    assert spawn.started == []


def test_the_brief_fires_once_after_its_time_on_a_trading_day() -> None:
    checked = {"check": MON}
    assert _due(_at(MON, 17, 29), checked) is None
    assert _due(_at(MON, 17, 30), checked) == "brief"
    assert _due(_at(MON, 23, 59), checked) == "brief"  # a late start catches up
    assert _due(_at(MON, 17, 45), {**checked, "brief": MON}) is None
    assert _due(_at(MON, 17, 30), {**checked, "brief": FRI}) == "brief"


def test_the_check_fires_once_at_its_time() -> None:
    assert _due(_at(MON, 8, 44)) is None
    assert _due(_at(MON, 8, 45)) == "check"
    assert _due(_at(MON, 8, 45), {"check": MON}) is None
    assert _due(_at(MON, 8, 45), {"check": FRI, "brief": FRI}) == "check"


def test_the_brief_comes_before_a_missed_check() -> None:
    assert _due(_at(MON, 18, 0)) == "brief"
    assert _due(_at(MON, 18, 0), {"brief": MON}) == "check"


def test_amend_polls_every_five_minutes_inside_the_window_only() -> None:
    fired = {"check": MON, "brief": MON}
    assert _due(_at(MON, 9, 29), fired) is None
    assert _due(_at(MON, 9, 30), fired) == "amend"
    assert _due(_at(MON, 9, 34), fired, poll=1000.0, clock=1299.0) is None
    assert _due(_at(MON, 9, 35), fired, poll=1000.0, clock=1300.0) == "amend"
    assert _due(_at(MON, 14, 59), fired) == "amend"
    assert _due(_at(MON, 15, 0), fired) is None
    # an unfired check comes first, even inside the window
    assert _due(_at(MON, 9, 30), {"brief": MON}) == "check"


def test_the_launcher_stops_polling_once_the_budget_is_spent(monkeypatch) -> None:
    from src.common import brief_view

    fired = {"check": MON, "brief": MON}
    monkeypatch.setattr(brief_view, "amend_budget_spent", lambda day: day == MON)
    assert _due(_at(MON, 10, 0), fired) is None
    assert _due(_at(MON, 17, 30), fired) is None  # outside the window anyway
    spawn = _Spawner()
    proc, *_ = _tick(None, None, fired, None, _at(MON, 10, 0), 1000.0, spawn)
    assert proc is None and spawn.started == []
    # the brief and the check are not budget-gated
    assert _due(_at(MON, 8, 45), {"brief": MON}) == "check"
    assert _due(_at(MON, 18, 0), {"check": MON}) == "brief"


def test_an_unreadable_store_keeps_polling(monkeypatch) -> None:
    from src.common import brief_view

    def _boom(day):
        raise OSError("unreadable")

    monkeypatch.setattr(brief_view, "amend_budget_spent", _boom)
    assert _due(_at(MON, 10, 0), {"check": MON, "brief": MON}) == "amend"


def test_the_polls_are_timed_by_the_tick() -> None:
    spawn, state = _Spawner(), {"check": MON, "brief": MON}
    proc, started, state, poll = _tick(None, None, state, None, _at(MON, 9, 30), 1000.0, spawn)
    assert (spawn.kinds, started, poll) == (["amend"], 1000.0, 1000.0)
    proc.running = False
    proc, started, state, poll = _tick(proc, started, state, poll, _at(MON, 9, 32), 1120.0, spawn)
    assert (proc, spawn.kinds, poll) == (None, ["amend"], 1000.0)
    proc, started, state, poll = _tick(None, None, state, poll, _at(MON, 9, 35), 1300.0, spawn)
    assert (spawn.kinds, poll) == (["amend", "amend"], 1300.0)
    assert state == {"check": MON, "brief": MON}


def test_a_restart_after_the_brief_fires_nothing() -> None:
    start._write_mastermind_state({"brief": MON, "check": MON})
    spawn = _Spawner()
    state = start._read_mastermind_state()
    proc, *_ = _tick(None, None, state, None, _at(MON, 17, 40), 5.0, spawn)
    assert proc is None and spawn.started == []


def test_a_slot_is_used_the_moment_it_is_spawned() -> None:
    spawn = _Spawner()
    _, _, state, _ = _tick(None, None, {"check": MON}, None, _at(MON, 17, 30), 5.0, spawn)
    assert state == {"check": MON, "brief": MON}
    assert start._read_mastermind_state() == state  # persisted before the run ends


def test_one_run_at_a_time() -> None:
    running, spawn = _Proc(), _Spawner()
    proc, started, state, poll = _tick(running, 0.0, {}, None, _at(MON, 17, 30), 60.0, spawn)
    assert (proc, started, spawn.started, state, poll) == (running, 0.0, [], {}, None)
    assert running.terminated is False


def test_a_finished_run_frees_the_slot_for_the_next_due_one() -> None:
    done, spawn = _Proc(), _Spawner()
    done.running = False
    proc, *_ = _tick(done, 0.0, {"check": MON}, None, _at(MON, 17, 30), 60.0, spawn)
    assert spawn.kinds == ["brief"] and proc is spawn.started[0]


def test_a_hung_run_is_killed_and_the_slot_stays_used(caplog) -> None:
    spawn = _Spawner(ignores_sigterm=True)
    # the day's one retry already spent (a killed brief is otherwise run once more: see below)
    proc, started, state, poll = _tick(
        None, None, {"check": MON, "brief_retry": MON}, None, _at(MON, 17, 30), 0.0, spawn
    )
    kept = _tick(proc, started, state, poll, _at(MON, 17, 50), 20 * 60, spawn)
    assert kept[0] is proc and proc.terminated is False  # exactly the limit is not past it
    with caplog.at_level("ERROR", logger="launcher"):
        proc2, started2, state, _ = _tick(
            proc, started, state, poll, _at(MON, 17, 51), 21 * 60, spawn
        )
    assert proc.terminated and proc.killed
    assert (proc2, started2, len(spawn.started)) == (None, None, 1)  # no second brief today
    assert state["brief"] == MON == start._read_mastermind_state()["brief"]
    assert state["brief_retry"] == MON
    assert any("mastermind exceeded 20 min" in r.message for r in caplog.records)


def test_a_hung_poll_is_killed_too(caplog) -> None:
    spawn, state = _Spawner(), {"check": MON, "brief": MON}
    proc, started, state, poll = _tick(None, None, state, None, _at(MON, 10, 0), 0.0, spawn)
    proc2, *_ = _tick(proc, started, state, poll, _at(MON, 10, 21), 21 * 60, spawn)
    assert proc.terminated and spawn.kinds == ["amend", "amend"] and proc2 is spawn.started[1]


def test_a_holiday_fires_nothing() -> None:
    spawn = _Spawner()
    for day in (XMAS, SAT):
        for hh, mm in ((8, 45), (10, 0), (17, 30)):
            assert _due(_at(day, hh, mm)) is None
            assert _tick(None, None, {}, None, _at(day, hh, mm), 1.0, spawn)[0] is None
    assert spawn.started == []


def test_the_state_file_round_trips_and_tolerates_damage(state_file) -> None:
    assert start._read_mastermind_state() == {}
    start._write_mastermind_state({"brief": MON, "check": FRI})
    assert start._read_mastermind_state() == {"brief": MON, "check": FRI}
    state_file.write_text("not json{")
    assert start._read_mastermind_state() == {}
    state_file.write_text(json.dumps({"brief": "soon", "check": "2026-12-04"}))
    assert start._read_mastermind_state() == {"check": FRI}
    state_file.write_text("[1, 2]")
    assert start._read_mastermind_state() == {}


def test_an_unwritable_state_file_never_stops_the_tick(monkeypatch, state_file) -> None:
    def boom(state):
        raise OSError("read-only")

    monkeypatch.setattr(start, "_write_mastermind_state", boom)
    spawn = _Spawner()
    _, _, state, _ = _tick(None, None, {"check": MON}, None, _at(MON, 17, 30), 5.0, spawn)
    assert spawn.kinds == ["brief"] and state["brief"] == MON  # still used, in memory


def test_the_stale_process_scan_knows_the_module(monkeypatch) -> None:
    monkeypatch.setattr(start.os, "getpid", lambda: 100)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    ps = (
        "  PID  PPID COMMAND\n"
        " 100     1 python -m scripts.start\n"
        " 700     1 python -m scripts.run_mastermind --kind amend\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=ps))
    assert start._find_stale_pids() == [700]


def test_the_run_is_the_module_with_its_kind_and_closes_its_log(tmp_path, monkeypatch) -> None:
    """A poll every few minutes must not leak a log handle each time: the child keeps its own."""
    log = tmp_path / "logs" / "mastermind.log"
    monkeypatch.setattr(start, "MASTERMIND_LOG", log)
    calls: list[tuple[list[str], dict]] = []

    def popen(args, **kw):
        calls.append((args, kw))
        assert not kw["stdout"].closed
        return _Proc()

    monkeypatch.setattr(start.subprocess, "Popen", popen)
    start._start_mastermind("check")
    ((args, kw),) = calls
    assert args == [start.PYTHON, "-m", "scripts.run_mastermind", "--kind", "check"]
    assert kw["cwd"] == start.PROJECT_ROOT and kw["stdout"] is kw["stderr"]
    assert kw["stdout"].closed and kw["stdout"].name == str(log)


def test_the_constants_name_the_process() -> None:
    assert (start.MASTERMIND_LABEL, start.MASTERMIND_MODULE) == (
        "mastermind",
        "scripts.run_mastermind",
    )
    assert start.MASTERMIND_LOG == start.PROJECT_ROOT / "logs" / "mastermind.log"


def test_no_mastermind_flag() -> None:
    assert start._build_parser().parse_args([]).no_mastermind is False
    args = start._build_parser().parse_args(["--no-mastermind"])
    assert args.no_mastermind is True
    assert set(start._active_services(args)) == set(start.SERVICES)  # a one-shot, not a service


def test_ibkr_logs_names_the_mastermind() -> None:
    text = (start.PROJECT_ROOT / "ibkr").read_text(encoding="utf-8")
    assert text.count("research|eod|spreads|news|value|mastermind|watchdog|supervisor") == 2


# --------------------------------------------------------------------------- #
# Task 26 (audit A6-F03, O2-F05; ruling R-12, 2026-12-16): a brief that was killed, or that ended
# `missing`, is spawned once more the same plan day, only while the check time is still ahead.
# --------------------------------------------------------------------------- #

TUE = date(2026, 12, 8)


def _brief_killed_at(spawn: _Spawner, d: date, killed_at: tuple[int, int], state=None):
    """Spawn the brief at 17:30 ET of *d*, let it hang, and tick at *killed_at* past the limit."""
    proc, started, state, poll = _tick(
        None, None, dict(state or {"check": d}), None, _at(d, 17, 30), 0.0, spawn
    )
    return _tick(proc, started, state, poll, _at(d, *killed_at), 21 * 60, spawn)


def test_a_killed_brief_is_spawned_again_before_the_check_time() -> None:
    spawn = _Spawner(ignores_sigterm=True)
    proc, started, state, poll = _brief_killed_at(spawn, MON, (17, 51))
    first = spawn.started[0]
    assert first.terminated and first.killed
    assert spawn.kinds == ["brief", "brief"]  # the retry, in the tick that saw the kill
    assert proc is spawn.started[1] and started == 21 * 60
    assert state["brief"] == MON and state["brief_retry"] == MON
    assert start._read_mastermind_state()["brief_retry"] == MON

    # The retry hangs too: killed, and no third brief that day.
    proc2, started2, state, _ = _tick(proc, started, state, poll, _at(MON, 18, 20), 43 * 60, spawn)
    assert spawn.started[1].killed and (proc2, started2) == (None, None)
    assert spawn.kinds == ["brief", "brief"]


def test_a_killed_brief_is_retried_across_the_night_before_the_next_check() -> None:
    """The real shape: the brief runs on a Friday evening, the plan day is Monday, and the
    retry is allowed until Monday's check time."""
    spawn = _Spawner(ignores_sigterm=True)
    proc, started, state, poll = _tick(
        None, None, {"check": FRI}, None, _at(FRI, 17, 30), 0.0, spawn
    )
    # The launcher only sees the kill on a late tick (a sleeping Mac): Saturday 10:00 ET.
    sat = datetime(2026, 12, 5, 10, 0, tzinfo=_ET)
    proc, started, state, poll = _tick(proc, started, state, poll, sat, 17 * 3600, spawn)
    assert spawn.kinds == ["brief", "brief"]


def test_no_brief_retry_after_the_check_time() -> None:
    spawn = _Spawner(ignores_sigterm=True)
    proc, started, state, poll = _tick(
        None, None, {"check": TUE}, None, _at(MON, 17, 30), 0.0, spawn
    )
    # Killed at 08:46 on the plan day: the check time has passed, so nothing runs.
    proc, started, state, poll = _tick(
        proc, started, state, poll, _at(TUE, 8, 46), 15 * 3600, spawn
    )
    assert spawn.started[0].killed and proc is None
    assert spawn.kinds == ["brief"]  # only the original: no retry once the check time has passed
    assert "brief_retry" not in state


def test_a_brief_that_ended_missing_is_run_again_once(monkeypatch) -> None:
    spawn = _Spawner()
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    proc, started, state, poll = _tick(
        None, None, {"check": MON}, None, _at(MON, 17, 30), 0.0, spawn
    )
    proc.running = False  # exits 0, as the process always does, its run row `missing`
    proc, started, state, poll = _tick(proc, started, state, poll, _at(MON, 17, 36), 360.0, spawn)
    assert spawn.kinds == ["brief", "brief"] and state["brief_retry"] == MON
    spawn.started[1].running = False
    proc, *_ = _tick(proc, started, state, poll, _at(MON, 17, 42), 720.0, spawn)
    assert spawn.kinds == ["brief", "brief"] and proc is None  # one retry only


def test_a_brief_that_ended_ok_or_unreadable_is_not_run_again(monkeypatch) -> None:
    for status in ("ok", None, "running"):
        spawn = _Spawner()
        monkeypatch.setattr(start, "_brief_status", lambda plan_day, s=status: s)
        proc, started, state, poll = _tick(
            None, None, {"check": MON}, None, _at(MON, 17, 30), 0.0, spawn
        )
        proc.running = False
        proc, *_ = _tick(proc, started, state, poll, _at(MON, 17, 36), 360.0, spawn)
        assert spawn.kinds == ["brief"] and proc is None, status


def test_the_plan_day_is_the_next_session_after_the_briefs_day(monkeypatch) -> None:
    asked: list[date] = []
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: asked.append(plan_day) or "ok")
    spawn = _Spawner()
    proc, started, state, poll = _tick(
        None, None, {"check": FRI}, None, _at(FRI, 17, 30), 0.0, spawn
    )
    proc.running = False
    _tick(proc, started, state, poll, _at(FRI, 17, 36), 360.0, spawn)
    assert asked == [MON]  # Friday's brief serves Monday


def test_the_state_file_keeps_the_spent_retry_and_an_old_file_loads(state_file) -> None:
    start._write_mastermind_state({"brief": MON, "check": FRI, "brief_retry": MON})
    assert start._read_mastermind_state() == {"brief": MON, "check": FRI, "brief_retry": MON}
    state_file.write_text(json.dumps({"brief": "2026-12-07", "check": "2026-12-04"}))
    assert start._read_mastermind_state() == {"brief": MON, "check": FRI}


# --------------------------------------------------------------------------- #
# R-16 (week review Task 19): a brief that hit the usage limit is run again every 30 minutes
# until 08:30 ET on its plan day, apart from R-12's one retry.
# --------------------------------------------------------------------------- #


def _run_view(status="missing", cause="usage_limit", *, finished: datetime | None = None):
    from src.common.brief_view import RunView

    return RunView(
        "brief",
        MON,
        status,
        cause,
        started_at=(finished or _at(FRI, 17, 30)).astimezone(UTC),
        finished_at=finished.astimezone(UTC) if finished else None,
    )


def _epoch(d: datetime) -> float:
    return d.timestamp()


def test_a_usage_limit_brief_is_retried_every_30_minutes(monkeypatch) -> None:
    ended = _at(FRI, 17, 36)
    runs = {"last": _run_view(finished=ended)}
    monkeypatch.setattr(start, "_latest_brief_run", lambda plan_day: runs["last"])
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    spawn = _Spawner()
    state = {"brief": FRI, "check": FRI, "brief_retry": FRI}  # R-12's retry is spent

    # 29 minutes after the run ended: too soon. 30: due.
    out = _tick(None, None, dict(state), None, _at(FRI, 18, 5), _epoch(_at(FRI, 18, 5)), spawn)
    assert spawn.kinds == [] and out[0] is None
    when = _at(FRI, 18, 6)
    proc, started, st, _ = _tick(None, None, dict(state), None, when, _epoch(when), spawn)
    assert spawn.kinds == ["brief"] and proc is spawn.started[0]
    assert st["brief_usage_retry"] == _epoch(when) and st["brief"] == FRI
    assert start._read_mastermind_state()["brief_usage_retry"] == _epoch(when)  # persisted

    # It hit the limit again at 18:10: nothing for 30 minutes after the retry, then another.
    proc.running = False
    runs["last"] = _run_view(finished=_at(FRI, 18, 10))
    again = _at(FRI, 18, 35)
    out = _tick(proc, started, st, None, again, _epoch(again), spawn)
    assert spawn.kinds == ["brief"] and out[0] is None
    later = _at(FRI, 18, 41)
    proc, started, st, _ = _tick(None, None, st, None, later, _epoch(later), spawn)
    assert spawn.kinds == ["brief", "brief"] and st["brief_usage_retry"] == _epoch(later)

    # A restart reads the stamp back: no early retry.
    restored = start._read_mastermind_state()
    soon = _at(FRI, 18, 50)
    _tick(None, None, restored, None, soon, _epoch(soon), spawn)
    assert spawn.kinds == ["brief", "brief"]


def test_usage_retries_stop_at_the_cutoff(monkeypatch) -> None:
    mcfg = MastermindCfg(enabled=True)
    last = _run_view(finished=_at(MON, 7, 0))
    before = _at(MON, 8, 29)
    assert start._usage_retry_due(before, MON, last, None, _epoch(before), mcfg) is True
    for at in (_at(MON, 8, 30), _at(MON, 8, 31), _at(MON, 9, 0)):
        assert start._usage_retry_due(at, MON, last, None, _epoch(at), mcfg) is False
    # The cutoff is a config key, validated like the other times.
    late = MastermindCfg(enabled=True, usage_retry_until_et="08:40")
    at = _at(MON, 8, 35)
    assert start._usage_retry_due(at, MON, last, None, _epoch(at), late) is True
    with pytest.raises(ValueError):
        MastermindCfg(usage_retry_until_et="8:30")
    with pytest.raises(ValueError):
        MastermindCfg(usage_retry_minutes=9)

    # Through the tick: past the cutoff nothing is spawned, on the plan day.
    monkeypatch.setattr(start, "_latest_brief_run", lambda plan_day: last)
    spawn = _Spawner()
    when = _at(MON, 8, 31)
    _tick(None, None, {"brief": FRI, "check": FRI}, None, when, _epoch(when), spawn)
    assert spawn.kinds == []


def test_no_retry_after_an_ok_brief(monkeypatch) -> None:
    mcfg = MastermindCfg(enabled=True)
    now = _at(FRI, 20, 0)
    for status, cause in (("ok", None), ("running", None)):
        last = _run_view(status, cause, finished=_at(FRI, 17, 36))
        assert start._usage_retry_due(now, MON, last, None, _epoch(now), mcfg) is False, status
    assert start._usage_retry_due(now, MON, None, None, _epoch(now), mcfg) is False

    # An ok run anywhere in the day wins over a newer usage_limit row, through the wrapper.
    from src.common import brief_view

    monkeypatch.setattr(brief_view, "run_status", lambda day, kind: "ok")
    monkeypatch.setattr(
        brief_view, "latest_run", lambda day, kind: _run_view(finished=_at(FRI, 17, 36))
    )
    assert start._latest_brief_run(MON) is None
    spawn = _Spawner()
    _tick(None, None, {"brief": FRI, "check": FRI}, None, now, _epoch(now), spawn)
    assert spawn.kinds == []


def test_another_missing_cause_gets_only_the_r12_retry(monkeypatch) -> None:
    mcfg = MastermindCfg(enabled=True)
    now = _at(FRI, 20, 0)
    for cause in ("error", "timeout", "killed", "facts_timeout", "budget", None):
        last = _run_view(cause=cause, finished=_at(FRI, 17, 36))
        assert start._usage_retry_due(now, MON, last, None, _epoch(now), mcfg) is False, cause

    # Through the ticks: R-12 runs the one retry; a second `error` is not retried.
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    monkeypatch.setattr(
        start,
        "_latest_brief_run",
        lambda plan_day: _run_view(cause="error", finished=_at(FRI, 17, 36)),
    )
    spawn = _Spawner()
    proc, started, state, poll = _tick(
        None, None, {"check": FRI}, None, _at(FRI, 17, 30), _epoch(_at(FRI, 17, 30)), spawn
    )
    proc.running = False
    proc, started, state, poll = _tick(
        proc, started, state, poll, _at(FRI, 17, 36), _epoch(_at(FRI, 17, 36)), spawn
    )
    assert spawn.kinds == ["brief", "brief"] and state["brief_retry"] == FRI
    proc.running = False
    for hour in (19, 22):
        at = _at(FRI, hour, 0)
        proc, started, state, poll = _tick(proc, started, state, poll, at, _epoch(at), spawn)
    assert spawn.kinds == ["brief", "brief"] and "brief_usage_retry" not in state


def test_the_state_file_round_trips_the_usage_retry_stamp(state_file) -> None:
    start._write_mastermind_state({"brief": FRI, "brief_usage_retry": 1_800_000_000.5})
    assert start._read_mastermind_state() == {"brief": FRI, "brief_usage_retry": 1_800_000_000.5}
    state_file.write_text(json.dumps({"brief": "2026-12-04", "brief_usage_retry": "soon"}))
    assert start._read_mastermind_state() == {"brief": FRI}


# --------------------------------------------------------------------------- #
# Review C-1 (2026-12-23): a retry tells its child which session to plan.
# --------------------------------------------------------------------------- #


def test_the_child_argv_carries_the_plan_day_for_a_retry_only(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(start, "MASTERMIND_LOG", tmp_path / "logs" / "mastermind.log")
    argvs: list[list[str]] = []

    def popen(args, **kw):
        argvs.append(args)
        return _Proc()

    monkeypatch.setattr(start.subprocess, "Popen", popen)
    start._start_mastermind("brief")
    start._start_mastermind("brief", plan_day=MON)
    assert "--plan-day" not in argvs[0]
    assert argvs[1][-2:] == ["--plan-day", "2026-12-07"]
    assert argvs[1][:5] == [start.PYTHON, "-m", "scripts.run_mastermind", "--kind", "brief"]


def test_the_usage_retry_passes_the_plan_day_and_the_scheduled_brief_does_not(monkeypatch) -> None:
    spawn = _Spawner()
    # The scheduled brief (Friday 17:30): no plan day.
    proc, started, state, poll = _tick(
        None, None, {"check": FRI}, None, _at(FRI, 17, 30), _epoch(_at(FRI, 17, 30)), spawn
    )
    assert spawn.plan_days == [None]
    proc.running = False

    # It ended usage_limit; a retry on the plan day's morning (Monday 07:30 ET, after
    # midnight) is for Monday, the plan day the launcher computed.
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    monkeypatch.setattr(
        start, "_latest_brief_run", lambda plan_day: _run_view(finished=_at(FRI, 17, 40))
    )
    state = {**state, "brief_retry": FRI}  # R-12's retry is spent
    at = _at(MON, 7, 30)
    _tick(None, None, state, None, at, _epoch(at), spawn)
    assert spawn.kinds == ["brief", "brief"] and spawn.plan_days == [None, MON]


def test_r12s_retry_passes_the_plan_day_too(monkeypatch) -> None:
    spawn = _Spawner()
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    monkeypatch.setattr(start, "_latest_brief_run", lambda plan_day: None)
    proc, started, state, poll = _tick(
        None, None, {"check": FRI}, None, _at(FRI, 17, 30), 0.0, spawn
    )
    proc.running = False
    _tick(proc, started, state, poll, _at(FRI, 17, 36), 360.0, spawn)
    assert spawn.kinds == ["brief", "brief"] and spawn.plan_days == [None, MON]


# 2026-12-25: a brief lost to a sleep keeps its retry, and waits for an awake Mac.


def _brief_lost_to_a_sleep(monkeypatch, spawn: _Spawner):
    monkeypatch.setattr(start, "_brief_status", lambda plan_day: "missing")
    sleep = SleepClock()
    sleep.tick(0.0, 0.0)
    proc, started, state, poll = _tick(
        None, None, {"check": MON}, None, _at(MON, 17, 30), 0.0, spawn, sleep=sleep
    )
    sleep.tick(3600.0, 10.0)  # asleep for most of the hour
    proc, started, state, poll = _tick(
        proc, started, state, poll, _at(MON, 18, 30), 3600.0, spawn, sleep=sleep
    )
    return sleep, state, poll


def test_a_brief_lost_to_a_sleep_runs_once_the_mac_stays_awake(monkeypatch) -> None:
    spawn = _Spawner(ignores_sigterm=True)
    sleep, state, poll = _brief_lost_to_a_sleep(monkeypatch, spawn)
    assert spawn.started[0].killed and spawn.kinds == ["brief"]
    assert state["brief_slept"] == MON and "brief_retry" not in state
    assert start._read_mastermind_state()["brief_slept"] == MON

    _tick(None, None, state, poll, _at(MON, 18, 32), 3720.0, spawn, sleep=sleep)
    assert spawn.kinds == ["brief"]  # two minutes awake: not yet
    _, _, state, _ = _tick(None, None, state, poll, _at(MON, 18, 36), 3960.0, spawn, sleep=sleep)
    assert spawn.kinds == ["brief", "brief"]
    assert spawn.plan_days[-1] == TUE
    assert state["brief_retry"] == MON and "brief_slept" not in state


def test_a_brief_lost_to_a_sleep_is_dropped_after_the_check_time(monkeypatch) -> None:
    spawn = _Spawner(ignores_sigterm=True)
    sleep, state, poll = _brief_lost_to_a_sleep(monkeypatch, spawn)
    state = {**state, "check": TUE}
    _tick(None, None, state, poll, _at(TUE, 8, 50), 60_000.0, spawn, sleep=sleep)
    assert spawn.kinds == ["brief"]
