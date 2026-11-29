"""The capture funnel: the stage at which an instrument's menu came up empty (Mastermind B2
Task 3, ruling R-A4). A count, never a rule: the menu itself is unchanged."""

from __future__ import annotations

import json
import logging
from datetime import UTC, timedelta
from types import SimpleNamespace

import pytest

from scripts import hedge_capture_report as report
from src.hedge import capture, menu
from src.hedge.menu import HedgeQuote
from src.storage.system_settings import get_setting, set_setting
from tests import test_hedge_capture as fakes

CFG, NOW, SPOT, TODAY = fakes.CFG, fakes.NOW, fakes.SPOT, fakes.TODAY
ib = fakes.ib  # the capture's own fakes: a mocked IB whose puts all quote two-sided

COUNTS = (
    "expiries_in_window",
    "wanted",
    "qualified",
    "with_ask",
    "two_sided",
    "with_delta",
    "delta_in_band",
    "items",
    "priced",
)


def _funnel(quotes: list[HedgeQuote], *, expiries: int = 1) -> capture.Funnel:
    items = menu.build_menu(quotes, SPOT, CFG, today=TODAY)
    return capture.funnel_of(len(quotes), len(quotes), quotes, items, CFG, expiries)


def _counts(f: capture.Funnel) -> tuple[int, ...]:
    return tuple(getattr(f, name) for name in COUNTS)


def _no_greeks(strike: float) -> HedgeQuote:
    contract = SimpleNamespace(
        conId=int(strike),
        strike=strike,
        right="P",
        lastTradeDateOrContractMonth=f"{TODAY + timedelta(days=90):%Y%m%d}",
    )
    ticker = SimpleNamespace(bid=0.9, ask=1.0, bidSize=5.0, askSize=5.0)  # no modelGreeks
    return capture.to_quote(contract, ticker)


def test_funnel_names_the_first_empty_stage() -> None:
    f = _funnel([_no_greeks(95), _no_greeks(90)])
    assert f.stage == "no_delta"
    assert _counts(f) == (1, 2, 2, 2, 2, 0, 0, 0, 0)

    f = _funnel([fakes._q(95, 90, -0.08), fakes._q(90, 90, -0.08)])
    assert f.stage == "delta_out_of_band"
    assert _counts(f) == (1, 2, 2, 2, 2, 2, 0, 0, 0)

    f = _funnel([fakes._q(95, 90, -0.20)])
    assert f.stage == "ok"
    assert _counts(f) == (1, 1, 1, 1, 1, 1, 1, 1, 1)

    assert capture.funnel_of(0, 0, [], [], CFG, 0).stage == "no_expiry"
    assert capture.funnel_of(0, 0, [], [], CFG, 2).stage == "nothing_wanted"
    assert capture.funnel_of(4, 0, [], [], CFG, 2).stage == "none_qualified"
    assert _funnel([fakes._q(95, 90, -0.20, ask=None)]).stage == "no_ask"
    assert _funnel([fakes._q(95, 90, -0.20, bid=None)]).stage == "none_two_sided"
    # a delta in the band on an expiry under the DTE floor builds no item
    assert _funnel([fakes._q(95, 30, -0.20)]).stage == "no_item"
    # the only put in the band has no bid: an item with no price (another leg is two-sided)
    f = _funnel([fakes._q(95, 90, -0.20, bid=None), fakes._q(94, 90, None)])
    assert (f.stage, f.items, f.priced) == ("none_priced", 1, 0)


async def test_capture_once_stores_and_logs_the_funnel(ib, db, monkeypatch, caplog) -> None:
    quoting = capture.req_fresh_mkt_data  # the fake the ``ib`` fixture installed

    def qqq_without_greeks(ib_, contract, *args):
        ticker = quoting(ib_, contract, *args)
        if contract.symbol == "QQQ" and getattr(contract, "strike", 0):
            del ticker.modelGreeks
        return ticker

    monkeypatch.setattr(capture, "req_fresh_mkt_data", qqq_without_greeks)
    caplog.set_level(logging.INFO, logger="src.hedge.capture")
    out = await capture.capture_once(ib, NOW, cfg=CFG)

    assert set(out.errors) == {"QQQ"} and out.errors["QQQ"].endswith("(stage: no_delta)")
    assert out.errors["QQQ"].startswith("the menu was empty")
    assert {name: f.stage for name, f in out.funnels.items()} == {"XND": "ok", "QQQ": "no_delta"}
    stored = json.loads(get_setting(capture.FUNNEL_KEY))
    assert set(stored) == {"XND", "QQQ"}
    for name, funnel in out.funnels.items():
        assert stored[name]["captured_at"] == NOW.astimezone(UTC).isoformat()
        assert stored[name]["stage"] == funnel.stage
        assert tuple(stored[name][k] for k in COUNTS) == _counts(funnel)
    assert out.funnels["QQQ"].two_sided > 0 and out.funnels["QQQ"].with_delta == 0
    assert out.funnels["XND"].expiries_in_window == 2  # of the four listed: 62 and 91 days
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    for name, funnel in out.funnels.items():
        assert sum(name in m and f"stage={funnel.stage}" in m for m in lines) == 1

    # an instrument that raises keeps its last funnel; the other's is replaced
    real = capture.capture_instrument

    async def xnd_raises(ib_, name, icfg, cfg, now):
        if name == "XND":
            raise RuntimeError("no spot")
        return await real(ib_, name, icfg, cfg, now)

    monkeypatch.setattr(capture, "capture_instrument", xnd_raises)
    later = NOW + timedelta(hours=4)
    again = await capture.capture_once(ib, later, cfg=CFG)
    assert set(again.funnels) == {"QQQ"}
    after = json.loads(get_setting(capture.FUNNEL_KEY))
    assert after["XND"] == stored["XND"]
    assert after["QQQ"]["captured_at"] == later.astimezone(UTC).isoformat()


def test_the_report_prints_the_funnel(db, monkeypatch, capsys) -> None:
    monkeypatch.setattr(report, "setup_logging", lambda: None)
    monkeypatch.setattr(report, "write_results", lambda *a, **k: pytest.fail("wrote a report"))
    assert report.main(["--funnel"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "XND: no funnel stored yet",
        "QQQ: no funnel stored yet",
    ]

    stored = {
        name: {
            **dict(zip(COUNTS, range(start, start + len(COUNTS)), strict=True)),
            "stage": stage,
            "captured_at": "2026-11-16T15:45:00+00:00",
        }
        for name, start, stage in (("XND", 11, "ok"), ("QQQ", 31, "no_delta"))
    }
    set_setting(capture.FUNNEL_KEY, json.dumps(stored))
    assert report.main(["--funnel"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == ["XND", "QQQ"]
    for line, name in zip(lines, ("XND", "QQQ"), strict=True):
        assert f"stage={stored[name]['stage']}" in line
        assert "captured_at=2026-11-16T15:45:00+00:00" in line
        for k in COUNTS:
            assert f"{k}={stored[name][k]} " in line
