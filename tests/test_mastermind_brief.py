"""Mastermind B2 Task 9: the brief call, its governor and the one-shot process (spec §9.4, §12;
plan R-C1 to R-C3). The Claude CLI is faked in every test; no real call is ever made."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from scripts import run_mastermind
from src.claude.cli import CliResult
from src.claude.fact_context import FACT_RULES, FactContext
from src.common import brief_view, plan_view
from src.common.config import get_config
from src.common.fact_types import Fact
from src.mastermind import brief, context, governor, prompts, store
from src.storage.models import IVHistoryRow, PriceHistoryRow, RepairProposalRow, SizingActionRow

# 2026-12-01 is a Tuesday; 22:30Z is its 17:30 ET, when the brief plans Wednesday the 2nd.
NOW = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)
DAY = date(2026, 12, 1)
PLAN_DAY = date(2026, 12, 2)
ROOT = Path(__file__).resolve().parents[1]

FACTS = {
    "BK1": Fact("account.nlv", "NLV $100,000", (100000.0,)),
    "MK2": Fact("breadth.ndx", "Nasdaq-100 breadth oscillator +12.0", (12.0,)),
    "MK3": Fact("gex.SPY.put_wall", "SPY put wall 600.00", (600.0,), level=True),
    "NM4": Fact("name.NVDA.support.1", "NVDA support $95.00", (95.0,), level=True),
    "EV2": Fact("earnings.NVDA", "NVDA earnings Dec 10 (9 days)", (10.0, 9.0)),
}


def _reply(**kw: object) -> dict:
    base: dict = {
        "thesis": "SPY holds the put wall at 600. A close under it changes the read.",
        "regime_read": "cautious",
        "would_ease": False,
        "falsifiers": [{"fact": "MK3", "direction": "below"}],
        "names": [
            {
                "symbol": "NVDA",
                "stance": "hold",
                "max_new_lots": 2,
                "until": "EV2",
                "reasons": ["EV2", "NM4"],
                "falsifier": {"fact": "NM4", "direction": "below"},
                "note": "",
            }
        ],
        "blocked": [{"ref": "BL1", "pick": "sent", "reasons": ["MK2"]}],
        "repairs": [{"ref": "RP1", "pick": "take", "reasons": ["BK1"]}],
        "probabilities": [{"key": "PQ1", "p": 0.62}],
        "opportunities": ["watch the NVDA support at 95."],
        "avoids": [],
    }
    base.update(kw)
    return base


def ok(reply: object = None, *, text: str | None = None) -> CliResult:
    body = text if text is not None else json.dumps(_reply() if reply is None else reply)
    return CliResult(body, None, 1234, 0.12, "{}")


def timeout() -> CliResult:
    return CliResult(None, "timeout", 420000)


def usage_limit() -> CliResult:
    raw = json.dumps({"is_error": True, "api_error": "usage_limit_reached", "result": "limit"})
    return CliResult(None, "cli_error", 900, None, raw)


class FakeCli:
    """Stands in for ``cli.run_claude``: returns the queued results in order (the last one
    repeats) and keeps every call."""

    def __init__(self, *results: CliResult) -> None:
        self.results = list(results)
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, prompt: str, **kw: object) -> CliResult:
        self.calls.append((prompt, kw))
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    monkeypatch.setattr(plan_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


@pytest.fixture
def world(db, mm, monkeypatch: pytest.MonkeyPatch):
    """The brief's world: a stubbed fact layer, one planned name and one menu row of each kind."""

    def facts(names, now) -> FactContext:
        return FactContext(
            f"=== FACTS ===\n(stub)\n\n{FACT_RULES}", dict(FACTS), 50, "ctx123456789"
        )

    monkeypatch.setattr(context, "brief_context", facts)
    monkeypatch.setattr(context, "effective_universe", lambda: {"would_own": ["NVDA", "AMD"]})
    with db() as s:
        s.add(PriceHistoryRow(symbol="NVDA", obs_date=DAY, open=100, high=101, low=99, close=100.0))
        s.add(IVHistoryRow(symbol="NVDA", obs_date=DAY, iv=0.40))
        s.add(
            SizingActionRow(
                candidate_id="c-bl",
                underlying="AMD",
                strategy="cash_secured_put",
                right="P",
                strike=60.0,
                expiry=date(2027, 1, 15),
                premium=1.0,
                kind="regime_budget",
                regime="cautious",
                deterministic_contracts=3,
                sent_contracts=0,
                action_day=DAY,
                record_key="c-bl",
            )
        )
        s.add(
            RepairProposalRow(
                day=DAY,
                kind="trim",
                symbol="NVDA",
                detail="trim",
                s10_before=20.0,
                s10_after=18.0,
                uew_before=30.0,
                uew_after=28.0,
                payload={},
                status="pending",
            )
        )
    return db


def _fake(monkeypatch: pytest.MonkeyPatch, *results: CliResult) -> FakeCli:
    fake = FakeCli(*results)
    monkeypatch.setattr(brief, "run_claude", fake)
    return fake


def _rows(model) -> list:
    with store.mastermind_session() as s:
        rows = s.query(model).order_by(model.id).all()
        s.expunge_all()
        return rows


def _run(run_id: int) -> tuple[str, str | None, str, date]:
    (row,) = [r for r in _rows(store.MmRunRow) if r.id == run_id]
    return row.status, row.cause, row.kind, row.day


# --------------------------------------------------------------------------- #
# A good call
# --------------------------------------------------------------------------- #


def test_a_good_reply_stores_the_plan_and_its_stamp(world, monkeypatch) -> None:
    fake = _fake(monkeypatch, ok())
    run_id = brief.run_brief(NOW)
    assert _run(run_id) == ("ok", None, "brief", PLAN_DAY)

    (row,) = _rows(store.MmBriefRow)
    assert (row.run_id, row.kind, row.day, row.attempt, row.failed, row.error) == (
        run_id,
        "brief",
        PLAN_DAY,
        1,
        False,
        None,
    )
    assert row.created_at == NOW.replace(tzinfo=None)
    assert (row.backend, row.model, row.effort) == ("cli", "opus", "high")
    assert (row.prompt_version, row.prompt_hash) == (prompts.PROMPT_VERSION, prompts.prompt_hash())
    assert (row.context_version, row.latency_ms, row.cost_usd) == ("ctx123456789", 1234, 0.12)
    assert row.thesis == "SPY holds the put wall at 600. A close under it changes the read."
    assert (row.regime_read, row.would_ease, row.n_items) == ("cautious", False, 1)
    assert row.falsifiers == [{"fact": "MK3", "direction": "below", "level": 600.0}]
    assert row.notes == {"opportunities": ["watch the NVDA support at 95."], "avoids": []}
    assert row.facts["NM4"] == ["name.NVDA.support.1", "NVDA support $95.00", [95.0], True]
    assert row.dropped == {} and row.names == [] and row.trigger_ids == []
    assert row.prompt_text == fake.calls[0][0] and "BL1 AMD regime_budget" in row.prompt_text
    assert json.loads(row.raw_response)["regime_read"] == "cautious"

    (item,) = _rows(store.MmPlanItemRow)
    assert (item.brief_id, item.day, item.symbol, item.stance, item.max_new_lots) == (
        row.id,
        PLAN_DAY,
        "NVDA",
        "hold",
        2,
    )
    assert (item.until_day, item.until_event, item.reasons) == (None, "EV2", ["EV2", "NM4"])
    assert item.falsifier == {"fact": "NM4", "direction": "below", "level": 95.0}

    views = _rows(store.MmViewRow)
    with world() as s:
        action = s.query(SizingActionRow).one().id
        proposal = s.query(RepairProposalRow).one().id
    assert [(v.kind, v.ref, v.ref_id, v.pick, v.day, v.brief_id) for v in views] == [
        ("blocked", "BL1", action, "sent", DAY, row.id),
        ("repair", "RP1", proposal, "take", DAY, row.id),
    ]
    (q,) = _rows(store.MmProbabilityRow)
    assert (q.brief_id, q.key, q.symbol, q.claude_p, q.outcome) == (
        row.id,
        "PQ1",
        "NVDA",
        0.62,
        None,
    )
    assert q.resolve_on == date(2026, 12, 8) and 0.5 < q.market_p < 0.75

    # the readers see it: the trading path for the plan day, everyone else for the day's views
    cap = plan_view.csp_cap("NVDA", datetime(2026, 12, 2, 15, 0, tzinfo=UTC))
    assert cap == plan_view.PlanCap("hold", 2, row.id)
    assert brief_view.views(DAY, "blocked") == {"BL1": ("sent", ("MK2",), row.id)}

    ((_, kw),) = fake.calls
    mm = get_config().mastermind
    assert kw["model"] == "opus" and kw["effort"] == "high"
    assert kw["timeout_seconds"] == mm.timeout_seconds == 420
    assert kw["cwd"] == get_config().mastermind_workdir()
    assert kw["cli_command"] == get_config().claude.cli_command
    assert kw["disallowed_tools"] == get_config().claude.disallowed_tools
    assert kw["slim"] == get_config().claude.slim_context
    assert kw["usage_kind"] == "mastermind_brief"


def test_a_fenced_reply_is_read_from_its_braces(world, monkeypatch) -> None:
    _fake(monkeypatch, ok(text=f"```json\n{json.dumps(_reply())}\n```"))
    assert _run(brief.run_brief(NOW))[:2] == ("ok", None)
    assert len(_rows(store.MmPlanItemRow)) == 1


def test_a_friday_brief_serves_monday(world, monkeypatch) -> None:
    _fake(monkeypatch, ok())
    run_id = brief.run_brief(datetime(2026, 12, 4, 22, 30, tzinfo=UTC))
    monday = date(2026, 12, 7)
    assert _run(run_id)[3] == monday
    assert [r.day for r in _rows(store.MmBriefRow)] == [monday]
    assert [i.day for i in _rows(store.MmPlanItemRow)] == [monday]


def test_invalid_items_are_dropped_and_counted_and_the_rest_stand(world, monkeypatch) -> None:
    good = _reply()["names"][0]
    reply = _reply(
        thesis="SPY holds the put wall at 600. SPY will print 777 by Friday.",
        regime_read="bullish",
        would_ease="yes",
        falsifiers=[{"fact": "MK3", "direction": "below"}, {"fact": "MK2", "direction": "below"}],
        names=[
            good,
            {**good, "symbol": "ZZZ"},
            {**good, "symbol": "AMD", "stance": "buy"},
            {**good, "symbol": "AMD", "reasons": ["NM99"]},
            {**good, "symbol": "AMD", "note": "Fair value is $432."},
        ],
        blocked=[
            {"ref": "BL1", "pick": "take", "reasons": ["MK2"]},
            {"ref": "BL9", "pick": "sent"},
        ],
        repairs=[{"ref": "BL1", "pick": "take", "reasons": ["MK2"]}],
        probabilities=[{"key": "PQ1", "p": 1.5}],
        opportunities=["Buy it at $432."],
        avoids="none",
    )
    _fake(monkeypatch, ok(reply))
    run_id = brief.run_brief(NOW)
    assert _run(run_id)[:2] == ("ok", None)
    (row,) = _rows(store.MmBriefRow)
    assert [i.symbol for i in _rows(store.MmPlanItemRow)] == ["NVDA"]
    assert row.n_items == 1
    assert row.thesis == "SPY holds the put wall at 600."
    assert (row.regime_read, row.would_ease) == (None, None)
    assert [f["fact"] for f in row.falsifiers] == ["MK3"]
    assert row.notes == {"opportunities": [], "avoids": []}
    assert row.dropped == {
        "unknown_symbol": 1,
        "bad_stance": 1,
        "no_reason": 1,
        "ungrounded": 1,
        "invalid_ids": 1,
        "bad_falsifier": 1,
        "thesis_sentences": 1,
        "notes": 1,
    }
    assert _rows(store.MmViewRow) == []  # an answer off its menu is no view
    (q,) = _rows(store.MmProbabilityRow)
    assert q.claude_p is None  # the question stands; the answer was out of range


def test_a_huge_lot_count_is_stored_without_breaking_the_plan(world, monkeypatch) -> None:
    item = {**_reply()["names"][0], "max_new_lots": 10**30}
    _fake(monkeypatch, ok(_reply(names=[item])))
    assert _run(brief.run_brief(NOW))[:2] == ("ok", None)
    (row,) = _rows(store.MmPlanItemRow)
    assert row.max_new_lots == 2**31 - 1


# --------------------------------------------------------------------------- #
# Failures, retries and the budget
# --------------------------------------------------------------------------- #


def test_a_timeout_retries_once_then_records_missing(world, monkeypatch) -> None:
    fake = _fake(monkeypatch, timeout())
    run_id = brief.run_brief(NOW)
    assert len(fake.calls) == 2
    assert _run(run_id)[:2] == ("missing", "timeout")
    rows = _rows(store.MmBriefRow)
    assert [(r.attempt, r.failed, r.error, r.model) for r in rows] == [
        (1, True, "timeout", "opus"),
        (2, True, "timeout", "opus"),
    ]
    assert _rows(store.MmPlanItemRow) == [] and _rows(store.MmViewRow) == []
    assert _rows(store.MmProbabilityRow) == []
    assert plan_view.csp_cap("NVDA", datetime(2026, 12, 2, 15, 0, tzinfo=UTC)) is None


@pytest.mark.parametrize("error", ["cli_error", "bad_envelope"])
def test_a_second_attempt_can_save_the_day(world, monkeypatch, error: str) -> None:
    fake = _fake(monkeypatch, CliResult(None, error, 10, None, "junk"), ok())
    run_id = brief.run_brief(NOW)
    assert len(fake.calls) == 2 and _run(run_id)[:2] == ("ok", None)
    assert [(r.attempt, r.failed) for r in _rows(store.MmBriefRow)] == [(1, True), (2, False)]


def test_a_missing_cli_is_not_retried(world, monkeypatch) -> None:
    fake = _fake(monkeypatch, CliResult(None, "cli_missing", 1))
    assert _run(brief.run_brief(NOW))[:2] == ("missing", "cli_missing")
    assert len(fake.calls) == 1


def test_no_retry_when_retries_are_zero(world, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "brief_retries", 0)
    monkeypatch.setattr(get_config().mastermind, "degrade_model", "sonnet")
    for result in (timeout(), usage_limit()):
        fake = _fake(monkeypatch, result)
        brief.run_brief(NOW)
        assert len(fake.calls) == 1


def test_a_usage_limit_does_not_retry_unless_a_degrade_model_is_set(world, monkeypatch) -> None:
    fake = _fake(monkeypatch, usage_limit())
    assert _run(brief.run_brief(NOW))[:2] == ("missing", "usage_limit")
    assert len(fake.calls) == 1
    assert [(r.error, r.failed) for r in _rows(store.MmBriefRow)] == [("usage_limit", True)]

    monkeypatch.setattr(get_config().mastermind, "degrade_model", "sonnet")
    fake = _fake(monkeypatch, usage_limit(), ok())
    run_id = brief.run_brief(NOW)
    assert [kw["model"] for _, kw in fake.calls] == ["opus", "sonnet"]
    assert _run(run_id)[:2] == ("ok", None)
    stored = [r for r in _rows(store.MmBriefRow) if r.run_id == run_id]
    assert [(r.model, r.failed) for r in stored] == [("opus", True), ("sonnet", False)]

    # a limit on the degrade model too is the end: never a third call
    fake = _fake(monkeypatch, usage_limit())
    brief.run_brief(datetime(2026, 12, 2, 22, 30, tzinfo=UTC))
    assert [kw["model"] for _, kw in fake.calls] == ["opus", "sonnet"]


@pytest.mark.parametrize("text", ["I cannot do that", "[1, 2]", "{not json}"])
def test_a_reply_that_is_not_json_is_parse(world, monkeypatch, text: str) -> None:
    fake = _fake(monkeypatch, ok(text=text))
    assert _run(brief.run_brief(NOW))[:2] == ("missing", "parse")
    assert len(fake.calls) == 1
    (row,) = _rows(store.MmBriefRow)
    assert (row.failed, row.error, row.raw_response) == (True, "parse", text)
    assert _rows(store.MmPlanItemRow) == []


def test_an_oversize_prompt_is_never_sent(world, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "prompt_max_tokens", 100)
    fake = _fake(monkeypatch, ok())
    assert _run(brief.run_brief(NOW))[:2] == ("missing", "oversize")
    assert fake.calls == [] and _rows(store.MmBriefRow) == []


def test_a_second_brief_for_the_day_is_budget(world, monkeypatch) -> None:
    _fake(monkeypatch, ok())
    brief.run_brief(NOW)
    fake = _fake(monkeypatch, ok())
    run_id = brief.run_brief(datetime(2026, 12, 1, 23, 0, tzinfo=UTC))
    assert fake.calls == [] and _run(run_id)[:2] == ("missing", "budget")
    assert len(_rows(store.MmBriefRow)) == 1


def test_a_failed_brief_leaves_the_day_open(world, monkeypatch) -> None:
    _fake(monkeypatch, timeout())
    brief.run_brief(NOW)
    fake = _fake(monkeypatch, ok())
    assert _run(brief.run_brief(NOW))[:2] == ("ok", None)
    assert len(fake.calls) == 1


def test_the_governor_counts_the_days_calls(mm, monkeypatch) -> None:
    def amend_row(trigger_ids: list[int], *, day: date = PLAN_DAY) -> None:
        with store.mastermind_session() as s:
            s.add(
                store.MmBriefRow(
                    run_id=1, kind="amend", day=day, trigger_ids=trigger_ids, failed=True
                )
            )

    def left(*, intraday: bool) -> int:
        with store.mastermind_session() as s:
            return governor.calls_left("amend", PLAN_DAY, intraday=intraday, session=s)

    assert (left(intraday=False), left(intraday=True)) == (3, 2)
    amend_row([], day=DAY)  # another day's
    amend_row([4])
    assert (left(intraday=False), left(intraday=True)) == (2, 1)
    amend_row([5, 6])
    assert (left(intraday=False), left(intraday=True)) == (1, 0)
    with store.mastermind_session() as s:
        assert governor.may_run("amend", PLAN_DAY, intraday=True, session=s) == governor.Budget(
            "amend", False, "budget"
        )
        assert governor.may_run("amend", PLAN_DAY, intraday=False, session=s) == governor.Budget(
            "amend", True, None
        )
        assert governor.may_run("check", PLAN_DAY, intraday=False, session=s).allowed
        assert governor.calls_left("brief", PLAN_DAY, intraday=False, session=s) == 2
    amend_row([])
    assert (left(intraday=False), left(intraday=True)) == (0, 0)


# --------------------------------------------------------------------------- #
# The process
# --------------------------------------------------------------------------- #


@pytest.fixture
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() configures the root logger; a test keeps pytest's."""
    monkeypatch.setattr(run_mastermind, "setup_logging", lambda *_a: None)


def test_the_process_is_off_by_default_and_exits_zero(mm, quiet, monkeypatch, caplog) -> None:
    assert get_config().mastermind.enabled is False
    fake = _fake(monkeypatch, ok())
    with caplog.at_level("INFO"):
        for kind in ("brief", "check", "amend"):
            assert run_mastermind.main(["--kind", kind]) == 0
    assert fake.calls == []
    assert _rows(store.MmRunRow) == [] and _rows(store.MmBriefRow) == []
    assert sum("disabled" in r.message for r in caplog.records) == 3


def test_the_process_runs_the_brief_at_the_given_time(world, quiet, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "enabled", True)
    _fake(monkeypatch, ok())
    assert run_mastermind.main(["--kind", "brief", "--now", "2026-12-01T22:30:00+00:00"]) == 0
    (run,) = _rows(store.MmRunRow)
    assert (run.kind, run.day, run.status) == ("brief", PLAN_DAY, "ok")
    assert run.finished_at is not None


def test_a_crash_inside_the_run_is_logged_and_exits_zero(world, quiet, monkeypatch, caplog) -> None:
    monkeypatch.setattr(get_config().mastermind, "enabled", True)

    def boom(now, plan_day=None):
        raise RuntimeError("disk")

    monkeypatch.setattr(context, "build_inputs", boom)
    with caplog.at_level("ERROR"):
        assert run_mastermind.main(["--kind", "brief", "--now", "2026-12-01T22:30:00"]) == 0
    assert any("run failed" in r.message for r in caplog.records)
    (run,) = _rows(store.MmRunRow)
    assert (run.status, run.cause, run.day) == ("missing", "error", PLAN_DAY)


def test_the_roles_say_the_plan_reaches_the_reviewer() -> None:
    """``cut`` ships at R1: the planner is told its plan may be shown to a put's reviewer, whose
    cut applies, and that the plan's own cap is only recorded. Not every reviewer sees it (a
    quarter of scans are held out and the local reviewer gets none), so "may be"."""
    for role in (prompts.ROLE, prompts.AMEND_ROLE):
        assert "may be shown to the reviewer" in role
        assert "the plan's own cap on a name is recorded, not applied" in role
        assert "down only, never up" in role
        assert "today it is recorded" not in role and "reviewer of each" not in role


def test_the_prompt_version_was_bumped() -> None:
    assert prompts.PROMPT_VERSION == "2026-12-b2.5"


def test_the_runner_never_names_ollama() -> None:
    for rel in ("src/mastermind/brief.py", "scripts/run_mastermind.py"):
        assert "ollama" not in (ROOT / rel).read_text(encoding="utf-8").lower(), rel


# --------------------------------------------------------------------------- #
# MM-3: a hang leaves a trace and fails fast (week review Task 18)
# --------------------------------------------------------------------------- #


def test_build_with_deadline_returns_the_value_and_reraises_the_error() -> None:
    assert brief.build_with_deadline(lambda: 7, 5) == 7

    def boom() -> int:
        raise RuntimeError("disk")

    with pytest.raises(RuntimeError, match="disk"):
        brief.build_with_deadline(boom, 5)


def test_a_hung_fact_build_ends_the_run_missing_facts_timeout(world, monkeypatch) -> None:
    import time

    monkeypatch.setattr(get_config().mastermind, "fact_build_timeout_seconds", 0.2)
    monkeypatch.setattr(context, "build_inputs", lambda now, plan_day=None: time.sleep(5))
    fake = _fake(monkeypatch, ok())
    started = time.monotonic()
    run_id = brief.run_brief(NOW)
    assert time.monotonic() - started < 3
    assert _run(run_id)[:2] == ("missing", "facts_timeout")
    assert fake.calls == [] and _rows(store.MmBriefRow) == []

    monkeypatch.setattr(context, "build_amend_inputs", lambda now, names: time.sleep(5))
    from src.mastermind import amend

    run_id = amend.run_amendment(NOW, ["NVDA"], {}, intraday=False)
    assert _run(run_id)[:2] == ("missing", "facts_timeout")


def test_every_phase_logs_a_line(world, monkeypatch, caplog) -> None:
    _fake(monkeypatch, ok())
    with caplog.at_level("INFO", logger="src.mastermind"):
        run_id = brief.run_brief(NOW)
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("src.mastermind")]
    tag = f"mastermind run {run_id} (brief): "
    phases = [m.removeprefix(tag) for m in lines if m.startswith(tag)]
    assert len(phases) == 7, phases
    start, facts, sent, reply, validated, stored, end = phases
    assert start == "start"
    assert facts.startswith("facts built (5 facts, ") and facts.endswith(" s)")
    assert sent.startswith("prompt sent (") and sent.endswith(" tokens)")
    assert reply == "reply (ok, 1234 ms)"
    assert validated.startswith("validated (1 items, dropped ")
    assert stored == "stored"
    assert end == "end (ok)"


def test_a_failed_run_logs_its_cause(world, monkeypatch, caplog) -> None:
    _fake(monkeypatch, usage_limit())
    with caplog.at_level("INFO", logger="src.mastermind"):
        run_id = brief.run_brief(NOW)
    lines = [r.getMessage() for r in caplog.records]
    assert f"mastermind run {run_id} (brief): end (missing, usage_limit)" in lines
    assert any("reply (usage_limit, 900 ms)" in m for m in lines)


# --------------------------------------------------------------------------- #
# Review C-1 (2026-12-23): a retry plans the day the launcher asked for
# --------------------------------------------------------------------------- #

# 07:30 ET on Wednesday 2026-12-02: a usage-limited Tuesday brief retried the next morning.
RETRY_AT = datetime(2026, 12, 2, 12, 30, tzinfo=UTC)


def _opened_for(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    seen: list[date] = []
    real = governor.open_run

    def spy(kind, plan_day, now):
        seen.append(plan_day)
        return real(kind, plan_day, now)

    monkeypatch.setattr(governor, "open_run", spy)
    return seen


def test_a_retry_after_midnight_plans_the_launchers_plan_day(world, monkeypatch) -> None:
    seen = _opened_for(monkeypatch)
    _fake(monkeypatch, ok())
    run_id = brief.run_brief(RETRY_AT, plan_day=PLAN_DAY)
    assert seen == [PLAN_DAY]  # not Thursday, the next session after Wednesday morning
    assert _run(run_id) == ("ok", None, "brief", PLAN_DAY)
    assert [r.day for r in _rows(store.MmBriefRow)] == [PLAN_DAY]
    assert [i.day for i in _rows(store.MmPlanItemRow)] == [PLAN_DAY]
    assert context.build_inputs(RETRY_AT, plan_day=PLAN_DAY).plan_day == PLAN_DAY

    # The scheduled run (no plan day) is unchanged: the next session after today.
    seen.clear()
    _fake(monkeypatch, ok())
    brief.run_brief(RETRY_AT)
    assert seen == [date(2026, 12, 3)]


def test_an_invalid_plan_day_is_ignored_and_the_brief_plans_as_today(
    world, monkeypatch, caplog
) -> None:
    default = date(2026, 12, 3)  # the session after Wednesday 2026-12-02
    for bad in (
        date(2026, 12, 5),  # a Saturday
        date(2026, 12, 4),  # a session, but not the next one
        date(2026, 12, 1),  # a day already past
        date(2026, 12, 25),  # a holiday
    ):
        seen = _opened_for(monkeypatch)
        _fake(monkeypatch, ok())
        with caplog.at_level("WARNING"):
            brief.run_brief(RETRY_AT, plan_day=bad)
        assert seen == [default], bad
        assert any(
            "plan day" in r.getMessage() and str(bad) in r.getMessage() for r in caplog.records
        )
        caplog.clear()
        with store.mastermind_session() as s:  # one brief a day: clear the day for the next try
            s.query(store.MmBriefRow).delete()
            s.query(store.MmRunRow).delete()


def test_the_process_takes_a_plan_day_for_the_brief_only(world, quiet, monkeypatch) -> None:
    monkeypatch.setattr(get_config().mastermind, "enabled", True)
    _fake(monkeypatch, ok())
    argv = ["--kind", "brief", "--now", RETRY_AT.isoformat(), "--plan-day", "2026-12-02"]
    assert run_mastermind.main(argv) == 0
    (run,) = _rows(store.MmRunRow)
    assert (run.kind, run.day, run.status) == ("brief", PLAN_DAY, "ok")
    with pytest.raises(SystemExit):
        run_mastermind.main(["--kind", "check", "--plan-day", "2026-12-02"])
    with pytest.raises(SystemExit):
        run_mastermind.main(["--kind", "brief", "--plan-day", "tomorrow"])
