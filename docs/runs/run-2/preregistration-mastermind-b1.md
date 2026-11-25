# Pre-registration: the Mastermind B1 records (version `b1-v1`)

Written 2026-11-25 for Mastermind B1 Task 22 (plan `docs/superpowers/plans/2026-11-20-mastermind-b1-knowledge-and-measurement.md`,
rulings R-F2 to R-F6, R-G1 to R-G5, R-H1 and R-H2; spec `docs/superpowers/specs/2026-11-12-mastermind-design.md`
§11.1-11.7). The version string is `b1-v1`; `src/storage/claude_rungs.py::PREREG_VERSION` and
`src/claude/eval/episodes.py::PREREG_VERSION` carry it, and a signed evidence report is valid only under the version
it names. Nothing here is an input to a gate, a weight or a size: the records are read by a human, and a rung moves
only by the operator's command, the live startup check, a breaker, or the demotion rules in section 11.

## 1. Status

Committed before the first B1 episode can be recorded (the record window opens at the B1 merge restart). No metric,
control, bar or rule here changes after data is seen; a change is a new version file committed before the new window's
first episode.

## 2. What is measured

Lever `cut` on `entry` episodes (Claude's suggested size on a gate-passed CSP) and lever `exits` on `roll` episodes
(Claude's preferred action on a roll-policy decision). `select` and `repair` keep R0 records with no Claude pick in B1
(`not_asked`); no evidence for them is possible until B2 asks.

## 3. The account mandate

Every report carries the window's `mandate_days` states; no promotion while the mandate reads `breach` in the last 20
sessions (it is also P7 condition 3).

## 4. The lever metric (D11)

`(S − L95) / RU × 10,000`, in basis points per risk-unit-day, over the scored episodes (those where Claude's version
made a valid pick).

- `S` is the summed value, in dollars, of the policy's picks over the scored episodes.
- `L95` is the negated 5th percentile (nearest rank) of the policy's per-ET-day sums of value, floored at 0: the
  95th-percentile one-day loss of the policy.
- `RU` is the summed risk-unit-days of the **baseline's** item over the scored episodes.

The exchange rate between tail loss and income is 1:1: a dollar of tail loss avoided counts as a dollar of income. The
denominator is the baseline's risk-unit-days, one common denominator for every policy, so a policy that trades less is
not flattered by a smaller denominator. Every report carries the window's mandate state (D11, revision 5).

## 5. The valuation rule

R-F2. Item values are in dollars per episode. The primary rule is the rules valuation; the expiry valuation is a
sensitivity; where a lot actually traded, its exact realised value replaces the modelled one.

- **Entry** item `k`: `k` × the per-contract value (exact realised where the lot traded, else `valuation.rules_value`
  / `expiry_value`).
- **Roll** items from the decision instant: `close` = −mid × 100 × qty; `hold` = rules: a walk from the decision day
  at the decision IV with the profit-take on the original credit, else −intrinsic at expiry × 100 × qty; expiry:
  −intrinsic × 100 × qty; `roll` = −old mid × 100 × qty plus the new leg's `rules_value` / `expiry_value` × qty. The
  item actually taken is replaced by its realised value once its fills close.
- **Risk-unit-days:** `valuation.risk_unit_days` of the baseline item.

Both signs must agree for promotion: Claude's edge over each control has the same non-zero sign under the expiry
valuation as under the rules valuation.

## 6. Baselines and controls

R-F3. Four controls, each valued under the same rule:

- **Baseline.** Python's deterministic item (entries: the full size `B`; rolls: the policy's decision).
- **Matched placebo.** Entries apply Claude's mean kept fraction to each full size; rolls spread Claude's departure
  rate over the non-policy items.
- **Dumb rule.** Entries `same_bet_halve` (`B // 2` when the newest snapshot before the candidate holds the underlying,
  or a put was sold that ET day on another `regime.tech_linked` name and this one is tech-linked; else `B`); rolls
  `close`.
- **Always-skip.** Entries `"0"`; rolls `hold`.

## 7. Clustering and inference

R-F5. A cluster bootstrap: entries cluster by ET day, rolls by the short. 2,000 resamples, seed 20261120. The lower
bound is the 5th percentile of Claude's edge over each control; promotion evidence needs it above 0 against all four
controls, so the bar is the controls, not zero.

## 8. Sample and coverage

At least 100 scored episodes in one window; a down leg of at least 10 sessions and an up or calm leg of at least 10
sessions. Legs are as Plan A's R-C4: the 50/50 SPY and QQQ benchmark's trailing 20-session return at or above +3% is
up, at or below −3% is down, else calm.

## 9. Bars by class

Risk-reducing levers (`cut`, `exits`): all of sections 4 to 8, then the operator's judgment on the report (a judgment
gate, §11.5). Risk-changing levers (auto `repair`, R3, R4): additionally a full shadow decider book over both legs and
the §3 survivability replay; not available in B1.

## 10. Promotion

R-G5, verbatim: `claude_rung_blockers(lever, target)`: empty for a demotion or no-op; otherwise the P7 gate must read
open, a signed evidence record must exist whose report file still hashes the same, names this window and this
pre-registration version and says `bars_met: true`; in live the lever must be in `claude.rungs.apply_live` (`cut`
reads `claude_cut.apply_live`). `automation.paper_skip_promotion_gate` is never read.

## 11. Demotion

**Statistical.** P(mean effect < 0) > **0.95** with at least **20** clusters, checked at each EOD. The spec's rule
(§11.7: posterior above 0.9 after 10 clusters) failed the target of at most 10% false demotions of a good lever, so it
is replaced. The simulation behind the table is `src/claude/eval/demotion_sim.py` (20,000 trials, seed 1). Its
assumptions: applications arrive Poisson(rate) a week, each an independent cluster; each cluster's effect is
Normal(mean, SD $1,000) dollars; the posterior is the normal approximation `Phi(−mean / se)` on a flat prior; the
rule is checked at the end of each week, once the minimum number of clusters exists. Share of trials demoted by week 6,
13 and 26:

| Rule | True mean effect | Applications a week | By week 6 | By week 13 | By week 26 |
|---|---|---|---|---|---|
| spec (0.90, 10) | +$100 (good) | 1.3 | 0.019 | 0.102 | **0.141** |
| spec (0.90, 10) | +$100 (good) | 4.0 | 0.100 | 0.130 | **0.144** |
| spec (0.90, 10) | $0 | 1.3 | 0.032 | 0.179 | 0.263 |
| spec (0.90, 10) | $0 | 4.0 | 0.195 | 0.277 | 0.344 |
| spec (0.90, 10) | −$100 (harmful) | 1.3 | 0.053 | 0.288 | 0.439 |
| spec (0.90, 10) | −$100 (harmful) | 4.0 | 0.329 | 0.493 | 0.646 |
| **pre-registered (0.95, 20)** | +$100 (good) | 1.3 | 0.000 | 0.008 | **0.044** |
| **pre-registered (0.95, 20)** | +$100 (good) | 4.0 | 0.020 | 0.042 | **0.049** |
| **pre-registered (0.95, 20)** | $0 | 1.3 | 0.000 | 0.018 | 0.113 |
| **pre-registered (0.95, 20)** | $0 | 4.0 | 0.058 | 0.132 | 0.181 |
| **pre-registered (0.95, 20)** | −$100 (harmful) | 1.3 | 0.000 | 0.038 | **0.245** |
| **pre-registered (0.95, 20)** | −$100 (harmful) | 4.0 | 0.131 | 0.308 | **0.465** |

The spec's (0.9, 10) rule demotes a lever with a $100 edge 14.1% and 14.4% of the time by week 26, above the 10%
target. The pre-registered rule demotes it 4.4% and 4.9% of the time. Its power is low and stated: a −$100 lever is
demoted 25% (1.3 a week) or 46% (4.0 a week) of the time by week 26.

**Tail.** One applied decision losing more than `claude.rungs.tail_demotion_usd` (ships $2,500) against the baseline
demotes its lever at once.

**Breakers.** Any breaker halt or slow breaker demotes every risk-changing lever.

Demotion is never blocked; re-promotion needs a fresh record.

## 12. Windows

A window is (model, effort, prompt hash, context version, pre-registration version); a change starts a new window; a
report spanning two windows meets no bar. Run 1 and anything before the B1 restart count toward no bar.

## 13. Missing data

R-F6's causes: `no_review`, `timeout`, `cli_error`, `bad_envelope`, `cli_missing`, `usage_limit`, `disabled`,
`ollama`, `invalid`, `off_menu`, `not_asked`. Reported by cause, never dropped silently. An Ollama-backed or invalid
pick is missing, never a pick.

## 14. The blinded claim audit

R-H1 and R-H2, verbatim.

**R-H1, sampling.** Two reviews per ISO week, drawn with `random.Random(f"audit:{iso_year}-W{week:02d}")` from that
week's `review_outcomes` that carry a fact snapshot; the packet omits model, backend, effort and prompt versions; the
unblinding key is a `claim_audit_samples` row.

**R-H2, the rubric and the bar.** Each claim is one of `supported`, `hallucinated`, `overstated`, `understated`,
`judgment`, `unverifiable`, citing the fact id it was checked against. A week passes with at least 8 factual claims
judged, 0 `hallucinated`, and `overstated` + `understated` at most 10% of factual claims (`judgment` excluded). **B2's
gate: 4 consecutive passing weeks.** The audit never feeds a gate in code.
