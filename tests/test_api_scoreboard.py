"""Run 2 foundations Task 14: GET /scoreboard, read-only over the trading DB."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import OWNER, _account_dict


def test_scoreboard_with_no_boundary_is_unmeasured(client) -> None:
    body = client.get("/scoreboard", headers=OWNER).json()
    assert body["run"] is None and body["mandate"]["state"] == "unmeasured"
    assert body["gaps"] == ["no run boundary marked"]
    assert [p["name"] for p in body["protections"]][:2] == ["envelope enforce", "slow breaker"]
    assert len(body["protections"]) == 8


def test_api_scoreboard_reads_only(client) -> None:
    from src.storage import run_boundary
    from src.storage.db import session_scope
    from src.storage.models import JournalRow, MandateDayRow, PortfolioSnapshotRow

    now = datetime.now(UTC)
    run_boundary.mark_boundary(2, now - timedelta(days=3), 100_000.0)
    with session_scope() as s:
        s.add(
            PortfolioSnapshotRow(
                captured_at=now.replace(tzinfo=None),
                source="monitor",
                account=_account_dict(101_000.0, 1.0),
                positions=[],
            )
        )

    def counts() -> tuple[int, int, int]:
        with session_scope() as s:
            return (
                s.query(MandateDayRow).count(),
                s.query(JournalRow).count(),
                s.query(PortfolioSnapshotRow).count(),
            )

    before = counts()
    resp = client.get("/scoreboard", headers=OWNER)
    assert resp.status_code == 200
    body = resp.json()
    for key in (
        "run", "start", "today", "nlv_usd", "return_pct", "bench_return_pct", "excess_pct",
        "drawdown_pct", "bench_drawdown_pct", "mandate", "beta20", "beta60", "by_book", "legs",
        "put_write_pct", "funds", "run1_line", "gaps", "protections",
    ):  # fmt: skip
        assert key in body, key
    assert body["run"] == 2
    assert set(body["by_book"]) >= {"wheel", "manual", "les", "hedge", "value"}
    assert counts() == before  # the route wrote nothing


def test_the_scoreboard_needs_the_owner_token(client) -> None:
    assert client.get("/scoreboard").status_code in (401, 403)
