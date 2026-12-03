"""The fact context in both reviews (Mastermind B1 Task 15): the five blocks trimmed to R-E1's
ceilings, a failing builder named and not raised, the switch that restores today's prompts, the
context version, the prompt placement, and the local reviewer's empty-handed path (R-E2)."""

from __future__ import annotations

import subprocess
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.claude import fact_context, ollama_runner, runner
from src.claude.fact_context import FACT_RULES, FactContext
from src.claude.prompts.roll import build_roll_prompt
from src.claude.prompts.strategist import build_prompt
from src.common.config import get_config
from src.common.fact_types import DAILY, Fact, FactBlock
from src.common.schemas import OptionRight, Strategy
from tests.test_claude import _make_account, _make_candidate
from tests.test_dossier_readers import _alert, _pos, _quote

# A Wednesday inside RTH: the BOOK block is 20-minute fresh, the daily blocks as of this morning.
NOW = datetime(2026, 11, 25, 15, 0, tzinfo=UTC)
AT = NOW - timedelta(minutes=1)


def _csp():
    return _make_candidate(
        "c-1",
        strategy=Strategy.CASH_SECURED_PUT,
        underlying="TQQQ",
        strike=60.0,
        right=OptionRight.PUT,
    )


def _block(name: str, prefix: str, n: int, *, as_of=AT, max_age=DAILY) -> FactBlock:
    """*n* facts of about 150 characters each: far more than any block's budget."""
    return FactBlock(
        name,
        prefix,
        tuple(
            Fact(f"{prefix.lower()}.{i}", f"{name} line {i}: " + "word " * 25, (float(i),))
            for i in range(1, n + 1)
        ),
        as_of,
        max_age,
        "test",
    )


def _stub_builders(monkeypatch: pytest.MonkeyPatch, *, n: int = 60) -> None:
    from src.common.fact_types import BOOK_RTH

    monkeypatch.setattr(
        fact_context,
        "build_book_block",
        lambda now, names=None: _block("BOOK", "BK", n, max_age=BOOK_RTH),
    )
    monkeypatch.setattr(
        fact_context, "build_market_block", lambda now: _block("MARKET STATE", "MK", n)
    )
    monkeypatch.setattr(
        fact_context, "build_events_block", lambda now, names: _block("EVENTS (45 DAYS)", "EV", n)
    )
    monkeypatch.setattr(
        fact_context, "build_names_block", lambda now, names: _block("NAMES", "NM", n)
    )
    monkeypatch.setattr(
        fact_context,
        "build_track_block",
        lambda now, names, *, max_tokens=1500: _block("TRACK RECORD", "TR", n),
    )


HEADERS = (
    "=== BOOK (as of",
    "=== MARKET STATE (as of",
    "=== EVENTS (45 DAYS) (as of",
    "=== NAMES (as of",
    "=== TRACK RECORD (as of",
)


def test_review_facts_fit_the_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch)
    ctx = fact_context.review_context([f"N{i}" for i in range(10)], NOW)
    print(f"review fact context: {ctx.tokens} tokens")
    assert 0 < ctx.tokens <= 3000
    assert all(h in ctx.text for h in HEADERS)
    assert "more left out by the size limit" in ctx.text
    assert FACT_RULES in ctx.text
    assert "BK1" in ctx.facts and "TR1" in ctx.facts


def test_roll_facts_fit_the_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch)
    ctx = fact_context.roll_context("TQQQ", NOW)
    print(f"roll fact context: {ctx.tokens} tokens")
    assert 0 < ctx.tokens <= 2000
    assert all(h in ctx.text for h in HEADERS)
    assert FACT_RULES in ctx.text


def test_the_track_builder_is_told_its_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch)
    seen: dict = {}

    def track(now, names, *, max_tokens=1500):
        seen["max_tokens"] = max_tokens
        return _block("TRACK RECORD", "TR", 3)

    monkeypatch.setattr(fact_context, "build_track_block", track)
    fact_context.review_context(["TQQQ"], NOW)
    assert 0 < seen["max_tokens"] <= fact_context.REVIEW_BUDGETS["TRACK"]


def test_a_failing_builder_is_named_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch, n=3)

    def boom(now, names):
        raise RuntimeError("calendar is down")

    monkeypatch.setattr(fact_context, "build_events_block", boom)
    ctx = fact_context.review_context(["TQQQ"], NOW)
    assert "=== EVENTS (45 DAYS) (unavailable) ===" in ctx.text
    assert "=== BOOK (as of" in ctx.text and "=== TRACK RECORD (as of" in ctx.text
    assert not any(k.startswith("EV") for k in ctx.facts)


def test_a_stale_block_shows_no_fact_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch, n=3)
    old = NOW - timedelta(days=4)
    monkeypatch.setattr(
        fact_context, "build_names_block", lambda now, names: _block("NAMES", "NM", 3, as_of=old)
    )
    ctx = fact_context.review_context(["TQQQ"], NOW)
    assert "=== NAMES (STALE since" in ctx.text
    assert not any(k.startswith("NM") for k in ctx.facts) and "BK1" in ctx.facts


def test_disabled_means_no_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch, n=3)
    monkeypatch.setattr(get_config().claude.facts, "enabled", False)
    for ctx in (fact_context.review_context(["TQQQ"], NOW), fact_context.roll_context("TQQQ", NOW)):
        assert ctx == FactContext("", {}, 0, fact_context.context_version())


def test_context_version_changes_with_a_fact_module(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    mod = tmp_path / "facts.py"
    mod.write_text("a = 1\n")
    monkeypatch.setattr(fact_context, "CONTEXT_MODULES", (str(mod),))
    first = fact_context.context_version()
    assert first == fact_context.context_version() and len(first) == 12
    mod.write_text("a = 22\n")
    assert fact_context.context_version() != first


def test_a_change_to_the_plan_block_is_a_new_context_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """The PLAN block is part of what the reviewer reads and was in neither digest, so an edit to
    its header opened no B1 window (pre-open review R-3)."""
    plan = "src/claude/plan_context.py"
    for rel in {*fact_context.CONTEXT_MODULES, plan}:
        copy = tmp_path / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes((fact_context._ROOT / rel).read_bytes())
    monkeypatch.setattr(fact_context, "_ROOT", tmp_path)
    before = fact_context.context_version()
    source = (tmp_path / plan).read_text(encoding="utf-8")
    assert "=== PLAN (" in source
    (tmp_path / plan).write_text(source.replace("=== PLAN (", "=== TODAY'S PLAN ("), "utf-8")
    assert fact_context.context_version() != before


def test_the_real_context_modules_all_exist() -> None:
    for rel in fact_context.CONTEXT_MODULES:
        assert (fact_context._ROOT / rel).is_file(), rel
    assert len(fact_context.prompt_hash("review")) == len(fact_context.prompt_hash("roll")) == 12
    assert fact_context.prompt_hash("review") != fact_context.prompt_hash("roll")


def test_the_review_prompt_carries_the_facts_and_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch, n=5)
    ctx = fact_context.review_context(["TQQQ"], NOW)
    prompt = build_prompt([_csp()], _make_account(), fact_block=ctx.text)
    assert "BK1" in prompt and FACT_RULES in prompt
    assert "=== YOUR BOOK ===" not in prompt
    assert prompt.index("=== PORTFOLIO SUMMARY ===") < prompt.index("=== BOOK (as of")
    assert prompt.index("=== BOOK (as of") < prompt.index("=== TRADE CANDIDATES ===")
    assert "F#/N#/BK#/MK#/EV#/NM#/TR# ids" in prompt


def test_a_review_prompt_without_facts_is_as_before() -> None:
    plain = build_prompt([_csp()], _make_account())
    assert plain == build_prompt([_csp()], _make_account(), fact_block=None)
    assert plain == build_prompt([_csp()], _make_account(), fact_block="")
    assert (
        'Put the F#/N# ids you relied on in "evidence". Do not restate numbers that are not in FACTS.'
        in plain
    )
    assert "BK#" not in plain and "=== BOOK" not in plain


def test_the_roll_prompt_places_facts_before_the_proposal(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_builders(monkeypatch, n=5)
    ctx = fact_context.roll_context("TQQQ", NOW)
    prompt = build_roll_prompt(
        _alert(), _pos(), _quote(), proposal="ROLL 78P -> 72P", fact_block=ctx.text
    )
    assert prompt.index("=== LIVE QUOTE ===") < prompt.index("=== BOOK (as of")
    assert prompt.index("=== TRACK RECORD (as of") < prompt.index("=== SYSTEM PROPOSAL ===")
    assert FACT_RULES in prompt
    plain = build_roll_prompt(_alert(), _pos(), _quote(), proposal="ROLL 78P -> 72P")
    assert plain == build_roll_prompt(
        _alert(), _pos(), _quote(), proposal="ROLL 78P -> 72P", fact_block=None
    )


def _cli_cfg(*, facts: bool, backend: str = "cli") -> SimpleNamespace:
    return SimpleNamespace(
        backend=backend,
        enabled=True,
        max_retries=0,
        timeout_seconds=5.0,
        cli_command="claude",
        output_format="json",
        max_turns=1,
        model="",
        effort="",
        disallowed_tools="",
        model_for=lambda kind: "",
        facts=SimpleNamespace(enabled=facts),
    )


def _proc() -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], 1, stdout="", stderr="")


def test_the_cli_path_builds_the_fact_block_and_hands_it_to_the_prompt() -> None:
    seen: dict = {}
    ctx = FactContext("FACT TEXT", {}, 3, "v")
    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(runner, "build_prompt", side_effect=lambda *a, **k: seen.update(k) or "p"),
        patch.object(runner.subprocess, "run", return_value=_proc()),
        patch.object(fact_context, "review_context", return_value=ctx) as review_ctx,
        patch.object(runner, "load_value_block", return_value=None),
    ):
        cfg.return_value.claude = _cli_cfg(facts=True)
        runner.review_candidates([_csp()], _make_account())
    assert seen["fact_block"] == "FACT TEXT"
    assert review_ctx.call_args.args[0] == ["TQQQ"]


def test_with_facts_off_the_cli_prompt_gets_no_fact_block() -> None:
    seen: dict = {}
    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(runner, "build_prompt", side_effect=lambda *a, **k: seen.update(k) or "p"),
        patch.object(runner.subprocess, "run", return_value=_proc()),
        patch.object(fact_context, "review_context") as review_ctx,
        patch.object(runner, "load_value_block", return_value=None),
    ):
        cfg.return_value.claude = _cli_cfg(facts=False)
        runner.review_candidates([_csp()], _make_account())
    assert seen["fact_block"] is None
    review_ctx.assert_not_called()


def test_ollama_gets_no_fact_block() -> None:
    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(ollama_runner, "review_candidates", return_value=[]) as local,
        patch.object(ollama_runner, "review_roll", return_value=None) as local_roll,
        patch.object(fact_context, "review_context") as review_ctx,
        patch.object(fact_context, "roll_context") as roll_ctx,
        patch.object(runner, "load_value_block", return_value=None),
        patch.object(runner, "load_picture_block", return_value=None),
        patch.object(runner, "load_dossier_block", return_value=None),
    ):
        cfg.return_value.claude = _cli_cfg(facts=True, backend="ollama")
        runner.review_candidates([_csp()], _make_account())
        runner.review_roll(_alert(), _pos(), _quote())
    assert "fact_block" not in local.call_args.kwargs
    assert "fact_block" not in local_roll.call_args.kwargs
    review_ctx.assert_not_called()
    roll_ctx.assert_not_called()


def test_the_fallback_to_ollama_after_a_cli_failure_gets_no_fact_block() -> None:
    ctx = FactContext("FACT TEXT", {}, 3, "v")
    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(runner, "build_prompt", return_value="p"),
        patch.object(runner.subprocess, "run", return_value=_proc()),
        patch.object(ollama_runner, "review_candidates", return_value=[]) as local,
        patch.object(fact_context, "review_context", return_value=ctx),
        patch.object(runner, "load_value_block", return_value=None),
    ):
        cfg.return_value.claude = _cli_cfg(facts=True, backend="cli_then_ollama")
        runner.review_candidates([_csp()], _make_account())
    assert local.called and "fact_block" not in local.call_args.kwargs


def test_the_roll_review_builds_its_facts_for_the_underlying() -> None:
    seen: dict = {}
    ctx = FactContext("ROLL FACTS", {}, 3, "v")
    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(
            runner, "build_roll_prompt", side_effect=lambda *a, **k: seen.update(k) or "p"
        ),
        patch.object(runner.subprocess, "run", return_value=_proc()),
        patch.object(fact_context, "roll_context", return_value=ctx) as roll_ctx,
        patch.object(runner, "load_value_block", return_value=None),
        patch.object(runner, "load_picture_block", return_value=None),
        patch.object(runner, "load_dossier_block", return_value=None),
    ):
        cfg.return_value.claude = _cli_cfg(facts=True)
        runner.review_roll(_alert(), _pos(), _quote())
    assert seen["fact_block"] == "ROLL FACTS"
    assert roll_ctx.call_args.args[0] == (_alert().underlying or _pos().underlying)


# --------------------------------------------------------------------------- #
# What the retired YOUR BOOK block covered, now read through the fact layer's loader (R-B4)
# --------------------------------------------------------------------------- #


def test_stopouts_come_from_loss_exit_fills(db) -> None:
    from src.reporting.book_facts import load_stopouts
    from src.storage.models import FillRow, OrderRow

    today = date(2026, 10, 22)
    snap = {
        "underlying": "TQQQ",
        "strategy": "cash_secured_put",
        "right": "P",
        "strike": 78.0,
        "expiry": "2026-10-23",
        "premium": 1.2,
    }

    def fill(order_id, qty, price, reason, when, cand="open-1"):
        return FillRow(
            order_id=order_id,
            candidate_id=cand,
            action="BUY",
            filled_qty=qty,
            avg_price=price,
            close_reason=reason,
            filled_at=when,
        )

    with db() as s:
        s.add(OrderRow(candidate_id="open-1", state="filled", snapshot=snap, filled_qty=10))
        s.add(fill(2, 10, 3.1, "loss_exit", datetime(2026, 10, 21, 18, 0)))
        # A profit take, an old stop-out and a stop-out older than the window are not shown.
        s.add(fill(3, 1, 0.2, "profit_take", datetime(2026, 10, 21, 18, 5)))
        s.add(fill(4, 1, 3.0, "loss_exit", datetime(2026, 10, 1, 18, 0)))
        # A close with no stored snapshot reads its contract from the candidate id.
        s.add(
            fill(
                5,
                2,
                2.5,
                "loss_exit",
                datetime(2026, 10, 20, 15, 0),
                cand="close:SOXL:20261016:130:P",
            )
        )
    out = load_stopouts(days=5, today=today)
    assert sorted(out) == ["SOXL", "TQQQ"] and len(out["TQQQ"]) == 1
    assert "Oct 21" in out["TQQQ"][0] and "78P" in out["TQQQ"][0] and "x10" in out["TQQQ"][0]
    assert "130P Oct 16" in out["SOXL"][0] and "bought back $2.50" in out["SOXL"][0]
    assert "sold" not in out["SOXL"][0]  # no snapshot, no known credit
