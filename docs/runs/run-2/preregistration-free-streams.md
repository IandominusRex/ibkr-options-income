# Pre-registration: the two free streams (Run 2 foundations, Task 28)

Written 2026-11-19, **before any score was computed**, and committed with the code that computes
them (`src/reporting/free_streams.py`, `scripts/score_spreads_plans.py`,
`scripts/score_news_verdicts.py`). Source: Mastermind spec §10.8 (the free streams), §11.9 (score
what already exists) and §11.13; plan rulings R-F5 and R-28a to R-28d. Nothing here is an input to a
gate, a weight or a size: both streams are human-read smoke tests that cost no new Claude call.

## Expected result

**No edge.** Both streams are expected to read as indistinguishable from their base rates. A
result that looks like an edge on a small sample is not evidence: every figure is printed with its
count of days or clusters beside it, and neither stream can lead to an order path or a rung. A
passing result would only be a reason to write a separate spec.

## Stream 1: the spreads plan's bias

**Hypothesis.** The daily spreads plan's `bias` (`bullish` / `bearish`; `neutral` makes no
directional claim) predicts the sign of SPY's open-to-close return better than the base rate.

- **Score.** A `bullish` plan hits when SPY closed above its open, a `bearish` plan when it closed
  below; an unchanged day is a miss for either. **Base rate** = the accuracy of always calling the
  majority direction over the same scored days: `max(up days, down days) / scored days`.
  `neutral` plans are counted and not scored.
- **Skip conditions.** A skip condition that parses as `SPY ... below|above <level>` (the text names
  SPY, the level is between 100 and 2000) is scored against the day's low (`below`) or high
  (`above`): it **fired** when the day's low was under (or the high over) the level, and **held**
  when it fired and SPY closed on the far side of the level. Everything else is counted
  `unscorable`.
- **Window.** Every stored, non-failed plan to date, then forward as plans are written. SPY's bars
  are the unadjusted `price_history` rows (open, high, low, close).
- **Clustering.** One plan is written per session, so one cluster is one ET day.
- **Exclusions.** A plan with `failed = 1`, and a plan written by the local model (its `model` starts
  `ollama:`), count as **missing**: reported in the count of missing plans, never scored.

## Stream 2: the news verdicts

**Hypothesis.** A post whose explanation says `overreaction_likely` marks a move that reverses, and
buying those drops beats the deterministic rule "buy any one-day drop of 7% or more at that close"
at +1, +3 and +5 sessions; it also beats the `unclear` large movers.

- **Score.** Each post with an `overreaction_likely`, `further_downside_likely`,
  `further_upside_likely` or `unclear` verdict on a ticker with stored closes is scored at +1, +3 and
  +5 **sessions** after its **event day**. The entry is the event day's close; the event day is the
  ET date of the post when it was made at or after 09:30 ET (the day's bar must exist), else the
  previous session. The return at +k is `close(+k) / close(event day) - 1`; a session with no bar yet
  is not scored (it is a gap, never zero). An `overreaction_likely` verdict is scored as a **fade**
  (a long after a drop, a short after a rise); `further_*_likely` as the continuation it names.
- **The rule's population.** Every stored (symbol, day) in the same window whose one-day close-to-close
  move was -7% or worse, bought at that close and held +1, +3, +5 sessions. This is the blanket rule
  the verdict is meant to beat; the comparison is the difference of cluster means.
- **Window.** Posts from this note's commit date (2026-11-19) forward are the pre-registered test.
  The 13 earlier `overreaction_likely` ticker calls (and any other verdict post before that date) are
  reported **separately as a smoke test** and never pooled with the forward window.
- **Clustering.** By event day: two posts on one event day are one cluster, and every rate and mean
  is the mean of the cluster means. The count of clusters is printed beside every figure.
- **Exclusions.** A post with no stored closes for its ticker, or none around its event day, is
  counted unscorable and left out.

## What changes after this note

Nothing automatic. The scripts print a summary and write `data/reports/free_streams_<date>.md`; the
operator reads it. Any move from "smoke test" to an order path or a rung needs its own spec and the
bars in Mastermind §11.13 (at least 250 ideas and 120 market-day clusters).
