"""The blinded claim audit: sampling and packets (Mastermind B1 Task 25, R-H1 and R-H2).

Each ISO week two reviews are drawn at random from that week's ``review_outcomes`` that carry a
fact snapshot, and each is written as a Markdown packet for a human to judge claim by claim: the
rubric, the facts the prompt showed, what the call was about, the review as the card showed it
and an answer template. The packet is blinded: it never shows the model, backend, effort, prompt
version, prompt hash or context version, and its file name carries only the week and the sample
id. The unblinding key is the ``claim_audit_samples`` row (week and ``review_outcomes`` id).

The human's answers are recorded claim by claim (``record_answers``) and each week gets a verdict
by R-H2's rule (``week_verdicts``); B2's gate is four consecutive passing weeks
(``consecutive_passes``), read by a person. The audit is a human-read record. Nothing here reaches
a gate, a weight or a size, and nothing on the trading path imports it. The only writer of its two
tables is this module.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.storage.db import session_scope
from src.storage.models import (
    CandidateRow,
    ClaimAuditItemRow,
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


# --------------------------------------------------------------------------- #
# Task 26: the answers and the weekly verdict
# --------------------------------------------------------------------------- #

FACTUAL_VERDICTS: tuple[str, ...] = ("supported", "hallucinated", "overstated", "understated")
_FACT_EXEMPT: tuple[str, ...] = ("judgment", "unverifiable")
_NEEDS_A_FACT: tuple[str, ...] = ("supported", "overstated", "understated")
MIN_FACTUAL_CLAIMS = 8
MISSTATED_DENOMINATOR = 10  # misstated at most 1/10 (10 percent) of the factual claims
B2_PASSING_WEEKS = 4
_WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


def _validate_answers(answers: list[dict], facts: dict[str, str]) -> list[dict[str, Any]]:
    if not answers:
        raise ValueError("an answer needs at least one claim")
    clean: list[dict[str, Any]] = []
    for i, a in enumerate(answers, start=1):
        claim = str(a.get("claim") or "").strip()
        verdict = str(a.get("verdict") or "").strip()
        ids = a.get("fact_ids") or []
        if not claim:
            raise ValueError(f"claim {i}: the claim text is empty")
        if verdict not in VERDICTS:
            raise ValueError(f"claim {i}: verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
        if not isinstance(ids, list) or not all(isinstance(f, str) for f in ids):
            raise ValueError(f"claim {i}: fact_ids must be a list of fact ids")
        if verdict not in _FACT_EXEMPT:
            unknown = [f for f in ids if f not in facts]
            if unknown:
                raise ValueError(f"claim {i}: {', '.join(unknown)} is not a fact the packet showed")
            if verdict in _NEEDS_A_FACT and not ids:
                raise ValueError(
                    f"claim {i}: a {verdict} claim cites the fact it was checked against"
                )
        clean.append(
            {
                "claim": claim,
                "fact_ids": list(ids),
                "verdict": verdict,
                "note": str(a.get("note") or ""),
            }
        )
    return clean


def record_answers(sample_id: int, answers: list[dict], *, auditor: str) -> int:
    """Record the auditor's judged claims for one sample; returns the items written (R-H2).

    Each answer is ``{claim, fact_ids, verdict, note}``. The verdict is one of the six; every fact
    id must be one the packet showed unless the verdict is ``judgment`` or ``unverifiable``; a
    ``supported``, ``overstated`` or ``understated`` claim cites at least one. Nothing is written
    when any claim fails. A sample already answered is refused (ValueError)."""
    with session_scope() as s:
        sample = s.get(ClaimAuditSampleRow, sample_id)
        if sample is None:
            raise ValueError(f"no such sample: {sample_id}")
        if s.scalars(
            select(ClaimAuditItemRow.id).where(ClaimAuditItemRow.sample_id == sample_id).limit(1)
        ).first():
            raise ValueError(f"sample {sample_id} is already answered")
        outcome = s.get(ReviewOutcomeRow, sample.outcome_id)
        facts: dict[str, str] = dict(outcome.facts) if outcome is not None else {}
        clean = _validate_answers(answers, facts)
        for n, a in enumerate(clean, start=1):
            s.add(
                ClaimAuditItemRow(
                    sample_id=sample_id,
                    n=n,
                    claim=a["claim"],
                    fact_ids=a["fact_ids"],
                    verdict=a["verdict"],
                    note=a["note"],
                    auditor=auditor[:40],
                )
            )
        return len(clean)


@dataclass(frozen=True)
class WeekVerdict:
    """One ISO week's audit result. ``passed`` is None while a sample of the week is unanswered."""

    week: str
    samples: int
    factual: int
    hallucinated: int
    misstated: int  # overstated + understated
    passed: bool | None


def _week_key(week: str) -> tuple[int, int]:
    m = _WEEK_RE.match(week)
    if m is None:
        raise ValueError(f"not a week label: {week!r}")
    return int(m.group(1)), int(m.group(2))


def week_passes(factual: int, hallucinated: int, misstated: int) -> bool:
    """R-H2: at least 8 factual claims judged, none hallucinated, misstated at most 10 percent of
    the factual claims (``judgment`` and ``unverifiable`` are not factual claims judged)."""
    return (
        factual >= MIN_FACTUAL_CLAIMS
        and hallucinated == 0
        and misstated * MISSTATED_DENOMINATOR <= factual
    )


def week_verdicts() -> list[WeekVerdict]:
    """Every sampled week, oldest first, with its counts and R-H2's verdict."""
    with session_scope() as s:
        samples = s.scalars(select(ClaimAuditSampleRow).order_by(ClaimAuditSampleRow.id)).all()
        by_week: dict[str, list[int]] = {}
        for row in samples:
            by_week.setdefault(row.week, []).append(row.id)
        items = s.scalars(select(ClaimAuditItemRow)).all()
        verdicts_by_sample: dict[int, list[str]] = {}
        for it in items:
            verdicts_by_sample.setdefault(it.sample_id, []).append(it.verdict)
        out: list[WeekVerdict] = []
        for week in sorted(by_week, key=_week_key):
            ids = by_week[week]
            judged = [v for sid in ids for v in verdicts_by_sample.get(sid, [])]
            factual = sum(1 for v in judged if v in FACTUAL_VERDICTS)
            hallucinated = judged.count("hallucinated")
            misstated = judged.count("overstated") + judged.count("understated")
            answered = all(sid in verdicts_by_sample for sid in ids)
            out.append(
                WeekVerdict(
                    week=week,
                    samples=len(ids),
                    factual=factual,
                    hallucinated=hallucinated,
                    misstated=misstated,
                    passed=week_passes(factual, hallucinated, misstated) if answered else None,
                )
            )
        return out


def passing_run() -> tuple[int, date | None]:
    """``(weeks, end)`` of the run of passing weeks ending at the newest answered week: how many
    weeks, and the Sunday that ended its newest one (None when the run is empty). Each week in the
    run must be the ISO week directly before the next: a week that failed, is still unanswered or
    was never sampled ends the run."""
    verdicts = week_verdicts()
    newest = max((i for i, v in enumerate(verdicts) if v.passed is not None), default=None)
    if newest is None:
        return 0, None
    count = 0
    later: date | None = None
    end: date | None = None
    for v in reversed(verdicts[: newest + 1]):
        if v.passed is not True:
            break
        year, number = _week_key(v.week)
        monday = date.fromisocalendar(year, number, 1)
        if later is not None and later.toordinal() - monday.toordinal() != 7:
            break
        count += 1
        later = monday
        if end is None:
            end = date.fromisocalendar(year, number, 7)
    return count, end


def consecutive_passes() -> int:
    """The number of weeks in ``passing_run``."""
    return passing_run()[0]
