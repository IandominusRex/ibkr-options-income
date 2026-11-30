"""The probability guardrail's report (Mastermind B2 Task 15; spec §11.4; plan ruling R-D5).

    python -m scripts.probability_report
    python -m scripts.probability_report --since 2026-12-01

Each brief asks a few exogenous questions, "does the name close at or above this level in five
sessions", and stores Claude's probability beside the market's ``N(d2)``; Python settles each at
its date's close. This prints, over the questions due by today (``--since`` keeps those due on or
after a date): how many were scored, Claude's Brier score and the market's, the skill against the
market, the resolution and a five-bucket reliability table.

**It feeds nothing.** It is a calibration check, never a criterion: no gate, weight, size or
promotion reads it, and it is to be cut at the Phase 4 ruling if no lever reads it. Reads
``data/mastermind.db`` read-only (``src/common/brief_view.py``); writes nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from typing import Any

from src.common import brief_view
from src.common.market_hours import today_et
from src.mastermind import questions


def _num(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def render(report: dict[str, Any], *, asked: int, unanswered: int, waiting: int) -> str:
    """The report as plain text."""
    lines = [
        f"asked {asked}, scored {report['n']}, unanswered {unanswered}, "
        f"waiting for a close {waiting}",
        f"Brier score (lower is better): Claude {_num(report['brier_claude'])}, "
        f"the market {_num(report['brier_market'])}",
        f"skill against the market (above 0 beats it): {_num(report['skill'])}",
        f"resolution: {_num(report['resolution'], 4)}",
        "",
        "Claude's probability   n    mean   closed at or above",
    ]
    for b in report["buckets"]:
        lines.append(
            f"{b['range']:<20}{b['n']:>4}{_num(b['mean_p'], 2):>8}{_num(b['hit_rate'], 2):>8}"
        )
    lines.append("")
    lines.append("A calibration check, never a criterion: nothing reads it to decide anything.")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The probability guardrail's report.")
    parser.add_argument(
        "--since", type=date.fromisoformat, help="keep questions due on or after this date"
    )
    args = parser.parse_args(argv)

    until = today_et()
    rows = brief_view.questions(until)
    if args.since is not None:
        rows = [r for r in rows if r.resolve_on >= args.since]
    period = f"since {args.since}" if args.since else "all"
    print(f"Probability guardrail: questions due by {until} ({period})")
    print(
        render(
            questions.report(rows),
            asked=len(rows),
            unanswered=sum(1 for r in rows if r.claude_p is None),
            waiting=sum(1 for r in rows if r.claude_p is not None and r.outcome is None),
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
