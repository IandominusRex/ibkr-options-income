"""The NAMES fact block (Mastermind spec §8.4; Mastermind B1 Task 10, ruling R-C8).

Per named company, from stored data only: the IV rank over the last 252 stored IVs, ATR14, the
close against SMA50 and SMA200 (percent and ATRs), up to three ladder supports below the close
(Python price levels a falsifier may cite) and the 8-Ks filed in the last 30 days. The value view
stays the existing VALUE NOTE block (which already withholds a fair value outside [0.1, 10]) and
IV term and skew stay in the candidate's analytics lines: neither is repeated here.

Read-only reporting tier. It reads the trading DB (``price_history``, ``iv_history``) and, through
the neutral ``src.common.value_inputs`` reader, ``research.db``; it writes nothing.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import select

from src.analytics.support_levels import support_levels
from src.analytics.technicals import atr14_series
from src.common import value_inputs
from src.common.config import get_regime_cfg
from src.common.fact_types import DAILY, Fact, FactBlock
from src.common.market_hours import session_close
from src.storage.db import session_scope
from src.storage.models import IVHistoryRow
from src.storage.price_history import load_bars

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_WINDOW = 252
_MIN_OBS = 126
_BARS = 400
_EIGHT_K_DAYS = 30
_MAX_SUPPORTS = 3
_SOURCE = "stored daily bars, iv_history, EDGAR filing index"


# --- pure helpers -----------------------------------------------------------------------------


def iv_rank(history: Sequence[float], today: float) -> float | None:
    """Min-max rank (0-100) of *today* over the last 252 stored IVs; ``None`` under 126
    observations or when the range is a single value. A live value outside the range is clamped."""
    window = [h for h in history[-_WINDOW:] if h is not None and math.isfinite(h)]
    if len(window) < _MIN_OBS:
        return None
    lo, hi = min(window), max(window)
    if hi <= lo:
        return None
    return max(0.0, min(100.0, (today - lo) / (hi - lo) * 100.0))


def atr14(bars: pd.DataFrame) -> float | None:
    """ATR-14 of *bars* (``High``/``Low``/``Close`` columns), the technicals' own series; ``None``
    under 15 bars or when it is not a finite positive number."""
    if bars is None or len(bars) < 15:
        return None
    val = float(atr14_series(bars["High"], bars["Low"], bars["Close"]).iloc[-1])
    return val if math.isfinite(val) and val > 0 else None


def _sma(close: pd.Series, n: int) -> float | None:
    if len(close) < n:
        return None
    val = float(close.iloc[-n:].mean())
    return val if math.isfinite(val) else None


# --- loaders ----------------------------------------------------------------------------------


def _frame(symbol: str) -> pd.DataFrame | None:
    bars = load_bars(symbol, _BARS)
    if not bars:
        return None
    return pd.DataFrame(
        {
            "High": [b.high for b in bars],
            "Low": [b.low for b in bars],
            "Close": [b.close for b in bars],
        },
        index=pd.DatetimeIndex([pd.Timestamp(b.obs_date) for b in bars]),
    )


def _stored_ivs(symbol: str) -> list[float]:
    """Unflagged stored IVs of *symbol*, oldest first (the newest is last)."""
    try:
        with session_scope() as sess:
            rows = (
                sess.execute(
                    select(IVHistoryRow.iv)
                    .where(IVHistoryRow.symbol == symbol, IVHistoryRow.flagged.is_not(True))
                    .order_by(IVHistoryRow.obs_date.desc())
                    .limit(_BARS)
                )
                .scalars()
                .all()
            )
    except Exception:
        log.debug("name_facts: IVs unreadable for %s", symbol, exc_info=True)
        return []
    return [float(v) for v in reversed(rows)]


def _month_day(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


def _close_instant(day: date) -> datetime:
    return datetime.combine(day, session_close(day) or time(16, 0), tzinfo=_ET).astimezone(UTC)


def _name_facts(name: str, frame: pd.DataFrame, missing: list[str]) -> list[Fact]:
    close = float(frame["Close"].iloc[-1])
    atr = atr14(frame)
    out: list[Fact] = []

    ivs = _stored_ivs(name)
    rank = iv_rank(ivs, ivs[-1]) if ivs else None
    if rank is None:
        missing.append(f"{name} IV rank")
    else:
        window = ivs[-_WINDOW:]
        out.append(
            Fact(
                f"name.{name}.iv_rank",
                f"{name} IV rank {rank:.0f} (IV {ivs[-1] * 100:.1f}%, 1y range "
                f"{min(window) * 100:.1f}% to {max(window) * 100:.1f}%)",
                (rank, ivs[-1] * 100, min(window) * 100, max(window) * 100),
            )
        )

    if atr is None:
        missing.append(f"{name} ATR")
    else:
        out.append(
            Fact(
                f"name.{name}.atr",
                f"{name} ATR14 ${atr:.2f} ({atr / close * 100:.1f}% of the ${close:,.2f} close)",
                (atr, atr / close * 100, close),
            )
        )

    parts: list[str] = []
    vals: list[float] = [close]
    for n in (50, 200):
        sma = _sma(frame["Close"], n)
        if sma is None or sma <= 0:
            continue
        pct = (close / sma - 1.0) * 100.0
        atrs = f", {(close - sma) / atr:+.1f} ATR" if atr else ""
        parts.append(f"SMA{n} ${sma:,.2f} ({pct:+.1f}%{atrs})")
        vals += [sma, pct] + ([(close - sma) / atr] if atr else [])
    if parts:
        out.append(
            Fact(
                f"name.{name}.sma",
                f"{name} close ${close:,.2f} vs " + ", ".join(parts),
                tuple(vals),
            )
        )
    else:
        missing.append(f"{name} SMA")

    if atr is not None:
        try:
            levels = support_levels(
                frame, spot=close, atr=atr, broken_atr=get_regime_cfg().ladder.broken_atr
            )
        except Exception:
            log.debug("name_facts: supports failed for %s", name, exc_info=True)
            levels = []
        for i, lvl in enumerate(levels[:_MAX_SUPPORTS], 1):
            gap = close - lvl
            out.append(
                Fact(
                    f"name.{name}.support.{i}",
                    f"{name} support ${lvl:,.2f}, {gap / close * 100:.1f}% / {gap / atr:.1f} ATR "
                    "below the close",
                    (lvl, gap / close * 100, gap / atr),
                    level=True,
                )
            )
    return out


def _eight_ks(names: Sequence[str], today: date) -> dict[str, list[Fact]] | None:
    """Each name's 8-Ks filed in the last 30 days as facts (newest first); ``None`` when
    research.db is missing or unreadable."""
    try:
        with value_inputs.research_read() as sess:
            if sess is None:
                return None
            filings = value_inputs.filings_between(
                sess, list(names), today - timedelta(days=_EIGHT_K_DAYS), today
            )
    except Exception:
        log.debug("name_facts: research.db unreadable", exc_info=True)
        return None
    out: dict[str, list[Fact]] = {}
    for name, rows in filings.items():
        eights = sorted((f for f in rows if f.form == "8-K"), key=lambda f: f.filed, reverse=True)
        out[name] = [
            Fact(
                f"name.{name}.8k.{i}",
                f"{name} 8-K filed {_month_day(f.filed)}: "
                + (f"items {', '.join(f.items)}" if f.items else "no item tags"),
                tuple(_item_numbers(f.items)),
            )
            for i, f in enumerate(eights, 1)
        ]
    return out


def _item_numbers(items: Sequence[str]) -> list[float]:
    out: list[float] = []
    for it in items:
        try:
            out.append(float(it))
        except ValueError:
            continue
    return out


def build_names_block(now: datetime, names: Sequence[str]) -> FactBlock:
    """The NAMES block (prefix ``NM``) for *names* (deduplicated, upper-cased, in order).
    ``as_of`` is the session close of the newest daily bar used; a name with no stored bars is
    left out and named in the note."""
    today = now.astimezone(_ET).date()
    ordered = list(dict.fromkeys(n.upper() for n in names))
    missing: list[str] = []
    last_days: list[date] = []
    frames: dict[str, pd.DataFrame] = {}
    for name in ordered:
        frame = _frame(name)
        if frame is None:
            missing.append(f"{name} prices")
            continue
        frames[name] = frame
        last_days.append(frame.index[-1].date())

    filings = _eight_ks(list(frames), today) if frames else {}
    if filings is None:
        missing.append("8-Ks (research.db)")
        filings = {}

    facts: list[Fact] = []
    for name, frame in frames.items():
        facts += _name_facts(name, frame, missing)
        facts += filings.get(name, [])

    return FactBlock(
        name="NAMES",
        prefix="NM",
        facts=tuple(facts),
        as_of=_close_instant(max(last_days)) if last_days else None,
        max_age=DAILY,
        source=_SOURCE,
        note=f"unavailable: {', '.join(missing)}" if missing else "",
    )
