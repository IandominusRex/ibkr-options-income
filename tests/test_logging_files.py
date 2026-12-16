"""One log file per process (audit A13-F01, R-14)."""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import src.common.logging as lg

ROOT = Path(__file__).resolve().parents[1]


def _reset(monkeypatch, tmp_path):
    monkeypatch.setattr(lg, "ROOT", tmp_path)
    monkeypatch.setattr(lg, "_CONFIGURED", False)
    monkeypatch.setattr(lg, "_CONFIGURED_PROCESS", None)
    monkeypatch.setattr(lg, "_under_test", lambda: False)
    saved = logging.getLogger().handlers[:]
    return saved


def _file_handlers():
    return [h for h in logging.getLogger().handlers if isinstance(h, logging.FileHandler)]


def test_each_process_writes_its_own_file(monkeypatch, tmp_path):
    saved = _reset(monkeypatch, tmp_path)
    try:
        lg.setup_logging("approval")
        names = [Path(h.baseFilename).name for h in _file_handlers()]
        assert names == ["system-approval.log"]
    finally:
        for h in _file_handlers():
            h.close()
        logging.getLogger().handlers[:] = saved


def test_a_process_that_names_itself_after_an_import_time_setup_moves_its_file(
    monkeypatch, tmp_path
):
    """Module-level get_logger() calls configure logging before main() runs: main's name wins."""
    saved = _reset(monkeypatch, tmp_path)
    try:
        lg.setup_logging()  # what an import-time get_logger() does
        assert [Path(h.baseFilename).name for h in _file_handlers()] == ["system.log"]
        lg.setup_logging("monitor")
        assert [Path(h.baseFilename).name for h in _file_handlers()] == ["system-monitor.log"]
        lg.setup_logging("monitor")  # idempotent
        assert len(_file_handlers()) == 1
    finally:
        for h in _file_handlers():
            h.close()
        logging.getLogger().handlers[:] = saved


def test_a_test_run_still_writes_only_test_log():
    assert lg._log_file_name("logs/system.log", "approval", True) == "logs/test.log"
    assert lg._log_file_name("logs/system.log", "approval", False) == "logs/system-approval.log"
    assert lg._log_file_name("logs/system.log", None, False) == "logs/system.log"


def test_every_service_main_passes_its_process_name():
    expected = {
        "scripts/run_api.py": "api",
        "scripts/run_monitor.py": "monitor",
        "scripts/run_news.py": "news",
        "scripts/run_research_worker.py": "research",
        "scripts/run_spreads.py": "spreads",
        "scripts/run_value.py": "value",
        "scripts/run_mastermind.py": "mastermind",
        "src/notify/approval_service.py": "approval",
        "src/orchestrator/eod_report.py": "eod",
        "src/community/runner.py": "community",
    }
    for rel, name in expected.items():
        tree = ast.parse((ROOT / rel).read_text())
        calls = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and getattr(n.func, "id", None) == "setup_logging"
            and n.args
            and isinstance(n.args[0], ast.Constant)
            and n.args[0].value == name
        ]
        assert calls, f"{rel} does not call setup_logging({name!r})"
