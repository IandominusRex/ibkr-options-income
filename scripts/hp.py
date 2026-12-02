"""Show, start, stop and reset Claude's paper put budget, HP (Mastermind spec §10.7, H13; B2 Task 20).

HP spends one fixed unit (0.1% of NLV0) of a small paper budget on an index put when Claude names a
letter of Python's menu (``src/hedge/hp.py``). It is paper only, built and gated by Python, and sends
only while the P7 stabilisation gate is open and ``hedge.hp.enabled`` is true. This command holds
the operator's four decisions:

    python -m scripts.hp show             # the state, the unit, the bank, the open cost, the gate
    python -m scripts.hp start --yes      # start the clock: one unit today, one more every 30 days
    python -m scripts.hp stop --yes       # record-only ("operator"): letters are shadow-valued
    python -m scripts.hp reset --yes      # clear record-only after a breaker (a human reset)

Every write prints what it will do and returns 1 unless ``--yes`` is given. ``start`` is fixed once;
``reset`` keeps the start and opens a new breaker window from the reset day (the loss and trailing
measures count from it, so a reset restores HP and only a fresh loss trips it again). HP's own breaker
(6 units lost, 4 behind the schedule over 6 months, any account breaker) sets record-only and only
``reset`` clears it.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from src.common.config import get_hedge_cfg
from src.common.logging import setup_logging
from src.common.market_hours import today_et
from src.storage import hp_state
from src.storage.db import init_db


def _unit() -> tuple[float, str]:
    """(one unit in dollars, where NLV0 came from)."""
    from src.storage import run_boundary

    cfg = get_hedge_cfg().hp
    if cfg.nlv0_usd is not None:
        return hp_state.unit_usd(cfg, None), "hedge.hp.nlv0_usd"
    boundary = run_boundary.current()
    if boundary is None:
        return 0.0, "no run boundary marked"
    return hp_state.unit_usd(cfg, boundary.nlv_usd), f"run {boundary.run}'s boundary NLV"


def _show() -> int:
    from src.common import hedge_view
    from src.storage import stabilisation

    cfg = get_hedge_cfg().hp
    state = hp_state.get()
    unit, source = _unit()
    print(f"enabled (config): {cfg.enabled}   instrument: {cfg.instrument}")
    if state.started_on is None:
        print("state: never started (record-only)")
    else:
        flag = f"record-only ({state.reason})" if state.record_only else "active"
        print(
            f"state: started {state.started_on}, {flag}; breaker counts from {state.window_start}"
        )
    print(f"unit: ${unit:,.2f} ({cfg.unit_pct_nlv0}% of NLV0, from {source})")
    buys = hedge_view.hp_buys()
    if state.started_on is not None and buys is not None:
        today = today_et()
        banked = hp_state.banked_units(
            state.started_on,
            today,
            buys,
            accrual_days=cfg.accrual_days,
            bank_max=cfg.bank_max,
        )
        print(f"banked units: {banked}   buys in the last 365 days: {_last_365(buys, today)}")
    open_book = hedge_view.open_hedges(source="hp")
    if open_book is not None:
        at_cost = sum(h.cost for h in open_book)
        print(f"open at cost: ${at_cost:,.2f} in {len([h for h in open_book if h.contracts > 0])}")
    is_open, reasons = stabilisation.gate_status()
    print(f"P7 gate: {'open' if is_open else 'shut (' + ', '.join(reasons) + ')'}")
    return 0


def _last_365(buys: Iterable[date], today: date) -> int:
    return sum(1 for d in buys if today - timedelta(days=365) < d <= today)


def _write(what: str, yes: bool) -> bool:
    print(f"will {what}")
    if not yes:
        print("not written: re-run with --yes")
    return yes


def _start(yes: bool) -> int:
    state = hp_state.get()
    if state.started_on is not None:
        print(f"HP was already started on {state.started_on}: the start is fixed once")
        return 1
    unit, source = _unit()
    if not _write(
        f"start HP today: one unit (${unit:,.2f}, {source}) now, one more every 30 days", yes
    ):
        return 1
    started = hp_state.start(today_et())
    print(f"HP started on {started.started_on}")
    if not get_hedge_cfg().hp.enabled:
        print(
            "note: hedge.hp.enabled is false in config; nothing is built or sent until it is true"
        )
    return 0


def _stop(yes: bool) -> int:
    if not _write(
        "set HP to record-only (operator): letters are shadow-valued, nothing is sent", yes
    ):
        return 1
    state = hp_state.set_record_only("operator")
    print("HP is record-only" if state.record_only else "HP was never started: nothing to stop")
    return 0


def _reset(yes: bool) -> int:
    state = hp_state.get()
    if state.started_on is None:
        print("HP was never started: use start")
        return 1
    if not _write(
        f"clear HP's record-only state ({state.reason or 'none'}); the start is kept and the "
        "breaker's loss and trailing measures count from today",
        yes,
    ):
        return 1
    after = hp_state.reset(today_et())
    print(f"HP is active again; the breaker counts from {after.window_start}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Claude's paper put budget (HP)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="the state, the unit, the bank, the open cost and the P7 gate")
    for name, help_ in (
        ("start", "start HP's clock (fixed once)"),
        ("stop", "set HP to record-only (reason: operator)"),
        ("reset", "clear record-only after a breaker"),
    ):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)

    init_db()
    if a.cmd == "show":
        return _show()
    if a.cmd == "start":
        return _start(a.yes)
    if a.cmd == "stop":
        return _stop(a.yes)
    return _reset(a.yes)


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
