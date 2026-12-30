"""The stored check results: one ``check_results`` row per symbol and check.

Written when a stock page is assembled and by the research worker's nightly warm refresh; read as
counts by the watchlist row. ``computed_at`` moves only when a check's state or number changes,
because the AI summary's cache key is the newest one."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.research.checks.engine import CheckState
from src.research.checks.payload import ChecksPayload
from src.research.store.models import CheckResultRow
from src.research.store.session import research_session


def save_checks(symbol: str, payload: ChecksPayload, *, now: datetime | None = None) -> None:
    """Store *payload*'s checks for *symbol*; a check no longer in the catalogue loses its row."""
    at = (now or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)
    upper = symbol.upper()
    fresh = {c.id: c for cat in payload.categories for c in cat.checks}
    with research_session() as session:
        stored = {
            r.check_id: r
            for r in session.scalars(select(CheckResultRow).where(CheckResultRow.symbol == upper))
        }
        for check_id in stored.keys() - fresh.keys():
            session.delete(stored[check_id])
        for check_id, check in fresh.items():
            threshold = None if isinstance(check.threshold, list) else check.threshold
            row = stored.get(check_id)
            if row is None:
                session.add(
                    CheckResultRow(
                        symbol=upper,
                        check_id=check_id,
                        state=check.state.value,
                        actual=check.actual,
                        threshold=threshold,
                        computed_at=at,
                    )
                )
            elif (row.state, row.actual, row.threshold) != (
                check.state.value,
                check.actual,
                threshold,
            ):
                row.state, row.actual, row.threshold = check.state.value, check.actual, threshold
                row.computed_at = at


def checks_summary(session: Session, symbol: str) -> dict[str, int]:
    """``{passed, evaluable, unknown}`` over the stored checks; all zero when none were stored."""
    counts: dict[str, int] = {
        state: n
        for state, n in session.execute(
            select(CheckResultRow.state, func.count())
            .where(CheckResultRow.symbol == symbol.upper())
            .group_by(CheckResultRow.state)
        )
    }
    passed = counts.get(CheckState.PASS.value, 0)
    return {
        "passed": passed,
        "evaluable": passed + counts.get(CheckState.FAIL.value, 0),
        "unknown": counts.get(CheckState.UNKNOWN.value, 0),
    }
