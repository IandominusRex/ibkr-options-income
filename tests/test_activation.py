"""Run 2 foundations Task 17: the activation ledger and the process start records (P3 c, e; R-D3)."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.storage import activation as act
from src.storage import process_starts as ps

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 11, 19)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _ledger(tmp_path: Path, *items: str) -> Path:
    path = tmp_path / "ledger.yaml"
    path.write_text("items:\n" + "".join(f"  - {i}\n" for i in items), encoding="utf-8")
    return path


def _one(tmp_path: Path, detector: str, *, target: str = "2026-12-31", process: str = "none"):
    path = _ledger(
        tmp_path,
        f'{{id: x, title: "X", target_date: {target}, detector: "{detector}", process: {process}}}',
    )
    return act.evaluate(TODAY, repo=tmp_path, ledger_path=path)[0]


# --------------------------------------------------------------------------- the committed file


def test_the_committed_ledger_loads_and_every_detector_is_known() -> None:
    items = act.load_ledger()
    assert len(items) == 10
    kinds = {i["detector"].partition(":")[0] for i in items}
    assert kinds <= {
        "switch_on", "glide_record", "first_reason", "canary_clean_streak", "mandate_days",
        "stabilisation_days", "repair_answered", "manual",
    }  # fmt: skip
    assert {i["process"] for i in items} == {"approval_service", "eod", "none"}
    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids)) and "first_s10_reject" in ids


# --------------------------------------------------------------------------- the detectors


def test_switch_on_reads_the_switch_and_slow_breaker_any_threshold(tmp_path) -> None:
    from src.storage.envelope_switches import set_switch

    assert _one(tmp_path, "switch_on:envelope_enforce").status == "pending"
    set_switch("envelope_enforce", "on", source="cli")
    item = _one(tmp_path, "switch_on:envelope_enforce")
    assert item.status == "present" and item.detail == "envelope_enforce=on"
    assert _one(tmp_path, "switch_on:slow_breaker").status == "pending"
    set_switch("slow_breaker", "15", source="cli")
    assert _one(tmp_path, "switch_on:slow_breaker").status == "present"


def test_glide_record_detector(tmp_path) -> None:
    from src.storage.envelope_state import GLIDE_KEY, GlideRecord, _dump
    from src.storage.system_settings import set_setting

    assert _one(tmp_path, "glide_record").status == "pending"
    set_setting(GLIDE_KEY, _dump(GlideRecord(date(2026, 11, 18), 15.0, 1.25, 13, 15.0, 1.25)))
    item = _one(tmp_path, "glide_record")
    assert item.status == "present" and "2026-11-18" in item.detail


def test_first_reason_reads_the_daily_rollup_and_the_live_rows(tmp_path) -> None:
    from src.storage.db import session_scope
    from src.storage.models import RiskVerdictDailyRow, RiskVerdictRow

    detector = "first_reason:shock_budget|s20_budget"
    assert _one(tmp_path, detector).status == "pending"
    with session_scope() as s:
        s.add(
            RiskVerdictDailyRow(day=date(2026, 11, 17), stage="gate", reason="stacking_block", n=3)
        )
    assert _one(tmp_path, detector).status == "pending"  # another reason is not this signal
    with session_scope() as s:
        s.add(RiskVerdictDailyRow(day=date(2026, 11, 18), stage="gate", reason="s20_budget", n=1))
    assert _one(tmp_path, detector).status == "present"
    # a reason only in a row not yet rolled up
    with session_scope() as s:
        s.query(RiskVerdictDailyRow).delete()
        s.add(
            RiskVerdictRow(
                candidate_id="c1", verdict="reject", stage="gate", reasons=["shock_budget"],
                created_at=datetime(2026, 11, 19, 15, 0),
            )
        )  # fmt: skip
    assert _one(tmp_path, detector).status == "present"
    assert _one(tmp_path, "first_reason:stacking_underwater_halve").status == "pending"


def test_canary_clean_streak_counts_the_trailing_passes(tmp_path) -> None:
    from src.engine.canaries import CanaryResult
    from src.storage.stabilisation import save_canary_day

    ok = [CanaryResult("s10", "pass", ("a",), ("a",))]
    bad = [CanaryResult("s10", "fail", ("a",), ())]
    for d in range(1, 11):
        save_canary_day(date(2026, 11, d), ok)
    assert _one(tmp_path, "canary_clean_streak:10").status == "present"
    save_canary_day(date(2026, 11, 11), bad)
    item = _one(tmp_path, "canary_clean_streak:10")
    assert item.status == "pending" and item.detail.startswith("0 clean")
    save_canary_day(date(2026, 11, 12), ok)
    assert "1 clean" in _one(tmp_path, "canary_clean_streak:10").detail


def test_mandate_and_stabilisation_day_counts_are_run_scoped(tmp_path) -> None:
    from src.common.scoreboard_types import MandateState
    from src.storage.db import session_scope
    from src.storage.models import StabilisationDayRow
    from src.storage.run_boundary import mark_boundary
    from src.storage.stabilisation import save_mandate_day

    state = MandateState("in", None, None, None, 0.5, 0.4)
    for d in range(1, 6):  # five sessions before the boundary
        save_mandate_day(date(2026, 11, d), state)
    mark_boundary(2, datetime(2026, 11, 10, 13, 0, tzinfo=UTC), 588_867.0)
    for d in range(10, 20):
        save_mandate_day(date(2026, 11, d), state)
        with session_scope() as s:
            s.add(StabilisationDayRow(day=date(2026, 11, d), open=False, reasons=[], inputs={}))
    assert _one(tmp_path, "mandate_days:10").status == "present"
    assert _one(tmp_path, "mandate_days:11").status == "pending"
    assert _one(tmp_path, "stabilisation_days:10").status == "present"
    assert _one(tmp_path, "stabilisation_days:11").status == "pending"


def test_repair_answered_needs_a_human_decision(tmp_path) -> None:
    from src.storage.db import session_scope
    from src.storage.models import RepairProposalRow

    def row(status: str, by: str | None) -> RepairProposalRow:
        return RepairProposalRow(
            day=TODAY, kind="trim", symbol="HIMS", s10_before=20.0, s10_after=18.0, uew_before=1.4,
            uew_after=1.3, payload={}, status=status, decided_by=by,
        )  # fmt: skip

    with session_scope() as s:
        s.add(row("pending", None))
    assert _one(tmp_path, "repair_answered").status == "pending"
    with session_scope() as s:
        r = s.query(RepairProposalRow).one()
        r.status, r.decided_by = "sent", "system"
    assert _one(tmp_path, "repair_answered").status == "pending"
    with session_scope() as s:
        s.query(RepairProposalRow).one().decided_by = "telegram"
    assert _one(tmp_path, "repair_answered").status == "present"


def test_a_manual_item_is_present_only_once_marked(tmp_path) -> None:
    path = _ledger(
        tmp_path,
        '{id: cal, title: "Calibration", target_date: 2026-12-05, detector: manual, process: none}',
        '{id: other, title: "Other", target_date: 2026-12-05, detector: glide_record, process: none}',
    )
    assert act.evaluate(TODAY, ledger_path=path)[0].status == "pending"
    act.mark_manual("cal", "ruled 2026-11-20", ledger_path=path)
    item = act.evaluate(TODAY, ledger_path=path)[0]
    assert item.status == "present" and item.detail == "ruled 2026-11-20" and item.first_seen
    with pytest.raises(ValueError):
        act.mark_manual("other", "x", ledger_path=path)  # not a manual item
    with pytest.raises(ValueError):
        act.mark_manual("nope", "x", ledger_path=path)


def test_an_unknown_detector_or_an_unreadable_one_reads_unknown(tmp_path, monkeypatch) -> None:
    assert _one(tmp_path, "made_up:1").status == "unknown"
    monkeypatch.setattr(
        "src.storage.envelope_state.load_glide", lambda: (_ for _ in ()).throw(RuntimeError("db"))
    )
    item = _one(tmp_path, "glide_record")
    assert item.status == "unknown" and item.detail == "detector failed: RuntimeError"


# --------------------------------------------------------------------------- status and dates


def test_a_present_signal_keeps_its_first_seen_date(tmp_path) -> None:
    from src.storage.envelope_switches import set_switch

    set_switch("envelope_enforce", "on", source="cli")
    path = _ledger(
        tmp_path,
        '{id: e, title: "E", target_date: 2026-11-21, detector: "switch_on:envelope_enforce", process: none}',
    )
    first = act.evaluate(date(2026, 11, 19), ledger_path=path)[0]
    later = act.evaluate(date(2026, 11, 25), ledger_path=path)[0]
    assert first.first_seen == later.first_seen == date(2026, 11, 19)
    set_switch("envelope_enforce", "record", source="cli")
    gone = act.evaluate(date(2026, 11, 26), ledger_path=path)[0]
    assert gone.status == "overdue" and gone.first_seen == date(2026, 11, 19)


def test_past_the_target_and_absent_is_overdue(tmp_path) -> None:
    assert _one(tmp_path, "glide_record", target="2026-11-19").status == "pending"  # the day itself
    assert _one(tmp_path, "glide_record", target="2026-11-18").status == "overdue"


def test_the_summary_line(tmp_path) -> None:
    def item(i: str, status: str, process: str = "none") -> act.ActivationItem:
        return act.ActivationItem(i, i, TODAY, status, None, "", process)  # type: ignore[arg-type]

    items = [
        item("a", "present"), item("b", "present"), item("c", "overdue"),
        item("d", "blocked_stale", "approval_service"), item("e", "blocked_stale", "approval_service"),
        item("f", "pending"),
    ]  # fmt: skip
    assert act.summary_line(items) == (
        "Activation: 2/6 present · overdue: c · stale: approval_service"
    )
    assert act.summary_line([item("a", "present")]) == "Activation: 1/1 present"
    assert act.summary_line([item("a", "unknown"), item("b", "present")]).endswith("unknown: 1")


# --------------------------------------------------------------------------- stale processes


def _git(repo: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(repo),
    }  # fmt: skip
    out = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True, env=env
    )
    return out.stdout.strip()


@pytest.fixture()
def repo(tmp_path) -> Path:
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    (r / "docs").mkdir()
    _git(r, "init", "-q")
    (r / "src" / "a.py").write_text("x = 1\n")
    (r / "docs" / "n.md").write_text("a\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "one")
    return r


def _record(name: str, head: str | None) -> None:
    from src.storage.system_settings import set_setting

    set_setting(
        f"process_start:{name}",
        json.dumps({"pid": 1, "started_at": "2026-11-19T00:00:00+00:00", "head": head}),
    )


def _ledger_for(tmp_path: Path) -> Path:
    return _ledger(
        tmp_path,
        '{id: g, title: "G", target_date: 2026-12-31, detector: glide_record, process: approval_service}',
        '{id: c, title: "C", target_date: 2026-12-31, detector: "mandate_days:1", process: eod}',
    )


def test_a_stale_process_blocks_its_items(tmp_path, repo) -> None:
    from src.common.scoreboard_types import MandateState
    from src.storage.stabilisation import save_mandate_day

    first = _git(repo, "rev-parse", "HEAD")
    (repo / "src" / "a.py").write_text("x = 2\n")
    _git(repo, "commit", "-q", "-am", "two")
    save_mandate_day(
        TODAY, MandateState("in", None, None, None, 0.5, 0.4)
    )  # the eod signal is present
    _record("approval_service", first)  # started before the src change
    _record("eod", _git(repo, "rev-parse", "HEAD"))  # started on HEAD
    items = {i.id: i for i in act.evaluate(TODAY, repo=repo, ledger_path=_ledger_for(tmp_path))}
    assert items["g"].status == "blocked_stale" and items["g"].process == "approval_service"
    assert items["c"].status == "present"  # a fresh process's signal counts


def test_a_docs_only_change_does_not_make_a_process_stale(tmp_path, repo) -> None:
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "docs" / "n.md").write_text("b\n")
    _git(repo, "commit", "-q", "-am", "docs")
    _record("approval_service", first)
    _record("eod", first)
    items = act.evaluate(TODAY, repo=repo, ledger_path=_ledger_for(tmp_path))
    assert {i.status for i in items} == {"pending"}  # fresh, signal not seen yet


def test_a_changed_example_config_makes_a_process_stale(tmp_path, repo) -> None:
    (repo / "config" / "examples").mkdir(parents=True)
    (repo / "config" / "examples" / "x.yaml").write_text("a: 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "cfg")
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "config" / "examples" / "x.yaml").write_text("a: 2\n")
    _git(repo, "commit", "-q", "-am", "cfg2")
    _record("approval_service", first)
    _record("eod", first)
    assert {
        i.status for i in act.evaluate(TODAY, repo=repo, ledger_path=_ledger_for(tmp_path))
    } == {"blocked_stale"}


def test_no_git_or_no_start_record_reads_unknown_never_present(tmp_path, repo) -> None:
    from src.common.scoreboard_types import MandateState
    from src.storage.stabilisation import save_mandate_day

    save_mandate_day(TODAY, MandateState("in", None, None, None, 0.5, 0.4))
    ledger = _ledger_for(tmp_path)
    items = act.evaluate(TODAY, repo=repo, ledger_path=ledger)  # no process ever recorded
    assert {i.status for i in items} == {"unknown"} and "never recorded" in items[0].detail
    head = _git(repo, "rev-parse", "HEAD")
    _record("approval_service", head)
    _record("eod", head)
    elsewhere = tmp_path / "not_a_repo"
    elsewhere.mkdir()
    items = act.evaluate(TODAY, repo=elsewhere, ledger_path=ledger)  # git cannot compare
    assert {i.status for i in items} == {"unknown"}
    _record("approval_service", None)  # a start with no head recorded
    _record("eod", None)
    assert {i.status for i in act.evaluate(TODAY, repo=repo, ledger_path=ledger)} == {"unknown"}
    assert not any(i.status == "present" for i in items)


# --------------------------------------------------------------------------- the start records


def test_record_process_start_writes_pid_time_and_head(monkeypatch) -> None:
    monkeypatch.setattr(ps, "git_head", lambda repo=None: "abc123")
    ps.record_process_start("approval_service")
    rec = ps.read_process_start("approval_service")
    assert rec is not None and rec["head"] == "abc123" and isinstance(rec["pid"], int)
    assert datetime.fromisoformat(rec["started_at"]).tzinfo is not None
    assert ps.read_process_start("never_started") is None


def test_record_process_start_never_raises(monkeypatch) -> None:
    def boom(*a, **k):
        raise RuntimeError("db is down")

    monkeypatch.setattr(ps, "set_setting", boom)
    ps.record_process_start("x")  # logged, not raised

    def no_git(*a, **k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(ps.subprocess, "run", no_git)
    assert ps.git_head() is None
    monkeypatch.setattr(ps, "set_setting", lambda *a, **k: None)
    ps.record_process_start("y")  # no git: the head is None, still not raised


def test_git_head_of_a_real_repository(repo) -> None:
    assert ps.git_head(repo) == _git(repo, "rev-parse", "HEAD")
    assert ps.git_head(repo.parent / "nowhere") is None


# --------------------------------------------------------------------------- the entrypoints

DAEMON_LABELS = {
    "run_api.py": "web_api",
    "run_approval_service.py": "approval_service",
    "run_eod.py": "eod",
    "run_monitor.py": "intraday_monitor",
    "run_news.py": "news_service",
    "run_research_worker.py": "research_worker",
    "run_spreads.py": "spreads_service",
    "run_value.py": "value_service",
}


# Not daemons, so they record nothing: ``run_boundary.py`` is a plain CLI (R-1a), and
# ``run_mastermind.py`` (Mastermind B2) is a one-shot that loads current code on every run and
# writes only ``data/mastermind.db`` (its rulings R-A3, R-C1): no start record in the trading DB.
# ``run_community.py`` (the weekly community scan) is a one-shot that never writes the trading DB.
NOT_DAEMONS = {"run_boundary.py", "run_mastermind.py", "run_community.py"}


def test_every_run_script_records_its_start() -> None:
    """A text check: the entrypoints are never imported (they start services). The ones that are
    not daemons (``NOT_DAEMONS``) record nothing."""
    scripts = sorted((ROOT / "scripts").glob("run_*.py"))
    assert {p.name for p in scripts} == set(DAEMON_LABELS) | NOT_DAEMONS
    for p in scripts:
        text = p.read_text(encoding="utf-8")
        if p.name in NOT_DAEMONS:
            assert "record_process_start(" not in text
            continue
        assert f'record_process_start("{DAEMON_LABELS[p.name]}")' in text, p.name


def test_the_labels_match_the_launcher() -> None:
    import re

    start = (ROOT / "scripts" / "start.py").read_text(encoding="utf-8")
    launched = dict(re.findall(r'"label": "(\w+)",\s+"module": "scripts\.(run_\w+)"', start))
    for label, module in launched.items():
        assert DAEMON_LABELS[f"{module}.py"] == label


def test_the_run_scripts_still_compile() -> None:
    import py_compile

    for p in sorted((ROOT / "scripts").glob("run_*.py")):
        py_compile.compile(str(p), doraise=True)


def test_every_ledger_process_is_a_recorded_name() -> None:
    names = set(DAEMON_LABELS.values())
    for item in act.load_ledger():
        assert item["process"] in names | {"none"}, item["id"]


# --------------------------------------------------------------------------- the EOD line


def test_the_eod_activation_line_is_best_effort(monkeypatch) -> None:
    from src.orchestrator import eod_report as eod

    items = [act.ActivationItem("a", "A", TODAY, "present", TODAY, "", "eod")]
    monkeypatch.setattr(act, "evaluate", lambda today, **k: items)
    assert eod._activation_line(TODAY) == "Activation: 1/1 present"

    def boom(*a, **k):
        raise RuntimeError("no ledger")

    monkeypatch.setattr(act, "evaluate", boom)
    assert eod._activation_line(TODAY) is None


def test_the_eod_message_carries_the_gate_lines() -> None:
    from src.notify.formatters import format_eod_summary
    from tests.test_eod import _make_eod_summary as _summary

    text = format_eod_summary(
        _summary(), None, gate_lines=["P7 gate: shut (x_y)", "Activation: 1/10 present"]
    )
    assert "P7 gate: shut \\(x\\_y\\)" in text and "Activation: 1/10 present" in text
    assert "Activation" not in format_eod_summary(_summary(), None)


# --------------------------------------------------------------------------- the CLI


def test_the_cli_shows_and_marks(tmp_path, monkeypatch, capsys) -> None:
    from scripts import activation as cli

    due = date.today() + timedelta(days=30)  # the CLI reads the real clock: a fixed date expires
    path = _ledger(
        tmp_path,
        f'{{id: cal, title: "Calibration", target_date: {due}, detector: manual, process: none}}',
    )
    monkeypatch.setattr(act, "LEDGER_PATH", path)
    assert cli.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "cal" in out and "pending" in out and out.strip().endswith("Activation: 0/1 present")
    assert cli.main(["mark", "cal", "--note", "ruled"]) == 0
    assert cli.main(["mark", "nope", "--note", "x"]) == 1
    assert cli.main(["show"]) == 0
    assert "present" in capsys.readouterr().out
