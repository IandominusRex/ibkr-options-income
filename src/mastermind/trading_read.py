"""The trading database as the Mastermind reads it (Mastermind B2 Task 8; plan ruling R-A3).

The one module of ``src/mastermind/`` that opens the trading database: ``mode=ro``, plain SQL,
nothing written. It reads Python's own menus (the day's blocked and trimmed lots, the open repair
proposals), the names held, daily closes, stored implied volatility, the stored market regime and
the intraday triggers the trading process records. From a portfolio snapshot it selects the
positions column only. Every reader returns its empty value on any error and never raises: a
missing fact is a shorter brief, never a failed one.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from src.common.config import get_config
from src.storage.regime_state import STATE_KEY as REGIME_KEY

log = logging.getLogger(__name__)

# Kinds of ``sizing_actions`` that are not a lot Python blocked or trimmed (R-C4): Claude's own
# cuts, the covered-call floor and the two record-only kinds (review I-2, 2026-12-23): an open-IV
# flag withheld nothing, and a lane record is a would-have-opened lot that sent nothing. A literal
# here because this package imports nothing from the reasoning layer's eval code;
# ``tests/test_episodes_b2.py`` keeps ``src/claude/eval/episodes.py``'s copy equal.
_NOT_BLOCKED = (
    "claude_cut",
    "claude_cut_unapplied",
    "cc_breakout_floor",
    "open_iv_flag",
    "vrp_lane_record",
)
_ATR_BARS = 60
_ATR_MIN_BARS = 15


@dataclass(frozen=True, slots=True)
class BlockedLot:
    action_id: int
    underlying: str
    kind: str
    regime: str
    deterministic: int  # the contracts before the limit
    sent: int
    reason: str


@dataclass(frozen=True, slots=True)
class RepairItem:
    proposal_id: int
    symbol: str
    kind: str
    detail: str


@dataclass(frozen=True, slots=True)
class TriggerView:
    trigger_id: int
    created_at: datetime  # aware UTC
    day: date  # the ET session
    kind: str  # regime | breaker | index_shock | name_move
    names: tuple[str, ...]
    detail: str


def _path() -> Path:
    url = get_config().db_url_abs()
    return Path(url[len("sqlite:///") :] if url.startswith("sqlite:///") else url)


def _rows(sql: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    """The query's rows on a read-only connection; no file, or an unreadable one, is no rows."""
    path = _path()
    if not path.exists():
        return []
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()
    except Exception:
        log.warning("mastermind: the trading database could not be read", exc_info=True)
        return []


def _day(raw: object) -> date:
    return date.fromisoformat(str(raw)[:10])


def blocked_lots(day: date) -> list[BlockedLot]:
    """The lots Python blocked or trimmed on ET *day*, in id order."""
    marks = ",".join("?" * len(_NOT_BLOCKED))
    rows = _rows(
        "SELECT id, underlying, kind, regime, deterministic_contracts, sent_contracts, reason "
        f"FROM sizing_actions WHERE action_day = ? AND kind NOT IN ({marks}) ORDER BY id",
        (day.isoformat(), *_NOT_BLOCKED),
    )
    try:
        return [
            BlockedLot(int(i), str(u).upper(), str(k), str(r), int(det), int(sent), str(why or ""))
            for i, u, k, r, det, sent, why in rows
        ]
    except Exception:
        log.warning("mastermind: unreadable sizing rows", exc_info=True)
        return []


def open_repairs(day: date) -> list[RepairItem]:
    """The repair proposals built on ET *day* that nobody has decided, in id order."""
    rows = _rows(
        "SELECT id, symbol, kind, detail FROM repair_proposals "
        "WHERE day = ? AND status = 'pending' ORDER BY id",
        (day.isoformat(),),
    )
    try:
        return [RepairItem(int(i), str(s).upper(), str(k), str(d or "")) for i, s, k, d in rows]
    except Exception:
        log.warning("mastermind: unreadable repair rows", exc_info=True)
        return []


def held_names() -> list[str]:
    """The underlyings of the newest portfolio snapshot's open positions, upper-cased, sorted."""
    rows = _rows(
        "SELECT positions FROM portfolio_snapshots ORDER BY captured_at DESC, id DESC LIMIT 1"
    )
    if not rows:
        return []
    try:
        out = {
            str(p.get("underlying") or p.get("symbol") or "").upper()
            for p in json.loads(rows[0][0])
            if p.get("position")
        }
    except Exception:
        log.warning("mastermind: unreadable positions", exc_info=True)
        return []
    return sorted(n for n in out if n)


def last_close(symbol: str, on_or_before: date) -> tuple[date, float] | None:
    """``(day, close)`` of the newest settled bar of *symbol* on or before *on_or_before*."""
    rows = _rows(
        "SELECT obs_date, close FROM price_history WHERE symbol = ? AND obs_date <= ? "
        "ORDER BY obs_date DESC LIMIT 1",
        (symbol.upper(), on_or_before.isoformat()),
    )
    try:
        return (_day(rows[0][0]), float(rows[0][1])) if rows else None
    except Exception:
        log.warning("mastermind: unreadable close for %s", symbol, exc_info=True)
        return None


def closes(symbol: str, since: date) -> list[tuple[date, float]]:
    """``(day, close)`` of *symbol*'s settled bars from *since* on, ascending."""
    rows = _rows(
        "SELECT obs_date, close FROM price_history WHERE symbol = ? AND obs_date >= ? "
        "ORDER BY obs_date",
        (symbol.upper(), since.isoformat()),
    )
    try:
        return [(_day(d), float(c)) for d, c in rows]
    except Exception:
        log.warning("mastermind: unreadable closes for %s", symbol, exc_info=True)
        return []


def stored_iv(symbol: str) -> float | None:
    """The newest stored implied volatility of *symbol* that passed the sanity check, as a
    decimal (0.40 is 40%)."""
    rows = _rows(
        "SELECT iv FROM iv_history WHERE symbol = ? AND flagged IS NOT 1 "
        "ORDER BY obs_date DESC LIMIT 1",
        (symbol.upper(),),
    )
    try:
        return float(rows[0][0]) if rows else None
    except Exception:
        log.warning("mastermind: unreadable IV for %s", symbol, exc_info=True)
        return None


def atr14(symbol: str) -> float | None:
    """Wilder's ATR-14 over *symbol*'s last 60 settled bars; None under 15 bars."""
    rows = _rows(
        "SELECT high, low, close FROM price_history WHERE symbol = ? "
        "ORDER BY obs_date DESC LIMIT ?",
        (symbol.upper(), _ATR_BARS),
    )
    if len(rows) < _ATR_MIN_BARS:
        return None
    try:
        # imported here: the idle amendment poll reads this module and must stay light (R-C7)
        import pandas as pd

        from src.analytics.technicals import atr14_series

        frame = pd.DataFrame(rows[::-1], columns=["high", "low", "close"], dtype=float)
        value = float(atr14_series(frame["high"], frame["low"], frame["close"]).iloc[-1])
    except Exception:
        log.warning("mastermind: no ATR for %s", symbol, exc_info=True)
        return None
    return value if value > 0 else None  # a NaN compares false


def regimes() -> dict[str, str]:
    """The stored effective regime per index (``{"SPY": "normal", "QQQ": "cautious"}``)."""
    rows = _rows("SELECT value FROM system_settings WHERE key = ?", (REGIME_KEY,))
    if not rows:
        return {}
    try:
        state = json.loads(rows[0][0])
        return {index.upper(): str(state[index]["effective"]) for index in ("spy", "qqq")}
    except Exception:
        log.warning("mastermind: unreadable regime state", exc_info=True)
        return {}


def triggers_after(trigger_id: int) -> list[TriggerView]:
    """The intraday triggers recorded after *trigger_id* (``mastermind_triggers``), in id order."""
    rows = _rows(
        "SELECT id, created_at, day, kind, names, detail FROM mastermind_triggers "
        "WHERE id > ? ORDER BY id",
        (int(trigger_id),),
    )
    try:
        return [
            TriggerView(
                trigger_id=int(i),
                created_at=datetime.fromisoformat(str(at)).replace(tzinfo=UTC),
                day=_day(day),
                kind=str(kind),
                names=tuple(str(n).upper() for n in json.loads(names or "[]")),
                detail=str(detail or ""),
            )
            for i, at, day, kind, names, detail in rows
        ]
    except Exception:
        log.warning("mastermind: unreadable triggers", exc_info=True)
        return []


def trigger_kinds(trigger_ids: Iterable[int]) -> dict[int, str]:
    """The kind (``regime`` | ``breaker`` | ``index_shock`` | ``name_move``) of each trigger in
    *trigger_ids* that ``mastermind_triggers`` holds; an unreadable table is an empty map."""
    ids = sorted({int(i) for i in trigger_ids})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    rows = _rows(f"SELECT id, kind FROM mastermind_triggers WHERE id IN ({marks})", tuple(ids))
    return {int(i): str(kind) for i, kind in rows}
