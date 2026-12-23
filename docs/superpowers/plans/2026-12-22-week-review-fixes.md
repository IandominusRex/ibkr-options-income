# Week review fixes (2026-12-22) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Read first.** This plan builds the work list of the 2026-12-22 week review
> (`docs/superpowers/specs/2026-12-22-week-review-after-audit-design.md`, §9.6, W-11 to W-18; §9.6 supersedes the W
> items of §7). It was written against `main` at `2df2f6a9` plus the uncommitted spec, the operator's private
> `config/universe.yaml` and the uncommitted diff of `config/universe_archive.yaml` (the 2026-12-22 purge). Every
> pointer below was checked at that commit; where the spec or its evidence files (`findings_5_vrp_gate.md`,
> `findings_6_lot_quality.md`) cite a line that moved or a claim that does not hold, the "Verification record" says so.
>
> **Never run pytest in the main checkout.** Every section runs in its own worktree (A0). The live trading system
> shares this machine and the Claude quota: one section at a time, no agent fan-outs, and check disk before every full
> test run (`df -h /System/Volumes/Data`, at least 6 GiB free). Never import a `scripts.run_*` entrypoint, in a test or
> a check: it starts the service and fights the live daemons for their clientIds and the Telegram bot.
>
> **One measurement window opens in this plan, in Section D only.** Every edit that changes a B1 or B2 window key
> (`fact_context.context_version()`, `fact_context.prompt_hash("review")`, `src/mastermind/prompts.prompt_hash()`) is in
> Section D and lands as one release. Every other section must leave all three hashes byte-identical (check G5).

**Goal:** Make `./ibkr restart` safe, raise the quality of the lots the wheel sends, add a deterministic robust-RV
premium lane (shipped `record`), make the Mastermind's record reliable in one window-opening release with a
standing refinement protocol, give the weekly community scan a verdict on the current universe, and finish the
2026-12-22 universe change (docs, LABU in the LES, a value-book extra-names list).

**Architecture:** Each item is a small change in the module that owns the behaviour, behind the existing gates.
Lot-quality rules and the lane are deterministic Python in the generator and the Rules Engine (both gates); the lane
adds one rules module (`src/engine/vrp_lane.py`) and one read-only record (`src/storage/vrp_lane.py`) on the pattern of
the premium trial. The Mastermind changes stay inside `src/mastermind/`, `src/common/brief_view.py`, the launcher and
the EOD. The community scan stays report-only.

**Tech Stack:** Python 3.12, pydantic v2 config models (`_KeyedCfg`), SQLAlchemy/SQLite, pytest, ruff, mypy, bash
(`ibkr`), launchd.

**Spec:** `docs/superpowers/specs/2026-12-22-week-review-after-audit-design.md` (§9.0-§9.6; §3.2 for U-1..U-5, §4.2 for
MM-1..MM-6). Evidence: `findings_5_vrp_gate.md` (lane), `findings_6_lot_quality.md` (R1-R8), both in the session
scratchpad.

---

## Verification record (what the plan is built on)

| Spec / evidence pointer | At `2df2f6a9` | Section |
|---|---|---|
| §9.0: `scripts/launchd.py:246`, `_gateway_restarter` → `get_config()` | Holds (242-247). Used by `_restart_loaded_gateway`, `_stop_loaded_gateway`, `_wait_for_gateway_port`. `ibkr` has `set -euo pipefail` (line 10); `restart` (61-64) runs `stop` then `exec start`, so a raising or non-zero `stop` skips `start` | A |
| §9.5 R1a "global key also feeds CCs, rolls and the liquidity score" (`liquidity.py:57-86`) | Holds in substance; `liquidity_failures` is `src/analytics/liquidity.py:39-69`, reason `illiquid_spread_wide` | B |
| R1b `premium_trial.covers()` (`engine/premium_trial.py:57-70`) | Holds (57-69). `PremiumTrialCfg` is `src/common/config.py:3269-3291` | B |
| R1c `validate_live_quote` has no spread check (`risk_engine.py:998-1090`) | Holds (998-~1100). No spread check in `validate_candidates` either | B |
| R2 `cash_secured_put.py:264`, `risk_engine.py:505-510` | Generator 264-268 holds; the engine's delta check is 505-519 | B |
| R3 "a missing live delta silently falls back" (`risk_engine.py:1043-1059`) | Holds: `live_greeks_required` only when `cfg.is_live` (1043-1051) | B |
| R4 alphabetical tie-break, `scan.py:1738`; `_fetch_priority` 845-905; budget demote 1815-1830 | Holds (1738; `_fetch_priority` 847-905) | B |
| R5 chase `executor.py:500-560`, `order_builder.reprice_limit` | Holds. **Not in the spec:** `execution.reprice_*` and `fill_timeout_minutes` are also read by `src/hedge/executor.py:407-440`, `src/execution/stock_orders.py:269`, `position_manager.py:188-193` and `roll_executor.py:284,484`. Changing them changes closes, rolls, hedge and stock orders. The plan scopes R5 to a new `execution.entry_chase` block read by `executor.py` only (R-4). Phase 2 of `approval.py` sends sequentially (~1076-1110), so a 7-minute chase delays the next send in the same pass | B |
| R8 recorder "beside `record_envelope_verdicts` (scan.py ~1990)" | Call at `scan.py:1997` (and 2508); the function is `src/regime/actions.py:221`. Spec says flag on either ratio, the findings say both, before 10:00 ET (R-5) | B |
| §9.4 lane block under `income: vrp_lane:` | Feasible as written: `income` is read as an untyped dict with `.get` on named keys (`covered_call.py:195`, `cash_secured_put.py:168`, `risk_engine.py:322`, `fair_value.py:296`); a nested mapping disturbs none | C |
| §9.4 "trial took MARA and HOOD"; trial frees a cancelled slot (`storage/premium_trial.py:60-62`) | Holds | C |
| §9.1 "`strategist.py` is not in `CONTEXT_MODULES`, so the B1 window should not reset" | **Wrong.** `strategist.py` is not in `CONTEXT_MODULES` (`fact_context.py:40-49`), but the B1 window key includes `prompt_hash("review")` (`fact_context.py:110-114`), which hashes `src/claude/prompts/strategist.py`. Any `_NAME_PROSE` edit opens a new `cut` window. The plan moves it into Section D (R-26) | D |
| MM-1 `market_state.py:305-308` | Holds (302-309). The live record's `as_of` is `20:45:04Z` = 15:45 ET, so every post-close build reads stale | D |
| MM-2 `amend.py:78-80`, `start.py:607-631` | Holds (`_mastermind_due` 607-631) | D |
| MM-3 `brief.py:103` | 103 is the `run_claude` call; the unbounded fact build is `context.build_inputs(at)` at `brief.py:351` | D |
| MM-5 "EOD catch-up looks forward only" | Holds: `eod_report.py:1178-1182` records `[*missed, today]` | D |
| Item 5: a usage-limit brief is lost | Partly mitigated already: R-12 (`start.py:697-716`) retries a `missing` brief **once**. A usage limit needs repeated retries | D |
| Item 8: brief names from `effective_universe()` | **Already true**: `mastermind/context.py:65-72` builds names from held + `would_own` + `actively_wheeling` of `effective_universe()`, and `plan.validate_items` drops any other symbol (`unknown_symbol`). The plan adds a pinning test only | D |
| U-1 `runner.py:271`, `book.py:54` | Holds. The community fence forbids `yaml` in `src/community/` (`tests/test_community_fence.py`), so the archive reader goes in `src/common/config.py` | E |
| U-2 `start.py:844,854` | Holds (`_supervise_oneshot` at 844, `_write_community_last_slot(due)` at 854; the kill flag is discarded) | E |
| U-3 `metrics.py:104` | Holds (`_pick_expiry` 104-109, nearest 21 DTE) | E |
| U-4 `universe_review.py:218-226` | Holds (218-233 read `CandidateRow.payload` bid/ask). `risk_verdicts.liquidity` is a JSON `{bid, ask, spread_pct, open_interest, volume}` on every row. **Not in the spec:** `generator` rows (the in-band strikes) are pruned after 14 days (`storage/risk_verdicts.py:85`), so §9.2's "0% over 6 weeks" cannot be measured from them (R-20) | E |
| W-12 `risk_limits.yaml → regime_limits.leveraged_entry.governing` | **Wrong key.** It is `regime.leveraged_entry.governing` (example 380-391). A second map, `envelope.governing` (example line 81), sets a leveraged ETF's beta and also needs `LABU: XBI` | F |
| W-12 "check `les.py` for hard-coded names" | `src/execution/les.py` names TQQQ/SOXL only in its docstring (3-4); its logic iterates `governing` (278-281). **Hard-coded elsewhere:** the EOD LES line iterates `("QQQ", "SOXX")` (`eod_report.py:709`); `leveraged_entry.py`'s docstring and `schemas.py:778`'s comment name QQQ/SOXX. The washout leg reads the Nasdaq-100 breadth count; passing no breadth already yields "pullback tier only" (`_washout`) | F |
| W-13 "the value book trades the S&P 100 ... none can enter today" | **Incomplete.** The trading value universe is `would_own` + `watchlist` + the S&P 100 snapshot (`src/common/value_universe.py::build_value_universe`), so the purged names left it on 2026-12-22. Held and shadow names stay fresh through `value_keep_fresh.json`. **A ruleset bump is not needed:** only `rules:` is hashed (`value_freshness.rules_digest`, `ruleset.ruleset_hash`) | G |
| W-11 `config/examples/universe.yaml` | Still carries the old membership; about 40 test files name HIMS/ASTS/SOFI/RKLB/MARA/TSLL from it. `config/universe_archive.yaml` is **tracked**, with a 64-line uncommitted diff (the nine archive entries); its header says nothing loads it (false after Section E) | E, F |

---

## Rulings needed before execution

Each has a recommended default; the tasks implement the default. Confirm or change each before its section starts.
None blocks writing the plan.

**Section A**
- **R-1 Restart after a partial stop.** Once the config validates, `restart` runs `start` even when `stop` returns
  non-zero (prints the stop failure first). *Why:* today a failed stop leaves every service stopped; `start`
  re-kickstarts each label, so a still-loaded label is restarted, not doubled.
- **R-2 What refuses a restart.** Only a failing `get_config()` (every YAML the services load at start) refuses. The
  typed feature blocks (`regime`, `leveraged_sizing`, `cc_timing`, `claude_cut`, `premium_trial`, `income.vrp_lane`)
  are printed as warnings and do not refuse: by design a bad one switches only its feature off.

**Section B**
- **R-3 Scope of the send-time rules.** R1c (`live_spread_wide`) applies to opening CSPs and covered calls; rolls are
  exempt (their combo quote is a different object). R3 (`require_ibkr_delta_at_send`) applies to opening CSPs only, as
  the spec says.
- **R-4 R5 is scoped to entries.** A new `execution.entry_chase` block, read only by `src/execution/executor.py`; the
  existing `execution.reprice_*` / `fill_timeout_minutes` keys keep driving closes, rolls, the hedge and stock orders
  unchanged. `entry_chase` obeys `execution.reprice_enabled`. Accept that a 7-minute chase delays the next order in the
  same send pass (1-3 opens a day).
- **R-5 R8's rule.** Flag when **either** ratio holds (spec) on a card made before 10:00 ET (findings), record-only. No
  `enforce` key is added (a refusal needs a later ruling).
- **R-6 R6 is built** as Section B's last task, `premium_trial.rank_spread_penalty: 1.0` (spec value), trial lots only.
  Skip it if Section B runs long; nothing depends on it.
- **R-7 R4 defaults.** The code default of `market_data.scan_priority` is `[]` (today's alphabetical order); the
  committed example and the operator's private copy carry
  `[NVDA, QQQ, MSFT, META, GOOGL, AMZN, AAPL, AVGO, PLTR, BAC, V, CRWD, HOOD, MAGS, IGV, HACK, BABA]` (the findings'
  list less the purged names). All other new Section B keys default to the spec's values in code (they only refuse,
  reorder or lower a limit).

**Section C (the lane; operator rulings of 2026-12-22 already made: build it, ship `record`, it replaces the trial when
on, no HOOD, R1b's cap applies)**
- **R-8 Block location.** `income.vrp_lane` exactly as the spec writes it (verified feasible), read by
  `get_vrp_lane_cfg()`.
- **R-9 How the lane replaces the trial.** While `income.vrp_lane.mode` is configured `on` (read from the raw mapping,
  so a mistyped lane block that says `on` still counts), `premium_trial.settings()` returns None: the trial is off
  whatever `premium_trial.enabled` says. The operator also sets `premium_trial.enabled: false` when turning the lane on
  (to-do). Consequence: a lane configured `on` while the P7 gate is shut opens nothing (lane in record, trial off).
- **R-10 Record mode.** A lot that would pass the lane writes one `sizing_actions` row, kind `vrp_lane_record`
  (`deterministic` = the lane's contracts, `sent` = 0), at most one per name per ET day and at most `max_new_per_day`
  names a day, so the shadow mirrors what `on` would have sent; the existing counterfactual values it.
- **R-11 Defaults.** Code default `mode: "record"`, `start_date: null` (from the merge). The example sets
  `start_date: 2026-12-23` as the spec does.
- **R-12 Kill.** Evaluated once a session by the EOD run: realised plus marked P&L of lane lots since the start (or the
  last reset) ≤ −`kill_loss_pct_nlv`% of that day's net liquidation, or the mean realised P&L per closed lot < 0 once
  at least `kill_min_lots` have closed. A trip sets the lane record-only until `python -m scripts.vrp_lane reset --yes`;
  an unreadable kill record reads as tripped (fail closed).
- **R-13 Missing inputs.** No IV rank, no RV* (fewer than `max(rv_windows) + 1` = 121 bars), no ATM IV, no sizing
  note (regime limits off) or no two-sided quote means not a lane lot.
- **R-14 Two keys the spec's YAML implies but does not name:** `delta_max: 0.25`, `delta_max_low: 0.20` (its comments)
  and the lane's R1b cap `max_spread_pct: 6.0`.

**Section D**
- **R-15 MM-1 grace.** The regime record is fresh when taken at or after the newest session's close minus
  `scheduler.intraday_loop_minutes + 5` minutes (15:40 ET on a full day; the live refresh lands at 15:45:04).
- **R-16 Usage-limit retry.** A brief whose newest run ended `missing` with cause `usage_limit` is re-spawned every
  `mastermind.usage_retry_minutes` (30) until `mastermind.usage_retry_until_et` (`"08:30"`) on the plan day, separate
  from R-12's one retry. A brief is "late" when its `ok` run finished at or after 07:00 ET on the plan day; derived,
  no schema change.
- **R-17 MM-4.** A name item's falsifier on another symbol's level is removed and the item kept with no falsifier
  (`dropped["falsifier_not_own_name"]`), not the whole item dropped. At most one `index_shock` trigger may start an
  amendment per ET day; later ones that day are ignored.
- **R-18 D5 refinement cadence.** At most one Mastermind release every 4 weeks, built from the refinement log's queued
  issues, merged in the usual window and recorded as a new context version and window; a defect that makes a shown
  fact false may cut a release early, but it is still a documented release. Never an ad-hoc edit mid-window.
- **R-26 Window batching.** W-11's `_NAME_PROSE` edit and the lane's F7 wording move from Sections F and C into Section
  D, so `strategist.py` changes once.

**Section E**
- **R-19 HOOD.** The rubric is advisory: `community.rubric.operator_keeps: [HOOD]` shows the rubric's verdict followed
  by "kept by operator"; the threshold stays at 20 move days.
- **R-20 Tradability window.** The rubric's tradability row reads the `generator` rows still kept (14 days), needs at
  least 50 in-band rows, and its REMOVE reads "0% over the 14 days kept"; fewer rows is unmeasured. Activity reads
  `risk_gate` rows (kept since the run boundary) over the last 30 sessions.
- **R-21 Which names.** `would_own` ∪ `watchlist` get a verdict (spec). A leveraged ETF that is a key of
  `regime.leveraged_entry.governing` passes the leverage row (an LES name).
- **R-22 ADD is gated by the rubric.** A candidate needs the rubric's KEEP on the market rows (vol, fall, move days,
  size, profitability, leverage) for ADD; a rubric WATCH caps it at WATCH, a REMOVE makes it TOO_RISKY. The tradability
  and activity rows apply only to current members.

**Section F, G**
- **R-23 Example universe.** `config/examples/universe.yaml` keeps its membership (tests read it); only its header
  comment is corrected. The archive diff is committed in Section F from the worktree; the main checkout's identical
  uncommitted change is discarded (`git checkout config/universe_archive.yaml`) just before the merge.
- **R-24 LABU.** Pullback and trend legs only (`regime.leveraged_entry.pullback_only: [LABU]`); XBI is not added to
  the universe; its history comes from the EOD price append, which gains every governing index, plus one backfill.
- **R-25 W-13.** Build `value.universe.extra_names`, shipped `[]`; no `ruleset_version` bump.

---

## Global Constraints

- The Rules Engine (`src/engine/risk_engine.py`) stays the only path to an order, run at decision time and again at
  send time on a fresh quote. No task adds an order path or lets a model output select, size, price or gate an order.
- Orders stay `LimitOrder` at mid on `qualifyContractsAsync`-ed contracts quoted through `req_fresh_mkt_data`; no bare
  IBKR await (`src/ibkr/contracts.py::bounded`).
- Every Section B rule only refuses, reorders, or lowers a limit price; none raises a size, a count or a risk limit.
- The lane: deterministic, LLM-free, paper only (off in live), behind both gates, refused while the P7 gate is shut
  (hard line 12), every cap in fixed terms (% of NLV, contract counts; hard line 3), human-held kill and reset (hard
  lines 5, 6). Rolls, covered calls and leveraged ETFs are never lane lots. With the lane `off`, ordinary lots are
  byte-identical.
- A typed block that does not load switches only its feature off (`_KeyedCfg` pattern, as `premium_trial`).
- Only Section D may change `fact_context.context_version()`, `fact_context.prompt_hash("review")`,
  `fact_context.prompt_hash("roll")` or `src.mastermind.prompts.prompt_hash()` (G5).
- The community scan writes a report and nothing else; it never edits a config file
  (`tests/test_community_fence.py`).
- Every new key goes in `config/examples/<file>.yaml`, `ARCHITECTURE.md`'s config section and, if operator-facing,
  `SETUP.md`; every risk-limits leaf key must be quoted somewhere in `src/` (`tests/test_config_keys.py`).
- Tests never touch the checkout's `data/` (`tests/conftest.py::_isolate_checkout_data`); a new store or data path
  needs a redirect there and an entry in `tests/test_store_isolation.py`.
- No file under `src/reporting/` may contain the dotted name of the reasoning-layer package, even in a docstring.
- New deterministic modules go on `tests/test_regime_fence.py`'s list.
- Never import a `scripts.run_*` entrypoint; never print a process's full command line (Gateway's holds the login).
- No private config file is edited or committed by any task; the operator applies the private keys (Operator to-dos).

## Review Focus

1. **A broken config at restart** (a bad `spreads.yaml`): `./ibkr restart` prints the error and exits 1 with every
   service still running; `./ibkr stop` with the same file still stops everything. Task 1
   (`test_restart_checks_the_config_before_stopping`), Task 2 (`test_stop_needs_no_valid_config`).
2. **A quote that widens or loses its IBKR delta between card and send.** The send-time gate refuses
   (`live_spread_wide`, `live_greeks_required`) in paper, and a covered call with a narrow quote still sends. Task 5
   (`test_send_refuses_a_widened_csp_quote_in_paper`, `test_a_csp_without_a_live_ibkr_delta_is_refused_in_paper`).
3. **The lane while the gate is shut, the lane killed, or the lane block mistyped.** Nothing is waived, the trial stays
   off if the lane is configured `on`, and ordinary lots are unchanged. Task 11
   (`test_a_shut_gate_keeps_the_lane_in_record`), Task 12 (`test_a_mistyped_lane_block_that_says_on_still_turns_the_trial_off`,
   `test_ordinary_lots_are_byte_identical_with_the_lane_off`).
4. **Two lane lots on one name in a batch, or one queued and re-validated at send.** One per name open; a queued lot
   does not count against itself at send time. Task 12 (`test_one_lane_lot_per_name_within_a_batch`,
   `test_at_send_time_a_queued_lane_lot_does_not_count_against_itself`).
5. **A usage-limit night followed by a successful brief after 07:00 ET.** Retries stop at 08:30 ET, the plan is marked
   late in the next EOD health line, and no retry runs once a brief is `ok`. Task 19
   (`test_usage_retries_stop_at_the_cutoff`, `test_no_retry_after_an_ok_brief`), Task 21
   (`test_the_health_line_says_late`).

---

## Execution model

One Sonnet subagent per section, in its own worktree, stopping at the section's exit for the operator; one Opus
whole-branch review at the end (Section H). No per-task reviews.

| Section | Tasks | Model | Effort | Why | Restart after merge |
|---|---|---|---|---|---|
| A. Safe restart (W-18) | 1-2 | sonnet | medium | Small; protects every later restart | `./ibkr restart` (now validates first) |
| B. Lot quality (W-17) | 3-9 | sonnet | high | Gate and executor changes, money path | `./ibkr restart` |
| C. Robust-RV lane (W-16) | 10-14 | sonnet | high | New exemption under the core invariant | `./ibkr restart` |
| D. Mastermind release 1 (W-15, W-11 prose) | 15-24 | sonnet | high | The plan's one window-opening release | `./ibkr restart` (launcher, EOD, Mastermind) |
| E. Universe verdicts (W-14) | 25-29 | sonnet | medium | Report-only package | `./ibkr restart` (the launcher schedules the scan) |
| F. Universe docs and LABU in the LES (W-11, W-12) | 30-31 | sonnet | medium | Docs plus a deterministic config change | `./ibkr restart` |
| G. Value extra names (W-13) | 32 | sonnet | low | One list | restart the value service (`./ibkr restart`) |
| H. Review and merge | - | opus | high | Whole branch | - |

**Order.** A first (every later restart goes through it). Then B, C (C reads B's `premium_trial.max_spread_pct` and
R1c), D, E, F, G in order. C must merge before D, because D's lane F7 wording names C's `vrp_lane` field. One worktree
at a time.

**Branches.** One branch per section from `main` after the previous section merged:
`fix/week-review-<letter>` in `.claude/worktrees/week-review-<letter>`.

**How a section runs.**
1. A0 below (worktree, baseline, G5 baseline hashes).
2. The section's entry checks.
3. Its tasks in order, each ending in a commit, its Progress log row updated in the same commit.
4. The section exit: G1-G5, then stop for the operator.

**Merging.** Only while the US market is closed, between the 06:30 local Mastermind brief and the 21:45 local
(08:45 ET) check (local time is UTC+8; the session is 22:30 to 05:00 local). Merge, then restart as the table says
(after Section A, `./ibkr restart` refuses on a bad config: fix the reported file, then restart), then watch the next
cycle's log. Daemons do not hot-reload. Section D's merge date is the new window boundary: record it in the Progress
log and in the refinement log (Task 24).

**Shared checks (every section exit).**
- G1: `python -m pytest -q` in the worktree: all pass (the known flake `tests/test_scan_timeout.py` may be re-run once).
- G2: `ruff check .` and `ruff format --check .` clean on touched files.
- G3: `mypy src` clean.
- G4: the fences: `python -m pytest -q tests/test_regime_fence.py tests/test_eval_skills.py tests/test_web_fence.py tests/test_value_fence.py tests/test_news_fence.py tests/test_spreads_fence.py tests/test_hedge_fence.py tests/test_mastermind_b1_fence.py tests/test_mastermind_b2_fence.py tests/test_community_fence.py tests/test_store_isolation.py tests/test_config_keys.py` all pass. If a schema in an API response changed, `tests/test_openapi_current.py` too (regenerate `docs/web/openapi.json` as its message says).
- G5: the window hashes. At A0 and at the exit run
  `python -c "from src.claude import fact_context as f; from src.mastermind import prompts as p; print(f.context_version(), f.prompt_hash('review'), f.prompt_hash('roll'), p.prompt_hash())"`.
  Every section but D: identical. Section D: record the four new values in the Progress log.

### A0. Worktree setup (start of every section)

- [ ] `df -h /System/Volumes/Data` shows at least 6 GiB free; otherwise stop.
- [ ] `git worktree add .claude/worktrees/week-review-<letter> -b fix/week-review-<letter> main`
- [ ] Symlink the main `.venv` (and `web/node_modules` if the section touches `web/`) into the worktree; run
  `python -c "from src.storage.db import init_db; init_db()"` there.
- [ ] Baseline: `python -m pytest -q` in the worktree; record the pass count and the G5 hashes in the Progress log.

---

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| Rulings R-1..R-26 | accepted (defaults) | - | - | 2026-12-22 | operator go-ahead 2026-12-22; defaults as written |
| A0 baseline | done | 3ab7ae29 | 8243 passed, 1 skipped (650 s); G5: `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4` | 2026-12-22 | worktree `.claude/worktrees/week-review-a`, branch `fix/week-review-a`; spec and plan added as the first commit |
| 1 restart validates first | done | 868a0f2f, 580acc2e | focused: `tests/test_launchd.py` 49 passed (13 new across Tasks 1-2 and the verification fix); exit gate G1-G5 below | 2026-12-22 | R-1/R-2 accepted. `check-config` also tries `src.engine.vrp_lane.config_error()` (silent only while that module is missing; a missing dependency inside it warns); a crashing checker warns `could not check`. Extra stub-interpreter tests run a copy of `ibkr` against a fake `.venv/bin/python` in tmp (nothing real runs): bad config -> exit 1 and only `check-config` called; failed stop -> start still called; the order check-config, stop, start |
| 2 stop needs no config | done | 684e3674, 580acc2e | focused: `tests/test_launchd.py` 49 passed; **Section A exit (2026-12-22): G1 8256 passed, 1 skipped (baseline 8243 + 13 new); G2 ruff check clean, ruff format clean on touched files (3 untouched files fail repo-wide format at baseline: `src/notify/formatters.py`, `tests/test_api_community.py`, `tests/test_scoreboard_lines.py`); G3 mypy src clean (480 files); G4 fences 200 passed; G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`, identical to A0** | 2026-12-22 | `_fallback_port` reads `LIVE_TRADING` through `Secrets()` (env / `.env`); the single warning goes through a module logger. Test fakes `GatewayRestarter` and runs the real `_stop_loaded_gateway` path. Fallback-port tests set `LIVE_TRADING` explicitly so the operator's `.env` cannot change them |
| B0 baseline | done | e90dca07 | 8256 passed, 1 skipped (656 s); G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4` (= Section A's) | 2026-12-22 | **Stacked** (operator instruction 2026-12-22, Section A not merged): worktree `.claude/worktrees/week-review-b`, branch `fix/week-review-b` from `fix/week-review-a`, not from `main`. Merge order A, B, C. Section B is run as two implementer dispatches (Tasks 3-5, then 6-9), one at a time |
| 3 CSP and trial spread caps (R1a, R1b) | done | b283a88f | focused: tests/test_premium_trial.py, test_strategies.py, test_engine.py, test_universe_consumers.py, test_config_keys.py, fences: 274 passed; 95 files that name the CSP/gate functions: 2413 passed after fixture fixes | 2026-12-22 | R-3, R-7 accepted. New keys `cash_secured_put.max_spread_pct` 8.0 (absent = no put-only cap) and `premium_trial.max_spread_pct` 6.0 (absent = 6.0, in `PremiumTrialCfg.KEYS`). `analytics/liquidity.csp_spread_pct` is the single percentage (OptionQuote.spread_pct rounding; a zero bid reads 200%, a missing side None) plus `csp_spread_wide`; the generator adds `illiquid_spread_wide` once, the engine mirrors it for an opening CSP from `quote_bid/ask` (missing quote adds nothing). `covers()` and the sizer share `premium_trial.trial_spread_ok`. Fixtures narrowed (same mids, ~4.5% spread) in test_strategies and test_universe_consumers `_put_quote`, and the trial tests' `short()` carries a 3.3% quote, because they pinned a 9.09% put or a quoteless trial lot; `liquidity_limits_summary` takes an optional `spread_cap` so the rejection log shows 8% |
| 4 delta-edge margin (R2) | done | 284ea82d | focused: test_strategies, test_engine, test_premium_trial, test_envelope_gate, test_regime_sizing_integration, test_scale_in_gate, test_tech_cap_stacking and 7 more that name the gate: 398 passed; all 95 files naming the gate/generators plus test_config_keys, 3 fences and the label parity test: 2465 passed | 2026-12-22 | R-7 accepted (absent keys read 0.0, per the brief). `delta_margin(greeks_source, csp_cfg)` and `margin_band` live in `strategies/_evaluation.py` (engine imports them; the package `__init__` is empty, so no cycle); bounds are rounded to 9 places so 0.20 + 0.015 is exactly 0.215. Margin applies to a cash-secured put only (not CC, roll or sleeve). Existing tests that sat on the old band edge changed deliberately: `tests/test_engine.py::_candidate` default delta -0.20 -> -0.25 (and 7 explicit -0.20 CSP candidates in that file), `tests/test_assessed_contracts.py` `_quote` and `_candidate` defaults -0.20 -> -0.25, `test_sorted_by_roc_desc` q2 -0.20 -> -0.30; send-time quote deltas left at -0.20 (plain band) |
| 5 send-time spread and IBKR delta (R1c, R3) | done | 02fa1714 | focused: test_engine, test_execution, test_bottoming, test_live_cutover, test_reason_label_parity, test_config_keys, fences and the 122 files naming the gate/executor: 2936 passed after fixture fixes; then a full `pytest -x -qq tests` run ended with no failure line (the -qq run prints no count); mypy src clean (480 files); G5 unchanged `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4` | 2026-12-22 | R-3, R-7 accepted. `validate_live_quote` adds `live_spread_wide` (opening put or covered call; ROLL exempt; cap `live_execution.max_live_spread_pct`, absent = 10.0, 0/null = off; `csp_spread_pct`) and `live_greeks_required` for an opening put with no IBKR delta in paper (`require_ibkr_delta_at_send`, absent = true; said once with the live rule). Labels added to both Python maps only (`web/` holds none); `live_greeks_required`'s phrase reworded in both because it is no longer live-only. Rejected-order detail now shows the live spread. Existing tests changed deliberately: the mock ticker market in `test_execution._make_mock_ib` and `test_live_cutover._make_mock_ib` 1.44x1.60 (10.5%) -> 1.46x1.58 (7.9%, same mid; one chase expectation 1.49 -> 1.50), `test_live_cutover` mock now carries IBKR greeks, `test_execute_candidate_no_greeks_entry_iv_none` turns the new key off to keep testing the degradation, `TestValidateLiveQuote::test_passes_when_live_delta_missing` and `test_paper_mode_allows_fallback_greeks` now assert the covered-call path and the key-off path, `test_bottoming::test_a_missing_live_delta_does_not_trigger_the_signal_lot_cap` now expects `live_greeks_required` as the only reason |
| 6 scan priority (R4) | done | 6f7da430 | focused: tests/test_scan_priority.py (7 new: ties by list then alphabet, retry/floor first, empty list = today's order, bad value reads empty, budget only demotes, two end-to-end budgeted runs), tests/test_scan*.py, test_regime_scan_wiring, test_daily_full_sweep, fences (regime, eval_skills, web) and test_config_keys: 183 passed | 2026-12-22 | R-7: code default `[]`, example carries the list. Only the budget branch's sort key changed (`scan_order_key`); the no-budget `else` branch is untouched. A non-list value reads as `[]` (off) instead of failing config load. Brief's "0-second budget" test is not literally possible (budget 0 takes the `else` branch), so `test_the_budget_only_demotes_never_promotes` checks the ordering invariant and two end-to-end runs with a 0.65 s budget check which names are fetched |
| 7 entry chase (R5) | done | ce7675b7 | focused: tests/test_execution.py 68 passed (7 new: four steps at 40 s, the concession cap, the premium floor, a failed re-gate cancels, step log, closes/rolls keep the old chase, a bad block falls back; plus `concession_floor` unit test), and the 733 tests of every file naming execute_candidate / order_builder / reprice / ExecutionCfg / fill_timeout, test_config*, test_scan*, test_store_isolation: all passed; fences and test_config_keys green | 2026-12-22 | R-4: new `execution.entry_chase`, read only by `executor.py` (a test asserts no other module names it); `entry_chase` obeys `reprice_enabled`. Deviations: (1) `ExecutionCfg.entry_chase` is `EntryChaseCfg \| None` with a before-validator, so a bad block reads None and entries use the old `reprice_*` keys (brief: typed `EntryChaseCfg`; the prompt's rule was never raise into the executor). (2) The step re-quote is a new `_refetch_quote` (bid, ask AND greeks, no re-qualify) because the re-gate needs a delta; `_refetch_bid_ask` stays for the old fallback path and `position_manager`. (3) A `_now()` seam replaces `loop.time()` in the entry wait so a test can run 7 minutes on a fake clock. (4) The live-confirmation wait still uses `fill_timeout_minutes`. Existing tests changed: `_entry_cfg(chase=True)` and `test_execute_candidate_chases_fill_by_repricing` now set an `entry_chase` block (interval 0 via `model_construct`, since the shipped floor is 10 s) because a MagicMock block would silently take the old path; `test_a_fill_during_the_requote_is_not_modified` and `test_an_exception_after_placement_keeps_the_row_submitted` patch `_refetch_quote` (was `_refetch_bid_ask`); assertions unchanged. `orders.detail` is unbounded Text; the step log is capped at 1,800 chars anyway and appended after the terminal text so `startswith(...)` readers still match |
| 8 open-IV flag (R8) | done | e3994da5 | focused: tests/test_open_iv_flag.py 13 passed (the 7 brief tests plus prior_iv skipping flagged rows, non-IBKR greeks, covered calls, never-raises, no order link, report label), test_config_keys, test_iv_sanity, test_sizing_counterfactual, fences; plus 1,507 tests of every file naming record_envelope_verdicts / run_scan / regime.actions / iv_history / sizing_actions and test_scan*: passed | 2026-12-22 | R-5: flags on EITHER ratio, before 10:00 ET, no `enforce` key. ATM IV = the card's `current_iv` (percent) against `quote_iv` (decimal, only when `greeks_source == "ibkr"`) and `prior_iv` (decimal). Counterfactual check (stop condition): a `deterministic == sent` row with no order has `withheld = 0` and resolves at 0; the key is per name (`csp:SYM:open_iv_flag:day`), and `link_order` joins only rows whose `record_key` is the candidate id, so a fill can never turn it into a withheld-contracts row (test). Called in the scan AND the ticker deep-dive (`where` is not part of the key, so one row per name per day across both); the cutoff reads the scan's `now`. `scripts/sizing_report.py` labels the kind "flag only" (it would otherwise read "sent smaller") |
| 9 trial spread penalty (R6, optional) | done | 4da61b74 | focused: tests/test_premium_trial.py 54 passed (6 new: near-tie goes to the cleaner lot, penalty 0 is score order, absent key reads 1.0, first 2 points free, a trial lot never ranks above an ordinary put, a mistyped value switches only the trial off) and the 847 tests of the 34 files naming validate_candidates / premium_trial / PremiumTrialCfg plus test_engine, test_config_keys, test_sizing_counterfactual and the fences: all passed | 2026-12-22 | R-6: built. `premium_trial.rank_spread_penalty` (1.0, `_KeyedCfg` KEYS, 0-10); `premium_trial.rank_score` is pure; in `validate_candidates` only the walk key changed: `(is trial, 0)` for an ordinary put (stable, so score order and ahead of every trial lot) and `(True, -rank_score)` for a trial lot, applied only when the trial is on and the penalty is above 0 (otherwise the old stable order, byte for byte). Uses `csp_spread_pct` (Task 3). Candidates are still expected pre-sorted by score; the walk re-sorts only the trial lots among themselves |
| B exit gate | done | 4cad9c27..HEAD | G1 8317 passed, 1 skipped (baseline 8256 + 61 new); G2 `ruff check .` clean, `ruff format --check` clean on touched files except `src/notify/formatters.py` (already unformatted at baseline, on a line this section did not touch); G3 `mypy src` clean (480 files); G4 fences + `test_reason_label_parity` + `test_config_keys` 204 passed; G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`, identical to A0 | 2026-12-22 | Controller rulings: absent-key rules per the briefs (`cash_secured_put.max_spread_pct` absent = no put cap; `delta_edge_margin*` absent = 0.0) and R-7 for the rest (10.0, true, 1.10, 1.15, "10:00", 6.0, 1.0). `csp_spread_pct` reads a zero bid as a 200% spread (accepted: it only refuses more). R3 makes a put with no live IBKR delta unsendable in paper by default (intended; all six study-week fills had one). `execution.entry_chase` is typed `EntryChaseCfg | None`: a bad block falls back to the `reprice_*` chase; an absent block reads the shipped values, so entries chase differently after the restart when `execution.reprice_enabled` is true (it is in the example). Task 6's "0-second budget" test is replaced by ordering-invariant and two budgeted end-to-end tests (budget 0 takes the untouched else branch). Task 8 is also called in the ticker deep-dive; `scripts/sizing_report.py` labels the row "flag only" |
| C0 baseline | done | 2a3028ba | B's exit G1 (8317 passed, 1 skipped) stands as the baseline: this tree is B's final tree plus nothing (the worktree is created from `fix/week-review-b` at the commit that only touched this file's Progress log); G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`; entry checks C1 (`max_spread_pct` in `premium_trial.py`), C2 (`WAIVABLE` = the two reasons), C3 (`gate_open` runs, reads False) hold | 2026-12-22 | **Stacked**: worktree `.claude/worktrees/week-review-c`, branch `fix/week-review-c` from `fix/week-review-b` (B is not merged); merge order A, B, C. Section C is run as three implementer dispatches, one at a time (Tasks 10-11, then 12, then 13-14). No separate baseline pytest run: no code has changed since B's G1 |
| 10 RV* and the lane floor | done | 0627a962 | focused: tests/test_analytics.py (4 new `TestRobustRv`), tests/test_fair_value.py (3 new tests, 9 cases), test_eval_skills, test_regime_fence green | 2026-12-22 | `robust_rv` lives in `realized_vol.py` (median via `statistics.median`; None when any window is None; an empty `windows` also reads None). `lane_min_credit` uses `bs_price` at its default r (0.05), the same as `min_credit_for`; it also returns None when the BS value is 0 (a floor that cannot be priced is not a floor). `ratio <= 0` reads None too. Tests for `robust_rv` sit in `tests/test_analytics.py` beside `TestComputeRealizedVol` (the file that covers it) |
| 11 lane rules and record | done | 250bcaa4 | focused: tests/test_vrp_lane.py 51 passed (new), test_regime_fence, test_eval_skills, test_web_fence, test_store_isolation, test_config_keys, test_openapi_current, test_launchd, test_premium_trial, test_fair_value, test_analytics and the other fences: 408 passed; the 81 files naming TradeCandidate / model_dump plus test_launchd: 2228 passed; ruff clean, mypy src clean (482 files); G5 unchanged | 2026-12-22 | R-8, R-11, R-12, R-13, R-14 as written. Rulings: `qualifies` takes `1 <= contracts <= cfg.contracts` (as the trial's `covers`), not equality; `VrpLaneCfg.mode` reads a YAML bare `on`/`off` (loaded as booleans) as the word, and `vrp_lane_configured_on()` counts `True`; `get_vrp_lane_cfg()` raises on a non-mapping block and `vrp_lane_configured_on()` never raises; the kill record is two `system_settings` keys (`vrp_lane_kill`, `vrp_lane_reset`; `trip` keeps the first reason; `killed()` reads a blank stored row as `tripped` and an unreadable store as `unreadable`; `last_reset()` is None when absent/unreadable); `lane_book` counts lots (not contracts) per name, working or still held, consuming held shorts in order id; `lane_order_ids` raises when unreadable (a caller sizing the kill must not read an empty list); `kill_reasons` trips `vrp_lane_loss` at or beyond minus 0.4% of net liquidation and when net liquidation is not positive (fail closed); `has_room` is False when the block does not load. `TradeCandidate` is in no OpenAPI response, so `docs/web/openapi.json` is unchanged. `tests/test_launchd.py` stubs `src.engine.vrp_lane.config_error` in the three tests that now reach the real module, and a new test pins the real warning. No `SETUP.md` change yet: the lane is not operator-facing until Task 12/14 |
| 12 lane in the generator and the gate | done | b77457aa | focused: tests/test_vrp_lane.py 98 passed (47 new), test_premium_trial, test_reason_label_parity, the 40 test files naming validate_candidates / screen_csp_candidates / record_scan_actions / put_day / sizing_report / format_auto_trade (1,178 passed), the scan tests and the fences (regime, eval_skills, web, store_isolation, config_keys, mastermind b1/b2, hedge, value, spreads, news: 292 passed); ruff check . clean, ruff format clean on touched files, mypy src clean (482 files); G5 unchanged | 2026-12-22 | Rulings (decisions from the coordinator): an ordinary lot that passes every gate is never tagged or resized: the generator tags a lane lot, and sizes it to `min(contracts, cfg.contracts)`, only when the lot would otherwise be refused on a lane-waivable reason (reasons exactly `[premium_below_fair_value]`, or none with IV/RV under `iv.min_iv_rv_ratio` or IV rank under `iv.min_iv_rank`), read as the trial reads `trial_lot`; RV* once per symbol per call, and not at all for an ordinary lot; a missing RV*, ATM IV or floor means no note. In `on` the generator clears the reasons, in `record` it keeps them. The engine waives only when `effective_mode` reads `on` (read once per pass, and only when a candidate carries a note; `covers` gained an optional `mode=` for this, same answer); an unreadable `lane_book` waives nothing; lane lots walk after ordinary and trial lots, best score first; a lane lot never displaces an ordinary or trial put on its name and takes no guaranteed floor; `has_room` is fed from the book plus the batch's own lane lots (count, collateral, per name) else `vrp_lane_limit`; at send time the batch is `sending`. `premium_trial.settings()` returns None while `vrp_lane_configured_on()` (R-9). Deviations: `record_lane_actions` takes an optional keyword `net_liq: float | None = None` beyond the brief's signature (`qualifies` needs it; the scan passes `account.net_liquidation`; None qualifies nothing, fail closed); it skips a name already recorded today and stops at `max_new_per_day` names counting rows already written. `record_scan_actions` no longer records a lane lot's one-contract size as a regime trim (the trial's exemption, extended). `vrp_lane_limit` is bookkeeping in `put_day._BOOKKEEPING` beside `premium_trial_limit`. `sizing_report` labels the kind `vrp_lane_record · lane record`; `summarize` is unchanged (a record row is a never-sent counterfactual, valued like any, and is not a Claude or regime override). The card line is in `_size_line` and the auto-queue notification. No new config key, no new table, no SETUP.md / CLAUDE.md change (Tasks 13-14). The two trial tests live in tests/test_vrp_lane.py beside the lane's other tests. |
| 13 lane kill, reset, status | done | 12967522 | focused: tests/test_vrp_lane.py 118 passed (20 new for Task 13, RED first: ImportError on `vrp_lane_kill_check`), test_eod, test_eod_idempotency, the 19 other test files naming eod_report, test_premium_trial, test_launchd and the fences (regime, eval_skills, web, store_isolation, config_keys, reason_label_parity): 390 + 338 passed; ruff check and format clean, mypy src clean (482 files); G5 unchanged | 2026-12-23 | Deviations from the brief: (1) `vrp_lane_kill_check(today, *, positions=None, net_liq=None) -> list[str]` is synchronous and posts nothing itself (the EOD's Telegram send is async); it trips the kill and returns the reasons, and the async `_vrp_lane_kill_step(today, positions, account)` calls it in a thread and posts the one plain line to the account thread (`send_notice`; a send failure is logged and leaves the kill tripped). The two keyword arguments let the EOD hand in the live positions and net liquidation; omitted, the check reads the latest stored position and portfolio snapshots. (2) The check does nothing when the lane is `off` or the kill is already stored (so a tripped lane posts once, not nightly) and trips nothing when net liquidation is unknown or not positive (a data failure is not a loss; the gate's own read of an unreadable kill record is tripped). (3) Marked P&L of an open lot is the matching position's unrealised P&L (one broker position marked once); a part-closed lot's closed part counts as marked, not as a closed lot; an open lot with no matching position is marked 0 and logged. (4) A reason string stored is `"+".join(reasons)`. (5) `src/storage/vrp_lane.py` gains `killed_on()` (the ET day the kill was stored) for the status command only. (6) `status` reads the gate through `stabilisation.gate_open` and shows the reasons only when shut; its open collateral counts working lots only (no broker positions in a no-IBKR command) and says so. Docs: SETUP.md (§5 rows for the `income.vrp_lane` block, §18 "The robust-RV lane" and a scripts row), ARCHITECTURE.md (storage and scripts rows, the eod_report row), STATUS.md. No CLAUDE.md change (Task 14) |
| 14 lane pre-registration and CLAUDE.md | done (CLAUDE.md pending) | 5f8e2655 | docs only: ruff/mypy unchanged; focused fences (regime, eval_skills, web, store_isolation, config_keys, reason_label_parity) and tests/test_vrp_lane.py green; G5 unchanged (111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4); Step 3 (the Section C exit gate G1-G5) is the coordinator's, unticked | 2026-12-23 | CLAUDE.md edit prepared as a patch, not applied (operator to confirm): `/private/tmp/claude-501/s/862051202529/scratchpad/claude-md-task14.patch` (the brief's replacement paragraph verbatim plus a docs-table row for the pre-registration; `git apply --check` from the worktree root passes; the proposed file has exactly one "No other lot is exempt", inside the new paragraph). The commit subject therefore drops the CLAUDE.md clause. The `validate_candidates` docstring already named both exemptions accurately (Task 12): unchanged, no code change. Rulings in the pre-registration where the brief was silent: the 5th-percentile, worst-lot and win-rate bars read the resolved lots themselves and the week-cluster bootstrap (10,000 resamples) gives intervals a person reads, deciding nothing alone; "sessions" are the distinct NY sessions on which a lot opened and "weeks" the distinct NY Monday-Sunday weeks; an assigned lot is valued at its expiry value (the kill reads premium kept, listed as a limit); the control is the ordinary puts opened on the same sessions, a comparison and not a bar; no code computes the bars yet (no report script) |
| C exit gate | done | 30428508..HEAD | G1 8448 passed, 1 skipped (B exit 8317 + 131 new; 667 s); G2 `ruff check .` clean, `ruff format --check` clean on all 24 touched .py files; G3 `mypy src` clean (482 files); G4 fences + test_reason_label_parity + test_config_keys + test_vrp_lane: 322 passed; G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`, identical to A0/B0/C0. Review Focus 3 and 4 tests present and green (`test_a_shut_gate_keeps_the_lane_in_record`, `test_a_mistyped_lane_block_that_says_on_still_turns_the_trial_off`, `test_ordinary_lots_are_byte_identical_with_the_lane_off`, `test_one_lane_lot_per_name_within_a_batch`, `test_at_send_time_a_queued_lane_lot_does_not_count_against_itself`, `test_an_unreadable_lane_book_waives_nothing`). The lane ships `mode: record`, `start_date: 2026-12-23`; CLAUDE.md is NOT edited (patch prepared, operator to confirm, see row 14) | 2026-12-23 | Stacked on fix/week-review-b (unmerged). Merge order A, B, C as a fast-forward chain. |
| D0 baseline | done | 16054700 | C's exit G1 (8448 passed, 1 skipped) stands as the baseline: this tree is C's final tree (no code changed); G5 `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`; entry checks D1 (`vrp_lane` in schemas.py), D2 (`taken < _close_instant` once), D3 (`"missing", "budget"` once) hold | 2026-12-23 | **Stacked** (operator instruction 2026-12-23, nothing merged yet): worktree `.claude/worktrees/week-review-d`, branch `fix/week-review-d` created from `fix/week-review-c` (C is unmerged), not from `main`. Merge order A, B, C, D as a fast-forward chain. CLAUDE.md is not edited by any task in D, E, F or G (operator instruction): each change goes to a patch file in the scratchpad (`claude-md-<section>.patch`), applied after the Task 14 patch. Section D is built in four dispatches (Tasks 15-17, 18-19, 20-22, 23-24). |
| 15 MM-1 regime freshness | done | b24b17fb | focused: tests/test_market_state.py 25 passed (4 new, RED first: 2 failed before `_fresh_after` existed), test_mastermind_b1_fence, test_mastermind_context, test_regime_fence, test_eval_skills green; G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 b184f937c2f4` (context_version changed, the other three not) | 2026-12-23 | `scheduler.intraday_loop_minutes` is the real path (`SchedulerCfg`, default 15; `get_config().scheduler`). `market_state.py` gained the `get_config` import (src.common.config only). No existing test changed: the old stale tests (Nov 18 21:00Z, Nov 20 16:45Z) are earlier than 15:40 ET so still stale. The half-day test checks `_fresh_after` directly (13:00 close gives 17:40Z). **Window-opening: `context_version` changes.** |
| 16 MM-2 amendment budget | done | e901c8b8 | focused: tests/test_mastermind_check.py + tests/test_launcher_mastermind.py 75 passed (6 new, RED first: 8 failed incl. the 2 updated); with the 13 fences and the 22 other files naming run_intraday / amend_budget / _mastermind_due / brief_view: 782 passed; ruff check clean, mypy src clean (482 files); G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 b184f937c2f4` (unchanged by this task) | 2026-12-23 | `governor.calls_left(kind, plan_day, *, intraday, session)` matched the brief, so it is called inside `mastermind_session()` right after the `has_brief` check and before the trigger read (a spent budget touches nothing else; the trigger stays unconsumed). `amend_budget_spent` counts rows with non-empty `trigger_ids` JSON as intraday and uses the governor rule, reading `get_config().mastermind`. Two existing tests changed because they pinned the old behaviour (a `missing`/`budget` run per spent poll): `test_the_amendment_budget_is_shared_with_intraday` (now one such run, from the non-intraday call) and `test_only_two_amendments_a_day_come_from_triggers` (the third poll opens no run). The launcher tests live in `tests/test_launcher_mastermind.py` (the existing file; no `test_start_mastermind.py`). |
| 17 MM-4 falsifiers | done | 08081dc6 | focused: tests/test_mastermind_plan.py, test_mastermind_check.py, test_mastermind_context.py 82 passed (RED first: 22 failed, the new tests plus every `_triggers` user until `trigger_kinds` existed); with the 13 fences and 22 other Mastermind / episode / rung / brief_view / launcher / market_state files: 729 passed; ruff check clean, mypy src clean (482 files). G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` (context_version changed at Task 15, prompt_hash now; review and roll unchanged) | 2026-12-23 | `level_symbol` is the real name (plan.py); a Falsifier holds the positional id, so the key is read as `shown[falsifier.fact].key`. A level with no name/gex shape (level_symbol None) is also not the item's own and is removed. New `trading_read.trigger_kinds(ids)` (the Mastermind's one trading-database reader, plain `mode=ro` SQL) and `amend.consumed_trigger_ids(day)`; `consumed_trigger_id` kept (max of the set). The index-shock test reads the kinds of the ids already consumed today, and dropped shocks are never recorded (so they re-read and re-drop each poll). `PROMPT_VERSION` `2026-12-b2.4` -> `2026-12-b2.5` once; three tests pinning the old string updated (`test_mastermind_context.py::test_the_prompt_hash_is_the_modules_bytes`, `test_mastermind_brief.py::test_the_prompt_version_was_bumped`, `test_mastermind_hp_letter.py::test_the_prompt_version_moved_and_the_hash_follows`). The falsifier prompt sentence is shared by the brief and the amendment (`_item_rules`). **Window-opening: B2 `prompt_hash` changes.** |
| 18 MM-3 logs and fact-build timeout | done | af9738f2 | focused: tests/test_mastermind_brief.py 28 passed (4 new + 1 config assertion in test_mastermind_store, RED first: 4 failed), test_mastermind_store, test_mastermind_check, test_launcher_mastermind, test_config_keys and the 13 fences green; ruff clean, mypy src clean; G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | `facts_timeout` needs no whitelist (`close_run` stores any cause truncated to 20 chars; no UI labels causes). `build_with_deadline` is a PEP 695 generic (ruff UP047). Phase `start` and `end` lines live in `governor.open_run` / `close_run` (so the budget, oversize and error paths log too); the other phases in `brief.log_reply` / `log_validated`. `reply (<status>, <ms>)` uses the last attempt's cause (`ok` when none) and the summed latency of all attempts. `validated` is logged only when a reply was read. `scripts/run_mastermind.py` needed no change: `setup_logging` sets the root logger from `logging.level` (INFO) and `src.mastermind` loggers have no level of their own, so INFO reaches `logs/mastermind.log` (stdout) and `system-mastermind.log` |
| 19 usage-limit retry | done | daaaf162 | focused: tests/test_launcher_mastermind.py 35 passed (5 new, RED first: 5 failed), tests/test_brief_view.py 27 passed (2 new), test_mastermind_store, test_config_keys and the 13 fences green; ruff clean, mypy src clean; G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | R-16 as written. Rulings: the retry interval runs from the later of the last usage retry and the newest run's `finished_at` (so the first retry waits the interval too, and R-12's immediate retry run also defers it); `last_retry_at` is `time.time()` epoch seconds, kept in the state dict under `brief_usage_retry` and persisted as a float (the state type widens to `dict[str, Any]`; the reader drops a non-numeric stamp); plan day = `next_session(state['brief'])`, as R-12; `_latest_brief_run` (the tick's reader) returns None when any run of the day is `ok`, so a later `missing` row can never trigger a retry after an `ok` brief; `RunView` gains optional `started_at` / `finished_at` (defaults None, filled only by `latest_run`; `runs()` unchanged). `usage_retry_until_et` joins the `_times` validator, so a bad value fails config load like `brief_time`. No spawn in tests: the `_Spawner` stands in for `_start_mastermind` |
| 20 episodes look back | done | 28f67d0f | focused: tests/test_record_episodes_script.py 3 passed, tests/test_episodes.py (1 new) and tests/test_eod_idempotency.py (1 new, 3 expectations moved) green, RED first (collection error on the missing script); G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | `last_sessions(today, count=5)` lives in `eod_report.py` (constant `EPISODE_LOOKBACK_SESSIONS`); the EOD records `sorted({*last_sessions(today), *missed, today})` oldest first. Existing tests moved: `test_missed_sessions_get_their_episodes_recorded` (now 7-11 Dec, then 14 Dec), `test_a_failed_catch_up_day_does_not_stop_the_rest` (6 calls), `test_a_clean_run_adds_no_missed_line` (the five sessions plus today). `scripts/record_episodes.py --day` is repeatable, deduplicates and runs oldest first, and calls `init_db()` only. Step 6 done after the merge (2026-12-23): `python -m scripts.record_episodes --day 2026-12-10 --day 2026-12-11` wrote 12 + 7 = 19 episodes |
| 21 daily health line | done | b6dd8fba | focused: tests/test_mastermind_health.py 9 passed (RED first: collection error), tests/test_brief_view.py, test_eod.py, test_eod_idempotency.py and the 13 fences green; ruff clean, mypy src clean; G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | The EOD runs after the close of `today`, so `health(today)` is the plan day of the same session (the brief written the evening before, today's check and amendments); stated in the formatter docstring and ARCHITECTURE.md. `late` per R-16 uses the earliest `ok` brief run's `finished_at` (>= 07:00 ET on the plan day). `grounding_removed` sums `ungrounded`, `invalid_ids`, `thesis_sentences` and `notes` over the day's CLI brief and amendment rows that did not fail (item-drop counts such as `bad_lots` are not grounding removals). Absent or unreadable store reads None ("record unreadable"). Line omitted (None passed) when `mastermind.enabled` is false; a failing read leaves the message unchanged. `format_mastermind_health` imports `HealthView` only under TYPE_CHECKING. Tests live in the new `tests/test_mastermind_health.py` |
| 22 plan items follow the universe | done | 8be48e67 | focused: tests/test_mastermind_context.py 22 passed (3 new, all PASS on first run as the plan expected); ruff clean; G5 `cb8b9c9f87ad 501728c4184c 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | Test only; `context.brief_names` needed no fix. The held-name test seeds a stock position through the existing `_snapshot` helper and checks the item survives `validate_items`. No doc change beyond STATUS.md |
| 23 reviewer prompt (prose, lane F7) | done | a4140665 | focused: tests/test_strategist_cleanup.py (4 new, RED first: 4 failed against the old strategist.py), tests/test_plan_context.py, the 13 fences and the prompt-touching suites 529 passed; ruff and mypy clean; G5 `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` (review hash `501728c4184c` -> `92a4d5e555aa`, the other three unchanged) | 2026-12-23 | Every named `_NAME_PROSE` entry was present as the brief said (BE's was a two-line entry). A lane lot's F7 replaces the plain "passed ... fair value, IV" line (it would be false for it) and a lot with both tags shows the trial's line then the lane's; the lane line quotes `min_credit` ($/share), `rv_star` (%) and `iv_rv_star` from the note and does not mention the delta cap, the cut or the size. `PROMPT_VERSION` `2026-12-16.1` -> `2026-12-23.1` (pinned in tests/test_plan_context.py). ARCHITECTURE.md's two version mentions and STATUS.md updated; `docs/archive/UNIVERSE_RESEARCH.md` left (archive) |
| 24 refinement protocol and issues report | done | ba217c17 | focused: tests/test_mastermind_issues.py 11 passed (RED first: collection error on the missing script), tests/test_brief_view.py, test_mastermind_health.py and the 13 fences 251 passed; ruff and mypy clean; G5 `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` unchanged by this task. Step 4 (the Section D exit gate) is the orchestrator's, unticked | 2026-12-23 | `brief_view` gains `PlanStat`, `FlagView`, `week_runs`, `week_plans`, `week_flags` and a public `GROUNDING_KEYS`. The 08:45 check stores flags `{symbol, cause, detail}` and every falsifier's state, so `FlagView` is per day: flags by cause, falsifiers `fired` and `held`, what could not be read; the item each fired is not stored by name (the falsifier id is the brief's positional id), so the report counts fired falsifiers per day, not per item. `no_falsifier` is stored inside `mm_briefs.dropped`, so `PlanStat` splits it out (it is not a drop). Lateness is derived (a brief `ok` finished at or after 07:00 ET), so `week_runs` fills the run times. The claim audit's findings are not in the store: the report says to read them by hand. The CLAUDE.md docs-table row is the patch `claude-md-D.patch` (applies after `claude-md-task14.patch`); the real CLAUDE.md is untouched |
| D exit gate | done | 16054700..HEAD | G1 8509 passed, 1 skipped (C exit 8448 + 61 new; 671 s); G2 `ruff check .` clean, `ruff format --check` clean on all 31 touched .py files; G3 `mypy src` clean (482 files); G4 the 13 fences + test_reason_label_parity + test_openapi_current: 205 passed; G5 NEW (window opened by Tasks 15, 17, 23): `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` (context_version changed by Task 15, the Mastermind prompt hash by Task 17, the review hash by Task 23; the roll hash did not change). Real CLAUDE.md untouched; patch `claude-md-D.patch` (docs-table row for the refinement log) applies after `claude-md-task14.patch` | 2026-12-23 | Stacked on fix/week-review-c (unmerged). Operator to-do: after the merge, `python -m scripts.record_episodes --day 2026-12-10 --day 2026-12-11` and note the counts here (Task 20 Step 6); fill the merge date in the window-boundary row and in the refinement log's release 1 row. |
| Section D window boundary | - | 2026-12-23 | G5 new hashes: `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` | merge date: 2026-12-23 | - |
| E0 baseline | done | 94f8eabc | D's exit G1 (8509 passed, 1 skipped) stands as the baseline: this tree is D's final tree (no code changed); G5 (D's new values) `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`; entry checks E1 (`taken=set(marks)` in runner.py:271) and E2 (no `import yaml` in src/community) hold | 2026-12-23 | **Stacked** (operator instruction 2026-12-23): worktree `.claude/worktrees/week-review-e`, branch `fix/week-review-e` created from `fix/week-review-d` (D unmerged). Merge order A, B, C, D, E. Section E is built in two dispatches (Tasks 25-27, 28-29). |
| 25 U-1 archive | done | ca35660f | focused: tests/test_archived_tickers.py 2 passed, tests/test_community_run.py (1 new), test_community_fence green | 2026-12-23 | The runner's `_choose` takes a `skip` set (forum names only; typed `--symbols` names are still checked). Header comment of `config/universe_archive.yaml` rewritten (file otherwise untouched); Section F's content copy from the main checkout will overwrite that header, so F must re-apply it. Docs: ARCHITECTURE.md, SETUP.md §24, `How the scan works.md` row, STATUS.md |
| 26 U-2 retry, logs, timeout | done | 17400c9c | focused (RED first: 6 failed): tests/test_community_timeout.py 2, tests/test_launcher_community.py (3 new), tests/test_community_run.py (1 new), test_community_fence green | 2026-12-23 | Existing test `test_a_hung_run_is_killed_and_not_restarted_that_week` replaced by the retry-once and second-kill tests (a kill now retries once by design). `_write_community_retry` keeps `last_slot`; `_write_community_last_slot` (a new slot) drops the retry key. The retry is written before the spawn, so a crash never retries twice; a failed state write means no retry. Timeouts: 30 s per lookup, 2x for the symbol list, 4x for a 100-name price download. Example settings.yaml and ARCHITECTURE/SETUP/STATUS updated |
| 27 U-3 monthly expiry | done | d8a4247b | focused (RED first: 3 failed): tests/test_community_metrics.py 4, tests/test_community_checks.py, test_community_run.py, test_community_fence.py green | 2026-12-23 | Rulings: `best_of_three` is true when two or more strikes were compared (the kept one is the tightest of them), `strikes_checked` is that count (0 when none priced); the three nearest are compared but a strike outside the wheel's delta band is passed over when any of the three is inside it (otherwise the best spread could report a put the wheel would never look at; surfaced by `test_the_facts_are_measured_from_the_quotes`). Ties on spread go to the nearer delta. Existing test changed: `tests/test_community_checks.py` fake chain's near expiry moved from +7 days (Fri 18 Dec, a third Friday, which now wins) to +8 so it still tests 'nearest 21'. A holiday-Thursday monthly is not recognised (falls back, per the brief) |
| 28 rubric and the current-universe section (U-5) | done | 651bf7c7 | focused: tests/test_community_rubric.py 22 + test_community_run.py (2 new), the 13 fences + test_community_* + test_universe_review + test_api_community + test_launcher_community 373 passed; ruff and mypy clean; G5 `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` unchanged | 2026-12-23 | Rulings: Claude is NOT asked about the members (the analyst's call shape is verdict-per-candidate, and a second verdict there could be mistaken for the rubric's): the one line beside each name is written by `rubric.line` from the failing rows, deterministic. Members this run did not already check get facts without option chains (`build_facts(with_options=False)`); the rubric's `baseline` gate applies to every checked name incl. members' `mine` rows. `TickerFacts.move_days_1y` is a float (per the brief); the move-day line is `community.rubric.move_day_pct` passed to `build_facts`. Under 200 daily bars the 1-year figures are None (unmeasured, with a note). Tradability is one SQL over `risk_verdicts` (json_extract; in-band = reasons without `delta_out_of_range` / `dte_out_of_range`; a row with no quote fails); activity counts ET weekdays on which any name has a `risk_gate` row, up to the last 30 (fewer on record = share over those). The ADD reason and the code column read "passes the rubric, liquidity and IV/RV"; the console shows the stored reason text and its own "Worth considering" group word, so no web change (web fixtures keep the old string as test data; the console does not render the new `universe` list yet). Existing tests changed: `test_community_run.py` fake `get_info` gains operating/free cash flow (else every ADD is capped at WATCH by the unmeasured profitability row); `test_community_screen.py` asserts the screened names, not every name, skip per-name history reads (members are read one by one). No CLAUDE.md patch: `rubric.py` is pure inside the existing community fence (imports only `src.common.config` and its schemas; `test_community_fence.py` green) and no doc-table row applies |
| 29 U-4 universe review liquidity | done | 85db7d88 | focused: tests/test_universe_review.py (2 new, 1 changed to seed `risk_verdicts`), test_web_fence.py green; ruff and mypy clean | 2026-12-23 | `_quotes` reads in-band `generator` rows' `liquidity` JSON (a row with `delta_out_of_range` / `dte_out_of_range` is skipped); `LIQ_DAYS` stays 60 and the docstring says the table keeps 14 days. **Operator to-do (not run, per the live-data rule):** `python -m scripts.universe_report`, then paste the flagged names and their `liquidity_share` / `liquidity_quotes` here. Section E's G1-G5 exit gate is the orchestrator's. **Run 2026-12-23** (`data/reports/universe_review_2026-12-23.md`), liquidity share (quotes) of every `liquidity_fail` name: AAPL 16% (148), AVGO 14% (3223), CRWD 11% (1094), HOOD 12% (1059), META 26% (4166), MSFT 21% (354), NVDA 46% (3736), PLTR 66% (643), SMH 2% (161), SOXL 22% (229), SOXX 0% (53), VST 1% (1224), AMZN 12% (1391), BAC 16% (425), GOOGL 12% (1451), MAGS 0% (395), TQQQ 16% (283); QQQ 100% (3905) passes. List check: share outside `regime.tech_linked` 21% (needs a third): FAIL |
| E exit gate | done | 94f8eabc..HEAD | G1 8547 passed, 1 skipped (D exit 8509 + 38 new; 686 s); G2 `ruff check .` clean, `ruff format --check` clean on all 19 touched .py files; G3 `mypy src` clean (483 files); G4 the 13 fences + test_reason_label_parity + test_openapi_current: 205 passed; G5 identical to D's `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`. CLAUDE.md untouched, no patch for E. | 2026-12-23 | Stacked on fix/week-review-d (unmerged). Operator to-dos: add `community.request_timeout_seconds`, `community.universe_review`, `community.rubric` (and `operator_keeps: [HOOD]` if wanted) to the private `config/settings.yaml`; run `python -m scripts.universe_report` once after the merge and paste the flagged names with `liquidity_share` / `liquidity_quotes` into row 29 (the plan's Task 29 closing step). F must re-apply `config/universe_archive.yaml`'s header comment (Task 25 edited it) after copying the main checkout's file. |
| F0 baseline | done | c2b28204 | E's exit G1 (8547 passed, 1 skipped) stands as the baseline: this tree is E's final tree; G5 `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`; entry checks F1 (`for ix in ("QQQ", "SOXX")` once, eod_report.py:723) and F2 (the main checkout's archive diff is 64 insertions) hold | 2026-12-23 | **Stacked** (operator instruction 2026-12-23): worktree `.claude/worktrees/week-review-f`, branch `fix/week-review-f` from `fix/week-review-e` (E unmerged). Merge order A..F. R-23: the archive's content change is taken from the main checkout READ-ONLY (`git diff --no-optional-locks` on the main checkout, applied here with `git apply`, which keeps Task 25's header comment; the result differs from the main file only in that header) and committed with Task 30; the main checkout's copy is left untouched (the operator discards it at merge: `git checkout config/universe_archive.yaml`). 26 entries before, 35 after (+9). Section F is built in one dispatch (Tasks 30-31). |
| 30 universe docs (W-11) | done | 40c3473c | focused: archive count 35 (nine new: HIMS ASTS SOFI RGTI NBIS BE RKLB MARA TSLL), tests/test_archived_tickers.py, test_universe_review.py, test_effective_universe.py, test_universe_consumers.py, test_community_run.py, test_config_keys.py green | 2026-12-23 | UNIVERSE_RESEARCH.md: the five sections (SOFI, HIMS, TSLL, MARA, RGTI) deleted and the NBIS/ASTS batch bullet and the BE 2026-10-10 bullet trimmed with pointers, one-line entries in a new "Archived — 2026-12-22" section (RKLB had no entry of its own; only its sector-table row remains, untouched). The archive carries no AAPL/MSFT statement: the promotion is from spec §9.1, and the example universe still shows both as dip-watch (stated in the doc). Example universe: header comment only. The `_NAME_PROSE` edit stays in W-15. Step 4 is the operator's at merge. |
| 31 LABU in the LES (W-12) | done | 1b99036e | focused (RED first: tests/test_leveraged_entry.py collection ImportError on `les_indexes`; 6 more failed against the old src, the example's `pullback_only` being an unknown key): tests/test_leveraged_entry.py 17, test_breadth.py, test_envelope_lines.py, test_eod.py, the 25 files that name governing/leveraged_entry/LesCfg green; fences, test_config_keys.py green; ruff and mypy clean; G5 identical | 2026-12-23 | `les_signal` gained `washout_enabled=True` (default = unchanged behaviour; the washout leg is skipped with reason "washout leg off for this ETF" when False); the EOD computes it per index from `washout_applies` and also passes no breadth; the EOD LES line shows breadth `n/a` for XBI. **DEVIATION / concern: `envelope.governing` NOT changed** (the brief said add `LABU: XBI` and STOP if it changes an envelope measure for an existing name): `shock.name_move` would price a held LABU at 3 x beta(XBI) x move instead of the current `min(beta(LABU), 3) x move`, and while XBI has no history `betas()` falls back to 1.5 (flagged), so a held LABU would be measured at 4.5x; `tests/test_shock_inputs.py::test_the_envelope_block_parses_to_the_shipped_defaults` also pins the example to the code defaults. The LES works without it (an LES LABU buy is envelope-checked on the existing no-governing reading). To add it later: change the example, `RiskEnvelopeCfg.governing`'s default and that test together. Side effects of LABU being a governing key: a held LABU share count is split by the ledger (`portfolio._les_etfs_held`), `regime.context` loads an XBI signal (none until XBI has 201 bars), `reporting/replay.py` and `les_replay` treat XBI as a third index (skipped and named under 201 bars). Step 6 (private `risk_limits.yaml` keys and `python -m scripts.backfill_prices --refetch XBI`) is the operator's after the merge and is in SETUP.md §20. CLAUDE.md: no doc-update-table row demands a change, so no `claude-md-F.patch`; its stock-order paragraph says "TQQQ/SOXL share buys" and could read "TQQQ/SOXL (and LABU)" at the orchestrator's choice. |
| F exit gate | done | c2b28204..HEAD | G1 8554 passed, 1 skipped (E exit 8547 + 7 new; 683 s); G2 `ruff check .` clean, `ruff format --check` clean on all 10 touched .py files; G3 `mypy src` clean (483 files); G4 the 13 fences + test_reason_label_parity + test_openapi_current: 205 passed; G5 identical to D's `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`. CLAUDE.md untouched, no patch for F. | 2026-12-23 | Stacked on fix/week-review-e (unmerged). **Deviation (ruling):** `envelope.governing` was NOT given `LABU: XBI` (the plan's example line): it would change `shock.name_move`'s pricing of a held LABU (3 x beta(XBI) x move instead of min(beta(LABU), 3) x move; 4.5x until XBI has history) and `tests/test_shock_inputs.py::test_the_envelope_block_parses_to_the_shipped_defaults` pins the example to the code default; the brief said to stop on such a change. LES works without it (a LABU buy is envelope-checked on the existing no-governing reading). To add it later: change the example, the `RiskEnvelopeCfg.governing` default and that test together (operator ruling). Other consequences of LABU becoming a LES governing key: XBI has no signal until 201 bars (so no LABU buy before then), the replays treat XBI as a third index. Operator to-dos: add `regime.leveraged_entry.governing: {TQQQ: QQQ, SOXL: SOXX, LABU: XBI}` and `pullback_only: [LABU]` to the private `risk_limits.yaml`, then `python -m scripts.backfill_prices --refetch XBI`; at merge `git checkout config/universe_archive.yaml` in the main checkout. |
| G0 baseline | done | 8ed15024 | F's exit G1 (8554 passed, 1 skipped) stands as the baseline: this tree is F's final tree; G5 `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` | 2026-12-23 | **Stacked** (operator instruction 2026-12-23): worktree `.claude/worktrees/week-review-g`, branch `fix/week-review-g` from `fix/week-review-f` (F unmerged). Merge order A..G. Section G is one task, one dispatch (sonnet, effort low). |
| 32 value extra names (W-13) | done | 7917c80a | focused (RED first: 3 new tests failed, `extra_names` an extra_forbidden key): tests/test_value_universe.py, test_value_fence.py, the value commands/dry-run/keep-fresh/service tests, fences, test_config_keys.py green; ruff and mypy clean; G5 identical | 2026-12-23 | Extras are normalised like list names (`normalise_symbol`, then `share_class_primary`), so GOOG -> GOOGL and one already in the universe adds nothing; they join the trading list only (no classification row, no etf flag). No CLAUDE.md patch: the value fence's allowed imports are unchanged. |
| G exit gate | done | 8ed15024..HEAD | G1 8557 passed, 1 skipped (F exit 8554 + 3 new; 688 s); G2 `ruff check .` clean, `ruff format --check` clean on 3 touched .py files; G3 `mypy src` clean (483 files); G4 the 13 fences + test_reason_label_parity + test_openapi_current: 205 passed; G5 identical to D's `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`. CLAUDE.md untouched, no patch for G. | 2026-12-23 | Stacked on fix/week-review-f (unmerged). Operator to-do: nothing needed (`value.universe.extra_names` ships `[]`; add names to the private `config/value.yaml` only if wanted). |
| H review (Opus, whole stack main..fix/week-review-g, 53 commits) | done | n/a (read-only) | 1 Critical, 4 Important, 10 Minor, all verified with probes. C-1: a usage-limit retry after midnight ET planned the wrong session (`run_brief` planned `next_session(today)`, the launcher retried for `next_session(state["brief"])`). I-1: in `record` a premium-trial lot on a lane name was tagged and resized as a lane lot. I-2: `open_iv_flag` and `vrp_lane_record` entered the brief's blocked-lot menu, the B1 `blocked` episodes and the reviewer's track-record fact. I-3: `names_low_delta` cannot open a lot with the shipped band (floor 0.215 over cap 0.20). I-4: the kill read an assigned lane put as premium kept. Invariant, P7 gate, kill, mistyped block, byte-identical-when-off, send-time re-gates and fences all held. Known deviations: all accepted except the trial resize (I-1) and the assignment blind spot (I-4), both changed. | 2026-12-23 | Report: `.superpowers/sdd/.../h-review.md` (git-ignored). |
| H fix pass (sonnet, high; branch fix/week-review-h from fix/week-review-g) | done | 5b36bba8 (C-1), 5d36e22f (I-1), 4641651e (I-2), 4bae0af3 (I-4), 011964ae (M-1), 73a162f0 (I-3 docs, F ruling) | C-1: `--plan-day` from the launcher through `run_mastermind` to `run_brief(now, plan_day)` and `context.build_inputs` (validated by `usable_plan_day`, else plans as today). I-1: a trial lot is neither tagged nor resized in `record`, and `_is_lane_open` skips `premium_trial` rows. I-2 (part): `open_iv_flag` and `vrp_lane_record` added to the brief's `_NOT_BLOCKED` and the episodes' exclusion with a parity test; `track_record.py` NOT edited (hashed; a new B1 window; operator's call). I-4: an assigned lane put is valued at `valuation.expiry_value` (fails open to premium kept with a warning when no expiry close is stored). M-1: a chase step never rounds under its cap (SELL floor rounds up, BUY ceiling down; also applies to closes and the hedge chase). I-3: docs say the low-delta list opens nothing today, with a pinning test; LABU envelope mapping recorded as a pending ruling in SETUP §20. M-4 docstring fixed. | 2026-12-23 | Not fixed, by decision: M-2 (EOD kill notice on failed reads), M-3 (engine imports `strategies._evaluation`), M-5..M-9, and track_record's two new kinds. |
| H exit gate | done | 1c435ff5..HEAD | G1 8573 passed, 1 skipped (G exit 8557 + 16 new; 700 s); G2 `ruff check .` clean, `ruff format --check` clean on 18 touched .py files; G3 `mypy src` clean (483 files); G4 the 13 fences + test_reason_label_parity + test_openapi_current: 205 passed; G5 identical to D's `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`. CLAUDE.md untouched; the task-14 patch was rewritten (scratchpad) to state the one-contract cap, trial lots never lane lots, assigned puts valued at expiry, the low-delta list, and the unreadable-record rule. | 2026-12-23 | Stacked on fix/week-review-g (unmerged). |
| Operator rulings after H (2026-12-23) | accepted | - | - | 2026-12-23 | I-3: give the lane its own lower delta floor for `names_low_delta` (follow-up change, before the lane is ever set `on`). I-2: `track_record.py`'s count of `open_iv_flag` / `vrp_lane_record` waits for the next Mastermind release (refinement log). F: `LABU: XBI` stays out of `envelope.governing`. CLAUDE.md patches `claude-md-task14.patch` then `claude-md-D.patch` approved and applied |
| H review and merge | done | fix/week-review-h fast-forwarded into main | see H exit gate | 2026-12-23 | Merged in the window (US market closed), restarted with `./ibkr restart`; private config keys added by the operator's instruction |
| I-3 lane delta floor (follow-up, sonnet; branch fix/lane-delta-floor from main 1b5d4622) | done | see `git log fix/lane-delta-floor` (one commit) | New key `income.vrp_lane.delta_min_low` (0.15, validated 0 < delta_min_low < delta_max_low). For a `names_low_delta` name only: lane band `[delta_min_low + R2 margin, delta_max_low]` (`vrp_lane.low_delta_band`); `delta_out_of_range` is lane-waivable for that name only (`vrp_lane.waivable`), and `qualifies` holds the delta to the band (`delta_under_lane_floor`); the generator tags such a put (in `record` it keeps the reason and the recorder shadows it; in `on` it clears it); at send time `validate_live_quote` uses the plain band `[delta_min_low, delta_max_low]` for a lane-tagged low-delta lot while the lane is `on` (`risk_engine._lane_plain_band`). Main list, other names, trial, leveraged ETF, roll, covered call, sleeve, P7 gate, kill, live and the 1-contract cap unchanged; Claude's cut still applies. The pinning test is replaced by band, gate (`record`/`on`), send-time and byte-identical-when-off tests. Docs: example yaml, ARCHITECTURE, SETUP, STATUS, CLAUDE.md lane paragraph, `preregistration-vrp-lane.md` (a change inside `vrp-v1`, listed in section 1: no lane lot has opened). Gate: full pytest 8616 passed, 1 skipped; ruff, ruff format on touched files, mypy src, fence list green; G5 hashes unchanged `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` | 2026-12-23 | Operator 2026-12-23: "give the lane its own lower delta floor for names_low_delta". Not merged or pushed; the private `risk_limits.yaml` needs `delta_min_low: 0.15` only if the operator wants a value other than the default (an absent key reads 0.15) |

---

# Section A: Safe restart (W-18, Tasks 1-2) · model: sonnet (effort medium)

**Reads:** spec §9.0; `ibkr` 50-75; `scripts/launchd.py` 242-345, 500-560; `tests/test_launchd.py`.

**Entry checks.**
- A1: `grep -n "_gateway_restarter" scripts/launchd.py` shows the definition near 242 and three callers.
- A2: `sed -n 61,64p ibkr` shows `stop` then `exec ... start`.

### Task 1: `restart` validates the config before it stops anything

**Files:**
- Modify: `scripts/launchd.py` (new subcommand `check-config` beside `preflight`), `ibkr` (restart branch 61-64)
- Test: `tests/test_launchd.py`
- Docs: `SETUP.md` (scripts table and troubleshooting: "restart refused: config error"), `ARCHITECTURE.md` root `ibkr`
  script entry, `STATUS.md` (built)

**Interfaces:**
- Produces: `def cmd_check_config(args: argparse.Namespace) -> int` — calls `src.common.config.get_config()`; on any
  exception prints `config error: <one line>` to stderr and returns 1; then calls each typed-block checker
  (`src.execution.approval.sizing_config_errors()`, `src.engine.premium_trial.config_error()`; Task 11 adds
  `src.engine.vrp_lane.config_error()`; import each lazily inside a try) and prints any problem as
  `warning: <block>: <problem>` without failing (R-2); prints `config ok` and returns 0.

- [x] **Step 1: Write the failing tests** in `tests/test_launchd.py`:
  - `test_check_config_reports_a_bad_file_and_fails`: patch `src.common.config.get_config` to raise `ValueError("spreads: bad")` → `main(["check-config"]) == 1`, stderr contains `spreads: bad`.
  - `test_check_config_passes_and_only_warns_on_a_bad_feature_block`: `get_config` ok, `sizing_config_errors` returns `["regime: x"]` → returns 0, stdout has `warning: regime: x` and `config ok`.
  - `test_restart_checks_the_config_before_stopping`: read the `ibkr` file text; inside the `restart)` branch the `check-config` line comes before the `stop` line, and it exits non-zero on failure (`|| exit 1` or an `if !` block).
  - `test_restart_still_starts_after_a_failed_stop`: the `restart)` branch's `stop` line is followed by `|| ` (R-1) and then `exec ... start`.
- [x] **Step 2: Run** `python -m pytest tests/test_launchd.py -q`. Expected: the four new tests FAIL.
- [x] **Step 3: Implement** `cmd_check_config` and register `sub.add_parser("check-config", help="Load every config file; exit 1 with the error if one does not load")`. Rewrite the `ibkr` restart branch:
  ```bash
  restart)
    cd "${REPO}"
    if ! "${PYTHON}" -m scripts.launchd check-config; then
      echo "restart refused: fix the config error above; nothing was stopped" >&2
      exit 1
    fi
    "${PYTHON}" -m scripts.launchd stop "$@" || echo "stop reported a problem (above); starting anyway" >&2
    exec "${PYTHON}" -m scripts.launchd start "$@"
    ;;
  ```
- [x] **Step 4: Run** the file again. Expected: all pass. `bash -n ibkr` exits 0.
- [x] **Step 5: Docs** as listed; **Commit** `fix(ops): ./ibkr restart validates the config before stopping anything (O-7)`.

### Task 2: `stop` never depends on a valid config

**Files:**
- Modify: `scripts/launchd.py:242-247` (`_gateway_restarter`)
- Test: `tests/test_launchd.py`

**Interfaces:**
- Produces: `def _gateway_restarter() -> GatewayRestarter` that tries `get_config()` and, on any exception, logs one
  warning line and builds `GatewayRestarter(_fallback_recovery_cfg(), port=_fallback_port())`, where
  `_fallback_recovery_cfg() -> GatewayRecoveryCfg` reads only `settings.yaml → gateway_recovery` (any error:
  `GatewayRecoveryCfg()`), and `_fallback_port() -> int` reads only `settings.yaml → ibkr` with `LIVE_TRADING` from the
  environment / `.env` (`live_port` if true, else `paper_port`; any error: `IBKRCfg()`'s paper port). Use
  `src.common.config._load_yaml("settings.yaml")` inside a try.

- [x] **Step 1: Write the failing tests:**
  - `test_stop_needs_no_valid_config`: patch `get_config` to raise; patch the launchctl helpers (`_stack_labels`, `_is_loaded`, `_bootout`) as the existing gateway-stop tests do, with `LABEL_GATEWAY` loaded and a fake restarter class capturing its args → `main(["stop"]) == 0` and the restarter was built with a `GatewayRecoveryCfg`.
  - `test_the_fallback_reads_the_paper_port_when_settings_is_unreadable`: `_load_yaml` raises → `_fallback_port() == IBKRCfg().paper_port`.
- [x] **Step 2: Run** them. Expected: FAIL (`stop` raises from `get_config`).
- [x] **Step 3: Implement** as in Interfaces.
- [x] **Step 4: Run** `tests/test_launchd.py`. Expected: all pass. Section A exit: G1-G5.
- [x] **Step 5: Commit** `fix(ops): stop builds the gateway restarter without the full config (O-7)`.

---

# Section B: Lot quality (W-17, Tasks 3-9) · model: sonnet (effort high)

**Reads:** spec §9.5; `findings_6_lot_quality.md` §5-§6 (the R table); `src/strategies/cash_secured_put.py` 236-300,
440-500; `src/engine/risk_engine.py` 300-330, 420-520, 640-760, 840-870, 998-1100; `src/engine/premium_trial.py`;
`src/execution/executor.py` 300-560; `src/execution/order_builder.py`; `src/orchestrator/scan.py` 840-910, 1720-1830,
1990-2000; `src/regime/actions.py`.

**Entry checks.**
- B1: `grep -n "reasons.extend(liquidity_failures" src/strategies/cash_secured_put.py` matches once.
- B2: `grep -n "scan_order = sorted(all_symbols" src/orchestrator/scan.py` matches at about 1738.
- B3: `grep -rn "reprice_interval_seconds\|max_reprices\|reprice_step_pct\|fill_timeout_minutes" src --include=*.py`
  lists the five readers in the Verification record (and no new one).

### Task 3: Opening-CSP and trial spread caps (R1a, R1b)

**Files:**
- Modify: `src/strategies/cash_secured_put.py` (beside `liquidity_failures`, ~277), `src/engine/risk_engine.py`
  (`validate_candidates`, the CSP branch), `src/engine/premium_trial.py::covers`, `src/strategies/cash_secured_put.py`
  trial tagging (469-484), `src/common/config.py` (`PremiumTrialCfg` and its `KEYS`)
- Test: `tests/test_premium_trial.py`, `tests/test_cash_secured_put.py` (or the generator test file that covers
  `generate_csp_candidates`), `tests/test_risk_engine.py`
- Config: `config/examples/risk_limits.yaml` (`cash_secured_put.max_spread_pct: 8.0`, `premium_trial.max_spread_pct: 6.0`)
- Docs: `ARCHITECTURE.md` config section; `SETUP.md` §16-adjacent risk-limits table if it lists liquidity keys; `STATUS.md`

**Interfaces:**
- Produces: `def csp_spread_pct(bid: float | None, ask: float | None) -> float | None` in `src/analytics/liquidity.py`
  (same rounding as `OptionQuote.spread_pct`: `round((ask - bid) / mid * 100, 2)`, None without a two-sided quote), used
  by the engine mirror and by Section C. `PremiumTrialCfg.max_spread_pct: float = Field(6.0, gt=0, le=10)`.

The generator appends `illiquid_spread_wide` (once; skip if `liquidity_failures` already gave it) when
`quote.spread_pct > risk["cash_secured_put"]["max_spread_pct"]`. The engine mirrors it for an opening CSP
(not a roll, not a CC) from `cand.quote_bid` / `cand.quote_ask`; a missing quote adds nothing there (the generator
already refused it). `covers()` returns False when the candidate's spread exceeds `max_spread_pct` or is unknown; the
sizer applies the same test before tagging a trial lot, so the card and the gate agree. A missing
`cash_secured_put.max_spread_pct` key means no CSP-only cap (the global 10% still applies).

- [x] **Step 1: Write the failing tests:**
  - `test_csp_spread_cap_boundary`: a put quote at spread 8.00% passes the generator, 8.01% gets `illiquid_spread_wide`.
  - `test_the_csp_cap_leaves_covered_calls_and_rolls_alone`: a CC quote at 9% and a roll candidate at 9% keep today's reasons (no `illiquid_spread_wide`).
  - `test_the_engine_mirrors_the_csp_spread_cap`: a CSP candidate with `quote_bid=1.00, quote_ask=1.09` (8.6%) is rejected by `validate_candidates` with `illiquid_spread_wide`.
  - `test_a_wide_trial_lot_is_not_covered`: trial on, reasons `["premium_below_fair_value"]`, spread 6.5% → `covers(...) is False`; 6.0% → True; unknown quote → False.
  - `test_sizer_builds_no_trial_lot_on_a_wide_quote`: generator with trial on and a 7% thin-premium put → not tagged `premium_trial`, rejected with `premium_below_fair_value`.
  - `test_a_bad_trial_spread_value_switches_only_the_trial_off`: `premium_trial.max_spread_pct: -1` → `premium_trial.settings() is None`, an ordinary put still passes.
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement** as above (add `"max_spread_pct"` to `PremiumTrialCfg.KEYS`).
- [x] **Step 4: Run** the three test files and `tests/test_config_keys.py`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(lots): an 8% spread cap on opening puts and 6% on trial lots (R1a, R1b)`.

### Task 4: Delta-edge margin (R2)

**Files:**
- Modify: `src/strategies/cash_secured_put.py:264-268`, `src/engine/risk_engine.py:505-519`
- Test: generator test file, `tests/test_risk_engine.py`
- Config: example `cash_secured_put.delta_edge_margin: 0.015`, `cash_secured_put.delta_edge_margin_non_ibkr: 0.025`
- Docs: `ARCHITECTURE.md` config, `STATUS.md`

**Interfaces:**
- Produces: `def delta_margin(greeks_source: str, csp_cfg: Mapping[str, Any]) -> float` in
  `src/strategies/_evaluation.py` (0.015 for `"ibkr"`, else 0.025; missing keys read 0.0). The generator's band
  becomes `delta_min + m <= |delta| <= delta_max - m` for a CSP (not the sleeve; the sleeve has its own window); the
  engine applies the same band to an opening CSP using `cand.greeks_source`. The reason stays `delta_out_of_range`.
  `validate_live_quote` keeps the plain band (the margin is a card-time buffer so the send-time check has room).

- [x] **Step 1: Write the failing tests:** `test_delta_margin_boundaries_ibkr` (band 0.20-0.35: 0.215 passes, 0.2149 fails, 0.335 passes, 0.3351 fails); `test_delta_margin_boundaries_black_scholes` (0.225 passes, 0.2249 fails); `test_the_engine_applies_the_same_margin`; `test_the_send_time_band_has_no_margin` (`validate_live_quote` with live delta 0.205 passes).
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** the files plus `tests/test_config_keys.py`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(lots): a CSP card's delta sits a margin inside the band (R2)`.

### Task 5: Send-time spread and IBKR delta (R1c, R3)

**Files:**
- Modify: `src/engine/risk_engine.py::validate_live_quote` (998-~1100)
- Test: `tests/test_risk_engine.py` (or the file holding `validate_live_quote` tests), `tests/test_execution.py`
- Config: example `live_execution.max_live_spread_pct: 10.0`, `live_execution.require_ibkr_delta_at_send: true`
- Docs: `ARCHITECTURE.md` config; `SETUP.md` troubleshooting row "order refused at send: live_spread_wide"; the reason
  labels in `src/notify/formatters.py` and `src/api/routers/options.py` (`tests/test_reason_label_parity.py`), and the
  web label map if `test_reason_label_parity` names it

**Interfaces:**
- Consumes: `csp_spread_pct` (Task 3).
- Produces: reasons `live_spread_wide` (opening CSP or CC, fresh spread above the cap; R-3) and
  `live_greeks_required` for an opening CSP when the fresh quote has no delta or its greeks did not come from IBKR,
  in paper too, when `require_ibkr_delta_at_send` is true. Live keeps its existing rule.

- [x] **Step 1: Write the failing tests:** `test_send_refuses_a_widened_csp_quote_in_paper` (fresh bid 1.00 ask 1.12 → `live_spread_wide`); `test_a_narrow_covered_call_still_sends`; `test_a_roll_is_exempt_from_the_live_spread_cap`; `test_a_csp_without_a_live_ibkr_delta_is_refused_in_paper`; `test_the_ibkr_delta_rule_can_be_turned_off` (key false → today's fallback); `test_live_keeps_its_greeks_rule`.
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement**; add both reason labels to the two Python maps (and the TS map the parity test names).
- [x] **Step 4: Run** the files, `tests/test_reason_label_parity.py`, `tests/test_config_keys.py`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(lots): the send-time gate refuses a widened spread and a missing IBKR delta (R1c, R3)`.

### Task 6: Value-ordered scan priority (R4)

**Files:**
- Modify: `src/common/config.py` (`MarketDataCfg.scan_priority: list[str] = []`, upper-cased), `src/orchestrator/scan.py:1738`
- Test: `tests/test_scan_priority.py` (new) or the existing `_fetch_priority` test file
- Config: example `settings.yaml → market_data.scan_priority` (R-7's list)
- Docs: `How the scan works.md` (the first-sweep order paragraph), `ARCHITECTURE.md` config

**Interfaces:**
- Produces: `def scan_order_key(priority: Mapping[str, float], rank: Mapping[str, int]) -> Callable[[str], tuple]` in
  `scan.py`, key `(-priority.get(sym, -1.0), rank.get(sym, len(rank)), sym)`; the `else` branch (no budget) is unchanged.

- [x] **Step 1: Write the failing tests:** `test_ties_go_by_the_priority_list_then_alphabet` (equal priority NVDA, AAPL, ZZZ with list `[NVDA, AAPL]` → NVDA, AAPL, ZZZ); `test_retry_and_floor_priorities_still_come_first` (a `_RETRY_PRIORITY` name not on the list sorts before listed names); `test_an_empty_list_keeps_todays_order`; `test_the_budget_still_only_demotes` (call the budget path with a 0-second budget and assert no name gains a chain fetch it would not get today).
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** them and `tests/test_scan*.py`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(scan): equal-priority names go in the configured order (R4)`.

### Task 7: The entry chase (R5)

**Files:**
- Modify: `src/common/config.py` (`ExecutionCfg.entry_chase: EntryChaseCfg`), `src/execution/executor.py` (306-560),
  `src/execution/order_builder.py` (a floor helper)
- Test: `tests/test_execution.py`
- Config: example `settings.yaml → execution.entry_chase` block
- Docs: `ARCHITECTURE.md` config and executor row, `SETUP.md` execution settings, `STATUS.md`

**Interfaces:**
- Produces: `class EntryChaseCfg(BaseModel)`: `interval_seconds: int = Field(40, ge=10)`,
  `max_reprices: int = Field(4, ge=0, le=8)`, `step_pct: float = Field(0.25, gt=0, le=1)`,
  `timeout_minutes: float = Field(7, gt=0, le=15)`, `max_concession_pct: float = Field(3.0, ge=0, le=10)`,
  `regate_each_reprice: bool = True`.
- Produces: `def concession_floor(initial_mid: float, fresh_bid: float, fresh_ask: float, max_concession_pct: float, premium_floor: float) -> float`
  in `order_builder.py`: `max(initial_mid * (1 - max_concession_pct / 100), fresh_bid + 0.25 * (fresh_ask - fresh_bid), premium_floor)`.
- `execute_candidate` uses `entry_chase` (not `reprice_*` / `fill_timeout_minutes`) for its wait and chase when
  `execution.reprice_enabled`; each step passes `floor=concession_floor(...)` to `reprice_limit`; with
  `regate_each_reprice` it runs `validate_live_quote(candidate, fresh, sizing=<the send's sizing>)` first and cancels
  (through the existing settle path) on any reason; it appends `step n: bid=.. ask=.. spread=..% limit=..` to the
  order row's `detail`. The other executors are not touched.

- [x] **Step 1: Write the failing tests:** `test_the_entry_chase_takes_four_steps_at_forty_seconds`; `test_the_concession_cap_binds` (initial mid 2.00, cap 3% → no limit under 1.94); `test_the_premium_floor_still_binds` (0.8 x premium above the cap floor → that floor); `test_a_failed_regate_cancels_the_order` (fresh delta out of band at step 2 → cancelled, no step 3); `test_each_step_is_logged_with_the_fresh_quote`; `test_closes_and_rolls_keep_the_old_chase` (assert `position_manager` and `roll_executor` still read `execution.reprice_interval_seconds`, by a patched config with `entry_chase` values that would differ). Update the existing tests that pin 2 reprices / 5 minutes for entries to the new block.
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** `tests/test_execution.py` and every test file naming `execute_candidate`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(execution): a longer, finer entry chase with a concession cap and a per-step re-gate (R5)`.

### Task 8: The open-IV flag, record only (R8)

**Files:**
- Modify: `src/regime/actions.py` (new recorder), `src/orchestrator/scan.py` (call beside `record_envelope_verdicts` at
  1997), `src/storage/iv_history.py` (a reader)
- Test: `tests/test_open_iv_flag.py` (new)
- Config: example `iv.open_iv_flag_ratio: 1.10`, `iv.open_iv_flag_vs_close: 1.15`, `iv.open_iv_flag_until_et: "10:00"`
- Docs: `ARCHITECTURE.md` (actions row, config), `STATUS.md` (record-only), `scripts/sizing_report.py` kind list if it
  enumerates kinds

**Interfaces:**
- Produces: `def prior_iv(symbol: str, before: date) -> float | None` in `src/storage/iv_history.py` (newest unflagged
  observation strictly before *before*); `def record_open_iv_flags(scored: Sequence[TradeCandidate], *, now: datetime) -> int`
  in `src/regime/actions.py`: for each opening CSP card made before `open_iv_flag_until_et` ET whose `iv` (the card's
  ATM IV) is at least `open_iv_flag_ratio` × its `quote_iv` when `greeks_source == "ibkr"`, or at least
  `open_iv_flag_vs_close` × `prior_iv(symbol, today)`, writes `record_action(kind="open_iv_flag", deterministic=c.contracts, sent=c.contracts, reason=<the ratio that fired>, key=f"csp:{SYM}:open_iv_flag:{day}")`.
  It changes no verdict. Never raises. Confirm `sizing_counterfactual` values a `deterministic == sent` row as no
  difference (it must not count as an action).

- [x] **Step 1: Write the failing tests:** `test_a_card_at_1_10x_its_own_iv_is_flagged`, `test_1_09x_is_not`, `test_1_15x_the_prior_close_is_flagged`, `test_a_card_after_ten_is_not_flagged`, `test_one_row_per_name_per_day`, `test_the_flag_changes_no_verdict`, `test_a_flag_row_is_no_action_in_the_counterfactual`.
- [x] **Step 2: Run** them. Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** them plus `tests/test_config_keys.py`, `tests/test_sizing_counterfactual*.py`. Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(scan): record an opening card whose IV runs ahead of its own and the prior close (R8)`.

### Task 9 (optional, R-6): The trial's spread penalty (R6)

**Files:**
- Modify: `src/engine/risk_engine.py:741` (the stable sort), `src/common/config.py` (`PremiumTrialCfg.rank_spread_penalty: float = Field(1.0, ge=0, le=10)`, in `KEYS`)
- Test: `tests/test_premium_trial.py`
- Config: example `premium_trial.rank_spread_penalty: 1.0`

Among trial lots only, sort by `blended_score - rank_spread_penalty * max(0, spread_pct - 2.0)` descending; ordinary
lots keep score order and still go first.

- [x] **Step 1: Tests:** `test_a_cleaner_trial_lot_wins_a_near_tie` (scores 65.8 at 5% vs 65.7 at 1% → the 1% lot is accepted); `test_a_trial_lot_never_ranks_above_an_ordinary_put`.
- [x] **Step 2: Run** (FAIL), **Step 3: Implement**, **Step 4: Run** (pass). Section B exit: G1-G5.
- [x] **Step 5: Commit** `feat(lots): a trial lot's rank pays for a wide spread (R6)`.

---

# Section C: The robust-RV premium lane (W-16, Tasks 10-14) · model: sonnet (effort high)

**Reads:** spec §9.4; `findings_5_vrp_gate.md`; `src/engine/premium_trial.py`, `src/storage/premium_trial.py`,
`tests/test_premium_trial.py` (the patterns to copy); `src/analytics/realized_vol.py`, `src/analytics/fair_value.py`
262-308, `src/analytics/black_scholes.py`; `src/engine/risk_engine.py` 300-330, 650-870; `src/strategies/cash_secured_put.py`
236-560; `src/storage/stabilisation.py::gate_open`; `src/regime/actions.py`; CLAUDE.md "The premium trial is the other
exemption" paragraph; `docs/runs/run-2/preregistration-mastermind-b2.md` (style).

**Entry checks.**
- C1: Section B is merged (`grep -n "max_spread_pct" src/engine/premium_trial.py` matches).
- C2: `grep -n "WAIVABLE = " src/engine/premium_trial.py` shows the two reasons.
- C3: `python -c "from src.storage.stabilisation import gate_open; import datetime; print(gate_open(datetime.date.today()))"` in the worktree runs (value irrelevant).

### Task 10: RV* and the lane's floor

**Files:**
- Modify: `src/analytics/realized_vol.py`, `src/analytics/fair_value.py`
- Test: `tests/test_fair_value.py`, `tests/test_realized_vol.py` (or the file covering `compute_realized_vol`)

**Interfaces:**
- Produces: `def robust_rv(symbol: str, windows: Sequence[int] = (20, 60, 120)) -> float | None` (the median of
  `compute_realized_vol(symbol, w)` for each window, annualised %, None when any is None, i.e. fewer than
  `max(windows) + 1` bars).
- Produces: `def lane_min_credit(*, spot: float, strike: float, dte: int, rv_star_pct: float, ratio: float) -> float | None`
  in `fair_value.py`: `ratio` × the Black-Scholes put value at volatility RV* (use the same pricing function and rate
  convention as `min_credit_for`; None on a non-positive input). No ROC floor and no `min_credit_edge_pct` term.

- [x] **Step 1: Tests:** `test_robust_rv_is_the_median_of_the_three_windows` (stubbed 30/40/25 → 30); `test_robust_rv_needs_121_bars` (120 bars → None); `test_lane_min_credit_is_0_85_of_bs_at_rv_star`; `test_lane_min_credit_rejects_bad_inputs`. `tests/test_eval_skills.py::test_fair_value_stays_in_the_deterministic_tier` stays green.
- [x] **Step 2: Run** (FAIL), **Step 3: Implement**, **Step 4: Run** (pass).
- [x] **Step 5: Commit** `feat(analytics): RV* and the lane's Black-Scholes floor`.

### Task 11: The lane's rules and its record

**Files:**
- Create: `src/engine/vrp_lane.py`, `src/storage/vrp_lane.py`
- Modify: `src/common/config.py` (`VrpLaneCfg`, `get_vrp_lane_cfg`), `src/common/schemas.py` (`VrpLaneNote`,
  `TradeCandidate.vrp_lane`), `tests/test_regime_fence.py` (both modules on the deterministic list),
  `scripts/launchd.py::cmd_check_config` (add `vrp_lane.config_error()` to its warnings, Task 1), `src/execution/approval.py`
  (the start-up alert names a bad lane block, as it does the trial's)
- Test: `tests/test_vrp_lane.py` (new)
- Config: example `risk_limits.yaml → income.vrp_lane` (the spec's block plus R-14's three keys)
- Docs: `ARCHITECTURE.md` (src/engine, src/storage, src/common schemas and data-flow, config), `STATUS.md`

**Interfaces:**
- Produces in `config.py`: `class VrpLaneCfg(_KeyedCfg)` with `KEYS` naming every field: `mode: Literal["off", "record", "on"] = "record"`,
  `start_date: date | None = None`, `names: list[str]` (default the spec's nine), `names_low_delta: list[str]` (the spec's
  five), `delta_max: float = 0.25`, `delta_max_low: float = 0.20`, `rv_windows: list[int] = [20, 60, 120]`,
  `min_credit_ratio: float = Field(0.85, gt=0, le=1)`, `min_iv_rv_ratio: float = Field(0.80, gt=0)`,
  `min_iv_rank: float = Field(20, ge=0, le=100)`, `regime_max: Literal["normal", "cautious", "stressed", "crisis"] = "cautious"`,
  `contracts: int = Field(1, ge=1, le=2)`, `max_new_per_day: int = Field(3, ge=0, le=5)`,
  `max_per_name_open: int = Field(1, ge=1, le=2)`, `max_open_collateral_pct: float = Field(20, gt=0, le=30)`,
  `max_lot_collateral_pct: float = Field(8, gt=0, le=10)`, `max_spread_pct: float = Field(6.0, gt=0, le=10)`,
  `kill_loss_pct_nlv: float = Field(0.4, gt=0, le=2)`, `kill_min_lots: int = Field(20, ge=5)`; a validator refuses
  overlapping name lists and `rv_windows` that are not three positive ints. `def get_vrp_lane_cfg() -> VrpLaneCfg`
  (reads `risk["income"]["vrp_lane"]`; absent: defaults). `def vrp_lane_configured_on() -> bool` (the raw mapping's
  `mode == "on"`, never raises; R-9).
- Produces in `schemas.py`: `class VrpLaneNote(BaseModel)`: `rv_star: float`, `min_credit: float`, `iv_rv_star: float`,
  `delta_max: float`; `TradeCandidate.vrp_lane: VrpLaneNote | None = None` (frozen on the card; the snapshot carries it).
- Produces in `src/engine/vrp_lane.py`: `LANE_WAIVABLE = frozenset({"premium_below_fair_value", "iv_rv_below_minimum", "iv_rank_below_minimum"})`,
  `REASON_LIMIT = "vrp_lane_limit"`, `def config_error() -> str | None`, `def settings() -> VrpLaneCfg | None` (None when
  the block does not load or in live), `def effective_mode(day: date) -> Literal["off", "record", "on"]` (`off` when
  settings is None, mode `off`, or before `start_date`; `on` only when mode `on` and `stabilisation.gate_open(day)` and
  `store.killed()` is None; otherwise `record`), `def qualifies(cand: TradeCandidate, *, leverage: int, regime: str | None, net_liq: float | None, cfg: VrpLaneCfg) -> str | None`
  (None when it qualifies, else a short reason: name, delta cap by list, CSP and not a roll, leverage 1,
  `contracts == cfg.contracts`, regime at or under `regime_max`, `vrp_lane` note present, `premium >= note.min_credit`,
  `note.iv_rv_star >= min_iv_rv_ratio`, `iv_rank >= min_iv_rank`, `csp_spread_pct <= max_spread_pct`, collateral ≤
  `max_lot_collateral_pct`% of `net_liq`; any missing input fails, R-13),
  `def covers(cand, reasons, *, leverage, regime, net_liq, day) -> bool` (mode `on`, reasons non-empty and ⊆
  `LANE_WAIVABLE`, `qualifies` is None), `def has_room(*, used_today: int, open_usd: float, open_on_name: int, new_usd: float, net_liq: float) -> bool`,
  `def kill_reasons(*, realised_usd: Sequence[float], marked_usd: float, net_liq: float, cfg: VrpLaneCfg) -> list[str]`
  (`vrp_lane_loss`, `vrp_lane_mean_negative`).
- Produces in `src/storage/vrp_lane.py`: `@dataclass(frozen=True) class LaneBook: used_today: int; open_usd: float; open_by_name: Mapping[str, int]`;
  `def lane_book(positions: list[PositionSnapshot], day: date, *, sending: Collection[str] = ()) -> LaneBook | None`
  (as `trial_book`, for orders whose snapshot carries a `vrp_lane` note; None when unreadable);
  `def killed() -> str | None` (the stored kill reason; unreadable reads `"unreadable"`), `def trip(reason: str) -> None`,
  `def reset() -> None`, `def lane_order_ids(since: date) -> list[str]` (candidate ids of filled lane orders), on
  `system_settings` key `vrp_lane_kill` (no new table).

- [x] **Step 1: Tests** in `tests/test_vrp_lane.py` (copy `test_premium_trial.py`'s fixtures):
  - `test_the_lane_ships_in_record`; `test_live_mode_has_no_lane`; `test_the_lane_waits_for_its_start_date`;
  - `test_a_shut_gate_keeps_the_lane_in_record`; `test_a_killed_lane_is_in_record`; `test_an_unreadable_kill_record_reads_tripped`;
  - `test_qualifies_on_a_lane_name_inside_every_floor`; one `test_qualifies_refuses_...` per term (`hood`, `a_leveraged_etf`, `a_roll`, `a_covered_call`, `delta_0_21_on_a_low_delta_name`, `delta_0_26`, `premium_under_0_85_bs`, `iv_rv_star_0_79`, `iv_rank_19`, `a_missing_iv_rank`, `stressed_regime`, `spread_6_1`, `a_lot_over_8pct_of_nlv`, `two_contracts`);
  - `test_covers_only_the_three_premium_reasons` (with `delta_out_of_range` added → False);
  - `test_room_caps_three_a_day_one_per_name_and_20pct_open`;
  - `test_kill_on_a_0_4pct_loss` and `test_kill_on_a_negative_mean_after_20_lots` (19 lots negative → no kill);
  - `test_a_mistyped_block_switches_only_the_lane_off` (`settings() is None`, `config_error()` names the key);
  - `test_lane_book_counts_working_and_held_lots_and_frees_a_dead_order`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** Add both modules to `tests/test_regime_fence.py`'s list; if
  `tests/test_store_isolation.py` asks for it, register the `system_settings` key (no new data path).
- [x] **Step 4: Run** `tests/test_vrp_lane.py`, `tests/test_regime_fence.py`, `tests/test_config_keys.py`, `tests/test_openapi_current.py` (regenerate if `TradeCandidate` is in a response). Expected: pass.
- [x] **Step 5: Docs; Commit** `feat(lane): the robust-RV lane's rules and record (shipped record)`.

### Task 12: The lane in the generator and the gate; the trial yields

**Files:**
- Modify: `src/strategies/cash_secured_put.py` (after the trial block, 469-484), `src/engine/risk_engine.py`
  (`validate_candidates`, after the trial waiver at 653-679, the sort at 741, the room check at 852-861),
  `src/engine/premium_trial.py::settings`, `src/regime/actions.py` (record-mode recorder), `src/orchestrator/scan.py`
  (call it beside Task 8's recorder), `src/notify/formatters.py` (card line, reason label `vrp_lane_limit`),
  `src/api/routers/options.py` (label)
- Test: `tests/test_vrp_lane.py`, `tests/test_premium_trial.py`, `tests/test_reason_label_parity.py`

**Interfaces:**
- Consumes: Task 10's `robust_rv`, `lane_min_credit`; Task 11's interfaces.
- Produces: `def record_lane_actions(*, scored: Sequence[TradeCandidate], verdicts: Mapping[str, Any], generator_rejects: Sequence[tuple[TradeCandidate, list[str]]]) -> int`
  in `actions.py` (R-10: kind `vrp_lane_record`, key `csp:<SYM>:vrp_lane_record:<day>`, one per name, at most
  `max_new_per_day` names a day, only while `effective_mode(today) == "record"`, only for a tagged candidate whose
  final reasons are non-empty and ⊆ `LANE_WAIVABLE` and which `qualifies`).

Generator: when `effective_mode(today) != "off"`, the name is on a lane list, it is not the sleeve or a floor lot and
not a leveraged ETF, compute `robust_rv` once per symbol and build the note (`min_credit` = `lane_min_credit(...)` at
this strike and DTE, `iv_rv_star` = `iv_stats.current_iv / rv_star`). When the generator's own reasons are empty or
exactly `["premium_below_fair_value"]`, tag `vrp_lane=note` and size the lot to `cfg.contracts`. In mode `on` also
clear the reasons (as the trial does) so the engine decides; in `record` keep them (the lot is refused and recorded).
Engine: set aside `LANE_WAIVABLE` reasons of covered lots (read `cand.sizing.regime` for the regime; no sizing note →
not covered); an unreadable `lane_book` waives nothing; lane lots sort after ordinary and trial lots; `has_room` from
the book plus the batch's own lane lots, else `[REASON_LIMIT]`; Claude's cut still applies downstream. At send time
`sending` excludes the queued batch, as for the trial. `premium_trial.settings()` returns None when
`vrp_lane_configured_on()` (R-9).

- [x] **Step 1: Tests:**
  - `test_ordinary_lots_are_byte_identical_with_the_lane_off`: the same fixture chain through `generate_csp_candidates` and `validate_candidates` with `mode: off` and with no `vrp_lane` block → identical `model_dump()` lists and verdicts.
  - `test_a_lane_lot_passes_in_on_with_the_gate_open` (patch `gate_open` True); `test_the_same_lot_is_refused_and_recorded_in_record`.
  - `test_one_lane_lot_per_name_within_a_batch`; `test_three_lane_lots_a_day_across_scans`; `test_at_send_time_a_queued_lane_lot_does_not_count_against_itself`; `test_an_unreadable_lane_book_waives_nothing`.
  - `test_an_ordinary_put_on_the_name_goes_before_a_lane_lot`; `test_another_failing_reason_keeps_the_lot_out` (`earnings_blackout`).
  - `test_the_trial_is_off_while_the_lane_is_configured_on`; `test_a_mistyped_lane_block_that_says_on_still_turns_the_trial_off`.
  - `test_record_mode_writes_one_row_per_name_per_day_and_respects_the_day_cap`.
  - `test_the_card_says_a_lane_lot_is_one`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.**
- [x] **Step 4: Run** `tests/test_vrp_lane.py`, `tests/test_premium_trial.py`, `tests/test_risk_engine.py`, the generator tests, `tests/test_reason_label_parity.py`, G4. Expected: pass.
- [x] **Step 5: Commit** `feat(lane): lane lots in the generator and both gates; the trial yields to a lane set on`.

### Task 13: The kill, the reset and the status command

**Files:**
- Create: `scripts/vrp_lane.py` (`status`, `stop --yes`, `reset --yes`)
- Modify: `src/orchestrator/eod_report.py` (one EOD step after the episode step; it may import `src.reporting`)
- Test: `tests/test_vrp_lane.py`
- Docs: `SETUP.md` scripts table and a short "The robust-RV lane" subsection (how to turn it on: gate open, lane `on`,
  trial off, restart), `ARCHITECTURE.md` scripts folder guide, `STATUS.md`

**Interfaces:**
- Produces: `def vrp_lane_kill_check(today: date) -> list[str]` in `eod_report.py`: realised P&L per closed lane lot
  (from the reporting tier's leg builder the EOD already uses, filtered to `lane_order_ids(start)` where start is the
  later of `start_date` and the last reset), marked P&L of open lane lots from the latest position snapshot, net
  liquidation of the day; calls `kill_reasons` and `trip(...)` on a non-empty result and posts one Telegram line. Never
  raises; a failure logs and trips nothing (the gate's own fail-closed read covers an unreadable record).
- `scripts/vrp_lane.py status` prints mode (configured and effective), the gate, the kill record, today's used lots
  and open collateral; `stop --yes` trips `manual`; `reset --yes` clears the kill and stores the reset date. Imports no
  `scripts.run_*`; holds no IBKR connection.

- [x] **Step 1: Tests:** `test_the_eod_trips_the_lane_on_a_loss`; `test_the_eod_trips_nothing_when_the_record_fails`; `test_only_reset_clears_a_kill` (a later passing EOD does not); `test_the_loss_window_restarts_at_a_reset`; `test_status_prints_the_effective_mode` (call the script's `main(["status"])` with patched readers).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Docs; Commit** `feat(lane): the EOD kill and a human-held reset`.

### Task 14: The pre-registration and the CLAUDE.md exemption

**Files:**
- Create: `docs/runs/run-2/preregistration-vrp-lane.md`
- Modify: `CLAUDE.md` (the premium-trial paragraph under "The trap", and the docs table: one row for the new
  pre-registration), `src/engine/risk_engine.py` (`validate_candidates` docstring, ~309-316), `STATUS.md`
- Test: none new (docs); G1-G5 at the section exit

**The pre-registration** (version `vrp-v1`, the style of `preregistration-mastermind-b2.md`; read by a person, never an
input to a gate, weight or size). Sections: 1 Status (committed before `mode: on`; fixed once the first lane lot opens;
a change is a new version file); 2 What is measured (lane lots, `on`: real paper fills; `record`: the
`vrp_lane_record` rows, valued by `sizing_counterfactual`, which never count toward a bar); 3 Metric (realised P&L per
lane lot as % of strike, held to expiry or the wheel's own exit); 4 Valuation (the shared rule in
`src/claude/eval/valuation.py` for open marks; realised from paired fills); 5 Control (the ordinary CSPs the gate
admitted in the same sessions, same metric); 6 Clustering and inference (week clusters, week-cluster bootstrap,
10,000 resamples, seed fixed in the report); 7 Bars (at least 40 resolved lots over at least 20 sessions and 3
calendar weeks; mean ≥ 0; 5th percentile no worse than −6% of strike; no lot losing more than 6% of strike; win rate
≥ 70%); 8 Promotion (none automatic: moving RV* into the ordinary gate is a later human ruling, after the bars pass);
9 Demotion (the kill of Task 13; `scripts.vrp_lane stop`; hard lines 5, 6); 10 Windows (a change to any lane key, to
`robust_rv`, `lane_min_credit` or the lane's rules module is a new window; record it in this file's change list);
11 Missing data (an unresolved lot at the report date is excluded and counted; a lot with no fill is not a lot).

**The CLAUDE.md replacement** (operator approved). Replace the paragraph that begins
`**The premium trial is the other exemption**` and ends `No other lot is exempt and every other gate still applies.`
with:

```markdown
  **Two more exemptions, paper only: the premium trial and the robust-RV lane.**
  *The premium trial* (operator ruling 2026-12-08; `premium_trial:` in `risk_limits.yaml`; `src/engine/premium_trial.py`):
  a put the sizer built as a trial lot (`TradeCandidate.premium_trial`, `contracts`) whose **only** reasons are
  `premium_below_fair_value` and/or `iv_rv_below_minimum`, and whose quoted spread is at most
  `premium_trial.max_spread_pct`, may pass, at most `max_new_per_day` new lots an ET day and
  `max_open_collateral_pct` of net liquidation open. It is off while `income.vrp_lane.mode` is set `on`.
  *The robust-RV lane* (operator rulings 2026-12-22; `income.vrp_lane:` in `risk_limits.yaml`;
  `src/engine/vrp_lane.py`, `src/storage/vrp_lane.py`; pre-registered in `docs/runs/run-2/preregistration-vrp-lane.md`):
  an opening put on a lane name (`names`, delta at most `delta_max`; `names_low_delta`, at most `delta_max_low`) whose
  **only** reasons are `premium_below_fair_value`, `iv_rv_below_minimum` and/or `iv_rank_below_minimum` may pass when
  its premium is at least `min_credit_ratio` of Black-Scholes fair value at RV* (the median of HV20, HV60 and HV120;
  fewer than 121 bars refuses), IV/RV* is at least `min_iv_rv_ratio`, its IV rank at least `min_iv_rank`, the regime
  at most `regime_max` and its spread at most `max_spread_pct`; at most `max_new_per_day` new lots an ET day,
  `max_per_name_open` per name, `max_lot_collateral_pct` a lot and `max_open_collateral_pct` of net liquidation open.
  It ships `mode: record` (it records what it would have opened in `sizing_actions`, kind `vrp_lane_record`, and opens
  nothing), opens nothing while the P7 gate is shut (hard line 12), and a loss of `kill_loss_pct_nlv` of net
  liquidation or a negative mean after `kill_min_lots` closed lots sets it record-only until
  `python -m scripts.vrp_lane reset --yes` (hard lines 5 and 6).
  Both: deterministic Python with no LLM output in any term, every cap in fixed terms (hard line 3), counted from the
  orders table and the broker's positions at decision time and again at send time; an unreadable record waives
  nothing; a leveraged ETF, a roll and a covered call are never one; off in live. Neither displaces an ordinary put on
  a name, and Claude's cut still applies to both. No other lot is exempt and every other gate still applies.
```

- [x] **Step 1: Write** the pre-registration and the CLAUDE.md change (the pre-registration is written; the CLAUDE.md part is prepared as a
  patch and NOT applied, pending the operator's confirmation); the `validate_candidates` docstring already named both exemptions (Task 12), unchanged.
- [x] **Step 2: Check** `grep -n "No other lot is exempt" CLAUDE.md` matches once, inside the new paragraph (checked on the proposed copy; the real file is unchanged).
- [x] **Step 3: Section C exit:** G1-G5 (G5 identical: Section C touches no hashed file).
- [x] **Step 4: Commit** `docs(lane): pre-register the robust-RV lane and its exemption wording` (the CLAUDE.md edit is not in it).

---

# Section D: Mastermind release 1 (W-15 items 1-8, W-11's prose; Tasks 15-24) · model: sonnet (effort high)

**This is the plan's one window-opening release.** Tasks 15 (`market_state.py`: `context_version`, every B1 lever and
B2's `plan_cap`), 17 (`src/mastermind/prompts.py`: B2's prompt hash) and 23 (`src/claude/prompts/strategist.py`:
`prompt_hash("review")`, B1's `cut`) change window keys; Tasks 16, 18-22 and 24 change none (`plan.py`'s validator in
Task 17 is not hashed but changes what a plan may hold, so it ships in the same release). Bump
`src/mastermind/prompts.PROMPT_VERSION` (`2026-12-b2.4` → `2026-12-b2.5`) in Task 17 and
`src/claude/prompts/strategist.PROMPT_VERSION` (`2026-12-16.1` → `2026-12-2x.1`, the build date) in Task 23: one bump
each. Merge the section as one change; record the merge date and G5's four new values as the window boundary in the
Progress log and as release 1 in the refinement log (Task 24).

**Reads:** spec §4, §9.3; `docs/runs/run-2/preregistration-mastermind-b1.md` §12 and `-b2.md` §12;
`src/analytics/market_state.py` 108-120, 290-315; `src/mastermind/{amend,brief,context,governor,plan,prompts,check}.py`;
`src/common/brief_view.py`; `scripts/start.py` 600-770; `src/orchestrator/eod_report.py` 700-770, 1170-1190;
`src/claude/prompts/strategist.py` 30-200, 460-490; `src/notify/formatters.py::format_eod_summary`.

**Entry checks.**
- D1: Section C is merged (`grep -n "vrp_lane" src/common/schemas.py` matches).
- D2: `grep -n "taken < _close_instant" src/analytics/market_state.py` matches once.
- D3: `grep -n '"missing", "budget"' src/mastermind/amend.py` matches once.

### Task 15: MM-1, the regime record is fresh after the 15:45 refresh

**Files:** Modify `src/analytics/market_state.py:302-309`; Test `tests/test_market_state.py`.

**Interfaces:** `def _fresh_after(day: date) -> datetime` = `_close_instant(day) - timedelta(minutes=get_config().scheduler.intraday_loop_minutes + 5)` (R-15); stale iff `taken < _fresh_after(max(last_days))`.

- [x] **Step 1: Tests:** `test_a_15_45_record_is_fresh_after_the_close` (taken 20:45:04Z on a full day, block built 22:30Z → no "regime record (stale)"); `test_a_15_39_record_is_stale`; `test_a_half_day_uses_its_own_close` (13:00 close: 12:45 fresh); `test_a_record_from_the_day_before_is_stale`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Commit** `fix(market-state): the regime record taken at the last refresh is not stale (MM-1)`.

### Task 16: MM-2, a spent amendment budget stops the polling

**Files:** Modify `src/mastermind/amend.py::run_intraday`, `src/common/brief_view.py`, `scripts/start.py::_mastermind_due`; Test `tests/test_mastermind_amend.py` (or the existing amend test file), `tests/test_start_mastermind.py` (or the existing launcher test file).

**Interfaces:**
- `run_intraday` checks `governor.calls_left("amend", day, intraday=True, session=s)` **before** `open_run`; at 0 it
  returns 0 and writes nothing.
- `def amend_budget_spent(day: date) -> bool` in `brief_view.py`: true when the day's `amend` brief rows with trigger
  ids reach `mastermind.intraday_amendments_per_day`, or all amend rows reach `amendments_per_day` (plain SQL,
  `mode=ro`; unreadable → False).
- `_mastermind_due` returns None for `amend` when `brief_view.amend_budget_spent(today)` (lazy import, in a try;
  failure → poll as today).

- [x] **Step 1: Tests:** `test_a_spent_budget_opens_no_run` (two intraday amend rows today → `run_intraday` returns 0, no `mm_runs` row); `test_the_launcher_stops_polling_once_the_budget_is_spent`; `test_an_unreadable_store_keeps_polling`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass), plus `tests/test_mastermind_b2_fence.py`.
- [x] **Step 5: Commit** `fix(mastermind): a spent amendment budget writes nothing and stops the polls (MM-2)`.

### Task 17: MM-4, a name item's falsifier is its own level

**Files:** Modify `src/mastermind/plan.py::validate_items`, `src/mastermind/amend.py::run_intraday`, `src/mastermind/prompts.py` (the falsifier instructions ~35-51; `PROMPT_VERSION`); Test `tests/test_mastermind_plan.py` (or the existing validator test file), the amend test file.

**Interfaces:**
- In `validate_items`, after `parse_falsifier`: when the falsifier's fact key's `level_symbol(...)` is not `sym`, set
  the falsifier to None, add `dropped["falsifier_not_own_name"] += 1` and count it in `no_falsifier` (R-17).
- In `run_intraday`: drop `index_shock` triggers from `triggers` when a trigger of kind `index_shock` is among the ids
  already consumed today (read their kinds through `trading_read`); if nothing is left, return 0.
- Prompt: a name item's falsifier must be one of that name's own levels (`name.<SYM>.support.*` or `gex.<SYM>.*`); an
  index level may be a thesis falsifier, never a name item's.

- [x] **Step 1: Tests:** `test_an_spy_level_on_an_nvda_item_is_removed_and_the_item_kept`; `test_a_qqq_level_on_a_qqq_item_stays`; `test_a_second_index_shock_starts_no_amendment`; `test_a_name_move_after_an_index_shock_still_amends`; `test_the_prompt_says_a_name_falsifier_is_its_own_level` (substring on the built brief prompt).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement**; bump `PROMPT_VERSION`. **Step 4: Run** (pass).
- [x] **Step 5: Commit** `fix(mastermind): a name item is falsified only by its own level; one index-shock amendment a day (MM-4)`.

### Task 18: MM-3, a hang leaves a trace and fails fast

**Files:** Modify `src/mastermind/brief.py` (`run_brief` 334-367, `call_model` 89-117), `src/mastermind/amend.py::run_amendment`, `src/common/config.py` (`MastermindCfg.fact_build_timeout_seconds: int = Field(180, ge=30, le=900)`); Test `tests/test_mastermind_brief.py` (or the existing brief test file).
Config: example `settings.yaml → mastermind.fact_build_timeout_seconds: 180`. Docs: `SETUP.md` §23, `ARCHITECTURE.md` config.

**Interfaces:**
- `def build_with_deadline(fn: Callable[[], T], seconds: float) -> T` in `brief.py`: runs *fn* in a daemon thread and
  raises `FactBuildTimeout` past *seconds*; `run_brief` and `run_amendment` close the run `missing`, cause
  `facts_timeout`, on it.
- INFO log lines, one per phase, each with the run id and kind: `start`, `facts built (<n> facts, <s> s)`,
  `prompt sent (<tokens> tokens)`, `reply (<status>, <ms> ms)`, `validated (<items> items, dropped <dict>)`,
  `stored`, `end (<status>[, <cause>])`. Check that `scripts/run_mastermind.py`'s logging setup passes INFO from
  `src.mastermind` to `logs/mastermind.log` (read the file; do not import it); fix the level there if not.

- [x] **Step 1: Tests:** `test_a_hung_fact_build_ends_the_run_missing_facts_timeout` (fn sleeps past a 0.2 s deadline); `test_every_phase_logs_a_line` (caplog on a stubbed `run_brief`).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass), plus `tests/test_config_keys.py`.
- [x] **Step 5: Docs; Commit** `feat(mastermind): phase log lines and a deadline on the fact build (MM-3)`.

### Task 19: Usage-limit recovery

**Files:** Modify `scripts/start.py` (`_brief_retry_due` 697-716, `_mastermind_tick` 719-766), `src/common/brief_view.py`, `src/common/config.py` (`MastermindCfg.usage_retry_minutes: int = Field(30, ge=10, le=120)`, `usage_retry_until_et: str = "08:30"`, HH:MM validated); Test the launcher test file.
Config: example keys. Docs: `SETUP.md` §23, `ARCHITECTURE.md` config.

**Interfaces:**
- `def latest_run(day: date, kind: str) -> RunView | None` in `brief_view.py` (newest run: status, cause, started_at,
  finished_at; unreadable → None).
- `def _usage_retry_due(now_et: datetime, plan_day: date, last: RunView | None, last_retry_at: float | None, now: float, mcfg) -> bool`
  (pure): true when `last` is `missing` with cause `usage_limit`, `now_et` is before `usage_retry_until_et` on
  *plan_day*, and the last usage retry is at least `usage_retry_minutes` old. `_mastermind_tick` checks it after R-12's
  retry; the last usage-retry time lives in memory and in the state file key `brief_usage_retry`.

- [x] **Step 1: Tests:** `test_a_usage_limit_brief_is_retried_every_30_minutes`; `test_usage_retries_stop_at_the_cutoff`; `test_no_retry_after_an_ok_brief`; `test_another_missing_cause_gets_only_the_r12_retry`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Docs; Commit** `feat(mastermind): a usage-limited brief is retried until 08:30 ET`.

### Task 20: Episodes look back five sessions; a one-off backfill

**Files:** Modify `src/orchestrator/eod_report.py:1178-1182`; Create `scripts/record_episodes.py`; Test `tests/test_eod_report.py` (or the EOD catch-up test file), `tests/test_record_episodes_script.py` (new).
Docs: `SETUP.md` scripts table, `ARCHITECTURE.md` scripts guide.

**Interfaces:**
- EOD: `days = sorted({*last_sessions(today, 5), *missed, today})`, where `last_sessions` walks
  `src.common.market_hours.previous_session` five times; `record_episodes(day)` for each (idempotent on
  `episode_key`).
- `scripts/record_episodes.py --day YYYY-MM-DD [--day ...]`: calls `src.claude.eval.episodes.record_episodes(day)` for
  each and prints the count; no IBKR, no Telegram.

- [x] **Step 1: Tests:** `test_the_eod_records_the_last_five_sessions`; `test_a_second_run_writes_nothing_new`; `test_the_script_records_the_named_days`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass), plus `tests/test_mastermind_b1_fence.py`.
- [x] **Step 5: Docs; Commit** `feat(episodes): the EOD looks back five sessions; a backfill script (MM-5)`.
- [ ] **Step 6 (operator, after merge):** `python -m scripts.record_episodes --day 2026-12-10 --day 2026-12-11`; note the counts in the Progress log.

### Task 21: One Mastermind health line in the EOD message

**Files:** Modify `src/common/brief_view.py`, `src/notify/formatters.py` (`format_eod_summary` gains `mastermind_line: str | None = None`), `src/orchestrator/eod_report.py::_send_eod_telegram`; Test `tests/test_brief_view.py` (or existing), `tests/test_formatters.py` (or the EOD formatter test file).
Docs: `ARCHITECTURE.md` src/notify formatter row and src/common row.

**Interfaces:**
- `@dataclass(frozen=True) class HealthView: brief: str | None; brief_cause: str | None; late: bool; check: str | None; amendments: int; amend_cost_usd: float | None; items: int; grounding_removed: int`
  and `def health(day: date) -> HealthView | None` in `brief_view.py` (plan day *day*; `late` per R-16;
  `grounding_removed` = the plan rows' `dropped["ungrounded"]` plus invalid reason counts; unreadable → None).
- `def format_mastermind_health(h: HealthView | None) -> str` in `formatters.py`, one line, e.g.
  `Mastermind: brief ok (late) · check ok · 1 amendment ($0.42) · 9 items · 0 removed`; None reads
  `Mastermind: record unreadable`; a failed brief reads `brief missing (usage_limit)`.

- [x] **Step 1: Tests:** `test_the_health_line_reports_a_good_day`; `test_the_health_line_says_late`; `test_the_health_line_names_a_failed_briefs_cause`; `test_an_unreadable_record_says_so`; `test_the_eod_message_carries_the_line`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass), plus `tests/test_mastermind_b2_fence.py` (the trading path still never names `brief_view`).
- [x] **Step 5: Docs; Commit** `feat(eod): one Mastermind health line a day`.

### Task 22: Plan items follow the universe (item 8)

**Files:** Test only: `tests/test_mastermind_context.py` (or the existing context test file).

- [x] **Step 1: Tests:** `test_brief_names_leave_out_an_archived_name` (effective universe without HIMS, HIMS not held → not in `brief_names()`); `test_an_item_on_a_name_outside_the_list_is_dropped` (`validate_items` → `dropped["unknown_symbol"]`); `test_a_held_name_still_gets_an_item`.
- [x] **Step 2: Run.** Expected: PASS already (the Verification record); if one fails, fix `context.brief_names` and say so in the Progress log.
- [x] **Step 3: Commit** `test(mastermind): plan items are only for names the wheel can trade today`.

### Task 23: The reviewer prompt: universe prose and the lane's F7 (W-11, R-26)

**Files:** Modify `src/claude/prompts/strategist.py` (`_NAME_PROSE` 39-83, `_NAME_RULES` 112-160, the F7 block ~472, `PROMPT_VERSION`); Test `tests/test_strategist_cleanup.py`, `tests/test_plan_context.py` (the pinned version).

- Remove the `_NAME_PROSE` entries for HIMS, ASTS, SOFI, RGTI, NBIS, BE, RKLB, MARA, TSLL. Edit VST's prose to drop
  "correlated with BE (same AI-power thesis)" and IONQ's to drop "(same thesis as RGTI)". AAPL and MSFT state no
  membership (keep).
- `_NAME_RULES`: drop the MARA crypto rule, the HIMS rule and the VST/BE rule; the leveraged set becomes
  `{TQQQ, SOXL, LABU}`; the speculative set becomes `{IONQ}`.
- F7: a candidate with `vrp_lane` set gets its own line naming the lane, the RV* floor it passed and that the ordinary
  fair-value / IV-rank / IV-RV floors were waived; it says nothing about the cut or the size (the trial's F7 pattern).

- [x] **Step 1: Tests:** `test_no_prose_for_an_archived_name`; `test_the_prose_states_no_membership` (existing, stays green); `test_a_lane_lot_gets_its_own_f7`; `test_the_rules_name_no_archived_ticker`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement**; bump `PROMPT_VERSION`, update the pinned value in `tests/test_plan_context.py`. **Step 4: Run** (pass), plus `tests/test_eval_skills.py`.
- [x] **Step 5: Commit** `feat(prompt): the reviewer's universe prose follows the purge; lane lots get their own F7`.

### Task 24: The refinement protocol and the weekly issues report (D5: keep and refine)

**Files:** Create `docs/runs/run-2/mastermind-refinement.md`, `scripts/mastermind_issues.py`; Modify `src/common/brief_view.py` (readers), `CLAUDE.md` (docs table row); Test `tests/test_mastermind_issues.py` (new).
Docs: `SETUP.md` §23 and scripts table, `ARCHITECTURE.md` scripts guide.

**The protocol document** (R-18): purpose (the Mastermind is kept as record-only context, D5 (a), and improved in
scheduled steps so each window measures one fixed version); the weekly review (every Monday, run
`python -m scripts.mastermind_issues --week <ISO week>`, copy each new issue into the log's queue with its evidence);
issue sources (the daily health line, grounding removals, falsifier flags and fired items from the 08:45 check, run
failures and their causes, cost and latency, the claim audit's findings); the release rule (at most one release every
4 weeks, built only from queued issues, merged in the usual window, each a new `context_version` / prompt hash / window
recorded with its date, its G5 hashes and the issues it closes; a defect that makes a shown fact false may cut a
release early, still documented; never an edit mid-window); what may never change in a release (the pre-registrations'
bars, the levers' rungs, the envelope; those need their own rulings); the log (a table: release, date, hashes,
issues closed; and the issue queue: date, source, evidence, proposed fix, status). Release 1 is this section.

**Interfaces:**
- `def week_runs(start: date, end: date) -> list[RunView]`, `def week_plans(start: date, end: date) -> list[PlanStat]`
  (`PlanStat`: day, items, dropped, no_falsifier, cost_usd, latency_ms) and `def week_flags(start: date, end: date) -> list[FlagView]`
  (the check's fired items per day) in `brief_view.py`, plain SQL, `mode=ro`.
- `scripts/mastermind_issues.py --week YYYY-Www`: prints one section per source (failed or late runs with cause;
  items dropped by reason; ungrounded removals; falsifier flags per day and how many items each fired; cost and
  latency per day) and a candidate-issue list; writes nothing.

- [x] **Step 1: Tests:** `test_the_report_lists_a_failed_brief_with_its_cause`; `test_the_report_counts_drops_by_reason`; `test_the_report_writes_nothing` (the script opens the store only `mode=ro`: substring check as the B2 fence does).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement**; write the protocol document with release 1's row filled at the merge.
- [ ] **Step 4: Section D exit:** G1-G4; G5 records the four new hashes.
- [x] **Step 5: Commit** `docs(mastermind): the refinement protocol and a weekly issues report (D5)`.

---

# Section E: The weekly scan reviews the universe (W-14, Tasks 25-29) · model: sonnet (effort medium)

**Reads:** spec §3.2, §9.2; `src/community/{runner,book,metrics,verdict,report,schemas}.py`;
`tests/test_community_fence.py` (`_ALLOWED`, the `yaml` ban, `mode=ro`); `scripts/start.py` 780-860;
`src/reporting/universe_review.py`; `src/storage/risk_verdicts.py` 85-125 (retention).

**Entry checks.**
- E1: `grep -n "taken=set(marks)" src/community/runner.py` matches.
- E2: `grep -n "import yaml" src/community/*.py` matches nothing.

### Task 25: U-1, the scan reads the archive

**Files:** Modify `src/common/config.py` (reader), `src/community/runner.py:271` (and `_choose`'s exclusion), `config/universe_archive.yaml` (header: "read by the weekly community scan to leave archived names out"); Test `tests/test_community_runner.py` (or existing), `tests/test_config.py`.
Docs: `ARCHITECTURE.md` config section (the archive file is now read), `SETUP.md` §24.

**Interfaces:** `def archived_tickers() -> frozenset[str]` in `src/common/config.py` (upper-cased `archived[].ticker` from `CONFIG_DIR / "universe_archive.yaml"`; missing or unreadable → empty, one warning). The runner adds it to `taken` and drops archived names from the forum candidates and the pasted names, with a report note listing how many were left out.

- [x] **Step 1: Tests:** `test_archived_tickers_reads_the_file`; `test_an_unreadable_archive_is_empty`; `test_an_archived_name_is_never_checked` (TSLA in the forum tally → absent from the report's tickers). `tests/test_community_fence.py` stays green.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Commit** `fix(community): archived names are left out of the scan (U-1)`.

### Task 26: U-2, a killed scan is retried once; per-step logs; a Yahoo timeout

**Files:** Modify `scripts/start.py` (`_community_tick` ~830-856: use the kill flag), `src/community/runner.py` (INFO line per step: sources read, list loaded, screen, facts per name, Claude, saved), `src/community/metrics.py` / `runner.py` (wrap each provider call in a timeout); `src/common/config.py` (`CommunityCfg.request_timeout_seconds: int = Field(30, ge=5, le=120)`); Test the launcher test file, `tests/test_community_runner.py`.
Config: example `settings.yaml → community.request_timeout_seconds: 30`. Docs: `SETUP.md` §24.

**Interfaces:**
- `_community_tick`: when `_supervise_oneshot` reports a kill and the slot's retry is not spent (state key
  `community_retry`), spawn once more the same slot; never a third time.
- `def with_timeout(fn: Callable[[], T], seconds: float, *, what: str) -> T | None` in `src/community/metrics.py`
  (a daemon thread; on timeout logs `community: <what> timed out` and returns None, which the facts read as
  unmeasured).

- [x] **Step 1: Tests:** `test_a_killed_community_scan_is_retried_once`; `test_a_second_kill_is_not_retried`; `test_a_hung_lookup_reads_unmeasured`; `test_each_step_logs_a_line`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass), plus `tests/test_community_fence.py`.
- [x] **Step 5: Docs; Commit** `fix(community): retry a killed scan once, log each step, time out a hung lookup (U-2)`.

### Task 27: U-3, the monthly expiry and three strikes

**Files:** Modify `src/community/metrics.py` (`_pick_expiry` 104-109, `_option_facts`), `src/community/schemas.py` (`TickerFacts`); Test `tests/test_community_metrics.py` (or existing).

**Interfaces:** `_pick_expiry` prefers the standard monthly (third Friday) inside the DTE window, else today's choice. `_option_facts` reads the three OTM put strikes nearest the target delta and keeps the best-spread one in today's fields; `TickerFacts.strikes_checked: int` and `TickerFacts.best_of_three: bool`.

- [x] **Step 1: Tests:** `test_the_monthly_is_chosen_inside_the_window`; `test_a_weekly_is_used_when_no_monthly_fits`; `test_the_best_of_three_strikes_is_reported`.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Commit** `fix(community): check the monthly expiry and three strikes (U-3)`.

### Task 28: The rubric, the "Current universe" section and the ADD label (§9.2, U-5)

**Files:** Create `src/community/rubric.py` (pure); Modify `src/community/book.py` (two readers), `src/community/metrics.py` (1-year figures), `src/community/schemas.py`, `src/community/verdict.py` (ADD gated, R-22), `src/community/report.py` (the section, the label), `src/community/runner.py`, `src/common/config.py` (`CommunityRubricCfg`, `CommunityCfg.universe_review: bool = True`, `CommunityCfg.rubric`), web reader if it renders the label (`grep -rn "ADD" web/features` for the weekly page); Test `tests/test_community_rubric.py` (new), `tests/test_community_report.py`.
Config: example `settings.yaml → community.universe_review: true` and `community.rubric` (below). Docs: `SETUP.md` §24, `ARCHITECTURE.md` src/community and config, `STATUS.md`.

**Interfaces:**
- `class CommunityRubricCfg(BaseModel)`: `keep_max_vol_pct: 60`, `remove_vol_pct: 80`, `keep_max_fall_pct: 50`,
  `remove_fall_pct: 65`, `move_day_pct: 8`, `keep_max_move_days: 8`, `remove_move_days: 20`,
  `keep_min_cap_usd: 50e9`, `remove_cap_usd: 10e9`, `keep_min_tradable_share: 0.20`, `min_tradable_rows: 50`,
  `keep_min_active_share: 0.10`, `activity_sessions: 30`, `operator_keeps: list[str] = []`.
- `TickerFacts` gains `vol_1y_pct`, `worst_fall_1y_pct` (max drawdown from a running 1-year high), `move_days_1y`
  (count of |log return| > `move_day_pct`), `ocf_ttm`, `fcf_ttm` (`operatingCashflow`, `freeCashflow` from
  `get_info`), all `float | None`.
- `book.py`: `def wheel_tradability(symbols: Sequence[str]) -> dict[str, tuple[float | None, int]]` (share of in-band
  `generator` rows, i.e. without `delta_out_of_range` / `dte_out_of_range`, whose `liquidity` JSON has
  `spread_pct <= liquidity.max_bid_ask_spread_pct` and `open_interest >= min_open_interest`, and the row count; R-20)
  and `def gate_activity(symbols: Sequence[str], sessions: int) -> dict[str, float | None]` (share of the last
  *sessions* ET days with a `risk_gate` row for the name). Plain SQL, `mode=ro`, as `universe_marks`.
- `rubric.py`: `class RowResult(NamedTuple): name: str; level: Literal["keep", "watch", "remove", "unmeasured"]; text: str`;
  `def member_verdict(facts: TickerFacts, *, tradable: tuple[float | None, int], active: float | None, les_names: set[str], cfg: CommunityRubricCfg) -> tuple[Literal["KEEP", "WATCH", "REMOVE"], list[RowResult]]`
  (any remove → REMOVE; every row keep → KEEP; else WATCH; any unmeasured caps at WATCH unless a row says REMOVE);
  `def market_verdict(facts, *, cfg) -> tuple[...]` (the six market rows only, for candidates).
- Report: a "Current universe" section, one row per `would_own` ∪ `watchlist` name: verdict, the failing rows' text,
  Claude's one line (shown the figures and the verdict; it cannot change it), and `(kept by operator)` after the
  verdict for a name in `operator_keeps`. The old ADD label reads "passes the rubric, liquidity and IV/RV" (U-5).

- [x] **Step 1: Tests:** one per rubric row at each boundary (`test_vol_60_keeps_and_80_1_removes`, etc.); `test_any_unmeasured_row_caps_at_watch`; `test_a_remove_row_wins_over_unmeasured`; `test_an_les_name_passes_the_leverage_row`; `test_hood_shows_remove_kept_by_operator` (22 move days, `operator_keeps: [HOOD]`); `test_a_candidate_needs_the_market_rubric_for_add`; `test_fewer_than_50_rows_is_unmeasured`; `test_the_section_lists_every_member`; `test_the_add_label_is_renamed`. `tests/test_community_fence.py` stays green (no new import outside `_ALLOWED`; the readers are in `book.py`).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass).
- [x] **Step 5: Docs; Commit** `feat(community): a KEEP / WATCH / REMOVE verdict for every universe name (W-14)`.

### Task 29: U-4, the universe review reads `risk_verdicts.liquidity`

**Files:** Modify `src/reporting/universe_review.py` (`_quotes` 218-233); Test `tests/test_universe_review.py`.

**Interfaces:** `_quotes` reads `(bid, ask)` from in-band `generator` rows' `liquidity` JSON over the last `LIQ_DAYS` (which in practice is the 14 kept days: say so in the docstring); `CandidateRow` is no longer read.

- [x] **Step 1: Tests:** `test_liquidity_comes_from_the_generator_rows` (seed `risk_verdicts` rows; the share matches); `test_a_name_with_only_wide_quotes_fails`; `tests/test_web_fence.py::test_reporting_never_writes_anything` stays green.
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass). Section E exit (the run of `scripts.universe_report` against live data is the operator's, unticked: see the Progress log row 29): G1-G5; then run `python -m scripts.universe_report` once in the worktree against a copy of the database and paste the summary into the Progress log.
- [x] **Step 5: Commit** `fix(reporting): the universe review's liquidity reads the gate's own quotes (U-4)`.

---

# Section F: Universe docs and LABU in the LES (W-11, W-12; Tasks 30-31) · model: sonnet (effort medium)

**Reads:** spec §9.1; `docs/archive/UNIVERSE_RESEARCH.md`; `config/universe_archive.yaml` (and its uncommitted diff in
the main checkout: `git -C <main> diff config/universe_archive.yaml`); `config/examples/universe.yaml` header;
`src/analytics/leveraged_entry.py`; `src/execution/les.py`; `src/orchestrator/eod_report.py` 195-205, 340-370, 700-850;
`src/common/config.py` `LesCfg` 2601-2650, `RiskEnvelopeCfg` ~2905; `scripts/backfill_prices.py`.

**Entry checks.**
- F1: `grep -n 'for ix in ("QQQ", "SOXX")' src/orchestrator/eod_report.py` matches once.
- F2: the main checkout still shows the 64-line archive diff (`git diff --stat config/universe_archive.yaml`).

### Task 30: Universe docs (W-11)

**Files:** Modify `docs/archive/UNIVERSE_RESEARCH.md` (move the SOFI, HIMS, TSLL, MARA, RGTI sections and the NBIS,
RKLB, ASTS, BE entries of the addition batches into a new "Archived — 2026-12-22" section, one paragraph each with the
archive's reason; note AAPL and MSFT promoted to `actively_wheeling` and LABU's LES role), `config/universe_archive.yaml`
(apply the main checkout's diff in the worktree: `git -C <main> diff config/universe_archive.yaml | git apply`),
`config/examples/universe.yaml` (header comment only, R-23: say the example's lists are a test fixture and the
operator's private file is the live universe), `STATUS.md`.

- [x] **Step 1: Edit** as above. **Step 2: Check** `python -c "import yaml; d=yaml.safe_load(open('config/universe_archive.yaml')); print(len(d['archived']))"` counts the old entries plus 9.
- [x] **Step 3: Commit** `docs(universe): archive the nine names of 2026-12-22`.
- [ ] **Step 4 (at merge):** in the main checkout, `git checkout config/universe_archive.yaml` (the identical change now comes from the branch).

### Task 31: LABU in the Leveraged Entry Signal (W-12)

**Files:** Modify `src/common/config.py` (`LesCfg.pullback_only: list[str] = []`, in its `KEYS`; validator: every
entry is a key of `governing`), `src/orchestrator/eod_report.py` (`record_breadth_and_les` ~779-842: pass no breadth
for a pullback-only ETF's index; the LES line at 709 iterates `sorted(set(governing.values()))`; `_reference_price_symbols`
adds every governing index), `scripts/backfill_prices.py:39` (same addition), `src/analytics/leveraged_entry.py`
(docstring; `_washout`'s text for a pullback-only ETF: "washout leg off for this ETF"), `src/execution/les.py:3-4`
(docstring), `src/common/schemas.py:778` (comment); Test `tests/test_leveraged_entry.py`, `tests/test_les*.py`,
`tests/test_eod_report.py`.
Config: example `risk_limits.yaml → regime.leveraged_entry.governing: {TQQQ: QQQ, SOXL: SOXX, LABU: XBI}`,
`regime.leveraged_entry.pullback_only: [LABU]`, `envelope.governing: {TQQQ: QQQ, SOXL: SOXX, LABU: XBI}`.
Docs: `ARCHITECTURE.md` (LES and config), `SETUP.md` §20 (LES), `STATUS.md`.

**Interfaces:** `def les_indexes(cfg: LesCfg) -> list[str]` in `src/analytics/leveraged_entry.py` (sorted unique
governing values); `def washout_applies(etf: str, cfg: LesCfg) -> bool`. The LES stays paper only, behind the
`leveraged_entry` switch (ships `record`); nothing here changes a switch.

- [x] **Step 1: Tests:** `test_labu_gets_pullback_and_trend_only` (a deep Nasdaq washout reading gives LABU no washout tier); `test_the_eod_les_line_lists_xbi`; `test_the_price_append_includes_every_governing_index`; `test_a_pullback_only_name_must_be_governed` (config error); `test_tqqq_and_soxl_are_unchanged` (same signals as before on a fixture).
- [x] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass). Section F exit: G1-G5 (G5 identical: no hashed file is touched; confirm `market_state.py` and the B1 fact builders are not edited).
- [x] **Step 5: Docs; Commit** `feat(les): LABU on XBI, pullback and trend legs only (W-12)`.
- [ ] **Step 6 (operator, after merge):** add the keys to the private `risk_limits.yaml` and run `python -m scripts.backfill_prices --refetch XBI`.

---

# Section G: Value-book extra names (W-13, Task 32) · model: sonnet (effort low)

**Reads:** `src/common/value_universe.py`; `src/common/config.py` `ValueUniverseCfg` ~1930; `config/examples/value.yaml`
23-30; `tests/test_value_fence.py`; `tests/test_value_universe*.py`.

### Task 32: `value.universe.extra_names`

**Files:** Modify `src/common/config.py` (`ValueUniverseCfg.extra_names: list[str] = []`, upper-cased, de-duplicated),
`src/common/value_universe.py::build_value_universe` (the extras join the trading list); Test the value-universe test
file. Config: example `value.yaml → universe.extra_names: []`. Docs: `ARCHITECTURE.md` src/value config, `SETUP.md` §19,
`STATUS.md`.

An extra name is scored by every Python gate exactly as any trading name (health, earnings quality, list entry, data);
it is not exempt from any. No `ruleset_version` bump (only `rules:` is hashed). The research sweep inherits it through
`build_value_universe`.

- [x] **Step 1: Tests:** `test_an_extra_name_joins_the_trading_universe`; `test_an_empty_list_changes_nothing`; `test_the_ruleset_hash_is_unchanged_by_extra_names`. `tests/test_value_fence.py` stays green.
- [ ] **Step 2: Run** (FAIL). **Step 3: Implement.** **Step 4: Run** (pass). Section G exit: G1-G5.
- [x] **Step 5: Docs; Commit** `feat(value): an extra-names list scored by the book's own gates (W-13)`.

---

# Section H: Review and merge · model: opus (effort high)

- [ ] Review the whole series of section branches (or the merged range) against the spec, this plan's rulings, the
  Global Constraints and the Review Focus list; each Review Focus test exists and asserts what its line says.
- [ ] Confirm G5: only Section D changed a window hash; the Progress log carries its boundary.
- [ ] Confirm the CLAUDE.md paragraph, the pre-registration and `STATUS.md` agree with the code (names, keys, reasons).
- [ ] Confirm every new key is in its `config/examples/` file, `ARCHITECTURE.md` and, where operator-facing, `SETUP.md`;
  list the private keys for the operator (below).
- [ ] Fix pass for findings; G1-G5 on the final tree.

---

## Operator to-dos (not code)

- **Before Section A:** confirm or change R-1..R-26.
- **After each merge:** add that section's private keys (below), then `./ibkr restart` (after Section A it refuses on
  a bad config and names the file).
- **Private keys.** `config/risk_limits.yaml`: `cash_secured_put.max_spread_pct: 8.0`, `delta_edge_margin: 0.015`,
  `delta_edge_margin_non_ibkr: 0.025`; `premium_trial.max_spread_pct: 6.0`, `rank_spread_penalty: 1.0`;
  `live_execution.max_live_spread_pct: 10.0`, `require_ibkr_delta_at_send: true`; `iv.open_iv_flag_ratio: 1.10`,
  `open_iv_flag_vs_close: 1.15`, `open_iv_flag_until_et: "10:00"`; `income.vrp_lane:` (the example block, `mode: record`);
  `regime.leveraged_entry.governing` and `envelope.governing` gain `LABU: XBI`; `regime.leveraged_entry.pullback_only: [LABU]`.
  `config/settings.yaml`: `market_data.scan_priority` (R-7's list); `execution.entry_chase:` (the example block);
  `mastermind.fact_build_timeout_seconds: 180`, `usage_retry_minutes: 30`, `usage_retry_until_et: "08:30"`;
  `community.universe_review: true`, `community.request_timeout_seconds: 30`, `community.rubric:` (the example block
  with `operator_keeps: [HOOD]`). `config/value.yaml`: `universe.extra_names: []` (add names by hand if wanted).
- **Private `config/universe.yaml` header comments** (W-11): drop the stale lines naming SOFI/HIMS as moderate,
  MARA/RGTI/ASTS/RKLB, LABU/TSLL CC-only, `_UNIVERSE_CONTEXT`, and "Archived ... never loaded by the application" (the
  community scan reads the archive after Section E).
- **After Section D merges:** `python -m scripts.record_episodes --day 2026-12-10 --day 2026-12-11`; start the claim
  audit (MM-6, item 9): `python -m scripts.claim_audit sample --week 2026-W51`; run the first weekly
  `python -m scripts.mastermind_issues --week 2026-W52` on the following Monday.
- **After Section F merges:** `python -m scripts.backfill_prices --refetch XBI`.
- **Turning the lane on (later, by hand):** the P7 gate open (`python -m scripts.vrp_lane status` shows it), the
  pre-registration committed, Section D merged (the lane F7), then `income.vrp_lane.mode: on` and
  `premium_trial.enabled: false`, restart.
- **Still open, not in this plan:** D3 (idle cash), O-1 (the Flex token), R-13 (the off-disk backup), O-3 (the Monday
  Gateway check).

## File structure

| File | Change | Section |
|---|---|---|
| `ibkr`, `scripts/launchd.py` | restart validates first; stop needs no config | A |
| `src/analytics/liquidity.py` | `csp_spread_pct` | B |
| `src/strategies/cash_secured_put.py` | R1a, R1b, R2; lane tagging | B, C |
| `src/strategies/_evaluation.py` | `delta_margin` | B |
| `src/engine/risk_engine.py` | R1a mirror, R2, R1c, R3, R6; lane waiver | B, C |
| `src/engine/premium_trial.py` | spread cap; yields to the lane | B, C |
| `src/execution/executor.py`, `order_builder.py` | entry chase | B |
| `src/orchestrator/scan.py` | R4 key; R8 and lane recorders called | B, C |
| `src/regime/actions.py` | `record_open_iv_flags`, `record_lane_actions` | B, C |
| `src/storage/iv_history.py` | `prior_iv` | B |
| `src/analytics/realized_vol.py`, `fair_value.py` | `robust_rv`, `lane_min_credit` | C |
| `src/engine/vrp_lane.py` (new), `src/storage/vrp_lane.py` (new) | lane rules and record | C |
| `scripts/vrp_lane.py` (new) | status, stop, reset | C |
| `docs/runs/run-2/preregistration-vrp-lane.md` (new) | lane pre-registration | C |
| `src/common/config.py` | new typed blocks and keys; `archived_tickers` | A-G |
| `src/common/schemas.py` | `VrpLaneNote`, `TradeCandidate.vrp_lane` | C |
| `src/analytics/market_state.py` | MM-1 | D |
| `src/mastermind/{amend,brief,plan,prompts}.py` | MM-2, MM-3, MM-4 | D |
| `src/common/brief_view.py` | budget, latest run, health, week readers | D |
| `scripts/start.py` | amend polls, usage retry; community retry | D, E |
| `scripts/record_episodes.py` (new), `scripts/mastermind_issues.py` (new) | backfill; weekly issues | D |
| `src/orchestrator/eod_report.py` | episodes look back; health line; lane kill; LES indexes | C, D, F |
| `src/notify/formatters.py` | labels; lane card line; health line | B, C, D |
| `src/claude/prompts/strategist.py` | prose, rules, lane F7 | D |
| `docs/runs/run-2/mastermind-refinement.md` (new) | refinement protocol and log | D |
| `src/community/{rubric (new),book,metrics,verdict,report,runner,schemas}.py` | U-1..U-5, rubric | E |
| `src/reporting/universe_review.py` | U-4 | E |
| `docs/archive/UNIVERSE_RESEARCH.md`, `config/universe_archive.yaml`, `config/examples/universe.yaml` | W-11 | E, F |
| `src/analytics/leveraged_entry.py`, `src/execution/les.py`, `scripts/backfill_prices.py` | W-12 | F |
| `src/common/value_universe.py` | W-13 | G |
| `CLAUDE.md`, `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `How the scan works.md`, `config/examples/*.yaml` | docs per task | all |

## Not in this plan

| Item | Why |
|---|---|
| R7 settling window (`new_csp_not_before_et`) | Not recommended by the spec (§9.5): it loses measured credit for no measured gain |
| Ordinary `iv.min_iv_rank: 30` | Stays unless ruled separately (spec §9.4) |
| Covered calls' HV30 floor (`covered_call.py:290`) | Not studied (spec §9.4 out of scope) |
| D3 idle cash, D6 spreads (paused 2026-12-22, done), O-1 Flex token, O-3 Monday Gateway check, O-4 / R-13 backup, O-5 journal label | Operator items or separate work |
| A lane `on` switch-over | An operator step after the gate opens (Operator to-dos) |
| Promoting RV* into the ordinary gate | A later human ruling after the pre-registered bars (spec §9.4) |
| A biotech breadth source for LABU's washout | R-24 chose pullback and trend only |
| Changing `config/examples/universe.yaml` membership | R-23: about 40 tests read it |
| W-10 replay | Superseded by W-16 (§9.6) |
