"""Nightly adjusted closes for the scoreboard's benchmarks (Run 2 foundations Task 12, R-C2).

``refresh_benchmarks`` fetches dividend- and split-adjusted daily closes (plus the unadjusted
close) for ``research.benchmarks`` through the active bulk-price provider and upserts them into
``benchmark_closes`` keyed on ``(symbol, obs_date)``: a re-run overwrites, never duplicates. A
symbol with no stored rows is fetched over ``"2y"``, one that has history over ``"1mo"``. An
empty or failed fetch writes nothing and deletes nothing (a provider outage must not erase the
series); the scoreboard then shows that benchmark as unmeasured, never as zero.

Not a universe edit: nothing here reads or writes ``universe.yaml``.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select

from src.common.config import get_config
from src.data.factory import get_bulk_price_provider
from src.research.store.models import BenchmarkCloseRow
from src.research.store.session import research_session

log = logging.getLogger(__name__)

FIRST_PERIOD = "2y"
TOP_UP_PERIOD = "1mo"


def refresh_benchmarks(symbols: list[str] | None = None) -> int:
    """Upsert adjusted closes for the benchmarks. Returns rows written (0 leaves history intact)."""
    cfg = get_config()
    names = [s.upper() for s in (symbols if symbols is not None else cfg.research.benchmarks)]
    if not names:
        return 0
    provider = get_bulk_price_provider()
    source = cfg.data.bulk_price_provider
    with research_session() as session:
        known = set(session.scalars(select(BenchmarkCloseRow.symbol).distinct()))
    fresh = [s for s in names if s not in known]
    held = [s for s in names if s in known]
    written = 0
    for batch, period in ((fresh, FIRST_PERIOD), (held, TOP_UP_PERIOD)):
        if not batch:
            continue
        try:
            fetched = provider.adjusted_closes(batch, period)
        except Exception:
            log.warning("benchmark refresh: provider failed for %s", batch, exc_info=True)
            continue
        written += _upsert(fetched, source)
    return written


def _upsert(fetched: dict[str, dict[date, tuple[float, float | None]]], source: str) -> int:
    written = 0
    with research_session() as session:
        for symbol, rows in fetched.items():
            if not rows:
                continue
            existing = {
                r.obs_date: r
                for r in session.scalars(
                    select(BenchmarkCloseRow).where(BenchmarkCloseRow.symbol == symbol)
                )
            }
            for day, (adj, raw) in rows.items():
                target = existing.get(day)
                if target is None:
                    session.add(
                        BenchmarkCloseRow(
                            symbol=symbol,
                            obs_date=day,
                            adj_close=adj,
                            close=raw,
                            source=source,
                        )
                    )
                else:
                    target.adj_close = adj
                    target.close = raw
                    target.source = source
                written += 1
    return written
