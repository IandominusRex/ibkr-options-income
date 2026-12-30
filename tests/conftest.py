"""Shared pytest fixtures.

Two rules hold for every test: it reads the committed ``config/examples/*.yaml`` (never the
operator's private config), and it never reads or writes the checkout's live ``data/``
(:func:`_isolate_checkout_data`; ``tests/test_store_isolation.py`` guards it).
"""

from __future__ import annotations

import os

# Tests read the committed config/examples/*.yaml, never the operator's private config/*.yaml
# (set before anything imports src.common.config and caches a Config).
os.environ["IBKR_CONFIG_USE_EXAMPLES"] = "1"

import importlib
import itertools
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.common import cache
from src.common.universe import invalidate_universe_cache

WEEK_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "week_2026_10_13"
CHECKOUT_DATA = Path(__file__).resolve().parents[1] / "data"
_TEST_NUMBERS = itertools.count()


def week_bars(symbol: str) -> Any:
    """Real daily bars for the week-of-2026-10-13 replay (2025-09-02..2026-10-19).

    *symbol* is ``SPY``, ``QQQ``, ``TQQQ``, ``SOXL``, ``VIX`` or ``VIX3M`` (a leading ``^`` is
    accepted). Committed CSVs written once by ``scripts/export_week_fixture.py``; no test reads
    ``data/``. Returns a fresh frame (Open/High/Low/Close/Volume) indexed by date, ascending.
    """
    import pandas as pd

    name = symbol.lstrip("^")
    return pd.read_csv(WEEK_FIXTURE_DIR / f"{name}.csv", index_col="Date", parse_dates=True)


@pytest.fixture(autouse=True)
def _no_usd_basis_cutoff(monkeypatch):
    """The reporting tier drops net liquidations from before the SGD->USD switch (2026-10-09).
    Most tests seed journal days from any date, so the cutoff is off here; the cutoff's own tests
    (tests/test_reporting_usd_basis.py) put the real one back."""
    from datetime import date as _date
    from datetime import datetime as _datetime

    monkeypatch.setattr("src.reporting.pnl.NET_LIQ_USD_FROM", _datetime.min)
    monkeypatch.setattr("src.reporting.pnl.NET_LIQ_USD_FROM_DAY", _date.min)


class _Stores:
    """The folder the running test's default stores live in. The redirects that read it are
    installed once for the session, so a test's own ``monkeypatch.undo()`` falls back to this
    folder, never to the checkout's ``data/``."""

    folder: Path


_STORES = _Stores()

# Every default resolver, with the file it must name in the test's folder: a sqlite URL, ...
_URL_RESOLVERS = {
    "src.mastermind.store._resolve_url": "mastermind.db",
    "src.news.store.session._resolve_url": "news.db",
    "src.research.store.session._resolve_url": "research.db",
    "src.spreads.store._resolve_url": "spreads.db",
    "src.value.store._resolve_url": "value.db",
}
# ... a path string, ...
_STR_RESOLVERS = {
    "src.api.news_db._resolve_path": "news.db",
    "src.api.spreads_db._resolve_path": "spreads.db",
    "src.api.value_db._resolve_path": "value.db",
    "src.common.value_inputs._resolve_path": "research.db",
    "src.news.store.readonly._resolve_path": "news.db",
}
# ... or a Path
_PATH_RESOLVERS = {
    "src.api.community_files._resolve_dir": "community",
    "src.common.benchmark_view._path": "research.db",
    "src.common.brief_view._path": "mastermind.db",
    "src.community.store._resolve_dir": "community",
    "src.common.hedge_view._path": "income_system.db",
    "src.common.plan_view._path": "mastermind.db",
    "src.common.spreads_view._path": "spreads.db",
    "src.common.value_view._path": "value.db",
}
# files and report folders held in a module attribute
_FILE_ATTRIBUTES = {
    "src.api.community_files.SCHEDULER_STATE_FILE": "community_scheduler_state.json",
    "src.analytics.sentiment._HISTORY_FILE": "sentiment_history.json",
    "src.api.routers.claude_context._EPISODE_REPORT_DIR": "episode_reports",
    # the news chart folder is a relative setting resolved under each module's ROOT
    "src.api.routers.news.ROOT": "",
    "src.news.posting.ROOT": "",
    "src.common.value_keep_fresh.FILING_READS_FILE": "value_filing_reads.json",
    "src.common.value_keep_fresh.KEEP_FRESH_FILE": "value_keep_fresh.json",
    "src.common.launcher_restarts.RESTARTS_FILE": "launcher_restarts.json",
    "src.ops.watchdog.STATE_PATH": "watchdog_state.json",
    "src.reporting.replay.REPORTS_DIR": "envelope_reports",
    "src.storage.envelope_switches.REPORTS_DIR": "envelope_reports",
}
# modules that keep a process-wide engine in ``_engine`` / ``_SessionLocal``
_ENGINE_MODULES = (
    "src.api.news_db",
    "src.api.spreads_db",
    "src.api.trading_db",
    "src.api.value_db",
    "src.mastermind.store",
    "src.news.store.readonly",
    "src.news.store.session",
    "src.research.store.session",
    "src.spreads.store",
    "src.storage.db",
    "src.value.store",
)


def _in_checkout_data(url_or_path: object) -> bool:
    path = Path(str(url_or_path).removeprefix("sqlite:///"))
    return CHECKOUT_DATA == path or CHECKOUT_DATA in path.parents


def _drop_engines() -> None:
    """Close and forget every process-wide engine: the next use opens the current folder's file,
    and a run of thousands of tests does not hold their handles."""
    for name in _ENGINE_MODULES:
        module = importlib.import_module(name)
        if module._engine is not None:
            module._engine.dispose()
        module._engine = module._SessionLocal = None
    api = importlib.import_module("src.api.trading_db")
    if api._cmd_engine is not None:
        api._cmd_engine.dispose()
    api._cmd_engine = api._cmd_session_factory = None


def _open_trading_engine(path: Path) -> None:
    """The test's trading engine, made by ``_init`` as the code makes it but handed the path:
    ``_init`` would load the whole config to learn it, another fixture clears the config cache
    every test, and a reload per test added minutes to a run."""
    import src.storage.db as dbmod

    real = dbmod.get_config
    dbmod.get_config = lambda: SimpleNamespace(db_url_abs=lambda: f"sqlite:///{path}")
    try:
        dbmod._init()
    finally:
        dbmod.get_config = real


@pytest.fixture(scope="session", autouse=True)
def _store_template(tmp_path_factory):
    """Once a session: the folder the per-test stores go in, one fresh trading database with the
    schema in place for each test to copy (``init_db`` once, not once a test), and the redirect
    of every default resolver to the running test's folder."""
    import src.storage.db as dbmod
    from src.common.config import Config

    base = tmp_path_factory.mktemp("stores")
    template = base / "template.db"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{template}")
        mp.setattr(dbmod, "_engine", None)
        mp.setattr(dbmod, "_SessionLocal", None)
        dbmod.init_db()
        assert dbmod._engine is not None
        with dbmod._engine.connect() as conn:  # everything into the one file, no -wal to copy
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        dbmod._engine.dispose()

    _STORES.folder = base / "outside_a_test"
    _STORES.folder.mkdir()
    real_db_url, real_halt_path = Config.db_url_abs, Config.spreads_halt_path
    real_cache_url = Config.contract_cache_url_abs

    def database(url: str, name: str) -> str:
        return f"sqlite:///{_STORES.folder / name}" if _in_checkout_data(url) else url

    def spreads_halt_path(self: Config) -> Path:
        path = real_halt_path(self)
        return _STORES.folder / path.name if _in_checkout_data(path) else path

    with pytest.MonkeyPatch.context() as mp:
        # only a path inside data/ moves: a URL a test set elsewhere is left alone
        mp.setattr(
            Config, "db_url_abs", lambda self: database(real_db_url(self), "income_system.db")
        )
        mp.setattr(
            Config,
            "contract_cache_url_abs",
            lambda self: database(real_cache_url(self), "contracts.db"),
        )
        mp.setattr(Config, "spreads_halt_path", spreads_halt_path)
        for target, name in _URL_RESOLVERS.items():
            mp.setattr(target, lambda name=name: f"sqlite:///{_STORES.folder / name}")
        for target, name in _STR_RESOLVERS.items():
            mp.setattr(target, lambda name=name: str(_STORES.folder / name))
        for target, name in _PATH_RESOLVERS.items():
            mp.setattr(target, lambda name=name: _STORES.folder / name)
        yield base, template


@pytest.fixture(autouse=True)
def _isolate_checkout_data(_store_template):
    """No test reads or writes the checkout's live ``data/`` (review R-1: on 2026-12-03 a test
    run from the main checkout emptied the live fundamentals and sentiment caches).

    Every default store and data file points into a folder of this test's own, deleted when the
    test ends. The trading database there is a copy of a fresh one with the schema; the other
    databases do not exist until a test makes them (``news``, ``value``, ``spreads`` and the views
    read that as "nothing yet"). A test's own fixture, or its own ``monkeypatch``, overrides any of
    these. ``tests/test_store_isolation.py`` fails when a default path resolves inside ``data/``.

    Nothing here goes through the ``monkeypatch`` fixture: some tests call
    ``monkeypatch.undo()`` half way, which must not hand the rest of the test the live files.
    """
    from src.claude.eval import episode_report
    from src.storage import claim_audits

    base, template = _store_template
    folder = base / f"t{next(_TEST_NUMBERS)}"  # a counter: tmp_path_factory.mktemp rescans
    folder.mkdir()
    shutil.copyfile(template, folder / "income_system.db")
    _drop_engines()
    _STORES.folder = folder
    _open_trading_engine(folder / "income_system.db")
    for target, name in _FILE_ATTRIBUTES.items():
        module, attribute = target.rsplit(".", 1)
        setattr(importlib.import_module(module), attribute, folder / name)
    # the backup of every store reads its five paths from the config; here they are this folder's
    importlib.import_module("src.storage.maintenance")._store_paths = lambda: {
        name: _STORES.folder / f"{name}.db"
        for name in ("income_system", "spreads", "value", "mastermind", "news")
    }
    # two writers bind their folder as a parameter default, which no module attribute reaches
    episode_report.write_report.__defaults__ = (folder / "episode_reports",)
    claim_audits.sample_week.__kwdefaults__["out_dir"] = folder / "claim_audits"
    yield folder
    _drop_engines()
    _STORES.folder = base / "outside_a_test"
    # keep nothing of a finished test: a copy of the database per test is some 8 GB a run, and
    # pytest keeps three runs' temporary folders (it filled the disk on 2026-12-03)
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clear_daily_caches(_isolate_checkout_data):
    """Reset the process-local daily caches around every test.

    Analytics helpers (get_fundamental_stats, _compute_hv30) are @daily_cached, and tests
    reuse the same symbol with different yfinance mocks. Without this, a cached result from
    one test would leak into the next and mask the mock. ``clear_all`` also empties the two
    persisted cache tables, so it runs only once the trading database is the test's own.
    """
    cache.clear_all()
    yield
    cache.clear_all()


@pytest.fixture(autouse=True)
def _clear_effective_universe_cache():
    """Reset ``src.common.universe``'s process-local TTL cache around every test (M7 Task 7.3).

    ``effective_universe()`` (read by scan.py, eod_report.py, and others as of Task 7.3) caches
    its composed result for ``_TTL_SECONDS`` of *wall*-monotonic time — far longer than a test
    file takes to run. Several pre-existing scan tests monkeypatch ``get_config().universe``
    directly and expect the change to take effect immediately; without this reset, a value
    cached by an earlier test in the same pytest process would leak into a later one that
    monkeypatches a different universe, independent of any DB override.
    """
    invalidate_universe_cache()
    yield
    invalidate_universe_cache()


@pytest.fixture(autouse=True)
def _value_view_in_tmp(monkeypatch, tmp_path_factory):
    """The wheel reads the value book through src/common/value_view.py (Part 5). No test may read
    the operator's data/value.db: by default it points at a file that does not exist (an empty
    book); a test that needs one patches ``_path`` itself."""
    monkeypatch.setattr(
        "src.common.value_view._path",
        lambda: tmp_path_factory.getbasetemp() / "no_value_book" / "value.db",
    )


@pytest.fixture(autouse=True)
def _spreads_view_in_tmp(monkeypatch, tmp_path_factory):
    """The wheel's daily loss leg reads the spreads book through src/common/spreads_view.py
    (risk-envelope Task 6). No test may read the operator's data/spreads.db: by default it points
    at a file that does not exist (no spreads P&L); a test that needs one patches ``_path``."""
    monkeypatch.setattr(
        "src.common.spreads_view._path",
        lambda: tmp_path_factory.getbasetemp() / "no_spreads_book" / "spreads.db",
    )


@pytest.fixture(autouse=True)
def _hedge_view_in_tmp(monkeypatch, tmp_path_factory):
    """The wheel reads the hedge book through src/common/hedge_view.py (risk-envelope Task 33). No
    test may read the operator's trading DB through it: by default it points at a file that does
    not exist (no hedge was ever placed); ``hedge_db`` points it at the test's own DB."""
    monkeypatch.setattr(
        "src.common.hedge_view._path",
        lambda: tmp_path_factory.getbasetemp() / "no_hedge_book" / "income_system.db",
    )


@pytest.fixture(autouse=True)
def _mastermind_db_in_tmp(monkeypatch, tmp_path_factory):
    """The trading path reads the plan through src/common/plan_view.py (Mastermind B2). No test
    may read or write the operator's data/mastermind.db: by default the views point at a file
    that does not exist (no plan) and the store at a per-session temp file; a test that needs a
    plan patches ``_path`` / ``_resolve_url`` itself."""
    base = tmp_path_factory.getbasetemp()
    monkeypatch.setattr("src.common.plan_view._path", lambda: base / "no_plan" / "mastermind.db")
    monkeypatch.setattr("src.common.brief_view._path", lambda: base / "no_plan" / "mastermind.db")
    monkeypatch.setattr(
        "src.mastermind.store._resolve_url", lambda: f"sqlite:///{base / 'mm' / 'mastermind.db'}"
    )


@pytest.fixture()
def hedge_db(tmp_path, monkeypatch):
    """An isolated trading DB with src/common/hedge_view.py reading the same file (Task 33)."""
    import src.storage.db as dbmod
    from src.common.config import Config

    path = tmp_path / "hedge.db"
    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{path}")
    monkeypatch.setattr("src.common.hedge_view._path", lambda: path)
    dbmod.init_db()
    return path


@pytest.fixture(autouse=True)
def _value_api_in_tmp(monkeypatch, tmp_path_factory):
    """The web API reads the value book through src/api/value_db.py (Part 6). No test may read the
    operator's data/value.db: by default it points at a file that does not exist; a test that
    needs one patches ``_resolve_path`` itself."""
    monkeypatch.setattr(
        "src.api.value_db._resolve_path",
        lambda: str(tmp_path_factory.getbasetemp() / "no_value_book" / "value.db"),
    )


@pytest.fixture(autouse=True)
def _value_inputs_in_tmp(monkeypatch, tmp_path_factory):
    """The value inputs loader (and the API's on-open lookup through it) opens research.db
    read-only. No test may read the operator's data/research.db: by default it points at a file
    that does not exist; a test that needs one patches ``_resolve_path`` itself."""
    monkeypatch.setattr(
        "src.common.value_inputs._resolve_path",
        lambda: str(tmp_path_factory.getbasetemp() / "no_research" / "research.db"),
    )


@pytest.fixture()
def value_book_db(tmp_path, monkeypatch):
    """value.db in tmp with src/common/value_view.py pointed at the same file (Part 5)."""
    import src.value.store as store

    path = tmp_path / "value.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr("src.common.value_view._path", lambda: path)
    store.reset_engine()
    store.init_value_db()
    yield path
    store.reset_engine()


@pytest.fixture(autouse=True)
def _value_keep_fresh_in_tmp(monkeypatch, tmp_path_factory):
    """The value process writes data/value_keep_fresh.json and (Part 4)
    data/value_filing_reads.json after a night; no test may touch the real ones."""
    folder = tmp_path_factory.mktemp("keep_fresh")
    monkeypatch.setattr(
        "src.common.value_keep_fresh.KEEP_FRESH_FILE", folder / "value_keep_fresh.json"
    )
    monkeypatch.setattr(
        "src.common.value_keep_fresh.FILING_READS_FILE", folder / "value_filing_reads.json"
    )


@pytest.fixture(autouse=True)
def _mock_telegram_sender(monkeypatch):
    """Prevent tests from hitting the live Telegram API via sender.py helpers.

    send_order_notification creates its own Bot(token=...) internally using the real
    system config — not the mock bot passed to execute_candidate — so without this patch
    executor tests make real HTTP round-trips (~1–2 s each) to Telegram.
    """
    monkeypatch.setattr("src.notify.sender.send_order_notification", AsyncMock())


@pytest.fixture(autouse=True)
def _no_real_telegram_for_community(monkeypatch):
    """src.community.notify builds its own Bot from .env; never let a test talk to Telegram."""
    from unittest.mock import MagicMock

    monkeypatch.setattr(
        "src.community.notify.Bot", MagicMock(side_effect=ConnectionError("no Telegram in tests"))
    )


@pytest.fixture(autouse=True)
def _no_network_for_breadth(monkeypatch):
    """The Nasdaq-100 breadth feed and the own-count download answer "no data" in every test.

    The EOD run records the breadth oscillator and the Leveraged Entry Signal (risk-envelope
    Task 10a). The two network touch points are the thetrading.tools fetch (the backend module's
    own ``httpx`` name is replaced by a stub that refuses, so the real ``httpx`` is untouched) and
    the batched yfinance download (``_download_closes``, answering an empty frame). A test that
    needs data patches the same seam itself; tests never reach the network.
    """
    from types import SimpleNamespace

    import pandas as pd

    def refuse(*args, **kwargs):
        raise ConnectionError("tests never touch the network")

    monkeypatch.setattr("src.data.breadth_backend.httpx", SimpleNamespace(get=refuse))
    monkeypatch.setattr(
        "src.data.yfinance_backend._download_closes", lambda symbols, period: pd.DataFrame()
    )


@pytest.fixture(autouse=True)
def _no_network_for_regime(monkeypatch):
    """The market regime's two network touch points answer "no data" in every test.

    ``src.analytics.regime._load_raw`` (daily bars) and ``_default_last_price`` (the live quote)
    are the only places the regime reaches a data provider. The scan, the order poll and the
    ``/regime`` command refresh the regime, and a test that never meant to touch the network
    must not (a refresh with no data keeps the previous state, which is exactly the fail-soft
    path). Tests of the regime itself inject their own bars and prices.
    """
    import pandas as pd

    from src.regime.refresh import clear_regime_cache

    monkeypatch.setattr("src.analytics.regime._load_raw", lambda symbol: pd.DataFrame())
    monkeypatch.setattr("src.analytics.regime._default_last_price", lambda symbol: None)
    # refresh_regime_cached keeps a 60 s process-wide cache; never let one test's state leak
    clear_regime_cache()
    yield
    clear_regime_cache()


@pytest.fixture(autouse=True)
def _no_network_for_calendar(monkeypatch):
    """The news calendars' two network touch points refuse in every test
    (``src.data.nasdaq_backend._fetch``: curl, or httpx without it; and
    ``src.data.yahoo_econ_backend._fetch_day``: yfinance). A test that needs a response
    patches the same seam; tests never reach the network."""

    def refuse(url: str) -> tuple[int, bytes]:
        raise ConnectionError("tests never touch the network")

    monkeypatch.setattr("src.data.nasdaq_backend._fetch", refuse)

    def refuse_day(day: date) -> None:
        raise ConnectionError("tests never touch the network")

    monkeypatch.setattr("src.data.yahoo_econ_backend._fetch_day", refuse_day)


@pytest.fixture(autouse=True)
def _no_real_telegram_for_news(monkeypatch):
    """src.news.publish builds its own Bot from .env; never let a test talk to Telegram."""
    from unittest.mock import MagicMock

    fake = MagicMock()
    fake.return_value.send_message = AsyncMock(return_value=MagicMock(message_id=1))
    fake.return_value.edit_message_text = AsyncMock(return_value=True)
    fake.return_value.send_photo = AsyncMock(return_value=MagicMock(message_id=2))
    try:
        monkeypatch.setattr("src.news.publish.Bot", fake)
    except (ImportError, AttributeError):
        pass  # before Task 17 exists


# ---------------------------------------------------------------------------
# Web API fixtures (P3-P4 M2 Task 2.1). Shared by the portfolio route tests
# (2.1, 2.2, 2.4) and reused by M4's tests — one copy, per the milestone's own
# instruction, so a second copy in each test file cannot drift from this one.
# ---------------------------------------------------------------------------

OWNER_TOKEN = "owner-horse-battery"
OWNER = {"Authorization": f"Bearer {OWNER_TOKEN}"}


def _trading_db_client(monkeypatch, tmp_path: Path):
    """A TestClient over an isolated trading DB (the test_api_shorts.py pattern).

    Patches the token, the API's read-only engine, and the storage engine to a
    tmp-file SQLite so seeds lands in the DB the routes read, then returns the
    client. Callers seed through `src.storage.db.session_scope()`.
    """
    from fastapi.testclient import TestClient

    from src.api.main import create_app
    from src.common.config import Config

    monkeypatch.setattr("src.api.auth._configured_token", lambda: OWNER_TOKEN)
    trading_db = tmp_path / "income_system.db"
    monkeypatch.setattr("src.api.trading_db._engine", None)
    monkeypatch.setattr("src.api.trading_db._SessionLocal", None)
    monkeypatch.setattr("src.api.trading_db._resolve_path", lambda: trading_db.as_posix())
    monkeypatch.setattr("src.api.trading_db._cmd_engine", None)
    monkeypatch.setattr("src.api.trading_db._cmd_session_factory", None)
    import src.storage.db as dbmod

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{trading_db}")
    dbmod.init_db()
    return TestClient(create_app())


@pytest.fixture()
def client(monkeypatch, tmp_path):
    """Owner-token TestClient over an empty, isolated trading DB."""
    return _trading_db_client(monkeypatch, tmp_path)


def _account_dict(net_liq: float, buying_power: float) -> dict[str, Any]:
    from src.common.schemas import AccountSnapshot

    return AccountSnapshot(
        account="DU123",
        net_liquidation=net_liq,
        total_cash=50_000.0,
        buying_power=buying_power,
        maintenance_margin=5_000.0,
        excess_liquidity=75_000.0,
    ).model_dump(mode="json")


@pytest.fixture()
def seed_portfolio_snapshot():
    """Insert one `portfolio_snapshots` row — rung 1 of read_portfolio's chain.

    Everything defaults to a fresh, monitor-captured snapshot 3 minutes old; tests pass
    captured_at/source/net_liq/buying_power/positions to vary it. `positions` takes the
    dicts the short_put/short_call/long_put/stock builders below return.
    """
    from src.storage.db import session_scope
    from src.storage.models import PortfolioSnapshotRow

    def _seed(
        *,
        captured_at: datetime | None = None,
        source: str = "monitor",
        net_liq: float = 250_000.0,
        buying_power: float = 80_000.0,
        positions: list[dict[str, Any]] | None = None,
    ) -> None:
        when = captured_at or datetime.now(UTC) - timedelta(minutes=3)
        with session_scope() as s:
            s.add(
                PortfolioSnapshotRow(
                    captured_at=when,
                    source=source,
                    account=_account_dict(net_liq, buying_power),
                    positions=positions or [],
                )
            )

    return _seed


@pytest.fixture()
def seed_position_snapshot():
    """Insert one `position_snapshots` row — the positions half of rung 2."""

    def _seed(*, symbols: list[str]) -> None:
        from src.storage.db import session_scope
        from src.storage.models import PositionSnapshotRow

        with session_scope() as s:
            s.add(
                PositionSnapshotRow(
                    snapshot_date=date.today(),
                    payload=[
                        {
                            "symbol": sym,
                            "sec_type": "STK",
                            "position": 100.0,
                            "avg_cost": 170.0,
                        }
                        for sym in symbols
                    ],
                )
            )

    return _seed


@pytest.fixture()
def seed_journal():
    """Insert one journal row whose payload carries the eod_summary account block."""

    def _seed(*, net_liq: float = 100_000.0) -> None:
        from src.storage.db import session_scope
        from src.storage.models import JournalRow

        with session_scope() as s:
            s.add(
                JournalRow(
                    entry_date=date.today(),
                    realized_pnl=0.0,
                    unrealized_pnl=0.0,
                    narrative=None,
                    payload={
                        "fills": [],
                        "eod_summary": {"account": _account_dict(net_liq, 80_000.0)},
                    },
                )
            )

    return _seed


@pytest.fixture()
def seed_campaign():
    """Insert one campaign row (Task 2.3's shape) with optional CandidateRows.

    `leg_candidate_ids` populates the leg list; `seed_candidates` names which of those
    ids actually have a CandidateRow — the rest are the "pruned" legs that must still
    render with `known: false`.
    """

    def _seed(
        *,
        symbol: str = "NVDA",
        leg_candidate_ids: list[str] | None = None,
        seed_candidates: list[str] | None = None,
        status: str = "open",
        strategy: str = "cash_secured_put",
        right: str = "P",
        strike: float = 190.0,
        dte: int = 30,
        assigned: bool = False,
        adjusted_cost_basis: float | None = None,
        realized_stock_pnl: float | None = None,
        total_premium_collected: float = 0.0,
        total_debit_paid: float = 0.0,
        net_premium: float = 0.0,
        opened: date | None = None,
        closed_date: date | None = None,
    ) -> None:
        import uuid

        from src.storage.db import session_scope
        from src.storage.models import CampaignRow, CandidateRow

        with session_scope() as s:
            for cid in seed_candidates or []:
                s.add(
                    CandidateRow(
                        candidate_id=cid,
                        run_id="run-1",
                        strategy=strategy,
                        underlying=symbol,
                        right=right,
                        strike=strike,
                        expiry=date.today() + timedelta(days=dte),
                        payload={},
                    )
                )
            s.add(
                CampaignRow(
                    campaign_id=f"{symbol}-{uuid.uuid4().hex[:8]}",
                    symbol=symbol,
                    status=status,
                    opened_date=opened or (date.today() - timedelta(days=10)),
                    closed_date=closed_date if status == "closed" else None,
                    leg_candidate_ids=leg_candidate_ids or [],
                    total_premium_collected=total_premium_collected,
                    total_debit_paid=total_debit_paid,
                    net_premium=net_premium,
                    assigned=assigned,
                    adjusted_cost_basis=adjusted_cost_basis,
                    realized_stock_pnl=realized_stock_pnl,
                    payload={"first_strategy": strategy},
                )
            )

    return _seed


@pytest.fixture()
def seed_assigned_campaign():
    """Insert one open, assigned campaign with an adjusted cost basis — Task 2.2's
    adjusted-basis join and Task 2.3's leg rendering both read this shape.

    The payload records the assignment as ``mark_campaign_assigned`` does: 100 shares and a
    $650 premium from legs before the assigned one, so against an IBKR avg cost of 180 the
    whole-position basis is 180 − 650 / 100 = 173.50."""

    def _seed(
        *,
        symbol: str = "NVDA",
        assignment_price: float = 180.0,
        adjusted_basis: float = 173.50,
        leg_candidate_ids: list[str] | None = None,
        seed_candidates: list[str] | None = None,
        status: str = "open",
        strategy: str = "cash_secured_put",
    ) -> None:
        from src.storage.db import session_scope
        from src.storage.models import CampaignRow, CandidateRow

        ids = leg_candidate_ids or []
        with session_scope() as s:
            for cid in seed_candidates or []:
                s.add(
                    CandidateRow(
                        candidate_id=cid,
                        run_id="run-1",
                        strategy=strategy,
                        underlying=symbol,
                        right="P",
                        strike=190.0,
                        expiry=date.today() + timedelta(days=30),
                        payload={},
                    )
                )
            s.add(
                CampaignRow(
                    campaign_id=f"{symbol}-test01",
                    symbol=symbol,
                    status=status,
                    opened_date=date.today() - timedelta(days=10),
                    closed_date=date.today() if status == "closed" else None,
                    leg_candidate_ids=ids,
                    total_premium_collected=650.0,
                    total_debit_paid=0.0,
                    net_premium=650.0,
                    assigned=True,
                    adjusted_cost_basis=adjusted_basis,
                    realized_stock_pnl=None,
                    payload={
                        "first_strategy": strategy,
                        "assignment_price": assignment_price,
                        "assigned_shares": 100.0,
                        "prior_legs_premium": 650.0,
                    },
                )
            )

    return _seed


# Position builders: minimal PositionSnapshot-shaped dicts with every field the
# portfolio routes read. Defaults exercise the interesting rules (a short put
# worth counting, a non-trivial delta) so tests only override what they assert.


def _et_today() -> date:
    """The exchange-calendar today — the one clock the portfolio routes measure
    dte and horizon gates in (`routers/portfolio.py::_today_et`). A builder
    default seeded from the local clock disagrees with the route's ET clock by
    one day whenever the two calendars straddle midnight, silently dropping the
    position past a horizon gate the test did not intend to exercise."""
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/New_York")).date()


def short_put(
    *,
    symbol: str = "NVDA  260918 00190000P",
    strike: float = 100.0,
    contracts: int = 1,
    delta: float | None = -0.22,
    dte: int | None = 45,
    underlying: str = "NVDA",
    market_price: float | None = 2.10,
    expiry: date | None = None,
) -> dict[str, Any]:
    exp = expiry or (_et_today() + timedelta(days=dte if dte is not None else 45))
    return {
        "symbol": symbol,
        "sec_type": "OPT",
        "position": -float(contracts),
        "avg_cost": 3.25,
        "market_price": market_price,
        "market_value": None,
        "unrealized_pnl": 115.0,
        "right": "P",
        "strike": strike,
        "expiry": exp.isoformat(),
        "delta": delta,
        "underlying": underlying,
    }


def short_call(
    *,
    symbol: str = "NVDA  260918 00200000C",
    strike: float = 200.0,
    contracts: int = 1,
    delta: float | None = 0.30,
    dte: int | None = 45,
    underlying: str = "NVDA",
    market_price: float | None = 1.50,
    expiry: date | None = None,
) -> dict[str, Any]:
    exp = expiry or (_et_today() + timedelta(days=dte if dte is not None else 45))
    return {
        "symbol": symbol,
        "sec_type": "OPT",
        "position": -float(contracts),
        "avg_cost": 2.50,
        "market_price": market_price,
        "market_value": None,
        "unrealized_pnl": None,
        "right": "C",
        "strike": strike,
        "expiry": exp.isoformat(),
        "delta": delta,
        "underlying": underlying,
    }


def long_put(
    *,
    symbol: str = "AAPL  260918 0015000P",
    strike: float = 90.0,
    contracts: int = 1,
    underlying: str = "AAPL",
) -> dict[str, Any]:
    exp = (_et_today() + timedelta(days=45)).isoformat()
    return {
        "symbol": symbol,
        "sec_type": "OPT",
        "position": float(contracts),
        "avg_cost": 1.10,
        "market_price": 0.90,
        "market_value": None,
        "unrealized_pnl": None,
        "right": "P",
        "strike": strike,
        "expiry": exp,
        "delta": -0.15,
        "underlying": underlying,
    }


def stock(
    *,
    symbol: str = "NVDA",
    shares: float = 100.0,
    avg_cost: float = 180.0,
    market_price: float | None = 176.0,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "sec_type": "STK",
        "position": shares,
        "avg_cost": avg_cost,
        "market_price": market_price,
        "market_value": None,
        "unrealized_pnl": None,
    }


# ---------------------------------------------------------------------------
# P&L engine fixtures (P3-P4 M4 Tasks 4.3/4.4/4.7). Shared by the reporting
# builder tests and the wheel-scenario suite — one copy, beside the M2 Task 2.1
# fixtures, so a second copy in each test file cannot drift from this one.
# Same DB-isolation pattern as the M2 fixtures above: patch the storage engine
# to a tmp-file SQLite so seeds land in the DB build_legs reads.
# ---------------------------------------------------------------------------


def open_gate(day: date | None = None) -> None:
    """Store an open P7 gate row for *day* (today by default; Run 2 foundations Task 18).

    ``set_switch`` refuses the risk-adding values (``leveraged_entry``, ``leveraged_sleeve``,
    ``spreads_paper`` and ``index_1x`` set ``on``) while the stabilisation gate is shut, which is
    the default in a fresh test database: a test that turns one of them on opens the gate first.
    """
    from src.common.market_hours import today_et
    from src.engine.stabilisation import GateState
    from src.storage.stabilisation import save_gate_day

    save_gate_day(day or today_et(), GateState(True, ()), {})


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """An isolated trading DB; yields a session-maker scoped to it.

    Yields `session_scope` itself — tests call `with db() as s:` to seed, and pass
    `db` (the session-maker) to the reporting builders, whose `session` parameter
    is exactly that: a callable yielding a session.
    """
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()
    return dbmod.session_scope


@pytest.fixture()
def seed_leg(db):
    """Seed one option leg: CandidateRow + SELL/BUY FillRows, optionally a campaign.

    `sold`/`bought` are `(qty, price)` or `(qty, price, commission)` tuples — one FillRow
    each. `expiry_in_days` is relative to today (negative = already expired).
    `prune_candidate=True` skips the CandidateRow, simulating a pruned candidate whose
    fills survive. `days_held` overrides the natural opened→closed span (0 = same-day).
    `strike=None` seeds a candidate with no strike — collateral is unknown.
    """

    def _seed(
        *,
        candidate_id: str,
        sold: tuple[float, float] | tuple[float, float, float] | None = None,
        bought: tuple[float, float] | tuple[float, float, float] | None = None,
        expiry_in_days: int = 30,
        campaign_id: str | None = None,
        prune_candidate: bool = False,
        strike: float | None = 170.0,
        strategy: str = "cash_secured_put",
        right: str = "P",
        symbol: str = "NVDA",
        is_live: bool = False,
        days_held: int | None = None,
    ) -> None:
        from datetime import datetime, timedelta

        from sqlalchemy import select

        from src.storage.models import CampaignRow, CandidateRow, FillRow

        expiry = date.today() + timedelta(days=expiry_in_days)
        opened = datetime.now() - timedelta(days=(days_held if days_held is not None else 5))

        def _fills(spec, action):
            if spec is None:
                return []
            qty, price = spec[0], spec[1]
            commission = spec[2] if len(spec) > 2 else 1.0
            close_offset = days_held if days_held is not None else 1
            return [
                FillRow(
                    order_id=1,
                    candidate_id=candidate_id,
                    action=action,
                    filled_qty=qty,
                    avg_price=price,
                    commission=commission,
                    is_live=is_live,
                    filled_at=opened if action == "SELL" else opened + timedelta(days=close_offset),
                )
            ]

        with db() as s:
            if not prune_candidate:
                s.add(
                    CandidateRow(
                        candidate_id=candidate_id,
                        run_id="run-1",
                        strategy=strategy,
                        underlying=symbol,
                        right=right,
                        strike=strike if strike is not None else 0.0,
                        expiry=expiry,
                        payload={},
                    )
                )
            for f in _fills(sold, "SELL") + _fills(bought, "BUY"):
                s.add(f)
            if campaign_id is not None:
                existing = s.execute(
                    select(CampaignRow).where(CampaignRow.campaign_id == campaign_id)
                ).scalar_one_or_none()
                if existing is not None:
                    # Append to the existing campaign's leg list — one campaign, many legs.
                    leg_ids = list(existing.leg_candidate_ids or [])
                    if candidate_id not in leg_ids:
                        leg_ids.append(candidate_id)
                        existing.leg_candidate_ids = leg_ids
                else:
                    s.add(
                        CampaignRow(
                            campaign_id=campaign_id,
                            symbol=symbol,
                            status="open",
                            opened_date=opened.date(),
                            leg_candidate_ids=[candidate_id],
                            payload={"first_strategy": strategy},
                        )
                    )

    return _seed


@pytest.fixture()
def set_campaign(db):
    """Flip a seeded campaign's `assigned` flag — proves build_legs reads it, not a recompute."""

    def _set(campaign_id: str, *, assigned: bool) -> None:
        from sqlalchemy import select

        from src.storage.models import CampaignRow

        with db() as s:
            row = s.execute(
                select(CampaignRow).where(CampaignRow.campaign_id == campaign_id)
            ).scalar_one()
            row.assigned = assigned

    return _set


@pytest.fixture()
def seed_candidate_only(db):
    """Seed a CandidateRow with no fills — never a position, so never a leg."""

    def _seed(candidate_id: str, *, symbol: str = "NVDA") -> None:
        from datetime import timedelta

        from src.storage.models import CandidateRow

        with db() as s:
            s.add(
                CandidateRow(
                    candidate_id=candidate_id,
                    run_id="run-1",
                    strategy="cash_secured_put",
                    underlying=symbol,
                    right="P",
                    strike=170.0,
                    expiry=date.today() + timedelta(days=30),
                    payload={},
                )
            )

    return _seed


@pytest.fixture()
def snapshot_mark():
    """Build a PortfolioSnapshot carrying one OPT position (and optional STK position).

    The mark source `build_campaigns` reads — the same snapshot the portfolio page
    renders, so the two surfaces agree by construction.
    """

    def _make(
        *,
        underlying: str,
        strike: float,
        right: str,
        unrealized_pnl: float,
        stock_unrealized: float | None = None,
        expiry_in_days: int = 30,
    ):
        from datetime import timedelta

        from src.common.schemas import PortfolioSnapshot, PositionSnapshot

        positions = [
            PositionSnapshot(
                symbol=f"{underlying} OPT",
                sec_type="OPT",
                position=-1.0,
                avg_cost=1.50,
                market_price=1.05,
                unrealized_pnl=unrealized_pnl,
                right=right,  # type: ignore[arg-type]
                strike=strike,
                expiry=date.today() + timedelta(days=expiry_in_days),
                underlying=underlying,
            )
        ]
        if stock_unrealized is not None:
            positions.append(
                PositionSnapshot(
                    symbol=underlying,
                    sec_type="STK",
                    position=100.0,
                    avg_cost=170.0,
                    market_price=175.0,
                    unrealized_pnl=stock_unrealized,
                )
            )
        return PortfolioSnapshot(
            captured_at=datetime.now(UTC),
            source="monitor",
            positions=positions,
        )

    return _make


@pytest.fixture()
def seed_journal_day(db):
    """Insert one JournalRow for an arbitrary date with a configurable payload.

    The default payload carries a valid eod_summary account block (the same shape
    `seed_journal` writes); `payload=` overrides it entirely (e.g. a corrupt account
    for the unreadable-payload test), `realized_pnl=` sets the premium-cashflow column.
    """

    def _seed(
        entry_date: date,
        *,
        realized_pnl: float | None = 0.0,
        net_liq: float = 100_000.0,
        unrealized_pnl: float | None = 0.0,
        payload: dict | None = None,
    ) -> None:
        from src.storage.models import JournalRow

        if payload is None:
            payload = {
                "fills": [],
                "eod_summary": {"account": _account_dict(net_liq, 80_000.0)},
            }
        with db() as s:
            s.add(
                JournalRow(
                    entry_date=entry_date,
                    realized_pnl=realized_pnl,
                    unrealized_pnl=unrealized_pnl,
                    narrative=None,
                    payload=payload,
                )
            )

    return _seed


@pytest.fixture()
def seed_wheel_ledger(seed_leg):
    """Seed a closed-trade book AND a verdict-ledger row per leg, for the M4 cross-check.

    Two closed legs (one expired worthless, one bought back) so `reconcile()` has
    rows to settle and the ledger-vs-reporting-layer cross-check has both branches.
    """

    def _seed() -> None:
        from datetime import timedelta

        from src.claude.eval.ledger import record_verdicts
        from src.common.schemas import OptionRight, Strategy, VerdictRecord

        seed_leg(candidate_id="led1", sold=(1, 2.40, 1.30), expiry_in_days=-3, strike=170.0)
        seed_leg(
            candidate_id="led2",
            sold=(1, 1.50, 1.10),
            bought=(1, 0.90, 0.90),
            expiry_in_days=-10,
            strike=175.0,
        )

        records = [
            VerdictRecord(
                candidate_id="led1",
                run_id="run1",
                scan_date=date.today() - timedelta(days=40),
                underlying="NVDA",
                strategy=Strategy.CASH_SECURED_PUT,
                right=OptionRight.PUT,
                strike=170.0,
                expiry=date.today() - timedelta(days=3),
                dte=30,
                signals={"blended_score": 80, "iv_rank": 55, "delta": 0.28, "vrp": 4},
                claude_recommendation="sell",
                claude_priority=1,
                claude_confidence=0.7,
                claude_rationale="because",
                baseline_recommendation="sell",
                baseline_rank=1,
                baseline_score=80.0,
            ),
            VerdictRecord(
                candidate_id="led2",
                run_id="run1",
                scan_date=date.today() - timedelta(days=40),
                underlying="NVDA",
                strategy=Strategy.CASH_SECURED_PUT,
                right=OptionRight.PUT,
                strike=175.0,
                expiry=date.today() - timedelta(days=10),
                dte=30,
                signals={"blended_score": 75, "iv_rank": 50, "delta": 0.30, "vrp": 3},
                claude_recommendation="sell",
                claude_priority=2,
                claude_confidence=0.6,
                claude_rationale="because",
                baseline_recommendation="sell",
                baseline_rank=2,
                baseline_score=75.0,
            ),
        ]
        record_verdicts(records)

    return _seed


@pytest.fixture()
def seed_closed_ledger_rows(client):  # noqa: ARG001 - binds storage engine to the client's DB
    """Write `n` closed verdict-ledger rows spanning the blended-score bands (P3-P4 M6 Task 6.1).

    Alternates win/loss and sell/skip so the report's buckets, correlations, and the route's
    agreement figure all have real spread. `offset_days` sets how many days ago `outcome_date`
    falls, and namespaces candidate_id, so a test can call this twice to build two date cohorts
    for a since/until window test without the second call's upsert clobbering the first.
    """

    def _seed(*, n: int = 10, offset_days: int = 1) -> None:
        from src.claude.eval.ledger import record_verdicts
        from src.common.schemas import OptionRight, Strategy, VerdictOutcome, VerdictRecord

        records = []
        for i in range(n):
            win = i % 2 == 0
            score = 55.0 + (i % 5) * 10.0
            records.append(
                VerdictRecord(
                    candidate_id=f"score-{offset_days}-{i}",
                    run_id="run-score",
                    scan_date=date.today() - timedelta(days=offset_days + 30),
                    underlying="NVDA",
                    strategy=Strategy.CASH_SECURED_PUT,
                    right=OptionRight.PUT,
                    strike=170.0,
                    expiry=date.today() - timedelta(days=offset_days),
                    dte=30,
                    signals={
                        "blended_score": score,
                        "iv_rank": 50.0 + i,
                        "delta": 0.25,
                        "vrp": 3.0,
                        "prob_otm": 0.7,
                        "roc_pct": 2.0,
                        "scores": {
                            "iv": score,
                            "technical": score - 5,
                            "fundamental": score - 10,
                            "liquidity": score + 5,
                            "assignment_safety": score,
                            "sentiment": score - 2,
                        },
                    },
                    claude_recommendation="sell" if win else "skip",
                    claude_priority=1,
                    claude_confidence=0.7,
                    claude_rationale="because",
                    baseline_recommendation="sell",
                    baseline_rank=1,
                    baseline_score=score,
                    agreement=win,
                    outcome=(VerdictOutcome.EXPIRED_WORTHLESS if win else VerdictOutcome.ASSIGNED),
                    outcome_date=date.today() - timedelta(days=offset_days),
                    realized_pnl=150.0 if win else -50.0,
                    filled=True,
                )
            )
        record_verdicts(records)

    return _seed


# ---------------------------------------------------------------------------
# API + storage on one file (P3-P4 M5). The M4 `db` fixture points the storage
# engine at `tmp_path/t.db` while the `client` fixture's API reads
# `tmp_path/income_system.db` — two different files, invisible as long as the
# reporting builders are called with `db` directly (M4's tests never cross the
# boundary). The M5 route tests DO cross it: `seed_leg` writes through the
# storage engine and `/pnl/ledger` reads through the API's read-only engine.
# These fixtures put both engines on one file, then reuse `seed_leg` unchanged —
# no second copy of any seed can drift.
# ---------------------------------------------------------------------------


@pytest.fixture()
def api_db(monkeypatch, tmp_path, client):
    """The storage session-maker, bound to the same DB the API client reads.

    The M4 `db` fixture above points the storage engine at a private `t.db`
    while the `client` fixture's API reads `income_system.db` — two different
    files, invisible while the reporting builders were called with `db`
    directly (M4's tests never cross the boundary) but wrong the moment an M5
    route test does: `seed_leg` writes through the storage engine and
    `/pnl/*` reads through the API's read-only engine. This fixture rebinds
    the storage engine to the client's `income_system.db` (already
    initialised by the `client` fixture) and yields `session_scope` exactly
    like the M4 fixture, so `seed_leg` and friends work unchanged beside a
    live TestClient. Tests that need both sides request `api_db` explicitly
    in place of `db`.
    """
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(
        Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 'income_system.db'}"
    )
    dbmod.init_db()
    return dbmod.session_scope


@pytest.fixture()
def seed_wheel(seed_leg):
    """A three-leg wheel across two symbols: one campaigned, one campaign-less
    (synthetic thread), one on another symbol. The M5 route tests' shared shape."""

    def _seed() -> None:
        seed_leg(
            candidate_id="w1",
            sold=(1, 1.5, 1.0),
            bought=(1, 0.5, 1.0),
            campaign_id="NVDA-wheel",
            expiry_in_days=-3,
        )
        seed_leg(candidate_id="w2", sold=(1, 2.0, 1.0), expiry_in_days=-2)
        seed_leg(candidate_id="w3", sold=(1, 1.0, 1.0), symbol="AAPL", expiry_in_days=-1)

    return _seed


@pytest.fixture(autouse=True)
def _forbid_real_gateway_restart(monkeypatch):
    """Never let a test run launchctl or signal a real process group.

    ``src/ops/gateway_control.py`` restarts the operator's actual IB Gateway. On 2026-10-02 an
    intraday-loop test that fed an Error 10197 probe through the loop — without mocking the
    restarter — restarted the live Gateway twice mid-session. Tests that exercise the
    restarter inject their own fakes (``run=``/``killpg=``); anything that reaches the real
    OS boundary fails loudly instead.
    """
    import src.ops.gateway_control as gc

    def _refuse(*args, **kwargs):
        raise AssertionError(f"test tried to touch the real Gateway: {args!r}")

    monkeypatch.setattr(gc, "_run_cmd", _refuse)
    monkeypatch.setattr(gc, "_killpg", _refuse)


@pytest.fixture(autouse=True)
def _plugged_in(monkeypatch):
    """No test reads this Mac's real power source: a suite run on battery must not change what
    the watchdog's checks report. ``tests/test_host_power.py`` puts its own output in."""
    import src.ops.host_power as host_power

    monkeypatch.setattr(host_power, "_run_pmset", lambda: "Now drawing from 'AC Power'\n")


@pytest.fixture(autouse=True)
def _blank_flex_secrets(monkeypatch):
    """Keep the test session network-isolated from the IBKR Flex Web Service (Task 10, F9b).

    A developer's real .env may carry a live IBKR_FLEX_TOKEN/IBKR_FLEX_QUERY_ID. get_config()
    is a process-wide @lru_cache(maxsize=1), so without this, any test that reaches
    run_flex_pull — directly, via the EOD orchestrator's step 7b, or via
    scripts.ledger_flex_pull — could make a real HTTP request against IBKR using those
    credentials. Blank both env vars and drop the cached Config so every test sees Flex as
    unconfigured unless it explicitly monkeypatches its own token/query id back in.
    """
    from src.common.config import get_config

    monkeypatch.setenv("IBKR_FLEX_TOKEN", "")
    monkeypatch.setenv("IBKR_FLEX_QUERY_ID", "")
    get_config.cache_clear()
    yield
    get_config.cache_clear()


@pytest.fixture(autouse=True)
def _isolate_news_db(tmp_path, monkeypatch):
    """Never let a test read or write the operator's real data/news.db.

    src/analytics/sentiment.py reads the news store first (news plan Task 25), so without this
    test_sentiment would score whatever the news service last collected. Both engines point at
    a per-test path that does not exist; the read-only reader then yields None ("no news").
    ``news_db`` re-points them at a created schema for tests that need a store.
    """
    import src.news.store.readonly as ro
    import src.news.store.session as rw

    absent = tmp_path / "no-news.db"
    monkeypatch.setattr(rw, "_engine", None)
    monkeypatch.setattr(rw, "_SessionLocal", None)
    monkeypatch.setattr(rw, "_resolve_url", lambda: f"sqlite:///{absent}")
    ro.reset_engine()
    monkeypatch.setattr(ro, "_resolve_path", lambda: str(absent))
    yield
    ro.reset_engine()


@pytest.fixture()
def news_db(tmp_path, monkeypatch):
    """An isolated data/news.db for src.news tests (both the rw and ro engines)."""
    import src.news.store.readonly as ro
    import src.news.store.session as rw

    path = tmp_path / "news.db"
    monkeypatch.setattr(rw, "_engine", None)
    monkeypatch.setattr(rw, "_SessionLocal", None)
    monkeypatch.setattr(rw, "_resolve_url", lambda: f"sqlite:///{path}")
    ro.reset_engine()
    monkeypatch.setattr(ro, "_resolve_path", lambda: str(path))
    rw.init_news_db()
    yield path
    ro.reset_engine()


@pytest.fixture(autouse=True)
def _no_real_contract_cache(monkeypatch):
    """No test may read or write data/contracts.db: the process-wide cache starts "failed", so
    get_contract_cache() returns None. Tests that exercise the cache build a ContractCache on
    tmp_path and pass it explicitly (or reset these two attributes themselves)."""
    import src.ibkr.contract_cache as cc

    monkeypatch.setattr(cc, "_CACHE", None)
    monkeypatch.setattr(cc, "_CACHE_FAILED", True)


def seed_net_liq_high(value: float, days_ago: int = 0) -> None:
    """One monitor snapshot of ``value`` net liquidation ``days_ago`` days back, the reference
    the drawdown breaker reads (``portfolio_snapshots.window_high_net_liq``)."""
    from datetime import UTC, datetime, timedelta

    from src.storage.db import session_scope
    from src.storage.models import PortfolioSnapshotRow

    with session_scope() as s:
        s.add(
            PortfolioSnapshotRow(
                captured_at=datetime.now(UTC) - timedelta(days=days_ago),
                source="monitor",
                account=_account_dict(value, 80_000.0),
                positions=[],
            )
        )


@pytest.fixture
def aapl_on_the_tight_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold AAPL to the ordinary (tight) spread caps, as every name was before the liquidity tiers
    (2026-12-23): the tests that pin the 10% / 8% / 10% numbers on AAPL ask for this."""
    from src.common.config import get_config

    cfg = get_config()
    block = {**cfg.risk["liquidity"], "tight_symbols": ["QQQ", "AAPL"]}
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "liquidity": block})
