"""Mastermind B2 Task 20: HP's units, its state and the hedge book's bridge / HP split (spec §10.7,
H13; plan rulings R-G4, R-G7)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common import hedge_view
from src.common.config import HedgeHpCfg, get_hedge_cfg
from src.storage import hp_state
from src.storage.hp_state import banked_units
from tests.test_hedge_book import hedge_candidate, seed_open_hedge

S = date(2026, 12, 1)


def test_one_unit_on_day_zero_and_one_more_every_thirty_days():
    assert banked_units(S, S, []) == 1
    assert banked_units(S, S + timedelta(days=29), []) == 1
    assert banked_units(S, S + timedelta(days=30), []) == 2
    assert banked_units(S, S + timedelta(days=60), []) == 3


def test_at_most_three_banked():
    assert banked_units(S, S + timedelta(days=365), []) == 3


def test_a_buy_spends_a_unit_and_the_bank_refills():
    assert banked_units(S, S, [S]) == 0
    assert banked_units(S, S + timedelta(days=30), [S]) == 1
    # day 100: three banked (days 0, 30, 60; day 90's accrual is lost at the cap), the buy takes
    # one; days 120, 150 and 180 bring it back to the cap
    assert banked_units(S, S + timedelta(days=100), [S + timedelta(days=100)]) == 2
    assert banked_units(S, S + timedelta(days=200), [S + timedelta(days=100)]) == 3


def test_spending_at_the_cap_makes_room_for_the_next_accrual():
    # full bank at day 60; buy on day 61; day 90 accrues back to 3
    assert banked_units(S, S + timedelta(days=61), [S + timedelta(days=61)]) == 2
    assert banked_units(S, S + timedelta(days=90), [S + timedelta(days=61)]) == 3


def test_accrual_alone_allows_thirteen_buys_in_a_year_so_the_gate_caps_twelve():
    # one buy every day it is possible: day 0 plus 12 accruals (R-G4: hp_year_cap stops the 13th)
    buys, d = [], S
    while d <= S + timedelta(days=364):
        if banked_units(S, d, buys) >= 1:
            buys.append(d)
        d += timedelta(days=1)
    assert len(buys) == 13


def test_before_the_start_is_zero_and_old_buys_ignored():
    assert banked_units(S, S - timedelta(days=1), []) == 0
    assert banked_units(S, S, [S - timedelta(days=5)]) == 1


def test_the_shipped_config_is_off_and_matches_the_spec_terms() -> None:
    hp = get_hedge_cfg().hp
    assert hp.enabled is False
    assert hp.instrument == "XND" and hp.unit_pct_nlv0 == 0.1
    assert (hp.accrual_days, hp.bank_max, hp.open_units_max, hp.session_buys_max) == (30, 3, 3, 1)
    assert hp.year_buys_max == 12 and hp.exit_dte == 21 and hp.dte_floor == 30
    assert hp.send_window_et == ("10:00", "10:30") and hp.amend_send_minutes == 30
    assert HedgeHpCfg.KEYS == tuple(HedgeHpCfg.model_fields)


def test_a_hedge_hp_key_the_class_does_not_list_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown key"):
        HedgeHpCfg(**{"unit_pct": 1})


# --- the state -------------------------------------------------------------------------------- #


def test_an_unstarted_hp_is_record_only(hedge_db) -> None:
    state = hp_state.get()
    assert state.started_on is None and state.record_only is True


def test_start_records_the_day_and_lifts_record_only(hedge_db) -> None:
    state = hp_state.start(S)
    assert state.started_on == S and state.record_only is False
    assert hp_state.get().started_on == S


def test_the_start_is_fixed_once(hedge_db) -> None:
    hp_state.start(S)
    again = hp_state.start(S + timedelta(days=9))
    assert again.started_on == S


def test_set_record_only_keeps_the_start_and_names_the_reason(hedge_db) -> None:
    hp_state.start(S)
    state = hp_state.set_record_only("loss_6_units")
    assert state.record_only is True and state.reason == "loss_6_units" and state.started_on == S
    assert state.set_at is not None


def test_reset_clears_record_only_and_keeps_the_start(hedge_db) -> None:
    hp_state.start(S)
    hp_state.set_record_only("trail_4_units")
    state = hp_state.reset()
    assert state.record_only is False and state.reason == "" and state.started_on == S


def test_reset_of_an_unstarted_hp_stays_record_only(hedge_db) -> None:
    state = hp_state.reset()
    assert state.started_on is None and state.record_only is True


def test_an_unreadable_state_reads_as_never_started(hedge_db) -> None:
    from src.storage.system_settings import set_setting

    set_setting(hp_state.HP_STATE_KEY, "{not json")
    state = hp_state.get()
    assert state.started_on is None and state.record_only is True
    set_setting(hp_state.HP_STATE_KEY, '{"started_on": "soon", "record_only": false}')
    assert hp_state.get().started_on is None and hp_state.get().record_only is True


def test_the_unit_is_a_tenth_of_a_percent_of_the_run_2_boundary() -> None:
    cfg = HedgeHpCfg()
    assert hp_state.unit_usd(cfg, 588_867.0) == pytest.approx(588.867)
    assert hp_state.unit_usd(HedgeHpCfg(nlv0_usd=650_000.0), 588_867.0) == pytest.approx(650.0)
    assert hp_state.unit_usd(cfg, None) == 0.0
    assert hp_state.unit_usd(cfg, 0.0) == 0.0


# --- the bridge and HP are told apart by the hedge id ------------------------------------------ #


def _hp_candidate(hedge_id: str = "hp20261202-a", **kw):
    return hedge_candidate(
        hedge_id, order_ref=f"hedge:claude:{hedge_id}", instrument="XND", con_id=9101, **kw
    )


def test_is_hp_reads_the_id_prefix() -> None:
    assert hedge_view.is_hp("hp20261202-a") and not hedge_view.is_hp("h20261118-a")


def test_the_bridge_reads_only_its_own_hedges(hedge_db) -> None:
    seed_open_hedge(hedge_candidate("h20261118-a", debit=6.0, contracts=2))
    seed_open_hedge(_hp_candidate(debit=2.0, contracts=1))
    ids = lambda **kw: {h.hedge_id for h in hedge_view.open_hedges(**kw) or []}  # noqa: E731
    assert ids(source="bridge") == {"h20261118-a"}
    assert ids(source="hp") == {"hp20261202-a"}
    assert ids() == ids(source="all") == {"h20261118-a", "hp20261202-a"}
    # every hedge leg is still a hedge leg for the clash rules and the QQQ route
    assert hedge_view.hedge_con_ids() == frozenset({9001, 9101})


def test_spend_splits_by_source_and_defaults_to_the_whole_book(hedge_db) -> None:
    seed_open_hedge(hedge_candidate("h20261118-a", debit=6.0, contracts=2))  # $1,200
    seed_open_hedge(_hp_candidate(debit=2.0, contracts=1))  # $200
    assert hedge_view.spend(source="bridge") == pytest.approx(1200.0)
    assert hedge_view.spend(source="hp") == pytest.approx(200.0)
    assert hedge_view.spend() == hedge_view.spend(source="all") == pytest.approx(1400.0)


def test_hp_buys_are_the_days_of_its_opening_orders(hedge_db) -> None:
    from src.hedge import store

    seed_open_hedge(_hp_candidate("hp20261202-a", debit=2.0, contracts=1))
    # a second order that was cancelled with no fill spent no unit
    cancelled = _hp_candidate("hp20261203-b", debit=2.0, contracts=1)
    oid = store.record_order(cancelled, limit_price=2.0)
    store.update_order(oid, state="cancelled")
    # a bridge order is not HP's
    seed_open_hedge(hedge_candidate("h20261118-a"))
    buys = hedge_view.hp_buys()
    assert buys is not None and len(buys) == 1
    assert buys[0] == datetime.now(UTC).astimezone(hedge_view._ET).date()


def test_the_hp_buys_of_an_empty_book_are_none_made(hedge_db) -> None:
    assert hedge_view.hp_buys() == []


# --- the operator's command -------------------------------------------------------------------- #


def test_the_cli_refuses_without_yes(hedge_db, capsys) -> None:
    from scripts import hp

    assert hp.main(["start"]) == 1
    assert hp_state.get().started_on is None
    assert "not written" in capsys.readouterr().out
    assert hp.main(["start", "--yes"]) == 0
    assert hp_state.get().started_on is not None
    assert hp.main(["stop"]) == 1 and hp_state.get().record_only is False
    assert hp.main(["stop", "--yes"]) == 0
    state = hp_state.get()
    assert state.record_only is True and state.reason == "operator"
    assert hp.main(["reset"]) == 1 and hp_state.get().record_only is True
    assert hp.main(["reset", "--yes"]) == 0 and hp_state.get().record_only is False
    from src.common.market_hours import today_et

    assert hp_state.get().window_from == today_et()  # the reset opened a new breaker window


def test_the_cli_show_prints_the_state_and_writes_nothing(hedge_db, capsys) -> None:
    from scripts import hp

    assert hp.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "never started" in out
    assert hp_state.get().started_on is None


# --- the menu and decision tables -------------------------------------------------------------- #


def test_a_menu_and_its_decisions_round_trip(hedge_db) -> None:
    from src.hedge import store

    items = [{"letter": "A", "item_key": "P240@20270115", "kind": "outright", "contracts": 1}]
    menu_id = store.record_hp_menu(
        session_date=date(2026, 12, 2),
        send_day=date(2026, 12, 3),
        instrument="xnd",
        spot=261.0,
        unit_usd=588.87,
        items=items,
    )
    got = store.load_hp_menu(date(2026, 12, 3))
    assert got is not None and got.id == menu_id and got.instrument == "XND"
    assert got.items == items and got.unit_usd == pytest.approx(588.87)
    assert store.load_hp_menu(date(2026, 12, 2)) is None
    # an empty menu is a row too: "no item fits a unit today"
    empty_id = store.record_hp_menu(
        session_date=date(2026, 12, 3),
        send_day=date(2026, 12, 4),
        instrument="XND",
        spot=261.0,
        unit_usd=588.87,
        items=[],
    )
    assert store.load_hp_menu(date(2026, 12, 4)).items == []  # type: ignore[union-attr]
    store.record_hp_decision(
        session_date=date(2026, 12, 3),
        menu_id=menu_id,
        letter="A",
        status="shadow",
        reasons=["hp_gate_shut", "hp_gate_shut", "hp_record_only"],
        vix_close=18.2,
    )
    store.record_hp_decision(
        session_date=date(2026, 12, 4), menu_id=empty_id, letter="N", status="no_buy"
    )
    decided = store.hp_decisions(menu_id=menu_id)
    assert [d.status for d in decided] == ["shadow"]
    assert decided[0].reasons == ["hp_gate_shut", "hp_record_only"]
    assert [d.letter for d in store.hp_decisions(since=date(2026, 12, 4))] == ["N"]


def test_the_window_opens_at_the_start_and_at_each_reset(hedge_db) -> None:
    """F4: the day the breaker's loss and trailing measures count from."""
    state = hp_state.start(S)
    assert state.window_from == S and state.window_start == S
    hp_state.set_record_only("loss_6_units")
    assert hp_state.get().window_from == S  # a stop keeps the window
    again = hp_state.reset(S + timedelta(days=40))
    assert again.started_on == S and again.window_from == S + timedelta(days=40)
    assert hp_state.get().window_start == S + timedelta(days=40)


def test_an_old_stored_state_without_a_window_reads_the_start(hedge_db) -> None:
    from src.storage.system_settings import set_setting

    set_setting(
        hp_state.HP_STATE_KEY,
        '{"started_on": "2026-12-01", "record_only": false, "reason": "", "set_at": null}',
    )
    state = hp_state.get()
    assert state.window_from is None and state.window_start == S
