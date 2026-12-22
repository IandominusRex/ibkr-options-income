"""Record the decision episodes of named ET days: the one-off backfill (week review MM-5).

The EOD run records the episodes of the last five sessions each time it runs
(``src/orchestrator/eod_report.py``). This script records the episodes of days named by hand,
for a session older than that window or one the EOD never reached (the runs of 10 and 11 Dec
2026 were killed). It calls ``src.claude.eval.episodes.record_episodes`` for each day, the same
function the EOD calls: idempotent on ``episode_key`` (a day already recorded writes nothing
new), nothing is recorded before run 2's boundary, and a failing source leaves the others
recorded.

Run:
    python -m scripts.record_episodes --day 2026-12-10 --day 2026-12-11

No IBKR connection, no Telegram, no clientId; it writes only ``decision_episodes`` rows in the
trading database (an absent table is created empty, as every script here does through
``init_db``). Run it with the trading service up or down: it holds no lock the service needs.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import date

from src.claude.eval.episodes import record_episodes
from src.storage.db import init_db


def _day(text: str) -> date:
    return date.fromisoformat(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record the decision episodes of named ET days.")
    parser.add_argument(
        "--day",
        type=_day,
        action="append",
        required=True,
        metavar="YYYY-MM-DD",
        help="an ET session to record (repeat the flag for several days)",
    )
    args = parser.parse_args(argv)

    init_db()
    total = 0
    for day in sorted(set(args.day)):
        written = record_episodes(day)
        total += written
        print(f"{day.isoformat()}: {written} episode(s) written")
    print(f"total: {total}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
