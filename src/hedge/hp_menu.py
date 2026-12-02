"""Claude's paper put budget menu (Mastermind B2 Task 21; spec §10.7, H13). Pure: no I/O.

Python builds it each session from captured quotes on the hedge book's instrument only: the
``hedge.hp.tenors`` (days to expiry counted from the **send day**, the next session) x the
``delta_bands`` x {outright, vertical}, one item per cell, lettered ``A``.. in that fixed order.
An item is on the menu only when one unit buys a whole contract (``contracts_for_unit >= 1``),
both legs are two-sided and no wider than ``quote_max_spread_pct`` of mid, its long |delta| is
at or above ``long_delta[0]`` and a vertical is at least ``vertical_min_width_pct`` of spot wide.
"No buy" (``N``) is always on the menu and is the default. No calls, no 0DTE, no other
underlying: the quotes come from the one instrument and every item is a put.

Claude chooses a letter; Python sets the contract count from the fixed unit (Claude never sizes)
and, at send time, recomputes it downward only (``src/hedge/hp.py``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from src.common.config import HedgeHpCfg
from src.hedge.menu import SCENARIO_MOVES, HedgeMenuItem, HedgeQuote, item_key, payoff_at

LETTERS = "ABCDEFGH"
NO_BUY = "N"
_LONG_GRID: tuple[float, ...] = (0.86, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98)
_SHORT_WIDTH_PCTS: tuple[float, ...] = (10.0, 15.0)


@dataclass(frozen=True, slots=True)
class HpMenuItem:
    letter: str
    item: HedgeMenuItem  # ``dte`` counted to the send day
    contracts: int  # floor(unit / (debit x multiplier)), at least 1
    cost: float  # contracts x debit x multiplier, dollars
    payoff_per_dollar: dict[str, float]  # scenario -> intrinsic payoff / premium (§11.12 prior)


def contracts_for_unit(unit_usd: float, debit: float | None, multiplier: int) -> int:
    """Whole contracts one unit buys at *debit* per share: ``floor(unit / (debit x mult))``;
    0 for a missing or non-positive debit."""
    if debit is None or not debit > 0 or not unit_usd > 0 or multiplier < 1:
        return 0
    return int(math.floor(unit_usd / (debit * multiplier) + 1e-9))


def _tenor_expiry(expirations: Iterable[date], lo: int, hi: int, send_day: date) -> date | None:
    mid = (lo + hi) / 2.0
    inside = [e for e in set(expirations) if lo <= (e - send_day).days <= hi]
    return min(inside, key=lambda e: (abs((e - send_day).days - mid), e)) if inside else None


def hp_strikes(
    strikes: Iterable[float],
    expirations: Iterable[date],
    spot: float,
    hcfg: HedgeHpCfg,
    *,
    send_day: date,
) -> list[tuple[date, float]]:
    """The (expiry, strike) puts worth quoting for the menu: per tenor, the listed expiry nearest
    its midpoint; the listed strikes nearest each long grid point and, below each, the listed
    strike at or just beyond 10% and 15% of spot. Sorted, de-duplicated."""
    listed = sorted({float(k) for k in strikes if k > 0})
    if not listed or spot <= 0:
        return []
    exps = list(expirations)
    chosen = sorted(
        {e for lo, hi in hcfg.tenors if (e := _tenor_expiry(exps, lo, hi, send_day)) is not None}
    )
    longs = sorted({min(listed, key=lambda k: abs(k - spot * g)) for g in _LONG_GRID})
    shorts: set[float] = set()
    for k in longs:
        for w in _SHORT_WIDTH_PCTS:
            below = [
                s
                for s in listed
                if s <= k - spot * max(w, hcfg.vertical_min_width_pct) / 100.0 + 1e-9
            ]
            if below:
                shorts.add(max(below))
    return sorted((e, k) for e in chosen for k in sorted({*longs, *shorts}))


def _ok_leg(q: HedgeQuote, hcfg: HedgeHpCfg) -> bool:
    spread = q.spread_pct
    return q.mid is not None and spread is not None and spread <= hcfg.quote_max_spread_pct + 1e-9


def build_hp_menu(
    quotes: Iterable[HedgeQuote],
    spot: float,
    hcfg: HedgeHpCfg,
    *,
    send_day: date,
    unit_usd: float,
    multiplier: int = 100,
) -> list[HpMenuItem]:
    """The lettered menu (without ``N``, which is always there). Empty when nothing fits a unit."""
    if spot <= 0 or not unit_usd > 0:
        return []
    puts = [q for q in quotes if q.right.upper().startswith("P") and _ok_leg(q, hcfg)]
    out: list[HpMenuItem] = []
    for lo, hi in hcfg.tenors:
        legs = [q for q in puts if lo <= (q.expiry - send_day).days <= hi]
        for dlo, dhi in hcfg.delta_bands:
            target = (dlo + dhi) / 2.0
            longs = [
                q
                for q in legs
                if q.delta is not None
                and dlo - 1e-9 <= abs(q.delta) <= dhi + 1e-9
                and abs(q.delta) >= hcfg.long_delta[0] - 1e-9
            ]
            for kind in ("outright", "vertical"):
                best: tuple[tuple[float, float, float, str], HpMenuItem] | None = None
                for long in longs:
                    shorts: list[HedgeQuote | None] = [None]
                    if kind == "vertical":
                        shorts = [
                            s
                            for s in legs
                            if s.expiry == long.expiry
                            and s.strike < long.strike
                            and (long.strike - s.strike) / spot * 100.0
                            >= hcfg.vertical_min_width_pct - 1e-9
                        ]
                    for short in shorts:
                        lmid = long.mid
                        assert lmid is not None
                        debit = lmid - (short.mid or 0.0) if short is not None else lmid
                        n = contracts_for_unit(unit_usd, debit, multiplier)
                        if n < 1:
                            continue
                        width = (long.strike - short.strike) / spot * 100.0 if short else None
                        menu_item = HedgeMenuItem(
                            item_key(long, short),
                            kind,
                            long.expiry,
                            (long.expiry - send_day).days,
                            long,
                            short,
                            debit,
                            abs(long.delta or 0.0),
                            width,
                        )
                        rank = (
                            abs(abs(long.delta or 0.0) - target),
                            width or 0.0,
                            debit,
                            menu_item.item_key,
                        )
                        if best is None or rank < best[0]:
                            ppd = {
                                k: payoff_at(menu_item, spot, m) / debit
                                for k, m in SCENARIO_MOVES.items()
                            }
                            best = (
                                rank,
                                HpMenuItem("", menu_item, n, n * debit * multiplier, ppd),
                            )
                if best is not None:
                    item = best[1]
                    out.append(
                        HpMenuItem(
                            LETTERS[len(out)],
                            item.item,
                            item.contracts,
                            item.cost,
                            item.payoff_per_dollar,
                        )
                    )
    return out


def item_json(m: HpMenuItem) -> dict[str, Any]:
    """One menu item as the stored ``hedge_hp_menus.items`` entry: every number Python's, the
    legs' quotes as captured (the cycle re-quotes them before anything is sent)."""
    return {
        "letter": m.letter,
        "item_key": m.item.item_key,
        "kind": m.item.kind,
        "expiry": m.item.expiry.isoformat(),
        "dte": m.item.dte,
        "legs": [
            {
                "action": "BUY" if side == "long" else "SELL",
                "con_id": q.con_id,
                "strike": q.strike,
                "bid": q.bid,
                "ask": q.ask,
                "delta": q.delta,
                "iv": q.iv,
            }
            for side, q in m.item.legs
        ],
        "debit": m.item.debit,
        "contracts": m.contracts,
        "cost": m.cost,
        "payoff_per_dollar": m.payoff_per_dollar,
    }
