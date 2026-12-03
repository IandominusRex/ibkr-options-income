"""Mastermind B2 Task 12: the launcher schedules the brief, the 08:45 check and the amendment
polls (spec §12; plan R-C7). Pure functions and fake processes only: the launcher is never run
and no process is spawned."""

from __future__ import annotations

import json
import time
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import scripts.start as start
from src.common.config import MastermindCfg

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
        self._kw = kw

    def __call__(self, kind: str) -> _Proc:
        self.started.append(_Proc(kind, **self._kw))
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


def _tick(proc, started, state, poll, now: datetime, clock: float, spawn, cfg=ON):
    return start._mastermind_tick(
        proc, started, state, poll, now_et=now, now=clock, mcfg=cfg, start_fn=spawn
    )


def test_a_mastermind_run_past_its_timeout_in_wall_clock_is_killed() -> None:
    """R-T4: a run that straddled a sleep is as old as the wall clock says, not the monotonic
    clock, which stops while the Mac sleeps."""
    hung = _Proc(ignores_sigterm=True)
    started = time.time()
    result = start._supervise_mastermind(
        hung, started, ON.run_timeout_minutes, now=started + 16 * 3600
    )
    assert result == (None, None)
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
    proc, started, state, poll = _tick(
        None, None, {"check": MON}, None, _at(MON, 17, 30), 0.0, spawn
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
