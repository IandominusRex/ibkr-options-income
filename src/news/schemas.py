"""Schemas for the news service. Views are the read-side types; nothing passes ORM rows
across a module boundary (CLAUDE.md). Later tasks add Fact/FactSheet (13), card payloads (15)
and LLM outputs (23)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator


class ItemView(BaseModel):
    title: str
    url: str | None = None
    source: str | None = None
    source_domain: str | None = None
    published_at: datetime | None = None
    summary: str | None = None
    image_url: str | None = None
    det_sentiment: float | None = None
    tickers: list[str] = Field(default_factory=list)  # the symbols THIS item names


class ClusterView(BaseModel):
    id: int
    headline: str
    category: str
    first_seen: datetime
    last_seen: datetime
    source_count: int
    source_domains: list[str] = Field(default_factory=list)
    tickers: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    topic_class: str = "other"
    items: list[ItemView] = Field(default_factory=list)


class TriageView(BaseModel):
    """One cluster's triage as readers see it (digest ordering, the picture's noise counts, the
    page). ``pile`` is None for a cluster nobody reviewed."""

    cluster_id: int
    headline: str
    pile: int | None = None
    floor: str | None = None
    reason: str = ""
    judged_at: datetime | None = None
    promoted_at: datetime | None = None
    promoted_move_pct: float | None = None
    rank: float = 0.0  # the Python presort rank (the digest orders each pile by it)


class EconEventView(BaseModel):
    event_key: str
    title: str
    playbook_key: str | None = None
    scheduled_at: datetime
    impact: str
    forecast: str | None = None
    previous: str | None = None
    consensus: str | None = None
    actual: str | None = None
    surprise_dir: str | None = None

    @property
    def expects_actual(self) -> bool:
        """True when the release is a number: it has a playbook key or a forecast, previous or
        consensus value. FOMC minutes and speeches are High impact but print no number, so a
        missing actual on them is no data failure (Mastermind B1 review I5)."""
        return bool(self.playbook_key) or any(
            (v or "").strip() for v in (self.forecast, self.previous, self.consensus)
        )


class EarningsView(BaseModel):
    symbol: str
    report_date: date
    timing: str = "unknown"
    eps_est: float | None = None
    eps_actual: float | None = None
    rev_est: float | None = None
    rev_actual: float | None = None
    status: str = "scheduled"


_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*")


class Fact(BaseModel):
    id: str
    label: str
    value: float | None = None
    display: str


class FactSheet(BaseModel):
    """Numbered facts (F1…Fk) computed by deterministic code — the LLM's only source of numbers
    (spec §6.1) and the grounding checker's reference set (§6.6)."""

    facts: list[Fact] = Field(default_factory=list)
    flags: dict[str, list[str]] = Field(default_factory=dict)

    def add(self, label: str, value: float | None, display: str) -> Fact:
        f = Fact(id=f"F{len(self.facts) + 1}", label=label, value=value, display=display)
        self.facts.append(f)
        return f

    def get(self, label: str) -> Fact | None:
        return next((f for f in self.facts if f.label == label), None)

    def flag(self, name: str, *evidence: Fact | None) -> None:
        self.flags[name] = [f.id for f in evidence if f is not None]

    def ids(self) -> set[str]:
        return {f.id for f in self.facts}

    def numbers(self) -> list[float]:
        out = [f.value for f in self.facts if f.value is not None]
        for f in self.facts:
            for m in _NUM.findall(f.display):
                try:
                    out.append(float(m.replace(",", "")))
                except ValueError:
                    continue
        return out

    def render(self) -> str:
        lines = [f"{f.id} {f.label}: {f.display}" for f in self.facts]
        lines += [f"FLAG {name} ← {', '.join(ev) or '-'}" for name, ev in self.flags.items()]
        return "\n".join(lines)


Verdict = Literal[
    "further_downside_likely",
    "further_upside_likely",
    "overreaction_likely",
    "priced_in",
    "unclear",
]
Confidence = Literal["low", "medium", "high"]
CardKind = Literal[
    "macro_print",
    "earnings",
    "market_move",
    "vix_spike",
    "ticker_move",
    "breaking",
    "late_promotion",
    "brief",
    "digest_premarket",
    "digest_close",
    "digest_week",
]


class Explanation(BaseModel):
    """The writer pass's output (spec §6.5). Budgets are enforced here, not by asking nicely."""

    headline: str = Field(max_length=80)
    what_happened: str = Field(max_length=180)
    read: str = Field(max_length=240)
    bull: str = Field(max_length=100)
    bear: str = Field(max_length=100)
    verdict: Verdict
    confidence: Confidence
    book_impact: str = Field(default="", max_length=200)
    setup_impact: str = Field(default="", max_length=160)
    evidence: list[str] = Field(default_factory=list)


class DigestRead(BaseModel):
    """One thread's read inside a digest — produced by ONE batched writer call per digest (Task 24)."""

    cluster_id: int
    headline: str = Field(max_length=80)
    read: str = Field(max_length=200)
    verdict: Verdict
    evidence: list[str] = Field(default_factory=list)


class DigestReads(BaseModel):
    items: list[DigestRead] = Field(max_length=10)  # required: a reply without it is a failure


class TriageItem(BaseModel):
    """The model's answer for one cluster: which pile and a one-line reason (spec section 7)."""

    cluster_id: int
    pile: Literal[1, 2, 3]  # 1 shapes the picture, 2 worth telling, 3 noise
    reason: str = Field(max_length=120)


class TriageOutput(BaseModel):
    items: list[TriageItem]  # required: a reply without it is a failure, not []


class PictureStoryDraft(BaseModel):
    """One story the model proposes for the picture: a continuation (``story_id``) or a new one.
    Python validates every field before anything is saved (``picture.validate_drafts``)."""

    story_id: int | None = None
    title: str = Field(max_length=80)
    description: str = Field(max_length=280)
    evidence: list[str] = Field(default_factory=list)  # C# clusters and F# facts


class PictureDraft(BaseModel):
    stories: list[PictureStoryDraft] = Field(max_length=5)  # required, like items


class DossierEventDraft(BaseModel):
    """A dated catalyst the model proposes for a name. Python keeps it only when the date is
    written in the cluster it cites (``dossier.verify_event_date``)."""

    title: str = Field(max_length=80)
    on: date
    evidence: str  # the C# of the cluster that states the date


class DossierReportedDraft(BaseModel):
    """A figure the model quotes from a cluster's news (OI-E10). Python keeps it only when every
    number in ``text`` is written in the cited cluster's shown text; the length (120 characters),
    the count (3) and the ids are checked there too, so one bad item never costs the story."""

    text: str
    evidence: str  # the C# of the cluster whose shown text states the figure


class DossierNameDraft(BaseModel):
    """The model's notes on one name: a profile (only when asked), the current story, figures
    quoted from the news and events."""

    symbol: str
    profile: str | None = Field(default=None, max_length=400)
    story: str = Field(default="", max_length=280)
    story_evidence: list[str] = Field(default_factory=list)  # C# clusters
    reported: list[DossierReportedDraft] = Field(default_factory=list)
    events: list[DossierEventDraft] = Field(default_factory=list, max_length=3)

    @field_validator("reported", mode="before")
    @classmethod
    def _skip_malformed_items(cls, value: object) -> list[DossierReportedDraft]:
        """A reported item of the wrong shape is dropped on its own; it never rejects the name."""
        if not isinstance(value, list):
            return []
        items: list[DossierReportedDraft] = []
        for raw in value:
            try:
                items.append(DossierReportedDraft.model_validate(raw))
            except ValidationError:
                continue
        return items


class DossierDraft(BaseModel):
    names: list[DossierNameDraft] = Field(default_factory=list)


class SourceLink(BaseModel):
    name: str
    url: str


class GridRow(BaseModel):
    asset: str
    textbook: str | None = None
    actual: str | None = None


class DigestItem(BaseModel):
    text: str
    read: str | None = None
    verdict: Verdict | None = None
    links: list[SourceLink] = Field(default_factory=list)


class DigestSection(BaseModel):
    title: str
    items: list[DigestItem] = Field(default_factory=list)


class CardPayload(BaseModel):
    """Everything a post shows — rendered to Telegram HTML here and to React on the web (§7.6)."""

    kind: CardKind
    subject: str | None = None
    title: str
    emoji: str
    when: datetime
    headline_line: str | None = None
    facts_line: str | None = None
    grid: list[GridRow] = Field(default_factory=list)
    grid_note: str | None = None
    # ``news.reaction.window_min`` when the card was built; None on cards stored before the field.
    reaction_min: int | None = None
    facts: FactSheet | None = None
    explanation: Explanation | None = None
    trimmed: bool = False
    llm_note: str | None = None
    regime: str | None = None
    sections: list[DigestSection] = Field(default_factory=list)
    links: list[SourceLink] = Field(default_factory=list)
    image_url: str | None = None
    preview_url: str | None = None
    critical: bool = False
    updates: list[str] = Field(default_factory=list)
    cluster_ids: list[int] = Field(default_factory=list)
    event_keys: list[str] = Field(default_factory=list)
