"""The pre-registered statistics of the decision-episode record (Mastermind spec §11.2-11.7;
Mastermind B1 Task 19; pre-registration ``docs/runs/run-2/preregistration-mastermind-b1.md``,
written by Task 22). Pure: plain episodes in, numbers out.

Every episode carries Python's menu, each item valued under both rules (``rules``: the primary,
§11.3; ``expiry``: the sensitivity), the baseline's risk-unit-days, and which item each policy
picks. The policies scored side by side are Claude's pick, the baseline, the matched placebo, the
dumb rule and always-skip.

* **The lever metric (D11):** ``(S - L95) / RU x 10,000``, in basis points per risk-unit-day.
  ``S`` is the window's summed value, ``L95`` the 95th-percentile one-day loss of the policy's
  daily sums (a dollar of tail loss avoided counts as a dollar of income, 1:1), ``RU`` the
  baseline's summed risk-unit-days (one common denominator, so a policy that trades less is not
  flattered by a smaller one).
* **The matched placebo** trades as much as Claude without choosing. Entries: Claude's mean kept
  fraction of the deterministic size, applied to every episode's full size. Rolls: Claude's rate of
  departure from the policy, spread evenly over the non-policy items. Blocked lots and repair
  proposals (Mastermind B2) as rolls: the departure rate over the non-baseline item.
* **Inference:** a cluster bootstrap (entries by ET day, rolls by the short), 2,000 resamples,
  seed 20261120; the lower bound is the 5th percentile of Claude's edge over a control, and it
  must clear 0 against every control (§11.5: the controls, not zero, are the bar).
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

Valuation = Literal["rules", "expiry"]
Policy = Literal["claude", "baseline", "placebo", "dumb", "skip"]
CONTROLS: tuple[Policy, ...] = ("baseline", "placebo", "dumb", "skip")
SEED = 20261120
RESAMPLES = 2000
_V = {"rules": 0, "expiry": 1}


@dataclass(frozen=True, slots=True)
class Episode:
    key: str
    kind: Literal["entry", "roll", "blocked", "repair"]
    cluster: str  # entries, blocked, repair: the ET day; rolls: the short's symbol
    day: date
    items: Mapping[str, tuple[float, float]]  # item -> (rules $, expiry $)
    ru: float  # the baseline item's risk-unit-days
    baseline: str
    claude: str | None  # None: no valid CLI pick (a missing episode, counted apart)
    dumb: str
    skip: str
    size: int = 0  # entries: the deterministic contracts B; items are "0".."B"
    # rolls: the family the policy chose. The menu repeats it under ``baseline`` ("policy"), so the
    # placebo must leave this item out of the alternatives it averages (review I2); None otherwise.
    policy_family: str | None = None


def _placebo_rate(eps: Sequence[Episode]) -> tuple[float, float]:
    """(entries' mean kept fraction, the other kinds' departure rate) over the episodes Claude
    picked. A set of episodes is of one kind."""
    kept = [int(e.claude) / e.size for e in eps if e.kind == "entry" and e.claude and e.size]
    left = [e.claude != e.baseline for e in eps if e.kind != "entry" and e.claude]
    return (sum(kept) / len(kept) if kept else 1.0), (sum(left) / len(left) if left else 0.0)


def value(e: Episode, policy: Policy, v: Valuation, rates: tuple[float, float]) -> float:
    i = _V[v]
    if policy == "placebo":
        if e.kind == "entry":
            return rates[0] * e.items[str(e.size)][i]
        others = [val[i] for k, val in e.items.items() if k != e.baseline and k != e.policy_family]
        alt = sum(others) / len(others) if others else e.items[e.baseline][i]
        return (1 - rates[1]) * e.items[e.baseline][i] + rates[1] * alt
    item = {"claude": e.claude, "baseline": e.baseline, "dumb": e.dumb, "skip": e.skip}[policy]
    assert item is not None
    return e.items[item][i]


def _scored(eps: Sequence[Episode]) -> list[Episode]:
    return [e for e in eps if e.claude is not None]


def tail_loss(eps: Sequence[Episode], policy: Policy, v: Valuation) -> float:
    """The 95th-percentile one-day loss of *policy* (>= 0): the 5th percentile of its daily sums,
    negated, by the nearest-rank rule."""
    rates = _placebo_rate(eps)
    daily: dict[date, float] = defaultdict(float)
    for e in eps:
        daily[e.day] += value(e, policy, v, rates)
    if not daily:
        return 0.0
    sums = sorted(daily.values())
    q = sums[max(0, -(-len(sums) * 5 // 100) - 1)]
    return max(0.0, -q)


def total(eps: Sequence[Episode], policy: Policy, v: Valuation = "rules") -> float:
    """The summed dollars of *policy*'s picks over the scored episodes (a description, for the
    records whose episodes carry no risk-unit-days)."""
    scored = _scored(eps)
    rates = _placebo_rate(scored)
    return sum((value(e, policy, v, rates) for e in scored), 0.0)


def metric(eps: Sequence[Episode], policy: Policy, v: Valuation = "rules") -> float | None:
    """``(S - L95) / RU x 10,000`` over the scored episodes; None without risk-unit-days."""
    scored = _scored(eps)
    ru = sum(e.ru for e in scored)
    if ru <= 0:
        return None
    rates = _placebo_rate(scored)
    s = sum(value(e, policy, v, rates) for e in scored)
    return (s - tail_loss(scored, policy, v)) / ru * 10_000


def _resample(eps: Sequence[Episode], rng: random.Random) -> list[Episode]:
    by: dict[str, list[Episode]] = defaultdict(list)
    for e in eps:
        by[e.cluster].append(e)
    keys = sorted(by)
    out: list[Episode] = []
    for _ in keys:
        out += by[rng.choice(keys)]
    return out


def applications(eps: Sequence[Episode]) -> list[Episode]:
    """The scored episodes where Claude's pick departs from the baseline: its applications (a cut,
    a close). The demotion rule is pre-registered over these (``demotion_sim``: each application
    an independent cluster with an effect), so a day on which Claude agreed is not a zero-effect
    cluster (review I4). The report's own statistics keep every scored episode."""
    return [e for e in _scored(eps) if e.claude != e.baseline]


def clusters(eps: Sequence[Episode]) -> int:
    return len({e.cluster for e in _scored(eps)})


def edges(
    eps: Sequence[Episode],
    control: Policy,
    v: Valuation = "rules",
    *,
    resamples: int = RESAMPLES,
    seed: int = SEED,
) -> list[float]:
    """Claude's metric minus *control*'s, on each cluster-bootstrap resample."""
    rng = random.Random(seed)
    scored = _scored(eps)
    out: list[float] = []
    for _ in range(resamples):
        sample = _resample(scored, rng)
        a, b = metric(sample, "claude", v), metric(sample, control, v)
        if a is not None and b is not None:
            out.append(a - b)
    return out


def lower_bound(values: Sequence[float], q: float = 0.05) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def posterior_negative(
    eps: Sequence[Episode], *, resamples: int = RESAMPLES, seed: int = SEED
) -> float | None:
    """P(Claude's mean per-cluster effect over the baseline < 0) under the rules valuation: the
    share of cluster-bootstrap means below zero (a flat prior). None below 2 clusters."""
    scored = _scored(eps)
    if clusters(scored) < 2:
        return None
    rates = _placebo_rate(scored)
    effect: dict[str, float] = defaultdict(float)
    for e in scored:
        effect[e.cluster] += value(e, "claude", "rules", rates) - value(
            e, "baseline", "rules", rates
        )
    keys = sorted(effect)
    rng = random.Random(seed)
    below = 0
    for _ in range(resamples):
        draw = [effect[rng.choice(keys)] for _ in keys]
        below += sum(draw) / len(draw) < 0
    return below / resamples
