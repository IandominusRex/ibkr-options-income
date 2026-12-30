"""GET /community/candidates: the weekly community scan's newest report, read-only and owner-only.

Every run file here is synthetic (written by this test into the redirected scan folder; nothing of
the checkout's ``data/``). The route reads plain JSON through ``src/api/community_files.py`` and
never imports the scan; an unreadable file is a 200 with a ``state``, never a 500."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src.api import community_files
from src.common.config import get_config
from tests.conftest import OWNER, _trading_db_client

ET = ZoneInfo("America/New_York")
RUN_DAY = date(2026, 12, 11)  # a Friday
# Sunday 13 December 2026, 10:00 ET: two days after the run
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=ET)

UNIVERSE = {
    "indexes": ["QQQ"],
    "watchlist": ["AAPL"],
    "would_own": ["MSFT"],
    "actively_wheeling": [],
    "sectors": {"AAPL": "tech", "QQQ": "index"},
}


def _ticker(symbol: str, **over: object) -> dict:
    """A synthetic ticker in the run file's own shape (``src/community/schemas.py``)."""
    row: dict = {
        "tally": {
            "symbol": symbol,
            "put_people": 3,
            "call_people": 1,
            "wheel_people": 0,
            "selling_people": 3,
            "people": 4,
            "mentions": 5,
            "sources": ["reddit:thetagang", "bluesky"],
        },
        "facts": {
            "symbol": symbol,
            "name": f"{symbol} Corp (synthetic)",
            "is_etf": False,
            "price": 52.5,
            "put_strike": 50.0,
            "put_delta": -0.2,
            "iv_pct": 41.0,
            "iv_rv": 1.3,
            "collateral_usd": 5000.0,
            "collateral_pct": None,
            "leveraged": False,
            "option_income_fund": False,
            "notes": [],
        },
        "baseline": {"verdict": "ADD", "reasons": ["passes every check"], "notes": []},
        "claude": {"verdict": "ADD", "reason": "synthetic", "sentences_removed": 0},
        "universe_lists": [],
        "suggested_lists": ["watchlist", "would_own"],
        "suggested_sector": "tech",
        "new_this_week": True,
        "added_by_you": False,
        "reserved": False,
        "from_screen": False,
        "pasted_pages": 0,
        "pasted_kinds": [],
        "group": "consider",
    }
    row.update(over)
    return row


def _run(day: date = RUN_DAY, tickers: list[dict] | None = None) -> dict:
    return {
        "day": day.isoformat(),
        "generated_at": f"{day.isoformat()}T17:30:00Z",
        "since": f"{(day - timedelta(days=7)).isoformat()}T17:30:00Z",
        "sources": [
            {"name": "Reddit", "status": "ok", "note": "", "posts": 40},
            {"name": "Bluesky", "status": "skipped", "note": "no feed", "posts": 0},
        ],
        "tickers": [_ticker("NVDA")] if tickers is None else tickers,
        "below_bar": [{"symbol": "ZZZ", "people": 1, "mentions": 1, "sources": ["bluesky"]}],
        "claude_status": "ok",
        "account_known": True,
        "market_open": True,
        "notes": ["synthetic note"],
        "screen": {
            "pool": 412,
            "passed": 180,
            "checked": 60,
            "dropped": {"price": 31},
            "unread": 2,
        },
    }


def _write(day: date, content: dict | str) -> Path:
    runs = community_files._resolve_dir() / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"community-{day.isoformat()}.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return path


@pytest.fixture()
def client(monkeypatch, tmp_path):
    from src.research.store.models import SymbolRow
    from src.research.store.session import init_research_db, research_session

    test_client = _trading_db_client(monkeypatch, tmp_path)
    init_research_db()
    with research_session() as s:
        for symbol in ("NVDA", "AAPL", "MSFT", "QQQ", "AMD"):
            s.add(SymbolRow(symbol=symbol, cik="1", name=f"{symbol} (synthetic)"))
    monkeypatch.setattr("src.api.routers.community._now_et", lambda: NOW)
    monkeypatch.setattr("src.api.routers.community.effective_universe", lambda: UNIVERSE)
    return test_client


def _get(client) -> dict:
    resp = client.get("/community/candidates", headers=OWNER)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_never_run_says_so_and_reads_enabled_from_config(client) -> None:
    body = _get(client)
    assert body["state"] == "never_run" and body["run"] is None
    assert body["age_days"] is None and body["stale"] is False
    assert body["enabled"] is get_config().community.enabled
    sched = body["schedule"]
    assert sched["run_day"] == "friday" and sched["run_time_et"] == "12:30"
    # Sunday 13 Dec: the next Friday slot is 18 Dec, 12:30 ET
    assert sched["next_due_et"].startswith("2026-12-18T12:30:00")


def test_an_ok_run_carries_its_names_and_their_groups(client) -> None:
    _write(RUN_DAY, _run(tickers=[_ticker("NVDA"), _ticker("AMD", group="watch")]))
    body = _get(client)
    assert body["state"] == "ok" and body["age_days"] == 2 and body["stale"] is False
    assert body["run_missed"] is False and body["unreadable_newer"] == []
    run = body["run"]
    assert run["day"] == "2026-12-11" and run["account_known"] is True
    assert [(t["symbol"], t["group"]) for t in run["tickers"]] == [
        ("NVDA", "consider"),
        ("AMD", "watch"),
    ]
    first = run["tickers"][0]
    assert first["python"]["verdict"] == "ADD" and first["claude"]["verdict"] == "ADD"
    assert first["why"]["put_people"] == 3 and first["why"]["new_this_week"] is True
    assert first["facts"]["put_strike"] == 50.0
    assert first["facts"]["collateral_pct"] is None  # unknown stays null, never 0
    assert run["screen"]["checked"] == 60 and run["below_bar"][0]["symbol"] == "ZZZ"
    assert [s["status"] for s in run["sources"]] == ["ok", "skipped"]


def test_a_run_with_no_names_is_ok_and_empty(client) -> None:
    _write(RUN_DAY, _run(tickers=[]))
    body = _get(client)
    assert body["state"] == "ok" and body["run"]["tickers"] == []


def test_a_run_older_than_a_week_and_the_wait_is_stale(client) -> None:
    wait = get_config().community.max_wait_days
    old = NOW.date() - timedelta(days=7 + wait + 1)
    _write(old, _run(day=old))
    body = _get(client)
    assert body["age_days"] == 7 + wait + 1 and body["stale"] is True
    just = NOW.date() - timedelta(days=7 + wait)
    _write(just, _run(day=just))  # newer file: exactly at the limit is not stale
    assert _get(client)["stale"] is False


def test_an_unreadable_newest_falls_back_to_the_older_readable_one(client) -> None:
    older = RUN_DAY - timedelta(days=7)
    _write(older, _run(day=older))
    _write(RUN_DAY, "{ this is not json")
    body = _get(client)
    assert body["state"] == "ok"
    assert body["unreadable_newer"] == ["2026-12-11"]
    assert body["run"]["day"] == "2026-12-04"


def test_a_file_that_is_json_but_not_a_report_is_unreadable_too(client) -> None:
    _write(RUN_DAY, {"day": "2026-12-11"})  # no generated_at, no since
    _write(RUN_DAY - timedelta(days=1), "[1, 2]")  # not an object
    body = _get(client)
    assert body["state"] == "unreadable" and body["run"] is None
    assert body["unreadable_newer"] == ["2026-12-11", "2026-12-10"]


def test_all_files_unreadable_is_a_200_with_a_state(client) -> None:
    _write(RUN_DAY, "")
    body = _get(client)
    assert body["state"] == "unreadable" and body["run"] is None
    assert body["unreadable_newer"] == ["2026-12-11"]


def test_a_file_whose_name_is_not_a_date_is_skipped(client) -> None:
    runs = community_files._resolve_dir() / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "community-latest.json").write_text("{}", encoding="utf-8")
    assert _get(client)["state"] == "never_run"


def test_an_older_file_without_a_group_reads_as_null(client) -> None:
    ticker = _ticker("NVDA")
    del ticker["group"]
    _write(RUN_DAY, _run(tickers=[ticker]))
    assert _get(client)["run"]["tickers"][0]["group"] is None


def test_an_unknown_group_word_reads_as_null_not_a_failure(client) -> None:
    _write(RUN_DAY, _run(tickers=[_ticker("NVDA", group="something_new")]))
    body = _get(client)
    assert body["state"] == "ok" and body["run"]["tickers"][0]["group"] is None


def test_a_missed_run_is_flagged_after_the_timeout(client, monkeypatch) -> None:
    _write(RUN_DAY - timedelta(days=7), _run(day=RUN_DAY - timedelta(days=7)))
    state = Path(community_files.SCHEDULER_STATE_FILE)
    state.write_text(json.dumps({"last_slot": "2026-12-11"}), encoding="utf-8")
    body = _get(client)  # a slot was spawned on the 11th and wrote no report; it is the 13th
    assert body["run_missed"] is True and body["run"]["day"] == "2026-12-04"
    # the same slot an hour after its start is still inside the timeout
    timeout = get_config().community.run_timeout_minutes
    monkeypatch.setattr(
        "src.api.routers.community._now_et",
        lambda: datetime(2026, 12, 11, 12, 30, tzinfo=ET) + timedelta(minutes=timeout - 1),
    )
    assert _get(client)["run_missed"] is False
    # and a report that arrived for that slot is not a miss
    _write(RUN_DAY, _run())
    monkeypatch.setattr("src.api.routers.community._now_et", lambda: NOW)
    assert _get(client)["run_missed"] is False


def test_an_unreadable_file_for_the_slot_is_unreadable_not_a_missed_run(client) -> None:
    """The slot did write a file (it just does not open): it is never both unreadable and "wrote no report"."""
    _write(RUN_DAY - timedelta(days=7), _run(day=RUN_DAY - timedelta(days=7)))
    _write(RUN_DAY, "{ this is not json")
    Path(community_files.SCHEDULER_STATE_FILE).write_text(
        json.dumps({"last_slot": "2026-12-11"}), encoding="utf-8"
    )
    body = _get(client)
    assert body["unreadable_newer"] == ["2026-12-11"]
    assert body["run_missed"] is False


def test_an_unreadable_older_file_does_not_hide_a_missed_slot(client) -> None:
    _write(RUN_DAY - timedelta(days=7), "")
    Path(community_files.SCHEDULER_STATE_FILE).write_text(
        json.dumps({"last_slot": "2026-12-11"}), encoding="utf-8"
    )
    body = _get(client)
    assert body["state"] == "unreadable" and body["run_missed"] is True


def test_a_missed_first_run_with_no_report_at_all(client) -> None:
    Path(community_files.SCHEDULER_STATE_FILE).write_text(
        json.dumps({"last_slot": "2026-12-11"}), encoding="utf-8"
    )
    body = _get(client)
    assert body["state"] == "never_run" and body["run_missed"] is True


def test_a_damaged_scheduler_file_is_no_slot(client) -> None:
    Path(community_files.SCHEDULER_STATE_FILE).write_text("not json", encoding="utf-8")
    assert _get(client)["run_missed"] is False


def _addable(client, symbol: str, **over: object) -> dict:
    _write(RUN_DAY, _run(tickers=[_ticker(symbol, **over)]))
    return _get(client)["run"]["tickers"][0]


def test_a_name_outside_the_research_directory_cannot_be_added(client) -> None:
    row = _addable(client, "QQQQ")
    assert row["known_to_research"] is False
    assert row["addable"] == {
        "watchlist": False,
        "would_own": False,
        "reason_not": "not_in_research",
    }


def test_a_name_reserved_for_the_spreads_book_cannot_be_added(client) -> None:
    flagged = _addable(client, "AMD", reserved=True)
    assert flagged["reserved"] is True and flagged["addable"]["reason_not"] == "reserved"
    assert flagged["addable"]["watchlist"] is False and flagged["addable"]["would_own"] is False
    # the book's own underlyings are reserved even when the run did not say so
    spy = _addable(client, "SPY")
    assert spy["reserved"] is True and spy["addable"]["reason_not"] == "reserved"


def test_only_an_index_suggestion_says_index(client) -> None:
    row = _addable(client, "AMD", suggested_lists=["indexes"])
    assert row["addable"] == {"watchlist": False, "would_own": False, "reason_not": "index"}


def test_a_known_name_is_addable_to_both_lists(client) -> None:
    row = _addable(client, "NVDA")
    assert row["known_to_research"] is True
    assert row["addable"] == {"watchlist": True, "would_own": True, "reason_not": None}


def test_a_list_the_name_is_already_on_is_not_addable_again(client) -> None:
    on_watchlist = _addable(client, "AAPL")
    assert on_watchlist["lists_now"] == ["watchlist"]
    assert on_watchlist["addable"] == {"watchlist": False, "would_own": True, "reason_not": None}
    on_would_own = _addable(client, "MSFT")
    assert on_would_own["addable"] == {"watchlist": True, "would_own": False, "reason_not": None}


def test_lists_now_and_the_sector_tag_come_from_the_effective_universe(client) -> None:
    row = _addable(client, "AAPL", universe_lists=[])  # the run saw it on no list; it is on one now
    assert row["lists_at_run"] == [] and row["lists_now"] == ["watchlist"]
    assert row["sector_tag_now"] == "tech"
    assert _addable(client, "NVDA")["sector_tag_now"] is None  # no tag: the page must warn


def test_an_unreadable_research_directory_never_offers_an_add(client, monkeypatch) -> None:
    from sqlalchemy.exc import OperationalError

    def broken(*_a: object, **_k: object) -> None:
        raise OperationalError("select", {}, Exception("locked"))

    monkeypatch.setattr("sqlalchemy.orm.Session.get", broken)
    _write(RUN_DAY, _run())
    row = _get(client)["run"]["tickers"][0]
    assert row["addable"]["reason_not"] == "not_in_research"


def test_the_route_needs_the_owner_token(client) -> None:
    assert client.get("/community/candidates").status_code in (401, 403)


def test_the_route_writes_nothing(client) -> None:
    _write(RUN_DAY, _run())
    folder = community_files._resolve_dir()
    before = sorted((p.name, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file())
    _get(client)
    after = sorted((p.name, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file())
    assert before == after


def test_the_universe_review_is_served_remove_first(client) -> None:
    """The weekly rubric verdicts on the operator's own names (W-14), which only the report had."""

    def row(symbol: str, verdict: str, *levels: str, kept: bool = False) -> dict:
        return {
            "symbol": symbol,
            "name": "",
            "lists": ["watchlist"],
            "verdict": verdict,
            "rows": [{"name": "size", "level": lv, "text": "synthetic"} for lv in levels],
            "kept_by_operator": kept,
            "line": f"{symbol} line",
        }

    review = [
        row("AAPL", "KEEP", "keep"),
        row("MSFT", "WATCH", "watch", "unmeasured"),
        row("QQQ", "REMOVE", "remove", kept=True),
    ]
    _write(RUN_DAY, _run() | {"universe": review})
    got = _get(client)["run"]["universe"]
    assert [(u["symbol"], u["verdict"]) for u in got] == [
        ("QQQ", "REMOVE"),
        ("MSFT", "WATCH"),
        ("AAPL", "KEEP"),
    ]
    assert got[0]["kept_by_operator"] is True and got[0]["line"] == "QQQ line"
    assert [u["unmeasured"] for u in got] == [0, 1, 0]


def test_a_run_from_before_the_universe_review_has_none(client) -> None:
    _write(RUN_DAY, _run())
    assert _get(client)["run"]["universe"] == []
