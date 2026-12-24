"""The Mac's sleep and power, as the launcher and the watchdog see them (2026-12-25).

On 2026-12-23 the Mac slept, lid closed on battery, through the end-of-day report and the brief;
both were killed on a later wake and spent their one retry while it was still dozing.
"""

from __future__ import annotations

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
