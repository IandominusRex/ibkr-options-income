"""Response models for ``GET /scoreboard`` (Run 2 foundations Task 14).

Every ``Scoreboard`` field, plus the protection statuses. Unknown is ``null``, never ``0``; the
percent figures are percents, the drawdowns positive points. ``by_book`` carries the six books'
P&L in dollars (``manual`` apart from every system figure; a book that could not be read is left
out and named in ``gaps``).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from src.api.models.common import Envelope


class MandateStateOut(BaseModel):
    state: Literal["in", "breach", "unmeasured"]
    leg: Literal["beta", "drawdown"] | None = None
    beta: float | None = None
    beta_window: int | None = None  # sessions the beta covers (60 or 20)
    dd_account: float | None = None
    dd_benchmark: float | None = None


class ProtectionStatusOut(BaseModel):
    name: str
    value: str  # on / record / off, "on (15%)" for the slow breaker, the bridge's own states
    changed_at: datetime | None = None  # the switch record's set_at; null = never set (default)
    last_fired: date | None = None  # null = never, or not recorded


class ScoreboardOut(Envelope):
    run: int | None = None
    start: date | None = None
    today: date
    nlv_usd: float | None = None
    return_pct: float | None = None
    bench_return_pct: float | None = None
    excess_pct: float | None = None
    drawdown_pct: float | None = None
    bench_drawdown_pct: float | None = None
    mandate: MandateStateOut
    beta20: float | None = None
    beta60: float | None = None
    by_book: dict[str, float] = Field(default_factory=dict)
    legs: dict[str, float] = Field(default_factory=dict)  # excess pts by market leg: up, calm, down
    put_write_pct: float | None = None  # the put-write diagnostic [M], omits the roll policy
    funds: dict[str, float | None] = Field(default_factory=dict)
    run1_line: str | None = None
    gaps: list[str] = Field(default_factory=list)
    protections: list[ProtectionStatusOut] = Field(default_factory=list)
