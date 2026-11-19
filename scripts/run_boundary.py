"""Mark and show the run boundaries (Mastermind spec §6A P9; Run 2 foundations Task 1).

Usage:
    python -m scripts.run_boundary show
    python -m scripts.run_boundary mark --run 2 --at 2026-11-18T18:53:54Z --nlv 588867 [--note TEXT] --yes

``mark`` prints the row it would write and returns 1 unless ``--yes`` is given. A boundary is
never rewritten. ``mark`` does not touch the envelope glide or the slow breaker window: the
SETUP "Starting a run" procedure runs ``scripts.envelope reset-glide`` and
``rewindow-slow-breaker`` as separate, auditable commands, and ``show`` prints all three states.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from src.common.logging import setup_logging
from src.notify.notices import send_notice
from src.storage import run_boundary, slow_breaker
from src.storage.db import init_db


def _line(b: run_boundary.RunBoundary) -> str:
    note = f"  {b.note}" if b.note else ""
    return f"run {b.run}  {b.at.astimezone(UTC).isoformat()}  (ET {b.day})  NLV ${b.nlv_usd:,.0f}{note}"


def _parse_at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _show() -> int:
    from scripts.envelope import _glide_text

    rows = run_boundary.all_boundaries()
    if not rows:
        print("no boundary yet")
    for b in rows:
        print(_line(b))
    print(_glide_text())
    try:
        start = slow_breaker.reset_at()
    except Exception as exc:
        print(f"slow window: UNREADABLE ({exc})")
    else:
        print(f"slow window start: {start.isoformat() if start else 'none (all history)'}")
    return 0


def _mark(run: int, at: str, nlv: float, note: str, yes: bool) -> int:
    try:
        instant = _parse_at(at)
        if instant.tzinfo is None:
            raise ValueError("--at needs a timezone (end it with Z or +00:00)")
        preview = run_boundary.RunBoundary(
            run,
            instant.astimezone(UTC),
            instant.astimezone(ZoneInfo("America/New_York")).date(),
            nlv,
            note,
        )
        print(("will write: " if not yes else "writing: ") + _line(preview))
        if not yes:
            print("not written: re-run with --yes")
            return 1
        b = run_boundary.mark_boundary(run, instant, nlv, note)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(_line(b))
    asyncio.run(
        send_notice(f"Run boundary marked: run {b.run} at {b.at.isoformat()} NLV ${b.nlv_usd:,.0f}")
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run boundaries")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="every boundary, the glide record and the slow window start")
    m = sub.add_parser("mark", help="mark a run's start")
    m.add_argument("--run", type=int, required=True)
    m.add_argument("--at", required=True, help="ISO instant, a trailing Z means UTC")
    m.add_argument("--nlv", type=float, required=True, help="net liquidation in USD")
    m.add_argument("--note", default="")
    m.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)

    init_db()
    if a.cmd == "show":
        return _show()
    return _mark(a.run, a.at, a.nlv, a.note, a.yes)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
