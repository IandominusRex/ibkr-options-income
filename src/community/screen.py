"""The market screen: which names get the option check, with no forum involved.

The pool is committed lists (the S&P 500 snapshot plus ``community.screen.extra_symbols``). Daily
bars alone drop the names that are too cheap, too thinly traded, too wild, far below their high or
too expensive for the account. The rest take turns, ``max_checks`` a run: last run's passes are
looked at again, then names never checked, then those checked longest ago, the most traded first
within each. Pure apart from reading the lists.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from src.common.config import ROOT, CommunityScreenCfg
from src.common.value_universe import read_snapshot
from src.community.metrics import price_facts
from src.community.schemas import TickerFacts
from src.community.verdict import Rules

# The put the wheel looks at sits below the share price, so only a price this far over the
# per-name cap is certainly too expensive. The full check applies the cap to the real strike.
_STRIKE_UNDER_PRICE = 0.9


@dataclass(frozen=True, slots=True)
class Passed:
    symbol: str
    dollar_volume: float


def pool(
    cfg: CommunityScreenCfg, root: Path = ROOT, *, primary: Mapping[str, str] | None = None
) -> list[str]:
    """Every symbol on the lists and extras, once each, in order. A missing list adds nothing.
    *primary* maps a second share class to the one the company is listed under (GOOG to GOOGL)."""
    names: list[str] = []
    for relative in cfg.lists:
        _, rows = read_snapshot(root / relative)
        names += [row.symbol for row in rows]
    names += [s.strip().upper() for s in cfg.extra_symbols]
    same = {k.upper(): v.upper() for k, v in (primary or {}).items()}
    return list(dict.fromkeys(same.get(n, n) for n in names if n))


def _why_not(facts: TickerFacts, rules: Rules, nlv: float | None) -> str | None:
    c = rules.checks
    if facts.price is None or facts.realized_vol_pct is None or facts.dollar_volume is None:
        return "no price history"
    if facts.price < c.min_price:
        return "share price too low"
    if facts.dollar_volume < c.min_dollar_volume_usd:
        return "shares trade too little"
    if (
        facts.realized_vol_pct > c.max_realized_vol_pct
        or (facts.max_daily_move_pct or 0.0) > c.max_daily_move_pct
    ):
        return "price swings too hard"
    if (facts.below_high_pct or 0.0) > c.max_drawdown_pct:
        return "fallen too far"
    if nlv and facts.price * 100 * _STRIKE_UNDER_PRICE > nlv * rules.large_cap_pct / 100:
        return "too expensive for the account"
    return None


def prefilter(
    bars: Mapping[str, pd.DataFrame],
    symbols: Sequence[str],
    rules: Rules,
    *,
    window: int,
    nlv: float | None,
) -> tuple[list[Passed], dict[str, int]]:
    """``(names that pass, most traded first; how many were dropped for each reason)``."""
    passed: list[Passed] = []
    dropped: dict[str, int] = {}
    for symbol in symbols:
        facts = TickerFacts(symbol=symbol)
        frame = bars.get(symbol)
        if frame is not None:
            price_facts(facts, frame, window)
        reason = _why_not(facts, rules, nlv)
        if reason is None:
            passed.append(Passed(symbol, facts.dollar_volume or 0.0))
        else:
            dropped[reason] = dropped.get(reason, 0) + 1
    passed.sort(key=lambda p: (-p.dollar_volume, p.symbol))
    return passed, dropped


def pick(
    passed: Sequence[Passed],
    *,
    last_checked: Mapping[str, date],
    keep: Sequence[str],
    limit: int,
) -> list[str]:
    """The names to check this run, at most *limit*."""
    by_volume = [p.symbol for p in passed]
    again = [s for s in by_volume if s in set(keep)]
    # stable sort: never checked first, then the oldest check; most traded first within each
    turn = sorted(
        (s for s in by_volume if s not in set(again)),
        key=lambda s: last_checked.get(s, date.min),
    )
    return [*again, *turn][:limit]
