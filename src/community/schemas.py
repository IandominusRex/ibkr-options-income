"""The community scan's own shapes. Only :class:`ForumPost` holds forum text or an author, and it
lives in memory for one run: nothing stored or shown carries either."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class ForumPost(BaseModel):
    """One post or comment, in memory only. ``author`` is used to count distinct people."""

    source: str  # "reddit:thetagang", "elitetrader-options", "bluesky", ...
    platform: str = ""  # the site whose accounts these are; "" = the source up to ":"
    author: str = ""  # "" = unknown: all unknown authors of a source count as one person
    title: str = ""
    text: str = ""
    posted_at: datetime | None = None
    selling_only: bool = False  # a mention counts only where something is being sold


SourceStatus = Literal["ok", "partial", "skipped", "failed"]


class SourceReport(BaseModel):
    name: str
    status: SourceStatus
    note: str = ""
    posts: int = 0  # posts and comments inside the window


class TickerTally(BaseModel):
    """How many distinct people did what with one symbol this week."""

    symbol: str
    put_people: int = 0
    call_people: int = 0
    wheel_people: int = 0
    selling_people: int = 0  # puts, calls or the wheel
    people: int = 0  # anyone who mentioned it
    mentions: int = 0
    sources: list[str] = Field(default_factory=list)


class TickerFacts(BaseModel):
    """Everything Python measured about one name. None = could not be measured."""

    symbol: str
    name: str = ""
    is_etf: bool = False
    sector: str | None = None
    industry: str | None = None
    category: str | None = None  # fund category
    price: float | None = None
    market_cap: float | None = None
    dollar_volume: float | None = None  # average daily, 20 sessions
    realized_vol_pct: float | None = None  # annualised, the system's window
    max_daily_move_pct: float | None = None  # largest absolute one-day move, 60 sessions
    below_high_pct: float | None = None  # how far under the 1-year high (positive = below)
    vol_1y_pct: float | None = None  # annualised std of daily log returns over the year
    worst_fall_1y_pct: float | None = None  # worst fall from a running 1-year high (positive)
    move_days_1y: float | None = (
        None  # days in the year whose |log return| passed the rubric's line
    )
    ocf_ttm: float | None = None  # trailing-twelve-month operating cash flow
    fcf_ttm: float | None = None  # trailing-twelve-month free cash flow
    next_earnings: date | None = None
    days_to_earnings: int | None = None
    has_options: bool | None = None
    expiry: date | None = None
    dte: int | None = None
    put_strike: float | None = None  # the put the wheel would look at
    put_delta: float | None = None
    iv_pct: float | None = None  # implied vol from the live mid
    iv_rv: float | None = None
    spread_pct: float | None = None  # of mid, at put_strike
    strikes_checked: int = 0  # out-of-the-money puts priced near the target delta (up to 3)
    best_of_three: bool = False  # the strike kept is the tightest spread of two or more checked
    open_interest: int | None = None
    option_volume: int | None = None
    collateral_usd: float | None = None  # one put contract
    collateral_pct: float | None = None  # of net liquidation
    risk_units_pct: float | None = None  # collateral x IV x sqrt(DTE/365), of net liquidation
    leveraged: bool = False
    option_income_fund: bool = False
    notes: list[str] = Field(default_factory=list)  # what could not be measured, and why


class Verdict(StrEnum):
    ADD = "ADD"
    WATCH = "WATCH"
    SKIP = "SKIP"
    TOO_RISKY = "TOO_RISKY"


class Baseline(BaseModel):
    """Python's verdict and why."""

    verdict: Verdict
    reasons: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ClaudeView(BaseModel):
    verdict: Verdict
    reason: str = ""  # "" when its text could not be grounded in the facts shown
    sentences_removed: int = 0


# The report's section a name sits in, written by ``report.assign_groups``: the markdown report and the
# console's Weekly candidates page both read it. None = a run file written before this field existed.
Group = Literal["consider", "differ", "watch", "skip", "too_risky", "mine"]


class TickerReport(BaseModel):
    tally: TickerTally
    facts: TickerFacts
    baseline: Baseline
    claude: ClaudeView | None = None
    universe_lists: list[str] = Field(default_factory=list)  # lists it is already on
    suggested_lists: list[str] = Field(default_factory=list)
    suggested_sector: str = ""
    new_this_week: bool = False
    added_by_you: bool = False  # --symbols
    reserved: bool = False  # a spreads-book underlying: the wheel may not trade it
    from_screen: bool = False  # picked by the market screen
    pasted_pages: int = 0  # saved pages that named it as being sold
    pasted_kinds: list[str] = Field(default_factory=list)  # "put" | "call" | "wheel"
    group: Group | None = None  # the report section it sits in; None = an older run file


class ScreenSummary(BaseModel):
    """What the market screen did in one run."""

    pool: int  # names on the lists that are not already yours
    passed: int  # of those, how many passed on price, size and money traded
    checked: int  # given the option check this run
    dropped: dict[str, int] = Field(default_factory=dict)  # reason -> names
    unread: int = 0  # checked, but the options could not be read


class RubricLine(BaseModel):
    """One rubric row's reading of one name: ``level`` is keep, watch, remove or unmeasured."""

    name: str
    level: Literal["keep", "watch", "remove", "unmeasured"]
    text: str


class UniverseRow(BaseModel):
    """The rubric's verdict on one would_own / watchlist name (W-14)."""

    symbol: str
    name: str = ""
    lists: list[str] = Field(default_factory=list)
    verdict: Literal["KEEP", "WATCH", "REMOVE"]
    rows: list[RubricLine] = Field(default_factory=list)
    kept_by_operator: bool = False  # community.rubric.operator_keeps names it
    line: str = (
        ""  # one plain line, written from the failing rows (Python's, never changes the verdict)
    )


class ScanReport(BaseModel):
    day: date  # ET
    generated_at: datetime
    since: datetime
    sources: list[SourceReport] = Field(default_factory=list)
    tickers: list[TickerReport] = Field(default_factory=list)
    below_bar: list[TickerTally] = Field(default_factory=list)  # too few people to check
    claude_status: str = ""
    account_known: bool = False
    market_open: bool = False
    notes: list[str] = Field(default_factory=list)
    screen: ScreenSummary | None = None  # None = the screen did not run
    universe: list[UniverseRow] = Field(default_factory=list)  # the "Current universe" review
