"""The blinded claim audit (Mastermind B1 Tasks 25-26, R-H1 and R-H2).

Two of a week's reviews are drawn into blinded packets under ``data/claim_audits/``; a human
reads each packet and judges its claims one by one against the facts the prompt showed.

Usage:
    python -m scripts.claim_audit sample [--week 2026-W48] [--out DIR]

``sample`` draws the week (default: the ISO week before the current one, New York time) and prints
each packet's path. Re-running a week prints the same packets and draws nothing new. The audit is
a record for a human: it never feeds a gate, a weight or a size.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src.common.logging import setup_logging
from src.storage import claim_audits
from src.storage.db import init_db

_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")


def _previous_week() -> tuple[int, int]:
    last = datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=7)
    iso = last.isocalendar()
    return iso.year, iso.week


def _parse_week(text: str | None) -> tuple[int, int]:
    if text is None:
        return _previous_week()
    m = _WEEK.match(text)
    if m is None:
        raise ValueError(f"a week looks like 2026-W48, not {text!r}")
    return int(m.group(1)), int(m.group(2))


def _sample(week: str | None, out: Path) -> int:
    try:
        year, number = _parse_week(week)
        paths = claim_audits.sample_week(year, number, out_dir=out)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    label = claim_audits.week_label(year, number)
    if not paths:
        print(f"{label}: no review with a fact snapshot to sample")
        return 0
    for path in paths:
        print(f"{label}: {path}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The blinded claim audit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sa = sub.add_parser("sample", help="draw a week's two reviews into blinded packets")
    sa.add_argument("--week", help="ISO week, e.g. 2026-W48 (default: last week)")
    sa.add_argument("--out", type=Path, default=claim_audits.DEFAULT_OUT_DIR)
    a = p.parse_args(argv)

    init_db()
    return _sample(a.week, a.out)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
