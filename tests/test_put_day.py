"""The daily "why no puts" message (operator ruling 2026-12-08).

Built after the close from what the day's scans recorded: what opened, what stopped each name
looked at, which names were never looked at, when a recent outsized market day stops weighing on
the premium test, the premium trial's use and the Mastermind's words. Read only.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.config import get_config
from src.common.market_hours import is_trading_day, previous_session
from src.common.universe import invalidate_universe_cache
from src.notify.formatters import format_put_day
from src.reporting.put_day import build_put_day
from src.storage.db import session_scope
from src.storage.models import (
    FillRow,
    OrderRow,
    PriceHistoryRow,
    RiskVerdictRow,
    SizingActionRow,
)

DAY = date(2026, 12, 7)  # a Monday
NOON_UTC = datetime(2026, 12, 7, 17, 0)  # 12:00 ET, stored naive
WOULD_OWN = ["AAPL", "BAC", "MSFT", "NVDA", "QQQ", "SOFI", "V"]


@pytest.fixture(autouse=True)
def _universe(monkeypatch):
    monkeypatch.setattr(
        get_config(),
        "universe",
        {"would_own": WOULD_OWN, "actively_wheeling": WOULD_OWN, "sectors": {}},
    )
    invalidate_universe_cache()
    yield
    invalidate_universe_cache()


def verdict(symbol: str, *reasons: str, stage: str = "risk_gate", when: datetime = NOON_UTC):
    with session_scope() as s:
        s.add(
            RiskVerdictRow(
                candidate_id=f"{symbol}-{len(reasons)}-{'-'.join(reasons)}",
                verdict="reject" if reasons else "pass",
                reasons=list(reasons),
                symbol=symbol,
                strategy="cash_secured_put",
                stage=stage if reasons else "passed",
                created_at=when,
            )
        )


def opened(symbol: str, strike: float, qty: float, *, trial: bool = False) -> None:
    with session_scope() as s:
        order = OrderRow(
            candidate_id=f"o-{symbol}",
            state="filled",
            filled_qty=qty,
            created_at=NOON_UTC,
            snapshot={
                "strategy": "cash_secured_put",
                "underlying": symbol,
                "strike": strike,
                "expiry": "2026-12-18",
                "contracts": int(qty),
                "premium_trial": trial,
            },
        )
        s.add(order)
        s.flush()
        s.add(
            FillRow(
                order_id=order.id,
                candidate_id=order.candidate_id,
                action="SELL",
                filled_qty=qty,
                avg_price=0.4,
                filled_at=NOON_UTC,
            )
        )


def market_bars(symbol: str, *, jump_on: date | None = None, jump: float = 0.07) -> None:
    """Quiet 0.5% days up to DAY, with one outsized day."""
    days: list[date] = [DAY]
    while len(days) < 60:
        days.append(previous_session(days[-1]))
    days.reverse()
    price = 600.0
    with session_scope() as s:
        for i, day in enumerate(days):
            move = jump if day == jump_on else (0.005 if i % 2 else -0.005)
            price *= 1 + move
            s.add(
                PriceHistoryRow(
                    symbol=symbol, obs_date=day, open=price, high=price, low=price, close=price
                )
            )


def build(**kw):
    kw.setdefault("positions", [])
    kw.setdefault("net_liq", 600_000.0)
    kw.setdefault("thesis", None)
    return build_put_day(DAY, **kw)


def test_each_name_is_put_under_what_stopped_its_closest_contract():
    verdict("NVDA", "delta_out_of_range", "premium_below_fair_value", stage="generator")
    verdict("NVDA", "premium_below_fair_value", stage="generator")
    verdict("QQQ", "iv_rv_below_minimum")
    verdict("SOFI", "earnings_blackout", "premium_below_fair_value")
    verdict("BAC", "scale_in_zone_not_reached", stage="generator")
    verdict("MSFT", "illiquid_spread_wide", "delta_out_of_range", stage="generator")

    report = build()

    assert report.checked == 5
    assert report.blocked == {
        "premium": ["NVDA", "QQQ"],
        "earnings": ["SOFI"],
        "lower_price": ["BAC"],
        "no_contract": ["MSFT"],
    }
    assert report.not_checked == ["AAPL", "V"]
    assert report.opened == []


def test_only_the_days_own_verdicts_count():
    verdict("NVDA", "premium_below_fair_value", when=NOON_UTC - timedelta(days=3))
    assert build().checked == 0


def test_opened_puts_and_claude_stops_are_listed():
    verdict("BAC")
    verdict("QQQ")
    opened("BAC", 46.0, 7)
    opened("MSFT", 400.0, 1, trial=True)
    with session_scope() as s:
        s.add(
            SizingActionRow(
                candidate_id="x",
                underlying="QQQ",
                strategy="cash_secured_put",
                right="P",
                strike=600.0,
                expiry=date(2026, 12, 18),
                premium=1.2,
                regime="normal",
                record_key="x:claude_cut",
                kind="claude_cut",
                deterministic_contracts=1,
                sent_contracts=0,
                reason="events",
                action_day=DAY,
                created_at=NOON_UTC,
            )
        )

    report = build()

    assert report.opened == ["BAC 46P ×7", "MSFT 400P ×1 (premium trial)"]
    assert report.claude_stopped == ["QQQ"]


def test_an_outsized_market_day_says_when_it_stops_counting():
    jump_day = date(2026, 11, 23)
    market_bars("QQQ", jump_on=jump_day)
    verdict("NVDA", "premium_below_fair_value")

    hint = build().ease

    assert hint is not None
    assert (hint.symbol, hint.move_day, round(hint.move_pct)) == ("QQQ", jump_day, 7)
    sessions = [jump_day]
    while len(sessions) <= 30:
        day = sessions[-1] + timedelta(days=1)
        while not is_trading_day(day):
            day += timedelta(days=1)
        sessions.append(day)
    assert (hint.short_clears, hint.long_clears) == (sessions[20], sessions[30])


def test_a_quiet_market_gives_no_date():
    market_bars("QQQ")
    verdict("NVDA", "premium_below_fair_value")
    assert build().ease is None


def test_the_trial_line_follows_its_config(monkeypatch):
    cfg = get_config()
    assert build().trial is None
    monkeypatch.setattr(
        cfg,
        "risk",
        {**cfg.risk, "premium_trial": {"enabled": True, "start_date": "2026-12-10"}},
    )
    assert build().trial is not None
    assert build().trial.starts == date(2026, 12, 10)


def test_the_message_reads_in_plain_words():
    market_bars("QQQ", jump_on=date(2026, 11, 23))
    verdict("NVDA", "premium_below_fair_value")
    verdict("QQQ", "premium_below_fair_value")
    verdict("BAC", "scale_in_zone_not_reached")

    text = format_put_day(build(thesis="Stay light into CPI. Add after it. A third sentence."))

    assert text.startswith("Puts, Mon 7 Dec: none opened.")
    assert "2 didn't pay enough for how much they have been moving: NVDA, QQQ" in text
    assert "1 is waiting for a lower price before adding: BAC" in text
    assert "Not looked at today: AAPL, MSFT, SOFI, V" in text
    assert "QQQ's +7.0% day on 23 Nov" in text
    assert "in Claude's words" in text and "Stay light into CPI." in text
    # no code names reach the operator
    assert "premium_below_fair_value" not in text and "scale_in" not in text
    assert len(text) < 1500


def test_a_day_with_no_scan_says_so():
    assert "No put scan was recorded" in format_put_day(build())


def test_the_message_is_sent_once_a_day(monkeypatch):
    import asyncio

    from src.orchestrator import eod_report

    sent: list[tuple[str, str]] = []

    async def fake_notice(text: str, *, thread: str = "account") -> bool:
        sent.append((thread, text))
        return True

    monkeypatch.setattr("src.notify.notices.send_notice", fake_notice)
    verdict("NVDA", "premium_below_fair_value")
    account = type("A", (), {"net_liquidation": 600_000.0})()

    asyncio.run(eod_report._send_put_day(DAY, [], account))
    asyncio.run(eod_report._send_put_day(DAY, [], account))

    assert [thread for thread, _ in sent] == ["csp"]


def test_nothing_is_sent_on_a_day_the_market_is_shut(monkeypatch):
    import asyncio

    from src.orchestrator import eod_report

    sent: list[str] = []

    async def fake_notice(text: str, *, thread: str = "account") -> bool:
        sent.append(text)
        return True

    monkeypatch.setattr("src.notify.notices.send_notice", fake_notice)
    account = type("A", (), {"net_liquidation": 600_000.0})()
    asyncio.run(eod_report._send_put_day(date(2026, 12, 5), [], account))  # a Saturday
    assert sent == []


def test_stored_reasons_may_be_a_json_string():
    """Rows written by older code hold the list as JSON text."""
    with session_scope() as s:
        s.add(
            RiskVerdictRow(
                candidate_id="j",
                verdict="reject",
                reasons=json.dumps(["premium_below_fair_value"]),
                symbol="NVDA",
                strategy="cash_secured_put",
                stage="generator",
                created_at=NOON_UTC.replace(tzinfo=UTC),
            )
        )
    assert build().blocked == {"premium": ["NVDA"]}


def test_a_name_that_passed_but_never_opened_is_not_lost():
    verdict("NVDA")  # passed, then not sent or not filled
    verdict("QQQ", "top_n_not_surfaced", stage="top_n")  # passed, ranked below the day's cut
    verdict("BAC")
    opened("BAC", 46.0, 1)

    report = build()

    assert report.unopened == ["NVDA", "QQQ"]
    assert report.blocked == {}
    assert "2 had a put that passed but did not open: NVDA, QQQ" in format_put_day(report)


def test_a_put_that_pays_too_little_is_a_premium_matter():
    verdict("NVDA", "premium_below_fair_value", "roc_below_minimum", stage="generator")
    assert build().blocked == {"premium": ["NVDA"]}


def test_live_mode_shows_no_trial_line(monkeypatch):
    from src.common.config import Config

    cfg = get_config()
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": {"enabled": True}})
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert build().trial is None


def test_a_broken_price_row_loses_only_the_easing_date():
    market_bars("QQQ", jump_on=date(2026, 11, 23))
    with session_scope() as s:
        bad = s.query(PriceHistoryRow).filter_by(symbol="QQQ", obs_date=date(2026, 12, 1)).one()
        bad.close = 0.0
    verdict("NVDA", "premium_below_fair_value")

    report = build()

    assert report.ease is None
    assert report.blocked == {"premium": ["NVDA"]}
