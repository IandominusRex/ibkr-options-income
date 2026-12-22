"""Run 2 foundations Task 25: the reviewer prompt and record cleanups (R-F2).

No stale figure in the universe block, no default verdict in the rubric, no write-only memory,
and every stored review carries the model and the prompt version that produced it.
"""

from __future__ import annotations

import re
from unittest.mock import MagicMock

import pytest
from sqlalchemy import func, select

import src.claude.prompts.roll as roll_prompt
import src.claude.prompts.strategist as strat
from src.storage.models import ClaudeMemoryRow, ClaudeReviewRow
from tests.test_scan_review_reuse import (
    _candidate,
    _db_setup,
    _make_account,
    _review,
    _stub_pipeline,
)

VERSION = re.compile(r"^\d{4}-\d{2}-\d{2}\.\d+$")


def _universe(monkeypatch: pytest.MonkeyPatch, **lists: list[str]) -> None:
    import src.common.universe as universe

    base: dict[str, list[str]] = {
        "would_own": [],
        "actively_wheeling": [],
        "watchlist": [],
        "indexes": [],
    }
    base.update(lists)
    monkeypatch.setattr(universe, "effective_universe", lambda: base)


def test_the_universe_block_carries_no_stale_figures(monkeypatch: pytest.MonkeyPatch) -> None:
    _universe(monkeypatch, would_own=["HACK", "IGV", "CRWD"], indexes=["HACK", "IGV"])
    ctx = strat.universe_context(["HACK", "IGV", "CRWD", "MSFT"])
    assert not re.search(r"\$\d", ctx)
    assert "iv rank" not in ctx.lower()
    assert "Jun-2026" not in ctx
    assert "HACK" in ctx and "IGV" in ctx
    assert "overlaps CRWD and PANW-style names" in ctx
    assert "overlaps MSFT/ORCL/CRM" in ctx


def test_membership_follows_the_universe(monkeypatch: pytest.MonkeyPatch) -> None:
    _universe(monkeypatch, would_own=["ASTS"], actively_wheeling=["ASTS"], watchlist=["ASTS"])
    line = next(
        ln for ln in strat.universe_context(["ASTS"]).splitlines() if ln.strip().startswith("ASTS")
    )
    assert "CC ONLY" not in line and "CC-only" not in line
    assert "in would_own" in line and "ACTIVELY_WHEELING" in line
    # the same name taken out of would_own reads as CC-only, from the same code
    _universe(monkeypatch, watchlist=["ASTS"])
    line = next(
        ln for ln in strat.universe_context(["ASTS"]).splitlines() if ln.strip().startswith("ASTS")
    )
    assert "NOT in would_own" in line and "CC only" in line
    # dip-watch: in would_own, not actively wheeling
    _universe(monkeypatch, would_own=["ASTS"], watchlist=["ASTS"])
    line = next(
        ln for ln in strat.universe_context(["ASTS"]).splitlines() if ln.strip().startswith("ASTS")
    )
    assert "DIP-WATCH" in line and "ACTIVELY_WHEELING" not in line


def test_the_table_carries_only_the_reviewed_names(monkeypatch: pytest.MonkeyPatch) -> None:
    _universe(monkeypatch, would_own=["MARA", "NVDA", "ZZZZ"])
    ctx = strat.universe_context(["MARA", "ZZZZ"])
    assert "MARA" in ctx
    for other in ("NVDA", "ASTS", "TQQQ", "HACK", "BABA"):
        assert other not in ctx
    # a name with no prose still gets its membership line
    assert any(ln.strip().startswith("ZZZZ") and "in would_own" in ln for ln in ctx.splitlines())


def test_prose_never_states_membership() -> None:
    banned = (
        "would_own",
        "NOT in would_own",
        "CC ONLY",
        "CC-only",
        "CC+CSP",
        "watchlist",
        "ACTIVELY_WHEELING",
        "DIP-WATCH",
    )
    for name, prose in strat._NAME_PROSE.items():
        for word in banned:
            assert word.lower() not in prose.lower(), (name, word)


def test_the_prompt_renders_membership_for_the_candidate_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _universe(monkeypatch, would_own=["AAPL"], watchlist=["AAPL"])
    prompt = strat.build_prompt([_candidate()], _make_account())
    assert "UNIVERSE CONTEXT" in prompt
    assert "ASTS" not in prompt


@pytest.mark.parametrize("single", [False, True])
def test_the_rubric_has_no_default_verdict(single: bool) -> None:
    prompt = strat.build_prompt([_candidate()], _make_account(), single_ticker=single)
    assert "Default to" not in prompt
    assert 'Default "' not in prompt
    # review pass: no base-rate sentence anchoring the verdict either
    assert "Most gate-passing trades" not in prompt
    assert "no concrete red flag inside this trade's window" in prompt
    assert "citing a specific FACT" in prompt


def test_prompt_versions_have_the_pinned_format() -> None:
    assert VERSION.match(strat.PROMPT_VERSION)
    assert VERSION.match(roll_prompt.PROMPT_VERSION)


@pytest.mark.asyncio
async def test_a_scan_writes_no_memory_and_stamps_the_review(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    import src.orchestrator.scan as scanmod
    from src.common.config import get_config
    from src.storage.db import session_scope

    monkeypatch.setattr(get_config(), "universe", {"would_own": ["AAPL"], "sectors": {"AAPL": "t"}})
    _stub_pipeline(scanmod, monkeypatch, {"n": 0})
    spy = MagicMock()
    monkeypatch.setattr(scanmod, "_persist_memory", spy)
    # the real writer, so a row would exist if the scan still called it
    await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1")
    spy.assert_not_called()
    with session_scope() as s:
        assert s.execute(select(func.count()).select_from(ClaudeMemoryRow)).scalar_one() == 0
        row = s.execute(select(ClaudeReviewRow)).scalars().one()
        assert row.prompt_version == strat.PROMPT_VERSION
        assert VERSION.match(row.prompt_version)
        assert row.model


def test_the_stored_model_is_the_backends(tmp_path, monkeypatch) -> None:
    _db_setup(tmp_path, monkeypatch)
    import src.orchestrator.scan as scanmod
    from src.common.config import get_config
    from src.storage.db import session_scope

    cfg = get_config().claude
    monkeypatch.setattr(cfg, "ollama_model", "qwen3.5:4b")
    monkeypatch.setattr(cfg, "model", "")
    monkeypatch.setattr(cfg, "review_model", "claude-sonnet-5-5")
    cli = _review("c-1").model_copy(update={"backend": "cli"})
    local = _review("c-2").model_copy(update={"backend": "ollama"})
    scanmod._persist_candidates([_candidate("c-1"), _candidate("c-2")], [cli, local], "run-1")
    with session_scope() as s:
        rows = {r.candidate_id: r.model for r in s.execute(select(ClaudeReviewRow)).scalars()}
    assert rows == {"c-1": "claude-sonnet-5-5", "c-2": "ollama:qwen3.5:4b"}


def _f7(**update: object) -> str:
    cand = _candidate().model_copy(update=update)
    prompt = strat.build_prompt([cand], _make_account())
    return next(ln for ln in prompt.splitlines() if ln.strip().startswith("F7"))


def test_a_trial_lot_is_labelled_and_f7_names_the_waived_gates() -> None:
    plain = _f7()
    assert "fair value, IV" in plain and "premium trial" not in plain
    f7 = _f7(premium_trial=True)
    assert "fair value, IV" not in f7
    assert "premium trial" in f7
    assert "fair-value floor" in f7 and "IV/RV" in f7
    assert "waived" in f7
    # it only tells Claude what happened: nothing about the cut or the size
    assert "cut" not in f7.lower() and "max_contracts" not in f7


def test_a_bottoming_lot_keeps_its_own_f7() -> None:
    from src.common.schemas import SizingNote

    note = SizingNote(
        pre_regime_contracts=1,
        regime="normal",
        regime_index="SPY",
        per_trade_cap=1,
        budget_multiplier=1.0,
        vrp_waived=True,
    )
    f7 = _f7(sizing=note)
    assert "bottoming signal" in f7 and "premium trial" not in f7


# Task 23 (week review W-11, R-26): the universe prose follows the 2026-12 purge, and a robust-RV
# lane lot gets its own F7.
_ARCHIVED = ("HIMS", "ASTS", "SOFI", "RGTI", "NBIS", "BE", "RKLB", "MARA", "TSLL")


def test_no_prose_for_an_archived_name() -> None:
    for name in _ARCHIVED:
        assert name not in strat._NAME_PROSE, name
    # the surviving lines do not point at an archived name either
    for name, prose in strat._NAME_PROSE.items():
        for gone in _ARCHIVED:
            assert not re.search(rf"\b{gone}\b", prose), (name, gone)


def test_the_rules_name_no_archived_ticker() -> None:
    for group, rule in strat._NAME_RULES:
        for gone in _ARCHIVED:
            assert gone not in group, (rule, gone)
            assert not re.search(rf"\b{gone}\b", rule), (rule, gone)
    groups = {rule.split(":")[0]: group for group, rule in strat._NAME_RULES}
    leveraged = next(g for g, r in strat._NAME_RULES if r.startswith("- Leveraged ETFs"))
    speculative = next(g for g, r in strat._NAME_RULES if r.startswith("- Speculative RISKY"))
    assert leveraged == frozenset({"TQQQ", "SOXL", "LABU"})
    assert speculative == frozenset({"IONQ"})
    assert groups  # the rule table is not empty


def _lane_note():
    from src.common.schemas import VrpLaneNote

    return VrpLaneNote(rv_star=31.5, min_credit=0.84, iv_rv_star=1.27, delta_max=0.2)


def _f7_lines(**update: object) -> list[str]:
    cand = _candidate().model_copy(update=update)
    prompt = strat.build_prompt([cand], _make_account())
    return [ln.strip() for ln in prompt.splitlines() if ln.strip().startswith("F7")]


def test_a_lane_lot_gets_its_own_f7() -> None:
    (f7,) = _f7_lines(vrp_lane=_lane_note())
    assert "robust-RV lane" in f7
    assert "$0.84" in f7 and "31.5%" in f7 and "1.27" in f7
    assert "fair-value" in f7 and "IV-rank" in f7 and "IV/RV" in f7 and "waived" in f7
    # an ordinary lot's line is not printed for it, and the line says nothing of the cut or size
    assert "Passed every deterministic gate" not in f7
    assert "cut" not in f7.lower() and "size" not in f7.lower()
    assert "max_contracts" not in f7
    # the same input always renders the same line
    assert _f7_lines(vrp_lane=_lane_note()) == [f7]
    # a lot with no lane keeps the plain line
    (plain,) = _f7_lines()
    assert "lane" not in plain


def test_a_lot_with_both_tags_shows_both_f7_lines() -> None:
    trial, lane = _f7_lines(vrp_lane=_lane_note(), premium_trial=True)
    assert "premium trial lot" in trial and "robust-RV lane" not in trial
    assert "robust-RV lane" in lane and "premium trial" not in lane
