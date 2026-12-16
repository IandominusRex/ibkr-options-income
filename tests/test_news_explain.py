# tests/test_news_explain.py
from __future__ import annotations

import json
from datetime import UTC, datetime

from src.news import explain as X
from src.news.llm import LlmResult
from src.news.schemas import ClusterView, FactSheet, ItemView

NOW = datetime(2026, 10, 14, 15, tzinfo=UTC)
GOOD = {
    "headline": "NVDA slides on curbs",
    "what_happened": "NVDA fell 6.2% on export curbs.",
    "read": "Move is 2x implied.",
    "bull": "AI demand intact",
    "bear": "China revenue at risk",
    "verdict": "overreaction_likely",
    "confidence": "medium",
    "book_impact": "",
    "setup_impact": "",
    "evidence": ["F1", "N1"],
}


def _facts():
    s = FactSheet()
    s.add("Move today", -6.2, "-6.2%")
    s.add("Move ÷ implied", 2.0, "2.0× implied")
    return s


def test_explain_happy_path(news_db, monkeypatch) -> None:
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: LlmResult(json.dumps(GOOD), "cli"))
    out = X.explain_card(
        "ticker_move",
        headlines=[ItemView(title="Nvidia hit by curbs")],
        facts=_facts(),
        prior=None,
        reaction=None,
        now=NOW,
    )
    assert (
        out.stage == "explained"
        and out.backend == "cli"
        and out.explanation.verdict == "overreaction_likely"
    )


def test_invalid_then_valid_retries_once(news_db, monkeypatch) -> None:
    replies = iter([LlmResult('{"headline": "x"}', "cli"), LlmResult(json.dumps(GOOD), "cli")])
    prompts = []
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: prompts.append(prompt) or next(replies))
    out = X.explain_card(
        "ticker_move", headlines=[], facts=_facts(), prior=None, reaction=None, now=NOW
    )
    assert out.stage == "explained" and "validation error" in prompts[1].lower()


def test_unavailable_is_fallback(news_db, monkeypatch) -> None:
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: None)
    monkeypatch.setattr(X, "cap_reached", lambda now: True)
    out = X.explain_card(
        "ticker_move", headlines=[], facts=_facts(), prior=None, reaction=None, now=NOW
    )
    assert out.stage == "fallback" and out.explanation is None and out.note == "🧠 off (daily cap)"


def test_digest_reads_batch_one_call(news_db, monkeypatch) -> None:
    calls = []
    body = {
        "items": [
            {
                "cluster_id": 1,
                "headline": "Fed split",
                "read": "Fewer cuts.",
                "verdict": "priced_in",
                "evidence": ["N1"],
            }
        ]
    }
    monkeypatch.setattr(
        X, "call_llm", lambda prompt, **kw: calls.append(1) or LlmResult(json.dumps(body), "cli")
    )
    cl = ClusterView(
        id=1,
        headline="Fed minutes show split",
        category="macro",
        first_seen=NOW,
        last_seen=NOW,
        source_count=2,
        items=[ItemView(title="Fed minutes show split")],
    )
    reads = X.digest_reads([cl], FactSheet(), now=NOW)
    assert calls == [1] and reads[1].read == "Fewer cuts."


def test_invalid_twice_is_fallback_unavailable(news_db, monkeypatch) -> None:
    monkeypatch.setattr(
        X, "call_llm", lambda prompt, **kw: LlmResult('{"headline": "x"}', "ollama")
    )
    monkeypatch.setattr(X, "cap_reached", lambda now: False)
    out = X.explain_card(
        "ticker_move", headlines=[], facts=_facts(), prior=None, reaction=None, now=NOW
    )
    assert out.stage == "fallback" and out.backend == "ollama" and out.note == "🧠 unavailable"


def test_ungrounded_number_is_trimmed_and_what_falls_back(news_db, monkeypatch) -> None:
    bad = {**GOOD, "what_happened": "NVDA fell 9.9% on export curbs."}
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: LlmResult(json.dumps(bad), "cli"))
    out = X.explain_card(
        "ticker_move",
        headlines=[ItemView(title="Nvidia hit by curbs")],
        facts=_facts(),
        prior=None,
        reaction=None,
        now=NOW,
        fallback_what="Move today: -6.2%",
    )
    assert out.trimmed and out.explanation.what_happened == "Move today: -6.2%"


def test_digest_reads_drop_unknown_cluster_ids(news_db, monkeypatch) -> None:
    """Replaces test_editor_drops_unknown_cluster_ids: the editor pass was removed (the triage
    orders the digest now), but the model must still never invent a cluster the digest shows."""
    body = {
        "items": [
            {
                "cluster_id": 1,
                "headline": "Fed split",
                "read": "Fewer cuts.",
                "verdict": "priced_in",
                "evidence": ["N1"],
            },
            {
                "cluster_id": 99,
                "headline": "Ghost",
                "read": "Not shown.",
                "verdict": "unclear",
                "evidence": [],
            },
        ]
    }
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: LlmResult(json.dumps(body), "cli"))
    cl = ClusterView(
        id=1,
        headline="Fed minutes",
        category="macro",
        first_seen=NOW,
        last_seen=NOW,
        source_count=2,
        items=[ItemView(title="Fed minutes show split")],
    )
    reads = X.digest_reads([cl], FactSheet(), now=NOW)
    assert list(reads) == [1]
    assert X.digest_reads([], FactSheet(), now=NOW) == {}
    assert not hasattr(X, "edit_digest")


def test_writer_prompt_carries_facts_prior_and_reaction_gap() -> None:
    from src.news.playbook import PlaybookPrior
    from src.news.prompts import number_headlines, writer_prompt

    block, index = number_headlines(
        [ItemView(title="CPI hot", source="Reuters", summary="Core up")]
    )
    prior = PlaybookPrior(key="cpi", direction="hot", arrows={"stocks": "🔴"}, rationale="rates up")
    p = writer_prompt("macro_print", headlines=block, facts=_facts(), prior=prior, reaction=None)
    assert "F1 Move today: -6.2%" in p and "N1 [Reuters] CPI hot" in p
    assert "stocks: textbook 🔴 | actual pending" in p and "textbook rationale: rates up" in p
    assert set(index) == {"N1"}


def test_an_explanation_citing_nothing_is_withheld(news_db, monkeypatch) -> None:
    """2026-10-09: the claims card shipped a "risk-off rally" read with evidence []."""
    bad = {**GOOD, "verdict": "unclear", "evidence": []}
    monkeypatch.setattr(X, "call_llm", lambda prompt, **kw: LlmResult(json.dumps(bad), "ollama"))
    out = X.explain_card(
        "macro_print", headlines=[], facts=_facts(), prior=None, reaction=None, now=NOW
    )
    assert out.explanation is None and out.stage == "fallback"
    assert out.note == "🧠 withheld (uncited)" and out.backend == "ollama"


def test_headlines_carry_their_date() -> None:
    from src.news.prompts import number_headlines

    block, _ = number_headlines(
        [ItemView(title="Why Is ASTS Falling", source="Benzinga", published_at=NOW)]
    )
    assert block == "N1 [Benzinga, Oct 14] Why Is ASTS Falling"


def _calls(monkeypatch, texts):
    seen = []

    def fake(prompt, **kw):
        seen.append(prompt)
        return LlmResult(texts[min(len(seen), len(texts)) - 1], "cli") if texts else None

    monkeypatch.setattr(X, "call_llm", fake)
    return seen


def test_explain_treats_a_missing_payload_as_failure(news_db, monkeypatch) -> None:
    from src.news.schemas import Explanation

    seen = _calls(monkeypatch, ["not json at all", "still not json"])
    out, _ = X.validated_call(Explanation, "p", schema={}, prefix="t", now=NOW)
    assert out is None
    assert len(seen) == 2  # one retry showing the problem, then failure


def test_triage_requires_its_items_key(news_db, monkeypatch) -> None:
    from src.news.schemas import PictureDraft, TriageOutput

    for model in (TriageOutput, PictureDraft):
        seen = _calls(monkeypatch, ["{}", "{}"])
        out, _ = X.validated_call(model, "p", schema={}, prefix="t", now=NOW)
        assert out is None and len(seen) == 2


def test_an_explicit_empty_list_is_still_an_answer(news_db, monkeypatch) -> None:
    from src.news.schemas import DigestReads, PictureDraft, TriageOutput

    _calls(monkeypatch, ['{"items": []}'])
    out, _ = X.validated_call(TriageOutput, "p", schema={}, prefix="t", now=NOW)
    assert out is not None and out.items == []
    _calls(monkeypatch, ['{"items": []}'])
    out2, _ = X.validated_call(DigestReads, "p", schema={}, prefix="t", now=NOW)
    assert out2 is not None and out2.items == []
    _calls(monkeypatch, ['{"stories": []}'])
    out3, _ = X.validated_call(PictureDraft, "p", schema={}, prefix="t", now=NOW)
    assert out3 is not None and out3.stories == []
