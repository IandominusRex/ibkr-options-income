"""Entrypoint: python -m scripts.run_mastermind --kind brief|check|amend

The Mastermind's one-shot process (Mastermind B2 Task 9; spec §9.4, §12; plan R-C1), spawned by
the launcher like the EOD report: the post-close brief, the 08:45 ET deterministic check, or an
intraday amendment poll. It holds no IBKR connection and no clientId, is its own exception
boundary (every failure is logged and recorded, and it exits 0, so nothing restarts it in a loop)
and writes only ``data/mastermind.db``. With ``mastermind.enabled: false`` (as shipped) it exits
at once. ``--now`` is for tests. ``--plan-day`` (brief only) is a launcher retry naming the
session to plan (review C-1, 2026-12-23).
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, date, datetime

from src.common.config import get_config
from src.common.logging import setup_logging

log = logging.getLogger("mastermind")


def _instant(raw: str) -> datetime:
    at = datetime.fromisoformat(raw)
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _day(raw: str) -> date:
    return date.fromisoformat(raw)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The Mastermind's one-shot run")
    parser.add_argument("--kind", required=True, choices=("brief", "check", "amend"))
    parser.add_argument("--now", type=_instant, help="an ISO instant to run as (tests only)")
    parser.add_argument(
        "--plan-day",
        type=_day,
        help="brief only: the session (YYYY-MM-DD) a launcher retry is asked to plan",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.plan_day is not None and args.kind != "brief":
        parser.error("--plan-day applies to --kind brief only")
    setup_logging("mastermind")
    try:
        from src.mastermind.store import init_mastermind_db

        init_mastermind_db()
        if not get_config().mastermind.enabled:
            log.info("mastermind: disabled (mastermind.enabled is false): no %s run", args.kind)
            return 0
        now = args.now or datetime.now(UTC)
        # imported only past the switch: a disabled or idle run loads nothing heavy
        if args.kind == "brief":
            from src.mastermind import brief

            brief.run_brief(now, plan_day=args.plan_day)
        elif args.kind == "check":
            from src.mastermind import check

            check.run_check(now)
        else:
            from src.mastermind import amend

            amend.run_intraday(now)
    except Exception:
        log.exception("mastermind: the %s run failed", args.kind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
