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
