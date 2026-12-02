"""Mastermind B2 Task 21: the paper put budget's menu (spec §10.7, H13). Pure."""

from __future__ import annotations

from datetime import date, timedelta

from src.common.config import HedgeHpCfg
from src.hedge.hp_menu import build_hp_menu, contracts_for_unit, hp_strikes
from src.hedge.menu import HedgeQuote

SEND = date(2026, 12, 2)
SPOT = 260.0  # XND
CFG = HedgeHpCfg()
UNIT = 589.0  # 0.1% of the Run 2 boundary NLV
E40 = SEND + timedelta(days=38)
E75 = SEND + timedelta(days=74)


def q(strike: float, expiry: date, delta: float, bid: float, ask: float) -> HedgeQuote:
    return HedgeQuote(strike, "P", expiry, bid, ask, 10, 10, delta, con_id=int(strike * 10))


def chain() -> list[HedgeQuote]:
    return [
        q(250.0, E40, -0.30, 4.80, 5.10),
        q(240.0, E40, -0.18, 2.40, 2.60),
        q(225.0, E40, -0.09, 1.00, 1.10),  # under the 0.10 floor: never a long leg
        q(215.0, E40, -0.05, 0.50, 0.55),
        q(245.0, E75, -0.29, 6.90, 7.30),  # 1 contract = $710: over a unit outright
        q(232.0, E75, -0.17, 3.60, 3.80),
        q(215.0, E75, -0.08, 1.70, 1.80),
        q(205.0, E75, -0.05, 1.00, 1.05),
    ]


def test_contracts_for_unit_is_a_floor_and_zero_without_a_price() -> None:
    assert contracts_for_unit(589.0, 2.50, 100) == 2
    assert contracts_for_unit(589.0, 5.89, 100) == 1
    assert contracts_for_unit(589.0, 5.90, 100) == 0
    assert contracts_for_unit(589.0, None, 100) == 0
    assert contracts_for_unit(589.0, -1.0, 100) == 0


def test_the_menu_is_lettered_in_cell_order_and_each_item_fits_a_unit() -> None:
    menu = build_hp_menu(chain(), SPOT, CFG, send_day=SEND, unit_usd=UNIT)
    assert [m.letter for m in menu] == list("ABCDEFG")[: len(menu)]
    for m in menu:
        assert m.contracts >= 1 and m.cost <= UNIT + 1e-6
        assert m.item.long.right == "P" and abs(m.item.long.delta or 0) >= 0.10
        assert 30 <= m.item.dte <= 90
        if m.item.short is not None:
            assert m.item.width_pct is not None and m.item.width_pct >= 10.0
    keys = [(m.item.kind, m.item.expiry, m.item.long.strike) for m in menu]
    assert ("outright", E75, 245.0) not in keys  # $710 buys no whole contract on $589
    assert ("vertical", E75, 245.0) in keys  # the vertical brings it inside the unit


def test_a_wide_quote_is_never_on_the_menu() -> None:
    wide = [q(240.0, E40, -0.18, 2.0, 2.6)]  # 26% of mid
    assert build_hp_menu(wide, SPOT, CFG, send_day=SEND, unit_usd=UNIT) == []


def test_nothing_fits_a_tiny_unit() -> None:
    assert build_hp_menu(chain(), SPOT, CFG, send_day=SEND, unit_usd=50.0) == []


def test_dte_is_counted_to_the_send_day() -> None:
    edge = SEND + timedelta(days=29)  # 30 at capture, 29 when Python would send
    assert (
        build_hp_menu([q(240.0, edge, -0.18, 2.4, 2.6)], SPOT, CFG, send_day=SEND, unit_usd=UNIT)
        == []
    )


def test_hp_strikes_pick_one_expiry_per_tenor() -> None:
    exps = [SEND + timedelta(days=d) for d in (10, 31, 38, 52, 66, 74, 120)]
    out = hp_strikes([float(k) for k in range(180, 280)], exps, SPOT, CFG, send_day=SEND)
    assert {e for e, _ in out} == {SEND + timedelta(days=38), SEND + timedelta(days=74)}
    assert all(k < SPOT for _, k in out)
