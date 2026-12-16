"""Tests for scripts/start.py's service registration and CLI flag wiring.

Covers the two services the launcher supervises alongside the original
approval/monitor/EOD trio: the web API and the research worker (neither holds an
ib_async connection or clientId, so they're safe to add to the same supervised
subprocess pool — see CLAUDE.md's one-clientId-per-process invariant).
"""

from __future__ import annotations

import ast
import time
from pathlib import Path

import scripts.start as start
from tests.test_start_scheduler import _FakePopen


def test_an_eod_past_its_timeout_in_wall_clock_is_killed(monkeypatch):
    """Pre-open ruling R-T4: ``time.monotonic()`` stops while the Mac sleeps, so a run that
    straddled a sleep was never killed on time. The launcher hands the supervisor ``time.time()``."""
    monkeypatch.setattr(start, "STOP_GRACE_SECONDS", 0.01)
    hung = _FakePopen(alive_after_sigterm=True)
    started = time.time()
    result = start._supervise_eod(
        hung, eod_start_time=started, eod_timeout_minutes=60, now=started + 16 * 3600
    )
    assert result == (None, None)
    assert hung.terminated and hung.killed


def _enclosing_functions(tree: ast.AST, wanted: str) -> list[str]:
    """The innermost function of every call whose function reads as *wanted*."""
    found: list[str] = []

    def visit(node: ast.AST, inside: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            inside = node.name
        if isinstance(node, ast.Call) and ast.unparse(node.func) == wanted:
            found.append(inside)
        for child in ast.iter_child_nodes(node):
            visit(child, inside)

    visit(tree, "<module>")
    return found


def test_the_run_loop_clocks_the_child_deadlines_by_the_wall_clock():
    """Only the two seconds-long grace loops stay on the monotonic clock; the run loop passes
    ``time.time()`` to both ticks, which hold and compare nothing else."""
    source = Path(start.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    monotonic = _enclosing_functions(tree, "time.monotonic")
    assert sorted(set(monotonic)) == ["_kill_stale_processes", "_stop_all"]
    assert "now_monotonic" not in source
    ticks = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and ast.unparse(node.func) in ("_eod_tick", "_mastermind_tick")
    ]
    assert len(ticks) == 2
    for call in ticks:
        passed = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
        assert passed["now"] == "time.time()", ast.unparse(call.func)


def test_api_service_registered():
    assert start.SERVICES["api"]["module"] == "scripts.run_api"


def test_research_service_registered():
    assert start.SERVICES["research"]["module"] == "scripts.run_research_worker"


def test_all_services_active_by_default():
    parser = start._build_parser()
    args = parser.parse_args([])
    assert set(start._active_services(args)) == set(start.SERVICES)


def test_no_api_flag_excludes_only_api():
    parser = start._build_parser()
    args = parser.parse_args(["--no-api"])
    active = start._active_services(args)
    assert "api" not in active
    assert "research" in active
    assert "monitor" in active
    assert "approval" in active


def test_no_research_flag_excludes_only_research():
    parser = start._build_parser()
    args = parser.parse_args(["--no-research"])
    active = start._active_services(args)
    assert "research" not in active
    assert "api" in active


def test_spreads_service_is_supervised_and_can_be_skipped():
    assert start.SERVICES["spreads"]["module"] == "scripts.run_spreads"
    args = start._build_parser().parse_args(["--no-spreads"])
    active = start._active_services(args)
    assert "spreads" not in active and "approval" in active


def test_news_service_is_supervised_and_can_be_skipped():
    assert start.SERVICES["news"]["module"] == "scripts.run_news"
    args = start._build_parser().parse_args(["--no-news"])
    active = start._active_services(args)
    assert "news" not in active and "spreads" in active


def test_value_service_is_supervised_and_can_be_skipped():
    assert start.SERVICES["value"]["module"] == "scripts.run_value"
    assert start.SERVICES["value"]["log"].name == "value.log"
    args = start._build_parser().parse_args(["--no-value"])
    active = start._active_services(args)
    assert "value" not in active and "news" in active


def test_the_launcher_records_each_service_restart(monkeypatch):
    """Task 27 (audit A13-F04): the watchdog's crash-loop check reads what the launcher records."""
    from src.common import launcher_restarts

    start._note_restart("spreads")
    start._note_restart("spreads")
    start._note_restart("api")
    assert launcher_restarts.restarts_within(60) == {"spreads": 2, "api": 1}

    def boom(name):
        raise OSError("read-only")

    monkeypatch.setattr(launcher_restarts, "record_restart", boom)
    start._note_restart("spreads")  # never raises into the supervisor loop


def test_the_run_loop_notes_a_restart_after_starting_the_service():
    source = Path(start.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    main = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "main")
    calls = [ast.unparse(n.func) for n in ast.walk(main) if isinstance(n, ast.Call)]
    assert "_note_restart" in calls


def test_open_log_rotates_a_large_service_log(tmp_path):
    log = tmp_path / "approval.log"
    log.write_bytes(b"x" * (start.LOG_ROTATE_BYTES + 1))
    for n in range(1, start.LOG_KEEP + 1):  # an older set already there
        (tmp_path / f"approval.log.{n}").write_text(f"old{n}")
    fh = start._open_log(log)
    fh.close()
    assert log.stat().st_size == 0  # the new child starts a fresh file
    assert (tmp_path / "approval.log.1").stat().st_size == start.LOG_ROTATE_BYTES + 1
    assert (tmp_path / "approval.log.2").read_text() == "old1"
    assert (tmp_path / f"approval.log.{start.LOG_KEEP}").read_text() == f"old{start.LOG_KEEP - 1}"
    assert not (tmp_path / f"approval.log.{start.LOG_KEEP + 1}").exists()


def test_open_log_leaves_a_small_log_alone(tmp_path):
    log = tmp_path / "eod.log"
    log.write_text("hello\n")
    start._open_log(log).close()
    assert log.read_text() == "hello\n"
    assert not (tmp_path / "eod.log.1").exists()
