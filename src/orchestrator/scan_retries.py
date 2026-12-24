"""Chain fetches that failed: which are retried, and how to say so (2026-12-25).

A failed fetch is not a scan. The scan leaves its materiality baseline unstamped and queues the
name for the next cycle, at most ``market_data.max_fetch_retries_per_day`` times a name an ET
day; past that it is stamped like any scanned name and waits for the gate's own timing, so a name
that always fails cannot fill every cycle. The count is kept in ``system_settings`` so a restart
of the trading service does not hand out the day's retries again.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date

from src.storage.system_settings import get_setting, set_setting

_KEY = "scan_fetch_retries"


def unfetched_summary(fetched: int, failed: int) -> str | None:
    """What to say when most of a cycle's chain fetches failed, else None.

    Half or more of those tried, and at least two: one name failing is retried and is no outage.
    Said in place of "no candidates", which is what a mostly failed cycle used to look like."""
    if failed < 2 or failed < fetched:
        return None
    return f"{failed} of {fetched + failed} option chains were not fetched"


def take_retries(failed: Iterable[str], *, limit: int, today: date) -> set[str]:
    """Of the names in *failed*, those still inside today's retry limit. Each one returned has
    spent one retry. A missing or damaged record, or another day's, counts as none spent."""
    counts: dict[str, int] = {}
    try:
        stored = json.loads(get_setting(_KEY, "{}"))
        if stored.get("day") == today.isoformat():
            counts = {str(k): int(v) for k, v in stored["counts"].items()}
    except (ValueError, TypeError, KeyError, AttributeError):
        counts = {}
    due = {s for s in failed if counts.get(s, 0) < limit}
    for symbol in due:
        counts[symbol] = counts.get(symbol, 0) + 1
    if due:
        set_setting(_KEY, json.dumps({"day": today.isoformat(), "counts": counts}))
    return due
