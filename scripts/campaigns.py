"""Campaign housekeeping (Run 2 foundations Task 3).

Usage:
    python -m scripts.campaigns close-flat [--dry-run]

``close-flat`` closes every open campaign whose symbol has no open short option and no shares in
the latest stored portfolio snapshot (the wheel view, manual shares included). It connects to
nothing: it reads the newest ``portfolio_snapshots`` row, and refuses when there is none. The EOD
run does the same after its assignment reconcile; this is the by-hand form the run-boundary
procedure (SETUP "Starting a run") uses after the liquidation. Unlike the EOD run it has no
empty-view guard (review I1: the EOD waits for a second flat snapshot): running it is the
operator's explicit statement that the book is flat.
"""

from __future__ import annotations

import argparse

from src.common.logging import setup_logging
from src.common.market_hours import today_et
from src.storage.campaigns import close_flat_campaigns
from src.storage.db import init_db
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot


def _close_flat(dry_run: bool) -> int:
    snap = load_latest_portfolio_snapshot()
    if snap is None:
        print("no portfolio snapshot: refusing")
        return 1
    ids = close_flat_campaigns(list(snap.positions), today=today_et(), dry_run=dry_run)
    verb = "would close" if dry_run else "closed"
    for cid in ids:
        print(f"{verb} {cid}")
    print(f"{verb} {len(ids)} campaign(s) (snapshot {snap.captured_at:%Y-%m-%d %H:%M} UTC)")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Campaign housekeeping")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("close-flat", help="close campaigns with nothing held")
    c.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    init_db()
    if a.cmd == "close-flat":
        return _close_flat(a.dry_run)
    return 1


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
