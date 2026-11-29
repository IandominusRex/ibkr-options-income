"""Mastermind B2 Task 7: the ``plan_cap`` lever (R0 | R1, pre-registration b2-v1; plan ruling
R-B5). Its window is the newest brief's, its evidence is under its own pre-registration, in live
it shares the cut's ``claude_cut.apply_live``, and demoting the cut stops the plan input too."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from src.common import brief_view
from src.common.config import get_config
from src.common.plan_view import PlanCap
from src.storage import claude_rungs as cr
from src.storage.system_settings import get_setting_strict, set_setting
from tests.test_claude_cut import _csp, _Harness
from tests.test_plan_input import _plan

STAMP = {"model": "opus", "effort": "high", "prompt_hash": "abc123", "context_version": "ctx1"}


@pytest.fixture(autouse=True)
def _trading_db(db):  # noqa: ANN001
    return db


@pytest.fixture()
def gate_open(monkeypatch):
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (True, ()))


@pytest.fixture()
def brief_window(monkeypatch):
    monkeypatch.setattr(brief_view, "latest_window", lambda: dict(STAMP))


def _report(tmp_path: Path, **over) -> Path:  # noqa: ANN003
    data = {
        "lever": "plan_cap",
        "prereg_version": "b2-v1",
        "bars_met": True,
        "window": {**STAMP, "prereg_version": "b2-v1"},
    }
    data.update(over)
    path = tmp_path / "plan_cap.json"
    path.write_text(json.dumps(data))
    return path


def test_plan_cap_ships_at_r0_and_applies_false() -> None:
    assert cr.LEVERS["plan_cap"] == cr.Lever(
        "plan_cap", ("R0", "R1"), "R0", "reducing", "brief", "b2-v1"
    )
    state = cr.get_rung("plan_cap")
    assert (state.rung, state.source) == ("R0", "shipped")
    assert cr.applies("plan_cap") is False


def test_a_b1_report_cannot_promote_plan_cap(gate_open, brief_window, tmp_path: Path) -> None:
    path = _report(tmp_path, prereg_version="b1-v1")
    set_setting(  # the evidence record as a sign-off stores it, whatever the report says
        cr.EVIDENCE_KEY.format("plan_cap"),
        json.dumps({"report": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}),
    )
    assert cr.claude_rung_blockers("plan_cap", "R1") == [
        "the report is not under pre-registration b2-v1"
    ]
    assert cr.set_rung("plan_cap", "R1", reason="b1 report") != []
    assert cr.get_rung("plan_cap").rung == "R0"


def test_sign_off_checks_the_levers_own_prereg(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="pre-registration"):
        cr.sign_off("plan_cap", _report(tmp_path, prereg_version="b1-v1"), signed_by="operator")
    assert get_setting_strict(cr.EVIDENCE_KEY.format("plan_cap")) is None
    cr.sign_off("plan_cap", _report(tmp_path), signed_by="operator")
    stored = json.loads(get_setting_strict(cr.EVIDENCE_KEY.format("plan_cap")) or "{}")
    assert stored["prereg_version"] == "b2-v1"


def test_the_brief_window_comes_from_mastermind_db(
    gate_open, brief_window, monkeypatch, tmp_path: Path
) -> None:
    assert cr.latest_window("brief") == STAMP
    cr.sign_off("plan_cap", _report(tmp_path), signed_by="operator")
    assert cr.claude_rung_blockers("plan_cap", "R1") == []
    for current in ({**STAMP, "prompt_hash": "changed"}, None):  # None: no brief recorded yet
        monkeypatch.setattr(brief_view, "latest_window", lambda window=current: window)
        assert cr.claude_rung_blockers("plan_cap", "R1") == [
            "the report's window is not the current window"
        ]


def test_the_b1_levers_keep_b1_v1() -> None:
    assert cr.PREREG_VERSION == "b1-v1"
    for name in ("cut", "select", "exits", "repair"):
        assert cr.LEVERS[name].prereg == "b1-v1"


def test_promotion_still_needs_the_p7_gate(brief_window, monkeypatch, tmp_path: Path) -> None:
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (False, ("canary_failed",)))
    cr.sign_off("plan_cap", _report(tmp_path), signed_by="operator")
    assert cr.claude_rung_blockers("plan_cap", "R1") == [
        "the P7 stabilisation gate is shut: canary_failed"
    ]


def test_plan_cap_in_live_needs_claude_cut_apply_live(
    gate_open, brief_window, monkeypatch, tmp_path: Path
) -> None:
    """R-B5: the plan input is the cut's own exception, so live takes ``claude_cut.apply_live``,
    not a name in ``claude.rungs.apply_live``."""
    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    cr.sign_off("plan_cap", _report(tmp_path), signed_by="operator")
    cfg = cr.get_config().model_copy(deep=True)
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: True))
    monkeypatch.setattr(cr, "get_config", lambda: cfg)
    cfg.claude.rungs.apply_live = ["plan_cap"]
    assert cr.claude_rung_blockers("plan_cap", "R1") == ["plan_cap has no apply_live flag"]

    cfg.claude.rungs.apply_live = []
    monkeypatch.setitem(get_config().risk, "claude_cut", {"apply_live": True})
    assert cr.set_rung("plan_cap", "R1", reason="report signed") == []
    assert "plan_cap" not in cr.enforce_live_rungs()  # evidence and the flag: it stands

    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    assert "plan_cap" in cr.enforce_live_rungs()
    assert (cr.get_rung("plan_cap").rung, cr.get_rung("plan_cap").source) == ("R0", "startup")


async def test_demoting_cut_stops_the_plan_input(db, monkeypatch) -> None:
    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    h = _Harness(db, monkeypatch)
    set_setting("claude_rung:plan_cap", json.dumps({"rung": "R1", "set_at": None}))
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    await h.queue([_csp("c0", contracts=10)], [])
    assert h.orders() == []  # both rungs above R0: the plan applies

    assert cr.demote("cut", source="operator", reason="test") is True
    assert cr.applies("plan_cap")  # the plan's own rung is left alone
    await h.queue([_csp("c1", contracts=10, strike=60.0)], [])
    (order,) = h.orders()
    assert (order.snapshot["contracts"], order.snapshot["plan_input"]) == (10, "record")
