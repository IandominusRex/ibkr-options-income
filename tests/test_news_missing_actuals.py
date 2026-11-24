"""Mastermind B1 Task 11 (ruling R-C6): the news service alerts once when a High-impact print has
no actual 30 minutes after its release."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.common.config import get_config
from src.news import service as S
from src.news.collectors import Collector
from src.news.store.models import EconEventRow
from src.news.store.session import news_session
from src.news.store.state import get_state

NOW = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)  # 10:00 ET


def _row(
    key: str,
    *,
    minutes_ago: float,
    impact: str = "High",
    actual: str | None = None,
    title: str = "Retail Sales m/m",
    days_ago: float = 0.0,
) -> EconEventRow:
    at = (NOW - timedelta(minutes=minutes_ago, days=days_ago)).replace(tzinfo=None)
    return EconEventRow(
        event_key=key,
        title=title,
        playbook_key=None,
        scheduled_at=at,
        impact=impact,
        actual=actual,
        alerted=False,
    )


class FakePublisher:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str, **kw) -> int:  # noqa: ANN003
        self.sent.append(text)
        return 1


def _service() -> tuple[S.NewsService, FakePublisher]:
    svc = S.NewsService(get_config())
    pub = FakePublisher()
    svc.publisher = pub  # type: ignore[assignment]
    return svc, pub


async def test_an_overdue_high_print_alerts_once(news_db) -> None:
    with news_session() as s:
        s.add(_row("late", minutes_ago=40))
    svc, pub = _service()
    await svc._alert_missing_actuals(NOW)
    await svc._alert_missing_actuals(NOW + timedelta(minutes=5))
    assert len(pub.sent) == 1
    assert pub.sent[0] == (
        "⚠️ Data alert: Retail Sales m/m (09:20 ET) has no actual 30 minutes after release. "
        "The event horizon shows it unresolved."
    )
    assert get_state("actual_missing:late") is not None


async def test_a_print_inside_30_minutes_does_not_alert(news_db) -> None:
    with news_session() as s:
        s.add(_row("fresh", minutes_ago=29))
    svc, pub = _service()
    await svc._alert_missing_actuals(NOW)
    assert pub.sent == []
    await svc._alert_missing_actuals(NOW + timedelta(minutes=2))  # now 31 minutes past
    assert len(pub.sent) == 1


async def test_a_medium_print_does_not_alert(news_db) -> None:
    with news_session() as s:
        s.add(_row("med", minutes_ago=90, impact="Medium"))
    svc, pub = _service()
    await svc._alert_missing_actuals(NOW)
    assert pub.sent == []


async def test_an_actual_clears_it(news_db) -> None:
    with news_session() as s:
        s.add(_row("done", minutes_ago=90, actual="0.3%"))
    svc, pub = _service()
    await svc._alert_missing_actuals(NOW)
    assert pub.sent == []


def test_overdue_actuals_stays_inside_the_look_back(news_db) -> None:
    lookback = get_config().news.actuals_lookback_days
    with news_session() as s:
        s.add(_row("old", minutes_ago=60, days_ago=lookback + 1))
        s.add(_row("in", minutes_ago=60, days_ago=lookback - 1))
    col = Collector(get_config().news)
    assert [e.event_key for e in col.overdue_actuals(NOW)] == ["in"]


async def test_no_publisher_alerts_nothing_and_marks_nothing(news_db) -> None:
    with news_session() as s:
        s.add(_row("late", minutes_ago=40))
    svc = S.NewsService(get_config())
    svc.publisher = None
    await svc._alert_missing_actuals(NOW)
    assert get_state("actual_missing:late") is None
