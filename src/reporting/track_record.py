"""The track record Claude reads (Mastermind spec §8.5, ruling D18 / R13; Mastermind B1 Task 12).

A deterministic block rebuilt from scratch on every call, with a hard size limit:

1. the account summary, always (the Run 2 scoreboard lines, then the system's own trades);
2. per-cell lines only where earned: a cell is (name or class) x strategy x regime, shown only at
   n >= 10 closed trades, with a Wilson interval on the win rate, and only for the names the call
   is about;
3. Run 1 as one labelled line, never cells;
4. at most 40 lines and about 1.5K tokens (characters / 4): past it the lowest-n cells drop first,
   and the block says how many were dropped and how many were under n = 10.

Claude's own opinions, prose and lever record never appear here (decision 1; §11.8 shows its
scorecard only from n >= 100, which B1 never reaches). Read-only reporting tier: the pure
functions come first, the loader (``build_track_block``) at the bottom.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.common import fact_types
from src.common.config import get_config, get_regime_cfg
from src.common.fact_types import DAILY, Fact, FactBlock
from src.common.market_hours import session_close
from src.common.schemas import CloseReason, OptionRight, PnlLeg, VerdictOutcome
from src.common.universe import is_leveraged_etf
from src.reporting import run_record
from src.reporting.pnl import build_legs
from src.reporting.scoreboard import Scoreboard, build_scoreboard
from src.storage import run_boundary
from src.storage.db import session_scope
from src.storage.models import CandidateRow, OrderRow, SizingActionRow

log = logging.getLogger(__name__)

MIN_N = 10
MAX_LINES = 40
MAX_TOKENS = 1500


@dataclass(frozen=True, slots=True)
class Cell:
    name: str  # an underlying, or "class:<leveraged|index|tech_linked|other>"
    strategy: str  # "csp" | "cc"
    regime: str  # the regime at the opening ("normal", "caution", ... or "unknown")
    n: int  # closed trades
    wins: int  # closed with net P&L > 0
    avg_pnl: float  # dollars per trade
    loss_exits: int
    assignments: int
    rolls: int
    withheld_rules: float | None = None  # the deterministic sizing actions' value in the cell
    withheld_expiry: float | None = None


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson score interval for *wins* of *n* (both bounds in [0, 1])."""
    if n <= 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def tokens(lines: Sequence[str]) -> int:
    """The block's size estimate: characters / 4, rounded up."""
    return math.ceil(sum(len(x) + 1 for x in lines) / 4)


def _money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def cell_line(c: Cell) -> str:
    lo, hi = wilson(c.wins, c.n)
    line = (
        f"{c.name} {c.strategy} in {c.regime}: n={c.n}, win {c.wins / c.n:.0%} "
        f"(95% {lo:.0%}-{hi:.0%}), avg {_money(c.avg_pnl)}, loss exits {c.loss_exits}, "
        f"assigned {c.assignments}, rolled {c.rolls}"
    )
    if c.withheld_rules is not None and c.withheld_expiry is not None:
        line += (
            f"; sizing limits withheld {_money(c.withheld_rules)} (rules) / "
            f"{_money(c.withheld_expiry)} (expiry)"
        )
    return line


def render_track(
    summary: Sequence[str],
    cells: Sequence[Cell],
    run1_line: str | None,
    names: set[str],
    *,
    min_n: int = MIN_N,
    max_lines: int = MAX_LINES,
    max_tokens: int = MAX_TOKENS,
) -> tuple[list[str], int, int]:
    """``(lines, dropped, suppressed)``. *summary* lines always come first (they are never
    dropped), then *run1_line*, then the earned cells for *names* (a cell named
    ``class:<x>`` is wanted when *names* holds it), highest n first. *suppressed* counts the wanted
    cells under *min_n*; *dropped* the earned cells the size limit removed, lowest n first."""
    wanted = [c for c in cells if c.name in names]
    earned = sorted((c for c in wanted if c.n >= min_n), key=lambda c: (-c.n, c.name, c.regime))
    suppressed = len(wanted) - len(earned)
    head = list(summary) + ([run1_line] if run1_line else [])
    kept = list(earned)
    dropped = 0

    def build() -> list[str]:
        out = head + [cell_line(c) for c in kept]
        if dropped or suppressed:
            out.append(
                f"({dropped} cell(s) dropped by the size limit; {suppressed} under n={min_n} "
                "not shown)"
            )
        return out

    lines = build()
    while kept and (len(lines) > max_lines or tokens(lines) > max_tokens):
        kept.pop()  # the lowest-n cell
        dropped += 1
        lines = build()
    return lines, dropped, suppressed


# --- the loader --------------------------------------------------------------------------------
# Everything below reads the trading DB (closed legs, candidates, sizing_actions, the run
# boundary), the scoreboard and the Run 1 record, and writes nothing.

_ET = ZoneInfo("America/New_York")
_SOURCE = "closed trades since the run began, sizing_actions, the scoreboard"
_CLAUDE_KINDS = frozenset({"claude_cut", "claude_cut_unapplied"})  # excluded: §8.5, §11.8
_ID_CHUNK = 500
_PCT = re.compile(r"(\d+(?:\.\d+)?)%")


def class_of(name: str) -> str:
    """The class a name belongs to (R-D1): leveraged, then broad index, then tech-linked, else
    other. One class per name, in that order (``QQQ`` is index, ``TQQQ`` leveraged)."""
    sym = name.upper()
    if is_leveraged_etf(sym):
        return "class:leveraged"
    index = get_config().risk.get("portfolio", {}).get("broad_index_etfs") or []
    if sym in {str(s).upper() for s in index}:
        return "class:index"
    if sym in {str(s).upper() for s in get_regime_cfg().tech_linked}:
        return "class:tech_linked"
    return "class:other"


def _label(right: str) -> str:
    """The cell's strategy for a short on this right: a put-write is a ``csp``, a call-write a
    ``cc`` (a roll's new short is labelled by its right too)."""
    return "csp" if right == OptionRight.PUT else "cc"


@dataclass(frozen=True, slots=True)
class _Action:
    """A resolved, non-Claude ``sizing_actions`` row, as plain values."""

    underlying: str
    strategy: str  # "csp" | "cc"
    regime: str
    rules: float
    expiry: float


@dataclass(slots=True)
class _Acc:
    n: int = 0
    wins: int = 0
    pnl: float = 0.0
    loss_exits: int = 0
    assignments: int = 0
    rolls: int = 0
    rules: float | None = None
    expiry: float | None = None


def build_cells(
    legs: Sequence[PnlLeg], regimes: dict[str, str], actions: Sequence[_Action]
) -> list[Cell]:
    """One cell per (name or class) x strategy x regime that has a closed leg, with the sizing
    actions of the same cell attached. *regimes* maps a candidate id to the regime at its opening;
    a leg with none reads ``unknown``. Pure."""
    acc: dict[tuple[str, str, str], _Acc] = {}
    for leg in legs:
        if leg.net_pnl is None or not leg.underlying:
            continue
        strategy, regime = _label(leg.right), regimes.get(leg.candidate_id) or "unknown"
        for name in (leg.underlying.upper(), class_of(leg.underlying)):
            a = acc.setdefault((name, strategy, regime), _Acc())
            a.n += 1
            a.wins += 1 if leg.net_pnl > 0 else 0
            a.pnl += leg.net_pnl
            a.loss_exits += 1 if leg.close_reason == CloseReason.LOSS_EXIT else 0
            a.assignments += 1 if leg.outcome == VerdictOutcome.ASSIGNED else 0
            a.rolls += 1 if leg.close_reason == CloseReason.ROLL else 0
    for act in actions:
        regime = act.regime or "unknown"
        for name in (act.underlying.upper(), class_of(act.underlying)):
            hit = acc.get((name, act.strategy, regime))
            if hit is not None:
                hit.rules = (hit.rules or 0.0) + act.rules
                hit.expiry = (hit.expiry or 0.0) + act.expiry
    return [
        Cell(
            name,
            strategy,
            regime,
            a.n,
            a.wins,
            a.pnl / a.n,
            a.loss_exits,
            a.assignments,
            a.rolls,
            a.rules,
            a.expiry,
        )
        for (name, strategy, regime), a in acc.items()
    ]


def _pct(v: float | None, *, signed: bool = True) -> str:
    return "n/a" if v is None else (f"{v:+.1f}%" if signed else f"{v:.1f}%")


def _num(v: float | None, fmt: str) -> str:
    return "n/a" if v is None else format(v, fmt)


def _vals(*v: float | None) -> tuple[float, ...]:
    return tuple(x for x in v if x is not None)


def account_fact(sb: Scoreboard) -> Fact:
    """Summary line 1: the run's return against the benchmark, betas, drawdown and mandate."""
    excess = "n/a" if sb.excess_pct is None else f"{sb.excess_pct:+.1f} pts"
    leg = f" ({sb.mandate.leg} leg)" if sb.mandate.leg else ""
    start = sb.start.isoformat() if sb.start else "n/a"
    text = (
        f"Run {sb.run if sb.run is not None else 'n/a'} since {start}: account "
        f"{_pct(sb.return_pct)} vs benchmark {_pct(sb.bench_return_pct)} (excess {excess}); "
        f"beta20 {_num(sb.beta20, '.2f')} beta60 {_num(sb.beta60, '.2f')}; "
        f"drawdown {_pct(sb.drawdown_pct, signed=False)} vs benchmark "
        f"{_pct(sb.bench_drawdown_pct, signed=False)}; mandate {sb.mandate.state}{leg}"
    )
    values = _vals(
        sb.return_pct,
        sb.bench_return_pct,
        sb.excess_pct,
        sb.beta20,
        sb.beta60,
        sb.drawdown_pct,
        sb.bench_drawdown_pct,
    )
    return Fact("track.account", text, values)


def trades_fact(legs: Sequence[PnlLeg]) -> Fact:
    """Summary line 2: the system's closed trades this run."""
    closed = [leg for leg in legs if leg.net_pnl is not None]
    n = len(closed)
    wins = sum(1 for leg in closed if (leg.net_pnl or 0.0) > 0)
    loss = sum(1 for leg in closed if leg.close_reason == CloseReason.LOSS_EXIT)
    assigned = sum(1 for leg in closed if leg.outcome == VerdictOutcome.ASSIGNED)
    rolled = sum(1 for leg in closed if leg.close_reason == CloseReason.ROLL)
    avg = sum(leg.net_pnl or 0.0 for leg in closed) / n if n else None
    win = wins / n * 100.0 if n else None
    text = (
        f"system trades closed this run: n={n}, win {_num(win, '.0f') + '%' if n else 'n/a'}, "
        f"avg {_money(avg) if avg is not None else 'n/a'}, loss exits {loss}, "
        f"assigned {assigned}, rolled {rolled}"
    )
    return Fact(
        "track.trades", text, _vals(float(n), win, avg, float(loss), float(assigned), float(rolled))
    )


def sizing_fact(actions: Sequence[_Action] | None) -> Fact:
    """Summary line 3: what the deterministic sizing limits withheld, under both valuations."""
    if actions is None:
        return Fact("track.sizing", "sizing limits this run: n/a")
    k = len(actions)
    if not k:
        return Fact("track.sizing", "sizing limits this run: 0 resolved actions", (0.0,))
    rules, expiry = sum(a.rules for a in actions), sum(a.expiry for a in actions)
    return Fact(
        "track.sizing",
        f"sizing limits this run: {k} resolved actions withheld {_money(rules)} (rules) / "
        f"{_money(expiry)} (expiry)",
        (float(k), rules, expiry),
    )


def _cell_values(c: Cell) -> tuple[float, ...]:
    lo, hi = wilson(c.wins, c.n)
    return _vals(
        float(c.n),
        c.wins / c.n * 100.0,
        95.0,
        lo * 100.0,
        hi * 100.0,
        c.avg_pnl,
        float(c.loss_exits),
        float(c.assignments),
        float(c.rolls),
        c.withheld_rules if c.withheld_expiry is not None else None,
        c.withheld_expiry if c.withheld_rules is not None else None,
    )


def _cell_fact(c: Cell) -> Fact:
    return Fact(f"track.cell.{c.name}.{c.strategy}.{c.regime}", cell_line(c), _cell_values(c))


def _et_day_bounds(day: date) -> tuple[datetime, datetime]:
    """[start, end) of an ET day as naive UTC datetimes (the DB's convention)."""
    nxt = day + timedelta(days=1)
    start = datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=_ET).astimezone(UTC)
    return start.replace(tzinfo=None), end.replace(tzinfo=None)


def _covered_call_sold(session, underlying: str, day: date) -> bool:  # noqa: ANN001
    """True when a covered-call order on *underlying* was created on the ET day *day*."""
    start, end = _et_day_bounds(day)
    return (
        session.query(OrderRow.id)
        .filter(
            OrderRow.created_at >= start,
            OrderRow.created_at < end,
            func.json_extract(OrderRow.snapshot, "$.underlying") == underlying,
            func.json_extract(OrderRow.snapshot, "$.strategy") == "covered_call",
        )
        .first()
        is not None
    )


def _load_actions(since: datetime) -> list[_Action]:
    """The run's resolved sizing actions that are not Claude's (``claude_cut*`` rows stay out
    until a bucket holds 100 resolved items, which B1 never reaches: §8.5, §11.8). A
    ``cc_breakout_floor`` row whose covered call was sold that day withheld nothing and is left
    out, as the counterfactual report leaves it out."""
    out: list[_Action] = []
    with session_scope() as s:
        rows = (
            s.execute(
                select(SizingActionRow)
                .where(
                    SizingActionRow.created_at >= since,
                    SizingActionRow.resolved_at.is_not(None),
                    SizingActionRow.kind.not_in(sorted(_CLAUDE_KINDS)),
                )
                .order_by(SizingActionRow.id)
            )
            .scalars()
            .all()
        )
        for row in rows:
            if row.kind == "cc_breakout_floor" and _covered_call_sold(
                s, row.underlying, row.action_day
            ):
                continue
            out.append(
                _Action(
                    row.underlying,
                    _label(row.right),
                    (row.regime or "").lower(),
                    row.shadow_pnl_rules or 0.0,
                    row.shadow_pnl_expiry or 0.0,
                )
            )
    return out


def _load_regimes(candidate_ids: Sequence[str]) -> dict[str, str]:
    """``{candidate_id: regime}`` from each opening candidate's ``payload.sizing.regime``."""
    out: dict[str, str] = {}
    ids = sorted(set(candidate_ids))
    with session_scope() as s:
        for i in range(0, len(ids), _ID_CHUNK):
            rows = s.execute(
                select(CandidateRow.candidate_id, CandidateRow.payload).where(
                    CandidateRow.candidate_id.in_(ids[i : i + _ID_CHUNK])
                )
            ).all()
            for cid, payload in rows:
                sizing = (payload or {}).get("sizing") if isinstance(payload, dict) else None
                regime = sizing.get("regime") if isinstance(sizing, dict) else None
                if regime:
                    out[cid] = str(regime).lower()
    return out


def _last_close_at_or_before(now: datetime) -> datetime | None:
    """The newest regular-session close (an aware UTC instant) that is not after *now*."""
    day = now.astimezone(_ET).date()
    for back in range(11):
        d = day - timedelta(days=back)
        close = session_close(d)
        if close is None:
            continue
        at = datetime.combine(d, close, tzinfo=_ET).astimezone(UTC)
        if at <= now:
            return at
    return None


def _as_of(now: datetime, legs: Sequence[PnlLeg]) -> datetime | None:
    """The newer of the last session close (the scoreboard's day) and the newest closed leg's
    close, neither after *now*. The block is rebuilt on every call, so what ages it is the data it
    reads: the last settled session, or a trade that closed after it."""
    stamps = [
        at
        for at in (
            [_last_close_at_or_before(now)]
            + [leg.closed_at.replace(tzinfo=UTC) for leg in legs if leg.closed_at is not None]
        )
        if at is not None and at <= now
    ]
    return max(stamps) if stamps else None


def _read[T](label: str, fn: Callable[[], T], default: T, unavailable: list[str]) -> T:
    """Run one read; a failure is logged, named in the block's note and replaced by *default*."""
    try:
        return fn()
    except Exception:
        log.warning("track_record: %s unavailable", label, exc_info=True)
        unavailable.append(label)
        return default


def build_track_block(
    now: datetime, names: Sequence[str], *, max_tokens: int = MAX_TOKENS
) -> FactBlock:
    """The TRACK RECORD block for a call about *names* (symbols; each name's class is added).

    The summary lines come first and are never dropped: the scoreboard (return against the
    benchmark, betas, drawdown, mandate), the run's closed trades, what the sizing limits
    withheld, then Run 1 as one line. Cells follow, earned ones only (n >= 10). The rendered
    block fits 40 lines and *max_tokens*; the lowest-n cells go first and ``dropped`` counts
    them. A run with no boundary has no track record: ``as_of`` is ``None`` and the block reads
    stale, showing nothing."""
    boundary = run_boundary.current()
    if boundary is None:
        return FactBlock(
            "TRACK RECORD", "TR", (), None, DAILY, _SOURCE, note="no run boundary marked"
        )
    unavailable: list[str] = []
    today = now.astimezone(_ET).date()
    since = boundary.at.replace(tzinfo=None)

    def closed_legs() -> list[PnlLeg]:
        legs = build_legs(session_scope, since=boundary.day)  # type: ignore[arg-type]
        # the day filter is by ET date: an earlier trade on the boundary day is still Run 1's
        return [leg for leg in legs if leg.opened_at >= since and leg.net_pnl is not None]

    legs: list[PnlLeg] = _read("closed trades", closed_legs, [], unavailable)

    def scoreboard() -> Scoreboard:
        return build_scoreboard(today)

    board = _read(
        "scoreboard",
        scoreboard,
        Scoreboard(boundary.run, boundary.day, today),
        unavailable,
    )
    actions: list[_Action] | None = _read(
        "sizing_actions", lambda: _load_actions(since), None, unavailable
    )
    regimes: dict[str, str] = _read(
        "regimes", lambda: _load_regimes([leg.candidate_id for leg in legs]), {}, unavailable
    )
    run1 = run_record.run1_line()[0]

    wanted = {n.upper() if not n.startswith("class:") else n for n in names}
    wanted |= {class_of(n) for n in wanted if not n.startswith("class:")}
    cells = build_cells(legs, regimes, actions or [])
    earned = sum(1 for c in cells if c.name in wanted and c.n >= MIN_N)

    head = [account_fact(board), trades_fact(legs), sizing_fact(actions)]
    if run1:
        head.append(Fact("track.run1", run1, tuple(float(x) for x in _PCT.findall(run1))))
    by_text = {f.text: f for f in [*head, *(_cell_fact(c) for c in cells)]}
    summary = [f.text for f in head[:3]]
    as_of = _as_of(now, legs)

    # render_track measures its own lines; the block adds a header, ids and a "left out" line, so
    # shrink the budget by whatever the rendered block still overshoots until it fits.
    cap_tokens, cap_lines = max_tokens, MAX_LINES
    block = FactBlock("TRACK RECORD", "TR", (), as_of, DAILY, _SOURCE)
    for _ in range(64):
        lines, dropped, suppressed = render_track(
            summary,
            cells,
            run1,
            wanted,
            max_lines=cap_lines,
            max_tokens=cap_tokens,
        )
        notes = []
        if unavailable:
            notes.append("unavailable: " + ", ".join(unavailable))
        if suppressed:
            notes.append(f"{suppressed} cell(s) under n={MIN_N} not shown")
        block = FactBlock(
            "TRACK RECORD",
            "TR",
            tuple(by_text[x] for x in lines if x in by_text),
            as_of,
            DAILY,
            _SOURCE,
            dropped=dropped,
            note=f"({'; '.join(notes)})" if notes else "",
        )
        if as_of is None or dropped >= earned:
            break
        rendered = fact_types.render_block(block, as_of)
        over_tokens = fact_types.tokens(rendered) - max_tokens
        over_lines = rendered.count("\n") + 1 - MAX_LINES
        if over_tokens <= 0 and over_lines <= 0:
            break
        cap_tokens -= max(over_tokens, 0)
        cap_lines -= max(over_lines, 0)
    return block
