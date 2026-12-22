"""The Mastermind's weekly issues report (week review Task 24, D5): print, write nothing.

Run every Monday for the week that ended (docs/runs/run-2/mastermind-refinement.md):

    python -m scripts.mastermind_issues --week 2026-W52

One section per issue source (failed or late runs with their cause, items dropped by reason, the
grounding check's removals, the 08:45 check's flags per day and how many falsifiers fired, cost
and latency per day) and a candidate-issue list. The operator copies each issue worth keeping
into the refinement log's queue with its evidence; nothing here files, edits or posts anything.

It reads the Mastermind's store only through ``src.common.brief_view`` (``mode=ro``, plain SQL),
opens nothing itself, writes no file and no row, and needs no IBKR connection, Telegram or
clientId. The claim audit's findings are not in the store: read that report by hand.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from src.common import brief_view

_ET = ZoneInfo("America/New_York")
_LATE_AFTER = time(7, 0)  # a brief that finished at or after 07:00 ET on its plan day is late
_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")


def _week(text: str) -> tuple[date, date]:
    """The Monday and Sunday of ISO week ``YYYY-Www``."""
    found = _WEEK.match(text)
    if not found:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO week such as 2026-W52")
    try:
        year, week = int(found.group(1)), int(found.group(2))
        return date.fromisocalendar(year, week, 1), date.fromisocalendar(year, week, 7)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO week: {exc}") from exc


def _is_late(run: brief_view.RunView) -> bool:
    """A brief run that ended ``ok`` at or after 07:00 ET on its plan day (R-16)."""
    if run.kind != "brief" or run.status != "ok" or run.finished_at is None:
        return False
    return run.finished_at >= datetime.combine(run.day, _LATE_AFTER, tzinfo=_ET)


def _section(title: str, lines: list[str]) -> str:
    return "\n".join([title, "-" * len(title), *(lines or ["none"])])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The Mastermind's weekly issues report.")
    parser.add_argument(
        "--week", type=_week, required=True, metavar="YYYY-Www", help="the ISO week to report"
    )
    start, end = parser.parse_args(argv).week

    runs = brief_view.week_runs(start, end)
    plans = brief_view.week_plans(start, end)
    flags = brief_view.week_flags(start, end)
    issues: list[str] = []

    # 1. runs that did not end ok, and briefs that landed late
    run_lines: list[str] = []
    for run in runs:
        late = _is_late(run)
        if run.status == "ok" and not late:
            continue
        what = "late" if late else (run.cause or "-")
        run_lines.append(f"{run.day.isoformat()}  {run.kind:<6} {run.status:<8} {what}")
        issues.append(
            f"{run.day.isoformat()} {run.kind} run "
            + (
                "finished after 07:00 ET (late)"
                if late
                else f"{run.status}: {run.cause or 'no cause'}"
            )
        )

    # 2. items dropped, by reason
    by_reason: dict[str, int] = {}
    for stat in plans:
        for reason, count in stat.dropped.items():
            by_reason[reason] = by_reason.get(reason, 0) + count
    drop_lines = [f"{reason:<26} {count}" for reason, count in sorted(by_reason.items())]
    issues.extend(
        f"{count} item(s) dropped as {reason} in the week"
        for reason, count in sorted(by_reason.items())
    )
    kept = sum(s.no_falsifier for s in plans)
    if kept:
        drop_lines.append(f"{'kept, no falsifier':<26} {kept}")
        issues.append(f"{kept} item(s) kept without a checkable falsifier")

    # 3. the grounding check's removals
    grounding_lines: list[str] = []
    for stat in plans:
        removed = sum(stat.dropped.get(k, 0) for k in brief_view.GROUNDING_KEYS)
        if removed:
            detail = ", ".join(
                f"{k}={stat.dropped[k]}" for k in brief_view.GROUNDING_KEYS if stat.dropped.get(k)
            )
            grounding_lines.append(f"{stat.day.isoformat()}  {removed:<4} ({detail})")
            issues.append(
                f"{stat.day.isoformat()}: the grounding check removed {removed} ({detail})"
            )

    # 4. the 08:45 check's flags and fired falsifiers
    flag_lines = ["day         flags fired held  causes / unmeasured"] if flags else []
    for flag in flags:
        causes = " ".join(f"{k}={v}" for k, v in sorted(flag.by_cause.items())) or "-"
        gaps = f"; unmeasured: {', '.join(flag.unmeasured)}" if flag.unmeasured else ""
        flag_lines.append(
            f"{flag.day.isoformat()}  {flag.flags:<5} {flag.fired:<5} {flag.held:<5} {causes}{gaps}"
        )
        if flag.unmeasured:
            issues.append(
                f"{flag.day.isoformat()}: the check could not read {', '.join(flag.unmeasured)}"
            )

    # 5. cost and latency per day
    cost_lines: list[str] = []
    total_cost = 0.0
    total_ms = 0
    for stat in plans:
        total_cost += stat.cost_usd or 0.0
        total_ms += stat.latency_ms or 0
        cost = "n/a" if stat.cost_usd is None else f"${stat.cost_usd:.2f}"
        ms = "n/a" if stat.latency_ms is None else f"{stat.latency_ms} ms"
        cost_lines.append(f"{stat.day.isoformat()}  {cost:<8} {ms}")
    if plans:
        cost_lines.append(f"total       ${total_cost:.2f}   {total_ms} ms")

    print(f"Mastermind issues report: {start.isoformat()} to {end.isoformat()}")
    print()
    print(_section("Failed or late runs", run_lines))
    print()
    print(_section("Items dropped by reason", drop_lines))
    print()
    print(_section("Ungrounded removals", grounding_lines))
    print()
    print(_section("Falsifier flags (08:45 check)", flag_lines))
    print()
    print(_section("Cost and latency per day", cost_lines))
    print()
    print(
        _section(
            "Candidate issues (copy each real one into the log's queue with its evidence)", issues
        )
    )
    print()
    print("Not in the store, read by hand: the claim audit's findings.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
