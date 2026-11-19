"""P5 (b): the drawdown escalation's state (Mastermind spec §6A P5, ruling R8; Run 2 foundations
Task 19, R-D5).

The breakers stop openings; they cannot stop an assignment, and no rule sells. At a flows-adjusted
drawdown of ``envelope.escalation_pct`` (15%) on the slow window the account **escalates**: the Rules
Engine refuses a new cash-secured put unless the measured room shows S10_gross at or under L(t), every
pending repair proposal is posted daily as a must-answer card, and a "hold" answer needs a typed
reason (``/hold <id> <reason>``). It is not latched: it is active while the drawdown is at or above
the threshold and clears below it.

One ``system_settings`` row, ``escalation_state``, JSON ``{"active", "since", "drawdown_pct", "high",
"nlv"}``. **Paper only**: in live every path reads off (P5 (c), the automatic de-risk, is the live
precondition and out of scope). An unreadable row reads **active**, fail closed, as the slow breaker's
does. ``net_flows_since`` is what the drawdown nets out: deposits and withdrawals since the high's day.

Deterministic tier (on ``tests/test_regime_fence.py``'s list): reads and writes ``system_settings`` and
reads the ledger's cash events; imports nothing from enrichment. Nothing here sends an order.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select

from src.common.config import get_config
from src.storage.db import session_scope
from src.storage.models import BrokerCashEventRow, FxRateRow
from src.storage.system_settings import get_setting_strict, set_setting

log = logging.getLogger(__name__)

KEY = "escalation_state"


def state() -> dict[str, Any] | None:
    """The stored state, or None when never set. Raises when the row cannot be read or parsed (a
    caller that must fail closed catches it)."""
    raw = get_setting_strict(KEY)
    if not raw:
        return None
    data = json.loads(raw)
    return data if isinstance(data, dict) else {"active": bool(data)}


def is_active() -> bool:
    """Whether the escalation is active. False in live (paper only); an unreadable or unparseable row
    reads **active** (fail closed)."""
    try:
        if get_config().is_live:
            return False
    except Exception:
        log.warning(
            "escalation: config unreadable, reading the escalation as active", exc_info=True
        )
        return True
    try:
        record = state()
    except Exception:
        log.warning("escalation state unreadable: reading it as active", exc_info=True)
        return True
    return bool(record and record.get("active"))


def set_active(active: bool, *, drawdown_pct: float, high: float, nlv: float) -> bool:
    """Store the measurement. True when this call changed the active flag (the caller notifies
    exactly then), False when the state was already as given. An unreadable row is treated as
    inactive here, so a measurement repairs it."""
    try:
        before = state()
    except Exception:
        before = None
    was = bool(before and before.get("active"))
    since = (before or {}).get("since") if active and was else None
    record = {
        "active": active,
        "since": since or (datetime.now(UTC).isoformat() if active else None),
        "drawdown_pct": round(drawdown_pct, 2),
        "high": round(high, 2),
        "nlv": round(nlv, 2),
    }
    set_setting(KEY, json.dumps(record))
    return active != was


def _rate_on_or_before(rates: list[tuple[date, float]], day: date) -> float | None:
    best: float | None = None
    for d, r in rates:
        if d <= day:
            best = r
    return best


def net_flows_since(day: date) -> float:
    """Deposits less withdrawals, in USD, dated on or after ET *day* (the ledger's ``deposit`` and
    ``withdrawal`` cash events; interest and dividends are return, not flow). A non-USD event is
    converted at the ``fx_rates`` row on or before its date, and left out (logged) with none."""
    with session_scope() as s:
        events = s.execute(
            select(
                BrokerCashEventRow.event_type,
                BrokerCashEventRow.event_date,
                BrokerCashEventRow.currency,
                BrokerCashEventRow.amount,
            ).where(
                BrokerCashEventRow.event_type.in_(("deposit", "withdrawal")),
                BrokerCashEventRow.event_date >= day,
            )
        ).all()
        fx = s.execute(
            select(FxRateRow.currency, FxRateRow.rate_date, FxRateRow.usd_rate).order_by(
                FxRateRow.rate_date
            )
        ).all()
    rates: dict[str, list[tuple[date, float]]] = {}
    for ccy, rate_date, usd_rate in fx:
        rates.setdefault(ccy, []).append((rate_date, float(usd_rate)))
    total = 0.0
    for kind, event_date, ccy, amount in events:
        usd = abs(float(amount)) if kind == "deposit" else -abs(float(amount))
        if ccy != "USD":
            rate = _rate_on_or_before(rates.get(ccy, []), event_date)
            if rate is None:
                log.warning(
                    "escalation: %s %s on %s has no FX rate, left out", ccy, kind, event_date
                )
                continue
            usd *= rate
        total += usd
    return total
