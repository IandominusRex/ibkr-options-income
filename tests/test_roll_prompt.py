"""Run 2 foundations Task 27: the roll prompt shows spot, credit, P&L, basis and earnings (R-F4)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from unittest.mock import patch

from src.claude.prompts.roll import PROMPT_VERSION, build_roll_prompt
from src.common.schemas import OptionQuote, OptionRight, PositionSnapshot, RollAlert

_EXP = date(2026, 12, 18)


def _pos(right: OptionRight = OptionRight.PUT, **kw) -> PositionSnapshot:
    base = dict(
        symbol="HIMS x",
        sec_type="OPT",
        position=-1,
        avg_cost=120.0,
        right=right,
        strike=100.0,
        expiry=_EXP,
        underlying="HIMS",
        con_id=5,
    )
    base.update(kw)
    return PositionSnapshot(**base)


def _quote(right: OptionRight = OptionRight.PUT, **kw) -> OptionQuote:
    base = dict(
        underlying="HIMS",
        right=right,
        strike=100.0,
        expiry=_EXP,
        bid=3.9,
        ask=4.1,
        delta=-0.41,
        underlying_price=98.0,
    )
    base.update(kw)
    return OptionQuote(**base)


def _alert() -> RollAlert:
    return RollAlert(
        position_symbol="HIMS x", underlying="HIMS", trigger="strike_breach", detail="breached"
    )


def test_a_short_put_prompt_shows_the_position_facts() -> None:
    text = build_roll_prompt(
        _alert(),
        _pos(),
        _quote(),
        spot=98.0,
        entry_credit=1.20,
        unrealised=-340.0,
        next_earnings=date(2026, 12, 4),
    )
    assert "Spot:" in text and "$98.00" in text
    assert "Entry credit:" in text and "$1.20" in text
    assert "Unrealised:" in text and "-$340" in text
    assert "Next earnings:" in text and "2026-12-04" in text
    assert "Delta now:" in text and "-0.410" in text
    assert "Entry delta" not in text
    assert "Basis:" not in text  # a put has no share basis


def test_a_covered_call_also_shows_the_basis() -> None:
    call_pos = _pos(OptionRight.CALL)
    call_quote = _quote(OptionRight.CALL, delta=0.3)
    text = build_roll_prompt(
        _alert(), call_pos, call_quote, spot=98.0, basis=91.25, entry_credit=1.2, unrealised=50.0
    )
    assert "Basis:" in text and "$91.25" in text
    assert "Unrealised:" in text and "+$50" in text


def test_a_missing_value_prints_na_never_zero() -> None:
    pos = _pos(OptionRight.CALL)
    quote = _quote(OptionRight.CALL, underlying_price=None, delta=None)
    text = build_roll_prompt(_alert(), pos, quote)
    for label in (
        "Spot:",
        "Entry credit:",
        "Unrealised:",
        "Basis:",
        "Next earnings:",
        "Delta now:",
    ):
        (line,) = [ln for ln in text.splitlines() if ln.startswith(label)]
        assert line.split(":", 1)[1].strip() == "n/a", line


def test_spot_and_pnl_fall_back_to_the_quote_and_the_snapshot() -> None:
    pos = _pos(unrealized_pnl=-120.0)
    text = build_roll_prompt(_alert(), pos, _quote())
    assert "Spot:        $98.00" in text and "Unrealised:   -$120" in text


def test_the_prompt_version_was_bumped_with_the_edit() -> None:
    assert re.match(r"^\d{4}-\d{2}-\d{2}\.\d+$", PROMPT_VERSION)
    assert PROMPT_VERSION != "2026-11-19.1"


def test_the_cli_runner_forwards_the_context() -> None:
    from src.claude import runner

    with (
        patch.object(runner, "get_config") as cfg,
        patch.object(runner, "_run_cli_outcome", return_value=(None, None)) as run,
    ):
        cfg.return_value.claude.backend = "cli"
        cfg.return_value.claude.enabled = True
        runner.review_roll(
            _alert(),
            _pos(),
            _quote(),
            proposal="HOLD",
            entry_credit=1.2,
            basis=None,
            next_earnings=date(2026, 12, 4),
            picture_block="",
            dossier_block="",
            value_block="",
        )
    prompt = run.call_args.args[0]
    assert "$1.20" in prompt and "2026-12-04" in prompt


def test_the_ollama_runner_forwards_the_context() -> None:
    from src.claude import ollama_runner

    with (
        patch.object(ollama_runner, "get_config") as cfg,
        patch.object(ollama_runner, "_generate", return_value=None) as gen,
        patch.object(ollama_runner, "_circuit_open", False),
        patch.object(ollama_runner, "_record_failure"),
    ):
        cfg.return_value.claude.enabled = True
        ollama_runner.review_roll(
            _alert(), _pos(), _quote(), entry_credit=1.2, next_earnings=date(2026, 12, 4)
        )
    prompt = gen.call_args.args[0]
    assert "$1.20" in prompt and "2026-12-04" in prompt


def test_the_monitor_collects_credit_basis_and_earnings(db, monkeypatch) -> None:
    from types import SimpleNamespace

    from src.monitor import intraday
    from src.storage.models import CandidateRow, FillRow

    with db() as s:
        s.add(
            CandidateRow(
                candidate_id="cand-1",
                run_id="r",
                strategy="csp",
                underlying="HIMS",
                right="P",
                strike=100.0,
                expiry=_EXP,
                payload={},
            )
        )
        s.add(
            FillRow(
                candidate_id="cand-1",
                order_id=1,
                filled_qty=1,
                avg_price=1.25,
                commission=5.0,
                action="SELL",
            )
        )
    fund = SimpleNamespace(next_earnings=date(2026, 12, 4) + timedelta(days=0))
    ctx = intraday.roll_review_context(_pos(), _quote(), fund)
    assert ctx["next_earnings"] == date(2026, 12, 4)
    assert ctx["entry_credit"] == (1.25 * 100 - 5.0) / 100
    assert ctx["basis"] is None  # a put
    # a contract nothing in the book sold: unknown, never zero
    other = intraday.roll_review_context(_pos(strike=90.0), _quote(strike=90.0), None)
    assert other["entry_credit"] is None and other["next_earnings"] is None


def test_the_monitor_reads_the_call_basis_from_the_stock_line(db, monkeypatch) -> None:
    from types import SimpleNamespace

    from src.monitor import intraday

    stock = PositionSnapshot(
        symbol="HIMS", sec_type="STK", position=100, avg_cost=88.0, underlying="HIMS"
    )
    monkeypatch.setattr(
        intraday, "load_latest_portfolio_snapshot", lambda: SimpleNamespace(positions=[stock])
    )
    call = _pos(OptionRight.CALL)
    ctx = intraday.roll_review_context(call, _quote(OptionRight.CALL), None)
    assert ctx["basis"] == 88.0  # no assigned campaign: the average cost
    monkeypatch.setattr(intraday, "load_latest_portfolio_snapshot", lambda: None)
    assert intraday.roll_review_context(call, _quote(OptionRight.CALL), None)["basis"] is None
