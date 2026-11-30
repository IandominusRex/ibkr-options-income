"""The 08:45 ET pre-open check (Mastermind B2 Task 10; spec §9.1; plan R-C5).

Deterministic Python, no model decides a flag: whether a falsifier of today's plan fired (on the
pre-market price, else the last close), whether a High-impact release since the previous close
missed its consensus by more than its playbook tolerance, whether a planned name reports today,
and whether a planned name's pre-market price gapped more than ``gap_atr`` ATR14 from its last
close. A flag names the item it invalidates; the flagged names get one amendment, if the budget
allows and before ``amend_deadline``. What could not be read is recorded as unmeasured and never
fires.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pandas as pd

from src.analytics.fundamentals import get_fundamental_stats
from src.common import brief_view
from src.common.config import get_config
from src.common.market_hours import previous_session, session_close
from src.data.factory import get_intraday_price_provider
from src.mastermind import amend, governor, trading_read
from src.mastermind.plan import falsifier_state, level_symbol
from src.mastermind.store import MmCheckRow, mastermind_session
from src.news.playbook import load_playbook, parse_value
from src.news.schemas import EconEventView
from src.news.store.queries import econ_events_between
from src.news.store.readonly import read_only_session

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class Flag:
    symbol: str | None  # the name whose item it invalidates; None: the thesis, which names none
    cause: Literal["falsifier", "print", "earnings", "gap"]
    detail: str


# --------------------------------------------------------------------------- #
# The default readers: each returns "not known" rather than raising
# --------------------------------------------------------------------------- #


def premarket_price(symbol: str, day: date) -> float | None:
    """The last 5-minute close of *symbol* on ET *day*, pre-market included; None when the
    provider has no bar of that day (an earlier day's last trade is no pre-market price)."""
    try:
        frame = get_intraday_price_provider().get_intraday(symbol, interval="5m", days=1)
        if frame is None or frame.empty:
            return None
        closes = frame["Close"].dropna()
        if closes.empty:
            return None
        at = pd.Timestamp(closes.index[-1])
        at = at.tz_localize(UTC) if at.tzinfo is None else at
        if at.tz_convert(_ET).date() != day:
            return None
        price = float(closes.iloc[-1])
    except Exception:
        log.warning("check: no pre-market price for %s", symbol, exc_info=True)
        return None
    return price if price > 0 else None


def news_events(start: datetime, end: datetime) -> list[EconEventView] | None:
    """The economic releases scheduled in [*start*, *end*) from news.db, read-only; None when
    there is no news.db to read."""
    try:
        with read_only_session() as s:
            return None if s is None else econ_events_between(s, start, end)
    except Exception:
        log.warning("check: news.db could not be read", exc_info=True)
        return None


def next_earnings(symbol: str) -> date | None:
    """*symbol*'s next report date (the earnings blackout's own source)."""
    try:
        return get_fundamental_stats(symbol).next_earnings
    except Exception:
        log.warning("check: no earnings date for %s", symbol, exc_info=True)
        return None


# --------------------------------------------------------------------------- #
# The flags
# --------------------------------------------------------------------------- #


def _previous_close(day: date) -> datetime:
    prior = previous_session(day)
    return datetime.combine(prior, session_close(prior) or time(16, 0), tzinfo=_ET).astimezone(UTC)


def _surprises(events: Sequence[EconEventView]) -> list[str]:
    """The High-impact releases whose actual differs from consensus by more than their playbook
    tolerance. One with no playbook entry, actual or consensus cannot be judged."""
    playbook = load_playbook()
    out: list[str] = []
    for event in events:
        entry = playbook.match(event.title) if event.impact == "High" else None
        actual, expected = parse_value(event.actual), parse_value(event.consensus)
        if entry is None or actual is None or expected is None:
            continue
        if abs(actual - expected) > entry.tolerance:
            out.append(f"{event.title}: actual {event.actual} against consensus {event.consensus}")
    return out


def flags(
    day: date,
    now: datetime,
    *,
    premarket: Callable[[str], float | None] | None = None,
    econ: Callable[[datetime, datetime], list[EconEventView] | None] | None = None,
    earnings: Callable[[str], date | None] | None = None,
    read: Any = trading_read,
) -> tuple[list[Flag], list[tuple[str, str]]]:
    """The flags of plan day *day* at *now*, and every falsifier's ``(fact id, state)``. Pure
    over its readers: *premarket* (a price, or None), *econ* (the releases between two instants,
    or None), *earnings* (a name's next report) and *read* (closes and ATR)."""
    quote = premarket or (lambda symbol: premarket_price(symbol, day))
    releases = econ or news_events
    reports = earnings or next_earnings
    quotes: dict[str, float | None] = {}

    def price(symbol: str) -> float | None:
        if symbol not in quotes:
            quotes[symbol] = quote(symbol)
        return quotes[symbol]

    def last_close(symbol: str) -> float | None:
        found = read.last_close(symbol, previous_session(day))
        return found[1] if found else None

    out: list[Flag] = []
    states: list[tuple[str, str]] = []
    for f in brief_view.falsifiers(day):
        symbol = level_symbol(f.key)
        value = None
        if symbol is not None:
            value = price(symbol)
            if value is None:
                value = last_close(symbol)
        state = falsifier_state(f.direction, f.level, value)
        states.append((f.fact, state))
        if state == "fired":
            detail = f"{symbol} at {value:,.2f} is {f.direction} {f.level:,.2f} ({f.key})"
            out.append(Flag(f.symbol, "falsifier", detail))

    planned = brief_view.planned_names(day)
    for surprise in _surprises(releases(_previous_close(day), now) or []):
        out += [Flag(name, "print", surprise) for name in planned]
    out += [
        Flag(name, "earnings", f"reports today, {day}") for name in planned if reports(name) == day
    ]
    gap = get_config().mastermind.gap_atr
    for name in planned:
        value, close, atr = price(name), last_close(name), read.atr14(name)
        if value is None or close is None or atr is None:
            continue
        if abs(value - close) > gap * atr:
            detail = (
                f"pre-market {value:,.2f} against a close of {close:,.2f}: "
                f"{abs(value - close) / atr:.1f} ATR"
            )
            out.append(Flag(name, "gap", detail))
    return out, states


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def run_check(now: datetime) -> int:
    """The check at *now*: writes its row, then amends the flagged names when it may. Returns the
    check run's id."""
    at = now if now.tzinfo else now.replace(tzinfo=UTC)
    local = at.astimezone(_ET)
    day = local.date()
    run_id = governor.open_run("check", day, at)
    try:
        unmeasured: set[str] = set()

        def quote(symbol: str) -> float | None:
            value = premarket_price(symbol, day)
            if value is None:
                unmeasured.add("premarket")
            return value

        def releases(start: datetime, end: datetime) -> list[EconEventView] | None:
            events = news_events(start, end)
            if events is None:
                unmeasured.add("news")
            return events

        found, states = flags(day, at, premarket=quote, econ=releases, earnings=next_earnings)
        with mastermind_session() as s:
            s.add(
                MmCheckRow(
                    run_id=run_id,
                    day=day,
                    created_at=at.astimezone(UTC).replace(tzinfo=None),
                    flags=[asdict(f) for f in found],
                    falsifiers=[{"fact": fact, "state": state} for fact, state in states],
                    unmeasured=sorted(unmeasured),
                )
            )
        names = list(dict.fromkeys(f.symbol for f in found if f.symbol is not None))
        cause: str | None = None
        if names:
            deadline = time.fromisoformat(get_config().mastermind.amend_deadline)
            if local.time() >= deadline:
                cause = "late"
            else:
                with mastermind_session() as s:
                    cause = governor.may_run("amend", day, intraday=False, session=s).cause
        status = "ok" if cause is None else "missing"
        governor.close_run(run_id, status, cause, f"{len(found)} flag(s)")
    except Exception:
        governor.close_run(run_id, "missing", "error")
        raise
    if names and cause is None:
        causes = {
            name: "; ".join(f"{f.cause}: {f.detail}" for f in found if f.symbol == name)
            for name in names
        }
        amend.run_amendment(at, names, causes, intraday=False)
    return run_id
