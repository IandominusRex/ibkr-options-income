"""The weekly community scan's run files, read for ``GET /community/candidates``.

Read-only and standard library plus ``src.common.config`` only: the API may not import
``src.community`` (``tests/test_community_fence.py``), so this reads the scan's own
``runs/community-<ET day>.json`` as plain JSON, the way ``routers/claude_context.py`` reads the episode
reports. Nothing here raises: a file that cannot be read, or is not a JSON object, comes back as
``None`` for the caller to call unreadable. It writes nothing.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from src.common.config import get_config

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
# Where ``scripts/start.py`` records the last weekly slot it spawned.
SCHEDULER_STATE_FILE = ROOT / "data" / "community_scheduler_state.json"

_PREFIX = "community-"


def _resolve_dir() -> Path:
    """The scan's folder: ``community.output_dir``, relative to the checkout unless absolute."""
    path = Path(get_config().community.output_dir).expanduser()
    return path if path.is_absolute() else ROOT / path


def runs() -> Iterator[tuple[date, dict[str, Any] | None]]:
    """Every ``runs/community-<day>.json``, newest first by name. The value is ``None`` for a file
    that cannot be read or parsed, or whose content is not a JSON object. A name that is not a
    date is skipped. Never raises."""
    try:
        paths = sorted((_resolve_dir() / "runs").glob(f"{_PREFIX}*.json"), reverse=True)
    except OSError:
        log.warning("community: the runs folder could not be listed", exc_info=True)
        return
    for path in paths:
        try:
            day = date.fromisoformat(path.stem.removeprefix(_PREFIX))
        except ValueError:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("community: %s could not be read", path.name)
            yield day, None
            continue
        yield day, data if isinstance(data, dict) else None


def last_slot() -> date | None:
    """The scheduler's ``last_slot`` (the weekly slot it last spawned), or ``None`` when the file
    is missing, damaged or has no date."""
    try:
        data = json.loads(SCHEDULER_STATE_FILE.read_text(encoding="utf-8"))
        return date.fromisoformat(data["last_slot"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
