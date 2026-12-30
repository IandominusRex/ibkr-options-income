"""Tests for the launcher's built-in EOD scheduler (scripts/start.py).

The launcher fires `scripts.run_eod` as a one-shot subprocess at the configured ET
time on trading days — replacing the old crontab job. These tests cover the pure
firing decision and the last-run state-file persistence; the subprocess spawn itself
is the same `subprocess.Popen` pattern used for the supervised daemons.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import time
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import scripts.start as start
from src.ops.host_power import SleepClock

_ET = ZoneInfo("America/New_York")

# 2026-06-22 is a Monday (a normal NYSE trading day); 2026-06-23 is the Tuesday right after it
# (also a normal trading day, used as "the next trading day"); 2026-06-20 is the Saturday
# before; 2026-12-25 is Christmas (a full-day NYSE holiday that falls on a Friday).
_MON = date(2026, 6, 22)
_TUE = date(2026, 6, 23)
_SAT = date(2026, 6, 20)
_XMAS = date(2026, 12, 25)


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=_ET)


def test_fires_at_or_after_eod_time_on_trading_day():
    assert start._eod_should_fire(_at(_MON, 16, 15), last_run=None, hh=16, mm=15) is True
    assert start._eod_should_fire(_at(_MON, 16, 30), last_run=None, hh=16, mm=15) is True


def test_does_not_fire_before_eod_time():
    assert start._eod_should_fire(_at(_MON, 16, 14), last_run=None, hh=16, mm=15) is False
    assert start._eod_should_fire(_at(_MON, 9, 30), last_run=None, hh=16, mm=15) is False


def test_does_not_fire_twice_same_day():
    # Already ran today → suppressed even though we're past the EOD time.
    assert start._eod_should_fire(_at(_MON, 16, 30), last_run=_MON, hh=16, mm=15) is False


def test_yesterdays_run_does_not_block_today():
    assert (
        start._eod_should_fire(_at(_MON, 16, 30), last_run=date(2026, 6, 19), hh=16, mm=15) is True
    )


def test_does_not_fire_on_weekend():
    assert start._eod_should_fire(_at(_SAT, 16, 30), last_run=None, hh=16, mm=15) is False


def test_does_not_fire_on_market_holiday():
    assert start._eod_should_fire(_at(_XMAS, 16, 30), last_run=None, hh=16, mm=15) is False


def test_state_file_round_trip(tmp_path, monkeypatch):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)

    assert start._read_eod_last_run() is None  # missing file → None
    start._write_eod_last_run(_MON)
    assert start._read_eod_last_run() == _MON


def test_state_file_tolerates_corruption(tmp_path, monkeypatch):
    state = tmp_path / "eod_scheduler_state.json"
    state.write_text("not json{")
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    assert start._read_eod_last_run() is None


# --------------------------------------------------------------------------- #
# Stale-process guard (2026-08-27: a hung shutdown orphaned run_approval_service,
# which fought the next restart over the Telegram bot token and its clientIds).
# --------------------------------------------------------------------------- #


def test_find_stale_pids_matches_own_daemon_modules(monkeypatch):
    monkeypatch.setattr(start.os, "getpid", lambda: 100)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    fake_ps = (
        "  PID  PPID COMMAND\n"
        " 100     1 python -m scripts.start\n"
        " 200     1 python -m scripts.run_approval_service\n"
        " 300     1 python -m scripts.run_monitor\n"
        " 400     1 /usr/bin/some_unrelated_process\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    assert sorted(start._find_stale_pids()) == [200, 300]


def test_find_stale_pids_excludes_own_pid(monkeypatch):
    monkeypatch.setattr(start.os, "getpid", lambda: 200)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    fake_ps = " 200     1 python -m scripts.run_approval_service\n"
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    assert start._find_stale_pids() == []


def test_find_stale_pids_spares_the_launchd_caffeinate_parent(monkeypatch):
    """C1: under launchd the job is `caffeinate -i -s <python> -m scripts.start`.

    The caffeinate wrapper's command line contains "scripts.start", so the old guard killed
    it on every start and sleep prevention was silently off. Neither our own ancestors nor a
    caffeinate process may be treated as a stale daemon — but a genuine stray from a prior
    session (pid 900 here) still is.
    """
    monkeypatch.setattr(start.os, "getpid", lambda: 2231)
    monkeypatch.setattr(start.os, "getppid", lambda: 2230)
    fake_ps = (
        "  PID  PPID COMMAND\n"
        "    1     0 /sbin/launchd\n"
        " 2230     1 /usr/bin/caffeinate -i -s /repo/.venv/bin/python -m scripts.start\n"
        " 2231  2230 /repo/.venv/bin/python -m scripts.start\n"
        " 2240  2231 /repo/.venv/bin/python -m scripts.run_approval_service\n"
        "  900     1 /repo/.venv/bin/python -m scripts.run_monitor\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    stale = start._find_stale_pids()
    assert 2230 not in stale  # our caffeinate parent (ancestor + caffeinate argv[0])
    assert 2231 not in stale  # ourselves
    assert sorted(stale) == [900, 2240]


def test_find_stale_pids_spares_any_caffeinate_wrapper_even_when_not_an_ancestor(monkeypatch):
    """A caffeinate wrapper is never a daemon itself; killing its child is enough."""
    monkeypatch.setattr(start.os, "getpid", lambda: 100)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    fake_ps = (
        "  PID  PPID COMMAND\n"
        " 100     1 python -m scripts.start\n"
        " 500     1 caffeinate -i -s python -m scripts.start\n"
        " 501   500 python -m scripts.start\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    assert start._find_stale_pids() == [501]


def test_find_stale_pids_spares_the_caffeinate_child_in_the_observed_macos_topology(monkeypatch):
    """C1, as observed live (2026-09-30): macOS caffeinate keeps the job's own pid for the
    *utility* (``launchctl print`` pid 2230 runs ``Python -m scripts.start`` with ppid 1) and
    holds the assertion from a caffeinate-labelled *child*. That child is not our ancestor, so
    only the argv[0]==caffeinate rule spares it — and it must be spared.
    """
    monkeypatch.setattr(start.os, "getpid", lambda: 2230)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    fake_ps = (
        "  PID  PPID COMMAND\n"
        " 2230     1 /Library/Frameworks/Python.framework/Python -m scripts.start\n"
        " 2231  2230 /usr/bin/caffeinate -i -s /repo/.venv/bin/python -m scripts.start\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    assert start._find_stale_pids() == []


def test_find_stale_pids_spares_every_ancestor(monkeypatch):
    """A grandparent running scripts.start (e.g. a shell wrapper) is never killed."""
    monkeypatch.setattr(start.os, "getpid", lambda: 30)
    monkeypatch.setattr(start.os, "getppid", lambda: 20)
    fake_ps = (
        "  PID  PPID COMMAND\n"
        "   10     1 /bin/zsh -c python -m scripts.start\n"
        "   20    10 /bin/sh -c python -m scripts.start\n"
        "   30    20 python -m scripts.start\n"
    )
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=fake_ps))
    assert start._find_stale_pids() == []


def test_find_stale_pids_returns_empty_on_ps_failure(monkeypatch):
    def fake_run(*_a, **_k):
        raise OSError("no ps")

    monkeypatch.setattr(start.subprocess, "run", fake_run)
    assert start._find_stale_pids() == []


def test_kill_stale_processes_noop_when_none_found(monkeypatch):
    monkeypatch.setattr(start, "_find_stale_pids", lambda: [])
    calls = []
    monkeypatch.setattr(start.os, "kill", lambda *a: calls.append(a))
    start._kill_stale_processes()
    assert calls == []


def test_kill_stale_processes_sigkills_a_survivor_after_the_grace_window(monkeypatch):
    monkeypatch.setattr(start, "_find_stale_pids", lambda: [111])
    monkeypatch.setattr(start, "STALE_KILL_GRACE_SECONDS", 1.0)
    monkeypatch.setattr(start.time, "sleep", lambda _s: None)
    monkeypatch.setattr(start, "_pid_alive", lambda _pid: True)  # never exits on SIGTERM alone

    clock = [0.0]

    def fake_monotonic():
        clock[0] += 0.5
        return clock[0]

    monkeypatch.setattr(start.time, "monotonic", fake_monotonic)
    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(start.os, "kill", lambda pid, sig: sent.append((pid, sig)))

    start._kill_stale_processes()

    assert (111, start.signal.SIGTERM) in sent
    assert (111, start.signal.SIGKILL) in sent


def test_kill_stale_processes_skips_sigkill_if_process_exits_in_time(monkeypatch):
    monkeypatch.setattr(start, "_find_stale_pids", lambda: [111])
    monkeypatch.setattr(start, "STALE_KILL_GRACE_SECONDS", 5.0)
    monkeypatch.setattr(start.time, "sleep", lambda _s: None)
    monkeypatch.setattr(start.time, "monotonic", lambda: 0.0)  # deadline never reached
    monkeypatch.setattr(start, "_pid_alive", lambda _pid: False)  # exits immediately

    sent: list[tuple[int, int]] = []
    monkeypatch.setattr(start.os, "kill", lambda pid, sig: sent.append((pid, sig)))

    start._kill_stale_processes()

    assert sent == [(111, start.signal.SIGTERM)]


# --------------------------------------------------------------------------- #
# Task 4b: the EOD run must never hang. Evidence (2026-09-29): `scripts.start` only spawns a
# new EOD once `eod_proc.poll()` is not None, so a single hung EOD (an account-summary fetch
# stuck looping through IBKR's 1100/1102 Error-322 flaps for ~4h; one run was still alive
# >11h after starting) blocks every later EOD run indefinitely. `_supervise_eod` bounds a
# running EOD to `scheduler.eod_timeout_minutes` and kills it (SIGTERM, then SIGKILL after
# STOP_GRACE_SECONDS); `_eod_tick` wires that into the same per-iteration decision that also
# schedules the next run once `eod_proc` is free again.
# --------------------------------------------------------------------------- #


class _FakePopen:
    """Minimal stand-in for subprocess.Popen: controllable poll()/terminate()/wait()/kill()."""

    def __init__(self, pid: int = 999, alive_after_sigterm: bool = False) -> None:
        self.pid = pid
        self.terminated = False
        self.killed = False
        self.wait_calls: list[float | None] = []
        self._alive_after_sigterm = alive_after_sigterm
        self._running = True

    def poll(self):
        return None if self._running else 0

    def terminate(self):
        self.terminated = True
        if not self._alive_after_sigterm:
            self._running = False

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self._running:
            raise start.subprocess.TimeoutExpired(cmd="eod", timeout=timeout)
        return 0

    def kill(self):
        self.killed = True
        self._running = False


def test_kill_hung_eod_skips_sigkill_if_process_exits_in_time():
    proc = _FakePopen()  # exits cleanly once terminate() is called
    start._kill_hung_eod(proc, grace_seconds=5.0)
    assert proc.terminated is True
    assert proc.killed is False


def test_kill_hung_eod_sigkills_after_the_grace_window():
    proc = _FakePopen(alive_after_sigterm=True)  # ignores SIGTERM
    start._kill_hung_eod(proc, grace_seconds=0.01)
    assert proc.terminated is True
    assert proc.killed is True


def test_supervise_eod_leaves_a_healthy_run_alone():
    proc = _FakePopen()  # still running, well within the timeout
    result_proc, result_start = start._supervise_eod(
        proc, eod_start_time=0.0, eod_timeout_minutes=60, now=30 * 60
    )
    assert result_proc is proc
    assert result_start == 0.0
    assert proc.terminated is False


def test_supervise_eod_clears_state_once_the_process_exits_on_its_own():
    proc = _FakePopen()
    proc._running = False  # already finished
    result_proc, result_start = start._supervise_eod(
        proc, eod_start_time=0.0, eod_timeout_minutes=60, now=100.0
    )
    assert result_proc is None
    assert result_start is None


def test_supervise_eod_kills_a_run_past_the_timeout(monkeypatch, caplog):
    proc = _FakePopen(alive_after_sigterm=True)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)

    with caplog.at_level("ERROR", logger="launcher"):
        result_proc, result_start = start._supervise_eod(
            proc, eod_start_time=0.0, eod_timeout_minutes=60, now=61 * 60
        )

    assert result_proc is None
    assert result_start is None
    assert proc.terminated is True
    assert proc.killed is True
    assert any("EOD exceeded" in r.message for r in caplog.records)


def test_eod_tick_kills_a_hung_run_but_does_not_respawn_same_day(monkeypatch, tmp_path):
    """The anti-loop invariant: killing a hung run must not immediately respawn one on the
    same trading day it already fired on. `eod_last_run` is only ever set to today's date at
    the moment a run is *spawned* — so a proc that's still alive (hung or not) always implies
    `eod_last_run == today` by construction; `eod_last_run=None` alongside a live proc is a
    state `main()` can never actually produce. `_eod_should_fire`'s same-day suppression
    (`last_run == today`) is what the kill path relies on to avoid burning through the
    timeout in a kill/respawn loop for the rest of the day — this pins that down."""
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    start._write_eod_last_run(_MON)  # the hung run's own start already recorded today's fire

    hung = _FakePopen(alive_after_sigterm=True)
    started: list[_FakePopen] = []

    def fake_start_eod():
        new_proc = _FakePopen(pid=1234)
        started.append(new_proc)
        return new_proc

    result_proc, result_start, result_last_run = start._eod_tick(
        hung,
        eod_start_time=0.0,
        eod_last_run=_MON,  # realistic: today's fire was already recorded before it hung
        now_et=_at(_MON, 17, 30),  # still today, well past the 16:15 fire time
        now=61 * 60,  # 61 min after the hung run started — past the 60-min timeout
        eod_hh=16,
        eod_mm=15,
        eod_timeout_minutes=60,
        start_fn=fake_start_eod,
    )

    assert hung.terminated is True
    assert hung.killed is True
    assert result_proc is None  # the slot is freed...
    assert result_start is None
    assert started == []  # ...but nothing respawns today
    assert result_last_run == _MON  # unchanged — today already "fired"

    # The next trading day, the freed slot is picked up normally — this is the property Step 1
    # of the brief actually asks for ("a new EOD may be scheduled the next trading day").
    next_proc, next_start_time, next_last_run = start._eod_tick(
        result_proc,
        eod_start_time=result_start,
        eod_last_run=result_last_run,
        now_et=_at(_TUE, 16, 15),
        now=(61 * 60) + 24 * 3600,
        eod_hh=16,
        eod_mm=15,
        eod_timeout_minutes=60,
        start_fn=fake_start_eod,
    )

    assert len(started) == 1
    assert next_proc is started[0]
    assert next_start_time == (61 * 60) + 24 * 3600
    assert next_last_run == _TUE
    assert start._read_eod_last_run() == _TUE  # persisted, matching _eod_should_fire's contract


def test_eod_tick_does_nothing_when_run_is_healthy_and_not_yet_due(tmp_path, monkeypatch):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)

    proc = _FakePopen()
    started: list[_FakePopen] = []

    result_proc, result_start, result_last_run = start._eod_tick(
        proc,
        eod_start_time=0.0,
        eod_last_run=None,
        now_et=_at(_MON, 10, 0),  # before the fire time
        now=5 * 60,
        eod_hh=16,
        eod_mm=15,
        eod_timeout_minutes=60,
        start_fn=lambda: started.append(_FakePopen()) or started[-1],
    )

    assert result_proc is proc
    assert result_start == 0.0
    assert result_last_run is None
    assert started == []


# --------------------------------------------------------------------------- #
# Task 25 (audit O2-F01, A6-F02, 2026-12-16): a killed or failed EOD is retried once the same ET
# day, not before 20 minutes after the failure; a second failure is not retried; an old state
# file with no ``retried_on`` loads.
# --------------------------------------------------------------------------- #


class _ExitedPopen(_FakePopen):
    """A run that has already exited with *rc*."""

    def __init__(self, rc: int) -> None:
        super().__init__()
        self._rc = rc
        self._running = False

    def poll(self):
        return self._rc


def _retry_tick(proc, start_time, now_s, *, now_et, started, state=None, clock=None):
    def fake_start():
        new = _FakePopen(pid=2000 + len(started), alive_after_sigterm=False)
        started.append(new)
        return new

    return start._eod_tick(
        proc,
        eod_start_time=start_time,
        eod_last_run=_MON,
        now_et=now_et,
        now=now_s,
        eod_hh=16,
        eod_mm=15,
        eod_timeout_minutes=60,
        start_fn=fake_start,
        sleep_clock=clock,
    )


def test_a_killed_eod_is_retried_once_the_same_day(monkeypatch, tmp_path):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    start._write_eod_last_run(_MON)
    started: list[_FakePopen] = []
    t0 = 1_000_000.0  # the wall-clock second the hung run started
    hung = _FakePopen(alive_after_sigterm=True)

    # 61 minutes in, the run is killed. Nothing respawns at once.
    kill_at = t0 + 61 * 60
    proc, st, last = _retry_tick(hung, t0, kill_at, now_et=_at(_MON, 17, 16), started=started)
    assert hung.killed and proc is None and started == []

    # 19 minutes after the kill: too soon.
    proc, st, last = _retry_tick(
        proc, st, kill_at + 19 * 60, now_et=_at(_MON, 17, 35), started=started
    )
    assert started == []

    # 21 minutes after the kill, the same ET day: the one retry.
    proc, st, last = _retry_tick(
        proc, st, kill_at + 21 * 60, now_et=_at(_MON, 17, 37), started=started
    )
    assert len(started) == 1 and proc is started[0]
    assert last == _MON
    assert json.loads(state.read_text())["retried_on"] == _MON.isoformat()


def test_a_second_kill_is_not_retried(monkeypatch, tmp_path):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    start._write_eod_last_run(_MON)
    started: list[_FakePopen] = []
    t0 = 1_000_000.0
    first = _FakePopen(alive_after_sigterm=True)
    kill_at = t0 + 61 * 60
    proc, st, _ = _retry_tick(first, t0, kill_at, now_et=_at(_MON, 17, 16), started=started)
    retry_at = kill_at + 21 * 60
    proc, st, _ = _retry_tick(proc, st, retry_at, now_et=_at(_MON, 17, 37), started=started)
    assert len(started) == 1

    # The retry hangs too and is killed after the ceiling.
    retry = started[0]
    retry._alive_after_sigterm = True
    second_kill_at = retry_at + 61 * 60
    proc, st, _ = _retry_tick(proc, st, second_kill_at, now_et=_at(_MON, 18, 40), started=started)
    assert retry.killed and proc is None

    # Neither soon after, nor an hour later (still the same ET day): nothing more.
    for later in (second_kill_at + 25 * 60, second_kill_at + 3 * 3600):
        proc, st, _ = _retry_tick(proc, st, later, now_et=_at(_MON, 19, 30), started=started)
    assert len(started) == 1


def test_a_nonzero_exit_is_retried_and_a_clean_exit_is_not(monkeypatch, tmp_path):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    start._write_eod_last_run(_MON)
    started: list[_FakePopen] = []
    t0 = 1_000_000.0

    proc, st, _ = _retry_tick(
        _ExitedPopen(1), t0, t0 + 60, now_et=_at(_MON, 16, 20), started=started
    )
    assert proc is None and started == []
    proc, st, _ = _retry_tick(
        proc, st, t0 + 60 + 21 * 60, now_et=_at(_MON, 16, 42), started=started
    )
    assert len(started) == 1  # retried after the failure

    started.clear()
    start._write_eod_last_run(_MON)  # a fresh day's state: no failure on record
    proc, st, _ = _retry_tick(
        _ExitedPopen(0), t0, t0 + 60, now_et=_at(_MON, 16, 20), started=started
    )
    proc, st, _ = _retry_tick(proc, st, t0 + 3 * 3600, now_et=_at(_MON, 19, 0), started=started)
    assert started == []  # it finished cleanly: nothing to retry


def test_the_retry_does_not_cross_into_another_et_day(monkeypatch, tmp_path):
    state = tmp_path / "eod_scheduler_state.json"
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    start._write_eod_last_run(_MON)
    started: list[_FakePopen] = []
    t0 = 1_000_000.0
    proc, st, _ = _retry_tick(
        _ExitedPopen(1), t0, t0 + 60, now_et=_at(_MON, 23, 50), started=started
    )
    # The next ET day the normal schedule applies (it fires at its own time, not as a retry).
    proc, st, last = start._eod_tick(
        proc,
        eod_start_time=st,
        eod_last_run=_MON,
        now_et=_at(_TUE, 9, 0),
        now=t0 + 3 * 3600,
        eod_hh=16,
        eod_mm=15,
        eod_timeout_minutes=60,
        start_fn=lambda: started.append(_FakePopen()) or started[-1],
    )
    assert started == [] and last == _MON


def test_an_old_state_file_without_retried_on_loads(monkeypatch, tmp_path):
    state = tmp_path / "eod_scheduler_state.json"
    state.write_text(json.dumps({"last_run": _MON.isoformat()}))
    monkeypatch.setattr(start, "EOD_STATE_FILE", state)
    assert start._read_eod_last_run() == _MON
    assert start._read_eod_retry() == (None, None)
    state.write_text("not json{")
    assert start._read_eod_retry() == (None, None)


# --------------------------------------------------------------------------- #
# 2026-12-25: a run that straddled a sleep keeps its retry, and the retry waits
# for a Mac that has stayed awake (dark wakes last seconds to minutes).
# --------------------------------------------------------------------------- #


def _woke_at(wall: float, clock: SleepClock | None = None, mono: float = 100.0) -> SleepClock:
    """A clock that has just seen the host come back from an hour's sleep at *wall*."""
    clock = clock or SleepClock()
    clock.tick(wall - 3600.0, mono)
    clock.tick(wall, mono + 10.0)
    return clock


def _killed_across_a_sleep(monkeypatch, tmp_path) -> tuple[SleepClock, float, list]:
    monkeypatch.setattr(start, "EOD_STATE_FILE", tmp_path / "eod_scheduler_state.json")
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    start._write_eod_last_run(_MON)
    t0 = 1_000_000.0
    clock = _woke_at(t0 + 4000.0)
    started: list = []
    hung = _FakePopen(alive_after_sigterm=True)
    proc, _, _ = _retry_tick(
        hung, t0, t0 + 4000.0, now_et=_at(_MON, 17, 30), started=started, clock=clock
    )
    assert proc is None and started == []
    return clock, t0 + 4000.0, started


def test_an_eod_killed_across_a_sleep_spends_no_retry(monkeypatch, tmp_path):
    clock, killed_at, started = _killed_across_a_sleep(monkeypatch, tmp_path)
    assert start._read_eod_retry() == (None, killed_at)
    _retry_tick(
        None, None, killed_at + 1200, now_et=_at(_MON, 17, 50), started=started, clock=clock
    )
    assert len(started) == 1
    assert start._read_eod_retry() == (_MON, None)


def test_the_restored_retry_waits_for_five_awake_minutes(monkeypatch, tmp_path):
    clock, killed_at, started = _killed_across_a_sleep(monkeypatch, tmp_path)
    woke = killed_at + 1200
    clock.tick(killed_at + 10, 120.0)
    _woke_at(woke, clock, mono=130.0)  # asleep again, then another wake
    _retry_tick(None, None, woke + 60, now_et=_at(_MON, 17, 51), started=started, clock=clock)
    assert started == []  # a dark wake: not yet
    _retry_tick(None, None, woke + 300, now_et=_at(_MON, 17, 55), started=started, clock=clock)
    assert len(started) == 1


def test_a_retry_that_also_sleeps_is_restored_again(monkeypatch, tmp_path):
    clock, killed_at, started = _killed_across_a_sleep(monkeypatch, tmp_path)
    t1 = killed_at + 1200
    proc, began, _ = _retry_tick(
        None, None, t1, now_et=_at(_MON, 17, 50), started=started, clock=clock
    )
    clock.tick(t1 + 10, 200.0)
    _woke_at(t1 + 5000, clock, mono=210.0)
    started[0]._alive_after_sigterm = True
    _retry_tick(proc, began, t1 + 5000, now_et=_at(_MON, 19, 10), started=started, clock=clock)
    assert start._read_eod_retry()[0] is None


# --- a killed run takes the `claude -p` it was waiting on with it (2026-12-30) ------------------


def _parent_with_child(tmp_path) -> tuple[start.subprocess.Popen, int]:
    """A real process holding a real child, as a run blocked on a headless call is."""
    pid_file = tmp_path / "child.pid"
    code = (
        "import subprocess, sys, time\n"
        "c = subprocess.Popen(['sleep', '60'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(c.pid))\n"
        "time.sleep(60)\n"
    )
    proc = start.subprocess.Popen([start.sys.executable, "-c", code])
    deadline = time.monotonic() + 10
    while not (pid_file.exists() and pid_file.read_text()):
        assert time.monotonic() < deadline, "the parent never started its child"
        time.sleep(0.02)
    return proc, int(pid_file.read_text())


def _gone(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


def test_killing_a_hung_run_also_ends_the_call_it_was_waiting_on(tmp_path):
    proc, child = _parent_with_child(tmp_path)
    try:
        start._kill_hung_eod(proc, grace_seconds=5.0)
        assert proc.poll() is not None
        assert _gone(child), "the child outlived its parent"
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(child, signal.SIGKILL)


def test_a_pid_that_now_belongs_to_another_process_is_left_alone(tmp_path, monkeypatch):
    """The child is matched by its start time too: a reused pid is never signalled."""
    proc, child = _parent_with_child(tmp_path)
    try:
        kids = start._descendants(proc.pid)
        assert [k.pid for k in kids] == [child]
        start._end_orphans([k._replace(started="another process") for k in kids])
        assert not start._end_orphans([])
        os.kill(child, 0)  # still there
    finally:
        for pid in (child, proc.pid):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        proc.wait(timeout=5)
