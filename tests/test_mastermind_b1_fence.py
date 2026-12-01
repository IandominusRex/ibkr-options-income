"""Mastermind B1's fence assertions (plan Global Constraints): what the fact layer may import and
who may import it. The file grows with the plan; each task appends its own."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_STDLIB_ONLY = {"__future__", "dataclasses", "datetime", "math", "collections.abc", "zoneinfo"}
# R-D2a: the daily limit counts trading days, so fact_types reads the calendar module, which is
# itself standard library only (asserted below).
_ALLOWED_OWN = {"src.common.market_hours"}
_MARKET_HOURS_STDLIB = {"__future__", "datetime", "functools", "zoneinfo"}


def _imports(path: Path) -> list[str]:
    """Every module name an ``import`` or ``from ... import`` in *path* names (``ast`` walk, so a
    docstring or a comment never counts and a relative import is caught)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: a relative import"
            names.append(node.module or "")
    return names


def test_fact_types_imports_only_the_standard_library() -> None:
    names = _imports(ROOT / "src" / "common" / "fact_types.py")
    assert names, "fact_types.py should import something"
    for name in names:
        assert name in _STDLIB_ONLY | _ALLOWED_OWN, f"src/common/fact_types.py imports {name}"


def test_the_calendar_fact_types_reads_is_standard_library_only() -> None:
    for name in _imports(ROOT / "src" / "common" / "market_hours.py"):
        assert name in _MARKET_HOURS_STDLIB, f"src/common/market_hours.py imports {name}"


_FACT_LAYER_FILES = (
    "src/reporting/book_facts.py",
    "src/reporting/run_record.py",
    "src/reporting/event_facts.py",  # Section C
    "src/reporting/name_facts.py",  # Section C
    "src/reporting/track_record.py",  # Section D
    "src/analytics/market_state.py",  # Section C
)


def test_the_fact_layer_never_imports_the_reasoning_layer() -> None:
    """Task 7 and after: the facts are built by deterministic code that knows nothing of Claude.
    A file that does not exist yet (a later section's) is skipped; the two that exist must."""
    present = [ROOT / rel for rel in _FACT_LAYER_FILES if (ROOT / rel).exists()]
    assert {p.name for p in present} >= {"book_facts.py", "run_record.py"}
    for path in present:
        assert "src.claude" not in path.read_text(encoding="utf-8"), f"{path} names src.claude"


def test_the_trading_path_never_imports_the_fact_layer() -> None:
    """The engine, the executors and the strategies read no fact block: a fact is shown to Claude,
    never to a gate. A plain substring check, so a docstring cannot smuggle an import either."""
    needles = (
        "book_facts",
        "event_facts",
        "name_facts",
        "track_record",
        "market_state",
        "fact_types",
        "review_outcomes",  # Task 16: the review records are for measurement, never a gate
        "roll_reviews",
        "x1_proposals",  # Task 17
    )
    for pkg in ("engine", "execution", "strategies"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in needles:
                assert needle not in text, f"{path} names {needle}"


def test_the_trading_path_only_writes_the_review_records() -> None:
    """The scan and the monitor record what a review call did and never read that record back: no
    order, size or review reuse may depend on the measurement (CLAUDE.md, the B1 fence). The
    substring test above covers the engine; this one covers the processes that call the store."""
    for pkg in ("orchestrator", "monitor", "notify"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "ReviewOutcomeRow" not in text, f"{path} names the review record's row"
            assert "src.storage.review_outcomes" not in _imports(path), f"{path} imports a reader"
            used = set(re.findall(r"review_outcomes\.([a-z_]+)", text))
            assert used <= {"record"}, f"{path} reads the review record: {used - {'record'}}"


_GROUNDING_ALLOWED = {
    "__future__",
    "re",
    "collections.abc",
    "dataclasses",
    "src.common.fact_types",
}


def test_shared_grounding_imports_only_the_standard_library_and_fact_types() -> None:
    names = _imports(ROOT / "src" / "common" / "grounding.py")
    assert names, "grounding.py should import something"
    for name in names:
        assert name in _GROUNDING_ALLOWED, f"src/common/grounding.py imports {name}"


def test_the_retired_book_block_is_gone_and_the_fact_context_replaces_it() -> None:
    """Task 15 (R-B4): ``YOUR BOOK`` retired into the BOOK fact block; nothing names the module."""
    assert not (ROOT / "src" / "claude" / "book_context.py").exists()
    assert (ROOT / "src" / "claude" / "fact_context.py").is_file()
    for path in list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py")):
        assert "claude.book_context" not in path.read_text(encoding="utf-8"), path


def test_only_the_runner_and_the_prompt_tests_import_the_fact_context() -> None:
    """The fact context reaches prompts through the runner and, since B2, the Mastermind's brief
    context; no other module of the trading, news, spreads or value packages imports it (the
    engine side is in test_eval_skills)."""
    importers = [
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "src").rglob("*.py")
        if any(n == "src.claude.fact_context" or n.endswith(".fact_context") for n in _imports(p))
        or "from src.claude import fact_context" in p.read_text(encoding="utf-8")
        or ", fact_context" in p.read_text(encoding="utf-8")
    ]
    assert set(importers) <= {"src/claude/runner.py", "src/mastermind/context.py"}, importers


def test_only_the_episode_recorder_writes_episode_rows() -> None:
    """Task 20: ``decision_episodes`` has one writer, ``src/claude/eval/episodes.py`` (a class
    statement in ``models.py`` is the table's definition, not a write)."""
    pattern = re.compile(r"(?<!class )DecisionEpisodeRow\(")
    writers = {
        p.relative_to(ROOT).as_posix()
        for p in list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
        if pattern.search(p.read_text(encoding="utf-8"))
    }
    assert writers == {"src/claude/eval/episodes.py"}, writers


def test_the_trading_path_never_names_the_episode_record() -> None:
    """The measurement is read by a human: no gate, size or order reads a decision episode."""
    for pkg in ("engine", "execution", "strategies"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in ("DecisionEpisodeRow", "decision_episodes", "episode_stats"):
                assert needle not in text, f"{path} names {needle}"


_EPISODE_STATS_ALLOWED = {
    "__future__",
    "random",
    "collections",
    "collections.abc",
    "dataclasses",
    "datetime",
    "typing",
}


def test_the_episode_statistics_are_pure() -> None:
    """Task 19: plain episodes in, numbers out; the module imports no storage, no engine."""
    names = _imports(ROOT / "src" / "claude" / "eval" / "episode_stats.py")
    assert names
    for name in names:
        assert name in _EPISODE_STATS_ALLOWED, f"episode_stats.py imports {name}"


# --------------------------------------------------------------------------- #
# Section G (Tasks 23-24): Claude's rungs
# --------------------------------------------------------------------------- #

_RUNG_MODULE = "src/storage/claude_rungs.py"


def test_only_the_rung_module_writes_rung_keys() -> None:
    """R-G4: the ``system_settings`` keys that hold a lever's rung and its signed evidence are
    named by one module; nothing else under ``src/`` or ``scripts/`` can set or read them."""
    offenders = [
        p.relative_to(ROOT).as_posix()
        for p in list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
        if p.relative_to(ROOT).as_posix() != _RUNG_MODULE
        and any(
            needle in p.read_text(encoding="utf-8")
            for needle in ("claude_rung:", "claude_rung_evidence:")
        )
    ]
    assert offenders == [], offenders
    assert (ROOT / _RUNG_MODULE).is_file()


def test_the_engine_never_imports_the_rungs() -> None:
    """The engine reads a rung only as a plain bool the sender passes into ``cut_applies``."""
    for pkg in ("engine", "execution", "strategies"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            assert "claude_rungs" not in path.read_text(encoding="utf-8"), path


def test_the_prereg_versions_agree() -> None:
    from src.claude.eval import episode_report, episodes
    from src.storage import claude_rungs

    assert claude_rungs.PREREG_VERSION == episode_report.PREREG_VERSION == "b1-v1"
    assert (ROOT / "docs" / "runs" / "run-2" / "preregistration-mastermind-b1.md").is_file()
    # Mastermind B2: the plan input's record has its own pre-registration
    assert episodes.PREREG_B2 == claude_rungs.LEVERS["plan_cap"].prereg == "b2-v1"
    assert episode_report.PREREG_BY_LEVER["plan_cap"] == episodes.PREREG_B2
    assert (ROOT / "docs" / "runs" / "run-2" / "preregistration-mastermind-b2.md").is_file()


def test_the_rung_module_is_on_the_regime_fence_list() -> None:
    from tests.test_regime_fence import DETERMINISTIC

    assert ROOT / _RUNG_MODULE in DETERMINISTIC


# --------------------------------------------------------------------------- #
# Section H (Tasks 25-26): the blinded claim audit
# --------------------------------------------------------------------------- #


def test_only_the_claim_audit_module_writes_the_audit_rows() -> None:
    """R-H1: ``claim_audit_samples`` and ``claim_audit_items`` have one writer,
    ``src/storage/claim_audits.py`` (a class statement in ``models.py`` is the definition)."""
    pattern = re.compile(r"(?<!class )(ClaimAuditSampleRow|ClaimAuditItemRow)\(")
    writers = {
        p.relative_to(ROOT).as_posix()
        for p in list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
        if pattern.search(p.read_text(encoding="utf-8"))
    }
    assert writers == {"src/storage/claim_audits.py"}, writers


def test_the_trading_path_never_names_the_claim_audit() -> None:
    """R-H2: the audit never feeds a gate in code; B2's four passing weeks are read by a human."""
    for pkg in ("engine", "execution", "strategies"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in ("claim_audit", "ClaimAudit"):
                assert needle not in text, f"{path} names {needle}"
