"""Place, monitor, and confirm option orders via ib_async.

Receives a pre-approved, pre-validated TradeCandidate and an OrderRow id.
Qualifies the contract, fetches a fresh live quote, builds a LimitOrder at mid,
places it, and monitors until filled or the fill timeout expires. Records the
result in FillRow + OrderRow and sends a Telegram confirmation.

Live mode adds a second human confirmation step: the user must tap [CONFIRM LIVE]
in Telegram before the order is transmitted. This prevents stale morning approvals
from auto-executing without a second touch. If no confirmation arrives within
fill_timeout_minutes, the order is cancelled and a timeout alert is sent.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import cast

from ib_async import IB, Contract
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

from src.analytics.liquidity import csp_spread_pct
from src.claude.memory import FILLED, record_outcome
from src.common.config import EntryChaseCfg, get_config
from src.common.envelope_types import EnvelopeRoom, ShockInputs
from src.common.schemas import (
    OptionQuote,
    OrderState,
    SizingContext,
    Strategy,
    TradeCandidate,
    Verdict,
)
from src.engine.regime_limits import live_ladder_note
from src.engine.risk_engine import validate_live_quote
from src.execution.order_builder import build_limit_order, concession_floor, reprice_limit
from src.ibkr.contracts import build_option, qualify_one_async
from src.ibkr.market_data import req_fresh_mkt_data
from src.ibkr.order_state import Settled, settle_terminal
from src.storage.db import session_scope
from src.storage.models import FillRow, OrderRow

log = logging.getLogger(__name__)


def _safe_float(val: object) -> float | None:
    """Coerce an ib_async tick value to float, treating None/NaN/non-numeric as None."""
    if val is None:
        return None
    try:
        f = float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN check


def _positive_float(val: object) -> float | None:
    """``_safe_float`` that also rejects zero/negative sentinels (IBKR sends -1 for "no data")."""
    f = _safe_float(val)
    return f if f is not None and f > 0 else None


def _two_sided(ticker: object) -> bool:
    """A usable two-sided market: a real (non-NaN) bid and a positive ask.

    A fresh ib_async ticker starts at NaN, not None, so an ``is not None`` check passes before
    any tick arrives. Bid may legitimately be $0.00 on far-OTM options — requiring bid > 0
    would wrongly time those orders out; the -1 "no bid" sentinel is the re-gate's to reject.
    """
    bid = _safe_float(getattr(ticker, "bid", None))
    ask = _safe_float(getattr(ticker, "ask", None))
    return bid is not None and ask is not None and ask > 0


def _envelope_at_send(
    candidate: TradeCandidate,
    quote: OptionQuote,
    envelope: tuple[EnvelopeRoom, ShockInputs] | None,
) -> list[str]:
    """The envelope reasons that refuse a cash-secured put at send time (``on`` only). Its own
    line is repriced at the fresh quote's IV and underlying price (falling back to the card's
    spot, never to the card's IV: a missing live IV is unmeasured). Covered calls and every other
    order pass untested."""
    if candidate.strategy != Strategy.CASH_SECURED_PUT:
        return []
    from src.engine.envelope import UNMEASURED, admits, candidate_line

    if envelope is None:
        from src.storage.envelope_switches import enforce_mode

        return [UNMEASURED] if enforce_mode() == "on" else []
    room, inputs = envelope
    if room.enforce == "off":
        return []
    line = candidate_line(candidate, spot=quote.underlying_price)
    line = replace(line, iv=quote.iv if quote.iv is not None and quote.iv > 0 else None)
    found = admits(room, inputs, [line])
    if room.enforce == "on":
        return found
    if found:
        from src.regime.actions import record_action

        record_action(
            cand=candidate,
            kind="envelope_record",
            deterministic=candidate.contracts,
            sent=candidate.contracts,
            reason=f"send time would refuse ({', '.join(found)}) at live IV {quote.iv}",
            key=f"{candidate.candidate_id}:send",
        )
    return []


def _envelope_detail(reasons: list[str], envelope: tuple[EnvelopeRoom, ShockInputs] | None) -> str:
    """The envelope's numbers for a send-time refusal (empty when it did not refuse)."""
    if envelope is None or not any(
        r in ("shock_budget", "gross_budget", "t20_budget", "s20_budget") for r in reasons
    ):
        return ""
    room = envelope[0]
    detail = (
        f"; S10 {room.s10_gross:.1f}% vs L(t) {room.s10_limit:.1f}%, "
        f"U_ew {room.uew:.2f} vs {room.uew_limit:.2f}"
    )
    if "s20_budget" in reasons and room.s20_limit is not None:
        detail += f", S20 {room.s20_gross:.1f}% vs {room.s20_limit:.1f}%"
    return detail


def _live_regate_detail(candidate: TradeCandidate, quote: OptionQuote) -> str:
    """What the send-time re-gate saw vs what was approved, for the reject message + log."""
    parts = []
    mid = quote.mid
    live_mid = f"${mid:.2f}" if mid is not None else "n/a"
    parts.append(f"live mid {live_mid} vs approved ${candidate.premium:.2f}")
    if quote.delta is not None:
        approved = f"{abs(candidate.delta):.2f}" if candidate.delta is not None else "n/a"
        parts.append(f"live Δ {abs(quote.delta):.2f} vs approved {approved}")
    spread = csp_spread_pct(quote.bid, quote.ask)
    if spread is not None:
        parts.append(f"live spread {spread:.1f}%")
    return "; ".join(parts)


def _as_float(val: object, default: float) -> float:
    """Return val as a float, falling back to default for None/non-numeric (e.g. a
    MagicMock config attribute in tests). Keeps the quote-wait deadlines real so the
    greeks loop can never spin against a non-numeric deadline."""
    if isinstance(val, bool) or not isinstance(val, int | float):
        return default
    return float(val)


# Seconds to wait for a live bid/ask tick before giving up on the quote.
# Configurable via execution.quote_timeout_seconds in settings.yaml.
def _quote_timeout() -> float:
    return _as_float(get_config().execution.quote_timeout_seconds, 10.0)


# Fraction of the quote timeout we additionally spend waiting for modelGreeks to stream
# in after bid/ask have arrived. Greeks (delta/IV) populate a beat later than the quote;
# without this wait, entry_iv is stored as None and the live delta re-gate is a no-op.
_GREEKS_WAIT_FRACTION = 0.6

# Pending live-order confirmation events keyed by order_id.
# Populated by execute_candidate; resolved by the Telegram callback handler.
_live_confirm_events: dict[int, asyncio.Event] = {}


def register_live_confirm(order_id: int) -> asyncio.Event:
    """Create and register a confirmation event for a pending live order."""
    event = asyncio.Event()
    _live_confirm_events[order_id] = event
    return event


def resolve_live_confirm(order_id: int) -> bool:
    """Signal live confirmation for order_id. Called by the Telegram callback handler.

    Returns True if an event existed and was set; False if already expired/resolved.
    """
    event = _live_confirm_events.pop(order_id, None)
    if event:
        event.set()
        return True
    return False


async def _fetch_quote(ib: IB, candidate: TradeCandidate) -> tuple[OptionQuote, Contract]:
    """Qualify the option contract and fetch a live bid/ask snapshot.

    Returns (OptionQuote, qualified_contract).
    Raises ValueError if qualification or quote acquisition fails.
    """
    contract = build_option(
        candidate.underlying,
        candidate.expiry,
        candidate.strike,
        candidate.right.value,
    )
    # Bounded (audit O4-F05): an IBKR that never answers is a failed qualify, so no order.
    first = await qualify_one_async(ib, contract)
    if first is None or not getattr(first, "conId", None):
        raise ValueError(f"Could not qualify option contract for {candidate.candidate_id}")
    qualified = cast(Contract, first)

    timeout = _quote_timeout()
    loop = asyncio.get_running_loop()
    # "101" requests open interest; model greeks (delta/IV) stream by default for options
    # and are used for the send-time re-gate and for storing entry IV at fill.
    ticker = req_fresh_mkt_data(
        ib, qualified, genericTickList="101", snapshot=False, regulatorySnapshot=False
    )

    def _has_quote() -> bool:
        return _two_sided(ticker)

    def _has_greeks() -> bool:
        g = getattr(ticker, "modelGreeks", None)
        return g is not None and _safe_float(getattr(g, "impliedVol", None)) is not None

    # Phase 1: wait for a usable bid/ask.
    deadline = loop.time() + timeout
    while not _has_quote() and loop.time() < deadline:
        await asyncio.sleep(0.1)

    # Phase 2: bid/ask are in — give modelGreeks a bounded extra window to stream so the
    # live delta re-gate has a delta and entry_iv is captured. Degrade gracefully if they
    # never arrive (entry_iv stays None; the re-gate falls back to the decision-time gate).
    greeks_deadline = loop.time() + timeout * _GREEKS_WAIT_FRACTION
    while _has_quote() and not _has_greeks() and loop.time() < greeks_deadline:
        await asyncio.sleep(0.1)

    ib.cancelMktData(qualified)

    bid = _safe_float(ticker.bid)
    ask = _safe_float(ticker.ask)
    ask = ask if ask is not None and ask > 0 else None

    if ask is None:
        raise ValueError(f"No live ask received for {candidate.candidate_id} within {timeout}s")

    return _option_quote(candidate, ticker, bid, ask), qualified


def _option_quote(
    candidate: TradeCandidate, ticker: object, bid: float | None, ask: float
) -> OptionQuote:
    """The ``OptionQuote`` the re-gates read: bid/ask from the ticker, greeks if they streamed."""
    greeks = getattr(ticker, "modelGreeks", None)
    return OptionQuote(
        underlying=candidate.underlying,
        right=candidate.right,
        strike=candidate.strike,
        expiry=candidate.expiry,
        bid=bid,
        ask=ask,
        delta=_safe_float(getattr(greeks, "delta", None)) if greeks else None,
        iv=_safe_float(getattr(greeks, "impliedVol", None)) if greeks else None,
        underlying_price=_positive_float(getattr(greeks, "undPrice", None)) if greeks else None,
    )


def _now() -> float:
    """The chase's clock (the running loop's monotonic time); a seam so a test can run a
    seven-minute chase without waiting."""
    return asyncio.get_running_loop().time()


async def _refetch_bid_ask(ib: IB, qualified: Contract) -> tuple[float | None, float | None]:
    """Fresh bid/ask for an already-qualified contract — used by the chase loop (N11).

    The reprice loop runs 45–90 s after the order was placed, so the bid/ask captured at
    placement is stale by the time we chase. This pulls the *current* two-sided market (no
    re-qualify, no greeks wait — the chase only needs bid/ask) so each step moves toward the
    live bid, not a price that may no longer exist. Returns (bid, ask); ask is None unless a
    real positive ask arrived within the quote timeout.
    """
    timeout = _quote_timeout()
    loop = asyncio.get_running_loop()
    ticker = req_fresh_mkt_data(
        ib, qualified, genericTickList="101", snapshot=False, regulatorySnapshot=False
    )

    def _has_quote() -> bool:
        return _two_sided(ticker)

    deadline = loop.time() + timeout
    while not _has_quote() and loop.time() < deadline:
        await asyncio.sleep(0.1)
    ib.cancelMktData(qualified)

    bid = _safe_float(ticker.bid)
    ask = _safe_float(ticker.ask)
    return bid, (ask if ask is not None and ask > 0 else None)


async def _refetch_quote(
    ib: IB, qualified: Contract, candidate: TradeCandidate
) -> OptionQuote | None:
    """A fresh bid/ask **and greeks** for an already-qualified contract, for the entry chase's
    per-step re-gate (R5). Same read as the placement quote (``req_fresh_mkt_data``, open-interest
    tick, a bounded wait for the model greeks) without re-qualifying the contract. ``None`` when no
    real positive ask arrived in time, so the step is simply skipped."""
    timeout = _quote_timeout()
    loop = asyncio.get_running_loop()
    ticker = req_fresh_mkt_data(
        ib, qualified, genericTickList="101", snapshot=False, regulatorySnapshot=False
    )

    def _has_greeks() -> bool:
        g = getattr(ticker, "modelGreeks", None)
        return g is not None and _safe_float(getattr(g, "impliedVol", None)) is not None

    deadline = loop.time() + timeout
    while not _two_sided(ticker) and loop.time() < deadline:
        await asyncio.sleep(0.1)
    greeks_deadline = loop.time() + timeout * _GREEKS_WAIT_FRACTION
    while _two_sided(ticker) and not _has_greeks() and loop.time() < greeks_deadline:
        await asyncio.sleep(0.1)
    ib.cancelMktData(qualified)

    bid = _safe_float(ticker.bid)
    ask = _safe_float(ticker.ask)
    if ask is None or ask <= 0:
        return None
    return _option_quote(candidate, ticker, bid, ask)


# Cap on ``orders.detail`` once the chase's step lines are added (the column is unbounded text;
# this keeps one row readable).
_MAX_DETAIL_CHARS = 1800


def _entry_chase_cfg(exec_cfg: object) -> EntryChaseCfg | None:
    """The validated ``execution.entry_chase`` block, or None when it is absent or did not
    validate (a bad block switches only this feature off: entries then use ``reprice_*``)."""
    block = getattr(exec_cfg, "entry_chase", None)
    return block if isinstance(block, EntryChaseCfg) else None


def _step_line(n: int | str, quote: OptionQuote, limit: float) -> str:
    spread = csp_spread_pct(quote.bid, quote.ask)
    spread_txt = f"{spread:.1f}" if spread is not None else "n/a"
    bid_txt = f"{quote.bid:.2f}" if quote.bid is not None else "n/a"
    return f"step {n}: bid={bid_txt} ask={quote.ask:.2f} spread={spread_txt}% limit={limit:.2f}"


def _with_steps(text: str, steps: list[str]) -> str:
    """*text* followed by the chase's step lines, kept within ``_MAX_DETAIL_CHARS`` (the front is
    what the web and the tests read, so it is the tail of the step log that is cut)."""
    if not steps:
        return text
    out = f"{text} | " + "; ".join(steps)
    return out if len(out) <= _MAX_DETAIL_CHARS else out[: _MAX_DETAIL_CHARS - 3] + "..."


async def _alert_unconfirmed(
    bot: Bot,
    chat_id: str,
    candidate: TradeCandidate,
    order_id: int,
    settled: Settled,
    state: str,
) -> None:
    """The one Telegram line R-1 asks for when the broker cannot confirm an order is gone. Never
    raises: the row already says it."""
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"⚠️ {candidate.underlying} order {order_id}: {settled.detail}. It may still be "
                f"working at IBKR, so the row stays {state}. Check IBKR."
            ),
        )
    except Exception:
        log.exception("Failed to send the unconfirmed-cancel alert for order_id=%s", order_id)


async def execute_candidate(
    ib: IB,
    bot: Bot,
    chat_id: str,
    order_id: int,
    candidate: TradeCandidate,
    *,
    sizing: SizingContext | None = None,
    envelope: tuple[EnvelopeRoom, ShockInputs] | None = None,
) -> None:
    """Execute a single pre-validated TradeCandidate: qualify → quote → place → monitor → confirm.

    *sizing* is the send-time sizing context the order poll built (`approval._send_context`); it
    reaches the fresh-quote re-gate, which re-checks the scale-in ladder and the same-day
    loss-exit block against it. The poll passes it explicitly.

    *envelope* is the send-time risk envelope (`approval._send_envelope`, with the puts sent
    earlier in the same pass in its book). A cash-secured put's own line is re-tested with
    ``envelope.admits`` at the **fresh** quote's IV and underlying price before ``placeOrder``
    (risk-envelope Task 19, H7): ``on`` refuses it like the live-quote re-gate, ``record`` writes
    ``sizing_actions`` kind ``envelope_record``. No envelope while the switch is ``on`` refuses.
    """
    cfg = get_config()
    fill_timeout = cfg.execution.fill_timeout_minutes * 60.0

    # ROLL is a two-leg combo (buy-to-close + sell-to-open); the single-leg path below would
    # mis-send it as a naked SELL. Delegate to the dedicated combo executor, which qualifies
    # both legs, re-gates the new short, and places one atomic BAG order. (Imported lazily to
    # avoid a circular import — roll_executor reuses helpers from this module.)
    if candidate.strategy == Strategy.ROLL:
        from src.execution.roll_executor import execute_roll

        await execute_roll(ib, bot, chat_id, order_id, candidate)
        return

    # The broker's id once ``placeOrder`` has returned: from then on the order may be working at
    # IBKR whatever happens locally, so no path below may record it rejected or cancelled on its own
    # word (audit 2026-12-15, A3-F11, O1-F02).
    placed_ib_order_id: int | None = None
    try:
        if cfg.is_live:
            # Live mode: send a pre-quote notice, wait for human confirmation,
            # then fetch a FRESH quote immediately before placing the order.
            # This prevents a stale limit price computed before the confirm wait.
            confirm_event = register_live_confirm(order_id)
            from src.notify.formatters import format_live_confirm_request

            confirm_text = format_live_confirm_request(
                underlying=candidate.underlying,
                strike=candidate.strike,
                right=candidate.right.value,
                expiry=candidate.expiry,
                contracts=candidate.contracts,
            )
            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton("CONFIRM LIVE", callback_data=f"confirm_live:{order_id}")]]
            )
            await bot.send_message(
                chat_id=chat_id, text=confirm_text, parse_mode="MarkdownV2", reply_markup=keyboard
            )
            try:
                await asyncio.wait_for(confirm_event.wait(), timeout=fill_timeout)
            except TimeoutError:
                _live_confirm_events.pop(order_id, None)
                log.warning(
                    "Live confirmation timed out — order NOT placed: order_id=%s candidate=%s",
                    order_id,
                    candidate.candidate_id,
                )
                await bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"Live confirmation timed out for {candidate.underlying} "
                        f"(order_id={order_id}) — order NOT placed."
                    ),
                )
                with session_scope() as session:
                    row = session.get(OrderRow, order_id)
                    if row:
                        row.state = OrderState.CANCELLED
                        row.detail = "Live confirmation timeout"
                return

        # Fetch a fresh quote now — after confirmation for live mode, immediately
        # for paper mode. This is the price that will be sent to the broker.
        quote, qualified = await _fetch_quote(ib, candidate)

        # Second Rules Engine pass — against the FRESH live quote (delta drift / collapsed mid).
        live_verdict = validate_live_quote(candidate, quote, sizing=sizing)
        # The risk envelope against the fresh quote's IV (Task 19): added to the same verdict.
        envelope_reasons = _envelope_at_send(candidate, quote, envelope)
        if envelope_reasons:
            live_verdict = live_verdict.model_copy(
                update={
                    "verdict": Verdict.REJECT,
                    "reasons": [*live_verdict.reasons, *envelope_reasons],
                }
            )
        if live_verdict.verdict != Verdict.PASS:
            live_detail = _live_regate_detail(candidate, quote) + _envelope_detail(
                live_verdict.reasons, envelope
            )
            log.warning(
                "Live re-gate REJECT — order_id=%s candidate=%s reasons=%s "
                "(bid=%s ask=%s delta=%s greeks_source=%s; %s)",
                order_id,
                candidate.candidate_id,
                live_verdict.reasons,
                quote.bid,
                quote.ask,
                quote.delta,
                quote.greeks_source,
                live_detail,
            )
            from src.notify.formatters import _humanize_reject_reason

            # Humanised, not the raw codes — a bare Python list repr like
            # "['live_premium_collapse']" is what row.detail used to read, and the
            # web Orders table renders this field verbatim.
            reasons_text = (
                ", ".join(_humanize_reject_reason(r) for r in live_verdict.reasons)
                + f" ({live_detail})"
            )
            with session_scope() as session:
                row = session.get(OrderRow, order_id)
                if row:
                    row.state = OrderState.REJECTED
                    row.detail = f"Live re-validation failed: {reasons_text}"
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    f"Order NOT placed — {candidate.underlying} failed live re-validation "
                    f"({reasons_text})."
                ),
            )
            from src.notify.sender import send_order_notification

            try:
                await send_order_notification(
                    "failed",
                    candidate=candidate,
                    order_id=order_id,
                    failure_reason=f"Live re-validation failed: {reasons_text}",
                )
            except Exception:
                log.exception(
                    "Failed to send re-gate failure notification for order_id=%s", order_id
                )
            return

        order = build_limit_order(candidate, quote)

        trade = ib.placeOrder(qualified, order)
        placed_ib_order_id = int(trade.order.orderId)
        log.info(
            "Order placed — candidate=%s orderId=%s lmtPrice=%.2f",
            candidate.candidate_id,
            trade.order.orderId,
            order.lmtPrice,
        )

        lmt = float(order.lmtPrice) if order.lmtPrice is not None else None
        # The scale-in ladder could not be re-checked (no underlying price anywhere): say so on
        # the order, so the gap is visible rather than silent (ruling 48).
        ladder_note = live_ladder_note(candidate, quote, sizing)
        with session_scope() as session:
            row = session.get(OrderRow, order_id)
            if row:
                row.state = OrderState.SUBMITTED
                row.ib_order_id = trade.order.orderId
                row.limit_price = lmt
                if ladder_note:
                    row.detail = f"{row.detail} — {ladder_note}" if row.detail else ladder_note

        from src.notify.sender import send_order_notification

        option_mid = (
            (quote.bid + quote.ask) / 2
            if quote.bid is not None and quote.ask is not None
            else quote.ask
        )
        try:
            await send_order_notification(
                "placed",
                candidate=candidate,
                order_id=order_id,
                limit_price=lmt,
                underlying_price=None,
                option_mid=option_mid,
            )
        except Exception:
            log.exception("Failed to send placed notification for order_id=%s", order_id)

        # Wait for terminal state or timeout — optionally chasing the fill by repricing the
        # limit toward the bid (config-gated). An entry follows ``execution.entry_chase`` (R5): a
        # longer, finer chase whose steps are capped by ``concession_floor`` and each re-gated on
        # a fresh quote. When that block did not validate, the old ``reprice_*`` /
        # ``fill_timeout_minutes`` settings apply, as before. The premium floor still stops the
        # chase from ever selling below min_live_premium_ratio × approved premium.
        exec_cfg = cfg.execution
        # `is True` (not bool()) so a MagicMock config attribute in tests reads as disabled.
        reprice_enabled = getattr(exec_cfg, "reprice_enabled", False) is True
        chase_cfg = _entry_chase_cfg(exec_cfg) if reprice_enabled else None
        if chase_cfg is not None:
            reprice_interval = float(chase_cfg.interval_seconds)
            max_reprices = chase_cfg.max_reprices
            step_pct = chase_cfg.step_pct
            wait_seconds = chase_cfg.timeout_minutes * 60.0
        else:
            if reprice_enabled:
                log.warning(
                    "execution.entry_chase is not set: order_id=%s chases on execution.reprice_*",
                    order_id,
                )
            reprice_interval = _as_float(getattr(exec_cfg, "reprice_interval_seconds", 45.0), 45.0)
            max_reprices = int(_as_float(getattr(exec_cfg, "max_reprices", 0), 0.0))
            step_pct = _as_float(getattr(exec_cfg, "reprice_step_pct", 0.34), 0.34)
            wait_seconds = fill_timeout
        risk_cfg = getattr(cfg, "risk", {})
        min_ratio = (
            (risk_cfg.get("live_execution", {}) or {}).get("min_live_premium_ratio")
            if isinstance(risk_cfg, dict)
            else None
        )
        min_ratio_f = _as_float(min_ratio, 0.0) if min_ratio is not None else 0.0
        floor = (
            min_ratio_f * candidate.premium if (min_ratio_f > 0 and candidate.premium > 0) else None
        )
        initial_limit = lmt  # the placement mid: the concession cap counts down from it
        step_lines: list[str] = []  # the chase's per-step log, appended to orders.detail
        chase_stopped: str | None = None  # why the re-gate ended the chase, if it did

        deadline = _now() + wait_seconds
        next_reprice_at = _now() + reprice_interval
        reprices_done = 0
        while not trade.isDone():
            await asyncio.sleep(1)
            now = _now()
            if now > deadline:
                # settle_terminal sends the cancel and asks the broker whether it took.
                log.warning("Fill timeout for order_id=%s — cancelling", order_id)
                break
            if (
                reprice_enabled
                and reprices_done < max_reprices
                and now >= next_reprice_at
                and not trade.isDone()
            ):
                next_reprice_at = now + reprice_interval
                cur_limit = _safe_float(order.lmtPrice)
                if chase_cfg is not None:
                    # R5: a full fresh quote (greeks too), re-gated before the step is taken.
                    fresh_quote = await _refetch_quote(ib, qualified, candidate)
                    fresh_bid = fresh_quote.bid if fresh_quote is not None else None
                    fresh_ask = fresh_quote.ask if fresh_quote is not None else None
                else:
                    fresh_quote = None
                    # N11: chase the CURRENT market, not the bid captured before placement.
                    fresh_bid, fresh_ask = await _refetch_bid_ask(ib, qualified)
                if trade.isDone():
                    # It filled (or ended) while the quote was fetched: ``placeOrder`` on a done
                    # trade asserts, and a "modify" of a filled order is an error at IBKR (A3-F02).
                    break
                if chase_cfg is not None and chase_cfg.regate_each_reprice and fresh_quote:
                    regate = validate_live_quote(candidate, fresh_quote, sizing=sizing)
                    if regate.verdict != Verdict.PASS:
                        # The market moved out of what was approved: end the chase and cancel
                        # through the settle path below, never a quiet extra step.
                        chase_stopped = "re-gate refused: " + ", ".join(regate.reasons)
                        log.warning(
                            "Entry chase ended — order_id=%s candidate=%s %s (%s)",
                            order_id,
                            candidate.candidate_id,
                            chase_stopped,
                            _live_regate_detail(candidate, fresh_quote),
                        )
                        break
                if (
                    chase_cfg is not None
                    and cur_limit is not None
                    and fresh_bid is not None
                    and fresh_ask is not None
                    and initial_limit is not None
                ):
                    step_floor: float | None = concession_floor(
                        initial_limit,
                        fresh_bid,
                        fresh_ask,
                        chase_cfg.max_concession_pct,
                        floor if floor is not None else 0.0,
                    )
                else:
                    step_floor = floor
                new_price = (
                    reprice_limit(
                        "SELL", cur_limit, fresh_bid, fresh_ask, step_pct, floor=step_floor
                    )
                    if cur_limit is not None and fresh_bid is not None
                    else None
                )
                if new_price is not None:
                    order.lmtPrice = new_price  # modify in place (same orderId → IB amends)
                    ib.placeOrder(qualified, order)
                    reprices_done += 1
                    log.info(
                        "Reprice %d/%d order_id=%s -> %.2f",
                        reprices_done,
                        max_reprices,
                        order_id,
                        new_price,
                    )
                    if fresh_quote is not None:
                        step_lines.append(_step_line(reprices_done, fresh_quote, new_price))
                    with session_scope() as session:
                        row = session.get(OrderRow, order_id)
                        if row:
                            row.limit_price = new_price
                            if step_lines:
                                row.detail = _with_steps(
                                    (row.detail or "").split(" | ")[0], step_lines
                                )

        filled_qty: float = getattr(trade.orderStatus, "filled", 0.0) or 0.0
        settled: Settled | None = None
        if filled_qty < candidate.contracts:
            # Not completely filled and no longer working as far as the library knows. That is
            # not proof: a refused re-price also reads Cancelled while the order is live. Cancel
            # what is working and ask the broker (S-1, R-1); a fill that lands meanwhile counts.
            settled = await settle_terminal(ib, trade)
            filled_qty = settled.filled
        avg_price: float = getattr(trade.orderStatus, "avgFillPrice", 0.0) or 0.0
        ib_status: str = settled.status if settled else getattr(trade.orderStatus, "status", "")
        unconfirmed = settled is not None and not settled.confirmed_done

        if filled_qty > 0:
            # Collect exec id and commission from fills if available.
            exec_id: str | None = None
            commission: float | None = None
            if trade.fills:
                exec_id = getattr(getattr(trade.fills[-1], "execution", None), "execId", None)
                total_comm = 0.0
                for f in trade.fills:
                    cr = getattr(f, "commissionReport", None)
                    if cr is not None:
                        c = getattr(cr, "commission", None)
                        if c is not None and c > 0:
                            total_comm += c
                commission = total_comm if total_comm > 0 else None

            new_state = (
                OrderState.FILLED if filled_qty >= candidate.contracts else OrderState.PARTIAL
            )
            with session_scope() as session:
                fill_row = FillRow(
                    order_id=order_id,
                    candidate_id=candidate.candidate_id,
                    action=order.action,  # "SELL" credit / "BUY" debit → signs EOD cashflow
                    filled_qty=filled_qty,
                    avg_price=avg_price,
                    commission=commission,
                    ib_exec_id=exec_id,
                    entry_iv=quote.iv,  # IV at execution → monitor's IV-spike baseline
                    is_live=cfg.is_live,
                )
                session.add(fill_row)
                row = session.get(OrderRow, order_id)
                if row:
                    row.state = new_state
                    row.filled_qty = filled_qty
                    row.avg_fill_price = avg_price
                    if unconfirmed and settled is not None:
                        # the rest may still fill: see R-1
                        row.detail = _with_steps(settled.detail, step_lines)

            record_outcome(candidate.candidate_id, FILLED)
            log.info(
                "Fill recorded — candidate=%s qty=%.0f @ %.2f state=%s",
                candidate.candidate_id,
                filled_qty,
                avg_price,
                new_state,
            )

            # Campaign chaining (C6): update the wheel P&L thread for this symbol.
            try:
                from src.storage.campaigns import attach_fill_to_campaign

                attach_fill_to_campaign(
                    candidate.underlying,
                    candidate.candidate_id,
                    candidate.strategy.value,
                    order.action,
                    avg_price,
                    filled_qty,
                )
            except Exception:
                log.warning(
                    "Campaign update failed for %s — non-fatal",
                    candidate.candidate_id,
                    exc_info=True,
                )
            from src.notify.formatters import format_fill_confirm
            from src.notify.sender import send_order_notification

            msg = format_fill_confirm(
                underlying=candidate.underlying,
                strategy=candidate.strategy.value,
                strike=candidate.strike,
                right=candidate.right.value,
                expiry=candidate.expiry,
                filled_qty=filled_qty,
                avg_price=avg_price,
            )
            await bot.send_message(chat_id=chat_id, text=msg, parse_mode="MarkdownV2")
            try:
                await send_order_notification(
                    "filled",
                    candidate=candidate,
                    order_id=order_id,
                    limit_price=lmt,
                    filled_qty=filled_qty,
                    avg_price=avg_price,
                )
            except Exception:
                log.exception("Failed to send filled notification for order_id=%s", order_id)
            if unconfirmed and settled is not None:
                await _alert_unconfirmed(bot, chat_id, candidate, order_id, settled, new_state)

        elif unconfirmed and settled is not None:
            # R-1: the broker cannot confirm the order is gone, so it stays working. The row keeps
            # ``submitted`` (it blocks a second order on this contract) and a later cycle settles it.
            with session_scope() as session:
                row = session.get(OrderRow, order_id)
                if row and row.state == OrderState.SUBMITTED:
                    row.detail = _with_steps(settled.detail, step_lines)
            log.warning(
                "Order not confirmed gone — candidate=%s status=%s: %s",
                candidate.candidate_id,
                ib_status,
                settled.detail,
            )
            await _alert_unconfirmed(
                bot, chat_id, candidate, order_id, settled, OrderState.SUBMITTED
            )

        elif ib_status in ("Inactive", "ApiCancelled", "Error"):
            with session_scope() as session:
                row = session.get(OrderRow, order_id)
                if row:
                    row.state = OrderState.REJECTED
                    row.detail = _with_steps(f"IB rejected: {ib_status}", step_lines)
            log.warning(
                "Order rejected by IB — candidate=%s status=%s", candidate.candidate_id, ib_status
            )
            await bot.send_message(
                chat_id=chat_id,
                text=f"Order rejected by IB: {candidate.underlying} ({ib_status})",
            )
            try:
                await send_order_notification(
                    "failed",
                    candidate=candidate,
                    order_id=order_id,
                    limit_price=lmt,
                    failure_reason=f"IB rejected: {ib_status}",
                )
            except Exception:
                log.exception("Failed to send IB-rejection notification for order_id=%s", order_id)

        else:
            with session_scope() as session:
                row = session.get(OrderRow, order_id)
                if row and row.state == OrderState.SUBMITTED:
                    row.state = OrderState.CANCELLED
                    stopped = f" (chase ended: {chase_stopped})" if chase_stopped else ""
                    row.detail = _with_steps(f"Cancelled/timeout: {ib_status}{stopped}", step_lines)
            log.info(
                "Order cancelled/timed-out — candidate=%s status=%s",
                candidate.candidate_id,
                ib_status,
            )
            try:
                await send_order_notification(
                    "failed",
                    candidate=candidate,
                    order_id=order_id,
                    limit_price=lmt,
                    failure_reason=f"Order timed out / cancelled ({ib_status})",
                )
            except Exception:
                log.exception("Failed to send timeout notification for order_id=%s", order_id)

    except Exception:
        log.exception(
            "Unexpected error executing order_id=%s candidate=%s", order_id, candidate.candidate_id
        )
        with session_scope() as session:
            row = session.get(OrderRow, order_id)
            if row and row.state not in (OrderState.FILLED, OrderState.PARTIAL):
                if placed_ib_order_id is not None:
                    # IBKR holds the order: REJECTED would be false and would let the next scan
                    # queue a duplicate (``has_active_order`` does not count it). Keep it working;
                    # ``reconcile_orphan_fills`` records a fill and Task 6's resolver ends a DAY order.
                    row.state = OrderState.SUBMITTED
                    row.ib_order_id = row.ib_order_id or placed_ib_order_id
                    row.detail = (
                        "exception after placement; the order may still be working at IBKR "
                        "(resolved from the broker later)"
                    )
                else:
                    row.state = OrderState.REJECTED
                    row.detail = "Execution exception"
        # Do not re-raise — this runs inside a background asyncio Task; re-raising
        # would silently kill the task and stop all future order processing.
