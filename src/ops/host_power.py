"""The Mac's sleep and power, as the launcher and the watchdog see them (2026-12-25).

``time.monotonic()`` is ``mach_absolute_time()`` on macOS, which stops while the host sleeps; the
wall clock does not. A wall-clock step the monotonic clock did not take is therefore a sleep.
A busy loop (a restart back-off, killing a hung child) moves both and is not one.
"""

from __future__ import annotations

import subprocess
import time

# A gap below this is scheduling noise or a small clock correction, not a sleep.
SLEEP_GAP_SECONDS = 60.0
# A dark wake lasts seconds to a few minutes. A retry of a lost run waits for longer than that.
AWAKE_BEFORE_RETRY_SECONDS = 300.0


def _run_pmset() -> str:
    return subprocess.run(
        ["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5, check=False
    ).stdout


def on_battery() -> bool:
    """True when the Mac says it is drawing from its battery. False when that cannot be told."""
    try:
        return "Now drawing from 'Battery Power'" in _run_pmset()
    except (OSError, subprocess.SubprocessError):
        return False


class SleepClock:
    """Notes when the host comes back from a sleep. Call ``tick`` once per loop pass."""

    def __init__(self) -> None:
        self._wall: float | None = None
        self._mono = 0.0
        self._woke_at: float | None = None

    def tick(self, wall: float | None = None, mono: float | None = None) -> bool:
        """Read both clocks. True when the host has slept since the last call."""
        wall = time.time() if wall is None else wall
        mono = time.monotonic() if mono is None else mono
        slept = (
            self._wall is not None and (wall - self._wall) - (mono - self._mono) > SLEEP_GAP_SECONDS
        )
        if slept:
            self._woke_at = wall
        self._wall, self._mono = wall, mono
        return slept

    def slept_since(self, wall_start: float) -> bool:
        """Whether a sleep ended at or after *wall_start*."""
        return self._woke_at is not None and self._woke_at >= wall_start

    def awake_for(self, wall: float) -> float:
        """Seconds since the last wake seen; infinite when no sleep has been seen."""
        return float("inf") if self._woke_at is None else wall - self._woke_at
