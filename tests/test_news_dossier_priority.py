"""Mastermind B1 Task 11 (ruling R-C7): in the dossier queue an event within 10 days comes before
a researched name and before the count of reasons."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import src.news.dossier as D
from src.common.schemas import DossierFact, TickerDossier
from src.news.store.models import EarningsEventRow
from src.news.store.session import news_session

TODAY = date(2026, 11, 24)


def test_held_then_event_within_ten_days_then_researched(monkeypatch) -> None:
    monkeypatch.setattr(D, "held_underlyings", lambda: {"HELD"})
    items = [
        ("ZMANY", ["new", "profile", "news"]),  # most reasons, nothing else
        ("RES", ["researched"]),
        ("EARN", ["news"]),
        ("HELD", ["news"]),
        ("DIV", ["news"]),
    ]
    got = [n for n, _ in D.order_due(items, near={"EARN", "DIV"})]
    assert got == ["HELD", "DIV", "EARN", "RES", "ZMANY"]


def test_the_old_order_is_unchanged_without_events(monkeypatch) -> None:
    monkeypatch.setattr(D, "held_underlyings", lambda: {"ZZZ"})
    items = [
        ("AAA", ["new", "profile"]),
        ("BBB", ["researched"]),
        ("ZZZ", ["news"]),
        ("CCC", ["news"]),
    ]
    assert [n for n, _ in D.order_due(items)] == ["ZZZ", "BBB", "AAA", "CCC"]


def _dossier(symbol: str, *facts: tuple[str, str]) -> TickerDossier:
    return TickerDossier(
        symbol=symbol,
        version="v",
        facts_at=datetime(2026, 11, 24, tzinfo=UTC),
        kind="stock",
        health="ok",
        facts=[
            DossierFact(id=f"{symbol}:F{i}", label=a, display=b)
            for i, (a, b) in enumerate(facts, 1)
        ],
    )


def test_events_within_ten_days_reads_earnings_and_a_dossier_ex_dividend(news_db) -> None:
    with news_session() as s:
        for sym, days in (("NEAR", 4), ("FAR", 25)):
            s.add(
                EarningsEventRow(symbol=sym, report_date=TODAY + timedelta(days=days), timing="amc")
            )

    latest = {
        "DIVY": _dossier("DIVY", ("Ex-dividend", f"{TODAY + timedelta(days=6):%Y-%m-%d}")),
        "DIVFAR": _dossier("DIVFAR", ("Ex-dividend", f"{TODAY + timedelta(days=40):%Y-%m-%d}")),
        "PLAIN": _dossier("PLAIN", ("Regime index", "SPY")),
    }
    with news_session() as s:
        near = D.events_within(s, ["NEAR", "FAR", "DIVY", "DIVFAR", "PLAIN"], latest, TODAY)
    assert near == {"NEAR", "DIVY"}
