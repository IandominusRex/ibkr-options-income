"""The counterfactual record of sizing actions (spec section 10): `sizing_actions` rows.

Every time the market regime, the leveraged-ETF ceiling or (a later task) Claude's cut makes a
CSP smaller than the deterministic size it would otherwise have been, or stops it, one row says
what the size would have been, what was sent, and why. A human reads the outcome later
(`scripts/sizing_report.py`); nothing here is ever read back by the engine, the sizer or
execution.

The same contract is trimmed on every 15-minute scan, so the write is an **upsert** keyed on
(``key`` or the candidate id, ``kind``, the ET day): the first row of the day is kept and later
calls only refresh ``sent_contracts``, ``reason`` and ``order_id`` (ruling 20). A CSP that was
never sent is keyed per *name*, ``csp:<SYM>:<kind>:<ET day>``, so one blocked name is one row
however many strikes and cycles it was rejected on (ruling 44).

Every function here swallows its own errors: a counterfactual write must never fail a scan or an
order.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.common.config import get_config
from src.common.market_hours import today_et
from src.common.schemas import MarketRegime, Strategy, TradeCandidate
from src.storage.db import session_scope
from src.storage.iv_history import prior_iv
from src.storage.models import SizingActionRow

log = logging.getLogger(__name__)

# Gate reasons that mean "the market regime said no" (engine/regime_limits.py), as opposed to
# the book (concentration, cash, ...): a name rejected only for these is a regime block.
REGIME_REASONS: tuple[str, ...] = (
    "regime_budget",
    "regime_ceiling",
    "leveraged_ceiling",
    "regime_daily_limit",
)

# The scale-in ladder's gate reasons and the counterfactual kind each is recorded under. The
# sizer rejects these before a candidate reaches the gate, so they come in as generator rejects.
LADDER_KINDS: dict[str, str] = {
    "loss_exit_cooldown": "loss_exit_cooldown",
    "scale_in_zone_not_reached": "scale_in_zone",
}


def _regime_of(cand: TradeCandidate) -> str:
    return cand.sizing.regime.value if cand.sizing is not None else MarketRegime.NORMAL.value


def record_action(
    *,
    cand: TradeCandidate,
    kind: str,
    deterministic: int,
    sent: int,
    reason: str,
    picture_version: str | None = None,
    order_id: int | None = None,
    key: str | None = None,
    session: Session | None = None,
) -> None:
    """Upsert one `sizing_actions` row for (*key* or the candidate id, *kind*, today's ET day).

    The first row of the day is kept (``deterministic_contracts`` and ``entry_iv`` are taken
    from it); later calls update ``sent_contracts``, ``reason`` and, when given, ``order_id``.
    With *session* the write joins the caller's transaction (inside a savepoint, so a failure
    here cannot poison the caller's work); without it the write has its own. Never raises.
    """
    try:
        day = today_et()
        record_key = key or cand.candidate_id

        def write(s: Session) -> None:
            row = (
                s.query(SizingActionRow)
                .filter_by(record_key=record_key, kind=kind, action_day=day)
                .first()
            )
            if row is None:
                s.add(
                    SizingActionRow(
                        created_at=datetime.now(UTC),
                        candidate_id=cand.candidate_id,
                        underlying=cand.underlying,
                        strategy=cand.strategy.value,
                        right=cand.right.value,
                        strike=cand.strike,
                        expiry=cand.expiry,
                        premium=cand.premium,
                        kind=kind,
                        regime=_regime_of(cand),
                        picture_version=picture_version,
                        deterministic_contracts=deterministic,
                        sent_contracts=sent,
                        reason=reason,
                        action_day=day,
                        order_id=order_id,
                        entry_iv=cand.current_iv,
                        record_key=record_key,
                    )
                )
            else:
                row.sent_contracts = sent
                row.reason = reason
                if order_id is not None:
                    row.order_id = order_id

        if session is not None:
            with session.begin_nested():
                write(session)
        else:
            with session_scope() as s:
                write(s)
    except Exception:
        log.warning("sizing action not recorded (%s %s)", kind, cand.candidate_id, exc_info=True)


def record_stock_action(
    *,
    kind: str,
    symbol: str,
    side: str,
    qty: int,
    sent: int,
    price: float,
    reason: str,
    order_id: int | None = None,
) -> None:
    """Upsert one ``sizing_actions`` row for an LES share order (risk-envelope Task 32a, L7):
    kind ``les_record`` (the ``record`` mode's would-be order and its Rules Engine verdict,
    ``sent_contracts`` the shares ``on`` would have sent) or ``les_order`` (what ``on`` sent).
    Keyed ``les:<SYM>:<side>`` per kind and ET day. ``strategy`` is the stock strategy, the share
    count stands in the contract columns, ``strike`` is the quote's mid and ``expiry`` the day.
    The row is born resolved: the CSP counterfactual (``sizing_counterfactual``) values option
    contracts and has nothing to value here. Never raises."""
    try:
        day = today_et()
        key = f"les:{symbol.upper()}:{side.lower()}"
        strategy = "stock_buy" if side.upper() == "BUY" else "stock_sell"
        with session_scope() as s:
            row = (
                s.query(SizingActionRow)
                .filter_by(record_key=key, kind=kind, action_day=day)
                .first()
            )
            if row is None:
                now = datetime.now(UTC)
                s.add(
                    SizingActionRow(
                        created_at=now,
                        candidate_id=key,
                        underlying=symbol.upper(),
                        strategy=strategy,
                        right="S",
                        strike=float(price),
                        expiry=day,
                        premium=0.0,
                        kind=kind,
                        regime="les",
                        deterministic_contracts=int(qty),
                        sent_contracts=int(sent),
                        reason=reason,
                        action_day=day,
                        order_id=order_id,
                        record_key=key,
                        resolved_at=now,
                    )
                )
            else:
                row.deterministic_contracts = int(qty)
                row.sent_contracts = int(sent)
                row.strike = float(price)
                row.reason = reason
                if order_id is not None:
                    row.order_id = order_id
    except Exception:
        log.warning("LES action not recorded (%s %s %s)", kind, side, symbol, exc_info=True)


# The limits behind switches (risk-envelope Tasks 24-25) that are off: gate reason -> the
# ``sizing_actions`` kind its would-be refusal is recorded under.
LIMIT_RECORD_KINDS: dict[str, str] = {
    "tech_linked_cap": "tech_cap_record",
    "stacking_block": "stacking_record",
    "stacking_halve": "stacking_record",
    "stacking_underwater_block": "stacking_record",
    "stacking_underwater_halve": "stacking_record",
}


def _record_limit_verdict(
    cand: TradeCandidate, verdict: Any, where: str, session: Session | None
) -> int:
    """One ``sizing_actions`` row per kind for a verdict's ``limits_would`` (the tech-linked cap and
    the stacking rule while their switch is off). Returns the rows written."""
    written = 0
    done: set[str] = set()
    for reason in list(getattr(verdict, "limits_would", []) or []):
        kind = LIMIT_RECORD_KINDS.get(reason)
        if kind is None or kind in done:
            continue
        done.add(kind)
        record_action(
            cand=cand,
            kind=kind,
            deterministic=cand.contracts,
            sent=0,
            reason=f"{where}: {reason} would refuse this card (switch off)",
            key=f"{cand.candidate_id}:{where}",
            session=session,
        )
        written += 1
    return written


def record_envelope_verdicts(
    candidates: list[TradeCandidate],
    verdicts: list[Any],
    *,
    where: str,
    session: Session | None = None,
) -> int:
    """Write each verdict's record-mode envelope reasons (``RiskVerdict.envelope_would``,
    risk-envelope Task 19, P1) as a ``sizing_actions`` row of kind ``envelope_record`` (and, Task 25, its
    ``limits_would`` as ``tech_cap_record`` / ``stacking_record`` rows) keyed
    ``<candidate id>:<where>`` (``scan``, ``ticker_scan`` or ``send``): one row per card, place
    and ET day. ``sent_contracts`` is the count ``on`` would have sent (0) and the reason names
    what else refused the card. Returns the rows written. Never raises."""
    by_id = {c.candidate_id: c for c in candidates}
    written = 0
    for v in verdicts:
        cand = by_id.get(getattr(v, "candidate_id", ""))
        if cand is not None:
            written += _record_limit_verdict(cand, v, where, session)
        would = list(getattr(v, "envelope_would", []) or [])
        if not would or cand is None:
            continue
        other = [r for r in getattr(v, "reasons", []) if r not in would]
        also = f"; also refused: {', '.join(other)}" if other else ""
        record_action(
            cand=cand,
            kind="envelope_record",
            deterministic=cand.contracts,
            sent=0,
            reason=f"{where}: the envelope would refuse ({', '.join(would)}){also}",
            key=f"{cand.candidate_id}:{where}",
            session=session,
        )
        written += 1
    return written


def link_order(candidate_id: str, order_id: int, *, session: Session | None = None) -> None:
    """Attach *order_id* to the not-yet-linked action rows of *candidate_id*. Never raises."""
    try:

        def write(s: Session) -> None:
            for row in (
                s.query(SizingActionRow)
                .filter(
                    SizingActionRow.candidate_id == candidate_id,
                    SizingActionRow.order_id.is_(None),
                    SizingActionRow.record_key == candidate_id,
                )
                .all()
            ):
                row.order_id = order_id

        if session is not None:
            with session.begin_nested():
                write(session)
        else:
            with session_scope() as s:
                write(s)
    except Exception:
        log.warning("sizing actions not linked to order %s", order_id, exc_info=True)


def _describe(cand: TradeCandidate) -> str:
    note = cand.sizing
    if note is None:
        return ""
    if note.ceiling_kind == "leveraged_ceiling" and note.leverage is not None:
        return f"leveraged ETF {note.leverage}x, {note.leverage_tier or 'calm'} tier"
    return f"{note.regime_index} {note.regime.value}"


def _verdict_parts(verdict: Any) -> tuple[bool, list[str]]:
    """``(passed, reasons)`` from a RiskVerdict (or anything shaped like one)."""
    passed = getattr(getattr(verdict, "verdict", None), "value", None) == "pass"
    return passed, list(getattr(verdict, "reasons", []) or [])


def record_scan_actions(
    *,
    top: list[TradeCandidate],
    scored: list[TradeCandidate],
    verdicts: dict[str, Any],
    picture_version: str | None = None,
    generator_rejects: list[tuple[TradeCandidate, list[str]]] | None = None,
) -> None:
    """Record what the regime did in one scan: trims and floor lots on the surfaced CSPs, and
    the names it stopped outright.

    * a surfaced candidate cut below its capital-fitted size is recorded under its ceiling kind
      (``regime_ceiling`` / ``leveraged_ceiling``), or ``regime_budget`` when only the scaled
      budget cut it; a floor lot is recorded as ``regime_floor_lot``;
    * a name none of whose strikes passed, whose best-ranked candidate was rejected only for
      regime reasons, is recorded once as a never-sent row (``sent_contracts`` 0);
    * a name the scale-in ladder stopped (*generator_rejects*: contracts the sizer refused,
      best-ranked first, whose only reasons are ``loss_exit_cooldown`` /
      ``scale_in_zone_not_reached``) is recorded once per name, kind and ET day, as
      ``loss_exit_cooldown`` or ``scale_in_zone``.

    *scored* is expected best-ranked first (the scan passes it sorted by blended score). Never
    raises.
    """
    try:
        day = today_et().isoformat()
        for cand in top:
            if cand.strategy != Strategy.CASH_SECURED_PUT or cand.sizing is None:
                continue
            note = cand.sizing
            if note.floor_lot:
                record_action(
                    cand=cand,
                    kind="regime_floor_lot",
                    deterministic=cand.contracts,
                    sent=cand.contracts,
                    reason=f"guaranteed floor lot under {_describe(cand)}",
                    picture_version=picture_version,
                )
            # A premium-trial or lane lot is small by its own rule, not because the regime trimmed it.
            if (
                note.pre_regime_contracts > cand.contracts
                and not cand.premium_trial
                and cand.vrp_lane is None
            ):
                record_action(
                    cand=cand,
                    kind=note.ceiling_kind or "regime_budget",
                    deterministic=note.pre_regime_contracts,
                    sent=cand.contracts,
                    reason=(
                        f"{_describe(cand)}: {note.pre_regime_contracts} -> {cand.contracts} "
                        f"(per-trade ceiling {note.per_trade_cap})"
                    ),
                    picture_version=picture_version,
                )

        by_name: dict[str, list[TradeCandidate]] = {}
        for cand in scored:
            if cand.strategy == Strategy.CASH_SECURED_PUT:
                by_name.setdefault(cand.underlying, []).append(cand)
        for underlying, cands in by_name.items():
            parts = {c.candidate_id: _verdict_parts(verdicts.get(c.candidate_id)) for c in cands}
            if any(passed for passed, _ in parts.values()):
                continue
            for cand in cands:  # best-ranked first
                reasons = parts[cand.candidate_id][1]
                if reasons and all(r in REGIME_REASONS for r in reasons):
                    kind = reasons[0]
                    pre = cand.sizing.pre_regime_contracts if cand.sizing else cand.contracts
                    record_action(
                        cand=cand,
                        kind=kind,
                        deterministic=pre,
                        sent=0,
                        reason=f"rejected by the market regime ({', '.join(reasons)})",
                        picture_version=picture_version,
                        key=f"csp:{underlying}:{kind}:{day}",
                    )
                    break

        ladder_done: set[str] = set()
        for cand, reasons in generator_rejects or []:
            if cand.strategy != Strategy.CASH_SECURED_PUT or cand.underlying in ladder_done:
                continue
            if not reasons or not all(r in LADDER_KINDS for r in reasons):
                continue  # something else also stopped it: not the ladder's doing alone
            ladder_done.add(cand.underlying)
            kind = LADDER_KINDS[
                "loss_exit_cooldown" if "loss_exit_cooldown" in reasons else reasons[0]
            ]
            record_action(
                cand=cand,
                kind=kind,
                deterministic=cand.contracts,
                sent=0,
                reason=f"stopped by the scale-in ladder ({', '.join(reasons)})",
                picture_version=picture_version,
                key=f"csp:{cand.underlying}:{kind}:{day}",
            )
    except Exception:
        log.warning("scan sizing actions not recorded", exc_info=True)


# The covered-call breakout rule's gate reasons (engine/regime_limits.cc_timing_reasons).
CC_TIMING_REASONS: tuple[str, ...] = ("cc_breakout_strike_floor", "cc_breakout_delta")


def record_cc_timing(*, generator_rejects: list[tuple[TradeCandidate, list[str]]]) -> None:
    """Record the covered calls the breakout rule held back in one scan (spec section 17).

    Per underlying, the highest-premium covered call rejected **only** for
    ``cc_breakout_*`` reasons (it would otherwise have been a valid call; a reject that also
    failed ROC or the delta band is not the rule's doing) becomes one ``cc_breakout_floor`` row,
    keyed ``cctiming:<SYM>:<ET day>`` so a different near strike rejected on each 15-minute scan
    still counts once and the day's first contract is the counterfactual. When a farther call
    on the name is sold that day, Task 15's `summarize` reports the row as "pushed out"
    (ruling 45). The sizer rejects these before the gate, so they arrive as *generator_rejects*.
    Never raises.
    """
    try:
        day = today_et().isoformat()
        best: dict[str, tuple[TradeCandidate, list[str]]] = {}
        for cand, reasons in generator_rejects:
            if cand.strategy != Strategy.COVERED_CALL or cand.roll_from is not None:
                continue
            if not reasons or not all(r in CC_TIMING_REASONS for r in reasons):
                continue
            held = best.get(cand.underlying)
            if held is None or cand.premium > held[0].premium:
                best[cand.underlying] = (cand, reasons)
        for underlying, (cand, reasons) in best.items():
            floor = cand.cc_breakout.floor_strike if cand.cc_breakout is not None else None
            under = f"; floor ${floor:,.2f}" if floor is not None else ""
            record_action(
                cand=cand,
                kind="cc_breakout_floor",
                deterministic=cand.contracts,
                sent=0,
                reason=f"held back by the covered-call breakout rule ({', '.join(reasons)}{under})",
                key=f"cctiming:{underlying}:{day}",
            )
    except Exception:
        log.warning("covered-call timing actions not recorded", exc_info=True)


# R8 (week review 2026-12-22): the open-IV flag's shipped terms. The `iv:` keys of risk_limits.yaml
# are untyped, so an absent or unreadable one reads these values here.
_OPEN_IV_RATIO = 1.10
_OPEN_IV_VS_CLOSE = 1.15
_OPEN_IV_UNTIL = time(10, 0)
_ET = ZoneInfo("America/New_York")


def _iv_cfg_number(raw: Any, default: float) -> float:
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return default
    return v if v > 0 else default


def _iv_cfg_time(raw: Any, default: time) -> time:
    try:
        h, m = str(raw).split(":")
        return time(int(h), int(m))
    except (TypeError, ValueError):
        return default


def record_open_iv_flags(scored: Sequence[TradeCandidate], *, now: datetime) -> int:
    """Record the opening puts whose IV runs ahead of its own contract or of the prior close (R8).

    For each opening cash-secured put in *scored* made before ``iv.open_iv_flag_until_et`` (10:00
    ET) on *now*'s day, whose ATM IV (``current_iv``, in percent) is at least
    ``iv.open_iv_flag_ratio`` (1.10) times the IBKR IV of its own contract (``quote_iv``, only
    when ``greeks_source == "ibkr"``), or at least ``iv.open_iv_flag_vs_close`` (1.15) times the
    prior close's stored IV (`prior_iv`), write one ``sizing_actions`` row of kind
    ``open_iv_flag`` keyed ``csp:<SYM>:open_iv_flag:<ET day>``: one row per name per day.

    **Record only.** ``deterministic`` and ``sent`` are both the card's contracts (a flag is not an
    action: the counterfactual withholds nothing for it), the card is not touched and no verdict
    reads the row. The key is per name, never the candidate id, so `link_order` cannot join the
    row to an order. There is no `enforce` key: refusing on this needs a later ruling. Returns the
    names recorded; never raises.
    """
    try:
        iv_cfg = get_config().risk.get("iv") or {}
        ratio = _iv_cfg_number(iv_cfg.get("open_iv_flag_ratio"), _OPEN_IV_RATIO)
        vs_close = _iv_cfg_number(iv_cfg.get("open_iv_flag_vs_close"), _OPEN_IV_VS_CLOSE)
        until = _iv_cfg_time(iv_cfg.get("open_iv_flag_until_et"), _OPEN_IV_UNTIL)
        now_et = now.astimezone(_ET) if now.tzinfo is not None else now.replace(tzinfo=_ET)
        if now_et.time() >= until:
            return 0
        day = today_et().isoformat()
        closes: dict[str, float | None] = {}
        written: set[str] = set()
        for cand in scored:
            if cand.strategy != Strategy.CASH_SECURED_PUT or cand.underlying in written:
                continue
            atm = cand.current_iv  # percent
            if atm is None or atm <= 0:
                continue
            atm_frac = atm / 100.0
            why: str | None = None
            own = cand.quote_iv
            if cand.greeks_source == "ibkr" and own is not None and own > 0:
                r = atm_frac / own
                if r >= ratio - 1e-9:
                    why = (
                        f"ATM IV {atm:.1f}% is {r:.2f}x the contract's own IBKR IV "
                        f"{own * 100:.1f}% (flag at {ratio:.2f}x)"
                    )
            if why is None:
                if cand.underlying not in closes:
                    closes[cand.underlying] = prior_iv(cand.underlying, now_et.date())
                prev = closes[cand.underlying]
                if prev is not None:
                    r2 = atm_frac / prev
                    if r2 >= vs_close - 1e-9:
                        why = (
                            f"ATM IV {atm:.1f}% is {r2:.2f}x the prior close's IV "
                            f"{prev * 100:.1f}% (flag at {vs_close:.2f}x)"
                        )
            if why is None:
                continue
            record_action(
                cand=cand,
                kind="open_iv_flag",
                deterministic=cand.contracts,
                sent=cand.contracts,
                reason=f"{why}; card made before {until:%H:%M} ET, record only",
                key=f"csp:{cand.underlying}:open_iv_flag:{day}",
            )
            written.add(cand.underlying)
        return len(written)
    except Exception:
        log.warning("open-IV flags not recorded", exc_info=True)
        return 0


def record_lane_actions(
    *,
    scored: Sequence[TradeCandidate],
    verdicts: Mapping[str, Any],
    generator_rejects: Sequence[tuple[TradeCandidate, list[str]]],
    net_liq: float | None = None,
) -> int:
    """Shadow the robust-RV lane in ``record`` mode: the lots it would have opened (R-10, W-16).

    Only while ``vrp_lane.effective_mode(today)`` reads ``record``. A candidate counts when it
    carries the lane's note, its **final** reasons are non-empty and all lane-waivable (the engine's
    verdict reasons for a card the generator passed, the generator's own reasons for one it refused:
    *generator_rejects*), and ``vrp_lane.qualifies`` accepts it (regime from its own sizing note,
    leverage from the universe, *net_liq* the account's net liquidation the scan gated with; an
    unknown *net_liq* qualifies nothing). A lot the premium trial takes carries no lane note, so it is
    never shadowed.

    What the shadow does and does not model (review M-4, 2026-12-23): it records the lots ``on``
    would have *considered* (the generator's tag, the lane's own ``qualifies`` and the day's
    ``max_new_per_day``), **not a promise** that ``on`` would have sent them. It does not apply
    ``max_per_name_open`` across days, ``max_open_collateral_pct``, or, for a generator reject, any
    gate only the Rules Engine runs (sector caps, budgets, the envelope).

    One ``sizing_actions`` row of kind ``vrp_lane_record`` per name per ET day, keyed
    ``csp:<SYM>:vrp_lane_record:<ET day>``, ``deterministic`` the lane's contracts and ``sent`` 0 (it
    sent nothing); at most ``max_new_per_day`` names a day, counting the rows already written, so the
    shadow mirrors what ``on`` would have sent. The key is per name, never the candidate id, so
    `link_order` cannot attach it to an order. Changes no verdict, size or price. Returns the rows
    written; never raises.
    """
    try:
        from src.engine import vrp_lane

        today = today_et()
        if vrp_lane.effective_mode(today) != "record":
            return 0
        cfg = vrp_lane.settings()
        if cfg is None:
            return 0
        leveraged = set(get_config().universe.get("leveraged_etfs", []))
        day = today.isoformat()
        with session_scope() as s:
            done = {
                str(name).upper()
                for (name,) in s.query(SizingActionRow.underlying).filter_by(
                    kind="vrp_lane_record", action_day=today
                )
            }
        pool: list[tuple[TradeCandidate, list[str]]] = []
        for cand in scored:
            parts = verdicts.get(cand.candidate_id)
            if parts is not None:
                pool.append((cand, _verdict_parts(parts)[1]))
        pool.extend((cand, list(reasons)) for cand, reasons in generator_rejects)
        written = 0
        for cand, reasons in pool:
            name = cand.underlying.upper()
            if len(done) >= cfg.max_new_per_day:
                break
            if cand.vrp_lane is None or name in done:
                continue
            if not reasons or not set(reasons) <= vrp_lane.waivable(name, cfg):
                continue
            note = cand.sizing
            leverage = max(
                (note.leverage or 1) if note is not None else 1, 2 if name in leveraged else 1
            )
            why = vrp_lane.qualifies(
                cand,
                leverage=leverage,
                regime=str(note.regime) if note is not None else None,
                net_liq=net_liq,
                cfg=cfg,
            )
            if why is not None:
                continue
            record_action(
                cand=cand,
                kind="vrp_lane_record",
                deterministic=cand.contracts,
                sent=0,
                reason=(
                    f"the robust-RV lane would have opened {cand.contracts} lot "
                    f"(credit {cand.premium:.2f} vs lane floor {cand.vrp_lane.min_credit:.2f}; "
                    f"stopped only by {', '.join(reasons)}); record only"
                ),
                key=f"csp:{cand.underlying}:vrp_lane_record:{day}",
            )
            done.add(name)
            written += 1
        return written
    except Exception:
        log.warning("robust-RV lane record not written", exc_info=True)
        return 0
