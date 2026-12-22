"""Why the day did or did not open cash-secured puts (read only).

Built after the close from what the day's scans and orders recorded. It decides nothing: the
Rules Engine's verdicts are the record, this only counts them by name and says when a recent
outsized market day leaves the windows the premium test looks back over.
"""

from __future__ import annotations

import json
import logging
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.common.market_hours import next_session
from src.common.schemas import PositionSnapshot
from src.common.universe import effective_universe
from src.engine import premium_trial
from src.storage.db import session_scope
from src.storage.models import (
    FillRow,
    OrderRow,
    PriceHistoryRow,
    RiskVerdictRow,
    SizingActionRow,
)
from src.storage.premium_trial import trial_book

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")

# A contract carrying one of these was never a candidate: no strike in range, or nobody trading it.
_NOT_TRADEABLE = ("delta_", "dte_out_of_range", "illiquid", "no_two_sided_market")
# Reasons that only say another contract or the trial's or the lane's room came first.
_BOOKKEEPING = {"dedupe_pre_gate", "premium_trial_limit", "vrp_lane_limit"}
_PREMIUM = {"premium_below_fair_value", "iv_rv_below_minimum"}
# "Pays too little" in either measure: said to the operator as one thing.
_PAYS_TOO_LITTLE = _PREMIUM | {"roc_below_minimum", "yield_below_minimum"}
_LOWER_PRICE = ("scale_in", "loss_exit", "bottoming")

# Names are put under the first of these any of their closest contracts falls in.
CATEGORIES = (
    "passed",
    "low_score",
    "premium",
    "lower_price",
    "earnings",
    "market_state",
    "account_limit",
    "no_contract",
)

_MARKET = ("QQQ", "SPY")  # the first with stored prices stands for the market
_SHORT, _LONG = 20, 30  # the premium tests' look-back windows, in sessions
_OUTSIZED = 3.0  # an outsized day: this many times the typical daily move


@dataclass(frozen=True)
class EaseHint:
    symbol: str
    move_day: date
    move_pct: float
    short_clears: date
    long_clears: date


@dataclass(frozen=True)
class TrialStatus:
    starts: date | None  # set while it has not begun
    used_today: int
    per_day: int
    open_usd: float
    limit_usd: float


@dataclass(frozen=True)
class PutDay:
    day: date
    opened: list[str]
    checked: int
    blocked: dict[str, list[str]]
    not_checked: list[str]
    claude_stopped: list[str]
    ease: EaseHint | None
    trial: TrialStatus | None
    thesis: str | None
    unopened: list[str]  # passed every check yet nothing opened (and Claude did not stop it)


def build_put_day(
    day: date,
    *,
    positions: list[PositionSnapshot],
    net_liq: float,
    thesis: str | None,
) -> PutDay:
    """The put day of ET *day*. *thesis* is the Mastermind's text for the day, if any."""
    start, end = _utc_bounds(day)
    with session_scope() as session:
        verdicts = [
            (row.symbol, row.verdict, row.reasons)
            for row in session.execute(
                select(RiskVerdictRow).where(
                    RiskVerdictRow.strategy == "cash_secured_put",
                    RiskVerdictRow.created_at >= start,
                    RiskVerdictRow.created_at < end,
                )
            ).scalars()
        ]
        opened = _opened(session, start, end)
        stopped = sorted(
            {
                row.underlying
                for row in session.execute(
                    select(SizingActionRow).where(
                        SizingActionRow.created_at >= start,
                        SizingActionRow.created_at < end,
                        SizingActionRow.kind == "claude_cut",
                        SizingActionRow.sent_contracts == 0,
                    )
                ).scalars()
            }
        )
    by_name = _closest(verdicts)
    blocked: dict[str, list[str]] = {}
    for symbol in sorted(by_name):
        blocked.setdefault(by_name[symbol], []).append(symbol)
    traded = {symbol for symbol, _ in opened}
    unopened = [s for s in blocked.pop("passed", []) if s not in traded and s not in stopped]
    wanted = effective_universe().get("would_own", [])
    return PutDay(
        day=day,
        opened=[label for _, label in opened],
        unopened=unopened,
        checked=len(by_name),
        blocked={k: blocked[k] for k in CATEGORIES if k in blocked},
        not_checked=sorted(s for s in wanted if s not in by_name) if by_name else [],
        claude_stopped=stopped,
        ease=_ease(day),
        trial=_trial(day, positions, net_liq),
        thesis=thesis,
    )


def _utc_bounds(day: date) -> tuple[datetime, datetime]:
    """The naive-UTC span of ET calendar *day*, as stored timestamps are compared."""
    start = datetime.combine(day, time.min, tzinfo=_ET)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=_ET)
    return (
        start.astimezone(UTC).replace(tzinfo=None),
        end.astimezone(UTC).replace(tzinfo=None),
    )


def _closest(verdicts: Sequence[tuple[str | None, str, Any]]) -> dict[str, str]:
    """Each name looked at -> the category of the contract that came closest to trading."""
    best: dict[str, int] = {}
    for symbol, verdict, raw in verdicts:
        if not symbol:
            continue
        reasons = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        rank = CATEGORIES.index(_category(verdict, reasons))
        best[symbol] = min(rank, best.get(symbol, len(CATEGORIES)))
    return {symbol: CATEGORIES[rank] for symbol, rank in best.items()}


def _category(verdict: str, reasons: list[str]) -> str:
    # ``*_not_surfaced``: it passed every gate and only ranked below the scan's cut.
    if verdict == "pass" or (reasons and all(r.endswith("_not_surfaced") for r in reasons)):
        return "passed"
    if any(r.startswith(_NOT_TRADEABLE) for r in reasons):
        return "no_contract"
    real = [r for r in reasons if r not in _BOOKKEEPING]
    if not real:
        return "premium" if _PREMIUM & set(reasons) else "account_limit"
    if set(real) <= _PAYS_TOO_LITTLE:
        return "premium"
    if any(r == "earnings_blackout" for r in real):
        return "earnings"
    if any(r.startswith(_LOWER_PRICE) for r in real):
        return "lower_price"
    if real == ["score_below_minimum"]:
        return "low_score"
    if any(r.startswith(("regime", "leveraged", "sleeve")) for r in real):
        return "market_state"
    return "account_limit"


def _opened(session: object, start: datetime, end: datetime) -> list[tuple[str, str]]:
    """The puts sold to open in the span: (underlying, as the operator would write it)."""
    fills = session.execute(  # type: ignore[attr-defined]
        select(FillRow.order_id, FillRow.filled_qty).where(
            FillRow.filled_at >= start, FillRow.filled_at < end, FillRow.action == "SELL"
        )
    ).all()
    qty: dict[int, float] = {}
    for order_id, filled in fills:
        qty[order_id] = qty.get(order_id, 0.0) + filled
    out: list[tuple[str, str]] = []
    for order_id, filled in sorted(qty.items()):
        order = session.get(OrderRow, order_id)  # type: ignore[attr-defined]
        snap = (order.snapshot or {}) if order is not None else {}
        if snap.get("strategy") != "cash_secured_put" or order.close_reason is not None:
            continue
        mark = " (premium trial)" if snap.get("premium_trial") else ""
        label = f"{snap['underlying']} {float(snap['strike']):g}P ×{filled:g}{mark}"
        out.append((str(snap["underlying"]), label))
    return out


def _ease(day: date) -> EaseHint | None:
    """When the market's biggest recent day stops counting; None too when the prices are bad."""
    try:
        return _ease_hint(day)
    except Exception:
        log.warning("put day: no easing date — the market's prices are unusable", exc_info=True)
        return None


def _ease_hint(day: date) -> EaseHint | None:
    """When the market's biggest recent day stops counting, if it was an outsized one."""
    for symbol in _MARKET:
        with session_scope() as session:
            rows = session.execute(
                select(PriceHistoryRow.obs_date, PriceHistoryRow.close)
                .where(PriceHistoryRow.symbol == symbol, PriceHistoryRow.obs_date <= day)
                .order_by(PriceHistoryRow.obs_date.desc())
                .limit(260)
            ).all()
        if len(rows) <= _LONG:
            continue
        rows = rows[::-1]
        moves = [(rows[i][0], rows[i][1] / rows[i - 1][1] - 1.0) for i in range(1, len(rows))]
        typical = statistics.median(abs(m) for _, m in moves)
        move_day, move = max(moves[-_LONG:], key=lambda m: abs(m[1]))
        if abs(move) < _OUTSIZED * typical:
            return None
        sessions = [move_day]
        while len(sessions) <= _LONG:
            sessions.append(next_session(sessions[-1]))
        return EaseHint(symbol, move_day, move * 100.0, sessions[_SHORT], sessions[_LONG])
    return None


def _trial(day: date, positions: list[PositionSnapshot], net_liq: float) -> TrialStatus | None:
    cfg = premium_trial.settings()
    if cfg is None:
        return None
    book = trial_book(positions, day)
    if book is None:
        return None
    return TrialStatus(
        starts=cfg.start_date if cfg.start_date is not None and cfg.start_date > day else None,
        used_today=book.used_today,
        per_day=cfg.max_new_per_day,
        open_usd=book.open_usd,
        limit_usd=net_liq * cfg.max_open_collateral_pct / 100.0,
    )
