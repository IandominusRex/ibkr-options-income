"""The universe review report (R12): one row per name on the effective universe, flagged.

Read-only and human-read. Prints a table sorted by flags then symbol and writes
``data/reports/universe_review_<date>.md`` (a file, never a database row). The edit of
``config/universe.yaml`` that follows is the operator's, by hand.

Run:
    python -m scripts.universe_report
    python -m scripts.universe_report --date 2026-11-19
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from src.common.market_hours import today_et
from src.reporting.universe_review import NameReview, review

REPORT_DIR = Path("data/reports")


def _f(value: float | None, spec: str) -> str:
    return "n/a" if value is None else format(value, spec)


def _row(n: NameReview) -> tuple[str, ...]:
    return (
        n.symbol,
        n.list_name,
        _f(n.iv_rv_median, ".2f"),
        _f(n.beta_spy, ".2f"),
        _f(n.beta_qqq, ".2f"),
        _f(n.corr_book, ".2f"),
        f"{n.spread_cap_pct:g}%",
        "n/a" if n.liquidity_share is None else f"{n.liquidity_share:.0%} ({n.liquidity_quotes})",
        "n/a" if n.session_share is None else f"{n.session_share:.0%} ({n.sessions})",
        f"{n.wheel_trades} / {n.wheel_pnl:+,.0f}",
        ", ".join(n.flags) or "-",
    )


HEADER = (
    "symbol",
    "list",
    "IV/RV",
    "beta SPY",
    "beta QQQ",
    "corr book",
    "spread cap",
    "quotes in cap (n)",
    "sessions with a quote in cap (n)",
    "wheel trades / P&L",
    "flags",
)


def render(names: list[NameReview], checks: dict[str, object], today: date) -> str:
    """The report as markdown, flagged names first, then by symbol."""
    ordered = sorted(names, key=lambda n: (-len(n.flags), n.symbol))
    lines = [
        f"# Universe review, {today.isoformat()}",
        "",
        "Read-only. The `universe.yaml` edit is the operator's. `n/a` is unmeasured, never zero.",
        "",
        "Liquidity is read against each name's own spread cap (the opening-put cap: QQQ and any name on "
        "`liquidity.tight_symbols` keep the tight one, every other name the looser `other_` one). "
        "`quotes in cap` is the share of the gate's in-band quotes within the cap (at least 20 quotes, "
        "else unmeasured); `sessions with a quote in cap` is the share of ET sessions on which at least "
        "one in-band quote was within it, and a share under 70% flags `liquidity_fail`.",
        "",
        "| " + " | ".join(HEADER) + " |",
        "|" + "|".join("---" for _ in HEADER) + "|",
    ]
    lines += ["| " + " | ".join(_row(n)) + " |" for n in ordered]
    share = checks.get("outside_share")
    lines += [
        "",
        "## List checks",
        "",
        f"- actively_wheeling names: {checks.get('actively_wheeling')}",
        f"- share outside regime.tech_linked: {'n/a' if share is None else format(share, '.0%')} "
        f"(needs at least a third): {'ok' if checks.get('outside_share_ok') else 'FAIL'}",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The universe review report (R12).")
    parser.add_argument(
        "--date", type=date.fromisoformat, default=None, help="ET date (default today)"
    )
    args = parser.parse_args(argv)
    today = args.date or today_et()
    names, checks = review(today)
    text = render(names, checks, today)
    print(text)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"universe_review_{today.isoformat()}.md"
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
