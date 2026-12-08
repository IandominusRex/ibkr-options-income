"""What the community scan needs to know about the operator's book, read only.

The universe lists (``universe.yaml`` plus the web's overrides) mark names already listed, and the
newest portfolio snapshot's net liquidation sizes the one-contract check. The trading database is
opened with SQLite ``mode=ro`` and plain SQL: this module cannot write to it.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from src.common.config import get_config

log = logging.getLogger(__name__)

UNIVERSE_LISTS = ("indexes", "watchlist", "would_own", "actively_wheeling")
_OVERRIDABLE = ("would_own", "watchlist")


def trading_db_path() -> Path | None:
    url = get_config().db_url_abs()
    return Path(url[len("sqlite:///") :]) if url.startswith("sqlite:///") else None


@contextlib.contextmanager
def read_only() -> Iterator[sqlite3.Connection | None]:
    """A read-only connection to the trading database, or None when there is none."""
    path = trading_db_path()
    if path is None or not path.exists():
        yield None
        return
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    try:
        yield conn
    finally:
        conn.close()


def _rows(sql: str) -> list[tuple[Any, ...]]:
    try:
        with read_only() as conn:
            return [] if conn is None else conn.execute(sql).fetchall()
    except sqlite3.Error as exc:
        log.warning("community: could not read the trading database: %s", exc)
        return []


def universe_marks(universe: Mapping[str, Any]) -> dict[str, list[str]]:
    """``{symbol: [lists it is on]}``, the web's add/remove overrides applied."""
    lists = {name: [str(s).upper() for s in universe.get(name) or []] for name in UNIVERSE_LISTS}
    wheeling = set(lists["actively_wheeling"])
    for symbol, list_name, action in _rows(
        "SELECT symbol, list_name, action FROM universe_overrides ORDER BY created_at"
    ):
        if list_name not in _OVERRIDABLE:
            continue
        symbol = str(symbol).upper()
        if action == "add" and symbol not in lists[list_name]:
            lists[list_name].append(symbol)
        elif action == "remove" and not (list_name == "would_own" and symbol in wheeling):
            lists[list_name] = [s for s in lists[list_name] if s != symbol]
    marks: dict[str, list[str]] = {}
    for name in UNIVERSE_LISTS:
        for symbol in lists[name]:
            marks.setdefault(symbol, []).append(name)
    return marks


def net_liquidation() -> float | None:
    """The newest portfolio snapshot's net liquidation, or None when there is none."""
    rows = _rows(
        "SELECT account FROM portfolio_snapshots ORDER BY captured_at DESC, id DESC LIMIT 1"
    )
    if not rows:
        return None
    try:
        value = float(json.loads(rows[0][0])["net_liquidation"])
    except (ValueError, KeyError, TypeError):
        return None
    return value if value > 0 else None
