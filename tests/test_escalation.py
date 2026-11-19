"""Run 2 foundations Task 19: P5 (b), the escalation at a 15% flows-adjusted drawdown (R-D5)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.common.config import Config
from src.common.schemas import OptionRight, RepairProposal, Strategy, Verdict
from src.execution import circuit_breakers as cb
from src.storage import escalation
from tests.conftest import seed_net_liq_high
from tests.test_engine import _account, _candidate
from tests.test_envelope_gate import (  # noqa: F401  (_universe is an autouse fixture)
    _universe,
    ctx,
    inputs,
    room,
    screen,
    stock,
)

TODAY = date(2026, 11, 19)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _flow(kind: str, day: date, amount: float, ccy: str = "USD", key: str = "k1") -> None:
    from src.storage.db import session_scope
    from src.storage.models import BrokerCashEventRow

    with session_scope() as s:
        s.add(
            BrokerCashEventRow(
                dedupe_key=key, event_type=kind, event_date=day, currency=ccy, amount=amount,
                source="flex",
            )
        )  # fmt: skip


def _live(monkeypatch) -> None:
    monkeypatch.setattr(Config, "is_live", property(lambda self: True))


# --------------------------------------------------------------------------- the measurement


def test_drawdown_on_the_slow_window_net_of_flows() -> None:
    from src.storage import slow_breaker

    now = datetime.now(UTC)
    slow_breaker.rewindow(now - timedelta(days=10))
    seed_net_liq_high(900_000.0, days_ago=15)  # before the reset: not in the window
    seed_net_liq_high(600_000.0, days_ago=3)  # the window's high
    seed_net_liq_high(560_000.0, days_ago=1)
    high_day = (now - timedelta(days=3)).date()
    assert cb.escalation_drawdown(500_000.0) == pytest.approx(
        100 / 600 * 100
    )  # 16.7% with no flows
    _flow("withdrawal", high_day + timedelta(days=1), 20_000.0)
    assert cb.escalation_drawdown(500_000.0) == pytest.approx(
        80 / 600 * 100
    )  # (600-520)/600 = 13.3%
    _flow(
        "deposit", high_day - timedelta(days=2), 50_000.0, key="k2"
    )  # before the high: not netted
    _flow("deposit", high_day, 10_000.0, key="k3")  # the high's own day counts
    assert cb.escalation_drawdown(500_000.0) == pytest.approx((600 - (500 - 10 + 20)) / 600 * 100)


def test_nothing_recorded_or_no_net_liq_is_unknown() -> None:
    assert cb.escalation_drawdown(500_000.0) is None  # no snapshot at all
    seed_net_liq_high(600_000.0, days_ago=1)
    assert cb.escalation_drawdown(0.0) is None
    assert cb.escalation_drawdown(600_000.0) == 0.0  # at the high: no drawdown, never negative
    assert cb.escalation_drawdown(700_000.0) == 0.0


def test_a_non_usd_flow_is_converted_or_left_out() -> None:
    from src.storage.db import session_scope
    from src.storage.models import FxRateRow

    day = TODAY
    _flow("withdrawal", day, 100.0, ccy="SGD")
    assert escalation.net_flows_since(day) == 0.0  # no rate: left out (logged)
    with session_scope() as s:
        s.add(
            FxRateRow(rate_date=day - timedelta(days=1), currency="SGD", usd_rate=0.75, source="t")
        )
    assert escalation.net_flows_since(day) == pytest.approx(-75.0)


# --------------------------------------------------------------------------- the state


def test_activates_at_15_and_clears_below() -> None:
    seed_net_liq_high(600_000.0, days_ago=2)
    notice = cb.evaluate_escalation(510_000.0)  # exactly 15.0%
    assert notice is not None and notice.startswith("Escalation ON")
    assert "15.0%" in notice and "/hold <id> <reason>" in notice
    assert escalation.is_active()
    assert cb.evaluate_escalation(510_000.0) is None  # the same state: no repeat
    off = cb.evaluate_escalation(510_600.0)  # 14.9%
    assert off is not None and off.startswith("Escalation off") and "14.9%" in off
    assert not escalation.is_active()
    assert cb.evaluate_escalation(510_600.0) is None
    on_again = cb.evaluate_escalation(480_000.0)
    assert on_again is not None and on_again.startswith("Escalation ON")  # not latched
    rec = escalation.state()
    assert rec is not None and rec["active"] is True and rec["drawdown_pct"] == pytest.approx(20.0)
    assert rec["high"] == 600_000.0 and rec["since"]


def test_an_unmeasurable_drawdown_leaves_the_state_alone() -> None:
    assert cb.evaluate_escalation(500_000.0) is None  # no snapshots yet
    escalation.set_active(True, drawdown_pct=16.0, high=600_000.0, nlv=504_000.0)
    assert cb.evaluate_escalation(0.0) is None
    assert escalation.is_active()


def test_an_unreadable_row_reads_active(monkeypatch) -> None:
    escalation.set_active(False, drawdown_pct=1.0, high=1.0, nlv=1.0)
    assert not escalation.is_active()
    from src.storage.system_settings import set_setting

    set_setting(escalation.KEY, "{not json")
    assert escalation.is_active()  # fail closed
    monkeypatch.setattr(
        escalation, "get_setting_strict", lambda key: (_ for _ in ()).throw(RuntimeError("db"))
    )
    assert escalation.is_active()
    assert cb.evaluate_escalation(500_000.0) is None  # never raises


def test_live_never_escalates(monkeypatch) -> None:
    seed_net_liq_high(600_000.0, days_ago=2)
    escalation.set_active(True, drawdown_pct=20.0, high=600_000.0, nlv=480_000.0)
    _live(monkeypatch)
    assert escalation.is_active() is False
    assert cb.evaluate_escalation(400_000.0) is None
    cand = screen().passed[0]
    from src.engine.risk_engine import validate_candidates

    base = inputs(stock(200_000.0))
    out = validate_candidates(
        [cand], _account(net_liq=500_000.0, cash=400_000.0), [], sizing=ctx(),
        envelope=(replace(room(base), s10_gross=40.0, s10_limit=15.0), base),
    )  # fmt: skip
    assert "escalation_csp_stop" not in out[0].reasons


# --------------------------------------------------------------------------- the gate and the generator


def _gate(cand, envelope):
    from src.engine.risk_engine import validate_candidates

    acct = _account(net_liq=500_000.0, cash=400_000.0)
    return {
        v.candidate_id: v
        for v in validate_candidates([cand], acct, [], sizing=ctx(), envelope=envelope)
    }


def _active() -> None:
    escalation.set_active(True, drawdown_pct=16.0, high=600_000.0, nlv=504_000.0)


def test_the_gate_stops_a_csp_while_over_l_of_t() -> None:
    base = inputs(stock(200_000.0))
    cand = screen().passed[0]
    quiet = room(base)
    assert _gate(cand, (quiet, base))[cand.candidate_id].verdict == Verdict.PASS  # not active yet
    _active()
    over = replace(quiet, s10_gross=16.0, s10_limit=15.0)
    at_limit = replace(quiet, s10_gross=15.0, s10_limit=15.0)
    under = replace(quiet, s10_gross=14.0, s10_limit=15.0)
    assert "escalation_csp_stop" in _gate(cand, (over, base))[cand.candidate_id].reasons
    assert _gate(cand, (under, base))[cand.candidate_id].verdict == Verdict.PASS
    assert "escalation_csp_stop" not in _gate(cand, (at_limit, base))[cand.candidate_id].reasons
    assert "escalation_csp_stop" in _gate(cand, None)[cand.candidate_id].reasons  # unmeasured: stop
    unmeasured = replace(under, measured=False)
    assert "escalation_csp_stop" in _gate(cand, (unmeasured, base))[cand.candidate_id].reasons


def test_a_covered_call_or_a_roll_is_never_stopped() -> None:
    _active()
    base = inputs(stock(200_000.0))
    over = (replace(room(base), s10_gross=16.0, s10_limit=15.0), base)
    from src.engine.risk_engine import validate_candidates

    acct = _account(net_liq=500_000.0, cash=400_000.0)
    cc = _candidate(
        candidate_id="cc", strategy=Strategy.COVERED_CALL, underlying="BAC", right=OptionRight.CALL,
        delta=0.2,
    )  # fmt: skip
    roll = _candidate(candidate_id="roll", strategy=Strategy.ROLL, underlying="BAC")
    for v in validate_candidates([cc, roll], acct, [], sizing=ctx(), envelope=over):
        assert "escalation_csp_stop" not in v.reasons, v.candidate_id


def test_the_generator_proposes_no_put_under_the_same_condition() -> None:
    base = inputs(stock(200_000.0))
    quiet = room(base)
    assert screen(envelope=(quiet, base)).passed  # inactive
    _active()
    over = (replace(quiet, s10_gross=16.0, s10_limit=15.0), base)
    under = (replace(quiet, s10_gross=14.0, s10_limit=15.0), base)
    stopped = screen(envelope=over)
    assert not stopped.passed
    assert all("escalation_csp_stop" in reasons for _c, reasons in stopped.rejected)
    assert screen(envelope=under).passed
    assert not screen(envelope=None).passed  # no measured room: stop (the gate's reading)


def test_the_stop_reason_has_text_everywhere_reasons_are_shown() -> None:
    from src.api.routers.options import _REASON_LABELS as api_text
    from src.notify.formatters import _REJECT_REASON_LABELS as card_text

    for table in (api_text, card_text):
        assert "no new put until S10 is back under L(t)" in table["escalation_csp_stop"]


# --------------------------------------------------------------------------- hold and must-answer


def _proposal(kind: str = "trim", symbol: str = "HIMS") -> RepairProposal:
    return RepairProposal(
        kind=kind, symbol=symbol, detail="sell 100", s10_before=20.0, s10_after=18.0,  # type: ignore[arg-type]
        uew_before=1.4, uew_after=1.3, s10_limit=15.0, uew_limit=1.25, shares=100.0, mark=20.0,
    )  # fmt: skip


def _save(day: date, *symbols: str) -> list[int]:
    from src.storage.repair_proposals import save_proposals

    saved = save_proposals([_proposal(symbol=s) for s in symbols], day)
    return [p.id for p in saved if p.id is not None]


def _update(chat_id: int = 99999) -> MagicMock:
    update = MagicMock()
    update.effective_chat.id = chat_id
    update.message = AsyncMock()
    return update


def _args(*args: str) -> MagicMock:
    c = MagicMock()
    c.args = list(args)
    return c


@pytest.fixture()
def authorised(monkeypatch):
    cfg = SimpleNamespace(secrets=SimpleNamespace(telegram_chat_id="99999"))
    monkeypatch.setattr("src.notify.approval_service.get_config", lambda: cfg)


def _status(pid: int) -> tuple[str, str | None, str | None]:
    from src.storage.db import session_scope
    from src.storage.models import RepairProposalRow

    with session_scope() as s:
        row = s.get(RepairProposalRow, pid)
        assert row is not None
        return row.status, row.hold_reason, row.decided_by


async def test_hold_needs_a_reason(authorised) -> None:
    from src.notify.approval_service import handle_hold_command

    (pid,) = _save(TODAY, "HIMS")
    for args in ((), (str(pid),), ("abc", "waiting"), (str(pid), "   ")):
        update = _update()
        await handle_hold_command(update, _args(*args))
        assert update.message.reply_text.call_args.args[0].startswith("Usage: /hold <proposal id>")
        assert _status(pid) == ("pending", None, None)
    update = _update()
    await handle_hold_command(update, _args(str(pid), "waiting", "for", "earnings"))
    assert _status(pid) == ("held", "waiting for earnings", "telegram")
    assert "Reason logged: waiting for earnings" in update.message.reply_text.call_args.args[0]
    update = _update()
    await handle_hold_command(update, _args(str(pid), "again"))  # no longer pending
    assert "not pending" in update.message.reply_text.call_args.args[0]
    assert _status(pid)[1] == "waiting for earnings"


async def test_hold_ignores_an_unauthorised_chat(authorised) -> None:
    from src.notify.approval_service import handle_hold_command

    (pid,) = _save(TODAY, "HIMS")
    update = _update(chat_id=1)
    await handle_hold_command(update, _args(str(pid), "because"))
    update.message.reply_text.assert_not_called()
    assert _status(pid)[0] == "pending"


def test_hold_is_registered_and_sells_nothing() -> None:
    from pathlib import Path

    src = Path("src/notify/approval_service.py").read_text()
    assert 'CommandHandler("hold", handle_hold_command)' in src
    body = src[
        src.index("async def handle_hold_command") : src.index("async def handle_regime_command")
    ]
    assert "execute_repair" not in body and "placeOrder" not in body


def test_the_card_names_the_escalation_and_the_hold_route() -> None:
    from src.notify.formatters import format_repair_proposal
    from src.notify.sender import repair_keyboard

    (pid,) = _save(TODAY, "HIMS")
    p = _proposal().model_copy(update={"id": pid})
    plain = format_repair_proposal(p)
    assert "Must answer" not in plain
    marked = format_repair_proposal(p, must_answer=16.04)
    assert marked.splitlines()[0] == "Must answer: escalation at 16.0%"
    assert f"/hold {pid} <your reason>" in marked
    data = [b.callback_data for row in repair_keyboard(pid, "trim").inline_keyboard for b in row]
    assert data == [f"repair:{pid}:approve", f"repair:{pid}:reject"]
    data = [
        b.callback_data
        for row in repair_keyboard(pid, "trim", must_answer=True).inline_keyboard
        for b in row
    ]
    assert data[-1] == f"repair:{pid}:hold" and len(data) == 3


async def test_the_hold_button_only_asks_for_the_reason() -> None:
    from src.notify import approval_service as svc

    (pid,) = _save(TODAY, "HIMS")
    query = MagicMock()
    query.message.reply_text = AsyncMock()
    await svc._handle_repair_button(query, MagicMock(), f"repair:{pid}:hold")
    query.message.reply_text.assert_awaited_once_with(f"Send /hold {pid} <your reason>")
    assert _status(pid) == ("pending", None, None)


async def test_send_repair_cards_marks_every_card_when_must_answer(monkeypatch) -> None:
    from src.notify import sender

    sent: list[dict] = []

    class FakeBot:
        def __init__(self, token: str) -> None: ...
        async def __aenter__(self) -> FakeBot:
            return self

        async def __aexit__(self, *a: object) -> None: ...
        async def send_message(self, **kw: object) -> None:
            sent.append(kw)

    secrets = SimpleNamespace(
        telegram_bot_token="t", telegram_chat_id="1", telegram_thread_account=""
    )
    monkeypatch.setattr(sender, "get_config", lambda: SimpleNamespace(secrets=secrets))
    monkeypatch.setattr(sender, "Bot", FakeBot)
    ids = _save(TODAY, "HIMS", "MARA")
    proposals = [
        _proposal(symbol=s).model_copy(update={"id": i})
        for s, i in zip(("HIMS", "MARA"), ids, strict=True)
    ]
    assert await sender.send_repair_cards(proposals, must_answer=15.5) == 2
    assert all(m["text"].startswith("Must answer: escalation at 15.5%") for m in sent)
    sent.clear()
    assert await sender.send_repair_cards(proposals) == 2
    assert all("Must answer" not in m["text"] for m in sent)


async def test_must_answer_cards_repost_daily(monkeypatch) -> None:
    from src.orchestrator import repair_cards as rc
    from src.storage.repair_proposals import decide, hold

    d1, d2, d3 = TODAY, TODAY + timedelta(days=1), TODAY + timedelta(days=2)
    day1 = _save(d1, "HIMS", "MARA")
    sent = AsyncMock(side_effect=lambda proposals, **kw: len(proposals))
    monkeypatch.setattr("src.notify.sender.send_repair_cards", sent)
    # session 2: both day-1 proposals are still pending and posted again; day 2's own are new
    day2 = _save(d2, "SOFI")
    assert await rc.run_must_answer_step(16.0, before=d2) == 2
    posted = [p.id for p in sent.call_args.args[0]]
    assert posted == day1 and sent.call_args.kwargs == {"must_answer": 16.0}
    # session 3: every still-pending proposal again, the answered ones not
    assert hold(day1[0], by="telegram", reason="earnings Friday")
    assert decide(day1[1], "rejected", by="telegram")
    assert await rc.run_must_answer_step(17.5, before=d3) == 1
    assert [p.id for p in sent.call_args.args[0]] == day2
    assert sent.call_args.kwargs == {"must_answer": 17.5}


async def test_the_eod_step_evaluates_then_posts_new_cards_marked_and_old_ones_again(
    monkeypatch,
) -> None:
    from src.orchestrator import eod_report as eod

    seed_net_liq_high(600_000.0, days_ago=2)
    account = SimpleNamespace(net_liquidation=480_000.0)
    sent = AsyncMock()
    monkeypatch.setattr("src.notify.notices.send_notice", sent)
    assert await eod._evaluate_escalation_step(account) == pytest.approx(20.0)
    assert sent.call_args.args[0].startswith("Escalation ON") and sent.call_args.kwargs == {
        "thread": "main"
    }
    sent.reset_mock()
    assert await eod._evaluate_escalation_step(account) == pytest.approx(
        20.0
    )  # still active: no notice
    sent.assert_not_called()
    recovered = SimpleNamespace(net_liquidation=599_000.0)
    assert await eod._evaluate_escalation_step(recovered) is None
    assert sent.call_args.args[0].startswith("Escalation off")


async def test_the_eod_step_is_off_in_live_and_never_raises(monkeypatch) -> None:
    from src.orchestrator import eod_report as eod

    seed_net_liq_high(600_000.0, days_ago=2)
    _live(monkeypatch)
    sent = AsyncMock()
    monkeypatch.setattr("src.notify.notices.send_notice", sent)
    assert await eod._evaluate_escalation_step(SimpleNamespace(net_liquidation=400_000.0)) is None
    sent.assert_not_called()
    monkeypatch.undo()
    monkeypatch.setattr(
        "src.execution.circuit_breakers.evaluate_escalation",
        lambda nlv: (_ for _ in ()).throw(RuntimeError("x")),
    )
    assert await eod._evaluate_escalation_step(SimpleNamespace(net_liquidation=1.0)) is None


# --------------------------------------------------------------------------- the callers


def test_every_evaluation_point_calls_the_escalation() -> None:
    from pathlib import Path

    for rel in ("src/execution/approval.py", "src/orchestrator/scan.py"):
        text = Path(rel).read_text()
        assert "evaluate_escalation(" in text and "evaluate_slow_breaker(" in text, rel
    eod = Path("src/orchestrator/eod_report.py").read_text()
    assert "_evaluate_escalation_step(account)" in eod and "run_must_answer_step(" in eod


def test_the_example_config_carries_the_threshold() -> None:
    from src.common.config import get_envelope_cfg

    assert get_envelope_cfg().escalation_pct == 15.0
    with pytest.raises(ValueError):
        type(get_envelope_cfg())(escalation_pct=0)
    with pytest.raises(ValueError):
        type(get_envelope_cfg())(escalation_pct=100)
