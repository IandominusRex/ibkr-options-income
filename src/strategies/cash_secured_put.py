"""Generate cash-secured put candidates filtered to the would_own allowlist."""

from __future__ import annotations

import logging
from dataclasses import replace

from src.analytics.fair_value import compute_ideal_zone, lane_min_credit, zone_for_contract
from src.analytics.liquidity import (
    csp_spread_cap,
    csp_spread_wide,
    liquidity_failures,
    score_liquidity,
    volume_gate_active,
)
from src.analytics.realized_vol import robust_rv
from src.common.books import les_exposure, value_exposure
from src.common.config import get_config, get_envelope_cfg, get_premium_trial_cfg
from src.common.envelope_types import EnvelopeRoom, ShockInputs
from src.common.market_hours import today_et
from src.common.schemas import (
    AccountSnapshot,
    FundamentalStats,
    IdealZone,
    IVStats,
    OptionQuote,
    OptionRight,
    Phase,
    PositionSnapshot,
    ScoreCard,
    SizingContext,
    Strategy,
    TechnicalStats,
    TradeCandidate,
    VrpLaneNote,
)
from src.common.universe import effective_universe
from src.engine import premium_trial, vrp_lane
from src.engine.capital import Budgets, Caps, max_contracts, resolve_caps, scale_caps, seed_budgets
from src.engine.envelope import candidate_line, max_contracts_under
from src.engine.regime_limits import (
    active,
    bottoming_guard,
    bottoming_tag,
    ceiling_kind,
    class_multipliers,
    floor_left,
    leverage_factor,
    loss_exit_reason,
    multipliers,
    per_trade_cap,
    scale_in_reason,
    signal_lot,
    sizing_note,
    sleeve_contracts,
    sleeve_pace_reason,
    sleeve_path,
    sleeve_room_usd,
    sleeve_window_reason,
    stacking_detail,
    switch_on,
    tech_cap_contracts,
    tech_exposure,
    vrp_waiver,
)
from src.storage import escalation
from src.storage.slow_breaker import csp_budget_fraction as slow_breaker_fraction
from src.strategies._evaluation import (
    REASON_BELOW_FAIR_VALUE,
    REASON_DELTA_MISSING,
    REASON_DELTA_RANGE,
    REASON_DTE_RANGE,
    REASON_ESCALATION_CSP_STOP,
    REASON_INSUFFICIENT_CASH,
    REASON_LOSS_EXIT_COOLDOWN,
    REASON_NO_HEADROOM,
    REASON_NO_MARKET,
    REASON_PHASE_DOWNTREND,
    REASON_REGIME_BUDGET,
    REASON_REGIME_CEILING,
    REASON_ROC,
    REASON_SCALE_IN_ZONE,
    REASON_SLEEVE_CAP,
    REASON_STACKING_BLOCK,
    REASON_STACKING_HALVE,
    REASON_TECH_CAP,
    REASON_YIELD,
    ScreenResult,
    delta_margin,
    display_premium,
    liquidity_limits_summary,
    margin_band,
    rank_rejects,
)
from src.strategies._scoring import (
    fundamental_score,
    make_candidate_id,
    relative_strength_score,
    technical_score,
)

log = logging.getLogger(__name__)


def generate_csp_candidates(
    symbol: str,
    quotes: list[OptionQuote],
    account: AccountSnapshot,
    iv_stats: IVStats,
    tech_stats: TechnicalStats,
    fund_stats: FundamentalStats,
) -> list[TradeCandidate]:
    """Return ranked CSP candidates for *symbol*.

    Thin wrapper over :func:`screen_csp_candidates` for callers that only want the passing
    slate. Returns [] immediately when *symbol* is not in the would_own allowlist.
    """
    return screen_csp_candidates(
        symbol,
        quotes,
        account,
        iv_stats,
        tech_stats,
        fund_stats,
        sizing=None,  # callers that want the regime go through screen_csp_candidates
        envelope=None,  # ... and the risk envelope
    ).passed


def screen_csp_candidates(
    symbol: str,
    quotes: list[OptionQuote],
    account: AccountSnapshot,
    iv_stats: IVStats,
    tech_stats: TechnicalStats,
    fund_stats: FundamentalStats,
    *,
    positions: list[PositionSnapshot] | None = None,
    sizing: SizingContext | None = None,
    envelope: tuple[EnvelopeRoom, ShockInputs] | None = None,
) -> ScreenResult:
    """Screen *symbol*'s put chain, returning both the passing and the rejected contracts.

    Every quote is evaluated against **all** gates rather than short-circuiting on the first
    failure, so a rejected contract carries the complete list of what stood in its way and
    can be ranked by how close it came. Contract count is sized to the largest lot that fits
    every cash/concentration constraint (``engine.capital.max_contracts``) rather than to the
    maximum affordable lot — the same helper the risk gate uses, so the two can never disagree
    about how big a position may be. *positions* seeds the running budgets from what the
    account already holds; omit it (or pass ``[]``) to size against an empty portfolio.

    *sizing* carries the market regime (`src/regime/context.py`). With it each candidate is
    also held to the regime's scaled budgets, the per-trade ceiling and, for a leveraged ETF, its
    smaller ceiling (`src/engine/regime_limits.py`, the same functions the gate calls), and
    carries a ``SizingNote`` saying what changed. A name that fits the unscaled budgets but not the
    scaled ones takes a guaranteed-floor lot while the floor is open, else is rejected with
    ``regime_budget``. ``None`` is the unchanged, regime-free sizer.

    *envelope* is the risk envelope measured on live IV this cycle (risk-envelope Task 19, P3).
    A contract that passes every other check is trimmed to the largest count the envelope admits
    (``envelope.max_contracts_under``, the function the gate's ``admits`` agrees with); a lower
    count is recorded on the ``SizingNote`` (``envelope_from``, ``envelope_binding``) and zero is
    rejected with the binding reason (``shock_budget``, ``gross_budget``, ``t20_budget``,
    ``s20_budget`` or ``envelope_unmeasured``). In ``record`` mode the size is unchanged and the would-be trim is
    written to ``sizing_actions`` (kind ``envelope_record``); ``off`` changes nothing.
    """
    cfg = get_config()
    result = ScreenResult()
    if symbol not in effective_universe()["would_own"]:
        result.skipped = "not_in_would_own"
        return result

    risk = get_config().risk
    csp_cfg = risk["cash_secured_put"]
    income_cfg = risk["income"]
    # Task 9 (R7): a missing IV rank already passes the IV gate as "data unavailable" —
    # scoring it 0 under IV's 30% weight silently sank the candidate instead. Score the
    # neutral value from config (default 50) and tag the card so the gap stays visible.
    missing_iv_rank_score: float = cfg.weights.get("missing_iv_rank_score", 50.0)

    delta_min: float = csp_cfg["delta_min"]
    delta_max: float = csp_cfg["delta_max"]
    dte_min: int = csp_cfg["dte_min"]
    dte_max: int = csp_cfg["dte_max"]
    hard_max: int = csp_cfg.get("max_contracts", 10)
    # The value book's holdings and approved buys (value book spec §9.3, revision 4), exactly as
    # the gate counts them, so the sizer and the gate cannot disagree; off -> no change.
    vx = value_exposure()
    caps = resolve_caps(account, risk, value_claim=vx.claim, csp_fraction=slow_breaker_fraction())
    sector_of = cfg.universe.get("sectors", {}).get

    # Budgets are seeded with the UNSCALED caps (so the large-position slots never move with the
    # regime); the scaled caps below are used only for the size checks.
    # A leveraged ETF's exposure counts at its leverage in the per-ticker and CSP budgets
    # (risk-envelope §3.5, Task 18), exactly as the gate counts it.
    def leverage_of(name: str) -> int:
        return leverage_factor(sizing, name) or 1

    # ...and the LES book's shares (Run 2 foundations Task 10, R-B4), as the gate counts them, so a
    # held TQQQ/SOXL position takes a large slot in both; an unreadable LES book adds nothing.
    extra = dict(vx.by_name)
    lx = les_exposure()
    if lx.readable:
        for name, value in lx.by_name.items():
            extra[name] = extra.get(name, 0.0) + value
    budgets: Budgets = seed_budgets(
        positions or [],
        sector_of,
        caps=caps,
        extra_exposure=extra,
        leverage_of=leverage_of,
    )
    sector = sector_of(symbol)
    leverage = leverage_of(symbol)
    regime_on = active(sizing)
    scaled_caps = caps
    class_caps = None  # the index_1x table's caps while its switch is off (recorded, Task 24)
    if regime_on:
        ticker_mult, book_mult = multipliers(sizing, symbol)
        scaled_caps = scale_caps(caps, ticker=ticker_mult, book=book_mult)
        by_class = None if switch_on(sizing, "index_1x") else class_multipliers(sizing, symbol)
        if by_class is not None and by_class != (ticker_mult, book_mult):
            class_caps = scale_caps(caps, ticker=by_class[0], book=by_class[1])
    ceiling = per_trade_cap(sizing, symbol, hard_max)
    # The leveraged sleeve (Task 23): a leveraged ETF's only way to a put. Its DTE and delta windows
    # replace the put's own, its size is the LES tier's room rounded down, and the pace holds.
    sleeve = sleeve_path(sizing, symbol)
    sleeve_room = sleeve_room_usd(sizing, symbol, account, positions or []) if sleeve else 0.0
    sleeve_pace = sleeve_pace_reason(sizing, symbol, positions or []) if sleeve else None

    # The tech-linked cap and the stacking rule (Task 25), each behind its switch: on they trim or
    # refuse, off they only record what they would have done. The cap reads the same per-name
    # tally the gate does (leverage-weighted stock + short-put collateral, the value book added).
    tech_on = switch_on(sizing, "tech_cap")
    stack_on = switch_on(sizing, "stacking_rule")
    tech_held = tech_exposure(sizing, budgets.ticker_collateral)
    tech_pct = get_envelope_cfg().tech_cap_pct

    # P5 (b) escalation (Run 2 foundations Task 19), as the gate applies it: while the account is 15%
    # under its slow-window high (paper only) no put is proposed unless the measured room shows
    # S10_gross at or under L(t); an unmeasured room stops it (fail closed). Read once per call.
    escalation_stop = (not cfg.is_live) and escalation.is_active()
    if escalation_stop and envelope is not None:
        escalation_stop = not (
            envelope[0].measured and envelope[0].s10_gross <= envelope[0].s10_limit + 1e-9
        )

    trial_on = (
        premium_trial.active(today_et())
        and leverage == 1
        and symbol not in cfg.universe.get("leveraged_etfs", [])
    )
    min_iv_rv = risk.get("iv", {}).get("min_iv_rv_ratio")
    min_iv_rank = risk.get("iv", {}).get("min_iv_rank")
    # The robust-RV lane (week review W-16, paper only): the generator tags a put on a lane name
    # that the premium tests alone would refuse, and in mode ``on`` leaves the Rules Engine to
    # decide; in ``record`` the lot keeps its reasons and is only shadowed. A lot that passes every
    # gate is never tagged or resized, and a lot the premium trial takes is the trial's (I-1). A leveraged ETF, the sleeve and a floor lot are never lane lots.
    lane_cfg = vrp_lane.settings()
    lane_delta_cap: float | None = None
    lane_mode: str = "off"
    if lane_cfg is not None and leverage == 1 and not sleeve:
        if symbol in cfg.universe.get("leveraged_etfs", []):
            pass
        elif symbol.upper() in lane_cfg.names:
            lane_delta_cap = lane_cfg.delta_max
        elif symbol.upper() in lane_cfg.names_low_delta:
            lane_delta_cap = lane_cfg.delta_max_low
    if lane_delta_cap is not None:
        lane_mode = vrp_lane.effective_mode(today_et())
        if lane_mode == "off":
            lane_delta_cap = None
    lane_rv: list[float | None] = []  # RV* of this name, worked out once, on first need
    enforce_volume = volume_gate_active()  # N19: skip the volume gate before the morning cutoff
    rejected: list[tuple[TradeCandidate, list[str]]] = []
    # The ideal zone depends on (symbol, right, DTE) — not on the strike — so memoize per
    # expiry rather than recomputing it for every strike in the chain.
    zones: dict[int, IdealZone] = {}

    for quote in quotes:
        if quote.right != OptionRight.PUT:
            continue
        result.evaluated += 1
        reasons: list[str] = []
        if escalation_stop:
            reasons.append(REASON_ESCALATION_CSP_STOP)

        delta_abs = abs(quote.delta) if quote.delta is not None else None
        if delta_abs is None:
            reasons.append(REASON_DELTA_MISSING)
        elif not sleeve:
            # R2: the card sits a margin inside the band (the send-time check keeps the plain one)
            lo, hi = margin_band(delta_min, delta_max, delta_margin(quote.greeks_source, csp_cfg))
            if not (lo <= round(delta_abs, 9) <= hi):
                reasons.append(REASON_DELTA_RANGE)

        dte = quote.dte
        if not sleeve and not (dte_min <= dte <= dte_max):
            reasons.append(REASON_DTE_RANGE)
        if sleeve:
            window = sleeve_window_reason(
                sizing, symbol, dte=dte, delta=quote.delta, iv_rank=iv_stats.iv_rank
            )
            if window is not None:
                reasons.append(window)

        # Require a genuine two-sided market (N10): never price a candidate off a stale `last`.
        strict = quote.strict_mid
        if strict is None or strict <= 0:
            reasons.append(REASON_NO_MARKET)
        reasons.extend(liquidity_failures(quote, enforce_volume=enforce_volume))
        # R1a (week review): an opening put is held to its own, tighter spread cap. The same name
        # as the global code, once; the engine mirrors it from the frozen bid and ask.
        if "illiquid_spread_wide" not in reasons and csp_spread_wide(
            quote.bid, quote.ask, csp_cfg, quote.underlying
        ):
            reasons.append("illiquid_spread_wide")

        # Price the contract for display even when it failed above; the reasons list tells the
        # reader how much to trust it.
        mid = display_premium(strict, quote.mid, quote.last)

        per_contract = quote.strike * 100
        if per_contract <= 0:
            continue
        # Size to the binding constraint rather than to the maximum affordable lot. The gate
        # rejects rather than trims, so proposing the max meant any position whose *largest*
        # size breached a cap was refused entirely — even when one lot fitted comfortably (D1).
        unscaled, unscaled_binding = max_contracts(
            unit_collateral=per_contract,
            current_iv=iv_stats.current_iv,
            dte=dte,
            symbol=symbol,
            sector=sector,
            caps=caps,
            budgets=budgets,
            hard_max=hard_max,
            leverage=leverage,
        )
        contracts, binding = unscaled, unscaled_binding
        if regime_on:
            contracts, binding = max_contracts(
                unit_collateral=per_contract,
                current_iv=iv_stats.current_iv,
                dte=dte,
                symbol=symbol,
                sector=sector,
                caps=scaled_caps,
                budgets=budgets,
                hard_max=hard_max,
                leverage=leverage,
            )
        floor_lot = False
        if contracts < 1:
            if regime_on and unscaled >= 1:
                # Fits every unscaled cap, not the regime-scaled budget. The guaranteed floor
                # (spec decision 31) lets a lot through at the unscaled fit while it lasts; the
                # gate decides which candidates actually take it.
                if floor_left(sizing, symbol, {}) > 0:
                    contracts, floor_lot = unscaled, True
                else:
                    reasons.append(REASON_REGIME_BUDGET)
                    contracts = 1  # display a 1-lot; the reason records the regime blocked it
            else:
                reasons.append(
                    REASON_INSUFFICIENT_CASH if binding == "cash" else REASON_NO_HEADROOM
                )
                contracts = 1  # display a 1-lot; the reason records that it does not fit
        if sizing is not None and contracts >= 1:
            # The per-trade ceiling (regime fraction, and the leveraged-ETF factor): a ceiling of
            # zero stops the name outright, labelled by which of the two did it (as the gate does).
            if ceiling == 0:
                reasons.append(
                    ceiling_kind(sizing, symbol, hard_max, contracts) or REASON_REGIME_CEILING
                )
            else:
                contracts = min(contracts, ceiling)
        sleeve_from: int | None = None
        if sleeve and contracts >= 1:
            # the LES tier's room, whole lots, rounded down and never up to one
            room_lots = sleeve_contracts(sleeve_room, quote.strike, leverage)
            if room_lots < 1:
                reasons.append(REASON_SLEEVE_CAP)
            elif room_lots < contracts:
                sleeve_from, contracts = contracts, room_lots
            if sleeve_pace is not None:
                reasons.append(sleeve_pace)
        limit_from, limit_binding = sleeve_from, (REASON_SLEEVE_CAP if sleeve_from else None)
        would_limits: list[tuple[str, str, int]] = []  # (sizing_actions kind, what, would-be lots)
        if sizing is not None and contracts >= 1:
            action, action_reason = stacking_detail(
                sizing,
                symbol,
                expiry=quote.expiry,
                spot=tech_stats.price,
                positions=positions or [],
                net_liq=account.net_liquidation,
            )
            if action == "block":
                block_reason = action_reason or REASON_STACKING_BLOCK
                if stack_on:
                    reasons.append(block_reason)
                else:
                    # the record names the rule: "block" or, for R11, "underwater_block"
                    would_limits.append(
                        ("stacking_record", block_reason.removeprefix("stacking_"), 0)
                    )
            elif action == "halve":
                half = contracts // 2
                halve_reason = action_reason or REASON_STACKING_HALVE
                if not stack_on:
                    would_limits.append(
                        ("stacking_record", halve_reason.removeprefix("stacking_"), half)
                    )
                elif half < 1:
                    reasons.append(halve_reason)
                else:
                    limit_from = limit_from or contracts
                    limit_binding, contracts = halve_reason, half
            tech_lots = tech_cap_contracts(
                sizing,
                symbol,
                tech_exposure=tech_held,
                unit_weighted=per_contract * leverage,
                net_liq=account.net_liquidation,
                cap_pct=tech_pct,
            )
            if tech_lots is not None and tech_lots < contracts:
                if not tech_on:
                    would_limits.append(("tech_cap_record", "trim", tech_lots))
                elif tech_lots < 1:
                    reasons.append(REASON_TECH_CAP)
                else:
                    limit_from = limit_from or contracts
                    limit_binding, contracts = REASON_TECH_CAP, tech_lots
        note = sizing_note(sizing, symbol, max(unscaled, 1), hard_max)
        if note is not None and floor_lot:
            note = note.model_copy(update={"floor_lot": True})
        if note is not None and sleeve:
            note = note.model_copy(update={"sleeve": sleeve})
        if note is not None and limit_from is not None:
            note = note.model_copy(
                update={"limit_from": limit_from, "limit_binding": limit_binding}
            )
        # The scale-in ladder (same functions as the gate): a loss exit on the name earlier today
        # blocks it; a name under the ladder waits for its zone. The zone travels on the card.
        if loss_exit_reason(sizing, symbol) is not None:
            reasons.append(REASON_LOSS_EXIT_COOLDOWN)
        if scale_in_reason(sizing, symbol, tech_stats.price) is not None:
            reasons.append(REASON_SCALE_IN_ZONE)
        elif signal_lot(sizing, symbol, tech_stats.price):
            # a name-level bottoming signal lets the lot in above the zone, under its guards
            guard = bottoming_guard(sizing, symbol, quote.delta)
            if guard is not None:
                reasons.append(guard)
        if note is not None and sizing is not None:
            ladder_zone = sizing.scale_in.get(symbol)
            tag = bottoming_tag(sizing, symbol, tech_stats.price)
            if tag == "name" and ladder_zone is not None:
                ladder_zone = ladder_zone.model_copy(update={"bottoming_signal": True})
            note = note.model_copy(update={"scale_in": ladder_zone, "bottoming": tag})

        collateral = quote.strike * contracts * 100
        roc_pct = (mid / quote.strike) * 100
        annualized_yield_pct = roc_pct * (365 / dte) if dte > 0 else 0.0

        if roc_pct < income_cfg["min_roc_pct"]:
            reasons.append(REASON_ROC)
        if annualized_yield_pct < income_cfg["min_annualized_yield_pct"]:
            reasons.append(REASON_YIELD)

        zone = zones.get(dte)
        if zone is None:
            zone = compute_ideal_zone(
                symbol=symbol,
                right=OptionRight.PUT,
                dte=dte,
                spot=tech_stats.price,
                tech=tech_stats,
                iv=iv_stats,
                fund=fund_stats,
            )
            zones[dte] = zone

        # Re-price the credit floor at this contract's strike (the band itself is shared
        # across strikes at this DTE) so the card compares like with like, and so the VRP
        # gate below and the displayed `ideal` agree on the same number.
        contract_zone = zone_for_contract(zone, quote.strike, iv_stats)
        if income_cfg.get("require_vrp_edge", True):
            floor = contract_zone.min_credit
            if floor is not None and floor > 0 and mid < floor:
                if vrp_waiver(sizing, Strategy.CASH_SECURED_PUT, symbol, tech_stats.price):
                    # A name-level bottoming signal lot is exempt from this floor and from no
                    # other gate (OI-B3): the waiver is recorded on the card's size note.
                    if note is not None:
                        note = note.model_copy(update={"vrp_waived": True})
                else:
                    reasons.append(REASON_BELOW_FAIR_VALUE)

        # Optional down‑trend reject (Phase 3). If configured, reject when market is in DOWNTREND.
        if (
            cfg.risk["cash_secured_put"].get("reject_downtrend", False)
            and tech_stats.phase == Phase.DOWNTREND
        ):
            reasons.append(REASON_PHASE_DOWNTREND)

        ratio_thin = min_iv_rv is not None and (
            iv_stats.iv_rv_ratio is not None and iv_stats.iv_rv_ratio < float(min_iv_rv)
        )
        rank_thin = (
            min_iv_rank is not None
            and iv_stats.iv_rank is not None
            and iv_stats.iv_rank < float(min_iv_rank)
        )
        # The robust-RV lane: only a lot the Rules Engine would refuse on a lane-waivable reason
        # (its premium floor, IV/RV or IV rank) is tagged and sized down to the lane's contracts.
        # In ``record`` the lane changes no order (review I-1, 2026-12-23): a lot the premium trial
        # will take is the trial's, so it is neither tagged nor resized as a lane lot. (Mode ``on``
        # turns the trial off, R-9, so the two never meet there.)
        trial_takes_it = lane_mode == "record" and _trial_covers(
            reasons, ratio_thin, trial_on, sleeve, floor_lot, quote
        )
        # Review I-3 (operator ruling 2026-12-23): a low-delta name's put whose delta sits in the
        # lane's own band (below the ordinary one) may have ``delta_out_of_range`` set aside too.
        lane_reasons = reasons
        delta_lane = False
        if lane_cfg is not None and lane_delta_cap is not None and delta_abs is not None:
            band = vrp_lane.low_delta_band(lane_cfg, symbol, quote.greeks_source)
            if band is not None and band[0] <= round(delta_abs, 9) <= band[1] + 1e-9:
                delta_lane = REASON_DELTA_RANGE in reasons
                lane_reasons = [r for r in reasons if r != REASON_DELTA_RANGE]
        lane_note: VrpLaneNote | None = None
        if (
            lane_cfg is not None
            and lane_delta_cap is not None
            and not floor_lot
            and not trial_takes_it
            and (
                lane_reasons == [REASON_BELOW_FAIR_VALUE]
                or (not lane_reasons and (ratio_thin or rank_thin or delta_lane))
            )
        ):
            if not lane_rv:
                lane_rv.append(robust_rv(symbol, tuple(lane_cfg.rv_windows)))
            lane_note = _lane_note(
                lane_rv[0],
                spot=tech_stats.price,
                strike=quote.strike,
                dte=dte,
                atm_iv=iv_stats.current_iv,
                delta_cap=lane_delta_cap,
                ratio=lane_cfg.min_credit_ratio,
            )
        if lane_note is not None and lane_cfg is not None:
            contracts = min(contracts, lane_cfg.contracts)  # lower, never raise
            collateral = quote.strike * contracts * 100
            if lane_mode == "on":
                reasons = []  # the Rules Engine decides, as for the trial
                would_limits = []  # worked out from the untrimmed size: not what this lot would do

        # The premium trial (paper only): a put whose only fault is a thin premium is built as a
        # trial lot, tagged; the Rules Engine alone decides whether it may open. A leveraged ETF is
        # never one.
        trial_lot = _trial_covers(reasons, ratio_thin, trial_on, sleeve, floor_lot, quote)
        if trial_lot:
            reasons = []
            contracts = min(contracts, get_premium_trial_cfg().contracts)
            collateral = quote.strike * contracts * 100
            would_limits = []  # worked out from the untrimmed size: not what this lot would do

        scores = ScoreCard(
            symbol=symbol,
            iv_score=iv_stats.iv_rank if iv_stats.iv_rank is not None else missing_iv_rank_score,
            technical_score=technical_score(quote, tech_stats, zone),
            fundamental_score=fundamental_score(fund_stats),
            liquidity_score=score_liquidity(quote),
            assignment_safety_score=(1 - delta_abs) * 100 if delta_abs is not None else 0.0,
            relative_strength=relative_strength_score(tech_stats.relative_strength),
        )

        candidate = TradeCandidate(
            candidate_id=make_candidate_id(
                Strategy.CASH_SECURED_PUT, symbol, quote.right, quote.strike, quote.expiry
            ),
            strategy=Strategy.CASH_SECURED_PUT,
            underlying=symbol,
            right=quote.right,
            strike=quote.strike,
            expiry=quote.expiry,
            contracts=contracts,
            premium=mid,
            collateral=collateral,
            roc_pct=round(roc_pct, 4),
            annualized_yield_pct=round(annualized_yield_pct, 4),
            breakeven=round(quote.strike - mid, 4),
            prob_otm=round(1 - delta_abs, 4) if delta_abs is not None else None,
            delta=quote.delta,
            iv_rank=iv_stats.iv_rank,
            current_iv=iv_stats.current_iv,
            vrp=iv_stats.vrp,
            iv_rv_ratio=iv_stats.iv_rv_ratio,
            dte=dte,
            next_earnings=fund_stats.next_earnings,
            ideal=contract_zone,
            scores=scores,
            price_source=tech_stats.price_source,
            greeks_source=quote.greeks_source,
            quote_bid=quote.bid,
            quote_ask=quote.ask,
            quote_iv=quote.iv if quote.iv is not None and quote.iv > 0 else None,
            underlying_price=(tech_stats.price or None) or quote.underlying_price,
            open_interest=quote.open_interest,
            option_volume=quote.volume,
            rationale_tags=["iv_rank_unavailable"] if iv_stats.iv_rank is None else [],
            sizing=note,
            premium_trial=trial_lot,
            vrp_lane=lane_note,
        )

        if envelope is not None and not reasons:
            candidate, refused = _envelope_trim(candidate, envelope)
            if refused is not None:
                reasons.append(refused)

        if reasons:
            rejected.append((candidate, reasons))
        else:
            for kind, what, would_n in would_limits:
                _record_limit(candidate, kind, what, would_n)
            if class_caps is not None and not trial_lot and not (lane_note and lane_mode == "on"):
                _record_index_1x(
                    candidate, class_caps, budgets, symbol, sector, leverage, hard_max, ceiling
                )
            result.passed.append(candidate)

    if not result.passed:
        interim = ScreenResult(rejected=rejected, evaluated=result.evaluated)
        if interim.market_data_outage():
            log.warning(
                "data-feed outage suspected for %s: none of %d put quotes had a live bid/ask "
                "this cycle — treat the illiquid_no_quote/no_two_sided_market tally below as an "
                "IBKR market-data gap, not genuine illiquidity",
                symbol,
                result.evaluated,
            )
        tally = interim.tally()
        log.warning(
            "No CSP candidates passed filters for %s (%d put quotes evaluated) — rejections: %s "
            "(limits: %s)",
            symbol,
            result.evaluated,
            ", ".join(f"{k}={v}" for k, v in sorted(tally.items())) or "none",
            liquidity_limits_summary(
                enforce_volume=enforce_volume,
                spread_cap=csp_spread_cap(symbol, csp_cfg),
                symbol=symbol,
            ),
        )

    result.passed.sort(key=lambda c: c.roc_pct, reverse=True)
    result.rejected = rank_rejects(rejected, delta_mid=(delta_min + delta_max) / 2)
    return result


def _trial_covers(
    reasons: list[str],
    ratio_thin: bool,
    trial_on: bool,
    sleeve: str | None,
    floor_lot: bool,
    quote: OptionQuote,
) -> bool:
    """True when the premium trial would take this put: its only fault is a thin premium (or a thin
    IV/RV), the trial is on for the name, it is not the sleeve and not a floor lot (the guaranteed
    floor is never spent on a thin premium), and it is a liquid put (R1b: the gate's ``covers``
    asks the same question)."""
    return bool(
        (reasons == [REASON_BELOW_FAIR_VALUE] or (not reasons and ratio_thin))
        and trial_on
        and not sleeve
        and not floor_lot
        and premium_trial.trial_spread_ok(quote.bid, quote.ask)
    )


def _lane_note(
    rv_star: float | None,
    *,
    spot: float,
    strike: float,
    dte: int,
    atm_iv: float | None,
    delta_cap: float,
    ratio: float,
) -> VrpLaneNote | None:
    """The lane's note for one put, or None when any input is missing (R-13): no RV*, no ATM IV, or
    no floor (``lane_min_credit`` is None on a non-positive input)."""
    if rv_star is None or rv_star <= 0 or atm_iv is None or atm_iv <= 0:
        return None
    floor = lane_min_credit(spot=spot, strike=strike, dte=dte, rv_star_pct=rv_star, ratio=ratio)
    if floor is None:
        return None
    return VrpLaneNote(
        rv_star=rv_star, min_credit=floor, iv_rv_star=atm_iv / rv_star, delta_max=delta_cap
    )


def _envelope_trim(
    cand: TradeCandidate, envelope: tuple[EnvelopeRoom, ShockInputs]
) -> tuple[TradeCandidate, str | None]:
    """P3: *cand* trimmed to the most contracts the envelope admits, and the reason to reject it
    with when not one lot fits (``on`` only). ``record`` leaves the size and records the trim."""
    room, inputs = envelope
    if room.enforce == "off" or cand.contracts < 1:
        return cand, None
    one = replace(candidate_line(cand), qty=1.0)
    n, binding = max_contracts_under(room, inputs, one, cand.contracts)
    if n >= cand.contracts:
        return cand, None
    if room.enforce != "on":
        from src.regime.actions import record_action

        record_action(
            cand=cand,
            kind="envelope_record",
            deterministic=cand.contracts,
            sent=n,
            reason=(
                f"generator would trim {cand.contracts} -> {n} ({binding}): S10 "
                f"{room.s10_gross:.1f}% vs L(t) {room.s10_limit:.1f}%, U_ew {room.uew:.2f} vs "
                f"{room.uew_limit:.2f}"
            ),
            key=f"{cand.candidate_id}:generator",
        )
        return cand, None
    if n < 1:
        return cand, binding
    note = cand.sizing
    if note is not None:
        note = note.model_copy(
            update={"envelope_from": cand.contracts, "envelope_binding": binding}
        )
    return (
        cand.model_copy(
            update={"contracts": n, "collateral": cand.strike * 100.0 * n, "sizing": note}
        ),
        None,
    )


def _record_index_1x(
    cand: TradeCandidate,
    class_caps: Caps,
    budgets: Budgets,
    symbol: str,
    sector: str | None,
    leverage: int,
    hard_max: int,
    ceiling: int,
) -> None:
    """Task 24, ``index_1x`` off: write to ``sizing_actions`` (kind ``index_1x_record``) what the
    class multipliers would have sized this index put to when that is more than was proposed. The
    row's ``deterministic_contracts`` is the size proposed, ``sent_contracts`` the would-be size.
    Nothing changes; a human reads the record before the research report turns the class on."""
    would, _ = max_contracts(
        unit_collateral=cand.strike * 100.0,
        current_iv=cand.current_iv,
        dte=cand.dte,
        symbol=symbol,
        sector=sector,
        caps=class_caps,
        budgets=budgets,
        hard_max=hard_max,
        leverage=leverage,
    )
    would = min(would, ceiling)
    if would <= cand.contracts:
        return
    from src.regime.actions import record_action

    record_action(
        cand=cand,
        kind="index_1x_record",
        deterministic=cand.contracts,
        sent=would,
        reason=(
            f"index_1x multipliers would size {cand.contracts} -> {would} "
            f"({cand.sizing.regime.value if cand.sizing else 'normal'} regime)"
        ),
        key=f"{cand.candidate_id}:generator",
    )


def _record_limit(cand: TradeCandidate, kind: str, what: str, would: int) -> None:
    """Task 25, switch off: write to ``sizing_actions`` what the tech-linked cap (``tech_cap_record``)
    or the stacking rule (``stacking_record``) would have done to this put (*what*: ``trim``,
    ``halve`` or ``block``; *would* the lots it would have sent). ``deterministic_contracts`` is the
    size proposed. Nothing changes; a human reads the record before a replay turns the rule on."""
    from src.regime.actions import record_action

    record_action(
        cand=cand,
        kind=kind,
        deterministic=cand.contracts,
        sent=would,
        reason=f"{kind.removesuffix('_record')} would {what}: {cand.contracts} -> {would} (switch off)",
        key=f"{cand.candidate_id}:generator",
    )
