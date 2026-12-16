"""Periodic DB maintenance: back up the system of record.

`data/income_system.db` is the system of record — orders, fills, and the entire labeled
learning history. :func:`backup_database` (SYSTEM_REVIEW Phase 2) takes a consistent online
snapshot via SQLite's backup API in the EOD run and rotates to a bounded window so a single
corrupted file or fat-fingered delete can't lose everything.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from src.common.config import get_config

log = logging.getLogger(__name__)

_DEFAULT_BACKUP_KEEP = 7


def _db_file_path() -> Path | None:
    """Resolve the absolute on-disk path of the SQLite DB, or None if not file-backed."""
    url = get_config().db_url_abs()
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return None
    return Path(url[len(prefix) :])


def backup_database(keep: int = _DEFAULT_BACKUP_KEEP) -> Path | None:
    """Write a consistent snapshot of the SQLite DB to ``data/backups/`` and rotate.

    Uses SQLite's online backup API (safe to run while the DB is in use, including WAL mode).
    Keeps the most recent *keep* snapshots. Returns the backup path, or None on failure/no-op.
    """
    src = _db_file_path()
    if src is None or not src.exists():
        log.warning("DB backup skipped — no file-backed SQLite DB at %s", src)
        return None

    backup_dir = src.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    dest = backup_dir / f"{src.stem}_{stamp}.db"

    try:
        with sqlite3.connect(str(src)) as source, sqlite3.connect(str(dest)) as target:
            source.backup(target)
        log.info("DB backup written to %s", dest)
    except Exception:
        log.exception("DB backup failed")
        return None

    # Rotation: keep only the most recent `keep` snapshots.
    try:
        snapshots = sorted(backup_dir.glob(f"{src.stem}_*.db"))
        for stale in snapshots[:-keep] if keep > 0 else []:
            stale.unlink(missing_ok=True)
            log.info("Pruned old DB backup %s", stale.name)
    except Exception:
        log.exception("DB backup rotation failed")

    return dest


# --- every store (audit 2026-12-15, A13-F07; ruling R-13) -----------------------------------------


def _url_path(url: str) -> Path | None:
    prefix = "sqlite:///"
    return Path(url[len(prefix) :]) if url.startswith(prefix) else None


def store_paths_from_config() -> dict[str, Path]:
    """The five stores that hold positions or records nothing can rebuild, by backup name.

    Only file-backed SQLite stores are listed. The research database is not here: it is a cache
    of public filings the worker re-fetches.
    """
    from src.common import spreads_view  # the spreads file's one resolver outside its book

    cfg = get_config()
    named = {
        "income_system": _url_path(cfg.db_url_abs()),
        "spreads": spreads_view.db_path(),
        "value": _url_path(cfg.value_db_url_abs()),
        "mastermind": _url_path(cfg.mastermind_db_url_abs()),
        "news": _url_path(cfg.news_db_url_abs()),
    }
    return {name: path for name, path in named.items() if path is not None}


def _store_paths() -> dict[str, Path]:
    """Seam for the tests' isolated data folder (``tests/conftest.py``)."""
    return store_paths_from_config()


def backup_all_stores(keep: int = _DEFAULT_BACKUP_KEEP) -> list[Path]:
    """Snapshot every store into ``<store's folder>/backups/`` and rotate each to its newest *keep*.

    Each snapshot is taken with SQLite's online backup API, never a file copy of a live database.
    A store whose file does not exist (a book that never ran) is skipped quietly. One store failing
    is logged and the others still run; this never raises, so the EOD run it sits in goes on.
    Returns the snapshots written. *keep* counts snapshots per store: the EOD run takes two a day.
    """
    written: list[Path] = []
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    try:
        stores = _store_paths()
    except Exception:
        log.exception("Backup of every store: could not resolve the store paths")
        return written
    for name, src in stores.items():
        try:
            if not src.exists():
                log.info("Backup skipped — %s has no file at %s", name, src)
                continue
            backup_dir = src.parent / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            dest = backup_dir / f"{name}_{stamp}.db"
            try:
                source = sqlite3.connect(str(src))
                try:
                    target = sqlite3.connect(str(dest))
                    try:
                        source.backup(target)
                    finally:
                        target.close()
                finally:
                    source.close()
            except Exception:
                dest.unlink(missing_ok=True)
                raise
            written.append(dest)
            if keep > 0:
                for stale in sorted(backup_dir.glob(f"{name}_*.db"))[:-keep]:
                    stale.unlink(missing_ok=True)
        except Exception:
            log.exception("Backup of %s failed — the other stores go on", name)
    log.info("Backed up %d of %d stores", len(written), len(stores))
    return written
