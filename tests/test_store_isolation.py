"""No test reads or writes the checkout's live data (pre-open touch-ups Task 6; review R-1).

On 2026-12-03 targeted tests run from the main checkout emptied the live ``fundamentals_cache``
and ``sentiment_cache``: an autouse fixture cleared the daily caches in whatever trading database
the config named. ``tests/conftest.py::_isolate_checkout_data`` now points every default store
and file outside ``data/``; this guard fails when one of them, or a new one, resolves inside it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from src.common.config import get_config

ROOT = Path(__file__).resolve().parents[1]
CHECKOUT_DATA = ROOT / "data"


def _inside_checkout_data(raw: object) -> bool:
    """True when *raw* (a path or a sqlite URL; relative to the repo root) is in ``data/``."""
    text = str(raw)
    for prefix in ("sqlite:///", "file:"):
        text = text.removeprefix(prefix)
    path = Path(text.split("?", 1)[0])
    full = Path(os.path.abspath(path if path.is_absolute() else ROOT / path))
    return full == CHECKOUT_DATA or CHECKOUT_DATA in full.parents


def _storage_engine() -> object:
    """The file the trading session the tests (and ``cache.clear_all``) use is really open on."""
    from sqlalchemy import text

    from src.storage.db import session_scope

    with session_scope() as s:
        return s.execute(text("PRAGMA database_list")).fetchall()[0][2]


def _backups() -> object:
    from src.storage import maintenance

    return maintenance._db_file_path()


def _news_charts_posting() -> object:
    from src.news import posting

    return posting.ROOT / get_config().news.charts_dir


def _episode_reports_writer() -> object:
    from src.claude.eval import episode_report

    return episode_report.write_report.__defaults__[0]


def _claim_audit_samples() -> object:
    from src.storage import claim_audits

    return claim_audits.sample_week.__kwdefaults__["out_dir"]


def _attr(module: str, name: str, *, call: bool = True) -> Callable[[], Any]:
    def read() -> Any:
        import importlib

        value = getattr(importlib.import_module(module), name)
        return value() if call else value

    return read


# One entry per default store or file the code can reach without a test naming a path.
RESOLVERS: dict[str, Callable[[], object]] = {
    "trading db (config)": lambda: get_config().db_url_abs(),
    "trading db (storage engine)": _storage_engine,
    "trading db (api)": _attr("src.api.trading_db", "_resolve_path"),
    "trading db (mastermind reader)": _attr("src.mastermind.trading_read", "_path"),
    "trading db (hedge view)": _attr("src.common.hedge_view", "_path"),
    "trading db backups": _backups,
    "every store backup": lambda: list(_attr("src.storage.maintenance", "_store_paths")().values()),
    "research db (worker)": _attr("src.research.store.session", "_resolve_url"),
    "research db (benchmark view)": _attr("src.common.benchmark_view", "_path"),
    "research db (value inputs)": _attr("src.common.value_inputs", "_resolve_path"),
    "spreads db (store)": _attr("src.spreads.store", "_resolve_url"),
    "spreads db (view)": _attr("src.common.spreads_view", "_path"),
    "spreads db (api)": _attr("src.api.spreads_db", "_resolve_path"),
    "spreads halt file": lambda: get_config().spreads_halt_path(),
    "news db (store)": _attr("src.news.store.session", "_resolve_url"),
    "news db (read only)": _attr("src.news.store.readonly", "_resolve_path"),
    "news db (api)": _attr("src.api.news_db", "_resolve_path"),
    "news charts (posting)": _news_charts_posting,
    "news charts (api)": _attr("src.api.routers.news", "_charts_dir"),
    "value db (store)": _attr("src.value.store", "_resolve_url"),
    "value db (view)": _attr("src.common.value_view", "_path"),
    "value db (api)": _attr("src.api.value_db", "_resolve_path"),
    "value keep-fresh list": _attr("src.common.value_keep_fresh", "KEEP_FRESH_FILE", call=False),
    "value filing reads": _attr("src.common.value_keep_fresh", "FILING_READS_FILE", call=False),
    "launcher restarts": _attr("src.common.launcher_restarts", "RESTARTS_FILE", call=False),
    "mastermind db (store)": _attr("src.mastermind.store", "_resolve_url"),
    "mastermind db (plan view)": _attr("src.common.plan_view", "_path"),
    "mastermind db (brief view)": _attr("src.common.brief_view", "_path"),
    "sentiment history": _attr("src.analytics.sentiment", "_HISTORY_FILE", call=False),
    "watchdog state": _attr("src.ops.watchdog", "STATE_PATH", call=False),
    "envelope reports (replay)": _attr("src.reporting.replay", "REPORTS_DIR", call=False),
    "envelope reports (switches)": _attr(
        "src.storage.envelope_switches", "REPORTS_DIR", call=False
    ),
    "episode reports (api)": _attr(
        "src.api.routers.claude_context", "_EPISODE_REPORT_DIR", call=False
    ),
    "episode reports (writer)": _episode_reports_writer,
    "claim audit samples": _claim_audit_samples,
    "community scan folder": _attr("src.community.store", "_resolve_dir"),
    "community scan folder (api)": _attr("src.api.community_files", "_resolve_dir"),
    "community scheduler state (api)": _attr(
        "src.api.community_files", "SCHEDULER_STATE_FILE", call=False
    ),
}


@pytest.mark.parametrize("name", sorted(RESOLVERS))
def test_a_default_path_never_resolves_inside_the_checkouts_data(name: str) -> None:
    resolved = RESOLVERS[name]()
    assert resolved, f"{name}: resolved to nothing, so nothing was checked"
    assert not _inside_checkout_data(resolved), f"{name} resolves inside data/: {resolved}"


def test_the_contract_cache_is_off() -> None:
    from src.ibkr.contract_cache import get_contract_cache

    assert get_contract_cache() is None


@pytest.fixture(scope="module")
def _folders_of_finished_tests():
    """Checked when the module ends, after every test's own fixtures have been torn down."""
    seen: list[Path] = []
    yield seen
    assert seen and not [f for f in seen if f.exists()], "a finished test's folder was kept"


def test_a_tests_folder_is_removed_when_it_ends(
    _folders_of_finished_tests, _isolate_checkout_data
) -> None:
    """Each folder holds a copy of the trading database (about 0.8 MB). Kept, a run of the suite
    left some 8 GB in pytest's temporary directory, which keeps three runs: on 2026-12-03 that
    filled the disk under the running daemons."""
    assert (_isolate_checkout_data / "income_system.db").exists()
    _folders_of_finished_tests.append(_isolate_checkout_data)


def test_a_tests_own_undo_never_hands_it_the_live_files(monkeypatch) -> None:
    """Some tests call ``monkeypatch.undo()`` half way, which undoes every patch made through the
    shared ``monkeypatch`` fixture; the redirects must survive it. (The first version of the
    isolation did not: four such tests went on to open the checkout's trading database.)"""
    monkeypatch.setenv("ANY", "1")
    monkeypatch.undo()
    for name in sorted(RESOLVERS):
        resolved = RESOLVERS[name]()
        assert not _inside_checkout_data(resolved), f"{name} resolves inside data/: {resolved}"
    assert not _inside_checkout_data(get_config().contract_cache_url_abs())


def test_the_check_itself_reads_the_checkouts_data() -> None:
    assert _inside_checkout_data("data/income_system.db")
    assert _inside_checkout_data(f"sqlite:///{CHECKOUT_DATA / 'news.db'}")
    assert _inside_checkout_data(f"file:{CHECKOUT_DATA / 'news.db'}?mode=ro")
    assert not _inside_checkout_data(ROOT / "config" / "examples" / "news.yaml")


def test_each_test_gets_its_own_trading_database_with_the_schema() -> None:
    from sqlalchemy import select, text

    from src.storage.db import session_scope
    from src.storage.models import FundamentalCacheRow

    with session_scope() as s:
        assert s.execute(select(FundamentalCacheRow)).all() == []
        tables = s.execute(text("SELECT count(*) FROM sqlite_master WHERE type='table'")).scalar()
    assert tables and tables > 50


# --------------------------------------------------------------------------- #
# A new store or data file must be added above (and redirected in conftest.py)
# --------------------------------------------------------------------------- #

KNOWN_DATA_SETTINGS = {
    "market_data.contract_cache_db_url",  # the cache is off in tests
    "storage.db_url",
    "storage.iv_history_parquet",  # read by nothing
    "research.database.url",
    "spreads.db_url",
    "spreads.halt_file",
    "spreads.backtest.cache_dir",  # only scripts/spreads_backtest.py, which tests never run whole
    "news.db_url",
    "news.charts_dir",
    "value.db_url",
    "mastermind.db_url",
    "community.output_dir",
}
KNOWN_DATA_MODULES = {
    "src/analytics/sentiment.py",
    "src/api/community_files.py",
    "src/api/routers/claude_context.py",
    "src/claude/eval/episode_report.py",
    "src/common/config.py",  # the settings' defaults, listed above
    "src/common/launcher_restarts.py",
    "src/common/value_keep_fresh.py",
    "src/ops/watchdog.py",
    "src/reporting/replay.py",
    "src/storage/claim_audits.py",
    "src/storage/envelope_switches.py",
}


def _data_settings(value: object, at: tuple[str, ...] = ()) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_data_settings(v, (*at, str(k))) for k, v in value.items()), set())
    if isinstance(value, str) and value.startswith(("data/", "sqlite:///data/")):
        return {".".join(at)}
    return set()


def test_every_configured_data_path_is_known_to_this_guard() -> None:
    found = _data_settings(get_config().model_dump(exclude={"secrets"}))
    assert found == KNOWN_DATA_SETTINGS, "a new data/ setting needs a redirect in conftest.py"


def test_every_module_that_names_the_data_directory_is_known_to_this_guard() -> None:
    # ``ROOT / "data"``, or a string literal that is itself a path under data/
    names = re.compile(r"""/\s*["']data["']|["'](?:sqlite:///)?data/[\w./-]*["']""")
    found = {
        str(path.relative_to(ROOT))
        for path in (ROOT / "src").rglob("*.py")
        if any(
            names.search(line) and not line.lstrip().startswith("#")
            for line in path.read_text(encoding="utf-8").splitlines()
        )
    }
    assert found == KNOWN_DATA_MODULES, "a new data/ path needs a redirect in conftest.py"
