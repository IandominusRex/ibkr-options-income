"""The fact layer as prompt text, for the two reviews and the Mastermind's brief that read it
(Mastermind B1 Task 15; B2 Task 8).

The five blocks of spec section 8 (BOOK, MARKET STATE, EVENTS, NAMES, TRACK RECORD) are built by
deterministic, read-only code in ``src/reporting/`` and ``src/analytics/``; this module only calls
the builders, trims each block to its token budget (ruling R-E1), renders them (each prints as
``=== BOOK (as of ...; source) ===`` and so on) and returns the text with the ids it shows, so the runner can ground what Claude cites (``src/common/grounding.py``).

Enrichment tier: the text reaches the candidate review, the roll review and the Mastermind's
brief and amendment prompts and nothing else. It is never imported by ``engine/``, ``execution/``, ``strategies/`` or ``spreads/``, and the
local Ollama reviewer gets no fact block (R-E2: a 4B model's window). Nothing here raises: a block
whose builder fails is replaced by ``=== <NAME> (unavailable) ===`` and the failure is logged.
``claude.facts.enabled: false`` returns an empty context, which restores the prompts as they were.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.analytics.market_state import build_market_block
from src.common.config import get_config
from src.common.fact_types import Fact, FactBlock, render_block, shown_facts, tokens, trim
from src.reporting.book_facts import build_book_block
from src.reporting.event_facts import build_events_block
from src.reporting.name_facts import build_names_block
from src.reporting.track_record import build_track_block

log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parents[2]

# The modules whose bytes make up the context version (R-E5): a change to any of them is a new
# window for the measurement (spec section 11.1). ``plan_context.py`` renders the reviewer's PLAN
# block, which no other digest of the window covers (the review's prompt hash is the strategist's).
CONTEXT_MODULES = (
    "src/common/fact_types.py",
    "src/reporting/book_facts.py",
    "src/analytics/market_state.py",
    "src/reporting/event_facts.py",
    "src/reporting/name_facts.py",
    "src/reporting/track_record.py",
    "src/claude/fact_context.py",
    "src/claude/plan_context.py",
)

FACT_RULES = (
    "FACTS are numbered BK# (book), MK# (market state), EV# (events), NM# (names) and TR# (track "
    "record), each built by Python with its time. Cite the ids you rely on in evidence. Every number "
    "you write must be one shown in this prompt: a sentence with any other number is removed before "
    "anyone reads it. Your training knowledge of prices, levels and stories is stale: never cite it. "
    "Prose marked as written by a language model is context, not a fact."
)

# R-E1: what each block may add to one call, in tokens (characters / 4). The review ceiling is
# 3,000 (BOOK 800, MARKET 400, EVENTS 300, NAMES 400, TRACK 1,100), the roll ceiling 2,000.
REVIEW_BUDGETS = {"BOOK": 800, "MARKET": 400, "EVENTS": 300, "NAMES": 400, "TRACK": 1100}
ROLL_BUDGETS = {"BOOK": 500, "MARKET": 300, "EVENTS": 200, "NAMES": 300, "TRACK": 700}
# B2 R-C4: the Mastermind's brief, scaled to ``mastermind.facts_max_tokens``.
BRIEF_BUDGETS = {"BOOK": 3500, "MARKET": 1500, "EVENTS": 2500, "NAMES": 6000, "TRACK": 1500}

# The names the blocks print, so a block whose builder failed reads the same as one that built.
_NAMES = {
    "BOOK": "BOOK",
    "MARKET": "MARKET STATE",
    "EVENTS": "EVENTS (45 DAYS)",
    "NAMES": "NAMES",
    "TRACK": "TRACK RECORD",
}


@dataclass(frozen=True, slots=True)
class FactContext:
    text: str  # the rendered blocks plus FACT_RULES; "" when disabled
    facts: dict[str, Fact]  # every id the text shows
    tokens: int
    context_version: str


_DIGESTS: dict[tuple[tuple[str, int, int], ...], str] = {}


def _digest(paths: Sequence[str]) -> str:
    """First 12 hex of SHA-256 over the bytes of *paths* (relative to the repo root), in the
    order given. Cached per (path, size, mtime) so an edited file is a new digest."""
    files = [(_ROOT / p) for p in paths]
    key = tuple(
        (str(f), f.stat().st_size, f.stat().st_mtime_ns) if f.exists() else (str(f), -1, -1)
        for f in files
    )
    hit = _DIGESTS.get(key)
    if hit is not None:
        return hit
    h = hashlib.sha256()
    for f in files:
        h.update(f.read_bytes() if f.exists() else b"")
    _DIGESTS[key] = out = h.hexdigest()[:12]
    return out


def context_version() -> str:
    """First 12 hex of SHA-256 over ``CONTEXT_MODULES``' bytes (R-E5), cached."""
    return _digest(CONTEXT_MODULES)


def prompt_hash(kind: str) -> str:
    """First 12 hex of SHA-256 of the prompt module's source bytes (R-E5): the strategist's for a
    candidate review (``kind="review"``), the roll prompt's for a roll review (``"roll"``)."""
    module = "strategist" if kind == "review" else "roll"
    return _digest([f"src/claude/prompts/{module}.py"])


def _empty() -> FactContext:
    return FactContext("", {}, 0, context_version())


def _assemble(
    builders: dict[str, Callable[[int], FactBlock]],
    budgets: dict[str, int],
    total: int,
    now: datetime,
) -> FactContext:
    """Build, trim and render the five blocks. The budgets are scaled so that the blocks and the
    rules together fit *total* (the ceiling is on everything the fact layer adds to the call)."""
    overhead = tokens("\n\n" + FACT_RULES) + len(builders)  # the rules and the block separators
    scale = max(0.0, (total - overhead) / sum(budgets.values()))
    blocks: list[FactBlock] = []
    parts: list[str] = []
    for key, build in builders.items():
        budget = int(budgets[key] * scale)
        try:
            block = trim(build(budget), budget)
        except Exception:
            log.warning("fact context: the %s block could not be built", key, exc_info=True)
            parts.append(f"=== {_NAMES[key]} (unavailable) ===")
            continue
        blocks.append(block)
        parts.append(render_block(block, now))
    text = "\n\n".join(parts + [FACT_RULES])
    return FactContext(text, shown_facts(blocks, now), tokens(text), context_version())


def _enabled() -> tuple[bool, int, int]:
    cfg = get_config().claude.facts
    return bool(cfg.enabled), int(cfg.review_max_tokens), int(cfg.roll_max_tokens)


def review_context(names: Sequence[str], now: datetime) -> FactContext:
    """The fact blocks for a candidate review of *names* (the reviewed underlyings), each trimmed
    to R-E1's review budget. Empty when ``claude.facts.enabled`` is false."""
    on, total, _ = _enabled()
    if not on or total <= 0:
        return _empty()
    ns = list(names)
    return _assemble(
        {
            "BOOK": lambda _b: build_book_block(now, ns),
            "MARKET": lambda _b: build_market_block(now),
            "EVENTS": lambda _b: build_events_block(now, ns),
            "NAMES": lambda _b: build_names_block(now, ns),
            "TRACK": lambda b: build_track_block(now, ns, max_tokens=b),
        },
        REVIEW_BUDGETS,
        total,
        now,
    )


def roll_context(underlying: str, now: datetime) -> FactContext:
    """The fact blocks for a roll review of one *underlying*, each trimmed to R-E1's roll budget.
    Empty when ``claude.facts.enabled`` is false."""
    on, _, total = _enabled()
    if not on or total <= 0:
        return _empty()
    ns = [underlying]
    return _assemble(
        {
            "BOOK": lambda _b: build_book_block(now, ns),
            "MARKET": lambda _b: build_market_block(now),
            "EVENTS": lambda _b: build_events_block(now, ns),
            "NAMES": lambda _b: build_names_block(now, ns),
            "TRACK": lambda b: build_track_block(now, ns, max_tokens=b),
        },
        ROLL_BUDGETS,
        total,
        now,
    )


def brief_context(names: Sequence[str], now: datetime) -> FactContext:
    """The fact blocks for the Mastermind's brief or an amendment about *names*, each trimmed to
    its brief budget. Empty when ``mastermind.facts_max_tokens`` is 0."""
    total = int(get_config().mastermind.facts_max_tokens)
    if total <= 0:
        return _empty()
    ns = list(names)
    return _assemble(
        {
            "BOOK": lambda _b: build_book_block(now, ns),
            "MARKET": lambda _b: build_market_block(now),
            "EVENTS": lambda _b: build_events_block(now, ns),
            "NAMES": lambda _b: build_names_block(now, ns),
            "TRACK": lambda b: build_track_block(now, ns, max_tokens=b),
        },
        BRIEF_BUDGETS,
        total,
        now,
    )
