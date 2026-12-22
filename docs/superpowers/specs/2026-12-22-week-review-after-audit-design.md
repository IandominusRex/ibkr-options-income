# Week review after the audit fixes (2026-12-15 to 2026-12-22)

**Date:** 2026-12-22 · **Code:** `main` at `2df2f6a9` (audit fixes A-K merged, restarted 2026-12-16 16:53 local) ·
**Status:** findings and designs. Two operator rulings were applied on 2026-12-22 (spreads paused; universe purged): see §9. Evidence was gathered read-only (SQLite
`mode=ro`, logs, config) by four investigations; their full notes, with the queries, are in the session scratchpad
(`findings_1_wheel.md`, `findings_2_universe.md`, `findings_3_mastermind.md`, `findings_4_spreads.md`). Headline
numbers below were re-checked against the databases.

> **Short answers**
> 1. **The audit fixes hold.** Nothing broke in five sessions on the new code. Five live checks are still owed because
>    the paths they cover never fired (§1).
> 2. **Few trades is not a budget problem.** About 99% of the $594.9k account is cash. The S10 shock uses 0.4% of a
>    15% limit. The binding constraint is the volatility-edge gate: implied vol is 0.4-0.9x realised vol after the
>    November selloff and whipsaw, so almost every put prices below its HV30 fair value. The premium trial is the only
>    thing opening puts (1 lot a day). This is a strategy decision for you, not a bug (§2, decisions D1-D3).
> 3. **Universe recommendations are empty because the market is.** The 18 Dec scan ran cleanly and found 0 ADD and 10
>    WATCH. The 11 Dec run was lost to an IBKR outage and never retried. The scanner also ignores
>    `config/universe_archive.yaml`. Adding names would not raise the trade count (§3).
> 4. **The Mastermind builds correctly since 12-16** (6 of 6 briefs on Claude CLI/Opus, grounding clean). It lost 3
>    plan days earlier in December. It has a false "stale regime" flag in every brief and an amendment-spawn storm
>    still in code. It adds no measurable value yet, and its promotion bars cannot be reached before roughly April-May
>    2027 (§4).
> 5. **Daily credit spreads have no edge.** The baseline book is −$5,508 over 37 trades: 46% wins against an
>    ~80% break-even, mean −$15.6 per contract with a bootstrap 95% CI of [−23.8, −7.0], and negative even at zero
>    cost. Claude's picker skips almost everything for the same reason. **Recommendation: pause it now.** Revive it
>    only on a passing multi-year backtest (§5).

---

## 1. The audit fixes: what was verified live

Window: ET sessions 12-15 (old code), 12-16, 12-17, 12-18, 12-21 (audit code). 12-22's session opens tonight.

| Section | Live evidence since 12-16 | Verdict |
|---|---|---|
| A broker-confirmed order state | 3 live cancels (orders 355, 357, 358) ended `Cancelled` with no lookup warnings; no `cancel not confirmed`, no `Stale-row resolution` | Holds; refused-modify path **not exercised** |
| B breaker sees closes; partial close | BAC 45.5P x7 closed in 3 executions, booked once (order 364); no spurious breaker | Holds |
| C order loop, halt, CC/share-sale race | 15 orders processed, no self-lock, no halt | Holds |
| D bounded awaits, overdue steps | One EOD IV timeout, "retry pass recovered 1/1" (12-22 05:16); no `Intraday step overdue` | Partly seen; silent-Gateway case **not exercised** |
| E/F prompt truth, cut breaker by name | `reviewed_names` live (MSFT, NVDA 12-21); reviews describe trial lots as trial lots | Holds |
| G IV like-with-like | Largest live/stored IV ratio 1.27; the x1.50 band never fired | Holds |
| H news failures | No FOMC in window | **Not exercised** |
| I EOD catch-up, brief retry, watchdog | EOD and brief ran every trading day; watchdog caught the 12-21 Gateway outage | Holds; brief retry has **not met a real kill** |
| J logs, backups, ledger time | Per-process logs; "Backed up 5 of 5 stores" every EOD; live `Fill.time` within 0.1 s of `fills.filled_at` | Holds; Flex correction stalled (token expired, §6) |

M-1, M-2 and M-3 (known, unfixed) did not bite: there were no recovered closes, halts or breaker alerts. All 15 reviews went
through the Claude CLI with zero Ollama fallbacks.

**Still owed (first time each path fires):** `reqOpenOrdersAsync` on a refused modify; spreads `modify_rejected_live`
across a restart (moot if spreads is paused, §5); bounded timeouts against a silent Gateway; whether `reqExecutions`
returns only the current day; FOMC polling (next FOMC); a killed Mastermind brief being retried.

---

## 2. The wheel: why so few trades

### 2.1 The week

- **Opens filled:** 6, all 1 contract: HOOD 61P, QQQ 610P, SOFI 11P, PLTR 180P, NVDA 125P, NVDA 135P. Five were premium-trial lots.
- **Closes:** 7, all profit-takes, about +$1,170 realised.
- **December to date:** about +$1.24k against the $10k/month income target.
- **Opening orders:** 15 sent. 6 filled, 8 cancelled unfilled, and 1 rejected at send (MSFT 430P, delta drift).
- **Account (NLV):** $592.4k to $594.9k (+0.42%). Since the Run 2 boundary it is +1.02%, against +1.88% for the
  50/50 SPY/QQQ benchmark.
- **Cash and collateral:** cash $589k (99%). CSP collateral is $13.5k (2.3%), one NVDA 135P.
- **Gates and regime:** the P7 gate has been open since 12-09 and the mandate is "in". The regime moved from crisis
  (12-11 to 12-15) to stressed (12-16) to cautious (since 12-17).

### 2.2 The funnel (names per ET day)

| Day | Names scanned | Reached the risk gate | Passed | Sent | Filled |
|---|---|---|---|---|---|
| 12-15 | 23 | 9 | 2 | 6 | 1 |
| 12-16 | 23 | 14 | 3 | 5 | 2 |
| 12-17 | 24 | 16 | 1 | 1 | 1 |
| 12-18 | 23 | 19 | 1 | 1 | 1 |
| 12-21 | 25 | 19 | 2 | 2 | 1 |

- **Generator stage:** every name fails `premium_below_fair_value` here, 9-13k contract-level rejects a day.
- **Risk gate:** 14-19 names a day fail `premium_below_fair_value` or `iv_rv_below_minimum`. `iv_rank_below_minimum`
  takes 9-12 names on 12-18 and 12-21. The regime limits bit only from 12-14 to 12-16.
- **Premium trial:** `premium_trial_limit` turns away 11-18 names a day that would qualify as trial lots.
- **Claude:** it answered "sell" 15 of 15 times and cut size twice (SOFI 3→1). Claude is not the limiter.

### 2.3 Is the budget too conservative? No.

| Limit | In use | Allowed |
|---|---|---|
| S10_gross shock | 0.4% of NLV (peak 1.7%) | 15% |
| U_ew | 0.03 | 1.25 |
| Cautious-regime CSP cap | ~$13.5k | ~$330k |
| Premium-trial collateral | ~2.3% | 15% |

Relaxing any of these changes nothing. The binding gates, in order, are:

1. **`premium_below_fair_value`** (Black-Scholes at HV30 plus `ideal_zone.min_credit_edge_pct: 10`) and
   **`iv_rv_below_minimum`** (`iv.min_iv_rv_ratio: 1.05`). Median premium is 0.55-0.59 of fair value on 12-17, 12-18
   and 12-21. IV/HV30 is about 0.62 for SPY and QQQ and 0.72 for NVDA.
2. **`premium_trial.max_new_per_day: 1`** with `contracts: 1`.
3. **`iv.min_iv_rank: 30`.**
4. **Fills:** 6 of 15 opening orders filled at mid.

**Why the edge gate is shut.** The November moves were real. IBKR's own SPY quotes in `gex_maps` show 690.55 on
11-20, and NVDA moved −14% then +31% over 11-20 and 11-23. The 12-10 (−2.9%) and 12-17 (+3.3%) days came after.
Realised vol over 20-30 days is therefore high, and implied vol has fallen below it: the market is pricing calm
ahead. By the system's own thesis, selling a put now sells insurance below its realised cost.

**When it eases.** The put-day "when this may ease" hint models only the single largest day, so it is optimistic.
With 12-10 and 12-17 in the window, HV20 stays loaded to about 19 Jan and HV30 to about 2 Feb. Expect one or two
opens a day until mid-to-late January unless implied vol rises.

**The real cost is the mandate.** At 99% cash, beta is about 0, so Run 2 lags a 50/50 index in any rebound (+6.1% in
the benchmark this week). This is the consequence of the edge gate and the mandate pulling in different directions,
and it is yours to rule on (D3).

### 2.4 Decisions for you

- **D1. The volatility-edge gate.** Options:
  - **(a) Keep it as is and accept the drought until late January.** Recommended for now.
  - **(b) Commission a replay** comparing HV30 with a less backward-looking realised-vol estimate for the gate
    (EWMA, or the median of HV10, HV30 and HV60). Change nothing until the replay shows the alternative would not have
    admitted Run 1's losing puts. A gate change is a Rules Engine change: it needs its own ruling and tests.
  - **Not recommended:** lowering `min_iv_rv_ratio` or `min_credit_edge_pct` by hand on this sample.
- **D2. The premium trial.**
  - **Do not raise `max_new_per_day` yet.** Every trial lot sells vol at IV/RV 0.39-0.9, and 6 of 6 wins came during
    a +6% rebound, which proves nothing.
  - **Improve lot quality instead (W-3).** Judge the trial at 30 or more closed lots before raising any cap.
- **D3. Idle cash and the mandate.** Options:
  - **(a)** Accept the lag while the gate is shut.
  - **(b)** Consider the existing gated `index_1x` envelope switch, or a cash-equivalent, for idle cash, as its own
    ruling under the envelope's rules.
  - This spec takes no position beyond pointing out the conflict.

---

## 3. Universe recommendations

### 3.1 The runs

| Slot (Fri) | What happened |
|---|---|
| 4 Dec | Ran late on 9 Dec after a launcher restart, market closed; 0 names checked (`community-2026-12-08.md`) |
| 11 Dec | **Lost.** Started 26 min late during the 00:58-02:29 local IBKR outage, killed at the 30-min timeout (`logs/launchd-supervisor.log:2516-2517`). The slot is marked used at spawn, so there was no retry (`scripts/start.py:844,854`) |
| 18 Dec | Clean, 3m26s, one Claude call (~$0.03). 523 pool → 479 price-pass → 60 option-checked → 10 to Claude → **0 ADD, 10 WATCH, 50 SKIP** |
| Next | 25 Dec is a holiday; by `_community_due` the next run fires Mon 28 Dec. The web page will still show 25 Dec (`src/api/routers/community.py:66`), which is cosmetic |

**The 18 Dec result.**

- **WATCH:** TSLA, IWM, TSM, IBIT, NFLX, XOM, C, NXPI, BA, APH. Nine are WATCH only because IV/RV is 0.48-1.01,
  the same gate as §2.
- **SKIP:** 48 of 59 readable names had a bid-ask spread over 10%.
- **Grounding:** Claude's reasons matched the facts, with no duplicates and no current universe names.
- **Forum leg:** effectively dead. Reddit and Bluesky have no credentials, and the 8 feed posts produced no name.
- **Only sensible add:** XOM (energy diversifier, about 2.5% of NLV a contract). C duplicates BAC; TSLA, IBIT, TSM,
  NXPI and BA are high-vol or tech-correlated.

### 3.2 Defects

| Id | Severity | Defect | Where |
|---|---|---|---|
| U-1 | High | The scan ignores `config/universe_archive.yaml`: 16 of 60 option checks were archived names, including TSLA and IWM. Nothing under `src/` or `scripts/` reads the file | `src/community/runner.py:271`, `src/community/book.py:54` |
| U-2 | Medium | A killed scan burns its slot with no retry; no Yahoo timeout and no per-step log, so a hang is invisible | `scripts/start.py:844,854`; `src/community/` |
| U-3 | Medium | The option check reads one strike on the weekly nearest 21 DTE, never the monthly, which biases against names with thin weeklies | `src/community/metrics.py:104` |
| U-4 | Medium | The universe-review liquidity flag reads the `candidates` table, which holds only rows that already passed the spread gate, so every name reads "unmeasured". It should read `risk_verdicts.liquidity`. The report has never been run | `src/reporting/universe_review.py:218-226` |
| U-5 | Low | "ADD" ignores IV rank and the fair-value gate, the gates that actually reject wheel candidates, so an ADD overstates tradability | `src/community/` |

### 3.3 The current universe

- **Never reached the risk gate in six weeks of verdicts:** MAGS, HACK, SOXL, V.
- **Zero usable strikes:** SMH, SOXX, IGV, VST.
- **Reach the gate but never pass:** AVGO, NBIS, BE, GOOGL, RKLB, RGTI, HIMS.
- **Concentration:** 12 of 20 `actively_wheeling` names are tech-linked, and there is no staples, health or energy
  anchor.
- **Changes:** `universe.yaml` was last changed 18 Nov, and `universe_overrides` is empty.

**Decision D4 (yours):**

- **Prune** MAGS, HACK, V, SOXL, SOXX, IGV and SMH, which cost scan time and never trade.
- **Consider** XOM as a diversifier once the IV/RV regime normalises.
- **Do not add names to chase trade count:** breadth is not the limiter (10-19 names reach the gate daily).

---

## 4. The Mastermind

### 4.1 Run record (plan day = the session the plan is for)

| Plan day | Brief | 08:45 ET check | Amendments |
|---|---|---|---|
| 12-08, 12-09 | ok (29-30 s) | 0 flags | 1, 0 |
| 12-10 | ok | 1 flag | 2 ok, **plus 22 empty "missing/budget" spawns at 5-min intervals** |
| **12-11** | **no plan**: run killed during the IBKR outage, no `mm_briefs` row | ok, 29 min late | none |
| **12-14** | **no plan**: run killed | ok | none |
| **12-15** | **no plan**: `usage_limit` after 1.8 s (the 17-agent audit used the quota) | ok | none |
| 12-16 to 12-22 | 6 of 6 ok on Claude CLI (Opus, high effort), 24-57 s | ran; 12-17 had 11 flags → 1 paid amendment | 3 in total |

- **Cost:** about $3 notional since 12-08, 8.5% of context tokens. The Mastermind never used Ollama, and HP is off.
- **Plan quality:** all numbers in 20 stored theses are grounded. Stances track the regime (`no_adds` in stress,
  `hold` at 1 lot as it eased).
- **Reach:** plans do reach the reviewer's `=== PLAN ===` block. The 13 plan-shown and 7 held-out reviews show no
  difference.
- **`plan_cap`:** at R0 it would have bitten only twice (both NVDA, 12-18 and 12-21). Lots are mostly 1 contract
  already, so a hold-at-1 cap rarely binds.

### 4.2 Defects

| Id | Severity | Defect | Where |
|---|---|---|---|
| MM-1 | Medium | **False "regime record (stale)" in every post-close brief.** The check compares the record's `as_of` (refreshed 15:45 ET) with the 16:00 close, so a brief built after the close always calls it stale. The model writes this into its thesis, and the reviewer sees it | `src/analytics/market_state.py:305-308` |
| MM-2 | Medium | A budget-exhausted amendment run is closed `missing` without consuming its trigger, and the launcher polls every 5 min: 22 empty spawns on 12-10. It spends no tokens but can recur on any volatile day | `src/mastermind/amend.py:78-80`, `scripts/start.py:607-631` |
| MM-3 | Medium | No timeout on fact-building, only the CLI's 420 s; `logs/mastermind.log` holds only usage lines, so a hang leaves no trace of where it hung (12-11, 12-14) | `src/mastermind/brief.py:103` |
| MM-4 | Low | Briefs attach an SPY level as the falsifier for many `no_adds` name items: 8 of 15 on 12-22. One SPY move then flags many items and pays for an amendment (12-17) | brief prompt / validator |
| MM-5 | Low | Episodes for 12-10 and 12-11 were never recorded; the EOD catch-up looks forward only. They hold 7 of the 11 recorded cut rows | `src/claude/eval/episodes.py` / EOD catch-up |
| MM-6 | Info | `claim_audit_samples` and `claim_audit_items` are empty: the blinded claim audit, a human step and B2's longest-lead bar, has never been started | `python -m scripts.claim_audit sample --week 2026-W51` |

### 4.3 Can the measurement ever conclude?

Three measurement windows have opened in three weeks (context versions `699ad37b62e4`, `6b6b38d8a7e7`,
`111cb790b122`). Estimates below assume no further reset.

| Lever | Bar | Current window | Earliest |
|---|---|---|---|
| `cut` | 100 scored episodes; at least 10 down and 10 up/calm sessions | 9 episodes over 4 sessions; 9 down, 2 up | about April 2027, with expiry lag |
| `cut` demotion | 20 clusters of departures | about 1 departure-session in 4 | about mid-April 2027 |
| `plan_cap` | 60 sessions; at least 10 binding puts over at least 5 days; 4 passing audit weeks | 2 binding puts | about late April 2027 at best |

- **Edge so far:** `plan_cap` is −175 bps against the baseline on 3 scored clusters. `cut` is +12 bps (lower bound
  −61) on 7 episodes.
- **Power:** with 1-lot puts and rare departures, the bars may never clear.
- **The cut's record so far:** 6 of 8 resolved cuts withheld a winning put, about $620 of premium forgone.

**Decision D5 (yours).** Options:

- **(a) Keep it as cheap, record-only context.** Fix MM-1 and MM-2 *now*, because the fix resets the window anyway,
  then freeze the fact blocks and prompt for the rest of the window. Recommended.
- **(b) Stop the Opus brief and amendments** until the book trades enough to measure.

Either way, start the claim audit if you keep it.

---

## 5. Daily credit spreads

### 5.1 Performance (`data/spreads.db`, re-checked)

| Book | Trades | Wins | Net P&L | Last trade |
|---|---|---|---|---|
| Baseline (simulated deterministic pick) | 37 | 17 (46%) | **−$5,507.80** | 2026-12-21 |
| Paper (Claude-picked, real paper fills) | 3 | 3 | +$647.20 | 2026-11-10 |

- **Since 11-18 the book has been shadow-only:** the `spreads_paper` switch has been off since the Run 2 boundary,
  and it can only turn on with a passing ThetaData backtest, which has never run.
- **Exits:**

  | Exit | Trades | P&L |
  |---|---|---|
  | Stop-loss | 19 | −$6,799 |
  | Profit-take | 18 | +$1,291 |

  Stops fire a median 13 minutes after entry, at 2.1-2.6 times the credit.
- **Per contract:** average win +$6.3 and average loss −$34.2, so the break-even win rate is about 84%. The observed
  rate is 46%.
- **Splits:** puts are −$5,709 over 28 trades, calls +$201 over 9. The second trade of a day lost −$3,061 over 12. The
  week of 16 Nov (10 trades, 0 wins) is 87% of the loss.
- **Statistics:**
  - Mean −$15.6 per contract (t = −4.25), with a day-clustered bootstrap 95% CI of [−23.8, −7.0].
  - At zero cost it is still −$5.0 per contract, so there is no gross edge.
  - Excluding the selloff week it is −$6.2 (t = −1.8).
- **Claude's picker:** it skipped 46 of 50 menus (33 of 33 since 11-18), mostly citing cost and break-even. The
  baseline trades it skipped lost about $595 per contract (Fisher p = 0.095: suggestive, not proven).
- **Caveats:** small sample, one correction regime, correlated trades and simulated baseline fills. None of them makes
  a positive edge plausible.

### 5.2 The reference (OPG)

- **What the reference is:** opgtradingservice.com is a newsletter for a discretionary 0DTE SPX/SPY service. It
  claims about 95% wins (83 of 87), self-reported and counted by trade, not dollars.
- **What it doesn't show:** strikes, sizes, dollar P&L or a risk disclosure.
- **Its style:** entries near the top of the opening range, exits minutes later, and a "live market read" of dealer
  gamma.
- **What we copied:** this repo's plan records that its journal showed 68-131% of the account at risk per trade. We
  copied only the entry trigger and kept mechanical exits at 1x expected move (~0.07 delta).
- **What can't be copied:** the discretionary read and the sizing.
- **The headline number:** a 95% win rate with tiny wins is not an edge. Our own structure needs 74-84% wins just to
  break even.

### 5.3 Recommendation (D6, yours)

**Pause now:** set `enabled: false` in the private `config/spreads.yaml`, then `./ibkr restart`. It is reversible and
the code stays.

- **What pausing frees:**
  - clientId 30;
  - 30 market-data lines;
  - about 10% of Claude calls;
  - SPY, SPX and XSP stay reserved from the wheel (`book_underlyings`).
- **Side effect:** the same service captures SPXW wing quotes for risk-envelope decision E3. Pausing leaves E3
  undecidable, and the default (stay on SPY) stands.
- **Revival rule:**
  1. `python -m scripts.spreads_backtest --start 2023-01-03 --end <last> --report` on ThetaData, at least 3 years
     including 2022.
  2. Revive only on a PASS: bootstrap 5th percentile above 0, and the worst 20 sessions no worse than −2% of NLV.
  3. Then run 60 or more shadow sessions.
- **If you keep it in shadow instead:** set `risk.max_trades_per_day: 1`. Terminate if, after 20 more trades, the mean
  net of measured cost is below −$3 per contract, or if after 40 the 90% interval doesn't exclude zero and the mean is
  below +$3.
- **Do not tune strikes, stops or the credit floor on this sample.**

---

## 6. Operations

| Id | Severity | Item | Action |
|---|---|---|---|
| O-1 | Medium | **Flex token expired** (error 1012, last good pull 12-18): ledger time corrections and the Flex backfill stall | Operator: regenerate the Flex token |
| O-2 | Medium | **Fill rate 6 of 15** at mid (reprice steps $0.02-0.04, 5-min timeout); HOOD needed 5 attempts on 12-15 | W-4 |
| O-3 | Low-Med | Gateway's weekly re-login sat at a login dialog for 5 h on Mon 12-21 (10:00 local IBC restart), fixed by hand at 15:06. On a later Monday it would cost a session | Check each Monday ~10:00 local; consider an alert at 2 h |
| O-4 | Low | Backups: `keep=7` with 2 snapshots per EOD gives about 3.5 days of history, all on the same disk (R-13 still open). The data volume is 87% used, 59 GiB free | R-13: name an off-disk destination; consider `keep=14` |
| O-5 | Low | `journal.realized_pnl` is premium cash-flow, so 12-17 reads −$420 on a day of six winning closes | Relabel or add a paired-P&L line to the EOD message |
| O-6 | Low | Noise: daily Telegram "Bad Gateway" around 09:14 local; Nasdaq calendar fetch failures; one Error 10197 competing session on spreads; 7 old harmless `partial` order rows | None needed |

---

## 7. Proposed work (if you approve)

Ordered by value. Each is a small change in the module that owns the behaviour, behind the existing gates; none adds a
path to an order or raises risk.

| Id | Work | Module | Notes |
|---|---|---|---|
| W-1 | Fix MM-1: compare the regime record's age with the record's own refresh schedule (fresh if taken on or after the newest session's 15:45 ET refresh), not the close | `src/analytics/market_state.py` | Opens a new B1/B2 window: land with W-2 in one change, then freeze |
| W-2 | Fix MM-2: a budget-exhausted amendment consumes its triggers (or the launcher stops polling for the day) | `src/mastermind/amend.py`, `scripts/start.py` | |
| W-3 | ~~Trial-lot quality: no trial lot before 10:00 ET; IBKR greeks required~~ **Superseded by §9.5**: the lot-quality study found neither early entry nor Black-Scholes/Yahoo greeks made worse lots; wide spreads did | §9.5 | |
| W-4 | Fill-rate review: replay the 15 opening orders against their quotes and propose chase settings (step size, timeout, final price) | `src/execution/executor.py` config | Study first; any change keeps limit-at-mid start and the send-time re-gate |
| W-5 | U-1: the community scan reads `config/universe_archive.yaml` and excludes archived names | `src/community/runner.py`, `book.py` | |
| W-6 | U-2 and MM-3: a killed community scan is retried once; per-step log lines and timeouts in the community scan and the Mastermind fact build | `scripts/start.py`, `src/community/`, `src/mastermind/brief.py` | |
| W-7 | U-4: the universe review's liquidity input reads `risk_verdicts.liquidity`; then run the report once | `src/reporting/universe_review.py` | Read-only tier |
| W-8 | U-3, U-5: the option check reads the monthly expiry and 2-3 strikes; "ADD" is renamed "passes liquidity and IV/RV" | `src/community/metrics.py` | |
| W-9 | MM-5: backfill the 12-10 and 12-11 episodes, or record that they are excluded | EOD catch-up | Operator choice |
| W-10 | D1(b) replay: the edge gate with an alternative realised-vol estimate, against Run 1 and Run 2 history | `src/reporting/replay.py`-style, read-only | Evidence for a human ruling only |

Operator-only items: D1-D6, O-1 (Flex token), O-3 (Monday Gateway check), O-4 (R-13), the claim audit (MM-6).

---

## 8. Corrections to the investigation notes

Three agent claims were wrong and are excluded above:

- **"The 2026-11-20 price bar is anomalous."** It is real. IBKR's SPY spot in `spreads.db.gex_maps` traded 690.55-712.36 that session, matching
  the stored close of 690.87. The elevated realised vol is genuine, not a data bug.
- **"Negative `avg_fill_price` on PLTR 145P and BAC 45.5P is a sign bug."** Every negative row in `orders`
  is a roll, sent as a combo, where IBKR's convention reads a net credit as a negative price. This is expected.
- **"Commit the audit plan and spec."** They are untracked on purpose (operator decision; the spec described the W-1
  hole). Leave them as they are.

---

## 9. Second pass: operator rulings and designs (2026-12-22, evening)

The operator ruled on four items and asked for two designs. Two more read-only studies ran: the volatility-edge
gate (`findings_5_vrp_gate.md`) and lot quality (`findings_6_lot_quality.md`). Their mechanism claims were
re-checked in code: the IV/RV gate divides by HV20 (`src/analytics/iv.py:87-93`), and a cancelled trial order frees
the day's slot (`src/storage/premium_trial.py:60-62`).

| Item | Ruling | State |
|---|---|---|
| D6 spreads | Pause | **Done 18:30 local.** The private `config/spreads.yaml` sets `enabled: false` and `ai.enabled: false` (the config refuses an enabled picker on a disabled book, `src/common/config.py:1240`); restarted; `run_spreads` logs "disabled ... idling". Backup in the session scratchpad. |
| D4 / item 4 universe | Remove the speculative wheeled names; keep CRWD, PLTR, VST, HOOD; remove TSLL; add LABU to the LES; promote MSFT and AAPL | **Config done 18:36 local, restarted** (§9.1). LABU-in-LES and the doc and prose updates are code work (W-11, W-12) |
| D1 volatility-edge gate | "Too strict: lessen it while keeping guardrails" | Design §9.4 |
| D2 lot quality | "Improve lot quality" | Design §9.5 |
| Item 1 | The universe scan must also give a verdict on the current members | Design §9.2 |
| Item 2 | What should change in the Mastermind | Design §9.3; D5 (keep or stop it) stays open |
| D3 idle cash | Not ruled | Open |

### 9.0 A defect found while pausing spreads: `./ibkr restart` can leave everything stopped

The first restart's stop step builds the full config (`scripts/launchd.py:246`, `_gateway_restarter` →
`get_config()`). The edited `spreads.yaml` failed validation, so `stop` raised partway. Because of `set -e`, the
`restart` branch of `ibkr` exited **before `start`**, leaving the supervisor stopped. It was restarted by hand within
about a minute.

**O-7 (Medium).**
- `restart` should validate the config before stopping anything, and refuse with the error if it fails.
- `stop` should never depend on a valid config. The gateway restarter can read only `ibkr.*`, or fall back to
  stopping by launchd label.

### 9.1 The universe after the purge (live since 18:36 local)

| List | Now |
|---|---|
| `actively_wheeling` (14) | GOOGL, NVDA, AMZN, MAGS, BAC, AVGO, META, PLTR, HOOD, CRWD, VST, QQQ, **AAPL**, **MSFT** |
| `would_own` adds (dip-watch) | TQQQ, SOXL, SMH, SOXX, HACK, IGV, V, BABA |
| CC-only | IONQ, TEM (kept by ruling), LABU |
| Archived 2026-12-22 | HIMS, ASTS, SOFI, RGTI, NBIS, BE, RKLB, MARA, TSLL (`config/universe_archive.yaml`, each with its reason) |

- **Sector tags** for the removed names stay, marked "dropped 2026-12-22", so a lot still held keeps its sector (the
  file's own convention). Their strike-band overrides were removed.
- **No removed name had an open position.** The only open lot is an NVDA put.

**What the purge changes:**
- The first sweep gets back about 110 s of its 350 s chain budget (31%).
- It removes Run 1's second-largest loss group.
- Concentration rises: tech-linked names are now 11 of 14 active. The sector caps in the Rules Engine still bind,
  unchanged.

**Follow-ups (code, W-11 and W-12):**
- **W-11 (doc rule for a ticker change):** `docs/archive/UNIVERSE_RESEARCH.md` (move the nine sections to an archived
  note), `src/claude/prompts/strategist.py` `_NAME_PROSE` (drop the nine, check AAPL and MSFT's prose states no
  membership), and the stale header comments in the private `universe.yaml`.
  - **Measurement window (corrected by the plan):** editing `strategist.py` *does* open a new `cut` window, because
    `fact_context.prompt_hash("review")` hashes it. So the prose edit moves into the Mastermind release (W-15).
- **W-12 LABU in the Leveraged Entry Signal:** `risk_limits.yaml → regime_limits.leveraged_entry.governing` maps each
  ETF to its unleveraged index (TQQQ→QQQ, SOXL→SOXX). LABU needs **XBI**, which needs price history (research
  worker) and probably a universe slot (indexes, dip-watch).
  - **The washout leg doesn't fit:** it reads the **Nasdaq-100 breadth oscillator**, which says nothing about
    biotech. Either LABU uses the pullback and trend legs only, or it gets a biotech breadth source.
  - **Paper only:** LES stays paper-only and behind the `leveraged_entry` switch (ships `record`). LABU's
    `leverage: 3` is already in `risk_limits.yaml`.
  - **Code check:** `src/execution/les.py`'s docstring names TQQQ and SOXL, so the plan must check for hard-coded
    names.
- **W-13 removed names in the value book:**
  - **Corrected by the plan:** the value book's trading universe is `would_own` ∪ `watchlist` ∪ the S&P 100
    (`src/value/service.py:174-176`, through `effective_universe()`). So the purge **also took these names out of the
    value book** on 2026-12-22, and none of them is in the S&P 100. `extra_names` is the way back in.
  - **Option (needs a ruling):** a `value.universe.extra_names` list, scored by the same Python gates as any trading
    name (health, earnings quality, list entry, data), so a removed name enters the value book only "if it genuinely
    is a good investment" by the book's own rules.
  - It would bump `ruleset_version` if v1 is frozen.

### 9.2 Design: the weekly scan reviews the current universe (item 1)

The community scan (`src/community/`, report only, `SETUP.md` §24) gains a **"Current universe" section**. Every
`would_own` and `watchlist` name gets a verdict, **KEEP / WATCH / REMOVE**, from one fixed, deterministic rubric. The
same rubric then gates "ADD", so a candidate is held to the bar the current members are.

**The "solid stock" rubric.** These are proposed values; the keys go under `community.rubric` in the private
config, with a committed example. Measured on 1 year of daily bars:

| Test | KEEP needs | REMOVE if |
|---|---|---|
| Realised vol, 1 year | ≤ 60% | > 80% |
| Worst fall from a 1-year high | no worse than −50% | worse than −65% |
| Large-move days (\|log return\| > 8%) | ≤ 8 a year | > 20 |
| Size | market cap ≥ $50B, or an unlevered ETF | under $10B |
| Profitability (operating names) | positive TTM operating cash flow | negative TTM operating cash flow and negative TTM FCF |
| Leverage | not a leveraged ETF (only an LES or CC-only name may be one) | a leveraged ETF in `would_own` outside the LES |
| Tradability, from the wheel's own records | share of in-band strikes passing liquidity ≥ 20%, from `risk_verdicts.liquidity` (fixes U-4) | 0% over 6 weeks |
| Activity | reached the risk gate on ≥ 10% of sessions over 6 weeks | never reached it in 6 weeks |

**How verdicts are decided:**
- **REMOVE:** any REMOVE row is enough.
- **KEEP:** every KEEP row holds.
- **WATCH:** anything else.
- **Never a verdict on missing data:** an unreadable figure reads "unmeasured", and a name with any unmeasured row
  can be at most WATCH.

**Claude's role:** it is shown the figures and the verdict, as today, and writes one line per name. It cannot change
a verdict.

Checked against today's numbers (1-year vol, worst fall, large-move days):
- **REMOVE** for the nine names just archived.
- **REMOVE on move days:** HOOD (22) and AMD (21). HOOD was kept by ruling, so either the threshold is set at 25,
  or the rubric is advisory and the report says "kept by operator" against the name.
  **This is a ruling to make when W-14 is built.**
- **WATCH:** CRWD (11 move days), and SMH, SOXX, IGV and VST on tradability.
- **KEEP:** PLTR (60%, −45%, 6 days) and the rest.

The scan stays report-only: it never edits `universe.yaml` (`tests/test_community_fence.py`). Its report says what
to change, and the operator edits by hand.

**This needs the fixes from §3.2:**
- U-1: read the archive;
- U-2: retry a killed slot;
- U-3: monthly expiry and 2-3 strikes;
- U-4: liquidity from `risk_verdicts`;
- U-5: rename "ADD" to "passes the rubric, liquidity and IV/RV".

**New keys:** `community.rubric.*` and `community.universe_review: true`. They need the doc rows for a new key
(example yaml, `ARCHITECTURE.md`, `SETUP.md` §24).

### 9.3 Design: what the Mastermind should change (item 2)

**Fixes, landed together.** Each edit to a fact block or the prompt opens a new B1/B2 window, so they go in **one**
change, then everything is frozen for the window:

1. **MM-1, the false stale regime.** Judge the regime record fresh if it was taken at or after the newest session's
   scheduled refresh (15:45 ET), not the 16:00 close (`src/analytics/market_state.py:305-308`).
2. **MM-2, the amendment storm.** A budget-exhausted amendment consumes its triggers, and the launcher stops polling
   for the day once the budget is spent (`src/mastermind/amend.py:78-80`, `scripts/start.py:607-631`).
3. **MM-4, falsifiers.** The validator refuses an SPY or QQQ level as the falsifier of a name item; a name item's
   falsifier must be that name's own level. One amendment may be triggered by at most one index-level flag a day.
4. **MM-3, hang visibility.** Start, phase and end log lines in `logs/mastermind.log` (facts built, prompt sent,
   reply, validated, stored) and a timeout on fact building, so a hang leaves a trace and fails fast.

**Additions so it runs better:**

5. **Usage-limit recovery.** 12-15 was lost to `usage_limit` after 1.8 s. On a usage-limit failure, retry every 30
   minutes until a cut-off (08:30 ET, before the 08:45 check) instead of losing the day. Mark the plan "late" if it
   lands after 07:00 ET.
6. **Backward catch-up of episodes.** The EOD catch-up records a missed session's episodes for up to 5 sessions back,
   not only forward (MM-5). Backfill 12-10 and 12-11 once.
7. **One health line a day** in the existing EOD Telegram message, so a lost plan day is seen the same morning:
   brief ok or failed (and why), check ok, amendments (n, cost), plan items, grounding removals. The watchdog
   already alerts; this is the daily record.
8. **Follow the new universe.** The brief's name items come from `effective_universe()`. After the purge, check that
   no plan item names an archived ticker. Plan items should exist only for names the wheel can trade today.
9. **Start the claim audit** (operator): `python -m scripts.claim_audit sample --week 2026-W51`. It is B2's
   longest-lead bar.

**Why it doesn't fit the book yet:** with 1-lot puts and one or two opens a day, the plan has almost nothing to act on.
If the operator keeps it (D5 (a)), the fixes above make it reliable and its record honest. Its promotion bars still
cannot be met before roughly April-May 2027. If the volatility lane (§9.4) goes on, the book trades more and the
measurement fills faster.

### 9.4 Design: a robust-RV premium lane (D1)

**What the study found** (one year, one crash, about 16 independent months; trust the direction, not the size):

1. **The two gates are redundant.** The fair-value gate is equivalent to IV/HV30 ≥ 0.92 for a 0.25-delta put. The
   IV/RV gate needs IV/HV20 ≥ 1.05 and binds alone 86% of the time.
2. **The gate sits at the solid names' median IV/HV20** (1.05-1.12). It was shut on 54% of name-days last year (7%
   in January, 88% in December).
3. **IV is the better forecaster of what follows, and the trailing ratio has no predictive power.**
   - Across 4,592 name-days, forward 21-day realised vol came in below IV 54-59% of the time in every trailing-ratio
     bucket.
   - Regressing forward RV on IV gives a coefficient of 0.83, against 0.03 for HV10.
   - Lots the gate refused did as well as or better than lots it admitted (1 year +0.76% against +0.35% of strike).
   - **The gate is pro-cyclical:** it admits most when HV is depressed just before a shock. Admitted entries at VIX
     under 18 had a 5th percentile of −8.7%, with 29.5% assigned.
4. **Run 1's losses came from names, leverage and size, not the gate.** All 55 Run 1 puts passed the current gate.
   - TQQQ/SOXL: −$10.4k realised.
   - NVDA/AVGO/CRWD/PLTR: −$1.2k realised.
   - AAPL/AMZN/GOOGL: +$2.8k realised.

   So loosening the gate cannot let in a loser the gate kept out. The purge and the leveraged-ETF rules are the
   guardrails that matter.
5. **Even the loosened design opens nothing today.** IV/HV120 is 0.67-0.82 on the solid names and IV/HV20 is
   0.38-0.68, so premium really is cheap against every realised measure. Part of the drought is the correct answer.

**The design.** A *lane* lot is an opening CSP on a lane name whose **only** failing reasons are
`premium_below_fair_value`, `iv_rv_below_minimum` and/or `iv_rank_below_minimum`. It passes if all of these hold:
- **Premium:** at least 0.85 × Black-Scholes fair value at **RV\* = the median of HV20, HV60 and HV120** (fewer than
  121 bars means refuse);
- **IV/RV:** IV_atm / RV\* ≥ 0.80;
- **IV rank:** ≥ 20;
- **Regime:** not `stressed` or `crisis`.

Every other gate still binds, at decision time and again at send time on a fresh quote: delta band, DTE, liquidity,
earnings blackout, envelope, sector caps, the regime limits and the Claude cut. The ordinary gate is unchanged. Rolls,
covered calls and leveraged ETFs are never lane lots.

```yaml
income:
  vrp_lane:                       # typed block; a mistyped block switches only the lane off
    mode: record                  # ships record; "on" by hand; refused while the P7 gate is shut (hard line 12)
    start_date: 2026-12-23
    names: [AAPL, MSFT, GOOGL, AMZN, META, V, BAC, QQQ, MAGS]   # delta_max 0.25
    names_low_delta: [NVDA, AVGO, CRWD, VST, PLTR]              # delta_max 0.20
    rv_windows: [20, 60, 120]
    min_credit_ratio: 0.85
    min_iv_rv_ratio: 0.80
    min_iv_rank: 20
    regime_max: cautious
    contracts: 1
    max_new_per_day: 3
    max_per_name_open: 1
    max_open_collateral_pct: 20   # % of NLV, about $119k
    max_lot_collateral_pct: 8
    kill_loss_pct_nlv: 0.4        # realised + marked lane P&L; trip => record-only, human reset only
    kill_min_lots: 20             # mean realised per lot < 0 after 20 closed lots => record-only
```

**Rulings it needs:**

- **The lane replaces the premium trial.** The trial has no edge floor and no name filter: it took MARA and HOOD,
  and it would take NVDA at 0.33x fair value. When the lane goes `on`, `premium_trial.enabled` goes `false`. HOOD is
  left out of the lane names (it took 5 of the trial's 7 attempts); add it by ruling if wanted.
- **CLAUDE.md's premium-trial paragraph changes** ("no other lot is exempt"). This is a written change to an
  exemption under the core invariant. It stays deterministic, LLM-free and paper-only (off in live), with every cap
  in fixed terms (hard line 3) and a human-held kill (hard lines 5 and 6).
- **Pre-register before `mode: on`** (`docs/runs/run-2/preregistration-vrp-lane.md`):
  - **Metric:** realised P&L per lane lot, against a shadow control of what the ordinary gate admitted.
  - **Bars:** at least 40 resolved lots over at least 20 sessions and 3 weeks; mean ≥ 0; 5th percentile no worse
    than −6% of strike; no lot losing more than 6%; win rate ≥ 70%.
  - **Inference:** a week-cluster bootstrap.
  - **Promotion:** moving RV\* into the ordinary gate is a later human ruling.
- **`iv.min_iv_rank: 30` for ordinary lots** stays unless ruled separately. It shuts 10-30 more points of name-days,
  and today QQQ, AMZN, AVGO and VST read 6-19.

**Out of scope:** covered calls run the same HV30 floor (`src/strategies/covered_call.py:289`) and were not studied.

**Expected effect:** about 5-6 lots a month at $120-190 modelled each, or about 0.1-0.17% of NLV a month, rising as
IV recovers. It is a flow and learning lane, not an alpha source. It will not, and should not, open QQQ, NVDA or AVGO
at today's IV/RV.

**Tests:**
- `tests/test_premium_trial.py` patterns for the lane: floor, names, delta, caps, send-time recount, kill, live off,
  mistyped block.
- RV\* in `tests/test_fair_value.py`.
- A test that ordinary lots are byte-identical with the lane off.
- `tests/test_regime_fence.py` for any new deterministic module; the store-isolation test if a store is added.
- `test_fair_value_stays_in_the_deterministic_tier` stays green.

### 9.5 Design: lot quality (D2)

**What the study found** (124 placed CSP opens in Runs 1 and 2, 71 filled with a close record):

| Suspicion | Evidence | Verdict |
|---|---|---|
| Wide spread → worse | Fill rate 33% at a spread of 8% or more against 64% (p = 0.045); defensive close or roll 50% against 26% at 6% or more | **True: the main cause** |
| Early entry → worse | First 10 min: fill rate 64% against 57%; all 7 profit-taken (one rebound week) | Not supported; the 10% spread gate already removes the wide early contracts |
| Black-Scholes/Yahoo greeks → worse | Same fill rate (57% each); outcomes no worse; it costs 0.01-0.025 of delta noise | Not supported. Requiring IBKR greeks on the card would have removed 4 of 6 fills |
| Chase concession costs money | The fills averaged −0.2% against card mid | No. **Not filling** is the cost |

- **How the trial picks:** first-come across scans (a cancelled order frees the slot), and within a scan the highest
  `blended_score`, which has no spread or edge term.
- **Scan order:** the first sweep runs alphabetically (`src/orchestrator/scan.py` tie-break), and the 350 s budget
  ran out in all 6 first sweeps, deferring NVDA, PLTR and QQQ.
- **Send rejections:** all three send rejections since 11-18 had card deltas within 0.012 of a band edge.

**The rule set.** Each rule only refuses, reorders, or caps a limit price; none raises risk or opens a path.

| Rule | Key = value | Where | Effect this week (15 orders, 6 fills) |
|---|---|---|---|
| R1a opening-CSP spread cap | `cash_secured_put.max_spread_pct: 8.0` (new; the global key also feeds covered calls, rolls and the liquidity score) | Generator + `validate_candidates` | −2 cancels, 0 fills lost |
| R1b trial/lane lots liquid | `premium_trial.max_spread_pct: 6.0` (and the lane's equivalent) | `premium_trial.covers()` | −4 HOOD cancels and the MSFT reject, 0 fills lost |
| R1c send-time spread | `live_execution.max_live_spread_pct: 10.0`, reason `live_spread_wide` | `validate_live_quote` | Closes a gap |
| R2 delta-edge margin | `cash_secured_put.delta_edge_margin: 0.015` (0.025 on non-IBKR greeks) | Generator + engine | Stops the 3 send rejections being sent |
| R3 IBKR delta at send | `live_execution.require_ibkr_delta_at_send: true` (paper too) | `validate_live_quote` | 0 (all fills had live greeks); not at card time |
| R4 value-ordered first sweep | `market_data.scan_priority: [NVDA, QQQ, MSFT, META, GOOGL, AMZN, AAPL, AVGO, PLTR, BAC, V, CRWD, HOOD, …]` as the tie-break; budget unchanged | `scan.py` | NVDA, PLTR and QQQ no longer deferred |
| R5 chase | interval 40 s, `max_reprices: 4`, step 0.25 of spread, timeout 7 min, new `reprice_max_concession_pct: 3.0`, `regate_each_reprice: true`; log the fresh bid/ask per reprice to `orders.detail` | `executor.py` | 0-2 of 2 residual cancels |
| R6 (optional) | `premium_trial.rank_spread_penalty: 1.0` | Trial rank | About 0 |
| R7 (**not recommended**) | Settling window `new_csp_not_before_et` | | Loses the QQQ lot (+$358) and 18% of the PLTR credit, for no measured gain |
| R8 (record only) | Open-IV flag: card ATM IV ≥ 1.10× the contract's IBKR IV, or ≥ 1.15× the prior close's | `scan.py` recorder | Flags BABA and PLTR (both won); the opening-scan IV spike watch |

**Combined effect of R1-R5 on this week:**

| | Before | After |
|---|---|---|
| Orders placed | 15 | 8 |
| Fills | 6 | 6 (unchanged) |
| Fill rate of placed orders | 43% | 75% |
| HOOD sequence on 12-15 | 5 orders | 1 order |
| Claude reviews per fill | 2.5 | 1.3 |

Only the spread result clears p < 0.05: this is one rebound week with six winning fills.

**Tests:**
- Generator boundary tests for the spread cap and the delta margin, with both greeks sources.
- `covers()` and config load, where a bad block switches only its feature off.
- `validate_live_quote` spread and delta cases, paper and live.
- A scan-order test: ties by list then alphabet, retry and floor priorities unchanged, the budget still only demotes.
- Reprice sequence tests: 4 steps, concession cap, floor, a cancel per step.
- Covered calls and rolls unchanged by the new CSP key.

### 9.6 Work list, revised (in addition to §7)

| Id | Work | Notes |
|---|---|---|
| W-11 | Doc and prose updates for the universe change | `UNIVERSE_RESEARCH.md`, `strategist.py` `_NAME_PROSE`, `universe.yaml` comments |
| W-12 | LABU in the LES with XBI as governing index; washout leg decision | Paper and `record`; check `les.py` for hard-coded names |
| W-13 | `value.universe.extra_names` (option) | Needs a ruling |
| W-14 | Universe verdicts in the weekly scan (§9.2), with U-1 to U-5 | Supersedes W-5, W-7, W-8 |
| W-15 | Mastermind fixes and additions 1-8 (§9.3), one change | Supersedes W-1, W-2, W-6's Mastermind half, W-9 |
| W-16 | The robust-RV premium lane (§9.4), shipped `record`, with its pre-registration | Replaces the premium trial when turned on; supersedes W-10 |
| W-17 | Lot quality R1-R5 and R8 (§9.5) | Supersedes W-3 and W-4 |
| W-18 | O-7: `./ibkr restart` validates the config first; `stop` never needs a valid config | |

**Suggested order:**
1. W-18 (small, and it protects every later restart).
2. W-17.
3. W-16.
4. W-15, in one window-opening change.
5. W-14.
6. W-11, W-12.
7. W-13 on a ruling.

**Still open for the operator:**
- D3: idle cash.
- D5: keep or stop the Mastermind.
- The lane rulings (replaces the trial; CLAUDE.md wording; HOOD in or out).
- W-13.
- O-1: the Flex token.
- R-13: the off-disk backup.
