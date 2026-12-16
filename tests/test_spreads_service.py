from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest

import src.spreads.service as _service_mod
from src.common.config import get_config
from src.common.schemas import ChainOption, ChainSnapshot, SessionSnapshot
from src.spreads.executor import SpreadExecutor
from src.spreads.service import SpreadsService

TODAY = date(2026, 10, 7)
T0931 = datetime(2026, 10, 7, 13, 31, tzinfo=UTC)
T0936 = datetime(2026, 10, 7, 13, 36, tzinfo=UTC)
T0941 = datetime(2026, 10, 7, 13, 41, tzinfo=UTC)
T0945 = datetime(2026, 10, 7, 13, 45, tzinfo=UTC)
T0947 = datetime(2026, 10, 7, 13, 47, tzinfo=UTC)
T0950 = datetime(2026, 10, 7, 13, 50, tzinfo=UTC)
T1001 = datetime(2026, 10, 7, 14, 1, tzinfo=UTC)
T1005 = datetime(2026, 10, 7, 14, 5, tzinfo=UTC)
T1100 = datetime(2026, 10, 7, 15, 0, tzinfo=UTC)
T1610 = datetime(2026, 10, 7, 20, 10, tzinfo=UTC)
SATURDAY = datetime(2026, 10, 10, 14, 5, tzinfo=UTC)

_BASE = get_config().spreads
# The mechanics tests pin the original rule (map 09:45, entries from 10:00, every check, both
# sides) and one contract (max_contracts 1), so they test the loop, not the trigger or the
# sizing. MOVE below exercises the amendment's rules; the sizing test lifts the contract cap.
CFG = _BASE.model_copy(
    update={
        "enabled": True,
        "mode": "shadow",
        "schedule": _BASE.schedule.model_copy(
            update={
                "map_time": "09:45",
                "entry_start": "10:00",
                "entry_end": "13:30",
                "entry_check_minutes": 5,
                "map_refresh_minutes": 60,
                "force_close": "15:45",
            }
        ),
        "entry": _BASE.entry.model_copy(update={"trigger": "always"}),
        "selection": _BASE.selection.model_copy(
            update={
                "sides": ["put", "call"],
                "width": 5.0,
                "min_credit_pct_of_width": 0.10,
                "short_delta_max": 0.15,
                "max_leg_spread_pct": 0.30,
                "em_multiple": 1.0,
                "em_straddle_factor": 1.0,
                "wall_buffer_pct": 0.001,
            }
        ),
        "risk": _BASE.risk.model_copy(
            update={
                "max_trades_per_day": 2,
                "max_open_spreads": 2,
                "max_contracts": 1,
                "starting_capital_usd": 100_000.0,
                "max_loss_pct_of_capital": 0.10,
                "max_total_risk_pct_of_capital": 0.10,
                "max_daily_loss_pct_of_capital": 0.10,
                "min_excess_liquidity_usd": 10_000.0,
                "max_quote_age_seconds": 20.0,
                "one_side_per_day": True,
                "events": [],
                "ex_dividend_dates": [],
            }
        ),
        "exits": _BASE.exits.model_copy(
            update={"profit_take_pct": 50.0, "stop_debit_multiple": 2.0, "max_hold_minutes": 150}
        ),
        "gex": _BASE.gex.model_copy(
            update={"negative_gamma_action": "skip", "flip_buffer_pct": 0.002}
        ),
    }
)
# One entry per day: the 11:00 entry check would otherwise open a second, identical spread.
ONE_A_DAY = CFG.model_copy(update={"risk": CFG.risk.model_copy(update={"max_trades_per_day": 1})})
# The amendment's rules: opening map and window, the move trigger, negative gamma traded.
MOVE = ONE_A_DAY.model_copy(
    update={
        "schedule": CFG.schedule.model_copy(update={"map_time": "09:31", "entry_start": "09:35"}),
        "entry": _BASE.entry.model_copy(
            update={
                "trigger": "move",
                "min_move_em": 0.5,
                "max_move_em": 1.5,
                "stall_minutes": 10,
                "max_tape_age_seconds": 120.0,
                "gap_day_pct": 0.003,
            }
        ),
        "gex": CFG.gex.model_copy(update={"negative_gamma_action": "allow"}),
    }
)


def o(strike, right, bid=None, ask=None, *, oi=None, iv=None, delta=None):
    return ChainOption(
        strike=strike,
        right=right,
        expiry=TODAY,
        bid=bid,
        ask=ask,
        open_interest=oi,
        iv=iv,
        delta=delta,
        con_id=int(strike * 10) + (1 if right == "C" else 0),
    )


class FakeBroker:
    """SPX OI makes a positive-gamma day (swap ``spx_oi`` for a negative one); SPY has one
    qualifying put spread (679/674) and an ATM straddle of 5.8; ``session`` is the SPY tape."""

    def __init__(self, clock: list[datetime]) -> None:
        self.clock = clock
        self.calls: list[str] = []
        self.legs: dict[int, float] = {}
        self.fail_requote = False
        self.nlv: float | None = 650_000.0
        self.spx_down = False  # True: the SPX chain can't be built (no index price)
        self.spx_oi = {"P": 1_000, "C": 40_000}
        self.xsp_atm = {"C": (2.9, 3.1), "P": (2.7, 2.9)}
        self.session: dict[str, float | None] = {
            "last": 690.0,
            "open": 690.0,
            "high": 690.0,
            "low": 690.0,
            "prior_close": 690.0,
        }
        self.leg_quotes = {
            (679.0, "P"): o(679, "P", 0.80, 0.86, delta=-0.12),
            (674.0, "P"): o(674, "P", 0.20, 0.24),
        }

    async def fetch_chain(
        self, *, symbol, trading_class, exchange, expiries, band_pct, spot_hint=None, sec_type="IND"
    ):
        self.calls.append(symbol)
        if symbol == "SPX":
            assert sec_type == "IND"
            if self.spx_down:
                return None
            return ChainSnapshot(
                symbol="SPX",
                spot=6900.0,
                as_of=self.clock[0],
                options=[
                    o(6800, "P", oi=self.spx_oi["P"], iv=0.40),
                    o(6950, "C", oi=self.spx_oi["C"], iv=0.40),
                ],
            )
        assert (symbol, sec_type) == ("SPY", "STK")
        return ChainSnapshot(
            symbol="SPY",
            spot=690.0,
            as_of=self.clock[0],
            options=[
                o(690, "C", *self.xsp_atm["C"]),
                o(690, "P", *self.xsp_atm["P"]),
                o(679, "P", 0.80, 0.86, delta=-0.12),
                o(674, "P", 0.20, 0.24),
            ],
        )

    async def session_quote(self):
        return SessionSnapshot(as_of=self.clock[0], **self.session)

    async def requote(self, legs):
        if self.fail_requote:
            raise ConnectionError("socket dropped")
        return [
            self.leg_quotes.get((float(x.strike), x.right), x).model_copy(
                update={"con_id": x.con_id}
            )
            for x in legs
        ]

    async def spot(self):
        return 690.0

    async def excess_liquidity(self):
        return 400_000.0  # above the 40%-of-NLV floor

    async def net_liquidation(self):
        return self.nlv

    def broker_legs(self):
        return self.legs


class FakeNotifier:
    """Records posts (``sent``) and in-place edits (``edits``); ``messages`` is what each
    message id shows now. ``seen`` = everything ever shown, posts and edits alike."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.edits: list[str] = []
        self.messages: dict[int, str] = {}

    async def send(self, text: str) -> int:
        self.sent.append(text)
        mid = len(self.messages) + 1
        self.messages[mid] = text
        return mid

    async def edit(self, message_id: int, text: str) -> bool:
        self.edits.append(text)
        self.messages[message_id] = text
        return True

    @property
    def seen(self) -> list[str]:
        return [*self.sent, *self.edits]


REAL_ACCOUNT_STATE = SpreadsService._account_state  # the service's own system_settings reader
REAL_PAPER_SWITCH = _service_mod._paper_switch_on  # the spreads_paper switch, read for real


@pytest.fixture()
def spreads_db(tmp_path, monkeypatch):
    import src.spreads.store as st

    # Every service test that is not about the account's own stops runs with them clear, so it
    # never reads the checkout's trading DB (risk-envelope Task 3). The account-stop tests put
    # the real reader back on an isolated trading DB.
    monkeypatch.setattr(SpreadsService, "_account_state", lambda self: (False, False))
    # Likewise the spreads_paper switch (Task 7) reads "on" here, so a paper-configured test
    # trades paper as it always did; the switch's own tests put the real reader back.
    monkeypatch.setattr(_service_mod, "_paper_switch_on", lambda: True)
    monkeypatch.setattr(st, "_engine", None)
    monkeypatch.setattr(st, "_SessionLocal", None)
    monkeypatch.setattr(st, "_resolve_url", lambda: f"sqlite:///{tmp_path / 'spreads.db'}")
    st.init_spreads_db()
    return st


def make(tmp_path, clock, cfg=CFG, broker=None):
    from src.spreads.service import SpreadsService

    broker = broker or FakeBroker(clock)
    notifier = FakeNotifier()
    ex = SpreadExecutor(None, broker, cfg, now=lambda: clock[0])
    svc = SpreadsService(
        broker, ex, notifier, cfg, halt_path=tmp_path / "halt", now=lambda: clock[0]
    )
    return svc, broker, notifier


async def test_a_full_shadow_day_maps_enters_and_takes_profit(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.start()
    await svc.tick()  # 09:45 — map only
    assert svc.levels is not None and svc.levels.regime == "positive"
    assert spreads_db.open_positions("shadow") == []
    clock[0] = T1005
    await svc.tick()  # 10:05 — entry
    (pos,) = spreads_db.open_positions("shadow")
    assert (pos.short_strike, pos.long_strike, pos.entry_credit) == (
        679.0,
        674.0,
        pytest.approx(0.57),
    )
    broker.leg_quotes = {
        (679.0, "P"): o(679, "P", 0.30, 0.34),
        (674.0, "P"): o(674, "P", 0.03, 0.05),
    }
    clock[0] = T1100
    await svc.tick()  # 11:00 — profit take (mid 0.28 ≤ 0.285)
    assert spreads_db.open_positions("shadow") == []
    ((_, reason, pnl),) = spreads_db.closed_results("shadow")
    assert reason == "profit_take" and pnl == pytest.approx((0.57 - 0.32) * 100 - 1.30 - 1.30)
    (t,) = spreads_db.trade_log("shadow")  # every trade is logged with its tags
    assert (t.trigger, t.regime, t.exit_reason) == ("always", "positive", "profit_take")
    assert t.hold_minutes == pytest.approx(55.0) and t.mae_usd == pytest.approx(0.0)
    assert svc.capital() == pytest.approx(100_000.0 + pnl)  # the book's capital grows with it
    clock[0] = T1610
    await svc.tick()  # EOD summary once
    await svc.tick()
    assert sum("📊" in m for m in notifier.sent) == 1  # one EOD summary


# Review C1 — the typical winner: the far-OTM long has no bid (ib_async NaN → None).
async def test_a_winner_whose_long_nobody_bids_takes_profit(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, _ = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    broker.leg_quotes = {
        (679.0, "P"): o(679, "P", 0.03, 0.05),
        (674.0, "P"): o(674, "P", None, 0.01),
    }
    clock[0] = T1100
    await svc.tick()
    ((_, reason, pnl),) = spreads_db.closed_results("shadow")
    assert reason == "profit_take" and pnl > 0


async def test_entries_are_sized_to_half_a_percent_of_the_accounts_nlv(
    tmp_path, spreads_db
) -> None:
    roomy = ONE_A_DAY.model_copy(
        update={"risk": ONE_A_DAY.risk.model_copy(update={"max_contracts": 100})}
    )
    clock = [T0945]
    svc, _, _ = make(tmp_path, clock, roomy)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    (pos,) = spreads_db.open_positions("shadow")
    assert pos.contracts == 7  # ⌊0.5% × $650,000 ÷ ((5 − 0.61) × 100)⌋


async def test_a_spread_still_open_after_the_time_stop_raises_the_assignment_alert(
    tmp_path, spreads_db
) -> None:
    from src.spreads.executor import FillResult

    clock = [T0945]
    svc, _, notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1

    class NoFill:
        async def close(self, pos, short_q, long_q, *, urgent):
            return FillResult(0, None, 0.0, reason="not_filled", order_ref="CS:x")

    svc.executor = NoFill()
    clock[0] = datetime(2026, 10, 7, 19, 46, tzinfo=UTC)  # 15:46 ET, past the time stop
    await svc.tick()
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1
    assert sum("risk assignment" in m for m in notifier.sent) == 1


async def _flush(svc, broker, clock) -> None:
    """09:31 map; the index flushes from a 693.5 prior close to a 689.8 low at 09:36, then holds."""
    broker.session.update(last=692.0, open=692.0, high=692.2, low=691.9, prior_close=693.5)
    clock[0] = T0931
    await svc.tick()
    broker.session.update(last=689.8, low=689.8)
    clock[0] = T0936
    await svc.tick()
    broker.session.update(last=690.4)
    clock[0] = T0941
    await svc.tick()


async def test_the_move_trigger_waits_for_a_stalled_flush_then_sells_puts(
    tmp_path, spreads_db
) -> None:
    clock = [T0931]
    svc, broker, notifier = make(tmp_path, clock, MOVE)
    await svc.start()
    await _flush(svc, broker, clock)
    assert svc.tape is not None and svc.tape.day_em == pytest.approx(5.8)
    assert spreads_db.open_positions("shadow") == []
    assert broker.calls.count("SPY") == 1  # only the 09:31 map: no chain fetch until armed
    broker.session.update(last=690.0)
    clock[0] = T0947
    await svc.tick()  # the 09:36 low has held for 11 minutes
    (pos,) = spreads_db.open_positions("shadow")
    assert (pos.side, pos.short_strike, pos.long_strike) == ("put", 679.0, 674.0)
    (t,) = spreads_db.trade_log("shadow")
    assert (t.trigger, t.regime, t.gap_day, t.minutes_after_open) == ("move", "positive", False, 17)
    assert t.move_em == pytest.approx((693.5 - 690.0) / 5.8)
    assert t.gap_pct == pytest.approx(692.0 / 693.5 - 1)
    assert any("after a 0.60× expected-move drop" in m for m in notifier.sent)


async def test_negative_gamma_is_traded_and_tagged(tmp_path, spreads_db) -> None:
    clock = [T0931]
    svc, broker, notifier = make(tmp_path, clock, MOVE)
    broker.spx_oi = {"P": 40_000, "C": 1_000}  # put-heavy: dealers are short gamma at 6900
    await svc.start()
    await _flush(svc, broker, clock)
    assert svc.levels is not None and svc.levels.regime == "negative"
    broker.session.update(last=690.0)
    clock[0] = T0947
    await svc.tick()
    (t,) = spreads_db.trade_log("shadow")
    assert (t.regime, t.side) == ("negative", "put")
    assert any("NEGATIVE GAMMA" in m for m in notifier.sent)


# Review Focus 6 — a restart mid-move waits a full stall window and keeps the day's first yardstick.
async def test_a_restart_mid_flush_cannot_hurry_an_entry(tmp_path, spreads_db) -> None:
    clock = [T0931]
    svc, broker, _ = make(tmp_path, clock, MOVE)
    await svc.start()
    await _flush(svc, broker, clock)  # the 09:31 map stores the day's expected move, 5.8
    broker.xsp_atm = {"C": (1.9, 2.1), "P": (1.7, 1.9)}  # a later, smaller straddle (3.8)
    broker.session.update(last=690.0)
    clock[0] = T0950
    fresh, _, _ = make(tmp_path, clock, MOVE, broker=broker)  # the restarted process
    await fresh.start()
    await fresh.tick()  # rebuilds the map; the 689.8 low printed before this process existed
    assert fresh.tape is not None and fresh.tape.day_em == pytest.approx(5.8)
    assert spreads_db.open_positions("shadow") == []
    broker.session.update(last=690.2)
    clock[0] = T1001
    await fresh.tick()  # 11 minutes after its first observation
    assert len(spreads_db.open_positions("shadow")) == 1


# Review Focus 4 — a restart counts today's trades from the DB, not memory.
async def test_restart_never_exceeds_max_trades_per_day(tmp_path, spreads_db) -> None:
    one_a_day = ONE_A_DAY
    clock = [T0945]
    svc, _, _ = make(tmp_path, clock, one_a_day)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1
    clock[0] = datetime(2026, 10, 7, 14, 20, tzinfo=UTC)
    fresh, _, _ = make(tmp_path, clock, one_a_day)  # the restarted process
    await fresh.start()
    await fresh.tick()  # rebuilds the map, then tries to enter
    assert len(spreads_db.open_positions("shadow")) == 1
    with spreads_db.spreads_session() as s:
        last = (
            s.query(spreads_db.SpreadCandidateRow)
            .order_by(spreads_db.SpreadCandidateRow.id.desc())
            .first()
        )
        assert "max_trades_per_day" in last.reasons


async def test_halt_file_blocks_entries_but_not_exits(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock)
    await svc.tick()
    (tmp_path / "halt").write_text("")
    clock[0] = T1005
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    assert broker.calls.count("SPY") == 1  # only the 09:45 map fetched SPY
    assert any("halt" in m for m in notifier.sent)


# Review Focus 1 — a broker/DB mismatch after a reconnect blocks entries until consistent.
async def test_reconcile_mismatch_blocks_entries_until_consistent(tmp_path, spreads_db) -> None:
    from src.common.schemas import SpreadCandidate

    paper = CFG.model_copy(update={"mode": "paper"})
    spreads_db.open_position(
        SpreadCandidate(
            spread_id="old",
            side="put",
            expiry=TODAY,
            short_strike=679,
            long_strike=674,
            width=5,
            short_con_id=6790,
            long_con_id=6740,
            credit_mid=0.6,
            credit_natural=0.55,
            spot=690,
            quote_time=T0945,
        ),
        mode="paper",
        contracts=1,
        credit=0.6,
        commission=1.3,
        now=T0945,
        perm_id=1,
    )
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock, paper)
    await svc.start()
    assert svc.entries_blocked and "6790" in svc.entries_blocked
    svc.on_disconnect()
    assert svc.entries_blocked == "disconnected"
    broker.legs = {6790: -1.0, 6740: 1.0}
    await svc.start()
    assert svc.entries_blocked is None


async def test_a_failing_phase_never_kills_the_tick(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    broker.fail_requote = True
    clock[0] = T1100
    await svc.tick()  # manage raises inside; the tick must survive and alert once
    await svc.tick()
    assert sum("manage" in m for m in notifier.sent) == 1
    assert len(spreads_db.open_positions("shadow")) == 1


async def test_nothing_happens_on_a_weekend(tmp_path, spreads_db) -> None:
    clock = [SATURDAY]
    svc, broker, _ = make(tmp_path, clock)
    await svc.tick()
    assert broker.calls == []


# 2026-10-21 — ib_async re-requests the account summary on every Error 1102. IBKR allows one at
# a time and the wheel's scan connection holds it, so each flap logged an Error 322 here (156
# lines in spreads.log). The spreads read ``accountValues`` and never the summary.
async def test_the_spreads_ib_does_not_resubscribe_the_account_summary_on_1102(
    monkeypatch,
) -> None:
    import ib_async

    import src.spreads.service as service

    calls: list[int] = []

    async def tracked(self) -> None:
        calls.append(1)

    monkeypatch.setattr(ib_async.IB, "reqAccountSummaryAsync", tracked)
    ib = service.make_ib()
    ib.errorEvent.emit(-1, 1102, "Connectivity restored", None)
    await asyncio.sleep(0)
    assert calls == []


async def test_run_idles_when_disabled_and_refuses_live(monkeypatch) -> None:
    import src.spreads.service as service

    def no_ib(*a, **k):
        raise AssertionError("must not connect")

    monkeypatch.setattr("ib_async.IB", no_ib)
    stop = asyncio.Event()
    stop.set()
    base = get_config()
    monkeypatch.setattr(
        service,
        "get_config",
        lambda: base.model_copy(
            update={"spreads": base.spreads.model_copy(update={"enabled": False})}
        ),
    )
    await service.run(stop)
    live = base.model_copy(
        update={
            "spreads": base.spreads.model_copy(update={"enabled": True}),
            "secrets": base.secrets.model_copy(update={"live_trading": True}),
        }
    )
    monkeypatch.setattr(service, "get_config", lambda: live)
    await service.run(stop)


# Tasks 4-5 note: the gamma-flip search is scipy-heavy, so a map refresh must not run on the
# event loop thread (it would stall the ib_async heartbeat).
async def test_the_gex_map_is_built_off_the_event_loop_thread(
    tmp_path, spreads_db, monkeypatch
) -> None:
    import threading

    import src.spreads.service as service

    seen: list[int] = []
    real = service.build_levels

    def spy(*a, **k):
        seen.append(threading.get_ident())
        return real(*a, **k)

    monkeypatch.setattr(service, "build_levels", spy)
    clock = [T0945]
    svc, _, _ = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    assert svc.levels is not None
    assert seen and seen[0] != threading.get_ident()


# ---------------------------------------------------------------- review fixes (paper mode)

PAPER = CFG.model_copy(update={"mode": "paper"})


def _paper_spread(
    st, spread_id="p1", contracts=2, at=T0945, expiry=TODAY, short=679.0, long_=674.0
):
    from src.common.schemas import SpreadCandidate

    return st.open_position(
        SpreadCandidate(
            spread_id=spread_id,
            side="put",
            expiry=expiry,
            short_strike=short,
            long_strike=long_,
            width=short - long_,
            short_con_id=int(short * 10),
            long_con_id=int(long_ * 10),
            credit_mid=0.6,
            credit_natural=0.55,
            spot=690,
            quote_time=at,
        ),
        mode="paper",
        contracts=contracts,
        credit=0.6,
        commission=2.6,
        now=at,
        perm_id=1,
    )


class RecordingExecutor:
    """Closes fill at 0.30 for whatever quantity is asked; opens report *open_result*."""

    def __init__(self, open_result=None) -> None:
        self.closes: list[int] = []
        self.opens = 0
        self.open_result = open_result

    async def open(self, c, contracts, recheck):
        from src.spreads.executor import FillResult

        self.opens += 1
        return self.open_result or FillResult(0, None, 0.0, reason="not_filled", order_ref="CS:x")

    async def close(self, pos, short_q, long_q, *, urgent):
        from src.spreads.executor import FillResult

        self.closes.append(pos.contracts)
        return FillResult(pos.contracts, 0.30, 1.3, order_ref=f"CS:{pos.spread_id}:X")


class PaperBroker(FakeBroker):
    def __init__(self, clock) -> None:
        super().__init__(clock)
        self.working: set[str] = set()
        # the profit-take quotes: mid 0.28 on a 0.60 credit
        self.leg_quotes = {
            (679.0, "P"): o(679, "P", 0.30, 0.34),
            (674.0, "P"): o(674, "P", 0.03, 0.05),
        }

    def working_refs(self):
        return self.working


def _paper(tmp_path, clock, executor):
    from src.spreads.service import SpreadsService

    broker = PaperBroker(clock)
    notifier = FakeNotifier()
    svc = SpreadsService(
        broker, executor, notifier, PAPER, halt_path=tmp_path / "halt", now=lambda: clock[0]
    )
    return svc, broker, notifier


# Review I1 — a close is capped at what the broker still holds (it may have filled during a drop).
async def test_a_paper_close_never_exceeds_what_the_broker_holds(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=2)
    clock = [T1100]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {6790: -1.0, 6740: 1.0}  # one of the two already closed at IBKR
    await svc.tick()
    assert ex.closes == [1]
    assert any("closing 1 of 2" in m and "TWS" in m for m in notifier.sent)
    (p,) = spreads_db.open_positions("paper")
    assert p.contracts == 1  # left for the operator to settle; never closed twice


async def test_a_paper_spread_the_broker_no_longer_holds_is_not_closed(
    tmp_path, spreads_db
) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T1100]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {}
    await svc.tick()
    assert ex.closes == []  # a BUY combo now would open a reversed SPY spread nothing manages
    assert any("neither leg" in m and "spreads_resolve" in m for m in notifier.sent)


async def test_no_second_close_while_the_first_is_still_working(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T1100]
    ex = RecordingExecutor()
    svc, broker, _ = _paper(tmp_path, clock, ex)
    broker.legs = {6790: -1.0, 6740: 1.0}
    broker.working = {"CS:p1:X"}
    await svc.tick()
    assert ex.closes == []
    broker.working = set()
    await svc.tick()
    assert ex.closes == [1]


async def test_every_paper_tick_rereconciles_and_unblocks_once_consistent(
    tmp_path, spreads_db
) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T0945]
    svc, broker, notifier = _paper(tmp_path, clock, RecordingExecutor())
    broker.legs = {6790: -1.0, 6740: 1.0}
    await svc.start()
    assert svc.entries_blocked is None
    broker.legs = {6790: -1.0}  # the long leg vanished at the broker
    await svc.tick()
    assert svc.entries_blocked and "6740" in svc.entries_blocked
    assert not any("disagree" in m for m in notifier.sent)  # one tick of lag is not alerted
    await svc.tick()
    assert sum("disagree" in m for m in notifier.sent) == 1
    broker.legs = {6790: -1.0, 6740: 1.0}
    await svc.tick()
    assert svc.entries_blocked is None
    broker.working = {"CS:20261007-P680-675-100000"}  # an opening order still live at IBKR
    await svc.tick()
    assert svc.entries_blocked and "still working" in svc.entries_blocked


async def test_an_unresolved_open_blocks_entries(tmp_path, spreads_db) -> None:
    from src.spreads.executor import FillResult

    clock = [T0945]
    ex = RecordingExecutor(FillResult(0, None, 0.0, reason="cancel_unconfirmed", order_ref="CS:o"))
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert ex.opens == 1
    assert svc.entries_blocked and "cancel_unconfirmed" in svc.entries_blocked
    assert any("may still be live" in m for m in notifier.sent)


# Review I2 (trading core) — the Gateway down through the close still reaches the operator.
async def test_open_spreads_are_alerted_while_disconnected(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T1100]
    svc, _, notifier = _paper(tmp_path, clock, RecordingExecutor())
    await svc.while_disconnected()
    await svc.while_disconnected()
    assert svc.entries_blocked == "disconnected"
    assert sum("disconnected with 1 paper spread" in m for m in notifier.sent) == 1
    assert not any("URGENT" in m for m in notifier.sent)
    clock[0] = datetime(2026, 10, 7, 19, 46, tzinfo=UTC)  # 15:46 ET
    await svc.while_disconnected()
    assert sum("URGENT" in m for m in notifier.sent) == 1


async def test_nothing_is_alerted_while_disconnected_with_nothing_open(
    tmp_path, spreads_db
) -> None:
    clock = [T1100]
    svc, _, notifier = _paper(tmp_path, clock, RecordingExecutor())
    await svc.while_disconnected()
    assert notifier.sent == []


# Review minor — a spread past its expiry is not retried every tick; the operator is told how
# to settle it.
async def test_an_expired_but_open_spread_is_alerted_not_closed(tmp_path, spreads_db) -> None:
    from datetime import timedelta

    yesterday = TODAY - timedelta(days=1)
    _paper_spread(spreads_db, contracts=1, at=T0945 - timedelta(days=1), expiry=yesterday)
    clock = [T1100]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {}
    await svc.tick()
    await svc.tick()
    assert ex.closes == []
    assert sum("spreads_resolve" in m and "expired" in m for m in notifier.sent) == 1


# Review minor — a map that fails to build never leaves the previous one in use.
async def test_a_failed_map_rebuild_drops_the_old_map(tmp_path, spreads_db, monkeypatch) -> None:
    import src.spreads.service as service

    clock = [T0945]
    svc, _, _ = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    assert svc.levels is not None

    def boom(*a, **k):
        raise RuntimeError("scipy blew up")

    monkeypatch.setattr(service, "build_levels", boom)
    clock[0] = datetime(2026, 10, 7, 14, 46, tzinfo=UTC)  # 10:46, an hour later: refresh due
    await svc.tick()
    assert svc.levels is None and svc.map_failed_at == clock[0]


# 2026-11-05 — a map outage and its recovery used to be two extra posts (13 in ten days). They now
# live on the day card, the thread's one message, which is edited in place with a timestamp.
async def test_a_map_outage_and_recovery_edit_the_one_day_card(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock, ONE_A_DAY)

    broker.spx_down = True
    await svc.tick()
    assert svc.levels is None and len(notifier.sent) == 1  # the card, nothing else
    card = notifier.messages[1]
    assert "GEX map</b> ⚠️ failing since 09:45 ET" in card and "retrying every 5 min" in card
    assert "updated 09:45 ET" in card

    clock[0] = T0945 + timedelta(minutes=5)
    await svc.tick()  # the retry fails too: the same card, still failing since 09:45
    assert len(notifier.sent) == 1
    assert "failing since 09:45 ET" in notifier.messages[1]

    broker.spx_down = False
    clock[0] += timedelta(minutes=5)
    await svc.tick()
    assert svc.levels is not None and len(notifier.sent) == 1
    assert "GEX map</b> ✅ built 09:55 ET · 1 build today" in notifier.messages[1]
    assert "failing" not in notifier.messages[1]


async def test_the_card_clock_moves_while_waiting_for_the_trigger(tmp_path, spreads_db) -> None:
    """A quiet tape must not look like a dead process: the card is re-stamped every few minutes
    and says what the entry loop is waiting for."""
    clock = [T0945]
    svc, _broker, notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()  # builds the map: the card is posted
    first = notifier.messages[1]
    assert "Trades</b> 0 assessed" in first
    clock[0] += timedelta(minutes=2)
    await svc.tick()
    assert notifier.messages[1] == first  # inside the 5-minute beat: no edit
    clock[0] += timedelta(minutes=4)
    await svc.tick()
    assert len(notifier.sent) == 1 and notifier.messages[1] != first
    assert "updated 09:51 ET" in notifier.messages[1]


T1550 = datetime(2026, 10, 7, 19, 50, tzinfo=UTC)


# Fix-round review C-R1 — B's short strike is A's long strike, so IBKR nets that conId away
# ({679P: -1, 669P: +1}). The book still matches the broker exactly, and both spreads must be
# closed at the time stop — a per-leg count found neither held and sent nothing.
async def test_two_spreads_chained_through_a_strike_are_both_closed(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, "a", contracts=1, short=679, long_=674)
    _paper_spread(spreads_db, "b", contracts=1, short=674, long_=669, at=T1001)
    clock = [T1550]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.leg_quotes[(669.0, "P")] = o(669, "P", 0.01, 0.02)
    broker.legs = {6790: -1.0, 6690: 1.0}
    await svc.start()
    assert svc.entries_blocked is None
    await svc.tick()
    assert ex.closes == [1, 1]
    assert spreads_db.open_positions("paper") == []
    assert not any("disagree" in m or "neither leg" in m for m in notifier.sent)


# Fix-round review M3 — a leg still at IBKR is live risk: the alert sends the operator to TWS,
# never to spreads_resolve (which would mark a live spread settled).
async def test_a_spread_with_a_leg_still_at_ibkr_is_not_called_settled(
    tmp_path, spreads_db
) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T1100]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {6790: -1.0}  # the long leg is gone, the short is still live
    await svc.tick()
    assert ex.closes == []
    (alert,) = [m for m in notifier.sent if "6790" not in m and "p1" in m]
    assert "TWS" in alert and "spreads_resolve" not in alert


# Fix-round review M2 — a second, different mismatch the same day is alerted; the same one seen
# again is not, and a mismatch found at start() is not repeated on the second tick.
async def test_each_distinct_mismatch_is_alerted_once(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T0945]
    svc, broker, notifier = _paper(tmp_path, clock, RecordingExecutor())
    broker.legs = {6790: -1.0}
    await svc.start()
    assert sum("disagree" in m for m in notifier.sent) == 1
    await svc.tick()
    await svc.tick()
    assert sum("disagree" in m for m in notifier.sent) == 1
    broker.legs = {6740: 1.0}  # a different problem (and nothing the service can close)
    await svc.tick()
    assert sum("disagree" in m for m in notifier.sent) == 2
    await svc.tick()
    assert sum("disagree" in m for m in notifier.sent) == 2


class ThinBroker(FakeBroker):
    """The 679/674 put spread pays 0.10 mid — under CFG's 0.50 floor (10% of a 5-wide)."""

    async def fetch_chain(self, **kw):
        snap = await super().fetch_chain(**kw)
        if kw["symbol"] != "SPY":
            return snap
        thin = {679.0: o(679, "P", 0.30, 0.34, delta=-0.12)}
        opts = [thin.get(x.strike, x) if x.right == "P" else x for x in snap.options]
        return snap.model_copy(update={"options": opts})


# 2026-10-12: the trigger armed all day, the SPY chain was fetched every 5 min, and every
# check returned without a word — no candidate, no log line, no Telegram.
async def test_an_armed_check_with_nothing_to_sell_says_why_once_a_day(
    tmp_path, spreads_db, caplog
) -> None:
    clock = [T0945]
    svc, _, notifier = make(tmp_path, clock, ONE_A_DAY, broker=ThinBroker(clock))
    await svc.tick()  # map
    clock[0] = T1005
    with caplog.at_level("INFO", logger="src.spreads.service"):
        await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    # 2026-10-14: the status goes on the day card (edited in place), not a new post.
    card = notifier.messages[1]
    assert "put side armed, no trade" in card
    assert "679/674" in card and "$0.10" in card and "$0.50" in card
    assert "put" in caplog.text and "nothing to sell" in caplog.text
    posts = len(notifier.sent)
    clock[0] = T1100
    await svc.tick()  # still nothing: logged, the card's status refreshed, no new post
    assert len(notifier.sent) == posts
    assert "armed checks" in notifier.messages[1]


class LateFillExecutor(RecordingExecutor):
    def __init__(self, late) -> None:
        super().__init__()
        self.late = list(late)

    def late_fills(self):
        out, self.late = self.late, []
        return out


# 2026-11-10 — a late close fill is booked, so spreads.db follows the broker and entries reopen.
async def test_a_late_close_fill_is_booked(tmp_path, spreads_db) -> None:
    from src.spreads.executor import LateFill

    _paper_spread(spreads_db, contracts=2)
    clock = [T1100]
    late = LateFill("CS:p1:X", 2, 0.08, 2.6, 9, 7, done=True)
    svc, broker, notifier = _paper(tmp_path, clock, LateFillExecutor([late]))
    broker.legs = {}  # the broker is flat: the late fill closed it
    await svc.tick()
    assert spreads_db.open_positions("paper") == []
    assert svc.entries_blocked is None
    assert any("late fill" in m for m in notifier.sent)


async def test_a_late_open_fill_adds_to_the_position(tmp_path, spreads_db) -> None:
    from src.spreads.executor import LateFill

    _paper_spread(spreads_db, contracts=2)
    clock = [T1100]
    late = LateFill("CS:p1", 1, 0.66, 1.3, 9, 7, done=True)
    ex = LateFillExecutor([late])
    svc, broker, _ = _paper(tmp_path, clock, ex)
    broker.legs = {6790: -3.0, 6740: 3.0}
    await svc.tick()
    assert ex.closes == [3]  # the profit-take closes all three: the late lot was booked
    assert svc.entries_blocked is None


# An expired phantom must not page "close before the bell" at 9 PM ET.
async def test_no_urgent_alert_after_the_bell_or_for_a_past_expiry(tmp_path, spreads_db) -> None:
    from datetime import timedelta

    _paper_spread(spreads_db, contracts=1, expiry=TODAY - timedelta(days=1))
    clock = [datetime(2026, 10, 7, 19, 46, tzinfo=UTC)]  # 15:46 ET
    svc, _, notifier = _paper(tmp_path, clock, RecordingExecutor())
    await svc.while_disconnected()
    assert not any("URGENT" in m for m in notifier.sent)
    _paper_spread(spreads_db, spread_id="p2", contracts=1)
    clock[0] = datetime(2026, 10, 8, 1, 0, tzinfo=UTC)  # 21:00 ET, after the bell
    await svc.while_disconnected()
    assert not any("URGENT" in m for m in notifier.sent)


# ---------------------------------------------------------------- risk envelope Task 3


def _candidate_count(st) -> int:
    with st.spreads_session() as s:
        return s.query(st.SpreadCandidateRow).count()


async def test_a_halt_blocks_entries_but_exits_run(tmp_path, spreads_db, db, monkeypatch) -> None:
    from src.storage.system_settings import set_halted

    monkeypatch.setattr(SpreadsService, "_account_state", REAL_ACCOUNT_STATE)
    clock = [T0945]
    svc, broker, _ = make(tmp_path, clock)  # two trades a day: 11:00 could open another
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1
    set_halted(True, "operator test", source="operator")
    broker.leg_quotes = {
        (679.0, "P"): o(679, "P", 0.30, 0.34),
        (674.0, "P"): o(674, "P", 0.03, 0.05),
    }
    clock[0] = T1100
    assessed = _candidate_count(spreads_db)
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []  # the exit ran
    ((_, reason, _),) = spreads_db.closed_results("shadow")
    assert reason == "profit_take"
    assert len(spreads_db.trade_log("shadow")) == 1  # and nothing new opened
    assert _candidate_count(spreads_db) == assessed  # no entry was even assessed
    assert svc._card is not None and "halted" in (svc._card.watch_note or "")
    set_halted(False)
    assert svc._account_state() == (False, False)


async def test_unreadable_halt_state_blocks_entries(tmp_path, spreads_db, monkeypatch) -> None:
    import src.storage.system_settings as ss

    def broken():
        raise RuntimeError("database is locked")

    monkeypatch.setattr(SpreadsService, "_account_state", REAL_ACCOUNT_STATE)
    monkeypatch.setattr(ss, "session_scope", broken)
    clock = [T0945]
    svc, broker, notifier = make(tmp_path, clock, ONE_A_DAY)
    assert svc._account_state() == (True, True)  # fail closed
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    clock[0] = T1100
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    assert _candidate_count(spreads_db) == 0  # no entry was assessed
    assert sum("cannot be read" in m for m in notifier.sent) == 1


async def test_a_tripped_slow_breaker_reads_from_system_settings(
    tmp_path, spreads_db, db, monkeypatch
) -> None:
    from src.spreads.service import SLOW_BREAKER_KEY
    from src.storage.envelope_switches import set_switch
    from src.storage.system_settings import set_setting

    monkeypatch.setattr(SpreadsService, "_account_state", REAL_ACCOUNT_STATE)
    set_switch("slow_breaker", "10", source="cli")  # review fix 5: a trip counts only while on
    svc, _, _ = make(tmp_path, [T0945])
    assert svc._account_state() == (False, False)
    set_setting(SLOW_BREAKER_KEY, '{"tripped": true, "drawdown_pct": 10.4}')
    assert svc._account_state() == (False, True)
    set_setting(SLOW_BREAKER_KEY, '{"tripped": false}')
    assert svc._account_state() == (False, False)
    set_setting(SLOW_BREAKER_KEY, "not json")
    assert svc._account_state() == (True, True)  # unparseable with the switch on: fail closed


async def test_a_tripped_slow_breaker_stops_nothing_once_the_switch_is_off(
    tmp_path, spreads_db, db, monkeypatch
) -> None:
    """Review fix 5: an old trip never blocks spreads entries behind a switch the operator turned
    off (the wheel's csp_budget_fraction already honours it)."""
    from src.spreads.service import SLOW_BREAKER_KEY
    from src.storage.envelope_switches import set_switch
    from src.storage.system_settings import set_setting

    monkeypatch.setattr(SpreadsService, "_account_state", REAL_ACCOUNT_STATE)
    svc, _, _ = make(tmp_path, [T0945])
    set_setting(SLOW_BREAKER_KEY, '{"tripped": true, "drawdown_pct": 10.4}')
    set_switch("slow_breaker", "off", source="cli")
    assert svc._account_state() == (False, False)
    set_setting(SLOW_BREAKER_KEY, "not json")
    assert svc._account_state() == (False, False)  # off: the record is not consulted
    set_switch("slow_breaker", "10", source="cli")
    assert svc._account_state() == (True, True)


async def test_the_calendar_reaches_the_gate_and_the_events_list(
    tmp_path, spreads_db, monkeypatch
) -> None:
    import src.spreads.service as service
    from src.common.macro_calendar import MacroEvent

    fomc = MacroEvent(day=TODAY, kind="FOMC", time_et="14:00", source="test")
    cpi = MacroEvent(day=TODAY, kind="CPI", time_et="08:30", source="test")
    monkeypatch.setattr(service, "events_on", lambda d: [fomc, cpi] if d == TODAY else [])
    clock = [T0945]
    svc, _, _ = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    with spreads_db.spreads_session() as s:
        rows = s.query(spreads_db.SpreadCandidateRow).all()
        assert rows and all("macro_event_day" in r.reasons for r in rows)
    assert svc._events_today(T1005) == [
        "FOMC 14:00 ET (no new entries today)",
        "CPI 08:30 ET (no block)",
    ]


# ---------------------------------------------------------------- risk envelope Task 4


def _month_loss(st, *, at: datetime, mode: str = "shadow") -> float:
    """A spread opened and closed at a full loss on *at*: about −$13,200, past −2% of $650k."""
    from src.common.schemas import SpreadCandidate

    st.open_position(
        SpreadCandidate(
            spread_id=f"loss-{at:%Y%m%d}",
            side="put",
            expiry=at.date(),
            short_strike=679.0,
            long_strike=674.0,
            width=5.0,
            credit_mid=0.6,
            credit_natural=0.55,
            spot=690.0,
            quote_time=at,
        ),
        mode=mode,
        contracts=30,
        credit=0.6,
        commission=39.0,
        now=at,
        perm_id=None,
    )
    return st.close_position(
        f"loss-{at:%Y%m%d}", contracts=30, debit=5.0, commission=39.0, reason="stop_loss", now=at
    )


async def test_a_two_percent_month_stops_entries_until_reset(tmp_path, spreads_db) -> None:
    loss = _month_loss(spreads_db, at=datetime(2026, 10, 1, 15, 0, tzinfo=UTC))
    assert loss <= -0.02 * 650_000
    assert spreads_db.month_realized_pnl(2026, 10, "shadow") == pytest.approx(loss)
    clock = [T0945]
    svc, _, notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    flag = spreads_db.month_stop_get()
    assert flag is not None and flag["month"] == "2026-10"
    assert sum("month" in m and "reset" in m for m in notifier.sent) == 1
    with spreads_db.spreads_session() as s:
        last = (
            s.query(spreads_db.SpreadCandidateRow)
            .order_by(spreads_db.SpreadCandidateRow.id.desc())
            .first()
        )
        assert "month_stop" in last.reasons
    # A reset inside the same month changes nothing: the month is still down 2%.
    assert spreads_db.month_stop_clear() is not None
    clock[0] = T1100
    await svc.tick()
    assert spreads_db.open_positions("shadow") == [] and spreads_db.month_stop_get() is not None


async def test_the_month_stop_survives_a_new_month_until_a_human_resets(
    tmp_path, spreads_db, capsys, monkeypatch
) -> None:
    import sys

    from scripts import spreads_reset_month

    _month_loss(spreads_db, at=datetime(2026, 10, 1, 15, 0, tzinfo=UTC))
    spreads_db.month_stop_set("2026-10", pnl_usd=-13_278.0, nlv_usd=650_000.0)
    monkeypatch.setattr(sys.modules[__name__], "TODAY", date(2026, 11, 4))  # the chain's expiry
    nov_0945 = datetime(2026, 11, 4, 14, 45, tzinfo=UTC)  # Wed 09:45 EST
    nov_1005 = datetime(2026, 11, 4, 15, 5, tzinfo=UTC)
    clock = [nov_0945]
    svc, _, _ = make(tmp_path, clock, ONE_A_DAY)
    await svc.tick()
    clock[0] = nov_1005
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []  # November is flat, the stop still holds
    assert spreads_db.month_realized_pnl(2026, 11, "shadow") == 0.0
    assert spreads_db.month_stop_get() is not None
    assert "2026-10" in (spreads_reset_month.clear() or "")
    assert "cleared by hand" in capsys.readouterr().out
    assert spreads_reset_month.clear() is None  # nothing left to clear
    assert spreads_db.month_stop_get() is None
    clock[0] = nov_1005 + timedelta(minutes=10)
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1


async def test_an_open_mark_counts_in_todays_loss(tmp_path, spreads_db) -> None:
    clock = [T0945]
    roomy = ONE_A_DAY.model_copy(
        update={"risk": ONE_A_DAY.risk.model_copy(update={"max_contracts": 100})}
    )
    svc, broker, _ = make(tmp_path, clock, roomy)
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    (pos,) = spreads_db.open_positions("shadow")
    broker.leg_quotes = {  # marked at 1.00 against a 0.57 credit, under the 2x stop (1.14)
        (679.0, "P"): o(679, "P", 1.20, 1.30),
        (674.0, "P"): o(674, "P", 0.24, 0.26),
    }
    clock[0] = T1005 + timedelta(minutes=1)
    await svc._manage(clock[0])
    assert len(spreads_db.open_positions("shadow")) == 1
    open_pnl = spreads_db.open_pnl_usd("shadow")
    assert open_pnl == pytest.approx((pos.entry_credit - 1.00) * 100 * pos.contracts)
    ctx = svc._context(clock[0], svc.levels, 400_000.0, nlv=650_000.0)
    assert ctx.open_pnl_today_usd == pytest.approx(open_pnl) and ctx.nlv_usd == 650_000.0


async def test_an_unknown_nlv_blocks_entries(tmp_path, spreads_db) -> None:
    clock = [T0945]
    svc, broker, _ = make(tmp_path, clock, ONE_A_DAY)
    broker.nlv = None
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert spreads_db.open_positions("shadow") == []
    with spreads_db.spreads_session() as s:
        last = s.query(spreads_db.SpreadCandidateRow).first()
        assert "nlv_unknown" in last.reasons


# ---------------------------------------------------------------- risk envelope Task 6
# The Nov 10 lessons, pinned (spec §3.2d): the late-fill path of 9da9e8a, and the broker/DB
# mismatch entry block that failed safe.


class UnconfirmedCancelExecutor(RecordingExecutor):
    """A 5-lot profit-take close fills 3, its cancel goes unconfirmed, and the other 2 fill
    afterwards (2026-11-10: 27 s later)."""

    def __init__(self) -> None:
        super().__init__()
        self.pending: list = []

    async def close(self, pos, short_q, long_q, *, urgent):
        from src.spreads.executor import FillResult, LateFill

        self.closes.append(pos.contracts)
        self.pending = [LateFill(f"CS:{pos.spread_id}:X", 2, 0.30, 2.6, 9, 7, done=True)]
        return FillResult(3, 0.30, 3.9, 9, 7, "cancel_unconfirmed", f"CS:{pos.spread_id}:X")

    def late_fills(self):
        out, self.pending = self.pending, []
        return out


async def test_a_late_fill_after_an_unconfirmed_cancel_is_booked(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=5)
    clock = [T1100]
    ex = UnconfirmedCancelExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {6790: -5.0, 6740: 5.0}
    await svc.tick()  # the close fills 3 of 5 and its cancel is not confirmed
    assert ex.closes == [5]
    (p,) = spreads_db.open_positions("paper")
    assert p.contracts == 2
    assert svc.entries_blocked and "cancel_unconfirmed" in svc.entries_blocked
    assert any("may still be live" in m for m in notifier.sent)
    broker.legs = {}  # the last 2 lots filled at IBKR after the executor gave up on them
    clock[0] = T1100 + timedelta(seconds=30)
    await svc.tick()
    assert spreads_db.open_positions("paper") == []  # booked, no phantom left
    ((_, _, pnl),) = spreads_db.closed_results("paper")
    assert pnl == pytest.approx((0.6 - 0.30) * 100 * 5 - 2.6 - 3.9 - 2.6)
    assert svc.entries_blocked is None  # the broker and spreads.db agree again
    assert any("late fill" in m for m in notifier.sent)


async def test_a_broker_db_mismatch_blocks_entries(tmp_path, spreads_db) -> None:
    _paper_spread(spreads_db, contracts=1)
    clock = [T0945]
    ex = RecordingExecutor()
    svc, broker, notifier = _paper(tmp_path, clock, ex)
    broker.legs = {}  # spreads.db holds a spread the broker does not
    await svc.start()
    assert svc.entries_blocked and "reconcile" in svc.entries_blocked
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert ex.opens == 0 and ex.closes == []  # no new entry, and no close of what is not held
    assert svc.entries_blocked and "reconcile" in svc.entries_blocked
    assert _candidate_count(spreads_db) == 0
    assert any("disagree" in m for m in notifier.sent)


# ---------------------------------------------------------------- risk envelope Task 7
# Shadow until the paper bar (ruling E1, P8): config mode "paper" trades paper only while the
# data-gated switch spreads_paper is "on"; a PASSed backtest report turns it on (in paper only).


async def test_paper_config_trades_shadow_until_the_switch(
    tmp_path, spreads_db, db, monkeypatch
) -> None:
    monkeypatch.setattr(_service_mod, "_paper_switch_on", REAL_PAPER_SWITCH)
    clock = [T0945]
    # The paper executor run() would have built; the service swaps it for a simulated one.
    svc, _, notifier = make(tmp_path, clock, ONE_A_DAY.model_copy(update={"mode": "paper"}))
    assert svc.effective_mode() == "shadow" and svc.configured_mode == "paper"
    assert svc.executor.cfg.mode == "shadow"  # type: ignore[attr-defined]
    await svc.tick()
    clock[0] = T1005
    await svc.tick()
    assert len(spreads_db.open_positions("shadow")) == 1
    assert spreads_db.open_positions("paper") == []
    assert any("shadow until the backtest passes" in m for m in notifier.seen)


async def test_the_switch_on_lets_paper_trade(tmp_path, spreads_db, db, monkeypatch) -> None:
    from src.storage.envelope_switches import set_switch
    from tests.conftest import open_gate

    monkeypatch.setattr(_service_mod, "_paper_switch_on", REAL_PAPER_SWITCH)
    open_gate()
    set_switch("spreads_paper", "on", source="cli")
    svc, _, _ = _paper(tmp_path, [T0945], RecordingExecutor())
    assert svc.effective_mode() == "paper" and svc.configured_mode == "paper"
    assert svc.books[0][0] == "paper"


async def test_shadow_config_never_trades_paper(tmp_path, spreads_db, db, monkeypatch) -> None:
    from src.storage.envelope_switches import set_switch
    from tests.conftest import open_gate

    monkeypatch.setattr(_service_mod, "_paper_switch_on", REAL_PAPER_SWITCH)
    open_gate()
    set_switch("spreads_paper", "on", source="cli")
    svc, _, _ = make(tmp_path, [T0945], ONE_A_DAY)  # mode: shadow
    assert svc.effective_mode() == "shadow"


async def test_an_unreadable_switch_reads_shadow(tmp_path, spreads_db, monkeypatch) -> None:
    import src.storage.envelope_switches as sw

    def broken(name):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(_service_mod, "_paper_switch_on", REAL_PAPER_SWITCH)
    monkeypatch.setattr(sw, "get_switch", broken)
    assert _service_mod.resolve_mode(PAPER) == "shadow"


async def test_paper_spreads_open_at_a_downgrade_are_still_closed(
    tmp_path, spreads_db, db, monkeypatch
) -> None:
    """A restart onto the switch (off) with a paper spread still open: new entries go to the
    shadow book, and the open paper spread is managed to its close by the wind-down executor."""
    monkeypatch.setattr(_service_mod, "_paper_switch_on", REAL_PAPER_SWITCH)
    _paper_spread(spreads_db, contracts=1)
    clock = [T1100]
    wind_down = RecordingExecutor()
    broker = PaperBroker(clock)
    broker.legs = {6790: -1.0, 6740: 1.0}
    svc = SpreadsService(
        broker,
        SpreadExecutor(None, broker, PAPER, now=lambda: clock[0]),
        FakeNotifier(),
        PAPER,
        halt_path=tmp_path / "halt",
        now=lambda: clock[0],
        wind_down_executor=wind_down,
    )
    assert svc.effective_mode() == "shadow"
    await svc.tick()  # profit-take quotes: the paper spread closes through the paper executor
    assert wind_down.closes == [1]
    assert spreads_db.open_positions("paper") == []


async def test_a_tick_beats_the_heartbeat_the_watchdog_reads(tmp_path, spreads_db) -> None:
    """Task 27 (audit A13-F04): every live tick beats ``spread_flags[heartbeat]`` (at most once a
    minute), whatever else it does, so the watchdog can tell a hung service from a quiet one."""
    clock = [T0945]
    svc, _broker, _notifier = make(tmp_path, clock, ONE_A_DAY)
    await svc.start()
    assert spreads_db.heartbeat_get() is None
    await svc.tick()
    assert spreads_db.heartbeat_get() == T0945
    clock[0] = T0945 + timedelta(seconds=20)
    await svc.tick()
    assert spreads_db.heartbeat_get() == T0945  # inside the minute: not written again
    clock[0] = T0945 + timedelta(minutes=2)
    await svc.tick()
    assert spreads_db.heartbeat_get() == clock[0]
