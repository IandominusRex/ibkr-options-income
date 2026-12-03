"""Nasdaq's public calendar API — economic actuals (and, Task 8, earnings timing).

Undocumented. Probed 2026-10-09 (spec §5.1): ``date=D`` returns the US releases of ET day D−1,
and the ``gmt`` column holds ET HH:MM. The request date is ``et_day + date_offset_days`` (config
``news.sources.nasdaq_econ_date_offset_days``).

It is asked through the system ``curl`` with plain headers. On 2026-12-03 the host's edge answered
403 ("Access Denied") to Python's HTTP clients (httpx and urllib) whatever headers they sent, and
200 to curl on the same URL; no actual had arrived since 2026-11-10. Without ``curl`` on the PATH
the request goes through httpx. A refusal is logged as a WARNING, at most once an hour per
calendar, and the watchdog alerts when a release is overdue and the source has stopped answering.
Never raises.
"""

from __future__ import annotations

import html
import json
import logging
import re
import shutil
import subprocess
import time
from datetime import date, timedelta

import httpx

from src.data.breaker import get_breaker
from src.data.protocols import EarningsItem, EconActualItem

log = logging.getLogger(__name__)

_BASE = "https://api.nasdaq.com/api/calendar"
_HEADERS = {"User-Agent": "calendar-client/1.0", "Accept": "application/json"}
_TIMEOUT_SECONDS = 12
_MAX_BYTES = 5_000_000  # a day's calendar is about 40 KB
_WARN_EVERY_SECONDS = 3600.0
_warned_at: dict[str, float] = {}  # calendar -> time.monotonic() of its last warning
_HHMM = re.compile(r"^\d{2}:\d{2}$")


def clean_value(v: object) -> str | None:
    if v is None:
        return None
    s = html.unescape(str(v)).replace("\xa0", " ").strip()
    return None if s in ("", "-", "—", "N/A") else s


def _fetch(url: str) -> tuple[int, bytes]:
    """``(HTTP status, body)`` of a GET of *url*; raises when no answer came."""
    curl = shutil.which("curl")
    if curl is None:
        resp = httpx.get(url, headers=_HEADERS, timeout=_TIMEOUT_SECONDS)
        return resp.status_code, resp.content
    args = [
        curl,
        "-q",  # must come first: the user's curlrc is not read
        "--silent",
        "--show-error",
        "--proto",
        "=https",
        "--max-time",
        str(_TIMEOUT_SECONDS),
        "--max-filesize",
        str(_MAX_BYTES),
        "--write-out",
        "\n%{http_code}",
    ]
    for name, value in _HEADERS.items():
        args += ["--header", f"{name}: {value}"]
    done = subprocess.run(
        [*args, url], capture_output=True, timeout=_TIMEOUT_SECONDS + 5, check=False
    )
    if done.returncode != 0:
        why = done.stderr.decode(errors="replace").strip()[:200]
        raise OSError(f"curl exit {done.returncode}: {why}")
    body, _, status = done.stdout.rpartition(b"\n")
    return int(status), body


def _warn(path: str, day: date, why: str) -> None:
    """Say that the calendar gave no data: a WARNING at most once an hour per calendar, DEBUG
    between (a dead source is polled many times an hour)."""
    now = time.monotonic()
    last = _warned_at.get(path)
    if last is not None and now - last < _WARN_EVERY_SECONDS:
        log.debug("nasdaq: %s %s %s", path, day, why)
        return
    _warned_at[path] = now
    log.warning("nasdaq: no data from the %s calendar for %s: %s", path, day, why)


def _get(path: str, day: date) -> dict | None:
    breaker = get_breaker("nasdaq")
    if not breaker.allow():
        return None
    try:
        status, raw = _fetch(f"{_BASE}/{path}?date={day.isoformat()}")
        body = json.loads(raw) if status == 200 else None
    except Exception as exc:  # noqa: BLE001
        _warn(path, day, f"the request failed ({exc})")
        breaker.record_failure()
        return None
    if status != 200:
        _warn(path, day, f"the source refused it (HTTP {status})")
        breaker.record_failure()
        return None
    breaker.record_success()
    return body if isinstance(body, dict) else None


def _rows(body: dict | None) -> list[dict]:
    data = (body or {}).get("data") or {}
    rows = data.get("rows") if isinstance(data, dict) else None
    return rows if isinstance(rows, list) else []


def parse_nasdaq_econ(body: dict, et_day: date) -> list[EconActualItem]:
    out: list[EconActualItem] = []
    for r in _rows(body):
        if str(r.get("country") or "") != "United States":
            continue
        title = clean_value(r.get("eventName"))
        if not title:
            continue
        t = str(r.get("gmt") or "").strip()
        out.append(
            EconActualItem(
                title=title,
                et_day=et_day,
                et_time=t if _HHMM.match(t) else None,
                actual=clean_value(r.get("actual")),
                consensus=clean_value(r.get("consensus")),
                previous=clean_value(r.get("previous")),
            )
        )
    return out


class NasdaqEconActualsProvider:
    def __init__(self, date_offset_days: int = 1) -> None:
        self._offset = date_offset_days

    def actuals(self, et_day: date) -> list[EconActualItem]:
        body = _get("economicevents", et_day + timedelta(days=self._offset))
        return parse_nasdaq_econ(body, et_day) if body else []


_TIMING = {"time-pre-market": "bmo", "time-after-hours": "amc"}


def _money(v: object) -> float | None:
    s = clean_value(v)
    if s is None:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace("$", "").replace(",", "")
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def parse_nasdaq_earnings(body: dict, et_day: date) -> list[EarningsItem]:
    out: list[EarningsItem] = []
    for r in _rows(body):
        sym = clean_value(r.get("symbol"))
        if not sym:
            continue
        out.append(
            EarningsItem(
                symbol=sym.upper(),
                report_date=et_day,
                timing=_TIMING.get(str(r.get("time") or ""), "unknown"),
                eps_est=_money(r.get("epsForecast")),
                source="nasdaq",
            )
        )
    return out


class NasdaqEarningsProvider:
    def __init__(self, date_offset_days: int = 0) -> None:
        self._offset = date_offset_days

    def on(self, et_day: date) -> list[EarningsItem]:
        body = _get("earnings", et_day + timedelta(days=self._offset))
        return parse_nasdaq_earnings(body, et_day) if body else []
