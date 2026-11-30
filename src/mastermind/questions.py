"""The probability guardrail (Mastermind B2 Tasks 8 and 15; spec §11.4, plan ruling R-D5).

Python builds a few exogenous questions per brief, "does the name close at or above this level in
five sessions", with the market's own probability stored beside each (``N(d2)`` at the stored IV).
Claude is never shown that number. The next brief run on or after a question's date settles it
from that date's settled close (``resolve``), and ``report`` scores the answers against the market
(``scripts/probability_report.py``). Nothing reads an answer to decide anything: it is a
calibration record only, never a criterion.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select

from src.analytics.black_scholes import prob_otm_d2
from src.common.brief_view import QuestionView
from src.common.market_hours import next_session
from src.mastermind import trading_read
from src.mastermind.store import MmProbabilityRow, mastermind_session

SESSIONS_AHEAD = 5
_SESSIONS_A_YEAR = 252
_BUCKETS = 5  # equal-width ranges of Claude's probability in the reliability table


@dataclass(frozen=True, slots=True)
class Question:
    key: str  # PQ1..
    symbol: str
    level: float  # half a five-session standard deviation below the close
    resolve_on: date  # the fifth trading session after the brief's day
    market_p: float  # the market's P(close >= level) at the stored IV; never shown to Claude


def resolve_date(today: date) -> date:
    """The fifth trading session after *today*."""
    day = today
    for _ in range(SESSIONS_AHEAD):
        day = next_session(day)
    return day


def build(names: Sequence[str], today: date, *, n: int, read=trading_read) -> list[Question]:
    """Up to *n* questions over *names*: the held ones first, then the rest, each group
    alphabetical. A name with no close or no stored IV gets none."""
    wanted = {name.upper() for name in names if name}
    held = sorted(wanted & set(read.held_names()))
    resolve_on = resolve_date(today)
    out: list[Question] = []
    for symbol in [*held, *sorted(wanted - set(held))]:
        if len(out) >= n:
            break
        close = read.last_close(symbol, today)
        iv = read.stored_iv(symbol)
        if close is None or iv is None or close[1] <= 0 or iv <= 0:
            continue
        level = round(
            close[1] * math.exp(-0.5 * iv * math.sqrt(SESSIONS_AHEAD / _SESSIONS_A_YEAR)), 2
        )
        market_p = prob_otm_d2(close[1], level, (resolve_on - today).days, iv, "P")
        if market_p is None:
            continue
        out.append(Question(f"PQ{len(out) + 1}", symbol, level, resolve_on, round(market_p, 4)))
    return out


def resolve(today: date, *, read=trading_read) -> int:
    """Settle every question due by *today* that has no outcome: 1 when the name's close on the
    question's date was at or above its level, else 0. A date with no stored close leaves its
    question waiting: another day's close never stands in. Returns the questions settled."""
    now = datetime.now(UTC).replace(tzinfo=None)
    done = 0
    with mastermind_session() as s:
        due = s.scalars(
            select(MmProbabilityRow)
            .where(MmProbabilityRow.outcome.is_(None), MmProbabilityRow.resolve_on <= today)
            .order_by(MmProbabilityRow.id)
        ).all()
        for row in due:
            bar = read.last_close(row.symbol, row.resolve_on)
            if bar is None or bar[0] != row.resolve_on:
                continue
            row.outcome = int(bar[1] >= row.level)
            row.resolved_at = now
            done += 1
    return done


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def report(rows: Iterable[QuestionView]) -> dict[str, Any]:
    """The score of the answered and settled questions in *rows* (pure): ``n``, the Brier score
    of Claude and of the market, ``skill`` (``1 - claude / market``; None when the market scored
    0), ``resolution`` (Murphy's term over five equal-width ranges of Claude's probability) and
    ``buckets`` (each range with its count, mean probability and hit rate). An unanswered or
    unsettled question is left out; with none, every figure is None."""
    scored = [
        (r.claude_p, r.market_p, r.outcome)
        for r in rows
        if r.claude_p is not None and r.outcome is not None
    ]
    n = len(scored)
    groups: list[list[tuple[float, int]]] = [[] for _ in range(_BUCKETS)]
    for p, _market, outcome in scored:
        groups[min(int(p * _BUCKETS), _BUCKETS - 1)].append((p, outcome))
    base = _mean([float(o) for _, _, o in scored])
    claude = _mean([(p - o) ** 2 for p, _, o in scored])
    market = _mean([(m - o) ** 2 for _, m, o in scored])
    buckets = [
        {
            "range": f"{i / _BUCKETS:.1f}-{(i + 1) / _BUCKETS:.1f}",
            "n": len(group),
            "mean_p": _mean([p for p, _ in group]),
            "hit_rate": _mean([float(o) for _, o in group]),
        }
        for i, group in enumerate(groups)
    ]
    resolution = None
    if base is not None:
        resolution = (
            sum(len(g) * (sum(o for _, o in g) / len(g) - base) ** 2 for g in groups if g) / n
        )
    return {
        "n": n,
        "brier_claude": claude,
        "brier_market": market,
        "skill": 1 - claude / market if claude is not None and market else None,
        "resolution": resolution,
        "buckets": buckets,
    }
