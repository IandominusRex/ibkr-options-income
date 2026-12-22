"""The plan's validator (Mastermind B2 Task 4; spec §9.3, §8.6).

Validation is **per item**: an item with no shown reason, an ungrounded number, a bad enum or a
name the brief was not asked about is dropped and counted by cause, and the rest of the plan
stands. ``max_new_lots`` is checked only for being a plain integer >= 0: the apply-time clamp is
``min(plan, deterministic)`` in ``regime_limits.claude_cut``, because the deterministic size does
not exist until scan time. Pure: plain data in, plain data out; no I/O.

Every number a stored item carries is a Python number or a plain count: a falsifier is a shown
Python level (a fact with ``level=True``, its value copied from the fact, never typed by Claude)
and a direction; a menu answer is a letter Python offered; a probability is the one number Claude
types, and it reaches only the guardrail's record (§11.4), never a lever.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from src.common.fact_types import Fact
from src.common.grounding import ground_text

STANCES = ("add", "hold", "no_adds", "reduce")
HORIZON_DAYS = 45  # an item's ``until`` date may be at most this far out (the event horizon)
MAX_FALSIFIERS = 3  # the thesis carries 2-3 (§9.3); more are dropped


@dataclass(frozen=True, slots=True)
class Falsifier:
    fact: str  # the shown fact id of a Python level
    direction: Literal["above", "below"]  # a close above / below the level falsifies
    level: float  # the fact's own value, copied by Python


@dataclass(frozen=True, slots=True)
class PlanItem:
    symbol: str
    stance: str
    max_new_lots: int
    until_day: date | None
    until_event: str | None
    reasons: tuple[str, ...]
    falsifier: Falsifier | None
    note: str


@dataclass(frozen=True, slots=True)
class Validated:
    items: tuple[PlanItem, ...]
    dropped: dict[str, int]  # cause -> count of items dropped
    invalid_ids: int  # cited ids the brief did not show (removed; the item kept if one remains)
    no_falsifier: int  # items kept without a checkable falsifier


def _plain_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def parse_falsifier(raw: object, shown: Mapping[str, Fact]) -> Falsifier | None:
    """``{"fact": "NM4", "direction": "below"}`` naming a shown ``level=True`` fact, else None."""
    if not isinstance(raw, Mapping):
        return None
    fid, direction = raw.get("fact"), raw.get("direction")
    fact = shown.get(fid) if isinstance(fid, str) else None
    if fact is None or not fact.level or not fact.values or direction not in ("above", "below"):
        return None
    return Falsifier(str(fid), direction, float(fact.values[0]))


def level_symbol(key: str) -> str | None:
    """The symbol a Python level's fact key belongs to (``name.NVDA.support.1`` -> NVDA,
    ``gex.SPY.put_wall`` -> SPY): whose price a falsifier on it is judged against."""
    if key.startswith("name.") and ".support." in key:
        return key.removeprefix("name.").rsplit(".support.", 1)[0] or None
    parts = key.split(".")
    return parts[1] if len(parts) == 3 and parts[0] == "gex" else None


def falsifier_state(direction: str, level: float, price: float | None) -> str:
    """``"fired"`` when *price* is beyond *level* in *direction*, else ``"held"``;
    ``"unmeasured"`` with no price (never fired)."""
    if price is None or direction not in ("above", "below"):
        return "unmeasured"
    fired = price < level if direction == "below" else price > level
    return "fired" if fired else "held"


def _reasons(raw: object, shown: Mapping[str, Fact]) -> tuple[tuple[str, ...], int]:
    if not isinstance(raw, list):
        return (), 0
    ids = [x for x in raw if isinstance(x, str)]
    valid = tuple(dict.fromkeys(i for i in ids if i in shown))
    return valid, len(set(ids) - set(valid))


def _until(
    raw: object, shown: Mapping[str, Fact], today: date
) -> tuple[bool, date | None, str | None]:
    """``(ok, until_day, until_event)``. Missing is fine (the plan ends with its day anyway)."""
    if raw is None or raw == "":
        return True, None, None
    if isinstance(raw, str) and raw.startswith("EV") and raw in shown:
        return True, None, raw
    if isinstance(raw, str):
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            return False, None, None
        if today <= d <= today + timedelta(days=HORIZON_DAYS):
            return True, d, None
    return False, None, None


def validate_items(
    raw: object,
    *,
    shown: Mapping[str, Fact],
    names: Collection[str],
    today: date,
) -> Validated:
    """The brief's ``names`` list, item by item (§9.3). A falsifier on another symbol's level is
    removed and its item kept (``dropped["falsifier_not_own_name"]``, counted in ``no_falsifier``)."""
    dropped: Counter[str] = Counter()
    invalid = no_falsifier = 0
    items: list[PlanItem] = []
    allowed = {n.upper() for n in names}
    seen: set[str] = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            dropped["malformed"] += 1
            continue
        sym = str(entry.get("symbol") or "").upper()
        if not sym or sym not in allowed:
            dropped["unknown_symbol"] += 1
            continue
        if sym in seen:
            dropped["duplicate"] += 1
            continue
        stance = entry.get("stance")
        if stance not in STANCES:
            dropped["bad_stance"] += 1
            continue
        lots = entry.get("max_new_lots", 0)
        if not _plain_int(lots) or lots < 0:
            dropped["bad_lots"] += 1
            continue
        reasons, bad = _reasons(entry.get("reasons"), shown)
        invalid += bad
        if not reasons:
            dropped["no_reason"] += 1
            continue
        ok, until_day, until_event = _until(entry.get("until"), shown, today)
        if not ok:
            dropped["bad_until"] += 1
            continue
        note = str(entry.get("note") or "")
        if ground_text(note, (), shown).dropped:
            dropped["ungrounded"] += 1
            continue
        falsifier = parse_falsifier(entry.get("falsifier"), shown)
        if falsifier is not None and level_symbol(shown[falsifier.fact].key) != sym:
            # Another symbol's level (an SPY level on an NVDA item) proves nothing about this
            # name: the falsifier is removed and the item kept without one (R-17, MM-4).
            falsifier = None
            dropped["falsifier_not_own_name"] += 1
        no_falsifier += falsifier is None
        seen.add(sym)
        items.append(
            PlanItem(sym, str(stance), int(lots), until_day, until_event, reasons, falsifier, note)
        )
    return Validated(tuple(items), dict(dropped), invalid, no_falsifier)


def validate_falsifiers(
    raw: object, shown: Mapping[str, Fact]
) -> tuple[tuple[Falsifier, ...], int]:
    """The thesis falsifiers: up to ``MAX_FALSIFIERS`` checkable ones; the count dropped."""
    out: list[Falsifier] = []
    bad = 0
    for entry in raw if isinstance(raw, list) else []:
        f = parse_falsifier(entry, shown)
        if f is None or len(out) >= MAX_FALSIFIERS:
            bad += 1
        else:
            out.append(f)
    return tuple(out), bad


def validate_letter(raw: object, letters: Collection[str]) -> str:
    """A menu answer: one of *letters* (Python's), else ``"N"`` (no buy / no pick: the default)."""
    return raw if isinstance(raw, str) and raw in set(letters) else "N"


C1_STANCES = ("hold", "add", "cash_in", "none")


@dataclass(frozen=True, slots=True)
class HedgeAnswer:
    """The brief's ``hedge`` object, validated (spec §10.6, §10.7; plan R-G9). Every field is a
    menu letter Python offered, a stance from its fixed list, shown fact ids or a Python level:
    nothing Claude typed reaches an order. ``dropped`` counts what was read as no answer."""

    stance: str
    stance_letter: str  # the HP menu letter an ``add`` names, else ``N``
    hp_letter: str  # the letter Python may send, else ``N``
    reasons: tuple[str, ...]
    falsifier: Falsifier | None
    dropped: dict[str, int]


def validate_hedge(
    raw: object, *, letters: Collection[str], shown: Mapping[str, Fact]
) -> HedgeAnswer:
    """``{"stance", "stance_letter", "hp_letter", "reasons", "falsifier"}``. A missing or
    non-object answer, or one with no shown reason, reads no buy and no stance (``hedge_missing``,
    ``hedge_no_reason``); an off-menu letter reads ``N``; an ``add`` that names no letter of the menu
    reads ``none`` (``hedge_bad_stance``, as does a stance outside the list)."""
    if not isinstance(raw, Mapping):
        return HedgeAnswer("none", "N", "N", (), None, {"hedge_missing": 1})
    reasons, _ = _reasons(raw.get("reasons"), shown)
    if not reasons:
        return HedgeAnswer("none", "N", "N", (), None, {"hedge_no_reason": 1})
    dropped: dict[str, int] = {}
    hp_letter = validate_letter(raw.get("hp_letter"), letters)
    stance = raw.get("stance")
    if stance not in C1_STANCES:
        dropped["hedge_bad_stance"] = 1
        stance = "none"
    stance_letter = "N"
    if stance == "add":
        stance_letter = validate_letter(raw.get("stance_letter"), letters)
        if stance_letter == "N":
            dropped["hedge_bad_stance"] = 1
            stance = "none"
    return HedgeAnswer(
        str(stance),
        stance_letter,
        hp_letter,
        reasons,
        parse_falsifier(raw.get("falsifier"), shown),
        dropped,
    )


def validate_views(
    raw: object, *, menus: Mapping[str, Collection[str]], shown: Mapping[str, Fact]
) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Claude's view on each menu Python posed (a blocked lot, a repair proposal): ``{ref: (pick,
    reasons)}`` for every entry whose ``ref`` Python offered, whose ``pick`` is on that ref's menu
    and which cites at least one shown fact. Anything else is left out (the episode reads it as no
    pick)."""
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        ref, pick = entry.get("ref"), entry.get("pick")
        if not isinstance(ref, str) or ref not in menus or ref in out:
            continue
        if not isinstance(pick, str) or pick not in set(menus[ref]):
            continue
        reasons, _ = _reasons(entry.get("reasons"), shown)
        if reasons:
            out[ref] = (pick, reasons)
    return out


def validate_probabilities(raw: object, keys: Collection[str]) -> dict[str, float]:
    """``{question key: p}`` for each posed question answered with a number in [0, 1]."""
    out: dict[str, float] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        key, p = entry.get("key"), entry.get("p")
        if not isinstance(key, str) or key not in set(keys) or key in out:
            continue
        if isinstance(p, bool) or not isinstance(p, int | float) or not 0.0 <= float(p) <= 1.0:
            continue
        out[key] = float(p)
    return out
