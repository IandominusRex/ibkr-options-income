"""Mastermind B1 Task 27 (R-I1): the four read-only /claude routes the /more/claude sections read.

``GET /claude/knowledge`` (the newest review and roll fact snapshots), ``/episodes`` (the newest
episode report per lever and the episode counts), ``/rungs`` (each lever's rung and what blocks the
next) and ``/audits`` (the weekly claim-audit verdicts). None writes anything.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from tests.conftest import OWNER

NOW = datetime(2026, 11, 25, 15, tzinfo=UTC)


@pytest.fixture()
def b1_client(client, monkeypatch, tmp_path):
    import src.api.routers.claude_context as cc

    monkeypatch.setattr(cc, "_now", lambda: NOW)
    monkeypatch.setattr(cc, "_EPISODE_REPORT_DIR", tmp_path / "episode_reports")
    return client


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def _outcome(kind: str, facts: dict[str, str], *, age_min: int, tokens: int = 700) -> int:
    from src.storage.db import session_scope
    from src.storage.models import ReviewOutcomeRow

    with session_scope() as s:
        row = ReviewOutcomeRow(
            created_at=_naive(NOW - timedelta(minutes=age_min)),
            kind=kind,
            ref="run-1" if kind == "review" else "NVDA 261127P205",
            backend="cli",
            model="sonnet",
            effort="high",
            prompt_version="v1",
            prompt_hash="abc",
            context_version="def",
            n_requested=1,
            n_returned=1,
            fact_tokens=tokens,
            facts=facts,
        )
        s.add(row)
        s.flush()
        return int(row.id)


# --- knowledge ------------------------------------------------------------------------------


def test_knowledge_is_null_without_any_outcome(b1_client) -> None:
    body = b1_client.get("/claude/knowledge", headers=OWNER).json()
    assert body["review"] is None and body["roll"] is None


def test_knowledge_parses_the_newest_snapshot_into_blocks_by_prefix(b1_client) -> None:
    _outcome("review", {"BK1": "old"}, age_min=500)
    _outcome(
        "review",
        {"BK1": "NLV 100,000", "BK2": "cash 40,000", "MK1": "SPY calm", "TR1": "win rate 70%"},
        age_min=30,
    )
    _outcome("roll", {"BK1": "short put 205", "EV1": "NVDA reports 12-02"}, age_min=5, tokens=300)
    body = b1_client.get("/claude/knowledge", headers=OWNER).json()
    review = body["review"]
    assert review["age_minutes"] == 30 and review["fact_tokens"] == 700
    blocks = {b["name"]: b for b in review["blocks"]}
    assert list(blocks) == ["BOOK", "MARKET STATE", "EVENTS", "NAMES", "TRACK RECORD"]
    assert blocks["BOOK"]["facts"] == [
        {"id": "BK1", "text": "NLV 100,000"},
        {"id": "BK2", "text": "cash 40,000"},
    ]
    assert blocks["BOOK"]["stale"] is False and blocks["BOOK"]["as_of"] is None
    # A block the prompt showed no fact of is stale: nothing stale is shown.
    assert blocks["EVENTS"]["stale"] is True and blocks["EVENTS"]["facts"] == []
    assert body["roll"]["age_minutes"] == 5
    assert [b["name"] for b in body["roll"]["blocks"] if not b["stale"]] == ["BOOK", "EVENTS"]


def test_knowledge_with_no_facts_shown_has_no_blocks(b1_client) -> None:
    _outcome("review", {}, age_min=10, tokens=0)
    review = b1_client.get("/claude/knowledge", headers=OWNER).json()["review"]
    assert review["blocks"] == [] and review["fact_tokens"] == 0


# --- episodes -------------------------------------------------------------------------------


def _episode(key: str, kind: str, *, resolved: bool, cause: str | None = None) -> None:
    from src.storage.db import session_scope
    from src.storage.models import DecisionEpisodeRow

    with session_scope() as s:
        s.add(
            DecisionEpisodeRow(
                episode_key=key,
                kind=kind,
                run=1,
                day=date(2026, 11, 24),
                cluster="2026-11-24",
                underlying="NVDA",
                ref=key,
                baseline="1",
                claude_pick=None if cause else "1",
                dumb_pick="1",
                skip_pick="0",
                missing_cause=cause,
                resolved_at=_naive(NOW) if resolved else None,
            )
        )


def test_episodes_without_reports_or_rows(b1_client) -> None:
    body = b1_client.get("/claude/episodes", headers=OWNER).json()
    assert [(x["lever"], x["report"]) for x in body["levers"]] == [
        (lever, None) for lever in ("cut", "exits", "plan_cap", "ease", "repair")
    ]
    assert body["counts"] == {}


def test_episodes_return_the_newest_report_and_the_counts(b1_client, tmp_path: Path) -> None:
    out = tmp_path / "episode_reports"
    out.mkdir()
    (out / "episode-report_cut_2026-10-01_2026-10-31.json").write_text(
        json.dumps({"lever": "cut", "until": "2026-10-31", "bars_met": False})
    )
    (out / "episode-report_cut_2026-11-01_2026-11-24.json").write_text(
        json.dumps({"lever": "cut", "until": "2026-11-24", "bars_met": True})
    )
    (out / "episode-report_exits_2026-11-01_2026-11-24.json").write_text("{not json")
    _episode("entry:a:2026-11-24", "entry", resolved=True)
    _episode("entry:b:2026-11-24", "entry", resolved=False, cause="no_review")
    _episode("entry:c:2026-11-24", "entry", resolved=False, cause="timeout")
    _episode("roll:d:2026-11-24", "roll", resolved=True)
    body = b1_client.get("/claude/episodes", headers=OWNER).json()
    by_lever = {x["lever"]: x["report"] for x in body["levers"]}
    assert by_lever["cut"]["until"] == "2026-11-24" and by_lever["cut"]["bars_met"] is True
    assert by_lever["exits"] is None  # an unreadable file is no report, never a 500
    assert body["counts"]["entry"] == {
        "recorded": 3,
        "resolved": 1,
        "missing_by_cause": {"no_review": 1, "timeout": 1},
    }
    assert body["counts"]["roll"] == {"recorded": 1, "resolved": 1, "missing_by_cause": {}}


def test_the_episode_levers_are_the_reports_levers() -> None:
    import src.api.routers.claude_context as cc
    from src.claude.eval.episode_report import KINDS

    assert tuple(KINDS) == cc._EPISODE_LEVERS


# --- rungs ----------------------------------------------------------------------------------


def test_rungs_list_every_lever_with_its_blockers(b1_client, monkeypatch) -> None:
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (False, ("no boundary",)))
    body = b1_client.get("/claude/rungs", headers=OWNER).json()
    by = {r["lever"]: r for r in body}
    assert list(by) == ["cut", "select", "exits", "repair", "plan_cap"]
    # cut ships at its granted rung: nothing left to promote to.
    assert by["cut"]["rung"] == "R1" and by["cut"]["granted_rung"] == "R1"
    assert by["cut"]["source"] == "shipped" and by["cut"]["blockers"] == []
    # select ships at R0: the next rung is blocked by the gate and the missing evidence.
    assert by["select"]["rung"] == "R0" and by["select"]["granted_rung"] == "R2"
    assert any("stabilisation gate is shut" in b for b in by["select"]["blockers"])
    assert "no signed evidence report" in by["select"]["blockers"]


def test_a_demoted_rung_shows_its_source_and_time(b1_client) -> None:
    from src.storage import claude_rungs as cr

    cr.demote("cut", source="breaker", reason="test")
    cut = next(
        r for r in b1_client.get("/claude/rungs", headers=OWNER).json() if r["lever"] == "cut"
    )
    assert cut["rung"] == "R0" and cut["source"] == "breaker" and cut["set_at"] is not None
    assert cut["granted_rung"] == "R1"


# --- audits ---------------------------------------------------------------------------------


def test_audits_empty(b1_client) -> None:
    body = b1_client.get("/claude/audits", headers=OWNER).json()
    assert body["weeks"] == [] and body["consecutive_passes"] == 0 and body["needed"] == 4


def test_audits_report_weeks_and_the_run(b1_client) -> None:
    from src.storage.db import session_scope
    from src.storage.models import ClaimAuditItemRow, ClaimAuditSampleRow

    with session_scope() as s:
        for week, outcome in (("2026-W47", 1), ("2026-W48", 2)):
            sample = ClaimAuditSampleRow(week=week, outcome_id=outcome, packet_path="x")
            s.add(sample)
            s.flush()
            if week == "2026-W47":
                for n in range(8):
                    s.add(
                        ClaimAuditItemRow(
                            sample_id=sample.id,
                            n=n,
                            claim="c",
                            fact_ids=["BK1"],
                            verdict="supported",
                            note="",
                            auditor="ian",
                        )
                    )
    body = b1_client.get("/claude/audits", headers=OWNER).json()
    weeks = {w["week"]: w for w in body["weeks"]}
    assert weeks["2026-W47"]["factual"] == 8 and weeks["2026-W47"]["passed"] is True
    assert weeks["2026-W48"]["passed"] is None  # a sample unanswered
    assert body["consecutive_passes"] == 1 and body["needed"] == 4


# --- fences ---------------------------------------------------------------------------------


def test_the_b1_routes_need_the_owner(b1_client) -> None:
    for path in ("knowledge", "episodes", "rungs", "audits"):
        assert b1_client.get(f"/claude/{path}").status_code == 401


def test_the_b1_routes_write_nothing() -> None:
    import src.api.routers.claude_context as cc

    for fn in (cc.knowledge, cc.episodes, cc.rungs, cc.audits):
        src = inspect.getsource(fn)
        for token in ("session.add", ".add(", "commit", "command_session", "set_setting"):
            assert token not in src, f"{fn.__name__} contains {token}"
