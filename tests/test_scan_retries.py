"""A failed chain fetch does not count as a scan (2026-12-25).

On 2026-12-24 fourteen of fifteen fetches failed and every one was stamped as scanned, so none
was tried again for 45-120 minutes. A failed fetch now stays unstamped and is queued for the next
cycle, at most ``market_data.max_fetch_retries_per_day`` times a name a day.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.common.schemas import FundamentalStats, IVStats, MarketConditions, TechnicalStats
from src.orchestrator.scan_retries import take_retries, unfetched_summary
from src.storage.scan_state import get_scan_state
from src.storage.system_settings import set_setting
from tests.test_scan_timeout import _make_account

DAY = date(2026, 12, 28)


def test_a_name_is_retried_three_times_a_day_then_left_to_the_gate() -> None:
    for _ in range(3):
        assert take_retries(["NVDA"], limit=3, today=DAY) == {"NVDA"}
    assert take_retries(["NVDA"], limit=3, today=DAY) == set()
    assert take_retries(["NVDA", "AAPL"], limit=3, today=DAY) == {"AAPL"}
    assert take_retries(["NVDA"], limit=3, today=DAY + timedelta(days=1)) == {"NVDA"}


def test_a_damaged_record_starts_over() -> None:
    set_setting("scan_fetch_retries", "{not json")
    assert take_retries(["NVDA"], limit=3, today=DAY) == {"NVDA"}


def test_a_limit_of_zero_never_retries() -> None:
    assert take_retries(["NVDA"], limit=0, today=DAY) == set()


async def _scan(
    monkeypatch: pytest.MonkeyPatch, failing: set[str], *, intraday: bool = True
) -> Any:
    """One full sweep of AAPL and MSFT (the loop's, or with *intraday* off a manual ``/scan``);
    the names in *failing* raise."""
    import src.orchestrator.scan as scanmod
    from src.common.config import get_config

    names = ["AAPL", "MSFT"]
    monkeypatch.setattr(
        get_config(),
        "universe",
        {"would_own": names, "actively_wheeling": names, "sectors": dict.fromkeys(names, "tech")},
    )

    async def _fetch(ib: Any, symbol: str) -> list:
        if symbol in failing:
            raise RuntimeError("no chain")
        return []

    class _Quiet:
        def __init__(self, **kwargs: Any) -> None: ...

        def score(self, symbol: str) -> None:
            return None

    mock_ib = MagicMock()
    mock_ib.managedAccounts.return_value = ["DU123456"]
    for name, value in {
        "get_account_snapshot_async": AsyncMock(return_value=_make_account()),
        "get_positions": lambda ib: [],
        "get_market_conditions": lambda: MarketConditions(vix=15.0),
        "get_option_chain_quotes_async": _fetch,
        "get_iv_stats": lambda symbol, quotes=None: IVStats(symbol=symbol),
        "get_technical_stats": lambda symbol, **_: TechnicalStats(symbol=symbol, price=100.0),
        "get_fundamental_stats": lambda symbol: FundamentalStats(symbol=symbol),
        "SentimentScorer": _Quiet,
        "generate_buy_candidates": lambda *a, **k: [],
        "send_candidates": AsyncMock(),
        "send_buy_list": AsyncMock(),
    }.items():
        monkeypatch.setattr(scanmod, name, value)
    return await scanmod.run_scan(
        mock_ib, bot=object(), chat_id="123", intraday=intraday, force_full_sweep=intraday
    )


def _scanned_at(symbol: str) -> Any:
    state = get_scan_state([symbol]).get(symbol)
    return None if state is None else state.last_scanned_at


async def test_a_failed_fetch_is_queued_and_not_stamped(monkeypatch: pytest.MonkeyPatch) -> None:
    result = await _scan(monkeypatch, {"MSFT"})
    assert result.retry_symbols == ["MSFT"]
    assert _scanned_at("MSFT") is None
    assert _scanned_at("AAPL") is not None  # an empty chain is an answer: stamped as before


async def test_past_the_limit_a_failed_fetch_is_stamped(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.common.config import get_config

    monkeypatch.setattr(get_config().market_data, "max_fetch_retries_per_day", 1)
    assert (await _scan(monkeypatch, {"MSFT"})).retry_symbols == ["MSFT"]
    assert (await _scan(monkeypatch, {"MSFT"})).retry_symbols == []
    assert _scanned_at("MSFT") is not None


async def test_a_manual_scan_spends_none_of_the_days_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``/scan`` queues nothing, so running it during an outage must not use up the loop's."""
    from src.common.config import get_config

    monkeypatch.setattr(get_config().market_data, "max_fetch_retries_per_day", 1)
    for _ in range(2):
        await _scan(monkeypatch, {"MSFT"}, intraday=False)
    assert _scanned_at("MSFT") is None
    assert (await _scan(monkeypatch, {"MSFT"})).retry_symbols == ["MSFT"]


@pytest.mark.parametrize(
    "fetched, failed, said",
    [
        (1, 14, "14 of 15 option chains were not fetched"),
        (5, 5, "5 of 10 option chains were not fetched"),
        (0, 1, None),  # one name failing is retried; it is no outage
        (7, 3, None),
        (0, 0, None),  # every chain skipped: nothing was asked
    ],
)
def test_what_a_cycle_says_it_did_not_fetch(fetched: int, failed: int, said: str | None) -> None:
    assert unfetched_summary(fetched, failed) == said
