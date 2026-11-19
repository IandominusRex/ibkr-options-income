"""The risk envelope's data-gated switches (risk-envelope plan, Task 1).

Each switch is one ``system_settings`` row, ``envelope_switch:<name>``, holding JSON
``{value, source, report, set_at}``. A behaviour the plan builds now but that must wait on data
(the envelope's enforcement, the slow breaker, the hedge instrument ...) reads its switch here.

* **Defaults.** A missing, unparseable or out-of-set stored value reads the switch's default. In
  live every switch reads its default regardless of what is stored (``Config.is_live``), except
  ``spxw_ready``, which only records the E3 verdict and gates nothing by itself.
* **Who sets one.** ``set_switch`` (the ``scripts.envelope`` CLI, ``source="cli"``) or a PASSed
  result file (``apply_reports``, ``source="report:<id>"``). A report never overwrites a value the
  CLI set (ruling P11), and a FAIL never turns anything off: only the CLI does.
* **The P7 gate (hard line 12).** A risk-adding value (``GATED_SWITCH_VALUES``: ``leveraged_entry``,
  ``leveraged_sleeve``, ``spreads_paper`` and ``index_1x`` set ``on``) is refused by ``set_switch``,
  and so by ``apply_reports``, while ``stabilisation.gate_open()`` reads shut.

Deterministic tier: reads and writes ``system_settings`` only; imports nothing from enrichment.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.common.config import ROOT, get_config
from src.common.schemas import EnvelopeReportResult
from src.storage.system_settings import get_setting, set_setting

log = logging.getLogger(__name__)

KEY_PREFIX = "envelope_switch:"
REPORTS_DIR = ROOT / "data" / "envelope_reports"

_OFF_ON = frozenset({"off", "on"})

# name -> (default, allowed values)
SWITCHES: dict[str, tuple[str, frozenset[str]]] = {
    "envelope_enforce": ("record", frozenset({"off", "record", "on"})),
    "spreads_paper": ("off", _OFF_ON),
    "spxw_ready": ("off", frozenset({"off", "spxw", "xsp", "stay"})),
    "hedge_instrument": ("none", frozenset({"none", "XND", "QQQ"})),
    "bridge": ("off", frozenset({"off", "on", "ended"})),
    "tech_cap": ("off", _OFF_ON),
    "stacking_rule": ("off", _OFF_ON),
    "index_1x": ("off", _OFF_ON),
    "leveraged_sleeve": ("off", _OFF_ON),
    "leveraged_cc_auto": ("off", _OFF_ON),
    "t20_limit": ("off", _OFF_ON),
    "slow_breaker": ("off", frozenset({"off", "8", "10", "12", "15"})),
    "cc_basis_floor": ("1.00", frozenset({"1.00", "0.95", "0.90"})),
    "hedge_monetisation": ("none", frozenset({"none", "2x"})),
    "leveraged_entry": ("record", frozenset({"off", "record", "on"})),  # L7
}

# The one switch that reads its stored value in live (it records the E3 verdict, nothing more).
LIVE_EXEMPT = frozenset({"spxw_ready"})

# Hard line 12 (Run 2 foundations Task 18, R-D4): a switch value that adds risk waits for the P7
# stabilisation gate (``src/storage/stabilisation.gate_open``). ``set_switch`` refuses it while the gate
# is shut, and ``apply_reports`` obeys the same refusal. Every other value is exempt: risk-reducing
# (the hedge switches, ``slow_breaker``, ``tech_cap``, ``stacking_rule``, ``envelope_enforce`` ...).
GATED_SWITCH_VALUES: dict[str, frozenset[str]] = {
    "leveraged_entry": frozenset({"on"}),
    "leveraged_sleeve": frozenset({"on"}),
    "spreads_paper": frozenset({"on"}),
    "index_1x": frozenset({"on"}),
}


def _key(name: str) -> str:
    return f"{KEY_PREFIX}{name}"


def _check(name: str, value: str | None = None) -> tuple[str, frozenset[str]]:
    if name not in SWITCHES:
        raise ValueError(f"unknown envelope switch {name!r}")
    default, allowed = SWITCHES[name]
    if value is not None and value not in allowed:
        raise ValueError(f"{name}: {value!r} is not one of {sorted(allowed)}")
    return default, allowed


def switch_record(name: str) -> dict[str, Any] | None:
    """The stored ``{value, source, report, set_at}`` for a switch, or None (never set, or the
    row is unreadable)."""
    raw = get_setting(_key(name), "")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        log.warning("envelope switch %s: unparseable record %r", name, raw)
        return None
    return data if isinstance(data, dict) else None


def parse_record(raw: str | None) -> dict[str, Any] | None:
    """A stored switch row's JSON as a dict, or None (empty, unparseable or not an object)."""
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def resolve_switch(name: str, record: dict[str, Any] | None, *, live: bool) -> str:
    """The pure rule behind ``get_switch`` (shared with the read-only API): the default in live
    (``spxw_ready`` excepted) and whenever *record*'s value is missing or outside the set."""
    default, allowed = _check(name)
    if live and name not in LIVE_EXEMPT:
        return default
    value = record.get("value") if record else None
    if isinstance(value, str) and value in allowed:
        return value
    return default


def get_switch(name: str) -> str:
    """The switch's value: its default in live (``spxw_ready`` excepted) and whenever the stored
    value is missing, unparseable or outside the allowed set. Raises only on an unknown name."""
    default, _allowed = _check(name)
    live = False
    if name not in LIVE_EXEMPT:
        try:
            live = get_config().is_live
        except Exception:
            log.warning("envelope switch %s: config unreadable, reading the default", name)
            return default
        if live:
            return default
    return resolve_switch(name, switch_record(name), live=live)


def enforce_mode() -> str:
    """``envelope_enforce`` as a gate must read it (risk-envelope Task 19, Review Focus 3): like
    ``get_switch``, except that a settings table that cannot be read reads ``on`` in paper, so an
    unreadable state fails closed (``get_switch`` would read the default, ``record``, and admit).
    In live it is the default, as every switch."""
    default, _allowed = _check("envelope_enforce")
    try:
        if get_config().is_live:
            return default
        from src.storage.system_settings import get_setting_strict

        raw = get_setting_strict(_key("envelope_enforce"))
    except Exception:
        log.warning("envelope_enforce unreadable: the envelope fails closed (on)", exc_info=True)
        return "on"
    record = parse_record(raw)
    if raw and record is None:
        log.warning("envelope_enforce record unparseable: the envelope fails closed (on)")
        return "on"
    return resolve_switch("envelope_enforce", record, live=False)


def set_switch(name: str, value: str, *, source: str, report: str | None = None) -> None:
    """Store a switch. Raises ``ValueError`` on an unknown name or a value outside its set, and on a
    risk-adding value (``GATED_SWITCH_VALUES``) while the P7 stabilisation gate is shut (hard line 12)."""
    _check(name, value)
    if value in GATED_SWITCH_VALUES.get(name, ()):
        from src.storage.stabilisation import gate_status

        is_open, reasons = gate_status()
        if not is_open:
            raise ValueError(
                f"the P7 stabilisation gate is shut ({', '.join(reasons)}): "
                f"{name}={value} waits for it (hard line 12)"
            )
    rec = {
        "value": value,
        "source": source,
        "report": report,
        "set_at": datetime.now(UTC).isoformat(),
    }
    set_setting(_key(name), json.dumps(rec))


def _load_report(path: Path) -> EnvelopeReportResult | None:
    try:
        return EnvelopeReportResult.model_validate_json(path.read_text())
    except Exception:
        log.warning("envelope report %s is unreadable, skipped", path.name, exc_info=True)
        return None


def apply_reports(directory: Path | None = None) -> list[str]:
    """Turn on every switch a PASSed result file names; return one notice per change.

    A file with ``passed is True`` sets ``switch`` to ``value_on_pass`` when the switch has no
    record, or its record came from a report (``source`` starts ``report:``) with a different
    value. A record set by the CLI is never overwritten (P11). A FAIL, an insufficient-data
    result, an unreadable file or an unknown switch/value changes nothing (the last two log).
    """
    directory = directory if directory is not None else REPORTS_DIR
    if not directory.is_dir():
        return []
    notices: list[str] = []
    for path in sorted(directory.glob("*.json")):
        result = _load_report(path)
        if result is None or result.passed is not True:
            continue
        try:
            default, _allowed = _check(result.switch, result.value_on_pass)
        except ValueError:
            log.warning("envelope report %s names a bad switch/value, skipped", path.name)
            continue
        rec = switch_record(result.switch)
        if rec is not None:
            source = str(rec.get("source", ""))
            if not source.startswith("report:") or rec.get("value") == result.value_on_pass:
                continue
        try:
            set_switch(
                result.switch,
                result.value_on_pass,
                source=f"report:{result.id}",
                report=result.id,
            )
        except ValueError as exc:  # the P7 gate is shut: the PASS stands, nothing changes
            notices.append(
                f"{result.id} PASS: {result.switch} -> {result.value_on_pass} not applied: {exc}"
            )
            continue
        if result.switch == "spxw_ready":
            # E3 only notifies: this records the verdict and gates nothing (Task 17, ruling E3).
            notices.append(
                f"{result.id} PASS: {result.switch} -> {result.value_on_pass}. Run Task 39 of "
                f"the risk-envelope plan at a flat-book cutover. Nothing else changes. Reverse: "
                f"python -m scripts.envelope switch {result.switch} {default}"
            )
            continue
        # E14 writes passed=True with 15 when no threshold qualified: say so, a fallback is not a
        # measured pass. What the switch does in live is its default (every switch reads it there).
        verdict = (
            "PASS (fallback: no threshold qualified)"
            if str(result.metrics.get("fell_back_to_15")) == "yes"
            else "PASS"
        )
        live_note = (
            "paper; record-only in live"
            if default == "record"
            else "paper only; off in live"
            if default in ("off", "none")
            else f"paper only; {default} in live"
        )
        notices.append(
            f"{result.id} {verdict}: {result.switch} -> {result.value_on_pass} "
            f"({live_note}). Reverse: "
            f"python -m scripts.envelope switch {result.switch} {default}"
        )
    return notices


# ---------------------------------------------------------------- the protection-status line

_ET = ZoneInfo("America/New_York")
_SLOW_BREAKER_KEY = "slow_breaker_tripped"  # src.storage.slow_breaker.KEY (it imports this module)


@dataclass(frozen=True, slots=True)
class ProtectionStatus:
    """One protection as the EOD line and ``GET /scoreboard`` show it: its state, when its switch
    last changed and the day it last fired (None: never, or not recorded)."""

    name: str
    value: str
    changed_at: datetime | None
    last_fired: date | None


def _changed_at(name: str) -> datetime | None:
    rec = switch_record(name)
    raw = rec.get("set_at") if rec else None
    try:
        return datetime.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None


def _et_day(value: datetime) -> date:
    stamp = value if value.tzinfo else value.replace(tzinfo=UTC)
    return stamp.astimezone(_ET).date()


def _reason_fired(*patterns: str) -> date | None:
    """The newest ET day a gate reason matching any SQL LIKE *pattern* (``\\`` escapes) fired: the
    permanent daily counts (``risk_verdict_daily``) and the rows not yet rolled up."""
    from sqlalchemy import String, cast, or_, select

    from src.storage.db import session_scope
    from src.storage.models import RiskVerdictDailyRow, RiskVerdictRow

    best: date | None = None
    with session_scope() as s:
        day = s.scalar(
            select(RiskVerdictDailyRow.day)
            .where(or_(*[RiskVerdictDailyRow.reason.like(p, escape="\\") for p in patterns]))
            .order_by(RiskVerdictDailyRow.day.desc())
            .limit(1)
        )
        recent = s.scalar(
            select(RiskVerdictRow.created_at)
            .where(
                or_(
                    *[
                        cast(RiskVerdictRow.reasons, String).like('%"' + p + "%", escape="\\")
                        for p in patterns
                    ]
                )
            )
            .order_by(RiskVerdictRow.created_at.desc())
            .limit(1)
        )
    if day is not None:
        best = day
    if recent is not None:
        d = _et_day(recent)
        best = d if best is None or d > best else best
    return best


def _slow_breaker_fired() -> date | None:
    raw = get_setting(_SLOW_BREAKER_KEY, "")
    rec = parse_record(raw)
    at = rec.get("at") if rec else None
    try:
        return _et_day(datetime.fromisoformat(str(at))) if at else None
    except ValueError:
        return None


def _newest_day(column: Any) -> date | None:
    from sqlalchemy import select

    from src.storage.db import session_scope

    with session_scope() as s:
        value = s.scalar(select(column).order_by(column.desc()).limit(1))
    if value is None:
        return None
    return _et_day(value) if isinstance(value, datetime) else value


def protection_statuses() -> list[ProtectionStatus]:
    """The eight protections in the order the EOD line names them (Run 2 foundations Task 14).
    State is what each reads now (``get_switch``: the default in live); ``changed_at`` is the
    switch record's ``set_at``; ``last_fired`` is the newest day its gate reason, trip, proposal,
    hedge order or signal was recorded. Reads only."""
    from src.common import hedge_view
    from src.storage.models import LesSignalRow, RepairProposalRow

    def switch(name: str, label: str, fired: date | None) -> ProtectionStatus:
        return ProtectionStatus(label, get_switch(name), _changed_at(name), fired)

    slow = get_switch("slow_breaker")
    return [
        switch(
            "envelope_enforce",
            "envelope enforce",
            _reason_fired("shock\\_budget", "gross\\_budget", "s20\\_budget"),
        ),
        ProtectionStatus(
            "slow breaker",
            "off" if slow == "off" else f"on ({slow}%)",
            _changed_at("slow_breaker"),
            _slow_breaker_fired(),
        ),
        switch("stacking_rule", "stacking rule", _reason_fired("stacking\\_%")),
        switch("tech_cap", "group cap", _reason_fired("tech\\_linked\\_cap")),
        switch(
            "leveraged_sleeve",
            "leveraged sleeve",
            _reason_fired("leveraged\\_%", "sleeve\\_%"),
        ),
        # repair proposals are always built (tap-only): there is no switch to read or to have changed
        ProtectionStatus("repair proposals", "on", None, _newest_day(RepairProposalRow.day)),
        switch("bridge", "hedge bridge", hedge_view.last_order_day()),
        switch("leveraged_entry", "LES", _newest_day(LesSignalRow.asof)),
    ]
