"""The structured, grounded roll review (Mastermind B1 Task 16, R-E3)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from src.claude import fact_context, ollama_runner, runner
from src.claude.fact_context import FactContext
from src.claude.parser import parse_ollama_roll_output, parse_roll_output
from src.common.fact_types import Fact
from src.common.schemas import (
    OptionQuote,
    OptionRight,
    PositionSnapshot,
    RollDecision,
    RollReview,
)
from src.storage import roll_reviews
from src.storage.models import ReviewOutcomeRow, RollAnswerRow, RollReviewRow
from tests.review_call_helpers import roll_call
from tests.test_dossier_readers import _alert, _pos, _quote


def _rr(**over) -> RollReview:
    fields = dict(
        position_symbol="GOOGL x",
        recommendation="close",
        roll_target="",
        rationale="Close it.",
        risks="Gap risk.",
    )
    fields.update(over)
    return RollReview(**fields)


@pytest.mark.parametrize(
    ("policy", "recommendation", "family", "stance"),
    [
        ("roll", "roll", "roll", "agree"),
        ("assign", "hold", "hold", "agree"),
        ("let_called_away", "hold", "hold", "agree"),
        ("roll", "close", "close", "disagree"),
        ("close", "hold", "hold", "disagree"),
        ("assign", "roll", "roll", "disagree"),
        ("hold", "close", "close", "disagree"),
    ],
)
def test_family_and_derived_stance(policy, recommendation, family, stance) -> None:
    assert roll_reviews.family(recommendation) == family
    assert roll_reviews.derived_stance(policy, recommendation) == stance


def test_a_contradicting_stated_stance_is_kept_and_flagged(db) -> None:
    review = _rr(recommendation="close", stance="agree", evidence=["BK1"], backend="cli")
    rid = roll_reviews.record(
        position_symbol="GOOGL x",
        con_id=3,
        answer_id=11,
        outcome_id=12,
        policy_action="roll",
        review=review,
    )
    with db() as s:
        row = s.get(RollReviewRow, rid)
        assert (row.stated_stance, row.derived_stance, row.stance_mismatch) == (
            "agree",
            "disagree",
            True,
        )
        assert (row.family, row.policy_action, row.answer_id, row.outcome_id) == (
            "close",
            "roll",
            11,
            12,
        )
        assert row.evidence == ["BK1"] and row.backend == "cli"


def test_a_matching_or_missing_stance_is_not_a_mismatch(db) -> None:
    for stance in ("disagree", None):
        rid = roll_reviews.record(
            position_symbol="X",
            con_id=None,
            answer_id=None,
            outcome_id=None,
            policy_action="roll",
            review=_rr(recommendation="close", stance=stance),
        )
        with db() as s:
            assert s.get(RollReviewRow, rid).stance_mismatch is False


def test_a_bad_stance_reads_none() -> None:
    assert _rr(stance="maybe").stance is None
    assert _rr(stance=3).stance is None
    assert _rr(stance=" Disagree ").stance == "disagree"
    assert _rr(evidence="BK1").evidence == []
    assert _rr(evidence=["BK1", 3, " ", "MK2"]).evidence == ["BK1", "MK2"]
    assert _rr().evidence == [] and _rr().backend is None


def test_the_parser_blanks_a_model_written_backend() -> None:
    payload = {**_rr().model_dump(mode="json"), "backend": "cli", "stance": "agree"}
    cli = parse_roll_output(json.dumps({"result": json.dumps(payload)}))
    local = parse_ollama_roll_output(json.dumps(payload))
    assert cli is not None and local is not None
    assert cli.backend is None and local.backend is None
    assert cli.stance == "agree"


def _cfg() -> SimpleNamespace:
    return SimpleNamespace(
        backend="cli",
        enabled=True,
        max_retries=0,
        timeout_seconds=5.0,
        cli_command="claude",
        output_format="json",
        max_turns=1,
        model="",
        effort="",
        disallowed_tools="",
        ollama_model="q",
        model_for=lambda kind: "",
        facts=SimpleNamespace(enabled=True),
    )


def test_the_roll_call_is_grounded_and_stamped() -> None:
    ctx = FactContext("t", {"BK1": Fact("k", "NLV $100,000", (100000.0,))}, 5, "ctxversion03")
    review = _rr(
        recommendation="close",
        rationale="The short is $2.50 under water. We will lose $9,999.",
        risks="Gap risk.",
        evidence=["BK1", "BK7"],
        backend=None,
    )

    def fake_cli(*a, **kw):
        kw["prompt_sink"].append("=== LIVE QUOTE ===\nmid $2.50\nBK1 NLV $100,000")
        return review, None

    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "_review_roll_cli", side_effect=fake_cli),
        patch.object(fact_context, "roll_context", return_value=ctx),
        patch.object(runner, "load_value_block", return_value=None),
        patch.object(runner, "load_picture_block", return_value=None),
        patch.object(runner, "load_dossier_block", return_value=None),
    ):
        gc.return_value.claude = _cfg()
        call = runner.review_roll_call(_alert(), _pos(), _quote(), proposal="HOLD")
    out = call.review
    assert out is not None and out.backend == "cli"
    assert out.rationale == "The short is $2.50 under water."
    assert out.evidence == ["BK1"]
    assert (call.ungrounded, call.invalid_ids, call.backend) == (1, 1, "cli")
    assert call.ctx.context_version == "ctxversion03" and len(call.prompt_hash) == 12


def test_a_roll_call_that_failed_says_why() -> None:
    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "_review_roll_cli", return_value=(None, "usage_limit")),
        patch.object(ollama_runner, "review_roll") as local,
        patch.object(fact_context, "roll_context", return_value=FactContext("", {}, 0, "v")),
        patch.object(runner, "load_value_block", return_value=None),
        patch.object(runner, "load_picture_block", return_value=None),
        patch.object(runner, "load_dossier_block", return_value=None),
    ):
        gc.return_value.claude = _cfg()
        call = runner.review_roll_call(_alert(), _pos(), _quote())
    assert call.review is None and call.error == "usage_limit" and not local.called


_EXP = date.today() + timedelta(days=5)


def _short() -> PositionSnapshot:
    return PositionSnapshot(
        symbol="GOOGL x",
        sec_type="OPT",
        position=-1,
        avg_cost=1.0,
        right=OptionRight.PUT,
        strike=335.0,
        expiry=_EXP,
        underlying="GOOGL",
        con_id=3,
    )


def _short_quote() -> OptionQuote:
    return OptionQuote(
        underlying="GOOGL",
        right=OptionRight.PUT,
        strike=335.0,
        expiry=_EXP,
        bid=1.0,
        ask=1.2,
        mid=1.1,
        delta=-0.6,
        underlying_price=330.0,
        dte=5,
    )


async def test_the_monitor_stores_the_review_with_its_decision(db) -> None:
    from src.common.config import get_config
    from src.monitor import intraday

    cfg = get_config().model_copy(deep=True)
    cfg.claude.enabled = True
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    review = _rr(
        position_symbol="GOOGL x", recommendation="close", stance="disagree", backend="cli"
    )
    with (
        patch.object(intraday, "_alert_window_open", return_value=True),
        patch.object(intraday, "review_roll_call", return_value=roll_call(review)),
        patch(
            "src.execution.roll_pipeline.evaluate_roll",
            new=AsyncMock(return_value=(decision, None)),
        ),
    ):
        await intraday.handle_roll_trigger(
            _short(),
            _short_quote(),
            ib=MagicMock(),
            bot=AsyncMock(),
            chat_id="1",
            cfg=cfg,
            fund=None,
            state=intraday.RollEvalState(),
            now=0.0,
        )
    with db() as s:
        answer = s.scalars(select(RollAnswerRow).where(RollAnswerRow.kind == "decision")).one()
        outcome = s.scalars(select(ReviewOutcomeRow)).one()
        row = s.scalars(select(RollReviewRow)).one()
    assert answer.action == "assign" and answer.source == "policy"
    assert (outcome.kind, outcome.ref, outcome.n_requested, outcome.n_returned) == (
        "roll",
        "GOOGL x",
        1,
        1,
    )
    assert row.answer_id == answer.id and row.outcome_id == outcome.id
    assert (row.policy_action, row.family, row.derived_stance) == ("assign", "close", "disagree")
    assert row.stance_mismatch is False


async def test_a_failed_roll_call_records_an_outcome_and_no_review(db) -> None:
    from src.common.config import get_config
    from src.monitor import intraday

    cfg = get_config().model_copy(deep=True)
    cfg.claude.enabled = True
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    with (
        patch.object(intraday, "_alert_window_open", return_value=True),
        patch.object(intraday, "review_roll_call", return_value=roll_call(None, error="timeout")),
        patch(
            "src.execution.roll_pipeline.evaluate_roll",
            new=AsyncMock(return_value=(decision, None)),
        ),
    ):
        await intraday.handle_roll_trigger(
            _short(),
            _short_quote(),
            ib=MagicMock(),
            bot=AsyncMock(),
            chat_id="1",
            cfg=cfg,
            fund=None,
            state=intraday.RollEvalState(),
            now=0.0,
        )
    with db() as s:
        outcome = s.scalars(select(ReviewOutcomeRow)).one()
        assert (outcome.error, outcome.n_returned) == ("timeout", 0)
        assert s.scalars(select(RollReviewRow)).first() is None


def test_the_roll_schema_asks_for_a_stance_and_evidence_only_with_facts() -> None:
    from src.claude.prompts.roll import build_roll_prompt

    plain = build_roll_prompt(_alert(), _pos(), _quote(), proposal="HOLD")
    assert '"stance"' not in plain and '"evidence"' not in plain
    with_facts = build_roll_prompt(
        _alert(), _pos(), _quote(), proposal="HOLD", fact_block="=== BOOK (as of x) ===\nBK1 a"
    )
    assert '"stance": "<agree | disagree> with the system proposal"' in with_facts
    assert '"evidence": ["<BK#/MK#/EV#/NM#/TR# id you relied on>", ...]' in with_facts
    no_proposal = build_roll_prompt(_alert(), _pos(), _quote(), fact_block="=== BOOK ===\nBK1 a")
    assert '"stance"' not in no_proposal and '"evidence"' in no_proposal
