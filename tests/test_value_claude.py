"""Claude's reads on the value side: acceptance, opinions, the effective verdict, the breaker and
the queue (value book spec §6.7, §8.2, §8.3, §8.5)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

import src.value.store as store
from src.common.config import ValueCfg, get_config
from src.common.value_ai_types import (
    AnalystCall,
    AnalystReply,
    AnalystRequest,
    AnalystResult,
    KillTrigger,
    ListCall,
)
from src.value import claude_verdicts as cv
from src.value.claude_reads import (
    build_request,
    plan_auto_reads,
    queue_read,
    reads_left,
    render_card,
    run_queue,
)
from src.value.claude_valuation import build_menu
from src.value.scorecard import build_scorecard
from src.value.store import (
    ValueClaudeNoteRow,
    ValueClaudeReadRow,
    ValueClaudeVerdictRow,
    ValueEffectiveRow,
    ValueKillTriggerRow,
    ValueReevaluationRow,
    ValueRunRow,
    init_value_db,
    value_session,
)
from src.value.ticker_file import persist
from tests.value_fixtures import financials, inputs

CFG = get_config().value
ON = CFG.model_copy(update={"claude": CFG.claude.model_copy(update={"enabled": True})})
NOW = datetime(2026, 11, 2, 15, 0)  # naive UTC, 10:00 ET
CHEAP = build_scorecard(inputs(close=30.0), CFG)  # deep: Python FV 46.85, READY
DEAR = build_scorecard(inputs(close=40.0), CFG)  # deep: Python WAIT
# Python's deep-value menu for Steady Co (A bear .. E bull): C 28.52, D 50.94 and E 83.09 against
# Python's own 46.85; the old 1.5x cap (70.28) still applies until Task 32.
MENU = {i.letter: i for i in build_menu(CHEAP, "deep_value", CFG.rules).items}  # type: ignore[union-attr]


@pytest.fixture()
def value_db(tmp_path, monkeypatch):
    monkeypatch.setattr(
        store, "_resolve_url", lambda: f"sqlite:///{(tmp_path / 'value.db').as_posix()}"
    )
    store.reset_engine()
    init_value_db()
    yield
    store.reset_engine()


def _file(card, *, universe: str = "trading", rank: float = 0.9) -> None:
    with value_session() as s:
        persist(
            s,
            card,
            universe=universe,
            ranks={"deep_value": rank, "quality_growth": rank},
            filed="deep_value",
            cfg=CFG.ticker_file,
            session_row=False,
        )


def _result(read_id: int, *, verdict="READY", letter="C", backend="cli", **reply):
    return AnalystResult(
        read_id=read_id,
        reply=AnalystReply(
            lists=[ListCall(list_name="deep_value", verdict=verdict, why="w", letter=letter)],
            profile="p",
            **reply,
        ),
        call=AnalystCall(model="sonnet", backend=backend, latency_ms=5, prompt="P", raw="R"),
    )


def _accept(card, result, *, kind="standard", reevaluation_id=None):
    with value_session() as s:
        read = ValueClaudeReadRow(
            symbol=card.symbol,
            kind=kind,
            reason="request",
            priority=0,
            requested_at=NOW,
            reevaluation_id=reevaluation_id,
        )
        s.add(read)
        s.flush()
        return cv.accept(
            s, read, result.model_copy(update={"read_id": read.id}), card, CFG, now=NOW
        )


def _verdicts():
    with value_session() as s:
        return list(s.scalars(select(ValueClaudeVerdictRow).order_by(ValueClaudeVerdictRow.id)))


def test_a_read_stores_the_chosen_scenarios_drivers_and_value(value_db) -> None:
    out = _accept(CHEAP, _result(0, letter="E"))
    assert out.verdicts == 1
    (v,) = _verdicts()
    assert v.verdict == "READY" and v.backend == "cli" and v.superseded is False
    # E's value is Python's arithmetic on drivers Python built; the 1.5x cap (70.28) still binds
    assert v.uncapped == pytest.approx(MENU["E"].value)
    assert v.fair_value == pytest.approx(1.5 * 46.853626592284414) and v.clamp_bound is True
    assert json.loads(v.drivers_json)["growth"] == pytest.approx(MENU["E"].drivers.growth)
    assert json.loads(v.clamps_json) == []  # a menu's drivers are inside their bounds by build
    assert v.accn == "0000000001-26-000001"
    with value_session() as s:
        read = s.scalars(select(ValueClaudeReadRow)).one()
        assert (read.status, read.model, read.prompt, read.raw) == ("done", "sonnet", "P", "R")
        assert s.scalars(select(ValueClaudeNoteRow)).one().profile == "p"
    # C is below Python's own value, so no cap: the value is the scenario's
    _accept(CHEAP, _result(0, letter="C"))
    assert _verdicts()[-1].fair_value == pytest.approx(MENU["C"].value)


def test_a_malformed_reply_stores_the_call_and_nothing_else(value_db) -> None:
    result = AnalystResult(read_id=0, call=AnalystCall(error="unparseable", raw="?"))
    _accept(CHEAP, result)
    assert _verdicts() == []
    with value_session() as s:
        assert s.scalars(select(ValueClaudeReadRow)).one().status == "failed"
        assert s.scalars(select(ValueClaudeNoteRow)).all() == []


def test_between_filings_a_reread_can_lower_but_never_raise(value_db) -> None:
    _accept(CHEAP, _result(0, letter="B"))
    low = _verdicts()[0].fair_value
    out = _accept(CHEAP, _result(0, letter="D"))
    assert out.kept_earlier == 1
    first, second = _verdicts()
    assert first.superseded is True and second.fair_value == pytest.approx(low)
    assert "raised between filings" in second.clamps_json
    # a new 10-Q (a new accession) lets the choice move either way
    filed = build_scorecard(inputs(close=30.0, fin=financials(accn="0000000001-26-000002")), CFG)
    _accept(filed, _result(0, letter="D"))
    assert _verdicts()[-1].fair_value > low


def test_an_ollama_reply_is_stored_labelled_and_is_never_an_opinion(value_db) -> None:
    _accept(CHEAP, _result(0, backend="ollama"))
    (v,) = _verdicts()
    assert v.backend == "ollama"
    with value_session() as s:
        assert cv.opinions(s, [CHEAP], CFG.rules) == {}


def test_kill_triggers_are_bounded_and_replace_the_old_set(value_db) -> None:
    triggers = [
        KillTrigger(kind="dilution_above", threshold=25.0),  # bounded to 10
        KillTrigger(kind="net_debt_to_ebitda_above", threshold=None),  # no threshold: dropped
        KillTrigger(kind="guidance_cut"),
    ]
    _accept(CHEAP, _result(0, kill_triggers=triggers))
    _accept(CHEAP, _result(0, kill_triggers=[KillTrigger(kind="fcf_ttm_negative")]))
    with value_session() as s:
        rows = s.scalars(select(ValueKillTriggerRow).order_by(ValueKillTriggerRow.id)).all()
        assert [(r.kind, r.threshold, r.active) for r in rows] == [
            ("dilution_above", 10.0, False),
            ("guidance_cut", None, False),
            ("fcf_ttm_negative", None, True),
        ]


def test_a_review_writes_its_state_on_the_reevaluation(value_db) -> None:
    with value_session() as s:
        r = ValueReevaluationRow(
            shadow_id=1,
            symbol="STDY",
            list_name="deep_value",
            session=date(2026, 10, 30),
            last_session=date(2026, 10, 30),
            severity="major",
            triggers_json="[]",
            plan_before_json="{}",
            plan_after_json="{}",
            verdict_at_entry="READY",
            ruleset_version="v4",
            ruleset_hash="x",
            created_at=NOW,
        )
        s.add(r)
        s.flush()
        rid = r.id
    out = _accept(
        CHEAP,
        _result(0, review_state="BROKEN", review_why="lost a customer"),
        kind="review",
        reevaluation_id=rid,
    )
    assert out.review_state == "BROKEN"
    with value_session() as s:
        assert s.get(ValueReevaluationRow, rid).review_state == "BROKEN"


def test_opinions_recompute_on_tonights_card_and_the_effective_verdict_is_written(value_db) -> None:
    _accept(DEAR, _result(0, letter="E"))
    with value_session() as s:
        ops = cv.opinions(s, [DEAR], CFG.rules)
        opinion, value = ops[("STDY", "deep_value")]
        # scenario E is $83.09 a share: the 1.5x cap (70.28) is the value that is used
        assert opinion.fair_value == value.fair_value == pytest.approx(1.5 * 46.853626592284414)
        assert value.uncapped == pytest.approx(MENU["E"].value)
        eff = cv.persist_effective(
            s, [DEAR], ops, applied=True, as_of=DEAR.as_of, now=NOW, review_above_pct=60.0
        )
        assert eff[("STDY", "deep_value")].verdict == "READY"  # Claude lifts Python's WAIT
        cv.persist_effective(
            s, [DEAR], ops, applied=False, as_of=DEAR.as_of, now=NOW, review_above_pct=60.0
        )
        row = s.get(ValueEffectiveRow, ("STDY", "deep_value"))
        assert (row.verdict, row.decided_by) == ("WAIT", "python")


def test_claude_applies_in_paper_in_live_only_with_apply_live_and_never_while_tripped(
    value_db,
) -> None:
    live_on = CFG.model_copy(update={"claude": CFG.claude.model_copy(update={"apply_live": True})})
    with value_session() as s:
        assert cv.applies(s, CFG, is_live=False) is True
        assert cv.applies(s, CFG, is_live=True) is False  # record-only in live
        assert cv.applies(s, live_on, is_live=True) is True
        cv.set_breaker(s, {"tripped": True, "reason": "x"}, NOW)
        assert cv.applies(s, CFG, is_live=False) is False
        cv.reset_breaker(s, NOW)
        assert cv.applies(s, CFG, is_live=False) is True


def _night(s, as_of: date, started_at: datetime = NOW, **claude: Any) -> None:
    s.add(
        ValueRunRow(
            kind="nightly",
            started_at=started_at,
            as_of=as_of,
            ruleset_version="v4",
            ruleset_hash="x",
            summary_json=json.dumps({"claude": claude}),
        )
    )


def test_the_breaker_trips_on_the_ready_multiple_and_on_the_clamp_rate(value_db) -> None:
    with value_session() as s:
        for i in range(3):
            _night(s, date(2026, 10, 20 + i), ready=2, baseline_ready=1, values=2, clamped=0)
        # 6 + 2 READY against 3 baseline: below 3x (9); then tonight's 4 makes 10 > 9
        assert (
            cv.check_breaker(
                s, CFG, {"ready": 2, "baseline_ready": 0, "values": 1, "clamped": 0}, NOW
            )
            is False
        )
        assert (
            cv.check_breaker(
                s, CFG, {"ready": 4, "baseline_ready": 0, "values": 1, "clamped": 0}, NOW
            )
            is True
        )
        assert "Claude READY 10" in cv.breaker_state(s)["reason"]
    with value_session() as s:
        cv.reset_breaker(s, NOW - timedelta(days=1))  # before those nights: they still count
        # clamp rate: 3 of 9 values (33% > 25%) with at least 8 values read
        tonight = {"ready": 0, "baseline_ready": 0, "values": 3, "clamped": 3}
        assert cv.check_breaker(s, CFG, tonight, NOW) is True
        assert "set 3 of 9" in cv.breaker_state(s)["reason"]


def test_the_queue_reads_the_top_unread_trading_names_and_stale_ones(value_db) -> None:
    _file(CHEAP)
    _file(build_scorecard(inputs(symbol="EVID", close=30.0), CFG), universe="evidence")
    with value_session() as s:
        assert plan_auto_reads(s, NOW, ON) == {"top": 1, "stale": 0}
        assert [r.symbol for r in s.scalars(select(ValueClaudeReadRow))] == ["STDY"]
    _accept(CHEAP, _result(0))
    with value_session() as s:
        assert plan_auto_reads(s, NOW, ON) == {"top": 0, "stale": 0}  # read, nothing changed
    filed = build_scorecard(inputs(close=30.0, fin=financials(accn="0000000001-26-000002")), CFG)
    _file(filed)
    with value_session() as s:
        assert plan_auto_reads(s, NOW, ON) == {"top": 0, "stale": 1}  # a new filing


def test_a_crash_in_accept_closes_the_read_instead_of_re_spending_the_call(
    value_db, monkeypatch
) -> None:
    """Review M6: a paid call whose acceptance crashed stayed queued and was re-run every poll."""
    import src.value.claude_reads as cr

    _file(CHEAP)
    calls: list[int] = []

    def reader(req: AnalystRequest) -> AnalystResult:
        calls.append(req.read_id)
        return _result(req.read_id)

    def boom(*args, **kwargs):
        raise RuntimeError("bad reply shape")

    monkeypatch.setattr(cr, "accept", boom)
    with value_session() as s:
        queue_read(s, "STDY", kind="standard", reason="request", now=NOW)
    assert run_queue(reader, now=NOW, cfg=ON)["failed"] == 1
    assert run_queue(reader, now=NOW, cfg=ON)["failed"] == 0  # not queued any more
    assert len(calls) == 1
    with value_session() as s:
        row = s.scalars(select(ValueClaudeReadRow)).one()
        assert (row.status, row.read_at) == ("failed", NOW)
        assert row.error == "RuntimeError" and "bad reply shape" in row.detail


def test_the_between_callback_runs_before_each_read_and_may_fail(value_db) -> None:
    """Review I3: the entrypoint drains taps between reads; a callback that raises never stops
    the queue, and it runs outside any transaction, before the (slow) call."""
    _file(CHEAP)
    events: list[str] = []

    def reader(req: AnalystRequest) -> AnalystResult:
        events.append("read")
        return _result(req.read_id)

    def between() -> None:
        events.append("between")
        raise RuntimeError("drain failed")

    with value_session() as s:
        queue_read(s, "STDY", kind="standard", reason="request", now=NOW)
        queue_read(s, "STDY", kind="review", reason="request", now=NOW)
        queued = s.scalars(select(ValueClaudeReadRow)).all()
    summary = run_queue(reader, now=NOW, cfg=ON, between=between)
    assert len(queued) == 2 and summary["done"] == 2
    assert events == ["between", "read", "between", "read"]


def test_the_daily_caps_and_a_disabled_switch(value_db) -> None:
    _file(CHEAP)
    tight = ON.model_copy(
        update={"claude": ON.claude.model_copy(update={"standard_reads_per_day": 1})}
    )
    seen: list[AnalystRequest] = []

    def reader(req: AnalystRequest) -> AnalystResult:
        seen.append(req)
        return _result(req.read_id)

    with value_session() as s:
        queue_read(s, "STDY", kind="standard", reason="request", now=NOW)
    assert run_queue(reader, now=NOW, cfg=CFG) == {
        "done": 0,
        "failed": 0,
        "skipped": 0,
        "waiting": 0,
    }
    assert run_queue(reader, now=NOW, cfg=tight)["done"] == 1
    (req,) = seen
    assert req.lists == ["deep_value", "quality_growth"] and req.menus
    assert req.kill_menu["guidance_cut"] is None and req.model == get_config().claude.model
    with value_session() as s:
        assert reads_left(s, NOW, tight) == (0, 3)
        queue_read(s, "STDY", kind="standard", reason="request", now=NOW)
    assert run_queue(reader, now=NOW, cfg=tight)["done"] == 0  # today's cap is spent
    with value_session() as s:
        assert reads_left(s, NOW + timedelta(days=1), tight) == (1, 3)  # a new ET day


def test_the_request_carries_the_card_the_menu_and_the_kind_model(value_db) -> None:
    models = ValueCfg(
        ruleset_version="v4", claude={"models": {"verdict": "claude-opus-4-7"}}
    ).model_copy(update={"rules": CFG.rules})
    row = ValueClaudeReadRow(id=9, symbol="STDY", kind="standard", reason="top", priority=3)
    req = build_request(row, CHEAP, models)
    assert req.model == "claude-opus-4-7" and req.read_id == 9
    assert "deep_value: Python READY · fair value 46.85" in req.card_text
    assert render_card(CHEAP).count("\n") >= 6
    # the menu travels as plain data built by Python: five scenarios a list and Python's baseline
    menus = {m.list_name: m for m in req.menus}
    assert [i.letter for i in menus["deep_value"].items] == ["A", "B", "C", "D", "E"]
    assert menus["deep_value"].python_fair_value == pytest.approx(46.853626592284414)
    assert menus["deep_value"].items[2].value == pytest.approx(MENU["C"].value)
    assert menus["deep_value"].items[2].drivers["margin"] == pytest.approx(MENU["C"].drivers.margin)


def test_the_operator_script_queues_a_read_and_resets_the_breaker(value_db, capsys) -> None:
    from scripts.value_claude import main

    assert main(["--read", "nvda"]) == 0
    assert main(["--read", "NVDA", "--reset-breaker"]) == 0
    out = capsys.readouterr().out
    assert "queued NVDA" in out and "NVDA: already queued" in out and "breaker reset" in out


def test_a_filing_read_stores_each_fact_with_its_grounding(value_db) -> None:
    from src.common.value_ai_types import FilingSection, ProposedFact
    from src.value.store import ValueClaudeFactRow

    sections = [
        FilingSection(
            accn="0000000001-26-000001",
            form="10-K",
            section="Item 7 MD&A",
            text="We now expect revenue to decline. A customer that was 18% of sales left.",
        )
    ]
    facts = [
        ProposedFact(
            kind="guidance_cut",
            accn="0000000001-26-000001",
            quote="We now expect revenue to decline.",
        ),
        ProposedFact(
            kind="customer_concentration",
            value=21.0,
            unit="pct",
            accn="0000000001-26-000001",
            quote="A customer that was 18% of sales left.",
        ),
    ]
    result = AnalystResult(
        read_id=0,
        reply=AnalystReply(facts=facts),
        call=AnalystCall(model="sonnet", backend="cli"),
    )
    with value_session() as s:
        read = ValueClaudeReadRow(
            symbol="STDY",
            kind="filing",
            reason="filing",
            priority=2,
            requested_at=NOW,
            accn="0000000001-26-000001",
        )
        s.add(read)
        s.flush()
        out = cv.accept(s, read, result, CHEAP, CFG, now=NOW, sections=sections)
        assert (out.facts, out.dropped) == (1, 1)
    with value_session() as s:
        rows = {r.kind: (r.grounded, r.why) for r in s.scalars(select(ValueClaudeFactRow))}
        assert rows == {
            "guidance_cut": (True, ""),
            "customer_concentration": (False, "the number is not in the quote"),
        }
        assert s.scalars(select(ValueClaudeNoteRow)).all() == []  # a filing read writes no prose


def test_filing_reads_are_queued_once_per_filing_and_wait_for_their_sections(value_db) -> None:
    from src.common.value_types import FilingEvent
    from src.value.claude_reads import plan_filing_reads

    _file(CHEAP)
    q10 = FilingEvent(accn="0000000001-26-000003", form="10-Q", filed=date(2026, 5, 5))
    with value_session() as s:
        assert plan_filing_reads(s, {"STDY": q10}, NOW) == 1
        assert plan_filing_reads(s, {"STDY": q10}, NOW) == 0  # already queued for that filing
    calls: list[AnalystRequest] = []
    no_sections = run_queue(calls.append, now=NOW, cfg=ON, sections_for=lambda sym, accn: [])
    assert no_sections["waiting"] == 1 and calls == []
    later = run_queue(
        calls.append, now=NOW + timedelta(days=8), cfg=ON, sections_for=lambda sym, accn: []
    )
    assert later["skipped"] == 1  # the sections never came: dropped after a week


def test_a_reset_breaker_does_not_re_trip_on_the_window_that_tripped_it(value_db) -> None:
    """Review I1: only nightly runs started after the reset count toward the next trip."""
    quiet = {"ready": 0, "baseline_ready": 0, "values": 0, "clamped": 0}
    with value_session() as s:
        for i in range(3):
            _night(
                s,
                date(2026, 10, 20 + i),
                started_at=NOW - timedelta(days=3 - i),
                ready=4,
                baseline_ready=0,
                values=0,
                clamped=0,
            )
        assert cv.check_breaker(s, CFG, quiet, NOW) is True  # the window breaches
        cv.reset_breaker(s, NOW)
        assert cv.check_breaker(s, CFG, quiet, NOW + timedelta(days=1)) is False  # not again
        assert cv.breaker_state(s)["tripped"] is False
        # a night after the reset counts again
        _night(
            s,
            date(2026, 11, 3),
            started_at=NOW + timedelta(hours=1),
            ready=5,
            baseline_ready=0,
            values=0,
            clamped=0,
        )
        assert cv.check_breaker(s, CFG, quiet, NOW + timedelta(days=2)) is True


def test_the_ready_guard_counts_distinct_names_not_name_nights(value_db) -> None:
    """Review I5: one name held READY for five nights is not five READYs."""
    one = {"ready": 1, "baseline_ready": 0, "values": 0, "clamped": 0, "ready_names": ["AAA"]}
    with value_session() as s:
        for i in range(4):
            _night(s, date(2026, 10, 20 + i), started_at=NOW - timedelta(days=4 - i), **one)
        assert cv.check_breaker(s, CFG, one, NOW) is False  # five name-nights, one name
        assert cv.breaker_state(s)["tripped"] is False
    with value_session() as s:
        for row in s.scalars(select(ValueRunRow)):
            s.delete(row)
        for i, sym in enumerate(["AAA", "BBB", "CCC", "DDD"]):
            _night(
                s,
                date(2026, 10, 20 + i),
                started_at=NOW - timedelta(days=4 - i),
                **{**one, "ready_names": [sym]},
            )
        tonight = {**one, "ready_names": ["EEE"]}
        assert cv.check_breaker(s, CFG, tonight, NOW) is True  # five distinct names


def test_night_counts_lists_the_names_behind_the_ready_count(value_db) -> None:
    _file(DEAR)
    _accept(DEAR, _result(0, letter="E"))
    with value_session() as s:
        ops = cv.opinions(s, [DEAR], CFG.rules)
        counts = cv.night_counts([DEAR], {"STDY": "trading"}, ops, 60.0)
    assert counts["ready"] == 1 and counts["ready_names"] == ["STDY"]


def test_a_same_filing_reread_with_no_usable_scenario_keeps_the_earlier_opinion(value_db) -> None:
    """Review I2: a re-read on the same accession that gives no usable scenario (X) must not wipe
    out the earlier usable value (which would hand the name back to Python's higher one)."""
    _accept(CHEAP, _result(0, letter="C"))
    (first,) = _verdicts()
    assert first.fair_value is not None
    out = _accept(CHEAP, _result(0, letter="X"))
    assert out.kept_earlier == 1 and out.verdicts == 0
    assert out.refused and "earlier" in out.refused[0]
    rows = _verdicts()
    assert [r.id for r in rows] == [first.id] and rows[0].superseded is False
    with value_session() as s:
        _, value = cv.opinions(s, [CHEAP], CFG.rules)[("STDY", "deep_value")]
        assert value.fair_value == pytest.approx(first.fair_value)
    # on a new filing the X read is stored as it is: no value, so Python's baseline applies
    filed = build_scorecard(inputs(close=30.0, fin=financials(accn="0000000001-26-000002")), CFG)
    _accept(filed, _result(0, letter="X"))
    assert _verdicts()[-1].fair_value is None


def test_the_prompt_shows_dollar_metrics_in_millions() -> None:
    """Review I3: companyfacts values are raw US dollars; the prompt says millions."""
    card = CHEAP.model_copy(
        update={
            "metrics": {
                **CHEAP.metrics,
                "fcf_ttm": 1_050_000_000.0,
                "sbc_ttm": 250_000_000.0,
                "revenue_ttm": 12_345_000_000.0,
            }
        }
    )
    text = render_card(card)
    assert "TTM FCF 1,050.00M · SBC 250.00M · revenue 12,345.00M" in text
    assert "1,050,000,000" not in text
    missing = CHEAP.model_copy(update={"metrics": {**CHEAP.metrics, "fcf_ttm": None}})
    assert "TTM FCF n/a ·" in render_card(missing)


def test_the_newest_verdict_row_for_a_pair_is_the_one_that_applies(value_db) -> None:
    """Review M8: ``opinions`` had no order_by, so a duplicated pair resolved arbitrarily."""
    import inspect

    from src.value import claude_verdicts as cv_mod

    assert ".order_by(ValueClaudeVerdictRow.id)" in inspect.getsource(cv_mod.opinions)
