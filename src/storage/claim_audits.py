"""The blinded claim audit: sampling and packets (Mastermind B1 Task 25, R-H1 and R-H2).

Each ISO week two reviews are drawn at random from that week's ``review_outcomes`` that carry a
fact snapshot, and each is written as a Markdown packet for a human to judge claim by claim: the
rubric, the facts the prompt showed, what the call was about, the review as the card showed it
and an answer template. The packet is blinded: it never shows the model, backend, effort, prompt
version, prompt hash or context version, and its file name carries only the week and the sample
id. The unblinding key is the ``claim_audit_samples`` row (week and ``review_outcomes`` id).

The audit is a human-read record. Nothing here reaches a gate, a weight or a size, and nothing on
the trading path imports it. The only writer of its two tables is this module (Task 26 adds the
answers and the weekly verdict).
"""

from __future__ import annotations

import logging
import random
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.storage.db import session_scope
from src.storage.models import (
    CandidateRow,
    ClaimAuditSampleRow,
    ClaudeReviewRow,
    ReviewOutcomeRow,
    RollAnswerRow,
    RollReviewRow,
)

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
SAMPLES_PER_WEEK = 2
DEFAULT_OUT_DIR = Path("data/claim_audits")

VERDICTS: tuple[str, ...] = (
    "supported",
    "hallucinated",
    "overstated",
    "understated",
    "judgment",
    "unverifiable",
)

_RUBRIC = """\
A factual claim is any statement a fact could confirm or contradict. Split the review into its
claims and judge each one against the facts shown below, citing the fact id you checked it against.

- supported: the facts shown confirm it, at the strength the review states it.
- hallucinated: it states something no fact shown supports, or one contradicts it.
- overstated: it is partly supported but says more than the facts allow (too certain, too large,
  too near, too many).
- understated: it is partly supported but says less than the facts show (too mild, too small,
  too far, too few).
- judgment: an opinion, a weighing or a recommendation that no fact could confirm or contradict.
- unverifiable: a factual statement that none of the facts shown could confirm or contradict
  either way (it may be true).
"""

_TEMPLATE = """\
```yaml
claims:
  - claim: "<one sentence, quoted or paraphrased from the review>"
    fact_ids: ["BK3"]
    verdict: supported   # supported | hallucinated | overstated | understated | judgment | unverifiable
    note: ""
```
"""


def week_label(year: int, week: int) -> str:
    return f"{year}-W{week:02d}"


def week_bounds(year: int, week: int) -> tuple[datetime, datetime]:
    """The ISO week's start (Monday 00:00 ET) and end (next Monday 00:00 ET) as naive UTC, the
    way ``created_at`` is stored. Raises ValueError for a week that does not exist."""
    start = date.fromisocalendar(year, week, 1)
    end = date.fromordinal(start.toordinal() + 7)

    def _utc(d: date) -> datetime:
        return datetime.combine(d, time.min, tzinfo=_ET).astimezone(UTC).replace(tzinfo=None)

    return _utc(start), _utc(end)


def _fact_sort_key(fid: str) -> tuple[str, int, str]:
    head = fid.rstrip("0123456789")
    tail = fid[len(head) :]
    return head, int(tail) if tail else 0, fid


def _candidates(s: Session, year: int, week: int) -> list[ReviewOutcomeRow]:
    """The week's outcomes with a fact snapshot and at least one review that came back, oldest id
    first (the order the seeded draw samples from)."""
    start, end = week_bounds(year, week)
    rows = s.scalars(
        select(ReviewOutcomeRow)
        .where(
            ReviewOutcomeRow.created_at >= start,
            ReviewOutcomeRow.created_at < end,
            ReviewOutcomeRow.n_returned > 0,
        )
        .order_by(ReviewOutcomeRow.id)
    ).all()
    return [r for r in rows if r.facts]


def _line(label: str, value: Any) -> str:
    return f"- {label}: {value}"


def _review_section(s: Session, outcome: ReviewOutcomeRow) -> tuple[list[str], list[str]]:
    """(the subject lines, the review lines) of a candidate-review outcome."""
    subject: list[str] = []
    review: list[str] = []
    rows = s.scalars(
        select(ClaudeReviewRow)
        .where(ClaudeReviewRow.outcome_id == outcome.id)
        .order_by(ClaudeReviewRow.id)
    ).all()
    for i, row in enumerate(rows, start=1):
        cand = s.scalars(
            select(CandidateRow).where(CandidateRow.candidate_id == row.candidate_id)
        ).first()
        p: dict[str, Any] = dict(cand.payload) if cand is not None else {}
        subject.append(f"Candidate {i}")
        subject.append(_line("underlying", p.get("underlying", cand.underlying if cand else "?")))
        subject.append(_line("strategy", p.get("strategy", cand.strategy if cand else "?")))
        subject.append(_line("strike", p.get("strike", cand.strike if cand else "?")))
        subject.append(_line("expiry", p.get("expiry", cand.expiry if cand else "?")))
        subject.append(_line("premium per share", p.get("premium", "?")))
        subject.append(_line("contracts", p.get("contracts", "?")))
        subject.append("")
        d: dict[str, Any] = dict(row.payload or {})
        review.append(f"Review {i} (of candidate {i})")
        review.append(_line("recommendation", d.get("recommendation", row.recommendation)))
        for label, key in (
            ("summary", "summary"),
            ("why attractive", "why_attractive"),
            ("risks", "risks"),
            ("tradeoffs", "tradeoffs"),
            ("assignment considerations", "assignment_considerations"),
            ("rolling considerations", "rolling_considerations"),
            ("size reason", "size_reason"),
        ):
            if d.get(key):
                review.append(_line(label, d[key]))
        if d.get("max_contracts") is not None:
            review.append(_line("contract cap", d["max_contracts"]))
        review.append(_line("facts cited", ", ".join(d.get("evidence") or []) or "none"))
        review.append("")
    return subject, review


def _roll_section(s: Session, outcome: ReviewOutcomeRow) -> tuple[list[str], list[str]]:
    """(the subject lines, the review lines) of a roll-review outcome."""
    subject: list[str] = []
    review: list[str] = []
    rows = s.scalars(
        select(RollReviewRow)
        .where(RollReviewRow.outcome_id == outcome.id)
        .order_by(RollReviewRow.id)
    ).all()
    for i, row in enumerate(rows, start=1):
        subject.append(f"Short {i}")
        subject.append(_line("position", row.position_symbol))
        subject.append(_line("the policy's decision", row.policy_action))
        ans = s.get(RollAnswerRow, row.answer_id) if row.answer_id else None
        if ans is not None:
            if ans.reason:
                subject.append(_line("the policy's reason", ans.reason))
            if ans.detail:
                subject.append(_line("the policy's detail", ans.detail))
        subject.append("")
        review.append(f"Roll review {i}")
        review.append(_line("recommendation", row.recommendation))
        if row.rationale:
            review.append(_line("rationale", row.rationale))
        if row.risks:
            review.append(_line("risks", row.risks))
        review.append(_line("facts cited", ", ".join(row.evidence or []) or "none"))
        review.append("")
    return subject, review


def build_packet(s: Session, sample_id: int, week: str, outcome: ReviewOutcomeRow) -> str:
    """The blinded Markdown packet of *outcome*. Reads only the facts the prompt showed, the
    call's subject and the review fields as the card showed them: never a stamp."""
    if outcome.kind == "roll":
        subject, review = _roll_section(s, outcome)
    else:
        subject, review = _review_section(s, outcome)
    lines = [
        f"# Claim audit packet: {week}, sample {sample_id}",
        "",
        "## RUBRIC",
        "",
        _RUBRIC,
        "## FACTS SHOWN",
        "",
    ]
    for fid in sorted(outcome.facts, key=_fact_sort_key):
        lines.append(f"- {fid}: {outcome.facts[fid]}")
    lines += ["", "## THE CALL'S SUBJECT", ""]
    lines += subject or ["(none stored)", ""]
    lines += ["## THE REVIEW", ""]
    lines += review or ["(none stored)", ""]
    lines += ["## YOUR ANSWER", "", "Fill in one entry per claim.", "", _TEMPLATE]
    return "\n".join(lines)


def sample_week(year: int, week: int, *, out_dir: Path = DEFAULT_OUT_DIR) -> list[Path]:
    """Draw ``SAMPLES_PER_WEEK`` of the week's reviews, write one blinded packet each and record
    the samples (R-H1). Idempotent: a week already sampled returns its packets (a missing packet
    file is rewritten). A week with no review that carried facts samples nothing."""
    label = week_label(year, week)
    week_bounds(year, week)  # ValueError for a week that does not exist, before anything is written
    with session_scope() as s:
        existing = s.scalars(
            select(ClaimAuditSampleRow)
            .where(ClaimAuditSampleRow.week == label)
            .order_by(ClaimAuditSampleRow.id)
        ).all()
        if existing:
            paths = []
            for row in existing:
                path = Path(row.packet_path)
                if not path.is_file():
                    outcome = s.get(ReviewOutcomeRow, row.outcome_id)
                    if outcome is not None:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(build_packet(s, row.id, label, outcome), encoding="utf-8")
                paths.append(path)
            return paths
        pool = _candidates(s, year, week)
        if not pool:
            return []
        rng = random.Random(f"audit:{year}-W{week:02d}")
        drawn = rng.sample(pool, min(SAMPLES_PER_WEEK, len(pool)))
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for outcome in drawn:
            row = ClaimAuditSampleRow(week=label, outcome_id=outcome.id, packet_path="")
            s.add(row)
            s.flush()
            path = out_dir / f"{label}-sample-{row.id}.md"
            row.packet_path = str(path)
            path.write_text(build_packet(s, row.id, label, outcome), encoding="utf-8")
            paths.append(path)
        return paths
