"""Mastermind B1 Task 5: the roll answers table (ruling R-B2)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.schemas import OptionQuote, OptionRight, PositionSnapshot, RollDecision
from src.storage import roll_answers
from src.storage.models import RollAnswerRow

NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


def _pos(con_id: int = 555) -> PositionSnapshot:
    return PositionSnapshot(
        symbol="AAPL  261127P00200000",
        sec_type="OPT",
        position=-1,
        avg_cost=226.0,
        right=OptionRight.PUT,
        strike=200.0,
        expiry=date(2026, 11, 27),
        underlying="AAPL",
        con_id=con_id,
    )


def _quote(spot: float = 198.0, bid: float = 4.0, ask: float = 4.2) -> OptionQuote:
    return OptionQuote(
        underlying="AAPL",
        right=OptionRight.PUT,
        strike=200.0,
        expiry=date(2026, 11, 27),
        bid=bid,
        ask=ask,
        delta=-0.55,
        iv=0.31,
        underlying_price=spot,
    )


def test_record_mark_and_latest(db) -> None:
    roll_answers.record_mark(_pos(), _quote(spot=198.0), "no_trigger", now=NOW)
    roll_answers.record_mark(
        _pos(),
        _quote(spot=195.0, bid=5.4, ask=5.6),
        "strike_breach",
        now=NOW + timedelta(minutes=5),
    )
    roll_answers.record_mark(_pos(con_id=777), _quote(spot=190.0), "no_trigger", now=NOW)
    got = roll_answers.latest_marks([555, 777, 999])
    assert set(got) == {555, 777}  # 999 has no mark
    row = got[555]
    assert row.kind == "mark" and row.spot == 195.0 and row.mid == pytest.approx(5.5)
    assert row.delta == -0.55 and row.iv == 0.31 and row.trigger_state == "strike_breach"
    assert row.underlying == "AAPL" and row.created_at == datetime(2026, 11, 20, 15, 5)
    assert roll_answers.latest_marks([]) == {}


def test_record_decision_keeps_source_and_approval(db) -> None:
    dry = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    roll_answers.record_decision(_pos(), dry, source="dry_run", approval_id=None, now=NOW)
    live = RollDecision(action="roll", reason="credit_roll", detail="Roll it.")
    roll_answers.record_decision(
        _pos(), live, source="policy", approval_id=42, now=NOW + timedelta(minutes=30)
    )
    got = roll_answers.latest_decisions([555])[555]
    assert (got.action, got.reason, got.source, got.approval_id) == (
        "roll",
        "credit_roll",
        "policy",
        42,
    )
    assert got.detail == "Roll it."
    # marks and decisions are told apart
    assert roll_answers.latest_marks([555]) == {}


def test_a_dry_run_row_round_trips_without_an_approval(db) -> None:
    d = RollDecision(action="assign", reason="net_below_floor")
    roll_answers.record_decision(_pos(), d, source="dry_run", approval_id=None, now=NOW)
    row = roll_answers.latest_decisions([555])[555]
    assert row.source == "dry_run" and row.approval_id is None and row.detail == ""


def test_decided_since(db) -> None:
    d = RollDecision(action="defer", reason="chain_unavailable")
    roll_answers.record_decision(_pos(), d, source="policy", approval_id=None, now=NOW)
    assert roll_answers.decided_since(555, NOW - timedelta(minutes=1))
    assert roll_answers.decided_since(555, NOW)  # at, not only after
    assert not roll_answers.decided_since(555, NOW + timedelta(minutes=1))
    assert not roll_answers.decided_since(999, NOW - timedelta(days=1))
    # a mark is not a decision
    roll_answers.record_mark(_pos(con_id=777), _quote(), "no_trigger", now=NOW)
    assert not roll_answers.decided_since(777, NOW - timedelta(days=1))


def test_purge_before_keeps_the_floor(db) -> None:
    for minutes in (-10, 0, 10):
        roll_answers.record_mark(
            _pos(), _quote(), "no_trigger", now=NOW + timedelta(minutes=minutes)
        )
    assert roll_answers.purge_before(NOW) == 1
    with db() as s:
        stamps = sorted(r.created_at for r in s.query(RollAnswerRow))
    assert stamps == [datetime(2026, 11, 20, 15, 0), datetime(2026, 11, 20, 15, 10)]


def test_a_write_failure_is_swallowed(db, monkeypatch) -> None:
    def boom():  # noqa: ANN202
        raise RuntimeError("database is locked")

    monkeypatch.setattr(roll_answers, "session_scope", boom)
    assert roll_answers.record_mark(_pos(), _quote(), "no_trigger", now=NOW) is None
    d = RollDecision(action="defer", reason="x")
    assert (
        roll_answers.record_decision(_pos(), d, source="policy", approval_id=None, now=NOW) is None
    )
    assert roll_answers.purge_before(NOW) == 0


def test_the_eod_retention_step_purges_before_the_floor(db) -> None:
    from src.orchestrator.eod_report import _retention_step
    from src.storage import run_boundary as rb

    rb.mark_boundary(1, datetime(2026, 6, 22, 20, 0, tzinfo=UTC), 787_576.0)
    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)
    for at in (datetime(2026, 6, 1, 15, 0, tzinfo=UTC), datetime(2026, 11, 10, 15, 0, tzinfo=UTC)):
        roll_answers.record_mark(_pos(), _quote(), "no_trigger", now=at)
    _retention_step(date(2027, 3, 1))  # the floor is run 1's start: the 1 June row goes
    with db() as s:
        assert [r.created_at for r in s.query(RollAnswerRow)] == [datetime(2026, 11, 10, 15, 0)]


def test_without_a_boundary_the_retention_step_keeps_every_row(db) -> None:
    from src.orchestrator.eod_report import _retention_step

    roll_answers.record_mark(_pos(), _quote(), "no_trigger", now=datetime(2020, 1, 1, tzinfo=UTC))
    _retention_step(date(2027, 3, 1))
    with db() as s:
        assert s.query(RollAnswerRow).count() == 1
