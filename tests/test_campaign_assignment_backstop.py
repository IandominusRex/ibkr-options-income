"""Run 2 foundations Task 4: the ledger backstop marks every assignment, once (R-A5).

The fixture is the Run 1 GOOGL case (docs/runs/run-1/evidence/data/broker_executions.csv ids
209-212 live, 219-222 their superseded Flex twins; the two rolled Oct 26 puts and their $0 close
fills booked by the external-close reconcile on Oct 27).
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from src.storage import campaigns
from src.storage.db import session_scope
from src.storage.models import BrokerExecutionRow, CampaignRow, CandidateRow, FillRow

EXPIRY = date(2026, 10, 26)
LEG_350, LEG_345 = "aa04228499beb6a4", "67ad2ac2c209a143"
KEY_350 = "exec:0002b333.6adedb04.03.01"
KEY_345 = "exec:0002b333.6adedb05.03.01"


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _leg(s, cid: str, strike: float, price: float, right: str = "P") -> None:
    s.add(
        CandidateRow(
            candidate_id=cid,
            run_id="r",
            strategy="cash_secured_put" if right == "P" else "covered_call",
            underlying="GOOGL",
            right=right,
            strike=strike,
            expiry=EXPIRY,
            payload={},
        )
    )
    s.add(
        FillRow(
            order_id=1,
            candidate_id=cid,
            filled_qty=1.0,
            avg_price=price,
            is_live=False,
            filled_at=datetime(2026, 10, 15, 18, 30),
            action="SELL",
        )
    )
    # the external-close reconcile booked the assignment as a $0 buy on Oct 27 13:30Z
    s.add(
        FillRow(
            order_id=1,
            candidate_id=cid,
            filled_qty=1.0,
            avg_price=0.0,
            is_live=False,
            filled_at=datetime(2026, 10, 27, 13, 30),
            action="BUY",
            close_reason="manual",
        )
    )


def _campaign(s, legs: list[str], *, opened: date = date(2026, 9, 30)) -> None:
    s.add(
        CampaignRow(
            campaign_id="GOOGL-4dcf959d",
            symbol="GOOGL",
            status="open",
            opened_date=opened,
            leg_candidate_ids=legs,
            payload={"first_strategy": "cash_secured_put"},
        )
    )


def _exec(
    s, id_: int, key: str, *, right: str = "P", strike: float = 350.0, superseded_by=None, **kw
) -> None:
    s.add(
        BrokerExecutionRow(
            id=id_,
            dedupe_key=key,
            source_kind=kw.get("source_kind", "exec"),
            source=kw.get("source", "live"),
            trade_time=datetime(2026, 10, 27, 2, 42, 46),
            trade_date=date(2026, 10, 26),
            contract_ident=f"OPT:GOOGL:20261026:{right}:{strike:g}:USD",
            underlying="GOOGL",
            sec_type="OPT",
            right=right,
            strike=strike,
            expiry=EXPIRY,
            multiplier=100.0,
            currency="USD",
            quantity=1.0,
            price=0.0,
            proceeds=0.0,
            codes=kw.get("codes", "A;C"),
            superseded_by=superseded_by,
            book="manual",
        )
    )


def _seed_oct_26(s) -> None:
    _leg(s, LEG_350, 350.0, 6.98)
    _leg(s, LEG_345, 345.0, 7.0)
    _campaign(s, [LEG_350, LEG_345])
    _exec(s, 210, KEY_350, strike=350.0)
    _exec(s, 212, KEY_345, strike=345.0)
    # the Flex twins, superseded by the live rows: never counted
    _exec(s, 222, "order:9bae8ddee9b769c5e4082e72eae25bb0", strike=350.0, superseded_by=210,
          source_kind="order", source="flex")  # fmt: skip
    _exec(s, 221, "order:b9b367da6c610bb3a0934956079b0d6c", strike=345.0, superseded_by=212,
          source_kind="order", source="flex")  # fmt: skip


def _campaign_row() -> CampaignRow:
    with session_scope() as s:
        row = s.execute(select(CampaignRow)).scalar_one()
        s.expunge(row)
        return row


def test_the_oct_26_googl_assignments_mark_the_campaign() -> None:
    with session_scope() as s:
        _seed_oct_26(s)
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 2
    row = _campaign_row()
    assert row.assigned is True
    assert row.payload["assigned_shares"] == 200
    assert set(row.payload["assignment_keys"]) == {KEY_350, KEY_345}
    # (350 x 100 + 345 x 100 - (698 + 700)) / 200
    assert row.adjusted_cost_basis == pytest.approx(340.51)
    assert row.payload["prior_legs_premium"] == 0.0


def test_the_backstop_is_idempotent() -> None:
    with session_scope() as s:
        _seed_oct_26(s)
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 2
    before = _campaign_row()
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 0
    after = _campaign_row()
    assert after.payload == before.payload
    assert after.adjusted_cost_basis == before.adjusted_cost_basis


def test_a_call_assignment_flags_without_a_basis() -> None:
    with session_scope() as s:
        _leg(s, "cc-1", 400.0, 3.0, right="C")
        _campaign(s, ["cc-1"])
        _exec(s, 300, "exec:cc-called-away", right="C", strike=400.0)
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 1
    row = _campaign_row()
    assert row.assigned is True and row.adjusted_cost_basis is None
    assert "assigned_shares" not in row.payload
    assert row.payload["assignment_keys"] == ["exec:cc-called-away"]


def test_the_diff_detector_and_the_backstop_do_not_double_count() -> None:
    with session_scope() as s:
        _seed_oct_26(s)
        # the detector sees the 350 leg while it is still net short (no $0 close booked yet)
        for f in s.execute(
            select(FillRow).where(FillRow.avg_price == 0.0, FillRow.candidate_id == LEG_350)
        ).scalars():
            s.delete(f)
    campaigns.mark_campaign_assigned("GOOGL", 350.0, "P", LEG_350)
    assert _campaign_row().payload["assigned_shares"] == 100
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 2
    assert _campaign_row().payload["assigned_shares"] == 200  # not 300


def test_an_assignment_before_the_campaign_opened_is_not_its_own() -> None:
    """A closed-flat name's old assignment must not flag the next campaign on the same name."""
    with session_scope() as s:
        _leg(s, "new-put", 350.0, 5.0)
        _campaign(s, ["new-put"], opened=date(2026, 11, 2))
        _exec(s, 210, KEY_350, strike=350.0)
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 0
    assert _campaign_row().assigned is False


def test_rows_before_since_and_non_assignments_are_ignored() -> None:
    with session_scope() as s:
        _seed_oct_26(s)
        _exec(s, 400, "exec:plain-close", strike=350.0, codes="C")
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 27)) == 0
    assert campaigns.mark_assignments_from_ledger(date(2026, 10, 20)) == 2  # the plain close: no
