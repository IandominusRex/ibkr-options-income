"""Week review Task 24 (D5): the weekly Mastermind issues report and the readers behind it.

The script only prints: it reads the Mastermind's store through ``src.common.brief_view``
(``mode=ro``, plain SQL), never opens it itself and writes no file. Tests call ``main`` with the
readers patched, and the readers against a temporary store.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

import scripts.mastermind_issues as report
from src.common import brief_view
from src.common.brief_view import FlagView, PlanStat, RunView
from src.mastermind import store

ROOT = Path(__file__).resolve().parents[1]
MON = date(2026, 12, 21)  # 2026-W52 runs Monday 21 Dec to Sunday 27 Dec
TUE = date(2026, 12, 22)


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    runs: list[RunView] | None = None,
    plans: list[PlanStat] | None = None,
    flags: list[FlagView] | None = None,
) -> list[tuple[date, date]]:
    seen: list[tuple[date, date]] = []

    def take(rows: list):  # type: ignore[type-arg]
        def reader(start: date, end: date) -> list:  # type: ignore[type-arg]
            seen.append((start, end))
            return list(rows or [])

        return reader

    monkeypatch.setattr(brief_view, "week_runs", take(runs))
    monkeypatch.setattr(brief_view, "week_plans", take(plans))
    monkeypatch.setattr(brief_view, "week_flags", take(flags))
    return seen


def test_the_report_lists_a_failed_brief_with_its_cause(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = _patch(
        monkeypatch,
        runs=[
            RunView("brief", MON, "ok", None),
            RunView("brief", TUE, "missing", "usage_limit"),
            RunView("check", TUE, "missing", "late"),
        ],
    )
    assert report.main(["--week", "2026-W52"]) == 0
    out = capsys.readouterr().out
    assert set(seen) == {(date(2026, 12, 21), date(2026, 12, 27))}
    assert re.search(r"2026-12-22\s+brief\s+missing\s+usage_limit", out)
    assert re.search(r"2026-12-22\s+check\s+missing\s+late", out)
    assert "2026-12-21" not in out.split("Failed or late runs", 1)[1].split("\n\n", 1)[0]
    # the candidate list names the failure with its cause
    assert "usage_limit" in out.split("Candidate issues", 1)[1]


def test_a_brief_that_landed_after_seven_is_late(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    done = datetime(2026, 12, 22, 12, 30, tzinfo=UTC)  # 07:30 ET on the plan day
    _patch(
        monkeypatch,
        runs=[RunView("brief", TUE, "ok", None, datetime(2026, 12, 22, 12, 0, tzinfo=UTC), done)],
    )
    report.main(["--week", "2026-W52"])
    out = capsys.readouterr().out
    assert re.search(r"2026-12-22\s+brief\s+ok\s+late", out)


def test_the_report_counts_drops_by_reason(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch(
        monkeypatch,
        plans=[
            PlanStat(MON, 6, {"unknown_symbol": 2, "ungrounded": 1}, 1, 0.5, 90_000),
            PlanStat(TUE, 5, {"unknown_symbol": 1, "invalid_ids": 3, "notes": 2}, 0, 0.25, 60_000),
        ],
    )
    report.main(["--week", "2026-W52"])
    out = capsys.readouterr().out
    drops = out.split("Items dropped by reason", 1)[1].split("\n\n", 1)[0]
    assert re.search(r"unknown_symbol\s+3\b", drops)
    assert re.search(r"ungrounded\s+1\b", drops)
    assert re.search(r"invalid_ids\s+3\b", drops)
    # the grounding section totals the removals the grounding check made
    grounding = out.split("Ungrounded removals", 1)[1].split("\n\n", 1)[0]
    assert re.search(r"2026-12-21\s+1\b", grounding)
    assert re.search(r"2026-12-22\s+5\b", grounding)
    # cost and latency per day
    cost = out.split("Cost and latency", 1)[1].split("\n\n", 1)[0]
    assert "0.50" in cost and "90000" in cost and "0.25" in cost
    assert "total" in cost.lower()


def test_falsifier_flags_are_listed_per_day(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch(
        monkeypatch,
        flags=[FlagView(TUE, 2, {"gap": 1, "falsifier": 1}, 3, 4, ("premarket",))],
    )
    report.main(["--week", "2026-W52"])
    out = capsys.readouterr().out
    section = out.split("Falsifier flags", 1)[1].split("\n\n", 1)[0]
    assert re.search(r"2026-12-22\s+2\s+3\b", section)
    assert "gap=1" in section and "falsifier=1" in section and "premarket" in section


def test_an_empty_week_prints_every_section(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch(monkeypatch)
    assert report.main(["--week", "2026-W52"]) == 0
    out = capsys.readouterr().out
    for title in (
        "Failed or late runs",
        "Items dropped by reason",
        "Ungrounded removals",
        "Falsifier flags",
        "Cost and latency",
        "Candidate issues",
    ):
        assert title in out
    assert "none" in out.split("Candidate issues", 1)[1].lower()


def test_a_bad_week_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    for bad in ("2026-52", "2026-W54", "W52", "2026-W00"):
        with pytest.raises(SystemExit):
            report.main(["--week", bad])


def test_the_report_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch(monkeypatch, runs=[RunView("brief", TUE, "missing", "error")])
    monkeypatch.chdir(tmp_path)
    before = set(tmp_path.rglob("*"))
    report.main(["--week", "2026-W52"])
    assert set(tmp_path.rglob("*")) == before
    text = (ROOT / "scripts" / "mastermind_issues.py").read_text(encoding="utf-8")
    # it opens no store itself: the readers in brief_view are the only way in, and they are mode=ro
    for forbidden in (
        "sqlite3",
        "create_engine",
        "session_scope",
        "mastermind_session",
        "MastermindBase",
        "src.mastermind",
        "write_text",
        "open(",
        ".commit(",
        "INSERT",
        "UPDATE ",
        "DELETE",
    ):
        assert forbidden not in text, forbidden
    assert "mode=ro" in (ROOT / "src" / "common" / "brief_view.py").read_text(encoding="utf-8")
    assert "from scripts" not in text and "run_mastermind" not in text


# --- the readers, against a temporary store -----------------------------------------------------

EVENING = datetime(2026, 12, 21, 22, 30)  # naive UTC, as the store writes it


@pytest.fixture
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _add(row: object) -> None:
    with store.mastermind_session() as s:
        s.add(row)


def test_week_runs_reads_the_week_with_its_times(mmdb: Path) -> None:
    _add(
        store.MmRunRow(kind="brief", day=MON, status="ok", started_at=EVENING, finished_at=EVENING)
    )
    _add(store.MmRunRow(kind="brief", day=TUE, status="missing", cause="usage_limit"))
    _add(store.MmRunRow(kind="brief", day=date(2026, 12, 28), status="ok"))  # next week
    rows = brief_view.week_runs(MON, date(2026, 12, 27))
    assert [(r.day, r.status, r.cause) for r in rows] == [
        (MON, "ok", None),
        (TUE, "missing", "usage_limit"),
    ]
    assert rows[0].finished_at is not None and rows[0].finished_at.tzinfo is not None


def test_week_plans_sums_each_days_cli_rows(mmdb: Path) -> None:
    kw = dict(backend="cli", failed=False, created_at=EVENING)
    _add(
        store.MmBriefRow(
            run_id=1,
            kind="brief",
            day=MON,
            n_items=6,
            cost_usd=0.4,
            latency_ms=80_000,
            dropped={"unknown_symbol": 2, "ungrounded": 1, "no_falsifier": 2},
            **kw,
        )
    )
    _add(
        store.MmBriefRow(
            run_id=2,
            kind="amend",
            day=MON,
            n_items=1,
            cost_usd=0.1,
            latency_ms=10_000,
            dropped={"unknown_symbol": 1},
            **kw,
        )
    )
    # a failed call and an Ollama call are not the plan: left out
    _add(store.MmBriefRow(run_id=3, kind="brief", day=MON, backend="cli", failed=True, n_items=9))
    _add(store.MmBriefRow(run_id=4, kind="brief", day=TUE, backend="ollama", n_items=9))
    (stat,) = brief_view.week_plans(MON, date(2026, 12, 27))
    assert stat.day == MON and stat.items == 6  # the brief's items; an amendment amends them
    assert stat.dropped == {"unknown_symbol": 3, "ungrounded": 1}
    assert stat.cost_usd == pytest.approx(0.5) and stat.latency_ms == 90_000
    assert stat.no_falsifier == 2  # kept without a falsifier: not a drop


def test_week_flags_counts_the_checks_flags_and_fired_items(mmdb: Path) -> None:
    _add(
        store.MmCheckRow(
            run_id=1,
            day=TUE,
            created_at=datetime(2026, 12, 22, 13, 45),
            flags=[
                {"symbol": "NVDA", "cause": "gap", "detail": "x"},
                {"symbol": "AMD", "cause": "falsifier", "detail": "y"},
            ],
            falsifiers=[
                {"fact": "BK1", "state": "fired"},
                {"fact": "BK2", "state": "held"},
                {"fact": "BK3", "state": "unmeasured"},
            ],
            unmeasured=["premarket"],
        )
    )
    (flag,) = brief_view.week_flags(MON, date(2026, 12, 27))
    assert flag == FlagView(TUE, 2, {"gap": 1, "falsifier": 1}, 1, 1, ("premarket",))


def test_the_readers_read_an_absent_store_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(brief_view, "_path", lambda: tmp_path / "none.db")
    assert brief_view.week_runs(MON, MON) == []
    assert brief_view.week_plans(MON, MON) == []
    assert brief_view.week_flags(MON, MON) == []
