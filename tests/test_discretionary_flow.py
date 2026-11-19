"""Run 2 foundations Task 22: ``/buy``, ``/sell``, ``/buyreason`` and the two web command kinds
(Mastermind §6A P4 b-c; rulings R-E1 to R-E3).

A fake broker and a patched book (the room, the positions and the attribution the gate reads): the
intent, the card, the taps and the send all run for real, so the order that leaves is the stock
order path's, gated at decision time and again at send time.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from src.analytics.shock import measure
from src.common.books import attribute
from src.common.envelope_types import BookLine, EnvelopeRoom, ShockInputs
from src.common.schemas import AccountSnapshot, StockOrderIntent
from src.common.value_view import ValueHolding
from src.storage import discretionary as disc
from tests.test_stock_orders import FakeIB

ACCOUNT = AccountSnapshot(
    account="DU1",
    net_liquidation=100_000.0,
    total_cash=50_000.0,
    buying_power=80_000.0,
    maintenance_margin=5_000.0,
    excess_liquidity=60_000.0,
)
SPOT = 800.0  # 10 shares of a beta-1.5 name at $800 add 1.2 S10 points


class Broker(FakeIB):
    def isConnected(self) -> bool:
        return True


def _inputs(*lines: BookLine) -> ShockInputs:
    return ShockInputs(
        lines=tuple(lines),
        betas={"NVDA": 1.5, "SPY": 1.0, "QQQ": 1.1},
        betas_smh={},
        leverage={},
        governing={},
        tech_linked=frozenset(),
        semis=frozenset(),
        nlv=100_000.0,
    )


def _room(inputs: ShockInputs, *, s10_limit: float = 15.0) -> EnvelopeRoom:
    r = measure(inputs)
    return EnvelopeRoom(
        s10_gross=r.s10,
        s10_limit=s10_limit,
        uew=r.uew,
        uew_limit=1.25,
        t20_gross=r.t20,
        t20_limit=None,
        enforce="on",
        measured=True,
        s20_gross=r.s20,
        s20_limit=25.0,
    )


@pytest.fixture()
def book(monkeypatch):
    """The gate's book: a flat account with 300 wheel NVDA shares; its room and limit are set per
    test (``book.limit``)."""
    state = SimpleNamespace(limit=15.0, manual={}, att=attribute(300, 300, ValueHolding("NVDA")))

    async def book_for(ib: Any, intent: StockOrderIntent, mid: float) -> dict[str, Any]:
        inputs = _inputs()
        return {
            "account": ACCOUNT,
            "positions": [],
            "attribution": state.att,
            "envelope": (_room(inputs, s10_limit=state.limit), inputs)
            if intent.side == "BUY"
            else None,
            "les_shares": 0.0,
            "manual_shares": state.manual if intent.source == "manual" else None,
        }

    monkeypatch.setattr("src.execution.stock_orders.book_for", book_for)
    monkeypatch.setattr("src.execution.stock_orders.get_config", _cfg_with_instant_fills)
    return state


def _cfg_with_instant_fills():
    from src.common.config import get_config as real

    cfg = real()
    cfg.execution.fill_timeout_minutes = 0
    return cfg


@pytest.fixture()
def broker(monkeypatch):
    ib = Broker(bid=SPOT - 0.1, ask=SPOT + 0.1)
    monkeypatch.setattr(
        "src.execution.stock_orders.req_fresh_mkt_data",
        lambda _ib, _c, *a, **k: SimpleNamespace(bid=ib.bid, ask=ib.ask),
    )
    return ib


@pytest.fixture()
def authorised(monkeypatch):
    real = __import__("src.common.config", fromlist=["get_config"]).get_config()
    cfg = SimpleNamespace(
        secrets=SimpleNamespace(
            telegram_chat_id="99999",
            telegram_thread_account=None,
            ibkr_account="DU1",
        ),
        execution=real.execution,
        is_live=False,
    )
    monkeypatch.setattr("src.notify.approval_service.get_config", lambda: cfg)
    return cfg


def _update(chat_id: int = 99999) -> MagicMock:
    update = MagicMock()
    update.effective_chat.id = chat_id
    update.message = AsyncMock()
    return update


def _context(ib: Any, *args: str) -> MagicMock:
    c = MagicMock()
    c.args = list(args)
    c.bot_data = {"ib_exec": ib}
    return c


def _replied(update: MagicMock) -> tuple[str, Any]:
    call = update.message.reply_text.call_args
    return call.args[0], call.kwargs.get("reply_markup")


def _buttons(markup: Any) -> list[str]:
    if markup is None:
        return []
    return [b.callback_data for row in markup.inline_keyboard for b in row]


async def _tap(data: str, ib: Any) -> MagicMock:
    from src.notify.approval_service import handle_button

    query = MagicMock()
    query.data = data
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()
    query.message.reply_text = AsyncMock()
    update = MagicMock()
    update.callback_query = query
    update.effective_chat.id = 99999
    await handle_button(update, _context(ib))
    await _settle()
    return query


async def _settle() -> None:
    """Wait for the send tasks the handlers and the drain spawn."""
    pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    if pending:
        await asyncio.gather(*pending)


def _latest_intent_id() -> int:
    from src.storage.db import session_scope
    from src.storage.models import DiscretionaryIntentRow

    with session_scope() as s:
        row = s.query(DiscretionaryIntentRow).order_by(DiscretionaryIntentRow.id.desc()).first()
        assert row is not None
        return row.id


async def _buy_card(ib: Any, qty: int = 10) -> tuple[int, str, Any]:
    from src.notify.approval_service import handle_buy_command

    update = _update()
    await handle_buy_command(update, _context(ib, "NVDA", str(qty)))
    text, markup = _replied(update)
    return _latest_intent_id(), text, markup


async def test_buy_posts_a_card_with_before_and_after(db, book, broker, authorised) -> None:
    iid, text, markup = await _buy_card(broker, 10)
    intent = disc.load_intent(iid)
    assert intent is not None and intent.status == "pending" and intent.requested_by == "telegram"
    assert (intent.side, intent.symbol, intent.qty) == ("BUY", "NVDA", 10)
    for label in ("S10 ", "S20 ", "U_ew ", "T20 ", "L(t)"):
        assert label in text, label
    assert "S10 0.0% → 1.2%" in text and "budget left 5.0 → 3.8 pts" in text
    assert (
        "At the 10% second target the budget stays 5 points, so the system's own room shrinks to 5."
        in text
    )
    assert _buttons(markup) == [f"disc:{iid}:send", f"disc:{iid}:cancel"]
    assert intent.numbers is not None and intent.numbers["budget_left_after"] == pytest.approx(
        3.8, abs=0.01
    )
    assert "place" not in broker.calls  # a card only


async def test_within_budget_one_tap_sends_manual_ref(
    db, book, broker, authorised, monkeypatch
) -> None:
    from src.execution import discretionary_orders as do
    from src.storage.models import OrderRow

    seen: list[StockOrderIntent] = []
    real = do.execute_stock_order

    async def spy(ib: Any, intent: StockOrderIntent, **kw: Any):
        seen.append(intent)
        return await real(ib, intent, **kw)

    monkeypatch.setattr(do, "execute_stock_order", spy)
    iid, _text, _markup = await _buy_card(broker, 10)
    query = await _tap(f"disc:{iid}:send", broker)
    assert len(seen) == 1
    sent = seen[0]
    assert (sent.side, sent.source, sent.ref_id, sent.tapped) == ("BUY", "manual", str(iid), True)
    assert sent.override_reason is None
    assert broker.trade is not None and broker.trade.order.orderRef == f"manual:{iid}"
    assert broker.ref_seen_in_db is True  # written before placeOrder
    with db() as s:
        row = s.query(OrderRow).one()
        assert row.order_ref == f"manual:{iid}" and row.snapshot["source"] == "manual"
    done = disc.load_intent(iid)
    assert done is not None and done.status == "sent" and done.order_ref == f"manual:{iid}"
    assert "filled" in (done.result or "")
    assert "BUY 10 of 10 NVDA" in query.edit_message_text.call_args.args[0]
    # a second tap never sends twice
    again = await _tap(f"disc:{iid}:send", broker)
    assert broker.calls.count("place") == 1
    assert "no longer pending" in again.edit_message_text.call_args.args[0]


async def test_over_budget_requires_buyreason(db, book, broker, authorised) -> None:
    from src.notify.approval_service import handle_buyreason_command

    iid, text, markup = await _buy_card(broker, 50)  # 7.5 points, over the 5-point budget
    assert f"Over the budget: reply /buyreason {iid} <reason>" in text
    assert _buttons(markup) == [f"disc:{iid}:cancel"]  # no Send button
    short = _update()
    await handle_buyreason_command(short, _context(broker, str(iid), "short"))
    assert "at least 10 characters" in short.message.reply_text.call_args.args[0]
    assert "place" not in broker.calls
    # a stale Send tap on an over-budget card asks for the reason and sends nothing
    tapped = await _tap(f"disc:{iid}:send", broker)
    assert f"/buyreason {iid}" in tapped.message.reply_text.call_args.args[0]
    assert "place" not in broker.calls
    after_tap = disc.load_intent(iid)
    assert after_tap is not None and after_tap.status == "pending"

    iid2, _t2, _m2 = await _buy_card(broker, 50)
    ok = _update()
    await handle_buyreason_command(
        ok, _context(broker, str(iid2), "earnings", "drift,", "sized", "half")
    )
    await _settle()
    assert broker.trade is not None and broker.trade.order.orderRef == f"manual:{iid2}"
    done = disc.load_intent(iid2)
    assert done is not None and done.status == "sent"
    assert done.reason == "earnings drift, sized half"
    from src.storage.models import OrderRow

    with db() as s:
        row = s.query(OrderRow).filter_by(order_ref=f"manual:{iid2}").one()
        assert row.snapshot["override_reason"] == "earnings drift, sized half"


async def test_a_refused_buy_says_why_and_sends_nothing(db, book, broker, authorised) -> None:
    book.limit = 0.5  # the buy takes S10 to 1.2, over L(t): the envelope is hard
    iid, text, markup = await _buy_card(broker, 10)
    assert text.startswith("Refused") or "Refused:" in text
    assert "shock_budget" in text or "S10" in text
    assert _buttons(markup) == []
    intent = disc.load_intent(iid)
    assert intent is not None and intent.status == "refused"
    assert "place" not in broker.calls


async def test_a_buy_with_no_broker_is_refused_and_says_so(db, book, authorised) -> None:
    from src.notify.approval_service import handle_buy_command

    update = _update()
    await handle_buy_command(update, _context(None, "NVDA", "10"))
    text, _ = _replied(update)
    assert "broker not connected: nothing was sent" in text
    intent = disc.load_intent(_latest_intent_id())
    assert intent is not None and intent.status == "refused"


async def test_bad_commands_are_told_the_usage(db, book, broker, authorised) -> None:
    from src.notify.approval_service import handle_buy_command, handle_sell_command

    for args in ((), ("NVDA",), ("NVDA", "ten"), ("NVDA", "0"), ("NVDA!", "5")):
        update = _update()
        await handle_buy_command(update, _context(broker, *args))
        assert update.message.reply_text.call_args.args[0].startswith("Usage: /buy SYMBOL QTY")
    update = _update()
    await handle_sell_command(update, _context(broker, "NVDA", "-3"))
    assert update.message.reply_text.call_args.args[0].startswith("Usage: /sell SYMBOL QTY")
    from src.storage.db import session_scope
    from src.storage.models import DiscretionaryIntentRow

    with session_scope() as s:  # no intent for a command that could not be read
        assert s.query(DiscretionaryIntentRow).count() == 0


async def test_an_unauthorised_chat_is_ignored(db, book, broker, authorised) -> None:
    from src.notify.approval_service import handle_buy_command

    update = _update(chat_id=1)
    await handle_buy_command(update, _context(broker, "NVDA", "10"))
    update.message.reply_text.assert_not_called()
    assert disc.load_intent(1) is None


async def test_the_web_kinds_drain_into_the_same_path(db, book, broker, monkeypatch) -> None:
    from src.notify.command_drain import drain_once
    from src.storage.app_commands import enqueue_command
    from src.storage.db import session_scope
    from src.storage.models import AppCommandRow

    bot = AsyncMock()

    def queue(kind: str, payload: dict) -> int:
        with session_scope() as s:
            row, _ = enqueue_command(
                s, kind=kind, payload=payload, requested_by="owner", dedupe_key=None
            )
            return row.id

    def result(cid: int) -> tuple[str, dict | None]:
        with session_scope() as s:
            row = s.get(AppCommandRow, cid)
            assert row is not None
            return row.status, row.result

    cid = queue("discretionary_order", {"side": "BUY", "symbol": "nvda", "qty": 10})
    await drain_once(broker, bot, "chat")
    status, res = result(cid)
    assert status == "applied" and res is not None
    iid = res["intent_id"]
    intent = disc.load_intent(iid)
    assert intent is not None and intent.requested_by == "web" and intent.status == "pending"
    assert res["within_budget"] is True and res["numbers"]["s10_after"] == pytest.approx(
        1.2, abs=0.01
    )
    card = bot.send_message.call_args.kwargs["text"]  # the same card in Telegram
    assert "Manual buy" in card and "budget left 5.0 → 3.8 pts" in card

    confirm = queue("discretionary_confirm", {"intent_id": iid})
    await drain_once(broker, bot, "chat")
    await _settle()
    status, res = result(confirm)
    assert status == "applied" and res is not None and res["status"] == "sent"
    assert broker.trade is not None and broker.trade.order.orderRef == f"manual:{iid}"

    # over budget: a confirm with no reason is refused at the gate, with a reason it sends
    cid2 = queue("discretionary_order", {"side": "BUY", "symbol": "NVDA", "qty": 50})
    await drain_once(broker, bot, "chat")
    _s, res2 = result(cid2)
    assert res2 is not None and res2["within_budget"] is False and res2["over_budget"] is True
    iid2 = res2["intent_id"]
    placed = broker.calls.count("place")
    no_reason = queue("discretionary_confirm", {"intent_id": iid2})
    await drain_once(broker, bot, "chat")
    status, res3 = result(no_reason)
    assert status == "failed" and res3 is not None
    assert res3["reason"] == "reason_required" and broker.calls.count("place") == placed
    with_reason = queue(
        "discretionary_confirm", {"intent_id": iid2, "reason": "earnings drift, sized half"}
    )
    await drain_once(broker, bot, "chat")
    await _settle()
    status, res4 = result(with_reason)
    assert status == "applied" and res4 is not None and res4["status"] == "sent"
    sent = disc.load_intent(iid2)
    assert sent is not None and sent.reason == "earnings drift, sized half"

    # the only table the API process may write is app_commands: the kinds validate, nothing else
    from src.api.models.commands import CommandKind, validate_payload

    assert (
        validate_payload(
            CommandKind.DISCRETIONARY_ORDER, {"side": "SELL", "symbol": "AAPL", "qty": 5}
        ).qty
        == 5
    )
    with pytest.raises(ValidationError):
        validate_payload(CommandKind.DISCRETIONARY_ORDER, {"side": "HOLD", "symbol": "A", "qty": 5})
    with pytest.raises(ValidationError):
        validate_payload(CommandKind.DISCRETIONARY_CONFIRM, {"intent_id": 0})


async def test_a_confirm_on_a_missing_or_expired_intent_fails_its_command(db, book, broker) -> None:
    from src.notify.command_drain import drain_once
    from src.storage.app_commands import enqueue_command
    from src.storage.db import session_scope
    from src.storage.models import AppCommandRow

    iid = disc.create_intent("BUY", "NVDA", 10, "web")
    with session_scope() as s:
        for payload in ({"intent_id": 4040}, {"intent_id": iid}):
            enqueue_command(
                s,
                kind="discretionary_confirm",
                payload=payload,
                requested_by="owner",
                dedupe_key=None,
            )
    from src.storage.db import session_scope as ss
    from src.storage.models import DiscretionaryIntentRow

    with ss() as s:
        row = s.get(DiscretionaryIntentRow, iid)
        assert row is not None
        row.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=11)
    await drain_once(broker, AsyncMock(), "chat")
    with session_scope() as s:
        rows = s.query(AppCommandRow).order_by(AppCommandRow.id).all()
        assert [r.status for r in rows] == ["failed", "failed"]
        assert [r.result["reason"] for r in rows] == ["intent_unknown", "intent_expired"]
    assert "place" not in broker.calls


async def test_intents_expire_after_ten_minutes(db, book, broker, authorised) -> None:
    iid, _text, _markup = await _buy_card(broker, 10)
    from src.storage.db import session_scope
    from src.storage.models import DiscretionaryIntentRow

    with session_scope() as s:
        row = s.get(DiscretionaryIntentRow, iid)
        assert row is not None
        row.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=11)
    query = await _tap(f"disc:{iid}:send", broker)
    assert "expired" in query.edit_message_text.call_args.args[0]
    intent = disc.load_intent(iid)
    assert intent is not None and intent.status == "expired"
    assert "place" not in broker.calls


async def test_cancel_closes_the_intent(db, book, broker, authorised) -> None:
    iid, _t, _m = await _buy_card(broker, 10)
    query = await _tap(f"disc:{iid}:cancel", broker)
    assert "Cancelled" in query.edit_message_text.call_args.args[0]
    intent = disc.load_intent(iid)
    assert intent is not None and intent.status == "cancelled"
    await _tap(f"disc:{iid}:send", broker)
    assert "place" not in broker.calls


async def test_sell_needs_one_tap_and_no_reason(db, book, broker, authorised) -> None:
    from src.notify.approval_service import handle_sell_command
    from src.storage.models import OrderRow

    update = _update()
    await handle_sell_command(update, _context(broker, "NVDA", "100"))
    text, markup = _replied(update)
    intent = disc.load_intent(1)
    assert intent is not None and (intent.side, intent.qty, intent.status) == (
        "SELL",
        100,
        "pending",
    )
    assert "Manual sell" in text and "Discretionary" not in text and "no budget test" in text
    assert _buttons(markup) == ["disc:1:send", "disc:1:cancel"]
    await _tap("disc:1:send", broker)
    assert broker.trade is not None
    assert broker.trade.order.action == "SELL" and broker.trade.order.orderRef == "manual:1"
    with db() as s:
        row = s.query(OrderRow).one()
        assert row.snapshot["strategy"] == "stock_sell" and row.snapshot["source"] == "manual"


async def test_a_sell_past_the_wheel_view_is_refused(db, book, broker, authorised) -> None:
    from src.notify.approval_service import handle_sell_command

    update = _update()
    await handle_sell_command(update, _context(broker, "NVDA", "301"))  # the wheel's view is 300
    text, markup = _replied(update)
    assert "Refused" in text and "stock_sell_not_wheel_shares" in text
    assert _buttons(markup) == []
    assert "place" not in broker.calls
