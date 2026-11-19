"""``GET /discretionary/intents/{id}`` and ``GET /discretionary/budget`` (Run 2 foundations Task 23).

Read-only, owner-only, through the API's read-only session on the trading database: the operator's
manual ``/buy`` and ``/sell`` intents as the drain wrote them. Nothing is computed from market data
and nothing is written; the web form's two writes are the ``discretionary_order`` and
``discretionary_confirm`` commands (``POST /commands``).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from src.api.deps import OwnerUser, TradingDb
from src.api.models.common import as_utc, as_utc_opt
from src.api.models.discretionary import DiscretionaryBudget, DiscretionaryIntent, IntentNumbers
from src.common.config import get_envelope_cfg
from src.storage.models import DiscretionaryIntentRow

router = APIRouter(tags=["discretionary"])

_TTL = timedelta(minutes=10)  # storage.discretionary.INTENT_TTL_MINUTES (the API never imports it)
_CODE = re.compile(r"[a-z][a-z0-9_]+")


def _numbers(raw: Any) -> IntentNumbers | None:
    if not isinstance(raw, dict):
        return None
    allowed = IntentNumbers.model_fields
    return IntentNumbers.model_validate({k: v for k, v in raw.items() if k in allowed})


def _reasons(result: str | None) -> list[str]:
    """The gate's codes from a refused intent's ``result`` (``refused: a, b`` at decision time,
    ``... refused at send time: a, b`` at send time)."""
    if not result or "refused" not in result:
        return []
    tail = result.split(":", 2)[-1] if "send time" in result else result.split(":", 1)[-1]
    return [c.strip() for c in tail.split(",") if _CODE.fullmatch(c.strip())]


@router.get("/discretionary/intents/{intent_id}", response_model=DiscretionaryIntent)
def get_intent(intent_id: int, _user: OwnerUser, db: TradingDb) -> DiscretionaryIntent:
    row = db.get(DiscretionaryIntentRow, intent_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No such intent")
    created = as_utc(row.created_at)
    status = row.status
    # A pending intent past its ten minutes reads expired here too: the drain's sweep only runs
    # when something touches it, and the API must not show a sendable card that cannot be sent.
    if status == "pending" and datetime.now(UTC) - created > _TTL:
        status = "expired"
    return DiscretionaryIntent(
        as_of=datetime.now(UTC),
        id=row.id,
        side=row.side,  # type: ignore[arg-type]
        symbol=row.symbol,
        qty=row.qty,
        status=status,  # type: ignore[arg-type]
        created_at=created,
        decided_at=as_utc_opt(row.decided_at),
        requested_by=row.requested_by,
        reason=row.reason,
        numbers=_numbers(row.numbers),
        order_ref=row.order_ref,
        result=row.result,
        reasons=_reasons(row.result) if status == "refused" else [],
        expires_at=created + _TTL,
    )


@router.get("/discretionary/budget", response_model=DiscretionaryBudget)
def get_budget(_user: OwnerUser, db: TradingDb) -> DiscretionaryBudget:
    cfg = get_envelope_cfg()
    now = datetime.now(UTC)
    budget = cfg.discretionary_budget_points
    rows = db.execute(
        select(DiscretionaryIntentRow)
        .where(DiscretionaryIntentRow.side == "BUY", DiscretionaryIntentRow.numbers.is_not(None))
        .order_by(DiscretionaryIntentRow.id.desc())
        .limit(20)
    ).scalars()
    for row in rows:
        used = (row.numbers or {}).get("budget_used_before")
        if isinstance(used, int | float):
            measured = (row.numbers or {}).get("measured_at")
            try:
                at = as_utc(datetime.fromisoformat(str(measured))) if measured else None
            except ValueError:
                at = None
            return DiscretionaryBudget(
                as_of=now,
                budget_points=budget,
                s10_target2_pct=cfg.s10_target2_pct,
                used_points=float(used),
                left_points=budget - float(used),
                measured_at=at or as_utc(row.created_at),
                intent_id=row.id,
            )
    return DiscretionaryBudget(as_of=now, budget_points=budget, s10_target2_pct=cfg.s10_target2_pct)
