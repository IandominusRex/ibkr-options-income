"""Show, promote, demote and sign off Claude's rungs (Mastermind spec §5.2, §11.7; B1 Task 23).

A lever's rung is Claude's authority over one decision (``src/storage/claude_rungs.py``). Demotion
is always free. Promotion needs the P7 stabilisation gate open, a signed evidence report from
``python -m scripts.episode_report`` that meets the pre-registered bars, and in live the lever's
``apply_live`` flag; ``promote`` prints whatever blocks it and writes nothing while anything does.

Usage:
    python -m scripts.claude_rungs show
    python -m scripts.claude_rungs promote --lever select --to R2 --reason TEXT --yes
    python -m scripts.claude_rungs demote --lever cut --reason TEXT --yes
    python -m scripts.claude_rungs sign-off --lever select --report PATH --by NAME --yes

Every write prints what it will do and returns 1 unless ``--yes`` is given. B1 grants nothing: no
lever has a signed report, so every ``promote`` is refused until a report exists.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from src.common.logging import setup_logging
from src.storage import claude_rungs
from src.storage.db import init_db


def _show() -> int:
    for name, lever in claude_rungs.LEVERS.items():
        state = claude_rungs.get_rung(name)
        when = state.set_at.isoformat() if state.set_at else "-"
        reason = f"  ({state.reason})" if state.reason else ""
        print(f"{name:<7} {state.rung:<5} source={state.source}  at={when}  [{lever.risk}]{reason}")
        granted = lever.rungs[1]
        blockers = claude_rungs.claude_rung_blockers(name, granted)
        if state.rung == granted:
            print(f"        at its granted rung {granted}")
        elif blockers:
            print(f"        to {granted}, blocked by:")
            for b in blockers:
                print(f"          - {b}")
        else:
            print(f"        to {granted}: nothing blocks it")
    return 0


def _promote(lever: str, target: str, reason: str, yes: bool) -> int:
    try:
        blockers = claude_rungs.claude_rung_blockers(lever, target)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"will promote {lever} to {target}: {reason}")
    if blockers:
        print("not written: blocked by")
        for b in blockers:
            print(f"  - {b}")
        return 1
    if not yes:
        print("not written: re-run with --yes")
        return 1
    blockers = claude_rungs.set_rung(lever, target, reason=reason)
    if blockers:  # the state moved between the check and the write
        print("not written: blocked by " + "; ".join(blockers))
        return 1
    print(f"{lever} is now {claude_rungs.get_rung(lever).rung}")
    return 0


def _demote(lever: str, reason: str, yes: bool) -> int:
    try:
        current = claude_rungs.get_rung(lever)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"will demote {lever} from {current.rung} to R0: {reason}")
    if not yes:
        print("not written: re-run with --yes")
        return 1
    changed = claude_rungs.demote(lever, source="operator", reason=reason)
    print(f"{lever} is now R0" if changed else f"{lever} was already R0: nothing written")
    return 0


def _sign_off(lever: str, report: Path, by: str, yes: bool) -> int:
    print(f"will record {by}'s sign-off of {report} for {lever}")
    if not yes:
        print("not written: re-run with --yes")
        return 1
    try:
        claude_rungs.sign_off(lever, report, signed_by=by)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"signed: {lever} has evidence {report}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Claude's rungs")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="every lever's rung, source, time and what blocks its next rung")
    pr = sub.add_parser("promote", help="move a lever to a higher rung (needs the evidence)")
    pr.add_argument("--lever", required=True)
    pr.add_argument("--to", required=True, dest="target", help="the target rung, e.g. R2")
    pr.add_argument("--reason", required=True)
    pr.add_argument("--yes", action="store_true")
    de = sub.add_parser("demote", help="set a lever to R0 (always allowed)")
    de.add_argument("--lever", required=True)
    de.add_argument("--reason", required=True)
    de.add_argument("--yes", action="store_true")
    so = sub.add_parser("sign-off", help="record the operator's sign-off on an evidence report")
    so.add_argument("--lever", required=True)
    so.add_argument("--report", type=Path, required=True, help="the report's JSON file")
    so.add_argument("--by", required=True, help="who signs")
    so.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)

    init_db()
    if a.cmd == "show":
        return _show()
    if a.cmd == "promote":
        return _promote(a.lever, a.target, a.reason, a.yes)
    if a.cmd == "demote":
        return _demote(a.lever, a.reason, a.yes)
    return _sign_off(a.lever, a.report, a.by, a.yes)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
