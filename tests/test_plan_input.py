"""Mastermind B2 Task 6: the plan's cap as the second input to the claude_cut clamp (spec §10.1,
D1). CSP only; ``min(det, review_cut, plan_cap)``; a plan cap counts only from the CLI; record-only
while the ``plan_cap`` rung is R0 (shipped); the availability log on every candidate; the breaker
covers both inputs."""

from __future__ import annotations

import json
from datetime import date

import pytest

from src.common.config import get_config
from src.common.market_hours import today_et
from src.common.plan_view import PlanCap
from src.common.schemas import OrderState, TradeCandidate
from src.engine.regime_limits import claude_cut
from src.execution import approval
from src.notify import sender
from src.storage import claude_rungs
from src.storage.models import OrderRow, PlanCapRecordRow
from src.storage.system_settings import get_setting
from tests.test_claude_cut import _cc, _csp, _Harness, _review


@pytest.mark.parametrize(
    ("suggested", "backend", "plan_cap", "plan_backend", "expected"),
    [
        (None, None, None, None, 10),  # neither input: the deterministic size
        (3, "cli", None, None, 3),  # the review alone, as before
        (None, None, 4, "cli", 4),  # the plan alone
        (3, "cli", 5, "cli", 3),  # min of the three
        (6, "cli", 2, "cli", 2),
        (None, None, 0, "cli", 0),  # no_adds
        (None, None, 4, "ollama", 10),  # a plan cap counts only from the CLI
        (None, None, 4, None, 10),
        (None, None, 15, "cli", 10),  # above the card changes nothing
        (None, None, -1, "cli", 10),  # malformed: ignored
        (None, None, True, "cli", 10),  # a bool is not a count
        (None, None, 2.0, "cli", 10),  # a float is not a count
        (12, "cli", 4, "cli", 4),  # an out-of-range review is ignored, the plan still counts
    ],
)
def test_the_clamp_takes_the_minimum_of_the_valid_inputs(
    suggested, backend, plan_cap, plan_backend, expected
) -> None:
    got = claude_cut(10, suggested, backend, plan_cap=plan_cap, plan_backend=plan_backend)
    assert got == expected


def test_the_one_and_three_argument_forms_are_unchanged() -> None:
    assert claude_cut(10, 3, "cli") == 3
    assert claude_cut(10, 3, "ollama") == 10


@pytest.fixture()
def h(db, monkeypatch) -> _Harness:
    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    return _Harness(db, monkeypatch)


def _plan(monkeypatch, caps: dict[str, PlanCap]) -> None:
    monkeypatch.setattr(sender.plan_view, "csp_caps", lambda names, now=None: dict(caps))


def _rungs(monkeypatch, *, cut: bool = True, plan: bool = False) -> None:
    monkeypatch.setattr(
        claude_rungs, "applies", lambda name: {"cut": cut, "plan_cap": plan}.get(name, False)
    )


def _records(h: _Harness) -> list[PlanCapRecordRow]:
    with h.db() as s:
        rows = s.query(PlanCapRecordRow).order_by(PlanCapRecordRow.id).all()
        s.expunge_all()
        return rows


async def test_record_only_by_default_sends_the_full_size_and_logs_the_plan(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=False)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    assert order.snapshot["plan_input"] == "record"
    (rec,) = _records(h)
    assert (rec.plan_stance, rec.plan_cap, rec.plan_room, rec.brief_id) == ("no_adds", 0, 0, 12)
    assert (rec.review_cut, rec.with_plan, rec.plan_attr, rec.review_attr) == (10, 0, 10, 0)
    assert rec.applied is False and rec.why == "rung_r0"
    assert h.actions() == []  # a plan that would have bound is a record, not a sizing action


async def test_applied_no_adds_queues_nothing_and_records_the_cut(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    assert h.orders() == []
    (action,) = h.actions("claude_cut")
    assert (action.deterministic_contracts, action.sent_contracts) == (10, 0)
    assert action.reason.startswith("plan no_adds (brief 12")
    (rec,) = _records(h)
    assert rec.applied is True and rec.with_plan == 0


async def test_the_plan_applies_without_a_review(h, monkeypatch) -> None:
    """The availability case (§10.1): the plan exists before the session; a candidate the
    review never saw is still capped once the plan input applies."""
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 4, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 4
    (rec,) = _records(h)
    assert rec.review_backend is None and rec.review_cut == 10 and rec.with_plan == 4


async def test_hold_is_charged_against_what_the_name_opened_today(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 3, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=2), _csp("c2", contracts=5, strike=60.0)], [])
    sent = [o.snapshot["contracts"] for o in h.orders()]
    assert sent == [2, 1]  # the second lot gets the room the first left
    recs = _records(h)
    assert [r.plan_room for r in recs] == [3, 1]


async def test_attribution_is_plan_first_then_the_review_on_the_remainder(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 5, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 2)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 2
    (rec,) = _records(h)
    assert (rec.plan_attr, rec.review_attr) == (5, 3)


async def test_the_plan_needs_the_cut_rung_too(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, cut=False, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    assert order.snapshot["plan_input"] == "record"


async def test_calls_and_rolls_are_never_capped_or_logged(h, monkeypatch) -> None:
    _plan(monkeypatch, {"AAPL": PlanCap("no_adds", 0, 1), "TQQQ": PlanCap("no_adds", 0, 1)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_cc("cc1"), _csp("r1", roll=True)], [])
    assert all(o.snapshot["contracts"] > 0 for o in h.orders())
    assert all(o.snapshot["plan_input"] == "off" for o in h.orders())
    assert _records(h) == []


async def test_no_plan_today_logs_the_missing_plan_beside_a_review(h, monkeypatch) -> None:
    _plan(monkeypatch, {})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 4)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 4  # the review-only path, as before
    (rec,) = _records(h)  # the availability log's denominator: a reviewed CSP with no plan
    assert (rec.plan_state, rec.review_backend, rec.review_cut, rec.with_plan) == (
        "none",
        "cli",
        4,
        4,
    )


async def test_a_csp_with_neither_input_is_logged_too(h, monkeypatch) -> None:
    _plan(monkeypatch, {})
    await h.queue([_csp("c1", contracts=10)], [])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    (rec,) = _records(h)
    assert rec.plan_state == "none" and rec.review_backend is None and rec.with_plan == 10


async def test_the_breaker_covers_plan_zeroes(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    h.seed_zero_cuts(4)  # four earlier applied zeroes of four reviewed: the breaker is past 50%
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10  # the breaker stops the plan's zero too
    assert h.actions("claude_cut_unapplied")[0].reason.startswith("breaker:")
    assert order.state == OrderState.QUEUED


async def test_an_unreadable_plan_leaves_the_review_cut_alone(h, monkeypatch) -> None:
    def boom(names, now=None):
        raise RuntimeError("disk")

    monkeypatch.setattr(sender.plan_view, "csp_caps", boom)
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 3  # the review's cut, as before B2
    (rec,) = _records(h)
    assert rec.plan_state == "none"


# --------------------------------------------------------------------------- #
# The send-time re-read (src/execution/approval.py::_trim_to_plan)
# --------------------------------------------------------------------------- #


def _order(s, cand, *, state=OrderState.QUEUED) -> OrderRow:
    row = OrderRow(
        candidate_id=cand.candidate_id, state=state, snapshot=cand.model_dump(mode="json")
    )
    s.add(row)
    s.flush()
    return row


def _send_plan(monkeypatch, item: PlanCap | None) -> list[str]:
    calls: list[str] = []

    def fake(symbol, now=None):
        calls.append(symbol)
        return item

    monkeypatch.setattr(approval.plan_view, "csp_cap", fake)
    return calls


def test_send_time_record_leaves_the_order_and_logs_it(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "record"})
    with db() as s:
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, today_et())
        assert (out.contracts, note, row.state) == (5, None, OrderState.QUEUED)
        rec = s.query(PlanCapRecordRow).one()
        assert (rec.phase, rec.with_plan, rec.applied, rec.why) == ("send", 0, False, "rung_r0")


def test_a_record_only_send_says_which_condition_kept_it_so(db, monkeypatch) -> None:
    """Every record-only send read ``rung_r0``, though the paper switch, live mode or a tripped
    breaker may have been the reason frozen on the order."""
    _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    for i, why in enumerate(("breaker", "paper_record_only")):
        cand = _csp(f"w{i}", contracts=5).model_copy(
            update={"plan_input": "record", "plan_input_why": why}
        )
        with db() as s:
            approval._trim_to_plan(s, _order(s, cand), cand, today_et())
            rec = s.query(PlanCapRecordRow).filter_by(candidate_id=f"w{i}").one()
            assert rec.why == why


async def test_the_queue_freezes_why_the_plan_input_is_record_only(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=False)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["plan_input_why"] == "rung_r0"


def test_send_time_apply_charges_the_other_orders_and_trims(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("hold", 3, 9))
    other = _csp("c0", contracts=2)
    cand = _csp("c1", contracts=5, strike=60.0).model_copy(update={"plan_input": "apply"})
    with db() as s:
        _order(s, other, state=OrderState.FILLED)
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, today_et())
        assert out.contracts == 1 and note is not None and "3 -> 1" not in note
        assert row.snapshot["contracts"] == 1
        rec = s.query(PlanCapRecordRow).one()
        assert (rec.plan_room, rec.with_plan, rec.applied) == (1, 1, True)


def test_send_time_apply_zero_cancels_the_order(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "apply"})
    with db() as s:
        row = _order(s, cand)
        out, _ = approval._trim_to_plan(s, row, cand, today_et())
        assert out.contracts == 0 and row.state == OrderState.CANCELLED


def test_send_time_reads_nothing_for_a_tapped_card_a_call_or_a_roll(db, monkeypatch) -> None:
    calls = _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    with db() as s:
        for cand in (
            _csp("c1"),  # plan_input "off": a human-tapped card
            _cc("cc1").model_copy(update={"plan_input": "apply"}),
            _csp("r1", roll=True).model_copy(update={"plan_input": "apply"}),
        ):
            row = _order(s, cand)
            out, note = approval._trim_to_plan(s, row, cand, today_et())
            assert out.contracts == cand.contracts and note is None
    assert calls == []


def test_send_time_unreadable_plan_leaves_the_order(db, monkeypatch) -> None:
    def boom(symbol, now=None):
        raise RuntimeError("disk")

    monkeypatch.setattr(approval.plan_view, "csp_cap", boom)
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "apply"})
    with db() as s:
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, date(2026, 12, 1))
        assert out.contracts == 5 and note is None


# --------------------------------------------------------------------------- #
# What the sender freezes on the order (orchestrator rulings, 2026-11-30)
# --------------------------------------------------------------------------- #


def _send_pass(h: _Harness, monkeypatch, item: PlanCap | None) -> tuple[OrderRow, int, str | None]:
    """The send-time re-read over the one order the sender queued, with *item* as today's plan:
    ``(the order after it, the contracts it would send, its note)``."""
    _send_plan(monkeypatch, item)
    with h.db() as s:
        row = s.query(OrderRow).one()
        cand = TradeCandidate.model_validate(row.snapshot)
        out, note = approval._trim_to_plan(s, row, cand, today_et())
    (order,) = h.orders()
    return order, out.contracts, note


def _assert_untouched(h: _Harness, monkeypatch, contracts: int = 10) -> None:
    order, sent, note = _send_pass(h, monkeypatch, PlanCap("no_adds", 0, 12))
    assert (order.state, order.snapshot["contracts"]) == (OrderState.QUEUED, contracts)
    assert (sent, note) == (contracts, None)
    send = [r for r in _records(h) if r.phase == "send"]
    assert [(r.with_plan, r.applied) for r in send] == [(0, False)]  # logged, never applied


@pytest.mark.parametrize(
    ("block", "is_live"),
    [({}, True), ({"apply_in_paper": False}, False)],
    ids=["live_record_only", "paper_switch_off"],
)
async def test_a_switch_that_records_the_cut_also_records_it_at_send_time(
    h, monkeypatch, block, is_live
) -> None:
    """R-B4: ``cut_applies`` governs the plan's number too, so live record-only and the paper
    switch freeze "record": the send-time pass, which consults neither, must not apply it."""
    monkeypatch.setitem(get_config().risk, "claude_cut", block)
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)], is_live=is_live)
    (order,) = h.orders()
    assert (order.snapshot["contracts"], order.snapshot["plan_input"]) == (10, "record")
    (queued,) = _records(h)
    assert queued.applied is False
    assert queued.why == ("live_record_only" if is_live else "paper_record_only")
    _assert_untouched(h, monkeypatch)


def _unreadable_config() -> None:
    raise ValueError("claude_cut: bad")


@pytest.mark.parametrize(
    ("name", "broken"),
    [("get_claude_cut_cfg", _unreadable_config), ("_load_cut_day", lambda: None)],
    ids=["config", "day_record"],
)
async def test_an_unreadable_cut_config_or_day_record_freezes_record(
    h, monkeypatch, name, broken
) -> None:
    monkeypatch.setattr(sender, name, broken)
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)])
    (order,) = h.orders()
    assert (order.snapshot["contracts"], order.snapshot["plan_input"]) == (10, "record")
    _assert_untouched(h, monkeypatch)


async def test_a_zero_the_breaker_refused_is_not_cancelled_at_send_time(h, monkeypatch) -> None:
    """Spec §10.1: the breaker covers both inputs. A zero refused at queue time stays refused."""
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    h.seed_zero_cuts(4)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["plan_input"] == "record"
    _assert_untouched(h, monkeypatch)
    assert [a.candidate_id for a in h.actions("claude_cut") if a.candidate_id == "c1"] == []


async def test_a_tripped_breaker_freezes_record_on_a_lot_the_plan_does_not_bind(
    h, monkeypatch
) -> None:
    """Every opening CSP is judged, one with no queue-time cut too, and asking raises no alert."""
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 20, 12)})
    _rungs(monkeypatch, plan=True)
    h.seed_zero_cuts(4)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert (order.snapshot["contracts"], order.snapshot["plan_input"]) == (10, "record")
    assert h.actions("claude_cut_unapplied") == []
    assert not any("further cuts" in t.replace("\\", "") for t in h.texts())
    assert json.loads(get_setting("claude_cut_state"))["breaker_alerted"] is False
    _assert_untouched(h, monkeypatch)


@pytest.mark.parametrize(
    ("block", "is_live"),
    [({}, False), ({"apply_live": True}, True)],
    ids=["paper", "live_switched_on"],
)
async def test_where_the_cut_may_apply_the_order_freezes_apply(
    h, monkeypatch, block, is_live
) -> None:
    """A lot the plan does not bind at queue time is still re-read at send time, and an amendment
    since then lowers it."""
    monkeypatch.setitem(get_config().risk, "claude_cut", block)
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 20, 12)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [], is_live=is_live)
    (order,) = h.orders()
    assert (order.snapshot["contracts"], order.snapshot["plan_input"]) == (10, "apply")
    order, sent, note = _send_pass(h, monkeypatch, PlanCap("hold", 4, 13))
    assert (order.state, order.snapshot["contracts"], sent) == (OrderState.QUEUED, 4, 4)
    assert note is not None and "10 -> 4" in note


async def test_a_call_or_a_roll_is_not_charged_against_the_names_cap(h, monkeypatch) -> None:
    """R-B2: the cap counts contracts of new cash-secured puts opened on the name, nothing else
    queued on it in the same batch."""
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 5, 3)})
    _rungs(monkeypatch, plan=True)
    call = _cc("cc1").model_copy(update={"underlying": "TQQQ"})
    roll = _csp("r1", contracts=4, strike=55.0, roll=True)
    await h.queue([call, roll, _csp("c1", contracts=5, strike=60.0)], [])
    assert sorted(o.snapshot["contracts"] for o in h.orders()) == [4, 4, 5]
    (rec,) = _records(h)
    assert (rec.candidate_id, rec.plan_room, rec.with_plan) == ("c1", 5, 5)


@pytest.mark.parametrize(
    ("with_review", "words"),
    [
        (False, "a later cycle had no review and kept the deterministic size"),
        (True, "a later review kept the deterministic size"),
    ],
    ids=["no_review", "review"],
)
def test_a_later_cycle_that_keeps_the_size_says_why(with_review, words) -> None:
    """Review fix F3: with an earlier applied cut row today, the reason must not claim a review
    when there was none."""
    from src.common.config import ClaudeCutCfg

    cand = _csp("c-keep", contracts=10)
    day = sender._CutDay(day=today_et().isoformat(), cut_rows={"c-keep"})
    review = _review("c-keep", 10) if with_review else None
    plan = sender._plan_claude_cut(cand, review, ClaudeCutCfg(), day, is_live=False)
    assert plan is not None and plan.kind == "claude_cut"
    assert plan.reason == words
