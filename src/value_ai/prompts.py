"""The versioned prompts of the value book's analyst (spec §8.1, §8.5) and the one output schema
they share with the interactive skill (``.claude/skills/value/reference/output-schema.json`` is
generated from :data:`OUTPUT_SCHEMA`, spec §8.6, and a test keeps the two equal).

Three call kinds, one shape: a ``standard`` read writes the verdict and a menu letter per list, the
prose and the kill-trigger picks; a ``review`` (a held name's re-evaluation, spec §7.1 step 3)
adds the review state; a ``filing`` read proposes grounded facts from the sliced sections only.
Claude never returns a fair value, a price, a strike, a size or a driver: the schema has no numeric
field for one. It chooses a letter from the scenario menu Python built (Run 2 Track V, Mastermind
spec §10.9), or X for "no view" (Python's own baseline value; the verdict still applies, operator
ruling 2026-11-20).
"""

from __future__ import annotations

import json
from typing import Any

from src.common.value_ai_types import FACT_KINDS, FACT_UNITS, KILL_KINDS, AnalystRequest
from src.value_ai.context import AnalystContext

PROMPT_VERSION = "value-v2"

LETTERS = ["A", "B", "C", "D", "E", "X"]
_SCENARIOS = {"A": "bear", "B": "cautious", "C": "base", "D": "constructive", "E": "bull"}
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lists": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "list": {"type": "string", "enum": ["deep_value", "quality_growth"]},
                    "letter": {"type": "string", "enum": LETTERS},
                    "verdict": {"type": "string", "enum": ["READY", "WATCH", "WAIT", "NO"]},
                    "why": {"type": "string"},
                    "reasons": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["list", "letter", "verdict", "why"],
            },
        },
        "profile": {"type": "string"},
        "why_cheap": {"type": "string"},
        "thesis": {"type": "string"},
        "bear_case": {"type": "string"},
        "kill_triggers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KILL_KINDS)},
                    "threshold": {"type": ["number", "null"]},
                },
                "required": ["kind"],
            },
        },
        "review_state": {
            "type": ["string", "null"],
            "enum": ["INTACT", "WEAKENED", "BROKEN", None],
        },
        "review_why": {"type": "string"},
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(FACT_KINDS)},
                    "value": {"type": ["number", "null"]},
                    "unit": {"type": "string"},
                    "accn": {"type": "string"},
                    "quote": {"type": "string"},
                    "item": {"type": ["string", "null"]},
                },
                "required": ["kind", "accn", "quote"],
            },
        },
    },
    "required": ["lists"],
}

_RULES = """You are the analyst of a long-only value book. You judge healthy companies only:
Python has already checked health, earnings quality and dilution, and those checks are final.
Use only the numbers and text below. Do not invent figures. Every number you write in prose must
appear below. You never set a price, a fair value, a strike, a size or an assumption: you choose a
letter from the scenario menu below, and Python has already done all the arithmetic.
Return ONE JSON object and nothing else."""

_VERDICTS = """Verdicts, per list the name is on:
- READY: buy now (Python still applies the margin of safety and timing on top).
- WATCH: the right company; wait for the price to settle.
- WAIT: the right company at the wrong price.
- NO: not a company to own on this list."""

_MENU_HELP = """Scenario menu: for each list, Python built five scenarios from this company's own filed
history (each assumption sits at a fixed point of the range its history allows; every value is
Python's arithmetic). Choose the ONE letter whose scenario you believe, A (bear) to E (bull), or X
if you have no view: X means Python's own baseline fair value, and your verdict applies on it just
the same. A letter that is not on the menu, or a number, is read as X. You return the letter and a
verdict; never a number."""


def _money(v: float | None) -> str:
    return "n/a" if v is None else f"${v:,.2f}"


def _menus(req: AnalystRequest) -> str:
    blocks = []
    for m in req.menus:
        lines = [
            f"{m.list_name}: Python's baseline fair value {_money(m.python_fair_value)} a share"
        ]
        for item in m.items:
            drivers = " · ".join(f"{k} {v:.3f}" for k, v in item.drivers.items())
            name = _SCENARIOS.get(item.letter, "")
            if item.value is None:
                lines.append(f"  {item.letter} {name}: not available (Python dropped it)")
            else:
                lines.append(f"  {item.letter} {name}: {_money(item.value)} a share · {drivers}")
        lines.append("  X no view: Python's baseline value; your verdict still applies")
        blocks.append("\n".join(lines))
    return "\n".join(blocks) or "(no menu: choose X for every list)"


def _menu(req: AnalystRequest) -> str:
    lines = []
    for kind, bound in req.kill_menu.items():
        if bound is None:
            lines.append(f"- {kind} (no threshold: fires on a grounded filing fact)")
        else:
            lines.append(f"- {kind}: threshold in {bound.lo:g}..{bound.hi:g}")
    return "\n".join(lines)


def _context(ctx: AnalystContext) -> str:
    parts = [ctx.dossier or "(no dossier for this name)"]
    parts.append("Recent stories (pile 1-2):")
    parts += [f"- {h}" for h in ctx.headlines] or ["- (none)"]
    parts.append("Earnings dates:")
    parts += [f"- {e}" for e in ctx.earnings] or ["- (none known)"]
    if ctx.unavailable:
        parts.append("Unavailable: " + ", ".join(ctx.unavailable))
    return "\n".join(parts)


def _shape(req: AnalystRequest) -> dict[str, Any]:
    lists = [
        {
            "list": name,
            "letter": "A|B|C|D|E|X",
            "verdict": "READY|WATCH|WAIT|NO",
            "why": "one line",
            "reasons": ["a short id for each fact the call rests on"],
        }
        for name in req.lists
    ]
    shape: dict[str, Any] = {
        "lists": lists,
        "profile": "what the business is and what moves it, two sentences",
        "why_cheap": "one paragraph citing the numbers above",
        "thesis": "what has to be true for the price to reach fair value",
        "bear_case": "the strongest case against, in a short seller's voice",
        "kill_triggers": [{"kind": "one of the menu", "threshold": 0.0}],
    }
    if req.kind == "review":
        shape["review_state"] = "INTACT|WEAKENED|BROKEN"
        shape["review_why"] = "one line"
    return shape


def build_prompt(req: AnalystRequest, ctx: AnalystContext) -> str:
    """The prompt for one read. A filing read asks for facts only."""
    if req.kind == "filing":
        sections = "\n\n".join(
            f"--- {s.form} {s.accn} · {s.section} ---\n{s.text}" for s in req.sections
        )
        return "\n\n".join(
            [
                _RULES,
                "Task: extract facts from the filing sections below. Each fact needs the "
                "accession number and a VERBATIM quote (copied exactly, 300 characters at most) "
                "that contains its number. Python checks every quote against the filing and "
                "drops any that does not match. Kinds: " + ", ".join(FACT_KINDS) + ". "
                "Use guidance_cut or customer_loss (value null) only when the text says so "
                "plainly. Give lists as [].",
                f"=== {req.symbol}: SCORECARD ===\n{req.card_text}",
                f"=== FILING SECTIONS ===\n{sections or '(none)'}",
                'Reply shape: {"lists": [], "facts": [{"kind": "...", "value": 0.0, "unit": '
                f'"{"|".join(FACT_UNITS)}", "accn": "...", "quote": "...", "item": null}}]}}',
            ]
        )
    blocks = [
        _RULES,
        _VERDICTS,
        _MENU_HELP,
        f"=== {req.symbol}: SCORECARD (Python's numbers) ===\n{req.card_text}",
        f"=== SCENARIO MENU ===\n{_menus(req)}",
        f"=== KILL-TRIGGER MENU (pick up to {req.max_kill_triggers}) ===\n{_menu(req)}",
        f"=== WHAT THE NEWS SAYS ===\n{_context(ctx)}",
    ]
    if req.kind == "review":
        blocks.append(
            "=== RE-EVALUATION (Python decided to re-evaluate; you judge the thesis) ===\n"
            f"{req.trigger_text}\nState INTACT, WEAKENED or BROKEN. A headline alone changes "
            "nothing about what the company is worth."
        )
    blocks.append("Reply shape:\n" + json.dumps(_shape(req), indent=1))
    return "\n\n".join(blocks)
