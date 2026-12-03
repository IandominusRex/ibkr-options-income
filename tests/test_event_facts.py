"""Mastermind B1 Task 9: the 45-day EVENTS fact block (spec §8.3; rulings R-C3, R-C4, R-C6)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.fact_types import DAILY, render_block
from src.common.macro_calendar import MacroEvent
from src.common.schemas import FundamentalStats
from src.news.store.models import EconEventRow
from src.reporting import event_facts
from src.reporting.event_facts import (
    build_events_block,
    implied_move_pct,
    monthly_opex,
    realised_moves,
    third_friday,
)
from src.storage.models import PriceHistoryRow

NOW = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)  # a Tuesday, 10:00 ET
TODAY = date(2026, 11, 24)


@pytest.fixture(autouse=True)
def _fresh_caches(monkeypatch):
    monkeypatch.setattr(event_facts, "_EARNINGS_CACHE", {})
    # nothing here reads the real calendar, the cached fundamentals or yfinance unless a test says so
    monkeypatch.setattr(event_facts, "events_between", lambda a, b: [])
    monkeypatch.setattr(event_facts, "get_fundamental_stats", lambda s: FundamentalStats(symbol=s))
    monkeypatch.setattr(event_facts, "get_earnings_history", lambda: _History({}))
    monkeypatch.setattr(event_facts, "get_ohlcv", lambda s: None)


class _History:
    def __init__(self, dates: dict[str, list[date]]) -> None:
        self._d = dates

    def past_report_dates(self, symbol: str, limit: int = 8) -> list[date]:
        return self._d.get(symbol, [])[:limit]


def _by_key(block) -> dict[str, str]:  # noqa: ANN001
    return {f.key: f.text for f in block.facts}


def test_third_friday() -> None:
    assert third_friday(2026, 12) == date(2026, 12, 18)
    assert third_friday(2027, 1) == date(2027, 1, 15)


def test_monthly_opex_lists_each_month_in_range() -> None:
    assert monthly_opex(date(2026, 11, 24), date(2027, 1, 10)) == [
        date(2026, 12, 18),
    ]
    assert monthly_opex(date(2026, 11, 24), date(2027, 1, 20)) == [
        date(2026, 12, 18),
        date(2027, 1, 15),
    ]


def test_a_holiday_third_friday_moves_to_the_thursday() -> None:
    # 2026-06-19 (Juneteenth) is the third Friday; the listed options expire Thursday the 18th
    assert third_friday(2026, 6) == date(2026, 6, 19)
    assert monthly_opex(date(2026, 6, 1), date(2026, 6, 30)) == [date(2026, 6, 18)]


def test_implied_move_pct() -> None:
    assert implied_move_pct(0.50, 3) == pytest.approx(5.234, abs=1e-3)


def test_realised_moves_span_the_report() -> None:
    rd = date(2026, 8, 5)
    closes = {date(2026, 8, 4): 100.0, date(2026, 8, 6): 110.0}
    assert realised_moves(closes, [rd]) == [pytest.approx(10.0)]
    # a missing after-close skips the date; so does a missing before-close
    assert realised_moves({date(2026, 8, 4): 100.0}, [rd]) == []
    assert realised_moves({date(2026, 8, 6): 110.0}, [rd]) == []
    # the report day's own close is neither side (bmo and amc both sit inside the span)
    closes[rd] = 500.0
    assert realised_moves(closes, [rd]) == [pytest.approx(10.0)]


def test_the_block_lists_45_days_sorted(monkeypatch) -> None:
    def cal(a: date, b: date) -> list[MacroEvent]:
        rows = [
            MacroEvent(day=TODAY + timedelta(days=50), kind="CPI", time_et="08:30", source="s"),
            MacroEvent(day=TODAY + timedelta(days=3), kind="FOMC", time_et="14:00", source="s"),
        ]
        return [e for e in rows if a <= e.day <= b]

    monkeypatch.setattr(event_facts, "events_between", cal)
    block = build_events_block(NOW, [])
    assert block.name == "EVENTS (45 DAYS)" and block.prefix == "EV" and block.max_age == DAILY
    assert block.as_of == datetime(2026, 11, 24, 5, 0, tzinfo=UTC)  # ET midnight
    macro = [f for f in block.facts if f.key.startswith("macro.")]
    assert [f.key for f in macro] == ["macro.2026-11-27.FOMC"]
    keys = [f.key for f in block.facts]
    dates = [f.key.split(".")[1] for f in block.facts if f.key.startswith(("macro.", "opex."))]
    assert dates == sorted(dates)
    assert "opex.2026-12-18" in keys
    assert render_block(block, NOW).startswith("=== EVENTS (45 DAYS) (as of 2026-11-24")


def test_earnings_line_reads_the_blackouts_date(db, monkeypatch) -> None:
    monkeypatch.setattr(
        event_facts,
        "get_fundamental_stats",
        lambda s: FundamentalStats(symbol=s, next_earnings=date(2026, 11, 27)),
    )
    reports = [date(2026, 8, 5), date(2026, 5, 6), date(2026, 2, 4)]
    monkeypatch.setattr(event_facts, "get_earnings_history", lambda: _History({"NVDA": reports}))
    with db() as s:
        for d, close in (
            (date(2026, 8, 4), 100.0),
            (date(2026, 8, 6), 108.0),  # 8%
            (date(2026, 5, 5), 100.0),
            (date(2026, 5, 7), 96.0),  # 4%
            (date(2026, 2, 3), 100.0),
            (date(2026, 2, 5), 110.0),  # 10%
            (date(2026, 11, 20), 130.0),
        ):
            s.add(
                PriceHistoryRow(
                    symbol="NVDA", obs_date=d, open=close, high=close, low=close, close=close
                )
            )
        from src.storage.models import IVHistoryRow

        s.add(IVHistoryRow(symbol="NVDA", obs_date=date(2026, 11, 20), iv=0.50))
    block = build_events_block(NOW, ["NVDA"])
    text = _by_key(block)["earnings.NVDA"]
    assert "NVDA earnings Nov 27 (3 days)" in text
    assert "[M] IV30 move, not a straddle" in text
    assert "implied 5.2%" in text
    assert "last 3 realised moves median 8.0%, max 10.0%" in text
    fact = next(f for f in block.facts if f.key == "earnings.NVDA")
    assert 3.0 in fact.values and any(abs(v - 5.234) < 0.01 for v in fact.values)


def test_no_earnings_history_says_n_0(monkeypatch) -> None:
    monkeypatch.setattr(
        event_facts,
        "get_fundamental_stats",
        lambda s: FundamentalStats(symbol=s, next_earnings=date(2026, 12, 3)),
    )
    block = build_events_block(NOW, ["AMD"])
    text = _by_key(block)["earnings.AMD"]
    assert "last 0 realised moves" in text
    assert "median" not in text
    assert "implied n/a" in text  # no stored IV either


def test_earnings_outside_the_window_or_past_are_left_out(monkeypatch) -> None:
    dates = {"A": date(2027, 1, 20), "B": date(2026, 11, 20), "C": None}
    monkeypatch.setattr(
        event_facts,
        "get_fundamental_stats",
        lambda s: FundamentalStats(symbol=s, next_earnings=dates[s]),
    )
    block = build_events_block(NOW, ["A", "B", "C"])
    assert not any(f.key.startswith("earnings.") for f in block.facts)


def test_exdividend_is_shown(monkeypatch) -> None:
    monkeypatch.setattr(
        event_facts,
        "get_fundamental_stats",
        lambda s: FundamentalStats(
            symbol=s, ex_dividend_date=date(2026, 12, 11), dividend_per_share=0.26
        ),
    )
    text = _by_key(build_events_block(NOW, ["KO"]))["exdiv.KO"]
    assert "KO ex-dividend Dec 11 (17 days)" in text and "$0.26" in text


def _econ(**kw) -> EconEventRow:
    base = dict(
        event_key="k",
        title="CPI m/m",
        playbook_key="cpi",
        scheduled_at=datetime(2026, 11, 24, 13, 30),  # naive UTC = 08:30 ET
        impact="High",
        forecast=None,
        previous=None,
        consensus=None,
        actual=None,
        alerted=False,
    )
    base.update(kw)
    return EconEventRow(**base)


def test_an_unresolved_print_is_shown(news_db) -> None:
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            _econ(
                event_key="2026-11-24T14:00|Retail Sales m/m",
                title="Retail Sales m/m",
                playbook_key="retail_sales",
                scheduled_at=datetime(2026, 11, 24, 14, 0),
            )
        )
        s.add(
            _econ(
                event_key="2026-11-24T14:10|Medium",
                title="Housing",
                impact="Medium",
                playbook_key=None,
                scheduled_at=datetime(2026, 11, 24, 14, 10),
            )
        )
        s.add(
            _econ(
                event_key="2026-11-24T14:50|Fresh",
                title="Fresh Print",
                playbook_key=None,
                scheduled_at=datetime(2026, 11, 24, 14, 50),
            )
        )
        s.add(
            _econ(
                event_key="2026-11-24T13:00|Done",
                title="Done Print",
                actual="0.3%",
                playbook_key=None,
                scheduled_at=datetime(2026, 11, 24, 13, 0),
            )
        )
    block = build_events_block(NOW, [])
    texts = _by_key(block)
    assert texts["unresolved.2026-11-24T14:00|Retail Sales m/m"] == (
        "Nov 24 09:00 ET: Retail Sales m/m, no actual yet"
    )
    unresolved = [k for k in texts if k.startswith("unresolved.")]
    assert len(unresolved) == 1  # not Medium, not within 30 minutes, not already resolved


def test_an_overdue_print_carries_its_date(news_db) -> None:
    """Pre-open review R-4: on 2026-12-02 the brief was shown prints of 11-25 as "Core PCE Price
    Index m/m 08:30 ET: no actual yet", which read as that day's."""
    from src.common.fact_types import shown_facts
    from src.common.grounding import extract_numbers, ground_text
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            _econ(
                event_key="2026-11-18T13:30|CPI m/m",
                forecast="0.3%",
                scheduled_at=datetime(2026, 11, 18, 13, 30),
            )
        )
    block = build_events_block(NOW, [])
    (fact,) = [f for f in block.facts if f.key.startswith("unresolved.")]
    assert fact.text == "Nov 18 08:30 ET: CPI m/m, no actual yet"
    # grounded as the block's other dated facts are: the date's digits are not a fact's values; a
    # review, whose references are every number the prompt shows, may quote the day
    assert fact.values == ()
    sentence = "The print of Nov 18 is still missing."
    shown = shown_facts([block], NOW)
    assert ground_text(sentence, [], shown).dropped == 1
    refs = [v for v, _d, _m in extract_numbers(render_block(block, NOW))]
    assert ground_text(sentence, [], shown, extra_refs=refs).dropped == 0


def test_consensus_comes_from_news_db_only_at_the_same_time(news_db, monkeypatch) -> None:
    from src.news.store.session import news_session

    cal = [MacroEvent(day=date(2026, 11, 27), kind="CPI", time_et="08:30", source="s")]
    monkeypatch.setattr(event_facts, "events_between", lambda a, b: cal)
    with news_session() as s:
        s.add(
            _econ(
                event_key="a",
                scheduled_at=datetime(2026, 11, 27, 13, 30),
                consensus="0.3%",
                forecast="0.3%",
                previous="0.2%",
            )
        )
        s.add(
            _econ(
                event_key="b",
                title="CPI other time",
                scheduled_at=datetime(2026, 11, 27, 15, 0),
                consensus="9.9%",
            )
        )
    text = _by_key(build_events_block(NOW, []))["macro.2026-11-27.CPI"]
    assert "consensus 0.3%" in text and "previous 0.2%" in text
    assert "9.9" not in text


def test_a_missing_news_db_is_named_in_the_note(tmp_path, monkeypatch) -> None:
    import src.news.store.readonly as ro

    ro.reset_engine()
    monkeypatch.setattr(ro, "_resolve_path", lambda: str(tmp_path / "no_news.db"))
    block = build_events_block(NOW, [])
    assert "news.db" in block.note


def test_a_print_with_no_number_is_not_an_unresolved_fact(news_db) -> None:
    """Review I5: FOMC minutes carry High impact but never an actual; a CPI row with a forecast and
    no actual is still unresolved."""
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            _econ(
                event_key="2026-11-24T14:00|FOMC Meeting Minutes",
                title="FOMC Meeting Minutes",
                playbook_key=None,
                scheduled_at=datetime(2026, 11, 24, 14, 0),
            )
        )
        s.add(
            _econ(
                event_key="2026-11-24T13:30|CPI m/m",
                title="CPI m/m",
                playbook_key=None,
                forecast="0.3%",
                scheduled_at=datetime(2026, 11, 24, 13, 30),
            )
        )
    unresolved = [k for k in _by_key(build_events_block(NOW, [])) if k.startswith("unresolved.")]
    assert unresolved == ["unresolved.2026-11-24T13:30|CPI m/m"]
