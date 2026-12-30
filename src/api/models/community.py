"""Response models for ``GET /community/candidates`` (the Weekly candidates page).

The API may not import the scan's own schemas (``tests/test_community_fence.py``), so the field
names of ``src/community/schemas.py`` are copied here. Unknown is ``null``, never ``0``: a figure
the scan could not measure stays ``None``. Nothing here holds a post, a username or a word of
forum text (the scan stores none).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceStatus = Literal["ok", "partial", "skipped", "failed"]
VerdictWord = Literal["ADD", "WATCH", "SKIP", "TOO_RISKY"]
GroupWord = Literal["consider", "differ", "watch", "skip", "too_risky", "mine"]


class _Out(BaseModel):
    """Every field is always present in a response, even one with a default, so the generated web types
    say so (a field that is unknown is ``null``, never missing)."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class CommunityScheduleOut(_Out):
    run_day: str  # "friday"
    run_time_et: str  # "12:30"
    next_due_et: datetime | None = None  # the next slot after now, in ET


class CommunitySourceOut(_Out):
    name: str
    status: SourceStatus
    note: str = ""
    posts: int = 0


class CommunityScreenOut(_Out):
    pool: int
    passed: int
    checked: int
    dropped: dict[str, int] = Field(default_factory=dict)
    unread: int = 0


class CommunityBelowBarOut(_Out):
    symbol: str
    people: int = 0
    mentions: int = 0
    sources: list[str] = Field(default_factory=list)


class CommunityWhyOut(_Out):
    from_screen: bool = False
    put_people: int = 0
    call_people: int = 0
    wheel_people: int = 0
    selling_people: int = 0
    people: int = 0
    pasted_pages: int = 0
    pasted_kinds: list[str] = Field(default_factory=list)
    added_by_you: bool = False
    sources: list[str] = Field(default_factory=list)
    new_this_week: bool = False


class CommunityVerdictOut(_Out):
    verdict: VerdictWord
    reasons: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class CommunityClaudeOut(_Out):
    verdict: VerdictWord
    reason: str = ""  # "" when its text could not be grounded in the figures shown


class CommunityFactsOut(_Out):
    """Every measurement the scan took of one name; each is ``None`` when it could not be."""

    sector: str | None = None
    industry: str | None = None
    category: str | None = None
    price: float | None = None
    market_cap: float | None = None
    dollar_volume: float | None = None
    realized_vol_pct: float | None = None
    max_daily_move_pct: float | None = None
    below_high_pct: float | None = None
    next_earnings: date | None = None
    days_to_earnings: int | None = None
    has_options: bool | None = None
    expiry: date | None = None
    dte: int | None = None
    put_strike: float | None = None
    put_delta: float | None = None
    iv_pct: float | None = None
    iv_rv: float | None = None
    spread_pct: float | None = None
    open_interest: int | None = None
    option_volume: int | None = None
    collateral_usd: float | None = None
    collateral_pct: float | None = None
    risk_units_pct: float | None = None
    notes: list[str] = Field(default_factory=list)  # what could not be measured, and why


class CommunityAddableOut(_Out):
    """Whether the console's Universe page can add the name to a list, worked out here."""

    watchlist: bool
    would_own: bool
    reason_not: Literal["not_in_research", "reserved", "index"] | None = None


class CommunityTickerOut(_Out):
    symbol: str
    name: str = ""
    is_etf: bool = False
    group: GroupWord | None = None  # None: a run file written before the scan stored it
    why: CommunityWhyOut
    python: CommunityVerdictOut
    claude: CommunityClaudeOut | None = None
    facts: CommunityFactsOut
    lists_at_run: list[str] = Field(default_factory=list)
    lists_now: list[str] = Field(default_factory=list)
    suggested_lists: list[str] = Field(default_factory=list)
    suggested_sector: str | None = None
    sector_tag_now: str | None = None  # None: no tag, so the sector limit would not count it
    addable: CommunityAddableOut
    reserved: bool = False
    leveraged: bool = False
    option_income_fund: bool = False
    known_to_research: bool = False


class CommunityUniverseRowOut(_Out):
    """The weekly rubric's verdict on a name already on a list. Advisory: nothing acts on it."""

    symbol: str
    verdict: Literal["KEEP", "WATCH", "REMOVE"]
    line: str = ""  # Python's sentence from the rows that do not hold
    kept_by_operator: bool = False  # community.rubric.operator_keeps names it
    unmeasured: int = 0  # rows whose figure could not be read (never a KEEP)


class CommunityRunOut(_Out):
    day: date
    generated_at: datetime
    since: datetime
    market_open: bool = False
    account_known: bool = False
    claude_status: str = ""
    notes: list[str] = Field(default_factory=list)
    sources: list[CommunitySourceOut] = Field(default_factory=list)
    screen: CommunityScreenOut | None = None  # None: the market screen did not run
    below_bar: list[CommunityBelowBarOut] = Field(default_factory=list)
    tickers: list[CommunityTickerOut] = Field(default_factory=list)
    # The operator's own names, REMOVE first; empty in a run file from before the review existed.
    universe: list[CommunityUniverseRowOut] = Field(default_factory=list)


class CandidatesResponse(_Out):
    as_of: datetime
    enabled: bool
    schedule: CommunityScheduleOut
    state: Literal["ok", "never_run", "unreadable"]
    stale: bool = False  # the newest readable run is older than a week plus ``max_wait_days``
    run_missed: bool = False  # a slot was spawned after the newest run and wrote no report
    age_days: int | None = None
    unreadable_newer: list[date] = Field(default_factory=list)
    run: CommunityRunOut | None = None
