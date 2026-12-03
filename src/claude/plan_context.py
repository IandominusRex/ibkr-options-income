"""Today's plan as a prompt block for the candidate review, with the plan-blind holdout
(Mastermind B2 Task 13; spec §11.2; plan ruling R-D1).

A share of scans (``mastermind.holdout_pct``, 25) is held out: its reviewer is not shown the plan,
so the record can say whether a reviewer that sees it anchors on it. The scan's own id decides, so
the split is reproducible and blind to the candidates.

The block is language-model prose and says so in its header, which also says what it can do:
``plan_cap`` ships at R0, so Python applies none of the plan itself, while the reviewer's own cut
applies under the ``cut`` rung (R1, paper), so a stance can lower a put only through that cut. The
module is in ``fact_context.CONTEXT_MODULES``: an edit here opens a new B1 measurement window.

It prints **no id of the brief's**
(``BK#``, ``MK#``, ``EV#``, ``NM#``, ``TR#`` and the menus' ``BL#``, ``RP#``, ``PQ#``): those ids
are positional, and the same id names another fact in the reviewer's prompt. An event end reads
"until an event", a falsifier as its fact's key, direction and level, and the items' reasons and
notes are left out. A cap reads as Python reads it (``plan_view``).

Enrichment tier: the block reaches the strategist prompt and the review-reuse fingerprint
(``PlanBlock.key``) and nothing else. The local Ollama reviewer gets none. It is read through
``src/common/brief_view.py`` (``mode=ro``) and is never imported by ``engine/``, ``execution/``
or ``strategies/`` (``tests/test_eval_skills.py``). Never raises: a plan that cannot be read is
no plan.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from src.common import brief_view
from src.common.brief_view import FalsifierView, PlanItemView
from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_ZERO_CAP = ("no_adds", "reduce")


@dataclass(frozen=True, slots=True)
class PlanBlock:
    """What one scan's reviewer is told of today's plan. ``shown`` is True when it sees it, False
    when the scan is held out, None when there is no plan. ``brief_id`` is the plan's newest brief
    or amendment. ``key`` is what the review-reuse fingerprint carries."""

    text: str  # "" when there is no plan or the scan is held out
    shown: bool | None
    brief_id: int | None
    key: str  # "none" | "held:<brief id>" | "shown:<brief id>"


NO_PLAN = PlanBlock("", None, None, "none")


def holdout(run_id: str, pct: int) -> bool:
    """True when the scan *run_id* is held out: ``int(sha256(run_id)[:8], 16) % 100 < pct``."""
    return int(hashlib.sha256(run_id.encode()).hexdigest()[:8], 16) % 100 < pct


def _lots(item: PlanItemView, limit: int) -> str:
    """The new lots the item allows, as ``plan_view`` reads its stance."""
    if item.stance in _ZERO_CAP:
        return "up to 0 new lots"
    if item.stance == "hold":
        return f"up to {max(0, min(item.max_new_lots, limit))} new lots"
    return "no cap on new lots"  # "add" has no effect (spec §9.3)


def _line(item: PlanItemView, falsifier: FalsifierView | None, limit: int) -> str:
    line = f"{item.symbol}: {item.stance}, {_lots(item, limit)}"
    if item.until_event:
        line += ", until an event"
    elif item.until_day:
        line += f", until {item.until_day}"
    if falsifier is not None:
        line += f"; falsifier {falsifier.key} {falsifier.direction} {falsifier.level:,.2f}"
    return line


def _render(day: date, written: datetime, items: Sequence[PlanItemView]) -> str:
    limit = int(get_config().mastermind.max_new_lots)
    falsifiers = {f.symbol: f for f in brief_view.falsifiers(day) if f.symbol}
    lines = [
        f"=== PLAN (written by a language model at {written.astimezone(UTC):%H:%M}Z; context for "
        "you, not a Python fact. Python applies none of it itself: only the cut you return can "
        "lower a size) ==="
    ]
    thesis = brief_view.thesis(day)
    prose = " ".join(thesis[0].split()) if thesis else ""
    if prose:
        lines.append(brief_view.strip_brief_ids(prose))
    lines += [_line(i, falsifiers.get(i.symbol), limit) for i in items]
    return "\n".join(lines)


def _build(names: Sequence[str], now: datetime, run_id: str) -> PlanBlock:
    at = now if now.tzinfo else now.replace(tzinfo=UTC)
    day = at.astimezone(_ET).date()
    if brief_view.day_state(day)[0] != "plan":
        return NO_PLAN
    everything = brief_view.plan_items(day, brief_view.planned_names(day))
    if not everything:
        return NO_PLAN
    newest = max(everything, key=lambda i: (i.created_at, i.brief_id))
    if holdout(run_id, int(get_config().mastermind.holdout_pct)):
        return PlanBlock("", False, newest.brief_id, f"held:{newest.brief_id}")
    wanted = {n.upper() for n in names}
    reviewed = [i for i in everything if i.symbol in wanted]
    return PlanBlock(
        _render(day, newest.created_at, reviewed),
        True,
        newest.brief_id,
        f"shown:{newest.brief_id}",
    )


def build(names: Sequence[str], now: datetime, run_id: str) -> PlanBlock:
    """The plan block for the scan *run_id* reviewing *names* at *now*: ``NO_PLAN`` when today
    (ET) has no CLI plan, an empty block marked not shown when the scan is held out, else the
    thesis and one line for each reviewed name that has an item."""
    try:
        return _build(names, now, run_id)
    except Exception:
        log.warning("plan context: today's plan could not be read", exc_info=True)
        return NO_PLAN
