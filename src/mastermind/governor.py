"""The call governor and the run records (Mastermind B2 Task 9; spec §9.4, D8, D17; plan R-C2).

Per plan day: one brief with ``1 + brief_retries`` calls; at most ``amendments_per_day`` amendment
calls, of which at most ``intraday_amendments_per_day`` come from intraday triggers. A call is one
stored ``mm_briefs`` row (every attempt has its own), so a retry spends the budget too. Past a
budget a run records ``missing`` with cause ``budget`` and calls nothing. Every run of the process
is one ``mm_runs`` row.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.config import get_config
from src.mastermind.store import MmBriefRow, MmRunRow, mastermind_session

log = logging.getLogger(__name__)

Kind = Literal["brief", "check", "amend"]


def phase(run_id: int, kind: str, text: str) -> None:
    """One INFO line for a phase of a run, always carrying the run id and its kind, so a run that
    hangs or dies leaves the phase it reached in the log (week review MM-3)."""
    log.info("mastermind run %d (%s): %s", run_id, kind, text)


@dataclass(frozen=True, slots=True)
class Budget:
    kind: str
    allowed: bool
    cause: str | None  # "budget" when not allowed


def calls_left(kind: Kind, plan_day: date, *, intraday: bool, session: Session) -> int:
    """The calls *plan_day*'s budget still allows a run of *kind*. A brief has ``1 +
    brief_retries`` until one run ends ``ok``; an amendment what is left of the day's amendment
    calls (an *intraday* one also of the intraday share); a check makes no call."""
    cfg = get_config().mastermind
    if kind == "brief":
        done = session.scalar(
            select(MmRunRow.id)
            .where(MmRunRow.kind == "brief", MmRunRow.day == plan_day, MmRunRow.status == "ok")
            .limit(1)
        )
        return 0 if done is not None else 1 + cfg.brief_retries
    if kind == "amend":
        made = session.scalars(
            select(MmBriefRow.trigger_ids).where(
                MmBriefRow.kind == "amend", MmBriefRow.day == plan_day
            )
        ).all()
        left = cfg.amendments_per_day - len(made)
        if intraday:  # an amendment a trigger caused carries its trigger ids
            left = min(left, cfg.intraday_amendments_per_day - sum(1 for ids in made if ids))
        return max(0, left)
    return 0


def may_run(kind: Kind, plan_day: date, *, intraday: bool, session: Session) -> Budget:
    """Whether a run of *kind* for *plan_day* may start."""
    if kind == "check" or calls_left(kind, plan_day, intraday=intraday, session=session) > 0:
        return Budget(kind, True, None)
    return Budget(kind, False, "budget")


def _naive_utc(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at


def close_stale_runs(now: datetime, timeout_minutes: float) -> int:
    """Close every run still ``running`` that started more than *timeout_minutes* before *now*:
    ``missing`` with cause ``killed``. The launcher kills a run past ``run_timeout_minutes`` and
    only one run is alive at a time, so such a row is a run that was killed (or whose process
    died): it would otherwise stay ``running`` for ever and the web and the reports would show a
    brief "running" days later (audit O2-F05, 2026-12-16). The number of rows closed."""
    cutoff = _naive_utc(now) - timedelta(minutes=timeout_minutes)
    closed = 0
    with mastermind_session() as s:
        for row in s.scalars(
            select(MmRunRow).where(MmRunRow.status == "running", MmRunRow.started_at < cutoff)
        ):
            row.status = "missing"
            row.cause = "killed"
            row.detail = "still running past the launcher's timeout; closed by the next run"
            row.finished_at = _naive_utc(now)
            closed += 1
    return closed


def open_run(kind: Kind, plan_day: date, now: datetime) -> int:
    """A new ``running`` row for a run of *kind* serving *plan_day*; its id. Runs the launcher
    killed earlier are closed first (``close_stale_runs``)."""
    close_stale_runs(now, get_config().mastermind.run_timeout_minutes)
    with mastermind_session() as s:
        row = MmRunRow(kind=kind, day=plan_day, started_at=_naive_utc(now), status="running")
        s.add(row)
        s.flush()
        run_id = int(row.id)
    phase(run_id, kind, "start")
    return run_id


def close_run(run_id: int, status: str, cause: str | None = None, detail: str = "") -> None:
    """End a run: ``ok``, or ``missing`` with its cause (plan R-C3)."""
    with mastermind_session() as s:
        row = s.get(MmRunRow, run_id)
        if row is None:
            return
        row.status = status
        row.cause = cause[:20] if cause else None
        row.detail = detail
        row.finished_at = _naive_utc(datetime.now(UTC))
        kind, stored = str(row.kind), row.cause
    phase(run_id, kind, f"end ({status}{', ' + stored if stored else ''})")
