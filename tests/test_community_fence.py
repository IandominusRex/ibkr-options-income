"""The community fence: ``src/community/`` reports and does nothing else.

Nothing in the system imports it (only its own command). It imports a short list of neutral
modules and nothing of the trading path, storage, the notifier, the ledger or the broker; it reads
the trading database only ``mode=ro``; it cannot write a config file; and only its analyst reaches
the Claude CLI, with no local-model fallback."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "community"

_ALLOWED = {
    "src.common.config",
    "src.common.fact_types",
    "src.common.grounding",
    "src.common.logging",
    "src.common.market_hours",
    "src.common.value_universe",  # reads a committed list; imports only src.common.config
    "src.data.factory",
    "src.data.protocols",
    "src.analytics.black_scholes",  # pure maths; the analytics stores write to the trading DB
    "src.claude.cli",
}


def _imports(path: Path) -> set[str]:
    """Every module *path* imports: ``import a.b``, ``from a import b`` (both ``a`` and ``a.b``),
    relative imports and ``importlib.import_module("a.b")``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parts = path.relative_to(ROOT).with_suffix("").parts
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = ".".join([*parts[: -node.level], module]).strip(".")
            found.add(module)
            found |= {f"{module}.{a.name}" for a in node.names}
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "import_module"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            found.add(str(node.args[0].value))
    return found


def _modules() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


def test_only_its_own_command_imports_the_community_scan() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for folder in ("src", "scripts")
        for path in (ROOT / folder).rglob("*.py")
        if PACKAGE not in path.parents
        and path != ROOT / "scripts" / "run_community.py"
        and any(m == "src.community" or m.startswith("src.community.") for m in _imports(path))
    ]
    assert not offenders, f"src.community is imported by {offenders}"


def test_it_imports_only_the_neutral_modules() -> None:
    offenders = []
    for path in _modules():
        for module in _imports(path):
            if module.startswith(("ib_async", "ib_insync", "yfinance", "yaml")):
                offenders.append((path.name, module))
            if (
                not module.startswith("src")
                or module == "src"
                or module.startswith("src.community")
            ):
                continue
            # "from src.data.protocols import X" records the module and module.X
            if not any(module == a or module.startswith(f"{a}.") for a in _ALLOWED):
                offenders.append((path.name, module))
    assert not offenders, offenders


def test_importing_it_loads_no_trading_layer() -> None:
    code = (
        "import sys, src.community.runner\n"
        "bad = ('ib_async', 'src.ibkr', 'src.engine', 'src.execution', 'src.strategies',"
        " 'src.orchestrator', 'src.monitor', 'src.notify', 'src.ledger', 'src.storage',"
        " 'src.reporting', 'src.api', 'src.news', 'src.value', 'src.spreads', 'src.hedge',"
        " 'src.mastermind', 'src.regime')\n"
        "loaded = [m for m in sys.modules if m.startswith(bad)]\n"
        "claude = [m for m in sys.modules if m.startswith('src.claude.') and m != 'src.claude.cli']\n"
        "assert not loaded and not claude, (loaded, claude)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_trading_database_is_opened_read_only() -> None:
    connects = {
        path.name: line.strip()
        for path in _modules()
        for line in path.read_text(encoding="utf-8").splitlines()
        if "sqlite3.connect(" in line
    }
    assert set(connects) == {"book.py"} and "mode=ro" in connects["book.py"]


def test_it_cannot_write_the_universe_or_any_config() -> None:
    for path in _modules():
        text = path.read_text(encoding="utf-8")
        assert "CONFIG_DIR" not in text and "config_path(" not in text, path.name
        # \b: a file's open() and Path.open(), not a name that ends in "open"
        writes = [
            ln for ln in text.splitlines() if "write_text(" in ln or re.search(r"\bopen\(", ln)
        ]
        assert not writes or path.name == "store.py", (path.name, writes)


def test_only_the_analyst_reaches_claude_and_there_is_no_local_model() -> None:
    users = [p.name for p in _modules() if any(m.startswith("src.claude") for m in _imports(p))]
    assert users == ["analyst.py"]
    for path in _modules():
        assert "run_ollama" not in path.read_text(encoding="utf-8"), path.name


def test_the_api_reader_imports_only_config_and_the_standard_library() -> None:
    """The console's window on the run files (``src/api/community_files.py``) may not import the
    scan: it reads the files as plain JSON. Its imports are ``__future__``, the standard library and
    ``src.common.config``, and nothing else, so importing it loads none of the scan or the trading
    path."""
    reader = ROOT / "src" / "api" / "community_files.py"
    offenders = sorted(
        module
        for module in _imports(reader)
        if module != "src.common.config"
        and not module.startswith("src.common.config.")
        and module.split(".")[0] not in sys.stdlib_module_names
        and module != "__future__"
    )
    assert not offenders, offenders
    assert "src.common.config" in _imports(reader)


def test_the_api_reader_writes_nothing() -> None:
    text = (ROOT / "src" / "api" / "community_files.py").read_text(encoding="utf-8")
    assert not [
        ln
        for ln in text.splitlines()
        if "write_text(" in ln or "write_bytes(" in ln or re.search(r"\bopen\(", ln)
    ]
