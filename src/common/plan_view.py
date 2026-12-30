"""The trading path's only view of the Mastermind's plan (Mastermind B2 Task 5; spec §12).

``data/mastermind.db`` opened ``mode=ro`` with plain SQL; imports only ``src.common.config`` (the
``value_view`` / ``hedge_view`` pattern), so the sender, the executor and the hedge package may
read it and nothing else of the Mastermind. Every function returns validated, clamped integers,
enums and letters **for today's ET date** only: a plan never carries over (§9.1). Only a plan
row written by the Claude CLI (``backend == "cli"``) and not failed is read: an Ollama-written,
failed or missing plan returns nothing, which means the deterministic system (§3 line 7, §9.3).
Nothing here raises: an unreadable file reads as no plan.

It is re-read at send time (``src/execution/approval.py``): a plan built at 17:30 applies at
15:00 the next day under a possibly different regime.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
STANCES = ("add", "hold", "no_adds", "reduce")
NO_BUY = "N"
HP_LETTERS = frozenset("ABCDEFGH")


@dataclass(frozen=True, slots=True)
class PlanCap:
    """One name's plan item for today, as the trading path may read it.

    ``cap`` is the most contracts of new cash-secured puts the item allows on the name today:
    ``0`` for ``no_adds`` and ``reduce``, the clamped ``max_new_lots`` for ``hold``, ``None`` for
    ``add`` (recorded for R0 and no effect, §9.3). ``brief_id`` names the row it came from."""

    stance: str
    cap: int | None
    brief_id: int


def _path() -> Path:
    url = get_config().mastermind_db_url_abs()
    return Path(url[len("sqlite:///") :] if url.startswith("sqlite:///") else url)


def _today(now: datetime | None) -> date:
    at = now or datetime.now(UTC)
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(_ET).date()


def _connect() -> sqlite3.Connection | None:
    path = _path()
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def _plain_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _cap(stance: str, lots: int, limit: int) -> int | None:
    if stance in ("no_adds", "reduce"):
        return 0
    if stance == "hold":
        return max(0, min(lots, limit))
    return None


def csp_caps(symbols: Iterable[str], now: datetime | None = None) -> dict[str, PlanCap]:
    """Today's plan cap per name in *symbols* (upper-cased keys); a name with no valid CLI item
    today is absent. The newest item wins (an amendment supersedes the brief)."""
    wanted = {s.upper() for s in symbols if s}
    if not wanted:
        return {}
    day = _today(now).isoformat()
    limit = int(get_config().mastermind.max_new_lots)
    try:
        con = _connect()
        if con is None:
            return {}
        with con:
            rows = con.execute(
                "SELECT i.symbol, i.stance, i.max_new_lots, i.brief_id "
                "FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
                "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0 "
                "ORDER BY b.created_at, b.id, i.id",
                (day, day),
            ).fetchall()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no plan cap", exc_info=True)
        return {}
    out: dict[str, PlanCap] = {}
    for symbol, stance, lots, brief_id in rows:
        sym = str(symbol).upper()
        if sym not in wanted or stance not in STANCES or not _plain_int(lots) or lots < 0:
            continue
        if not _plain_int(brief_id):
            continue
        out[sym] = PlanCap(stance, _cap(stance, lots, limit), brief_id)  # later rows win
    return out


def csp_cap(symbol: str, now: datetime | None = None) -> PlanCap | None:
    """``csp_caps`` for one name."""
    return csp_caps([symbol], now).get(symbol.upper())


def amended_since(symbol: str, since: datetime) -> bool:
    """True when a CLI amendment for today that did not fail, written after *since* (aware or
    naive UTC), names *symbol* (the 20-minute pause ends early once it has, §9.1). False when
    unreadable."""
    at = since if since.tzinfo else since.replace(tzinfo=UTC)
    stamp = at.astimezone(UTC).replace(tzinfo=None).isoformat(sep=" ")
    day = _today(at).isoformat()
    try:
        con = _connect()
        if con is None:
            return False
        with con:
            rows = con.execute(
                "SELECT names FROM mm_briefs WHERE kind = 'amend' AND day = ? AND backend = 'cli' "
                "AND failed = 0 AND created_at > ?",
                (day, stamp),
            ).fetchall()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no amendment seen", exc_info=True)
        return False
    sym = symbol.upper()
    for (names,) in rows:
        try:
            listed = json.loads(names) if isinstance(names, str) else []
        except ValueError:
            continue
        if isinstance(listed, list) and sym in {str(n).upper() for n in listed}:
            return True
    return False


def amend_budget_spent(day: date) -> bool:
    """True when plan day *day* has no intraday amendment left (the governor's own rule, read here
    with plain SQL as ``brief_view.amend_budget_spent`` does for the launcher): the sender's pause
    waits for an amendment, and none can come. False when unreadable, which keeps the pause."""
    try:
        con = _connect()
        if con is None:
            return False
        with con:
            rows = con.execute(
                "SELECT trigger_ids FROM mm_briefs WHERE kind = 'amend' AND day = ?",
                (day.isoformat(),),
            ).fetchall()
        con.close()
        cfg = get_config().mastermind
        caused = sum(1 for (raw,) in rows if raw and json.loads(raw))
        return len(rows) >= cfg.amendments_per_day or caused >= cfg.intraday_amendments_per_day
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: the pause stands", exc_info=True)
        return False


def hp_amended_since(menu_id: int, since: datetime, now: datetime | None = None) -> bool:
    """True when a CLI amendment for today's ET date that did not fail, written after *since*
    (aware or naive UTC), carried a letter for paper put budget menu *menu_id* (the hedge side sends
    within a set time of one, spec §10.7). False when there is none or the file is unreadable."""
    at = since if since.tzinfo else since.replace(tzinfo=UTC)
    stamp = at.astimezone(UTC).replace(tzinfo=None).isoformat(sep=" ")
    day = _today(now).isoformat()
    try:
        con = _connect()
        if con is None:
            return False
        with con:
            row = con.execute(
                "SELECT 1 FROM mm_hp_letters h JOIN mm_briefs b ON b.id = h.brief_id "
                "WHERE h.day = ? AND h.menu_id = ? AND b.kind = 'amend' AND b.backend = 'cli' "
                "AND b.failed = 0 AND b.created_at > ? LIMIT 1",
                (day, int(menu_id), stamp),
            ).fetchone()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no amendment letter seen", exc_info=True)
        return False
    return row is not None


def hp_letter(menu_id: int, letters: Collection[str], now: datetime | None = None) -> str:
    """Claude's letter for today's paper put budget menu *menu_id*: one of *letters* (the menu's
    own letters, as the hedge package holds them), else ``"N"`` (no buy, the default). Anything
    else (another menu, another day, a non-CLI or failed row, an unknown letter) is ``"N"``."""
    allowed = {x for x in letters if x in HP_LETTERS}
    day = _today(now).isoformat()
    try:
        con = _connect()
        if con is None:
            return NO_BUY
        with con:
            row = con.execute(
                "SELECT h.letter FROM mm_hp_letters h JOIN mm_briefs b ON b.id = h.brief_id "
                "WHERE h.day = ? AND h.menu_id = ? AND b.backend = 'cli' AND b.failed = 0 "
                "ORDER BY b.created_at DESC, h.id DESC LIMIT 1",
                (day, int(menu_id)),
            ).fetchone()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no buy", exc_info=True)
        return NO_BUY
    letter = str(row[0]) if row and row[0] is not None else NO_BUY
    return letter if letter in allowed else NO_BUY
