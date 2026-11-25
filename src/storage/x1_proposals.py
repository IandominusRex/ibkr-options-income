"""X1: Claude's tap-only roll-review proposals (Mastermind B1 Task 17, ruling R-E4).

When Claude's roll review (CLI backend, with at least one valid evidence id) names a different
family from the roll policy's and that family is ``close`` or ``hold``, it becomes a proposal:

* ``close``: the decision card gets a ``Close now (Claude)`` button whose tap goes through the
  existing ``close_short`` handler and ``position_manager.close_short_position``
  (``CloseReason.DEFENSIVE``);
* ``hold`` against a pending roll: the card says "Claude would let it assign: tap Reject to keep
  the short"; against an auto-approved roll or a ``close`` decision there is nothing to tap, so it
  is only recorded (``suppressed="no_tap"``).

At most ``claude.x1_max_per_day`` proposals are shown per ET day; the rest are recorded
(``suppressed="cap"``). ``roll`` against a non-roll policy is not an X1 proposal (it is scored as
no pick by the measurement). Every proposal is recorded, shown or not, tapped or not.

**Nothing here sends an order.** This module decides and records; a human's tap is the only thing
that closes anything, and the close itself is the existing path. The only writer of
``x1_proposals`` is this module. A write swallows and logs its error.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import func, select

from src.common.market_hours import today_et
from src.storage.db import session_scope
from src.storage.models import X1ProposalRow
from src.storage.roll_reviews import family

log = logging.getLogger(__name__)

Proposal = Literal["close", "hold"]


def decide(
    policy_action: str,
    recommendation: str,
    backend: str | None,
    valid_ids: int,
    *,
    auto_approved: bool,
    shown_today: int,
    cap: int,
) -> tuple[Proposal | None, bool, str | None]:
    """``(proposal, shown, suppressed)`` for one roll review (R-E4); pure.

    ``None`` as the proposal means there is nothing to record: the families agree, or the
    recommendation is ``roll``. Otherwise the proposal is ``close`` or ``hold`` and ``shown`` is
    True unless a reason in ``suppressed`` holds, checked in this order: the backend is not the
    CLI (``ollama``), no valid evidence id (``ungrounded``), a ``hold`` with nothing to tap against
    an auto-approved roll or a ``close`` decision (``no_tap``), a ``close`` against a roll that
    FULL autonomy has already queued (``roll_queued``: the roll is buying the same short back, so a
    second buy-back is never offered), the day's cap reached (``cap``).
    """
    theirs, ours = family(recommendation), family(policy_action)
    if theirs == ours or theirs == "roll":
        return None, False, None
    proposal: Proposal = "close" if theirs == "close" else "hold"
    if backend != "cli":
        return proposal, False, "ollama"
    if valid_ids <= 0:
        return proposal, False, "ungrounded"
    if proposal == "hold" and (ours == "close" or (ours == "roll" and auto_approved)):
        return proposal, False, "no_tap"
    if proposal == "close" and ours == "roll" and auto_approved:
        return proposal, False, "roll_queued"
    if shown_today >= cap:
        return proposal, False, "cap"
    return proposal, True, None


def record(
    *,
    position_symbol: str,
    con_id: int | None,
    review_id: int | None,
    policy_action: str,
    proposal: str,
    shown: bool,
    suppressed: str | None,
    day: date | None = None,
) -> int | None:
    """Write one proposal row; returns its id, or None when the write failed. Never raises."""
    try:
        with session_scope() as s:
            row = X1ProposalRow(
                day=day or today_et(),
                position_symbol=position_symbol[:32],
                con_id=con_id,
                review_id=review_id,
                policy_action=policy_action[:20],
                proposal=proposal,
                shown=shown,
                suppressed=suppressed,
            )
            s.add(row)
            s.flush()
            return int(row.id)
    except Exception:
        log.warning(
            "x1_proposals: could not record a proposal for %s", position_symbol, exc_info=True
        )
        return None


def shown_today(day: date | None = None) -> int:
    """How many proposals were shown on ET *day* (default today). 0 when unreadable."""
    try:
        with session_scope() as s:
            return int(
                s.scalar(
                    select(func.count(X1ProposalRow.id)).where(
                        X1ProposalRow.day == (day or today_et()), X1ProposalRow.shown.is_(True)
                    )
                )
                or 0
            )
    except Exception:
        log.warning("x1_proposals: could not count today's proposals", exc_info=True)
        return 0


def mark_tapped(proposal_id: int, result: str) -> None:
    """Stamp the tap and what the close path did (``filled`` | ``partial`` | ``working`` |
    ``failed`` | ``skipped`` | ``not_open`` | ``no_quote`` | ``roll_pending``). Never raises."""
    try:
        with session_scope() as s:
            row = s.get(X1ProposalRow, proposal_id)
            if row is not None:
                row.tapped_at = datetime.now(UTC).replace(tzinfo=None)
                row.result = result[:20]
    except Exception:
        log.warning("x1_proposals: could not mark proposal %s tapped", proposal_id, exc_info=True)
