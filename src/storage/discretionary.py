"""The ``discretionary_intents`` table: the operator's ``/buy`` and ``/sell`` requests (Run 2
foundations Task 21; rulings R-E1 to R-E3).

One row per request. It is ``pending`` until it is decided, once: ``sent``, ``refused``,
``cancelled`` or ``expired`` (a pending intent older than ten minutes), and a decided or expired
intent can never be sent. Deterministic tier (on ``tests/test_regime_fence.py``'s list): imports
nothing from enrichment. The only writers are the Telegram handlers and the command drain in
``approval_service``; the API reads an intent through its own read-only engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import update

from src.storage.db import session_scope
from src.storage.models import DiscretionaryIntentRow

INTENT_TTL_MINUTES = 10
TERMINAL = ("sent", "refused", "cancelled", "expired")


@dataclass(frozen=True, slots=True)
class DiscretionaryIntent:
    id: int
    side: str
    symbol: str
    qty: int
    status: str
    created_at: datetime
    decided_at: datetime | None
    requested_by: str
    reason: str | None
    numbers: dict[str, Any] | None
    order_ref: str | None
    result: str | None


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _plain(row: DiscretionaryIntentRow) -> DiscretionaryIntent:
    return DiscretionaryIntent(
        id=row.id,
        side=row.side,
        symbol=row.symbol,
        qty=row.qty,
        status=row.status,
        created_at=row.created_at,
        decided_at=row.decided_at,
        requested_by=row.requested_by,
        reason=row.reason,
        numbers=row.numbers,
        order_ref=row.order_ref,
        result=row.result,
    )


def create_intent(side: str, symbol: str, qty: int, by: str) -> int:
    """A new ``pending`` intent; returns its id (the ``manual:<id>`` ref and the card's id)."""
    with session_scope() as s:
        row = DiscretionaryIntentRow(
            side=side.upper(), symbol=symbol.upper(), qty=int(qty), requested_by=by
        )
        s.add(row)
        s.flush()
        return row.id


def load_intent(intent_id: int) -> DiscretionaryIntent | None:
    with session_scope() as s:
        row = s.get(DiscretionaryIntentRow, intent_id)
        return None if row is None else _plain(row)


def set_status(
    intent_id: int,
    status: str,
    *,
    result: str | None = None,
    reason: str | None = None,
    numbers: dict[str, Any] | None = None,
    order_ref: str | None = None,
    expect: tuple[str, ...] = ("pending",),
) -> bool:
    """Move an intent to *status*, atomically, when its status is one of *expect* (``pending`` by
    default): False when it is missing or already decided (a repeated tap, or an expired intent,
    never acts twice). ``status="pending"`` keeps it pending and only records *numbers* / *reason*.
    A terminal status stamps ``decided_at``. A claimed (``sent``) intent the stock order path then
    refuses moves on to ``refused`` with ``expect=("sent",)``."""
    values: dict[str, Any] = {"status": status}
    if result is not None:
        values["result"] = result
    if reason is not None:
        values["reason"] = reason
    if numbers is not None:
        values["numbers"] = numbers
    if order_ref is not None:
        values["order_ref"] = order_ref
    if status in TERMINAL:
        values["decided_at"] = datetime.now(UTC).replace(tzinfo=None)
    with session_scope() as s:
        res = s.execute(
            update(DiscretionaryIntentRow)
            .where(
                DiscretionaryIntentRow.id == intent_id, DiscretionaryIntentRow.status.in_(expect)
            )
            .values(**values)
        )
        return int(getattr(res, "rowcount", 0) or 0) > 0


def record_result(intent_id: int, result: str, *, order_ref: str | None = None) -> None:
    """The stock order's outcome, written after the intent was claimed ``sent`` (the claim is the
    atomic step; this only fills in the line)."""
    with session_scope() as s:
        row = s.get(DiscretionaryIntentRow, intent_id)
        if row is None:
            return
        row.result = result
        if order_ref is not None:
            row.order_ref = order_ref


def expire_stale(now: datetime) -> int:
    """Pending intents older than ten minutes become ``expired`` (R-E3); returns how many."""
    cutoff = _naive_utc(now) - timedelta(minutes=INTENT_TTL_MINUTES)
    with session_scope() as s:
        res = s.execute(
            update(DiscretionaryIntentRow)
            .where(
                DiscretionaryIntentRow.status == "pending",
                DiscretionaryIntentRow.created_at < cutoff,
            )
            .values(status="expired", decided_at=_naive_utc(now))
        )
        return int(getattr(res, "rowcount", 0) or 0)
