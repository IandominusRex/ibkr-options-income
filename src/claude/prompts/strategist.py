"""Build the prompt string sent to `claude -p` for candidate review."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from src.analytics.market_conditions import render_macro_context
from src.common.schemas import (
    AccountSnapshot,
    FundamentalStats,
    IVStats,
    MarketConditions,
    OptionRight,
    Strategy,
    TechnicalStats,
    TradeCandidate,
)

log = logging.getLogger(__name__)

# Per-underlying analytics keyed by symbol — the raw technical/fundamental/IV-microstructure
# signals that were previously collapsed into the opaque ScoreCard digits before reaching the
# reasoning layer. Threaded through `review_candidates` from the scan's `analytics_map`.
AnalyticsMap = dict[str, tuple[IVStats, TechnicalStats, FundamentalStats]]

# Prompt version, bumped by hand with any edit to the prompts in this module (a test pins the
# format: ``YYYY-MM-DD.N``). Stored on every review row beside the model that produced it.
PROMPT_VERSION = "2026-12-23.1"

# Universe knowledge injected into every review prompt, only for the names under review. Two parts
# with two owners (audit D-1, 2026-12): the hand-written prose below (a tier and the structural
# risk of each name, never a price, an IV rank or a dated research figure: a figure written once
# goes stale, and the model quoted such figures as live) and the membership line, which is NEVER
# typed here: ``universe_context`` renders it from ``effective_universe()`` at build time, so the
# prompt cannot say a name is CC-only while the universe lists it in ``would_own`` (the table
# did, and Claude cut ASTS puts to zero on it). Current levels come from the SCAN-TIME SPOT
# PRICES block and the per-candidate FACTS. Full research lives in UNIVERSE_RESEARCH.md.
_NAME_PROSE: dict[str, str] = {
    "QQQ": "SAFE_BETS; index; tech-heavy",
    "SMH": "SAFE_BETS; semiconductor sector ETF; diversified",
    "SOXX": "SAFE_BETS; semiconductor ETF, SOXL's unlevered twin; little option history here",
    "MAGS": "SAFE_BETS; Roundhill Magnificent Seven ETF; equal-weight "
    "AAPL/MSFT/GOOGL/AMZN/META/NVDA/TSLA, heavily overlaps the other tech names",
    "AAPL": "SAFE_BETS; most liquid chain; structurally low IV",
    "MSFT": "SAFE_BETS; structurally low IV",
    "GOOGL": "SAFE_BETS; diversified revenue",
    "NVDA": "SAFE_BETS; AI leader",
    "AMZN": "SAFE_BETS; AWS + retail + ads",
    "V": "SAFE_BETS; payments moat; structurally low IV; large collateral per share",
    "AMD": "SAFE_BETS; semiconductors",
    "BAC": "SAFE_BETS; money-centre bank",
    "AVGO": "SAFE_BETS; Broadcom; AI networking/custom silicon + VMware; LARGE CSP collateral; "
    "overlaps NVDA/SMH/SOXL semiconductor exposure",
    "XLV": "DIVERSIFIER ETF; healthcare; defensive, low IV, thin premium even when it does fetch",
    "XLP": "DIVERSIFIER ETF; consumer staples; very low IV, rarely clears the IV gate",
    "TLT": "DIVERSIFIER ETF; long Treasuries; very low IV, hedge sleeve",
    "HACK": "DIVERSIFIER ETF; cybersecurity ETF: diversified, liquid; overlaps CRWD and "
    "PANW-style names, not independent of a held cyber name",
    "IGV": "DIVERSIFIER ETF; software ETF: overlaps MSFT/ORCL/CRM and the AI-software trade; "
    "correlated with QQQ",
    "META": "MODERATE; strong free cash flow since 2023; large CSP collateral",
    "PLTR": "MODERATE; AI/defence",
    "HOOD": "MODERATE; retail brokerage; crypto-correlated IV",
    "BABA": "MODERATE; ADR delisting/geopolitical risk, size small",
    "CRWD": "MODERATE; CrowdStrike; cybersecurity leader; LARGE CSP collateral; overlaps HACK",
    "VST": "MODERATE; Vistra; power generation / AI-datacenter power demand",
    "TEM": "MODERATE; Tempus AI; healthcare AI platform",
    "TQQQ": "RISKY; 3x Nasdaq-100; leveraged, daily-reset decay on assignment accepted for this "
    "name; since 2026-11-14 a put on it opens only through the drawdown sleeve",
    "SOXL": "RISKY; 3x semiconductors; fell ~85% in 2022; decay accepted for this account; since "
    "2026-11-14 a put on it opens only through the drawdown sleeve",
    "LABU": "RISKY; 3x biotech + FDA binary risk; leveraged, never assign",
    "IONQ": "RISKY; speculative; quantum computing",
}

_UNIVERSE_HEADER = """
=== UNIVERSE CONTEXT (ticker knowledge — use when writing risks/tradeoffs) ===

Only the names under review are listed. Each line carries the name's tier and structural risk
(written by hand) and, after the bar, its membership in the operator's universe (rendered from
the universe file when this prompt was built: it is the source of truth for what the system may
sell on the name). The block deliberately carries NO prices, IV levels or yields: for any current
level use the SCAN-TIME SPOT PRICES block and the candidate's FACTS, never this block.

Risk tiers: SAFE_BETS (core, fund-manager grade), MODERATE (elevated IV, real fundamentals),
RISKY (speculative / high-IV, assignment is a risk event). Membership: `would_own` names are the
ones a cash-secured put may be sold on; ACTIVELY_WHEELING ones are scanned every intraday cycle,
DIP-WATCH ones only on a genuine >=3% drop (a rally is never a CSP entry signal for them, so a
DIP-WATCH name's price rise is no reason to expect a CSP candidate on it). A name that is not in
`would_own` is a covered-call (CC) name only.
""".strip()

# General rules plus, per name group, the rules that apply only when one of those names is under
# review (so a prompt on one name does not carry another name's rules).
_GENERAL_RULES = (
    '- Flag any candidate whose FACTS show IVR < 30 as "thin premium environment"',
    "- Ideal sell zone: IVR >= 50 (TastyTrade standard); IVR 30-49 = acceptable",
)
_NAME_RULES: tuple[tuple[frozenset[str], str], ...] = (
    (
        frozenset({"AAPL", "MSFT", "V"}),
        "- AAPL/MSFT/V are structurally low-IV: sanity-check any yield claim for them",
    ),
    (
        frozenset({"V", "XLP", "XLV", "TLT"}),
        "- Defensive names (V and XLP/XLV/TLT) are LOW-IV: expect few signals; never inflate "
        "yield claims for them",
    ),
    (
        frozenset({"TQQQ", "SOXL", "LABU"}),
        '- Leveraged ETFs: every review must note "assignment risk is NAV decay", even where '
        "the leveraged name is a deliberate, accepted exception, not an oversight",
    ),
    (frozenset({"BABA"}), "- BABA: every review must note ADR/geopolitical risk"),
    (
        frozenset({"IONQ"}),
        "- Speculative RISKY names (tier on the line): every review must note speculative nature "
        "and cap sizing reminder",
    ),
    (
        frozenset({"AVGO", "CRWD"}),
        "- AVGO/CRWD: large per-share price means large CSP collateral; check it against the "
        "per-ticker cap",
    ),
    (
        frozenset({"HACK", "CRWD", "IGV", "MSFT", "QQQ"}),
        "- HACK/CRWD and IGV/MSFT/QQQ: overlapping exposure, not independent; flag it when more "
        "than one is open or proposed",
    ),
    (
        frozenset({"MAGS"}),
        "- MAGS: flag the overlap with GOOGL/NVDA/AMZN when sizing; it is not independent exposure",
    ),
)


def _membership(name: str, uni: dict[str, object] | None) -> str:
    """One name's membership, from the universe mapping (``None``: the universe was unreadable)."""
    if uni is None:
        return "membership unavailable"

    def _has(key: str) -> bool:
        listed = uni.get(key) or []
        return isinstance(listed, (list, tuple, set, frozenset)) and name in listed

    if _has("would_own"):
        mode = "ACTIVELY_WHEELING" if _has("actively_wheeling") else "DIP-WATCH"
        return f"in would_own (CSP and CC eligible); {mode}"
    if _has("indexes") or _has("watchlist"):
        return "NOT in would_own: CC only, never a CSP candidate"
    return "not in the operator's universe lists"


def universe_context(names: Iterable[str]) -> str:
    """The UNIVERSE CONTEXT block for the *names* under review (audit D-1).

    Hand-written tier/risk prose per name (``_NAME_PROSE``), membership rendered here from
    ``effective_universe()``; a name with no prose gets its membership line only. Only the
    reviewed names appear. An unreadable universe renders ``membership unavailable``, never a
    guess.
    """
    reviewed = sorted({n for n in names if n})
    uni: dict[str, object] | None
    try:
        from src.common.universe import effective_universe

        uni = dict(effective_universe())
    except Exception:
        log.warning("universe_context: the effective universe could not be read", exc_info=True)
        uni = None
    lines = [_UNIVERSE_HEADER, ""]
    for name in reviewed:
        member = _membership(name, uni)
        prose = _NAME_PROSE.get(name)
        lines.append(f"  {name:<5} {prose} | {member}" if prose else f"  {name:<5} {member}")
    rules = [*_GENERAL_RULES, *(r for group, r in _NAME_RULES if group & set(reviewed))]
    lines += ["", "KEY RULES FOR REVIEW:", *rules]
    return "\n".join(lines)


def _backtest_line(cand: TradeCandidate) -> str:
    """Compact on-demand backtest for one candidate, gated by `claude.backtest_in_prompt` (C11).

    Fail-soft and OFF by default: when disabled or on any error, returns an empty string so a
    yfinance hiccup can never break prompt building. Enrichment only — reaches Claude solely
    through this prompt, never the engine (CLAUDE.md fence).
    """
    from src.common.config import get_config

    if not get_config().claude.backtest_in_prompt:
        return ""
    try:
        from src.backtest.on_demand import backtest_candidate

        summary = backtest_candidate(cand)
        return f"Backtest:         {summary}" if summary else ""
    except Exception:
        return ""


def _spot_prices_block(
    candidates: list[TradeCandidate], spot_prices: dict[str, float] | None
) -> list[str]:
    """Render scan-time spot prices for the candidates' underlyings (N17).

    These are the *current* levels (the static universe block carries no prices since
    2026-11-19). Only symbols actually under review are listed, deduped, in candidate order.
    """
    if not spot_prices:
        return []
    seen: set[str] = set()
    rows: list[str] = []
    for c in candidates:
        if c.underlying in seen:
            continue
        seen.add(c.underlying)
        price = spot_prices.get(c.underlying)
        if price is not None:
            rows.append(f"  {c.underlying:<6} ${price:,.2f}")
    if not rows:
        return []
    return [
        "=== SCAN-TIME SPOT PRICES (authoritative — use these for any price level) ===",
        *rows,
        "",
    ]


def _compact_money(v: float) -> str:
    """Render a (possibly large) dollar figure compactly with an explicit sign — e.g. +$12.4B."""
    sign = "+" if v >= 0 else "-"
    a = abs(v)
    if a >= 1e9:
        return f"{sign}${a / 1e9:.1f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.0f}M"
    return f"{sign}${a:,.0f}"


def _analytics_lines(c: TradeCandidate, analytics: AnalyticsMap | None) -> list[str]:
    """Render the raw technical / fundamental / IV-microstructure signals for a candidate's
    underlying.

    These are computed every scan but were previously collapsed into the opaque ScoreCard digits
    (Tech=NN, Fund=NN) before reaching the reasoning layer — so the model was asked to explain a
    name's risks while only seeing a bare composite number. Surfacing the signals lets it reason
    from momentum/trend/regime, leverage/dividend timing, and the IV term-structure/skew, and
    makes the single-ticker SUMMARY GUIDE's request to interpret "RSI/trend" actually satisfiable.

    Enrichment only — like the rest of this prompt these never reach the engine (CLAUDE.md fence).
    """
    if not analytics:
        return []
    triple = analytics.get(c.underlying)
    if triple is None:
        return []
    iv, tech, fund = triple
    lines: list[str] = []

    # Technicals: momentum, regime, trend position vs the SMAs, realised-move magnitude.
    tbits: list[str] = []
    if tech.rsi_14 is not None:
        tbits.append(f"RSI {tech.rsi_14:.0f}")
    if tech.regime is not None:
        tbits.append(f"regime {tech.regime.value}")
    if tech.price > 0:
        if tech.sma_50 is not None:
            tbits.append("above 50d" if tech.price >= tech.sma_50 else "below 50d")
        if tech.sma_200 is not None:
            tbits.append("above 200d" if tech.price >= tech.sma_200 else "below 200d")
    if tech.atr_ratio is not None:
        tbits.append(f"ATR/px {tech.atr_ratio:.1f}%")
    if tbits:
        lines.append(f"Technicals:       {' · '.join(tbits)}")

    # Fundamentals: quality, leverage, free cash flow, and dividend/ex-div (early-assignment
    # timing matters for covered calls — a deep-ITM call can be assigned around the ex-date).
    fbits: list[str] = []
    if fund.pe_ratio is not None:
        fbits.append(f"P/E {fund.pe_ratio:.1f}")
    if fund.debt_to_equity is not None:
        fbits.append(f"D/E {fund.debt_to_equity:.0f}")
    if fund.free_cash_flow is not None:
        fbits.append(f"FCF {_compact_money(fund.free_cash_flow)}")
    if fund.dividend_yield:
        safe = "" if fund.dividend_safe is None else (" safe" if fund.dividend_safe else " unsafe")
        fbits.append(f"div {fund.dividend_yield * 100:.1f}%{safe}")
    if fund.ex_dividend_date is not None:
        fbits.append(f"ex-div {fund.ex_dividend_date}")
    if fbits:
        lines.append(f"Fundamentals:     {' · '.join(fbits)}")

    # IV microstructure: percentile (complements rank), the IV/RV edge, term-structure shape,
    # and put/call skew — the premium-selling edge and tail-pricing the composite IV score hides.
    ibits: list[str] = []
    if iv.current_iv is not None:
        ibits.append(f"IV {iv.current_iv:.1f}%")
    if iv.hv_30 is not None:
        ibits.append(f"HV30 {iv.hv_30:.1f}%")
    if iv.iv_percentile is not None:
        ibits.append(f"IV%ile {iv.iv_percentile:.0f}")
    if iv.iv_rv_ratio is not None:
        ibits.append(f"IV/RV {iv.iv_rv_ratio:.2f}")
    if iv.term_structure_slope is not None:
        shape = "contango" if iv.term_structure_slope > 0 else "backwardation"
        ibits.append(f"term {iv.term_structure_slope:+.4f} ({shape})")
    if iv.put_call_skew is not None:
        ibits.append(f"skew {iv.put_call_skew:+.2f}")
    if ibits:
        lines.append(f"IV structure:     {' · '.join(ibits)}")

    return lines


def _ideal_zone_lines(c: TradeCandidate) -> list[str]:
    """Render the deterministic ideal zone for a candidate.

    Gives the model a *reference point* rather than an isolated quote: the strike band the
    technicals and IV imply, the credit below which the trade carries no variance-risk
    premium, and the underlying level that would restore the intended cushion. The model's job
    is to reconcile the offered contract with these, not to recompute them — the numbers are
    produced by ``analytics.fair_value`` in deterministic Python.

    Enrichment only — never reaches the engine (CLAUDE.md fence).
    """
    zone = c.ideal
    if zone is None:
        return []
    lines: list[str] = []
    if zone.strike_lo is not None and zone.strike_hi is not None:
        placement = "inside" if zone.strike_lo <= c.strike <= zone.strike_hi else "OUTSIDE"
        anchor = f" (anchor ${zone.strike_anchor:.2f})" if zone.strike_anchor is not None else ""
        lines.append(
            f"Ideal strike:     ${zone.strike_lo:.2f}-${zone.strike_hi:.2f}{anchor};"
            f" this contract's ${c.strike:.2f} is {placement}"
        )
    if zone.strike_anchors:
        lines.append(f"Zone drivers:     {' · '.join(zone.strike_anchors)}")
    if zone.min_credit is not None:
        verdict = "below" if c.premium < zone.min_credit else "above"
        lines.append(
            f"Ideal credit:     >= ${zone.min_credit:.2f}/sh"
            f" (offered ${c.premium:.2f} is {verdict} it)"
        )
    if zone.credit_anchors:
        lines.append(f"Credit basis:     {' · '.join(zone.credit_anchors)}")
    if zone.action_note:
        lines.append(f"Action level:     {zone.action_note}")
    if zone.buy_below is not None:
        lines.append(f"Share entry:      buy below ${zone.buy_below:.2f}")
    if lines:
        lines.append(f"Zone confidence:  {zone.confidence} (how much data the zone had)")
    return lines


def _iv_bucket(rank: float) -> str:
    """TastyTrade-style IV rank bucket used by F5 below: <30 thin, 30-60 normal, >60 rich."""
    if rank > 60:
        return "RICH"
    if rank < 30:
        return "THIN"
    return "NORMAL"


def _candidate_facts(
    c: TradeCandidate, spot: float | None, *, gate_passed: bool = True
) -> list[str]:
    """Numbered, deterministic FACTS about one candidate — computed in Python so the model
    never has to derive moneyness, cushion, or earnings timing itself (Task 10: the local
    Ollama reviewer was misreading an out-of-the-money put as "in the money" and treating a
    post-expiry earnings date as event risk when left to work that out from raw numbers).

    Consumed as an ``F1``-``F7`` block in the prompt; the DECISION RUBRIC asks the model to cite
    these ids (plus any future ``N#`` news ids) in ``evidence`` rather than re-deriving or
    inventing numbers. Every line degrades independently — a candidate missing spot, earnings,
    an ideal zone, IV rank, or IV/RV just omits that fact instead of guessing at it.

    ``gate_passed`` (Task 10 fix round 1): ``F7`` claims the deterministic Rules Engine passed
    this specific candidate, which is only true on the full-universe path — the single-ticker
    deep-dive (``build_prompt(..., single_ticker=True)``) can review a near-miss that failed
    every gate (``scan.py``'s ``cc_near_miss``/``csp_near_miss`` fallback when nothing cleared).
    Callers pass ``gate_passed=False`` for that path so ``F7`` is omitted rather than asserting a
    pass that didn't happen — a plan-mandated defect the review caught: printing "F7 Passed every
    deterministic gate" for a candidate the gate actually rejected would hand the model a false
    premise to reason from.
    """
    facts: list[str] = []
    is_put = c.right == OptionRight.PUT
    right_word = "put" if is_put else "call"

    if spot:
        strike_pct = abs(spot - c.strike) / spot * 100
        direction = "BELOW" if c.strike < spot else "ABOVE"
        # OTM: a put's strike sits below spot; a call's strike sits above spot.
        otm = (is_put and c.strike < spot) or (not is_put and c.strike > spot)
        moneyness = "out-of-the-money" if otm else "in-the-money"
        facts.append(
            f"F1 Strike ${c.strike:.2f} is {strike_pct:.1f}% {direction} spot ${spot:.2f} "
            f"→ {moneyness} {right_word}"
        )

        be_direction = "below spot" if c.breakeven <= spot else "above spot"
        be_pct = abs(spot - c.breakeven) / spot * 100
        facts.append(f"F2 Breakeven ${c.breakeven:.2f} = {be_pct:.1f}% cushion {be_direction}")

    if c.next_earnings is not None:
        if c.next_earnings > c.expiry:
            facts.append(
                f"F3 Earnings {c.next_earnings} is AFTER expiry {c.expiry} → no earnings "
                "inside this trade"
            )
        else:
            days_before = (c.expiry - c.next_earnings).days
            facts.append(
                f"F3 Earnings {c.next_earnings} is INSIDE this trade ({days_before} days "
                "before expiry) → event risk"
            )

    if c.ideal is not None and c.ideal.min_credit:
        floor = c.ideal.min_credit
        edge_pct = (c.premium - floor) / floor * 100
        if edge_pct >= 0:
            facts.append(
                f"F4 Credit ${c.premium:.2f} vs fair-value floor ${floor:.2f} → "
                f"+{edge_pct:.0f}% edge over the variance-risk-premium floor"
            )
        else:
            facts.append(
                f"F4 Credit ${c.premium:.2f} vs fair-value floor ${floor:.2f} → "
                f"{edge_pct:.0f}% UNDER the variance-risk-premium floor"
            )

    # Task 9 gave a missing IV rank a neutral score + an `iv_rank_unavailable` tag rather than
    # inventing a bucket — F5 must say the same thing plainly instead of guessing a bucket.
    if c.iv_rank is not None:
        facts.append(
            f"F5 IV rank {c.iv_rank:.0f} → premium is {_iv_bucket(c.iv_rank)} vs its own year"
        )
    else:
        facts.append("F5 IV rank unavailable (no IV history) → premium richness unknown")

    if c.iv_rv_ratio is not None:
        note = (
            "options priced above realised movement"
            if c.iv_rv_ratio >= 1.0
            else "options priced at/below realised movement"
        )
        facts.append(f"F6 IV/RV {c.iv_rv_ratio:.2f} → {note}")

    if gate_passed:
        if c.premium_trial:
            # A premium-trial lot (paper; ``premium_trial:`` in risk_limits.yaml; audit D-2): a
            # deliberate one-lot put the Rules Engine let through although its credit is under the
            # fair-value floor and/or its IV/RV ratio under the minimum. F7 must not claim those
            # gates passed (F4 and F6 show otherwise). It says what was waived and nothing about
            # the size or the cut (R-8): it only tells the truth.
            facts.append(
                "F7 This is a premium trial lot: it passed the other deterministic gates (delta, liquidity, "
                "earnings blackout, concentration); the premium trial waived the fair-value floor and "
                "the IV/RV minimum on purpose for this small trial lot, so a credit under the floor "
                "(F4) or a low IV/RV (F6) is how a trial lot is meant to look, not a rule "
                "breach"
                + (
                    "; it also opened on a bottoming signal"
                    if c.sizing is not None and c.sizing.vrp_waived
                    else ""
                )
            )
        elif c.sizing is not None and c.sizing.vrp_waived:
            # A name-level bottoming-signal lot is exempt from the fair-value floor (and only
            # that): F4 shows the credit is under it, so F7 must not claim the floor was met.
            facts.append(
                "F7 Passed every deterministic gate (delta, liquidity, IV, earnings blackout, "
                "concentration); the fair-value floor was waived because this lot opened on a "
                "bottoming signal"
            )
        elif c.vrp_lane is None:
            facts.append(
                "F7 Passed every deterministic gate (delta, liquidity, fair value, IV, earnings "
                "blackout, concentration)"
            )
        if c.vrp_lane is not None:
            # A robust-RV lane lot (paper; ``income.vrp_lane`` in risk_limits.yaml; week review
            # W-16): the lane waives the ordinary fair-value, IV-rank and IV/RV floors and holds the
            # put to its own floor at RV*. F7 says so from the note's figures alone, and, like the
            # trial's line, nothing about the size or any later step (R-8). A lot may carry the
            # trial tag as well: both lines then show.
            lane = c.vrp_lane
            facts.append(
                "F7 This is a robust-RV lane lot: it passed the other deterministic gates (delta, "
                "liquidity, earnings blackout, concentration) and the lane's own floor: a credit of "
                f"at least ${lane.min_credit:.2f} a share (Black-Scholes at RV* {lane.rv_star:.1f}%) "
                f"with IV/RV* {lane.iv_rv_star:.2f}; the lane waived the ordinary fair-value, "
                "IV-rank and IV/RV floors on purpose, so a credit under the ordinary fair-value "
                "floor (F4), a low IV rank (F5) or a low IV/RV (F6) is how a lane lot is meant to "
                "look, not a rule breach"
            )

    return facts


def _size_lines(c: TradeCandidate) -> list[str]:
    """The candidate's deterministic size, and for a name under the scale-in ladder its zone.

    The size already includes every market-regime limit (the sizer and the gate apply them before
    a candidate reaches Claude), which is what lets the task text tell the model not to count the
    regime a second time when it suggests a smaller number.
    """
    note = c.sizing
    if c.strategy != Strategy.CASH_SECURED_PUT or note is None:
        return [f"Size:             {c.contracts} contracts (deterministic)"]
    lines = [
        f"Size:             {c.contracts} contracts (deterministic, after market-regime limits; "
        f"regime {note.regime.value} on {note.regime_index})"
    ]
    zone = note.scale_in
    if zone is not None:
        where = f"support ${zone.support:,.2f}, " if zone.support is not None else ""
        lines.append(
            f"Next lot zone:    ${zone.zone_low:,.2f}-${zone.zone_high:,.2f} "
            f"({where}{zone.min_gap_pct:.1f}% below the last lot)"
        )
    return lines


def _vix_context(vix: float | None) -> str:
    """One-line macro-vol regime hint derived from the VIX level.

    Delegates to ``analytics.market_conditions.vix_regime``. The Telegram card
    (``formatters._vix_regime``) keeps its own terser phrasing for message-length reasons but
    uses the same 15/20/30 thresholds — keep them in step if either is retuned.
    """
    if vix is None:
        return "VIX: unavailable"
    from src.analytics.market_conditions import vix_regime

    return f"VIX: {vix:.1f} ({vix_regime(vix)})"


_NAME_NOTES_RULE = (
    "NAME NOTES give each name's situation. Cite their ids (META:F3, META:E1, C#) like other "
    "facts. A profile is general knowledge, never the only reason for a verdict."
)


def build_prompt(
    candidates: list[TradeCandidate],
    account: AccountSnapshot,
    market_conditions: MarketConditions | None = None,
    spot_prices: dict[str, float] | None = None,
    sector_context: str | None = None,
    single_ticker: bool = False,
    analytics: AnalyticsMap | None = None,
    news_block: str | None = None,
    picture_block: str | None = None,
    fact_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    plan_block: str | None = None,
) -> str:
    """Build the full prompt string sent to the reasoning backend.

    Returns an empty string if there are no candidates (caller skips the call).
    There is no memory of the model's own past recommendations in the prompt (spec decision 1):
    what it is given is the state of the market (``picture_block``) and of the book
    (``fact_block``), not a record of what it said before.
    market_conditions: optional macro snapshot (VIX) so the reasoning layer can weigh the
        vol regime. Enrichment only — it never changes the deterministic gates.
    spot_prices: optional scan-time {symbol: spot} so the model reasons from current levels
        rather than any price figure (the static universe block carries none since 2026-11-19; N17).
    sector_context: optional pre-rendered SECTOR & MARKET BACKDROP block (single-ticker scans
        only) so the model can place the name against its industry and the broad market.
    single_ticker: when True, this is a `/scan TICKER` deep-dive — the task asks for a plain-
        English ``summary`` that *explains what each metric means* and synthesizes the overall
        sentiment. The full-universe path leaves it False to keep the buy-list cards concise.
    analytics: optional {symbol: (IVStats, TechnicalStats, FundamentalStats)} so each candidate
        is annotated with the raw technical/fundamental/IV-microstructure signals — not just the
        opaque ScoreCard composites. Enrichment only (CLAUDE.md fence).
    news_block: optional pre-rendered ``=== NEWS ===`` block (Task 11, ``N#`` ids —
        :func:`src.claude.news_context.build_news_block`) so the DECISION RUBRIC's "cite a
        FACT (F#) or NEWS item (N#)" instruction has real news to point at, on both the
        full-universe and single-ticker paths. Precomputed by the caller — like every other
        optional context block here, `build_prompt` itself performs no I/O — and omitted
        entirely when `None`/empty, matching every other block's fail-soft pattern.
    picture_block: optional pre-rendered ``=== MARKET PICTURE ===`` block
        (:func:`src.claude.picture_context.load_picture_block`): the regimes, numbers and
        multi-week stories every Claude call reads. Enrichment only.
    fact_block: optional pre-rendered fact layer (:func:`src.claude.fact_context.review_context`
        ``.text``, Mastermind B1 Task 15): the BOOK, MARKET STATE, EVENTS, NAMES and TRACK RECORD
        blocks with their ``BK#``/``MK#``/``EV#``/``NM#``/``TR#`` ids and the rules for citing them.
        It replaces the old ``=== YOUR BOOK ===`` block. Enrichment only; empty (facts off, or the
        local reviewer) leaves the prompt as it was.
    dossier_block: optional pre-rendered ``=== NAME NOTES ===`` block
        (:func:`src.claude.dossier_context.dossier_block`): each reviewed name's situation (kind,
        health, current story, dated events, key numbers; the full note adds a profile of
        general knowledge). Enrichment only.
    value_block: optional pre-rendered ``=== VALUE NOTE ===`` block
        (:func:`src.claude.value_context.load_value_block`): what the value book thinks of each
        reviewed name it knows. Context only; it ends with its own rule line and moves no gate.
    plan_block: optional pre-rendered ``=== PLAN ===`` block
        (:func:`src.claude.plan_context.build`, Mastermind B2): today's plan, labelled as a
        language model's prose, after the fact blocks. A held-out scan passes none, and so does
        the local reviewer. Context only; it moves no gate.
    """
    if not candidates:
        return ""

    vix = market_conditions.vix if market_conditions else None
    # The full-universe path always reviews gate-approved candidates, so it can state that
    # plainly. The single-ticker deep-dive may also review the closest *near-miss* when nothing
    # cleared the gate (so the card still gets a Read), so its framing stays neutral about gate
    # status — the card itself shows each contract's pass/fail and reason.
    if single_ticker:
        role = (
            "These candidates were surfaced by the deterministic screen for a single-ticker "
            "deep-dive (they may not all have cleared every risk gate — the card shows each "
            "contract's status). Your role is enrichment only: explain the risks, tradeoffs, and "
            "assignment considerations and synthesize an overall read. You cannot place, size, or "
            "block orders."
        )
    else:
        role = (
            "These candidates have already been approved by the deterministic Rules Engine. "
            "Your role is enrichment only: re-rank by priority and explain the risks, tradeoffs, "
            "and assignment considerations so the trader can make an informed final decision. "
            "You cannot place or price orders or change a strike, and you can never raise a "
            "size: your only say on size is to suggest a smaller number of contracts for a "
            "cash-secured put (max_contracts, see YOUR TASK)."
        )
    lines: list[str] = [
        "You are a disciplined options income strategist reviewing proposed covered call (CC) "
        "and cash-secured put (CSP) trades for an Interactive Brokers account.",
        "",
        role,
        "",
        universe_context({c.underlying for c in candidates}),
        "",
    ]

    # Scan-time spot prices override the stale static anchors (N17).
    lines += _spot_prices_block(candidates, spot_prices)

    # Single-ticker deep-dive: the sector/market backdrop so the model judges the name in context.
    if single_ticker and sector_context:
        lines += [sector_context, ""]

    lines += [
        "=== MARKET CONTEXT ===",
        _vix_context(vix),
        "",
    ]

    # The shared market picture (regimes, numbers, multi-week stories): the same block every
    # Claude call reads, so a story never reads differently in two places.
    if picture_block:
        lines += [picture_block, ""]

    # Macro backdrop: VIX term structure, rates, the tape and broad-market news flow. Only the
    # single-ticker deep-dive gets it — the full-universe prompt is shared across ~10 candidates
    # and must stay compact enough for the local model's context window.
    if single_ticker:
        macro_block = render_macro_context(market_conditions)
        if macro_block:
            lines += [macro_block, ""]

    # Recent news (Task 11) — same block on both the full-universe and single-ticker paths, so
    # the DECISION RUBRIC's "cite a FACT (F#) or NEWS item (N#)" instruction always has real
    # N# ids available when news was fetched. Precomputed by the caller (enrichment; no I/O here).
    if news_block:
        lines += [news_block, ""]

    lines += [
        "=== PORTFOLIO SUMMARY ===",
        f"Net Liquidation: ${account.net_liquidation:,.0f}",
        f"Buying Power:    ${account.buying_power:,.0f}",
        f"Maint. Margin:   ${account.maintenance_margin:,.0f}",
        f"Excess Liquidity:${account.excess_liquidity:,.0f}",
        "",
    ]

    # The fact layer: what is already open on these names and what was just stopped out (without
    # it every re-entry looks like a fresh, independent trade), the market's state, the dated
    # events, the names' levels and the run's track record, each with an id Claude can cite.
    if fact_block:
        lines += [fact_block, ""]

    # Today's plan (a language model's prose, labelled so), unless this scan is held out of it.
    if plan_block:
        lines += [plan_block, ""]

    # Each reviewed name's situation (the news process keeps a dossier per name): after the
    # picture and the book, before the candidates it is about.
    if dossier_block:
        lines += [dossier_block, _NAME_NOTES_RULE, ""]

    # What the value book thinks of the reviewed names it knows (context only, after the notes).
    if value_block:
        lines += [value_block, ""]

    lines.append("=== TRADE CANDIDATES ===")

    for i, c in enumerate(candidates, 1):
        lines.append(f"\n--- Candidate {i} ---")
        lines.append(f"ID:               {c.candidate_id}")
        lines.append(f"Strategy:         {c.strategy.value.replace('_', ' ').upper()}")
        lines.append(f"Symbol:           {c.underlying}  ({c.right.value})")
        lines.append(f"Strike / Expiry:  ${c.strike:.2f}  {c.expiry}  ({c.dte} DTE)")
        lines.append(f"Premium ($/share):{c.premium:.4f}   Contracts: {c.contracts}")
        lines += _size_lines(c)
        lines.append(
            f"ROC:              {c.roc_pct:.2f}%   Ann. Yield: {c.annualized_yield_pct:.1f}%"
        )
        lines.append(f"Breakeven:        ${c.breakeven:.2f}")
        if c.delta is not None:
            lines.append(f"Delta:            {c.delta:.3f}")
        if c.iv_rank is not None:
            lines.append(f"IV Rank:          {c.iv_rank:.1f}/100")
        if c.vrp is not None:
            lines.append(f"VRP (IV−HV30):    {c.vrp:+.1f}%  (positive = options rich vs realised)")
        if c.prob_otm is not None:
            lines.append(f"Prob. OTM (≈1−|Δ|): {c.prob_otm:.1%}  (P expire OTM, not P profit)")
        lines.append(f"Blended Score:    {c.blended_score:.1f}/100")
        backtest_line = _backtest_line(c)
        if backtest_line:
            lines.append(backtest_line)
        lines.append(f"Rationale Tags:   {', '.join(c.rationale_tags) or 'none'}")
        lines.append(
            f"ScoreCard:        IV={c.scores.iv_score:.0f}  Tech={c.scores.technical_score:.0f}  "
            f"Fund={c.scores.fundamental_score:.0f}  Liq={c.scores.liquidity_score:.0f}  "
            f"AsnRisk={c.scores.assignment_safety_score:.0f}"
        )
        # Raw signals behind the Tech/Fund/IV composites above (enrichment — never gates).
        lines += _analytics_lines(c, analytics)
        # Where this contract *should* sit, per deterministic technicals + IV. Gives the model a
        # reference to reconcile the offered strike/credit against instead of judging in a vacuum.
        lines += _ideal_zone_lines(c)
        # Deterministic FACTS (Task 10) — moneyness, cushion, earnings timing, fair-value edge,
        # IV rank/RV bucket, and (full-universe only — see gate_passed docstring) the gate-pass
        # line, all computed in Python so the model reads them instead of deriving (and
        # sometimes misreading) them itself.
        candidate_spot = spot_prices.get(c.underlying) if spot_prices else None
        lines.append("FACTS:")
        lines += [
            f"  {fact}"
            for fact in _candidate_facts(c, candidate_spot, gate_passed=not single_ticker)
        ]
        if c.next_earnings is not None:
            lines.append(f"Next Earnings:    {c.next_earnings}  (event risk — see sentiment below)")
        _sd = c.scores.sentiment_detail
        if _sd is not None and _sd.overall is not None:
            parts = [f"overall {_sd.overall:.0f}/100 ({_sd.label})"]
            if _sd.delta_1d is not None:
                parts.append(f"Δ1d {_sd.delta_1d:+.0f}")
            if _sd.stocktwits is not None:
                parts.append(f"StockTwits {_sd.stocktwits:.0f} [{_sd.stocktwits_msgs} msgs]")
            if _sd.news is not None:
                parts.append(f"News {_sd.news:.0f} [{_sd.news_count} hdl]")
            if _sd.reddit is not None:
                parts.append(f"Reddit {_sd.reddit:.0f}")
            lines.append(f"Sentiment:        {'  '.join(parts)}")
            if _sd.top_headline:
                lines.append(f"Top Headline:     {_sd.top_headline[:120]}")

    candidate_ids = [c.candidate_id for c in candidates]
    # `summary` is requested on every path (Task 10). The single-ticker deep-dive's job is to
    # *teach* — explain what the metrics mean and synthesize the sentiment — so it points at the
    # longer SUMMARY GUIDE below; the full-universe buy-list asks for a short 2-3 sentence
    # synthesis directly in the schema so its cards stay scannable.
    summary_schema_line = (
        '  "summary": "<see SUMMARY GUIDE below>",'
        if single_ticker
        else '  "summary": "<2-3 sentence plain-English synthesis>",'
    )
    # With the fact layer in the prompt the model may also cite its ids; without it (facts off,
    # or the local reviewer) the rubric reads exactly as it did before Mastermind B1.
    if fact_block:
        evidence_rule = [
            'Put the F#/N#/BK#/MK#/EV#/NM#/TR# ids you relied on in "evidence". Do not restate '
            "numbers that are not shown."
        ]
        evidence_schema_line = (
            '  "evidence": ["<F#, N#, BK#, MK#, EV#, NM# or TR# id you relied on>", ...],'
        )
    else:
        evidence_rule = [
            'Put the F#/N# ids you relied on in "evidence". Do not restate numbers that are not in '
            "FACTS."
        ]
        evidence_schema_line = '  "evidence": ["<F# or N# id you relied on>", ...],'
    summary_guide: list[str] = []
    if single_ticker:
        summary_guide = [
            "",
            "=== SUMMARY GUIDE (single-ticker deep-dive) ===",
            "Write `summary` for a smart trader who is NOT an options expert. In 4-6 sentences, "
            "plain English, no jargon dumps:",
            "  1. Translate the key numbers into meaning — IV rank/percentile (is option premium "
            "rich or cheap vs this name's own history?), VRP and IV/RV (are options overpriced vs "
            "realised movement — the premium-selling edge?), delta (rough assignment odds), "
            "RSI/regime/trend-vs-SMAs (momentum and direction), term structure and put/call skew "
            "(timing and tail pricing), days-to-earnings and ex-dividend (event/early-assignment "
            "risk). Say what each *implies*, don't just restate the number; skip any that aren't "
            "shown.",
            "  2. Read the backdrop: the VIX regime, the MACRO BACKDROP (VIX term structure — "
            "backwardation means near-term risk is priced above 3-month, so premium that looks "
            "rich may be fairly priced for a real event; the 10-year level and its 5-day move; the "
            "SPY tape; broad-market headline tone) and the SECTOR & MARKET BACKDROP — is the "
            "sector leading or lagging, is the name out/under-performing it, what does all of it "
            "imply for selling premium here right now?",
            "  3. Address the IDEAL STRIKE / IDEAL CREDIT lines directly. They are computed "
            "deterministically from support/resistance, the expected move, earnings timing and "
            "Black-Scholes fair value at *realised* vol — treat them as the reference, not as a "
            "suggestion to re-derive. If the offered strike sits OUTSIDE the zone or the offered "
            "credit is BELOW the ideal, say plainly what that costs the seller (less cushion, or "
            "no variance-risk premium for the risk taken) and whether the rest of the setup "
            "justifies it anyway. If both are comfortably met, say so — that is the strongest "
            "single argument for the trade.",
            "  4. Factor in the SENTIMENT line if present: it blends StockTwits self-tags, recent "
            "news headlines, and (if available) Reddit into one 0-100 read. Weigh it by its sample "
            "size (msgs/hdl counts) and its 1-day change (Δ1d) — a sharp swing or a fresh headline "
            "matters more than a stale flat reading. Sentiment is MOST decision-relevant when "
            "earnings are near (see Next Earnings): bullish crowd + imminent earnings = elevated "
            "gap risk for a premium seller; treat it as event risk, not a green light.",
            "  5. Synthesize: pull it together into one clear sentiment read on the ticker and "
            "whether this is a good moment to sell premium on it — and why. If it is not, say "
            "what would have to change (a level, a credit, an IV rank) to make it one.",
            "Be specific to THIS ticker's actual numbers; never invent data not shown above. If the "
            "Sentiment line is absent, say sentiment data was unavailable rather than guessing.",
        ]
    # Task 10 fix round 1: the rubric's opening line must not claim a gate pass on the
    # single-ticker path, which can review a near-miss that failed every gate (scan.py's
    # cc_near_miss/csp_near_miss fallback) alongside — or instead of — a genuinely passed
    # candidate in the same call. Since the model can't tell which is which from the framing
    # alone, the single-ticker intro stays neutral for every candidate in that call, not just
    # the near-misses. The sell/wait/skip definitions and the evidence instruction are unchanged
    # either way.
    if single_ticker:
        rubric_intro = [
            "These candidates may not have passed every deterministic gate; judge them on the "
            "FACTS and NEWS below rather than assuming a pass. Judge each candidate on the FACTS "
            "and NEWS: sell, wait or skip, citing a specific FACT (F#) or NEWS item (N#) for any "
            "wait or skip, and for a sell when the facts are mixed:",
        ]
    else:
        rubric_intro = [
            "Every candidate below already PASSED the deterministic Rules Engine (F7). Judge "
            "each candidate on the FACTS and NEWS: sell, wait or skip, citing a specific FACT "
            "(F#) or NEWS item (N#) for any wait or skip, and for a sell when the facts are mixed:",
        ]
    # Claude's one lever on size (spec section 9): a smaller contract count for a cash-secured
    # put. Asked for only on the full-universe path: nothing consumes a cut from /scan TICKER.
    size_schema: list[str] = []
    size_guide: list[str] = []
    if not single_ticker:
        size_schema = [
            '  "max_contracts": <integer from 0 to the candidate\'s Size; cash-secured puts only,'
            " leave it out for covered calls>,",
            '  "size_reason": "<one sentence citing F#/N#/S# ids; empty when you keep the size>",',
        ]
        size_guide = [
            "",
            "max_contracts: an integer from 0 to that candidate's Size. The market-regime limits "
            "above already price the regime: cut only for something specific to this name or "
            "trade inside its window (a dated event, a thesis-breaking story, an existing "
            "position on the same bet). Return the Size to keep it; a larger number is ignored. "
            "0 means not now. size_reason: one sentence citing F#/N#/S# ids.",
        ]
    lines += [
        *summary_guide,
        "",
        "=== DECISION RUBRIC ===",
        *rubric_intro,
        "  sell — no concrete red flag inside this trade's window.",
        "  wait — a dated catalyst falls INSIDE this trade (earnings per F3, a scheduled event "
        "in NEWS)",
        "         that should pass first. Name it.",
        "  skip — NEWS shows a thesis-breaking development (guidance cut, fraud, delisting, M&A) "
        "that",
        "         makes being assigned undesirable. Name it.",
        *evidence_rule,
        "Earnings dated AFTER expiry are NOT a risk to this trade.",
        "",
        "=== YOUR TASK ===",
        f'Review all {len(candidates)} candidates above and return {{"reviews": [ … ]}} — one '
        "object per candidate, ordered by your recommended priority (1 = best to trade first).",
        "",
        "Each object must match this exact schema:",
        "{",
        '  "candidate_id": "<string — copy from candidate ID above>",',
        '  "priority": <integer, 1 = highest>,',
        '  "recommendation": "<sell | wait | skip>",',
        '  "why_attractive": "<2-3 sentences>",',
        '  "risks": "<2-3 sentences>",',
        '  "tradeoffs": "<2-3 sentences>",',
        '  "assignment_considerations": "<2-3 sentences>",',
        '  "rolling_considerations": "<2-3 sentences or empty string>",',
        summary_schema_line,
        evidence_schema_line,
        *size_schema,
        '  "confidence": <float 0.0-1.0>',
        "}",
        *size_guide,
        "",
        f"Candidate IDs to include (all {len(candidates)}): {candidate_ids}",
        "",
        'Return ONLY {"reviews": [ … one object per candidate … ]} — no prose, no markdown '
        "fences, no commentary.",
        "Be concise: this output is sent directly to Telegram.",
    ]

    return "\n".join(lines)
