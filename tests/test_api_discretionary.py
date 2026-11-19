"""Run 2 foundations Task 23: ``GET /discretionary/intents/{id}`` and ``GET /discretionary/budget``
are read-only views of the operator's manual order intents."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import OWNER

NUMBERS = {
    "over_budget": False,
    "s10_before": 6.0,
    "s10_after": 7.2,
    "s20_before": 12.0,
    "s20_after": 14.4,
    "uew_before": 0.9,
    "uew_after": 0.98,
    "t20_before": 8.0,
    "t20_after": 8.6,
    "s10_limit": 15.0,
    "s20_limit": 25.0,
    "uew_limit": 1.25,
    "t20_limit": None,
    "budget": 5.0,
    "budget_used_before": 1.0,
    "budget_used_after": 2.2,
    "budget_left_before": 4.0,
    "budget_left_after": 2.8,
    "mid": 800.0,
    "measured_at": "2026-11-19T15:00:00+00:00",
}


def _intent(side: str = "BUY", **set_) -> int:
    from src.storage import discretionary as disc

    iid = disc.create_intent(side, "NVDA", 10, "web")
    if set_:
        assert disc.set_status(iid, set_.pop("status", "pending"), **set_)
    return iid


def test_an_intent_reads_back_with_its_numbers(client) -> None:
    iid = _intent(numbers=NUMBERS)
    body = client.get(f"/discretionary/intents/{iid}", headers=OWNER).json()
    assert (body["id"], body["side"], body["symbol"], body["qty"]) == (iid, "BUY", "NVDA", 10)
    assert body["status"] == "pending" and body["requested_by"] == "web"
    assert body["numbers"]["s10_before"] == 6.0 and body["numbers"]["s10_after"] == 7.2
    assert body["numbers"]["t20_limit"] is None and body["numbers"]["budget_left_after"] == 2.8
    assert body["reasons"] == []
    created = datetime.fromisoformat(body["created_at"])
    assert datetime.fromisoformat(body["expires_at"]) - created == timedelta(minutes=10)


def test_a_refused_intent_lists_its_reason_codes(client) -> None:
    decision = _intent(
        status="refused", result="refused: shock_budget, discretionary_unmeasured", numbers={}
    )
    body = client.get(f"/discretionary/intents/{decision}", headers=OWNER).json()
    assert body["status"] == "refused"
    assert body["reasons"] == ["shock_budget", "discretionary_unmeasured"]
    at_send = _intent(status="refused", result="BUY 10 NVDA refused at send time: s20_budget")
    sent = client.get(f"/discretionary/intents/{at_send}", headers=OWNER).json()
    assert sent["reasons"] == ["s20_budget"]
    away = _intent(status="refused", result="broker not connected: nothing was sent")
    gone = client.get(f"/discretionary/intents/{away}", headers=OWNER).json()
    assert gone["reasons"] == [] and "broker not connected" in gone["result"]


def test_a_sent_intent_carries_its_ref_reason_and_result(client) -> None:
    iid = _intent(
        status="sent", reason="earnings drift, sized half", order_ref="manual:1", numbers=NUMBERS
    )
    body = client.get(f"/discretionary/intents/{iid}", headers=OWNER).json()
    assert body["status"] == "sent" and body["order_ref"] == "manual:1"
    assert body["reason"] == "earnings drift, sized half" and body["decided_at"] is not None


def test_a_pending_intent_past_ten_minutes_reads_expired(client) -> None:
    from src.storage.db import session_scope
    from src.storage.models import DiscretionaryIntentRow

    iid = _intent()
    with session_scope() as s:
        row = s.get(DiscretionaryIntentRow, iid)
        assert row is not None
        row.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=11)
    assert client.get(f"/discretionary/intents/{iid}", headers=OWNER).json()["status"] == "expired"


def test_the_budget_is_the_newest_stored_measurement_with_its_time(client) -> None:
    empty = client.get("/discretionary/budget", headers=OWNER).json()
    assert empty["budget_points"] == 5.0 and empty["s10_target2_pct"] == 10.0
    assert empty["used_points"] is None and empty["left_points"] is None
    assert empty["measured_at"] is None
    _intent(numbers={**NUMBERS, "budget_used_before": 0.5})
    newest = _intent(numbers=NUMBERS)
    _intent("SELL", numbers={"over_budget": False})  # a sale carries no budget
    body = client.get("/discretionary/budget", headers=OWNER).json()
    assert body["intent_id"] == newest and body["used_points"] == 1.0 and body["left_points"] == 4.0
    assert body["measured_at"].startswith("2026-11-19T15:00:00")


def test_unknown_and_unauthenticated(client) -> None:
    assert client.get("/discretionary/intents/9999", headers=OWNER).status_code == 404
    assert client.get("/discretionary/intents/1").status_code in (401, 403)
    assert client.get("/discretionary/budget").status_code in (401, 403)


def test_the_routes_write_nothing(client) -> None:
    from src.storage.db import session_scope
    from src.storage.models import AppCommandRow, DiscretionaryIntentRow

    iid = _intent(numbers=NUMBERS)

    def counts() -> tuple[int, int, str]:
        with session_scope() as s:
            row = s.get(DiscretionaryIntentRow, iid)
            assert row is not None
            return (
                s.query(DiscretionaryIntentRow).count(),
                s.query(AppCommandRow).count(),
                row.status,
            )

    before = counts()
    client.get(f"/discretionary/intents/{iid}", headers=OWNER)
    client.get("/discretionary/budget", headers=OWNER)
    assert counts() == before
    assert client.post("/discretionary/budget", headers=OWNER).status_code in (404, 405)
    assert client.post(f"/discretionary/intents/{iid}", headers=OWNER).status_code in (404, 405)
