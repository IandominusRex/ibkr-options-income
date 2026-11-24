"""Mastermind B1's fence assertions (plan Global Constraints): what the fact layer may import and
who may import it. The file grows with the plan; each task appends its own."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_STDLIB_ONLY = {"__future__", "dataclasses", "datetime", "math", "collections.abc"}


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
        assert name in _STDLIB_ONLY, f"src/common/fact_types.py imports {name}"
