"""Mastermind B1 Task 7: the BOOK fact block's loader (it reads the trading DB and writes nothing)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.fact_types import render_block
from src.common.schemas import (
    AccountSnapshot,
    OptionQuote,
    OptionRight,
    PositionSnapshot,
    RollDecision,
)
from src.reporting import book_facts
from src.reporting.book_facts import build_book_block
from src.storage import roll_answers
from src.storage.models import (
    EnvelopeSnapshotRow,
    FillRow,
    IVHistoryRow,
    OrderRow,
    PriceHistoryRow,
)
from src.storage.portfolio_snapshots import save_portfolio_snapshot

NOW = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)  # a Monday, 10:00 ET: inside RTH
SNAP_AT = NOW - timedelta(minutes=2)
EXPIRY = date(2026, 11, 27)
CON_ID = 932594859


@pytest.fixture(autouse=True)
def _fresh_scoreboard_cache(monkeypatch):
    monkeypatch.setattr(book_facts, "_SCOREBOARD_CACHE", {})


def _put() -> PositionSnapshot:
    return PositionSnapshot(
        symbol="PLTR  261127P00150000",
        sec_type="OPT",
        position=-1.0,
        avg_cost=226.07,
        market_price=4.08,
        unrealized_pnl=-181.59,
        right=OptionRight.PUT,
        strike=150.0,
        expiry=EXPIRY,
        underlying="PLTR",
        con_id=CON_ID,
    )


def _shares() -> PositionSnapshot:
    return PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        unrealized_pnl=-900.0,
        underlying="PLTR",
    )


def _quote(spot: float = 151.0) -> OptionQuote:
    return OptionQuote(
        underlying="PLTR",
        right=OptionRight.PUT,
        strike=150.0,
        expiry=EXPIRY,
        bid=4.0,
        ask=4.2,
        delta=-0.42,
        iv=0.5,
        underlying_price=spot,
    )


@pytest.fixture()
def book(db):
    """A snapshot (a fake account id) of one short put and 100 shares, an envelope row, fifteen
    PLTR closes ending at $149, a stored IV of 55%, one mark and one older dry-run decision."""
    save_portfolio_snapshot(
        account=AccountSnapshot(
            account="DU0000000",
            net_liquidation=588_727.0,
            total_cash=450_000.0,
            buying_power=900_000.0,
            maintenance_margin=50_000.0,
            excess_liquidity=470_000.0,
        ),
        positions=[_shares(), _put()],
        source="monitor",
        captured_at=SNAP_AT,
    )
    zeros = dict.fromkeys(
        (
            "s10 s20 g10 p20 t20 s_smh s10_vol10 s10_net s20_net g10_net p20_net t20_net "
            "s_smh_net s10_vol10_net uew"
        ).split(),
        1.0,
    )
    with db() as s:
        s.add(
            EnvelopeSnapshotRow(
                captured_at=(NOW - timedelta(minutes=3)).replace(tzinfo=None),
                source="live",
                enforce="on",
                measured=True,
                s10_limit=15.0,
                uew_limit=0.9,
                nlv=588_727.0,
                cash_after_itm=410_000.0,
                **{**zeros, "s10": 11.2},
            )
        )
        s.add(IVHistoryRow(symbol="PLTR", obs_date=date(2026, 11, 20), iv=0.55))
        for i in range(15):
            day = date(2026, 11, 20) - timedelta(days=14 - i)
            s.add(
                PriceHistoryRow(
                    symbol="PLTR",
                    obs_date=day,
                    open=148.0,
                    high=151.0,
                    low=146.0,
                    close=149.0,
                )
            )
    roll_answers.record_decision(
        _put(),
        RollDecision(action="assign", reason="net_below_floor", detail="Let it assign."),
        source="dry_run",
        approval_id=None,
        now=NOW - timedelta(minutes=20),
    )
    return db


def _mark(minutes_ago: float, spot: float = 151.0) -> None:
    roll_answers.record_mark(
        _put(), _quote(spot), "no_trigger", now=NOW - timedelta(minutes=minutes_ago)
    )


def _by_key(block) -> dict[str, str]:  # noqa: ANN001
    return {f.key: f.text for f in block.facts}


def test_the_block_shows_account_lines_then_the_names(book) -> None:
    _mark(1)
    block = build_book_block(NOW)
    keys = [f.key for f in block.facts]
    assert keys[0] == "account.nlv" and "gate.p7" in keys
    order = [
        keys.index("gate.p7"),
        keys.index("name.PLTR.shares"),
        keys.index(f"pos.{CON_ID}.pnl"),
    ]
    assert order == sorted(order)  # the account lines, then the name, then its short
    text = render_block(block, NOW)
    assert text.splitlines()[0].startswith("=== BOOK (as of 2026-11-23 14:58Z;")
    assert "BK1 NLV $588,727" in text
    assert "PLTR: 100 shares, wheel-adjusted basis $160.00, unrealised -$900" in text
    assert "S10 (SPY -10%): loss 11.2% of NLV gross" in text  # from the envelope row
    # names given: the account lines plus exactly those names
    none = build_book_block(NOW, ["NVDA"])
    assert "name.PLTR.shares" not in [f.key for f in none.facts]
    assert none.facts[0].key == "account.nlv"


def test_the_index_scenarios_use_stored_iv_and_say_so(book) -> None:
    facts = _by_key(build_book_block(NOW))
    scenario = facts["account.scenario"]
    assert "index -5%:" in scenario and "index +5%:" in scenario and "[stored IV]" in scenario
    assert "index -10%: 11.2% (envelope 14:57Z)" in scenario  # the envelope row's S10, not ours
    # nothing manual is held, so the discretionary budget reads zero used (a measured zero)
    assert facts["budget.discretionary"] == "discretionary budget: 0.0 of 5 S10 points used"


def test_an_unmeasured_scenario_is_left_out_not_shown_as_zero(book, db) -> None:
    with db() as s:
        s.query(IVHistoryRow).delete()  # the short put has no IV to revalue it at
    block = build_book_block(NOW)
    facts = _by_key(block)
    assert (
        "index -5%" not in facts["account.scenario"]
        and "index +5%" not in facts["account.scenario"]
    )
    assert "budget.discretionary" not in facts
    assert "scenario" in block.note


def test_a_live_mark_beats_the_close(book) -> None:
    _mark(1, spot=151.0)
    text = _by_key(build_book_block(NOW))[f"pos.{CON_ID}.distance"]
    assert "spot $151.00 (live)" in text and "(+0.7%" in text


def test_a_stale_mark_is_not_live(book) -> None:
    _mark(6, spot=151.0)  # older than five minutes: the close ($149) stands in, and says so
    facts = _by_key(build_book_block(NOW))
    assert "spot $149.00 (close), ITM by $1.00" in facts[f"pos.{CON_ID}.distance"]
    assert f"pos.{CON_ID}.odds" in facts and "delta" not in facts[f"pos.{CON_ID}.odds"]


def test_the_policys_answer_is_the_newest_of_the_mark_and_the_decision(book) -> None:
    _mark(1)  # no_trigger a minute ago; the dry-run decision is twenty minutes old
    assert (
        "roll policy says none (no_trigger; mark 14:59Z)"
        in _by_key(build_book_block(NOW))[f"pos.{CON_ID}.policy"]
    )
    # with no mark at all the decision is the answer
    from src.storage.db import session_scope
    from src.storage.models import RollAnswerRow

    with session_scope() as s:
        s.query(RollAnswerRow).filter(RollAnswerRow.kind == "mark").delete()
    text = _by_key(build_book_block(NOW))[f"pos.{CON_ID}.policy"]
    assert text.endswith("roll policy says assign (net_below_floor; dry_run 14:40Z)")


def test_a_stale_snapshot_withholds_the_block(book, db) -> None:
    with db() as s:
        from src.storage.models import PortfolioSnapshotRow

        s.query(PortfolioSnapshotRow).update(
            {"captured_at": (NOW - timedelta(minutes=21)).replace(tzinfo=None)}
        )
    block = build_book_block(NOW)
    assert render_block(block, NOW) == "=== BOOK (STALE since 2026-11-23 14:39Z; not shown) ==="


def test_after_the_close_the_snapshot_stays_fresh_for_eighteen_hours(book) -> None:
    evening = datetime(2026, 11, 23, 22, 0, tzinfo=UTC)  # 17:00 ET, the session is over
    assert render_block(build_book_block(evening), evening).startswith("=== BOOK (as of")
    next_morning = SNAP_AT + timedelta(hours=18, minutes=1)  # 07:59 ET: before the open
    assert render_block(build_book_block(next_morning), next_morning).startswith(
        "=== BOOK (STALE since"
    )


def test_no_snapshot_at_all_is_a_stale_block_not_an_error(db) -> None:
    block = build_book_block(NOW)
    assert block.facts == () and "portfolio_snapshots" in block.note
    assert "STALE since unknown" in render_block(block, NOW)


def test_a_failing_source_is_named_not_raised(book, monkeypatch) -> None:
    def boom(today):  # noqa: ANN001, ANN202
        raise RuntimeError("benchmark closes unreadable")

    monkeypatch.setattr(book_facts, "build_scoreboard", boom)
    block = build_book_block(NOW)
    assert "scoreboard" in block.note
    keys = [f.key for f in block.facts]
    assert "account.nlv" in keys and not any(k.startswith("score.") for k in keys)
    assert "unavailable: scoreboard" in render_block(block, NOW)


def test_stopouts_are_ported_unchanged(book, db) -> None:
    # The retired ``src/claude/book_context.py`` (deleted in Task 15) held byte-identical copies
    # of ``load_stopouts`` and ``_fallback_close_parts`` (compared by source before the deletion);
    # this test pins the lines they produced.
    snap = {
        "underlying": "TQQQ",
        "strategy": "cash_secured_put",
        "right": "P",
        "strike": 78.0,
        "expiry": "2026-11-23",
        "premium": 1.2,
    }
    with db() as s:
        s.add(OrderRow(candidate_id="open-1", state="filled", snapshot=snap, filled_qty=10))
        s.add(
            FillRow(
                order_id=2,
                candidate_id="open-1",
                action="BUY",
                filled_qty=10,
                avg_price=3.1,
                close_reason="loss_exit",
                filled_at=datetime(2026, 11, 21, 18, 0),
            )
        )
        s.add(  # a profit take and an old stop-out are not shown
            FillRow(
                order_id=3,
                candidate_id="open-1",
                action="BUY",
                filled_qty=1,
                avg_price=0.2,
                close_reason="profit_take",
                filled_at=datetime(2026, 11, 21, 18, 5),
            )
        )
        s.add(
            FillRow(
                order_id=4,
                candidate_id="open-1",
                action="BUY",
                filled_qty=1,
                avg_price=3.0,
                close_reason="loss_exit",
                filled_at=datetime(2026, 10, 1, 18, 0),
            )
        )
    today = date(2026, 11, 23)
    new = book_facts.load_stopouts(days=5, today=today)
    assert new == {"TQQQ": ["Nov 21: 78P Nov 23 x10 (sold $1.20, bought back $3.10)"]}
    # a name with a stop-out shows it as a fact beside its other lines
    block = build_book_block(NOW, ["TQQQ"])
    assert _by_key(block)["stopout.TQQQ.1"] == (
        "TQQQ: stop-out Nov 21: 78P Nov 23 x10 (sold $1.20, bought back $3.10)"
    )


@pytest.mark.parametrize(
    ("minutes_after", "stale"), [(6, False), (14, False), (19, False), (21, True)]
)
def test_the_book_block_admits_the_monitors_own_snapshot_in_rth(book, minutes_after, stale) -> None:
    """Review I1: the monitor writes a snapshot every 15 minutes, so a block aged from it must
    stay fresh through one interval plus jitter (20 minutes), not 5."""
    from src.common.fact_types import is_stale

    now = SNAP_AT + timedelta(minutes=minutes_after)
    block = build_book_block(now)
    assert block.as_of is not None
    assert is_stale(block, now) is stale
