"""Long-running Telegram polling daemon — handles button callbacks, command queries,
and order execution.

Responsibilities:
  • Receives Approve/Reject inline-keyboard callbacks, writes ApprovalRow +
    enqueues QUEUED OrderRow (handle_button — synchronous DB work only).
  • Holds the exec TWS connection (clientId 14) in the same asyncio event loop as
    the Telegram Application, and polls for QUEUED orders every
    execution.poll_interval_seconds via a background asyncio task.
  • Provides interactive query commands:
      /scan      — run full pipeline scan
      /positions — live portfolio positions
      /account   — account balances
      /health    — system health check
      /status    — combined overview
      /pending   — list pending approvals
      /fills     — recent fills (last 7 days)
      /expire    — expire all pending approvals
      /halt      — kill switch: stop all order transmission
      /resume    — release the kill switch
      /regime    — market regime (SPY, QQQ) and its CSP limits; /regime off|on suspends or resumes them
      /help      — command list

Only the configured TELEGRAM_CHAT_ID can trigger any command or approval.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import signal
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, NamedTuple
from zoneinfo import ZoneInfo

from ib_async import IB
from sqlalchemy.exc import IntegrityError
from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from src.claude.memory import USER_REJECTED, record_outcome
from src.common.config import get_config, get_regime_cfg
from src.common.market_hours import (
    holiday_name,
    is_market_holiday,
    is_new_entry_window,
    is_rth,
    is_trading_day,
    next_session,
    now_et_hhmm,
    seconds_until_next_aligned_mark,
    seconds_until_time,
    today_et,
)
from src.common.schemas import ApprovalStatus, AutonomyLevel, OrderState, TradeCandidate
from src.execution.approval import (
    check_sizing_config_at_startup,
    process_queued_orders,
    run_breaker_check,
)
from src.execution.executor import resolve_live_confirm

# Profit-take orchestration lives in src/execution/ (N23 — trading control flow is not the notify
# layer's job). Imported under their historical private names so the intraday loop and existing
# tests keep working; the Telegram sends go through the passed bot.
from src.execution.profit_take import check_loss_exits as _check_loss_exits
from src.execution.profit_take import check_profit_takes as _check_profit_takes
from src.execution.profit_take import (
    net_entry_credit_per_share as _net_entry_credit_per_share,  # noqa: F401  (re-exported for tests)
)
from src.execution.reconciliation import (
    reconcile_external_closes,
    reconcile_orphan_fills,
    recover_orphan_orders,
)
from src.ibkr.connection import (
    AutoReconnect,
    connect_with_retry,
    debounce_account_summary_on_reconnect,
    suppress_account_summary_on_reconnect,
)
from src.notify.command_drain import drain_once
from src.notify.regime_notice import format_regime_status
from src.notify.robust_bot import RobustBot
from src.notify.sender import thread_id
from src.orchestrator.scan_retries import unfetched_summary
from src.regime.refresh import refresh_regime_cached
from src.storage.approvals import expire_stale_approvals
from src.storage.claude_rungs import enforce_live_rungs, sync_breaker_demotions
from src.storage.db import init_db, session_scope
from src.storage.models import ApprovalRow, CandidateRow, FillRow, OrderRow
from src.storage.orders import has_active_order
from src.storage.regime_state import regime_suspended, resume_regime, suspend_regime
from src.storage.system_settings import (
    SCAN_COMPLETED_KEY,
    HaltNotStored,
    autonomy_progress,
    enforce_live_autonomy_evidence,
    get_autonomy_level,
    get_halt_reason,
    get_setting,
    is_halted,
    promotion_blockers,
    set_autonomy_level,
    set_halted,
    set_setting,
)

if TYPE_CHECKING:
    from src.orchestrator.scan import ScanResult

logger = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

# /health flags a symbol's IV history as stale when its newest observation is older than this
# many days. The EOD job appends daily, so a healthy symbol sits at 0–1 day (3 over a weekend);
# >5 means the appender or backfill has stopped running (N4).
_IV_STALE_DAYS = 5

# system_settings key: ET calendar date the buy-to-own list was last sent by the intraday loop.
# The buy screen is scored every cycle (cheap), but only sent once per day — on whichever
# cycle first completes that day — instead of every 15 minutes (2026-08-28).
_BUY_LIST_SENT_DATE_KEY = "buy_list_gate_last_sent_date"

# The forced full sweep runs once per ET trading day (2026-10-10), not once per process start:
# scan_state is persisted, so after a mid-session restart the normal materiality gate (plus its
# force_full_scan_minutes staleness timer) is correct. The retry queue is persisted for the same
# reason — the forced sweep used to cover for losing it on restart.
_FULL_SWEEP_DATE_KEY = "intraday_full_sweep_et_date"
_RETRY_QUEUE_KEY = "intraday_pending_retry_symbols"


def _et_today() -> date:
    return datetime.now(_ET).date()


async def envelope_manual_buy_check(ib: Any) -> int:
    """E13 / spec §3.7.4: one Telegram line per stock buy the system did not place.

    Run by ``envelope_manual_buy_loop`` on the RTH ledger sweep's cadence, reading the rows the
    sweep and the commission hook ingested (the day's executions). For every
    ``book="manual"`` STK buy of today not yet reported (``system_settings`` key
    ``envelope_manual_buy_seen``, one line per exec id) it measures the book on stored IV now
    (after) and without those shares (before), and posts S10 and U_ew before and after with the
    headroom against the next session's L(t) (the glide's, or the targets while no glide has
    started). Display only: a manual order is never gated. Returns the lines posted; never raises.
    """
    try:
        from src.analytics.shock import measure
        from src.analytics.shock_inputs import build_inputs, stored_ivs
        from src.common.books import les_by_name_for_envelope, value_exposure
        from src.common.config import get_envelope_cfg
        from src.common.market_hours import next_session
        from src.engine.envelope import without_shares
        from src.ibkr.portfolio import get_account_snapshot_async, get_positions
        from src.notify.formatters import format_manual_buy_line
        from src.notify.notices import send_notice
        from src.storage.envelope_state import (
            limits_on,
            load_glide,
            mark_manual_buys_seen,
            new_manual_buys,
        )

        today = today_et()
        buys = await asyncio.to_thread(new_manual_buys, today)
        if not buys:
            return 0
        cfg = get_config()
        positions = get_positions(ib)
        account = await get_account_snapshot_async(ib, cfg.secrets.ibkr_account)
        exposure = value_exposure()
        value_by_name = dict(exposure.by_name) if exposure.active and exposure.readable else {}
        underlyings = sorted(
            {(p.underlying or p.symbol).upper() for p in positions if p.sec_type == "OPT"}
        )
        after_inputs = await asyncio.to_thread(
            lambda: build_inputs(
                positions,
                nlv=account.net_liquidation,
                value_by_name=value_by_name,
                les_by_name=les_by_name_for_envelope(),
                ivs=stored_ivs(underlyings),
            )
        )
        after = measure(after_inputs)
        try:
            rec = load_glide()
        except Exception:
            rec = None
        if rec is not None:
            s10_lim, uew_lim = limits_on(rec, next_session(today))
            label = "tomorrow's L(t)"
        else:
            env_cfg = get_envelope_cfg()
            s10_lim, uew_lim = env_cfg.s10_target_pct, env_cfg.uew_target
            label = "the targets (no glide yet)"
        posted = 0
        for buy in buys:
            before = measure(without_shares(after_inputs, buy.symbol, buy.qty))
            text = format_manual_buy_line(
                before,
                after,
                buy.symbol,
                buy.qty,
                s10_limit=s10_lim,
                uew_limit=uew_lim,
                limit_label=label,
            )
            if await send_notice(text):
                posted += 1
        await asyncio.to_thread(mark_manual_buys_seen, [b.exec_id for b in buys])
        return posted
    except Exception:
        logger.warning("envelope: the manual-buy check failed", exc_info=True)
        return 0


async def envelope_manual_buy_loop(ib: Any, *, interval_minutes: float | None = None) -> None:
    """Every ``ledger.live_sweep_minutes`` during RTH, with the exec connection up, run
    ``envelope_manual_buy_check`` over what the ledger has ingested (the sweep in
    ``src.ledger.live`` and the commission hook write the rows; this only reads them). A failure
    is logged and the loop goes on."""
    minutes = (
        interval_minutes if interval_minutes is not None else get_config().ledger.live_sweep_minutes
    )
    while True:
        await asyncio.sleep(minutes * 60)
        try:
            if ib is None or not is_rth() or not ib.isConnected():
                continue
            await envelope_manual_buy_check(ib)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("envelope: manual-buy loop cycle failed", exc_info=True)


def _full_sweep_due() -> bool:
    return get_setting(_FULL_SWEEP_DATE_KEY) != _et_today().isoformat()


def _mark_full_sweep_done() -> None:
    set_setting(_FULL_SWEEP_DATE_KEY, _et_today().isoformat())


def _load_retry_queue(bot_data: dict) -> set[str]:
    if "pending_retry_symbols" not in bot_data:
        try:
            bot_data["pending_retry_symbols"] = set(json.loads(get_setting(_RETRY_QUEUE_KEY, "[]")))
        except (ValueError, TypeError):
            bot_data["pending_retry_symbols"] = set()
    return set(bot_data["pending_retry_symbols"])


def _save_retry_queue(bot_data: dict, symbols: set[str]) -> None:
    bot_data["pending_retry_symbols"] = set(symbols)
    set_setting(_RETRY_QUEUE_KEY, json.dumps(sorted(symbols)))


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------


def _is_authorized(update: Update) -> bool:
    """Return True iff the update is from the configured chat."""
    if update.effective_chat is None:
        return False
    cfg = get_config()
    if not cfg.secrets.telegram_chat_id:
        return False
    return update.effective_chat.id == int(cfg.secrets.telegram_chat_id)


# ---------------------------------------------------------------------------
# Approve / Reject button handlers
# ---------------------------------------------------------------------------


def _process_button(
    approval_id: int, action: str, decided_by: str = "telegram"
) -> tuple[bool, str, str]:
    """Synchronous DB work: update approval status, optionally enqueue an order.

    Returns (found, decision_text, candidate_id_short).
    decision_text is plain text (no parse_mode) suitable for edit_message_text.
    ``decided_by`` records who decided ("telegram" for a tap; the command drain's indirection
    passes "web"). It is written once, with the decision, and never read back by the trading path.
    """
    found = False
    decision_text = ""
    candidate_short = ""

    try:
        with session_scope() as session:
            approval = session.get(ApprovalRow, approval_id)
            if approval is None:
                return False, "", ""

            found = True
            candidate_short = (
                approval.candidate_id[:16] + "..."
                if len(approval.candidate_id) > 16
                else approval.candidate_id
            )

            # Idempotency guard: Telegram retries the same callback if our ack is slow.
            if approval.status != ApprovalStatus.PENDING:
                return found, f"Already {approval.status}\n({candidate_short})", candidate_short

            # Fetch candidate for human-readable display in the decision text.
            from sqlalchemy import select

            crow = session.execute(
                select(CandidateRow).where(CandidateRow.candidate_id == approval.candidate_id)
            ).scalar_one_or_none()

            if crow:
                from src.notify.formatters import fmt_strike

                right_lbl = "Call" if crow.right == "C" else "Put"
                strat_lbl = crow.strategy.replace("_", " ").title()
                expiry_str = f" · {crow.expiry}" if crow.expiry else ""
                strike_lbl = fmt_strike(crow.strike)
                candidate_display = (
                    f"{crow.underlying} {strat_lbl} ${strike_lbl} {right_lbl}{expiry_str}"
                )
            else:
                candidate_display = candidate_short

            approval.decided_at = datetime.now(UTC)
            approval.decided_by = decided_by

            if action == "approve":
                approval.status = ApprovalStatus.APPROVED
                # Idempotency: the same candidate can be surfaced by more than one scan
                # (each with its own approval). If an order is already working or filled
                # for this candidate, mark this approval approved but do NOT create a
                # second order — that would double the position.
                if has_active_order(session, approval.candidate_id):
                    logger.info(
                        "Approve skip — active order already exists for %s",
                        approval.candidate_id,
                    )
                    return found, f"✅ Already queued\n{candidate_display}", candidate_short
                # Execute exactly the payload the human was shown (N2a): prefer the snapshot
                # frozen on the approval at send time; fall back to the CandidateRow payload
                # for legacy approvals created before the freeze existed.
                snapshot = approval.snapshot or (crow.payload if crow else None)
                order = OrderRow(
                    candidate_id=approval.candidate_id,
                    approval_id=approval_id,
                    state=OrderState.QUEUED,
                    snapshot=snapshot,
                    # Autonomy evidence is counted per mode (final review I1).
                    is_live=bool(get_config().is_live),
                )
                session.add(order)
                decision_text = f"✅ Approved — queued for execution\n{candidate_display}"
            else:
                approval.status = ApprovalStatus.REJECTED
                decision_text = f"❌ Rejected\n{candidate_display}"
                record_outcome(approval.candidate_id, USER_REJECTED)

    except IntegrityError:
        # UniqueConstraint on OrderRow.approval_id fired — a concurrent Telegram
        # callback already created the OrderRow for this approval. Safe to ignore.
        logger.warning(
            "Duplicate OrderRow for approval_id=%s — concurrent callback dropped",
            approval_id,
        )
        return found, f"Already processing\n({candidate_short})", candidate_short

    return found, decision_text, candidate_short


async def handle_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle Approve/Reject inline button presses."""
    query = update.callback_query
    if query is None:
        return
    await query.answer()

    if not _is_authorized(update):
        logger.warning(
            "Ignoring button from unauthorized chat %s",
            update.effective_chat and update.effective_chat.id,
        )
        return

    data = query.data or ""
    if data.startswith("repair:"):
        await _handle_repair_button(query, context, data)
        return
    if data.startswith("disc:"):
        await _handle_discretionary_button(query, context, data)
        return
    parts = data.split(":", 1)
    if len(parts) != 2 or parts[0] not in ("approve", "reject"):
        logger.warning("Unexpected callback_data: %r", data)
        return

    action, id_str = parts
    try:
        approval_id = int(id_str)
    except ValueError:
        logger.warning("Non-integer approval_id in callback_data: %r", data)
        return

    found, decision_text, _ = _process_button(approval_id, action)

    if not found:
        await query.edit_message_text("Trade not found (may have been cleared).")
        return

    # decision_text is plain text — no parse_mode needed.
    await query.edit_message_text(decision_text)
    logger.info("Button %s for approval_id=%s processed", action, approval_id)


class RepairTap(NamedTuple):
    """What a tap on a repair card did: the card's new *text*, and *approved_now* (True only when
    this very call moved the proposal from pending to approved). A trim or de-lever is executed
    only on ``approved_now``: a second tap on the same card, or on a copy of it, finds the
    proposal already decided and sends nothing (audit A7-F10)."""

    text: str
    approved_now: bool


def _process_repair_button(
    proposal_id: int, action: str, decided_by: str = "telegram"
) -> RepairTap:
    """Synchronous DB work for a tap on a repair card (risk-envelope Task 30, P10).

    Reject records the decision. Approve acts by kind: a covered-call overlay raises an ordinary
    approval for its call (with an expiry, ``approval.ttl_minutes`` from the tap: the order poll
    cancels an approval that has none) and runs ``_process_button`` on it unchanged (the order is
    re-gated by the Rules Engine on a fresh quote at send time); a stop-adding writes a
    ``universe_overrides`` remove of the name from ``would_own``. A trim or de-lever is only
    marked approved here: the caller sends it through the stock order path, and only when the
    returned ``approved_now`` is True. Returns the card's new text (plain) and that flag."""
    from src.storage.repair_proposals import decide, load_proposal

    loaded = load_proposal(proposal_id)
    if loaded is None:
        return RepairTap("Repair proposal not found.", False)
    proposal, status = loaded
    label = f"{proposal.kind.replace('_', ' ')} {proposal.symbol}"
    if status != "pending":
        return RepairTap(f"Already {status}: {label}", False)
    if action != "approve":
        decide(proposal_id, "rejected", by=decided_by)
        return RepairTap(f"❌ Rejected: {label}", False)
    if proposal.kind == "cc_overlay":
        cand = proposal.candidate
        if cand is None:
            decide(proposal_id, "failed", by=decided_by, result="no covered call on the proposal")
            return RepairTap(f"Nothing to approve: {label}", False)
        if not decide(proposal_id, "approved", by=decided_by):
            return RepairTap(f"Already decided: {label}", False)
        with session_scope() as s:
            approval = ApprovalRow(
                candidate_id=cand.candidate_id,
                status=ApprovalStatus.PENDING,
                chat_id=str(get_config().secrets.telegram_chat_id or ""),
                snapshot=cand.model_dump(mode="json"),
                expires_at=datetime.now(UTC) + timedelta(minutes=get_config().approval.ttl_minutes),
            )
            s.add(approval)
            s.flush()
            approval_id = approval.id
        _found, text, _short = _process_button(approval_id, "approve", decided_by)
        decide(proposal_id, "sent", by=decided_by, result=f"approval {approval_id}")
        return RepairTap(f"Repair overlay: {text}", True)
    if proposal.kind == "stop_adding":
        from src.common.universe import invalidate_universe_cache
        from src.storage.universe_overrides import set_override

        if not decide(proposal_id, "approved", by=decided_by):
            return RepairTap(f"Already decided: {label}", False)
        with session_scope() as s:
            set_override(
                s,
                symbol=proposal.symbol,
                list_name="would_own",
                action="remove",
                created_by=f"repair:{proposal_id}",
            )
        invalidate_universe_cache()
        decide(proposal_id, "sent", by=decided_by, result="would_own remove override")
        return RepairTap(
            f"✅ Stop adding {proposal.symbol}: removed from would_own (no new cash-secured put). "
            "Undo it on the web Universe page.",
            True,
        )
    if not decide(proposal_id, "approved", by=decided_by):
        return RepairTap(f"Already decided: {label}", False)
    return RepairTap(f"✅ Approved: {label}. Sending it through the stock order path.", True)


async def _handle_repair_button(query: Any, context: ContextTypes.DEFAULT_TYPE, data: str) -> None:
    """``repair:<id>:approve|reject`` (risk-envelope Task 30). Tap-only: this tap is the human
    decision; nothing in a repair proposal is ever sent without one (P10)."""
    parts = data.split(":")
    if len(parts) != 3 or parts[2] not in ("approve", "reject", "sellonly", "hold"):
        logger.warning("Unexpected repair callback_data: %r", data)
        return
    try:
        proposal_id = int(parts[1])
    except ValueError:
        logger.warning("Non-integer repair id in callback_data: %r", data)
        return
    from src.storage.repair_proposals import load_proposal

    if parts[2] == "hold":  # a must-answer card's Hold: only asks for the typed reason (P5 (b))
        if query.message is not None:
            await query.message.reply_text(f"Send /hold {proposal_id} <your reason>")
        return
    if parts[2] == "sellonly":  # a de-lever's "Sell only" (Task 32); on any other card, nothing
        first = await asyncio.to_thread(load_proposal, proposal_id)
        if first is None or first[0].kind != "delever":
            logger.warning("Sell only on a non-de-lever repair card: %r", data)
            return
    action = "reject" if parts[2] == "reject" else "approve"
    tap = await asyncio.to_thread(_process_repair_button, proposal_id, action)
    text = tap.text
    await query.edit_message_text(text)
    logger.info("Repair button %s for proposal %s processed", parts[2], proposal_id)
    if action != "approve" or not tap.approved_now:
        return  # a repeated tap (or a copy of the card) never sends a second order
    loaded = await asyncio.to_thread(load_proposal, proposal_id)
    if loaded is None or loaded[1] != "approved" or loaded[0].kind not in ("trim", "delever"):
        return
    with_twin = parts[2] != "sellonly"
    ib_exec: IB | None = context.bot_data.get("ib_exec")
    if ib_exec is None or not ib_exec.isConnected():
        from src.storage.repair_proposals import decide

        await asyncio.to_thread(
            decide, proposal_id, "failed", by="telegram", result="broker not connected"
        )
        await query.edit_message_text(f"{text}\nBroker not connected: nothing was sent.")
        return
    from src.execution.repair_orders import execute_repair

    async def _send() -> None:
        # Its own task: a stock order waits up to the fill timeout, and the bot keeps serving.
        done = await execute_repair(ib_exec, loaded[0], with_twin=with_twin)
        try:
            await query.edit_message_text(f"{text}\n{done}")
        except Exception:
            logger.warning("repair %s: card not updated", proposal_id, exc_info=True)

    asyncio.create_task(_send())


async def handle_live_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle [CONFIRM LIVE] button presses for live-order second confirmation."""
    query = update.callback_query
    if query is None:
        return
    await query.answer()

    if not _is_authorized(update):
        logger.warning(
            "Ignoring live confirm from unauthorized chat %s",
            update.effective_chat and update.effective_chat.id,
        )
        return

    data = query.data or ""
    if not data.startswith("confirm_live:"):
        return

    try:
        order_id = int(data.split(":", 1)[1])
    except (IndexError, ValueError):
        logger.warning("Invalid confirm_live callback_data: %r", data)
        return

    resolved = resolve_live_confirm(order_id)
    if resolved:
        await query.edit_message_text(
            f"✅ LIVE order confirmed — executing now. (order_id={order_id})"
        )
        logger.info("Live confirmation received for order_id=%s", order_id)
    else:
        await query.edit_message_text(
            f"Order {order_id} not found — it may have already timed out."
        )


async def handle_close_short(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the Close button on a roll-policy ``close`` card (2026-10-11).

    ``close_short:<conId>`` names the exact contract (``close_short:<conId>:x1:<id>`` when the tap is
    on Claude's X1 proposal: the same close, noted ``x1:<id>``, and the proposal row records what
    came of it). The position is re-read from the broker
    and quoted fresh; a contract no longer short places nothing. Buying back is risk-reducing,
    so like every other close it goes through ``close_short_position`` (order/fill records,
    cancel-on-timeout, idempotency) rather than the Rules Engine, stamped
    ``CloseReason.DEFENSIVE``. The tap is the human decision.
    """
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    if not _is_authorized(update):
        logger.warning(
            "Ignoring close button from unauthorized chat %s",
            update.effective_chat and update.effective_chat.id,
        )
        return
    data = query.data or ""
    # ``close_short:<conId>`` or, for Claude's X1 proposal, ``close_short:<conId>:x1:<proposal id>``.
    parts = data.split(":")
    x1_id: int | None = None
    try:
        con_id = int(parts[1])
        if len(parts) >= 4 and parts[2] == "x1":
            x1_id = int(parts[3])
    except (IndexError, ValueError):
        logger.warning("Invalid close_short callback_data: %r", data)
        return

    def _tapped(result: str) -> None:
        if x1_id is not None:
            from src.storage import x1_proposals

            x1_proposals.mark_tapped(x1_id, result)

    ib_exec: IB | None = context.bot_data.get("ib_exec")
    ib_scan: IB | None = context.bot_data.get("ib_scan")
    if ib_exec is None or ib_scan is None:
        _tapped("failed")
        await query.edit_message_text("Broker not connected — nothing was closed.")
        return

    from src.common.schemas import CloseReason
    from src.execution import position_manager
    from src.execution.profit_take import _quote_short
    from src.ibkr import portfolio

    pos = next(
        (
            p
            for p in portfolio.get_positions(ib_scan)
            if p.con_id == con_id and p.sec_type == "OPT" and p.position < 0
        ),
        None,
    )
    if pos is None:
        _tapped("not_open")
        await query.edit_message_text("That short is no longer open — nothing was closed.")
        return
    # One buy-back per short (Mastermind B1 review C1): a roll that is pending approval or already
    # working buys this same contract back, and a roll combo's order row carries the NEW leg's
    # candidate id, so the close path's own idempotency does not see it. Applies to the plain
    # "Close now" tap as well as Claude's X1 one.
    from src.execution.roll_pipeline import pending_roll_approval_for

    if pending_roll_approval_for(pos) is not None:
        _tapped("roll_pending")
        await query.edit_message_text(
            "A roll of that short is pending or working — nothing was closed. "
            "Reject or let the roll finish first."
        )
        return
    bid, ask = await _quote_short(ib_scan, pos)
    if ask is None:
        _tapped("no_quote")
        await query.edit_message_text("No live quote for that short — nothing was closed.")
        return
    note = f"x1:{x1_id}" if x1_id is not None else ""

    async def _close() -> None:
        # Its own task (audit A3-F10): a close waits up to the fill timeout, and the bot handles
        # one update at a time, so awaiting it here queued /halt, Approve and Reject behind it.
        try:
            result = await position_manager.close_short_position(
                ib_exec, pos, bid, ask, reason=CloseReason.DEFENSIVE, note=note
            )
        except Exception:
            logger.exception("Close tap: the close of %s raised", pos.symbol)
            _tapped("failed")
            text = "Close failed — check IBKR manually."
        else:
            _tapped(
                result.status
                if result.status in ("filled", "partial", "working", "skipped")
                else "failed"
            )
            if result.status in ("filled", "partial"):
                text = (
                    f"🛑 Closed {result.filled_qty:.0f} of {pos.symbol} @ {result.avg_price:.2f}."
                )
            elif result.status == "skipped":
                text = "A close for that short is already working."
            elif result.status == "working" and result.detail == "cancel_not_confirmed":
                text = (
                    "Close order did not fill before the timeout and the broker has not confirmed "
                    "the cancel — it may still be working; check IBKR."
                )
            elif result.status == "working":
                text = "Close order did not fill before the timeout — cancelled; check IBKR."
            else:
                text = "Close failed — check IBKR manually."
        try:
            await query.edit_message_text(text)
        except Exception:
            logger.warning("Close tap: the card was not updated", exc_info=True)

    context.application.create_task(_close())


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


async def handle_help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show all available commands."""
    if not _is_authorized(update) or update.message is None:
        return
    from src.notify.formatters import format_help

    await update.message.reply_text(format_help(), parse_mode="MarkdownV2")


async def _run_ticker_scan_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    ticker: str,
    ib_scan: IB,
) -> None:
    """Handle /scan TICKER — single-ticker on-demand scan."""
    assert update.message is not None  # caller checked
    chat_id = str(update.effective_chat.id)  # type: ignore[union-attr]

    prog_msg = await update.message.reply_text(
        f"🔍 *Scanning {ticker}\\.\\.\\.*\n_Fetching option chain and analytics\\._",
        parse_mode="MarkdownV2",
    )
    prog_msg_id = prog_msg.message_id

    async def _task() -> None:
        from src.orchestrator.scan import TickerNotFoundError, run_ticker_scan

        try:
            await run_ticker_scan(
                ib_scan,
                ticker,
                bot=context.bot,
                chat_id=chat_id,
                progress_msg_id=prog_msg_id,
            )
        except TickerNotFoundError:
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=prog_msg_id,
                    text=f"❌ *{_md_escape(ticker)}* — ticker not found on IBKR\\.",
                    parse_mode="MarkdownV2",
                )
            except Exception:
                pass
        except Exception:
            logger.exception("Single-ticker scan failed for %s", ticker)
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=prog_msg_id,
                    text=f"❌ Scan failed for *{_md_escape(ticker)}* — check logs\\.",
                    parse_mode="MarkdownV2",
                )
            except Exception:
                pass

    asyncio.create_task(_task())


def _md_escape(text: str) -> str:
    """Escape a string for Telegram MarkdownV2 (minimal, for inline use in approval_service)."""
    for c in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(c, f"\\{c}")
    return text


async def _notify_manual_scan_outcome(
    bot: object, chat_id: str, prog_msg_id: int, result: ScanResult, ib_scan: IB
) -> None:
    """Edit the /scan progress message when the run didn't complete as a full, clean sweep.

    `run_scan` always sends whatever candidates it found regardless of how the run ended, so a
    lease-contention skip or a mid-scan half-dead-socket abort (`aborted_unhealthy`) otherwise
    looks identical to a normal completion — the operator sees an empty/short results screen with
    no indication some of the universe was never fetched. Mirrors the intraday loop's
    `_notify_scan_blocked` for the same abort, but edits the existing progress message instead of
    sending a new one, and is not throttled (rare and actionable, same as `_notify_scan_blocked`).
    A normal completion leaves the progress message as `run_scan`'s dashboard callback last
    rendered it — this is a no-op in that case.
    """
    if result.lease_skipped:
        await bot.edit_message_text(  # type: ignore[attr-defined]
            chat_id=chat_id,
            message_id=prog_msg_id,
            text="🔍 *Scan skipped*\n\nAnother scan is already running — try again shortly\\.",
            parse_mode="MarkdownV2",
        )
    elif result.aborted_unhealthy:
        processed = (
            result.provenance.chain_ibkr
            + result.provenance.chain_failed
            + result.provenance.chain_skipped
        )
        try:
            await bot.edit_message_text(  # type: ignore[attr-defined]
                chat_id=chat_id,
                message_id=prog_msg_id,
                text=(
                    "\U0001f6d1 *Scan blocked mid\\-run*\n\n"
                    f"IBKR data farm stopped responding after "
                    f"{processed}/{result.total_symbols} symbols — results below are "
                    f"partial\\. Forcing a reconnect; try again in a moment\\. If it repeats, "
                    f"check logs/system\\-approval\\.log for Error 10197 \\(competing live session\\) or "
                    f"Error 1100 \\(Gateway lost its IBKR link\\)\\."
                ),
                parse_mode="MarkdownV2",
            )
        except Exception:
            logger.exception("/scan: failed to send mid-run abort notice")
        await _force_scan_reconnect(ib_scan)


async def handle_news_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/news TICKER — queue an on-demand news brief (built and posted by the news process to the
    News thread). /news — link to the latest digest. Only the brief queue is imported here
    (spec §10.7)."""
    if not _is_authorized(update) or update.message is None:
        return
    import src.news.briefs as briefs  # not `from src.news import briefs`: the fence sees `src.news`

    cfg = get_config()
    if not context.args:
        link = await asyncio.to_thread(
            briefs.latest_digest_link,
            cfg.secrets.telegram_chat_id,
            cfg.secrets.telegram_thread_news,
        )
        tail = f"\nLatest digest: {link}" if link else "\nNo digest posted yet."
        await update.message.reply_text("Usage: /news TICKER (e.g. /news NVDA)" + tail)
        return
    raw = context.args[0]
    try:
        sym = briefs.normalize_symbol(raw)
        await asyncio.to_thread(briefs.enqueue_brief, raw, "telegram")
    except briefs.InvalidSymbol:
        await update.message.reply_text(f"{raw!r} is not a ticker. Usage: /news NVDA")
        return
    try:
        note = await asyncio.to_thread(briefs.service_note)
    except Exception:
        logger.debug("/news: service_note failed", exc_info=True)
        note = None
    if note:
        await update.message.reply_text(f"📰 Queued {sym} brief. ⚠️ {note}")
        return
    await update.message.reply_text(f"📰 Building {sym} brief → News thread")


# ---------------------------------------------------------------------------
# The value book (Part 6): taps become intents; /value reads the book read-only
# ---------------------------------------------------------------------------


def _value_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def handle_value_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """A tap on a value card (spec §9.7): forward it as an intent; the value process decides, re-gates and sends."""
    query = update.callback_query
    if query is None or not _is_authorized(update):
        return
    from src.common import value_commands as vc

    parsed = vc.parse_callback(query.data or "")
    if parsed is None:
        logger.warning("Unexpected value callback_data: %r", query.data)
        await query.answer("Not a value button.")
        return
    action, target, fp = parsed
    kind, payload = (
        ("value_trim", {"episode": fp})
        if action == "trim"
        else (f"value_{action}", {"proposal_id": target, "fingerprint": fp})
    )
    key = f"{kind}:{fp if action == 'trim' else target}"
    from src.storage.app_commands import enqueue_command

    with session_scope() as s:
        _, created = enqueue_command(
            s, kind=kind, payload=payload, requested_by="telegram", dedupe_key=key
        )
        s.commit()
    await query.answer(
        "Queued: the value process acts on it within a minute." if created else "Already queued."
    )


_VALUE_LISTS = (("deep_value", "Deep value"), ("quality_growth", "Quality growth"))


def _ago(then: datetime, now: datetime) -> str:
    minutes = max(0, int((now - then).total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    return f"{hours // 24} days ago"


def _money(v: float | None) -> str:
    return "n/a" if v is None else f"${v:,.2f}"


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


def _value_name_line(view: object, list_name: str, label: str) -> str:
    from src.common.value_view import TickerFileView

    assert isinstance(view, TickerFileView)
    deep = list_name == "deep_value"
    verdict, by = view.effective.get(
        list_name, (view.verdict_deep if deep else view.verdict_growth, "python")
    )
    fair = view.fair_value_deep if deep else view.fair_value_growth
    mos = view.mos_deep if deep else view.mos_growth
    who = "Claude" if by == "claude" else "Python"
    return f"{label}: {verdict} ({who}), fair value {_money(fair)}, margin of safety {_pct(mos)}"


def _queue_value_intent(kind: str, symbol: str) -> bool:
    from src.storage.app_commands import enqueue_command

    with session_scope() as s:
        _, created = enqueue_command(
            s, kind=kind, payload={"symbol": symbol}, requested_by="telegram"
        )
        s.commit()
    return created


def _value_overview() -> tuple[str, list] | None:
    """The /value text and the proposals waiting for a tap, or None when value.db cannot be read."""
    from src.common import value_view as vv

    now = _value_now()
    lines: list[str] = []
    for list_name, label in _VALUE_LISTS:
        names = vv.top_names(list_name, 5)
        if names is None:
            return None
        lines.append(f"{label}:")
        if not names:
            lines.append("  no READY or WATCH names")
        for v in names:
            lines.append(
                f"  {_value_name_line(v, list_name, v.symbol)}, scored {_ago(v.computed_at, now)}"
            )
    proposals = vv.open_proposals()
    if proposals is None:
        return None
    waiting = [p for p in proposals if p.needs_tap and p.status == "pending"]
    lines.append(
        f"Waiting for your tap: {len(waiting)}" if waiting else "Nothing is waiting for your tap."
    )
    return "\n".join(lines), waiting


async def handle_value_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/value (top names and proposals), /value NAME (the stored file), /value NAME analyse (queue Claude's read).
    Reads only src.common.value_view; it builds no scorecard and edits no table but app_commands."""
    if not _is_authorized(update) or update.message is None:
        return
    import re

    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    from src.common import value_commands as vc
    from src.common import value_view as vv
    from src.common.market_hours import previous_session

    args = list(context.args or [])
    if not args:
        overview = await asyncio.to_thread(_value_overview)
        if overview is None:
            await update.message.reply_text(
                "There is no value book to read yet (value.db is missing or unreadable)."
            )
            return
        text, waiting = overview
        await update.message.reply_text(text)
        for p in waiting:
            rows = [
                [
                    InlineKeyboardButton(
                        "Approve", callback_data=vc.callback_data("approve", p.id, p.fingerprint)
                    ),
                    InlineKeyboardButton(
                        "Reject", callback_data=vc.callback_data("reject", p.id, p.fingerprint)
                    ),
                ]
            ]
            verb = "Buy" if p.kind == "buy" else "Sell"
            await update.message.reply_text(
                f"{verb} {p.shares:g} {p.symbol} (proposal {p.id}, at the close of {_money(p.price)}): "
                f"{p.reason.replace('_', ' ')}",
                reply_markup=InlineKeyboardMarkup(rows),
            )
        return
    sym = args[0].strip().lstrip("$").upper()
    if not re.match(r"^[A-Z][A-Z0-9.\-]{0,9}$", sym):
        await update.message.reply_text(f"{args[0]!r} is not a ticker. Usage: /value NVDA")
        return
    if len(args) > 1:
        if args[1].lower() not in ("analyse", "analyze"):
            await update.message.reply_text("Usage: /value NAME or /value NAME analyse")
            return
        await asyncio.to_thread(_queue_value_intent, "value_analyse", sym)
        await update.message.reply_text(
            f"Queued Claude's analysis of {sym}. The value process picks it up on its next pass; "
            "if a read is produced it is stored with the name's file, and the value thread says "
            "so here if Claude is off or the request fails."
        )
        return
    view = await asyncio.to_thread(vv.read_ticker_file, sym)
    if view is None:
        await asyncio.to_thread(_queue_value_intent, "value_refresh", sym)
        await update.message.reply_text(
            f"{sym} is not scored yet. Asked the value process to score it; a card follows in the "
            "value thread if the name can be scored (it says so there if it cannot)."
        )
        return
    now = _value_now()
    lines = [
        f"{sym}: price {_money(view.price)}, file as of {view.as_of}, scored {_ago(view.computed_at, now)}"
    ]
    lines += [_value_name_line(view, ln, label) for ln, label in _VALUE_LISTS]
    if view.held_shares > 0:
        lines.append(f"The value book holds {view.held_shares:g} shares.")
    if view.open_reevaluation:
        lines.append(f"An open {view.open_reevaluation} re-evaluation is pausing adds.")
    if view.as_of < previous_session(today_et()):
        await asyncio.to_thread(_queue_value_intent, "value_refresh", sym)
        lines.append(
            "This file is older than the last settled session. Asked the value process to refresh it; "
            "a new card follows in the value thread if it can be scored."
        )
    await update.message.reply_text("\n".join(lines))


async def handle_scan_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Trigger a full live pipeline scan, or a single-ticker scan when a symbol is given.

    Usage:
      /scan          — full universe sweep (unchanged behaviour)
      /scan AAPL     — single-ticker scan for AAPL
    """
    if not _is_authorized(update) or update.message is None:
        if update.effective_chat:
            logger.warning("Ignoring /scan from unauthorized chat %s", update.effective_chat.id)
        return

    ib_scan: IB | None = context.bot_data.get("ib_scan")
    if ib_scan is None or not ib_scan.isConnected():
        await update.message.reply_text(
            "IBKR market data connection unavailable — scan aborted\\.", parse_mode="MarkdownV2"
        )
        return

    # Single-ticker mode: /scan AAPL
    if context.args:
        ticker = context.args[0].upper()
        await _run_ticker_scan_command(update, context, ticker, ib_scan)
        return

    # Single-flight: two overlapping scans would interleave market data requests.
    if context.bot_data.get("scan_running"):
        await update.message.reply_text(
            "A scan is already running — please wait for it to finish\\.", parse_mode="MarkdownV2"
        )
        return
    context.bot_data["scan_running"] = True

    prog_msg = await update.message.reply_text(
        "🔍 *Scan started*\nFetching market data and running analytics\\. Results arrive in \\~1\\-2 minutes\\.",
        parse_mode="MarkdownV2",
    )
    # Second message: live progress bar + ETA + current-activity line + red error log.
    dash_msg = await update.message.reply_text(
        "🔍 *Scanning…* 0%\n▱▱▱▱▱▱▱▱▱▱\n\n⚙️ Starting scan…",
        parse_mode="MarkdownV2",
    )

    chat_id = str(update.effective_chat.id)  # type: ignore[union-attr]
    prog_msg_id = prog_msg.message_id
    dash_msg_id = dash_msg.message_id

    _update_progress = _make_editor(context.bot, chat_id, prog_msg_id)
    _update_dashboard = _make_editor(context.bot, chat_id, dash_msg_id)

    async def _run_and_notify() -> None:
        from src.orchestrator.scan import run_scan

        try:
            result = await run_scan(
                ib_scan,
                context.bot,
                chat_id,
                progress_callback=_update_progress,
                dashboard_callback=_update_dashboard,
            )
            # Manual /scan runs the full-sweep path — actively_wheeling ∪ held names get an
            # unconditional chain fetch, and dip_watch names get seed-only unless they gapped
            # ≥3% overnight (see _compute_material_symbols' force_full_sweep branch, 2026-08-28).
            # It satisfies the intraday loop's "one full sweep per ET trading day" requirement,
            # so mark today swept here too (same persisted system_settings key) to spare the
            # next 15-min cycle a redundant forced full sweep.
            _mark_full_sweep_done()
            await _notify_manual_scan_outcome(context.bot, chat_id, prog_msg_id, result, ib_scan)
        except Exception:
            logger.exception("Scan failed")
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=prog_msg_id,
                    text="🔍 *Scan failed*\n\n⚠️ Unexpected error — check logs\\.",
                    parse_mode="MarkdownV2",
                )
            except Exception:
                pass
        finally:
            context.bot_data["scan_running"] = False

    asyncio.create_task(_run_and_notify())


async def handle_positions_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show live portfolio positions with P&L."""
    if not _is_authorized(update) or update.message is None:
        return

    ib: IB | None = context.bot_data.get("ib_scan")
    if ib is None or not ib.isConnected():
        await update.message.reply_text(
            "IBKR connection unavailable — start the approval service with TWS running\\.",
            parse_mode="MarkdownV2",
        )
        return

    try:
        cfg = get_config()
        from src.ibkr.portfolio import get_account_snapshot_async, get_positions
        from src.notify.formatters import format_positions

        positions = get_positions(ib)
        account = (
            await get_account_snapshot_async(ib, cfg.secrets.ibkr_account)
            if cfg.secrets.ibkr_account
            else None
        )
        text = format_positions(positions, account)
        await update.message.reply_text(text, parse_mode="MarkdownV2")
    except Exception:
        logger.exception("/positions command failed")
        await update.message.reply_text(
            "Failed to fetch positions — check logs\\.", parse_mode="MarkdownV2"
        )


def _scoreboard_headline() -> tuple[list[str] | None, str | None]:
    """The R6 headline (when a run boundary is marked) and the protection block for ``/account``
    (Run 2 foundations Task 14). Best-effort: a failure leaves the part out, never the balances."""
    lines: list[str] | None = None
    protection: str | None = None
    try:
        from src.common.market_hours import today_et
        from src.notify.formatters import format_scoreboard_lines
        from src.reporting.scoreboard import build_scoreboard

        board = build_scoreboard(today_et())
        if board.run is not None:
            lines = format_scoreboard_lines(board)
    except Exception:
        logger.exception("/account: the scoreboard headline failed")
    try:
        from src.notify.formatters import format_protection_status
        from src.storage.envelope_switches import protection_statuses

        protection = format_protection_status(protection_statuses())
    except Exception:
        logger.exception("/account: the protection line failed")
    return lines, protection


async def handle_account_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show account balances: buying power, net liq, margin."""
    if not _is_authorized(update) or update.message is None:
        return

    ib: IB | None = context.bot_data.get("ib_scan")
    if ib is None or not ib.isConnected():
        await update.message.reply_text("IBKR connection unavailable\\.", parse_mode="MarkdownV2")
        return

    cfg = get_config()
    if not cfg.secrets.ibkr_account:
        await update.message.reply_text("IBKR\\_ACCOUNT not set in \\.env", parse_mode="MarkdownV2")
        return

    try:
        from src.ibkr.portfolio import get_account_snapshot_async
        from src.notify.formatters import format_account

        account = await get_account_snapshot_async(ib, cfg.secrets.ibkr_account)
        lines, protection = _scoreboard_headline()
        await update.message.reply_text(
            format_account(account, lines, protection), parse_mode="MarkdownV2"
        )
    except Exception:
        logger.exception("/account command failed")
        await update.message.reply_text(
            "Failed to fetch account data — check logs\\.", parse_mode="MarkdownV2"
        )


async def handle_health_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """System health check: connections, DB, last scan, open orders."""
    if not _is_authorized(update) or update.message is None:
        return

    ib_exec: IB | None = context.bot_data.get("ib_exec")
    ib_scan: IB | None = context.bot_data.get("ib_scan")

    ib_exec_ok = ib_exec is not None and ib_exec.isConnected()
    ib_scan_ok = ib_scan is not None and ib_scan.isConnected()

    db_ok = False
    last_scan_at: datetime | None = None
    pending_approvals = 0
    open_orders = 0

    try:
        from sqlalchemy import func, select

        from src.storage.models import CandidateRow

        with session_scope() as sess:
            db_ok = True
            last_scan_at = sess.execute(
                select(CandidateRow.created_at).order_by(CandidateRow.created_at.desc()).limit(1)
            ).scalar_one_or_none()

            pending_approvals = sess.execute(
                select(func.count())
                .select_from(ApprovalRow)
                .where(ApprovalRow.status == ApprovalStatus.PENDING)
            ).scalar_one()

            open_orders = sess.execute(
                select(func.count())
                .select_from(OrderRow)
                .where(OrderRow.state.in_([OrderState.QUEUED, OrderState.SUBMITTED]))
            ).scalar_one()
    except Exception:
        logger.exception("/health DB query failed")

    # IV-history staleness (N4): IV rank is the largest score weight and a hard gate, so a stale
    # window silently degrades every scan. Warn when a universe symbol's latest obs is too old.
    iv_stale: list[tuple[str, int | None]] = []
    try:
        from src.common.config import get_config
        from src.storage.iv_history import stale_symbols

        u = get_config().universe
        symbols = sorted(
            set(u.get("indexes", [])) | set(u.get("watchlist", [])) | set(u.get("would_own", []))
        )
        iv_stale = stale_symbols(symbols, _IV_STALE_DAYS)
    except Exception:
        logger.exception("/health IV-staleness check failed")

    from src.notify.formatters import format_health

    text = format_health(
        ib_exec_ok, ib_scan_ok, last_scan_at, pending_approvals, open_orders, db_ok, iv_stale
    )
    await update.message.reply_text(text, parse_mode="MarkdownV2")


async def handle_status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Combined overview: account + short options + pending approvals."""
    if not _is_authorized(update) or update.message is None:
        return

    ib: IB | None = context.bot_data.get("ib_scan")
    positions = []
    account = None

    if ib is not None and ib.isConnected():
        try:
            cfg = get_config()
            from src.ibkr.portfolio import get_account_snapshot_async, get_positions

            positions = get_positions(ib)
            if cfg.secrets.ibkr_account:
                # isConnected() only reflects the TCP/exec-socket handshake — it stays True
                # through the half-dead-socket state (Error 1100: data farm gone, socket
                # still up) that the scan loop's own health probe guards against. Without a
                # bound here, accountSummaryAsync hangs forever in that state and /status
                # never replies at all (2026-08-27). Time out on the same budget as that
                # probe and fall through with account=None rather than block indefinitely.
                account = await asyncio.wait_for(
                    get_account_snapshot_async(ib, cfg.secrets.ibkr_account),
                    timeout=cfg.market_data.health_probe_timeout_seconds,
                )
        except TimeoutError:
            logger.warning("/status: account snapshot timed out — IBKR data farm unresponsive")
        except Exception:
            logger.exception("/status: failed to fetch IBKR data")
    else:
        await update.message.reply_text(
            "_IBKR connection unavailable — account/position data not shown\\._",
            parse_mode="MarkdownV2",
        )

    pending_approvals = 0
    open_orders = 0
    try:
        from sqlalchemy import func, select

        with session_scope() as sess:
            pending_approvals = sess.execute(
                select(func.count())
                .select_from(ApprovalRow)
                .where(ApprovalRow.status == ApprovalStatus.PENDING)
            ).scalar_one()
            open_orders = sess.execute(
                select(func.count())
                .select_from(OrderRow)
                .where(OrderRow.state.in_([OrderState.QUEUED, OrderState.SUBMITTED]))
            ).scalar_one()
    except Exception:
        logger.exception("/status DB query failed")

    from src.notify.formatters import format_status

    text = format_status(
        positions,
        account,
        pending_approvals,
        open_orders,
        scans_run=context.bot_data.get("intraday_scans_run", 0),
        scans_skipped=context.bot_data.get("intraday_scans_skipped", 0),
    )
    if is_halted():
        banner = _md_escape_halt(get_halt_reason())
        text = f"🛑 *EXECUTION HALTED* — {banner}\n\n{text}"
    await update.message.reply_text(text, parse_mode="MarkdownV2")


def _md_escape_halt(reason: str) -> str:
    """Minimal MarkdownV2 escape for the halt reason shown in /status."""
    out = reason or "manual"
    for ch in r"_*[]()~`>#+-=|{}.!":
        out = out.replace(ch, f"\\{ch}")
    return out


async def handle_pending_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """List all pending approvals with expiry times."""
    if not _is_authorized(update) or update.message is None:
        return

    try:
        from sqlalchemy import select

        with session_scope() as session:
            approvals = (
                session.query(ApprovalRow)
                .filter(ApprovalRow.status == ApprovalStatus.PENDING)
                .order_by(ApprovalRow.created_at.asc())
                .all()
            )

            pending_data: list[dict] = []
            for a in approvals:
                crow = session.execute(
                    select(CandidateRow).where(CandidateRow.candidate_id == a.candidate_id)
                ).scalar_one_or_none()
                pending_data.append(
                    {
                        "approval_id": a.id,
                        "candidate_id": a.candidate_id,
                        "underlying": crow.underlying if crow else "?",
                        "strategy": crow.strategy if crow else "?",
                        "right": crow.right if crow else "?",
                        "strike": crow.strike if crow else 0.0,
                        "expiry": crow.expiry if crow else None,
                        "blended_score": crow.blended_score if crow else 0.0,
                        "expires_at": a.expires_at,
                        "created_at": a.created_at,
                    }
                )

        from src.notify.formatters import format_pending_approvals

        text = format_pending_approvals(pending_data)
        await update.message.reply_text(text, parse_mode="MarkdownV2")
    except Exception:
        logger.exception("/pending command failed")
        await update.message.reply_text(
            "Failed to fetch pending approvals — check logs\\.", parse_mode="MarkdownV2"
        )


async def handle_fills_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show recent fills from the last 7 days."""
    if not _is_authorized(update) or update.message is None:
        return

    try:
        from sqlalchemy import select

        cutoff = datetime.now(UTC) - timedelta(days=7)

        with session_scope() as session:
            rows = session.execute(
                select(FillRow, CandidateRow)
                .join(CandidateRow, CandidateRow.candidate_id == FillRow.candidate_id)
                .where(FillRow.filled_at >= cutoff)
                .order_by(FillRow.filled_at.desc())
                .limit(20)
            ).all()

            fills_data: list[dict] = []
            for fill, candidate in rows:
                fills_data.append(
                    {
                        "filled_at": fill.filled_at,
                        "underlying": candidate.underlying,
                        "strategy": candidate.strategy,
                        "right": candidate.right,
                        "strike": candidate.strike,
                        "expiry": candidate.expiry,
                        "filled_qty": fill.filled_qty,
                        "avg_price": fill.avg_price,
                        "action": fill.action,
                        "is_live": fill.is_live,
                    }
                )

        from src.notify.formatters import format_fills_history

        text = format_fills_history(fills_data)
        await update.message.reply_text(text, parse_mode="MarkdownV2")
    except Exception:
        logger.exception("/fills command failed")
        await update.message.reply_text(
            "Failed to fetch fills — check logs\\.", parse_mode="MarkdownV2"
        )


async def handle_calendar_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show a per-day P&L calendar for the last 30 days."""
    if not _is_authorized(update) or update.message is None:
        return

    try:
        from collections import defaultdict
        from zoneinfo import ZoneInfo

        from sqlalchemy import select

        _ET_ZONE = ZoneInfo("America/New_York")
        cutoff = datetime.now(UTC) - timedelta(days=30)

        with session_scope() as session:
            rows = (
                session.execute(
                    select(FillRow).where(FillRow.filled_at >= cutoff).order_by(FillRow.filled_at)
                )
                .scalars()
                .all()
            )

            # Group by ET calendar date, computing signed net cashflow per day.
            by_date: dict[date, dict] = defaultdict(lambda: {"cashflow": 0.0, "fills": 0})
            for row in rows:
                filled_et = (
                    row.filled_at.astimezone(_ET_ZONE) if row.filled_at.tzinfo else row.filled_at
                )
                day = filled_et.date()
                sign = 1.0 if row.action == "SELL" else -1.0
                by_date[day]["cashflow"] += sign * row.avg_price * row.filled_qty * 100
                by_date[day]["fills"] += 1

        calendar_rows = [
            {"date": d, "cashflow": v["cashflow"], "fills": v["fills"]}
            for d, v in sorted(by_date.items(), reverse=True)
        ]

        from src.notify.formatters import format_pnl_calendar

        text = format_pnl_calendar(calendar_rows, days=30)
        await update.message.reply_text(text, parse_mode="MarkdownV2")
    except Exception:
        logger.exception("/calendar command failed")
        await update.message.reply_text(
            "Failed to fetch P&L calendar — check logs\\.", parse_mode="MarkdownV2"
        )


_AUTONOMY_ORDER = [
    AutonomyLevel.OBSERVE,
    AutonomyLevel.MANUAL,
    AutonomyLevel.WHITELIST,
    AutonomyLevel.FULL,
]


def _autonomy_status_text(level: AutonomyLevel) -> str:
    """Build the /autonomy status body: current rung + progress toward the next one."""
    from src.notify.formatters import format_mode_status

    idx = _AUTONOMY_ORDER.index(level)
    next_level = _AUTONOMY_ORDER[idx + 1] if idx + 1 < len(_AUTONOMY_ORDER) else None
    blockers = promotion_blockers(next_level) if next_level is not None else []
    fills, fill_rate, closed_once = autonomy_progress()
    return format_mode_status(
        level,
        fills=fills,
        fill_rate=fill_rate,
        closed_once=closed_once,
        blockers=blockers,
    )


async def handle_autonomy_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show or change the autonomy rung (OBSERVE < MANUAL < WHITELIST < FULL).

    With no argument: report the current rung and promotion progress toward the next one.
    With an argument (``/autonomy whitelist``): attempt to switch rungs. Promotion (moving up)
    is refused when ``promotion_blockers`` reports unmet evidence criteria — autonomy is arrived
    at, not switched on. Demotion (moving down, including a same-rung no-op) always succeeds,
    since reducing autonomy needs no evidence.
    """
    if not _is_authorized(update) or update.message is None:
        return

    args = context.args or []
    if not args:
        await update.message.reply_text(
            _autonomy_status_text(get_autonomy_level()), parse_mode="MarkdownV2"
        )
        return

    requested = args[0].strip().lower()
    try:
        target = AutonomyLevel(requested)
    except ValueError:
        valid = ", ".join(level.value for level in _AUTONOMY_ORDER)
        await update.message.reply_text(f"Unknown autonomy level {requested!r}. Valid: {valid}.")
        return

    blockers = promotion_blockers(target)
    if blockers:
        lines = "\n".join(f"- {b}" for b in blockers)
        await update.message.reply_text(
            f"Promotion to {target.value.upper()} refused — unmet criteria:\n{lines}"
        )
        return

    set_autonomy_level(target)
    logger.warning("Autonomy level changed to %s via /autonomy command", target.value)
    await update.message.reply_text(_autonomy_status_text(target), parse_mode="MarkdownV2")


async def handle_halt_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Engage the master kill switch: stop all order transmission immediately.

    Closing risk (profit-take auto-closes) still runs — only NEW positions are blocked.
    The halt is persisted, so it survives a daemon restart and must be lifted with /resume.
    """
    if not _is_authorized(update) or update.message is None:
        return
    reason = " ".join(context.args) if context.args else "manual /halt"
    try:
        set_halted(True, reason)
    except HaltNotStored as exc:
        # The reply must never say "halted" for a halt that was not stored (audit A3-F09).
        logger.critical("/halt could not be stored — %s", exc)
        await update.message.reply_text(
            "⚠️ The halt was NOT stored (the database write failed), so execution is NOT halted.\n"
            "Send /halt again; if it keeps failing, stop the trading service from the terminal."
        )
        return
    logger.warning("Kill switch ENGAGED via /halt — %s", reason)
    await update.message.reply_text(
        f"🛑 Execution HALTED — {reason}.\n"
        "No new orders will be queued or transmitted: option entries and rolls wait, and a stock "
        "buy is refused (profit-take closes, loss exits and stock sells still run). "
        "Send /resume to re-enable."
    )


async def handle_resume_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Release the master kill switch so order transmission resumes."""
    if not _is_authorized(update) or update.message is None:
        return
    if not is_halted():
        await update.message.reply_text("Execution is not halted — nothing to resume.")
        return
    prior = get_halt_reason()
    try:
        set_halted(False)
    except HaltNotStored as exc:
        logger.critical("/resume could not be stored — %s", exc)
        await update.message.reply_text(
            "⚠️ The resume was NOT stored (the database write failed): execution is still halted. "
            "Send /resume again."
        )
        return
    logger.warning("Kill switch RELEASED via /resume (was: %s)", prior or "—")
    await update.message.reply_text(
        f"✅ Execution RESUMED (was halted: {prior or 'manual'}). "
        "QUEUED orders will be processed on the next poll cycle."
    )


async def handle_hold_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/hold <id> <reason>``: answer a pending repair proposal "hold" with a typed reason (P5 (b),
    Run 2 foundations Task 19). The reason is logged on the proposal (``repair_proposals.hold_reason``)
    and it stops being re-posted as a must-answer card. A hold sells and buys nothing, and without a
    reason nothing is recorded."""
    if not _is_authorized(update) or update.message is None:
        return
    from src.storage.repair_proposals import hold

    args = list(context.args or [])
    usage = "Usage: /hold <proposal id> <your reason> (a hold needs a reason; it sells nothing)"
    try:
        proposal_id = int(args[0].lstrip("#")) if args else None
    except ValueError:
        proposal_id = None
    reason = " ".join(args[1:]).strip()
    if proposal_id is None or not reason:
        await update.message.reply_text(usage)
        return
    done = await asyncio.to_thread(hold, proposal_id, by="telegram", reason=reason)
    if not done:
        await update.message.reply_text(
            f"Proposal {proposal_id} is not pending (already answered, or no such id): nothing recorded."
        )
        return
    logger.warning("Repair proposal %s held via /hold: %s", proposal_id, reason)
    await update.message.reply_text(f"Held proposal {proposal_id}. Reason logged: {reason}")


_DISC_SYMBOL = re.compile(r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")


async def _discretionary_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE, side: str
) -> None:
    """``/buy SYMBOL QTY`` and ``/sell SYMBOL QTY``: the operator's own share order (Run 2
    foundations Task 22; Mastermind §6A P4 b-c). It opens an intent and posts a card with the
    envelope before and after; nothing is sent until a Send tap (or, over the budget, a typed
    ``/buyreason``). The order, when sent, is the stock order path's, gated twice."""
    if not _is_authorized(update) or update.message is None:
        return
    args = list(context.args or [])
    usage = f"Usage: /{side.lower()} SYMBOL QTY (QTY a whole number of shares)"
    try:
        qty = int(args[1]) if len(args) == 2 else 0
    except ValueError:
        qty = 0
    if len(args) != 2 or not _DISC_SYMBOL.match(args[0].lstrip("$")) or qty < 1:
        await update.message.reply_text(usage)
        return
    from src.execution import discretionary_orders as do
    from src.notify.sender import discretionary_card

    ib: IB | None = context.bot_data.get("ib_exec")
    prepared = await do.request(ib, side, args[0].lstrip("$").upper(), qty, "telegram")
    text, markup = discretionary_card(prepared)
    await update.message.reply_text(text, reply_markup=markup)


async def handle_buy_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/buy SYMBOL QTY``: see ``_discretionary_command``."""
    await _discretionary_command(update, context, "BUY")


async def handle_sell_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/sell SYMBOL QTY``: see ``_discretionary_command``."""
    await _discretionary_command(update, context, "SELL")


def _spawn_discretionary_send(
    ib: IB | None,
    intent_id: int,
    reason: str | None,
    reply: Callable[[str], Awaitable[Any]],
) -> None:
    """The send as its own task (a stock order waits up to the fill timeout; the bot keeps serving),
    as ``_handle_repair_button`` does."""
    from src.execution import discretionary_orders as do

    async def _send() -> None:
        line = await do.send(ib, intent_id, reason=reason)
        try:
            await reply(f"Manual order {intent_id}: {line}")
        except Exception:
            logger.warning(
                "discretionary %s: the reply was not delivered", intent_id, exc_info=True
            )

    task = asyncio.create_task(_send())
    _DISC_TASKS.add(task)
    task.add_done_callback(_DISC_TASKS.discard)


_DISC_TASKS: set[asyncio.Task[None]] = set()


async def handle_buyreason_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """``/buyreason ID REASON``: send a ``/buy`` that is over the discretionary budget, with a typed
    reason (at least 10 characters; R-E2). The reason is logged on the intent and in the order's
    snapshot. The envelope stays hard: the send-time gate still refuses a buy that breaches it."""
    if not _is_authorized(update) or update.message is None:
        return
    from src.execution import discretionary_orders as do

    args = list(context.args or [])
    usage = "Usage: /buyreason <intent id> <your reason> (at least 10 characters)"
    try:
        intent_id = int(args[0].lstrip("#")) if args else None
    except ValueError:
        intent_id = None
    reason = " ".join(args[1:]).strip()
    if intent_id is None:
        await update.message.reply_text(usage)
        return
    if len(reason) < do.MIN_REASON_CHARS:
        await update.message.reply_text(
            f"A reason needs at least {do.MIN_REASON_CHARS} characters. {usage}"
        )
        return
    await update.message.reply_text(f"Sending intent {intent_id} with your reason.")
    _spawn_discretionary_send(
        context.bot_data.get("ib_exec"), intent_id, reason, update.message.reply_text
    )


async def _handle_discretionary_button(
    query: Any, context: ContextTypes.DEFAULT_TYPE, data: str
) -> None:
    """``disc:<id>:send|cancel``: the tap on an operator order card. Send claims the intent
    atomically (a second tap, or an expired intent, sends nothing) and hands it to the stock order
    path; an over-budget intent needs ``/buyreason`` instead."""
    from src.execution import discretionary_orders as do

    parts = data.split(":")
    if len(parts) != 3 or parts[2] not in ("send", "cancel"):
        logger.warning("Unexpected discretionary callback_data: %r", data)
        return
    try:
        intent_id = int(parts[1])
    except ValueError:
        logger.warning("Non-integer intent id in callback_data: %r", data)
        return
    if parts[2] == "cancel":
        done = await asyncio.to_thread(do.cancel, intent_id)
        await query.edit_message_text(
            f"Cancelled intent {intent_id}: nothing was sent."
            if done
            else f"Intent {intent_id} is no longer pending: nothing was sent."
        )
        return
    from src.storage.discretionary import expire_stale, load_intent

    await asyncio.to_thread(expire_stale, datetime.now(UTC))
    intent = await asyncio.to_thread(load_intent, intent_id)
    if intent is not None and intent.status == "pending" and do.needs_reason(intent, None):
        if query.message is not None:
            await query.message.reply_text(
                f"Over the budget: reply /buyreason {intent_id} <reason> "
                f"(at least {do.MIN_REASON_CHARS} characters). Nothing was sent."
            )
        return
    _spawn_discretionary_send(
        context.bot_data.get("ib_exec"), intent_id, None, query.edit_message_text
    )


async def handle_regime_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show the market regime and its limits, or suspend / resume them.

    /regime       — SPY and QQQ regimes, what each means for new CSPs, and whether the limits
                    are active (the state is refreshed first, so the reply is current)
    /regime off   — suspend every regime limit for the rest of this trading day; the next
                    trading day's base is back under the limits
    /regime on    — resume them now

    The regime only ever limits NEW cash-secured puts: closes, rolls, profit-takes and loss
    exits are never touched by it, suspended or not.
    """
    if not _is_authorized(update) or update.message is None:
        return
    arg = (context.args[0].lower() if context.args else "").strip()
    today = today_et()

    if arg == "off":
        suspend_regime(today)
        resumes = next_session(today)
        logger.warning("Regime limits SUSPENDED for %s via /regime off", today)
        await update.message.reply_text(
            f"Regime limits suspended for today ({today.isoformat()}). They apply again from the "
            f"next trading day's base ({resumes.isoformat()}), or sooner with /regime on. "
            "Closes, rolls, profit-takes and loss exits are never limited by the regime, and the "
            "leveraged-ETF size limit is not a regime limit, so it stays on."
        )
        return
    if arg == "on":
        resume_regime()
        logger.warning("Regime limits RESUMED via /regime on")
        await update.message.reply_text("Regime limits resumed.")
        return
    if arg:
        await update.message.reply_text("Usage: /regime, /regime off or /regime on")
        return

    state = await asyncio.to_thread(refresh_regime_cached, datetime.now(UTC))
    if state is None:
        await update.message.reply_text(
            "No regime state yet: the first scan (or a refresh once market data is available) "
            "computes it."
        )
        return
    suspended = regime_suspended(today)
    await update.message.reply_text(
        format_regime_status(
            state,
            get_regime_cfg(),
            suspended=suspended,
            resumes_on=next_session(today) if suspended else None,
        )
    )


async def handle_campaigns_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show wheel-strategy campaigns: P&L threads linking all option legs per symbol (C6).

    Usage:
      /campaigns        — last 20 campaigns (open + closed)
      /campaigns open   — only open campaigns
    """
    if not _is_authorized(update) or update.message is None:
        return

    args = context.args or []
    open_only = bool(args) and args[0].lower() == "open"

    try:
        from src.storage.campaigns import load_campaigns

        campaigns = load_campaigns(limit=20, open_only=open_only)
        from src.notify.formatters import format_campaigns

        text = format_campaigns(campaigns)
        await update.message.reply_text(text, parse_mode="MarkdownV2")
    except Exception:
        logger.exception("/campaigns command failed")
        await update.message.reply_text(
            "Failed to fetch campaigns — check logs\\.", parse_mode="MarkdownV2"
        )


async def handle_expire_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Expire all pending approvals (clears the approval queue without acting on them).

    Reuses ``expire_stale_approvals`` (R6) — the same helper ``_order_poll_loop`` calls every
    cycle — instead of re-implementing the pending-to-expired flip here, passing ``force=True``
    so it keeps this command's documented contract: every pending card is cleared, not just the
    ones already past their TTL (that narrower sweep is the poll loop's job, run unattended
    every cycle). ``force=True`` still stamps ``decided_at`` with the real current time, never a
    fabricated future one, so the web /pnl approvals view never sees a corrupted timestamp.
    """
    if not _is_authorized(update) or update.message is None:
        return

    try:
        count = expire_stale_approvals(force=True)

        if count == 0:
            await update.message.reply_text(
                "No pending approvals to expire\\.", parse_mode="MarkdownV2"
            )
        else:
            s = "s" if count != 1 else ""
            await update.message.reply_text(
                f"✅ Expired *{count}* pending approval{s}\\.",
                parse_mode="MarkdownV2",
            )
        logger.info("Manual /expire: cleared %d pending approval(s)", count)
    except Exception:
        logger.exception("/expire command failed")
        await update.message.reply_text(
            "Failed to expire approvals — check logs\\.", parse_mode="MarkdownV2"
        )


# ---------------------------------------------------------------------------
# Background order poll loop
# ---------------------------------------------------------------------------


async def _order_poll_loop(ib: IB, bot: object, chat_id: str, interval: int) -> None:
    """Background task: process QUEUED orders on a fixed interval.

    Sweeps stale `pending` approval cards (R6, `expire_stale_approvals`) at the top of every
    cycle before processing queued orders — the sweep is a single cheap UPDATE, independent of
    `ib`, so it still runs a card past its TTL to `expired` even on a cycle where the exec
    connection is unhealthy.
    """
    while True:
        try:
            expire_stale_approvals()
            await process_queued_orders(ib, bot, chat_id)  # type: ignore[arg-type]
        except Exception:
            logger.exception("Error in order poll loop")
        await asyncio.sleep(interval)


async def _command_drain_loop(ib: IB | None, bot: object, chat_id: str, interval: int) -> None:
    """Background task: drain pending app_commands on a fixed interval.

    Created alongside ``poll_task`` in ``_run_service``. The drain runs even when
    ``ib is None`` so broker-free commands (reject, halt, resume, set_autonomy,
    universe edits) still apply with TWS down. See ``command_drain.py`` and M1
    Task 1.5.
    """
    while True:
        try:
            await drain_once(ib, bot, chat_id)
        except Exception:
            logger.exception("Error in command drain loop")
        await asyncio.sleep(interval)


# ---------------------------------------------------------------------------
# Intraday loop helpers
# ---------------------------------------------------------------------------


# A scan the consecutive-timeout breaker aborts this many cycles running means the Gateway has
# stopped answering, which only a restart clears.
_ABORTS_BEFORE_RESTART = 2
_OPEN_ORDERS_TIMEOUT_SECONDS = 10.0
_STALL_CAP_ADVICE = (
    "it keeps stalling. Check the Gateway window and the IBKR login, then run ./ibkr restart."
)

# S9 — throttle the operator-facing overrun warning so a persistently overrunning scan doesn't
# spam Telegram every cycle; the per-session counters (surfaced in /status) carry the full tally.
_OVERRUN_WARN_INTERVAL = timedelta(minutes=30)


async def _note_intraday_skip(bot_data: dict, bot: object, chat_id: str, reason: str) -> None:
    """Record an intraday-cycle skip (overrun / lease contention) and warn the operator (S9).

    Increments the per-session ``intraday_scans_skipped`` counter (shown in /status so intended
    ~26 vs actual scan count is visible) and sends a throttled Telegram warning — at most once per
    ``_OVERRUN_WARN_INTERVAL`` regardless of how many cycles in a row are lost.
    """
    bot_data["intraday_scans_skipped"] = bot_data.get("intraday_scans_skipped", 0) + 1
    skipped = bot_data["intraday_scans_skipped"]
    logger.warning(
        "Intraday loop: cycle skipped — %s (total skipped this session=%d)", reason, skipped
    )

    now = datetime.now(UTC)
    last = bot_data.get("_overrun_warn_at")
    if last is not None and (now - last) < _OVERRUN_WARN_INTERVAL:
        return
    bot_data["_overrun_warn_at"] = now
    try:
        cfg_s = get_config().secrets
        await bot.send_message(  # type: ignore[attr-defined]
            chat_id=chat_id,
            message_thread_id=thread_id(cfg_s.telegram_thread_scan),
            text=(
                f"⚠️ Intraday scan cycle skipped: {reason}. "
                f"{skipped} cycle(s) skipped this session — scans are running less often than "
                f"the {get_config().scheduler.intraday_loop_minutes}-min schedule intends. "
                f"See /status."
            ),
        )
    except Exception:
        logger.exception("Intraday loop: failed to send overrun warning")


async def _warn_unfetched(bot_data: dict, bot: object, chat_id: str, summary: str) -> None:
    """Warn that most of a cycle's chains were not fetched, at most once per
    ``_OVERRUN_WARN_INTERVAL``. Never raises."""
    logger.warning("Intraday loop: %s", summary)
    now = datetime.now(UTC)
    last = bot_data.get("_unfetched_warn_at")
    if last is not None and (now - last) < _OVERRUN_WARN_INTERVAL:
        return
    bot_data["_unfetched_warn_at"] = now
    try:
        await bot.send_message(  # type: ignore[attr-defined]
            chat_id=chat_id,
            message_thread_id=thread_id(get_config().secrets.telegram_thread_scan),
            text=(
                f"⚠️ {summary} this cycle. Timed-out and errored ones are retried next cycle, "
                "a few times a day. If this repeats, check ./ibkr logs approval."
            ),
        )
    except Exception:
        logger.exception("Intraday loop: failed to send the not-fetched warning")


def _make_editor(bot: object, chat_id: str, message_id: int) -> Callable[[str], Awaitable[None]]:
    """Build a ``dashboard_callback``/``progress_callback`` that edits one Telegram message
    in place. Shared by the manual ``/scan`` command and the intraday loop's live progress
    message (2026-08-28) — same "message is not modified"-tolerant edit, same signature
    ``run_scan`` expects.
    """

    async def _edit(text: str) -> None:
        try:
            await bot.edit_message_text(  # type: ignore[attr-defined]
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                parse_mode="MarkdownV2",
            )
        except Exception:
            # "message is not modified" and transient edit errors are non-fatal.
            pass

    return _edit


async def _notify_scan_blocked(
    bot: object,
    chat_id: str,
    reason: str,
    detail: str,
    *,
    retry_symbols: list[str] | None = None,
    recovery_note: str | None = None,
) -> None:
    """Tell the operator a scan cycle was *blocked* (not merely skipped) and exactly why.

    Unlike ``_note_intraday_skip`` (throttled overrun/contention nuisance warnings), a block is
    rare and actionable — the data socket is half-dead — so it is sent every time. Failures to
    send are swallowed: a Telegram outage must not crash the loop.

    ``retry_symbols`` (2026-08-28) names whatever a mid-scan ``aborted_unhealthy`` abort never
    reached — the caller queues these as next cycle's forced-include set (see
    ``ScanResult.unreached_symbols`` / ``must_include_symbols``), so the operator sees not just
    that a run was cut short but exactly which names will be retried and when. Omitted for the
    pre-scan health-probe block, which has no partial run to report on.

    ``recovery_note`` (2026-10-02) replaces the default "forcing a reconnect" line with what
    was actually done instead — the outcome of an automatic Gateway restart on an Error 10197
    block (``_restart_gateway``). Plain text; escaped here.
    """
    logger.error("Intraday loop: scan BLOCKED — %s | %s", reason, detail)
    retry_line = ""
    if retry_symbols:
        retry_line = (
            f"\n\n📋 {len(retry_symbols)} symbol\\(s\\) not reached — queued for the next "
            f"cycle: {_md_escape(', '.join(retry_symbols))}\\."
        )
    text = (
        f"\U0001f6d1 *Scan blocked* · {now_et_hhmm()}\n\n"
        f"*{_md_escape(reason)}*\n{detail}\n\n"
        + (
            _md_escape(recovery_note)
            if recovery_note
            else "Forcing a reconnect; the next 15\\-min cycle should recover\\."
        )
        + retry_line
    )
    cfg_s = get_config().secrets
    thread = thread_id(cfg_s.telegram_thread_scan)
    try:
        await bot.send_message(  # type: ignore[attr-defined]
            chat_id=chat_id, message_thread_id=thread, text=text, parse_mode="MarkdownV2"
        )
    except Exception:
        logger.warning(
            "scan-blocked notice: MarkdownV2 send failed — retrying as plain text",
            exc_info=True,
        )
        try:
            await bot.send_message(  # type: ignore[attr-defined]
                chat_id=chat_id, message_thread_id=thread, text=text.replace("\\", "")
            )
        except Exception:
            logger.exception("Intraday loop: failed to send scan-blocked notice")


async def _restart_gateway(bot_data: dict, *, cap_advice: str | None = None) -> tuple[str, bool]:
    """Restart the IBC-managed Gateway: after an Error 10197 block, or when it has stopped
    answering (``_recover_from_stalled_scan``). Both share one daily cap and cooldown.

    Returns ``(operator message, whether a restart was actually attempted)``.

    A Gateway stuck on 10197 does not regain the live-data entitlement when the competing
    session logs out — only a fresh login clears it, which a scan-socket reconnect never
    triggers (2026-10-02: blocked ~16h). ``GatewayRestarter`` (``src/ops/gateway_control.py``)
    is rate-limited by ``gateway_recovery`` and refuses unless the ``com.ibkr.gateway``
    launchd agent is loaded; one instance lives in ``bot_data`` so its cooldown/daily-cap
    state spans cycles. Runs in a thread — a restart blocks for up to ~2 min. Never raises.
    """
    from src.ops.gateway_control import GatewayRestarter

    try:
        restarter = bot_data.get("gateway_restarter")
        if restarter is None:
            cfg = get_config()
            restarter = GatewayRestarter(cfg.gateway_recovery, port=cfg.ibkr_port)
            bot_data["gateway_restarter"] = restarter
        outcome = await asyncio.to_thread(restarter.restart, cap_advice=cap_advice)
        return outcome.message, outcome.attempted
    except Exception:
        logger.exception("Intraday loop: automatic Gateway restart failed")
        return (
            "Automatic Gateway restart failed unexpectedly (see logs/system-approval.log).",
            False,
        )


async def _working_order_count(ib_scan: IB) -> int | None:
    """Orders that may be working at the broker, or None when that cannot be told."""
    try:
        from src.hedge.store import working_orders as hedge_working_orders
        from src.storage.orders import count_orders_at_broker

        known = count_orders_at_broker() + len(hedge_working_orders())
    except Exception:
        logger.exception("Stalled scan: could not read the working orders")
        return None
    try:  # the broker lists every client's orders, the spreads service's too
        trades = await asyncio.wait_for(
            ib_scan.reqAllOpenOrdersAsync(), _OPEN_ORDERS_TIMEOUT_SECONDS
        )
        known = max(known, sum(1 for t in trades if not t.isDone()))
    except Exception:
        logger.warning("Stalled scan: the broker did not list open orders", exc_info=True)
    return known


async def _recover_from_stalled_scan(ib_scan: IB, bot_data: dict) -> tuple[str | None, bool]:
    """What to do about a scan the timeout breaker aborted: ``(operator note, restart
    attempted)``.

    A Gateway that stops answering is not cleared by a socket reconnect (2026-12-24: lookups
    hung for hours while every data farm reported OK; only a restart helped). The first aborted
    scan returns ``(None, False)``, so the caller reconnects as before. The second in a row
    restarts the Gateway, unless an order may be working or that cannot be checked.
    """
    streak = bot_data.get("scan_abort_streak", 0) + 1
    bot_data["scan_abort_streak"] = streak
    if streak < _ABORTS_BEFORE_RESTART:
        return None, False
    working = await _working_order_count(ib_scan)
    if working is None:
        return (
            "Not restarting IB Gateway: could not check for working orders. Run ./ibkr restart.",
            False,
        )
    if working:
        return (
            f"Not restarting IB Gateway: {working} order(s) still working. Once they are done, "
            "run ./ibkr restart.",
            False,
        )
    note, attempted = await _restart_gateway(bot_data, cap_advice=_STALL_CAP_ADVICE)
    if attempted:
        bot_data["scan_abort_streak"] = 0
    return note, attempted


async def _force_scan_reconnect(ib_scan: IB) -> None:
    """Drop the half-dead scan socket so AutoReconnect rebuilds it.

    On a half-dead socket ``isConnected()`` stays True and ``disconnectedEvent`` never fires on
    its own, so AutoReconnect never triggers. An explicit ``disconnect()`` fires that event,
    which AutoReconnect picks up and reconnects with backoff. Best-effort: never raises.
    """
    try:
        logger.warning("Intraday loop: forcing scan-socket disconnect to trigger reconnect")
        ib_scan.disconnect()
    except Exception:
        logger.exception("Intraday loop: forced disconnect failed")


async def _run_intraday_scan(
    ib_scan: IB,
    bot: object,
    chat_id: str,
    bot_data: dict,
    *,
    force_full_sweep: bool = False,
    include_buy_list: bool = True,
) -> None:
    """Run one intraday scan and handle its outcome, off the scheduling loop's own task.

    Spawned via ``asyncio.create_task`` from ``_intraday_scan_loop`` instead of being awaited
    inline: a full, materiality-gated-off sweep (e.g. right after a restart, before any symbol
    has a ``scan_state`` baseline — 2026-08-13 01:15 ET) can legitimately run past the 15-min
    mark on a perfectly healthy connection. Because the loop used to ``await`` this call
    directly, it could not return to its own ``while True`` top to hit the *next* aligned mark
    until this one finished — later cycles (profit-takes, loss-exits, the health probe, skip
    notifications) were silently never attempted, with no log line and no operator-visible
    signal. Running the scan as its own task lets the loop keep hitting every 15-min mark
    regardless of how long a previous scan is still taking; ``bot_data["scan_running"]`` (set by
    the caller before spawning this) is the same lease manual ``/scan`` already checks, so the
    two still can't run concurrently — a still-running scan just makes the *next* aligned mark
    log/notify a skip and try again 15 minutes later, instead of vanishing silently.

    Two more behaviors live here (2026-08-28):

    * **Live progress.** A dashboard message (the same progress-bar-plus-current-symbol
      renderer ``/scan`` already uses) is sent before the scan runs and edited in place as it
      progresses, so the operator can see it's working rather than staring at silence until
      results (or a block) arrive.
    * **Retry queue.** ``bot_data["pending_retry_symbols"]`` carries forward whatever the
      *previous* cycle's ``aborted_unhealthy`` run never reached (``ScanResult.
      unreached_symbols``) and is passed as this cycle's ``must_include_symbols`` — forcing
      just those symbols through the materiality gate regardless of movement, since everything
      else this cycle fetched is already fresh in ``scan_state``. The set is fully replaced
      (not merged) from this cycle's own ``result.unreached_symbols`` afterward: symbols that
      got through drop out, any newly-missed ones take their place. A ``lease_skipped`` cycle
      produced no real result and leaves the queue untouched rather than clearing it. The queue
      is persisted in ``system_settings`` (``_RETRY_QUEUE_KEY``, 2026-10-10) and re-loaded when
      ``bot_data`` lacks it, so a restart doesn't drop it.

    ``include_buy_list`` (set by ``_intraday_scan_loop`` — 2026-08-28) forwards straight to
    ``run_scan``, gating only the buy-to-own Telegram send. On a cycle that completes cleanly
    (neither ``lease_skipped`` nor ``aborted_unhealthy``) with ``include_buy_list=True``,
    today's ET date is recorded so the loop doesn't send it again until tomorrow. A cycle that
    doesn't complete leaves the date untouched, so the gate retries at the next cycle instead
    of silently losing the day.
    """
    dash_msg_id: int | None = None
    try:
        cfg_s = get_config().secrets
        dash_msg = await bot.send_message(  # type: ignore[attr-defined]
            chat_id=chat_id,
            message_thread_id=thread_id(cfg_s.telegram_thread_scan),
            text="🔍 *Scanning…* 0%\n▱▱▱▱▱▱▱▱▱▱\n\n⚙️ Starting scan…",
            parse_mode="MarkdownV2",
        )
        dash_msg_id = dash_msg.message_id
    except Exception:
        logger.exception("Intraday loop: failed to send scan progress message")
    dashboard_cb = _make_editor(bot, chat_id, dash_msg_id) if dash_msg_id is not None else None

    try:
        from src.orchestrator.scan import run_scan

        pending_retry = _load_retry_queue(bot_data)
        result = await run_scan(
            ib_scan,
            bot,
            chat_id,
            dashboard_callback=dashboard_cb,
            intraday=True,
            force_full_sweep=force_full_sweep,
            must_include_symbols=pending_retry,
            include_buy_list=include_buy_list,
        )
        if result.lease_skipped:
            # S9: another process (e.g. a concurrent /scan) held the scan lease — skipped.
            await _note_intraday_skip(
                bot_data, bot, chat_id, "another process holds the scan lease"
            )
        else:
            _save_retry_queue(bot_data, set(result.unreached_symbols) | set(result.retry_symbols))
            if result.aborted_unhealthy:
                # Circuit breaker fired mid-sweep: the socket went half-dead after the
                # pre-scan probe passed. Notify and force a reconnect (same recovery path).
                # The mid-scan case has no single observable error code (three symbols in a
                # row timed out; the cause can be 1100, 10197, or a wedged socket), so the
                # message names the symptom precisely and points at the log for the specific
                # codes this run saw — unlike the pre-scan block, which diagnoses the code.
                threshold = get_config().market_data.max_consecutive_chain_timeouts
                note, restarted = await _recover_from_stalled_scan(ib_scan, bot_data)
                await _notify_scan_blocked(
                    bot,
                    chat_id,
                    "IBKR stopped answering mid-scan",
                    f"{threshold} option\\-chain fetches timed out back\\-to\\-back, so the "
                    f"run was aborted instead of grinding the rest of the universe\\. A second "
                    f"such cycle in a row restarts IB Gateway\\. If it keeps repeating, check "
                    f"logs/system\\-approval\\.log for Error 10197 \\(competing live session\\) "
                    f"or Error 1100 \\(Gateway lost its link to IBKR\\)\\.",
                    retry_symbols=result.unreached_symbols,
                    recovery_note=note,
                )
                if not restarted:
                    # A Gateway restart already dropped every socket; AutoReconnect is on it.
                    await _force_scan_reconnect(ib_scan)
                await _note_intraday_skip(
                    bot_data,
                    bot,
                    chat_id,
                    "circuit breaker aborted scan (data farm not responding)",
                )
            else:
                bot_data["scan_abort_streak"] = 0
                bot_data["intraday_scans_run"] = bot_data.get("intraday_scans_run", 0) + 1
                if include_buy_list:
                    set_setting(_BUY_LIST_SENT_DATE_KEY, datetime.now(_ET).date().isoformat())
                logger.info(
                    "Intraday scan complete — CC=%d CSP=%d buy=%d autonomy=%s",
                    len(result.cc_candidates),
                    len(result.csp_candidates),
                    len(result.buy_candidates),
                    get_autonomy_level().value,
                )
                fetched = result.provenance.chain_ibkr
                failed = result.provenance.chain_failed
                summary = unfetched_summary(fetched, failed)
                if summary:
                    await _warn_unfetched(bot_data, bot, chat_id, summary)
                # Watchdog heartbeat (Task 5 consumes this): a completed intraday scan cycle,
                # distinct from MONITOR_HEARTBEAT_KEY (the always-on position monitor's
                # heartbeat) — this one only advances when a scan actually finishes. A cycle
                # that tried to fetch and got nothing at all did not: the watchdog must see it.
                if fetched or not failed:
                    set_setting(SCAN_COMPLETED_KEY, datetime.now(UTC).isoformat())
    except Exception:
        logger.exception("Intraday loop: scan failed")
    finally:
        bot_data["scan_running"] = False

    # Update thread-58 notifications for any SUBMITTED (pending-fill) orders with the
    # latest underlying and option mid prices from this scan cycle.
    if ib_scan.isConnected():
        try:
            await _update_pending_order_notifications(ib_scan)
        except Exception:
            logger.exception("Intraday loop: pending order price update failed")


def _intraday_step_timeout_s() -> float:
    """``scheduler.intraday_step_timeout_minutes`` in seconds: the ceiling on one intraday step."""
    return get_config().scheduler.intraday_step_timeout_minutes * 60.0


async def _step_alert(bot: Any, chat_id: str, text: str) -> None:
    """One plain message to the scan thread about a step; a failed send never breaks the cycle."""
    try:
        await bot.send_message(
            chat_id=chat_id,
            message_thread_id=thread_id(get_config().secrets.telegram_thread_scan),
            text=text,
        )
    except Exception:
        logger.exception("Intraday loop: failed to send the step alert")


async def _overdue_alert(name: str, timeout_s: float, bot: Any, chat_id: str) -> None:
    """Sleep out *timeout_s*, then post one "overdue" line: the step is still running."""
    await asyncio.sleep(timeout_s)
    logger.warning(
        "Intraday loop: step %r still running after %.0fs (not cancelled)", name, timeout_s
    )
    await _step_alert(
        bot,
        chat_id,
        f"\u23f1 Intraday step overdue \u00b7 {name} has run more than {timeout_s / 60:g} min and "
        "is still working. It is not cancelled (it may have an order in flight), so this cycle "
        "waits for it. If it never finishes, restart the service (./ibkr restart).",
    )


async def _run_step(
    name: str,
    coro: Awaitable[Any],
    *,
    cancellable: bool,
    timeout_s: float,
    bot: Any,
    chat_id: str,
) -> bool:
    """Run one step of the intraday cycle with a ceiling (audit 2026-12-15 O4-F05, ruling R-5).

    One hung IBKR await in a step the cycle awaits inline parked the whole loop for 2.5 trading
    hours. A **read-only** step (*cancellable*: hedge quote capture, fill reconciliation, the
    position audit, the data-farm probe) still running at *timeout_s* is cancelled, one alert is
    posted and ``False`` is returned, so the cycle goes on to its next step. Any other step (it
    may have called ``placeOrder``) is never cancelled mid-flight: a timer posts one "overdue"
    alert at *timeout_s* and the step is awaited to its end. Returns ``True`` when the step ran to
    its end. The step's own exceptions propagate to the caller's per-step handler, unchanged.
    """
    if not cancellable:
        timer = asyncio.create_task(_overdue_alert(name, timeout_s, bot, chat_id))
        try:
            await coro
        finally:
            # Not awaited: a cancel aimed at the loop while it waited here would be swallowed.
            timer.cancel()
        return True
    try:
        async with asyncio.timeout(timeout_s) as scope:
            await coro
        return True
    except TimeoutError:
        if not scope.expired():
            raise  # the step's own TimeoutError, not our ceiling
        logger.warning("Intraday loop: step %r cancelled after %.0fs", name, timeout_s)
        await _step_alert(
            bot,
            chat_id,
            f"\u23f1 Intraday step cancelled \u00b7 {name} ran past {timeout_s / 60:g} min and was "
            "cancelled (it only reads). The rest of the cycle continues.",
        )
        return False


async def _reconcile_fills(ib_exec: IB, bot: Any, chat_id: str) -> None:
    """The cycle's two reconciliation passes as one cancellable step (see ``_run_step``)."""
    await reconcile_orphan_fills(ib_exec, bot, chat_id)
    await reconcile_external_closes(ib_exec, bot, chat_id)


async def _probe_into(box: list[Any], ib_scan: IB) -> None:
    """Run the pre-scan data-farm probe and leave its answer in *box* (see ``_run_step``)."""
    from src.ibkr.market_data import probe_market_data_health

    box.append(await probe_market_data_health(ib_scan))


async def _intraday_scan_loop(
    app: Application,
    ib_scan: IB,
    ib_exec: IB | None,
    chat_id: str,
) -> None:
    """Background task: every intraday_loop_minutes during RTH, check profit takes + scan.

    Cycles are aligned to ET clock marks (e.g. 9:30, 9:45, 10:00, ... for the default
    15-min interval) rather than process-start-relative, so the schedule is predictable
    and consistent across restarts.
    """
    cfg = get_config()
    interval_minutes = cfg.scheduler.intraday_loop_minutes
    bot = app.bot
    bot_data = app.bot_data

    while True:
        await asyncio.sleep(seconds_until_next_aligned_mark(interval_minutes))

        # Catch-all around the whole cycle: a single bad cycle (config typo, transient
        # IBKR error, etc.) must never propagate out of `while True` and silently kill
        # the task — that would stop profit-takes and scans with no alert (SYSTEM_REVIEW F3).
        try:
            if not is_rth():
                logger.debug("Intraday loop: outside RTH or market holiday — skipping")
                continue

            logger.info("Intraday loop: RTH cycle starting")
            step_s = _intraday_step_timeout_s()
            # A halted cycle says so instead of promising a scan the halt check below skips
            # (2026-10-12: a breaker halt hid behind 25 "Scan started" posts for a session).
            if is_halted():
                cycle_text = (
                    f"⏸ Scan skipped · {now_et_hhmm()} — execution halted: "
                    f"{get_halt_reason() or 'no reason recorded'}. Profit-take and loss exits "
                    "still run; send /resume to re-enable new entries."
                )
            else:
                cycle_text = f"\U0001f504 Scan started · {now_et_hhmm()}"
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=thread_id(cfg.secrets.telegram_thread_scan),
                    text=cycle_text,
                )
            except Exception:
                logger.exception("Intraday loop: failed to send scan-started message")

            # 1. Profit-take check (uses ib_scan for quotes, ib_exec for auto-closes)
            if ib_scan.isConnected():
                try:
                    await _run_step(
                        "profit-take check",
                        _check_profit_takes(ib_scan, ib_exec, bot, chat_id),
                        cancellable=False,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: profit-take check failed")

            # 1a. Loss-exit check (closes shorts that reach max_loss_multiple x entry credit)
            if ib_scan.isConnected():
                try:
                    await _run_step(
                        "loss-exit check",
                        _check_loss_exits(ib_scan, ib_exec, bot, chat_id),
                        cancellable=False,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: loss-exit check failed")

            # 1a-. The daily-loss and drawdown legs (audit A4-F06): evaluated every cycle, so a breach
            #     on a day with nothing queued still halts and alerts. Skipped while already halted
            #     (nothing left to trip); a failed read is logged and the cycle goes on.
            if ib_scan.isConnected() and not is_halted():
                try:
                    # Not cancelled: it can set the kill switch (alert only).
                    await _run_step(
                        "breaker check",
                        run_breaker_check(ib_scan, bot, chat_id),
                        cancellable=False,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: breaker check failed")

            # 1a0. Claude's rungs (Mastermind B1 Task 24): a breaker halt or the slow breaker demotes
            #     every risk-changing lever to R0; the halt state is read as the breakers left it.
            await _demote_rungs_on_breaker()

            # 1a'. Capital release (value book revision 4): close CSPs at breakeven or better
            #     to fund an approved value buy, gated by the Rules Engine. Off unless the value
            #     book is enabled; idle while halted.
            if ib_scan.isConnected():
                try:
                    from src.execution.capital_release import run_capital_release

                    await _run_step(
                        "capital release",
                        run_capital_release(ib_scan, ib_exec, bot, chat_id),
                        cancellable=False,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: capital release failed")

            # 1a''''. The bridge hedge (risk-envelope Task 36): Python-run, paper only (it idles in
            #     live), on its own clientId 32, connected for this one cycle and disconnected
            #     (P9). Every order passes risk_engine.validate_hedge at decision and send time.
            try:
                from src.hedge.manager import run_hedge_cycle

                await _run_step(
                    "hedge cycle",
                    run_hedge_cycle(scan_running=bool(bot_data.get("scan_running"))),
                    cancellable=False,
                    timeout_s=step_s,
                    bot=bot,
                    chat_id=chat_id,
                )
            except Exception:
                logger.exception("Intraday loop: hedge cycle failed")

            # 1a''''' HP. Claude's paper put budget (Mastermind B2, spec §10.7): Python sends a letter
            #     of its own menu at a fixed unit, paper only, only while the P7 gate is open, gated by
            #     risk_engine.validate_hedge at decision and send time, on clientId 32.
            try:
                from src.hedge.hp import run_hp_cycle

                await _run_step(
                    "HP cycle",
                    run_hp_cycle(scan_running=bool(bot_data.get("scan_running"))),
                    cancellable=False,
                    timeout_s=step_s,
                    bot=bot,
                    chat_id=chat_id,
                )
            except Exception:
                logger.exception("Intraday loop: HP cycle failed")

            # 1a'''''. Mastermind triggers (B2, spec §9.1): regime change, breaker, index shock, a held
            #     name's 2-ATR move, recorded for the one-shot amendment the launcher spawns. Nothing
            #     on the order path waits for it.
            try:
                from src.storage.mastermind_triggers import detect

                await _run_step(
                    "Mastermind triggers",
                    asyncio.to_thread(detect, datetime.now(UTC)),
                    cancellable=False,
                    timeout_s=step_s,
                    bot=bot,
                    chat_id=chat_id,
                )
            except Exception:
                logger.exception("Intraday loop: Mastermind triggers failed")

            # 1a'''. LES share buys and trend-break sells (risk-envelope Task 32a): after 10:00 ET,
            #     behind the leveraged_entry switch (record: written to sizing_actions, nothing
            #     sent; on, paper only: gated twice and sent on the exec connection).
            if ib_exec is not None and ib_exec.isConnected():
                try:
                    from src.execution.les import run_les_cycle

                    await _run_step(
                        "LES cycle",
                        run_les_cycle(ib_exec),
                        cancellable=False,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: LES cycle failed")

            # 1a''. Hedge-menu quote capture (risk-envelope Task 16): XND and QQQ legs quoted twice
            #     a session at the fixed hedge.capture_times_et, into hedge_quotes. Quote capture
            #     only, no order path; it takes a chain batch's lines, so it waits while a scan runs.
            if ib_scan.isConnected():
                try:
                    from src.hedge.capture import run_due_capture

                    await _run_step(
                        "hedge quote capture",
                        run_due_capture(ib_scan, scan_running=bool(bot_data.get("scan_running"))),
                        cancellable=True,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: hedge quote capture failed")

            # 1b. Periodic reconciliation (SYSTEM_REVIEW F7): recover entry fills missed during a
            #     mid-session reconnect, and record manual buy-to-closes done in TWS.
            if ib_exec is not None and ib_exec.isConnected():
                recon_ib: IB = ib_exec
                try:
                    await _run_step(
                        "fill reconciliation",
                        _reconcile_fills(recon_ib, bot, chat_id),
                        cancellable=True,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: periodic fill reconciliation failed")
                # 1b'. The unintended-position alarm (P8, Run 2 foundations Task 20): what the broker
                #      holds against what the books explain; an incident is sent once per ET day
                #      per contract. It reads and alerts only; it never raises.
                try:
                    from src.execution.position_audit import run_position_audit

                    await _run_step(
                        "position audit",
                        run_position_audit(recon_ib, bot, chat_id),
                        cancellable=True,
                        timeout_s=step_s,
                        bot=bot,
                        chat_id=chat_id,
                    )
                except Exception:
                    logger.exception("Intraday loop: position audit failed")

            # 2. Fresh scan — skipped while halted or after entry_cutoff (profit-takes
            #    above still run; closing risk is always allowed). (SYSTEM_REVIEW Phase 2)
            if is_halted():
                logger.info("Intraday loop: execution halted — skipping new-entry scan")
                continue

            if not is_new_entry_window(entry_cutoff=cfg.scheduler.entry_cutoff):
                logger.info(
                    "Intraday loop: past entry cutoff (%s ET) — skipping new-entry scan",
                    cfg.scheduler.entry_cutoff,
                )
                continue

            if not ib_scan.isConnected():
                logger.warning("Intraday loop: ib_scan disconnected — skipping scan")
                continue

            # Half-dead-socket guard: isConnected() above is satisfied by the TCP/exec-socket
            # handshake even when TWS has lost its IBKR data farm (Error 1100), in which case
            # every chain fetch would time out and the scan would monopolise the loop for ~2h.
            # Probe the data farm with one bounded snapshot quote first; if it's dead, notify
            # the operator with the diagnosed root cause (not just "half-dead" — the probe
            # classifies Error 1100 vs 10197 competing-session vs no-subscription vs generic,
            # since their fixes differ), force a reconnect, and skip this cycle so the loop
            # stays free. (A probe that never answers is cancelled at the step ceiling, below.)
            probe_box: list[Any] = []
            if not await _run_step(
                "data-farm health probe",
                _probe_into(probe_box, ib_scan),
                cancellable=True,
                timeout_s=step_s,
                bot=bot,
                chat_id=chat_id,
            ):
                # Read-only and past its ceiling: skip this cycle's scan (nothing is spawned) and
                # let the loop reach the next mark.
                await _note_intraday_skip(
                    bot_data, bot, chat_id, "data-farm health probe did not answer in time"
                )
                continue
            probe = probe_box[0]
            if not probe:
                code_line = (
                    f"IBKR error code\\(s\\) observed: "
                    f"{_md_escape(', '.join(str(c) for c in probe.error_codes))}\\."
                    if probe.error_codes
                    else "No IBKR error code was reported\\."
                )
                # Error 10197 (another login holds the live-data entitlement) is the one block
                # a socket reconnect can't clear — restart Gateway for a fresh login instead.
                recovery_note: str | None = None
                restarted = False
                if 10197 in probe.error_codes:
                    recovery_note, restarted = await _restart_gateway(bot_data)
                await _notify_scan_blocked(
                    bot,
                    chat_id,
                    probe.diagnosis,
                    f"Pre\\-scan health probe on {probe.probe_symbol} returned no quote within "
                    f"{probe.probe_timeout:.0f}s, though the socket still reports connected\\. "
                    f"{code_line}\n\n{_md_escape(probe.action_hint)}",
                    recovery_note=recovery_note,
                )
                if not restarted:
                    # A Gateway restart already dropped every socket; AutoReconnect is on it.
                    await _force_scan_reconnect(ib_scan)
                await _note_intraday_skip(
                    bot_data, bot, chat_id, f"data-farm health probe failed ({probe.diagnosis})"
                )
                continue

            if bot_data.get("scan_running"):
                # S9: the prior cycle's scan is still running (overran the interval) — this cycle
                # is lost. Count it and warn the operator (throttled) instead of failing silently.
                await _note_intraday_skip(
                    bot_data, bot, chat_id, "previous scan still running (overran the interval)"
                )
                continue

            # Force an unconditional full sweep on the first cycle of the ET trading day
            # (persisted in system_settings, 2026-10-10 — it was once per process start from
            # 2026-08-21). scan_state is persisted, so after a mid-session restart the normal
            # materiality gate is correct and its force_full_scan_minutes staleness timer still
            # re-fetches anything older than 120 min; forcing a sweep on every restart re-fetched
            # every chain for nothing. The day is marked only here, at the point a scan is
            # actually spawned — a cycle that `continue`s above (halted, past entry cutoff,
            # unhealthy probe, or a still-running previous scan) never reaches this line, so the
            # *next* eligible cycle forces the sweep instead. A manual `/scan` already sweeps
            # everything and marks the day too (see the `/scan` command handler).
            force_full_sweep = _full_sweep_due()
            _mark_full_sweep_done()

            # Buy-to-own is scored every cycle regardless (cheap — reuses analytics already
            # fetched for CC/CSP) but only *sent* once per ET calendar day (2026-08-28): whichever
            # cycle first completes today. `_run_intraday_scan` records today's date only after a
            # cycle that actually completes, so a cycle that errors, aborts, or loses the lease
            # leaves this `True` for the next cycle to retry rather than silently losing the day.
            include_buy_list = (
                get_setting(_BUY_LIST_SENT_DATE_KEY) != datetime.now(_ET).date().isoformat()
            )

            # Spawned rather than awaited: a legitimately slow full sweep must not block this
            # loop from returning to `asyncio.sleep` for the *next* aligned mark (see
            # `_run_intraday_scan`'s docstring — 2026-08-13). `scan_running` is set here,
            # synchronously, so the very next iteration's check above sees it immediately.
            bot_data["scan_running"] = True
            asyncio.create_task(
                _run_intraday_scan(
                    ib_scan,
                    bot,
                    chat_id,
                    bot_data,
                    force_full_sweep=force_full_sweep,
                    include_buy_list=include_buy_list,
                )
            )
        except Exception:
            logger.exception("Intraday loop: unexpected error — continuing to next cycle")


async def _fetch_pending_prices(
    ib: IB,
    candidate: TradeCandidate,
) -> tuple[float | None, float | None]:
    """Fetch (underlying_price, option_mid) for a pending/submitted order. Best-effort.

    Uses a short 5-second timeout so slow or missing quotes don't stall the loop.
    Returns (None, None) on any failure.
    """
    from typing import cast

    from ib_async import Contract, Stock

    from src.execution.executor import _safe_float, _two_sided
    from src.ibkr.contracts import build_option, qualify_one_async
    from src.ibkr.market_data import req_fresh_mkt_data

    timeout = 5.0
    loop = asyncio.get_running_loop()

    underlying_price: float | None = None
    try:
        stock = cast(Contract, Stock(candidate.underlying, "SMART", "USD"))
        ticker = req_fresh_mkt_data(
            ib, stock, genericTickList="", snapshot=False, regulatorySnapshot=False
        )
        deadline = loop.time() + timeout
        # A fresh ticker starts at NaN, not None — test the value, not the attribute.
        while _safe_float(ticker.last) is None and loop.time() < deadline:
            await asyncio.sleep(0.1)
        ib.cancelMktData(stock)
        raw = _safe_float(ticker.last)
        underlying_price = raw if raw is not None else _safe_float(ticker.close)
    except Exception:
        logger.debug("Could not fetch underlying price for %s", candidate.underlying)

    option_mid: float | None = None
    try:
        contract = build_option(
            candidate.underlying, candidate.expiry, candidate.strike, candidate.right.value
        )
        first = await qualify_one_async(ib, contract)  # bounded (audit O4-F05)
        if first is not None and getattr(first, "conId", None):
            qualified = cast(Contract, first)
            ticker = req_fresh_mkt_data(
                ib, qualified, genericTickList="", snapshot=False, regulatorySnapshot=False
            )
            deadline = loop.time() + timeout
            while not _two_sided(ticker) and loop.time() < deadline:
                await asyncio.sleep(0.1)
            ib.cancelMktData(qualified)
            if _two_sided(ticker):
                option_mid = (float(ticker.bid) + float(ticker.ask)) / 2
    except Exception:
        logger.debug(
            "Could not fetch option mid for %s %s %s",
            candidate.underlying,
            candidate.strike,
            candidate.right,
        )

    return underlying_price, option_mid


async def _update_pending_order_notifications(ib_scan: IB) -> None:
    """Edit thread-58 order notifications for any SUBMITTED orders with live price updates.

    Called after each intraday scan so pending-order messages stay current without
    the user having to check IBKR manually.  Best-effort — a single failing order
    does not abort the rest.
    """
    from src.notify.sender import send_order_notification

    with session_scope() as session:
        submitted = session.query(OrderRow).filter(OrderRow.state == OrderState.SUBMITTED).all()
        if not submitted:
            return
        orders = [(r.id, r.snapshot, r.limit_price) for r in submitted]

    for order_id, snapshot, limit_price in orders:
        if not snapshot:
            continue
        try:
            candidate = TradeCandidate.model_validate(snapshot)
            underlying_price, option_mid = await _fetch_pending_prices(ib_scan, candidate)
            await send_order_notification(
                "update",
                candidate=candidate,
                order_id=order_id,
                limit_price=limit_price,
                underlying_price=underlying_price,
                option_mid=option_mid,
            )
        except Exception:
            logger.exception(
                "Failed to update pending order notification for order_id=%s", order_id
            )


async def _market_holiday_loop(app: object, chat_id: str) -> None:
    """Background task: send a market-closed notification at 9:30 ET on NYSE full-day holidays.

    If the service starts after 9:30 ET on a holiday the notification fires immediately rather
    than waiting until the next day. Weekends are not notified — only named NYSE holidays.
    """
    from src.notify.formatters import format_market_holiday

    notified_date: date | None = None

    while True:
        now = datetime.now(_ET)
        today = now.date()

        if is_market_holiday(today) and notified_date != today:
            market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
            if now < market_open:
                await asyncio.sleep((market_open - now).total_seconds())

            try:
                cfg = get_config()
                name = holiday_name(today) or "Market Holiday"
                text = format_market_holiday(name, next_session(today))
                await app.bot.send_message(  # type: ignore[attr-defined]
                    chat_id=chat_id,
                    message_thread_id=thread_id(cfg.secrets.telegram_thread_scan),
                    text=text,
                    parse_mode="MarkdownV2",
                )
                notified_date = today
                logger.info("Market holiday notification sent: %s", name)
            except Exception:
                logger.exception("Market holiday notification failed")

        await asyncio.sleep(seconds_until_time(9, 30))


async def _premarket_snapshot_loop(ib_scan: IB, chat_id: str) -> None:
    """Background task: send the day's first account-snapshot to thread 58 at 09:00 ET
    (30 min pre-open). Subsequent intraday edits come from run_scan → send_account_snapshot."""
    while True:
        await asyncio.sleep(seconds_until_time(9, 0))
        try:
            if is_trading_day(datetime.now(_ET).date()) and ib_scan.isConnected():
                from src.ibkr.portfolio import get_account_snapshot_async, get_positions
                from src.notify.sender import send_account_snapshot

                cfg = get_config()
                account = await get_account_snapshot_async(ib_scan, cfg.secrets.ibkr_account)
                positions = get_positions(ib_scan)
                await send_account_snapshot(account, positions)
        except Exception:
            logger.exception("Premarket snapshot loop: failed")


# ---------------------------------------------------------------------------
# Claude's rungs (Mastermind B1 Task 24)
# ---------------------------------------------------------------------------


async def _enforce_live_rungs_at_startup() -> list[str]:
    """At the startup of a live process, demote every Claude rung above R0 that has no signed
    evidence or no ``apply_live`` flag, log a warning and send one notice naming them (the
    pattern of ``enforce_live_autonomy_evidence``). No-op in paper. Returns the demoted levers;
    never raises: an unreadable rung reads R0 on its own, so a failure here grants nothing."""
    try:
        demoted = enforce_live_rungs()
    except Exception:
        logger.warning("Live startup: the Claude rung check failed", exc_info=True)
        return []
    if demoted:
        names = ", ".join(demoted)
        logger.warning(
            "Live startup demoted Claude rung(s) %s to R0 — no evidence or apply_live", names
        )
        from src.notify.notices import send_notice

        await send_notice(
            f"Live startup: Claude rung(s) {names} demoted to R0 (no evidence or apply_live)"
        )
    return demoted


async def _demote_rungs_on_breaker() -> list[str]:
    """Each intraday cycle: while a breaker halt or the slow breaker stands, demote every
    risk-changing Claude lever above R0 (§11.7 rule 3) and send one notice for the levers that
    changed. Idempotent: a lever already at R0 is not named again. Never raises."""
    try:
        demoted = sync_breaker_demotions()
    except Exception:
        logger.warning("Intraday loop: the breaker rung sync failed", exc_info=True)
        return []
    if demoted:
        from src.notify.notices import send_notice

        await send_notice(f"Breaker: Claude rung(s) {', '.join(demoted)} demoted to R0")
    return demoted


# ---------------------------------------------------------------------------
# Service bootstrap
# ---------------------------------------------------------------------------


async def _run_service(token: str, chat_id: str) -> None:
    cfg = get_config()
    reconnectors: list[AutoReconnect] = []

    # Task 12 fix round 1 — a rung reached via the paper-only promotion bypass (or an earlier
    # valid promotion, since `autonomy_level` lives in the same DB for paper and live) must
    # never carry into a live process. Runs before any IBKR connection or background loop, so a
    # demotion always lands before the intraday scan loop (the auto-queue path) or the order
    # poll loop can act on the old rung.
    demoted_from_autonomy = enforce_live_autonomy_evidence()
    if demoted_from_autonomy is not None:
        logger.warning(
            "Live startup demoted autonomy from %s to MANUAL — insufficient fill evidence",
            demoted_from_autonomy.value.upper(),
        )

    # Mastermind B1 Task 24 (hard line 12): the same re-validation for Claude's rungs. A lever
    # above R0 with no signed evidence or no apply_live flag drops to R0 before any loop runs.
    await _enforce_live_rungs_at_startup()

    # Exec connection: holds the order placement TWS session.
    ib: IB | None = None
    exec_id = cfg.ibkr.client_ids["exec"]
    try:
        ib_inst = IB()
        await connect_with_retry(
            ib_inst,
            cfg.ibkr.host,
            cfg.ibkr_port,
            exec_id,
            timeout=cfg.ibkr.connect_timeout_seconds,
            label="exec",
        )
        ib = ib_inst
        # Exec never calls accountSummaryAsync; suppress ib_async's auto-subscribe
        # on Error 1102 so it doesn't compete with ib_scan for the one allowed
        # account-summary subscription per account (would cause Error 322 on both).
        suppress_account_summary_on_reconnect(ib_inst)
        reconnectors.append(
            AutoReconnect(
                ib,
                cfg.ibkr.host,
                cfg.ibkr_port,
                exec_id,
                market_data_type=cfg.ibkr.market_data_type,
                label="exec",
            )
        )
        mode = "LIVE" if cfg.is_live else "PAPER"
        logger.warning(
            "=" * 60 + "\n  IBKR MODE: %s  |  port=%s  |  clientId=%s\n" + "=" * 60,
            mode,
            cfg.ibkr_port,
            exec_id,
        )
    except Exception:
        logger.warning(
            "Could not connect to IBKR exec (port=%s) — order execution disabled; "
            "Telegram polling still active",
            cfg.ibkr_port,
        )

    # Scan connection: used for /scan, /positions, /account, /status commands.
    ib_scan: IB | None = None
    scan_id = cfg.ibkr.client_ids.get("scan", 15)
    try:
        ib_scan_inst = IB()
        await connect_with_retry(
            ib_scan_inst,
            cfg.ibkr.host,
            cfg.ibkr_port,
            scan_id,
            timeout=cfg.ibkr.connect_timeout_seconds,
            label="scan",
        )
        ib_scan = ib_scan_inst
        # Guard against concurrent reqAccountSummary on rapid 1100/1102 flaps.
        debounce_account_summary_on_reconnect(ib_scan_inst)
        reconnectors.append(
            AutoReconnect(
                ib_scan,
                cfg.ibkr.host,
                cfg.ibkr_port,
                scan_id,
                market_data_type=cfg.ibkr.market_data_type,
                label="scan",
            )
        )
        logger.info("IBKR scan connection ready (clientId=%s)", scan_id)
    except Exception:
        logger.warning(
            "Could not connect IBKR scan connection — "
            "/scan, /positions, /account, /status will be unavailable"
        )

    # RobustBot: sends retry on a timeout and long replies are split (src/notify/robust_bot.py).
    app = Application.builder().bot(RobustBot(token=token)).build()
    app.bot_data["ib_exec"] = ib
    app.bot_data["ib_scan"] = ib_scan

    # Button callbacks
    app.add_handler(CallbackQueryHandler(handle_button, pattern="^(approve|reject|repair|disc):"))
    app.add_handler(CallbackQueryHandler(handle_live_confirm, pattern="^confirm_live:"))
    app.add_handler(CallbackQueryHandler(handle_close_short, pattern="^close_short:"))
    app.add_handler(CallbackQueryHandler(handle_value_button, pattern="^vbook:"))

    # Commands
    app.add_handler(CommandHandler("help", handle_help_command))
    app.add_handler(CommandHandler("scan", handle_scan_command))
    app.add_handler(CommandHandler("news", handle_news_command))
    app.add_handler(CommandHandler("positions", handle_positions_command))
    app.add_handler(CommandHandler("account", handle_account_command))
    app.add_handler(CommandHandler("health", handle_health_command))
    app.add_handler(CommandHandler("status", handle_status_command))
    app.add_handler(CommandHandler("pending", handle_pending_command))
    app.add_handler(CommandHandler("fills", handle_fills_command))
    app.add_handler(CommandHandler("expire", handle_expire_command))
    app.add_handler(CommandHandler("autonomy", handle_autonomy_command))
    app.add_handler(CommandHandler("halt", handle_halt_command))
    app.add_handler(CommandHandler("resume", handle_resume_command))
    app.add_handler(CommandHandler("hold", handle_hold_command))
    app.add_handler(CommandHandler("buy", handle_buy_command))
    app.add_handler(CommandHandler("sell", handle_sell_command))
    app.add_handler(CommandHandler("buyreason", handle_buyreason_command))
    app.add_handler(CommandHandler("regime", handle_regime_command))
    app.add_handler(CommandHandler("calendar", handle_calendar_command))
    app.add_handler(CommandHandler("campaigns", handle_campaigns_command))
    app.add_handler(CommandHandler("value", handle_value_command))

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    assert app.updater is not None, "Application must have an Updater (use default builder)"

    async with app:
        await app.start()
        await app.updater.start_polling()
        logger.info("Approval service running — Telegram polling active")

        # Register commands so "/" shows the autocomplete menu in Telegram.
        try:
            from telegram import BotCommand

            await app.bot.set_my_commands(
                [
                    BotCommand("scan", "Full scan, or /scan AAPL for single-ticker"),
                    BotCommand(
                        "autonomy", "Show/change autonomy rung (observe/manual/whitelist/full)"
                    ),
                    BotCommand("halt", "🛑 Kill switch: stop all order transmission now"),
                    BotCommand("resume", "Release the kill switch and resume execution"),
                    BotCommand("regime", "Market regime and its limits"),
                    BotCommand("status", "Account · shorts · pending approvals"),
                    BotCommand("positions", "Full portfolio positions with P&L"),
                    BotCommand("account", "Account balances (buying power, net liq, margin)"),
                    BotCommand("pending", "List pending approvals with expiry times"),
                    BotCommand("fills", "Recent fills (last 7 days)"),
                    BotCommand("expire", "Expire all pending approvals"),
                    BotCommand("health", "System health: connections, DB, last scan"),
                    BotCommand("campaigns", "Wheel campaigns: P&L threads per symbol"),
                    BotCommand("help", "List all available commands"),
                ]
            )
            logger.info("Telegram bot commands registered")
        except Exception:
            logger.warning("Could not register Telegram bot commands", exc_info=True)

        # Send startup notification to Telegram.
        try:
            from src.notify.formatters import format_startup

            db_ok = False
            try:
                from src.storage.db import session_scope as _ss

                with _ss():
                    db_ok = True
            except Exception:
                pass

            mode = "LIVE" if cfg.is_live else "PAPER"
            current_autonomy = f"{get_autonomy_level().value.upper()} 🪜"
            services = [
                "Telegram bot (polling)",
                f"IBKR exec (clientId {exec_id})" + (" — connected" if ib else " — OFFLINE"),
                f"IBKR scan (clientId {scan_id})" + (" — connected" if ib_scan else " — OFFLINE"),
                "Order execution loop"
                + (" — active" if ib else " — disabled (no exec connection)"),
                "Intraday loop (15 min, RTH)"
                + (" — active" if ib_scan else " — disabled (no scan connection)"),
                "Command drain loop — active",
                f"Autonomy rung: {current_autonomy}",
            ]
            thread_id_val = thread_id(cfg.secrets.telegram_thread_scan)
            await app.bot.send_message(
                chat_id=chat_id,
                message_thread_id=thread_id_val,
                text=format_startup(
                    ib_exec_ok=ib is not None,
                    ib_scan_ok=ib_scan is not None,
                    db_ok=db_ok,
                    mode=mode,
                    services=services,
                ),
                parse_mode="MarkdownV2",
            )
        except Exception:
            logger.warning("Could not send startup notification to Telegram", exc_info=True)

        if demoted_from_autonomy is not None:
            try:
                from src.notify.formatters import format_autonomy_demotion

                await app.bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=thread_id(cfg.secrets.telegram_thread_scan),
                    text=format_autonomy_demotion(demoted_from_autonomy),
                    parse_mode="MarkdownV2",
                )
            except Exception:
                logger.warning("Could not send autonomy-demotion notice to Telegram", exc_info=True)

        # The typed market-regime blocks of risk_limits.yaml are read on every scan and every
        # order poll. A bad one holds new puts and calls (queued rolls, profit-takes and loss exits
        # keep working), so say so now, loudly, rather than on the first poll; the service still
        # starts, since refusing would also stop the closes. Never raises.
        await check_sizing_config_at_startup(app.bot, chat_id)

        # Arm the scan-only background loops FIRST, before any IBKR-touching startup recovery.
        # Startup reconciliation calls the broker (reqExecutions); on a half-dead TWS socket
        # those calls could stall, and they must never be able to gate the 15-min intraday scan
        # loop from ever being created (which silently stopped scans for ~75 min on 2026-06-22).
        intraday_task: asyncio.Task | None = None
        if ib_scan is not None:
            intraday_task = asyncio.create_task(_intraday_scan_loop(app, ib_scan, ib, chat_id))
            logger.info(
                "Intraday loop started (every %d min during RTH)",
                cfg.scheduler.intraday_loop_minutes,
            )

        premarket_task: asyncio.Task | None = None
        if ib_scan is not None:
            premarket_task = asyncio.create_task(_premarket_snapshot_loop(ib_scan, chat_id))
            logger.info("Premarket snapshot loop started (09:00 ET daily)")

        # Recover any fills that landed while a previous run was disconnected, before the
        # poll loop starts processing new orders. Bounded internally (reqExecutions has a hard
        # timeout) so a dead exec socket can no longer hang startup.
        if ib is not None:
            try:
                await reconcile_orphan_fills(ib, app.bot, chat_id)
                await reconcile_external_closes(ib, app.bot, chat_id)
            except Exception:
                logger.exception("Startup fill reconciliation failed")

        poll_task: asyncio.Task | None = None
        if ib is not None:
            poll_task = asyncio.create_task(
                _order_poll_loop(
                    ib,
                    app.bot,
                    chat_id,
                    cfg.execution.poll_interval_seconds,
                )
            )
            logger.info(
                "Order execution loop started (poll every %ss)", cfg.execution.poll_interval_seconds
            )

        holiday_task = asyncio.create_task(_market_holiday_loop(app, chat_id))
        logger.info("Market holiday notification loop started")

        drain_task = asyncio.create_task(
            _command_drain_loop(
                ib,
                app.bot,
                chat_id,
                cfg.execution.poll_interval_seconds,
            )
        )
        logger.info(
            "Command drain loop started (poll every %ss)",
            cfg.execution.poll_interval_seconds,
        )

        # Trade ledger (docs/superpowers/specs/2026-10-04-trade-ledger-design.md §5.3): live
        # executions + a periodic reqExecutions sweep. Ledger-table writes only; never touches
        # order handling, and skips everything until a CSV/Flex import has locked the account.
        from src.ledger.live import attach_live_hook, live_sweep_loop

        if ib is not None:
            attach_live_hook(ib)
        ledger_sweep_task = asyncio.create_task(live_sweep_loop(ib))
        # The envelope's manual-buy line (risk-envelope Task 14), on the ledger sweep's cadence.
        manual_buy_task = asyncio.create_task(envelope_manual_buy_loop(ib))

        from src.ledger.sheets_mirror import sheets_mirror_loop

        ledger_mirror_task = asyncio.create_task(sheets_mirror_loop())

        try:
            await stop_event.wait()
        finally:
            for rc in reconnectors:
                rc.stop()
            if poll_task is not None:
                poll_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await poll_task
            if intraday_task is not None:
                intraday_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await intraday_task
            if premarket_task is not None:
                premarket_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await premarket_task
            holiday_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await holiday_task
            drain_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await drain_task
            ledger_sweep_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ledger_sweep_task
            manual_buy_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await manual_buy_task
            ledger_mirror_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ledger_mirror_task
            await app.updater.stop()
            await app.stop()

    if ib is not None:
        ib.disconnect()
        logger.info("IBKR exec connection closed")

    if ib_scan is not None:
        ib_scan.disconnect()
        logger.info("IBKR scan connection closed")


def main() -> None:
    """Entry point for `python -m scripts.run_approval_service`."""
    from src.common.logging import setup_logging

    setup_logging("approval")
    init_db()

    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in .env")
    chat_id = cfg.secrets.telegram_chat_id
    if not chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID is not set in .env")

    logger.info("Approval service starting")
    recover_orphan_orders()
    try:
        asyncio.run(_run_service(token, chat_id))
    except KeyboardInterrupt:
        logger.info("Approval service stopped")
