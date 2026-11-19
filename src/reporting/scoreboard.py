"""The R6 scoreboard: the account against its mandate (Mastermind spec section 6A P1, P3 a, P4 a;
Run 2 foundations Task 13, rulings R-C1 to R-C6).

Read-only, like the rest of ``src/reporting/``: it reads the journal, the portfolio snapshots, the
broker ledger, the benchmark closes and the books' own databases, and returns plain values. The
daily mandate state is stored by the EOD run through ``src/storage/stabilisation.py``, never here.

* **The USD series (R-C3).** One value per ET session: the last portfolio snapshot of the day where
  one exists, else the journal's end-of-day NLV. A journal day before 2026-10-09 is in SGD and is
  converted at the SGD rate on or before it; with no rate the day is dropped and listed in ``gaps``.
  Flows are deposits and withdrawals in the ledger's cash events; returns are time-weighted.
* **The benchmark** is 50/50 SPY and QQQ adjusted closes, rebalanced on the first session of each
  month. The fund comparisons (JEPI, JEPQ, XYLD, QYLD) are total returns over the run.
* **The mandate (R-C4).** Beta to the benchmark above ``scoreboard.beta_max`` (60 sessions of daily
  returns once they exist, else 20, else not measured) or a drawdown from the account's own run
  high above ``dd_multiple`` times the benchmark's plus ``dd_abs_tolerance_pts`` breaches it. An
  alert and a stabilisation-gate input only: nothing here gates, weights or sizes anything.
* **The put-write diagnostic (R-C5)** is Black-Scholes at VIX (SPY) and VXN (QQQ), labelled ``[M]``;
  it omits the roll policy, and says so.
* **P&L by book (R-C6)** splits the P&L into wheel, manual, spreads, les, hedge and value; every
  figure labelled "system" excludes ``manual``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.analytics.black_scholes import bs_delta, bs_price
from src.common import benchmark_view, hedge_view, spreads_view
from src.common.config import ScoreboardCfg, get_config
from src.common.schemas import PositionSnapshot
from src.common.scoreboard_types import MandateState
from src.reporting import pnl as pnl_mod
from src.storage import run_boundary, share_origin
from src.storage.db import session_scope
from src.storage.models import (
    BrokerCashEventRow,
    BrokerExecutionRow,
    FxRateRow,
    JournalRow,
    PortfolioSnapshotRow,
    PriceHistoryRow,
)
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

Leg = Literal["up", "calm", "down"]
BOOKS = ("wheel", "manual", "spreads", "les", "hedge", "value")
SYSTEM_BOOKS = ("wheel", "spreads", "les", "hedge", "value")  # every book but manual
FUNDS = ("JEPI", "JEPQ", "XYLD", "QYLD")
MINUS = "−"


# ---------------------------------------------------------------- the USD series


@dataclass(frozen=True, slots=True)
class UsdPoint:
    day: date
    nlv_usd: float
    flow_usd: float
    source: Literal["snapshot", "journal"]


def _et_day(naive_utc: datetime) -> date:
    return naive_utc.replace(tzinfo=UTC).astimezone(_ET).date()


def _utc_naive(day: date, *, end: bool = False) -> datetime:
    at = datetime.combine(day + timedelta(days=1 if end else 0), time(0, 0), tzinfo=_ET)
    return at.astimezone(UTC).replace(tzinfo=None)


def _net_liq(account: object) -> float | None:
    """A stored account block's net liquidation; 0 or less is unknown, never a $0 account."""
    value = account.get("net_liquidation") if isinstance(account, dict) else None
    try:
        out = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    return out if out is not None and out > 0 else None


def _rate_on_or_before(rates: Sequence[tuple[date, float]], day: date) -> float | None:
    found: float | None = None
    for d, r in rates:
        if d <= day:
            found = r
        else:
            break
    return found


def usd_series(start: date, end: date) -> tuple[list[UsdPoint], list[str]]:
    """The account's USD net liquidation per ET session in ``[start, end]`` with the day's
    deposit/withdrawal flow, and the gaps (days dropped for want of an FX rate)."""
    gaps: list[str] = []
    with session_scope() as s:
        snap_rows = s.execute(
            select(PortfolioSnapshotRow.captured_at, PortfolioSnapshotRow.account)
            .where(
                PortfolioSnapshotRow.captured_at >= _utc_naive(start),
                PortfolioSnapshotRow.captured_at < _utc_naive(end, end=True),
            )
            .order_by(PortfolioSnapshotRow.captured_at, PortfolioSnapshotRow.id)
        ).all()
        journal_rows = s.execute(
            select(JournalRow.entry_date, JournalRow.payload)
            .where(JournalRow.entry_date >= start, JournalRow.entry_date <= end)
            .order_by(JournalRow.entry_date)
        ).all()
        fx_rows = s.execute(
            select(FxRateRow.currency, FxRateRow.rate_date, FxRateRow.usd_rate).order_by(
                FxRateRow.rate_date
            )
        ).all()
        cash_rows = s.execute(
            select(
                BrokerCashEventRow.event_type,
                BrokerCashEventRow.event_date,
                BrokerCashEventRow.currency,
                BrokerCashEventRow.amount,
            ).where(
                BrokerCashEventRow.event_type.in_(("deposit", "withdrawal")),
                BrokerCashEventRow.event_date >= start,
                BrokerCashEventRow.event_date <= end,
            )
        ).all()
    rates: dict[str, list[tuple[date, float]]] = {}
    for ccy, rate_date, usd_rate in fx_rows:
        rates.setdefault(ccy, []).append((rate_date, float(usd_rate)))

    values: dict[date, tuple[float, Literal["snapshot", "journal"]]] = {}
    for captured_at, account in snap_rows:
        if captured_at < pnl_mod.NET_LIQ_USD_FROM:
            continue  # captured in SGD
        day = _et_day(captured_at)
        value = _net_liq(account)
        if value is not None and start <= day <= end:
            values[day] = (value, "snapshot")  # rows ascend: the day's last one wins
    for entry_date, payload in journal_rows:
        if entry_date in values:
            continue
        value = pnl_mod._net_liquidation_from_payload(payload)
        if value is None or value <= 0:
            continue
        if entry_date < pnl_mod.NET_LIQ_USD_FROM_DAY:
            rate = _rate_on_or_before(rates.get("SGD", []), entry_date)
            if rate is None:
                gaps.append(f"{entry_date.isoformat()}: SGD journal row dropped, no FX rate")
                continue
            value *= rate
        values[entry_date] = (value, "journal")

    flows: dict[date, float] = {}
    for kind, event_date, ccy, amount in cash_rows:
        usd = float(amount)
        if kind == "withdrawal":
            usd = -abs(usd)
        if ccy != "USD":
            rate = _rate_on_or_before(rates.get(ccy, []), event_date)
            if rate is None:
                gaps.append(f"{event_date.isoformat()}: {ccy} {kind} not converted, no FX rate")
                continue
            usd *= rate
        flows[event_date] = flows.get(event_date, 0.0) + usd
    points = [UsdPoint(d, v, flows.get(d, 0.0), src) for d, (v, src) in sorted(values.items())]
    return points, gaps


def twr(points: Sequence[UsdPoint]) -> list[tuple[date, float]]:
    """Daily time-weighted returns, flows removed: ``(V_t - F_t) / V_(t-1) - 1``."""
    out: list[tuple[date, float]] = []
    prev: UsdPoint | None = None
    for p in sorted(points, key=lambda x: x.day):
        if prev is not None and prev.nlv_usd > 0:
            out.append((p.day, (p.nlv_usd - p.flow_usd) / prev.nlv_usd - 1.0))
        prev = p
    return out


# ---------------------------------------------------------------- the benchmark and the maths


def benchmark_returns(
    closes: Mapping[str, Mapping[date, float]], days: Sequence[date]
) -> list[tuple[date, float]]:
    """Daily returns of the 50/50 SPY and QQQ benchmark over the sessions in *days* that both
    close on, rebalanced to 50/50 on the first session of each month (weights drift between)."""
    spy, qqq = closes.get("SPY", {}), closes.get("QQQ", {})
    avail = [d for d in sorted(set(days)) if d in spy and d in qqq]
    w_spy = w_qqq = 0.5
    out: list[tuple[date, float]] = []
    for prev, cur in zip(avail, avail[1:], strict=False):
        if (cur.year, cur.month) != (prev.year, prev.month):
            w_spy = w_qqq = 0.5
        r_spy = spy[cur] / spy[prev] - 1.0
        r_qqq = qqq[cur] / qqq[prev] - 1.0
        out.append((cur, w_spy * r_spy + w_qqq * r_qqq))
        grown = w_spy * (1.0 + r_spy) + w_qqq * (1.0 + r_qqq)
        w_spy, w_qqq = w_spy * (1.0 + r_spy) / grown, w_qqq * (1.0 + r_qqq) / grown
    return out


def ols_beta(acct: Sequence[float], bench: Sequence[float]) -> float | None:
    """Slope of *acct* on *bench*; None under 2 points, mismatched lengths or zero variance."""
    n = len(acct)
    if n < 2 or n != len(bench):
        return None
    m_a, m_b = sum(acct) / n, sum(bench) / n
    var_b = sum((b - m_b) ** 2 for b in bench)
    if var_b <= 1e-18:
        return None
    return sum((a - m_a) * (b - m_b) for a, b in zip(acct, bench, strict=True)) / var_b


def drawdown(returns: Sequence[float]) -> float:
    """The current drawdown in percent from the series' own high (0.0 on an empty series)."""
    value = peak = 1.0
    for r in returns:
        value *= 1.0 + r
        peak = max(peak, value)
    return (peak - value) / peak * 100.0


def _compound_pct(returns: Sequence[float]) -> float:
    value = 1.0
    for r in returns:
        value *= 1.0 + r
    return (value - 1.0) * 100.0


def mandate_state(
    acct_returns: Sequence[float], bench_returns: Sequence[float], cfg: ScoreboardCfg
) -> MandateState:
    """The R6 mandate on the run's aligned daily returns (R-C4)."""
    n = min(len(acct_returns), len(bench_returns))
    if n == 0:
        return MandateState("unmeasured", None, None, None, None, None)
    acct, bench = list(acct_returns)[-n:], list(bench_returns)[-n:]
    window: int | None = None
    if n >= cfg.beta_long_sessions:
        window = cfg.beta_long_sessions
    elif n >= cfg.beta_short_sessions:
        window = cfg.beta_short_sessions
    beta = ols_beta(acct[-window:], bench[-window:]) if window else None
    dd_a, dd_b = drawdown(acct), drawdown(bench)
    beta_breach = beta is not None and beta > cfg.beta_max
    dd_breach = dd_a > cfg.dd_multiple * dd_b + cfg.dd_abs_tolerance_pts
    leg: Literal["beta", "drawdown"] | None = (
        "beta" if beta_breach else "drawdown" if dd_breach else None
    )
    return MandateState(
        "breach" if leg else "in", leg, beta, window if beta is not None else None, dd_a, dd_b
    )


def legs_excess(
    acct: Sequence[float],
    bench: Sequence[float],
    *,
    window: int = 20,
    band_pct: float = 3.0,
) -> dict[Leg, float]:
    """The account's excess return over the benchmark, in points, summed by market leg. A session
    is ``up`` when the benchmark's trailing *window*-session return (ending the session before) is
    at or above +band, ``down`` at or below -band, else ``calm``; a session with fewer than
    *window* prior sessions is not classified."""
    out: dict[Leg, float] = {"up": 0.0, "calm": 0.0, "down": 0.0}
    n = min(len(acct), len(bench))
    for i in range(window, n):
        trailing = _compound_pct(bench[i - window : i])
        leg: Leg = "up" if trailing >= band_pct else "down" if trailing <= -band_pct else "calm"
        out[leg] += (acct[i] - bench[i]) * 100.0
    return out


def _strike_for_delta(spot: float, dte: int, iv: float, delta: float) -> float | None:
    lo, hi = 0.3 * spot, spot
    for _ in range(50):
        mid = (lo + hi) / 2.0
        d = bs_delta(spot, mid, dte, iv, "P")
        if d is None:
            return None
        if abs(d) < delta:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


@dataclass(slots=True)
class _Put:
    strike: float
    expiry: date
    premium: float
    shares: float


def put_write(
    vix: Mapping[date, float],
    vxn: Mapping[date, float],
    spy: Mapping[date, float],
    qqq: Mapping[date, float],
    start: date,
    end: date,
    *,
    profit_take: float,
    dte: int = 35,
    delta: float = 0.25,
) -> list[tuple[date, float]]:
    """The put-write diagnostic's value index [M] (R-C5), 1.0 at the start. Capital is split 50/50
    and cash-secured; each leg sells the *dte*-calendar-day *delta*-delta put (IV = VIX/100 for SPY,
    VXN/100 for QQQ) when the previous one closes, closes it once *profit_take* of the premium is
    captured else holds it to expiry (settled at intrinsic), and is marked daily by Black-Scholes at
    that day's index. No rolls."""
    legs: list[tuple[Mapping[date, float], Mapping[date, float]]] = [(spy, vix), (qqq, vxn)]
    days = sorted(d for d in spy if start <= d <= end and d in qqq and d in vix and d in vxn)
    puts: list[_Put | None] = [None, None]
    realised = 0.0
    out: list[tuple[date, float]] = []
    for day in days:
        open_pnl = 0.0
        for i, (px, ivs) in enumerate(legs):
            spot, iv = px[day], ivs[day] / 100.0
            pos = puts[i]
            mark: float | None = None
            if pos is not None:
                remaining = (pos.expiry - day).days
                if remaining <= 0:
                    realised += pos.shares * (pos.premium - max(pos.strike - spot, 0.0))
                    pos = None
                else:
                    mark = bs_price(spot, pos.strike, remaining, iv, "P")
                    if mark is not None and mark <= pos.premium * (1.0 - profit_take):
                        realised += pos.shares * (pos.premium - mark)
                        pos = None
            if pos is None:
                strike = _strike_for_delta(spot, dte, iv, delta)
                premium = bs_price(spot, strike, dte, iv, "P") if strike else None
                if strike and premium is not None:
                    pos = _Put(strike, day + timedelta(days=dte), premium, 0.5 / strike)
                    mark = premium
            puts[i] = pos
            if pos is not None and mark is not None:
                open_pnl += pos.shares * (pos.premium - mark)
        out.append((day, 1.0 + realised + open_pnl))
    return out


# ---------------------------------------------------------------- P&L by book


def system_total(by_book: Mapping[str, float]) -> float:
    """The system's P&L: every book but ``manual`` (R-C6)."""
    return sum(by_book.get(b, 0.0) for b in SYSTEM_BOOKS)


def _weekdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _marks(
    positions: Sequence[PositionSnapshot],
) -> tuple[dict[str, float], dict[tuple[str, str, float, date | None], float]]:
    """Stock prices by symbol and option market values by (underlying, right, strike, expiry)."""
    stock: dict[str, float] = {}
    options: dict[tuple[str, str, float, date | None], float] = {}
    for p in positions:
        if p.sec_type == "STK" and p.market_price:
            stock[p.symbol] = float(p.market_price)
        elif p.sec_type == "OPT" and p.right is not None:
            value = p.market_value
            if value is None and p.market_price is not None:
                value = float(p.market_price) * float(p.position) * 100.0
            if value is None:
                continue
            key = (p.underlying or p.symbol, p.right.value, float(p.strike or 0.0), p.expiry)
            options[key] = options.get(key, 0.0) + float(value)
    return stock, options


def pnl_by_book(
    since: datetime, until: datetime, *, gaps: list[str] | None = None
) -> dict[str, float]:
    """P&L by book over ``[since, until]`` (naive UTC; R-C6), assuming the window starts at a run
    boundary (flat of options; stock held then is valued at its cost). Stock: each origin's
    execution cash plus its open lots marked at the latest portfolio snapshot (at cost with no
    price) less the lots held at *since* at cost. Options: the executions' cash by
    :func:`share_origin.option_book` plus the open contracts' snapshot value split over the books
    that hold them. Spreads and the hedge book come from their own windows
    (``spreads_view``, ``hedge_view``); an unreadable one is left out and listed in *gaps*."""
    notes = gaps if gaps is not None else []
    out: dict[str, float] = {b: 0.0 for b in BOOKS}

    flows = share_origin.stock_flows(since, until)
    for f in flows:
        out[f.origin] += f.cash
    snap = load_latest_portfolio_snapshot()
    stock_px, option_values = _marks(snap.positions if snap is not None else [])
    for origin_lots, sign, at_cost in (
        (share_origin.open_lots(as_of=until), 1.0, False),
        (share_origin.open_lots(as_of=since), -1.0, True),
    ):
        for sym, lots in origin_lots.items():
            for lot in lots:
                price = lot.cost if at_cost else stock_px.get(sym, lot.cost)
                out[lot.origin] += sign * lot.qty * price

    wc = share_origin.wheel_contracts()
    net: dict[tuple, dict[str, float]] = {}
    with session_scope() as s:
        rows = list(
            s.scalars(
                select(BrokerExecutionRow).where(
                    BrokerExecutionRow.sec_type == "OPT",
                    BrokerExecutionRow.superseded_by.is_(None),
                    BrokerExecutionRow.trade_time <= until,
                )
            )
        )
        s.expunge_all()
    for r in rows:
        book = share_origin.option_book(r, wc.keys, wc.days)
        if book in ("spreads", "hedge"):
            continue  # the books' own windows carry these
        key = share_origin.option_key(r)
        if key is not None:
            net.setdefault(key, {}).setdefault(book, 0.0)
            net[key][book] += float(r.quantity)
        if since < r.trade_time:
            out[book] = out.get(book, 0.0) + float(r.proceeds) + float(r.commission)
    for okey, value in option_values.items():
        held = {b: abs(q) for b, q in net.get(okey, {}).items() if abs(q) > 1e-9}
        if not held:
            out["manual"] += value
            continue
        total = sum(held.values())
        for b, q in held.items():
            out[b] += value * q / total

    since_day, until_day = _et_day(since), _et_day(until)
    spreads = spreads_view.pnl_between(since_day, until_day)
    if spreads is None:
        out.pop("spreads", None)
        notes.append("spreads book unreadable")
    else:
        out["spreads"] = spreads
    if hedge_view.latest_programme() is not None:
        total_hedge, unread = 0.0, False
        for d in _weekdays(since_day, until_day):
            v = hedge_view.pnl_today(d)
            if v is None:
                unread = True
                continue
            total_hedge += v
        out["hedge"] = total_hedge
        if unread:
            notes.append("hedge book partly unreadable")
    return out


# ---------------------------------------------------------------- the scoreboard


@dataclass(frozen=True, slots=True)
class Scoreboard:
    run: int | None
    start: date | None
    today: date
    nlv_usd: float | None = None
    return_pct: float | None = None
    bench_return_pct: float | None = None
    excess_pct: float | None = None
    drawdown_pct: float | None = None
    bench_drawdown_pct: float | None = None
    mandate: MandateState = field(
        default_factory=lambda: MandateState("unmeasured", None, None, None, None, None)
    )
    beta20: float | None = None
    beta60: float | None = None
    by_book: dict[str, float] = field(default_factory=dict)
    legs: dict[str, float] = field(default_factory=dict)
    put_write_pct: float | None = None
    funds: dict[str, float | None] = field(default_factory=dict)
    run1_line: str | None = None
    gaps: list[str] = field(default_factory=list)


def _closes(symbols: Sequence[str], start: date, end: date) -> dict[str, dict[date, float]]:
    return benchmark_view.adjusted_closes(list(symbols), start, end)


def _price_history(symbols: Sequence[str], start: date, end: date) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {}
    with session_scope() as s:
        rows = s.execute(
            select(PriceHistoryRow.symbol, PriceHistoryRow.obs_date, PriceHistoryRow.close).where(
                PriceHistoryRow.symbol.in_(list(symbols)),
                PriceHistoryRow.obs_date >= start,
                PriceHistoryRow.obs_date <= end,
            )
        ).all()
    for sym, d, close in rows:
        out.setdefault(sym, {})[d] = float(close)
    return out


def run1_figures() -> tuple[float, float] | None:
    """Run 1's return and its 50/50 benchmark's over its own boundaries, in percent: the NLV
    ratio between the run 1 and run 2 boundaries (Run 1 booked no deposit or withdrawal) and the
    benchmark's compounded return between the two boundary dates. None until both boundaries are
    marked and the benchmark has a close on each date."""
    b1, b2 = run_boundary.boundary_for(1), run_boundary.boundary_for(2)
    if b1 is None or b2 is None or b1.nlv_usd <= 0:
        return None
    closes = _closes(("SPY", "QQQ"), b1.day, b2.day)
    days = sorted(d for d in closes.get("SPY", {}) if d in closes.get("QQQ", {}))
    if len(days) < 2 or days[0] != b1.day or days[-1] != b2.day:
        return None
    bench = _compound_pct([r for _, r in benchmark_returns(closes, days)])
    return (b2.nlv_usd / b1.nlv_usd - 1.0) * 100.0, bench


def _run1_line() -> str | None:
    figures = run1_figures()
    b1, b2 = run_boundary.boundary_for(1), run_boundary.boundary_for(2)
    if figures is None or b1 is None or b2 is None:
        return None
    acct, bench = figures
    span = f"{b1.day:%b} {b1.day.day} – {b2.day:%b} {b2.day.day}, {b2.day.year}"
    return (
        f"Run 1 ({span}), pre-envelope rules, closed: {_signed(acct)} vs benchmark "
        f"{_signed(bench)}; see docs/runs/run-1"
    )


def _signed(value: float) -> str:
    rounded = round(value, 1)
    return f"{MINUS}{abs(rounded):.1f}%" if rounded < 0 else f"{rounded:.1f}%"


def build_scoreboard(today: date) -> Scoreboard:
    """The scoreboard as of ET *today*. Read-only; with no run boundary marked everything is
    unmeasured and the gap says so."""
    cfg = get_config().scoreboard
    boundary = run_boundary.current()
    if boundary is None:
        return Scoreboard(None, None, today, gaps=["no run boundary marked"])
    gaps: list[str] = []
    points, usd_gaps = usd_series(boundary.day, today)
    gaps += usd_gaps
    series = [UsdPoint(boundary.day, boundary.nlv_usd, 0.0, "snapshot")] + [
        p for p in points if p.day > boundary.day
    ]
    acct_pairs = twr(series)
    days = [p.day for p in series]
    closes = _closes(("SPY", "QQQ"), boundary.day - timedelta(days=7), today)
    base_day = max(
        (d for d in closes.get("SPY", {}) if d <= boundary.day and d in closes.get("QQQ", {})),
        default=None,
    )
    bench_days = sorted(set(days) | ({base_day} if base_day else set()))
    bench_pairs = dict(benchmark_returns(closes, bench_days))
    paired = [(d, a, bench_pairs[d]) for d, a in acct_pairs if d in bench_pairs]
    if acct_pairs and len(paired) < len(acct_pairs):
        gaps.append(f"{len(acct_pairs) - len(paired)} session(s) without a benchmark close")
    acct = [a for _, a, _ in paired]
    bench = [b for _, _, b in paired]

    mandate = mandate_state(acct, bench, cfg)
    ret = _compound_pct(acct) if paired else None
    bret = _compound_pct(bench) if paired else None
    until = min(
        datetime.now(UTC).replace(tzinfo=None),
        _utc_naive(today, end=True),
    )
    by_book = pnl_by_book(boundary.at.replace(tzinfo=None), until, gaps=gaps)

    put_write_pct: float | None = None
    hist = _price_history(("SPY", "QQQ", "^VIX", "^VXN"), boundary.day, today)
    if all(hist.get(k) for k in ("SPY", "QQQ", "^VIX", "^VXN")):
        idx = put_write(
            hist["^VIX"],
            hist["^VXN"],
            hist["SPY"],
            hist["QQQ"],
            boundary.day,
            today,
            profit_take=get_config().scheduler.profit_take_pct / 100.0,
            dte=cfg.put_write_dte,
            delta=cfg.put_write_delta,
        )
        if idx:
            put_write_pct = (idx[-1][1] - 1.0) * 100.0
    fund_closes = _closes(FUNDS, boundary.day, today)
    funds: dict[str, float | None] = {}
    for f in FUNDS:
        rows = sorted(fund_closes.get(f, {}).items())
        funds[f] = (rows[-1][1] / rows[0][1] - 1.0) * 100.0 if len(rows) >= 2 else None

    return Scoreboard(
        run=boundary.run,
        start=boundary.day,
        today=today,
        nlv_usd=series[-1].nlv_usd,
        return_pct=ret,
        bench_return_pct=bret,
        excess_pct=ret - bret if ret is not None and bret is not None else None,
        drawdown_pct=mandate.dd_account,
        bench_drawdown_pct=mandate.dd_benchmark,
        mandate=mandate,
        beta20=ols_beta(acct[-cfg.beta_short_sessions :], bench[-cfg.beta_short_sessions :])
        if len(acct) >= cfg.beta_short_sessions
        else None,
        beta60=ols_beta(acct[-cfg.beta_long_sessions :], bench[-cfg.beta_long_sessions :])
        if len(acct) >= cfg.beta_long_sessions
        else None,
        by_book=by_book,
        legs={
            str(k): v
            for k, v in legs_excess(
                acct, bench, window=cfg.leg_window_sessions, band_pct=cfg.leg_band_pct
            ).items()
        },
        put_write_pct=put_write_pct,
        funds=funds,
        run1_line=_run1_line(),
        gaps=gaps,
    )
