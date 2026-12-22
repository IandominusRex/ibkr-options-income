"""Format TradeCandidate + optional ClaudeReview into a Telegram MarkdownV2 message.

Provides formatters for:
- Trade candidates with approval buttons
- Query commands: positions, account, health, status, fills history, pending approvals
- Execution notifications: fills, live confirmation, roll alerts
- System events: startup, EOD report
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from src.common.envelope_types import EnvelopeSnapshot, ShockResult
from src.common.market_hours import today_et
from src.common.schemas import (
    AccountSnapshot,
    AssessedContract,
    AutonomyLevel,
    BuyCandidate,
    ClaudeReview,
    EODSummary,
    EODTrade,
    FundamentalStats,
    IdealZone,
    IVStats,
    LesSignal,
    MarketConditions,
    MarketRegime,
    OptionQuote,
    OptionRight,
    PositionSnapshot,
    Regime,
    RepairProposal,
    RollAlert,
    RollDecision,
    RollReview,
    SectorContext,
    Strategy,
    TechnicalStats,
    TradeCandidate,
)

if TYPE_CHECKING:
    from src.common.brief_view import HealthView
    from src.reporting.put_day import PutDay
    from src.reporting.scoreboard import Scoreboard
    from src.storage.envelope_switches import ProtectionStatus
from src.engine.regime_limits import claude_cut

# M5 Task 5.3: the trigger-code → human-label mapping moved to src/monitor/triggers.py (beside
# the codes it names) so the Telegram formatter and the web API import the one mapping. Kept as
# the private alias this module's callers already use.
from src.monitor.triggers import humanize_trigger as _humanize_trigger


def fmt_strike(strike: float) -> str:
    """A strike as the exchange lists it: ``235`` and ``13.5``, never ``14`` for 13.5.

    ``{strike:.0f}`` rounded half-dollar strikes to a *different real listed strike* on every
    card and notification — an operator approving "$14" was approving the $13.50 contract.
    """
    return f"{strike:.2f}".rstrip("0").rstrip(".")


_ESCAPE_RE = re.compile(r"([_*\[\]()~`>#+\-=|{}.!\\])")


def _md(text: str) -> str:
    """Escape all MarkdownV2 special characters."""
    return _ESCAPE_RE.sub(r"\\\1", str(text))


def _icon(ok: bool) -> str:
    return "🟢" if ok else "🔴"


def _candidate_sources(c: TradeCandidate) -> str:
    """MarkdownV2-ready data-source string for one trade candidate."""
    parts = ["IBKR option chain"]
    if c.price_source == "yfinance":
        parts.append("yfinance spot \\(fallback\\)")
    if c.greeks_source != "ibkr":
        parts.append("yfinance Greeks \\(fallback\\)")
    return " · ".join(parts)


def contract_label(underlying: str, strike: float, right: OptionRight | str, expiry: date) -> str:
    """Human-readable contract identity: ``AAPL $245C Aug 18``.

    The one place a contract is named for a human. Position-derived alerts used to print the
    raw OCC symbol (``AAPL  260818C00245000``, double space and all) while every other card
    in the system rendered this form — the same contract was unrecognisable between two
    messages. Returns plain text; escape at the call site if the card is MarkdownV2.
    """
    r = right.value if isinstance(right, OptionRight) else str(right)
    letter = "C" if r.upper().startswith("C") else "P"
    return f"{underlying} ${strike:g}{letter} {expiry:%b %d}"


def _pnl(v: float) -> str:
    """Format a P&L value with no decimals, e.g. +$1,234 or -$567."""
    return f"+${v:,.0f}" if v >= 0 else f"-${abs(v):,.0f}"


def _pnl2(v: float) -> str:
    """Format a P&L value with two decimal places."""
    return f"+${v:,.2f}" if v >= 0 else f"-${abs(v):,.2f}"


def _size_line(c: TradeCandidate) -> str | None:
    """Why a CSP was sized below what capital allows, in words (None when nothing cut it).

    Examples: ``Size 6 of 10 (leveraged ETF, 3×, calm)``, ``Size 3 of 10 (QQQ stressed)``,
    ``Size 1 of 10 (QQQ crisis; today's guaranteed lot)``. A name-level bottoming-signal lot
    whose credit is under the fair-value floor says so (``bottoming-signal lot: fair-value floor
    waived``), cut or not. Plain text: the caller escapes it.
    """
    if c.premium_trial:
        return f"Size {c.contracts} (premium trial: the credit is thin against recent price swings)"
    if c.vrp_lane is not None:
        return (
            f"Size {c.contracts} (robust-RV lane: the credit clears a fair price at the stock's "
            "usual price swings)"
        )
    note = c.sizing
    if note is None:
        return None
    trimmed = note.pre_regime_contracts > c.contracts
    if not trimmed and not note.floor_lot and not note.vrp_waived and not note.envelope_binding:
        return None
    triggers = note.scale_in.triggers if note.scale_in is not None else []
    if note.ceiling_kind == "leveraged_ceiling" and note.leverage is not None:
        tier = note.leverage_tier or "calm"
        why = f"leveraged ETF, {note.leverage}×, {tier}"
        if tier == "stressed":
            if note.regime != MarketRegime.NORMAL:
                why += f": {note.regime_index} {note.regime.value}"
            elif triggers:
                why += ": " + ", ".join(t.replace("_", " ") for t in triggers)
    elif note.regime != MarketRegime.NORMAL:
        why = f"{note.regime_index} {note.regime.value}"
    else:
        why = ""
    if note.floor_lot:
        why = f"{why}; today's guaranteed lot" if why else "today's guaranteed lot"
    if note.vrp_waived:
        waived = "bottoming-signal lot: fair-value floor waived"
        why = f"{why}; {waived}" if why else waived
    if note.envelope_binding:
        measure = {
            "shock_budget": "S10",
            "gross_budget": "U_ew",
            "t20_budget": "T20",
            "s20_budget": "S20",
        }
        env = f"risk envelope: {measure.get(note.envelope_binding, note.envelope_binding)}"
        why = f"{why}; {env}" if why else env
        trimmed = trimmed or (note.envelope_from or 0) > c.contracts
    size = (
        f"Size {c.contracts} of {note.pre_regime_contracts}" if trimmed else f"Size {c.contracts}"
    )
    return f"{size} ({why})" if why else size


def _claude_size_suggestion(c: TradeCandidate, review: ClaudeReview | None) -> str | None:
    """Claude's smaller-size suggestion for an opening CSP card, in words (None when it has none).

    Shown only when ``claude_cut`` would honour it (a Claude CLI review with an integer from 0 to
    just below the card's size): the card stays the same size and approval still sends it, the
    line is information. Plain text: the caller escapes it.
    """
    if review is None or c.strategy != Strategy.CASH_SECURED_PUT or c.roll_from is not None:
        return None
    n = claude_cut(c.contracts, review.max_contracts, review.backend)
    if n >= c.contracts:
        return None
    line = f"Claude suggests {n} of {c.contracts}"
    return f"{line}: {review.size_reason}" if review.size_reason else line


def format_claude_cut_lines(cuts: list[tuple[TradeCandidate, int, str]]) -> str:
    """The auto-queue summary's block of Claude's applied size cuts (MarkdownV2).

    *cuts* is ``(candidate as the card had it, contracts now sent, Claude's reason)``: a partial
    cut reads ``Claude cut TQQQ 65P 10 → 3: <reason>``, a cut to zero ``Claude: not sending
    TQQQ 65P (3 lots): <reason>``.
    """
    lines = ["🧠 *Claude size cuts*"]
    for c, sent, reason in cuts:
        label = f"{c.underlying} {fmt_strike(c.strike)}{c.right.value}"
        because = f": {reason}" if reason else ""
        if sent <= 0:
            lines.append(f"• {_md(f'Claude: not sending {label} ({c.contracts} lots){because}')}")
        else:
            lines.append(f"• {_md(f'Claude cut {label} {c.contracts} → {sent}{because}')}")
    return "\n".join(lines)


def format_breaker_halt(reason: str) -> str:
    """The circuit-breaker trip card (plain text). *reason* is ``evaluate_breakers``' sentence;
    a daily-loss trip names the loss by book (risk-envelope Task 6: wheel and spreads)."""
    return (
        f"🛑 Circuit breaker: execution HALTED — {reason}. New-entry scans are paused "
        "until you send /resume (profit-take and loss exits keep running; queued rolls "
        "still go through; /resume lets it run until the loss grows by another full step). "
        "The spreads book opens nothing new while halted either."
    )


def format_claude_cut_breaker_alert(zeroed: int, reviewed: int) -> str:
    """The once-a-day alert that Claude's cuts are being recorded but no longer applied."""
    return _md(
        f"🧠 Claude cut {zeroed} of today's {reviewed} auto CSPs to zero; "
        "further cuts today are recorded but not applied."
    )


def _zone_line(c: TradeCandidate) -> str | None:
    """The scale-in ladder's zone for this name, in words (None when it is not under the ladder).

    Example: ``Next lot zone $47.10–$49.20 (support $48.15, 5.0% below the last lot)``. Plain
    text: the caller escapes it.
    """
    zone = c.sizing.scale_in if c.sizing is not None else None
    if zone is None:
        return None
    gap = f"{zone.min_gap_pct:.1f}% below the last lot"
    where = f"support ${zone.support:,.2f}, {gap}" if zone.support is not None else gap
    return f"Next lot zone ${zone.zone_low:,.2f}–${zone.zone_high:,.2f} ({where})"


def _breakout_line(c: TradeCandidate) -> str | None:
    """The covered-call breakout in force on this name, in words (None when there is none).

    Example: ``Breakout Oct 14 (+6.1%, 2.3× volume, above $742.00): CC strikes at or above
    $760.00, delta ≤ 0.25, for 3 more sessions``. Plain text: the caller escapes it.
    """
    b = c.cc_breakout
    if b is None or c.strategy != Strategy.COVERED_CALL:
        return None
    where = f"above ${b.broke_level:,.2f}" if b.broke_level is not None else "at a 60-session high"
    more = f"{b.sessions_left} more session{'' if b.sessions_left == 1 else 's'}"
    return (
        f"Breakout {b.trigger_day:%b} {b.trigger_day.day} (+{b.jump_pct:.1f}%, "
        f"{b.volume_ratio:.1f}× volume, {where}): CC strikes at or above ${b.floor_strike:,.2f}, "
        f"delta ≤ {b.delta_max:.2f}, for {more}"
    )


def format_candidate(
    candidate: TradeCandidate,
    review: ClaudeReview | None,
    *,
    observe_only: bool = False,
) -> str:
    """Build the Telegram MarkdownV2 message for one trade candidate.

    ``observe_only`` (OBSERVE autonomy rung) marks the card as a proposal with no Approve/Reject
    action attached — the caller omits the inline keyboard entirely; this just makes the card
    say so, rather than looking like an ignored approval request.
    """
    strategy_label = candidate.strategy.value.replace("_", " ").title()
    right_label = "Call" if candidate.right == OptionRight.CALL else "Put"
    contract_value = candidate.premium * 100

    parts: list[str] = [
        f"*{_md(candidate.underlying)} — {_md(strategy_label)}*",
        (
            f"\\${_md(fmt_strike(candidate.strike))} {_md(right_label)}"
            f" · {_md(str(candidate.expiry))} \\({_md(str(candidate.dte))}d\\)"
        ),
        "",
        f"💰 \\${_md(f'{candidate.premium:.2f}')}/sh · \\${_md(f'{contract_value:.0f}')}/contract",
        (
            f"ROC {_md(f'{candidate.roc_pct:.2f}')}%"
            f" · Ann\\. {_md(f'{candidate.annualized_yield_pct:.1f}')}%"
        ),
    ]

    size_line = _size_line(candidate)
    if size_line is not None:
        parts.append(_md(size_line))
    zone_line = _zone_line(candidate)
    if zone_line is not None:
        parts.append(_md(zone_line))
    breakout_line = _breakout_line(candidate)
    if breakout_line is not None:
        parts.append(_md(breakout_line))

    delta_str = f"{candidate.delta:.2f}" if candidate.delta is not None else "N/A"
    iv_str = f"{candidate.iv_rank:.0f}" if candidate.iv_rank is not None else "N/A"
    vrp_str = f" · VRP {candidate.vrp:+.1f}%" if candidate.vrp is not None else ""
    iv_rv_str = f" · IV/RV {candidate.iv_rv_ratio:.2f}" if candidate.iv_rv_ratio is not None else ""
    parts.append(f"Δ {_md(delta_str)} · IV Rank {_md(iv_str)}{_md(vrp_str)}{_md(iv_rv_str)}")

    premium_read = _premium_read(candidate.iv_rank, candidate.vrp)
    if premium_read is not None:
        parts.append(premium_read)

    # Where this contract *should* sit vs where it does — the approval decision is much easier
    # when the offered strike and credit are shown against a derived target rather than alone.
    parts.extend(_ideal_lines(candidate, indent=""))

    score_line = f"Score *{_md(f'{candidate.blended_score:.1f}')}*/100"
    if candidate.rationale_tags:
        tags_str = " · ".join(_md(t) for t in candidate.rationale_tags)
        score_line += f"   _{tags_str}_"
    parts.append(score_line)

    if review is not None:
        conf_str = (
            f" · {_md(f'{review.confidence:.0%}')} confidence"
            if review.confidence is not None
            else ""
        )
        rec = review.recommendation.upper()
        parts += [
            "",
            f"*── Claude \\(Priority {_md(str(review.priority))}\\) ──*",
            f"*{_md(rec)}*{conf_str}",
            f"Why: {_md(review.why_attractive)}",
            f"Risk: {_md(review.risks)}",
            f"Tradeoff: {_md(review.tradeoffs)}",
        ]
        if review.assignment_considerations:
            parts.append(f"Assignment: {_md(review.assignment_considerations)}")
        if review.rolling_considerations:
            parts.append(f"Rolling: {_md(review.rolling_considerations)}")
        suggestion = _claude_size_suggestion(candidate, review)
        if suggestion is not None:
            parts.append(_md(suggestion))

    footer = f"\n_Sources: {_candidate_sources(candidate)}_"
    if observe_only:
        footer += "\n_📋 Proposal only \\— OBSERVE rung: no auto\\-open, no approve/reject\\._"
    text = "\n".join(parts)
    return text + footer


def _pct(frac: float | None, *, signed: bool = False) -> str | None:
    """Format a fraction as a percent string (0.032 → '3.2%'), or None if missing."""
    if frac is None:
        return None
    sign = "+" if (signed and frac >= 0) else ""
    return f"{sign}{frac * 100:.1f}%"


def _trend_note(c: BuyCandidate) -> str | None:
    """Where price sits vs its moving averages — the 'is this a healthy uptrend' read."""
    if c.price is None:
        return None
    refs: list[str] = []
    if c.sma_50 is not None:
        refs.append("above 50d" if c.price >= c.sma_50 else "below 50d")
    if c.sma_200 is not None:
        refs.append("above 200d" if c.price >= c.sma_200 else "below 200d")
    return ", ".join(refs) if refs else None


_SECTOR_ICON: dict[str, str] = {
    "index": "📈",
    "tech": "💻",
    "semis": "🔬",
    "financials": "🏦",
    "healthcare": "🏥",
    "consumer": "🛒",
    "energy": "⚡",
    "utilities": "🔌",
    "industrials": "🏭",
    "bonds": "📊",
    "commodities": "🏅",
    "biotech": "🧬",
    "crypto": "₿",
}

_SECTOR_LABEL: dict[str, str] = {
    "index": "Indexes & ETFs",
    "tech": "Tech",
    "semis": "Semiconductors",
    "financials": "Financials",
    "healthcare": "Healthcare",
    "consumer": "Consumer",
    "energy": "Energy",
    "utilities": "Utilities",
    "industrials": "Industrials",
    "bonds": "Bonds",
    "commodities": "Commodities",
    "biotech": "Biotech",
    "crypto": "Crypto",
}

# Preferred display order for sectors.
_SECTOR_ORDER = [
    "index",
    "tech",
    "semis",
    "financials",
    "healthcare",
    "consumer",
    "energy",
    "utilities",
    "industrials",
    "bonds",
    "commodities",
    "biotech",
    "crypto",
]


def _build_candidate_card(c: BuyCandidate) -> list[str]:
    """Return MarkdownV2 lines for a single BuyCandidate card (no trailing blank line)."""
    card: list[str] = []

    # Price + premium richness.
    if c.price is not None:
        price_line = f"💵 \\${_md(f'{c.price:,.2f}')}"
        if c.iv_rank is not None:
            price_line += f" · IV Rank *{_md(f'{c.iv_rank:.0f}')}*"
        card.append(f"• {price_line}")

    if c.current_iv is not None and c.hv_30 is not None:
        vrp_pts = f" \\(VRP {_md(f'{c.vrp:+.1f}')}pts\\)" if c.vrp is not None else ""
        card.append(f"• IV {_md(f'{c.current_iv:.1f}')}% vs HV {_md(f'{c.hv_30:.1f}')}%{vrp_pts}")
    elif c.current_iv is not None:
        card.append(f"• IV {_md(f'{c.current_iv:.1f}')}%")

    # Trend context.
    b: list[str] = []
    if c.technical_regime:
        # technical_regime may be a Regime enum or a plain string (legacy).
        regime_str = (
            c.technical_regime.value
            if isinstance(c.technical_regime, Regime)
            else c.technical_regime
        )
        b.append(_md(regime_str))
    trend = _trend_note(c)
    if trend:
        b.append(_md(trend))
    if c.rsi_14 is not None:
        b.append(f"RSI {_md(f'{c.rsi_14:.0f}')}")
    if b:
        card.append("• Trend: " + " · ".join(b))

    # Income/timing context.
    cc: list[str] = []
    ccy = _pct(c.est_monthly_cc_yield)
    if ccy:
        cc.append(f"est\\. CC \\~{_md(ccy)}/mo")
    if c.next_earnings is not None:
        days = (c.next_earnings - today_et()).days
        warn = " ⚠️" if 0 <= days <= 14 else ""
        cc.append(f"earnings {_md(str(days))}d{warn}")
    dy = _pct(c.dividend_yield)
    if dy and c.dividend_yield:
        cc.append(f"div {_md(dy)}")
    if cc:
        card.append("• " + " · ".join(cc))

    # Quality + rationale.
    quality = "✓" if c.quality_flag else ("✗" if c.quality_flag is False else "?")
    card.append(f"• Quality: {quality}")
    if c.rationale:
        card.append(f"_{_md(c.rationale)}_")

    return card


def format_buy_list(candidates: list[BuyCandidate]) -> str:
    """Build the Telegram MarkdownV2 message for the buy-to-own screen.

    Candidates are grouped by sector (up to 10 total), shown in a fixed display order;
    sectors not in the order map appear last, alphabetically.
    """
    if not candidates:
        return ""

    # Group by sector, preserving score-desc order within each sector.
    by_sector: dict[str, list[BuyCandidate]] = defaultdict(list)
    for c in candidates:
        by_sector[c.sector or "other"].append(c)

    # Sort sectors: known order first, then unknown alphabetically.
    known = [s for s in _SECTOR_ORDER if s in by_sector]
    unknown = sorted(s for s in by_sector if s not in _SECTOR_ORDER)
    sector_order = known + unknown

    # Header.
    sector_summary = " · ".join(
        f"{_SECTOR_ICON.get(s, '📌')} {_md(_SECTOR_LABEL.get(s, s))} \\({len(by_sector[s])}\\)"
        for s in sector_order
    )
    lines: list[str] = [
        "🟢 *Buy\\-to\\-Own Candidates*",
        "_Stocks worth owning to sell covered calls against_",
        sector_summary,
        "",
    ]

    rank = 0
    for sector in sector_order:
        sector_candidates = by_sector[sector]
        icon = _SECTOR_ICON.get(sector, "📌")
        label = _SECTOR_LABEL.get(sector, sector)
        count = len(sector_candidates)
        noun = "name" if count == 1 else "names"

        lines.append(f"{icon} *{_md(label)}* \\({count} {noun}\\)")

        for c in sector_candidates:
            rank += 1
            lines.append(f"*{rank}\\. __{_md(c.symbol)}__* — Score *{_md(f'{c.score:.0f}')}/100*")
            lines.extend(_build_candidate_card(c))
            lines.append("")

    text = "\n".join(lines).rstrip()
    return (
        text
        + "\n_Sources: yfinance \\(prices · IV · technicals · fundamentals\\) · IBKR \\(IV rank history\\)_"
    )


def _strat_abbr(strategy_value: str) -> str:
    return {"covered_call": "CC", "cash_secured_put": "CSP"}.get(strategy_value, strategy_value)


def format_unchanged_cards_digest(items: list[tuple[TradeCandidate, str]]) -> str:
    """Compact MarkdownV2 digest replacing full cards for candidates unchanged since a prior,
    still-pending cycle (S6). *items* is a list of (candidate, since-HH:MM) — the existing
    pending approval (with its buttons) is still actionable, so we only nudge, not re-spam.
    """
    if not items:
        return ""
    lines = [f"⏳ *{len(items)} unchanged* — still pending your approval:"]
    for c, since in items:
        label = (
            f"{c.underlying} {_strat_abbr(c.strategy.value)} "
            f"${c.strike:g} {c.expiry.strftime('%b%d')}"
        )
        lines.append(f"• {_md(label)} — _since {_md(since)}_")
    return "\n".join(lines)


def format_screen_unchanged(
    icon: str, label: str, count: int, since: str, noun: str = "name"
) -> str:
    """One-line MarkdownV2 digest for a screen (buy list / CC / CSP candidates) unchanged since
    a prior cycle — replaces the per-screen full send when nothing material has changed."""
    plural = "" if count == 1 else "s"
    return (
        f"{icon} *{_md(label)}* — {count} {noun}{plural} unchanged since {_md(since)} "
        f"\\(no new screens\\)"
    )


def _position_pnl_pct(p: PositionSnapshot) -> str:
    """Per-position unrealized P&L % (market value vs. cost basis): ``unrealized_pnl /
    abs(avg_cost * position * multiplier)``, multiplier=100 for options, 1 for stock. Returns
    'N/A' if the cost basis is zero (e.g. avg_cost or position is 0)."""
    multiplier = 100 if p.sec_type == "OPT" else 1
    denom = abs(p.avg_cost * p.position * multiplier)
    if denom == 0:
        return "N/A"
    pct = (p.unrealized_pnl or 0.0) / denom * 100
    return f"{_md(f'{pct:+.1f}')}%"


def _format_option_snapshot_line(o: PositionSnapshot, *, show_symbol: bool) -> str:
    """One line for a short option position in the account snapshot — strike, right, expiry,
    DTE, and P&L $/%. Nested under a stock (show_symbol=False) it's prefixed with `└ `;
    standalone (a CSP, show_symbol=True) it leads with the underlying symbol."""
    right_lbl = "C" if o.right == OptionRight.CALL else "P"
    strike_s = f"\\${_md(fmt_strike(o.strike))}" if o.strike else ""
    exp_s = _md(str(o.expiry)) if o.expiry else ""
    dte = (o.expiry - today_et()).days if o.expiry else None
    dte_s = f" \\({_md(str(dte))}d\\)" if dte is not None else ""
    pnl_s = f" · {_md(_pnl(o.unrealized_pnl or 0.0))} \\({_position_pnl_pct(o)}\\)"
    body = f"{strike_s}{_md(right_lbl)} {exp_s}{dte_s}{pnl_s}"
    if show_symbol:
        sym = _md(o.underlying or o.symbol.split()[0])
        return f"  {sym} {body}"
    return f"  └ {body}"


def format_account_snapshot(
    account: AccountSnapshot, positions: list[PositionSnapshot], updated_at: str
) -> str:
    """Account snapshot for the dedicated Telegram thread: net liq + total unrealized P&L,
    stock holdings (each with any covered calls sold against it nested below), and standalone
    cash-secured puts — each position annotated with its unrealized P&L % (see
    `_position_pnl_pct`). Sent once at 09:00 ET pre-open, then edited in place every cycle with
    an updated `(last updated HH:MM)` footer.
    """
    parts: list[str] = ["📊 *Account Snapshot*", ""]

    total_pnl = sum(p.unrealized_pnl or 0.0 for p in positions)
    total_cost = sum(
        abs(p.avg_cost * p.position * (100 if p.sec_type == "OPT" else 1)) for p in positions
    )
    line = f"💼 Net Liq \\${_md(f'{account.net_liquidation:,.0f}')} · {_md(_pnl(total_pnl))}"
    if total_cost > 0:
        total_pct = total_pnl / total_cost * 100
        line += f" \\({_md(f'{total_pct:+.1f}')}%\\)"
    else:
        line += " \\(N/A\\)"
    parts.append(line)

    stocks = [p for p in positions if p.sec_type == "STK" and p.position > 0]
    shorts = [p for p in positions if p.sec_type == "OPT" and p.position < 0]
    calls = [o for o in shorts if o.right == OptionRight.CALL]
    puts = [o for o in shorts if o.right == OptionRight.PUT]

    if stocks:
        parts += ["", f"*{_md('Stocks')}*"]
        for s in sorted(stocks, key=lambda x: x.symbol):
            mv_s = f" · MV \\${_md(f'{s.market_value:,.0f}')}" if s.market_value else ""
            pnl_s = f" · {_md(_pnl(s.unrealized_pnl or 0.0))} \\({_position_pnl_pct(s)}\\)"
            parts.append(f"{_md(s.symbol)}: {_md(f'{s.position:.0f}')} shares{mv_s}{pnl_s}")
            for c in sorted(calls, key=lambda x: x.expiry or date.max):
                if c.underlying == s.symbol:
                    parts.append(_format_option_snapshot_line(c, show_symbol=False))

    if puts:
        parts += ["", f"*{_md('Cash-Secured Puts')}*"]
        for p in sorted(puts, key=lambda x: (x.expiry or date.max, x.underlying or x.symbol)):
            parts.append(_format_option_snapshot_line(p, show_symbol=True))

    text = "\n".join(parts)
    return text + f"\n_Source: IBKR · last updated {_md(updated_at)}_"


def format_market_holiday(name: str, next_open_date: date) -> str:
    """MarkdownV2 notification sent at 9:30 ET on NYSE full-day holidays."""
    next_str = next_open_date.strftime("%a %d %b")
    return (
        f"🔴 *Market Holiday — {_md(name)}*\n"
        f"_US markets closed today\\. No scans will run\\._\n"
        f"_Next session: {_md(next_str)}_"
    )


def format_data_provenance(
    *,
    total_symbols: int,
    chain_ibkr: int,
    chain_failed: int,
    chain_skipped: int,
    spot_ibkr: int,
    spot_yfinance: int,
    spot_unavailable: int,
    greeks_ibkr: int,
    greeks_yfinance: int,
    vix: float | None,
) -> str:
    """End-of-scan summary of where each piece of data actually came from this cycle.

    Sent after the candidate/buy-list messages on a full sweep (manual /scan)
    so an operator can see at a glance which sources were live vs. fell back this run.
    """
    lines = ["📊 *Data sources this scan*", ""]

    chain_bits = [f"{chain_ibkr}/{total_symbols} from IBKR"]
    if chain_failed:
        chain_bits.append(f"{chain_failed} failed/timed out")
    if chain_skipped:
        chain_bits.append(f"{chain_skipped} skipped (immaterial)")
    lines.append(_md(f"Option chains: {', '.join(chain_bits)}"))

    spot_bits = []
    if spot_ibkr:
        spot_bits.append(f"{spot_ibkr} from IBKR chain")
    if spot_yfinance:
        spot_bits.append(f"{spot_yfinance} from yfinance")
    if spot_unavailable:
        spot_bits.append(f"{spot_unavailable} unavailable")
    lines.append(_md(f"Spot prices: {', '.join(spot_bits) if spot_bits else 'none'}"))

    if vix is not None:
        lines.append(_md(f"VIX: {vix:.1f} (yfinance)"))
    else:
        lines.append(_md("VIX: unavailable (yfinance)"))

    if greeks_ibkr or greeks_yfinance:
        greeks_total = greeks_ibkr + greeks_yfinance
        lines.append(
            _md(
                f"Option Greeks: {greeks_ibkr}/{greeks_total} from IBKR, "
                f"{greeks_yfinance} via yfinance Black-Scholes fallback"
            )
        )

    return "\n".join(lines)


# Human-readable labels for the raw risk-gate / filter reason codes surfaced when a
# single-ticker /scan turns up no qualifying option. Codes not listed fall back to a
# de-snake-cased version of the code itself.
#
# Deliberately duplicated in ``src.api.routers.options._REASON_LABELS`` — this module is
# Telegram-coupled (MarkdownV2 escaping, chat-length constraints) and the web layer must not
# import it. ``tests/test_reason_label_parity.py`` fails the build if the two diverge: add a
# code to one, add it to the other, with the identical phrase.
_REJECT_REASON_LABELS: dict[str, str] = {
    "iv_rank_below_minimum": "IV rank too low (poor premium)",
    "iv_rv_below_minimum": "IV/RV ratio too low (premium not rich vs realized)",
    "delta_out_of_range": "delta outside target band",
    "delta_missing": "no delta available (illiquid / no Greeks)",
    "delta_sign_mismatch": "delta sign wrong for strategy",
    "dte_out_of_range": "no expiries in the target DTE window",
    "roc_below_minimum": "return-on-capital below floor",
    "yield_below_minimum": "annualized yield below floor",
    "premium_below_fair_value": "credit is below fair value for the risk (no variance premium)",
    "premium_trial_limit": "the premium trial's room is used up",
    "vrp_lane_limit": "the robust-RV premium lane's room is used up",
    "earnings_blackout": "earnings inside the window",
    "no_contracts": "no contracts at the target strike",
    "negative_bid_sentinel": "no real bid (stale / illiquid quote)",
    "buying_power_buffer": "not enough buying-power headroom",
    "concentration_limit": "per-ticker concentration cap hit",
    "large_position_slot_full": "no large-position slot is free",
    "sector_limit": "per-sector concentration cap hit",
    "csp_allocation_limit": "total CSP allocation cap hit",
    "margin_limit": "margin limit hit",
    "contracts_exceeds_max": "size exceeds max contracts",
    "score_below_minimum": "blended score below quality floor",
    # Generator-stage codes (strategies/_evaluation.py). These fire before the risk gate and
    # are numerically the most common reason a scan surfaces nothing.
    "no_two_sided_market": "no live bid/ask (can't price it)",
    # Legacy: collapsed all liquidity-gate failures into one code. Superseded by the seven
    # illiquid_* codes below (Task 7); kept only to humanize pre-existing risk_verdicts rows.
    "illiquid": "fails liquidity gates (spread / OI / volume)",
    "illiquid_no_quote": "liquidity: no usable bid/ask to measure spread",
    "illiquid_zero_bid": "liquidity: zero bid (no buyer at any price)",
    "illiquid_spread_wide": "liquidity: bid/ask spread wider than limit",
    "illiquid_oi_missing": "liquidity: open interest not reported",
    "illiquid_oi_low": "liquidity: open interest below minimum",
    "illiquid_volume_missing": "liquidity: day volume not reported",
    "illiquid_volume_low": "liquidity: day volume below minimum",
    "strike_below_basis": "strike below cost basis (would lock in a loss)",
    "insufficient_cash": "not enough cash to secure one contract",
    "no_headroom": "no room under the concentration or budget caps",
    # Market-regime codes (engine/regime_limits.py): the regime, not the book, set the limit.
    "regime_budget": "the market regime has shrunk the CSP budget",
    "regime_ceiling": "over the market regime's size limit",
    "leveraged_ceiling": "over the size limit for a leveraged ETF",
    "sleeve_window": "outside the leveraged sleeve's expiry, delta or IV-rank window",
    "sleeve_pace": "the leveraged sleeve's pace: a lot was opened lately or two are open",
    "sleeve_cap": "the leveraged sleeve's share of the account is used up",
    "tech_linked_cap": "tech-linked exposure would pass its cap",
    "stacking_block": "this name already has an in-the-money short or too many fills today",
    "stacking_halve": "this name already has a short near the same expiry: half size only",
    "stacking_underwater_block": (
        "the account already holds this name across its books, more than 2 ATR under its basis"
    ),
    "stacking_underwater_halve": (
        "the account already holds this name across its books, more than 2 ATR under its basis: "
        "half size only"
    ),
    "regime_daily_limit": "the market regime's new-CSP limit for today is used up",
    "escalation_csp_stop": (
        "a 15% drawdown on the slow window: no new put until S10 is back under L(t)"
    ),
    # Scale-in ladder codes (engine/regime_limits.py): the next lot waits for a lower price.
    "scale_in_zone_not_reached": "the price has not reached the next lower entry zone",
    "loss_exit_cooldown": "a loss exit on this name earlier today",
    "bottoming_delta_too_high": "a bottoming-signal lot must be a lower-delta strike",
    "bottoming_lot_recent": "a bottoming-signal lot was already opened on this name lately",
    # Covered-call breakout codes (engine/regime_limits.py cc_timing_reasons): push the call out.
    "cc_breakout_strike_floor": "below the strike floor after a breakout",
    "cc_breakout_delta": "too close to the money after a breakout",
    # Dedupe / slate-capacity drops — the trade itself was fine, there wasn't room for it.
    "dedupe_pre_gate": "a better strike on this name already claimed the shared risk budget",
    "dedupe_not_surfaced": "a better strike on this name won the slot",
    "top_n_not_surfaced": "max new positions per run already full",
    # Order-send-time codes (risk_engine.validate_live_quote) — the second Rules Engine
    # pass against a fresh quote, distinct from the decision-time codes above.
    "live_no_mid": "no live two-sided market at order time (missing bid/ask)",
    "live_greeks_required": "IBKR-sourced greeks were required at order time and unavailable",
    "live_spread_wide": "the bid-ask spread widened past the send-time cap between approval and order time",
    "live_delta_out_of_range": "delta drifted outside target band between approval and order time",
    "live_premium_collapse": "live mid collapsed well below the approved premium (price moved against the trade)",
    # Value book codes (Part 5/6): the wheel and the value book share one account and one book of
    # shares; a capital-release close is a wheel put bought back to fund a value buy.
    "reserved_for_spreads_book": "this underlying belongs to the spreads book",
    "book_attribution_mismatch": "the value book's share count for this name is under review",
    "value_book_unreadable": "the value book could not be read, so new puts wait",
    "gross_notional_cap": "would pass the account's gross exposure cap (both books)",
    "combined_name_cap": "this name across the wheel and the value book would pass its cap",
    # Risk envelope codes (risk-envelope Tasks 18-19): the shock budget S10 and U_ew, gross of
    # every long option, tested on every opening put at decision and send time.
    "shock_budget": "would push the loss at SPY -10% (S10) over today's envelope limit",
    "gross_budget": "would push exposure-weighted gross (U_ew) over today's envelope limit",
    "t20_budget": "would push the loss in a 20% tech drop (T20) over today's envelope limit",
    "s20_budget": "would push the loss at SPY -20% (S20) over its 25% limit",
    "envelope_unmeasured": "the risk envelope could not be measured (no live IV), so new puts wait",
    # Run 2 foundations Task 21: the operator's /buy and /sell (the discretionary path).
    "discretionary_over_budget": "over the 5-point discretionary budget: a typed reason sends it",
    "discretionary_unmeasured": "the budget could not be measured (the share-origin book is unreadable)",
    "stock_sell_not_wheel_shares": "more shares than the wheel owns (never a value or LES share)",
    "stock_sell_uncovers_call": "would leave a short call uncovered",
    "stock_book_unknown": "the name's share book could not be read",
    "stock_no_quote": "no fresh two-sided quote",
    "halted": "execution is halted (the kill switch), so no shares are bought",
    "above_value_ceiling": "strike above the value book's price worth paying",
    "release_not_paper": "closing a put to fund a value buy is paper only",
    "release_not_csp": "only a cash-secured put can be closed to free cash",
    "release_no_quote": "no live quote to price a close that frees cash",
    "release_spread_too_wide": "bid/ask too wide to close this put for cash",
    "release_at_loss": "closing this put to free cash would lose money",
    "release_daily_cap": "today's limit on puts closed to free cash is used up",
    "release_daily_notional": "today's limit on cash freed by closing puts is used up",
}


def _humanize_reject_reason(code: str) -> str:
    """Map a raw gate/filter reason code to a readable phrase (best-effort)."""
    return _REJECT_REASON_LABELS.get(code, code.replace("_", " "))


def _vix_regime(vix: float) -> str:
    """Short plain-English read of the VIX level for the ticker card.

    Deliberately terser than ``analytics.market_conditions.vix_regime`` (which the prompt
    uses) because Telegram cards are length-constrained, but the 15/20/30 thresholds are the
    same — retune both together.
    """
    if vix < 15:
        return "calm — premiums thin"
    if vix < 20:
        return "normal"
    if vix < 30:
        return "elevated — richer premium, wider moves"
    return "stressed — rich premium, high tail risk"


def _market_sector_lines(mc: MarketConditions | None, sc: SectorContext | None) -> list[str]:
    """Deterministic '🌐 Market & Sector' block: VIX regime + sector/market returns + rel-strength.

    Returns [] when neither a VIX level nor any sector datum is available, so the section is
    simply omitted rather than rendered empty."""
    body: list[str] = []
    if mc is not None and mc.vix is not None:
        term = ""
        if mc.vix_term_ratio is not None:
            shape = "backwardation" if mc.vix_term_ratio > 1 else "contango"
            term = f" · VIX/VIX3M {_md(f'{mc.vix_term_ratio:.2f}')} \\({_md(shape)}\\)"
        body.append(f"• VIX {_md(f'{mc.vix:.1f}')} — {_md(_vix_regime(mc.vix))}{term}")
    if mc is not None and mc.ten_year_yield is not None:
        move = ""
        if mc.ten_year_change_5d_bp is not None:
            move = f" \\({_md(f'{mc.ten_year_change_5d_bp:+.0f}')}bp 5d\\)"
        tape = ""
        if mc.spy_ret_5d_pct is not None:
            tape = f" · SPY {_md(f'{mc.spy_ret_5d_pct:+.1f}')}% 5d"
        body.append(f"• 10y {_md(f'{mc.ten_year_yield:.2f}')}%{move}{tape}")
    if mc is not None and mc.macro_headline_score is not None and mc.macro_headline_count > 0:
        body.append(
            f"• Macro headlines {_md(f'{mc.macro_headline_score:.0f}')}/100"
            f" \\({_md(str(mc.macro_headline_count))} hdl\\)"
        )
    if sc is not None:
        if sc.sector:
            label = sc.sector + (f" / {sc.industry}" if sc.industry else "")
            etf = f" \\({_md(sc.sector_etf)}\\)" if sc.sector_etf else ""
            sect_ret = (
                f" {_md(f'{sc.sector_ret_1mo_pct:+.1f}')}% 1mo"
                if sc.sector_ret_1mo_pct is not None
                else ""
            )
            body.append(f"• {_md(label)}{etf}{sect_ret}")
        if sc.spy_ret_1mo_pct is not None:
            body.append(f"• SPY {_md(f'{sc.spy_ret_1mo_pct:+.1f}')}% 1mo \\(broad market\\)")
        if sc.symbol_ret_1mo_pct is not None:
            rel = ""
            if sc.rel_strength_1mo_pct is not None:
                word = "outperforming" if sc.rel_strength_1mo_pct >= 0 else "underperforming"
                rel = f" · {_md(f'{sc.rel_strength_1mo_pct:+.1f}')}% vs sector \\({word}\\)"
            body.append(f"• {_md(sc.symbol)} {_md(f'{sc.symbol_ret_1mo_pct:+.1f}')}% 1mo{rel}")
    if not body:
        return []
    return ["🌐 *Market & Sector*", *body]


def _ticker_review_lines(review: ClaudeReview) -> list[str]:
    """Indented MarkdownV2 lines rendering Claude/Ollama's verdict for a ticker-scan card."""
    conf = (
        f" · {_md(f'{review.confidence:.0%}')} confidence" if review.confidence is not None else ""
    )
    lines = [f"  🤖 *{_md(review.recommendation.upper())}*{conf}"]
    if review.why_attractive:
        lines.append(f"  _{_md(review.why_attractive)}_")
    if review.risks:
        lines.append(f"  ⚠️ {_md(review.risks)}")
    # Assignment is the decision that matters most on a single-name CC/CSP card, so surface the
    # model's read on it here (the full-scan candidate card omits it for brevity).
    if review.assignment_considerations:
        lines.append(f"  📌 {_md(review.assignment_considerations)}")
    return lines


def _reject_reason_line(reasons: list[str] | None) -> str | None:
    """A '_Rejected: …_' line summarizing the top distinct gate reasons, or None."""
    if not reasons:
        return None
    seen: list[str] = []
    for r in reasons:
        label = _humanize_reject_reason(r)
        if label not in seen:
            seen.append(label)
    return "  _Rejected: " + _md(" · ".join(seen[:3])) + "_"


def _near_miss_lines(cand: TradeCandidate, reasons: list[str] | None) -> list[str]:
    """Render the best non-qualifying contract (a 'near miss') so an empty strategy still
    shows the closest strike and exactly what it failed on, rather than going silent."""
    right_lbl = "C" if cand.right == OptionRight.CALL else "P"
    exp_str = cand.expiry.strftime("%b%d")
    lines = [
        "_Closest contract \\(did not qualify\\):_",
        (
            f"  \\${_md(fmt_strike(cand.strike))}{_md(right_lbl)} · {_md(exp_str)}"
            f" \\({_md(str(cand.dte))}d\\)"
        ),
        (
            f"  \\${_md(f'{cand.premium:.2f}')}/sh"
            f" · ROC {_md(f'{cand.roc_pct:.1f}')}%"
            f" · Score {_md(f'{cand.blended_score:.0f}')}/100 ✗"
        ),
    ]
    reject_line = _reject_reason_line(reasons)
    if reject_line is not None:
        lines.append(reject_line)
    lines.extend(_ideal_lines(cand))
    return lines


def _hypothetical_zone_lines(zone: IdealZone) -> list[str]:
    """Fair-value numbers for a zone with no live contract behind it — informational only.

    Unlike `_ideal_lines`, there is no strike or premium on offer to compare against (the
    symbol never reached a single quote), so this renders the zone's own numbers plus a label
    making clear it isn't a recommendation. Returns [] when the zone carried no data — a
    degenerate ``IdealZone`` (e.g. missing spot/vol) should fall back silently, same as
    `_ideal_lines`.
    """
    lines: list[str] = []
    if zone.strike_lo is not None and zone.strike_hi is not None:
        lines.append(
            f"  🎯 Ideal strike \\${_md(f'{zone.strike_lo:.2f}')}"
            f"–\\${_md(f'{zone.strike_hi:.2f}')} at \\~{_md(str(zone.dte))}d"
        )
    if zone.min_credit is not None:
        at = f" at \\${_md(f'{zone.strike_anchor:.2f}')} strike" if zone.strike_anchor else ""
        lines.append(f"  💰 Fair credit ≥ \\${_md(f'{zone.min_credit:.2f}')}/sh{at}")
    if zone.strike_anchors:
        lines.append(f"  _{_md(' · '.join(zone.strike_anchors[:3]))}_")
    if not lines:
        return []
    return ["  _Informational fair value — not a recommendation:_", *lines]


def _ideal_lines(cand: TradeCandidate, *, indent: str = "  ") -> list[str]:
    """Render the deterministic ideal zone beside the strike actually on offer.

    The point of the block is the *comparison*: a strike is only meaningful next to where the
    technicals and IV say it ought to be, and a premium only next to what the contract is
    worth. Returns [] when no zone was derivable, so the card degrades to what it showed
    before rather than printing empty scaffolding."""
    zone = cand.ideal
    if zone is None:
        return []
    lines: list[str] = []
    if zone.strike_lo is not None and zone.strike_hi is not None:
        verdict = "✓ in zone" if zone.strike_lo <= cand.strike <= zone.strike_hi else "outside"
        lines.append(
            f"{indent}🎯 Ideal strike \\${_md(f'{zone.strike_lo:.2f}')}"
            f"–\\${_md(f'{zone.strike_hi:.2f}')} · {_md(verdict)}"
        )
    if zone.min_credit is not None:
        short = cand.premium < zone.min_credit
        mark = "below fair value" if short else "clears fair value"
        lines.append(
            f"{indent}💰 Ideal credit ≥ \\${_md(f'{zone.min_credit:.2f}')}/sh"
            f" · now \\${_md(f'{cand.premium:.2f}')} \\({_md(mark)}\\)"
        )
    if zone.strike_anchors:
        lines.append(f"{indent}_{_md(' · '.join(zone.strike_anchors[:3]))}_")
    if zone.action_note:
        lines.append(f"{indent}📍 {_md(zone.action_note)}")
    return lines


def _alternative_strike_lines(candidates: list[TradeCandidate], *, max_rows: int = 2) -> list[str]:
    """Compact rows for the *other* strikes that also qualified.

    The card leads with the single best contract per strategy; without this the runners-up —
    the ones a trader would actually weigh against it — are invisible. Only qualifying
    contracts appear here; rejected ones go in the "Other contracts considered" block with
    their reasons.
    """
    extras = candidates[1 : 1 + max_rows]
    if not extras:
        return []
    lines = ["  _Also qualifying:_"]
    for c in extras:
        right = "C" if c.right == OptionRight.CALL else "P"
        delta = f" · Δ{_md(f'{c.delta:.2f}')}" if c.delta is not None else ""
        lines.append(
            f"  · \\${_md(f'{c.strike:.2f}')}{_md(right)}"
            f" \\${_md(f'{c.premium:.2f}')}/sh"
            f" · ROC {_md(f'{c.roc_pct:.1f}')}%{delta}"
        )
    remaining = len(candidates) - 1 - len(extras)
    if remaining > 0:
        lines.append(f"  _…and {_md(str(remaining))} more qualifying_")
    return lines


def _assessed_row(item: AssessedContract) -> list[str]:
    """Two-to-three MarkdownV2 lines describing one assessed-but-not-approved contract."""
    cand = item.candidate
    right = "C" if cand.right == OptionRight.CALL else "P"
    exp = cand.expiry.strftime("%b%d")
    delta = f" · Δ{_md(f'{cand.delta:.2f}')}" if cand.delta is not None else ""
    lines = [
        (
            f"✗ {_md(cand.underlying)} \\${_md(f'{cand.strike:.2f}')}{_md(right)}"
            f" · {_md(exp)} \\({_md(str(cand.dte))}d\\)"
            f" · \\${_md(f'{cand.premium:.2f}')}/sh{delta}"
        )
    ]
    zone = cand.ideal
    if zone is not None and zone.strike_lo is not None and zone.strike_hi is not None:
        credit = f" · ≥\\${_md(f'{zone.min_credit:.2f}')}" if zone.min_credit is not None else ""
        lines.append(
            f"   ideal \\${_md(f'{zone.strike_lo:.2f}')}–\\${_md(f'{zone.strike_hi:.2f}')}{credit}"
        )
    reasons: list[str] = []
    for r in item.reasons:
        label = _humanize_reject_reason(r)
        if label not in reasons:
            reasons.append(label)
    if reasons:
        lines.append(f"   _{_md(' · '.join(reasons[:3]))}_")
    # A CSP blocked purely on affordability has another route to the same exposure:
    # buy the shares at the level the analytics already computed. Turning the rejection
    # into an alternative is also the on-ramp to the buy-to-own screen.
    cash_blocked = {"insufficient_cash", "no_headroom", "buying_power_buffer"}
    if set(item.reasons) & cash_blocked and item.candidate.ideal is not None:
        buy_below = item.candidate.ideal.buy_below
        if buy_below:
            lines.append(f"    ↳ share entry level {_md(f'${buy_below:.2f}')}")
    return lines


def format_assessed_contracts(
    assessed: list[AssessedContract],
    *,
    strategy: str | None = None,
    max_rows: int = 8,
    title: str = "Assessed — not approved",
) -> str:
    """Render the contracts a scan looked at and set aside, with the reason for each.

    Every scan prices contracts; before this block, the ones that didn't clear were dropped
    with nothing but a log counter, so a quiet screen was indistinguishable from a broken one.
    *assessed* is expected pre-ranked closest-to-approved first (see
    ``orchestrator.scan._rank_assessed``). Returns "" when there is nothing to report."""
    rows = [
        a
        for a in assessed
        if not a.passed and (strategy is None or a.candidate.strategy.value == strategy)
    ]
    if not rows:
        return ""
    lines = [f"🔎 *{_md(title)}*"]
    for item in rows[:max_rows]:
        lines.extend(_assessed_row(item))
    if len(rows) > max_rows:
        lines.append(f"_…and {_md(str(len(rows) - max_rows))} more assessed_")
    return "\n".join(lines)


def _premium_read(iv_rank: float | None, vrp: float | None) -> str | None:
    """One-line plain-English read of the premium-*selling* environment from IV rank + VRP.

    Turns the raw header numbers into a decision: low IV rank / negative VRP means options are
    cheap relative to realized vol (a poor environment for selling premium). Returns a
    MarkdownV2-ready ``💡 _…_`` line, or None when neither input is available. Shared by the
    single-ticker card and the CC/CSP candidate cards (so the 15-min loop shows it too)."""
    bits: list[str] = []
    if iv_rank is not None:
        if iv_rank < 30:
            bits.append("IV rank low — poor premium")
        elif iv_rank < 60:
            bits.append("IV rank moderate")
        else:
            bits.append("IV rank elevated — rich premium")
    if vrp is not None:
        if vrp < 0:
            bits.append("VRP negative — options cheap vs realized")
        else:
            bits.append("VRP positive — premium above realized")
    if not bits:
        return None
    return "💡 _" + _md(" · ".join(bits)) + "_"


def format_near_miss_line(cand: TradeCandidate, reasons: list[str] | None = None) -> str:
    """Plain-text (NOT MarkdownV2) one-liner naming the best contract that *failed* the gate.

    Used by the full-scan empty-screen diagnostic (appended via ``_append_status``, which sends
    plain text), so even a cycle where nothing qualified shows the closest trade and why it was
    rejected — the multi-symbol analogue of the single-ticker near-miss block."""
    right = "C" if cand.right == OptionRight.CALL else "P"
    exp = cand.expiry.strftime("%b%d")
    line = (
        f"↳ closest: {cand.underlying} ${fmt_strike(cand.strike)}{right} {exp} ({cand.dte}d)"
        f" ${cand.premium:.2f}/sh · ROC {cand.roc_pct:.1f}% · score {cand.blended_score:.0f}"
    )
    if reasons:
        seen: list[str] = []
        for r in reasons:
            label = _humanize_reject_reason(r)
            if label not in seen:
                seen.append(label)
        line += " — " + " · ".join(seen[:2])
    return line


def _ticker_sources(
    *, quotes_available: bool, tech_stats: TechnicalStats, greeks_fallback: bool, has_review: bool
) -> str:
    """Honest data-source footer for a single-ticker scan: reflects which spot/Greeks source
    actually produced this card's numbers rather than a hardcoded list."""
    parts: list[str] = []
    if quotes_available:
        parts.append("IBKR option chain")
    if tech_stats.price_source == "ibkr":
        parts.append("IBKR spot (parity)")
    else:
        parts.append("yfinance spot")
    if greeks_fallback:
        parts.append("yfinance Greeks (fallback)")
    parts.append("yfinance (IV · technicals · fundamentals)")
    if has_review:
        parts.append("Claude/Ollama review")
    return " · ".join(parts)


def format_ticker_scan_result(
    *,
    ticker: str,
    iv_stats: IVStats,
    tech_stats: TechnicalStats,
    fund_stats: FundamentalStats,
    cc_candidates: list[TradeCandidate],
    csp_candidates: list[TradeCandidate],
    buy_candidate: BuyCandidate | None,
    is_held: bool,
    quotes_available: bool = True,
    reviews: list[ClaudeReview] | None = None,
    cc_reject_reasons: list[str] | None = None,
    csp_reject_reasons: list[str] | None = None,
    cc_near_miss: TradeCandidate | None = None,
    csp_near_miss: TradeCandidate | None = None,
    csp_skip_reason: str | None = None,
    cc_hypothetical: IdealZone | None = None,
    csp_hypothetical: IdealZone | None = None,
    greeks_fallback: bool = False,
    market_conditions: MarketConditions | None = None,
    sector_context: SectorContext | None = None,
    assessed: list[AssessedContract] | None = None,
) -> str:
    """Compact Telegram MarkdownV2 summary for a single-ticker /scan TICKER result.

    Sections:
      - Header: price, IV rank, VRP + a plain-English premium-environment read
      - Technicals: trend (vs SMAs), RSI, earnings days
      - Market & Sector: VIX regime + sector/market returns + relative strength (deterministic)
      - Read: the LLM's plain-English synthesis of what the metrics mean + sentiment (if present)
      - Covered Call: best candidate + ideal zone + Claude/Ollama verdict (or near-miss + reason)
      - Cash-Secured Put: same
      - Other contracts considered: the runners-up and why each was set aside
      - Levels: the underlying prices at which to write / acquire shares
      - Buy-to-Own: score + rationale (omitted if not applicable)
      - Sources footer (honest: reflects the actual spot/Greeks source)

    Args (added for the holistic deep-dive):
        market_conditions: macro snapshot (VIX) — rendered as a plain-English vol-regime line.
        sector_context: how the name's sector and the broad market are trading; rendered as a
            deterministic backdrop line. Both fail-soft — omitted when unavailable.

    Args:
        reviews: optional Claude/Ollama reviews keyed (internally) by candidate_id; the verdict
            for the best CC/CSP is rendered beneath that candidate.
        cc_reject_reasons / csp_reject_reasons: raw gate/filter reason codes for the strategy when
            no candidate qualified — surfaced so the operator sees *why* it was empty.
        cc_near_miss / csp_near_miss: the best-scoring contract that *failed* the gate for the
            strategy; rendered as a "closest contract" block when nothing qualified.
        csp_skip_reason: set when the CSP screen never reached a single quote for this symbol
            (e.g. ``"not_in_would_own"``) — surfaced as a plain-English note distinguishing
            "screened and found nothing" from "not eligible for this strategy at all".
        cc_hypothetical / csp_hypothetical: a fair-value zone computed straight from
            technicals/IV/fundamentals with no option chain or candidate behind it — the
            fallback when there is no qualifying contract *and* no near-miss to hang `_ideal_lines`
            off of (off the would_own allowlist, shares not held, or an empty chain for that
            right). Purely informational: never gates, scores, or implies a recommendation.
        greeks_fallback: True when any option Greeks fell back to yfinance Black-Scholes (footer).
        assessed: every contract this scan priced and what became of it, ranked closest-to-
            approved first. Drives the "Other contracts considered" block and supplies the
            ideal-zone levels when nothing qualified.
    """
    review_map = {r.candidate_id: r for r in (reviews or [])}
    lines: list[str] = [f"🔍 *{_md(ticker)} — Ticker Scan*", ""]

    # --- Price / IV header ---
    price = tech_stats.price
    price_str = f"\\${_md(f'{price:,.2f}')}" if price else "N/A"
    iv_rank_str = _md(f"{iv_stats.iv_rank:.0f}") if iv_stats.iv_rank is not None else "N/A"
    vrp_str = f" · VRP {_md(f'{iv_stats.vrp:+.1f}')}%" if iv_stats.vrp is not None else ""
    lines.append(f"💵 {price_str} · IV Rank {iv_rank_str}{vrp_str}")
    premium_read = _premium_read(iv_stats.iv_rank, iv_stats.vrp)
    if premium_read is not None:
        lines.append(premium_read)
    lines.append("")

    # --- Technicals ---
    lines.append("📈 *Technicals*")
    tech_bits: list[str] = []
    if tech_stats.sma_50 is not None and price:
        tech_bits.append("above 50d" if price >= tech_stats.sma_50 else "below 50d")
    if tech_stats.sma_200 is not None and price:
        tech_bits.append("above 200d" if price >= tech_stats.sma_200 else "below 200d")
    if tech_stats.rsi_14 is not None:
        tech_bits.append(f"RSI {_md(f'{tech_stats.rsi_14:.0f}')}")
    if tech_bits:
        lines.append("• " + " · ".join(tech_bits))
    if fund_stats.next_earnings is not None:
        days_to_earn = (fund_stats.next_earnings - today_et()).days
        earn_warn = " ⚠️" if 0 <= days_to_earn <= 14 else ""
        lines.append(f"• Earnings: {_md(str(days_to_earn))}d{earn_warn}")
    lines.append("")

    # --- Social & News sentiment (composite; omitted when no source returned data) ---
    sentiment = next(
        (
            c.scores.sentiment_detail
            for c in (*cc_candidates, *csp_candidates)
            if c.scores.sentiment_detail is not None
            and c.scores.sentiment_detail.overall is not None
        ),
        None,
    )
    if sentiment is not None and sentiment.overall is not None:
        lines.append("💬 *Sentiment*")
        delta_str = ""
        if sentiment.delta_1d is not None and abs(sentiment.delta_1d) >= 1:
            arrow = "▲" if sentiment.delta_1d > 0 else "▼"
            delta_str = f" {arrow}{_md(f'{abs(sentiment.delta_1d):.0f}')}/1d"
        lines.append(f"• {_md(f'{sentiment.overall:.0f}')}/100 {_md(sentiment.label)}{delta_str}")
        src_bits: list[str] = []
        if sentiment.stocktwits is not None:
            src_bits.append(
                f"ST {_md(f'{sentiment.stocktwits:.0f}')} ({sentiment.stocktwits_msgs})"
            )
        if sentiment.news is not None:
            src_bits.append(f"News {_md(f'{sentiment.news:.0f}')} ({sentiment.news_count})")
        if sentiment.reddit is not None:
            src_bits.append(f"Reddit {_md(f'{sentiment.reddit:.0f}')}")
        if src_bits:
            lines.append("• " + " · ".join(src_bits))
        if sentiment.top_headline:
            lines.append(f"• 📰 _{_md(sentiment.top_headline[:90])}_")
        lines.append("")

    # --- Market & Sector backdrop (deterministic) ---
    backdrop = _market_sector_lines(market_conditions, sector_context)
    if backdrop:
        lines.extend(backdrop)
        lines.append("")

    # --- LLM Read: plain-English synthesis of what it all means (single-ticker only) ---
    summary = next((r.summary for r in (reviews or []) if r.summary), "")
    if summary:
        lines.append("🧠 *Read*")
        lines.append(f"_{_md(summary)}_")
        lines.append("")

    # --- Covered Call ---
    lines.append("🔵 *Covered Call*")
    if not quotes_available:
        lines.append("_No option chain data — market may be closed_")
    elif not is_held:
        lines.append("_Not held — buy shares first to sell covered calls_")
    elif cc_candidates:
        best_cc = cc_candidates[0]
        right_lbl = "C" if best_cc.right == OptionRight.CALL else "P"
        exp_str = best_cc.expiry.strftime("%b%d")
        contracts_lbl = f" \\({_md(str(int(best_cc.contracts)))} contracts\\)"
        lines.append(
            f"  \\${_md(fmt_strike(best_cc.strike))}{_md(right_lbl)} · {_md(exp_str)}"
            f" \\({_md(str(best_cc.dte))}d\\){contracts_lbl}"
        )
        lines.append(
            f"  \\${_md(f'{best_cc.premium:.2f}')}/sh"
            f" · ROC {_md(f'{best_cc.roc_pct:.1f}')}%"
            f" · Score {_md(f'{best_cc.blended_score:.0f}')}/100 ✅"
        )
        lines.extend(_ideal_lines(best_cc))
        lines.extend(_alternative_strike_lines(cc_candidates))
        cc_review = review_map.get(best_cc.candidate_id)
        if cc_review is not None:
            lines.extend(_ticker_review_lines(cc_review))
    else:
        lines.append("_No qualifying CC options_")
        if cc_near_miss is not None:
            lines.extend(_near_miss_lines(cc_near_miss, cc_reject_reasons))
        else:
            reject_line = _reject_reason_line(cc_reject_reasons)
            if reject_line is not None:
                lines.append(reject_line)
            if cc_hypothetical is not None:
                lines.extend(_hypothetical_zone_lines(cc_hypothetical))
    lines.append("")

    # --- Cash-Secured Put ---
    lines.append("🟣 *Cash\\-Secured Put*")
    if not quotes_available:
        lines.append("_No option chain data — market may be closed_")
    elif csp_candidates:
        best_csp = csp_candidates[0]
        right_lbl = "C" if best_csp.right == OptionRight.CALL else "P"
        exp_str = best_csp.expiry.strftime("%b%d")
        contracts_lbl = f" \\({_md(str(int(best_csp.contracts)))} contracts\\)"
        lines.append(
            f"  \\${_md(fmt_strike(best_csp.strike))}{_md(right_lbl)} · {_md(exp_str)}"
            f" \\({_md(str(best_csp.dte))}d\\){contracts_lbl}"
        )
        lines.append(
            f"  \\${_md(f'{best_csp.premium:.2f}')}/sh"
            f" · ROC {_md(f'{best_csp.roc_pct:.1f}')}%"
            f" · Score {_md(f'{best_csp.blended_score:.0f}')}/100 ✅"
        )
        lines.extend(_ideal_lines(best_csp))
        lines.extend(_alternative_strike_lines(csp_candidates))
        csp_review = review_map.get(best_csp.candidate_id)
        if csp_review is not None:
            lines.extend(_ticker_review_lines(csp_review))
    else:
        lines.append("_No qualifying CSP options_")
        if csp_near_miss is not None:
            lines.extend(_near_miss_lines(csp_near_miss, csp_reject_reasons))
        else:
            reject_line = _reject_reason_line(csp_reject_reasons)
            if reject_line is not None:
                lines.append(reject_line)
            if csp_skip_reason == "not_in_would_own":
                lines.append(
                    "  _Not on the would\\-own list — no live recommendation is generated"
                    " for this name_"
                )
            if csp_hypothetical is not None:
                lines.extend(_hypothetical_zone_lines(csp_hypothetical))
    lines.append("")

    # --- Alternatives considered ---
    # The card shows the single best contract per strategy; this names the runners-up and why
    # each was set aside, so "no qualifying options" is a report rather than a dead end.
    alternatives = format_assessed_contracts(
        assessed or [], max_rows=6, title="Other contracts considered"
    )
    if alternatives:
        lines.append(alternatives)
        lines.append("")

    # --- Where to act (deterministic levels from the ideal zone) ---
    action = next(
        (c.ideal for c in (*cc_candidates, *csp_candidates) if c.ideal is not None),
        None,
    )
    if action is None and assessed:
        action = next((a.candidate.ideal for a in assessed if a.candidate.ideal is not None), None)
    # Nothing above ever priced a contract at all (off would_own, shares not held, empty
    # chain) — fall back to the informational zone so buy_below/action_price still surface.
    if action is None:
        action = csp_hypothetical or cc_hypothetical
    # The action level is already printed under a qualifying contract, so only repeat it here
    # when nothing qualified — otherwise this block carries the share-entry level alone.
    shown_under_candidate = bool(cc_candidates or csp_candidates)
    show_action = (
        action is not None
        and not shown_under_candidate
        and action.action_price is not None
        and action.action_note
    )
    if action is not None and (action.buy_below is not None or show_action):
        lines.append("🎯 *Levels*")
        if show_action and action.action_note:
            lines.append(f"• {_md(action.action_note)}")
        if action.buy_below is not None:
            why = f" — {_md(action.buy_anchors[0])}" if action.buy_anchors else ""
            lines.append(f"• Buy shares below \\${_md(f'{action.buy_below:.2f}')}{why}")
            for extra in action.buy_anchors[1:3]:
                lines.append(f"  _deeper: {_md(extra)}_")
        lines.append("")

    # --- Buy-to-Own ---
    if buy_candidate is not None:
        lines.append("🟢 *Buy\\-to\\-Own*")
        score_str = _md(f"{buy_candidate.score:.0f}")
        lines.append(f"  Score {score_str}/100")
        if buy_candidate.rationale:
            lines.append(f"  _{_md(buy_candidate.rationale)}_")
        lines.append("")

    # --- Sources footer (honest about what actually produced these numbers) ---
    lines.append(
        "_Sources: "
        + _md(
            _ticker_sources(
                quotes_available=quotes_available,
                tech_stats=tech_stats,
                greeks_fallback=greeks_fallback,
                has_review=bool(review_map),
            )
        )
        + "_"
    )

    text = "\n".join(lines)
    return text


def format_order_notification(
    status: str,
    *,
    underlying: str,
    strategy: str,
    strike: float,
    right: str,
    expiry: date,
    contracts: int,
    order_id: int,
    action: str = "SELL",
    limit_price: float | None = None,
    underlying_price: float | None = None,
    option_mid: float | None = None,
    filled_qty: float | None = None,
    avg_price: float | None = None,
    failure_reason: str | None = None,
    updated_at: str | None = None,
) -> str:
    """Plain-text order status notification for thread 58.

    *status* is one of ``"placed"``, ``"update"``, ``"filled"``, or ``"failed"``.
    *action* is ``"SELL"`` (open) or ``"BUY"`` (close / buy-to-close).
    Returns plain text (no MarkdownV2) so it composes cleanly with timestamped edits.
    """
    strategy_label = strategy.replace("_", " ").title()
    right_label = "Call" if right == "C" else "Put"
    noun = "contract" if contracts == 1 else "contracts"
    is_close = action == "BUY"

    header = {
        "placed": "📬 Order Placed" if not is_close else "📬 Close Order Placed",
        "update": "🔄 Order Pending",
        "filled": "📈 Closed" if is_close else "✅ Opened",
        "failed": "❌ Order Failed",
    }.get(status, f"📋 Order ({status})")

    lines = [
        f"{header} — {underlying} {strategy_label}",
        f"${fmt_strike(strike)} {right_label} · {expiry} · {contracts} {noun}",
    ]

    if limit_price is not None:
        total = limit_price * contracts * 100
        lines.append(f"Limit: ${limit_price:.2f}/sh (${total:.0f} total)")

    if status in ("placed", "update"):
        price_parts: list[str] = []
        if underlying_price is not None:
            price_parts.append(f"Underlying: ${underlying_price:.2f}")
        if option_mid is not None:
            price_parts.append(f"Option mid: ${option_mid:.2f}")
        if price_parts:
            lines.append(" | ".join(price_parts))

    if status == "filled" and filled_qty is not None and avg_price is not None:
        total = avg_price * filled_qty * 100
        lines.append(f"Filled {filled_qty:.0f}x @ ${avg_price:.2f}/sh (${total:.0f} total)")

    if status == "failed" and failure_reason:
        lines.append(f"Reason: {failure_reason}")

    if updated_at:
        lines.append(f"[{updated_at}]")

    return "\n".join(lines)


def format_skip_reasons(per_symbol_skip: dict[str, list[str]], *, max_symbols: int = 15) -> str:
    """Compact MarkdownV2 card showing why each scanned symbol produced no approved candidate.

    Shows the top rejection reason(s) per symbol so the operator can see at a glance what
    gates dominated (e.g. iv_rank_below_minimum vs. earnings_blackout vs. dte_out_of_range).
    Limited to *max_symbols* lines to keep the message compact.
    """
    if not per_symbol_skip:
        return ""

    items = sorted(per_symbol_skip.items())
    shown = items[:max_symbols]
    truncated = len(items) - len(shown)

    parts = ["⏸️ *Skipped symbols*", ""]
    for sym, reasons in shown:
        # Show at most 2 reasons per symbol; combine with " · "
        reasons_str = " · ".join(_md(r) for r in reasons[:2])
        if len(reasons) > 2:
            reasons_str += f" \\(\\+{len(reasons) - 2} more\\)"
        parts.append(f"*{_md(sym)}* — {reasons_str}")

    if truncated:
        parts.append(f"_…and {_md(str(truncated))} more symbols_")

    return "\n".join(parts)


def format_pnl_calendar(rows: list[dict], *, days: int = 30) -> str:
    """MarkdownV2 per-day P&L calendar from a list of fill dicts.

    Each dict must have: ``date`` (date), ``cashflow`` (float, signed net premium),
    ``fills`` (int count). Shows the most recent *days* calendar days with any fills.
    """
    if not rows:
        return f"*P&L Calendar \\(last {_md(str(days))} days\\)*\n\n_No fills recorded\\._"

    parts = [f"*P&L Calendar \\(last {_md(str(days))} days\\)*", ""]
    total = 0.0
    for row in rows:
        d = row["date"]
        cf = row["cashflow"]
        n = row["fills"]
        total += cf
        date_str = _md(d.strftime("%b %d"))
        cf_str = _md(_pnl2(cf))
        noun = "fill" if n == 1 else "fills"
        parts.append(f"{date_str}  {cf_str}  _{_md(str(n))} {_md(noun)}_")

    parts += ["", f"*Total: {_md(_pnl2(total))}*"]
    return "\n".join(parts)


def format_help() -> str:
    """List all available bot commands."""
    lines = [
        "*IBKR Options Bot — Commands*",
        "",
        "*Scans & trading*",
        "/scan — Run full pipeline scan \\(CC/CSP/buy opportunities\\)",
        "/scan TICKER — Single\\-ticker scan \\(e\\.g\\. /scan AAPL\\)",
        "/pending — List pending approvals with expiry times",
        "/expire — Expire all pending approvals",
        "",
        "*Portfolio*",
        "/status — Account · short options · pending approvals",
        "/positions — Full portfolio positions with P&L",
        "/account — Account balances \\(buying power, net liq, margin\\)",
        "/fills — Recent fills \\(last 7 days\\)",
        "/calendar — Per\\-day P&L calendar \\(last 30 days\\)",
        "/campaigns — Wheel campaigns: P&L threads linking all legs per symbol",
        "/campaigns open — Only open campaigns",
        "",
        "*Automation*",
        "/autonomy — Show current autonomy rung and promotion progress",
        "/autonomy LEVEL — Promote/demote \\(observe\\|manual\\|whitelist\\|full\\)",
        "/halt — 🛑 Kill switch: stop all order transmission now",
        "/resume — Release the kill switch and resume execution",
        "/hold ID REASON — Hold a pending repair proposal, with a reason \\(an escalation asks\\)",
        "/buy SYMBOL QTY — Your own share buy: a card with the envelope before and after, then one tap",
        "/sell SYMBOL QTY — Your own share sale of the wheel's shares: a card, then one tap",
        "/buyreason ID REASON — Send a /buy that is over the 5\\-point budget, with a typed reason",
        "/regime — Market regime \\(SPY, QQQ\\) and its new\\-CSP limits",
        "/regime off — Suspend the regime limits until the next trading day",
        "/regime on — Resume the regime limits",
        "",
        "*News*",
        "/news TICKER — News brief with implications \\(posts in the News thread\\)",
        "/news — Link to the latest news digest",
        "",
        "*Value book*",
        "/value — Top names per list and the proposals waiting for your tap",
        "/value NAME — The stored value file for one name \\(e\\.g\\. /value NVDA\\)",
        "/value NAME analyse — Queue Claude's analysis of one name",
        "",
        "*System*",
        "/health — Connections, DB, last scan, open orders",
        "/help — Show this message",
    ]
    return "\n".join(lines)


_AUTONOMY_ICON = {
    AutonomyLevel.OBSERVE: "🔭",
    AutonomyLevel.MANUAL: "👤",
    AutonomyLevel.WHITELIST: "📋",
    AutonomyLevel.FULL: "🚀",
}

_AUTONOMY_DESC = {
    AutonomyLevel.OBSERVE: (
        "_Proposal only \\— nothing auto\\-opens, and Approve/Reject buttons are withheld\\._\n"
        "_Auto\\-close \\(profit\\-take/loss\\-exit\\) is a separate switch: "
        "automation\\.auto\\_close\\_enabled\\._"
    ),
    AutonomyLevel.MANUAL: (
        "_All new trades require your Approve/Reject tap\\._\n"
        "_Auto\\-close \\(profit\\-take/loss\\-exit\\) still runs per "
        "automation\\.auto\\_close\\_enabled\\._"
    ),
    AutonomyLevel.WHITELIST: (
        "_Whitelisted symbols auto\\-open; everything else still needs your tap\\._\n"
        "_Auto\\-close still runs per automation\\.auto\\_close\\_enabled\\._"
    ),
    AutonomyLevel.FULL: (
        "_Anything that clears the deterministic gates opens automatically\\._\n"
        "_Auto\\-close still runs per automation\\.auto\\_close\\_enabled\\._"
    ),
}

_AUTONOMY_ORDER = [
    AutonomyLevel.OBSERVE,
    AutonomyLevel.MANUAL,
    AutonomyLevel.WHITELIST,
    AutonomyLevel.FULL,
]


def format_mode_status(
    level: AutonomyLevel,
    *,
    fills: int = 0,
    fill_rate: float = 0.0,
    closed_once: bool = False,
    blockers: list[str] | None = None,
) -> str:
    """Show the current autonomy rung and progress toward the next one.

    ``blockers`` is the result of ``system_settings.promotion_blockers(next_rung)`` — empty
    means the next rung is reachable now, ``None``/non-empty explains what's missing. Promotion
    is arrived at with evidence (>=20 fills, >=60% fill rate, one risk-reducing close fired), so
    this always shows the raw counts, not just a verdict.
    """
    icon = _AUTONOMY_ICON[level]
    lines = [f"*Autonomy: {icon} {_md(level.value.upper())}*", "", _AUTONOMY_DESC[level]]

    idx = _AUTONOMY_ORDER.index(level)
    if idx == len(_AUTONOMY_ORDER) - 1:
        lines += ["", "_Already at the top rung \\(FULL\\)\\._"]
    else:
        next_level = _AUTONOMY_ORDER[idx + 1]
        lines += ["", f"*Next rung: {_md(next_level.value.upper())}*"]
        if blockers:
            for b in blockers:
                lines.append(f"🚫 {_md(b)}")
        else:
            lines.append(f"_Eligible \\— send /autonomy {_md(next_level.value)} to promote\\._")

    lines += [
        "",
        (
            f"_Evidence: {_md(str(fills))} fills · {_md(f'{fill_rate:.0%}')} fill rate · "
            f"{'a' if closed_once else 'no'} risk\\-reducing close fired_"
        ),
    ]
    return "\n".join(lines)


def format_autonomy_demotion(old_level: AutonomyLevel) -> str:
    """Startup notice for ``system_settings.enforce_live_autonomy_evidence`` (Task 12 fix round
    1): a LIVE process found the stored rung above MANUAL without the evidence to justify it —
    typically a rung reached via the paper-only ``automation.paper_skip_promotion_gate`` bypass,
    which is ignored on a live process but does nothing about a rung *already* stored from an
    earlier paper run sharing the same DB — and demoted it to MANUAL before either loop that
    could auto-queue an order started. The unmet criteria are in the server log (WARNING) rather
    than repeated here — this message's job is to make the demotion itself impossible to miss."""
    return "\n".join(
        [
            "⚠️ *Autonomy demoted at startup*",
            "",
            f"Stored rung was {_md(old_level.value.upper())}, but this is a LIVE process "
            "without the evidence to justify it \\(a paper\\-only bypass or an earlier "
            "promotion doesn't carry over\\)\\. Reset to *MANUAL* \\— a human tap is required "
            "to open new exposure until the ladder re\\-earns WHITELIST/FULL the normal way\\.",
            "",
            "_See the approval\\-service log for the unmet evidence criteria\\._",
        ]
    )


def format_auto_trade_notification(candidates: list[TradeCandidate]) -> str:
    """Summary notification sent when trades are auto-queued (WHITELIST/FULL autonomy rungs)."""
    n = len(candidates)
    lines = [f"🤖 *Auto\\-queued {_md(str(n))} trade{'s' if n != 1 else ''}*", ""]
    for c in candidates:
        right = "Call" if c.right == OptionRight.CALL else "Put"
        strat = c.strategy.value.replace("_", " ").title()
        vrp_part = f" VRP{c.vrp:+.1f}%" if c.vrp is not None else ""
        lines.append(
            f"• *{_md(c.underlying)}* {_md(strat)} \\${_md(fmt_strike(c.strike))} {_md(right)}"
            f" {_md(str(c.expiry))} \\({_md(str(c.dte))}d\\)"
            f" — score {_md(f'{c.blended_score:.0f}')}/100{_md(vrp_part)}"
        )
        credit = c.premium * 100 * c.contracts
        lines.append(
            f"   {_md(str(c.contracts))}× @ \\${_md(f'{c.premium:.2f}')}/sh"
            f" · \\${_md(f'{credit:,.0f}')} credit"
            f" · ROC {_md(f'{c.roc_pct:.2f}')}%"
            f" · Ann\\. {_md(f'{c.annualized_yield_pct:.1f}')}%"
        )
        if c.premium_trial:
            lines.append("   _Premium trial: the credit is thin against recent price swings_")
        if c.vrp_lane is not None:
            lines.append(
                "   _Robust\\-RV lane: the credit clears a fair price at the stock's usual price swings_"
            )
    lines += ["", "_The risk gate re\\-validates each order before execution\\._"]
    all_src = ["IBKR option chain"]
    if any(c.price_source == "yfinance" for c in candidates):
        all_src.append("yfinance spot \\(fallback\\)")
    if any(c.greeks_source != "ibkr" for c in candidates):
        all_src.append("yfinance Greeks \\(fallback\\)")
    lines += ["", f"_Sources: {' · '.join(all_src)}_"]
    return "\n".join(lines)


# What stopped a name's closest put: (said of several, said of one). Keys are
# ``src.reporting.put_day.CATEGORIES`` less "passed".
_PUT_DAY_WHY: dict[str, tuple[str, str]] = {
    "premium": (
        "didn't pay enough for how much they have been moving",
        "didn't pay enough for how much it has been moving",
    ),
    "lower_price": (
        "are waiting for a lower price before adding",
        "is waiting for a lower price before adding",
    ),
    "earnings": ("report earnings too soon", "reports earnings too soon"),
    "low_score": ("scored under the quality floor", "scored under the quality floor"),
    "market_state": (
        "were held back by the market-state size limits",
        "was held back by the market-state size limits",
    ),
    "account_limit": ("hit an account limit", "hit an account limit"),
    "no_contract": (
        "had no put in range with enough trading",
        "had no put in range with enough trading",
    ),
}
_PUT_DAY_NAMES = 12  # names listed on a line before "and N more"
_PUT_DAY_THESIS_CHARS = 700


def _names(symbols: list[str]) -> str:
    shown = ", ".join(symbols[:_PUT_DAY_NAMES])
    extra = len(symbols) - _PUT_DAY_NAMES
    return f"{shown} and {extra} more" if extra > 0 else shown


def _day_words(day: date) -> str:
    return f"{day.day} {day:%b}"


def _whole_sentences(text: str) -> str:
    """As many whole sentences of *text* as fit the message."""
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        longer = f"{kept} {sentence}".strip()
        if len(longer) > _PUT_DAY_THESIS_CHARS:
            break
        kept = longer
    return kept or text.strip()[:_PUT_DAY_THESIS_CHARS].rsplit(" ", 1)[0] + "…"


def format_put_day(report: PutDay) -> str:
    """The daily "why no puts" message, as plain text (no Markdown)."""
    opened = ", ".join(report.opened) if report.opened else "none opened"
    lines = [f"Puts, {report.day:%a} {_day_words(report.day)}: {opened}."]
    if report.checked == 0:
        lines += ["", "No put scan was recorded today."]
    else:
        lines += ["", f"Of {report.checked} names looked at:"]
        for key, symbols in sorted(report.blocked.items(), key=lambda kv: -len(kv[1])):
            many, one = _PUT_DAY_WHY[key]
            count = len(symbols)
            lines.append(f"• {count} {one if count == 1 else many}: {_names(symbols)}")
        if report.unopened:
            count = len(report.unopened)
            lines.append(f"• {count} had a put that passed but did not open: ")
            lines[-1] += _names(report.unopened)
        if report.claude_stopped:
            lines.append(f"• Claude's review stopped: {_names(report.claude_stopped)}")
        if report.not_checked:
            lines.append(f"Not looked at today: {_names(report.not_checked)}")
    ease = report.ease
    if ease is not None and "premium" in report.blocked:
        lines += [
            "",
            f"When this may ease: {ease.symbol}'s {ease.move_pct:+.1f}% day on "
            f"{_day_words(ease.move_day)} stops counting against premiums around "
            f"{_day_words(ease.short_clears)} (20-day test) and "
            f"{_day_words(ease.long_clears)} (30-day test), if nothing like it happens again.",
        ]
    trial = report.trial
    if trial is not None:
        if trial.starts is not None:
            line = f"Premium trial: starts {_day_words(trial.starts)}."
        else:
            line = (
                f"Premium trial: {trial.used_today} of {trial.per_day} used today, "
                f"${trial.open_usd:,.0f} of ${trial.limit_usd:,.0f} open."
            )
        lines += ["", line]
    if report.thesis:
        lines += [
            "",
            "The Mastermind's plan for today, in Claude's words: "
            f"{_whole_sentences(report.thesis)}",
        ]
    return "\n".join(lines)


def format_profit_alert(
    *,
    underlying: str,
    strike: float,
    right: OptionRight | str,
    expiry: date,
    entry_price: float,
    current_mid: float,
    profit_pct: float,
) -> str:
    """Profit-target alert sent in MANUAL mode when 50% threshold is reached.

    Takes the contract's parts rather than the position's OCC symbol: this alert fires on a
    live position, and printing ``AAPL  260818C00245000`` made it the one card in the system
    where the contract was unrecognisable against every other card's ``AAPL $245C Aug 18``.
    """
    captured = profit_pct * 100
    label = contract_label(underlying, strike, right, expiry)
    lines = [
        f"💰 *Profit target reached — {_md(label)}*",
        f"Entry \\(sold at\\): \\${_md(f'{entry_price:.2f}')}",
        f"Current mid \\(cost to close\\): \\${_md(f'{current_mid:.2f}')}",
        f"Premium captured: *{_md(f'{captured:.0f}')}%*",
        "",
        "_Consider buying to close this position to lock in the gain\\._",
    ]
    return "\n".join(lines)


def format_auto_close_result(
    *,
    underlying: str,
    strike: float,
    right: OptionRight | str,
    expiry: date,
    qty: int,
    limit_price: float,
    filled_qty: float,
    avg_price: float,
) -> str:
    """Notification for an automated buy-to-close order result.

    Contract parts rather than the OCC symbol — see ``format_profit_alert``.
    """
    label = _md(contract_label(underlying, strike, right, expiry))
    if filled_qty > 0:
        return (
            f"🤖 *Auto\\-close filled* — {label}\n"
            f"Bought {_md(str(qty))} @ \\${_md(f'{avg_price:.2f}')}/sh"
        )
    return (
        f"⚠️ *Auto\\-close did not fill* — {label}\n"
        f"Limit \\${_md(f'{limit_price:.2f}')} placed but did not fill — check IBKR manually\\."
    )


def format_positions(
    positions: list[PositionSnapshot],
    account: AccountSnapshot | None = None,
) -> str:
    """Format full portfolio positions for Telegram."""
    parts: list[str] = ["*Portfolio Positions*"]

    if account:
        parts += [
            "",
            (
                f"Net Liq \\${_md(f'{account.net_liquidation:,.0f}')} · "
                f"BP \\${_md(f'{account.buying_power:,.0f}')}"
            ),
        ]

    if not positions:
        parts += ["", "_No open positions_"]
        return "\n".join(parts)

    stocks = [p for p in positions if p.sec_type == "STK"]
    options = [p for p in positions if p.sec_type == "OPT"]

    if stocks:
        parts += ["", "*Stocks*"]
        for p in sorted(stocks, key=lambda x: x.symbol):
            price_s = f" @ \\${_md(f'{p.market_price:.2f}')}" if p.market_price else ""
            mv_s = f" · MV \\${_md(f'{p.market_value:,.0f}')}" if p.market_value else ""
            if p.unrealized_pnl is not None:
                pnl_s = f" · {_md(_pnl(p.unrealized_pnl))}"
            else:
                pnl_s = ""
            parts.append(
                f"  {_md(p.symbol)}: {_md(f'{p.position:.0f}')} shares{price_s}{mv_s}{pnl_s}"
            )

    if options:
        parts += ["", "*Options*"]
        for p in sorted(options, key=lambda x: (x.expiry or date.max, x.symbol)):
            side = "SHORT" if p.position < 0 else "LONG"
            qty = abs(int(p.position))
            right_lbl = ("C" if p.right == OptionRight.CALL else "P") if p.right else ""
            strike_s = f"\\${_md(fmt_strike(p.strike))}" if p.strike else ""
            exp_s = _md(str(p.expiry)) if p.expiry else ""
            dte = (p.expiry - today_et()).days if p.expiry else None
            dte_s = f" \\({_md(str(dte))}d\\)" if dte is not None else ""
            price_s = f" @ \\${_md(f'{p.market_price:.2f}')}" if p.market_price else ""
            pnl_s = f" · {_md(_pnl(p.unrealized_pnl))}" if p.unrealized_pnl is not None else ""
            sym = _md(p.underlying or p.symbol.split()[0])
            parts.append(
                f"  {sym} {_md(side)} {_md(str(qty))}× {strike_s}{_md(right_lbl)}"
                f" {exp_s}{dte_s}{price_s}{pnl_s}"
            )

    text = "\n".join(parts)
    return text


def format_account(
    account: AccountSnapshot,
    scoreboard: list[str] | None = None,
    protection: str | None = None,
) -> str:
    """Format account balances for Telegram. With *scoreboard* (``format_scoreboard_lines``) and
    *protection* (``format_protection_status``) the R6 headline and the protection line lead, above
    the balances (Run 2 foundations Task 14)."""
    ts = _md(account.captured_at.strftime("%b %d %H:%M UTC"))
    lead: list[str] = []
    if scoreboard:
        lead += [_md(line) for line in scoreboard[:3]]
    if protection:
        lead += ["", protection]
    parts = [
        "*Account Summary*",
        "",
        *([*lead, ""] if lead else []),
        f"💼 Net Liq      \\${_md(f'{account.net_liquidation:,.0f}')}",
        f"💵 Cash          \\${_md(f'{account.total_cash:,.0f}')}",
        f"⚡ Buying Power  \\${_md(f'{account.buying_power:,.0f}')}",
        f"🔒 Maint\\. Margin \\${_md(f'{account.maintenance_margin:,.0f}')}",
        f"✅ Excess Liq\\.  \\${_md(f'{account.excess_liquidity:,.0f}')}",
        "",
        f"_{ts}_",
    ]
    return "\n".join(parts)


def format_health(
    ib_exec_ok: bool,
    ib_scan_ok: bool,
    last_scan_at: datetime | None,
    pending_approvals: int,
    open_orders: int,
    db_ok: bool,
    iv_stale: list[tuple[str, int | None]] | None = None,
) -> str:
    """Format system health status for Telegram.

    *iv_stale* (N4): (symbol, age_days|None) for symbols whose iv_history is stale or missing —
    rendered as a warning line since IV rank is both the largest score weight and a hard gate.
    """
    since_str = "never"
    if last_scan_at is not None:
        aware = last_scan_at.replace(tzinfo=UTC) if last_scan_at.tzinfo is None else last_scan_at
        mins = int((datetime.now(UTC) - aware).total_seconds() / 60)
        since_str = f"{mins}m ago"

    iv_ok = not iv_stale
    parts = [
        "*System Health*",
        "",
        f"{_icon(ib_exec_ok)} IBKR Exec \\(clientId 14\\)",
        f"{_icon(ib_scan_ok)} IBKR Scan \\(clientId 15\\)",
        f"{_icon(db_ok)} Database",
        f"{_icon(iv_ok)} IV history",
        "",
        f"Last scan:  {_md(since_str)}",
        f"Pending:    {_md(str(pending_approvals))} approval{'s' if pending_approvals != 1 else ''}",
        f"Orders:     {_md(str(open_orders))} open",
    ]
    if iv_stale:
        shown = ", ".join(
            f"{sym} ({'none' if age is None else f'{age}d'})" for sym, age in iv_stale[:8]
        )
        more = f" \\+{len(iv_stale) - 8} more" if len(iv_stale) > 8 else ""
        parts += [
            "",
            f"⚠️ Stale IV history: {_md(shown)}{more}",
            _md("→ run scripts.backfill_iv or check the EOD job"),
        ]
    return "\n".join(parts)


def format_status(
    positions: list[PositionSnapshot],
    account: AccountSnapshot | None,
    pending_approvals: int,
    open_orders: int,
    scans_run: int | None = None,
    scans_skipped: int | None = None,
) -> str:
    """Compact status overview: account + short options + pending approvals.

    ``scans_run``/``scans_skipped`` (S9, from the intraday loop's per-session counters) surface
    how many 15-min cycles actually ran vs. were lost to an overrun / lease contention, so the
    operator can see intended (~26) vs actual scan count. Omitted when not tracked yet.
    """
    parts: list[str] = ["*Status Overview*"]

    if account:
        total_unr = sum(p.unrealized_pnl or 0.0 for p in positions)
        parts += [
            "",
            (
                f"💼 \\${_md(f'{account.net_liquidation:,.0f}')} net liq · "
                f"\\${_md(f'{account.buying_power:,.0f}')} BP"
            ),
            f"Unr\\. P&L: {_md(_pnl(total_unr))}",
        ]

    stocks = [p for p in positions if p.sec_type == "STK"]
    options = [p for p in positions if p.sec_type == "OPT"]
    short_opts = [p for p in options if p.position < 0]

    parts += [
        "",
        (
            f"{_md(str(len(stocks)))} stock{'s' if len(stocks) != 1 else ''} · "
            f"{_md(str(len(options)))} option{'s' if len(options) != 1 else ''}"
            f" \\({_md(str(len(short_opts)))} short\\)"
        ),
    ]

    if short_opts:
        parts += ["", "*Short Options*"]
        for p in sorted(short_opts, key=lambda x: x.expiry or date.max):
            right_lbl = ("C" if p.right == OptionRight.CALL else "P") if p.right else ""
            strike_s = f"\\${_md(fmt_strike(p.strike))}" if p.strike else ""
            dte = (p.expiry - today_et()).days if p.expiry else None
            dte_s = f" {_md(str(dte))}d" if dte is not None else ""
            qty = abs(int(p.position))
            sym = _md(p.underlying or p.symbol.split()[0])
            pnl_s = f" {_md(_pnl(p.unrealized_pnl))}" if p.unrealized_pnl is not None else ""
            parts.append(f"  {sym} {strike_s}{_md(right_lbl)}{dte_s} ×{_md(str(qty))}{pnl_s}")

    parts += [
        "",
        f"⏳ {_md(str(pending_approvals))} pending · {_md(str(open_orders))} open orders",
    ]

    if scans_run is not None or scans_skipped is not None:
        run = scans_run or 0
        skipped = scans_skipped or 0
        line = f"🔁 {_md(str(run))} intraday scan{'s' if run != 1 else ''} run"
        if skipped:
            line += f" · ⚠️ {_md(str(skipped))} skipped \\(overrun\\)"
        parts += ["", line]

    text = "\n".join(parts)
    return text


def format_startup(
    ib_exec_ok: bool,
    ib_scan_ok: bool,
    db_ok: bool,
    mode: str,
    services: list[str],
) -> str:
    """Format system startup notification for Telegram."""
    mode_icon = "🔴" if mode == "LIVE" else "📄"
    service_lines = "\n".join(f"  • {_md(s)}" for s in services)
    parts = [
        f"*IBKR Bot Started — {_md(mode)} MODE* {mode_icon}",
        "",
        f"{_icon(ib_exec_ok)} IBKR Exec",
        f"{_icon(ib_scan_ok)} IBKR Scan",
        f"{_icon(db_ok)} Database",
        "",
        "*Services*",
        service_lines,
    ]
    return "\n".join(parts)


_EOD_TRADE_ICON = {
    "opened": "🟢",
    "closed": "🔴",
    "rolled": "🔁",
    "assigned": "📦",
    "expired": "⚪",
}
_EOD_DECISION_WORD = {
    "roll": "roll",
    "assign": "let it assign",
    "let_called_away": "let it be called away",
    "close": "close",
    "hold": "hold",
}
_EOD_WATCH_ICON = {"macro": "📅", "breach": "⚠️", "expiring": "⏳", "earnings": "📣"}
_EOD_MAX_TRADE_LINES = 12


def _eod_trade_line(t: EODTrade) -> str:
    qty = f"×{t.contracts}" if t.contracts else ""
    if t.action == "opened":
        price = f" @ {t.price:.2f}" if t.price is not None else ""
        body = f"Sold {t.label} {qty}{price}"
    elif t.action == "assigned":
        body = f"{t.label} {qty} · {t.reason or 'assigned'}"
    elif t.action == "expired":
        body = f"{t.label} {qty} expired worthless"
    else:
        verb = "Rolled" if t.action == "rolled" else "Bought back"
        price = f" @ {t.price:.2f}" if t.price is not None else ""
        why = f" · {t.reason}" if t.reason and t.action != "rolled" else ""
        body = f"{verb} {t.label} {qty}{price}{why}"
    if t.pnl is not None:
        body += f" · {_pnl(t.pnl)}"
    return f"{_EOD_TRADE_ICON.get(t.action, '•')} {_md(body)}"


_MINUS = "\u2212"


def _signed_pct(value: float) -> str:
    rounded = round(value, 1)
    return f"{_MINUS}{abs(rounded):.1f}%" if rounded < 0 else f"+{rounded:.1f}%"


def _signed_pts(value: float) -> str:
    rounded = round(value, 1)
    return f"{_MINUS}{abs(rounded):.1f} pts" if rounded < 0 else f"+{rounded:.1f} pts"


def format_scoreboard_lines(sb: Scoreboard) -> list[str]:
    """The R6 headline in plain text (Run 2 foundations Task 14): the NLV return against the 50/50
    with the excess, the drawdown against the benchmark's, the mandate state; then the excess by
    market leg and the Run 1 line when there is one. Unknown is said, never zero."""
    from src.common.config import get_config

    cfg = get_config().scoreboard
    if sb.return_pct is None or sb.bench_return_pct is None:
        first = "NLV not measured yet (no full session in this run)"
    else:
        excess = f" (excess {_signed_pts(sb.excess_pct)})" if sb.excess_pct is not None else ""
        first = (
            f"NLV {_signed_pct(sb.return_pct)} vs 50/50 {_signed_pct(sb.bench_return_pct)}{excess}"
        )
    if sb.drawdown_pct is None or sb.bench_drawdown_pct is None:
        second = "Drawdown not measured yet"
    else:
        second = f"Drawdown {sb.drawdown_pct:.1f}% (benchmark {sb.bench_drawdown_pct:.1f}%)"
    m = sb.mandate
    if m.state == "unmeasured":
        third = "Against the market: not measured yet"
    elif m.state == "breach" and m.leg == "beta":
        third = (
            "Against the market: OVER THE LIMIT, swings more than the market "
            f"(beta {m.beta:.2f} over {m.beta_window} sessions, above {cfg.beta_max:.1f})"
        )
    elif m.state == "breach":
        third = (
            "Against the market: OVER THE LIMIT, has fallen further than the market "
            f"(drawdown {m.dd_account:.1f}% vs {cfg.dd_multiple:.1f} x "
            f"{m.dd_benchmark:.1f}% + {cfg.dd_abs_tolerance_pts:.1f})"
        )
    elif m.beta is not None:
        third = (
            f"Against the market: within limits (beta {m.beta:.2f} over {m.beta_window} sessions)"
        )
    else:
        third = "Against the market: within limits (beta not measured)"
    lines = [first, second, third]
    if sb.legs:
        lines.append(
            "Excess by market: "
            + ", ".join(f"{k} {_signed_pts(sb.legs.get(k, 0.0))}" for k in ("up", "calm", "down"))
        )
    if sb.run1_line:
        lines.append(sb.run1_line)
    return lines


def _protection_day(day: date | None) -> str:
    return f"{day:%b} {day.day}" if day is not None else "never"


def format_protection_status(items: list[ProtectionStatus]) -> str:
    """The protection-status block (MarkdownV2): each protection, its state, the day its switch
    last changed and the day it last fired (``never`` when none is recorded)."""
    rows = ["*Protections*"]
    for i in items:
        changed = _protection_day(i.changed_at.date()) if i.changed_at is not None else "default"
        rows.append(
            _md(
                f"{i.name}: {i.value} (changed {changed}, last fired {_protection_day(i.last_fired)})"
            )
        )
    return "\n".join(rows)


def format_mastermind_health(h: HealthView | None) -> str:
    """The Mastermind's one health line for the EOD message (week review Task 21), plain text
    (``format_eod_summary`` escapes it). The EOD runs after the close of *today*, so *h* is the
    plan day of that same session: the brief written the evening before, that morning's check and
    the day's amendments. For example ``Mastermind: brief ok (late) · check ok · 1 amendment
    ($0.42) · 9 items · 0 removed``. None (the record could not be read) reads ``record
    unreadable``; a failed brief names its cause: ``brief missing (usage_limit)``.
    """
    if h is None:
        return "Mastermind: record unreadable"
    if h.brief is None:
        brief = "no brief run"
    elif h.brief == "ok":
        brief = "brief ok (late)" if h.late else "brief ok"
    elif h.brief == "running":
        brief = "brief still running"
    else:
        brief = f"brief {h.brief} ({h.brief_cause})" if h.brief_cause else f"brief {h.brief}"
    check = {None: "check not run", "ok": "check ok", "running": "check still running"}.get(
        h.check, f"check {h.check}"
    )
    if h.amendments:
        cost = f" (${h.amend_cost_usd:.2f})" if h.amend_cost_usd is not None else ""
        amend = f"{h.amendments} amendment{'s' if h.amendments != 1 else ''}{cost}"
    else:
        amend = "no amendments"
    items = f"{h.items} item{'s' if h.items != 1 else ''}"
    return f"Mastermind: {brief} · {check} · {amend} · {items} · {h.grounding_removed} removed"


def format_eod_summary(
    summary: EODSummary,
    narrative: str | None,
    *,
    scoreboard: list[str] | None = None,
    protection: str | None = None,
    gate_lines: list[str] | None = None,
    mastermind_line: str | None = None,
) -> str:
    """Build the EOD report Telegram MarkdownV2 message (2026-10-14 rebuild).

    Four parts, all from deterministic facts: the account block (NLV and unrealised change
    since the previous session's close), what happened today (every open, close, expiry,
    assignment and roll decision), the day's biggest movers, and what is coming before the
    next session (macro prints, shorts in the money or expiring, earnings). The narrative is
    interpretation only and comes last. *mastermind_line* (``format_mastermind_health``, week
    review Task 21) is the one health line of the Mastermind, placed with the gate lines; None
    leaves the message as it was.
    """
    date_str = _md(summary.date.strftime("%a %d %b %Y"))
    acct = summary.account
    nlv = acct.net_liquidation

    def _chg(v: float | None, base: float | None) -> str:
        if v is None:
            return ""
        pct = f" ({v / base * 100:+.2f}%)" if base else ""
        return f"{_pnl(v)}{pct}"

    nlv_base = nlv - summary.nlv_change if summary.nlv_change is not None else None
    have_base = summary.baseline_date is not None
    metrics = [
        f"NLV         {f'${nlv:,.0f}':>12}  {_chg(summary.nlv_change, nlv_base)}".rstrip(),
        (
            f"Unrealised  {_pnl(summary.unrealized_pnl):>12}  "
            + (f"Δ {_pnl(summary.unrealized_pnl_delta)}" if have_base else "")
        ).rstrip(),
        f"premium booked (assignments book zero): {_pnl(summary.realized_pnl)}",
        f"BP ${acct.buying_power:,.0f} · {summary.open_positions} positions"
        f" · net Δ {summary.net_delta_exposure:+,.0f}",
    ]
    parts: list[str] = [f"*EOD · {date_str}*"]
    if scoreboard:
        parts += [_md(line) for line in scoreboard]
    if protection:
        parts += ["", protection]
    if gate_lines:  # the P7 gate and the activation ledger (Run 2 foundations Tasks 17-18)
        parts += [_md(line) for line in gate_lines]
    if mastermind_line:
        parts.append(_md(mastermind_line))
    if protection or gate_lines or mastermind_line:
        parts.append("")
    parts += ["```", *metrics, "```"]
    if not have_base:
        parts.append(_md("No previous close on record — changes not shown."))
    elif summary.next_session is not None and summary.baseline_date is not None:
        from src.common.market_hours import previous_session

        if summary.baseline_date < previous_session(summary.date):
            parts.append(
                _md(
                    f"Changes since {summary.baseline_date:%a %d %b} (no report for the session after)."
                )
            )

    parts += ["", "*Today*"]
    if summary.trades:
        shown = summary.trades[:_EOD_MAX_TRADE_LINES]
        parts += [_eod_trade_line(t) for t in shown]
        if len(summary.trades) > len(shown):
            parts.append(_md(f"…and {len(summary.trades) - len(shown)} more"))
    else:
        parts.append(_md("No trades."))
    for d in summary.decisions:
        word = _EOD_DECISION_WORD.get(d.action, d.action)
        detail = f" — {d.detail}" if d.detail else ""
        parts.append(f"🧭 {_md(f'{d.label}: {word}{detail}')}")

    if summary.mover_pnl:
        bits = " · ".join(f"{_md(sym)} {_md(_pnl(v))}" for sym, v in summary.mover_pnl.items())
        parts += ["", f"*Movers* {bits}"]

    nxt = summary.next_session
    head = f"Before {nxt:%a %d %b}" if nxt is not None else "Next session"
    parts += ["", f"*{_md(head)}*"]
    if summary.watch:
        parts += [f"{_EOD_WATCH_ICON.get(w.kind, '•')} {_md(w.text)}" for w in summary.watch]
    else:
        parts.append(_md("Nothing scheduled, no shorts in the money or expiring this week."))

    if narrative:
        parts += ["", f"🧠 _{_md(narrative)}_"]

    text = "\n".join(parts)
    return text + "\n_Sources: IBKR fills · positions · news calendar_"


def format_fill_confirm(
    underlying: str,
    strategy: str,
    strike: float,
    right: str,
    expiry: date,
    filled_qty: float,
    avg_price: float,
) -> str:
    """Format an order fill confirmation for Telegram MarkdownV2."""
    strategy_label = strategy.replace("_", " ").title()
    right_label = "Call" if right == "C" else "Put"
    contract_total = avg_price * filled_qty * 100
    qty_str = f"{filled_qty:.0f}"

    parts = [
        f"✅ *Filled — {_md(underlying)} {_md(strategy_label)}*",
        (f"\\${_md(fmt_strike(strike))} {_md(right_label)} · {_md(str(expiry))}"),
        (
            f"{_md(qty_str)} contract{'s' if filled_qty != 1 else ''}"
            f" @ \\${_md(f'{avg_price:.2f}')}/sh"
            f"  \\(\\${_md(f'{contract_total:.0f}')} total\\)"
        ),
    ]
    return "\n".join(parts)


def format_roll_fill_confirm(
    underlying: str,
    old_strike: float,
    old_expiry: date,
    new_strike: float,
    new_expiry: date,
    right: str,
    contracts: int,
    net_credit: float,
) -> str:
    """Format a two-leg roll combo fill confirmation for Telegram MarkdownV2."""
    right_label = "Call" if right == "C" else "Put"
    net_total = net_credit * contracts * 100
    qty_str = f"{contracts:.0f}"
    parts = [
        f"🔄 *Rolled — {_md(underlying)} {_md(right_label)}*",
        (
            f"\\${_md(fmt_strike(old_strike))} {_md(str(old_expiry))}"
            f" → \\${_md(fmt_strike(new_strike))} {_md(str(new_expiry))}"
        ),
        (
            f"{_md(qty_str)} contract{'s' if contracts != 1 else ''}"
            f" · net credit \\${_md(f'{net_credit:.2f}')}/sh"
            f"  \\(\\${_md(f'{net_total:.0f}')} total\\)"
        ),
    ]
    return "\n".join(parts)


def format_live_confirm_request(
    underlying: str,
    strike: float,
    right: str,
    expiry: date,
    contracts: int,
) -> str:
    """Format the live order confirmation request for Telegram MarkdownV2."""
    right_label = "Call" if right == "C" else "Put"
    parts = [
        "⚠️ *LIVE Order — Confirmation Required*",
        "",
        (f"{_md(underlying)} \\${_md(fmt_strike(strike))} {_md(right_label)} · {_md(str(expiry))}"),
        f"{_md(str(contracts))} contract{'s' if contracts != 1 else ''}",
        "",
        "Tap *CONFIRM LIVE* or let it expire to cancel\\.",
    ]
    return "\n".join(parts)


# Plain-English names for the raw trigger codes on a RollAlert. The codes are the monitor's
# internal vocabulary (`triggers.check_*`); an operator reading an alert at 15:40 should not
# have to decode `delta_drift + ex_div`. Since M5 Task 5.3 the mapping lives in
# `src/monitor/triggers.py` (beside the codes it names) and is imported here and by the web API
# router — one mapping, no second copy. `_humanize_trigger` (imported at the top of this module)
# is the name this module's callers already use; it delegates unchanged.


_DECISION_HEADLINES = {
    "roll": "🔁 *Roll proposal",
    "assign": "📥 *Let it assign",
    "let_called_away": "📤 *Let it be called away",
    "close": "🛑 *Close recommended",
    "hold": "⏸️ *Hold",
    "defer": "⏳ *Roll check deferred",
}


def format_roll_decision(
    pos: PositionSnapshot,
    quote: OptionQuote,
    trigger: str,
    decision: RollDecision,
    *,
    max_rolls: int,
    review: RollReview | None = None,
    auto_approved: bool = False,
    x1: tuple[str, int] | None = None,
    x1_buttons: bool = True,
) -> str:
    """The roll policy's decision for one breached short, in MarkdownV2 (2026-10-11).

    *x1* (Mastermind B1 Task 17) is Claude's tap-only proposal against this decision, shown after
    its review: ``("close", id)`` says to tap the close button below (or, with *x1_buttons* false,
    that the buttons are off), ``("hold", id)`` that Claude would let it assign and a tap on Reject
    keeps the short. It changes nothing the buttons send.

    *auto_approved* (FULL autonomy, 2026-10-14) says the roll is already queued — the card
    carries no buttons then.

    A ``roll`` card names exactly what Approve would send: both legs with their mids, the net
    per share and in total, the contract count, the chain's roll number and the breakeven —
    the old roll alert showed none of it. Every card ends with the decision's reason and the
    construction rejections, so a card that proposes nothing still says why.
    """
    sym = pos.underlying or pos.symbol
    kind = "CC" if pos.right == OptionRight.CALL else "CSP"
    head = _DECISION_HEADLINES.get(decision.action, "⚠️ *Roll decision")
    old_label = contract_label(sym, pos.strike or 0.0, pos.right or "P", pos.expiry or today_et())
    parts: list[str] = [
        f"{head} — {_md(sym)} {_md(kind)} {_md(fmt_strike(pos.strike or 0.0))}*",
        f"Trigger: {_md(_humanize_trigger(trigger))}",
    ]
    meta: list[str] = []
    if quote.underlying_price is not None:
        meta.append(f"spot {_md(f'${quote.underlying_price:,.2f}')}")
    if quote.delta is not None:
        meta.append(f"Δ {_md(f'{quote.delta:.2f}')}")
    if pos.expiry is not None:
        meta.append(f"DTE {_md(str((pos.expiry - today_et()).days))}")
    if meta:
        parts.append(" · ".join(meta))
    parts.append("")

    cand = decision.candidate
    if decision.action == "roll" and cand is not None and cand.roll_from is not None:
        origin = cand.roll_from
        new_label = contract_label(sym, cand.strike, cand.right, cand.expiry)
        net = cand.premium
        total = net * 100 * cand.contracts
        word = "credit" if net >= 0 else "debit"
        parts += [
            f"Buy back  {_md(old_label)} @ {_md(f'{origin.old_mid:.2f}')}",
            f"Sell      {_md(new_label)} @ {_md(f'{origin.new_mid:.2f}')}"
            + (f" \\(Δ {_md(f'{cand.delta:.2f}')}\\)" if cand.delta is not None else ""),
            f"Net {_md(word)}: *{_md(f'{abs(net):.2f}')}*/sh · {_md(f'${abs(total):,.0f}')} "
            f"total · {cand.contracts} contracts",
            f"Roll {origin.seq} of {max_rolls} · breakeven {_md(f'{cand.breakeven:.2f}')}",
            "",
        ]
        if auto_approved:
            parts += ["🤖 _Auto\\-approved \\(full autonomy\\) — sending now_", ""]
    parts.append(_md(decision.detail or decision.reason))
    if decision.rejections:
        skipped = ", ".join(
            f"{k.replace('_', ' ')} ×{n}" for k, n in sorted(decision.rejections.items())
        )
        parts.append(f"_Skipped targets: {_md(skipped)}_")
    if review is not None:
        # Enrichment only: the reviewer saw this decision and may agree or disagree; it cannot
        # change what the buttons send.
        parts += ["", "*── Claude ──*", f"*{_md(review.recommendation.upper())}*"]
        if review.rationale:
            parts.append(_md(review.rationale))
        if review.risks:
            parts.append(f"Risk: {_md(review.risks)}")
    if x1 is not None:
        if x1[0] == "close":
            tail = "tap below" if x1_buttons else "the buttons are off (roll execution is disabled)"
            parts += ["", f"*Claude proposes: close now* — {_md(tail)}"]
        else:
            parts += ["", "*Claude would let it assign* — tap Reject to keep the short"]
    text = "\n".join(parts)
    return text + "\n_Source: IBKR · roll policy_"


def format_roll_alert(
    pos: PositionSnapshot,
    quote: OptionQuote,
    alerts: list[RollAlert],
    review: RollReview | None,
    *,
    review_skipped: bool = False,
) -> str:
    """Format a roll alert for Telegram MarkdownV2.

    ``review_skipped``: no review was requested (``claude.review_info_alerts`` off), so the
    card ends at the facts instead of saying a review is unavailable."""
    right_label = pos.right.value if pos.right else "?"
    strategy = "CC" if right_label == "C" else "CSP"
    strike_str = fmt_strike(pos.strike) if pos.strike else "?"
    sym = pos.underlying or pos.symbol
    triggers_str = " \\+ ".join(_md(_humanize_trigger(a.trigger)) for a in alerts)

    parts: list[str] = [
        f"⚠️ *Roll Alert — {_md(sym)} {_md(strategy)} \\${_md(strike_str)}*",
        f"Triggers: {triggers_str}",
        "",
    ]

    for alert in alerts:
        parts.append(f"• {_md(alert.detail)}")

    meta: list[str] = []
    if quote.delta is not None:
        meta.append(f"Δ {_md(f'{quote.delta:.2f}')}")
    if quote.dte:
        meta.append(f"DTE {_md(str(quote.dte))}")
    if quote.iv is not None:
        meta.append(f"IV {_md(f'{quote.iv:.1%}')}")
    if meta:
        parts += ["", " · ".join(meta)]

    if review:
        roll_info = review.roll_target or review.rationale
        parts += [
            "",
            "*── Claude ──*",
            f"*{_md(review.recommendation.upper())}*",
        ]
        if roll_info:
            parts.append(f"→ {_md(roll_info)}")
        if review.risks:
            parts.append(f"Risk: {_md(review.risks)}")
    elif not review_skipped:
        parts += ["", "_Claude review unavailable — manual evaluation required_"]

    text = "\n".join(parts)
    return text + "\n_Source: IBKR_"


def format_assignment_alert(
    pos: PositionSnapshot,
    quote: OptionQuote,
    alerts: list[RollAlert],
    review: RollReview | None,
    *,
    review_skipped: bool = False,
) -> str:
    """Format an assignment-risk alert for Telegram MarkdownV2.

    Distinct from roll alerts: frames the decision as roll / close / let-assign
    rather than a generic trigger list. ``review_skipped`` as in ``format_roll_alert``.
    """
    right_label = pos.right.value if pos.right else "?"
    strategy = "CC" if right_label == "C" else "CSP"
    strike_str = fmt_strike(pos.strike) if pos.strike else "?"
    sym = pos.underlying or pos.symbol

    abs_delta = abs(quote.delta) if quote.delta is not None else None
    dte_str = str(alerts[0].dte) if alerts and alerts[0].dte is not None else "?"

    parts: list[str] = [
        f"🔴 *Assignment Risk — {_md(sym)} {_md(strategy)} \\${_md(strike_str)}*",
        f"\\|Δ\\| {_md(f'{abs_delta:.2f}') if abs_delta is not None else '?'} · DTE {_md(dte_str)}",
        "",
        "*Actions to consider:*",
        "• Roll out\\-and\\-up to a later expiry",
        "• Buy to close \\(take the loss\\)",
        "• Let assignment proceed \\(accept stock\\)",
    ]

    if review:
        parts += [
            "",
            "*── Claude ──*",
            f"*{_md(review.recommendation.upper())}*",
        ]
        if review.roll_target or review.rationale:
            parts.append(f"→ {_md(review.roll_target or review.rationale or '')}")
        if review.risks:
            parts.append(f"Risk: {_md(review.risks)}")
    elif not review_skipped:
        parts += ["", "_Claude review unavailable — manual evaluation required_"]

    text = "\n".join(parts)
    return text + "\n_Source: IBKR_"


def format_pending_approvals(pending: list[dict]) -> str:
    """Format a list of pending approvals for Telegram MarkdownV2.

    Each dict should have: underlying, strategy, right, strike, expiry,
    blended_score, expires_at (datetime | None).
    """
    count = len(pending)
    if count == 0:
        return "*Pending Approvals*\n\n_No pending approvals\\._"

    parts = [f"*Pending Approvals \\({_md(str(count))}\\)*", ""]

    now = datetime.now(UTC)
    for i, item in enumerate(pending, 1):
        underlying = item.get("underlying", "?")
        strategy = item.get("strategy", "?")
        right = item.get("right", "?")
        strike = item.get("strike", 0.0)
        expiry = item.get("expiry")
        score = item.get("blended_score", 0.0)
        expires_at = item.get("expires_at")

        strategy_label = strategy.replace("_", " ").title() if strategy else "?"
        right_label = "Call" if right == "C" else "Put"
        expiry_str = f" · {expiry}" if expiry else ""

        expires_str = ""
        if expires_at is not None:
            aware = expires_at.replace(tzinfo=UTC) if expires_at.tzinfo is None else expires_at
            mins_left = int((aware - now).total_seconds() / 60)
            if mins_left > 0:
                expires_str = f"expires in {mins_left}m"
            else:
                expires_str = "expired"

        parts.append(
            f"*{_md(str(i))}\\.* {_md(underlying)} {_md(strategy_label)}"
            f" \\${_md(fmt_strike(strike))} {_md(right_label)}{_md(expiry_str)}"
        )
        meta_parts = [f"Score {_md(f'{score:.1f}')}"]
        if expires_str:
            meta_parts.append(_md(expires_str))
        parts.append(f"   _{' · '.join(meta_parts)}_")

    text = "\n".join(parts)
    return text


def format_fills_history(fills: list[dict]) -> str:
    """Format recent fills for Telegram MarkdownV2.

    Each dict should have: filled_at, underlying, strategy, right, strike,
    expiry, filled_qty, avg_price, action ('SELL'|'BUY'), is_live (bool).
    """
    if not fills:
        return "*Recent Fills*\n\n_No fills in the last 7 days\\._"

    parts = [f"*Recent Fills \\({_md(str(len(fills)))}\\)*", ""]

    for item in fills:
        filled_at: datetime = item.get("filled_at", datetime.now(UTC))
        underlying = item.get("underlying", "?")
        strategy = item.get("strategy", "?")
        right = item.get("right", "?")
        strike = item.get("strike", 0.0)
        filled_qty = item.get("filled_qty", 0.0)
        avg_price = item.get("avg_price", 0.0)
        action = item.get("action", "SELL")
        is_live = item.get("is_live", False)

        right_label = "C" if right == "C" else "P"
        date_str = filled_at.strftime("%b %d")
        total = avg_price * filled_qty * 100
        credit_str = _pnl(total) if action == "SELL" else f"-${total:,.0f}"
        live_tag = " 🔴" if is_live else ""

        strategy_short = (
            "CC" if "covered" in strategy else "CSP" if "put" in strategy else strategy[:4].upper()
        )

        parts.append(
            f"{_md(date_str)}  *{_md(underlying)}* {_md(strategy_short)}"
            f" \\${_md(fmt_strike(strike))}{_md(right_label)}"
            f"  {_md(str(int(filled_qty)))}× @ \\${_md(f'{avg_price:.2f}')}"
            f"  _{_md(credit_str)}{_md(live_tag)}_"
        )

    text = "\n".join(parts)
    return text


def format_campaigns(campaigns: list[dict]) -> str:
    """MarkdownV2 summary of wheel-strategy campaigns (C6).

    Each dict should have: symbol, status, opened_date, closed_date, leg_count,
    total_premium_collected, total_debit_paid, net_premium, assigned,
    adjusted_cost_basis, realized_stock_pnl.
    """
    if not campaigns:
        return (
            "*Campaigns*\n\n_No campaigns recorded yet\\. "
            "Campaigns open automatically when the first option fill is recorded for a symbol\\._"
        )

    parts = [f"*Campaigns \\({_md(str(len(campaigns)))}\\)*", ""]

    for c in campaigns:
        symbol = c.get("symbol", "?")
        status = c.get("status", "open")
        opened = c.get("opened_date")
        closed = c.get("closed_date")
        leg_count = c.get("leg_count", 0)
        net = c.get("net_premium", 0.0)
        collected = c.get("total_premium_collected", 0.0)
        paid = c.get("total_debit_paid", 0.0)
        assigned = c.get("assigned", False)
        acb = c.get("adjusted_cost_basis")
        stock_pnl = c.get("realized_stock_pnl")

        status_icon = "🟢" if status == "open" else "⚪"
        assigned_tag = " 📦 assigned" if assigned else ""
        opened_str = opened.strftime("%b %d") if opened else "?"
        closed_str = f" → {closed.strftime('%b %d')}" if closed else ""
        net_str = _pnl(net) if net >= 0 else f"-${abs(net):,.0f}"
        legs_label = f"{leg_count} leg{'s' if leg_count != 1 else ''}"

        parts.append(
            f"{status_icon} *{_md(symbol)}*"
            f"  {_md(opened_str)}{_md(closed_str)}"
            f"  {_md(legs_label)}{_md(assigned_tag)}"
        )
        parts.append(
            f"  Net: {_md(net_str)}  \\(\\+{_md(f'{collected:,.0f}')} \\− {_md(f'{paid:,.0f}')}\\)"
        )
        if acb is not None:
            parts.append(f"  Adj\\. cost basis: \\${_md(f'{acb:.2f}')}/sh")
        if stock_pnl is not None:
            parts.append(f"  Stock leg P&L: {_md(_pnl(stock_pnl))}")
        parts.append("")

    text = "\n".join(parts).rstrip()
    return text


# --- The risk envelope's lines (risk-envelope Task 14; spec §3.4, §3.4.7, §3.7.4) -----------


def _env_pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f}%"


def format_envelope_line(snapshot: EnvelopeSnapshot | None) -> str:
    """The envelope's daily lines as plain text: S10 gross and net beside L(t), S10 at +10 vol
    points, S20, G10, P20, T20 and S-SMH (gross / net), U_ew beside its limit, and "cash after
    every ITM put is assigned" (E11). Labels stored IV as such (§3.4.1: the display may use
    stored IV only labelled). Unknown values read ``n/a``, never 0."""
    if snapshot is None:
        return "Envelope: no measurement yet"
    r = snapshot.result
    iv = "live IV" if snapshot.source == "live" else "stored IV"
    mode = {
        "record": "record: not enforced yet",
        "on": "on: enforced",
        "off": "off",
    }.get(snapshot.enforce, snapshot.enforce)
    uew_lim = "n/a" if snapshot.uew_limit is None else f"{snapshot.uew_limit:.2f}"
    lines = [
        f"Envelope ({iv}, {mode}){'' if snapshot.measured else ' UNMEASURED'}",
        f"S10   {_env_pct(r.s10)} gross · {_env_pct(r.s10_net)} net · L(t) {_env_pct(snapshot.s10_limit)}",
        f"S10+10v {_env_pct(r.s10_vol10)} · S20 {_env_pct(r.s20)} / {_env_pct(r.s20_net)}",
        f"G10 {_env_pct(r.g10)} / {_env_pct(r.g10_net)} · P20 {_env_pct(r.p20)} / {_env_pct(r.p20_net)}",
        f"T20 {_env_pct(r.t20)} / {_env_pct(r.t20_net)} · S-SMH {_env_pct(r.s_smh)} / {_env_pct(r.s_smh_net)}",
        f"U_ew  {r.uew:.2f} · limit {uew_lim}",
    ]
    if snapshot.t20_limit is not None:
        lines.append(f"T20 limit {_env_pct(snapshot.t20_limit)} (t20_limit on)")
    cash = snapshot.cash_after_itm
    lines.append(
        "Cash after every ITM put is assigned: " + ("n/a" if cash is None else f"${cash:,.0f}")
    )
    if r.unmeasured:
        lines.append(f"Unmeasured: {', '.join(r.unmeasured)}")
    return "\n".join(lines)


def format_les_line(signal: LesSignal | None, *, index: str, osc: float | None = None) -> str:
    """One Leveraged Entry Signal line (Task 10a, ruling L1-L4): trend, pullback, the breadth
    washout and its oscillator reading, the tier. Record only: nothing trades on it yet."""
    if signal is None:
        return f"LES {index}: no signal recorded"
    when = f" ({signal.asof:%d %b})" if signal.asof else ""
    trend = (
        "TREND BREAK" if signal.trend_break else ("trend up" if signal.trend_up else "below trend")
    )
    breadth = "n/a" if osc is None else f"{osc:+.1f}"
    return (
        f"LES {signal.index}{when}: {trend} · pullback {'yes' if signal.pullback else 'no'}"
        f" · washout {'yes' if signal.washout else 'no'} · breadth {breadth}"
        f" · tier {signal.tier_pct:.1f}%"
    )


def format_envelope_section(snapshot: EnvelopeSnapshot | None, les_lines: list[str]) -> str:
    """The EOD message's envelope section, MarkdownV2: a header and one monospace block (inside
    a code block only a backtick and a backslash need escaping)."""
    body = "\n".join([format_envelope_line(snapshot), *les_lines])
    body = body.replace("\\", "\\\\").replace("`", "\\`")
    return "\n".join(["*Risk envelope*", "```", body, "```"])


def format_manual_buy_line(
    before: ShockResult,
    after: ShockResult,
    symbol: str,
    qty: float,
    *,
    s10_limit: float | None = None,
    uew_limit: float | None = None,
    limit_label: str = "tomorrow's L(t)",
) -> str:
    """E13 / spec §3.7.4: a stock buy the system did not place (a TWS order), with S10 and U_ew
    before and after and the headroom against the next session's limit. Display only: the system
    never gates a manual order."""
    lines = [
        f"Manual buy seen: {symbol} +{qty:,.0f} shares (not placed by the system; nothing is gated).",
        f"S10 {_env_pct(before.s10)} -> {_env_pct(after.s10)} (gross; net "
        f"{_env_pct(before.s10_net)} -> {_env_pct(after.s10_net)})",
        f"U_ew {before.uew:.2f} -> {after.uew:.2f}",
    ]
    if s10_limit is None or uew_limit is None:
        lines.append(f"Headroom against {limit_label}: n/a")
    else:
        lines.append(
            f"Headroom against {limit_label} (S10 {s10_limit:.1f}%, U_ew {uew_limit:.2f}): "
            f"S10 {s10_limit - after.s10:+.1f} pts, U_ew {uew_limit - after.uew:+.2f}"
        )
    if after.unmeasured:
        lines.append(f"Unmeasured: {', '.join(after.unmeasured)}")
    return "\n".join(lines)


def _disc_pair(numbers: dict, key: str, *, pct: bool, limit: str = "") -> str:
    before, after = numbers.get(f"{key}_before"), numbers.get(f"{key}_after")
    if before is None or after is None:
        return "not measured"
    digits = 1 if pct else 2

    def fmt(v: float) -> str:
        shown = round(v, digits) + 0.0  # a loss of nothing reads 0.0, never -0.0
        return f"{shown:.{digits}f}%" if pct else f"{shown:.{digits}f}"

    return f"{fmt(before)} → {fmt(after)}{limit}"


def format_discretionary_card(
    *,
    intent_id: int,
    side: str,
    symbol: str,
    qty: int,
    mid: float | None,
    numbers: dict,
    reasons: list[str],
    status: str,
    over_budget: bool,
    s10_target2_pct: float = 10.0,
    ttl_minutes: int = 10,
) -> str:
    """The card of an operator ``/buy`` or ``/sell`` (Run 2 foundations Task 22; rulings R-E1,
    R-E2): what would be sent, S10, S20, U_ew and T20 before and after beside L(t) (a buy; a sell
    lowers risk and meets no budget), the budget left, and how to send it. Plain text. A refused
    intent says why and offers nothing; over the budget it names ``/buyreason``."""
    kind = "buy" if side.upper() == "BUY" else "sell"
    lines = [f"Manual {kind}: {side.upper()} {qty} {symbol} (intent {intent_id}, tap-only)"]
    if status == "refused":
        why = ", ".join(
            f"{_REJECT_REASON_LABELS.get(r, r)} ({r})" if r in _REJECT_REASON_LABELS else r
            for r in reasons
        )
        return "\n".join([*lines, f"Refused: {why}. Nothing was sent."])
    if mid is not None:
        lines.append(f"Limit at the mid, ${mid:,.2f} on a fresh quote; it is re-gated when sent.")
    if kind == "sell":
        lines.append("A sale lowers risk, so there is no budget test and no reason is needed.")
    elif numbers:
        s10_limit, uew_limit, s20_limit = (
            numbers.get("s10_limit"),
            numbers.get("uew_limit"),
            numbers.get("s20_limit"),
        )
        t20_limit = numbers.get("t20_limit")
        lines += [
            "S10 " + _disc_pair(numbers, "s10", pct=True, limit=f" (L(t) {_env_pct(s10_limit)})"),
            "S20 "
            + _disc_pair(
                numbers,
                "s20",
                pct=True,
                limit=" (no limit)" if s20_limit is None else f" (limit {s20_limit:.1f}%)",
            ),
            "U_ew "
            + _disc_pair(
                numbers,
                "uew",
                pct=False,
                limit="" if uew_limit is None else f" (L(t) {uew_limit:.2f})",
            ),
            "T20 "
            + _disc_pair(
                numbers,
                "t20",
                pct=True,
                limit=" (no limit)" if t20_limit is None else f" (limit {t20_limit:.1f}%)",
            ),
        ]
        left_b, left_a = numbers.get("budget_left_before"), numbers.get("budget_left_after")
        if left_b is None or left_a is None:
            lines.append("Discretionary budget: not measured")
        else:
            lines.append(f"Discretionary: budget left {left_b:.1f} → {left_a:.1f} pts")
        budget = numbers.get("budget", 5.0)
        lines.append(
            f"At the {s10_target2_pct:g}% second target the budget stays {budget:g} points, "
            f"so the system's own room shrinks to {s10_target2_pct - budget:g}."
        )
    if over_budget:
        lines.append(
            f"Over the budget: reply /buyreason {intent_id} <reason> "
            "(at least 10 characters) to send it."
        )
    else:
        lines.append(f"Tap Send to place it, or Cancel. It expires in {ttl_minutes} minutes.")
    return "\n".join(lines)


_REPAIR_TITLES = {
    "cc_overlay": "Repair: covered-call overlay",
    "stop_adding": "Repair: stop adding",
    "trim": "Repair: trim",
    "delever": "Repair: de-lever",
}


def format_repair_proposal(p: RepairProposal, *, must_answer: float | None = None) -> str:
    """A tap-only book-repair card (risk-envelope Task 30; spec §3.7 item 2): what it does, and
    S10_gross and U_ew before and after it beside today's L(t). Plain text. Nothing is sent until
    a human taps Approve; a tapped order is gated by the Rules Engine at decision and send time
    on a fresh quote.

    *must_answer* (the flows-adjusted drawdown in percent, P5 (b), Run 2 foundations Task 19) marks
    the card an escalation's must-answer: it is re-posted every session until Approve, Reject or
    ``/hold <id> <reason>`` answers it."""
    limits = (
        f"L(t): S10 {p.s10_limit:.1f}%, U_ew {p.uew_limit:.2f}"
        if p.s10_limit is not None and p.uew_limit is not None
        else "L(t): not measured"
    )
    lines = [
        f"{_REPAIR_TITLES.get(p.kind, 'Repair')}: {p.symbol} (tap-only)",
        p.detail,
        f"S10 {_env_pct(p.s10_before)} -> {_env_pct(p.s10_after)} (gross)",
        f"U_ew {p.uew_before:.2f} -> {p.uew_after:.2f}",
        limits,
        "Nothing is sent unless you approve; an approved order is re-gated on a fresh quote.",
    ]
    if must_answer is not None:
        lines = [
            f"Must answer: escalation at {must_answer:.1f}%",
            *lines,
            f"Approve, Reject, or Hold: send /hold {p.id} <your reason>.",
        ]
    return "\n".join(lines)
