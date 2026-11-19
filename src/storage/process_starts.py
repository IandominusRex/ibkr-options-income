"""Each long-running entrypoint records when it started and on which commit (Run 2 foundations Task
17, Mastermind spec §6A P3 e, ruling R-D3: "daemons run what was merged").

``record_process_start(name)`` writes ``system_settings`` key ``process_start:<name>`` =
``{"pid", "started_at", "head"}``; ``head`` is ``git rev-parse HEAD`` of the checkout the process
loaded its code from (None when git cannot say). The activation ledger (``src/storage/activation.py``)
compares that head with the checkout's current one: a process whose ``src`` or ``config/examples`` differ
from HEAD is stale, and a stale process blocks its signals. **Never raises**: a start record is
information, not a dependency of the service.

Deterministic tier: reads and writes ``system_settings`` only; imports nothing from enrichment.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.common.config import ROOT
from src.storage.system_settings import get_setting, set_setting

log = logging.getLogger(__name__)

KEY_PREFIX = "process_start:"
_GIT_TIMEOUT_SECONDS = 5.0


def git_head(repo: Path | None = None) -> str | None:
    """``git rev-parse HEAD`` in *repo* (the project root by default); None when git is missing, the
    directory is not a repository or the call fails."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo or ROOT,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    head = out.stdout.strip()
    return head if out.returncode == 0 and head else None


def record_process_start(name: str) -> None:
    """Record that process *name* started now, on the checkout's current commit. Never raises."""
    try:
        record = {
            "pid": os.getpid(),
            "started_at": datetime.now(UTC).isoformat(),
            "head": git_head(),
        }
        set_setting(f"{KEY_PREFIX}{name}", json.dumps(record))
    except Exception:
        log.warning("process start of %s not recorded", name, exc_info=True)


def read_process_start(name: str) -> dict[str, Any] | None:
    """The stored start record of *name*, or None (never recorded, or unreadable)."""
    raw = get_setting(f"{KEY_PREFIX}{name}", "")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None
