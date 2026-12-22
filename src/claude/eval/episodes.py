"""The decision-episode record (Mastermind spec §11.2; Mastermind B1 Task 20; rulings R-F1 to R-F3
and R-F6).

An episode is a point where Python decided and a menu of items could have been picked instead.
The EOD run writes one row per episode from stored rows (``record_episodes``) and values every
item once its outcome can be known (``resolve_episodes``); the statistics module scores the
resolved rows (``load_episodes``). Nothing here reaches a gate, a weight or a size: the trading
path never reads a row back (the fence, ``tests/test_eval_skills.py`` and
``tests/test_mastermind_b1_fence.py``), and this module is the only writer of
``decision_episodes``.

Kinds (R-F1), each from its own stored rows, never before run 2's boundary instant:

* ``entry``: a cash-secured put of the verdict ledger. Menu ``"0"``..``"B"`` contracts (``B`` the
  card's size), baseline ``B``, Claude's pick ``claude_cut(B, max_contracts, backend)``, the dumb
  rule ``same_bet_halve``, always-skip ``"0"``. Cluster: the ET day.
* ``roll``: the first non-deferred ``source="policy"`` decision of a short on an ET day. Menu
  ``policy`` (what the policy's action does), ``close``, ``hold`` and, when the policy rolled,
  ``roll``. Claude's pick is ``policy`` when its derived family agrees with the policy's, else its
  family; a ``roll`` against a non-roll policy is off the menu and scores as no pick. The dumb rule
  is ``close``, always-skip ``hold``. Cluster: the short's symbol.
* ``blocked``: a non-Claude ``sizing_actions`` row (menu ``sent`` / ``deterministic``) and
  ``repair``: a ``repair_proposals`` row (menu ``take`` / ``skip``). Their values are copied from
  the stored shadow values. A proposal is built by the EOD run after it records the day's
  episodes, so a later run records it, under the proposal's own day.

Mastermind B2 (Task 14; pre-registration ``b2-v1``, plan rulings R-D2 to R-D4) adds:

* ``plan``: an auto-opened cash-secured put of the plan input's availability log
  (``plan_cap_records``, its ``queue`` row) that is also an ``entry`` that day. Menu ``"0"``..
  ``"B"`` contracts (``B`` the size the sender capped), baseline ``B``, Claude's pick the plan
  alone (``min(B, room)``; ``B`` for an ``add`` item), the entry's dumb rule and always-skip,
  valued exactly as an ``entry``. A lot held back for an amendment is missing ``paused``; one with
  no item on a day with a plan, ``omitted``; on a day with none, the brief run's cause.
* the Mastermind's views on ``blocked`` and ``repair`` (``attach_views``): the post-close brief of
  the viewed day answers them, and a later EOD run attaches its picks.

A pick's window is the stamp of the brief that made it, under ``b2-v1``.

Item values (R-F2) are dollars per episode, in the ``[rules, expiry]`` pair of the fixed valuation
(``valuation.py``): ``rules`` is the primary (§11.3), ``expiry`` the sensitivity. An item that
cannot be valued yet (an unsettled expiry, an open lot, no entry IV) leaves the row unresolved;
a value is never papered over with zero.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.claude.eval import valuation
from src.claude.eval.episode_stats import Episode
from src.claude.eval.sizing_counterfactual import _closes as _load_closes
from src.common import brief_view
from src.common.brief_view import BriefStamp
from src.common.config import get_config, get_regime_cfg
from src.common.market_hours import next_session
from src.common.schemas import OptionRight, OrderState
from src.common.universe import is_leveraged_etf
from src.engine.regime_limits import claude_cut
from src.reporting.legs import fill_economics
from src.storage import run_boundary
from src.storage.db import session_scope
from src.storage.models import (
    ApprovalRow,
    CandidateRow,
    ClaudeReviewRow,
    DecisionEpisodeRow,
    FillRow,
    OrderRow,
    PlanCapRecordRow,
    PortfolioSnapshotRow,
    RepairProposalRow,
    ReviewOutcomeRow,
    RollAnswerRow,
    RollReviewRow,
    SizingActionRow,
    VerdictLedgerRow,
)
from src.storage.roll_reviews import family

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_EPS = 1e-9
OPTION_MULTIPLIER = valuation.OPTION_MULTIPLIER
# How old a ``roll_answers`` mark may be and still stand for the option's mid and IV at a decision.
MARK_MAX_AGE = timedelta(minutes=30)
# How long after a decision a roll review call's outcome row is still read as that decision's call.
OUTCOME_WINDOW = timedelta(minutes=15)
_CLAUDE_KINDS = frozenset({"claude_cut", "claude_cut_unapplied"})
# The non-Claude sizing actions the brief's blocked-lot menu leaves out
# (``src/mastermind/trading_read.py``; a test keeps the two equal): Claude is never asked.
_UNSHOWN_BLOCKED = frozenset({"cc_breakout_floor"})
# The record-only ``sizing_actions`` kinds (review I-2, 2026-12-23): neither a menu item nor a
# ``blocked`` episode, since nothing was withheld (``open_iv_flag``) or sent (``vrp_lane_record``).
_RECORD_ONLY_KINDS = frozenset({"open_iv_flag", "vrp_lane_record"})
# The pre-registration this record is read under (R-F5; Task 22 writes it); every row's window
# names it. The report re-exports it.
PREREG_VERSION = "b1-v1"
# The Mastermind's records (R-D6): ``docs/runs/run-2/preregistration-mastermind-b2.md``.
PREREG_B2 = "b2-v1"
# The order states that mean a lot was queued and stayed so (``storage.orders``' active set).
_ACTIVE_ORDER = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.FILLED, OrderState.PARTIAL)


# --------------------------------------------------------------------------- #
# Time and the run boundary
# --------------------------------------------------------------------------- #


def _naive_utc(at: datetime) -> datetime:
    """The DB's form: UTC without a tzinfo (a naive value is taken as already UTC)."""
    return at.astimezone(UTC).replace(tzinfo=None) if at.tzinfo else at


def _et_bounds(day: date) -> tuple[datetime, datetime]:
    """[start, end) of an ET day as naive UTC datetimes."""
    nxt = day + timedelta(days=1)
    start = datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=_ET).astimezone(UTC)
    return start.replace(tzinfo=None), end.replace(tzinfo=None)


def _et_day(at: datetime) -> date:
    return at.replace(tzinfo=UTC).astimezone(_ET).date()


@dataclass(frozen=True)
class _Ctx:
    floor: datetime  # run 2's boundary instant (naive UTC): nothing earlier is recorded
    runs: tuple[tuple[int, datetime], ...]  # (run, boundary instant) for every marked run
    prereg: str

    def run_of(self, at: datetime) -> int:
        """The newest run whose boundary is at or before *at* (0 before the first)."""
        return max((r for r, b in self.runs if b <= at), default=0)


def _window(model: Any, effort: Any, prompt_hash: Any, context_version: Any, ctx: _Ctx) -> dict:
    """The measurement window an episode belongs to (spec §11.1)."""
    return {
        "model": model,
        "effort": effort,
        "prompt_hash": prompt_hash,
        "context_version": context_version,
        "prereg_version": ctx.prereg,
    }


# --------------------------------------------------------------------------- #
# Recording
# --------------------------------------------------------------------------- #


def record_episodes(day: date) -> int:
    """Write the episodes of ET *day* from the stored rows (and any earlier repair proposal not
    yet recorded), then attach the Mastermind's views to earlier days' episodes
    (``attach_views``); the number of rows written.

    Idempotent on ``episode_key`` (``<kind>:<ref>:<ET day>``): a second call writes nothing new,
    which is what the EOD re-run needs. Nothing is recorded before run 2's boundary instant (none
    at all while run 2 is unmarked). Each kind has its own session, so one source's failure leaves
    the others recorded. Never raises.
    """
    try:
        bounds = run_boundary.all_boundaries()
    except Exception:
        log.warning("episodes: run boundaries unreadable, nothing recorded", exc_info=True)
        return 0
    second = next((b for b in bounds if b.run == 2), None)
    if second is None:
        return 0
    ctx = _Ctx(
        _naive_utc(second.at),
        tuple((b.run, _naive_utc(b.at)) for b in bounds),
        PREREG_VERSION,
    )
    steps: tuple[tuple[str, Callable[[Session, date, _Ctx], int]], ...] = (
        ("entry", _record_entries),
        ("plan", _record_plans),  # after the entries: a plan episode needs the day's own
        ("roll", _record_rolls),
        ("blocked", _record_blocked),
        ("repair", _record_repairs),
    )
    written = 0
    for name, step in steps:
        try:
            with session_scope() as s:
                written += step(s, day, ctx)
        except Exception:
            log.warning("episodes: %s episodes not recorded for %s", name, day, exc_info=True)
    if written:
        log.info("episodes: recorded %d episode(s) for %s", written, day)
    attach_views(day)
    return written


def _existing_keys(s: Session, day: date) -> set[str]:
    return set(
        s.scalars(select(DecisionEpisodeRow.episode_key).where(DecisionEpisodeRow.day == day))
    )


def _holds(position: dict, underlying: str) -> bool:
    """True when a stored position (a ``PositionSnapshot`` dump) is stock or an option on
    *underlying*."""
    if not position.get("position"):
        return False
    return underlying in (position.get("underlying"), position.get("symbol"))


def _same_bet_halve(s: Session, cand: CandidateRow, day: date, size: int) -> str:
    """The dumb rule (R-F3): ``B // 2`` when the newest snapshot before the candidate holds the
    underlying, or a put was sold that ET day on another tech-linked name and this one is
    tech-linked; else ``B``."""
    snap = s.scalars(
        select(PortfolioSnapshotRow)
        .where(PortfolioSnapshotRow.captured_at <= cand.created_at)
        .order_by(PortfolioSnapshotRow.captured_at.desc(), PortfolioSnapshotRow.id.desc())
        .limit(1)
    ).first()
    if snap is not None and any(_holds(p, cand.underlying) for p in snap.positions or []):
        return str(size // 2)
    tech = {t.upper() for t in get_regime_cfg().tech_linked}
    if cand.underlying.upper() in tech:
        start, end = _et_bounds(day)
        names = s.scalars(
            select(CandidateRow.underlying)
            .join(FillRow, FillRow.candidate_id == CandidateRow.candidate_id)
            .where(
                FillRow.action == "SELL",
                FillRow.filled_at >= start,
                FillRow.filled_at < end,
                CandidateRow.right == "P",
            )
        ).all()
        if any(n.upper() in tech and n != cand.underlying for n in names):
            return str(size // 2)
    return str(size)


def _entry_pick(
    review: ClaudeReviewRow | None, outcome: ReviewOutcomeRow | None, size: int
) -> tuple[str | None, str | None]:
    """``(Claude's pick, missing cause)`` of an entry: one of the two is None."""
    if review is None:
        return None, (outcome.error if outcome is not None and outcome.error else "no_review")
    payload = review.payload or {}
    backend = review.backend or payload.get("backend")
    if backend == "ollama":
        return None, "ollama"
    if backend != "cli":
        return None, "no_review"
    suggested = payload.get("max_contracts")
    if isinstance(suggested, bool) or not isinstance(suggested, int):
        suggested = None
    if suggested is not None and not 0 <= suggested <= size:
        return None, "invalid"
    return str(claude_cut(size, suggested, "cli")), None


def _cut_applied(s: Session, candidate_id: str, day: date) -> bool:
    """True when a ``claude_cut`` sizing action on the candidate that ET day sent fewer contracts
    than the deterministic size: Claude's cut changed what was sent (Task 24; the tail rule reads
    only applied decisions). A record-only cut (``claude_cut_unapplied``) and a later review that
    kept the size are not applied."""
    return (
        s.scalars(
            select(SizingActionRow.id)
            .where(
                SizingActionRow.candidate_id == candidate_id,
                SizingActionRow.kind == "claude_cut",
                SizingActionRow.action_day == day,
                SizingActionRow.sent_contracts < SizingActionRow.deterministic_contracts,
            )
            .limit(1)
        ).first()
        is not None
    )


def _record_entries(s: Session, day: date, ctx: _Ctx) -> int:
    existing = _existing_keys(s, day)
    start, end = _et_bounds(day)
    ledger = s.scalars(
        select(VerdictLedgerRow)
        .where(
            VerdictLedgerRow.scan_date == day,
            VerdictLedgerRow.strategy == "cash_secured_put",
        )
        .order_by(VerdictLedgerRow.id)
    ).all()
    written = 0
    for lr in ledger:
        key = f"entry:{lr.candidate_id}:{day.isoformat()}"
        if key in existing or lr.updated_at < ctx.floor:
            continue
        try:
            with s.begin_nested():
                cand = s.scalar(
                    select(CandidateRow).where(CandidateRow.candidate_id == lr.candidate_id)
                )
                payload = (cand.payload if cand is not None else None) or {}
                size = int(payload.get("contracts") or 0)
                premium = float(payload.get("premium") or 0.0)
                if cand is None or payload.get("roll_from") or size < 1 or premium <= 0:
                    continue
                review = s.scalars(
                    select(ClaudeReviewRow)
                    .where(
                        ClaudeReviewRow.candidate_id == lr.candidate_id,
                        ClaudeReviewRow.created_at >= start,
                        ClaudeReviewRow.created_at < end,
                    )
                    .order_by(ClaudeReviewRow.id.desc())
                    .limit(1)
                ).first()
                outcome = (
                    s.get(ReviewOutcomeRow, review.outcome_id)
                    if review and review.outcome_id
                    else None
                )
                if outcome is None:
                    outcome = s.scalars(
                        select(ReviewOutcomeRow)
                        .where(ReviewOutcomeRow.kind == "review", ReviewOutcomeRow.ref == lr.run_id)
                        .order_by(ReviewOutcomeRow.id.desc())
                        .limit(1)
                    ).first()
                pick, cause = _entry_pick(review, outcome, size)
                stamp = review if review is not None else outcome
                applied = _cut_applied(s, lr.candidate_id, day)
                s.add(
                    DecisionEpisodeRow(
                        episode_key=key,
                        kind="entry",
                        run=ctx.run_of(lr.updated_at),
                        day=day,
                        cluster=day.isoformat(),
                        underlying=cand.underlying,
                        ref=lr.candidate_id[:64],
                        baseline=str(size),
                        claude_pick=pick,
                        dumb_pick=_same_bet_halve(s, cand, day, size),
                        skip_pick="0",
                        size=size,
                        missing_cause=cause,
                        inputs={
                            "candidate_id": lr.candidate_id,
                            "underlying": cand.underlying,
                            "right": cand.right,
                            "strike": cand.strike,
                            "expiry": cand.expiry.isoformat(),
                            "premium": premium,
                            "entry_iv": payload.get("current_iv"),
                            "action_day": day.isoformat(),
                            "contracts": size,
                            "applied": applied,
                        },
                        window=_window(
                            getattr(stamp, "model", None),
                            getattr(stamp, "effort", None),
                            getattr(stamp, "prompt_hash", None),
                            getattr(stamp, "context_version", None),
                            ctx,
                        ),
                    )
                )
            written += 1
        except Exception:
            log.warning("episodes: entry %s not recorded", lr.candidate_id, exc_info=True)
    return written


def _brief_window(stamp: BriefStamp) -> dict:
    """The measurement window of a pick the Mastermind made: its brief's stamp under ``b2-v1``."""
    return {
        "model": stamp.model,
        "effort": stamp.effort,
        "prompt_hash": stamp.prompt_hash,
        "context_version": stamp.context_version,
        "prereg_version": PREREG_B2,
    }


def _plan_pick(row: PlanCapRecordRow, size: int) -> tuple[str | None, str | None, dict]:
    """``(Claude's pick, missing cause, window)`` of a plan episode (R-D2): the plan alone."""
    unstamped = {
        **dict.fromkeys(("model", "effort", "prompt_hash", "context_version")),
        "prereg_version": PREREG_B2,
    }
    if row.why == "paused":  # held back for an amendment: never judged against the plan
        return None, "paused", unstamped
    if row.plan_state != "plan":
        state, cause = brief_view.day_state(row.day)
        return None, (cause or "no_plan") if state == "missing" else "omitted", unstamped
    stamp = brief_view.brief_by_id(row.brief_id) if row.brief_id is not None else None
    if stamp is None:  # a pick that cannot be placed in a window is no pick
        return None, "no_plan", unstamped
    room = size if row.plan_room is None else max(0, row.plan_room)  # no room: an "add" item
    return str(min(size, room)), None, _brief_window(stamp)


def _record_plans(s: Session, day: date, ctx: _Ctx) -> int:
    """R-D2: one ``plan`` episode per ``queue`` row of the availability log whose candidate is an
    ``entry`` episode of the day (so the ledger, the run boundary and the card's premium and IV
    are the entry's)."""
    existing = _existing_keys(s, day)
    rows = s.scalars(
        select(PlanCapRecordRow)
        .where(PlanCapRecordRow.day == day, PlanCapRecordRow.phase == "queue")
        .order_by(PlanCapRecordRow.id)
    ).all()
    written = 0
    for r in rows:
        key = f"plan:{r.candidate_id}:{day.isoformat()}"
        if key in existing or r.deterministic < 1:
            continue
        entry = s.scalar(
            select(DecisionEpisodeRow).where(
                DecisionEpisodeRow.episode_key == f"entry:{r.candidate_id}:{day.isoformat()}"
            )
        )
        if entry is None:
            continue
        try:
            with s.begin_nested():
                size = int(r.deterministic)  # what the sender capped, not a later re-scan's card
                pick, cause, window = _plan_pick(r, size)
                halved = entry.dumb_pick != entry.baseline
                s.add(
                    DecisionEpisodeRow(
                        episode_key=key,
                        kind="plan",
                        run=entry.run,
                        day=day,
                        cluster=day.isoformat(),
                        underlying=entry.underlying,
                        ref=entry.ref,
                        baseline=str(size),
                        claude_pick=pick,
                        dumb_pick=str(size // 2 if halved else size),
                        skip_pick="0",
                        size=size,
                        missing_cause=cause[:16] if cause else None,
                        inputs={
                            **entry.inputs,
                            "contracts": size,
                            "plan_room": r.plan_room,
                            "brief_id": r.brief_id,
                            "applied": bool(r.applied),
                        },
                        window=window,
                    )
                )
            written += 1
        except Exception:
            log.warning("episodes: plan %s not recorded", r.candidate_id, exc_info=True)
    return written


def _short_matches(position: dict, answer: RollAnswerRow) -> bool:
    if position.get("sec_type") != "OPT" or not (position.get("position") or 0) < 0:
        return False
    if answer.con_id is not None:
        return position.get("con_id") == answer.con_id
    return position.get("symbol") == answer.position_symbol


def _short_position(s: Session, answer: RollAnswerRow) -> dict | None:
    """The short's stored position (strike, right, expiry, size, credit) from the newest snapshot
    within a day before the decision."""
    snaps = s.scalars(
        select(PortfolioSnapshotRow)
        .where(
            PortfolioSnapshotRow.captured_at <= answer.created_at,
            PortfolioSnapshotRow.captured_at >= answer.created_at - timedelta(days=1),
        )
        .order_by(PortfolioSnapshotRow.captured_at.desc(), PortfolioSnapshotRow.id.desc())
        .limit(6)
    ).all()
    for snap in snaps:
        for p in snap.positions or []:
            if _short_matches(p, answer):
                return p
    return None


def _decision_mark(s: Session, answer: RollAnswerRow) -> RollAnswerRow | None:
    """The newest mark of the same short at or before the decision, no older than
    ``MARK_MAX_AGE``, with a usable mid."""
    stmt = select(RollAnswerRow).where(
        RollAnswerRow.kind == "mark",
        RollAnswerRow.created_at <= answer.created_at,
        RollAnswerRow.created_at >= answer.created_at - MARK_MAX_AGE,
        RollAnswerRow.mid.is_not(None),
    )
    if answer.con_id is not None:
        stmt = stmt.where(RollAnswerRow.con_id == answer.con_id)
    else:
        stmt = stmt.where(RollAnswerRow.position_symbol == answer.position_symbol)
    return s.scalars(stmt.order_by(RollAnswerRow.id.desc()).limit(1)).first()


def _new_leg(s: Session, answer: RollAnswerRow) -> dict | None:
    """The rolled-into short of a ``roll`` decision, from the approval's frozen candidate."""
    approval = s.get(ApprovalRow, answer.approval_id) if answer.approval_id else None
    snap = approval.snapshot if approval is not None else None
    if not snap:
        return None
    iv = snap.get("current_iv")
    if not iv and snap.get("quote_iv"):
        iv = float(snap["quote_iv"]) * 100.0
    try:
        return {
            "candidate_id": str(snap["candidate_id"]),
            "right": str(snap["right"]),
            "strike": float(snap["strike"]),
            "expiry": str(snap["expiry"])[:10],
            "premium": float(snap["premium"]),
            "iv_pct": float(iv) if iv else None,
            "contracts": int(snap.get("contracts") or 1),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _roll_pick(
    s: Session, answer: RollAnswerRow, policy_family: str
) -> tuple[str | None, str | None, RollReviewRow | None, ReviewOutcomeRow | None]:
    """``(Claude's pick, missing cause, its review, its outcome)`` for a roll decision."""
    review = s.scalars(
        select(RollReviewRow)
        .where(RollReviewRow.answer_id == answer.id)
        .order_by(RollReviewRow.id.desc())
        .limit(1)
    ).first()
    outcome = s.get(ReviewOutcomeRow, review.outcome_id) if review and review.outcome_id else None
    if review is None:
        outcome = s.scalars(
            select(ReviewOutcomeRow)
            .where(
                ReviewOutcomeRow.kind == "roll",
                ReviewOutcomeRow.ref == answer.position_symbol,
                ReviewOutcomeRow.created_at >= answer.created_at,
                ReviewOutcomeRow.created_at <= answer.created_at + OUTCOME_WINDOW,
            )
            .order_by(ReviewOutcomeRow.id.asc())
            .limit(1)
        ).first()
        if outcome is None:
            return None, "not_asked", None, None
        return None, outcome.error or "no_review", None, outcome
    if review.backend == "ollama":
        return None, "ollama", review, outcome
    if review.backend != "cli":
        return None, "no_review", review, outcome
    if review.family == policy_family:
        return "policy", None, review, outcome
    if review.family == "roll":  # a roll against a policy that did not roll
        return None, "off_menu", review, outcome
    return review.family, None, review, outcome


def _record_rolls(s: Session, day: date, ctx: _Ctx) -> int:
    existing = _existing_keys(s, day)
    start, end = _et_bounds(day)
    decisions = s.scalars(
        select(RollAnswerRow)
        .where(
            RollAnswerRow.kind == "decision",
            RollAnswerRow.source == "policy",
            RollAnswerRow.action != "defer",
            RollAnswerRow.created_at >= max(start, ctx.floor),
            RollAnswerRow.created_at < end,
        )
        .order_by(RollAnswerRow.id)
    ).all()
    seen: set[str] = set()
    written = 0
    for d in decisions:
        ref = str(d.con_id) if d.con_id is not None else d.position_symbol
        key = f"roll:{ref}:{day.isoformat()}"
        if key in seen:  # only the short's first usable decision of the day is the episode
            continue
        if key in existing:
            seen.add(key)
            continue
        try:
            with s.begin_nested():
                pos = _short_position(s, d)
                mark = _decision_mark(s, d)
                if pos is None or mark is None:
                    log.info("episodes: no position or mark for roll decision %s", d.id)
                    continue
                policy_family = family(d.action or "")
                new_leg = _new_leg(s, d) if policy_family == "roll" else None
                if policy_family == "roll" and new_leg is None:
                    log.info("episodes: no rolled-into leg for roll decision %s", d.id)
                    continue
                pick, cause, review, outcome = _roll_pick(s, d, policy_family)
                items = ["policy", "close", "hold", *(["roll"] if new_leg else [])]
                if pick is not None and pick not in items:
                    pick, cause = None, "off_menu"
                qty = int(abs(pos.get("position") or 0))
                if qty < 1 or not pos.get("strike") or not pos.get("expiry"):
                    continue
                stamp = outcome
                s.add(
                    DecisionEpisodeRow(
                        episode_key=key,
                        kind="roll",
                        run=ctx.run_of(d.created_at),
                        day=day,
                        cluster=d.position_symbol[:40],
                        underlying=d.underlying,
                        ref=ref[:64],
                        baseline="policy",
                        claude_pick=pick,
                        dumb_pick="close",
                        skip_pick="hold",
                        size=qty,
                        missing_cause=cause,
                        inputs={
                            "con_id": d.con_id,
                            "symbol": d.position_symbol,
                            "underlying": d.underlying,
                            "right": str(pos.get("right")),
                            "strike": float(pos["strike"]),
                            "expiry": str(pos["expiry"])[:10],
                            "qty": qty,
                            "mid": float(mark.mid or 0.0),
                            "iv_pct": (float(mark.iv) * 100.0 if mark.iv and mark.iv > 0 else None),
                            "credit": abs(float(pos.get("avg_cost") or 0.0)) / OPTION_MULTIPLIER,
                            "spot": mark.spot,
                            "action_day": day.isoformat(),
                            "applied": False,  # X2 is R0 in B1: a roll pick is never applied
                            "policy_action": d.action,
                            "policy_family": policy_family,
                            "approval_id": d.approval_id,
                            "answer_id": d.id,
                            "new_leg": new_leg,
                        },
                        window=_window(
                            getattr(stamp, "model", None),
                            getattr(stamp, "effort", None),
                            getattr(stamp, "prompt_hash", None),
                            getattr(stamp, "context_version", None),
                            ctx,
                        ),
                    )
                )
            seen.add(key)
            written += 1
        except Exception:
            log.warning("episodes: roll decision %s not recorded", d.id, exc_info=True)
    return written


def _record_blocked(s: Session, day: date, ctx: _Ctx) -> int:
    existing = _existing_keys(s, day)
    rows = s.scalars(
        select(SizingActionRow)
        .where(
            SizingActionRow.action_day == day,
            SizingActionRow.kind.notin_(_CLAUDE_KINDS | _RECORD_ONLY_KINDS),
            SizingActionRow.created_at >= ctx.floor,
        )
        .order_by(SizingActionRow.id)
    ).all()
    written = 0
    for r in rows:
        key = f"blocked:{r.id}:{day.isoformat()}"
        if key in existing:
            continue
        s.add(
            DecisionEpisodeRow(
                episode_key=key,
                kind="blocked",
                run=ctx.run_of(r.created_at),
                day=day,
                cluster=day.isoformat(),
                underlying=r.underlying,
                ref=str(r.id),
                baseline="sent",
                claude_pick=None,
                dumb_pick="sent",
                skip_pick="sent",
                size=r.deterministic_contracts,
                missing_cause="not_asked",
                inputs={"action_id": r.id, "action_kind": r.kind},
                window=_window(None, None, None, None, ctx),
            )
        )
        written += 1
    return written


def _record_repairs(s: Session, day: date, ctx: _Ctx) -> int:
    """Every proposal of a day up to *day* with no episode yet, under its own day: the EOD run
    builds the day's proposals after it records the day's episodes."""
    existing = set(
        s.scalars(select(DecisionEpisodeRow.episode_key).where(DecisionEpisodeRow.kind == "repair"))
    )
    rows = s.scalars(
        select(RepairProposalRow)
        .where(RepairProposalRow.day <= day, RepairProposalRow.created_at >= ctx.floor)
        .order_by(RepairProposalRow.id)
    ).all()
    written = 0
    for r in rows:
        key = f"repair:{r.id}:{r.day.isoformat()}"
        if key in existing:
            continue
        s.add(
            DecisionEpisodeRow(
                episode_key=key,
                kind="repair",
                run=ctx.run_of(r.created_at),
                day=r.day,
                cluster=r.day.isoformat(),
                underlying=r.symbol,
                ref=str(r.id),
                baseline="take",
                claude_pick=None,
                dumb_pick="take",
                skip_pick="skip",
                size=0,
                missing_cause="not_asked",
                inputs={"proposal_id": r.id, "proposal_kind": r.kind},
                window=_window(None, None, None, None, ctx),
            )
        )
        written += 1
    return written


# --------------------------------------------------------------------------- #
# The Mastermind's views on blocked lots and repair proposals (R-D3, R-D4)
# --------------------------------------------------------------------------- #


def first_brief_day() -> date | None:
    """The first session a Mastermind brief was run for, whatever came of it; None while it has
    never run (no ``data/mastermind.db``, as shipped)."""
    return min((r.day for r in brief_view.runs(date.min) if r.kind == "brief"), default=None)


def _was_on_the_menu(s: Session, row: DecisionEpisodeRow, at: datetime) -> bool:
    """True when *row*'s lot or proposal existed, undecided, at the brief's instant *at*."""
    if row.kind == "blocked":
        action = s.get(SizingActionRow, int(row.inputs["action_id"]))
        return action is not None and _naive_utc(action.created_at) <= _naive_utc(at)
    proposal = s.get(RepairProposalRow, int(row.inputs["proposal_id"]))
    if proposal is None or _naive_utc(proposal.created_at) > _naive_utc(at):
        return False
    return proposal.decided_at is None or _naive_utc(proposal.decided_at) > _naive_utc(at)


def _attach(s: Session, row: DecisionEpisodeRow, started: date) -> bool:
    """Attach the view of *row*'s day to it, or why there is none; True when the row changed."""
    if row.kind == "blocked" and row.inputs.get("action_kind") in _UNSHOWN_BLOCKED:
        return False
    brief = brief_view.brief_for_views(row.day)
    if brief is None:
        plan_day = next_session(row.day)
        if plan_day < started:  # before the Mastermind ran at all: it was never asked
            return False
        # that session's brief run, and never a later one's
        runs = [r for r in brief_view.runs(plan_day) if r.kind == "brief" and r.day == plan_day]
        row.missing_cause = ((runs[-1].cause if runs else None) or "no_plan")[:16]
        return True
    ref_id = row.inputs["action_id" if row.kind == "blocked" else "proposal_id"]
    found = brief_view.view_picks(row.day, row.kind).get(int(ref_id))
    if found is not None:
        row.claude_pick, row.missing_cause = found[0][:16], None
        row.window = _brief_window(brief)
        return True
    if _was_on_the_menu(s, row, brief.created_at):
        row.missing_cause = "omitted"
        return True
    return False


def attach_views(today: date) -> int:
    """Give every ``blocked`` and ``repair`` episode of a day before *today* that was not yet
    asked the view the Mastermind's brief of that day gave on it; the number of rows changed.

    A view matched by its row's id sets Claude's pick and the brief's window. A lot or proposal on
    that brief's menu with no view is ``omitted``; one that was not on it (the covered-call floor,
    a row made after the brief ran, a proposal already decided) stays ``not_asked``. A day whose
    next session got no brief takes that run's cause, or ``no_plan``. Days from before the
    Mastermind first ran are left alone, so nothing changes while it is off. Idempotent: a row
    that has a pick or a cause of its own is never touched again. Never raises.
    """
    changed = 0
    try:
        started = first_brief_day()
        if started is None:
            return 0
        with session_scope() as s:
            rows = s.scalars(
                select(DecisionEpisodeRow)
                .where(
                    DecisionEpisodeRow.kind.in_(("blocked", "repair")),
                    DecisionEpisodeRow.claude_pick.is_(None),
                    DecisionEpisodeRow.missing_cause == "not_asked",
                    DecisionEpisodeRow.day < today,
                )
                .order_by(DecisionEpisodeRow.id)
            ).all()
            for row in rows:
                try:
                    with s.begin_nested():
                        changed += _attach(s, row, started)
                except Exception:
                    log.warning("episodes: no view for %s", row.episode_key, exc_info=True)
    except Exception:
        log.warning("episodes: the Mastermind's views were not attached", exc_info=True)
        return 0
    if changed:
        log.info("episodes: %d episode(s) took the Mastermind's view or why there is none", changed)
    return changed


# --------------------------------------------------------------------------- #
# Valuation
# --------------------------------------------------------------------------- #

Menu = dict[str, list[float | None]]


def _rule_lines(underlying: str, right: str, action_day: date, expiry: date, *, loss: bool) -> dict:
    """The profit-take and (for a leveraged ETF, when *loss*) loss lines the wheel's own rules
    use, as ``valuation.rules_value`` keywords."""
    from src.execution.profit_take import resolve_profit_take_pct  # lazy: the trading path's rule

    cfg = get_config()
    profit_pct = resolve_profit_take_pct(
        cfg.scheduler,
        OptionRight.PUT if right == "P" else OptionRight.CALL,
        (expiry - action_day).days,
    )
    loss_multiple = (
        float(getattr(cfg.automation, "max_loss_multiple", 0.0) or 0.0)
        if loss and is_leveraged_etf(underlying)
        else 0.0
    )
    return {"profit_pct": profit_pct, "loss_multiple": loss_multiple}


@dataclass(frozen=True)
class _Lot:
    """What a candidate's fills say: ``none`` (never sold), ``open`` (sold, neither bought back
    nor settled) or ``done`` with its realised dollars per contract and the day it ended."""

    state: Literal["none", "open", "done"]
    per_contract: float = 0.0
    exit_day: date | None = None
    qty: int = 0


def _lot(
    s: Session,
    candidate_id: str,
    *,
    underlying: str,
    strike: float,
    right: str,
    expiry: date,
    action_day: date,
    today: date,
) -> _Lot:
    """The realised value per contract of a sold lot (the exact value of R-F2), the way
    ``sizing_counterfactual._traded_per_contract`` takes it: bought back in full, what the fills
    earned; ran to its expiry, the entry premium less intrinsic value at the expiry close."""
    fills = list(s.scalars(select(FillRow).where(FillRow.candidate_id == candidate_id)).all())
    econ = fill_economics(fills)
    if econ.entry_qty <= 0:
        return _Lot("none")
    buys = [f for f in fills if (f.action or "SELL").upper() == "BUY"]
    if sum(f.filled_qty for f in buys) + _EPS >= econ.entry_qty:
        per = (econ.credit - econ.debit - econ.commissions) / econ.entry_qty
        return _Lot("done", per, max(_et_day(f.filled_at) for f in buys), econ.entry_qty)
    if expiry >= today:
        return _Lot("open")
    close = valuation.expiry_close(_load_closes(s, underlying, action_day, expiry), expiry)
    if close is None:
        return _Lot("open")
    per = (econ.entry_premium - valuation.intrinsic(strike, right, close)) * OPTION_MULTIPLIER - (
        econ.commissions / econ.entry_qty
    )
    return _Lot("done", per, expiry, econ.entry_qty)


def _resolve_entry(s: Session, row: DecisionEpisodeRow, today: date) -> tuple[Menu, float] | None:
    i = row.inputs
    underlying, right = str(i["underlying"]), str(i["right"])
    strike, premium, iv = float(i["strike"]), float(i["premium"]), i.get("entry_iv")
    expiry, action_day = date.fromisoformat(i["expiry"]), date.fromisoformat(i["action_day"])
    lot = _lot(
        s,
        str(i["candidate_id"]),
        underlying=underlying,
        strike=strike,
        right=right,
        expiry=expiry,
        action_day=action_day,
        today=today,
    )
    if lot.state == "open":
        return None
    if lot.state == "done":
        assert lot.exit_day is not None
        per_rules = per_expiry = lot.per_contract
        exit_day = lot.exit_day
    else:
        if expiry >= today:
            return None  # not yet settled
        closes = _load_closes(s, underlying, action_day, expiry)
        expiry_v = valuation.expiry_value(premium, strike, right, expiry, closes)
        rules = valuation.rules_value(
            premium,
            strike,
            right,
            action_day,
            expiry,
            iv,
            closes,
            **_rule_lines(underlying, right, action_day, expiry, loss=True),
        )
        if expiry_v is None or rules is None:
            return None  # no settled expiry bar, or no entry IV: never zero, never guessed
        per_expiry, (per_rules, exit_day) = expiry_v, rules
    size = int(row.size)
    menu: Menu = {str(k): [k * per_rules, k * per_expiry] for k in range(size + 1)}
    ru = size * valuation.risk_unit_days(strike, iv, action_day, expiry, exit_day)
    return menu, ru


def _realised_roll(s: Session, i: dict, new_leg: dict, today: date) -> tuple[float, date] | None:
    """The realised value of a roll that was taken: the old short bought back at what its fills
    paid, plus the new short's realised value per contract (R-F2: the taken item is replaced by
    its realised value once its fills close). None while it is not filled or still open."""
    if not i.get("approval_id"):
        return None
    order = s.scalars(select(OrderRow).where(OrderRow.approval_id == i["approval_id"])).first()
    if order is None or not (order.filled_qty or 0) > 0:
        return None
    buys = s.scalars(
        select(FillRow).where(FillRow.order_id == order.id, FillRow.action == "BUY")
    ).all()
    if not buys:
        return None
    paid = sum(f.avg_price * f.filled_qty * OPTION_MULTIPLIER + (f.commission or 0.0) for f in buys)
    lot = _lot(
        s,
        new_leg["candidate_id"],
        underlying=str(i["underlying"]),
        strike=new_leg["strike"],
        right=new_leg["right"],
        expiry=date.fromisoformat(new_leg["expiry"]),
        action_day=date.fromisoformat(i["action_day"]),
        today=today,
    )
    if lot.state != "done" or lot.exit_day is None:
        return None
    return -paid + lot.per_contract * lot.qty, lot.exit_day


def _resolve_roll(s: Session, row: DecisionEpisodeRow, today: date) -> tuple[Menu, float] | None:
    i = row.inputs
    underlying, right = str(i["underlying"]), str(i["right"])
    strike, qty, mid = float(i["strike"]), int(i["qty"]), float(i["mid"])
    credit, iv = float(i["credit"]), i.get("iv_pct")
    expiry, action_day = date.fromisoformat(i["expiry"]), date.fromisoformat(i["action_day"])
    buy_back = -mid * OPTION_MULTIPLIER * qty

    pair: dict[str, tuple[float, float] | None] = {"close": (buy_back, buy_back), "hold": None}
    exit_day: dict[str, date] = {"close": action_day}
    if expiry < today:  # hold: the profit-take walk on the original credit, else -intrinsic
        closes = _load_closes(s, underlying, action_day, expiry)
        expiry_v = valuation.expiry_value(credit, strike, right, expiry, closes)
        rules = valuation.rules_value(
            credit,
            strike,
            right,
            action_day,
            expiry,
            iv,
            closes,
            **_rule_lines(underlying, right, action_day, expiry, loss=False),
        )
        if expiry_v is not None and rules is not None:
            base = credit * OPTION_MULTIPLIER
            pair["hold"] = ((rules[0] - base) * qty, (expiry_v - base) * qty)
            exit_day["hold"] = rules[1]

    new = i.get("new_leg")
    if new:
        n_expiry = date.fromisoformat(new["expiry"])
        realised = _realised_roll(s, i, new, today)
        if realised is not None:
            pair["roll"] = (realised[0], realised[0])
            exit_day["roll"] = realised[1]
        else:
            pair["roll"] = None
            if n_expiry < today:
                n_closes = _load_closes(s, underlying, action_day, n_expiry)
                n_exp_v = valuation.expiry_value(
                    new["premium"], new["strike"], new["right"], n_expiry, n_closes
                )
                n_rules = valuation.rules_value(
                    new["premium"],
                    new["strike"],
                    new["right"],
                    action_day,
                    n_expiry,
                    new["iv_pct"],
                    n_closes,
                    **_rule_lines(underlying, new["right"], action_day, n_expiry, loss=True),
                )
                if n_exp_v is not None and n_rules is not None:
                    nq = int(new["contracts"])
                    pair["roll"] = (
                        buy_back + n_rules[0] * nq,
                        buy_back + n_exp_v * nq,
                    )
                    exit_day["roll"] = n_rules[1]
    if any(v is None for v in pair.values()):
        return None
    values = {k: v for k, v in pair.items() if v is not None}
    policy = str(i["policy_family"])
    menu: Menu = {"policy": list(values[policy]), **{k: list(v) for k, v in values.items()}}
    if policy == "roll":
        n = i["new_leg"]
        ru = int(n["contracts"]) * valuation.risk_unit_days(
            n["strike"],
            n["iv_pct"],
            action_day,
            date.fromisoformat(n["expiry"]),
            exit_day["roll"],
        )
    else:
        ru = qty * valuation.risk_unit_days(strike, iv, action_day, expiry, exit_day[policy])
    return menu, ru


def _resolve_blocked(s: Session, row: DecisionEpisodeRow) -> tuple[Menu, None] | None:
    action = s.get(SizingActionRow, int(row.inputs["action_id"]))
    if action is None or action.resolved_at is None:
        return None
    return {
        "sent": [0.0, 0.0],
        "deterministic": [action.shadow_pnl_rules, action.shadow_pnl_expiry],
    }, None


def _repair_menu(s: Session, row: DecisionEpisodeRow) -> Menu | None:
    proposal = s.get(RepairProposalRow, int(row.inputs["proposal_id"]))
    if proposal is None or proposal.shadow_value is None:
        return None
    v = float(proposal.shadow_value)
    return {"take": [v, v], "skip": [0.0, 0.0]}


def _resolve_one(
    s: Session, row: DecisionEpisodeRow, today: date
) -> tuple[Menu, float | None] | None:
    if row.kind in ("entry", "plan"):  # a plan episode is valued exactly as an entry (R-D2)
        return _resolve_entry(s, row, today)
    if row.kind == "roll":
        return _resolve_roll(s, row, today)
    if row.kind == "blocked":
        return _resolve_blocked(s, row)
    if row.kind == "repair":
        menu = _repair_menu(s, row)
        return None if menu is None else (menu, None)
    return None


def resolve_episodes(now: datetime) -> int:
    """Value every unresolved episode whose items can be valued now; the number resolved.

    Safe to run daily and twice a day: a resolved row is never touched again (a repair episode
    only follows its proposal's re-marked shadow value), a row whose expiry has not settled, whose
    lot is still open or whose entry IV is unknown waits, and one row's failure leaves the others
    untouched. Never raises.
    """
    aware = now if now.tzinfo else now.replace(tzinfo=UTC)
    today = aware.astimezone(_ET).date()
    stamp = _naive_utc(aware)
    resolved = 0
    try:
        with session_scope() as s:
            pending = s.scalars(
                select(DecisionEpisodeRow)
                .where(DecisionEpisodeRow.resolved_at.is_(None))
                .order_by(DecisionEpisodeRow.id)
            ).all()
            for row in pending:
                try:
                    with s.begin_nested():
                        out = _resolve_one(s, row, today)
                        if out is None:
                            continue
                        row.menu, row.ru = out
                        row.resolved_at = stamp
                    resolved += 1
                except Exception:
                    log.warning("episodes: %s not valued", row.episode_key, exc_info=True)
            for row in s.scalars(
                select(DecisionEpisodeRow).where(
                    DecisionEpisodeRow.kind == "repair", DecisionEpisodeRow.resolved_at.is_not(None)
                )
            ):
                menu = _repair_menu(s, row)
                if menu is not None and menu != row.menu:
                    row.menu = menu  # a repair proposal's shadow value is re-marked every EOD
    except Exception:
        log.warning("episodes: resolution failed", exc_info=True)
    if resolved:
        log.info("episodes: valued %d episode(s)", resolved)
    return resolved


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Loaded:
    """A resolved episode as the statistics read it, with what the report needs beside it."""

    episode: Episode
    window: dict
    missing_cause: str | None
    applied: bool = False  # Claude's pick changed what was sent (``inputs["applied"]``)


def _to_episode(row: DecisionEpisodeRow) -> Episode | None:
    menu = row.menu or {}
    items: dict[str, tuple[float, float]] = {}
    for item, pair in menu.items():
        if pair is None or len(pair) != 2 or pair[0] is None or pair[1] is None:
            return None  # a value is missing under one rule: it cannot be scored
        items[item] = (float(pair[0]), float(pair[1]))
    needed = [row.baseline, row.dumb_pick, row.skip_pick]
    if row.claude_pick is not None:
        needed.append(row.claude_pick)
    if not items or any(n not in items for n in needed):
        return None
    kind = "entry" if row.kind == "plan" else row.kind  # scored as the entry it is
    return Episode(
        row.episode_key,
        kind,  # type: ignore[arg-type]
        row.cluster,
        row.day,
        items,
        float(row.ru or 0.0),
        row.baseline,
        row.claude_pick,
        row.dumb_pick,
        row.skip_pick,
        int(row.size or 0),
        policy_family=(
            str((row.inputs or {}).get("policy_family") or "") or None
            if row.kind == "roll"
            else None
        ),
    )


def load_all(kind: str, since: date, until: date) -> list[Loaded]:
    """The resolved episodes of *kind* on ET days *since* to *until* inclusive, oldest first,
    each with its window and missing cause. A row with a value missing under either rule is left
    out (it cannot be scored)."""
    with session_scope() as s:
        rows: Sequence[DecisionEpisodeRow] = s.scalars(
            select(DecisionEpisodeRow)
            .where(
                DecisionEpisodeRow.kind == kind,
                DecisionEpisodeRow.day >= since,
                DecisionEpisodeRow.day <= until,
                DecisionEpisodeRow.resolved_at.is_not(None),
            )
            .order_by(DecisionEpisodeRow.day, DecisionEpisodeRow.id)
        ).all()
        out: list[Loaded] = []
        for row in rows:
            ep = _to_episode(row)
            if ep is None:
                log.warning("episodes: %s cannot be scored (menu incomplete)", row.episode_key)
                continue
            out.append(
                Loaded(
                    ep,
                    dict(row.window or {}),
                    row.missing_cause,
                    (row.inputs or {}).get("applied") is True,
                )
            )
    return out


@dataclass(frozen=True, slots=True)
class PlanLot:
    """One ``queue`` row of the plan input's availability log as the ``plan_cap`` report reads
    it. ``plan_shown`` is whether the Claude review the row read was shown the plan: None when
    there was no such review or no plan at its call."""

    day: date
    plan_state: str
    why: str | None
    deterministic: int
    plan_room: int | None
    review_backend: str | None
    review_cut: int
    with_plan: int
    plan_shown: bool | None


def _holdout_arm(s: Session, row: PlanCapRecordRow) -> bool | None:
    """The plan arm of the review *row* read: the candidate's newest Claude review that ET day,
    no later than the order the lot became if it was queued (a later scan's review of a queued
    lot is not the one the sender read)."""
    if row.review_backend != "cli":
        return None
    start, end = _et_bounds(row.day)
    queued = s.scalar(
        select(func.min(OrderRow.created_at)).where(
            OrderRow.candidate_id == row.candidate_id,
            OrderRow.state.in_(_ACTIVE_ORDER),
            OrderRow.created_at >= start,
            OrderRow.created_at < end,
        )
    )
    stmt = select(ClaudeReviewRow.outcome_id).where(
        ClaudeReviewRow.candidate_id == row.candidate_id,
        ClaudeReviewRow.backend == "cli",
        ClaudeReviewRow.created_at >= start,
        ClaudeReviewRow.created_at < end,
    )
    if queued is not None:
        stmt = stmt.where(ClaudeReviewRow.created_at <= queued)
    outcome_id = s.scalar(stmt.order_by(ClaudeReviewRow.id.desc()).limit(1))
    outcome = s.get(ReviewOutcomeRow, outcome_id) if outcome_id is not None else None
    return outcome.plan_shown if outcome is not None else None


def plan_lots(since: date, until: date) -> list[PlanLot]:
    """The availability log's ``queue`` rows of ET days *since* to *until*, oldest first."""
    with session_scope() as s:
        rows = s.scalars(
            select(PlanCapRecordRow)
            .where(
                PlanCapRecordRow.phase == "queue",
                PlanCapRecordRow.day >= since,
                PlanCapRecordRow.day <= until,
            )
            .order_by(PlanCapRecordRow.day, PlanCapRecordRow.id)
        ).all()
        return [
            PlanLot(
                day=r.day,
                plan_state=r.plan_state,
                why=r.why,
                deterministic=r.deterministic,
                plan_room=r.plan_room,
                review_backend=r.review_backend,
                review_cut=r.review_cut,
                with_plan=r.with_plan,
                plan_shown=_holdout_arm(s, r),
            )
            for r in rows
        ]


def worst_applied_loss(loaded: Sequence[Loaded]) -> float | None:
    """The largest ``baseline - Claude`` value, under the primary (rules) valuation, over the
    episodes where Claude's pick was applied: the dollars one applied decision cost against the
    baseline (negative when every one gained). None when no episode was applied or scored. The
    tail-demotion rule reads it (§11.7 rule 2)."""
    losses = [
        item.episode.items[item.episode.baseline][0] - item.episode.items[item.episode.claude][0]
        for item in loaded
        if item.applied and item.episode.claude is not None
    ]
    return max(losses) if losses else None


def load_episodes(kind: str, since: date, until: date) -> list[Episode]:
    """The statistics' view of ``load_all``: resolved ``Episode`` values only."""
    return [loaded.episode for loaded in load_all(kind, since, until)]
