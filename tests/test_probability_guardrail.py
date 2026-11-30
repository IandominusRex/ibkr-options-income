"""Mastermind B2 Task 15: the probability guardrail's resolution and report (spec §11.4; plan
ruling R-D5). Never a criterion: nothing on the trading path names it."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from scripts import probability_report
from src.common import brief_view
from src.common.brief_view import QuestionView
from src.mastermind import brief, questions, store
from src.storage.models import PriceHistoryRow

ROOT = Path(__file__).resolve().parents[1]
ASKED = datetime(2026, 12, 1, 22, 30)  # naive UTC: Tuesday 17:30 ET
DUE = date(2026, 12, 8)


@pytest.fixture
def mm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(brief_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _add(row: object) -> int:
    with store.mastermind_session() as s:
        s.add(row)
        s.flush()
        return int(row.id)  # type: ignore[attr-defined]


def _question(
    symbol: str = "NVDA",
    level: float = 95.0,
    *,
    resolve_on: date = DUE,
    claude_p: float | None = 0.6,
    outcome: int | None = None,
    brief_id: int | None = None,
) -> int:
    brief_id = brief_id or _add(
        store.MmBriefRow(run_id=1, kind="brief", day=date(2026, 12, 2), created_at=ASKED)
    )
    return _add(
        store.MmProbabilityRow(
            brief_id=brief_id,
            key="PQ1",
            symbol=symbol,
            level=level,
            resolve_on=resolve_on,
            market_p=0.65,
            claude_p=claude_p,
            outcome=outcome,
        )
    )


def _rows() -> dict[str, store.MmProbabilityRow]:
    with store.mastermind_session() as s:
        rows = {r.symbol: r for r in s.query(store.MmProbabilityRow)}
        s.expunge_all()
        return rows


def _bar(db, symbol: str, day: date, close: float) -> None:  # noqa: ANN001
    with db() as s:
        s.add(
            PriceHistoryRow(
                symbol=symbol, obs_date=day, open=close, high=close, low=close, close=close
            )
        )


def test_resolution_uses_the_settled_close_at_the_date(db, mm) -> None:  # noqa: ANN001
    _question("NVDA", 95.0)
    _question("AMD", 95.0)
    _question("QQQ", 95.0)
    _bar(db, "NVDA", DUE, 95.0)  # at the level counts: "closes at or above"
    _bar(db, "NVDA", date(2026, 12, 9), 80.0)  # a later close is not the question's
    _bar(db, "AMD", date(2026, 12, 7), 120.0)
    _bar(db, "AMD", DUE, 94.99)
    _bar(db, "QQQ", DUE, 96.0)
    assert questions.resolve(date(2026, 12, 15)) == 3
    rows = _rows()
    assert (rows["NVDA"].outcome, rows["AMD"].outcome, rows["QQQ"].outcome) == (1, 0, 1)
    assert all(r.resolved_at is not None for r in rows.values())
    assert questions.resolve(date(2026, 12, 15)) == 0  # a resolved question is never touched


def test_an_unsettled_question_waits(db, mm) -> None:  # noqa: ANN001
    _question("NVDA")
    _question("AMD", resolve_on=date(2026, 12, 20))
    _bar(db, "NVDA", date(2026, 12, 7), 100.0)  # only an earlier close: not that date's
    _bar(db, "AMD", date(2026, 12, 20), 100.0)  # its date has not come
    assert questions.resolve(DUE) == 0
    assert {r.outcome for r in _rows().values()} == {None}
    _bar(db, "NVDA", DUE, 100.0)
    assert questions.resolve(DUE) == 1
    assert _rows()["AMD"].outcome is None


def test_an_unanswered_question_is_resolved_too(db, mm) -> None:  # noqa: ANN001
    _question("NVDA", claude_p=None)
    _bar(db, "NVDA", DUE, 100.0)
    assert questions.resolve(DUE) == 1


def _view(claude_p: float | None, market_p: float, outcome: int | None, i: int = 1) -> QuestionView:
    return QuestionView(i, f"PQ{i}", "NVDA", 95.0, DUE, market_p, claude_p, outcome, None)


def test_brier_and_skill_against_the_market() -> None:
    rows = [
        _view(0.9, 0.5, 1),
        _view(0.8, 0.5, 1),
        _view(0.1, 0.5, 0),
        _view(0.7, 0.5, 0),
        _view(None, 0.5, 1),  # not answered: not scored
        _view(0.4, 0.5, None),  # not resolved: not scored
    ]
    got = questions.report(rows)
    assert got["n"] == 4
    assert got["brier_claude"] == pytest.approx((0.01 + 0.04 + 0.01 + 0.49) / 4)
    assert got["brier_market"] == pytest.approx(0.25)
    assert got["skill"] == pytest.approx(1 - ((0.55 / 4) / 0.25))
    # buckets by Claude's probability: [0,0.2) one miss, [0.6,0.8) one miss, [0.8,1] two hits
    assert [(b["range"], b["n"]) for b in got["buckets"]] == [
        ("0.0-0.2", 1),
        ("0.2-0.4", 0),
        ("0.4-0.6", 0),
        ("0.6-0.8", 1),
        ("0.8-1.0", 2),
    ]
    top = got["buckets"][4]
    assert top["mean_p"] == pytest.approx(0.85) and top["hit_rate"] == pytest.approx(1.0)
    assert got["buckets"][1] == {"range": "0.2-0.4", "n": 0, "mean_p": None, "hit_rate": None}
    # Murphy's resolution: sum n_k (o_k - base)^2 / n, base 0.5
    assert got["resolution"] == pytest.approx((1 * 0.25 + 1 * 0.25 + 2 * 0.25) / 4)


@pytest.mark.parametrize(
    ("p", "bucket"), [(0.0, 0), (0.2, 1), (0.4, 2), (0.6, 3), (0.8, 4), (1.0, 4)]
)
def test_a_bucket_holds_its_lower_edge(p: float, bucket: int) -> None:
    got = questions.report([_view(p, 0.5, 1)])
    assert [b["n"] for b in got["buckets"]].index(1) == bucket


def test_a_copy_of_the_market_scores_zero_skill() -> None:
    rows = [_view(0.7, 0.7, 1), _view(0.3, 0.3, 0), _view(0.6, 0.6, 0)]
    assert questions.report(rows)["skill"] == pytest.approx(0.0)


def test_a_perfect_market_gives_no_skill_figure() -> None:
    assert questions.report([_view(0.9, 1.0, 1)])["skill"] is None


def test_an_empty_record_reports_nothing() -> None:
    got = questions.report([])
    assert got["n"] == 0
    assert got["brier_claude"] is got["brier_market"] is got["skill"] is got["resolution"] is None
    assert [b["n"] for b in got["buckets"]] == [0] * 5


def test_the_brief_resolves_what_is_due_first(db, mm, monkeypatch) -> None:  # noqa: ANN001
    """Before the budget check: a day whose brief budget is spent still resolves."""
    _question("NVDA")
    _bar(db, "NVDA", DUE, 100.0)
    _add(store.MmRunRow(kind="brief", day=date(2026, 12, 9), status="ok"))  # budget spent
    run_id = brief.run_brief(datetime(2026, 12, 8, 22, 30, tzinfo=UTC))
    assert _rows()["NVDA"].outcome == 1
    with store.mastermind_session() as s:
        run = s.get(store.MmRunRow, run_id)
        assert run is not None and (run.status, run.cause) == ("missing", "budget")


def test_a_resolution_failure_never_stops_a_brief(db, mm, monkeypatch) -> None:  # noqa: ANN001
    def boom(today: date, **kw: object) -> int:
        raise RuntimeError("no database")

    monkeypatch.setattr(questions, "resolve", boom)
    _add(store.MmRunRow(kind="brief", day=date(2026, 12, 9), status="ok"))
    run_id = brief.run_brief(datetime(2026, 12, 8, 22, 30, tzinfo=UTC))
    with store.mastermind_session() as s:
        run = s.get(store.MmRunRow, run_id)
        assert run is not None and run.cause == "budget"  # it went on to the budget check


def test_the_report_script_reads_and_writes_nothing(mm, monkeypatch, capsys) -> None:  # noqa: ANN001
    _question("NVDA", resolve_on=date(2026, 11, 2), claude_p=0.9, outcome=1)
    _question("AMD", claude_p=0.8, outcome=1)
    _question("QQQ", claude_p=0.2, outcome=None)
    monkeypatch.setattr(probability_report, "today_et", lambda: date(2026, 12, 20))
    before = mm.read_bytes()
    assert probability_report.main(["--since", "2026-12-01"]) == 0
    out = capsys.readouterr().out
    assert "scored 1" in out and "waiting for a close 1" in out
    assert "never a criterion" in out
    assert probability_report.main([]) == 0
    assert "scored 2" in capsys.readouterr().out
    assert mm.read_bytes() == before


def test_nothing_on_the_trading_path_names_the_guardrail() -> None:
    for pkg in ("engine", "execution", "strategies", "notify"):
        for path in (ROOT / "src" / pkg).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in ("mm_probabilities", "probability_report"):
                assert needle not in text, f"{path} names {needle}"
