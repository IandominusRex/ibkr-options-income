"""Mastermind B2 Task 5: everyone else's read-only window onto the Mastermind (spec §12, R-B8)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.common import brief_view
from src.mastermind import store

# 2026-12-01 is a Tuesday; 22:30Z is its 17:30 ET, when the brief plans Wednesday the 2nd.
D1 = date(2026, 12, 1)
D2 = date(2026, 12, 2)
D3 = date(2026, 12, 3)
EVENING = datetime(2026, 12, 1, 22, 30)  # naive UTC, as the store writes it


@pytest.fixture
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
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


def _brief(
    *,
    day: date = D2,
    kind: str = "brief",
    backend: str = "cli",
    failed: bool = False,
    at: datetime = EVENING,
    **kw: object,
) -> int:
    return _add(
        store.MmBriefRow(
            run_id=1, kind=kind, day=day, backend=backend, failed=failed, created_at=at, **kw
        )
    )


def _item(brief_id: int, symbol: str, stance: str = "hold", lots: int = 1, **kw: object) -> int:
    kw.setdefault("day", D2)
    return _add(
        store.MmPlanItemRow(
            brief_id=brief_id, symbol=symbol, stance=stance, max_new_lots=lots, **kw
        )
    )


def _view(brief_id: int, ref: str, kind: str, pick: str, *, day: date = D1) -> None:
    _add(
        store.MmViewRow(
            brief_id=brief_id,
            day=day,
            kind=kind,
            ref=ref,
            ref_id=7,
            pick=pick,
            reasons=["MK2"],
        )
    )


def _run(day: date, cause: str | None, *, kind: str = "brief", status: str = "missing") -> None:
    _add(store.MmRunRow(kind=kind, day=day, status=status, cause=cause))


def test_latest_window_is_the_newest_cli_brief(mmdb: Path) -> None:
    assert brief_view.latest_window() is None
    _brief(model="opus", effort="high", prompt_hash="aaa", context_version="ctx1")
    later = datetime(2026, 12, 2, 22, 30)
    _brief(backend="ollama", at=later, model="qwen", prompt_hash="bbb")
    _brief(failed=True, at=later, model="opus", prompt_hash="ccc")
    _brief(kind="amend", at=later, model="sonnet", prompt_hash="ddd")  # not a brief
    assert brief_view.latest_window() == {
        "model": "opus",
        "effort": "high",
        "prompt_hash": "aaa",
        "context_version": "ctx1",
    }


def test_day_state_names_the_cause(mmdb: Path) -> None:
    _item(_brief(day=D1), "NVDA", day=D1)
    _brief(day=D2, failed=True)
    _run(D2, "timeout")
    _run(D2, "late", kind="check")  # another kind's cause is not the day's
    _item(_brief(day=date(2026, 12, 4), backend="ollama"), "NVDA", day=date(2026, 12, 4))
    assert brief_view.day_state(D1) == ("plan", None)
    assert brief_view.day_state(D2) == ("missing", "timeout")
    assert brief_view.day_state(D3) == ("missing", "no_plan")
    assert brief_view.day_state(date(2026, 12, 4)) == ("missing", "no_plan")


def test_a_day_an_amendment_planned_is_a_plan_day(mmdb: Path) -> None:
    """The trading path reads an amendment's items, so the day had a plan."""
    _brief(day=D2, failed=True)
    _run(D2, "timeout")
    _item(_brief(day=D2, kind="amend"), "NVDA")
    assert brief_view.day_state(D2) == ("plan", None)


def test_views_belong_to_the_brief_after_the_day(mmdb: Path) -> None:
    b = _brief()  # written 2026-12-01 22:30Z for 2026-12-02
    _view(b, "BL1", "blocked", "deterministic")
    _view(b, "RP1", "repair", "take")
    assert brief_view.views(D1, "blocked") == {"BL1": ("deterministic", ("MK2",), b)}
    assert brief_view.views(D1, "repair") == {"RP1": ("take", ("MK2",), b)}
    assert brief_view.views(D2, "blocked") == {}


def test_brief_for_views_is_that_brief_even_with_no_view(mmdb: Path) -> None:
    b = _brief(model="opus", prompt_version="v1", error=None)
    stamp = brief_view.brief_for_views(D1)
    assert stamp is not None
    assert (stamp.brief_id, stamp.kind, stamp.day) == (b, "brief", D2)
    assert stamp.created_at == datetime(2026, 12, 1, 22, 30, tzinfo=UTC)
    assert (stamp.model, stamp.prompt_version, stamp.backend) == ("opus", "v1", "cli")
    assert (stamp.failed, stamp.error) == (False, None)
    assert brief_view.brief_for_views(D2) is None


def test_the_next_days_brief_is_not_taken_for_a_day_whose_brief_failed(mmdb: Path) -> None:
    _brief(day=D2, failed=True)
    _brief(day=D2, backend="ollama")
    _brief(day=D2, kind="amend", at=datetime(2026, 12, 1, 22, 40))
    next_evening = _brief(day=D3, at=datetime(2026, 12, 2, 22, 30))
    _view(next_evening, "BL1", "blocked", "sent", day=D2)
    assert brief_view.brief_for_views(D1) is None
    assert brief_view.views(D1, "blocked") == {}
    assert brief_view.views(D2, "blocked") == {"BL1": ("sent", ("MK2",), next_evening)}


def test_a_brief_that_finished_after_midnight_still_holds_its_days_views(mmdb: Path) -> None:
    b = _brief(at=datetime(2026, 12, 2, 5, 10))  # 00:10 ET on the 2nd
    _view(b, "BL1", "blocked", "sent")
    assert brief_view.views(D1, "blocked") == {"BL1": ("sent", ("MK2",), b)}


def test_plan_items_carry_their_text_for_the_reviewer(mmdb: Path) -> None:
    b = _brief()
    _item(
        b,
        "NVDA",
        "no_adds",
        0,
        until_day=date(2026, 12, 10),
        until_event="EV2",
        reasons=["EV2", "NM5"],
        falsifier={"fact": "NM4", "direction": "below", "level": 178.2},
        note="Earnings inside the window.",
        created_at=EVENING,
    )
    _item(b, "AMD", "hold", 500, created_at=EVENING)  # as stored: plan_view clamps, not this view
    _item(b, "MSFT", "raise", 1)  # a bad stance is no item
    _item(b, "TSLA", "hold", -1)  # nor a negative count
    _item(_brief(backend="ollama"), "AMD", "no_adds", 0)
    _item(_brief(failed=True), "AMD", "no_adds", 0)
    amd, nvda = brief_view.plan_items(D2, ["nvda", "AMD", "MSFT", "TSLA"])
    assert nvda == brief_view.PlanItemView(
        symbol="NVDA",
        stance="no_adds",
        max_new_lots=0,
        until_day=date(2026, 12, 10),
        until_event="EV2",
        reasons=("EV2", "NM5"),
        falsifier={"fact": "NM4", "direction": "below", "level": 178.2},
        note="Earnings inside the window.",
        brief_id=b,
        created_at=datetime(2026, 12, 1, 22, 30, tzinfo=UTC),
    )
    assert (amd.symbol, amd.stance, amd.max_new_lots, amd.falsifier) == ("AMD", "hold", 500, None)
    assert [i.symbol for i in brief_view.plan_items(D2, ["AMD"])] == ["AMD"]
    assert brief_view.plan_items(D2, []) == []
    assert brief_view.plan_items(D1, ["AMD"]) == []


def test_an_amendment_supersedes_the_briefs_item(mmdb: Path) -> None:
    _item(_brief(), "NVDA", "no_adds", 0)
    a = _brief(kind="amend", at=datetime(2026, 12, 2, 14, 50))
    _item(a, "NVDA", "hold", 2)
    (item,) = brief_view.plan_items(D2, ["NVDA"])
    assert (item.stance, item.max_new_lots, item.brief_id) == ("hold", 2, a)


def test_thesis_is_the_days_brief(mmdb: Path) -> None:
    _brief(thesis="older", regime_read="normal", would_ease=True, at=datetime(2026, 12, 1, 22))
    _brief(thesis="Breadth is thinning.", regime_read="cautious", would_ease=False)
    later = datetime(2026, 12, 2, 14, 50)
    _brief(kind="amend", at=later, thesis="an amendment has no thesis")
    _brief(failed=True, at=later, thesis="failed")
    assert brief_view.thesis(D2) == ("Breadth is thinning.", "cautious", False)
    assert brief_view.thesis(D1) is None
    assert brief_view.falsifiers(D1) == []
    assert brief_view.planned_names(D1) == []
    _brief(day=D3, thesis="no read")
    assert brief_view.thesis(D3) == ("no read", None, None)


def _question(brief_id: int, key: str, resolve_on: date, **kw: object) -> None:
    _add(
        store.MmProbabilityRow(
            brief_id=brief_id,
            key=key,
            symbol="NVDA",
            level=178.2,
            resolve_on=resolve_on,
            market_p=0.61,
            **kw,
        )
    )


def test_questions_are_the_due_ones_of_cli_briefs(mmdb: Path) -> None:
    b = _brief()
    _question(b, "PQ2", date(2026, 12, 9), claude_p=0.4)
    _question(
        b,
        "PQ1",
        date(2026, 12, 8),
        claude_p=0.62,
        outcome=1,
        resolved_at=datetime(2026, 12, 8, 21),
    )
    _question(b, "PQ3", date(2026, 12, 20))
    _question(_brief(backend="ollama"), "PQ4", date(2026, 12, 8))
    first, second = brief_view.questions(date(2026, 12, 9))
    assert first == brief_view.QuestionView(
        brief_id=b,
        key="PQ1",
        symbol="NVDA",
        level=178.2,
        resolve_on=date(2026, 12, 8),
        market_p=0.61,
        claude_p=0.62,
        outcome=1,
        resolved_at=datetime(2026, 12, 8, 21, tzinfo=UTC),
    )
    assert (second.key, second.outcome, second.resolved_at) == ("PQ2", None, None)


def test_hp_letters_and_stances_read_cli_rows(mmdb: Path) -> None:
    b = _brief()
    other = _brief(backend="ollama")
    for brief_id, letter in ((b, "C"), (other, "A")):
        _add(
            store.MmHpLetterRow(
                brief_id=brief_id,
                day=D2,
                menu_id=7,
                letter=letter,
                reasons=["MK2"],
                created_at=EVENING,
            )
        )
        _add(
            store.MmStanceRow(
                brief_id=brief_id, day=D2, stance="add", menu_id=7, letter=letter, reasons=["MK2"]
            )
        )
    assert brief_view.hp_letters(D2) == [
        brief_view.HpLetterView(
            brief_id=b,
            day=D2,
            menu_id=7,
            letter="C",
            reasons=("MK2",),
            falsifier=None,
            created_at=datetime(2026, 12, 1, 22, 30, tzinfo=UTC),
        )
    ]
    assert brief_view.stances(D2) == [
        brief_view.StanceView(
            brief_id=b,
            day=D2,
            stance="add",
            menu_id=7,
            letter="C",
            reasons=("MK2",),
            falsifier=None,
        )
    ]
    assert brief_view.hp_letters(D1) == [] and brief_view.stances(D1) == []


def test_runs_since_a_day(mmdb: Path) -> None:
    _run(D1, "timeout")
    _run(D2, None, status="ok")
    _run(D3, "budget", kind="amend")
    assert brief_view.runs(D2) == [
        brief_view.RunView("brief", D2, "ok", None),
        brief_view.RunView("amend", D3, "missing", "budget"),
    ]


def test_falsifiers_are_the_briefs_then_each_names_newest_item(mmdb: Path) -> None:
    """Task 8: the morning check and yesterday's booleans need the stored falsifiers, each with
    the key of the level fact it cites in the row that stored it."""
    facts = {
        "MK3": ["gex.SPY.put_wall", "SPY put wall", [600.0], True],
        "NM4": ["name.NVDA.support.1", "NVDA support", [95.0], True],
    }
    wall = {"fact": "MK3", "direction": "below", "level": 600.0}
    old = {"fact": "NM4", "direction": "below", "level": 95.0}
    brief = _brief(facts=facts, falsifiers=[wall, "junk", {"fact": "MK3"}])
    _item(brief, "NVDA", falsifier=old)
    _item(brief, "AMD", falsifier=wall)
    _item(brief, "TQQQ")  # no falsifier
    amend = _brief(
        kind="amend",
        at=datetime(2026, 12, 2, 13, 45),
        facts={"NM1": ["name.NVDA.support.2", "NVDA support", [88.0], True]},
        falsifiers=[wall],  # an amendment's are never the thesis
    )
    _item(amend, "NVDA", falsifier={"fact": "NM1", "direction": "above", "level": 88.0})
    assert brief_view.falsifiers(D2) == [
        brief_view.FalsifierView(None, "MK3", "gex.SPY.put_wall", "below", 600.0, brief),
        brief_view.FalsifierView("AMD", "MK3", "gex.SPY.put_wall", "below", 600.0, brief),
        brief_view.FalsifierView("NVDA", "NM1", "name.NVDA.support.2", "above", 88.0, amend),
    ]
    assert brief_view.falsifiers(D3) == []


def test_falsifiers_of_an_ollama_or_failed_brief_are_not_read(mmdb: Path) -> None:
    wall = {"fact": "MK3", "direction": "below", "level": 600.0}
    facts = {"MK3": ["gex.SPY.put_wall", "SPY put wall", [600.0], True]}
    for kw in ({"backend": "ollama"}, {"failed": True}):
        brief = _brief(facts=facts, falsifiers=[wall], **kw)  # type: ignore[arg-type]
        _item(brief, "NVDA", falsifier=wall)
    assert brief_view.falsifiers(D2) == []


def test_planned_names_are_the_days_items(mmdb: Path) -> None:
    """Task 10: a market-wide trigger amends every name in the day's plan."""
    brief = _brief()
    _item(brief, "NVDA")
    _item(brief, "amd")
    amend = _brief(kind="amend", at=datetime(2026, 12, 2, 13, 45))
    _item(amend, "NVDA")
    _item(amend, "TQQQ")
    _item(_brief(backend="ollama"), "PLTR")
    _item(_brief(failed=True), "HIMS")
    assert brief_view.planned_names(D2) == ["AMD", "NVDA", "TQQQ"]
    assert brief_view.planned_names(D3) == []


@pytest.mark.parametrize("content", [None, b"not a database"])
def test_a_missing_or_corrupt_file_reads_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes | None
) -> None:
    path = tmp_path / "bad.db"
    if content is not None:
        path.write_bytes(content)
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    assert brief_view.latest_window() is None
    assert brief_view.day_state(D1) == ("missing", "no_plan")
    assert brief_view.plan_items(D1, ["NVDA"]) == []
    assert brief_view.views(D1, "blocked") == {}
    assert brief_view.brief_for_views(D1) is None
    assert brief_view.thesis(D1) is None
    assert brief_view.questions(D1) == []
    assert brief_view.hp_letters(D1) == []
    assert brief_view.stances(D1) == []
    assert brief_view.runs(D1) == []
    assert path.exists() is (content is not None)  # a read never creates the file


def test_view_picks_are_keyed_by_the_row_they_are_about(mmdb: Path) -> None:
    """Task 14: the episode recorder matches a view to its row by ``ref_id``, not the prompt id."""
    b = _brief()
    _view(b, "BL1", "blocked", "deterministic")  # ref_id 7
    _view(b, "RP1", "repair", "take")
    assert brief_view.view_picks(D1, "blocked") == {7: ("deterministic", b)}
    assert brief_view.view_picks(D1, "repair") == {7: ("take", b)}
    assert brief_view.view_picks(D2, "blocked") == {}


def test_brief_by_id_reads_one_stamp(mmdb: Path) -> None:
    good = _brief(model="opus", prompt_hash="aaa", effort="high", context_version="ctx")
    amend = _brief(kind="amend", model="sonnet")
    failed = _brief(failed=True)
    local = _brief(backend="ollama")
    stamp = brief_view.brief_by_id(good)
    assert stamp is not None
    assert (stamp.brief_id, stamp.kind, stamp.day) == (good, "brief", D2)
    assert (stamp.model, stamp.effort, stamp.prompt_hash, stamp.context_version) == (
        "opus",
        "high",
        "aaa",
        "ctx",
    )
    other = brief_view.brief_by_id(amend)
    assert other is not None and (other.kind, other.model) == ("amend", "sonnet")
    assert brief_view.brief_by_id(failed) is None and brief_view.brief_by_id(local) is None
    assert brief_view.brief_by_id(999) is None


# --- the readers the web plan route needs (Task 17, E3) -----------------------------------------


def test_brief_cost_reads_the_latency_and_cost_of_a_brief(mmdb: Path) -> None:
    assert brief_view.brief_cost(1) is None
    with_cost = _brief(latency_ms=91_000, cost_usd=1.25)
    without = _brief(at=datetime(2026, 12, 2, 22, 31))
    assert brief_view.brief_cost(with_cost) == (91_000, 1.25)
    assert brief_view.brief_cost(without) == (None, None)


def test_plan_brief_is_the_newest_cli_brief_that_did_not_fail(mmdb: Path) -> None:
    assert brief_view.plan_brief(D2) is None
    older = _brief(model="opus")
    later = datetime(2026, 12, 2, 22, 30)
    _brief(failed=True, at=later)
    _brief(backend="ollama", at=later)
    _brief(kind="amend", at=later)
    _brief(day=D3, at=later)
    stamp = brief_view.plan_brief(D2)
    assert stamp is not None and stamp.brief_id == older and stamp.model == "opus"


def test_check_is_the_newest_row_of_the_day(mmdb: Path) -> None:
    assert brief_view.check(D2) is None
    _add(store.MmCheckRow(run_id=1, day=D2, created_at=datetime(2026, 12, 2, 13, 45)))
    newest = _add(
        store.MmCheckRow(
            run_id=2,
            day=D2,
            created_at=datetime(2026, 12, 2, 13, 50),
            flags=[{"symbol": "NVDA", "cause": "gap", "detail": "pre-market 120 against 110"}],
            falsifiers=[{"fact": "LV1", "state": "held"}],
            unmeasured=["news"],
        )
    )
    _add(store.MmCheckRow(run_id=3, day=D3, created_at=datetime(2026, 12, 3, 13, 45)))
    got = brief_view.check(D2)
    assert got is not None and newest
    assert got.flags == (
        {"symbol": "NVDA", "cause": "gap", "detail": "pre-market 120 against 110"},
    )
    assert got.falsifiers == ({"fact": "LV1", "state": "held"},)
    assert got.unmeasured == ("news",)
    assert got.created_at == datetime(2026, 12, 2, 13, 50, tzinfo=UTC)


def test_check_reads_empty_when_the_file_is_unreadable(mmdb: Path) -> None:
    mmdb.write_bytes(b"not a database")
    assert brief_view.check(D2) is None
    assert brief_view.plan_brief(D2) is None
    assert brief_view.brief_cost(1) is None


def test_day_states_gives_each_days_state_and_cause(mmdb: Path) -> None:
    brief = _brief()
    _item(brief, "NVDA")
    _run(D3, "budget")
    assert brief_view.day_states([D1, D2, D3]) == [
        (D1, "missing", "no_plan"),
        (D2, "plan", None),
        (D3, "missing", "budget"),
    ]


def test_latest_run_is_the_newest_run_of_the_kind_with_its_times(mmdb: Path) -> None:
    assert brief_view.latest_run(D2, "brief") is None
    first = datetime(2026, 12, 1, 22, 30)
    second = datetime(2026, 12, 1, 23, 10)
    _add(store.MmRunRow(kind="brief", day=D2, status="missing", cause="error", started_at=first))
    _add(
        store.MmRunRow(
            kind="brief",
            day=D2,
            status="missing",
            cause="usage_limit",
            started_at=second,
            finished_at=second.replace(minute=15),
        )
    )
    _add(store.MmRunRow(kind="amend", day=D2, status="ok", started_at=second.replace(hour=23)))
    _add(store.MmRunRow(kind="brief", day=D3, status="ok", started_at=second))
    run = brief_view.latest_run(D2, "brief")
    assert run == brief_view.RunView(
        "brief",
        D2,
        "missing",
        "usage_limit",
        started_at=second.replace(tzinfo=UTC),
        finished_at=second.replace(minute=15, tzinfo=UTC),
    )
    _add(store.MmRunRow(kind="brief", day=D2, status="running", started_at=second.replace(hour=23)))
    running = brief_view.latest_run(D2, "brief")
    assert running is not None and running.status == "running" and running.finished_at is None


def test_latest_run_reads_none_when_the_store_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(brief_view, "_path", lambda: tmp_path / "absent.db")
    assert brief_view.latest_run(D2, "brief") is None
