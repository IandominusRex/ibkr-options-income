"""Build option LimitOrders at mid-price.

Never use MarketOrder for option entries — always LimitOrder at mid, rounded to
the nearest $0.05 tick. This is the only place an ib_async option Order object is
constructed; nothing outside this module should need to know the constructor.

The hedge book's orders (risk-envelope Task 35) are built here too: ``build_hedge_order`` (a BUY
to open, a SELL to close, at mid, carrying the ``hedge:<id>`` orderRef) and ``build_hedge_combo``
(the BAG for a put vertical, a neutral copy of the roll combo's shape). ``src/hedge/`` never
constructs an order object itself.
"""

from __future__ import annotations

import math

from ib_async import ComboLeg, Contract, LimitOrder

from src.common.schemas import HedgeCandidate, OptionQuote, TradeCandidate


def _round_to_tick(price: float) -> float:
    """Round a premium to its exchange tick size.

    Penny-pilot classes (which cover essentially all of this system's liquid
    ETF/large-cap universe) quote in $0.01 below $3.00 and $0.05 at/above $3.00.
    Rounding everything to $0.05 (the old behaviour) mispriced sub-$3 premiums.
    """
    tick = 0.01 if price < 3.0 else 0.05
    return round(round(price / tick) * tick, 2)


def _tick_of(price: float) -> float:
    return 0.01 if price < 3.0 else 0.05


def _round_up_to_tick(price: float) -> float:
    """The first tick at or above *price* (a float guard keeps a price already on a tick there)."""
    tick = _tick_of(price)
    return round(math.ceil(price / tick - 1e-9) * tick, 2)


def _round_down_to_tick(price: float) -> float:
    """The last tick at or below *price*."""
    tick = _tick_of(price)
    return round(math.floor(price / tick + 1e-9) * tick, 2)


def build_limit_order(candidate: TradeCandidate, quote: OptionQuote) -> LimitOrder:
    """Return a mid-price DAY LimitOrder (SELL) for the given candidate.

    Uses the true bid/ask midpoint only — never the `last` print that `OptionQuote.mid`
    falls back to (a stale trade can sit far from the live market and misprice the order).
    Raises ValueError when a genuine two-sided market is unavailable.
    """
    if quote.ask is None or quote.ask <= 0:
        raise ValueError(
            f"No mid price (no ask) for {candidate.candidate_id} "
            f"({candidate.underlying} {candidate.right} {candidate.strike} "
            f"{candidate.expiry}) — bid={quote.bid} ask={quote.ask}"
        )
    # bid=0.00 is valid for far-OTM options (no buyers); use ask/2 as the mid.
    effective_bid = quote.bid if (quote.bid is not None and quote.bid >= 0) else 0.0
    mid = (effective_bid + quote.ask) / 2
    price = _round_to_tick(mid)
    return LimitOrder(
        action="SELL",
        totalQuantity=candidate.contracts,
        lmtPrice=price,
        tif="DAY",
    )


def reprice_limit(
    action: str,
    current_limit: float,
    bid: float | None,
    ask: float | None,
    step_pct: float,
    floor: float | None = None,
    ceiling: float | None = None,
) -> float | None:
    """Compute the next, more-aggressive limit price for an unfilled order (chase logic).

    A SELL chases DOWN toward the bid (give up a little credit to get filled); a BUY chases
    UP toward the ask. Each call moves ``step_pct`` (0–1] of the *remaining* distance to that
    side, so successive calls approach but never overshoot it. The price is tick-rounded.

    Guards: a SELL never reprices below ``floor`` (e.g. ``min_live_premium_ratio`` × approved
    premium); a BUY never above ``ceiling``. Returns ``None`` when no improving move is
    possible — already at/through the target side, the guard is already binding, or
    ``step_pct`` is out of range — so the caller leaves the resting order unchanged.

    The tick rounding never crosses a guard (review M-1, 2026-12-23): when the nearest tick would
    land under a SELL's ``floor`` (or over a BUY's ``ceiling``) it is moved to the next tick that
    respects it, so a cap of 3.007 steps to 3.05, never to 3.00.
    """
    if not 0 < step_pct <= 1:
        return None
    if action == "SELL":
        if bid is None or bid <= 0 or bid >= current_limit:
            return None
        target = current_limit - step_pct * (current_limit - bid)
        if floor is not None:
            target = max(target, floor)
        new = _round_to_tick(target)
        if floor is not None and new < floor - 1e-9:
            new = _round_up_to_tick(floor)
        return new if new < current_limit else None
    if action == "BUY":
        if ask is None or ask <= current_limit:
            return None
        target = current_limit + step_pct * (ask - current_limit)
        if ceiling is not None:
            target = min(target, ceiling)
        new = _round_to_tick(target)
        if ceiling is not None and new > ceiling + 1e-9:
            new = _round_down_to_tick(ceiling)
        return new if new > current_limit else None
    return None


def concession_floor(
    initial_mid: float,
    fresh_bid: float,
    fresh_ask: float,
    max_concession_pct: float,
    premium_floor: float,
) -> float:
    """The lowest limit an opening order's chase may step to (R5, week review 2026-12-22).

    The highest of three floors: the initial mid less ``max_concession_pct`` (the most credit the
    chase may give up from where it started), the fresh bid plus a quarter of the fresh spread
    (never sell nearer the bid than that), and ``premium_floor`` (``min_live_premium_ratio`` x the
    approved premium, 0.0 when unset). Pass it as ``reprice_limit``'s ``floor``: a SELL can only
    move down, and this limits how far. It never raises a limit above where it stands.
    """
    return max(
        initial_mid * (1 - max_concession_pct / 100),
        fresh_bid + 0.25 * (fresh_ask - fresh_bid),
        premium_floor,
    )


def _round_combo_tick(price: float) -> float:
    """Round a net combo price to a penny.

    Options combos (BAG) price the *net* in $0.01 increments regardless of the
    per-leg penny-pilot tier, so a single $0.01 tick is correct here.
    """
    return round(round(price / 0.01) * 0.01, 2)


def build_combo_roll_order(
    underlying: str,
    close_conid: int,
    open_conid: int,
    contracts: int,
    net_credit: float,
) -> tuple[Contract, LimitOrder]:
    """Build a two-leg BAG combo + net LimitOrder to roll a short option.

    Leg 1 BUYs back the existing short (``close_conid``); leg 2 SELLs the new short
    (``open_conid``) at a later expiry/strike. Submitting both as a single combo means
    they fill together-or-not-at-all — there is no legging risk where the buy-back fills
    but the re-sell does not (leaving the account flat and un-hedged) or vice-versa.

    Pricing convention (IBKR options combo): the parent order BUYs the bag and
    ``lmtPrice`` is the NET DEBIT per share. A roll that collects a credit is therefore a
    NEGATIVE limit price — ``lmtPrice = -net_credit`` — and the order will not fill for
    less than ``net_credit`` of credit.

    NOTE: this combo sign convention is exercised against mocked IBKR in tests but has
    **not** been verified end-to-end in a live paper session. It is on the STATUS.md
    "needs live verification" list and must be confirmed on a paper account before any
    real-money roll.
    """
    if contracts < 1:
        raise ValueError(f"roll combo needs >=1 contract, got {contracts}")
    if close_conid <= 0 or open_conid <= 0:
        raise ValueError(
            f"roll combo requires qualified conIds for both legs "
            f"(close={close_conid}, open={open_conid})"
        )

    combo = Contract(
        symbol=underlying,
        secType="BAG",
        currency="USD",
        exchange="SMART",
        comboLegs=[
            # openClose: 1 = OPEN, 2 = CLOSE (IBKR ComboLeg convention).
            ComboLeg(conId=close_conid, ratio=1, action="BUY", exchange="SMART", openClose=2),
            ComboLeg(conId=open_conid, ratio=1, action="SELL", exchange="SMART", openClose=1),
        ],
    )
    order = LimitOrder(
        action="BUY",
        totalQuantity=contracts,
        lmtPrice=_round_combo_tick(-net_credit),
        tif="DAY",
    )
    return combo, order


def build_hedge_order(cand: HedgeCandidate) -> LimitOrder:
    """A DAY ``LimitOrder`` at mid for a hedge order (risk-envelope Task 35; spec §3.10.10 item 5).

    An opening is a **BUY** at the structure's mid debit; a close is a **SELL** at the mid credit.
    A single leg prices at its option tick, a vertical (sent as the BAG ``build_hedge_combo``
    returns) at a penny. ``orderRef`` is the candidate's ``hedge:<id>``. Raises ``ValueError`` when
    a leg has no two-sided quote."""
    mid = 0.0
    for leg in cand.legs:
        m = leg.mid
        if m is None:
            raise ValueError(f"hedge order {cand.order_ref}: a leg has no two-sided quote")
        mid += m if leg.action == "BUY" else -m
    price = abs(mid)
    lmt = _round_combo_tick(price) if len(cand.legs) > 1 else _round_to_tick(price)
    return LimitOrder(
        action="BUY" if cand.intent == "open" else "SELL",
        totalQuantity=cand.contracts,
        lmtPrice=lmt,
        tif="DAY",
        orderRef=cand.order_ref,
    )


def build_hedge_combo(cand: HedgeCandidate, con_ids: list[int]) -> Contract:
    """The BAG for a hedge vertical: a neutral copy of ``build_combo_roll_order``'s shape (nothing
    imported from the fenced ``src/spreads/``). Leg 1 BUYs the long put, leg 2 SELLs the short put,
    1:1; the parent order BUYs the bag to open and SELLs it to close."""
    if len(con_ids) != len(cand.legs) or len(con_ids) != 2 or any(c <= 0 for c in con_ids):
        raise ValueError(f"hedge combo {cand.order_ref} needs two qualified legs, got {con_ids}")
    open_close = 1 if cand.intent == "open" else 2  # IBKR ComboLeg: 1 = open, 2 = close
    return Contract(
        symbol=cand.instrument.upper(),
        secType="BAG",
        currency="USD",
        exchange="SMART",
        comboLegs=[
            ComboLeg(conId=cid, ratio=1, action=leg.action, exchange="SMART", openClose=open_close)
            for cid, leg in zip(con_ids, cand.legs, strict=True)
        ],
    )
