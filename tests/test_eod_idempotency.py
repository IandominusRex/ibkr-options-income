"""A repeated EOD run must not silently skip reconciliation and tomorrow's baseline.

`_write_journal` used to do a bare `session.add(JournalRow(...))`. `JournalRow` carries
`UniqueConstraint("entry_date")`, and `session_scope` rolls back and re-raises — so a second
EOD run on the same ET day raised `IntegrityError` at step 6, and the reconciler, assignment
auto-detection, and `save_position_snapshot` (step 6b) never ran. These tests pin the fix:
the journal write upserts, and a repeated `run()` still reaches step 6b.

Fixtures mirror tests/test_eod.py's `isolated_db` (in-process SQLite wired into
`src.storage.db`) rather than building a second harness from scratch.
"""

from __future__ import annotations

import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.common.schemas import AccountSnapshot, EODSummary
from src.storage.models import JournalRow

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_account(nlv: float = 100_000.0) -> AccountSnapshot:
    return AccountSnapshot(
        account="DU123456",
        net_liquidation=nlv,
        total_cash=50_000.0,
        buying_power=80_000.0,
        maintenance_margin=5_000.0,
        excess_liquidity=75_000.0,
    )


def await_eod_run(eod_env) -> None:
    """Run the real EOD orchestrator synchronously, for tests that aren't themselves async.

    `eod_env` is the (patched) `src.orchestrator.eod_report` module — see the fixture below.
    """
    asyncio.run(eod_env.run())


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Isolated in-process SQLite DB wired into src.storage.db.

    Mirrors tests/test_eod.py's `isolated_db` fixture — kept as a local copy rather than
    imported, since this file also builds a `session` and an `eod_env` on top of it.
    """
    import src.storage.db as _db_mod
    from src.storage.models import Base

    db_url = f"sqlite:///{tmp_path / 'eod_idempotency.db'}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(_db_mod, "_engine", engine)
    monkeypatch.setattr(_db_mod, "_SessionLocal", Session)
    return Session


@pytest.fixture()
def session(db):
    """A live session on the isolated `db`, for reading rows back directly in assertions."""
    s = db()
    yield s
    s.close()


@pytest.fixture()
def an_eod_summary():
    """Factory for a valid EODSummary, overriding only what a given test cares about."""

    def _make(*, entry_date: date, **overrides: object) -> EODSummary:
        defaults: dict = dict(
            date=entry_date,
            realized_pnl=142.50,
            unrealized_pnl=-320.0,
            unrealized_pnl_delta=-85.0,
            fills_today=2,
            open_positions=3,
            net_delta_exposure=-0.28,
            account=_make_account(),
            top_movers=["AAPL", "SPY"],
            tomorrow_watchlist=["AAPL", "SPY", "NVDA"],
        )
        defaults.update(overrides)
        return EODSummary(**defaults)  # type: ignore[arg-type]

    return _make


@pytest.fixture()
def eod_env(db, monkeypatch):
    """Patch every IBKR/network/Claude/Telegram touchpoint in `eod_report.run()` so the real
    orchestrator can be driven end-to-end against the isolated `db`, twice in a row, without
    touching IBKR, yfinance, the Claude CLI, Telegram, or the on-disk production DB backup.

    Deliberately leaves `reconcile` and `save_position_snapshot` unpatched — the test that
    needs them patches those two itself, to assert they are reached on the second run.
    """
    from src.orchestrator import eod_report

    class _FakeConnection:
        """Stands in for IBKRConnection's async-context-manager protocol."""

        def __init__(self, role: str) -> None:
            self.role = role

        async def __aenter__(self):
            return MagicMock(name="ib")

        async def __aexit__(self, *exc_info: object) -> bool:
            return False

    monkeypatch.setattr(eod_report, "IBKRConnection", _FakeConnection)
    monkeypatch.setattr(eod_report, "get_positions", lambda ib: [])
    monkeypatch.setattr(
        eod_report, "get_account_snapshot_async", AsyncMock(return_value=_make_account())
    )
    monkeypatch.setattr(
        eod_report, "enrich_positions_with_greeks_async", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(eod_report, "_append_daily_iv", AsyncMock(return_value=None))
    monkeypatch.setattr(eod_report, "_append_daily_prices", AsyncMock(return_value=None))
    monkeypatch.setattr(eod_report, "write_journal_narrative", lambda summary: "narrative")
    monkeypatch.setattr(eod_report, "_send_eod_telegram", AsyncMock(return_value=None))
    # backup_database resolves its own DB path from get_config() rather than the patched
    # engine above — left unpatched it would back up the real on-disk system of record.
    monkeypatch.setattr("src.storage.maintenance.backup_database", lambda *a, **k: None)
    monkeypatch.setattr("src.storage.maintenance.backup_all_stores", lambda *a, **k: [])
    return eod_report


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_a_repeated_journal_write_upserts_rather_than_raising(db, session, an_eod_summary) -> None:
    from src.orchestrator.eod_report import _write_journal

    summary = an_eod_summary(entry_date=date(2026, 9, 9), unrealized_pnl=100.0)
    _write_journal(summary, "first narrative", [1])

    summary_again = an_eod_summary(entry_date=date(2026, 9, 9), unrealized_pnl=250.0)
    _write_journal(summary_again, "second narrative", [1, 2])  # must not raise

    rows = session.query(JournalRow).filter_by(entry_date=date(2026, 9, 9)).all()
    assert len(rows) == 1
    assert rows[0].unrealized_pnl == 250.0
    assert rows[0].narrative == "second narrative"
    assert rows[0].payload["fills"] == [1, 2]


def test_a_repeated_eod_run_still_reconciles_and_snapshots(db, eod_env) -> None:
    """The real defect: step 6 raised, so steps 6b never ran, so the day was never reconciled."""
    with (
        patch("src.orchestrator.eod_report.reconcile") as reconcile,
        patch("src.orchestrator.eod_report.save_position_snapshot") as snapshot,
    ):
        await_eod_run(eod_env)  # first run
        await_eod_run(eod_env)  # second run, same ET day

    assert reconcile.call_count == 2
    assert snapshot.call_count == 2


def test_the_sizing_record_is_resolved_at_eod_and_a_failure_does_not_stop_the_day(
    db, eod_env
) -> None:
    """The counterfactual record is valued once a day, after the ledger is reconciled; if that
    raises, the rest of the day (the reconciler, tomorrow's baseline) still ran."""
    with (
        patch("src.orchestrator.eod_report.resolve_actions", side_effect=RuntimeError("boom")) as r,
        patch("src.orchestrator.eod_report.reconcile") as reconcile,
        patch("src.orchestrator.eod_report.save_position_snapshot") as snapshot,
    ):
        await_eod_run(eod_env)

    assert r.call_count == 1
    assert reconcile.call_count == 1 and snapshot.call_count == 1


def test_created_at_survives_an_upsert(db, session, an_eod_summary) -> None:
    from src.orchestrator.eod_report import _write_journal

    _write_journal(an_eod_summary(entry_date=date(2026, 9, 9)), "first", [])
    original = session.query(JournalRow).filter_by(entry_date=date(2026, 9, 9)).one().created_at

    _write_journal(an_eod_summary(entry_date=date(2026, 9, 9)), "second", [])
    assert (
        session.query(JournalRow).filter_by(entry_date=date(2026, 9, 9)).one().created_at
        == original
    )


def test_a_different_date_creates_a_second_row(db, session, an_eod_summary) -> None:
    from src.orchestrator.eod_report import _write_journal

    _write_journal(an_eod_summary(entry_date=date(2026, 9, 9)), "a", [])
    _write_journal(an_eod_summary(entry_date=date(2026, 9, 10)), "b", [])
    assert session.query(JournalRow).count() == 2


def test_eod_step_7b_calls_run_flex_pull(db, eod_env) -> None:
    """The EOD step (7b) pulls the trade ledger's Flex statement (Task 10, F9b)."""
    with patch("src.ledger.flex.run_flex_pull") as flex_pull:
        await_eod_run(eod_env)

    flex_pull.assert_called_once_with()


def test_eod_swallows_a_flex_pull_failure(db, eod_env, caplog) -> None:
    """A broken Flex pull is logged and never fails (or truncates) the EOD report."""
    with patch("src.ledger.flex.run_flex_pull", side_effect=RuntimeError("boom")):
        await_eod_run(eod_env)  # must not raise

    assert "trade-ledger Flex pull failed" in caplog.text


# ---------------------------------------------------------------------------
# Task 25 (audit O2-F01, A6-F02): the sessions a killed or skipped EOD missed get their decision
# episodes recorded by the next run, and the EOD message names them.
# ---------------------------------------------------------------------------


def _complete_on(stamp: str) -> None:
    from src.storage.system_settings import EOD_COMPLETED_KEY, set_setting

    set_setting(EOD_COMPLETED_KEY, stamp)


def test_missed_sessions_get_their_episodes_recorded(db, eod_env, monkeypatch) -> None:
    monkeypatch.setattr(eod_env, "_today_et", lambda: date(2026, 12, 14))  # a Monday
    _complete_on("2026-12-09T21:16:00+00:00")  # Wednesday's run was the last to finish
    with patch("src.orchestrator.eod_report.record_episodes") as record:
        await_eod_run(eod_env)

    # The five sessions before today (7-11 Dec; Thursday and Friday were the missed ones, the
    # weekend is not a session), then today.
    assert [c.args[0] for c in record.call_args_list] == [
        date(2026, 12, 7),
        date(2026, 12, 8),
        date(2026, 12, 9),
        date(2026, 12, 10),
        date(2026, 12, 11),
        date(2026, 12, 14),
    ]


def test_the_eod_records_the_last_five_sessions(db, eod_env, monkeypatch) -> None:
    """MM-5: with nothing missed, the EOD still records the five sessions before today (a
    holiday is not a session), then today; a session older than that is the backfill script's."""
    monkeypatch.setattr(eod_env, "_today_et", lambda: date(2026, 12, 28))  # Monday after Christmas
    _complete_on("2026-12-24T21:16:00+00:00")  # Thursday the 24th (early close) finished
    with patch("src.orchestrator.eod_report.record_episodes") as record:
        await_eod_run(eod_env)
    # Fri 25 Dec is a holiday: the sessions back are 24, 23, 22, 21, 18 Dec.
    assert [c.args[0] for c in record.call_args_list] == [
        date(2026, 12, 18),
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 28),
    ]


def test_a_failed_catch_up_day_does_not_stop_the_rest(db, eod_env, monkeypatch) -> None:
    monkeypatch.setattr(eod_env, "_today_et", lambda: date(2026, 12, 14))
    _complete_on("2026-12-09T21:16:00+00:00")
    with patch(
        "src.orchestrator.eod_report.record_episodes",
        side_effect=[RuntimeError("boom"), 0, 0, 0, 0, 0],
    ) as record:
        await_eod_run(eod_env)
    assert record.call_count == 6


def test_the_eod_message_names_the_missed_sessions(db, eod_env, monkeypatch) -> None:
    monkeypatch.setattr(eod_env, "_today_et", lambda: date(2026, 12, 14))
    _complete_on("2026-12-09T21:16:00+00:00")
    with patch("src.orchestrator.eod_report.record_episodes"):
        await_eod_run(eod_env)

    gate_lines = eod_env._send_eod_telegram.call_args.args[2]
    line = next(x for x in gate_lines if "Missed session" in x)
    assert "Thu 10 Dec" in line and "Fri 11 Dec" in line
    assert "not reconstructed" in line


def test_a_clean_run_adds_no_missed_line(db, eod_env, monkeypatch) -> None:
    from src.orchestrator.eod_report import last_sessions

    monkeypatch.setattr(eod_env, "_today_et", lambda: date(2026, 12, 14))
    _complete_on("2026-12-11T21:16:00+00:00")  # Friday finished: the weekend is no miss
    with patch("src.orchestrator.eod_report.record_episodes") as record:
        await_eod_run(eod_env)
    # Nothing missed, but the five sessions before today are looked at again (idempotent).
    assert [c.args[0] for c in record.call_args_list] == [
        *sorted(last_sessions(date(2026, 12, 14))),
        date(2026, 12, 14),
    ]
    gate_lines = eod_env._send_eod_telegram.call_args.args[2]
    assert not any("Missed session" in x for x in gate_lines)
