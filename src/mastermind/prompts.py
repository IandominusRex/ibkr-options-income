"""The brief's and the amendment's prompt (Mastermind B2 Task 8; spec §9.3, plan R-C4).

One string per call, its sections in a fixed order. Every number in it is Python's. The market's
probability behind each guardrail question and yesterday's plan prose are never shown. A change to
this file is a new measurement window (``prompt_hash``).
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.common.hedge_view import HpItemView
    from src.mastermind.context import BriefInputs, HpBlock

PROMPT_VERSION = "2026-12-b2.5"

# What the plan can do, true while ``plan_cap`` ships at R0 and ``cut`` at R1: both roles say it.
_AUTHORITY = (
    "Python decides every order. Your plan may be shown to the reviewer of a new put, whose cut "
    "Python can apply (down only, never up); the plan's own cap on a name is recorded, not applied."
)
ROLE = f"You plan tomorrow's session for a cash-secured put and covered call book. {_AUTHORITY}"
AMEND_ROLE = (
    "You amend today's plan for a cash-secured put and covered call book: something since it was "
    f"written flagged the names below. {_AUTHORITY}"
)

_ITEM_JSON = (
    '{"symbol": "NVDA", "stance": "no_adds", "max_new_lots": 0, "until": "EV2",\n'
    '            "reasons": ["EV2", "NM5"], '
    '"falsifier": {"fact": "NM4", "direction": "below"}, "note": ""}'
)
BRIEF_SCHEMA = (
    '{"thesis": "3-5 sentences", "regime_read": "normal|cautious|stressed|crisis", '
    '"would_ease": false,\n'
    ' "falsifiers": [{"fact": "MK3", "direction": "below"}],\n'
    f' "names": [{_ITEM_JSON}],\n'
    ' "blocked": [{"ref": "BL1", "pick": "sent", "reasons": ["MK2"]}],\n'
    ' "repairs": [{"ref": "RP1", "pick": "take", "reasons": ["BK7"]}],\n'
    ' "probabilities": [{"key": "PQ1", "p": 0.62}],\n'
    ' "opportunities": ["operator note"], "avoids": ["operator note"]}'
)
AMEND_SCHEMA = f'{{"names": [{_ITEM_JSON}]}}'
# Asked only when a paper put budget menu is stored for the session (Mastermind B2 Task 22).
_HEDGE_JSON = (
    '"hedge": {"stance": "none", "stance_letter": "N", "hp_letter": "N", "reasons": ["MK2"], '
    '"falsifier": {"fact": "MK4", "direction": "below"}}'
)
_HEDGE_AMEND_JSON = '"hedge": {"hp_letter": "N", "reasons": ["MK2"]}'
# Payoff per premium dollar of a long put in the S&P study, by VIX state (spec §11.12).
_VIX_PRIOR = {"<15": 0.43, "15-25": 0.70, ">=25": 0.20}
_VIX_PRIOR_MAX = 35.0  # the ">=25" figure is the study's for VIX 25 to 35 only (spec §11.12)


def brief_schema(hp: bool) -> str:
    """The brief's reply schema, with the hedge object when HP's menu is shown."""
    return f"{BRIEF_SCHEMA[:-1]},\n {_HEDGE_JSON}}}" if hp else BRIEF_SCHEMA


def amend_schema(hp: bool) -> str:
    """The amendment's reply schema, with the hedge letter when HP's menu is shown."""
    return f"{AMEND_SCHEMA[:-1]},\n {_HEDGE_AMEND_JSON}}}" if hp else AMEND_SCHEMA


def _section(title: str, lines: Collection[str], empty: str = "(none)") -> str:
    return "\n".join([f"=== {title} ===", *(lines or [empty])])


def _dates(inputs: BriefInputs) -> str:
    return f"Today is {inputs.day} (ET). The plan is for the session of {inputs.plan_day}."


def _facts(inputs: BriefInputs) -> str:
    return inputs.facts.text or "(no facts are available)"


def _regime(inputs: BriefInputs) -> str:
    lines = [f"{index}: {label}" for index, label in inputs.regimes.items()]
    return _section("DETERMINISTIC REGIME", lines, "(unavailable)")


def _item_rules(names: Collection[str]) -> list[str]:
    return [
        f"- Give items only for these names (any other is dropped): {', '.join(names)}.",
        '- stance: "no_adds" and "reduce" cap new cash-secured puts on the name that session at '
        '0; "hold" caps them at max_new_lots; "add" has no effect and is not graded.',
        "- max_new_lots: an integer, 0 or more.",
        "- until (optional): an ISO date within 45 days, or a shown EV id.",
        "- reasons: shown fact ids only, at least one for every item.",
        "- falsifier: a shown level id and a direction, above or below: a close beyond that level "
        "that way proves the line wrong. The level facts are the support lines and the SPY gamma "
        "flip, call wall and put wall. A name item's falsifier must be one of that name's own "
        "levels (name.<SYM>.support.* or gex.<SYM>.*): a level on another symbol is removed from "
        "the item. An index level may be a thesis falsifier, never a name item's.",
    ]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _hp_item_line(item: HpItemView) -> str:
    legs = f"long {item.long_strike:g}"
    if item.long_delta is not None:
        legs += f" (delta {item.long_delta:.2f})"
    if item.short_strike is not None:
        legs += f", short {item.short_strike:g}"
    payoff = ", ".join(
        f"{label}: {value:.2f}"
        for label, value in (("-10%", item.payoff_10), ("-20%", item.payoff_20))
        if value is not None
    )
    when = f"{item.expiry} " if item.expiry is not None else ""
    return (
        f"{item.letter} {item.kind} {when}({item.dte} DTE): {legs}; "
        f"{_plural(item.contracts, 'contract')} for ${item.cost:,.0f}; "
        f"payoff per premium dollar at an index move of {payoff or 'unavailable'}"
    )


def _hp_lines(hp: HpBlock) -> list[str]:
    """The paper put budget block: Python's state, its prior and its menu. ``N`` is always last."""
    if not hp.started:
        state = "HP has not been started: a letter is recorded and valued, and nothing is sent."
    elif hp.record_only:
        state = (
            f"units banked: {hp.units_banked}; open at cost: ${hp.open_at_cost:,.0f}; "
            "HP is record-only: a letter is recorded and valued, and nothing is sent."
        )
    else:
        state = f"units banked: {hp.units_banked}; open at cost: ${hp.open_at_cost:,.0f}."
    if hp.vix_close is None or hp.vix_state is None:
        vix = "VIX close unavailable."
    else:
        prior = (
            f"{_VIX_PRIOR[hp.vix_state]:.2f} [prior, S&P study]"
            if hp.vix_close <= _VIX_PRIOR_MAX
            else f"prior n/a (VIX above {_VIX_PRIOR_MAX:.0f})"
        )
        vix = (
            f"VIX {hp.vix_close:.1f} (state {hp.vix_state}); payoff per premium dollar of a long "
            f"put in that state, {prior}."
        )
    items = [_hp_item_line(i) for i in hp.menu.items] or ["(no item fits a unit today)"]
    return [state, vix, *items, "N: no buy (the default)"]


_HP_RULES = [
    "- hedge.hp_letter: one letter above, or N. Python sets every size from one fixed unit, "
    "may lower or refuse a buy, and you never size, price or pick a strike. A letter that is not "
    "above reads N.",
    "- hedge.reasons: shown fact ids, at least one. With none, both letters read N and the "
    "stance none.",
]
_C1_RULES = [
    "- hedge.stance: hold, add, cash_in or none. add needs stance_letter, a letter above. It is "
    "recorded and valued, never sent.",
    "- hedge.falsifier: a shown level id and a direction, as for a name.",
]


def _hedge_sections(inputs: BriefInputs, *, stance: bool) -> list[str]:
    """The paper put budget (and, in the brief, the stance) sections; none without a menu."""
    if inputs.hp is None:
        return []
    out = [_section("YOUR PAPER PUT BUDGET (HP)", _hp_lines(inputs.hp))]
    if stance:
        out.append(_section("HEDGE STANCE (C1)", [*_HP_RULES, *_C1_RULES]))
    else:
        out.append(_section("HEDGE LETTER", _HP_RULES))
    return out


_CLOSING_RULES = [
    "- Write no number that is not in a shown fact: a sentence or an item holding one is dropped.",
    "- You have no tools and no web. Reply with one JSON object and nothing else.",
]


def build_brief_prompt(inputs: BriefInputs) -> str:
    """The post-close brief's prompt over *inputs*."""
    blocked = [
        f"{ref} {lot.underlying} {lot.kind} (regime {lot.regime}): deterministic "
        f"{lot.deterministic}, sent {lot.sent}"
        for ref, lot in inputs.blocked.items()
    ]
    repairs = [
        f"{ref} {item.symbol} {item.kind}: {item.detail}" for ref, item in inputs.repairs.items()
    ]
    asked = [
        f"{key} P({q.symbol} closes at or above {q.level:.2f} on {q.resolve_on})"
        for key, q in inputs.questions.items()
    ]
    yesterday = [f"yesterday's {fact}: {state}" for fact, state in inputs.yesterday]
    if yesterday:
        yesterday.insert(0, "These ids are the last brief's, not today's: never cite them.")
    rules = [
        *_item_rules(inputs.names),
        "- At most 3 thesis falsifiers.",
        '- blocked: for each BL id pick "sent" (keep what was sent) or "deterministic" (you '
        'would ease the block). repairs: for each RP id pick "take" (you endorse it) or "skip". '
        "Give each answer at least one shown fact id as a reason.",
        "- probabilities: for each PQ id, your own probability from 0 to 1.",
        "- opportunities and avoids are notes for the operator only.",
        *_CLOSING_RULES,
    ]
    return "\n\n".join(
        [
            f"{ROLE}\n{_dates(inputs)}",
            _facts(inputs),
            _regime(inputs),
            _section("BLOCKED AND TRIMMED LOTS TODAY", blocked),
            _section("REPAIR PROPOSALS OPEN", repairs),
            _section("QUESTIONS", asked),
            *_hedge_sections(inputs, stance=True),
            _section("YESTERDAY'S FALSIFIERS", yesterday),
            _section("RULES", rules),
            _section("REPLY WITH THIS JSON", [brief_schema(inputs.hp is not None)]),
        ]
    )


def build_amend_prompt(inputs: BriefInputs, flagged: Mapping[str, str]) -> str:
    """An amendment's prompt: the facts of the flagged names and why each was flagged. It asks
    for items only."""
    why = [f"{name}: {cause}" for name, cause in flagged.items()]
    return "\n\n".join(
        [
            f"{AMEND_ROLE}\n{_dates(inputs)}",
            _facts(inputs),
            _regime(inputs),
            _section("FLAGGED NAMES", why),
            *_hedge_sections(inputs, stance=False),
            _section("RULES", [*_item_rules(list(flagged)), *_CLOSING_RULES]),
            _section("REPLY WITH THIS JSON", [amend_schema(inputs.hp is not None)]),
        ]
    )


def prompt_hash() -> str:
    """First 12 hex of SHA-256 of this module's bytes."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
