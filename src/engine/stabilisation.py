"""The P7 stabilisation gate, the pure rule (Mastermind spec §6A P7, rulings R9, D22, D29).

The gate is shut while any of these holds (each a reason code):

* ``envelope_not_on``: ``envelope_enforce`` does not read ``on``, or the process is live;
* ``over_limit_streak``: S10_gross above L(t) on more than 5 consecutive measured sessions;
* ``mandate_breach``: a ``breach`` mandate state on any of the last 20 sessions;
* ``canary_failed``: a canary set that did not reject on any of the last 10 sessions;
* ``canary_history_short``: fewer than 10 canary sessions in the current run (P9: the gate opens
  only after 10 clean canary sessions).

Deterministic tier: pure, no I/O. ``src/storage/stabilisation.py`` gathers the inputs and stores
one row per session.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

MandateState = Literal["in", "breach", "unmeasured"]
CanaryDay = Literal["pass", "fail"]

OVER_LIMIT_SESSIONS = 5
MANDATE_SESSIONS = 20
CANARY_SESSIONS = 10


@dataclass(frozen=True, slots=True)
class GateInputs:
    enforce: str
    is_live: bool
    over_limit: Sequence[bool]  # per measured session since the glide started, oldest first
    mandate: Sequence[MandateState]  # per session of the current run, oldest first
    canaries: Sequence[CanaryDay]  # per session of the current run, oldest first


@dataclass(frozen=True, slots=True)
class GateState:
    open: bool
    reasons: tuple[str, ...]


def _trailing_true(flags: Sequence[bool]) -> int:
    n = 0
    for f in reversed(flags):
        if not f:
            break
        n += 1
    return n


def gate_state(inp: GateInputs) -> GateState:
    reasons: list[str] = []
    if inp.is_live or inp.enforce != "on":
        reasons.append("envelope_not_on")
    if _trailing_true(inp.over_limit) > OVER_LIMIT_SESSIONS:
        reasons.append("over_limit_streak")
    if "breach" in list(inp.mandate)[-MANDATE_SESSIONS:]:
        reasons.append("mandate_breach")
    recent = list(inp.canaries)[-CANARY_SESSIONS:]
    if "fail" in recent:
        reasons.append("canary_failed")
    if len(recent) < CANARY_SESSIONS:
        reasons.append("canary_history_short")
    return GateState(open=not reasons, reasons=tuple(reasons))
