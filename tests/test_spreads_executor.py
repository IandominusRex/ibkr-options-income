from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from src.common.config import get_config
from src.common.schemas import ChainOption, SpreadCandidate, SpreadPosition, SpreadVerdict
from src.spreads.executor import SpreadExecutor

NOW = datetime(2026, 10, 7, 14, 30, tzinfo=UTC)
TODAY = date(2026, 10, 7)
_BASE = get_config().spreads
FAST = _BASE.execution.model_copy(
    update={
        "order_ttl_seconds": 0.2,
        "close_ttl_seconds": 0.2,
        "reprice_steps": 3,
        "reprice_tick": 0.01,
        "close_max_concession": 0.10,
        "shadow_slippage_per_leg": 0.02,
        "slippage_margin_per_leg": 0.0,  # 0.02 a leg all told: the mechanics, pinned
        "commission_per_contract": 0.65,
    }
)
SEL = _BASE.selection.model_copy(update={"width": 5.0, "min_credit_pct_of_width": 0.10})
SHADOW = _BASE.model_copy(update={"mode": "shadow", "execution": FAST, "selection": SEL})
PAPER = _BASE.model_copy(update={"mode": "paper", "execution": FAST, "selection": SEL})


def cand() -> SpreadCandidate:
    return SpreadCandidate(
        spread_id="s1",
        side="put",
        expiry=TODAY,
        short_strike=679.0,
        long_strike=674.0,
        width=5.0,
        short_con_id=111,
        long_con_id=222,
        credit_mid=0.61,
        credit_natural=0.56,
        short_delta=-0.12,
        short_leg_spread_pct=0.07,
        long_leg_spread_pct=0.18,
        spot=690.0,
        quote_time=NOW,
    )


def position(contracts: int = 1) -> SpreadPosition:
    return SpreadPosition(
        spread_id="s1",
        mode="paper",
        side="put",
        expiry=TODAY,
        short_strike=679.0,
        long_strike=674.0,
        width=5.0,
        contracts=contracts,
        entry_credit=0.60,
        opened_at=NOW,
        short_con_id=111,
        long_con_id=222,
    )


def q(strike, bid, ask, con) -> ChainOption:
    return ChainOption(
        strike=strike, right="P", expiry=TODAY, bid=bid, ask=ask, delta=-0.1, con_id=con
    )


class FakeBroker:
    def __init__(self, quotes: list[ChainOption], spot: float | None = None) -> None:
        self.quotes = quotes
        self.spot_now = spot

    async def requote(self, legs):
        return self.quotes

    async def spot(self):
        return self.spot_now


class FakeTrade:
    def __init__(self, order) -> None:
        self.order = order
        self.orderStatus = SimpleNamespace(status="Submitted", filled=0, avgFillPrice=0.0)
        self.fills: list[SimpleNamespace] = []

    def isDone(self) -> bool:
        return self.orderStatus.status in ("Filled", "Cancelled")


class FakeIB:
    """Fills when the limit equals *fill_at* (lmtPrice space), optionally partially."""

    def __init__(self, fill_at: float | None, fill_qty: int | None = None) -> None:
        self.fill_at = fill_at
        self.fill_qty = fill_qty
        self.placed: list[float] = []
        self.trade: FakeTrade | None = None
        self.cancelled = False
        self.ignore_cancel = False
        self.drop_after: int | None = None  # raise ConnectionError on this many-th send
        self.report_sign = 1.0  # -1 makes IBKR report a credit as a positive average
        self.commission_each: float | None = None  # None: 0.65 per contract per leg
        # A refused modification (audit 2026-12-15, A4-F01): from the send after this many, the
        # library reads the trade Cancelled while the broker still holds the order.
        self.reject_modify_after: int | None = None
        self.hidden_live = False  # the broker lists the order though the library says it is done
        self.cancel_kills_hidden = True  # a real cancel ends the order the broker still holds

    def placeOrder(self, contract, order):
        if self.drop_after is not None and len(self.placed) >= self.drop_after:
            raise ConnectionError("Not connected")
        self.placed.append(order.lmtPrice)
        if self.trade is None:
            order.permId, order.orderId = 9001, 7
            self.trade = FakeTrade(order)
        if self.reject_modify_after is not None and len(self.placed) > self.reject_modify_after:
            self.trade.orderStatus.status = "Cancelled"
            self.hidden_live = True
            return self.trade
        if self.fill_at is not None and abs(order.lmtPrice - self.fill_at) < 1e-9:
            qty = self.fill_qty or int(order.totalQuantity)
            self.trade.orderStatus.filled = qty
            self.trade.orderStatus.avgFillPrice = order.lmtPrice * self.report_sign
            self.trade.orderStatus.status = "Filled" if qty == order.totalQuantity else "Submitted"
            each = 0.65 * qty if self.commission_each is None else self.commission_each
            # As IBKR reports a combo fill on paper (2026-10-08): the BAG itself, commission 0,
            # then one execution per leg carrying the commission.
            self.trade.fills = [
                SimpleNamespace(
                    contract=SimpleNamespace(secType="BAG"),
                    commissionReport=SimpleNamespace(commission=0.0),
                ),
                *(
                    SimpleNamespace(
                        contract=SimpleNamespace(secType="OPT"),
                        commissionReport=SimpleNamespace(commission=each),
                    )
                    for _ in range(2)
                ),
            ]
        return self.trade

    def cancelOrder(self, order) -> None:
        self.cancelled = True
        assert self.trade is not None
        if not self.ignore_cancel:
            self.trade.orderStatus.status = "Cancelled"
            if self.cancel_kills_hidden:
                self.hidden_live = False

    async def reqOpenOrdersAsync(self) -> list[FakeTrade]:
        """The broker's open orders: the trade while it is working, or while the broker holds it
        though the library has already called it Cancelled."""
        t = self.trade
        return [t] if t is not None and (not t.isDone() or self.hidden_live) else []


def approve(fresh: SpreadCandidate) -> SpreadVerdict:
    return SpreadVerdict(spread_id=fresh.spread_id, approved=True, contracts=2)


def reject(fresh: SpreadCandidate) -> SpreadVerdict:
    return SpreadVerdict(spread_id=fresh.spread_id, approved=False, reasons=["stale_quote"])


async def test_shadow_open_charges_slippage_and_commission() -> None:
    r = await SpreadExecutor(None, FakeBroker([]), SHADOW, now=lambda: NOW).open(cand(), 1, approve)
    assert (
        r.filled_qty == 1 and r.price == pytest.approx(0.57) and r.commission == pytest.approx(1.30)
    )
    assert r.order_ref == "CS:s1"


async def test_shadow_close_uses_mid_plus_slippage_or_the_worst_case() -> None:
    ex = SpreadExecutor(None, FakeBroker([]), SHADOW, now=lambda: NOW)
    r = await ex.close(position(), q(679, 0.38, 0.42, 111), q(674, 0.09, 0.11, 222), urgent=False)
    assert r.price == pytest.approx(0.34)
    worst = await ex.close(position(), None, None, urgent=True)
    assert worst.price == pytest.approx(5.0)


# Review C1 — a winner whose long nobody bids must not be booked as a full max loss.
async def test_shadow_time_stop_close_with_a_no_bid_long_books_the_real_debit() -> None:
    ex = SpreadExecutor(None, FakeBroker([]), SHADOW, now=lambda: NOW)
    r = await ex.close(position(), q(679, 0.03, 0.05, 111), q(674, None, 0.01, 222), urgent=True)
    assert r.price == pytest.approx(0.035 + 0.04)


async def test_paper_close_with_a_no_bid_long_still_sends_an_order() -> None:
    ib = FakeIB(fill_at=0.05)
    ex = SpreadExecutor(ib, FakeBroker([]), PAPER, now=lambda: NOW, poll_seconds=0.01)
    r = await ex.close(position(), q(679, 0.03, 0.05, 111), q(674, None, 0.01, 222), urgent=True)
    assert ib.placed and r.filled_qty == 1 and r.price == pytest.approx(0.05)


async def test_paper_open_walks_the_ladder_until_it_fills() -> None:
    ib = FakeIB(fill_at=-0.60)
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01).open(
        cand(), 1, approve
    )
    assert ib.placed == [-0.61, -0.60]
    assert (r.filled_qty, r.price, r.perm_id, r.ib_order_id) == (1, pytest.approx(0.60), 9001, 7)
    assert r.commission == pytest.approx(1.30)


async def test_paper_open_is_regated_on_fresh_quotes_and_can_be_refused() -> None:
    ib = FakeIB(fill_at=-0.61)
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW).open(cand(), 1, reject)
    assert r.filled_qty == 0 and r.reason == "regate:stale_quote" and ib.placed == []


async def test_paper_open_without_a_fresh_quote_never_sends() -> None:
    ib = FakeIB(fill_at=-0.61)
    r = await SpreadExecutor(ib, FakeBroker([]), PAPER, now=lambda: NOW).open(cand(), 1, approve)
    assert r.reason == "no_fresh_quote" and ib.placed == []


# Review Focus 3 — a partial combo fill keeps what filled.
async def test_partial_fill_is_reported_after_the_cancel() -> None:
    ib = FakeIB(fill_at=-0.61, fill_qty=1)
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01).open(
        cand(), 2, approve
    )
    assert ib.cancelled and r.filled_qty == 1 and r.price == pytest.approx(0.61)


async def test_unfilled_order_is_cancelled() -> None:
    ib = FakeIB(fill_at=None)
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01).open(
        cand(), 1, approve
    )
    assert ib.cancelled and r.filled_qty == 0 and r.reason == "not_filled"


async def test_urgent_close_ends_at_the_natural_debit() -> None:
    ib = FakeIB(fill_at=0.34)
    ex = SpreadExecutor(ib, FakeBroker([]), PAPER, now=lambda: NOW, poll_seconds=0.01)
    r = await ex.close(position(), q(679, 0.38, 0.42, 111), q(674, 0.08, 0.12, 222), urgent=True)
    assert ib.placed == [0.30, 0.31, 0.32, 0.34]
    assert r.filled_qty == 1 and r.price == pytest.approx(0.34)


# Review I2 (trading core) — an order this side could not see to the end may still be live.
async def test_an_unconfirmed_cancel_is_reported_unresolved() -> None:
    ib = FakeIB(fill_at=None)
    ib.ignore_cancel = True
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(
        ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01, cancel_wait_seconds=0.05
    )
    r = await ex.open(cand(), 1, approve)
    assert ib.cancelled and r.filled_qty == 0 and r.reason == "cancel_unconfirmed"


async def test_a_dropped_socket_mid_ladder_is_reported_not_raised() -> None:
    ib = FakeIB(fill_at=None)
    ib.drop_after = 1
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01).open(
        cand(), 1, approve
    )
    assert r.filled_qty == 0 and r.reason == "connection_lost"
    ib2 = FakeIB(fill_at=None)
    ib2.drop_after = 0
    r2 = await SpreadExecutor(
        ib2, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01
    ).open(cand(), 1, approve)
    assert r2.reason == "not_sent" and ib2.placed == []


# Review I4 — the BAG fill sign is unverified: keep the magnitude and flag the surprise.
async def test_a_credit_reported_as_a_positive_average_is_flagged_not_stored_negative() -> None:
    ib = FakeIB(fill_at=-0.61)
    ib.report_sign = -1.0
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    r = await SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01).open(
        cand(), 1, approve
    )
    assert r.price == pytest.approx(0.61) and r.reason == "check_fill:positive_sign"


# Review I5 — the commission report lands after Filled; never record a free fill.
async def test_a_missing_commission_report_is_charged_at_the_configured_rate() -> None:
    ib = FakeIB(fill_at=-0.61)
    ib.commission_each = 0.0
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(
        ib,
        FakeBroker(fresh),
        PAPER,
        now=lambda: NOW,
        poll_seconds=0.01,
        commission_wait_seconds=0.05,
    )
    r = await ex.open(cand(), 1, approve)
    assert r.filled_qty == 1 and r.commission == pytest.approx(2 * 0.65)


# Review minor — the send-time re-gate sees the spot at send time, not the decision's.
async def test_the_send_time_regate_sees_a_fresh_spot() -> None:
    seen: list[float] = []

    def spy(fresh: SpreadCandidate) -> SpreadVerdict:
        seen.append(fresh.spot)
        return reject(fresh)

    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(FakeIB(None), FakeBroker(fresh, spot=684.5), PAPER, now=lambda: NOW)
    await ex.open(cand(), 1, spy)
    assert seen == [684.5]


# Fix-round review nit — the spot is read before the legs, so the fresh candidate's quote_time
# (stamped right after the requote) is never older than its quotes by a whole spot wait.
async def test_the_spot_is_read_before_the_legs_are_requoted() -> None:
    order: list[str] = []

    class OrderedBroker(FakeBroker):
        async def requote(self, legs):
            order.append("requote")
            return self.quotes

        async def spot(self):
            order.append("spot")
            return self.spot_now

    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(FakeIB(None), OrderedBroker(fresh, spot=690.0), PAPER, now=lambda: NOW)
    await ex.open(cand(), 1, reject)
    assert order == ["spot", "requote"]


# Paper check 2026-10-08 (review M5) — the BAG-level execution always reports commission 0. It
# must not count as a missing report: no wait, no fallback, the legs' real commissions booked.
async def test_the_bag_level_execution_never_holds_up_the_commission() -> None:
    import time

    ib = FakeIB(fill_at=-0.61)
    ib.commission_each = 0.869
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(
        ib,
        FakeBroker(fresh),
        PAPER,
        now=lambda: NOW,
        poll_seconds=0.01,
        commission_wait_seconds=5.0,
    )
    started = time.monotonic()
    r = await ex.open(cand(), 1, approve)
    assert r.filled_qty == 1 and r.commission == pytest.approx(2 * 0.869)
    assert time.monotonic() - started < 1.0


# 2026-11-10 — a close whose cancel went unconfirmed kept filling after it was reported.
async def test_an_unresolved_order_reports_its_late_fills_until_done() -> None:
    ib = FakeIB(fill_at=None)
    ib.ignore_cancel = True
    ex = SpreadExecutor(
        ib, FakeBroker([]), PAPER, now=lambda: NOW, poll_seconds=0.01, cancel_wait_seconds=0.05
    )
    r = await ex.close(position(3), q(679, 0.38, 0.42, 111), q(674, 0.08, 0.12, 222), urgent=False)
    assert r.reason == "cancel_unconfirmed" and r.filled_qty == 0
    assert ex.late_fills() == []  # nothing new yet, still live
    assert ib.trade is not None
    ib.trade.orderStatus.filled, ib.trade.orderStatus.avgFillPrice = 2, 0.12
    (f,) = ex.late_fills()
    assert f.filled_qty == 2 and f.price == pytest.approx(0.12) and not f.done
    assert f.order_ref == r.order_ref
    ib.trade.orderStatus.filled, ib.trade.orderStatus.avgFillPrice = 3, 0.13
    ib.trade.orderStatus.status = "Cancelled"
    (g,) = ex.late_fills()
    assert g.filled_qty == 1 and g.price == pytest.approx(0.15) and g.done
    assert ex.late_fills() == []  # dropped once done


async def test_a_resolved_order_is_not_watched() -> None:
    ib = FakeIB(fill_at=-0.58)
    fresh = [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    ex = SpreadExecutor(ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01)
    await ex.open(cand(), 1, approve)
    assert ex.late_fills() == []


# --------------------------------------------------------------------------- #
# Audit 2026-12-15, Task 4 (A4-F01) — a refused ladder step is not a cancel
# --------------------------------------------------------------------------- #
def _executor(ib: FakeIB, quotes: list[ChainOption] | None = None) -> SpreadExecutor:
    fresh = quotes or [q(679, 0.80, 0.86, 111), q(674, 0.20, 0.24, 222)]
    return SpreadExecutor(
        ib, FakeBroker(fresh), PAPER, now=lambda: NOW, poll_seconds=0.01, cancel_wait_seconds=0.05
    )


async def test_a_rejected_ladder_step_is_watched_not_reported_unfilled() -> None:
    """The ladder's re-price is refused: ib_async reads the trade Cancelled while the broker still
    holds the combo, and a real cancel does not end it either. The order must come back
    unresolved and watched (the service blocks entries), never as a plain ``not_filled`` that lets
    the next tick send a second spread."""
    ib = FakeIB(fill_at=None)
    ib.reject_modify_after = 1  # the first modification is refused
    ib.cancel_kills_hidden = False
    ex = _executor(ib)
    r = await ex.open(cand(), 1, approve)
    assert r.filled_qty == 0 and r.reason == "modify_rejected_live"
    assert "modify_rejected_live" in __import__("src.spreads.executor", fromlist=["x"]).UNRESOLVED
    assert ib.cancelled  # a real cancel was sent once the broker was seen to hold the order
    assert r.order_ref in ex._watch
    # the library still says Cancelled, but the broker holds it: the watch is not dropped
    assert ex.late_fills() == [] and r.order_ref in ex._watch
    assert ib.trade is not None
    ib.trade.orderStatus.filled, ib.trade.orderStatus.avgFillPrice = 1, 0.55
    (f,) = ex.late_fills()  # a fill that lands later is still booked
    assert f.filled_qty == 1 and f.price == pytest.approx(0.55) and not f.done
    ib.trade.orderStatus.status = "Filled"
    (g,) = ex.late_fills()
    assert g.filled_qty == 0 and g.done
    assert ex.late_fills() == []


async def test_a_rejected_ladder_step_the_broker_then_cancels_is_a_plain_not_filled() -> None:
    """Same refusal, but the broker ends the order on the real cancel: confirmed gone, so the
    result is the ordinary ``not_filled`` and nothing is watched."""
    ib = FakeIB(fill_at=None)
    ib.reject_modify_after = 1
    ib.cancel_kills_hidden = True
    ex = _executor(ib)
    r = await ex.open(cand(), 1, approve)
    assert r.filled_qty == 0 and r.reason == "not_filled"
    assert ib.cancelled and ex._watch == {}


async def test_a_part_fill_then_a_rejected_ladder_step_keeps_the_fill_and_stays_unresolved() -> (
    None
):
    ib = FakeIB(fill_at=-0.61, fill_qty=1)
    ib.reject_modify_after = 1
    ib.cancel_kills_hidden = False
    ex = _executor(ib)
    r = await ex.open(cand(), 2, approve)
    assert r.filled_qty == 1 and r.price == pytest.approx(0.61)
    assert r.reason == "modify_rejected_live" and r.order_ref in ex._watch


async def test_a_close_whose_step_is_refused_is_unresolved_too() -> None:
    ib = FakeIB(fill_at=None)
    ib.reject_modify_after = 1
    ib.cancel_kills_hidden = False
    ex = SpreadExecutor(
        ib, FakeBroker([]), PAPER, now=lambda: NOW, poll_seconds=0.01, cancel_wait_seconds=0.05
    )
    r = await ex.close(position(2), q(679, 0.38, 0.42, 111), q(674, 0.08, 0.12, 222), urgent=False)
    assert r.filled_qty == 0 and r.reason == "modify_rejected_live"
