"""Mastermind B2 Task 13: the PLAN block in the candidate review, and the plan-blind holdout
(spec §11.2; plan ruling R-D1 and the Section D entry ruling P1)."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import inspect, select, text

from src.claude import fact_context, ollama_runner, plan_context, runner
from src.claude.plan_context import PlanBlock
from src.claude.prompts import strategist
from src.common import brief_view
from src.common.config import get_config
from src.mastermind import store
from src.storage import review_outcomes
from src.storage.models import ClaudeReviewRow, ReviewOutcomeRow
from tests.review_call_helpers import review_call
from tests.test_claude import _make_account, _make_candidate

# 2026-12-01 22:30Z is Tuesday 17:30 ET: the brief plans Wednesday the 2nd.
EVENING = datetime(2026, 12, 1, 22, 30)  # naive UTC, as the store writes it
PLAN_DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)  # 10:00 ET on the plan day
IDS = re.compile(r"\b(?:BK|MK|EV|NM|TR|BL|RP|PQ)\d+\b")


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _add(row: object) -> int:
    with store.mastermind_session() as s:
        s.add(row)
        s.flush()
        return int(row.id)  # type: ignore[attr-defined]


def _brief(
    *,
    kind: str = "brief",
    at: datetime = EVENING,
    backend: str = "cli",
    failed: bool = False,
    thesis: str = "",
    facts: dict | None = None,
) -> int:
    return _add(
        store.MmBriefRow(
            run_id=1,
            kind=kind,
            day=PLAN_DAY,
            created_at=at,
            backend=backend,
            failed=failed,
            thesis=thesis,
            facts=facts or {},
        )
    )


def _item(brief_id: int, symbol: str, stance: str = "hold", lots: int = 1, **kw: object) -> None:
    kw.setdefault("created_at", EVENING)
    _add(
        store.MmPlanItemRow(
            brief_id=brief_id,
            day=PLAN_DAY,
            symbol=symbol,
            stance=stance,
            max_new_lots=lots,
            **kw,
        )
    )


def _plan() -> int:
    """A brief with a thesis that cites the brief's own ids, and three names' items."""
    brief_id = _brief(
        thesis="Support at NM4 holds (MK2, EV1)\nwhile BL1 and RP2 wait; PQ3 is open.",
        facts={"NM4": ["name.AAPL.support.1", "AAPL support $180.00", [180.0], True]},
    )
    _item(
        brief_id,
        "AAPL",
        "hold",
        3,
        until_event="EV2",
        reasons=["EV2", "NM5"],
        falsifier={"fact": "NM4", "direction": "below", "level": 180.0},
        note="NM5 matters",
    )
    _item(brief_id, "NVDA", "add", 0, until_day=date(2026, 12, 9), reasons=["MK1"])
    _item(brief_id, "MSFT", "no_adds", 7, reasons=["MK1"])
    return brief_id


def _run_id(held: bool, pct: int = 25) -> str:
    """The first synthetic scan id on the wanted side of the split."""
    for i in range(1000):
        rid = f"scan{i:08x}"
        if (int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16) % 100 < pct) is held:
            return rid
    raise AssertionError("no run id found")


# --------------------------------------------------------------------------- #
# The holdout
# --------------------------------------------------------------------------- #


def test_the_holdout_is_a_quarter_of_scans_by_run_id() -> None:
    ids = [f"{i:012x}" for i in range(4000)]
    held = [plan_context.holdout(i, 25) for i in ids]
    assert abs(sum(held) / len(held) - 0.25) <= 0.03
    assert held == [plan_context.holdout(i, 25) for i in ids]  # one id, one answer
    for rid in ids[:50]:  # R-D1's rule, spelled out
        want = int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16) % 100 < 25
        assert plan_context.holdout(rid, 25) is want
    assert not any(plan_context.holdout(i, 0) for i in ids[:200])
    assert all(plan_context.holdout(i, 100) for i in ids[:200])


# --------------------------------------------------------------------------- #
# The block
# --------------------------------------------------------------------------- #


def test_no_plan_reads_none_and_shows_nothing(caplog: pytest.LogCaptureFixture) -> None:
    """The shipped state: no mastermind.db. No block, no key, and no warning in the logs."""
    caplog.set_level(logging.WARNING)
    assert plan_context.build(["AAPL"], NOW, "r1") == PlanBlock("", None, None, "none")
    assert caplog.records == []


@pytest.mark.parametrize("kw", [{"backend": "ollama"}, {"failed": True}], ids=["ollama", "failed"])
def test_only_a_cli_plan_that_did_not_fail_is_a_plan(mm: Path, kw: dict) -> None:
    _item(_brief(**kw), "AAPL")
    assert plan_context.build(["AAPL"], NOW, "r1") == PlanBlock("", None, None, "none")


def test_another_days_plan_is_not_todays(mm: Path) -> None:
    _plan()
    later = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    assert plan_context.build(["AAPL"], later, "r1") == PlanBlock("", None, None, "none")


def test_the_block_is_labelled_llm_prose(mm: Path) -> None:
    brief_id = _plan()
    block = plan_context.build(["AAPL"], NOW, _run_id(held=False))
    assert (block.shown, block.brief_id, block.key) == (True, brief_id, f"shown:{brief_id}")
    assert block.text.splitlines()[0] == (
        "=== PLAN (written by a language model at 22:30Z; context for you, not a Python fact. "
        "Python applies none of it itself: only the cut you return can lower a size) ==="
    )
    # the thesis follows the header, on one line
    assert block.text.splitlines()[1].startswith("Support at ")


def test_the_plan_header_says_only_the_reviewers_cut_can_lower_a_size(mm: Path) -> None:
    """``cut`` ships at R1, so the review's own cut applies in paper with the plan in front of the
    reviewer: the header may not say the plan changes nothing (R-T1)."""
    _plan()
    header = plan_context.build(["AAPL"], NOW, _run_id(held=False)).text.splitlines()[0]
    assert "only the cut you return" in header
    assert "applies none of it today" not in header


def test_the_block_prints_no_id_of_the_briefs(mm: Path) -> None:
    """P1: the brief's EV# / NM# ids name other facts in the reviewer's prompt."""
    _plan()
    block = plan_context.build(["AAPL", "NVDA", "MSFT"], NOW, _run_id(held=False))
    assert IDS.findall(block.text) == []
    lines = block.text.splitlines()
    assert lines[2] == (
        "AAPL: hold, up to 3 new lots, until an event; falsifier name.AAPL.support.1 below 180.00"
    )
    assert lines[3] == "MSFT: no_adds, up to 0 new lots"  # Python reads no_adds as 0
    assert lines[4] == "NVDA: add, no cap on new lots, until 2026-12-09"
    assert "NM5 matters" not in block.text  # an item's note is not shown


def test_a_hold_is_shown_as_python_reads_it(mm: Path) -> None:
    brief_id = _brief()
    _item(brief_id, "AAPL", "hold", 500)
    block = plan_context.build(["AAPL"], NOW, _run_id(held=False))
    limit = get_config().mastermind.max_new_lots
    assert f"AAPL: hold, up to {limit} new lots" in block.text


def test_only_reviewed_names_are_listed(mm: Path) -> None:
    _plan()
    block = plan_context.build(["nvda"], NOW, _run_id(held=False))
    assert "NVDA:" in block.text
    assert "AAPL:" not in block.text and "MSFT:" not in block.text


def test_a_held_out_scan_gets_no_text(mm: Path) -> None:
    brief_id = _plan()
    block = plan_context.build(["AAPL"], NOW, _run_id(held=True))
    assert block == PlanBlock("", False, brief_id, f"held:{brief_id}")


def test_an_amendment_is_the_plans_newest_version(mm: Path) -> None:
    _plan()
    at = datetime(2026, 12, 2, 13, 50)
    amend = _brief(kind="amend", at=at)
    _item(amend, "AAPL", "no_adds", 0, created_at=at)
    block = plan_context.build(["AAPL"], NOW, _run_id(held=False))
    assert (block.brief_id, block.key) == (amend, f"shown:{amend}")
    assert "at 13:50Z" in block.text
    assert "AAPL: no_adds, up to 0 new lots" in block.text
    assert "falsifier" not in block.text  # the amendment's item carries none: the brief's is gone


def test_an_unreadable_plan_is_no_plan(mm: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plan()

    def boom(day: date) -> tuple[str, str | None]:
        raise RuntimeError("gone")

    monkeypatch.setattr(brief_view, "day_state", boom)
    assert plan_context.build(["AAPL"], NOW, "r1") == PlanBlock("", None, None, "none")


# --------------------------------------------------------------------------- #
# The prompt and the runner
# --------------------------------------------------------------------------- #

_BLOCK = PlanBlock("=== PLAN (test) ===\nAAPL: add, no cap on new lots", True, 7, "shown:7")


def test_the_plan_follows_the_fact_blocks_in_the_prompt() -> None:
    prompt = strategist.build_prompt(
        [_make_candidate()],
        _make_account(),
        fact_block="=== FACTS-HERE ===",
        plan_block=_BLOCK.text,
        dossier_block="=== NOTES-HERE ===",
    )
    assert (
        prompt.index("=== FACTS-HERE ===")
        < prompt.index("=== PLAN (test) ===")
        < prompt.index("=== NOTES-HERE ===")
    )
    without = strategist.build_prompt([_make_candidate()], _make_account(), plan_block=None)
    assert "=== PLAN" not in without
    assert without == strategist.build_prompt([_make_candidate()], _make_account(), plan_block="")


def test_the_prompt_version_is_a_new_window() -> None:
    assert strategist.PROMPT_VERSION == "2026-12-01.1"


def _cfg(*, backend: str = "cli") -> SimpleNamespace:
    return SimpleNamespace(
        backend=backend,
        enabled=True,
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
        facts=SimpleNamespace(enabled=False),
    )


def _call(backend: str, plan: PlanBlock | None, *, error: str | None = None):
    """``review_candidates_call`` with both reviewers faked; returns (call, cli kwargs, local
    kwargs)."""
    seen_cli: list[dict] = []
    seen_local: list[dict] = []

    def fake_cli(**kw):
        seen_cli.append(kw)
        return [], error

    def fake_local(**kw):
        seen_local.append(kw)
        return []

    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "_review_candidates_cli_outcome", side_effect=fake_cli),
        patch.object(ollama_runner, "review_candidates", side_effect=fake_local),
        patch.object(fact_context, "review_context", return_value=None),
        patch.object(runner, "load_value_block", return_value=None),
        patch.object(runner, "note_researched"),
    ):
        gc.return_value.claude = _cfg(backend=backend)
        call = runner.review_candidates_call([_make_candidate()], _make_account(), plan_block=plan)
    return call, seen_cli, seen_local


def test_the_cli_reviewer_gets_the_block_and_the_call_records_it() -> None:
    call, cli, local = _call("cli", _BLOCK)
    assert cli[0]["plan_block"] == _BLOCK.text and local == []
    assert (call.plan_shown, call.plan_brief_id) == (True, 7)


def test_a_held_out_call_records_not_shown() -> None:
    call, cli, _ = _call("cli", PlanBlock("", False, 7, "held:7"))
    assert not cli[0].get("plan_block")
    assert (call.plan_shown, call.plan_brief_id) == (False, 7)


def test_a_call_with_no_plan_records_neither() -> None:
    for plan in (None, plan_context.NO_PLAN):
        call, cli, _ = _call("cli", plan)
        assert not cli[0].get("plan_block")
        assert (call.plan_shown, call.plan_brief_id) == (None, None)


@pytest.mark.parametrize(
    ("backend", "error"), [("ollama", None), ("cli_then_ollama", "usage_limit")]
)
def test_ollama_gets_no_plan_block(backend: str, error: str | None) -> None:
    call, _, local = _call(backend, _BLOCK, error=error)
    assert len(local) == 1 and "plan_block" not in local[0]
    assert call.backend == "ollama"
    assert (call.plan_shown, call.plan_brief_id) == (False, 7)  # it saw none


def test_the_cli_path_puts_the_block_in_the_prompt() -> None:
    with (
        patch.object(runner, "get_config") as gc,
        patch.object(runner, "build_prompt", return_value="p") as built,
        patch.object(runner.subprocess, "run", side_effect=FileNotFoundError),
    ):
        gc.return_value.claude = _cfg()
        runner._review_candidates_cli_outcome(
            [_make_candidate()], _make_account(), plan_block=_BLOCK.text
        )
    assert built.call_args.kwargs["plan_block"] == _BLOCK.text


def test_the_outcome_row_records_shown_and_the_brief(db) -> None:  # noqa: ANN001
    shown = review_outcomes.record(
        review_call(plan_shown=True, plan_brief_id=7), kind="review", ref="r1"
    )
    none = review_outcomes.record(review_call(), kind="review", ref="r2")
    with db() as s:
        rows = {r.id: r for r in s.scalars(select(ReviewOutcomeRow))}
        assert (rows[shown].plan_shown, rows[shown].plan_brief_id) == (True, 7)
        assert (rows[none].plan_shown, rows[none].plan_brief_id) == (None, None)


def test_an_old_review_outcomes_table_gains_the_columns(db) -> None:  # noqa: ANN001
    import src.storage.db as dbmod

    engine = dbmod._engine
    assert engine is not None
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE review_outcomes DROP COLUMN plan_shown"))
        conn.execute(text("ALTER TABLE review_outcomes DROP COLUMN plan_brief_id"))
    dbmod.init_db()
    columns = {c["name"] for c in inspect(engine).get_columns("review_outcomes")}
    assert {"plan_shown", "plan_brief_id"} <= columns


# --------------------------------------------------------------------------- #
# The scan: the block, the reuse key, and no reuse across plans
# --------------------------------------------------------------------------- #


def test_a_new_plan_breaks_review_reuse() -> None:
    from src.orchestrator.scan import _candidates_review_hash
    from tests.test_scan_review_reuse import _candidate

    top = [_candidate()]
    one = _candidates_review_hash(top, 15.0, plan_version="shown:1")
    assert one != _candidates_review_hash(top, 15.0, plan_version="shown:2")
    assert one != _candidates_review_hash(top, 15.0, plan_version="held:1")
    assert one == _candidates_review_hash(top, 15.0, plan_version="shown:1")
    # no plan: the fingerprint is the one it was before the plan existed
    assert _candidates_review_hash(top, 15.0) == _candidates_review_hash(
        top, 15.0, plan_version="none"
    )


def _stub_plan_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocks: list[PlanBlock]):
    """The one-candidate scan pipeline with the plan block taken from *blocks* in turn; returns
    ``(scan module, the plan blocks each fresh review was given)``."""
    import src.orchestrator.scan as scanmod
    from tests.test_scan_review_reuse import _db_setup, _review, _stub_pipeline

    _db_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(get_config(), "universe", {"would_own": ["AAPL"], "sectors": {"AAPL": "t"}})
    _stub_pipeline(scanmod, monkeypatch, {"n": 0})
    seen_ids: list[str] = []

    def fake_build(names, now, run_id):
        assert list(names) == ["AAPL"]
        seen_ids.append(run_id)
        return blocks[len(seen_ids) - 1]

    monkeypatch.setattr(scanmod.plan_context, "build", fake_build)
    given: list[PlanBlock | None] = []

    def fake_call(*args, **kwargs):
        block = kwargs.get("plan_block")
        given.append(block)
        return review_call([_review()], plan_shown=block.shown, plan_brief_id=block.brief_id)

    monkeypatch.setattr(scanmod, "review_candidates_call", fake_call)
    return scanmod, given, seen_ids


async def test_the_scan_passes_the_block_and_records_it(tmp_path, monkeypatch) -> None:
    shown = PlanBlock("=== PLAN ===", True, 4, "shown:4")
    scanmod, given, ids = _stub_plan_scan(tmp_path, monkeypatch, [shown])
    result = await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1")
    assert ids == [result.run_id] and given == [shown]  # the scan's own id decides the split
    outcome = review_outcomes.for_run(result.run_id)
    assert outcome is not None and (outcome.plan_shown, outcome.plan_brief_id) == (True, 4)


async def test_the_same_plan_arm_is_still_reused(tmp_path, monkeypatch) -> None:
    held = PlanBlock("", False, 4, "held:4")
    scanmod, given, _ = _stub_plan_scan(tmp_path, monkeypatch, [held, held])
    for _ in range(2):
        await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True)
    assert given == [held]


async def test_a_reused_review_never_read_another_plan(tmp_path, monkeypatch) -> None:
    """Held out, then shown, then held out again: the third scan's fingerprint matches the first,
    but the newest stored review of the candidate is the shown one. It must not be handed on."""
    held = PlanBlock("", False, 4, "held:4")
    shown = PlanBlock("=== PLAN ===", True, 4, "shown:4")
    scanmod, given, _ = _stub_plan_scan(tmp_path, monkeypatch, [held, shown, held])
    for _ in range(3):
        result = await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True)
    assert given == [held, shown, held]
    assert result.reused_reviews is False


async def test_a_reused_review_keeps_its_plan_across_cycles(tmp_path, monkeypatch) -> None:
    """A reused review's new row carries the plan arm of the call that made it, so the cycle
    after next can still tell what it read."""
    held = PlanBlock("", False, 4, "held:4")
    scanmod, given, _ = _stub_plan_scan(tmp_path, monkeypatch, [held, held, held])
    for _ in range(3):
        result = await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True)
    assert given == [held] and result.reused_reviews is True
    with scanmod.session_scope() as s:
        keys = [r.plan_key for r in s.scalars(select(ClaudeReviewRow).order_by(ClaudeReviewRow.id))]
    assert keys == ["held:4"] * 3


def test_an_old_claude_reviews_table_gains_the_plan_key(db) -> None:  # noqa: ANN001
    import src.storage.db as dbmod

    engine = dbmod._engine
    assert engine is not None
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE claude_reviews DROP COLUMN plan_key"))
    dbmod.init_db()
    assert "plan_key" in {c["name"] for c in inspect(engine).get_columns("claude_reviews")}


async def test_without_a_plan_the_scan_reuses_as_before(tmp_path, monkeypatch) -> None:
    import src.orchestrator.scan as scanmod
    from tests.test_scan_review_reuse import _db_setup, _stub_pipeline

    _db_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(get_config(), "universe", {"would_own": ["AAPL"], "sectors": {"AAPL": "t"}})
    counter = {"n": 0}
    _stub_pipeline(scanmod, monkeypatch, counter)
    for _ in range(2):
        result = await scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True)
    assert counter["n"] == 1 and result.reused_reviews is True
