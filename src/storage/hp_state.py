"""Claude's paper put budget, HP: its state and its units (Mastermind B2 Task 20; spec §10.7, H13;
plan rulings R-G4, R-G8).

One ``system_settings`` row (``hp_state``) holds the day the operator started HP
(``python -m scripts.hp start``) and whether HP is record-only, with the reason. **An HP that was
never started, or whose row cannot be read, is record-only**: the letters are recorded and
shadow-valued, nothing is sent. HP's own breaker (``src/hedge/hp_record.py``) and
``python -m scripts.hp stop`` set it; only ``python -m scripts.hp reset`` clears it (a human reset,
hard line 4). ``reset`` keeps the start: the units keep accruing from it.

``banked_units`` is the unit arithmetic (R-G4): one unit on the start day and one more every
``accrual_days``, never more than ``bank_max`` held, less one per buy. ``unit_usd`` is one unit in
dollars: ``unit_pct_nlv0`` percent of NLV0, NLV0 being the Run 2 boundary's net liquidation unless
``hedge.hp.nlv0_usd`` is set.

Deterministic tier: imports no enrichment. Nothing here reads an LLM output.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from src.common.config import HedgeHpCfg
from src.storage.system_settings import get_setting_strict, set_setting

log = logging.getLogger(__name__)

HP_STATE_KEY = "hp_state"  # system_settings: JSON {started_on, record_only, reason, set_at}
NOT_STARTED = "not_started"


@dataclass(frozen=True, slots=True)
class HpState:
    started_on: date | None = None
    record_only: bool = True
    reason: str = NOT_STARTED
    set_at: datetime | None = None  # aware UTC


def _now() -> datetime:
    return datetime.now(UTC)


def _dump(state: HpState) -> str:
    return json.dumps(
        {
            "started_on": state.started_on.isoformat() if state.started_on else None,
            "record_only": state.record_only,
            "reason": state.reason,
            "set_at": state.set_at.isoformat() if state.set_at else None,
        }
    )


def get() -> HpState:
    """HP's state. Unstored, unreadable or malformed: never started, so record-only."""
    try:
        raw = get_setting_strict(HP_STATE_KEY)
        if not raw:
            return HpState()
        data = json.loads(raw)
        started = date.fromisoformat(str(data["started_on"])) if data.get("started_on") else None
        at = datetime.fromisoformat(str(data["set_at"])) if data.get("set_at") else None
        if at is not None and at.tzinfo is None:
            at = at.replace(tzinfo=UTC)
        record_only = bool(data.get("record_only", True))
        reason = str(data.get("reason") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("hp_state: the stored state is unreadable; HP reads as never started")
        return HpState()
    except Exception:
        log.warning("hp_state: the state could not be read; HP reads as never started")
        return HpState()
    if started is None:
        return HpState()
    return HpState(started, record_only, reason, at)


def _save(state: HpState) -> HpState:
    set_setting(HP_STATE_KEY, _dump(state))
    return get()


def start(today: date) -> HpState:
    """Start HP on *today*: the start is fixed once (an HP already started is returned unchanged),
    and a started HP is not record-only."""
    current = get()
    if current.started_on is not None:
        return current
    return _save(HpState(today, False, "", _now()))


def set_record_only(reason: str) -> HpState:
    """HP to record-only with *reason*, keeping the start. An unstarted HP stays as it is."""
    current = get()
    if current.started_on is None:
        return current
    return _save(HpState(current.started_on, True, reason or "record_only", _now()))


def reset() -> HpState:
    """Clear record-only (a human reset), keeping the start. An unstarted HP stays record-only."""
    current = get()
    if current.started_on is None:
        return current
    return _save(HpState(current.started_on, False, "", _now()))


def banked_units(
    started_on: date,
    today: date,
    buys: Iterable[date],
    *,
    accrual_days: int = 30,
    bank_max: int = 3,
) -> int:
    """Units banked on *today*: one on *started_on* and one more every *accrual_days* after it,
    never more than *bank_max* held (an accrual that would pass the cap is lost: the point is
    *when*, not a schedule in disguise), less one per buy on or before *today* (a buy spends the
    oldest unit). Buys before *started_on* are ignored. Never negative."""
    if today < started_on:
        return 0
    spent = sorted(d for d in buys if started_on <= d <= today)
    units, accrual, i = 0, started_on, 0
    while accrual <= today:
        # buys strictly before this accrual come off first
        while i < len(spent) and spent[i] < accrual:
            units, i = max(0, units - 1), i + 1
        units = min(bank_max, units + 1)
        accrual += timedelta(days=accrual_days)
    while i < len(spent):
        units, i = max(0, units - 1), i + 1
    return units


def unit_usd(cfg: HedgeHpCfg, boundary_nlv: float | None) -> float:
    """One unit in dollars: ``unit_pct_nlv0`` percent of NLV0 (``cfg.nlv0_usd`` when set, else the
    Run 2 boundary's net liquidation *boundary_nlv*); 0.0 when neither is known."""
    nlv0 = cfg.nlv0_usd if cfg.nlv0_usd is not None else boundary_nlv
    if nlv0 is None or not nlv0 > 0:
        return 0.0
    return float(nlv0) * cfg.unit_pct_nlv0 / 100.0
