"""The universe review report (Mastermind spec section 6A P6 / R12, Run 2 foundations Task 24,
ruling R-F1).

Read-only and human-read: it describes each name on the effective universe so the operator can
edit ``config/universe.yaml`` by hand. Nothing here reaches a gate, a weight or a size, and the
report never edits the universe. One ``NameReview`` per name:

* ``iv_rv_median`` is the median over a year of the daily ratio of the stored, unflagged IV to
  that day's 30-day close-to-close realised volatility (HV30, from ``price_history``), taken over
  the days both exist, and only with at least ``MIN_PAIRED_DAYS`` of them (else ``None``).
* ``beta_spy`` / ``beta_qqq`` are the envelope's Blume betas (``shock_inputs.betas``); a name on
  the beta fallback (too little history) is ``None`` here, never the fallback figure.
* ``corr_book`` is the correlation of the name's daily returns with the account's time-weighted
  daily returns (the scoreboard's series); ``None`` below ``MIN_CORR_DAYS`` shared days.
* ``liquidity_share`` is the share of the name's quotes (the ``liquidity`` JSON of its in-band
  ``generator`` rows in ``risk_verdicts``, the gate's own quotes; U-4) of the last 60 days whose
  (ask - bid) / mid is within **the name's own cap** (``spread_cap_pct``), over at least 20 quotes
  (fewer is ``unmeasured``; a quote with no bid, ask or a non-positive mid is not counted). The
  cap is the one an opening put must clear: ``liquidity.max_bid_ask_spread_pct`` and
  ``cash_secured_put.max_spread_pct`` for a name on ``liquidity.tight_symbols`` (QQQ), their
  ``other_`` counterparts for every other name (operator ruling 2026-12-23).
* ``session_share`` is the share of the ET sessions in that look-back with any in-band quote
  (``sessions`` of them) on which at least one quote was within the cap: whether the wheel could
  have traded the name that day. ``liquidity_fail`` reads this (below 70 percent), not
  ``liquidity_share``, because a chain with many dead strikes and one good one is tradable.
* ``wheel_trades`` / ``wheel_pnl`` are the closed option legs and their realised net P&L.

Flags: ``iv_rv_below_1_05``, ``iv_rv_unmeasured``, ``liquidity_fail``, ``unmeasured``. The list
check ``outside_share_ok`` asks whether at least a third of ``actively_wheeling`` sits outside
``regime.tech_linked``.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.analytics.liquidity import csp_spread_cap, liquidity_spread_cap
from src.analytics.shock_inputs import betas
from src.common.config import get_config, get_regime_cfg
from src.common.universe import effective_universe
from src.reporting import pnl as pnl_mod
from src.reporting.scoreboard import twr, usd_series
from src.storage.db import session_scope
from src.storage.models import IVHistoryRow, PriceHistoryRow, RiskVerdictRow

IV_RV_FLOOR = 1.05  # the IV/RV level below which a name is not premium-rich
MIN_PAIRED_DAYS = 120  # paired IV and HV30 days behind a median
MIN_CORR_DAYS = 20  # shared days behind a correlation with the book
HV_WINDOW = 30
LIQ_DAYS = 60  # the look-back of the candidate quotes
LIQ_MIN_QUOTES = 20
LIQ_MAX_SPREAD = 0.10  # (ask - bid) / mid; the default cap, a name's own comes from the config
LIQ_PASS_SHARE = 0.70  # of the ET sessions with at least one quote within the name's cap
OUTSIDE_SHARE_MIN = 1.0 / 3.0

_LISTS = ("actively_wheeling", "would_own", "watchlist", "indexes", "leveraged_etfs")


@dataclass(frozen=True, slots=True)
class NameReview:
    symbol: str
    list_name: str
    iv_rv_median: float | None
    beta_spy: float | None
    beta_qqq: float | None
    corr_book: float | None
    liquidity_share: float | None
    liquidity_quotes: int
    wheel_trades: int
    wheel_pnl: float
    flags: tuple[str, ...]
    # The tradability reading (2026-12-23); defaults keep a hand-built row without them valid.
    session_share: float | None = None
    sessions: int = 0
    spread_cap_pct: float = LIQ_MAX_SPREAD * 100.0


# ---------------------------------------------------------------- pure helpers


def iv_rv_median(iv_by_day: Mapping[date, float], rv_by_day: Mapping[date, float]) -> float | None:
    """Median of the daily IV / HV30 ratio over the days both exist (HV30 positive); ``None``
    with fewer than ``MIN_PAIRED_DAYS`` of them."""
    ratios = [
        iv_by_day[d] / rv_by_day[d]
        for d in sorted(set(iv_by_day) & set(rv_by_day))
        if rv_by_day[d] > 0
    ]
    if len(ratios) < MIN_PAIRED_DAYS:
        return None
    return float(statistics.median(ratios))


def liquidity(
    quotes: Sequence[tuple[float | None, float | None]], cap: float = LIQ_MAX_SPREAD
) -> tuple[float | None, int]:
    """``(share of quotes within *cap*, quotes counted)`` from ``(bid, ask)`` pairs; *cap* is a
    fraction of the mid (the name's own, ``spread_cap``). A quote with no bid, no ask or a
    non-positive mid is not counted; the share is ``None`` below ``LIQ_MIN_QUOTES``."""
    counted = tight = 0
    for bid, ask in quotes:
        if bid is None or ask is None or bid < 0 or ask <= 0 or ask < bid:
            continue
        mid = (bid + ask) / 2.0
        if mid <= 0:
            continue
        counted += 1
        if (ask - bid) / mid <= cap:
            tight += 1
    if counted < LIQ_MIN_QUOTES:
        return None, counted
    return tight / counted, counted


def session_share(
    quotes: Sequence[tuple[date, float | None, float | None]], cap: float = LIQ_MAX_SPREAD
) -> tuple[float | None, int]:
    """``(share of sessions with a quote within *cap*, sessions)`` from ``(ET date, bid, ask)``.

    A session counts when any of its quotes is countable (two-sided, positive mid, as in
    ``liquidity``); it passes when one of them is within *cap*. ``None`` with no counted session.
    """
    seen: set[date] = set()
    ok: set[date] = set()
    for day, bid, ask in quotes:
        if bid is None or ask is None or bid < 0 or ask <= 0 or ask < bid:
            continue
        mid = (bid + ask) / 2.0
        if mid <= 0:
            continue
        seen.add(day)
        if (ask - bid) / mid <= cap:
            ok.add(day)
    if not seen:
        return None, 0
    return len(ok) / len(seen), len(seen)


def spread_cap(symbol: str) -> float:
    """The name's own spread cap as a fraction of mid: the cap an opening put must clear, the
    tighter of ``liquidity.max_bid_ask_spread_pct`` and ``cash_secured_put.max_spread_pct`` under
    the name's tier (``liquidity.tight_symbols``; the ``other_`` keys for any other name)."""
    caps = [liquidity_spread_cap(symbol)]
    csp = csp_spread_cap(symbol, get_config().risk.get("cash_secured_put", {}) or {})
    if csp is not None:
        caps.append(csp)
    return min(caps) / 100.0


def hv30_series(closes: Mapping[date, float]) -> dict[date, float]:
    """Annualised close-to-close volatility (a fraction) of each trailing ``HV_WINDOW`` returns,
    keyed by the date the window ends on."""
    days = sorted(closes)
    rets: list[tuple[date, float]] = []
    for prev, cur in zip(days, days[1:], strict=False):
        if closes[prev] > 0 and closes[cur] > 0:
            rets.append((cur, math.log(closes[cur] / closes[prev])))
    out: dict[date, float] = {}
    for i in range(HV_WINDOW - 1, len(rets)):
        window = [r for _, r in rets[i - HV_WINDOW + 1 : i + 1]]
        out[rets[i][0]] = statistics.stdev(window) * math.sqrt(252)
    return out


def daily_returns(closes: Mapping[date, float]) -> dict[date, float]:
    days = sorted(closes)
    return {
        cur: closes[cur] / closes[prev] - 1.0
        for prev, cur in zip(days, days[1:], strict=False)
        if closes[prev] > 0
    }


def correlation(xs: Mapping[date, float], ys: Mapping[date, float]) -> float | None:
    """Pearson correlation over the shared days; ``None`` below ``MIN_CORR_DAYS`` or with no
    variance on either side."""
    days = sorted(set(xs) & set(ys))
    if len(days) < MIN_CORR_DAYS:
        return None
    a = [xs[d] for d in days]
    b = [ys[d] for d in days]
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    return cov / math.sqrt(va * vb)


def flags_for(
    iv_rv: float | None, liquidity_share: float | None, session_share: float | None
) -> tuple[str, ...]:
    """The review's flags for one name (see the module docstring). ``liquidity_fail`` reads the
    share of sessions with a quote within the name's cap; ``liquidity_share`` ``None`` (under
    ``LIQ_MIN_QUOTES`` quotes) is ``unmeasured`` whatever the sessions say."""
    flags: list[str] = []
    if iv_rv is None:
        flags.append("iv_rv_unmeasured")
    elif iv_rv < IV_RV_FLOOR:
        flags.append("iv_rv_below_1_05")
    if liquidity_share is None:
        flags.append("unmeasured")
    elif session_share is None or session_share < LIQ_PASS_SHARE:
        flags.append("liquidity_fail")
    return tuple(flags)


def list_checks(actively_wheeling: Sequence[str], tech_linked: Sequence[str]) -> dict[str, object]:
    """The whole-list check: at least a third of ``actively_wheeling`` outside ``tech_linked``."""
    names = {s.upper() for s in actively_wheeling}
    tech = {s.upper() for s in tech_linked}
    total = len(names)
    inside = len(names & tech)
    outside = total - inside
    return {
        "actively_wheeling": total,
        "tech_linked_share": (inside / total) if total else None,
        "outside_share": (outside / total) if total else None,
        "outside_share_ok": bool(total) and outside * 3 >= total,
    }


# ---------------------------------------------------------------- the readers


def _list_names(universe: Mapping[str, object]) -> dict[str, str]:
    """Symbol -> the most specific list it is on (``_LISTS`` is in that order)."""
    out: dict[str, str] = {}
    for name in _LISTS:
        raw = universe.get(name) or []
        if isinstance(raw, (list, tuple)):
            for sym in raw:
                out.setdefault(str(sym).upper(), name)
    return out


def _closes(symbols: Sequence[str], since: date) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = defaultdict(dict)
    with session_scope() as s:
        rows = s.execute(
            select(PriceHistoryRow.symbol, PriceHistoryRow.obs_date, PriceHistoryRow.close).where(
                PriceHistoryRow.symbol.in_(list(symbols)), PriceHistoryRow.obs_date >= since
            )
        ).all()
    for sym, d, close in rows:
        out[sym][d] = float(close)
    return out


def _ivs(symbols: Sequence[str], since: date) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = defaultdict(dict)
    with session_scope() as s:
        rows = s.execute(
            select(IVHistoryRow.symbol, IVHistoryRow.obs_date, IVHistoryRow.iv).where(
                IVHistoryRow.symbol.in_(list(symbols)),
                IVHistoryRow.obs_date >= since,
                IVHistoryRow.flagged.is_not(True),
            )
        ).all()
    for sym, d, iv in rows:
        out[sym][d] = float(iv)
    return out


_OUT_OF_BAND = ("delta_out_of_range", "dte_out_of_range")


_ET = ZoneInfo("America/New_York")


def _et_date(created_at: datetime) -> date:
    """The ET date of a stored ``created_at`` (naive values are UTC, as the models write them)."""
    stamp = created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)
    return stamp.astimezone(_ET).date()


def _quote_rows(
    symbols: Sequence[str], today: date
) -> dict[str, list[tuple[date, float | None, float | None]]]:
    """``(ET date, bid, ask)`` of each name's in-band ``generator`` rows in ``risk_verdicts`` over the last
    ``LIQ_DAYS``: the quotes the gate itself judged (a row set aside for ``delta_out_of_range`` or
    ``dte_out_of_range`` is not a strike the wheel would use, and a row with no ``liquidity`` JSON
    has no quote). The table keeps only 14 days of generator rows, so in practice this is those 14
    days, whatever ``LIQ_DAYS`` says."""
    since = datetime.combine(today - timedelta(days=LIQ_DAYS), datetime.min.time())
    out: dict[str, list[tuple[date, float | None, float | None]]] = defaultdict(list)
    with session_scope() as s:
        rows = s.execute(
            select(
                RiskVerdictRow.symbol,
                RiskVerdictRow.reasons,
                RiskVerdictRow.liquidity,
                RiskVerdictRow.created_at,
            ).where(
                RiskVerdictRow.stage == "generator",
                RiskVerdictRow.symbol.in_(list(symbols)),
                RiskVerdictRow.created_at >= since,
                RiskVerdictRow.liquidity.is_not(None),
            )
        ).all()
    for sym, reasons, liquidity, created_at in rows:
        if not isinstance(liquidity, dict) or any(r in _OUT_OF_BAND for r in reasons or []):
            continue
        out[sym].append(
            (_et_date(created_at), _num(liquidity.get("bid")), _num(liquidity.get("ask")))
        )
    return out


def _quotes(
    symbols: Sequence[str], today: date
) -> dict[str, list[tuple[float | None, float | None]]]:
    """``(bid, ask)`` of each name's in-band quotes (``_quote_rows`` without the session date)."""
    return {
        sym: [(bid, ask) for _day, bid, ask in rows]
        for sym, rows in _quote_rows(symbols, today).items()
    }


def _num(v: object) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _wheel_record() -> dict[str, tuple[int, float]]:
    out: dict[str, list[float]] = defaultdict(list)
    for leg in pnl_mod.build_legs(session_scope):  # type: ignore[arg-type]
        if leg.net_pnl is not None:
            out[leg.underlying.upper()].append(float(leg.net_pnl))
    return {sym: (len(v), sum(v)) for sym, v in out.items()}


def review(today: date) -> tuple[list[NameReview], dict[str, object]]:
    """Every name on the effective universe, reviewed as of ET *today*, and the list checks."""
    universe = effective_universe()
    listed = _list_names(universe)
    symbols = sorted(listed)
    tech_linked = get_regime_cfg().tech_linked
    checks = list_checks([str(s) for s in universe.get("actively_wheeling") or []], tech_linked)
    if not symbols:
        return [], checks

    year_ago = today - timedelta(days=365)
    closes = _closes([*symbols], year_ago - timedelta(days=60))
    ivs = _ivs(symbols, year_ago)
    quote_rows = _quote_rows(symbols, today)
    record = _wheel_record()
    spy_betas, spy_fallback = betas(symbols, vs="SPY")
    qqq_betas, qqq_fallback = betas(symbols, vs="QQQ")

    points, _gaps = usd_series(year_ago, today)
    book = dict(twr(points))

    out: list[NameReview] = []
    for sym in symbols:
        sym_closes = closes.get(sym, {})
        rv = {d: v for d, v in hv30_series(sym_closes).items() if d >= year_ago}
        iv_rv = iv_rv_median(ivs.get(sym, {}), rv)
        cap = spread_cap(sym)
        rows = quote_rows.get(sym, [])
        share, counted = liquidity([(bid, ask) for _day, bid, ask in rows], cap)
        sess_share, sessions = session_share(rows, cap)
        trades, total = record.get(sym, (0, 0.0))
        out.append(
            NameReview(
                symbol=sym,
                list_name=listed[sym],
                iv_rv_median=iv_rv,
                beta_spy=None if sym in spy_fallback else spy_betas.get(sym),
                beta_qqq=None if sym in qqq_fallback else qqq_betas.get(sym),
                corr_book=correlation(daily_returns(sym_closes), book),
                liquidity_share=share,
                liquidity_quotes=counted,
                wheel_trades=trades,
                wheel_pnl=total,
                flags=flags_for(iv_rv, share, sess_share),
                session_share=sess_share,
                sessions=sessions,
                spread_cap_pct=round(cap * 100.0, 4),
            )
        )
    return out, checks
