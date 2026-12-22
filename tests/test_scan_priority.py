"""R4 (week review 2026-12-22, Task 6): equal-priority names go in the configured order.

``market_data.scan_priority`` only breaks ties inside ``_fetch_priority``'s own ranking: a retry,
a name that cleared the floor and a bigger mover still come first, and the budget only ever
demotes the tail. An empty list is today's alphabetical order.
"""

from __future__ import annotations

import asyncio

import pytest

import src.orchestrator.scan as scanmod
from src.common.config import MarketDataCfg
from tests.test_scan_materiality import _db_setup, _state, _stub_common


def _order(symbols, priority, listed):
    rank = {s: i for i, s in enumerate(listed)}
    return sorted(symbols, key=scanmod.scan_order_key(priority, rank))


def test_ties_go_by_the_priority_list_then_alphabet():
    prio = {"NVDA": 2.0, "AAPL": 2.0, "ZZZ": 2.0}
    assert _order(["AAPL", "NVDA", "ZZZ"], prio, ["NVDA", "AAPL"]) == ["NVDA", "AAPL", "ZZZ"]
    # Two unlisted names keep alphabetical order after the listed ones.
    prio = {"NVDA": 2.0, "ZZZ": 2.0, "BBB": 2.0}
    assert _order(["ZZZ", "BBB", "NVDA"], prio, ["NVDA"]) == ["NVDA", "BBB", "ZZZ"]


def test_retry_and_floor_priorities_still_come_first():
    prio = {
        "RETRY": scanmod._RETRY_PRIORITY,
        "FLOOR": scanmod._FLOOR_PRIORITY,
        "NVDA": 2.0,
        "AAPL": 2.0,
    }
    got = _order(["AAPL", "NVDA", "FLOOR", "RETRY"], prio, ["NVDA", "AAPL"])
    assert got == ["RETRY", "FLOOR", "NVDA", "AAPL"]


def test_an_empty_list_keeps_todays_order():
    prio = {"B": 2.0, "A": 2.0, "C": 3.0, "D": scanmod._STALE_PRIORITY}
    symbols = ["D", "B", "E", "A", "C"]
    today = sorted(symbols, key=lambda s: (-prio.get(s, -1.0), s))
    assert _order(symbols, prio, []) == today


def test_the_list_is_upper_cased_and_a_bad_value_switches_it_off():
    assert MarketDataCfg(scan_priority=["nvda", " qqq "]).scan_priority == ["NVDA", "QQQ"]
    assert MarketDataCfg().scan_priority == []
    assert MarketDataCfg(scan_priority="NVDA").scan_priority == []  # not a list: off, no raise
    assert MarketDataCfg(scan_priority=[1, None]).scan_priority == []


def test_the_budget_only_demotes_never_promotes():
    """No name overtakes a name of higher priority, whatever the list says."""
    prio = {"A": 5.0, "B": 3.0, "C": 3.0, "D": 1.0, "E": 1.0, "F": 0.5}
    symbols = sorted(prio) + ["G"]
    got = _order(symbols, prio, ["G", "F", "E", "D", "C", "B", "A"])
    for i, hi in enumerate(got):
        for lo in got[i + 1 :]:
            assert prio.get(hi, -1.0) >= prio.get(lo, -1.0)


@pytest.mark.asyncio
async def test_the_budget_path_follows_the_list_for_equal_movers(tmp_path, monkeypatch):
    """End to end: four names moved the same distance; the budget fits two fetches; the two
    listed names are the two fetched and the others carry to the next cycle."""
    from unittest.mock import MagicMock

    from src.common.config import get_config

    _db_setup(tmp_path, monkeypatch)
    cfg = get_config()
    syms = ["AAA", "BBB", "CCC", "DDD"]
    monkeypatch.setattr(
        cfg,
        "universe",
        {"would_own": syms, "actively_wheeling": syms, "sectors": {s: "tech" for s in syms}},
    )
    monkeypatch.setattr(cfg.market_data, "chain_fetch_budget_seconds", 0.65)
    monkeypatch.setattr(cfg.market_data, "symbol_timeout_seconds", 0.5)
    monkeypatch.setattr(cfg.market_data, "scan_priority", ["DDD", "CCC"])
    _stub_common(scanmod, monkeypatch, positions=[])

    fetched: list[str] = []

    async def _slow(ib, symbol):
        await asyncio.sleep(0.3)
        fetched.append(symbol)
        return []

    monkeypatch.setattr(scanmod, "get_option_chain_quotes_async", _slow)
    monkeypatch.setattr(scanmod, "get_scan_state", lambda s: {x: _state(x, 100.0) for x in syms})
    monkeypatch.setattr(scanmod, "_fetch_last_price", lambda s: 99.0)  # all equal movers

    result = await asyncio.wait_for(
        scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True), timeout=30.0
    )
    assert fetched[:2] == ["DDD", "CCC"]
    assert set(result.unreached_symbols) == set(syms) - set(fetched)


@pytest.mark.asyncio
async def test_a_bigger_mover_still_beats_a_listed_name(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    from src.common.config import get_config

    _db_setup(tmp_path, monkeypatch)
    cfg = get_config()
    syms = ["AAA", "BBB", "CCC", "DDD"]
    monkeypatch.setattr(
        cfg,
        "universe",
        {"would_own": syms, "actively_wheeling": syms, "sectors": {s: "tech" for s in syms}},
    )
    monkeypatch.setattr(cfg.market_data, "chain_fetch_budget_seconds", 0.65)
    monkeypatch.setattr(cfg.market_data, "symbol_timeout_seconds", 0.5)
    monkeypatch.setattr(cfg.market_data, "scan_priority", ["AAA", "BBB"])
    _stub_common(scanmod, monkeypatch, positions=[])

    fetched: list[str] = []

    async def _slow(ib, symbol):
        await asyncio.sleep(0.3)
        fetched.append(symbol)
        return []

    monkeypatch.setattr(scanmod, "get_option_chain_quotes_async", _slow)
    monkeypatch.setattr(scanmod, "get_scan_state", lambda s: {x: _state(x, 100.0) for x in syms})
    moves = {"AAA": 99.0, "BBB": 99.0, "CCC": 90.0, "DDD": 80.0}
    monkeypatch.setattr(scanmod, "_fetch_last_price", lambda s: moves[s])

    await asyncio.wait_for(
        scanmod.run_scan(MagicMock(), bot=object(), chat_id="1", intraday=True), timeout=30.0
    )
    assert fetched[:2] == ["DDD", "CCC"]
