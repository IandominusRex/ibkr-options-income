"""Liquidity scoring and gate checks for option quotes.

Pure math on OptionQuote objects — no external calls, no DB access (beyond reading config).
Thresholds are read from config/risk_limits.yaml via get_config().
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from src.common.config import get_config
from src.common.schemas import OptionQuote

_ET = ZoneInfo("America/New_York")


def volume_gate_active(now_et: time | None = None) -> bool:
    """True when the day-volume liquidity gate should be enforced (N19).

    Option volume often hasn't printed at a 9:45 ET scan, so before the configured
    `liquidity.morning_volume_cutoff_et` the gate is skipped (OI + spread carry the check). Pass
    `now_et` for deterministic tests; defaults to the current ET wall-clock. A missing/blank
    cutoff means "always enforce".
    """
    raw = get_config().risk["liquidity"].get("morning_volume_cutoff_et")
    if not raw:
        return True
    try:
        hh, mm = (int(x) for x in str(raw).split(":", 1))
        cutoff = time(hh, mm)
    except (ValueError, TypeError):
        return True
    current = now_et if now_et is not None else datetime.now(_ET).time()
    return current >= cutoff


def tight_symbols() -> frozenset[str]:
    """The names that keep the ordinary, tighter spread caps (``liquidity.tight_symbols``).

    Upper-cased; a missing or empty list is no tight name. Operator ruling 2026-12-23 (study of the
    last 14 days of in-band opening-put quotes): QQQ is the most traded name in the universe and
    keeps today's caps, every other name may use the looser ``other_*`` caps below.
    """
    raw = get_config().risk.get("liquidity", {}).get("tight_symbols") or []
    return frozenset(str(s).strip().upper() for s in raw if str(s).strip())


def tiered_spread_cap(
    symbol: str | None,
    section: Mapping[str, Any],
    ordinary_key: str,
    other_key: str,
    default: float | None = None,
) -> float | None:
    """The spread cap (% of mid) that applies to *symbol*: the one place the tiers are decided.

    The generators, the Rules Engine's decision-time mirror and the send-time gate all read their
    cap through here (through :func:`liquidity_spread_cap`, :func:`csp_spread_cap` or
    :func:`live_spread_cap`), so they cannot disagree about a name.

    * *ordinary_key* absent, null or not above 0 means that cap is off for every name (a looser
      ``other`` key never turns a switched-off cap on): the ordinary value, or *default* when the
      key is missing, is returned as is.
    * *other_key* absent means every name uses the ordinary cap, so with no new key set nothing
      changes.
    * A name on ``liquidity.tight_symbols`` keeps the ordinary cap; every other name uses the
      ``other`` cap. With the tight list absent or empty and an ``other`` key set, **every** name
      uses the ``other`` cap.
    * An unknown symbol (``None`` or blank) keeps the ordinary cap: the conservative reading.
    """
    ordinary = section.get(ordinary_key, default)
    other = section.get(other_key)
    if ordinary is None or float(ordinary) <= 0 or other is None:
        return None if ordinary is None else float(ordinary)
    name = (symbol or "").strip().upper()
    if not name or name in tight_symbols():
        return float(ordinary)
    return float(other)


def liquidity_spread_cap(symbol: str | None) -> float:
    """``liquidity.max_bid_ask_spread_pct`` for *symbol*, or the looser
    ``liquidity.other_max_bid_ask_spread_pct`` for a name not on ``liquidity.tight_symbols``
    (covered calls and opening puts alike)."""
    cap = tiered_spread_cap(
        symbol,
        get_config().risk["liquidity"],
        "max_bid_ask_spread_pct",
        "other_max_bid_ask_spread_pct",
    )
    assert cap is not None  # the ordinary key is required
    return cap


def csp_spread_cap(symbol: str | None, csp_cfg: Mapping[str, Any]) -> float | None:
    """An opening put's own cap (``cash_secured_put.max_spread_pct``) or, for a name not on the
    tight list, ``cash_secured_put.other_max_spread_pct``; ``None`` when the ordinary key is
    absent (no put-only cap)."""
    return tiered_spread_cap(symbol, csp_cfg, "max_spread_pct", "other_max_spread_pct")


def live_spread_cap(symbol: str | None, live_cfg: Mapping[str, Any]) -> float | None:
    """The send-time cap (``live_execution.max_live_spread_pct``, shipped 10.0 when the key is
    missing; 0 or null turns it off) or, for a name not on the tight list,
    ``live_execution.other_max_live_spread_pct``. ``None`` or 0 means no cap."""
    return tiered_spread_cap(
        symbol, live_cfg, "max_live_spread_pct", "other_max_live_spread_pct", default=10.0
    )


def csp_spread_pct(bid: float | None, ask: float | None) -> float | None:
    """The bid-ask spread as a percent of mid, from a two-sided quote; None when there is none.

    The one place the percentage is worked out for an opening put's spread cap (week review R1a,
    R1b, R1c): the generator, the Rules Engine's mirror, the premium trial and the send-time gate
    all call it, so none can disagree. The rounding is ``OptionQuote.spread_pct``'s
    (``round((ask - bid) / mid * 100, 2)``); the difference is a zero bid, which reads as a
    market from nothing to the ask (200%) here instead of falling back to a stale ``last``.
    A missing side, a non-positive ask or a negative bid (IBKR's -1 sentinel) is None.
    """
    if bid is None or ask is None or ask <= 0 or bid < 0:
        return None
    mid = round((bid + ask) / 2, 4)
    if mid <= 0:
        return None
    return round((ask - bid) / mid * 100, 2)


def csp_spread_wide(
    bid: float | None,
    ask: float | None,
    csp_cfg: Mapping[str, Any],
    symbol: str | None = None,
) -> bool:
    """True when an opening put's quote is wider than its cap (:func:`csp_spread_cap`).

    With no *symbol* the ordinary ``cash_secured_put.max_spread_pct`` applies.

    A missing key means no put-only cap (the global ``liquidity.max_bid_ask_spread_pct`` still
    applies elsewhere); a quote with no two-sided market is not "wide" here, because the
    generator and the gate refuse it for its own reason.
    """
    cap = csp_spread_cap(symbol, csp_cfg)
    if cap is None:
        return False
    spread = csp_spread_pct(bid, ask)
    return spread is not None and spread > cap


def liquidity_failures(
    quote: OptionQuote, *, enforce_volume: bool = True, tiered: bool = True
) -> list[str]:
    """Every liquidity gate *quote* fails, as precise reason codes (empty = passes).

    Replaces a bare bool that collapsed five distinct failure modes into one ``illiquid``
    code, which made "SOXL failed liquidity 684 times" impossible to act on (2026-09 post-
    mortem). Missing data fails its gate (conservative default), but gets its own *_missing
    code so an IBKR data gap is distinguishable from a genuinely thin contract. When
    `enforce_volume` is False the day-volume codes are skipped (N19 — early-session, before
    volume has printed); OI and spread still apply. Morning-scan callers pass
    `enforce_volume=volume_gate_active()`.

    The spread cap is the quote's underlying's (:func:`liquidity_spread_cap`): the looser
    ``other`` cap for a name not on ``liquidity.tight_symbols``. `tiered=False` reads the ordinary
    cap whatever the name (the roll policy's new-leg check, which the operator's 2026-12-23
    ruling leaves as it was).
    """
    cfg = get_config().risk["liquidity"]
    spread_cap: float = (
        liquidity_spread_cap(quote.underlying) if tiered else cfg["max_bid_ask_spread_pct"]
    )
    out: list[str] = []
    if quote.bid is None or quote.ask is None or quote.ask <= 0:
        out.append("illiquid_no_quote")
    else:
        if quote.bid == 0:
            out.append("illiquid_zero_bid")
        spread = quote.spread_pct
        if spread is None or spread > spread_cap:
            out.append("illiquid_spread_wide")
    if quote.open_interest is None:
        out.append("illiquid_oi_missing")
    elif quote.open_interest < cfg["min_open_interest"]:
        out.append("illiquid_oi_low")
    if enforce_volume:
        if quote.volume is None:
            out.append("illiquid_volume_missing")
        elif quote.volume < cfg["min_option_volume"]:
            out.append("illiquid_volume_low")
    return out


def passes_liquidity_gates(quote: OptionQuote, *, enforce_volume: bool = True) -> bool:
    """True iff the quote clears every liquidity gate. See :func:`liquidity_failures`."""
    return not liquidity_failures(quote, enforce_volume=enforce_volume)


def score_liquidity(quote: OptionQuote) -> float:
    """Return a 0–100 liquidity score (higher is better).

    Averages three sub-scores: spread, open interest, and volume.
    None values are treated as 0 (penalise missing data).

    The spread sub-score is always normalised by the ordinary ``max_bid_ask_spread_pct``, not the
    name's tiered cap (2026-12-23): a score is a ranking input, and one scale keeps a 5% spread
    worth the same on every name, so loosening the gate for non-tight names reorders nothing
    (a candidate that passes only under the looser cap simply scores 0 on spread).
    """
    cfg = get_config().risk["liquidity"]
    max_spread: float = cfg["max_bid_ask_spread_pct"]

    spread = quote.spread_pct
    spread_score = max(0.0, 100.0 - (spread / max_spread) * 100.0) if spread is not None else 0.0

    oi = quote.open_interest
    # Log-scale so high-liquidity options (OI 50k+) score distinctly better than barely-passing ones.
    # log10(1 + oi/10) normalized so OI=1000 ≈ 70, OI=10000 ≈ 85, OI=100000 ≈ 100.
    oi_score = (
        min(100.0, math.log10(1 + (oi or 0) / 10) / math.log10(1001) * 100.0)
        if oi is not None
        else 0.0
    )

    vol = quote.volume
    vol_score = (
        min(100.0, math.log10(1 + (vol or 0)) / math.log10(101) * 100.0) if vol is not None else 0.0
    )

    return round((spread_score + oi_score + vol_score) / 3.0, 2)
