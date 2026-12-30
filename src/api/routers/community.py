"""GET /community/candidates: the weekly community scan's newest report, for the Weekly candidates page.

Owner-only and read-only: it reads the scan's run files through ``src/api/community_files.py`` (the
API never imports ``src.community``), the effective universe and the research directory, and writes
nothing. An unreadable file is never a 500: the answer is a 200 whose ``state`` says what happened.
Unknown is ``null``, never ``0``.

``addable`` is worked out here, not on the page, so a name never looks addable when it is not: a list
is addable only if it is the watchlist or would-own list (the web cannot touch the others), the name
is in the research directory, it is not reserved for the credit spreads book, and it is not already on
that list. Nothing on this page decides anything; adding a name is the Universe page's own command.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.api import community_files
from src.api.deps import OwnerUser, ResearchDb
from src.api.models.community import (
    CandidatesResponse,
    CommunityAddableOut,
    CommunityBelowBarOut,
    CommunityClaudeOut,
    CommunityFactsOut,
    CommunityRunOut,
    CommunityScheduleOut,
    CommunityScreenOut,
    CommunitySourceOut,
    CommunityTickerOut,
    CommunityUniverseRowOut,
    CommunityVerdictOut,
    CommunityWhyOut,
)
from src.common.books import is_spreads_underlying
from src.common.config import CommunityCfg, get_config
from src.common.universe import effective_universe
from src.research.store.models import SymbolRow

log = logging.getLogger(__name__)

router = APIRouter(tags=["community"])

_ET = ZoneInfo("America/New_York")
_GROUPS = frozenset({"consider", "differ", "watch", "skip", "too_risky", "mine"})
# The universe lists a name can be on, in the scan's own words.
_LISTS = ("indexes", "watchlist", "would_own", "actively_wheeling")
_ADDABLE_LISTS = ("watchlist", "would_own")  # the only two the web can change


def _now_et() -> datetime:
    return datetime.now(UTC).astimezone(_ET)


def _slot_time(cfg: CommunityCfg) -> time:
    hh, mm = (int(p) for p in cfg.run_time_et.split(":"))
    return time(hh, mm)


def _next_due(cfg: CommunityCfg, now: datetime) -> datetime:
    """The next ``run_day`` at ``run_time_et`` after *now* (aware, ET)."""
    at = _slot_time(cfg)
    days = (cfg.run_weekday - now.weekday()) % 7
    due = datetime.combine(now.date() + timedelta(days=days), at, tzinfo=_ET)
    return due if due > now else due + timedelta(days=7)


def _known(research: Session, symbol: str) -> bool:
    """Is *symbol* in the research directory? A read that fails says no: a name that cannot be
    checked is never offered for adding."""
    try:
        return research.get(SymbolRow, symbol) is not None
    except SQLAlchemyError:
        log.warning("community: the research directory could not be read", exc_info=True)
        return False


def _addable(
    *, known: bool, reserved: bool, suggested: list[str], lists_now: list[str]
) -> CommunityAddableOut:
    if reserved:
        return CommunityAddableOut(watchlist=False, would_own=False, reason_not="reserved")
    if not known:
        return CommunityAddableOut(watchlist=False, would_own=False, reason_not="not_in_research")
    if suggested and all(name == "indexes" for name in suggested):
        return CommunityAddableOut(watchlist=False, would_own=False, reason_not="index")
    return CommunityAddableOut(
        watchlist="watchlist" not in lists_now, would_own="would_own" not in lists_now
    )


def _ticker(raw: dict[str, Any], research: Session, universe: dict[str, Any]) -> CommunityTickerOut:
    tally, facts, base = raw["tally"], raw["facts"], raw["baseline"]
    symbol = str(facts["symbol"]).upper()
    suggested = [str(name) for name in raw.get("suggested_lists") or []]
    lists_now = [
        name for name in _LISTS if symbol in {str(s).upper() for s in universe.get(name) or []}
    ]
    reserved = bool(raw.get("reserved")) or is_spreads_underlying(symbol)
    known = _known(research, symbol)
    group = raw.get("group")
    claude = raw.get("claude")
    sector = (universe.get("sectors") or {}).get(symbol)
    return CommunityTickerOut(
        symbol=symbol,
        name=str(facts.get("name") or ""),
        is_etf=bool(facts.get("is_etf")),
        group=group if group in _GROUPS else None,
        why=CommunityWhyOut(
            from_screen=bool(raw.get("from_screen")),
            put_people=tally.get("put_people", 0),
            call_people=tally.get("call_people", 0),
            wheel_people=tally.get("wheel_people", 0),
            selling_people=tally.get("selling_people", 0),
            people=tally.get("people", 0),
            pasted_pages=raw.get("pasted_pages", 0),
            pasted_kinds=raw.get("pasted_kinds") or [],
            added_by_you=bool(raw.get("added_by_you")),
            sources=tally.get("sources") or [],
            new_this_week=bool(raw.get("new_this_week")),
        ),
        python=CommunityVerdictOut.model_validate(base),
        claude=CommunityClaudeOut.model_validate(claude) if claude else None,
        facts=CommunityFactsOut.model_validate(facts),
        lists_at_run=[str(name) for name in raw.get("universe_lists") or []],
        lists_now=lists_now,
        suggested_lists=suggested,
        suggested_sector=str(raw.get("suggested_sector") or "") or None,
        sector_tag_now=str(sector) if sector else None,
        addable=_addable(known=known, reserved=reserved, suggested=suggested, lists_now=lists_now),
        reserved=reserved,
        leveraged=bool(facts.get("leveraged")),
        option_income_fund=bool(facts.get("option_income_fund")),
        known_to_research=known,
    )


_REVIEW_ORDER = {"REMOVE": 0, "WATCH": 1, "KEEP": 2}


def _universe_rows(raw: list[dict[str, Any]]) -> list[CommunityUniverseRowOut]:
    rows = [
        CommunityUniverseRowOut(
            symbol=str(r["symbol"]).upper(),
            verdict=r["verdict"],
            line=str(r.get("line") or ""),
            kept_by_operator=bool(r.get("kept_by_operator")),
            unmeasured=sum(1 for x in r.get("rows") or [] if x.get("level") == "unmeasured"),
        )
        for r in raw
    ]
    return sorted(rows, key=lambda r: (_REVIEW_ORDER[r.verdict], r.symbol))


def _run(raw: dict[str, Any], research: Session, universe: dict[str, Any]) -> CommunityRunOut:
    """The run file as the API's own models. Raises ``ValueError``, ``KeyError`` or ``TypeError``
    when the file is not a scan report (pydantic's errors are ``ValueError``)."""
    screen = raw.get("screen")
    return CommunityRunOut(
        day=raw["day"],
        generated_at=raw["generated_at"],
        since=raw["since"],
        market_open=bool(raw.get("market_open")),
        account_known=bool(raw.get("account_known")),
        claude_status=str(raw.get("claude_status") or ""),
        notes=[str(n) for n in raw.get("notes") or []],
        sources=[CommunitySourceOut.model_validate(s) for s in raw.get("sources") or []],
        screen=CommunityScreenOut.model_validate(screen) if screen else None,
        below_bar=[CommunityBelowBarOut.model_validate(b) for b in raw.get("below_bar") or []],
        tickers=[_ticker(t, research, universe) for t in raw.get("tickers") or []],
        universe=_universe_rows(raw.get("universe") or []),
    )


@router.get("/community/candidates", response_model=CandidatesResponse)
def candidates(_: OwnerUser, research: ResearchDb) -> CandidatesResponse:
    """The newest readable weekly report, and how the weekly check stands."""
    cfg = get_config().community
    now = _now_et()
    universe = effective_universe()

    run: CommunityRunOut | None = None
    unreadable_newer: list[date] = []
    saw_any = False
    newest_file: date | None = None  # the newest run file of any kind, readable or not
    for day, raw in community_files.runs():
        if newest_file is None:
            newest_file = day
        saw_any = True
        if raw is not None:
            try:
                run = _run(raw, research, universe)
                break
            except (ValueError, KeyError, TypeError, AttributeError):
                log.warning("community: the run of %s is not a scan report", day, exc_info=True)
        unreadable_newer.append(day)

    age_days = (now.date() - run.day).days if run is not None else None
    slot = community_files.last_slot()
    missed = False
    # A slot that wrote a file, even one that does not open, is not "wrote no report": that state is the
    # unreadable one, and the two are never both shown.
    if slot is not None and (newest_file is None or slot > newest_file):
        due_by = datetime.combine(slot, _slot_time(cfg), tzinfo=_ET)
        missed = now > due_by + timedelta(minutes=cfg.run_timeout_minutes)

    return CandidatesResponse(
        as_of=datetime.now(UTC),
        enabled=cfg.enabled,
        schedule=CommunityScheduleOut(
            run_day=cfg.run_day, run_time_et=cfg.run_time_et, next_due_et=_next_due(cfg, now)
        ),
        state="ok" if run is not None else ("unreadable" if saw_any else "never_run"),
        stale=age_days is not None and age_days > 7 + cfg.max_wait_days,
        run_missed=missed,
        age_days=age_days,
        unreadable_newer=unreadable_newer,
        run=run,
    )
