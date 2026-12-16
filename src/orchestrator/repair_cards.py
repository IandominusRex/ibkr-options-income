"""The EOD's book-repair step (risk-envelope Task 30; spec §3.7 item 2, ruling P10).

Measures the book on stored IV (as the EOD envelope line does), builds today's proposals with the
pure ``engine.repair.build_proposals``, stores them (``repair_proposals``), re-marks every stored
proposal's shadow value from the latest stored closes (tapped or not), and posts one tap-only card
per new proposal. Nothing here sends an order: a card's Approve is the only way anything in it is
ever acted on, and that act goes through the Rules Engine.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common.schemas import AccountSnapshot, PositionSnapshot, RepairProposal, TradeCandidate
from src.storage.db import session_scope
from src.storage.models import CandidateRow

log = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")


def todays_cc_candidates(today: date, positions: list[PositionSnapshot]) -> list[TradeCandidate]:
    """Today's stored covered-call candidates (every scan's survivors), each cut to the calls the
    wheel's own uncovered shares can still back now (``uncovered_call_capacity``); none left
    drops it."""
    from src.strategies.covered_call import uncovered_call_capacity

    start = datetime(today.year, today.month, today.day, tzinfo=_ET).astimezone(UTC)
    with session_scope() as s:
        payloads = [
            row.payload
            for row in s.scalars(
                select(CandidateRow).where(
                    CandidateRow.strategy == "covered_call",
                    CandidateRow.created_at >= start.replace(tzinfo=None),
                )
            )
        ]
    out: list[TradeCandidate] = []
    for raw in payloads:
        try:
            cand = TradeCandidate.model_validate(raw)
        except Exception:
            continue
        room = uncovered_call_capacity(positions, cand.underlying)
        if room < 1:
            continue
        out.append(cand.model_copy(update={"contracts": min(cand.contracts, room)}))
    return out


def addable_names() -> list[str]:
    """The names a new cash-secured put may still open on: ``would_own`` (the effective list,
    overrides composed) and ``actively_wheeling``."""
    from src.common.universe import effective_universe

    uni = effective_universe()
    names = {str(s).upper() for s in uni.get("would_own") or []}
    names |= {str(s).upper() for s in uni.get("actively_wheeling") or []}
    return sorted(names)


def sellable_shares(positions: list[PositionSnapshot]) -> dict[str, float]:
    """The wheel's own long shares per name less 100 per open short call on it (*positions* is
    the wheel's view, ``get_positions``: no value-book or LES share is in it; a ``risk_only`` line,
    shares no book explains yet, is skipped: it counts as risk and is never sold)."""
    shares: dict[str, float] = {}
    calls: dict[str, float] = {}
    for p in positions:
        name = (p.underlying or p.symbol).upper()
        if p.sec_type == "STK" and p.position > 0 and not p.risk_only:  # A10-F01: never sold
            shares[name] = shares.get(name, 0.0) + p.position
        elif (
            p.sec_type == "OPT" and p.right is not None and p.right.value == "C" and p.position < 0
        ):
            calls[name] = calls.get(name, 0.0) + abs(p.position)
    return {
        n: q - 100.0 * calls.get(n, 0.0)
        for n, q in shares.items()
        if q - 100.0 * calls.get(n, 0.0) >= 1
    }


def latest_close(symbol: str) -> float | None:
    from src.storage.price_history import load_bars

    bars = load_bars(symbol.upper(), limit=1)
    return bars[-1].close if bars and bars[-1].close > 0 else None


def build_and_store(
    positions: list[PositionSnapshot], account: AccountSnapshot, *, today: date
) -> list[RepairProposal]:
    """Build today's proposals and store the new ones; re-mark every stored proposal's shadow
    value. Returns the proposals stored today (with ids). Never raises."""
    from src.analytics.shock_inputs import build_inputs, stored_ivs
    from src.common.books import les_by_name_for_envelope, value_exposure
    from src.common.config import get_envelope_cfg
    from src.engine.envelope import room as envelope_room
    from src.engine.repair import build_proposals, shadow_value
    from src.storage.repair_proposals import mark_shadow_values, save_proposals

    saved: list[RepairProposal] = []
    try:
        from src.execution.stock_orders import resolve_stale_stock_orders

        resolve_stale_stock_orders(today)  # a DAY stock order cannot still work from a past day
    except Exception:
        log.exception("repair: stale stock orders not resolved")
    try:
        exposure = value_exposure()
        value_by_name = dict(exposure.by_name) if exposure.active and exposure.readable else {}
        underlyings = sorted(
            {(p.underlying or p.symbol).upper() for p in positions if p.sec_type == "OPT"}
        )
        inputs = build_inputs(
            positions,
            nlv=account.net_liquidation,
            value_by_name=value_by_name,
            les_by_name=les_by_name_for_envelope(),
            ivs=stored_ivs(underlyings),
        )
        room = envelope_room(inputs, today=today, may_start=False)
        proposals = build_proposals(
            inputs=inputs,
            room=room,
            cc_candidates=todays_cc_candidates(today, positions),
            addable=addable_names(),
            now=datetime.now(UTC),
            sellable=sellable_shares(positions),
            trim_points=get_envelope_cfg().trim_points,
            twin_spots={
                twin: px
                for twin in set(inputs.governing.values())
                if (px := latest_close(twin)) is not None
            },
        )
        saved = save_proposals(proposals, today)
    except Exception:
        log.exception("repair: today's proposals were not built")
    try:
        mark_shadow_values(
            today,
            lambda p: shadow_value(
                p,
                close=latest_close(p.symbol),
                twin_close=latest_close(p.twin) if p.twin else None,
                today=today,
            ),
        )
    except Exception:
        log.exception("repair: shadow values not marked")
    return saved


async def run_repair_step(
    positions: list[PositionSnapshot],
    account: AccountSnapshot,
    *,
    today: date,
    must_answer: float | None = None,
) -> int:
    """The EOD step: build, store, mark, and post the new cards. Returns the cards posted.
    *must_answer* (the active escalation's drawdown, percent) marks the new cards as must-answer."""
    import asyncio

    from src.notify.sender import send_repair_cards

    saved = await asyncio.to_thread(build_and_store, positions, account, today=today)
    return await send_repair_cards(saved, must_answer=must_answer)


async def run_must_answer_step(drawdown_pct: float, *, before: date | None = None) -> int:
    """P5 (b), the EOD's escalation step (Run 2 foundations Task 19): while the escalation is active,
    every proposal still pending is posted again as a must-answer card, each session, until a human
    approves, rejects or holds it (``/hold <id> <reason>``). *before* keeps the proposals built on an
    earlier day: the EOD posts today's new ones itself, already marked (``run_repair_step``). Returns
    the cards posted. Sends nothing but cards: a card's Approve is the only way anything in it acts.
    Never raises."""
    import asyncio

    from src.notify.sender import send_repair_cards
    from src.storage.repair_proposals import pending_proposals

    try:
        pending = await asyncio.to_thread(pending_proposals, before)
        return await send_repair_cards(pending, must_answer=drawdown_pct)
    except Exception:
        log.exception("repair: must-answer cards not posted")
        return 0
