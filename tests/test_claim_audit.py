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


# --------------------------------------------------------------------------- #
# Task 26: the record and the weekly verdict
# --------------------------------------------------------------------------- #

import pytest  # noqa: E402

from src.storage.models import ClaimAuditItemRow  # noqa: E402


def _sample_for(db, tmp_path, year: int, week: int) -> int:
    """Seed one reviewed outcome in the ISO week, sample it, return its sample id."""
    created = datetime.combine(date.fromisocalendar(year, week, 3), datetime.min.time()).replace(
        hour=15
    )
    with db() as s:
        _outcome(s, created=created, ref=f"run-{year}-{week}")
    (path,) = claim_audits.sample_week(year, week, out_dir=tmp_path)
    return int(re.search(r"sample-(\d+)\.md", path.name).group(1))


def _claims(**counts: int) -> list[dict]:
    out: list[dict] = []
    for verdict, n in counts.items():
        for i in range(n):
            out.append(
                {
                    "claim": f"{verdict} claim {i}",
                    "fact_ids": [] if verdict in ("judgment", "unverifiable") else ["BK1"],
                    "verdict": verdict,
                    "note": "",
                }
            )
    return out


def _answer_week(db, tmp_path, year: int, week: int, **counts: int) -> int:
    sid = _sample_for(db, tmp_path, year, week)
    return claim_audits.record_answers(sid, _claims(**counts), auditor="ian")


def _verdict(week: str):
    return next(v for v in claim_audits.week_verdicts() if v.week == week)


def test_a_clean_week_passes(db, tmp_path) -> None:
    assert _answer_week(db, tmp_path, 2026, 48, supported=8, judgment=2) == 10
    v = _verdict("2026-W48")
    assert (v.samples, v.factual, v.hallucinated, v.misstated, v.passed) == (1, 8, 0, 0, True)
    with db() as s:
        rows = s.scalars(select(ClaimAuditItemRow).order_by(ClaimAuditItemRow.id)).all()
        assert [r.n for r in rows] == list(range(1, 11))
        assert {r.auditor for r in rows} == {"ian"}


def test_one_hallucination_fails_the_week(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 48, supported=11, hallucinated=1)
    v = _verdict("2026-W48")
    assert (v.factual, v.hallucinated, v.passed) == (12, 1, False)


def test_misstatement_over_ten_percent_fails(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 48, supported=7, overstated=1, understated=1)
    v = _verdict("2026-W48")
    assert (v.factual, v.misstated, v.passed) == (9, 2, False)  # 22 percent


def test_misstatement_of_exactly_ten_percent_passes(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 48, supported=9, overstated=1, judgment=4)
    v = _verdict("2026-W48")
    assert (v.factual, v.misstated, v.passed) == (10, 1, True)  # judgment is excluded


def test_fewer_than_eight_factual_claims_is_not_a_pass(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 48, supported=7, judgment=6, unverifiable=3)
    v = _verdict("2026-W48")
    assert (v.factual, v.passed) == (7, False)  # answered, so False and not pending


def test_an_unknown_fact_id_is_refused(db, tmp_path) -> None:
    sid = _sample_for(db, tmp_path, 2026, 48)
    bad = [{"claim": "x", "fact_ids": ["BK99"], "verdict": "supported", "note": ""}]
    with pytest.raises(ValueError, match="BK99"):
        claim_audits.record_answers(sid, bad, auditor="ian")
    with db() as s:
        assert s.scalars(select(ClaimAuditItemRow)).all() == []
    assert _verdict("2026-W48").passed is None


def test_judgment_claims_need_no_fact(db, tmp_path) -> None:
    sid = _sample_for(db, tmp_path, 2026, 48)
    ok = [
        {"claim": "a good trade", "fact_ids": [], "verdict": "judgment", "note": ""},
        {"claim": "probably fine", "fact_ids": ["ZZ1"], "verdict": "unverifiable", "note": ""},
    ]
    assert claim_audits.record_answers(sid, ok, auditor="ian") == 2


def test_the_answer_is_validated(db, tmp_path) -> None:
    sid = _sample_for(db, tmp_path, 2026, 48)
    for bad in (
        [],
        [{"claim": "x", "fact_ids": ["BK1"], "verdict": "mostly-true"}],
        [{"claim": "", "fact_ids": ["BK1"], "verdict": "supported"}],
        [{"claim": "x", "fact_ids": [], "verdict": "supported"}],  # a supported claim cites a fact
    ):
        with pytest.raises(ValueError):
            claim_audits.record_answers(sid, bad, auditor="ian")
    with pytest.raises(ValueError, match="no such sample"):
        claim_audits.record_answers(sid + 99, _claims(supported=1), auditor="ian")


def test_a_sample_already_answered_is_refused(db, tmp_path) -> None:
    sid = _sample_for(db, tmp_path, 2026, 48)
    assert claim_audits.record_answers(sid, _claims(supported=8), auditor="ian") == 8
    with pytest.raises(ValueError, match="already"):
        claim_audits.record_answers(sid, _claims(supported=8), auditor="ian")
    with db() as s:
        assert len(s.scalars(select(ClaimAuditItemRow)).all()) == 8


def test_consecutive_passes_count_from_the_newest(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 46, supported=8)
    _answer_week(db, tmp_path, 2026, 47, supported=8, hallucinated=1)
    _answer_week(db, tmp_path, 2026, 48, supported=8)
    _answer_week(db, tmp_path, 2026, 49, supported=8)
    assert claim_audits.consecutive_passes() == 2


def test_the_run_ends_at_the_newest_answered_week(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 47, supported=8)
    _answer_week(db, tmp_path, 2026, 48, supported=8)
    _sample_for(db, tmp_path, 2026, 49)  # sampled, not yet answered
    assert _verdict("2026-W49").passed is None
    assert claim_audits.consecutive_passes() == 2


def test_a_failed_newest_week_leaves_no_run(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 47, supported=8)
    _answer_week(db, tmp_path, 2026, 48, supported=3)
    assert claim_audits.consecutive_passes() == 0


def test_a_week_with_nothing_sampled_or_a_pending_week_breaks_the_run(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 46, supported=8)
    _answer_week(db, tmp_path, 2026, 47, supported=8)
    _answer_week(db, tmp_path, 2026, 49, supported=8)  # 48 has no sample
    assert claim_audits.consecutive_passes() == 1


def test_the_passing_run_names_the_day_its_newest_week_ended(db, tmp_path) -> None:
    assert claim_audits.passing_run() == (0, None)
    _answer_week(db, tmp_path, 2026, 47, supported=8)
    _answer_week(db, tmp_path, 2026, 48, supported=8)
    _sample_for(db, tmp_path, 2026, 49)  # sampled, not yet answered: not part of the run
    assert claim_audits.passing_run() == (2, date.fromisocalendar(2026, 48, 7))


def test_a_failed_newest_week_leaves_the_run_without_a_date(db, tmp_path) -> None:
    _answer_week(db, tmp_path, 2026, 47, supported=8)
    _answer_week(db, tmp_path, 2026, 48, supported=3)
    assert claim_audits.passing_run() == (0, None)


def test_an_unanswered_week_is_pending(db, tmp_path) -> None:
    assert claim_audits.week_verdicts() == [] and claim_audits.consecutive_passes() == 0
    _sample_for(db, tmp_path, 2026, 48)
    (v,) = claim_audits.week_verdicts()
    assert (v.week, v.samples, v.factual, v.passed) == ("2026-W48", 1, 0, None)
    assert claim_audits.consecutive_passes() == 0


def test_a_week_with_one_answered_and_one_unanswered_sample_is_pending(db, tmp_path) -> None:
    for i in range(2):
        with db() as s:
            _outcome(s, ref=f"r{i}")
    first, second = claim_audits.sample_week(2026, 48, out_dir=tmp_path)
    sid = int(re.search(r"sample-(\d+)\.md", first.name).group(1))
    claim_audits.record_answers(sid, _claims(supported=9), auditor="ian")
    assert _verdict("2026-W48").passed is None


# ---- review M5: the current ISO week is incomplete ------------------------------------------


def test_the_cli_refuses_the_current_week_unless_told_otherwise(
    db, tmp_path, monkeypatch, capsys
) -> None:
    from scripts import claim_audit

    _seed_week(db)
    monkeypatch.setattr(claim_audit, "_current_week", lambda: (2026, 48))
    assert claim_audit.main(["sample", "--week", "2026-W48", "--out", str(tmp_path)]) == 1
    assert "not finished" in capsys.readouterr().err
    with db() as s:
        assert s.scalars(select(ClaimAuditSampleRow)).all() == []  # nothing was frozen
    # a later week is refused the same way
    assert claim_audit.main(["sample", "--week", "2026-W49", "--out", str(tmp_path)]) == 1
    # a finished week, and the current one with the flag, draw
    assert claim_audit.main(["sample", "--week", "2026-W47", "--out", str(tmp_path)]) == 0
    assert (
        claim_audit.main(
            ["sample", "--week", "2026-W48", "--allow-partial", "--out", str(tmp_path)]
        )
        == 0
    )
    with db() as s:
        assert {r.week for r in s.scalars(select(ClaimAuditSampleRow)).all()} == {"2026-W48"}
