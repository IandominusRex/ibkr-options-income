"""Claude's view: one slim ``claude -p`` call (no tools, run outside the repo), never Ollama.

Claude is shown only what Python computed: symbols the exchange lists, counts of people and market
figures. **No forum text reaches it**, so a post cannot instruct it. Its reply is validated: a
missing, unreadable or out-of-set verdict means there is no Claude view for that name and Python's
verdict stands alone, and a sentence holding a number the facts do not carry is removed.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from pathlib import Path

from src.claude.cli import is_usage_limit, run_claude
from src.common.config import get_config
from src.common.fact_types import Fact
from src.common.grounding import extract_numbers, ground_text
from src.community.schemas import ClaudeView, TickerReport, Verdict
from src.community.verdict import Rules

log = logging.getLogger(__name__)

_MAX_REASON = 400


def _intro(rules: Rules) -> str:
    return f"""You are giving a second opinion on stocks and funds picked up for this week's check: \
found by a market screen of large US names, named in pages the reader saved, or that people in \
options-selling forums say they are selling puts or covered calls on. Each says which. The reader \
sells cash-secured puts on names they would be glad to own, then covered calls if they are \
assigned. They add names to their own list by hand. You trade nothing.

Give each name one verdict:
ADD = worth adding to the names they sell puts on (if already listed: still belongs)
WATCH = interesting, but not yet
SKIP = not worth it
TOO_RISKY = being assigned and stuck with it is too big a risk

Their rules: one put should tie up at most {rules.name_cap_pct:.0f}% of the account \
({rules.large_cap_pct:.0f}% at the very most); the option's buy/sell gap at most \
{rules.max_spread_pct:.0f}% of its price; open interest at least {rules.min_open_interest}; \
implied volatility at least {rules.min_iv_rv:.2f} times realised; no new puts within \
{rules.earnings_blackout_days} days of earnings. They sell no puts on leveraged funds except under \
a separate rule of their own for deep falls. Forum popularity can be hype or pumping and is not a \
reason to add anything. When option figures are missing they could not be read this time: judge \
the company, and do not count the gap against it.

Reply with this JSON and nothing else, one entry per name:
{{"tickers": [{{"symbol": "XYZ", "verdict": "ADD|WATCH|SKIP|TOO_RISKY", "reason": "one or two \
plain sentences, under 240 characters"}}]}}
In a reason, write no number that is not in that name's data.

DATA (computed by code from public market data):
"""


def _lines(row: TickerReport) -> list[str]:
    t, f = row.tally, row.facts
    kind = "fund" if f.is_etf else "stock"
    group = ", ".join(x for x in (f.sector, f.industry, f.category) if x)
    lines = [f"{f.name} ({kind}{'; ' + group if group else ''})"]
    if row.from_screen:
        lines.append("found by a market screen (liquid and not too volatile)")
    if row.pasted_pages:
        lines.append(
            f"named as being sold on {row.pasted_pages} page(s) saved by the reader "
            f"({', '.join(row.pasted_kinds)})"
        )
    if t.people or not (row.from_screen or row.pasted_pages):
        lines.append(
            f"people this week: {t.put_people} selling puts, {t.call_people} selling covered "
            f"calls, {t.wheel_people} running the wheel, {t.people} mentioning it"
        )
    price = []
    if f.price is not None:
        price.append(f"share price ${f.price:,.2f}")
    if f.market_cap is not None:
        price.append(f"market value ${f.market_cap / 1e9:,.1f}B")
    if f.dollar_volume is not None:
        price.append(f"shares traded a day ${f.dollar_volume / 1e6:,.0f}M")
    swing = []
    if f.realized_vol_pct is not None:
        swing.append(f"realised volatility {f.realized_vol_pct:.0f}% a year")
    if f.max_daily_move_pct is not None:
        swing.append(f"biggest one-day move in 60 days {f.max_daily_move_pct:.0f}%")
    if f.below_high_pct is not None:
        swing.append(f"{f.below_high_pct:.0f}% below its 1-year high")
    option = []
    if f.put_strike is not None and f.dte is not None:
        option.append(f"put looked at: strike ${f.put_strike:,.2f}, {f.dte} days")
    if f.iv_pct is not None:
        option.append(f"implied volatility {f.iv_pct:.0f}%")
    if f.iv_rv is not None:
        option.append(f"{f.iv_rv:.2f} times realised")
    if f.spread_pct is not None:
        option.append(f"buy/sell gap {f.spread_pct:.1f}% of its price")
    if f.open_interest is not None and f.spread_pct is not None:
        option.append(f"open interest {f.open_interest}")
    cash = []
    if f.collateral_usd is not None:
        cash.append(f"one put ties up ${f.collateral_usd:,.0f}")
    if f.collateral_pct is not None:
        share = "under 1" if f.collateral_pct < 1 else f"{f.collateral_pct:.0f}"
        cash.append(f"that is {share}% of the account")
    lines += ["; ".join(part) for part in (price, swing, option, cash) if part]
    if f.days_to_earnings is not None:
        lines.append(f"next earnings in {f.days_to_earnings} days")
    if f.leveraged:
        lines.append("it is a leveraged or inverse fund")
    if row.reserved:
        lines.append("reserved for another strategy of theirs: puts on it cannot be added")
    if row.universe_lists:
        lines.append("already on their lists: " + ", ".join(row.universe_lists))
    if f.notes:
        lines.append("not measured: " + "; ".join(f.notes))
    return lines


def build_prompt(
    rows: Sequence[TickerReport], rules: Rules
) -> tuple[str, dict[str, dict[str, Fact]]]:
    """The prompt, and the numbers each name's reason may use."""
    intro = _intro(rules)
    limits = tuple(v for v, _, _ in extract_numbers(intro))
    blocks, facts = [], {}
    for row in rows:
        symbol = row.facts.symbol
        lines = _lines(row)
        values = limits + tuple(v for line in lines for v, _, _ in extract_numbers(line))
        facts[symbol] = {symbol: Fact(key=symbol, text=symbol, values=values)}
        blocks.append(f"=== {symbol} ===\n" + "\n".join(lines))
    return intro + "\n\n".join(blocks) + "\n", facts


def parse_reply(text: str, symbols: set[str]) -> dict[str, tuple[Verdict, str]]:
    """``{symbol: (verdict, reason)}`` for the names asked about with a verdict from the set."""
    start, end = text.find("{"), text.rfind("}")
    if not 0 <= start < end:
        return {}
    try:
        items = json.loads(text[start : end + 1])["tickers"]
    except (ValueError, KeyError, TypeError):
        return {}
    out: dict[str, tuple[Verdict, str]] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol", "")).strip().upper()
        verdict = str(item.get("verdict", "")).strip().upper()
        if symbol not in symbols or symbol in out or verdict not in Verdict.__members__:
            continue
        reason = item.get("reason")
        out[symbol] = (Verdict(verdict), reason if isinstance(reason, str) else "")
    return out


def _ground(verdict: Verdict, reason: str, facts: dict[str, Fact]) -> ClaudeView:
    # tighter than the helper's 2%: a reason may only repeat a figure, and with many figures shown
    # a loose match would let an invented one through
    grounded = ground_text(" ".join(reason.split())[:_MAX_REASON], [], facts, rel_tol=0.005)
    return ClaudeView(verdict=verdict, reason=grounded.text, sentences_removed=grounded.dropped)


def ask(rows: Sequence[TickerReport], rules: Rules) -> tuple[dict[str, ClaudeView], str]:
    """Claude's views and one line saying what happened. Never raises for a CLI failure."""
    cfg = get_config()
    mine = cfg.community.claude
    if not mine.enabled or not cfg.claude.enabled:
        return {}, "no view this week: Claude is turned off"
    if not rows:
        return {}, "not asked: there were no names to look at"
    prompt, facts = build_prompt(rows, rules)
    result = asyncio.run(
        run_claude(
            prompt,
            cli_command=cfg.claude.cli_command,
            model=mine.model or cfg.claude.model,
            effort=mine.effort,
            timeout_seconds=mine.timeout_seconds,
            cwd=Path(mine.workdir).expanduser(),
            disallowed_tools=cfg.claude.disallowed_tools,
            slim=True,
            usage_kind="community",
        )
    )
    if result.text is None:
        if is_usage_limit(result.raw):
            why = "the plan's usage limit was reached"
        else:
            why = {
                "cli_missing": "the claude command was not found",
                "timeout": "it did not answer in time",
            }.get(result.error or "", "the claude command failed")
        return {}, f"no view this week: {why}"
    parsed = parse_reply(result.text, set(facts))
    if not parsed:
        return {}, "no view this week: the reply could not be read"
    views = {s: _ground(v, reason, facts[s]) for s, (v, reason) in parsed.items()}
    removed = sum(v.sentences_removed for v in views.values())
    status = f"views for {len(views)} of {len(rows)} names"
    if removed:
        status += f"; {removed} sentence(s) with a number not in the data were removed"
    return views, status
