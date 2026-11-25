"""Mastermind B1 Task 23: rung storage, blockers, sign-off and demotion."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.storage import claude_rungs as cr
from src.storage.system_settings import get_setting_strict, set_halted, set_setting


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


@pytest.fixture()
def gate_open(monkeypatch):
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (True, ()))


def _report(tmp_path: Path, **over) -> Path:  # noqa: ANN003
    data = {
        "lever": "select",
        "prereg_version": cr.PREREG_VERSION,
        "bars_met": True,
        "window": None,
    }
    data.update(over)
    path = tmp_path / "select.json"
    path.write_text(json.dumps(data))
    return path


def test_unstored_levers_read_their_shipped_rung() -> None:
    assert cr.get_rung("cut").rung == "R1" and cr.applies("cut")
    for name in ("select", "exits", "repair"):
        assert cr.get_rung(name).rung == "R0" and not cr.applies(name)


def test_a_malformed_record_grants_nothing() -> None:
    set_setting("claude_rung:cut", "{not json")
    assert cr.get_rung("cut").rung == "R0" and not cr.applies("cut")
    set_setting("claude_rung:cut", json.dumps({"rung": "R4", "set_at": None}))
    assert cr.get_rung("cut").rung == "R0"


def test_demotion_is_free_and_idempotent() -> None:
    assert cr.claude_rung_blockers("cut", "R0") == []
    assert cr.demote("cut", source="operator", reason="test") is True
    assert cr.demote("cut", source="operator", reason="again") is False
    assert cr.get_rung("cut").source == "operator"


def test_promotion_needs_the_gate(monkeypatch, tmp_path: Path) -> None:
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (False, ("canary_failed",)))
    blockers = cr.claude_rung_blockers("select", "R2")
    assert any("P7 stabilisation gate is shut: canary_failed" in b for b in blockers)
    assert "no signed evidence report" in blockers


def test_a_signed_report_that_meets_its_bars_unblocks(gate_open, tmp_path: Path) -> None:
    path = _report(tmp_path)
    cr.sign_off("select", path, signed_by="operator")
    assert cr.claude_rung_blockers("select", "R2") == []
    assert cr.set_rung("select", "R2", reason="report signed") == []
    assert cr.get_rung("select").rung == "R2"


def test_a_changed_report_blocks_again(gate_open, tmp_path: Path) -> None:
    path = _report(tmp_path)
    cr.sign_off("select", path, signed_by="operator")
    path.write_text(path.read_text().replace("true", "true "))
    assert cr.claude_rung_blockers("select", "R2") == [
        "the signed evidence report is missing or changed since it was signed"
    ]


def test_sign_off_refuses_a_report_that_misses_its_bars(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="bars"):
        cr.sign_off("select", _report(tmp_path, bars_met=False), signed_by="operator")
    with pytest.raises(ValueError, match="lever"):
        cr.sign_off("select", _report(tmp_path, lever="cut"), signed_by="operator")


def test_the_paper_skip_flag_is_never_read() -> None:
    text = Path(cr.__file__).read_text(encoding="utf-8")
    assert "paper_skip_promotion_gate" not in text.replace(
        "``automation.paper_skip_promotion_gate`` is never read", ""
    ).replace("``paper_skip_promotion_gate`` is never consulted", "")


def test_live_startup_demotes_a_rung_without_evidence(monkeypatch) -> None:
    cfg = cr.get_config().model_copy(deep=True)
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: True))
    monkeypatch.setattr(cr, "get_config", lambda: cfg)
    assert cr.enforce_live_rungs() == ["cut"]  # shipped R1, no evidence, apply_live false
    assert cr.get_rung("cut").rung == "R0" and cr.get_rung("cut").source == "startup"


def test_paper_startup_changes_nothing() -> None:
    assert cr.enforce_live_rungs() == []
    assert cr.get_rung("cut").rung == "R1"


def test_a_breaker_demotes_changing_levers_only() -> None:
    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    assert cr.sync_breaker_demotions() == []  # nothing tripped
    set_halted(True, "Daily mark-to-market loss", source="breaker")
    assert cr.sync_breaker_demotions() == ["repair"]
    assert cr.get_rung("cut").rung == "R1"  # reducing: kept
    assert cr.get_rung("repair").source == "breaker"


def test_the_posterior_rule_waits_for_twenty_clusters() -> None:
    assert cr.apply_posterior_demotion("cut", 0.99, 19) is False
    assert cr.apply_posterior_demotion("cut", 0.95, 20) is False  # strictly above
    assert cr.apply_posterior_demotion("cut", 0.951, 20) is True
    assert json.loads(get_setting_strict("claude_rung:cut") or "{}")["source"] == "posterior"


def test_the_tail_rule() -> None:
    assert cr.apply_tail_demotion("cut", 2_400.0, 2_500.0) is False
    assert cr.apply_tail_demotion("cut", 2_600.0, 2_500.0) is True


def test_the_window_check_compares_the_stamp_keys_only(
    gate_open, monkeypatch, tmp_path: Path
) -> None:
    """The episode report's window also names the pre-registration version (checked on its own);
    the ``review_outcomes`` stamp it is matched to carries only the four stamp keys."""
    stamp = {"model": "sonnet", "effort": "default", "prompt_hash": "a", "context_version": "b"}
    monkeypatch.setattr(cr, "latest_window", lambda kind: dict(stamp))
    path = _report(tmp_path, window={**stamp, "prereg_version": cr.PREREG_VERSION})
    cr.sign_off("select", path, signed_by="operator")
    assert cr.claude_rung_blockers("select", "R2") == []
    monkeypatch.setattr(cr, "latest_window", lambda kind: {**stamp, "prompt_hash": "changed"})
    assert cr.claude_rung_blockers("select", "R2") == [
        "the report's window is not the current window"
    ]
    monkeypatch.setattr(cr, "latest_window", lambda kind: None)  # no review recorded yet
    assert cr.claude_rung_blockers("select", "R2") == [
        "the report's window is not the current window"
    ]


def test_a_report_for_a_lever_with_no_call_has_no_window_to_match(
    gate_open, tmp_path: Path
) -> None:
    path = _report(tmp_path, lever="repair", window=None)
    cr.sign_off("repair", path, signed_by="operator")
    assert cr.claude_rung_blockers("repair", "R5-R") == []


def test_a_target_that_is_not_a_rung_of_the_lever_is_refused() -> None:
    (blocker,) = cr.claude_rung_blockers("select", "X2")
    assert "not a rung of 'select'" in blocker
    with pytest.raises(ValueError, match="unknown lever"):
        cr.get_rung("nope")


def test_an_unreadable_rung_row_reads_r0(monkeypatch) -> None:
    def boom(key: str) -> str | None:
        raise RuntimeError("db gone")

    monkeypatch.setattr(cr, "get_setting_strict", boom)
    assert cr.get_rung("cut").rung == "R0" and cr.applies("cut") is False


def test_promotion_in_live_needs_the_apply_live_flag(
    gate_open, monkeypatch, tmp_path: Path
) -> None:
    cr.sign_off("select", _report(tmp_path), signed_by="operator")
    cfg = cr.get_config().model_copy(deep=True)
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: True))
    monkeypatch.setattr(cr, "get_config", lambda: cfg)
    assert cr.claude_rung_blockers("select", "R2") == ["select has no apply_live flag"]
    cfg.claude.rungs.apply_live = ["select"]
    assert cr.claude_rung_blockers("select", "R2") == []


def test_the_rung_config_ships_empty_and_at_twenty_five_hundred() -> None:
    rungs = cr.get_config().claude.rungs
    assert rungs.apply_live == [] and rungs.tail_demotion_usd == 2500.0


def test_sync_breaker_demotions_reads_the_slow_breaker_too(monkeypatch) -> None:
    from src.storage import slow_breaker

    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    monkeypatch.setattr(slow_breaker, "is_tripped", lambda: True)
    assert cr.sync_breaker_demotions() == ["repair"]
    assert cr.sync_breaker_demotions() == []  # already R0: idempotent


def test_an_operator_halt_is_not_a_breaker() -> None:
    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    set_halted(True, "operator pause", source="operator")
    assert cr.sync_breaker_demotions() == []
    assert cr.get_rung("repair").rung == "R5-R"


def test_the_cli_writes_only_with_yes(capsys, tmp_path: Path) -> None:
    from scripts import claude_rungs as cli

    assert cli.main(["demote", "--lever", "cut", "--reason", "test"]) == 1
    assert cr.get_rung("cut").rung == "R1"  # without --yes nothing is written
    assert cli.main(["demote", "--lever", "cut", "--reason", "test", "--yes"]) == 0
    assert cr.get_rung("cut").rung == "R0" and cr.get_rung("cut").source == "operator"

    assert cli.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "cut" in out and "R0" in out and "operator" in out and "repair" in out

    # promotion prints its blockers and writes nothing while any exist, with --yes or without
    assert cli.main(["promote", "--lever", "select", "--to", "R2", "--reason", "x", "--yes"]) == 1
    assert cr.get_rung("select").rung == "R0"
    assert "no signed evidence report" in capsys.readouterr().out

    # sign-off writes the evidence record only with --yes
    report = _report(tmp_path)
    args = ["sign-off", "--lever", "select", "--report", str(report), "--by", "operator"]
    assert cli.main(args) == 1
    assert get_setting_strict(cr.EVIDENCE_KEY.format("select")) is None
    assert cli.main([*args, "--yes"]) == 0
    assert get_setting_strict(cr.EVIDENCE_KEY.format("select")) is not None
    bad = _report(tmp_path, bars_met=False)
    assert (
        cli.main(["sign-off", "--lever", "select", "--report", str(bad), "--by", "x", "--yes"]) == 1
    )
