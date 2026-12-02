"""Mastermind B2 Task 16: the plan_cap, ease and repair reports, the holdout figures and the
plan_cap rung's demotion, with the operator's rulings of 2026-12-02 on the binding and claim-audit
bars. Pre-registration: ``docs/runs/run-2/preregistration-mastermind-b2.md``."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.claude.eval import episode_report, episodes
from src.claude.eval import episode_stats as stats
from src.claude.eval.episode_report import build_report, render_text, write_report
from src.claude.eval.episode_stats import Episode
from src.claude.eval.episodes import Loaded, PlanLot, plan_lots
from src.common import brief_view
from src.mastermind import store
from src.orchestrator import eod_report
from src.storage import claude_rungs as cr
from src.storage import run_boundary
from src.storage.models import (
    ClaimAuditItemRow,
    ClaimAuditSampleRow,
    ClaudeReviewRow,
    DecisionEpisodeRow,
    OrderRow,
    PlanCapRecordRow,
    ReviewOutcomeRow,
)
from src.storage.system_settings import set_setting
from tests.test_episode_report import _benchmark, _weekdays

ROOT = Path(__file__).resolve().parents[1]
SINCE = date(2026, 12, 1)
UNTIL = date(2027, 3, 31)
BUILT = date(2027, 4, 2)  # the day a patched report is built on
DAY = date(2026, 12, 7)
AT = datetime(2026, 12, 7, 15, 0)  # naive UTC, 10:00 ET
STAMP = {"model": "opus", "effort": "high", "prompt_hash": "p1", "context_version": "c1"}
WINDOW = {**STAMP, "prereg_version": "b2-v1"}


@pytest.fixture(autouse=True)
def _quiet(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: {})
    monkeypatch.setattr(episode_report, "mandate_days", lambda since: [])


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _brief_run(day: date) -> None:
    with store.mastermind_session() as s:
        s.add(store.MmRunRow(kind="brief", day=day, status="ok"))


def _lot(
    *,
    day: date = DAY,
    state: str = "plan",
    det: int = 4,
    room: int | None = 1,
    backend: str | None = "cli",
    review_cut: int | None = None,
    shown: bool | None = True,
    why: str | None = None,
) -> PlanLot:
    cut = det if review_cut is None else review_cut
    return PlanLot(
        day=day,
        plan_state=state,
        why=why,
        deterministic=det,
        plan_room=room,
        review_backend=backend,
        review_cut=cut,
        with_plan=cut if room is None else min(cut, room),
        plan_shown=shown,
    )


def _episode(i: int, day: date, per_contract: float, claude: int | None, size: int = 4) -> Episode:
    items = {str(k): (k * per_contract, k * per_contract) for k in range(size + 1)}
    return Episode(
        f"p{i}",
        "entry",
        day.isoformat(),
        day,
        items,
        1_000.0,
        str(size),
        None if claude is None else str(claude),
        str(size // 2),
        "0",
        size,
    )


def _skilled(n_days: int = 70) -> list[Loaded]:
    out: list[Loaded] = []
    for n, day in enumerate(_weekdays(SINCE, UNTIL)[:n_days]):
        for j, v in enumerate((120.0 + n, -150.0 - n)):
            ep = _episode(2 * n + j, day, v, 0 if v < 0 else 4)
            out.append(Loaded(ep, dict(WINDOW), None))
    return out


def _patch(
    monkeypatch, loaded: list[Loaded], lots: list[PlanLot], *, passes: int = 4, first: date = SINCE
) -> None:  # noqa: ANN001
    monkeypatch.setattr(episode_report, "load_all", lambda kind, since, until: loaded)
    monkeypatch.setattr(episode_report, "plan_lots", lambda since, until: lots)
    monkeypatch.setattr(episode_report, "first_brief_day", lambda: first)
    monkeypatch.setattr(episode_report, "today_et", lambda: BUILT)
    monkeypatch.setattr(episode_report, "passing_run", lambda: (passes, BUILT - timedelta(days=5)))


def _lots_over(n_days: int, **kw: object) -> list[PlanLot]:
    return [_lot(day=d, **kw) for d in _weekdays(SINCE, UNTIL)[:n_days]]  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Levers and versions
# --------------------------------------------------------------------------- #


def test_the_levers_their_kinds_and_their_preregistrations() -> None:
    assert episode_report.KINDS == {
        "cut": "entry",
        "exits": "roll",
        "plan_cap": "plan",
        "ease": "blocked",
        "repair": "repair",
    }
    assert episode_report.PREREG_BY_LEVER == {
        "cut": "b1-v1",
        "exits": "b1-v1",
        "plan_cap": "b2-v1",
        "ease": "b2-v1",
        "repair": "b2-v1",
    }


def test_plan_cap_reports_under_b2_v1(db, monkeypatch) -> None:  # noqa: ANN001
    seen: list[str] = []

    def spy(kind, since, until):  # noqa: ANN001, ANN202
        seen.append(kind)
        return []

    monkeypatch.setattr(episode_report, "load_all", spy)
    report = build_report("plan_cap", SINCE, UNTIL, resamples=20)
    assert seen == ["plan"]
    assert report["prereg_version"] == "b2-v1" == cr.LEVERS["plan_cap"].prereg
    assert report["bars_met"] is False
    assert build_report("cut", SINCE, UNTIL, resamples=20)["prereg_version"] == "b1-v1"
    assert "pre-registration b2-v1" in render_text(report)


def test_only_plan_cap_has_the_plan_cap_bars(db) -> None:  # noqa: ANN001
    extra = {"sessions_ge_60", "binds_where_review_did_not", "claim_audit_4_recent_weeks"}
    cut = build_report("cut", SINCE, UNTIL, resamples=10)
    plan = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert extra <= set(plan["bars"]) and not extra & set(cut["bars"])
    assert set(cut["bars"]) <= set(plan["bars"])  # B1's bars on the plan episodes too
    assert "availability" in plan and "availability" not in cut and "grant" not in plan


# --------------------------------------------------------------------------- #
# The plan_cap bars
# --------------------------------------------------------------------------- #


def test_the_plan_cap_bars_need_sixty_sessions_and_a_binding_record(monkeypatch) -> None:  # noqa: ANN001
    _patch(monkeypatch, [], _lots_over(59))
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["sessions"] == 59 and report["bars"]["sessions_ge_60"] is False
    _patch(monkeypatch, [], _lots_over(60) + _lots_over(60))  # two lots a day: still 60
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["sessions"] == 60 and report["bars"]["sessions_ge_60"] is True
    # the plan bound where the review kept the size, on far more than the bar asks
    assert report["bars"]["binds_where_review_did_not"] is True


def test_sessions_count_from_the_first_brief(monkeypatch) -> None:  # noqa: ANN001
    days = _weekdays(SINCE, UNTIL)
    _patch(monkeypatch, [], _lots_over(70), first=days[15])
    assert build_report("plan_cap", SINCE, UNTIL, resamples=10)["sessions"] == 55
    monkeypatch.setattr(episode_report, "first_brief_day", lambda: None)  # never turned on
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["sessions"] == 0 and report["bars"]["sessions_ge_60"] is False


@pytest.mark.parametrize(
    ("lot", "binds"),
    [
        ({"room": 1}, True),  # bound; the review kept the size
        ({"room": 1, "backend": None, "shown": None}, True),  # bound; no review at all
        ({"room": 1, "backend": "ollama", "shown": False}, True),  # a local review never cuts
        ({"room": 1, "review_cut": 2}, False),  # the review cut too: not "where it did not"
        ({"room": 3, "review_cut": 2}, False),  # the review cut further: the plan did not bind
        ({"room": None}, False),  # an "add" item binds nothing
        ({"room": 4}, False),
    ],
)
def test_what_counts_as_binding_where_the_review_did_not(
    monkeypatch, lot: dict, binds: bool
) -> None:  # noqa: ANN001
    _patch(monkeypatch, [], [_lot(**lot)])
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["availability"]["binds_where_review_did_not"] == int(binds)
    assert report["availability"]["binds_where_review_did_not_days"] == int(binds)
    assert report["bars"]["binds_where_review_did_not"] is False  # one put meets nothing


@pytest.mark.parametrize(
    ("puts", "days", "met"),
    [(9, 9, False), (10, 4, False), (40, 4, False), (10, 5, True), (12, 12, True)],
)
def test_the_binding_bar_needs_ten_puts_on_five_days(
    monkeypatch, puts: int, days: int, met: bool
) -> None:  # noqa: ANN001
    on = _weekdays(SINCE, UNTIL)[:days]
    lots = [_lot(day=on[i % days]) for i in range(puts)]
    lots += [_lot(room=1, review_cut=2) for _ in range(30)]  # the review cut these: not counted
    _patch(monkeypatch, [], lots)
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    availability = report["availability"]
    assert availability["binds_where_review_did_not"] == puts
    assert report["bars"]["binds_where_review_did_not"] is met
    assert f"on {puts} put(s) over {availability['binds_where_review_did_not_days']} day(s)" in (
        render_text(report)
    )


def test_the_availability_counts(monkeypatch) -> None:  # noqa: ANN001
    lots = [
        _lot(room=1),
        _lot(room=1, backend=None, shown=None),
        _lot(room=1, review_cut=2),
        _lot(room=None, why="paused"),
        _lot(state="none", room=None),
    ]
    _patch(monkeypatch, [], lots)
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["availability"] == {
        "queue_rows": 5,
        "by_plan_state": {"plan": 4, "none": 1},
        "paused": 1,
        "would_bind": 3,
        "would_bind_with_no_cli_review": 1,
        "binds_where_review_did_not": 2,
        "binds_where_review_did_not_days": 1,
    }
    text = render_text(report)
    assert "would bind on 3 lot(s), 1 of them with no CLI review" in text


# --------------------------------------------------------------------------- #
# The holdout figures (printed to be read; no bar uses them)
# --------------------------------------------------------------------------- #


def test_the_holdout_figures_read_only_restricted_lots_with_a_known_arm(monkeypatch) -> None:  # noqa: ANN001
    """A lot counts when the plan restricted it (room below the card's size), the review was the
    CLI's and its call recorded whether the plan was shown."""
    lots = []
    for shown in (True, False):
        lots += [_lot(room=2, review_cut=1, shown=shown) for _ in range(5)]
        lots += [_lot(room=4, review_cut=4, shown=shown) for _ in range(30)]  # not restricted
        lots += [_lot(room=2, review_cut=3, shown=shown) for _ in range(15)]
    lots += [_lot(room=2, review_cut=3, shown=None) for _ in range(40)]  # arm unknown
    lots += [_lot(room=2, backend="ollama", shown=False) for _ in range(3)]  # not a CLI review
    _patch(monkeypatch, [], lots)
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    holdout = report["holdout"]
    assert holdout["shown"] == {"lots": 20, "review_cut": 20, "share": pytest.approx(1.0)}
    assert holdout["held_out"]["lots"] == 20
    assert set(holdout) == {"shown", "held_out"}  # figures only, no verdict


def test_the_holdout_figures_cannot_meet_the_binding_bar(monkeypatch) -> None:  # noqa: ANN001
    # the review cut every restricted lot, as far or further than the plan, shown or not: the
    # plan's cap never took a contract, so nothing may read it as adding something
    lots = [_lot(room=3, review_cut=2, shown=shown) for shown in (True, False) for _ in range(20)]
    _patch(monkeypatch, [], lots)
    report = build_report("plan_cap", SINCE, UNTIL, resamples=10)
    assert report["availability"]["would_bind"] == 0
    assert report["bars"]["binds_where_review_did_not"] is False
    text = render_text(report)
    assert "shown 20 of 20 (100%)" in text and "held out 20 of 20 (100%)" in text
    assert "no bar uses it" in text and "ignoring the plan" not in text


# --------------------------------------------------------------------------- #
# The lots as stored: the arm of the review each one read
# --------------------------------------------------------------------------- #


def _outcome(db, shown: bool | None) -> int:  # noqa: ANN001
    with db() as s:
        row = ReviewOutcomeRow(
            kind="review",
            ref="r",
            backend="cli",
            model="sonnet",
            effort="default",
            prompt_version="v",
            prompt_hash="h",
            context_version="c",
            plan_shown=shown,
            plan_brief_id=1,
        )
        s.add(row)
        s.flush()
        return row.id


def _review(db, cid: str, outcome_id: int | None, *, at: datetime, backend: str = "cli") -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            ClaudeReviewRow(
                candidate_id=cid,
                priority=1,
                recommendation="sell",
                payload={},
                backend=backend,
                outcome_id=outcome_id,
                created_at=at,
            )
        )


def _order(db, cid: str, *, at: datetime, state: str = "queued") -> None:  # noqa: ANN001
    with db() as s:
        s.add(OrderRow(candidate_id=cid, state=state, approval_id=None, created_at=at))


def _queue_row(db, cid: str, *, day: date = DAY, phase: str = "queue") -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            PlanCapRecordRow(
                day=day,
                phase=phase,
                candidate_id=cid,
                underlying="XYZ",
                deterministic=4,
                plan_state="plan",
                plan_stance="hold",
                plan_cap=1,
                plan_room=1,
                brief_id=1,
                review_backend="cli",
                review_cut=4,
                with_plan=1,
            )
        )


def test_a_lot_is_in_the_arm_of_the_review_it_read(db) -> None:  # noqa: ANN001
    held, shown = _outcome(db, False), _outcome(db, True)
    for cid in ("queued", "open", "cancelled"):
        _queue_row(db, cid)
    _queue_row(db, "queued", phase="send")  # a send-time row is no lot
    # queued: the review at queue time was held out; a later scan's review was shown the plan
    _review(db, "queued", held, at=AT)
    _order(db, "queued", at=AT + timedelta(seconds=5))
    _review(db, "queued", shown, at=AT + timedelta(minutes=15))
    # never queued: the newest review of the day
    _review(db, "open", held, at=AT)
    _review(db, "open", shown, at=AT + timedelta(minutes=15))
    _review(db, "open", held, at=AT + timedelta(days=1))  # another day's
    # an order that was cancelled does not fix the review
    _review(db, "cancelled", held, at=AT)
    _order(db, "cancelled", at=AT + timedelta(seconds=5), state="cancelled")
    _review(db, "cancelled", shown, at=AT + timedelta(minutes=15))
    lots = plan_lots(DAY, DAY)
    assert [x.plan_shown for x in lots] == [False, True, True]
    assert lots[0] == PlanLot(DAY, "plan", None, 4, 1, "cli", 4, 1, False)


def test_a_lot_with_no_cli_review_row_has_no_arm(db) -> None:  # noqa: ANN001
    _queue_row(db, "none")
    _queue_row(db, "local")
    _queue_row(db, "unstamped")
    _review(db, "local", _outcome(db, False), at=AT, backend="ollama")
    _review(db, "unstamped", None, at=AT)
    assert [x.plan_shown for x in plan_lots(DAY, DAY)] == [None, None, None]


def test_the_first_brief_day(db, mm) -> None:  # noqa: ANN001
    assert episodes.first_brief_day() is None
    with store.mastermind_session() as s:
        s.add(store.MmRunRow(kind="check", day=date(2026, 12, 1), status="ok"))
    _brief_run(date(2026, 12, 9))
    _brief_run(date(2026, 12, 4))
    assert episodes.first_brief_day() == date(2026, 12, 4)


def test_the_claim_audit_bar_needs_four_passing_weeks_that_are_recent(db, monkeypatch) -> None:  # noqa: ANN001
    def week(iso: str, verdict: str = "supported") -> None:
        with db() as s:
            sample = ClaimAuditSampleRow(week=iso, outcome_id=int(iso[-2:]), packet_path="x")
            s.add(sample)
            s.flush()
            for n in range(8):
                s.add(
                    ClaimAuditItemRow(
                        sample_id=sample.id, n=n, claim="c", verdict=verdict, auditor="me"
                    )
                )

    def built_on(day: date) -> dict:
        monkeypatch.setattr(episode_report, "today_et", lambda: day)
        return build_report("plan_cap", SINCE, UNTIL, resamples=10)

    for iso in ("2026-W50", "2026-W51", "2026-W52"):
        week(iso)
    report = built_on(date(2027, 1, 4))
    assert report["claim_audit_passes"] == 3
    assert report["bars"]["claim_audit_4_recent_weeks"] is False
    week("2026-W53")  # ends Sunday 2027-01-03
    report = built_on(date(2027, 1, 4))
    assert report["claim_audit_passes"] == 4
    assert report["claim_audit_newest_week_end"] == "2027-01-03"
    assert report["bars"]["claim_audit_4_recent_weeks"] is True
    assert "the newest ended 2027-01-03" in render_text(report)
    assert built_on(date(2027, 1, 24))["bars"]["claim_audit_4_recent_weeks"] is True  # 21 days
    assert built_on(date(2027, 1, 25))["bars"]["claim_audit_4_recent_weeks"] is False  # 22


def test_a_record_that_meets_every_bar_can_be_signed_off(db, monkeypatch, tmp_path) -> None:  # noqa: ANN001
    _patch(monkeypatch, _skilled(), _lots_over(60))
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: _benchmark())
    report = build_report("plan_cap", SINCE, UNTIL, resamples=300)
    assert report["bars"] == dict.fromkeys(report["bars"], True), report["bars"]
    assert report["bars_met"] is True and report["window"] == WINDOW
    path, _ = write_report(report, tmp_path)
    cr.sign_off("plan_cap", path, signed_by="operator")
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (True, ()))
    monkeypatch.setattr(brief_view, "latest_window", lambda: dict(STAMP))
    assert cr.claude_rung_blockers("plan_cap", "R1") == []


# --------------------------------------------------------------------------- #
# ease and repair: records only
# --------------------------------------------------------------------------- #


def _two_way(
    kind: str, i: int, day: date, other: float, pick: str, *, base: str, alt: str
) -> Episode:
    items = {base: (0.0, 0.0), alt: (other, 2 * other)}
    dumb = base
    skip = base if kind == "blocked" else alt
    return Episode(f"{kind}{i}", kind, day.isoformat(), day, items, 0.0, base, pick, dumb, skip, 1)  # type: ignore[arg-type]


def _record(kind: str, base: str, alt: str) -> list[Loaded]:
    out: list[Loaded] = []
    for n, day in enumerate(_weekdays(SINCE, UNTIL)[:70]):
        for j, other in enumerate((100.0, -100.0)):
            pick = alt if other > 0 else base  # a perfect picker
            out.append(
                Loaded(
                    _two_way(kind, 2 * n + j, day, other, pick, base=base, alt=alt),
                    dict(WINDOW),
                    None,
                )
            )
    out.append(Loaded(_two_way(kind, 999, SINCE, 5.0, None, base=base, alt=alt), {}, "omitted"))  # type: ignore[arg-type]
    return out


@pytest.mark.parametrize(
    ("lever", "kind", "base", "alt", "grant"),
    [
        ("ease", "blocked", "sent", "deterministic", "never (D9)"),
        ("repair", "repair", "take", "skip", "tap-only (P10)"),
    ],
)
def test_ease_and_repair_can_never_meet_their_bars(
    monkeypatch, tmp_path, lever: str, kind: str, base: str, alt: str, grant: str
) -> None:  # noqa: ANN001
    loaded = _record(kind, base, alt)
    monkeypatch.setattr(episode_report, "load_all", lambda k, since, until: loaded)
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: _benchmark())
    report = build_report(lever, SINCE, UNTIL, resamples=200)  # type: ignore[arg-type]
    assert (report["grant"], report["bars"], report["bars_met"]) == (grant, {}, False)
    assert report["prereg_version"] == "b2-v1"
    assert (report["episodes"], report["scored"]) == (141, 140)
    assert report["missing_by_cause"] == {"omitted": 1}
    # no risk-unit-days: the lever metric and its edges read n/a
    assert all(v is None for m in report["metric"].values() for v in m.values())
    assert all(e["point"] is None and e["lower"] is None for e in report["edges"].values())
    assert set(report["dollars"]) == {"claude", "baseline", "placebo", "dumb", "skip"}
    assert report["dollars"]["claude"] == {"rules": 7000.0, "expiry": 14000.0}
    assert report["dollars"]["baseline"] == {"rules": 0.0, "expiry": 0.0}
    # the matched placebo departs from the baseline as often as Claude (half the time)
    assert report["dollars"]["placebo"] == {"rules": 0.0, "expiry": 0.0}
    assert report["picks"] == {alt: 70, base: 70}
    text = render_text(report)
    assert f"grant: {grant}" in text and "bars_met: false" in text
    assert "claude" in text and "+7000" in text
    path, _ = write_report(report, tmp_path)
    if lever == "repair":  # a rung of that name exists under b1-v1: the report cannot sign it
        with pytest.raises(ValueError):
            cr.sign_off(lever, path, signed_by="operator")


def test_the_placebo_of_a_two_item_menu_departs_as_often_as_claude() -> None:
    day = SINCE
    eps = [
        _two_way("blocked", 1, day, 100.0, "deterministic", base="sent", alt="deterministic"),
        _two_way("blocked", 2, day, 100.0, "sent", base="sent", alt="deterministic"),
        _two_way("blocked", 3, day, 100.0, "sent", base="sent", alt="deterministic"),
        _two_way("blocked", 4, day, 100.0, "sent", base="sent", alt="deterministic"),
    ]
    assert stats.total(eps, "placebo", "rules") == pytest.approx(100.0)  # 1 in 4 of 4 x $100
    assert stats.total(eps, "claude", "rules") == pytest.approx(100.0)


def test_an_empty_ease_record_renders(db) -> None:  # noqa: ANN001
    for lever in ("ease", "repair"):
        report = build_report(lever, SINCE, UNTIL, resamples=10)  # type: ignore[arg-type]
        assert report["picks"] == {} and report["bars_met"] is False
        assert "bars_met: false" in render_text(report)


@pytest.mark.parametrize("lever", ["cut", "exits", "plan_cap", "ease", "repair"])
def test_the_cli_runs_every_lever(db, tmp_path, capsys, lever: str) -> None:  # noqa: ANN001
    from scripts import episode_report as cli

    assert cli.main(["--lever", lever, "--out-dir", str(tmp_path / "r")]) == 0
    assert f"lever {lever}" in capsys.readouterr().out


def test_the_api_lever_list_equals_kinds() -> None:
    import src.api.routers.claude_context as cc

    assert tuple(episode_report.KINDS) == cc._EPISODE_LEVERS


# --------------------------------------------------------------------------- #
# Demotion of the plan_cap rung (P4)
# --------------------------------------------------------------------------- #


@pytest.fixture()
def notices(monkeypatch) -> list[str]:  # noqa: ANN001
    sent: list[str] = []

    async def fake(text: str, *, thread: str = "account") -> bool:
        sent.append(text)
        return True

    import src.notify.notices as notices_mod

    monkeypatch.setattr(notices_mod, "send_notice", fake)
    return sent


TODAY = date(2027, 3, 31)


def _seed_plan(db, n: int, *, baseline_value: float = 200.0, applied: bool = True) -> None:  # noqa: ANN001
    """One resolved plan episode on its own ET day: the baseline sends 2 contracts and earns
    *baseline_value*; the plan's cap of 0 earns nothing."""
    day = date(2026, 12, 1) + timedelta(days=n)
    with db() as s:
        s.add(
            DecisionEpisodeRow(
                episode_key=f"plan:c{n}:{day.isoformat()}",
                kind="plan",
                run=2,
                day=day,
                cluster=day.isoformat(),
                underlying="XYZ",
                ref=f"c{n}",
                baseline="2",
                claude_pick="0",
                dumb_pick="2",
                skip_pick="0",
                size=2,
                inputs={"applied": applied},
                window=dict(WINDOW),
                menu={"0": [0.0, 0.0], "1": [baseline_value / 2] * 2, "2": [baseline_value] * 2},
                ru=10.0,
                resolved_at=datetime(2026, 12, 1),
            )
        )


def _granted() -> None:
    run_boundary.mark_boundary(2, datetime(2026, 11, 18, 18, 53, tzinfo=UTC), 588_867.0, "x")
    set_setting("claude_rung:plan_cap", json.dumps({"rung": "R1", "set_at": None}))


async def test_a_plan_cap_rung_is_demoted_by_the_posterior_rule(db, notices) -> None:  # noqa: ANN001
    _granted()
    for n in range(25):
        _seed_plan(db, n, applied=False)  # recorded only: the tail rule cannot be what fires
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["plan_cap"]
    state = cr.get_rung("plan_cap")
    assert (state.rung, state.source) == ("R0", "posterior")
    assert cr.get_rung("cut").rung == "R1"  # the plan's record never demotes the cut
    (text,) = notices
    assert "plan_cap" in text and "25 clusters" in text


async def test_a_plan_cap_rung_is_demoted_by_the_tail_rule(db, notices) -> None:  # noqa: ANN001
    _granted()
    _seed_plan(db, 0, baseline_value=3_000.0)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == ["plan_cap"]
    assert cr.get_rung("plan_cap").source == "tail"
    (text,) = notices
    assert "plan_cap" in text and "$3,000" in text


async def test_a_short_plan_record_demotes_nothing(db, notices) -> None:  # noqa: ANN001
    _granted()
    for n in range(19):
        _seed_plan(db, n, baseline_value=100.0, applied=False)  # under twenty clusters
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("plan_cap").rung == "R1" and notices == []


async def test_a_shadow_plan_cap_is_left_alone(db, notices) -> None:  # noqa: ANN001
    run_boundary.mark_boundary(2, datetime(2026, 11, 18, 18, 53, tzinfo=UTC), 588_867.0, "x")
    _seed_plan(db, 0, baseline_value=3_000.0)
    assert await eod_report._demote_rungs_from_the_record(TODAY) == []
    assert cr.get_rung("plan_cap").source == "shipped"


# --------------------------------------------------------------------------- #
# The pre-registration file says what the code does
# --------------------------------------------------------------------------- #

PREREG = ROOT / "docs" / "runs" / "run-2" / "preregistration-mastermind-b2.md"


def test_the_preregistration_has_its_sections_in_order() -> None:
    import re

    text = PREREG.read_text(encoding="utf-8")
    b1 = (PREREG.parent / "preregistration-mastermind-b1.md").read_text(encoding="utf-8")
    heads = re.findall(r"^## (\d+)\. ", text, flags=re.M)
    assert heads == [str(n) for n in range(1, 16)]
    assert len(re.findall(r"^## (\d+)\. ", b1, flags=re.M)) == 14
    assert "b2-v1" in text and "Filled by Mastermind B2 Task 24" in text
    assert "To be filled" not in text


def test_the_preregistrations_numbers_are_the_codes() -> None:
    from src.claude.eval import episode_stats
    from src.common.config import get_claude_cut_cfg, get_config
    from src.mastermind import questions
    from src.storage import claim_audits

    text = " ".join(PREREG.read_text(encoding="utf-8").split())
    cfg = get_config()
    for phrase in (
        f"at least {episode_report.MIN_SCORED} scored",
        f"at least {episode_report.MIN_PLAN_SESSIONS} sessions",
        f"{episode_stats.RESAMPLES:,} resamples",
        f"seed {episode_stats.SEED}",
        f"{cfg.mastermind.holdout_pct}%",
        f"at least {episode_report.MIN_BINDING_LOTS} puts",
        f"at least {episode_report.MIN_BINDING_DAYS} different days",
        f"{episode_report.AUDIT_WEEKS} consecutive passing weeks",
        f"no more than {episode_report.AUDIT_MAX_AGE_DAYS} days",
        f"at least {claim_audits.MIN_FACTUAL_CLAIMS} factual claims",
        f"${cfg.claude.rungs.tail_demotion_usd:,.0f}",
        f"up to {cfg.mastermind.probability_questions} questions",
        f"{questions.SESSIONS_AHEAD} sessions",
        f"at most {cfg.mastermind.max_new_lots}",
        f"at least {get_claude_cut_cfg().breaker_min} ",
        f"{episode_report.MIN_LEG_SESSIONS} sessions",
        "0.95",
        "20 clusters",
    ):
        assert phrase in text, phrase


def test_the_preregistrations_hp_section_names_the_codes_numbers() -> None:
    """Section 15 (HP) says what ``src/hedge/hp_record.py`` and the shipped ``hedge.hp`` terms do."""
    from src.common.config import get_hedge_cfg
    from src.hedge import hp_record

    text = " ".join(PREREG.read_text(encoding="utf-8").split())
    section = text[text.index("## 15. HP") :]
    hp = get_hedge_cfg().hp
    for phrase in (
        f"seed {hp_record.SEED}",
        f"{hp_record.DRAWS:,} draws",
        f"{hp.unit_pct_nlv0}% of NLV0",
        f"at most {hp.bank_max} units are banked",
        f"{hp.open_units_max} open at cost",
        f"{hp.year_buys_max} in any 365 days",
        f"every {hp.accrual_days} days",
        f"at or under {hp.exit_dte} days to expiry",
        f"since the start or the last reset of {hp.breaker_loss_units:g} units",
        "counted from the start or the last reset (the window)",
        "its `sent` and `shadow` decisions",
        "a new window on the reset day",
        "each `shadow` decision is a virtual buy",
        "a leg of a stored HP menu counting as a capture",
        "Python's chase stops at the price at which the contracts cost one unit",
        f"by {hp.breaker_trail_units:g} units over any rolling {hp.breaker_trail_months} months",
        f"VIX {hp_record.STATES[2].lstrip('>=')} or more",
        "0.43 below VIX 15, 0.70 from 15 to 25, 0.20 at 25 or more",
        "bs_fallback",
        "Nothing in this record promotes HP to live",
    ):
        assert phrase in section, phrase
    # nothing after the section header leaves the sixteenth heading behind
    assert section.count("## ") == 1
