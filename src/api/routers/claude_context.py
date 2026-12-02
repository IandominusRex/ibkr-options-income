"""GET /claude/context — what each Claude call knows (market picture spec section 11).

Read-only. The regime and its suspension come from the trading database's ``system_settings``
through the shared ``read_setting``; the picture, the dropped list and the dossiers come from
``data/news.db`` through ``src/api/news_db.py``'s ``mode=ro`` session and the Session-parameterised
readers in ``src.news.store.queries`` (this module never imports the news process's read-write
engine). The limits shown are read from ``config/risk_limits.yaml`` — the same typed accessors the
sizer uses — so the page cannot disagree with what the gate applies. A missing or older
``news.db`` answers ``available: false`` or empty lists, a missing regime state ``regime: null``;
never a 500.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.claude_calls import CALLS
from src.api.deps import OwnerUser, TradingDb
from src.api.models.claude_context import (
    AuditsResponse,
    CallContextOut,
    ClaudeContextResponse,
    DossierOut,
    DroppedOut,
    EpisodeCountsOut,
    EpisodeLeverOut,
    EpisodesResponse,
    KnowledgeBlockOut,
    KnowledgeFactOut,
    KnowledgeResponse,
    KnowledgeSnapshotOut,
    LeveragedLimitOut,
    PlanAvailabilityOut,
    PlanBriefOut,
    PlanCheckFalsifierOut,
    PlanCheckOut,
    PlanDayOut,
    PlanFalsifierOut,
    PlanFlagOut,
    PlanItemOut,
    PlanResponse,
    RegimeLimitOut,
    RungOut,
    SizingActionOut,
    SizingActionsResponse,
    WeekVerdictOut,
)
from src.api.models.common import as_utc, as_utc_opt
from src.api.news_db import news_read_session
from src.api.portfolio_source import read_portfolio
from src.api.settings_read import read_setting
from src.common import brief_view
from src.common.books import is_spreads_underlying
from src.common.config import (
    get_claude_cut_cfg,
    get_config,
    get_leveraged_sizing_cfg,
    get_regime_cfg,
)
from src.common.fact_types import PREFIXES
from src.common.market_hours import is_trading_day, next_session, previous_session
from src.common.schemas import RegimeState
from src.common.universe import effective_universe
from src.news.schemas import TriageView
from src.news.store import queries
from src.storage.models import (
    DecisionEpisodeRow,
    PlanCapRecordRow,
    ReviewOutcomeRow,
    SizingActionRow,
)
from src.storage.regime_state import STATE_KEY, SUSPENDED_KEY

log = logging.getLogger(__name__)

router = APIRouter(prefix="/claude", tags=["claude"])
ET = ZoneInfo("America/New_York")

# The trading process's per-day bookkeeping for Claude's cut (``src/notify/sender.py::_CUT_STATE_KEY``):
# {"day": ET date, "reviewed": [...], "breaker_alerted": bool}. Spelled out here because this module
# cannot import the sender (it would load the Telegram stack into the API); a test keeps the two equal.
_CUT_STATE_KEY = "claude_cut_state"

_DROPPED_WINDOW = timedelta(days=7)
_DROPPED_CAP = 100  # the list is the latest of them; ``dropped_total`` says how many there were
_DEFAULT_LEVERAGE = 3  # a leveraged ETF missing from the operator's map: the strictest factor
_PROMOTED_PREFIX = "promoted late:"
_WAS = "; was: "


def _now() -> datetime:
    return datetime.now(UTC)


def _regime_state(db: Session) -> RegimeState | None:
    """The trading process's persisted regime, or None (never written, or no longer valid)."""
    raw = read_setting(db, STATE_KEY)
    if not raw:
        return None
    try:
        return RegimeState.model_validate_json(raw)
    except ValidationError:
        log.warning("claude context: the stored regime state is unreadable", exc_info=True)
        return None


def _suspended_today(db: Session, today_et: str) -> bool:
    return read_setting(db, SUSPENDED_KEY) == today_et


def _breaker_tripped_today(db: Session, today_et: str) -> bool:
    """True when Claude's daily cut breaker tripped today (ET): the sender's day state says so.

    A state for another day, a missing setting and anything that is not the expected JSON object
    all read as not tripped, as the sender itself treats them (it starts a fresh day).
    """
    raw = read_setting(db, _CUT_STATE_KEY)
    if not raw:
        return False
    try:
        state = json.loads(raw)
    except ValueError:
        return False
    return (
        isinstance(state, dict)
        and state.get("day") == today_et
        and state.get("breaker_alerted") is True
    )


def _limits(state: RegimeState | None) -> tuple[bool, list[RegimeLimitOut]]:
    """``(regime enabled, the CSP limits of each index's current regime)``.

    The limits are those the regime *would* apply; whether they are in force today is
    ``enabled`` and not ``suspended_today``. An invalid ``regime:`` block (the trading service
    refuses it at first use) shows no limits rather than failing the page.
    """
    try:
        cfg = get_regime_cfg()
    except ValueError:
        log.warning("claude context: regime config is invalid", exc_info=True)
        return True, []
    if state is None:
        return cfg.enabled, []
    csp = cfg.csp
    out: list[RegimeLimitOut] = []
    for ix in (state.spy, state.qqq):
        r = ix.effective
        out.append(
            RegimeLimitOut(
                index=ix.index,
                regime=r,
                budget_pct=round(csp.budget_multiplier[r] * 100, 1),
                per_trade_pct=round(csp.per_trade_fraction[r] * 100, 1),
                max_new_per_day=csp.max_new_per_day[r],
                floor_new_per_day=csp.floor_new_per_day[r],
            )
        )
    return cfg.enabled, out


def _leveraged() -> tuple[bool, list[LeveragedLimitOut]]:
    """``(enabled, the per-trade ceiling of each leveraged ETF in the universe)``."""
    try:
        cfg = get_leveraged_sizing_cfg()
    except ValueError:
        log.warning("claude context: leveraged_sizing config is invalid", exc_info=True)
        return True, []
    if not cfg.enabled:
        return False, []
    names = {str(s).upper() for s in get_config().universe.get("leveraged_etfs") or []}
    out = []
    for symbol in sorted(names):
        factor = cfg.leverage.get(symbol, _DEFAULT_LEVERAGE)
        out.append(
            LeveragedLimitOut(
                symbol=symbol,
                leverage=factor,
                calm_fraction=cfg.per_trade_fraction["calm"][factor],
                stressed_fraction=cfg.per_trade_fraction["stressed"][factor],
            )
        )
    return True, out


def _cut_mode() -> tuple[Literal["applied", "record_only"], Literal["paper", "live"]]:
    """Whether Claude's size cut changes the size sent, for the account this API runs against.
    (The daily breaker can still stop a cut on the day; that is not a mode.)"""
    live = get_config().is_live
    try:
        cfg = get_claude_cut_cfg()
    except ValueError:
        log.warning("claude context: claude_cut config is invalid", exc_info=True)
        return "record_only", "live" if live else "paper"
    applied = cfg.apply_live if live else cfg.apply_in_paper
    return ("applied" if applied else "record_only"), ("live" if live else "paper")


def _held(db: Session) -> set[str]:
    """Held underlyings from the trading DB reading the API already uses (never
    ``src.news.collectors``: that module loads the news process's read-write engine)."""
    snap = read_portfolio(db).snapshot
    positions = snap.positions if snap else []
    return {(p.underlying or p.symbol).upper() for p in positions if p.position != 0}


def _covered(held: set[str]) -> list[str]:
    """The names that get a dossier: ``would_own`` + ``actively_wheeling`` (the effective
    universe, web overrides included) + every held underlying, spreads names out. This mirrors
    ``src.news.dossier.dossier_symbols`` (which cannot be imported here)."""
    u = effective_universe()
    names = {str(s).upper() for k in ("would_own", "actively_wheeling") for s in u.get(k) or []}
    return sorted(n for n in names | held if n and not is_spreads_underlying(n))


def _dismissal_reason(reason: str) -> str:
    """The reason a story was dismissed. A promoted row's stored reason is
    ``promoted late: <move>% (<basis>); was: <the dismissal reason>`` (cut at 160 characters), so
    the promotion text is dropped; when the cut took the original reason, it reads as empty."""
    if not reason.startswith(_PROMOTED_PREFIX):
        return reason
    return reason.split(_WAS, 1)[1] if _WAS in reason else ""


def _dropped(s: Session, now: datetime) -> tuple[list[DroppedOut], int, int]:
    """``(the latest dropped stories, how many there were, how many nobody reviewed)``, last 7 days.

    Dropped = judged noise (pile 3) plus any story the market-reaction check promoted later
    (those left pile 3, so they are found by their ``promoted_at``). Not reviewed = outside the
    ranked batch: nobody judged them.
    """
    rows = queries.triage_since(s, now - _DROPPED_WINDOW)
    floor = datetime.min.replace(tzinfo=UTC)

    def key(t: TriageView) -> datetime:
        return t.judged_at or floor

    dropped = sorted(
        (t for t in rows if t.pile == 3 or t.promoted_at is not None), key=key, reverse=True
    )
    out = [
        DroppedOut(
            cluster_id=t.cluster_id,
            headline=t.headline,
            reason=_dismissal_reason(t.reason),
            judged_at=t.judged_at,
            promoted=t.promoted_at is not None,
            promoted_move_pct=t.promoted_move_pct,
        )
        for t in dropped[:_DROPPED_CAP]
    ]
    return out, len(dropped), sum(1 for t in rows if t.pile is None)


def _dossiers(s: Session, covered: list[str], held: set[str]) -> tuple[list[DossierOut], list[str]]:
    """The covered names' newest dossiers (held names first, then alphabetical), and the covered
    names that have none yet."""
    found = queries.latest_dossiers(s, covered)
    out = [
        DossierOut(
            symbol=d.symbol,
            kind=d.kind,
            health=d.health,
            health_why=d.health_why,
            held=d.symbol.upper() in held,
            story=d.story,
            story_evidence=d.story_evidence,
            reported=d.reported,
            events=d.events,
            profile=d.profile,
            facts=d.facts,
            facts_at=as_utc(d.facts_at),
            prose_at=as_utc_opt(d.prose_at),
            stale=d.stale,
        )
        for d in found.values()
    ]
    out.sort(key=lambda d: (not d.held, d.symbol))
    return out, [c for c in covered if c not in found]


@router.get("/context", response_model=ClaudeContextResponse)
def context(_: OwnerUser, db: TradingDb) -> ClaudeContextResponse:
    now = _now()
    state = _regime_state(db)
    regime_enabled, limits = _limits(state)
    leveraged_enabled, leveraged = _leveraged()
    cut_mode, account = _cut_mode()
    held = _held(db)
    today = now.astimezone(ET).date().isoformat()
    base = ClaudeContextResponse(
        as_of=now,
        available=False,
        regime=state,
        regime_enabled=regime_enabled,
        suspended_today=_suspended_today(db, today),
        limits=limits,
        leveraged_enabled=leveraged_enabled,
        leveraged=leveraged,
        claude_cut_mode=cut_mode,
        claude_cut_breaker_tripped_today=_breaker_tripped_today(db, today),
        account_mode=account,
        calls=[
            CallContextOut(kind=c.kind, label=c.label, blocks=[b.label for b in c.blocks])
            for c in CALLS
        ],
    )
    with news_read_session() as s:
        if s is None:
            return base
        dropped, dropped_total, not_reviewed = _dropped(s, now)
        dossiers, without_notes = _dossiers(s, _covered(held), held)
        return base.model_copy(
            update={
                "available": True,
                "picture": queries.latest_picture(s),
                "dropped": dropped,
                "dropped_total": dropped_total,
                "not_reviewed_7d": not_reviewed,
                "dossiers": dossiers,
                "without_notes": without_notes,
            }
        )


@router.get("/sizing", response_model=SizingActionsResponse)
def sizing(_: OwnerUser, db: TradingDb, day: date | None = None) -> SizingActionsResponse:
    """The day's sizing record: puts the regime, the ladder or Claude's cut trimmed or held back."""
    now = _now()
    shown = day or now.astimezone(ET).date()
    rows = (
        db.query(SizingActionRow)
        .filter(SizingActionRow.action_day == shown)
        .order_by(SizingActionRow.created_at.desc(), SizingActionRow.id.desc())
        .limit(200)
        .all()
    )
    return SizingActionsResponse(
        as_of=now,
        day=shown,
        actions=[
            SizingActionOut(
                id=r.id,
                created_at=as_utc(r.created_at),
                underlying=r.underlying,
                right=r.right,
                strike=r.strike,
                expiry=r.expiry,
                premium=r.premium,
                kind=r.kind,
                regime=r.regime,
                deterministic_contracts=r.deterministic_contracts,
                sent_contracts=r.sent_contracts,
                reason=r.reason,
                order_id=r.order_id,
            )
            for r in rows
        ],
    )


# --- Mastermind B1 (plan Task 27, R-I1): what Claude sees, its record, its rungs, its audit -------
# Read-only: the trading database through the API's ``mode=ro`` session, the rung and audit
# records through the storage readers, the episode reports from their files.

_ROOT = Path(__file__).resolve().parents[3]
_EPISODE_REPORT_DIR = _ROOT / "data" / "episode_reports"
# The levers ``src/claude/eval/episode_report.py`` reports on (a test keeps the two equal).
_EPISODE_LEVERS = ("cut", "exits", "plan_cap", "ease", "repair")
_BLOCK_NAMES = dict(
    zip(PREFIXES, ("BOOK", "MARKET STATE", "EVENTS", "NAMES", "TRACK RECORD"), strict=True)
)
_FACT_ID = re.compile(r"^([A-Z]+)(\d+)$")
_AUDITS_NEEDED = 4  # B2's gate: four consecutive passing weeks (plan R-H2)


def _snapshot(db: Session, kind: str, now: datetime) -> KnowledgeSnapshotOut | None:
    """The newest *kind* outcome's fact snapshot, split into its five blocks by id prefix.

    The snapshot holds only the facts the prompt showed, and a stale block shows none, so a block
    with no fact is ``stale`` and its ``as_of`` (never stored) is None. An outcome that showed no
    fact at all (facts disabled) has no blocks: nothing was built, so nothing was stale.
    """
    row = db.scalars(
        select(ReviewOutcomeRow)
        .where(ReviewOutcomeRow.kind == kind)
        .order_by(ReviewOutcomeRow.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    at = as_utc(row.created_at)
    by_prefix: dict[str, list[tuple[int, str, str]]] = {p: [] for p in PREFIXES}
    for fid, text in (row.facts or {}).items():
        m = _FACT_ID.match(str(fid))
        if m is not None and m.group(1) in by_prefix:
            by_prefix[m.group(1)].append((int(m.group(2)), str(fid), str(text)))
    blocks = (
        [
            KnowledgeBlockOut(
                name=_BLOCK_NAMES[p],
                stale=not by_prefix[p],
                facts=[
                    KnowledgeFactOut(id=fid, text=text) for _, fid, text in sorted(by_prefix[p])
                ],
            )
            for p in PREFIXES
        ]
        if any(by_prefix.values())
        else []
    )
    return KnowledgeSnapshotOut(
        at=at,
        age_minutes=round(max(0.0, (now - at).total_seconds()) / 60, 1),
        fact_tokens=row.fact_tokens,
        blocks=blocks,
    )


@router.get("/knowledge", response_model=KnowledgeResponse)
def knowledge(_: OwnerUser, db: TradingDb) -> KnowledgeResponse:
    """The fact snapshot of the newest candidate review and the newest roll review."""
    now = _now()
    return KnowledgeResponse(
        as_of=now, review=_snapshot(db, "review", now), roll=_snapshot(db, "roll", now)
    )


def _newest_report(lever: str) -> dict[str, Any] | None:
    """The newest ``episode-report_<lever>_<since>_<until>.json`` (the ISO dates sort), or None
    when there is none or it cannot be read."""
    try:
        files = sorted(_EPISODE_REPORT_DIR.glob(f"episode-report_{lever}_*.json"))
        if not files:
            return None
        data = json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("claude episodes: the %s report is unreadable", lever, exc_info=True)
        return None
    return data if isinstance(data, dict) else None


@router.get("/episodes", response_model=EpisodesResponse)
def episodes(_: OwnerUser, db: TradingDb) -> EpisodesResponse:
    """The newest episode report per lever, and the episodes recorded, resolved and missing."""
    counts: dict[str, EpisodeCountsOut] = {}
    rows = db.execute(
        select(
            DecisionEpisodeRow.kind,
            DecisionEpisodeRow.resolved_at,
            DecisionEpisodeRow.missing_cause,
        )
    ).all()
    recorded: Counter[str] = Counter()
    resolved: Counter[str] = Counter()
    missing: dict[str, Counter[str]] = {}
    for kind, resolved_at, cause in rows:
        recorded[kind] += 1
        if resolved_at is not None:
            resolved[kind] += 1
        if cause:
            missing.setdefault(kind, Counter())[cause] += 1
    for kind in sorted(recorded):
        counts[kind] = EpisodeCountsOut(
            recorded=recorded[kind],
            resolved=resolved[kind],
            missing_by_cause=dict(sorted(missing.get(kind, Counter()).items())),
        )
    return EpisodesResponse(
        as_of=_now(),
        levers=[EpisodeLeverOut(lever=x, report=_newest_report(x)) for x in _EPISODE_LEVERS],
        counts=counts,
    )


def _blockers(name: str, target: str) -> list[str]:
    from src.storage.claude_rungs import claude_rung_blockers

    try:
        return claude_rung_blockers(name, target)
    except Exception:
        log.warning("claude rungs: the blockers of %s cannot be read", name, exc_info=True)
        return ["the blockers cannot be read"]


@router.get("/rungs", response_model=list[RungOut])
def rungs(_: OwnerUser) -> list[RungOut]:
    """Each lever's rung, where it came from and what stands between it and its granted rung."""
    from src.storage.claude_rungs import LEVERS, get_rung

    out: list[RungOut] = []
    for name, lever in LEVERS.items():
        state = get_rung(name)
        granted = lever.rungs[1]
        out.append(
            RungOut(
                lever=name,
                rung=state.rung,
                granted_rung=granted,
                source=state.source,
                set_at=as_utc_opt(state.set_at),
                blockers=[] if state.rung == granted else _blockers(name, granted),
            )
        )
    return out


@router.get("/audits", response_model=AuditsResponse)
def audits(_: OwnerUser) -> AuditsResponse:
    """The blinded claim audit's weekly verdicts and the run of passing weeks (B2 needs four)."""
    from src.storage.claim_audits import consecutive_passes, week_verdicts

    return AuditsResponse(
        as_of=_now(),
        weeks=[
            WeekVerdictOut(
                week=v.week,
                samples=v.samples,
                factual=v.factual,
                hallucinated=v.hallucinated,
                misstated=v.misstated,
                passed=v.passed,
            )
            for v in week_verdicts()
        ],
        consecutive_passes=consecutive_passes(),
        needed=_AUDITS_NEEDED,
    )


# --- Mastermind B2 (plan Task 17, R-E1): the day's plan, read-only ---------------------------------
# The plan reads through ``src.common.brief_view`` (``mode=ro``); the availability counts read
# ``plan_cap_records`` through this API's own read-only session (never ``src.claude.eval``).

_PLAN_STRIP_DAYS = 20  # the missing-day strip and the availability window


def _plan_day(now: datetime, day: date | None) -> date:
    """The plan day shown: the one asked for, else today's ET date when it is a session, else the
    next session (E1)."""
    if day is not None:
        return day
    today = now.astimezone(ET).date()
    return today if is_trading_day(today) else next_session(today)


def _plan_strip(day: date) -> list[date]:
    """The 20 sessions ending at *day* (its own date is shown as is), oldest first."""
    out = [day]
    while len(out) < _PLAN_STRIP_DAYS:
        out.append(previous_session(out[-1]))
    return out[::-1]


def _plan_check(day: date) -> PlanCheckOut | None:
    """The day's 08:45 check, its falsifier states joined to the falsifiers' keys, directions and
    levels. A state whose fact the day's briefs no longer carry is left out: its stored id means
    nothing outside the call that wrote it."""
    stored = brief_view.check(day)
    if stored is None:
        return None
    unused = list(brief_view.falsifiers(day))
    joined: list[PlanCheckFalsifierOut] = []
    for entry in stored.falsifiers:
        match = next((f for f in unused if f.fact == entry.get("fact")), None)
        if match is None:
            continue
        unused.remove(match)
        joined.append(
            PlanCheckFalsifierOut(
                symbol=match.symbol,
                key=match.key,
                direction=match.direction,  # type: ignore[arg-type]
                level=match.level,
                state=str(entry.get("state") or "unmeasured"),
            )
        )
    return PlanCheckOut(
        at=as_utc(stored.created_at),
        flags=[
            PlanFlagOut(
                symbol=f.get("symbol") if isinstance(f.get("symbol"), str) else None,
                cause=str(f.get("cause") or ""),
                detail=str(f.get("detail") or ""),
            )
            for f in stored.flags
        ],
        falsifiers=joined,
        unmeasured=list(stored.unmeasured),
    )


def _plan_availability(db: Session) -> PlanAvailabilityOut:
    """The plan input's availability over the last 20 sessions that have a ``queue`` row: a lot
    *would bind* when the plan's cap left fewer contracts than the review alone; *without the
    review* when the review was absent or kept the deterministic size (the report's definition)."""
    sessions = db.scalars(
        select(PlanCapRecordRow.day)
        .where(PlanCapRecordRow.phase == "queue")
        .distinct()
        .order_by(PlanCapRecordRow.day.desc())
        .limit(_PLAN_STRIP_DAYS)
    ).all()
    if not sessions:
        return PlanAvailabilityOut(sessions=0, rows=0, would_bind=0, would_bind_without_review=0)
    rows = db.scalars(
        select(PlanCapRecordRow).where(
            PlanCapRecordRow.phase == "queue", PlanCapRecordRow.day >= min(sessions)
        )
    ).all()
    binding = [r for r in rows if r.with_plan < r.review_cut]
    alone = [r for r in binding if r.review_backend is None or r.review_cut == r.deterministic]
    return PlanAvailabilityOut(
        sessions=len(sessions),
        rows=len(rows),
        would_bind=len(binding),
        would_bind_without_review=len(alone),
    )


@router.get("/plan", response_model=PlanResponse)
def plan(_: OwnerUser, db: TradingDb, day: date | None = None) -> PlanResponse:
    """The Mastermind's plan for one session, record-only today: the day's state and cause, the
    newest brief's stamp, thesis and items, the 08:45 check, the last 20 days' state and the
    plan input's availability counts."""
    now = _now()
    shown = _plan_day(now, day)
    state, cause = brief_view.day_state(shown)
    falsifiers = {f.symbol: f for f in brief_view.falsifiers(shown) if f.symbol is not None}
    limit = int(get_config().mastermind.max_new_lots)
    items = [
        PlanItemOut(
            symbol=i.symbol,
            stance=i.stance,  # type: ignore[arg-type]
            # ``plan_view`` clamps a hold's count; the card shows the count that is read.
            max_new_lots=min(i.max_new_lots, limit) if i.stance == "hold" else i.max_new_lots,
            until=i.until_day,
            until_event=i.until_event is not None,
            falsifier=(
                PlanFalsifierOut(key=f.key, direction=f.direction, level=f.level)  # type: ignore[arg-type]
                if (f := falsifiers.get(i.symbol)) is not None
                else None
            ),
        )
        for i in brief_view.plan_items(shown, brief_view.planned_names(shown))
    ]
    stamp = brief_view.plan_brief(shown)
    cost = brief_view.brief_cost(stamp.brief_id) if stamp is not None else None
    thesis = brief_view.thesis(shown)
    return PlanResponse(
        as_of=now,
        day=shown,
        enabled=get_config().mastermind.enabled,
        state=state,  # type: ignore[arg-type]
        cause=cause,
        brief=(
            PlanBriefOut(
                model=stamp.model,
                effort=stamp.effort,
                prompt_version=stamp.prompt_version,
                created_at=as_utc(stamp.created_at),
                latency_ms=cost[0] if cost else None,
                cost_usd=cost[1] if cost else None,
            )
            if stamp is not None
            else None
        ),
        thesis=brief_view.strip_brief_ids(thesis[0]) if thesis else None,
        regime_read=thesis[1] if thesis else None,
        would_ease=thesis[2] if thesis else None,
        items=items,
        check=_plan_check(shown),
        days=[
            PlanDayOut(day=d, state=st, cause=c)  # type: ignore[arg-type]
            for d, st, c in brief_view.day_states(_plan_strip(shown))
        ],
        availability=_plan_availability(db),
    )
