"""``data/mastermind.db``: the Mastermind's own SQLite file (Mastermind B2 Task 1; spec §12).

A separate engine and ``MastermindBase`` (the ``src/spreads/store.py`` pattern), so ``create_all``
can never build a Mastermind table in the trading DB or a wheel table here. Timestamps are naive
UTC. Only ``src/mastermind/`` constructs these rows (``tests/test_mastermind_b2_fence.py``); the
trading path reads them only through ``src/common/plan_view.py`` and everyone else through
``src/common/brief_view.py``, both ``mode=ro`` plain SQL.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from src.common.config import get_config


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class MastermindBase(DeclarativeBase):
    pass


class MmRunRow(MastermindBase):
    """One run of ``scripts/run_mastermind.py`` (brief, check or amend): its day and how it ended.
    ``status`` is ``ok``, ``missing`` (with its ``cause``, R-F6 plus ``budget``, ``late``,
    ``disabled``, ``no_trigger``) or ``running`` (a run that never finished reads as one)."""

    __tablename__ = "mm_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8))  # brief | check | amend
    day: Mapped[date] = mapped_column(Date, index=True)  # the plan day the run serves
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="running")
    cause: Mapped[str | None] = mapped_column(String(20), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")


class MmBriefRow(MastermindBase):
    """One brief or amendment call (the ``spread_day_plans`` pattern, spec §9.3): prompt, raw
    response, the R-E5 stamp plus ``backend``, latency, cost and ``failed``. ``day`` is the ET
    session the plan applies to (a brief at 17:30 serves the next session). Only a row with
    ``backend == "cli"`` and ``failed`` false can carry a plan the trading path reads."""

    __tablename__ = "mm_briefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(8))  # brief | amend
    day: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    backend: Mapped[str] = mapped_column(String(8), default="cli")
    model: Mapped[str] = mapped_column(String(64), default="")
    effort: Mapped[str] = mapped_column(String(12), default="")
    prompt_version: Mapped[str] = mapped_column(String(16), default="")
    prompt_hash: Mapped[str] = mapped_column(String(12), default="")
    context_version: Mapped[str] = mapped_column(String(12), default="")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(String(20), nullable=True)
    failed: Mapped[bool] = mapped_column(Boolean, default=False)
    prompt_text: Mapped[str] = mapped_column(Text, default="")
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    thesis: Mapped[str] = mapped_column(Text, default="")
    regime_read: Mapped[str | None] = mapped_column(String(12), nullable=True)
    would_ease: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    falsifiers: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[dict] = mapped_column(JSON, default=dict)  # opportunities / avoids (operator)
    facts: Mapped[dict] = mapped_column(
        JSON, default=dict
    )  # the shown fact snapshot {id: [key, text, values, level]}
    dropped: Mapped[dict] = mapped_column(JSON, default=dict)  # {reason: count}
    n_items: Mapped[int] = mapped_column(Integer, default=0)
    names: Mapped[list] = mapped_column(JSON, default=list)  # an amendment's names
    trigger_ids: Mapped[list] = mapped_column(JSON, default=list)


class MmPlanItemRow(MastermindBase):
    """One validated name item of a brief or an amendment (spec §9.3). Only valid items are
    stored; the brief row counts the dropped ones by reason."""

    __tablename__ = "mm_plan_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    stance: Mapped[str] = mapped_column(String(8))  # add | hold | no_adds | reduce
    max_new_lots: Mapped[int] = mapped_column(Integer, default=0)
    until_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    until_event: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MmHpLetterRow(MastermindBase):
    """Claude's paper put budget letter for one session's menu (spec §10.7): ``letter`` is a menu
    letter or ``N`` (no buy); ``day`` is the session Python would send in."""

    __tablename__ = "mm_hp_letters"
    __table_args__ = (UniqueConstraint("brief_id", name="uq_mm_hp_letters_brief"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    menu_id: Mapped[int] = mapped_column(Integer)
    letter: Mapped[str] = mapped_column(String(1))
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MmCheckRow(MastermindBase):
    """One 08:45 deterministic check (spec §9.1): the flags (``[{symbol, cause, detail}]``), every
    falsifier's state (``[{fact, state}]``, ``fired`` / ``held`` / ``unmeasured``) and what could
    not be read (``unmeasured``: ``premarket``, ``news``)."""

    __tablename__ = "mm_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    flags: Mapped[list] = mapped_column(JSON, default=list)
    falsifiers: Mapped[list] = mapped_column(JSON, default=list)
    unmeasured: Mapped[list] = mapped_column(JSON, default=list)


class MmViewRow(MastermindBase):
    """Claude's view on one menu Python posed in a brief (spec §10.5, §7): ``kind`` ``blocked``
    (a ``sizing_actions`` row of the brief's ET day; ``pick`` ``sent`` = keep the block,
    ``deterministic`` = would ease) or ``repair`` (a ``repair_proposals`` row; ``take`` /
    ``skip``). ``ref`` is the prompt's id (``BL3``), ``ref_id`` the trading-DB row's id."""

    __tablename__ = "mm_views"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET day of the viewed rows
    kind: Mapped[str] = mapped_column(String(8))  # blocked | repair
    ref: Mapped[str] = mapped_column(String(8))
    ref_id: Mapped[int] = mapped_column(Integer)
    pick: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list] = mapped_column(JSON, default=list)


class MmProbabilityRow(MastermindBase):
    """One exogenous question of the guardrail (spec §11.4): Python's level and resolution date,
    the market-implied probability N(d2) stored when asked, Claude's answer, and the outcome once
    Python resolves it. Never read by a lever."""

    __tablename__ = "mm_probabilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    key: Mapped[str] = mapped_column(String(8))  # PQ1..
    symbol: Mapped[str] = mapped_column(String(16))
    level: Mapped[float] = mapped_column(Float)
    resolve_on: Mapped[date] = mapped_column(Date, index=True)
    market_p: Mapped[float] = mapped_column(Float)
    claude_p: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1: closed at or above
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MmStanceRow(MastermindBase):
    """The C1 hedge stance of a brief (spec §10.6): ``stance`` ``hold`` / ``add`` / ``cash_in`` /
    ``none``, ``letter`` the HP menu letter an ``add`` names (else ``N``). Record only."""

    __tablename__ = "mm_stances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    stance: Mapped[str] = mapped_column(String(8))
    menu_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    letter: Mapped[str] = mapped_column(String(1), default="N")
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _resolve_url() -> str:
    """Absolute sqlite URL for mastermind.db. Patched in tests."""
    return get_config().mastermind_db_url_abs()


def get_mastermind_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        url = _resolve_url()
        if url.startswith("sqlite:///"):
            Path(url[len("sqlite:///") :]).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, future=True)

        @event.listens_for(_engine, "connect")
        def _set_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        _SessionLocal = sessionmaker(bind=_engine, future=True, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    """Forget the engine (tests point ``_resolve_url`` at a temp file between cases)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine, _SessionLocal = None, None


def init_mastermind_db() -> None:
    MastermindBase.metadata.create_all(get_mastermind_engine())


@contextmanager
def mastermind_session() -> Iterator[Session]:
    get_mastermind_engine()
    assert _SessionLocal is not None
    s = _SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
