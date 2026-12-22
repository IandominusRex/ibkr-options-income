"""Tests for Phase 9: EOD reporting + journaling.

All IBKR and Telegram calls are mocked. DB tests use tmp_path + in-process SQLite.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.common.schemas import (
    AccountSnapshot,
    EODSummary,
    OptionRight,
    PortfolioSnapshot,
    PositionSnapshot,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_account(nlv: float = 100_000.0) -> AccountSnapshot:
    return AccountSnapshot(
        account="DU123456",
        net_liquidation=nlv,
        total_cash=50_000.0,
        buying_power=80_000.0,
        maintenance_margin=5_000.0,
        excess_liquidity=75_000.0,
    )


def _make_option_pos(
    symbol: str = "AAPL  260117C00185000",
    underlying: str = "AAPL",
    position: float = -1.0,
    unrealized_pnl: float = -50.0,
    delta: float | None = 0.28,
) -> PositionSnapshot:
    return PositionSnapshot(
        symbol=symbol,
        sec_type="OPT",
        position=position,
        avg_cost=150.0,
        right=OptionRight.CALL,
        strike=185.0,
        expiry=date.today() + timedelta(days=30),
        underlying=underlying,
        unrealized_pnl=unrealized_pnl,
        delta=delta,
    )


def _make_stock_pos(symbol: str = "AAPL", position: float = 100.0) -> PositionSnapshot:
    return PositionSnapshot(
        symbol=symbol,
        sec_type="STK",
        position=position,
        avg_cost=180.0,
        market_price=182.0,
        market_value=18_200.0,
        unrealized_pnl=200.0,
        underlying=symbol,
    )


def _make_eod_summary(**kwargs: object) -> EODSummary:
    defaults: dict = dict(
        date=date.today(),
        realized_pnl=142.50,
        unrealized_pnl=-320.0,
        unrealized_pnl_delta=-85.0,
        fills_today=2,
        open_positions=3,
        net_delta_exposure=-0.28,
        account=_make_account(),
        top_movers=["AAPL", "SPY"],
        tomorrow_watchlist=["AAPL", "SPY", "NVDA"],
    )
    defaults.update(kwargs)
    return EODSummary(**defaults)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# EODSummary schema
# ---------------------------------------------------------------------------


def test_eod_summary_constructs() -> None:
    s = _make_eod_summary()
    assert s.realized_pnl == pytest.approx(142.50)
    assert s.open_positions == 3
    assert "AAPL" in s.tomorrow_watchlist


def test_eod_summary_serializes() -> None:
    s = _make_eod_summary()
    d = s.model_dump(mode="json")
    assert d["realized_pnl"] == pytest.approx(142.50)
    assert isinstance(d["date"], str)
    assert d["account"]["net_liquidation"] == pytest.approx(100_000.0)


# ---------------------------------------------------------------------------
# _build_eod_summary
# ---------------------------------------------------------------------------


def test_build_eod_summary_realized_pnl() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    positions = [_make_option_pos()]
    account = _make_account()
    summary = _build_eod_summary(positions, account, 142.50, 2, -235.0, ["AAPL", "SPY"])
    assert summary.realized_pnl == pytest.approx(142.50)
    assert summary.fills_today == 2


def test_build_eod_summary_unrealized_delta() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    positions = [_make_option_pos(unrealized_pnl=-320.0)]
    account = _make_account()
    yesterday_unrealized = -235.0
    summary = _build_eod_summary(positions, account, 0.0, 0, yesterday_unrealized, [])
    assert summary.unrealized_pnl == pytest.approx(-320.0)
    assert summary.unrealized_pnl_delta == pytest.approx(-320.0 - (-235.0))


def test_build_eod_summary_net_delta() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    # Short call: position=-1, delta=0.28 → contribution = 0.28 * (-1) * 100 = -28
    # Short put: position=-1, delta=-0.20 → contribution = (-0.20) * (-1) * 100 = +20
    # Net = -28 + 20 = -8
    positions = [
        _make_option_pos(position=-1.0, delta=0.28),
        PositionSnapshot(
            symbol="SPY   260117P00500000",
            sec_type="OPT",
            position=-1.0,
            avg_cost=200.0,
            right=OptionRight.PUT,
            strike=500.0,
            expiry=date.today() + timedelta(days=30),
            underlying="SPY",
            unrealized_pnl=-10.0,
            delta=-0.20,
        ),
    ]
    account = _make_account()
    summary = _build_eod_summary(positions, account, 0.0, 0, 0.0, [])
    assert summary.net_delta_exposure == pytest.approx(-8.0)


def test_build_eod_summary_stock_included_in_delta() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    # Stock position (100 shares, delta=1.0 per share) + short option (delta=0.30).
    # Net delta = stock + option = 100 + (0.30 * -1 * 100) = 100 - 30 = 70
    positions = [_make_stock_pos(), _make_option_pos(position=-1.0, delta=0.30)]
    account = _make_account()
    summary = _build_eod_summary(positions, account, 0.0, 0, 0.0, [])
    assert summary.net_delta_exposure == pytest.approx(70.0)


def test_build_eod_summary_top_movers_deduped() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    # Two AAPL options — should deduplicate to one entry
    positions = [
        _make_option_pos(symbol="AAPL  260117C00185000", underlying="AAPL", unrealized_pnl=-100.0),
        _make_option_pos(symbol="AAPL  260117P00180000", underlying="AAPL", unrealized_pnl=-80.0),
        _make_option_pos(
            symbol="SPY   260117C00500000", underlying="SPY", unrealized_pnl=-50.0, delta=0.25
        ),
    ]
    account = _make_account()
    summary = _build_eod_summary(positions, account, 0.0, 0, 0.0, [])
    assert summary.top_movers.count("AAPL") == 1


def test_build_eod_summary_watchlist_passed_through() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    wl = ["NVDA", "AAPL", "SPY"]
    summary = _build_eod_summary([_make_option_pos()], _make_account(), 0.0, 0, 0.0, wl)
    assert summary.tomorrow_watchlist == wl


def test_build_eod_summary_dates_on_et_day() -> None:
    # The journal must be keyed on the ET trading day so write/read line up across UTC offsets.
    from src.orchestrator.eod_report import _build_eod_summary

    summary = _build_eod_summary([_make_option_pos()], _make_account(), 0.0, 0, 0.0, [])
    assert summary.date == datetime.now(ZoneInfo("America/New_York")).date()


def test_build_eod_summary_stock_can_be_a_driver() -> None:
    # A stock leg with the largest swing must appear as a driver (options-only would miss it).
    from src.orchestrator.eod_report import _build_eod_summary

    positions = [
        _make_stock_pos(symbol="NVDA", position=300.0),  # unrealized_pnl=200.0 default
        _make_option_pos(underlying="AAPL", unrealized_pnl=-5.0),
    ]
    summary = _build_eod_summary(positions, _make_account(), 0.0, 0, 0.0, [])
    assert "NVDA" in summary.top_movers
    assert summary.mover_pnl["NVDA"] == pytest.approx(200.0)


def test_build_eod_summary_mover_pnl_aggregates_legs() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    positions = [
        _make_option_pos(symbol="AAPL  C", underlying="AAPL", unrealized_pnl=-100.0),
        _make_option_pos(symbol="AAPL  P", underlying="AAPL", unrealized_pnl=-80.0),
    ]
    summary = _build_eod_summary(positions, _make_account(), 0.0, 0, 0.0, [])
    assert summary.mover_pnl["AAPL"] == pytest.approx(-180.0)


def test_build_eod_summary_watchlist_changed_flag_passed() -> None:
    from src.orchestrator.eod_report import _build_eod_summary

    summary = _build_eod_summary(
        [_make_option_pos()], _make_account(), 0.0, 0, 0.0, ["AAPL"], False
    )
    assert summary.watchlist_changed is False


# ---------------------------------------------------------------------------
# _compute_realized_pnl (DB test)
# ---------------------------------------------------------------------------


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated in-process SQLite DB wired into src.storage.db."""
    import src.storage.db as _db_mod
    from src.storage.models import Base

    db_url = f"sqlite:///{tmp_path / 'eod_test.db'}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(_db_mod, "_engine", engine)
    monkeypatch.setattr(_db_mod, "_SessionLocal", Session)
    return Session


def test_compute_realized_pnl_sums_fills(isolated_db) -> None:
    from src.orchestrator.eod_report import _compute_realized_pnl
    from src.storage.models import FillRow

    # The EOD day window is anchored to the ET trading day; fills are timestamped "now"
    # (UTC), which always falls inside ET-today's window regardless of local wall clock.
    today = datetime.now(ZoneInfo("America/New_York")).date()
    Session = isolated_db
    with Session() as session:
        # Two fills today: 2 contracts @ $1.50 and 1 contract @ $0.80
        session.add(
            FillRow(
                order_id=1,
                candidate_id="c1",
                filled_qty=2.0,
                avg_price=1.50,
                filled_at=datetime.now(UTC),
            )
        )
        session.add(
            FillRow(
                order_id=2,
                candidate_id="c2",
                filled_qty=1.0,
                avg_price=0.80,
                filled_at=datetime.now(UTC),
            )
        )
        session.commit()

    realized, count, fill_ids = _compute_realized_pnl(today)
    # 2 * 1.50 * 100 + 1 * 0.80 * 100 = 300 + 80 = 380
    assert realized == pytest.approx(380.0)
    assert count == 2
    assert len(fill_ids) == 2


def test_compute_realized_pnl_signs_buy_as_debit(isolated_db) -> None:
    """A buy-to-close fill is a debit (−), not added as if it were premium collected."""
    from src.orchestrator.eod_report import _compute_realized_pnl
    from src.storage.models import FillRow

    today = datetime.now(ZoneInfo("America/New_York")).date()
    Session = isolated_db
    with Session() as session:
        # SELL 2 @ $1.50 (credit) and BUY 1 @ $0.80 (debit, e.g. a roll's close leg).
        session.add(
            FillRow(
                order_id=1,
                candidate_id="c1",
                action="SELL",
                filled_qty=2.0,
                avg_price=1.50,
                filled_at=datetime.now(UTC),
            )
        )
        session.add(
            FillRow(
                order_id=2,
                candidate_id="c2",
                action="BUY",
                filled_qty=1.0,
                avg_price=0.80,
                filled_at=datetime.now(UTC),
            )
        )
        session.commit()

    realized, count, _ = _compute_realized_pnl(today)
    # 2 * 1.50 * 100  −  1 * 0.80 * 100 = 300 − 80 = 220
    assert realized == pytest.approx(220.0)
    assert count == 2


def test_compute_realized_pnl_excludes_yesterday(isolated_db) -> None:
    from src.orchestrator.eod_report import _compute_realized_pnl
    from src.storage.models import FillRow

    yesterday = datetime.now(UTC) - timedelta(days=1)
    Session = isolated_db
    with Session() as session:
        session.add(
            FillRow(
                order_id=10,
                candidate_id="old",
                filled_qty=1.0,
                avg_price=2.0,
                filled_at=yesterday,
            )
        )
        session.commit()

    realized, count, _ = _compute_realized_pnl(datetime.now(ZoneInfo("America/New_York")).date())
    assert realized == pytest.approx(0.0)
    assert count == 0


def test_compute_realized_pnl_empty(isolated_db) -> None:
    from src.orchestrator.eod_report import _compute_realized_pnl

    realized, count, fill_ids = _compute_realized_pnl(date.today())
    assert realized == pytest.approx(0.0)
    assert count == 0
    assert fill_ids == []


# ---------------------------------------------------------------------------
# eod_facts.load_baseline (DB test)
# ---------------------------------------------------------------------------


def test_baseline_is_the_previous_sessions_journal_row(isolated_db) -> None:
    from src.orchestrator.eod_facts import load_baseline
    from src.storage.models import JournalRow

    with isolated_db() as session:
        session.add(
            JournalRow(
                entry_date=date(2026, 10, 9),  # Friday
                unrealized_pnl=-235.0,
                payload={"eod_summary": {"account": {"net_liquidation": 1000.0}}},
            )
        )
        session.commit()
    b = load_baseline(date(2026, 10, 12))  # Monday: the previous session is Friday
    assert b is not None
    assert b.as_of == date(2026, 10, 9)
    assert b.unrealized == pytest.approx(-235.0) and b.nlv == pytest.approx(1000.0)


def test_baseline_falls_back_to_the_last_snapshot_when_an_eod_was_missed(isolated_db) -> None:
    # 2026-10-12's EOD hung and was killed: no journal row for the Monday, so the Tuesday
    # report compared against "yesterday" (calendar) = nothing and showed Δ = the whole
    # unrealised figure. The last intraday snapshot before Tuesday is the better baseline.
    from src.orchestrator.eod_facts import load_baseline
    from src.storage.models import JournalRow, PortfolioSnapshotRow

    pos = _make_stock_pos("AMD").model_dump(mode="json")
    pos["unrealized_pnl"] = 500.0
    with isolated_db() as session:
        session.add(JournalRow(entry_date=date(2026, 10, 9), unrealized_pnl=-235.0, payload={}))
        session.add(
            PortfolioSnapshotRow(
                captured_at=datetime(2026, 10, 12, 19, 45),  # 15:45 ET Monday, naive UTC
                source="monitor",
                account=_make_account(nlv=2000.0).model_dump(mode="json"),
                positions=[pos],
            )
        )
        session.commit()
    b = load_baseline(date(2026, 10, 13))
    assert b is not None
    assert b.as_of == date(2026, 10, 12)
    assert b.unrealized == pytest.approx(500.0) and b.nlv == pytest.approx(2000.0)
    assert b.by_underlying == {"AMD": pytest.approx(500.0)}


def test_baseline_none_without_history(isolated_db) -> None:
    from src.orchestrator.eod_facts import load_baseline

    assert load_baseline(date(2026, 10, 13)) is None


def test_movers_measure_the_change_since_the_baseline() -> None:
    from src.orchestrator.eod_facts import Baseline, movers

    pos = _make_stock_pos("AMD")  # unrealised 200 now
    base = Baseline(as_of=date(2026, 10, 12), unrealized=0.0, nlv=None, by_underlying={"AMD": 150})
    assert movers([pos], base) == {"AMD": pytest.approx(50.0)}


def test_todays_trades_lists_opens_and_closes_with_pnl(isolated_db) -> None:
    from src.orchestrator.eod_facts import todays_trades
    from src.storage.models import CandidateRow, FillRow

    with isolated_db() as session:
        for cid, strike, exp in (
            ("old", 130.0, date(2026, 10, 16)),
            ("new", 100.0, date(2026, 11, 6)),
        ):
            session.add(
                CandidateRow(
                    candidate_id=cid,
                    run_id="r",
                    strategy="cash_secured_put",
                    underlying="SOXL",
                    right="P",
                    strike=strike,
                    expiry=exp,
                    payload={},
                )
            )
        # Opened last week, bought back today at the loss line; a fresh put sold today.
        session.add(
            FillRow(
                order_id=1,
                candidate_id="old",
                action="SELL",
                filled_qty=2,
                avg_price=5.35,
                filled_at=datetime(2026, 10, 8, 17, 50),
            )
        )
        session.add(
            FillRow(
                order_id=2,
                candidate_id="old",
                action="BUY",
                filled_qty=2,
                avg_price=13.35,
                close_reason="loss_exit",
                filled_at=datetime(2026, 10, 13, 13, 34),
            )
        )
        session.add(
            FillRow(
                order_id=3,
                candidate_id="new",
                action="SELL",
                filled_qty=1,
                avg_price=5.10,
                filled_at=datetime(2026, 10, 13, 13, 52),
            )
        )
        session.commit()
    trades = todays_trades(date(2026, 10, 13))
    by_action = {t.action: t for t in trades}
    closed = by_action["closed"]
    assert closed.label == "SOXL 130P Oct 16" and closed.reason == "loss exit"
    assert closed.price == pytest.approx(13.35) and closed.pnl == pytest.approx(-1600.0)
    opened = by_action["opened"]
    assert opened.label == "SOXL 100P Nov 06" and opened.price == pytest.approx(5.10)


def test_occ_label() -> None:
    from src.orchestrator.eod_facts import occ_label

    assert occ_label("TQQQ  261016P00078000") == "TQQQ 78P Oct 16"
    assert occ_label("GOOGL 261023C00362500") == "GOOGL 362.5C Oct 23"
    assert occ_label("weird") == "weird"


# ---------------------------------------------------------------------------
# _write_journal (DB test)
# ---------------------------------------------------------------------------


def test_write_journal_creates_row(isolated_db) -> None:
    from src.orchestrator.eod_report import _write_journal
    from src.storage.models import JournalRow

    summary = _make_eod_summary()
    _write_journal(summary, "Great day overall.", [1, 2, 3])

    Session = isolated_db
    with Session() as session:
        row = session.query(JournalRow).filter_by(entry_date=summary.date).first()
    assert row is not None
    assert row.narrative == "Great day overall."
    assert row.realized_pnl == pytest.approx(142.50)
    assert row.payload["fills"] == [1, 2, 3]


def test_write_journal_narrative_none(isolated_db) -> None:
    from src.orchestrator.eod_report import _write_journal
    from src.storage.models import JournalRow

    summary = _make_eod_summary()
    _write_journal(summary, None, [])

    Session = isolated_db
    with Session() as session:
        row = session.query(JournalRow).filter_by(entry_date=summary.date).first()
    assert row is not None
    assert row.narrative is None


# ---------------------------------------------------------------------------
# Claude EOD prompt
# ---------------------------------------------------------------------------


def test_build_eod_prompt_contains_key_fields() -> None:
    from src.claude.prompts.eod import build_eod_prompt

    prompt = build_eod_prompt(_make_eod_summary())
    assert "+$142" in prompt  # premium cashflow
    assert "-$320" in prompt  # unrealised
    assert "narrative" in prompt
    assert "JSON" in prompt


def test_build_eod_prompt_carries_the_days_facts() -> None:
    # 2026-10-14: with totals alone the model guessed ("likely reflects new or rolled
    # options"); the prompt now lists every trade, decision and upcoming item.
    from src.claude.prompts.eod import build_eod_prompt
    from src.common.schemas import EODDecision, EODTrade, EODWatch

    summary = _make_eod_summary(
        trades=[
            EODTrade(
                action="closed",
                label="SOXL 130P Oct 16",
                underlying="SOXL",
                contracts=2,
                price=13.35,
                pnl=-1603.7,
                reason="loss exit",
            )
        ],
        decisions=[EODDecision(label="TQQQ 78P Oct 16", action="roll", reason="credit_roll")],
        watch=[EODWatch(kind="macro", text="Wed 08:30 ET: CPI m/m")],
        top_movers=["NVDA"],
        mover_pnl={"NVDA": 1200.0},
    )
    prompt = build_eod_prompt(summary)
    assert "SOXL 130P Oct 16" in prompt and "loss exit" in prompt and "-$1,604" in prompt
    assert "TQQQ 78P Oct 16: roll" in prompt
    assert "CPI m/m" in prompt
    assert "NVDA: +$1,200" in prompt


# ---------------------------------------------------------------------------
# parse_journal_output
# ---------------------------------------------------------------------------


def test_parse_journal_valid() -> None:
    from src.claude.parser import parse_journal_output

    inner = {"narrative": "Today was a solid income day with two fills."}
    envelope = {"type": "result", "result": json.dumps(inner)}
    result = parse_journal_output(json.dumps(envelope))
    assert result == "Today was a solid income day with two fills."


def test_parse_journal_strips_whitespace() -> None:
    from src.claude.parser import parse_journal_output

    inner = {"narrative": "  Some narrative.  "}
    envelope = {"type": "result", "result": json.dumps(inner)}
    assert parse_journal_output(json.dumps(envelope)) == "Some narrative."


def test_parse_journal_empty_string_returns_none() -> None:
    from src.claude.parser import parse_journal_output

    assert parse_journal_output("") is None


def test_parse_journal_missing_narrative_returns_none() -> None:
    from src.claude.parser import parse_journal_output

    inner = {"other_key": "stuff"}
    envelope = {"type": "result", "result": json.dumps(inner)}
    assert parse_journal_output(json.dumps(envelope)) is None


def test_parse_journal_bad_json_returns_none() -> None:
    from src.claude.parser import parse_journal_output

    assert parse_journal_output("not valid json at all") is None


def test_parse_journal_with_markdown_fence() -> None:
    from src.claude.parser import parse_journal_output

    inner = {"narrative": "Two fills today, premium collected."}
    fenced = "```json\n" + json.dumps(inner) + "\n```"
    envelope = {"type": "result", "result": fenced}
    result = parse_journal_output(json.dumps(envelope))
    assert result == "Two fills today, premium collected."


# ---------------------------------------------------------------------------
# format_eod_summary
# ---------------------------------------------------------------------------


def test_format_eod_summary_contains_date() -> None:
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(date=date(2026, 10, 13)), "Solid day.")
    assert "EOD · Tue 13 Oct 2026" in text


def test_format_eod_summary_labels_figure_as_premium_booked() -> None:
    # N13: the figure is option premium cashflow, not a paired realized P&L; Run 2 foundations
    # Task 14 labels it "premium booked (assignments book zero)".
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(realized_pnl=142.50), None)
    assert "premium booked (assignments book zero)" in text and "+$142" in text


def test_format_eod_summary_contains_narrative() -> None:
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(), "Two trades filled cleanly.")
    assert "Two trades filled cleanly" in text


def test_format_eod_summary_no_narrative() -> None:
    from src.notify.formatters import format_eod_summary

    assert "🧠" not in format_eod_summary(_make_eod_summary(), None)


def test_format_eod_summary_is_not_cut_and_splits_to_fit() -> None:
    from src.notify.formatters import format_eod_summary
    from src.notify.splitting import LIMIT, _units, split_message

    text = format_eod_summary(_make_eod_summary(), "A" * 5000)
    assert "A" * 5000 in text  # the formatter no longer slices; the bot splits what it sends
    assert "Sources:" in text
    chunks = split_message(text)
    assert len(chunks) > 1 and all(_units(c) <= LIMIT for c in chunks)


def test_format_eod_summary_negative_realized_uses_minus() -> None:
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(realized_pnl=-50.0), None)
    assert "-$50" in text


def test_format_eod_summary_shows_nlv_and_buying_power() -> None:
    from src.notify.formatters import format_eod_summary

    summary = _make_eod_summary(account=_make_account(nlv=1_000_000.0))
    text = format_eod_summary(summary, None)
    assert "NLV" in text and "BP" in text
    assert "1,000,000" in text


def test_format_eod_summary_shows_change_since_baseline() -> None:
    from src.notify.formatters import format_eod_summary

    summary = _make_eod_summary(
        date=date(2026, 10, 13),
        baseline_date=date(2026, 10, 12),
        nlv_change=5103.0,
        unrealized_pnl_delta=6635.0,
    )
    text = format_eod_summary(summary, None)
    assert "+$5,103" in text and "Δ +$6,635" in text
    assert "Changes since" not in text  # the baseline IS the previous session


def test_format_eod_summary_flags_a_stale_baseline() -> None:
    from src.notify.formatters import format_eod_summary

    summary = _make_eod_summary(
        date=date(2026, 10, 13),
        baseline_date=date(2026, 10, 9),
        next_session=date(2026, 10, 14),
    )
    assert "Changes since Fri 09 Oct" in format_eod_summary(summary, None)


def test_format_eod_summary_without_baseline_hides_the_change() -> None:
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(baseline_date=None), None)
    assert "Δ" not in text.split("```")[1].split("\n")[2]  # the unrealised row
    assert "No previous close on record" in text


def test_format_eod_summary_lists_trades_decisions_and_watch() -> None:
    from src.common.schemas import EODDecision, EODTrade, EODWatch
    from src.notify.formatters import format_eod_summary

    summary = _make_eod_summary(
        trades=[
            EODTrade(
                action="closed",
                label="SOXL 130P Oct 16",
                underlying="SOXL",
                contracts=2,
                price=13.35,
                pnl=-1603.7,
                reason="loss exit",
            ),
            EODTrade(
                action="opened",
                label="TQQQ 75P Oct 23",
                underlying="TQQQ",
                contracts=10,
                price=1.41,
            ),
        ],
        decisions=[
            EODDecision(
                label="TQQQ 78P Oct 16",
                action="roll",
                reason="credit_roll",
                detail="Roll for $0.40.",
            )
        ],
        watch=[EODWatch(kind="breach", text="TQQQ 78P Oct 16 ×1 in the money")],
        next_session=date(2026, 10, 14),
    )
    text = format_eod_summary(summary, None)
    assert "Bought back SOXL 130P Oct 16 ×2 @ 13\\.35 · loss exit · \\-$1,604" in text
    assert "Sold TQQQ 75P Oct 23 ×10 @ 1\\.41" in text
    assert "TQQQ 78P Oct 16: roll" in text
    assert "*Before Wed 14 Oct*" in text and "⚠️ TQQQ 78P" in text


def test_format_eod_summary_quiet_day() -> None:
    from src.notify.formatters import format_eod_summary

    text = format_eod_summary(_make_eod_summary(), None)
    assert "No trades" in text
    assert "Nothing scheduled" in text


def test_format_eod_summary_movers_carry_pnl() -> None:
    from src.notify.formatters import format_eod_summary

    summary = _make_eod_summary(top_movers=["NVDA"], mover_pnl={"NVDA": -7672.0})
    text = format_eod_summary(summary, None)
    assert "*Movers* NVDA \\-$7,672" in text


# ---------------------------------------------------------------------------
# Telegram send (async)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_eod_telegram_sends_message() -> None:
    from src.orchestrator.eod_report import _send_eod_telegram

    summary = _make_eod_summary()
    mock_bot = AsyncMock()

    cfg = MagicMock()
    cfg.secrets.telegram_bot_token = "test-token"
    cfg.secrets.telegram_chat_id = "123456"

    with (
        patch("src.orchestrator.eod_report.get_config", return_value=cfg),
        patch("src.orchestrator.eod_report.Bot") as MockBot,
    ):
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=mock_bot)
        mock_ctx.__aexit__ = AsyncMock(return_value=None)
        MockBot.return_value = mock_ctx

        await _send_eod_telegram(summary, "Good day.")

    mock_bot.send_message.assert_called_once()
    call_kwargs = mock_bot.send_message.call_args.kwargs
    assert call_kwargs["chat_id"] == "123456"
    assert call_kwargs["parse_mode"] == "MarkdownV2"
    assert "EOD ·" in call_kwargs["text"]


@pytest.mark.asyncio
async def test_send_eod_telegram_skips_when_no_credentials() -> None:
    from src.orchestrator.eod_report import _send_eod_telegram

    summary = _make_eod_summary()
    cfg = MagicMock()
    cfg.secrets.telegram_bot_token = ""
    cfg.secrets.telegram_chat_id = ""

    with patch("src.orchestrator.eod_report.get_config", return_value=cfg):
        await _send_eod_telegram(summary, None)  # should not raise


# ---------------------------------------------------------------------------
# _iv_symbols — universe ∪ held, ordered never-observed-first then oldest-observation-first
# (2026-09 TQQQ/UPRO/MAGS incident: alphabetical order meant a mid-run abort always starved
# the same tail-of-alphabet names instead of spreading the risk across whichever symbols were
# actually stale).
# ---------------------------------------------------------------------------


def test_iv_symbols_include_holdings_and_order_oldest_first(monkeypatch):
    from datetime import date

    from src.orchestrator import eod_report

    monkeypatch.setattr(eod_report, "_universe_symbols", lambda: ["AAA", "BBB", "CCC"])
    monkeypatch.setattr(
        "src.storage.iv_history.latest_obs_dates",
        lambda syms: {"AAA": date(2026, 9, 28), "BBB": date(2026, 9, 11)},
    )
    out = eod_report._iv_symbols(held=["ZZZ", "AAA"])
    # never-observed first (SPY, a reference symbol since 2026-11-14, ZZZ, CCC — alphabetical
    # tie-break), then oldest (BBB), then AAA
    assert out == ["CCC", "SPY", "ZZZ", "BBB", "AAA"]


# ---------------------------------------------------------------------------
# _append_daily_iv — fail-fast on a genuine dead farm, but never let a few chronically
# -bad symbols starve the rest of the alphabet (2026-09-11 root cause: iv_history froze for
# ~95% of the universe for a month because one early-alphabet symbol failed daily and the old
# breaker aborted everything after it, unconditionally, forever).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_append_daily_iv_circuit_breaker_trips_on_dead_farm() -> None:
    """A down HMDS farm fails every symbol AND the health probe confirms it's down — the loop
    must bail after the breaker threshold instead of grinding through all symbols (the ~1-hour
    EOD hang we are fixing)."""
    from src.orchestrator import eod_report

    symbols = [f"SYM{i}" for i in range(30)]
    ib = MagicMock()
    ib.reqHistoricalDataAsync = AsyncMock(side_effect=RuntimeError("hmds down"))
    dead_probe = MagicMock(healthy=False, diagnosis="half-dead socket")

    with (
        patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(return_value=MagicMock())),
        patch("src.storage.iv_history.append_observation", return_value=False),
        patch("src.orchestrator.eod_report.asyncio.sleep", new=AsyncMock()),
        patch(
            "src.ibkr.market_data.probe_market_data_health",
            new=AsyncMock(return_value=dead_probe),
        ),
    ):
        await eod_report._append_daily_iv(ib, symbols)

    # Stops at the breaker threshold, not after all 30 symbols, because the probe agrees
    # the farm is actually down.
    assert ib.reqHistoricalDataAsync.call_count == eod_report._IV_MAX_CONSECUTIVE_FAILURES


@pytest.mark.asyncio
async def test_append_daily_iv_caps_slow_request_with_timeout() -> None:
    """Each request is bounded by _IV_REQUEST_TIMEOUT_S so a hanging farm can't block for 60s."""
    from src.orchestrator import eod_report

    async def _never_returns(*args, **kwargs):
        await asyncio.sleep(60)

    ib = MagicMock()
    ib.reqHistoricalDataAsync = AsyncMock(side_effect=_never_returns)
    dead_probe = MagicMock(healthy=False, diagnosis="half-dead socket")

    # NB: do not patch asyncio.sleep here — eod_report.asyncio is the global module, so patching
    # it would also neutralise the sleep inside _never_returns and defeat the timeout being tested.
    with (
        patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(return_value=MagicMock())),
        patch("src.storage.iv_history.append_observation", return_value=False),
        patch.object(eod_report, "_IV_REQUEST_TIMEOUT_S", 0.05),
        patch(
            "src.ibkr.market_data.probe_market_data_health",
            new=AsyncMock(return_value=dead_probe),
        ),
    ):
        # Would take 60s+ per symbol without the wait_for cap; the breaker then bails fast.
        await asyncio.wait_for(
            eod_report._append_daily_iv(ib, [f"SYM{i}" for i in range(30)]),
            timeout=10.0,
        )

    assert ib.reqHistoricalDataAsync.call_count == eod_report._IV_MAX_CONSECUTIVE_FAILURES


@pytest.mark.asyncio
async def test_append_daily_iv_skips_isolated_bad_symbols_and_keeps_going() -> None:
    """A handful of chronically-bad symbols must not starve the rest of the universe.

    Regression test for the production bug (2026-09-11): symbols alphabetically after the
    first bad run trip the old breaker's unconditional `break` and never get a fresh IV
    observation again — iv_history froze at 2026-08-12 for ~95% of the universe for a month.
    Here the health probe reports the farm is fine, so the isolated failures must be skipped
    (not fatal) and every remaining symbol still gets attempted.
    """
    from src.orchestrator import eod_report

    n_bad = eod_report._IV_MAX_CONSECUTIVE_FAILURES + 2
    symbols = [f"BAD{i}" for i in range(n_bad)] + [f"GOOD{i}" for i in range(10)]

    async def _req(contract, **kwargs):
        if contract.symbol.startswith("BAD"):
            raise RuntimeError("no security definition")
        bar = MagicMock()
        bar.date = date(2026, 9, 11)
        bar.close = 0.30
        return [bar]

    ib = MagicMock()
    ib.reqHistoricalDataAsync = AsyncMock(side_effect=_req)
    healthy_probe = MagicMock(healthy=True, diagnosis="")

    async def _qualify(_ib, sym):
        stock = MagicMock()
        stock.symbol = sym
        return stock

    with (
        patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(side_effect=_qualify)),
        patch("src.storage.iv_history.append_observation", return_value=True) as append_mock,
        patch("src.orchestrator.eod_report.asyncio.sleep", new=AsyncMock()),
        patch(
            "src.ibkr.market_data.probe_market_data_health",
            new=AsyncMock(return_value=healthy_probe),
        ),
    ):
        await eod_report._append_daily_iv(ib, symbols)

    # Every symbol was attempted in the main pass — the bad run did not truncate the
    # remaining alphabet — and each of the n_bad failures gets exactly one retry pass
    # attempt (still failing, since _req always raises for BAD*).
    assert ib.reqHistoricalDataAsync.call_count == len(symbols) + n_bad
    # Every GOOD symbol still got its observation appended.
    assert append_mock.call_count == 10


# ---------------------------------------------------------------------------
# _append_daily_iv — retry pass: a symbol that fails once (but isn't part of a dead-farm
# abort) gets exactly one more attempt after the main loop finishes.
# ---------------------------------------------------------------------------


def test_append_daily_iv_retries_failed_symbols_once(monkeypatch):
    """A symbol that times out on the first pass gets one more attempt after the pass."""
    import asyncio

    from src.orchestrator import eod_report

    attempts: dict[str, int] = {}

    async def fake_one(ib, sym, timeout):
        attempts[sym] = attempts.get(sym, 0) + 1
        if sym == "TQQQ" and attempts[sym] == 1:
            raise TimeoutError
        return True

    monkeypatch.setattr(eod_report, "_append_one_iv", fake_one)
    asyncio.run(eod_report._append_daily_iv(object(), ["AMZN", "TQQQ"]))
    assert attempts == {"AMZN": 1, "TQQQ": 2}


@pytest.mark.asyncio
async def test_append_daily_iv_skips_retry_after_dead_farm_abort(monkeypatch) -> None:
    """When the main pass bails because the health probe confirms a dead farm, the retry
    pass must not fire — grinding through the already-failed symbols a second time is
    exactly the hang the dead-farm circuit breaker exists to avoid."""
    from src.orchestrator import eod_report

    symbols = [f"SYM{i}" for i in range(30)]
    ib = MagicMock()
    ib.reqHistoricalDataAsync = AsyncMock(side_effect=RuntimeError("hmds down"))
    dead_probe = MagicMock(healthy=False, diagnosis="half-dead socket")

    with (
        patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(return_value=MagicMock())),
        patch("src.storage.iv_history.append_observation", return_value=False),
        patch("src.orchestrator.eod_report.asyncio.sleep", new=AsyncMock()),
        patch(
            "src.ibkr.market_data.probe_market_data_health",
            new=AsyncMock(return_value=dead_probe),
        ),
    ):
        await eod_report._append_daily_iv(ib, symbols)

    # Exactly the breaker threshold — no extra retry-pass calls on top.
    assert ib.reqHistoricalDataAsync.call_count == eod_report._IV_MAX_CONSECUTIVE_FAILURES


# ---------------------------------------------------------------------------
# Task 4b: the EOD run must never hang.
#
# Evidence (2026-09-29): the account-summary fetch looped on Error 322 ("Maximum number of
# account summary requests exceeded") through Gateway's 1100/1102 connectivity flaps for ~4
# hours, and a run was still alive >11h after it started. `_fetch_account_snapshot` bounds
# that fetch and falls back to the last portfolio_snapshots row; `run()` applies the same
# 1102 account-summary guard the approval service's exec connection already gets, and writes
# EOD_COMPLETED_KEY only once the whole run has actually finished.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_account_snapshot_returns_promptly_within_timeout() -> None:
    from src.orchestrator.eod_report import _fetch_account_snapshot

    account = _make_account()

    async def _fast(ib, acct):
        return account

    with patch("src.orchestrator.eod_report.get_account_snapshot_async", new=_fast):
        result = await _fetch_account_snapshot(MagicMock(), "DU123456")

    assert result is account


@pytest.mark.asyncio
async def test_fetch_account_snapshot_falls_back_to_last_snapshot_on_timeout() -> None:
    """A wedged account-summary fetch must not hang the EOD run — after the timeout it falls
    back to the last portfolio_snapshots row (with a WARNING logged)."""
    from src.orchestrator.eod_report import _fetch_account_snapshot

    account = _make_account(nlv=55_000.0)
    snapshot = PortfolioSnapshot(
        captured_at=datetime.now(UTC), source="monitor", account=account, positions=[]
    )

    async def _never_returns(ib, acct):
        await asyncio.sleep(10)

    with (
        patch("src.orchestrator.eod_report.get_account_snapshot_async", new=_never_returns),
        patch("src.orchestrator.eod_report._ACCOUNT_SUMMARY_TIMEOUT_S", 0.02),
        patch(
            "src.orchestrator.eod_report.load_latest_portfolio_snapshot",
            return_value=snapshot,
        ),
    ):
        result = await _fetch_account_snapshot(MagicMock(), "DU123456")

    assert result is account


@pytest.mark.asyncio
async def test_fetch_account_snapshot_reraises_when_no_fallback_available() -> None:
    """No portfolio_snapshots row to fall back to → the timeout propagates (fail loud, don't
    fabricate an account snapshot)."""
    from src.orchestrator.eod_report import _fetch_account_snapshot

    async def _never_returns(ib, acct):
        await asyncio.sleep(10)

    with (
        patch("src.orchestrator.eod_report.get_account_snapshot_async", new=_never_returns),
        patch("src.orchestrator.eod_report._ACCOUNT_SUMMARY_TIMEOUT_S", 0.02),
        patch("src.orchestrator.eod_report.load_latest_portfolio_snapshot", return_value=None),
    ):
        with pytest.raises(TimeoutError):
            await _fetch_account_snapshot(MagicMock(), "DU123456")


@pytest.mark.asyncio
async def test_run_applies_account_summary_guard_and_writes_completion_key(
    isolated_db, monkeypatch
) -> None:
    """`run()` must apply the same 1102 account-summary guard the approval service's exec
    connection already gets (src/ibkr/connection.py:402), and a successful run must leave a
    completion heartbeat (EOD_COMPLETED_KEY, ISO-8601 UTC) for a later watchdog check."""
    from src.orchestrator import eod_report
    from src.storage.system_settings import EOD_COMPLETED_KEY, get_setting

    cfg = MagicMock()
    cfg.is_live = False
    cfg.secrets.ibkr_account = "DU123456"
    cfg.secrets.telegram_bot_token = ""
    cfg.secrets.telegram_chat_id = ""
    cfg.storage.portfolio_snapshot_retention_days = 30

    fake_ib = MagicMock()
    guard_calls: list[object] = []
    account = _make_account()

    class _FakeConnection:
        def __init__(self, role: str) -> None:
            self.role = role

        async def __aenter__(self):
            return fake_ib

        async def __aexit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(eod_report, "get_config", lambda: cfg)
    monkeypatch.setattr(eod_report, "IBKRConnection", _FakeConnection)
    monkeypatch.setattr(
        eod_report,
        "suppress_account_summary_on_reconnect",
        lambda ib: guard_calls.append(ib),
    )
    monkeypatch.setattr(eod_report, "get_positions", lambda ib: [])
    monkeypatch.setattr(
        eod_report, "enrich_positions_with_greeks_async", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(eod_report, "get_account_snapshot_async", AsyncMock(return_value=account))
    monkeypatch.setattr(eod_report, "_append_daily_iv", AsyncMock(return_value=None))
    monkeypatch.setattr(eod_report, "_append_daily_prices", AsyncMock(return_value=None))
    monkeypatch.setattr(eod_report, "effective_universe", lambda: {"watchlist": []})
    monkeypatch.setattr(eod_report, "write_journal_narrative", lambda summary: None)
    monkeypatch.setattr(eod_report, "_send_eod_telegram", AsyncMock(return_value=None))
    monkeypatch.setattr(eod_report, "assigned_shorts", lambda positions, today: [])
    monkeypatch.setattr(eod_report, "reconcile", lambda **kw: None)
    monkeypatch.setattr(eod_report, "save_position_snapshot", lambda today, positions: None)

    with (
        patch("src.storage.risk_verdicts.purge_old_risk_verdicts", return_value=0),
        patch("src.storage.portfolio_snapshots.prune_portfolio_snapshots", return_value=0),
        patch("src.storage.maintenance.backup_database", return_value=None),
        patch("src.storage.maintenance.backup_all_stores", return_value=[]),
    ):
        await eod_report.run()

    assert guard_calls == [fake_ib]

    completed = get_setting(EOD_COMPLETED_KEY)
    assert completed
    datetime.fromisoformat(completed)  # ISO-8601, parses without error


# ---------------------------------------------------------------------------
# Reference symbols (risk-envelope Task 9, 2026-11-14): SPY left the universe for the spreads
# book, so its IV stopped on 2026-10-05; the IV sanity check also needs ^VIX and ^VXN closes.
# `market_data.reference_*_symbols` add them to the EOD lists without touching the universe.
# ---------------------------------------------------------------------------


def test_reference_iv_symbols_join_the_eod_iv_list(monkeypatch):
    from src.orchestrator import eod_report

    monkeypatch.setattr(eod_report, "_universe_symbols", lambda: ["AAA"])
    monkeypatch.setattr("src.storage.iv_history.latest_obs_dates", lambda syms: {})
    out = eod_report._iv_symbols(held=[])
    assert "SPY" in out and "AAA" in out  # SPY is not in the universe, and still gets its IV


@pytest.mark.asyncio
async def test_reference_price_symbols_join_the_daily_price_append(monkeypatch):
    from src.orchestrator import eod_report

    fetched: list[str] = []

    def fake_fetch(sym, period):
        fetched.append(sym)
        return []

    monkeypatch.setattr("src.analytics.price_data._fetch_yf_bars", fake_fetch)
    monkeypatch.setattr("src.storage.price_history.append_bars", lambda sym, bars: 0)
    await eod_report._append_daily_prices(["AAA"])
    assert {"AAA", "SPY", "^VIX", "^VXN"} <= set(fetched)
    assert len(fetched) == len(set(fetched))  # each symbol once


# ---------------------------------------------------------------------------
# Task 25 (audit O2-F01, A1-F03): a killed or skipped EOD is caught up on the next run. The IV
# request reaches back ten days and stores every bar not already stored; the sessions missed
# since the last completed run are trading sessions, never calendar days.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_iv_append_backfills_every_missing_bar(isolated_db) -> None:
    from src.orchestrator import eod_report
    from src.storage.iv_history import append_observation
    from src.storage.models import IVHistoryRow

    ib = MagicMock()
    bars = [
        MagicMock(date=date(2026, 12, 9), close=0.41),
        MagicMock(date=date(2026, 12, 10), close=0.42),
        MagicMock(date=date(2026, 12, 11), close=0.43),
    ]
    ib.reqHistoricalDataAsync = AsyncMock(return_value=bars)
    assert append_observation("AAPL", date(2026, 12, 9), 0.41) is True  # one already stored

    with patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(return_value=MagicMock())):
        appended = await eod_report._append_one_iv(ib, "AAPL", 5.0)

    assert appended == 2
    assert ib.reqHistoricalDataAsync.call_args.kwargs["durationStr"] == "10 D"
    with isolated_db() as session:
        stored = sorted(
            r.obs_date for r in session.query(IVHistoryRow).filter_by(symbol="AAPL").all()
        )
    assert stored == [date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    # A second call has nothing left to add.
    with patch("src.ibkr.contracts.qualify_stock_async", new=AsyncMock(return_value=MagicMock())):
        assert await eod_report._append_one_iv(ib, "AAPL", 5.0) == 0


def test_catch_up_skips_weekends_and_holidays() -> None:
    """Review Focus 5: a missed EOD followed by a weekend counts trading sessions only."""
    from src.orchestrator.eod_report import missed_sessions

    # Thu's run completed, Fri's was lost, Mon's is running: only Fri was missed.
    assert missed_sessions(date(2026, 12, 10), date(2026, 12, 14)) == [date(2026, 12, 11)]
    # Fri's run completed: the weekend is not a miss.
    assert missed_sessions(date(2026, 12, 11), date(2026, 12, 14)) == []
    # Wed completed, Thu and Fri lost, Mon running.
    assert missed_sessions(date(2026, 12, 9), date(2026, 12, 14)) == [
        date(2026, 12, 10),
        date(2026, 12, 11),
    ]
    # Thanksgiving (Thu 26 Nov 2026) is a holiday, Fri 27 Nov is a trading day.
    assert missed_sessions(date(2026, 11, 25), date(2026, 11, 30)) == [date(2026, 11, 27)]
    # Christmas (Fri 25 Dec 2026): Thu 24 Dec trades, Fri 25 does not.
    assert missed_sessions(date(2026, 12, 23), date(2026, 12, 28)) == [date(2026, 12, 24)]
    # Nothing to compare with, or the same day re-run: nothing missed.
    assert missed_sessions(None, date(2026, 12, 14)) == []
    assert missed_sessions(date(2026, 12, 14), date(2026, 12, 14)) == []
    assert missed_sessions(date(2026, 12, 15), date(2026, 12, 14)) == []


@pytest.mark.asyncio
async def test_the_price_append_includes_every_governing_index(monkeypatch):
    """XBI (LABU's governing index) is kept fresh without joining the universe (W-12)."""
    from src.orchestrator import eod_report

    fetched: list[str] = []

    def fake_fetch(sym, period):
        fetched.append(sym)
        return []

    monkeypatch.setattr("src.analytics.price_data._fetch_yf_bars", fake_fetch)
    monkeypatch.setattr("src.storage.price_history.append_bars", lambda sym, bars: 0)
    assert {"QQQ", "SOXX", "XBI"} <= set(eod_report._reference_price_symbols())
    await eod_report._append_daily_prices(["AAA"])
    assert {"AAA", "SPY", "^VIX", "^VXN", "QQQ", "SOXX", "XBI"} <= set(fetched)
    assert len(fetched) == len(set(fetched))  # each symbol once
