from __future__ import annotations

import json
import logging
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from src.data import nasdaq_backend as nb
from src.data.breaker import CircuitBreaker
from src.data.forexfactory_backend import parse_ff
from src.data.nasdaq_backend import NasdaqEconActualsProvider, clean_value, parse_nasdaq_econ

FIX = Path(__file__).parent / "fixtures" / "news"
# a trimmed response recorded from the calendar on 2026-12-03 (request date 11-18: the 11-17 releases)
RECORDED = FIX / "nasdaq_econ_2026-11-18.json"
# captured at import, before conftest replaces the request with a refusal
_REAL_FETCH = nb._fetch


@pytest.fixture
def own_source(monkeypatch) -> None:
    """A breaker and a warning memory of this test's own (both are process-wide)."""
    breaker = CircuitBreaker("nasdaq-test", threshold=100)
    monkeypatch.setattr(nb, "get_breaker", lambda name: breaker)
    monkeypatch.setattr(nb, "_warned_at", {})


def test_ff_parses_aware_et_times_and_skips_garbage() -> None:
    items = parse_ff(json.loads((FIX / "ff_thisweek.json").read_text()))
    assert "Broken" not in {i.title for i in items}
    claims = next(i for i in items if i.title == "Unemployment Claims")
    assert claims.scheduled_at.utcoffset().total_seconds() == -4 * 3600
    assert (claims.forecast, claims.previous) == ("200K", "197K")
    assert next(i for i in items if i.title == "FOMC Meeting Minutes").forecast is None


def test_clean_value() -> None:
    assert clean_value("&nbsp;") is None and clean_value(" ") is None and clean_value("") is None
    assert clean_value(None) is None
    assert clean_value(" 1,716K ") == "1,716K"


def test_nasdaq_non_values_and_untimed_rows() -> None:
    rows = parse_nasdaq_econ(
        json.loads((FIX / "nasdaq_econ_2026-10-09.json").read_text()), date(2026, 10, 8)
    )
    assert all(r.et_day == date(2026, 10, 8) for r in rows)
    titles = {r.title: r for r in rows}
    assert "Interest Rate Decision" not in titles  # India filtered out
    assert (
        titles["Initial Jobless Claims"].actual == "197K"
        and titles["Initial Jobless Claims"].et_time == "08:30"
    )
    assert (
        titles["Fed Waller Speaks"].actual is None and titles["Fed Waller Speaks"].consensus is None
    )
    assert titles["Synthetic untimed row"].et_time is None
    assert titles["Synthetic tentative row"].et_time is None


def test_actuals_requests_et_day_plus_offset(monkeypatch, own_source) -> None:
    asked: list[str] = []

    def fake_fetch(url: str) -> tuple[int, bytes]:
        asked.append(url)
        return 200, (FIX / "nasdaq_econ_2026-10-09.json").read_bytes()

    monkeypatch.setattr(nb, "_fetch", fake_fetch)
    rows = NasdaqEconActualsProvider(date_offset_days=1).actuals(date(2026, 10, 8))
    assert asked == ["https://api.nasdaq.com/api/calendar/economicevents?date=2026-10-09"]
    assert rows and rows[0].et_day == date(2026, 10, 8)


def test_the_recorded_response_holds_the_releases_actuals() -> None:
    rows = parse_nasdaq_econ(json.loads(RECORDED.read_text()), date(2026, 11, 17))
    assert all(r.et_day == date(2026, 11, 17) for r in rows)
    assert "Average Earnings ex Bonus" not in {r.title for r in rows}  # a UK row
    retail = [(r.title, r.actual, r.consensus, r.previous) for r in rows if r.et_time == "08:30"]
    # the headline's month-on-month and year-on-year rows share a title
    assert ("Core Retail Sales", "0.6%", "0.4%", "1.1%") in retail
    assert ("Retail Sales", "6.82%", None, "6.57%") in retail
    assert ("Retail Sales", "0.2%", "0.1%", "0.8%") in retail


def test_the_calendar_is_asked_through_curl_with_plain_headers(monkeypatch, own_source) -> None:
    """Review R-2: the host answered Python's HTTP clients 403 whatever they sent, and curl 200."""
    seen: dict = {}

    def run(args, **kw):
        seen.update(args=args, **kw)
        return subprocess.CompletedProcess(
            args, 0, stdout=RECORDED.read_bytes() + b"\n200", stderr=b""
        )

    monkeypatch.setattr(nb, "_fetch", _REAL_FETCH)
    monkeypatch.setattr(nb, "shutil", SimpleNamespace(which=lambda name: "/usr/bin/curl"))
    monkeypatch.setattr(nb, "subprocess", SimpleNamespace(run=run))
    rows = NasdaqEconActualsProvider(date_offset_days=1).actuals(date(2026, 11, 17))
    assert [r.actual for r in rows if r.title == "Retail Sales"] == ["6.82%", "0.2%"]
    args = seen["args"]
    assert args[:2] == ["/usr/bin/curl", "-q"]  # first, so no curlrc is read
    assert args[-1] == "https://api.nasdaq.com/api/calendar/economicevents?date=2026-11-18"
    headers = [args[i + 1] for i, a in enumerate(args) if a == "--header"]
    assert headers == ["User-Agent: calendar-client/1.0", "Accept: application/json"]
    assert args[args.index("--proto") + 1] == "=https" and "--location" not in args
    assert seen["timeout"] > float(args[args.index("--max-time") + 1])


def test_a_curl_that_fails_is_no_data(monkeypatch, own_source, caplog) -> None:
    def run(args, **kw):
        return subprocess.CompletedProcess(args, 28, stdout=b"", stderr=b"curl: (28) timed out")

    monkeypatch.setattr(nb, "_fetch", _REAL_FETCH)
    monkeypatch.setattr(nb, "shutil", SimpleNamespace(which=lambda name: "/usr/bin/curl"))
    monkeypatch.setattr(nb, "subprocess", SimpleNamespace(run=run))
    with caplog.at_level(logging.WARNING, logger=nb.__name__):
        assert NasdaqEconActualsProvider(1).actuals(date(2026, 11, 17)) == []
    assert "timed out" in caplog.text


def test_without_curl_the_request_goes_through_httpx(monkeypatch, own_source) -> None:
    def get(url, headers, timeout):
        return httpx.Response(200, content=RECORDED.read_bytes(), request=httpx.Request("GET", url))

    monkeypatch.setattr(nb, "_fetch", _REAL_FETCH)
    monkeypatch.setattr(nb, "shutil", SimpleNamespace(which=lambda name: None))
    monkeypatch.setattr(nb, "httpx", SimpleNamespace(get=get))
    assert NasdaqEconActualsProvider(1).actuals(date(2026, 11, 17))


def test_a_refusal_is_warned_at_most_once_an_hour(monkeypatch, own_source, caplog) -> None:
    """R-2: the refusal was logged at DEBUG, so three weeks without actuals said nothing."""
    clock = [1000.0]
    monkeypatch.setattr(nb, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(nb, "_fetch", lambda url: (403, b"<HTML>Access Denied</HTML>"))
    provider = NasdaqEconActualsProvider(1)
    with caplog.at_level(logging.WARNING, logger=nb.__name__):
        assert provider.actuals(date(2026, 11, 17)) == []
        clock[0] += 1800
        provider.actuals(date(2026, 11, 18))
        assert len(caplog.records) == 1
        clock[0] += 1801
        provider.actuals(date(2026, 11, 18))
    assert [r.levelno for r in caplog.records] == [logging.WARNING] * 2
    assert all("HTTP 403" in r.getMessage() for r in caplog.records)


def test_no_test_reaches_the_calendar() -> None:
    with pytest.raises(ConnectionError):
        nb._fetch("https://api.nasdaq.com/api/calendar/economicevents?date=2026-11-18")


def test_probe_infers_offset() -> None:
    from scripts.news_probe import infer_offset

    ff = {date(2026, 10, 8): {"unemployment claims"}}
    nd = {
        date(2026, 10, 8): {"mba mortgage applications"},
        date(2026, 10, 9): {"initial jobless claims", "continuing jobless claims"},
    }
    assert infer_offset(ff, nd, synonyms={"unemployment claims": "initial jobless claims"}) == 1
    assert infer_offset({}, {}, synonyms={}) is None
