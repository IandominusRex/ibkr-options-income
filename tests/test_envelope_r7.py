"""Run 2 foundations Section B: R7's second glide and the S20 limit; R11's underwater rule."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from src.analytics.shock import measure
from src.common.envelope_types import BookLine, ShockInputs
from src.engine import envelope as env
from src.engine.regime_limits import underwater_stacking
from src.storage import envelope_state as st

DAY = date(2026, 11, 18)
NLV = 1_000_000.0


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _two_phase(s10_start: float = 15.0) -> st.GlideRecord:
    return st.GlideRecord(DAY, s10_start, 1.25, 13, 15.0, 1.25, 10.0, 26)


def test_the_second_glide_steps_from_week_13_to_10_percent_at_week_26() -> None:
    rec = _two_phase()
    assert st.limits_on(rec, DAY)[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13 + 6))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 14))[0] == pytest.approx(15.0 - 5.0 / 13)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 20))[0] == pytest.approx(15.0 - 5.0 * 7 / 13)
    for days in (7 * 26, 7 * 26 + 1, 900):
        assert st.limits_on(rec, DAY + timedelta(days=days)) == pytest.approx((10.0, 1.25))
    assert st.glide_end(rec) == DAY + timedelta(days=182)
    assert st.glide_span(rec, DAY + timedelta(days=400)).week == 26


def test_the_first_glide_ends_at_week_13_whatever_the_second_does() -> None:
    rec = _two_phase()
    assert rec.weeks == 13  # `weeks` stays the first phase's length; `weeks2` is the last
    assert st.first_glide_end(rec) == DAY + timedelta(days=91)
    assert st.glide_end(rec) == DAY + timedelta(days=182)
    one_phase = st.GlideRecord(DAY, 15.0, 1.25, 13, 15.0, 1.25)
    assert st.first_glide_end(one_phase) == st.glide_end(one_phase) == DAY + timedelta(days=91)


def test_a_first_phase_above_target_still_reaches_15_at_week_13() -> None:
    rec = _two_phase(24.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 6))[0] == pytest.approx(24.0 - 9.0 * 6 / 13)


def test_a_one_phase_record_written_before_r7_still_reads() -> None:
    raw = (
        '{"start_date": "2026-11-18", "s10_start": 23.0, "uew_start": 1.37, "weeks": 13, '
        '"s10_target": 15.0, "uew_target": 1.25}'
    )
    rec = st.parse_glide(raw)
    assert rec.s10_target2 is None and rec.weeks2 is None
    assert st.limits_on(rec, DAY + timedelta(days=400))[0] == pytest.approx(15.0)
    assert st.parse_glide(st._dump(_two_phase())) == _two_phase()


def test_a_new_glide_carries_the_second_phase(monkeypatch) -> None:
    from src.storage import envelope_switches as sw

    sw.set_switch("envelope_enforce", "on", source="cli")
    rec = st.start_glide(measure(_inputs()), DAY)
    assert (rec.s10_target2, rec.weeks2) == (10.0, 26)


def test_the_example_config_carries_r7_and_r11() -> None:
    from src.common.config import get_envelope_cfg

    cfg = get_envelope_cfg()
    assert (cfg.s10_target2_pct, cfg.glide2_end_week, cfg.s20_limit_pct) == (10.0, 26, 25.0)
    assert (cfg.stacking.underwater_block_pct, cfg.stacking.underwater_atr) == (10.0, 2.0)


def test_the_config_refuses_a_second_target_above_the_first() -> None:
    from src.common.config import RiskEnvelopeCfg

    with pytest.raises(ValueError):
        RiskEnvelopeCfg(s10_target_pct=15.0, s10_target2_pct=16.0)
    with pytest.raises(ValueError):
        RiskEnvelopeCfg(glide_weeks=13, glide2_end_week=13)


def test_admits_refuses_s20_over_25_percent_even_under_l_of_t() -> None:
    # 1,466 QQQ shares at $500 (beta 1.5) = $733k: S10 11%, S20 22%, U_ew 0.73. Six 470 puts lift
    # S20 over 25 while S10 stays under its 15 limit and U_ew under 1.25: only s20_budget binds.
    book = _inputs(BookLine("QQQ", "stock", 1466, 500.0))
    before = measure(book)
    room = st.room_for(before, enforce="record", t20_on=False, today=DAY, may_start=False)
    assert room.s20_limit == 25.0 and room.s20_gross == pytest.approx(before.s20)
    put = BookLine("QQQ", "short_put", 6, 500.0, strike=470.0, dte=30, iv=0.25)
    after = measure(replace(book, lines=book.lines + (put,)))
    assert after.s10 < room.s10_limit and after.s20 > 25.0 and after.uew < room.uew_limit
    assert env.admits(room, book, [put]) == [env.S20_BUDGET]


def test_a_trade_that_lowers_s20_passes_above_the_limit() -> None:
    book = _inputs(BookLine("QQQ", "stock", 2000, 500.0))  # S20 30% already
    room = st.room_for(measure(book), enforce="record", t20_on=False, today=DAY, may_start=False)
    call = BookLine("QQQ", "short_call", 5, 500.0, strike=520.0, dte=30, iv=0.25)
    assert env.S20_BUDGET not in env.admits(room, book, [call])


def test_with_added_carries_s20_and_the_snapshot_stores_its_limit() -> None:
    book = _inputs(BookLine("QQQ", "stock", 1000, 500.0))
    room = st.room_for(measure(book), enforce="record", t20_on=False, today=DAY, may_start=False)
    put = BookLine("QQQ", "short_put", 2, 500.0, strike=480.0, dte=30, iv=0.25)
    room2, _ = env.with_added(room, book, [put])
    assert room2.s20_gross > room.s20_gross and room2.s20_limit == 25.0
    env.record_snapshot(measure(book), room, "stored", nlv=NLV)
    snap = st.latest_snapshot("stored")
    assert snap is not None and snap.s20_limit == 25.0


@pytest.mark.parametrize(
    ("shares", "held", "spot", "basis", "atr", "want"),
    [
        (0, 0.0, 50.0, 80.0, 2.0, "none"),  # no shares: the per-name rule judges it
        (1000, 120_000.0, 100.0, 105.0, 3.0, "none"),  # 5 under, 2 ATR = 6: not that far
        (1000, 120_000.0, 100.0, 107.0, 3.0, "block"),  # 7 under, >= 10% of NLV
        (1000, 99_000.0, 99.0, 107.0, 3.0, "halve"),  # 8 under, 9.9% of NLV
        (1000, 100_000.0, 100.0, 107.0, 3.0, "block"),  # exactly 10%: block
        (1000, 50_000.0, 50.0, None, 3.0, "block"),  # no basis: fail closed
        (1000, 50_000.0, 50.0, 60.0, None, "block"),  # no ATR: fail closed
    ],
)
def test_underwater_stacking(shares, held, spot, basis, atr, want) -> None:
    got = underwater_stacking(
        shares=shares, held_usd=held, nlv=NLV, spot=spot, basis=basis, atr14=atr,
        block_pct=10.0, underwater_atr=2.0,
    )  # fmt: skip
    assert got == want


def _seed_stock_exec(exec_id: str, sym: str, qty: float, price: float, book: str) -> None:
    from src.storage.db import session_scope
    from src.storage.models import BrokerExecutionRow

    with session_scope() as s:
        s.add(
            BrokerExecutionRow(
                dedupe_key=f"k:{exec_id}", source_kind="exec", source="live", exec_id=exec_id,
                trade_time=datetime(2026, 11, 10, 15, 0), trade_date=date(2026, 11, 10),
                contract_ident=sym, underlying=sym, sec_type="STK", currency="USD",
                quantity=qty, price=price, proceeds=-qty * price, book=book,
            )
        )  # fmt: skip


def _seed_bars(sym: str, n: int, close: float = 100.0) -> None:
    from src.storage.price_history import Bar, append_bars

    start = date(2026, 10, 1)
    append_bars(
        sym,
        [
            Bar(start + timedelta(days=i), close, close + 2.0, close - 2.0, close, 1_000.0)
            for i in range(n)
        ],
    )


def test_book_shares_counts_one_books_executions() -> None:
    from src.storage.wheel_shares import book_shares

    _seed_stock_exec("a", "NVDA", 100, 90.0, "value")
    _seed_stock_exec("b", "NVDA", 100, 110.0, "value")
    _seed_stock_exec("c", "NVDA", 50, 200.0, "les")
    _seed_stock_exec("d", "NVDA", 70, 50.0, "manual")
    got = book_shares("value", ["nvda", "AMD"])
    assert (got["NVDA"].shares, got["NVDA"].avg_cost) == (200.0, 100.0)
    assert (got["AMD"].shares, got["AMD"].avg_cost) == (0.0, None)
    assert book_shares("les", ["NVDA"])["NVDA"].shares == 50.0
    assert book_shares("value", []) == {}


def test_the_context_carries_underwater_facts_for_every_book(monkeypatch) -> None:
    from src.common.books import ValueExposure
    from src.common.schemas import PositionSnapshot
    from src.regime import context as rctx

    _seed_stock_exec("l1", "NVDA", 300, 90.0, "les")  # LES shares in a name the wheel holds
    _seed_stock_exec("v1", "AMD", 1000, 80.0, "value")  # a value-only name
    _seed_stock_exec("l2", "TQQQ", 10, 60.0, "les")  # an LES-only name with no bars
    for sym in ("NVDA", "AMD"):
        _seed_bars(sym, 30)
    monkeypatch.setattr(
        rctx, "value_exposure",
        lambda: ValueExposure(active=True, readable=True, by_name={"AMD": 80_000.0}),
    )  # fmt: skip
    wheel = [
        PositionSnapshot(symbol="NVDA", sec_type="STK", position=500, avg_cost=100.0),
        PositionSnapshot(symbol="NVDA P", sec_type="OPT", position=-1, avg_cost=1.0,
                         underlying="NVDA"),
    ]  # fmt: skip
    facts = rctx._underwater_facts(wheel)
    assert set(facts) == {"NVDA", "AMD", "TQQQ"}
    nvda = facts["NVDA"]
    assert (nvda.other_shares, nvda.other_cost, nvda.basis) == (300.0, 90.0, 100.0)
    assert nvda.atr14 == pytest.approx(4.0, rel=0.05)  # a constant 4-point range
    amd = facts["AMD"]
    assert (amd.other_shares, amd.other_cost, amd.basis) == (1000.0, 80.0, None)
    assert facts["TQQQ"].atr14 is None  # no bars: unknown, never zero


def test_a_value_book_that_is_off_adds_none_of_its_shares(monkeypatch) -> None:
    from src.common.schemas import PositionSnapshot
    from src.regime import context as rctx

    _seed_stock_exec("v1", "NVDA", 1000, 80.0, "value")
    wheel = [PositionSnapshot(symbol="NVDA", sec_type="STK", position=500, avg_cost=100.0)]
    assert rctx._underwater_facts(wheel)["NVDA"].other_shares == 0.0  # value.book.enabled false


def test_the_context_fills_facts_only_for_a_caller_that_passes_its_positions() -> None:
    from src.common.schemas import PositionSnapshot
    from src.regime.context import build_sizing_context
    from src.storage.db import session_scope

    held = [PositionSnapshot(symbol="NVDA", sec_type="STK", position=500, avg_cost=100.0)]
    with session_scope() as session:
        bare = build_sizing_context(now=datetime.now(UTC), session=session, for_send=True)
        sent = build_sizing_context(
            now=datetime.now(UTC), session=session, for_send=True, positions=held
        )
    assert bare is not None and bare.underwater == {}
    assert sent is not None and sent.underwater["NVDA"].basis == 100.0


def _inputs(*lines: BookLine) -> ShockInputs:
    return ShockInputs(
        lines=tuple(lines), betas={"SPY": 1.0, "QQQ": 1.5}, betas_smh={"SPY": 0.8, "QQQ": 1.2},
        leverage={}, governing={}, tech_linked=frozenset(), semis=frozenset(), nlv=NLV,
    )  # fmt: skip
