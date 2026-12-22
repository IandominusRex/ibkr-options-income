"""Mastermind B2 Task 10: the 08:45 deterministic check and the amendments (spec §9.1; plan R-C5,
R-C6; the orchestrator's market-wide trigger ruling of 2026-11-30). Prices, releases and report
dates are injected and the Claude CLI is faked: no network and no real call."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.claude.fact_context import FACT_RULES, FactContext
from src.common import brief_view, plan_view
from src.common.config import get_config
from src.common.fact_types import Fact
from src.mastermind import amend, brief, check, context, store, trading_read
from src.mastermind.trading_read import TriggerView
from src.news.schemas import EconEventView
from src.storage.models import PriceHistoryRow
from tests.test_mastermind_brief import FakeCli, ok, timeout

# 2026-12-02 is a Wednesday; 13:45Z is its 08:45 ET. The brief that planned it ran Tuesday evening.
DAY = date(2026, 12, 2)
PRIOR = date(2026, 12, 1)
NOW = datetime(2026, 12, 2, 13, 45, tzinfo=UTC)
MIDDAY = datetime(2026, 12, 2, 17, 0, tzinfo=UTC)
EVENING = datetime(2026, 12, 1, 22, 30)  # naive UTC, as the store writes it
FAR = date(2027, 1, 28)
ROOT = Path(__file__).resolve().parents[1]

PLAN_FACTS = {
    "MK3": ["gex.SPY.put_wall", "SPY put wall 600.00", [600.0], True],
    "NM4": ["name.NVDA.support.1", "NVDA support $95.00", [95.0], True],
}
SHOWN = {"BK1": Fact("account.nlv", "NLV $100,000", (100000.0,))}
# closes of 96 and 100 with a high-low range of 2: ATR14 is 2, so a gap past 3 flags
QUOTES = {"NVDA": 96.0, "AMD": 100.0, "SPY": 610.0}
# the real readers, kept before the autouse fixture below fakes them
REAL_PREMARKET, REAL_EARNINGS = check.premarket_price, check.next_earnings


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    monkeypatch.setattr(plan_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _add(row: object) -> int:
    with store.mastermind_session() as s:
        s.add(row)
        s.flush()
        return int(row.id)  # type: ignore[attr-defined]


def _item(brief_id: int, symbol: str, lots: int, **kw: object) -> None:
    _add(
        store.MmPlanItemRow(
            brief_id=brief_id, day=DAY, symbol=symbol, stance="hold", max_new_lots=lots, **kw
        )
    )


@pytest.fixture
def prices(db):
    with db() as s:
        for symbol, close in QUOTES.items():
            for day in (date(2026, 11, 10 + i) for i in range(1, 21)):
                s.add(
                    PriceHistoryRow(
                        symbol=symbol,
                        obs_date=day,
                        open=close,
                        high=close + 1,
                        low=close - 1,
                        close=close,
                    )
                )
            s.add(
                PriceHistoryRow(
                    symbol=symbol,
                    obs_date=PRIOR,
                    open=close,
                    high=close + 1,
                    low=close - 1,
                    close=close,
                )
            )
    return db


@pytest.fixture
def plan(prices, mm) -> int:
    """Wednesday's plan: a thesis falsifier on the SPY put wall, NVDA with a falsifier on its
    support, AMD without one."""
    brief_id = _add(
        store.MmBriefRow(
            run_id=1,
            kind="brief",
            day=DAY,
            created_at=EVENING,
            facts=PLAN_FACTS,
            falsifiers=[{"fact": "MK3", "direction": "below", "level": 600.0}],
        )
    )
    _item(brief_id, "NVDA", 2, falsifier={"fact": "NM4", "direction": "below", "level": 95.0})
    _item(brief_id, "AMD", 3)
    return brief_id


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """The check's readers and the fact layer, faked: a test overrides what it measures."""
    monkeypatch.setattr(check, "premarket_price", lambda symbol, day: QUOTES.get(symbol))
    monkeypatch.setattr(check, "next_earnings", lambda symbol: FAR)
    monkeypatch.setattr(
        context,
        "brief_context",
        lambda names, now: FactContext(
            f"=== FACTS ===\n(stub)\n\n{FACT_RULES}", dict(SHOWN), 40, "ctx123456789"
        ),
    )


def _fake(monkeypatch: pytest.MonkeyPatch, *results) -> FakeCli:
    fake = FakeCli(*results)
    monkeypatch.setattr(brief, "run_claude", fake)
    return fake


def _amend_reply(*symbols: str, stance: str = "no_adds") -> dict:
    return {
        "names": [
            {"symbol": s, "stance": stance, "max_new_lots": 0, "reasons": ["BK1"]} for s in symbols
        ]
    }


def _rows(model) -> list:
    with store.mastermind_session() as s:
        rows = s.query(model).order_by(model.id).all()
        s.expunge_all()
        return rows


def _runs() -> list[tuple[str, str, str | None]]:
    return [(r.kind, r.status, r.cause) for r in _rows(store.MmRunRow)]


def _amendments() -> list:
    return [r for r in _rows(store.MmBriefRow) if r.kind == "amend"]


def _flags(quotes: dict, *, prints: list | None = None, reports: tuple[str, ...] = ()):
    return check.flags(
        DAY,
        NOW,
        premarket=quotes.get,
        econ=lambda start, end: list(prints or []),
        earnings=lambda symbol: DAY if symbol in reports else FAR,
    )


def _print(
    title: str,
    actual: str | None,
    consensus: str | None,
    *,
    impact: str = "High",
    at: datetime = datetime(2026, 12, 2, 13, 30, tzinfo=UTC),
) -> EconEventView:
    return EconEventView(
        event_key=f"{title}|{at}",
        title=title,
        scheduled_at=at,
        impact=impact,
        actual=actual,
        consensus=consensus,
    )


# --------------------------------------------------------------------------- #
# The four causes
# --------------------------------------------------------------------------- #


def test_a_falsifier_below_its_level_flags_its_name(plan) -> None:
    found, states = _flags({**QUOTES, "NVDA": 94.9})  # 1.1 under the close: no gap
    assert [(f.symbol, f.cause) for f in found] == [("NVDA", "falsifier")]
    assert "94.90" in found[0].detail and "95.00" in found[0].detail
    assert states == [("MK3", "held"), ("NM4", "fired")]
    found, states = _flags(QUOTES)
    assert found == [] and states == [("MK3", "held"), ("NM4", "held")]


def test_an_above_falsifier_fires_over_its_level(plan, mm) -> None:
    _item(plan, "SPY", 1, falsifier={"fact": "MK3", "direction": "above", "level": 600.0})
    found, _ = _flags(QUOTES)
    assert [(f.symbol, f.cause) for f in found] == [("SPY", "falsifier")]


def test_a_fired_thesis_falsifier_flags_no_name(plan, monkeypatch) -> None:
    """Orchestrator ruling: the thesis names no item, so its flag amends nothing by itself."""
    found, states = _flags({**QUOTES, "SPY": 590.0})
    assert [(f.symbol, f.cause) for f in found] == [(None, "falsifier")]
    assert states[0] == ("MK3", "fired")

    monkeypatch.setattr(check, "premarket_price", lambda s, d: {**QUOTES, "SPY": 590.0}.get(s))
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    check.run_check(NOW)
    assert fake.calls == [] and _amendments() == []
    assert _runs() == [("check", "ok", None)]
    (row,) = _rows(store.MmCheckRow)
    assert [(f["symbol"], f["cause"]) for f in row.flags] == [(None, "falsifier")]


def test_a_print_outside_its_playbook_tolerance_flags_every_planned_name(plan) -> None:
    prints = [
        _print("CPI m/m", "0.5%", "0.3%"),  # 0.2 past a tolerance of 0.05
        _print("CPI y/y", "3.0%", "3.0%"),  # inside it
        _print("Unemployment Claims", "300K", "200K", impact="Medium"),
        _print("FOMC Member Speaks", "5", "1"),  # no playbook entry
        _print("Core CPI m/m", "0.9%", None),  # nothing to differ from
        _print("Non-Farm Employment Change", None, "150K"),  # not out yet
    ]
    found, _ = _flags(QUOTES, prints=prints)
    assert [(f.symbol, f.cause) for f in found] == [("AMD", "print"), ("NVDA", "print")]
    assert all("CPI m/m" in f.detail and "0.5%" in f.detail for f in found)


def test_the_releases_read_are_those_since_the_previous_close(plan) -> None:
    seen: list[tuple[datetime, datetime]] = []

    def econ(start: datetime, end: datetime) -> list:
        seen.append((start, end))
        return []

    check.flags(DAY, NOW, premarket=QUOTES.get, econ=econ, earnings=lambda s: FAR)
    assert seen == [(datetime(2026, 12, 1, 21, 0, tzinfo=UTC), NOW)]  # Tuesday's 16:00 ET


def test_a_report_before_the_open_flags_the_name(plan) -> None:
    found, _ = _flags(QUOTES, reports=("AMD", "TSLA"))  # TSLA is not planned
    assert [(f.symbol, f.cause) for f in found] == [("AMD", "earnings")]
    assert str(DAY) in found[0].detail


@pytest.mark.parametrize("amd", [103.1, 96.9])
def test_a_gap_beyond_one_and_a_half_atr_flags_the_name(plan, amd: float) -> None:
    found, _ = _flags({**QUOTES, "AMD": amd, "NVDA": 98.9})  # NVDA: 2.9 of a 3.0 limit
    assert [(f.symbol, f.cause) for f in found] == [("AMD", "gap")]
    assert "ATR" in found[0].detail


def test_no_premarket_price_is_unmeasured_never_fired(plan, monkeypatch) -> None:
    # a level whose symbol has no price at all: unmeasured, and no flag
    brief_id = _add(
        store.MmBriefRow(
            run_id=2,
            kind="amend",
            day=DAY,
            created_at=datetime(2026, 12, 2, 13, 0),
            facts={"NM9": ["name.PLTR.support.1", "PLTR support $50.00", [50.0], True]},
        )
    )
    _item(brief_id, "PLTR", 1, falsifier={"fact": "NM9", "direction": "below", "level": 50.0})
    found, states = _flags({})
    assert ("NM9", "unmeasured") in states
    assert [f for f in found if f.symbol == "PLTR"] == []
    # the gap with no pre-market price: unmeasured, never flagged, whatever the closes did
    assert [f for f in found if f.cause == "gap"] == []

    monkeypatch.setattr(check, "premarket_price", lambda symbol, day: None)
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    check.run_check(NOW)
    (row,) = _rows(store.MmCheckRow)
    assert "premarket" in row.unmeasured
    assert {"fact": "NM9", "state": "unmeasured"} in row.falsifiers
    assert row.flags == [] and fake.calls == []


def test_without_a_premarket_price_a_falsifier_reads_the_last_close(plan, db) -> None:
    """Orchestrator ruling: the pre-market price, else the last close; only no price at all is
    unmeasured."""
    with db() as s:
        bar = s.query(PriceHistoryRow).filter_by(symbol="NVDA", obs_date=PRIOR).one()
        bar.close = 94.0
    found, states = _flags({})
    assert states == [("MK3", "held"), ("NM4", "fired")]
    assert [(f.symbol, f.cause) for f in found] == [("NVDA", "falsifier")]
    # a pre-market price back over the level takes precedence over that close
    found, states = _flags({"NVDA": 95.5})
    assert states[1] == ("NM4", "held")


# --------------------------------------------------------------------------- #
# The run: the check row and its amendment
# --------------------------------------------------------------------------- #


def test_the_check_writes_its_row_and_amends_the_flagged_names(plan, monkeypatch) -> None:
    monkeypatch.setattr(check, "premarket_price", lambda s, d: {**QUOTES, "NVDA": 94.9}.get(s))
    monkeypatch.setattr(check, "news_events", lambda start, end: [])
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    run_id = check.run_check(NOW)
    assert _runs() == [("check", "ok", None), ("amend", "ok", None)]
    (row,) = _rows(store.MmCheckRow)
    assert (row.run_id, row.day, row.unmeasured) == (run_id, DAY, [])
    assert [(f["symbol"], f["cause"]) for f in row.flags] == [("NVDA", "falsifier")]
    assert row.falsifiers == [{"fact": "MK3", "state": "held"}, {"fact": "NM4", "state": "fired"}]

    (amended,) = _amendments()
    assert (amended.day, amended.names, amended.trigger_ids) == (DAY, ["NVDA"], [])
    assert (amended.failed, amended.n_items) == (False, 1)
    assert amended.created_at == NOW.replace(tzinfo=None)
    ((prompt, kw),) = fake.calls
    assert "=== FLAGGED NAMES ===" in prompt and "NVDA: falsifier: NVDA at 94.90" in prompt
    assert kw["usage_kind"] == "mastermind_amend"


def test_a_missing_news_file_flags_nothing_and_says_so(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply()))
    check.run_check(NOW)  # the autouse news isolation points news.db at a missing file
    (row,) = _rows(store.MmCheckRow)
    assert row.unmeasured == ["news"] and row.flags == [] and fake.calls == []


def test_the_news_database_is_read_through_the_read_only_session(
    plan, news_db, monkeypatch
) -> None:
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    with news_session() as s:
        for key, at, actual in (
            ("today", datetime(2026, 12, 2, 13, 30), "0.5%"),
            ("before the close", datetime(2026, 12, 1, 13, 30), "0.9%"),
        ):
            s.add(
                EconEventRow(
                    event_key=key,
                    title="CPI m/m",
                    scheduled_at=at,
                    impact="High",
                    consensus="0.3%",
                    actual=actual,
                    alerted=False,
                )
            )
    _fake(monkeypatch, ok(_amend_reply("NVDA", "AMD")))
    check.run_check(NOW)
    (row,) = _rows(store.MmCheckRow)
    assert row.unmeasured == []
    assert [(f["symbol"], f["cause"]) for f in row.flags] == [("AMD", "print"), ("NVDA", "print")]
    assert all("0.5%" in f["detail"] for f in row.flags)
    assert _amendments()[0].names == ["AMD", "NVDA"]


def test_an_amendment_supersedes_only_its_names(plan, monkeypatch) -> None:
    morning = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    assert plan_view.csp_cap("NVDA", morning) == plan_view.PlanCap("hold", 2, plan)
    _fake(monkeypatch, ok(_amend_reply("NVDA", "AMD")))  # AMD was not asked about
    run_id = amend.run_amendment(NOW, ["NVDA"], {"NVDA": "gap: down"}, intraday=False)
    (amended,) = _amendments()
    assert (amended.run_id, amended.dropped["unknown_symbol"]) == (run_id, 1)
    assert plan_view.csp_cap("NVDA", morning) == plan_view.PlanCap("no_adds", 0, amended.id)
    assert plan_view.csp_cap("AMD", morning) == plan_view.PlanCap("hold", 3, plan)
    assert plan_view.amended_since("NVDA", datetime(2026, 12, 2, 13, 40, tzinfo=UTC))


@pytest.mark.parametrize(
    ("at", "cause"),
    [
        (datetime(2026, 12, 2, 14, 19, tzinfo=UTC), None),  # 09:19 ET
        (datetime(2026, 12, 2, 14, 20, tzinfo=UTC), "late"),  # 09:20 ET
        (datetime(2026, 12, 2, 15, 0, tzinfo=UTC), "late"),
    ],
)
def test_a_flag_after_the_deadline_records_late_and_calls_nothing(
    plan, monkeypatch, at: datetime, cause: str | None
) -> None:
    monkeypatch.setattr(check, "premarket_price", lambda s, d: {**QUOTES, "NVDA": 94.9}.get(s))
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    check.run_check(at)
    if cause is None:
        assert len(fake.calls) == 1 and len(_amendments()) == 1
        return
    assert fake.calls == [] and _amendments() == []
    assert _runs() == [("check", "missing", "late")]
    assert len(_rows(store.MmCheckRow)) == 1  # the flags are still recorded


def test_a_flag_with_no_budget_left_records_budget(plan, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "amendments_per_day", 0)
    monkeypatch.setattr(check, "premarket_price", lambda s, d: {**QUOTES, "NVDA": 94.9}.get(s))
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    check.run_check(NOW)
    assert fake.calls == [] and _runs() == [("check", "missing", "budget")]


def test_a_check_with_no_plan_flags_nothing(prices, mm, monkeypatch) -> None:
    monkeypatch.setattr(check, "news_events", lambda s, e: [_print("CPI m/m", "0.9%", "0.3%")])
    fake = _fake(monkeypatch, ok(_amend_reply()))
    check.run_check(NOW)
    (row,) = _rows(store.MmCheckRow)
    assert (row.flags, row.falsifiers, fake.calls) == ([], [], [])


def test_a_crash_in_the_check_is_recorded(plan, monkeypatch) -> None:
    def boom(symbol):
        raise RuntimeError("disk")

    monkeypatch.setattr(check, "next_earnings", boom)
    with pytest.raises(RuntimeError):
        check.run_check(NOW)
    assert _runs() == [("check", "missing", "error")]


# --------------------------------------------------------------------------- #
# The default readers
# --------------------------------------------------------------------------- #


def _frame(day: date, close: float):
    import pandas as pd

    index = pd.DatetimeIndex(
        [
            pd.Timestamp(f"{day} 08:00", tz="America/New_York"),
            pd.Timestamp(f"{day} 08:40", tz="America/New_York"),
        ]
    )
    return pd.DataFrame({"Close": [close - 1, close]}, index=index)


def test_the_premarket_price_is_the_last_bar_of_the_day(monkeypatch) -> None:
    import pandas as pd

    frames = {"NVDA": _frame(DAY, 101.5), "AMD": _frame(PRIOR, 99.0), "SPY": pd.DataFrame()}

    class Provider:
        def get_intraday(self, symbol, *, interval, days):
            assert (interval, days) == ("5m", 1)
            if symbol == "QQQ":
                raise RuntimeError("down")
            return frames[symbol]

    monkeypatch.setattr(check, "get_intraday_price_provider", Provider)
    assert REAL_PREMARKET("NVDA", DAY) == 101.5
    assert REAL_PREMARKET("AMD", DAY) is None  # yesterday's bar is no pre-market price
    assert REAL_PREMARKET("SPY", DAY) is None
    assert REAL_PREMARKET("QQQ", DAY) is None


def test_the_earnings_reader_never_raises(monkeypatch) -> None:
    class Stats:
        next_earnings = DAY

    monkeypatch.setattr(check, "get_fundamental_stats", lambda symbol: Stats())
    assert REAL_EARNINGS("NVDA") == DAY

    def boom(symbol):
        raise RuntimeError("down")

    monkeypatch.setattr(check, "get_fundamental_stats", boom)
    assert REAL_EARNINGS("NVDA") is None


# --------------------------------------------------------------------------- #
# The budget
# --------------------------------------------------------------------------- #


def _triggers(monkeypatch: pytest.MonkeyPatch, rows: list[TriggerView]) -> list[TriggerView]:
    monkeypatch.setattr(
        trading_read, "triggers_after", lambda after: [t for t in rows if t.trigger_id > after]
    )
    monkeypatch.setattr(
        trading_read,
        "trigger_kinds",
        lambda ids: {t.trigger_id: t.kind for t in rows if t.trigger_id in set(ids)},
    )
    return rows


def _trigger(
    trigger_id: int, kind: str = "name_move", names: tuple[str, ...] = ("NVDA",), day: date = DAY
) -> TriggerView:
    return TriggerView(trigger_id, MIDDAY, day, kind, names, f"detail {trigger_id}")


def test_the_amendment_budget_is_shared_with_intraday(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    rows = _triggers(monkeypatch, [])
    amend.run_amendment(NOW, ["NVDA"], {"NVDA": "gap"}, intraday=False)  # 1 of 3
    for trigger_id in (1, 2):  # intraday 1 and 2 of 2
        rows.append(_trigger(trigger_id))
        amend.run_intraday(MIDDAY)
    assert len(fake.calls) == 3
    rows.append(_trigger(3))
    amend.run_intraday(MIDDAY)  # the intraday share is spent: no run, no row (MM-2)
    amend.run_amendment(NOW, ["NVDA"], {}, intraday=False)
    assert len(fake.calls) == 3
    assert _runs()[3:] == [("amend", "missing", "budget")]
    assert [a.trigger_ids for a in _amendments()] == [[], [1], [2]]


def test_only_two_amendments_a_day_come_from_triggers(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    rows = _triggers(monkeypatch, [])
    for trigger_id in (1, 2, 3):
        rows.append(_trigger(trigger_id))
        amend.run_intraday(MIDDAY)
    assert len(fake.calls) == 2
    assert _runs() == [("amend", "ok", None)] * 2  # the third poll opened no run (MM-2)
    amend.run_amendment(NOW, ["NVDA"], {}, intraday=False)  # the third of the day is still free
    assert len(fake.calls) == 3


def test_a_retry_spends_the_amendment_budget(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, timeout())
    amend.run_amendment(NOW, ["NVDA"], {}, intraday=False)  # two calls
    amend.run_amendment(NOW, ["NVDA"], {}, intraday=False)  # one left: no retry
    assert len(fake.calls) == 3
    assert _runs() == [("amend", "missing", "timeout")] * 2
    assert plan_view.csp_cap("NVDA", MIDDAY) == plan_view.PlanCap("hold", 2, plan)


# --------------------------------------------------------------------------- #
# The intraday poll
# --------------------------------------------------------------------------- #


def test_an_idle_intraday_poll_writes_nothing(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    rows = _triggers(monkeypatch, [])
    assert amend.run_intraday(MIDDAY) == 0
    rows.append(_trigger(1, day=PRIOR))  # yesterday's never amends today
    assert amend.run_intraday(MIDDAY) == 0
    assert fake.calls == [] and _runs() == []


def test_a_consumed_trigger_is_not_amended_again(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    rows = _triggers(monkeypatch, [_trigger(4)])
    amend.run_intraday(MIDDAY)
    assert amend.run_intraday(MIDDAY) == 0 and len(fake.calls) == 1
    rows.append(_trigger(9, names=("AMD",)))
    amend.run_intraday(MIDDAY)
    assert [(a.names, a.trigger_ids) for a in _amendments()] == [(["NVDA"], [4]), (["AMD"], [9])]


def test_an_amendment_is_stamped_after_the_trigger_it_answers(plan, monkeypatch) -> None:
    """Review fix F4: a trigger recorded after the poll started but read by the same run must not
    get an amendment stamped before it, or ``plan_view.amended_since`` (needs created_at > the
    trigger's) never lifts the pause."""
    _fake(monkeypatch, ok(_amend_reply("NVDA")))
    late = datetime(2026, 12, 2, 17, 0, 30, tzinfo=UTC)  # 30 s after the poll's start, MIDDAY
    _triggers(monkeypatch, [TriggerView(5, late, DAY, "name_move", ("NVDA",), "x")])
    amend.run_intraday(MIDDAY)
    (row,) = _amendments()
    assert row.created_at.replace(tzinfo=UTC) > late
    assert plan_view.amended_since("NVDA", late) is True


def test_a_failed_amendment_consumes_its_triggers(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(text="no"))
    _triggers(monkeypatch, [_trigger(4)])
    amend.run_intraday(MIDDAY)
    assert amend.run_intraday(MIDDAY) == 0 and len(fake.calls) == 1


@pytest.mark.parametrize("kind", ["regime", "breaker", "index_shock"])
def test_a_market_wide_trigger_amends_every_planned_name(plan, monkeypatch, kind: str) -> None:
    """Orchestrator ruling: a market-wide trigger names only its subject; the amendment covers
    every name in today's plan, with the names of the name moves."""
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA", "AMD", "PLTR")))
    subject = () if kind == "breaker" else ("QQQ",)
    _triggers(monkeypatch, [_trigger(1, kind, subject), _trigger(2, names=("PLTR",))])
    amend.run_intraday(MIDDAY)
    (amended,) = _amendments()
    assert amended.names == ["AMD", "NVDA", "PLTR"] and amended.trigger_ids == [1, 2]
    assert amended.n_items == 3
    ((prompt, _),) = fake.calls
    assert f"AMD: {kind}: detail 1" in prompt and f"NVDA: {kind}: detail 1" in prompt
    assert "PLTR: name_move: detail 2" in prompt


def test_two_causes_on_one_name_are_both_given(plan, monkeypatch) -> None:
    triggers = [_trigger(1, "breaker", ()), _trigger(2)]
    names, causes = amend.affected(triggers, ["AMD", "NVDA"])
    assert names == ["AMD", "NVDA"]
    assert causes["NVDA"] == "breaker: detail 1; name_move: detail 2"


def test_a_market_wide_trigger_with_no_plan_calls_nothing(prices, mm, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply()))
    _triggers(monkeypatch, [_trigger(1, "breaker", ()), _trigger(2, "index_shock", ("SPY",))])
    assert amend.run_intraday(MIDDAY) == 0
    assert fake.calls == [] and _runs() == []


def test_no_brief_no_intraday_amendment(prices, mm, monkeypatch) -> None:
    """Pre-open ruling R-T3: an amendment amends a brief (spec §9.1, §9.3). A held name's move on a
    day with none calls no model, writes nothing and leaves its trigger unconsumed."""
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    _triggers(monkeypatch, [_trigger(1)])
    before = amend.consumed_trigger_id(DAY)
    assert amend.run_intraday(MIDDAY) == 0
    assert fake.calls == [] and _runs() == [] and _amendments() == []
    assert amend.consumed_trigger_id(DAY) == before == 0
    assert brief_view.day_state(DAY) == ("missing", "no_plan")


def test_with_a_brief_the_intraday_amendment_still_runs(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    _triggers(monkeypatch, [_trigger(1)])
    assert amend.run_intraday(MIDDAY) > 0
    (amended,) = _amendments()
    assert (amended.names, amended.trigger_ids, amended.n_items) == (["NVDA"], [1], 1)
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "kw",
    [{"failed": True}, {"backend": "ollama"}, {"kind": "amend"}],
    ids=["failed", "ollama", "an_amendment_only"],
)
def test_a_failed_brief_is_no_brief(prices, mm, monkeypatch, kw: dict) -> None:
    row = {"run_id": 1, "kind": "brief", "day": DAY, "created_at": EVENING, **kw}
    _item(_add(store.MmBriefRow(**row)), "NVDA", 2)
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    _triggers(monkeypatch, [_trigger(1)])
    assert amend.run_intraday(MIDDAY) == 0
    assert fake.calls == [] and _runs() == []


def test_has_brief_reads_unreadable_store_as_false(plan, tmp_path, monkeypatch) -> None:
    assert brief_view.has_brief(DAY) is True
    assert brief_view.has_brief(PRIOR) is False
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database, whatever its name says " * 40)
    monkeypatch.setattr(brief_view, "_path", lambda: broken)
    assert brief_view.has_brief(DAY) is False


def test_an_idle_poll_loads_no_prompt_stack() -> None:
    """R-C7: the poll reads the trigger table before it imports the prompt stack."""
    code = "import json, sys\nimport src.mastermind.amend\nprint(json.dumps(sorted(sys.modules)))\n"
    env = {**os.environ, "IBKR_CONFIG_USE_EXAMPLES": "1"}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True
    )
    loaded = json.loads(out.stdout.strip().splitlines()[-1])
    heavy = [
        m
        for m in loaded
        if m.split(".")[0] in ("pandas", "yfinance", "scipy")
        or m.startswith(("src.claude", "src.reporting", "src.mastermind.context"))
    ]
    assert heavy == []


# --------------------------------------------------------------------------- #
# A spent budget stops the polling (week review MM-2)
# --------------------------------------------------------------------------- #


def _intraday_amend_row(created: datetime, ids: list[int]) -> None:
    _add(
        store.MmBriefRow(
            run_id=9, kind="amend", day=DAY, created_at=created, trigger_ids=ids, names=["NVDA"]
        )
    )


def test_a_spent_budget_opens_no_run(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    _intraday_amend_row(EVENING, [1])
    _intraday_amend_row(EVENING, [2])
    _triggers(monkeypatch, [_trigger(3)])
    assert amend.run_intraday(MIDDAY) == 0
    assert fake.calls == [] and _runs() == []
    assert amend.consumed_trigger_id(DAY) == 2  # the trigger stays unconsumed, nothing written


def test_the_budget_reads_spent_from_the_intraday_share_or_the_day(mm) -> None:
    assert brief_view.amend_budget_spent(DAY) is False
    _intraday_amend_row(EVENING, [])  # a pre-open amendment: no trigger ids
    _intraday_amend_row(EVENING, [1])
    assert brief_view.amend_budget_spent(DAY) is False  # 2 of 3 all, 1 of 2 intraday
    _intraday_amend_row(EVENING, [])
    assert brief_view.amend_budget_spent(DAY) is True  # all three
    assert brief_view.amend_budget_spent(PRIOR) is False


def test_two_intraday_amendments_spend_the_intraday_share(mm) -> None:
    _intraday_amend_row(EVENING, [1])
    _intraday_amend_row(EVENING, [2])
    assert brief_view.amend_budget_spent(DAY) is True


def test_an_unreadable_store_reads_as_not_spent(mm) -> None:
    mm.write_bytes(b"this is not a database" * 100)
    assert brief_view.amend_budget_spent(DAY) is False


# --------------------------------------------------------------------------- #
# One index-shock amendment a day (week review MM-4, R-17)
# --------------------------------------------------------------------------- #


def test_a_second_index_shock_starts_no_amendment(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA", "AMD")))
    rows = _triggers(monkeypatch, [_trigger(1, "index_shock", ("QQQ",))])
    amend.run_intraday(MIDDAY)
    assert len(fake.calls) == 1
    rows.append(_trigger(2, "index_shock", ("SPY",)))
    assert amend.run_intraday(MIDDAY) == 0
    assert len(fake.calls) == 1 and len(_amendments()) == 1 and len(_runs()) == 1
    assert amend.consumed_trigger_ids(DAY) == {1}  # the ignored one is never recorded


def test_a_name_move_after_an_index_shock_still_amends(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA")))
    rows = _triggers(monkeypatch, [_trigger(1, "index_shock", ("QQQ",))])
    amend.run_intraday(MIDDAY)
    rows += [_trigger(2, "index_shock", ("SPY",)), _trigger(3, "name_move", ("NVDA",))]
    assert amend.run_intraday(MIDDAY) != 0
    assert len(fake.calls) == 2
    first, second = _amendments()
    assert second.trigger_ids == [3] and second.names == ["NVDA"]
    ((_, _), (prompt, _)) = fake.calls
    assert "name_move: detail 3" in prompt and "index_shock" not in prompt.split("FLAGGED")[1][:300]


def test_an_index_shock_is_not_ignored_when_none_was_taken_today(plan, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok(_amend_reply("NVDA", "AMD")))
    _triggers(monkeypatch, [_trigger(1, "regime", ("QQQ",)), _trigger(2, "index_shock", ("SPY",))])
    amend.run_intraday(MIDDAY)
    (amended,) = _amendments()
    assert len(fake.calls) == 1 and amended.trigger_ids == [1, 2]
