"""The blinded claim audit (Mastermind B1 Tasks 25-26, R-H1 and R-H2)."""

from __future__ import annotations

import random
import re
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select

from src.storage import claim_audits
from src.storage.models import (
    CandidateRow,
    ClaimAuditSampleRow,
    ClaudeReviewRow,
    ReviewOutcomeRow,
    RollAnswerRow,
    RollReviewRow,
)

# ISO week 2026-W48 runs Monday 2026-11-23 to Sunday 2026-11-29.
_IN_WEEK = datetime(2026, 11, 25, 15, 0)
_STAMP = {
    "model": "zeta-model-9",
    "effort": "e-max7",
    "prompt_version": "pv-77",
    "prompt_hash": "abcdef123456",
    "context_version": "cv9876543210",
}
_FACTS = {
    "BK1": "GOOGL short 190P is 4 percent out of the money",
    "BK2": "no earnings before expiry",
}


def _outcome(
    s,
    *,
    kind: str = "review",
    ref: str = "run-1",
    created: datetime = _IN_WEEK,
    facts: dict | None = None,
    n_returned: int = 1,
    backend: str = "ollama",
) -> int:
    row = ReviewOutcomeRow(
        created_at=created,
        kind=kind,
        ref=ref,
        backend=backend,
        n_requested=1,
        n_returned=n_returned,
        facts=_FACTS if facts is None else facts,
        **_STAMP,
    )
    s.add(row)
    s.flush()
    if kind == "review" and n_returned:
        cid = f"cand-{row.id}"
        s.add(
            CandidateRow(
                candidate_id=cid,
                run_id=ref,
                strategy="csp",
                underlying="GOOGL",
                right="P",
                strike=190.0,
                expiry=date(2026, 12, 18),
                payload={
                    "underlying": "GOOGL",
                    "strategy": "csp",
                    "right": "P",
                    "strike": 190.0,
                    "expiry": "2026-12-18",
                    "contracts": 2,
                    "premium": 1.85,
                },
            )
        )
        s.add(
            ClaudeReviewRow(
                candidate_id=cid,
                priority=1,
                recommendation="sell",
                payload={
                    "candidate_id": cid,
                    "recommendation": "sell",
                    "why_attractive": "The put is four percent out of the money (BK1).",
                    "risks": "A gap through the strike.",
                    "tradeoffs": "Low premium for the tenor.",
                    "assignment_considerations": "Happy to own GOOGL.",
                    "summary": "A clean entry.",
                    "evidence": ["BK1", "BK2"],
                    "backend": backend,
                },
                model=_STAMP["model"],
                prompt_version=_STAMP["prompt_version"],
                effort=_STAMP["effort"],
                prompt_hash=_STAMP["prompt_hash"],
                context_version=_STAMP["context_version"],
                backend=backend,
                outcome_id=row.id,
            )
        )
    if kind == "roll" and n_returned:
        ans = RollAnswerRow(
            kind="decision",
            position_symbol=ref,
            underlying="GOOGL",
            action="roll",
            reason="breach",
            detail="Roll to the 185 strike for a credit.",
            source="policy",
        )
        s.add(ans)
        s.flush()
        s.add(
            RollReviewRow(
                position_symbol=ref,
                answer_id=ans.id,
                outcome_id=row.id,
                policy_action="roll",
                recommendation="close",
                family="close",
                derived_stance="disagree",
                evidence=["BK1"],
                rationale="Closing is cheaper than the roll.",
                risks="Gives up the premium.",
                backend=backend,
            )
        )
    return int(row.id)


def _seed_week(db, n: int = 5) -> list[int]:
    with db() as s:
        return [_outcome(s, ref=f"run-{i}") for i in range(n)]


def test_two_per_week_reproducibly(db, tmp_path) -> None:
    ids = _seed_week(db)
    paths = claim_audits.sample_week(2026, 48, out_dir=tmp_path / "a")
    assert len(paths) == 2 and all(p.is_file() for p in paths)
    with db() as s:
        drawn = sorted(s.scalars(select(ClaimAuditSampleRow.outcome_id)).all())
        assert {r.week for r in s.scalars(select(ClaimAuditSampleRow)).all()} == {"2026-W48"}
    expected = sorted(random.Random("audit:2026-W48").sample(sorted(ids), 2))
    assert drawn == expected
    # A second, independent draw (the sample rows removed) picks the same two reviews.
    with db() as s:
        for row in s.scalars(select(ClaimAuditSampleRow)).all():
            s.delete(row)
    claim_audits.sample_week(2026, 48, out_dir=tmp_path / "b")
    with db() as s:
        assert sorted(s.scalars(select(ClaimAuditSampleRow.outcome_id)).all()) == expected


def test_resampling_a_week_is_idempotent(db, tmp_path) -> None:
    _seed_week(db)
    first = claim_audits.sample_week(2026, 48, out_dir=tmp_path)
    again = claim_audits.sample_week(2026, 48, out_dir=tmp_path / "elsewhere")
    assert again == first
    with db() as s:
        assert len(s.scalars(select(ClaimAuditSampleRow)).all()) == 2


def test_the_packet_is_blinded(db, tmp_path) -> None:
    _seed_week(db)
    with db() as s:
        _outcome(s, kind="roll", ref="GOOGL  261218P00190000")
    for path in claim_audits.sample_week(2026, 48, out_dir=tmp_path):
        text = path.read_text(encoding="utf-8")
        for value in _STAMP.values():
            assert value not in text
        assert not re.search(r"\bcli\b", text, re.IGNORECASE)
        assert "ollama" not in text.lower()
        for word in ("model", "backend", "effort", "prompt version", "prompt hash"):
            assert word not in text.lower()
        assert re.fullmatch(r"2026-W48-sample-\d+\.md", path.name)


def test_the_roll_packet_is_blinded_too(db, tmp_path) -> None:
    with db() as s:
        _outcome(s, kind="roll", ref="GOOGL  261218P00190000")
    (path,) = claim_audits.sample_week(2026, 48, out_dir=tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "Closing is cheaper than the roll." in text
    assert "Roll to the 185 strike for a credit." in text
    for value in _STAMP.values():
        assert value not in text
    assert "ollama" not in text.lower()


def test_the_packet_carries_the_facts_and_the_review(db, tmp_path) -> None:
    _seed_week(db, 1)
    (path,) = claim_audits.sample_week(2026, 48, out_dir=tmp_path)
    text = path.read_text(encoding="utf-8")
    for needle in (
        "FACTS SHOWN",
        "BK1",
        _FACTS["BK1"],
        "BK2",
        "THE CALL'S SUBJECT",
        "190",
        "2026-12-18",
        "1.85",
        "THE REVIEW",
        "The put is four percent out of the money (BK1).",
        "A gap through the strike.",
        "claims:",
        "fact_ids",
    ):
        assert needle in text, needle
    for verdict in (
        "supported",
        "hallucinated",
        "overstated",
        "understated",
        "judgment",
        "unverifiable",
    ):
        assert verdict in text
    assert "factual claim" in text


def test_a_week_without_outcomes_samples_nothing(db, tmp_path) -> None:
    assert claim_audits.sample_week(2026, 48, out_dir=tmp_path / "out") == []
    with db() as s:
        _outcome(s, created=datetime(2026, 11, 22, 3, 0), ref="before")  # Sunday 22nd, ET W47
        _outcome(s, created=datetime(2026, 11, 30, 6, 0), ref="after")  # Monday 30th, W49
        _outcome(s, facts={}, ref="no-facts")
        _outcome(s, n_returned=0, ref="nothing-came-back")
    assert claim_audits.sample_week(2026, 48, out_dir=tmp_path / "out") == []
    with db() as s:
        assert s.scalars(select(ClaimAuditSampleRow)).all() == []
    assert not Path(tmp_path / "out").exists()


def test_a_week_with_one_outcome_samples_it(db, tmp_path) -> None:
    _seed_week(db, 1)
    assert len(claim_audits.sample_week(2026, 48, out_dir=tmp_path)) == 1
