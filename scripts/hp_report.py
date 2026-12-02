"""HP's and C1's record (Mastermind spec §10.7, §11.11, §11.12; B2 Task 24; plan R-G8, R-G9).

    python -m scripts.hp_report                  # the whole record, since HP was started
    python -m scripts.hp_report --since 2026-12-01

Prints Claude's paper put budget's record on captured quotes (``src/hedge/hp_record.py``,
pre-registered in ``docs/runs/run-2/preregistration-mastermind-b2.md`` section 15): the decisions by
status, the net profit or loss per unit under Python's exit with the expiry value beside it, the split by
VIX state beside the S&P figures, the four controls (the schedule, random timing with its percentile,
no hedge, the block counterfactual), C1's valued ``add`` stances, each down stretch's cover, and the
breaker. Read by a person: **writes nothing**, opens no IBKR connection, and nothing it prints is an
input to a gate, a weight or a size.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from src.common.logging import setup_logging
from src.common.market_hours import today_et


def _fmt(x: float | None, nd: int = 2) -> str:
    return "-" if x is None else f"{x:,.{nd}f}"


def _stances(since: date | None, today: date) -> list[dict[str, Any]]:
    """C1's stored stances for every day from *since* to tomorrow (the Mastermind's own view; the
    hedge package does not read them)."""
    from src.common import brief_view

    out: list[dict[str, Any]] = []
    day = since or today - timedelta(days=400)
    while day <= today + timedelta(days=5):
        out += [
            {"stance": s.stance, "letter": s.letter, "menu_id": s.menu_id, "day": s.day}
            for s in brief_view.stances(day)
        ]
        day += timedelta(days=1)
    return out


def _down_legs(today: date, since: date | None) -> list[dict[str, Any]]:
    """Each down stretch's cover: HP's P&L change and the book's NLV change to the trough and to the
    exit, and HP as a share of the book's loss (the bridge's reading of the same stretches)."""
    from datetime import UTC, datetime, time

    from src.common.config import get_hedge_cfg
    from src.hedge import hp_record, store
    from src.reporting.account_value import account_value_series
    from src.reporting.hedge import PROXY, down_legs
    from src.storage.db import session_scope
    from src.storage.price_history import load_bars

    hcfg = get_hedge_cfg().hp
    closes = [
        (b.obs_date, b.close)
        for b in load_bars(PROXY.get(hcfg.instrument, "QQQ"), limit=400)
        if b.close > 0
    ]
    legs = down_legs(closes)
    start = since
    decisions = [d for d in store.hp_decisions(since=start) if d.status == "sent"]
    menus = {m.id: m for m in store.hp_menus(since=start)}
    positions = [(d, menus[d.menu_id]) for d in decisions if d.menu_id in menus]
    if not legs or not positions:
        return []
    table = hp_record.marks(
        {
            int(leg["con_id"])
            for _, m in positions
            for it in m.items
            for leg in it["legs"]
            if leg.get("con_id")
        },
        start,
        menus=list(menus.values()),
    )
    days = sorted({d for leg in legs for d in leg[:3] if d is not None})
    path = hp_record.pnl_by_day(positions, table, days, exit_dte=hcfg.exit_dte)
    series = account_value_series(
        session_scope, "all", now=datetime.combine(today, time(20, 0), tzinfo=UTC)
    )
    nlv = {p.at.date(): p.value for p in series.points}
    return hp_record.down_leg_reading(legs, path, nlv)


def render(rec: dict[str, Any], legs: Sequence[dict[str, Any]] = ()) -> str:
    state = rec["state"]
    lines = [f"HP record, {rec['as_of']:%Y-%m-%d}"]
    if state["started_on"] is None:
        lines.append("HP was never started (python -m scripts.hp start --yes).")
    else:
        flag = f"record-only ({state['reason']})" if state["record_only"] else "active"
        lines.append(f"Started {state['started_on']}, {flag}.")
    lines.append(
        "Decisions: "
        + (", ".join(f"{k} {v}" for k, v in sorted(rec["decisions"].items())) or "none")
    )
    p = rec["primary"]
    lines += [
        "",
        "Net P&L per unit, Python's exit (the first session at or under 21 days), valued on captured quotes:",
        f"  scored {p['scored']}, open {p['open']}: total {_fmt(p['total_rule'])} units;"
        f" at expiry, {p['expiry_scored']} scored: {_fmt(p['total_expiry'])} units",
    ]
    for st, v in p["by_state"].items():
        lines.append(
            f"  VIX {st}: {v['buys']} buys, {v['scored']} scored, mean {_fmt(v['mean'])} units per buy;"
            f" S&P prior payoff per premium dollar {_fmt(v['prior_payoff_per_dollar'])}"
        )
    c = rec["controls"]
    lines += [
        "",
        f"Controls at equal spend (seed {c['seed']}, {c['draws']:,} draws):",
        f"  Claude {_fmt(c['claude']['total'])} units over {c['claude']['buys']} buys ({c['claude']['open']} open)",
        f"  schedule {_fmt(c['schedule']['total'])} units over {c['schedule']['buys']} buys",
        "  no hedge 0.00",
        f"  without the buys at VIX 25 or more {_fmt(c['block_counterfactual']['total'])} units"
        f" ({c['block_counterfactual']['removed']} removed)",
    ]
    for key, label in (
        ("random_mix", "random timing, Claude's item mix"),
        ("random_default", "random timing, default item"),
    ):
        for st, r in c[key].items():
            lines.append(
                f"  {label}, VIX {st}: {r['buys']} buys from {r['pool']} sessions, median {_fmt(r['median'])},"
                f" Claude {_fmt(r['claude_total'])}, percentile {_fmt(r['claude_percentile'], 0)}"
            )
    a = rec["c1"]
    lines += [
        "",
        f"C1: add {a['add']['n']} ({a['add']['scored']} scored, mean {_fmt(a['add']['mean'])} units,"
        f" {a['add']['open']} open), hold {a['hold']}, cash_in {a['cash_in']}, none {a['none']}"
        " (hold and cash_in are counted, not scored)",
    ]
    lines.append("")
    if legs:
        lines.append("Down stretches (HP against the book's loss):")
        for leg in legs:
            lines.append(
                f"  {leg['start']} to trough {leg['trough']}: HP {_fmt(leg['hp_trough'], 0)} dollars,"
                f" book {_fmt(leg['book_trough'], 0)}, share {_fmt(leg['share_trough'])};"
                f" at exit {leg['exit'] or 'not yet'}: share {_fmt(leg['share_exit'])}"
            )
    else:
        lines.append("Down stretches: none with a sent position.")
    lines.append("")
    lines.append(f"Breaker: {', '.join(rec['breaker']) if rec['breaker'] else 'not tripped'}")
    lines.append(
        "A year shows cost, the state mix, execution and gross failures, nothing more. Nothing here promotes HP to live."
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Claude's paper put budget: its record (read-only)")
    ap.add_argument("--since", type=date.fromisoformat, default=None, help="YYYY-MM-DD")
    args = ap.parse_args(argv)
    setup_logging()
    from src.hedge import hp_record

    today = today_et()
    rec = hp_record.build_record(args.since, today, stances=_stances(args.since, today))
    try:
        legs = _down_legs(today, args.since)
    except Exception as exc:  # the stretches are the report's last block; the rest still prints
        print(f"(down stretches unavailable: {type(exc).__name__}: {exc})", file=sys.stderr)
        legs = []
    print(render(rec, legs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
