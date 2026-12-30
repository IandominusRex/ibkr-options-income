"""Stateless Telegram send — called by the 15-min daemon loop and on-demand /scan.

Sends one message per candidate with inline Approve/Reject buttons, then
persists ApprovalRow records (status='pending') to SQLite so the approval
service can handle button callbacks.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from telegram import Bot as TelegramBot
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.common import plan_view
from src.common.config import ClaudeCutCfg, get_claude_cut_cfg, get_config
from src.common.market_hours import today_et
from src.common.plan_view import PlanCap
from src.common.schemas import (
    AccountSnapshot,
    ApprovalStatus,
    AutonomyLevel,
    BuyCandidate,
    ClaudeReview,
    OrderState,
    PositionSnapshot,
    RepairProposal,
    Strategy,
    TradeCandidate,
)
from src.engine.regime_limits import claude_cut, cut_applies, with_claude_cut
from src.notify.formatters import (
    format_account_snapshot,
    format_auto_trade_notification,
    format_buy_list,
    format_candidate,
    format_claude_cut_breaker_alert,
    format_claude_cut_lines,
    format_near_miss_line,
    format_order_notification,
    format_unchanged_cards_digest,
)
from src.notify.robust_bot import RobustBot as Bot
from src.regime.actions import record_action
from src.storage import claude_rungs, mastermind_triggers, plan_caps
from src.storage.db import session_scope
from src.storage.models import ApprovalRow, OrderRow, SizingActionRow
from src.storage.orders import has_active_order
from src.storage.system_settings import (
    get_autonomy_level,
    get_setting,
    is_halted,
    may_auto_open,
    set_setting,
)

logger = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

# system_settings keys for buy-list output suppression (intraday loop only).
_BUY_LIST_HASH_KEY = "last_buy_list_hash"
_BUY_LIST_TIME_KEY = "last_buy_list_time"
_BUY_LIST_STATUS_MSG_KEY = "last_buy_list_status_msg_id"

# Suffix appended to each status-msg key to store the accumulated plain-text body.
_STATUS_BODY_SUFFIX = "_body"
# Suffix appended to each status-msg key to store the ET calendar date of its last append.
_STATUS_DATE_SUFFIX = "_date"
# Cut a fresh message when the accumulated body exceeds this length (Telegram limit: 4096).
_STATUS_MAX_BODY = 3800


def _score_band(score: float | None) -> int:
    """Bucket a 0-100 blended score into 5-point bands, so a re-send only fires on a
    materially different score (not float jitter between cycles)."""
    return int((score or 0.0) // 5)


def _et_hhmm(dt: datetime | None = None) -> str:
    """Current (or *dt*'s) wall-clock time as HH:MM in US/Eastern, for 'since HH:MM' digests."""
    if dt is None:
        dt = datetime.now(UTC)
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)  # stored DB timestamps are naive-UTC
    return dt.astimezone(_ET).strftime("%H:%M")


def thread_id(raw: str) -> int | None:
    """Parse a configured thread-ID string into an int, or None if unset."""
    return int(raw) if raw else None


def _screen_hash(keys: list[tuple]) -> str:
    """Content hash for any screen keyed on caller-provided (symbol/id, score-band) tuples."""
    return hashlib.sha256(json.dumps(sorted(keys)).encode()).hexdigest()


async def _append_status(
    bot: TelegramBot,
    *,
    chat_id: str,
    thread_id_val: int | None,
    line: str,
    status_msg_key: str,
) -> None:
    """Append a timestamped plain-text line to the persisted status message for this screen.

    Each "no candidates" or "unchanged" cycle appends one ``[HH:MM] ...`` line to a single
    Telegram message (edited in-place), so repeated quiet cycles don't spam the thread.
    When the accumulated body exceeds ``_STATUS_MAX_BODY`` the slate is wiped and a fresh
    message is sent so we stay within Telegram's 4096-char limit. The same rollover happens
    on the first quiet cycle of a new ET calendar day, regardless of body length, so every
    day gets its own message and yesterday's cycles are never silently appended to.

    ``thread_id_val`` is forwarded only on new sends — ``edit_message_text`` does not
    accept ``message_thread_id``.
    """
    body_key = status_msg_key + _STATUS_BODY_SUFFIX
    date_key = status_msg_key + _STATUS_DATE_SUFFIX
    stored_id = get_setting(status_msg_key)
    stored_body = get_setting(body_key)
    stored_date = get_setting(date_key)

    today = datetime.now(_ET).date().isoformat()
    timestamp = _et_hhmm()
    new_line = f"[{timestamp}] {line}"

    if stored_date != today:
        stored_id = ""
        stored_body = ""

    # Blank line between cycles so each run reads as its own block (a `line` may itself span
    # several rows — the header plus a near-miss "closest" line).
    new_body = (stored_body + "\n\n" + new_line) if stored_body else new_line

    if len(new_body) > _STATUS_MAX_BODY:
        stored_id = ""
        new_body = new_line

    if stored_id:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=int(stored_id),
                text=new_body,
            )
            set_setting(body_key, new_body)
            set_setting(date_key, today)
            logger.debug("Appended status line (key=%s, message_id=%s)", status_msg_key, stored_id)
            return
        except Exception:
            logger.debug(
                "Append-status edit failed for %s (message_id=%s) — falling back to send",
                status_msg_key,
                stored_id,
                exc_info=True,
            )

    msg = await bot.send_message(
        chat_id=chat_id,
        message_thread_id=thread_id_val,
        text=new_body,
    )
    set_setting(status_msg_key, str(msg.message_id))
    set_setting(body_key, new_body)
    set_setting(date_key, today)
    logger.debug("Sent new status message (key=%s, message_id=%s)", status_msg_key, msg.message_id)


async def send_candidates(
    candidates: list[TradeCandidate],
    reviews: list[ClaudeReview],
    *,
    thread_id: int | None,
    label: str,
    icon: str,
    hash_key: str,
    time_key: str,
    empty_reason: str | None = None,
    noun: str = "candidate",
    session: Session | None = None,
    suppress_unchanged: bool = False,
    near_misses: list[tuple[TradeCandidate, list[str]]] | None = None,
    near_miss_more: int = 0,
    assessed_text: str | None = None,
    empty_headline: str | None = None,
) -> bool:
    """Send one Telegram message per candidate; persist the message_id to DB.

    Partitions per-candidate on the autonomy ladder (Task 14) rather than switching the whole
    batch: candidates where ``may_auto_open(underlying)`` is True skip approval buttons entirely
    — they get an APPROVED ApprovalRow and a QUEUED OrderRow directly, then a single summary
    notification. The existing _order_poll_loop picks up the QUEUED orders and executes them
    normally (including the second live-quote re-validation gate). Everything else gets one
    Approve/Reject message per candidate. At OBSERVE, no candidate ever auto-opens (matching
    ``may_auto_open``'s own behaviour) and the Approve/Reject buttons are additionally withheld
    from every card — that rung proposes only, it never acts, not even on a human tap.

    Empty candidates: appends a timestamped ``[HH:MM] … no candidates this cycle <reason>`` line
    (plus the closest near-miss) to the thread's persisted status message via ``_append_status``,
    so the operator can always see *something* per cycle — never silent on slow markets or gate
    rejections.

    ``suppress_unchanged`` (set by the 15-min intraday loop, never by manual /scan) first
    checks if the overall screen hash is unchanged; if so and every candidate
    already has a live same-band pending card, emits one compact ``format_screen_unchanged``
    message instead of re-spamming the full screen. Per-candidate suppression still applies inside
    the full-send path. On a fresh full send the hash+time are stored for future cycle comparisons.

    ``assessed_text`` is a pre-rendered "assessed but not approved" block (see
    ``formatters.format_assessed_contracts``). It is sent as its own message after the screen,
    so a scan can always show what it looked at and why it passed. Only manual ``/scan`` and
    full sweeps pass it — the 15-min intraday loop leaves it ``None`` and keeps the compact
    one-line near-miss digest, so this cannot reintroduce the per-cycle message flood S6 removed.

    Returns ``True`` if any Telegram message was sent, ``False`` if nothing went out — the
    caller uses this to decide whether a cycle produced any substantive output (S6).
    """
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = cfg.secrets.telegram_chat_id

    if not token or not chat_id:
        logger.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — skipping send")
        return False

    # Empty/unchanged screen: append a timestamped line to the persisted status message.
    # Derives the status-msg key from the hash_key, e.g. "last_cc_hash" → "last_cc_status_msg_id".
    status_msg_key = hash_key.replace("_hash", "_status_msg_id")
    if not candidates:
        suffix = f"  {empty_reason}" if empty_reason else ""
        # *empty_headline* replaces "no candidates" when the cycle mostly could not look.
        line = f"{icon} {label} — {empty_headline or 'no candidates this cycle'}{suffix}"
        # Near-miss: show the top few contracts that *failed* the gate this cycle (plain text —
        # the status message has no parse_mode) so a quiet screen still names the closest trades.
        # `near_miss_more` is how many further rejected contracts aren't shown — surfaced as a
        # trailing "…and N more" so the operator knows the list was truncated.
        for cand, reasons in near_misses or []:
            line += "\n" + format_near_miss_line(cand, reasons)
        if near_miss_more > 0:
            line += f"\n↳ …and {near_miss_more} more that didn't pass"
        try:
            async with Bot(token=token) as bot:
                await _append_status(
                    bot,
                    chat_id=str(chat_id),
                    thread_id_val=thread_id,
                    line=line,
                    status_msg_key=status_msg_key,
                )
            logger.info("%s screen: no candidates — appended empty diagnostic", label)
        except Exception:
            logger.exception("Failed to send empty-screen diagnostic for %s", label)
        await _send_assessed_block(assessed_text, token, str(chat_id), thread_id, label)
        return True

    # Hash-based unchanged check: if the screen content hasn't changed and every candidate
    # still has a live same-band pending card, send a compact digest instead of re-spamming.
    current_hash = _screen_hash(
        [(c.candidate_id, _score_band(c.blended_score)) for c in candidates]
    )
    if suppress_unchanged and get_setting(hash_key) == current_hash:

        def _all_suppressed(sess: Session) -> bool:
            return all(_live_pending_approval(sess, c) is not None for c in candidates)

        suppressed: bool
        if session is not None:
            suppressed = _all_suppressed(session)
        else:
            with session_scope() as tmp:
                suppressed = _all_suppressed(tmp)

        if suppressed:
            since = get_setting(time_key) or "earlier"
            count = len(candidates)
            plural = "" if count == 1 else "s"
            line = f"{icon} {label} — {count} {noun}{plural} unchanged since {since}"
            try:
                async with Bot(token=token) as bot:
                    await _append_status(
                        bot,
                        chat_id=str(chat_id),
                        thread_id_val=thread_id,
                        line=line,
                        status_msg_key=status_msg_key,
                    )
                logger.info(
                    "%s screen: %d candidate(s) unchanged since %s — appended compact digest",
                    label,
                    count,
                    since,
                )
            except Exception:
                logger.exception("Failed to send unchanged digest for %s", label)
            return True

    # Autonomy ladder (Task 14): partition per-candidate rather than switching the whole batch.
    # At WHITELIST, listed symbols auto-queue while everything else still goes to a human; at
    # OBSERVE/MANUAL every candidate falls through to the human path (`may_auto_open` already
    # returns False for both); at FULL every candidate auto-queues. OBSERVE additionally strips
    # the Approve/Reject buttons from the human-path cards — that rung proposes, it never acts,
    # not even on a tap.
    auto_candidates: list[TradeCandidate] = []
    manual_candidates: list[TradeCandidate] = []
    for c in candidates:
        # A tap-only card (risk-envelope Task 30, P10) goes to a human at every autonomy level.
        auto = not c.tap_only and may_auto_open(c.underlying)
        (auto_candidates if auto else manual_candidates).append(c)
    observe_only = get_autonomy_level() == AutonomyLevel.OBSERVE

    sent = False
    if auto_candidates:
        auto_sent = await _auto_queue_candidates(
            auto_candidates, cfg, token, str(chat_id), thread_id, reviews=reviews
        )
        sent = sent or auto_sent
    if manual_candidates:
        if session is not None:
            manual_sent = await _send_with_session(
                session,
                manual_candidates,
                reviews,
                cfg,
                token,
                str(chat_id),
                thread_id,
                suppress_unchanged,
                observe_only=observe_only,
            )
        else:
            with session_scope() as own_session:
                manual_sent = await _send_with_session(
                    own_session,
                    manual_candidates,
                    reviews,
                    cfg,
                    token,
                    str(chat_id),
                    thread_id,
                    suppress_unchanged,
                    observe_only=observe_only,
                )
        sent = sent or manual_sent

    if sent:
        # Use the caller's session when available to avoid a second SQLite write-lock
        # request while the outer session is still open (would deadlock on file SQLite).
        _sess = session
        set_setting(hash_key, current_hash, session=_sess)
        set_setting(time_key, _et_hhmm(), session=_sess)
        # Clear both the stored status-message id and accumulated body so the next
        # empty/unchanged cycle starts fresh rather than editing the stale candidate card.
        set_setting(status_msg_key, "", session=_sess)
        set_setting(status_msg_key + _STATUS_BODY_SUFFIX, "", session=_sess)
    await _send_assessed_block(assessed_text, token, str(chat_id), thread_id, label)
    return sent


async def _send_assessed_block(
    assessed_text: str | None,
    token: str,
    chat_id: str,
    thread_id_val: int | None,
    label: str,
) -> None:
    """Send the "assessed but not approved" block as its own message. Best-effort.

    A failure here must never affect the screen's return value — the candidates (or the empty
    diagnostic) have already gone out, and this is supplementary transparency.
    """
    if not assessed_text:
        return
    try:
        async with Bot(token=token) as bot:
            await bot.send_message(
                chat_id=chat_id,
                message_thread_id=thread_id_val,
                text=assessed_text,
                parse_mode="MarkdownV2",
            )
    except Exception:
        logger.exception("Failed to send assessed-contracts block for %s", label)


# ---------------------------------------------------------------------------
# Claude's size cut (spec section 9) — the auto branch's only use of a review's size fields
# ---------------------------------------------------------------------------

# system_settings key holding today's bookkeeping for the cut (self-resetting each ET day):
# {"day": ET date, "reviewed": [candidate ids Claude reviewed], "reviewed_names": [their
# underlyings], "breaker_alerted": bool}. The breaker counts NAMES (R-6, 2026-12-16): one name
# re-proposed at three strikes is one decision. A state saved before that has no names.
_CUT_STATE_KEY = "claude_cut_state"


@dataclass
class _CutDay:
    """Today's Claude-cut bookkeeping for the auto branch."""

    day: str
    reviewed: set[str] = field(default_factory=set)  # auto CSPs the Claude CLI has reviewed today
    reviewed_names: set[str] = field(
        default_factory=set
    )  # the underlyings of those (the breaker's)
    # underlying -> its candidates whose cut to zero was applied today (a name counts once)
    zeroed_by_name: dict[str, set[str]] = field(default_factory=dict)
    cut_rows: set[str] = field(default_factory=set)  # every candidate with a claude_cut row today
    breaker_alerted: bool = False
    tripped: tuple[int, int] | None = None  # (zeroed, reviewed) when the breaker first tripped here
    dirty: bool = False  # the state setting needs writing


@dataclass
class _CutPlan:
    """What the auto branch does with one candidate after reading Claude's size suggestion."""

    candidate: TradeCandidate  # what to queue (resized when an applied cut lowers it)
    send: bool  # False: a cut to zero was applied, so nothing is queued
    kind: str  # the sizing_actions kind: claude_cut | claude_cut_unapplied
    deterministic: int
    sent: int
    reason: str
    announce: bool = False  # worth a line in the auto summary
    plan_record: plan_caps.PlanCapRecord | None = None  # the plan input's availability row
    # Frozen on the order for the send-time re-read (src/execution/approval.py), which reads no
    # rung, switch or breaker: "apply" only where the plan input may change a size now.
    plan_input: Literal["record", "apply"] = "record"
    plan_input_why: str | None = None  # why it is "record", for the send row's label


def _load_cut_day() -> _CutDay | None:
    """Today's counters, from the state setting and today's ``claude_cut`` rows. None when the
    record cannot be read: the caller then applies no cut at all (the deterministic size goes)."""
    day = today_et()
    out = _CutDay(day=day.isoformat())
    try:
        raw = json.loads(get_setting(_CUT_STATE_KEY) or "{}")
        if isinstance(raw, dict) and raw.get("day") == out.day:
            ids = raw.get("reviewed")
            if isinstance(ids, list):
                out.reviewed = {str(i) for i in ids}
            names = raw.get("reviewed_names")
            if isinstance(names, list):
                out.reviewed_names = {str(n) for n in names}
            out.breaker_alerted = bool(raw.get("breaker_alerted"))
        with session_scope() as s:
            name_of: dict[str, str] = {}
            for cid, und, sent in s.query(
                SizingActionRow.candidate_id,
                SizingActionRow.underlying,
                SizingActionRow.sent_contracts,
            ).filter(SizingActionRow.kind == "claude_cut", SizingActionRow.action_day == day):
                out.cut_rows.add(cid)
                name_of[cid] = und
                if sent == 0:
                    out.zeroed_by_name.setdefault(und, set()).add(cid)
            # A state saved before the names existed holds ids only: an id whose row names its
            # underlying maps to it, any other stands in as its own name (the old count).
            if out.reviewed and not out.reviewed_names:
                out.reviewed_names = {name_of.get(i, i) for i in out.reviewed}
    except Exception:
        logger.warning("Claude cut: today's record unreadable — no cut applied", exc_info=True)
        return None
    return out


def _save_cut_day(state: _CutDay, session: Session) -> None:
    set_setting(
        _CUT_STATE_KEY,
        json.dumps(
            {
                "day": state.day,
                "reviewed": sorted(state.reviewed),
                "reviewed_names": sorted(state.reviewed_names),
                "breaker_alerted": state.breaker_alerted,
            }
        ),
        session=session,
    )


def _zeroed_names(day: _CutDay, own: str) -> int:
    """Distinct names other than *own* with a candidate cut to zero today."""
    return sum(1 for n, ids in day.zeroed_by_name.items() if n != own and ids)


def _cut_may_apply(
    c: TradeCandidate, cfg: ClaudeCutCfg, day: _CutDay, *, is_live: bool, rung_applied: bool
) -> tuple[bool, str | None]:
    """``cut_applies`` for *c* against the day's counters, the candidate itself left out: whether
    Claude's inputs may change its size now, and why not."""
    return cut_applies(
        is_live=is_live,
        zeroed_today=_zeroed_names(day, c.underlying),
        reviewed_today=len(day.reviewed_names - {c.underlying}),
        cfg=cfg,
        rung_applied=rung_applied,
    )


def _unzero(day: _CutDay, c: TradeCandidate) -> None:
    ids = day.zeroed_by_name.get(c.underlying)
    if ids is not None:
        ids.discard(c.candidate_id)
        if not ids:
            del day.zeroed_by_name[c.underlying]


def _plan_claude_cut(
    c: TradeCandidate,
    review: ClaudeReview | None,
    cfg: ClaudeCutCfg,
    day: _CutDay,
    *,
    is_live: bool,
    rung_applied: bool = True,
    plan: PlanCap | None = None,
    plan_room: int | None = None,
    plan_applied: bool = False,
) -> _CutPlan | None:
    """Read Claude's size suggestion and today's plan cap for one auto candidate. None: leave the
    candidate alone.

    Only an opening cash-secured put is looked at: covered calls and rolls are never cut.
    ``claude_cut`` (pure, in the engine package) is the only thing that turns the review's number
    and the plan's cap into a size, and it can only lower it (``min(det, review, plan)``, spec
    §10.1). *plan* is today's CLI plan item for the name (``plan_view``), *plan_room* its cap less
    what the name already opened today; the plan's part changes the size only when
    *plan_applied* (the ``plan_cap`` rung above R0, read by the caller). Every opening CSP gets
    its availability row (``plan_record``), with a plan or without, applied or not: the log is
    the evidence the plan input is promoted on (D1). ``plan_input`` is ``"apply"`` only when
    *plan_applied* and ``cut_applies`` allows this candidate a cut now, whether or not there is
    one to make: live record-only, the paper switch and the breaker govern the send-time re-read
    through it. The counters in *day* move as a side effect.
    """
    if c.strategy != Strategy.CASH_SECURED_PUT or c.roll_from is not None:
        return None
    backend = review.backend if review is not None else None
    plan_backend = "cli" if plan is not None else None
    applied_room = plan_room if plan_applied else None
    # The review's number is read only as a claude_cut argument, and every count that can reach
    # the order is claude_cut's (tests/test_regime_fence.py): n is what is sent, n_review the
    # review alone, n_both both inputs whether or not the plan's part applies.
    if review is not None:
        n_review = claude_cut(c.contracts, review.max_contracts, backend)
        n_both = claude_cut(
            c.contracts,
            review.max_contracts,
            backend,
            plan_cap=plan_room,
            plan_backend=plan_backend,
        )
        n = claude_cut(
            c.contracts,
            review.max_contracts,
            backend,
            plan_cap=applied_room,
            plan_backend=plan_backend,
        )
    else:
        n_review = claude_cut(c.contracts, None, None)
        n_both = claude_cut(c.contracts, None, None, plan_cap=plan_room, plan_backend=plan_backend)
        n = claude_cut(c.contracts, None, None, plan_cap=applied_room, plan_backend=plan_backend)
    counted = backend == "cli" or (plan_applied and plan is not None and plan_room is not None)
    reviewed_before = len(day.reviewed_names - {c.underlying})
    if counted and (c.candidate_id not in day.reviewed or c.underlying not in day.reviewed_names):
        day.reviewed.add(c.candidate_id)
        day.reviewed_names.add(c.underlying)
        day.dirty = True

    # cut_applies governs the combined number (R-B4): the override below and, frozen on the
    # order, what the send-time re-read may do. It is pure: asking it raises no alert.
    applies, why = _cut_may_apply(c, cfg, day, is_live=is_live, rung_applied=rung_applied)
    send_input: Literal["record", "apply"] = "apply" if plan_applied and applies else "record"
    send_why = None if send_input == "apply" else (why or "rung_r0")

    def _record(applied: bool, why: str | None) -> plan_caps.PlanCapRecord:
        return plan_caps.PlanCapRecord(
            day=date.fromisoformat(day.day),
            phase="queue",
            candidate_id=c.candidate_id,
            underlying=c.underlying,
            deterministic=c.contracts,
            plan_stance=plan.stance if plan is not None else None,
            plan_cap=plan.cap if plan is not None else None,
            plan_room=plan_room,
            brief_id=plan.brief_id if plan is not None else None,
            review_backend=backend,
            review_cut=n_review,
            with_plan=n_both,
            applied=applied and plan_applied and n_both < n_review,
            why=why if n_both < n_review else None,
        )

    if n >= c.contracts:
        # Nothing to override. If an earlier review of this candidate today cut it, the record
        # must say that a later one did not, or it would claim a trade that was in fact sent.
        _unzero(day, c)
        rung_why = None if plan_applied else "rung_r0"
        if c.candidate_id in day.cut_rows:
            return _CutPlan(
                c,
                True,
                "claude_cut",
                c.contracts,
                c.contracts,
                "a later review kept the deterministic size"
                if review is not None
                else "a later cycle had no review and kept the deterministic size",
                plan_record=_record(False, rung_why),
                plan_input=send_input,
                plan_input_why=send_why,
            )
        return _CutPlan(
            c,
            True,
            "",
            c.contracts,
            c.contracts,
            "",
            plan_record=_record(False, rung_why),
            plan_input=send_input,
            plan_input_why=send_why,
        )
    plan_bound = plan_applied and n_both < n_review
    detail = review.size_reason if review is not None and review.size_reason else "no reason given"
    if plan_bound and plan is not None:
        detail = f"plan {plan.stance} (brief {plan.brief_id}, room {plan_room}); review: {detail}"
    if not applies:
        if why == "breaker" and not day.breaker_alerted:
            day.breaker_alerted = True
            day.dirty = True
            day.tripped = (_zeroed_names(day, c.underlying), reviewed_before)
        return _CutPlan(
            c,
            True,
            "claude_cut_unapplied",
            c.contracts,
            c.contracts,
            f"{why}: Claude suggested {n}: {detail}",
            plan_record=_record(False, why),
            plan_input=send_input,
            plan_input_why=send_why,
        )
    announce = n > 0 or c.candidate_id not in day.zeroed_by_name.get(c.underlying, set())
    if n == 0:
        day.zeroed_by_name.setdefault(c.underlying, set()).add(c.candidate_id)
    else:
        _unzero(day, c)
    day.cut_rows.add(c.candidate_id)
    rec = _record(True, None if plan_applied else "rung_r0")
    if n == 0:
        return _CutPlan(
            c,
            False,
            "claude_cut",
            c.contracts,
            0,
            detail,
            announce,
            rec,
            plan_input=send_input,
            plan_input_why=send_why,
        )
    cut = c.model_copy(
        update={
            "contracts": n,
            "collateral": c.strike * n * 100,
            "sizing": with_claude_cut(c.sizing, c.contracts, n, detail),
        }
    )
    return _CutPlan(
        cut,
        True,
        "claude_cut",
        c.contracts,
        n,
        detail,
        announce,
        rec,
        plan_input=send_input,
        plan_input_why=send_why,
    )


def _join_notifications(base: str, extra: str) -> str:
    """*base* then *extra*; the bot splits the result if it runs past Telegram's limit."""
    return f"{base}\n\n{extra}" if base else extra


async def _send_claude_cut_breaker_alert(
    cfg: object, token: str, chat_id: str, fallback_thread: int | None, zeroed: int, reviewed: int
) -> None:
    """One alert to the orders (account) thread that Claude's cuts are no longer applied today."""
    raw = getattr(getattr(cfg, "secrets", None), "telegram_thread_account", None)
    thread = thread_id(raw) if isinstance(raw, str) and raw else fallback_thread
    try:
        async with Bot(token=token) as bot:
            await bot.send_message(
                chat_id=chat_id,
                message_thread_id=thread,
                text=format_claude_cut_breaker_alert(zeroed, reviewed),
                parse_mode="MarkdownV2",
            )
    except Exception:
        logger.exception("Failed to send the Claude-cut breaker alert")


async def _auto_queue_candidates(
    candidates: list[TradeCandidate],
    cfg: object,
    token: str,
    chat_id: str,
    thread_id: int | None,
    *,
    reviews: list[ClaudeReview] | None = None,
) -> bool:
    """Auto-open path (WHITELIST/FULL): persist APPROVED approvals + QUEUED orders, send summary
    notification. Callers must pre-filter *candidates* to ones ``may_auto_open`` cleared —
    this function does not re-check the autonomy level, only the kill switch.

    *reviews* carries Claude's reviews of these candidates. For an opening cash-secured put whose
    review suggests a smaller size, the size is lowered here, before the order's snapshot is
    frozen (``_plan_claude_cut``): applied in paper, recorded without being applied in live, with
    every override written to ``sizing_actions``. Nothing else a review holds reaches an order.

    Returns ``True`` if a summary notification was sent (candidates were queued, or an applied cut
    stopped one), ``False`` otherwise (halted, or nothing new to queue this cycle).
    """
    # Kill switch: never auto-open new positions while halted (SYSTEM_REVIEW Phase 2).
    # The daily trade-count cap is enforced at the execution chokepoint (process_queued_orders).
    if is_halted():
        logger.warning("Auto-queue skipped — execution halted (kill switch engaged)")
        return False

    ttl = cfg.approval.ttl_minutes  # type: ignore[attr-defined]
    queued: list[TradeCandidate] = []
    cut_lines: list[tuple[TradeCandidate, int, str]] = []

    # Claude's size cut: read the config and today's counters before the write session opens. Any
    # failure here means no cut (the deterministic size goes), never a failed queue.
    review_map = {r.candidate_id: r for r in reviews or []}
    cut_cfg: ClaudeCutCfg | None = None
    cut_day: _CutDay | None = None
    rung_applied = True
    # The plan input (Mastermind B2, spec §10.1): today's CLI plan caps for the opening CSPs, read
    # through plan_view, applied only while both the cut rung and the plan_cap rung are above R0.
    csp_names = [
        c.underlying
        for c in candidates
        if c.strategy == Strategy.CASH_SECURED_PUT and c.roll_from is None
    ]
    plan_map: dict[str, PlanCap] = {}
    plan_applied = False
    opened: dict[str, int] = {}
    if review_map or csp_names:
        try:
            cut_cfg = get_claude_cut_cfg()
            cut_day = _load_cut_day()
            rung_applied = claude_rungs.applies("cut")  # R0 records the cut, never applies it
        except Exception:
            logger.warning("Claude cut: config unreadable — no cut applied", exc_info=True)
            cut_cfg = cut_day = None
        try:
            plan_map = plan_view.csp_caps(csp_names)
            plan_applied = rung_applied and claude_rungs.applies("plan_cap")
        except Exception:
            logger.warning("plan input: unreadable — no plan cap", exc_info=True)
            plan_map, plan_applied = {}, False

    with session_scope() as s:
        for candidate in candidates:
            # Idempotency: the deterministic candidate_id means the 15-min loop
            # regenerates this exact candidate every cycle. Skip if an order is
            # already working or filled for it — otherwise we stack duplicate
            # positions (naked calls for CCs, which bypass the exposure gates).
            if has_active_order(s, candidate.candidate_id):
                logger.info(
                    "Auto-queue skip — active order already exists for %s",
                    candidate.candidate_id,
                )
                continue
            plan: _CutPlan | None = None
            name = candidate.underlying.upper()
            if cut_cfg is not None and cut_day is not None:
                item = plan_map.get(name)
                # The pause (B2 R-C8, spec §9.1): only while the plan input applies to this lot,
                # the condition frozen on its order as plan_input="apply", so a record-only input
                # (a rung at R0, live, the paper switch, a tripped breaker) never pauses. A trigger
                # younger than the pause, with no amendment naming the lot since, holds it for
                # this cycle.
                if (
                    plan_applied
                    and item is not None
                    and candidate.strategy == Strategy.CASH_SECURED_PUT
                    and candidate.roll_from is None
                    and _cut_may_apply(
                        candidate,
                        cut_cfg,
                        cut_day,
                        is_live=bool(cfg.is_live),  # type: ignore[attr-defined]
                        rung_applied=rung_applied,
                    )[0]
                ):
                    since = datetime.now(UTC) - timedelta(
                        minutes=get_config().mastermind.pause_minutes
                    )
                    hit = mastermind_triggers.recent(name, since)
                    if (
                        hit is not None
                        and not plan_view.amended_since(name, hit)
                        # nothing left to wait for once the day's amendments are used
                        and not plan_view.amend_budget_spent(hit.astimezone(_ET).date())
                    ):
                        try:
                            with s.begin_nested():
                                plan_caps.record(  # the availability log says why the lot waited
                                    plan_caps.PlanCapRecord(
                                        day=date.fromisoformat(cut_day.day),
                                        phase="queue",
                                        candidate_id=candidate.candidate_id,
                                        underlying=name,
                                        deterministic=candidate.contracts,
                                        plan_stance=item.stance,
                                        plan_cap=item.cap,
                                        plan_room=None,
                                        brief_id=item.brief_id,
                                        review_backend=None,
                                        review_cut=candidate.contracts,
                                        with_plan=candidate.contracts,
                                        applied=False,
                                        why="paused",
                                    ),
                                    s,
                                )
                        except Exception:
                            logger.warning("plan cap record failed for %s", candidate.candidate_id)
                        logger.info(
                            "Auto-queue paused %s: a Mastermind trigger awaits its amendment",
                            candidate.candidate_id,
                        )
                        continue
                room: int | None = None
                if item is not None and item.cap is not None:
                    if name not in opened:
                        day_et = date.fromisoformat(cut_day.day)
                        opened[name] = plan_caps.opened_today(s, [name], day_et).get(name, 0)
                    room = max(0, item.cap - opened[name])
                plan = _plan_claude_cut(
                    candidate,
                    review_map.get(candidate.candidate_id),
                    cut_cfg,
                    cut_day,
                    is_live=bool(cfg.is_live),  # type: ignore[attr-defined]
                    rung_applied=rung_applied,
                    plan=item,
                    plan_room=room,
                    plan_applied=plan_applied,
                )
            if plan is not None and plan.plan_record is not None:
                try:
                    with s.begin_nested():
                        plan_caps.record(plan.plan_record, s)
                except Exception:
                    logger.warning("plan cap record failed for %s", candidate.candidate_id)
            if candidate.strategy == Strategy.CASH_SECURED_PUT and candidate.roll_from is None:
                # Frozen for the send-time re-read (src/execution/approval.py): the executor may
                # not read a rung, so the sender's reading travels with the order. No reading
                # (the cut config or the day record unreadable) is "record".
                send_input = plan.plan_input if plan is not None else "record"
                frozen = {
                    "plan_input": send_input,
                    "plan_input_why": plan.plan_input_why if plan is not None else "unreadable",
                }
                candidate = candidate.model_copy(update=frozen)
                if plan is not None:
                    plan.candidate = plan.candidate.model_copy(update=frozen)
            if plan is not None and not plan.send:
                # Claude's cut to zero is applied: nothing is queued, the override is recorded.
                record_action(
                    cand=candidate,
                    kind=plan.kind,
                    deterministic=plan.deterministic,
                    sent=plan.sent,
                    reason=plan.reason,
                    session=s,
                )
                if plan.announce:
                    cut_lines.append((candidate, 0, plan.reason))
                logger.info("Claude cut %s to zero: %s", candidate.candidate_id, plan.reason)
                continue
            card = candidate  # the candidate as the card showed it
            if plan is not None:
                candidate = plan.candidate  # lowered when an applied cut says so
            expires_at = datetime.now(UTC) + timedelta(minutes=ttl)
            # Per-candidate SAVEPOINT so a race (the partial unique index firing because a
            # concurrent writer queued the same candidate) rolls back only this candidate,
            # not the whole batch.
            try:
                # Freeze the exact payload being approved (N2a): execution consumes this
                # snapshot, so a later re-scan that mutates contracts/premium can't change
                # the size this auto-approval committed to.
                snapshot = candidate.model_dump(mode="json")
                with s.begin_nested():
                    approval = ApprovalRow(
                        candidate_id=candidate.candidate_id,
                        status=ApprovalStatus.APPROVED,
                        chat_id=chat_id,
                        decided_at=datetime.now(UTC),
                        decided_by="system",  # auto-approved: shown on the web, never read back
                        expires_at=expires_at,
                        snapshot=snapshot,
                    )
                    s.add(approval)
                    s.flush()
                    order = OrderRow(
                        candidate_id=candidate.candidate_id,
                        approval_id=approval.id,
                        state=OrderState.QUEUED,
                        snapshot=snapshot,
                        # Autonomy evidence is counted per mode (final review I1).
                        is_live=bool(cfg.is_live),  # type: ignore[attr-defined]
                    )
                    s.add(order)
            except IntegrityError:
                logger.info(
                    "Auto-queue race — active order appeared for %s; skipping",
                    candidate.candidate_id,
                )
                continue
            queued.append(candidate)
            if (
                name in opened
                and candidate.strategy == Strategy.CASH_SECURED_PUT
                and candidate.roll_from is None
            ):
                opened[name] += candidate.contracts  # a later lot on the name today is charged
            logger.info(
                "Auto-queued candidate %s (approval_id=%s)", candidate.candidate_id, approval.id
            )
            if plan is not None and plan.kind:
                # The override is recorded against the order that carries it (applied or not).
                record_action(
                    cand=card,
                    kind=plan.kind,
                    deterministic=plan.deterministic,
                    sent=plan.sent,
                    reason=plan.reason,
                    order_id=order.id,
                    session=s,
                )
                if plan.announce and plan.kind == "claude_cut":
                    cut_lines.append((card, plan.sent, plan.reason))
        if cut_day is not None and cut_day.dirty:
            _save_cut_day(cut_day, s)

    tripped = cut_day.tripped if cut_day is not None else None
    notified = False
    if queued or cut_lines:
        text = format_auto_trade_notification(queued) if queued else ""
        if cut_lines:
            text = _join_notifications(text, format_claude_cut_lines(cut_lines))
        try:
            async with Bot(token=token) as bot:
                await bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=thread_id,
                    text=text,
                    parse_mode="MarkdownV2",
                )
        except Exception:
            logger.exception("Failed to send auto-queue notification")
        notified = True
    if tripped is not None:
        await _send_claude_cut_breaker_alert(cfg, token, chat_id, thread_id, *tripped)
    return notified


def _live_pending_approval(session: Session, candidate: TradeCandidate) -> ApprovalRow | None:
    """Return a still-pending, unexpired approval for *candidate* whose displayed score is in the
    same band — i.e. an actionable card the user has already been shown (S6). None otherwise."""
    now = datetime.now(UTC)
    existing = (
        session.query(ApprovalRow)
        .filter(
            ApprovalRow.candidate_id == candidate.candidate_id,
            ApprovalRow.status == ApprovalStatus.PENDING,
            ApprovalRow.expires_at > now,
        )
        .order_by(ApprovalRow.id.desc())
        .first()
    )
    if existing is None:
        return None
    prior_score = (existing.snapshot or {}).get("blended_score")
    if _score_band(prior_score) != _score_band(candidate.blended_score):
        return None  # score moved a band → treat as changed, send a fresh card
    return existing


async def _send_with_session(
    session: Session,
    candidates: list[TradeCandidate],
    reviews: list[ClaudeReview],
    cfg: object,
    token: str,
    chat_id: str,
    thread_id: int | None = None,
    suppress_unchanged: bool = False,
    *,
    observe_only: bool = False,
) -> bool:
    review_map = {r.candidate_id: r for r in reviews}
    ttl = cfg.approval.ttl_minutes  # type: ignore[attr-defined]
    sent_any = False

    # S6: split off candidates that already have a live, same-band pending card. They keep their
    # original (actionable) message; we replace the re-send with one compact digest line each.
    to_send = candidates
    suppressed: list[tuple[TradeCandidate, str]] = []
    if suppress_unchanged:
        to_send = []
        for candidate in candidates:
            existing = _live_pending_approval(session, candidate)
            if existing is not None:
                suppressed.append((candidate, _et_hhmm(existing.created_at)))
            else:
                to_send.append(candidate)

    # One Bot for the whole batch (avoids opening/closing an HTTP session per candidate).
    async with Bot(token=token) as bot:
        for candidate in to_send:
            # Compute TTL per candidate so a slow multi-candidate review session
            # doesn't leave the last candidate with only a few minutes of runway.
            expires_at = datetime.now(UTC) + timedelta(minutes=ttl)

            # Insert approval row first to get the integer ID for callback_data.
            # Freeze the candidate payload the human is about to see (N2a) — copied onto the
            # OrderRow at approval time so execution runs exactly what was displayed.
            approval = ApprovalRow(
                candidate_id=candidate.candidate_id,
                status=ApprovalStatus.PENDING,
                chat_id=chat_id,
                expires_at=expires_at,
                snapshot=candidate.model_dump(mode="json"),
            )
            session.add(approval)
            session.flush()  # populate approval.id

            review = review_map.get(candidate.candidate_id)
            text = format_candidate(candidate, review, observe_only=observe_only)
            keyboard = (
                None
                if observe_only
                else InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton(
                                "✅ Approve", callback_data=f"approve:{approval.id}"
                            ),
                            InlineKeyboardButton(
                                "❌ Reject", callback_data=f"reject:{approval.id}"
                            ),
                        ]
                    ]
                )
            )

            try:
                msg = await bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=thread_id,
                    text=text,
                    parse_mode="MarkdownV2",
                    reply_markup=keyboard,
                )
                approval.telegram_message_id = msg.message_id
                session.flush()
                sent_any = True
                logger.info(
                    "Sent candidate %s (message_id=%s)", candidate.candidate_id, msg.message_id
                )
            except Exception:
                # The approval row is already in the session. Mark it EXPIRED so it
                # doesn't sit as a phantom PENDING that will never be executed.
                logger.exception("Failed to send Telegram message for %s", candidate.candidate_id)
                approval.status = ApprovalStatus.EXPIRED
                session.flush()

        # S6: one compact digest for everything we held back (no new approval rows created).
        if suppressed:
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    message_thread_id=thread_id,
                    text=format_unchanged_cards_digest(suppressed),
                    parse_mode="MarkdownV2",
                )
                sent_any = True
                logger.info("Sent unchanged-candidate digest (%d suppressed)", len(suppressed))
            except Exception:
                logger.exception("Failed to send unchanged-candidate digest")

    return sent_any


async def send_buy_list(
    candidates: list[BuyCandidate],
    chat_id: str,
    *,
    suppress_unchanged: bool = False,
) -> bool:
    """Send an informational Telegram message listing buy-to-own recommendations.

    No Approve/Reject buttons — these are stock purchase suggestions, not option orders.

    Empty candidates: sends a diagnostic message to thread 56 so the thread is never silent.

    ``suppress_unchanged`` (intraday loop only) replaces the full screen with a one-line
    "unchanged since HH:MM" digest when the (symbol, score-band) set is identical to the last
    full send, cutting ~26 near-identical buy-list blasts/day. Manual /scan and the morning
    cron always send the full list.

    Returns ``True`` if any Telegram message (the full screen or the unchanged digest) was sent,
    ``False`` otherwise — signals whether the buy screen produced any output this cycle (S6).
    """
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    if not token or not chat_id:
        logger.warning("TELEGRAM credentials not set — skipping buy list send")
        return False

    thread_id_val = thread_id(cfg.secrets.telegram_thread_buy)

    if not candidates:
        try:
            async with Bot(token=token) as tbot:
                await _append_status(
                    tbot,
                    chat_id=chat_id,
                    thread_id_val=thread_id_val,
                    line="🟢 Buy-to-Own — 0 would_own names cleared the buy screen this cycle",
                    status_msg_key=_BUY_LIST_STATUS_MSG_KEY,
                )
            logger.info("Buy list: no candidates — appended empty diagnostic")
        except Exception:
            logger.exception("Failed to send buy-list empty diagnostic to Telegram")
        return True

    current_hash = _screen_hash([(c.symbol, _score_band(c.score)) for c in candidates])

    # S6: unchanged since the last full send → compact digest instead of the full screen.
    if suppress_unchanged and get_setting(_BUY_LIST_HASH_KEY) == current_hash:
        since = get_setting(_BUY_LIST_TIME_KEY) or "earlier"
        count = len(candidates)
        noun = "name" if count == 1 else "names"
        try:
            async with Bot(token=token) as tbot:
                await _append_status(
                    tbot,
                    chat_id=chat_id,
                    thread_id_val=thread_id_val,
                    line=f"🟢 Buy-to-Own — {count} {noun} unchanged since {since}",
                    status_msg_key=_BUY_LIST_STATUS_MSG_KEY,
                )
            logger.info("Buy list unchanged since %s — appended compact digest (S6)", since)
            return True
        except Exception:
            logger.exception("Failed to send buy-list digest to Telegram")
            return False

    text = format_buy_list(candidates)
    if not text:
        return False

    try:
        async with Bot(token=token) as tbot:
            await tbot.send_message(
                chat_id=chat_id,
                message_thread_id=thread_id_val,
                text=text,
                parse_mode="MarkdownV2",
            )
        logger.info("Sent buy list (%d candidates)", len(candidates))
        # Record the content + time so the next cycle can suppress an unchanged repeat (S6).
        set_setting(_BUY_LIST_HASH_KEY, current_hash)
        set_setting(_BUY_LIST_TIME_KEY, _et_hhmm())
        # Clear both status-message id and accumulated body so the next empty/unchanged
        # cycle starts fresh rather than editing the (now stale) full buy-list card.
        set_setting(_BUY_LIST_STATUS_MSG_KEY, "")
        set_setting(_BUY_LIST_STATUS_MSG_KEY + _STATUS_BODY_SUFFIX, "")
        return True
    except Exception:
        logger.exception("Failed to send buy list to Telegram")
        return False


async def send_account_snapshot(
    account: AccountSnapshot,
    positions: list[PositionSnapshot],
) -> bool:
    """Send (or edit-in-place) an account snapshot to the dedicated Telegram thread.

    On the first call each ET calendar day a new message is sent and its message_id is stored.
    Subsequent calls on the same day edit that message in place (updating the "last updated"
    footer), so the thread stays tidy. If the stored message can't be edited (deleted, >48h old)
    a fresh send is issued and the stored id/date are overwritten.

    Best-effort: logs and returns ``False`` on any failure; never raises.
    """
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = cfg.secrets.telegram_chat_id
    if not token or not chat_id:
        logger.warning("TELEGRAM credentials not set — skipping account snapshot")
        return False

    thread_id_val = thread_id(cfg.secrets.telegram_thread_account)
    text = format_account_snapshot(account, positions, _et_hhmm())
    today = datetime.now(_ET).date().isoformat()
    stored_date = get_setting("account_snapshot_date")
    stored_msg_id = get_setting("account_snapshot_message_id")

    try:
        async with Bot(token=token) as bot:
            if stored_date == today and stored_msg_id:
                try:
                    await bot.edit_message_text(
                        chat_id=str(chat_id),
                        message_id=int(stored_msg_id),
                        text=text,
                        parse_mode="MarkdownV2",
                    )
                    logger.info("Edited account snapshot (message_id=%s)", stored_msg_id)
                    return True
                except Exception:
                    logger.warning(
                        "Account snapshot edit failed — sending fresh message", exc_info=True
                    )

            msg = await bot.send_message(
                chat_id=str(chat_id),
                message_thread_id=thread_id_val,
                text=text,
                parse_mode="MarkdownV2",
            )
            set_setting("account_snapshot_message_id", str(msg.message_id))
            set_setting("account_snapshot_date", today)
            logger.info("Sent account snapshot (message_id=%s)", msg.message_id)
            return True
    except Exception:
        logger.exception("Failed to send account snapshot")
        return False


async def send_order_notification(
    status: str,
    *,
    candidate: TradeCandidate,
    order_id: int,
    limit_price: float | None = None,
    underlying_price: float | None = None,
    option_mid: float | None = None,
    filled_qty: float | None = None,
    avg_price: float | None = None,
    failure_reason: str | None = None,
) -> None:
    """Send or edit an order status notification to thread 58 (account thread).

    *status* is one of ``"placed"``, ``"update"``, ``"filled"``, or ``"failed"``.
    Each order gets one persistent message (keyed by order_id) that is edited in-place
    as the order progresses.  A fresh message is sent if the stored id is unavailable.

    Best-effort — logs and returns on any failure.
    """
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = str(cfg.secrets.telegram_chat_id)
    if not token or not chat_id:
        return

    thread_id_val = thread_id(cfg.secrets.telegram_thread_account)
    msg_key = f"order_notification_{order_id}_msg_id"
    stored_id = get_setting(msg_key)

    text = format_order_notification(
        status,
        underlying=candidate.underlying,
        strategy=candidate.strategy.value,
        strike=candidate.strike,
        right=candidate.right.value,
        expiry=candidate.expiry,
        contracts=candidate.contracts,
        order_id=order_id,
        limit_price=limit_price,
        underlying_price=underlying_price,
        option_mid=option_mid,
        filled_qty=filled_qty,
        avg_price=avg_price,
        failure_reason=failure_reason,
        updated_at=_et_hhmm() if status == "update" else None,
    )

    try:
        async with Bot(token=token) as bot:
            if stored_id:
                try:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=int(stored_id),
                        text=text,
                    )
                    logger.info(
                        "Edited order notification (order_id=%s status=%s)", order_id, status
                    )
                    return
                except Exception:
                    logger.debug(
                        "Order notification edit failed (order_id=%s) — sending fresh",
                        order_id,
                        exc_info=True,
                    )

            msg = await bot.send_message(
                chat_id=chat_id,
                message_thread_id=thread_id_val,
                text=text,
            )
            set_setting(msg_key, str(msg.message_id))
            logger.info(
                "Sent order notification (order_id=%s status=%s message_id=%s)",
                order_id,
                status,
                msg.message_id,
            )
    except Exception:
        logger.exception("Failed to send order notification for order_id=%s", order_id)


def repair_keyboard(
    proposal_id: int, kind: str = "", *, must_answer: bool = False
) -> InlineKeyboardMarkup:
    """Approve / Reject for a tap-only repair card (``repair:<id>:approve|reject``). A de-lever
    (Task 32) adds "Sell only" (``repair:<id>:sellonly``: the sell leg without the twin buy). A
    must-answer card (P5 (b)) adds "Hold" (``repair:<id>:hold``), which only asks for the typed
    reason: ``/hold <id> <reason>`` is what records it."""
    row = [InlineKeyboardButton("✅ Approve", callback_data=f"repair:{proposal_id}:approve")]
    if kind == "delever":
        row.append(
            InlineKeyboardButton("Sell only", callback_data=f"repair:{proposal_id}:sellonly")
        )
    row.append(InlineKeyboardButton("❌ Reject", callback_data=f"repair:{proposal_id}:reject"))
    if must_answer:
        row.append(InlineKeyboardButton("Hold", callback_data=f"repair:{proposal_id}:hold"))
    return InlineKeyboardMarkup([row])


def discretionary_keyboard(intent_id: int, *, send: bool) -> InlineKeyboardMarkup:
    """Send / Cancel for an operator ``/buy`` or ``/sell`` card (``disc:<id>:send|cancel``). Over
    the budget there is no Send: a typed ``/buyreason <id> <reason>`` is what sends it (Run 2
    foundations Task 22, R-E2). A refused intent has no buttons (the caller passes no keyboard)."""
    row = []
    if send:
        row.append(InlineKeyboardButton("✅ Send", callback_data=f"disc:{intent_id}:send"))
    row.append(InlineKeyboardButton("❌ Cancel", callback_data=f"disc:{intent_id}:cancel"))
    return InlineKeyboardMarkup([row])


def discretionary_card(prepared: Any) -> tuple[str, InlineKeyboardMarkup | None]:
    """The text and buttons for a measured operator intent (``discretionary_orders.PreparedIntent``):
    Send and Cancel within the budget, Cancel alone over it, none when it was refused."""
    from src.common.config import get_envelope_cfg
    from src.notify.formatters import format_discretionary_card
    from src.storage.discretionary import INTENT_TTL_MINUTES

    text = format_discretionary_card(
        intent_id=prepared.intent_id,
        side=prepared.side,
        symbol=prepared.symbol,
        qty=prepared.qty,
        mid=prepared.mid,
        numbers=prepared.numbers,
        reasons=prepared.reasons,
        status=prepared.status,
        over_budget=prepared.over_budget,
        s10_target2_pct=get_envelope_cfg().s10_target2_pct,
        ttl_minutes=INTENT_TTL_MINUTES,
    )
    if prepared.status != "pending":
        return text, None
    return text, discretionary_keyboard(prepared.intent_id, send=prepared.within_budget)


async def send_repair_cards(
    proposals: list[RepairProposal], *, must_answer: float | None = None
) -> int:
    """Post one tap-only card per stored repair proposal to the account thread (risk-envelope
    Task 30, P10). The buttons are the only way anything in a proposal is ever sent: nothing here
    queues an order. *must_answer* (the escalation's flows-adjusted drawdown, percent; P5 (b), Run 2
    foundations Task 19) marks each card "Must answer: escalation at X%" and adds a Hold button. Returns
    the cards posted; never raises."""
    from src.notify.formatters import format_repair_proposal

    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = cfg.secrets.telegram_chat_id
    if not proposals or not token or not chat_id:
        return 0
    posted = 0
    try:
        async with Bot(token=token) as bot:
            for p in proposals:
                if p.id is None:
                    continue
                try:
                    await bot.send_message(
                        chat_id=str(chat_id),
                        message_thread_id=thread_id(cfg.secrets.telegram_thread_account),
                        text=format_repair_proposal(p, must_answer=must_answer),
                        reply_markup=repair_keyboard(
                            p.id, p.kind, must_answer=must_answer is not None
                        ),
                    )
                    posted += 1
                except Exception:
                    logger.exception("repair card %s not sent", p.id)
    except Exception:
        logger.exception("repair cards not sent")
    return posted
