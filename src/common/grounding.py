"""Deterministic grounding, shared (Mastermind spec §8.6; Mastermind B1 Task 13).

Generalised from ``src/news/grounding.py`` (which now imports its number helpers from here):
every number Claude writes that must be grounded (a ``$``, a unit, a decimal, or above 10) has
to match a number some fact shown in the call carries, within a relative tolerance; a sentence
holding an ungrounded number is dropped and counted. Cited ids must be ids the call showed.
Falsifier levels must be Python levels (a fact with ``level=True``) or are labelled judgments.
Standard library only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from src.common.fact_types import Fact

NUM = re.compile(r"(?<![A-Za-z0-9])(\$)?([-+]?\d[\d,]*(?:\.(\d+))?)\s?(%|bps|bp|σ|x|×|[KMB]\b)?")
SENT = re.compile(r"(?<=[.!?;])\s+")
FACT_ID = re.compile(r"\b(?:BK|MK|EV|NM|TR)\d+\b")


def extract_numbers(text: str) -> list[tuple[float, int, bool]]:
    """``(value, decimals, must_ground)`` for every number in *text*: a ``$``, a unit, a decimal
    point or a magnitude above 10 must be grounded; a bare small integer ("2 sessions") need not."""
    out = []
    for m in NUM.finditer(text):
        dollar, raw, dec, unit = m.group(1), m.group(2), m.group(3), m.group(4)
        try:
            v = float(raw.replace(",", ""))
        except ValueError:
            continue
        decimals = len(dec) if dec else 0
        must = bool(dollar or unit or dec) or abs(v) > 10
        out.append((v, decimals, must))
    return out


def grounded(value: float, decimals: int, refs: Iterable[float], rel_tol: float) -> bool:
    step = 10**-decimals if decimals else 0.5
    for r in refs:
        tol = max(rel_tol * abs(r), step)
        if abs(value - r) <= tol or abs(abs(value) - abs(r)) <= tol:
            return True
    return False


@dataclass(frozen=True, slots=True)
class Grounded:
    text: str  # the text with every ungrounded sentence removed
    dropped: int  # sentences removed
    valid_ids: tuple[str, ...]  # cited ids the call showed, in citation order
    invalid_ids: tuple[str, ...]  # cited ids it did not


def ground_text(
    text: str,
    cited: Sequence[str],
    facts: Mapping[str, Fact],
    *,
    rel_tol: float = 0.02,
    extra_refs: Iterable[float] = (),
) -> Grounded:
    """Drop every sentence of *text* holding a must-ground number that no shown fact (or
    *extra_refs*: the call's own candidate numbers) carries; split the cited ids into valid and
    invalid. Ids written inside the prose are not evidence and are not checked here."""
    refs = [v for f in facts.values() for v in f.values] + list(extra_refs)
    kept: list[str] = []
    dropped = 0
    for sentence in SENT.split(text.strip()) if text.strip() else []:
        ok = all(grounded(v, d, refs, rel_tol) for v, d, must in extract_numbers(sentence) if must)
        if ok:
            kept.append(sentence)
        else:
            dropped += 1
    valid = tuple(dict.fromkeys(i for i in cited if i in facts))
    invalid = tuple(dict.fromkeys(i for i in cited if i not in facts))
    return Grounded(" ".join(kept), dropped, valid, invalid)


def level_is_python(level: float, facts: Mapping[str, Fact], *, rel_tol: float = 0.002) -> bool:
    """True when *level* equals a Python level (a fact with ``level=True``) within *rel_tol*;
    otherwise the caller labels the level a judgment (§8.6)."""
    refs = [v for f in facts.values() if f.level for v in f.values]
    return any(abs(level - r) <= rel_tol * abs(r) for r in refs)
