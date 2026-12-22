"""Mastermind B1 Task 20: the decision-episode recorder and resolver (R-F1 to R-F3, R-F6).

Rows are seeded by hand (the shapes of ``docs/runs/run-1/evidence/data/verdict_ledger.csv`` and
``sizing_actions.csv``, with dates moved after a run 2 boundary; no account id anywhere)."""

from __future__ import annotations

import inspect
from datetime import UTC, date, datetime, timedelta

import pytest

from src.claude.eval import episodes, valuation
from src.claude.eval import sizing_counterfactual as sc
from src.claude.eval.episodes import load_all, load_episodes, record_episodes, resolve_episodes
from src.storage import run_boundary
from src.storage.models import (
    ApprovalRow,
    CandidateRow,
    ClaudeReviewRow,
    DecisionEpisodeRow,
    FillRow,
    OrderRow,
    PortfolioSnapshotRow,
    PriceHistoryRow,
    RepairProposalRow,
    ReviewOutcomeRow,
    RollAnswerRow,
    RollReviewRow,
    RunBoundaryRow,
    SizingActionRow,
    VerdictLedgerRow,
)

BOUNDARY_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)  # run 2 starts (a Wednesday)
DAY = date(2026, 11, 23)  # a Monday after it
AT = datetime(2026, 11, 23, 15, 0)  # 10:00 ET on DAY, naive UTC as stored
EXPIRY = date(2026, 12, 4)  # the entries' expiry
NOW = datetime(2026, 12, 11, 21, tzinfo=UTC)  # after every expiry below
ROLL_EXPIRY = date(2026, 11, 27)  # the short's own expiry
NEW_EXPIRY = date(2026, 12, 4)  # the rolled-into short's
CON = 4242
SYMBOL = "XYZ 261127P00095000"


@pytest.fixture(autouse=True)
def _record(db, monkeypatch) -> None:  # noqa: ANN001
    """Run 2 marked; the price provider never reached."""
    run_boundary.mark_boundary(2, BOUNDARY_AT, 588_867.0, "Run 1 liquidated")
    monkeypatch.setattr(sc, "_provider_closes", lambda symbol, start, end: {})


# --------------------------------------------------------------------------- #
# Seeds
# --------------------------------------------------------------------------- #


def _bars(db, symbol: str, closes: dict[date, float]) -> None:  # noqa: ANN001
    with db() as s:
        for d, c in closes.items():
            s.add(PriceHistoryRow(symbol=symbol, obs_date=d, open=c, high=c, low=c, close=c))


def _flat(
    db, symbol: str, price: float, *, start: date = DAY, end: date = date(2026, 12, 10)
) -> None:  # noqa: ANN001
    closes, d = {}, start
    while d <= end:
        if d.weekday() < 5:
            closes[d] = price
        d += timedelta(days=1)
    _bars(db, symbol, closes)


def _entry(  # noqa: ANN001
    db,
    cid: str = "c1",
    *,
    symbol: str = "XYZ",
    contracts: int = 3,
    premium: float = 2.0,
    strike: float = 95.0,
    iv: float | None = 30.0,
    day: date = DAY,
    at: datetime = AT,
    strategy: str = "cash_secured_put",
    roll_from: dict | None = None,
) -> None:
    """A candidate and its verdict-ledger row."""
    payload: dict = {"contracts": contracts, "premium": premium, "current_iv": iv}
    if roll_from:
        payload["roll_from"] = roll_from
    with db() as s:
        s.add(
            CandidateRow(
                candidate_id=cid,
                run_id="r1",
                strategy=strategy,
                underlying=symbol,
                right="P",
                strike=strike,
                expiry=EXPIRY,
                payload=payload,
                created_at=at,
            )
        )
        s.add(
            VerdictLedgerRow(
                candidate_id=cid,
                run_id="r1",
                scan_date=day,
                underlying=symbol,
                strategy=strategy,
                right="P",
                strike=strike,
                expiry=EXPIRY,
                created_at=at,
                updated_at=at,
            )
        )


def _outcome(
    db, *, kind: str = "review", ref: str = "r1", error: str | None = None, at: datetime = AT
) -> int:  # noqa: ANN001
    with db() as s:
        row = ReviewOutcomeRow(
            created_at=at,
            kind=kind,
            ref=ref,
            backend="cli",
            model="sonnet",
            effort="default",
            prompt_version="2026-11-25.1",
            prompt_hash="aaaaaaaaaaaa",
            context_version="bbbbbbbbbbbb",
            error=error,
        )
        s.add(row)
        s.flush()
        return row.id


def _review(  # noqa: ANN001
    db,
    cid: str = "c1",
    *,
    backend: str | None = "cli",
    max_contracts: int | None = 1,
    outcome_id: int | None = None,
) -> None:
    with db() as s:
        s.add(
            ClaudeReviewRow(
                candidate_id=cid,
                priority=1,
                recommendation="sell",
                payload={"max_contracts": max_contracts, "backend": backend},
                model="sonnet",
                prompt_version="2026-11-25.1",
                effort="default",
                prompt_hash="aaaaaaaaaaaa",
                context_version="bbbbbbbbbbbb",
                backend=backend,
                outcome_id=outcome_id,
                created_at=AT,
            )
        )


def _snapshot(db, positions: list[dict], *, at: datetime = AT - timedelta(hours=1)) -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            PortfolioSnapshotRow(captured_at=at, source="monitor", account={}, positions=positions)
        )


def _short_position(*, qty: int = -2, strike: float = 95.0, avg_cost: float = 226.0) -> dict:
    return {
        "symbol": SYMBOL,
        "sec_type": "OPT",
        "position": qty,
        "avg_cost": avg_cost,
        "right": "P",
        "strike": strike,
        "expiry": ROLL_EXPIRY.isoformat(),
        "underlying": "XYZ",
        "con_id": CON,
    }


def _mark(
    db, *, at: datetime = AT - timedelta(minutes=4), mid: float = 1.2, iv: float | None = 0.35
) -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            RollAnswerRow(
                created_at=at,
                kind="mark",
                position_symbol=SYMBOL,
                con_id=CON,
                underlying="XYZ",
                spot=94.0,
                mid=mid,
                delta=-0.4,
                iv=iv,
                trigger_state="delta_drift",
            )
        )


def _approval(db, *, new_cid: str = "roll1") -> int:  # noqa: ANN001
    with db() as s:
        row = ApprovalRow(
            candidate_id=new_cid,
            status="approved",
            snapshot={
                "candidate_id": new_cid,
                "right": "P",
                "strike": 90.0,
                "expiry": NEW_EXPIRY.isoformat(),
                "premium": 1.5,
                "current_iv": 32.0,
                "contracts": 2,
            },
        )
        s.add(row)
        s.flush()
        return row.id


def _decision(  # noqa: ANN001
    db,
    *,
    action: str = "roll",
    source: str = "policy",
    approval_id: int | None = None,
    at: datetime = AT,
) -> int:
    with db() as s:
        row = RollAnswerRow(
            created_at=at,
            kind="decision",
            position_symbol=SYMBOL,
            con_id=CON,
            underlying="XYZ",
            action=action,
            reason="credit_roll",
            detail="",
            source=source,
            approval_id=approval_id,
        )
        s.add(row)
        s.flush()
        return row.id


def _roll_review(
    db, answer_id: int, family: str, *, backend: str = "cli", outcome_id: int | None = None
) -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            RollReviewRow(
                created_at=AT,
                position_symbol=SYMBOL,
                con_id=CON,
                answer_id=answer_id,
                outcome_id=outcome_id,
                policy_action="roll",
                recommendation=family,
                family=family,
                derived_stance="agree",
                backend=backend,
            )
        )


def _roll_setup(db, *, action: str = "roll") -> int:  # noqa: ANN001
    """A held short, a mark and the policy's decision; returns the decision's id."""
    _snapshot(db, [_short_position()])
    _mark(db)
    approval = _approval(db) if action == "roll" else None
    return _decision(db, action=action, approval_id=approval)


def _rows(db) -> list[DecisionEpisodeRow]:  # noqa: ANN001
    with db() as s:
        rows = s.query(DecisionEpisodeRow).order_by(DecisionEpisodeRow.id).all()
        s.expunge_all()
        return rows


# --------------------------------------------------------------------------- #
# Entries
# --------------------------------------------------------------------------- #


def test_an_entry_episode_records_the_menu_and_claudes_pick(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db, max_contracts=1, outcome_id=_outcome(db))
    _snapshot(db, [{"symbol": "XYZ", "sec_type": "STK", "position": 100}])
    _flat(db, "XYZ", 100.0)
    assert record_episodes(DAY) == 1
    (row,) = _rows(db)
    assert (row.kind, row.run, row.cluster, row.ref) == ("entry", 2, "2026-11-23", "c1")
    assert (row.baseline, row.claude_pick, row.skip_pick, row.size) == ("3", "1", "0", 3)
    assert row.dumb_pick == "1"  # the book holds XYZ: same_bet_halve is 3 // 2
    assert row.missing_cause is None and row.menu is None
    assert row.window == {
        "model": "sonnet",
        "effort": "default",
        "prompt_hash": "aaaaaaaaaaaa",
        "context_version": "bbbbbbbbbbbb",
        "prereg_version": "b1-v1",
    }
    assert resolve_episodes(NOW) == 1
    (row,) = _rows(db)
    assert sorted(row.menu) == ["0", "1", "2", "3"] and row.menu["0"] == [0.0, 0.0]


def test_a_cli_review_that_does_not_cut_keeps_the_deterministic_size(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db, max_contracts=None)
    record_episodes(DAY)
    (row,) = _rows(db)
    assert (row.claude_pick, row.missing_cause, row.dumb_pick) == ("3", None, "3")


def test_same_bet_halve_follows_the_stacking_rule(db) -> None:  # noqa: ANN001
    """Another tech-linked put sold that ET day halves a tech-linked name's size; a name that is
    not tech-linked is never halved by it."""
    _entry(db, "sold", symbol="NVDA")
    _entry(db, "next", symbol="AMD")
    _entry(db, "plain", symbol="XYZ")
    with db() as s:
        s.add(
            FillRow(
                order_id=1,
                candidate_id="sold",
                action="SELL",
                filled_qty=1,
                avg_price=2.0,
                filled_at=AT,
            )
        )
    record_episodes(DAY)
    dumb = {r.ref: r.dumb_pick for r in _rows(db)}
    assert dumb == {"sold": "3", "next": "1", "plain": "3"}  # NVDA sold it; AMD stacks; XYZ is free


def test_an_ollama_review_is_missing_with_its_cause(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db, backend="ollama", max_contracts=0)
    record_episodes(DAY)
    (row,) = _rows(db)
    assert row.claude_pick is None and row.missing_cause == "ollama"


def test_a_failed_call_is_missing_with_its_cause(db) -> None:  # noqa: ANN001
    _entry(db)
    _outcome(db, error="timeout")  # the scan's call timed out: no ClaudeReviewRow
    record_episodes(DAY)
    (row,) = _rows(db)
    assert row.claude_pick is None and row.missing_cause == "timeout"
    assert row.window["model"] == "sonnet"  # the call's stamp still names the window


def test_a_review_that_never_came_back_reads_no_review(db) -> None:  # noqa: ANN001
    _entry(db)
    record_episodes(DAY)
    (row,) = _rows(db)
    assert (row.claude_pick, row.missing_cause) == (None, "no_review")


def test_an_out_of_range_cut_is_invalid(db) -> None:  # noqa: ANN001
    _entry(db, "high")
    _entry(db, "low")
    _review(db, "high", max_contracts=7)
    _review(db, "low", max_contracts=-1)
    record_episodes(DAY)
    assert {r.ref: (r.claude_pick, r.missing_cause) for r in _rows(db)} == {
        "high": (None, "invalid"),
        "low": (None, "invalid"),
    }


def test_only_gate_passed_opening_csps_are_entry_episodes(db) -> None:  # noqa: ANN001
    _entry(db, "cc", strategy="covered_call")
    _entry(db, "roll", roll_from={"symbol": "x"})
    _entry(db, "old", day=DAY - timedelta(days=1))
    assert record_episodes(DAY) == 0


# --------------------------------------------------------------------------- #
# Rolls
# --------------------------------------------------------------------------- #


def test_a_roll_episode_reads_the_decision_and_the_review(db) -> None:  # noqa: ANN001
    answer = _roll_setup(db)
    _roll_review(db, answer, "close", outcome_id=_outcome(db, kind="roll", ref=SYMBOL))
    assert record_episodes(DAY) == 1
    (row,) = _rows(db)
    assert (row.kind, row.cluster, row.ref, row.size) == ("roll", SYMBOL, str(CON), 2)
    assert (row.baseline, row.claude_pick, row.dumb_pick, row.skip_pick) == (
        "policy",
        "close",
        "close",
        "hold",
    )
    assert row.missing_cause is None and row.window["model"] == "sonnet"
    i = row.inputs
    assert (i["mid"], i["credit"], i["qty"], i["policy_family"]) == (1.2, 2.26, 2, "roll")
    assert i["iv_pct"] == pytest.approx(35.0) and i["new_leg"]["strike"] == 90.0


def test_a_roll_review_that_agrees_picks_the_policy_item(db) -> None:  # noqa: ANN001
    answer = _roll_setup(db)
    _roll_review(db, answer, "roll")
    record_episodes(DAY)
    assert _rows(db)[0].claude_pick == "policy"


def test_a_roll_against_a_policy_that_did_not_roll_is_off_the_menu(db) -> None:  # noqa: ANN001
    answer = _roll_setup(db, action="assign")
    _roll_review(db, answer, "roll")
    record_episodes(DAY)
    (row,) = _rows(db)
    assert (row.claude_pick, row.missing_cause) == (None, "off_menu")
    assert row.inputs["new_leg"] is None  # an assign policy has no rolled-into leg


def test_a_roll_without_a_review_names_why(db) -> None:  # noqa: ANN001
    _roll_setup(db)
    _outcome(db, kind="roll", ref=SYMBOL, error="cli_error", at=AT + timedelta(minutes=2))
    record_episodes(DAY)
    assert _rows(db)[0].missing_cause == "cli_error"


def test_a_roll_nobody_asked_about_is_not_asked(db) -> None:  # noqa: ANN001
    _roll_setup(db)
    record_episodes(DAY)
    assert _rows(db)[0].missing_cause == "not_asked"


def test_only_the_first_policy_decision_of_a_short_is_the_episode(db) -> None:  # noqa: ANN001
    _roll_setup(db)
    _decision(db, action="defer", at=AT - timedelta(minutes=1))  # a deferral decides nothing
    _decision(db, action="close", source="dry_run", at=AT - timedelta(minutes=2))
    _decision(db, action="close", at=AT + timedelta(minutes=30))  # a later re-evaluation
    assert record_episodes(DAY) == 1
    assert _rows(db)[0].inputs["policy_action"] == "roll"


def test_a_decision_with_no_mark_or_position_is_not_an_episode(db) -> None:  # noqa: ANN001
    _snapshot(db, [_short_position()])
    _decision(db, action="hold")  # no mark within the age limit
    assert record_episodes(DAY) == 0


# --------------------------------------------------------------------------- #
# Blocked and repair
# --------------------------------------------------------------------------- #


def _blocked(db, *, kind: str = "regime_ceiling", resolved: bool = True) -> int:  # noqa: ANN001
    with db() as s:
        row = SizingActionRow(
            candidate_id="c9",
            underlying="XYZ",
            strategy="cash_secured_put",
            right="P",
            strike=95.0,
            expiry=EXPIRY,
            premium=2.0,
            kind=kind,
            regime="stressed",
            deterministic_contracts=5,
            sent_contracts=2,
            action_day=DAY,
            record_key="c9",
            created_at=AT,
            shadow_pnl_rules=120.0 if resolved else None,
            shadow_pnl_expiry=150.0 if resolved else None,
            resolved_at=AT if resolved else None,
        )
        s.add(row)
        s.flush()
        return row.id


def _repair(db, *, shadow: float | None = 80.0) -> int:  # noqa: ANN001
    with db() as s:
        row = RepairProposalRow(
            created_at=AT,
            day=DAY,
            kind="trim",
            symbol="XYZ",
            s10_before=0.2,
            s10_after=0.1,
            uew_before=0.2,
            uew_after=0.1,
            payload={},
            shadow_value=shadow,
        )
        s.add(row)
        s.flush()
        return row.id


def test_blocked_and_repair_episodes_are_not_asked(db) -> None:  # noqa: ANN001
    _blocked(db)
    _blocked(db, kind="claude_cut")  # Claude's own rows are the entry episodes' business
    _repair(db)
    assert record_episodes(DAY) == 2
    rows = {r.kind: r for r in _rows(db)}
    assert set(rows) == {"blocked", "repair"}
    for r in rows.values():
        assert (r.claude_pick, r.missing_cause) == (None, "not_asked")
    assert resolve_episodes(NOW) == 2
    rows = {r.kind: r for r in _rows(db)}
    assert rows["blocked"].menu == {"sent": [0.0, 0.0], "deterministic": [120.0, 150.0]}
    assert rows["repair"].menu == {"take": [80.0, 80.0], "skip": [0.0, 0.0]}


def test_a_blocked_row_waits_for_its_own_valuation(db) -> None:  # noqa: ANN001
    _blocked(db, resolved=False)
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 0


def test_a_repair_episode_follows_the_proposals_shadow_value(db) -> None:  # noqa: ANN001
    pid = _repair(db, shadow=None)
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 0  # nothing marked yet: never zero
    with db() as s:
        s.get(RepairProposalRow, pid).shadow_value = 40.0
    assert resolve_episodes(NOW) == 1
    with db() as s:
        s.get(RepairProposalRow, pid).shadow_value = 55.0  # re-marked at the next EOD
    assert resolve_episodes(NOW) == 0
    assert _rows(db)[0].menu["take"] == [55.0, 55.0]


# --------------------------------------------------------------------------- #
# Recording rules
# --------------------------------------------------------------------------- #


def test_recording_twice_writes_each_episode_once(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db)
    answer = _roll_setup(db)
    _roll_review(db, answer, "close")
    _blocked(db)
    _repair(db)
    assert record_episodes(DAY) == 4
    assert record_episodes(DAY) == 0  # the EOD re-run
    assert len(_rows(db)) == 4


def test_a_second_run_writes_nothing_new(db) -> None:  # noqa: ANN001
    """MM-5: the EOD re-records the last five sessions every run; a day already recorded writes
    nothing the second time, whether the EOD or the backfill script asks."""
    from scripts import record_episodes as script
    from src.orchestrator.eod_report import last_sessions

    _entry(db)
    _review(db)
    _blocked(db)
    today = date(2026, 11, 27)  # the Friday after DAY: five sessions back reaches DAY
    window = sorted({*last_sessions(today), today})
    assert DAY in window
    first = sum(record_episodes(d) for d in window)
    assert first == 2
    assert sum(record_episodes(d) for d in window) == 0
    assert script.main(["--day", DAY.isoformat()]) == 0  # the backfill on a recorded day
    assert len(_rows(db)) == 2


def test_nothing_before_the_run_2_boundary(db) -> None:  # noqa: ANN001
    before = datetime(2026, 11, 17, 15, 0)
    _entry(db, day=date(2026, 11, 17), at=before)
    assert record_episodes(date(2026, 11, 17)) == 0
    # the same day after the boundary instant: the ET day is 18 Nov, the boundary 13:53 ET
    early = datetime(2026, 11, 18, 14, 0)  # 09:00 ET, before the 13:53 ET boundary
    _entry(db, "early", day=date(2026, 11, 18), at=early)
    _entry(db, "late", day=date(2026, 11, 18), at=datetime(2026, 11, 18, 20, 0))
    assert record_episodes(date(2026, 11, 18)) == 1
    assert [r.ref for r in _rows(db)] == ["late"]


def test_nothing_is_recorded_while_run_2_is_unmarked(db) -> None:  # noqa: ANN001
    with db() as s:
        s.query(RunBoundaryRow).delete()
    _entry(db)
    assert record_episodes(DAY) == 0


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #


def test_an_entry_resolves_at_expiry_under_both_valuations(db) -> None:  # noqa: ANN001
    _entry(db, premium=2.0)
    _review(db)
    _flat(db, "XYZ", 100.0)  # above the 95 strike all the way: the put expires worthless
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 1
    (row,) = _rows(db)
    one_rules, one_expiry = row.menu["1"]
    assert one_expiry == pytest.approx(200.0)  # the whole $2.00 credit
    assert 0.0 < one_rules < 200.0  # the profit-take line closed it earlier
    assert row.menu["3"] == [pytest.approx(3 * one_rules), pytest.approx(3 * one_expiry)]
    expected = valuation.rules_value(
        2.0,
        95.0,
        "P",
        DAY,
        EXPIRY,
        30.0,
        {d: 100.0 for d in (DAY + timedelta(days=n) for n in range(40))},
        **episodes._rule_lines("XYZ", "P", DAY, EXPIRY, loss=True),
    )
    assert expected is not None and one_rules == pytest.approx(expected[0])
    assert row.resolved_at is not None and row.ru is not None and row.ru > 0


def test_a_traded_lot_resolves_at_its_realised_value(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db)
    with db() as s:
        s.add(
            FillRow(
                order_id=1,
                candidate_id="c1",
                action="SELL",
                filled_qty=3,
                avg_price=2.0,
                commission=3.0,
                filled_at=AT,
            )
        )
        s.add(
            FillRow(
                order_id=2,
                candidate_id="c1",
                action="BUY",
                filled_qty=3,
                avg_price=0.5,
                commission=3.0,
                close_reason="profit_take",
                filled_at=datetime(2026, 11, 27, 15, 0),
            )
        )
    record_episodes(DAY)
    assert resolve_episodes(datetime(2026, 11, 28, 15, tzinfo=UTC)) == 1  # before the expiry
    (row,) = _rows(db)
    per = ((2.0 - 0.5) * 100 * 3 - 6.0) / 3  # what the three contracts earned each
    assert row.menu["2"] == [pytest.approx(2 * per), pytest.approx(2 * per)]  # exact: both agree


def test_a_traded_lot_that_is_still_open_waits(db) -> None:  # noqa: ANN001
    _entry(db)
    with db() as s:
        s.add(
            FillRow(
                order_id=1,
                candidate_id="c1",
                action="SELL",
                filled_qty=3,
                avg_price=2.0,
                filled_at=AT,
            )
        )
    record_episodes(DAY)
    assert resolve_episodes(datetime(2026, 11, 28, 15, tzinfo=UTC)) == 0


def test_a_roll_resolves_close_hold_and_roll_items(db) -> None:  # noqa: ANN001
    answer = _roll_setup(db)
    _roll_review(db, answer, "hold")
    _flat(db, "XYZ", 100.0)  # the short (95) and the rolled-into (90) both expire worthless
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 1
    (row,) = _rows(db)
    close = -1.2 * 100 * 2
    assert row.menu["close"] == [close, close]
    base = 2.26 * 100
    hold_rules = valuation.rules_value(
        2.26,
        95.0,
        "P",
        DAY,
        ROLL_EXPIRY,
        35.0,
        {d: 100.0 for d in (DAY + timedelta(days=n) for n in range(40))},
        **episodes._rule_lines("XYZ", "P", DAY, ROLL_EXPIRY, loss=False),
    )
    assert hold_rules is not None
    assert row.menu["hold"] == [pytest.approx((hold_rules[0] - base) * 2), pytest.approx(0.0)]
    # roll: buy the old short back at the mid, then the new one's credit less its payoff
    assert row.menu["roll"][1] == pytest.approx(close + 1.5 * 100 * 2)
    assert row.menu["policy"] == row.menu["roll"]  # the policy rolled: its item is the roll
    assert row.ru is not None and row.ru > 0


def test_a_taken_roll_is_replaced_by_its_realised_value(db) -> None:  # noqa: ANN001
    answer = _roll_setup(db)
    _roll_review(db, answer, "close")
    _flat(db, "XYZ", 100.0)
    with db() as s:
        approval = s.query(ApprovalRow).one()
        order = OrderRow(
            candidate_id="roll1", approval_id=approval.id, state="filled", filled_qty=2
        )
        s.add(order)
        s.flush()
        s.add(
            FillRow(
                order_id=order.id,
                candidate_id="roll1",
                action="SELL",
                filled_qty=2,
                avg_price=1.4,
                commission=2.0,
                filled_at=AT,
            )
        )
        s.add(
            FillRow(
                order_id=order.id,
                candidate_id="close-old",
                action="BUY",
                filled_qty=2,
                avg_price=1.3,
                commission=2.0,
                close_reason="roll",
                filled_at=AT,
            )
        )
    record_episodes(DAY)
    resolve_episodes(NOW)
    (row,) = _rows(db)
    new_per = 1.4 * 100 - 1.0  # the new short expired worthless: its credit less its commission
    realised = -(1.3 * 100 * 2 + 2.0) + new_per * 2
    assert row.menu["roll"] == [pytest.approx(realised), pytest.approx(realised)]
    assert row.menu["policy"] == row.menu["roll"]
    assert row.menu["close"] == [-240.0, -240.0]  # a shadow item stays a shadow item


def test_an_unsettled_expiry_waits(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db)
    record_episodes(DAY)
    # no bars at all: the expiry has passed but nothing settles it
    assert resolve_episodes(NOW) == 0
    # bars up to the day before the expiry only: still not settled, never zero
    _flat(db, "XYZ", 100.0, end=EXPIRY - timedelta(days=1))
    assert resolve_episodes(NOW) == 0
    # and before the expiry, whatever the bars say
    _flat(db, "XYZ", 100.0, start=EXPIRY, end=date(2026, 12, 10))
    assert resolve_episodes(datetime(2026, 12, 1, 15, tzinfo=UTC)) == 0
    assert _rows(db)[0].resolved_at is None and _rows(db)[0].menu is None
    assert resolve_episodes(NOW) == 1


def test_an_entry_with_no_entry_iv_waits_instead_of_guessing(db) -> None:  # noqa: ANN001
    _entry(db, iv=None)
    _review(db)
    _flat(db, "XYZ", 100.0)
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 0


def test_resolving_twice_changes_nothing(db) -> None:  # noqa: ANN001
    _entry(db)
    _review(db)
    _flat(db, "XYZ", 100.0)
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 1
    first = _rows(db)[0]
    assert resolve_episodes(NOW + timedelta(days=1)) == 0
    again = _rows(db)[0]
    assert (again.menu, again.ru, again.resolved_at) == (first.menu, first.ru, first.resolved_at)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


def test_load_episodes_returns_stats_episodes(db) -> None:  # noqa: ANN001
    _entry(db, "c1")
    _entry(db, "c2")
    _review(db, "c1", max_contracts=1)
    _review(db, "c2", backend="ollama", max_contracts=0)
    _flat(db, "XYZ", 100.0)
    record_episodes(DAY)
    resolve_episodes(NOW)
    eps = {e.key: e for e in load_episodes("entry", DAY, DAY)}
    one = eps["entry:c1:2026-11-23"]
    assert (one.kind, one.cluster, one.day, one.size) == ("entry", "2026-11-23", DAY, 3)
    assert (one.baseline, one.claude, one.dumb, one.skip) == ("3", "1", "3", "0")
    assert set(one.items) == {"0", "1", "2", "3"} and one.ru > 0
    assert eps["entry:c2:2026-11-23"].claude is None
    loaded = {item.episode.key: item for item in load_all("entry", DAY, DAY)}
    assert loaded["entry:c2:2026-11-23"].missing_cause == "ollama"
    assert loaded["entry:c1:2026-11-23"].window["prereg_version"] == "b1-v1"
    assert load_episodes("entry", DAY + timedelta(days=1), DAY + timedelta(days=9)) == []
    assert load_episodes("roll", DAY, DAY) == []


def test_an_unresolved_episode_is_not_loaded(db) -> None:  # noqa: ANN001
    _entry(db)
    record_episodes(DAY)
    assert load_episodes("entry", DAY, DAY) == []


def test_the_eod_run_records_then_resolves() -> None:
    """The wiring (Review Focus 3): the EOD run calls the recorder, then the resolver, each in its
    own guard, after the sizing counterfactual."""
    from src.orchestrator import eod_report

    src = inspect.getsource(eod_report.run)
    assert (
        src.index("resolve_actions(")
        < src.index("record_episodes(")
        < src.index("resolve_episodes(")
    )


def test_a_reused_review_keeps_the_original_calls_window(db) -> None:  # noqa: ANN001
    """Review I3: S5 reuse persists a new review row from a prior one; the row must carry the
    prior row's stamp, so the entry episode built from it reads the original call's window."""
    from sqlalchemy import update

    from src.orchestrator.scan import _load_prior, _persist_candidates
    from src.storage.models import ClaudeReviewRow
    from tests.test_claude import _make_candidate

    _entry(db)
    original = _outcome(db)
    _review(db, max_contracts=1, outcome_id=original)  # the call's own row, stamped
    from tests.test_review_outcomes import _review as _full_review

    full = _full_review(candidate_id="c1", max_contracts=1, backend="cli")
    with db() as s:  # a payload ``ClaudeReview`` can read back, as the scan's own rows carry
        s.execute(update(ClaudeReviewRow).values(payload=full.model_dump(mode="json")))
    cand = _make_candidate("c1")
    prior = _load_prior(["c1"])
    assert prior["c1"][1].prompt_hash == "aaaaaaaaaaaa"
    # the next cycle reuses it: no call, a new row
    _persist_candidates(
        [cand],
        [prior["c1"][0]],
        "r2",
        reused={cid: stamp for cid, (_r, stamp) in prior.items()},
    )
    with db() as s:
        newest = s.query(ClaudeReviewRow).order_by(ClaudeReviewRow.id.desc()).first()
        assert newest is not None and newest.id != 1
        s.execute(
            update(ClaudeReviewRow)
            .where(ClaudeReviewRow.id == 1)
            .values(created_at=AT - timedelta(days=3))
        )
        s.execute(
            update(ClaudeReviewRow).where(ClaudeReviewRow.id == newest.id).values(created_at=AT)
        )
        assert (newest.model, newest.effort, newest.prompt_hash, newest.outcome_id) == (
            "sonnet",
            "default",
            "aaaaaaaaaaaa",
            original,
        )
    _snapshot(db, [{"symbol": "XYZ", "sec_type": "STK", "position": 100}])
    _flat(db, "XYZ", 100.0)
    assert record_episodes(DAY) == 1
    (row,) = _rows(db)
    assert row.window == {
        "model": "sonnet",
        "effort": "default",
        "prompt_hash": "aaaaaaaaaaaa",
        "context_version": "bbbbbbbbbbbb",
        "prereg_version": "b1-v1",
    }
    assert row.missing_cause is None
