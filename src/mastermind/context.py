"""What one brief or amendment call is shown (Mastermind B2 Task 8; spec §9.3, plan ruling R-C4).

The B1 fact layer over the planned names, Python's own numbered menus (today's blocked and
trimmed lots ``BL#``, the open repair proposals ``RP#``, the guardrail's questions ``PQ#``), the
stored regime per index, and which of the day's falsifiers its close fired, as booleans only:
yesterday's prose is never shown. The only module of ``src/mastermind/`` that imports the fact
layer's renderer. Everything is read; nothing is written.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from src.claude.fact_context import FactContext, brief_context
from src.common import brief_view
from src.common.config import get_config
from src.common.market_hours import next_session
from src.common.universe import effective_universe
from src.mastermind import questions, trading_read
from src.mastermind.plan import falsifier_state, level_symbol
from src.mastermind.questions import Question
from src.mastermind.trading_read import BlockedLot, RepairItem

_ET = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class BriefInputs:
    day: date  # the ET day the call is written on (the day of the blocked lots and repairs)
    plan_day: date  # the ET session its items serve
    facts: FactContext
    names: list[str]  # the names an item may be about
    blocked: dict[str, BlockedLot]  # BL#
    repairs: dict[str, RepairItem]  # RP#
    questions: dict[str, Question]  # PQ#
    regimes: dict[str, str]  # the stored regime per index
    yesterday: list[tuple[str, str]]  # (falsifier fact id, fired | held | unmeasured)


def _aware(now: datetime) -> datetime:
    return now if now.tzinfo else now.replace(tzinfo=UTC)


def brief_names() -> list[str]:
    """The names the brief plans: the held ones, then the universe's ``would_own`` and
    ``actively_wheeling``, each once, upper-cased."""
    universe = effective_universe()
    raw = [
        *trading_read.held_names(),
        *(universe.get("would_own") or []),
        *(universe.get("actively_wheeling") or []),
    ]
    return list(dict.fromkeys(str(n).upper() for n in raw if n))


def yesterday_falsifiers(day: date) -> list[tuple[str, str]]:
    """Which falsifiers of *day*'s plan *day*'s settled close fired. A level whose symbol has no
    close for the day is unmeasured."""
    out: list[tuple[str, str]] = []
    for f in brief_view.falsifiers(day):
        symbol = level_symbol(f.key)
        close = trading_read.last_close(symbol, day) if symbol else None
        price = close[1] if close is not None and close[0] == day else None
        out.append((f.fact, falsifier_state(f.direction, f.level, price)))
    return list(dict.fromkeys(out))


def build_inputs(now: datetime) -> BriefInputs:
    """The post-close brief's inputs at *now*: its plan day is the next trading session."""
    at = _aware(now)
    day = at.astimezone(_ET).date()
    names = brief_names()
    asked = questions.build(names, day, n=get_config().mastermind.probability_questions)
    return BriefInputs(
        day=day,
        plan_day=next_session(day),
        facts=brief_context(names, at),
        names=names,
        blocked={f"BL{i}": lot for i, lot in enumerate(trading_read.blocked_lots(day), 1)},
        repairs={f"RP{i}": item for i, item in enumerate(trading_read.open_repairs(day), 1)},
        questions={q.key: q for q in asked},
        regimes=trading_read.regimes(),
        yesterday=yesterday_falsifiers(day),
    )


def build_amend_inputs(now: datetime, names: Sequence[str]) -> BriefInputs:
    """An amendment's inputs: the flagged names' facts and the regime. Its plan day is today and
    no menu is posed (an amendment answers with items only)."""
    at = _aware(now)
    day = at.astimezone(_ET).date()
    wanted = list(dict.fromkeys(n.upper() for n in names if n))
    return BriefInputs(
        day=day,
        plan_day=day,
        facts=brief_context(wanted, at),
        names=wanted,
        blocked={},
        repairs={},
        questions={},
        regimes=trading_read.regimes(),
        yesterday=[],
    )
