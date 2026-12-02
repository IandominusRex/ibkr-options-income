"""Mastermind B2 Task 17 (R-E1): ``GET /claude/plan``, the day's plan read-only.

The plan comes from ``data/mastermind.db`` through ``src/common/brief_view.py`` (``mode=ro``) and the
availability counts from the trading database's ``plan_cap_records`` through the API's own
read-only session. The response carries no positional id of a brief (``EV3``, a falsifier's fact id).
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.common import brief_view
from src.mastermind import store
from tests.conftest import OWNER

NOW = datetime(2026, 12, 2, 15, tzinfo=UTC)  # Wednesday 10:00 ET: a session
D = date(2026, 12, 2)
BRIEF_AT = datetime(2026, 12, 1, 22, 30)  # naive UTC: Tuesday 17:30 ET


@pytest.fixture()
def plan_client(client, monkeypatch):
    import src.api.routers.claude_context as cc

    monkeypatch.setattr(cc, "_now", lambda: NOW)
    return client


@pytest.fixture()
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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


def _brief(**kw: object) -> int:
    base: dict[str, object] = {
        "run_id": 1,
        "kind": "brief",
        "day": D,
        "created_at": BRIEF_AT,
        "backend": "cli",
        "model": "opus",
        "effort": "high",
        "prompt_version": "v1",
        "thesis": "Quiet tape; keep the wheel small into the print.",
        "regime_read": "calm",
        "would_ease": False,
        "latency_ms": 91_000,
        "cost_usd": 1.25,
        "facts": {"LV1": ["gex.SPY.put_wall", "SPY close 600", [600.0], 600.0]},
        "falsifiers": [{"fact": "LV1", "direction": "below", "level": 590.0}],
    }
    base.update(kw)
    return _add(store.MmBriefRow(**base))


def _item(brief: int, symbol: str, stance: str, lots: int = 0, **kw: object) -> None:
    _add(
        store.MmPlanItemRow(
            brief_id=brief, day=D, symbol=symbol, stance=stance, max_new_lots=lots, **kw
        )
    )


def _record(day: date, *, deterministic: int, review: int, with_plan: int, backend: str | None):
    from src.storage.db import session_scope
    from src.storage.models import PlanCapRecordRow

    with session_scope() as s:
        s.add(
            PlanCapRecordRow(
                day=day,
                phase="queue",
                candidate_id=f"c{day}{deterministic}{review}{with_plan}{backend}",
                underlying="NVDA",
                deterministic=deterministic,
                plan_state="plan",
                review_backend=backend,
                review_cut=review,
                with_plan=with_plan,
            )
        )


def test_the_route_reads_without_a_mastermind_db(plan_client) -> None:
    resp = plan_client.get("/claude/plan", headers=OWNER)
    assert resp.status_code == 200
    body = resp.json()
    assert body["day"] == "2026-12-02"
    assert body["state"] == "missing" and body["cause"] == "no_plan"
    assert body["enabled"] is False  # ships off
    assert body["brief"] is None and body["thesis"] is None and body["check"] is None
    assert body["items"] == [] and body["hp"] is None
    assert len(body["days"]) == 20
    assert all(d["state"] == "missing" for d in body["days"])
    assert body["availability"] == {
        "sessions": 0,
        "rows": 0,
        "would_bind": 0,
        "would_bind_without_review": 0,
    }


def test_the_route_needs_the_owner(plan_client) -> None:
    assert plan_client.get("/claude/plan").status_code == 401


def test_the_route_shows_todays_items_and_the_check(plan_client, mmdb) -> None:
    brief = _brief()
    _item(brief, "NVDA", "no_adds", reasons=["MK1"], until_event="EV3")
    _item(
        brief,
        "AAPL",
        "hold",
        2,
        until_day=date(2026, 12, 4),
        falsifier={"fact": "LV1", "direction": "below", "level": 590.0},
    )
    _add(
        store.MmCheckRow(
            run_id=2,
            day=D,
            created_at=datetime(2026, 12, 2, 13, 45),
            flags=[{"symbol": "NVDA", "cause": "gap", "detail": "pre-market 120 against 110"}],
            falsifiers=[{"fact": "LV1", "state": "held"}, {"fact": "LV1", "state": "fired"}],
            unmeasured=["news"],
        )
    )
    body = plan_client.get("/claude/plan", headers=OWNER).json()
    assert body["state"] == "plan" and body["cause"] is None
    brief_out = body["brief"]
    assert brief_out["created_at"].startswith("2026-12-01T22:30:00")
    assert {k: v for k, v in brief_out.items() if k != "created_at"} == {
        "model": "opus",
        "effort": "high",
        "prompt_version": "v1",
        "latency_ms": 91_000,
        "cost_usd": 1.25,
    }
    assert body["thesis"].startswith("Quiet tape") and body["regime_read"] == "calm"
    assert body["would_ease"] is False
    items = {i["symbol"]: i for i in body["items"]}
    assert list(items) == ["AAPL", "NVDA"]
    assert items["NVDA"]["stance"] == "no_adds"
    assert items["NVDA"]["until"] is None and items["NVDA"]["until_event"] is True
    assert items["AAPL"]["max_new_lots"] == 2 and items["AAPL"]["until"] == "2026-12-04"
    assert items["AAPL"]["until_event"] is False
    assert items["AAPL"]["falsifier"] == {
        "key": "gex.SPY.put_wall",
        "direction": "below",
        "level": 590.0,
    }
    assert items["NVDA"]["falsifier"] is None
    check = body["check"]
    assert check["flags"] == [
        {"symbol": "NVDA", "cause": "gap", "detail": "pre-market 120 against 110"}
    ]
    level = {"key": "gex.SPY.put_wall", "direction": "below", "level": 590.0}
    # The thesis's falsifier first, then the name's: the order the check stored them in.
    assert check["falsifiers"] == [
        {"symbol": None, **level, "state": "held"},
        {"symbol": "AAPL", **level, "state": "fired"},
    ]
    assert check["unmeasured"] == ["news"]
    assert body["days"][-1] == {"day": "2026-12-02", "state": "plan", "cause": None}


def test_a_hold_count_is_shown_as_clamped_as_plan_view_reads_it(plan_client, mmdb) -> None:
    from src.common.config import get_config

    limit = get_config().mastermind.max_new_lots
    brief = _brief()
    _item(brief, "NVDA", "hold", limit + 30)
    _item(brief, "AAPL", "hold", 2)
    items = {i["symbol"]: i for i in plan_client.get("/claude/plan", headers=OWNER).json()["items"]}
    assert items["NVDA"]["max_new_lots"] == limit and items["AAPL"]["max_new_lots"] == 2


def test_no_positional_id_of_the_brief_reaches_the_response(plan_client, mmdb) -> None:
    brief = _brief()
    _item(brief, "NVDA", "hold", 1, reasons=["MK1", "EV3"], until_event="EV3")
    _add(
        store.MmCheckRow(run_id=2, day=D, falsifiers=[{"fact": "LV1", "state": "fired"}], flags=[])
    )
    text = json.dumps(plan_client.get("/claude/plan", headers=OWNER).json())
    for positional in ("EV3", "MK1", "LV1", "reasons", '"fact"'):
        assert positional not in text


def test_a_check_falsifier_with_no_brief_match_is_left_out(plan_client, mmdb) -> None:
    _item(_brief(), "NVDA", "hold", 1)
    _add(store.MmCheckRow(run_id=2, day=D, falsifiers=[{"fact": "LV9", "state": "fired"}]))
    assert plan_client.get("/claude/plan", headers=OWNER).json()["check"]["falsifiers"] == []


def test_the_default_day_is_the_next_session_when_today_is_not_one(
    plan_client, monkeypatch
) -> None:
    import src.api.routers.claude_context as cc

    monkeypatch.setattr(cc, "_now", lambda: datetime(2026, 12, 5, 15, tzinfo=UTC))  # Saturday
    assert plan_client.get("/claude/plan", headers=OWNER).json()["day"] == "2026-12-07"


def test_the_day_can_be_asked_for(plan_client, mmdb) -> None:
    body = plan_client.get("/claude/plan?day=2026-12-01", headers=OWNER).json()
    assert body["day"] == "2026-12-01"
    assert body["days"][-1]["day"] == "2026-12-01"
    assert plan_client.get("/claude/plan?day=nonsense", headers=OWNER).status_code == 422


def test_the_missing_strip_is_twenty_sessions_oldest_first_with_causes(plan_client, mmdb) -> None:
    _add(store.MmRunRow(kind="brief", day=date(2026, 12, 1), status="missing", cause="budget"))
    days = plan_client.get("/claude/plan", headers=OWNER).json()["days"]
    assert len(days) == 20
    assert [d["day"] for d in days] == sorted(d["day"] for d in days)
    assert days[-1]["day"] == "2026-12-02"
    assert days[-2] == {"day": "2026-12-01", "state": "missing", "cause": "budget"}
    assert date.fromisoformat(days[0]["day"]).weekday() < 5


def test_enabled_follows_the_config(plan_client, monkeypatch) -> None:
    from src.common.config import get_config

    monkeypatch.setattr(get_config().mastermind, "enabled", True)
    assert plan_client.get("/claude/plan", headers=OWNER).json()["enabled"] is True


def test_availability_counts_the_last_twenty_sessions_of_queue_rows(plan_client) -> None:
    # Two sessions: one lot the review left whole that the plan would cut, one the review cut
    # anyway, one the plan would not touch, one where the review was absent.
    _record(date(2026, 11, 30), deterministic=5, review=5, with_plan=2, backend="cli")
    _record(date(2026, 11, 30), deterministic=5, review=3, with_plan=1, backend="cli")
    _record(date(2026, 12, 1), deterministic=4, review=4, with_plan=4, backend="cli")
    _record(date(2026, 12, 1), deterministic=4, review=3, with_plan=2, backend=None)
    assert plan_client.get("/claude/plan", headers=OWNER).json()["availability"] == {
        "sessions": 2,
        "rows": 4,
        "would_bind": 3,
        "would_bind_without_review": 2,
    }


def test_availability_keeps_to_the_last_twenty_sessions(plan_client) -> None:
    for n in range(25):
        _record(
            date(2026, 11, 1) + timedelta(days=n),
            deterministic=1,
            review=1,
            with_plan=1,
            backend="cli",
        )
    a = plan_client.get("/claude/plan", headers=OWNER).json()["availability"]
    assert a["sessions"] == 20 and a["rows"] == 20


def test_the_route_writes_nothing() -> None:
    import src.api.routers.claude_context as cc

    src = inspect.getsource(cc.plan)
    for token in ("session.add", ".add(", "commit", "command_session", "set_setting"):
        assert token not in src


def test_the_thesis_carries_no_positional_id(plan_client, mmdb) -> None:
    """Review fix F6 (ruling E4): ``NM4`` and ``EV2`` mean nothing outside the call that wrote
    them, so the thesis is returned with each one replaced by ``[ref]``."""
    _brief(thesis="NM4 fell below EV2's level")
    body = plan_client.get("/claude/plan", headers=OWNER).json()
    assert body["thesis"] == "[ref] fell below [ref]'s level"
