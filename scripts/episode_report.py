"""The decision-episode report for one lever: the evidence a rung's sign-off references.

``decision_episodes`` holds one row per decision Python made and what each item of its menu would
have earned (``src/claude/eval/episodes.py``; the EOD run records and values them). This builds
the pre-registered report over them (``src/claude/eval/episode_report.py``): Claude's pick against
the baseline, the matched placebo, the dumb rule and always-skip, the bootstrap lower bound, the
market legs covered and whether every bar is met. A record that does not meet the bars says
``bars_met: false``; running this promotes nothing.

Levers: ``cut`` and ``exits`` (pre-registration b1-v1), and the Mastermind's ``plan_cap``,
``ease`` and ``repair`` (b2-v1). ``ease`` and ``repair`` are records only: they have no bar.

Run:
    python -m scripts.episode_report --lever cut
    python -m scripts.episode_report --lever exits --since 2026-11-19 --until 2026-12-31
    python -m scripts.episode_report --lever plan_cap

Read-only apart from the two files it writes (``data/episode_reports/``: a JSON and a text); an
absent ``decision_episodes`` table is created empty, as every script here does through ``init_db``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from src.claude.eval.episode_report import KINDS, build_report, render_text, write_report
from src.common.market_hours import today_et
from src.storage import run_boundary
from src.storage.db import init_db


def _day(text: str) -> date:
    return date.fromisoformat(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The decision-episode report for one lever.")
    parser.add_argument("--lever", choices=tuple(KINDS), required=True)
    parser.add_argument("--since", type=_day, help="first ET day (default: run 2's boundary day)")
    parser.add_argument("--until", type=_day, help="last ET day (default: today, ET)")
    parser.add_argument("--out-dir", type=Path, default=Path("data/episode_reports"))
    args = parser.parse_args(argv)

    init_db()
    until = args.until or today_et()
    since = args.since
    if since is None:
        boundary = run_boundary.boundary_for(2)
        since = boundary.day if boundary is not None else until
    report = build_report(args.lever, since, until)
    json_path, text_path = write_report(report, args.out_dir)
    print(render_text(report), end="")
    print(f"json: {json_path}")
    print(f"text: {text_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
