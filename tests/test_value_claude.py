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
# Python's own 46.85. The effective value is the chosen scenario's, with no cap (Run 2 Task 32).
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


def _result(read_id: int, *, verdict="READY", letter="C", backend="cli", reasons=None, **reply):
    return AnalystResult(
        read_id=read_id,
        reply=AnalystReply(
            lists=[
                ListCall(
                    list_name="deep_value",
                    verdict=verdict,
                    why="w",
                    letter=letter,
                    reasons=reasons or [],
                )
            ],
            profile="p",
            **reply,
        ),
        call=AnalystCall(model="sonnet", backend=backend, latency_ms=5, prompt="P", raw="R"),
    )


def _accept(card, result, *, kind="standard", reevaluation_id=None, cfg=CFG):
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
            s, read, result.model_copy(update={"read_id": read.id}), card, cfg, now=NOW
        )


def _verdicts():
    with value_session() as s:
        return list(s.scalars(select(ValueClaudeVerdictRow).order_by(ValueClaudeVerdictRow.id)))


def test_a_read_stores_the_chosen_scenarios_value_the_letter_and_the_whole_menu(value_db) -> None:
    out = _accept(CHEAP, _result(0, letter="E", reasons=["fcf_ttm"]))
    assert out.verdicts == 1
    (v,) = _verdicts()
    assert v.verdict == "READY" and v.backend == "cli" and v.superseded is False
    # E's value is Python's arithmetic on drivers Python built; no 1.5x cap (70.28) applies
    assert v.fair_value == pytest.approx(MENU["E"].value) and v.fair_value > 1.5 * 46.8536
    assert v.python_fair_value == pytest.approx(46.853626592284414)
    assert (v.uncapped, v.clamp_bound, v.unreliable) == (None, False, None)
    assert (v.method, v.letter) == ("menu_v1", "E")
    assert json.loads(v.drivers_json)["growth"] == pytest.approx(MENU["E"].drivers.growth)
    assert json.loads(v.clamps_json) == []  # a menu's drivers are inside their bounds by build
    menu = json.loads(v.menu_json)
    assert [i["letter"] for i in menu["items"]] == ["A", "B", "C", "D", "E"]
    assert menu["items"][2]["value"] == pytest.approx(MENU["C"].value)
    assert menu["items"][2]["drivers"]["margin"] == pytest.approx(MENU["C"].drivers.margin)
    assert menu["python_fair_value"] == pytest.approx(46.853626592284414)
    assert menu["reasons"] == ["fcf_ttm"]  # recorded, never checked
    assert v.accn == "0000000001-26-000001"
    with value_session() as s:
        read = s.scalars(select(ValueClaudeReadRow)).one()
        assert (read.status, read.model, read.prompt, read.raw) == ("done", "sonnet", "P", "R")
        assert s.scalars(select(ValueClaudeNoteRow)).one().profile == "p"


def test_x_stores_pythons_own_value_and_the_verdict_stands_on_it(value_db) -> None:
    """O-G2 (operator, 2026-11-20): with a valid CLI reply an X letter no longer means Python's
    whole baseline. The verdict decides, bounded by Python's price and timing gates, on Python's
    own fair value; no scenario was chosen, so no number of Claude's moves."""
    _accept(CHEAP, _result(0, letter="X", verdict="WAIT"))
    (v,) = _verdicts()
    assert (v.method, v.letter, v.verdict) == ("menu_v1", "X", "WAIT")
    assert v.fair_value == pytest.approx(46.853626592284414) == v.python_fair_value
    assert json.loads(v.drivers_json) == {
        "growth": None,
        "terminal": None,
        "discount": None,
        "margin": None,
        "rote": None,
    }
    with value_session() as s:
        ops = cv.opinions(s, [CHEAP], CFG.rules)
        opinion, value = ops[("STDY", "deep_value")]
        assert opinion.fair_value == pytest.approx(46.853626592284414) and value.letter == "X"
        eff = cv.persist_effective(
            s, [CHEAP], ops, applied=True, as_of=CHEAP.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
        # Claude's WAIT stands though Python says READY: the verdict is Claude's
        assert (eff.verdict, eff.decided_by, eff.python_verdict) == ("WAIT", "claude", "READY")
        assert eff.fair_value == pytest.approx(CHEAP.lists["deep_value"].fair_value)  # Python's own
        assert eff.entry_ceiling == pytest.approx(CHEAP.lists["deep_value"].entry_ceiling)


def _soon():
    from datetime import timedelta

    from tests.value_fixtures import AS_OF

    return build_scorecard(inputs(close=30.0, next_earnings=AS_OF + timedelta(days=3)), CFG)


@pytest.mark.parametrize(
    ("card", "expected"), [(CHEAP, "READY"), (DEAR, "WAIT"), (_soon(), "WATCH")]
)
def test_an_x_ready_is_bounded_by_pythons_price_and_timing_gates(value_db, card, expected) -> None:
    """X + READY cannot lift a name over Python's own ceiling (DEAR: 40 against a 35.14 ceiling)
    or its timing gate (earnings in 3 days), exactly as for a scenario letter."""
    _accept(card, _result(0, letter="X", verdict="READY"))
    with value_session() as s:
        ops = cv.opinions(s, [card], CFG.rules)
        eff = cv.persist_effective(
            s, [card], ops, applied=True, as_of=card.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
    assert (eff.verdict, eff.decided_by) == (expected, "claude")
    assert eff.fair_value == pytest.approx(card.lists["deep_value"].fair_value)  # Python's own


def test_an_x_no_still_stops_a_name_python_would_buy(value_db) -> None:
    _accept(CHEAP, _result(0, letter="X", verdict="NO"))
    with value_session() as s:
        ops = cv.opinions(s, [CHEAP], CFG.rules)
        eff = cv.persist_effective(
            s, [CHEAP], ops, applied=True, as_of=CHEAP.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
    assert (eff.verdict, eff.decided_by) == ("NO", "claude")


def test_an_x_is_not_applied_when_the_breaker_is_tripped_or_in_live(value_db) -> None:
    """The gates around Claude's verdict hold for X as for any letter: ``applied`` False (the
    breaker, or live with apply_live off) keeps Python's baseline."""
    _accept(CHEAP, _result(0, letter="X", verdict="NO"))
    with value_session() as s:
        ops = cv.opinions(s, [CHEAP], CFG.rules)
        eff = cv.persist_effective(
            s, [CHEAP], ops, applied=False, as_of=CHEAP.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
        assert (eff.verdict, eff.decided_by) == ("READY", "python")
        cv.set_breaker(s, {"tripped": True, "reason": "x"}, NOW)
        assert cv.applies(s, CFG, is_live=False) is False
        assert cv.applies(s, CFG, is_live=True) is False  # live: apply_live ships false


def test_an_x_from_ollama_is_stored_and_never_an_opinion(value_db) -> None:
    _accept(CHEAP, _result(0, letter="X", verdict="NO", backend="ollama"))
    (v,) = _verdicts()
    assert v.backend == "ollama" and v.letter == "X"
    with value_session() as s:
        assert cv.opinions(s, [CHEAP], CFG.rules) == {}
        eff = cv.persist_effective(
            s, [CHEAP], {}, applied=True, as_of=CHEAP.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
    assert (eff.verdict, eff.decided_by) == ("READY", "python")


def test_an_x_with_no_usable_reply_stores_nothing_and_python_decides(value_db) -> None:
    """A reply the parser dropped (a verdict outside the four, X or not: see
    ``test_value_ai``) reaches ``accept`` as no reply: the call is recorded, nothing else is."""
    result = AnalystResult(read_id=0, reply=None, call=AnalystCall(error="unparseable", raw="?"))
    _accept(CHEAP, result)
    assert _verdicts() == []
    with value_session() as s:
        assert cv.opinions(s, [CHEAP], CFG.rules) == {}
        eff = cv.persist_effective(
            s, [CHEAP], {}, applied=True, as_of=CHEAP.as_of, now=NOW, review_above_pct=60.0
        )[("STDY", "deep_value")]
    assert (eff.verdict, eff.decided_by) == ("READY", "python")


def test_a_ready_x_counts_as_claudes_ready_in_the_breakers_inputs(value_db) -> None:
    _file(DEAR)
    _accept(DEAR, _result(0, letter="X", verdict="READY"))  # WAIT: Python's price gate holds
    with value_session() as s:
        ops = cv.opinions(s, [DEAR], CFG.rules)
        counts = cv.night_counts([DEAR], {"STDY": "trading"}, ops, 60.0)
    assert (counts["ready"], counts["letters"], counts["extreme"]) == (0, 1, 0)
    _accept(CHEAP, _result(0, letter="X", verdict="READY"))
    with value_session() as s:
        ops = cv.opinions(s, [CHEAP], CFG.rules)
        counts = cv.night_counts([CHEAP], {"STDY": "trading"}, ops, 60.0)
    assert (counts["ready"], counts["letters"], counts["extreme"]) == (1, 1, 0)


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
        # scenario E is $83.09 a share: that is the value that is used (no 1.5x cap)
        assert opinion.fair_value == value.fair_value == pytest.approx(MENU["E"].value)
        assert value.letter == "E"
        eff = cv.persist_effective(
            s, [DEAR], ops, applied=True, as_of=DEAR.as_of, now=NOW, review_above_pct=60.0
        )
        assert eff[("STDY", "deep_value")].verdict == "READY"  # Claude lifts Python's WAIT
        # the effective fair value is the chosen scenario's, above 1.5x Python's (no cap)
        assert eff[("STDY", "deep_value")].fair_value == pytest.approx(MENU["E"].value)
        assert eff[("STDY", "deep_value")].fair_value > 1.5 * DEAR.lists["deep_value"].fair_value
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


def test_the_breaker_trips_on_the_ready_multiple(value_db) -> None:
    quiet = {"letters": 0, "extreme": 0}
    with value_session() as s:
        for i in range(3):
            _night(s, date(2026, 10, 20 + i), ready=2, baseline_ready=1, **quiet)
        # 6 + 2 READY against 3 baseline: below 3x (9); then tonight's 4 makes 10 > 9
        assert cv.check_breaker(s, CFG, {"ready": 2, "baseline_ready": 0, **quiet}, NOW) is False
        assert cv.check_breaker(s, CFG, {"ready": 4, "baseline_ready": 0, **quiet}, NOW) is True
        assert "Claude READY 10" in cv.breaker_state(s)["reason"]


def test_the_breaker_trips_when_extreme_letters_pass_the_share_and_not_at_it(value_db) -> None:
    """R-G5: A or E among the trading universe's letters over the window, above 35%."""
    assert CFG.claude.breaker.extreme_share_max == 0.35
    calm = {"ready": 0, "baseline_ready": 0}
    with value_session() as s:
        for i in range(3):
            _night(s, date(2026, 10, 20 + i), letters=6, extreme=2, **calm)
        # 18 letters, 6 extreme, plus tonight's 2 and 1: 20 and 7 is exactly 35%: no trip
        assert cv.check_breaker(s, CFG, {"letters": 2, "extreme": 1, **calm}, NOW) is False
        assert cv.breaker_state(s)["tripped"] is False
        # tonight 2 of 2 extreme: 20 letters, 8 extreme = 40% > 35%
        assert cv.check_breaker(s, CFG, {"letters": 2, "extreme": 2, **calm}, NOW) is True
        reason = cv.breaker_state(s)["reason"]
        assert "extreme" in reason and "8 of 20" in reason and "35%" in reason


def test_a_small_sample_of_letters_never_trips_the_extreme_leg(value_db) -> None:
    """The floor is ``breaker.min_values`` letters (8), as the retired clamp leg's was."""
    calm = {"ready": 0, "baseline_ready": 0}
    with value_session() as s:
        assert cv.check_breaker(s, CFG, {"letters": 7, "extreme": 7, **calm}, NOW) is False
        assert cv.check_breaker(s, CFG, {"letters": 8, "extreme": 8, **calm}, NOW) is True


def test_the_cap_binding_leg_no_longer_exists(value_db) -> None:
    """A night whose old summary says the cap bound on every value does not trip anything: those
    keys are not read, and a v4 night has no letters to count."""
    with value_session() as s:
        for i in range(3):
            _night(s, date(2026, 10, 20 + i), ready=0, baseline_ready=0, values=50, clamped=50)
        tonight = {"ready": 0, "baseline_ready": 0, "letters": 0, "extreme": 0}
        assert cv.check_breaker(s, CFG, tonight, NOW) is False
    assert not hasattr(CFG.rules.claude, "clamp_multiple")


def test_night_counts_the_trading_universes_letters_and_the_extreme_ones(value_db) -> None:
    names = {"STDY": "trading", "EVID": "evidence"}
    cards = [CHEAP, build_scorecard(inputs(symbol="EVID", close=30.0), CFG)]
    _accept(CHEAP, _result(0, letter="E"))
    _accept(cards[1], _result(0, letter="E"))  # the evidence universe counts toward nothing
    with value_session() as s:
        ops = cv.opinions(s, cards, CFG.rules)
        counts = cv.night_counts(cards, names, ops, 60.0)
    assert (counts["letters"], counts["extreme"]) == (1, 1)
    assert "values" not in counts and "clamped" not in counts
    # X is a letter too: it dilutes the extreme share. Its value is Python's own (46.85), below E's
    # (83.09), so on the same filing it lowers the value and replaces E (the between-filings rule)
    _accept(CHEAP, _result(0, letter="X"))
    with value_session() as s:
        ops = cv.opinions(s, cards, CFG.rules)
        counts = cv.night_counts(cards, names, ops, 60.0)
    assert (counts["letters"], counts["extreme"]) == (1, 0)
    filed = build_scorecard(inputs(close=30.0, fin=financials(accn="0000000001-26-000002")), CFG)
    _accept(filed, _result(0, letter="X"))
    with value_session() as s:
        ops = cv.opinions(s, [filed], CFG.rules)
        counts = cv.night_counts([filed], names, ops, 60.0)
    assert (counts["letters"], counts["extreme"]) == (1, 0)


def test_a_v4_row_is_labelled_drivers_v1_and_is_no_opinion_and_no_count(value_db) -> None:
    """Rows from before the v5 bump stay apart: they carry ``method == "drivers_v1"``, no letter,
    and neither the opinions nor the breaker's counts read them (spec §10.9 item 6)."""
    with value_session() as s:
        s.add(
            ValueClaudeVerdictRow(
                read_id=1,
                symbol="STDY",
                list_name="deep_value",
                verdict="READY",
                drivers_json="{}",
                fair_value=60.0,
                python_fair_value=46.85,
                fingerprint_key="k",
                backend="cli",
                created_at=NOW,
            )
        )
    (row,) = _verdicts()
    assert (row.method, row.letter, row.menu_json) == ("drivers_v1", None, None)
    with value_session() as s:
        ops = cv.opinions(s, [CHEAP], CFG.rules)
        assert ops == {}
        assert cv.night_counts([CHEAP], {"STDY": "trading"}, ops, 60.0)["letters"] == 0
    # a new menu read supersedes it and is the one that applies
    _accept(CHEAP, _result(0, letter="C"))
    old, new = _verdicts()
    assert old.superseded is True and new.method == "menu_v1"


def test_an_existing_value_db_gains_the_menu_columns_labelled_drivers_v1(
    tmp_path, monkeypatch
) -> None:
    import sqlite3

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE value_claude_verdicts (id INTEGER PRIMARY KEY AUTOINCREMENT, read_id INTEGER "
        "NOT NULL, symbol VARCHAR(16) NOT NULL, list_name VARCHAR(16) NOT NULL, verdict VARCHAR(8) "
        "NOT NULL, why TEXT, drivers_json TEXT NOT NULL, clamps_json TEXT, fair_value FLOAT, "
        "uncapped FLOAT, python_fair_value FLOAT, clamp_bound BOOLEAN, unreliable TEXT, "
        "accn VARCHAR(32), fingerprint_key VARCHAR(16) NOT NULL, backend VARCHAR(8) NOT NULL, "
        "created_at DATETIME NOT NULL, superseded BOOLEAN)"
    )
    con.execute(
        "INSERT INTO value_claude_verdicts (read_id, symbol, list_name, verdict, drivers_json, "
        "fingerprint_key, backend, created_at, superseded) VALUES "
        "(1, 'OLD', 'deep_value', 'READY', '{}', 'k', 'cli', '2026-11-01 00:00:00', 0)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path.as_posix()}")
    store.reset_engine()
    try:
        init_value_db()
        with value_session() as s:
            row = s.scalars(select(ValueClaudeVerdictRow)).one()
            assert (row.method, row.letter, row.menu_json) == ("drivers_v1", None, None)
    finally:
        store.reset_engine()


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


def test_a_same_filing_x_reread_cannot_raise_the_value_above_an_earlier_lower_scenario(
    value_db,
) -> None:
    """O-G2: X's value is Python's baseline (46.85). After a lower scenario (C, 28.52) on the same
    accession an X re-read would raise the value, so the earlier scenario stands; this read's
    verdict is the one stored."""
    _accept(CHEAP, _result(0, letter="C", verdict="READY"))
    (first,) = _verdicts()
    assert first.fair_value == pytest.approx(MENU["C"].value)
    assert first.fair_value < first.python_fair_value
    out = _accept(CHEAP, _result(0, letter="X", verdict="WATCH"))
    assert out.kept_earlier == 1 and out.verdicts == 1
    old, new = _verdicts()
    assert old.superseded is True and new.superseded is False
    assert (new.letter, new.verdict) == ("C", "WATCH")  # the earlier scenario, this read's verdict
    assert new.fair_value == pytest.approx(first.fair_value)
    assert "raised between filings" in new.clamps_json
    with value_session() as s:
        opinion, value = cv.opinions(s, [CHEAP], CFG.rules)[("STDY", "deep_value")]
        assert value.letter == "C" and opinion.fair_value == pytest.approx(first.fair_value)
        assert opinion.verdict == "WATCH"


def test_a_same_filing_x_reread_may_lower_the_value_below_an_earlier_higher_scenario(
    value_db,
) -> None:
    _accept(CHEAP, _result(0, letter="E"))
    (first,) = _verdicts()
    out = _accept(CHEAP, _result(0, letter="X", verdict="WAIT"))
    assert out.kept_earlier == 0 and out.verdicts == 1
    old, new = _verdicts()
    assert old.superseded is True
    assert (new.letter, new.verdict) == ("X", "WAIT")
    assert new.fair_value == pytest.approx(new.python_fair_value)
    assert new.fair_value < first.fair_value
    assert json.loads(new.clamps_json) == []


def test_an_x_reread_on_a_new_filing_is_stored_as_it_is_and_an_equal_x_is_kept(value_db) -> None:
    _accept(CHEAP, _result(0, letter="C"))
    filed = build_scorecard(inputs(close=30.0, fin=financials(accn="0000000001-26-000002")), CFG)
    out = _accept(filed, _result(0, letter="X"))  # a new accession: the choice moves either way
    assert out.kept_earlier == 0
    last = _verdicts()[-1]
    assert (last.letter, last.accn) == ("X", "0000000001-26-000002")
    assert last.fair_value == pytest.approx(last.python_fair_value)
    # X after X on the same accession: the same value, not higher, so it is accepted
    out = _accept(filed, _result(0, letter="X", verdict="WAIT"))
    assert out.kept_earlier == 0 and _verdicts()[-1].verdict == "WAIT"


def test_a_same_filing_reread_that_names_a_dropped_scenario_keeps_the_earlier_opinion(
    value_db,
) -> None:
    """Review I2, kept: a letter whose scenario Python dropped (the parser never offers one, but a
    caller can still hand one over) gives no value, and must not wipe out the earlier opinion."""
    tight = CFG.model_copy(
        update={
            "rules": CFG.rules.model_copy(
                update={
                    "valuation": CFG.rules.valuation.model_copy(
                        update={"terminal_value_max_share": 0.55}
                    )
                }
            )
        }
    )
    _accept(CHEAP, _result(0, letter="D"), cfg=tight)
    (first,) = _verdicts()
    assert first.fair_value is not None
    out = _accept(CHEAP, _result(0, letter="E"), cfg=tight)  # E is dropped under the tight rule
    assert out.kept_earlier == 1 and out.verdicts == 0
    assert out.refused and "earlier" in out.refused[0]
    rows = _verdicts()
    assert [r.id for r in rows] == [first.id] and rows[0].superseded is False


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
