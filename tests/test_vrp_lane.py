"""The robust-RV premium lane's rules and record (week review W-16; paper only, ships `record`).

Tasks 10-11 build the pure pieces: the typed block, the lane's rules (`src/engine/vrp_lane.py`)
and its record (`src/storage/vrp_lane.py`); the first half of this file pins what each piece says
on its own. Task 12 wires the lane into the generator, both Rules-Engine gates, the record-mode
recorder and the card: the second half (from "the lane in the generator and the gate") pins that.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.config import (
    Config,
    VrpLaneCfg,
    get_config,
    get_vrp_lane_cfg,
    vrp_lane_configured_on,
)
from src.common.market_hours import today_et
from src.common.schemas import (
    MarketRegime,
    OptionRight,
    OrderState,
    PositionSnapshot,
    Strategy,
    TradeCandidate,
    VrpLaneNote,
)
from src.engine import vrp_lane
from src.storage import vrp_lane as store
from src.storage.db import session_scope
from src.storage.models import OrderRow
from tests.test_engine import _candidate

LANE = {"mode": "on", "start_date": None}
_EXPIRY = date.today() + timedelta(days=14)
_NET_LIQ = 500_000.0
_DAY = date(2026, 12, 23)


def set_lane(monkeypatch, **overrides) -> None:
    """Replace the lane block in the loaded risk limits (the example file's, plus *overrides*)."""
    cfg = get_config()
    income = {**cfg.risk.get("income", {}), "vrp_lane": {**LANE, **overrides}}
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "income": income})


def open_gate(monkeypatch, is_open: bool = True) -> None:
    monkeypatch.setattr("src.storage.stabilisation.gate_open", lambda today=None: is_open)


def lane_cand(**update) -> TradeCandidate:
    """A one-contract AAPL put that clears every lane floor (a 3.3% market, delta 0.22)."""
    base = {
        "delta": -0.22,
        "iv_rank": 40.0,
        "quote_bid": 2.95,
        "quote_ask": 3.05,
        "vrp_lane": VrpLaneNote(rv_star=25.0, min_credit=2.5, iv_rv_star=0.95, delta_max=0.25),
    }
    base.update(update)
    return _candidate(underlying=base.pop("underlying", "AAPL"), collateral=15_000.0).model_copy(
        update=base
    )


def qualifies(cand: TradeCandidate | None = None, **kw) -> str | None:
    cfg = kw.pop("cfg", VrpLaneCfg())
    args = {"leverage": 1, "regime": "normal", "net_liq": _NET_LIQ}
    args.update(kw)
    return vrp_lane.qualifies(cand or lane_cand(), cfg=cfg, **args)


# --------------------------------------------------------------------------- #
# the typed block and the mode
# --------------------------------------------------------------------------- #


def test_the_low_delta_list_has_its_own_band_below_the_ordinary_floor():
    """Review I-3 (operator ruling 2026-12-23): the ordinary put band starts at ``delta_min`` plus
    the R2 edge margin (0.215 IBKR / 0.225 other), above ``delta_max_low`` (0.20), so the low-delta
    list could never open a lot. It now has its own floor, ``delta_min_low`` (0.15), plus the same
    margin: 0.165-0.20 on an IBKR delta, 0.175-0.20 otherwise, a band wholly under the ordinary one."""
    from src.strategies._evaluation import delta_margin, margin_band

    csp = get_config().risk["cash_secured_put"]
    lane = VrpLaneCfg()
    assert lane.delta_min_low == 0.15 and lane.delta_max_low == 0.20
    for source, want in (("ibkr", 0.165), ("black_scholes", 0.175), ("yahoo", 0.175)):
        lo, _ = margin_band(csp["delta_min"], csp["delta_max"], delta_margin(source, csp))
        assert lo > lane.delta_max_low  # the ordinary band and the lane's never overlap
        assert vrp_lane.low_delta_band(lane, "NVDA", source) == (want, 0.20)
    # only the low-delta list has one: the main list and any other name have no lane band
    assert vrp_lane.low_delta_band(lane, "AAPL", "ibkr") is None
    assert vrp_lane.low_delta_band(lane, "HOOD", "ibkr") is None
    assert vrp_lane.low_delta_band(lane, "nvda", "ibkr") == (0.165, 0.20)
    assert vrp_lane.waivable("NVDA", lane) == vrp_lane.LANE_WAIVABLE | {"delta_out_of_range"}
    assert vrp_lane.waivable("AAPL", lane) == vrp_lane.LANE_WAIVABLE


def test_the_lane_ships_in_record(monkeypatch):
    cfg = get_vrp_lane_cfg()  # the example file's block
    assert cfg.mode == "record"
    assert cfg.start_date == date(2026, 12, 23)
    assert cfg.names == ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "V", "BAC", "QQQ", "MAGS"]
    assert cfg.names_low_delta == ["NVDA", "AVGO", "CRWD", "VST", "PLTR"]
    assert (cfg.delta_max, cfg.delta_max_low, cfg.max_spread_pct) == (0.25, 0.20, 6.0)
    open_gate(monkeypatch)
    assert vrp_lane.effective_mode(_DAY) == "record"
    # the code default, with no block at all, is the same
    c = get_config()
    monkeypatch.setattr(c, "risk", {**c.risk, "income": {"min_roc_pct": 0.15}})
    assert get_vrp_lane_cfg().mode == "record" and get_vrp_lane_cfg().start_date is None


def test_live_mode_has_no_lane(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch)
    assert vrp_lane.effective_mode(_DAY) == "on"
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert vrp_lane.settings() is None
    assert vrp_lane.effective_mode(_DAY) == "off"


def test_the_lane_waits_for_its_start_date(monkeypatch):
    set_lane(monkeypatch, start_date=(today_et() + timedelta(days=1)).isoformat())
    open_gate(monkeypatch)
    assert vrp_lane.effective_mode(today_et()) == "off"
    assert vrp_lane.effective_mode(today_et() + timedelta(days=1)) == "on"


def test_mode_off_is_off(monkeypatch):
    set_lane(monkeypatch, mode="off")
    open_gate(monkeypatch)
    assert vrp_lane.effective_mode(_DAY) == "off"


def test_a_yaml_boolean_mode_reads_as_on_and_off(monkeypatch):
    # PyYAML reads an unquoted `on` / `off` as a boolean.
    assert VrpLaneCfg(mode=True).mode == "on"
    assert VrpLaneCfg(mode=False).mode == "off"
    set_lane(monkeypatch, mode=True)
    assert vrp_lane_configured_on() is True


def test_a_shut_gate_keeps_the_lane_in_record(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch, False)
    assert vrp_lane.effective_mode(_DAY) == "record"
    open_gate(monkeypatch, True)
    assert vrp_lane.effective_mode(_DAY) == "on"


def test_a_killed_lane_is_in_record(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch)
    store.trip("vrp_lane_loss")
    assert store.killed() == "vrp_lane_loss"
    assert vrp_lane.effective_mode(_DAY) == "record"
    store.reset()
    assert store.killed() is None
    assert vrp_lane.effective_mode(_DAY) == "on"
    assert store.last_reset() == today_et()


def test_an_unreadable_kill_record_reads_tripped(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch)

    def boom(key):
        raise RuntimeError("database is locked")

    monkeypatch.setattr("src.storage.vrp_lane.get_setting_strict", boom)
    assert store.killed() == "unreadable"
    assert vrp_lane.effective_mode(_DAY) == "record"


def test_a_mistyped_block_switches_only_the_lane_off(monkeypatch):
    set_lane(monkeypatch, max_per_day=3)  # the key is max_new_per_day
    open_gate(monkeypatch)
    assert vrp_lane.settings() is None
    assert vrp_lane.effective_mode(_DAY) == "off"
    assert "max_per_day" in (vrp_lane.config_error() or "")
    # a block that still says `on` counts as configured on, so the trial keeps yielding (R-9)
    assert vrp_lane_configured_on() is True
    set_lane(monkeypatch, mode="record", max_per_day=3)
    assert vrp_lane_configured_on() is False


def test_a_block_that_is_not_a_mapping_never_raises_the_on_check(monkeypatch):
    c = get_config()
    monkeypatch.setattr(c, "risk", {**c.risk, "income": {"vrp_lane": "on"}})
    assert vrp_lane_configured_on() is False
    assert vrp_lane.settings() is None
    assert vrp_lane.config_error() is not None


@pytest.mark.parametrize(
    "bad",
    [
        {"names": ["AAPL"], "names_low_delta": ["AAPL"]},
        {"rv_windows": [20, 60]},
        {"rv_windows": [20, 60, 120, 250]},
        {"rv_windows": [20, 0, 120]},
        {"contracts": 3},
        {"delta_min_low": 0.0},
        {"delta_min_low": 0.20},  # not under delta_max_low
        {"delta_min_low": 0.25, "delta_max_low": 0.20},
        {"max_open_collateral_pct": 45},
        {"min_credit_ratio": 1.2},
        {"regime_max": "calm"},
    ],
)
def test_a_bad_value_does_not_load(bad):
    with pytest.raises(ValueError):
        VrpLaneCfg(**bad)


def test_names_are_upper_cased():
    assert VrpLaneCfg(names=["aapl", " msft "], names_low_delta=["nvda"]).names == ["AAPL", "MSFT"]


def test_the_keys_name_every_field():
    assert set(VrpLaneCfg.KEYS) == set(VrpLaneCfg.model_fields)


# --------------------------------------------------------------------------- #
# what qualifies
# --------------------------------------------------------------------------- #


def test_qualifies_on_a_lane_name_inside_every_floor():
    assert qualifies() is None
    # a low-delta name at 0.20 and a lane put at exactly 0.25 are inside
    assert qualifies(lane_cand(underlying="NVDA", delta=-0.20)) is None
    assert qualifies(lane_cand(delta=-0.25)) is None
    # the sizer may give fewer contracts than the lane's one, never more
    assert qualifies(cfg=VrpLaneCfg(contracts=2)) is None


def test_qualifies_refuses_hood():
    assert qualifies(lane_cand(underlying="HOOD")) is not None


def test_qualifies_refuses_a_leveraged_etf():
    assert qualifies(leverage=3) is not None
    assert qualifies(lane_cand(underlying="TQQQ")) is not None


def test_qualifies_refuses_a_roll():
    cand = _candidate(strategy=Strategy.ROLL, collateral=15_000.0).model_copy(
        update={
            "delta": -0.22,
            "iv_rank": 40.0,
            "quote_bid": 2.95,
            "quote_ask": 3.05,
            "vrp_lane": lane_cand().vrp_lane,
        }
    )
    assert cand.roll_from is not None
    assert qualifies(cand) is not None


def test_qualifies_refuses_a_covered_call():
    cand = lane_cand(strategy=Strategy.COVERED_CALL, right=OptionRight.CALL)
    assert qualifies(cand) is not None


def test_qualifies_refuses_delta_0_21_on_a_low_delta_name():
    assert qualifies(lane_cand(underlying="NVDA", delta=-0.21)) is not None


@pytest.mark.parametrize(
    "delta, source, ok",
    [
        (-0.17, "ibkr", True),
        (-0.165, "ibkr", True),  # exactly the floor plus the IBKR margin
        (-0.20, "ibkr", True),
        (-0.164, "ibkr", False),
        (-0.15, "ibkr", False),  # the bare floor: the margin keeps the card inside it
        (-0.201, "ibkr", False),
        (-0.17, "black_scholes", False),  # a non-IBKR delta needs 0.025: floor 0.175
        (-0.175, "black_scholes", True),
        (0.17, "ibkr", True),  # the sign is the broker's convention
    ],
)
def test_qualifies_holds_a_low_delta_name_to_its_own_band(delta, source, ok):
    cand = lane_cand(underlying="NVDA", delta=delta, greeks_source=source)
    assert (qualifies(cand) is None) is ok


def test_qualifies_gives_the_main_list_no_floor():
    # the main list keeps its 0.25 cap and no lane floor (its ordinary band is the engine's)
    assert qualifies(lane_cand(delta=-0.17)) is None


def test_qualifies_refuses_delta_0_26():
    assert qualifies(lane_cand(delta=-0.26)) is not None


def test_qualifies_refuses_a_missing_delta():
    assert qualifies(lane_cand(delta=None)) is not None


def test_qualifies_refuses_premium_under_0_85_bs():
    # the note's floor is the sizer's 0.85 x BS at RV*; a credit under it fails
    assert qualifies(lane_cand(premium=2.49)) is not None
    assert qualifies(lane_cand(premium=2.5)) is None


def test_qualifies_refuses_iv_rv_star_0_79():
    note = VrpLaneNote(rv_star=25.0, min_credit=2.5, iv_rv_star=0.79, delta_max=0.25)
    assert qualifies(lane_cand(vrp_lane=note)) is not None


def test_qualifies_refuses_iv_rank_19():
    assert qualifies(lane_cand(iv_rank=19.0)) is not None
    assert qualifies(lane_cand(iv_rank=20.0)) is None


def test_qualifies_refuses_a_missing_iv_rank():
    assert qualifies(lane_cand(iv_rank=None)) is not None


def test_qualifies_refuses_a_missing_lane_note():
    assert qualifies(lane_cand(vrp_lane=None)) is not None


def test_qualifies_refuses_stressed_regime():
    assert qualifies(regime="cautious") is None
    assert qualifies(regime="stressed") is not None
    assert qualifies(regime=MarketRegime.CRISIS) is not None
    assert qualifies(regime=None) is not None
    assert qualifies(regime="unheard-of") is not None


def test_qualifies_refuses_spread_6_1():
    # 2.95 x 3.05 is 3.3%; 2.91 x 3.09 is exactly 6.0%, 2.90 x 3.08 is 6.02% and 2.89 x 3.10 7.0%
    assert qualifies(lane_cand(quote_bid=2.91, quote_ask=3.09)) is None
    assert qualifies(lane_cand(quote_bid=2.90, quote_ask=3.08)) is not None
    assert qualifies(lane_cand(quote_bid=2.89, quote_ask=3.1)) is not None
    assert qualifies(lane_cand(quote_bid=None, quote_ask=3.05)) is not None
    assert qualifies(lane_cand(quote_bid=None, quote_ask=None)) is not None


def test_qualifies_refuses_a_lot_over_8pct_of_nlv():
    # $15,000 collateral: 8% of $187,500 is exactly $15,000
    assert qualifies(net_liq=187_500.0) is None
    assert qualifies(net_liq=180_000.0) is not None
    assert qualifies(net_liq=None) is not None
    assert qualifies(net_liq=0.0) is not None


def test_qualifies_refuses_two_contracts():
    assert qualifies(lane_cand(contracts=2)) is not None
    assert qualifies(lane_cand(contracts=0)) is not None


# --------------------------------------------------------------------------- #
# covers and room
# --------------------------------------------------------------------------- #


def covers(reasons, cand=None, **kw) -> bool:
    args = {"leverage": 1, "regime": "normal", "net_liq": _NET_LIQ, "day": _DAY}
    args.update(kw)
    return vrp_lane.covers(cand or lane_cand(), reasons, **args)


def test_covers_only_the_three_premium_reasons(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch)
    assert covers(["premium_below_fair_value"])
    assert covers(["iv_rv_below_minimum"])
    assert covers(["iv_rank_below_minimum"])
    assert covers(["premium_below_fair_value", "iv_rv_below_minimum", "iv_rank_below_minimum"])
    assert not covers(["premium_below_fair_value", "delta_out_of_range"])
    assert not covers(["delta_out_of_range"])
    assert not covers([])
    assert vrp_lane.LANE_WAIVABLE == {
        "premium_below_fair_value",
        "iv_rv_below_minimum",
        "iv_rank_below_minimum",
    }


def test_covers_waives_delta_out_of_range_only_for_a_low_delta_lot_inside_the_lane_band(
    monkeypatch,
):
    set_lane(monkeypatch)
    open_gate(monkeypatch)
    low = lane_cand(underlying="NVDA", delta=-0.17)
    assert covers(["delta_out_of_range"], low)
    assert covers(["delta_out_of_range", "premium_below_fair_value"], low)
    # nothing else is waived with it
    assert not covers(["delta_out_of_range", "dte_out_of_range"], low)
    assert not covers(["delta_out_of_range", "illiquid_spread_wide"], low)
    # below the lane floor, above the cap and on a non-IBKR delta under 0.175: not waived
    assert not covers(["delta_out_of_range"], lane_cand(underlying="NVDA", delta=-0.16))
    assert not covers(["delta_out_of_range"], lane_cand(underlying="NVDA", delta=-0.21))
    bs = lane_cand(underlying="NVDA", delta=-0.17, greeks_source="black_scholes")
    assert not covers(["delta_out_of_range"], bs)
    # the 0.25-cap list and a name on no list never get it
    assert not covers(["delta_out_of_range"], lane_cand(delta=-0.17))
    assert not covers(["delta_out_of_range"], lane_cand(underlying="HOOD", delta=-0.17))
    # a premium waiver on a low-delta name is unchanged
    assert covers(["premium_below_fair_value"], lane_cand(underlying="NVDA", delta=-0.19))


def test_covers_nothing_unless_the_lane_is_on(monkeypatch):
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    assert not covers(["premium_below_fair_value"])
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch, False)
    assert not covers(["premium_below_fair_value"])
    open_gate(monkeypatch)
    store.trip("vrp_lane_loss")
    assert not covers(["premium_below_fair_value"])


def test_covers_nothing_for_a_lot_that_does_not_qualify(monkeypatch):
    set_lane(monkeypatch)
    open_gate(monkeypatch)
    assert not covers(["premium_below_fair_value"], lane_cand(underlying="HOOD"))
    assert not covers(["premium_below_fair_value"], regime="stressed")


def test_room_caps_three_a_day_one_per_name_and_20pct_open(monkeypatch):
    set_lane(monkeypatch)

    def room(**kw) -> bool:
        args = {
            "used_today": 0,
            "open_usd": 0.0,
            "open_on_name": 0,
            "new_usd": 15_000.0,
            "net_liq": _NET_LIQ,
        }
        args.update(kw)
        return vrp_lane.has_room(**args)

    assert room()
    assert room(used_today=2)
    assert not room(used_today=3)
    assert not room(open_on_name=1)
    # 20% of $500k is $100k
    assert room(open_usd=85_000.0)
    assert not room(open_usd=85_001.0)
    set_lane(monkeypatch, max_per_day=3)  # a mistyped block has no room
    assert not room()


# --------------------------------------------------------------------------- #
# the kill
# --------------------------------------------------------------------------- #


def kill(realised, marked=0.0, net_liq=_NET_LIQ) -> list[str]:
    return vrp_lane.kill_reasons(
        realised_usd=realised, marked_usd=marked, net_liq=net_liq, cfg=VrpLaneCfg()
    )


def test_kill_on_a_0_4pct_loss():
    # 0.4% of $500k is $2,000, realised plus marked
    assert kill([-1_000.0], marked=-999.0) == []
    assert kill([-1_000.0], marked=-1_000.0) == ["vrp_lane_loss"]
    assert kill([500.0, -2_600.0]) == ["vrp_lane_loss"]
    assert kill([], marked=-2_500.0) == ["vrp_lane_loss"]
    # a gain elsewhere in the lane offsets the loss
    assert kill([3_000.0, -2_500.0], marked=-1_000.0) == []
    # a net liquidation that cannot size the bound trips (fail closed)
    assert kill([-1.0], net_liq=0.0) == ["vrp_lane_loss"]


def test_kill_on_a_negative_mean_after_20_lots():
    assert kill([-10.0] * 19) == []  # 19 lots: too few to say
    assert kill([-10.0] * 20) == ["vrp_lane_mean_negative"]
    assert kill([-10.0] * 10 + [10.0] * 10) == []  # a zero mean is not negative
    assert kill([50.0] * 19 + [-1_000.0]) == ["vrp_lane_mean_negative"]
    # both legs
    assert kill([-150.0] * 20) == ["vrp_lane_loss", "vrp_lane_mean_negative"]


# --------------------------------------------------------------------------- #
# the record
# --------------------------------------------------------------------------- #


def seed_order(
    cid: str = "old",
    *,
    state: OrderState = OrderState.FILLED,
    filled: float = 1.0,
    underlying: str = "MSFT",
    strike: float = 150.0,
    expiry: date = _EXPIRY,
    days_ago: int = 0,
    lane: bool = True,
    close_reason: str | None = None,
    contracts: int = 1,
) -> None:
    when = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago)
    snap = {
        "strategy": Strategy.CASH_SECURED_PUT.value,
        "underlying": underlying,
        "strike": strike,
        "expiry": expiry.isoformat(),
        "contracts": contracts,
        "vrp_lane": (
            {"rv_star": 25.0, "min_credit": 2.5, "iv_rv_star": 0.95, "delta_max": 0.25}
            if lane
            else None
        ),
    }
    with session_scope() as s:
        s.add(
            OrderRow(
                candidate_id=cid,
                state=state,
                filled_qty=filled,
                close_reason=close_reason,
                created_at=when,
                snapshot=snap,
            )
        )


def short_put(underlying: str, strike: float, expiry: date = _EXPIRY, qty: float = -1.0):
    return PositionSnapshot(
        symbol=f"{underlying} P",
        sec_type="OPT",
        position=qty,
        avg_cost=1.0,
        right=OptionRight.PUT,
        strike=strike,
        expiry=expiry,
        underlying=underlying,
    )


def test_lane_book_counts_working_and_held_lots_and_frees_a_dead_order():
    seed_order("working", state=OrderState.SUBMITTED, filled=0.0, underlying="AAPL", strike=100.0)
    seed_order("held", state=OrderState.FILLED, filled=1.0, underlying="MSFT", strike=150.0)
    seed_order("closed", state=OrderState.FILLED, filled=1.0, underlying="BAC", strike=40.0)
    seed_order("dead", state=OrderState.CANCELLED, filled=0.0, underlying="V", strike=300.0)
    seed_order("ordinary", underlying="META", strike=500.0, lane=False)
    seed_order("closeout", underlying="QQQ", strike=400.0, close_reason="profit_take")
    book = store.lane_book([short_put("MSFT", 150.0)], today_et())
    assert book is not None
    # the working AAPL lot ($10k) and the held MSFT lot ($15k); BAC no longer held, V never filled
    assert book.used_today == 3  # working, held and the closed-out fill were all sent today
    assert book.open_usd == pytest.approx(25_000.0)
    assert dict(book.open_by_name) == {"AAPL": 1, "MSFT": 1}


def test_lane_book_ignores_an_expired_stale_working_row_and_yesterdays_day_count():
    seed_order(
        "stale",
        state=OrderState.SUBMITTED,
        filled=0.0,
        expiry=date.today() - timedelta(days=3),
        days_ago=6,
    )
    seed_order("last_week", state=OrderState.FILLED, days_ago=6, underlying="MSFT", strike=150.0)
    book = store.lane_book([short_put("MSFT", 150.0)], today_et())
    assert book is not None
    assert book.used_today == 0
    assert book.open_usd == pytest.approx(15_000.0)
    assert dict(book.open_by_name) == {"MSFT": 1}


def test_lane_book_at_send_time_does_not_count_a_queued_order_against_itself():
    seed_order("t1", state=OrderState.QUEUED, filled=0.0, underlying="AAPL")
    own = store.lane_book([], today_et(), sending={"t1"})
    assert own is not None and own.used_today == 0 and own.open_usd == 0.0
    other = store.lane_book([], today_et())
    assert other is not None and other.used_today == 1


def test_an_unreadable_lane_record_is_none(monkeypatch):
    def boom():
        raise RuntimeError("database is locked")

    monkeypatch.setattr("src.storage.vrp_lane.session_scope", boom)
    assert store.lane_book([], today_et()) is None


def test_lane_order_ids_are_the_filled_lane_orders_since_a_day():
    seed_order("a", filled=1.0, days_ago=0)
    seed_order("b", filled=1.0, days_ago=10)
    seed_order("c", filled=0.0, state=OrderState.CANCELLED)
    seed_order("d", lane=False)
    seed_order("e", close_reason="profit_take")
    assert store.lane_order_ids(today_et() - timedelta(days=3)) == ["a"]
    assert store.lane_order_ids(today_et() - timedelta(days=30)) == ["b", "a"]


def test_a_second_trip_keeps_the_first_reason():
    store.trip("vrp_lane_loss")
    store.trip("vrp_lane_mean_negative")
    assert store.killed() == "vrp_lane_loss"
    store.reset()
    assert store.killed() is None


def test_the_startup_check_says_a_mistyped_lane_block_is_off(monkeypatch):
    import asyncio

    from src.execution.approval import check_sizing_config_at_startup

    sent: list[str] = []

    class _Bot:
        async def send_message(self, *, chat_id: str, text: str) -> None:
            sent.append(text)

    assert asyncio.run(check_sizing_config_at_startup(_Bot(), "chat")) == []
    assert sent == []
    set_lane(monkeypatch, max_per_day=3)
    # not a sizing hold: puts and calls go on as before, only the lane is off
    assert asyncio.run(check_sizing_config_at_startup(_Bot(), "chat")) == []
    assert len(sent) == 1
    assert "vrp_lane" in sent[0] and "lane is off" in sent[0] and "max_per_day" in sent[0]
    assert "on hold" not in sent[0]


def test_check_config_names_a_mistyped_lane_block(monkeypatch, capsys):
    import scripts.launchd as launchd

    monkeypatch.setattr("src.execution.approval.sizing_config_errors", lambda: [])
    monkeypatch.setattr("src.engine.premium_trial.config_error", lambda: None)
    assert launchd.main(["check-config"]) == 0
    assert "vrp_lane" not in capsys.readouterr().out
    set_lane(monkeypatch, max_per_day=3)
    assert launchd.main(["check-config"]) == 0
    out = capsys.readouterr().out
    assert "warning: vrp_lane:" in out and "max_per_day" in out and "config ok" in out


# =========================================================================== #
# Task 12: the lane in the generator and the gate (W-16)
# =========================================================================== #

from src.common.schemas import (  # noqa: E402
    FundamentalStats,
    IdealZone,
    IVStats,
    OptionQuote,
    SizingContext,
    SizingNote,
    TechnicalStats,
    Verdict,
)
from src.common.universe import invalidate_universe_cache  # noqa: E402
from src.engine.risk_engine import validate_candidates  # noqa: E402
from src.strategies.cash_secured_put import screen_csp_candidates  # noqa: E402
from tests.test_engine import _account  # noqa: E402


@pytest.fixture
def lane_universe(monkeypatch):
    names = ["AAPL", "MSFT", "GOOGL", "AMZN", "KO", "NVDA", "TQQQ"]
    monkeypatch.setattr(
        get_config(),
        "universe",
        {
            "would_own": names,
            "actively_wheeling": names,
            "sectors": {n: n for n in names},  # one sector each: no sector cap binds
            "leveraged_etfs": ["TQQQ"],
        },
    )
    invalidate_universe_cache()
    yield
    invalidate_universe_cache()


def _zone(min_credit: float) -> IdealZone:
    return IdealZone(
        symbol="AAPL",
        right=OptionRight.PUT,
        spot=170.0,
        dte=20,
        min_credit=min_credit,
        strike_lo=140.0,
        strike_hi=160.0,
        strike_anchor=150.0,
    )


def _note(regime: MarketRegime = MarketRegime.NORMAL) -> SizingNote:
    return SizingNote(
        pre_regime_contracts=1,
        regime=regime,
        regime_index="SPY",
        per_trade_cap=10,
        budget_multiplier=1.0,
    )


def lane_lot(
    cid: str = "L1",
    underlying: str = "AAPL",
    *,
    score: float = 60.0,
    premium_short: bool = True,
    tagged: bool = True,
    **update,
) -> TradeCandidate:
    """A one-contract put at strike 150 with a $3 credit: under a $4 floor when *premium_short*,
    tagged with a lane note that clears every floor, a normal regime and a 3.3% market."""
    cand = _candidate(candidate_id=cid, underlying=underlying, collateral=15_000.0)
    fields = {
        "ideal": _zone(4.0 if premium_short else 1.0),
        "quote_bid": 2.95,
        "quote_ask": 3.05,
        "iv_rank": 40.0,
        "delta": -0.22,
        "sizing": _note(),
        "vrp_lane": VrpLaneNote(rv_star=25.0, min_credit=2.5, iv_rv_star=0.95, delta_max=0.25)
        if tagged
        else None,
        "scores": cand.scores.model_copy(update={"blended_score": score}),
    }
    fields.update(update)
    return cand.model_copy(update=fields)


def lane_gate(cands, positions=None, **kw):
    acct = _account(net_liq=_NET_LIQ, cash=400_000.0, maintenance_margin=0.0)
    return validate_candidates(cands, acct, positions or [], **kw)


def send_ctx() -> SizingContext:
    return SizingContext(
        regimes={"SPY": MarketRegime.NORMAL, "QQQ": MarketRegime.NORMAL},
        tech_linked=[],
        suspended=False,
        leverage={},
        for_send=True,
    )


def lane_on(monkeypatch, **overrides) -> None:
    set_lane(monkeypatch, **overrides)
    open_gate(monkeypatch)


# ---- the gate: what the lane waives ---------------------------------------- #


def test_a_lane_lot_passes_in_on_with_the_gate_open(monkeypatch):
    lane_on(monkeypatch)
    (v,) = lane_gate([lane_lot()])
    assert (v.verdict, v.reasons) == (Verdict.PASS, [])


@pytest.mark.parametrize(
    "update, premium_short",
    [({"iv_rv_ratio": 0.9}, False), ({"iv_rank": 25.0}, False), ({"iv_rv_ratio": 0.9}, True)],
    ids=["iv_rv", "iv_rank", "iv_rv_and_floor"],
)
def test_each_of_the_three_premium_reasons_is_waived(monkeypatch, update, premium_short):
    lane_on(monkeypatch)
    (v,) = lane_gate([lane_lot(premium_short=premium_short, **update)])
    assert (v.verdict, v.reasons) == (Verdict.PASS, [])


def test_the_same_lot_is_refused_and_recorded_in_record(monkeypatch):
    from src.regime.actions import record_lane_actions
    from src.storage.models import SizingActionRow

    lane_on(monkeypatch, mode="record")
    lot = lane_lot()
    (v,) = lane_gate([lot])
    assert v.verdict == Verdict.REJECT
    assert v.reasons == ["premium_below_fair_value"]
    n = record_lane_actions(
        scored=[lot], verdicts={lot.candidate_id: v}, generator_rejects=[], net_liq=_NET_LIQ
    )
    assert n == 1
    with session_scope() as s:
        (row,) = s.query(SizingActionRow).filter_by(kind="vrp_lane_record").all()
        assert (row.deterministic_contracts, row.sent_contracts, row.underlying) == (1, 0, "AAPL")
        assert row.record_key == f"csp:AAPL:vrp_lane_record:{today_et().isoformat()}"


def test_a_shut_gate_keeps_on_in_record_and_waives_nothing(monkeypatch):
    lane_on(monkeypatch)
    open_gate(monkeypatch, False)
    (v,) = lane_gate([lane_lot()])
    assert v.reasons == ["premium_below_fair_value"]


def test_a_killed_lane_waives_nothing(monkeypatch):
    lane_on(monkeypatch)
    store.trip("vrp_lane_loss")
    assert lane_gate([lane_lot()])[0].reasons == ["premium_below_fair_value"]


def test_live_mode_waives_nothing(monkeypatch):
    lane_on(monkeypatch)
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert lane_gate([lane_lot()])[0].reasons == ["premium_below_fair_value"]


def test_a_lane_that_is_off_waives_nothing(monkeypatch):
    lane_on(monkeypatch, mode="off")
    assert lane_gate([lane_lot()])[0].reasons == ["premium_below_fair_value"]


def test_an_untagged_lot_is_not_waived(monkeypatch):
    lane_on(monkeypatch)
    assert lane_gate([lane_lot(tagged=False)])[0].reasons == ["premium_below_fair_value"]


def test_a_lot_with_no_sizing_note_is_not_covered(monkeypatch):
    lane_on(monkeypatch)
    assert lane_gate([lane_lot(sizing=None)])[0].reasons == ["premium_below_fair_value"]


def test_a_stressed_regime_keeps_the_lot_out(monkeypatch):
    lane_on(monkeypatch)
    (v,) = lane_gate([lane_lot(sizing=_note(MarketRegime.STRESSED))])
    assert v.reasons == ["premium_below_fair_value"]
    (ok,) = lane_gate([lane_lot(sizing=_note(MarketRegime.CAUTIOUS))])
    assert ok.verdict == Verdict.PASS  # regime_max ships `cautious`


def test_another_failing_reason_keeps_the_lot_out(monkeypatch):
    lane_on(monkeypatch)
    soon = date.today() + timedelta(days=3)
    (v,) = lane_gate([lane_lot(next_earnings=soon)])
    assert v.verdict == Verdict.REJECT
    assert "earnings_blackout" in v.reasons and "premium_below_fair_value" in v.reasons


def test_a_leveraged_etf_is_never_a_lane_lot(monkeypatch, lane_universe):
    lane_on(monkeypatch, names=["AAPL", "TQQQ"])
    (v,) = lane_gate([lane_lot("q", "TQQQ")])
    assert v.verdict == Verdict.REJECT and "premium_below_fair_value" in v.reasons


def test_a_covered_call_is_never_a_lane_lot(monkeypatch):
    lane_on(monkeypatch)
    call = lane_lot(
        strategy=Strategy.COVERED_CALL, right=OptionRight.CALL, delta=0.22, collateral=15_000.0
    )
    (v,) = lane_gate([call])
    assert v.verdict == Verdict.REJECT and "premium_below_fair_value" in v.reasons
    assert not covers(["premium_below_fair_value"], call)


def test_a_roll_is_never_a_lane_lot(monkeypatch):
    lane_on(monkeypatch)
    from tests.test_engine import _candidate as engine_candidate

    roll = engine_candidate(strategy=Strategy.ROLL, underlying="AAPL", collateral=15_000.0)
    roll = roll.model_copy(update={"vrp_lane": lane_cand().vrp_lane, "sizing": _note()})
    assert not covers(["premium_below_fair_value"], roll)


def test_a_two_contract_lot_is_not_a_lane_lot(monkeypatch):
    lane_on(monkeypatch)
    (v,) = lane_gate([lane_lot(contracts=2, collateral=30_000.0)])
    assert v.reasons == ["premium_below_fair_value"]


def test_an_unreadable_lane_book_waives_nothing(monkeypatch):
    lane_on(monkeypatch)
    monkeypatch.setattr("src.engine.risk_engine.lane_book", lambda *a, **k: None)
    assert lane_gate([lane_lot()])[0].reasons == ["premium_below_fair_value"]


# ---- the gate: room, order, send time -------------------------------------- #


def test_one_lane_lot_per_name_within_a_batch(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    first, second = lane_gate([lane_lot("a", score=70.0), lane_lot("b", score=60.0)])
    assert first.verdict == Verdict.PASS
    assert second.reasons == ["premium_below_fair_value", "dedupe_pre_gate"]
    # with the per-name dedupe off (the deep dive) the room itself says no
    first, second = lane_gate(
        [lane_lot("a", score=70.0), lane_lot("b", score=60.0)], dedupe_same_symbol=False
    )
    assert first.verdict == Verdict.PASS
    assert second.reasons == ["premium_below_fair_value", "vrp_lane_limit"]


def test_three_lane_lots_a_day_across_scans(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    names = ["AAPL", "MSFT", "GOOGL", "AMZN"]
    verdicts = lane_gate([lane_lot(n.lower(), n, score=70.0 - i) for i, n in enumerate(names)])
    assert [v.verdict for v in verdicts] == [Verdict.PASS] * 3 + [Verdict.REJECT]
    assert verdicts[3].reasons == ["premium_below_fair_value", "vrp_lane_limit"]
    # an earlier scan's two lots still count against today's three
    seed_order("e1", underlying="KO", strike=100.0)
    seed_order("e2", underlying="TQQQ", strike=100.0)
    first, second = lane_gate(
        [lane_lot("x", "AAPL", score=70.0), lane_lot("y", "MSFT", score=60.0)]
    )
    assert first.verdict == Verdict.PASS
    assert second.reasons == ["premium_below_fair_value", "vrp_lane_limit"]


def test_a_lane_lot_open_on_the_name_blocks_another(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    seed_order("old", underlying="AAPL", strike=140.0, days_ago=3)
    (v,) = lane_gate([lane_lot()], [short_put("AAPL", 140.0)])
    assert v.reasons == ["premium_below_fair_value", "vrp_lane_limit"]


def test_at_send_time_a_queued_lane_lot_does_not_count_against_itself(monkeypatch):
    lane_on(monkeypatch)
    seed_order("L1", state=OrderState.QUEUED, filled=0.0, underlying="AAPL", strike=150.0)
    assert lane_gate([lane_lot("L1")], sizing=send_ctx())[0].verdict == Verdict.PASS
    # outside the send-time re-gate the same queued order is the name's open lot
    assert "vrp_lane_limit" in lane_gate([lane_lot("L1")])[0].reasons


def test_at_send_time_a_lot_already_sent_today_still_counts(monkeypatch):
    lane_on(monkeypatch)
    for i, name in enumerate(["KO", "TQQQ", "MSFT"]):
        seed_order(f"old{i}", state=OrderState.SUBMITTED, filled=0.0, underlying=name)
    assert "vrp_lane_limit" in lane_gate([lane_lot("L1")], sizing=send_ctx())[0].reasons


def test_an_ordinary_put_on_the_name_goes_before_a_lane_lot(monkeypatch):
    lane_on(monkeypatch)
    lane, ordinary = lane_gate(
        [lane_lot("lane", score=90.0), lane_lot("ordinary", premium_short=False, tagged=False)]
    )
    assert ordinary.verdict == Verdict.PASS
    assert lane.reasons == ["premium_below_fair_value", "dedupe_pre_gate"]


def test_lane_lots_walk_after_ordinary_puts(monkeypatch, lane_universe):
    """With cash for one lot only, the best-scored lane lot still comes after every ordinary put."""
    lane_on(monkeypatch)
    lane = lane_lot("lane", "AAPL", score=95.0)
    ordinary = lane_lot("ordinary", "MSFT", premium_short=False, tagged=False, score=50.0)
    tight = _account(net_liq=_NET_LIQ, cash=30_000.0, maintenance_margin=0.0)
    lane_v, ordinary_v = validate_candidates([lane, ordinary], tight, [])
    assert ordinary_v.verdict == Verdict.PASS
    assert lane_v.verdict == Verdict.REJECT  # the cash went to the ordinary put
    assert lane_v.reasons[0] == "premium_below_fair_value"  # and it keeps what the premium said
    assert "csp_allocation_limit" in lane_v.reasons


# ---- the trial yields ------------------------------------------------------- #


def test_the_trial_is_off_while_the_lane_is_configured_on(monkeypatch):
    from src.engine import premium_trial

    cfg = get_config()
    monkeypatch.setattr(
        cfg,
        "risk",
        {
            **cfg.risk,
            "premium_trial": {"enabled": True, "start_date": None},
            "income": {**cfg.risk.get("income", {}), "vrp_lane": {"mode": "record"}},
        },
    )
    assert premium_trial.settings() is not None and premium_trial.active(today_et())
    set_lane(monkeypatch)  # mode: on (the gate is shut: effective mode is record)
    open_gate(monkeypatch, False)
    cfg = get_config()
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": {"enabled": True}})
    assert vrp_lane_configured_on()
    assert premium_trial.settings() is None
    assert not premium_trial.active(today_et())
    trial_lot = lane_lot(tagged=False, premium_trial=True)
    assert lane_gate([trial_lot])[0].reasons == ["premium_below_fair_value"]


def test_a_mistyped_lane_block_that_says_on_still_turns_the_trial_off(monkeypatch):
    from src.engine import premium_trial

    cfg = get_config()
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": {"enabled": True}})
    assert premium_trial.settings() is not None
    set_lane(monkeypatch, contracts="lots")  # does not load, still says on
    assert vrp_lane.config_error() is not None
    assert vrp_lane.settings() is None  # the lane itself is off ...
    assert vrp_lane_configured_on()
    assert premium_trial.settings() is None  # ... and the trial does not come back
    assert not premium_trial.active(today_et())
    assert vrp_lane.effective_mode(_DAY) == "off"


# ---- the low-delta band at the gate (review I-3) ---------------------------- #

_LOW_NOTE = VrpLaneNote(rv_star=25.0, min_credit=2.5, iv_rv_star=0.95, delta_max=0.20)


def low_lot(cid: str = "N1", delta: float = -0.17, name: str = "NVDA", **update) -> TradeCandidate:
    """A lane-tagged put on a low-delta name whose credit clears the ordinary floor too, so the
    only thing the ordinary gate holds against it is its delta."""
    fields = {"delta": delta, "vrp_lane": _LOW_NOTE}
    fields.update(update)
    return lane_lot(cid, name, premium_short=False, **fields)


def test_a_low_delta_put_below_the_ordinary_band_is_a_lane_lot_in_on(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    for delta in (-0.17, -0.165, -0.20):
        (v,) = lane_gate([low_lot(delta=delta)])
        assert (v.verdict, v.reasons) == (Verdict.PASS, []), delta
    # together with a thin premium, which is waived too
    (v,) = lane_gate([lane_lot("N2", "NVDA", delta=-0.17, vrp_lane=_LOW_NOTE)])
    assert (v.verdict, v.reasons) == (Verdict.PASS, [])


def test_a_low_delta_put_is_refused_and_recorded_in_record(monkeypatch, lane_universe):
    from src.regime.actions import record_lane_actions
    from src.storage.models import SizingActionRow

    lane_on(monkeypatch, mode="record")
    lot = low_lot()
    (v,) = lane_gate([lot])
    assert (v.verdict, v.reasons) == (Verdict.REJECT, ["delta_out_of_range"])
    n = record_lane_actions(
        scored=[lot], verdicts={lot.candidate_id: v}, generator_rejects=[], net_liq=_NET_LIQ
    )
    assert n == 1
    with session_scope() as s:
        (row,) = s.query(SizingActionRow).filter_by(kind="vrp_lane_record").all()
        assert (row.deterministic_contracts, row.sent_contracts, row.underlying) == (1, 0, "NVDA")
        assert "delta_out_of_range" in row.reason


@pytest.mark.parametrize("delta", [-0.164, -0.16, -0.15, -0.14, -0.201, -0.21])
def test_a_low_delta_put_outside_the_lane_band_is_refused_in_on(monkeypatch, lane_universe, delta):
    lane_on(monkeypatch)
    (v,) = lane_gate([low_lot(delta=delta)])
    assert v.verdict == Verdict.REJECT and "delta_out_of_range" in v.reasons


def test_a_non_ibkr_delta_needs_the_larger_margin(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    (v,) = lane_gate([low_lot(greeks_source="black_scholes")])  # 0.17 < 0.15 + 0.025
    assert v.reasons == ["delta_out_of_range"]
    (v,) = lane_gate([low_lot(delta=-0.175, greeks_source="black_scholes")])
    assert v.verdict == Verdict.PASS


def test_the_main_list_and_other_names_still_refuse_delta_0_17(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    for name in ("AAPL", "KO"):
        (v,) = lane_gate([low_lot(name=name, vrp_lane=lane_lot().vrp_lane)])
        assert v.verdict == Verdict.REJECT and v.reasons == ["delta_out_of_range"], name
    (v,) = lane_gate([low_lot(vrp_lane=None)])  # untagged: no lane lot
    assert v.reasons == ["delta_out_of_range"]


@pytest.mark.parametrize("why", ["shut_gate", "kill", "live", "off"])
def test_a_low_delta_put_waits_for_the_lane_to_be_on(monkeypatch, lane_universe, why):
    lane_on(monkeypatch)
    if why == "shut_gate":
        open_gate(monkeypatch, False)
    elif why == "kill":
        store.trip("vrp_lane_loss")
    elif why == "live":
        monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    else:
        set_lane(monkeypatch, mode="off")
    assert lane_gate([low_lot()])[0].reasons == ["delta_out_of_range"]


def test_another_reason_keeps_a_low_delta_lot_out(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    soon = date.today() + timedelta(days=3)
    (v,) = lane_gate([low_lot(next_earnings=soon)])
    assert v.verdict == Verdict.REJECT and v.reasons != ["delta_out_of_range"]
    (v,) = lane_gate([low_lot(contracts=2)])  # at most the lane's one contract
    assert v.verdict == Verdict.REJECT
    (v,) = lane_gate([low_lot(dte=100)])  # a DTE out of range is not waived with the delta
    assert v.verdict == Verdict.REJECT and "dte_out_of_range" in v.reasons


def test_a_low_delta_lot_counts_against_the_lane_room(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    seed_order("old", underlying="NVDA", strike=140.0, days_ago=3)
    (v,) = lane_gate([low_lot()], [short_put("NVDA", 140.0)])
    assert v.reasons == ["delta_out_of_range", "vrp_lane_limit"]


def _live(delta: float, source: str = "ibkr"):
    from tests.test_scale_in_gate import quote

    return quote().model_copy(update={"delta": delta, "greeks_source": source})


def test_send_time_uses_the_plain_lane_band_for_a_low_delta_lot(monkeypatch, lane_universe):
    from src.engine.risk_engine import validate_live_quote

    lane_on(monkeypatch)
    send = send_ctx()
    # the decision-time gate at send time (with the lane's own re-check) and the live-quote gate
    assert lane_gate([low_lot()], sizing=send)[0].verdict == Verdict.PASS
    cand = low_lot()
    for delta in (
        -0.17,
        -0.15,
        -0.20,
        -0.16,
    ):  # plain band 0.15-0.20: drift room under the card's 0.165
        assert validate_live_quote(cand, _live(delta), sizing=send).verdict == Verdict.PASS, delta
    for delta in (-0.149, -0.201, -0.25):
        out = validate_live_quote(cand, _live(delta), sizing=send)
        assert out.reasons == ["live_delta_out_of_range"], delta
    # an ordinary lot on a low-delta name, or the main list, keeps the ordinary plain band
    ordinary = low_lot(vrp_lane=None)
    assert validate_live_quote(ordinary, _live(-0.17), sizing=send).reasons == [
        "live_delta_out_of_range"
    ]
    main = low_lot(name="AAPL", vrp_lane=lane_lot().vrp_lane)
    assert validate_live_quote(main, _live(-0.17), sizing=send).reasons == [
        "live_delta_out_of_range"
    ]
    assert validate_live_quote(main, _live(-0.25), sizing=send).verdict == Verdict.PASS


def test_send_time_band_is_the_ordinary_one_when_the_lane_is_not_on(monkeypatch, lane_universe):
    from src.engine.risk_engine import validate_live_quote

    lane_on(monkeypatch)
    cand = low_lot()
    for how in ("record", "shut", "kill", "off"):
        lane_on(monkeypatch)
        if how == "record":
            set_lane(monkeypatch, mode="record")
        elif how == "shut":
            open_gate(monkeypatch, False)
        elif how == "kill":
            store.trip("vrp_lane_loss")
        else:
            set_lane(monkeypatch, mode="off")
        out = validate_live_quote(cand, _live(-0.17), sizing=send_ctx())
        assert out.reasons == ["live_delta_out_of_range"], how
        store.reset()


# ---- the generator ---------------------------------------------------------- #


def _screen(
    symbol: str = "AAPL",
    *,
    iv: float = 20.0,
    hv: float = 60.0,
    iv_rv: float | None = None,
    iv_rank: float | None = 50.0,
    bid: float = 0.40,
    ask: float = 0.41,
    delta: float = -0.25,
    sizing=None,
):
    quote = OptionQuote(
        underlying=symbol,
        right=OptionRight.PUT,
        strike=50.0,
        expiry=_EXPIRY,
        bid=bid,
        ask=ask,
        delta=delta,
        open_interest=500,
        volume=100,
    )
    return screen_csp_candidates(
        symbol,
        [quote],
        _account(net_liq=_NET_LIQ, cash=400_000.0, maintenance_margin=0.0),
        IVStats(symbol=symbol, iv_rank=iv_rank, current_iv=iv, hv_30=hv, iv_rv_ratio=iv_rv),
        TechnicalStats(symbol=symbol, price=55.0),
        FundamentalStats(symbol=symbol, quality_flag=True),
        sizing=sizing,
    )


@pytest.fixture
def rv_star(monkeypatch):
    """RV* = 25 for every name; the calls are listed in the returned list."""
    calls: list[str] = []

    def fake(symbol, windows=(20, 60, 120)):
        calls.append(symbol)
        return 25.0

    monkeypatch.setattr("src.strategies.cash_secured_put.robust_rv", fake)
    return calls


def test_the_generator_tags_a_thin_premium_in_record_and_keeps_its_reasons(
    monkeypatch, lane_universe, rv_star
):
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    result = _screen()
    assert result.passed == []
    ((cand, reasons),) = result.rejected
    assert reasons == ["premium_below_fair_value"]
    assert cand.vrp_lane is not None and cand.contracts == 1
    note = cand.vrp_lane
    assert (note.rv_star, note.delta_max) == (25.0, 0.25)
    assert note.iv_rv_star == pytest.approx(20.0 / 25.0)
    assert 0 < note.min_credit < cand.premium  # the credit clears the lane's own floor
    assert rv_star == ["AAPL"]  # RV* once


def _trial_on(monkeypatch, contracts: int = 2) -> None:
    cfg = get_config()
    block = {**(cfg.risk.get("premium_trial") or {}), "enabled": True, "contracts": contracts}
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": block})


def test_a_trial_lot_is_never_a_lane_lot_in_record(monkeypatch, lane_universe, rv_star):
    """Review I-1: with the lane in record and the trial on, a thin put on a lane name is the
    trial's: its trial size stays, it carries no lane note, and the lane's record never counts it."""
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    _trial_on(monkeypatch, contracts=2)
    result = _screen()
    (cand,) = result.passed
    assert cand.premium_trial is True and cand.contracts == 2  # the trial's size, not the lane's 1
    assert cand.vrp_lane is None
    assert rv_star == []  # the lane never looked at it
    assert cand.collateral == cand.strike * 2 * 100

    # Once sent, its order snapshot is a trial lot: it is in no lane count, even for a row that an
    # earlier build tagged with both the trial and a lane note.
    both = {
        "strategy": Strategy.CASH_SECURED_PUT.value,
        "underlying": "AAPL",
        "strike": 50.0,
        "expiry": _EXPIRY.isoformat(),
        "contracts": 1,
        "premium_trial": True,
        "vrp_lane": {"rv_star": 25.0, "min_credit": 2.5, "iv_rv_star": 0.95, "delta_max": 0.25},
    }
    with session_scope() as s:
        s.add(
            OrderRow(
                candidate_id="trial-old",
                state=OrderState.FILLED,
                filled_qty=1.0,
                created_at=datetime.now(UTC).replace(tzinfo=None),
                snapshot=both,
            )
        )
    seed_order("lane-real", underlying="MSFT")
    assert store.lane_order_ids(today_et() - timedelta(days=3)) == ["lane-real"]
    book = store.lane_book([short_put("AAPL", 50.0)], today_et())
    assert book is not None and book.used_today == 1 and dict(book.open_by_name) == {}


def test_the_lane_still_tags_a_lot_the_trial_does_not_take(monkeypatch, lane_universe, rv_star):
    """The trial covers a thin premium or a thin IV/RV, not a thin IV rank: that lot stays the
    lane's in record (the engine then refuses it, as it does without the lane)."""
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    _trial_on(monkeypatch, contracts=2)
    # a rich credit and IV/RV, but an IV rank under the floor: the trial does not cover it
    (cand,) = _screen(iv=60.0, hv=20.0, iv_rv=1.5, iv_rank=25.0).passed
    assert cand.vrp_lane is not None and cand.contracts == 1 and not cand.premium_trial


def test_the_generator_clears_the_reasons_in_on_and_leaves_the_engine_to_decide(
    monkeypatch, lane_universe, rv_star
):
    lane_on(monkeypatch)
    result = _screen()
    (cand,) = result.passed
    assert cand.vrp_lane is not None and cand.contracts == 1 and cand.collateral == 5_000.0
    assert cand.premium_trial is False


def test_the_generator_tags_a_lot_with_a_thin_iv_rv_or_iv_rank(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch)
    # a rich credit (IV 60 over HV 20) but IV/RV under the 1.05 floor
    (cand,) = _screen(iv=60.0, hv=20.0, iv_rv=0.9).passed
    assert cand.vrp_lane is not None and cand.contracts == 1
    # ... or an IV rank under the 30 floor
    (cand,) = _screen(iv=60.0, hv=20.0, iv_rv=1.5, iv_rank=25.0).passed
    assert cand.vrp_lane is not None and cand.contracts == 1


def test_an_ordinary_passing_lot_on_a_lane_name_is_neither_tagged_nor_resized(
    monkeypatch, lane_universe, rv_star
):
    lane_on(monkeypatch)
    (cand,) = _screen(iv=60.0, hv=20.0, iv_rv=1.5).passed
    assert cand.vrp_lane is None and cand.contracts > 1
    assert rv_star == []  # RV* is not even read for it


def test_no_lane_note_without_rv_star_or_atm_iv(monkeypatch, lane_universe):
    lane_on(monkeypatch)
    monkeypatch.setattr("src.strategies.cash_secured_put.robust_rv", lambda *a, **k: None)
    ((cand, reasons),) = _screen().rejected
    assert cand.vrp_lane is None and reasons == ["premium_below_fair_value"]
    monkeypatch.setattr("src.strategies.cash_secured_put.robust_rv", lambda *a, **k: 25.0)
    ((cand, reasons),) = _screen(iv=0.0).rejected
    assert cand.vrp_lane is None and "premium_below_fair_value" in reasons


def test_no_lane_note_on_a_name_off_the_lists(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch)
    ((cand, _),) = _screen("KO").rejected
    assert cand.vrp_lane is None and rv_star == []


def test_no_lane_note_with_the_lane_off(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch, mode="off")
    ((cand, _),) = _screen().rejected
    assert cand.vrp_lane is None and rv_star == []


def test_no_lane_note_on_a_leveraged_etf(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch, names=["AAPL", "TQQQ"])
    ((cand, _),) = _screen("TQQQ").rejected
    assert cand.vrp_lane is None


def test_no_lane_note_on_a_lot_with_another_fault(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch)
    result = _screen(bid=0.0, ask=0.0)  # no market: a different fault entirely
    assert all(c.vrp_lane is None for c, _ in result.rejected)


def test_a_low_delta_name_carries_the_lower_cap(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch, names=["MSFT"], names_low_delta=["AAPL"])
    (cand,) = _screen().passed
    assert cand.vrp_lane is not None and cand.vrp_lane.delta_max == 0.20


def _rich(**kw):
    """A put whose credit and IV/RV are rich: the delta is the only thing the ordinary gate holds."""
    return _screen("NVDA", iv=60.0, hv=20.0, iv_rv=1.5, **kw)


def test_the_generator_tags_a_low_delta_put_in_record_and_keeps_its_reasons(
    monkeypatch, lane_universe, rv_star
):
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    result = _rich(delta=-0.17)
    assert result.passed == []
    ((cand, reasons),) = result.rejected
    assert reasons == ["delta_out_of_range"]
    assert cand.vrp_lane is not None and cand.vrp_lane.delta_max == 0.20 and cand.contracts == 1
    assert rv_star == ["NVDA"]
    # a thin premium as well: both lane reasons, still tagged, still kept
    ((cand, reasons),) = _screen("NVDA", delta=-0.17).rejected
    assert reasons == ["delta_out_of_range", "premium_below_fair_value"]
    assert cand.vrp_lane is not None


def test_the_generator_clears_a_low_delta_lots_reasons_in_on(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch)
    (cand,) = _rich(delta=-0.17).passed
    assert cand.vrp_lane is not None and cand.contracts == 1 and not cand.premium_trial
    (cand,) = _screen("NVDA", delta=-0.17).passed
    assert cand.vrp_lane is not None


@pytest.mark.parametrize("delta", [-0.14, -0.16, -0.205, -0.21])
def test_the_generator_does_not_tag_a_put_outside_the_lane_band(
    monkeypatch, lane_universe, rv_star, delta
):
    lane_on(monkeypatch)
    result = _rich(delta=delta)
    assert result.passed == []
    ((cand, reasons),) = result.rejected
    assert reasons == ["delta_out_of_range"] and cand.vrp_lane is None


def test_the_generator_leaves_the_main_list_and_other_names_alone(
    monkeypatch, lane_universe, rv_star
):
    lane_on(monkeypatch)
    for name in ("AAPL", "KO"):
        ((cand, reasons),) = _screen(name, iv=60.0, hv=20.0, iv_rv=1.5, delta=-0.17).rejected
        assert reasons == ["delta_out_of_range"] and cand.vrp_lane is None, name
    assert rv_star == []


def test_a_low_delta_put_in_the_ordinary_band_is_not_a_lane_lot(
    monkeypatch, lane_universe, rv_star
):
    lane_on(monkeypatch)
    (cand,) = _rich(delta=-0.25).passed  # inside the ordinary 0.215-0.335 band: ordinary, untagged
    assert cand.vrp_lane is None
    assert rv_star == []


def test_a_trial_lot_is_never_a_low_delta_lane_lot(monkeypatch, lane_universe, rv_star):
    open_gate(monkeypatch)
    set_lane(monkeypatch, mode="record")
    _trial_on(monkeypatch, contracts=2)
    ((cand, reasons),) = _screen(
        "NVDA", delta=-0.17
    ).rejected  # trial does not take an off-band put
    assert cand.premium_trial is False and reasons[0] == "delta_out_of_range"


def test_a_leveraged_etf_is_never_a_low_delta_lane_lot(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch, names_low_delta=["TQQQ"])
    result = _screen("TQQQ", iv=60.0, hv=20.0, iv_rv=1.5, delta=-0.17)
    assert all(c.vrp_lane is None for c, _ in result.rejected) and result.passed == []


# ---- ordinary lots are untouched -------------------------------------------- #

_STAMP = {"created_at"}  # the card's own clock: the only field two identical runs differ in


def test_ordinary_lots_are_byte_identical_with_the_lane_off(monkeypatch, lane_universe):
    """Lots that pass every gate (on a lane name and not), and one that fails on premium on a
    non-lane name: the lane being off and the lane being absent (it then ships `record`) give the
    same cards and the same verdicts, and RV* is never read for any of them."""

    def never(*a, **k):
        raise AssertionError("RV* is read only for a lot the lane could take")

    monkeypatch.setattr("src.strategies.cash_secured_put.robust_rv", never)
    open_gate(monkeypatch)

    def run() -> tuple[list, list, list]:
        passed: list[TradeCandidate] = []
        rejected: list = []
        for symbol, kw in [
            ("AAPL", {"iv": 60.0, "hv": 20.0, "iv_rv": 1.5}),  # ordinary, lane name
            ("MSFT", {"iv": 60.0, "hv": 20.0, "iv_rv": 1.5}),  # ordinary, lane name
            ("KO", {"iv": 20.0, "hv": 60.0}),  # thin premium, not a lane name
        ]:
            r = _screen(symbol, **kw)
            passed += r.passed
            rejected += [(c.model_dump(exclude=_STAMP), reasons) for c, reasons in r.rejected]
        verdicts = [v.model_dump() for v in lane_gate(passed)]
        return [c.model_dump(exclude=_STAMP) for c in passed], rejected, verdicts

    set_lane(monkeypatch, mode="off")
    off = run()
    cfg = get_config()
    income = {k: v for k, v in cfg.risk.get("income", {}).items() if k != "vrp_lane"}
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "income": income})
    assert vrp_lane.effective_mode(today_et()) == "record"  # no block: the shipped default
    absent = run()
    assert off == absent
    assert len(off[0]) == 2 and len(off[1]) == 1 and all(v["verdict"] == "pass" for v in off[2])


def test_low_delta_lots_are_byte_identical_with_the_lane_off_or_mistyped(
    monkeypatch, lane_universe
):
    """Review I-3: a 0.17 put on a low-delta name, and an ordinary 0.25 one, give the same cards
    and verdicts with the lane off and with a block that does not load, and RV* is never read."""

    def never(*a, **k):
        raise AssertionError("RV* is read only for a lot the lane could take")

    monkeypatch.setattr("src.strategies.cash_secured_put.robust_rv", never)
    open_gate(monkeypatch)

    def run() -> tuple[list, list, list]:
        passed: list[TradeCandidate] = []
        rejected: list = []
        for kw in (
            {"delta": -0.17},  # the lane's band: the ordinary gate refuses it
            {"delta": -0.17, "iv": 20.0, "hv": 60.0},  # and a thin premium
            {"delta": -0.25},  # inside the ordinary band
        ):
            r = _screen("NVDA", **{"iv": 60.0, "hv": 20.0, "iv_rv": 1.5, **kw})
            passed += r.passed
            rejected += [(c.model_dump(exclude=_STAMP), reasons) for c, reasons in r.rejected]
        verdicts = [v.model_dump() for v in lane_gate(passed)]
        return [c.model_dump(exclude=_STAMP) for c in passed], rejected, verdicts

    set_lane(monkeypatch, mode="off")
    off = run()
    set_lane(monkeypatch, mode="on", delta_min_low="not a number")  # does not load: lane off
    assert vrp_lane.settings() is None
    mistyped = run()
    assert off == mistyped
    assert len(off[0]) == 1 and len(off[1]) == 2
    assert [reasons for _, reasons in off[1]] == [
        ["delta_out_of_range"],
        ["delta_out_of_range", "premium_below_fair_value"],
    ]
    assert all(c["vrp_lane"] is None for c, _ in off[1])


# ---- the record-mode recorder ----------------------------------------------- #


def _rows():
    from src.storage.models import SizingActionRow

    with session_scope() as s:
        return [
            (r.underlying, r.deterministic_contracts, r.sent_contracts, r.record_key)
            for r in s.query(SizingActionRow)
            .filter_by(kind="vrp_lane_record")
            .order_by(SizingActionRow.id)
        ]


def _record(lots, *, net_liq=_NET_LIQ, rejects=(), **kw) -> int:
    from src.regime.actions import record_lane_actions

    verdicts = (
        {v.candidate_id: v for v in lane_gate(lots, dedupe_same_symbol=False)} if lots else {}
    )
    return record_lane_actions(
        scored=lots, verdicts=verdicts, generator_rejects=list(rejects), net_liq=net_liq, **kw
    )


def test_record_mode_writes_one_row_per_name_per_day_and_respects_the_day_cap(
    monkeypatch, lane_universe
):
    lane_on(monkeypatch, mode="record")
    day = today_et().isoformat()
    # two strikes on one name are one row
    assert _record([lane_lot("a1", "AAPL", score=70.0), lane_lot("a2", "AAPL", score=65.0)]) == 1
    assert _rows() == [("AAPL", 1, 0, f"csp:AAPL:vrp_lane_record:{day}")]
    # the next scan: the same name again adds nothing; two more names stop at the day's three
    assert _record([lane_lot("a3", "AAPL"), lane_lot("m", "MSFT"), lane_lot("g", "GOOGL")]) == 2
    assert _record([lane_lot("z", "AMZN")]) == 0  # the day's third name is already recorded
    assert [r[0] for r in _rows()] == ["AAPL", "MSFT", "GOOGL"]


def test_record_mode_counts_only_record_mode(monkeypatch, lane_universe):
    lane_on(monkeypatch, mode="on")
    assert _record([lane_lot()]) == 0  # `on` sends the lot: nothing to shadow
    lane_on(monkeypatch, mode="off")
    assert _record([lane_lot()]) == 0
    lane_on(monkeypatch, mode="on")
    open_gate(monkeypatch, False)  # on with the gate shut reads record
    assert _record([lane_lot()]) == 1


def test_the_recorder_writes_only_for_a_lot_the_lane_would_have_taken(monkeypatch, lane_universe):
    lane_on(monkeypatch, mode="record")
    soon = date.today() + timedelta(days=3)
    wide = lane_lot("wide", "AAPL", quote_bid=2.0, quote_ask=3.0)  # a 40% spread
    blackout = lane_lot("e", "MSFT", next_earnings=soon)  # another reason stops it
    untagged = lane_lot("u", "GOOGL", tagged=False)
    passes = lane_lot("p", "AMZN", premium_short=False)  # nothing to waive: it just passes
    assert _record([wide, blackout, untagged, passes]) == 0
    assert _rows() == []
    assert _record([lane_lot("big", "AAPL")], net_liq=100_000.0) == 0  # 15% of the account
    assert _record([lane_lot("n", "AAPL")], net_liq=None) == 0


def test_the_recorder_reads_the_generators_own_rejects(monkeypatch, lane_universe, rv_star):
    lane_on(monkeypatch, mode="record")
    result = _screen()
    ((cand, reasons),) = result.rejected
    assert cand.vrp_lane is not None
    assert _record([], rejects=[(cand.model_copy(update={"sizing": _note()}), reasons)]) == 1
    assert [r[0] for r in _rows()] == ["AAPL"]
    # a generator reject that another reason also stopped is not the lane's lot
    assert _record([], rejects=[(cand, reasons + ["delta_out_of_range"])]) == 0


def test_a_recorder_failure_never_raises(monkeypatch, lane_universe):
    import src.regime.actions as actions

    lane_on(monkeypatch, mode="record")
    monkeypatch.setattr(actions, "record_action", lambda **k: (_ for _ in ()).throw(OSError("x")))
    assert _record([lane_lot()]) == 0
    monkeypatch.setattr(vrp_lane, "effective_mode", lambda day: (_ for _ in ()).throw(OSError("x")))
    assert _record([lane_lot()]) == 0


def test_a_lane_record_row_is_a_would_have_opened_lot_not_an_override(monkeypatch, lane_universe):
    from scripts.sizing_report import render
    from src.claude.eval.sizing_counterfactual import summarize

    lane_on(monkeypatch, mode="record")
    assert _record([lane_lot()]) == 1
    out = summarize(date(2020, 1, 1))
    assert "claude_overrides" not in out
    ((key, bucket),) = out.items()
    assert key == "vrp_lane_record:never_sent"
    assert bucket["count"] == 1 and bucket["contracts_withheld"] == 1
    text = render(out, None)
    assert "vrp_lane_record · lane record" in text
    assert "never sent" not in text.split("How the values are made")[0]


def test_a_lane_lot_is_not_a_regime_trim(monkeypatch, lane_universe):
    from src.regime.actions import record_scan_actions
    from src.storage.models import SizingActionRow

    lane_on(monkeypatch)
    lot = lane_lot(sizing=_note().model_copy(update={"pre_regime_contracts": 4}))
    record_scan_actions(top=[lot], scored=[lot], verdicts={})
    with session_scope() as s:
        assert s.query(SizingActionRow).count() == 0


# ---- the card and the labels ------------------------------------------------ #


def test_the_card_says_a_lane_lot_is_one():
    from src.notify.formatters import _size_line, format_auto_trade_notification

    lot = lane_lot()
    line = _size_line(lot)
    assert line is not None and line.startswith("Size 1 (robust-RV lane")
    assert "Robust\\-RV lane" in format_auto_trade_notification([lot])
    plain = lot.model_copy(update={"vrp_lane": None})
    assert "Robust" not in format_auto_trade_notification([plain])
    assert _size_line(plain) is None or "lane" not in (_size_line(plain) or "")


def test_the_lane_limit_reads_in_plain_english_on_both_surfaces():
    from src.api.routers.options import _REASON_LABELS
    from src.notify.formatters import _REJECT_REASON_LABELS

    assert _REJECT_REASON_LABELS["vrp_lane_limit"] == _REASON_LABELS["vrp_lane_limit"]
    assert "lane" in _REASON_LABELS["vrp_lane_limit"]


# --------------------------------------------------------------------------- #
# Task 13: the EOD kill, the human reset and the status command
# --------------------------------------------------------------------------- #


def seed_lot(
    cid: str,
    pnl_per_share: float,
    *,
    days_ago: int = 0,
    underlying: str = "MSFT",
    closed: bool = True,
) -> None:
    """A filled lane lot (order, candidate, fills): sold at 1.00, bought back at 1.00 - *pnl* when
    *closed* (a one-contract lot, so the realised P&L is ``pnl_per_share * 100`` before commissions)."""
    from src.storage.models import CandidateRow, FillRow

    seed_order(cid, underlying=underlying, days_ago=days_ago)
    when = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago)
    with session_scope() as s:
        s.add(
            CandidateRow(
                candidate_id=cid,
                run_id="run-1",
                strategy="cash_secured_put",
                underlying=underlying,
                right="P",
                strike=150.0,
                expiry=_EXPIRY,
                payload={},
            )
        )
        s.add(
            FillRow(
                order_id=1,
                candidate_id=cid,
                action="SELL",
                filled_qty=1.0,
                avg_price=1.0,
                commission=0.0,
                filled_at=when,
            )
        )
        if closed:
            s.add(
                FillRow(
                    order_id=2,
                    candidate_id=cid,
                    action="BUY",
                    filled_qty=1.0,
                    avg_price=1.0 - pnl_per_share,
                    commission=0.0,
                    filled_at=when,
                )
            )


def lane_check(**kw) -> list[str]:
    from src.orchestrator.eod_report import vrp_lane_kill_check

    kw.setdefault("positions", [])
    kw.setdefault("net_liq", _NET_LIQ)
    return vrp_lane_kill_check(today_et(), **kw)


def test_the_eod_trips_the_lane_on_a_loss(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("fine", 1.0, underlying="AAPL")  # +$100
    seed_lot("bad", -30.0)  # -$3,000 of a $500k account: 0.6% > 0.4%
    assert lane_check() == ["vrp_lane_loss"]
    assert store.killed() == "vrp_lane_loss"
    assert vrp_lane.effective_mode(today_et()) == "record"


def seed_assigned(
    cid: str,
    *,
    close: float | None,
    underlying: str = "MSFT",
    strike: float = 150.0,
    credit_per_share: float = 1.0,
) -> date:
    """A lane lot that expired in the money and was assigned: sold at *credit_per_share*, expiry
    three days ago, its campaign flagged assigned. With a *close*, the underlying's stored close
    on the expiry day is that price (no row at all when None)."""
    from src.storage.models import CampaignRow, CandidateRow, FillRow, PriceHistoryRow

    expiry = today_et() - timedelta(days=3)
    seed_order(cid, underlying=underlying, strike=strike, expiry=expiry)
    with session_scope() as s:
        s.add(
            CandidateRow(
                candidate_id=cid,
                run_id="run-1",
                strategy="cash_secured_put",
                underlying=underlying,
                right="P",
                strike=strike,
                expiry=expiry,
                payload={},
            )
        )
        s.add(
            FillRow(
                order_id=1,
                candidate_id=cid,
                action="SELL",
                filled_qty=1.0,
                avg_price=credit_per_share,
                commission=0.0,
                filled_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=10),
            )
        )
        s.add(
            CampaignRow(
                campaign_id=f"camp-{cid}",
                symbol=underlying,
                opened_date=today_et() - timedelta(days=10),
                leg_candidate_ids=[cid],
                assigned=True,
            )
        )
        if close is not None:
            for back in (4, 3, 2):  # the expiry day and the bars around it
                s.add(
                    PriceHistoryRow(
                        symbol=underlying,
                        obs_date=today_et() - timedelta(days=back),
                        open=close,
                        high=close,
                        low=close,
                        close=close,
                    )
                )
    return expiry


def test_the_eod_values_an_assigned_lot_at_its_expiry_close(monkeypatch):
    """Review I-4: an assigned put reads as the premium kept in the legs' P&L (+$100 here); the
    kill values it at the expiry close, $1.00 credit less $50 intrinsic: -$4,900, 0.98% of NLV."""
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_assigned("assigned", close=100.0)
    from src.reporting.pnl import build_legs

    (leg,) = [x for x in build_legs(session_scope) if x.candidate_id == "assigned"]
    assert leg.outcome.value == "assigned" and leg.net_pnl == pytest.approx(100.0)  # premium only
    assert lane_check() == ["vrp_lane_loss"]
    assert store.killed() == "vrp_lane_loss"


def test_an_assigned_lot_that_finished_out_of_the_money_stays_a_win(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_assigned("assigned", close=151.0)  # above the strike: no intrinsic value
    assert lane_check() == []
    assert store.killed() is None


def test_an_assigned_lot_with_no_expiry_close_reads_as_premium_kept_and_warns(monkeypatch, caplog):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_assigned("assigned", close=None)
    with caplog.at_level("WARNING", logger="src.orchestrator.eod_report"):
        assert lane_check() == []  # fail open: the premium-kept figure, as before I-4
    assert store.killed() is None
    assert any(
        "expiry close" in r.getMessage() and "MSFT" in r.getMessage() for r in caplog.records
    )


def test_the_eod_counts_the_marked_loss_of_an_open_lot(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("open", 0.0, closed=False)
    marked = short_put("MSFT", 150.0).model_copy(update={"unrealized_pnl": -2_500.0})
    assert lane_check(positions=[marked]) == ["vrp_lane_loss"]


def test_the_eod_trips_nothing_inside_the_bounds(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("small", -5.0)  # -$500: 0.1%
    assert lane_check() == []
    assert store.killed() is None


def test_the_eod_does_nothing_when_the_lane_is_off(monkeypatch):
    set_lane(monkeypatch, mode="off")
    seed_lot("bad", -30.0)
    assert lane_check() == []
    assert store.killed() is None


def test_the_eod_trips_nothing_when_the_record_fails(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("bad", -30.0)

    def boom(since):
        raise RuntimeError("database is locked")

    monkeypatch.setattr("src.storage.vrp_lane.lane_order_ids", boom)
    assert lane_check() == []
    monkeypatch.undo()  # the kill record itself is readable again: nothing was written
    assert store.killed() is None


def test_the_eod_trips_nothing_without_a_net_liquidation(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("bad", -30.0)
    assert lane_check(net_liq=None) == []  # no stored account snapshot in this database either
    assert store.killed() is None


def test_only_reset_clears_a_kill(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("bad", -30.0)
    assert lane_check() == ["vrp_lane_loss"]
    # a later EOD that passes (the loss now offset by a big win) does not clear it
    seed_lot("win", 60.0, underlying="AAPL")
    assert lane_check() == []
    assert store.killed() == "vrp_lane_loss"
    assert vrp_lane.effective_mode(today_et()) == "record"
    store.reset()
    assert store.killed() is None
    assert vrp_lane.effective_mode(today_et()) == "on"


def test_the_loss_window_restarts_at_a_reset(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("old_loss", -30.0, days_ago=3)
    assert lane_check() == ["vrp_lane_loss"]
    store.reset()  # a human reset today: lots opened before today leave the window
    assert lane_check() == []
    assert store.killed() is None
    seed_lot("new_loss", -30.0, underlying="AAPL")  # a lot opened since the reset counts again
    assert lane_check() == ["vrp_lane_loss"]


def test_the_window_starts_at_the_start_date(monkeypatch):
    set_lane(monkeypatch, mode="on", start_date=today_et())
    open_gate(monkeypatch)
    seed_lot("before", -30.0, days_ago=3)
    assert lane_check() == []


def test_a_mean_negative_record_trips_after_twenty_lots(monkeypatch):
    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    for i in range(20):
        seed_lot(f"l{i}", -0.5, underlying="AAPL")  # -$50 each: -$1,000, 0.2% of NLV
    assert lane_check() == ["vrp_lane_mean_negative"]
    assert store.killed() == "vrp_lane_mean_negative"


def test_a_telegram_failure_still_leaves_the_kill_tripped(monkeypatch):
    import asyncio

    from src.orchestrator.eod_report import _vrp_lane_kill_step

    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    seed_lot("bad", -30.0)
    sent: list[str] = []

    async def boom(text, **kw):
        sent.append(text)
        raise RuntimeError("telegram is down")

    monkeypatch.setattr("src.notify.notices.send_notice", boom)
    account = type("A", (), {"net_liquidation": _NET_LIQ})()
    asyncio.run(_vrp_lane_kill_step(today_et(), [], account))  # does not raise
    assert store.killed() == "vrp_lane_loss"
    assert len(sent) == 1
    assert "record-only" in sent[0] and "python -m scripts.vrp_lane reset --yes" in sent[0]


def test_the_step_posts_one_line_only_when_it_trips(monkeypatch):
    import asyncio

    from src.orchestrator.eod_report import _vrp_lane_kill_step

    set_lane(monkeypatch, mode="on")
    open_gate(monkeypatch)
    sent: list[str] = []

    async def ok(text, **kw):
        sent.append(text)
        return True

    monkeypatch.setattr("src.notify.notices.send_notice", ok)
    account = type("A", (), {"net_liquidation": _NET_LIQ})()
    asyncio.run(_vrp_lane_kill_step(today_et(), [], account))
    assert sent == []
    seed_lot("bad", -30.0)
    asyncio.run(_vrp_lane_kill_step(today_et(), [], account))
    asyncio.run(_vrp_lane_kill_step(today_et(), [], account))  # already tripped: no second line
    assert len(sent) == 1


def test_the_eod_run_calls_the_lane_step_after_the_rung_demotion():
    import inspect

    from src.orchestrator import eod_report

    src = inspect.getsource(eod_report.run)
    assert src.index("_demote_rungs_from_the_record(today)") < src.index("_vrp_lane_kill_step(")
    assert src.index("_vrp_lane_kill_step(") < src.index("_send_eod_telegram(")


# ---- scripts/vrp_lane.py ---------------------------------------------------- #


def test_status_prints_the_effective_mode(monkeypatch, capsys):
    from scripts import vrp_lane as cli

    set_lane(monkeypatch, mode="on", start_date=None)
    open_gate(monkeypatch)
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "configured mode: on" in out and "effective mode today: on" in out
    assert "P7 gate: open" in out
    assert "kill: not tripped" in out
    assert "lots used today: 0" in out and "open collateral: $0" in out

    open_gate(monkeypatch, False)
    store.trip("vrp_lane_loss")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "effective mode today: record" in out
    assert "P7 gate: shut" in out
    assert "kill: tripped (vrp_lane_loss)" in out


def test_status_says_why_the_lane_is_off(monkeypatch, capsys):
    from scripts import vrp_lane as cli

    set_lane(monkeypatch, mode="on", start_date=today_et() + timedelta(days=5))
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "effective mode today: off" in out and "start date" in out

    set_lane(monkeypatch, mode="on", delta_max="nope")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "does not load" in out


def test_status_says_unreadable_when_the_lane_book_is_not_readable(monkeypatch, capsys):
    from scripts import vrp_lane as cli

    set_lane(monkeypatch, mode="record")
    monkeypatch.setattr("src.storage.vrp_lane.lane_book", lambda *a, **k: None)
    assert cli.main(["status"]) == 0
    assert "unreadable" in capsys.readouterr().out


def test_stop_and_reset_need_yes(monkeypatch, capsys):
    from scripts import vrp_lane as cli

    set_lane(monkeypatch, mode="on")
    assert cli.main(["stop"]) == 1
    assert store.killed() is None
    assert "re-run with --yes" in capsys.readouterr().out
    assert cli.main(["stop", "--yes"]) == 0
    assert store.killed() == "manual"
    assert cli.main(["reset"]) == 1
    assert store.killed() == "manual"  # not cleared without --yes
    assert store.last_reset() is None
    assert cli.main(["reset", "--yes"]) == 0
    assert store.killed() is None
    assert store.last_reset() == today_et()


def test_reset_with_nothing_tripped_still_stores_the_date(monkeypatch, capsys):
    from scripts import vrp_lane as cli

    assert cli.main(["reset", "--yes"]) == 0
    assert "nothing was tripped" in capsys.readouterr().out
    assert store.last_reset() == today_et()


def test_the_script_holds_no_broker_and_imports_no_run_script():
    import ast
    from pathlib import Path

    tree = ast.parse(Path("scripts/vrp_lane.py").read_text())
    names = {
        n.module if isinstance(n, ast.ImportFrom) else a.name
        for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom))
        for a in (n.names if isinstance(n, ast.Import) else [None])
        if (n.module if isinstance(n, ast.ImportFrom) else a.name)
    }
    assert not any("run_" in str(n) or "ib_async" in str(n) or "src.ibkr" in str(n) for n in names)


def test_the_kill_day_is_the_day_it_was_stored():
    assert store.killed_on() is None
    store.trip("manual")
    assert store.killed_on() == today_et()
    store.reset()
    assert store.killed_on() is None
