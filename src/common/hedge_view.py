"""Everyone else's read-only window onto the hedge book (risk-envelope Task 33; spec §3.10.9, H9).

The trading database file opened ``mode=ro`` with plain SQL over the ``hedge_*`` tables, the
``spreads_view`` / ``value_view`` pattern. It imports only ``src.common.config`` and the standard
library, so the Rules Engine (the clash rules), ``get_positions`` (dropping hedge contracts by
``conId``), the circuit breakers (the daily leg, net) and the envelope (the net measures) may read
it without importing ``src.hedge``. Only ``src/hedge/`` writes these tables.

* ``open_hedges()`` -> the open positions (contracts from the fills: an opening buy adds, a sale,
  a settlement or a lapse subtracts) plus any opening order still working (0 contracts, its legs
  held for the clash rules). ``None`` when the file exists but cannot be read (callers fail
  closed); an empty list when it, or the tables, do not exist yet (no hedge was ever placed).
  ``source`` (Mastermind B2 Task 20, R-G7) tells the bridge's positions from Claude's paper put
  budget's (HP): a position whose id starts ``hp`` is HP's. Every reader that is not the bridge's
  own budget or HP's own budget keeps ``"all"``: every hedge leg is a hedge leg.
* ``hedge_con_ids()`` -> the ``conId`` of every leg in ``open_hedges()``.
* ``marks_today(day)`` / ``pnl_today(day)`` -> the day's marks and the book's P&L for the ET day
  (latest mark today less the latest before it, plus the day's cash flows), signed.
* ``spend()`` -> premium paid less received over every fill (the H3 net premium); ``source``
  as for ``open_hedges``.
* ``hp_buys()`` -> the ET day of each HP opening order that spent a unit (HP's pace and bank).
* ``hp_menu(send_day)`` -> Claude's paper put budget's menu for a session as plain data (the
  brief's prompt block); ``hp_state_view()`` -> HP's stored state (``started_on``, ``record_only``,
  ``reason``) from its ``system_settings`` row.
* ``latest_programme()`` -> the bridge programme's latest row as a plain mapping.
* ``leg_quotes(con_ids)`` -> each contract's newest captured quote (the envelope's net lines).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_WORKING = ("submitted", "working")  # "partial" is final: part filled, the rest cancelled
_EPS = 1e-9
HP_ID_PREFIX = "hp"  # Claude's paper put budget's hedge ids (``hp<YYYYMMDD>-<hex>``); the bridge's start ``h2``

Source = Literal["all", "bridge", "hp"]


def is_hp(hedge_id: str) -> bool:
    """True for a position of Claude's paper put budget (R-G7): its id starts ``hp``."""
    return str(hedge_id).startswith(HP_ID_PREFIX)


def _of_source(hedge_id: str, source: Source) -> bool:
    return source == "all" or is_hp(hedge_id) == (source == "hp")


@dataclass(frozen=True, slots=True)
class OpenLeg:
    action: str  # BUY (long) | SELL (a vertical's short leg)
    right: str
    strike: float
    expiry: date
    con_id: int | None


@dataclass(frozen=True, slots=True)
class OpenHedge:
    """One hedge position: ``contracts`` open now (0 for an opening still working), ``cost`` the
    open contracts' premium at cost in dollars, ``working`` True while an order on it works."""

    hedge_id: str
    instrument: str
    kind: str
    legs: tuple[OpenLeg, ...]
    contracts: float
    multiplier: int
    cost: float
    opened_on: date | None
    working: bool = False

    @property
    def expiry(self) -> date | None:
        return min((leg.expiry for leg in self.legs), default=None)


def _path() -> Path | None:
    url = get_config().db_url_abs()
    if not url.startswith("sqlite:///"):
        return None
    return Path(url[len("sqlite:///") :])


def connect() -> sqlite3.Connection | None:
    """A read-only connection to the trading database, or None when the file does not exist."""
    path = _path()
    if path is None or not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _tables(con: sqlite3.Connection) -> set[str]:
    return {
        r[0]
        for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        if str(r[0]).startswith("hedge_")
    }


def _day(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _et_day(raw: Any) -> date | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw)).replace(tzinfo=UTC).astimezone(_ET).date()
    except ValueError:
        return None


def _legs(raw: Any) -> tuple[OpenLeg, ...]:
    try:
        items = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return ()
    out: list[OpenLeg] = []
    for it in items:
        exp = _day(it.get("expiry"))
        if exp is None:
            continue
        cid = it.get("con_id")
        out.append(
            OpenLeg(
                action=str(it.get("action", "BUY")).upper(),
                right=str(it.get("right", "P")).upper()[:1],
                strike=float(it.get("strike") or 0.0),
                expiry=exp,
                con_id=int(cid) if cid else None,
            )
        )
    return tuple(out)


def _read(fn: Any) -> Any:
    """Run *fn(con)* on a read-only connection. ``[]``-style empty results when the file or the
    tables are missing (``fn`` receives None); None when the file cannot be read."""
    try:
        con = connect()
    except sqlite3.Error:
        log.warning("hedge_view: the trading database could not be opened", exc_info=True)
        return None
    if con is None:
        return fn(None)
    try:
        if not {"hedge_orders", "hedge_fills"} <= _tables(con):
            return fn(None)
        return fn(con)
    except sqlite3.Error:
        log.warning("hedge_view: the hedge tables could not be read", exc_info=True)
        return None
    finally:
        con.close()


def _open(con: sqlite3.Connection | None, source: Source = "all") -> list[OpenHedge]:
    if con is None:
        return []
    orders = con.execute(
        "SELECT hedge_id, instrument, intent, kind, multiplier, legs, state, created_at "
        "FROM hedge_orders ORDER BY id"
    ).fetchall()
    fills = con.execute("SELECT hedge_id, qty, cash FROM hedge_fills").fetchall()
    qty: dict[str, float] = {}
    bought: dict[str, float] = {}
    paid: dict[str, float] = {}
    for hid, q, cash in fills:
        qty[hid] = qty.get(hid, 0.0) + float(q)
        if float(q) > 0:
            bought[hid] = bought.get(hid, 0.0) + float(q)
            paid[hid] = paid.get(hid, 0.0) - float(cash)
    opening: dict[str, tuple[Any, ...]] = {}
    working: set[str] = set()
    for hid, instrument, intent, kind, mult, legs, state, created in orders:
        if intent == "open" and hid not in opening:
            opening[hid] = (instrument, kind, mult, legs, created)
        if state in _WORKING:
            working.add(hid)
    out: list[OpenHedge] = []
    for hid, (instrument, kind, mult, legs, created) in opening.items():
        if not _of_source(hid, source):
            continue
        n = qty.get(hid, 0.0)
        if n <= _EPS and hid not in working:
            continue
        unit = paid.get(hid, 0.0) / bought[hid] if bought.get(hid) else 0.0
        out.append(
            OpenHedge(
                hedge_id=hid,
                instrument=str(instrument).upper(),
                kind=str(kind),
                legs=_legs(legs),
                contracts=max(0.0, n),
                multiplier=int(mult or 100),
                cost=max(0.0, n) * unit,
                opened_on=_et_day(created),
                working=hid in working,
            )
        )
    return out


def open_hedges(*, source: Source = "all") -> list[OpenHedge] | None:
    """The open hedge positions and working openings (*source*: the bridge's, HP's or all); None
    when the database cannot be read."""
    return _read(lambda con: _open(con, source))


def hedge_con_ids() -> frozenset[int] | None:
    """Every leg ``conId`` of an open or working hedge; None when the database cannot be read."""
    book = open_hedges()
    if book is None:
        return None
    return frozenset(leg.con_id for h in book for leg in h.legs if leg.con_id)


def hedge_underlyings_open() -> frozenset[str] | None:
    """The instruments with an open or working hedge (the QQQ-route rule); None = unreadable."""
    book = open_hedges()
    if book is None:
        return None
    return frozenset(h.instrument for h in book)


def last_order_day() -> date | None:
    """The ET day of the newest hedge order (the protection-status line's "last fired"); None
    when there is none or the database cannot be read."""

    def run(con: sqlite3.Connection | None) -> date | None:
        if con is None:
            return None
        row = con.execute("SELECT MAX(created_at) FROM hedge_orders").fetchone()
        return _et_day(row[0]) if row else None

    return _read(run)


def spend(*, source: Source = "all") -> float | None:
    """Premium paid less premium received (sales, settlements) over every hedge fill of *source*
    (the bridge's, HP's or all), dollars."""

    def run(con: sqlite3.Connection | None) -> float:
        if con is None:
            return 0.0
        total = 0.0
        for hid, cash in con.execute("SELECT hedge_id, cash FROM hedge_fills").fetchall():
            if _of_source(str(hid), source):
                total += float(cash or 0.0)
        return -total

    return _read(run)


def hp_buys() -> list[date] | None:
    """The ET day of each HP opening order that spent a unit: one with a fill, or one still
    submitted or working (so a second buy is never sent while one works). An order that was
    cancelled or rejected with no fill spent none. None when the database cannot be read."""

    def run(con: sqlite3.Connection | None) -> list[date]:
        if con is None:
            return []
        out: list[date] = []
        for hid, created, state, filled in con.execute(
            "SELECT hedge_id, created_at, state, filled_qty FROM hedge_orders "
            "WHERE intent = 'open' ORDER BY id"
        ).fetchall():
            if not is_hp(str(hid)):
                continue
            if float(filled or 0.0) > _EPS or state in (*_WORKING, "filled", "partial"):
                day = _et_day(created)
                if day is not None:
                    out.append(day)
        return out

    return _read(run)


@dataclass(frozen=True, slots=True)
class HpItemView:
    """One lettered item of HP's menu as the brief shows it: every number Python's."""

    letter: str
    kind: str  # outright | vertical
    expiry: date | None
    dte: int  # days to expiry on the send day
    long_strike: float
    long_delta: float | None  # |delta|
    short_strike: float | None
    contracts: int  # the whole contracts one unit buys
    cost: float  # dollars
    payoff_10: float | None  # intrinsic payoff per premium dollar if the index falls 10%
    payoff_20: float | None  # ... 20%


@dataclass(frozen=True, slots=True)
class HpMenuView:
    id: int
    session_date: date | None
    send_day: date
    instrument: str
    unit_usd: float
    items: tuple[HpItemView, ...]  # empty: no item fits a unit that day


def _num(raw: Any) -> float | None:
    try:
        return None if raw is None else float(raw)
    except (TypeError, ValueError):
        return None


def _hp_item(raw: Any) -> HpItemView | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("letter"), str):
        return None
    legs = [leg for leg in raw.get("legs") or [] if isinstance(leg, dict)]
    long = next((leg for leg in legs if str(leg.get("action")).upper() == "BUY"), None)
    short = next((leg for leg in legs if str(leg.get("action")).upper() == "SELL"), None)
    strike = _num(long.get("strike")) if long is not None else None
    if strike is None:
        return None
    delta = _num(long.get("delta")) if long is not None else None
    ppd = raw.get("payoff_per_dollar")
    ppd = ppd if isinstance(ppd, dict) else {}
    return HpItemView(
        letter=raw["letter"],
        kind=str(raw.get("kind") or ""),
        expiry=_day(raw.get("expiry")),
        dte=int(_num(raw.get("dte")) or 0),
        long_strike=strike,
        long_delta=None if delta is None else abs(delta),
        short_strike=_num(short.get("strike")) if short is not None else None,
        contracts=int(_num(raw.get("contracts")) or 0),
        cost=_num(raw.get("cost")) or 0.0,
        payoff_10=_num(ppd.get("S10")),
        payoff_20=_num(ppd.get("S20")),
    )


def hp_menu(send_day: date) -> HpMenuView | None:
    """HP's newest menu for the session *send_day* (``hedge_hp_menus``), or None when none was
    built (HP off, or the capture did not run) or the database cannot be read."""

    def run(con: sqlite3.Connection | None) -> HpMenuView | None:
        if con is None or "hedge_hp_menus" not in _tables(con):
            return None
        row = con.execute(
            "SELECT id, session_date, send_day, instrument, unit_usd, items FROM hedge_hp_menus "
            "WHERE send_day = ? ORDER BY id DESC LIMIT 1",
            (send_day.isoformat(),),
        ).fetchone()
        if row is None:
            return None
        try:
            raw = json.loads(row[5]) if isinstance(row[5], str) else (row[5] or [])
        except ValueError:
            raw = []
        items = tuple(it for it in (_hp_item(x) for x in raw) if it is not None)
        return HpMenuView(
            id=int(row[0]),
            session_date=_day(row[1]),
            send_day=_day(row[2]) or send_day,
            instrument=str(row[3]).upper(),
            unit_usd=float(row[4] or 0.0),
            items=items,
        )

    return _read(run)


def hp_state_view() -> dict[str, Any] | None:
    """HP's stored state as a plain mapping (``started_on`` a date or None, ``record_only``,
    ``reason``); None when HP has no stored state or it cannot be read."""

    def run(con: sqlite3.Connection | None) -> dict[str, Any] | None:
        if con is None:
            return None
        row = con.execute("SELECT value FROM system_settings WHERE key = 'hp_state'").fetchone()
        if not row or not row[0]:
            return None
        try:
            data = json.loads(row[0])
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        return {
            "started_on": _day(data.get("started_on")),
            "record_only": bool(data.get("record_only", True)),
            "reason": str(data.get("reason") or ""),
        }

    return _read(run)


def marks_today(day: date) -> list[dict[str, Any]] | None:
    """The marks stored for ET *day*, latest per position: ``hedge_id``, ``mark``, ``value``,
    ``contracts``, ``source``. None when unreadable."""

    def run(con: sqlite3.Connection | None) -> list[dict[str, Any]]:
        if con is None or "hedge_marks" not in _tables(con):
            return []
        rows = con.execute(
            "SELECT hedge_id, mark, value, contracts, source, marked_at FROM hedge_marks "
            "WHERE session_date = ? ORDER BY marked_at, id",
            (day.isoformat(),),
        ).fetchall()
        latest: dict[str, dict[str, Any]] = {}
        for hid, mark, value, contracts, source, _at in rows:
            latest[hid] = {
                "hedge_id": hid,
                "mark": float(mark),
                "value": float(value),
                "contracts": float(contracts),
                "source": source,
            }
        return list(latest.values())

    return _read(run)


def pnl_today(day: date) -> float | None:
    """The hedge book's P&L on ET *day*, signed (a gain is positive): for every position, its
    latest mark today (0 once closed today) less its latest mark before today (0 if opened today),
    plus the cash its fills moved today. None when the database cannot be read."""

    def run(con: sqlite3.Connection | None) -> float:
        if con is None:
            return 0.0
        has_marks = "hedge_marks" in _tables(con)
        start = (
            datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC).replace(tzinfo=None)
        )
        end = start + timedelta(days=1)
        flows: dict[str, float] = {}
        for hid, cash in con.execute(
            "SELECT hedge_id, cash FROM hedge_fills WHERE filled_at >= ? AND filled_at < ?",
            (start.isoformat(sep=" "), end.isoformat(sep=" ")),
        ).fetchall():
            flows[hid] = flows.get(hid, 0.0) + float(cash)
        today: dict[str, float] = {}
        before: dict[str, float] = {}
        if has_marks:
            for hid, value, sday in con.execute(
                "SELECT hedge_id, value, session_date FROM hedge_marks "
                "WHERE session_date <= ? ORDER BY session_date, marked_at, id",
                (day.isoformat(),),
            ).fetchall():
                if _day(sday) == day:
                    today[hid] = float(value)
                else:
                    before[hid] = float(value)
        open_now = {h.hedge_id for h in _open(con) if h.contracts > _EPS}
        total = 0.0
        for hid in set(flows) | set(today) | set(before):
            if hid in before and hid not in today and hid in open_now and hid not in flows:
                continue  # not marked yet today: no move to report
            cur = today.get(hid, 0.0) if hid in open_now else 0.0
            total += cur - before.get(hid, 0.0) + flows.get(hid, 0.0)
        return total

    return _read(run)


def latest_programme() -> dict[str, Any] | None:
    """The bridge programme's latest row (``state``, ``instrument``, ``started_on``, ``nlv0`` ...),
    or None when there is none or it cannot be read."""

    def run(con: sqlite3.Connection | None) -> dict[str, Any] | None:
        if con is None or "hedge_programme" not in _tables(con):
            return None
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT * FROM hedge_programme ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row is not None else None

    return _read(run)


def leg_quotes(con_ids: list[int]) -> dict[int, dict[str, Any]] | None:
    """The newest captured quote (``hedge_quotes``) of each contract: ``spot``, ``iv``, ``mid``,
    ``session_date``. None when unreadable; contracts never captured are absent."""
    wanted = sorted({int(c) for c in con_ids if c})

    def run(con: sqlite3.Connection | None) -> dict[int, dict[str, Any]]:
        if con is None or not wanted or "hedge_quotes" not in _tables(con):
            return {}
        cols = {r[1] for r in con.execute("PRAGMA table_info(hedge_quotes)")}
        iv = "iv" if "iv" in cols else "NULL"
        marks = ",".join("?" for _ in wanted)
        out: dict[int, dict[str, Any]] = {}
        for cid, spot, ivv, mid, sday in con.execute(
            f"SELECT con_id, spot, {iv}, mid, session_date FROM hedge_quotes "
            f"WHERE con_id IN ({marks}) ORDER BY captured_at, id",
            wanted,
        ).fetchall():
            out[int(cid)] = {"spot": spot, "iv": ivv, "mid": mid, "session_date": _day(sday)}
        return out

    return _read(run)
