"""Run 2 foundations Task 26: news cleanups (R-F3): a 14-day actuals look-back, picture story
titles checked against the VIX term structure, and dated prose in a dossier."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.config import NewsCfg, get_config
from src.common.dossier_text import render_dossier
from src.data.protocols import EconActualItem
from src.news import picture as P
from src.news.schemas import FactSheet
from src.news.store.models import EconEventRow
from src.news.store.session import news_session
from tests.test_dossier_text import STALENESS, fat
from tests.test_news_collectors import _patch
from tests.test_news_picture import (  # noqa: F401  (fixtures and helpers shared with the picture tests)
    DAY,
    NOW,
    FakeLlm,
    _draft,
    _regimes,
    _seed_cluster,
    _seed_story,
    _stories_rows,
)

# --- the actuals look-back ----------------------------------------------------------------


def test_the_lookback_key_defaults_to_fourteen_days() -> None:
    assert NewsCfg().actuals_lookback_days == 14


def test_an_actual_released_nine_days_ago_is_polled_again(news_db, monkeypatch) -> None:
    """The Oct CPI row (scheduled 9 days ago, no actual) was left behind by a 2-day window."""
    from src.news.collectors import Collector

    now = datetime(2026, 10, 22, 14, 0, tzinfo=UTC)
    sched = datetime(2026, 10, 13, 12, 30)  # naive UTC: 08:30 ET, nine days earlier
    with news_session() as s:
        s.add(
            EconEventRow(
                event_key="CPI m/m|2026-10-13T12:30",
                title="CPI m/m",
                playbook_key=None,
                scheduled_at=sched,
                impact="High",
                forecast="0.3%",
                alerted=True,
            )
        )
    acts = [
        EconActualItem(title="CPI m/m", et_day=date(2026, 10, 13), et_time="08:30", actual="0.4%")
    ]
    _patch(monkeypatch, actuals=acts)
    col = Collector(get_config().news)
    assert col.refresh_econ_actuals(now) == ["CPI m/m|2026-10-13T12:30"]
    with news_session() as s:
        assert s.query(EconEventRow).one().actual == "0.4%"

    # the old two-day window would not have looked
    monkeypatch.setattr(get_config().news, "actuals_lookback_days", 2)
    with news_session() as s:
        s.query(EconEventRow).one().actual = None
    assert col.refresh_econ_actuals(now) == []


# --- term-structure titles ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "ratio", "expected"),
    [
        ("Term structure inverted", 0.91, True),
        ("Term structure inverted", 1.05, False),
        ("VIX inversion deepens", 0.8, True),
        ("Backwardation in front months", 0.99, True),
        ("Backwardation in front months", 1.2, False),
        ("Curve back in CONTANGO", 1.08, True),
        ("Curve back in contango", 0.9, False),
        ("Term structure inverted", None, False),
        ("Term structure inverted", 1.0, False),  # exactly flat contradicts neither word
        ("Tariff escalation", 0.5, False),
    ],
)
def test_title_contradicts(title: str, ratio: float | None, expected: bool) -> None:
    assert P.title_contradicts(title, ratio) is expected


def _sheet(ratio: float) -> FactSheet:
    sh = FactSheet()
    sh.add("SPY", None, "close 560.12 · -3.4% vs 50-day · 8.0% below its 52-week high")  # F1
    sh.add("VIX/VIX3M", ratio, f"VIX/VIX3M {ratio:.2f}")  # F2
    return sh


def _install(monkeypatch, ratio: float, stories: list[dict]) -> None:
    from src.news import explain as X

    monkeypatch.setattr(P, "picture_facts", lambda now: (_sheet(ratio), _regimes(), "trading"))
    monkeypatch.setattr(P, "upcoming_events", lambda now: [])
    monkeypatch.setattr(P, "month_seasonality", lambda month: None)
    monkeypatch.setattr(X, "call_llm", FakeLlm(stories))


@pytest.mark.parametrize(("ratio", "kept"), [(0.91, False), (1.05, True)])
def test_a_new_story_whose_title_contradicts_the_ratio_is_dropped(
    news_db, monkeypatch, ratio: float, kept: bool
) -> None:
    _seed_cluster(1)
    _install(monkeypatch, ratio, [_draft(title="Term structure inverted")])
    got = P.build_picture(NOW)
    assert got is not None
    assert [s.title for s in got.stories] == (["Term structure inverted"] if kept else [])
    assert len(_stories_rows()) == (1 if kept else 0)


def test_an_alive_story_that_contradicts_todays_ratio_is_ended(news_db, monkeypatch) -> None:
    _seed_cluster(1)
    sid = _seed_story("Curve back in contango", started=DAY - timedelta(days=3), cluster_ids=[1])
    _install(monkeypatch, 1.08, [])
    P.build_picture(NOW)
    row = _stories_rows()[sid]
    assert row.active is False and row.ended_on == DAY


def test_an_alive_story_that_agrees_with_the_ratio_stays(news_db, monkeypatch) -> None:
    _seed_cluster(1)
    sid = _seed_story("Curve back in contango", started=DAY - timedelta(days=3), cluster_ids=[1])
    _install(monkeypatch, 0.95, [])
    P.build_picture(NOW)
    assert _stories_rows()[sid].active is True


# --- dated prose --------------------------------------------------------------------------


@pytest.mark.parametrize("compact", [True, False])
def test_a_dossier_prose_line_says_when_it_was_written(compact: bool) -> None:
    now = datetime(2026, 11, 12, 15, tzinfo=UTC)
    written = datetime(2026, 11, 10, 14, tzinfo=UTC)
    d = fat(prose_at=written, profile_at=written)
    text = render_dossier(d, symbol="META", now=now, staleness_hours=96.0, compact=compact)
    (story,) = [ln for ln in text.splitlines() if ln.startswith("Story:")]
    assert story.endswith("(written Nov 10)")
    if not compact:
        (profile,) = [ln for ln in text.splitlines() if ln.startswith("Profile")]
        assert profile.endswith("(written Nov 10)")


def test_no_prose_time_means_no_date_suffix() -> None:
    d = fat(prose_at=None, profile_at=None)
    text = render_dossier(d, symbol="META", now=NOW, staleness_hours=STALENESS, compact=False)
    assert "(written" not in text
