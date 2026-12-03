"""The EVENTS (45 DAYS) fact block (Mastermind spec §8.3; Mastermind B1 Task 9, rulings R-C3, R-C4,
R-C6).

Read-only reporting tier: the static macro calendar, the third-Friday option expiries, each
named company's next earnings date (the earnings blackout's own source, ``fundamentals_cache``)
with the implied move and the last realised moves, ex-dividend dates, and any High-impact print
that is overdue. Consensus, forecast and previous come only from ``news.db`` ``econ_events``
(which holds about one week) and are read through the read-only engine and the shared queries,
imported inside the function. Nothing here writes a row or reaches a gate.

The implied move is ``IV30 x sqrt((days + 1) / 365)`` from the newest stored IV and is labelled
``[M] IV30 move, not a straddle``: it reads low near earnings, and says so.
"""

from __future__ import annotations

import logging
import math
import re
import statistics
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.analytics.fundamentals import get_fundamental_stats
from src.analytics.price_data import get_ohlcv
from src.common.config import get_config
from src.common.fact_types import DAILY, Fact, FactBlock
from src.common.macro_calendar import events_between
from src.common.market_hours import is_market_holiday, previous_session
from src.data.factory import get_earnings_history
from src.storage.db import session_scope
from src.storage.models import IVHistoryRow
from src.storage.price_history import load_bars

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
HORIZON_DAYS = 45
OVERDUE_AFTER = timedelta(minutes=30)  # R-C6: a High print this long past its time, no actual
_PAST_REPORTS = 8
_MAX_GAP_DAYS = 5  # a "before" or "after" close further than this from the report is a data hole
_SOURCE = "macro calendar, fundamentals cache, price_history, iv_history, news.db econ_events"

# MacroEvent.kind -> the news playbook keys and title words that identify the same release.
_PLAYBOOK_KEYS: dict[str, frozenset[str]] = {
    "FOMC": frozenset({"fomc_rate"}),
    "CPI": frozenset({"cpi", "core_cpi"}),
    "PPI": frozenset({"ppi"}),
    "NFP": frozenset({"nfp", "unemployment", "avg_hourly_earnings"}),
    "PCE": frozenset({"pce", "core_pce"}),
    "RETAIL": frozenset({"retail_sales"}),
}
_TITLE_WORDS: dict[str, tuple[str, ...]] = {
    "FOMC": ("fomc", "federal funds"),
    "CPI": ("cpi",),
    "PPI": ("ppi",),
    "NFP": ("non-farm", "nonfarm", "payroll"),
    "PCE": ("pce",),
    "RETAIL": ("retail sales",),
}
_KIND_ORDER = {"unresolved": 0, "macro": 1, "opex": 2, "earnings": 3, "exdiv": 4}
_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*")

# (symbol, ET day) -> that name's past-report moves and newest stored IV; one fetch a day.
_EARNINGS_CACHE: dict[tuple[str, date], tuple[list[float], float | None]] = {}


# --- pure helpers -----------------------------------------------------------------------------


def third_friday(year: int, month: int) -> date:
    """The third Friday of *month*."""
    first = date(year, month, 1)
    offset = (4 - first.weekday()) % 7  # Friday is weekday 4
    return first + timedelta(days=offset + 14)


def monthly_opex(start: date, end: date) -> list[date]:
    """Monthly option expiry days in ``start <= day <= end``: the third Friday of each month, or the
    session before it when the exchange is closed that Friday (Juneteenth, Good Friday)."""
    out: list[date] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        d = third_friday(y, m)
        if is_market_holiday(d):
            d = previous_session(d)
        if start <= d <= end:
            out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def implied_move_pct(iv: float, days_to_event: int) -> float:
    """``iv x sqrt((days + 1) / 365) x 100``: the move IV30 implies over the span to the report."""
    return iv * math.sqrt((days_to_event + 1) / 365.0) * 100.0


def realised_moves(closes: Mapping[date, float], report_dates: Sequence[date]) -> list[float]:
    """For each report date, ``|close after / close before - 1| x 100``: the before-close is the
    last session strictly before the report date and the after-close the first session strictly
    after it, so a report before the open and one after the close both sit inside the span. A date
    missing either close (or whose closes are more than five days away) is skipped."""
    days = sorted(closes)
    out: list[float] = []
    for rd in report_dates:
        before = next((d for d in reversed(days) if d < rd), None)
        after = next((d for d in days if d > rd), None)
        if before is None or after is None:
            continue
        if (rd - before).days > _MAX_GAP_DAYS or (after - rd).days > _MAX_GAP_DAYS:
            continue
        if closes[before] <= 0:
            continue
        out.append(abs(closes[after] / closes[before] - 1.0) * 100.0)
    return out


def _et_midnight_utc(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC)


def _month_day(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def _numbers(text: str | None) -> list[float]:
    if not text:
        return []
    out: list[float] = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return out


# --- per-name stored data ---------------------------------------------------------------------


def _name_history(symbol: str, today: date) -> tuple[list[float], float | None]:
    """The last realised earnings moves (percent) and the newest stored IV of *symbol*, cached per
    (symbol, ET day). Closes come from ``price_history`` (refreshed through ``get_ohlcv``)."""
    key = (symbol, today)
    if key in _EARNINGS_CACHE:
        return _EARNINGS_CACHE[key]
    moves: list[float] = []
    iv: float | None = None
    try:
        reports = get_earnings_history().past_report_dates(symbol, _PAST_REPORTS) or []
    except Exception:
        log.debug("event_facts: past report dates unreadable for %s", symbol, exc_info=True)
        reports = []
    if reports:
        try:
            get_ohlcv(symbol)  # tops the store up to the last settled session
        except Exception:
            log.debug("event_facts: get_ohlcv failed for %s", symbol, exc_info=True)
        closes = {b.obs_date: b.close for b in load_bars(symbol, 800)}
        moves = realised_moves(closes, reports)
    try:
        with session_scope() as sess:
            iv = sess.execute(
                select(IVHistoryRow.iv)
                .where(IVHistoryRow.symbol == symbol, IVHistoryRow.flagged.is_not(True))
                .order_by(IVHistoryRow.obs_date.desc())
                .limit(1)
            ).scalar_one_or_none()
    except Exception:
        log.debug("event_facts: IV unreadable for %s", symbol, exc_info=True)
    _EARNINGS_CACHE[key] = (moves, float(iv) if iv is not None else None)
    return _EARNINGS_CACHE[key]


def _earnings_fact(symbol: str, report: date, today: date) -> Fact:
    days = (report - today).days
    moves, iv = _name_history(symbol, today)
    vals: list[float] = [float(days)]
    if iv is not None and iv > 0:
        imp = implied_move_pct(iv, days)
        implied = f"implied {imp:.1f}% [M] IV30 move, not a straddle"
        vals.append(imp)
    else:
        implied = "implied n/a [M] IV30 move, not a straddle"
    if moves:
        med, top = statistics.median(moves), max(moves)
        history = f"last {len(moves)} realised moves median {med:.1f}%, max {top:.1f}%"
        vals += [float(len(moves)), med, top]
    else:
        history = "last 0 realised moves"
    text = f"{symbol} earnings {_month_day(report)} ({days} days): {implied}; {history}"
    return Fact(f"earnings.{symbol}", text, tuple(vals))


# --- the block --------------------------------------------------------------------------------


def _matches(
    kind: str, day: date, time_et: str, row_title: str, row_key: str | None, at: datetime
) -> bool:
    et = at.astimezone(_ET)
    if et.date() != day or f"{et:%H:%M}" != time_et:
        return False
    if row_key and row_key in _PLAYBOOK_KEYS.get(kind, frozenset()):
        return True
    title = row_title.lower()
    return any(w in title for w in _TITLE_WORDS.get(kind, ()))


def _econ_rows(now: datetime, end: date) -> tuple[list, bool]:  # noqa: ANN401 - EconEventView rows
    """Every ``news.db`` econ event from the look-back to *end*, and whether the file was read.
    News is imported here, inside the function (CLAUDE.md news rule 6): the read-only engine and
    the shared queries only, never the read-write session."""
    from src.news.store import queries
    from src.news.store.readonly import read_only_session

    lookback = max(1, int(get_config().news.actuals_lookback_days))
    start = now - timedelta(days=lookback)
    stop = _et_midnight_utc(end + timedelta(days=1))
    try:
        with read_only_session() as s:
            if s is None:
                return [], False
            return list(queries.econ_events_between(s, start, stop)), True
    except Exception:
        log.debug("event_facts: news.db econ events unreadable", exc_info=True)
        return [], False


def build_events_block(now: datetime, names: Sequence[str]) -> FactBlock:
    """The EVENTS (45 DAYS) block (prefix ``EV``). ``as_of`` is the start of *now*'s ET day; facts
    are sorted by date, then kind (an overdue print, a macro release, option expiry, earnings,
    ex-dividend)."""
    today = now.astimezone(_ET).date()
    end = today + timedelta(days=HORIZON_DAYS)
    rows: list[tuple[date, int, str, Fact]] = []
    notes: list[str] = []

    econ, econ_ok = _econ_rows(now, end)
    if not econ_ok:
        notes.append("news.db (consensus and overdue prints)")

    for ev in events_between(today, end):
        days = (ev.day - today).days
        vals: list[float] = [float(days)]
        extras: list[str] = []
        for r in econ:
            if not _matches(ev.kind, ev.day, ev.time_et, r.title, r.playbook_key, r.scheduled_at):
                continue
            bits = [
                f"{label} {v}"
                for label, v in (
                    ("consensus", r.consensus),
                    ("forecast", r.forecast),
                    ("previous", r.previous),
                )
                if v
            ]
            if bits:
                extras.append(f"{r.title}: " + ", ".join(bits))
                for v in (r.consensus, r.forecast, r.previous):
                    vals += _numbers(v)
        text = f"{_month_day(ev.day)} {ev.time_et} ET: {ev.kind} ({days} days)"
        if extras:
            text += "; " + "; ".join(extras)
        rows.append(
            (
                ev.day,
                _KIND_ORDER["macro"],
                f"macro.{ev.day.isoformat()}.{ev.kind}",
                Fact(f"macro.{ev.day.isoformat()}.{ev.kind}", text, tuple(vals)),
            )
        )

    for d in monthly_opex(today, end):
        days = (d - today).days
        key = f"opex.{d.isoformat()}"
        text = f"{_month_day(d)}: monthly options expiration ({days} days)"
        rows.append((d, _KIND_ORDER["opex"], key, Fact(key, text, (float(days),))))

    for name in dict.fromkeys(n.upper() for n in names):
        try:
            stats = get_fundamental_stats(name)
        except Exception:
            log.debug("event_facts: fundamentals unreadable for %s", name, exc_info=True)
            continue
        if stats.next_earnings is not None and today <= stats.next_earnings <= end:
            fact = _earnings_fact(name, stats.next_earnings, today)
            rows.append((stats.next_earnings, _KIND_ORDER["earnings"], fact.key, fact))
        exd = stats.ex_dividend_date
        if exd is not None and today <= exd <= end:
            days = (exd - today).days
            vals = [float(days)]
            text = f"{name} ex-dividend {_month_day(exd)} ({days} days)"
            if stats.dividend_per_share:
                text += f", ${stats.dividend_per_share:.2f} a share"
                vals.append(stats.dividend_per_share)
            key = f"exdiv.{name}"
            rows.append((exd, _KIND_ORDER["exdiv"], key, Fact(key, text, tuple(vals))))

    for r in econ:
        if r.impact != "High" or r.actual is not None or r.scheduled_at > now - OVERDUE_AFTER:
            continue
        if not r.expects_actual:  # minutes and speeches print no number (review I5)
            continue
        et = r.scheduled_at.astimezone(_ET)
        key = f"unresolved.{r.event_key}"
        # dated as the block's other lines are: undated, a print of last week reads as today's
        text = f"{_month_day(et.date())} {et:%H:%M} ET: {r.title}, no actual yet"
        rows.append((et.date(), _KIND_ORDER["unresolved"], key, Fact(key, text)))

    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return FactBlock(
        name="EVENTS (45 DAYS)",
        prefix="EV",
        facts=tuple(r[3] for r in rows),
        as_of=_et_midnight_utc(today),
        max_age=DAILY,
        source=_SOURCE,
        note=f"unavailable: {', '.join(notes)}" if notes else "",
    )
