"""Each name's group is stored in the run file (src/community/report.py ``assign_groups``): the group the
markdown report puts it under and the group the console's Weekly candidates page shows come from one
function. Every report here is synthetic."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from src.community import report
from src.community.schemas import (
    Baseline,
    ClaudeView,
    ScanReport,
    TickerFacts,
    TickerReport,
    TickerTally,
    Verdict,
)

DAY = date(2026, 12, 11)
WHEN = datetime(2026, 12, 11, 17, 30, tzinfo=UTC)

# heading in the markdown report -> the group stored for the names under it
HEADINGS = {
    "Worth considering": "consider",
    "Code and Claude disagree": "differ",
    "Watch": "watch",
    "Skip": "skip",
    "Too volatile or risky": "too_risky",
    "Already in your universe": "mine",
}


def _row(
    symbol: str,
    verdict: Verdict,
    claude: Verdict | None = None,
    lists: list[str] | None = None,
) -> TickerReport:
    """A synthetic ticker: only what the grouping reads is set."""
    return TickerReport(
        tally=TickerTally(symbol=symbol, put_people=2, selling_people=2, people=2, mentions=2),
        facts=TickerFacts(symbol=symbol, name=f"{symbol} Corp (synthetic)", iv_rv=1.2),
        baseline=Baseline(verdict=verdict, reasons=["passes every check"]),
        claude=ClaudeView(verdict=claude, reason="synthetic") if claude else None,
        universe_lists=lists or [],
    )


def _scan() -> ScanReport:
    return ScanReport(
        day=DAY,
        generated_at=WHEN,
        since=WHEN,
        tickers=[
            _row("AAA", Verdict.ADD, Verdict.ADD),
            _row("BBB", Verdict.ADD, Verdict.WATCH),
            _row("CCC", Verdict.WATCH),
            _row("DDD", Verdict.SKIP),
            _row("EEE", Verdict.TOO_RISKY),
            _row("FFF", Verdict.ADD, lists=["watchlist"]),
        ],
    )


def _under_headings(markdown: str) -> dict[str, set[str]]:
    """The symbols in each group's table (a table row starts ``| **SYM**``)."""
    found: dict[str, set[str]] = {group: set() for group in HEADINGS.values()}
    current: str | None = None
    for line in markdown.splitlines():
        if line.startswith("## "):
            current = HEADINGS.get(line[3:].strip())
        elif current and (m := re.match(r"\| \*\*([A-Z]+)\*\*", line)):
            found[current].add(m.group(1))
    return found


def test_every_name_gets_the_group_the_report_puts_it_in() -> None:
    grouped = report.assign_groups(_scan())
    by_symbol = {t.facts.symbol: t.group for t in grouped.tickers}
    assert by_symbol == {
        "AAA": "consider",
        "BBB": "differ",
        "CCC": "watch",
        "DDD": "skip",
        "EEE": "too_risky",
        "FFF": "mine",
    }


def test_the_input_is_not_changed() -> None:
    scan = _scan()
    report.assign_groups(scan)
    assert all(t.group is None for t in scan.tickers)


def test_the_symbols_under_each_heading_are_the_ones_with_that_group() -> None:
    grouped = report.assign_groups(_scan())
    under = _under_headings(report.render_markdown(grouped))
    for group in HEADINGS.values():
        stored = {t.facts.symbol for t in grouped.tickers if t.group == group}
        assert stored, group
        assert under[group] == stored, group


def test_a_run_file_written_before_the_field_reads_as_no_group() -> None:
    raw = _scan().model_dump(mode="json")
    for ticker in raw["tickers"]:
        ticker.pop("group", None)
    old = ScanReport.model_validate(raw)
    assert all(t.group is None for t in old.tickers)


def test_the_group_survives_the_run_file() -> None:
    grouped = report.assign_groups(_scan())
    again = ScanReport.model_validate_json(grouped.model_dump_json())
    assert [t.group for t in again.tickers] == [t.group for t in grouped.tickers]


def test_the_report_points_to_the_universe_page() -> None:
    assert "or add it on the console's Universe page" in report.render_markdown(_scan())
