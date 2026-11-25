"""The blinded claim audit (Mastermind B1 Tasks 25-26, R-H1 and R-H2).

Two of a week's reviews are drawn into blinded packets under ``data/claim_audits/``; a human
reads each packet and judges its claims one by one against the facts the prompt showed.

Usage:
    python -m scripts.claim_audit sample [--week 2026-W48] [--allow-partial] [--out DIR]
    python -m scripts.claim_audit record --sample ID --answers FILE.yaml --by NAME
    python -m scripts.claim_audit report

``sample`` draws the week (default: the ISO week before the current one, New York time) and prints
each packet's path. Re-running a week prints the same packets and draws nothing new. A week is
frozen once drawn, so the current ISO week (still filling) and a later one are refused unless
``--allow-partial`` is passed (review M5). ``record``
stores the claims a human judged in a packet (the packet's answer template, filled in as YAML);
a sample is answered once. ``report`` prints each week's counts and verdict, then the run of
consecutive passing weeks against B2's gate of four. The audit is a record for a human: it never
feeds a gate, a weight or a size.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from src.common.logging import setup_logging
from src.storage import claim_audits
from src.storage.db import init_db

_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")


def _previous_week() -> tuple[int, int]:
    last = datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=7)
    iso = last.isocalendar()
    return iso.year, iso.week


def _current_week() -> tuple[int, int]:
    iso = datetime.now(ZoneInfo("America/New_York")).date().isocalendar()
    return iso.year, iso.week


def _parse_week(text: str | None) -> tuple[int, int]:
    if text is None:
        return _previous_week()
    m = _WEEK.match(text)
    if m is None:
        raise ValueError(f"a week looks like 2026-W48, not {text!r}")
    return int(m.group(1)), int(m.group(2))


def _sample(week: str | None, out: Path, allow_partial: bool = False) -> int:
    try:
        year, number = _parse_week(week)
        if (year, number) >= _current_week() and not allow_partial:
            raise ValueError(
                f"{claim_audits.week_label(year, number)} is not finished: sampling it would "
                "freeze a partial week (pass --allow-partial to do it anyway)"
            )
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


def _record(sample: int, answers: Path, by: str) -> int:
    try:
        data = yaml.safe_load(answers.read_text(encoding="utf-8"))
        claims = data.get("claims") if isinstance(data, dict) else None
        if not isinstance(claims, list):
            raise ValueError("the answers file needs a top-level 'claims:' list")
        n = claim_audits.record_answers(sample, claims, auditor=by)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"recorded {n} claims for sample {sample} (by {by})")
    return 0


def _report() -> int:
    verdicts = claim_audits.week_verdicts()
    if not verdicts:
        print("no week has been sampled yet")
    for v in verdicts:
        state = "pending" if v.passed is None else ("PASS" if v.passed else "FAIL")
        print(
            f"{v.week}  samples {v.samples}  factual {v.factual}  hallucinated {v.hallucinated}  "
            f"misstated {v.misstated}  {state}"
        )
    print(
        f"consecutive passing weeks: {claim_audits.consecutive_passes()} "
        f"of {claim_audits.B2_PASSING_WEEKS}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The blinded claim audit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sa = sub.add_parser("sample", help="draw a week's two reviews into blinded packets")
    sa.add_argument("--week", help="ISO week, e.g. 2026-W48 (default: last week)")
    sa.add_argument(
        "--allow-partial",
        action="store_true",
        help="draw the current (unfinished) or a later ISO week anyway",
    )
    sa.add_argument("--out", type=Path, default=claim_audits.DEFAULT_OUT_DIR)
    rc = sub.add_parser("record", help="record the claims a human judged in one packet")
    rc.add_argument("--sample", type=int, required=True, help="the sample id in the packet")
    rc.add_argument("--answers", type=Path, required=True, help="the filled-in YAML answers")
    rc.add_argument("--by", required=True, help="who judged")
    sub.add_parser("report", help="each week's counts and verdict, and the passing run")
    a = p.parse_args(argv)

    init_db()
    if a.cmd == "sample":
        return _sample(a.week, a.out, a.allow_partial)
    if a.cmd == "record":
        return _record(a.sample, a.answers, a.by)
    return _report()


if __name__ == "__main__":
    setup_logging()
    raise SystemExit(main())
