"""Tests for the nightly DB backup + rotation (SYSTEM_REVIEW Phase 2)."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

from src.storage import maintenance


def _make_db(path) -> None:
    with sqlite3.connect(str(path)) as c:
        c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
        c.execute("INSERT INTO t (v) VALUES ('hello')")


def _point_config_at(monkeypatch, db_path) -> None:
    cfg = SimpleNamespace(db_url_abs=lambda: f"sqlite:///{db_path}")
    monkeypatch.setattr(maintenance, "get_config", lambda: cfg)


def test_backup_creates_snapshot(tmp_path, monkeypatch) -> None:
    db = tmp_path / "income_system.db"
    _make_db(db)
    _point_config_at(monkeypatch, db)

    dest = maintenance.backup_database()

    assert dest is not None and dest.exists()
    assert dest.parent == tmp_path / "backups"
    # The snapshot is a real, readable SQLite DB with the source data.
    with sqlite3.connect(str(dest)) as c:
        assert c.execute("SELECT v FROM t").fetchone()[0] == "hello"


def test_backup_rotation_keeps_n(tmp_path, monkeypatch) -> None:
    db = tmp_path / "income_system.db"
    _make_db(db)
    _point_config_at(monkeypatch, db)

    for _ in range(4):
        maintenance.backup_database(keep=2)

    snapshots = list((tmp_path / "backups").glob("income_system_*.db"))
    assert len(snapshots) == 2


def test_backup_noop_when_db_missing(tmp_path, monkeypatch) -> None:
    _point_config_at(monkeypatch, tmp_path / "does_not_exist.db")
    assert maintenance.backup_database() is None


# --- every store (audit A13-F07, R-13) --------------------------------------------------------

_STORE_NAMES = ("income_system", "spreads", "value", "mastermind", "news")


def _five_stores(tmp_path) -> dict:
    paths = {}
    for name in _STORE_NAMES:
        path = tmp_path / f"{name}.db"
        with sqlite3.connect(str(path)) as c:
            c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
            c.execute("INSERT INTO t (v) VALUES (?)", (name,))
        paths[name] = path
    return paths


def test_every_store_is_snapshotted(tmp_path, monkeypatch) -> None:
    paths = _five_stores(tmp_path)
    monkeypatch.setattr(maintenance, "_store_paths", lambda: paths)

    written = maintenance.backup_all_stores()

    assert len(written) == 5
    for name in _STORE_NAMES:
        mine = [p for p in written if p.name.startswith(f"{name}_")]
        assert len(mine) == 1 and mine[0].parent == tmp_path / "backups"
        with sqlite3.connect(str(mine[0])) as c:  # opens, and has its table and row
            assert c.execute("SELECT v FROM t").fetchone()[0] == name


def test_each_store_keeps_its_own_newest_n(tmp_path, monkeypatch) -> None:
    paths = _five_stores(tmp_path)
    monkeypatch.setattr(maintenance, "_store_paths", lambda: paths)
    for _ in range(4):
        maintenance.backup_all_stores(keep=2)
    for name in _STORE_NAMES:
        assert len(list((tmp_path / "backups").glob(f"{name}_*.db"))) == 2


def test_a_missing_store_is_skipped_and_one_failure_stops_no_other(tmp_path, monkeypatch) -> None:
    paths = _five_stores(tmp_path)
    paths["news"].unlink()  # never created: skipped, not an error
    paths["value"].write_bytes(b"not a database at all" * 100)  # backup of it raises
    monkeypatch.setattr(maintenance, "_store_paths", lambda: paths)

    written = maintenance.backup_all_stores()

    names = sorted(p.name.split("_")[0] for p in written)
    assert names == ["income", "mastermind", "spreads"]


def test_store_paths_follow_the_config(monkeypatch, tmp_path) -> None:
    cfg = SimpleNamespace(
        db_url_abs=lambda: f"sqlite:///{tmp_path}/income_system.db",
        spreads_db_url_abs=lambda: f"sqlite:///{tmp_path}/spreads.db",
        value_db_url_abs=lambda: f"sqlite:///{tmp_path}/value.db",
        mastermind_db_url_abs=lambda: f"sqlite:///{tmp_path}/mastermind.db",
        news_db_url_abs=lambda: f"sqlite:///{tmp_path}/news.db",
    )
    monkeypatch.setattr(maintenance, "get_config", lambda: cfg)
    got = maintenance.store_paths_from_config()
    assert sorted(got) == sorted(_STORE_NAMES)
    assert got["news"] == tmp_path / "news.db"


def test_the_eod_run_snapshots_every_store_before_it_connects_to_the_broker() -> None:
    import inspect

    from src.orchestrator import eod_report

    src = inspect.getsource(eod_report.run)
    assert src.index("_backup_stores_first") < src.index('IBKRConnection("engine")')
    assert "backup_all_stores" in src  # and again at the end (step 9)
