"""The community scan's own files, under ``community.output_dir`` and nowhere else:
``reports/community-<day>.md`` (read this), ``runs/community-<day>.json`` (the same figures, used
to say what is new next week) and ``listed_symbols.json`` (the last good exchange list). None of
them holds a username or a word of any post."""

from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from src.common.config import ROOT, get_config
from src.community.schemas import ScanReport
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


def previous(base: Path, before: date) -> ScanReport | None:
    """The newest earlier run that can be read."""
    newest_first = sorted((base / "runs").glob("community-*.json"), reverse=True)
    for path in newest_first:
        if path.stem >= f"community-{before.isoformat()}":
            continue
        try:
            return ScanReport.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            log.warning("community: could not read %s", path)
    return None


def save_listed(base: Path, listed: list[ListedSecurity]) -> None:
    _write(base / "listed_symbols.json", json.dumps([s.model_dump() for s in listed]))


def load_listed(base: Path) -> list[ListedSecurity]:
    try:
        rows = json.loads((base / "listed_symbols.json").read_text(encoding="utf-8"))
        return [ListedSecurity(**row) for row in rows]
    except (OSError, ValueError, TypeError):
        return []
