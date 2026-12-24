"""The Mac's sleep and power, as the launcher and the watchdog see them (2026-12-25).

On 2026-12-23 the Mac slept, lid closed on battery, through the end-of-day report and the brief;
both were killed on a later wake and spent their one retry while it was still dozing.
"""

from __future__ import annotations

import subprocess

import pytest

from src.ops import host_power
from src.ops.host_power import SleepClock


def test_a_busy_loop_is_not_a_sleep() -> None:
    """A restart back-off or killing a hung child stalls the loop: both clocks move."""
    clock = SleepClock()
    clock.tick(1000.0, 50.0)
    assert clock.tick(1130.0, 180.0) is False
    assert not clock.slept_since(0.0)
    assert clock.awake_for(1130.0) == float("inf")


def test_a_wall_gap_the_monotonic_clock_missed_is_a_sleep() -> None:
    clock = SleepClock()
    clock.tick(1000.0, 50.0)
    assert clock.tick(4600.0, 60.0) is True
    assert clock.slept_since(2000.0)
    assert not clock.slept_since(4601.0)
    assert clock.awake_for(4900.0) == 300.0


@pytest.mark.parametrize(
    "out, battery",
    [
        ("Now drawing from 'Battery Power'\n -InternalBattery-0 62%; discharging\n", True),
        ("Now drawing from 'AC Power'\n -InternalBattery-0 80%; charged\n", False),
        ("", False),
    ],
)
def test_on_battery_reads_pmset(monkeypatch: pytest.MonkeyPatch, out: str, battery: bool) -> None:
    monkeypatch.setattr(host_power, "_run_pmset", lambda: out)
    assert host_power.on_battery() is battery


@pytest.mark.parametrize(
    "error", [OSError("no pmset"), subprocess.TimeoutExpired(cmd="pmset", timeout=5)]
)
def test_a_power_source_that_cannot_be_read_is_not_a_battery(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def boom() -> str:
        raise error

    monkeypatch.setattr(host_power, "_run_pmset", boom)
    assert host_power.on_battery() is False
