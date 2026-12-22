"""Mastermind B2 Task 8: the brief's inputs, menus and prompt (spec §9.3; plan R-C4, R-D5)."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.claude import fact_context
from src.claude.fact_context import FACT_RULES, FactContext
from src.common import brief_view
from src.common.config import get_config
from src.common.fact_types import BOOK_RTH, DAILY, Fact, FactBlock
from src.mastermind import context, prompts, questions, store, trading_read
from src.mastermind.context import BriefInputs
from src.mastermind.plan import validate_items
from src.storage.models import (
    IVHistoryRow,
    PortfolioSnapshotRow,
    PriceHistoryRow,
    RepairProposalRow,
    SizingActionRow,
    SystemSettingRow,
)

# 2026-12-01 is a Tuesday; 22:30Z is its 17:30 ET, when the brief plans Wednesday the 2nd.
NOW = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)
DAY = date(2026, 12, 1)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


@pytest.fixture
def no_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fact layer is B1's and tested there: the brief's own tests stub it."""

    def fake(names, now) -> FactContext:
        facts = {"BK1": Fact("account.nlv", "NLV $100,000", (100000.0,))}
        return FactContext(
            f"=== BOOK (as of 2026-12-01 22:29Z; test) ===\nBK1 NLV $100,000\n\n{FACT_RULES}",
            facts,
            40,
            "ctx123456789",
        )

    monkeypatch.setattr(context, "brief_context", fake)


def _sizing(s, symbol: str, kind: str, *, day: date = DAY, det: int = 3, sent: int = 0) -> None:
    s.add(
        SizingActionRow(
            candidate_id=f"{symbol}-{kind}-{day}",
            underlying=symbol,
            strategy="cash_secured_put",
            right="P",
            strike=60.0,
            expiry=date(2027, 1, 15),
            premium=1.0,
            kind=kind,
            regime="cautious",
            deterministic_contracts=det,
            sent_contracts=sent,
            reason="because",
            action_day=day,
            record_key=f"{symbol}-{kind}-{day}",
        )
    )


def _repair(
    s, symbol: str, *, day: date = DAY, status: str = "pending", kind: str = "trim"
) -> None:
    s.add(
        RepairProposalRow(
            day=day,
            kind=kind,
            symbol=symbol,
            detail=f"trim {symbol} by 100 shares",
            s10_before=20.0,
            s10_after=18.0,
            uew_before=30.0,
            uew_after=28.0,
            payload={},
            status=status,
        )
    )


def _snapshot(s, symbols: list[tuple[str, str | None, float]], *, at: datetime) -> None:
    positions = [
        {"symbol": sym, "underlying": und, "position": qty, "sec_type": "OPT" if und else "STK"}
        for sym, und, qty in symbols
    ]
    s.add(PortfolioSnapshotRow(captured_at=at, source="monitor", account={}, positions=positions))


def _bar(s, symbol: str, day: date, close: float, *, high: float | None = None) -> None:
    s.add(
        PriceHistoryRow(
            symbol=symbol,
            obs_date=day,
            open=close,
            high=high if high is not None else close + 1,
            low=close - 1,
            close=close,
        )
    )


def _mm_row(row: object) -> int:
    with store.mastermind_session() as s:
        s.add(row)
        s.flush()
        return int(row.id)  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- #
# The fact layer for the brief
# --------------------------------------------------------------------------- #


def _block(name: str, prefix: str, n: int, *, max_age=DAILY) -> FactBlock:
    return FactBlock(
        name,
        prefix,
        tuple(
            Fact(f"{prefix.lower()}.{i}", f"{name} line {i}: " + "word " * 25, (float(i),))
            for i in range(1, n + 1)
        ),
        NOW - timedelta(minutes=1),
        max_age,
        "test",
    )


def test_brief_context_uses_the_brief_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    n = 2000  # far more than any block's budget
    seen: dict[str, object] = {}

    def track(now, names, *, max_tokens=1500):
        seen["track"] = max_tokens
        return _block("TRACK RECORD", "TR", n)

    def book(now, names=None):
        seen["names"] = list(names or [])
        return _block("BOOK", "BK", n, max_age=BOOK_RTH)

    monkeypatch.setattr(fact_context, "build_book_block", book)
    monkeypatch.setattr(
        fact_context, "build_market_block", lambda now: _block("MARKET STATE", "MK", n)
    )
    monkeypatch.setattr(
        fact_context, "build_events_block", lambda now, names: _block("EVENTS (45 DAYS)", "EV", n)
    )
    monkeypatch.setattr(
        fact_context, "build_names_block", lambda now, names: _block("NAMES", "NM", n)
    )
    monkeypatch.setattr(fact_context, "build_track_block", track)

    assert fact_context.BRIEF_BUDGETS == {
        "BOOK": 3500,
        "MARKET": 1500,
        "EVENTS": 2500,
        "NAMES": 6000,
        "TRACK": 1500,
    }
    total = get_config().mastermind.facts_max_tokens
    ctx = fact_context.brief_context(["NVDA", "AMD"], NOW)
    assert total == 16000 and 12000 < ctx.tokens <= total  # the budgets are used, not the review's
    assert seen["names"] == ["NVDA", "AMD"]
    assert 1500 <= seen["track"] <= 1700  # scaled to the ceiling
    for header in ("=== BOOK", "=== MARKET STATE", "=== EVENTS", "=== NAMES", "=== TRACK RECORD"):
        assert header in ctx.text
    assert FACT_RULES in ctx.text
    shown = {k[:2] for k in ctx.facts}
    assert shown == {"BK", "MK", "EV", "NM", "TR"}
    assert sum(k.startswith("NM") for k in ctx.facts) > sum(k.startswith("MK") for k in ctx.facts)

    monkeypatch.setattr(get_config().mastermind, "facts_max_tokens", 0)
    assert fact_context.brief_context(["NVDA"], NOW) == FactContext(
        "", {}, 0, fact_context.context_version()
    )


# --------------------------------------------------------------------------- #
# The trading DB, read-only
# --------------------------------------------------------------------------- #


def test_blocked_lots_skip_claudes_own_kinds(db) -> None:
    with db() as s:
        _sizing(s, "NVDA", "claude_cut")
        _sizing(s, "AMD", "scale_in_zone", det=4, sent=1)
        _sizing(s, "NVDA", "claude_cut_unapplied")
        _sizing(s, "TQQQ", "cc_breakout_floor")
        _sizing(s, "SOXL", "regime_budget", det=2, sent=0)
        _sizing(s, "AMD", "regime_budget", day=date(2026, 11, 30))
    lots = trading_read.blocked_lots(DAY)
    assert [(x.underlying, x.kind, x.deterministic, x.sent) for x in lots] == [
        ("AMD", "scale_in_zone", 4, 1),
        ("SOXL", "regime_budget", 2, 0),
    ]
    assert lots[0].action_id < lots[1].action_id
    assert (lots[0].regime, lots[0].reason) == ("cautious", "because")


def test_blocked_lots_skip_the_record_only_kinds(db) -> None:
    """Review I-2: ``open_iv_flag`` (nothing withheld) and ``vrp_lane_record`` (a would-have-opened
    lot, nothing sent) are records, not lots Python blocked or trimmed."""
    with db() as s:
        _sizing(s, "BABA", "open_iv_flag", det=2, sent=2)
        _sizing(s, "AAPL", "vrp_lane_record", det=1, sent=0)
        _sizing(s, "SOXL", "regime_budget", det=2, sent=0)
    assert [(x.underlying, x.kind) for x in trading_read.blocked_lots(DAY)] == [
        ("SOXL", "regime_budget")
    ]


def test_open_repairs_are_the_days_pending_proposals(db) -> None:
    with db() as s:
        _repair(s, "NVDA")
        _repair(s, "AMD", status="rejected")
        _repair(s, "TQQQ", day=date(2026, 11, 30))
        _repair(s, "SOXL", kind="delever")
    rows = trading_read.open_repairs(DAY)
    assert [(r.symbol, r.kind, r.detail) for r in rows] == [
        ("NVDA", "trim", "trim NVDA by 100 shares"),
        ("SOXL", "delever", "trim SOXL by 100 shares"),
    ]


def test_held_names_never_read_the_account_field(db) -> None:
    source = (ROOT / "src" / "mastermind" / "trading_read.py").read_text(encoding="utf-8")
    assert "account" not in source
    with db() as s:
        _snapshot(s, [("OLD", None, 100)], at=datetime(2026, 11, 30, 20, 0))
        _snapshot(
            s,
            [
                ("nvda", None, 100),
                ("NVDA 261218P100", "NVDA", -1),
                ("AMD 261218P90", "AMD", -2),
                ("GONE", None, 0),
            ],
            at=datetime(2026, 12, 1, 20, 0),
        )
    assert trading_read.held_names() == ["AMD", "NVDA"]


def test_trading_read_opens_read_only() -> None:
    source = (ROOT / "src" / "mastermind" / "trading_read.py").read_text(encoding="utf-8")
    assert "mode=ro" in source
    for writer in ("INSERT", "UPDATE ", "DELETE"):
        assert writer not in source


def test_prices_iv_atr_and_regimes(db) -> None:
    with db() as s:
        for i in range(30):
            _bar(s, "NVDA", DAY - timedelta(days=30 - i), 100.0)  # a flat 2-point range
        _bar(s, "NVDA", DAY, 100.0)
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY - timedelta(days=1), iv=0.40))
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY, iv=0.05, flagged=True))
        s.add(
            SystemSettingRow(
                key="market_regime_state",
                value=json.dumps({"spy": {"effective": "normal"}, "qqq": {"effective": "crisis"}}),
            )
        )
    assert trading_read.last_close("nvda", DAY) == (DAY, 100.0)
    assert trading_read.last_close("NVDA", DAY - timedelta(days=1)) == (
        DAY - timedelta(days=1),
        100.0,
    )
    assert trading_read.last_close("ZZZ", DAY) is None
    assert [d for d, _ in trading_read.closes("NVDA", DAY - timedelta(days=1))] == [
        DAY - timedelta(days=1),
        DAY,
    ]
    assert trading_read.stored_iv("NVDA") == 0.40  # the flagged observation is skipped
    assert trading_read.atr14("NVDA") == pytest.approx(2.0)
    assert trading_read.atr14("ZZZ") is None
    assert trading_read.regimes() == {"SPY": "normal", "QQQ": "crisis"}


def test_every_reader_is_empty_when_there_is_no_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(trading_read, "_path", lambda: tmp_path / "none.db")
    assert trading_read.blocked_lots(DAY) == []
    assert trading_read.open_repairs(DAY) == []
    assert trading_read.held_names() == []
    assert trading_read.last_close("NVDA", DAY) is None
    assert trading_read.closes("NVDA", DAY) == []
    assert trading_read.stored_iv("NVDA") is None
    assert trading_read.atr14("NVDA") is None
    assert trading_read.regimes() == {}
    assert trading_read.triggers_after(0) == []
    (tmp_path / "junk.db").write_text("not a database")
    monkeypatch.setattr(trading_read, "_path", lambda: tmp_path / "junk.db")
    assert trading_read.blocked_lots(DAY) == [] and trading_read.regimes() == {}


# --------------------------------------------------------------------------- #
# The inputs
# --------------------------------------------------------------------------- #


def test_the_plan_day_is_the_next_session(db, mm, no_facts) -> None:
    friday = context.build_inputs(datetime(2026, 12, 4, 22, 30, tzinfo=UTC))  # 17:30 ET
    assert (friday.day, friday.plan_day) == (date(2026, 12, 4), date(2026, 12, 7))
    eve = context.build_inputs(datetime(2026, 12, 24, 22, 30, tzinfo=UTC))
    assert (eve.day, eve.plan_day) == (date(2026, 12, 24), date(2026, 12, 28))


def test_the_names_are_the_held_ones_then_the_universe(db, mm, no_facts, monkeypatch) -> None:
    monkeypatch.setattr(
        context,
        "effective_universe",
        lambda: {"would_own": ["nvda", "AMD"], "actively_wheeling": ["TQQQ", "AMD"]},
    )
    with db() as s:
        _snapshot(s, [("PLTR", None, 100), ("NVDA", None, 100)], at=datetime(2026, 12, 1, 20))
        _sizing(s, "AMD", "regime_budget")
        _sizing(s, "NVDA", "scale_in_zone")
        _repair(s, "NVDA")
    inputs = context.build_inputs(NOW)
    assert inputs.names == ["NVDA", "PLTR", "AMD", "TQQQ"]
    assert list(inputs.blocked) == ["BL1", "BL2"] and inputs.blocked["BL1"].underlying == "AMD"
    assert list(inputs.repairs) == ["RP1"] and inputs.repairs["RP1"].symbol == "NVDA"
    assert inputs.facts.context_version == "ctx123456789"
    assert inputs.yesterday == []


# Week review Task 22 (spec §9.2 item 8): plan items follow the universe. The brief's names come
# from ``effective_universe()`` plus the held names, and ``validate_items`` drops an item on any
# other name, so an archived name (HIMS after the purge) gets no item unless it is held.

_SHOWN = {"BK3": Fact("account.s10", "S10 gross 9.8% of NLV", (9.8,))}


def _an_item(symbol: str) -> dict:
    return {
        "symbol": symbol,
        "stance": "hold",
        "max_new_lots": 1,
        "reasons": ["BK3"],
        "note": "The book sits at S10 gross 9.8% of NLV.",
    }


def _after_the_purge(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(
        context,
        "effective_universe",
        lambda: {"would_own": ["nvda", "AMD"], "actively_wheeling": ["TQQQ"]},
    )


def test_brief_names_leave_out_an_archived_name(db, monkeypatch) -> None:  # noqa: ANN001
    _after_the_purge(monkeypatch)
    with db() as s:
        _snapshot(s, [("NVDA", None, 100)], at=datetime(2026, 12, 1, 20))  # HIMS is not held
    names = context.brief_names()
    assert names == ["NVDA", "AMD", "TQQQ"]
    assert "HIMS" not in names


def test_an_item_on_a_name_outside_the_list_is_dropped(db, monkeypatch) -> None:  # noqa: ANN001
    _after_the_purge(monkeypatch)
    out = validate_items(
        [_an_item("HIMS"), _an_item("NVDA")], shown=_SHOWN, names=context.brief_names(), today=DAY
    )
    assert [i.symbol for i in out.items] == ["NVDA"]
    assert out.dropped == {"unknown_symbol": 1}


def test_a_held_name_still_gets_an_item(db, monkeypatch) -> None:  # noqa: ANN001
    """A name that left the universe but is still held keeps a plan: a short or shares there
    still need a stance."""
    _after_the_purge(monkeypatch)
    with db() as s:
        _snapshot(s, [("HIMS", None, 100)], at=datetime(2026, 12, 1, 20))
    names = context.brief_names()
    assert names[0] == "HIMS"
    out = validate_items([_an_item("HIMS")], shown=_SHOWN, names=names, today=DAY)
    assert [i.symbol for i in out.items] == ["HIMS"] and out.dropped == {}


def test_amend_inputs_pose_no_menu(db, mm, no_facts) -> None:
    with db() as s:
        _sizing(s, "AMD", "regime_budget")
        _repair(s, "NVDA")
        _bar(s, "NVDA", DAY, 100.0)
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY, iv=0.40))
    morning = datetime(2026, 12, 1, 13, 45, tzinfo=UTC)
    inputs = context.build_amend_inputs(morning, ["nvda"])
    assert (inputs.day, inputs.plan_day, inputs.names) == (DAY, DAY, ["NVDA"])
    assert (inputs.blocked, inputs.repairs, inputs.questions, inputs.yesterday) == ({}, {}, {}, [])


def test_a_level_belongs_to_the_symbol_its_fact_key_names() -> None:
    from src.mastermind.plan import falsifier_state, level_symbol

    assert level_symbol("name.NVDA.support.1") == "NVDA"
    assert level_symbol("name.BRK.B.support.2") == "BRK.B"
    assert level_symbol("gex.SPY.put_wall") == "SPY"
    for other in ("gex.SPY", "name.NVDA.atr", "account.nlv", ""):
        assert level_symbol(other) is None, other
    assert falsifier_state("below", 95.0, 94.99) == "fired"
    assert falsifier_state("below", 95.0, 95.0) == "held"
    assert falsifier_state("above", 95.0, 95.01) == "fired"
    assert falsifier_state("above", 95.0, 95.0) == "held"
    assert falsifier_state("below", 95.0, None) == "unmeasured"
    assert falsifier_state("sideways", 95.0, 94.0) == "unmeasured"


def test_the_level_keys_are_the_builders_own() -> None:
    """The keys ``level_symbol`` reads are the ones the two level-fact builders write."""
    names = (ROOT / "src" / "reporting" / "name_facts.py").read_text(encoding="utf-8")
    market = (ROOT / "src" / "analytics" / "market_state.py").read_text(encoding="utf-8")
    assert 'f"name.{name}.support.{i}"' in names
    assert 'f"gex.SPY.{key}"' in market


def test_yesterdays_falsifiers_are_booleans_against_the_days_close(db, mm, no_facts) -> None:
    facts = {
        "MK3": ["gex.SPY.put_wall", "SPY put wall 600.00", [600.0], True],
        "NM4": ["name.NVDA.support.1", "NVDA support $95.00", [95.0], True],
        "NM9": ["name.AMD.support.1", "AMD support $80.00", [80.0], True],
    }
    brief = _mm_row(
        store.MmBriefRow(
            run_id=1,
            kind="brief",
            day=DAY,
            facts=facts,
            falsifiers=[{"fact": "MK3", "direction": "below", "level": 600.0}],
            created_at=datetime(2026, 11, 30, 22, 30),
        )
    )
    for symbol, fid, level in (("NVDA", "NM4", 95.0), ("AMD", "NM9", 80.0)):
        _mm_row(
            store.MmPlanItemRow(
                brief_id=brief,
                day=DAY,
                symbol=symbol,
                stance="hold",
                max_new_lots=1,
                falsifier={"fact": fid, "direction": "below", "level": level},
            )
        )
    with db() as s:
        _bar(s, "SPY", DAY, 610.0)  # above the wall: held
        _bar(s, "NVDA", DAY, 90.0)  # below the support: fired
        _bar(s, "AMD", date(2026, 11, 30), 70.0)  # no close for the day: unmeasured
    inputs = context.build_inputs(NOW)
    assert inputs.yesterday == [("MK3", "held"), ("NM9", "unmeasured"), ("NM4", "fired")]


# --------------------------------------------------------------------------- #
# The guardrail's questions and the prompt
# --------------------------------------------------------------------------- #


def _inputs(**kw: object) -> BriefInputs:
    base: dict[str, object] = {
        "day": DAY,
        "plan_day": date(2026, 12, 2),
        "facts": FactContext(f"=== BOOK ===\nBK1 x\n\n{FACT_RULES}", {}, 10, "ctx"),
        "names": ["NVDA"],
        "blocked": {},
        "repairs": {},
        "questions": {},
        "regimes": {},
        "yesterday": [],
    }
    return BriefInputs(**{**base, **kw})  # type: ignore[arg-type]


def test_questions_use_the_market_baseline_and_hide_it(db) -> None:
    with db() as s:
        _bar(s, "NVDA", DAY, 100.0)
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY, iv=0.40))
    (q,) = questions.build(["NVDA"], DAY, n=5)
    assert (q.key, q.symbol, q.resolve_on) == ("PQ1", "NVDA", date(2026, 12, 8))
    assert q.level == round(100 * math.exp(-0.5 * 0.4 * math.sqrt(5 / 252)), 2)
    assert 0.5 < q.market_p < 0.75
    prompt = prompts.build_brief_prompt(_inputs(questions={q.key: q}))
    assert f"PQ1 P(NVDA closes at or above {q.level:.2f} on 2026-12-08)" in prompt
    assert str(q.market_p) not in prompt and "market_p" not in prompt


def test_questions_take_held_names_first_and_skip_the_unmeasured(db) -> None:
    with db() as s:
        _snapshot(s, [("TQQQ", None, 100), ("AMD", None, 100)], at=datetime(2026, 12, 1, 20))
        for sym in ("AAPL", "AMD", "NVDA", "TQQQ"):
            _bar(s, sym, DAY, 100.0)
            s.add(IVHistoryRow(symbol=sym, obs_date=DAY, iv=0.40))
        _bar(s, "NOIV", DAY, 100.0)
        s.add(IVHistoryRow(symbol="NOPX", obs_date=DAY, iv=0.40))
    names = ["NVDA", "NOIV", "TQQQ", "NOPX", "AAPL", "AMD"]
    built = questions.build(names, DAY, n=3)
    assert [(q.key, q.symbol) for q in built] == [("PQ1", "AMD"), ("PQ2", "TQQQ"), ("PQ3", "AAPL")]
    assert [q.symbol for q in questions.build(names, DAY, n=10)] == ["AMD", "TQQQ", "AAPL", "NVDA"]
    assert questions.build(names, DAY, n=0) == []


def test_the_prompt_shows_menus_and_yesterdays_booleans_only(db, mm, no_facts) -> None:
    prose = "ZEBRA: yesterday I expected a quiet tape and a bid under semis."
    brief = _mm_row(
        store.MmBriefRow(
            run_id=1,
            kind="brief",
            day=DAY,
            thesis=prose,
            facts={"MK3": ["gex.SPY.put_wall", "SPY put wall 600.00", [600.0], True]},
            falsifiers=[{"fact": "MK3", "direction": "below", "level": 600.0}],
            notes={"opportunities": ["ZEBRA note"], "avoids": []},
            created_at=datetime(2026, 11, 30, 22, 30),
        )
    )
    _mm_row(
        store.MmPlanItemRow(
            brief_id=brief, day=DAY, symbol="NVDA", stance="hold", max_new_lots=2, note="ZEBRA item"
        )
    )
    with db() as s:
        _sizing(s, "NVDA", "scale_in_zone", det=3, sent=1)
        _repair(s, "NVDA")
        _bar(s, "NVDA", DAY, 100.0)
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY, iv=0.40))
        _bar(s, "SPY", DAY, 590.0)
        s.add(
            SystemSettingRow(
                key="market_regime_state",
                value=json.dumps(
                    {"spy": {"effective": "cautious"}, "qqq": {"effective": "normal"}}
                ),
            )
        )
    inputs = context.build_inputs(NOW)
    prompt = prompts.build_brief_prompt(inputs)
    assert "ZEBRA" not in prompt
    for line in (
        "SPY: cautious",
        "BL1 NVDA scale_in_zone (regime cautious): deterministic 3, sent 1",
        "RP1 NVDA trim: trim NVDA by 100 shares",
        "PQ1 P(NVDA closes at or above",
        "MK3: fired",
    ):
        assert line in prompt, line
    order = [
        prompts.ROLE,
        "=== BOOK",
        FACT_RULES,
        "=== DETERMINISTIC REGIME ===",
        "=== BLOCKED AND TRIMMED LOTS TODAY ===",
        "=== REPAIR PROPOSALS OPEN ===",
        "=== QUESTIONS ===",
        "=== YESTERDAY'S FALSIFIERS ===",
        "=== RULES ===",
        '"regime_read": "normal|cautious|stressed|crisis"',
    ]
    positions = [prompt.index(part) for part in order]
    assert positions == sorted(positions)
    assert "NVDA" in prompt[prompt.index("=== RULES ===") :]  # the names it may plan


def test_the_amend_prompt_names_only_the_flagged(db) -> None:
    inputs = _inputs(names=["NVDA"], plan_day=DAY)
    prompt = prompts.build_amend_prompt(inputs, {"NVDA": "gap: pre-market 90.00 against 100.00"})
    assert "=== FLAGGED NAMES ===" in prompt
    assert "NVDA: gap: pre-market 90.00 against 100.00" in prompt
    assert '"names"' in prompt
    for absent in ('"thesis"', '"blocked"', '"repairs"', '"probabilities"', "=== QUESTIONS ==="):
        assert absent not in prompt


def test_the_prompt_says_a_name_falsifier_is_its_own_level(db) -> None:
    rule = "A name item's falsifier must be one of that name's own levels"
    assert rule in prompts.build_brief_prompt(_inputs())
    assert rule in prompts.build_amend_prompt(_inputs(names=["NVDA"], plan_day=DAY), {"NVDA": "x"})
    assert (
        "An index level may be a thesis falsifier, never a name item's."
        in prompts.build_brief_prompt(_inputs())
    )


def test_the_prompt_hash_is_the_modules_bytes() -> None:
    expected = hashlib.sha256(Path(prompts.__file__).read_bytes()).hexdigest()[:12]
    assert prompts.prompt_hash() == expected
    assert prompts.PROMPT_VERSION == "2026-12-b2.5"
