"""The MARKET STATE fact block (Mastermind spec §8.2; Mastermind B1 Task 8, rulings R-C1, R-C2).

Deterministic tier, stored data only: the regime record, ``price_history`` closes (SPY, QQQ, the
vol indices, eleven sector ETFs), ``iv_history``, the breadth oscillator and the newest SPY GEX
map. It imports no enrichment (no news, sentiment, sector context or macro backdrop) and no
reasoning layer. A source that is missing leaves its facts out and is named in the block's note;
nothing unknown is ever shown as zero. HYG/LQD credit and index skew are dropped in B1 (no keyless
source in the estate), so they never appear.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common import spreads_view
from src.common.config import get_config
from src.common.fact_types import DAILY, Fact, FactBlock
from src.common.market_hours import previous_session, session_close
from src.common.schemas import IndexRegime
from src.storage import les_state
from src.storage.db import session_scope
from src.storage.models import IVHistoryRow, PriceHistoryRow
from src.storage.regime_state import load_regime_state

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
SECTOR_ETFS = ("XLK", "XLF", "XLV", "XLE", "XLI", "XLP", "XLU", "XLY", "XLC", "SMH", "SOXX")
_BARS = 400  # about 1.5 trading years: a 252-observation window plus the 20-session lookback
_WINDOW = 252
_MIN_OBS = 126
_SOURCE = "stored daily data (regime record, price_history, iv_history, breadth_counts, gex_maps)"


def percentile_rank(
    history: Sequence[float],
    value: float,
    *,
    min_obs: int = _MIN_OBS,
    window: int = _WINDOW,
) -> float | None:
    """The share (0-100) of the last *window* observations of *history* at or below *value*
    (R-C2). ``None`` when fewer than *min_obs* observations are available."""
    tail = [h for h in history[-window:] if h is not None and math.isfinite(h)]
    if len(tail) < min_obs:
        return None
    return sum(1 for h in tail if h <= value) / len(tail) * 100.0


def realised_vol(closes: Sequence[float], n: int = 20) -> float | None:
    """Annualised close-to-close volatility (a fraction, 0.20 = 20%) over the last *n* log
    returns, scaled by the square root of 252. ``None`` under *n* + 1 closes or on a bad close."""
    if len(closes) < n + 1:
        return None
    tail = list(closes[-(n + 1) :])
    if any(c is None or c <= 0 or not math.isfinite(c) for c in tail):
        return None
    rets = [math.log(b / a) for a, b in zip(tail, tail[1:], strict=False)]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
    return math.sqrt(var) * math.sqrt(252)


def relative_strength(etf: Sequence[float], spy: Sequence[float], n: int = 20) -> float | None:
    """The ETF's *n*-session return minus SPY's, in percentage points (the two series are
    aligned on their last element). ``None`` when either series is under *n* + 1 closes."""
    if len(etf) < n + 1 or len(spy) < n + 1:
        return None
    if etf[-n - 1] <= 0 or spy[-n - 1] <= 0:
        return None
    return (etf[-1] / etf[-n - 1] - spy[-1] / spy[-n - 1]) * 100.0


# --- stored-data readers ----------------------------------------------------------------------


def _closes(symbol: str) -> dict[date, float]:
    """The newest *_BARS* stored closes of *symbol*, keyed by date (ascending)."""
    try:
        with session_scope() as sess:
            rows = sess.execute(
                select(PriceHistoryRow.obs_date, PriceHistoryRow.close)
                .where(PriceHistoryRow.symbol == symbol)
                .order_by(PriceHistoryRow.obs_date.desc())
                .limit(_BARS)
            ).all()
    except Exception:
        log.debug("market_state: closes unreadable for %s", symbol, exc_info=True)
        return {}
    return {d: float(c) for d, c in sorted(rows)}


def _ivs(symbol: str) -> dict[date, float]:
    """The newest *_BARS* stored, unflagged IVs of *symbol* (fractions), keyed by date."""
    try:
        with session_scope() as sess:
            rows = sess.execute(
                select(IVHistoryRow.obs_date, IVHistoryRow.iv)
                .where(IVHistoryRow.symbol == symbol, IVHistoryRow.flagged.is_not(True))
                .order_by(IVHistoryRow.obs_date.desc())
                .limit(_BARS)
            ).all()
    except Exception:
        log.debug("market_state: IVs unreadable for %s", symbol, exc_info=True)
        return {}
    return {d: float(v) for d, v in sorted(rows)}


def _close_instant(day: date) -> datetime:
    """The UTC instant of *day*'s session close (16:00 ET when the calendar has no close)."""
    close = session_close(day) or time(16, 0)
    return datetime.combine(day, close, tzinfo=_ET).astimezone(UTC)


def _fresh_after(day: date) -> datetime:
    """The earliest instant a regime record may be taken and still describe *day*'s session:
    the close less one intraday-loop period and five minutes (15:40 ET on a full day), so the
    day's last refresh (15:45) counts as that session's record, not a stale one (R-15)."""
    grace = get_config().scheduler.intraday_loop_minutes + 5
    return _close_instant(day) - timedelta(minutes=grace)


def _pct(p: float | None) -> str:
    return "n/a" if p is None else f"{p:.0f}"


def _month_day(d: date) -> str:
    return f"{d.strftime('%b')} {d.day}"


# --- the facts --------------------------------------------------------------------------------


def _regime_fact(name: str, reg: IndexRegime, *, stale_as_of: datetime | None = None) -> Fact:
    """The regime line. *stale_as_of* is the record's own time when it predates the newest close
    the block shows: the line then says so (audit A5-F03) instead of reading as current."""
    inp = reg.inputs
    shown: list[float] = []
    parts = [
        f"{name} regime {reg.effective.value} (base {reg.base.value}) since {_month_day(reg.since)}"
    ]
    if inp.vol is not None:
        parts.append(f"VIX {inp.vol:.1f}")
        shown.append(inp.vol)
    if inp.term_ratio is not None:
        parts.append(f"VIX/VIX3M {inp.term_ratio:.2f}")
        shown.append(inp.term_ratio)
    if inp.drawdown_52w_pct is not None:
        parts.append(f"52-week drawdown {inp.drawdown_52w_pct:.1f}%")
        shown.append(inp.drawdown_52w_pct)
    head = parts[0] + (": " + ", ".join(parts[1:]) if len(parts) > 1 else "")
    if stale_as_of is not None:
        head += f" (regime record of {_month_day(stale_as_of.astimezone(_ET).date())}, stale)"
    return Fact(f"regime.{name}", head, tuple(shown))


def _vol_fact(label: str, closes: Mapping[date, float]) -> tuple[Fact | None, date | None]:
    if not closes:
        return None, None
    series = list(closes.values())
    last_day = max(closes)
    today = series[-1]
    pct = percentile_rank(series, today)
    text = f"{label} {today:.1f} (1y pct {_pct(pct)})"
    vals = (today,) if pct is None else (today, pct)
    return Fact(f"vol.{label}", text, vals), last_day


def _rv_iv_fact(sym: str, closes: Mapping[date, float]) -> tuple[Fact | None, bool]:
    """``(fact, iv_is_stale)``. The stored IV's date is always printed; when it is more than one
    session older than the newest close the ratio is left out, because it would set an old IV
    against realised vol that includes the sessions since (audit A5-F03, A1-F03)."""
    ivs = _ivs(sym)
    if not closes or not ivs:
        return None, False
    days = sorted(closes)
    values = [closes[d] for d in days]
    ratios: list[float] = []
    for i, d in enumerate(days):
        iv = ivs.get(d)
        if iv is None or iv <= 0 or i < 20:
            continue
        rv = realised_vol(values[i - 20 : i + 1])
        if rv is not None:
            ratios.append(rv / iv)
    rv_now = realised_vol(values)
    iv_day = max(ivs)
    iv_now = ivs[iv_day]
    if rv_now is None or iv_now <= 0:
        return None, False
    if iv_day < previous_session(days[-1]):
        text = (
            f"{sym} realised {rv_now * 100:.1f}% (20 sessions) vs implied {iv_now * 100:.1f}% "
            f"(stored IV of {_month_day(iv_day)}, older than the latest close: no ratio shown)"
        )
        return Fact(f"rv_iv.{sym}", text, (rv_now * 100, iv_now * 100)), True
    ratio = rv_now / iv_now
    pct = percentile_rank(ratios, ratio)
    text = (
        f"{sym} realised {rv_now * 100:.1f}% (20 sessions) vs implied {iv_now * 100:.1f}% "
        f"(stored IV of {_month_day(iv_day)}): RV/IV {ratio:.2f} (1y pct {_pct(pct)})"
    )
    vals = (rv_now * 100, iv_now * 100, ratio) + (() if pct is None else (pct,))
    return Fact(f"rv_iv.{sym}", text, vals), False


def _rs_facts(spy: Mapping[date, float]) -> list[Fact]:
    """``rs.<ETF>`` for every sector ETF with enough history, strongest first."""
    spy_days = sorted(spy)
    rows: list[tuple[float, str, float | None]] = []
    for etf in SECTOR_ETFS:
        closes = _closes(etf)
        common = [d for d in spy_days if d in closes]
        if len(common) < 21:
            continue
        e = [closes[d] for d in common]
        s = [spy[d] for d in common]
        now = relative_strength(e, s)
        if now is None:
            continue
        series = [
            v
            for i in range(20, len(common))
            if (v := relative_strength(e[: i + 1], s[: i + 1])) is not None
        ]
        rows.append((now, etf, percentile_rank(series, now)))
    rows.sort(key=lambda r: (-r[0], r[1]))
    out: list[Fact] = []
    for rank, (rs, etf, pct) in enumerate(rows, 1):
        text = (
            f"{etf} {rs:+.1f} pts vs SPY over 20 sessions (rank {rank} of {len(rows)}; "
            f"1y pct {_pct(pct)})"
        )
        out.append(
            Fact(
                f"rs.{etf}",
                text,
                (rs, float(rank), float(len(rows))) + (() if pct is None else (pct,)),
            )
        )
    return out


def _breadth_fact() -> Fact | None:
    osc = [v for _, v in les_state.latest_osc(_WINDOW)]
    if not osc:
        return None
    pct = percentile_rank(osc, osc[-1])
    text = f"Nasdaq-100 breadth oscillator {osc[-1]:+.1f} (1y pct {_pct(pct)})"
    return Fact("breadth.ndx", text, (osc[-1],) + (() if pct is None else (pct,)))


def _gex_facts() -> list[Fact]:
    gex = spreads_view.latest_gex_map()
    if gex is None:
        return []
    bits = [
        f"SPY GEX map {_month_day(gex.session_date)}: spot {gex.spot:,.2f}, net GEX "
        f"{gex.net_gex / 1e9:+.2f}B ({gex.regime} gamma)"
    ]
    vals: list[float] = [gex.spot, gex.net_gex / 1e9]
    if gex.expected_move is not None:
        bits.append(f"expected move {gex.expected_move:.1f}")
        vals.append(gex.expected_move)
    out = [Fact("gex.SPY", ", ".join(bits), tuple(vals))]
    for key, label, level in (
        ("flip", "gamma flip", gex.flip),
        ("call_wall", "call wall", gex.call_wall),
        ("put_wall", "put wall", gex.put_wall),
    ):
        if level is not None:
            out.append(Fact(f"gex.SPY.{key}", f"SPY {label} {level:,.2f}", (level,), level=True))
    return out


def build_market_block(now: datetime) -> FactBlock:
    """The MARKET STATE block (prefix ``MK``). ``as_of`` is the session close of the newest daily
    close used; ``now`` is accepted for the caller's symmetry and is not read (every input is a
    stored daily observation). A regime record taken before that close, and a stored IV more than
    one session older than it, are dated in their lines and named in the note."""
    facts: list[Fact] = []
    missing: list[str] = []
    last_days: list[date] = []
    vol_facts: list[Fact] = []

    # The newest daily close any vol or price series reaches: the reference both the regime
    # record's time and the stored IV's date are held against.
    for label, sym in (("VIX", "^VIX"), ("VXN", "^VXN")):
        fact, day = _vol_fact(label, _closes(sym))
        if fact is None:
            missing.append(label)
        else:
            vol_facts.append(fact)
            if day:
                last_days.append(day)

    spy = _closes("SPY")
    qqq = _closes("QQQ")
    if spy:
        last_days.append(max(spy))
    if qqq:
        last_days.append(max(qqq))

    state = load_regime_state()
    if state is None:
        missing.append("regime record")
    else:
        # Stale: the record was taken before the last refresh of the newest session the block
        # shows, the close less one loop period and five minutes (a naive stored time is read
        # as UTC).
        taken = state.as_of if state.as_of.tzinfo else state.as_of.replace(tzinfo=UTC)
        stale = taken if last_days and taken < _fresh_after(max(last_days)) else None
        if stale is not None:
            missing.append("regime record (stale)")
        facts += [
            _regime_fact("SPY", state.spy, stale_as_of=stale),
            _regime_fact("QQQ", state.qqq, stale_as_of=stale),
        ]
    facts += vol_facts

    for sym, closes in (("SPY", spy), ("QQQ", qqq)):
        rv, iv_stale = _rv_iv_fact(sym, closes)
        if rv is None:
            missing.append(f"{sym} realised vs implied")
        else:
            facts.append(rv)
            if iv_stale:
                missing.append(f"{sym} implied vol (stale)")

    rs = _rs_facts(spy) if spy else []
    if rs:
        facts += rs
    else:
        missing.append("relative strength")

    breadth = _breadth_fact()
    if breadth is None:
        missing.append("breadth")
    else:
        facts.append(breadth)

    gex = _gex_facts()
    if gex:
        facts += gex
    else:
        missing.append("gex map")

    as_of = _close_instant(max(last_days)) if last_days else None
    note = f"unavailable: {', '.join(missing)}" if missing else ""
    return FactBlock(
        name="MARKET STATE",
        prefix="MK",
        facts=tuple(facts),
        as_of=as_of,
        max_age=DAILY,
        source=_SOURCE,
        note=note,
    )
