"""The operator's ``/buy`` and ``/sell``: intents, the decision-time card and the send (Run 2
foundations Task 22; Mastermind §6A P4 b-c; rulings R-E1 to R-E3).

The Telegram handlers and the web command drain (``discretionary_order`` /
``discretionary_confirm``) both come here, so there is one path. A request writes one
``discretionary_intents`` row and ``prepare`` measures it: a fresh quote, the Rules Engine's gate
(``stock_orders.gate_book``: the envelope is hard, the budget is soft) and the envelope before and
after, which go on the card and into the row. Nothing is sent until a human taps Send (within the
budget) or types a reason (over it, ``/buyreason`` or the web form's reason field). ``send`` claims
the intent atomically (a repeated tap, or an expired intent, never acts twice) and hands the order to
``stock_orders.execute_stock_order``: a ``LimitOrder`` at the mid of a fresh quote on a qualified
contract, gated again at send time, ``orderRef = "manual:<intent id>"`` written before ``placeOrder``.

Deterministic, no LLM: nothing here chooses a symbol, a size or a price. Nothing reads who decided.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from src.analytics.shock import measure
from src.common.config import get_envelope_cfg
from src.common.envelope_types import BookLine
from src.common.schemas import StockOrderIntent
from src.engine.envelope import manual_s10_use
from src.execution.stock_orders import (
    StockOrderResult,
    execute_stock_order,
    fetch_stock_quote,
    gate_book,
    qualify_stock,
)
from src.storage import discretionary as store

log = logging.getLogger(__name__)

MIN_REASON_CHARS = 10  # R-E2: a typed reason over the budget is at least this long
OVER_BUDGET = "discretionary_over_budget"
NOT_CONNECTED = "broker not connected: nothing was sent"

_BACKGROUND: set[asyncio.Task[Any]] = set()


@dataclass
class PreparedIntent:
    """What the card shows. ``status`` is the intent's status after the decision-time gate:
    ``pending`` (a Send tap, or a reason, may send it) or ``refused`` (a gate said no, or the broker
    was away). ``over_budget``: only the budget refused it, so a typed reason sends it."""

    intent_id: int
    side: str
    symbol: str
    qty: int
    status: str
    mid: float | None = None
    within_budget: bool = False
    over_budget: bool = False
    reasons: list[str] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)


class NotSendable(Exception):
    """An intent that cannot be sent now: ``code`` is the machine reason (the web command's
    failure reason), ``text`` the line the operator reads."""

    def __init__(self, code: str, text: str) -> None:
        super().__init__(code)
        self.code = code
        self.text = text


def _is_connected(ib: Any) -> bool:
    try:
        return ib is not None and bool(ib.isConnected())
    except Exception:
        return False


def _order(intent: store.DiscretionaryIntent, override: str | None = None) -> StockOrderIntent:
    return StockOrderIntent(
        side="BUY" if intent.side == "BUY" else "SELL",
        symbol=intent.symbol,
        qty=intent.qty,
        source="manual",
        ref_id=str(intent.id),
        tapped=True,  # a manual order is the operator's own tap, by construction
        reason=f"manual {intent.side.lower()}, intent {intent.id}",
        override_reason=override,
    )


def _measure_numbers(order: StockOrderIntent, book: dict[str, Any], mid: float) -> dict[str, Any]:
    """The envelope before and after a buy and the budget used and left (a sell, which lowers risk
    and meets no budget, carries none); empty when the book has no measured envelope."""
    pair = book.get("envelope")
    if order.side != "BUY" or pair is None:
        return {}
    room, inputs = pair
    sym = order.symbol.upper()
    line = BookLine(symbol=sym, kind="stock", qty=float(order.qty), spot=mid, book="manual")
    after_inputs = replace(inputs, lines=inputs.lines + (line,))
    before, after = measure(inputs), measure(after_inputs)
    manual = {k.upper(): v for k, v in (book.get("manual_shares") or {}).items()}
    used_before = manual_s10_use(inputs, manual) if book.get("manual_shares") is not None else None
    used_after = None
    if used_before is not None:
        grown = {**manual, sym: manual.get(sym, 0.0) + float(order.qty)}
        used_after = manual_s10_use(after_inputs, grown)
    budget = get_envelope_cfg().discretionary_budget_points
    return {
        "s10_before": before.s10,
        "s10_after": after.s10,
        "s20_before": before.s20,
        "s20_after": after.s20,
        "uew_before": before.uew,
        "uew_after": after.uew,
        "t20_before": before.t20,
        "t20_after": after.t20,
        "s10_limit": room.s10_limit,
        "s20_limit": room.s20_limit,
        "uew_limit": room.uew_limit,
        "t20_limit": room.t20_limit,
        "budget": budget,
        "budget_used_before": used_before,
        "budget_used_after": used_after,
        "budget_left_before": None if used_before is None else budget - used_before,
        "budget_left_after": None if used_after is None else budget - used_after,
        "mid": mid,
        "measured_at": datetime.now(UTC).isoformat(),
    }


def _refuse(intent_id: int, reasons: list[str], numbers: dict[str, Any]) -> bool:
    return store.set_status(
        intent_id, "refused", result="refused: " + ", ".join(reasons), numbers=numbers or None
    )


async def prepare(ib: Any, intent_id: int) -> PreparedIntent:
    """The decision-time gate and the card's numbers for a ``pending`` intent. A refusal (any
    reason but the budget alone) moves the intent to ``refused`` and sends nothing; the budget alone
    leaves it ``pending`` with ``over_budget`` set, so a typed reason can send it."""
    intent = await asyncio.to_thread(store.load_intent, intent_id)
    if intent is None:
        return PreparedIntent(intent_id, "", "", 0, "missing", reasons=["intent_unknown"])
    out = PreparedIntent(intent.id, intent.side, intent.symbol, intent.qty, intent.status)
    if intent.status != "pending":
        return out
    if not _is_connected(ib):
        await asyncio.to_thread(_refuse, intent.id, [NOT_CONNECTED], {})
        out.status, out.reasons = "refused", [NOT_CONNECTED]
        return out
    order = _order(intent)
    book: dict[str, Any]
    mid: float | None
    try:
        contract = await qualify_stock(ib, intent.symbol)
        quote = await fetch_stock_quote(ib, contract) if contract is not None else None
        if quote is None:
            verdict_reasons, book, mid = ["stock_no_quote"], {}, None
        else:
            mid = quote.mid
            verdict, book = await gate_book(ib, order, mid)
            verdict_reasons = list(verdict.reasons)
    except Exception:
        log.exception("discretionary intent %s: the decision-time gate failed", intent.id)
        verdict_reasons, book, mid = ["stock_gate_failed"], {}, None
    numbers = _measure_numbers(order, book, mid) if mid is not None and book else {}
    blocking = [r for r in verdict_reasons if r != OVER_BUDGET]
    over = OVER_BUDGET in verdict_reasons and not blocking
    numbers["over_budget"] = over
    out.mid, out.reasons, out.numbers = mid, verdict_reasons, numbers
    if blocking:
        await asyncio.to_thread(_refuse, intent.id, verdict_reasons, numbers)
        out.status = "refused"
        return out
    out.over_budget, out.within_budget = over, not over
    await asyncio.to_thread(store.set_status, intent.id, "pending", numbers=numbers)
    return out


async def request(ib: Any, side: str, symbol: str, qty: int, by: str) -> PreparedIntent:
    """A new intent from ``/buy``, ``/sell`` or the web form, measured at once."""
    intent_id = await asyncio.to_thread(store.create_intent, side, symbol, qty, by)
    return await prepare(ib, intent_id)


def needs_reason(intent: store.DiscretionaryIntent, reason: str | None) -> bool:
    """True when the intent was measured over the budget and *reason* is not a typed one."""
    over = bool((intent.numbers or {}).get("over_budget"))
    return over and len((reason or "").strip()) < MIN_REASON_CHARS


def claim(ib: Any, intent_id: int, reason: str | None) -> StockOrderIntent:
    """Check that the intent may be sent and claim it (``pending`` to ``sent``, atomically), or raise
    ``NotSendable``: ``intent_unknown``, ``intent_expired`` (older than ten minutes; the row is
    expired), ``intent_not_pending`` (already sent, refused or cancelled), ``reason_required`` (over
    the budget with no typed reason: nothing is claimed) or ``broker_unavailable`` (the intent is
    refused). Returns the manual order to send."""
    store.expire_stale(datetime.now(UTC))
    intent = store.load_intent(intent_id)
    if intent is None:
        raise NotSendable("intent_unknown", f"Intent {intent_id} not found: nothing was sent.")
    if intent.status == "expired":
        raise NotSendable(
            "intent_expired",
            f"Intent {intent_id} expired (over {store.INTENT_TTL_MINUTES} minutes old): "
            "nothing was sent. Request the order again.",
        )
    if intent.status != "pending":
        raise NotSendable(
            "intent_not_pending",
            f"Intent {intent_id} is no longer pending ({intent.status}): nothing was sent.",
        )
    clean = (reason or "").strip() or None
    if needs_reason(intent, clean):
        raise NotSendable(
            "reason_required",
            f"Over the budget: reply /buyreason {intent_id} <reason> "
            f"(at least {MIN_REASON_CHARS} characters). Nothing was sent.",
        )
    if not _is_connected(ib):
        store.set_status(intent_id, "refused", result=NOT_CONNECTED)
        raise NotSendable("broker_unavailable", NOT_CONNECTED + ".")
    if not store.set_status(intent_id, "sent", reason=clean):
        raise NotSendable(
            "intent_not_pending",
            f"Intent {intent_id} is no longer pending: nothing was sent.",
        )
    return _order(intent, clean)


def result_line(res: StockOrderResult) -> str:
    i = res.intent
    if res.status in ("filled", "partial"):
        return f"{i.side} {res.filled:g} of {i.qty} {i.symbol} @ {res.avg_price or 0:.2f} ({res.status})"
    if res.status == "working":
        return f"{i.side} {i.qty} {i.symbol}: cancel not confirmed, check IBKR"
    if res.status == "refused":
        return f"{i.side} {i.qty} {i.symbol} refused at send time: {', '.join(res.reasons)}"
    return f"{i.side} {i.qty} {i.symbol}: {res.status} {', '.join(res.reasons)}".strip()


async def run_claimed(ib: Any, intent_id: int, order: StockOrderIntent) -> str:
    """Send a claimed intent through the stock order path (the send-time gate runs inside it) and
    record the outcome: an order that reached the broker stays ``sent`` with its ``order_ref``; one
    the gate or the quote refused becomes ``refused``. Never raises."""
    try:
        res = await execute_stock_order(ib, order)
    except Exception:
        log.exception("discretionary intent %s: the stock order failed", intent_id)
        await asyncio.to_thread(
            store.set_status,
            intent_id,
            "refused",
            result="error; check IBKR",
            expect=("sent",),
        )
        return "The stock order failed: check IBKR."
    line = result_line(res)
    if res.order_ref is not None:
        await asyncio.to_thread(store.record_result, intent_id, line, order_ref=res.order_ref)
    else:
        await asyncio.to_thread(
            store.set_status, intent_id, "refused", result=line, expect=("sent",)
        )
    return line


async def send(ib: Any, intent_id: int, *, reason: str | None = None) -> str:
    """Claim and send, returning the line for the operator. Never raises."""
    try:
        order = await asyncio.to_thread(claim, ib, intent_id, reason)
    except NotSendable as exc:
        return exc.text
    return await run_claimed(ib, intent_id, order)


def start_send(ib: Any, intent_id: int, reason: str | None) -> store.DiscretionaryIntent | None:
    """The drain's form: claim now (``NotSendable`` propagates as the command's failure) and run
    the order as a background task, so the drain is not held for the fill timeout (as the repair
    tap is not). Returns the claimed intent."""
    order = claim(ib, intent_id, reason)
    task = asyncio.get_running_loop().create_task(run_claimed(ib, intent_id, order))
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
    return store.load_intent(intent_id)


def cancel(intent_id: int) -> bool:
    """The Cancel tap: only a ``pending`` intent closes (False when it was already decided)."""
    return store.set_status(intent_id, "cancelled", result="cancelled by the operator")
