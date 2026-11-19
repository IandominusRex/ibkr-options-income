"""Scoring the two free streams: the spreads plan's bias and the news verdicts (Mastermind spec
section 10.8, 11.9; Run 2 foundations Task 28, rulings R-F5 and R-28a to R-28d).

Pre-registered in ``docs/runs/run-2/preregistration-free-streams.md`` (written before any score
was computed): the hypotheses, windows, clustering and exclusions are fixed there and implemented
here. Read-only and human-read: it reads the spreads book through ``src.common.spreads_view``
(``mode=ro``), the news database through the read-only reader and its queries, and SPY and the
universe's closes from ``price_history``; it writes nothing and feeds no gate, weight or size. The
only files written are the reports, by the two scripts, under ``data/reports/``.

Expected result: **no edge**. Every rate carries its count of days or clusters beside it.

* **The spreads plan's bias** is scored against SPY's open-to-close sign and against the base rate
  (always calling the majority direction); a skip condition that parses as ``SPY below|above
  <level>`` is scored against the day's low or high, the rest are ``unscorable``. A failed plan, or
  one written by the local model, is ``missing``.
* **The news verdicts** (``overreaction_likely``, ``further_*_likely`` and the ``unclear`` large
  movers for comparison) are scored as fades at +1, +3 and +5 sessions from the event day's close,
  clustered by event day, against the blanket rule "buy any one-day drop of 7 percent or more".
"""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common import spreads_view
from src.common.spreads_view import DayPlanRecord
from src.news.store import queries as news_queries
from src.news.store import readonly as news_readonly
from src.storage.db import session_scope
from src.storage.models import PriceHistoryRow

_ET = ZoneInfo("America/New_York")
HORIZONS = (1, 3, 5)  # sessions after the event day
RULE_DROP = -0.07  # the blanket rule: buy any one-day drop at or beyond this
NEWS_FORWARD_FROM = date(2026, 11, 19)  # the pre-registration note's commit date
SCORED_VERDICTS = (
    "overreaction_likely",
    "further_downside_likely",
    "further_upside_likely",
    "unclear",
)
_OPEN = time(9, 30)
_SKIP_LEVEL_RANGE = (100.0, 2000.0)  # a SPY level, not a percentage or another index

# --------------------------------------------------------------------------- the spreads plans


@dataclass(frozen=True, slots=True)
class Bar:
    day: date
    open: float
    high: float
    low: float
    close: float


_SKIP = re.compile(r"\bSPY\b.*?\b(below|under|above|over)\b\D{0,60}?(\d{2,4}(?:\.\d+)?)", re.I)


def parse_skip(text: str) -> tuple[str, float] | None:
    """``("below" | "above", level)`` for a skip condition of the form ``SPY ... below|above
    <level>`` (the text names SPY and the level is a plausible SPY price), else None."""
    m = _SKIP.search(text)
    if m is None:
        return None
    level = float(m.group(2))
    if not _SKIP_LEVEL_RANGE[0] <= level <= _SKIP_LEVEL_RANGE[1]:
        return None
    return ("below" if m.group(1).lower() in ("below", "under") else "above", level)


@dataclass(frozen=True, slots=True)
class SkipScore:
    text: str
    direction: str | None  # None: unscorable
    level: float | None
    fired: bool | None  # the day's low (or high) crossed the level
    held: bool | None  # fired, and the close stayed on the far side of the level


@dataclass(frozen=True, slots=True)
class PlanScore:
    day: date
    status: Literal["scored", "missing", "no_bar"]
    bias: str | None
    ret_oc: float | None
    hit: bool | None  # None for a neutral plan and for one that was not scored
    skips: tuple[SkipScore, ...]


def _score_skip(text: str, bar: Bar) -> SkipScore:
    parsed = parse_skip(text)
    if parsed is None:
        return SkipScore(text, None, None, None, None)
    direction, level = parsed
    if direction == "below":
        fired = bar.low < level
        held = fired and bar.close < level
    else:
        fired = bar.high > level
        held = fired and bar.close > level
    return SkipScore(text, direction, level, fired, held)


def score_plan(plan: DayPlanRecord, bar: Bar | None) -> PlanScore:
    """One plan against SPY's bar for its day. A failed plan, one written by the local model or
    one with no bias is ``missing``; one with no stored bar is ``no_bar``."""
    if plan.failed or plan.model.lower().startswith("ollama") or plan.bias is None:
        return PlanScore(plan.day, "missing", plan.bias, None, None, ())
    if bar is None or bar.open <= 0:
        return PlanScore(plan.day, "no_bar", plan.bias, None, None, ())
    ret = bar.close / bar.open - 1.0
    hit: bool | None = None
    if plan.bias == "bullish":
        hit = ret > 0
    elif plan.bias == "bearish":
        hit = ret < 0
    return PlanScore(
        plan.day,
        "scored",
        plan.bias,
        ret,
        hit,
        tuple(_score_skip(t, bar) for t in plan.skip_conditions),
    )


@dataclass(frozen=True, slots=True)
class SpreadsSummary:
    n_plans: int
    n_missing: int
    n_no_bar: int
    n_scored: int
    n_neutral: int
    n_directional: int
    hits: int
    hit_rate: float | None
    base_rate: float | None  # always calling the majority direction over the same days
    skips_total: int
    skips_unscorable: int
    skips_fired: int
    skips_held: int


def summarize_plans(scores: Sequence[PlanScore]) -> SpreadsSummary:
    scored = [s for s in scores if s.status == "scored"]
    directional = [s for s in scored if s.hit is not None]
    hits = sum(1 for s in directional if s.hit)
    ups = sum(1 for s in directional if (s.ret_oc or 0.0) > 0)
    downs = sum(1 for s in directional if (s.ret_oc or 0.0) < 0)
    n = len(directional)
    skips = [k for s in scored for k in s.skips]
    return SpreadsSummary(
        n_plans=len(scores),
        n_missing=sum(1 for s in scores if s.status == "missing"),
        n_no_bar=sum(1 for s in scores if s.status == "no_bar"),
        n_scored=len(scored),
        n_neutral=sum(1 for s in scored if s.bias == "neutral"),
        n_directional=n,
        hits=hits,
        hit_rate=(hits / n) if n else None,
        base_rate=(max(ups, downs) / n) if n else None,
        skips_total=len(skips),
        skips_unscorable=sum(1 for k in skips if k.direction is None),
        skips_fired=sum(1 for k in skips if k.fired),
        skips_held=sum(1 for k in skips if k.held),
    )


def score_spreads_plans(
    plans: Sequence[DayPlanRecord], bars: Mapping[date, Bar]
) -> tuple[list[PlanScore], SpreadsSummary]:
    scores = [score_plan(p, bars.get(p.day)) for p in plans]
    return scores, summarize_plans(scores)


# --------------------------------------------------------------------------- the news verdicts


@dataclass(frozen=True, slots=True)
class VerdictPost:
    post_id: int
    symbol: str
    posted_at: datetime  # aware
    verdict: str


@dataclass(frozen=True, slots=True)
class NewsScore:
    post_id: int
    symbol: str
    verdict: str
    posted_day: date  # the post's ET date (smoke test versus forward window)
    event_day: date
    move: float  # the event day's close-to-close return
    rets: dict[int, float | None]  # long return from the event day's close at +k sessions
    rule_triggered: bool  # the move was a one-day drop of 7 percent or more

    def fade(self, k: int) -> float | None:
        """The return of trading against the event day's move (a long after a drop, a short after
        a rise) over *k* sessions; None for a flat day or a session with no bar yet."""
        ret = self.rets.get(k)
        if ret is None or self.move == 0:
            return None
        return -ret if self.move > 0 else ret

    def hit(self, k: int) -> bool | None:
        """Whether the verdict's claim held over *k* sessions: a fade paid for ``overreaction``
        (and, for reference, ``unclear``), the move continued for ``further_*``."""
        ret = self.rets.get(k)
        if ret is None:
            return None
        if self.verdict == "further_downside_likely":
            return ret < 0
        if self.verdict == "further_upside_likely":
            return ret > 0
        fade = self.fade(k)
        return None if fade is None else fade > 0


def event_day_for(posted_at: datetime, days: Sequence[date]) -> date | None:
    """The session a post is about: its own ET date when it was made at or after 09:30 and that
    day has a bar, else the last session before it (within five days). None when neither exists."""
    et = posted_at.astimezone(_ET)
    have = set(days)
    if et.time() >= _OPEN:
        return et.date() if et.date() in have else None
    earlier = [d for d in days if d < et.date() and (et.date() - d) <= timedelta(days=5)]
    return max(earlier) if earlier else None


def _returns_from(
    days: Sequence[date], closes: Mapping[date, float], idx: int
) -> dict[int, float | None]:
    entry = closes[days[idx]]
    out: dict[int, float | None] = {}
    for k in HORIZONS:
        out[k] = closes[days[idx + k]] / entry - 1.0 if idx + k < len(days) else None
    return out


def score_post(post: VerdictPost, closes: Mapping[date, float]) -> NewsScore | None:
    """One post scored at +1, +3 and +5 sessions from its event day's close, or None when the
    verdict is not a scored one or there are no closes around its event day."""
    if post.verdict not in SCORED_VERDICTS or not closes:
        return None
    days = sorted(closes)
    event = event_day_for(post.posted_at, days)
    if event is None:
        return None
    idx = days.index(event)
    if idx == 0 or closes[days[idx - 1]] <= 0 or closes[event] <= 0:
        return None
    move = closes[event] / closes[days[idx - 1]] - 1.0
    return NewsScore(
        post_id=post.post_id,
        symbol=post.symbol,
        verdict=post.verdict,
        posted_day=post.posted_at.astimezone(_ET).date(),
        event_day=event,
        move=move,
        rets=_returns_from(days, closes, idx),
        rule_triggered=move <= RULE_DROP,
    )


def rule_population(
    closes_by_symbol: Mapping[str, Mapping[date, float]], start: date, end: date
) -> dict[date, dict[int, float]]:
    """The blanket rule's record: for every stored (symbol, day) in ``[start, end]`` whose
    one-day move was a drop of 7 percent or more, bought at that close, the mean long return at
    +1, +3 and +5 sessions across the symbols that dropped that day (a horizon with no bar yet is
    left out of the mean)."""
    per_day: dict[date, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for closes in closes_by_symbol.values():
        days = sorted(closes)
        for idx in range(1, len(days)):
            day = days[idx]
            if not start <= day <= end or closes[days[idx - 1]] <= 0 or closes[day] <= 0:
                continue
            if closes[day] / closes[days[idx - 1]] - 1.0 > RULE_DROP:
                continue
            for k, ret in _returns_from(days, closes, idx).items():
                if ret is not None:
                    per_day[day][k].append(ret)
            per_day[day]  # a drop with no horizon yet still counts as a rule day
    return {
        d: {k: statistics.fmean(v) for k, v in ks.items() if v} for d, ks in sorted(per_day.items())
    }


@dataclass(frozen=True, slots=True)
class GroupStats:
    n_posts: int
    n_clusters: int  # distinct event days
    mean_fade: dict[int, float | None]  # mean over clusters of the cluster's mean fade
    hit_rate: dict[int, float | None]  # mean over clusters of the cluster's hit share
    minus_rule: dict[int, float | None]  # fade less the rule's, on the event days the rule has


@dataclass(frozen=True, slots=True)
class NewsSummary:
    forward: dict[str, GroupStats]
    smoke: dict[str, GroupStats]
    rule_days: dict[str, int]
    rule_mean: dict[str, dict[int, float | None]]


def _group_stats(
    scores: Sequence[NewsScore], rule: Mapping[date, Mapping[int, float]]
) -> GroupStats:
    by_day: dict[date, list[NewsScore]] = defaultdict(list)
    for s in scores:
        by_day[s.event_day].append(s)
    mean_fade: dict[int, float | None] = {}
    hit_rate: dict[int, float | None] = {}
    minus_rule: dict[int, float | None] = {}
    for k in HORIZONS:
        fades: list[float] = []
        hits: list[float] = []
        diffs: list[float] = []
        for day, group in sorted(by_day.items()):
            f = [x for x in (g.fade(k) for g in group) if x is not None]
            h = [1.0 if x else 0.0 for x in (g.hit(k) for g in group) if x is not None]
            if f:
                fades.append(statistics.fmean(f))
                if day in rule and k in rule[day]:
                    diffs.append(statistics.fmean(f) - rule[day][k])
            if h:
                hits.append(statistics.fmean(h))
        mean_fade[k] = statistics.fmean(fades) if fades else None
        hit_rate[k] = statistics.fmean(hits) if hits else None
        minus_rule[k] = statistics.fmean(diffs) if diffs else None
    return GroupStats(len(scores), len(by_day), mean_fade, hit_rate, minus_rule)


def summarize_news(
    scores: Iterable[NewsScore],
    rule: Mapping[date, Mapping[int, float]],
    *,
    forward_from: date = NEWS_FORWARD_FROM,
) -> NewsSummary:
    """Per verdict, the forward window (posts from *forward_from* on) and the smoke test (the
    earlier posts), never pooled, plus the rule's own record in each window."""
    rows = list(scores)
    windows = {
        "forward": [s for s in rows if s.posted_day >= forward_from],
        "smoke": [s for s in rows if s.posted_day < forward_from],
    }
    groups = {
        w: {v: _group_stats([s for s in ws if s.verdict == v], rule) for v in SCORED_VERDICTS}
        for w, ws in windows.items()
    }
    rule_days: dict[str, int] = {}
    rule_mean: dict[str, dict[int, float | None]] = {}
    for w in windows:
        days = {d: ks for d, ks in rule.items() if (d >= forward_from) == (w == "forward")}
        rule_days[w] = len(days)
        rule_mean[w] = {
            k: (
                statistics.fmean([ks[k] for ks in days.values() if k in ks])
                if any(k in ks for ks in days.values())
                else None
            )
            for k in HORIZONS
        }
    return NewsSummary(groups["forward"], groups["smoke"], rule_days, rule_mean)


# --------------------------------------------------------------------------- the readers


def load_spy_bars(since: date) -> dict[date, Bar]:
    """SPY's unadjusted daily bars from ``price_history`` on or after *since*."""
    with session_scope() as s:
        rows = s.execute(
            select(
                PriceHistoryRow.obs_date,
                PriceHistoryRow.open,
                PriceHistoryRow.high,
                PriceHistoryRow.low,
                PriceHistoryRow.close,
            ).where(PriceHistoryRow.symbol == "SPY", PriceHistoryRow.obs_date >= since)
        ).all()
    return {d: Bar(d, float(o), float(h), float(low), float(c)) for d, o, h, low, c in rows}


def load_closes(since: date) -> dict[str, dict[date, float]]:
    """Every symbol's stored closes on or after *since* (the rule's population and the posts')."""
    out: dict[str, dict[date, float]] = defaultdict(dict)
    with session_scope() as s:
        rows = s.execute(
            select(PriceHistoryRow.symbol, PriceHistoryRow.obs_date, PriceHistoryRow.close).where(
                PriceHistoryRow.obs_date >= since
            )
        ).all()
    for sym, d, close in rows:
        out[sym][d] = float(close)
    return dict(out)


def load_verdict_posts() -> list[VerdictPost]:
    """Every stored post whose explanation carries a scored verdict, oldest first. Empty when the
    news database does not exist or cannot be opened."""
    out: list[VerdictPost] = []
    with news_readonly.read_only_session() as session:
        if session is None:
            return out
        for row in news_queries.posts_with_subject(session):
            payload = row.payload if isinstance(row.payload, dict) else {}
            explanation = payload.get("explanation")
            verdict = explanation.get("verdict") if isinstance(explanation, dict) else None
            if verdict in SCORED_VERDICTS and row.subject:
                out.append(
                    VerdictPost(
                        post_id=row.id,
                        symbol=row.subject.upper(),
                        posted_at=news_queries.aware_utc(row.posted_at),
                        verdict=str(verdict),
                    )
                )
    return out


# --------------------------------------------------------------------------- the reports


def _pct(value: float | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value * 100:+.{digits}f}%"


def _share(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def spreads_report(today: date) -> str:
    """The spreads plans' scoring as text (counts beside every rate)."""
    plans = spreads_view.day_plans()
    if plans is None:
        return "Spreads plans: spreads.db is missing or unreadable, nothing scored.\n"
    since = min((p.day for p in plans), default=today)
    scores, s = score_spreads_plans(plans, load_spy_bars(since))
    lines = [
        f"Spreads plans, bias against SPY open-to-close ({today.isoformat()})",
        f"  plans {s.n_plans}: scored {s.n_scored}, missing {s.n_missing} "
        f"(failed or local model), no SPY bar {s.n_no_bar}",
        f"  directional calls {s.n_directional} on {s.n_directional} days: hits {s.hits}, "
        f"hit rate {_share(s.hit_rate)} against base rate {_share(s.base_rate)} "
        f"(neutral plans {s.n_neutral}, not scored)",
        f"  skip conditions {s.skips_total}: unscorable {s.skips_unscorable}, "
        f"fired {s.skips_fired}, held {s.skips_held}",
        "  Expected result: no edge. Counts, not rates, are the evidence.",
    ]
    for sc in scores:
        if sc.status == "scored" and sc.hit is not None:
            lines.append(
                f"    {sc.day.isoformat()} {sc.bias:<8} SPY {_pct(sc.ret_oc, 2)} "
                f"{'hit' if sc.hit else 'miss'}"
            )
    return "\n".join(lines) + "\n"


def news_report(today: date, *, forward_from: date = NEWS_FORWARD_FROM) -> str:
    """The news verdicts' scoring as text, forward window and smoke test apart."""
    posts = load_verdict_posts()
    start = min((p.posted_at.astimezone(_ET).date() for p in posts), default=today) - timedelta(
        days=14
    )
    closes = load_closes(min(start, forward_from - timedelta(days=60)))
    scores = [sc for p in posts if (sc := score_post(p, closes.get(p.symbol, {}))) is not None]
    summary = summarize_news(
        scores, rule_population(closes, date(2000, 1, 1), today), forward_from=forward_from
    )
    lines = [
        f"News verdicts, fades at +1/+3/+5 sessions against the buy-a-7%-drop rule ({today.isoformat()})",
        f"  verdict posts {len(posts)}: scored {len(scores)}, unscorable {len(posts) - len(scores)}",
        "  Expected result: no edge. Counts, not rates, are the evidence.",
    ]
    for window, groups in (("forward", summary.forward), ("smoke test", summary.smoke)):
        key = "forward" if window == "forward" else "smoke"
        lines.append(
            f"  {window} ({'posts from ' + forward_from.isoformat() if key == 'forward' else 'earlier posts'}):"
            f" rule days {summary.rule_days[key]}, rule mean "
            + " / ".join(_pct(summary.rule_mean[key][k]) for k in HORIZONS)
        )
        for verdict, g in groups.items():
            if g.n_posts == 0:
                continue
            lines.append(
                f"    {verdict}: posts {g.n_posts}, event-day clusters {g.n_clusters}; fade "
                + " / ".join(_pct(g.mean_fade[k]) for k in HORIZONS)
                + "; hit "
                + " / ".join(_share(g.hit_rate[k]) for k in HORIZONS)
                + "; fade less rule "
                + " / ".join(_pct(g.minus_rule[k]) for k in HORIZONS)
            )
    return "\n".join(lines) + "\n"


def combined_report(today: date) -> str:
    """Both streams, the file the scripts write."""
    return f"# Free streams, {today.isoformat()}\n\n```\n{spreads_report(today)}\n{news_report(today)}```\n"


__all__ = [
    "Bar",
    "DayPlanRecord",
    "NewsScore",
    "NewsSummary",
    "PlanScore",
    "SpreadsSummary",
    "VerdictPost",
    "combined_report",
    "event_day_for",
    "load_closes",
    "load_spy_bars",
    "load_verdict_posts",
    "news_report",
    "parse_skip",
    "rule_population",
    "score_plan",
    "score_post",
    "score_spreads_plans",
    "spreads_report",
    "summarize_news",
    "summarize_plans",
]
_ = UTC  # the stored clocks are naive UTC; aware conversion lives in news_queries.aware_utc
