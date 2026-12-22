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
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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


def _rows(sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    try:
        with read_only() as conn:
            return [] if conn is None else conn.execute(sql, tuple(params)).fetchall()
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


_ET = ZoneInfo("America/New_York")
_OUT_OF_BAND = ("delta_out_of_range", "dte_out_of_range")


def wheel_tradability(symbols: Sequence[str]) -> dict[str, tuple[float | None, int]]:
    """``{symbol: (share passing, in-band rows)}`` from the wheel's own records (R-20, U-4).

    A row is in-band when it is a ``generator`` row of ``risk_verdicts`` that carries a liquidity
    reading and was not set aside for ``delta_out_of_range`` / ``dte_out_of_range``. It passes when
    its spread is at most ``liquidity.max_bid_ask_spread_pct`` and its open interest at least
    ``liquidity.min_open_interest``. The table keeps 14 days of these rows. A name with no row reads
    ``(None, 0)``."""
    names = sorted({s.upper() for s in symbols})
    if not names:
        return {}
    liquidity = get_config().risk.get("liquidity") or {}
    max_spread = float(liquidity.get("max_bid_ask_spread_pct", 10.0))
    min_oi = int(liquidity.get("min_open_interest", 100))
    marks = ",".join("?" for _ in names)
    rows = _rows(
        f"""SELECT symbol, COUNT(*),
                   SUM(CASE WHEN json_extract(liquidity, '$.spread_pct') <= ?
                             AND json_extract(liquidity, '$.open_interest') >= ? THEN 1 ELSE 0 END)
            FROM risk_verdicts
            WHERE stage = 'generator' AND liquidity IS NOT NULL AND symbol IN ({marks})
              AND reasons NOT LIKE ? AND reasons NOT LIKE ?
            GROUP BY symbol""",
        [max_spread, min_oi, *names, *(f"%{r}%" for r in _OUT_OF_BAND)],
    )
    out: dict[str, tuple[float | None, int]] = {s: (None, 0) for s in names}
    for symbol, count, passed in rows:
        out[str(symbol).upper()] = ((int(passed or 0) / count) if count else None, int(count))
    return out


def gate_activity(
    symbols: Sequence[str], sessions: int, *, now: datetime | None = None
) -> dict[str, float | None]:
    """``{symbol: share of the last *sessions* ET sessions on which it reached the risk gate}``.

    A session is an ET weekday on which any name has a ``risk_gate`` row (the scan ran and sent
    something to the gate); fewer than *sessions* of them on record makes the share over those.
    None for every name when no session is on record."""
    names = sorted({s.upper() for s in symbols})
    if not names:
        return {}
    since = ((now or datetime.now(UTC)) - timedelta(days=sessions * 2 + 7)).replace(tzinfo=None)
    seen: dict[str, set[Any]] = {}
    days: set[Any] = set()
    for symbol, created in _rows(
        "SELECT symbol, created_at FROM risk_verdicts WHERE stage = 'risk_gate' AND created_at >= ?",
        [since.strftime("%Y-%m-%d %H:%M:%S")],
    ):
        try:
            at = datetime.fromisoformat(str(created)).replace(tzinfo=UTC).astimezone(_ET)
        except ValueError:
            continue
        if at.weekday() >= 5:
            continue
        days.add(at.date())
        seen.setdefault(str(symbol or "").upper(), set()).add(at.date())
    window = set(sorted(days)[-sessions:])
    if not window:
        return {s: None for s in names}
    return {s: len(seen.get(s, set()) & window) / len(window) for s in names}
