"""Response models for ``GET /discretionary/*`` (Run 2 foundations Task 23).

Read-only views of the operator's manual order intents (``discretionary_intents``). The envelope
figures are percent of net liquidation (a loss counted positive), U_ew a ratio; unknown is ``null``,
never ``0``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from src.api.models.common import Envelope


class IntentNumbers(BaseModel):
    """The decision-time measurement the drain stored on the intent (``numbers``). A sell, which
    lowers risk and meets no budget, carries only ``over_budget`` and nothing else."""

    over_budget: bool = False
    s10_before: float | None = None
    s10_after: float | None = None
    s20_before: float | None = None
    s20_after: float | None = None
    uew_before: float | None = None
    uew_after: float | None = None
    t20_before: float | None = None
    t20_after: float | None = None
    s10_limit: float | None = None  # L(t): today's S10 limit
    s20_limit: float | None = None
    uew_limit: float | None = None
    t20_limit: float | None = None  # null: the T20 limit is not on
    budget: float | None = None
    budget_used_before: float | None = None
    budget_used_after: float | None = None
    budget_left_before: float | None = None
    budget_left_after: float | None = None
    mid: float | None = None
    measured_at: datetime | None = None


class DiscretionaryIntent(Envelope):
    id: int
    side: Literal["BUY", "SELL"]
    symbol: str
    qty: int
    status: Literal["pending", "sent", "refused", "cancelled", "expired"]
    created_at: datetime
    decided_at: datetime | None = None
    requested_by: str
    reason: str | None = None  # the typed reason over the budget
    numbers: IntentNumbers | None = None
    order_ref: str | None = None
    result: str | None = None  # what the stock order did, or why it was refused
    reasons: list[str] = Field(default_factory=list)  # the gate's reason codes when refused
    expires_at: datetime  # created_at + 10 minutes: a pending intent cannot be sent after it


class DiscretionaryBudget(Envelope):
    """The 5-point budget (``envelope.discretionary_budget_points``) and how much of it the manual
    shares used when the newest intent was measured: the API cannot measure the book itself, so
    ``used_points`` is the value the drain stored then, labelled with its time."""

    budget_points: float
    used_points: float | None = None
    left_points: float | None = None
    measured_at: datetime | None = None
    intent_id: int | None = None
    s10_target2_pct: float
