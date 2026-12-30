"""Mastermind B2 Task 11: the intraday triggers the trading process records and the pause on an
auto cash-secured put while its amendment is pending (spec §9.1, §12; plan R-C6, R-C8; the
orchestrator's market-wide ruling of 2026-11-30). Prices come from a fake provider."""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from src.common import brief_view, plan_view
from src.common.config import get_config
from src.common.plan_view import PlanCap
from src.common.schemas import (
    AccountSnapshot,
    IndexRegime,
    MarketRegime,
    OptionRight,
    PositionSnapshot,
    RegimeState,
)
from src.mastermind import amend, store, trading_read
from src.notify import approval_service, sender
from src.storage import mastermind_triggers, plan_caps, slow_breaker
from src.storage.models import MastermindTriggerRow, PriceHistoryRow
from src.storage.portfolio_snapshots import save_portfolio_snapshot
from src.storage.regime_state import save_regime_state
from src.storage.system_settings import set_halted
from tests.test_claude_cut import _cc, _csp, _Harness, _review
from tests.test_plan_input import _plan, _records, _rungs

# 2026-12-02 is a Wednesday; 15:00Z is 10:00 ET.
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
DAY = date(2026, 12, 2)
PRIOR = date(2026, 12, 1)


class Provider:
    """A fake intraday provider: one 5-minute bar of ``day`` at the price set per symbol."""

    def __init__(self) -> None:
        self.prices: dict[str, float] = {}
        self.day = DAY
        self.asked: list[str] = []

    def get_intraday(self, symbol: str, *, interval: str, days: int) -> pd.DataFrame:
        assert (interval, days) == ("5m", 1)
        self.asked.append(symbol)
        if symbol not in self.prices:
            return pd.DataFrame()
        index = pd.DatetimeIndex([pd.Timestamp(f"{self.day} 09:55", tz="America/New_York")])
        return pd.DataFrame({"Close": [self.prices[symbol]]}, index=index)


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "enabled", True)


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    fake = Provider()
    monkeypatch.setattr("src.data.factory.get_intraday_price_provider", lambda: fake)
    return fake


@pytest.fixture
def world(db, on, provider):
    """Closes of 100 (SPY, QQQ, NVDA, TQQQ) and 50 (AMD), each with an ATR of 2; NVDA and AMD
    held."""
    with db() as s:
        for symbol, close in (
            ("SPY", 100.0),
            ("QQQ", 100.0),
            ("NVDA", 100.0),
            ("AMD", 50.0),
            ("TQQQ", 100.0),
        ):
            for back in range(20, 0, -1):
                s.add(
                    PriceHistoryRow(
                        symbol=symbol,
                        obs_date=DAY - timedelta(days=back),
                        open=close,
                        high=close + 1,
                        low=close - 1,
                        close=close,
                    )
                )
    save_portfolio_snapshot(
        account=AccountSnapshot(
            account="TEST",
            net_liquidation=100_000,
            total_cash=50_000,
            buying_power=50_000,
            maintenance_margin=0,
            excess_liquidity=50_000,
        ),
        positions=[
            PositionSnapshot(symbol="NVDA", sec_type="STK", position=100, avg_cost=90),
            PositionSnapshot(
                symbol="AMD 261218P45",
                underlying="AMD",
                sec_type="OPT",
                position=-1,
                avg_cost=120,
                right=OptionRight.PUT,
                strike=45,
                expiry=date(2026, 12, 18),
            ),
            PositionSnapshot(symbol="TQQQ", sec_type="STK", position=0, avg_cost=0),
        ],
        source="monitor",
        captured_at=NOW - timedelta(minutes=5),
    )
    return db


def _rows(db) -> list[tuple[str, list[str], date]]:
    with db() as s:
        rows = s.query(MastermindTriggerRow).order_by(MastermindTriggerRow.id).all()
        return [(r.kind, list(r.names), r.day) for r in rows]


def _regime(spy: MarketRegime, qqq: MarketRegime, day: date = DAY) -> None:
    def index(name: str, label: MarketRegime) -> IndexRegime:
        return IndexRegime(
            index=name,  # type: ignore[arg-type]
            base=label,
            base_date=day,
            since=day,
            base_since=day,
            effective=label,
        )

    save_regime_state(RegimeState(as_of=NOW, spy=index("SPY", spy), qqq=index("QQQ", qqq)))


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #


def test_each_kind_is_recorded_once_a_day(db) -> None:
    for kind, names in (
        ("regime", ["QQQ"]),
        ("breaker", []),
        ("index_shock", ["SPY"]),
        ("name_move", ["nvda"]),
    ):
        assert mastermind_triggers.record(kind, names, "x", now=NOW) is not None, kind
        later = NOW + timedelta(hours=3)
        assert mastermind_triggers.record(kind, names, "again", now=later) is None, kind
    assert mastermind_triggers.record("name_move", ["NVDA"], "x", now=NOW) is None
    assert mastermind_triggers.record("name_move", ["AMD"], "x", now=NOW) is not None
    assert mastermind_triggers.record("index_shock", ["QQQ"], "x", now=NOW) is not None
    tomorrow = NOW + timedelta(days=1)
    assert mastermind_triggers.record("breaker", [], "x", now=tomorrow) is not None
    assert [(k, n) for k, n, _ in _rows(db)] == [
        ("regime", ["QQQ"]),
        ("breaker", []),
        ("index_shock", ["SPY"]),
        ("name_move", ["NVDA"]),
        ("name_move", ["AMD"]),
        ("index_shock", ["QQQ"]),
        ("breaker", []),
    ]
    assert _rows(db)[-1][2] == date(2026, 12, 3)


def test_a_trigger_day_is_the_et_session(db) -> None:
    mastermind_triggers.record("breaker", [], "x", now=datetime(2026, 12, 3, 1, 0, tzinfo=UTC))
    assert _rows(db) == [("breaker", [], DAY)]  # 20:00 ET on Wednesday


def test_recent_names_the_symbol_or_any_market_wide_trigger(db) -> None:
    mastermind_triggers.record("name_move", ["NVDA"], "x", now=NOW)
    since = NOW - timedelta(minutes=1)
    assert mastermind_triggers.recent("nvda", since) == NOW
    assert mastermind_triggers.recent("AMD", since) is None
    assert mastermind_triggers.recent("NVDA", NOW + timedelta(seconds=1)) is None
    for kind, names in (("regime", ["QQQ"]), ("breaker", []), ("index_shock", ["SPY"])):
        at = NOW + timedelta(minutes=2 + len(_rows(db)))
        mastermind_triggers.record(kind, names, "x", now=at)
        assert mastermind_triggers.recent("AMD", since) == at, kind


def test_recent_reads_none_when_the_table_cannot_be_read(db, monkeypatch) -> None:
    def boom():
        raise RuntimeError("disk")

    monkeypatch.setattr(mastermind_triggers, "session_scope", boom)
    assert mastermind_triggers.recent("NVDA", NOW) is None


def test_the_market_wide_kinds_agree() -> None:
    assert amend.MARKET_WIDE == mastermind_triggers.MARKET_WIDE


def test_a_trigger_reaches_the_amendment_poll(db) -> None:
    first = mastermind_triggers.record("name_move", ["nvda"], "NVDA +2.1 ATR", now=NOW)
    assert first is not None
    assert trading_read.triggers_after(0) == [
        trading_read.TriggerView(first, NOW, DAY, "name_move", ("NVDA",), "NVDA +2.1 ATR")
    ]
    assert trading_read.triggers_after(first) == []


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #


def test_detect_reads_regime_changes_against_the_mornings_labels(world) -> None:
    n, c, s_ = MarketRegime.NORMAL, MarketRegime.CAUTIOUS, MarketRegime.STRESSED
    _regime(n, n)
    assert mastermind_triggers.detect(NOW) == []  # the day's first call keeps the labels
    _regime(n, s_)
    assert len(mastermind_triggers.detect(NOW + timedelta(minutes=15))) == 1
    assert mastermind_triggers.detect(NOW + timedelta(minutes=30)) == []
    _regime(c, MarketRegime.CRISIS)  # SPY moved, and QQQ again: each to a label new today
    assert len(mastermind_triggers.detect(NOW + timedelta(minutes=45))) == 2
    assert [(k, names) for k, names, _ in _rows(world)] == [
        ("regime", ["QQQ"]),
        ("regime", ["SPY"]),
        ("regime", ["QQQ"]),
    ]
    with world() as s:
        detail = s.query(MastermindTriggerRow).first().detail
    assert "normal" in detail and "stressed" in detail

    tomorrow = NOW + timedelta(days=1)
    assert mastermind_triggers.detect(tomorrow) == []  # a new day's own labels
    _regime(c, n)
    assert len(mastermind_triggers.detect(tomorrow + timedelta(minutes=15))) == 1


def test_a_later_regime_move_the_same_day_is_still_a_trigger(world) -> None:
    """Pre-open review R-5: the open's reclassification (the scan's daily one) used up each
    index's trigger, so a move of both to CRISIS later that day recorded nothing. Each move is
    compared with the labels last seen, and one to a label not yet recorded for the index today
    is a trigger."""
    s_, c, crisis = MarketRegime.STRESSED, MarketRegime.CAUTIOUS, MarketRegime.CRISIS
    at = [NOW + timedelta(minutes=15 * i) for i in range(8)]
    _regime(s_, s_)  # yesterday's record, the day's first call
    assert mastermind_triggers.detect(at[0]) == []
    _regime(c, c)  # the open's reclassification: still a trigger (the brief did not see it)
    opened = mastermind_triggers.detect(at[1])
    assert len(opened) == 2
    _regime(crisis, crisis)
    later = mastermind_triggers.detect(at[2])
    assert len(later) == 2
    assert mastermind_triggers.detect(at[3]) == []  # no change since the last call
    _regime(c, c)  # back to a label already recorded as a move today
    assert mastermind_triggers.detect(at[4]) == []
    _regime(s_, c)  # SPY to the morning's label: no move to it was recorded yet
    assert len(mastermind_triggers.detect(at[5])) == 1

    # the readers see the new rows: the amendment takes up those after the ones it consumed, a
    # market-wide move reaches every planned name, and the pause reads the newest one
    taken = max(opened)
    fresh = trading_read.triggers_after(taken)
    assert [t.names for t in fresh] == [("SPY",), ("QQQ",), ("SPY",)]
    names, causes = amend.affected(fresh, ["AMD"])
    assert names == ["AMD"]
    assert "regime: SPY regime cautious to crisis" in causes["AMD"]
    assert "regime: SPY regime cautious to stressed" in causes["AMD"]
    assert mastermind_triggers.recent("AMD", at[2]) == at[5]


def test_no_stored_regime_records_nothing_and_keeps_no_labels(world) -> None:
    assert mastermind_triggers.detect(NOW) == []
    _regime(MarketRegime.STRESSED, MarketRegime.STRESSED)
    assert mastermind_triggers.detect(NOW) == []  # the first labels seen today


def test_an_index_down_two_percent_is_a_shock(world, provider) -> None:
    provider.prices = {"SPY": 98.0, "QQQ": 98.01}
    assert len(mastermind_triggers.detect(NOW)) == 1
    provider.prices = {"SPY": 103.0, "QQQ": 97.0}
    assert len(mastermind_triggers.detect(NOW)) == 1
    assert [(k, names) for k, names, _ in _rows(world)] == [
        ("index_shock", ["SPY"]),
        ("index_shock", ["QQQ"]),
    ]


def test_a_held_name_two_atr_from_its_close_is_a_name_move(world, provider) -> None:
    provider.prices = {"NVDA": 104.0, "AMD": 53.9, "TQQQ": 130.0}
    assert len(mastermind_triggers.detect(NOW)) == 1  # AMD 1.95 ATR; TQQQ is not held (0 shares)
    assert "TQQQ" not in provider.asked
    provider.prices = {"AMD": 46.0}
    assert len(mastermind_triggers.detect(NOW)) == 1  # down counts too
    assert [(k, names) for k, names, _ in _rows(world)] == [
        ("name_move", ["NVDA"]),
        ("name_move", ["AMD"]),
    ]
    with world() as s:
        assert "ATR" in s.query(MastermindTriggerRow).first().detail


def test_no_intraday_price_records_nothing(world, provider) -> None:
    assert mastermind_triggers.detect(NOW) == []
    provider.prices = {"SPY": 90.0, "NVDA": 120.0}
    provider.day = PRIOR  # yesterday's last bar is no price for today
    assert mastermind_triggers.detect(NOW) == []
    assert _rows(world) == []


def test_a_breaker_halt_or_the_slow_breaker_is_a_trigger(world) -> None:
    set_halted(True, "paused for lunch", source="operator")
    assert mastermind_triggers.detect(NOW) == []
    set_halted(True, "Daily mark-to-market loss", source="breaker")
    assert len(mastermind_triggers.detect(NOW)) == 1
    assert mastermind_triggers.detect(NOW) == []
    set_halted(False)
    slow_breaker.trip(drawdown_pct=11.0, threshold_pct=10.0, nlv=89_000, high=100_000)
    assert len(mastermind_triggers.detect(NOW + timedelta(days=1))) == 1
    assert [(k, names) for k, names, _ in _rows(world)] == [("breaker", []), ("breaker", [])]
    with world() as s:
        rows = s.query(MastermindTriggerRow).order_by(MastermindTriggerRow.id).all()
        assert "Daily mark-to-market loss" in rows[0].detail and "slow" in rows[1].detail


def test_detect_does_nothing_while_disabled(world, provider, monkeypatch) -> None:
    """The shipped config's ``mastermind.enabled: false``: nothing else changes."""
    monkeypatch.setattr(get_config().mastermind, "enabled", False)
    set_halted(True, "Daily loss", source="breaker")
    provider.prices = {"SPY": 90.0}
    assert mastermind_triggers.detect(NOW) == []
    assert provider.asked == [] and _rows(world) == []


def test_the_loop_step_never_raises(world, provider, monkeypatch) -> None:
    def boom(*args, **kw):
        raise RuntimeError("down")

    monkeypatch.setattr(provider, "get_intraday", boom)
    monkeypatch.setattr(mastermind_triggers, "load_regime_state", boom)
    set_halted(True, "Daily loss", source="breaker")
    assert len(mastermind_triggers.detect(NOW)) == 1  # one kind failing leaves the others
    monkeypatch.setattr(mastermind_triggers, "record", boom)
    assert mastermind_triggers.detect(NOW) == []
    monkeypatch.setattr(mastermind_triggers, "get_config", boom)
    assert mastermind_triggers.detect(NOW) == []


def test_the_intraday_loop_detects_after_the_bridge_hedge_and_before_the_scan() -> None:
    src = inspect.getsource(approval_service._intraday_scan_loop)
    hedge = src.index("run_hedge_cycle(")
    # Wrapped in the cycle's step ceiling (audit 2026-12-15 Task 15): alert only, never cancelled.
    step = src.index("asyncio.to_thread(detect, datetime.now(UTC))")
    assert hedge < step < src.index("run_les_cycle(") < src.index("# 2. Fresh scan")
    block = src[step - 300 : step + 400]
    assert '"Mastermind triggers"' in block and "cancellable=False" in block
    assert "from src.storage.mastermind_triggers import detect" in block
    assert 'logger.exception("Intraday loop: Mastermind triggers failed")' in block


# --------------------------------------------------------------------------- #
# The pause (R-C8)
# --------------------------------------------------------------------------- #


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    monkeypatch.setattr(plan_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


@pytest.fixture()
def h(db, monkeypatch) -> _Harness:
    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    return _Harness(db, monkeypatch)


def _trigger(minutes_ago: float, *names: str, kind: str = "name_move") -> None:
    at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    assert mastermind_triggers.record(kind, list(names), "x", now=at) is not None


def _amendment(*names: str, ago_minutes: float = 0, trigger_ago: float = 5) -> None:
    """An amendment row for the trigger recorded *trigger_ago* minutes ago: its ``day`` is that
    trigger's ET day (what ``plan_view.amended_since`` matches), not the wall clock's, so the
    tests do not depend on the time of day they run at."""
    now = datetime.now(UTC)
    at = now.replace(tzinfo=None) - timedelta(minutes=ago_minutes)
    day = (now - timedelta(minutes=trigger_ago)).astimezone(ZoneInfo("America/New_York")).date()
    with store.mastermind_session() as s:
        s.add(store.MmBriefRow(run_id=1, kind="amend", day=day, created_at=at, names=list(names)))


def _sent(h: _Harness) -> list[str]:
    return [o.candidate_id for o in h.orders()]


def _paused(h: _Harness) -> list[str]:
    return [r.candidate_id for r in _records(h) if r.why == "paused"]


def _planned(monkeypatch, *names: str, stance: str = "hold", cap: int | None = 20) -> None:
    _plan(monkeypatch, {n: PlanCap(stance, cap, 12) for n in (names or ("TQQQ",))})


def test_amended_since_matches_the_amendment_to_the_triggers_own_et_day(mm) -> None:
    """Review fix F5, deterministic: a trigger at 23:58 ET on D-1 and an amendment at 00:03 ET.
    The amendment answers it only when it is dated with the trigger's day; dated with the day the
    wall clock reads at 00:03 (what the old helper wrote) it is not seen, which is the failure the
    old test had between 00:00 and 00:05 ET."""
    et = ZoneInfo("America/New_York")
    trigger_at = datetime(2026, 12, 1, 23, 58, tzinfo=et)
    written = datetime(2026, 12, 2, 0, 3, tzinfo=et).astimezone(UTC).replace(tzinfo=None)
    for day, seen in ((PRIOR, True), (DAY, False)):
        with store.mastermind_session() as s:
            s.add(
                store.MmBriefRow(
                    run_id=1, kind="amend", day=day, created_at=written, names=["TQQQ"]
                )
            )
        assert plan_view.amended_since("TQQQ", trigger_at) is seen
        with store.mastermind_session() as s:
            s.query(store.MmBriefRow).delete()


async def test_the_pause_exists_only_while_the_plan_input_applies(h, mm, monkeypatch) -> None:
    _trigger(5, "TQQQ")
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=False)  # record-only: a trigger changes nothing
    assert await h.queue([_csp("c0", contracts=10, strike=55.0)], []) is True
    assert _sent(h) == ["c0"] and _paused(h) == []

    _rungs(monkeypatch, plan=True)
    assert await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)]) is False
    assert _sent(h) == ["c0"] and _paused(h) == ["c1"]
    (rec,) = [r for r in _records(h) if r.candidate_id == "c1"]
    assert (rec.phase, rec.deterministic, rec.with_plan, rec.review_cut) == ("queue", 10, 10, 10)
    assert (rec.plan_attr, rec.review_attr, rec.applied) == (0, 0, False)
    assert (rec.plan_state, rec.plan_stance, rec.brief_id) == ("plan", "hold", 12)
    assert (rec.plan_room, rec.review_backend) == (None, None)
    assert h.actions() == []  # a paused lot is no sizing action

    _amendment("NVDA")  # another name's
    _amendment("TQQQ", ago_minutes=10)  # written before the trigger
    await h.queue([_csp("c1", contracts=10)], [])
    assert _sent(h) == ["c0"]
    _amendment("TQQQ")
    await h.queue([_csp("c1", contracts=10)], [])
    assert _sent(h) == ["c0", "c1"]
    (rec,) = [r for r in _records(h) if r.candidate_id == "c1"]
    assert rec.why != "paused"  # the day's queue row now says what was queued


async def test_the_pause_lasts_at_most_twenty_minutes(h, monkeypatch) -> None:
    _planned(monkeypatch, "TQQQ", "SOXL")
    _rungs(monkeypatch, plan=True)
    _trigger(21, "TQQQ")
    _trigger(19, "SOXL")
    await h.queue([_csp("c1"), _csp("c2", underlying="SOXL")], [])
    assert _sent(h) == ["c1"] and _paused(h) == ["c2"]


async def test_the_pause_length_is_the_configs(h, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "pause_minutes", 0)
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=True)
    _trigger(1, "TQQQ")
    await h.queue([_csp("c1")], [])
    assert _sent(h) == ["c1"]


@pytest.mark.parametrize("kind", ["regime", "breaker", "index_shock"])
async def test_a_market_wide_trigger_pauses_a_name_it_does_not_name(
    h, monkeypatch, kind: str
) -> None:
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=True)
    _trigger(1, *(() if kind == "breaker" else ("SPY",)), kind=kind)
    await h.queue([_csp("c1")], [])
    assert _sent(h) == [] and _paused(h) == ["c1"]


async def test_an_add_item_pauses_too(h, monkeypatch) -> None:
    """The plan input applies to the lot (its order would freeze ``apply``), whatever the item
    caps, so an amendment may still lower it."""
    _planned(monkeypatch, stance="add", cap=None)
    _rungs(monkeypatch, plan=True)
    _trigger(1, "TQQQ")
    await h.queue([_csp("c1")], [])
    assert _sent(h) == [] and _paused(h) == ["c1"]


def _unreadable_config() -> None:
    raise ValueError("claude_cut: bad")


@pytest.mark.parametrize(
    "case",
    ["live", "paper_off", "breaker", "cut_r0", "unreadable_config", "unreadable_day"],
)
async def test_nothing_pauses_while_the_input_is_record_only(h, monkeypatch, case: str) -> None:
    """R-C8 with Section B's apply condition: both rungs, the cut config and day record readable
    and ``cut_applies`` allowing the lot."""
    _planned(monkeypatch)
    _rungs(monkeypatch, cut=case != "cut_r0", plan=True)
    if case == "paper_off":
        monkeypatch.setitem(get_config().risk, "claude_cut", {"apply_in_paper": False})
    if case == "breaker":
        h.seed_zero_cuts(4)
    if case == "unreadable_config":
        monkeypatch.setattr(sender, "get_claude_cut_cfg", _unreadable_config)
    if case == "unreadable_day":
        monkeypatch.setattr(sender, "_load_cut_day", lambda: None)
    _trigger(1, "TQQQ")
    await h.queue([_csp("c1")], [], is_live=case == "live")
    assert _sent(h) == ["c1"] and _paused(h) == []


async def test_live_switched_on_pauses(h, monkeypatch) -> None:
    monkeypatch.setitem(get_config().risk, "claude_cut", {"apply_live": True})
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=True)
    _trigger(1, "TQQQ")
    await h.queue([_csp("c1")], [], is_live=True)
    assert _paused(h) == ["c1"]


async def test_only_an_opening_csp_on_a_planned_name_is_paused(h, monkeypatch) -> None:
    _planned(monkeypatch, "TQQQ", "AAPL")
    _rungs(monkeypatch, plan=True)
    _trigger(1, kind="breaker")
    call = _cc("cc1").model_copy(update={"underlying": "TQQQ"})
    roll = _csp("r1", strike=55.0, roll=True)
    unplanned = _csp("u1", underlying="SOXL")
    await h.queue([call, roll, unplanned, _csp("c1")], [])
    assert sorted(_sent(h)) == ["cc1", "r1", "u1"] and _paused(h) == ["c1"]


async def test_a_pause_record_that_fails_loses_nothing_else(h, monkeypatch) -> None:
    real = plan_caps.record

    def record(rec, session):
        if rec.why == "paused":
            raise RuntimeError("disk")
        real(rec, session)

    monkeypatch.setattr(sender.plan_caps, "record", record)
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=True)
    _trigger(1, "TQQQ")
    await h.queue([_csp("c1"), _csp("c2", underlying="SOXL")], [])
    assert _sent(h) == ["c2"]  # the paused lot waits; the rest of the batch is queued


async def test_a_spent_amendment_budget_ends_the_pause(h, mm, monkeypatch) -> None:
    """Nothing can answer the trigger once the day's intraday amendments are used: the lot waited
    out ``pause_minutes`` (or the next full scan) for an amendment that could not come."""
    monkeypatch.setattr(get_config().mastermind, "intraday_amendments_per_day", 1)
    _planned(monkeypatch)
    _rungs(monkeypatch, plan=True)
    _trigger(5, "TQQQ")
    day = (datetime.now(UTC) - timedelta(minutes=5)).astimezone(ZoneInfo("America/New_York")).date()
    assert plan_view.amend_budget_spent(day) is False
    await h.queue([_csp("c1", contracts=10)], [])
    assert _sent(h) == [] and _paused(h) == ["c1"]
    with store.mastermind_session() as s:  # another name's amendment spends the day's only one
        s.add(
            store.MmBriefRow(
                run_id=1,
                kind="amend",
                day=day,
                created_at=datetime.now(UTC).replace(tzinfo=None),
                names=["NVDA"],
                trigger_ids=[99],
            )
        )
    assert plan_view.amend_budget_spent(day) is True
    await h.queue([_csp("c1", contracts=10)], [])
    assert _sent(h) == ["c1"]


def test_the_trading_side_budget_agrees_with_the_launchers(mm, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "amendments_per_day", 2)
    monkeypatch.setattr(get_config().mastermind, "intraday_amendments_per_day", 2)
    for _ in range(3):
        assert plan_view.amend_budget_spent(DAY) is brief_view.amend_budget_spent(DAY)
        with store.mastermind_session() as s:
            s.add(store.MmBriefRow(run_id=1, kind="amend", day=DAY, names=["NVDA"]))
    assert plan_view.amend_budget_spent(DAY) is True


def test_a_slow_price_feed_cannot_hold_the_intraday_cycle(world, monkeypatch, caplog) -> None:
    """Every held name is one blocking download inside the cycle: past the budget the rest wait for
    the next cycle instead of delaying the scan."""
    clock = [0.0]
    asked: list[str] = []

    class Slow(Provider):
        def get_intraday(self, symbol, *, interval="1m", days=1):
            asked.append(symbol)
            clock[0] += mastermind_triggers.PRICE_BUDGET_SECONDS
            return super().get_intraday(symbol, interval=interval, days=days)

    monkeypatch.setattr("src.data.factory.get_intraday_price_provider", Slow)
    monkeypatch.setattr(mastermind_triggers.time, "monotonic", lambda: clock[0])
    mastermind_triggers.detect(NOW)
    assert asked == ["SPY"]
    assert "price budget" in caplog.text
