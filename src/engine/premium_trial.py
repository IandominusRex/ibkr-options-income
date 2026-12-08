"""The premium trial's rules (operator ruling 2026-12-08; paper only; deterministic).

A put whose only fault is that its premium is thin against recent price swings may open as a small
trial lot. These functions say when the trial is on, which candidate it covers and whether there is
room; ``risk_engine.validate_candidates`` is the only gate that applies them, at decision time and
again at send time. The sizer asks the same questions so the two cannot disagree on the size.
"""

from __future__ import annotations

from datetime import date

from src.common.config import get_config, get_premium_trial_cfg
from src.common.schemas import Strategy, TradeCandidate

# The only reasons the trial may set aside. Every other reason keeps the lot out.
WAIVABLE = frozenset({"premium_below_fair_value", "iv_rv_below_minimum"})
REASON_LIMIT = "premium_trial_limit"


def active(day: date) -> bool:
    """True when a trial lot may open on ET *day*."""
    cfg = get_premium_trial_cfg()
    return (
        cfg.enabled
        and not get_config().is_live
        and (cfg.start_date is None or day >= cfg.start_date)
    )


def covers(cand: TradeCandidate, reasons: list[str], *, leverage: int, day: date) -> bool:
    """True when *cand* is a trial lot whose *reasons* are all premium reasons."""
    return (
        cand.premium_trial
        and cand.strategy == Strategy.CASH_SECURED_PUT
        and cand.roll_from is None
        and leverage == 1
        and 1 <= cand.contracts <= get_premium_trial_cfg().contracts
        and bool(reasons)
        and set(reasons) <= WAIVABLE
        and active(day)
    )


def has_room(*, used_today: int, open_usd: float, new_usd: float, net_liq: float) -> bool:
    """True when one more lot of *new_usd* collateral stays inside the day's and the open limits."""
    cfg = get_premium_trial_cfg()
    return (
        used_today < cfg.max_new_per_day
        and open_usd + new_usd <= net_liq * cfg.max_open_collateral_pct / 100.0 + 1e-6
    )
