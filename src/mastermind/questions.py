"""The probability guardrail's questions (Mastermind B2 Task 8; spec §11.4, plan ruling R-D5).

Python builds a few exogenous questions per brief, "does the name close at or above this level in
five sessions", with the market's own probability stored beside each (``N(d2)`` at the stored IV).
Claude is never shown that number. Nothing reads an answer: it is a calibration record only.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from src.analytics.black_scholes import prob_otm_d2
from src.common.market_hours import next_session
from src.mastermind import trading_read

SESSIONS_AHEAD = 5
_SESSIONS_A_YEAR = 252


@dataclass(frozen=True, slots=True)
class Question:
    key: str  # PQ1..
    symbol: str
    level: float  # half a five-session standard deviation below the close
    resolve_on: date  # the fifth trading session after the brief's day
    market_p: float  # the market's P(close >= level) at the stored IV; never shown to Claude


def resolve_date(today: date) -> date:
    """The fifth trading session after *today*."""
    day = today
    for _ in range(SESSIONS_AHEAD):
        day = next_session(day)
    return day


def build(names: Sequence[str], today: date, *, n: int, read=trading_read) -> list[Question]:
    """Up to *n* questions over *names*: the held ones first, then the rest, each group
    alphabetical. A name with no close or no stored IV gets none."""
    wanted = {name.upper() for name in names if name}
    held = sorted(wanted & set(read.held_names()))
    resolve_on = resolve_date(today)
    out: list[Question] = []
    for symbol in [*held, *sorted(wanted - set(held))]:
        if len(out) >= n:
            break
        close = read.last_close(symbol, today)
        iv = read.stored_iv(symbol)
        if close is None or iv is None or close[1] <= 0 or iv <= 0:
            continue
        level = round(
            close[1] * math.exp(-0.5 * iv * math.sqrt(SESSIONS_AHEAD / _SESSIONS_A_YEAR)), 2
        )
        market_p = prob_otm_d2(close[1], level, (resolve_on - today).days, iv, "P")
        if market_p is None:
            continue
        out.append(Question(f"PQ{len(out) + 1}", symbol, level, resolve_on, round(market_p, 4)))
    return out
