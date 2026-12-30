"""Single-command launcher for every long-running service in this repo.

Starts the long-running services as subprocesses and supervises them —
auto-restarting any that crash with exponential back-off. Also schedules the
end-of-day report itself: at the configured ET time on each trading day it
spawns a one-shot ``scripts.run_eod`` subprocess. **No cron job is required.** While
``mastermind.enabled`` is true it also spawns the Mastermind's one-shots
(``scripts.run_mastermind``): the post-close brief, the 08:45 ET check and, between
``intraday_from`` and ``intraday_until``, an amendment poll every ``trigger_poll_minutes``.
While ``community.enabled`` is true it spawns the weekly community ticker scan
(``scripts.run_community``) at ``community.run_day`` / ``run_time_et``; a missed week runs at the
next open session (or after ``max_wait_days``). Its last slot is kept in
``data/community_scheduler_state.json``.

Covers the two IBKR daemons (approval service, intraday monitor) plus the web
API and research worker, which hold no ``ib_async`` connection or clientId and
are just as supervisable. The one thing this does *not* start is the Next.js
frontend (``cd web && npm run dev``) — that's a Node process, not a Python
script, and you may not always want the dev server up.

Usage:
    python -m scripts.start              # approval + monitor + API + research worker + EOD scheduler
    python -m scripts.start --no-monitor   # skip the intraday monitor
    python -m scripts.start --no-approval  # skip the approval service
    python -m scripts.start --no-api       # skip the web API
    python -m scripts.start --no-research  # skip the research worker
    python -m scripts.start --no-spreads   # skip the daily credit-spread service
    python -m scripts.start --no-news      # skip the news service
    python -m scripts.start --no-value     # skip the value book's nightly service
    python -m scripts.start --no-eod       # skip the built-in EOD scheduler
    python -m scripts.start --no-mastermind  # skip the Mastermind's scheduled runs
    python -m scripts.start --no-community   # skip the weekly community scan

The EOD report fires at ``scheduler.eod_report`` (config/settings.yaml, default
16:15 ET) on NYSE trading days only. The last-run date is persisted to
``data/eod_scheduler_state.json`` so a launcher restart after the report has
already run does not fire it a second time (which would duplicate the journal
row + Telegram summary). If the launcher starts *after* the EOD time on a
trading day and the report has not yet run, it fires immediately (catch-up).

At most one Mastermind run is alive at a time and one past ``mastermind.run_timeout_minutes`` is
killed. The day a brief or check was spawned is kept in
``data/mastermind_scheduler_state.json``, so neither a kill nor a restart fires it twice.

A running EOD report is itself bounded by ``scheduler.eod_timeout_minutes`` (default 60,
config/settings.yaml). Past that, the launcher kills it (SIGTERM, then SIGKILL after
`STOP_GRACE_SECONDS`) and logs an ERROR — a hung EOD (e.g. an account-summary fetch stuck
looping through an IBKR connectivity flap) used to block every later EOD indefinitely, since
a new one only ever spawned once ``eod_proc.poll()`` was not None (2026-09-29 incident: one
run was still alive >11h after it started). See `_supervise_eod` / `_eod_tick`.

Stop with Ctrl-C or SIGTERM — every child is sent SIGTERM, given `STOP_GRACE_SECONDS` to exit,
then SIGKILLed if it hasn't (2026-08-27: a hung `run_approval_service` shutdown ignored SIGTERM
and was orphaned when the launcher's old `sys.exit(0)`-right-after-`terminate()` didn't wait to
check — it kept polling Telegram for 30+ minutes and fought the next restart's process over both
the bot token and its clientIds). On startup, before launching anything, the launcher also scans
for and kills any stray process still running one of this project's own daemon modules — a
belt-and-suspenders guarantee against exactly that scenario (or a laptop sleep/crash, a terminal
closed without Ctrl-C, or a second `scripts.start` started by accident) leaving the new session
contending with a leftover one.
"""

import argparse
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

SERVICES = {
    "approval": {
        "label": "approval_service",
        "module": "scripts.run_approval_service",
        "log": PROJECT_ROOT / "logs" / "approval.log",
    },
    "monitor": {
        "label": "intraday_monitor",
        "module": "scripts.run_monitor",
        "log": PROJECT_ROOT / "logs" / "monitor.log",
    },
    "api": {
        "label": "web_api",
        "module": "scripts.run_api",
        "log": PROJECT_ROOT / "logs" / "api.log",
    },
    "research": {
        "label": "research_worker",
        "module": "scripts.run_research_worker",
        "log": PROJECT_ROOT / "logs" / "research.log",
    },
    "spreads": {
        "label": "spreads_service",
        "module": "scripts.run_spreads",
        "log": PROJECT_ROOT / "logs" / "spreads.log",
    },
    "news": {
        "label": "news_service",
        "module": "scripts.run_news",
        "log": PROJECT_ROOT / "logs" / "news.log",
    },
    "value": {
        "label": "value_service",
        "module": "scripts.run_value",
        "log": PROJECT_ROOT / "logs" / "value.log",
    },
}

EOD_LABEL = "eod_report"
EOD_MODULE = "scripts.run_eod"
EOD_LOG = PROJECT_ROOT / "logs" / "eod.log"
EOD_STATE_FILE = PROJECT_ROOT / "data" / "eod_scheduler_state.json"
EOD_RETRY_DELAY_MINUTES = 20  # a failed EOD is retried once, no sooner than this after it failed

# The Mastermind's one-shots (Mastermind B2; spec §12, plan R-C7), scheduled like the EOD report.
MASTERMIND_LABEL = "mastermind"
MASTERMIND_MODULE = "scripts.run_mastermind"
MASTERMIND_LOG = PROJECT_ROOT / "logs" / "mastermind.log"
MASTERMIND_STATE_FILE = PROJECT_ROOT / "data" / "mastermind_scheduler_state.json"
_ET = ZoneInfo("America/New_York")

# The weekly community ticker scan (src/community/): a one-shot like the EOD report.
COMMUNITY_LABEL = "community_scan"
COMMUNITY_MODULE = "scripts.run_community"
COMMUNITY_LOG = PROJECT_ROOT / "logs" / "community.log"
COMMUNITY_STATE_FILE = PROJECT_ROOT / "data" / "community_scheduler_state.json"
COMMUNITY_MINUTES_AFTER_OPEN = 30  # option quotes are wild at the open
COMMUNITY_MINUTES_BEFORE_CLOSE = 30  # a run takes several minutes and needs live quotes

# Grace pause before launching daemons, so a fast stop→start cycle gives IB Gateway time to
# release the previous session's client IDs. Without it, the new exec/scan/monitor connects can
# race the old sockets' teardown and hit Error 326 ("client id is already in use") — observed
# 2026-06-24 03:42, where the scan connection (clientId 15) lost the race and /account, /status,
# /scan, /positions went dark for the whole session. The connect-retry in connection.py is the
# real backstop; this just makes the collision unlikely in the first place. 0 disables.
STARTUP_GRACE_SECONDS = 4.0

# How long a child gets to exit cleanly after SIGTERM before _stop_all escalates to SIGKILL.
STOP_GRACE_SECONDS = 10.0

# Same idea, applied to a stray process found at startup (see _kill_stale_processes) —
# shorter, since there's no reason to wait long for a process this session didn't just ask
# to shut down gracefully a moment ago.
STALE_KILL_GRACE_SECONDS = 5.0

# Add project root to path so src.common is importable before any install
sys.path.insert(0, str(PROJECT_ROOT))
from src.common.logging import setup_logging  # noqa: E402
from src.ops.host_power import AWAKE_BEFORE_RETRY_SECONDS, SleepClock  # noqa: E402

setup_logging("launcher")
log = logging.getLogger("launcher")


LOG_ROTATE_BYTES = 10_000_000  # a service log over this is rotated when its child starts (R-14)
LOG_KEEP = 5


def _rotate_log(path: Path) -> None:
    """Shift ``x.log`` to ``x.log.1`` (and ``.1`` to ``.2`` ...), keeping ``LOG_KEEP`` old files,
    when it is over ``LOG_ROTATE_BYTES``. The launcher appended to these forever (A13-F02)."""
    try:
        if path.stat().st_size <= LOG_ROTATE_BYTES:
            return
        oldest = path.with_name(f"{path.name}.{LOG_KEEP}")
        oldest.unlink(missing_ok=True)
        for n in range(LOG_KEEP - 1, 0, -1):
            src = path.with_name(f"{path.name}.{n}")
            if src.exists():
                src.rename(path.with_name(f"{path.name}.{n + 1}"))
        path.rename(path.with_name(f"{path.name}.1"))
    except OSError as exc:  # a log that cannot rotate must not stop a service starting
        log.warning("Could not rotate %s: %s", path, exc)


def _open_log(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    _rotate_log(path)
    return open(path, "a")  # noqa: SIM115  — intentionally kept open


def _check_ollama() -> None:
    """Warn (don't block) if an Ollama backend or fallback is configured but isn't ready.

    The pipeline fails soft without Ollama — it ships the deterministic Rules-Engine
    list with no LLM enrichment — so a failed probe is a loud warning, not a fatal
    error. Skipped entirely when no AI path (wheel, news, summary, spreads) uses Ollama.
    """
    from src.claude.ollama_runner import ollama_in_use, probe_ollama
    from src.common.config import get_config

    if not ollama_in_use():
        return
    backend = get_config().claude.backend
    ok, msg = probe_ollama()
    if ok:
        log.info("Ollama (claude.backend=%s): %s", backend, msg)
    else:
        log.warning(
            "Ollama (claude.backend=%s) NOT ready — %s. Daemons will still run, but when "
            "claude -p cannot answer (a usage limit) the Ollama fallback will be SKIPPED "
            "(deterministic output only) until Ollama recovers.",
            backend,
            msg,
        )


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _find_stale_pids() -> list[int]:
    """PIDs of any *other* process currently running one of this project's own daemon modules.

    Matches on the command line via ``ps`` rather than a pidfile, so it catches a stray
    survivor regardless of how it was orphaned (this launcher's own bug, a crash, a laptop
    sleep, or a second `scripts.start` started by hand) — there's no state file that can go
    missing or go stale itself.

    Never returned (C1, 2026-09-30): this process, **any of its ancestors**, and any process
    whose argv[0] is ``caffeinate``. Under launchd the job is
    ``caffeinate -i -s <python> -m scripts.start``; the wrapper's own command line contains
    "scripts.start", so without these exclusions every start killed its own caffeinate parent
    and sleep prevention was silently off. A stray *child* of some other caffeinate wrapper
    is still caught — killing it lets that wrapper exit on its own.
    """
    own_pid = os.getpid()
    patterns: set[str] = {
        "scripts.start",
        EOD_MODULE,
        MASTERMIND_MODULE,
        COMMUNITY_MODULE,
        *(str(cfg["module"]) for cfg in SERVICES.values()),
    }
    try:
        out = subprocess.run(
            ["ps", "-eo", "pid,ppid,command"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        log.warning("Could not scan for stale processes (%s) — skipping the check", exc)
        return []

    procs: dict[int, tuple[int, str]] = {}
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 2)
        if len(parts) != 3:
            continue
        pid_str, ppid_str, cmd = parts
        try:
            procs[int(pid_str)] = (int(ppid_str), cmd)
        except ValueError:
            continue

    # Walk our own ancestry: os.getppid() first (authoritative for the direct parent), then
    # the ps table for everything above it. Bounded against a malformed/cyclic table.
    ancestors: set[int] = set()
    cur = os.getppid()
    while cur > 1 and cur not in ancestors and len(ancestors) < 64:
        ancestors.add(cur)
        cur = procs.get(cur, (0, ""))[0]

    stale = []
    for pid, (_ppid, cmd) in procs.items():
        if pid == own_pid or pid in ancestors:
            continue
        if os.path.basename(cmd.split(None, 1)[0]) == "caffeinate":
            continue
        if any(pat in cmd for pat in patterns):
            stale.append(pid)
    return stale


def _kill_stale_processes() -> None:
    """Terminate any leftover daemon process from a prior session before we launch new ones.

    Without this, a survivor left behind by a hung/skipped shutdown (see the module
    docstring — 2026-08-27) fights the new session over the Telegram bot token
    (`telegram.error.Conflict`) and clientIds (Error 326), leaving /status, /scan, and the
    intraday loop dark until someone finds and kills it by hand.
    """
    stale = _find_stale_pids()
    if not stale:
        return
    log.warning(
        "Found %d stale process(es) from a prior session still running (%s) — terminating "
        "before startup",
        len(stale),
        stale,
    )
    for pid in stale:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)

    deadline = time.monotonic() + STALE_KILL_GRACE_SECONDS
    remaining = set(stale)
    while remaining and time.monotonic() < deadline:
        time.sleep(0.5)
        remaining = {pid for pid in remaining if _pid_alive(pid)}
    for pid in remaining:
        log.warning("Stale PID %d did not exit after SIGTERM — sending SIGKILL", pid)
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def _note_restart(name: str) -> None:
    """Record that the launcher restarted service *name*, for the watchdog's crash-loop check
    (``data/launcher_restarts.json``, audit A13-F04). Never raises: a record that cannot be
    written must not stop a restart."""
    try:
        from src.common import launcher_restarts

        launcher_restarts.record_restart(name)
    except Exception:
        log.warning("could not record the restart of %s", name, exc_info=True)


def _start(name: str) -> subprocess.Popen:
    cfg = SERVICES[name]
    log_fh = _open_log(cfg["log"])
    proc = subprocess.Popen(
        [PYTHON, "-m", cfg["module"]],
        cwd=PROJECT_ROOT,
        stdout=log_fh,
        stderr=log_fh,
    )
    log.info("Started %s  PID=%d  → %s", cfg["label"], proc.pid, cfg["log"])
    return proc


# --- EOD scheduling -------------------------------------------------------


def _eod_time() -> tuple[int, int, ZoneInfo]:
    """Parse ``scheduler.eod_report`` (HH:MM) and timezone from config."""
    from src.common.config import get_config

    sched = get_config().scheduler
    hh, mm = (int(p) for p in sched.eod_report.split(":"))
    return hh, mm, ZoneInfo(sched.timezone)


def _read_eod_last_run() -> date | None:
    """Last date the EOD report was launched, or None. Tolerant of a missing/corrupt file."""
    try:
        raw = json.loads(EOD_STATE_FILE.read_text())
        return date.fromisoformat(raw["last_run"])
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return None


def _write_eod_last_run(d: date) -> None:
    """Record that the EOD report was launched on *d* (a fresh day: no retry spent, no failure)."""
    EOD_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    EOD_STATE_FILE.write_text(json.dumps({"last_run": d.isoformat()}))


def _read_eod_retry() -> tuple[date | None, float | None]:
    """``(retried_on, failed_at)`` from the state file: the ET day the one same-day retry was
    spent (None if not yet), and the wall-clock second the last run was killed or exited non-zero
    (None if it did not fail). A state file written before the retry existed has neither key;
    a missing or damaged file reads ``(None, None)``."""
    try:
        raw = json.loads(EOD_STATE_FILE.read_text())
    except (OSError, ValueError, TypeError):
        return None, None
    if not isinstance(raw, dict):
        return None, None
    try:
        retried_on = date.fromisoformat(raw["retried_on"])
    except (KeyError, TypeError, ValueError):
        retried_on = None
    try:
        failed_at = float(raw["failed_at"])
    except (KeyError, TypeError, ValueError):
        failed_at = None
    return retried_on, failed_at


def _write_eod_state(last_run: date, retried_on: date | None, failed_at: float | None) -> None:
    payload: dict[str, str | float] = {"last_run": last_run.isoformat()}
    if retried_on is not None:
        payload["retried_on"] = retried_on.isoformat()
    if failed_at is not None:
        payload["failed_at"] = failed_at
    EOD_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    EOD_STATE_FILE.write_text(json.dumps(payload))


def _eod_should_fire(now: datetime, last_run: date | None, hh: int, mm: int) -> bool:
    """Pure decision: fire the EOD report iff *now* is a trading day, at/after HH:MM ET,
    and it has not already fired today. *now* must be timezone-aware (ET)."""
    from src.common.market_hours import is_trading_day

    today = now.date()
    if last_run == today:
        return False
    if not is_trading_day(today):
        return False
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return now >= target


def _eod_should_retry(
    now_et: datetime,
    last_run: date | None,
    retried_on: date | None,
    failed_at: float | None,
    now: float,
) -> bool:
    """Pure decision: retry a failed EOD once the same ET day (R-11, 2026-12-16).

    True iff the run launched today failed (killed past its ceiling or a non-zero exit, so
    *failed_at* is set), at least ``EOD_RETRY_DELAY_MINUTES`` have passed since the failure (a
    flapping Gateway or a sleeping host gets time to settle), the one retry is not already spent
    today, and it is still the same ET day. A second failure is therefore never retried: a run
    that keeps failing stops burning the day, as the same-day suppression always intended.
    """
    today = now_et.date()
    if last_run != today or retried_on == today or failed_at is None:
        return False
    return now - failed_at >= EOD_RETRY_DELAY_MINUTES * 60


def _eod_timeout_minutes() -> int:
    """``scheduler.eod_timeout_minutes`` — the hard ceiling on a single EOD run."""
    from src.common.config import get_config

    return get_config().scheduler.eod_timeout_minutes


class _Child(NamedTuple):
    pid: int
    started: str  # ps's start time: a pid alone may since belong to another process


def _process_table() -> dict[int, tuple[int, str]]:
    """``{pid: (ppid, start time)}``. Never the command lines: the Gateway's holds the login."""
    try:
        out = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,lstart="], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    table: dict[int, tuple[int, str]] = {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), parts[2].strip())
    return table


def _descendants(pid: int) -> list[_Child]:
    """Every process under *pid*, which must be this launcher's own child (else nothing)."""
    table = _process_table()
    if table.get(pid, (0, ""))[0] != os.getpid():
        return []
    out: list[_Child] = []
    level = {pid}
    while level:
        level = {p for p, (parent, _) in table.items() if parent in level}
        out += [_Child(p, table[p][1]) for p in sorted(level)]
    return out


def _end_orphans(children: list[_Child]) -> list[int]:
    """SIGTERM what is left of *children*, read before their parent was stopped: a run killed
    while it waits on ``claude -p`` leaves that call running, and spending usage, on its own (the
    signal reaches the parent only). Returns the pids signalled."""
    if not children:
        return []
    table = _process_table()
    left = [c.pid for c in children if table.get(c.pid, (0, ""))[1] == c.started]
    for pid in left:
        log.info("Ending PID %d, left behind by the process just stopped", pid)
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGTERM)
    return left


def _kill_hung_eod(proc: subprocess.Popen, grace_seconds: float, label: str = "EOD") -> None:
    """Escalate a hung one-shot (the EOD report, or a Mastermind run): SIGTERM, then SIGKILL if
    it hasn't exited after *grace_seconds*, then whatever it had started (``_end_orphans``).
    Mirrors ``_stop_all``'s termination sequence for the supervised daemons."""
    children = _descendants(proc.pid)
    proc.terminate()
    try:
        proc.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        log.warning(
            "%s PID %d did not exit within %.0fs of SIGTERM — sending SIGKILL",
            label,
            proc.pid,
            grace_seconds,
        )
        proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)
    _end_orphans(children)


def _supervise_eod_outcome(
    eod_proc: subprocess.Popen | None,
    eod_start_time: float | None,
    eod_timeout_minutes: float,
    now: float,
) -> tuple[subprocess.Popen | None, float | None, bool]:
    """``_supervise_eod`` plus whether the run that just freed the slot **failed** (killed past
    the ceiling, or exited non-zero): ``(proc, start_time, failed)``."""
    if eod_proc is None:
        return None, None, False
    rc = eod_proc.poll()
    if rc is not None:
        log.info("%s finished (rc=%d)", EOD_LABEL, rc)
        return None, None, rc != 0
    started_at = eod_start_time if eod_start_time is not None else now
    elapsed_min = (now - started_at) / 60.0
    if elapsed_min > eod_timeout_minutes:
        log.error("EOD exceeded %d min — killed", eod_timeout_minutes)
        _kill_hung_eod(eod_proc, STOP_GRACE_SECONDS)
        return None, None, True
    return eod_proc, eod_start_time, False


def _supervise_eod(
    eod_proc: subprocess.Popen | None,
    eod_start_time: float | None,
    eod_timeout_minutes: float,
    now: float,
) -> tuple[subprocess.Popen | None, float | None]:
    """One scheduler-loop tick's worth of EOD-subprocess supervision.

    Returns ``(None, None)`` once the run is no longer occupying the slot — either it exited
    on its own (logged at INFO), or it exceeded *eod_timeout_minutes* and was killed (logged
    at ERROR). A hung EOD used to block every later EOD forever, since the launcher only ever
    spawned a new one once ``eod_proc.poll()`` was not None (2026-09-29: one run was still
    alive >11h after it started). Otherwise returns the pair unchanged so the caller keeps
    waiting.

    *now* and *eod_start_time* are wall-clock readings (``time.time()``): the monotonic clock
    stops while the Mac sleeps, so a run that straddled a sleep was never killed on time. The
    deadline means "do not let this child outlive its window", which is real time.
    """
    proc, started, _failed = _supervise_eod_outcome(
        eod_proc, eod_start_time, eod_timeout_minutes, now
    )
    return proc, started


def _eod_tick(
    eod_proc: subprocess.Popen | None,
    eod_start_time: float | None,
    eod_last_run: date | None,
    *,
    now_et: datetime,
    now: float,
    eod_hh: int,
    eod_mm: int,
    eod_timeout_minutes: float,
    start_fn=None,
    sleep_clock: SleepClock | None = None,
) -> tuple[subprocess.Popen | None, float | None, date | None]:
    """The scheduler loop's full per-iteration EOD decision: supervise any running EOD (killing
    one that hung past *eod_timeout_minutes*), then start a new one if none is running and one
    is due.

    A live ``eod_proc`` only ever exists because *some* earlier tick already set
    ``eod_last_run`` to today when it spawned it, and ``_eod_should_fire`` refuses to fire twice
    in one day, so a freed slot does not start the scheduled run again until the next trading
    day: without that, a run that keeps hanging would kill and respawn in a tight loop.

    **The one retry (R-11, 2026-12-16).** A run that was killed, or exited non-zero, loses the
    day's measurement rows for good, so it is run once more the same ET day, not before
    ``EOD_RETRY_DELAY_MINUTES`` after it failed (``_eod_should_retry``). The failure time and
    the spent retry (``retried_on``) are kept in the state file, so a launcher restart in
    between neither forgets the failure nor retries twice. A second failure is not retried.

    **A run lost to a sleep (2026-12-25)** spends no retry: the failure was the host's, and on
    2026-12-23 the one retry went to a dark wake and was killed the same way. Any retry also
    waits until the host has stayed awake for ``AWAKE_BEFORE_RETRY_SECONDS``.
    """
    if start_fn is None:
        start_fn = _start_eod
    began = eod_start_time
    eod_proc, eod_start_time, failed = _supervise_eod_outcome(
        eod_proc, eod_start_time, eod_timeout_minutes, now
    )
    if eod_proc is not None:
        return eod_proc, eod_start_time, eod_last_run
    if failed and eod_last_run is not None:
        retried_on, _ = _read_eod_retry()
        if sleep_clock is not None and began is not None and sleep_clock.slept_since(began):
            log.warning("The Mac slept during the EOD run — its retry is kept")
            retried_on = None
        _try_write_eod_state(eod_last_run, retried_on, now)
    if _eod_should_fire(now_et, eod_last_run, eod_hh, eod_mm):
        eod_proc = start_fn()
        eod_start_time = now
        eod_last_run = now_et.date()
        _write_eod_last_run(eod_last_run)
    elif eod_last_run == now_et.date():
        retried_on, failed_at = _read_eod_retry()
        awake = sleep_clock is None or sleep_clock.awake_for(now) >= AWAKE_BEFORE_RETRY_SECONDS
        if awake and _eod_should_retry(now_et, eod_last_run, retried_on, failed_at, now):
            log.warning("EOD failed earlier today — running it once more")
            eod_proc = start_fn()
            eod_start_time = now
            _try_write_eod_state(eod_last_run, now_et.date(), None)
    return eod_proc, eod_start_time, eod_last_run


def _try_write_eod_state(last_run: date, retried_on: date | None, failed_at: float | None) -> None:
    try:
        _write_eod_state(last_run, retried_on, failed_at)
    except OSError:
        log.warning("%s: could not save the scheduler state", EOD_LABEL, exc_info=True)


def _start_eod() -> subprocess.Popen:
    log_fh = _open_log(EOD_LOG)
    proc = subprocess.Popen(
        [PYTHON, "-m", EOD_MODULE],
        cwd=PROJECT_ROOT,
        stdout=log_fh,
        stderr=log_fh,
    )
    log.info("Started %s  PID=%d  → %s", EOD_LABEL, proc.pid, EOD_LOG)
    return proc


# --- Mastermind scheduling ------------------------------------------------

# The scheduler state: the ET day each slot was spawned (``brief``, ``check``, ``brief_retry``)
# and ``brief_usage_retry``, an epoch second (a float).
MastermindState = dict[str, Any]


def _read_mastermind_state() -> MastermindState:
    """The ET day each daily slot (``brief``, ``check``) was last spawned, ``brief_retry``, the
    brief slot whose one retry is spent (R-12), and ``brief_usage_retry``, the epoch second of the
    last usage-limit retry (R-16). Tolerant of a missing or damaged file, and of one written
    before either retry key existed."""
    try:
        raw = json.loads(MASTERMIND_STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}
    out: MastermindState = {}
    for kind in ("brief", "check", "brief_retry", "brief_slept"):
        try:
            out[kind] = date.fromisoformat(raw[kind])
        except (KeyError, TypeError, ValueError):
            continue
    try:
        stamp = raw["brief_usage_retry"]
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
            out["brief_usage_retry"] = float(stamp)
    except (KeyError, TypeError):
        pass
    return out


def _write_mastermind_state(state: MastermindState) -> None:
    MASTERMIND_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    MASTERMIND_STATE_FILE.write_text(
        json.dumps({k: v.isoformat() if isinstance(v, date) else v for k, v in state.items()})
    )


def _mastermind_due(
    now_et: datetime,
    state: MastermindState,
    last_amend_poll: float | None,
    now: float,
    mcfg,
) -> str | None:
    """Pure decision: the Mastermind run due at *now_et* (aware, ET). The brief, then the check,
    each once on a trading day at or after its time; else an amendment poll inside the intraday
    window once the last one is ``trigger_poll_minutes`` old, unless the day's amendment budget
    is spent. None while disabled."""
    from src.common.market_hours import is_trading_day

    today = now_et.date()
    if not mcfg.enabled or not is_trading_day(today):
        return None
    clock = now_et.strftime("%H:%M")  # the configured times are zero-padded HH:MM
    for kind, at in (("brief", mcfg.brief_time), ("check", mcfg.check_time)):
        if state.get(kind) != today and clock >= at:
            return kind
    if not mcfg.intraday_from <= clock < mcfg.intraday_until:
        return None
    wait = mcfg.trigger_poll_minutes * 60
    if last_amend_poll is not None and now - last_amend_poll < wait:
        return None
    try:  # a spent budget cannot amend again: no process is started to find that out (MM-2)
        from src.common import brief_view

        if brief_view.amend_budget_spent(today):
            return None
    except Exception:  # unreadable: poll as before
        log.debug("Mastermind: amendment budget unreadable; polling", exc_info=True)
    return "amend"


def _start_mastermind(kind: str, plan_day: date | None = None) -> subprocess.Popen:
    """Spawn one Mastermind run. *plan_day* (a brief retry only, review C-1, 2026-12-23) goes to
    the child as ``--plan-day``: a retry after midnight ET would otherwise plan the session after
    the one it was asked to plan. The scheduled brief passes nothing."""
    # The child keeps its own copy of the log handle; ours is closed at once, or a poll every few
    # minutes would leak one each time.
    with _open_log(MASTERMIND_LOG) as log_fh:
        proc = subprocess.Popen(
            [
                PYTHON,
                "-m",
                MASTERMIND_MODULE,
                "--kind",
                kind,
                *(["--plan-day", plan_day.isoformat()] if plan_day is not None else []),
            ],
            cwd=PROJECT_ROOT,
            stdout=log_fh,
            stderr=log_fh,
        )
    level = logging.DEBUG if kind == "amend" else logging.INFO
    log.log(level, "Started %s %s  PID=%d  → %s", MASTERMIND_LABEL, kind, proc.pid, MASTERMIND_LOG)
    return proc


def _supervise_oneshot(
    proc: subprocess.Popen | None,
    start_time: float | None,
    timeout_minutes: float,
    now: float,
    label: str,
) -> tuple[subprocess.Popen | None, float | None, bool]:
    """``_supervise_eod``'s logic for another one-shot: free the slot once it has exited, or once
    it is killed for running past *timeout_minutes*. The third value is True only when this call
    killed it (the Mastermind's brief is then run once more, R-12)."""
    if proc is None:
        return None, None, False
    rc = proc.poll()
    if rc is not None:
        level = logging.DEBUG if rc == 0 else logging.WARNING
        log.log(level, "%s finished (rc=%d)", label, rc)
        return None, None, False
    started_at = start_time if start_time is not None else now
    if (now - started_at) / 60.0 > timeout_minutes:
        log.error("%s exceeded %d min — killed", label, timeout_minutes)
        _kill_hung_eod(proc, STOP_GRACE_SECONDS, label)
        return None, None, True
    return proc, start_time, False


def _supervise_mastermind(
    proc: subprocess.Popen | None,
    start_time: float | None,
    timeout_minutes: float,
    now: float,
) -> tuple[subprocess.Popen | None, float | None, bool]:
    return _supervise_oneshot(proc, start_time, timeout_minutes, now, MASTERMIND_LABEL)


def _brief_status(plan_day: date) -> str | None:
    """How the brief for *plan_day* stands in the Mastermind's store (``ok``, ``missing``,
    ``running``), or None when there is no run or the store cannot be read. Read through
    ``src.common.brief_view`` (``mode=ro``, plain SQL), lazily: the launcher loads no wheel layer
    at import."""
    try:
        from src.common import brief_view

        return brief_view.run_status(plan_day, "brief")
    except Exception:
        log.warning("%s: could not read the brief's run record", MASTERMIND_LABEL, exc_info=True)
        return None


def _brief_slot_open(now_et: datetime, day: date, mcfg) -> tuple[date, bool]:
    """``(plan_day, still_useful)`` for the brief spawned on *day*: its plan day is the next
    session, and a brief is still of use while that day's check time is ahead."""
    from src.common.market_hours import next_session

    plan_day = next_session(day)
    hh, mm = (int(p) for p in mcfg.check_time.split(":"))
    check = datetime(plan_day.year, plan_day.month, plan_day.day, hh, mm, tzinfo=now_et.tzinfo)
    return plan_day, now_et < check


def _brief_slept_retry_due(
    now_et: datetime,
    state: MastermindState,
    now: float,
    sleep_clock: SleepClock | None,
    mcfg,
) -> bool:
    """Run a brief that was lost to a sleep, once the host has stayed awake."""
    day = state.get("brief")
    if day is None or state.get("brief_slept") != day:
        return False
    if sleep_clock is not None and sleep_clock.awake_for(now) < AWAKE_BEFORE_RETRY_SECONDS:
        return False
    plan_day, useful = _brief_slot_open(now_et, day, mcfg)
    return useful and _brief_status(plan_day) != "ok"


def _brief_retry_due(now_et: datetime, state: MastermindState, killed: bool, mcfg) -> bool:
    """Pure-ish decision (R-12, 2026-12-16): run the brief once more the same plan day.

    True iff the brief slot was used (``state["brief"]`` is the ET day it was spawned), that
    slot's one retry is not spent, the check time of the plan day (the next session after the
    brief's day) is still ahead, and the brief was killed or ended ``missing`` (the Mastermind's
    run record says so: an ``ok`` run, no record and an unreadable store all read as no retry).
    """
    day = state.get("brief")
    if day is None or state.get("brief_retry") == day:
        return False
    plan_day, useful = _brief_slot_open(now_et, day, mcfg)
    return useful and (killed or _brief_status(plan_day) == "missing")


def _latest_brief_run(plan_day: date):
    """The newest brief run for *plan_day* (``brief_view.latest_run``), or None when there is none,
    when any run of the day ended ``ok`` (no retry once a brief is ``ok``) or when the store cannot
    be read. Lazy, like ``_brief_status``."""
    try:
        from src.common import brief_view

        if brief_view.run_status(plan_day, "brief") == "ok":
            return None
        return brief_view.latest_run(plan_day, "brief")
    except Exception:
        log.warning("%s: could not read the brief's run record", MASTERMIND_LABEL, exc_info=True)
        return None


def _usage_retry_due(
    now_et: datetime,
    plan_day: date,
    last,
    last_retry_at: float | None,
    now: float,
    mcfg,
) -> bool:
    """Pure decision (R-16, week review 2026-12-23): run a usage-limited brief again.

    True iff *last* (the plan day's newest brief run, a ``brief_view.RunView``) ended ``missing``
    with cause ``usage_limit``, *now_et* (aware, ET) is before ``usage_retry_until_et`` on
    *plan_day*, and at least ``usage_retry_minutes`` have passed since the later of the last usage
    retry (*last_retry_at*, epoch seconds) and that run's end, so the first retry waits the same
    interval as the rest. An ``ok`` run, any other missing cause (R-12's one retry covers those),
    a run still ``running`` and no run all read as no retry.
    """
    if last is None or last.status != "missing" or last.cause != "usage_limit":
        return False
    hh, mm = (int(p) for p in mcfg.usage_retry_until_et.split(":"))
    if now_et >= datetime(
        plan_day.year, plan_day.month, plan_day.day, hh, mm, tzinfo=now_et.tzinfo
    ):
        return False
    marks = [last_retry_at] if last_retry_at is not None else []
    if last.finished_at is not None:
        marks.append(last.finished_at.timestamp())
    return not marks or now - max(marks) >= mcfg.usage_retry_minutes * 60


def _mastermind_tick(
    proc: subprocess.Popen | None,
    start_time: float | None,
    state: MastermindState,
    last_poll: float | None,
    *,
    now_et: datetime,
    now: float,
    mcfg,
    start_fn=None,
    sleep_clock: SleepClock | None = None,
) -> tuple[subprocess.Popen | None, float | None, MastermindState, float | None]:
    """One scheduler-loop pass for the Mastermind: supervise a running run, then spawn at most
    one that is due. A brief or check slot is marked used when it is spawned, so neither a kill
    nor a restart fires it twice that day.

    **The one brief retry (R-12, 2026-12-16).** A brief that was killed past its ceiling, or whose
    run ended ``missing``, is spawned once more the same plan day while the plan day's check time
    is still ahead (``_brief_retry_due``): a night's kill of the host's sleep used to leave the
    next session with no plan. The spent retry is kept in the state file (``brief_retry``), so a
    second failure, or a launcher restart, never runs it a third time.

    **The usage-limit retry (R-16, 2026-12-23).** A brief whose newest run ended ``missing`` with
    cause ``usage_limit`` is spawned again every ``usage_retry_minutes`` until
    ``usage_retry_until_et`` on its plan day (``_usage_retry_due``), apart from R-12's one retry
    and with no cap on the count. The time of the last one is ``brief_usage_retry`` in the state
    (and the state file), so a restart does not retry early; an ``ok`` brief is never retried.

    **A brief lost to a sleep (2026-12-25)** spends no retry: it is noted as ``brief_slept`` and
    run once the host has stayed awake, while the check time is still ahead.
    """
    if start_fn is None:
        start_fn = _start_mastermind
    ended = proc is not None
    began = start_time
    proc, start_time, killed = _supervise_mastermind(
        proc, start_time, mcfg.run_timeout_minutes, now
    )
    if proc is not None:
        return proc, start_time, state, last_poll
    slept = (
        ended and sleep_clock is not None and began is not None and sleep_clock.slept_since(began)
    )
    if slept and mcfg.enabled and state.get("brief") is not None:
        plan_day, useful = _brief_slot_open(now_et, state["brief"], mcfg)
        if useful and _brief_status(plan_day) != "ok":
            log.warning("The Mac slept during the brief — it runs again once the Mac stays awake")
            state = {k: v for k, v in state.items() if k != "brief_retry"}
            state["brief_slept"] = state["brief"]
            _try_write_mastermind_state(state)
    kind = _mastermind_due(now_et, state, last_poll, now, mcfg)
    retry = False
    retry_day: date | None = None  # a retry's plan day goes to the child (review C-1)
    if kind is None and mcfg.enabled:
        if _brief_slept_retry_due(now_et, state, now, sleep_clock, mcfg) or (
            ended and not slept and _brief_retry_due(now_et, state, killed, mcfg)
        ):
            from src.common.market_hours import next_session

            kind, retry = "brief", True
            retry_day = next_session(state["brief"])
    usage = False
    if kind is None and mcfg.enabled and state.get("brief") is not None:
        from src.common.market_hours import next_session

        plan_day = next_session(state["brief"])
        if _usage_retry_due(
            now_et,
            plan_day,
            _latest_brief_run(plan_day),
            state.get("brief_usage_retry"),
            now,
            mcfg,
        ):
            kind, usage, retry_day = "brief", True, plan_day
    if kind is None:
        return None, None, state, last_poll
    # a double that takes the kind alone still works for the scheduled spawn
    proc = start_fn(kind) if retry_day is None else start_fn(kind, plan_day=retry_day)
    if kind == "amend":
        last_poll = now
    else:
        if usage:
            state = {**state, "brief_usage_retry": now}
        elif retry:
            state = {k: v for k, v in state.items() if k != "brief_slept"}
            state["brief_retry"] = state["brief"]
        else:
            state = {**state, kind: now_et.date()}
        _try_write_mastermind_state(state)
    return proc, now, state, last_poll


def _try_write_mastermind_state(state: MastermindState) -> None:
    try:
        _write_mastermind_state(state)
    except OSError:
        log.warning("%s: could not save the scheduler state", MASTERMIND_LABEL, exc_info=True)


# --- Community scan scheduling --------------------------------------------


def _read_community_last_slot() -> date | None:
    """The date of the last weekly slot that was run. Tolerant of a missing or damaged file."""
    try:
        return date.fromisoformat(json.loads(COMMUNITY_STATE_FILE.read_text())["last_slot"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_community_last_slot(d: date) -> None:
    """Records the slot just spawned; a new slot starts with its one retry unspent."""
    COMMUNITY_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    COMMUNITY_STATE_FILE.write_text(json.dumps({"last_slot": d.isoformat()}))


def _read_community_retry() -> date | None:
    """The slot whose one retry (after a kill) is spent. Tolerant of a missing or damaged file."""
    try:
        return date.fromisoformat(json.loads(COMMUNITY_STATE_FILE.read_text())["community_retry"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_community_retry(slot: date) -> None:
    last = _read_community_last_slot()
    COMMUNITY_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    COMMUNITY_STATE_FILE.write_text(
        json.dumps(
            {
                "last_slot": (last or slot).isoformat(),
                "community_retry": slot.isoformat(),
            }
        )
    )


def _community_due(now_et: datetime, last_slot: date | None, ccfg) -> date | None:
    """Pure decision: the weekly slot to run at *now_et* (aware, ET), else None. A slot is the
    newest ``run_day`` / ``run_time_et`` already past. It runs while the market is open (from half
    an hour after the open), or regardless once it is ``max_wait_days`` old."""
    from src.common.market_hours import minutes_since_open, session_close

    if not ccfg.enabled:
        return None
    hh, mm = (int(p) for p in ccfg.run_time_et.split(":"))
    days_back = (now_et.weekday() - ccfg.run_weekday) % 7
    slot = (now_et - timedelta(days=days_back)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if slot > now_et:
        slot -= timedelta(days=7)
    if last_slot is not None and last_slot >= slot.date():
        return None
    if now_et.weekday() == ccfg.run_weekday and slot.date() < now_et.date():
        return None  # today's own slot is coming
    open_for = minutes_since_open(now_et)
    close = session_close(now_et.date())
    if (
        open_for is not None
        and close is not None
        and open_for >= COMMUNITY_MINUTES_AFTER_OPEN
        and datetime.combine(now_et.date(), close, tzinfo=now_et.tzinfo) - now_et
        >= timedelta(minutes=COMMUNITY_MINUTES_BEFORE_CLOSE)
    ):
        return slot.date()
    if now_et - slot >= timedelta(days=ccfg.max_wait_days):
        return slot.date()
    return None


def _start_community() -> subprocess.Popen:
    with _open_log(COMMUNITY_LOG) as log_fh:  # the child keeps its own handle
        proc = subprocess.Popen(
            [PYTHON, "-m", COMMUNITY_MODULE],
            cwd=PROJECT_ROOT,
            stdout=log_fh,
            stderr=log_fh,
        )
    log.info("Started %s  PID=%d  → %s", COMMUNITY_LABEL, proc.pid, COMMUNITY_LOG)
    return proc


def _community_tick(
    proc: subprocess.Popen | None,
    start_time: float | None,
    last_slot: date | None,
    *,
    now_et: datetime,
    now: float,
    ccfg,
    start_fn=None,
) -> tuple[subprocess.Popen | None, float | None, date | None]:
    """One scheduler-loop pass: supervise a running scan, then spawn one that is due. The slot is
    marked used when it is spawned, so a restart never runs it twice. A scan the launcher kills is
    run once more (state key ``community_retry``, W-14 U-2); a second kill is not retried."""
    if start_fn is None:
        start_fn = _start_community
    proc, start_time, killed = _supervise_oneshot(
        proc, start_time, ccfg.run_timeout_minutes, now, COMMUNITY_LABEL
    )
    if proc is not None:
        return proc, start_time, last_slot
    if killed and last_slot is not None and _read_community_retry() != last_slot:
        try:  # spend the retry before spawning: a crash here never retries twice
            _write_community_retry(last_slot)
        except OSError:
            log.warning("%s: could not save the retry state", COMMUNITY_LABEL, exc_info=True)
            return None, None, last_slot
        log.warning("%s was killed; running it once more", COMMUNITY_LABEL)
        return start_fn(), now, last_slot
    due = _community_due(now_et, last_slot, ccfg)
    if due is None:
        return None, None, last_slot
    proc = start_fn()
    try:
        _write_community_last_slot(due)
    except OSError:
        log.warning("%s: could not save the scheduler state", COMMUNITY_LABEL, exc_info=True)
    return proc, now, due


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="IBKR daemon launcher")
    parser.add_argument("--no-monitor", action="store_true", help="Skip intraday monitor")
    parser.add_argument("--no-approval", action="store_true", help="Skip approval service")
    parser.add_argument("--no-api", action="store_true", help="Skip the web API")
    parser.add_argument("--no-research", action="store_true", help="Skip the research worker")
    parser.add_argument(
        "--no-spreads", action="store_true", help="Skip the daily credit-spread service"
    )
    parser.add_argument("--no-news", action="store_true", help="Skip the news service")
    parser.add_argument(
        "--no-value", action="store_true", help="Skip the value book's nightly service"
    )
    parser.add_argument("--no-eod", action="store_true", help="Skip the built-in EOD scheduler")
    parser.add_argument(
        "--no-mastermind", action="store_true", help="Skip the Mastermind's scheduled runs"
    )
    parser.add_argument(
        "--no-community", action="store_true", help="Skip the weekly community scan"
    )
    return parser


def _active_services(args: argparse.Namespace) -> list[str]:
    return [k for k in SERVICES if not getattr(args, f"no_{k}", False)]


def main() -> None:
    args = _build_parser().parse_args()

    active = _active_services(args)
    if not active and args.no_eod:
        log.error("No services selected — nothing to start.")
        sys.exit(1)

    procs: dict[str, subprocess.Popen | None] = {k: None for k in active}
    restart_delays: dict[str, float] = {k: 5.0 for k in active}

    # One-shot EOD report subprocess (not supervised/restarted — it exits when done, or is
    # killed by _supervise_eod after eod_timeout_minutes).
    eod_proc: subprocess.Popen | None = None
    eod_start_time: float | None = None
    eod_last_run = _read_eod_last_run()
    eod_hh, eod_mm, eod_tz = (None, None, None)
    eod_timeout_minutes: float | None = None
    if not args.no_eod:
        eod_hh, eod_mm, eod_tz = _eod_time()
        eod_timeout_minutes = _eod_timeout_minutes()

    # The Mastermind's one-shots, one at a time (neither supervised nor restarted); nothing is
    # spawned while mastermind.enabled is false.
    mm_proc: subprocess.Popen | None = None
    mm_start: float | None = None
    mm_poll: float | None = None
    mm_state: MastermindState = {}
    mcfg = None
    if not args.no_mastermind:
        from src.common.config import get_config

        mcfg = get_config().mastermind
        mm_state = _read_mastermind_state()

    # The weekly community scan; nothing is spawned while community.enabled is false.
    community_proc: subprocess.Popen | None = None
    community_start: float | None = None
    community_last: date | None = None
    ccfg = None
    if not args.no_community:
        from src.common.config import get_config

        ccfg = get_config().community
        community_last = _read_community_last_slot()

    def _stop_all(signum, frame):
        log.info("Received signal %s — stopping all daemons…", signum)
        targets: list[subprocess.Popen] = []
        running = [p for p in (*procs.values(), eod_proc, mm_proc, community_proc) if p]
        children = [c for p in running if p.poll() is None for c in _descendants(p.pid)]
        for name, proc in procs.items():
            if proc and proc.poll() is None:
                log.info("Terminating %s (PID %d)", name, proc.pid)
                proc.terminate()
                targets.append(proc)
        if eod_proc and eod_proc.poll() is None:
            log.info("Terminating %s (PID %d)", EOD_LABEL, eod_proc.pid)
            eod_proc.terminate()
            targets.append(eod_proc)
        if mm_proc and mm_proc.poll() is None:
            log.info("Terminating %s (PID %d)", MASTERMIND_LABEL, mm_proc.pid)
            mm_proc.terminate()
            targets.append(mm_proc)
        if community_proc and community_proc.poll() is None:
            log.info("Terminating %s (PID %d)", COMMUNITY_LABEL, community_proc.pid)
            community_proc.terminate()
            targets.append(community_proc)

        # SIGTERM alone doesn't guarantee an exit — a hung shutdown (e.g. an unbounded await
        # in cleanup) can ignore it indefinitely. Wait up to STOP_GRACE_SECONDS total (shared
        # across all targets, not per-process) and SIGKILL anything still alive after that, so
        # this process never exits leaving an orphaned survivor behind (2026-08-27 incident).
        deadline = time.monotonic() + STOP_GRACE_SECONDS
        for proc in targets:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                log.warning(
                    "PID %d did not exit within %.0fs of SIGTERM — sending SIGKILL",
                    proc.pid,
                    STOP_GRACE_SECONDS,
                )
                proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=5)
        _end_orphans(children)
        sys.exit(0)

    signal.signal(signal.SIGINT, _stop_all)
    signal.signal(signal.SIGTERM, _stop_all)

    _kill_stale_processes()
    _check_ollama()

    if STARTUP_GRACE_SECONDS > 0:
        log.info(
            "Waiting %.0fs before starting daemons so IB Gateway can release any client IDs "
            "held by a prior session…",
            STARTUP_GRACE_SECONDS,
        )
        time.sleep(STARTUP_GRACE_SECONDS)

    for name in active:
        procs[name] = _start(name)

    if args.no_eod:
        log.info("All daemons running. EOD scheduler DISABLED (--no-eod).")
    else:
        log.info(
            "All daemons running. EOD report scheduled for %02d:%02d %s on trading days.",
            eod_hh,
            eod_mm,
            eod_tz.key,
        )
    if mcfg is not None and mcfg.enabled:
        log.info(
            "Mastermind on trading days (ET): brief %s, check %s, amendment polls %s to %s.",
            mcfg.brief_time,
            mcfg.check_time,
            mcfg.intraday_from,
            mcfg.intraday_until,
        )
    if ccfg is not None and ccfg.enabled:
        log.info(
            "Community scan weekly: %s %s ET (a missed week runs at the next open session).",
            ccfg.run_day,
            ccfg.run_time_et,
        )

    sleep_clock = SleepClock()
    while True:
        time.sleep(10)
        if sleep_clock.tick():
            log.warning("The Mac was asleep and has woken")
        for name in active:
            proc = procs[name]
            if proc is None:
                continue
            rc = proc.poll()
            if rc is not None:
                delay = restart_delays[name]
                log.warning(
                    "%s exited (rc=%d) — restarting in %.0fs…",
                    SERVICES[name]["label"],
                    rc,
                    delay,
                )
                time.sleep(delay)
                restart_delays[name] = min(delay * 2, 120)
                procs[name] = _start(name)
                _note_restart(name)
            else:
                restart_delays[name] = 5.0

        # EOD scheduler: fire once per trading day at the configured ET time. Also kills a
        # run that has exceeded eod_timeout_minutes so one hung EOD can't block every later
        # one (2026-09-29).
        if not args.no_eod:
            eod_proc, eod_start_time, eod_last_run = _eod_tick(
                eod_proc,
                eod_start_time,
                eod_last_run,
                now_et=datetime.now(eod_tz),
                now=time.time(),
                eod_hh=eod_hh,
                eod_mm=eod_mm,
                eod_timeout_minutes=eod_timeout_minutes,
                sleep_clock=sleep_clock,
            )

        if not args.no_mastermind:
            try:
                mm_proc, mm_start, mm_state, mm_poll = _mastermind_tick(
                    mm_proc,
                    mm_start,
                    mm_state,
                    mm_poll,
                    now_et=datetime.now(_ET),
                    now=time.time(),
                    mcfg=mcfg,
                    sleep_clock=sleep_clock,
                )
            except Exception:
                # a scheduling fault must never take the daemons' supervisor down
                log.exception("Mastermind scheduler tick failed")

        if ccfg is not None:
            try:
                community_proc, community_start, community_last = _community_tick(
                    community_proc,
                    community_start,
                    community_last,
                    now_et=datetime.now(_ET),
                    now=time.time(),
                    ccfg=ccfg,
                )
            except Exception:
                log.exception("Community scan scheduler tick failed")


if __name__ == "__main__":
    main()
