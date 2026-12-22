"""Week review Task 20 (MM-5): ``scripts/record_episodes.py`` records the named ET days."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import record_episodes as script


def test_the_script_records_the_named_days(db, capsys) -> None:  # noqa: ANN001
    counts = {date(2026, 12, 10): 7, date(2026, 12, 11): 4}
    with patch.object(script, "record_episodes", side_effect=lambda d: counts[d]) as record:
        code = script.main(["--day", "2026-12-11", "--day", "2026-12-10", "--day", "2026-12-11"])

    assert code == 0
    # each named day once, oldest first
    assert [c.args[0] for c in record.call_args_list] == [date(2026, 12, 10), date(2026, 12, 11)]
    out = capsys.readouterr().out
    assert "2026-12-10: 7 episode(s) written" in out
    assert "2026-12-11: 4 episode(s) written" in out
    assert "total: 11" in out


def test_the_script_needs_a_day_and_a_valid_one(capsys) -> None:
    with pytest.raises(SystemExit):
        script.main([])
    with pytest.raises(SystemExit):
        script.main(["--day", "not-a-date"])


def test_the_script_holds_no_connection_and_no_notifier() -> None:
    """No IBKR, no Telegram, no entrypoint: the script imports none of them."""
    tree = ast.parse(Path(script.__file__).read_text(encoding="utf-8"))
    imported = {
        n.module if isinstance(n, ast.ImportFrom) else a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.Import | ast.ImportFrom)
        for a in (n.names if isinstance(n, ast.Import) else [n])
        if (n.module if isinstance(n, ast.ImportFrom) else a.name)
    }
    for name in sorted(imported):
        assert not name.startswith(
            ("ib_async", "src.ibkr", "src.notify", "telegram", "scripts.")
        ), name
