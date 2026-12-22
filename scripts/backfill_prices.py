"""Seed price_history with ~1y of daily OHLCV for all universe symbols.

Warms the store so the first `/scan` of the day reads settled bars from SQLite instead of
pulling a full 1y history per symbol from yfinance. Run once to bootstrap; safe to re-run —
existing (symbol, date) bars are skipped and only the missing tail is fetched.

A stock split leaves the stored closes on another basis from the provider's adjusted history, and
the incremental append never rewrites a stored bar. `--refetch SYMBOL` replaces that one symbol's
whole history with a fresh year (audit A7-F02); the daily append now does the same on its own when
a tail fetch disagrees with the stored closes by more than 2%.

Usage:
    source .venv/bin/activate
    python -m scripts.backfill_prices
    python -m scripts.backfill_prices --refetch CRWD
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.analytics.price_data import get_ohlcv, refetch_history
from src.common.config import get_config, get_regime_cfg
from src.common.logging import get_logger
from src.storage.db import init_db
from src.storage.price_history import latest_bar_date, load_bars

log = get_logger(__name__)


def _universe_symbols(cfg) -> list[str]:
    u = cfg.universe
    symbols = set(u.get("indexes", [])) | set(u.get("watchlist", [])) | set(u.get("would_own", []))
    # the reference symbols (SPY, ^VIX, ^VXN) are fetched too; they never join the universe
    symbols |= {str(s).upper() for s in cfg.market_data.reference_price_symbols}
    # every Leveraged Entry Signal governing index too (XBI for LABU, W-12), never in the universe
    symbols |= {str(s).upper() for s in get_regime_cfg().leveraged_entry.governing.values()}
    return sorted(symbols)


def run_backfill() -> None:
    cfg = get_config()
    init_db()
    symbols = _universe_symbols(cfg)
    log.info("Price backfill: %d symbols — %s", len(symbols), symbols)

    for symbol in symbols:
        try:
            df = get_ohlcv(symbol)  # self-healing: fetches the missing tail (1y if empty)
            log.info(
                "%s: %d bars stored (latest %s)",
                symbol,
                len(load_bars(symbol)),
                latest_bar_date(symbol),
            )
            if df.empty:
                log.warning("%s: no OHLCV bars available", symbol)
        except Exception as exc:  # noqa: BLE001
            log.error("%s: price backfill failed — %s", symbol, exc)

    log.info("Price backfill complete.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed or repair the price_history store.")
    parser.add_argument(
        "--refetch",
        metavar="SYMBOL",
        help="replace this one symbol's whole stored history with a fresh year (after a split)",
    )
    args = parser.parse_args(argv)
    if args.refetch:
        symbol = args.refetch.strip().upper()
        init_db()
        stored = refetch_history(symbol)
        if not stored:
            log.error("%s: re-fetch failed; the stored bars are unchanged", symbol)
            return 1
        log.info("%s: history replaced with %d re-fetched bars", symbol, stored)
        return 0
    run_backfill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
