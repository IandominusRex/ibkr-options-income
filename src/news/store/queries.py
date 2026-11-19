"""Session-parameterised read helpers over data/news.db.

Takes a Session and never opens one, so the news process (read-write engine), the API
(src/api/news_db.py, read-only) and the read-only readers share one query implementation.
Imports no engine module — src/api/ may import this file (spec §10.6).
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from pydantic import ValidationError
from sqlalchemy import String, cast, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.common.schemas import MarketPicture, TickerDossier
from src.news.schemas import ClusterView, EarningsView, EconEventView, ItemView, TriageView
from src.news.store.models import (
    EarningsEventRow,
    EconEventRow,
    MarketPictureRow,
    NewsClusterRow,
    NewsItemRow,
    NewsPostRow,
    NewsRequestRow,
    NewsStateRow,
    PictureStoryRow,
    StoryTriageRow,
    TickerDossierRow,
)


def naive_utc(dt: datetime) -> datetime:
    """Aware → naive UTC for storage (the spreads-store convention). Naive input is assumed UTC."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


def aware_utc(dt: datetime) -> datetime:
    """Stored naive-UTC → aware UTC."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _cluster(s: Session, c: NewsClusterRow, max_items: int) -> ClusterView:
    items = s.scalars(
        select(NewsItemRow)
        .where(NewsItemRow.cluster_id == c.id)
        .order_by(NewsItemRow.fetched_at)
        .limit(max_items)
    )
    return ClusterView(
        id=c.id,
        headline=c.headline,
        category=c.category,
        first_seen=aware_utc(c.first_seen),
        last_seen=aware_utc(c.last_seen),
        source_count=c.source_count,
        source_domains=list(c.source_domains or []),
        tickers=list(c.tickers or []),
        tags=list(c.tags or []),
        topic_class=c.topic_class,
        items=[
            ItemView(
                title=i.title,
                url=i.url,
                source=i.source,
                source_domain=i.source_domain,
                published_at=aware_utc(i.published_at) if i.published_at else None,
                summary=i.summary,
                image_url=i.image_url,
                det_sentiment=i.det_sentiment,
                tickers=list(i.tickers or []),
            )
            for i in items
        ],
    )


def cluster_view(s: Session, cid: int, *, max_items: int = 6) -> ClusterView | None:
    c = s.get(NewsClusterRow, cid)
    return None if c is None else _cluster(s, c, max_items)


def clusters_since(
    s: Session,
    since: datetime,
    *,
    category: str | None = None,
    symbol: str | None = None,
    limit: int = 50,
) -> list[ClusterView]:
    q = select(NewsClusterRow).where(NewsClusterRow.last_seen >= naive_utc(since))
    if category:
        q = q.where(NewsClusterRow.category == category)
    q = q.order_by(NewsClusterRow.source_count.desc(), NewsClusterRow.last_seen.desc())
    if not symbol:
        return [_cluster(s, r, 6) for r in s.scalars(q.limit(limit))]
    # Filter BEFORE limiting: a ticker's single-source story ranks behind every busier macro
    # cluster, so a LIMIT taken first never reaches it. The JSON text match narrows in SQL;
    # the membership test below is the exact check.
    sym = symbol.upper()
    q = q.where(cast(NewsClusterRow.tickers, String).contains(f'"{sym}"', autoescape=True))
    out: list[ClusterView] = []
    for r in s.scalars(q):
        if sym in (r.tickers or []):
            out.append(_cluster(s, r, 6))
            if len(out) >= limit:
                break
    return out


def econ_view(r: EconEventRow) -> EconEventView:
    return EconEventView(
        event_key=r.event_key,
        title=r.title,
        playbook_key=r.playbook_key,
        scheduled_at=aware_utc(r.scheduled_at),
        impact=r.impact,
        forecast=r.forecast,
        previous=r.previous,
        consensus=r.consensus,
        actual=r.actual,
        surprise_dir=r.surprise_dir,
    )


def econ_events_between(s: Session, start: datetime, end: datetime) -> list[EconEventView]:
    rows = s.scalars(
        select(EconEventRow)
        .where(
            EconEventRow.scheduled_at >= naive_utc(start),
            EconEventRow.scheduled_at < naive_utc(end),
        )
        .order_by(EconEventRow.scheduled_at)
    )
    return [econ_view(r) for r in rows]


def earnings_between(
    s: Session, start: date, end: date, symbols: set[str] | None = None
) -> list[EarningsView]:
    rows = s.scalars(
        select(EarningsEventRow)
        .where(EarningsEventRow.report_date >= start, EarningsEventRow.report_date <= end)
        .order_by(EarningsEventRow.report_date, EarningsEventRow.symbol)
    )
    return [
        EarningsView(
            symbol=r.symbol,
            report_date=r.report_date,
            timing=r.timing,
            eps_est=r.eps_est,
            eps_actual=r.eps_actual,
            rev_est=r.rev_est,
            rev_actual=r.rev_actual,
            status=r.status,
        )
        for r in rows
        if symbols is None or r.symbol in symbols
    ]


def ticker_sentiment_rows(
    s: Session, symbol: str, since: datetime
) -> list[tuple[float, datetime, int | None, str]]:
    """Deterministic sentiment inputs only (spec §8 whitelist). Never reads news_posts."""
    rows = s.execute(
        select(
            NewsItemRow.det_sentiment,
            NewsItemRow.published_at,
            NewsItemRow.fetched_at,
            NewsItemRow.cluster_id,
            NewsItemRow.title,
            NewsItemRow.tickers,
        ).where(NewsItemRow.fetched_at >= naive_utc(since), NewsItemRow.det_sentiment.is_not(None))
    )
    sym = symbol.upper()
    out = []
    for det, pub, fetched, cid, title, tickers in rows:
        if sym in (tickers or []):
            out.append((float(det), aware_utc(pub or fetched), cid, title))
    return out


def recent_items_for(s: Session, symbol: str, since: datetime, limit: int) -> list[ItemView]:
    """Newest-first items tagged with *symbol*, one per cluster (spec §8).

    An item not yet clustered (``cluster_id`` NULL) is its own story, so it is never collapsed
    with another unclustered one.
    """
    rows = s.scalars(
        select(NewsItemRow)
        .where(NewsItemRow.fetched_at >= naive_utc(since))
        .order_by(NewsItemRow.fetched_at.desc())
        .limit(500)
    )
    sym = symbol.upper()
    out: list[ItemView] = []
    seen: set[int] = set()
    for r in rows:
        if sym not in (r.tickers or []):
            continue
        if r.cluster_id is not None:
            if r.cluster_id in seen:
                continue
            seen.add(r.cluster_id)
        out.append(
            ItemView(
                title=r.title,
                url=r.url,
                source=r.source,
                source_domain=r.source_domain,
                published_at=aware_utc(r.published_at) if r.published_at else None,
                summary=r.summary,
                image_url=r.image_url,
                det_sentiment=r.det_sentiment,
            )
        )
        if len(out) >= limit:
            break
    return out


# --- API readers (src/api/routers/news.py, spec §7.6) ---------------------------------------

KIND_GROUPS: dict[str, tuple[str, ...]] = {
    "macro": ("macro_print", "breaking"),
    "market": (
        "market_move",
        "vix_spike",
        "late_promotion",
        "digest_premarket",
        "digest_close",
        "digest_week",
    ),
    "tickers": ("ticker_move",),
    "earnings": ("earnings",),
    "briefs": ("brief",),
}


def recent_posts(
    s: Session, *, group: str | None, symbol: str | None, limit: int, before_id: int | None
) -> list[NewsPostRow]:
    q = select(NewsPostRow)
    if group:
        q = q.where(NewsPostRow.kind.in_(KIND_GROUPS[group]))
    if symbol:
        q = q.where(NewsPostRow.subject == symbol.upper())
    if before_id:
        q = q.where(NewsPostRow.id < before_id)
    return list(s.scalars(q.order_by(NewsPostRow.id.desc()).limit(limit)))


def posts_with_subject(s: Session) -> list[NewsPostRow]:
    """Every post that names a subject (a ticker or an index), oldest first: the free-stream
    scoring reads each one's stored explanation verdict (Run 2 foundations Task 28)."""
    return list(
        s.scalars(
            select(NewsPostRow).where(NewsPostRow.subject.is_not(None)).order_by(NewsPostRow.id)
        )
    )


def latest_brief(s: Session, symbol: str) -> NewsPostRow | None:
    return s.scalar(
        select(NewsPostRow)
        .where(NewsPostRow.kind == "brief", NewsPostRow.subject == symbol.upper())
        .order_by(NewsPostRow.id.desc())
        .limit(1)
    )


def request_for(s: Session, symbol: str) -> NewsRequestRow | None:
    return s.scalar(
        select(NewsRequestRow)
        .where(NewsRequestRow.symbol == symbol.upper())
        .order_by(NewsRequestRow.id.desc())
        .limit(1)
    )


def state_values(s: Session, prefix: str) -> dict[str, str]:
    rows = s.scalars(
        select(NewsStateRow).where(NewsStateRow.key.startswith(prefix, autoescape=True))
    )
    return {r.key: r.value for r in rows}


# --- triage, stories and the picture --------------------------------------------------------
# Each reader answers "nothing yet" when its table is missing: the API opens news.db read-only
# and cannot create the tables, so a news.db written before the picture existed must not 500.


def latest_picture(s: Session) -> MarketPicture | None:
    """The newest saved picture. The row's ``stale`` flag wins over the JSON's: a failed rebuild
    marks the row, and a reader must be told. A payload that no longer validates reads as none."""
    try:
        row = s.scalar(
            select(MarketPictureRow)
            .order_by(MarketPictureRow.built_at.desc(), MarketPictureRow.id.desc())
            .limit(1)
        )
    except OperationalError:
        return None
    if row is None:
        return None
    try:
        picture = MarketPicture.model_validate(row.payload)
    except ValidationError:
        return None
    return picture.model_copy(update={"stale": bool(row.stale) or picture.stale})


def triage_since(s: Session, since: datetime) -> list[TriageView]:
    """Triage rows for clusters last seen at or after *since*, newest story first."""
    try:
        rows = s.execute(
            select(StoryTriageRow, NewsClusterRow.headline)
            .join(NewsClusterRow, NewsClusterRow.id == StoryTriageRow.cluster_id)
            .where(NewsClusterRow.last_seen >= naive_utc(since))
            .order_by(NewsClusterRow.last_seen.desc(), StoryTriageRow.id.desc())
        ).all()
    except OperationalError:
        return []
    return [
        TriageView(
            cluster_id=t.cluster_id,
            headline=headline,
            pile=t.pile,
            floor=t.floor,
            reason=t.reason or "",
            judged_at=aware_utc(t.judged_at) if t.judged_at else None,
            promoted_at=aware_utc(t.promoted_at) if t.promoted_at else None,
            promoted_move_pct=t.promoted_move_pct,
            rank=t.rank or 0.0,
        )
        for t, headline in rows
    ]


def active_stories(s: Session) -> list[PictureStoryRow]:
    try:
        return list(
            s.scalars(
                select(PictureStoryRow)
                .where(PictureStoryRow.active.is_(True))
                .order_by(PictureStoryRow.started_on, PictureStoryRow.id)
            )
        )
    except OperationalError:
        return []


def latest_dossier(s: Session, symbol: str) -> TickerDossier | None:
    """The newest saved dossier for *symbol*. A payload that no longer validates reads as none,
    and so does a news.db written before the table existed."""
    try:
        row = s.scalar(
            select(TickerDossierRow)
            .where(TickerDossierRow.symbol == symbol.upper())
            .order_by(TickerDossierRow.built_at.desc(), TickerDossierRow.id.desc())
            .limit(1)
        )
    except OperationalError:
        return None
    if row is None:
        return None
    try:
        return TickerDossier.model_validate(row.payload)
    except ValidationError:
        return None


def latest_dossiers(s: Session, symbols: list[str]) -> dict[str, TickerDossier]:
    """`latest_dossier` for each of *symbols* that has one, keyed by upper-cased symbol."""
    out: dict[str, TickerDossier] = {}
    for symbol in dict.fromkeys(x.upper() for x in symbols):
        found = latest_dossier(s, symbol)
        if found is not None:
            out[symbol] = found
    return out


def piled_clusters_for(
    s: Session, symbol: str, since: datetime, *, limit: int = 16
) -> list[ClusterView]:
    """Clusters naming *symbol*, last seen at or after *since*, that triage put in pile 1 or 2 -
    pile 1 first, then newest. A dossier's story is written only from these."""
    sym = symbol.upper()
    try:
        rows = s.scalars(
            select(NewsClusterRow)
            .join(StoryTriageRow, StoryTriageRow.cluster_id == NewsClusterRow.id)
            .where(
                StoryTriageRow.pile.in_((1, 2)),
                NewsClusterRow.last_seen >= naive_utc(since),
                cast(NewsClusterRow.tickers, String).contains(f'"{sym}"', autoescape=True),
            )
            .order_by(StoryTriageRow.pile, NewsClusterRow.last_seen.desc(), NewsClusterRow.id)
        )
        out: list[ClusterView] = []
        for r in rows:
            if sym in (r.tickers or []):
                out.append(_cluster(s, r, 6))
                if len(out) >= limit:
                    break
        return out
    except OperationalError:
        return []
