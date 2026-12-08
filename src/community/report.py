"""The markdown report and the short Telegram summary, in plain language. Pure text building."""

from __future__ import annotations

from collections.abc import Sequence

from src.community.schemas import ScanReport, TickerReport, Verdict

_WORDS = {
    Verdict.ADD: "add",
    Verdict.WATCH: "watch",
    Verdict.SKIP: "skip",
    Verdict.TOO_RISKY: "too risky",
}


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "/")


def _word(row: TickerReport, verdict: Verdict) -> str:
    """For a name already listed, "add" reads as "keep"."""
    return "keep" if verdict is Verdict.ADD and row.universe_lists else _WORDS[verdict]


def _claude(row: TickerReport) -> str:
    return _word(row, row.claude.verdict) if row.claude else "no view"


def _share(pct: float) -> str:
    return "under 1%" if pct < 1 else f"{pct:.0f}%"


def _who(row: TickerReport) -> str:
    t = row.tally
    return f"{t.put_people} / {t.call_people}" + (
        f" (+{t.wheel_people} wheel)" if t.wheel_people else ""
    )


def _name(row: TickerReport) -> str:
    marks = ("new" if row.new_this_week else "", "typed in" if row.added_by_you else "")
    extra = ", ".join(m for m in marks if m)
    return f"**{row.facts.symbol}**" + (f" ({extra})" if extra else "")


def _table(rows: Sequence[TickerReport], *, add_to: bool = False) -> list[str]:
    head = [
        "Name",
        "Company",
        "People selling puts / calls",
        "Code says",
        "Claude says",
        "Why (code)",
    ]
    if add_to:
        head.append("Where it would go")
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        cells = [
            _name(row),
            _cell(row.facts.name),
            _who(row),
            _word(row, row.baseline.verdict),
            _claude(row),
            _cell("; ".join(row.baseline.reasons[:2])),
        ]
        if add_to:
            lists = " + ".join(row.suggested_lists) or "-"
            cells.append(f"{lists}, sector `{row.suggested_sector}`")
        out.append("| " + " | ".join(cells) + " |")
    return out


class Groups:
    """The report's sections. A name is "worth considering" only when the code says ADD and Claude
    does not disagree; a name only one of them would add is listed as a disagreement."""

    def __init__(self, rows: Sequence[TickerReport]) -> None:
        new = [r for r in rows if not r.universe_lists]
        self.mine = [r for r in rows if r.universe_lists]
        self.consider = [
            r
            for r in new
            if r.baseline.verdict is Verdict.ADD
            and (r.claude is None or r.claude.verdict is Verdict.ADD)
        ]
        self.differ = [
            r
            for r in new
            if r.claude is not None
            and (r.baseline.verdict is Verdict.ADD) != (r.claude.verdict is Verdict.ADD)
        ]
        rest = [r for r in new if r not in self.consider and r not in self.differ]
        self.watch = [r for r in rest if r.baseline.verdict is Verdict.WATCH]
        self.skip = [r for r in rest if r.baseline.verdict is Verdict.SKIP]
        self.risky = [r for r in rest if r.baseline.verdict is Verdict.TOO_RISKY]


def _money(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:,.1f} billion"
    return f"${value / 1e6:,.0f} million"


def _detail(row: TickerReport) -> list[str]:
    f, t = row.facts, row.tally
    out = [f"### {f.symbol}: {_cell(f.name)}", ""]
    reasons = "; ".join(row.baseline.reasons)
    code = f"- **Code: {_word(row, row.baseline.verdict)}.** {reasons}."
    out.append(code)
    if row.claude:
        why = row.claude.reason or "(its reason was dropped: it used a number not in the data)"
        out.append(f"- **Claude: {_claude(row)}.** {_cell(why)}")
    else:
        out.append("- **Claude:** no view.")
    for note in row.baseline.notes:
        out.append(f"- Note: {note}.")
    out.append(
        f"- People: {t.put_people} selling puts, {t.call_people} selling covered calls, "
        f"{t.wheel_people} wheeling, {t.people} mentioned it ({', '.join(t.sources) or 'none'})."
    )
    facts = []
    if f.price is not None:
        facts.append(f"price ${f.price:,.2f}")
    if f.market_cap is not None:
        facts.append(f"market value {_money(f.market_cap)}")
    if f.dollar_volume is not None:
        facts.append(f"{_money(f.dollar_volume)} of shares traded a day")
    if f.realized_vol_pct is not None:
        facts.append(f"swings {f.realized_vol_pct:.0f}% a year")
    if f.max_daily_move_pct is not None:
        facts.append(f"biggest recent day {f.max_daily_move_pct:.0f}%")
    if f.below_high_pct is not None:
        facts.append(f"{f.below_high_pct:.0f}% below the 1-year high")
    if f.days_to_earnings is not None:
        facts.append(f"earnings in {f.days_to_earnings} days")
    if facts:
        out.append("- Shares: " + ", ".join(facts) + ".")
    option = []
    if f.put_strike is not None and f.expiry is not None:
        option.append(f"${f.put_strike:,.2f} put expiring {f.expiry:%d %b}")
    if f.iv_pct is not None:
        option.append(f"implied volatility {f.iv_pct:.0f}%")
    if f.iv_rv is not None:
        option.append(f"{f.iv_rv:.2f}x what it actually moves")
    if f.spread_pct is not None:
        option.append(f"buy/sell gap {f.spread_pct:.1f}%")
        if f.open_interest is not None:
            option.append(f"open interest {f.open_interest:,}")
    if f.collateral_usd is not None:
        cash = f"one put ties up ${f.collateral_usd:,.0f}"
        if f.collateral_pct is not None:
            cash += f" ({_share(f.collateral_pct)} of the account)"
        option.append(cash)
    if option:
        out.append("- Option: " + ", ".join(option) + ".")
    if f.notes:
        out.append("- Could not measure: " + "; ".join(f.notes) + ".")
    return [*out, ""]


def render_markdown(report: ScanReport) -> str:
    g = Groups(report.tickers)
    out = [
        f"# Community scan, week to {report.day:%A %d %B %Y}",
        "",
        "What people in options-selling places said they were selling, checked by code, with "
        f"Claude's view. Posts from {report.since:%d %b} to {report.generated_at:%d %b}.",
        "**Nothing was changed.** To add a name, edit `config/universe.yaml` yourself.",
        "",
        f"- Claude: {report.claude_status}.",
    ]
    out += [f"- {note}" for note in report.notes]
    out += ["", "## Worth considering", ""]
    out += _table(g.consider, add_to=True) if g.consider else ["No new name passed this week."]
    for title, rows, add_to in (
        ("Code and Claude disagree", g.differ, True),
        ("Watch", g.watch, False),
        ("Skip", g.skip, False),
        ("Too volatile or risky", g.risky, False),
        ("Already in your universe", g.mine, False),
    ):
        if rows:
            out += ["", f"## {title}", "", *_table(rows, add_to=add_to)]
    if report.below_bar:
        listed = ", ".join(f"{t.symbol} ({t.selling_people})" for t in report.below_bar)
        out += ["", "## Too few people to check", "", f"Name (people selling it): {listed}."]
    out += ["", "## Where this came from", "", "| Source | Result | Posts read |", "|---|---|---|"]
    for s in report.sources:
        result = s.status + (f": {s.note}" if s.note else "")
        out.append(f"| {_cell(s.name)} | {_cell(result)} | {s.posts} |")
    if report.tickers:
        out += ["", "## Each name", ""]
        for row in report.tickers:
            out += _detail(row)
    out += [
        "",
        "## How to read this",
        "",
        "- A name being popular is not a reason to own it. Forum posts can be hype or pumping.",
        "- People are counted once each; the same text posted by many accounts counts once.",
        "- Which tickers a post means is worked out by simple rules, so some will be missed or wrong.",
        "- Market figures are free delayed data (Yahoo), not your broker's quotes.",
        "- Claude saw only the figures and counts above, never the posts. Its view of a company "
        "comes from its own training and may be out of date.",
        "- Check the sector tag and the list before adding anything by hand.",
    ]
    return "\n".join(out) + "\n"


def _symbols(rows: Sequence[TickerReport], limit: int = 8) -> str:
    names = ", ".join(r.facts.symbol for r in rows[:limit])
    return names + (f" and {len(rows) - limit} more" if len(rows) > limit else "")


def telegram_summary(report: ScanReport, path: str) -> str:
    g = Groups(report.tickers)
    out = [f"Community scan, week to {report.day:%d %b}"]
    out.append(f"Worth considering: {_symbols(g.consider) if g.consider else 'none this week'}")
    if g.differ:
        pairs = ", ".join(
            f"{r.facts.symbol} (code {_WORDS[r.baseline.verdict]}, Claude {_claude(r)})"
            for r in g.differ[:6]
        )
        out.append(f"Code and Claude disagree: {pairs}")
    if g.watch:
        out.append(f"Watch: {_symbols(g.watch)}")
    if g.risky:
        out.append(f"Too risky: {_symbols(g.risky)}")
    if g.skip:
        out.append(f"Skip: {_symbols(g.skip)}")
    if g.mine:
        top = ", ".join(f"{r.facts.symbol} {r.tally.selling_people}" for r in g.mine[:6])
        out.append(f"Already yours (people selling): {top}")
    worked = [s.name for s in report.sources if s.status in ("ok", "partial") and s.posts]
    broken = [s.name for s in report.sources if s.status in ("failed", "skipped")]
    out.append("Posts came from: " + (", ".join(worked) or "nowhere this week"))
    if broken:
        out.append("Not read: " + ", ".join(broken))
    out.append(f"Claude: {report.claude_status}")
    out += report.notes[:3]
    out.append(f"Full report: {path}")
    out.append("Nothing was changed. Add names yourself.")
    return "\n".join(out)[:3900]
