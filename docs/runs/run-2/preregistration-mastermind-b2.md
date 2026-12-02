# Pre-registration: the Mastermind B2 records (version `b2-v1`)

Written 2026-12-01 for Mastermind B2 Task 16 (plan
`docs/superpowers/plans/2026-11-28-mastermind-b2-brief-and-authority.md`, rulings R-B2 to R-B7, R-C3, R-D1 to R-D6 and
the Section D entry rulings P1 to P5; spec `docs/superpowers/specs/2026-11-12-mastermind-design.md` §5.1, §7, §10.1,
§10.5, §11 and §16.0), and amended on 2026-12-02 by your rulings in section 9. The version string is `b2-v1`: `src/claude/eval/episodes.py::PREREG_B2` and the `plan_cap`
lever in `src/storage/claude_rungs.py` carry it, and a signed evidence report is valid only under the version it names.

These records are read by a person. Nothing here is an input to a gate, a weight or a size. A rung moves only by your
command, the live startup check, a breaker, or the demotion rules in section 11. "The code" means what runs today. Where
a rule is yours to apply and no code enforces it, this file says so.

## 1. Status

Committed before the first brief can run. The record window opens when you set `mastermind.enabled: true` and restart;
as shipped it is false, so no brief is written and there is no plan. Once the brief has been turned on, no metric,
control, bar or rule here changes: a change is a new version file committed before the new window's first episode. No
code enforces that: it is your rule.

## 2. What is measured

| Report (`python -m scripts.episode_report --lever`) | Episodes | Claude's pick | Can it lead to a grant? |
|---|---|---|---|
| `plan_cap` | `plan` | the plan's cap, on its own | Yes: rung R1 (sections 9 and 10) |
| `ease` | `blocked` | the evening brief's view of a lot Python blocked or trimmed: `sent` (keep it) or `deterministic` (ease it) | Never (D9) |
| `repair` | `repair` | the evening brief's view of a repair proposal: `take` or `skip` | No: proposals stay tap-only (P10) |

- **A `plan` episode** is one cash-secured put that automation was about to open (autonomy WHITELIST or FULL), once per
  contract and New York day, if the scan also put it in the verdict ledger. The menu is 0 to B contracts, B being the
  size the put had when automation last considered it that day, and the baseline is B. Claude's pick is B or the room
  the plan left, whichever is smaller. The room is the plan's cap for the name less the contracts of new puts already
  opened on that name that day. A `hold` item caps at its lot count (at most 20), `no_adds` and `reduce` cap at 0, and
  `add` has no cap, so its pick is B. The candidate review's own cut plays no part. The episode is recorded whether or
  not the plan was applied. Only the cap read when the put was queued counts: the second read at send time is logged,
  not scored.
- **A `blocked` episode** is one of the day's sizing actions other than Claude's own cuts, exactly as the sizing record
  holds them (this includes rows written for a limit that is switched off, saying what it would have refused). The brief
  written that evening gives the view; the next end-of-day run attaches it.
- **A `repair` episode** is one repair proposal. The end-of-day run builds the day's proposals after it records
  episodes, so each is recorded by the following run, which also attaches that evening's view.
- **The probability guardrail** is recorded and reported on its own (`python -m scripts.probability_report`) and is
  never a criterion for anything. Each brief asks up to 5 questions: does a name close at or above a level on the date 5
  sessions ahead. The level is half a standard deviation of that period below the close, at the stored implied
  volatility. The market's own probability (Black-Scholes N(d2)) is stored beside Claude's answer and never shown to it.
  Python settles each question at that date's closing price. The report gives the count, the Brier score, the skill
  against the market, the resolution and a five-bucket reliability table. The questions are to be removed at the Phase 4
  ruling if no lever reads them (nothing in the code removes them).
- **HP** is section 15.

## 3. The account mandate

Every report carries the period's mandate days (in, breach, unmeasured). Promotion is blocked while the P7 gate is shut,
and one thing that shuts it is a mandate breach in the last 20 sessions.

## 4. The lever metric

Unchanged from b1-v1: `(S − L95) / RU × 10,000`, in basis points per risk-unit-day, over the scored episodes (those
where Claude made a valid pick). `S` is the summed dollar value of a policy's picks. `L95` is the negated 5th percentile
(nearest rank) of that policy's per-day sums, floored at 0: its bad-day loss. `RU` is the summed risk-unit-days of the
baseline's item. A dollar of tail loss avoided counts as a dollar of income.

`blocked` and `repair` episodes carry no risk-unit-days, so for `ease` and `repair` this metric, the edges and the lower
bounds read "n/a". Those two reports give instead each policy's summed dollars under both valuations, and how often
Claude picked each item. These totals describe. They are never a bar.

## 5. The valuation rule

Unchanged from b1-v1. Values are dollars per episode. The rules valuation is primary; the expiry valuation is a check.
An episode waits until its value is known: a missing price or implied volatility is never read as zero.

- `plan` is valued as b1-v1 values an entry: item `k` is `k` times the value of one contract. Where the put traded and
  has ended, that is its realised value. Otherwise the rules valuation walks the daily closes, pricing with
  Black-Scholes at the entry implied volatility and exiting at the system's profit-take line or, for a leveraged ETF,
  its loss line; the expiry valuation is the premium less the value in the money at expiry.
- `blocked`: `sent` is $0. `deterministic` is the sizing record's stored value of the contracts held back (for a
  guaranteed floor lot the record values the lot let through, and the report counts it as stored).
- `repair`: `take` is the proposal's stored shadow value, re-marked each end-of-day run and the same under both
  valuations. `skip` is $0.

## 6. Baselines and controls

Each is valued by the same rule.

- `plan_cap`, four controls. **Baseline:** B. **Matched placebo:** Claude's average kept share of B, applied to every B
  (this is the "random cut" the plan must beat). **Dumb rule** (`same_bet_halve`): half of B, rounded down, when the
  name was already held, or the name is tech-linked and a put on another tech-linked name was sold that day; otherwise
  B. **Always-skip:** 0.
- `ease`: the baseline, the dumb rule and always-skip are all `sent`. The matched placebo departs from the baseline as
  often as Claude did.
- `repair`: the baseline and the dumb rule are `take`, always-skip is `skip`, the matched placebo as for `ease`.

## 7. Clustering and inference

A cluster bootstrap by New York day: 2,000 resamples, seed 20261120. The lower bound is the 5th percentile of Claude's
edge over a control. For `plan_cap` it must be above 0 against all four controls: the bar is the controls, not zero.

## 8. Sample and coverage

For `plan_cap`:

- at least 100 scored episodes in one window;
- at least 60 sessions of record. A session counts when it is in the report's period, is on or after the first session a
  brief was run for, and has at least one put in the plan's log;
- a down stretch and an up or calm stretch, each of at least 10 sessions. A session is "down" when the 50/50 SPY and QQQ
  benchmark's return over the 20 sessions before it is −3% or worse, "up" at +3% or better, otherwise "calm".

## 9. Bars by class

`plan_cap` can only reduce risk. Its report says `bars_met: true` only when every bar below holds (spec §5.1, R-D6):

| Bar in the report | Meaning |
|---|---|
| `episodes_ge_100` | the episode count of section 8 |
| `lower_gt_0_vs_baseline`, `..._placebo`, `..._dumb`, `..._skip` | section 7 |
| `expiry_sign_agrees` | each edge has the same sign, and not zero, under both valuations |
| `down_leg_ge_10`, `up_or_calm_leg_ge_10` | the market stretches of section 8 |
| `one_window` | section 12 |
| `sessions_ge_60` | the session count of section 8 |
| `binds_where_review_did_not` | on at least 10 puts over at least 5 different days, the plan's cap was below what the review alone allowed, and there was no review or the review kept the full size. A put counts once a day. A put the review cut at all does not count, even where the plan's cap was lower still |
| `claim_audit_4_recent_weeks` | the claim audit of section 14: enough passing weeks, recent enough on the day the report is built |

After the bars comes your own judgment of the report. `ease` and `repair` have no bars and can never read as met.

Your rulings of 2026-12-02 changed two of these bars before the window opened. The spec's second route to the binding
bar, the holdout showing the reviewer ignoring the plan, is removed: as first built it passed whenever the first route
failed, even in a record where the cap never took a contract. The first route needed one put and now needs the numbers
above, which are a judgment, not the result of a simulation. The claim audit must now be recent.

## 10. Promotion

`plan_cap` moves from R0 to R1 only by your commands (`python -m scripts.claude_rungs sign-off`, then `promote`).
Promotion is refused unless all of these hold:

- the P7 gate is open (it always reads shut in a live process);
- the signed report file is unchanged since you signed it, is the `plan_cap` report under `b2-v1`, names the current
  window and says `bars_met: true`;
- in live, `claude_cut.apply_live` is `true`.

`automation.paper_skip_promotion_gate` never applies. Signing does not rebuild the report or read the claim audit
again, and the audit's age is judged on the day the report was built: build the report when you are about to sign.

At R1 the plan's cap becomes a second input to the existing cut: the smallest of Python's size, the review's cut and the
plan's cap. It applies only while the `cut` rung is also above R0, only to cash-secured puts that automation opens, only
downward, and under the cut's own settings (`apply_in_paper`, `apply_live` and the daily breaker: once at least 4 puts
have been cut to zero in a day and they are more than 50% of the puts counted that day, further cuts are recorded and
not applied).

## 11. Demotion

b1-v1's rules apply to `plan_cap` (its section 11 holds the simulation behind them):

- **Statistical:** demoted when P(mean effect < 0) is above 0.95 over at least 20 clusters, counting the episodes where
  the plan's pick was below B, from the start of Run 2. Checked at each end-of-day run while the rung is above R0.
- **Tail:** one applied decision that lost more than `claude.rungs.tail_demotion_usd` ($2,500) against the baseline
  demotes at once. "Applied" means the plan's cap lowered what was queued below what the review alone allowed.
- **Breakers** demote only levers that can add risk; `plan_cap` cannot.
- Demoting `cut` also stops the plan's cap. Demoting `plan_cap` leaves the review's cut alone.
- A live process demotes `plan_cap` at startup unless the signed report still matches the current window and
  `claude_cut.apply_live` is `true`.
- Demotion is never blocked. Promoting again needs a fresh record. No code enforces that last part: a report signed
  earlier is still accepted while it names the current window, so sign a new one.

Limits of the code, yours to watch:

1. A cut made first at send time (a plan amended after the put was queued) is not in the episode, so the tail rule
   cannot see what it cost.
2. A new window (section 12) does not demote a granted rung in paper. Demote it by hand if the brief changes.
3. The two rules above read every episode since Run 2 began, all windows together, so a rung promoted again can be
   demoted again by an old episode.
4. The `cut` lever's record counts a review's cut as applied whenever the put was sent below Python's size, even when
   the plan's cap is what set that size.

## 12. Windows

A window is the model, effort, prompt hash and context version stamped on the brief that wrote the item, plus `b2-v1`.
An answer from the fallback model (`mastermind.degrade_model`) is a window of its own. A report whose scored episodes
span two windows meets no bar. Not everything starts a new window:

- the model is recorded as configured (`opus` is an alias): if the alias moves to a newer model, the window stays;
- the prompt hash covers only the brief's prompt file and the context version only the fact blocks, so a change
  elsewhere in the Mastermind's code (which names it asks about, how it checks a reply) is not seen;
- nor is a change to `mastermind.holdout_pct`, `mastermind.max_new_lots` or the cut's settings: leave them as they are
  while the record runs.

The candidate reviewer's window (b1-v1, lever `cut`) is separate: adding the plan to its prompt started a new one.

## 13. Missing data

The report counts the missing episodes by cause, among those whose value is known. An invalid answer, or one the local
model wrote, is missing and never a pick. The causes (those of b1-v1 section 13 and of the plan's ruling R-C3 that can
arise here, with three of B2's own):

- `plan`: `paused` (the put was held back while an amendment was awaited), `omitted` (the day had a plan with nothing on
  the name), or, on a day with no plan, why the brief produced none: `timeout`, `cli_error`, `bad_envelope`,
  `cli_missing`, `usage_limit`, `parse`, `oversize`, `budget`, `error`, and `no_plan` when no cause was recorded.
- `blocked` and `repair`: `not_asked` (not on a brief's menu: the covered-call floor, a row made after the brief ran, a
  proposal already answered, and any day before the Mastermind first ran), `omitted` (shown, not answered), the brief's
  cause as above, or `no_plan`.

## 14. The holdout and the claim audit

**The holdout (R-D1).** A full scan's reviewer is shown today's plan unless the scan falls in the 25% held out
(`mastermind.holdout_pct`; the scan's own id decides, by its SHA-256). The local model is never shown it. A stored
review is reused only by a scan that would show the same plan, or hold the same plan out. `/scan TICKER` is never shown
the plan.

**The holdout figures (to read; no bar uses them).** For the puts the plan restricted (room below B) whose Claude
review recorded whether the plan was shown, the report prints, for the group shown the plan and the group held out, how
many puts there were, how many the review cut and that share. The figures say whether the review cut at all, not how
deep, so two groups reading the same do not show that the reviewer ignored the plan.

**The claim audit.** b1-v1's rule: two reviews a week are judged claim by claim; a week passes with at least 8 factual
claims judged, none hallucinated, and overstated plus understated at most 10%. The bar needs 4 consecutive passing
weeks, counted back from the newest answered week, and the newest of them must have ended (on its Sunday) no more than
21 days before the day the report is built, New York date. The audit samples the candidate and roll reviews, not the
Mastermind's briefs.

## 15. HP

Filled by Mastermind B2 Task 24 on 2026-12-02, before HP's first send (spec §10.7, §11.11, §11.12; plan rulings R-G4, R-G8
and R-G9). The code is `src/hedge/hp_record.py` and `scripts/hp_report.py`. They are read by a person and by HP's own
breaker, and by nothing else: no gate, weight or size reads them. HP spends one fixed unit, 0.1% of NLV0, of a small
paper budget on an index put when Claude names a letter of Python's menu; at most 3 units are banked, one a session,
3 open at cost and 12 in any 365 days. Python sets the size, sends, gates twice and sells. HP applies only while the P7
gate is open; until then each letter is recorded and valued in shadow, as the same record without the fills (D29).

- **What is one observation.** A decision whose status is `sent` (a letter Python sent) or `shadow` (a letter that would
  have been sent but for the shut P7 gate, HP's own record-only state or an account breaker, and for no other reason). A
  letter that also failed a unit, pace, cap or band rule is `refused`, because a real HP would not have bought it, and is
  not valued. A letter of `N` is a `no_buy` and is counted. While the gate is shut or HP is record-only (and HP was
  started), each `shadow` decision is a virtual buy: it spends a banked unit, counts toward the session's pace and the
  365-day cap, and its cost (the stored debit times the multiplier times the contracts) stays open against the open-cost
  cap until its item is 21 days from expiry, so a second letter on a day a real HP would have had no unit is `refused`
  and not `shadow`. With the gate open and HP active only real orders count, and virtual units never reduce the real
  bank. A buy never spends more than one unit: Python's chase stops at the price at which the contracts cost one unit.
- **Primary: net profit or loss per unit spent.** One unit is the day's `unit_usd`. The position is entered at the
  re-quoted mid plus the measured half-spread of each leg (taken from the menu's capture), and sold under Python's rule at
  the first session at or under 21 days to expiry, at the mid less each leg's half-spread (the longs at the bid, the shorts
  at the ask). The value at expiry (the intrinsic value at the last captured spot) is printed beside it. Every figure is
  valued on the captured mid of the same contract, a leg of a stored HP menu counting as a capture of that contract on the
  menu's session (HP's menu quotes are not stored with the bridge's); a contract not captured on a session reads
  Black-Scholes at its last captured (or menu) implied volatility and that session's captured spot, labelled
  `bs_fallback`. The stored implied-volatility
  history is never read. A position with no measured exit is open: it is counted and valued nowhere.
- **Controls, all at equal spend, on the same instrument and menu.**
  1. The schedule: one unit on the first session with a menu on or after each accrual day (the start day and every 30
     days), the default item. The default item is the one with the best minimum, over the five scenarios of the hedge
     menu, of the payoff per premium dollar, ties to the lower cost and then the letter.
  2. Random timing: for each VIX state (below 15, 15 to 25, 25 or more), the same number of buys as Claude made in that
     state with a measured exit, on sessions drawn at random from those of that state on which a unit was banked,
     valued (a) as Claude's item mix (the item of the same kind, the same tenor band, short or long, and the same
     long-delta band, near or far, on the drawn session's menu) and (b) as the default item. A drawn session whose menu
     has no such item, or whose position has no measured exit, adds zero. 1,000 draws, seed 20261128. Claude's
     percentile among the draws is reported for each state.
  3. No hedge: zero.
  4. The block counterfactual: the record with every buy made at VIX 25 or more removed.
- **Down stretches.** For each stretch in which the index was at least one 60-session standard deviation below its
  60-session high: HP's profit or loss at the stretch's low and at exit, as a share of the book's loss in that stretch
  (spec §11.11), over the buys sent. A figure that is not measured prints a dash; with no sent position the report says
  so.
- **The state split,** beside the S&P figures of spec §11.12 (payoff per premium dollar 0.43 below VIX 15, 0.70 from 15
  to 25, 0.20 at 25 or more), is the primary figure by VIX state with the number of buys in each.
- **C1.** Each `add` stance of the brief is valued as its letter, as one unit on the menu's session, against none; `hold`
  and `cash_in` are counted and not scored, until a bridge runs. It is a record: nothing sends from it.
- **The breaker.** HP drops to record-only, with a human reset (`python -m scripts.hp reset`), on any of: a cumulative
  realised and marked loss of the buys sent, counted from the start or the last reset (the window), since the start or
  the last reset of 6 units; HP's own series (its `sent` and `shadow` decisions, the series the controls compare) trailing
  the schedule control (counted over the same window) by 4 units over any rolling 6 months, a cost stop that will fire on
  noise as well as on bad timing; or any account breaker, a breaker halt or the slow breaker. A reset is the operator's
  ruling to continue: it opens a new window on the reset day, so the loss that tripped the breaker does not trip it again
  and a fresh loss of 6 units does. The record keeps valuing what Claude names while HP is record-only.
- **What a year can show.** Cost, the state mix, execution against mid and gross failures, and nothing more: a timing
  claim needs decades of down stretches (spec §11.6). The review is twelve months after the first buy, or on the breaker
  for loss or trailing, and rules continue or stop. It is a judgment on cost and behaviour, not a test of skill.
- Nothing in this record promotes HP to live. Live is refused by the gate (`hedge_claude_live`) whatever this record says.
