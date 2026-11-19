"""Run 2 foundations Tasks 1-2: run boundaries, the glide reset and anchor, the slow re-window."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.storage import run_boundary as rb

RUN2_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def test_mark_writes_the_boundary_with_its_et_date() -> None:
    b = rb.mark_boundary(2, RUN2_AT, 588_867.0, "Run 1 liquidated")
    assert (b.run, b.day, b.nlv_usd) == (2, date(2026, 11, 18), 588_867.0)
    assert b.at == RUN2_AT and rb.current() == b


def test_a_boundary_is_never_rewritten_or_out_of_order() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    for run, at in (
        (2, RUN2_AT + timedelta(days=1)),
        (3, RUN2_AT),
        (1, RUN2_AT + timedelta(days=1)),
    ):
        with pytest.raises(ValueError):
            rb.mark_boundary(run, at, 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT.replace(tzinfo=None) + timedelta(days=1), 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT + timedelta(days=1), 0.0)


def test_retention_floor_is_the_previous_runs_start() -> None:
    assert rb.retention_floor() is None
    run1 = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)
    rb.mark_boundary(1, run1, 787_576.0)
    assert rb.retention_floor() == run1
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert rb.retention_floor() == run1


def test_the_cli_marks_only_with_yes_and_show_prints_every_row(capsys) -> None:
    from scripts import run_boundary as cli

    assert cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867"]) == 1
    assert rb.current() is None  # without --yes nothing is written
    assert (
        cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867", "--yes"])
        == 0
    )
    assert cli.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "run 2" in out and "2026-11-18" in out and "588,867" in out
