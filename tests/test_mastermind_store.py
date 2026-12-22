"""``data/mastermind.db`` and the ``mastermind:`` config block (Mastermind B2 Task 1)."""

from __future__ import annotations

import importlib.util
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.common.config import ROOT, MastermindCfg, get_config
from src.mastermind import store
from src.storage import models

TABLES = {
    "mm_runs",
    "mm_briefs",
    "mm_plan_items",
    "mm_checks",
    "mm_views",
    "mm_probabilities",
    "mm_hp_letters",
    "mm_stances",
}


@pytest.fixture(autouse=True)
def _fresh_engine() -> Iterator[None]:
    """Each case starts and ends with no cached engine, so none keeps another's temp file."""
    store.reset_engine()
    yield
    store.reset_engine()


@pytest.fixture()
def mm_path(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path.as_posix()}")
    store.reset_engine()
    return path


def test_init_creates_only_mastermind_tables(mm_path) -> None:
    store.init_mastermind_db()
    con = sqlite3.connect(mm_path)
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert names == TABLES
    assert not set(store.MastermindBase.metadata.tables) & set(models.Base.metadata.tables)


def test_a_session_commits_and_rolls_back(mm_path) -> None:
    store.init_mastermind_db()

    with pytest.raises(RuntimeError), store.mastermind_session() as s:
        s.add(store.MmRunRow(kind="brief", day=date(2026, 12, 1)))
        s.flush()
        raise RuntimeError("boom")
    with store.mastermind_session() as s:
        assert s.query(store.MmRunRow).count() == 0

    with store.mastermind_session() as s:
        s.add(store.MmRunRow(kind="check", day=date(2026, 12, 1)))
    with store.mastermind_session() as s:
        (row,) = s.query(store.MmRunRow).all()
        assert (row.kind, row.status, row.finished_at) == ("check", "running", None)


def test_the_shipped_config_is_off_and_outside_the_repo() -> None:
    cfg = get_config().mastermind
    assert cfg.enabled is False
    assert cfg.model == "opus"
    assert cfg.timeout_seconds == 420.0
    assert cfg.brief_retries == 1
    assert cfg.amendments_per_day == 3
    assert cfg.intraday_amendments_per_day == 2
    assert cfg.pause_minutes == 20
    assert cfg.holdout_pct == 25
    assert not get_config().mastermind_workdir().resolve().is_relative_to(ROOT)
    assert get_config().mastermind_db_url_abs() == (
        f"sqlite:///{(ROOT / 'data' / 'mastermind.db').as_posix()}"
    )
    with pytest.raises(ValidationError):
        MastermindCfg(workdir=str(ROOT / "x"))
    with pytest.raises(ValidationError):
        MastermindCfg(brief_time="5:30")
    assert cfg.fact_build_timeout_seconds == 180
    assert (cfg.usage_retry_minutes, cfg.usage_retry_until_et) == (30, "08:30")
    for bad_minutes in (9, 121):
        with pytest.raises(ValidationError):
            MastermindCfg(usage_retry_minutes=bad_minutes)
    with pytest.raises(ValidationError):
        MastermindCfg(usage_retry_until_et="8:30")
    for bad in (29, 901):
        with pytest.raises(ValidationError):
            MastermindCfg(fact_build_timeout_seconds=bad)


def test_get_config_reads_the_mastermind_block(monkeypatch) -> None:
    """The operator turns the brief on in ``settings.yaml``: the loader must read the block."""
    from src.common import config as config_module

    real = config_module._load_yaml

    def edited(name: str) -> dict:
        data = real(name)
        if name == "settings.yaml":
            assert set(data["mastermind"]) == set(MastermindCfg.model_fields)
            assert MastermindCfg(**data["mastermind"]) == MastermindCfg()
            data["mastermind"]["enabled"] = True
        return data

    monkeypatch.setattr(config_module, "_load_yaml", edited)
    assert config_module.get_config.__wrapped__().mastermind.enabled is True


@pytest.mark.skipif(importlib.util.find_spec("src.common.plan_view") is None, reason="Task 5")
def test_the_conftest_keeps_tests_off_the_operators_file(tmp_path_factory) -> None:
    from src.common import plan_view

    assert not store._resolve_url().endswith(f"{ROOT.as_posix()}/data/mastermind.db")
    assert Path(plan_view._path()).is_relative_to(tmp_path_factory.getbasetemp())


# ---------------------------------------------------------------------------
# Task 26 (audit O2-F05; ruling R-12): a run the launcher killed does not stay `running`.
# ---------------------------------------------------------------------------


def test_a_stale_running_row_is_closed_missing_killed(mm_path) -> None:
    from datetime import UTC, datetime, timedelta

    from src.mastermind import governor

    store.init_mastermind_db()
    now = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)
    naive = now.replace(tzinfo=None)
    with store.mastermind_session() as s:
        s.add(
            store.MmRunRow(
                kind="brief", day=date(2026, 12, 8), started_at=naive - timedelta(hours=1)
            )
        )
        s.add(
            store.MmRunRow(
                kind="amend", day=date(2026, 12, 8), started_at=naive - timedelta(minutes=5)
            )
        )
        s.add(
            store.MmRunRow(
                kind="brief",
                day=date(2026, 12, 7),
                started_at=naive - timedelta(days=1),
                status="ok",
            )
        )

    closed = governor.close_stale_runs(now, 20)

    assert closed == 1
    with store.mastermind_session() as s:
        old, fresh, finished = s.query(store.MmRunRow).order_by(store.MmRunRow.id).all()
        assert (old.status, old.cause) == ("missing", "killed")
        assert old.finished_at is not None
        assert fresh.status == "running" and fresh.cause is None  # inside the timeout: alive
        assert (finished.status, finished.cause) == ("ok", None)  # a finished run is untouched
    assert governor.close_stale_runs(now, 20) == 0  # idempotent


def test_opening_a_run_closes_the_ones_the_launcher_killed(mm_path) -> None:
    from datetime import UTC, datetime, timedelta

    from src.mastermind import governor

    store.init_mastermind_db()
    now = datetime.now(UTC)
    with store.mastermind_session() as s:
        s.add(
            store.MmRunRow(
                kind="brief",
                day=date(2026, 12, 8),
                started_at=(now - timedelta(hours=3)).replace(tzinfo=None),
            )
        )
    new_id = governor.open_run("brief", date(2026, 12, 8), now)
    with store.mastermind_session() as s:
        rows = {r.id: r for r in s.query(store.MmRunRow).all()}
    assert rows[new_id].status == "running"
    (stale,) = [r for i, r in rows.items() if i != new_id]
    assert (stale.status, stale.cause) == ("missing", "killed")


def test_run_status_reads_the_days_newest_run_of_a_kind(mm_path, monkeypatch) -> None:
    from datetime import UTC, datetime

    from src.common import brief_view
    from src.mastermind import governor

    monkeypatch.setattr(brief_view, "_path", lambda: mm_path)
    day = date(2026, 12, 8)
    assert brief_view.run_status(day, "brief") is None  # no file
    store.init_mastermind_db()
    assert brief_view.run_status(day, "brief") is None  # no run
    run = governor.open_run("brief", day, datetime.now(UTC))
    assert brief_view.run_status(day, "brief") == "running"
    governor.close_run(run, "missing", "timeout")
    assert brief_view.run_status(day, "brief") == "missing"
    again = governor.open_run("brief", day, datetime.now(UTC))
    governor.close_run(again, "ok")
    assert brief_view.run_status(day, "brief") == "ok"
    assert brief_view.run_status(day, "check") is None
