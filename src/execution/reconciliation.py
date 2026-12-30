"""Broker ↔ DB reconciliation: recover orders/fills the daemon may have missed.

Extracted from ``approval_service`` (SYSTEM_REVIEW structural finding — the notify layer
should not own broker reconciliation). Two recovery paths, both strictly additive against
the broker (they only reset stuck local state or record *proven* fills — never cancel or
resubmit, so they cannot cause a double trade):

* :func:`recover_orphan_orders` — SUBMITTED rows with no ``ib_order_id`` (claimed by a prior
  process that crashed before ``placeOrder``) are reset to QUEUED so the poll loop retries.
* :func:`reconcile_orphan_fills` — orders *with* an ``ib_order_id`` whose fill event was lost
  get their FillRow back-filled from ``reqExecutions``. Covers SUBMITTED rows (fill lost in a
  socket drop) **and** REJECTED/CANCELLED rows that still carry an ``ib_order_id`` (N8): the
  executor's except path marks an order REJECTED when its monitor loop throws — e.g. a
  ``cancelOrder`` on a dropped socket — but the SELL may already have filled at the broker, so
  that fill must still be recovered (otherwise: a live short with no FillRow, invisible to
  profit-take, with no entry IV and a mislabelled ledger). Pre-placement cancels (TTL expiry,
  re-validation REJECT) carry no ``ib_order_id`` and are correctly ignored. Run at startup
  **and** periodically from the intraday loop (SYSTEM_REVIEW F7) so a fill that lands during a
  mid-session reconnect is recovered on the next cycle, not only on the next restart.
* :func:`resolve_stale_submitted` — an entry or roll still SUBMITTED from an earlier ET day is
  ended only when the broker's executions and open orders say it is gone (audit 2026-12-15,
  R-1); it edits the local row and sends nothing to the broker.
* :func:`reconcile_external_closes` — a *manual* buy-to-close in TWS (which the roll alerts
  explicitly invite, since rolls are alert-only) writes no FillRow, so the verdict-ledger
  reconciler would mislabel the position ``expired_worthless`` with the full premium as P&L,
  and EOD cashflow would omit the debit. This records such BUY executions as a BUY FillRow
  attributed to the **original short's** ``candidate_id`` (so the ledger sees a close and labels
  it ``closed_early``), keyed by IBKR ``execId`` for idempotency (SYSTEM_REVIEW F7).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from ib_async import IB
from sqlalchemy import select

from src.claude.memory import FILLED, record_outcome
from src.common.books import VALUE_ORDER_PREFIX
from src.common.config import get_config
from src.common.schemas import CloseReason, OrderState, Strategy
from src.ibkr.order_state import broker_lists_order
from src.storage.db import session_scope
from src.storage.models import CandidateRow, FillRow, OrderRow
from src.storage.orders import open_short_candidate_id
from src.storage.roll_chains import synthetic_close_id

log = logging.getLogger(__name__)

# ``reqExecutionsAsync`` resolves on the broker's ``execDetailsEnd`` event. On a half-dead
# socket — TWS accepted the connection but has no upstream link to IBKR (Error 1100) — that
# event never arrives and the bare ``await`` hangs *forever*. Because reconciliation runs in
# the approval-service startup critical path (before the intraday-scan task is created), such
# a hang silently stops the 15-min scan loop from ever arming. Bound every executions request
# so a dead connection raises instead of blocking the whole service.
_REQ_EXECUTIONS_TIMEOUT_SECONDS = 30.0


async def _req_executions_bounded(ib: IB, context: str) -> list[Any] | None:
    """``ib.reqExecutionsAsync()`` with a hard timeout. Returns None on failure/timeout.

    A returned None means the caller must abort its reconciliation pass — never treat it as
    "no executions" (which would be an empty list), since that distinction matters for the
    additive recovery logic.
    """
    try:
        return await asyncio.wait_for(
            ib.reqExecutionsAsync(), timeout=_REQ_EXECUTIONS_TIMEOUT_SECONDS
        )
    except TimeoutError:
        log.error(
            "%s: reqExecutions timed out after %.0fs (likely a half-dead TWS socket) — "
            "skipping this reconciliation pass",
            context,
            _REQ_EXECUTIONS_TIMEOUT_SECONDS,
        )
        return None
    except Exception:
        log.exception("%s: reqExecutions failed", context)
        return None


_STOCK_PREFIXES = ("repair:", "les:", "manual:")  # = stock_orders.STOCK_REF_PREFIXES


def _is_stock_order_id(candidate_id: str | None) -> bool:
    return bool(candidate_id) and str(candidate_id).startswith(_STOCK_PREFIXES)


def recover_orphan_orders() -> None:
    """Reset SUBMITTED orders with no IB order id back to QUEUED (crash before placeOrder)."""
    with session_scope() as s:
        orphans = (
            s.query(OrderRow)
            .filter(OrderRow.state == OrderState.SUBMITTED, OrderRow.ib_order_id.is_(None))
            .all()
        )
        for o in orphans:
            if _is_stock_order_id(o.candidate_id):
                # A stock order is never queued (the option order poll would read it as a
                # TradeCandidate); one that died before placeOrder sent nothing.
                o.state = OrderState.REJECTED
                o.detail = "crashed before placeOrder; nothing was sent"
                log.warning("Stock order id=%s never reached IBKR: marked rejected", o.id)
                continue
            o.state = OrderState.QUEUED
            log.warning("Recovered orphan order id=%s to QUEUED", o.id)


def _expiry_to_date(yyyymmdd: str) -> date | None:
    if not yyyymmdd or len(yyyymmdd) < 8:
        return None
    try:
        return date(int(yyyymmdd[0:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))
    except (ValueError, TypeError):
        return None


def _exec_on_contract(
    fill: object, underlying: str, right: str | None, strike: float | None, expiry: date | None
) -> bool:
    """True if an IBKR Fill is an execution of a wheel option on exactly this contract.

    The underlying must match: order ids are only unique per clientId, so an execution from
    another clientId on the same login (the spreads book's clientId 30, trading SPY) can carry the
    same id as a stuck wheel order. Missing broker fields (right, strike, expiry) are not held
    against the execution; a field that is there must agree.
    """
    execution = getattr(fill, "execution", None)
    contract = getattr(fill, "contract", None)
    if execution is None or contract is None:
        return False

    if getattr(contract, "symbol", None) != underlying:
        return False
    # A wheel order is an option order. The value book (clientId 31) buys shares of the same
    # underlying and its order ids collide with ours, so refuse a stock execution and any
    # execution the value book tagged (whole-branch review I-6).
    sec_type = getattr(contract, "secType", None)
    if isinstance(sec_type, str) and sec_type and sec_type != "OPT":
        return False
    order_ref = getattr(execution, "orderRef", None)
    if isinstance(order_ref, str) and order_ref.startswith((VALUE_ORDER_PREFIX, "hedge:")):
        return False  # the value book's, or the hedge book's (clientId 32, Task 33)

    c_right = str(getattr(contract, "right", "") or "")[:1].upper()
    if c_right and right and c_right != right[:1].upper():
        return False
    if strike and abs(float(getattr(contract, "strike", 0.0) or 0.0) - strike) > 1e-3:
        return False
    exp = _expiry_to_date(str(getattr(contract, "lastTradeDateOrContractMonth", "")))
    return not (expiry and exp is not None and exp != expiry)


def _exec_side(fill: object) -> str:
    return str(getattr(getattr(fill, "execution", None), "side", "") or "").upper()


def _exec_matches_candidate(fill: object, candidate: CandidateRow, ib_order_id: int | None) -> bool:
    """True if an IBKR Fill corresponds to the opening (SELL) order for *candidate*.

    The execution must be on the candidate's contract (underlying, right, strike, expiry) and be a
    sale. A matching broker order id is **not** enough on its own (audit 2026-12-15, A3-F03): order
    ids restart with the Gateway, so an execution that carries the order's id can still be another
    order's, on another contract. The id decides which order may claim an execution (see
    ``reconcile_orphan_fills``), never that the execution is on the right contract.
    """
    if not _exec_on_contract(
        fill, candidate.underlying, candidate.right, candidate.strike, candidate.expiry
    ):
        return False
    # Opening income trades are sells; ignore buy-side executions (e.g. a buy-to-close).
    return _exec_side(fill) in ("", "SLD")


# Order states eligible for fill recovery: a placed order (has ib_order_id) that may have
# filled at the broker before the local row reached a terminal-fill state. REJECTED/CANCELLED
# are included for N8 (executor except path); FILLED is excluded (already recorded).
_RECOVERABLE_STATES = (OrderState.SUBMITTED, OrderState.REJECTED, OrderState.CANCELLED)
# An entry or a roll may also be topped up from ``partial``: the executor booked what it saw, the
# cancel was not confirmed, and the rest filled later (R-1; O4-F09).
_ENTRY_RECOVERY_STATES = (*_RECOVERABLE_STATES, OrderState.PARTIAL)
# ``reqExecutions`` never reaches further back than this, so an older partial row cannot be topped up.
_TOPUP_WINDOW = timedelta(days=7)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class _Leg:
    """One contract an order trades. An entry has one (the sale); a roll has two: the sale of the
    new short and the buy-back of the old one, which fill as two executions on two contracts."""

    action: str  # "SELL" or "BUY": the FillRow's action
    underlying: str
    right: str | None
    strike: float | None
    expiry: date | None
    sides: tuple[str, ...]  # the executions' side codes that belong to this leg ("" = unreported)
    candidate_id: str  # the candidate the leg's FillRow is booked under
    close_reason: str | None = None


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _entry_legs(
    s: Any, candidate_id: str, cand: CandidateRow | None, snap: dict[str, Any]
) -> tuple[list[_Leg], float | None] | None:
    """The legs an order trades and the quantity it was approved for, or None when the contract is
    unknown. The candidate row is preferred (as before); an order whose candidate row is gone falls
    back to its frozen snapshot, which holds the same candidate. A roll (snapshot ``roll_from``)
    adds the old short's buy-back leg."""
    payload: dict[str, Any] = dict(cand.payload or {}) if cand is not None else dict(snap)
    src: Any = (
        cand
        if cand is not None
        else SimpleNamespace(
            **{k: snap.get(k) for k in ("underlying", "right", "strike", "expiry")}
        )
    )
    underlying, right, strike = src.underlying, src.right, src.strike
    expiry = _as_date(src.expiry)
    if not underlying or expiry is None or not strike:
        return None
    legs = [_Leg("SELL", str(underlying), right, float(strike), expiry, ("", "SLD"), candidate_id)]
    contracts = payload.get("contracts")
    origin = snap.get("roll_from") or payload.get("roll_from")
    is_roll = (snap.get("strategy") or payload.get("strategy")) == Strategy.ROLL.value
    if is_roll and isinstance(origin, dict):
        old_expiry = _as_date(origin.get("expiry"))
        old_strike = origin.get("strike")
        old_right = str(origin.get("right") or right or "")
        if old_expiry is not None and old_strike:
            close_id = (
                origin.get("candidate_id")
                or open_short_candidate_id(
                    s, str(underlying), old_right, float(old_strike), old_expiry
                )
                or synthetic_close_id(str(underlying), old_expiry, float(old_strike), old_right)
            )
            legs.append(
                _Leg(
                    "BUY",
                    str(underlying),
                    old_right,
                    float(old_strike),
                    old_expiry,
                    ("", "BOT"),
                    str(close_id),
                    CloseReason.ROLL.value,
                )
            )
        if contracts is None:
            contracts = origin.get("contracts")
    return legs, (float(contracts) if contracts is not None else None)


def _leg_executions(
    fills: list[Any],
    leg: _Leg,
    ib_order_id: int | None,
    topup: bool,
    placed_at: datetime | None,
    claimable: Any,
) -> list[Any]:
    """The executions of *leg*, oldest first. A fresh recovery takes only what no other order has
    claimed. A top-up takes every execution of this very order (its recorded ones too: the booked
    quantity is what says how much is already in), and never one from before the order was placed
    (an order id reused after a Gateway restart)."""
    out = []
    for f in fills:
        if not _exec_on_contract(f, leg.underlying, leg.right, leg.strike, leg.expiry):
            continue
        if _exec_side(f) not in leg.sides:
            continue
        if topup:
            ex = getattr(f, "execution", None)
            if getattr(ex, "orderId", None) != ib_order_id:
                continue
            when = _as_utc(getattr(ex, "time", None))
            placed = _as_utc(placed_at)
            if when and placed and when < placed - timedelta(minutes=1):
                continue
        elif not claimable(f, ib_order_id):
            continue
        out.append(f)
    return sorted(out, key=lambda f: _as_utc(getattr(f.execution, "time", None)) or _EPOCH)


def _unrecorded(
    execs: list[Any], recorded_qty: float
) -> list[tuple[float, float, str | None, float]]:
    """``(shares, price, execId, commission)`` of what *execs* hold beyond their first *recorded_qty*
    shares. The executor books one FillRow for a fill that arrived in pieces and keeps only the
    last execId on it, so which executions are in is told by quantity, oldest first, never by id."""
    skip = recorded_qty
    out: list[tuple[float, float, str | None, float]] = []
    for f in execs:
        ex = f.execution
        shares = float(getattr(ex, "shares", 0.0) or 0.0)
        if shares <= 0:
            continue
        if skip >= shares - 1e-9:
            skip -= shares
            continue
        take = shares - skip
        skip = 0.0
        cr = getattr(f, "commissionReport", None)
        c = getattr(cr, "commission", None) if cr is not None else None
        out.append(
            (
                take,
                float(getattr(ex, "price", 0.0) or 0.0),
                getattr(ex, "execId", None),
                float(c) * take / shares if c else 0.0,
            )
        )
    return out


def _recover_entry_order(
    order_id: int,
    candidate_id: str,
    ib_order_id: int | None,
    topup: bool,
    placed_at: datetime | None,
    fills: list[Any],
    claimable: Any,
    claimed_exec_ids: set[str],
    is_live: bool,
) -> tuple[str, bool] | None:
    """Book what the broker's executions hold beyond what the order's FillRows already do, on every
    leg the order trades, and move the row to ``filled`` or ``partial``. Returns the Telegram line
    and whether this was the order's first recovery, or None when nothing new was found.

    Idempotent: a second pass finds the booked quantity equal to the broker's and adds nothing.
    """
    with session_scope() as s:
        order = s.get(OrderRow, order_id)
        if order is None or order.state not in _ENTRY_RECOVERY_STATES:
            return None
        cand = s.execute(
            select(CandidateRow).where(CandidateRow.candidate_id == candidate_id)
        ).scalar_one_or_none()
        built = _entry_legs(s, candidate_id, cand, dict(order.snapshot or {}))
        if built is None:
            return None
        legs, contracts = built
        is_roll = len(legs) > 1

        totals: dict[str, tuple[float, float]] = {}  # action -> (qty, notional) booked incl. now
        added: dict[str, tuple[float, float]] = {}  # action -> (qty, notional) booked now
        for leg in legs:
            recorded = s.execute(
                select(FillRow.filled_qty, FillRow.avg_price).where(
                    FillRow.order_id == order_id, FillRow.action == leg.action
                )
            ).all()
            rec_qty = sum(float(q or 0.0) for q, _ in recorded)
            rec_notional = sum(float(q or 0.0) * float(p or 0.0) for q, p in recorded)
            execs = _leg_executions(fills, leg, ib_order_id, topup, placed_at, claimable)
            new = _unrecorded(execs, rec_qty)
            new_qty = sum(n[0] for n in new)
            new_notional = sum(n[0] * n[1] for n in new)
            totals[leg.action] = (rec_qty + new_qty, rec_notional + new_notional)
            if new_qty <= 1e-9:
                continue
            added[leg.action] = (new_qty, new_notional)
            exec_ids = [n[2] for n in new if n[2] is not None]
            s.add(
                FillRow(
                    order_id=order_id,
                    candidate_id=leg.candidate_id,
                    action=leg.action,
                    filled_qty=new_qty,
                    avg_price=new_notional / new_qty,
                    commission=sum(n[3] for n in new) or None,
                    close_reason=leg.close_reason,
                    ib_exec_id=exec_ids[-1] if exec_ids else None,
                    is_live=is_live,
                )
            )
            claimed_exec_ids.update(exec_ids)
        if not added:
            return None

        sell_qty, sell_notional = totals["SELL"]
        buy_qty, buy_notional = totals.get("BUY", (0.0, 0.0))
        order.filled_qty = max(sell_qty, buy_qty) if is_roll else sell_qty
        if is_roll:
            if (
                sell_qty > 0 and buy_qty > 0
            ):  # the combo's net, negative for a credit (the executor's sign)
                order.avg_fill_price = buy_notional / buy_qty - sell_notional / sell_qty
            wanted = contracts if contracts is not None else sell_qty
            complete = sell_qty >= wanted - 1e-9 and buy_qty >= wanted - 1e-9
        else:
            order.avg_fill_price = sell_notional / sell_qty
            complete = sell_qty >= (contracts if contracts is not None else sell_qty) - 1e-9
        was_working = order.state == OrderState.SUBMITTED
        order.state = OrderState.FILLED if complete else OrderState.PARTIAL
        if complete or not topup:
            order.detail = (
                "Recovered roll from reqExecutions" if is_roll else "Recovered from reqExecutions"
            )
            if not complete and was_working:
                # A ``submitted`` row may still be working at IBKR for the rest (R-1): keep the
                # marker, so the rest still counts as working (``storage.orders``) until the stale
                # resolver hears from the broker that it is gone (Section K review).
                order.detail = f"{_UNCONFIRMED}; {order.detail}"
        underlying = legs[0].underlying
        if is_roll:
            new_leg, old_leg = added.get("SELL"), added.get("BUY")
            line = f"♻️ Recovered a missed roll: {underlying} " + ", ".join(
                part
                for part in (
                    new_leg
                    and f"sold {new_leg[0]:.0f} {legs[0].strike:g}{legs[0].right} @ {new_leg[1] / new_leg[0]:.2f}",
                    old_leg
                    and f"bought back {old_leg[0]:.0f} {legs[1].strike:g}{legs[1].right} @ {old_leg[1] / old_leg[0]:.2f}",
                )
                if part
            )
        else:
            qty, notional = added["SELL"]
            line = f"♻️ Recovered a missed fill: {underlying} {qty:.0f} @ {notional / qty:.2f}"
        log.warning(
            "Fill reconciliation: %s order_id=%s candidate=%s state=%s",
            "topped up" if topup else "recovered",
            order_id,
            candidate_id,
            order.state,
        )
        return f"{line} (order_id={order_id}).", not topup


async def reconcile_orphan_fills(ib: IB, bot: object, chat_id: str) -> None:
    """Recover fills that landed while the service was disconnected or after a failure.

    For any recoverable order (SUBMITTED, or REJECTED/CANCELLED with an ``ib_order_id`` — N8)
    with a matching execution and no FillRow, record the fill, mark the order FILLED/PARTIAL,
    and notify. A roll's two legs are booked as two fills, each from its own executions (the sale
    of the new short, the buy-back of the old), and a ``partial`` entry or roll is topped up with
    executions its FillRows do not yet hold, to ``filled`` once its quantity is reached. Idempotent
    (a pass finds the booked quantity equal to the broker's), so it is safe to run repeatedly — at
    startup and on the intraday cadence.
    """
    now = datetime.now(UTC).replace(tzinfo=None)  # ``created_at`` is naive UTC
    with session_scope() as s:
        rows = (
            s.query(OrderRow)
            .filter(OrderRow.state.in_(_ENTRY_RECOVERY_STATES), OrderRow.ib_order_id.isnot(None))
            .all()
        )
        orphans = [(o.id, o.candidate_id, o.ib_order_id, o.state) for o in rows]
        created = {o.id: o.created_at for o in rows}
        already_filled = {
            fid
            for (fid,) in s.query(FillRow.order_id).filter(
                FillRow.order_id.in_([o.id for o in rows] or [-1])
            )
        }

    def _eligible(o: tuple[int, str, int | None, str]) -> bool:
        order_id, candidate_id, _ib_id, state = o
        # A stock order (risk-envelope Task 31: ``repair:`` / ``les:`` / ``manual:``) records no
        # option fill: its executions reach the books through the broker-truth ledger, never ``fills``.
        if _is_stock_order_id(candidate_id):
            return False
        if state == OrderState.PARTIAL:
            # An order that went ``partial`` may have more executions than it recorded.
            placed = created.get(order_id)
            return placed is None or now - placed <= _TOPUP_WINDOW
        return order_id not in already_filled

    orphans = [o for o in orphans if _eligible(o)]
    if not orphans:
        # Nothing to recover, but a row the executors left working (a ``partial`` close is never a
        # recovery candidate) may still need the broker's word (Section K review).
        await resolve_stale_submitted(ib)
        return

    fills = await _req_executions_bounded(ib, "Fill reconciliation")
    if fills is None:
        return

    # An execution is claimable by at most one order. Drop executions already recorded
    # (by execId), and never let the contract-match fallback hand an execution to an order
    # other than the one IBKR says placed it: a cancelled attempt and its re-queued retry share
    # a candidate and a contract, so the fallback alone gave the retry's fill to the cancelled
    # order too (2026-10-01: GOOGL order 15 recorded order 17's 2 @ 2.98 a second time).
    with session_scope() as s:
        claimed_exec_ids = {
            e for (e,) in s.query(FillRow.ib_exec_id).filter(FillRow.ib_exec_id.isnot(None))
        }
        known_ib_order_ids = {
            i for (i,) in s.query(OrderRow.ib_order_id).filter(OrderRow.ib_order_id.isnot(None))
        }

    def _claimable(f: Any, ib_order_id: int | None) -> bool:
        ex = getattr(f, "execution", None)
        if getattr(ex, "execId", None) in claimed_exec_ids:
            return False
        exec_order_id = getattr(ex, "orderId", None)
        return exec_order_id == ib_order_id or exec_order_id not in known_ib_order_ids

    is_live = bool(get_config().is_live)
    recovered = 0
    close_orphans = [o for o in orphans if o[1].startswith(_CLOSE_PREFIX)]
    orphans = [o for o in orphans if not o[1].startswith(_CLOSE_PREFIX)]
    for order_id, candidate_id, ib_order_id, _state in close_orphans:
        if ib_order_id is not None and await _recover_close_fill(
            order_id,
            candidate_id,
            ib_order_id,
            created[order_id],
            # A top-up reads its own booked executions too: quantity says what is in, not ids.
            fills
            if _state == OrderState.PARTIAL
            else [f for f in fills if _claimable(f, ib_order_id)],
            claimed_exec_ids,
            is_live,
            bot,
            chat_id,
        ):
            recovered += 1
    for order_id, candidate_id, ib_order_id, state in orphans:
        done = _recover_entry_order(
            order_id,
            candidate_id,
            ib_order_id,
            state == OrderState.PARTIAL,
            created[order_id],
            fills,
            _claimable,
            claimed_exec_ids,
            is_live,
        )
        if done is None:
            continue
        line, first = done
        if first:
            record_outcome(candidate_id, FILLED)
        recovered += 1
        try:
            await bot.send_message(chat_id=chat_id, text=line)  # type: ignore[attr-defined]
        except Exception:
            log.exception("Fill reconciliation: failed to notify for order_id=%s", order_id)

    if recovered:
        log.warning("Fill reconciliation: recovered %d missed fill(s)", recovered)

    # After the recovery above (a row it moved is no longer ``submitted``): what the broker says is
    # gone from an earlier session stops blocking its candidate.
    await resolve_stale_submitted(ib, executions=fills)


_CLOSE_PREFIX = "close:"
_ET = ZoneInfo("America/New_York")
# The detail an executor writes when the broker could not confirm a cancel (R-1, settle_terminal):
# the rest of that order may still fill, so ``storage.orders`` and ``_close_blocked`` count it.
_UNCONFIRMED = "cancel not confirmed"
_SETTLED_PARTIAL = "partial; the rest is not at the broker (stale)"


def _parse_close_id(candidate_id: str) -> tuple[str, date, float, str] | None:
    """``close:{underlying}:{YYYYMMDD}:{strike}:{right}`` → its contract, or None."""
    parts = candidate_id.split(":")
    if len(parts) != 5:
        return None
    expiry = _expiry_to_date(parts[2])
    try:
        strike = float(parts[3])
    except ValueError:
        return None
    if expiry is None or parts[4] not in ("C", "P"):
        return None
    return parts[1], expiry, strike, parts[4]


def _as_utc(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _is_close_execution(
    f: Any, ib_order_id: int, contract: tuple[str, date, float, str], placed_at: datetime | None
) -> bool:
    """A BOT execution of *this* close order: order id AND contract must both match.

    The order id alone is not proof: IBKR order ids restart after a Gateway restart
    (2026-10-05/06: two different closes both carry 188).
    """
    ex = getattr(f, "execution", None)
    con = getattr(f, "contract", None)
    if ex is None or con is None or getattr(ex, "orderId", None) != ib_order_id:
        return False
    if str(getattr(ex, "side", "") or "").upper() != "BOT":
        return False
    underlying, expiry, strike, right = contract
    if getattr(con, "symbol", None) != underlying:
        return False
    if str(getattr(con, "right", "") or "")[:1].upper() != right:
        return False
    if abs(float(getattr(con, "strike", 0.0) or 0.0) - strike) > 1e-3:
        return False
    if _expiry_to_date(str(getattr(con, "lastTradeDateOrContractMonth", ""))) != expiry:
        return False
    exec_time = _as_utc(getattr(ex, "time", None))
    placed = _as_utc(placed_at)
    return not (exec_time and placed and exec_time < placed - timedelta(minutes=1))


async def _recover_close_fill(
    order_id: int,
    candidate_id: str,
    ib_order_id: int,
    placed_at: datetime | None,
    fills: list[Any],
    claimed_exec_ids: set[str],
    is_live: bool,
    bot: object,
    chat_id: str,
) -> bool:
    """Record a buy-to-close the system placed but lost track of (2026-10-02 TQQQ 74P).

    ``close_short_position`` leaves an order SUBMITTED when it errors after placeOrder (older
    rows say REJECTED; a timeout cancel can also race a fill). Its BUY execution is the
    system's own order id, so ``reconcile_external_closes`` deliberately skips it — this is
    the only pass that can record it. The fill goes on the short it closes. A close still
    SUBMITTED from an earlier ET day with no execution was a DAY order that ended unfilled:
    mark it CANCELLED so it stops blocking the next close of that position.

    A ``partial`` close is topped up with what its FillRows do not hold yet (2026-12-30), as an
    entry is. A close always asks for the whole short, so it is ``filled`` when the short it
    closes is flat in the record, and ``partial`` while contracts of it are still open; a row that
    was still working then keeps the ``cancel not confirmed`` marker (a second close stays
    blocked until ``resolve_stale_submitted`` hears from the broker). A short the system did not
    open has no record to measure against and reads ``filled``.
    """
    contract = _parse_close_id(candidate_id)
    if contract is None:
        return False
    matched = [f for f in fills if _is_close_execution(f, ib_order_id, contract, placed_at)]
    if not matched:
        placed = _as_utc(placed_at)
        if placed is not None and placed.astimezone(_ET).date() < datetime.now(_ET).date():
            with session_scope() as s:
                order = s.get(OrderRow, order_id)
                if order is not None and order.state == OrderState.SUBMITTED:
                    order.state = OrderState.CANCELLED
                    order.detail = "DAY close order ended with no execution (reconciliation)"
                    log.warning(
                        "Fill reconciliation: close order_id=%s from an earlier day had no "
                        "execution; marked cancelled",
                        order_id,
                    )
        return False

    matched.sort(key=lambda f: _as_utc(getattr(f.execution, "time", None)) or _EPOCH)
    underlying, expiry, strike, right = contract
    with session_scope() as s:
        order = s.get(OrderRow, order_id)
        if order is None or order.state not in _ENTRY_RECOVERY_STATES:
            return False
        booked = s.execute(
            select(FillRow.filled_qty, FillRow.avg_price, FillRow.candidate_id).where(
                FillRow.order_id == order_id, FillRow.action == "BUY"
            )
        ).all()
        booked_qty = sum(float(q or 0.0) for q, _, _ in booked)
        booked_notional = sum(float(q or 0.0) * float(p or 0.0) for q, p, _ in booked)
        new = _unrecorded(matched, booked_qty)
        total_qty = sum(n[0] for n in new)
        if total_qty <= 1e-9:
            return False
        notional = sum(n[0] * n[1] for n in new)
        avg_price = notional / total_qty
        commission = sum(n[3] for n in new)
        exec_id = next((n[2] for n in reversed(new) if n[2] is not None), None)
        short_id = open_short_candidate_id(s, underlying, right, strike, expiry)
        fill_candidate = str(booked[0][2]) if booked else (short_id or candidate_id)
        was_working = order.state == OrderState.SUBMITTED or (order.detail or "").startswith(
            _UNCONFIRMED
        )
        order.filled_qty = booked_qty + total_qty
        order.avg_fill_price = (booked_notional + notional) / order.filled_qty
        s.add(
            FillRow(
                order_id=order_id,
                candidate_id=fill_candidate,
                action="BUY",
                filled_qty=total_qty,
                avg_price=avg_price,
                commission=commission or None,
                close_reason=order.close_reason,  # the reason the close was placed with
                ib_exec_id=exec_id,
                is_live=is_live,
            )
        )
        s.flush()
        still_open = open_short_candidate_id(s, underlying, right, strike, expiry) == fill_candidate
        if not still_open:
            order.state = OrderState.FILLED
            order.detail = "Recovered close fill from reqExecutions"
        else:
            order.state = OrderState.PARTIAL
            order.detail = "Recovered part of the close from reqExecutions"
            if was_working:
                order.detail = f"{_UNCONFIRMED}; {order.detail}"
    claimed_exec_ids.update(
        e for f in matched if (e := getattr(f.execution, "execId", None)) is not None
    )
    log.warning(
        "Fill reconciliation: recovered close fill for order_id=%s %s qty=%.0f @ %.2f",
        order_id,
        candidate_id,
        total_qty,
        avg_price,
    )
    try:
        await bot.send_message(  # type: ignore[attr-defined]
            chat_id=chat_id,
            text=(
                f"♻️ Recovered a missed close: bought back {total_qty:.0f} {underlying} "
                f"{strike:g}{right} @ {avg_price:.2f} (order_id={order_id})."
            ),
        )
    except Exception:
        log.exception("Fill reconciliation: failed to notify for order_id=%s", order_id)
    return True


async def resolve_stale_submitted(
    ib: Any, *, today: date | None = None, executions: list[Any] | None = None
) -> int:
    """End an entry or roll still ``submitted``, or any option row still ``partial`` with an
    unconfirmed cancel, from an earlier ET day, from the broker's word.

    A DAY order cannot work past its session, but "it must be over" is a guess the executors no
    longer make (audit 2026-12-15, R-1): a row an executor left ``submitted`` because the broker
    could not confirm its cancel stays so, blocking a second order on its candidate, until the
    broker is asked. A row is ``cancelled`` (detail ``not at broker (stale)``) only when it has no
    fill, none of the broker's executions carries its id and underlying (it filled and could not
    be placed: left alone), and the broker's open orders were read and do not list it. A broker
    that cannot be read, or lists the order, leaves it. Stock orders (``repair:`` / ``les:`` /
    ``manual:``, ``resolve_stale_stock_orders``) and closes (``_recover_close_fill``) are not
    touched. Returns the rows moved. Never raises.

    A ``partial`` row whose detail starts ``cancel not confirmed`` (an entry, a roll **or a close**:
    the executors leave it so when the rest may still fill) blocked for good: ``_close_blocked``
    refused every later close of the rest of the short, and ``storage.orders`` held its unfilled
    contracts against the name's shares (Section K review). The same rule settles it: no execution
    of its id and underlying in the broker's list, and the broker's open orders read and not
    listing it. The fill stands: the state stays ``partial`` and only the marker goes (detail
    ``partial; the rest is not at the broker (stale)``). A part close's later fill of the rest is
    not booked here (closes are not topped up); the next close is still sized from the broker's
    position (``_position_matches_ledger``).

    *executions* is what ``reqExecutions`` just returned (``reconcile_orphan_fills`` passes it);
    when None they are requested here, and an unreadable answer leaves every row, since an order
    that filled is not open either.

    Known limit (the one ``_recover_close_fill`` has too): ``reqExecutions`` reaches back only a
    few sessions, so a row that filled while this process was down the whole time ends ``cancelled``;
    the trade ledger (Flex / CSV import) holds the true fill.
    """
    from src.common.market_hours import today_et

    day = today or today_et()
    start = datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC).replace(tzinfo=None)
    with session_scope() as s:
        rows = (
            s.query(OrderRow)
            .filter(
                OrderRow.state == OrderState.SUBMITTED,
                OrderRow.ib_order_id.isnot(None),
                OrderRow.created_at < start,
            )
            .all()
        )
        marked = (
            s.query(OrderRow)
            .filter(
                OrderRow.state == OrderState.PARTIAL,
                OrderRow.ib_order_id.isnot(None),
                OrderRow.created_at < start,
                OrderRow.detail.like(f"{_UNCONFIRMED}%"),
            )
            .all()
        )
        has_fill = {
            fid
            for (fid,) in s.query(FillRow.order_id).filter(
                FillRow.order_id.in_([o.id for o in rows] or [-1])
            )
        }
        stale = [
            (o.id, o.candidate_id, int(o.ib_order_id), (o.snapshot or {}).get("underlying"))
            for o in rows
            if o.ib_order_id is not None
            and o.id not in has_fill
            and not _is_stock_order_id(o.candidate_id)
            and not o.candidate_id.startswith(_CLOSE_PREFIX)
        ] + [
            (
                o.id,
                o.candidate_id,
                int(o.ib_order_id),
                (o.snapshot or {}).get("underlying")
                or (_parse_close_id(o.candidate_id) or (None,))[0],
            )
            for o in marked
            if o.ib_order_id is not None and not _is_stock_order_id(o.candidate_id)
        ]
        known = {
            c: u
            for c, u in s.query(CandidateRow.candidate_id, CandidateRow.underlying).filter(
                CandidateRow.candidate_id.in_([r[1] for r in stale] or [""])
            )
        }
    if not stale:
        return 0
    fills = (
        executions
        if executions is not None
        else await _req_executions_bounded(ib, "Stale-row resolution")
    )
    if fills is None:
        return 0

    moved = 0
    for order_id, candidate_id, ib_order_id, snap_underlying in stale:
        underlying = known.get(candidate_id) or snap_underlying
        if any(
            getattr(getattr(f, "execution", None), "orderId", None) == ib_order_id
            and (
                underlying is None
                or getattr(getattr(f, "contract", None), "symbol", None) == underlying
            )
            for f in fills
        ):
            log.warning(
                "Stale-row resolution: order_id=%s has a broker execution it could not place; left submitted",
                order_id,
            )
            continue
        listed = await broker_lists_order(ib, ib_order_id, None)
        if listed is None:
            break  # the broker cannot be read: leave this and the rest for the next pass
        if listed:
            continue  # still working at IBKR
        with session_scope() as s:
            row = s.get(OrderRow, order_id)
            if row is not None and row.state == OrderState.SUBMITTED:
                row.state = OrderState.CANCELLED
                row.detail = "not at broker (stale)"
                moved += 1
            elif (
                row is not None
                and row.state == OrderState.PARTIAL
                and (row.detail or "").startswith(_UNCONFIRMED)
            ):
                row.detail = _SETTLED_PARTIAL  # the fill stands; nothing of it is working now
                moved += 1
        log.warning(
            "Stale-row resolution: order_id=%s (%s) from an earlier day is not at the broker; settled",
            order_id,
            candidate_id,
        )
    return moved


def _net_short_qty(session, candidate_id: str) -> float:
    """Σ SELL qty − Σ BUY qty for a candidate. > 0 means the short is still (partly) open."""
    rows = session.execute(
        select(FillRow.action, FillRow.filled_qty).where(FillRow.candidate_id == candidate_id)
    ).all()
    sold = sum(q for a, q in rows if (a or "SELL").upper() == "SELL")
    bought = sum(q for a, q in rows if (a or "SELL").upper() == "BUY")
    return float(sold - bought)


def _buy_option_executions(fills: list) -> list:
    """IBKR Fill objects that are option buy-to-close executions (secType OPT, side BOT)."""
    out = []
    for f in fills:
        ex = getattr(f, "execution", None)
        contract = getattr(f, "contract", None)
        if ex is None or contract is None:
            continue
        if str(getattr(contract, "secType", "") or "").upper() != "OPT":
            continue
        if str(getattr(ex, "side", "") or "").upper() != "BOT":
            continue
        out.append(f)
    return out


async def reconcile_external_closes(ib: IB, bot: object, chat_id: str) -> None:
    """Record manual buy-to-close executions (done outside the system) as BUY FillRows.

    For each option BUY execution not already recorded (idempotent on IBKR ``execId``), find the
    original short position — a candidate with a SELL fill on the same contract that is still net
    short — and write a BUY FillRow under *that* candidate_id. This flips the ledger outcome from
    ``expired_worthless`` to ``closed_early`` and makes EOD cashflow include the debit (F7).

    Strictly additive: it only records proven broker executions; it never places or cancels.
    """
    fills = await _req_executions_bounded(ib, "External-close reconciliation")
    if fills is None:
        return

    buys = _buy_option_executions(fills)
    if not buys:
        return

    is_live = bool(get_config().is_live)
    recovered: list[tuple[str, float, float]] = []  # (symbol, qty, price) for notification

    with session_scope() as s:
        recorded_exec_ids = {
            e for (e,) in s.query(FillRow.ib_exec_id).filter(FillRow.ib_exec_id.isnot(None))
        }
        # Orders the system placed itself (profit-take/loss-exit closes, rolls). Their fills are
        # recorded by their own code path, which stores one execId per order — so a close that
        # fills across several executions leaves the others "unrecorded" here (2026-10-02: a
        # GOOGL loss-exit filled 1+1; the second execution was re-recorded as a manual close).
        own_ib_order_ids = {
            i for (i,) in s.query(OrderRow.ib_order_id).filter(OrderRow.ib_order_id.isnot(None))
        }
        for f in buys:
            ex = f.execution
            # The hedge book's buys (risk-envelope Task 33, §3.10.10 item 9): kept out of OrderRow,
            # so the own-order skip below cannot see them; never a manual close of a wheel short.
            if str(getattr(ex, "orderRef", "") or "").startswith("hedge:"):
                continue
            exec_id = getattr(ex, "execId", None)
            if not exec_id or exec_id in recorded_exec_ids:
                continue  # already recorded (incl. system auto-closes) → never double-count
            exec_order_id = getattr(ex, "orderId", None)
            if exec_order_id and exec_order_id in own_ib_order_ids:
                continue  # one of our own orders, not a manual close

            contract = f.contract
            symbol = getattr(contract, "symbol", None)
            right = str(getattr(contract, "right", "") or "")[:1].upper()
            strike = float(getattr(contract, "strike", 0.0) or 0.0)
            expiry = _expiry_to_date(str(getattr(contract, "lastTradeDateOrContractMonth", "")))
            shares = float(getattr(ex, "shares", 0.0) or 0.0)
            price = float(getattr(ex, "price", 0.0) or 0.0)
            if (
                not symbol
                or right not in ("C", "P")
                or strike <= 0
                or expiry is None
                or shares <= 0
            ):
                continue

            # Match to a candidate we actually sold on this exact contract.
            candidates = (
                s.execute(
                    select(CandidateRow)
                    .join(FillRow, FillRow.candidate_id == CandidateRow.candidate_id)
                    .where(
                        CandidateRow.underlying == symbol,
                        CandidateRow.right == right,
                        CandidateRow.expiry == expiry,
                        FillRow.action == "SELL",
                    )
                )
                .scalars()
                .all()
            )
            cand = next(
                (c for c in candidates if abs((c.strike or 0.0) - strike) < 1e-3),
                None,
            )
            if cand is None:
                continue  # we never sold this contract → not a close of one of our shorts
            if _net_short_qty(s, cand.candidate_id) <= 0:
                continue  # already fully bought back

            cr = getattr(f, "commissionReport", None)
            commission = float(getattr(cr, "commission", 0.0) or 0.0) if cr is not None else 0.0
            entry_order = (
                s.execute(
                    select(OrderRow)
                    .where(OrderRow.candidate_id == cand.candidate_id)
                    .order_by(OrderRow.created_at.desc())
                )
                .scalars()
                .first()
            )
            s.add(
                FillRow(
                    order_id=entry_order.id if entry_order is not None else 0,
                    candidate_id=cand.candidate_id,
                    action="BUY",
                    filled_qty=shares,
                    avg_price=price,
                    commission=commission or None,
                    close_reason=CloseReason.MANUAL.value,
                    ib_exec_id=exec_id,
                    is_live=is_live,
                )
            )
            recorded_exec_ids.add(exec_id)
            recovered.append((symbol, shares, price))
            log.warning(
                "External-close reconciliation: recorded manual buy-to-close %s %s %.0f @ %.2f "
                "(candidate=%s execId=%s)",
                symbol,
                right,
                shares,
                price,
                cand.candidate_id,
                exec_id,
            )

    for symbol, qty, price in recovered:
        try:
            await bot.send_message(  # type: ignore[attr-defined]
                chat_id=chat_id,
                text=(
                    f"♻️ Recorded a manual close detected at the broker: {symbol} "
                    f"bought {qty:.0f} @ {price:.2f}. Ledger + EOD cashflow updated."
                ),
            )
        except Exception:
            log.exception("External-close reconciliation: failed to notify for %s", symbol)

    if recovered:
        log.warning("External-close reconciliation: recorded %d manual close(s)", len(recovered))
