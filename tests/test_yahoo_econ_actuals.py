"""Yahoo's economic calendar as the second source of US actuals (2026-12-30).

Nasdaq's calendar stopped answering on 2026-12-16 and every release after it had no figure. The
rows below are what ``yfinance`` returned on 2026-12-30 for the releases of 23 December 2026."""

from __future__ import annotations

import math
from datetime import date, datetime

import pandas as pd
import pytest

import src.data.yahoo_econ_backend as yb
from src.data.breaker import CircuitBreaker
from src.data.protocols import EconActualItem
from src.news.collectors import actual_row
from src.news.playbook import load_playbook
from src.news.store.models import EconEventRow

DAY = date(2026, 12, 23)
NAN = math.nan


def _frame(*rows: tuple) -> pd.DataFrame:
    cols = ["Event", "Region", "Event Time", "For", "Actual", "Expected", "Last", "Revised"]
    df = pd.DataFrame(rows, columns=cols)
    df["Event Time"] = pd.to_datetime(df["Event Time"], utc=True)
    return df.set_index("Event")


PCE = ("Core PCE Price Index MM *", "US", "2026-12-23 13:30", "Nov", 0.20, NAN, 0.30, NAN)
GDP = ("GDP Final", "US", "2026-12-23 13:30", "Q3", 4.30, NAN, 4.30, NAN)


@pytest.fixture()
def serve(monkeypatch):
    asked: list[date] = []

    def _serve(*rows: tuple) -> list[date]:
        def fetch(day: date) -> pd.DataFrame:
            asked.append(day)
            return _frame(*rows)

        monkeypatch.setattr(yb, "_fetch_day", fetch)
        return asked

    breaker = CircuitBreaker("yahoo-econ-test", threshold=100)
    monkeypatch.setattr(yb, "get_breaker", lambda name: breaker)
    monkeypatch.setattr(yb, "_warned_at", None)
    return _serve


def _event(title: str, previous: str | None, at: str = "2026-12-23 13:30") -> EconEventRow:
    pb = load_playbook()
    entry = pb.match(title)
    return EconEventRow(
        event_key=title,
        title=title,
        playbook_key=entry.key if entry else None,
        scheduled_at=datetime.fromisoformat(at),
        impact="High",
        previous=previous,
    )


def test_a_mapped_release_reads_in_the_schedules_own_title_and_unit(serve) -> None:
    serve(
        PCE,
        GDP,
        ("Non-Farm Payrolls", "US", "2026-12-23 13:30", "Dec", -6.0, NAN, 165.0, NAN),
        ("Initial Jobless Clm *", "US", "2026-12-23 13:30", "Dec", 181.0, NAN, 190.0, NAN),
        ("Consumer Confidence*", "US", "2026-12-23 15:00", "Dec", 92.2, NAN, 103.3, 102.4),
    )
    got = {r.title: r for r in yb.YahooEconActualsProvider().actuals(DAY)}
    assert got["Core PCE Price Index m/m"].actual == "0.2%"
    assert got["Core PCE Price Index m/m"].previous == "0.3%"
    assert got["Core PCE Price Index m/m"].et_time == "08:30"
    assert got["Final GDP q/q"].actual == "4.3%"
    assert got["Non-Farm Employment Change"].actual == "-6K"
    assert got["Unemployment Claims"].actual == "181K"
    conf = got["CB Consumer Confidence"]
    assert (conf.actual, conf.previous, conf.revised, conf.et_time) == (
        "92.2",
        "103.3",
        "102.4",
        "10:00",
    )
    assert all(r.check_previous for r in got.values())


def test_unmapped_foreign_and_unreleased_rows_are_left_out(serve) -> None:
    serve(
        ("GDP Deflator Final", "US", "2026-12-23 13:30", "Q3", 2.0, NAN, 1.8, NAN),
        ("CPI MM, SA", "GB", "2026-12-23 07:00", "Nov", 0.4, NAN, 0.3, NAN),
        ("CPI MM, SA", "US", "2026-12-23 13:30", "Nov", NAN, NAN, 0.3, NAN),
    )
    rows = yb.YahooEconActualsProvider().actuals(DAY)
    assert [(r.title, r.actual) for r in rows] == [("CPI m/m", None)]


def test_a_failed_read_is_no_data(monkeypatch, serve, caplog) -> None:
    def boom(day: date) -> pd.DataFrame:
        raise OSError("no route")

    monkeypatch.setattr(yb, "_fetch_day", boom)
    assert yb.YahooEconActualsProvider().actuals(DAY) == []
    assert "no route" in caplog.text


def test_a_figure_is_used_only_when_its_last_reading_is_the_schedules(serve) -> None:
    """The title map cannot drift in silence: a row whose previous reading is not the one the
    schedule gives is another series (or another unit) and answers nothing."""
    pb = load_playbook()
    serve(PCE)
    rows = yb.YahooEconActualsProvider().actuals(DAY)
    found = actual_row(_event("Core PCE Price Index m/m", "0.3%"), "08:30", rows, pb)
    assert found is not None and found.actual == "0.2%"
    assert actual_row(_event("Core PCE Price Index m/m", "0.1%"), "08:30", rows, pb) is None
    # nothing to check against: the mapped title stands
    assert actual_row(_event("Core PCE Price Index m/m", None), "08:30", rows, pb) is not None


def test_a_revised_previous_reading_also_matches(serve) -> None:
    pb = load_playbook()
    serve(("Consumer Confidence*", "US", "2026-12-23 15:00", "Dec", 92.2, NAN, 103.3, 102.4))
    rows = yb.YahooEconActualsProvider().actuals(DAY)
    for previous in ("103.3", "102.4"):
        assert actual_row(_event("CB Consumer Confidence", previous), "10:00", rows, pb)


def test_a_blank_last_reading_is_zero_or_unknown_so_it_matches_only_zero(serve) -> None:
    """The library turns 0.0 into blank (Yahoo writes 0 for "not out yet")."""
    pb = load_playbook()
    serve(("Retail Sales MM", "US", "2026-12-23 13:30", "Dec", 0.4, NAN, NAN, NAN))
    rows = yb.YahooEconActualsProvider().actuals(DAY)
    assert actual_row(_event("Retail Sales m/m", "0.0%"), "08:30", rows, pb) is not None
    assert actual_row(_event("Retail Sales m/m", "0.3%"), "08:30", rows, pb) is None


def test_nasdaqs_own_rows_are_not_held_to_the_check() -> None:
    row = EconActualItem(title="CPI m/m", et_day=DAY, et_time="08:30", actual="0.1%", previous="9%")
    assert actual_row(_event("CPI m/m", "0.3%"), "08:30", [row], load_playbook()) is row


class _Source:
    def __init__(self, rows: list[EconActualItem]) -> None:
        self.rows, self.asked = rows, 0

    def actuals(self, et_day: date) -> list[EconActualItem]:
        self.asked += 1
        return self.rows


def test_the_second_source_is_asked_only_when_the_first_has_nothing() -> None:
    row = EconActualItem(title="CPI m/m", et_day=DAY, et_time="08:30", actual="0.1%")
    first, second = _Source([row]), _Source([])
    assert yb.FirstAnswer(first, second).actuals(DAY) == [row]
    assert second.asked == 0
    first, second = _Source([]), _Source([row])
    assert yb.FirstAnswer(first, second).actuals(DAY) == [row]


def test_the_factory_backs_nasdaq_with_yahoo(monkeypatch) -> None:
    from src.data import factory

    factory.get_econ_actuals_provider.cache_clear()
    try:
        assert isinstance(factory.get_econ_actuals_provider(), yb.FirstAnswer)
    finally:
        factory.get_econ_actuals_provider.cache_clear()
