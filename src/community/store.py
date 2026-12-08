"""The community scan's own files, under ``community.output_dir`` and nowhere else:
``reports/community-<day>.md`` (read this), ``runs/community-<day>.json`` (the same figures, used
to say what is new next week and whose turn the screen is on), ``pasted.json`` (symbols from pages
the operator saved) and ``listed_symbols.json`` (the last good exchange list). None of them holds
a username or a word of any post."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.common.config import ROOT, get_config
from src.community.schemas import ScanReport, Verdict
from src.data.protocols import ListedSecurity

log = logging.getLogger(__name__)


def _resolve_dir() -> Path:
    path = Path(get_config().community.output_dir).expanduser()
    return path if path.is_absolute() else ROOT / path


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def save(base: Path, report: ScanReport, markdown: str) -> Path:
    """Write both files and return the report's path. A second run the same day replaces them."""
    stem = f"community-{report.day.isoformat()}"
    _write(base / "runs" / f"{stem}.json", report.model_dump_json(indent=1))
    path = base / "reports" / f"{stem}.md"
    _write(path, markdown)
    return path


def _earlier(base: Path, before: date) -> Iterator[ScanReport]:
    """The earlier runs that can be read, newest first."""
    for path in sorted((base / "runs").glob("community-*.json"), reverse=True):
        if path.stem >= f"community-{before.isoformat()}":
            continue
        try:
            yield ScanReport.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            log.warning("community: could not read %s", path)


def previous(base: Path, before: date) -> ScanReport | None:
    """The newest earlier run that can be read."""
    return next(_earlier(base, before), None)


_HEALTHY_SHARE = 0.8


def screen_history(base: Path, before: date) -> tuple[dict[str, date], list[str]]:
    """``({symbol: day of the screen's last turn for it}, the names that passed in the newest
    earlier run that screened)``. In a run that read most names, an unreadable one still had its
    turn, so it cannot take a slot every week; in a run that mostly failed, only the names read
    did."""
    last: dict[str, date] = {}
    passes: list[str] | None = None
    for run in _earlier(base, before):
        if run.screen is None:
            continue
        mine = [t for t in run.tickers if t.from_screen]
        read = [t for t in mine if t.facts.spread_pct is not None]
        healthy = len(read) >= _HEALTHY_SHARE * len(mine)
        for t in mine if healthy else read:
            last.setdefault(t.facts.symbol, run.day)
        if passes is None:
            passes = [t.facts.symbol for t in mine if t.baseline.verdict is Verdict.ADD]
    return last, passes or []


# -- saved pages -------------------------------------------------------------

_PASTE_KEPT_DAYS = 31


def _pastes(base: Path) -> list[dict[str, Any]]:
    try:
        rows = json.loads((base / "pasted.json").read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and {"day", "digest", "symbols"} <= set(r)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError):
        log.warning("community: pasted.json could not be read", exc_info=True)
        return []


def add_paste(base: Path, day: date, digest: str, symbols: Mapping[str, Sequence[str]]) -> bool:
    """Keep one saved page's symbols. False when that page is already kept."""
    cutoff = (day - timedelta(days=_PASTE_KEPT_DAYS)).isoformat()
    rows = [r for r in _pastes(base) if str(r["day"]) >= cutoff]
    if any(r["digest"] == digest for r in rows):
        return False
    kept = {s: list(kinds) for s, kinds in symbols.items()}
    rows.append({"day": day.isoformat(), "digest": digest, "symbols": kept})
    _write(base / "pasted.json", json.dumps(rows, indent=1))
    return True


def pasted_since(base: Path, since: date) -> dict[str, tuple[int, list[str]]]:
    """``{symbol: (saved pages naming it, kinds of selling)}`` for pages saved from *since* on."""
    pages: dict[str, int] = {}
    kinds: dict[str, set[str]] = {}
    for row in _pastes(base):
        if str(row["day"]) < since.isoformat() or not isinstance(row["symbols"], dict):
            continue
        for symbol, sold in row["symbols"].items():
            pages[symbol] = pages.get(symbol, 0) + 1
            kinds.setdefault(symbol, set()).update(str(k) for k in sold)
    return {s: (n, sorted(kinds[s])) for s, n in pages.items()}


def save_listed(base: Path, listed: list[ListedSecurity]) -> None:
    _write(base / "listed_symbols.json", json.dumps([s.model_dump() for s in listed]))


def load_listed(base: Path) -> list[ListedSecurity]:
    try:
        rows = json.loads((base / "listed_symbols.json").read_text(encoding="utf-8"))
        return [ListedSecurity(**row) for row in rows]
    except (OSError, ValueError, TypeError):
        return []
