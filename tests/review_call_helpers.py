"""Plain ``ReviewCall`` / ``RollCall`` values for tests that stand in for the runner (Mastermind B1
Task 16): the scan and the monitor take the whole call, not just the reviews."""

from __future__ import annotations

from typing import Any

from src.claude.fact_context import FactContext
from src.claude.runner import ReviewCall, RollCall
from src.common.schemas import ClaudeReview, RollReview

EMPTY_CTX = FactContext("", {}, 0, "ctxversion00")


def review_call(reviews: list[ClaudeReview] | None = None, **over: Any) -> ReviewCall:
    fields: dict[str, Any] = dict(
        reviews=list(reviews or []),
        error=None if reviews else "no_review",
        backend="cli",
        model="cli-default",
        effort="default",
        prompt_version="2026-11-25.1",
        prompt_hash="promptsha000",
        ctx=EMPTY_CTX,
        ungrounded=0,
        invalid_ids=0,
        n_requested=len(reviews or []),
    )
    fields.update(over)
    return ReviewCall(**fields)


def roll_call(review: RollReview | None = None, **over: Any) -> RollCall:
    fields: dict[str, Any] = dict(
        review=review,
        error=None if review is not None else "no_review",
        backend="cli",
        model="cli-default",
        effort="default",
        prompt_version="2026-11-25.1",
        prompt_hash="promptsha000",
        ctx=EMPTY_CTX,
        ungrounded=0,
        invalid_ids=0,
    )
    fields.update(over)
    return RollCall(**fields)


def as_call(review_fn: Any) -> Any:
    """Wrap a test's ``review_candidates`` stand-in (returning a list of reviews) as a
    ``review_candidates_call`` stand-in (returning the whole call)."""

    def _call(*args: Any, **kwargs: Any) -> ReviewCall:
        return review_call(review_fn(*args, **kwargs))

    return _call
