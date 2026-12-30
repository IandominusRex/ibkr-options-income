"""Out-of-process health watchdog — alerts when the trading stack stops doing its job.

Runs as a one-shot every ``watchdog.interval_seconds`` under launchd/cron (``python -m
scripts.watchdog``), **never** inside the processes it watches: the 2026-09-15..22 outage
went unnoticed because the only alerting lived in the process that had stopped. It opens no
IBKR connection (no clientId), reads heartbeats/completion markers from ``system_settings``
and ``iv_history``, and sends plain-text Telegram messages through the raw Bot API so a
MarkdownV2 escaping bug can never silence it (see ``src/notify/formatters.py``'s escaping —
this module deliberately does not use it).

Read-only with respect to trading state; it writes only ``data/watchdog_state.json`` (the
alert state machine below) — no order, no config, no system_settings row.

Limitation: this can only notice the *stack* being unhealthy, not the Mac itself being off
or asleep — a powered-off machine runs no cron/launchd job at all, so no alert fires. Set
``watchdog.deadman_url`` to an external dead-man-switch service (e.g. healthchecks.io) to
close that gap: this module pings it on every run where every check passes, so *that*
service is what notices the pings stopping.
"""

from __future__ import annotations

import json
import logging
import socket
import subprocess
import traceback
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple
from zoneinfo import ZoneInfo

import httpx

from src.common.market_hours import is_new_entry_window, is_rth, is_trading_day, today_et
from src.common.value_commands import VALUE_DRAIN_HEARTBEAT_KEY
from src.ops.host_power import on_battery
from src.storage.iv_history import latest_obs_dates
from src.storage.system_settings import (
    EOD_COMPLETED_KEY,
    MONITOR_HEARTBEAT_KEY,
    SCAN_COMPLETED_KEY,
    get_halt_reason,
    get_halt_source,
    get_setting,
    is_halted,
)

if TYPE_CHECKING:
    from src.common.config import WatchdogCfg

log = logging.getLogger(__name__)

STATE_PATH = Path(__file__).resolve().parents[2] / "data" / "watchdog_state.json"

_ET = ZoneInfo("America/New_York")
_MARKET_OPEN_HOUR, _MARKET_OPEN_MINUTE = 9, 30

# Mirrors COMMAND_DRAIN_HEARTBEAT_KEY in src/notify/command_drain.py — duplicated as a
# literal (the same precedent as src/api/routers/system.py's own ``_DRAIN_HEARTBEAT_KEY``)
# so the watchdog never imports src.notify, which pulls in python-telegram-bot and the whole
# approval-service dependency chain for no reason.
_COMMAND_DRAIN_HEARTBEAT_KEY = "command_drain_heartbeat"


class Check(NamedTuple):
    name: str
    ok: bool
    detail: str


def _age_minutes(iso: str | None, now: datetime) -> float | None:
    if not iso:
        return None
    ts = datetime.fromisoformat(iso)
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return (now - ts).total_seconds() / 60


def heartbeat_check(name: str, iso: str | None, now: datetime, *, max_age_min: int) -> Check:
    """Generic staleness check for any ISO-8601 heartbeat/completion marker."""
    age = _age_minutes(iso, now)
    if age is None:
        return Check(name, False, f"{name}: no heartbeat recorded")
    if age > max_age_min:
        return Check(name, False, f"{name}: last heartbeat {age:.0f} min ago (limit {max_age_min})")
    return Check(name, True, "")


def news_check(now: datetime, *, max_age_min: int) -> Check:
    """The news service writes a heartbeat into data/news.db after every loop iteration.

    Reads through the news store's read-only engine (``mode=ro``) — never the news process's
    read-write one — and a missing file is a failed check, not an exception.
    """
    from src.news.store.queries import state_values
    from src.news.store.readonly import read_only_session

    with read_only_session() as s:
        if s is None:
            return Check("news", False, "news: data/news.db missing — news service never ran")
        try:
            hb = state_values(s, "heartbeat").get("heartbeat")
        except Exception as exc:  # noqa: BLE001 — no schema yet, or locked: alert, never raise
            return Check(
                "news",
                False,
                f"news: cannot read heartbeat from data/news.db ({type(exc).__name__})",
            )
    return heartbeat_check("news", hb, now, max_age_min=max_age_min)


def econ_actuals_check(now: datetime, *, overdue_hours: int, lookback_days: int) -> Check:
    """Fails when a High-impact release that prints a number is *overdue_hours* past its time with
    no actual and the actuals source has not answered with data for as long. From 2026-11-10 the
    calendar refused the news service for three weeks and nothing said so. While the source
    answers, a single unmatched release is the news service's own warning. Reads data/news.db
    through the news store's read-only engine and shared queries; a missing file is the ``news``
    check's failure, not this one's.
    """
    from src.news.store.queries import econ_events_between, state_values
    from src.news.store.readonly import read_only_session

    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    with read_only_session() as s:
        if s is None:
            return Check("econ_actuals", True, "")
        try:
            events = econ_events_between(
                s, now - timedelta(days=lookback_days), now - timedelta(hours=overdue_hours)
            )
            answered = state_values(s, "source_ok:econ_actuals").get("source_ok:econ_actuals")
        except Exception as exc:  # noqa: BLE001 — no schema yet, or locked: alert, never raise
            return Check(
                "econ_actuals",
                False,
                f"econ_actuals: cannot read data/news.db ({type(exc).__name__})",
            )
    overdue = [e for e in events if e.impact == "High" and e.actual is None and e.expects_actual]
    age = _age_minutes(answered, now)
    if not overdue or (age is not None and age <= overdue_hours * 60):
        return Check("econ_actuals", True, "")
    at = overdue[0].scheduled_at.astimezone(_ET)
    last = "never" if age is None else f"{_words(timedelta(minutes=age))} ago"
    return Check(
        "econ_actuals",
        False,
        f"econ_actuals: {len(overdue)} High-impact release(s) over {overdue_hours}h old with no "
        f"actual (oldest: {overdue[0].title}, {at:%b %d %H:%M} ET), and the actuals source last "
        f"answered {last} - check ./ibkr logs news and python -m scripts.news_probe",
    )


def value_expected() -> bool:
    """Whether the value service is expected to run: the operator's private ``config/value.yaml``
    exists (a fork without the value book is never alerted). ``IBKR_CONFIG_USE_EXAMPLES=1`` (the
    test suite) forces the shipped examples, so no private file is in play."""
    import os

    from src.common.config import CONFIG_DIR, USE_EXAMPLES_ENV

    return os.environ.get(USE_EXAMPLES_ENV) != "1" and (CONFIG_DIR / "value.yaml").exists()


def _words(delta: timedelta) -> str:
    hours = int(delta.total_seconds() // 3600)
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h" if days else f"{hours}h"


def value_check(now: datetime, *, grace_hours: int, expected: bool) -> Check | None:
    """The value service's nightly run (Part 6, ruling 15). None when it is not expected to run.

    A night must have finished after the newest trading session's close (16:00 ET) that is at
    least *grace_hours* old: the night for session S runs the next morning, so with the default
    26 hours the check allows for that run and a retry. Reads value.db through
    ``src.common.value_view`` (``mode=ro``); a missing database is "never ran", not an exception.
    """
    if not expected:
        return None
    from src.common import value_view
    from src.common.market_hours import is_trading_day

    now_utc = (now if now.tzinfo else now.replace(tzinfo=UTC)).astimezone(UTC)
    if not value_view.db_exists():
        return Check("value", False, "value: data/value.db missing - the value service never ran")
    close = None
    day = now_utc.astimezone(_ET).date()
    for _ in range(14):
        if is_trading_day(day):
            at = datetime(day.year, day.month, day.day, 16, 0, tzinfo=_ET)
            if at + timedelta(hours=grace_hours) <= now_utc:
                close = at
                break
        day -= timedelta(days=1)
    last = value_view.last_nightly_run()
    if last is None:
        return Check(
            "value",
            False,
            "value: data/value.db has no finished nightly run - the value service has not "
            "completed a night",
        )
    finished = last.replace(tzinfo=UTC)
    if close is not None and finished < close:
        return Check(
            "value",
            False,
            f"value: the last nightly run finished {_words(now_utc - finished)} ago, before the "
            f"{close.date()} session's close + {grace_hours}h - the value service has missed a night",
        )
    return Check("value", True, "")


def halt_check(*, halted: bool, source: str, reason: str, in_rth: bool) -> Check:
    """Fails during RTH while the kill switch is held by anything but the operator.

    ``scan_loop`` is quiet while halted because a ``/halt`` is a deliberate pause; a circuit
    breaker trip is not, and on 2026-10-12 one stopped every new-entry scan for a session
    after a single alert. An operator halt stays quiet; a breaker halt, or one persisted
    before the source was recorded, re-alerts every ``realert_minutes`` until ``/resume``."""
    if not halted or not in_rth or source == "operator":
        return Check("halt", True, "")
    who = "the circuit breaker" if source == "breaker" else f"an unknown source ({source or '—'})"
    return Check(
        "halt",
        False,
        f"halt: execution halted by {who} — {reason or 'no reason recorded'}. New-entry scans "
        "are paused; send /resume to re-enable.",
    )


def scan_loop_check(
    iso: str | None,
    now: datetime,
    *,
    in_rth: bool,
    minutes_since_open: float,
    max_age_min: int,
    grace_min: int,
    halted: bool = False,
    past_entry_cutoff: bool = False,
) -> Check:
    """Fails only during RTH, and only once *grace_min* minutes past the open have elapsed —
    the intraday loop needs its first cycle to complete before ``intraday_scan_completed``
    exists at all, so checking immediately at the open would false-positive every morning.

    Also quiet during the loop's two *intentional* pauses (final review M1): while execution is
    *halted* (``/halt`` — the loop skips its new-entry scan) and once *past_entry_cutoff*
    (``scheduler.entry_cutoff`` — no new-entry scan after it). In both the completion marker
    goes stale by design, so alerting on it would only train the operator to ignore alerts."""
    if not in_rth or minutes_since_open < grace_min or halted or past_entry_cutoff:
        return Check("scan_loop", True, "")
    age = _age_minutes(iso, now)
    if age is None or age > max_age_min:
        shown = "never" if age is None else f"{age:.0f} min ago"
        return Check(
            "scan_loop",
            False,
            f"scan_loop: last completed intraday scan {shown} (limit {max_age_min} min during RTH)",
        )
    return Check("scan_loop", True, "")


def eod_check(iso: str | None, now_et: datetime, due_hhmm: str, grace_min: int) -> Check:
    """Fails when the newest trading session whose report is already due has no completed EOD.

    A session's report is due ``scheduler.eod_report`` (*due_hhmm*, ET) plus *grace_min* minutes
    after its day starts. ``eod_completed`` must be dated (ET) on or after the newest such
    session. The check used to compare it with *today's* date only, so a session whose run was
    killed turned "ok" at midnight ET (or on a weekend) and the operator got "recovered: eod"
    for a report that never ran (audit A13-F03, 2026-12-11 and -12). With nothing ever recorded
    it keeps the old rule: only a trading day past its due time fails.

    ``eod_completed`` means the EOD run *reached its end* — it says nothing about whether
    every step inside it (the IV backfill, the Telegram send) actually succeeded. IV
    staleness specifically is covered separately by ``iv_history_check``; this check only
    catches the run not finishing (or not starting) at all.

    Mirrors ``scan_loop_check``'s shape: a pure function over an ISO timestamp, a fixed
    ``now`` (already ET here, since the due time is an ET wall-clock time), and thresholds.
    """
    today = now_et.date()
    hh, mm = (int(p) for p in due_hhmm.split(":"))

    def due_at(day: date) -> datetime:
        return datetime(day.year, day.month, day.day, hh, mm, tzinfo=now_et.tzinfo) + timedelta(
            minutes=grace_min
        )

    if not iso:
        if is_trading_day(today) and now_et >= due_at(today):
            return Check(
                "eod",
                False,
                f"eod: no eod_completed recorded (due {due_hhmm} +{grace_min}m ET)",
            )
        return Check("eod", True, "")

    session: date | None = None
    day = today
    for _ in range(14):  # the newest trading session whose report is already due
        if is_trading_day(day) and now_et >= due_at(day):
            session = day
            break
        day -= timedelta(days=1)
    if session is None:
        return Check("eod", True, "")

    ts = datetime.fromisoformat(iso)
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    ts_et_date = ts.astimezone(_ET).date()
    if ts_et_date < session:
        return Check(
            "eod",
            False,
            f"eod: last eod_completed {ts_et_date.isoformat()} ET, so the {session.isoformat()} "
            f"session's report never completed (today is {today.isoformat()})",
        )
    return Check("eod", True, "")


def _trading_days_between(start: date, end: date) -> int:
    """Count of trading sessions strictly after *start* through *end* (inclusive of *end*)."""
    if end <= start:
        return 0
    n = 0
    d = start
    while d < end:
        d += timedelta(days=1)
        if is_trading_day(d):
            n += 1
    return n


def _universe_symbols() -> set[str]:
    """Indexes ∪ watchlist ∪ would_own.

    Mirrors ``src.orchestrator.eod_report._universe_symbols`` exactly, kept as a local copy
    rather than imported — that module pulls in ``telegram`` and ``ib_async`` at import time,
    which this dependency-thin, no-clientId process has no reason to carry.
    """
    from src.common.universe import effective_universe

    u = effective_universe()
    return set(u.get("indexes", [])) | set(u.get("watchlist", [])) | set(u.get("would_own", []))


def _held_symbols() -> set[str]:
    """Currently-held stock symbols (STK only — options aren't IV-history subjects)."""
    from src.storage.positions import load_latest_position_snapshot

    try:
        return {p.symbol.upper() for p in load_latest_position_snapshot() if p.sec_type == "STK"}
    except Exception:
        log.debug("watchdog: load_latest_position_snapshot failed", exc_info=True)
        return set()


def iv_history_check(now: datetime, max_stale_trading_days: int) -> Check:
    """Universe ∪ held symbols whose latest ``iv_history`` observation is more than
    *max_stale_trading_days* trading sessions old (or missing entirely).

    ``iv_history`` only gets a new row once a day (the EOD IV append), so this check's
    *result* barely changes between watchdog cycles even though the query itself (cheap —
    one grouped `SELECT`) re-runs every cycle. Reported as a single message listing every
    offending symbol, rather than one alert per symbol. The *alert* cadence — at most once
    per ET calendar day while this keeps failing, rather than every ``realert_minutes`` like
    every other check — is enforced by :func:`_alert_due`/:func:`decide_alerts`, not here.
    """
    symbols = sorted(_universe_symbols() | _held_symbols())
    if not symbols:
        return Check("iv_history", True, "")

    today = now.astimezone(_ET).date() if now.tzinfo else today_et()
    latest = latest_obs_dates(symbols)
    stale: list[str] = []
    for sym in symbols:
        d = latest.get(sym)
        if d is None:
            stale.append(f"{sym}(missing)")
            continue
        age = _trading_days_between(d, today)
        if age > max_stale_trading_days:
            stale.append(f"{sym}({age}d)")

    if stale:
        return Check("iv_history", False, f"iv_history: stale/missing IV — {', '.join(stale)}")
    return Check("iv_history", True, "")


def port_check(port: int) -> Check:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return Check("gateway_port", True, "")
    except OSError as exc:
        return Check("gateway_port", False, f"gateway_port: 127.0.0.1:{port} unreachable ({exc})")


def supervisor_check() -> Check:
    r = subprocess.run(["pgrep", "-f", "scripts.start"], capture_output=True, text=True)
    ok = r.returncode == 0 and bool(r.stdout.strip())
    return Check("supervisor", ok, "" if ok else "supervisor: scripts.start is not running")


def api_port_check(port: int, host: str = "127.0.0.1") -> Check:
    """The web API (``scripts/run_api``, supervised by the launcher) accepts connections. The
    launcher only logs a crash loop, and nothing else noticed the console being down (audit
    A13-F04). A refused connect is the whole signal; no request is made."""
    try:
        with socket.create_connection((host, port), timeout=2):
            return Check("api_port", True, "")
    except OSError as exc:
        return Check("api_port", False, f"api_port: {host}:{port} unreachable ({exc})")


def spreads_heartbeat_check(
    beat: datetime | None, now: datetime, *, in_rth: bool, max_age_min: int
) -> Check:
    """The spreads service beats ``spread_flags[heartbeat]`` on every tick of a trading day
    (``src.spreads.service``); read through ``src.common.spreads_view`` (``mode=ro``). It trades
    and holds 0DTE positions, and a dead one showed only as an absent day card (audit A13-F04).
    Checked in RTH only, like the monitor: outside it the service has nothing to do."""
    if not in_rth:
        return Check("spreads", True, "")
    if beat is None:
        return Check("spreads", False, "spreads: no heartbeat recorded in data/spreads.db")
    beat = beat if beat.tzinfo else beat.replace(tzinfo=UTC)
    age = (now - beat).total_seconds() / 60
    if age > max_age_min:
        return Check(
            "spreads",
            False,
            f"spreads: last heartbeat {age:.0f} min ago (limit {max_age_min}) - check "
            "./ibkr logs spreads",
        )
    return Check("spreads", True, "")


def mastermind_brief_check(
    now_et: datetime,
    *,
    brief_time: str,
    run_timeout_minutes: int,
    status: Callable[[date], str | None],
) -> Check:
    """The newest brief that is due has an ``ok`` run for the plan day it serves.

    A brief is due ``mastermind.brief_time`` (ET) on a trading day; the process always exits 0,
    so a killed or failed brief showed only on the plan card and in ``mm_runs`` (audit A13-F04,
    A6-F03: no plan for 12-11 and 12-14). It is given two runs' timeouts (the brief and its one
    retry, R-12) before it counts as missing. *status* is ``brief_view.run_status(day, "brief")``
    and reads ``ok``, ``missing``, ``running`` or None (no run, or an unreadable store). Stays
    failing until a later brief succeeds; alerts once per ET day (``_alert_due``)."""
    from src.common.market_hours import next_session

    hh, mm = (int(p) for p in brief_time.split(":"))
    grace = timedelta(minutes=2 * run_timeout_minutes)
    day = now_et.date()
    for _ in range(14):
        due = datetime(day.year, day.month, day.day, hh, mm, tzinfo=now_et.tzinfo) + grace
        if is_trading_day(day) and now_et >= due:
            break
        day -= timedelta(days=1)
    else:
        return Check("mastermind_brief", True, "")
    plan_day = next_session(day)
    state = status(plan_day)
    if state == "ok":
        return Check("mastermind_brief", True, "")
    shown = "no run recorded" if state is None else f"its run reads {state}"
    return Check(
        "mastermind_brief",
        False,
        f"mastermind_brief: no plan for {plan_day:%a %d %b} - the {day:%a %d %b} brief "
        f"({shown}); the check and the reviewer run without one. See ./ibkr logs mastermind",
    )


def mastermind_preopen_check(
    now_et: datetime,
    *,
    check_time: str,
    run_timeout_minutes: int,
    status: Callable[[date], str | None],
) -> Check:
    """The newest 08:45 pre-open check that is due has an ``ok`` run (2026-12-30). A check is due
    ``mastermind.check_time`` (ET) on a trading day, for that same day, and is given one run's
    timeout (it is not retried). A failed one showed only on the plan card, in the log and in
    ``mm_runs``. *status* is ``brief_view.run_status(day, "check")``; it runs, and ends ``ok``,
    on a day with no plan too. Amendments are not checked: most days have none, and one that
    fails is asked again by the next poll."""
    hh, mm = (int(p) for p in check_time.split(":"))
    grace = timedelta(minutes=run_timeout_minutes)
    day = now_et.date()
    for _ in range(14):
        due = datetime(day.year, day.month, day.day, hh, mm, tzinfo=now_et.tzinfo) + grace
        if is_trading_day(day) and now_et >= due:
            break
        day -= timedelta(days=1)
    else:
        return Check("mastermind_check", True, "")
    state = status(day)
    if state == "ok":
        return Check("mastermind_check", True, "")
    shown = "no run recorded" if state is None else f"its run reads {state}"
    return Check(
        "mastermind_check",
        False,
        f"mastermind_check: the {day:%a %d %b} pre-open check did not complete ({shown}). "
        "See ./ibkr logs mastermind",
    )


def value_drain_check(
    iso: str | None, now: datetime, *, max_age_min: int, expected: bool
) -> Check | None:
    """The value process still reads its command queue (2026-12-30): a hung one left a card's
    approval waiting with no alert until the nightly check failed a day later. The night holds the
    drain while it runs (111 minutes at most so far), so *max_age_min* is well above that."""
    if not expected:
        return None
    return heartbeat_check("value_drain", iso, now, max_age_min=max_age_min)


RESTART_WINDOW_MINUTES = 60


def restart_count_check(now: datetime, *, limit: int) -> Check:
    """One service restarted *limit* times or more in the last hour by the launcher: a crash
    loop, invisible when each life is long enough to refresh a heartbeat (2026-10-07: the monitor
    restarted 427 times). Reads ``data/launcher_restarts.json``; a missing or unreadable file is
    not an alert (audit A13-F04)."""
    from src.common import launcher_restarts

    looping = {
        name: n
        for name, n in launcher_restarts.restarts_within(RESTART_WINDOW_MINUTES, now).items()
        if n >= limit
    }
    if not looping:
        return Check("restarts", True, "")
    said = ", ".join(f"{name} {n}x" for name, n in sorted(looping.items()))
    return Check(
        "restarts",
        False,
        f"restarts: the launcher restarted {said} in the last hour (limit {limit}) - a crash "
        "loop; see ./ibkr logs <service>",
    )


_GAP_KEY = "_watchdog"  # the watchdog's own entry in its state file, beside the per-check ones


def gap_notice(state: dict, now: datetime, *, gap_minutes: int) -> str | None:
    """The notice to post when this run starts more than *gap_minutes* after the previous one
    ("watchdog was not running from X to Y": the host slept or the job stopped), else None.
    The previous run's time is ``state["_watchdog"]["last_run"]``; a first run or a damaged
    record gives no notice. ``deadman_url`` remains the cover for the machine being off."""
    try:
        last = datetime.fromisoformat(str(state[_GAP_KEY]["last_run"]))
    except (KeyError, TypeError, ValueError):
        return None
    last = last if last.tzinfo else last.replace(tzinfo=UTC)
    if now - last <= timedelta(minutes=gap_minutes):
        return None
    return (
        f"watchdog was not running from {last.astimezone(_ET):%a %d %b %H:%M} ET to "
        f"{now.astimezone(_ET):%a %d %b %H:%M} ET ({_words(now - last)}): nothing was checked "
        "in between"
    )


def _et_date(dt: datetime) -> date:
    dt = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return dt.astimezone(_ET).date()


# Warnings of a risk rather than of a failure: they alert, and leave the dead man's ping alone.
_ONCE_A_DAY = frozenset(
    {"iv_history", "econ_actuals", "mastermind_brief", "mastermind_check", "power"}
)
_WARNING_ONLY = frozenset({"power"})


def power_check(*, on_battery: bool) -> Check:
    """A Mac on battery sleeps, lid closed or idle, and a sleeping Mac runs nothing: on
    2026-12-23 that cost the end-of-day report and the brief. Alerts once per ET day."""
    if not on_battery:
        return Check("power", True, "")
    return Check(
        "power",
        False,
        "power: the Mac is on battery. If it sleeps, the end-of-day report and the brief are "
        "missed or run late. Plug it in and keep the lid open.",
    )


def _alert_due(name: str, prev: dict, now: datetime, *, realert_minutes: int) -> bool:
    """Whether a still-failing check is due to alert again this cycle.

    Every check re-sends on a fixed ``realert_minutes`` cadence, *except* the data checks,
    ``iv_history``, ``econ_actuals``, ``mastermind_brief`` and ``mastermind_check`` (a missed run
    stays missed over a weekend) and ``power``: the brief's checks table says iv_history is "evaluated
    once per day and reported in one message" — the shared ``realert_minutes`` (default 60) would
    otherwise re-fire them roughly hourly all day (and all weekend), which is not "once per day".
    Those instead re-alert only once the ET calendar date has advanced past the last alert's
    date.
    """
    if not prev.get("failing"):
        return True  # fresh ok→fail transition always alerts
    last_alert = prev.get("last_alert")
    if last_alert is None:
        return True
    last_alert_dt = datetime.fromisoformat(last_alert)
    if name in _ONCE_A_DAY:
        return _et_date(now) != _et_date(last_alert_dt)
    return now - last_alert_dt >= timedelta(minutes=realert_minutes)


def decide_alerts(
    checks: list[Check], state: dict, now: datetime, *, realert_minutes: int
) -> tuple[list[tuple[str, str]], dict]:
    """Decide which checks are due to alert this cycle, and what each check's state *would*
    become if every alert below is actually delivered.

    Pure — makes no Telegram call. Returns ``(alerts, candidate_state)``: ``alerts`` is a list
    of ``(check_name, message)`` pairs due to send this cycle (an ok→fail transition always
    alerts; a still-failing check re-alerts per :func:`_alert_due`; a fail→ok transition sends
    a "recovered" notice). ``candidate_state`` is the full next-state dict *as if* every one of
    those alerts sends successfully.

    Only entries in ``candidate_state`` for names that do **not** appear in ``alerts`` are safe
    to commit unconditionally — those are pure bookkeeping (an already-ok check staying ok, or
    a still-failing check that simply isn't due yet). For a name that *is* in ``alerts``, the
    caller (``main``) must actually attempt the send and only commit that name's
    ``candidate_state`` entry when ``send_telegram`` returns ``True``; on a failed send the
    caller must leave that check's entry exactly as it was before this cycle (i.e. as it was in
    ``state``), so the next cycle sees the alert as still not delivered and retries immediately
    rather than waiting out ``realert_minutes`` (or the once-a-day window) for something that
    was never actually sent. ``state``/``candidate_state`` are the JSON-serialisable
    ``data/watchdog_state.json`` payload — round-trip through ``json.dumps``/``json.loads``
    unchanged (plain str/bool values only).
    """
    alerts: list[tuple[str, str]] = []
    candidate_state = dict(state)
    for c in checks:
        prev = state.get(c.name, {})
        if not c.ok:
            if _alert_due(c.name, prev, now, realert_minutes=realert_minutes):
                detail = c.detail if c.detail.startswith(c.name) else f"{c.name}: {c.detail}"
                alerts.append((c.name, f"⚠️ {detail}"))
                candidate_state[c.name] = {"failing": True, "last_alert": now.isoformat()}
            else:
                candidate_state[c.name] = {**prev, "failing": True}
        else:
            if prev.get("failing"):
                alerts.append((c.name, f"✅ recovered: {c.name}"))
            candidate_state[c.name] = {"failing": False}
    return alerts, candidate_state


def _telegram_target() -> tuple[str, str, str]:
    from src.common.config import get_config

    s = get_config().secrets
    return s.telegram_bot_token, s.telegram_chat_id, s.telegram_thread_scan


def send_telegram(text: str) -> bool:
    """Plain text, no ``parse_mode`` — a MarkdownV2 escaping bug elsewhere must never be able
    to silence the one channel that reports the stack is down."""
    token, chat, thread = _telegram_target()
    if not token or not chat:
        log.error("watchdog: Telegram not configured")
        return False
    body: dict = {"chat_id": chat, "text": f"🐕 Watchdog\n{text}"}
    if thread:
        body["message_thread_id"] = int(thread)
    try:
        r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json=body, timeout=10)
        return r.status_code == 200
    except httpx.HTTPError:
        log.exception("watchdog: Telegram send failed")
        return False


def run_checks(now: datetime, cfg: WatchdogCfg) -> list[Check]:
    """Compose every check. Reads current heartbeat/completion values with ``get_setting``
    and the full :class:`~src.common.config.Config` (for the gateway port and
    ``scheduler.eod_report``) — *cfg* itself is only the watchdog-specific thresholds."""
    from src.common.config import get_config

    full_cfg = get_config()
    now_et = now.astimezone(_ET) if now.tzinfo else now.replace(tzinfo=UTC).astimezone(_ET)
    in_rth = is_rth(now_et)
    market_open = now_et.replace(
        hour=_MARKET_OPEN_HOUR, minute=_MARKET_OPEN_MINUTE, second=0, microsecond=0
    )
    minutes_since_open = max(0.0, (now_et - market_open).total_seconds() / 60)

    checks = [
        supervisor_check(),
        port_check(full_cfg.ibkr_port),
        heartbeat_check(
            "command_drain",
            get_setting(_COMMAND_DRAIN_HEARTBEAT_KEY) or None,
            now,
            max_age_min=cfg.heartbeat_max_age_minutes,
        ),
    ]

    if full_cfg.news.enabled:
        checks.append(news_check(now, max_age_min=cfg.news_max_age_minutes))

    value = value_check(now, grace_hours=cfg.value_grace_hours, expected=value_expected())
    if value is not None:
        checks.append(value)
    drain = value_drain_check(
        get_setting(VALUE_DRAIN_HEARTBEAT_KEY) or None,
        now,
        max_age_min=cfg.value_drain_max_age_minutes,
        expected=value_expected(),
    )
    if drain is not None:
        checks.append(drain)

    if full_cfg.news.enabled:
        checks.append(
            econ_actuals_check(
                now,
                overdue_hours=cfg.econ_actuals_overdue_hours,
                lookback_days=full_cfg.news.actuals_lookback_days,
            )
        )

    if in_rth:
        checks.append(
            heartbeat_check(
                "monitor",
                get_setting(MONITOR_HEARTBEAT_KEY) or None,
                now,
                max_age_min=cfg.heartbeat_max_age_minutes,
            )
        )
    else:
        checks.append(Check("monitor", True, ""))

    # Intentional pauses (final review M1) — a DB flag and a config value, no IBKR. A DB error
    # reading the halt flag counts as "not halted": better a spurious alert than silence.
    try:
        halted = is_halted()
        halt_source, halt_reason = get_halt_source(), get_halt_reason()
    except Exception:
        halted, halt_source, halt_reason = False, "", ""
    checks.append(halt_check(halted=halted, source=halt_source, reason=halt_reason, in_rth=in_rth))
    past_entry_cutoff = in_rth and not is_new_entry_window(
        now_et, entry_cutoff=full_cfg.scheduler.entry_cutoff
    )
    checks.append(
        scan_loop_check(
            get_setting(SCAN_COMPLETED_KEY) or None,
            now,
            in_rth=in_rth,
            minutes_since_open=minutes_since_open,
            max_age_min=cfg.scan_max_age_minutes,
            grace_min=cfg.scan_grace_minutes,
            halted=halted,
            past_entry_cutoff=past_entry_cutoff,
        )
    )

    checks.append(
        eod_check(
            get_setting(EOD_COMPLETED_KEY) or None,
            now_et,
            full_cfg.scheduler.eod_report,
            cfg.eod_grace_minutes,
        )
    )

    checks.append(iv_history_check(now, cfg.iv_max_stale_trading_days))

    # The services and failure modes the checks above cannot see (audit A13-F04, R-16).
    checks.append(api_port_check(full_cfg.research.api.port))
    if full_cfg.spreads.enabled and not full_cfg.is_live:  # the service idles in live
        from src.common import spreads_view

        checks.append(
            spreads_heartbeat_check(
                spreads_view.heartbeat_at(),
                now,
                in_rth=in_rth,
                max_age_min=cfg.heartbeat_max_age_minutes,
            )
        )
    if full_cfg.mastermind.enabled:
        from src.common import brief_view

        checks.append(
            mastermind_brief_check(
                now_et,
                brief_time=full_cfg.mastermind.brief_time,
                run_timeout_minutes=full_cfg.mastermind.run_timeout_minutes,
                status=lambda plan_day: brief_view.run_status(plan_day, "brief"),
            )
        )
        checks.append(
            mastermind_preopen_check(
                now_et,
                check_time=full_cfg.mastermind.check_time,
                run_timeout_minutes=full_cfg.mastermind.run_timeout_minutes,
                status=lambda day: brief_view.run_status(day, "check"),
            )
        )
    checks.append(restart_count_check(now, limit=cfg.restart_alert_count))
    checks.append(power_check(on_battery=on_battery()))

    return checks


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        return {}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> int:
    try:
        from src.common.config import get_config

        cfg = get_config().watchdog
        now = datetime.now(UTC)
        state = _load_state()
        gap = gap_notice(state, now, gap_minutes=cfg.gap_alert_minutes)
        checks = run_checks(now, cfg)
        alerts, candidate_state = decide_alerts(
            checks, state, now, realert_minutes=cfg.realert_minutes
        )

        # Start from the prior state, not the candidate: an alert only gets its candidate
        # entry promoted once `send_telegram` actually confirms delivery below. A check that
        # isn't alerting this cycle (nothing in `alerts` names it) is pure bookkeeping and
        # always safe to commit — it never depended on a Telegram call succeeding.
        new_state = dict(state)
        alerting_names = {name for name, _ in alerts}
        for c in checks:
            if c.name not in alerting_names:
                new_state[c.name] = candidate_state[c.name]

        for name, msg in alerts:
            if send_telegram(msg):
                new_state[name] = candidate_state[name]
            else:
                log.warning(
                    "watchdog: Telegram send failed for %s — leaving state unchanged so "
                    "the next cycle retries immediately",
                    name,
                )

        # The watchdog's own last run: moved forward unless a gap notice could not be delivered,
        # so the next run still sees the gap and tries again (a notice is delivered or it did
        # not happen, like every alert above).
        last_run = state.get(_GAP_KEY, {}).get("last_run")
        if gap is None or send_telegram(gap):
            last_run = now.isoformat()
        elif gap is not None:
            log.warning("watchdog: Telegram send failed for the gap notice - retrying next run")
        if last_run is not None:
            new_state[_GAP_KEY] = {"last_run": last_run}

        _save_state(new_state)

        if cfg.deadman_url and all(c.ok for c in checks if c.name not in _WARNING_ONLY):
            try:
                httpx.get(cfg.deadman_url, timeout=5)
            except httpx.HTTPError:
                log.warning("watchdog: deadman ping failed", exc_info=True)

        for c in checks:
            (log.info if c.ok else log.warning)(
                "watchdog check %-12s ok=%s %s", c.name, c.ok, c.detail
            )
        return 0
    except Exception:
        log.exception("watchdog: crashed")
        try:
            send_telegram(f"watchdog crashed: {traceback.format_exc()[-500:]}")
        except Exception:
            log.exception("watchdog: failed to send the crash alert too")
        return 1
