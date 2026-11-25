"""The false-demotion simulation behind the pre-registered demotion rule (Mastermind spec §11.7;
Mastermind B1 Task 22, ruling R-G2). Human-read evidence for the pre-registration; nothing reads it.

Each trial runs *weeks* weeks; applications arrive Poisson(*rate*) a week, each an independent
cluster with effect ~ Normal(*mean*, *sd*) dollars; at the end of each week, once at least
*min_clusters* exist, the rule demotes when P(mean < 0) under a normal approximation of the
posterior (flat prior: ``Phi(-mean / se)``) exceeds *threshold*. The result is the share of
trials demoted by weeks 6, 13 and 26.
"""

from __future__ import annotations

import math
import random
from statistics import NormalDist

_N = NormalDist()


def _poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p < limit:
            return k
        k += 1


def demotion_rates(
    *,
    mean: float,
    rate: float,
    threshold: float,
    min_clusters: int,
    sd: float = 1000.0,
    weeks: int = 26,
    trials: int = 20_000,
    seed: int = 1,
) -> dict[int, float]:
    """``{6: p, 13: p, 26: p}``: the share of trials demoted by each week."""
    rng = random.Random(seed)
    by = {6: 0, 13: 0, 26: 0}
    for _ in range(trials):
        n, total, squares, when = 0, 0.0, 0.0, None
        for week in range(1, weeks + 1):
            for _ in range(_poisson(rng, rate)):
                x = rng.gauss(mean, sd)
                n, total, squares = n + 1, total + x, squares + x * x
            if when is None and n >= min_clusters:
                m = total / n
                var = (squares - n * m * m) / (n - 1) if n > 1 else sd * sd
                se = math.sqrt(max(var, 1e-9) / n)
                if _N.cdf(-m / se) > threshold:
                    when = week
        for k in by:
            if when is not None and when <= k:
                by[k] += 1
    return {k: v / trials for k, v in by.items()}
