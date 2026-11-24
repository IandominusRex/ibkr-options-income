"""Mastermind B1 Task 12: the §8.5 track-record block (pure)."""

from __future__ import annotations

import pytest

from src.reporting.track_record import Cell, cell_line, render_track, tokens, wilson

SUMMARY = ["Run 2 since 2026-11-18: +0.4% vs benchmark +0.9% (excess -0.5 pts)", "mandate: in"]


def _cell(name: str, n: int, wins: int | None = None) -> Cell:
    return Cell(name, "csp", "normal", n, n - 2 if wins is None else wins, 42.0, 1, 0, 2)


def test_wilson_matches_the_textbook_interval() -> None:
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.4902, abs=1e-3) and hi == pytest.approx(0.9433, abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)


def test_cells_under_ten_are_suppressed_and_counted() -> None:
    lines, dropped, suppressed = render_track(
        SUMMARY, [_cell("NVDA", 12), _cell("AMD", 9)], None, {"NVDA", "AMD"}
    )
    assert lines[:2] == SUMMARY
    assert any(x.startswith("NVDA csp in normal: n=12") for x in lines)
    assert not any(x.startswith("AMD") for x in lines)
    assert (dropped, suppressed) == (0, 1)
    assert lines[-1] == "(0 cell(s) dropped by the size limit; 1 under n=10 not shown)"


def test_only_the_calls_names_and_classes_appear() -> None:
    lines, _, _ = render_track(
        SUMMARY, [_cell("NVDA", 12), _cell("class:leveraged", 15)], None, {"class:leveraged"}
    )
    assert any(x.startswith("class:leveraged") for x in lines)
    assert not any(x.startswith("NVDA") for x in lines)


def test_run1_is_one_line_after_the_summary() -> None:
    run1 = "Run 1 (Jun 22 - Nov 18, 2026), pre-envelope rules, closed: -25.2% vs benchmark -6.5%"
    lines, _, _ = render_track(SUMMARY, [], run1, set())
    assert lines == [*SUMMARY, run1]


def test_the_size_limit_drops_the_lowest_n_cells_first() -> None:
    cells = [_cell(f"N{i:02d}", 10 + i) for i in range(60)]
    names = {c.name for c in cells}
    lines, dropped, _ = render_track(SUMMARY, cells, None, names)
    assert len(lines) <= 40 and tokens(lines) <= 1500
    assert dropped > 0
    shown = [x.split()[0] for x in lines if x.startswith("N")]
    assert "N59" in shown and "N00" not in shown  # highest n kept, lowest dropped
    assert lines[-1].startswith(f"({dropped} cell(s) dropped by the size limit")


def test_the_summary_is_never_dropped() -> None:
    long_summary = [f"summary line {i} " + "x" * 200 for i in range(35)]
    lines, dropped, _ = render_track(long_summary, [_cell("NVDA", 50)], None, {"NVDA"})
    assert lines[:35] == long_summary and dropped == 1


def test_a_cell_line_shows_both_valuations_when_known() -> None:
    c = Cell("NVDA", "csp", "caution", 11, 9, -12.5, 2, 1, 3, 310.0, -95.0)
    assert cell_line(c).endswith("sizing limits withheld $310 (rules) / -$95 (expiry)")
