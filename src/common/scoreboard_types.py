"""Plain types of the R6 scoreboard (Run 2 foundations Task 13), standard library only.

``MandateState`` lives here, not in ``src/reporting/scoreboard.py``, so the storage module that
keeps the daily state (``src/storage/stabilisation.py``) never imports the reporting tier, and the
scoreboard builds the value. Deterministic tier: imports nothing from ``src``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

MandateStatus = Literal["in", "breach", "unmeasured"]
MandateLeg = Literal["beta", "drawdown"]


@dataclass(frozen=True, slots=True)
class MandateState:
    """The R6 mandate on one session (R-C4): ``breach`` names the first breached leg (beta, then
    drawdown), ``in`` means the drawdown leg is measured and nothing breaches, ``unmeasured`` that
    the account or benchmark series is missing. ``beta`` is the account's beta to the 50/50 over
    ``beta_window`` sessions (None until 20 exist); the drawdowns are percent from each series' own
    run high."""

    state: MandateStatus
    leg: MandateLeg | None
    beta: float | None
    beta_window: int | None
    dd_account: float | None
    dd_benchmark: float | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> MandateState:
        return cls(
            state=raw.get("state", "unmeasured"),  # type: ignore[arg-type]
            leg=raw.get("leg"),  # type: ignore[arg-type]
            beta=raw.get("beta"),  # type: ignore[arg-type]
            beta_window=raw.get("beta_window"),  # type: ignore[arg-type]
            dd_account=raw.get("dd_account"),  # type: ignore[arg-type]
            dd_benchmark=raw.get("dd_benchmark"),  # type: ignore[arg-type]
        )
