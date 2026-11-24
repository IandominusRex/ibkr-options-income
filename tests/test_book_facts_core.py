"""Mastermind B1 Task 6: book truth's pure core."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.common.schemas import AccountSnapshot, OptionRight, PositionSnapshot
from src.reporting.book_facts import (
    AccountInputs,
    EnvelopeRead,
    PolicyAnswer,
    ScoreboardRead,
    ShortMark,
    account_facts,
    committed_collateral,
    gross_nominal,
    name_facts,
    position_facts,
)
from src.storage.envelope_switches import ProtectionStatus

TODAY = date(2026, 11, 20)
AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


def _put(strike: float = 150.0, qty: float = -1.0, pnl: float | None = -181.59) -> PositionSnapshot:
    return PositionSnapshot(
        symbol="PLTR  261127P00150000",
        sec_type="OPT",
        position=qty,
        avg_cost=226.07,
        market_price=4.08,
        unrealized_pnl=pnl,
        right=OptionRight.PUT,
        strike=strike,
        expiry=date(2026, 11, 27),
        underlying="PLTR",
        con_id=932594859,
    )


def _facts(**kw):  # noqa: ANN003
    args = dict(
        today=TODAY,
        mark=ShortMark(AT, 151.0, 4.10, -0.42),
        close=149.0,
        stored_iv=0.55,
        atr=6.0,
        answer=None,
    )
    args.update(kw)
    return {f.key.rsplit(".", 1)[1]: f for f in position_facts(_put(), **args)}


def test_unrealised_is_a_share_of_the_credit() -> None:
    f = _facts()["pnl"]
    assert f.text == "PLTR Nov 27 150P x1: unrealised -$182 (-80% of the $226 credit)"


def test_distance_uses_the_live_spot_and_atr() -> None:
    f = _facts()["distance"]
    assert f.text == "PLTR Nov 27 150P: spot $151.00 (live), OTM by $1.00 (+0.7%, +0.2 ATR), DTE 7"


def test_the_close_stands_in_without_a_live_mark_and_says_so() -> None:
    f = _facts(mark=None)["distance"]
    assert "spot $149.00 (close), ITM by $1.00" in f.text


def test_assignment_cost_and_extrinsic() -> None:
    facts = _facts()
    assert facts["assign_cost"].text == (
        "PLTR Nov 27 150P: if assigned at today's price, -$100 in favour of the account"
    )
    assert facts["extrinsic"].text == "PLTR Nov 27 150P: extrinsic left $410 (mid $4.10)"


def test_prob_otm_is_n_d2_from_the_shorts_own_iv() -> None:
    f = _facts()["odds"]
    assert f.text.startswith("PLTR Nov 27 150P: delta -0.42, prob_otm 0.5")
    assert "[N(d2), implied from mid" in f.text and f.text.endswith("(neither is P(assignment))")


def test_stored_iv_is_used_and_named_when_the_mid_cannot_be_inverted() -> None:
    f = _facts(mark=ShortMark(AT, 140.0, 5.0, None))["odds"]  # mid under intrinsic
    assert "stored IV 55%" in f.text


def test_unknowns_are_left_out_never_zero() -> None:
    facts = _facts(mark=None, close=None, stored_iv=None, atr=None)
    assert set(facts) == {"pnl"}
    facts = {
        f.key: f
        for f in position_facts(
            _put(pnl=None),
            today=TODAY,
            mark=None,
            close=None,
            stored_iv=None,
            atr=None,
            answer=None,
        )
    }
    assert facts == {}


def test_the_policys_answer_is_shown_with_its_source() -> None:
    a = PolicyAnswer(AT, "none", "no_trigger", "mark")
    assert _facts(answer=a)["policy"].text == (
        "PLTR Nov 27 150P: roll policy says none (no_trigger; mark 15:00Z)"
    )


def test_name_lines_and_exposure() -> None:
    stock = PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        unrealized_pnl=-900.0,
        underlying="PLTR",
    )
    lines = {f.key: f.text for f in name_facts("PLTR", [stock, _put()], spot=151.0, basis=157.5)}
    assert lines["name.PLTR.shares"] == (
        "PLTR: 100 shares, wheel-adjusted basis $157.50, unrealised -$900"
    )
    assert lines["name.PLTR.exposure"] == (
        "PLTR: 1 open short(s); exposure if every put is assigned $30,100"
    )


def test_collateral_and_gross() -> None:
    stock = PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        underlying="PLTR",
    )
    assert committed_collateral([stock, _put(qty=-2.0)]) == pytest.approx(30_000.0)
    assert gross_nominal([stock, _put(qty=-2.0)], {}) == pytest.approx(45_100.0)


# ---------------------------------------------------------------- the account lines


def _env(**kw) -> EnvelopeRead:  # noqa: ANN003
    args = dict(
        captured_at=datetime(2026, 11, 20, 14, 58, tzinfo=UTC),
        s10=11.2,
        s20=21.0,
        g10=9.0,
        p20=15.0,
        t20=12.0,
        s_smh=8.0,
        s10_net=9.0,
        s20_net=18.0,
        g10_net=8.0,
        p20_net=13.0,
        t20_net=10.0,
        s_smh_net=7.0,
        uew=0.62,
        s10_limit=15.0,
        s20_limit=30.0,
        uew_limit=0.9,
        cash_after_itm=410_000.0,
        nlv=588_727.0,
        enforce="on",
    )
    args.update(kw)
    return EnvelopeRead(**args)


def _score() -> ScoreboardRead:
    return ScoreboardRead(
        return_pct=-1.2,
        bench_return_pct=0.8,
        excess_pct=-2.0,
        beta20=0.71,
        beta60=None,
        drawdown_pct=3.4,
        bench_drawdown_pct=2.1,
        mandate_state="in",
        mandate_leg=None,
    )


def _inputs(**kw) -> AccountInputs:  # noqa: ANN003
    stock = PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        underlying="PLTR",
    )
    args = dict(
        account=AccountSnapshot(
            account="TEST",
            net_liquidation=588_727.0,
            total_cash=450_000.0,
            buying_power=900_000.0,
            maintenance_margin=50_000.0,
            excess_liquidity=470_000.0,
        ),
        positions=(stock, _put()),
        spots={"PLTR": 151.0},
        envelope=_env(),
        scenario_pct={"-5": 3.1, "+5": -2.4},
        drawdown_3s=2.5,
        drawdown_slow=4.0,
        halted=False,
        halt_source="",
        slow_tripped=False,
        sectors={"PLTR": "Technology"},
        tech_linked=frozenset({"PLTR"}),
        sleeve_switch="record",
        les_value=0.0,
        hedge_line="none open",
        scoreboard=_score(),
        protections=(ProtectionStatus("envelope enforce", "on", None, None),),
        gate_open=False,
        gate_reasons=("canary_red",),
        manual_s10_points=0.4,
        budget_points=5.0,
    )
    args.update(kw)
    return AccountInputs(**args)


_R_B5_ORDER = [
    "account.nlv",
    "account.cash",
    "account.cushion",
    "account.cash_after_itm",
    "account.collateral",
    "account.deployable",
    "account.gross",
    "account.uew",
    "account.s10",
    "account.s20",
    "account.g10",
    "account.p20",
    "account.t20",
    "account.s_smh",
    "account.headroom",
    "account.sleeve",
    "account.drawdown",
    "account.concentration",
    "account.scenario",
    "account.hedge",
    "score.return",
    "score.beta",
    "score.drawdown",
    "score.mandate",
    "protections",
    "gate.p7",
    "budget.discretionary",
]


def test_account_lines_follow_r_b5_order() -> None:
    facts = account_facts(_inputs())
    assert [f.key for f in facts] == _R_B5_ORDER
    by_key = {f.key: f for f in facts}
    assert by_key["account.nlv"].text == "NLV $588,727"
    assert by_key["account.collateral"].text == "committed put collateral $15,000"
    assert by_key["account.deployable"].values == (435_000.0,)
    assert by_key["account.s10"].text.endswith("(envelope 14:58Z)")
    assert by_key["account.scenario"].text.endswith("[stored IV]")
    assert by_key["budget.discretionary"].text == "discretionary budget: 0.4 of 5 S10 points used"
    # every line carries the numbers it shows, for grounding
    words_only = {"account.hedge", "score.mandate", "protections", "gate.p7"}
    assert all(f.values for f in facts if f.key not in words_only)


def test_unknown_account_inputs_leave_their_line_out() -> None:
    keys = {f.key for f in account_facts(_inputs(envelope=None, scoreboard=None))}
    assert not keys & {
        "account.cash_after_itm",
        "account.uew",
        "account.s10",
        "account.s20",
        "account.g10",
        "account.p20",
        "account.t20",
        "account.s_smh",
        "account.headroom",
        "score.return",
        "score.beta",
        "score.drawdown",
        "score.mandate",
    }
    assert {"account.nlv", "account.collateral", "account.drawdown", "gate.p7"} <= keys
    more = {
        f.key
        for f in account_facts(_inputs(manual_s10_points=None, scenario_pct={}, les_value=None))
    }
    assert "budget.discretionary" not in more
    scenario = {f.key: f.text for f in account_facts(_inputs(scenario_pct={}))}["account.scenario"]
    assert "+5%" not in scenario and "-5%" not in scenario and "-10%" in scenario


def test_headroom_is_the_limit_less_s10() -> None:
    by_key = {f.key: f for f in account_facts(_inputs())}
    assert "3.8 points under L(t)" in by_key["account.headroom"].text
    over = {f.key: f for f in account_facts(_inputs(envelope=_env(s10=16.5)))}
    assert "1.5 points over L(t)" in over["account.headroom"].text


def test_the_gate_line_names_its_reasons() -> None:
    by_key = {f.key: f.text for f in account_facts(_inputs())}
    assert by_key["gate.p7"] == "P7 gate: shut (canary_red)"
    opened = {f.key: f.text for f in account_facts(_inputs(gate_open=True, gate_reasons=()))}
    assert opened["gate.p7"] == "P7 gate: open"


def test_the_breaker_state_and_concentration_are_stated() -> None:
    by_key = {f.key: f.text for f in account_facts(_inputs(halted=True, halt_source="breaker"))}
    assert "breaker halted by breaker" in by_key["account.drawdown"]
    assert by_key["account.concentration"].endswith("tech-linked group 5.1%")
    assert "top names PLTR 5.1%" in by_key["account.concentration"]
    assert "sectors Technology 5.1%" in by_key["account.concentration"]
