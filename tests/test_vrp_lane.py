"""The robust-RV premium lane's rules and record (week review W-16; paper only, ships `record`).

Tasks 10-11 build the pure pieces: the typed block, the lane's rules (`src/engine/vrp_lane.py`)
and its record (`src/storage/vrp_lane.py`). Nothing here wires the lane into the generator or the
gate (Task 12): these tests pin what each piece says on its own.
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
