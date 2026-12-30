"""Poll every source into data/news.db (spec §5.1). Each method is one source, never raises
past its own boundary (sources already never raise), and is called from service loops."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.common.books import is_spreads_underlying
from src.common.config import NewsCfg
from src.common.schemas import PositionSnapshot
from src.common.universe import effective_universe
from src.data.factory import (
    get_earnings_calendar_provider,
    get_econ_actuals_provider,
    get_econ_schedule_provider,
    get_feed_provider,
    get_finnhub_client,
    get_news_provider,
    get_news_search_provider,
)
from src.data.protocols import EconActualItem, NewsItem
from src.news.aliases import load_aliases
from src.news.earnings import merge_earnings, upsert_earnings
from src.news.ingest import IngestResult, ingest
from src.news.playbook import Playbook, load_playbook, norm_event_title, parse_value, surprise_dir
from src.news.schemas import EconEventView
from src.news.store.models import EconEventRow, FeedStateRow
from src.news.store.queries import econ_view, naive_utc, state_values
from src.news.store.session import news_session
from src.news.store.state import record_source_ok
from src.news.tagging import AliasIndex, build_alias_index
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
_UNIVERSE_LISTS = ("indexes", "watchlist", "would_own", "actively_wheeling")


def held_positions() -> list[PositionSnapshot]:
    snap = load_latest_portfolio_snapshot()
    return list(snap.positions) if snap else []


def held_underlyings() -> set[str]:
    return {(p.underlying or p.symbol).upper() for p in held_positions() if p.position != 0}


def universe_lists(symbol: str) -> list[str]:
    u = effective_universe()
    return [
        name
        for name in _UNIVERSE_LISTS
        if symbol.upper() in {str(x).upper() for x in (u.get(name) or [])}
    ]


def watch_symbols() -> list[str]:
    u = effective_universe()
    syms = {str(x).upper() for name in _UNIVERSE_LISTS for x in (u.get(name) or [])}
    syms |= held_underlyings()
    return sorted(s for s in syms if not is_spreads_underlying(s))


def _yf_items(raw: list[dict]) -> list[NewsItem]:
    from src.claude.news_context import _news_item_from_yfinance

    return [i for i in (_news_item_from_yfinance(r) for r in raw) if i is not None]


def _event_key(scheduled_at: datetime, title: str) -> str:
    return f"{scheduled_at.astimezone(UTC):%Y-%m-%dT%H:%M}|{title}"


def _same_series(ours: str | None, row: EconActualItem) -> bool:
    """False when *row*'s title was mapped from its source's own naming and its last reading is
    not the schedule's: another series, or another unit. A blank last reading may be a zero (the
    source cannot tell the two apart), so it agrees with a zero only."""
    want = parse_value(ours)
    if not row.check_previous or want is None:
        return True
    readings = [v for v in (parse_value(row.previous), parse_value(row.revised)) if v is not None]
    return want in readings if readings else want == 0


def actual_row(
    event: EconEventRow, hhmm: str, rows: Sequence[EconActualItem], pb: Playbook
) -> EconActualItem | None:
    """The calendar row that answers *event*, released at *hhmm* ET: a row of the release's own
    title, else one sharing its playbook key and, as it does, core or not (a key may cover both
    series). Where several answer (month on month and year on year share a title), the one whose
    previous reading, else consensus, is the schedule's; if that leaves several, none: rather a
    missing actual than another release's figure."""
    timed = [
        a
        for a in rows
        if a.et_time == hhmm and a.actual is not None and _same_series(event.previous, a)
    ]
    title = norm_event_title(event.title)
    found = [a for a in timed if norm_event_title(a.title) == title]
    if not found and event.playbook_key:
        core = "core" in title.split()
        found = [
            a
            for a in timed
            if (m := pb.match(a.title)) is not None
            and m.key == event.playbook_key
            and ("core" in norm_event_title(a.title).split()) == core
        ]
    for ours, theirs in ((event.previous, "previous"), (event.forecast, "consensus")):
        want = parse_value(ours)
        if len(found) > 1 and want is not None:
            found = [a for a in found if parse_value(getattr(a, theirs)) == want] or found
    return found[0] if len(found) == 1 else None


class Collector:
    def __init__(self, cfg: NewsCfg) -> None:
        self.cfg = cfg
        self._cursor = 0
        self._alias: AliasIndex | None = None
        self._alias_at: datetime | None = None

    # -- tagging context ---------------------------------------------------------------
    def alias_index(self, now: datetime) -> AliasIndex:
        if (
            self._alias is None
            or self._alias_at is None
            or now - self._alias_at > timedelta(hours=1)
        ):
            syms = watch_symbols()
            self._alias = build_alias_index(
                syms, load_aliases(syms, overrides=self.cfg.tagging.aliases, now=now)
            )
            self._alias_at = now
        return self._alias

    def _scheduled(self, now: datetime) -> tuple[frozenset[str], tuple[str, ...]]:
        lo, hi = naive_utc(now - timedelta(days=1)), naive_utc(now + timedelta(days=1))
        with news_session() as s:
            titles = s.scalars(
                select(EconEventRow.title).where(EconEventRow.scheduled_at.between(lo, hi))
            )
            terms = tuple(sorted({norm_event_title(t) for t in titles if norm_event_title(t)}))
        from src.news.store.models import EarningsEventRow

        with news_session() as s:
            syms = frozenset(
                s.scalars(
                    select(EarningsEventRow.symbol).where(
                        EarningsEventRow.report_date.between(
                            (now - timedelta(days=1)).date(), (now + timedelta(days=1)).date()
                        )
                    )
                )
            )
        return syms, terms

    def _ingest(
        self,
        items: list[NewsItem],
        *,
        category: str,
        origin: str,
        now: datetime,
        alias_index: AliasIndex | None = None,
    ) -> IngestResult:
        if not items:
            return IngestResult()
        syms, terms = self._scheduled(now)
        return ingest(
            items,
            category=category,
            origin=origin,
            alias_index=alias_index if alias_index is not None else self.alias_index(now),
            cfg=self.cfg,
            now=now,
            scheduled_symbols=syms,
            scheduled_terms=terms,
        )

    # -- sources -----------------------------------------------------------------------
    def collect_rss(self, now: datetime) -> int:
        total = 0
        answered = False
        provider = get_feed_provider()
        for feed in self.cfg.sources.rss_feeds:
            with news_session() as s:
                st = s.get(FeedStateRow, feed.url)
                etag, lm = (st.etag, st.last_modified) if st else (None, None)
            res = provider.fetch(feed.url, etag=etag, last_modified=lm)
            with news_session() as s:
                st = s.get(FeedStateRow, feed.url) or FeedStateRow(feed_url=feed.url)
                st.last_polled = naive_utc(now)
                if res.items or res.not_modified:
                    answered = True
                    st.etag, st.last_modified, st.last_ok = (
                        res.etag,
                        res.last_modified,
                        naive_utc(now),
                    )
                s.merge(st)
            total += self._ingest(
                res.items, category=feed.category, origin="rss", now=now
            ).new_items
        if answered:  # at least one feed answered: source_ok means "last good", not "last polled"
            record_source_ok("rss", now)
        return total

    def collect_macro(self, now: datetime) -> int:
        total = 0
        answered = False
        search = get_news_search_provider()
        for q in self.cfg.sources.macro_queries:
            items = search.search(q, days=self.cfg.sources.google_news_days, limit=15)
            answered |= bool(items)
            total += self._ingest(items, category="macro", origin="google", now=now).new_items
        fh = get_finnhub_client()
        if fh is not None:
            general = fh.general_news()
            answered |= bool(general)
            total += self._ingest(general, category="markets", origin="finnhub", now=now).new_items
        if answered:
            record_source_ok("macro", now)
        return total

    def collect_symbol(self, symbol: str, now: datetime) -> IngestResult:
        items: list[NewsItem] = []
        items += get_news_search_provider().search(
            symbol, days=self.cfg.sources.google_news_days, limit=10
        )
        items += _yf_items(get_news_provider().get_headlines(symbol, limit=15) or [])
        fh = get_finnhub_client()
        if fh is not None:
            items += fh.company_news(symbol, days=self.cfg.sources.google_news_days)
        index = self.alias_index(now)
        sym = symbol.upper()
        if sym not in index:  # a /news brief for a name outside universe ∪ held (spec §7.5.4)
            extra = load_aliases([sym], overrides=self.cfg.tagging.aliases, now=now)
            index = {**index, **build_alias_index([sym], extra)}
        return self._ingest(items, category="ticker", origin="mixed", now=now, alias_index=index)

    def collect_ticker_batch(self, now: datetime, *, batch: int) -> int:
        syms = watch_symbols()
        if not syms:
            return 0
        total = 0
        answered = False
        for _ in range(min(batch, len(syms))):
            sym = syms[self._cursor % len(syms)]
            self._cursor += 1
            res = self.collect_symbol(sym, now)
            answered |= res.fetched > 0
            total += res.new_items
        if answered:
            record_source_ok("tickers", now)
        return total

    def ticker_batch_size(self, loop_minutes: float) -> int:
        n = len(watch_symbols())
        return max(1, math.ceil(n * loop_minutes / self.cfg.sources.ticker_round_robin_minutes))

    def refresh_econ_schedule(self, now: datetime) -> int:
        pb = load_playbook()
        n = 0
        week = get_econ_schedule_provider().this_week()
        with news_session() as s:
            for e in week:
                if e.country != "USD" or e.impact not in ("High", "Medium"):
                    continue
                key = _event_key(e.scheduled_at, e.title)
                row = s.get(EconEventRow, key)
                entry = pb.match(e.title)
                if row is None:
                    s.add(
                        EconEventRow(
                            event_key=key,
                            title=e.title,
                            playbook_key=entry.key if entry else None,
                            scheduled_at=naive_utc(e.scheduled_at),
                            impact=e.impact,
                            forecast=e.forecast,
                            previous=e.previous,
                            alerted=False,
                        )
                    )
                    n += 1
                else:
                    row.forecast, row.previous, row.impact = e.forecast, e.previous, e.impact
        if week:
            record_source_ok("econ_schedule", now)
        return n

    def refresh_econ_actuals(self, now: datetime) -> list[str]:
        pb = load_playbook()
        released: list[str] = []
        today = now.astimezone(ET).date()
        with news_session() as s:
            pending = list(
                s.scalars(
                    select(EconEventRow).where(
                        EconEventRow.actual.is_(None),
                        EconEventRow.scheduled_at <= naive_utc(now),
                        EconEventRow.scheduled_at
                        >= naive_utc(now - timedelta(days=self.cfg.actuals_lookback_days)),
                    )
                )
            )
            days = sorted(
                {r.scheduled_at.replace(tzinfo=UTC).astimezone(ET).date() for r in pending}
                | {today}
            )
            rows_by_day = {d: get_econ_actuals_provider().actuals(d) for d in days if pending}
            for r in pending:
                et_at = r.scheduled_at.replace(tzinfo=UTC).astimezone(ET)
                a = actual_row(r, f"{et_at:%H:%M}", rows_by_day.get(et_at.date(), []), pb)
                if a is None:
                    continue
                r.actual, r.consensus, r.actual_seen_at = a.actual, a.consensus, naive_utc(now)
                entry = pb.match(r.title)
                if entry is not None:
                    r.surprise_dir = surprise_dir(entry, a.actual, r.forecast or a.consensus)
                released.append(r.event_key)
        if any(rows_by_day.values()):
            record_source_ok("econ_actuals", now)
        return released

    def overdue_actuals(self, now: datetime) -> list[EconEventView]:
        """High-impact releases 30 minutes or more past their time with no actual, inside the
        look-back and not yet alerted (state key ``actual_missing:<event_key>``): the events the
        service warns about once each (Mastermind B1 ruling R-C6). Only a release that carries a
        number counts (``EconEventView.expects_actual``: FOMC minutes and speeches never print an
        actual; review I5). Writes nothing."""
        with news_session() as s:
            rows = list(
                s.scalars(
                    select(EconEventRow)
                    .where(
                        EconEventRow.impact == "High",
                        EconEventRow.actual.is_(None),
                        EconEventRow.scheduled_at <= naive_utc(now - timedelta(minutes=30)),
                        EconEventRow.scheduled_at
                        >= naive_utc(now - timedelta(days=self.cfg.actuals_lookback_days)),
                    )
                    .order_by(EconEventRow.scheduled_at)
                )
            )
            seen = state_values(s, "actual_missing:")
            views = [econ_view(r) for r in rows if f"actual_missing:{r.event_key}" not in seen]
            return [v for v in views if v.expects_actual]

    def has_pending_actual(self, now: datetime, max_late_minutes: int) -> bool:
        """True while a released event that carries a number still lacks its actual and is
        younger than *max_late_minutes* (``alerts.macro_max_late_minutes``, after which a late
        print is not alerted anyway). Pure: one local read, no network, no write."""
        with news_session() as s:
            rows = s.scalars(
                select(EconEventRow).where(
                    EconEventRow.actual.is_(None),
                    EconEventRow.scheduled_at <= naive_utc(now),
                    EconEventRow.scheduled_at
                    >= naive_utc(now - timedelta(minutes=max_late_minutes)),
                )
            )
            return any(econ_view(r).expects_actual for r in rows)

    def seconds_to_next_fast_window(self, now: datetime) -> float | None:
        """Seconds until the next pending release's fast window opens (0 if it already has),
        or None when nothing is pending ahead. The slow econ-actuals poll caps its sleep at this
        so it can never sleep straight past a release (2026-10-09: a 60-min sleep from 13:22 UTC
        skipped the 14:00 UoM print's whole fast window)."""
        before = timedelta(minutes=self.cfg.sources.econ_fast_window_before_min)
        with news_session() as s:
            nxt = s.scalar(
                select(func.min(EconEventRow.scheduled_at)).where(
                    EconEventRow.actual.is_(None),
                    EconEventRow.scheduled_at > naive_utc(now),
                )
            )
        if nxt is None:
            return None
        return max(0.0, (nxt.replace(tzinfo=UTC) - before - now).total_seconds())

    def in_fast_econ_window(self, now: datetime) -> bool:
        before = timedelta(minutes=self.cfg.sources.econ_fast_window_before_min)
        after = timedelta(minutes=self.cfg.sources.econ_fast_window_after_min)
        with news_session() as s:
            hit = s.scalar(
                select(EconEventRow.event_key).where(
                    EconEventRow.actual.is_(None),
                    EconEventRow.scheduled_at.between(
                        naive_utc(now - after), naive_utc(now + before)
                    ),
                )
            )
        return hit is not None

    def refresh_earnings_actuals(self, now: datetime) -> list[tuple[str, date]]:
        """The fast (5-min) release poll: Finnhub's calendar is the only source carrying EPS
        actuals, so it is the only one asked. Nasdaq (timing, consensus) and yfinance (dates)
        stay on the slow refresh_earnings cadence: polling Nasdaq every 5 minutes gained nothing
        and shares a host and breaker with the CPI/NFP actuals."""
        fh = get_finnhub_client()
        if fh is None:
            return []
        syms = set(watch_symbols())
        start = now.astimezone(ET).date() - timedelta(days=1)
        cal = fh.earnings_calendar(start, start + timedelta(days=2))
        released = upsert_earnings([e for e in cal if e.symbol in syms], now=now)
        if cal:
            record_source_ok("earnings_actuals", now)
        return released

    def refresh_earnings(self, now: datetime, *, days: int = 14) -> list[tuple[str, date]]:
        syms = set(watch_symbols())
        start = now.astimezone(ET).date() - timedelta(days=1)
        end = start + timedelta(days=days)
        nd = []
        d = start
        cal = get_earnings_calendar_provider()
        while d <= end:
            if d.weekday() < 5:
                nd += [e for e in cal.on(d) if e.symbol in syms]
            d += timedelta(days=1)
        fh_rows = []
        fh = get_finnhub_client()
        if fh is not None:
            fh_rows = [e for e in fh.earnings_calendar(start, end) if e.symbol in syms]
        yf_next: dict[str, date] = {}
        from src.analytics.fundamentals import get_fundamental_stats

        for sym in syms:
            try:
                nxt = get_fundamental_stats(sym).next_earnings
            except Exception:
                nxt = None
            if nxt and start <= nxt <= end:
                yf_next[sym] = nxt
        released = upsert_earnings(merge_earnings(nd, fh_rows, yf_next), now=now)
        if nd or fh_rows or yf_next:
            record_source_ok("earnings", now)
        return released
