"""The Run 1 line every report shows, read from the run's own record (Mastermind spec §8.5 item 3
and §2.4 "where they differ, the record governs"; Mastermind B1 Task 2).

``docs/runs/run-1/README.md`` opens with YAML front matter that holds the run's authoritative
figures. The line is shown only when the record's dates agree with the ``run_boundaries`` rows
for runs 1 and 2, so a record and a boundary that disagree are never shown as one fact.
Read-only reporting tier: it opens one committed file and reads the boundaries.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.storage import run_boundary

RUN1_RECORD = Path(__file__).resolve().parents[2] / "docs" / "runs" / "run-1" / "README.md"
MINUS = "−"


def front_matter(path: Path) -> dict:
    """The YAML between the first two ``---`` lines of *path*; ``{}`` when there is none."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    data = yaml.safe_load(text[4:end])
    return data if isinstance(data, dict) else {}


def _signed(value: float) -> str:
    rounded = round(value, 1)
    return f"{MINUS}{abs(rounded):.1f}%" if rounded < 0 else f"{rounded:.1f}%"


def run1_line(path: Path = RUN1_RECORD) -> tuple[str | None, str | None]:
    """``(line, None)``, or ``(None, why)`` when the record or a boundary is missing or the
    record's dates disagree with the boundaries."""
    b1, b2 = run_boundary.boundary_for(1), run_boundary.boundary_for(2)
    if b1 is None or b2 is None:
        return None, "run 1 or run 2 boundary not marked"
    try:
        fm = front_matter(path)
        start, end = fm["start_date"], fm["end_date"]
        account = float(fm["return_pct"]["from_start"])
        bench = float(fm["benchmarks_pct"]["start_to_end"]["spy_qqq_50_50"])
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError):
        return None, "run 1 record unreadable"
    if start != b1.day or end != b2.day:
        return None, "run 1 record and boundaries disagree"
    span = f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
    return (
        f"Run 1 ({span}), pre-envelope rules, closed: {_signed(account)} vs benchmark "
        f"{_signed(bench)}; see docs/runs/run-1",
        None,
    )
