"""The stored check results behind the watchlist row's "n of m checks pass" (2026-12-30: the table
existed since P1 and nothing had ever written to it, so the row always read "no data")."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.research.checks import store as checks_store
from src.research.checks.engine import CheckResult, CheckState
from src.research.checks.payload import CategoryPayload, ChecksPayload
from src.research.store.models import CheckResultRow, QuoteRow, SymbolRow
from src.research.store.session import init_research_db, research_session

T0 = datetime(2026, 12, 29, 6, 0, tzinfo=UTC)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "src.research.store.session._resolve_url",
        lambda: f"sqlite:///{(tmp_path / 'research.db').as_posix()}",
    )
    monkeypatch.setattr("src.research.store.session._engine", None)
    init_research_db()
    with research_session() as s:
        s.add(SymbolRow(symbol="AAPL", cik="0000320193", name="Apple Inc."))


def _payload(**states: tuple[CheckState, float | None]) -> ChecksPayload:
    checks = [
        CheckResult(id=k, category="value", statement=k, state=st, actual=a)
        for k, (st, a) in states.items()
    ]
    return ChecksPayload(
        categories=[
            CategoryPayload(
                category="value",
                passed=0,
                failed=0,
                unknown=0,
                evaluable=0,
                total=len(checks),
                checks=checks,
            )
        ]
    )


def test_the_summary_counts_what_was_stored(db) -> None:
    checks_store.save_checks(
        "AAPL",
        _payload(
            a=(CheckState.PASS, 1.0),
            b=(CheckState.FAIL, 2.0),
            c=(CheckState.UNKNOWN, None),
            d=(CheckState.NOT_APPLICABLE, None),
        ),
        now=T0,
    )
    with research_session() as s:
        assert checks_store.checks_summary(s, "AAPL") == {"passed": 1, "evaluable": 2, "unknown": 1}
        assert checks_store.checks_summary(s, "MSFT") == {"passed": 0, "evaluable": 0, "unknown": 0}


def test_an_unchanged_check_keeps_its_time_and_a_dropped_one_goes(db) -> None:
    """The AI summary's cache key is the newest ``computed_at``: a page view that recomputes the
    same numbers must not move it."""
    checks_store.save_checks(
        "AAPL", _payload(a=(CheckState.PASS, 1.0), b=(CheckState.PASS, 1.0)), now=T0
    )
    later = T0 + timedelta(hours=1)
    checks_store.save_checks("AAPL", _payload(a=(CheckState.PASS, 1.0)), now=later)
    with research_session() as s:
        (row,) = s.query(CheckResultRow).all()
        assert (row.check_id, row.computed_at) == ("a", T0.replace(tzinfo=None))
    checks_store.save_checks("AAPL", _payload(a=(CheckState.FAIL, 0.5)), now=later)
    with research_session() as s:
        (row,) = s.query(CheckResultRow).all()
        assert (row.state, row.computed_at) == ("FAIL", later.replace(tzinfo=None))


def _quiet_sections(monkeypatch) -> None:
    for name in ("_technicals", "_sentiment", "_news"):
        monkeypatch.setattr(f"src.research.ingest.materialize.{name}", lambda symbol: None)
    monkeypatch.setattr(
        "src.research.ingest.materialize._checks_metrics",
        lambda symbol, fin, price, *, is_etf: {"pe": 10.0},
    )


def test_opening_a_stock_page_stores_its_checks(db, monkeypatch) -> None:
    from src.research.ingest import materialize as m

    _quiet_sections(monkeypatch)
    monkeypatch.setattr(m, "ingest_fundamentals", lambda symbol, cik: None)
    with research_session() as s:
        s.add(QuoteRow(symbol="AAPL", price=200.0, as_of=T0.replace(tzinfo=None)))
    result = m.materialize("AAPL")
    assert result.checks is not None
    with research_session() as s:
        stored = s.query(CheckResultRow).count()
    assert stored == sum(len(c.checks) for c in result.checks.categories) > 0


def test_a_failed_save_never_costs_the_page(db, monkeypatch) -> None:
    from src.research.ingest import materialize as m

    _quiet_sections(monkeypatch)
    monkeypatch.setattr(m, "ingest_fundamentals", lambda symbol, cik: None)

    def boom(*a, **k):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(m, "save_checks", boom)
    assert m.materialize("AAPL").checks is not None


def test_the_nightly_refresh_stores_checks_without_asking_the_sec(db, monkeypatch) -> None:
    from src.research.ingest import materialize as m
    from src.research.ingest.quotes import refresh_warm_checks

    _quiet_sections(monkeypatch)

    def no_fetch(*a, **k):
        raise AssertionError("the nightly checks read the cache only")

    monkeypatch.setattr(m, "ingest_fundamentals", no_fetch)
    monkeypatch.setattr("src.research.ingest.quotes.refresh_quote_for", no_fetch)
    assert refresh_warm_checks(["AAPL", "NOPE"]) == 1
    with research_session() as s:
        assert {r.symbol for r in s.query(CheckResultRow)} == {"AAPL"}
