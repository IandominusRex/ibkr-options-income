"""The activation ledger (Mastermind spec §6A P3 c and e; Run 2 foundations Task 17, ruling R-D3).

A control that merged is not a control that works. ``config/activation_ledger.yaml`` lists items,
each a control with the **observable live signal** that shows it fires (the first S10-reasoned reject,
ten clean canary sessions, the first repair proposal a human answered ...), a target date, a fixed
detector and the daemon whose code produces the signal. ``evaluate`` checks every item against the
trading database and stores the first day each signal was seen (``activation_signals``):

* ``present``: the detector sees the signal, and the process that produces it runs the checkout's code;
* ``pending`` / ``overdue``: not seen yet, before / after the item's target date;
* ``blocked_stale``: the producing process started on a commit whose ``src`` or ``config/examples``
  differ from HEAD (``git diff --quiet <head> HEAD -- src config/examples``): a stale process blocks
  its signals, because a signal from old code does not show the merged control works;
* ``unknown``: git is missing, the process never recorded its start (``process_starts``) or a detector
  could not read its data. **Never read as present.**

Detectors are a fixed set (a new one is a code change): ``switch_on:<switch>``, ``glide_record``,
``first_reason:<a|b|...>`` (a gate reason in ``risk_verdict_daily`` or ``risk_verdicts``),
``canary_clean_streak:<n>``, ``mandate_days:<n>``, ``stabilisation_days:<n>``, ``repair_answered``
(a ``repair_proposals`` row a human decided) and ``manual`` (``mark_manual``). Run-scoped detectors
count from the current run boundary (every row when none is marked).

Deterministic tier (on ``tests/test_regime_fence.py``'s list): reads the trading database and git,
writes only ``activation_signals``. A record for the operator, never an input to a limit.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from sqlalchemy import select

from src.common.config import ROOT
from src.common.market_hours import today_et
from src.storage.db import session_scope
from src.storage.models import ActivationSignalRow, RepairProposalRow
from src.storage.process_starts import read_process_start

log = logging.getLogger(__name__)

LEDGER_PATH = ROOT / "config" / "activation_ledger.yaml"
Status = Literal["present", "pending", "overdue", "blocked_stale", "unknown"]
_GIT_TIMEOUT_SECONDS = 10.0
_HUMAN_DECIDERS = ("telegram", "web")


@dataclass(frozen=True, slots=True)
class ActivationItem:
    id: str
    title: str
    target_date: date
    status: Status
    first_seen: date | None
    detail: str
    process: str = "none"  # the daemon whose code produces the signal ("none": a manual item)


def load_ledger(path: Path | None = None) -> list[dict[str, Any]]:
    """The ledger's items as plain dicts (``id``, ``title``, ``target_date``, ``detector``,
    ``process``); raises when the file is unreadable or an item is malformed."""
    raw = yaml.safe_load((path or LEDGER_PATH).read_text(encoding="utf-8")) or {}
    items = raw.get("items")
    if not isinstance(items, list):
        raise ValueError("the activation ledger has no `items` list")
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            raise ValueError(f"malformed ledger item: {it!r}")
        target = it.get("target_date")
        if isinstance(target, str):
            target = date.fromisoformat(target)
        if not isinstance(target, date):
            raise ValueError(f"ledger item {it.get('id')!r} has no target_date")
        out.append(
            {
                "id": str(it["id"]),
                "title": str(it.get("title", it["id"])),
                "target_date": target,
                "detector": str(it["detector"]),
                "process": str(it.get("process", "none")),
            }
        )
    return out


# --------------------------------------------------------------------------- staleness


def _stale(head: str | None, repo: Path) -> bool | None:
    """True when ``git diff --quiet <head> HEAD -- src config/examples`` reports a difference, False
    when it does not, None when git cannot say (no head recorded, no git, not a repository)."""
    if not head:
        return None
    try:
        out = subprocess.run(
            ["git", "diff", "--quiet", head, "HEAD", "--", "src", "config/examples"],
            cwd=repo,
            capture_output=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode == 0:
        return False
    if out.returncode == 1:
        return True
    return None


def _process_state(name: str, repo: Path) -> tuple[Literal["fresh", "stale", "unknown"], str]:
    rec = read_process_start(name)
    if rec is None:
        return "unknown", f"{name} never recorded its start"
    head = rec.get("head")
    stale = _stale(str(head) if head else None, repo)
    if stale is None:
        return "unknown", f"{name}: git cannot compare {str(head)[:8] or 'no head'} with HEAD"
    if stale:
        return "stale", f"{name} runs {str(head)[:8]}, not the checkout's HEAD"
    return "fresh", ""


# --------------------------------------------------------------------------- detectors


def _run_since() -> date:
    """The current run's first ET day, or ``date.min`` when no boundary is marked."""
    from src.storage.run_boundary import current

    boundary = current()
    return boundary.day if boundary is not None else date.min


def _escape_like(reason: str) -> str:
    return reason.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")


def _streak(outcomes: list[str]) -> int:
    n = 0
    for o in reversed(outcomes):
        if o != "pass":
            break
        n += 1
    return n


def _detect(detector: str) -> tuple[bool, str]:
    """``(signal seen, detail)`` for one detector; raises when its data cannot be read."""
    kind, _, arg = detector.partition(":")
    if kind == "switch_on":
        from src.storage.envelope_switches import get_switch

        value = get_switch(arg)
        on = value != "off" if arg == "slow_breaker" else value == "on"
        return on, f"{arg}={value}"
    if kind == "glide_record":
        from src.storage.envelope_state import load_glide

        rec = load_glide()
        return rec is not None, f"started {rec.start_date}" if rec else "no glide record"
    if kind == "first_reason":
        from src.storage.envelope_switches import _reason_fired

        reasons = [r for r in arg.split("|") if r]
        day = _reason_fired(*[_escape_like(r) for r in reasons])
        return day is not None, f"last seen {day}" if day else "never rejected"
    if kind == "canary_clean_streak":
        from src.storage.stabilisation import canary_days

        need = int(arg)
        streak = _streak([o for _, o in canary_days(_run_since())])
        return streak >= need, f"{streak} clean in a row (need {need})"
    if kind == "mandate_days":
        from src.storage.stabilisation import mandate_days

        need = int(arg)
        have = len(mandate_days(_run_since()))
        return have >= need, f"{have} sessions (need {need})"
    if kind == "stabilisation_days":
        from src.storage.stabilisation import stabilisation_days

        need = int(arg)
        have = len(stabilisation_days(_run_since()))
        return have >= need, f"{have} sessions (need {need})"
    if kind == "repair_answered":
        with session_scope() as s:
            row = s.scalar(
                select(RepairProposalRow.id)
                .where(RepairProposalRow.decided_by.in_(_HUMAN_DECIDERS))
                .limit(1)
            )
        return row is not None, "a human answered a proposal" if row else "none answered"
    if kind == "manual":
        return False, "waiting for `scripts.activation mark`"
    raise ValueError(f"unknown activation detector {detector!r}")


# --------------------------------------------------------------------------- the ledger rows


def _stored(item_id: str) -> tuple[date, str] | None:
    with session_scope() as s:
        row = s.scalar(select(ActivationSignalRow).where(ActivationSignalRow.item_id == item_id))
        return (row.first_seen, row.detail) if row is not None else None


def _record_seen(item_id: str, today: date, detail: str) -> date:
    """Store that *item_id*'s signal was seen on *today*; its first-seen day is never moved."""
    with session_scope() as s:
        row = s.scalar(select(ActivationSignalRow).where(ActivationSignalRow.item_id == item_id))
        if row is None:
            s.add(
                ActivationSignalRow(
                    item_id=item_id, first_seen=today, last_seen=today, detail=detail
                )
            )
            return today
        row.last_seen = today
        row.detail = detail
        return row.first_seen


def mark_manual(item_id: str, note: str, *, ledger_path: Path | None = None) -> None:
    """Record a manual item (a ruling, a calibration) as done. ``ValueError`` when *item_id* is not
    a ``manual`` item of the ledger."""
    items = {e["id"]: e for e in load_ledger(ledger_path)}
    entry = items.get(item_id)
    if entry is None or entry["detector"] != "manual":
        raise ValueError(f"{item_id!r} is not a manual item of the activation ledger")
    _record_seen(item_id, today_et(), note.strip() or "marked")


def evaluate(
    today: date, *, repo: Path = ROOT, ledger_path: Path | None = None
) -> list[ActivationItem]:
    """Every ledger item's status on *today*, in ledger order; stores the first day a signal is seen.
    *repo* is the checkout the processes' recorded heads are compared with."""
    entries = load_ledger(ledger_path)
    states: dict[str, tuple[str, str]] = {}
    out: list[ActivationItem] = []
    for e in entries:
        item_id, process = e["id"], e["process"]
        first: date | None = None
        stored = _stored(item_id)
        if stored is not None:
            first = stored[0]
        if process != "none":
            if process not in states:
                states[process] = _process_state(process, repo)
            state, why = states[process]
            if state == "stale":
                out.append(
                    ActivationItem(
                        item_id, e["title"], e["target_date"], "blocked_stale", first, why, process
                    )
                )
                continue
            if state == "unknown":
                out.append(
                    ActivationItem(
                        item_id, e["title"], e["target_date"], "unknown", first, why, process
                    )
                )
                continue
        try:
            if e["detector"] == "manual":
                seen, detail = (stored is not None), (stored[1] if stored else "not marked")
            else:
                seen, detail = _detect(e["detector"])
        except Exception as exc:
            log.warning("activation detector %s failed", e["detector"], exc_info=True)
            out.append(
                ActivationItem(
                    item_id,
                    e["title"],
                    e["target_date"],
                    "unknown",
                    first,
                    f"detector failed: {type(exc).__name__}",
                    process,
                )
            )
            continue
        if seen:
            if e["detector"] != "manual":
                first = _record_seen(item_id, today, detail)
            out.append(
                ActivationItem(
                    item_id, e["title"], e["target_date"], "present", first, detail, process
                )
            )
        else:
            status: Status = "overdue" if today > e["target_date"] else "pending"
            out.append(
                ActivationItem(
                    item_id, e["title"], e["target_date"], status, first, detail, process
                )
            )
    return out


def summary_line(items: list[ActivationItem]) -> str:
    """``Activation: 6/10 present · overdue: a, b · stale: approval_service`` (the EOD line)."""
    present = sum(1 for i in items if i.status == "present")
    parts = [f"Activation: {present}/{len(items)} present"]
    overdue = [i.id for i in items if i.status == "overdue"]
    if overdue:
        parts.append("overdue: " + ", ".join(overdue))
    stale = sorted({i.process for i in items if i.status == "blocked_stale"})
    if stale:
        parts.append("stale: " + ", ".join(stale))
    unknown = sum(1 for i in items if i.status == "unknown")
    if unknown:
        parts.append(f"unknown: {unknown}")
    return " · ".join(parts)
