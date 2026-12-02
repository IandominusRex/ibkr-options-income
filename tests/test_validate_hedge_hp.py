"""Mastermind B2 Task 23: ``validate_hedge`` for Claude's paper put budget (spec §10.7, H13, H14,
D29). The letter path ends here: a ``hedge:claude:`` order passes only with HP's own context, in
paper, with the P7 gate open, inside one fixed unit, and through every common check."""

from __future__ import annotations

import pytest

from src.common.schemas import HpContext
from tests.test_validate_hedge import cand, ctx, leg, reasons

UNIT = 650.0  # 0.1% of NLV0


def hp_cand(**kw):
    base = {
        "order_ref": "hedge:claude:hp1",
        "hedge_id": "hp1",
        "contracts": 1,
        "dte": 60,
        "instrument": "XND",  # hedge.hp.instrument: HP has one
    }
    base.update(kw)
    return cand(**base)


def hp_ctx(**kw):
    hp = {"p7_open": True, "record_only": False, "unit_usd": UNIT, "units_banked": 1}
    hp.update(kw.pop("hp", {}))
    return ctx(hp=HpContext(**hp), **kw)


def test_a_clean_hp_outright_and_vertical_pass() -> None:
    assert reasons(hp_cand(), hp_ctx()) == []
    assert reasons(hp_cand(short=leg("SELL", 500.0)), hp_ctx()) == []


def test_the_bridges_context_refuses_an_hp_ref_as_reserved() -> None:
    assert "hedge_claude_reserved" in reasons(hp_cand(), ctx())


def test_hp_is_refused_in_live_whatever_its_context() -> None:
    r = reasons(hp_cand(), hp_ctx(is_live=True))
    assert {"hedge_paper_only", "hedge_claude_live"} <= set(r)


def test_hp_waits_for_the_p7_gate_d29() -> None:
    assert "hp_gate_shut" in reasons(hp_cand(), hp_ctx(hp={"p7_open": False}))


@pytest.mark.parametrize(
    ("hp", "code"),
    [
        ({"record_only": True}, "hp_record_only"),
        ({"units_banked": 0}, "hp_no_unit"),
        ({"unit_usd": 0.0}, "hp_budget_unmeasured"),
        ({"open_at_cost": 1_400.0}, "hp_open_cap"),  # 1,400 + 600 > 3 x 650
        ({"buys_this_session": 1}, "hp_pace"),
        ({"buys_last_365": 12}, "hp_year_cap"),
    ],
)
def test_the_budget_terms(hp: dict, code: str) -> None:
    assert code in reasons(hp_cand(), hp_ctx(hp=hp))


def test_one_unit_is_the_most_a_buy_may_spend() -> None:
    assert "hp_spend" in reasons(hp_cand(contracts=2), hp_ctx())  # 1,200 > 650


@pytest.mark.parametrize("dte", [29, 91, None])
def test_the_dte_floor_and_ceiling(dte) -> None:
    assert "hp_dte" in reasons(hp_cand(dte=dte), hp_ctx())


@pytest.mark.parametrize("delta", [-0.05, -0.40, None])
def test_the_long_delta_band(delta) -> None:
    assert "hp_delta" in reasons(hp_cand(long=leg(delta=delta)), hp_ctx())


def test_a_quote_wider_than_ten_percent_is_refused() -> None:
    wide = leg(bid=5.0, ask=6.0)  # 18% of mid; the bridge's own 8% does not apply to HP
    assert "hp_quote_wide" in reasons(hp_cand(long=wide, debit=5.5), hp_ctx())
    ok = leg(bid=5.75, ask=6.25)  # 8.3%: over the bridge's bar, inside HP's
    r = reasons(hp_cand(long=ok, debit=6.0), hp_ctx())
    assert "hp_quote_wide" not in r and "hedge_quote_wide" not in r


def test_a_vertical_narrower_than_ten_percent_of_spot_is_refused() -> None:
    assert "hp_vertical_width" in reasons(hp_cand(short=leg("SELL", 520.0)), hp_ctx())


def test_hp_is_exempt_from_the_stress_block_but_not_from_halts() -> None:
    stressed = hp_ctx(vix_close=40.0)
    assert "hedge_stress_block" not in reasons(hp_cand(), stressed)
    assert "hedge_stress_block" in reasons(cand(), ctx(vix_close=40.0))  # the bridge still is
    assert "hedge_halted" in reasons(hp_cand(), hp_ctx(halted=True))
    assert "hedge_slow_breaker" in reasons(hp_cand(), hp_ctx(slow_breaker_tripped=True))


def test_hp_skips_the_bridges_windows_and_budget() -> None:
    r = reasons(hp_cand(dte=40), hp_ctx(nlv0=0.0, net_premium_spent=1e9))
    assert not {"hedge_dte_window", "hedge_budget_unmeasured", "hedge_budget_net"} & set(r)


def test_the_common_checks_still_bind_hp() -> None:
    assert "hedge_contract_clash" in reasons(hp_cand(), hp_ctx(other_books_con_ids=[9001]))
    assert "hedge_qqq_route" in reasons(hp_cand(), hp_ctx(wheel_underlyings=["XND"]))
    assert "hedge_delta_cap" in reasons(hp_cand(contracts=1), hp_ctx(book_beta_delta=10_000.0))
    assert "hedge_quote_stale" in reasons(hp_cand(long=leg(quoted_at=None)), hp_ctx())


def test_an_hp_close_needs_only_what_is_held() -> None:
    close = hp_cand(intent="close", closes="hp1", debit=-5.0)
    assert reasons(close, hp_ctx(held_contracts={"hp1": 1.0})) == []
    assert "hedge_close_exceeds_held" in reasons(close, hp_ctx())


def test_an_hp_buy_on_another_instrument_is_refused() -> None:
    """F11: HP has one instrument (``hedge.hp.instrument``); a candidate on another is not HP's."""
    assert "hp_instrument" in reasons(hp_cand(instrument="QQQ"), hp_ctx())
    assert "hp_instrument" not in reasons(hp_cand(), hp_ctx())


def test_an_hp_buy_carrying_a_roll_is_refused_and_still_meets_the_halt() -> None:
    """F11: HP has no rolls. A ``roll_of`` that made the candidate a self-funding roll would skip
    the halt and slow-breaker checks; the engine refuses it as ``hp_roll`` and runs them anyway."""
    rolled = hp_cand(roll_of="hp0", roll_proceeds=700.0, roll_contracts=1)
    assert rolled.self_funding_roll
    got = reasons(rolled, hp_ctx(halted=True, slow_breaker_tripped=True))
    assert "hp_roll" in got and "hedge_halted" in got and "hedge_slow_breaker" in got


def test_the_new_hp_reasons_are_not_shadow_reasons() -> None:
    from src.hedge.hp import shadow_or_refused

    assert shadow_or_refused(["hp_gate_shut", "hp_roll"]) == "refused"
    assert shadow_or_refused(["hp_gate_shut", "hp_instrument"]) == "refused"
