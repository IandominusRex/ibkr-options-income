"""The robust-RV premium lane's rules (week review W-16; paper only; deterministic).

A put on a lane name whose only faults are thin premium tests (``premium_below_fair_value``,
``iv_rv_below_minimum``, ``iv_rank_below_minimum``) may open as a one-contract lane lot when its
credit clears a ratio of Black-Scholes at RV* (the median of the 20, 60 and 120 day realized vols).
These functions say when the lane is on, which candidate qualifies, whether there is room and when
the lane's record trips its kill; ``risk_engine.validate_candidates`` is the only gate that applies
them (Task 12), at decision time and again at send time.

**Wired in Task 12**: the generator tags a lane lot (`strategies/cash_secured_put.py`) and
``risk_engine.validate_candidates`` applies ``covers`` / ``has_room`` at decision time and at send
time; ``regime/actions.py::record_lane_actions`` shadows the lot in ``record``. Everything is
deterministic and LLM-free, and a missing input never qualifies (R-13): a missing IV rank, RV*, ATM IV, lane note or two-sided quote means the lot is not a lane lot.

``effective_mode`` is the one place the lane's switches meet: ``on`` only when the block says ``on``,
the P7 stabilisation gate is open (hard line 12), and the kill record reads clear; any other state of
a configured lane is ``record`` (evaluate and record, open nothing), and a lane that is off, not yet
started, in live or whose block does not load is ``off``. A ``vrp_lane:`` block that does not load
switches the lane off and nothing else: no scan, put or call depends on it.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date
from typing import Literal

from src.analytics.liquidity import csp_spread_pct
from src.common.config import VrpLaneCfg, get_config, get_vrp_lane_cfg
from src.common.schemas import Strategy, TradeCandidate
from src.storage import stabilisation
from src.storage import vrp_lane as store

log = logging.getLogger(__name__)

# The only reasons the lane may set aside. Every other reason keeps the lot out.
LANE_WAIVABLE = frozenset(
    {"premium_below_fair_value", "iv_rv_below_minimum", "iv_rank_below_minimum"}
)
REASON_LIMIT = "vrp_lane_limit"

_REGIME_ORDER = ("normal", "cautious", "stressed", "crisis")

_warned: set[str] = set()  # config problems already logged by this process


def config_error() -> str | None:
    """What is wrong with the ``income.vrp_lane:`` block, on one line; None when it loads."""
    try:
        get_vrp_lane_cfg()
    except Exception as exc:
        return " ".join(str(exc).split())
    return None


def settings() -> VrpLaneCfg | None:
    """The lane's settings, or None when it cannot run: live, or the block won't load."""
    problem = config_error()
    if problem is not None:
        if problem not in _warned:
            _warned.add(problem)
            log.error("vrp_lane settings are invalid, so the lane is off: %s", problem)
        return None
    if get_config().is_live:
        return None
    return get_vrp_lane_cfg()


def effective_mode(day: date) -> Literal["off", "record", "on"]:
    """What the lane does on ET *day*: ``off``, ``record`` or ``on``.

    ``off`` when the settings are None, the mode is ``off`` or *day* is before ``start_date``. ``on``
    only when the mode is ``on``, the P7 gate is open and the kill record reads clear (an unreadable
    kill record reads tripped); every other state of a configured lane is ``record``.
    """
    cfg = settings()
    if cfg is None or cfg.mode == "off":
        return "off"
    if cfg.start_date is not None and day < cfg.start_date:
        return "off"
    if cfg.mode == "on" and stabilisation.gate_open(day) and store.killed() is None:
        return "on"
    return "record"


def qualifies(
    cand: TradeCandidate,
    *,
    leverage: int,
    regime: str | None,
    net_liq: float | None,
    cfg: VrpLaneCfg,
) -> str | None:
    """None when *cand* is a lane lot; otherwise a short reason it is not.

    Name, delta cap by list, a cash-secured put and not a roll, leverage 1, at most
    ``cfg.contracts`` contracts (the lane may lower a size, never raise it), a regime at or under
    ``regime_max``, the frozen lane note, a credit at or over the note's floor, IV over RV* at least
    ``min_iv_rv_ratio``, IV rank at least ``min_iv_rank``, a known put spread at most
    ``max_spread_pct`` and a collateral at most ``max_lot_collateral_pct`` of *net_liq*. Any missing
    input fails (R-13).
    """
    name = cand.underlying.upper()
    if name in cfg.names:
        delta_cap = cfg.delta_max
    elif name in cfg.names_low_delta:
        delta_cap = cfg.delta_max_low
    else:
        return "name_not_in_lane"
    if cand.strategy != Strategy.CASH_SECURED_PUT or cand.roll_from is not None:
        return "not_an_opening_put"
    if leverage != 1:
        return "leveraged"
    if not 1 <= cand.contracts <= cfg.contracts:
        return "contracts"
    if cand.delta is None or abs(cand.delta) > delta_cap + 1e-9:
        return "delta_over_cap"
    if regime is None or str(regime) not in _REGIME_ORDER:
        return "regime_unknown"
    if _REGIME_ORDER.index(str(regime)) > _REGIME_ORDER.index(cfg.regime_max):
        return "regime_over_max"
    note = cand.vrp_lane
    if note is None:
        return "no_lane_note"
    if cand.premium < note.min_credit:
        return "premium_under_floor"
    if note.iv_rv_star < cfg.min_iv_rv_ratio:
        return "iv_rv_star_low"
    if cand.iv_rank is None:
        return "iv_rank_missing"
    if cand.iv_rank < cfg.min_iv_rank:
        return "iv_rank_low"
    spread = csp_spread_pct(cand.quote_bid, cand.quote_ask)
    if spread is None:
        return "spread_unknown"
    if spread > cfg.max_spread_pct:
        return "spread_wide"
    if net_liq is None or net_liq <= 0:
        return "net_liq_unknown"
    if cand.collateral > net_liq * cfg.max_lot_collateral_pct / 100.0 + 1e-6:
        return "lot_too_large"
    return None


def covers(
    cand: TradeCandidate,
    reasons: list[str],
    *,
    leverage: int,
    regime: str | None,
    net_liq: float | None,
    day: date,
    mode: Literal["off", "record", "on"] | None = None,
) -> bool:
    """True when *cand* is a lane lot whose *reasons* are all premium reasons and the lane is on.

    *mode* is ``effective_mode(day)`` when the caller has already read it for the whole pass (the
    gate reads it once, not once per candidate); it is the same answer, asked once.
    """
    if not reasons or not set(reasons) <= LANE_WAIVABLE:
        return False
    if (effective_mode(day) if mode is None else mode) != "on":
        return False
    cfg = settings()
    if cfg is None:
        return False
    return qualifies(cand, leverage=leverage, regime=regime, net_liq=net_liq, cfg=cfg) is None


def has_room(
    *, used_today: int, open_usd: float, open_on_name: int, new_usd: float, net_liq: float
) -> bool:
    """True when one more lot of *new_usd* collateral stays inside every lane limit: the day's new
    lots, the lots open on the name and the open collateral. A block that does not load has no room."""
    cfg = settings()
    if cfg is None:
        return False
    return (
        used_today < cfg.max_new_per_day
        and open_on_name < cfg.max_per_name_open
        and open_usd + new_usd <= net_liq * cfg.max_open_collateral_pct / 100.0 + 1e-6
    )


def kill_reasons(
    *,
    realised_usd: Sequence[float],
    marked_usd: float,
    net_liq: float,
    cfg: VrpLaneCfg,
) -> list[str]:
    """Why the lane's record says it must turn record-only; empty when it does not.

    ``vrp_lane_loss``: realised plus marked lane P&L is at or under minus ``kill_loss_pct_nlv`` of
    *net_liq* (a net liquidation that cannot size the bound trips: fail closed).
    ``vrp_lane_mean_negative``: at least ``kill_min_lots`` closed lots and a mean realised P&L under
    zero. *realised_usd* is one figure per closed lot. Pure; a human resets the kill.
    """
    reasons: list[str] = []
    total = sum(realised_usd) + marked_usd
    if net_liq <= 0 or total <= -net_liq * cfg.kill_loss_pct_nlv / 100.0:
        reasons.append("vrp_lane_loss")
    if len(realised_usd) >= cfg.kill_min_lots and sum(realised_usd) / len(realised_usd) < 0:
        reasons.append("vrp_lane_mean_negative")
    return reasons
