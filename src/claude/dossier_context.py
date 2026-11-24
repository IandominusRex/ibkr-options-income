"""The ticker dossiers as a prompt block, for the headless Claude calls that read them.

The news process builds a dossier for every name the book cares about and stores it in
``data/news.db``; this module only reads them (through ``src.news.store.readonly``, SQLite
``mode=ro``) and renders them with the one neutral function every reader shares
(``src.common.dossier_text``). The trade review gets a compact note for each reviewed name
(capped, in the candidates' priority order); a ``/scan TICKER`` deep-dive and a roll review get
the full note for their one name. Enrichment tier: the block reaches prompt text and the
review-reuse fingerprint (``prose_key``) and nothing else. It is never imported by ``engine/``,
``execution/``, ``strategies/`` or ``spreads/`` (``tests/test_eval_skills.py``,
``tests/test_news_fence.py``).

Never raises: an absent or old ``news.db``, an unreadable row or any other failure reads as "no
notes", and a prompt with no notes simply has no ``NAME NOTES`` block.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from src.common.config import get_config
from src.common.dossier_text import render_dossier
from src.common.fact_types import DOSSIER_WEEKDAYS
from src.common.schemas import TickerDossier
from src.news.store import queries
from src.news.store.readonly import read_only_session

log = logging.getLogger(__name__)

_DEFAULT_STALENESS_HOURS = 26.0
_ET = ZoneInfo("America/New_York")
_HEADER = "=== NAME NOTES ==="  # the neutral renderer's own header (asserted by the reader tests)
_PROSE_LABEL = "(the prose below is written by a language model and dated; it is not a Python fact)"
# The renderer's own age label is switched off for a name whose prose is withheld: the label this
# module writes in its place says so, and the prose it would sit on is gone.
_NO_AGE_LABEL_HOURS = 24.0 * 365 * 100


def load_dossiers(symbols: list[str]) -> dict[str, TickerDossier]:
    """The newest stored dossier of each of *symbols* that has one; ``{}`` when there is none or
    the store cannot be read."""
    if not symbols:
        return {}
    try:
        with read_only_session() as s:
            if s is None:
                return {}
            return queries.latest_dossiers(s, symbols)
    except Exception:  # noqa: BLE001 - a reader of an enrichment store must never fail a call
        log.warning("dossiers: could not be read", exc_info=True)
        return {}


def _staleness_hours() -> float:
    try:
        return get_config().news.dossier.staleness_hours
    except Exception:  # noqa: BLE001
        return _DEFAULT_STALENESS_HOURS


def prose_stale_since(d: TickerDossier | None, now: datetime) -> date | None:
    """The ET day *d*'s prose was written when it is more than ``DOSSIER_WEEKDAYS`` weekdays old
    at *now* (§8.6), else ``None``. Weekdays are counted strictly after the prose's ET day, up to
    and including *now*'s, so Friday's prose is one weekday old on Monday and four on the next
    Thursday. A dossier whose prose was never written has none to withhold."""
    if d is None or d.prose_at is None:
        return None
    written = d.prose_at if d.prose_at.tzinfo else d.prose_at.replace(tzinfo=UTC)
    start = written.astimezone(_ET).date()
    end = (now if now.tzinfo else now.replace(tzinfo=UTC)).astimezone(_ET).date()
    weekdays = sum(
        1
        for n in range(start.toordinal() + 1, end.toordinal() + 1)
        if date.fromordinal(n).weekday() < 5
    )
    return start if weekdays > DOSSIER_WEEKDAYS else None


def _render_name(
    symbol: str, d: TickerDossier | None, *, now: datetime, staleness_hours: float, compact: bool
) -> str:
    """One name's note. Prose past its limit (the story, its evidence, the quoted figures and the
    events: everything ``prose_at`` dates) is dropped and replaced by one labelled line under the
    name's header; the structured facts, health, sentiment and profile stay."""
    since = prose_stale_since(d, now)
    if d is None or since is None:
        return render_dossier(
            d, symbol=symbol, now=now, staleness_hours=staleness_hours, compact=compact
        )
    kept = d.model_copy(
        update={"story": "", "story_evidence": [], "reported": [], "events": [], "stale": False}
    )
    text = render_dossier(
        kept, symbol=symbol, now=now, staleness_hours=_NO_AGE_LABEL_HOURS, compact=compact
    )
    head, _, rest = text.partition("\n")
    return "\n".join(
        [head, f"(prose STALE since {since.isoformat()}; not shown)", *([rest] if rest else [])]
    )


def dossier_block(
    symbols: list[str],
    dossiers: dict[str, TickerDossier],
    *,
    now: datetime,
    compact: bool,
    max_names: int,
) -> str:
    """The ``=== NAME NOTES ===`` block for the first *max_names* of *symbols* (upper-cased, each
    once, in the order given), then ``(N more names without notes in this prompt)`` when any were
    cut. Empty when there are no names or no dossier at all: a prompt without notes carries no
    block (a name with no dossier beside others that have one reads ``(no notes yet)``).

    The header line carries the label that the prose below it is a language model's, dated, and
    not a Python fact; a name whose prose is more than three weekdays old (§8.6) keeps its Python
    facts and shows ``(prose STALE since <date>; not shown)`` where the prose was."""
    names = list(dict.fromkeys(s.upper() for s in symbols))
    if not names or not dossiers:
        return ""
    shown = names[:max_names]
    hours = _staleness_hours()
    notes = [
        _render_name(n, dossiers.get(n), now=now, staleness_hours=hours, compact=compact)
        for n in shown
    ]
    text = f"{_HEADER} {_PROSE_LABEL}\n" + "\n\n".join(notes)
    if len(names) > len(shown):
        text += f"\n({len(names) - len(shown)} more names without notes in this prompt)"
    return text


def load_dossier_block(symbols: list[str], now: datetime, *, compact: bool) -> str:
    """Read *symbols*' dossiers and render their block, with no cap. Never raises."""
    return dossier_block(
        symbols, load_dossiers(symbols), now=now, compact=compact, max_names=max(1, len(symbols))
    )


def prose_key(d: TickerDossier | None) -> str | None:
    """What a review fingerprint keys a name's notes on: when its prose was written and its
    events (id and date), marked when the prose is stale; ``None`` for no dossier.

    Deliberately **not** the dossier's ``version``: that changes on every hourly numbers refresh,
    which would defeat review reuse. A reused review is therefore never older than the prose and
    events it read; the numbers it read are at most an hour old (ruling 43). A failed prose
    rebuild flips ``stale`` without a new ``prose_at``, and the note the model reads then carries
    a stale label, so the key changes with it.
    """
    if d is None:
        return None
    events = ";".join(sorted(f"{e.id}:{e.on.isoformat()}" for e in d.events))
    when = d.prose_at.isoformat() if d.prose_at is not None else "-"
    return f"{when}|{events}" + (":stale" if d.stale else "")
