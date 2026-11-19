"""Run 2 foundations Task 18: the P7 gate rule (pure), its inputs and its stored day (R-D4)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.engine.stabilisation import GateInputs, GateState, gate_state

CLEAN = ["pass"] * 10


def test_the_gate_opens_only_when_every_condition_is_clear() -> None:
    ok = GateInputs("on", False, [False] * 30, ["in"] * 20, CLEAN)
    assert gate_state(ok).open and gate_state(ok).reasons == ()
    assert gate_state(GateInputs("record", False, [], [], CLEAN)).reasons[0] == "envelope_not_on"
    assert "envelope_not_on" in gate_state(GateInputs("on", True, [], [], CLEAN)).reasons


def test_more_than_five_sessions_over_l_of_t_shuts_it() -> None:
    five = GateInputs("on", False, [False] + [True] * 5, [], CLEAN)
    six = GateInputs("on", False, [False] + [True] * 6, [], CLEAN)
    broken = GateInputs("on", False, [True] * 6 + [False], [], CLEAN)
    assert gate_state(five).open and gate_state(broken).open
    assert gate_state(six).reasons == ("over_limit_streak",)


def test_a_breach_in_the_last_20_sessions_shuts_it_unmeasured_does_not() -> None:
    old = GateInputs("on", False, [], ["breach"] + ["in"] * 20, CLEAN)
    recent = GateInputs("on", False, [], ["in"] * 19 + ["breach"], CLEAN)
    unmeasured = GateInputs("on", False, [], ["unmeasured"] * 20, CLEAN)
    assert gate_state(old).open and gate_state(unmeasured).open
    assert gate_state(recent).reasons == ("mandate_breach",)


def test_canaries_need_ten_clean_sessions() -> None:
    assert gate_state(GateInputs("on", False, [], [], ["pass"] * 9)).reasons == (
        "canary_history_short",
    )
    failed = GateInputs("on", False, [], [], ["fail"] + ["pass"] * 9)
    aged = GateInputs("on", False, [], [], ["fail"] + ["pass"] * 10)
    assert gate_state(failed).reasons == ("canary_failed",) and gate_state(aged).open


def test_every_reason_can_hold_at_once() -> None:
    state = gate_state(GateInputs("off", False, [True] * 6, ["breach"], ["fail"]))
    assert not state.open
    assert state.reasons == (
        "envelope_not_on", "over_limit_streak", "mandate_breach", "canary_failed",
        "canary_history_short",
    )  # fmt: skip


# --------------------------------------------------------------------------- the stored gate

DAY = date(2026, 11, 19)


@pytest.fixture()
def _db(db):
    return db


def _row_state(open_: bool, *reasons: str) -> GateState:
    return GateState(open_, tuple(reasons))


def test_the_gate_reads_shut_when_missing_or_stale(_db) -> None:
    from src.storage import stabilisation as stab

    assert stab.gate_open(DAY) is False  # no row
    assert stab.gate_status(DAY) == (False, ("no_gate_row",))
    stab.save_gate_day(DAY - timedelta(days=5), _row_state(True), {})
    assert stab.gate_open(DAY) is False  # five days old
    assert stab.gate_status(DAY) == (False, ("gate_row_stale",))
    stab.save_gate_day(DAY - timedelta(days=4), _row_state(True), {})
    assert stab.gate_open(DAY) is True  # four days is still fresh (a long weekend)
    stab.save_gate_day(DAY, _row_state(True), {})
    assert stab.gate_open(DAY) is True and stab.gate_status(DAY) == (True, ())
    stab.save_gate_day(
        DAY, _row_state(False, "canary_failed"), {}
    )  # an EOD re-run replaces the day
    assert stab.gate_status(DAY) == (False, ("canary_failed",))


def test_the_gate_reads_shut_when_unreadable_or_live(_db, monkeypatch) -> None:
    from src.common.config import Config
    from src.storage import stabilisation as stab

    stab.save_gate_day(DAY, _row_state(True), {})
    assert stab.gate_open(DAY) is True
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert stab.gate_open(DAY) is False
    monkeypatch.undo()

    def boom():
        raise RuntimeError("table gone")

    monkeypatch.setattr(stab, "session_scope", boom)
    assert stab.gate_status(DAY) == (False, ("gate_unreadable",))


def _snap(day: date, hour: int, s10: float, limit: float | None, **kw):
    from src.storage.models import EnvelopeSnapshotRow

    base = dict(
        captured_at=datetime(day.year, day.month, day.day, hour, 0), source="live", enforce="on",
        measured=True, s10=s10, s20=0.0, g10=0.0, p20=0.0, t20=0.0, s_smh=0.0, s10_vol10=0.0,
        s10_net=0.0, s20_net=0.0, g10_net=0.0, p20_net=0.0, t20_net=0.0, s_smh_net=0.0,
        s10_vol10_net=0.0, uew=1.0, unmeasured=[], unmeasured_net=[], s10_limit=limit,
    )  # fmt: skip
    base.update(kw)
    return EnvelopeSnapshotRow(**base)


def test_inputs_come_from_the_current_run(_db) -> None:
    from src.common.scoreboard_types import MandateState
    from src.engine.canaries import CanaryResult
    from src.storage import stabilisation as stab
    from src.storage.db import session_scope
    from src.storage.envelope_state import GLIDE_KEY, GlideRecord, _dump
    from src.storage.envelope_switches import set_switch
    from src.storage.run_boundary import mark_boundary
    from src.storage.system_settings import set_setting

    mark_boundary(2, datetime(2026, 11, 10, 13, 0, tzinfo=UTC), 588_867.0)
    set_setting(GLIDE_KEY, _dump(GlideRecord(date(2026, 11, 10), 15.0, 1.25, 13, 15.0, 1.25)))
    set_switch("envelope_enforce", "on", source="cli")
    ok = [CanaryResult("s10", "pass", ("a",), ("a",))]
    bad = [CanaryResult("s10", "fail", ("a",), ())]
    for d in range(5, 10):  # before the boundary: none of it counts
        stab.save_canary_day(date(2026, 11, d), bad)
        stab.save_mandate_day(date(2026, 11, d), MandateState("breach", "beta", 1.2, 20, 5, 3))
    for d in range(10, 20):
        stab.save_canary_day(date(2026, 11, d), ok)
        stab.save_mandate_day(date(2026, 11, d), MandateState("in", None, 0.5, 20, 1.0, 1.0))
    with session_scope() as s:
        s.add_all(
            [
                _snap(date(2026, 11, 9), 15, 20.0, 15.0),  # before the glide
                _snap(date(2026, 11, 11), 15, 20.0, 15.0),  # over, but the day's last row is under
                _snap(date(2026, 11, 11), 19, 14.0, 15.0),
                _snap(date(2026, 11, 12), 15, 16.0, 15.0),  # over
                _snap(date(2026, 11, 12), 19, 99.0, 15.0, measured=False),  # unmeasured: ignored
                _snap(date(2026, 11, 13), 15, 99.0, 15.0, source="stored"),  # stored IV: ignored
                _snap(date(2026, 11, 16), 15, 15.0, 15.0),  # at the limit is not over
                _snap(date(2026, 11, 17), 15, 40.0, None),  # no limit on file: not over
            ]
        )
    inp = stab.gate_inputs(DAY)
    assert inp.enforce == "on" and inp.is_live is False
    assert list(inp.over_limit) == [False, True, False, False]  # Nov 11, 12, 16, 17
    assert list(inp.mandate) == ["in"] * 10 and list(inp.canaries) == ["pass"] * 10
    assert gate_state(inp).open


def test_with_no_run_boundary_or_glide_nothing_counts_and_the_gate_is_shut(_db) -> None:
    from src.engine.canaries import CanaryResult
    from src.storage import stabilisation as stab

    ok = [CanaryResult("s10", "pass", ("a",), ("a",))]
    for d in range(1, 15):
        stab.save_canary_day(date(2026, 11, d), ok)
    inp = stab.gate_inputs(DAY)
    assert list(inp.canaries) == [] and list(inp.over_limit) == []
    assert "canary_history_short" in gate_state(inp).reasons


def test_the_day_is_computed_stored_and_read_back(_db) -> None:
    from src.storage import stabilisation as stab
    from src.storage.db import session_scope
    from src.storage.models import StabilisationDayRow

    state = stab.compute_and_save_gate(DAY)
    assert not state.open and "canary_history_short" in state.reasons
    with session_scope() as s:
        row = s.query(StabilisationDayRow).one()
        assert row.day == DAY and row.open is False and row.reasons == list(state.reasons)
        assert set(row.inputs) >= {"enforce", "is_live", "over_limit", "mandate", "canaries"}
    assert stab.stabilisation_days(DAY) == [(DAY, False)]
    assert stab.gate_open(DAY) is False
    stab.compute_and_save_gate(DAY)  # a re-run replaces the day, never adds one
    assert len(stab.stabilisation_days(DAY)) == 1


def test_an_unreadable_input_stores_a_shut_day_not_a_gap(_db, monkeypatch) -> None:
    from src.storage import stabilisation as stab

    def boom(*a, **k):
        raise RuntimeError("no boundary table")

    monkeypatch.setattr(stab, "gate_inputs", boom)
    state = stab.compute_and_save_gate(DAY)
    assert state == GateState(False, ("inputs_unreadable",))
    assert stab.gate_status(DAY) == (False, ("inputs_unreadable",))


# --------------------------------------------------------------------------- the EOD step


def test_the_eod_step_stores_the_day_and_words_the_line(_db) -> None:
    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    line = eod._gate_line(DAY)
    assert (
        line is not None and line.startswith("P7 gate: shut (") and "canary_history_short" in line
    )
    assert stab.stabilisation_days(DAY) == [(DAY, False)]
    stab.save_gate_day(DAY, GateState(True, ()), {})
    assert stab.gate_open(DAY)


def test_the_eod_gate_line_when_open(monkeypatch, _db) -> None:
    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    monkeypatch.setattr(stab, "compute_and_save_gate", lambda day: GateState(True, ()))
    assert eod._gate_line(DAY) == "P7 gate: open"
    monkeypatch.setattr(
        stab, "compute_and_save_gate", lambda day: (_ for _ in ()).throw(RuntimeError("x"))
    )
    assert eod._gate_line(DAY) is None  # never raises


# --------------------------------------------------------------------------- the CLI


def test_the_gate_subcommand_prints_the_last_20_rows(_db, capsys) -> None:
    from scripts import envelope as cli
    from src.storage import stabilisation as stab

    for i in range(25):
        stab.save_gate_day(
            DAY - timedelta(days=i), GateState(i % 2 == 0, ("canary_failed",) if i % 2 else ()), {}
        )
    assert cli.main(["gate"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    rows = [line for line in out if line.startswith("20")]
    assert len(rows) == 20 and rows[0].startswith("2026-11-19") and "open" in rows[0]
    assert "shut" in rows[1] and "canary_failed" in rows[1]
    assert out[-1].startswith("gate open now:")


def test_the_gate_subcommand_with_no_rows(_db, capsys) -> None:
    from scripts import envelope as cli

    assert cli.main(["gate"]) == 0
    assert "no gate row yet" in capsys.readouterr().out
