"""Run 2 foundations Task 16: the daily gate canaries (Mastermind spec §6A P3 b, rulings R-D1, R-D2).

Each canary builds a synthetic opening from today's book and config, calls one pure validator and
must get its reason. A flat $600k book with stored-IV inputs: no price history, no quote, no order.
"""

from __future__ import annotations

from datetime import date

import pytest

from src.analytics.shock_inputs import build_inputs
from src.common.config import get_envelope_cfg
from src.common.schemas import AccountSnapshot, SizingContext
from src.engine import canaries as cn
from src.engine import envelope as env
from src.engine.canaries import CanaryResult, run_canaries, session_outcome

DAY = date(2026, 11, 19)
NLV = 600_000.0
NAMES = [
    "s10",
    "uew",
    "s20",
    "per_name",
    "group_cap",
    "stacking",
    "underwater",
    "sleeve",
    "discretionary_budget",
]


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _account(nlv: float = NLV) -> AccountSnapshot:
    return AccountSnapshot(
        account="DU-TEST",
        net_liquidation=nlv,
        total_cash=nlv,
        buying_power=nlv * 2,
        maintenance_margin=0.0,
        excess_liquidity=nlv,
    )


def _book(account: AccountSnapshot | None = None):
    """The flat book's stored-IV inputs and its room (the EOD builds both the same way)."""
    acct = account or _account()
    beta = {"SPY": 1.0, "QQQ": 1.2, "GOOGL": 1.1, "NVDA": 1.6, "SMH": 1.4, "TQQQ": 3.0}
    inputs = build_inputs(
        [],
        nlv=acct.net_liquidation,
        value_by_name={},
        ivs={},
        beta_map=beta,
        beta_smh_map=beta,
        les_by_name={},
        today=DAY,
    )
    room = env.room(inputs, today=DAY, may_start=False)
    return acct, inputs, room


def _sizing(**switches: str) -> SizingContext:
    from src.common.config import get_regime_cfg

    return SizingContext(
        regimes={},
        tech_linked=list(get_regime_cfg().tech_linked),
        leverage={"TQQQ": 3, "SOXL": 3},
        switches={"tech_cap": "on", "stacking_rule": "on", **switches},
    )


def _run(*, envelope="book", sizing="on", account=None):
    acct, inputs, room = _book(account)
    return run_canaries(
        acct,
        [],
        (room, inputs) if envelope == "book" else None,
        _sizing() if sizing == "on" else None,
    )


def _by_name(results: list[CanaryResult]) -> dict[str, CanaryResult]:
    return {r.name: r for r in results}


def test_every_canary_rejects_on_a_flat_book() -> None:
    results = _run()
    assert [r.name for r in results] == NAMES
    assert {r.name: r.outcome for r in results} == dict.fromkeys(NAMES, "pass"), results
    assert session_outcome(results) == "pass"
    out = _by_name(results)
    assert out["s10"].expected == ("shock_budget",) and "shock_budget" in out["s10"].got
    assert "gross_budget" in out["uew"].got and "s20_budget" in out["s20"].got
    assert "tech_linked_cap" in out["group_cap"].got
    assert "stacking_block" in out["stacking"].got
    assert "stacking_underwater_block" in out["underwater"].got


def test_a_switch_off_reads_off_not_fail() -> None:
    acct, inputs, room = _book()
    results = run_canaries(acct, [], (room, inputs), _sizing(tech_cap="off"))
    out = _by_name(results)
    assert out["group_cap"].outcome == "off"
    assert out["stacking"].outcome == "pass" and out["underwater"].outcome == "pass"
    assert session_outcome(results) == "pass"
    results = run_canaries(acct, [], (room, inputs), _sizing(stacking_rule="off"))
    assert _by_name(results)["stacking"].outcome == "off"
    assert _by_name(results)["underwater"].outcome == "off"
    assert session_outcome(results) == "pass"


def test_a_loose_config_fails_its_canary(monkeypatch) -> None:
    acct, inputs, room = _book()
    loose = get_envelope_cfg().model_copy(update={"s20_limit_pct": 99.0})
    monkeypatch.setattr(cn, "get_envelope_cfg", lambda: loose)
    results = run_canaries(acct, [], (room, inputs), _sizing())
    out = _by_name(results)
    assert out["s20"].outcome == "fail" and "s20_budget" not in out["s20"].got
    assert out["s10"].outcome == "pass"
    assert session_outcome(results) == "fail"


def test_a_loose_underwater_threshold_or_a_broken_validator_fails(monkeypatch) -> None:
    acct, inputs, room = _book()
    cfg = get_envelope_cfg()
    stacking = cfg.stacking.model_copy(update={"underwater_block_pct": 90.0})
    monkeypatch.setattr(
        cn, "get_envelope_cfg", lambda: cfg.model_copy(update={"stacking": stacking})
    )
    out = _by_name(run_canaries(acct, [], (room, inputs), _sizing()))
    assert out["underwater"].outcome == "fail" and out["stacking"].outcome == "pass"
    monkeypatch.undo()
    monkeypatch.setattr(cn, "tech_cap_reason", lambda *a, **k: None)
    out = _by_name(run_canaries(acct, [], (room, inputs), _sizing()))
    assert out["group_cap"].outcome == "fail" and out["group_cap"].got == ()


def test_a_canary_that_raises_is_a_failure_not_a_skip(monkeypatch) -> None:
    acct, inputs, room = _book()

    def boom(*a, **k):
        raise RuntimeError("validator broke")

    monkeypatch.setattr(cn, "stacking_action", boom)
    results = run_canaries(acct, [], (room, inputs), _sizing())
    out = _by_name(results)
    assert out["stacking"].outcome == "fail" and out["underwater"].outcome == "fail"
    assert out["s10"].outcome == "pass" and session_outcome(results) == "fail"


def test_an_unmeasured_envelope_fails_closed() -> None:
    results = _run(envelope=None)
    out = _by_name(results)
    assert [out[n].outcome for n in ("s10", "uew", "s20")] == ["unmeasured"] * 3
    assert out["per_name"].outcome == "pass"
    assert session_outcome(results) == "fail"


def test_a_room_that_could_not_be_measured_is_unmeasured() -> None:
    acct, inputs, room = _book()
    from dataclasses import replace

    unmeasured = replace(room, measured=False, reasons_if_unmeasured=("GOOGL",))
    out = _by_name(run_canaries(acct, [], (unmeasured, inputs), _sizing()))
    assert [out[n].outcome for n in ("s10", "uew", "s20")] == ["unmeasured"] * 3


def test_no_sizing_context_leaves_the_sizing_canaries_unmeasured() -> None:
    results = _run(sizing=None)
    out = _by_name(results)
    for name in ("group_cap", "stacking", "underwater", "sleeve"):
        assert out[name].outcome == "unmeasured", name
    assert out["s10"].outcome == "pass"
    assert session_outcome(results) == "fail"


def test_the_leveraged_sleeve_canary_needs_the_drawdown_only_bar(monkeypatch) -> None:
    from src.common.config import get_leveraged_sizing_cfg

    out = _by_name(_run())
    assert out["sleeve"].outcome == "pass" and out["sleeve"].expected == ("per_trade_cap_zero",)
    normal = get_leveraged_sizing_cfg().model_copy(update={"csp_mode": "normal"})
    monkeypatch.setattr("src.engine.regime_limits.get_leveraged_sizing_cfg", lambda: normal)
    assert _by_name(_run())["sleeve"].outcome == "fail"


def test_the_sleeve_canary_with_a_path_needs_a_lot_one_unit_over_the_room_refused() -> None:
    from src.common.schemas import LesSignal

    acct, inputs, room = _book()
    sig = LesSignal(
        index="QQQ", asof=DAY, trend_up=True, pullback=True, washout=False, trend_break=False,
        tier_pct=3.0, reasons=[],
    )  # fmt: skip
    ctx = _sizing(leveraged_sleeve="on").model_copy(update={"les": {"QQQ": sig}})
    out = _by_name(run_canaries(acct, [], (room, inputs), ctx))
    assert out["sleeve"].outcome == "pass"
    assert out["sleeve"].expected == ("sleeve_cap",)


def test_a_universe_with_no_leveraged_etf_reads_the_sleeve_off() -> None:
    acct, inputs, room = _book()
    ctx = _sizing().model_copy(update={"leverage": {}})
    assert _by_name(run_canaries(acct, [], (room, inputs), ctx))["sleeve"].outcome == "off"


def test_the_canary_name_skips_leveraged_spreads_and_hedge_underlyings(monkeypatch) -> None:
    from src.common.universe import effective_universe

    uni = dict(effective_universe())
    uni["actively_wheeling"] = ["SPY", "XND", "TQQQ", "NVDA", "GOOGL"]
    monkeypatch.setattr(cn, "effective_universe", lambda: uni)
    acct, inputs, _room = _book()
    assert cn.canary_symbol(inputs, _sizing()) == "NVDA"
    only_bad = dict(uni, actively_wheeling=["SPY", "XND", "TQQQ"])
    monkeypatch.setattr(cn, "effective_universe", lambda: only_bad)
    assert cn.canary_symbol(inputs, _sizing()) is None
    _a, inp2, room2 = _book()
    assert _by_name(run_canaries(acct, [], (room2, inp2), _sizing()))["s10"].outcome == "unmeasured"


def test_the_canary_name_needs_a_beta_in_the_inputs(monkeypatch) -> None:
    from dataclasses import replace

    from src.common.universe import effective_universe

    uni = dict(effective_universe(), actively_wheeling=["AMZN", "NVDA"])
    monkeypatch.setattr(cn, "effective_universe", lambda: uni)
    _acct, inputs, _room = _book()
    assert cn.canary_symbol(inputs, _sizing()) == "NVDA"  # AMZN has no beta in the inputs
    # a semis name also needs its SMH beta
    no_smh = replace(inputs, betas_smh={k: v for k, v in inputs.betas_smh.items() if k != "NVDA"})
    assert cn.canary_symbol(no_smh, _sizing()) is None


def test_session_outcome_counts_unmeasured_as_a_failure() -> None:
    def result(outcome):
        return CanaryResult("x", outcome, ("a",), ())

    assert session_outcome([result("pass"), result("off")]) == "pass"
    assert session_outcome([result("pass"), result("unmeasured")]) == "fail"
    assert session_outcome([result("fail")]) == "fail"
    assert session_outcome([]) == "pass"


def test_canaries_place_nothing(monkeypatch) -> None:
    from unittest.mock import AsyncMock, MagicMock

    place = MagicMock()
    stock_order = AsyncMock()
    quote = AsyncMock()
    monkeypatch.setattr("src.execution.stock_orders.execute_stock_order", stock_order)
    monkeypatch.setattr("src.ibkr.market_data.req_fresh_mkt_data", quote)
    monkeypatch.setattr("ib_async.IB.placeOrder", place)
    results = _run()
    assert session_outcome(results) == "pass"
    stock_order.assert_not_called()
    quote.assert_not_called()
    place.assert_not_called()
    from sqlalchemy import func, select

    from src.storage.db import session_scope
    from src.storage.models import ApprovalRow, OrderRow

    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(ApprovalRow)) == 0
        assert s.scalar(select(func.count()).select_from(OrderRow)) == 0


# --------------------------------------------------------------------------- the stored day


def test_a_canary_day_is_stored_once_and_read_back_oldest_first() -> None:
    from src.storage import stabilisation as stab

    results = _run()
    stab.save_canary_day(date(2026, 11, 18), results)
    stab.save_canary_day(date(2026, 11, 19), [CanaryResult("s10", "fail", ("a",), ("b",))])
    stab.save_canary_day(date(2026, 11, 19), results)  # an EOD re-run replaces the day
    assert stab.canary_days(date(2026, 11, 18)) == [
        (date(2026, 11, 18), "pass"),
        (date(2026, 11, 19), "pass"),
    ]
    assert stab.canary_days(date(2026, 11, 19)) == [(date(2026, 11, 19), "pass")]
    stab.save_canary_day(date(2026, 11, 20), [CanaryResult("s20", "unmeasured", ("x",), ())])
    assert stab.canary_days(date(2026, 11, 20)) == [(date(2026, 11, 20), "fail")]


def test_the_eod_step_runs_the_canaries_stores_the_day_and_alerts_on_a_fail(monkeypatch) -> None:
    import asyncio
    from unittest.mock import AsyncMock

    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    sent = AsyncMock()
    monkeypatch.setattr("src.notify.notices.send_notice", sent)
    acct, inputs, room = _book()
    monkeypatch.setattr(
        eod, "_canary_book", lambda positions, account, today: ((room, inputs), _sizing())
    )
    out = asyncio.run(eod._run_canaries_step([], acct, DAY))
    assert out == "pass" and stab.canary_days(DAY) == [(DAY, "pass")]
    sent.assert_not_called()

    loose = get_envelope_cfg().model_copy(update={"s20_limit_pct": 99.0})
    monkeypatch.setattr(cn, "get_envelope_cfg", lambda: loose)
    out = asyncio.run(eod._run_canaries_step([], acct, date(2026, 11, 20)))
    assert out == "fail"
    (text,), _ = sent.call_args
    assert text.startswith("Canary FAILED: s20 did not reject")
    assert "The P7 gate stays shut for 10 sessions." in text


def test_the_eod_step_sends_no_alert_in_live_and_never_raises(monkeypatch) -> None:
    import asyncio
    from unittest.mock import AsyncMock

    from src.common.config import Config
    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    sent = AsyncMock()
    monkeypatch.setattr("src.notify.notices.send_notice", sent)
    acct, inputs, room = _book()
    loose = get_envelope_cfg().model_copy(update={"s20_limit_pct": 99.0})
    monkeypatch.setattr(cn, "get_envelope_cfg", lambda: loose)
    monkeypatch.setattr(
        eod, "_canary_book", lambda positions, account, today: ((room, inputs), _sizing())
    )
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert asyncio.run(eod._run_canaries_step([], acct, DAY)) == "fail"
    assert stab.canary_days(DAY) == [(DAY, "fail")]  # stored in live too, read by the gate
    sent.assert_not_called()

    def boom(positions, account, today):
        raise RuntimeError("no book")

    monkeypatch.setattr(eod, "_canary_book", boom)
    monkeypatch.setattr(Config, "is_live", property(lambda self: False))
    assert asyncio.run(eod._run_canaries_step([], acct, date(2026, 11, 20))) is None
    # review M1: a step that raised stores a failed day, so the gate cannot read older passes
    assert stab.canary_days(date(2026, 11, 20)) == [(date(2026, 11, 20), "fail")]


def test_a_step_that_raised_shuts_the_gate_over_ten_older_passes(monkeypatch) -> None:
    import asyncio
    from datetime import timedelta

    from src.engine.stabilisation import GateInputs, gate_state
    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    ok = [CanaryResult("s10", "pass", ("x",), ("x",))]
    for i in range(10, 0, -1):
        stab.save_canary_day(DAY - timedelta(days=i), ok)

    def boom(positions, account, today):
        raise RuntimeError("no book")

    monkeypatch.setattr(eod, "_canary_book", boom)
    assert asyncio.run(eod._run_canaries_step([], _account(), DAY)) is None
    outcomes = [o for _, o in stab.canary_days(DAY - timedelta(days=10))]
    assert outcomes[-1] == "fail" and len(outcomes) == 11
    state = gate_state(GateInputs("on", False, [], ["in"] * 13, outcomes))
    assert not state.open and "canary_failed" in state.reasons
    # and a storage failure on top of the step failure still never raises
    monkeypatch.setattr(stab, "save_canary_day", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert asyncio.run(eod._run_canaries_step([], _account(), DAY)) is None


def test_the_eod_builds_the_canary_book_from_its_own_inputs() -> None:
    """No patching: the stored-IV envelope and the sizing context as the EOD builds them, on a flat
    book with no price history (every beta is the flagged fallback). Switches read their defaults
    (off), so the two switch-gated canaries read ``off``; the rest pass."""
    import asyncio

    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    acct = _account()
    pair, sizing = eod._canary_book([], acct, DAY)
    assert pair is not None and pair[0].measured and sizing is not None
    assert asyncio.run(eod._run_canaries_step([], acct, DAY)) == "pass"
    assert stab.canary_days(DAY) == [(DAY, "pass")]
    from sqlalchemy import select

    from src.storage.db import session_scope
    from src.storage.models import CanaryDayRow

    with session_scope() as s:
        row = s.scalar(select(CanaryDayRow).where(CanaryDayRow.day == DAY))
        assert row is not None
        outcomes = {r["name"]: r["outcome"] for r in row.results}
    assert outcomes["group_cap"] == "off" and outcomes["stacking"] == "off"
    assert outcomes["s10"] == outcomes["s20"] == outcomes["sleeve"] == "pass"


def test_an_unbuildable_book_stores_a_failed_day(monkeypatch) -> None:
    import asyncio

    from src.orchestrator import eod_report as eod
    from src.storage import stabilisation as stab

    def broken(*a, **k):
        raise RuntimeError("no inputs")

    monkeypatch.setattr("src.analytics.shock_inputs.build_inputs", broken)
    monkeypatch.setattr("src.regime.context.build_sizing_context", broken)
    monkeypatch.setattr("src.notify.notices.send_notice", lambda *a, **k: _noop())
    assert asyncio.run(eod._run_canaries_step([], _account(), DAY)) == "fail"
    assert stab.canary_days(DAY) == [(DAY, "fail")]


async def _noop() -> bool:
    return True


def test_the_sleeve_canary_asks_the_rule_the_gate_asks(monkeypatch) -> None:
    """Review M6: the canary used to redo the arithmetic itself, so a gate that had stopped
    refusing an oversized sleeve lot would still have passed. Both now call one function."""
    from src.engine import canaries, regime_limits, risk_engine

    assert canaries.sleeve_cap_reason is regime_limits.sleeve_cap_reason
    assert risk_engine.sleeve_cap_reason is regime_limits.sleeve_cap_reason
    assert regime_limits.sleeve_cap_reason(2, 10_000.0, 30.0, 3) == "sleeve_cap"  # one lot fits
    assert regime_limits.sleeve_cap_reason(1, 10_000.0, 30.0, 3) is None
    assert regime_limits.sleeve_cap_reason(1, 0.0, 30.0, 3) == "sleeve_cap"
