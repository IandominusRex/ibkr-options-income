"""Circuit breakers for AUTOMATED mode (SYSTEM_REVIEW Phase 2).

The cumulative risk gate bounds *exposure*; these bound *activity* and *losses* — the
standard kit for any auto-trading loop. They are deterministic and read-only except for
auto-tripping the persisted kill switch (`system_settings.set_halted`).

Breakers, all configured under `automation:` in settings.yaml:
  * ``max_auto_trades_per_day`` — refuse to open more than N new-exposure entry orders
    per ET trading day (auto or manual). Buy-to-close orders (`close:` candidate ids)
    don't count — closing risk is always allowed.
  * ``daily_loss_halt_pct`` — auto-engage the kill switch when today's MARK-TO-MARKET
    loss (``mark_based_loss``, today's summed ``unrealized_pnl`` vs. the prior position
    snapshot's) exceeds N% of net liquidation. An income desk always shows a positive
    *cashflow* on a day it sells premium, so the older ``daily_loss_breached``/
    ``realized_cashflow_today`` cashflow measure read a real drawdown as a profit (D3) —
    it's kept only for its existing tests and is no longer wired into the intraday loop.
  * ``drawdown_halt_pct`` — auto-engage the kill switch when net liquidation falls N%
    below its highest level of the last ``drawdown_window_days`` sessions (``drawdown_breached``;
    the level comes from ``portfolio_snapshots.window_high_net_liq`` — a rolling window, not an
    all-time peak, which left a standing drawdown halting every morning).
    Catches the slow bleed that no single day's loss trips.

  * the **slow drawdown breaker** (risk-envelope Task 22, spec §3.4.5, ruling E14) — a rolling
    ``envelope.slow_breaker.window_sessions`` (20) leg on the account's net liquidation beside the
    3-session one. It is not a halt: on a trip it writes ``slow_breaker_tripped`` (the spreads
    service stops its entries; the wheel's total CSP allocation is multiplied by
    ``csp_budget_fraction``, ``storage.slow_breaker.csp_budget_fraction``) and a human resets it.
    Its threshold is the ``slow_breaker`` switch (off, 8, 10, 12 or 15 percent; off in live).

  * the **drawdown escalation** (P5 (b), Run 2 foundations Task 19; ``envelope.escalation_pct``, 15) —
    ``evaluate_escalation`` sets ``storage.escalation``'s state while the flows-adjusted drawdown on the
    slow window is at or above the threshold (paper only; not latched). It is read by the Rules Engine
    and the CSP generator (``escalation_csp_stop``) and by the EOD's must-answer repair cards.

Nothing here feeds the risk engine, scoring, or sizing — it only gates whether the
order machinery runs, so it stays clear of "the fence" around the deterministic layer.
(The slow breaker's state is read by the sizer through ``storage.slow_breaker``, not from here.)
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.common.config import get_config, get_envelope_cfg
from src.common.hedge_view import pnl_today as hedge_pnl_today
from src.common.market_hours import today_et
from src.common.schemas import OrderState, PositionSnapshot
from src.common.spreads_view import pnl_today as spreads_pnl_today
from src.storage import escalation, slow_breaker
from src.storage.db import session_scope
from src.storage.envelope_switches import get_switch
from src.storage.models import FillRow, OrderRow
from src.storage.portfolio_snapshots import window_high_and_day, window_high_net_liq
from src.storage.positions import load_latest_position_snapshot
from src.storage.system_settings import (
    get_breaker_ack,
    record_breaker_ack,
)

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

# Order states that represent a real attempt to open a position (working or done).
_OPENED_STATES = (
    OrderState.SUBMITTED,
    OrderState.FILLED,
    OrderState.PARTIAL,
)


def _et_day_window_utc(today: date | None = None) -> tuple[datetime, datetime]:
    """[start, end) of the ET trading day, as UTC datetimes (fills are stored UTC)."""
    today = today or datetime.now(_ET).date()
    nxt = today + timedelta(days=1)
    start = datetime(today.year, today.month, today.day, tzinfo=_ET).astimezone(UTC)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=_ET).astimezone(UTC)
    return start, end


def entry_orders_today(session: Session) -> int:
    """Count new-exposure entry orders opened today.

    Excludes ``close:`` buy-to-close orders and rolls (a roll swaps one short for another of
    the same size — no new exposure, 2026-10-14).
    """
    start, end = _et_day_window_utc()
    strategy = func.json_extract(OrderRow.snapshot, "$.strategy")
    return int(
        session.execute(
            select(func.count())
            .select_from(OrderRow)
            .where(
                OrderRow.created_at >= start,
                OrderRow.created_at < end,
                OrderRow.state.in_(_OPENED_STATES),
                OrderRow.candidate_id.notlike("close:%"),
                or_(strategy.is_(None), strategy != "roll"),
            )
        ).scalar_one()
    )


def realized_cashflow_today(session: Session) -> float:
    """Net signed option cashflow today: SELL credits (+) minus BUY debits (−), ×100."""
    start, end = _et_day_window_utc()
    fills = session.execute(
        select(FillRow).where(FillRow.filled_at >= start, FillRow.filled_at < end)
    ).scalars()
    return sum(
        (-1.0 if (f.action or "SELL").upper() == "BUY" else 1.0) * f.avg_price * f.filled_qty * 100
        for f in fills
    )


def remaining_entry_allowance(session: Session) -> int | None:
    """Entry orders still permitted today under ``max_auto_trades_per_day``.

    Returns ``None`` when the cap is disabled (0), else ``max(cap - opened_today, 0)``.
    Reads the cap from the live config so the daemon and tests share one source of truth.
    """
    cap = get_config().automation.max_auto_trades_per_day
    if not cap:  # 0 disables
        return None
    return max(cap - entry_orders_today(session), 0)


def daily_loss_breached(session: Session, net_liquidation: float) -> float | None:
    """Return the loss amount (positive number) if today's realized loss breaches the cap.

    Returns ``None`` when the breaker is disabled, net liq is unknown, or no breach.

    Superseded by ``mark_based_loss`` as the breaker wired into the intraday loop (D3):
    this sums FillRow credits/debits, so a day that sells premium into a real drawdown
    reads as a *profit* here and the kill switch never trips. Kept for its existing tests;
    not called from `process_queued_orders` anymore.
    """
    pct = get_config().automation.daily_loss_halt_pct
    if not pct or net_liquidation <= 0:
        return None
    cashflow = realized_cashflow_today(session)
    if cashflow >= 0:
        return None
    loss = -cashflow
    if loss >= (pct / 100.0) * net_liquidation:
        return loss
    return None


def _position_key(p: PositionSnapshot) -> tuple:
    """Identity of a holding across two snapshots (the stored one may predate ``con_id``)."""
    return (p.sec_type, p.symbol, p.right, p.strike, p.expiry)


def _by_key(positions: list[PositionSnapshot]) -> dict[tuple, PositionSnapshot]:
    """Holdings keyed by ``_position_key``; lines that share a key are summed (audit A10-F01: a
    name's wheel view and its ``risk_only`` line are one holding, so shares that move from one to
    the other when the ledger catches up change nothing)."""
    out: dict[tuple, PositionSnapshot] = {}
    for p in positions:
        key = _position_key(p)
        seen = out.get(key)
        if seen is None:
            out[key] = p
            continue

        def _sum(a: float | None, b: float | None) -> float | None:
            return None if a is None and b is None else (a or 0.0) + (b or 0.0)

        out[key] = seen.model_copy(
            update={
                "position": seen.position + p.position,
                "market_value": _sum(seen.market_value, p.market_value),
                "unrealized_pnl": _sum(seen.unrealized_pnl, p.unrealized_pnl),
                "risk_only": seen.risk_only and p.risk_only,
            }
        )
    return out


# A contract as the breaker keys it: (underlying, expiry, strike, right letter).
_ContractKey = tuple[str, date, float, str]


def _contract_key(underlying: str, expiry: date, strike: float, right: str) -> _ContractKey:
    return (underlying, expiry, round(float(strike), 3), right[:1].upper())


def _closing_fills_today() -> dict[_ContractKey, tuple[float, float]]:
    """Contract → ``(contracts bought back, volume-weighted price)`` from today's BUY fills.

    ``close_short_position`` files its BUY under the **open short's** candidate id and keeps the
    synthetic ``close:`` id only on the ``OrderRow``, so the fill is found through the candidate's
    contract (audit 2026-12-15, A4-F02). A fill that still carries a ``close:`` id (a short the
    system never sold, or a row written before the fix) is read from the id's own contract.
    """
    from src.execution.reconciliation import _parse_close_id
    from src.storage.models import CandidateRow

    start, end = _et_day_window_utc()
    with session_scope() as s:
        rows = s.execute(
            select(FillRow.candidate_id, FillRow.filled_qty, FillRow.avg_price).where(
                FillRow.filled_at >= start,
                FillRow.filled_at < end,
                FillRow.action == "BUY",
            )
        ).all()
        cand_ids = {cid for cid, _, _ in rows if cid}
        contracts: dict[str, _ContractKey] = {}
        if cand_ids:
            for cid, und, right, strike, expiry in s.execute(
                select(
                    CandidateRow.candidate_id,
                    CandidateRow.underlying,
                    CandidateRow.right,
                    CandidateRow.strike,
                    CandidateRow.expiry,
                ).where(CandidateRow.candidate_id.in_(cand_ids))
            ).all():
                contracts[cid] = _contract_key(und, expiry, strike, right)
    qty: dict[_ContractKey, float] = {}
    notional: dict[_ContractKey, float] = {}
    for cid, q, px in rows:
        key = contracts.get(cid)
        if key is None:
            parsed = _parse_close_id(cid or "")
            if parsed is None:
                continue  # not an option buy-back (a stock order, an orphan): neutral
            und, expiry, strike, right = parsed
            key = _contract_key(und, expiry, strike, right)
        qty[key] = qty.get(key, 0.0) + q
        notional[key] = notional.get(key, 0.0) + q * px
    return {key: (q, notional[key] / q) for key, q in qty.items() if q > 0}


def _kept_fraction(before: PositionSnapshot, now: PositionSnapshot) -> float:
    """The share of the baseline holding still held now, in ``[0, 1]`` (a holding that grew, or
    flipped side, keeps all of it or none of it: only a reduction is a part-close)."""
    if not before.position or before.position * now.position <= 0:
        return 0.0
    return max(0.0, min(1.0, now.position / before.position))


def _mark_delta(positions: list[PositionSnapshot]) -> float | None:
    """Today's change in the book's value against the prior EOD snapshot (negative = loss).

    Like-for-like: a holding in both snapshots contributes the change in its unrealized P&L on the
    part still held (``now - before x kept``, so a part-close does not read as a gain); one opened
    today contributes its whole unrealized P&L. The part bought back today contributes its move
    from the snapshot mark to the buy-to-close fill, found through ``_closing_fills_today`` (the
    realized part the old sum threw away, which made a profit-take close read as a loss and a loss
    exit as relief). A holding that vanished with no buy-back on file (a roll, an assignment, an
    expiry, a manual trade) contributes nothing: unknown is neutral, never a guessed loss or gain.
    ``None`` when there is no baseline yet.
    """
    baseline = load_latest_position_snapshot(before=today_et())
    if not baseline:
        baseline = load_latest_position_snapshot()
    if not baseline:
        return None  # no baseline yet — cannot measure a delta
    before = _by_key(baseline)
    now = _by_key(positions)
    delta = 0.0
    for key, p in now.items():
        b = before.get(key)
        if b is None:
            delta += p.unrealized_pnl or 0.0
        else:
            delta += (p.unrealized_pnl or 0.0) - (b.unrealized_pnl or 0.0) * _kept_fraction(b, p)
    closed = [
        b
        for key, b in before.items()
        if b.sec_type == "OPT"
        and b.market_price is not None
        and b.expiry is not None
        and b.strike is not None
        and b.right is not None
        and (key not in now or abs(now[key].position) < abs(b.position))
    ]
    if closed:
        fills = _closing_fills_today()
        for b in closed:
            assert b.market_price is not None and b.expiry is not None
            assert b.strike is not None and b.right is not None
            hit = fills.get(
                _contract_key(b.underlying or b.symbol, b.expiry, b.strike, b.right.value)
            )
            if hit is None:
                continue
            fill_qty, fill_px = hit
            held = now.get(_position_key(b))
            gone = abs(b.position) - (
                min(abs(held.position), abs(b.position))
                if held and held.position * b.position > 0
                else 0.0
            )
            bought = min(fill_qty, gone)
            delta += (fill_px - b.market_price) * math.copysign(bought, b.position) * 100.0
    return delta


def _stale_baseline_note() -> str:
    """``"; measured from the YYYY-MM-DD snapshot"`` when the daily leg's baseline is older than the
    previous session (a missed EOD, audit O2-F04), else an empty string."""
    from src.common.market_hours import previous_session
    from src.storage.positions import latest_position_snapshot_date

    day = today_et()
    base = latest_position_snapshot_date(before=day) or latest_position_snapshot_date()
    if base is None or base >= previous_session(day):
        return ""
    return f"; measured from the {base.isoformat()} snapshot, not the last session"


def _signed_usd(x: float) -> str:
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"


def _daily_pnl_by_book(
    positions: list[PositionSnapshot],
) -> tuple[float, float, float, float] | None:
    """``(account delta, wheel delta, spreads P&L, hedge P&L)`` for today, or None with no wheel
    baseline.

    The spreads book (risk-envelope Task 6, spec §3.2c) adds its real-mode P&L for the day
    (``src.common.spreads_view``: realised + open, paper/live only, ruling P12) **when it is a
    loss**: a spreads gain never offsets a wheel loss, and a missing or unreadable spreads.db
    counts 0. The hedge book (Task 36, spec §3.10.7) enters **net**: its marks' change and cash
    for the day, gain or loss (``src.common.hedge_view.pnl_today``; ``get_positions`` drops its
    contracts, so the wheel delta never counts them twice); an unreadable hedge book counts 0.
    The drawdown leg already sees both books through net liquidation."""
    wheel = _mark_delta(positions)
    if wheel is None:
        return None
    day = today_et()
    spreads = spreads_pnl_today(day) or 0.0
    hedge = hedge_pnl_today(day) or 0.0
    return wheel + min(spreads, 0.0) + hedge, wheel, spreads, hedge


def mark_based_loss(positions: list[PositionSnapshot], net_liquidation: float) -> float | None:
    """Today's mark-to-market loss if it breaches ``daily_loss_halt_pct``, else None.

    ``realized_cashflow_today`` sums FillRow credits and debits, so a day that sells premium
    into a 15% drawdown registers as a *profit* and the kill switch stays open while the
    15-minute loop opens more shorts into the same move (D3). This measures what actually
    happened to the book (``_mark_delta``): today's P&L against the prior snapshot's, plus the
    spreads book's loss and the hedge book's net P&L for the day (``_daily_pnl_by_book``).

    Returns the loss as a positive number, or None when the breaker is disabled, no baseline
    exists, or no breach occurred.
    """
    pct = get_config().automation.daily_loss_halt_pct
    if not pct or net_liquidation <= 0:
        return None
    books = _daily_pnl_by_book(positions)
    if books is None or books[0] >= 0:
        return None
    loss = -books[0]
    return loss if loss >= (pct / 100.0) * net_liquidation else None


def _drawdown_raw(net_liquidation: float) -> tuple[float, float] | None:
    """``(drawdown, window high)``, or None when the breaker is off, net liq is unknown, no
    snapshot history exists yet, or net liq is at or above the window's high.

    The high is read from the monitor's portfolio snapshots (``window_high_net_liq``), so it
    needs no breaker run to stay current."""
    cfg = get_config().automation
    pct = getattr(cfg, "drawdown_halt_pct", 0.0)
    if not pct or net_liquidation <= 0:
        return None
    hwm = window_high_net_liq(cfg.drawdown_window_days)
    if hwm <= 0 or net_liquidation >= hwm:
        return None
    return hwm - net_liquidation, hwm


def drawdown_breached(net_liquidation: float) -> float | None:
    """Drawdown from the rolling-window net-liquidation high, if it breaches the cap.

    Catches the slow bleed no single day trips.
    """
    raw = _drawdown_raw(net_liquidation)
    if raw is None:
        return None
    drawdown, hwm = raw
    pct = get_config().automation.drawdown_halt_pct
    return drawdown if drawdown >= (pct / 100.0) * hwm else None


def _breach(
    amount: float, line: float, acked: float | None, armed: bool
) -> tuple[bool, float | None]:
    """One breaker's verdict under the operator's acknowledgement → ``(trip, ack level to store)``.

    ``acked`` is the level the operator resumed through (None until measured); ``armed`` says a
    resume left an ack to be measured. A breach that was just acknowledged records its level
    and does not trip; after that it takes a further full ``line`` of loss to trip again, so
    /resume buys a real window instead of a 30-second one. Below the line nothing trips, and
    an armed ack is stored as 0 (no head-room beyond the normal line).
    """
    if amount < line:
        return False, (0.0 if armed else acked)
    if armed:
        return False, amount
    if acked is not None and amount < acked + line:
        return False, acked
    return True, acked


def evaluate_breakers(positions: list[PositionSnapshot], net_liquidation: float) -> str | None:
    """The reason to trip the kill switch (daily loss, then drawdown), or None.

    Honours the operator's /resume acknowledgement of today's breach (``system_settings``
    ``breaker_ack``, one ET day): the level they resumed through, plus a further full
    threshold, is needed to halt again. Stores the level the first time it measures after a
    resume. The deterministic measures are unchanged; only the re-trip rule is new.
    """
    cfg = get_config().automation
    if net_liquidation <= 0:
        return None
    today = today_et()
    ack = get_breaker_ack(today, keep_days=cfg.drawdown_window_days)
    new_loss = ack["loss"] if ack else None
    new_dd = ack["drawdown"] if ack else None
    reason: str | None = None

    loss_pct = cfg.daily_loss_halt_pct
    books = _daily_pnl_by_book(positions) if loss_pct else None
    if books is not None:
        delta, wheel, spreads, hedge = books
        loss = max(-delta, 0.0)
        trip, new_loss = _breach(
            loss,
            (loss_pct / 100.0) * net_liquidation,
            new_loss,
            ack is not None and new_loss is None,
        )
        if trip:
            reason = (
                f"Daily mark-to-market loss ${loss:,.0f} "
                f"(wheel {_signed_usd(wheel)}, spreads {_signed_usd(spreads)}, "
                f"hedge {_signed_usd(hedge)}){_stale_baseline_note()}"
            )

    raw = _drawdown_raw(net_liquidation)
    if raw is not None:
        drawdown, hwm = raw
        trip, new_dd = _breach(
            drawdown,
            (cfg.drawdown_halt_pct / 100.0) * hwm,
            new_dd,
            ack is not None and new_dd is None,
        )
        if trip and reason is None:
            reason = f"Drawdown ${drawdown:,.0f} from the {cfg.drawdown_window_days}-session high"

    if ack is not None and (new_loss, new_dd) != (ack["loss"], ack["drawdown"]):
        record_breaker_ack(today, loss=new_loss, drawdown=new_dd)
    return reason


def _slow_raw(net_liquidation: float) -> tuple[float, float] | None:
    """``(drawdown percent, window high)`` against the slow breaker's rolling high, or None when
    net liq or the history is unknown. After a human reset the window restarts at the reset's
    timestamp: only snapshots captured at or after it count, never the old window."""
    if net_liquidation <= 0:
        return None
    sessions = get_envelope_cfg().slow_breaker.window_sessions
    hwm = window_high_net_liq(sessions, since=slow_breaker.reset_at())
    if hwm <= 0:
        return None
    return max(0.0, (hwm - net_liquidation) / hwm * 100.0), hwm


def slow_drawdown(net_liquidation: float) -> float | None:
    """Percent drawdown of *net_liquidation* from the slow breaker's rolling high; None when the
    high or net liq is unknown. Measures only: the trip is ``evaluate_slow_breaker``."""
    raw = _slow_raw(net_liquidation)
    return None if raw is None else raw[0]


def evaluate_slow_breaker(net_liquidation: float) -> str | None:
    """Trip the slow breaker when the drawdown reaches the ``slow_breaker`` switch's threshold.

    Returns the one-time notice text on the call that trips it (the caller sends it), else None.
    ``off`` (the default, and always in live) never trips; a trip that already stands is left as it
    is, and a recovered drawdown never clears it: only a human does. It is **not a halt**: orders
    still run (rolls, closes, covered calls); the wheel's CSP budget shrinks and the spreads
    service stops entering (see ``storage.slow_breaker``). Never raises.
    """
    try:
        threshold = get_switch("slow_breaker")
        if threshold == "off":
            return None
        raw = _slow_raw(net_liquidation)
        if raw is None or raw[0] < float(threshold):
            return None
        drawdown, hwm = raw
        window = get_envelope_cfg().slow_breaker
        if not slow_breaker.trip(
            drawdown_pct=drawdown,
            threshold_pct=float(threshold),
            nlv=net_liquidation,
            high=hwm,
        ):
            return None
        return (
            f"Slow breaker TRIPPED: net liquidation ${net_liquidation:,.0f} is {drawdown:.1f}% "
            f"under its {window.window_sessions}-session high ${hwm:,.0f} (threshold "
            f"{float(threshold):g}%). The CSP budget is now x{window.csp_budget_fraction:g} and the "
            "spreads book opens nothing; orders, rolls and closes still run. It stays tripped "
            "until you reset it: python -m scripts.envelope reset-slow-breaker"
        )
    except Exception:
        log.warning("slow breaker evaluation failed", exc_info=True)
        return None


def _escalation_raw(net_liquidation: float) -> tuple[float, float, float] | None:
    """``(drawdown percent, window high, flows-adjusted net liquidation)`` on the slow window, or
    None when net liq or the history is unknown. Like the slow breaker's, the window restarts at a
    human reset or a run boundary's rewindow (``slow_breaker.reset_at``); unlike it, the drawdown is
    taken on net liquidation **less the deposits and withdrawals made since the high's day**, so
    cash taken out is not read as a loss (P5 (b), R-D5)."""
    if net_liquidation <= 0:
        return None
    sessions = get_envelope_cfg().slow_breaker.window_sessions
    found = window_high_and_day(sessions, since=slow_breaker.reset_at())
    if found is None:
        return None
    hwm, high_day = found
    if hwm <= 0:
        return None
    adjusted = net_liquidation - escalation.net_flows_since(high_day)
    return max(0.0, (hwm - adjusted) / hwm * 100.0), hwm, adjusted


def escalation_drawdown(nlv: float) -> float | None:
    """Percent flows-adjusted drawdown of *nlv* from the slow window's high; None when the high or
    net liq is unknown. Measures only: the state change is ``evaluate_escalation``."""
    raw = _escalation_raw(nlv)
    return None if raw is None else raw[0]


def evaluate_escalation(nlv: float) -> str | None:
    """P5 (b): set the escalation active while the flows-adjusted drawdown is at or above
    ``envelope.escalation_pct`` (15%), inactive below it (not latched). Returns the notice text on the
    call that **changes** the state (the caller sends it), else None. Paper only: in live it does
    nothing. A drawdown that cannot be measured leaves the state as it is. Never raises."""
    try:
        if get_config().is_live:
            return None
        raw = _escalation_raw(nlv)
        if raw is None:
            return None
        drawdown, hwm, adjusted = raw
        threshold = get_envelope_cfg().escalation_pct
        active = drawdown >= threshold - 1e-9
        if not escalation.set_active(active, drawdown_pct=drawdown, high=hwm, nlv=adjusted):
            return None
        if active:
            return (
                f"Escalation ON: the account is {drawdown:.1f}% under its slow-window high "
                f"${hwm:,.0f} (flows-adjusted net liquidation ${adjusted:,.0f}; threshold "
                f"{threshold:g}%). No new put opens until S10 is back under L(t), every pending "
                "repair proposal is re-posted daily as a must-answer card, and a hold needs "
                "/hold <id> <reason>."
            )
        return (
            f"Escalation off: the drawdown is {drawdown:.1f}%, back under {threshold:g}%. New puts "
            "are governed by the envelope alone again."
        )
    except Exception:
        log.warning("escalation evaluation failed", exc_info=True)
        return None
