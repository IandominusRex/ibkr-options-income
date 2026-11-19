"""The activation ledger (Mastermind spec §6A P3 c; Run 2 foundations Task 17).

Usage:
    python -m scripts.activation show
    python -m scripts.activation mark ITEM_ID --note TEXT

``show`` evaluates ``config/activation_ledger.yaml`` against the trading database and prints one row
per item: its status (present, pending, overdue, blocked_stale or unknown), target date, first-seen
day and what the detector saw. ``mark`` records a manual item (a ruling, a calibration) as done.
Evaluating stores the first day a signal was seen; it never changes a limit or a switch.
"""

from __future__ import annotations

import argparse
import sys

from src.common.logging import setup_logging
from src.common.market_hours import today_et
from src.storage import activation
from src.storage.db import init_db


def _show() -> int:
    try:
        items = activation.evaluate(today_et())
    except Exception as exc:
        print(f"error: the ledger could not be evaluated ({exc})", file=sys.stderr)
        return 1
    width = max((len(i.id) for i in items), default=2)
    for i in items:
        seen = str(i.first_seen) if i.first_seen else "-"
        print(
            f"{i.id:<{width}}  {i.status:<13}  due {i.target_date}  first seen {seen:<10}  "
            f"[{i.process}]  {i.detail}"
        )
    print(activation.summary_line(items))
    return 0


def _mark(item_id: str, note: str) -> int:
    try:
        activation.mark_manual(item_id, note)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"marked {item_id}: {note}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The activation ledger")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="every item, its status and what its detector saw")
    m = sub.add_parser("mark", help="record a manual item as done")
    m.add_argument("item_id")
    m.add_argument("--note", required=True)
    a = p.parse_args(argv)

    init_db()
    if a.cmd == "show":
        return _show()
    return _mark(a.item_id, a.note)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
