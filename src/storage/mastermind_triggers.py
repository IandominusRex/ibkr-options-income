"""The Mastermind's intraday triggers (Mastermind B2 Task 11; spec §9.1, §12; plan R-C6, R-C8).

The trading process records them, in its own database, from the approval service's intraday loop:

* ``regime``: an index's stored regime differs from the label last seen this ET day
  (``system_settings`` ``mastermind_trigger_regimes``; the day's first call only keeps the
  labels, so the scan's daily reclassification after it is a move the brief did not see);
* ``breaker``: a circuit-breaker halt, or the slow breaker;
* ``index_shock``: SPY or QQQ at least ``index_shock_pct`` below the previous close;
* ``name_move``: a held name at least ``name_move_atr`` ATR14 from its previous close.

A row names only its subject (the index; the held name; nothing for a breaker) and is written once
per (kind, names, ET day), a regime move once per (index, new label, ET day): a later move to a
label not yet recorded for that index that day is a trigger too. The market-wide kinds affect
every name: the amendment poll expands them to the day's planned names, and ``recent`` matches
them for any symbol. Nothing on the order path waits for or calls the Mastermind, and nothing
here sizes or places an order. Deterministic tier: it imports no enrichment and never the
Mastermind itself.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.common.config import MastermindCfg, get_config
from src.storage import slow_breaker
from src.storage.db import session_scope
from src.storage.models import MastermindTriggerRow
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot
from src.storage.price_history import Bar, load_bars
from src.storage.regime_state import load_regime_state
from src.storage.system_settings import (
    get_halt_reason,
    get_halt_source,
    get_setting,
    is_halted,
    set_setting,
)

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
MARKET_WIDE = ("regime", "breaker", "index_shock")
REGIMES_KEY = "mastermind_trigger_regimes"
INDEXES = ("SPY", "QQQ")
_ATR_BARS = 60
_ATR_MIN_BARS = 15
# How long one detection may spend fetching prices. Each held name is one blocking download inside
# the intraday cycle, with only the provider's own ~10 s timeout: past this the names left are
# checked in the next cycle, so a slow provider cannot hold back the scan.
PRICE_BUDGET_SECONDS = 60.0


def _naive_utc(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at


def record(
    kind: str,
    names: Sequence[str],
    detail: str,
    *,
    now: datetime | None = None,
    label: str | None = None,
) -> int | None:
    """Write a trigger once per (kind, names, ET day), or with *label* (a regime moved to) once
    per (kind, names, label, ET day); its id, or None for a duplicate."""
    at = now or datetime.now(UTC)
    day = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(_ET).date()
    subject = sorted({n.upper() for n in names if n})
    key = ",".join(subject)
    if label:
        key = f"{key}:{label}"
    try:
        with session_scope() as s:
            seen = s.scalar(
                select(MastermindTriggerRow.id).where(
                    MastermindTriggerRow.kind == kind,
                    MastermindTriggerRow.key == key,
                    MastermindTriggerRow.day == day,
                )
            )
            if seen is not None:
                return None
            row = MastermindTriggerRow(
                created_at=_naive_utc(at),
                day=day,
                kind=kind,
                names=subject,
                key=key,
                detail=detail,
            )
            s.add(row)
            s.flush()
            new_id = int(row.id)
    except IntegrityError:
        return None
    log.info("Mastermind trigger %s %s: %s", kind, key or "(market)", detail)
    return new_id


def recent(symbol: str, since: datetime) -> datetime | None:
    """When the newest trigger at or after *since* that names *symbol*, or any market-wide one,
    was recorded (aware UTC); None when there is none, or when the table cannot be read."""
    try:
        with session_scope() as s:
            rows = s.execute(
                select(
                    MastermindTriggerRow.created_at,
                    MastermindTriggerRow.kind,
                    MastermindTriggerRow.names,
                )
                .where(MastermindTriggerRow.created_at >= _naive_utc(since))
                .order_by(MastermindTriggerRow.created_at.desc(), MastermindTriggerRow.id.desc())
            ).all()
    except Exception:
        log.warning("Mastermind triggers unreadable: no pause", exc_info=True)
        return None
    wanted = symbol.upper()
    for at, kind, names in rows:
        if kind in MARKET_WIDE or wanted in (names or []):
            return at.replace(tzinfo=UTC)
    return None


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #


def _regime_changes(at: datetime, day: date, cfg: MastermindCfg) -> list[int]:
    state = load_regime_state()
    if state is None:
        return []
    labels = {"SPY": state.spy.effective.value, "QQQ": state.qqq.effective.value}
    try:
        kept = json.loads(get_setting(REGIMES_KEY) or "{}")
    except ValueError:
        kept = {}
    seen = json.dumps({"day": day.isoformat(), "labels": labels})
    if not isinstance(kept, dict) or kept.get("day") != day.isoformat():
        set_setting(REGIMES_KEY, seen)
        return []
    before = kept.get("labels") or {}
    out: list[int] = []
    for index, label in labels.items():
        was = before.get(index)
        if was and was != label:
            detail = f"{index} regime {was} to {label}"
            new = record("regime", [index], detail, now=at, label=label)
            if new is not None:
                out.append(new)
    if before != labels:  # after the rows: a failed write is compared, and tried, again
        set_setting(REGIMES_KEY, seen)
    return out


def _breakers(at: datetime, day: date, cfg: MastermindCfg) -> list[int]:
    why: list[str] = []
    if is_halted() and get_halt_source() == "breaker":
        why.append(f"circuit-breaker halt: {get_halt_reason() or 'no reason recorded'}")
    if slow_breaker.is_tripped():
        why.append("the slow breaker is tripped")
    if not why:
        return []
    new = record("breaker", [], "; ".join(why), now=at)
    return [] if new is None else [new]


def _bars_before(symbol: str, day: date) -> list[Bar]:
    """*symbol*'s settled bars before *day*, oldest first (enough for the ATR)."""
    return [b for b in load_bars(symbol, _ATR_BARS + 5) if b.obs_date < day][-_ATR_BARS:]


def _price_today(symbol: str, day: date) -> float | None:
    """The last 5-minute close of *symbol* dated ET *day*, or None."""
    # imported here: the sender reads this module and needs neither pandas nor a data provider
    import pandas as pd

    from src.data.factory import get_intraday_price_provider

    frame = get_intraday_price_provider().get_intraday(symbol, interval="5m", days=1)
    if frame is None or frame.empty:
        return None
    closes = frame["Close"].dropna()
    if closes.empty:
        return None
    stamp = pd.Timestamp(closes.index[-1])
    stamp = stamp.tz_localize(UTC) if stamp.tzinfo is None else stamp
    price = float(closes.iloc[-1])
    return price if stamp.tz_convert(_ET).date() == day and price > 0 else None


def _atr14(bars: Sequence[Bar]) -> float | None:
    """Wilder's ATR-14 over *bars*; None under 15 of them."""
    if len(bars) < _ATR_MIN_BARS:
        return None
    import pandas as pd

    from src.analytics.technicals import atr14_series

    value = float(
        atr14_series(
            pd.Series([b.high for b in bars]),
            pd.Series([b.low for b in bars]),
            pd.Series([b.close for b in bars]),
        ).iloc[-1]
    )
    return value if value > 0 else None


def _over_budget(deadline: float, left: Sequence[str]) -> bool:
    if time.monotonic() < deadline:
        return False
    log.warning(
        "Mastermind triggers: price budget of %.0fs used; not checked this cycle: %s",
        PRICE_BUDGET_SECONDS,
        ", ".join(left),
    )
    return True


def _index_shocks(at: datetime, day: date, cfg: MastermindCfg, deadline: float) -> list[int]:
    out: list[int] = []
    for i, index in enumerate(INDEXES):
        if _over_budget(deadline, INDEXES[i:]):
            break
        try:  # one index's bad data never hides the other's
            bars = _bars_before(index, day)
            if not bars or bars[-1].close <= 0:
                continue
            price = _price_today(index, day)
            if price is None:
                continue
            change = (price / bars[-1].close - 1.0) * 100.0
            if change > -cfg.index_shock_pct:
                continue
            detail = f"{index} {change:+.1f}% on the day at {price:,.2f}"
            new = record("index_shock", [index], detail, now=at)
            if new is not None:
                out.append(new)
        except Exception:
            log.warning("Mastermind triggers: no index check for %s", index, exc_info=True)
    return out


def _held_names() -> list[str]:
    """The underlyings of the newest portfolio snapshot's open positions."""
    snapshot = load_latest_portfolio_snapshot()
    if snapshot is None:
        return []
    return sorted({(p.underlying or p.symbol).upper() for p in snapshot.positions if p.position})


def _name_moves(at: datetime, day: date, cfg: MastermindCfg, deadline: float) -> list[int]:
    out: list[int] = []
    names = _held_names()
    for i, name in enumerate(names):
        if _over_budget(deadline, names[i:]):
            break
        try:  # one name's bad data never hides another's
            bars = _bars_before(name, day)
            atr = _atr14(bars)
            if atr is None:
                continue
            price = _price_today(name, day)
            if price is None:
                continue
            move = price - bars[-1].close
            if abs(move) < cfg.name_move_atr * atr:
                continue
            detail = f"{name} {move:+,.2f} ({move / atr:+.1f} ATR) from the previous close"
            new = record("name_move", [name], detail, now=at)
            if new is not None:
                out.append(new)
        except Exception:
            log.warning("Mastermind triggers: no move check for %s", name, exc_info=True)
    return out


def detect(now: datetime) -> list[int]:
    """Record the triggers true at *now*; the new rows' ids. Nothing while
    ``mastermind.enabled`` is false. Never raises."""
    try:
        cfg = get_config().mastermind
        if not cfg.enabled:
            return []
        at = now if now.tzinfo else now.replace(tzinfo=UTC)
        day = at.astimezone(_ET).date()
    except Exception:
        log.warning("Mastermind triggers: not run", exc_info=True)
        return []
    deadline = time.monotonic() + PRICE_BUDGET_SECONDS
    finders: tuple[tuple[str, Callable[[], list[int]]], ...] = (
        ("regime", lambda: _regime_changes(at, day, cfg)),
        ("breaker", lambda: _breakers(at, day, cfg)),
        ("index_shock", lambda: _index_shocks(at, day, cfg, deadline)),
        ("name_move", lambda: _name_moves(at, day, cfg, deadline)),
    )
    out: list[int] = []
    for kind, find in finders:
        try:
            out += find()
        except Exception:
            log.warning("Mastermind triggers: %s failed", kind, exc_info=True)
    return out
