"""Approval-to-execution bridge: polls QUEUED OrderRows and drives execution.

Called periodically from the approval_service daemon (clientId 14).
Two-phase design:
  Phase 1 (sync)  — classify every QUEUED order: expire TTL, defer off-hours,
                    cancel if re-validation fails, collect IDs to execute.
  Phase 2 (async) — call executor.execute_candidate for each approved order.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from ib_async import IB
from sqlalchemy import ColumnElement, func
from sqlalchemy.orm import Session
from telegram import Bot

from src.analytics.fundamentals import get_fundamental_stats
from src.claude.memory import EXPIRED, RISK_REJECTED, record_outcome
from src.common import plan_view
from src.common.config import (
    get_cc_timing_cfg,
    get_claude_cut_cfg,
    get_config,
    get_leveraged_sizing_cfg,
    get_regime_cfg,
)
from src.common.envelope_types import EnvelopeRoom, ShockInputs
from src.common.market_hours import is_rth, today_et
from src.common.schemas import (
    AccountSnapshot,
    ApprovalStatus,
    OrderState,
    PositionSnapshot,
    SizingContext,
    Strategy,
    TradeCandidate,
    Verdict,
)
from src.data.factory import get_price_provider
from src.engine import premium_trial, vrp_lane
from src.engine.regime_limits import (
    claude_cut,
    hard_max_contracts,
    per_trade_cap,
    scaled_budget_fit,
    sizing_note,
    trim_for_send,
)
from src.engine.risk_engine import validate_candidates
from src.execution.circuit_breakers import (
    evaluate_breakers,
    evaluate_escalation,
    evaluate_slow_breaker,
    remaining_entry_allowance,
)
from src.execution.executor import execute_candidate
from src.ibkr.portfolio import get_account_snapshot_async, get_positions
from src.regime.actions import link_order, record_action, record_envelope_verdicts
from src.regime.context import build_sizing_context
from src.regime.refresh import refresh_regime_cached
from src.storage import plan_caps
from src.storage.db import session_scope
from src.storage.models import ApprovalRow, CandidateRow, OrderRow
from src.storage.orders import working_short_call_contracts, working_stock_sell_shares
from src.storage.system_settings import (
    HaltNotStored,
    get_halt_source,
    get_setting,
    is_halted,
    set_halted,
    set_setting,
)
from src.strategies.covered_call import uncovered_call_capacity

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

# The ET day (ISO date) on which the operator was last told that new puts and calls are on hold
# because the sizing settings could not be read: one alert a day, not one per ~30 s poll. Kept in
# `system_settings`, the trading side's own store (nothing here depends on the news database).
SIZING_CONFIG_ALERT_KEY = "sizing_config_alert_day"


def _one_line(exc: BaseException, limit: int = 300) -> str:
    """An exception's text on one line (a validation error spans several), cut to *limit*."""
    text = " ".join(str(exc).split()) or type(exc).__name__
    return text if len(text) <= limit else text[: limit - 1] + "…"


def sizing_config_errors() -> list[str]:
    """What is wrong with the four typed blocks the sizing path reads, in plain words.

    ``regime:``, ``leveraged_sizing:``, ``cc_timing:`` and ``claude_cut:`` of
    ``config/risk_limits.yaml``: each is parsed on every use and raises on a mistyped key, a
    bound outside its range or a guard at or below its strategy's ``delta_min``. Returns one
    ``"<block>: <problem>"`` line per block that does not load (empty when all four do).
    """
    errors: list[str] = []
    for name, getter in (
        ("regime", get_regime_cfg),
        ("leveraged_sizing", get_leveraged_sizing_cfg),
        ("cc_timing", get_cc_timing_cfg),
        ("claude_cut", get_claude_cut_cfg),
    ):
        try:
            getter()
        except Exception as exc:
            errors.append(f"{name}: {_one_line(exc)}")
    return errors


def _sizing_hold_text(detail: str, *, config: bool) -> str:
    """The Telegram text: new puts and calls are on hold, rolls and closes keep working."""
    cause = (
        f"The market-regime settings in config/risk_limits.yaml are invalid ({detail})."
        if config
        else f"The send-time sizing limits could not be built ({detail})."
    )
    fix = (
        "Fix the setting and restart the trading service."
        if config
        else "It is retried on every order poll."
    )
    return (
        f"⚠️ New cash-secured puts and covered calls are on hold. {cause} "
        "Queued rolls keep going, and profit-takes and loss exits are not affected. "
        f"{fix} This alert repeats at most once a day."
    )


async def _alert_sizing_hold(
    bot: Bot, chat_id: str, text: str, today: str, *, force: bool = False
) -> bool:
    """Send *text* once per ET day (*force* sends it regardless); True when it went out.

    The day is remembered only after the send succeeded, so a Telegram outage is retried on the
    next poll rather than silently swallowing the day's one alert.
    """
    if not force and get_setting(SIZING_CONFIG_ALERT_KEY) == today:
        return False
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        log.exception("Failed to send the sizing-configuration alert")
        return False
    set_setting(SIZING_CONFIG_ALERT_KEY, today)
    return True


async def check_sizing_config_at_startup(bot: Bot, chat_id: str) -> list[str]:
    """Validate the typed sizing blocks when the approval service starts; never raises.

    A bad block is logged critical and announced (the same alert the order poll sends), but the
    service still starts: refusing to start would also stop profit-takes and loss exits, which
    never read these blocks. Returns the problems found (empty when the blocks load). A startup
    alert is sent whatever was sent earlier today (the operator has just restarted, perhaps to fix
    it) and counts as the day's alert, so the first poll does not repeat it.
    """
    # The premium trial's block holds nothing: a bad one only switches the trial off. Say so.
    try:
        problem = premium_trial.config_error()
        if problem is not None:
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    "⚠️ The premium_trial settings in config/risk_limits.yaml are invalid "
                    f"({problem}). The trial is off; puts and calls otherwise run as normal. "
                    "Fix the setting and restart the trading service."
                ),
            )
    except Exception:
        log.exception("Start-up check of the premium trial settings failed")
    # Likewise the robust-RV lane's block: a bad one switches only the lane off.
    try:
        problem = vrp_lane.config_error()
        if problem is not None:
            await bot.send_message(
                chat_id=chat_id,
                text=(
                    "⚠️ The income.vrp_lane settings in config/risk_limits.yaml are invalid "
                    f"({problem}). The lane is off; puts and calls otherwise run as normal. "
                    "Fix the setting and restart the trading service."
                ),
            )
    except Exception:
        log.exception("Start-up check of the VRP lane settings failed")
    try:
        errors = sizing_config_errors()
        if not errors:
            return []
        detail = "; ".join(errors)
        log.critical(
            "Invalid market-regime sizing settings: %s. New puts and calls are held until it is "
            "fixed; the service keeps running so closes, profit-takes, loss exits and rolls work.",
            detail,
        )
        today = datetime.now(UTC).astimezone(_ET).date().isoformat()
        await _alert_sizing_hold(
            bot, chat_id, _sizing_hold_text(detail, config=True), today, force=True
        )
        return errors
    except Exception:
        log.exception("Start-up check of the sizing settings failed")
        return []


def _load_candidate(session: Session, order_row: OrderRow) -> TradeCandidate | None:
    """Load the candidate to execute, preferring the frozen approval snapshot (N2a).

    The OrderRow carries the exact payload that was approved. We execute that — never the
    latest CandidateRow payload, which a 15-min re-scan may have mutated (different contracts
    or premium) between approval and this execution pass. Legacy orders created before the
    freeze have no snapshot; those fall back to the CandidateRow.
    """
    if order_row.snapshot:
        return TradeCandidate.model_validate(order_row.snapshot)
    row = (
        session.query(CandidateRow)
        .filter(CandidateRow.candidate_id == order_row.candidate_id)
        .first()
    )
    if row is None:
        return None
    return TradeCandidate.model_validate(row.payload)


def _send_context(now: datetime, positions: list[PositionSnapshot]) -> SizingContext | None:
    """The sizing context for the send-time re-gate: the regime as it is *now*.

    Refreshes the regime through a short cache (a regime that escalated between the card and this
    poll is seen here; a change found now is persisted unsent and announced by the next scan) and
    builds a ``for_send=True`` context, which counts today's already-sent CSPs but not the queued
    orders that are the batch being validated. No bars are fetched here, so what the card knew
    about each name is carried over from its frozen snapshot: a leveraged ETF whose card was cut
    under the stressed tier stays in that tier (the tier can tighten between card and send, never
    loosen), and the live spot of every name under the scale-in ladder is read once for the
    gate's ladder re-check (ruling 48). Reads the database in its own session and the price
    provider outside it, so it is called *before* the write session below is opened.
    """
    try:
        refresh_regime_cached(now)
    except Exception:
        log.warning("send-time regime refresh failed — using the last known regime", exc_info=True)
    triggers: dict[str, list[str]] = {}
    ladder_names: set[str] = set()
    with session_scope() as session:
        ctx = build_sizing_context(now=now, session=session, for_send=True, positions=positions)
        if ctx is None:
            return None
        rows = session.query(OrderRow.snapshot).filter(OrderRow.state == OrderState.QUEUED).all()
    for (snap,) in rows:
        if not isinstance(snap, dict) or snap.get("strategy") != Strategy.CASH_SECURED_PUT.value:
            continue
        note = snap.get("sizing") or {}
        symbol = str(snap.get("underlying", ""))
        if note.get("leverage_tier") == "stressed":
            triggers[symbol] = ["snapshot_stressed"]
        if note.get("scale_in"):
            ladder_names.add(symbol)
    spots: dict[str, float] = {}
    if ladder_names:
        provider = get_price_provider()
        for symbol in sorted(ladder_names):
            try:
                price = provider.get_last_price(symbol)
            except Exception:
                price = None
            if price:
                spots[symbol] = float(price)
    return ctx.model_copy(
        update={"name_triggers": {**ctx.name_triggers, **triggers}, "spot_at_send": spots}
    )


def _trim_to_regime(
    session: Session,
    order_row: OrderRow,
    candidate: TradeCandidate,
    sizing: SizingContext,
    hard_max: int,
    account: AccountSnapshot,
    positions: list[PositionSnapshot],
) -> tuple[TradeCandidate, str | None]:
    """Trim a queued CSP down to what the regime allows *now*; returns ``(candidate, note)``.

    The regime can escalate, a budget can shrink and a floor can be used up between the card and
    this send. Unlike the gate (which rejects rather than trims) this only ever *reduces* the
    order, which can only reduce exposure; a candidate the regime now allows nothing of
    (a result of zero) is left as it is for the gate to refuse with the regime's own reason.
    The trimmed order replaces the frozen snapshot, and the trim is recorded once per day.
    """
    if candidate.strategy != Strategy.CASH_SECURED_PUT:
        return candidate, None
    fit = scaled_budget_fit(candidate, sizing, account, positions)
    n = trim_for_send(candidate, sizing, hard_max, fit)
    old = candidate.contracts
    if not 0 < n < old:
        return candidate, None
    cap = per_trade_cap(sizing, candidate.underlying, hard_max)
    fresh = sizing_note(sizing, candidate.underlying, old, hard_max)
    budget_bound = fit is not None and fit < min(old, cap)
    kind = "escalation_trim"
    if fresh is not None and not budget_bound and fresh.ceiling_kind == "leveraged_ceiling":
        kind = "leveraged_ceiling"
        text = (
            f"trimmed {old} -> {n} by the size limit for a leveraged ETF "
            f"({fresh.leverage}x, {fresh.leverage_tier})"
        )
    elif fresh is not None:
        suffix = ": budget" if budget_bound else ""
        text = (
            f"trimmed {old} -> {n} by the market regime ({fresh.regime_index} "
            f"{fresh.regime.value}{suffix})"
        )
    else:  # pragma: no cover - a CSP with a context always has a note
        text = f"trimmed {old} -> {n} by the market regime"
    update: dict[str, object] = {"contracts": n, "collateral": candidate.strike * n * 100}
    if fresh is not None:
        base = candidate.sizing or fresh
        update["sizing"] = base.model_copy(
            update={
                "regime": fresh.regime,
                "regime_index": fresh.regime_index,
                "per_trade_cap": fresh.per_trade_cap,
                "budget_multiplier": fresh.budget_multiplier,
                "leverage": fresh.leverage,
                "leverage_tier": fresh.leverage_tier,
                "ceiling_kind": fresh.ceiling_kind,
            }
        )
    trimmed = candidate.model_copy(update=update)
    order_row.snapshot = trimmed.model_dump(mode="json")
    record_action(
        cand=trimmed,
        kind=kind,
        deterministic=old,
        sent=n,
        reason=text,
        order_id=order_row.id,
        session=session,
    )
    return trimmed, text


def _trim_to_plan(
    session: Session, order_row: OrderRow, candidate: TradeCandidate, today: date
) -> tuple[TradeCandidate, str | None]:
    """The plan's cap re-read at send time (Mastermind B2 Task 6; spec §12): returns
    ``(candidate, note)``.

    Only an auto-opened CSP whose frozen ``plan_input`` is ``record`` or ``apply`` is read
    (``plan_view.csp_cap``; a roll, a call and a human-tapped card are ``off``). The cap is
    charged against what the name already opened today, this order left out. Every read writes
    the ``send`` row of the availability log. Only ``apply`` changes the order, and only
    downward (``claude_cut``): fewer contracts replace the frozen snapshot; zero cancels the
    order. The sizing action is recorded as the queue-time cut is. Never raises: a failed read
    leaves the order as it is.
    """
    if (
        candidate.plan_input == "off"
        or candidate.strategy != Strategy.CASH_SECURED_PUT
        or candidate.roll_from is not None
    ):
        return candidate, None
    name = candidate.underlying.upper()
    try:
        item = plan_view.csp_cap(name)
        room: int | None = None
        if item is not None and item.cap is not None:
            used = plan_caps.opened_today(session, [name], today, exclude=[order_row.id])
            room = max(0, item.cap - used.get(name, 0))
        old = candidate.contracts
        n = claude_cut(old, None, None, plan_cap=room, plan_backend="cli" if item else None)
        apply = candidate.plan_input == "apply" and n < old
        with session.begin_nested():
            plan_caps.record(
                plan_caps.PlanCapRecord(
                    day=today,
                    phase="send",
                    candidate_id=candidate.candidate_id,
                    underlying=name,
                    deterministic=old,
                    plan_stance=item.stance if item is not None else None,
                    plan_cap=item.cap if item is not None else None,
                    plan_room=room,
                    brief_id=item.brief_id if item is not None else None,
                    review_backend=None,
                    review_cut=old,
                    with_plan=n,
                    applied=apply,
                    why=(candidate.plan_input_why or "rung_r0") if n < old and not apply else None,
                ),
                session,
            )
    except Exception:
        log.warning("plan cap at send: unreadable for order_id=%s", order_row.id, exc_info=True)
        return candidate, None
    if not apply or item is None:
        return candidate, None
    text = f"the plan's cap read at send time ({item.stance}, brief {item.brief_id}): {old} -> {n}"
    trimmed = candidate.model_copy(
        update={"contracts": n, "collateral": candidate.strike * n * 100}
    )
    record_action(
        cand=candidate,
        kind="claude_cut",
        deterministic=old,
        sent=n,
        reason=text,
        order_id=order_row.id,
        session=session,
    )
    if n == 0:
        order_row.state = OrderState.CANCELLED
        order_row.detail = text
    else:
        order_row.snapshot = trimmed.model_dump(mode="json")
    return trimmed, text


def _persist_gate_tags(
    session: Session,
    order_row: OrderRow,
    candidate: TradeCandidate,
    sizing: SizingContext | None,
) -> None:
    """Write the batch gate's in-place ``sizing`` tags back to the order's frozen snapshot.

    The send-time gate tags each accepted put (``floor_lot``, ``bottoming``, ``scale_in``,
    ``vrp_waived``) on the in-memory candidate only; the day's counts
    (`regime/context.floor_lots_counted`, `csp_opens_counted`) read the order's snapshot. Without
    this write a card that first becomes a guaranteed-floor lot at send time was never counted, so
    the next poll's floor was unused and the floor's daily limit could be exceeded up to the daily
    limit. Only the ``sizing`` note is rewritten, from the candidate the gate tagged: contract
    count, strike, price and every other frozen field are left as they were, and the tags the gate
    deliberately keeps (the name-level ``bottoming`` tag and the frozen zone) come through
    unchanged.

    A lot that took the floor is also recorded (`regime_floor_lot`; the same card and day is one
    row, so a lot the scan already recorded is updated and linked, not doubled). Its note's regime
    fields are refreshed to the regime in force *now* first (as the send-time trim does): the card
    may have been made under a calmer one, and the lot took the floor under this one.
    """
    if candidate.sizing is None:
        return
    if candidate.sizing.floor_lot and sizing is not None:
        fresh = sizing_note(sizing, candidate.underlying, candidate.contracts, hard_max_contracts())
        if fresh is not None:
            candidate.sizing = candidate.sizing.model_copy(
                update={
                    "regime": fresh.regime,
                    "regime_index": fresh.regime_index,
                    "per_trade_cap": fresh.per_trade_cap,
                    "budget_multiplier": fresh.budget_multiplier,
                }
            )
    note = candidate.sizing.model_dump(mode="json")
    snap = dict(order_row.snapshot or {})
    if snap.get("sizing") != note:
        snap["sizing"] = note
        order_row.snapshot = snap  # a new dict: SQLAlchemy does not see an in-place JSON edit
    if candidate.sizing.floor_lot:
        record_action(
            cand=candidate,
            kind="regime_floor_lot",
            deterministic=candidate.contracts,
            sent=candidate.contracts,
            reason=(
                f"guaranteed floor lot under {candidate.sizing.regime_index} "
                f"{candidate.sizing.regime.value}"
            ),
            order_id=order_row.id,
            session=session,
        )


async def _send_envelope(
    ib: IB, account: AccountSnapshot, positions: list[PositionSnapshot]
) -> tuple[EnvelopeRoom, ShockInputs] | None:
    """The risk envelope at send time (risk-envelope Task 19; H7, Q4): the fresh positions with
    every option repriced at its **live** IBKR model IV (``live_option_ivs`` on this connection,
    at most ten lines at a time), the value book's holdings, the glide's limits for today.

    None when the ``envelope_enforce`` switch is off, or when the measurement fails (logged): the
    gate then refuses every opening put while the switch is on (fail closed). A missing live IV
    is not a failure here: it leaves the room unmeasured and the gate refuses
    ``envelope_unmeasured``. Reads the database and IBKR before the write session opens.
    """
    from src.storage.envelope_switches import enforce_mode

    if enforce_mode() == "off":
        return None
    try:
        from src.analytics.shock_inputs import build_inputs
        from src.common.books import les_by_name_for_envelope, value_exposure
        from src.common.market_hours import today_et
        from src.engine.envelope import room as envelope_room
        from src.ibkr.live_iv import live_option_reads

        exposure = value_exposure()
        value_by_name = dict(exposure.by_name) if exposure.active and exposure.readable else {}
        live = await live_option_reads(ib, positions)
        inputs = await asyncio.to_thread(
            build_inputs,
            positions,
            nlv=account.net_liquidation,
            value_by_name=value_by_name,
            les_by_name=les_by_name_for_envelope(),
            ivs=live.ivs,
            spots=live.spots,  # the live underlying, not a stale stored close
        )
        # a send-time measurement never starts the glide: only the scan's live one does
        return envelope_room(inputs, today=today_et(), may_start=False), inputs
    except Exception:
        log.exception("send-time risk envelope could not be measured; puts fail closed when on")
        return None


def _queued_csp_count() -> int:
    """QUEUED orders whose frozen snapshot is a cash-secured put."""
    with session_scope() as s:
        return int(
            s.query(OrderRow)
            .filter(
                OrderRow.state == OrderState.QUEUED,
                func.json_extract(OrderRow.snapshot, "$.strategy")
                == Strategy.CASH_SECURED_PUT.value,
            )
            .count()
        )


def _is_roll_order() -> ColumnElement[bool]:
    """SQL predicate: the order's frozen snapshot is a roll candidate."""
    return func.json_extract(OrderRow.snapshot, "$.strategy") == Strategy.ROLL.value


def _aware(dt: datetime) -> datetime:
    """SQLite strips tzinfo on read-back; treat a stored datetime as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _earnings_for_queue(
    now: datetime, *, rolls_only: bool, defer_all: bool
) -> dict[str, date | None]:
    """The fresh next-earnings date of every name the pass is about to re-validate.

    ``get_fundamental_stats`` opens its own sessions (and may fetch over the network), so it is
    read here, before the pass's write session opens, never inside it (audit A3-F04: a second
    session's write waits out SQLite's 30 s busy timeout on the first's lock, on the event
    loop). Only orders the pass will actually re-validate are looked at: a missing or expired
    approval is cancelled, and every order is deferred outside regular trading hours.
    """
    if defer_all:
        return {}
    with session_scope() as s:
        q = s.query(OrderRow).filter(OrderRow.state == OrderState.QUEUED)
        if rolls_only:
            q = q.filter(_is_roll_order())
        names: set[str] = set()
        for order_row in q.all():
            approval = s.get(ApprovalRow, order_row.approval_id)
            if approval is None or not approval.expires_at or _aware(approval.expires_at) < now:
                continue
            candidate = _load_candidate(s, order_row)
            if candidate is not None:
                names.add(candidate.underlying)
    return {name: get_fundamental_stats(name).next_earnings for name in sorted(names)}


async def run_breaker_check(
    ib: IB,
    bot: Bot,
    chat_id: str,
    *,
    account: AccountSnapshot | None = None,
    positions: list[PositionSnapshot] | None = None,
) -> str | None:
    """Evaluate the daily-loss and drawdown legs; trip the kill switch and say so on a breach.

    Returns the breach reason (the halt is set and the operator told), or None. Called by every
    order-processing pass **and once per intraday cycle** (audit A4-F06 / A3-F13): the legs used
    to run only when an order was queued, so a breach on a quiet day raised no halt and no alert
    until something happened to be queued. *account* and *positions* are passed by a caller that
    has already fetched them (the order pass); otherwise they are read here from *ib*. Raises
    when the fetch fails: a caller that must go on catches it.
    """
    if account is None or positions is None:
        managed = ib.managedAccounts()
        acct = get_config().secrets.ibkr_account or (managed[0] if managed else "")
        account = await get_account_snapshot_async(ib, acct)
        positions = get_positions(ib)
    reason = evaluate_breakers(positions, account.net_liquidation)
    if reason is None:
        return None
    stored = True
    try:
        set_halted(True, reason, source="breaker")
    except HaltNotStored:
        # The breach stands and this pass still stops (the caller returns on a reason), but the
        # halt is not in the store: the next poll re-measures and tries again. Say so loudly.
        stored = False
        log.critical("Circuit breaker tripped — %s — but the halt was NOT stored.", reason)
    else:
        log.critical("Circuit breaker tripped — %s. Execution halted.", reason)
    from src.notify.formatters import format_breaker_halt

    text = format_breaker_halt(reason)
    if not stored:
        text += (
            "\n\n⚠️ The halt was NOT stored (the database write failed): other processes are not "
            "halted. It is retried on the next poll; send /halt to be sure."
        )
    # The main chat, and the scan thread where every skipped cycle now shows (2026-10-12:
    # the main-chat alert alone was missed and the scans stopped for the session).
    scan_thread = get_config().secrets.telegram_thread_scan
    for thread in [None, *([int(scan_thread)] if scan_thread else [])]:
        try:
            await bot.send_message(chat_id=chat_id, message_thread_id=thread, text=text)
        except Exception:
            log.exception("Failed to send circuit-breaker halt notification")
    return reason


async def process_queued_orders(ib: IB, bot: Bot, chat_id: str) -> None:
    """Pick up QUEUED orders, TTL-expire stale ones, re-validate, and execute.

    Designed to be called periodically (e.g. every 30 s) from a background task.
    All synchronous DB and IB work is done in Phase 1 before any async executor
    calls so the DB session is never held open across awaits.
    """
    cfg = get_config()
    now = datetime.now(UTC)

    # ------------------------------------------------------------------ #
    # Kill switch: when halted, transmit nothing. Orders stay QUEUED and  #
    # resume when /resume is sent (or TTL-expire). (SYSTEM_REVIEW Phase 2) #
    # ------------------------------------------------------------------ #
    # A circuit-breaker halt still lets QUEUED rolls through (2026-10-15): the breaker trips on
    # the move that breaches shorts, and a roll swaps a short for another of the same size —
    # no new exposure. Every roll goes through the same re-gate and send-time checks below. An
    # operator /halt blocks them like everything else.
    rolls_only = False
    if is_halted():
        if get_halt_source() == "breaker":
            with session_scope() as _s:
                rolls_only = bool(
                    _s.query(OrderRow)
                    .filter(OrderRow.state == OrderState.QUEUED, _is_roll_order())
                    .count()
                )
        if not rolls_only:
            log.warning("Execution halted (kill switch engaged) — skipping order processing")
            return
        log.info("Circuit-breaker halt: processing queued roll orders only")

    # ------------------------------------------------------------------ #
    # Fast check: any QUEUED orders at all?                                #
    # ------------------------------------------------------------------ #
    with session_scope() as _s:
        count = _s.query(OrderRow).filter(OrderRow.state == OrderState.QUEUED).count()
    if not count:
        return

    # ------------------------------------------------------------------ #
    # Fetch IBKR data BEFORE opening the write session so we never hold   #
    # the SQLite write lock across a slow TWS network call (~30 s max).   #
    # ------------------------------------------------------------------ #
    try:
        managed = ib.managedAccounts()
        acct = cfg.secrets.ibkr_account or (managed[0] if managed else "")
        account_snap = await get_account_snapshot_async(ib, acct)
        positions = get_positions(ib)
    except Exception:
        log.exception("Could not fetch account data from IB — skipping execution pass")
        return

    # ------------------------------------------------------------------ #
    # Circuit breaker: auto-trip the kill switch on a mark-to-market daily #
    # loss or a drawdown from the high-water mark, then stop. (D3 fixes    #
    # the old cashflow-based breaker, which read a drawdown as a profit    #
    # on a day the system sold premium.) (SYSTEM_REVIEW Phase 2)           #
    # ------------------------------------------------------------------ #
    with session_scope() as _s:
        cap_remaining = remaining_entry_allowance(_s)
    # Already halted (rolls-only pass): the breaker has nothing left to trip. A trip sets the
    # halt and tells the operator inside `run_breaker_check` (the intraday loop calls it too).
    reason = (
        None
        if rolls_only
        else await run_breaker_check(ib, bot, chat_id, account=account_snap, positions=positions)
    )
    # The slow drawdown breaker (Task 22) is not a halt: a trip shrinks the CSP budget and stops
    # the spreads book, and this pass goes on. It notifies once, on the call that trips it.
    slow_notice = evaluate_slow_breaker(account_snap.net_liquidation)
    # P5 (b) escalation (Run 2 foundations Task 19, paper only): evaluated beside it; a change of
    # state is notified once and the Rules Engine reads the state on every put it gates.
    escalation_notice = evaluate_escalation(account_snap.net_liquidation)
    if escalation_notice is not None:
        log.critical("%s", escalation_notice)
        try:
            await bot.send_message(chat_id=chat_id, text=escalation_notice)
        except Exception:
            log.exception("Failed to send the escalation notification")
    if slow_notice is not None:
        log.critical("%s", slow_notice)
        for thread in [
            None,
            *([int(cfg.secrets.telegram_thread_scan)] if cfg.secrets.telegram_thread_scan else []),
        ]:
            try:
                await bot.send_message(chat_id=chat_id, message_thread_id=thread, text=slow_notice)
            except Exception:
                log.exception("Failed to send the slow-breaker notification")
    if reason is not None:
        return

    # The send-time sizing context is built here, before the write session below opens (like the
    # IBKR fetches above, it must not hold the SQLite write lock). If it cannot be built (a bad
    # typed config block, say) every cash-secured put and covered call stays QUEUED and is
    # retried next poll, never sent without the regime's limits; queued ROLLS still go, as the
    # circuit-breaker pass sends them (no sizing context: the regime never touches a roll, and a
    # defensive roll must not wait on a config typo). One Telegram alert a day says so.
    try:
        sizing = await asyncio.to_thread(_send_context, now, positions)
    except Exception as exc:
        log.exception(
            "Could not build the send-time sizing context — sending queued rolls only; "
            "puts and calls stay queued"
        )
        sizing = None
        rolls_only = True
        problems = sizing_config_errors()
        await _alert_sizing_hold(
            bot,
            chat_id,
            _sizing_hold_text("; ".join(problems) or _one_line(exc), config=bool(problems)),
            now.astimezone(_ET).date().isoformat(),
        )

    # The risk envelope at send time (Task 19): built only when a cash-secured put is queued,
    # before the write session opens (it reads live IV on this connection). The batch gate below
    # tests every queued put against it; the executor re-tests each at its fresh quote's IV.
    send_envelope: tuple[EnvelopeRoom, ShockInputs] | None = None
    if not rolls_only and _queued_csp_count():
        send_envelope = await _send_envelope(ib, account_snap, positions)

    # ------------------------------------------------------------------ #
    # Phase 1: synchronous classification                                  #
    # ------------------------------------------------------------------ #
    to_execute: list[tuple[int, TradeCandidate]] = []
    # Outcome records for the claude-memory ledger: each opens its own session, so they are
    # collected here and written after the write session below has closed (audit A3-F04).
    outcomes: list[tuple[str, str]] = []
    earnings_by_name = _earnings_for_queue(
        now,
        rolls_only=rolls_only,
        defer_all=bool(cfg.execution.transmit_only_in_rth and not is_rth()),
    )
    # Notifications to send in Phase 2 (can't await inside the session block).
    notify_msgs: list[str] = []
    # Thread-58 failure notifications: (order_id, candidate, reason).
    thread58_failures: list[tuple[int, TradeCandidate | None, str]] = []

    with session_scope() as session:
        queued_q = session.query(OrderRow).filter(OrderRow.state == OrderState.QUEUED)
        if rolls_only:
            queued_q = queued_q.filter(_is_roll_order())
        queued = queued_q.all()
        if not queued:
            return

        log.info("Processing %d QUEUED order(s)", len(queued))

        # First pass: expire/defer/load. Survivors go to a batch re-validation so the
        # cumulative budgets (per-ticker / sector / CSP collateral / buying power) are
        # enforced ACROSS all pending orders, not one-at-a-time (which is cumulative-blind:
        # N same-ticker orders would each pass against current positions alone).
        pending: list[tuple[OrderRow, TradeCandidate]] = []
        for order_row in queued:
            approval = session.get(ApprovalRow, order_row.approval_id)

            # Missing expires_at is treated as expired — an approval with no TTL
            # could persist indefinitely and execute a stale order days later.
            if approval is None or not approval.expires_at:
                log.error(
                    "Approval %s has no expires_at — cancelling order_id=%s",
                    order_row.approval_id,
                    order_row.id,
                )
                order_row.state = OrderState.CANCELLED
                order_row.detail = "Approval missing TTL"
                notify_msgs.append(
                    f"Order CANCELLED: approval for {order_row.candidate_id[:12]} is missing "
                    f"TTL (order_id={order_row.id}). Please re-scan."
                )
                continue

            if _aware(approval.expires_at) < now:
                log.info(
                    "Expiring stale approval=%s candidate=%s",
                    order_row.approval_id,
                    order_row.candidate_id,
                )
                approval.status = ApprovalStatus.EXPIRED
                order_row.state = OrderState.CANCELLED
                order_row.detail = "TTL expired"
                outcomes.append((order_row.candidate_id, EXPIRED))
                tc: TradeCandidate | None = None
                if order_row.snapshot:
                    try:
                        tc = TradeCandidate.model_validate(order_row.snapshot)
                    except Exception:
                        pass
                thread58_failures.append((order_row.id, tc, "TTL expired — order not placed"))
                continue

            if cfg.execution.transmit_only_in_rth and not is_rth():
                log.debug("Outside RTH — deferring order_id=%s", order_row.id)
                continue

            candidate = _load_candidate(session, order_row)
            if candidate is None:
                log.error(
                    "Candidate %s not found in DB — cancelling order_id=%s",
                    order_row.candidate_id,
                    order_row.id,
                )
                order_row.state = OrderState.CANCELLED
                order_row.detail = "Candidate not found"
                continue

            # Recompute DTE from the stored expiry so a Friday-scanned trade
            # processed Monday has an accurate DTE at re-validation time.
            today = datetime.now(_ET).date()
            fresh_dte = (candidate.expiry - today).days

            # Re-fetch earnings too (2026-09-11): the frozen snapshot's `next_earnings` is
            # whatever scan time saw, so a Friday-approved trade executing Monday morning
            # never learned that earnings were announced over the weekend — the
            # earnings-blackout check below (inside `validate_candidates`) judged a stale
            # date. `get_fundamental_stats` is TTL-cached with an earnings-aware window (1
            # day when a known date is within ±2 weeks, else 30), so this is a cheap DB read
            # in the common case, not a fresh network call on every ~30s poll.
            if candidate.underlying not in earnings_by_name:
                # Queued after the earnings were read: left QUEUED for the next poll (reading
                # them now would open a second session inside this write session).
                log.debug("order_id=%s queued after the earnings read — next poll", order_row.id)
                continue
            fresh_earnings = earnings_by_name[candidate.underlying]
            candidate = candidate.model_copy(
                update={"dte": fresh_dte, "next_earnings": fresh_earnings}
            )

            pending.append((order_row, candidate))

        # --- Market regime: the order can only SHRINK between the card and now. ---
        # An escalated regime, a smaller budget or a used-up floor trims the order down to what
        # is allowed (a zero is left for the gate to refuse with the regime's reason).
        trim_notes: dict[int, str] = {}
        if sizing is not None:
            hard_max = hard_max_contracts()
            retrimmed: list[tuple[OrderRow, TradeCandidate]] = []
            for order_row, candidate in pending:
                candidate, trim_text = _trim_to_regime(
                    session, order_row, candidate, sizing, hard_max, account_snap, positions
                )
                if trim_text is not None:
                    trim_notes[order_row.id] = trim_text
                    notify_msgs.append(
                        f"Order {candidate.underlying} {candidate.strike:g}P {trim_text} before "
                        "sending."
                    )
                retrimmed.append((order_row, candidate))
            pending = retrimmed

        # --- The plan's cap, re-read at send time (Mastermind B2, spec §12): it can only shrink
        # the order, and only while the frozen plan_input says "apply"; every read is logged. ---
        planned: list[tuple[OrderRow, TradeCandidate]] = []
        for order_row, candidate in pending:
            candidate, plan_text = _trim_to_plan(session, order_row, candidate, today_et())
            if plan_text is not None:
                notify_msgs.append(
                    f"Order {candidate.underlying} {candidate.strike:g}P {plan_text}."
                )
            if order_row.state != OrderState.CANCELLED:
                # Only an order the plan's cap cancelled leaves here; any other order, a zero
                # included, reaches the gate, which refuses it with its own reason.
                planned.append((order_row, candidate))
        pending = planned

        # --- Second Rules Engine pass (batched, cumulative-aware) ---
        # Sort by blended_score desc so the greedy cumulative budgets are consumed in
        # priority order, matching how the decision-time gate ran.
        #
        # The gate's per-symbol dedupe stays ON here (`dedupe_same_symbol` defaults True),
        # deliberately: this batch is the whole pending-order queue, which can hold two
        # approved-but-unexecuted orders on one underlying that were approved in different
        # scan cycles (`has_active_order` dedupes per candidate_id, not per name). Only one
        # of them should reach the shared budget, so collapsing them here is an extra
        # safety property, and it fails closed. The single-ticker deep-dive opts out
        # instead — it is a browse/compare view, and this gate is its backstop.
        ordered = sorted(pending, key=lambda pc: pc[1].blended_score, reverse=True)
        verdicts = validate_candidates(
            [c for _, c in ordered],
            account_snap,
            positions,
            sizing=sizing,
            envelope=send_envelope,
        )
        # record mode (P1): the would-block reasons join this write session, never a second one
        record_envelope_verdicts(
            [c for _, c in ordered], verdicts, where="send_gate", session=session
        )
        verdict_map = {v.candidate_id: v for v in verdicts}

        # Share-ownership re-check for covered calls. `validate_candidates` gates cash/
        # concentration/risk-unit budgets but never re-checks the underlying stock position —
        # if shares were sold (manually, or by an assignment the reconciler hasn't caught yet)
        # between scan and this poll, sending the call as-is would write a naked short. CC is
        # never grouped/deduped by the risk gate (unlike the income strategies above), so two
        # QUEUED calls on the same underlying from different scan cycles can both reach here;
        # `cc_shares_committed` tracks contracts claimed so far THIS PASS so the second one is
        # checked against what the first has already taken, not just the static snapshot.
        cc_shares_committed: dict[str, int] = {}
        batch_order_ids = {o.id for o, _ in ordered}

        for order_row, candidate in ordered:
            verdict = verdict_map.get(candidate.candidate_id)
            if verdict is None or verdict.verdict != Verdict.PASS:
                reasons = verdict.reasons if verdict else ["unknown"]
                # `dedupe_pre_gate` means something narrower at this gate than it does on a
                # scan card: the batch here is the pending-order queue, so the candidate
                # that displaced this one is another *approved* order on the same name, not
                # a better strike from a fresh scan. The bare reason code says nothing and
                # the scan-side humanised label ("a better strike ... claimed the shared
                # risk budget") would tell the wrong story, so the one opaque reason at this
                # call site gets a clarifying clause. Message only — no new reason code, and
                # the verdict itself is untouched.
                note = (
                    " — another approved order on the same underlying outranked this one"
                    if "dedupe_pre_gate" in reasons
                    else ""
                )
                log.warning(
                    "Re-validation REJECT for candidate=%s reasons=%s",
                    order_row.candidate_id,
                    reasons,
                )
                order_row.state = OrderState.CANCELLED
                order_row.detail = f"Re-validation failed: {reasons}{note}"
                outcomes.append((order_row.candidate_id, RISK_REJECTED))
                thread58_failures.append(
                    (order_row.id, candidate, f"Re-validation failed: {', '.join(reasons)}{note}")
                )
                continue

            if candidate.strategy == Strategy.COVERED_CALL:
                # The shares a stock sale still working is taking, and the calls still working
                # elsewhere (this pass's own batch is counted by `cc_shares_committed`), are not
                # in the positions yet (O1-F01).
                capacity = uncovered_call_capacity(
                    positions,
                    candidate.underlying,
                    pending_sell_shares=working_stock_sell_shares(session, candidate.underlying),
                    working_calls=working_short_call_contracts(
                        session, candidate.underlying, exclude_order_ids=batch_order_ids
                    ),
                )
                committed = cc_shares_committed.get(candidate.underlying, 0)
                if candidate.contracts > capacity - committed:
                    reason = "insufficient_shares_at_execution"
                    log.warning(
                        "Share-coverage re-check REJECT — order_id=%s candidate=%s "
                        "capacity=%d already_committed=%d wants=%d",
                        order_row.id,
                        order_row.candidate_id,
                        capacity,
                        committed,
                        candidate.contracts,
                    )
                    order_row.state = OrderState.CANCELLED
                    order_row.detail = f"Re-validation failed: ['{reason}']"
                    outcomes.append((order_row.candidate_id, RISK_REJECTED))
                    thread58_failures.append(
                        (order_row.id, candidate, f"Re-validation failed: {reason}")
                    )
                    continue
                cc_shares_committed[candidate.underlying] = committed + candidate.contracts

            # Daily trade-count circuit breaker: once today's entry cap is reached,
            # cancel further entry orders rather than transmit them. (SYSTEM_REVIEW Phase 2)
            # A roll is exempt: it swaps one short for another of the same size (2026-10-14).
            if (
                cap_remaining is not None
                and cap_remaining <= 0
                and candidate.strategy != Strategy.ROLL
            ):
                log.warning(
                    "Daily trade cap reached — cancelling order_id=%s candidate=%s",
                    order_row.id,
                    order_row.candidate_id,
                )
                order_row.state = OrderState.CANCELLED
                order_row.detail = "Daily trade cap reached"
                notify_msgs.append(
                    f"Order CANCELLED: daily trade cap reached for {order_row.candidate_id[:12]}."
                )
                thread58_failures.append(
                    (order_row.id, candidate, "Daily trade cap reached — order not placed")
                )
                continue

            # Mark as SUBMITTED inside Phase 1 so the next poll cycle (which fires
            # every poll_interval_seconds) does not pick up the same order again.
            # If execution fails, the except block in Phase 2 sets it to REJECTED.
            order_row.state = OrderState.SUBMITTED
            order_row.detail = "Queued for async execution" + (
                f" — {trim_notes[order_row.id]}" if order_row.id in trim_notes else ""
            )
            if candidate.strategy == Strategy.CASH_SECURED_PUT:
                # Tie the day's counterfactual rows for this card to the order that was sent.
                link_order(candidate.candidate_id, order_row.id, session=session)
                _persist_gate_tags(session, order_row, candidate, sizing)
                if candidate.sizing is not None and candidate.sizing.bottoming == "name":
                    # A lot opened above its zone on a name-level bottoming signal: recorded
                    # when SENT (a card nobody approved does not use up the name's turn), so a
                    # human can see whether these lots pay and the guard can count them.
                    reason = "lot opened on a name-level bottoming signal"
                    if candidate.sizing.vrp_waived:
                        # The one gate a signal lot is exempt from (OI-B3), recorded so the
                        # review can see how often it fired and what those lots did.
                        floor = candidate.ideal.min_credit if candidate.ideal is not None else None
                        reason += (
                            f"; credit ${candidate.premium:.2f} was under the fair-value floor "
                            f"${floor:.2f}, so premium_below_fair_value was waived"
                            if floor is not None
                            else "; premium_below_fair_value was waived"
                        )
                    record_action(
                        cand=candidate,
                        kind="bottoming_lot",
                        deterministic=candidate.contracts,
                        sent=candidate.contracts,
                        reason=reason,
                        order_id=order_row.id,
                        session=session,
                    )
            to_execute.append((order_row.id, candidate))
            if cap_remaining is not None and candidate.strategy != Strategy.ROLL:
                cap_remaining -= 1

    # ------------------------------------------------------------------ #
    # Phase 2: async execution (session already committed and closed)      #
    # ------------------------------------------------------------------ #
    for outcome_candidate_id, outcome in outcomes:
        record_outcome(outcome_candidate_id, outcome)

    for msg in notify_msgs:
        try:
            await bot.send_message(chat_id=chat_id, text=msg)
        except Exception:
            log.exception("Failed to send TTL-null cancel notification")

    from src.notify.sender import send_order_notification

    for fail_order_id, fail_candidate, fail_reason in thread58_failures:
        if fail_candidate is None:
            continue
        try:
            await send_order_notification(
                "failed",
                candidate=fail_candidate,
                order_id=fail_order_id,
                failure_reason=fail_reason,
            )
        except Exception:
            log.exception(
                "Failed to send thread-58 failure notification for order_id=%s", fail_order_id
            )

    from src.engine.envelope import candidate_line, with_added

    env = send_envelope
    for order_id, candidate in to_execute:
        # The kill switch is re-read before every send (audit A3-F07): a /halt, or a breaker, that
        # lands after this pass claimed its orders must stop the rest. A breaker halt still lets a
        # roll through (the 2026-10-15 ruling: it swaps one short for another of the same size);
        # an operator /halt, or a halt of unknown source, stops everything. The order goes back to
        # QUEUED and is classified again when the halt is lifted.
        if is_halted() and not (
            candidate.strategy == Strategy.ROLL and get_halt_source() == "breaker"
        ):
            log.warning("Execution halted before send — order_id=%s back to queued", order_id)
            with session_scope() as session:
                held = session.get(OrderRow, order_id)
                if held is not None and held.state == OrderState.SUBMITTED:
                    held.state = OrderState.QUEUED
                    held.detail = "halted before send"
            continue
        is_csp = candidate.strategy == Strategy.CASH_SECURED_PUT
        try:
            await execute_candidate(
                ib,
                bot,
                chat_id,
                order_id,
                candidate,
                sizing=sizing,
                envelope=env if is_csp else None,
            )
            if is_csp and env is not None:
                # the next put of this pass is re-tested against a book that holds this one
                env = with_added(env[0], env[1], [candidate_line(candidate)])
        except Exception:
            log.exception("Execution error for order_id=%s", order_id)
            with session_scope() as session:
                row = session.get(OrderRow, order_id)
                if row and row.state not in (OrderState.FILLED, OrderState.PARTIAL):
                    row.state = OrderState.REJECTED
                    row.detail = "Execution exception"
