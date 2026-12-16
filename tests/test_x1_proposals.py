"""X1: Claude's tap-only close / let-it-assign proposals on the roll decision card (Mastermind B1
Task 17, ruling R-E4). Nothing here sends an order: the close is the existing handler."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from src.common.config import get_config
from src.common.schemas import (
    ApprovalStatus,
    CloseReason,
    RollDecision,
    RollReview,
)
from src.notify.formatters import format_roll_decision
from src.storage import x1_proposals
from src.storage.models import ApprovalRow, X1ProposalRow
from tests.review_call_helpers import roll_call
from tests.test_roll_card import _pos as _card_pos
from tests.test_roll_card import _quote as _card_quote
from tests.test_roll_card import _update
from tests.test_roll_review_structured import _short, _short_quote


def _decide(policy, rec, *, backend="cli", ids=1, auto=False, shown=0, cap=3):
    return x1_proposals.decide(
        policy, rec, backend, ids, auto_approved=auto, shown_today=shown, cap=cap
    )


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        # no proposal: the families agree, or Claude says roll
        (dict(policy="roll", rec="roll"), (None, False, None)),
        (dict(policy="assign", rec="hold"), (None, False, None)),
        (dict(policy="let_called_away", rec="hold"), (None, False, None)),
        (dict(policy="close", rec="close"), (None, False, None)),
        (dict(policy="assign", rec="roll"), (None, False, None)),
        (dict(policy="close", rec="roll"), (None, False, None)),
        # shown
        (dict(policy="assign", rec="close"), ("close", True, None)),
        (dict(policy="roll", rec="close"), ("close", True, None)),
        (dict(policy="roll", rec="hold"), ("hold", True, None)),
        # suppressed, in R-E4's order
        (dict(policy="roll", rec="close", backend="ollama"), ("close", False, "ollama")),
        (dict(policy="roll", rec="close", ids=0), ("close", False, "ungrounded")),
        (dict(policy="roll", rec="hold", auto=True), ("hold", False, "no_tap")),
        (dict(policy="close", rec="hold"), ("hold", False, "no_tap")),
        # an auto-queued roll is already buying the short back: no second buy-back is offered
        (dict(policy="roll", rec="close", auto=True), ("close", False, "roll_queued")),
        (dict(policy="assign", rec="close", shown=3), ("close", False, "cap")),
        (dict(policy="roll", rec="hold", ids=0, backend="ollama"), ("hold", False, "ollama")),
    ],
)
def test_decide_follows_the_r_e4_table(kwargs, expected) -> None:
    assert _decide(**kwargs) == expected


def test_the_cap_holds(db) -> None:
    for _ in range(3):
        proposal, shown, why = _decide("assign", "close", shown=x1_proposals.shown_today())
        assert (proposal, shown, why) == ("close", True, None)
        x1_proposals.record(
            position_symbol="X",
            con_id=1,
            review_id=None,
            policy_action="assign",
            proposal="close",
            shown=True,
            suppressed=None,
        )
    assert x1_proposals.shown_today() == 3
    assert _decide("assign", "close", shown=x1_proposals.shown_today()) == ("close", False, "cap")
    # a suppressed row does not count against the day
    x1_proposals.record(
        position_symbol="X",
        con_id=1,
        review_id=None,
        policy_action="assign",
        proposal="close",
        shown=False,
        suppressed="cap",
    )
    assert x1_proposals.shown_today() == 3


def test_the_card_shows_a_close_proposal_and_its_button() -> None:
    from src.monitor.intraday import _decision_markup

    cfg = get_config().model_copy(deep=True)
    cfg.monitor.roll_execution_enabled = True
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    text = format_roll_decision(
        _card_pos(), _card_quote(), "strike_breach", decision, max_rolls=1, x1=("close", 5)
    )
    assert "Claude proposes: close now" in text and "tap below" in text
    markup = _decision_markup(decision, None, _card_pos(), cfg, x1=("close", 5))
    (button,) = markup.inline_keyboard[0]
    assert button.callback_data == "close_short:4242:x1:5" and "Claude" in button.text
    # with execution disabled the card says so and carries no markup
    off = format_roll_decision(
        _card_pos(),
        _card_quote(),
        "strike_breach",
        decision,
        max_rolls=1,
        x1=("close", 5),
        x1_buttons=False,
    )
    assert "buttons are off" in off
    cfg.monitor.roll_execution_enabled = False
    assert _decision_markup(decision, None, _card_pos(), cfg, x1=("close", 5)) is None


def _review(recommendation: str, evidence=("BK1",)) -> RollReview:
    return RollReview(
        position_symbol="GOOGL x",
        recommendation=recommendation,
        roll_target="",
        rationale="Because.",
        risks="Gap.",
        evidence=list(evidence),
        backend="cli",
    )


async def _trigger(
    db, decision, review, *, approval_id=None, backend="cli", enabled=True, facts=True
):
    from src.monitor import intraday

    cfg = get_config().model_copy(deep=True)
    cfg.claude.enabled = True
    cfg.claude.facts.enabled = facts
    cfg.monitor.roll_execution_enabled = enabled
    bot = AsyncMock()
    with (
        patch.object(intraday, "_alert_window_open", return_value=True),
        patch.object(intraday, "review_roll_call", return_value=roll_call(review, backend=backend)),
        patch(
            "src.execution.roll_pipeline.evaluate_roll",
            new=AsyncMock(return_value=(decision, approval_id)),
        ),
    ):
        await intraday.handle_roll_trigger(
            _short(),
            _short_quote(),
            ib=MagicMock(),
            bot=bot,
            chat_id="1",
            cfg=cfg,
            fund=None,
            state=intraday.RollEvalState(),
            now=0.0,
        )
    with db() as s:
        rows = list(s.scalars(select(X1ProposalRow)))
    return bot.send_message.await_args.kwargs, rows


async def test_a_close_proposal_is_recorded_shown_and_carries_the_button(db) -> None:
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    sent, rows = await _trigger(db, decision, _review("close"))
    (row,) = rows
    assert (row.proposal, row.shown, row.suppressed, row.policy_action) == (
        "close",
        True,
        None,
        "assign",
    )
    assert row.review_id is not None and row.con_id == 3
    (button,) = sent["reply_markup"].inline_keyboard[0]
    assert button.callback_data == f"close_short:3:x1:{row.id}"
    assert "Claude proposes: close now" in sent["text"]


async def test_a_hold_against_a_pending_roll_points_at_reject(db) -> None:
    decision = RollDecision(action="roll", reason="credit_roll", detail="Roll it.")
    sent, rows = await _trigger(db, decision, _review("hold"), approval_id=77)
    (row,) = rows
    assert (row.proposal, row.shown) == ("hold", True)
    assert "tap Reject to keep the short" in sent["text"]
    buttons = sent["reply_markup"].inline_keyboard
    assert [b.callback_data for b in buttons[0]] == ["approve:77", "reject:77"]
    assert len(buttons) == 1  # a hold adds no button of its own


async def test_an_auto_approved_roll_records_but_shows_nothing(db) -> None:
    from src.storage.db import session_scope

    with session_scope() as s:
        a = ApprovalRow(candidate_id="r1", status=ApprovalStatus.APPROVED, chat_id="1")
        s.add(a)
        s.flush()
        approval_id = a.id
    decision = RollDecision(action="roll", reason="credit_roll", detail="Roll it.")
    sent, rows = await _trigger(db, decision, _review("hold"), approval_id=approval_id)
    (row,) = rows
    assert (row.proposal, row.shown, row.suppressed) == ("hold", False, "no_tap")
    assert "Claude would let it assign" not in sent["text"]
    assert sent["reply_markup"] is None


async def test_ollama_never_proposes(db) -> None:
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    sent, rows = await _trigger(db, decision, _review("close"), backend="ollama")
    (row,) = rows
    assert (row.shown, row.suppressed) == (False, "ollama")
    assert sent["reply_markup"] is None and "Claude proposes" not in sent["text"]


async def test_a_review_with_no_valid_evidence_proposes_nothing_shown(db) -> None:
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    sent, rows = await _trigger(db, decision, _review("close", evidence=()))
    assert [(r.shown, r.suppressed) for r in rows] == [(False, "ungrounded")]
    assert "Claude proposes" not in sent["text"]


async def test_agreement_records_no_proposal(db) -> None:
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    _sent, rows = await _trigger(db, decision, _review("hold"))
    assert rows == []


def _ctx():
    """A tap context whose ``application.create_task`` really schedules the close (the Close tap
    hands the close to a task, audit A3-F10); ``await _settle(ctx)`` waits for it."""
    import asyncio

    ctx = MagicMock()
    ctx.bot_data = {"ib_exec": MagicMock(), "ib_scan": MagicMock()}
    ctx.tasks = []
    ctx.application.create_task = lambda coro, **kw: ctx.tasks.append(asyncio.ensure_future(coro))
    return ctx


async def _settle(ctx) -> None:
    import asyncio

    await asyncio.gather(*ctx.tasks)


def _seed(db, **over) -> int:
    fields = dict(
        day=__import__("datetime").date.today(),
        position_symbol="GOOGL x",
        con_id=4242,
        policy_action="assign",
        proposal="close",
        shown=True,
    )
    fields.update(over)
    with db() as s:
        row = X1ProposalRow(**fields)
        s.add(row)
        s.flush()
        return row.id


async def test_a_tap_closes_through_close_short_position(db) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    result = MagicMock(status="filled", filled_qty=2.0, avg_price=6.10, detail=None)
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch(
            "src.execution.position_manager.close_short_position",
            new=AsyncMock(return_value=result),
        ) as close,
    ):
        ctx = _ctx()
        await svc.handle_close_short(_update(f"close_short:4242:x1:{pid}"), ctx)
        await _settle(ctx)
    assert close.await_args.kwargs["reason"] is CloseReason.DEFENSIVE
    assert close.await_args.kwargs["note"] == f"x1:{pid}"
    with db() as s:
        row = s.get(X1ProposalRow, pid)
        assert row.result == "filled" and row.tapped_at is not None


async def test_a_tap_on_a_closed_short_records_not_open(db) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    upd = _update(f"close_short:999:x1:{pid}")
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.position_manager.close_short_position", new=AsyncMock()) as close,
    ):
        await svc.handle_close_short(upd, _ctx())
    close.assert_not_awaited()
    assert "no longer open" in upd.callback_query.edit_message_text.await_args.args[0]
    with db() as s:
        row = s.get(X1ProposalRow, pid)
        assert row.result == "not_open" and row.tapped_at is not None


async def test_a_tap_with_no_quote_records_no_quote(db) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(None, None))),
        patch("src.execution.position_manager.close_short_position", new=AsyncMock()) as close,
    ):
        await svc.handle_close_short(_update(f"close_short:4242:x1:{pid}"), _ctx())
    close.assert_not_awaited()
    with db() as s:
        assert s.get(X1ProposalRow, pid).result == "no_quote"


async def test_an_old_callback_without_suffix_still_works(db) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    result = MagicMock(status="filled", filled_qty=2.0, avg_price=6.10, detail=None)
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch(
            "src.execution.position_manager.close_short_position",
            new=AsyncMock(return_value=result),
        ) as close,
    ):
        ctx = _ctx()
        await svc.handle_close_short(_update("close_short:4242"), ctx)
        await _settle(ctx)
    assert close.await_args.kwargs["reason"] is CloseReason.DEFENSIVE
    assert close.await_args.kwargs["note"] == ""
    with db() as s:
        assert s.get(X1ProposalRow, pid).result is None  # an unrelated proposal is untouched


async def test_an_unauthorized_tap_marks_nothing(db) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    with (
        patch.object(svc, "_is_authorized", return_value=False),
        patch("src.execution.position_manager.close_short_position", new=AsyncMock()) as close,
    ):
        await svc.handle_close_short(_update(f"close_short:4242:x1:{pid}"), _ctx())
    close.assert_not_awaited()
    with db() as s:
        assert s.get(X1ProposalRow, pid).tapped_at is None


# ---- C1: X1 and a roll can never both buy back the same short ---------------------------------


def _pending_roll_for_4242(db, status=ApprovalStatus.PENDING) -> int:
    with db() as s:
        a = ApprovalRow(
            candidate_id="roll-1",
            status=status,
            chat_id="1",
            snapshot={"strategy": "roll", "underlying": "GOOGL", "roll_from": {"con_id": 4242}},
        )
        s.add(a)
        s.flush()
        return a.id


@pytest.mark.parametrize("data_suffix", [":x1:{pid}", ""])
async def test_a_close_tap_is_refused_while_a_roll_is_pending(db, data_suffix) -> None:
    from src.notify import approval_service as svc

    pid = _seed(db)
    _pending_roll_for_4242(db)
    upd = _update("close_short:4242" + data_suffix.format(pid=pid))
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch("src.execution.position_manager.close_short_position", new=AsyncMock()) as close,
    ):
        await svc.handle_close_short(upd, _ctx())
    close.assert_not_awaited()
    assert "roll" in upd.callback_query.edit_message_text.await_args.args[0].lower()
    with db() as s:
        row = s.get(X1ProposalRow, pid)
        if data_suffix:
            assert row.result == "roll_pending" and row.tapped_at is not None
        else:
            assert row.result is None


async def test_a_roll_order_already_working_also_blocks_the_close_tap(db) -> None:
    from src.common.schemas import OrderState
    from src.notify import approval_service as svc
    from src.storage.models import OrderRow

    pid = _seed(db)
    with db() as s:
        s.add(
            OrderRow(
                candidate_id="new-leg-candidate",
                approval_id=None,
                state=OrderState.SUBMITTED,
                is_live=False,
                detail="roll combo",
                snapshot={"strategy": "roll", "roll_from": {"con_id": 4242}},
            )
        )
    with (
        patch.object(svc, "_is_authorized", return_value=True),
        patch("src.ibkr.portfolio.get_positions", return_value=[_card_pos()]),
        patch("src.execution.profit_take._quote_short", new=AsyncMock(return_value=(6.0, 6.2))),
        patch("src.execution.position_manager.close_short_position", new=AsyncMock()) as close,
    ):
        await svc.handle_close_short(_update(f"close_short:4242:x1:{pid}"), _ctx())
    close.assert_not_awaited()
    with db() as s:
        assert s.get(X1ProposalRow, pid).result == "roll_pending"


async def test_an_auto_queued_roll_card_shows_no_x1_button(db) -> None:
    from src.storage.db import session_scope

    with session_scope() as s:
        a = ApprovalRow(candidate_id="r1", status=ApprovalStatus.APPROVED, chat_id="1")
        s.add(a)
        s.flush()
        approval_id = a.id
    decision = RollDecision(action="roll", reason="credit_roll", detail="Roll it.")
    sent, rows = await _trigger(db, decision, _review("close"), approval_id=approval_id)
    (row,) = rows
    assert (row.proposal, row.shown, row.suppressed) == ("close", False, "roll_queued")
    assert sent["reply_markup"] is None and "Claude proposes" not in sent["text"]


async def test_with_the_fact_layer_off_the_evidence_is_unchecked_and_x1_stays_hidden(db) -> None:
    """Review M1: evidence is filtered against the shown fact ids only when the layer is on, so with
    it off an invented id must not count as grounding."""
    decision = RollDecision(action="assign", reason="net_below_floor", detail="Let it assign.")
    sent, rows = await _trigger(db, decision, _review("close", evidence=("BK99",)), facts=False)
    assert [(r.shown, r.suppressed) for r in rows] == [(False, "ungrounded")]
    assert sent["reply_markup"] is None and "Claude proposes" not in sent["text"]
