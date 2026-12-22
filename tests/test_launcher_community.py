"""The launcher's weekly community scan: due once a week at its ET slot, only while the US market
is open (free option quotes are zero otherwise), caught up when a week was missed, one at a time,
killed past its timeout. Pure functions and fake processes: nothing is spawned."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import scripts.start as start
from src.common.config import CommunityCfg

_ET = ZoneInfo("America/New_York")
ON = CommunityCfg(enabled=True)  # Friday 12:30 ET

# December 2026: Fri 4, Mon 7, Fri 11, Mon 14; Fri 25 is a holiday, Mon 28 trades.
FRI4, MON7, FRI11, XMAS = (
    date(2026, 12, 4),
    date(2026, 12, 7),
    date(2026, 12, 11),
    date(2026, 12, 25),
)


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=_ET)


class _Proc:
    def __init__(self, *, ignores_sigterm: bool = False) -> None:
        self.pid = 5151
        self.running = True
        self.terminated = self.killed = False
        self.returncode = 0
        self._ignores = ignores_sigterm

    def poll(self):
        return None if self.running else self.returncode

    def terminate(self):
        self.terminated = True
        self.running = self._ignores

    def wait(self, timeout=None):
        if self.running:
            raise start.subprocess.TimeoutExpired(cmd="community", timeout=timeout)
        return self.returncode

    def kill(self):
        self.killed = True
        self.running = False


@pytest.fixture(autouse=True)
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "data" / "community_scheduler_state.json"
    monkeypatch.setattr(start, "COMMUNITY_STATE_FILE", path)
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    return path


def test_it_is_off_by_default() -> None:
    assert CommunityCfg().enabled is False
    assert start._community_due(_at(FRI11, 12, 30), None, CommunityCfg()) is None


def test_due_at_the_weekly_slot_and_once() -> None:
    assert start._community_due(_at(FRI11, 12, 29), FRI4, ON) is None
    assert start._community_due(_at(FRI11, 12, 30), FRI4, ON) == FRI11
    assert start._community_due(_at(FRI11, 15, 0), FRI11, ON) is None


def test_a_missed_week_waits_for_the_next_open_session() -> None:
    saturday = date(2026, 12, 12)
    assert start._community_due(_at(saturday, 12, 0), FRI4, ON) is None  # market closed
    assert start._community_due(_at(date(2026, 12, 14), 9, 45), FRI4, ON) is None  # the open
    assert start._community_due(_at(date(2026, 12, 14), 10, 0), FRI4, ON) == FRI11


def test_a_holiday_slot_runs_on_the_next_session() -> None:
    assert start._community_due(_at(XMAS, 12, 30), date(2026, 12, 18), ON) is None
    assert start._community_due(_at(date(2026, 12, 28), 11, 0), date(2026, 12, 18), ON) == XMAS


def test_after_max_wait_days_it_runs_even_with_the_market_closed() -> None:
    one_day = CommunityCfg(enabled=True, max_wait_days=1)
    saturday = date(2026, 12, 12)
    assert start._community_due(_at(saturday, 12, 0), FRI4, one_day) is None
    assert start._community_due(_at(saturday, 12, 30), FRI4, one_day) == FRI11
    assert start._community_due(_at(date(2026, 12, 15), 20, 0), FRI4, ON) == FRI11


def test_it_does_not_start_near_the_close() -> None:
    assert start._community_due(_at(FRI11, 15, 30), FRI4, ON) == FRI11
    assert start._community_due(_at(FRI11, 15, 40), FRI4, ON) is None  # twenty minutes left


def test_on_the_run_day_it_waits_for_that_days_own_slot() -> None:
    """Otherwise switching it on one Friday morning ran last week's slot, then the new one."""
    assert start._community_due(_at(FRI11, 10, 30), None, ON) is None
    assert start._community_due(_at(FRI11, 12, 30), None, ON) == FRI11


def test_the_tick_spawns_records_and_never_doubles(state_file) -> None:
    started: list[_Proc] = []

    def spawn() -> _Proc:
        started.append(_Proc())
        return started[-1]

    proc, at, last = start._community_tick(
        None, None, FRI4, now_et=_at(FRI11, 12, 30), now=100.0, ccfg=ON, start_fn=spawn
    )
    assert (len(started), at, last) == (1, 100.0, FRI11)
    assert start._read_community_last_slot() == FRI11  # saved before the run ends
    proc, at, last = start._community_tick(
        proc, at, last, now_et=_at(FRI11, 12, 40), now=700.0, ccfg=ON, start_fn=spawn
    )
    assert proc is started[0] and len(started) == 1


def test_a_killed_community_scan_is_retried_once(state_file) -> None:
    started: list[_Proc] = []

    def spawn() -> _Proc:
        started.append(_Proc())
        return started[-1]

    hung = _Proc(ignores_sigterm=True)
    proc, at, last = start._community_tick(
        hung, 0.0, FRI11, now_et=_at(FRI11, 14, 0), now=31 * 60.0, ccfg=ON, start_fn=spawn
    )
    assert hung.terminated and hung.killed
    assert (proc, at, last) == (started[0], 31 * 60.0, FRI11) and len(started) == 1
    assert start._read_community_retry() == FRI11  # restart-safe: the retry is spent on disk
    assert start._read_community_last_slot() == FRI11


def test_a_second_kill_is_not_retried(state_file) -> None:
    started: list[_Proc] = []

    def spawn() -> _Proc:
        started.append(_Proc(ignores_sigterm=True))
        return started[-1]

    first = _Proc(ignores_sigterm=True)
    proc, at, last = start._community_tick(
        first, 0.0, FRI11, now_et=_at(FRI11, 14, 0), now=31 * 60.0, ccfg=ON, start_fn=spawn
    )
    assert proc is started[0]
    proc, at, last = start._community_tick(
        proc, at, last, now_et=_at(FRI11, 15, 0), now=70 * 60.0, ccfg=ON, start_fn=spawn
    )
    assert started[0].killed and (proc, at, last) == (None, None, FRI11)
    assert len(started) == 1
    # a new week's slot has its own retry
    assert start._write_community_last_slot(date(2026, 12, 18)) is None
    assert start._read_community_retry() is None


def test_a_damaged_retry_reads_as_unspent(state_file) -> None:
    state_file.parent.mkdir(parents=True)
    state_file.write_text('{"last_slot": "2026-12-11", "community_retry": "junk"}')
    assert start._read_community_retry() is None
    assert start._read_community_last_slot() == FRI11


def test_a_damaged_state_file_reads_as_never_run(state_file) -> None:
    assert start._read_community_last_slot() is None
    state_file.parent.mkdir(parents=True)
    state_file.write_text("nonsense{")
    assert start._read_community_last_slot() is None


def test_the_run_is_the_module_and_the_launcher_knows_it(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(start, "COMMUNITY_LOG", tmp_path / "community.log")
    calls: list[list[str]] = []
    monkeypatch.setattr(start.subprocess, "Popen", lambda args, **kw: calls.append(args) or _Proc())
    start._start_community()
    assert calls == [[start.PYTHON, "-m", "scripts.run_community"]]
    monkeypatch.setattr(start.os, "getpid", lambda: 100)
    monkeypatch.setattr(start.os, "getppid", lambda: 1)
    ps = "  PID  PPID COMMAND\n 700     1 python -m scripts.run_community\n"
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=ps))
    assert start._find_stale_pids() == [700]
    assert start._build_parser().parse_args(["--no-community"]).no_community is True
    text = (start.PROJECT_ROOT / "ibkr").read_text(encoding="utf-8")
    assert text.count("|supervisor|community") == 2
