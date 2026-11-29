"""Mastermind B2 Task 5: the trading path's only view of the plan (spec §12)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.common import plan_view
from src.mastermind import store

# 2026-12-01 is a Tuesday; 15:00Z is 10:00 ET.
NOW = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(plan_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _brief(
    *,
    day: date = TODAY,
    kind: str = "brief",
    backend: str = "cli",
    failed: bool = False,
    at: datetime = datetime(2026, 11, 30, 22, 30),
    names: list[str] | None = None,
) -> int:
    with store.mastermind_session() as s:
        row = store.MmBriefRow(
            run_id=1,
            kind=kind,
            day=day,
            backend=backend,
            failed=failed,
            created_at=at,
            names=names or [],
        )
        s.add(row)
        s.flush()
        return int(row.id)


def _item(brief_id: int, symbol: str, stance: str, lots: int, *, day: date = TODAY) -> None:
    with store.mastermind_session() as s:
        s.add(
            store.MmPlanItemRow(
                brief_id=brief_id, day=day, symbol=symbol, stance=stance, max_new_lots=lots
            )
        )


def test_no_file_reads_as_no_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan_view, "_path", lambda: tmp_path / "absent.db")
    assert plan_view.csp_caps(["NVDA"], NOW) == {}
    assert plan_view.hp_letter(1, {"A"}, NOW) == "N"
    assert plan_view.amended_since("NVDA", NOW) is False


def test_stances_map_to_caps(mmdb: Path) -> None:
    b = _brief()
    _item(b, "NVDA", "no_adds", 3)
    _item(b, "AMD", "reduce", 2)
    _item(b, "MSFT", "hold", 2)
    _item(b, "AAPL", "add", 4)
    caps = plan_view.csp_caps(["nvda", "AMD", "MSFT", "AAPL", "TSLA"], NOW)
    assert caps["NVDA"] == plan_view.PlanCap("no_adds", 0, b)
    assert caps["AMD"].cap == 0
    assert caps["MSFT"].cap == 2
    assert caps["AAPL"].cap is None  # add: recorded, no effect
    assert "TSLA" not in caps


def test_hold_is_clamped_to_the_config_limit(mmdb: Path) -> None:
    b = _brief()
    _item(b, "MSFT", "hold", 10_000)
    assert plan_view.csp_cap("MSFT", NOW).cap == 20  # mastermind.max_new_lots


@pytest.mark.parametrize(
    "kwargs",
    [{"backend": "ollama"}, {"failed": True}, {"day": date(2026, 11, 30)}],
)
def test_only_todays_cli_plans_are_read(mmdb: Path, kwargs: dict) -> None:
    b = _brief(**kwargs)
    _item(b, "NVDA", "no_adds", 0, day=kwargs.get("day", TODAY))
    assert plan_view.csp_cap("NVDA", NOW) is None


def test_an_amendment_supersedes_the_brief(mmdb: Path) -> None:
    b = _brief()
    _item(b, "NVDA", "no_adds", 0)
    a = _brief(kind="amend", at=datetime(2026, 12, 1, 14, 50), names=["NVDA"])
    _item(a, "NVDA", "hold", 1)
    assert plan_view.csp_cap("NVDA", NOW) == plan_view.PlanCap("hold", 1, a)


@pytest.mark.parametrize("stance,lots", [("raise", 2), ("hold", -1)])
def test_a_bad_stored_item_is_ignored(mmdb: Path, stance: str, lots: int) -> None:
    b = _brief()
    _item(b, "NVDA", stance, lots)
    assert plan_view.csp_cap("NVDA", NOW) is None


def test_an_unreadable_file_reads_as_no_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database")
    monkeypatch.setattr(plan_view, "_path", lambda: bad)
    assert plan_view.csp_caps(["NVDA"], NOW) == {}
    assert plan_view.hp_letter(1, {"A"}, NOW) == "N"


def test_amended_since_reads_todays_cli_amendments_after_the_instant(mmdb: Path) -> None:
    _brief(kind="amend", at=datetime(2026, 12, 1, 14, 40), names=["NVDA"])
    assert plan_view.amended_since("nvda", datetime(2026, 12, 1, 14, 30, tzinfo=UTC))
    assert not plan_view.amended_since("NVDA", datetime(2026, 12, 1, 14, 45, tzinfo=UTC))
    assert not plan_view.amended_since("AMD", datetime(2026, 12, 1, 14, 30, tzinfo=UTC))


def _letter(brief_id: int, menu_id: int, letter: str, *, day: date = TODAY) -> None:
    with store.mastermind_session() as s:
        s.add(store.MmHpLetterRow(brief_id=brief_id, day=day, menu_id=menu_id, letter=letter))


def test_hp_letter_is_one_of_todays_menu_letters_or_no_buy(mmdb: Path) -> None:
    b = _brief()
    _letter(b, 7, "C")
    assert plan_view.hp_letter(7, {"A", "B", "C"}, NOW) == "C"
    assert plan_view.hp_letter(7, {"A", "B"}, NOW) == "N"  # not on the menu the hedge side holds
    assert plan_view.hp_letter(8, {"A", "B", "C"}, NOW) == "N"  # another menu


def test_hp_letter_from_ollama_or_another_day_is_no_buy(mmdb: Path) -> None:
    b = _brief(backend="ollama")
    _letter(b, 7, "C")
    assert plan_view.hp_letter(7, {"C"}, NOW) == "N"
    c = _brief(day=date(2026, 11, 30))
    _letter(c, 7, "C", day=date(2026, 11, 30))
    assert plan_view.hp_letter(7, {"C"}, NOW) == "N"


def test_hp_letter_never_returns_a_letter_outside_a_to_h(mmdb: Path) -> None:
    b = _brief()
    _letter(b, 7, "Z")
    assert plan_view.hp_letter(7, {"Z"}, NOW) == "N"


def test_a_failed_amendment_does_not_end_the_pause(mmdb: Path) -> None:
    """R-B3: only a row that did not fail is read. An amendment attempt that failed is stored
    with its names, and it must not end the 20-minute pause."""
    since = datetime(2026, 12, 1, 14, 30, tzinfo=UTC)
    _brief(kind="amend", failed=True, at=datetime(2026, 12, 1, 14, 40), names=["NVDA"])
    assert not plan_view.amended_since("NVDA", since)
    _brief(kind="amend", at=datetime(2026, 12, 1, 14, 45), names=["NVDA"])
    assert plan_view.amended_since("NVDA", since)
