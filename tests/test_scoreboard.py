"""Run 2 foundations Task 13: the R6 scoreboard and the daily mandate state (R-C3 to R-C6)."""

from __future__ import annotations

import csv
import re
from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.config import ScoreboardCfg
from src.common.scoreboard_types import MandateState
from src.reporting import pnl
from src.reporting import scoreboard as sb
from src.storage import run_boundary as rb
from src.storage import stabilisation
from src.storage.models import (
    BrokerCashEventRow,
    BrokerExecutionRow,
    FxRateRow,
    MandateDayRow,
    PortfolioSnapshotRow,
)
from tests.conftest import _account_dict
from tests.fixtures.run1_executions import EVIDENCE
from tests.test_reporting_account_value import _journal

CFG = ScoreboardCfg()


@pytest.fixture()
def real_cutoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pnl, "NET_LIQ_USD_FROM", datetime(2026, 10, 9, 17, 0))
    monkeypatch.setattr(pnl, "NET_LIQ_USD_FROM_DAY", date(2026, 10, 9))


def test_sgd_era_rows_are_converted_and_unconverted_ones_are_gaps(db, real_cutoff) -> None:
    with db() as s:
        s.add(
            FxRateRow(rate_date=date(2026, 10, 7), currency="SGD", usd_rate=0.78125, source="flex")
        )
    _journal(db, date(2026, 10, 5), 1_034_824.0)  # SGD, no rate on or before it
    _journal(db, date(2026, 10, 7), 1_046_465.0)  # SGD, converted
    _journal(db, date(2026, 10, 9), 786_836.0)  # USD
    points, gaps = sb.usd_series(date(2026, 10, 1), date(2026, 10, 9))
    assert [(p.day, round(p.nlv_usd), p.source) for p in points] == [
        (date(2026, 10, 7), 817_551, "journal"),
        (date(2026, 10, 9), 786_836, "journal"),
    ]
    assert len(gaps) == 1 and "2026-10-05" in gaps[0]


def test_a_snapshot_wins_the_day_and_a_deposit_is_a_flow(db, real_cutoff) -> None:
    _journal(db, date(2026, 11, 20), 100_000.0)
    with db() as s:
        for hour, value in ((15, 101_000.0), (20, 102_000.0)):
            s.add(
                PortfolioSnapshotRow(
                    captured_at=datetime(2026, 11, 20, hour, 0),
                    source="monitor",
                    account=_account_dict(value, 1.0),
                    positions=[],
                )
            )
        s.add(
            BrokerCashEventRow(
                dedupe_key="dep1",
                event_type="deposit",
                event_date=date(2026, 11, 20),
                currency="USD",
                amount=5_000.0,
                source="flex",
            )
        )
    (point,), gaps = sb.usd_series(date(2026, 11, 20), date(2026, 11, 20))
    assert (point.nlv_usd, point.flow_usd, point.source) == (102_000.0, 5_000.0, "snapshot")
    assert gaps == []


def test_twr_removes_a_deposit() -> None:
    points = [
        sb.UsdPoint(date(2026, 11, 19), 100.0, 0.0, "journal"),
        sb.UsdPoint(date(2026, 11, 20), 110.0, 10.0, "journal"),
    ]
    assert sb.twr(points) == [(date(2026, 11, 20), 0.0)]


def _month_days(year: int, month: int, n: int) -> list[date]:
    return [date(year, month, d) for d in range(1, n + 1)]


def test_the_benchmark_rebalances_monthly() -> None:
    m1, m2 = _month_days(2026, 11, 3), _month_days(2026, 12, 3)
    days = m1 + m2
    spy = {m1[0]: 100.0, m1[1]: 105.0, m1[2]: 110.0}
    qqq = {d: 100.0 for d in m1}
    # month 2: both flat -> the index after month 2 equals the index after month 1
    for d in m2:
        spy[d] = 110.0
        qqq[d] = 100.0
    rets = dict(sb.benchmark_returns({"SPY": spy, "QQQ": qqq}, days))
    after_1 = (1 + rets[m1[1]]) * (1 + rets[m1[2]])
    after_2 = after_1
    for d in m2:
        after_2 *= 1 + rets.get(d, 0.0)
    assert after_1 == pytest.approx(1.05) and after_2 == pytest.approx(after_1)
    # and the weights are 50/50 again at the month's first session: SPY +10% earns exactly +5%
    spy2 = {**spy, m2[1]: 121.0, m2[2]: 121.0}
    rets2 = dict(sb.benchmark_returns({"SPY": spy2, "QQQ": qqq}, days))
    assert rets2[m2[1]] == pytest.approx(0.05)


def test_beta_and_drawdown_known_values() -> None:
    bench = [0.01, -0.02, 0.015, -0.005, 0.02]
    assert sb.ols_beta([2 * b for b in bench], bench) == pytest.approx(2.0)
    assert sb.ols_beta([0.01], [0.01]) is None
    assert sb.ols_beta([0.1, 0.2], [0.0, 0.0]) is None
    assert sb.drawdown([0.10, -0.10]) == pytest.approx(10.0)
    assert sb.drawdown([-0.10]) == pytest.approx(10.0)
    assert sb.drawdown([]) == 0.0


def _wiggle(n: int) -> list[float]:
    return [0.004 if i % 2 == 0 else -0.003 for i in range(n)]


def test_mandate_state_legs() -> None:
    bench = _wiggle(25)
    acct = [1.2 * b for b in bench]
    got = sb.mandate_state(acct, bench, CFG)
    assert (got.state, got.leg, got.beta_window) == ("breach", "beta", 20)
    assert got.beta == pytest.approx(1.2)

    short = sb.mandate_state([1.2 * b for b in _wiggle(15)], _wiggle(15), CFG)
    assert (short.state, short.beta, short.beta_window) == ("in", None, None)

    # the drawdown leg: 5.0 > 1.1 x 3.0 + 1.0 breaches, 4.2 does not
    breach = sb.mandate_state([-0.05], [-0.03], CFG)
    assert (breach.state, breach.leg) == ("breach", "drawdown")
    assert (breach.dd_account, breach.dd_benchmark) == (pytest.approx(5.0), pytest.approx(3.0))
    assert sb.mandate_state([-0.042], [-0.03], CFG).state == "in"

    assert sb.mandate_state([], [], CFG) == MandateState("unmeasured", None, None, None, None, None)


def test_the_long_beta_window_wins_once_it_exists() -> None:
    bench = _wiggle(60)
    got = sb.mandate_state([0.5 * b for b in bench], bench, CFG)
    assert (got.state, got.beta_window) == ("in", 60)


def test_legs_excess_names_the_market_leg_from_the_trailing_window() -> None:
    up = [0.005] * 20 + [0.001] * 3  # +10% trailing, then three sessions
    down = [-0.005] * 20 + [0.001] * 3
    acct_up = up[:20] + [0.003, 0.003, 0.003]
    got = sb.legs_excess(acct_up, up)
    assert got["up"] == pytest.approx(3 * (0.003 - 0.001) * 100) and got["calm"] == 0.0
    got = sb.legs_excess(down[:20] + [0.0] * 3, down)
    assert got["down"] == pytest.approx(-3 * 0.001 * 100)
    assert sb.legs_excess([0.0] * 10, [0.0] * 10) == {"up": 0.0, "calm": 0.0, "down": 0.0}


def test_put_write_flat_market_earns_the_premium() -> None:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(70)]
    flat = {d: 100.0 for d in days}
    vol = {d: 20.0 for d in days}
    index = sb.put_write(vol, vol, flat, flat, days[0], days[-1], profit_take=0.5)
    assert index[0][1] == pytest.approx(1.0)
    gain = index[-1][1] - 1.0
    assert 0.0 < gain < 0.04


def test_put_write_loses_when_the_market_falls() -> None:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(40)]
    px = {d: 100.0 - i for i, d in enumerate(days)}
    vol = {d: 20.0 for d in days}
    index = sb.put_write(vol, vol, px, px, days[0], days[-1], profit_take=0.5)
    assert index[-1][1] < 1.0


def _evidence_closes() -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {"SPY": {}, "QQQ": {}}
    with (EVIDENCE / "benchmark_closes.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            d = date.fromisoformat(r["obs_date"])
            out["SPY"][d], out["QQQ"][d] = float(r["SPY"]), float(r["QQQ"])
    return out


def test_the_run_1_line_reproduces_the_record(db, monkeypatch) -> None:
    rb.mark_boundary(1, datetime(2026, 6, 22, 20, 0, tzinfo=UTC), 787_576.0)
    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)
    closes = _evidence_closes()
    monkeypatch.setattr(
        sb,
        "_closes",
        lambda symbols, start, end: {
            s: {d: v for d, v in closes[s].items() if start <= d <= end} for s in symbols
        },
    )
    acct, bench = sb.run1_figures()  # type: ignore[misc]
    assert acct == pytest.approx(-25.23, abs=0.1) and bench == pytest.approx(-6.5, abs=0.2)
    line = sb._run1_line()
    assert line is not None and line.startswith("Run 1 (Jun 22 – Nov 18, 2026), pre-envelope")
    shown = [
        float(x.replace("\u2212", "-").rstrip("%")) for x in re.findall(r"[\u2212-]?\d+\.\d%", line)
    ]
    assert shown[0] == pytest.approx(-25.2, abs=0.1) and shown[1] == pytest.approx(-6.5, abs=0.2)
    assert line.endswith("see docs/runs/run-1")


def test_the_run_1_line_is_none_until_both_boundaries_exist(db) -> None:
    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)
    assert sb._run1_line() is None


def test_manual_pnl_never_reaches_the_system_figure() -> None:
    by_book = {"wheel": 1_000.0, "manual": -5_000.0, "spreads": 200.0, "les": 0.0, "hedge": -50.0}
    assert by_book["manual"] == -5_000.0
    assert sb.system_total(by_book) == 1_150.0


def _stock(s, n: int, when: datetime, qty: float, price: float, book: str = "manual") -> None:
    s.add(
        BrokerExecutionRow(
            dedupe_key=f"sb-{n}",
            source_kind="exec",
            source="live",
            trade_time=when,
            trade_date=when.date(),
            contract_ident="STK:XYZ:USD",
            underlying="XYZ",
            sec_type="STK",
            currency="USD",
            quantity=qty,
            price=price,
            proceeds=-qty * price,
            commission=-1.0,
            codes="O",
            book=book,
        )
    )


def test_pnl_by_book_splits_stock_and_options(db) -> None:
    t = datetime(2026, 11, 20, 15, 0)
    with db() as s:
        _stock(s, 1, t, 100, 10.0)  # a manual lot: -1,000 - 1 cash, marked at 12 -> +199
        s.add(
            BrokerExecutionRow(
                dedupe_key="sb-opt",
                source_kind="exec",
                source="live",
                trade_time=t,
                trade_date=t.date(),
                contract_ident="OPT:XYZ",
                underlying="XYZ",
                sec_type="OPT",
                right="P",
                strike=9.0,
                expiry=date(2026, 11, 27),
                currency="USD",
                quantity=-1,
                price=0.5,
                proceeds=50.0,
                commission=-1.0,
                book="system",
            )
        )
        s.add(
            PortfolioSnapshotRow(
                captured_at=t + timedelta(hours=1),
                source="monitor",
                account=_account_dict(100_000.0, 1.0),
                positions=[
                    {
                        "symbol": "XYZ",
                        "sec_type": "STK",
                        "position": 100.0,
                        "avg_cost": 10.0,
                        "market_price": 12.0,
                    },
                    {
                        "symbol": "XYZ",
                        "sec_type": "OPT",
                        "position": -1.0,
                        "avg_cost": 50.0,
                        "market_price": 0.2,
                        "market_value": -20.0,
                        "right": "P",
                        "strike": 9.0,
                        "expiry": "2026-11-27",
                        "underlying": "XYZ",
                    },
                ],
            )
        )
    gaps: list[str] = []
    got = sb.pnl_by_book(datetime(2026, 11, 20, 14, 0), datetime(2026, 11, 21, 0, 0), gaps=gaps)
    assert got["manual"] == pytest.approx(199.0)
    assert got["wheel"] == pytest.approx(49.0 - 20.0)  # the premium less the open put's value
    assert got["spreads"] == 0.0 and got["hedge"] == 0.0 and gaps == []


def test_eod_stores_the_mandate_state_once_a_day(db, monkeypatch) -> None:
    from src.orchestrator import eod_report

    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)
    today = date(2026, 11, 20)
    eod_report._store_mandate_state(today)
    eod_report._store_mandate_state(today)
    with db() as s:
        rows = s.query(MandateDayRow).all()
    assert [(r.day, r.state) for r in rows] == [(today, "unmeasured")]
    assert stabilisation.mandate_days(date(2026, 11, 1)) == [(today, "unmeasured")]
    # a changed state replaces the day's row
    stabilisation.save_mandate_day(today, MandateState("breach", "beta", 1.3, 20, 1.0, 1.0))
    assert stabilisation.mandate_days(today) == [(today, "breach")]
    with db() as s:
        assert s.query(MandateDayRow).count() == 1


def test_eod_stores_nothing_without_a_boundary_or_on_a_failure(db, monkeypatch) -> None:
    from src.orchestrator import eod_report

    eod_report._store_mandate_state(date(2026, 11, 20))
    assert stabilisation.mandate_days(date(2026, 1, 1)) == []

    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 588_867.0)

    def boom(_today):
        raise RuntimeError("x")

    monkeypatch.setattr("src.reporting.scoreboard.build_scoreboard", boom)
    eod_report._store_mandate_state(date(2026, 11, 20))
    assert stabilisation.mandate_days(date(2026, 1, 1)) == []


def test_build_scoreboard_with_no_boundary_is_unmeasured(db) -> None:
    got = sb.build_scoreboard(date(2026, 11, 20))
    assert got.run is None and got.mandate.state == "unmeasured"
    assert got.gaps == ["no run boundary marked"]


def test_build_scoreboard_over_a_short_run(db, monkeypatch, real_cutoff) -> None:
    rb.mark_boundary(2, datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC), 100_000.0)
    days = [date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)]
    for d, v in zip(days[1:], (101_000.0, 100_500.0), strict=True):
        _journal(db, d, v)
    closes = {
        "SPY": dict(zip(days, (700.0, 707.0, 703.0), strict=True)),
        "QQQ": dict(zip(days, (600.0, 606.0, 603.0), strict=True)),
    }
    monkeypatch.setattr(
        sb, "_closes", lambda symbols, start, end: {s: closes[s] for s in symbols if s in closes}
    )
    got = sb.build_scoreboard(days[-1])
    assert got.run == 2 and got.nlv_usd == 100_500.0
    assert got.return_pct == pytest.approx(0.5)
    assert got.bench_return_pct is not None and got.excess_pct is not None
    assert got.mandate.state == "in" and got.mandate.beta is None
    assert got.funds == {"JEPI": None, "JEPQ": None, "XYLD": None, "QYLD": None}
    assert got.run1_line is None
