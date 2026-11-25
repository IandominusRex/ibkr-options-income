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


def _roll(i: int, family: str = "close", claude: str = "hold") -> Episode:
    """A roll episode as the recorder builds it: the menu carries a ``policy`` key that repeats the
    policy's own family, and the episode names that family (review I2)."""
    values = {"close": (-500.0, -500.0), "hold": (-100.0, -100.0)}
    items = {"policy": values[family], **values}
    return Episode(
        f"r{i}",
        "roll",
        f"S{i}",
        D0 + timedelta(days=i),
        items,
        1_000.0,
        "policy",
        claude,
        "close",
        "hold",
        1,
        policy_family=family,
    )


def test_the_roll_placebo_does_not_count_the_policys_own_action_twice() -> None:
    """policy=close(-500), close(-500), hold(-100) at a departure rate of 1.0 is -100, not -300."""
    eps = [_roll(i) for i in range(4)]  # Claude always departs (hold against a close policy)
    from src.claude.eval.episode_stats import _placebo_rate, value

    rates = _placebo_rate(eps)
    assert rates[1] == 1.0
    assert value(eps[0], "placebo", "rules", rates) == pytest.approx(-100.0)
    # with no departure the placebo is the baseline, whatever the family
    assert value(eps[0], "placebo", "rules", (1.0, 0.0)) == pytest.approx(-500.0)


def test_the_loader_reads_the_policy_family_off_a_stored_roll_row() -> None:
    from src.claude.eval.episodes import _to_episode
    from src.storage.models import DecisionEpisodeRow

    row = DecisionEpisodeRow(
        episode_key="r1",
        kind="roll",
        day=D0,
        cluster="S1",
        baseline="policy",
        claude_pick="hold",
        dumb_pick="close",
        skip_pick="hold",
        size=1,
        ru=1_000.0,
        menu={"policy": [-500.0, -500.0], "close": [-500.0, -500.0], "hold": [-100.0, -100.0]},
        inputs={"policy_family": "close"},
    )
    ep = _to_episode(row)
    assert ep is not None and ep.policy_family == "close"
    entry = DecisionEpisodeRow(
        episode_key="e1",
        kind="entry",
        day=D0,
        cluster="c",
        baseline="1",
        claude_pick="0",
        dumb_pick="1",
        skip_pick="0",
        size=1,
        ru=1.0,
        menu={"0": [0.0, 0.0], "1": [5.0, 5.0]},
        inputs={},
    )
    ep2 = _to_episode(entry)
    assert ep2 is not None and ep2.policy_family is None
