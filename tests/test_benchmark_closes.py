"""Run 2 foundations Task 12: the nightly adjusted closes for the scoreboard's benchmarks."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import pytest

from src.common import benchmark_view
from src.research.ingest import benchmarks as bm
from src.research.ingest.jobs import build_scheduler, run_job
from src.research.store.models import BenchmarkCloseRow
from src.research.store.session import init_research_db, research_session

D1, D2, D3 = date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18)


@pytest.fixture()
def research(tmp_path, monkeypatch):
    path = tmp_path / "research.db"
    monkeypatch.setattr(
        "src.research.store.session._resolve_url", lambda: f"sqlite:///{path.as_posix()}"
    )
    monkeypatch.setattr("src.research.store.session._engine", None)
    monkeypatch.setattr(benchmark_view, "_path", lambda: path)
    init_research_db()
    return path


class _Provider:
    def __init__(self, data) -> None:
        self.data = data
        self.calls: list[tuple[list[str], str]] = []

    def adjusted_closes(self, symbols, period):
        self.calls.append((list(symbols), period))
        return {s: v for s, v in self.data.items() if s in symbols}


def _rows() -> list[tuple[str, date, float, float | None]]:
    with research_session() as s:
        return sorted(
            (r.symbol, r.obs_date, r.adj_close, r.close) for r in s.query(BenchmarkCloseRow).all()
        )


def test_the_job_upserts_adjusted_closes(research, monkeypatch) -> None:
    data = {
        "SPY": {D1: (100.0, 101.0), D2: (101.0, 102.0), D3: (102.0, 103.0)},
        "QQQ": {D1: (200.0, 201.0), D2: (201.0, None), D3: (202.0, 203.0)},
    }
    provider = _Provider(data)
    monkeypatch.setattr(bm, "get_bulk_price_provider", lambda: provider)
    assert bm.refresh_benchmarks(["SPY", "QQQ"]) == 6
    assert len(_rows()) == 6 and provider.calls == [(["SPY", "QQQ"], "2y")]
    data["SPY"][D3] = (110.0, 111.0)  # a restated close overwrites
    assert bm.refresh_benchmarks(["SPY", "QQQ"]) == 6
    rows = _rows()
    assert len(rows) == 6 and ("SPY", D3, 110.0, 111.0) in rows
    assert provider.calls[-1] == (["SPY", "QQQ"], "1mo")
    provider.data = {}  # an empty frame writes nothing and deletes nothing
    assert bm.refresh_benchmarks(["SPY", "QQQ"]) == 0
    assert len(_rows()) == 6


def test_the_job_never_raises_into_the_scheduler(research, monkeypatch) -> None:
    class Boom:
        def adjusted_closes(self, symbols, period):
            raise RuntimeError("provider down")

    monkeypatch.setattr(bm, "get_bulk_price_provider", lambda: Boom())
    assert bm.refresh_benchmarks(["SPY"]) == 0
    assert run_job("benchmarks", lambda: bm.refresh_benchmarks(["SPY"])) is True


def test_the_scheduler_carries_the_nightly_job(research) -> None:
    sched = build_scheduler()
    assert "benchmark_refresh" in {j.id for j in sched.get_jobs()}


def test_the_view_reads_read_only(research) -> None:
    with research_session() as s:
        s.add(BenchmarkCloseRow(symbol="SPY", obs_date=D1, adj_close=100.0, close=101.0))
        s.add(BenchmarkCloseRow(symbol="SPY", obs_date=D3, adj_close=102.0, close=103.0))
        s.add(BenchmarkCloseRow(symbol="JEPI", obs_date=D2, adj_close=55.0, close=None))
    got = benchmark_view.adjusted_closes(["spy", "JEPI", "NONE"], D1, D2)
    assert got == {"SPY": {D1: 100.0}, "JEPI": {D2: 55.0}}


def test_the_view_on_a_missing_file_is_empty(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(benchmark_view, "_path", lambda: tmp_path / "nope.db")
    assert benchmark_view.adjusted_closes(["SPY"], D1, D3) == {}


def test_the_view_imports_nothing_from_src_but_config() -> None:
    path = Path(benchmark_view.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    assert {m for m in mods if m.startswith("src")} <= {"src.common.config"}
    text = path.read_text(encoding="utf-8")
    assert "mode=ro" in text
    for writer in ("INSERT", "UPDATE ", "DELETE", "session_scope"):
        assert writer not in text


def test_yfinance_adjusted_closes_reads_both_columns(monkeypatch) -> None:
    import pandas as pd

    from src.data import yfinance_backend as yb

    idx = pd.to_datetime(["2026-11-16", "2026-11-17"])
    cols = pd.MultiIndex.from_product([["Adj Close", "Close"], ["SPY", "QQQ"]])
    frame = pd.DataFrame(
        [[100.0, 200.0, 101.0, 201.0], [float("nan"), 202.0, 102.0, 203.0]], index=idx, columns=cols
    )
    monkeypatch.setattr(yb, "_download_adjusted", lambda symbols, period: frame)
    got = yb.adjusted_closes(["SPY", "QQQ"], "1mo")
    assert got["SPY"] == {date(2026, 11, 16): (100.0, 101.0)}  # the NaN row is dropped
    assert got["QQQ"][date(2026, 11, 17)] == (202.0, 203.0)
    monkeypatch.setattr(yb, "_download_adjusted", lambda symbols, period: pd.DataFrame())
    assert yb.adjusted_closes(["SPY"], "1mo") == {}
