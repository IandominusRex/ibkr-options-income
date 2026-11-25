"""Mastermind B1 Task 22: the pre-registered demotion rule's false-demotion rate (R-G2)."""

from __future__ import annotations

import pytest

from src.claude.eval.demotion_sim import demotion_rates


@pytest.mark.parametrize("rate", [1.3, 4.0])
def test_the_pre_registered_rule_meets_the_ten_percent_target(rate: float) -> None:
    good = demotion_rates(mean=100.0, rate=rate, threshold=0.95, min_clusters=20, trials=4000)
    assert good[26] <= 0.10


def test_the_specs_first_rule_misses_the_target() -> None:
    good = demotion_rates(mean=100.0, rate=1.3, threshold=0.90, min_clusters=10, trials=4000)
    assert good[26] > 0.10


def test_a_harmful_lever_is_demoted_more_often_than_a_good_one() -> None:
    bad = demotion_rates(mean=-100.0, rate=4.0, threshold=0.95, min_clusters=20, trials=4000)
    good = demotion_rates(mean=100.0, rate=4.0, threshold=0.95, min_clusters=20, trials=4000)
    assert bad[26] > 3 * good[26]
