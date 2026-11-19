"""Run 2 foundations Task 3: close-flat closes campaigns with nothing held (R-A4)."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from src.common.schemas import PositionSnapshot
from src.storage import campaigns
from src.storage.db import session_scope
from src.storage.models import CampaignRow

TODAY = date(2026, 11, 19)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _seed(symbol: str = "GOOGL", *, assigned: bool = True, cid: str = "GOOGL-1") -> None:
    with session_scope() as s:
        s.add(
            CampaignRow(
                campaign_id=cid,
                symbol=symbol,
                status="open",
                opened_date=date(2026, 10, 1),
                leg_candidate_ids=["c1"],
                assigned=assigned,
                payload={"assigned_shares": 100.0, "prior_legs_premium": 500.0},
            )
        )


def _row(cid: str = "GOOGL-1") -> CampaignRow:
    with session_scope() as s:
        row = s.execute(select(CampaignRow).where(CampaignRow.campaign_id == cid)).scalar_one()
        s.expunge(row)
        return row


def _shares(symbol: str, qty: float = 100) -> PositionSnapshot:
    return PositionSnapshot(symbol=symbol, sec_type="STK", position=qty, avg_cost=300.0)


def _short_put(underlying: str) -> PositionSnapshot:
    return PositionSnapshot(
        symbol=f"{underlying} 261218P00300000",
        sec_type="OPT",
        position=-1,
        avg_cost=500.0,
        right="P",
        strike=300.0,
        expiry=date(2026, 12, 18),
        underlying=underlying,
    )


def test_an_open_campaign_with_nothing_held_closes() -> None:
    _seed()
    closed = campaigns.close_flat_campaigns([], today=TODAY)
    assert closed == ["GOOGL-1"]
    row = _row()
    assert row.status == "closed" and row.closed_date == TODAY
    assert row.payload["closed_by"] == "close_flat:2026-11-19"


def test_shares_or_an_open_short_keep_it_open() -> None:
    _seed()
    assert campaigns.close_flat_campaigns([_shares("GOOGL")], today=TODAY) == []
    assert _row().status == "open"
    assert campaigns.close_flat_campaigns([_short_put("GOOGL")], today=TODAY) == []
    assert _row().status == "open"
    # a long option or another name's holding does not keep it open
    assert campaigns.close_flat_campaigns([_shares("AAPL")], today=TODAY) == ["GOOGL-1"]


def test_an_empty_view_after_a_held_book_closes_nothing() -> None:
    """I1: an empty wheel view right after a non-empty one is a failed sync, not a flat book."""
    _seed()
    _seed("AAPL", cid="AAPL-1")
    assert campaigns.close_flat_campaigns([], today=TODAY, previous_had_holdings=True) == []
    assert _row().status == "open" and _row("AAPL-1").status == "open"


def test_an_empty_view_after_an_empty_one_closes() -> None:
    _seed()
    assert campaigns.close_flat_campaigns([], today=TODAY, previous_had_holdings=False) == [
        "GOOGL-1"
    ]


def test_a_non_empty_view_closes_the_flat_names_whatever_came_before() -> None:
    _seed()
    _seed("AAPL", cid="AAPL-1")
    closed = campaigns.close_flat_campaigns(
        [_shares("AAPL")], today=TODAY, previous_had_holdings=True
    )
    assert closed == ["GOOGL-1"]


def test_has_holdings_counts_stock_and_short_options_only() -> None:
    assert campaigns.has_wheel_holdings([_shares("AAPL")])
    assert campaigns.has_wheel_holdings([_short_put("AAPL")])
    assert not campaigns.has_wheel_holdings([])
    long_call = PositionSnapshot(
        symbol="AAPL 261218C00300000", sec_type="OPT", position=1, avg_cost=1.0, underlying="AAPL"
    )
    assert not campaigns.has_wheel_holdings([long_call])


def test_dry_run_changes_nothing() -> None:
    _seed()
    assert campaigns.close_flat_campaigns([], today=TODAY, dry_run=True) == ["GOOGL-1"]
    assert _row().status == "open"


def test_a_later_put_starts_a_new_campaign_after_close_flat() -> None:
    _seed()
    assert campaigns.adjusted_cost_basis_for("GOOGL", shares_held=100, avg_cost=300.0) == 295.0
    campaigns.close_flat_campaigns([], today=TODAY)
    campaigns.attach_fill_to_campaign("GOOGL", "c9", "cash_secured_put", "SELL", 2.0, 1)
    with session_scope() as s:
        rows = s.execute(select(CampaignRow).where(CampaignRow.symbol == "GOOGL")).scalars().all()
        assert sorted(r.status for r in rows) == ["closed", "open"]
    # the closed, assigned campaign no longer feeds the wheel-adjusted basis
    assert campaigns.adjusted_cost_basis_for("GOOGL", shares_held=100, avg_cost=300.0) is None


def test_the_cli_refuses_without_a_snapshot_and_closes_from_the_latest(capsys) -> None:
    from scripts import campaigns as cli
    from src.common.schemas import AccountSnapshot
    from src.storage.portfolio_snapshots import save_portfolio_snapshot

    _seed()
    assert cli.main(["close-flat"]) == 1
    assert "no portfolio snapshot" in capsys.readouterr().out
    acct = AccountSnapshot(
        account="DU1",
        net_liquidation=100.0,
        total_cash=100.0,
        buying_power=100.0,
        maintenance_margin=0.0,
        excess_liquidity=100.0,
    )
    save_portfolio_snapshot(account=acct, positions=[], source="refresh")
    assert cli.main(["close-flat", "--dry-run"]) == 0
    assert _row().status == "open"
    assert cli.main(["close-flat"]) == 0
    assert _row().status == "closed"
