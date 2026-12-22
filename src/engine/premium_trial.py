"""The premium trial's rules (operator ruling 2026-12-08; paper only; deterministic).

A put whose only fault is that its premium is thin against recent price swings may open as a small
trial lot. These functions say when the trial is on, which candidate it covers and whether there is
room; ``risk_engine.validate_candidates`` is the only gate that applies them, at decision time and
again at send time. The sizer asks the same questions so the two cannot disagree on the size.

A ``premium_trial:`` block that does not load (a mistyped key, a value out of range) switches the
trial off and nothing else: no scan, put or call depends on it.
"""

from __future__ import annotations

import logging
from datetime import date

from src.analytics.liquidity import csp_spread_pct
from src.common.config import (
    PremiumTrialCfg,
    get_config,
    get_premium_trial_cfg,
    vrp_lane_configured_on,
)
from src.common.schemas import Strategy, TradeCandidate

log = logging.getLogger(__name__)

# The only reasons the trial may set aside. Every other reason keeps the lot out.
WAIVABLE = frozenset({"premium_below_fair_value", "iv_rv_below_minimum"})
REASON_LIMIT = "premium_trial_limit"

_warned: set[str] = set()  # config problems already logged by this process


def config_error() -> str | None:
    """What is wrong with the ``premium_trial:`` block, on one line; None when it loads."""
    try:
        get_premium_trial_cfg()
    except Exception as exc:
        return " ".join(str(exc).split())
    return None


def settings() -> PremiumTrialCfg | None:
    """The trial's settings, or None when it is off: not enabled, live, the block won't load, or the
    robust-RV lane is configured ``on`` (R-9: the lane replaces the trial, so the two never waive
    the same reasons; the raw ``income.vrp_lane.mode`` decides, so a lane block that is mistyped
    but still says ``on`` does not bring the trial back)."""
    problem = config_error()
    if problem is not None:
        if problem not in _warned:
            _warned.add(problem)
            log.error("premium_trial settings are invalid, so the trial is off: %s", problem)
        return None
    cfg = get_premium_trial_cfg()
    if not cfg.enabled or get_config().is_live or vrp_lane_configured_on():
        return None
    return cfg


def active(day: date) -> bool:
    """True when a trial lot may open on ET *day*."""
    cfg = settings()
    return cfg is not None and (cfg.start_date is None or day >= cfg.start_date)


def covers(cand: TradeCandidate, reasons: list[str], *, leverage: int, day: date) -> bool:
    """True when *cand* is a trial lot whose *reasons* are all premium reasons.

    It must also be a liquid put (week review R1b): a spread over ``premium_trial.max_spread_pct``
    of mid, or none known, means the lot is not covered and keeps its premium reasons.
    """
    if not cand.premium_trial or not active(day):
        return False
    return (
        trial_spread_ok(cand.quote_bid, cand.quote_ask)
        and cand.strategy == Strategy.CASH_SECURED_PUT
        and cand.roll_from is None
        and leverage == 1
        and 1 <= cand.contracts <= get_premium_trial_cfg().contracts
        and bool(reasons)
        and set(reasons) <= WAIVABLE
    )


def trial_spread_ok(bid: float | None, ask: float | None) -> bool:
    """True when a put quoted *bid* x *ask* is liquid enough for a trial lot (spread known and
    at most ``max_spread_pct``). The sizer asks this before it tags a lot; ``covers`` asks it again
    at the gate, so the card and the gate agree."""
    spread = csp_spread_pct(bid, ask)
    return spread is not None and spread <= get_premium_trial_cfg().max_spread_pct


# The first points of spread cost nothing in a trial lot's rank (R6).
RANK_FREE_SPREAD_PCT = 2.0


def rank_score(cand: TradeCandidate, penalty: float) -> float:
    """A trial lot's rank (week review R6): its blended score less *penalty* per point of its put's
    spread over ``RANK_FREE_SPREAD_PCT`` of mid. An unknown spread costs nothing here (such a lot is
    not a trial lot: `covers` refuses it). Pure; the gate walks trial lots by this, highest first,
    and only among themselves: an ordinary put always goes before any trial lot."""
    spread = csp_spread_pct(cand.quote_bid, cand.quote_ask)
    over = max(0.0, spread - RANK_FREE_SPREAD_PCT) if spread is not None else 0.0
    return cand.blended_score - penalty * over


def has_room(*, used_today: int, open_usd: float, new_usd: float, net_liq: float) -> bool:
    """True when one more lot of *new_usd* collateral stays inside the day's and the open limits."""
    cfg = get_premium_trial_cfg()
    return (
        used_today < cfg.max_new_per_day
        and open_usd + new_usd <= net_liq * cfg.max_open_collateral_pct / 100.0 + 1e-6
    )
