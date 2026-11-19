"""Plain shapes between the value book and Claude (value book spec §8).

Neutral on purpose, like ``value_types.py``: standard library and pydantic only, so
``src/value/`` (deterministic, the only writer of value.db) and ``src/value_ai/`` (enrichment,
the only caller of Claude for the value book) share one definition without either importing the
other (tests/test_value_fence.py). Claude never sees a database row and ``src/value/`` never sees
a prompt: a request goes out as an ``AnalystRequest`` and comes back as an ``AnalystResult``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ReadKind = Literal["standard", "filing", "review"]
ClaudeVerdict = Literal["READY", "WATCH", "WAIT", "NO"]
ReviewState = Literal["INTACT", "WEAKENED", "BROKEN"]
Backend = Literal["cli", "ollama"]
KillKind = Literal[
    "revenue_growth_below",
    "fcf_ttm_negative",
    "net_debt_to_ebitda_above",
    "dilution_above",
    "gross_margin_below",
    "guidance_cut",
    "customer_loss",
]
KILL_KINDS: tuple[str, ...] = (
    "revenue_growth_below",
    "fcf_ttm_negative",
    "net_debt_to_ebitda_above",
    "dilution_above",
    "gross_margin_below",
    "guidance_cut",
    "customer_loss",
)
FactKind = Literal[
    "one_off",
    "segment_revenue",
    "guidance",
    "backlog",
    "customer_concentration",
    "covenant",
    "share_class_count",
    "guidance_cut",
    "customer_loss",
]
# The units a proposed fact may name; the USD ones are the keys of ``src/value/grounding.SCALE``.
FACT_UNITS: tuple[str, ...] = (
    "USD",
    "USD_thousands",
    "USD_millions",
    "USD_billions",
    "pct",
    "count",
)
FACT_KINDS: tuple[str, ...] = (
    "one_off",
    "segment_revenue",
    "guidance",
    "backlog",
    "customer_concentration",
    "covenant",
    "share_class_count",
    "guidance_cut",
    "customer_loss",
)


class Range(BaseModel):
    lo: float
    hi: float


class DriverBounds(BaseModel):
    """Where Claude's drivers for one list must sit (spec §8.2), computed by Python from the
    company's own history. ``method`` ``dcf``: growth, terminal, discount, margin; ``ptbv``
    (banks and insurers): rote, terminal, discount."""

    list_name: str
    method: Literal["dcf", "ptbv"]
    growth: Range | None = None
    terminal: Range
    discount: Range
    margin: Range | None = None
    rote: Range | None = None


class Drivers(BaseModel):
    """One scenario's assumptions for one list, fractions (0.12 = 12%), unknown None. Python builds
    them (``src/value/claude_valuation.py::build_menu`` puts each at a fixed quantile of a
    filed-history bound) and reads them back from v4 rows; **Claude never returns one**: the
    analyst's reply carries a menu letter (``ListCall.letter``) and nothing numeric, and
    ``src/value_ai/`` never names this class (``tests/test_value_fence.py``)."""

    growth: float | None = None  # FCF/share growth, years 1-5
    terminal: float | None = None
    discount: float | None = None
    margin: float | None = None  # normalised FCF margin
    rote: float | None = None  # sustainable return on tangible equity


class FilingSection(BaseModel):
    """One slice of a filing the research worker cut out (spec §8.5): Item 1, 1A, 7, ..."""

    accn: str
    form: str
    section: str
    text: str


class MenuItemView(BaseModel):
    """One scenario of a menu as the prompt shows it: the letter, Python's value per share for it
    (None when Python dropped it, so it cannot be chosen) and its drivers by name."""

    letter: str
    value: float | None = None
    drivers: dict[str, float] = Field(default_factory=dict)


class MenuView(BaseModel):
    """One list's scenario menu (Run 2 Track V; Mastermind spec §10.9), built by ``src/value/``
    and sent as plain data. ``python_fair_value`` is the value the letter X ("no view") stands on: the
    verdict still applies with it (operator ruling O-G2, 2026-11-20)."""

    list_name: str
    items: list[MenuItemView] = Field(default_factory=list)
    python_fair_value: float | None = None


class AnalystRequest(BaseModel):
    """One read, as the value process hands it to ``src/value_ai/``."""

    read_id: int
    symbol: str
    kind: ReadKind
    reason: str  # request | review | filing | top | stale
    lists: list[str]
    card_text: str  # the scorecard, rendered by src/value as labelled numbers
    menus: list[MenuView] = Field(default_factory=list)
    kill_menu: dict[str, Range | None] = Field(default_factory=dict)
    max_kill_triggers: int = 5
    trigger_text: str = ""  # a review: what fired, the plan before and after
    sections: list[FilingSection] = Field(default_factory=list)  # a filing read
    model: str = ""
    effort: str = ""
    timeout_seconds: float = 240.0


MenuLetter = Literal["A", "B", "C", "D", "E", "X"]


class ListCall(BaseModel):
    """Claude's call on one list: a verdict from the fixed enum and a menu letter (X, the default,
    is "no view": Python's own fair value, with the verdict still applying). Nothing numeric: a number
    in the reply is not read."""

    list_name: str
    verdict: ClaudeVerdict
    why: str = ""
    letter: MenuLetter = "X"
    reasons: list[str] = Field(default_factory=list)  # short fact ids, recorded and never checked


class KillTrigger(BaseModel):
    kind: KillKind
    threshold: float | None = None  # in the menu's unit; None for the fact-based kinds


class ProposedFact(BaseModel):
    """A number or claim Claude read in a filing, with the accession and a verbatim quote, for
    ``src/value/grounding.py`` to check (spec §8.2 "Grounded facts")."""

    kind: FactKind
    value: float | None = None
    unit: str = ""
    accn: str
    quote: str
    item: str | None = None  # a canonical XBRL item (revenue, sbc, ...) when it is one


class AnalystReply(BaseModel):
    """A reply that passed the shape check. Nothing here has been bounded or verified yet."""

    lists: list[ListCall] = Field(default_factory=list)
    profile: str = ""
    why_cheap: str = ""
    thesis: str = ""
    bear_case: str = ""
    kill_triggers: list[KillTrigger] = Field(default_factory=list)
    review_state: ReviewState | None = None
    review_why: str = ""
    facts: list[ProposedFact] = Field(default_factory=list)


class AnalystCall(BaseModel):
    """What the call cost and who answered. ``backend`` ``ollama`` is never effective."""

    model: str = ""
    backend: Backend = "cli"
    latency_ms: int = 0
    cost_usd: float | None = None
    error: str | None = None
    prompt_version: str = ""
    prompt: str = ""
    raw: str = ""


class AnalystResult(BaseModel):
    read_id: int
    reply: AnalystReply | None = None  # None: no notes (a failure or a malformed reply)
    call: AnalystCall = Field(default_factory=AnalystCall)
