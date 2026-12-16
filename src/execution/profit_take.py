"""Profit-take orchestration — extracted from the notify layer (N23).

The profit-take check (``scheduler.profit_take_pct``, optionally keyed on strategy and entry
DTE by ``scheduler.profit_take_schedule``) is trading control flow (it reads positions, prices
the cost-to-close, and either auto-buys-to-close or alerts), so it belongs in `src/execution/`,
not in the Telegram service. `approval_service` re-exports these names and the intraday loop calls `check_profit_takes`;
the Telegram sends go through the passed `bot` (a thin notifier), keeping this module's trading
logic independent of the notify layer.
"""

from __future__ import annotations

import asyncio
import logging
from typing import cast

from ib_async import IB
from ib_async import Contract as IBContract
from sqlalchemy import select
from sqlalchemy.orm import Session
from telegram import Bot

from src.common.config import SchedulerCfg, get_config
from src.common.market_hours import today_et
from src.common.schemas import (
    ApprovalStatus,
    CloseReason,
    OptionRight,
    PositionSnapshot,
    RollDecision,
    Strategy,
)
from src.common.universe import is_leveraged_etf
from src.execution.position_manager import close_short_position
from src.ibkr.contracts import build_option, qualify_one_async
from src.ibkr.market_data import req_fresh_mkt_data
from src.storage.db import session_scope
from src.storage.models import CandidateRow, FillRow
from src.storage.orders import entry_dte, position_opened_at
from src.storage.roll_chains import chain_entry_credit_per_share

log = logging.getLogger(__name__)


def net_entry_credit_per_share(
    session: Session,
    underlying: str,
    strike: float,
    expiry: object,
    right: str,
) -> float | None:
    """Qty-weighted average SELL credit for a contract, net of entry commission (F8).

    Returns None when no SELL fills exist (position opened outside the system) or the net
    credit is non-positive. Commission (a total $ figure per fill) is spread per share so the
    profit-take threshold reflects the round-trip cost rather than the raw premium.
    """
    rows = (
        session.execute(
            select(FillRow)
            .join(CandidateRow, CandidateRow.candidate_id == FillRow.candidate_id)
            .where(
                CandidateRow.underlying == underlying,
                CandidateRow.strike == strike,
                CandidateRow.expiry == expiry,
                CandidateRow.right == right,
                FillRow.action == "SELL",
            )
        )
        .scalars()
        .all()
    )
    total_qty = sum(r.filled_qty for r in rows)
    if total_qty <= 0:
        return None
    gross_dollars = sum(r.avg_price * r.filled_qty * 100 for r in rows)
    commission = sum(r.commission or 0.0 for r in rows)
    net_per_share = (gross_dollars - commission) / (total_qty * 100)
    return net_per_share if net_per_share > 0 else None


def resolve_profit_take_pct(
    scheduler: SchedulerCfg, right: OptionRight, entry_dte: int | None
) -> float:
    """The profit-take % for a short of *right* sold at *entry_dte* days to expiry.

    First ``scheduler.profit_take_schedule`` row whose strategy matches (a short put is a
    CSP, a short call a covered call) and whose ``max_entry_dte`` covers *entry_dte* wins.
    No match, an empty schedule, or an unknown entry DTE falls back to ``profit_take_pct``.
    """
    if entry_dte is not None:
        strategy = Strategy.CASH_SECURED_PUT if right == OptionRight.PUT else Strategy.COVERED_CALL
        for tier in scheduler.profit_take_schedule:
            if tier.strategy in ("any", strategy.value) and entry_dte <= tier.max_entry_dte:
                return tier.pct
    return scheduler.profit_take_pct


async def _quote_short(ib_scan: IB, pos: PositionSnapshot) -> tuple[float, float | None]:
    """Live (bid, ask) for a short option position. Returns (0.0, None) on failure.

    Polls in 0.1 s steps and returns as soon as a two-sided market arrives rather than
    burning the full quote timeout per position (N14).
    """
    cfg = get_config()
    assert pos.expiry is not None and pos.strike is not None and pos.right is not None
    try:
        contract = build_option(
            pos.underlying or pos.symbol, pos.expiry, pos.strike, pos.right.value
        )
        first = await qualify_one_async(ib_scan, contract)  # bounded (audit O4-F05)
        if first is None:
            return 0.0, None
        qualified = cast(IBContract, first)
        ticker = req_fresh_mkt_data(ib_scan, qualified, "101", False, False)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + float(cfg.execution.quote_timeout_seconds)

        def _two_sided(t: object = ticker) -> bool:
            b, a = getattr(t, "bid", None), getattr(t, "ask", None)
            try:
                return b is not None and a is not None and float(a) > 0
            except (TypeError, ValueError):
                return False

        while not _two_sided() and loop.time() < deadline:
            await asyncio.sleep(0.1)
        ib_scan.cancelMktData(qualified)

        raw_bid, raw_ask = ticker.bid, ticker.ask
        bid = float(raw_bid) if raw_bid is not None and float(raw_bid) > 0 else 0.0
        ask = float(raw_ask) if raw_ask is not None and float(raw_ask) > 0 else None
        return bid, ask
    except Exception:
        log.exception("quote fetch failed for %s", pos.symbol)
        return 0.0, None


async def _send_profit_alert(
    pos: PositionSnapshot,
    entry_price: float,
    current_mid: float,
    profit_pct: float,
    bot: Bot,
    chat_id: str,
) -> None:
    from src.notify.formatters import format_profit_alert

    text = format_profit_alert(
        underlying=pos.underlying or pos.symbol,
        strike=pos.strike or 0.0,
        right=pos.right or "C",
        expiry=pos.expiry or today_et(),
        entry_price=entry_price,
        current_mid=current_mid,
        profit_pct=profit_pct,
    )
    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="MarkdownV2")
    except Exception:
        log.exception("Failed to send profit alert for %s", pos.symbol)


async def _auto_close_position(
    ib_exec: IB,
    pos: PositionSnapshot,
    bid: float,
    ask: float,
    bot: Bot,
    chat_id: str,
) -> None:
    """Buy-to-close a short option that hit its profit target, then notify Telegram.

    Trading logic + the OrderRow/FillRow lifecycle + cancel-on-timeout + idempotency live in
    ``position_manager.close_short_position`` (SYSTEM_REVIEW F1). This function is just the notify
    glue: delegate, then format the result for Telegram.
    """
    from src.execution.position_manager import close_short_position
    from src.notify.formatters import format_auto_close_result

    result = await close_short_position(ib_exec, pos, bid, ask, reason=CloseReason.PROFIT_TAKE)

    if result.status == "skipped":
        # A close is already working for this contract — no duplicate, no extra message.
        log.info("Auto-close skipped for %s (%s)", pos.symbol, result.detail)
        return

    if result.status == "error":
        from src.notify.formatters import _md, contract_label

        label = _md(
            contract_label(
                pos.underlying or pos.symbol,
                pos.strike or 0.0,
                pos.right or "C",
                pos.expiry or today_et(),
            )
        )
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=f"⚠️ Auto\\-close error for {label} — check IBKR manually\\.",
                parse_mode="MarkdownV2",
            )
        except Exception:
            log.exception("Failed to send auto-close error for %s", pos.symbol)
        return

    text = format_auto_close_result(
        underlying=pos.underlying or pos.symbol,
        strike=pos.strike or 0.0,
        right=pos.right or "C",
        expiry=pos.expiry or today_et(),
        qty=result.qty,
        limit_price=result.limit_price,
        filled_qty=result.filled_qty,
        avg_price=result.avg_price,
    )
    try:
        await bot.send_message(chat_id=chat_id, text=text, parse_mode="MarkdownV2")
    except Exception:
        log.exception("Failed to send auto-close result for %s", pos.symbol)


async def check_profit_takes(
    ib_scan: IB,
    ib_exec: IB | None,
    bot: Bot,
    chat_id: str,
) -> None:
    """Detect short option positions that have reached their profit-take threshold.

    The threshold is per position: ``resolve_profit_take_pct`` on its strategy and entry DTE.

    Uses ib_scan for market-data quotes and ib_exec for placing BUY-to-close orders when
    ``automation.auto_close_enabled`` is on; sends a Telegram alert only when it's off. Closing
    risk is independent of the autonomy level (that ladder governs *opening* exposure only).
    """
    cfg = get_config()

    from src.ibkr.portfolio import get_positions

    try:
        positions = get_positions(ib_scan)
    except Exception:
        log.exception("profit-take: failed to load positions")
        return

    short_opts = [
        p
        for p in positions
        if p.sec_type == "OPT"
        and p.position < 0
        and p.expiry is not None
        and p.strike is not None
        and p.right is not None
    ]

    for pos in short_opts:
        # All three are non-None by the short_opts filter above.
        assert pos.expiry is not None and pos.strike is not None and pos.right is not None
        # Entry credit = the whole roll chain's net credit per share (every SELL − every BUY −
        # commissions; for a never-rolled short that is the qty-weighted SELL credit net of
        # commission, SYSTEM_REVIEW F8). A rolled leg's gross premium is not secured gain.
        with session_scope() as s:
            entry_price = chain_entry_credit_per_share(s, pos)

        if entry_price is None or entry_price <= 0:
            continue

        dte_at_entry = entry_dte(pos, position_opened_at(pos))
        threshold = resolve_profit_take_pct(cfg.scheduler, pos.right, dte_at_entry) / 100.0

        bid, ask = await _quote_short(ib_scan, pos)
        if ask is None:
            continue

        mid = (bid + ask) / 2 if bid > 0 else ask
        profit_pct = 1.0 - (mid / entry_price)

        if profit_pct < threshold:
            continue

        log.info(
            "Profit target reached: %s — entry=%.2f mid=%.2f profit=%.0f%% "
            "(target %.0f%%, entry DTE %s)",
            pos.symbol,
            entry_price,
            mid,
            profit_pct * 100,
            threshold * 100,
            dte_at_entry,
        )

        if cfg.automation.auto_close_enabled and ib_exec is not None:
            await _auto_close_position(ib_exec, pos, bid, ask, bot, chat_id)
        else:
            await _send_profit_alert(pos, entry_price, mid, profit_pct, bot, chat_id)


async def _roll_at_loss_line(
    ib: IB, pos: PositionSnapshot, bot: Bot, chat_id: str, *, entry: float, mid: float
) -> bool:
    """Try to roll a short at the loss line. True = a roll is queued/working (do not close).

    Never raises: any failure falls through to the buy-back, which is the safe direction.
    """
    from src.execution.roll_pipeline import evaluate_roll, roll_failed_today
    from src.notify.formatters import _md, contract_label

    try:
        if roll_failed_today(pos):
            log.warning("loss-line roll: a roll for %s already failed today — closing", pos.symbol)
            return False
        cfg = get_config()
        decision, approval_id = await evaluate_roll(
            ib, pos, chat_id=chat_id, ttl_minutes=cfg.approval.ttl_minutes, on_no_roll="close"
        )
    except Exception:
        log.exception("loss-line roll: evaluation failed for %s — closing", pos.symbol)
        return False

    if decision.action == "defer" and decision.reason == "roll_pending":
        return True  # a roll is already awaiting approval or working
    _persist_loss_line_decision(pos, decision, approval_id)
    if decision.action != "roll" or approval_id is None:
        log.info(
            "loss-line roll: none for %s (%s:%s) — closing",
            pos.symbol,
            decision.action,
            decision.reason,
        )
        return False

    from src.storage.models import ApprovalRow

    with session_scope() as s:
        row = s.get(ApprovalRow, approval_id)
        auto = row is not None and row.status == ApprovalStatus.APPROVED
    assert pos.strike is not None and pos.right is not None and pos.expiry is not None
    label = _md(
        contract_label(pos.underlying or pos.symbol, pos.strike, pos.right.value, pos.expiry)
    )
    status = (
        "🤖 _Auto\\-approved \\(full autonomy\\) — sending now_"
        if auto
        else "_Approve to roll; reject and the buy\\-back runs on the next cycle_"
    )
    text = (
        f"🔁 *Loss line — rolling instead of closing* — {label}\n"
        f"Entry {_md(f'${entry:.2f}')} · now {_md(f'${mid:.2f}')} "
        f"\\({_md(f'{mid / entry:.1f}')}×\\)\n"
        f"{_md(decision.detail or decision.reason)}\n{status}"
    )
    markup = None
    if not auto:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        markup = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Approve roll", callback_data=f"approve:{approval_id}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"reject:{approval_id}"),
                ]
            ]
        )
    try:
        await bot.send_message(
            chat_id=chat_id, text=text, parse_mode="MarkdownV2", reply_markup=markup
        )
    except Exception:
        log.exception("Failed to send loss-line roll card for %s", pos.symbol)
    return True


def _persist_loss_line_decision(
    pos: PositionSnapshot, decision: RollDecision, approval_id: int | None
) -> None:
    """Log the loss-line decision beside the monitor's (``roll_alerts``, roll_decision)."""
    from src.storage.models import RollAlertRow

    try:
        with session_scope() as s:
            s.add(
                RollAlertRow(
                    position_symbol=pos.symbol,
                    underlying=pos.underlying or pos.symbol,
                    trigger="roll_decision",
                    detail=f"{decision.action}:{decision.reason}",
                    payload={
                        "trigger": "loss_line",
                        "decision": decision.model_dump(mode="json"),
                        "approval_id": approval_id,
                    },
                )
            )
    except Exception:
        log.exception("Failed to persist loss-line decision for %s", pos.symbol)


async def check_loss_exits(
    ib_scan: IB,
    ib_exec: IB | None,
    bot: Bot,
    chat_id: str,
) -> None:
    """Buy to close any short whose cost-to-close has reached ``max_loss_multiple`` x credit.

    The system previously had no loss-side exit at all: the only ways out were the 50% profit
    take, expiry, assignment, and alert-only roll triggers. Short premium's entire risk lives
    in the left tail, so an unattended loop that can only add risk and harvest winners is the
    one configuration that can genuinely hurt the account (D3).

    Closing risk is always permitted, so this runs on ``automation.auto_close_enabled``
    independently of the autonomy level — that setting governs *opening* exposure.

    **Leveraged ETFs only** (``config/universe.yaml → leveraged_etfs``, 2026-10-02). Every
    other short is on a name the operator is willing to own, so taking the loss at the line
    turned a temporary drawdown into a realised one (GOOGL $335P: closed at 2.35× the credit
    on a 4% dip, still out of the money). For those, the intraday monitor's ``loss_multiple``
    trigger proposes a defensive roll at the same line instead; a leveraged product can run
    against a short too fast to manage, so it is still exited here.

    **Roll first** (operator ruling 2026-10-14: "prefer rolling over closing in a loss; if there
    are no viable rolls, reluctantly close"). At the line the roll pipeline is asked for a roll
    (``evaluate_roll(on_no_roll="close")``, gated by the Rules Engine); on FULL autonomy it is
    queued without a tap. The buy-back runs only when no roll qualifies, the roll was refused
    or expired, or a roll order for this short already failed today.
    """
    cfg = get_config()
    if not getattr(cfg.automation, "auto_close_enabled", True):
        return
    multiple = float(getattr(cfg.automation, "max_loss_multiple", 0.0) or 0.0)
    if multiple <= 0 or ib_exec is None:
        return

    from src.ibkr.portfolio import get_positions

    try:
        positions = get_positions(ib_scan)
    except Exception:
        log.exception("loss-exit: failed to load positions")
        return

    for pos in positions:
        if not (
            pos.sec_type == "OPT"
            and pos.position < 0
            and pos.expiry is not None
            and pos.strike is not None
            and pos.right is not None
        ):
            continue
        if not is_leveraged_etf(pos.underlying or pos.symbol):
            continue  # rolled, not closed — the monitor's loss_multiple trigger owns it

        with session_scope() as s:
            entry = chain_entry_credit_per_share(s, pos)
        if entry is None or entry <= 0:
            continue

        bid, ask = await _quote_short(ib_scan, pos)
        if ask is None:
            continue
        mid = (bid + ask) / 2 if bid > 0 else ask
        if mid < multiple * entry:
            continue

        log.warning(
            "Loss line reached: %s — entry=%.2f mid=%.2f (%.1fx)",
            pos.symbol,
            entry,
            mid,
            mid / entry,
        )
        if await _roll_at_loss_line(ib_scan, pos, bot, chat_id, entry=entry, mid=mid):
            continue
        log.warning("Loss exit triggered: %s — no viable roll, buying back", pos.symbol)
        result = await close_short_position(ib_exec, pos, bid, ask, reason=CloseReason.LOSS_EXIT)

        if result.status == "skipped":
            # A close is already working for this contract — no duplicate, no extra message.
            log.info("Loss-exit skipped for %s (%s)", pos.symbol, result.detail)
            continue

        from src.notify.formatters import _md, contract_label

        label = _md(
            contract_label(pos.underlying or pos.symbol, pos.strike, pos.right.value, pos.expiry)
        )

        if result.status == "error":
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=f"⚠️ Loss\\-exit error for {label} — check IBKR manually\\.",
                    parse_mode="MarkdownV2",
                )
            except Exception:
                log.exception("Failed to send loss-exit error for %s", pos.symbol)
            continue

        # Check if the order actually filled. status="working" can mean timeout/cancel with zero fill.
        if result.filled_qty <= 0:
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"⚠️ *Loss\\-exit did not fill* — {label}\n"
                        f"Order placed but did not fill — check IBKR manually\\."
                    ),
                    parse_mode="MarkdownV2",
                )
            except Exception:
                log.exception("Failed to send loss-exit did-not-fill message for %s", pos.symbol)
            continue

        # Send result with actual fill information (only when filled_qty > 0)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    f"🛑 *Loss exit closed* — {label}\n"
                    f"Entry credit {_md(f'${entry:.2f}')}, closed at "
                    f"{_md(f'${result.avg_price:.2f}')} · {result.filled_qty:.0f} filled"
                ),
                parse_mode="MarkdownV2",
            )
        except Exception:
            log.exception("Failed to send loss-exit result for %s", pos.symbol)
