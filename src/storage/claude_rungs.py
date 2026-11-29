"""Claude's authority per lever: the rung (Mastermind spec §5.2, §11.7, hard line 12; Mastermind B1
Tasks 23-24).

Each lever's rung lives in ``system_settings`` (``claude_rung:<lever>``) beside the autonomy level
and is changed in exactly four ways: an operator command (``python -m scripts.claude_rungs``), the
live startup check, a breaker, and the pre-registered demotion rules. **Demotion is always free;
promotion needs the P7 gate open and a signed, pre-registered evidence report**, and in live the
lever's ``apply_live`` flag. ``automation.paper_skip_promotion_gate`` is never read here: a rung
earned without evidence defeats the point.

The engine never imports this module: the sender reads ``applies("cut")`` and passes a plain bool
to ``regime_limits.cut_applies``. ``plan_cap`` (Mastermind B2, R-B5) is the Mastermind plan's
input to the same cut: the sender applies it only while both levers read above R0. Deterministic
tier: no enrichment import, no LLM output.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from src.common.config import get_claude_cut_cfg, get_config
from src.storage.system_settings import get_halt_source, get_setting_strict, is_halted, set_setting

log = logging.getLogger(__name__)

PREREG_VERSION = "b1-v1"  # docs/runs/run-2/preregistration-mastermind-b1.md
RUNG_KEY = "claude_rung:{}"
EVIDENCE_KEY = "claude_rung_evidence:{}"
Source = Literal["operator", "startup", "breaker", "posterior", "tail"]


@dataclass(frozen=True, slots=True)
class Lever:
    name: str
    rungs: tuple[str, str]  # (shadow, granted)
    shipped: str  # the rung an unstored lever reads
    risk: Literal["reducing", "changing"]
    # whose stamps make its window: review_outcomes (review, roll) or the Mastermind's briefs
    call_kind: Literal["review", "roll", "brief", "none"]
    prereg: str = "b1-v1"  # the pre-registration its evidence report must be under


LEVERS: dict[str, Lever] = {
    "cut": Lever("cut", ("R0", "R1"), "R1", "reducing", "review"),
    "select": Lever("select", ("R0", "R2"), "R0", "reducing", "review"),
    "exits": Lever("exits", ("R0", "X2"), "R0", "reducing", "roll"),
    "repair": Lever("repair", ("R0", "R5-R"), "R0", "changing", "none"),
    # docs/runs/run-2/preregistration-mastermind-b2.md
    "plan_cap": Lever("plan_cap", ("R0", "R1"), "R0", "reducing", "brief", "b2-v1"),
}


@dataclass(frozen=True, slots=True)
class RungState:
    lever: str
    rung: str
    set_at: datetime | None
    source: str
    reason: str


def _lever(name: str) -> Lever:
    if name not in LEVERS:
        raise ValueError(f"unknown lever {name!r}; levers are {sorted(LEVERS)}")
    return LEVERS[name]


def get_rung(name: str) -> RungState:
    """The lever's rung. Unstored: the shipped rung. Stored but unreadable or not one of the
    lever's rungs: R0 (an authority record that cannot be read grants nothing)."""
    lever = _lever(name)
    try:
        raw = get_setting_strict(RUNG_KEY.format(name))
    except Exception:
        log.warning("claude rung %s unreadable: R0", name, exc_info=True)
        return RungState(name, "R0", None, "unreadable", "")
    if raw is None:
        return RungState(name, lever.shipped, None, "shipped", "")
    try:
        data = json.loads(raw)
        rung = str(data["rung"])
        if rung not in lever.rungs:
            raise ValueError(rung)
        at = datetime.fromisoformat(data["set_at"]) if data.get("set_at") else None
        return RungState(name, rung, at, str(data.get("source", "")), str(data.get("reason", "")))
    except Exception:
        log.warning("claude rung %s malformed: R0", name, exc_info=True)
        return RungState(name, "R0", None, "malformed", "")


def applies(name: str) -> bool:
    """True when the lever's rung is above R0 (its exception may apply). Never raises."""
    try:
        return get_rung(name).rung != "R0"
    except Exception:
        return False


def _write(name: str, rung: str, source: Source, reason: str) -> None:
    set_setting(
        RUNG_KEY.format(name),
        json.dumps(
            {
                "rung": rung,
                "set_at": datetime.now(UTC).isoformat(),
                "source": source,
                "reason": reason,
            }
        ),
    )


def demote(name: str, *, source: Source, reason: str) -> bool:
    """Set the lever to R0. Free: no evidence, never blocked. True when it changed anything."""
    if get_rung(name).rung == "R0":
        return False
    _write(name, "R0", source, reason)
    log.warning("claude rung %s demoted to R0 (%s): %s", name, source, reason)
    return True


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def latest_window(call_kind: str) -> dict | None:
    """The newest stamp of *call_kind*: ``review_outcomes`` for a review or a roll (B1 Task 16),
    the newest CLI brief in ``data/mastermind.db`` for ``brief`` (B2, through the read-only
    ``src/common/brief_view.py``). Imported lazily."""
    if call_kind == "brief":
        from src.common.brief_view import latest_window as _brief

        return _brief()
    from src.storage.review_outcomes import latest_window as _latest

    return _latest(call_kind)


_STAMP_KEYS = ("model", "effort", "prompt_hash", "context_version")


def _stamp(window: object) -> object:
    """The four keys that stamp a measurement window (a review's, a roll's or a brief's). The
    report's window also names the pre-registration version, which ``_evidence_blockers`` checks
    on its own, so only the stamp keys are compared; anything that is not a mapping compares as
    it is."""
    if isinstance(window, dict):
        return {k: window.get(k) for k in _STAMP_KEYS}
    return window


def _evidence_blockers(lever: Lever) -> list[str]:
    raw = get_setting_strict(EVIDENCE_KEY.format(lever.name))
    if raw is None:
        return ["no signed evidence report"]
    try:
        ev = json.loads(raw)
        path = Path(ev["report"])
        if not path.is_file() or _sha256(path) != ev["sha256"]:
            return ["the signed evidence report is missing or changed since it was signed"]
        report = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return ["the evidence record cannot be read"]
    blockers: list[str] = []
    if report.get("lever") != lever.name:
        blockers.append(f"the report is for {report.get('lever')!r}, not {lever.name!r}")
    if report.get("prereg_version") != lever.prereg:
        blockers.append(f"the report is not under pre-registration {lever.prereg}")
    if report.get("bars_met") is not True:
        blockers.append("the report does not meet the pre-registered bars")
    if lever.call_kind != "none" and _stamp(report.get("window")) != _stamp(
        latest_window(lever.call_kind)
    ):
        blockers.append("the report's window is not the current window")
    return blockers


def _apply_live(lever: Lever) -> bool:
    # the plan input is a second input to the cut's exception, so one flag covers both (R-B5)
    if lever.name in ("cut", "plan_cap"):
        return bool(get_claude_cut_cfg().apply_live)
    return lever.name in set(get_config().claude.rungs.apply_live)


def claude_rung_blockers(name: str, target: str) -> list[str]:
    """Unmet conditions for moving *name* to *target*; empty means allowed. Demotion and no-op are
    always allowed. Promotion needs the P7 gate open (hard line 12), the signed evidence report,
    and in live the lever's apply_live flag. ``paper_skip_promotion_gate`` is never consulted."""
    lever = _lever(name)
    if target not in lever.rungs:
        return [f"{target!r} is not a rung of {name!r} ({'/'.join(lever.rungs)})"]
    current = get_rung(name).rung
    if lever.rungs.index(target) <= lever.rungs.index(current):
        return []
    from src.storage.stabilisation import gate_status

    blockers: list[str] = []
    try:
        open_, reasons = gate_status()
    except Exception:
        open_, reasons = False, ("unreadable",)
    if not open_:
        blockers.append("the P7 stabilisation gate is shut: " + ", ".join(reasons))
    blockers += _evidence_blockers(lever)
    if get_config().is_live and not _apply_live(lever):
        blockers.append(f"{name} has no apply_live flag")
    return blockers


def set_rung(name: str, target: str, *, reason: str) -> list[str]:
    """The operator's command. Writes only when ``claude_rung_blockers`` is empty; returns the
    blockers (empty on success)."""
    blockers = claude_rung_blockers(name, target)
    if not blockers:
        _write(name, target, "operator", reason)
    return blockers


def sign_off(name: str, report: Path, *, signed_by: str) -> None:
    """Record the operator's sign-off on an evidence report (its path and SHA-256). ``ValueError``
    when the report is not for this lever, not under this pre-registration, or misses its bars."""
    lever = _lever(name)
    data = json.loads(report.read_text(encoding="utf-8"))
    if data.get("lever") != lever.name or data.get("prereg_version") != lever.prereg:
        raise ValueError("the report is not this lever's under this pre-registration")
    if data.get("bars_met") is not True:
        raise ValueError("the report does not meet the pre-registered bars")
    set_setting(
        EVIDENCE_KEY.format(name),
        json.dumps(
            {
                "report": str(report.resolve()),
                "sha256": _sha256(report),
                "window": data.get("window"),
                "prereg_version": lever.prereg,
                "signed_by": signed_by,
                "signed_at": datetime.now(UTC).isoformat(),
            }
        ),
    )


def enforce_live_rungs() -> list[str]:
    """At the startup of a live process, demote every lever above R0 that lacks its evidence or its
    apply_live flag (``enforce_live_autonomy_evidence``'s pattern). No-op in paper. Returns the
    demoted levers."""
    if not get_config().is_live:
        return []
    out: list[str] = []
    for name, lever in LEVERS.items():
        if get_rung(name).rung == "R0":
            continue
        missing = _evidence_blockers(lever) + ([] if _apply_live(lever) else ["no apply_live"])
        if missing and demote(name, source="startup", reason="; ".join(missing)):
            out.append(name)
    return out


def sync_breaker_demotions() -> list[str]:
    """Demote every risk-changing lever above R0 while a breaker halt or the slow breaker stands
    (§11.7 rule 3). Idempotent; run every intraday cycle and at EOD. Returns the demoted levers."""
    from src.storage import slow_breaker

    try:
        tripped = (is_halted() and get_halt_source() == "breaker") or slow_breaker.is_tripped()
    except Exception:
        log.warning("breaker state unreadable: no demotion this pass", exc_info=True)
        return []
    if not tripped:
        return []
    return [
        n
        for n, lever in LEVERS.items()
        if lever.risk == "changing" and demote(n, source="breaker", reason="a breaker tripped")
    ]


def apply_posterior_demotion(
    name: str,
    posterior: float | None,
    clusters: int,
    *,
    threshold: float = 0.95,
    min_clusters: int = 20,
) -> bool:
    """The pre-registered statistical rule (R-G2): demote when P(mean effect < 0) > *threshold*
    with at least *min_clusters* clusters. Never before *min_clusters*."""
    if posterior is None or clusters < min_clusters or posterior <= threshold:
        return False
    return demote(
        name,
        source="posterior",
        reason=f"P(effect < 0) = {posterior:.3f} over {clusters} clusters",
    )


def apply_tail_demotion(name: str, worst_loss: float | None, limit: float) -> bool:
    """§11.7 rule 2: one applied decision whose loss against the baseline exceeds *limit* dollars
    demotes at once."""
    if worst_loss is None or worst_loss <= limit:
        return False
    return demote(name, source="tail", reason=f"one decision lost ${worst_loss:,.0f} vs baseline")
