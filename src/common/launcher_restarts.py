"""The launcher's record of the services it restarted (audit A13-F04, ruling R-16, 2026-12-16).

``scripts/start.py`` appends one entry each time it restarts a supervised service that exited;
the watchdog reads the file and alerts when one service restarted ``watchdog.restart_alert_count``
times within the hour. A crash loop is otherwise invisible when each life is long enough to
refresh its heartbeat (2026-10-07: the monitor restarted 427 times and only the port check fired).

Standard library only (the launcher loads no wheel layer at import); ``data/launcher_restarts.json``
is a plain JSON file, written by the launcher alone and never read by anything that decides an
order. Every function swallows its own errors: a record that cannot be written or read must never
stop the launcher or the watchdog.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

RESTARTS_FILE = Path(__file__).resolve().parents[2] / "data" / "launcher_restarts.json"
KEEP = timedelta(hours=24)  # older entries are dropped whenever one is added


def _read() -> list[dict[str, str]]:
    try:
        raw = json.loads(RESTARTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = raw.get("restarts") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict) and "name" in e and "at" in e]


def _when(entry: dict[str, str]) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(entry["at"]))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def record_restart(name: str, now: datetime | None = None) -> None:
    """Append one restart of service *name* at *now* (UTC), dropping entries over a day old.
    Never raises."""
    at = (now or datetime.now(UTC)).astimezone(UTC)
    try:
        kept = [e for e in _read() if (w := _when(e)) is not None and at - w <= KEEP]
        kept.append({"name": name, "at": at.isoformat()})
        RESTARTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = RESTARTS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"restarts": kept}), encoding="utf-8")
        os.replace(tmp, RESTARTS_FILE)
    except OSError:
        log.warning("launcher_restarts: could not record a restart of %s", name, exc_info=True)


def restarts_within(window_minutes: float, now: datetime | None = None) -> dict[str, int]:
    """Restarts per service name in the last *window_minutes*. A missing or unreadable file reads
    as none: never an alert of its own. Never raises."""
    at = (now or datetime.now(UTC)).astimezone(UTC)
    counts: dict[str, int] = {}
    for entry in _read():
        when = _when(entry)
        if when is not None and timedelta(0) <= at - when <= timedelta(minutes=window_minutes):
            name = str(entry["name"])
            counts[name] = counts.get(name, 0) + 1
    return counts
