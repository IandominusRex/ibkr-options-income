"""Show, report on, stop and reset the robust-RV premium lane (week review W-16, Task 13; paper only).

The lane opens a one-contract put on a lane name whose only faults are thin premium tests, while
``income.vrp_lane.mode`` is ``on``, the P7 stabilisation gate is open and the kill record is clear
(``src/engine/vrp_lane.py``). The EOD run trips the kill on a loss or a negative record; only a
human clears it. This command holds the operator's decisions and holds no broker connection:

    python -m scripts.vrp_lane status          # the mode, the gate, the kill, today's use
    python -m scripts.vrp_lane report          # the pre-registered bars (vrp-v1), read only
    python -m scripts.vrp_lane stop --yes      # trip the kill by hand (reason "manual")
    python -m scripts.vrp_lane reset --yes     # clear the kill; the loss window restarts today

``stop`` and ``reset`` print what they will do and return 1 unless ``--yes`` is given. They write
only the two ``system_settings`` keys the lane's store owns (``vrp_lane_kill``, ``vrp_lane_reset``).
A reset when nothing is tripped still stores today as the reset day (the loss window opens there).
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import date

from src.common.logging import setup_logging
from src.common.market_hours import today_et
from src.storage.db import init_db


def _gate_reasons(today: date) -> str:
    from src.storage import stabilisation

    return ", ".join(stabilisation.gate_status(today)[1]) or "no reason stored"


def _why_not_on(today: date) -> list[str]:
    """The reasons a configured lane is not ``on`` today (empty when it is)."""
    from src.common.config import get_config
    from src.engine import vrp_lane
    from src.storage import stabilisation
    from src.storage import vrp_lane as store

    problem = vrp_lane.config_error()
    if problem is not None:
        return [f"the income.vrp_lane block does not load ({problem})"]
    cfg = vrp_lane.settings()
    if cfg is None:
        return ["the process is live: the lane is paper only"] if get_config().is_live else []
    why: list[str] = []
    if cfg.mode != "on":
        why.append(f"the configured mode is {cfg.mode}")
    if cfg.start_date is not None and today < cfg.start_date:
        why.append(f"the start date {cfg.start_date} has not come")
    if cfg.mode == "on":
        if not stabilisation.gate_open(today):
            why.append(f"the P7 gate is shut ({_gate_reasons(today)})")
        killed = store.killed()
        if killed is not None:
            why.append(f"the kill is tripped ({killed})")
    return why


def _status() -> int:
    from src.common.config import get_config
    from src.engine import vrp_lane
    from src.storage import stabilisation
    from src.storage import vrp_lane as store

    today = today_et()
    cfg = vrp_lane.settings()
    effective = vrp_lane.effective_mode(today)
    if cfg is not None:
        configured = cfg.mode
    elif get_config().is_live:
        configured = "n/a (live)"
    else:
        configured = "unknown (the block does not load)"
    print(f"configured mode: {configured}")
    print(f"effective mode today: {effective}")
    if effective != "on":
        for line in _why_not_on(today) or ["it is not configured on"]:
            print(f"  not on because {line}")
    gate = "open" if stabilisation.gate_open(today) else f"shut ({_gate_reasons(today)})"
    print(f"P7 gate: {gate}")
    killed = store.killed()
    if killed is None:
        print("kill: not tripped")
    else:
        since = store.killed_on()
        print(f"kill: tripped ({killed}){f' on {since}' if since else ''}")
    print(f"last reset: {store.last_reset() or 'never'}")
    if cfg is not None and cfg.start_date is not None:
        print(f"start date: {cfg.start_date}")
    book = store.lane_book([], today)  # the working and queued lots; held lots need the broker
    if book is None:
        print("lots used today: unreadable   open collateral: unreadable")
    else:
        print(f"lots used today: {book.used_today}   open collateral: ${book.open_usd:,.0f}")
        print(
            "  (open collateral counts working lots only: this command holds no broker positions)"
        )
    return 0


def _report(since: date | None) -> int:
    from src.claude.eval import lane_report
    from src.engine import vrp_lane

    cfg = vrp_lane.settings()
    start = since or (cfg.start_date if cfg is not None else None) or date.min
    print(f"lots opened {'at any time' if start == date.min else f'from {start}'}")
    print(lane_report.render(lane_report.gather(start)))
    return 0


def _write(what: str, yes: bool) -> bool:
    print(f"will {what}")
    if not yes:
        print("not written: re-run with --yes")
    return yes


def _stop(yes: bool) -> int:
    from src.storage import vrp_lane as store

    if not _write("trip the lane's kill (manual): it turns record-only until a reset", yes):
        return 1
    store.trip("manual")
    print(f"the lane is record-only (kill: {store.killed()})")
    return 0


def _reset(yes: bool) -> int:
    from src.storage import vrp_lane as store

    before = store.killed()
    if not _write(
        "clear the lane's kill and open a new loss window today"
        + (f" (tripped: {before})" if before else " (nothing is tripped)"),
        yes,
    ):
        return 1
    store.reset()
    print(
        f"the kill is cleared; the loss window counts from {store.last_reset()}"
        if before
        else f"nothing was tripped; the loss window now counts from {store.last_reset()}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The robust-RV premium lane (paper only)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="the mode, the P7 gate, the kill record and today's use")
    rp = sub.add_parser("report", help="the resolved lots against the pre-registered bars")
    rp.add_argument("--since", type=date.fromisoformat, help="the window's first day (YYYY-MM-DD)")
    for name, help_ in (
        ("stop", "trip the kill by hand (reason: manual)"),
        ("reset", "clear the kill and open a new loss window today"),
    ):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)
    init_db()
    if a.cmd == "status":
        return _status()
    if a.cmd == "report":
        return _report(a.since)
    if a.cmd == "stop":
        return _stop(a.yes)
    return _reset(a.yes)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
