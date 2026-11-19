"""Everyone else's read-only window onto the research worker's benchmark closes (Run 2
foundations Task 12, R-C2): ``research.db`` opened ``mode=ro`` with plain SQL, the pattern of
``hedge_view`` and ``spreads_view``. Imports only ``src.common.config`` and the standard library.

``adjusted_closes`` is ``{symbol: {session date: adjusted close}}``; a missing or unreadable
file, or a symbol with no rows, gives an empty dict (the scoreboard reads that as unmeasured,
never as zero).
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date
from pathlib import Path

from src.common.config import get_config

log = logging.getLogger(__name__)


def _path() -> Path:
    """Filesystem path of data/research.db. Patched in tests."""
    url = get_config().research_db_url_abs()
    return Path(url[len("sqlite:///") :] if url.startswith("sqlite:///") else url)


def adjusted_closes(symbols: list[str], start: date, end: date) -> dict[str, dict[date, float]]:
    """Adjusted closes for *symbols* from *start* to *end* inclusive, ascending by date."""
    wanted = sorted({s.upper() for s in symbols})
    path = _path()
    if not wanted or not path.exists():
        return {}
    marks = ",".join("?" for _ in wanted)
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        log.warning("benchmark_view: cannot open %s", path, exc_info=True)
        return {}
    try:
        rows = con.execute(
            "SELECT symbol, obs_date, adj_close FROM benchmark_closes "
            f"WHERE symbol IN ({marks}) AND obs_date >= ? AND obs_date <= ? "
            "ORDER BY obs_date",
            (*wanted, start.isoformat(), end.isoformat()),
        ).fetchall()
    except sqlite3.Error:
        log.warning("benchmark_view: unreadable benchmark_closes", exc_info=True)
        return {}
    finally:
        con.close()
    out: dict[str, dict[date, float]] = {}
    for symbol, obs, adj in rows:
        if adj is None:
            continue
        out.setdefault(symbol, {})[date.fromisoformat(str(obs)[:10])] = float(adj)
    return out
