"""Turns an approved spread into a fill: simulated (shadow) or a laddered paper combo order.

Paper opens are re-gated: the spread is repriced from fresh leg quotes and run through the
caller's ``recheck`` — the same ``risk.validate`` — immediately before the order is sent (the
core invariant's second gate run). An unfilled order is cancelled; a partial fill is reported
as what it is. Shadow fills pay the cost standard on each leg (``menu.slippage_per_leg``: the
measured crossing plus its margin, and ``menu.cost_per_contract``: commission plus exchange fee)
so shadow P&L is not flattered by mid-price fills.

An order this module could not see to the end — the socket dropped while working it, the cancel
was not confirmed, or a refused ladder step left the order live while ib_async called it
cancelled — is reported with an ``UNRESOLVED`` reason: it may still be live at IBKR, so the
service blocks entries and the next close waits until the broker shows it gone. A not-completely-
filled order is never reported cancelled on the library's word: ``src/ibkr/order_state.py::
settle_terminal`` cancels what is working and asks the broker's open orders (audit 2026-12-15,
S-1, A4-F01).
The combo fill price's sign is not trusted (plan Task 11 Step 9 is still unverified): the
magnitude is used, and a sign or a price outside the ladder is flagged for the operator.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from src.common.config import SpreadsCfg
from src.common.schemas import ChainOption, SpreadCandidate, SpreadPosition, SpreadVerdict
from src.ibkr.order_state import settle_terminal
from src.spreads.manager import debit_to_close
from src.spreads.menu import cost_per_contract, slippage_per_leg
from src.spreads.orders import (
    build_close_order,
    build_open_order,
    credit_ladder,
    debit_ladder,
    round_tick,
)
from src.spreads.selector import refresh_candidate

log = logging.getLogger(__name__)


class Requoter(Protocol):
    async def requote(self, legs: list[ChainOption]) -> list[ChainOption]: ...
    async def spot(self) -> float | None: ...


@dataclass(frozen=True)
class FillResult:
    filled_qty: int
    price: float | None  # per share: credit for an open, debit for a close
    commission: float  # positive cost
    perm_id: int | None = None
    ib_order_id: int | None = None
    reason: str | None = None
    order_ref: str = ""


# ``modify_rejected_live``: a ladder step was refused, ib_async read the trade Cancelled, and the
# broker still lists the order after a real cancel (the library said done, the broker says live).
UNRESOLVED = ("connection_lost", "cancel_unconfirmed", "modify_rejected_live")


@dataclass(frozen=True)
class LateFill:
    """Contracts an unresolved order filled after ``_work`` returned (2026-11-10: a close whose
    cancel went unconfirmed filled 2 more lots 27 s later and spreads.db never saw them)."""

    order_ref: str
    filled_qty: int  # newly filled since the last report
    price: float | None  # per-share magnitude of those new fills
    commission: float
    perm_id: int | None
    ib_order_id: int | None
    done: bool  # the order is finished at IBKR: nothing more will fill


@dataclass
class _Watch:
    trade: Any
    reported: int
    reported_avg: float | None  # magnitude, per share
    since: datetime
    # The broker held the order though the library called it done: ib_async's "done" is not the
    # end of this watch, only a fill (or the day) is.
    broker_live: bool = False


def open_ref(cfg: SpreadsCfg, spread_id: str) -> str:
    return f"{cfg.order_ref_prefix}{spread_id}"


def close_ref(cfg: SpreadsCfg, spread_id: str) -> str:
    return f"{cfg.order_ref_prefix}{spread_id}:X"


def _right(side: str) -> str:
    return "P" if side == "put" else "C"


def _match(quotes: list[ChainOption], strike: float, right: str) -> ChainOption | None:
    return next((x for x in quotes if x.right == right and abs(x.strike - strike) < 1e-6), None)


def _reported_commissions(trade: Any) -> list[float]:
    """One entry per leg fill: its reported commission (positive), or 0.0 while none has arrived.

    IBKR also reports the combo itself as a ``secType="BAG"`` execution whose commission is
    always 0 (the legs carry it — seen on paper, 2026-10-08); counting it would make every fill
    wait out ``commission_wait_seconds`` and fall back to the estimate."""
    out: list[float] = []
    for f in getattr(trade, "fills", []) or []:
        if getattr(getattr(f, "contract", None), "secType", "") == "BAG":
            continue
        rep = getattr(f, "commissionReport", None)
        try:
            c = float(getattr(rep, "commission", 0.0) or 0.0)
        except (TypeError, ValueError):
            c = 0.0
        out.append(abs(c) if math.isfinite(c) and abs(c) < 1e9 else 0.0)
    return out


class SpreadExecutor:
    def __init__(
        self,
        ib: Any,
        broker: Requoter,
        cfg: SpreadsCfg,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        poll_seconds: float = 0.25,
        commission_wait_seconds: float = 2.0,
        cancel_wait_seconds: float = 5.0,
    ) -> None:
        self.ib = ib
        self.broker = broker
        self.cfg = cfg
        self.now = now
        self.poll = poll_seconds
        self.commission_wait = commission_wait_seconds
        self.cancel_wait = cancel_wait_seconds
        self._watch: dict[str, _Watch] = {}  # order_ref -> an order that may still fill

    def late_fills(self) -> list[LateFill]:
        """Fills an unresolved order took after it was reported, and whether it is now done.

        ib_async keeps updating the ``Trade`` it returned from ``placeOrder`` after the executor
        stops polling, so the late fills are read off that object. A watch is dropped once its
        order is done, or after a day (a reconnect can leave the object frozen)."""
        out: list[LateFill] = []
        now = self.now()
        for ref, w in list(self._watch.items()):
            st = w.trade.orderStatus
            filled = int(getattr(st, "filled", 0) or 0)
            done = bool(w.trade.isDone())
            if done and w.broker_live and str(getattr(st, "status", "")) != "Filled":
                done = False  # a refused re-price reads Cancelled while the order is live
            extra = filled - w.reported
            price: float | None = None
            if extra > 0:
                avg = abs(float(getattr(st, "avgFillPrice", 0.0) or 0.0))
                prior = (w.reported_avg or 0.0) * w.reported
                price = round(max(0.0, (avg * filled - prior) / extra), 4)
                w.reported, w.reported_avg = filled, avg
            if extra > 0 or done:
                out.append(
                    LateFill(
                        order_ref=ref,
                        filled_qty=max(0, extra),
                        price=price,
                        commission=2 * max(0, extra) * cost_per_contract(self.cfg),
                        perm_id=int(getattr(w.trade.order, "permId", 0) or 0) or None,
                        ib_order_id=int(getattr(w.trade.order, "orderId", 0) or 0) or None,
                        done=done,
                    )
                )
            if done or (now - w.since).total_seconds() > 86_400:
                self._watch.pop(ref, None)
        return out

    async def open(
        self,
        c: SpreadCandidate,
        contracts: int,
        recheck: Callable[[SpreadCandidate], SpreadVerdict],
    ) -> FillResult:
        x = self.cfg.execution
        ref = open_ref(self.cfg, c.spread_id)
        if self.cfg.mode == "shadow":
            credit = round(c.credit_mid - 2 * slippage_per_leg(self.cfg), 4)
            if credit <= 0:
                return FillResult(0, None, 0.0, reason="shadow_credit_nonpositive", order_ref=ref)
            return FillResult(
                contracts, credit, 2 * contracts * cost_per_contract(self.cfg), order_ref=ref
            )

        right = _right(c.side)
        legs = [
            ChainOption(strike=c.short_strike, right=right, expiry=c.expiry, con_id=c.short_con_id),  # type: ignore[arg-type]
            ChainOption(strike=c.long_strike, right=right, expiry=c.expiry, con_id=c.long_con_id),  # type: ignore[arg-type]
        ]
        spot = await self.broker.spot()  # first, so the quotes are as fresh as their stamp
        quotes = await self.broker.requote(legs)
        short_q, long_q = (
            _match(quotes, c.short_strike, right),
            _match(quotes, c.long_strike, right),
        )
        fresh = (
            refresh_candidate(c, short_q, long_q, self.now(), spot)
            if short_q is not None and long_q is not None
            else None
        )
        if fresh is None:
            return FillResult(0, None, 0.0, reason="no_fresh_quote", order_ref=ref)
        verdict = recheck(fresh)
        if not verdict.approved:
            return FillResult(
                0, None, 0.0, reason="regate:" + ",".join(verdict.reasons), order_ref=ref
            )
        qty = max(1, min(contracts, verdict.contracts))
        floor = self.cfg.selection.min_credit_pct_of_width * self.cfg.selection.width
        ladder = credit_ladder(
            fresh.credit_mid, fresh.credit_natural, x.reprice_steps, x.reprice_tick, floor
        )
        if not ladder:
            return FillResult(0, None, 0.0, reason="no_price_above_floor", order_ref=ref)
        bag, order = build_open_order(self.cfg.underlying, fresh, qty, ladder[0], ref)
        filled, avg, commission, perm, oid, unresolved = await self._work(
            bag, order, [-p for p in ladder], x.order_ttl_seconds
        )
        reason = unresolved or (None if filled else "not_filled")
        # A credit is a negative BAG limit, so IBKR should report a negative average. Use the
        # magnitude either way; flag a positive sign or a price off the ladder.
        received = abs(avg) if avg is not None else None
        if avg is not None and received is not None:
            if avg > 0:
                reason = reason or "check_fill:positive_sign"
            elif received < ladder[-1] - x.reprice_tick - 1e-9 or received >= fresh.width:
                # Worse than any limit sent, or more than the spread can be worth.
                reason = reason or "check_fill:off_ladder"
        return FillResult(filled, received, commission, perm, oid, reason, ref)

    async def close(
        self,
        pos: SpreadPosition,
        short_q: ChainOption | None,
        long_q: ChainOption | None,
        *,
        urgent: bool,
    ) -> FillResult:
        x = self.cfg.execution
        ref = close_ref(self.cfg, pos.spread_id)
        mid, nat = debit_to_close(short_q, long_q)
        if self.cfg.mode == "shadow":
            # Width (a full max loss) only when the short leg has no ask at all.
            base = mid if mid is not None else nat if nat is not None else pos.width
            debit = (
                min(pos.width, round(base + 2 * slippage_per_leg(self.cfg), 4))
                if base < pos.width
                else pos.width
            )
            return FillResult(
                pos.contracts, debit, 2 * pos.contracts * cost_per_contract(self.cfg), order_ref=ref
            )
        start = mid if mid is not None else nat
        if start is None:
            return FillResult(0, None, 0.0, reason="no_quote", order_ref=ref)
        cap = min(pos.width, (nat if nat is not None else start) + x.close_max_concession)
        ladder = debit_ladder(start, x.reprice_steps, x.reprice_tick, cap)
        if urgent and nat is not None and nat <= cap and ladder[-1] < round_tick(nat) - 1e-9:
            ladder.append(round_tick(nat))
        bag, order = build_close_order(self.cfg.underlying, pos, pos.contracts, ladder[0], ref)
        filled, avg, commission, perm, oid, unresolved = await self._work(
            bag, order, ladder, x.close_ttl_seconds
        )
        reason = unresolved or (None if filled else "not_filled")
        paid = abs(avg) if avg is not None else None
        if avg is not None and avg < 0:
            reason = reason or "check_fill:negative_sign"
        return FillResult(filled, paid, commission, perm, oid, reason, ref)

    async def _wait_done(self, trade: Any, seconds: float) -> bool:
        deadline = asyncio.get_running_loop().time() + seconds
        while not trade.isDone():
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await asyncio.sleep(self.poll)
        return True

    async def _commission(self, trade: Any, filled: int) -> float:
        """The fills' reported commissions. ib_async creates each Fill with an empty report and
        the real one arrives after the order is Filled, so wait briefly; any fill still without
        one is charged the configured rate (2 legs × contracts) rather than nothing."""
        if filled < 1:
            return sum(_reported_commissions(trade))
        deadline = asyncio.get_running_loop().time() + self.commission_wait
        while True:
            reported = _reported_commissions(trade)
            if reported and all(c > 0 for c in reported):
                return sum(reported)
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(self.poll)
        estimate = 2 * filled * cost_per_contract(self.cfg)
        log.warning(
            "spreads: commission report missing for %s; charging the configured %.2f",
            getattr(trade.order, "orderRef", ""),
            estimate,
        )
        return max(sum(reported), estimate)

    async def _work(
        self, bag: Any, order: Any, lmt_prices: list[float], ttl: float
    ) -> tuple[int, float | None, float, int | None, int | None, str | None]:
        """Place, walk the ladder, cancel what is left. The last item is an ``UNRESOLVED``
        reason when the order may still be live at IBKR."""
        ref = getattr(order, "orderRef", "")
        try:
            trade = self.ib.placeOrder(bag, order)
        except (ConnectionError, OSError):
            log.exception("spreads order %s: could not be sent", ref)
            return 0, None, 0.0, None, None, "not_sent"
        unresolved: str | None = None
        per_step = ttl / max(len(lmt_prices), 1)
        try:
            for i, px in enumerate(lmt_prices):
                if i > 0:
                    if trade.isDone():
                        break
                    order.lmtPrice = px
                    trade = self.ib.placeOrder(bag, order)
                if await self._wait_done(trade, per_step):
                    break
            if int(trade.orderStatus.filled or 0) < int(getattr(order, "totalQuantity", 0) or 0):
                # Not completely filled and no longer working as far as the library knows. That is
                # not proof: a refused ladder step also reads Cancelled while the order is live
                # (A4-F01). Cancel what is working and ask the broker's open orders.
                library_done = bool(trade.isDone())
                settled = await settle_terminal(
                    self.ib, trade, cancel_wait_s=self.cancel_wait, poll_s=self.poll
                )
                if not settled.confirmed_done:
                    unresolved = "modify_rejected_live" if library_done else "cancel_unconfirmed"
                    log.warning("spreads order %s: %s", ref, settled.detail)
        except (ConnectionError, OSError):
            log.exception("spreads order %s: connection lost while working it", ref)
            unresolved = "connection_lost"
        filled = int(trade.orderStatus.filled or 0)
        avg = float(trade.orderStatus.avgFillPrice) if filled else None
        perm = int(getattr(trade.order, "permId", 0) or 0) or None
        oid = int(getattr(trade.order, "orderId", 0) or 0) or None
        commission = await self._commission(trade, filled)
        if unresolved is not None:
            self._watch[ref] = _Watch(
                trade,
                filled,
                abs(avg) if avg is not None else None,
                self.now(),
                broker_live=unresolved == "modify_rejected_live",
            )
        log.info("spreads order %s: filled %d @ %s (%s)", ref, filled, avg, unresolved or "done")
        return filled, avg, commission, perm, oid, unresolved
