"""Response models for GET /claude/context (market picture spec section 11).

The page is read-only and shows what each Claude call is given. Every number on it was computed
by Python; the picture and the dossiers carry Claude's text, which the page labels as Claude's.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.api.models.common import Envelope
from src.common.schemas import (
    DossierEvent,
    DossierFact,
    DossierReported,
    MarketPicture,
    MarketRegime,
    RegimeState,
)


class RegimeLimitOut(BaseModel):
    """What one index's regime does to new cash-secured puts (``regime.csp`` in
    ``risk_limits.yaml``). Percentages are of the unscaled limit."""

    index: Literal["SPY", "QQQ"]
    regime: MarketRegime
    budget_pct: float
    per_trade_pct: float
    max_new_per_day: int | None  # None: no daily limit in this regime
    floor_new_per_day: int  # lots a day the budget cannot stop (spec decision 31)


class LeveragedLimitOut(BaseModel):
    """A leveraged ETF's per-trade ceiling as a fraction of the regime's own (ruling 35)."""

    symbol: str
    leverage: int
    calm_fraction: float
    stressed_fraction: float


class CallContextOut(BaseModel):
    """One Claude call and the context blocks its prompt carries (static: ``claude_calls.CALLS``)."""

    kind: str
    label: str
    blocks: list[str]


class DroppedOut(BaseModel):
    """A story the triage kept out of the picture, or one the market reaction promoted later."""

    cluster_id: int
    headline: str
    reason: str  # why it was dismissed (Claude's words, or the floor's)
    judged_at: datetime | None
    promoted: bool
    promoted_move_pct: float | None


class DossierOut(BaseModel):
    """One name's notes: Python's numbers and health, Claude's story and profile, verified events."""

    symbol: str
    kind: Literal["stock", "etf", "leveraged_etf"]
    health: Literal["strong", "ok", "weak", "n/a", "unknown"]
    health_why: list[str] = Field(default_factory=list)
    held: bool
    story: str
    story_evidence: list[str] = Field(default_factory=list)
    # Figures quoted from the cited news, kept apart from the story (the story carries only the
    # system's numbers). Each was checked against the cited cluster's text.
    reported: list[DossierReported] = Field(default_factory=list)
    events: list[DossierEvent] = Field(default_factory=list)
    profile: str
    facts: list[DossierFact] = Field(default_factory=list)
    facts_at: datetime
    prose_at: datetime | None
    stale: bool


class ClaudeContextResponse(Envelope):
    available: bool  # news.db is present (the picture, the dropped list and the notes need it)
    picture: MarketPicture | None = None
    regime: RegimeState | None = None
    regime_enabled: bool = True  # ``regime.enabled`` in risk_limits.yaml
    suspended_today: bool = False  # ``/regime off`` was sent today (ET)
    limits: list[RegimeLimitOut] = Field(default_factory=list)
    leveraged_enabled: bool = True  # ``leveraged_sizing.enabled``
    leveraged: list[LeveragedLimitOut] = Field(default_factory=list)
    claude_cut_mode: Literal["applied", "record_only"] = "record_only"
    # Today's daily breaker has tripped (Claude zeroed most of the day's auto CSPs): cuts are
    # recorded but not applied for the rest of the ET day, whatever the mode says.
    claude_cut_breaker_tripped_today: bool = False
    account_mode: Literal["paper", "live"] = "paper"
    calls: list[CallContextOut] = Field(default_factory=list)
    dropped: list[DroppedOut] = Field(default_factory=list)
    dropped_total: int = 0  # how many dropped stories there were (the list is capped)
    not_reviewed_7d: int = 0
    dossiers: list[DossierOut] = Field(default_factory=list)
    without_notes: list[str] = Field(default_factory=list)  # covered names with no dossier yet


class SizingActionOut(BaseModel):
    """One row of the sizing record (``sizing_actions``): a cash-secured put the regime, the
    scale-in ladder, the leveraged-ETF ceiling or Claude's cut trimmed or held back."""

    id: int
    created_at: datetime
    underlying: str
    right: str
    strike: float
    expiry: date
    premium: float
    kind: str  # regime_budget | scale_in_zone | loss_exit_cooldown | claude_cut | ...
    regime: str
    deterministic_contracts: int  # what the rules alone would have sent
    sent_contracts: int  # what was sent (0 when the put was held back)
    reason: str
    order_id: int | None = None


class SizingActionsResponse(Envelope):
    day: date  # the New York day shown
    actions: list[SizingActionOut] = Field(default_factory=list)


# --- Mastermind B1 (plan Task 27, R-I1): what Claude sees, its record, its rungs, its audit ------


class KnowledgeFactOut(BaseModel):
    """One fact the prompt showed: its id (``BK3``) and its text, as stored."""

    id: str
    text: str


class KnowledgeBlockOut(BaseModel):
    """One of the five fact blocks of a stored snapshot. The snapshot keeps only the facts a prompt
    showed (a stale block shows none), so ``as_of`` is not stored and reads ``None``, and ``stale``
    is true when the prompt showed no fact of the block (stale, unbuildable or empty)."""

    name: str
    as_of: datetime | None = None
    stale: bool
    facts: list[KnowledgeFactOut] = Field(default_factory=list)


class KnowledgeSnapshotOut(BaseModel):
    at: datetime
    age_minutes: float
    fact_tokens: int
    blocks: list[KnowledgeBlockOut] = Field(default_factory=list)


class KnowledgeResponse(Envelope):
    review: KnowledgeSnapshotOut | None = None
    roll: KnowledgeSnapshotOut | None = None


class EpisodeLeverOut(BaseModel):
    lever: str
    report: dict[str, Any] | None = None  # the newest episode report's JSON, or None


class EpisodeCountsOut(BaseModel):
    recorded: int
    resolved: int
    missing_by_cause: dict[str, int] = Field(default_factory=dict)


class EpisodesResponse(Envelope):
    levers: list[EpisodeLeverOut] = Field(default_factory=list)
    counts: dict[str, EpisodeCountsOut] = Field(default_factory=dict)


class RungOut(BaseModel):
    lever: str
    rung: str
    granted_rung: str  # the lever's top rung (the one promotion would grant)
    source: str
    set_at: datetime | None = None
    blockers: list[str] = Field(default_factory=list)  # unmet conditions for the next rung


class WeekVerdictOut(BaseModel):
    week: str
    samples: int
    factual: int
    hallucinated: int
    misstated: int
    passed: bool | None = None  # None while a sample of the week is unanswered


class AuditsResponse(Envelope):
    weeks: list[WeekVerdictOut] = Field(default_factory=list)
    consecutive_passes: int = 0
    needed: int = 4


# --- Mastermind B2 (plan Task 17, R-E1): the day's plan, read-only ---------------------------------
# The response carries none of a brief's positional ids (``EV3``, a fact id, an item's reasons): a
# falsifier is its fact's key, direction and level; an event end is a flag; a date is a date.


class PlanBriefOut(BaseModel):
    """The call that wrote the day's thesis: its stamp and what it cost (None: not measured)."""

    model: str
    effort: str
    prompt_version: str
    created_at: datetime
    latency_ms: int | None = None
    cost_usd: float | None = None


class PlanFalsifierOut(BaseModel):
    """What would show the plan wrong: the level fact's key, the side and the level."""

    key: str
    direction: Literal["above", "below"]
    level: float


class PlanItemOut(BaseModel):
    symbol: str
    stance: Literal["add", "hold", "no_adds", "reduce"]
    max_new_lots: int  # Claude's count as stored; only ``hold`` reads it
    until: date | None = None  # the plan item ends on this day
    until_event: bool = False  # ... or at a scheduled event (the event itself is not shown)
    falsifier: PlanFalsifierOut | None = None


class PlanCheckFalsifierOut(PlanFalsifierOut):
    symbol: str | None = None  # None: the thesis's falsifier
    state: str  # fired | held | unmeasured


class PlanFlagOut(BaseModel):
    symbol: str | None = None
    cause: str
    detail: str


class PlanCheckOut(BaseModel):
    """The 08:45 pre-open check: its flags, every falsifier's state and what it could not read."""

    at: datetime
    flags: list[PlanFlagOut] = Field(default_factory=list)
    falsifiers: list[PlanCheckFalsifierOut] = Field(default_factory=list)
    unmeasured: list[str] = Field(default_factory=list)


class PlanDayOut(BaseModel):
    day: date
    state: Literal["plan", "missing"]
    cause: str | None = None


class PlanAvailabilityOut(BaseModel):
    """The plan input's availability log over its last 20 sessions with a queue row: where the
    plan's cap would have taken contracts the review kept (the report's own definition)."""

    sessions: int
    rows: int
    would_bind: int
    would_bind_without_review: int


class PlanResponse(Envelope):
    day: date  # the plan day shown
    enabled: bool  # ``mastermind.enabled``: false means no brief is scheduled at all
    state: Literal["plan", "missing"]
    cause: str | None = None
    brief: PlanBriefOut | None = None
    thesis: str | None = None
    regime_read: str | None = None
    would_ease: bool | None = None
    items: list[PlanItemOut] = Field(default_factory=list)
    check: PlanCheckOut | None = None
    days: list[PlanDayOut] = Field(
        default_factory=list
    )  # the 20 sessions up to *day*, oldest first
    availability: PlanAvailabilityOut
    hp: dict[str, Any] | None = None  # Part 2 fills this in
