"""Run 2 foundations Task 20: the P8 alarm rule (pure) and its replay of Oct 23."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.common import hedge_view, spreads_view
from src.execution import position_audit as pa
from src.execution.position_audit import BrokerLine, Explained, audit

OCT30, NOV6 = date(2026, 10, 30), date(2026, 11, 6)


def test_the_oct_23_hims_sequence_raises_the_alarm() -> None:
    # The account after the duplicate (Run 1 record §9): +10 long Oct 30 28P, 20 short Nov 6 28P,
    # while the wheel's own fills explain 10 short Nov 6 28P and no Oct 30 position.
    lines = [
        BrokerLine("HIMS", "OPT", 10, "P", 28.0, OCT30),
        BrokerLine("HIMS", "OPT", -20, "P", 28.0, NOV6),
    ]
    explained = Explained(wheel_short={("HIMS", "P", 28.0, NOV6): 10.0})
    kinds = sorted(i.kind for i in audit(lines, explained))
    assert kinds == ["long_option_unexplained", "size_unexplained"]


def test_hedge_and_spreads_legs_explain_their_longs_and_short_stock_alarms() -> None:
    xnd = ("XND", "P", 300.0, NOV6)
    spy = ("SPY", "P", 580.0, NOV6)
    lines = [
        BrokerLine("XND", "OPT", 2, "P", 300.0, NOV6),
        BrokerLine("SPY", "OPT", 1, "P", 580.0, NOV6),
        BrokerLine("AMD", "STK", -100),
        BrokerLine("NVDA", "STK", 500),
    ]
    out = audit(lines, Explained(spreads={spy: 1.0}, hedge_long={xnd: 2.0}))
    assert [(i.kind, i.symbol) for i in out] == [("short_stock", "AMD")]


# --------------------------------------------------------------------------- the rule's edges


def test_a_clean_book_raises_nothing() -> None:
    nov6 = ("HIMS", "P", 28.0, NOV6)
    lines = [
        BrokerLine("HIMS", "OPT", -10, "P", 28.0, NOV6),
        BrokerLine("HIMS", "STK", 1000),
        BrokerLine("AAPL", "OPT", -1, "C", 200.0, NOV6),
        BrokerLine("MARA", "STK", 0),  # a flat line is nothing
    ]
    wheel = {nov6: 10.0, ("AAPL", "C", 200.0, NOV6): 1.0}
    assert audit(lines, Explained(wheel_short=wheel)) == []


def test_a_short_inside_the_wheel_and_spreads_books_together_is_explained() -> None:
    key = ("SPY", "P", 580.0, NOV6)
    lines = [BrokerLine("SPY", "OPT", -3, "P", 580.0, NOV6)]
    assert audit(lines, Explained(wheel_short={key: 1.0}, spreads={key: -2.0})) == []
    assert [
        i.kind for i in audit(lines, Explained(wheel_short={key: 1.0}, spreads={key: -1.0}))
    ] == ["size_unexplained"]


def test_a_long_bigger_than_its_book_is_flagged_by_the_excess() -> None:
    key = ("XND", "P", 300.0, NOV6)
    out = audit([BrokerLine("XND", "OPT", 3, "P", 300.0, NOV6)], Explained(hedge_long={key: 2.0}))
    assert [i.kind for i in out] == ["long_option_unexplained"]
    assert "+3 XND 2026-11-06 300P" in out[0].detail and "books explain 2" in out[0].detail


def test_a_hedge_verticals_short_leg_explains_the_short() -> None:
    key = ("XND", "P", 280.0, NOV6)
    lines = [BrokerLine("XND", "OPT", -2, "P", 280.0, NOV6)]
    assert [i.kind for i in audit(lines, Explained())] == ["size_unexplained"]
    assert audit(lines, Explained(hedge_short={key: 2.0})) == []


def test_a_line_with_no_contract_identity_is_skipped_and_stock_long_is_fine() -> None:
    lines = [BrokerLine("X", "OPT", 5), BrokerLine("Y", "STK", 100), BrokerLine("Z", "CASH", -5)]
    assert audit(lines, Explained()) == []


def test_the_contract_key_is_case_and_precision_insensitive() -> None:
    line = BrokerLine("hims", "OPT", -10, "put", 28.00001, NOV6)
    assert line.key() == ("HIMS", "P", 28.0, NOV6)
    assert audit([line], Explained(wheel_short={("HIMS", "P", 28.0, NOV6): 10.0})) == []


# --------------------------------------------------------------------------- the wiring

OCT23 = date(2026, 10, 23)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _pos(symbol: str, sec: str, qty: float, right: str = "", strike: float = 0.0, expiry: str = ""):
    contract = SimpleNamespace(
        symbol=symbol, secType=sec, right=right, strike=strike, lastTradeDateOrContractMonth=expiry
    )
    return SimpleNamespace(account="DU1", contract=contract, position=qty, avgCost=0.0)


class FakeIB:
    def __init__(self, *positions) -> None:
        self._positions = list(positions)

    def positions(self):
        return list(self._positions)


def _seed_leg(
    cid: str, expiry: date, sells: list[float], buys: list[float], *, symbol="HIMS"
) -> None:
    from src.storage.db import session_scope
    from src.storage.models import CandidateRow, FillRow

    with session_scope() as s:
        s.add(
            CandidateRow(
                candidate_id=cid, run_id="r", strategy="cash_secured_put", underlying=symbol,
                right="P", strike=28.0, expiry=expiry, payload={},
            )
        )  # fmt: skip
        for q in sells:
            s.add(FillRow(order_id=1, candidate_id=cid, action="SELL", filled_qty=q, avg_price=1.0))
        for q in buys:
            s.add(FillRow(order_id=2, candidate_id=cid, action="BUY", filled_qty=q, avg_price=1.0))


def _oct23_book() -> FakeIB:
    # candidate 524b... sold the Oct 30 28P x10 and the roll bought it back; 028c... is the Nov 6 28P:
    # order 160 sold 10 and the duplicate (order 159) was recovered as a partial 3
    _seed_leg("524b43927a3a9894", OCT30, sells=[10.0], buys=[10.0])
    _seed_leg("028ce781475fecc8", NOV6, sells=[10.0, 3.0], buys=[])
    return FakeIB(
        _pos("HIMS", "OPT", 10, "P", 28.0, "20261030"),
        _pos("HIMS", "OPT", -20, "P", 28.0, "20261106"),
        _pos("HIMS", "STK", 1000),
    )


async def test_the_replay_alarms_before_expiry(db) -> None:
    bot = AsyncMock()
    out = await pa.run_position_audit(_oct23_book(), bot, "chat", today=OCT23)
    assert sorted(i.kind for i in out) == ["long_option_unexplained", "size_unexplained"]
    texts = [c.kwargs["text"] for c in bot.send_message.call_args_list]
    assert len(texts) == 2 and all(
        c.kwargs["chat_id"] == "chat" for c in bot.send_message.call_args_list
    )
    long_msgs = [t for t in texts if "+10 HIMS 2026-10-30 28P" in t]
    assert len(long_msgs) == 1  # a week before the Oct 30 expiry
    assert long_msgs[0].startswith("⚠ Position the books do not explain: ")
    assert long_msgs[0].endswith(". Check TWS; nothing was changed.")
    assert any("-20 HIMS 2026-11-06 28P" in t for t in texts)
    from src.storage.system_settings import get_setting

    assert get_setting("position_audit_seen:2026-10-23")  # the day's sent keys are stored


async def test_an_incident_is_sent_once_a_day(db) -> None:
    ib = _oct23_book()
    bot = AsyncMock()
    first = await pa.run_position_audit(ib, bot, "chat", today=OCT23)
    again = await pa.run_position_audit(ib, bot, "chat", today=OCT23)
    assert len(first) == 2 and again == [] and bot.send_message.await_count == 2
    next_day = await pa.run_position_audit(ib, bot, "chat", today=OCT23 + timedelta(days=1))
    assert len(next_day) == 2 and bot.send_message.await_count == 4
    # a different contract on the same day is a new incident
    ib2 = FakeIB(*ib.positions(), _pos("HIMS", "OPT", 5, "C", 40.0, "20261030"))
    more = await pa.run_position_audit(ib2, bot, "chat", today=OCT23 + timedelta(days=1))
    assert [i.kind for i in more] == [
        "long_option_unexplained"
    ] and bot.send_message.await_count == 5


async def test_the_audit_changes_nothing_in_the_books(db) -> None:
    from sqlalchemy import func, select

    from src.storage.db import session_scope
    from src.storage.models import ApprovalRow, FillRow, OrderRow

    ib = _oct23_book()
    with session_scope() as s:
        before = [
            s.scalar(select(func.count()).select_from(m)) for m in (FillRow, OrderRow, ApprovalRow)
        ]
    ib.placeOrder = AsyncMock()  # type: ignore[attr-defined]
    await pa.run_position_audit(ib, AsyncMock(), "chat", today=OCT23)
    with session_scope() as s:
        after = [
            s.scalar(select(func.count()).select_from(m)) for m in (FillRow, OrderRow, ApprovalRow)
        ]
    assert before == after
    ib.placeOrder.assert_not_called()  # type: ignore[attr-defined]


async def test_a_clean_account_sends_nothing(db) -> None:
    _seed_leg("028ce781475fecc8", NOV6, sells=[10.0], buys=[])
    ib = FakeIB(_pos("HIMS", "OPT", -10, "P", 28.0, "20261106"), _pos("HIMS", "STK", 100))
    bot = AsyncMock()
    assert await pa.run_position_audit(ib, bot, "chat", today=OCT23) == []
    bot.send_message.assert_not_called()


async def test_a_short_stock_position_alarms(db) -> None:
    bot = AsyncMock()
    out = await pa.run_position_audit(FakeIB(_pos("AMD", "STK", -100)), bot, "chat", today=OCT23)
    assert [(i.kind, i.symbol) for i in out] == [("short_stock", "AMD")]
    assert "-100 shares" in bot.send_message.call_args.kwargs["text"]


async def test_the_hedge_book_and_the_spreads_book_explain_their_legs(db, monkeypatch) -> None:
    hedge = hedge_view.OpenHedge(
        hedge_id="h1", instrument="XND", kind="vertical",
        legs=(
            hedge_view.OpenLeg("BUY", "P", 300.0, NOV6, 1),
            hedge_view.OpenLeg("SELL", "P", 280.0, NOV6, 2),
        ),
        contracts=2.0, multiplier=100, cost=500.0, opened_on=OCT23,
    )  # fmt: skip
    monkeypatch.setattr(hedge_view, "open_hedges", lambda: [hedge])
    spread = (
        spreads_view.OpenSpreadLeg("SPY", "P", 580.0, NOV6, -1.0),
        spreads_view.OpenSpreadLeg("SPY", "P", 575.0, NOV6, 1.0),
    )
    monkeypatch.setattr(spreads_view, "open_legs", lambda: list(spread))
    ib = FakeIB(
        _pos("XND", "OPT", 2, "P", 300.0, "20261106"),
        _pos("XND", "OPT", -2, "P", 280.0, "20261106"),
        _pos("SPY", "OPT", -1, "P", 580.0, "20261106"),
        _pos("SPY", "OPT", 1, "P", 575.0, "20261106"),
    )
    bot = AsyncMock()
    assert await pa.run_position_audit(ib, bot, "chat", today=OCT23) == []
    bot.send_message.assert_not_called()


async def test_the_audit_never_raises(db, monkeypatch, caplog) -> None:
    def broken():
        raise RuntimeError("hedge view down")

    monkeypatch.setattr(hedge_view, "open_hedges", broken)
    bot = AsyncMock()
    book = _oct23_book()
    with caplog.at_level("ERROR"):
        assert await pa.run_position_audit(book, bot, "chat", today=OCT23) == []
    bot.send_message.assert_not_called()
    assert "position audit" in caplog.text.lower()
    # an unreadable hedge or spreads book (None) skips the audit too: no false alarm on a longs-only book
    monkeypatch.setattr(hedge_view, "open_hedges", lambda: None)
    assert await pa.run_position_audit(book, bot, "chat", today=OCT23) == []
    monkeypatch.setattr(hedge_view, "open_hedges", lambda: [])
    monkeypatch.setattr(spreads_view, "open_legs", lambda: None)
    assert await pa.run_position_audit(book, bot, "chat", today=OCT23) == []
    bot.send_message.assert_not_called()
    # a broker that cannot say what it holds, and a bot that cannot send, never raise either
    monkeypatch.setattr(spreads_view, "open_legs", lambda: [])

    class Broken:
        def positions(self):
            raise ConnectionError("socket closed")

    assert await pa.run_position_audit(Broken(), bot, "chat", today=OCT23) == []
    # a bot that cannot send: nothing is marked sent, so the next cycle tries again the same day
    sad = AsyncMock()
    sad.send_message.side_effect = RuntimeError("telegram down")
    later = OCT23 + timedelta(days=2)
    assert await pa.run_position_audit(book, sad, "chat", today=later) == []
    assert len(await pa.run_position_audit(book, bot, "chat", today=later)) == 2


async def test_the_intraday_loop_and_the_eod_run_the_audit() -> None:
    from pathlib import Path

    svc = Path("src/notify/approval_service.py").read_text()
    # The cycle's steps run inside ``_run_step`` (audit 2026-12-15 Task 15); the audit is read-only.
    loop = svc[svc.index("_reconcile_fills(recon_ib, bot, chat_id)") :]
    assert "run_position_audit(recon_ib, bot, chat_id)" in loop[:1500]
    assert "cancellable=True" in loop[loop.index("run_position_audit(recon_ib") :][:200]
    eod = Path("src/orchestrator/eod_report.py").read_text()
    assert "run_position_audit(ib, bot, chat_id)" in eod and "_run_position_audit_step(ib)" in eod


# --------------------------------------------------------------------------- the spreads window


def _spreads_file(tmp_path, monkeypatch, rows: list[tuple]) -> None:
    path = tmp_path / "spreads.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE spread_positions (id INTEGER PRIMARY KEY, mode TEXT, side TEXT, expiry TEXT, "
        "short_strike REAL, long_strike REAL, contracts INTEGER, status TEXT)"
    )
    con.executemany(
        "INSERT INTO spread_positions (mode, side, expiry, short_strike, long_strike, contracts, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    con.commit()
    con.close()
    monkeypatch.setattr(spreads_view, "_path", lambda: path)


def test_open_legs_reads_only_open_real_spreads(tmp_path, monkeypatch) -> None:
    _spreads_file(
        tmp_path, monkeypatch,
        [
            ("paper", "put", "2026-11-06", 580.0, 575.0, 2, "open"),
            ("live", "call", "2026-11-06", 600.0, 605.0, 1, "expiring"),
            ("shadow", "put", "2026-11-06", 570.0, 565.0, 3, "open"),  # simulated: never held
            ("paper", "put", "2026-11-05", 560.0, 555.0, 1, "closed"),
            ("paper", "put", "2026-11-04", 540.0, 535.0, 0, "open"),  # nothing still open
        ],
    )  # fmt: skip
    legs = spreads_view.open_legs()
    assert legs is not None
    got = sorted((leg.right, leg.strike, leg.qty) for leg in legs)
    assert got == [("C", 600.0, -1.0), ("C", 605.0, 1.0), ("P", 575.0, 2.0), ("P", 580.0, -2.0)]
    assert all(leg.underlying == "SPY" and leg.expiry == date(2026, 11, 6) for leg in legs)


def test_open_legs_missing_file_is_empty_and_unreadable_is_none(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(spreads_view, "_path", lambda: tmp_path / "nowhere.db")
    assert spreads_view.open_legs() == []
    bad = tmp_path / "bad.db"
    bad.write_text("not a database")
    monkeypatch.setattr(spreads_view, "_path", lambda: bad)
    assert spreads_view.open_legs() is None
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    monkeypatch.setattr(spreads_view, "_path", lambda: empty)
    assert spreads_view.open_legs() == []


def test_the_pure_rule_module_is_on_the_fence_and_imports_no_enrichment() -> None:
    from tests.test_regime_fence import DETERMINISTIC, SRC

    assert SRC / "execution" / "position_audit.py" in DETERMINISTIC
