"""Tests for the out-of-process watchdog (src/ops/watchdog.py).

Every check is a pure function over its inputs (heartbeat ISO strings, RTH/trading-day
booleans, a fixed ``now``) so it is testable without a DB or IBKR connection — the whole
point of this module is that it must keep working when everything else in the stack is
already broken.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.ops.watchdog import (
    Check,
    decide_alerts,
    eod_check,
    halt_check,
    heartbeat_check,
    iv_history_check,
    scan_loop_check,
)

_ET = ZoneInfo("America/New_York")

NOW = datetime(2026, 9, 29, 15, 0, tzinfo=UTC)  # 11:00 ET, a Tuesday


def test_heartbeat_check_fails_when_stale():
    c = heartbeat_check("monitor", (NOW - timedelta(minutes=30)).isoformat(), NOW, max_age_min=10)
    assert c.ok is False and "30 min" in c.detail


def test_heartbeat_check_fails_when_missing():
    assert heartbeat_check("monitor", None, NOW, max_age_min=10).ok is False


def test_heartbeat_check_ok_when_fresh():
    c = heartbeat_check("monitor", (NOW - timedelta(minutes=2)).isoformat(), NOW, max_age_min=10)
    assert c.ok is True


def test_scan_loop_check_only_applies_in_rth():
    stale = (NOW - timedelta(hours=3)).isoformat()
    assert (
        scan_loop_check(
            stale, NOW, in_rth=True, minutes_since_open=90, max_age_min=35, grace_min=20
        ).ok
        is False
    )
    assert (
        scan_loop_check(
            stale, NOW, in_rth=False, minutes_since_open=0, max_age_min=35, grace_min=20
        ).ok
        is True
    )
    assert (
        scan_loop_check(
            stale, NOW, in_rth=True, minutes_since_open=10, max_age_min=35, grace_min=20
        ).ok
        is True
    )  # inside the post-open grace window


def test_scan_loop_check_ok_when_fresh_in_rth():
    fresh = (NOW - timedelta(minutes=5)).isoformat()
    c = scan_loop_check(
        fresh, NOW, in_rth=True, minutes_since_open=90, max_age_min=35, grace_min=20
    )
    assert c.ok is True


def test_decide_alerts_transition_realert_and_recovery():
    # decide_alerts is pure: it returns (alerts, candidate_state) where candidate_state is what
    # each check's state *would* become if every alert this cycle is actually delivered. These
    # tests simulate every send succeeding (main()'s job to only commit on real success is
    # covered separately below), so chaining `state = candidate_state` between cycles here
    # mirrors what main() would persist after a successful send.
    fail = [Check("scan_loop", False, "no completed scan for 40 min")]
    alerts, state = decide_alerts(fail, {}, NOW, realert_minutes=60)
    assert len(alerts) == 1
    name, msg = alerts[0]
    assert name == "scan_loop" and "scan_loop" in msg
    alerts, state = decide_alerts(fail, state, NOW + timedelta(minutes=10), realert_minutes=60)
    assert alerts == []  # still failing, inside the re-alert window
    alerts, state = decide_alerts(fail, state, NOW + timedelta(minutes=61), realert_minutes=60)
    assert len(alerts) == 1
    ok = [Check("scan_loop", True, "")]
    alerts, state = decide_alerts(ok, state, NOW + timedelta(minutes=70), realert_minutes=60)
    assert len(alerts) == 1 and "recovered" in alerts[0][1]


def test_decide_alerts_no_message_while_check_stays_ok():
    ok = [Check("scan_loop", True, "")]
    alerts, state = decide_alerts(ok, {}, NOW, realert_minutes=60)
    assert alerts == []
    alerts, state = decide_alerts(ok, state, NOW + timedelta(minutes=5), realert_minutes=60)
    assert alerts == []


def test_decide_alerts_state_round_trips_through_json():
    fail = [Check("gateway_port", False, "gateway_port: unreachable")]
    _, state = decide_alerts(fail, {}, NOW, realert_minutes=60)
    reloaded = json.loads(json.dumps(state))
    alerts, _ = decide_alerts(fail, reloaded, NOW + timedelta(minutes=5), realert_minutes=60)
    assert alerts == []  # still inside the re-alert window after a JSON round trip


def test_decide_alerts_iv_history_realerts_once_per_et_day_not_hourly():
    """Controller ruling, review round 1, finding 2: iv_history's brief entry says "evaluated
    once per day" — the shared realert_minutes (default 60) would otherwise re-fire it roughly
    hourly. Two failing cycles an hour+ apart on the same ET day must produce only the first
    alert; the next ET day must produce a new one. Every other check keeps the realert_minutes
    cadence (covered by test_decide_alerts_transition_realert_and_recovery above)."""
    fail = [Check("iv_history", False, "iv_history: stale/missing IV — AAPL(missing)")]
    alerts, state = decide_alerts(fail, {}, NOW, realert_minutes=60)
    assert len(alerts) == 1  # ok -> fail always alerts

    # More than realert_minutes later (2h), but the same ET calendar day: no second alert.
    alerts, state = decide_alerts(fail, state, NOW + timedelta(hours=2), realert_minutes=60)
    assert alerts == []
    # Still later, still the same ET day: still nothing.
    alerts, state = decide_alerts(fail, state, NOW + timedelta(hours=8), realert_minutes=60)
    assert alerts == []

    # The next ET calendar day: alerts again.
    alerts, state = decide_alerts(fail, state, NOW + timedelta(days=1), realert_minutes=60)
    assert len(alerts) == 1
    assert alerts[0][0] == "iv_history"


def test_send_telegram_uses_plain_text(monkeypatch):
    from src.ops import watchdog

    sent = {}

    class _Resp:
        status_code = 200

    def fake_post(url, json, timeout):
        sent.update(json)
        return _Resp()

    monkeypatch.setattr(watchdog.httpx, "post", fake_post)
    monkeypatch.setattr(watchdog, "_telegram_target", lambda: ("TOKEN", "CHAT", "2"))
    assert watchdog.send_telegram("hello (world).") is True
    assert "parse_mode" not in sent and sent["text"].startswith("🐕")


# ---------------------------------------------------------------------------
# eod_check — Task 5 addition (moved from Task 4b's controller ruling).
#
# 2026-09-29 is a Tuesday (a regular trading day); due = 16:15 ET + 90 min grace = 17:45 ET.
# ---------------------------------------------------------------------------

_TRADING_DAY = datetime(2026, 9, 29, 17, 0, tzinfo=_ET)  # before the 17:45 due time
_AFTER_DUE = datetime(2026, 9, 29, 18, 0, tzinfo=_ET)  # after the 17:45 due time
_WEEKEND = datetime(2026, 9, 26, 20, 0, tzinfo=_ET)  # Saturday, long after any due time


def test_eod_check_ok_before_due_time():
    c = eod_check(None, _TRADING_DAY, "16:15", 90)
    assert c.ok is True


def test_eod_check_fails_after_due_when_missing():
    c = eod_check(None, _AFTER_DUE, "16:15", 90)
    assert c.ok is False


def test_eod_check_fails_after_due_when_stale():
    yesterday_iso = datetime(2026, 9, 28, 20, 20, tzinfo=UTC).isoformat()
    c = eod_check(yesterday_iso, _AFTER_DUE, "16:15", 90)
    assert c.ok is False


def test_eod_check_ok_after_due_with_todays_key():
    today_iso = datetime(2026, 9, 29, 16, 20, tzinfo=UTC).isoformat()  # 12:20 ET, same ET date
    c = eod_check(today_iso, _AFTER_DUE, "16:15", 90)
    assert c.ok is True


def test_eod_check_ok_on_non_trading_day_regardless_of_time():
    c = eod_check(None, _WEEKEND, "16:15", 90)
    assert c.ok is True


# ---------------------------------------------------------------------------
# iv_history_check
# ---------------------------------------------------------------------------


def test_iv_history_check_ok_when_no_symbols(monkeypatch):
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "_universe_symbols", lambda: set())
    monkeypatch.setattr(watchdog, "_held_symbols", lambda: set())
    c = iv_history_check(NOW, 3)
    assert c.ok is True


def test_iv_history_check_fails_and_lists_stale_symbols(monkeypatch):
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "_universe_symbols", lambda: {"AAPL", "MSFT"})
    monkeypatch.setattr(watchdog, "_held_symbols", lambda: set())
    monkeypatch.setattr(
        watchdog,
        "latest_obs_dates",
        lambda symbols: {"AAPL": (NOW - timedelta(days=10)).date()},  # MSFT missing entirely
    )
    c = iv_history_check(NOW, 3)
    assert c.ok is False
    assert "AAPL" in c.detail and "MSFT" in c.detail


def test_iv_history_check_ok_when_fresh(monkeypatch):
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "_universe_symbols", lambda: {"AAPL"})
    monkeypatch.setattr(watchdog, "_held_symbols", lambda: set())
    monkeypatch.setattr(watchdog, "latest_obs_dates", lambda symbols: {"AAPL": NOW.date()})
    c = iv_history_check(NOW, 3)
    assert c.ok is True


# ---------------------------------------------------------------------------
# run_checks / main — composition and the alert-write side effect. Everything that would
# hit a real process, socket, or DB is monkeypatched; the live smoke test covers the rest.
# ---------------------------------------------------------------------------


def test_run_checks_composes_every_check_and_gates_monitor_outside_rth(monkeypatch):
    from src.common.config import get_config
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "supervisor_check", lambda: Check("supervisor", True, ""))
    monkeypatch.setattr(watchdog, "port_check", lambda port: Check("gateway_port", True, ""))
    monkeypatch.setattr(watchdog, "api_port_check", lambda port: Check("api_port", True, ""))
    monkeypatch.setattr(watchdog, "get_setting", lambda key, default="": "")
    monkeypatch.setattr(watchdog, "is_rth", lambda now: False)
    monkeypatch.setattr(watchdog, "iv_history_check", lambda now, n: Check("iv_history", True, ""))
    monkeypatch.setattr(watchdog, "eod_check", lambda *a, **k: Check("eod", True, ""))
    monkeypatch.setattr(watchdog, "news_check", lambda now, max_age_min: Check("news", True, ""))
    asked: list[dict] = []
    monkeypatch.setattr(
        watchdog,
        "econ_actuals_check",
        lambda now, **kw: asked.append(kw) or Check("econ_actuals", True, ""),
    )

    cfg = get_config().watchdog
    checks = watchdog.run_checks(NOW, cfg)

    assert asked == [{"overdue_hours": 3, "lookback_days": 14}]
    names = [c.name for c in checks]
    assert names == [
        "supervisor",
        "gateway_port",
        "command_drain",
        "news",
        "econ_actuals",
        "monitor",
        "halt",
        "scan_loop",
        "eod",
        "iv_history",
        "api_port",
        "restarts",
        "power",
    ]
    monitor = next(c for c in checks if c.name == "monitor")
    assert monitor.ok is True  # outside RTH the monitor heartbeat is never checked
    scan_loop = next(c for c in checks if c.name == "scan_loop")
    assert scan_loop.ok is True  # scan_loop_check itself no-ops outside RTH


def test_main_writes_state_and_sends_telegram_for_a_failing_check(monkeypatch, tmp_path):
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(
        watchdog,
        "run_checks",
        lambda now, cfg: [Check("supervisor", False, "supervisor: scripts.start is not running")],
    )
    sent = []
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: sent.append(text) or True)

    rc = watchdog.main()

    assert rc == 0
    assert len(sent) == 1 and "supervisor" in sent[0]
    saved = json.loads(state_path.read_text())
    assert saved["supervisor"]["failing"] is True


def test_main_pings_deadman_url_only_when_every_check_passes(monkeypatch, tmp_path):
    from src.common.config import get_config
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(watchdog, "run_checks", lambda now, cfg: [Check("supervisor", True, "")])

    pinged = []
    monkeypatch.setattr(watchdog.httpx, "get", lambda url, timeout: pinged.append(url))

    get_config.cache_clear()
    cfg = get_config()
    cfg.watchdog.deadman_url = "https://example.invalid/ping/abc"
    try:
        rc = watchdog.main()
    finally:
        get_config.cache_clear()

    assert rc == 0
    assert pinged == ["https://example.invalid/ping/abc"]


def test_main_does_not_persist_last_alert_when_telegram_send_fails(monkeypatch, tmp_path):
    """Controller ruling, review round 1, finding 1: an unsent alert must not be recorded as
    sent. If send_telegram returns False, that check's state must stay exactly as it was
    before this cycle, so the very next cycle (not realert_minutes later) tries again."""
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(
        watchdog,
        "run_checks",
        lambda now, cfg: [Check("supervisor", False, "supervisor: scripts.start is not running")],
    )
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: False)

    rc1 = watchdog.main()
    assert rc1 == 0
    saved1 = json.loads(state_path.read_text())
    # Nothing was ever actually delivered, so nothing was committed for this check.
    assert saved1.get("supervisor", {}) == {}

    # Next cycle: still failing, and still nothing was ever successfully delivered — this must
    # alert immediately (not wait out realert_minutes), since there is nothing to "re"-alert.
    sent = []
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: sent.append(text) or True)
    rc2 = watchdog.main()
    assert rc2 == 0
    assert len(sent) == 1 and "supervisor" in sent[0]
    saved2 = json.loads(state_path.read_text())
    assert saved2["supervisor"]["failing"] is True
    assert "last_alert" in saved2["supervisor"]  # now actually recorded as delivered


def test_main_keeps_failing_state_when_recovery_send_fails(monkeypatch, tmp_path):
    """The recovery ("recovered") message is subject to the same delivered-or-it-didn't-happen
    rule: if the recovery notice fails to send, the check must stay marked failing so the
    recovery is retried, rather than silently going quiet."""
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    state_path.write_text(
        json.dumps({"supervisor": {"failing": True, "last_alert": NOW.isoformat()}})
    )
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(watchdog, "run_checks", lambda now, cfg: [Check("supervisor", True, "")])
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: False)

    rc = watchdog.main()

    assert rc == 0
    saved = json.loads(state_path.read_text())
    # The recovery notice never actually sent, so the check must still read as failing.
    assert saved["supervisor"]["failing"] is True


def test_main_never_raises_and_alerts_on_crash(monkeypatch, tmp_path):
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "STATE_PATH", tmp_path / "watchdog_state.json")

    def boom(now, cfg):
        raise RuntimeError("boom")

    monkeypatch.setattr(watchdog, "run_checks", boom)
    sent = []
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: sent.append(text) or True)

    rc = watchdog.main()

    assert rc == 1
    assert len(sent) == 1 and "watchdog crashed" in sent[0]


# --- final review M1: scan_loop stays quiet during intentional pauses ----------------------
#
# The intraday loop deliberately skips its new-entry scan while execution is halted (/halt)
# and after scheduler.entry_cutoff (default 15:00 ET), so `intraday_scan_completed` goes stale
# by design in both cases. The check must read both (DB flag + config, no IBKR) and stay quiet.


def test_scan_loop_check_quiet_while_halted():
    stale = (NOW - timedelta(hours=3)).isoformat()
    c = scan_loop_check(
        stale, NOW, in_rth=True, minutes_since_open=90, max_age_min=35, grace_min=20, halted=True
    )
    assert c.ok is True


def test_scan_loop_check_quiet_past_entry_cutoff():
    stale = (NOW - timedelta(hours=3)).isoformat()
    c = scan_loop_check(
        stale,
        NOW,
        in_rth=True,
        minutes_since_open=360,
        max_age_min=35,
        grace_min=20,
        past_entry_cutoff=True,
    )
    assert c.ok is True


def _run_checks_in_rth(monkeypatch, *, et_hour: int, et_minute: int, halted: bool):
    from src.common.config import get_config
    from src.ops import watchdog

    stale = (NOW - timedelta(hours=5)).isoformat()
    monkeypatch.setattr(watchdog, "supervisor_check", lambda: Check("supervisor", True, ""))
    monkeypatch.setattr(watchdog, "port_check", lambda port: Check("gateway_port", True, ""))
    monkeypatch.setattr(watchdog, "api_port_check", lambda port: Check("api_port", True, ""))
    monkeypatch.setattr(watchdog, "get_setting", lambda key, default="": stale)
    monkeypatch.setattr(watchdog, "is_rth", lambda now: True)
    monkeypatch.setattr(watchdog, "is_halted", lambda: halted)
    monkeypatch.setattr(watchdog, "iv_history_check", lambda now, n: Check("iv_history", True, ""))
    monkeypatch.setattr(watchdog, "eod_check", lambda *a, **k: Check("eod", True, ""))
    full_cfg = get_config()
    monkeypatch.setattr(full_cfg.scheduler, "entry_cutoff", "15:00")

    now = datetime(2026, 9, 29, et_hour, et_minute, tzinfo=_ET).astimezone(UTC)
    checks = watchdog.run_checks(now, full_cfg.watchdog)
    return next(c for c in checks if c.name == "scan_loop")


def test_run_checks_scan_loop_alerts_when_stale_mid_session(monkeypatch):
    assert _run_checks_in_rth(monkeypatch, et_hour=11, et_minute=0, halted=False).ok is False


def test_run_checks_scan_loop_quiet_when_halted(monkeypatch):
    assert _run_checks_in_rth(monkeypatch, et_hour=11, et_minute=0, halted=True).ok is True


def test_run_checks_scan_loop_quiet_past_entry_cutoff(monkeypatch):
    assert _run_checks_in_rth(monkeypatch, et_hour=15, et_minute=30, halted=False).ok is True


# --- 2026-10-12: a circuit-breaker halt silenced the scan loop for a whole session ----------
#
# scan_loop stays quiet while halted (an operator /halt is intentional), so a breaker trip
# needs its own check: it fails during RTH until someone /resumes, and realerts hourly.


def test_halt_check_fails_on_a_breaker_halt_during_rth():
    c = halt_check(
        halted=True, source="breaker", reason="Drawdown $257,288 from high-water mark", in_rth=True
    )
    assert c.ok is False
    assert "circuit breaker" in c.detail and "$257,288" in c.detail and "/resume" in c.detail


def test_halt_check_quiet_for_an_operator_halt_outside_rth_or_when_running():
    assert halt_check(halted=True, source="operator", reason="manual /halt", in_rth=True).ok
    assert halt_check(halted=True, source="breaker", reason="x", in_rth=False).ok
    assert halt_check(halted=False, source="", reason="", in_rth=True).ok


def test_halt_check_alerts_on_a_halt_with_no_recorded_source():
    """A halt persisted before the source was recorded: better a spurious alert than silence."""
    c = halt_check(halted=True, source="", reason="Drawdown $1 from high-water mark", in_rth=True)
    assert c.ok is False and "unknown source" in c.detail


# --- 2026-12-03 (review R-2): no macro actual for three weeks, and nothing said so ----------

_RELEASE = datetime(2026, 11, 25, 13, 30)  # naive UTC, as the store keeps it: 08:30 ET
_LATER = datetime(2026, 11, 25, 18, 0, tzinfo=UTC)  # four and a half hours after it
_LAST_ANSWER = datetime(2026, 11, 10, 11, 10, tzinfo=UTC)


def _release(**kw):
    from src.news.store.models import EconEventRow

    base = dict(
        event_key="2026-11-25T13:30|Core PCE Price Index m/m",
        title="Core PCE Price Index m/m",
        playbook_key="core_pce",
        scheduled_at=_RELEASE,
        impact="High",
        forecast="0.3%",
        previous="0.3%",
        consensus=None,
        actual=None,
        alerted=False,
    )
    base.update(kw)
    return EconEventRow(**base)


def _news(row, *, answered: datetime | None = _LAST_ANSWER) -> None:
    from src.news.store.session import news_session
    from src.news.store.state import record_source_ok

    with news_session() as s:
        s.add(row)
    if answered is not None:
        record_source_ok("econ_actuals", answered)


def _econ(now: datetime = _LATER) -> Check:
    from src.ops.watchdog import econ_actuals_check

    return econ_actuals_check(now, overdue_hours=3, lookback_days=14)


def test_econ_actuals_alerts_on_an_overdue_release_from_a_silent_source(news_db):
    _news(_release())
    c = _econ()
    assert (c.name, c.ok) == ("econ_actuals", False)
    assert "Core PCE Price Index m/m" in c.detail and "Nov 25 08:30 ET" in c.detail
    assert "last answered 15d 6h ago" in c.detail


def test_econ_actuals_alerts_when_the_source_never_answered(news_db):
    _news(_release(), answered=None)
    c = _econ()
    assert c.ok is False and "last answered never" in c.detail


def test_econ_actuals_is_quiet_while_the_source_answers(news_db):
    """One release left unmatched while the source answers is the news service's own warning."""
    _news(_release(), answered=_LATER - timedelta(hours=1))
    assert _econ().ok is True


def test_econ_actuals_waits_until_a_release_is_well_overdue(news_db):
    _news(_release())
    release = _RELEASE.replace(tzinfo=UTC)
    assert _econ(release + timedelta(hours=2, minutes=59)).ok is True
    assert _econ(release + timedelta(hours=3, minutes=1)).ok is False


@pytest.mark.parametrize(
    "row",
    [
        {"impact": "Medium"},
        {"actual": "0.3%"},
        {"title": "FOMC Meeting Minutes", "playbook_key": None, "forecast": None, "previous": None},
        {"scheduled_at": datetime(2026, 11, 5, 13, 30)},
    ],
    ids=["medium", "has_its_actual", "prints_no_number", "past_the_look_back"],
)
def test_econ_actuals_is_quiet_for_a_release_that_owes_none(news_db, row):
    _news(_release(**row))
    assert _econ().ok is True


def test_econ_actuals_leaves_a_missing_news_db_to_the_news_check():
    assert _econ().ok is True  # conftest points the reader at a file that does not exist


def test_econ_actuals_reports_a_news_db_it_cannot_read(tmp_path, monkeypatch):
    import src.news.store.readonly as ro

    empty = tmp_path / "news.db"
    empty.write_bytes(b"")
    ro.reset_engine()
    monkeypatch.setattr(ro, "_resolve_path", lambda: str(empty))
    c = _econ()
    assert c.ok is False and "cannot read" in c.detail


def test_decide_alerts_econ_actuals_once_per_et_day_not_hourly():
    fail = [Check("econ_actuals", False, "econ_actuals: 2 releases with no actual")]
    alerts, state = decide_alerts(fail, {}, NOW, realert_minutes=60)
    assert len(alerts) == 1
    alerts, state = decide_alerts(fail, state, NOW + timedelta(hours=5), realert_minutes=60)
    assert alerts == []
    alerts, _ = decide_alerts(fail, state, NOW + timedelta(days=1), realert_minutes=60)
    assert len(alerts) == 1


# ---------------------------------------------------------------------------
# Task 27 (audit A13-F03, A13-F04; ruling R-16, 2026-12-16)
# ---------------------------------------------------------------------------

# 2026-12-10 is a Thursday, 12-11 a Friday, 12-12 a Saturday; the EOD is due 16:15 + 90 min ET.


def test_eod_check_fails_for_a_missed_past_session_after_midnight():
    """A13-F03: the check used to read only today's ET date, so a session whose run was killed
    turned "ok" at midnight ET and the operator got "recovered: eod" for a report that never ran."""
    last = datetime(2026, 12, 9, 21, 16, tzinfo=UTC).isoformat()  # Wednesday's run was the last
    just_after_midnight = datetime(2026, 12, 11, 0, 2, tzinfo=_ET)  # Thursday's report is missing
    c = eod_check(last, just_after_midnight, "16:15", 90)
    assert c.ok is False and "2026-12-10" in c.detail

    saturday = datetime(2026, 12, 12, 13, 0, tzinfo=_ET)  # Friday's report is missing too
    c = eod_check(last, saturday, "16:15", 90)
    assert c.ok is False and "2026-12-11" in c.detail


def test_eod_check_is_ok_when_the_last_due_session_ran():
    thursday_run = datetime(2026, 12, 10, 21, 20, tzinfo=UTC).isoformat()
    # Friday just after midnight and before Friday's report is due: Thursday's is the latest due.
    assert eod_check(thursday_run, datetime(2026, 12, 11, 0, 2, tzinfo=_ET), "16:15", 90).ok
    friday_run = datetime(2026, 12, 11, 21, 20, tzinfo=UTC).isoformat()
    # The weekend asks for nothing more than Friday's.
    assert eod_check(friday_run, datetime(2026, 12, 12, 13, 0, tzinfo=_ET), "16:15", 90).ok
    assert eod_check(friday_run, datetime(2026, 12, 13, 22, 0, tzinfo=_ET), "16:15", 90).ok


def test_spreads_heartbeat_check_in_rth():
    from src.ops.watchdog import spreads_heartbeat_check

    fresh = NOW - timedelta(minutes=2)
    stale = NOW - timedelta(minutes=45)
    assert spreads_heartbeat_check(fresh, NOW, in_rth=True, max_age_min=10).ok is True
    down = spreads_heartbeat_check(stale, NOW, in_rth=True, max_age_min=10)
    assert down.ok is False and "45 min" in down.detail and down.name == "spreads"
    never = spreads_heartbeat_check(None, NOW, in_rth=True, max_age_min=10)
    assert never.ok is False and "no heartbeat" in never.detail
    # Outside RTH the service is not expected to beat.
    assert spreads_heartbeat_check(stale, NOW, in_rth=False, max_age_min=10).ok is True
    # A naive stored time is UTC.
    assert spreads_heartbeat_check(fresh.replace(tzinfo=None), NOW, in_rth=True, max_age_min=10).ok


def _run_checks_with(
    monkeypatch, *, spreads_enabled: bool, live: bool = False, in_rth: bool = True
):
    from src.common import spreads_view
    from src.common.config import get_config
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "supervisor_check", lambda: Check("supervisor", True, ""))
    monkeypatch.setattr(watchdog, "port_check", lambda port: Check("gateway_port", True, ""))
    monkeypatch.setattr(watchdog, "api_port_check", lambda port: Check("api_port", True, ""))
    monkeypatch.setattr(watchdog, "get_setting", lambda key, default="": "")
    monkeypatch.setattr(watchdog, "is_rth", lambda now: in_rth)
    monkeypatch.setattr(watchdog, "iv_history_check", lambda now, n: Check("iv_history", True, ""))
    monkeypatch.setattr(watchdog, "eod_check", lambda *a, **k: Check("eod", True, ""))
    monkeypatch.setattr(spreads_view, "heartbeat_at", lambda: None)
    full = get_config()
    monkeypatch.setattr(full.spreads, "enabled", spreads_enabled)
    monkeypatch.setattr(type(full), "is_live", property(lambda self: live))
    return watchdog.run_checks(NOW, full.watchdog)


def test_the_spreads_check_runs_only_in_rth_with_spreads_enabled_and_not_live(monkeypatch):
    names = lambda checks: [c.name for c in checks]  # noqa: E731
    assert "spreads" in names(_run_checks_with(monkeypatch, spreads_enabled=True))
    assert "spreads" not in names(_run_checks_with(monkeypatch, spreads_enabled=False))
    assert "spreads" not in names(_run_checks_with(monkeypatch, spreads_enabled=True, live=True))
    # Outside RTH the check is present and quiet.
    out = _run_checks_with(monkeypatch, spreads_enabled=True, in_rth=False)
    assert next(c for c in out if c.name == "spreads").ok is True


def test_api_port_check():
    import socket

    from src.ops.watchdog import api_port_check

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert api_port_check(port).ok is True
    down = api_port_check(port)  # nobody listens any more
    assert down.ok is False and down.name == "api_port" and str(port) in down.detail


def test_mastermind_brief_missing_check():
    from src.ops.watchdog import mastermind_brief_check

    def check(now_et, status):
        return mastermind_brief_check(
            now_et,
            brief_time="17:30",
            run_timeout_minutes=20,
            status=lambda plan_day: status(plan_day),
        )

    mon_evening = datetime(2026, 12, 7, 18, 30, tzinfo=_ET)  # Monday: the brief serves Tuesday
    seen: list = []
    c = check(mon_evening, lambda d: seen.append(d) or None)
    assert c.ok is False and c.name == "mastermind_brief" and "Tue 08 Dec" in c.detail
    assert seen == [datetime(2026, 12, 8).date()]
    c = check(mon_evening, lambda d: "missing")
    assert c.ok is False and "missing" in c.detail
    assert check(mon_evening, lambda d: "ok").ok is True

    # Inside the brief's own window (17:30 + two runs' timeouts) the day's brief is not yet due:
    # the newest due one is the previous session's, for today.
    early = datetime(2026, 12, 7, 17, 45, tzinfo=_ET)
    plan_days: list = []
    assert check(early, lambda d: plan_days.append(d) or "ok").ok is True
    assert plan_days == [datetime(2026, 12, 7).date()]

    # Over a weekend the newest brief due is Friday's, serving Monday.
    sat = datetime(2026, 12, 12, 11, 0, tzinfo=_ET)
    plan_days.clear()
    check(sat, lambda d: plan_days.append(d) or "ok")
    assert plan_days == [datetime(2026, 12, 14).date()]


def test_the_mastermind_check_runs_only_while_the_mastermind_is_enabled(monkeypatch):
    from src.common import brief_view
    from src.common.config import get_config

    monkeypatch.setattr(brief_view, "run_status", lambda day, kind: "ok")
    monkeypatch.setattr(get_config().mastermind, "enabled", False)
    assert "mastermind_brief" not in [
        c.name for c in _run_checks_with(monkeypatch, spreads_enabled=False)
    ]
    monkeypatch.setattr(get_config().mastermind, "enabled", True)
    assert "mastermind_brief" in [
        c.name for c in _run_checks_with(monkeypatch, spreads_enabled=False)
    ]


def test_restart_count_check():
    from src.common import launcher_restarts
    from src.ops.watchdog import restart_count_check

    now = NOW
    # Nothing recorded, no file: not an alert.
    assert restart_count_check(now, limit=5).ok is True

    for minutes_ago in (50, 40, 30, 20):
        launcher_restarts.record_restart("spreads", now - timedelta(minutes=minutes_ago))
    assert restart_count_check(now, limit=5).ok is True  # four in the hour
    launcher_restarts.record_restart("spreads", now - timedelta(minutes=5))
    c = restart_count_check(now, limit=5)
    assert c.ok is False and "spreads" in c.detail and "5" in c.detail and c.name == "restarts"

    # Another service's restarts do not add up, and old ones age out of the hour.
    assert restart_count_check(now + timedelta(minutes=45), limit=5).ok is True
    for _ in range(3):
        launcher_restarts.record_restart("monitor", now - timedelta(minutes=3))
    assert "monitor" not in restart_count_check(now, limit=5).detail


def test_restart_count_check_reads_a_damaged_file_as_no_alert():
    from src.common import launcher_restarts
    from src.ops.watchdog import restart_count_check

    launcher_restarts.RESTARTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    launcher_restarts.RESTARTS_FILE.write_text("not json{")
    assert restart_count_check(NOW, limit=5).ok is True
    launcher_restarts.RESTARTS_FILE.write_text(json.dumps({"restarts": "nope"}))
    assert restart_count_check(NOW, limit=5).ok is True


def test_watchdog_gap_notice():
    from src.ops.watchdog import gap_notice

    last = NOW - timedelta(minutes=95)
    state = {"_watchdog": {"last_run": last.isoformat()}}
    text = gap_notice(state, NOW, gap_minutes=30)
    assert text is not None and text.startswith("watchdog was not running from")
    assert "to" in text and "ET" in text
    # Within the allowance, on a first run, or with a damaged record: no notice.
    assert gap_notice(state, NOW - timedelta(minutes=70), gap_minutes=30) is None
    assert gap_notice({}, NOW, gap_minutes=30) is None
    assert gap_notice({"_watchdog": {"last_run": "soon"}}, NOW, gap_minutes=30) is None


def test_main_posts_the_gap_notice_once_and_records_the_run(monkeypatch, tmp_path):
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    last = datetime.now(UTC) - timedelta(hours=3)
    state_path.write_text(json.dumps({"_watchdog": {"last_run": last.isoformat()}}))
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(watchdog, "run_checks", lambda now, cfg: [Check("supervisor", True, "")])
    sent: list[str] = []
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: sent.append(text) or True)

    assert watchdog.main() == 0
    assert len(sent) == 1 and "watchdog was not running" in sent[0]
    recorded = datetime.fromisoformat(json.loads(state_path.read_text())["_watchdog"]["last_run"])
    assert datetime.now(UTC) - recorded < timedelta(minutes=1)

    sent.clear()
    assert watchdog.main() == 0  # the next run is on time
    assert sent == []


def test_main_keeps_the_old_run_time_when_the_gap_notice_cannot_be_sent(monkeypatch, tmp_path):
    from src.ops import watchdog

    state_path = tmp_path / "watchdog_state.json"
    last = datetime.now(UTC) - timedelta(hours=3)
    state_path.write_text(json.dumps({"_watchdog": {"last_run": last.isoformat()}}))
    monkeypatch.setattr(watchdog, "STATE_PATH", state_path)
    monkeypatch.setattr(watchdog, "run_checks", lambda now, cfg: [Check("supervisor", True, "")])
    monkeypatch.setattr(watchdog, "send_telegram", lambda text: False)

    assert watchdog.main() == 0
    # Not delivered: the next run still sees the gap and tries again.
    assert json.loads(state_path.read_text())["_watchdog"]["last_run"] == last.isoformat()


def test_the_new_watchdog_keys_ship_with_their_defaults():
    from src.common.config import WatchdogCfg

    cfg = WatchdogCfg()
    assert cfg.restart_alert_count == 5 and cfg.gap_alert_minutes == 30


def test_a_mac_on_battery_is_a_failing_check():
    from src.ops import watchdog

    assert watchdog.power_check(on_battery=False).ok
    check = watchdog.power_check(on_battery=True)
    assert not check.ok
    assert check.detail.startswith("power: the Mac is on battery")


def test_the_battery_alert_is_said_once_a_day():
    from src.ops import watchdog

    check = watchdog.power_check(on_battery=True)
    alerts, state = watchdog.decide_alerts([check], {}, NOW, realert_minutes=60)
    assert [name for name, _ in alerts] == ["power"]
    later = NOW + timedelta(hours=2)
    assert watchdog.decide_alerts([check], state, later, realert_minutes=60)[0] == []


def test_a_battery_does_not_stop_the_dead_mans_ping(monkeypatch, tmp_path):
    """The outside switch says "this machine stopped checking in"; a battery is a warning."""
    from src.common.config import get_config
    from src.ops import watchdog

    monkeypatch.setattr(watchdog, "STATE_PATH", tmp_path / "watchdog_state.json")
    monkeypatch.setattr(get_config().watchdog, "deadman_url", "https://example.invalid/ping")
    monkeypatch.setattr(
        watchdog, "run_checks", lambda now, cfg: [watchdog.power_check(on_battery=True)]
    )
    monkeypatch.setattr(watchdog, "send_telegram", lambda msg: True)
    pinged: list[str] = []
    monkeypatch.setattr(watchdog.httpx, "get", lambda url, timeout: pinged.append(url))

    watchdog.main()

    assert pinged == ["https://example.invalid/ping"]


def test_mastermind_preopen_check_missing_check():
    """The 08:45 check only showed on the plan card, in the log and in ``mm_runs`` when it failed."""
    from src.ops.watchdog import mastermind_preopen_check

    def check(now_et, status):
        return mastermind_preopen_check(
            now_et, check_time="08:45", run_timeout_minutes=20, status=status
        )

    tue = datetime(2026, 12, 8, 9, 30, tzinfo=_ET)
    seen: list = []
    c = check(tue, lambda d: seen.append(d) or None)
    assert c.ok is False and c.name == "mastermind_check" and "Tue 08 Dec" in c.detail
    assert seen == [datetime(2026, 12, 8).date()]
    assert "missing" in check(tue, lambda d: "missing").detail
    assert check(tue, lambda d: "ok").ok is True

    # Not due until 08:45 plus one run's timeout; before that the previous session's is the newest.
    seen.clear()
    early = datetime(2026, 12, 7, 8, 50, tzinfo=_ET)  # Monday
    assert check(early, lambda d: seen.append(d) or "ok").ok is True
    assert seen == [datetime(2026, 12, 4).date()]  # Friday


def test_value_drain_check():
    from src.ops.watchdog import value_drain_check

    def at(minutes: float) -> str:
        return (NOW - timedelta(minutes=minutes)).isoformat()

    assert value_drain_check(at(5), NOW, max_age_min=180, expected=True).ok is True
    stale = value_drain_check(at(200), NOW, max_age_min=180, expected=True)
    assert stale.ok is False and stale.name == "value_drain" and "200 min" in stale.detail
    assert value_drain_check(None, NOW, max_age_min=180, expected=True).ok is False
    assert value_drain_check(None, NOW, max_age_min=180, expected=False) is None


def test_the_new_checks_follow_their_switches(monkeypatch):
    from src.common import brief_view
    from src.common.config import get_config
    from src.ops import watchdog

    monkeypatch.setattr(brief_view, "run_status", lambda day, kind: "ok")
    monkeypatch.setattr(get_config().mastermind, "enabled", False)
    names = {c.name for c in _run_checks_with(monkeypatch, spreads_enabled=False)}
    assert not names & {"mastermind_check", "value_drain"}
    monkeypatch.setattr(get_config().mastermind, "enabled", True)
    monkeypatch.setattr(watchdog, "value_expected", lambda: True)
    monkeypatch.setattr(watchdog, "value_check", lambda *a, **k: None)
    names = {c.name for c in _run_checks_with(monkeypatch, spreads_enabled=False)}
    assert {"mastermind_check", "value_drain"} <= names
