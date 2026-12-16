"""The wheel's read-only window onto the spreads book's P&L (risk-envelope Task 6, spec §3.2c).

``data/spreads.db`` opened ``mode=ro`` with plain SQL, the ``value_view`` pattern. It imports
nothing from the spreads package and no enrichment, so the execution path (the circuit
breakers' daily loss leg) may import it; ``tests/test_web_fence.py`` keeps it the one reader of
that file outside ``src/api/`` and the book itself.

Only the book's real modes count (ruling P12): ``paper`` and ``live`` rows are positions IBKR
holds or held; ``shadow`` and ``baseline`` rows are simulated and never reach the account.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
REAL_MODES = ("paper", "live")


@dataclass(frozen=True, slots=True)
class OpenSpreadLeg:
    """One leg of a spread the book holds at the broker: ``qty`` is signed contracts, negative for the
    short leg and positive for the long wing (Run 2 foundations Task 20, the P8 position audit)."""

    underlying: str
    right: str  # "P" or "C"
    strike: float
    expiry: date
    qty: float


@dataclass(frozen=True, slots=True)
class DayPlanRecord:
    """One stored daily plan (``spread_day_plans``), plain values: the day, whether the brief
    failed, the model that wrote it (``ollama:<model>`` for the local fallback), its bias and its
    skip conditions (Run 2 foundations Task 28, the free-stream scoring)."""

    day: date
    failed: bool
    model: str
    bias: str | None
    skip_conditions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GexView:
    """The newest stored SPY gamma-exposure map (``gex_maps``), plain values (Mastermind B1 Task 8).
    ``as_of`` is aware UTC; the levels are in SPY units, ``net_gex`` in the GEX source's units."""

    session_date: date
    as_of: datetime
    spot: float
    net_gex: float
    regime: str
    flip: float | None
    call_wall: float | None
    put_wall: float | None
    expected_move: float | None


def _path() -> Path | None:
    url = get_config().spreads_db_url_abs()
    if not url.startswith("sqlite:///"):
        return None
    return Path(url[len("sqlite:///") :])


def db_path() -> Path | None:
    """The spreads book's database file (from the config), or None when it is not a SQLite file.
    No connection is opened. The EOD backup (``src/storage/maintenance.py``) snapshots the file
    through this accessor, so this module stays the one place outside ``src/api/`` and the book
    that resolves the file's path (``tests/test_web_fence.py``)."""
    return _path()


def connect() -> sqlite3.Connection | None:
    """A read-only connection to spreads.db, or None when the file does not exist."""
    path = _path()
    if path is None or not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _et_day(raw: str | None) -> date | None:
    if not raw:
        return None
    return datetime.fromisoformat(raw).replace(tzinfo=UTC).astimezone(_ET).date()


def heartbeat_at() -> datetime | None:
    """When the spreads service last beat (aware UTC), from ``spread_flags[heartbeat]``: the watchdog's
    liveness read (audit A13-F04). None when the file or the row is missing, or on any read error."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return None
    try:
        row = con.execute("SELECT value FROM spread_flags WHERE key = 'heartbeat'").fetchone()
        if row is None:
            return None
        at = datetime.fromisoformat(str(json.loads(row[0])["at"]))
        return at if at.tzinfo else at.replace(tzinfo=UTC)
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        log.warning("spreads_view: the spreads heartbeat could not be read", exc_info=True)
        return None
    finally:
        con.close()


def pnl_today(day: date) -> float | None:
    """The spreads book's P&L on ET *day* in its real modes: the realised P&L of spreads closed
    that day (and of the part already closed of one still open), plus (entry credit − latest
    mid debit) × 100 × contracts still open. None when the file is missing or unreadable."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return None
    # Rows that can matter to *day*: anything still open, or opened since the day before.
    since = (
        datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC) - timedelta(days=1)
    ).replace(tzinfo=None)
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(spread_positions)")}
        if not cols:
            return 0.0  # an empty database: nothing has ever traded
        mark = "last_mid_debit" if "last_mid_debit" in cols else "NULL"
        rows = con.execute(
            "SELECT status, opened_at, closed_at, realized_pnl_usd, entry_credit, contracts, "
            f"{mark} FROM spread_positions WHERE mode IN (?, ?) "
            "AND (status IN ('open', 'expiring') OR opened_at >= ?)",
            (*REAL_MODES, since.isoformat(sep=" ")),
        ).fetchall()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be read", exc_info=True)
        return None
    finally:
        con.close()
    total = 0.0
    for status, opened_at, closed_at, realized, credit, contracts, last in rows:
        if status == "closed":
            if _et_day(closed_at) == day:
                total += float(realized or 0.0)
            continue
        if _et_day(opened_at) == day:
            total += float(realized or 0.0)  # the part of a 0DTE spread already closed today
        if last is not None:
            total += (float(credit) - float(last)) * 100.0 * int(contracts)
    return total


def pnl_between(start: date, end: date) -> float | None:
    """The spreads book's P&L in its real modes over the ET days *start* to *end* inclusive (the
    scoreboard's by-book figure, Run 2 foundations Task 13): the realised P&L of every spread
    closed in the range, plus, for a spread opened in the range and still open, the part already
    closed and (entry credit - latest mid debit) x 100 x contracts open. None when the file is
    unreadable; 0.0 when it does not exist or holds no spread (nothing ever traded)."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return 0.0
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(spread_positions)")}
        if not cols:
            return 0.0
        mark = "last_mid_debit" if "last_mid_debit" in cols else "NULL"
        rows = con.execute(
            "SELECT status, opened_at, closed_at, realized_pnl_usd, entry_credit, contracts, "
            f"{mark} FROM spread_positions WHERE mode IN (?, ?)",
            REAL_MODES,
        ).fetchall()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be read", exc_info=True)
        return None
    finally:
        con.close()
    total = 0.0
    for status, opened_at, closed_at, realized, credit, contracts, last in rows:
        if status == "closed":
            closed = _et_day(closed_at)
            if closed is not None and start <= closed <= end:
                total += float(realized or 0.0)
            continue
        opened = _et_day(opened_at)
        if opened is None or not (start <= opened <= end):
            continue
        total += float(realized or 0.0)
        if last is not None:
            total += (float(credit) - float(last)) * 100.0 * int(contracts)
    return total


def day_plans() -> list[DayPlanRecord] | None:
    """Every stored daily plan, oldest first (Run 2 foundations Task 28). None when the file is
    missing or unreadable (so "no plans" and "cannot tell" differ); empty when it holds none."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return None
    try:
        rows = con.execute(
            "SELECT day, failed, model, plan FROM spread_day_plans ORDER BY day"
        ).fetchall()
    except sqlite3.Error:
        log.warning("spreads_view: the day plans could not be read", exc_info=True)
        return None
    finally:
        con.close()
    out: list[DayPlanRecord] = []
    for day, failed, model, raw in rows:
        corrupt = False
        try:
            plan = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            # review M8: one unreadable row must not stop the scorer; it reads as a failed plan
            # (counted missing, never scored) and the rest are still returned
            log.warning("spreads_view: the plan stored for %s is not valid JSON", day)
            plan, corrupt = {}, True
        if not isinstance(plan, dict):
            plan = {}  # a failed brief stores no plan
        skips = plan.get("skip_conditions") or []
        bias = plan.get("bias")
        out.append(
            DayPlanRecord(
                day=date.fromisoformat(str(day)[:10]),
                failed=bool(failed) or corrupt,
                model=str(model or ""),
                bias=bias if isinstance(bias, str) else None,
                skip_conditions=tuple(str(x) for x in skips if isinstance(x, str)),
            )
        )
    return out


def open_legs() -> list[OpenSpreadLeg] | None:
    """Every leg the spreads book holds open in its real modes (``paper`` / ``live``; a simulated row
    never reaches the account): the short leg at ``-contracts`` and the long wing at ``+contracts``
    of every spread still ``open`` or ``expiring``, on ``spreads.underlying``. ``[]`` when the file
    or its table does not exist (nothing ever traded); None when it cannot be read. The position
    audit (``src/execution/position_audit.py``) reads it to explain the book's legs at the broker."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return []
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(spread_positions)")}
        if not cols:
            return []
        rows = con.execute(
            "SELECT side, expiry, short_strike, long_strike, contracts FROM spread_positions "
            "WHERE mode IN (?, ?) AND status IN ('open', 'expiring') AND contracts > 0",
            REAL_MODES,
        ).fetchall()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be read", exc_info=True)
        return None
    finally:
        con.close()
    underlying = str(get_config().spreads.underlying).upper()
    out: list[OpenSpreadLeg] = []
    for side, expiry, short_strike, long_strike, contracts in rows:
        try:
            day = date.fromisoformat(str(expiry)[:10])
        except ValueError:
            return None  # a row that cannot be dated: the audit must not guess
        right = "P" if str(side).lower().startswith("p") else "C"
        n = float(contracts)
        out.append(OpenSpreadLeg(underlying, right, float(short_strike), day, -n))
        out.append(OpenSpreadLeg(underlying, right, float(long_strike), day, n))
    return out


def latest_gex_map() -> GexView | None:
    """The newest ``gex_maps`` row (by session date, then capture time), or None when the file,
    the table or any row is missing or the file cannot be read (Mastermind B1 Task 8)."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("spreads_view: spreads.db could not be opened", exc_info=True)
        return None
    if con is None:
        return None
    try:
        row = con.execute(
            "SELECT session_date, as_of, spot, net_gex, regime, flip, call_wall, put_wall, "
            "expected_move FROM gex_maps ORDER BY session_date DESC, as_of DESC LIMIT 1"
        ).fetchone()
    except sqlite3.Error:
        log.debug("spreads_view: the gex map could not be read", exc_info=True)
        return None
    finally:
        con.close()
    if row is None:
        return None
    try:
        session_date = date.fromisoformat(str(row[0])[:10])
        as_of = datetime.fromisoformat(str(row[1])).replace(tzinfo=UTC)
    except ValueError:
        return None

    def _num(v: object) -> float | None:
        return float(v) if isinstance(v, int | float) else None

    return GexView(
        session_date=session_date,
        as_of=as_of,
        spot=float(row[2]),
        net_gex=float(row[3]),
        regime=str(row[4]),
        flip=_num(row[5]),
        call_wall=_num(row[6]),
        put_wall=_num(row[7]),
        expected_move=_num(row[8]),
    )
