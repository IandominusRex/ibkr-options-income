"""Mastermind B2 Task 14: the ``plan`` episodes, and Claude's views on blocked lots and repair
proposals (spec §10.1, §10.5, §7, §11.2; plan rulings R-D2 to R-D4 and the Section D entry ruling
P2). Rows are seeded by hand (no account id anywhere)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from src.claude.eval import episodes
from src.claude.eval import sizing_counterfactual as sc
from src.claude.eval.episodes import (
    PREREG_B2,
    attach_views,
    load_all,
    record_episodes,
    resolve_episodes,
)
from src.common import brief_view
from src.mastermind import store, trading_read
from src.storage import run_boundary
from src.storage.models import (
    DecisionEpisodeRow,
    PlanCapRecordRow,
    RepairProposalRow,
    SizingActionRow,
)
from tests.test_episodes import (
    AT,
    BOUNDARY_AT,
    DAY,
    EXPIRY,
    NOW,
    _entry,
    _flat,
    _review,
    _rows,
    _snapshot,
)

# DAY is Monday 2026-11-23. Its post-close brief runs at 17:30 ET (22:30Z) and plans the 24th;
# the plan the 23rd trades on was written on Friday the 20th at 17:30 ET.
NEXT = date(2026, 11, 24)
FRIDAY_EVENING = datetime(2026, 11, 20, 22, 30)  # naive UTC, as the store writes it
EVENING = datetime(2026, 11, 23, 22, 30)
PLAN_STAMP = {
    "model": "opus",
    "effort": "high",
    "prompt_hash": "p1",
    "context_version": "c1",
}
WINDOW = {**PLAN_STAMP, "prereg_version": "b2-v1"}


@pytest.fixture(autouse=True)
def _record(db, monkeypatch) -> None:  # noqa: ANN001
    """Run 2 marked; the price provider never reached."""
    run_boundary.mark_boundary(2, BOUNDARY_AT, 588_867.0, "Run 1 liquidated")
    monkeypatch.setattr(sc, "_provider_closes", lambda symbol, start, end: {})


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _add(row: object) -> int:
    with store.mastermind_session() as s:
        s.add(row)
        s.flush()
        return int(row.id)  # type: ignore[attr-defined]


def _run(day: date, *, status: str = "ok", cause: str | None = None, kind: str = "brief") -> None:
    _add(store.MmRunRow(kind=kind, day=day, status=status, cause=cause))


def _brief(
    *,
    day: date,
    at: datetime,
    kind: str = "brief",
    failed: bool = False,
    items: tuple[tuple[str, str, int], ...] = (),
) -> int:
    brief_id = _add(
        store.MmBriefRow(run_id=1, kind=kind, day=day, created_at=at, failed=failed, **PLAN_STAMP)
    )
    for symbol, stance, lots in items:
        _add(
            store.MmPlanItemRow(
                brief_id=brief_id, day=day, symbol=symbol, stance=stance, max_new_lots=lots
            )
        )
    return brief_id


def _plan_brief(*items: tuple[str, str, int]) -> int:
    """Friday evening's brief: the plan of DAY."""
    _run(DAY)
    return _brief(day=DAY, at=FRIDAY_EVENING, items=items or (("XYZ", "hold", 3),))


def _queue(  # noqa: ANN001
    db,
    cid: str = "c1",
    *,
    det: int = 10,
    state: str = "plan",
    stance: str | None = "hold",
    room: int | None = 3,
    brief_id: int | None = None,
    review_cut: int | None = None,
    why: str | None = None,
    applied: bool = False,
    phase: str = "queue",
    day: date = DAY,
) -> None:
    with db() as s:
        s.add(
            PlanCapRecordRow(
                day=day,
                phase=phase,
                candidate_id=cid,
                underlying="XYZ",
                deterministic=det,
                plan_state=state,
                plan_stance=stance if state == "plan" else None,
                plan_cap=room,
                plan_room=room,
                brief_id=brief_id,
                review_backend="cli",
                review_cut=det if review_cut is None else review_cut,
                with_plan=det if room is None else min(det, room),
                applied=applied,
                why=why,
            )
        )


def _by_kind(db, kind: str) -> list[DecisionEpisodeRow]:  # noqa: ANN001
    return [r for r in _rows(db) if r.kind == kind]


# --------------------------------------------------------------------------- #
# The plan episode
# --------------------------------------------------------------------------- #


def test_the_prereg_of_the_new_records() -> None:
    assert PREREG_B2 == "b2-v1"


def test_a_plan_episode_picks_the_plan_alone(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _review(db, max_contracts=1)  # the review's cut is not part of the plan's pick
    _queue(db, det=10, room=3, brief_id=brief_id, review_cut=1, applied=True)
    assert record_episodes(DAY) == 2
    (row,) = _by_kind(db, "plan")
    (entry,) = _by_kind(db, "entry")
    assert row.episode_key == f"plan:c1:{DAY.isoformat()}"
    assert (row.baseline, row.claude_pick, row.skip_pick, row.size) == ("10", "3", "0", 10)
    assert entry.claude_pick == "1" and row.dumb_pick == entry.dumb_pick
    assert (row.cluster, row.day, row.underlying, row.ref, row.run) == (
        DAY.isoformat(),
        DAY,
        "XYZ",
        "c1",
        2,
    )
    assert row.missing_cause is None
    assert row.window == WINDOW
    assert row.inputs == {
        **entry.inputs,
        "contracts": 10,
        "plan_room": 3,
        "brief_id": brief_id,
        "applied": True,  # the queue row's own: the plan's part changed what was queued
    }


@pytest.mark.parametrize(("room", "pick"), [(0, "0"), (10, "10"), (25, "10")])
def test_the_pick_stays_on_the_menu(db, mm, room: int, pick: str) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, room=room, brief_id=brief_id)
    record_episodes(DAY)
    assert _by_kind(db, "plan")[0].claude_pick == pick


def test_the_size_is_the_one_the_sender_capped(db, mm) -> None:  # noqa: ANN001
    """A later scan re-saved the card smaller: the plan acted on the queued size."""
    brief_id = _plan_brief()
    _entry(db, contracts=2)
    _queue(db, det=10, room=5, brief_id=brief_id)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.size, row.baseline, row.claude_pick, row.inputs["contracts"]) == (10, "10", "5", 10)


def test_the_plan_episodes_dumb_rule_is_the_entrys_applied_to_its_size(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _snapshot(db, [{"symbol": "XYZ", "position": 100, "sec_type": "STK"}])  # same bet: halve
    _entry(db, contracts=2)
    _queue(db, det=9, room=5, brief_id=brief_id)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert row.dumb_pick == "4"


def test_an_add_item_picks_the_full_size(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief(("XYZ", "add", 0))
    _entry(db, contracts=10)
    _queue(db, stance="add", room=None, brief_id=brief_id)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.claude_pick, row.missing_cause) == ("10", None)


def test_a_paused_lot_is_missing_paused(db, mm) -> None:  # noqa: ANN001
    """P2: held back and never judged against the plan: not an "add" pick of the full size."""
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, room=None, brief_id=brief_id, why="paused")
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.claude_pick, row.missing_cause) == (None, "paused")


def test_a_lot_with_no_item_on_a_plan_day_is_omitted(db, mm) -> None:  # noqa: ANN001
    _plan_brief(("ABC", "hold", 1))
    _entry(db, contracts=10)
    _queue(db, state="none", room=None)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.claude_pick, row.missing_cause) == (None, "omitted")
    assert row.window["prereg_version"] == "b2-v1" and row.window["model"] is None


@pytest.mark.parametrize(
    ("status", "cause", "expected"),
    [
        ("missing", "timeout", "timeout"),
        ("missing", "usage_limit", "usage_limit"),
        ("running", None, "no_plan"),
        (None, None, "no_plan"),
    ],
)
def test_a_day_without_a_plan_is_missing_with_its_cause(  # noqa: ANN001
    db, mm, status: str | None, cause: str | None, expected: str
) -> None:
    if status:
        _run(DAY, status=status, cause=cause)
    _entry(db, contracts=10)
    _queue(db, state="none", room=None)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.claude_pick, row.missing_cause) == (None, expected)


def test_a_pick_whose_brief_cannot_be_read_is_missing(db, mm) -> None:  # noqa: ANN001
    """The pick's window is its brief's stamp; without it the pick cannot be placed in one."""
    _entry(db, contracts=10)
    _queue(db, room=3, brief_id=999)
    record_episodes(DAY)
    (row,) = _by_kind(db, "plan")
    assert (row.claude_pick, row.missing_cause) == (None, "no_plan")


def test_only_queue_rows_with_an_entry_episode_make_one(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, "c1", brief_id=brief_id, phase="send")  # a send-time re-read is no episode
    _queue(db, "unlisted", brief_id=brief_id)  # not in the verdict ledger
    _queue(db, "c1", brief_id=brief_id, day=NEXT)  # another day's row
    assert record_episodes(DAY) == 1
    assert _by_kind(db, "plan") == []


def test_recording_twice_writes_the_plan_episode_once(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, brief_id=brief_id)
    assert record_episodes(DAY) == 2
    assert record_episodes(DAY) == 0


def test_plan_episodes_resolve_like_entries(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, brief_id=brief_id)
    _flat(db, "XYZ", 100.0)
    record_episodes(DAY)
    assert resolve_episodes(NOW) == 2
    (plan,), (entry,) = _by_kind(db, "plan"), _by_kind(db, "entry")
    assert plan.menu == entry.menu and sorted(plan.menu, key=int) == [str(k) for k in range(11)]
    assert plan.ru == pytest.approx(entry.ru) and plan.ru > 0


def test_load_all_reads_plan_as_an_entry_episode(db, mm) -> None:  # noqa: ANN001
    brief_id = _plan_brief()
    _entry(db, contracts=10)
    _queue(db, brief_id=brief_id, applied=True)
    _flat(db, "XYZ", 100.0)
    record_episodes(DAY)
    resolve_episodes(NOW)
    (loaded,) = load_all("plan", DAY, DAY)
    assert (loaded.episode.kind, loaded.episode.size, loaded.episode.claude) == ("entry", 10, "3")
    assert loaded.applied is True and loaded.window == WINDOW
    assert [x.episode.key for x in load_all("entry", DAY, DAY)] == [f"entry:c1:{DAY}"]


# --------------------------------------------------------------------------- #
# Claude's views on blocked lots and repair proposals
# --------------------------------------------------------------------------- #

BEFORE_BRIEF = datetime(2026, 11, 23, 15, 0)  # naive UTC, 10:00 ET
AFTER_BRIEF = datetime(2026, 11, 23, 23, 0)


def _blocked(  # noqa: ANN001
    db,
    *,
    kind: str = "regime_ceiling",
    at: datetime = BEFORE_BRIEF,
    key: str = "c9",
    day: date = DAY,
) -> int:
    with db() as s:
        row = SizingActionRow(
            candidate_id=key,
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
            action_day=day,
            record_key=key,
            created_at=at,
        )
        s.add(row)
        s.flush()
        return row.id


def _repair(  # noqa: ANN001
    db,
    *,
    symbol: str = "XYZ",
    at: datetime = AT,
    decided_at: datetime | None = None,
    day: date = DAY,
) -> int:
    with db() as s:
        row = RepairProposalRow(
            created_at=at,
            day=day,
            kind="trim",
            symbol=symbol,
            s10_before=0.2,
            s10_after=0.1,
            uew_before=0.2,
            uew_after=0.1,
            payload={},
            status="pending" if decided_at is None else "approved",
            decided_at=decided_at,
            shadow_value=80.0,
        )
        s.add(row)
        s.flush()
        return row.id


def _view(brief_id: int, ref_id: int, kind: str, pick: str, *, day: date = DAY) -> None:
    ref = "BL1" if kind == "blocked" else "RP1"
    _add(
        store.MmViewRow(
            brief_id=brief_id, day=day, kind=kind, ref=ref, ref_id=ref_id, pick=pick, reasons=[]
        )
    )


def _evening_brief() -> int:
    """DAY's own post-close brief: it views DAY's lots and proposals and plans the 24th."""
    _run(NEXT)
    return _brief(day=NEXT, at=EVENING)


def test_views_attach_the_next_day_and_never_twice(db, mm) -> None:  # noqa: ANN001
    lot, proposal = _blocked(db), _repair(db)
    assert record_episodes(DAY) == 2
    brief_id = _evening_brief()
    _view(brief_id, lot, "blocked", "deterministic")
    _view(brief_id, proposal, "repair", "skip")
    assert attach_views(NEXT) == 2
    rows = {r.kind: r for r in _rows(db)}
    assert (rows["blocked"].claude_pick, rows["blocked"].missing_cause) == ("deterministic", None)
    assert (rows["repair"].claude_pick, rows["repair"].missing_cause) == ("skip", None)
    assert rows["blocked"].window == WINDOW and rows["repair"].window == WINDOW
    assert attach_views(NEXT) == 0
    assert attach_views(NEXT + timedelta(days=1)) == 0


def test_the_end_of_day_run_attaches_yesterdays_views(db, mm) -> None:  # noqa: ANN001
    lot = _blocked(db)
    record_episodes(DAY)
    _view(_evening_brief(), lot, "blocked", "sent")
    record_episodes(NEXT)
    assert _by_kind(db, "blocked")[0].claude_pick == "sent"


def test_a_view_never_attaches_to_its_own_day_before_the_brief(db, mm) -> None:  # noqa: ANN001
    """The EOD of the viewed day runs before the brief: nothing is attached or relabelled."""
    lot = _blocked(db)
    _run(DAY)  # the Mastermind has run before
    record_episodes(DAY)
    assert attach_views(DAY) == 0
    _view(_evening_brief(), lot, "blocked", "sent")
    assert attach_views(DAY) == 0  # even once the brief exists: DAY is not before DAY
    (row,) = _by_kind(db, "blocked")
    assert (row.claude_pick, row.missing_cause) == (None, "not_asked")


def test_an_omitted_lot_is_missing_omitted(db, mm) -> None:  # noqa: ANN001
    _blocked(db)
    _repair(db)
    record_episodes(DAY)
    _evening_brief()  # a brief that answered neither
    assert attach_views(NEXT) == 2
    assert {r.missing_cause for r in _rows(db)} == {"omitted"}
    assert {r.claude_pick for r in _rows(db)} == {None}


@pytest.mark.parametrize(
    ("status", "cause", "expected"),
    [("missing", "timeout", "timeout"), ("running", None, "no_plan"), (None, None, "no_plan")],
)
def test_a_day_with_no_brief_takes_the_runs_cause(  # noqa: ANN001
    db, mm, status: str | None, cause: str | None, expected: str
) -> None:
    _run(DAY)  # the Mastermind ran for DAY's plan: it exists
    _blocked(db)
    record_episodes(DAY)
    if status:
        _run(NEXT, status=status, cause=cause)
    assert attach_views(NEXT) == 1
    assert _by_kind(db, "blocked")[0].missing_cause == expected


def test_the_missing_cause_is_never_a_later_days(db, mm) -> None:  # noqa: ANN001
    _run(DAY)
    _blocked(db)
    record_episodes(DAY)
    _run(date(2026, 11, 25), status="missing", cause="oversize")  # the next day's brief
    _brief(day=date(2026, 11, 25), at=datetime(2026, 11, 24, 22, 30))
    assert attach_views(date(2026, 11, 27)) == 1
    assert _by_kind(db, "blocked")[0].missing_cause == "no_plan"


def test_lots_the_brief_was_not_shown_stay_not_asked(db, mm) -> None:  # noqa: ANN001
    """The covered-call floor is on no brief menu; a lot made after the brief ran and a proposal
    decided before it were not on this one's."""
    floor = _blocked(db, kind="cc_breakout_floor", key="cc")
    late = _blocked(db, at=AFTER_BRIEF, key="late")
    decided = _repair(db, decided_at=datetime(2026, 11, 23, 21, 30))
    decided_later = _repair(db, symbol="ABC", decided_at=datetime(2026, 11, 24, 15, 0))
    record_episodes(DAY)
    _evening_brief()
    assert attach_views(NEXT) == 1
    causes = {r.ref: r.missing_cause for r in _by_kind(db, "blocked")}
    assert causes == {str(floor): "not_asked", str(late): "not_asked"}
    causes = {r.ref: r.missing_cause for r in _by_kind(db, "repair")}
    assert causes == {str(decided): "not_asked", str(decided_later): "omitted"}


def test_the_unshown_kinds_are_the_ones_the_brief_menu_leaves_out() -> None:
    """The two lists are literal sets in two packages (the Mastermind imports nothing of the
    reasoning layer's eval code); this keeps them in step in both directions (review I-2)."""
    left_out = episodes._UNSHOWN_BLOCKED | episodes._RECORD_ONLY_KINDS
    assert left_out == set(trading_read._NOT_BLOCKED) - episodes._CLAUDE_KINDS
    assert episodes._RECORD_ONLY_KINDS == {"open_iv_flag", "vrp_lane_record"}
    assert not episodes._UNSHOWN_BLOCKED & episodes._RECORD_ONLY_KINDS


def test_record_only_kinds_are_neither_blocked_lots_nor_blocked_episodes(db) -> None:  # noqa: ANN001
    """Review I-2: an open-IV flag and a lane record are records, not lots Python blocked: no
    menu item, no ``blocked`` episode (a withheld lot beside them still is both)."""
    flag = _blocked(db, kind="open_iv_flag", key="flag")
    lane = _blocked(db, kind="vrp_lane_record", key="lane")
    real = _blocked(db, key="real")
    assert [lot.action_id for lot in trading_read.blocked_lots(DAY)] == [real]
    record_episodes(DAY)
    assert [r.ref for r in _by_kind(db, "blocked")] == [str(real)]
    assert str(flag) not in {r.ref for r in _rows(db)} and str(lane) not in {
        r.ref for r in _rows(db)
    }


def test_before_the_mastermind_ran_nothing_changes(db, caplog) -> None:  # noqa: ANN001
    """The shipped state: no mastermind.db. The record reads as it did, with no new warning."""
    _blocked(db)
    _repair(db)
    caplog.set_level(logging.WARNING)
    record_episodes(DAY)
    assert attach_views(NEXT) == 0
    record_episodes(NEXT)
    assert {r.missing_cause for r in _rows(db)} == {"not_asked"}
    assert _by_kind(db, "plan") == []
    assert caplog.records == []


def test_days_before_the_first_brief_stay_not_asked(db, mm) -> None:  # noqa: ANN001
    _blocked(db)
    record_episodes(DAY)
    _run(date(2026, 12, 2))  # the Mastermind was turned on a week later
    assert attach_views(date(2026, 12, 3)) == 0
    assert _by_kind(db, "blocked")[0].missing_cause == "not_asked"


def test_the_first_briefs_own_menu_day_is_counted(db, mm) -> None:  # noqa: ANN001
    _blocked(db)
    record_episodes(DAY)
    _run(NEXT, status="missing", cause="cli_error")  # the very first brief, written on DAY
    assert attach_views(NEXT) == 1
    assert _by_kind(db, "blocked")[0].missing_cause == "cli_error"


# --------------------------------------------------------------------------- #
# Repair proposals are built after the recording step of their own day
# --------------------------------------------------------------------------- #


def test_a_proposal_built_after_the_eod_recorded_is_recorded_the_next_day(db) -> None:  # noqa: ANN001
    """The EOD records episodes before its repair step builds the day's proposals."""
    assert record_episodes(DAY) == 0
    proposal = _repair(db)
    assert record_episodes(NEXT) == 1
    (row,) = _by_kind(db, "repair")
    assert (row.episode_key, row.day, row.cluster) == (
        f"repair:{proposal}:{DAY.isoformat()}",
        DAY,
        DAY.isoformat(),
    )
    assert record_episodes(NEXT) == 0
    assert record_episodes(DAY) == 0
