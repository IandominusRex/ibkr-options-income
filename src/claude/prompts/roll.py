"""Build the focused roll prompt sent to `claude -p` when a trigger fires."""

from __future__ import annotations

from datetime import date

from src.common.schemas import OptionQuote, PositionSnapshot, RollAlert

# Prompt version, bumped by hand with any edit to the prompt below (a test pins the format:
# ``YYYY-MM-DD.N``).
PROMPT_VERSION = "2026-11-25.1"


def _num(value: float | None, fmt: str) -> str:
    return "n/a" if value is None else fmt.format(value)


def _money(value: float | None, *, suffix: str = "") -> str:
    return "n/a" if value is None else f"${value:,.2f}{suffix}"


def _signed_money(value: float | None) -> str:
    """Whole dollars with the sign in front of the ``$`` (``-$340``, ``+$50``)."""
    if value is None:
        return "n/a"
    return f"{'-' if value < 0 else '+'}${abs(value):,.0f}"


def build_roll_prompt(
    alert: RollAlert,
    pos: PositionSnapshot,
    quote: OptionQuote,
    *,
    proposal: str | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    fact_block: str | None = None,
    spot: float | None = None,
    entry_credit: float | None = None,
    unrealised: float | None = None,
    basis: float | None = None,
    next_earnings: date | None = None,
) -> str:
    """Return the prompt string for a single-position roll/hold/close decision.

    *proposal* (2026-10-11) is the deterministic roll policy's decision for this position.
    When given, the reviewer is told it may only agree or disagree with it and explain — it
    cannot change the proposal, which the Rules Engine and the operator's tap alone control.
    *picture_block* is the shared market picture, pre-rendered (``picture_context``): context for
    judging the proposal in today's market, never a way to change it. *dossier_block* is the
    rolled name's full dossier note (``dossier_context``): its situation, the same way.
    *value_block* is the value book's note on the rolled name (``value_context``), context only.
    *fact_block* is the fact layer for the rolled name (``fact_context.roll_context().text``,
    Mastermind B1 Task 15): the BOOK, MARKET STATE, EVENTS, NAMES and TRACK RECORD blocks with
    their citable ids; shown before the system proposal. Empty (facts off, or the local reviewer)
    leaves the prompt as it was.
    The position block also shows what the reviewer needs to judge it (Run 2 foundations Task 27,
    ruling R-F4), each ``n/a`` when unknown, never zero: *spot* (the underlying's price; the live
    quote's when not given), *entry_credit* (per share, from the opening fill), *unrealised*
    (dollars; the snapshot's when not given), *basis* (the wheel-adjusted per-share cost basis,
    shown for a covered call only) and *next_earnings*. ``Delta now`` is the live delta.
    """
    right_label = pos.right.value if pos.right else "?"
    strategy = "Covered Call" if right_label == "C" else "Cash-Secured Put"

    lines: list[str] = [
        "You are a disciplined options income strategist. A trigger has fired on an open "
        f"short {strategy} position. Evaluate whether to roll, hold, or close.",
        "",
    ]
    lines += [
        "=== POSITION ===",
        f"Symbol:     {pos.symbol}",
        f"Underlying: {pos.underlying}  ({right_label})",
    ]
    if pos.strike is not None:
        lines.append(f"Strike:     ${pos.strike:.2f}")
    if pos.expiry is not None:
        lines.append(f"Expiry:     {pos.expiry}")
    delta_now = quote.delta if quote.delta is not None else pos.delta
    lines.append(f"Delta now:  {_num(delta_now, '{:.3f}')}")
    lines.append(f"Qty:        {pos.position:.0f} contracts")
    shown_spot = spot if spot is not None else quote.underlying_price
    shown_pnl = unrealised if unrealised is not None else pos.unrealized_pnl
    lines.append(f"Spot:        {_money(shown_spot)}")
    lines.append(f"Entry credit: {_money(entry_credit, suffix=' per share')}")
    lines.append(f"Unrealised:   {_signed_money(shown_pnl)}")
    if right_label == "C":
        lines.append(f"Basis:       {_money(basis, suffix=' per share (wheel-adjusted)')}")
    lines.append(f"Next earnings: {next_earnings.isoformat() if next_earnings else 'n/a'}")

    lines += [
        "",
        "=== TRIGGER ===",
        f"Type:   {alert.trigger}",
        f"Detail: {alert.detail}",
    ]

    lines += [
        "",
        "=== LIVE QUOTE ===",
    ]
    if quote.bid is not None and quote.ask is not None:
        lines.append(f"Bid/Ask:  ${quote.bid:.4f} / ${quote.ask:.4f}  (mid ${quote.mid:.4f})")
    if quote.delta is not None:
        lines.append(f"Delta:    {quote.delta:.3f}")
    if quote.iv is not None:
        lines.append(f"IV:       {quote.iv:.2%}")
    if quote.theta is not None:
        lines.append(f"Theta:    {quote.theta:.4f}")
    lines.append(f"DTE:      {quote.dte}")

    if picture_block:
        lines += ["", picture_block]

    if dossier_block:
        lines += ["", dossier_block]

    if value_block:
        lines += ["", value_block]

    if fact_block:
        lines += ["", fact_block]

    if proposal:
        lines += [
            "",
            "=== SYSTEM PROPOSAL ===",
            proposal,
            "This is the deterministic roll policy's decision. You may not change it — say "
            "whether you agree (recommendation matching it) or disagree, and why.",
        ]

    # The structured answer (Mastermind B1 Task 16, R-E3): a stance against the proposal and the
    # fact ids relied on. Only asked for with the fact layer in the prompt, so with facts off (or
    # the local reviewer) the schema reads as it did before.
    stance_line = (
        ['  "stance": "<agree | disagree> with the system proposal",']
        if fact_block and proposal
        else []
    )
    evidence_line = (
        ['  "evidence": ["<BK#/MK#/EV#/NM#/TR# id you relied on>", ...],'] if fact_block else []
    )
    lines += [
        "",
        "=== YOUR TASK ===",
        "Recommend roll, hold, or close. Return a single JSON object — no prose, "
        "no markdown fences.",
        "",
        "Schema (all fields required):",
        "{",
        f'  "position_symbol": "{pos.symbol}",',
        '  "recommendation": "<roll | hold | close>",',
        '  "roll_target": "<e.g. roll to $195 Aug 15 CC at 0.28 delta — or empty string if hold/close>",',
        '  "rationale": "<2-3 sentences explaining the decision>",',
        '  "risks": "<2-3 sentences on key risks>",',
        *stance_line,
        *evidence_line,
        '  "confidence": <float 0.0-1.0>',
        "}",
        "",
        "Return ONLY the JSON object.",
    ]

    return "\n".join(lines)
