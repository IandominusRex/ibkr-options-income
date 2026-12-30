"""The robust-RV lane's pre-registered bars (``docs/runs/run-2/preregistration-vrp-lane.md``).

The report is read by a person; it must say "too early" and count what it left out rather than
turn a gap into a zero.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from src.claude.eval.lane_report import BARS, Lot, build_report, render

_MONDAY = date(2027, 1, 4)


def lots(n: int, pct: float = 0.5, *, per_day: int = 2) -> list[Lot]:
    """*n* lots, *per_day* a weekday, from one Monday on."""
    out: list[Lot] = []
    day = _MONDAY
    while len(out) < n:
        if day.weekday() < 5:
            out += [Lot("MSFT", day, pct) for _ in range(min(per_day, n - len(out)))]
        day += timedelta(days=1)
    return out


def test_every_bar_holds_on_a_good_record() -> None:
    r = build_report(lots(40), [], open_lots=0, excluded={})
    assert [b.name for b in r.bars] == list(BARS) and all(b.passed for b in r.bars)
    assert r.meets_the_bars


@pytest.mark.parametrize(
    ("record", "failed"),
    [
        (lots(39), {"lots_ge_40"}),
        (lots(40, per_day=10), {"sessions_ge_20", "weeks_ge_3"}),
        (lots(40, pct=-0.1), {"mean_ge_0", "win_rate_ge_70"}),
        (lots(39) + [Lot("MSFT", _MONDAY, -6.5)], {"worst_ge_minus_6"}),
        (
            lots(37, per_day=1) + [Lot("MSFT", _MONDAY, -7.0)] * 3,
            {"mean_ge_0", "p05_ge_minus_6", "worst_ge_minus_6"},
        ),
        (
            lots(27, per_day=1) + [Lot("MSFT", _MONDAY, 0.0)] * 13,
            {"win_rate_ge_70"},
        ),  # zero is not a win
    ],
)
def test_each_bar_fails_on_its_own_fault(record: list[Lot], failed: set[str]) -> None:
    r = build_report(record, [], open_lots=0, excluded={})
    assert {b.name for b in r.bars if not b.passed} == failed
    assert not r.meets_the_bars


def test_an_empty_record_meets_nothing_and_shows_no_number() -> None:
    r = build_report([], [], open_lots=0, excluded={})
    assert not r.meets_the_bars and r.mean is None and r.mean_interval is None
    text = render(r)
    assert "no resolved lot" in text and "0.00%" not in text


def test_the_control_is_the_same_sessions_only_and_the_interval_repeats() -> None:
    lane = lots(10, 1.0)
    control = [Lot("AAPL", x.opened, 0.4) for x in lane]
    elsewhere = [Lot("AAPL", _MONDAY + timedelta(days=60), -50.0)]
    r = build_report(lane, control + elsewhere, open_lots=0, excluded={})
    assert r.control_n == 10
    assert r.difference == pytest.approx(0.6)
    assert r.difference_interval == pytest.approx((0.6, 0.6))
    assert r == build_report(lane, control + elsewhere, open_lots=0, excluded={})


def test_what_was_left_out_is_counted_by_cause() -> None:
    text = render(build_report(lots(3), [], open_lots=2, excluded={"no_expiry_close": 1}))
    assert "2 still open" in text and "1 left out: no_expiry_close" in text


def test_the_gathered_lots_follow_the_valuation_rules(monkeypatch) -> None:
    """End to end on the stored rows: % of strike, an open lot counted, an assigned lot without an
    expiry close left out, and the premium trial in neither group."""
    from src.claude.eval import lane_report
    from src.storage.db import session_scope
    from src.storage.models import OrderRow
    from tests.test_vrp_lane import seed_lot

    seed_lot("L1", 0.75)
    seed_lot("L2", 0.0, underlying="AAPL", closed=False)
    seed_lot("C1", 0.30, underlying="GOOGL")
    seed_lot("T1", 0.90, underlying="AMZN")
    with session_scope() as s:
        for cid, change in (("C1", {"vrp_lane": None}), ("T1", {"premium_trial": True})):
            row = s.query(OrderRow).filter_by(candidate_id=cid).one()
            row.snapshot = {**row.snapshot, **change}
    r = lane_report.gather(date.min)
    assert r.n == 1 and r.mean == pytest.approx(0.75 * 100 / (150.0 * 100) * 100)
    assert r.open_lots == 1 and r.control_n == 1


def test_an_assigned_lot_reads_the_expiry_close_or_is_left_out() -> None:
    from types import SimpleNamespace

    from src.claude.eval.lane_report import lot_result
    from src.common.schemas import OptionRight, VerdictOutcome

    leg = SimpleNamespace(
        underlying="MSFT",
        strike=100.0,
        right=OptionRight.PUT,
        expiry=date(2027, 1, 15),
        contracts=1,
        credit=150.0,
        debit=0.0,
        commissions=1.0,
        net_pnl=149.0,
        outcome=VerdictOutcome.ASSIGNED,
    )
    assert lot_result(leg, {}) == (None, "no_expiry_close")
    got, cause = lot_result(leg, {date(2027, 1, 15): 95.0})
    assert cause is None and got == pytest.approx((150.0 - 500.0 - 1.0) / 10_000.0 * 100.0)
    leg.outcome, leg.net_pnl = VerdictOutcome.EXPIRED_WORTHLESS, 149.0
    assert lot_result(leg, {}) == (pytest.approx(1.49), None)
    leg.net_pnl = None
    assert lot_result(leg, {}) == (None, "open")


def test_the_bars_are_the_pre_registered_ones() -> None:
    doc = Path("docs/runs/run-2/preregistration-vrp-lane.md").read_text(encoding="utf-8")
    for name in BARS:
        assert f"| `{name}` |" in doc


def test_the_report_command_prints_and_writes_nothing(capsys) -> None:
    from scripts import vrp_lane

    assert vrp_lane.main(["report"]) == 0
    out = capsys.readouterr().out
    assert "no resolved lot" in out and "read by a person" in out
