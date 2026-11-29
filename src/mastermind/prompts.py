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
    from src.mastermind.context import BriefInputs

PROMPT_VERSION = "2026-12-b2.1"

ROLE = (
    "You plan tomorrow's session for a cash-secured put and covered call book. Python decides "
    "every order; your plan can only lower how many new puts Python opens on a name, and today "
    "it is recorded, not applied."
)
AMEND_ROLE = (
    "You amend today's plan for a cash-secured put and covered call book: something since it was "
    "written flagged the names below. Python decides every order; your plan can only lower how "
    "many new puts Python opens on a name, and today it is recorded, not applied."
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
        "flip, call wall and put wall.",
    ]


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
            _section("YESTERDAY'S FALSIFIERS", yesterday),
            _section("RULES", rules),
            _section("REPLY WITH THIS JSON", [BRIEF_SCHEMA]),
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
            _section("RULES", [*_item_rules(list(flagged)), *_CLOSING_RULES]),
            _section("REPLY WITH THIS JSON", [AMEND_SCHEMA]),
        ]
    )


def prompt_hash() -> str:
    """First 12 hex of SHA-256 of this module's bytes."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
