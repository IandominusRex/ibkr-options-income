"""The command-drain loop's handlers and the ``drain_once`` entry point.

Runs inside ``approval_service`` (the process that holds the exec connection). Every
``interval`` seconds, the loop reads all ``pending`` commands and applies each one
through its registered handler. In M1 ``HANDLERS`` is empty — the only observable
behaviour is the unknown-kind path and the expiry sweep. This is deliberate: the
machinery is proven before anything can use it.

Design points that are not negotiable (see M1-write-foundation.md Task 1.5):

1. ``drain_once`` never raises. A handler that throws marks its own command ``failed``
   with the exception text and the loop continues to the next one.
2. An unknown kind is ``failed``, not skipped — a command sitting ``pending`` forever
   is the failure mode the operator cannot see. The value kinds
   (``src/common/value_commands.VALUE_KINDS``) are never read here: the value process
   drains them (spec §9.7); the TTL sweep still expires one it never picked up.
3. A command with an outstanding ``confirm_token`` is **skipped**, not failed — it is
   waiting for a human, which is not an error. Skipping does not count toward the
   return value.
4. The loop starts even when ``ib is None``. Commands that do not need the broker
   (reject, halt, resume, set_autonomy, universe edits) must still apply when TWS is
   down. Handlers that do need it fail their own command with ``broker_unavailable``.
5. ``expire_stale_commands`` runs once per drain, using ``approval.ttl_minutes``.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ib_async import IB
from sqlalchemy import select

from src.common.books import is_spreads_underlying
from src.common.config import get_config
from src.common.value_commands import VALUE_KINDS
from src.ibkr.portfolio import get_account_snapshot_async, get_positions
from src.storage.app_commands import (
    expire_stale_commands,
    mark_applied,
    mark_failed,
    pending_commands,
)
from src.storage.db import session_scope
from src.storage.models import RiskVerdictRow
from src.storage.portfolio_snapshots import save_portfolio_snapshot
from src.storage.system_settings import COMMAND_DRAIN_IBKR_CONNECTED_KEY, set_setting

log = logging.getLogger(__name__)

CommandHandler = Callable[..., Any]


class CommandFailed(Exception):
    """Raised by a handler to fail its own command with a machine-readable reason.

    The drain catches this and marks the command ``failed`` with the reason as
    ``result.reason`` (plus any ``detail``), so a receipt can render the cause
    instead of a raw exception string. Any other exception is a handler bug and
    is recorded as ``handler_error`` with the exception text.
    """

    def __init__(self, reason: str, detail: dict | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


# system_settings key: ISO UTC timestamp of the last completed drain cycle. Written
# AFTER the work, never before, so a hung handler cannot make the loop look healthy.
# M2's /options/controls reads this to tell an operator their click is queued and
# nothing is picking it up (spec §4.1, M1 Task 1.5 design point 6).
COMMAND_DRAIN_HEARTBEAT_KEY = "command_drain_heartbeat"

# Populated by M3 onwards; empty in M1.
HANDLERS: dict[str, CommandHandler] = {}


def register(kind: str) -> Callable[[CommandHandler], CommandHandler]:
    """Decorator. Each later milestone registers its own kinds here."""

    def decorator(fn: CommandHandler) -> CommandHandler:
        HANDLERS[kind] = fn
        return fn

    return decorator


async def drain_once(ib: IB | None, bot: Any, chat_id: str) -> int:
    """Apply every pending command. Returns how many were processed. Never raises.

    A command awaiting confirmation (``confirm_token`` is set) is skipped and does not
    count toward the return value. An unknown kind is failed with ``unknown_kind``.
    A throwing handler marks its own command ``failed`` and the loop continues.
    A connection that is down reaches the handlers as no broker (``ib=None``): it lists no
    positions, which a handler must not read as an empty account.
    """
    if ib is not None and not ib.isConnected():
        ib = None
    with session_scope() as s:
        # 1. Expire stale commands past their TTL.
        ttl = get_config().approval.ttl_minutes
        expired = expire_stale_commands(s, ttl)
        if expired:
            log.info("command drain: expired %d stale command(s)", expired)

        # 2. Read pending commands (after expiry, so expired ones are not processed).
        commands = pending_commands(s, exclude_kinds=VALUE_KINDS)
        s.commit()  # release the read lock before processing

    processed = 0
    for cmd in commands:
        # Skip commands awaiting a human confirmation.
        if cmd.confirm_token is not None:
            log.debug("command drain: skipping %d (awaiting confirmation)", cmd.id)
            continue

        try:
            handler = HANDLERS.get(cmd.kind)
            if handler is None:
                _fail(cmd.id, "unknown_kind")
                continue

            result = handler(ib=ib, bot=bot, chat_id=chat_id, command=cmd, payload=cmd.payload)
            # A handler may be a coroutine function (M4 Task 4.2's "promote" re-runs a scan
            # path and must await it) or a plain sync function (every earlier handler) — both
            # are supported so existing handlers need no change.
            if inspect.isawaitable(result):
                result = await result
            # Handlers return the result dict stored on the command. The M1
            # machinery wrapped everything as {"ok": True, "result": ...}; a
            # handler's own dict is stored verbatim so a receipt can read
            # fields like "decision" straight off `result` (M3 Task 3.1).
            _applied(cmd.id, result)
            processed += 1
        except CommandFailed as exc:
            log.info("command drain: %s command %d failed: %s", cmd.kind, cmd.id, exc.reason)
            _fail(cmd.id, exc.reason, exc.detail)
        except Exception as exc:
            log.exception("command drain: handler for %s raised", cmd.kind)
            _fail(cmd.id, "handler_error", {"error": str(exc)})

    # Heartbeat written AFTER the work, never before — a hung handler cannot make the
    # loop look healthy. Written even when nothing was processed, so a stalled queue
    # is distinguishable from a dead loop (M2 /options/controls reads this).
    set_setting(
        COMMAND_DRAIN_HEARTBEAT_KEY,
        datetime.now(UTC).isoformat(),
    )
    # IBKR-connected flag for the web status card's "IBKR connection" row (GET
    # /system/status) — written alongside the heartbeat, from the same `ib` this
    # drain cycle ran with, so a stale flag can never outlive a fresh heartbeat.
    set_setting(
        COMMAND_DRAIN_IBKR_CONNECTED_KEY,
        "true" if ib is not None and ib.isConnected() else "false",
    )
    return processed


def _applied(command_id: int, result: dict) -> None:
    with session_scope() as s:
        mark_applied(s, command_id, result)


def _fail(command_id: int, reason: str, detail: dict | None = None) -> None:
    with session_scope() as s:
        mark_failed(s, command_id, reason, detail)


# ---------------------------------------------------------------------------
# M3 Task 3.1 — approve / reject.
#
# The handler calls ``_process_button`` and does not reimplement one line of it.
# If a future refactor makes the web path diverge from the Telegram path, every
# safety property tested against Telegram silently stops covering the web —
# ``test_the_handler_calls_process_button_rather_than_reimplementing_it`` exists
# to make that refactoring loudly fail instead.
#
# The import is deferred to call time because ``approval_service`` imports this
# module at its own import time (for ``drain_once``); a module-level import
# would be circular.
# ---------------------------------------------------------------------------


def _process_button(approval_id: int, action: str) -> tuple[bool, str, str]:
    """Indirection to ``src.notify.approval_service._process_button``.

    Deferred so ``approval_service`` (which imports this module at import time
    for ``drain_once``) is not a circular import. Tests monkeypatch THIS name to
    assert the handler delegates rather than reimplementing. The one thing it adds is who
    decided: a decision drained from the console is recorded as "web".
    """
    from src.notify.approval_service import _process_button as real

    return real(approval_id, action, decided_by="web")


def _apply_approval_decision(*, command: Any, action: str, **_: Any) -> dict:
    """Apply an approve or reject intent by calling ``_process_button`` unchanged.

    Returns the result dict stored on the command. Raises ``CommandFailed`` to
    fail the command. ``ib`` is deliberately unused: a reject with TWS down
    must still apply, and an approve only creates a ``QUEUED`` ``OrderRow``
    that ``process_queued_orders`` picks up when the exec connection returns
    (existing behaviour). The handler sends no Telegram message — notification
    stays with the existing order poll loop, which already reports fills; two
    notification paths for one order is how duplicates start.
    """
    from src.api.models.commands import ApprovePayload, RejectPayload

    payload_cls = ApprovePayload if action == "approve" else RejectPayload
    payload = payload_cls(**command.payload)

    found, decision_text, _short = _process_button(payload.approval_id, action)
    if not found:
        raise CommandFailed("approval_not_found")
    # An already-decided approval is NOT a failure: ``_process_button`` returned
    # "Already <status>" and mutated nothing, but the intent's goal — this
    # approval is decided — is satisfied. Marking it failed would make a normal
    # Telegram-vs-console race look like a malfunction.
    return {"decision": decision_text, "approval_id": payload.approval_id}


@register("approve")
def _approve(*, command: Any, **_: Any) -> dict:
    """Apply an approve intent by calling ``_process_button`` unchanged."""
    return _apply_approval_decision(command=command, action="approve")


@register("reject")
def _reject(*, command: Any, **_: Any) -> dict:
    """Apply a reject intent by calling ``_process_button`` unchanged."""
    return _apply_approval_decision(command=command, action="reject")


# ---------------------------------------------------------------------------
# M4 Task 4.2 — promote.
#
# The API-boundary guard (`src.api.routers.commands.assert_promotable`, M4 Task 4.1) already
# refused a non-promotable stage before this command row could exist. That guard read a
# *stored* `RiskVerdictRow` — a snapshot of what a past scan saw. This handler is the belt of
# the belt-and-braces: it re-prices and re-gates the requested contract right now, through the
# exact same generators/scoring/Rules-Engine path a `/scan TICKER` would use, and only raises
# an approval if the fresh run still clears the gate. Nothing from the stored row reaches the
# approval except the (candidate_id, symbol, strategy, strike, expiry) used to select which
# contract to look for — every number on the resulting approval comes from the fresh run.
# ---------------------------------------------------------------------------


def _original_stage(candidate_id: str) -> str | None:
    """The most recent stored ``risk_verdicts`` stage for *candidate_id*, or ``None``.

    Mirrors ``src.api.routers.commands.assert_promotable``'s query exactly (same
    ordering: ``created_at`` descending, ``id`` descending, limit 1) so the two
    lookups agree on what "the assessed row" means — but this is a plain read, not
    an HTTP-raising guard, since this module is not the API layer and cannot import
    that function without pulling in FastAPI's `HTTPException`.

    Returns ``None`` when no row exists at all — which should not normally happen
    since the API guard already required one to exist before this command row
    could be created, but the drain handler does not share that guarantee
    structurally (see ``test_no_promote_path_exists_for_a_gate_rejected_contract``,
    which enqueues a promote command directly, bypassing the API guard entirely).
    """
    with session_scope() as s:
        row = s.execute(
            select(RiskVerdictRow)
            .where(RiskVerdictRow.candidate_id == candidate_id)
            .order_by(RiskVerdictRow.created_at.desc(), RiskVerdictRow.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        return row.stage if row is not None else None


@register("promote")
async def _promote(*, command: Any, ib: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Re-price and re-gate a promoted candidate; raise a PENDING approval if it still clears.

    Never places, sizes, or bypasses the Rules Engine — it drives the identical
    `_price_and_gate_ticker` path the Telegram `/scan TICKER` command uses (chain fetch,
    analytics, CC/CSP screens, scoring, `validate_candidates`), then searches the gate-passed
    output for the exact (strategy, strike, expiry) the operator asked to promote. Raises
    ``CommandFailed`` with the most specific reason available when it cannot (see
    ``docs/web/commands.md``'s promote failure-reason table). ``ib is None`` fails immediately
    with ``broker_unavailable`` — a promote needs a fresh chain and cannot be honestly served
    without one. A `TickerPricingAborted` (the analytics or portfolio fetch failed outright,
    before a chain was even screened) folds into ``chain_unavailable`` too — same "no fresh,
    honest price for this ticker" umbrella a chain-fetch failure already reports under — with
    the failed stage carried in the detail rather than inventing a fifth reason code.
    """
    from src.api.models.commands import PromotePayload
    from src.orchestrator.scan import TickerPricingAborted, _price_and_gate_ticker

    if ib is None:
        raise CommandFailed("broker_unavailable")

    payload = PromotePayload(**command.payload)

    try:
        priced = await _price_and_gate_ticker(ib, payload.symbol)
    except TickerPricingAborted as exc:
        raise CommandFailed(
            "chain_unavailable", {"stage": exc.stage, "detail": exc.detail}
        ) from exc

    # Check chain failure before searching `scored` at all — an empty chain from a real
    # failure must not be reported as "contract not priced".
    if priced.chain_error is not None:
        raise CommandFailed("chain_unavailable", {"detail": priced.chain_error})

    match = next(
        (
            c
            for c in priced.scored
            if c.strategy.value == payload.strategy
            and c.strike == payload.strike
            and c.expiry == payload.expiry
            and c.underlying == payload.symbol
        ),
        None,
    )
    if match is None:
        raise CommandFailed("contract_not_priced", {"priced_count": len(priced.quotes)})

    if command.payload.get("value_put"):
        # Value book §9.1: a value-suggested put may not be struck above the price worth paying,
        # read now through the read-only value view (no value book code is imported). Part 6's
        # strip sets the flag (and adds it to the API model); it can only narrow what is sent.
        from src.common.value_view import put_ceiling

        ceiling = put_ceiling(payload.symbol)
        if ceiling is None or match.strike > ceiling:
            raise CommandFailed("above_value_ceiling", {"strike": match.strike, "ceiling": ceiling})

    verdict = priced.verdict_map.get(match.candidate_id)
    if verdict is None or verdict.verdict.value != "pass":
        reasons = list(verdict.reasons) if verdict is not None else []
        raise CommandFailed("gate_rejected", {"reasons": reasons})

    # The score-floor check is a re-derivation safeguard, not a re-enforcement of the same
    # bar for every stage: a `score_floor` candidate is, by definition, one whose score
    # already sits below this minimum — that's the entire reason it's in that stage, and
    # promoting it is letting the operator go below a bar they configured themselves
    # (P2-design.md §5.2), not something to reject again. Every other original stage
    # (`dedupe`, `top_n`, unknown/missing) keeps the check: the fresh run might reveal a
    # score has newly dropped for a reason unrelated to why it was staged.
    if _original_stage(payload.candidate_id) != "score_floor" and (
        match.blended_score < priced.min_score
    ):
        raise CommandFailed(
            "score_below_minimum",
            {"score": match.blended_score, "minimum": priced.min_score},
        )

    from src.execution.promote_pipeline import queue_promoted_for_approval

    ttl_minutes = get_config().approval.ttl_minutes
    approval_id = queue_promoted_for_approval(match, chat_id=chat_id, ttl_minutes=ttl_minutes)
    if approval_id is None:
        # `queue_promoted_for_approval` returns None only when an order is already active for
        # this candidate — a replayed drain, not a failure: the intent's goal (this contract
        # has a proposal in flight) is already satisfied. Mirrors `_apply_approval_decision`'s
        # "already decided" outcome above.
        return {"approval_id": None, "note": "order_already_active"}
    return {"approval_id": approval_id}


# ---------------------------------------------------------------------------
# M5 Task 5.1 — roll_request (decision path replaced by the 2026-10-11 roll redesign).
#
# The console asks the system to PROPOSE a roll; the operator then approves that proposal
# through M3's path. There is no button that rolls a position. `roll_pipeline.evaluate_roll`
# does the entire job — the same call the intraday monitor makes — and this handler resolves
# the position and maps the policy's decision onto the five operator-meaningful reasons in
# `docs/web/commands.md`'s roll_request table.
#
# The roll's economic bounds are the roll policy's alone (RollCfg). The handler adds none and
# relaxes none. `tests/test_write_path_invariants.py` pins that no economic token leaks into
# this file and that the web and the monitor share one decision path.
# ---------------------------------------------------------------------------


@register("roll_request")
async def _roll_request(*, command: Any, ib: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Ask the system to propose a roll for one open short.

    Runs ``roll_pipeline.evaluate_roll`` (``manual=True``) — the monitor's own decision path.
    Returns ``{"approval_id": int, "candidate_id": str}`` when the policy proposes a roll.
    Raises ``CommandFailed`` with one of the five reasons in ``docs/web/commands.md``'s
    roll_request table otherwise; ``no_qualifying_roll`` carries the policy's decision.
    """
    if ib is None:
        raise CommandFailed("broker_unavailable")

    from src.api.models.commands import RollRequestPayload

    payload = RollRequestPayload(**command.payload)

    from src.ibkr.portfolio import get_positions

    position = next((p for p in get_positions(ib) if p.symbol == payload.position_symbol), None)
    if position is None:
        raise CommandFailed("position_not_found")
    if position.sec_type != "OPT" or position.position >= 0:
        raise CommandFailed("not_an_open_short")

    from src.execution.roll_pipeline import evaluate_roll

    # The same decision path the monitor runs (2026-10-11 roll redesign): targeted fetch →
    # roll policy → decision-time Rules Engine pass → PENDING approval. The operator asked, so
    # no trigger gate applies; the policy and its limits do, unchanged.
    decision, approval_id = await evaluate_roll(
        ib,
        position,
        chat_id=chat_id,
        ttl_minutes=get_config().approval.ttl_minutes,
        manual=True,
    )
    if decision.action == "roll" and decision.candidate is not None:
        if approval_id is None:
            # Constructed and gate-passed, but the approval could not be written — an internal
            # pipeline error, not a sixth operator reason.
            raise RuntimeError("evaluate_roll proposed a roll but raised no approval")
        return {"approval_id": approval_id, "candidate_id": decision.candidate.candidate_id}
    if decision.action == "defer":
        if decision.reason == "roll_pending":
            raise CommandFailed("roll_already_working", {"approval_id": approval_id})
        raise CommandFailed("chain_unavailable", {"detail": decision.detail or decision.reason})
    raise CommandFailed(
        "no_qualifying_roll", {"decision": decision.action, "reason": decision.reason}
    )


# ---------------------------------------------------------------------------
# M6 Task 6.1 — halt / resume / set_autonomy.
#
# The three control-plane handlers. None of them touches an order path: they flip the
# same `system_settings` keys the Telegram /halt, /resume and /autonomy commands flip
# (`set_halted`, `set_autonomy_level`), so there is exactly one halt flag and one
# autonomy rung, read through `system_settings.HALT_KEY` / `get_autonomy_level` by every
# consumer. Two halt flags would be a catastrophe — one of them would silently stop
# being read. The reference behaviour is `handle_halt_command` / `handle_resume_command`
# / `handle_autonomy_command` in approval_service.py.
#
# The asymmetry that shapes them (M6): halting when you did not mean to costs some
# missed premium; failing to halt when you meant to can cost a great deal more. So
# halt/resume are idempotent and always `applied` (the operator's intent is satisfied),
# and never fail for lack of a broker — TWS being down is a common shape of "something
# is wrong", which is exactly when halting matters most. set_autonomy enforces the same
# promotion evidence gate Telegram does (`promotion_blockers`), so the web is not the
# rung ladder's back door.
#
# Each handler sends a Telegram notification — the one place a handler notifies,
# because these are control-plane changes with no order-poll loop to report them later.
# A halt raised from the browser must be visible to the operator wherever they are.
# ---------------------------------------------------------------------------


def _notify(bot: Any, chat_id: str, text: str) -> None:
    """Best-effort Telegram send. A control must apply even when Telegram is down too.

    The bot's send_message is async in production; the call is scheduled without
    blocking the drain either way (fire-and-forget through the event loop).
    """
    try:
        import asyncio

        coro = bot.send_message(chat_id=chat_id, text=text)
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except Exception:
        log.warning("control notification failed", exc_info=True)


@register("halt")
def _halt(*, command: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Set the kill switch. Never needs the broker, never fails for lack of one.

    Idempotent: halting an already-halted system is `applied` — the operator's intent
    is satisfied, not an error. The reason (defaulted to a readable sentence when empty,
    so `/status` and the console always say something useful) is recorded in
    `HALT_REASON_KEY` through `set_halted`, exactly like Telegram's /halt.
    """
    from src.api.models.commands import HaltPayload
    from src.storage.system_settings import set_halted

    payload = HaltPayload(**command.payload)
    reason = (payload.reason or "").strip() or "halted from the web console"
    set_halted(True, reason)
    log.warning("Kill switch ENGAGED via web command %s — %s", command.id, reason)
    _notify(bot, chat_id, f"Execution HALTED from the web console: {reason}")
    return {"halted": True, "reason": reason}


@register("resume")
def _resume(*, command: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Release the kill switch. Also idempotent and broker-free.

    Records who released it in the command's `result` (`requested_by`), because
    releasing the kill switch re-arms execution and the ledger should say who did.
    """
    from src.storage.system_settings import set_halted

    set_halted(False)
    log.warning("Kill switch RELEASED via web command %s (by %s)", command.id, command.requested_by)
    _notify(
        bot,
        chat_id,
        "Execution RESUMED from the web console. QUEUED orders resume on the next poll cycle.",
    )
    return {"halted": False, "released_by": command.requested_by}


@register("set_autonomy")
def _set_autonomy(*, command: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Move the autonomy rung. The four `AutonomyLevel` values are enforced at parse
    time (M1's `SetAutonomyPayload.level: AutonomyLevel`); this handler never coerces
    an unknown value. Promotion is refused the same way Telegram refuses it —
    `promotion_blockers` must be empty — so the web is not a back door around the
    evidence gate. Demotion (including a same-rung no-op) always applies.
    """
    from src.api.models.commands import SetAutonomyPayload
    from src.storage.system_settings import (
        get_autonomy_level,
        promotion_blockers,
        set_autonomy_level,
    )

    payload = SetAutonomyPayload(**command.payload)
    blockers = promotion_blockers(payload.level)
    if blockers:
        raise CommandFailed("promotion_refused", {"blockers": blockers})
    set_autonomy_level(payload.level)
    log.warning(
        "Autonomy level set to %s via web command %s (by %s)",
        payload.level.value,
        command.id,
        command.requested_by,
    )
    _notify(bot, chat_id, f"Autonomy set to {payload.level.value.upper()} from the web console.")
    return {"level": payload.level.value, "previous": get_autonomy_level().value}


@register("set_roll_mode")
def _set_roll_mode(*, command: Any, bot: Any, chat_id: str, **_: Any) -> dict:
    """Choose whether breach rolls auto-execute (``auto``) or wait for a tap (``propose``).

    Idempotent and broker-free, like ``set_autonomy``. It only flips ``system_settings``
    ``roll_mode``, which ``may_auto_roll`` reads when a roll is queued — the Rules Engine,
    the re-gate and the send-time checks are the same either way, and ``propose`` is the more
    conservative side, so there is no evidence gate.
    """
    from src.api.models.commands import SetRollModePayload
    from src.storage.system_settings import get_roll_mode, set_roll_mode

    payload = SetRollModePayload(**command.payload)
    previous = get_roll_mode()
    set_roll_mode(payload.mode)
    log.warning(
        "Roll mode set to %s via web command %s (by %s)",
        payload.mode,
        command.id,
        command.requested_by,
    )
    _notify(
        bot,
        chat_id,
        "Rolls will now "
        + (
            "execute automatically on FULL autonomy"
            if payload.mode == "auto"
            else "wait for your approval"
        )
        + " (set from the web console).",
    )
    return {"mode": payload.mode, "previous": previous}


@register("set_income_target")
def _set_income_target(*, command: Any, **_: Any) -> dict:
    """Set the monthly income target Home's pay card measures against (2026-10-15).

    Idempotent and broker-free, like ``set_roll_mode``. It writes one ``system_settings`` row
    that only the web API's read side ever consults; nothing in the Rules Engine, the sizing or
    the scan path reads it, so there is no evidence gate and no Telegram message.
    """
    from src.api.models.commands import SetIncomeTargetPayload
    from src.storage.system_settings import get_income_target, set_income_target

    payload = SetIncomeTargetPayload(**command.payload)
    previous = get_income_target()
    set_income_target(payload)
    log.info(
        "Income target set to %s via web command %s (by %s)",
        payload.mode,
        command.id,
        command.requested_by,
    )
    return {
        "target": payload.model_dump(exclude_none=True),
        "previous": previous.model_dump(exclude_none=True) if previous else None,
    }


# ---------------------------------------------------------------------------
# M7 Task 7.4 — universe_add / universe_remove.
#
# All real validation (non-overridable list -> 422, actively_wheeling remove -> 409,
# unknown symbol -> 404) already happened at the API boundary before this command could
# ever be created — enforced at both entry points, src/api/routers/universe.py's thin
# wrappers and (since the M7 final-review fix round) the generic POST /commands route in
# src/api/routers/commands.py. The one exception kept here as defence in depth: an add for a
# spreads-book underlying (reserved_for_spreads_book, also refused at the API) fails. Every
# other command that reaches these handlers is valid and applies. Neither sends
# a Telegram notification either (unlike halt/resume/set_autonomy) — a universe edit is
# reversible, non-urgent config, not a safety-critical control.
# ---------------------------------------------------------------------------


@register("universe_add")
def _universe_add(*, command: Any, **_: Any) -> dict:
    """Upsert an 'add' override. Idempotent — repeating it is applied, not an error, the
    same idempotency shape as halt/resume/set_autonomy. Invalidates the cache so the edit
    is live in this process immediately, not up to 60s later."""
    from src.api.models.commands import UniversePayload
    from src.common.universe import invalidate_universe_cache
    from src.storage.universe_overrides import set_override

    payload = UniversePayload(**command.payload)
    if is_spreads_underlying(payload.symbol):
        raise CommandFailed("reserved_for_spreads_book")
    with session_scope() as s:
        set_override(
            s,
            symbol=payload.symbol,
            list_name=payload.list_name,
            action="add",
            created_by=command.requested_by,
        )
    invalidate_universe_cache()
    return {"symbol": payload.symbol.upper(), "list_name": payload.list_name, "action": "add"}


@register("universe_remove")
def _universe_remove(*, command: Any, **_: Any) -> dict:
    """Upsert a 'remove' override — NOT clear_override. A remove always means "record an
    override that suppresses this symbol," whether the symbol started in the YAML base or
    was itself an override-add; deleting the row (clear_override) would silently do nothing
    for a YAML-base symbol, which is the wrong behaviour for an explicit remove request."""
    from src.api.models.commands import UniversePayload
    from src.common.universe import invalidate_universe_cache
    from src.storage.universe_overrides import set_override

    payload = UniversePayload(**command.payload)
    with session_scope() as s:
        set_override(
            s,
            symbol=payload.symbol,
            list_name=payload.list_name,
            action="remove",
            created_by=command.requested_by,
        )
    invalidate_universe_cache()
    return {"symbol": payload.symbol.upper(), "list_name": payload.list_name, "action": "remove"}


# ---------------------------------------------------------------------------
# P3-P4 M1 Task 1.4 — refresh.
#
# The phase's only write, and the least dangerous command in the system: capture positions
# and account values NOW and append one `portfolio_snapshots` row (source="refresh"). It
# creates no candidate, no approval, and no order — pinned by test_drain_refresh.py — so
# it needs no live-mode confirm_token and sends no Telegram notification (a refresh is
# reversible, non-urgent, and not a safety-critical control; this matches how
# universe_add/universe_remove deliberately stay silent while halt/resume do not).
#
# It ignores the monitor's interval gate: the gate is the monitor's cadence control, not
# a rate limit on the operator. But a refresh command's row still counts toward the
# monitor's gate, because that gate reads the table's newest captured_at — free, by
# construction. There is no dedupe key, so two refreshes in a row both apply.
# ---------------------------------------------------------------------------


@register("refresh")
async def _refresh(*, command: Any, ib: IB | None, **_: Any) -> dict:
    """Capture positions and account values now and write one portfolio snapshot.

    Ignores the monitor's interval gate: an operator asking for a fetch gets one.
    Raises CommandFailed("broker_unavailable") when ib is None.

    Returns {"captured_at": "<iso>", "positions": <int>, "snapshot_id": <int>}.
    """
    if ib is None:
        # Must not write a row containing whatever the last known state was — a
        # refresh that silently writes stale data is worse than one that says it
        # could not run.
        raise CommandFailed("broker_unavailable")

    try:
        positions = get_positions(ib)
        account = await get_account_snapshot_async(ib, get_config().secrets.ibkr_account)
    except Exception as exc:
        raise CommandFailed("broker_unavailable", {"detail": str(exc)}) from exc

    captured_at = datetime.now(UTC)
    snapshot_id = save_portfolio_snapshot(
        account=account,
        positions=positions,
        source="refresh",
        captured_at=captured_at,
    )
    if snapshot_id is None:
        # save_portfolio_snapshot swallows its own failures and returns None; a
        # failed write is the command's failure, not a handler bug.
        raise CommandFailed("snapshot_failed")
    return {
        "captured_at": captured_at.isoformat(),
        "positions": len(positions),
        "snapshot_id": snapshot_id,
    }


# ---------------------------------------------------------------------------
# Trade ledger (docs/superpowers/specs/2026-10-04-trade-ledger-design.md §6.1, R7, R11).
#
# Reporting-only writes: none of these touch an approval, an order, or a gate. ``ledger_import``
# strips the uploaded file out of the command row once handled (applied or failed) so a 5 MB
# statement never lingers in app_commands.
# ---------------------------------------------------------------------------


def _write_stripped_payload(command_id: int, filename: str, size: int) -> None:
    """The actual DB write behind ``_strip_upload``, split out as its own narrow seam.

    This is the one thing ``_strip_upload`` does, and the one thing a test needs to fail
    in isolation to exercise F21 — patching this name touches nothing else in the module
    (unlike patching ``session_scope`` itself, which ``_applied``/``_fail``/``drain_once``
    also use, or patching a lazily-imported name from ``src.storage.db``, which would also
    poison any other module's *first* lazy import of it for the rest of the process —
    e.g. ``src.ledger.ingest``'s own module-level ``session_scope`` binding, which is
    captured once at its first import and never re-read).
    """
    from src.storage.models import AppCommandRow

    with session_scope() as s:
        row = s.get(AppCommandRow, command_id)
        if row is not None:
            row.payload = {"filename": filename, "content_bytes": size}


def _strip_upload(command_id: int, filename: str, size: int) -> None:
    """Replace the uploaded content with its byte count once the import has been handled.

    Wrapped in its own try/except (controller ruling F21): this call lives in
    ``_ledger_import``'s ``finally``, which runs whether the import applied or raised
    ``CommandFailed``. A failure in here (e.g. the DB write itself fails) must never
    propagate — an exception out of a ``finally`` replaces whatever was in flight (a
    return value, or a ``CommandFailed`` on its way out), silently turning a real result
    into an unrelated ``handler_error``. Logged, not raised, so the drain still never
    raises (design point 1 of this module's docstring) and the operator still sees
    whatever happened to the import itself.
    """
    try:
        _write_stripped_payload(command_id, filename, size)
    except Exception:
        log.exception("ledger_import: failed to strip uploaded content from command %d", command_id)


@register("ledger_import")
async def _ledger_import(*, command: Any, **_: Any) -> dict:
    """Parse and ingest an uploaded Activity Statement CSV.

    ``async def`` (controller ruling F8): parsing a multi-MB statement and ingesting it
    (hashing every row, the twin-match pass) is CPU-bound work that would otherwise block
    this process's event loop — the same loop the command-drain cycle and every other
    in-flight async handler (promote, roll_request, refresh) share. The parse and the
    ingest both run inside one ``asyncio.to_thread`` call so the loop stays free for the
    length of the whole operation, not just part of it.
    """
    from src.api.models.commands import LedgerImportPayload
    from src.ledger.activity_csv import NotAnActivityStatement, parse_activity_csv
    from src.ledger.ingest import ingest

    payload = LedgerImportPayload(**command.payload)
    try:
        if payload.filename.lower().endswith(".pdf") or payload.content.lstrip().startswith("%PDF"):
            raise CommandFailed("pdf_not_supported")

        def _parse_and_ingest() -> dict:
            try:
                statement = parse_activity_csv(payload.content)
            except NotAnActivityStatement as exc:
                raise CommandFailed("not_an_activity_statement", {"detail": str(exc)}) from exc
            result = ingest(statement, source="csv", filename=payload.filename)
            if result.status != "ok":
                raise CommandFailed(
                    result.reason or "import_failed",
                    {
                        "run_id": result.run_id,
                        "errors": [e.model_dump() for e in result.errors[:50]],
                    },
                )
            return {
                "run_id": result.run_id,
                "counts": result.counts,
                "warnings": len(result.errors),
            }

        return await asyncio.to_thread(_parse_and_ingest)
    finally:
        _strip_upload(command.id, payload.filename, len(payload.content))


@register("ledger_annotate")
def _ledger_annotate(*, command: Any, **_: Any) -> dict:
    """Apply an operator annotation. Only the fields present in the payload are changed."""
    from src.api.models.commands import LedgerAnnotatePayload
    from src.ledger.annotations import annotate

    payload = LedgerAnnotatePayload(**command.payload)
    fields = payload.model_dump(include=payload.model_fields_set - {"order_key"})
    with session_scope() as s:
        annotate(s, order_key=payload.order_key, fields=fields, updated_by=command.requested_by)
    return {"order_key": payload.order_key, "updated": sorted(fields)}


@register("ledger_ca_reviewed")
def _ledger_ca_reviewed(*, command: Any, **_: Any) -> dict:
    """Flag one corporate action as human-reviewed. Fails ``not_found`` for an unknown id."""
    from src.api.models.commands import LedgerCaReviewedPayload
    from src.ledger.annotations import mark_corporate_action_reviewed

    payload = LedgerCaReviewedPayload(**command.payload)
    with session_scope() as s:
        if not mark_corporate_action_reviewed(s, payload.corporate_action_id):
            raise CommandFailed("not_found")
    return {"corporate_action_id": payload.corporate_action_id}


# ---------------------------------------------------------------------------
# News thread (docs/superpowers/specs/2026-10-09-news-thread-design.md §7.6) — news_brief.
#
# Inserts one news_requests row through src.news.briefs (the only src.news module this process
# may import, spec §10.7). Creates no candidate, approval or order; no live confirm token; no
# Telegram message from here — the brief itself lands in the News thread.
# ---------------------------------------------------------------------------


@register("news_brief")
def _news_brief(*, payload: dict, **_: Any) -> dict:
    import src.news.briefs as briefs  # not `from src.news import briefs`: the fence sees `src.news`

    try:
        sym = briefs.normalize_symbol(str(payload.get("symbol", "")))
        req = briefs.enqueue_brief(sym, "web")
    except briefs.InvalidSymbol as exc:
        raise CommandFailed("invalid_symbol") from exc
    return {"request_id": req, "symbol": sym}


# ---------------------------------------------------------------------------
# Run 2 foundations Task 22 — the web order form (`discretionary_order`, `discretionary_confirm`).
#
# The same path as Telegram's /buy and /sell (``src/execution/discretionary_orders.py``): the first
# kind opens an intent, measures it and posts the card to Telegram; the second is the tap that
# sends it (the stock order path, gated at decision and again at send time). The send runs as a
# background task, so the drain is not held for the fill timeout; the web polls the intent.
# ---------------------------------------------------------------------------


async def _post_discretionary_card(bot: Any, chat_id: str, prepared: Any) -> None:
    """The intent's card in the account thread, as Telegram's /buy posts it (best effort: the
    intent stands and the web shows it even when Telegram is down)."""
    from src.notify.sender import discretionary_card, thread_id

    try:
        text, markup = discretionary_card(prepared)
        await bot.send_message(
            chat_id=chat_id,
            message_thread_id=thread_id(get_config().secrets.telegram_thread_account),
            text=text,
            reply_markup=markup,
        )
    except Exception:
        log.warning("discretionary card %s not posted", prepared.intent_id, exc_info=True)


@register("discretionary_order")
async def _discretionary_order(
    *, command: Any, ib: Any, bot: Any, chat_id: str, payload: dict, **_: Any
) -> dict:
    from src.api.models.commands import DiscretionaryOrderPayload
    from src.execution import discretionary_orders as do

    p = DiscretionaryOrderPayload(**payload)
    prepared = await do.request(ib, p.side, p.symbol.lstrip("$").upper(), p.qty, "web")
    await _post_discretionary_card(bot, chat_id, prepared)
    return {
        "intent_id": prepared.intent_id,
        "status": prepared.status,
        "within_budget": prepared.within_budget,
        "over_budget": prepared.over_budget,
        "reasons": prepared.reasons,
        "numbers": prepared.numbers,
    }


@register("discretionary_confirm")
async def _discretionary_confirm(
    *, command: Any, ib: Any, bot: Any, chat_id: str, payload: dict, **_: Any
) -> dict:
    from src.api.models.commands import DiscretionaryConfirmPayload
    from src.execution import discretionary_orders as do

    p = DiscretionaryConfirmPayload(**payload)
    try:
        intent = do.start_send(ib, p.intent_id, p.reason)
    except do.NotSendable as exc:
        raise CommandFailed(exc.code, {"text": exc.text}) from exc
    return {
        "intent_id": p.intent_id,
        "status": intent.status if intent is not None else "unknown",
        "order_ref": f"manual:{p.intent_id}",
    }
