"""The premium trial (operator ruling 2026-12-08, paper only).

A cash-secured put that fails **only** the premium tests (`premium_below_fair_value`,
`iv_rv_below_minimum`) may open as a one-contract trial lot: at most `max_new_per_day` new lots a
day and `max_open_collateral_pct` of net liquidation open at once. Every other gate still binds.
The sizer builds such a lot as one tagged contract; the Rules Engine decides, at decision time and
again at send time, whether it may open.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.config import Config, get_config
from src.common.market_hours import today_et
from src.common.schemas import (
    FundamentalStats,
    IdealZone,
    IVStats,
    MarketRegime,
    OptionQuote,
    OptionRight,
    OrderState,
    PositionSnapshot,
    SizingContext,
    Strategy,
    TechnicalStats,
    TradeCandidate,
    Verdict,
)
from src.common.universe import invalidate_universe_cache
from src.engine.risk_engine import validate_candidates
from src.storage.db import session_scope
from src.storage.models import OrderRow
from src.strategies.cash_secured_put import screen_csp_candidates
from tests.test_engine import _account, _candidate

TRIAL = {
    "enabled": True,
    "start_date": None,
    "contracts": 1,
    "max_new_per_day": 1,
    "max_open_collateral_pct": 15.0,
    "max_spread_pct": 6.0,
}
_EXPIRY = date.today() + timedelta(days=14)


@pytest.fixture(autouse=True)
def _universe(monkeypatch):
    names = ["AAPL", "MSFT", "BAC", "TQQQ"]
    monkeypatch.setattr(
        get_config(),
        "universe",
        {
            "would_own": names,
            "actively_wheeling": names,
            "sectors": {n: "tech" for n in names},
            "leveraged_etfs": ["TQQQ"],
        },
    )
    invalidate_universe_cache()
    yield
    invalidate_universe_cache()


def set_trial(monkeypatch, **overrides) -> None:
    cfg = get_config()
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": {**TRIAL, **overrides}})


def zone(min_credit: float) -> IdealZone:
    return IdealZone(
        symbol="AAPL",
        right=OptionRight.PUT,
        spot=170.0,
        dte=20,
        min_credit=min_credit,
        strike_lo=140.0,
        strike_hi=160.0,
        strike_anchor=150.0,
    )


def short(
    cid: str = "t1",
    *,
    underlying: str = "AAPL",
    premium_short: bool = True,
    iv_rv: float | None = None,
    tagged: bool = True,
    contracts: int = 1,
    collateral: float = 15_000.0,
    score: float = 60.0,
    **update,
) -> TradeCandidate:
    """A put at strike 150 with a $3 credit, under a $4 floor when *premium_short*."""
    cand = _candidate(
        candidate_id=cid, underlying=underlying, contracts=contracts, collateral=collateral
    )
    return cand.model_copy(
        update={
            "ideal": zone(4.0 if premium_short else 1.0),
            # a 3.3% market: inside the trial's own 6% spread cap (R1b)
            "quote_bid": 2.95,
            "quote_ask": 3.05,
            "iv_rv_ratio": iv_rv,
            "premium_trial": tagged,
            "scores": cand.scores.model_copy(update={"blended_score": score}),
            **update,
        }
    )


def acct(net: float = 500_000.0):
    return _account(net_liq=net, cash=400_000.0, maintenance_margin=0.0)


def gate(cands, positions=None, **kw):
    return validate_candidates(cands, acct(), positions or [], **kw)


def seed_order(
    cid: str = "old",
    *,
    state: OrderState = OrderState.FILLED,
    filled: float = 1.0,
    underlying: str = "MSFT",
    strike: float = 150.0,
    expiry: date = _EXPIRY,
    days_ago: int = 0,
    trial: bool = True,
    close_reason: str | None = None,
) -> None:
    when = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago)
    with session_scope() as s:
        s.add(
            OrderRow(
                candidate_id=cid,
                state=state,
                filled_qty=filled,
                close_reason=close_reason,
                created_at=when,
                snapshot={
                    "strategy": Strategy.CASH_SECURED_PUT.value,
                    "underlying": underlying,
                    "strike": strike,
                    "expiry": expiry.isoformat(),
                    "contracts": 1,
                    "premium_trial": trial,
                },
            )
        )


def short_put(underlying: str, strike: float, expiry: date = _EXPIRY, qty: float = -1.0):
    return PositionSnapshot(
        symbol=f"{underlying} P",
        sec_type="OPT",
        position=qty,
        avg_cost=1.0,
        right=OptionRight.PUT,
        strike=strike,
        expiry=expiry,
        underlying=underlying,
    )


# --------------------------------------------------------------------------- #
# what the waiver covers
# --------------------------------------------------------------------------- #


def test_the_trial_is_off_by_default():
    (v,) = gate([short()])
    assert v.verdict == Verdict.REJECT
    assert v.reasons == ["premium_below_fair_value"]


@pytest.mark.parametrize(
    "premium_short, iv_rv",
    [(True, None), (False, 0.8), (True, 0.8)],
    ids=["floor", "iv_rv", "both"],
)
def test_a_trial_lot_that_fails_only_the_premium_tests_passes(monkeypatch, premium_short, iv_rv):
    set_trial(monkeypatch)
    (v,) = gate([short(premium_short=premium_short, iv_rv=iv_rv)])
    assert (v.verdict, v.reasons) == (Verdict.PASS, [])


def test_an_untagged_candidate_is_not_waived(monkeypatch):
    set_trial(monkeypatch)
    (v,) = gate([short(tagged=False)])
    assert v.reasons == ["premium_below_fair_value"]


@pytest.mark.parametrize(
    "update, other",
    [
        ({"next_earnings": today_et() + timedelta(days=3)}, "earnings_blackout"),
        ({"iv_rank": 5.0}, "iv_rank_below_minimum"),
        ({"roc_pct": 0.01}, "roc_below_minimum"),
        ({"delta": -0.60}, "delta_out_of_range"),
    ],
)
def test_any_other_failure_keeps_the_lot_out(monkeypatch, update, other):
    set_trial(monkeypatch)
    (v,) = gate([short(**update)])
    assert v.verdict == Verdict.REJECT
    assert {"premium_below_fair_value", other} <= set(v.reasons)


def test_a_bigger_lot_is_not_a_trial_lot(monkeypatch):
    set_trial(monkeypatch)
    (v,) = gate([short(contracts=2, collateral=30_000.0)])
    assert "premium_below_fair_value" in v.reasons


def test_a_leveraged_etf_is_never_waived(monkeypatch):
    set_trial(monkeypatch)
    cfg = get_config()
    monkeypatch.setattr(
        cfg,
        "risk",
        {**cfg.risk, "leveraged_sizing": {"enabled": True, "leverage": {"TQQQ": 3}}},
    )
    (v,) = gate([short(underlying="TQQQ")])
    assert "premium_below_fair_value" in v.reasons


def test_live_mode_has_no_trial(monkeypatch):
    set_trial(monkeypatch)
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))
    (v,) = gate([short()])
    assert "premium_below_fair_value" in v.reasons


def test_the_trial_waits_for_its_start_date(monkeypatch):
    set_trial(monkeypatch, start_date=(today_et() + timedelta(days=1)).isoformat())
    assert gate([short()])[0].reasons == ["premium_below_fair_value"]
    set_trial(monkeypatch, start_date=today_et().isoformat())
    assert gate([short()])[0].verdict == Verdict.PASS


# --------------------------------------------------------------------------- #
# the limits
# --------------------------------------------------------------------------- #


def test_one_new_lot_a_day_within_a_batch(monkeypatch):
    set_trial(monkeypatch)
    first, second = gate([short("a", score=70.0), short("b", underlying="MSFT", score=60.0)])
    assert first.verdict == Verdict.PASS
    assert second.reasons == ["premium_below_fair_value", "premium_trial_limit"]


@pytest.mark.parametrize("state", [OrderState.QUEUED, OrderState.SUBMITTED, OrderState.FILLED])
def test_todays_lot_uses_up_the_day(monkeypatch, state):
    set_trial(monkeypatch)
    seed_order(state=state, filled=1.0 if state == OrderState.FILLED else 0.0)
    (v,) = gate([short()])
    assert v.reasons == ["premium_below_fair_value", "premium_trial_limit"]


def test_an_order_that_died_unfilled_frees_the_day(monkeypatch):
    set_trial(monkeypatch)
    seed_order(state=OrderState.CANCELLED, filled=0.0)
    assert gate([short()])[0].verdict == Verdict.PASS


def test_a_close_order_and_an_ordinary_put_are_not_trial_lots(monkeypatch):
    set_trial(monkeypatch)
    seed_order("c", close_reason="profit_take", days_ago=0)
    seed_order("n", trial=False)
    assert gate([short()])[0].verdict == Verdict.PASS


def send_ctx() -> SizingContext:
    return SizingContext(
        regimes={"SPY": MarketRegime.NORMAL, "QQQ": MarketRegime.NORMAL},
        tech_linked=[],
        suspended=False,
        leverage={},
        for_send=True,
    )


def test_at_send_time_a_queued_order_does_not_count_against_itself(monkeypatch):
    set_trial(monkeypatch)
    seed_order("t1", state=OrderState.QUEUED, filled=0.0, underlying="AAPL")
    assert gate([short("t1")], sizing=send_ctx())[0].verdict == Verdict.PASS
    # outside the send-time re-gate the same queued order is the day's lot
    assert "premium_trial_limit" in gate([short("t1")])[0].reasons


def test_at_send_time_a_lot_already_sent_today_still_counts(monkeypatch):
    set_trial(monkeypatch)
    seed_order("old", state=OrderState.SUBMITTED, filled=0.0)
    assert "premium_trial_limit" in gate([short("t1")], sizing=send_ctx())[0].reasons


def test_open_trial_lots_are_capped_in_collateral(monkeypatch):
    set_trial(monkeypatch, max_new_per_day=5)
    # $500k account: 15% = $75k. A $65k trial put from last week is still open.
    seed_order(strike=650.0, days_ago=6)
    held = [short_put("MSFT", 650.0)]
    (v,) = gate([short(collateral=15_000.0)], held)
    assert "premium_trial_limit" in v.reasons
    # once it is closed (no position any more) the room is free again
    assert gate([short(collateral=15_000.0)], [])[0].verdict == Verdict.PASS


def test_an_unreadable_trial_record_waives_nothing(monkeypatch):
    set_trial(monkeypatch)
    monkeypatch.setattr("src.engine.risk_engine.trial_book", lambda *a, **k: None)
    assert "premium_below_fair_value" in gate([short()])[0].reasons


def test_an_ordinary_put_on_the_name_goes_before_a_trial_lot(monkeypatch):
    set_trial(monkeypatch)
    trial, ordinary = gate(
        [short("trial", score=90.0), short("ordinary", premium_short=False, tagged=False)]
    )
    assert ordinary.verdict == Verdict.PASS
    assert trial.reasons == ["premium_below_fair_value", "dedupe_pre_gate"]


# --------------------------------------------------------------------------- #
# the sizer builds the lot
# --------------------------------------------------------------------------- #


def screen(
    *,
    iv: float = 20.0,
    hv: float = 60.0,
    iv_rv: float | None = None,
    delta=-0.25,
    positions=None,
    sizing=None,
    bid: float = 0.40,
    ask: float = 0.41,
):
    quote = OptionQuote(
        underlying="AAPL",
        right=OptionRight.PUT,
        strike=50.0,
        expiry=_EXPIRY,
        bid=bid,
        ask=ask,
        delta=delta,
        open_interest=500,
        volume=100,
    )
    return screen_csp_candidates(
        "AAPL",
        [quote],
        _account(net_liq=500_000.0, cash=400_000.0, maintenance_margin=0.0),
        IVStats(symbol="AAPL", iv_rank=50.0, current_iv=iv, hv_30=hv, iv_rv_ratio=iv_rv),
        TechnicalStats(symbol="AAPL", price=55.0),
        FundamentalStats(symbol="AAPL", quality_flag=True),
        positions=positions,
        sizing=sizing,
    )


def test_sizer_with_the_trial_off_rejects_a_thin_premium_as_before():
    result = screen()
    assert result.passed == []
    assert result.rejected[0][1] == ["premium_below_fair_value"]


def test_sizer_builds_one_tagged_contract_for_a_thin_premium(monkeypatch):
    set_trial(monkeypatch)
    (cand,) = screen().passed
    assert (cand.premium_trial, cand.contracts, cand.collateral) == (True, 1, 5_000.0)


def test_sizer_builds_a_trial_lot_when_only_iv_rv_is_short(monkeypatch):
    set_trial(monkeypatch)
    (cand,) = screen(iv=60.0, hv=20.0, iv_rv=0.7).passed
    assert (cand.premium_trial, cand.contracts) == (True, 1)


def test_sizer_leaves_a_rich_premium_alone(monkeypatch):
    set_trial(monkeypatch)
    (cand,) = screen(iv=60.0, hv=20.0, iv_rv=1.5).passed
    assert cand.premium_trial is False
    assert cand.contracts > 1


def test_sizer_keeps_rejecting_a_put_with_another_fault(monkeypatch):
    set_trial(monkeypatch)
    result = screen(delta=-0.70)
    assert result.passed == []
    assert "premium_below_fair_value" in result.rejected[0][1]
    assert result.rejected[0][0].premium_trial is False


def test_sizer_never_builds_a_trial_lot_on_a_leveraged_etf(monkeypatch):
    set_trial(monkeypatch)
    cfg = get_config()
    monkeypatch.setattr(cfg, "universe", {**cfg.universe, "leveraged_etfs": ["AAPL"]})
    assert screen().passed == []


def test_the_cards_say_a_trial_lot_is_one(monkeypatch):
    from src.notify.formatters import _size_line, format_auto_trade_notification

    set_trial(monkeypatch)
    (cand,) = screen().passed
    assert _size_line(cand) == (
        "Size 1 (premium trial: the credit is thin against recent price swings)"
    )
    assert "Premium trial" in format_auto_trade_notification([cand])
    assert "Premium trial" not in format_auto_trade_notification(
        [cand.model_copy(update={"premium_trial": False})]
    )


# --------------------------------------------------------------------------- #
# the branch review's findings (Opus, 2026-12-08)
# --------------------------------------------------------------------------- #


def regime_ctx(regime: MarketRegime, *, tech: list[str] | None = None) -> SizingContext:
    return SizingContext(
        regimes={"SPY": regime, "QQQ": regime},
        tech_linked=tech or [],
        suspended=False,
        leverage={},
    )


def held_book(collateral: float, underlying: str = "BOOK") -> list[PositionSnapshot]:
    """Ten short puts on another name holding *collateral* dollars."""
    return [short_put(underlying, collateral / 1000.0, qty=-10.0)]


def test_a_mistyped_setting_switches_the_trial_off_and_nothing_else(monkeypatch):
    from src.engine import premium_trial

    set_trial(monkeypatch, max_per_day=1)  # the key is max_new_per_day
    ordinary, thin = gate(
        [short("o", premium_short=False, tagged=False), short("t", underlying="MSFT")]
    )
    assert ordinary.verdict == Verdict.PASS
    assert thin.reasons == ["premium_below_fair_value"]
    assert screen().passed == []
    assert "max_per_day" in (premium_trial.config_error() or "")


def test_the_startup_check_says_a_mistyped_trial_block_is_off(monkeypatch):
    import asyncio

    from src.execution.approval import check_sizing_config_at_startup

    sent: list[str] = []

    class _Bot:
        async def send_message(self, *, chat_id: str, text: str) -> None:
            sent.append(text)

    assert asyncio.run(check_sizing_config_at_startup(_Bot(), "chat")) == []
    assert sent == []
    set_trial(monkeypatch, max_per_day=1)
    # not a sizing hold: puts and calls go on as before, only the trial is off
    assert asyncio.run(check_sizing_config_at_startup(_Bot(), "chat")) == []
    assert len(sent) == 1
    assert "premium_trial" in sent[0] and "trial is off" in sent[0]
    assert "on hold" not in sent[0]


def test_a_trial_lot_never_takes_the_regimes_guaranteed_floor(monkeypatch):
    set_trial(monkeypatch)
    sizing = regime_ctx(MarketRegime.CRISIS)
    book = held_book(100_000.0)  # over the crisis budget, well inside the unscaled one
    # an ordinary put there takes the floor lot...
    (ordinary,) = gate([short(premium_short=False, tagged=False)], book, sizing=sizing)
    assert ordinary.verdict == Verdict.PASS
    # ...a trial lot does not
    (trial,) = gate([short()], book, sizing=sizing)
    assert trial.reasons == ["premium_below_fair_value", "regime_budget"]


def test_sizer_builds_no_trial_lot_out_of_the_guaranteed_floor(monkeypatch):
    set_trial(monkeypatch)
    result = screen(sizing=regime_ctx(MarketRegime.CRISIS), positions=held_book(100_000.0))
    assert result.passed == []
    assert result.rejected[0][0].premium_trial is False


def test_a_trial_lot_writes_no_would_have_trimmed_record(monkeypatch):
    from sqlalchemy import func, select

    from src.storage.models import SizingActionRow

    def records() -> int:
        with session_scope() as s:
            return s.execute(select(func.count()).select_from(SizingActionRow)).scalar_one()

    # tech-linked exposure already over the (switched-off) tech cap
    sizing = regime_ctx(MarketRegime.NORMAL, tech=["AAPL", "MSFT"])
    book = held_book(305_000.0, underlying="MSFT")
    set_trial(monkeypatch)
    assert screen(sizing=sizing, positions=book).passed[0].premium_trial is True
    assert records() == 0
    # an ordinary put in the same spot is still recorded
    assert screen(iv=60.0, hv=20.0, sizing=sizing, positions=book).passed
    assert records() == 1


def test_a_stale_working_row_for_an_expired_put_holds_no_room(monkeypatch):
    set_trial(monkeypatch)
    seed_order(
        state=OrderState.PARTIAL,
        strike=900.0,  # $90k: over the 15% cap on its own
        expiry=today_et() - timedelta(days=30),
        days_ago=60,
    )
    assert gate([short()])[0].verdict == Verdict.PASS


# --------------------------------------------------------------------------- #
# R1b (week review, Section B): a trial lot must be a liquid put
# --------------------------------------------------------------------------- #


def _covers(spread_bid: float | None, spread_ask: float | None, monkeypatch) -> bool:
    from src.engine import premium_trial

    set_trial(monkeypatch)
    cand = short().model_copy(update={"quote_bid": spread_bid, "quote_ask": spread_ask})
    return premium_trial.covers(cand, ["premium_below_fair_value"], leverage=1, day=today_et())


def test_a_wide_trial_lot_is_not_covered(monkeypatch):
    assert _covers(0.9685, 1.0315, monkeypatch) is False  # 6.5%
    assert _covers(0.97, 1.03, monkeypatch) is True  # 6.0%: the cap itself is allowed
    assert _covers(None, None, monkeypatch) is False  # unknown spread
    assert _covers(1.0, None, monkeypatch) is False


def test_a_wide_trial_lot_keeps_its_premium_reason_at_the_gate(monkeypatch):
    set_trial(monkeypatch)
    (v,) = gate([short(quote_bid=0.9685, quote_ask=1.0315)])
    assert v.verdict == Verdict.REJECT
    assert v.reasons == ["premium_below_fair_value"]
    (ok,) = gate([short(quote_bid=0.97, quote_ask=1.03)])
    assert ok.verdict == Verdict.PASS


def test_sizer_builds_no_trial_lot_on_a_wide_quote(monkeypatch):
    set_trial(monkeypatch)
    # 0.37 / 0.40 is a 7.8% market: inside the put's 8% cap, over the trial's 6%
    result = screen(bid=0.37, ask=0.40)
    assert result.passed == []
    (cand, reasons) = result.rejected[0]
    assert cand.premium_trial is False
    assert reasons == ["premium_below_fair_value"]
    # and a 7.0% one is just as wide for a trial lot
    result = screen(bid=0.38, ask=0.408)
    assert result.passed == []
    assert result.rejected[0][1] == ["premium_below_fair_value"]
    # the narrow quote still builds the lot
    assert screen().passed[0].premium_trial is True


def test_a_bad_trial_spread_value_switches_only_the_trial_off(monkeypatch):
    from src.engine import premium_trial

    set_trial(monkeypatch, max_spread_pct=-1)
    assert premium_trial.settings() is None
    assert "max_spread_pct" in (premium_trial.config_error() or "")
    ordinary, thin = gate(
        [short("o", premium_short=False, tagged=False), short("t", underlying="MSFT")]
    )
    assert ordinary.verdict == Verdict.PASS
    assert thin.reasons == ["premium_below_fair_value"]
    assert screen().passed == []


def test_a_missing_trial_spread_key_reads_the_shipped_six(monkeypatch):
    from src.common.config import get_premium_trial_cfg

    cfg = get_config()
    block = {k: v for k, v in TRIAL.items() if k != "max_spread_pct"}
    monkeypatch.setattr(cfg, "risk", {**cfg.risk, "premium_trial": block})
    assert get_premium_trial_cfg().max_spread_pct == 6.0


# --------------------------------------------------------------------------- #
# R6 (week review 2026-12-22, Task 9): a trial lot's rank pays for a wide spread
# --------------------------------------------------------------------------- #


def _lot(cid: str, underlying: str, score: float, spread_pct: float) -> TradeCandidate:
    half = 3.0 * spread_pct / 200.0  # a $3 mid: bid/ask half a spread either side
    return short(
        cid,
        underlying=underlying,
        quote_bid=round(3.0 - half, 4),
        quote_ask=round(3.0 + half, 4),
        blended_score=score,
    )


def test_a_cleaner_trial_lot_wins_a_near_tie(monkeypatch):
    set_trial(monkeypatch)
    wide, clean = gate([_lot("wide", "AAPL", 65.8, 5.0), _lot("clean", "MSFT", 65.7, 1.0)])
    # One new trial lot a day: the 1% lot is accepted, the 5% lot (higher score) is not.
    assert clean.verdict == Verdict.PASS
    assert wide.reasons == ["premium_below_fair_value", "premium_trial_limit"]


def test_with_no_penalty_the_score_order_stands(monkeypatch):
    set_trial(monkeypatch, rank_spread_penalty=0.0)
    wide, clean = gate([_lot("wide", "AAPL", 65.8, 5.0), _lot("clean", "MSFT", 65.7, 1.0)])
    assert wide.verdict == Verdict.PASS
    assert clean.reasons == ["premium_below_fair_value", "premium_trial_limit"]


def test_an_absent_penalty_key_reads_the_shipped_one(monkeypatch):
    set_trial(monkeypatch)  # TRIAL has no rank_spread_penalty
    assert get_config().risk["premium_trial"].get("rank_spread_penalty") is None
    from src.common.config import get_premium_trial_cfg

    assert get_premium_trial_cfg().rank_spread_penalty == 1.0


def test_the_first_two_points_of_spread_are_free(monkeypatch):
    set_trial(monkeypatch)
    from src.engine.premium_trial import rank_score

    assert rank_score(_lot("a", "AAPL", 60.0, 2.0), 1.0) == pytest.approx(60.0, abs=0.01)
    assert rank_score(_lot("b", "AAPL", 60.0, 5.0), 1.0) == pytest.approx(57.0, abs=0.01)
    assert rank_score(_lot("c", "AAPL", 60.0, 5.0), 0.0) == pytest.approx(60.0)
    no_quote = short("d", quote_bid=None, quote_ask=None, blended_score=60.0)
    assert rank_score(no_quote, 1.0) == pytest.approx(
        60.0
    )  # an unknown spread is not covered anyway


def test_a_trial_lot_never_ranks_above_an_ordinary_put(monkeypatch):
    set_trial(monkeypatch)
    # Same name: the one lot per name goes to the ordinary put whatever the trial lot's score.
    trial_lot, ordinary = gate(
        [
            _lot("trial", "AAPL", 99.0, 0.5),
            short("ordinary", premium_short=False, tagged=False, blended_score=50.0),
        ]
    )
    assert ordinary.verdict == Verdict.PASS
    assert trial_lot.reasons == ["premium_below_fair_value", "dedupe_pre_gate"]
    # Across names: an ordinary put and a trial lot both pass, in that order, and the trial lot
    # takes only the room that is left.
    ordinary2, trial2 = gate(
        [
            short("o2", underlying="MSFT", premium_short=False, tagged=False, blended_score=50.0),
            _lot("t2", "AAPL", 99.0, 0.5),
        ]
    )
    assert ordinary2.verdict == Verdict.PASS and trial2.verdict == Verdict.PASS


def test_a_mistyped_penalty_switches_only_the_trial_off(monkeypatch):
    set_trial(monkeypatch, rank_spread_penalty=99)  # above the 10 ceiling: the block does not load
    from src.engine import premium_trial as trial

    assert trial.settings() is None
    (verdict,) = gate([_lot("a", "AAPL", 65.8, 5.0)])
    assert "premium_below_fair_value" in verdict.reasons
