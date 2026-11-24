"""The Mastermind fact layer's shared shapes (spec §8, §8.6; Mastermind B1 Task 2).

Every fact is built by deterministic Python, carries ``as_of`` and ``source``, and is read-only:
Claude reads facts, never writes one. A block renders as ``=== NAME (as of ...; source) ===``
followed by one ``<prefix><n> <text>`` line per fact. Ids are positional (``BK1``, ``BK2`` ...)
and stable within one rendered prompt, which is all grounding needs. Standard library only, so
the reporting tier, the analytics tier and the reasoning layer can all import it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

PREFIXES = ("BK", "MK", "EV", "NM", "TR")

# The §8.6 freshness limits (plan ruling R-D2). A block older than its limit renders as STALE.
BOOK_RTH = timedelta(minutes=5)  # the BOOK block during RTH
BOOK_CLOSED = timedelta(hours=18)  # the BOOK block outside RTH
PICTURE = timedelta(hours=6)  # the market picture
DOSSIER_WEEKDAYS = 3  # dossier prose: weekdays, not a timedelta
DAILY = timedelta(hours=26)  # EVENTS, TRACK RECORD, MARKET STATE, NAMES: a day plus EOD jitter


@dataclass(frozen=True, slots=True)
class Fact:
    key: str  # a stable semantic key ("account.nlv", "pos.NVDA 261127P205.prob_otm")
    text: str  # the line as shown, without its id
    values: tuple[float, ...] = ()  # every number the line shows, for grounding
    level: bool = False  # a Python price level a falsifier may cite (§8.6)


@dataclass(frozen=True, slots=True)
class FactBlock:
    name: str  # "BOOK" | "MARKET STATE" | "EVENTS (45 DAYS)" | "NAMES" | "TRACK RECORD"
    prefix: str  # one of PREFIXES
    facts: tuple[Fact, ...]
    as_of: datetime | None  # aware UTC; None = unknown, which reads stale
    max_age: timedelta  # the §8.6 freshness limit
    source: str
    dropped: int = 0  # facts left out by a size limit; the block says so
    note: str = ""  # one line shown under the header (a label, a gap)


def is_stale(block: FactBlock, now: datetime) -> bool:
    """True when the block has no ``as_of`` or is older than its ``max_age`` at *now*."""
    return block.as_of is None or now - block.as_of > block.max_age


def fact_ids(block: FactBlock) -> dict[str, Fact]:
    """``{"BK1": fact, ...}`` in render order."""
    return {f"{block.prefix}{i}": f for i, f in enumerate(block.facts, 1)}


def _when(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%d %H:%MZ")


def render_block(block: FactBlock, now: datetime) -> str:
    """The block as prompt text. A stale block renders as its header with ``STALE since ...``
    and no facts (§8.6: labelled and dropped), so nothing stale can be cited or grounded."""
    if is_stale(block, now):
        since = _when(block.as_of) if block.as_of else "unknown"
        return f"=== {block.name} (STALE since {since}; not shown) ==="
    assert block.as_of is not None
    lines = [f"=== {block.name} (as of {_when(block.as_of)}; {block.source}) ==="]
    if block.note:
        lines.append(block.note)
    lines += [f"{fid} {fact.text}" for fid, fact in fact_ids(block).items()]
    if block.dropped:
        lines.append(f"({block.dropped} more left out by the size limit)")
    return "\n".join(lines)


def shown_facts(blocks: list[FactBlock], now: datetime) -> dict[str, Fact]:
    """Every fact id a prompt built from *blocks* shows (stale blocks show none)."""
    out: dict[str, Fact] = {}
    for b in blocks:
        if not is_stale(b, now):
            out.update(fact_ids(b))
    return out


def tokens(text: str) -> int:
    """The size estimate every ceiling uses (plan ruling R-E1): characters / 4, rounded up."""
    return math.ceil(len(text) / 4)


def trim(block: FactBlock, max_tokens: int) -> FactBlock:
    """*block* with facts dropped from the end until its rendering fits *max_tokens*; the number
    dropped is added to ``dropped`` (the rendering says so). Never drops below zero facts. A block
    with no ``as_of`` renders no facts at all, so it is returned unchanged."""
    if block.as_of is None:
        return block
    facts = list(block.facts)
    dropped = block.dropped
    while facts:
        candidate = replace(block, facts=tuple(facts), dropped=dropped)
        if tokens(render_block(candidate, block.as_of)) <= max_tokens:
            break
        facts.pop()
        dropped += 1
    return replace(block, facts=tuple(facts), dropped=dropped)
