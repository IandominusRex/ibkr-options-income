"""Mastermind B2 Task 21: Claude's paper put budget's capture (spec §10.7, H13; plan R-G4). A mocked
IB: every subscription goes through ``req_fresh_mkt_data``, at most ten lines are open at once and
nothing here can place an order."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.common.config import HedgeCfg, HedgeHpCfg
from src.hedge import capture, store
from tests.test_hedge_book import hedge_candidate, seed_open_hedge

SPOT = 260.0
# Wednesday 2026-12-02: 10:45 ET is after the first slot, 14:45 ET after the last
FIRST = datetime(2026, 12, 2, 15, 45, tzinfo=UTC)
LAST = datetime(2026, 12, 2, 19, 45, tzinfo=UTC)
TODAY = date(2026, 12, 2)
SEND_DAY = date(2026, 12, 3)
CFG = HedgeCfg(hp=HedgeHpCfg(enabled=True, nlv0_usd=588_867.0))
FAR = date(2027, 2, 19)  # the expiry hedge_candidate gives its legs: well over the 21-day exit


class FakeIB:
    def __init__(self) -> None:
        self.open: set[int] = set()
        self.max_open = 0
        self.cancelled: list[int] = []

    async def qualifyContractsAsync(self, c):  # noqa: N802 - ib_async's name
        c.conId = 900
        return [c]

    async def reqSecDefOptParamsAsync(self, symbol, exch, sec_type, con_id):  # noqa: N802
        exps = [f"{SEND_DAY + timedelta(days=d):%Y%m%d}" for d in (10, 38, 74, 200)]
        return [
            SimpleNamespace(
                tradingClass=symbol, exchange="SMART", expirations=exps, strikes=range(180, 281, 5)
            ),
        ]

    def cancelMktData(self, contract) -> None:  # noqa: N802
        self.open.discard(int(contract.conId))
        self.cancelled.append(int(contract.conId))


def _install(monkeypatch, *, spread: float = 0.04) -> FakeIB:
    """Quotes tight enough for a menu: a put's mid is its distance above 82% of spot, over 8."""
    fake = FakeIB()

    async def qualify(_ib, contracts, **_kw):
        for c in contracts:
            c.conId = int(float(c.strike) * 10) + int(str(c.lastTradeDateOrContractMonth)[6:8])
        return contracts

    def fresh(_ib, contract, *args):
        fake.open.add(int(contract.conId))
        fake.max_open = max(fake.max_open, len(fake.open))
        if not getattr(contract, "strike", 0):  # the underlying
            return SimpleNamespace(last=SPOT, bid=float("nan"), ask=float("nan"))
        k = float(contract.strike)
        mid = max(0.2, (k - 0.82 * SPOT) / 8.0)
        delta = -max(0.02, min(0.45, (k / SPOT - 0.82) * 2.2))
        return SimpleNamespace(
            bid=mid * (1 - spread / 2),
            ask=mid * (1 + spread / 2),
            bidSize=25.0,
            askSize=30.0,
            modelGreeks=SimpleNamespace(delta=delta, impliedVol=0.2),
        )

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(capture, "qualify_options_async", qualify)
    monkeypatch.setattr(capture, "req_fresh_mkt_data", fresh)
    monkeypatch.setattr(capture.asyncio, "sleep", no_sleep)
    return fake


@pytest.fixture()
def ib(hedge_db, monkeypatch) -> FakeIB:
    return _install(monkeypatch)


async def test_the_hp_menu_is_captured_at_the_last_slot_only(ib) -> None:
    await capture.capture_once(ib, FIRST, cfg=CFG)
    assert store.load_hp_menu(SEND_DAY) is None
    out = await capture.capture_once(ib, LAST, cfg=CFG)
    assert "hp" not in out.errors and out.hp_menu_id is not None
    menu = store.load_hp_menu(SEND_DAY)
    assert menu is not None and menu.id == out.hp_menu_id
    assert menu.instrument == "XND" and menu.session_date == TODAY and menu.spot == SPOT
    assert menu.unit_usd == pytest.approx(588.867)
    assert menu.items and menu.items[0]["letter"] == "A"
    assert [i["letter"] for i in menu.items] == list("ABCDEFGH")[: len(menu.items)]
    for item in menu.items:
        assert item["contracts"] >= 1 and item["cost"] <= menu.unit_usd + 1e-6
        assert 30 <= item["dte"] <= 90 and item["legs"][0]["action"] == "BUY"
        assert {"con_id", "strike", "bid", "ask", "delta"} <= set(item["legs"][0])
    assert 0 < ib.max_open <= 10 and not ib.open


async def test_the_menu_is_for_the_next_session_not_the_weekend(ib) -> None:
    friday = datetime(2026, 12, 4, 19, 45, tzinfo=UTC)  # 14:45 ET
    await capture.capture_once(ib, friday, cfg=CFG)
    assert store.load_hp_menu(date(2026, 12, 7)) is not None  # Monday
    assert store.load_hp_menu(date(2026, 12, 5)) is None


async def test_a_late_run_of_the_last_slot_still_builds_it(ib) -> None:
    await capture.capture_once(ib, datetime(2026, 12, 2, 20, 50, tzinfo=UTC), cfg=CFG)  # 15:50 ET
    assert store.load_hp_menu(SEND_DAY) is not None


async def test_an_empty_menu_is_stored_empty(hedge_db, monkeypatch) -> None:
    fake = _install(monkeypatch, spread=0.9)  # every quote 90% wide: nothing is on the menu
    out = await capture.capture_once(fake, LAST, cfg=CFG)
    menu = store.load_hp_menu(SEND_DAY)
    assert menu is not None and menu.items == [] and "hp" not in out.errors


async def test_an_unknown_unit_stores_an_empty_menu(ib) -> None:
    cfg = HedgeCfg(hp=HedgeHpCfg(enabled=True))  # no nlv0_usd and no run boundary in this DB
    await capture.capture_once(ib, LAST, cfg=cfg)
    menu = store.load_hp_menu(SEND_DAY)
    assert menu is not None and menu.items == [] and menu.unit_usd == 0.0


async def test_hp_off_captures_nothing(ib) -> None:
    await capture.capture_once(ib, LAST, cfg=HedgeCfg())  # hp.enabled ships false
    assert store.load_hp_menu(SEND_DAY) is None
    assert not [r for r in store.load_quotes() if r.item_key == capture.HP_MARK_KEY]


async def test_a_failed_hp_capture_never_stops_the_bridges(ib, monkeypatch) -> None:
    async def boom(*_a, **_k):
        raise RuntimeError("no chain")

    monkeypatch.setattr(capture, "capture_hp", boom)
    out = await capture.capture_once(ib, LAST, cfg=CFG)
    assert set(out.rows) == {"XND", "QQQ"} and out.errors["hp"].startswith("RuntimeError")


async def test_hp_rows_never_look_like_a_default_item(ib) -> None:
    """The R-G3 gate and the H4 report read ``is_default`` rows: HP's menu is never one."""
    await capture.capture_once(ib, LAST, cfg=CFG)
    assert all(r.item_key != capture.HP_MARK_KEY or not r.is_default for r in store.load_quotes())


def _shadow_decision(menu_id: int, letter: str) -> None:
    store.record_hp_decision(
        session_date=TODAY - timedelta(days=1),
        menu_id=menu_id,
        letter=letter,
        status="shadow",
        reasons=["hp_gate_shut"],
    )


def _menu_with(strikes: list[tuple[float, float | None]], *, expiry: date = FAR) -> int:
    items = []
    for n, (long_k, short_k) in enumerate(strikes):
        legs = [{"action": "BUY", "con_id": int(long_k * 10), "strike": long_k}]
        if short_k is not None:
            legs.append({"action": "SELL", "con_id": int(short_k * 10), "strike": short_k})
        items.append(
            {
                "letter": "ABCDEFGH"[n],
                "kind": "vertical" if short_k else "outright",
                "expiry": expiry.isoformat(),
                "legs": legs,
            }
        )
    return store.record_hp_menu(
        session_date=TODAY - timedelta(days=2),
        send_day=TODAY - timedelta(days=1),
        instrument="XND",
        spot=SPOT,
        unit_usd=588.0,
        items=items,
    )


def _marks() -> list[store.QuoteRecord]:
    return [r for r in store.load_quotes(instrument="XND") if r.item_key == capture.HP_MARK_KEY]


async def test_marks_are_captured_for_open_and_shadow_legs(ib) -> None:
    seed_open_hedge(
        hedge_candidate(
            "hp20261201-a",
            instrument="XND",
            con_id=2250,
            strike=225.0,
            order_ref="hedge:claude:hp20261201-a",
        )
    )
    menu_id = _menu_with([(230.0, 200.0)])
    _shadow_decision(menu_id, "A")
    await capture.capture_once(ib, LAST, cfg=CFG)
    rows = _marks()
    assert {(r.strike, r.leg) for r in rows} == {(225.0, "long"), (230.0, "long"), (200.0, "short")}
    for r in rows:
        assert r.session_date == TODAY and r.expiry == FAR and r.right == "P"
        assert r.spot == SPOT and r.mid is not None and not r.is_default and r.iv == 0.2
    assert 0 < ib.max_open <= 10 and not ib.open


async def test_a_shadow_leg_inside_the_exit_window_is_not_marked(ib) -> None:
    menu_id = _menu_with([(230.0, None)], expiry=TODAY + timedelta(days=21))
    _shadow_decision(menu_id, "A")
    await capture.capture_once(ib, LAST, cfg=CFG)
    assert _marks() == []


async def test_only_a_shadow_decision_is_marked_not_a_refused_one(ib) -> None:
    menu_id = _menu_with([(230.0, None)])
    store.record_hp_decision(
        session_date=TODAY - timedelta(days=1),
        menu_id=menu_id,
        letter="A",
        status="refused",
        reasons=["hp_no_unit"],
    )
    await capture.capture_once(ib, LAST, cfg=CFG)
    assert _marks() == []


async def test_the_mark_capture_is_capped_at_twenty_contracts_newest_first(ib) -> None:
    menu_id = _menu_with([(float(k), float(k) - 40.0) for k in (240, 235, 230, 225, 220, 215)])
    # six items x two legs = twelve contracts per menu; two menus make twenty-four distinct
    other = _menu_with([(float(k), float(k) - 60.0) for k in (250, 245, 242, 241, 238, 232)])
    for letter in "ABCDEF":
        _shadow_decision(menu_id, letter)
    for letter in "ABCDEF":
        _shadow_decision(other, letter)
    await capture.capture_once(ib, LAST, cfg=CFG)
    rows = _marks()
    assert len(rows) == capture.HP_MARK_MAX == 20
    # the newest decisions' legs are the ones kept: the second menu's twelve come first
    assert {r.strike for r in rows} >= {250.0, 190.0, 232.0, 172.0}


def test_the_capture_module_still_has_no_order_path() -> None:
    text = Path(capture.__file__).read_text()
    assert ".reqMktData(" not in text and "req_fresh_mkt_data(" in text
    assert "placeOrder" not in text and "LimitOrder" not in text
