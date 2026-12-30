"""The robust-RV lane's record against its pre-registered bars (week review W-16; read by a person).

``docs/runs/run-2/preregistration-vrp-lane.md`` (``vrp-v1``) fixes everything here: the metric (one
lot's realised result net of commissions, in percent of its strike), the valuation of an assigned
lot (its expiry close), the control (the ordinary puts of the same New York sessions), the
week-cluster bootstrap and the seven bars. This module only computes them. Nothing reads its result
to gate, size or promote anything (section 8 of that file): ``python -m scripts.vrp_lane report``
prints it.

Never a zero for a gap: an open lot, and a lot whose value cannot be known, are left out of every
figure and counted by cause (section 11).
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.claude.eval import valuation
from src.common.schemas import OptionRight, Strategy, VerdictOutcome

_ET = ZoneInfo("America/New_York")
RESAMPLES = 10_000
SEED = 20261223  # the day vrp-v1 was written; fixed so the report repeats
BARS = {
    "lots_ge_40": "at least 40 resolved lots",
    "sessions_ge_20": "opened on at least 20 sessions",
    "weeks_ge_3": "opened in at least 3 calendar weeks",
    "mean_ge_0": "mean result at least 0",
    "p05_ge_minus_6": "5th percentile no worse than -6% of strike",
    "worst_ge_minus_6": "no lot lost more than 6% of its strike",
    "win_rate_ge_70": "at least 70% of lots above zero",
}


@dataclass(frozen=True)
class Lot:
    symbol: str
    opened: date  # the New York day it opened
    pct: float  # result net of commissions, percent of strike


@dataclass(frozen=True)
class Bar:
    name: str
    reading: str
    passed: bool


@dataclass(frozen=True)
class LaneReport:
    n: int
    sessions: int
    weeks: int
    mean: float | None
    p05: float | None
    worst: float | None
    win_rate: float | None
    mean_interval: tuple[float, float] | None
    control_n: int
    difference: float | None  # the lane's mean less the control's
    difference_interval: tuple[float, float] | None
    open_lots: int
    excluded: Mapping[str, int]
    bars: tuple[Bar, ...]

    @property
    def meets_the_bars(self) -> bool:
        return all(b.passed for b in self.bars)


def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _nearest_rank(values: Sequence[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def _intervals(
    lane: Sequence[Lot], control: Sequence[Lot]
) -> tuple[tuple[float, float], tuple[float, float] | None]:
    """The 5th and 95th percentiles of the lane's mean, and of lane less control, over resampled
    weeks. A draw whose weeks hold no control lot gives no difference."""
    weeks = sorted({_week(x.opened) for x in lane})
    lane_by = {w: [x.pct for x in lane if _week(x.opened) == w] for w in weeks}
    control_by = {w: [x.pct for x in control if _week(x.opened) == w] for w in weeks}
    rng = random.Random(SEED)
    means: list[float] = []
    diffs: list[float] = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(weeks, k=len(weeks))
        mine = [p for w in drawn for p in lane_by[w]]
        theirs = [p for w in drawn for p in control_by[w]]
        means.append(_mean(mine))
        if theirs:
            diffs.append(_mean(mine) - _mean(theirs))
    span = (_nearest_rank(means, 0.05), _nearest_rank(means, 0.95))
    return span, (_nearest_rank(diffs, 0.05), _nearest_rank(diffs, 0.95)) if diffs else None


def build_report(
    lane: Sequence[Lot],
    control: Sequence[Lot],
    *,
    open_lots: int,
    excluded: Mapping[str, int],
) -> LaneReport:
    """The bars over the resolved *lane* lots, beside the *control* lots of the same sessions."""
    sessions = {x.opened for x in lane}
    same = [x for x in control if x.opened in sessions]
    pcts = [x.pct for x in lane]
    n, weeks = len(lane), len({_week(d) for d in sessions})
    mean = p05 = worst = win = difference = None
    mean_interval = difference_interval = None
    if pcts:
        mean, worst = _mean(pcts), min(pcts)
        p05 = _nearest_rank(pcts, 0.05)
        win = sum(p > 0 for p in pcts) / n * 100.0
        mean_interval, difference_interval = _intervals(lane, same)
        if same:
            difference = mean - _mean([x.pct for x in same])
    checks = (
        ("lots_ge_40", str(n), n >= 40),
        ("sessions_ge_20", str(len(sessions)), len(sessions) >= 20),
        ("weeks_ge_3", str(weeks), weeks >= 3),
        ("mean_ge_0", _pct(mean), mean is not None and mean >= 0),
        ("p05_ge_minus_6", _pct(p05), p05 is not None and p05 >= -6.0),
        ("worst_ge_minus_6", _pct(worst), worst is not None and worst >= -6.0),
        ("win_rate_ge_70", _pct(win), win is not None and win >= 70.0),
    )
    return LaneReport(
        n=n,
        sessions=len(sessions),
        weeks=weeks,
        mean=mean,
        p05=p05,
        worst=worst,
        win_rate=win,
        mean_interval=mean_interval,
        control_n=len(same),
        difference=difference,
        difference_interval=difference_interval,
        open_lots=open_lots,
        excluded=dict(excluded),
        bars=tuple(Bar(*c) for c in checks),
    )


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2f}%"


def render(r: LaneReport) -> str:
    """The report as plain text."""
    lines = ["Robust-RV lane against vrp-v1 (read by a person; it changes nothing)"]
    if not r.n:
        lines.append("no resolved lot yet, so no figure and no bar is met")
    lines += [
        f"{'met    ' if b.passed else 'not met'}  {b.name:<17} {b.reading:>8}  {BARS[b.name]}"
        for b in r.bars
    ]
    if r.mean_interval is not None:
        lines.append(f"mean per lot {_pct(r.mean)} of strike, {_span(r.mean_interval)}")
        if r.difference is None or r.difference_interval is None:
            lines.append("no ordinary put opened on the same sessions, so there is no comparison")
        else:
            lines.append(
                f"less the {r.control_n} ordinary puts of the same sessions: "
                f"{_pct(r.difference)}, {_span(r.difference_interval)}"
            )
    lines.append(f"{r.open_lots} still open (left out of every figure)")
    lines += [f"{count} left out: {cause}" for cause, count in sorted(r.excluded.items())]
    lines.append(
        "All bars met: that is a floor for reading the record, not a promotion."
        if r.meets_the_bars
        else "Not all bars are met."
    )
    return "\n".join(lines)


def _span(interval: tuple[float, float]) -> str:
    return f"5th to 95th percentile {_pct(interval[0])} to {_pct(interval[1])}"


# --------------------------------------------------------------------------- the stored record


def lot_result(leg: Any, closes: Mapping[date, float]) -> tuple[float | None, str | None]:
    """``(percent of strike, None)``, or ``(None, cause)`` for a lot no figure may count. *closes*
    are the underlying's stored daily closes, read only for an assigned put."""
    if leg.net_pnl is None:
        return None, "open"
    if not leg.contracts or leg.strike <= 0:
        return None, "no_contracts"
    usd = float(leg.net_pnl)
    if leg.outcome == VerdictOutcome.ASSIGNED:
        premium = leg.credit / (leg.contracts * valuation.OPTION_MULTIPLIER)
        per = valuation.expiry_value(premium, leg.strike, "P", leg.expiry, dict(closes))
        if per is None:
            return None, "no_expiry_close"
        usd = per * leg.contracts - leg.debit - leg.commissions
    return usd / (leg.strike * valuation.OPTION_MULTIPLIER * leg.contracts) * 100.0, None


def _day(stamp: datetime) -> date:
    aware = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)
    return aware.astimezone(_ET).date()


def gather(since: date) -> LaneReport:
    """The report over the paper lots opened on or after *since* (the window's first day)."""
    from src.reporting.pnl import build_legs
    from src.storage.db import session_scope
    from src.storage.models import OrderRow
    from src.storage.price_history import load_bars
    from src.storage.vrp_lane import lane_order_ids

    lane_ids = set(lane_order_ids(since))
    with session_scope() as s:
        trials = {
            cid
            for cid, snap in s.query(OrderRow.candidate_id, OrderRow.snapshot)
            if (snap or {}).get("premium_trial")
        }
    closes: dict[str, dict[date, float]] = {}
    lane: list[Lot] = []
    control: list[Lot] = []
    left_out: Counter[str] = Counter()
    for leg in build_legs(session_scope, include_live=False):  # type: ignore[arg-type]
        mine = leg.candidate_id in lane_ids
        opened = _day(leg.opened_at)
        ordinary = (
            leg.strategy == Strategy.CASH_SECURED_PUT
            and leg.right == OptionRight.PUT
            and opened >= since
            and leg.candidate_id not in trials
        )
        if not mine and not ordinary:
            continue
        if leg.outcome == VerdictOutcome.ASSIGNED and leg.underlying not in closes:
            closes[leg.underlying] = {
                b.obs_date: float(b.close) for b in load_bars(leg.underlying, limit=2000)
            }
        pct, cause = lot_result(leg, closes.get(leg.underlying, {}))
        if pct is not None:
            (lane if mine else control).append(Lot(leg.underlying, opened, pct))
        elif mine:
            left_out[cause or "unknown"] += 1
    return build_report(lane, control, open_lots=left_out.pop("open", 0), excluded=left_out)
