from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.data.protocols import EconActualItem, EconScheduleItem, FeedFetch, NewsItem


class FakeFeeds:
    def fetch(self, url, *, etag=None, last_modified=None, limit=50):
        if etag == "e1":
            return FeedFetch(items=[], etag="e1", not_modified=True)
        return FeedFetch(
            items=[NewsItem(title="Fed holds rates steady", url="https://fed.gov/a")], etag="e1"
        )


class FakeSearch:
    def search(self, query, *, days=7, limit=10):
        return [NewsItem(title=f"{query} headline", url=f"https://g.com/{abs(hash(query))}")]


def _patch(monkeypatch, *, schedule=(), actuals=()):
    import src.news.collectors as c

    monkeypatch.setattr(c, "get_feed_provider", lambda: FakeFeeds())
    monkeypatch.setattr(c, "get_news_search_provider", lambda: FakeSearch())
    monkeypatch.setattr(
        c,
        "get_news_provider",
        lambda: type("Y", (), {"get_headlines": lambda self, s, limit=50: []})(),
    )
    monkeypatch.setattr(c, "get_finnhub_client", lambda: None)
    monkeypatch.setattr(c, "watch_symbols", lambda: ["NVDA", "AAPL"])
    monkeypatch.setattr(c, "load_aliases", lambda symbols, overrides, now: {"NVDA": ["Nvidia"]})
    monkeypatch.setattr(
        c,
        "get_econ_schedule_provider",
        lambda: type("S", (), {"this_week": lambda self: list(schedule)})(),
    )
    monkeypatch.setattr(
        c,
        "get_econ_actuals_provider",
        lambda: type("A", (), {"actuals": lambda self, d: list(actuals)})(),
    )


NOW = datetime(2026, 10, 8, 12, 31, tzinfo=UTC)  # 08:31 ET


def test_rss_uses_conditional_get_state(news_db, monkeypatch) -> None:
    from src.common.config import get_config
    from src.news.collectors import Collector

    _patch(monkeypatch)
    col = Collector(get_config().news)
    assert col.collect_rss(NOW) >= 1
    assert col.collect_rss(NOW) == 0  # second poll sends the stored ETag and gets 304


def test_ticker_batch_round_robins(news_db, monkeypatch) -> None:
    from src.common.config import get_config
    from src.news.collectors import Collector

    _patch(monkeypatch)
    col = Collector(get_config().news)
    col.collect_ticker_batch(NOW, batch=1)
    col.collect_ticker_batch(NOW, batch=1)
    from src.news.store.models import NewsItemRow
    from src.news.store.session import news_session

    with news_session() as s:
        titles = {r.title for r in s.query(NewsItemRow)}
    assert {"NVDA headline", "AAPL headline"} <= titles


def test_econ_schedule_then_actual_matched_by_playbook_and_time(news_db, monkeypatch) -> None:
    from zoneinfo import ZoneInfo

    from src.common.config import get_config
    from src.news.collectors import Collector

    et = ZoneInfo("America/New_York")
    sched = [
        EconScheduleItem(
            title="Unemployment Claims",
            country="USD",
            scheduled_at=datetime(2026, 10, 8, 8, 30, tzinfo=et),
            impact="Medium",
            forecast="210K",
            previous="197K",
        ),
        EconScheduleItem(
            title="German IP",
            country="EUR",
            scheduled_at=datetime(2026, 10, 8, 2, 0, tzinfo=et),
            impact="High",
        ),
    ]
    acts = [
        EconActualItem(
            title="Initial Jobless Claims",
            et_day=date(2026, 10, 8),
            et_time="08:30",
            actual="197K",
            consensus="200K",
            previous="199K",
        ),
        EconActualItem(
            title="Continuing Jobless Claims",
            et_day=date(2026, 10, 8),
            et_time="08:30",
            actual="1,716K",
        ),
    ]
    _patch(monkeypatch, schedule=sched, actuals=acts)
    col = Collector(get_config().news)
    assert col.refresh_econ_schedule(NOW) == 1  # USD only
    released = col.refresh_econ_actuals(NOW)
    assert len(released) == 1
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    with news_session() as s:
        row = s.query(EconEventRow).one()
    # 13K fewer claims than forecast clears the playbook's 8K tolerance; inverse key, so "hot"
    assert (
        row.actual == "197K" and row.playbook_key == "jobless_claims" and row.surprise_dir == "hot"
    )
    assert col.refresh_econ_actuals(NOW) == []  # reported once


def _retail(forecast: str, previous: str, title: str) -> EconScheduleItem:
    from zoneinfo import ZoneInfo

    return EconScheduleItem(
        title=title,
        country="USD",
        scheduled_at=datetime(2026, 11, 17, 8, 30, tzinfo=ZoneInfo("America/New_York")),
        impact="High",
        forecast=forecast,
        previous=previous,
    )


def _actuals_of(monkeypatch, schedule: list[EconScheduleItem]) -> dict[str, str | None]:
    import json
    from pathlib import Path

    from src.common.config import get_config
    from src.data.nasdaq_backend import parse_nasdaq_econ
    from src.news.collectors import Collector
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    recorded = Path(__file__).parent / "fixtures" / "news" / "nasdaq_econ_2026-11-18.json"
    rows = parse_nasdaq_econ(json.loads(recorded.read_text()), date(2026, 11, 17))
    _patch(monkeypatch, schedule=schedule, actuals=rows)
    now = datetime(2026, 11, 17, 14, 0, tzinfo=UTC)
    col = Collector(get_config().news)
    col.refresh_econ_schedule(now)
    col.refresh_econ_actuals(now)
    with news_session() as s:
        return {r.title: r.actual for r in s.query(EconEventRow)}


def test_a_release_takes_its_own_row_not_one_sharing_its_playbook_key(news_db, monkeypatch) -> None:
    """The recorded 11-17 response: "Core Retail Sales" comes first and shares the headline's
    playbook key, and "Retail Sales" is listed year on year (6.82%) before month on month (0.2%).
    The first-match rule gave the headline the core figure."""
    got = _actuals_of(
        monkeypatch,
        [
            _retail("0.4%", "0.9%", "Core Retail Sales m/m"),
            _retail("0.1%", "0.8%", "Retail Sales m/m"),
        ],
    )
    assert got == {"Core Retail Sales m/m": "0.6%", "Retail Sales m/m": "0.2%"}


@pytest.mark.parametrize(
    ("forecast", "previous", "expected"),
    [
        ("0.1%", "9.9%", "0.2%"),  # a revised previous: the consensus decides
        ("9.9%", "9.9%", None),  # neither: left missing, never guessed
    ],
)
def test_two_rows_of_one_title_are_never_guessed_between(
    news_db, monkeypatch, forecast: str, previous: str, expected: str | None
) -> None:
    got = _actuals_of(monkeypatch, [_retail(forecast, previous, "Retail Sales m/m")])
    assert got == {"Retail Sales m/m": expected}


@pytest.mark.parametrize(
    ("title", "rows", "expected"),
    [
        # The headline is listed under another name, and its previous reading has been revised, so
        # the core row is the only one whose previous matches the schedule's.
        (
            "Producer Price Index m/m",
            [("PPI", "0.3%", "0.1%"), ("Core PPI", "0.1%", "0.2%")],
            "0.3%",
        ),
        # Only the other series printed a row: missing, never borrowed.
        ("Core PPI m/m", [("PPI", "0.3%", "0.2%")], None),
        ("Producer Price Index m/m", [("Core PPI", "0.1%", "0.2%")], None),
    ],
)
def test_a_core_series_never_answers_a_headline_release_or_the_reverse(
    title: str, rows: list[tuple[str, str, str]], expected: str | None
) -> None:
    from src.news.collectors import actual_row
    from src.news.playbook import load_playbook
    from src.news.store.models import EconEventRow

    event = EconEventRow(title=title, playbook_key="ppi", previous="0.2%", forecast=None)
    items = [
        EconActualItem(title=t, et_day=date(2026, 11, 13), et_time="08:30", actual=a, previous=p)
        for t, a, p in rows
    ]
    got = actual_row(event, "08:30", items, load_playbook())
    assert (got.actual if got else None) == expected


def test_fast_window(news_db, monkeypatch) -> None:
    from zoneinfo import ZoneInfo

    from src.common.config import get_config
    from src.news.collectors import Collector

    et = ZoneInfo("America/New_York")
    _patch(
        monkeypatch,
        schedule=[
            EconScheduleItem(
                title="CPI m/m",
                country="USD",
                scheduled_at=datetime(2026, 10, 8, 8, 30, tzinfo=et),
                impact="High",
                forecast="0.3%",
            )
        ],
    )
    col = Collector(get_config().news)
    col.refresh_econ_schedule(NOW)
    assert col.in_fast_econ_window(datetime(2026, 10, 8, 12, 29, tzinfo=UTC))
    assert not col.in_fast_econ_window(datetime(2026, 10, 8, 13, 0, tzinfo=UTC))


def test_clean_company_name() -> None:
    from src.news.aliases import clean_company_name

    assert clean_company_name("NVIDIA Corporation") == "NVIDIA"
    assert clean_company_name("Alphabet Inc. Class A") == "Alphabet"
    assert clean_company_name("ProShares UltraPro QQQ") is None  # fund names are not useful aliases


def test_collect_symbol_tags_a_ticker_outside_the_universe(news_db, monkeypatch) -> None:
    """Spec §7.5.4: /news works for any ticker. The alias index held only universe ∪ held names,
    so a brief's fresh fetch for a non-universe ticker was stored untagged and found nothing."""
    from src.common.config import get_config
    from src.news.collectors import Collector
    from src.news.store.models import NewsItemRow
    from src.news.store.session import news_session

    _patch(monkeypatch)
    Collector(get_config().news).collect_symbol("TSM", NOW)
    with news_session() as s:
        row = s.query(NewsItemRow).filter(NewsItemRow.title == "TSM headline").one()
    assert row.tickers == ["TSM"]


def test_earnings_actuals_poll_skips_the_nasdaq_calendar(news_db, monkeypatch) -> None:
    """Final review: the 5-minute release poll re-fetched Nasdaq's calendar (which carries no
    actuals) ~860 times a day — the same unofficial host, behind the same breaker, that serves
    the CPI/NFP actuals. Releases come from Finnhub's eps actual only."""
    import src.news.collectors as c
    from src.common.config import get_config
    from src.data.protocols import EarningsItem
    from src.news.collectors import Collector

    _patch(monkeypatch)

    def boom():
        raise AssertionError("nasdaq calendar must not be polled for actuals")

    monkeypatch.setattr(c, "get_earnings_calendar_provider", boom)
    fh = type(
        "F",
        (),
        {
            "earnings_calendar": lambda self, a, b, symbol=None: [
                EarningsItem(
                    symbol="NVDA", report_date=date(2026, 10, 8), eps_est=1.0, eps_actual=1.2
                )
            ]
        },
    )()
    monkeypatch.setattr(c, "get_finnhub_client", lambda: fh)
    assert Collector(get_config().news).refresh_earnings_actuals(NOW) == [
        ("NVDA", date(2026, 10, 8))
    ]
    monkeypatch.setattr(c, "get_finnhub_client", lambda: None)
    assert Collector(get_config().news).refresh_earnings_actuals(NOW) == []


def test_source_ok_means_last_good_answer_not_last_poll(news_db, monkeypatch) -> None:
    import src.news.collectors as c
    from src.common.config import get_config
    from src.news.collectors import Collector
    from src.news.store.state import get_state

    _patch(monkeypatch)
    monkeypatch.setattr(
        c,
        "get_feed_provider",
        lambda: type("F", (), {"fetch": lambda self, url, **k: FeedFetch(items=[])})(),
    )
    monkeypatch.setattr(
        c,
        "get_news_search_provider",
        lambda: type("G", (), {"search": lambda self, q, **k: []})(),
    )
    col = Collector(get_config().news)
    col.collect_rss(NOW)
    col.collect_macro(NOW)
    col.collect_ticker_batch(NOW, batch=2)
    col.refresh_econ_schedule(NOW)
    for src in ("rss", "macro", "tickers", "econ_schedule"):
        assert get_state(f"source_ok:{src}") is None, src

    _patch(monkeypatch)  # the real fakes answer
    col.collect_rss(NOW)
    col.collect_macro(NOW)
    assert get_state("source_ok:rss") == NOW.isoformat()
    assert get_state("source_ok:macro") == NOW.isoformat()


def test_aliases_are_fetched_with_no_news_db_transaction_open(news_db, monkeypatch) -> None:
    from contextlib import contextmanager

    import src.news.aliases as AL

    real = AL.news_session
    state = {"open": False}
    fetched: list[str] = []

    @contextmanager
    def tracked():
        with real() as s:
            state["open"] = True
            try:
                yield s
            finally:
                state["open"] = False

    class F:
        def get_info(self, sym):
            assert not state["open"], "get_info called inside a news.db transaction"
            fetched.append(sym)
            return {"shortName": {"NVDA": "NVIDIA Corporation", "AAPL": "Apple Inc."}[sym]}

    monkeypatch.setattr(AL, "news_session", tracked)
    monkeypatch.setattr(AL, "get_fundamentals_provider", lambda: F())
    out = AL.load_aliases(["NVDA", "AAPL"], overrides={"NVDA": ["Jensen"]}, now=NOW)
    assert out == {"NVDA": ["Jensen", "NVIDIA"], "AAPL": ["Apple"]}
    assert AL.load_aliases(["NVDA", "AAPL"], overrides={}, now=NOW) == {
        "NVDA": ["NVIDIA"],
        "AAPL": ["Apple"],
    }
    assert fetched == ["NVDA", "AAPL"]  # cached on the second call


def test_aliases_upsert_when_another_loop_wrote_the_row_first(news_db, monkeypatch) -> None:
    """The rss and tickers loops both fetch a missing symbol; the second write must update the
    row, not fail the poll with "UNIQUE constraint failed: ticker_aliases.symbol"."""
    import src.news.aliases as AL
    from src.news.store.models import TickerAliasRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    class F:
        def get_info(self, sym):
            with news_session() as s:  # the other loop lands its write mid-fetch
                s.add(TickerAliasRow(symbol=sym, aliases=["Other"], fetched_at=naive_utc(NOW)))
            return {"shortName": "Apple Inc."}

    monkeypatch.setattr(AL, "get_fundamentals_provider", lambda: F())
    assert AL.load_aliases(["AAPL"], overrides={}, now=NOW) == {"AAPL": ["Apple"]}
    with news_session() as s:
        assert s.get(TickerAliasRow, "AAPL").aliases == ["Apple"]


def _econ_row(key: str, at: datetime, *, actual=None, forecast="3.0%"):
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            EconEventRow(
                event_key=key,
                title=key,
                playbook_key="cpi",
                scheduled_at=at.replace(tzinfo=None),
                impact="High",
                forecast=forecast,
                actual=actual,
                alerted=False,
            )
        )


def test_has_pending_actual_is_true_only_inside_the_late_window(news_db) -> None:
    from src.common.config import get_config
    from src.news.collectors import Collector

    col = Collector(get_config().news)
    rel = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)  # 10:00 ET FOMC-time print
    _econ_row("FOMC", rel)
    assert col.has_pending_actual(datetime(2026, 12, 9, 14, 0, tzinfo=UTC), 180) is False  # not out
    assert col.has_pending_actual(datetime(2026, 12, 9, 15, 40, tzinfo=UTC), 180) is True
    assert (
        col.has_pending_actual(datetime(2026, 12, 9, 18, 1, tzinfo=UTC), 180) is False
    )  # too late


def test_has_pending_actual_ignores_a_release_that_has_its_actual(news_db) -> None:
    from src.common.config import get_config
    from src.news.collectors import Collector

    col = Collector(get_config().news)
    _econ_row("CPI", datetime(2026, 12, 9, 13, 30, tzinfo=UTC), actual="3.1%")
    assert col.has_pending_actual(datetime(2026, 12, 9, 14, 0, tzinfo=UTC), 180) is False
