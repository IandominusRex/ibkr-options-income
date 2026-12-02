"""Mastermind B2 Task 23: HP's cycle (spec §10.7; plan R-G5, R-G6). Every broker object is a fake:
nothing connects to IBKR and no order is placed. The Rules Engine's check is the real one."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.common import hedge_view
from src.common.config import get_config
from src.common.schemas import HedgeContext, HedgeLeg, Verdict
from src.hedge import executor, hp, store
from src.hedge.hp_menu import contracts_for_unit
from src.mastermind import store as mm
from src.storage import hp_state
from tests.test_hedge_book import hedge_candidate, seed_open_hedge
from tests.test_plan_view import mmdb  # noqa: F401  (fixture)

# Wednesday 2026-12-02: 15:05Z is 10:05 ET, inside the send window
NOW = datetime(2026, 12, 2, 15, 5, tzinfo=UTC)
TODAY = date(2026, 12, 2)
UNIT = 588.867
EXPIRY = date(2027, 1, 15)

ITEM_A = {
    "letter": "A",
    "item_key": "P245@20270115",
    "kind": "outright",
    "expiry": EXPIRY.isoformat(),
    "dte": 44,
    "legs": [
        {
            "action": "BUY",
            "con_id": 2451,
            "strike": 245.0,
            "bid": 4.5,
            "ask": 4.7,
            "delta": -0.28,
            "iv": 0.2,
        }
    ],
    "debit": 4.6,
    "contracts": 1,
    "cost": 460.0,
    "payoff_per_dollar": {"S10": 0.0, "S20": 1.0},
}
ITEM_B = {  # a cheap item: two contracts at a unit
    "letter": "B",
    "item_key": "P232@20270115",
    "kind": "outright",
    "expiry": EXPIRY.isoformat(),
    "dte": 44,
    "legs": [
        {
            "action": "BUY",
            "con_id": 2321,
            "strike": 232.0,
            "bid": 2.4,
            "ask": 2.6,
            "delta": -0.17,
            "iv": 0.2,
        }
    ],
    "debit": 2.5,
    "contracts": 2,
    "cost": 500.0,
    "payoff_per_dollar": {"S10": 0.0, "S20": 2.0},
}


class FakeIB:
    def __init__(self) -> None:
        self.disconnected = False

    def disconnect(self) -> None:
        self.disconnected = True


class Env:
    """The cycle's world: a stored menu, a started HP, a calm base context and fake executor."""

    def __init__(self) -> None:
        self.mid_scale = 1.0  # the re-quote's mids as a multiple of the menu's
        self.held: dict[str, float] = {}
        self.p7_open = False
        self.sent: list[Any] = []
        self.gate_calls: list[tuple[str, list[str]]] = []
        self.ib = FakeIB()
        self.connects = 0
        self.said: list[str] = []

    async def connect(self, cfg: Any) -> FakeIB:
        self.connects += 1
        return self.ib


def _base_ctx(env: Env) -> HedgeContext:
    return HedgeContext(
        now=datetime.now(UTC),
        nlv0=0.0,
        vix_close=18.0,
        vxn_close=22.0,
        vxn_p90=30.0,
        book_beta_delta=1_000_000.0,
        instrument_beta=1.0,
        held_contracts=dict(env.held),
    )


@pytest.fixture()
def env(hedge_db, mmdb, monkeypatch):  # noqa: F811
    e = Env()
    risk = get_config().risk
    monkeypatch.setitem(
        risk, "hedge", {**(risk.get("hedge") or {}), "hp": {"enabled": True, "nlv0_usd": 588_867.0}}
    )
    monkeypatch.setattr("src.storage.stabilisation.gate_open", lambda today=None: e.p7_open)
    monkeypatch.setattr(
        "src.ibkr.portfolio.get_account_snapshot_async",
        AsyncMock(return_value=SimpleNamespace(net_liquidation=588_867.0)),
    )

    async def book_inputs(ib: Any, nlv: float) -> Any:
        return SimpleNamespace(betas={"XND": 1.0})

    async def build_context(ib: Any, **kw: Any) -> HedgeContext:
        base = _base_ctx(e)
        # quotes are fresh at the moment the gate runs, as they are in the cycle
        return base.model_copy(update={"now": datetime.now(UTC)})

    monkeypatch.setattr(hp.hedge_context, "book_inputs", book_inputs)
    monkeypatch.setattr(hp.hedge_context, "build_context", build_context)
    monkeypatch.setattr(
        hp.hedge_context, "read_stress", lambda cfg: SimpleNamespace(vix_close=18.0)
    )
    monkeypatch.setattr(hp.executor, "resolve_working", AsyncMock(return_value=0))

    async def quote(ib: Any, cand: Any, **kw: Any) -> Any:
        legs = []
        for leg in cand.legs:
            mid = ((leg.bid or 1.0) + (leg.ask or 1.0)) / 2.0 * e.mid_scale
            legs.append(
                HedgeLeg(
                    **{
                        **leg.model_dump(),
                        "bid": mid * 0.98,
                        "ask": mid * 1.02,
                        "quoted_at": datetime.now(UTC),
                    }
                )
            )
        return executor.refreshed(cand, legs)

    async def execute(ib: Any, cand: Any, *, gate: Any, **kw: Any) -> Any:
        verdict = await gate(cand)  # the send-time gate, on the candidate as it would be sent
        e.gate_calls.append(("send", list(verdict.reasons)))
        if verdict.verdict != Verdict.PASS:
            return executor.HedgeOrderResult("refused", cand, reasons=list(verdict.reasons))
        e.sent.append(cand)
        return executor.HedgeOrderResult(
            "filled", cand, order_id=7, filled=float(cand.contracts), avg_price=abs(cand.debit)
        )

    real_gate = hp.hedge_context.gate

    def spy_gate(ctx: Any, cand: Any) -> Any:
        verdict = real_gate(ctx, cand)
        e.gate_calls.append(("gate", list(verdict.reasons)))
        return verdict

    monkeypatch.setattr(hp.hedge_context, "gate", spy_gate)
    monkeypatch.setattr(hp.executor, "quote_candidate", quote)
    monkeypatch.setattr(hp.executor, "execute_hedge", execute)
    hp_state.start(TODAY - timedelta(days=1))  # one unit banked on the 2nd
    return e


def _menu(items: list | None = None, *, send_day: date = TODAY) -> int:
    return store.record_hp_menu(
        session_date=send_day - timedelta(days=1),
        send_day=send_day,
        instrument="XND",
        spot=260.0,
        unit_usd=UNIT,
        items=[ITEM_A, ITEM_B] if items is None else items,
    )


def _letter(menu_id: int, letter: str, *, kind: str = "brief", at: datetime | None = None) -> int:
    created = (at or datetime(2026, 12, 1, 22, 30, tzinfo=UTC)).replace(tzinfo=None)
    with mm.mastermind_session() as s:
        row = mm.MmBriefRow(run_id=1, kind=kind, day=TODAY, backend="cli", created_at=created)
        s.add(row)
        s.flush()
        s.add(mm.MmHpLetterRow(brief_id=row.id, day=TODAY, menu_id=menu_id, letter=letter))
        return int(row.id)


async def _cycle(env: Env, now: datetime = NOW, **kw: Any) -> hp.HpCycle:
    notes: list[str] = []

    async def notify(text: str) -> None:
        notes.append(text)

    out = await hp.run_hp_cycle(now=now, connect=env.connect, notify=notify, **kw)
    env.said.extend(notes)
    return out


def _decisions() -> list[store.HpDecisionRecord]:
    return store.hp_decisions()


# --------------------------------------------------------------------------- #
# Idle states
# --------------------------------------------------------------------------- #


async def test_hp_idles_in_live(env, monkeypatch) -> None:
    from src.common.config import Config

    _letter(_menu(), "A")
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    assert (await _cycle(env)).state == "live"
    assert env.connects == 0 and _decisions() == []


async def test_hp_idles_when_off(env, monkeypatch) -> None:
    _letter(_menu(), "A")
    monkeypatch.setitem(get_config().risk, "hedge", {"hp": {"enabled": False}})
    assert (await _cycle(env)).state == "off"
    assert env.connects == 0 and _decisions() == []


async def test_an_unstarted_hp_does_nothing(env, monkeypatch) -> None:
    monkeypatch.setattr(hp_state, "get", lambda: hp_state.HpState())
    _letter(_menu(), "A")
    out = await _cycle(env)
    assert out.state == "idle" and "not_started" in out.notes and _decisions() == []
    assert env.connects == 0


async def test_outside_the_window_and_with_no_amendment_nothing_happens(env) -> None:
    _letter(_menu(), "A")
    assert (await _cycle(env, datetime(2026, 12, 2, 16, 0, tzinfo=UTC))).state == "idle"  # 11:00 ET
    assert (await _cycle(env, datetime(2026, 12, 2, 14, 59, tzinfo=UTC))).state == "idle"  # 09:59
    assert _decisions() == [] and env.connects == 0


async def test_a_day_with_no_menu_does_nothing(env) -> None:
    assert (await _cycle(env)).state == "idle" and _decisions() == []


# --------------------------------------------------------------------------- #
# The decision
# --------------------------------------------------------------------------- #


async def test_no_buy_records_a_decision_and_sends_nothing(env) -> None:
    menu_id = _menu()  # no letter stored: N
    out = await _cycle(env)
    assert out.state == "idle" and out.sent == 0 and env.connects == 0 and env.sent == []
    (d,) = _decisions()
    assert (d.menu_id, d.letter, d.status, d.session_date) == (menu_id, "N", "no_buy", TODAY)


async def test_a_shut_gate_records_a_shadow_decision_and_sends_nothing(env) -> None:
    menu_id = _menu()
    _letter(menu_id, "A")
    out = await _cycle(env)
    assert out.state == "ran" and out.sent == 0 and env.sent == [] and env.ib.disconnected
    (d,) = _decisions()
    assert (d.letter, d.status, d.contracts) == ("A", "shadow", 1)
    assert d.reasons == ["hp_gate_shut"]
    assert (
        d.debit == pytest.approx(4.6) and d.unit_usd == pytest.approx(UNIT) and d.vix_close == 18.0
    )
    assert [kind for kind, _ in env.gate_calls] == ["gate"]  # decided, never reached the send gate


async def test_an_open_gate_sends_one_unit_through_both_gates(env) -> None:
    env.p7_open = True
    menu_id = _menu()
    _letter(menu_id, "A")
    out = await _cycle(env)
    assert out.state == "ran" and out.sent == 1
    (cand,) = env.sent
    assert cand.order_ref.startswith("hedge:claude:hp") and cand.hedge_id.startswith("hp")
    assert cand.intent == "open" and cand.contracts == 1 and cand.cost <= UNIT + 1e-6
    # the decision-time check, then the executor's own re-gate at send time: two Rules Engine
    # runs on HP's context, each passing, before the (fake) order goes out
    assert env.gate_calls == [("gate", []), ("gate", []), ("send", [])]
    (d,) = _decisions()
    assert (d.status, d.hedge_id, d.order_id, d.contracts) == ("sent", cand.hedge_id, 7, 1)


async def test_a_dearer_requote_lowers_the_count_never_raises_it(env) -> None:
    env.p7_open = True
    _letter(_menu(), "B")  # the menu: 2 contracts at 2.50
    env.mid_scale = 2.0  # the re-quote's debit doubles: one unit buys one
    out = await _cycle(env)
    (cand,) = env.sent
    assert cand.contracts == 1 and out.sent == 1
    assert hp.contracts_now(2, UNIT, 5.0, 100) == 1  # 1.18 -> 1
    assert hp.contracts_now(2, UNIT, 2.0, 100) == 2  # a cheaper quote never raises the count
    assert hp.contracts_now(2, UNIT, 1.0, 100) == 2  # (it would allow 5; the menu's 2 is the cap)
    assert hp.contracts_now(2, UNIT, 7.0, 100) == 0
    assert contracts_for_unit(UNIT, 7.0, 100) == 0


async def test_a_requote_that_buys_no_whole_contract_sends_nothing(env, monkeypatch) -> None:
    env.p7_open = True
    _letter(_menu(), "B")
    env.mid_scale = 3.0  # 7.50: $750 for one contract, over the unit
    out = await _cycle(env)
    assert out.sent == 0 and env.sent == []
    (d,) = _decisions()
    assert (d.status, d.reasons, d.contracts) == ("refused", ["hp_spend"], 0)


async def test_a_letter_for_another_menu_is_no_buy(env) -> None:
    env.p7_open = True
    menu_id = _menu()
    _letter(menu_id + 1, "A")  # a letter for a menu the hedge side does not hold
    await _cycle(env)
    (d,) = _decisions()
    assert (d.letter, d.status) == ("N", "no_buy") and env.sent == []


async def test_a_letter_not_on_the_menu_is_no_buy(env) -> None:
    env.p7_open = True
    menu_id = _menu([ITEM_A])
    _letter(menu_id, "B")
    await _cycle(env)
    assert [(d.letter, d.status) for d in _decisions()] == [("N", "no_buy")] and env.sent == []


async def test_a_unit_gate_reason_is_refused_not_shadow(env, monkeypatch) -> None:
    """With the P7 gate shut AND no banked unit, a real HP would not have bought either."""
    monkeypatch.setattr(
        hp.hedge_view, "hp_buys", lambda: [date(2026, 12, 1)]
    )  # the one unit is spent
    _letter(_menu(), "A")
    await _cycle(env)
    (d,) = _decisions()
    assert d.status == "refused" and "hp_no_unit" in d.reasons and "hp_gate_shut" in d.reasons
    assert env.sent == []


def _hp_candidate(hedge_id: str, *, expiry: date | None = None, contracts: int = 1):
    cand = hedge_candidate(
        hedge_id,
        order_ref=f"hedge:claude:{hedge_id}",
        instrument="XND",
        con_id=9101,
        contracts=contracts,
        debit=2.0,
    )
    if expiry is not None:
        cand = cand.model_copy(
            update={"legs": [leg.model_copy(update={"expiry": expiry}) for leg in cand.legs]}
        )
    return cand


async def test_one_decision_a_session(env) -> None:
    env.p7_open = True
    _letter(_menu(), "A")
    await _cycle(env)
    again = await _cycle(env, NOW + timedelta(minutes=5))
    assert again.state == "idle" and again.sent == 0
    assert len(_decisions()) == 1 and len(env.sent) == 1


async def test_an_amendment_letter_gets_its_own_decision(env) -> None:
    env.p7_open = True
    menu_id = _menu()
    await _cycle(env)  # 10:05: the brief said N
    assert [d.status for d in _decisions()] == ["no_buy"]
    amended_at = datetime(2026, 12, 2, 16, 0, tzinfo=UTC)  # 11:00 ET, outside the window
    _letter(menu_id, "A", kind="amend", at=amended_at)
    out = await _cycle(env, amended_at + timedelta(minutes=10))
    assert out.sent == 1 and [d.status for d in _decisions()] == ["no_buy", "sent"]
    # 31 minutes after the amendment its window is over, and the decision is made anyway
    assert (await _cycle(env, amended_at + timedelta(minutes=31))).state == "idle"


async def test_an_amendment_after_the_window_closes_is_not_sent(env) -> None:
    env.p7_open = True
    menu_id = _menu()
    amended_at = datetime(2026, 12, 2, 16, 0, tzinfo=UTC)
    _letter(menu_id, "A", kind="amend", at=amended_at)
    assert (await _cycle(env, amended_at + timedelta(minutes=45))).state == "idle"
    assert _decisions() == [] and env.sent == []


async def test_a_running_scan_defers_a_buy(env) -> None:
    env.p7_open = True
    menu_id = _menu()
    _letter(menu_id, "A")
    out = await _cycle(env, scan_running=True)
    assert out.state == "scan" and env.connects == 0 and _decisions() == []
    assert (await _cycle(env)).sent == 1  # the next cycle sends it


async def test_a_missing_hedge_client_id_does_not_connect(env, monkeypatch) -> None:
    _letter(_menu(), "A")
    cfg = get_config()
    monkeypatch.setattr(
        cfg.ibkr, "client_ids", {k: v for k, v in cfg.ibkr.client_ids.items() if k != "hedge"}
    )
    assert (await _cycle(env)).state == "no_client_id" and env.connects == 0


# --------------------------------------------------------------------------- #
# Exits
# --------------------------------------------------------------------------- #


async def test_hp_puts_are_sold_at_21_days(env) -> None:
    env.p7_open = True
    due = _hp_candidate("hp20261110-a", expiry=TODAY + timedelta(days=21))
    later = _hp_candidate("hp20261111-b", expiry=TODAY + timedelta(days=22))
    seed_open_hedge(due)
    seed_open_hedge(later)
    env.held = {"hp20261110-a": 1.0, "hp20261111-b": 1.0}
    out = await _cycle(env)
    assert out.state == "ran" and out.closed == 1
    (sale,) = env.sent
    assert sale.intent == "close" and sale.closes == "hp20261110-a" and sale.contracts == 1
    assert sale.order_ref.startswith("hedge:claude:hp20261110-a")


async def test_a_sale_the_broker_cannot_cover_is_not_sent(env) -> None:
    seed_open_hedge(_hp_candidate("hp20261110-a", expiry=TODAY + timedelta(days=10)))
    env.held = {}  # IBKR holds none
    out = await _cycle(env)
    assert out.closed == 0 and env.sent == []


async def test_an_expired_cash_settled_position_is_booked_not_sold(env) -> None:
    seed_open_hedge(_hp_candidate("hp20261101-a", expiry=TODAY - timedelta(days=1)))
    store.record_capture(
        [
            store.QuoteRecord(
                captured_at=datetime(2026, 12, 1, 19, 45, tzinfo=UTC),
                session_date=date(2026, 12, 1),
                instrument="XND",
                item_key="P1@x",
                leg="long",
                is_default=False,
                con_id=1,
                strike=1.0,
                right="P",
                expiry=EXPIRY,
                spot=200.0,
                bid=1.0,
                ask=1.1,
                bid_size=1,
                ask_size=1,
                mid=1.05,
                delta=-0.2,
            )
        ]
    )
    await _cycle(env)
    assert env.sent == []
    assert [h for h in hedge_view.open_hedges(source="hp") or [] if h.contracts > 0] == []


# --------------------------------------------------------------------------- #
# The gate keeps a bridge's hands off it
# --------------------------------------------------------------------------- #


def test_the_bridges_context_cannot_send_an_hp_order() -> None:
    from src.hedge import context as hedge_context
    from src.hedge import manager

    cand = hp.candidate_for(
        store.HpMenuRecord(1, NOW, TODAY, TODAY, "XND", 260.0, UNIT, [ITEM_A]), "A", 1, NOW
    )
    assert cand is not None and cand.order_ref.startswith("hedge:claude:hp")
    bridge_ctx = HedgeContext(now=NOW, nlv0=650_000.0, vix_close=18.0, vxn_close=22.0, vxn_p90=30.0)
    assert "hedge_claude_reserved" in hedge_context.gate(bridge_ctx, cand).reasons
    # and the bridge's own builders only ever mint a plain ``hedge:`` ref
    assert manager._new_id(TODAY).startswith("h2") and not hedge_view.is_hp(manager._new_id(TODAY))


def test_the_candidate_is_the_menus_item_at_the_given_count() -> None:
    menu = store.HpMenuRecord(1, NOW, TODAY, TODAY, "XND", 260.0, UNIT, [ITEM_A, ITEM_B])
    cand = hp.candidate_for(menu, "B", 2, NOW)
    assert cand is not None
    assert (cand.instrument, cand.kind, cand.contracts, cand.dte) == ("XND", "outright", 2, 44)
    assert cand.legs[0].con_id == 2321 and cand.legs[0].strike == 232.0
    assert cand.max_loss == pytest.approx(2.5 * 100 * 2) and cand.spot == 260.0
    assert hp.candidate_for(menu, "C", 1, NOW) is None


def test_the_intraday_loop_runs_hp_after_the_bridge_on_the_scan_flag() -> None:
    """The wiring: the loop calls HP's cycle right after the bridge's, passing whether a scan is
    running, and a failure of it is logged and never stops the loop."""
    from pathlib import Path

    text = Path("src/notify/approval_service.py").read_text()
    loop = text[text.index("async def _intraday_scan_loop") :]
    bridge = loop.index("await run_hedge_cycle(")
    hp_call = loop.index("await run_hp_cycle(")
    triggers = loop.index("src.storage.mastermind_triggers import detect")
    assert bridge < hp_call < triggers
    assert 'scan_running=bool(bot_data.get("scan_running"))' in loop[hp_call : hp_call + 120]
    assert "HP cycle failed" in loop[hp_call : hp_call + 300]
