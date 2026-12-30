"""Mastermind B2 Task 24: HP's and C1's record on captured quotes, and HP's breaker (spec §10.7,
§11.11, §11.12; plan R-G8, R-G9). Every quote is a stored capture row; nothing connects to IBKR."""

from __future__ import annotations

import ast
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.common.config import HedgeHpCfg
from src.hedge import hp, hp_record, store
from src.hedge.hp_record import Mark, SessionRecord
from src.storage import hp_state

ROOT = Path(__file__).resolve().parents[1]
D0 = date(2026, 12, 1)
EXPIRY = date(2027, 1, 15)
EXIT_DAY = EXPIRY - timedelta(days=21)  # 2026-12-25
UNIT = 589.0


def cap(
    con_id: int,
    day: date,
    mid: float | None,
    *,
    half: float = 0.1,
    strike: float = 245.0,
    expiry: date = EXPIRY,
    spot: float = 260.0,
    iv: float | None = 0.2,
    instrument: str = "XND",
) -> store.QuoteRecord:
    return store.QuoteRecord(
        captured_at=datetime(day.year, day.month, day.day, 19, 45, tzinfo=UTC),
        session_date=day,
        instrument=instrument,
        item_key="hp-mark",
        leg="long",
        is_default=False,
        con_id=con_id,
        strike=strike,
        right="P",
        expiry=expiry,
        spot=spot,
        bid=None if mid is None else mid - half,
        ask=None if mid is None else mid + half,
        bid_size=10,
        ask_size=10,
        mid=mid,
        delta=-0.28,
        iv=iv,
    )


def item(
    letter: str = "A",
    *,
    con_id: int = 1,
    strike: float = 245.0,
    debit: float = 4.6,
    contracts: int = 1,
    half: float = 0.1,
    kind: str = "outright",
    short: tuple[int, float] | None = None,
    dte: int = 44,
    delta: float = -0.28,
    ppd: float = 1.0,
    s10: float = 0.0,
) -> dict:
    legs = [
        {
            "action": "BUY",
            "con_id": con_id,
            "strike": strike,
            "bid": debit - half,
            "ask": debit + half,
            "delta": delta,
        }
    ]
    if short:
        legs.append(
            {
                "action": "SELL",
                "con_id": short[0],
                "strike": short[1],
                "bid": 1.0 - half,
                "ask": 1.0 + half,
            }
        )
    return {
        "letter": letter,
        "item_key": f"P{strike:g}",
        "kind": kind,
        "expiry": EXPIRY.isoformat(),
        "dte": dte,
        "legs": legs,
        "debit": debit,
        "contracts": contracts,
        "cost": debit * 100 * contracts,
        "payoff_per_dollar": {"S10": s10, "S20": ppd, "T20": ppd, "G10": s10, "P20": ppd},
    }


def menu_row(send_day: date, items: list[dict], *, unit: float = UNIT) -> store.HpMenuRecord:
    mid = store.record_hp_menu(
        session_date=send_day - timedelta(days=1),
        send_day=send_day,
        instrument="XND",
        spot=260.0,
        unit_usd=unit,
        items=items,
    )
    got = store.load_hp_menu_by_id(mid)
    assert got is not None
    return got


def decision(
    menu: store.HpMenuRecord,
    letter: str,
    *,
    status: str = "sent",
    day: date | None = None,
    debit: float | None = 4.6,
    contracts: int = 1,
    vix: float | None = 18.0,
) -> store.HpDecisionRecord:
    did = store.record_hp_decision(
        session_date=day or menu.send_day,
        menu_id=menu.id,
        letter=letter,
        status=status,
        contracts=contracts,
        debit=debit,
        unit_usd=menu.unit_usd,
        vix_close=vix,
    )
    (got,) = [d for d in store.hp_decisions() if d.id == did]
    return got


# --------------------------------------------------------------------------- #
# Marks
# --------------------------------------------------------------------------- #


def test_marks_prefer_the_capture_and_label_the_fallback(hedge_db) -> None:
    store.record_capture(
        [
            cap(1, D0, 5.0, half=0.1),
            cap(2, D0 + timedelta(days=1), 3.0),  # another contract: it gives the session its spot
        ]
    )
    table = hp_record.marks({1, 2})
    on_day = table[(1, D0)]
    assert (on_day.source, on_day.mid, on_day.half_spread, on_day.spot) == (
        "capture",
        5.0,
        pytest.approx(0.1),
        260.0,
    )
    later = table[(1, D0 + timedelta(days=1))]
    assert later.source == "bs_fallback" and later.half_spread is None and later.mid > 0
    # a contract with no stored IV and no capture that session has no mark at all
    store.record_capture([cap(3, D0, 2.0, iv=None), cap(4, D0 + timedelta(days=1), 3.0)])
    assert (3, D0 + timedelta(days=1)) not in hp_record.marks({3, 4})


def test_a_fallback_at_expiry_is_intrinsic(hedge_db) -> None:
    store.record_capture([cap(1, D0, 5.0), cap(2, EXPIRY, 1.0, spot=240.0)])
    table = hp_record.marks({1})
    assert table[(1, EXPIRY)].mid == pytest.approx(5.0)  # 245 - 240 at the expiry spot


def test_the_record_never_reads_iv_history() -> None:
    """No name, import or string in the code (docstrings, which say it is never read, aside)."""
    tree = ast.parse((ROOT / "src" / "hedge" / "hp_record.py").read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            names.add(node.value)
    assert [n for n in names if "iv_history" in n.lower() or "ivhistory" in n.lower()] == []
    assert "iv_history" in (ROOT / "src" / "hedge" / "hp_record.py").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# One decision, valued per unit
# --------------------------------------------------------------------------- #


def _table(*marks: Mark) -> dict:
    return {(m.con_id, m.day): m for m in marks}


def test_a_bought_put_is_valued_per_unit_with_its_half_spreads(hedge_db) -> None:
    menu = menu_row(D0 + timedelta(days=1), [item()])
    d = decision(menu, "A", day=D0 + timedelta(days=1))
    table = _table(
        Mark(1, EXIT_DAY, 6.0, 0.15, "capture", 250.0),
        Mark(1, EXPIRY, 15.0, None, "bs_fallback", 230.0),
    )
    got = hp_record.value(d, table, menu)
    # entered at 4.6 + the 0.1 half-spread = 4.7; sold at 6.0 - 0.15 = 5.85, one contract of 100
    assert got is not None
    assert got[0] == pytest.approx((5.85 - 4.7) * 100 / UNIT)
    assert got[1] == pytest.approx((15.0 - 4.7) * 100 / UNIT)  # intrinsic 245 - 230 at expiry


def test_a_position_still_open_has_no_value(hedge_db) -> None:
    menu = menu_row(D0 + timedelta(days=1), [item()])
    d = decision(menu, "A", day=D0 + timedelta(days=1))
    early = _table(Mark(1, D0 + timedelta(days=10), 6.0, 0.15, "capture", 250.0))  # 36 DTE: not yet
    assert hp_record.value(d, early, menu) is None
    assert hp_record.value(d, {}, menu) is None


def test_only_a_sent_or_shadow_decision_has_a_value(hedge_db) -> None:
    menu = menu_row(D0 + timedelta(days=1), [item()])
    table = _table(Mark(1, EXIT_DAY, 6.0, 0.15, "capture", 250.0))
    for status in ("no_buy", "refused", "error"):
        assert hp_record.value(decision(menu, "A", status=status), table, menu) is None
    assert hp_record.value(decision(menu, "A", status="shadow"), table, menu) is not None


def test_a_vertical_is_sold_long_at_the_bid_and_short_at_the_ask(hedge_db) -> None:
    it = item(kind="vertical", short=(2, 205.0), debit=3.6)
    menu = menu_row(D0 + timedelta(days=1), [it])
    d = decision(menu, "A", debit=3.6)
    table = _table(
        Mark(1, EXIT_DAY, 6.0, 0.15, "capture", 250.0),
        Mark(2, EXIT_DAY, 1.0, 0.10, "capture", 250.0),
    )
    rule, _ = hp_record.value(d, table, menu)  # type: ignore[misc]
    entry = 3.6 + 0.1 + 0.1  # the debit plus each leg's half-spread
    assert rule == pytest.approx(((6.0 - 1.0) - (0.15 + 0.10) - entry) * 100 / UNIT)


# --------------------------------------------------------------------------- #
# The controls
# --------------------------------------------------------------------------- #


def _sessions(n: int, *, vix: float = 18.0, banked: bool = True, items=None) -> list[SessionRecord]:
    out = []
    for k in range(n):
        day = D0 + timedelta(days=k + 1)
        m = menu_row(day, items or [item(con_id=10 + k, strike=240.0 + k)])
        out.append(SessionRecord(day, m, vix, banked))
    return out


def _marks_for(sessions: list[SessionRecord], *, exit_mid: float = 6.0) -> dict:
    table: dict = {}
    for s in sessions:
        for it in s.menu.items:
            cid = it["legs"][0]["con_id"]
            table[(cid, EXIT_DAY)] = Mark(cid, EXIT_DAY, exit_mid, 0.1, "capture", 250.0)
    return table


def test_the_schedule_control_buys_the_default_on_each_accrual_day(hedge_db) -> None:
    cheap = item("A", con_id=21, debit=2.0, ppd=1.0, s10=0.5)
    best = item("B", con_id=22, debit=3.0, ppd=3.0, s10=2.0)  # the best minimum payoff per dollar
    assert hp_record.default_letter([cheap, best]) == "B"
    assert hp_record.default_letter([]) is None
    day0 = D0 + timedelta(days=1)
    day30 = D0 + timedelta(days=8)  # the second accrual day, a week on (accrual_days=7)
    sessions = [
        SessionRecord(day0, menu_row(day0, [cheap, best]), 18.0, True),
        SessionRecord(day30, menu_row(day30, [cheap, best]), 18.0, True),
    ]
    table = {
        (22, EXIT_DAY): Mark(22, EXIT_DAY, 6.0, 0.1, "capture", 250.0),
        (21, EXIT_DAY): Mark(21, EXIT_DAY, 2.0, 0.1, "capture", 250.0),
    }
    cfg = HedgeHpCfg(accrual_days=7)
    out = hp_record.controls([], sessions, table, started_on=D0, hcfg=cfg, draws=5)
    assert out["schedule"]["buys"] == 2  # D0 -> the first session on or after it, and D0 + 7
    one = (6.0 - 0.1 - (3.0 + 0.1)) * 100 * 1 / UNIT  # sold at the bid side, entered at mid + half
    assert out["schedule"]["total"] == pytest.approx(2 * one)


def test_random_timing_draws_within_the_vix_state_and_is_reproducible(hedge_db) -> None:
    calm = _sessions(8, vix=12.0)  # state <15
    stressed = [
        SessionRecord(
            s.day + timedelta(days=30),
            menu_row(s.day + timedelta(days=30), s.menu.items),
            30.0,
            True,
        )
        for s in calm[:4]
    ]
    sessions = calm + stressed
    table = _marks_for(sessions, exit_mid=5.0)
    mine = decision(calm[0].menu, "A", day=calm[0].day, vix=12.0)
    a = hp_record.controls([mine], sessions, table, started_on=D0, hcfg=HedgeHpCfg(), draws=200)
    b = hp_record.controls([mine], sessions, table, started_on=D0, hcfg=HedgeHpCfg(), draws=200)
    assert a == b  # the seed makes the draws reproducible
    assert a["seed"] == 20261128 and a["draws"] == 200
    low = a["random_mix"]["<15"]
    assert low["buys"] == 1 and low["pool"] == 8  # drawn from the sessions of its own state only
    assert a["random_mix"][">=25"]["buys"] == 0 and a["random_mix"][">=25"]["median"] is None
    assert low["claude_percentile"] is not None and 0 <= low["claude_percentile"] <= 100
    c = hp_record.controls(
        [mine], sessions, table, started_on=D0, hcfg=HedgeHpCfg(), draws=200, seed=1
    )
    assert c["seed"] == 1


def test_a_session_with_no_banked_unit_is_never_drawn(hedge_db) -> None:
    sessions = _sessions(6, banked=False)
    table = _marks_for(sessions)
    mine = decision(sessions[0].menu, "A", day=sessions[0].day)
    out = hp_record.controls([mine], sessions, table, started_on=D0, hcfg=HedgeHpCfg(), draws=20)
    assert out["random_mix"]["15-25"]["pool"] == 0 and out["random_mix"]["15-25"]["median"] is None


def test_the_block_counterfactual_removes_the_buys_at_vix_25_and_over(hedge_db) -> None:
    calm = _sessions(1, vix=18.0)
    storm = [
        SessionRecord(
            D0 + timedelta(days=9), menu_row(D0 + timedelta(days=9), [item(con_id=77)]), 31.0, True
        )
    ]
    table = {
        **_marks_for(calm, exit_mid=6.0),
        (77, EXIT_DAY): Mark(77, EXIT_DAY, 2.0, 0.1, "capture", 250.0),  # the stormy buy lost
    }
    d1 = decision(calm[0].menu, "A", day=calm[0].day, vix=18.0)
    d2 = decision(storm[0].menu, "A", day=storm[0].day, vix=31.0)
    out = hp_record.controls(
        [d1, d2], calm + storm, table, started_on=D0, hcfg=HedgeHpCfg(), draws=5
    )
    assert out["no_hedge"] == {"total": 0.0}
    assert out["claude"]["buys"] == 2
    assert out["block_counterfactual"]["removed"] == 1
    assert (
        out["block_counterfactual"]["total"] > out["claude"]["total"]
    )  # the removed buy was a loss
    assert out["claude"]["by_state"][">=25"]["buys"] == 1


# --------------------------------------------------------------------------- #
# C1
# --------------------------------------------------------------------------- #


def test_c1_adds_are_valued_and_holds_counted(hedge_db) -> None:
    menu = menu_row(
        D0 + timedelta(days=1), [item("A", con_id=5), item("B", con_id=6, strike=230.0)]
    )
    table = _table(Mark(5, EXIT_DAY, 6.0, 0.1, "capture", 250.0))  # B has no exit mark: open
    stances = [
        {"stance": "add", "letter": "A", "menu_id": menu.id, "day": menu.send_day},
        {"stance": "add", "letter": "B", "menu_id": menu.id, "day": menu.send_day},
        {"stance": "hold", "letter": "N", "menu_id": menu.id, "day": menu.send_day},
        {"stance": "cash_in", "letter": "N", "menu_id": menu.id, "day": menu.send_day},
        {"stance": "none", "letter": "N", "menu_id": menu.id, "day": menu.send_day},
    ]
    out = hp_record.c1(stances, {menu.id: menu}, table)
    assert (out["hold"], out["cash_in"], out["none"]) == (1, 1, 1)
    assert out["add"]["n"] == 2 and out["add"]["scored"] == 1 and out["add"]["open"] == 1
    assert out["add"]["mean"] == pytest.approx((6.0 - 0.1 - (4.6 + 0.1)) * 100 / UNIT)


# --------------------------------------------------------------------------- #
# The breaker
# --------------------------------------------------------------------------- #


def _sent_loser(unit: float = 100.0, *, loss_mid: float = 0.0):
    """A sent buy whose exit mark is worthless: with a $100 unit it loses 7 units."""
    start = D0
    hp_state.start(start)
    menu = menu_row(D0 + timedelta(days=1), [item(debit=7.0, half=0.0, contracts=1)], unit=unit)
    d = decision(menu, "A", debit=7.0, day=D0 + timedelta(days=1))
    store.record_capture([cap(1, EXIT_DAY, loss_mid or 0.01, half=0.0)])
    return menu, d


def test_the_breaker_trips_at_six_units_lost(hedge_db, monkeypatch) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    _sent_loser()
    assert "loss_6_units" in hp_record.breaker_reasons(EXIT_DAY)


def test_the_breaker_is_quiet_inside_six_units(hedge_db, monkeypatch) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    hp_state.start(D0)
    menu = menu_row(
        D0 + timedelta(days=1), [item(debit=7.0, half=0.0)], unit=1000.0
    )  # a small loss per unit
    decision(menu, "A", debit=7.0)
    store.record_capture([cap(1, EXIT_DAY, 0.01, half=0.0)])
    assert hp_record.breaker_reasons(EXIT_DAY) == []


def test_the_breaker_trips_four_units_behind_the_schedule_in_six_months(
    hedge_db, monkeypatch
) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    hp_state.start(D0)
    # the schedule's day-0 buy (the default item of the first menu) gains; Claude's buy loses
    winner = item("A", con_id=1, debit=1.0, half=0.0, ppd=5.0, s10=1.0)
    loser = item("B", con_id=2, debit=1.0, half=0.0, ppd=0.5, s10=0.0)
    m1 = menu_row(D0 + timedelta(days=1), [winner, loser], unit=100.0)
    decision(m1, "B", debit=1.0)  # Claude chose the loser
    store.record_capture(
        [cap(1, EXIT_DAY, 6.0, half=0.0), cap(2, EXIT_DAY, 0.01, half=0.0, strike=230.0)]
    )
    got = hp_record.breaker_reasons(EXIT_DAY)
    assert "trail_4_units" in got and "loss_6_units" not in got


def test_any_account_breaker_sets_hp_record_only(hedge_db, monkeypatch) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: True)
    hp_state.start(D0)
    assert hp_record.breaker_reasons(D0 + timedelta(days=2)) == ["account_breaker"]
    said: list[str] = []

    async def say(text: str) -> None:
        said.append(text)

    import asyncio

    notes: list[str] = []
    asyncio.run(hp._breaker_step(D0 + timedelta(days=2), say, notes))
    state = hp_state.get()
    assert (
        state.record_only
        and state.reason == "account_breaker"
        and notes == ["breaker:account_breaker"]
    )
    assert said and "scripts.hp reset" in said[0]
    # once a session: after a human reset the same day's second cycle does not trip it again
    hp_state.reset()
    asyncio.run(hp._breaker_step(D0 + timedelta(days=2), say, []))
    assert hp_state.get().record_only is False


def test_an_unstarted_hp_trips_nothing_but_the_account_breakers(hedge_db, monkeypatch) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    assert hp_record.breaker_reasons(D0) == []


def test_the_breaker_never_reads_the_wheel_and_the_record_reads_nothing_else() -> None:
    """The record is read by a human and by HP's breaker: nothing on the trading path imports it."""
    for pkg in ("engine", "execution", "strategies", "orchestrator", "monitor"):
        for p in sorted((ROOT / "src" / pkg).rglob("*.py")):
            assert not re.search(r"\bhp_record\b", p.read_text(encoding="utf-8")), p


# --------------------------------------------------------------------------- #
# Down stretches, the whole record and the report
# --------------------------------------------------------------------------- #


def test_the_pnl_path_marks_a_position_then_holds_its_realised_value(hedge_db) -> None:
    menu = menu_row(D0 + timedelta(days=1), [item()])
    d = decision(menu, "A", day=D0 + timedelta(days=1))
    table = _table(
        Mark(1, D0 + timedelta(days=5), 5.0, 0.1, "capture", 255.0),
        Mark(1, EXIT_DAY, 6.0, 0.15, "capture", 250.0),
    )
    days = [D0 + timedelta(days=1), D0 + timedelta(days=5), EXIT_DAY, EXPIRY]
    path = hp_record.pnl_by_day([(d, menu)], table, days)
    assert path[days[0]] == 0.0  # the entry day adds nothing
    assert path[days[1]] == pytest.approx((5.0 - 0.1 - 4.7) * 100)  # marked net of the exit spread
    assert path[days[2]] == pytest.approx((6.0 - 0.15 - 4.7) * 100)  # the rule exit
    assert path[days[3]] == path[days[2]]  # then held at the realised figure


def test_a_down_stretch_reads_hp_against_the_books_loss() -> None:
    a, b, c = date(2026, 12, 3), date(2026, 12, 10), date(2026, 12, 20)
    rows = hp_record.down_leg_reading(
        [(a, b, c, -12.0), (a, b, None, -12.0)],
        {a: 0.0, b: 300.0, c: 150.0},
        {a: 100_000.0, b: 90_000.0, c: 95_000.0},
    )
    first, open_leg = rows
    assert (first["hp_trough"], first["book_trough"]) == (300.0, -10_000.0)
    assert first["share_trough"] == pytest.approx(0.03) and first["share_exit"] == pytest.approx(
        0.03
    )
    assert (
        open_leg["exit"] is None and open_leg["share_exit"] is None
    )  # still open: no exit reading
    gain = hp_record.down_leg_reading(
        [(a, b, c, -1.0)], {a: 0.0, b: 5.0, c: 5.0}, {a: 1.0, b: 2.0, c: 3.0}
    )
    assert gain[0]["share_trough"] is None  # the book did not lose: no share


def test_the_whole_record_reads_every_block(hedge_db, monkeypatch) -> None:
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    hp_state.start(D0)
    menu = menu_row(D0 + timedelta(days=1), [item()])
    decision(menu, "A", day=D0 + timedelta(days=1), vix=18.0)
    decision(menu, "N", status="no_buy", day=D0 + timedelta(days=1))
    store.record_capture([cap(1, EXIT_DAY, 6.0, half=0.15)])
    rec = hp_record.build_record(
        None,
        EXIT_DAY,
        stances=[{"stance": "add", "letter": "A", "menu_id": menu.id, "day": menu.send_day}],
    )
    assert rec["decisions"] == {"sent": 1, "no_buy": 1}
    assert rec["primary"]["scored"] == 1 and rec["primary"]["open"] == 0
    assert rec["primary"]["by_state"]["15-25"]["prior_payoff_per_dollar"] == 0.70
    assert rec["primary"]["total_rule"] == pytest.approx((6.0 - 0.15 - 4.7) * 100 / UNIT)
    assert rec["controls"]["seed"] == 20261128 and rec["controls"]["draws"] == 1000
    assert rec["c1"]["add"]["n"] == 1 and rec["c1"]["add"]["scored"] == 1
    assert rec["breaker"] == [] and rec["state"]["started_on"] == D0


def test_the_report_prints_the_record_and_writes_nothing(hedge_db, monkeypatch, capsys) -> None:
    from scripts import hp_report

    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    monkeypatch.setattr(hp_report, "today_et", lambda: EXIT_DAY)
    hp_state.start(D0)
    menu = menu_row(D0 + timedelta(days=1), [item()])
    decision(menu, "A", day=D0 + timedelta(days=1), vix=18.0)
    store.record_capture([cap(1, EXIT_DAY, 6.0, half=0.15)])
    before = (len(store.hp_decisions()), len(store.load_quotes()))
    assert hp_report.main([]) == 0
    out = capsys.readouterr().out
    for line in (
        "HP record",
        "Decisions: sent 1",
        "Controls at equal spend",
        "seed 20261128",
        "1,000 draws",
        "C1:",
        "Down stretches",
        "Breaker: not tripped",
        "Nothing here promotes HP to live",
    ):
        assert line in out, line
    assert (len(store.hp_decisions()), len(store.load_quotes())) == before


def test_the_report_script_imports_no_writer_and_makes_no_connection() -> None:
    text = (ROOT / "scripts" / "hp_report.py").read_text(encoding="utf-8")
    for needle in (
        "ib_async",
        "connect_with_retry",
        "session.add",
        "set_setting",
        "record_hp_",
        "send_notice",
    ):
        assert needle not in text, needle


def test_a_reset_opens_a_new_window_for_the_loss_and_trailing_measures(
    hedge_db, monkeypatch
) -> None:
    """F4: after a loss trip the operator's reset must restore HP, and a second loss trips again."""
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    _sent_loser()
    assert "loss_6_units" in hp_record.breaker_reasons(EXIT_DAY)
    hp_state.set_record_only("loss_6_units")
    hp_state.reset(EXIT_DAY)
    assert hp_record.breaker_reasons(EXIT_DAY + timedelta(days=1)) == []
    # a second loser inside the new window trips again
    menu = menu_row(
        EXIT_DAY + timedelta(days=1), [item(debit=7.0, half=0.0, contracts=1, con_id=9)], unit=100.0
    )
    decision(menu, "A", debit=7.0, day=EXIT_DAY + timedelta(days=1))
    store.record_capture([cap(9, EXIT_DAY + timedelta(days=2), 0.01, half=0.0)])
    assert "loss_6_units" in hp_record.breaker_reasons(EXIT_DAY + timedelta(days=2))


def test_shadow_decisions_are_mine_for_the_trailing_comparison(hedge_db, monkeypatch) -> None:
    """F3: with the P7 gate shut every letter is shadow; HP must not trip for the schedule's gain
    when its own series (sent and shadow) matched it."""
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    hp_state.start(D0)
    winner = item("A", con_id=1, debit=1.0, half=0.0, ppd=5.0, s10=1.0)
    m1 = menu_row(D0 + timedelta(days=1), [winner], unit=100.0)
    decision(m1, "A", debit=1.0, status="shadow")
    store.record_capture([cap(1, EXIT_DAY, 6.0, half=0.0)])
    assert "trail_4_units" not in hp_record.breaker_reasons(EXIT_DAY)


def test_an_open_loss_the_schedule_shares_is_not_trailing(hedge_db, monkeypatch) -> None:
    """The breaker marks HP's open buys, so it must mark the schedule's too: HP that bought exactly
    the schedule's items is never behind it, whatever its open buys are down."""
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    hp_state.start(D0)
    closed = item("A", con_id=1, debit=1.0, half=0.0)
    still_open = item("A", con_id=2, debit=7.0, half=0.0) | {
        "expiry": (EXPIRY + timedelta(days=60)).isoformat()
    }
    first, second = D0 + timedelta(days=1), D0 + timedelta(days=30)
    decision(menu_row(first, [closed], unit=100.0), "A", debit=1.0, status="shadow")
    decision(menu_row(second, [still_open], unit=100.0), "A", debit=7.0, status="shadow")
    today = max(EXIT_DAY, second) + timedelta(days=1)
    store.record_capture(
        [
            cap(1, today, 1.0, half=0.0),
            cap(2, today, 1.0, half=0.0, expiry=EXPIRY + timedelta(days=60)),  # 6 units down
        ]
    )
    assert "trail_4_units" not in hp_record.breaker_reasons(today)


def test_controls_are_measured_on_a_menu_whose_contracts_were_never_captured(
    hedge_db, monkeypatch
) -> None:
    """F1: HP's menu quotes are not written to hedge_quotes and the mark capture quotes only held
    positions and shadow picks, so a contract that appears only on a stored HP menu must still be
    valued, by Black-Scholes at the leg's menu IV and the captured spot ratio (R-G8)."""
    monkeypatch.setattr(hp_record, "_account_breaker", lambda: False)
    monkeypatch.setattr(hp_record, "_vix_closes", lambda: {D0 + timedelta(days=1): 18.0})
    hp_state.start(D0)
    a = item("A", con_id=1, debit=4.6, half=0.1, ppd=2.0)
    for leg in a["legs"]:
        leg["iv"], leg["mid"] = 0.2, 4.6
    menu = menu_row(D0 + timedelta(days=1), [a])
    decision(menu, "A", day=D0 + timedelta(days=1), vix=18.0)
    # the only stored quote is another contract (the bridge's menu): it gives the later session its spot
    store.record_capture([cap(99, EXIT_DAY, 3.0, spot=235.0)])
    rec = hp_record.build_record(None, EXIT_DAY)
    assert rec["primary"]["scored"] == 1 and rec["primary"]["open"] == 0
    assert rec["controls"]["schedule"]["buys"] == 1
    ctl = rec["controls"]["random_default"]["15-25"]
    assert ctl["measured"] == 1 and ctl["median"] is not None
    table = hp_record.marks({1}, D0, menus=store.hp_menus())
    assert table[(1, EXIT_DAY)].source == "bs_fallback" and table[(1, EXIT_DAY)].mid > 4.6
