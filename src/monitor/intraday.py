"""Event-driven intraday position monitor.

Runs as a long-lived asyncio process (clientId 12). Subscribes to live market
data for every short option position, fires trigger conditions on each tick, and
delivers Telegram roll alerts with optional Claude recommendations.

Key design points:
- IB ticks arrive via pendingTickersEvent (ib_async event).
- Claude subprocess runs in a ThreadPoolExecutor to avoid blocking the loop.
- Alert de-duplication: the roll_alerts DB table gates re-alerts per
  per the alert policy in _select_fresh (once per position, at most daily while a roll is
  still needed).
- Multiple triggers for the same position in one pass are combined into a
  single Telegram message.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import signal
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from time import monotonic as time_monotonic
from typing import Any
from zoneinfo import ZoneInfo

from ib_async import IB

from src.analytics.fundamentals import get_fundamental_stats
from src.claude.runner import review_roll, review_roll_call
from src.common.config import Config, get_config
from src.common.market_hours import is_rth, minutes_since_open, today_et
from src.common.schemas import (
    FundamentalStats,
    OptionQuote,
    OptionRight,
    PositionSnapshot,
    RollAlert,
    RollDecision,
    RollReview,
)
from src.ibkr.connection import AutoReconnect, connect_with_retry
from src.ibkr.contracts import build_option, qualify_options_async
from src.ibkr.market_data import req_fresh_mkt_data
from src.ibkr.portfolio import get_account_snapshot_async, get_positions
from src.monitor.triggers import check_all
from src.storage import review_outcomes, roll_answers, roll_reviews, x1_proposals
from src.storage.db import init_db, session_scope
from src.storage.models import CandidateRow, FillRow, RollAlertRow
from src.storage.orders import entry_dte as _entry_dte
from src.storage.orders import position_opened_at as _load_opened_at
from src.storage.portfolio_snapshots import (
    latest_capture_time,
    load_latest_portfolio_snapshot,
    save_portfolio_snapshot,
)
from src.storage.system_settings import (
    MONITOR_HEARTBEAT_KEY,
    MONITOR_IBKR_CONNECTED_KEY,
    set_setting,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _safe(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def _ticker_to_quote(ticker: Any, pos: PositionSnapshot) -> OptionQuote:
    """Convert an ib_async Ticker to an OptionQuote using the position for metadata."""
    g = ticker.modelGreeks
    return OptionQuote(
        underlying=pos.underlying or pos.symbol,
        right=pos.right or OptionRight.CALL,
        strike=pos.strike or 0.0,
        expiry=pos.expiry or datetime.now(UTC).date(),
        bid=_safe(ticker.bid),
        ask=_safe(ticker.ask),
        last=_safe(ticker.last),
        volume=int(ticker.volume)
        if ticker.volume and not math.isnan(float(ticker.volume))
        else None,
        iv=_safe(g.impliedVol) if g else None,
        delta=_safe(g.delta) if g else None,
        gamma=_safe(g.gamma) if g else None,
        theta=_safe(g.theta) if g else None,
        vega=_safe(g.vega) if g else None,
        greeks_source="ibkr",
        underlying_price=_safe(g.undPrice) if g else None,
    )


def _load_entry_credit(pos: PositionSnapshot) -> float | None:
    """Net entry credit per share for the loss-line trigger, or None to skip it.

    None for a leveraged ETF: the approval service's loss exit owns their loss line (it tries a
    roll first and buys back only when none qualifies, 2026-10-14), so the monitor must not
    also act on it.
    """
    from src.common.universe import is_leveraged_etf
    from src.storage.roll_chains import chain_entry_credit_per_share

    underlying = pos.underlying or pos.symbol
    if pos.strike is None or pos.expiry is None or pos.right is None:
        return None
    if is_leveraged_etf(underlying):
        return None
    with session_scope() as s:
        return chain_entry_credit_per_share(s, pos)


def roll_review_context(
    pos: PositionSnapshot, quote: OptionQuote, fund: FundamentalStats | None
) -> dict[str, Any]:
    """What the roll prompt shows beside the position (Run 2 foundations Task 27, R-F4), each
    None when unknown (the prompt prints ``n/a``, never zero): the underlying's spot from the live
    quote, the entry credit per share from the short's opening fills, the unrealised P&L from the
    snapshot, the wheel-adjusted share basis (a covered call only) and the next earnings date.
    Context for the reviewer's words only; never raises, so a storage hiccup never costs the review.
    """
    from src.execution.profit_take import net_entry_credit_per_share
    from src.storage.campaigns import adjusted_cost_basis_for

    underlying = pos.underlying or pos.symbol
    credit: float | None = None
    basis: float | None = None
    try:
        if pos.strike is not None and pos.expiry is not None and pos.right is not None:
            with session_scope() as s:
                credit = net_entry_credit_per_share(
                    s, underlying, pos.strike, pos.expiry, pos.right.value
                )
        if pos.right is not None and pos.right.value == "C":
            snap = load_latest_portfolio_snapshot()
            stock = next(
                (
                    p
                    for p in (snap.positions if snap else [])
                    if p.sec_type == "STK"
                    and (p.underlying or p.symbol) == underlying
                    and not p.risk_only  # the basis of the shares a call is written on (A10-F01)
                ),
                None,
            )
            if stock is not None and stock.position > 0:
                basis = (
                    adjusted_cost_basis_for(
                        underlying, shares_held=stock.position, avg_cost=stock.avg_cost
                    )
                    or stock.avg_cost
                    or None
                )
    except Exception:
        log.warning("roll review context failed for %s", pos.symbol, exc_info=True)
    return {
        "spot": quote.underlying_price,
        "entry_credit": credit,
        "unrealised": pos.unrealized_pnl,
        "basis": basis,
        "next_earnings": getattr(fund, "next_earnings", None),
    }


def _mkt_data_req_id(ib: Any, ticker: Any) -> int | None:
    """The reqId ib_async assigned to *ticker*'s streaming subscription, or None."""
    try:
        req_id = ib.wrapper.ticker2ReqId["mktData"].get(ticker)
    except Exception:
        return None
    return req_id if isinstance(req_id, int) and req_id > 0 else None


def _cancel_mkt_data(ib: Any, contract: Any, req_id: int | None) -> None:
    """Cancel the monitor's own subscription by reqId, falling back to the contract.

    Clears ib_async's ticker→reqId entry only if it still points at *our* reqId, so a
    short-lived subscriber that currently owns the mapping keeps its own cancel working.
    """
    if not req_id:
        ib.cancelMktData(contract)
        return
    by_ticker = ib.wrapper.ticker2ReqId["mktData"]
    for ticker, rid in list(by_ticker.items()):
        if rid == req_id:
            by_ticker.pop(ticker, None)
    ib.wrapper._reqId2Contract.pop(req_id, None)
    ib.client.cancelMktData(req_id)


def _load_entry_iv(pos: PositionSnapshot) -> float | None:
    """Return the IV recorded at fill for this short option position, or None.

    Matches the position's contract (underlying/strike/expiry/right) back to the
    candidate that produced its most recent fill and reads FillRow.entry_iv.
    """
    if pos.strike is None or pos.expiry is None or pos.right is None:
        return None
    with session_scope() as session:
        row = (
            session.query(FillRow.entry_iv)
            .join(CandidateRow, CandidateRow.candidate_id == FillRow.candidate_id)
            .filter(
                CandidateRow.underlying == (pos.underlying or pos.symbol),
                CandidateRow.strike == pos.strike,
                CandidateRow.expiry == pos.expiry,
                CandidateRow.right == pos.right.value,
            )
            .order_by(FillRow.filled_at.desc())
            .first()
        )
    return row[0] if row and row[0] is not None else None


# (position_symbol, trigger) keys whose alert is being reviewed/sent right now. ib_async runs
# every pendingTickersEvent batch as its own task, so a tick burst calls fire_alerts
# concurrently — and the alert row is only written after the multi-second review, so every
# call used to pass the dedup check first (2026-09-30: ten identical TQQQ alerts in a minute).
# Claimed synchronously (no await between check and add), so it is race-free on the one loop.
_IN_FLIGHT: set[tuple[str, str]] = set()

# Alert policy (2026-10-01 — replaced a 30-minute cooldown that re-sent the same condition
# every half hour until expiry):
# - One-shot triggers mark a point the position crosses and then stays past (DTE windows);
#   they alert once per position, ever.
# - Every other trigger describes a condition that can clear; it re-alerts at most once per
#   ET day while it still holds, and stops on its own once it no longer fires.
# - At most one alert per position per ET day, except an escalation (the underlying crossing
#   the strike) the position hasn't been alerted for yet that day.
_ONE_SHOT_TRIGGERS = frozenset({"manage_dte", "dte"})
# The loss line is an escalation too: it replaced an automatic close, so it must not be
# swallowed because a delta-drift alert already went out that day.
_ESCALATION_TRIGGERS = frozenset({"strike_breach", "loss_multiple"})
_ET = ZoneInfo("America/New_York")


def _et_day_start_utc() -> datetime:
    """Midnight of the current ET trading date, in UTC."""
    return datetime.combine(today_et(), time.min, tzinfo=_ET).astimezone(UTC)


def _alerted_triggers(position_symbol: str, since: datetime | None) -> set[str]:
    """Triggers already alerted for *position_symbol* at or after *since* (None = ever)."""
    with session_scope() as session:
        q = session.query(RollAlertRow.trigger).filter(
            RollAlertRow.position_symbol == position_symbol,
            RollAlertRow.trigger != _DECISION_TRIGGER,  # roll decisions dedupe separately
        )
        if since is not None:
            q = q.filter(RollAlertRow.created_at >= since)
        return {row[0] for row in q.distinct()}


def _select_fresh(alerts: list[RollAlert], *, opened_at: datetime | None) -> list[RollAlert]:
    """Apply the alert policy above; return the alerts that should be sent now.

    *opened_at* (the position's entry fill time) scopes history to the current holding, so
    re-opening a contract that was alerted on in an earlier holding starts clean.
    """
    if not alerts:
        return []
    symbol = alerts[0].position_symbol
    day_start = _et_day_start_utc()
    ever = _alerted_triggers(symbol, opened_at)
    today = _alerted_triggers(symbol, max(day_start, opened_at) if opened_at else day_start)

    fresh = [
        a for a in alerts if a.trigger not in (ever if a.trigger in _ONE_SHOT_TRIGGERS else today)
    ]
    if today:
        fresh = [a for a in fresh if a.trigger in _ESCALATION_TRIGGERS]
    return fresh


# Info triggers a roll decision card already speaks for (2026-11-05..11: 26-39 of these a day
# for the same eight breached shorts, beside their decision cards).
_DECISION_COVERS = frozenset({"strike_breach", "delta_drift", "loss_multiple", "assignment_risk"})


def _decision_owns(
    pos: PositionSnapshot, quote: OptionQuote, fund: FundamentalStats | None, cfg: Config
) -> bool:
    from src.strategies.roll_policy import roll_trigger

    guard = bool(cfg.risk.get("events", {}).get("ex_dividend_assignment_guard", True))
    try:
        return (
            roll_trigger(pos, quote, fund, cfg.roll, ex_div_guard=guard, today=today_et())
            is not None
        )
    except Exception:
        log.exception("roll trigger check failed for %s", pos.symbol)
        return False


def _persist_alert(alert: RollAlert, review: RollReview | None) -> None:
    """Write a RollAlertRow to the DB."""
    with session_scope() as session:
        row = RollAlertRow(
            position_symbol=alert.position_symbol,
            underlying=alert.underlying,
            trigger=alert.trigger,
            detail=alert.detail,
            claude_recommendation=review.recommendation if review else None,
            payload={
                "alert": alert.model_dump(mode="json"),
                "review": review.model_dump(mode="json") if review else None,
            },
        )
        session.add(row)


# ---------------------------------------------------------------------------
# Core alert-firing logic (async, testable)
# ---------------------------------------------------------------------------


async def fire_alerts(
    alerts: list[RollAlert],
    pos: PositionSnapshot,
    quote: OptionQuote,
    bot: Any,
    chat_id: str,
    cfg: Config,
    executor: ThreadPoolExecutor,
    ib: IB | None = None,
    opened_at: datetime | None = None,
    fund: FundamentalStats | None = None,
) -> None:
    """De-dup, call Claude, send Telegram, persist. No-op if the alert policy holds all back.

    A short the roll policy acts on (``roll_trigger`` fires) gets its decision card instead of
    the breach / delta / loss / assignment info lines, which only repeated it every day.

    This function is the testable heart of the monitor — the IB event subscription
    code in IntradayMonitor calls into here. Since the 2026-10-11 roll redesign every alert it
    sends is **information only** (no buttons): roll / assign / close decisions come from
    ``handle_roll_trigger`` on a strike breach or ex-dividend risk. Nothing is sent outside
    RTH or inside the first ``roll.trigger.min_minutes_after_open`` minutes; the policy above
    re-offers the alert on a later cycle.
    """
    if not _alert_window_open(cfg):
        return
    if _decision_owns(pos, quote, fund, cfg):
        alerts = [a for a in alerts if a.trigger not in _DECISION_COVERS]
    fresh = _select_fresh(
        [a for a in alerts if (a.position_symbol, a.trigger) not in _IN_FLIGHT],
        opened_at=opened_at,
    )
    if not fresh:
        log.debug(
            "All %d alert(s) for %s already sent or in flight — suppressed",
            len(alerts),
            pos.symbol,
        )
        return

    keys = {(a.position_symbol, a.trigger) for a in fresh}
    _IN_FLIGHT.update(keys)
    try:
        await _review_send_persist(fresh, pos, quote, bot, chat_id, cfg, executor, ib, fund=fund)
    finally:
        _IN_FLIGHT.difference_update(keys)


async def _review_send_persist(
    fresh: list[RollAlert],
    pos: PositionSnapshot,
    quote: OptionQuote,
    bot: Any,
    chat_id: str,
    cfg: Config,
    executor: ThreadPoolExecutor,
    ib: IB | None,
    fund: FundamentalStats | None = None,
) -> None:
    """Review, send, and persist alerts already claimed in ``_IN_FLIGHT`` by fire_alerts."""

    # Claude review in thread (subprocess — blocks; run off the event loop). Info alerts are
    # facts only by default (claude.review_info_alerts): they carry no buttons, the decision
    # card is the actionable one, and a strike breach used to fire both - two calls per event.
    review: RollReview | None = None
    if cfg.claude.enabled and cfg.claude.review_info_alerts:
        loop = asyncio.get_running_loop()
        try:
            review = await loop.run_in_executor(
                executor,
                lambda: review_roll(fresh[0], pos, quote, **roll_review_context(pos, quote, fund)),
            )
        except Exception:
            log.exception("Claude roll review failed for %s", pos.symbol)

    reply_markup = None  # information only — roll decisions come from handle_roll_trigger

    from src.notify.formatters import format_assignment_alert, format_roll_alert

    skipped = not cfg.claude.review_info_alerts  # on purpose: do not say "review unavailable"
    if all(a.trigger == "assignment_risk" for a in fresh):
        text = format_assignment_alert(pos, quote, fresh, review, review_skipped=skipped)
    else:
        text = format_roll_alert(pos, quote, fresh, review, review_skipped=skipped)
    try:
        await bot.send_message(
            chat_id=chat_id, text=text, parse_mode="MarkdownV2", reply_markup=reply_markup
        )
        log.info(
            "Roll alert sent (info): %s triggers=%s recommendation=%s",
            pos.symbol,
            [a.trigger for a in fresh],
            review.recommendation if review else "n/a",
        )
    except Exception:
        log.exception("Telegram send failed for roll alert %s", pos.symbol)

    for alert in fresh:
        try:
            _persist_alert(alert, review)
        except Exception:
            log.exception("Failed to persist roll alert for %s", alert.position_symbol)


# ---------------------------------------------------------------------------
# Roll decisions (2026-10-11 roll redesign)
# ---------------------------------------------------------------------------

_DECISION_TRIGGER = "roll_decision"


def _alert_window_open(cfg: Config, now: datetime | None = None) -> bool:
    """RTH and at least ``roll.trigger.min_minutes_after_open`` minutes past the open."""
    minutes = minutes_since_open(now)
    return minutes is not None and minutes >= cfg.roll.trigger.min_minutes_after_open


@dataclass
class RollEvalState:
    """Per-monitor bookkeeping for ``handle_roll_trigger`` (in memory; a restart re-evaluates)."""

    last_eval: dict[str, float] = field(default_factory=dict)  # position symbol → monotonic
    inflight: set[str] = field(default_factory=set)
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    # Mastermind B1 Task 5 (R-B2): the last mark written / dry run started, per position symbol
    last_mark: dict[str, float] = field(default_factory=dict)  # monotonic seconds
    last_dry: dict[str, float] = field(default_factory=dict)  # monotonic seconds


# One card per position per action per ET day (2026-11-10: 58 decision cards for 8 shorts — the
# key carried the approval id, so every 30-minute re-queue of the same roll sent a new card, and
# the reason, so an assign <-> roll flip sent two). A re-queued roll retries silently.
_STANDING = frozenset({"assign", "hold", "let_called_away"})


def _decision_key(decision: RollDecision, approval_id: int | None = None) -> str:
    return decision.action


def _decisions_sent_today(position_symbol: str) -> set[str]:
    with session_scope() as session:
        rows = session.query(RollAlertRow.detail).filter(
            RollAlertRow.position_symbol == position_symbol,
            RollAlertRow.trigger == _DECISION_TRIGGER,
            RollAlertRow.created_at >= _et_day_start_utc().replace(tzinfo=None),
        )
        # Rows written before 2026-11-12 carry "action:reason[:approval]"; the action leads.
        return {str(d).split(":", 1)[0] for (d,) in rows if d}


def _decision_sent_today(position_symbol: str, key: str) -> bool:
    return key in _decisions_sent_today(position_symbol)


def _persist_decision(
    pos: PositionSnapshot, trigger: str, key: str, decision: RollDecision, approval_id: int | None
) -> None:
    with session_scope() as session:
        session.add(
            RollAlertRow(
                position_symbol=pos.symbol,
                underlying=pos.underlying or pos.symbol,
                trigger=_DECISION_TRIGGER,
                detail=key,
                payload={
                    "trigger": trigger,
                    "decision": decision.model_dump(mode="json"),
                    "approval_id": approval_id,
                },
            )
        )


def _approval_auto_approved(approval_id: int) -> bool:
    """True when the roll's approval was written APPROVED (FULL autonomy) — no buttons then."""
    from src.common.schemas import ApprovalStatus
    from src.storage.models import ApprovalRow

    try:
        with session_scope() as s:
            row = s.get(ApprovalRow, approval_id)
            return row is not None and row.status == ApprovalStatus.APPROVED
    except Exception:
        log.exception("roll: approval lookup failed for %s", approval_id)
        return False


def _decision_markup(
    decision: RollDecision,
    approval_id: int | None,
    pos: PositionSnapshot,
    cfg: Config,
    *,
    auto: bool = False,
    x1: tuple[str, int] | None = None,
) -> Any:
    """The decision card's buttons. *auto* (the roll is already queued by FULL autonomy) drops the
    roll's own buttons. A shown X1 ``close`` proposal adds ``Close now (Claude)``, tapped through
    the same ``close_short`` handler as the policy's own close button (Mastermind B1 Task 17)."""
    if not getattr(cfg.monitor, "roll_execution_enabled", False):
        return None
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    rows: list[list[Any]] = []
    if not auto:
        if decision.action == "roll" and approval_id is not None:
            rows.append(
                [
                    InlineKeyboardButton("✅ Approve roll", callback_data=f"approve:{approval_id}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"reject:{approval_id}"),
                ]
            )
        elif decision.action == "close" and pos.con_id is not None:
            rows.append(
                [InlineKeyboardButton("🛑 Close now", callback_data=f"close_short:{pos.con_id}")]
            )
    if x1 is not None and x1[0] == "close" and pos.con_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    "🛑 Close now (Claude)", callback_data=f"close_short:{pos.con_id}:x1:{x1[1]}"
                )
            ]
        )
    return InlineKeyboardMarkup(rows) if rows else None


def _x1_proposal(
    pos: PositionSnapshot,
    decision: RollDecision,
    review: RollReview,
    backend: str | None,
    review_id: int | None,
    auto: bool,
    cfg: Config,
) -> tuple[str, int] | None:
    """Decide and record Claude's tap-only proposal against *decision* (R-E4). Returns
    ``(proposal, id)`` when the card should show it, else None (recorded or not). Never raises:
    a record must never cost the card."""
    try:
        proposal, shown, suppressed = x1_proposals.decide(
            decision.action,
            review.recommendation,
            backend,
            # evidence is filtered against the shown fact ids only with the fact layer on: with it
            # off an invented id would count, so nothing is grounded (review M1)
            len(review.evidence) if cfg.claude.facts.enabled else 0,
            auto_approved=auto,
            shown_today=x1_proposals.shown_today(),
            cap=cfg.claude.x1_max_per_day,
        )
        if proposal is None:
            return None
        proposal_id = x1_proposals.record(
            position_symbol=pos.symbol,
            con_id=pos.con_id,
            review_id=review_id,
            policy_action=decision.action,
            proposal=proposal,
            shown=shown,
            suppressed=suppressed,
        )
        return (proposal, proposal_id) if shown and proposal_id is not None else None
    except Exception:
        log.exception("roll: X1 proposal failed for %s", pos.symbol)
        return None


async def _mark_and_dry_run(
    pos: PositionSnapshot,
    quote: OptionQuote,
    trigger: str | None,
    *,
    ib: IB | None,
    cfg: Config,
    state: RollEvalState,
    window_open: bool,
    chat_id: str,
    t: float,
) -> None:
    """Mastermind B1 Task 5 (ruling R-B2): write this short's live mark to ``roll_answers`` at
    most once per ``claude.facts.roll_mark_minutes`` (RTH only: the caller returns before this
    outside it), and, while the alert window is still closed (the first
    ``roll.trigger.min_minutes_after_open`` minutes) and the short is triggered with no standing
    answer, run the roll policy once per ``roll.trigger.reevaluate_minutes`` as a dry run: the
    same decision and decision-time gate as ``evaluate_roll``, no approval queued, no card, no
    review. Records only: nothing here reaches an order. Never raises."""
    from src.execution.roll_pipeline import evaluate_roll

    key = pos.symbol
    try:
        reeval = cfg.roll.trigger.reevaluate_minutes
        mark_due = (
            t - state.last_mark.get(key, -math.inf) >= cfg.claude.facts.roll_mark_minutes * 60
        )
        dry_due = (
            not window_open
            and trigger is not None
            and t - state.last_dry.get(key, -math.inf) >= reeval * 60
        )
        if not (mark_due or dry_due):
            return
        standing = _decisions_sent_today(pos.symbol) & _STANDING
        if mark_due:
            state.last_mark[key] = t
            if trigger is None:
                trigger_state = "no_trigger"
            else:
                trigger_state = f"standing:{sorted(standing)[0]}" if standing else trigger
            roll_answers.record_mark(pos, quote, trigger_state, now=datetime.now(UTC))
        if not dry_due or standing or ib is None or key in state.inflight:
            return
        state.last_dry[key] = t
        if pos.con_id is not None and roll_answers.decided_since(
            pos.con_id, datetime.now(UTC) - timedelta(minutes=reeval)
        ):
            return
        state.inflight.add(key)
        try:
            live = pos.model_copy(update={"delta": quote.delta}) if pos.delta is None else pos
            decision, _ = await evaluate_roll(
                ib, live, chat_id=chat_id, ttl_minutes=cfg.approval.ttl_minutes, dry_run=True
            )
            roll_answers.record_decision(
                pos, decision, source="dry_run", approval_id=None, now=datetime.now(UTC)
            )
        finally:
            state.inflight.discard(key)
    except Exception:
        log.exception("roll: mark or dry run failed for %s", pos.symbol)


async def handle_roll_trigger(
    pos: PositionSnapshot,
    quote: OptionQuote,
    *,
    ib: IB | None,
    bot: Any,
    chat_id: str,
    cfg: Config,
    fund: FundamentalStats | None,
    state: RollEvalState,
    now: float | None = None,
) -> RollDecision | None:
    """Evaluate a breached (or ex-dividend-exposed) short and send the policy's decision card.

    Runs only inside the alert window, only when ``roll_policy.roll_trigger`` fires, and at most
    once per ``roll.trigger.reevaluate_minutes`` per position — a breach is re-checked while it
    holds rather than alerted once. ``defer`` decisions
    send nothing; any other decision is sent once per ET day per action/reason (a newly queued
    roll approval always gets its own card). Returns the decision, or None when nothing ran.

    Mastermind B1 Task 5: every RTH tick may also write the short's live mark, and the first
    minutes of the session run a card-less dry run (``_mark_and_dry_run``); every live evaluation
    writes its decision to ``roll_answers`` (``source="policy"``), ``defer`` included.
    """
    from src.execution.roll_pipeline import evaluate_roll
    from src.notify.formatters import format_roll_decision
    from src.strategies.roll_policy import roll_trigger

    window_open = _alert_window_open(cfg)
    if not window_open and minutes_since_open() is None:
        return None  # outside RTH: no mark and no evaluation, as before
    guard = bool(cfg.risk.get("events", {}).get("ex_dividend_assignment_guard", True))
    trigger = roll_trigger(pos, quote, fund, cfg.roll, ex_div_guard=guard, today=today_et())
    key = pos.symbol
    t = time_monotonic() if now is None else now
    await _mark_and_dry_run(
        pos,
        quote,
        trigger,
        ib=ib,
        cfg=cfg,
        state=state,
        window_open=window_open,
        chat_id=chat_id,
        t=t,
    )
    if not window_open or trigger is None:
        return None
    last = state.last_eval.get(key)
    if key in state.inflight or (
        last is not None and t - last < cfg.roll.trigger.reevaluate_minutes * 60
    ):
        return None
    state.last_eval[key] = t
    # An assign / hold / let-called-away answer stands for the rest of the day: re-reading it
    # every 30 minutes only flipped it on quote noise (NVDA 205P, 2026-11-05..12).
    if _decisions_sent_today(pos.symbol) & _STANDING:
        return None
    state.inflight.add(key)
    try:
        # get_positions carries no greeks; the policy compares the live delta.
        live = pos.model_copy(update={"delta": quote.delta}) if pos.delta is None else pos
        approval_id: int | None = None
        answer_id: int | None = None  # this decision's roll_answers row
        # Leveraged ETFs follow the same decision tree since 2026-10-14 (operator ruling: roll
        # where possible, else assign). Their 2× loss line stays in the approval service, which
        # now also tries a roll before buying back (profit_take.check_loss_exits).
        if ib is None:
            decision = RollDecision(action="defer", reason="broker_unavailable")
        else:
            decision, approval_id = await evaluate_roll(
                ib, live, chat_id=chat_id, ttl_minutes=cfg.approval.ttl_minutes
            )
            answer_id = roll_answers.record_decision(
                pos, decision, source="policy", approval_id=approval_id, now=datetime.now(UTC)
            )
        if decision.action == "defer":
            return decision
        dkey = _decision_key(decision, approval_id)
        if _decision_sent_today(pos.symbol, dkey):
            return decision
        review: RollReview | None = None
        auto = approval_id is not None and _approval_auto_approved(approval_id)
        x1: tuple[str, int] | None = None  # Claude's tap-only proposal on this card (X1)
        if cfg.claude.enabled:
            alert = RollAlert(
                position_symbol=pos.symbol,
                underlying=pos.underlying or pos.symbol,
                trigger=trigger,
                detail=decision.detail or decision.reason,
                current_delta=quote.delta,
                dte=quote.dte,
            )
            try:
                loop = asyncio.get_running_loop()
                call = await loop.run_in_executor(
                    None,
                    lambda: review_roll_call(
                        alert,
                        pos,
                        quote,
                        proposal=decision.detail,
                        **roll_review_context(pos, quote, fund),
                    ),
                )
                review = call.review
                # The call's stamp and fact snapshot, then the structured review beside the
                # decision it reviewed (Mastermind B1 Task 16): records only, never raising.
                outcome_id = review_outcomes.record(call, kind="roll", ref=pos.symbol)
                if review is not None:
                    review_id = roll_reviews.record(
                        position_symbol=pos.symbol,
                        con_id=pos.con_id,
                        answer_id=answer_id,
                        outcome_id=outcome_id,
                        policy_action=decision.action,
                        review=review,
                    )
                    x1 = _x1_proposal(pos, decision, review, call.backend, review_id, auto, cfg)
            except Exception:
                log.exception("Claude review failed for roll decision %s", pos.symbol)
        buttons_on = bool(getattr(cfg.monitor, "roll_execution_enabled", False))
        text = format_roll_decision(
            pos,
            quote,
            trigger,
            decision,
            max_rolls=cfg.roll.limits.max_rolls_per_chain,
            review=review,
            auto_approved=auto,
            x1=x1,
            x1_buttons=buttons_on,
        )
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="MarkdownV2",
                reply_markup=_decision_markup(decision, approval_id, pos, cfg, auto=auto, x1=x1),
            )
        except Exception:
            log.exception("Telegram send failed for roll decision %s", pos.symbol)
            return decision
        _persist_decision(pos, trigger, dkey, decision, approval_id)
        return decision
    except Exception:
        log.exception("roll: decision failed for %s", pos.symbol)
        return None
    finally:
        state.inflight.discard(key)


# ---------------------------------------------------------------------------
# Monitor class
# ---------------------------------------------------------------------------


class IntradayMonitor:
    """Subscribes to ib_async pendingTickersEvent for short option positions."""

    def __init__(
        self,
        ib: IB,
        bot: Any,
        chat_id: str,
        cfg: Config,
        executor: ThreadPoolExecutor,
    ) -> None:
        self._ib = ib
        self._bot = bot
        self._chat_id = chat_id
        self._cfg = cfg
        self._executor = executor
        # Maps OCC symbol (localSymbol) → (PositionSnapshot, subscribed Contract).
        # Storing the QUALIFIED Contract object used in reqMktData is required for
        # cancelMktData to actually cancel the right subscription — ib_async's ticker
        # bookkeeping keys on hash(contract), and Contract.__hash__ requires a conId
        # (fixed 2026-09-11: this used to store the freshly-built, UNQUALIFIED contract,
        # which made hash(contract) raise inside reqMktData itself, before any network
        # call — every subscription attempt failed silently).
        self._subscriptions: dict[str, tuple[PositionSnapshot, Any]] = {}
        # OCC symbol → the reqId of *this monitor's* streaming subscription. ib_async keeps one
        # Ticker per contract and maps it to only the latest reqId, so when anything else on
        # this connection briefly subscribes to the same contract (the roll-alert chain fetch
        # does) and cancels, the monitor's stream is orphaned and cancelMktData(contract) finds
        # "No reqId" — the line streamed until reconnect (2026-10-02: GOOGL $335P kept
        # returning Error 10197 for hours after it was closed). Cancel by our own reqId.
        self._req_ids: dict[str, int] = {}
        # OCC symbol → IV at entry (IV-spike baseline); underlying → fundamentals (ex-div).
        self._entry_iv: dict[str, float | None] = {}
        # OCC symbol → when the position was opened (alert-policy scope + entry DTE).
        self._opened_at: dict[str, datetime | None] = {}
        # OCC symbol → net entry credit per share (loss-line baseline); None for a leveraged
        # ETF (its loss exit closes instead of rolling) or a position with no fill on record.
        self._entry_credit: dict[str, float | None] = {}
        self._fund_stats: dict[str, FundamentalStats] = {}
        self._roll_state = RollEvalState()

    # ------------------------------------------------------------------
    # Subscription management — async, runs on the ib_async loop thread.
    # IB calls (positions, reqMktData, cancelMktData) are non-blocking and stay on
    # the loop; only the blocking yfinance fundamentals fetch is offloaded to a thread.
    # ------------------------------------------------------------------

    async def _on_reconnect(self) -> None:
        """Clear all subscription state then re-subscribe after a TWS reconnect.

        Without this clear, _refresh_subscriptions would find all symbols already in
        self._subscriptions (in-memory) and skip reqMktData — but ib.tickers() is
        empty on a fresh connection, so the check `not any(...)` would see all tickers
        missing and call reqMktData again, doubling every subscription.
        Clearing first makes the refresh behave identically to a cold start.
        """
        self._subscriptions.clear()
        self._req_ids.clear()
        self._entry_iv.clear()
        self._entry_credit.clear()
        self._opened_at.clear()
        await self._refresh_subscriptions()

    async def _maybe_write_snapshot(self, positions: list[PositionSnapshot]) -> None:
        """Write a portfolio snapshot if the interval has elapsed and the market is open.

        Called from _refresh_subscriptions with the positions it already fetched, so this
        adds an account fetch and a DB write, never a second get_positions call.

        NEVER RAISES. Every failure path logs and returns. The monitor's real job is
        firing roll/assignment alerts; writing a row for a web page is strictly
        secondary, and an exception escaping into _refresh_loop would kill the refresh
        task — silently stopping roll alerts for every position opened after that
        moment. That failure mode is pinned by tests/test_monitor_snapshot.py.
        """
        try:
            if not is_rth():
                return  # a monitor left running overnight writes nothing
            last = latest_capture_time()
            interval = self._cfg.market_data.portfolio_snapshot_interval_minutes
            if last is not None:
                age = datetime.now(UTC) - last
                if age < timedelta(minutes=interval):
                    return  # inside the interval; a refresh command's row counts too
            account = await asyncio.wait_for(
                get_account_snapshot_async(self._ib, self._cfg.secrets.ibkr_account),
                timeout=self._cfg.ibkr.connect_timeout_seconds,
            )
            save_portfolio_snapshot(account=account, positions=positions, source="monitor")
        except Exception:
            log.exception("Portfolio snapshot write failed — alerts unaffected")

    def _write_heartbeat(self) -> None:
        """Record that this refresh cycle completed and whether IBKR is connected.

        Read by GET /system/status (src/api/routers/system.py) to drive the "Intraday
        monitor" and "IBKR connection" rows on the web status card. set_setting never
        raises, so this cannot destabilise the refresh loop.
        """
        set_setting(MONITOR_HEARTBEAT_KEY, datetime.now(UTC).isoformat())
        set_setting(MONITOR_IBKR_CONNECTED_KEY, "true" if self._ib.isConnected() else "false")

    async def _refresh_subscriptions(self) -> None:
        """Load positions; subscribe to new short options, unsubscribe from closed ones."""
        loop = asyncio.get_running_loop()
        try:
            try:
                positions = get_positions(self._ib)
            except Exception:
                log.exception("Failed to load positions during subscription refresh")
                return

            active_symbols: set[str] = set()

            for pos in positions:
                if pos.sec_type != "OPT" or pos.position >= 0:
                    continue
                if pos.expiry is None or pos.strike is None or pos.right is None:
                    continue

                active_symbols.add(pos.symbol)

                already_subscribed = pos.symbol in self._subscriptions

                # Entry IV (IV-spike baseline) — load once per position; it doesn't change.
                if pos.symbol not in self._entry_iv:
                    self._entry_iv[pos.symbol] = _load_entry_iv(pos)
                # Retried while unknown: the fill/order can land after IBKR reports the position.
                if self._opened_at.get(pos.symbol) is None:
                    self._opened_at[pos.symbol] = _load_opened_at(pos)
                if self._entry_credit.get(pos.symbol) is None:
                    self._entry_credit[pos.symbol] = _load_entry_credit(pos)
                # Fundamentals (ex-div date) — cache once per underlying for the session.
                underlying = pos.underlying or pos.symbol
                if underlying not in self._fund_stats:
                    try:
                        # yfinance is blocking — keep it off the event loop.
                        self._fund_stats[underlying] = await loop.run_in_executor(
                            self._executor, get_fundamental_stats, underlying
                        )
                    except Exception:
                        log.exception("Failed to fetch fundamentals for %s", underlying)

                if already_subscribed:
                    # Update the position snapshot in-place, keeping the stored Contract.
                    old_pos, old_contract = self._subscriptions[pos.symbol]
                    self._subscriptions[pos.symbol] = (pos, old_contract)
                else:
                    # New position — qualify first, then subscribe and store the QUALIFIED
                    # Contract object so cancelMktData can use the same one later. An
                    # unqualified contract (conId=0) makes ib_async's own Contract.__hash__
                    # raise inside reqMktData's ticker bookkeeping, before any network call —
                    # every other reqMktData call site in this codebase qualifies first
                    # (executor._fetch_quote, roll_executor._fetch_leg, profit_take._quote_short).
                    try:
                        contract = build_option(
                            pos.underlying or pos.symbol,
                            pos.expiry,
                            pos.strike,
                            pos.right.value,
                        )
                        qualified = await qualify_options_async(self._ib, [contract])
                        if not qualified:
                            log.warning("Could not qualify contract for %s — skipping", pos.symbol)
                            continue
                        ticker = req_fresh_mkt_data(self._ib, qualified[0], "101", False, False)
                        self._subscriptions[pos.symbol] = (pos, qualified[0])
                        req_id = _mkt_data_req_id(self._ib, ticker)
                        if req_id:
                            self._req_ids[pos.symbol] = req_id
                        log.info("Subscribed market data: %s", pos.symbol)
                    except Exception:
                        log.exception("reqMktData failed for %s", pos.symbol)

            # Unsubscribe from positions that are no longer held
            for sym in list(self._subscriptions):
                if sym not in active_symbols:
                    old_pos, contract = self._subscriptions.pop(sym)
                    self._entry_iv.pop(sym, None)
                    self._opened_at.pop(sym, None)
                    self._entry_credit.pop(sym, None)
                    req_id = self._req_ids.pop(sym, None)
                    if contract is not None or req_id:
                        try:
                            _cancel_mkt_data(self._ib, contract, req_id)
                            log.info("Unsubscribed market data: %s", sym)
                        except Exception:
                            log.exception("cancelMktData failed for %s", sym)

            # Portfolio snapshot for the web layer — strictly secondary to the subscription
            # work above, and ordered after it deliberately: if this write is somehow slow,
            # the subscriptions are already correct. Never raises (see _maybe_write_snapshot).
            await self._maybe_write_snapshot(positions)
        finally:
            # Heartbeat for the web status card (GET /system/status) — written every cycle,
            # connected or not, and now even when this cycle's own work raised (e.g.
            # get_positions failing above and hitting the early return): a monitor that has
            # stopped reporting must never be mistaken, forever, for one with nothing yet to
            # report. Moved into this `finally` (final review fix #3, 2026-09-24) after a
            # live probe found the early return skipped the write entirely, leaving the
            # "Intraday monitor" status row stuck at its cold-start "unknown" reading no
            # matter how long the underlying failure persisted.
            self._write_heartbeat()

    # ------------------------------------------------------------------
    # Ticker event handler
    # ------------------------------------------------------------------

    async def _on_pending_tickers(self, tickers: Any) -> None:
        """Called by ib_async for every pendingTickersEvent batch."""
        for ticker in tickers:
            if ticker.contract is None:
                continue
            local_sym = (ticker.contract.localSymbol or "").strip()
            entry = self._subscriptions.get(local_sym)
            if entry is None:
                continue
            pos, _ = entry
            quote = _ticker_to_quote(ticker, pos)
            limits = {
                "delta_ceiling": self._cfg.monitor.delta_ceiling,
                "dte_threshold": self._cfg.monitor.dte_threshold,
                "manage_at_dte": self._cfg.monitor.manage_at_dte,
                "iv_spike_pct": self._cfg.monitor.iv_spike_pct,
                "ex_div_days_ahead": self._cfg.monitor.ex_div_days_ahead,
                "assignment_alert_delta": self._cfg.monitor.assignment_alert_delta,
                "assignment_alert_dte": self._cfg.monitor.assignment_alert_dte,
                "max_loss_multiple": float(
                    getattr(self._cfg.automation, "max_loss_multiple", 0.0) or 0.0
                ),
            }
            entry_iv = self._entry_iv.get(local_sym)
            fund_stats = self._fund_stats.get(pos.underlying or pos.symbol)
            opened_at = self._opened_at.get(local_sym)
            alerts = check_all(
                pos,
                quote,
                entry_iv=entry_iv,
                fund_stats=fund_stats,
                limits=limits,
                entry_dte=_entry_dte(pos, opened_at),
                entry_credit=self._entry_credit.get(local_sym),
            )
            if alerts:
                await fire_alerts(
                    alerts,
                    pos,
                    quote,
                    self._bot,
                    self._chat_id,
                    self._cfg,
                    self._executor,
                    ib=self._ib,
                    opened_at=opened_at,
                    fund=fund_stats,
                )
            # Roll decisions run as their own task: a targeted fetch takes seconds and must
            # not stall the tick stream. handle_roll_trigger gates on the window, the trigger,
            # the re-evaluation cadence and an in-flight set before it does anything.
            task = asyncio.create_task(
                handle_roll_trigger(
                    pos,
                    quote,
                    ib=self._ib,
                    bot=self._bot,
                    chat_id=self._chat_id,
                    cfg=self._cfg,
                    fund=fund_stats,
                    state=self._roll_state,
                )
            )
            self._roll_state.tasks.add(task)
            task.add_done_callback(self._roll_state.tasks.discard)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self, stop_event: asyncio.Event) -> None:
        """Subscribe to IB events and run until stop_event is set."""
        # Initial position load — IB calls run on the loop; yfinance is offloaded inside.
        await self._refresh_subscriptions()

        self._ib.pendingTickersEvent += self._on_pending_tickers

        poll_seconds = self._cfg.scheduler.intraday_poll_seconds

        async def _refresh_loop() -> None:
            while not stop_event.is_set():
                await asyncio.sleep(poll_seconds)
                await self._refresh_subscriptions()

        refresh_task = asyncio.create_task(_refresh_loop())
        log.info("Intraday monitor running (refresh every %ds)", poll_seconds)

        try:
            await stop_event.wait()
        finally:
            refresh_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await refresh_task
            self._ib.pendingTickersEvent -= self._on_pending_tickers
            log.info("Intraday monitor stopped")


# ---------------------------------------------------------------------------
# Process entrypoint
# ---------------------------------------------------------------------------


async def run(stop_event: asyncio.Event | None = None) -> None:
    """Connect to IBKR, start the monitor, block until stopped."""
    cfg = get_config()
    init_db()

    mode = "LIVE" if cfg.is_live else "PAPER"
    log.warning(
        "=" * 60 + "\n  INTRADAY MONITOR  |  mode=%s  port=%s  clientId=%s\n" + "=" * 60,
        mode,
        cfg.ibkr_port,
        cfg.ibkr.client_ids.get("monitor", 12),
    )

    token = cfg.secrets.telegram_bot_token
    chat_id = cfg.secrets.telegram_chat_id
    if not token or not chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")

    from src.notify.robust_bot import RobustBot as Bot

    ib = IB()
    try:
        await connect_with_retry(
            ib,
            cfg.ibkr.host,
            cfg.ibkr_port,
            cfg.ibkr.client_ids.get("monitor", 12),
            timeout=cfg.ibkr.connect_timeout_seconds,
            label="monitor",
        )
    except Exception:
        log.exception("IBKR connection failed — monitor cannot start")
        raise

    if stop_event is None:
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop_event.set)

    async with Bot(token=token) as bot:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="monitor") as executor:
            monitor = IntradayMonitor(ib, bot, chat_id, cfg, executor)
            # Keep the long-lived connection alive across TWS drops; on reconnect, re-subscribe
            # market data so the monitor doesn't go silently blind.
            reconnect = AutoReconnect(
                ib,
                cfg.ibkr.host,
                cfg.ibkr_port,
                cfg.ibkr.client_ids.get("monitor", 12),
                market_data_type=cfg.ibkr.market_data_type,
                on_reconnect=monitor._on_reconnect,
                label="monitor",
            )
            try:
                await monitor.start(stop_event)
            finally:
                reconnect.stop()
                ib.disconnect()
                log.info("IBKR monitor connection closed")
