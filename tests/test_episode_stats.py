"""Mastermind B1 Task 19: the pre-registered episode statistics (pure)."""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from src.claude.eval.episode_stats import (
    Episode,
    edges,
    lower_bound,
    metric,
    posterior_negative,
    tail_loss,
)

D0 = date(2026, 11, 23)


def _entry(i: int, per_contract: float, claude: int | None, size: int = 4) -> Episode:
    items = {str(k): (k * per_contract, k * per_contract) for k in range(size + 1)}
    return Episode(
        f"e{i}",
        "entry",
        str(D0 + timedelta(days=i)),
        D0 + timedelta(days=i),
        items,
        1_000.0,
        str(size),
        None if claude is None else str(claude),
        str(size // 2),
        "0",
        size,
    )


def test_the_metric_is_value_less_tail_over_the_baselines_risk() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -300.0, 4)]
    # S = 400 - 1200 = -800; daily sums 400, -1200; L95 = 1200; RU = 2000
    assert metric(eps, "baseline") == pytest.approx((-800 - 1200) / 2000 * 10_000)
    assert tail_loss(eps, "skip", "rules") == 0.0


def test_missing_picks_are_left_out_of_the_score() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -300.0, None)]
    assert metric(eps, "baseline") == pytest.approx((400 - 0) / 1000 * 10_000)


def test_the_placebo_trades_as_much_as_claude_without_choosing() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -100.0, 0)]  # Claude keeps 50% on average
    m = metric(eps, "placebo")
    # placebo: 0.5 x 400 + 0.5 x (-400) = 0; tail: day 2 sum is -200 -> L95 200
    assert m == pytest.approx((0 - 200) / 2000 * 10_000)


def _world(skill: bool, n: int = 120, seed: int = 7) -> list[Episode]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        v = rng.gauss(20.0, 150.0)
        pick = (0 if v < 0 else 4) if skill else rng.choice([0, 4])
        out.append(_entry(i, v, pick))
    return out


def test_a_skilled_cutter_clears_every_control_at_the_lower_bound() -> None:
    eps = _world(skill=True)
    for control in ("baseline", "placebo", "dumb", "skip"):
        lb = lower_bound(edges(eps, control, resamples=400))
        assert lb is not None and lb > 0, control


def test_a_random_cutter_does_not_clear_the_placebo() -> None:
    eps = _world(skill=False)
    lb = lower_bound(edges(eps, "placebo", resamples=400))
    assert lb is not None and lb < 0


def test_the_posterior_reads_a_harmful_lever_as_negative() -> None:
    eps = [_entry(i, 100.0, 0) for i in range(30)]  # Claude zeroes every winner
    p = posterior_negative(eps, resamples=400)
    assert p is not None and p > 0.95
    assert posterior_negative(eps[:1]) is None
