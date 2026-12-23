# Pre-registration: the robust-RV premium lane (version `vrp-v1`)

Written 2026-12-23 for week review Task 14 (plan `docs/superpowers/plans/2026-12-22-week-review-fixes.md`, W-16; spec
`docs/superpowers/specs/2026-12-22-week-review-after-audit-design.md` §9.4). The version string is `vrp-v1`. No code
carries it: nothing computes these bars yet, and no report script exists at this version (section 7 says what that
means).

This record is read by a person. Nothing here is an input to a gate, a weight or a size. The lane is switched on by
your command only (`income.vrp_lane.mode: on` in the private `config/risk_limits.yaml`), and the P7 gate, the kill
record and the live check can only keep it off. "The code" means what runs today. Where a rule is yours to apply and no
code enforces it, this file says so.

## 1. Status

Committed before `mode: on`. The record window opens when the first lane lot opens (a real paper fill under
`mode: on`); as shipped the lane is `record`, opens nothing and writes only `vrp_lane_record` rows. Once the first lane
lot has opened, no metric, control, bar or rule here changes: a change is a new version file (`vrp-v2`) committed before
the new window's first lot. No code enforces that: it is your rule.

A change to any key of the `income.vrp_lane:` block, to `analytics/realized_vol.py::robust_rv`, to
`analytics/fair_value.py::lane_min_credit` or to `src/engine/vrp_lane.py` is a new window (section 10).

Change list at `vrp-v1`: 2026-12-23, before any lane lot opened and before `mode: on` (operator ruling, review I-3): the
new key `income.vrp_lane.delta_min_low` (0.15) and the low-delta band of section 2. No metric, control, bar or rule changed.

## 2. What is measured

| Record | What it holds | Counts toward a bar? |
|---|---|---|
| Lane lots, `on` | Opening cash-secured puts the lane let through: real paper fills, found by the `vrp_lane` note frozen on the order (`src/storage/vrp_lane.py::lane_order_ids`) | Yes |
| `vrp_lane_record`, `record` | One `sizing_actions` row per name per day for a put the lane would have opened and did not (`src/regime/actions.py::record_lane_actions`), valued by `src/claude/eval/sizing_counterfactual.py` | Never |

**The low-delta band (review I-3, operator ruling 2026-12-23).** The ordinary put delta band, which the generator and the
Rules Engine narrow by the R2 edge margin (0.015 for an IBKR delta, 0.025 otherwise), starts at 0.215 (0.225) with
`cash_secured_put.delta_min` 0.20, above `delta_max_low` (0.20); `delta_out_of_range` is not otherwise a reason the lane
waives, so before this change `names_low_delta` could open nothing. Those names now have their own band: a lane lot on
one of them sits at `delta_min_low` (0.15) plus the same R2 margin up to `delta_max_low` (0.20), i.e. 0.165 to 0.20 on an
IBKR delta and 0.175 to 0.20 otherwise, and for them only `delta_out_of_range` is set aside inside that band (`names`,
window 0.215 to 0.25 on an IBKR delta, and every other name are unchanged). At send time the plain band 0.15 to 0.20
applies. No lane lot had opened when this was written, so it is a change inside `vrp-v1` (listed in section 1), not a new
version. It is pinned by `tests/test_vrp_lane.py` (the band, both gates, byte-identical when off).

A lane lot is a put on a lane name (`names` held to `delta_max`, `names_low_delta` to `delta_max_low`) whose only
failing reasons were `premium_below_fair_value`, `iv_rv_below_minimum` and/or `iv_rank_below_minimum`, whose credit was
at least `min_credit_ratio` of Black-Scholes at RV* (the median of the 20, 60 and 120 day realised vols), with
IV / RV* at least `min_iv_rv_ratio`, IV rank at least `min_iv_rank`, a regime no worse than `regime_max`, a known spread
at most `max_spread_pct` and at most `contracts` contracts, inside every cap. Every other gate bound it at decision time
and again at send time. The record rows describe what the lane would have done; they show the study's modelled flow
and are never a result, because nothing was sent and no fill was measured.

## 3. The metric

Realised profit or loss of one lane lot, net of commissions, as a percentage of its strike: the lot's result in dollars
divided by `strike x 100 x contracts`. One lot is one number. A lot is held to expiry or to the wheel's own exit
(profit-take, a close, a roll or an assignment); the lane sets no exit of its own.

## 4. Valuation

- **Closed or expired lots:** the realised result from the paired fills (`src/reporting/legs.py::fill_economics`, the
  rule the reporting tier uses), net of commissions.
- **An assigned lot** is valued at its expiry value (`src/claude/eval/valuation.py::expiry_value`: the premium less the
  value in the money at the expiry close), not at the premium kept: the premium alone ignores the share loss and would
  flatter the lane. The kill (section 9) values an assigned lot the same way (review I-4, 2026-12-23; the one stated
  limit is in section 9).
- **Open lots** are marked, never counted as resolved: the rules valuation of `src/claude/eval/valuation.py::rules_value`
  (Black-Scholes at the entry implied volatility, the profit-take line, the expiry value when nothing exits earlier)
  shows what an open lot would be worth. A lot that is open at the report date is excluded from every bar and counted
  (section 11).

A missing price or implied volatility is never read as zero.

## 5. Control

The ordinary cash-secured puts the gate admitted in the same sessions (every filled opening put with no `vrp_lane` note
and no premium-trial note, paper, opened on a session on which a lane lot also opened), valued by the same metric and
the same rules. The control is a comparison, not a bar: the report prints, for each of the lane's lots, the ordinary
puts of the same session, and the lane's mean less the control's mean with its interval (section 6). A person reads it.
The lane is a flow and learning lane; it is not expected to beat the ordinary gate (spec §9.4).

## 6. Clustering and inference

Lots are clustered by the New York calendar week (Monday to Sunday) in which they opened, because lots opened in one
week share one market. A week-cluster bootstrap: 10,000 resamples of the weeks, with replacement, with a seed fixed in
the report. It gives the lane's mean per lot and the lane-minus-control difference an interval (the 5th and 95th
percentiles). The bars of section 7 read the resolved lots themselves; the intervals are read by a person next to
them and decide nothing alone.

## 7. Bars

All of the following must hold in one window, over the resolved lots (section 11), before a person reads anything into
the lane. "Resolved" means closed, expired or assigned, with a value.

| Bar | Meaning |
|---|---|
| `lots_ge_40` | at least 40 resolved lots |
| `sessions_ge_20` | the lots opened on at least 20 different New York sessions |
| `weeks_ge_3` | the lots opened in at least 3 different calendar weeks |
| `mean_ge_0` | the mean of section 3's metric over the resolved lots is at least 0 |
| `p05_ge_minus_6` | the 5th percentile (nearest rank) of the per-lot metric is no worse than -6% of strike |
| `worst_ge_minus_6` | no resolved lot lost more than 6% of its strike |
| `win_rate_ge_70` | at least 70% of resolved lots had a result above zero |

No code computes these today. They are read from the paired fills and the ledger by hand (or by a report script written
later, which is a new tool and changes nothing here). The bars are a judgment about a thin record: about 5 to 6 lots a
month are modelled (spec §9.4), so 40 lots take months, and one down month moves every figure. They are a floor for
reading the lane, not proof of an edge.

## 8. Promotion

None is automatic. The bars of section 7 passing does not move RV* into the ordinary gate, raise a cap, extend the
names, change `contracts` or turn anything on: each of those is a later human ruling, taken after the bars pass and
recorded in a new version file. The lane replaces the premium trial while it is on (`premium_trial.enabled: false`);
bringing the trial back is also your ruling.

## 9. Demotion

- **The kill.** After each close the EOD run reads the lane's lots since the later of `start_date` and your last reset
  and sets the lane record-only when their realised plus marked P&L is at or under minus `kill_loss_pct_nlv` (0.4%) of
  net liquidation, or after at least `kill_min_lots` (20) closed lots when their mean realised P&L is below zero
  (`src/engine/vrp_lane.py::kill_reasons`, `src/orchestrator/eod_report.py::vrp_lane_kill_check`). A later passing run
  never clears it.
- **By hand:** `python -m scripts.vrp_lane stop --yes` trips it (reason `manual`); `python -m scripts.vrp_lane reset
  --yes` is the only way to clear it, and it opens a new loss window on the reset day.
- **Hard lines 5 and 6:** the kill is deterministic and human-held; Claude never sets, clears or promotes it. The lane
  also opens nothing while the P7 gate is shut (hard line 12), under `LIVE_TRADING=true`, while the kill record is
  tripped or unreadable, or while its block does not load.

Limits of the code, yours to watch:

1. The kill values an assigned put at its expiry value (`src/orchestrator/eod_report.py::_lane_realised`, review I-4:
   the leg's premium less the in-the-money value at the underlying's stored close on the expiry date, times its
   contracts, less buy-backs and commissions), as section 4 does. **It fails open on one input:** with no stored close
   for the expiry day the lot reads as the premium kept and the run logs one warning; the kill reads every lot since
   the reset at every EOD, so a close that arrives later is counted then. The stock the assignment delivers is not
   marked: its loss from the expiry close onwards is in no figure of the kill.
2. An open lane lot with no matching broker position is marked 0 by the kill, and logged.
3. The kill window starts at the later of `start_date` and your last reset; the bars of this file count every lot of the
   window in section 10, whatever resets happened inside it.

## 10. Windows

A window is a period under one version of this file, one set of values of the `income.vrp_lane:` block and one version
of the code that decides the lane. The following start a new window, and each is recorded in this file's change list
(empty at `vrp-v1`) before the next lot opens:

- a change to any key of `income.vrp_lane:` (including `mode`'s promotion to `on`, which opens the first window, and
  any `names`, `delta_max`, `min_credit_ratio`, `rv_windows` or cap);
- a change to `robust_rv` or `lane_min_credit` (the RV* rule and the lane's floor);
- a change to `src/engine/vrp_lane.py` (the rules, the kill rule or the mode logic).

A report whose lots span two windows meets no bar. A change that is not on this list (a log line, a card's wording, the
status command) does not open one. Resetting the kill is not a new window; it is a new loss window for the kill only.

## 11. Missing data

- A lot still open at the report date is excluded from every bar and counted.
- A lot whose value cannot be known (a missing fill, a price or an expiry close that is not stored) is excluded and
  counted by cause; it is never read as zero.
- An order that did not fill is not a lot, and a lot with no fill is not a lot.
- A lot the kill had already stopped the lane for still counts: the record is what happened, not what the lane would
  have wanted.
