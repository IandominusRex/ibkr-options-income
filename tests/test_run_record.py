"""Mastermind B1 Task 2: the Run 1 line from the run's own record."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.reporting.run_record import RUN1_RECORD, front_matter, run1_line
from src.storage import run_boundary as rb

RUN1_AT = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)
RUN2_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def test_the_committed_record_has_the_figures_the_line_reads() -> None:
    fm = front_matter(RUN1_RECORD)
    assert fm["return_pct"]["from_start"] == pytest.approx(-25.23)
    assert fm["benchmarks_pct"]["start_to_end"]["spy_qqq_50_50"] == pytest.approx(-6.45)


def test_the_line_needs_both_boundaries() -> None:
    assert run1_line() == (None, "run 1 or run 2 boundary not marked")
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert run1_line()[0] is None


def test_the_line_reads_the_record_when_the_dates_agree() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    rb.mark_boundary(1, RUN1_AT, 787_576.0)
    assert run1_line() == (
        "Run 1 (Jun 22 – Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark "
        "−6.5%; see docs/runs/run-1",
        None,
    )


def test_a_record_that_disagrees_with_the_boundaries_is_withheld(tmp_path: Path) -> None:
    rb.mark_boundary(1, datetime(2026, 6, 23, 20, 0, tzinfo=UTC), 787_576.0)
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert run1_line() == (None, "run 1 record and boundaries disagree")
    bad = tmp_path / "README.md"
    bad.write_text("no front matter\n")
    assert run1_line(bad) == (None, "run 1 record unreadable")
