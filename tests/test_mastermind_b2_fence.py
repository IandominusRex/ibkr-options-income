"""Mastermind B2's fence (spec §12, hard lines 7-11; plan Global Constraints), in the style of
``tests/test_value_fence.py``: imports parsed with ``ast`` (``tests/test_spreads_fence.py``'s
parser, so ``from src import x``, relative imports and ``importlib`` count), writer checks for
the DB-mediated path an import check cannot see, and a ``sys.modules`` probe. The file grows
with the plan; each task appends its own."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import typing
from pathlib import Path

from tests.test_spreads_fence import _reaches, imported_modules

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
MASTERMIND = sorted((SRC / "mastermind").rglob("*.py"))

# What src/mastermind/ may never import (§12): the trading path, the other books, the hedge
# package, the notifier and the broker. From the reasoning layer only the CLI and the fact context.
FORBIDDEN_FOR_MASTERMIND = (
    "src.engine",
    "src.execution",
    "src.strategies",
    "src.orchestrator",
    "src.monitor",
    "src.notify",
    "src.spreads",
    "src.spreads_ai",
    "src.value",
    "src.value_ai",
    "src.hedge",
    "src.ledger",
    "src.api",
    "src.ibkr",
    "ib_async",
)
CLAUDE_ALLOWED = ("src.claude.cli", "src.claude.fact_context")
# Everything that runs in or beside the trading process, and the other books: none of it may
# import the Mastermind (it reads the plan only through src/common/plan_view.py).
# Discovered, not listed: a package added under src/ later is covered the day it appears.
NOT_MASTERMIND = tuple(
    sorted(
        p.name for p in SRC.iterdir() if p.is_dir() and p.name not in ("mastermind", "__pycache__")
    )
)
# Loaded transitively by the fact layer the brief reads (book_facts -> storage.stabilisation ->
# the P7 gate's pure rule): no order path, no gate on an order, no broker. Nothing else of the
# engine may load with the Mastermind.
TRANSITIVE_ALLOWED = {"src.engine", "src.engine.stabilisation"}
VIEWS = ("plan_view.py", "brief_view.py")


def test_the_mastermind_package_exists() -> None:
    assert (SRC / "mastermind" / "__init__.py").is_file()
    assert (SRC / "mastermind" / "store.py").is_file()


def test_mastermind_imports_no_trading_path_no_other_book_and_no_hedge() -> None:
    offenders = [
        f"{p.relative_to(ROOT)} -> {m}"
        for p in MASTERMIND
        for m in FORBIDDEN_FOR_MASTERMIND
        if _reaches(imported_modules(p), m)
    ]
    assert offenders == []


def test_mastermind_reaches_the_reasoning_layer_only_through_the_cli_and_the_fact_context() -> None:
    offenders = [
        f"{p.relative_to(ROOT)} -> {m}"
        for p in MASTERMIND
        for m in imported_modules(p)
        if _reaches({m}, "src.claude") and not any(_reaches({m}, ok) for ok in CLAUDE_ALLOWED)
    ]
    assert offenders == []


def test_mastermind_never_calls_ollama() -> None:
    """Hard line 7, D8: Ollama never writes a plan or a letter. No module names the local model."""
    for p in MASTERMIND:
        text = p.read_text(encoding="utf-8").lower()
        assert "run_ollama" not in text and "ollama_runner" not in text, p


def test_nothing_outside_the_mastermind_imports_it() -> None:
    offenders = [
        f"{p.relative_to(ROOT)}"
        for p in [
            *sorted(SRC.glob("*.py")),
            *(q for pkg in NOT_MASTERMIND for q in sorted((SRC / pkg).rglob("*.py"))),
        ]
        if _reaches(imported_modules(p), "src.mastermind")
    ]
    assert offenders == []


def test_the_hedge_package_and_the_mastermind_never_import_each_other() -> None:
    for p in sorted((SRC / "hedge").rglob("*.py")):
        assert not _reaches(imported_modules(p), "src.mastermind"), p
    for p in MASTERMIND:
        assert not _reaches(imported_modules(p), "src.hedge"), p


_ROW = re.compile(r"(?<!class )\bMm[A-Za-z]+Row\(")


def test_only_src_mastermind_constructs_mastermind_rows() -> None:
    """``data/mastermind.db`` has one writer package (a ``class`` statement is a definition)."""
    writers = {
        p.relative_to(ROOT).as_posix()
        for p in [*SRC.rglob("*.py"), *(ROOT / "scripts").rglob("*.py")]
        if (SRC / "mastermind") not in p.parents and _ROW.search(p.read_text(encoding="utf-8"))
    }
    assert writers == set(), writers


def test_the_views_are_read_only_plain_sql_and_import_only_config() -> None:
    for name in VIEWS:
        path = SRC / "common" / name
        text = path.read_text(encoding="utf-8")
        assert "mode=ro" in text, name
        mods = imported_modules(path)
        src_imports = {m for m in mods if m.startswith("src")}
        assert src_imports <= {"src.common.config", "src.common.config.get_config"}, src_imports
        assert not _reaches(mods, "sqlalchemy"), name
        for writer in ("INSERT", "UPDATE ", "DELETE", "session_scope", "commit("):
            assert writer not in text, (name, writer)


def test_plan_view_returns_only_clamped_ints_enums_and_letters() -> None:
    """§12: the trading path reads validated ints and enums for today's date, nothing else (no
    prose, no float, no reason). The return types are pinned; the values are pinned by
    tests/test_plan_view.py."""
    from src.common import plan_view

    hints = typing.get_type_hints(plan_view.PlanCap)
    assert hints == {"stance": str, "cap": int | None, "brief_id": int}
    assert typing.get_type_hints(plan_view.csp_caps)["return"] == dict[str, plan_view.PlanCap]
    assert typing.get_type_hints(plan_view.csp_cap)["return"] == plan_view.PlanCap | None
    assert typing.get_type_hints(plan_view.hp_letter)["return"] is str
    assert typing.get_type_hints(plan_view.amended_since)["return"] is bool
    assert typing.get_type_hints(plan_view.hp_amended_since)["return"] is bool
    assert typing.get_type_hints(plan_view.amend_budget_spent)["return"] is bool
    public = {n for n in vars(plan_view) if not n.startswith("_") and callable(vars(plan_view)[n])}
    assert {
        n for n in public if getattr(vars(plan_view)[n], "__module__", "") == plan_view.__name__
    } == {
        "PlanCap",
        "csp_caps",
        "csp_cap",
        "amended_since",
        "amend_budget_spent",
        "hp_amended_since",
        "hp_letter",
    }


def test_the_send_time_regate_rereads_plan_view() -> None:
    """The send-time pass in ``process_queued_orders`` calls ``_trim_to_plan``, which reads
    ``plan_view.csp_cap`` again (a plan built at 17:30 applies at 15:00 the next day)."""
    text = (SRC / "execution" / "approval.py").read_text(encoding="utf-8")
    trim = text[text.index("def _trim_to_plan(") : text.index("def _persist_gate_tags(")]
    assert "plan_view.csp_cap(" in trim
    body = text[text.index("async def process_queued_orders(") :]
    assert "_trim_to_plan(" in body


def test_claude_cuts_plan_input_ignores_a_non_cli_backend() -> None:
    from src.engine.regime_limits import claude_cut

    for backend in ("ollama", None, "", "CLI", "cli_then_ollama"):
        assert claude_cut(5, None, None, plan_cap=0, plan_backend=backend) == 5
    assert claude_cut(5, None, None, plan_cap=0, plan_backend="cli") == 0


def test_an_ollama_plan_never_yields_a_cap_or_an_hp_letter() -> None:
    """The view reads only ``backend = 'cli'`` rows; an Ollama row is no plan (hard line 7)."""
    text = (SRC / "common" / "plan_view.py").read_text(encoding="utf-8")
    assert text.count("b.backend = 'cli'") >= 2 and text.count("b.failed = 0") >= 2


def test_the_trading_path_never_names_brief_view() -> None:
    """R-B8: the trading path reads the plan only through ``plan_view``; ``brief_view`` is
    everyone else's window (a substring check, as B1's trading-path checks are)."""
    for pkg in ("engine", "execution", "strategies", "hedge"):
        for p in sorted((SRC / pkg).rglob("*.py")):
            assert "brief_view" not in p.read_text(encoding="utf-8"), p


def test_the_engine_and_execution_never_read_the_rungs_for_the_plan() -> None:
    """The plan input's rung travels as the frozen ``plan_input`` field: the executor side never
    names the rung store (B1's fence) nor the Mastermind's other view."""
    for pkg in ("engine", "execution", "strategies"):
        for p in sorted((SRC / pkg).rglob("*.py")):
            text = p.read_text(encoding="utf-8")
            assert "claude_rungs" not in text and "brief_view" not in text, p


def test_importing_the_mastermind_loads_no_wheel_layer_and_no_ib_async() -> None:
    code = (
        "import importlib, json, pkgutil, sys\n"
        "import src.mastermind as m\n"
        "for x in pkgutil.walk_packages(m.__path__, 'src.mastermind.'):\n"
        "    importlib.import_module(x.name)\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    env = {**os.environ, "IBKR_CONFIG_USE_EXAMPLES": "1"}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True
    )
    loaded = set(json.loads(out.stdout.strip().splitlines()[-1])) - TRANSITIVE_ALLOWED
    bad = [m for m in FORBIDDEN_FOR_MASTERMIND if _reaches(loaded, m)]
    assert bad == []
