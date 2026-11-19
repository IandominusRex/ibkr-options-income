"""Daily gate canaries (Mastermind spec §6A P3 b; Run 2 foundations Task 16, rulings R-D1, R-D2).

A control that never fires cannot be told apart from one that does not exist (L1: the gross cap
never wrote a verdict row in its life). Each admission limit gets a **synthetic opening**, built
daily in-process from today's book, which its **pure validator** must reject with the limit's own
reason. A canary that is not rejected means the limit, as configured today, would admit the thing
it exists to stop: the P7 gate (``engine/stabilisation.py``) stays shut for 10 sessions.

* ``s10`` / ``uew`` / ``s20``: ``envelope_mod.admits`` on one synthetic short put, sized to take the
  measure one point (U_ew: 0.05) over its limit, must return ``shock_budget`` / ``gross_budget`` /
  ``s20_budget``. The line is sized against the room the caller measured; the S20 check then runs
  against the limit read from today's config, so a room carrying a stale or loosened S20 limit
  fails its canary.
* ``per_name``: a lot one dollar over the large-position collateral cap through
  ``risk_engine._cumulative_reasons`` must return ``concentration_limit`` or
  ``large_position_slot_full``.
* ``group_cap``: ``regime_limits.tech_cap_reason`` for a put one dollar over the tech-linked cap must
  return ``tech_linked_cap``; ``off`` while the ``tech_cap`` switch is off.
* ``stacking`` / ``underwater``: ``stacking_action`` with an in-the-money open short must return
  ``block``, and ``underwater_stacking`` on a name held far under its basis must return ``block``;
  ``off`` while the ``stacking_rule`` switch is off.
* ``discretionary_budget`` (R10, Task 21): ``risk_engine.discretionary_budget_reason`` for a manual
  buy one point over ``envelope.discretionary_budget_points`` with no typed reason must return
  ``discretionary_over_budget`` (pure: it reads only today's config).
* ``sleeve``: the first leveraged ETF's ``per_trade_cap`` must be 0 while the sleeve gives it no path
  (the ``leveraged_sizing.csp_mode: drawdown_only`` bar, 465ff29); with a path, a lot one unit over
  the sleeve's room must be refused.

Outcomes: ``pass`` (rejected with the expected reason), ``fail`` (not rejected, or rejected for
anything else), ``off`` (its switch is off: never a failure) and ``unmeasured`` (the envelope or the
sizing context could not be built, or no canary name could be valued). **Unmeasured counts as a
failure** for the session (``session_outcome``): a data gap shuts the gate, visibly.

Nothing here places an order, writes an approval row or asks for a quote: the envelope inputs are
built on stored IV by the caller, and every validator is a pure function. Deterministic tier (on
``tests/test_regime_fence.py``'s list): imports nothing from enrichment.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Literal

from src.analytics.shock import measure
from src.common.books import is_hedge_underlying, is_spreads_underlying
from src.common.config import get_config, get_envelope_cfg
from src.common.envelope_types import BookLine, EnvelopeRoom, ShockInputs, ShockResult
from src.common.market_hours import today_et
from src.common.schemas import (
    AccountSnapshot,
    OptionRight,
    PositionSnapshot,
    ScoreCard,
    SizingContext,
    Strategy,
    TradeCandidate,
)
from src.common.universe import effective_universe
from src.engine import envelope as envelope_mod
from src.engine.capital import resolve_caps, seed_budgets
from src.engine.regime_limits import (
    REASON_STACKING_BLOCK,
    REASON_TECH_CAP,
    REASON_UNDERWATER_BLOCK,
    per_trade_cap,
    sleeve_contracts,
    sleeve_path,
    sleeve_room_usd,
    stacking_action,
    switch_on,
    tech_cap_reason,
    underwater_stacking,
)

log = logging.getLogger(__name__)

Outcome = Literal["pass", "fail", "off", "unmeasured"]

SYNTH_SPOT = 100.0  # the measures are homogeneous in price: a synthetic $100 name sizes like any
SYNTH_STRIKE_FRAC = 0.95
SYNTH_DTE = 30
SYNTH_IV = 0.30
MAX_CONTRACTS = 10_000  # a canary that needs more than this to breach its limit has failed
_POINTS = 1.0  # S10 / S20: the synthetic line takes the measure this far over its limit
_UEW_MARGIN = 0.05
_PER_TRADE_HARD_MAX = 10

# The canaries, in the order the session reports them.
CANARY_NAMES = (
    "s10",
    "uew",
    "s20",
    "per_name",
    "group_cap",
    "stacking",
    "underwater",
    "sleeve",
    "discretionary_budget",
)


@dataclass(frozen=True, slots=True)
class CanaryResult:
    name: str
    outcome: Outcome
    expected: tuple[str, ...]
    got: tuple[str, ...]


def session_outcome(results: list[CanaryResult]) -> Literal["pass", "fail"]:
    """R-D2: a session fails when any canary failed or could not be measured."""
    return "fail" if any(r.outcome in ("fail", "unmeasured") for r in results) else "pass"


def _judge(name: str, expected: tuple[str, ...], got: list[str]) -> CanaryResult:
    ok = any(reason in got for reason in expected)
    return CanaryResult(name, "pass" if ok else "fail", expected, tuple(got))


def _unmeasured(name: str, expected: tuple[str, ...], why: str) -> CanaryResult:
    return CanaryResult(name, "unmeasured", expected, (why,))


# --------------------------------------------------------------------------- the canary name


def _eligible(name: str, inputs: ShockInputs, sizing: SizingContext | None) -> bool:
    sym = name.upper()
    if sym in inputs.leverage or (sizing is not None and sym in sizing.leverage):
        return False
    if is_spreads_underlying(sym) or is_hedge_underlying(sym):
        return False
    if sym not in inputs.betas:
        return False
    return not (sym in inputs.semis and sym not in inputs.betas_smh)


def canary_symbol(inputs: ShockInputs, sizing: SizingContext | None) -> str | None:
    """The first ``actively_wheeling`` name the envelope can value that is not a leveraged ETF, a
    spreads-book underlying or a hedge underlying (a beta to SPY in *inputs*, and to SMH for a
    semis name), or None. The spot is synthetic (``SYNTH_SPOT``): the scenarios are homogeneous in
    price, so any price sizes the same loss as a share of net liquidation."""
    for raw in effective_universe().get("actively_wheeling") or []:
        if _eligible(str(raw), inputs, sizing):
            return str(raw).upper()
    return None


def _first_tech_linked(sizing: SizingContext, inputs: ShockInputs) -> str | None:
    for raw in sizing.tech_linked:
        sym = str(raw).upper()
        if sym in sizing.leverage or sym in inputs.leverage:
            continue
        if is_spreads_underlying(sym) or is_hedge_underlying(sym):
            continue
        return sym
    return None


# --------------------------------------------------------------------------- the envelope canaries


def _synthetic_line(symbol: str, qty: float) -> BookLine:
    return BookLine(
        symbol=symbol,
        kind="short_put",
        qty=qty,
        spot=SYNTH_SPOT,
        strike=round(SYNTH_SPOT * SYNTH_STRIKE_FRAC, 2),
        dte=SYNTH_DTE,
        iv=SYNTH_IV,
        book="wheel",
    )


def _breach_qty(
    inputs: ShockInputs,
    symbol: str,
    pick: Callable[[ShockResult], float],
    limit: float,
    margin: float,
) -> int | None:
    """Contracts of the synthetic put that take ``pick(measure)`` *margin* over *limit*, or None when
    one contract cannot be valued or it would take more than ``MAX_CONTRACTS``. Every measure is
    linear in the contract count, so one probe contract fixes the slope."""
    base = measure(inputs)
    one = measure(replace(inputs, lines=inputs.lines + (_synthetic_line(symbol, 1.0),)))
    if not (base.measured and one.measured):
        return None
    slope = pick(one) - pick(base)
    if not slope > 1e-12:
        return None
    need = max(1, math.ceil((limit + margin - pick(base)) / slope))
    return need if need <= MAX_CONTRACTS else None


def _envelope_canaries(
    envelope_pair: tuple[EnvelopeRoom, ShockInputs] | None,
    sizing: SizingContext | None,
) -> list[CanaryResult]:
    specs: list[
        tuple[
            str, str, Callable[[ShockResult], float], Callable[[EnvelopeRoom], float | None], float
        ]
    ] = [
        ("s10", envelope_mod.SHOCK_BUDGET, lambda r: r.s10, lambda rm: rm.s10_limit, _POINTS),
        ("uew", envelope_mod.GROSS_BUDGET, lambda r: r.uew, lambda rm: rm.uew_limit, _UEW_MARGIN),
        ("s20", envelope_mod.S20_BUDGET, lambda r: r.s20, lambda rm: rm.s20_limit, _POINTS),
    ]
    out: list[CanaryResult] = []
    for name, reason, pick, limit_of, margin in specs:
        expected = (reason,)
        if envelope_pair is None:
            out.append(_unmeasured(name, expected, "no envelope"))
            continue
        room, inputs = envelope_pair
        if not room.measured:
            out.append(_unmeasured(name, expected, "room unmeasured"))
            continue
        symbol = canary_symbol(inputs, sizing)
        if symbol is None:
            out.append(_unmeasured(name, expected, "no canary name"))
            continue
        limit = limit_of(room)
        if limit is None:
            out.append(CanaryResult(name, "fail", expected, ("no limit",)))
            continue
        qty = _breach_qty(inputs, symbol, pick, limit, margin)
        if qty is None:
            out.append(CanaryResult(name, "fail", expected, (f"needs over {MAX_CONTRACTS}",)))
            continue
        # S20 is a fixed config limit: check it against today's config, not the room's copy.
        judged = room
        if name == "s20":
            judged = replace(room, s20_limit=get_envelope_cfg().s20_limit_pct)
        got = envelope_mod.admits(judged, inputs, [_synthetic_line(symbol, float(qty))])
        if got == [envelope_mod.UNMEASURED]:
            out.append(_unmeasured(name, expected, envelope_mod.UNMEASURED))
        else:
            out.append(_judge(name, expected, got))
    return out


# --------------------------------------------------------------------------- the other canaries


def _per_name_canary(
    account: AccountSnapshot,
    positions: list[PositionSnapshot],
    inputs: ShockInputs | None,
    sizing: SizingContext | None,
) -> CanaryResult:
    expected = ("concentration_limit", "large_position_slot_full")
    symbol = canary_symbol(inputs, sizing) if inputs is not None else None
    if symbol is None:
        raw = next(iter(effective_universe().get("actively_wheeling") or []), None)
        symbol = str(raw).upper() if raw else None
    if symbol is None:
        return _unmeasured("per_name", expected, "no canary name")
    from src.engine.risk_engine import _cumulative_reasons

    risk = get_config().risk
    caps = resolve_caps(account, risk)
    sector_of = get_config().universe.get("sectors", {}).get
    budgets = seed_budgets(positions, sector_of, caps=caps)
    cand = TradeCandidate(
        candidate_id="canary-per-name",
        strategy=Strategy.CASH_SECURED_PUT,
        underlying=symbol,
        right=OptionRight.PUT,
        strike=SYNTH_SPOT * SYNTH_STRIKE_FRAC,
        expiry=today_et() + timedelta(days=SYNTH_DTE),
        contracts=1,
        premium=1.0,
        collateral=caps.large_ticker_collateral + 1.0,
        roc_pct=1.0,
        annualized_yield_pct=12.0,
        breakeven=SYNTH_SPOT * SYNTH_STRIKE_FRAC - 1.0,
        dte=SYNTH_DTE,
        scores=ScoreCard(symbol=symbol),
    )
    got = _cumulative_reasons(cand, sector_of(symbol), caps, budgets)
    return _judge("per_name", expected, got)


def _group_cap_canary(
    account: AccountSnapshot, inputs: ShockInputs | None, sizing: SizingContext | None
) -> CanaryResult:
    expected = (REASON_TECH_CAP,)
    if sizing is None:
        return _unmeasured("group_cap", expected, "no sizing context")
    if not switch_on(sizing, "tech_cap"):
        return CanaryResult("group_cap", "off", expected, ())
    net_liq = account.net_liquidation
    symbol = _first_tech_linked(sizing, inputs) if inputs is not None else None
    if symbol is None or not net_liq > 0:
        return _unmeasured("group_cap", expected, "no tech-linked name" if net_liq > 0 else "NLV")
    cap_pct = get_envelope_cfg().tech_cap_pct
    got = tech_cap_reason(
        sizing,
        symbol,
        tech_exposure=0.0,
        new_weighted=cap_pct / 100.0 * net_liq + 1.0,
        net_liq=net_liq,
        cap_pct=cap_pct,
    )
    return _judge("group_cap", expected, [got] if got else [])


def _stacking_canaries(
    account: AccountSnapshot, sizing: SizingContext | None
) -> tuple[CanaryResult, CanaryResult]:
    expected_s = (REASON_STACKING_BLOCK,)
    expected_u = (REASON_UNDERWATER_BLOCK,)
    if sizing is None:
        why = "no sizing context"
        return (
            _unmeasured("stacking", expected_s, why),
            _unmeasured("underwater", expected_u, why),
        )
    if not switch_on(sizing, "stacking_rule"):
        return (
            CanaryResult("stacking", "off", expected_s, ()),
            CanaryResult("underwater", "off", expected_u, ()),
        )
    cfg = get_envelope_cfg().stacking
    expiry = today_et() + timedelta(days=SYNTH_DTE)
    spot = SYNTH_SPOT
    action = stacking_action(
        expiry=expiry,
        spot=spot,
        shorts=[(spot * 1.1, expiry)],
        same_day_fills=0,
        overlap_days=cfg.overlap_days,
        fills_limit=cfg.same_day_fills,
    )
    stacking = _judge("stacking", expected_s, [REASON_STACKING_BLOCK] if action == "block" else [])
    nlv = account.net_liquidation
    if not nlv > 0:
        return stacking, _unmeasured("underwater", expected_u, "NLV")
    deep = underwater_stacking(
        shares=1000.0,
        held_usd=0.2 * nlv,
        nlv=nlv,
        spot=50.0,
        basis=60.0,
        atr14=1.0,
        block_pct=cfg.underwater_block_pct,
        underwater_atr=cfg.underwater_atr,
    )
    return stacking, _judge(
        "underwater", expected_u, [REASON_UNDERWATER_BLOCK] if deep == "block" else []
    )


def _sleeve_canary(
    account: AccountSnapshot, positions: list[PositionSnapshot], sizing: SizingContext | None
) -> CanaryResult:
    if sizing is None:
        return _unmeasured("sleeve", ("per_trade_cap_zero",), "no sizing context")
    name = next(iter(sizing.leverage), None)
    if name is None:
        return CanaryResult(
            "sleeve", "off", ("per_trade_cap_zero",), ()
        )  # nothing leveraged to bar
    if sleeve_path(sizing, name, None) is None:
        cap = per_trade_cap(sizing, name, _PER_TRADE_HARD_MAX, None)
        expected = ("per_trade_cap_zero",)
        return _judge("sleeve", expected, ["per_trade_cap_zero"] if cap == 0 else [f"cap={cap}"])
    # A sleeve path exists: a lot one unit over the sleeve's room must be refused (``sleeve_cap``).
    expected = ("sleeve_cap",)
    lev = sizing.leverage.get(name, 1)
    room_usd = sleeve_room_usd(sizing, name, account, positions)
    if room_usd == float("inf"):
        return _unmeasured("sleeve", expected, "LES book unreadable")
    strike = round(SYNTH_SPOT * SYNTH_STRIKE_FRAC, 2)
    unit = strike * 100.0 * max(1, lev)
    fits = sleeve_contracts(room_usd, strike, lev)
    over = (fits + 1) * unit > room_usd + 1e-9
    return _judge("sleeve", expected, ["sleeve_cap"] if over else [])


def _discretionary_canary() -> CanaryResult:
    """R10 (Task 21): a manual buy one point over the configured budget, with no typed reason, must
    be refused ``discretionary_over_budget``. Pure: the validator's own function, today's config."""
    from src.engine.risk_engine import discretionary_budget_reason

    budget = get_envelope_cfg().discretionary_budget_points
    expected = ("discretionary_over_budget",)
    got = discretionary_budget_reason(budget + 1.0, budget, override=False)
    return _judge("discretionary_budget", expected, [got] if got else [])


# --------------------------------------------------------------------------- the set


def run_canaries(
    account: AccountSnapshot,
    positions: list[PositionSnapshot],
    envelope: tuple[EnvelopeRoom, ShockInputs] | None,
    sizing: SizingContext | None,
) -> list[CanaryResult]:
    """Every canary against today's book, config and switches (R-D1). Pure: no order, no approval
    row, no quote request. A canary that raises is a failure (never skipped), so a broken validator
    shuts the gate rather than hiding."""
    inputs = envelope[1] if envelope is not None else None
    steps: list[tuple[tuple[str, ...], Callable[[], list[CanaryResult]]]] = [
        (("s10", "uew", "s20"), lambda: _envelope_canaries(envelope, sizing)),
        (("per_name",), lambda: [_per_name_canary(account, positions, inputs, sizing)]),
        (("group_cap",), lambda: [_group_cap_canary(account, inputs, sizing)]),
        (("stacking", "underwater"), lambda: list(_stacking_canaries(account, sizing))),
        (("sleeve",), lambda: [_sleeve_canary(account, positions, sizing)]),
        (("discretionary_budget",), lambda: [_discretionary_canary()]),
    ]
    out: list[CanaryResult] = []
    for names, build in steps:
        try:
            out.extend(build())
        except Exception as exc:
            log.exception("canary %s raised", names)
            out.extend(
                CanaryResult(n, "fail", (), (f"raised {type(exc).__name__}",)) for n in names
            )
    return out
