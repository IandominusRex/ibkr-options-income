"""Mastermind B2 Task 4: per-item validation of the plan (spec §9.3, §8.6)."""

from __future__ import annotations

from datetime import date

from src.common.fact_types import Fact
from src.mastermind.plan import (
    Falsifier,
    validate_falsifiers,
    validate_items,
    validate_letter,
    validate_probabilities,
    validate_views,
)

TODAY = date(2026, 12, 1)
SHOWN = {
    "BK3": Fact("account.s10", "S10 gross 9.8% of NLV", (9.8,)),
    "NM4": Fact("name.NVDA.support.1", "NVDA support $178.20", (178.2, 3.1, 1.2), level=True),
    "NM5": Fact("name.NVDA.sma", "NVDA close $184 vs SMA50 $190.10", (184.0, 190.1)),
    "EV2": Fact("earnings.NVDA", "NVDA reports 2026-12-03 amc", (2.0,)),
}
NAMES = {"NVDA", "AMD"}


def _item(**kw) -> dict:
    base = {
        "symbol": "NVDA",
        "stance": "no_adds",
        "max_new_lots": 0,
        "until": "EV2",
        "reasons": ["EV2", "NM5"],
        "falsifier": {"fact": "NM4", "direction": "below"},
        "note": "Earnings inside the window; close sits under the SMA50 of $190.10.",
    }
    base.update(kw)
    return base


def _v(entries: list) -> object:
    return validate_items(entries, shown=SHOWN, names=NAMES, today=TODAY)


def test_a_good_item_is_kept_with_its_python_level() -> None:
    out = _v([_item()])
    (item,) = out.items
    assert (item.symbol, item.stance, item.max_new_lots, item.until_event) == (
        "NVDA",
        "no_adds",
        0,
        "EV2",
    )
    assert item.falsifier == Falsifier("NM4", "below", 178.2)  # the fact's value, not Claude's
    assert out.dropped == {} and out.invalid_ids == 0


def test_each_bad_item_is_dropped_by_cause_and_the_rest_stands() -> None:
    out = _v(
        [
            _item(symbol="TSLA"),  # not asked about
            _item(stance="raise"),
            _item(max_new_lots=-1),
            _item(max_new_lots=True),
            _item(max_new_lots=1.5),
            _item(reasons=[]),
            _item(reasons=["BK99"]),  # only an unshown id
            _item(until="2027-03-01"),  # past the 45-day horizon
            _item(until="next week"),
            _item(note="Support at $150.00 will hold."),  # a number no fact shows
            "not an item",
            _item(symbol="amd", stance="hold", max_new_lots=2, reasons=["BK3"], falsifier=None),
        ]
    )
    assert [i.symbol for i in out.items] == ["AMD"]
    assert out.dropped == {
        "unknown_symbol": 1,
        "bad_stance": 1,
        "bad_lots": 3,
        "no_reason": 2,
        "bad_until": 2,
        "ungrounded": 1,
        "malformed": 1,
    }
    assert out.invalid_ids == 1 and out.no_falsifier == 1


def test_an_unshown_id_is_removed_and_the_item_kept() -> None:
    (item,) = _v([_item(reasons=["EV2", "BK99"])]).items
    assert item.reasons == ("EV2",)


def test_a_second_item_for_a_name_is_a_duplicate() -> None:
    out = _v([_item(), _item(stance="hold")])
    assert len(out.items) == 1 and out.dropped == {"duplicate": 1}


def test_a_falsifier_must_be_a_shown_python_level() -> None:
    for bad in (
        {"fact": "NM5", "direction": "below"},  # not a level
        {"fact": "NM9", "direction": "below"},  # not shown
        {"fact": "NM4", "direction": "sideways"},
        {"level": 150.0, "direction": "below"},  # a typed number is never a falsifier
    ):
        (item,) = _v([_item(falsifier=bad)]).items
        assert item.falsifier is None


def test_max_new_lots_is_not_clamped_at_validation() -> None:
    (item,) = _v([_item(stance="hold", max_new_lots=500)]).items
    assert item.max_new_lots == 500  # plan_view clamps; claude_cut takes min(plan, det)


def test_a_date_until_inside_the_horizon_is_kept() -> None:
    (item,) = _v([_item(until="2026-12-10")]).items
    assert item.until_day == date(2026, 12, 10)


def test_thesis_falsifiers_keep_at_most_three() -> None:
    f = {"fact": "NM4", "direction": "below"}
    kept, bad = validate_falsifiers([f, f, f, f, {"fact": "BK3", "direction": "above"}], SHOWN)
    assert len(kept) == 3 and bad == 2


def test_a_letter_must_be_on_pythons_menu() -> None:
    assert validate_letter("B", {"A", "B"}) == "B"
    for bad in ("C", "b", None, 2, ""):
        assert validate_letter(bad, {"A", "B"}) == "N"


def test_views_need_a_posed_ref_a_menu_pick_and_a_shown_reason() -> None:
    menus = {"BL1": ("sent", "deterministic"), "RP1": ("take", "skip")}
    out = validate_views(
        [
            {"ref": "BL1", "pick": "deterministic", "reasons": ["BK3"]},
            {"ref": "RP1", "pick": "sell_now", "reasons": ["BK3"]},
            {"ref": "RP2", "pick": "take", "reasons": ["BK3"]},
            {"ref": "RP1", "pick": "take", "reasons": ["BK99"]},
        ],
        menus=menus,
        shown=SHOWN,
    )
    assert out == {"BL1": ("deterministic", ("BK3",))}


def test_probabilities_are_numbers_in_zero_one_for_posed_questions() -> None:
    out = validate_probabilities(
        [
            {"key": "q1", "p": 0.62},
            {"key": "q2", "p": 1.2},
            {"key": "q3", "p": True},
            {"key": "q9", "p": 0.5},
            {"key": "q4", "p": "0.4"},
            {"key": "q5", "p": 0},
        ],
        {"q1", "q2", "q3", "q4", "q5"},
    )
    assert out == {"q1": 0.62, "q5": 0.0}


# --- MM-4: a name item is falsified only by its own level (R-17) ---------------------------------

LEVELS = {
    **SHOWN,
    "MK3": Fact("gex.SPY.put_wall", "SPY put wall 600.00", (600.0,), level=True),
    "MK5": Fact("gex.QQQ.put_wall", "QQQ put wall 500.00", (500.0,), level=True),
    "NM8": Fact("name.QQQ.support.1", "QQQ support $495.00", (495.0, 1.0, 1.0), level=True),
}


def test_an_spy_level_on_an_nvda_item_is_removed_and_the_item_kept() -> None:
    out = validate_items(
        [_item(falsifier={"fact": "MK3", "direction": "below"})],
        shown=LEVELS,
        names=NAMES,
        today=TODAY,
    )
    (item,) = out.items
    assert item.symbol == "NVDA" and item.falsifier is None
    assert out.dropped == {"falsifier_not_own_name": 1}
    assert out.no_falsifier == 1


def test_a_qqq_level_on_a_qqq_item_stays() -> None:
    for fact in ("MK5", "NM8"):
        out = validate_items(
            [_item(symbol="QQQ", falsifier={"fact": fact, "direction": "below"})],
            shown=LEVELS,
            names={"QQQ"},
            today=TODAY,
        )
        (item,) = out.items
        assert item.falsifier == Falsifier(fact, "below", LEVELS[fact].values[0])
        assert out.dropped == {} and out.no_falsifier == 0


def test_a_name_keeps_its_own_support_level() -> None:
    (item,) = _v([_item()]).items
    assert item.falsifier is not None and item.falsifier.fact == "NM4"


def test_a_thesis_falsifier_may_still_be_an_index_level() -> None:
    kept, bad = validate_falsifiers([{"fact": "MK3", "direction": "below"}], LEVELS)
    assert [f.fact for f in kept] == ["MK3"] and bad == 0
