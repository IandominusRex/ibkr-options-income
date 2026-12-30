"""A hung lookup reads as unmeasured, and the run logs each step (W-14 U-2). Nothing here touches the
network or Claude."""

from __future__ import annotations

import logging
import threading
from datetime import date

import pytest

from src.community import metrics
from src.data.protocols import ListedSecurity

TODAY = date(2026, 12, 11)


def test_with_timeout_returns_the_value_and_reraises_errors() -> None:
    assert metrics.with_timeout(lambda: 7, 1.0, what="x") == 7

    def boom() -> int:
        raise ValueError("bad")

    with pytest.raises(ValueError):
        metrics.with_timeout(boom, 1.0, what="x")


def test_lookups_share_one_thread_until_one_hangs() -> None:
    """2026-12-28: a new thread per lookup left yfinance's per-thread database open (about two files
    each), so the run passed macOS's 256 open files and 24 universe names read as unmeasured."""
    threads = {metrics.with_timeout(threading.get_ident, 1.0, what="x") for _ in range(20)}
    assert len(threads) == 1
    release = threading.Event()
    try:
        assert metrics.with_timeout(lambda: release.wait(5), 0.05, what="hung") is None
        after = {metrics.with_timeout(threading.get_ident, 1.0, what="x") for _ in range(20)}
        assert len(after) == 1 and after != threads  # the hung one is left behind, once
    finally:
        release.set()


def test_an_answer_that_comes_after_its_timeout_never_reaches_the_next_lookup() -> None:
    release = threading.Event()
    assert metrics.with_timeout(lambda: release.wait(5) and "late", 0.05, what="slow") is None
    release.set()
    assert metrics.with_timeout(lambda: "fresh", 1.0, what="next") == "fresh"


def test_a_hung_lookup_reads_unmeasured(caplog) -> None:
    release = threading.Event()
    try:
        with caplog.at_level(logging.WARNING, logger="src.community.metrics"):
            assert metrics.with_timeout(lambda: release.wait(5), 0.05, what="QWE prices") is None
        assert any("community: QWE prices timed out" in r.message for r in caplog.records)

        class Hung:
            def get_ohlcv(self, symbol, lookback_days=365):
                release.wait(5)

            def get_last_price(self, symbol):
                return None

            def get_info(self, symbol):
                return {}

            def get_calendar(self, symbol):
                return {}

            def expirations(self, symbol):
                release.wait(5)

            def puts(self, symbol, expiry):
                return []

        hung = Hung()
        facts = metrics.build_facts(
            ListedSecurity(symbol="QWE", name="QWE Corp"),
            providers=metrics.Providers(hung, hung, hung),
            risk={},
            leveraged_etfs=set(),
            nlv=None,
            today=TODAY,
            market_open=False,
            timeout_seconds=0.05,
        )
    finally:
        release.set()
    assert facts.price is None and "no price history" in facts.notes
    assert facts.has_options is None and "the option list could not be read" in facts.notes
