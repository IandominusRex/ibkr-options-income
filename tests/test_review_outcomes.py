"""Review outcomes and the grounded, stamped review calls (Mastermind B1 Task 16, R-D3, R-E5, R-F6)."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select

from src.claude import fact_context, ollama_runner, runner
from src.claude.fact_context import FactContext
from src.common.fact_types import Fact
from src.common.schemas import ClaudeReview
from src.storage import review_outcomes
from src.storage.models import ClaudeReviewRow, ReviewOutcomeRow
from tests.test_claude import _make_account, _make_candidate


def _review(**over) -> ClaudeReview:
    fields = dict(
        candidate_id="test-001",
        priority=1,
        recommendation="sell",
        why_attractive="Fine.",
        risks="Some risk.",
        tradeoffs="",
        assignment_considerations="",
    )
    fields.update(over)
    return ClaudeReview(**fields)


def _ctx(n: int = 3) -> FactContext:
    facts = {f"BK{i}": Fact(f"k{i}", f"book line {i}", (float(i),)) for i in range(1, n + 1)}
    return FactContext("=== BOOK ===", facts, 17, "ctxversion01")


def _cfg(*, facts: bool = True, backend: str = "cli", enabled: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        backend=backend,
        enabled=enabled,
        max_retries=0,
        timeout_seconds=5.0,
        cli_command="claude",
        output_format="json",
        max_turns=1,
        model="",
        effort="high",
        disallowed_tools="",
        ollama_model="qwen-test",
        model_for=lambda kind: "sonnet-x",
        facts=SimpleNamespace(enabled=facts),
    )


def _run_call(cfg, *, reviews=None, error=None, prompt="", ctx=None, ollama=None):
    """``review_candidates_call`` with the CLI outcome (and optionally the local model) faked."""

    def fake_outcome(**kw):
        sink = kw.get("prompt_sink")
        if sink is not None:
            sink.append(prompt)
        return (list(reviews or []), error)

    def fake_local(**kw):
        sink = kw.get("prompt_sink")
        if sink is not None:
            sink.append(prompt)
        return list(ollama or [])

    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "_review_candidates_cli_outcome", side_effect=fake_outcome),
        patch.object(ollama_runner, "review_candidates", side_effect=fake_local),
        patch.object(fact_context, "review_context", return_value=ctx or _ctx()),
        patch.object(runner, "load_value_block", return_value=None),
    ):
        gc.return_value.claude = cfg
        return runner.review_candidates_call([_make_candidate()], _make_account())


def test_a_cli_call_is_stamped(db) -> None:
    call = _run_call(_cfg(), reviews=[_review()], prompt="BK1 book line 1")
    oid = review_outcomes.record(call, kind="review", ref="run-1")
    assert oid is not None
    with db() as s:
        row = s.get(ReviewOutcomeRow, oid)
        assert (row.kind, row.ref, row.backend, row.error) == ("review", "run-1", "cli", None)
        assert (row.model, row.effort) == ("sonnet-x", "high")
        assert row.prompt_version == call.prompt_version and len(row.prompt_hash) == 12
        assert row.context_version == "ctxversion01" and row.fact_tokens == 17
        assert row.facts == {"BK1": "book line 1", "BK2": "book line 2", "BK3": "book line 3"}
        assert (row.n_requested, row.n_returned) == (1, 1)


def test_a_timeout_is_recorded_with_its_cause(db) -> None:
    cfg = _cfg(facts=False)
    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "build_prompt", return_value="p"),
        patch.object(runner.subprocess, "run", side_effect=subprocess.TimeoutExpired("claude", 5)),
        patch.object(runner, "load_value_block", return_value=None),
    ):
        gc.return_value.claude = cfg
        call = runner.review_candidates_call([_make_candidate()], _make_account())
    assert call.reviews == [] and call.error == "timeout" and call.backend == "cli"
    oid = review_outcomes.record(call, kind="review", ref="run-2")
    with db() as s:
        row = s.get(ReviewOutcomeRow, oid)
        assert (row.error, row.n_requested, row.n_returned) == ("timeout", 1, 0)


def test_an_ollama_call_has_no_facts_and_says_ollama(db) -> None:
    call = _run_call(_cfg(backend="ollama"), ollama=[_review(backend="ollama")], prompt="p")
    assert call.backend == "ollama" and call.ctx.facts == {} and call.ctx.text == ""
    assert call.model == "ollama:qwen-test"
    oid = review_outcomes.record(call, kind="review", ref="run-3")
    with db() as s:
        row = s.get(ReviewOutcomeRow, oid)
        assert row.backend == "ollama" and row.facts == {} and row.fact_tokens == 0


def test_a_fallback_keeps_the_cli_cause_and_says_ollama() -> None:
    call = _run_call(
        _cfg(backend="cli_then_ollama"), error="usage_limit", ollama=[_review()], prompt="p"
    )
    assert (call.backend, call.error, call.ctx.facts) == ("ollama", "usage_limit", {})


def test_latest_window(db) -> None:
    assert review_outcomes.latest_window("review") is None
    first = _run_call(_cfg(), reviews=[_review()], prompt="p")
    review_outcomes.record(first, kind="review", ref="a")
    newer = _run_call(
        _cfg(), reviews=[_review()], prompt="p", ctx=_ctx().__class__("t", {}, 1, "ctxversion02")
    )
    review_outcomes.record(newer, kind="review", ref="b")
    window = review_outcomes.latest_window("review")
    assert window is not None and window["context_version"] == "ctxversion02"
    assert set(window) == {"model", "effort", "prompt_hash", "context_version"}
    assert review_outcomes.latest_window("roll") is None
    assert review_outcomes.for_run("a").ref == "a" and review_outcomes.for_run("zzz") is None


def test_claude_review_rows_carry_the_new_stamps(db) -> None:
    from src.orchestrator.scan import _persist_candidates

    cand = _make_candidate()
    call = _run_call(_cfg(), reviews=[_review()], prompt="p")
    oid = review_outcomes.record(call, kind="review", ref="run-9")
    _persist_candidates([cand], call.reviews, "run-9", call=call, outcome_id=oid)
    # a reused review (no call this cycle) leaves the new columns empty
    other = _make_candidate("test-002")
    _persist_candidates([other], [_review(candidate_id="test-002")], "run-10")
    with db() as s:
        rows = {r.candidate_id: r for r in s.scalars(select(ClaudeReviewRow))}
    new = rows["test-001"]
    assert (new.effort, new.backend, new.outcome_id) == ("high", "cli", oid)
    assert new.prompt_hash == call.prompt_hash and new.context_version == "ctxversion01"
    old = rows["test-002"]
    assert (old.effort, old.prompt_hash, old.context_version, old.outcome_id) == (None,) * 4


def test_an_unshown_id_is_removed_and_counted() -> None:
    call = _run_call(
        _cfg(),
        reviews=[_review(evidence=["BK9", "BK1", "F3", "F9"])],
        prompt="FACTS\nF1 spot 5\nF3 earnings after expiry\nBK1 book line 1",
    )
    (review,) = call.reviews
    assert review.evidence == ["BK1", "F3"]  # BK9 was not shown; F9 is not in the prompt
    assert call.invalid_ids == 2


def test_a_stale_blocks_ids_are_invalid() -> None:
    call = _run_call(
        _cfg(), reviews=[_review(evidence=["NM1"])], prompt="NM1 appears in the text", ctx=_ctx()
    )
    assert call.reviews[0].evidence == [] and call.invalid_ids == 1


def test_an_ungrounded_sentence_never_reaches_the_card() -> None:
    call = _run_call(
        _cfg(),
        reviews=[_review(risks="Premium is $1.50. A $999 collapse is likely.", summary="Fine.")],
        prompt="Premium $1.50 per share; strike 60",
    )
    (review,) = call.reviews
    assert review.risks == "Premium is $1.50." and review.summary == "Fine."
    assert call.ungrounded == 1


def test_a_number_a_fact_shows_grounds_a_sentence() -> None:
    ctx = FactContext("t", {"BK1": Fact("k", "NLV $100,000", (100000.0,))}, 1, "v")
    call = _run_call(
        _cfg(),
        reviews=[_review(why_attractive="The account is $100,000.")],
        prompt="BK1",
        ctx=ctx,
    )
    assert call.reviews[0].why_attractive == "The account is $100,000." and call.ungrounded == 0


def test_with_facts_off_nothing_is_grounded_or_filtered() -> None:
    call = _run_call(
        _cfg(facts=False),
        reviews=[_review(risks="A $999 collapse.", evidence=["BK9"])],
        prompt="",
    )
    assert call.reviews[0].risks == "A $999 collapse." and call.reviews[0].evidence == ["BK9"]
    assert (call.ungrounded, call.invalid_ids) == (0, 0)
