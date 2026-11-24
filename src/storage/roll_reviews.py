"""The structured roll review beside the decision it reviewed (Mastermind B1 Task 16, R-E3).

Claude's roll review is a recommendation (``roll`` / ``hold`` / ``close``), an optional stated
stance against the roll policy's proposal and the fact ids it relied on. Python reduces both the
policy's action and the recommendation to a *family* (``roll``; ``close``; ``hold``, which also
covers ``assign`` and ``let_called_away``) and derives the stance from them: the stance that is
scored is the derived one. A stated stance that contradicts it is stored and flagged
(``stance_mismatch``).

The only writer of ``roll_reviews`` is this module, called by the monitor after
``roll_answers.record_decision``. A record for the measurement and the X1 proposals: no gate, size
or order reads it. A write swallows and logs its error.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from src.storage.db import session_scope
from src.storage.models import RollReviewRow

log = logging.getLogger(__name__)

Family = Literal["roll", "close", "hold"]
Stance = Literal["agree", "disagree"]


def family(action: str) -> Family:
    """``roll`` -> roll, ``close`` -> close; everything else (``hold``, ``assign``,
    ``let_called_away``, anything unrecognised) -> hold: leave the short as it is."""
    a = (action or "").strip().lower()
    if a == "roll":
        return "roll"
    if a == "close":
        return "close"
    return "hold"


def derived_stance(policy_action: str, recommendation: str) -> Stance:
    """``agree`` when the recommendation is in the policy action's family, else ``disagree``."""
    return "agree" if family(policy_action) == family(recommendation) else "disagree"


def record(
    *,
    position_symbol: str,
    con_id: int | None,
    answer_id: int | None,
    outcome_id: int | None,
    policy_action: str,
    review: Any,
) -> int | None:
    """Write one ``roll_reviews`` row for *review* (the grounded ``RollReview``) of the policy's
    *policy_action*; returns its id, or None when the write failed. Never raises."""
    try:
        derived = derived_stance(policy_action, review.recommendation)
        stated = review.stance
        with session_scope() as s:
            row = RollReviewRow(
                position_symbol=position_symbol[:32],
                con_id=con_id,
                answer_id=answer_id,
                outcome_id=outcome_id,
                policy_action=policy_action[:20],
                recommendation=str(review.recommendation)[:40],
                family=family(review.recommendation),
                stated_stance=stated,
                derived_stance=derived,
                stance_mismatch=stated is not None and stated != derived,
                evidence=list(review.evidence),
                rationale=review.rationale or "",
                risks=review.risks or "",
                backend=review.backend,
            )
            s.add(row)
            s.flush()
            return int(row.id)
    except Exception:
        log.warning(
            "roll_reviews: could not record the review of %s", position_symbol, exc_info=True
        )
        return None
