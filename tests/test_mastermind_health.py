"""Week review Task 21 (spec §9.2 item 7): one Mastermind health line in the EOD message.

``brief_view.health(day)`` reads the plan day's runs and rows; ``format_mastermind_health`` writes
the one line; the EOD message carries it when the Mastermind is on. No Telegram is reached."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.common import brief_view
from src.common.brief_view import HealthView
from src.mastermind import store
from src.notify.formatters import format_eod_summary, format_mastermind_health

# 2026-12-02 is a Wednesday: the plan day. Its brief ran the evening before (17:30 ET = 22:30Z).
PLAN_DAY = date(2026, 12, 2)
EVENING = datetime(2026, 12, 1, 22, 30)  # naive UTC, as the store writes it
CHECK_AT = datetime(2026, 12, 2, 13, 45)  # 08:45 ET


@pytest.fixture
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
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


def _run(
    kind: str, status: str, cause: str | None = None, *, started: datetime, finished: datetime
) -> None:
    _add(
        store.MmRunRow(
            kind=kind,
            day=PLAN_DAY,
            status=status,
            cause=cause,
            started_at=started,
            finished_at=finished,
        )
    )


def _brief(kind: str = "brief", *, cost: float | None = None, dropped: dict | None = None) -> int:
    return _add(
        store.MmBriefRow(
            run_id=1,
            kind=kind,
            day=PLAN_DAY,
            created_at=EVENING,
            backend="cli",
            failed=False,
            cost_usd=cost,
            dropped=dropped or {},
        )
    )


def _item(brief_id: int, symbol: str) -> None:
    _add(
        store.MmPlanItemRow(
            brief_id=brief_id, day=PLAN_DAY, symbol=symbol, stance="hold", max_new_lots=1
        )
    )


def _a_good_day() -> None:
    """An on-time brief with 3 items (one removed sentence, one removed id), a check and one
    $0.42 amendment (which removed one more)."""
    _run("brief", "ok", started=EVENING, finished=EVENING.replace(minute=33))
    brief = _brief(dropped={"thesis_sentences": 1, "invalid_ids": 1, "bad_lots": 4})
    for sym in ("NVDA", "AMD", "PLTR"):
        _item(brief, sym)
    _run("check", "ok", started=CHECK_AT, finished=CHECK_AT.replace(minute=46))
    _brief("amend", cost=0.42, dropped={"ungrounded": 1})


def test_the_health_line_reports_a_good_day(mmdb: Path) -> None:
    _a_good_day()
    health = brief_view.health(PLAN_DAY)
    assert health == HealthView(
        brief="ok",
        brief_cause=None,
        late=False,
        check="ok",
        amendments=1,
        amend_cost_usd=0.42,
        items=3,
        grounding_removed=3,  # a dropped item count (bad_lots) is not a grounding removal
    )
    assert (
        format_mastermind_health(health)
        == "Mastermind: brief ok · check ok · 1 amendment ($0.42) · 3 items · 3 removed"
    )


def test_the_health_line_says_late(mmdb: Path) -> None:
    """R-16: a brief whose ok run finished at or after 07:00 ET on the plan day is late."""
    _run("brief", "ok", started=EVENING, finished=datetime(2026, 12, 2, 12, 5))  # 07:05 ET
    assert brief_view.health(PLAN_DAY).late is True  # type: ignore[union-attr]
    line = format_mastermind_health(brief_view.health(PLAN_DAY))
    assert line.startswith("Mastermind: brief ok (late) · ")

    # exactly 07:00 ET (12:00Z) is late; one minute before is not
    with store.mastermind_session() as s:
        s.query(store.MmRunRow).delete()
    _run("brief", "ok", started=EVENING, finished=datetime(2026, 12, 2, 12, 0))
    assert brief_view.health(PLAN_DAY).late is True  # type: ignore[union-attr]
    with store.mastermind_session() as s:
        s.query(store.MmRunRow).delete()
    _run("brief", "ok", started=EVENING, finished=datetime(2026, 12, 2, 11, 59))
    assert brief_view.health(PLAN_DAY).late is False  # type: ignore[union-attr]


def test_the_health_line_names_a_failed_briefs_cause(mmdb: Path) -> None:
    _run(
        "brief",
        "missing",
        "usage_limit",
        started=EVENING,
        finished=EVENING.replace(second=2),
    )
    health = brief_view.health(PLAN_DAY)
    assert health is not None and health.brief == "missing" and health.brief_cause == "usage_limit"
    line = format_mastermind_health(health)
    assert line.startswith("Mastermind: brief missing (usage_limit) · ")
    assert "check not run" in line and "no amendments" in line and "0 items" in line


def test_an_unreadable_record_says_so(mmdb: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert format_mastermind_health(None) == "Mastermind: record unreadable"
    junk = mmdb.parent / "junk.db"
    junk.write_bytes(b"not a database")
    monkeypatch.setattr(brief_view, "_path", lambda: junk)
    assert brief_view.health(PLAN_DAY) is None
    monkeypatch.setattr(brief_view, "_path", lambda: mmdb.parent / "absent.db")
    assert brief_view.health(PLAN_DAY) is None


def test_the_line_pluralises_and_hides_an_unknown_cost() -> None:
    health = HealthView("ok", None, False, "ok", 2, None, 1, 0)
    assert format_mastermind_health(health) == (
        "Mastermind: brief ok · check ok · 2 amendments · 1 item · 0 removed"
    )


def test_the_eod_message_carries_the_line() -> None:
    from tests.test_eod import _make_eod_summary

    line = "Mastermind: brief ok · check ok · no amendments · 9 items · 0 removed"
    text = format_eod_summary(_make_eod_summary(), None, mastermind_line=line)
    assert "Mastermind: brief ok" in text and "9 items" in text
    # no line passed: the message is what it was
    assert format_eod_summary(_make_eod_summary(), None) == format_eod_summary(
        _make_eod_summary(), None, mastermind_line=None
    )
    assert "Mastermind" not in format_eod_summary(_make_eod_summary(), None)


def _sent_text(summary: object, *, enabled: bool = True, health: object = None) -> str:
    """The text ``_send_eod_telegram`` hands the (mocked) bot; *health* replaces
    ``brief_view.health`` when given."""
    from src.orchestrator import eod_report

    bot = AsyncMock()
    cfg = MagicMock()
    cfg.secrets.telegram_bot_token = "t"
    cfg.secrets.telegram_chat_id = "1"
    cfg.mastermind.enabled = enabled
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=bot)
    ctx.__aexit__ = AsyncMock(return_value=None)
    with (
        patch.object(eod_report, "get_config", return_value=cfg),
        patch.object(eod_report, "Bot", return_value=ctx),
    ):
        if health is not None:
            with patch.object(brief_view, "health", health):
                asyncio.run(eod_report._send_eod_telegram(summary, None))  # type: ignore[arg-type]
        else:
            asyncio.run(eod_report._send_eod_telegram(summary, None))  # type: ignore[arg-type]
    return str(bot.send_message.call_args.kwargs["text"])


def test_the_eod_send_reads_the_current_days_health(mmdb: Path) -> None:
    """The EOD runs after the close of *today*; the plan it reports on is today's (the brief
    written the evening before, today's check and amendments)."""
    from tests.test_eod import _make_eod_summary

    _a_good_day()
    text = _sent_text(_make_eod_summary(date=PLAN_DAY))
    assert "Mastermind: brief ok" in text and "3 items" in text
    # the day before has no plan: the same line reads as a day without a brief
    other = _sent_text(_make_eod_summary(date=date(2026, 12, 1)))
    assert "no brief run" in other


def test_the_eod_message_has_no_line_when_the_mastermind_is_off(mmdb: Path) -> None:
    from tests.test_eod import _make_eod_summary

    _a_good_day()
    assert "Mastermind" not in _sent_text(_make_eod_summary(date=PLAN_DAY), enabled=False)


def test_a_failing_health_read_leaves_the_message_unchanged(mmdb: Path) -> None:
    from tests.test_eod import _make_eod_summary

    summary = _make_eod_summary(date=PLAN_DAY)
    boom = MagicMock(side_effect=RuntimeError("boom"))
    assert "Mastermind" not in _sent_text(summary, health=boom)  # never raises
