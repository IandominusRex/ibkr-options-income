"""Mastermind B2 Task 22: the C1 stance and the HP letter in the brief (spec §10.6, §10.7; plan
R-G5, R-G9). The Claude CLI is faked in every test; no real call is ever made."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.common import brief_view, plan_view
from src.common.config import get_config
from src.hedge import store as hedge_store
from src.mastermind import brief, plan, prompts, store
from src.mastermind.context import HpBlock
from tests.test_mastermind_brief import (  # noqa: F401  (fixtures and helpers)
    FACTS,
    NOW,
    PLAN_DAY,
    _fake,
    _reply,
    _rows,
    mm,
    ok,
    world,
)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
UNIT = 588.867

MENU_ITEMS = [
    {
        "letter": "A",
        "item_key": "P245@20270115",
        "kind": "outright",
        "expiry": "2027-01-15",
        "dte": 44,
        "legs": [
            {
                "action": "BUY",
                "con_id": 2451,
                "strike": 245.0,
                "bid": 4.5,
                "ask": 4.7,
                "delta": -0.28,
            }
        ],
        "debit": 4.6,
        "contracts": 1,
        "cost": 460.0,
        "payoff_per_dollar": {"S10": 0.0, "S20": 1.0, "T20": 1.0, "G10": 0.0, "P20": 1.0},
    },
    {
        "letter": "B",
        "item_key": "P232/205@20270219",
        "kind": "vertical",
        "expiry": "2027-02-19",
        "dte": 78,
        "legs": [
            {
                "action": "BUY",
                "con_id": 2321,
                "strike": 232.0,
                "bid": 3.6,
                "ask": 3.8,
                "delta": -0.17,
            },
            {
                "action": "SELL",
                "con_id": 2051,
                "strike": 205.0,
                "bid": 1.0,
                "ask": 1.1,
                "delta": -0.05,
            },
        ],
        "debit": 2.65,
        "contracts": 2,
        "cost": 530.0,
        "payoff_per_dollar": {"S10": 0.0, "S20": 2.1, "T20": 2.1, "G10": 0.0, "P20": 2.1},
    },
]


@pytest.fixture
def hp_world(world, tmp_path, monkeypatch):  # noqa: F811
    """The brief's world with HP on, its menu stored for the plan day and HP started."""
    risk = get_config().risk
    monkeypatch.setitem(
        risk, "hedge", {**(risk.get("hedge") or {}), "hp": {"enabled": True, "nlv0_usd": 588_867.0}}
    )
    monkeypatch.setattr("src.common.hedge_view._path", lambda: tmp_path / "t.db")
    return world


def _menu(items: list | None = None, *, send_day: date = PLAN_DAY) -> int:
    return hedge_store.record_hp_menu(
        session_date=send_day - timedelta(days=1),
        send_day=send_day,
        instrument="XND",
        spot=260.0,
        unit_usd=UNIT,
        items=MENU_ITEMS if items is None else items,
    )


def _hedge(**kw: object) -> dict:
    base = {
        "stance": "add",
        "stance_letter": "B",
        "hp_letter": "B",
        "reasons": ["MK2"],
        "falsifier": {"fact": "MK3", "direction": "below"},
    }
    base.update(kw)
    return base


def _hp_rows() -> list:
    return _rows(store.MmHpLetterRow)


# --------------------------------------------------------------------------- #
# What the call is shown
# --------------------------------------------------------------------------- #


def test_the_block_shows_pythons_letters_and_no_buy(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    prompt = fake.calls[0][0]
    assert "=== YOUR PAPER PUT BUDGET (HP) ===" in prompt and "=== HEDGE STANCE (C1) ===" in prompt
    block = prompt[
        prompt.index("=== YOUR PAPER PUT BUDGET (HP)") : prompt.index("=== HEDGE STANCE")
    ]
    assert "A outright" in block and "2027-01-15" in block and "44 DTE" in block
    assert (
        "long 245" in block and "delta 0.28" in block and "1 contract" in block and "$460" in block
    )
    assert "B vertical" in block and "short 205" in block and "2 contracts" in block
    assert "-10%" in block and "-20%" in block
    assert "N: no buy (the default)" in block
    assert block.index("A outright") < block.index("B vertical") < block.index("N: no buy")
    assert '"hedge"' in prompt[prompt.index("=== REPLY WITH THIS JSON") :]
    assert menu_id  # the id is not shown: a letter is answered for the menu Python holds
    assert f"menu {menu_id}" not in prompt


def test_the_block_names_the_vix_state_and_the_prior(hp_world, db, monkeypatch) -> None:
    from src.storage.models import PriceHistoryRow

    _menu()
    with db() as s:
        s.add(
            PriceHistoryRow(
                symbol="^VIX", obs_date=date(2026, 12, 1), open=18, high=19, low=17, close=18.4
            )
        )
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    block = fake.calls[0][0]
    assert "VIX 18.4" in block and "15-25" in block and "0.70" in block
    assert "[prior, S&P study]" in block


def _vix_line(close: float | None, state: str | None) -> str:
    from src.common import hedge_view
    from src.mastermind.context import HpBlock

    menu = hedge_view.HpMenuView(
        id=1,
        session_date=date(2026, 12, 1),
        send_day=date(2026, 12, 2),
        instrument="XND",
        unit_usd=589.0,
        items=(),
    )
    block = HpBlock(menu, True, False, 1, 0.0, close, state)
    return "\n".join(prompts._hp_lines(block))


def test_the_prior_is_shown_only_inside_the_studied_vix_range() -> None:
    """F10: the spec's 0.20 is for VIX 25 to 35; above 35 there is no prior to show."""
    assert "0.20 [prior, S&P study]" in _vix_line(30.0, ">=25")
    assert "0.20 [prior, S&P study]" in _vix_line(35.0, ">=25")
    above = _vix_line(41.2, ">=25")
    assert "prior n/a (VIX above 35)" in above and "0.20" not in above
    assert "0.43 [prior, S&P study]" in _vix_line(12.0, "<15")


def test_an_unstarted_hp_says_so_and_shows_no_unit_count(hp_world, monkeypatch) -> None:
    _menu()
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    block = fake.calls[0][0]
    assert "has not been started" in block and "units banked" not in block


def test_a_started_hp_shows_its_bank_and_open_cost(hp_world, monkeypatch) -> None:
    from src.storage import hp_state

    hp_state.start(date(2026, 11, 1))  # two accruals by 2026-12-01 (day 0 and day 30)
    _menu()
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    block = fake.calls[0][0]
    assert "units banked: 2" in block and "open at cost: $0" in block


def test_hp_off_shows_nothing_and_asks_nothing(world, monkeypatch) -> None:  # noqa: F811
    """Shipped: ``hedge.hp.enabled`` false. No block, no schema key, no stored letter."""
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    prompt = fake.calls[0][0]
    assert "PAPER PUT BUDGET" not in prompt and "HEDGE STANCE" not in prompt
    assert '"hedge"' not in prompt
    assert _hp_rows() == [] and _rows(store.MmStanceRow) == []


def test_enabled_without_a_menu_for_the_day_shows_nothing(hp_world, monkeypatch) -> None:
    _menu(send_day=PLAN_DAY + timedelta(days=1))  # another day's menu
    fake = _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    assert "PAPER PUT BUDGET" not in fake.calls[0][0] and _hp_rows() == []


def test_an_empty_menu_shows_no_letters_and_stores_n(hp_world, monkeypatch) -> None:
    menu_id = _menu([])
    fake = _fake(
        monkeypatch, ok(_reply(hedge=_hedge(hp_letter="A", stance="none", stance_letter="N")))
    )
    brief.run_brief(NOW)
    block = fake.calls[0][0]
    assert "no item fits a unit today" in block and "A outright" not in block
    (row,) = _hp_rows()
    assert (row.letter, row.menu_id, row.day) == ("N", menu_id, PLAN_DAY)


# --------------------------------------------------------------------------- #
# What is stored
# --------------------------------------------------------------------------- #


def test_the_letter_is_stored_for_the_send_day_menu(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    (brief_row,) = _rows(store.MmBriefRow)
    (row,) = _hp_rows()
    assert (row.brief_id, row.day, row.menu_id, row.letter) == (
        brief_row.id,
        PLAN_DAY,
        menu_id,
        "B",
    )
    assert row.reasons == ["MK2"] and row.falsifier == {
        "fact": "MK3",
        "direction": "below",
        "level": 600.0,
    }
    (stance,) = _rows(store.MmStanceRow)
    assert (stance.brief_id, stance.day, stance.stance, stance.letter, stance.menu_id) == (
        brief_row.id,
        PLAN_DAY,
        "add",
        "B",
        menu_id,
    )


def test_plan_view_returns_the_stored_letter(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    at = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)  # 10:00 ET on the send day
    assert plan_view.hp_letter(menu_id, {"A", "B"}, at) == "B"
    assert (
        plan_view.hp_letter(menu_id, {"A"}, at) == "N"
    )  # B is not on the menu the hedge side holds
    assert plan_view.hp_letter(menu_id + 1, {"A", "B"}, at) == "N"  # another menu
    assert brief_view.hp_letters(PLAN_DAY)[0].letter == "B"


@pytest.mark.parametrize("letter", ["Z", "", None, 3, "b"])
def test_an_off_menu_letter_reads_no_buy(hp_world, monkeypatch, letter) -> None:
    _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge(hp_letter=letter, stance="none", stance_letter="N"))))
    brief.run_brief(NOW)
    (row,) = _hp_rows()
    assert row.letter == "N"


def test_a_letter_without_a_reason_reads_no_buy(hp_world, monkeypatch) -> None:
    _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge(reasons=["ZZ9"]))))  # not a shown id
    brief.run_brief(NOW)
    (row,) = _hp_rows()
    (stance,) = _rows(store.MmStanceRow)
    assert row.letter == "N" and stance.stance == "none" and stance.letter == "N"
    (brief_row,) = _rows(store.MmBriefRow)
    assert brief_row.dropped["hedge_no_reason"] == 1


def test_a_missing_hedge_object_reads_no_buy_and_is_counted(hp_world, monkeypatch) -> None:
    _menu()
    _fake(monkeypatch, ok(_reply()))  # the plan with no hedge key
    brief.run_brief(NOW)
    (row,) = _hp_rows()
    (stance,) = _rows(store.MmStanceRow)
    assert (row.letter, stance.stance) == ("N", "none")
    (brief_row,) = _rows(store.MmBriefRow)
    assert brief_row.dropped["hedge_missing"] == 1


def test_an_add_stance_needs_a_letter_of_the_menu(hp_world, monkeypatch) -> None:
    _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge(stance="add", stance_letter="Q", hp_letter="N"))))
    brief.run_brief(NOW)
    (stance,) = _rows(store.MmStanceRow)
    assert (stance.stance, stance.letter) == ("none", "N")
    (brief_row,) = _rows(store.MmBriefRow)
    assert brief_row.dropped["hedge_bad_stance"] == 1


@pytest.mark.parametrize("stance", ["hold", "cash_in", "none"])
def test_the_other_stances_are_recorded_with_no_letter(hp_world, monkeypatch, stance) -> None:
    _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge(stance=stance, stance_letter="A", hp_letter="N"))))
    brief.run_brief(NOW)
    (row,) = _rows(store.MmStanceRow)
    assert (row.stance, row.letter) == (stance, "N")


def test_the_stance_is_recorded_only() -> None:
    """Nothing under ``src/hedge/`` reads ``mm_stances``: C1 is a record (spec §10.6)."""
    for p in sorted((SRC / "hedge").rglob("*.py")):
        text = p.read_text(encoding="utf-8")
        assert "mm_stances" not in text and "StanceView" not in text, p.name
    for rel in ("common/plan_view.py", "engine/risk_engine.py"):
        assert "mm_stances" not in (SRC / rel).read_text(encoding="utf-8"), rel


# --------------------------------------------------------------------------- #
# An amendment may carry a letter for the same menu
# --------------------------------------------------------------------------- #


def _amend(monkeypatch, reply: dict, *, at: datetime) -> None:
    from src.mastermind import amend

    _fake(monkeypatch, ok(reply))
    amend.run_amendment(at, ["NVDA"], {"NVDA": "gap"}, intraday=True)


def _amend_reply(**hedge: object) -> dict:
    out: dict = {"names": _reply()["names"]}
    if hedge is not None:
        out["hedge"] = {"hp_letter": "A", "reasons": ["MK2"], **hedge}
    return out


AMEND_AT = datetime(2026, 12, 2, 16, 0, tzinfo=UTC)  # 11:00 ET on the send day


def test_an_amendment_stores_its_letter_and_the_hedge_view_sees_it(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge(hp_letter="N", stance="none", stance_letter="N"))))
    brief.run_brief(NOW)
    _amend(monkeypatch, _amend_reply(hp_letter="A"), at=AMEND_AT)
    letters = _hp_rows()
    assert [r.letter for r in letters] == ["N", "A"]
    assert plan_view.hp_letter(menu_id, {"A", "B"}, AMEND_AT) == "A"  # the newest wins
    since = AMEND_AT - timedelta(minutes=30)
    assert plan_view.hp_amended_since(menu_id, since, AMEND_AT) is True
    assert plan_view.hp_amended_since(menu_id, AMEND_AT + timedelta(minutes=1), AMEND_AT) is False
    assert plan_view.hp_amended_since(menu_id + 1, since, AMEND_AT) is False


def test_an_amendment_without_a_hedge_object_stores_no_letter(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    _amend(monkeypatch, {"names": _reply()["names"]}, at=AMEND_AT)
    assert _hp_rows() == []
    assert plan_view.hp_amended_since(menu_id, AMEND_AT - timedelta(hours=1), AMEND_AT) is False


def test_an_amendment_letter_without_a_reason_changes_nothing(hp_world, monkeypatch) -> None:
    menu_id = _menu()
    _fake(monkeypatch, ok(_reply(hedge=_hedge())))
    brief.run_brief(NOW)
    _amend(monkeypatch, _amend_reply(hp_letter="A", reasons=[]), at=AMEND_AT)
    assert [r.letter for r in _hp_rows()] == ["B"]
    assert plan_view.hp_letter(menu_id, {"A", "B"}, AMEND_AT) == "B"


def test_an_amendment_prompt_asks_for_a_letter_only_with_a_menu(hp_world, monkeypatch) -> None:
    from src.mastermind import amend

    fake = _fake(monkeypatch, ok(_amend_reply()))
    amend.run_amendment(AMEND_AT, ["NVDA"], {"NVDA": "gap"}, intraday=True)
    assert "PAPER PUT BUDGET" not in fake.calls[0][0]  # no menu stored for the day
    _menu(send_day=date(2026, 12, 2))
    amend.run_amendment(AMEND_AT + timedelta(minutes=5), ["NVDA"], {"NVDA": "gap"}, intraday=True)
    second = fake.calls[1][0]
    assert "=== YOUR PAPER PUT BUDGET (HP) ===" in second
    assert '"hp_letter"' in second and "hedge.stance" not in second  # a letter only, no stance


# --------------------------------------------------------------------------- #
# The pure validator
# --------------------------------------------------------------------------- #


def test_validate_hedge_reads_every_failure_as_no_buy() -> None:
    shown = dict(FACTS)
    letters = {"A", "B"}
    good = plan.validate_hedge(_hedge(), letters=letters, shown=shown)
    assert (good.stance, good.stance_letter, good.hp_letter) == ("add", "B", "B")
    assert good.reasons == ("MK2",) and good.falsifier is not None and good.falsifier.level == 600.0
    for bad in (None, [], "x", {}):
        read = plan.validate_hedge(bad, letters=letters, shown=shown)
        assert (read.stance, read.hp_letter) == ("none", "N")
    nothing = plan.validate_hedge(_hedge(reasons=[]), letters=letters, shown=shown)
    assert (nothing.stance, nothing.hp_letter, nothing.dropped) == (
        "none",
        "N",
        {"hedge_no_reason": 1},
    )
    assert plan.validate_hedge(_hedge(), letters=set(), shown=shown).hp_letter == "N"


def test_the_prompt_version_moved_and_the_hash_follows() -> None:
    assert prompts.PROMPT_VERSION == "2026-12-b2.3"
    assert len(prompts.prompt_hash()) == 12


def test_the_hp_block_is_a_plain_dataclass_of_python_numbers() -> None:
    fields = set(HpBlock.__dataclass_fields__)
    assert {
        "menu",
        "units_banked",
        "open_at_cost",
        "vix_close",
        "vix_state",
        "record_only",
    } <= fields
    assert json.dumps(sorted(fields))  # nothing an LLM typed is in it
