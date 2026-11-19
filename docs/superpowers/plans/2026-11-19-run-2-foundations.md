# Run 2 Foundations (Plan A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task (natively, or one subagent per section on the labelled model and effort, with a stop between sections: the operator's token-light method). The plan has eight sections (A to H); each opens with **entry checks** that must all pass before its first task starts. **Tasks 15 and 23 (web) start by invoking the `da-vinci` skill**, and so does any subagent given them (say so in its prompt). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build everything Run 2 needs before the Mastermind knowledge layer: the run boundary and its re-anchors, R7's
second glide and S20 limit, R11's cross-book stacking, origin-based attribution and the R6 scoreboard, gate canaries,
the activation ledger, the P7 stabilisation gate, P5(b) escalation, the P8 unintended-position alarm, the gated
`/buy` / `/sell` path with its 5-point budget, the universe review report, the Phase 0 cleanups, and Track V (the
value verdict as a Python-built scenario menu).

**Architecture:** Deterministic modules only, except Track V's menu letter, which stays inside CLAUDE.md's second
written exception. New state lives in the trading DB (`run_boundaries`, `canary_days`, `mandate_days`,
`stabilisation_days`, `activation_signals`, `discretionary_intents`, `risk_verdict_daily`) and in `system_settings`
(the glide, the slow window, escalation). The scoreboard is read-only reporting tier (`src/reporting/scoreboard.py`);
the trading path reads only what the EOD run stores from it (`mandate_days`), never the module. Share origin
(`src/storage/share_origin.py`) is a neutral read-only deterministic module that both the reporting tier and the
discretionary budget read. The Rules Engine stays the only path to an order; `/buy` and `/sell` go through
`src/execution/stock_orders.py` and `risk_engine.validate_stock_order` at decision and send time.

**Tech Stack:** Python 3.12, ib_async, SQLAlchemy/SQLite, Pydantic, pytest, python-telegram-bot; FastAPI; Next.js 15 /
React 19 / Tailwind v4 / Vitest for two web tasks.

**Spec:** `docs/superpowers/specs/2026-11-12-mastermind-design.md` revision 5 (§ numbers below are its sections;
§16.0 is the authoritative ruling table). Plan A covers §6A P1-P9, the Phase 0 cleanup row of §15, and Track V
(§10.9). It amends the envelope spec `docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.4.1 (E4: the
second glide and S20) and §3.4.4 (E15: stacking across books). The Run 1 record `docs/runs/run-1/README.md` (§8
lessons N1-N5, §9 incidents, §10 the build table) is the source of the fixtures.

## Execution model

| Section | Tasks | Model | Effort | Why this model |
|---|---|---|---|---|
| **A, Run 2 tooling** (early-merge candidate) | 1-6 | sonnet | high | Small storage modules and CLIs, full code here (prototyped) |
| **B, Envelope levels** | 7-10 | sonnet | **xhigh** | The admission math of the gate and the sizer; prototyped, full code here |
| **C, Attribution and the scoreboard** | 11-15 | sonnet | high (11-14); high + da-vinci (15, UI) | Read-only reporting with exact contracts; one web card |
| **D, Liveness and gates** | 16-20 | sonnet | **xhigh** | Canaries, the P7 gate, escalation (a new Rules Engine reason) and the position alarm; prototyped |
| **E, The discretionary path** | 21-23 | sonnet | high; high + da-vinci (23, UI) | A new stock-order source through the existing path; command handlers specified here |
| **F, Universe report and Phase 0 cleanups** | 24-28 | sonnet | medium (25-27); high (24, 28) | Prompt and collector edits; two read-only reports |
| **G, Track V: value verdict menus** | 29-33 | sonnet | **xhigh** | A value-rule change inside the second written exception; Task 29 stops and asks |
| **H, Docs and finish** | 34 | sonnet (docs, high); then the operator's choice of whole-branch reviewer; sonnet fix pass (high) | high | Doc sweep |

**Run order and dependencies.** A → (early-merge question) → B → C → D → E → F → G → H → review → fix pass → merge
question. D needs C (the mandate state) and B (S20, the stacking reasons the canaries check). E needs C (share origin)
and D (the canary for the budget is added in Task 21, extending Task 16's set). G is independent of B-F but runs after
them so a single subagent never holds two value-rule changes at once.

**How a section runs (the orchestrator).** The main session is a Sonnet orchestrator at high effort. For each section:

1. Run the section's **entry checks** yourself, in order. **Any check fails: stop**, report the output, do not start
   the section. A failure that belongs to the previous section is fixed there (reopen its last task, record the ruling).
2. All pass: add a "Section X entry" row to the Progress log (gate result, date) in the worktree.
3. Spawn **one** subagent for the section with `model` and `effort` from the table (pass `effort` on every spawn). Its
   prompt names this plan, the section, the section's **Reads** list, and for Tasks 15 and 23: "Invoke the `da-vinci`
   skill before any UI code; never run `next build` or `next dev` inside `web/` (the operator's `.next` is shared): use
   G4's scratch copy." Tell it to commit each task, fill its Progress log row in the same commit (status, commit, gate,
   date, every ruling with its cost-if-wrong), and stop on any red gate it cannot attribute to its own change.
4. Verify the report yourself: `git log --oneline main..HEAD`, `git status --short`, gate counts against the section
   exit, and G1-G3 below.
5. **Stop and ask the operator before the next section.** After Section A the question is the early merge.

After Section H: **ask the operator** which whole-branch reviewer to use: **opus** at high effort (the usual method) or
**sonnet** at xhigh (Sonnet only). Spawn it as one subagent with superpowers:requesting-code-review; the orchestrator
confirms each finding in the code; one **sonnet** fix pass (high). **Ask before merge or push.**

**The early merge of Section A.** Section A adds no authority and changes no gate: it gives the operator the commands
P9 needs (the boundary row, the glide reset and anchor, the slow re-window, close-flat, the assignment backstop,
run-scoped retention) before the envelope's first Run 2 glide record is written. When Section A exits green, ask:
"Merge Section A to main now and restart?" On yes, from the **main checkout** (on `main`, clean apart from the
untracked `data/value_filing_reads.json`): `git merge --ff-only feat/run-2-foundations` then `./ibkr restart`. Record
the commit and restart time in the "Early merge" row, then the operator runs the boundary procedure (Operator to-do 1).
The branch keeps going on top.

**How to apply a step (for the implementer).** Steps give the exact names, signatures, keys, reasons and test names.
Where a code block is given, copy it (it was prototyped green on a code-only copy of `main` at ff77916); elsewhere
write the code to the stated behaviour under the stated tests, red first. Line numbers are from `main` at ff77916: if
an anchor does not match, stop and report rather than guess. Every new config key goes into the committed
`config/examples/<file>.yaml` with a one-line comment and into its pydantic class with the stated default; the
operator's private copy is an Operator to-do.

**Commit counts.** Each task is one commit and fills its own Progress log row. A0 adds one commit on `main` (this
plan). A review fix pass adds one commit.

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| **Plan written** | done | (this file, committed on `main`) | Prototyped Sections A, B, D (Tasks 1-2, 7-9's pure rule, 18's pure rule, 20's pure rule) on a code-only copy of `main` at ff77916: 25 new tests green; ruff clean; mypy clean (400 files). Full suite on the code-only copy: base 6,275 passed / 45 failed / 1 skipped; prototype 6,301 passed / 44 failed. The failures are environmental and identical in both (tests that read `data/` or need a git checkout); the three gitignore tests pass in the prototype copy because it is a git repo. Two existing tests newly fail on `s20_budget` (`tests/test_envelope.py::test_admits_rejects_a_put_that_breaches_l_of_t`, `::test_max_contracts_under_room_trims`): Task 8 Step 4 handles them | 2026-11-19 | Rulings R-A1 to R-G6 below; code facts F1-F12 |
| A0 setup | done | (see below) | Worktree `.claude/worktrees/run-2-foundations` on `feat/run-2-foundations` from c2d9fbc; 16 GiB free; `init_db` ok | 2026-11-19 | **R-A0 (orchestrator):** `tests/test_les_orders.py::test_record_mode_writes_les_record_and_sends_nothing` failed on a clean checkout (6,319 passed / 1 failed / 1 skipped): `record_stock_action` dates `sizing_actions` rows by the real clock (`today_et`) while the cycle ran at a pinned 2026-11-16, so from 2026-11-19 on the 3-session pace check blocked the second would-be buy, and it stays red from then on. Fixed in the test only (pin `src.regime.actions.today_et`); no source change. *Cost if wrong:* none (test-only) |
| Section A entry | done | | A1-A3 pass. A4 baseline after R-A0: pytest 6,320 passed / 1 skipped (full run was 6,319 + the one fixed, confirmed alone 15/15); ruff clean; mypy clean (397 files); vitest 1,639 passed (154 files); tsc and eslint clean | 2026-11-19 | |
| Task 1: run boundaries | done | (this commit) | focused tests 19 passed (`test_run_boundary`, `test_regime_fence`); `test_web_fence` green; ruff clean; mypy clean (398 files); full suite run at Task 2 | 2026-11-19 | **R-1a:** `scripts/run_boundary.py` is named like the `run_*` service entrypoints but is a plain CLI (no service, no IBKR); the plan names it and its test imports it, so it was built as written. *Cost if wrong:* none. **R-1b:** ARCHITECTURE.md/STATUS.md entries for the new module, table and script are written in Task 6 as the plan assigns, not in this commit. *Cost if wrong:* docs lag by five commits inside one section |
| Task 2: glide reset and anchor; slow re-window | done | (this commit) | focused 27 passed; full suite 6,335 passed / 1 skipped (run once over Tasks 1-3 together, 405 s); ruff clean; mypy clean (398 files) | 2026-11-19 | **R-2a:** `reset-glide` with no live snapshot at all (`latest_snapshot('live')` is None) is allowed with `--yes`: the plan refuses only when the latest snapshot's S10_gross is above target, and a first-ever reset on an empty book is the Run 2 start case. *Cost if wrong:* a reset on a book whose live snapshot was never written re-anchors from the next measurement, which the glide's own `no_glide_record`/start rule already measures on a full book. **R-2b:** the Task 2 gate's full suite was run after Task 3's code was in the tree (a first run was interrupted by my own mid-run edit and discarded), so 6,335 covers Tasks 1-3 |
| Task 3: campaigns close-flat | done | (this commit) | focused: `test_campaign_close_flat` 5 passed, `test_build_campaigns` + `test_campaign_basis` green; full suite as Task 2 row; ruff clean; mypy clean | 2026-11-19 | **R-3a:** one test beyond the plan's four (the CLI refuses with no snapshot, dry-run changes nothing, then closes). **R-3b:** the EOD runs `close_flat_campaigns(positions, ...)` inside the same try as the assignment loop, immediately before `save_position_snapshot`; Task 4 inserts its backstop call ahead of it. *Cost if wrong:* if `get_positions` ever returned an empty list on a glitch rather than raising, every open campaign would close and the next put on each name starts a new one (assigned flag and wheel basis of an open assignment would be lost until re-marked); `get_positions` raises on a failed fetch, so this is theoretical |
| Task 4: the assignment backstop (GOOGL) | done | (this commit) | full suite 6,341 passed / 1 skipped (412 s); focused 30 passed (`test_campaign_assignment_backstop`, `_basis`, `_rollup_semantics`, `_close_flat`, `test_build_campaigns`); ruff clean; mypy clean (398 files) | 2026-11-19 | **Diagnosis (Step 1, scratch copy of `income_system.db` and `logs/eod.log`):** neither (a) nor (c) as stated. The Oct 26 EOD ran (ET 16:15, `reconcile {closed_early: 2}`, no assignment line) while both Oct-26-expiry puts were still in the book (snapshot of Oct 26 holds 300 GOOGL + 345P + 350P); the assignment posted overnight (live exec 2026-10-27 02:42:46Z, but the rows reached the ledger only at the 13:30:46Z reconnect after the outage). At 13:30:07Z `reconcile_external_closes` booked each put as a BUY 1 @ $0.00 with `close_reason='manual'` (fills 100/101), netting both legs to 0. The Oct 27 EOD (shares now 500, puts gone) therefore had nothing to detect: `open_shorts_from_ledger` lists only `verdict_ledger` rows still net short, and these two were rolled legs, with no verdict-ledger row at all (candidates `aa04228499beb6a4`, `67ad2ac2c209a143`; the ledger's last GOOGL row is the Oct 14 scan), and each was already net flat. It is (b), more exactly: the detector is structurally blind to rolled legs and to legs the external-close reconcile has already zeroed. The campaign `GOOGL-4dcf959d` stayed `assigned=0`, then Run 1's hand liquidation closed it (`closed_by run1_liquidation_2026-11-18`). **R-4a:** `_record_assignment` takes `contracts` from the ledger row's quantity, because the leg's net short from its fills is 0 once the $0 buy is booked; the per-leg records live in `payload['assigned_legs']` (shares, strike, premium), the totals are rebuilt from them, and a leg's 'prior' excludes the other assigned legs (IBKR nets each assigned put's own premium). Single-leg results are unchanged (the existing basis tests pass). A second assignment in one open campaign now accumulates instead of overwriting; only `prior_legs_premium` feeds the gate's basis. *Cost if wrong:* a wheel with a put assigned, shares called away and a second put assigned inside one open campaign carries the first assignment's prior in the basis until close-flat closes the campaign (it closes on the next EOD once the book is flat). **R-4b:** an execution dated before the campaign's `opened_date` is never applied to it (a closed-flat name's old assignment inside the 10-day window must not flag the next campaign); a put assignment with no matching campaign leg flags `assigned` without a basis (warning logged) and still records its key. *Cost if wrong:* a manual put assigned on a wheel name flags its campaign assigned with no basis, which is what the diff path does too. **R-4c:** the backstop runs in the EOD before `close_flat_campaigns`, window `today - 10 days`, inside the existing try |
| Task 5: run-scoped retention | done | (this commit) | focused 83 passed (`test_run_retention` 5 new, `test_portfolio_snapshots`, `test_portfolio_snapshot_config`, `test_eod`, risk-verdict tests); ruff clean; mypy clean (398 files); full suite at Task 6 | 2026-11-19 | **R-5a:** `purge_old_risk_verdicts` and `prune_portfolio_snapshots` gained a keyword-only `now` (the plan's tests pass one); the EOD's inline prune is now `eod_report._retention_step(today)` (rollup, purge, prune) so the envelope-snapshot test can call the real step. **R-5b:** an unreadable `run_boundaries` table fails closed: `portfolio_snapshots` pruning is skipped and non-generator verdicts are kept whole (generator rows still go at 14 days, they never depend on the floor). *Cost if wrong:* a broken boundary table lets those two tables grow until it is readable. **R-5c:** `rollup_daily` keys a day on the ET date of `created_at` and never rolls up `upto`'s own day (a day still filling); `reason` is cut to 48 characters, `stage` NULL is stored as an empty string. *Cost if wrong:* a reason longer than 48 characters shares a bucket with another that has the same 48-character prefix |
| Task 6: the Run 2 boundary procedure (SETUP) | done | (this commit) | **Section A exit:** full suite 6,346 passed / 1 skipped (413 s; baseline 6,320 + 26 new: 4 + 6 + 5 + 6 + 5); ruff clean (863 files formatted); mypy clean (398 files); G1 fences 111 passed; G2 grep prints nothing; G3 `-k live` 2 passed; `py_compile` ok on the three scripts | 2026-11-19 | **R-6a:** the plan asks for 'three rows' in a SETUP scripts table, but SETUP has no single scripts table (each section has its own), so §21 carries its own table (run_boundary show, mark, campaigns close-flat, and the two envelope re-anchors) and the two `scripts.envelope` rows are also in §20's table beside `reset-slow-breaker`. **R-6b:** the ARCHITECTURE folder-guide entries for Tasks 1-5 (new `run_boundary.py`, `scripts/run_boundary.py`, `scripts/campaigns.py`, the two new tables, and the changed storage modules) were all written here, as the plan assigns; STATUS.md has a new dated section placed above the risk-envelope section. *Cost if wrong:* none (docs only) |
| Early merge (A) | done | ff-only to `main` at e3934ec | Operator said yes; `./ibkr restart` 2026-11-19 08:56:23Z; `./ibkr status`: supervisor, gateway, command_drain, news, value, monitor, halt, scan_loop, eod, iv_history all OK (watchdog agent shows `not` loaded: `restart` never touches it) | 2026-11-19 | Operator to-do 1 (SETUP §21 boundary procedure) is the operator's to run |
| Section B entry | done | | B1: Section A on `main` (e3934ec), gate green: pytest 6,346 passed / 1 skipped, ruff clean, mypy clean (398 files). B2: all five anchors found (`limits_on` now at envelope_state.py:161 after Task 2). B3: nothing pre-exists | 2026-11-19 | |
| Task 7: R7's second glide | done | (this commit) | focused 197 passed (`test_envelope_r7` 6 new, `test_api_envelope` +1, envelope/gate/survivability/hedge-bridge/config-keys/fences/openapi); ruff clean; mypy clean (398 files); tsc clean; full suite at Task 8 | 2026-11-19 | **R-7a:** `test_the_example_config_carries_r7_and_r11` ships here as `test_the_example_config_carries_r7` (the three R7 keys only), because the plan's version asserts Task 9's stacking keys and would leave the commit red; Task 9 renames it to the plan's name and adds those assertions. *Cost if wrong:* none. **R-7b:** `formatters.py` has no glide line (only `format_envelope_line`'s `L(t)`, which already reads `limits_on`), so nothing changed there; `_glide_text` and the API glide (`s10_target2`, `weeks2`, `weeks` now the last week) show the second phase, plus one API test beyond the plan (`test_get_envelope_reports_the_second_glide`). *Cost if wrong:* none. **R-7c (ruled by orchestrator):** the bridge hedge ends at the first phase's end (week 13, envelope spec §3.10 / OR9), not at week 26: `envelope_state.first_glide_end(record)` = start + 7 x `weeks` is stored as the programme's `glide_end` and named in the start notice by `src/hedge/manager.py`; `glide_end` keeps meaning the last phase (week `weeks2`), and `record.weeks` stays the first phase's length (only the API's `GlideSpan.weeks` / `glide.weeks` shows the last week). Fix commit after Task 10, test `test_the_bridge_ends_with_the_first_glide_not_the_second`. *Cost if wrong:* none (matches spec). `survivability.py` still builds a one-phase `GlideRecord` from `glide_targets` (the harness replays the 13-week glide, as before). **R-7d:** `web/lib/api-types.ts` regenerated from the local `docs/web/openapi.json` with `npx openapi-typescript ../docs/web/openapi.json -o lib/api-types.ts`, because `npm run gen:api` fetches `127.0.0.1:8787`, the operator's running API, which does not carry the change. *Cost if wrong:* none |
| Task 8: the S20 admission limit | done | (this commit) | full suite 6,360 passed / 1 skipped (416 s; baseline 6,346 + 14 new: Task 7's 7, Task 8's 3 + 4); ruff clean; mypy clean (398 files); `test_openapi_current` green | 2026-11-19 | **R-8a (Step 4):** exactly the two predicted existing tests newly failed and no other: `tests/test_envelope.py::test_admits_rejects_a_put_that_breaches_l_of_t` (expected list gains `s20_budget`) and `::test_max_contracts_under_room_trims` (room built with `replace(room, s20_limit=None)`, it tests S10's trim). *Cost if wrong:* none (tests only). **R-8b:** the value gate treats a room with an `s20_limit` and a buy with no `s20_per_dollar` as `envelope_unmeasured` (fail closed, mirroring the S10 rate check); `stage3` computes both rates from the same betas, so a name has both or neither. *Cost if wrong:* a ValueEnvelope built by hand with an S20 limit and no S20 rates refuses every buy (no production path builds one). **R-8c:** the plan names `s20_limit` for the API; it is `limits.s20` on `GET /envelope` (beside `s10`, `uew`, `t20`, which are also limits), read from the snapshot's stored `s20_limit` (null on a snapshot written before this task); `envelope_snapshots.s20_limit` is added to `_ADDED_COLUMNS`. The executor's send-time refusal text gains the S20 figures only when `s20_budget` is among the reasons. *Cost if wrong:* a rename of one field. `web/lib/api-types.ts` regenerated from the local openapi file as in R-7d |
| Task 9: R11 underwater stacking across books | done | (this commit) | full suite 6,377 passed / 1 skipped (416 s; Task 8's 6,360 + 17 new: `test_envelope_r7` +11, `test_tech_cap_stacking` +6); ruff clean; mypy clean (398 files); fences green | 2026-11-19 | **R-9a:** the wheel-view basis is `adjusted_cost_basis_for(...) or the position's average cost`, exactly as `covered_call.py` and `roll_pipeline.py` read it: the helper returns None for any name with no assigned campaign, so using it alone would have blocked every held name; a zero or missing average cost is unknown (None), never a zero basis. *Cost if wrong:* a manual share lot is judged against IBKR's average cost, not a campaign-adjusted one. **R-9b:** `UnderwaterFacts` is a `pydantic.dataclasses.dataclass` (frozen) in `schemas.py`, because the plan's tests construct it positionally (`UnderwaterFacts(0, None, basis=110.0, atr14=3.0)`), which a `BaseModel` refuses. **R-9c:** `build_sizing_context` fills `underwater` only for a caller that passes `positions` (the scan, the send-time re-gate and the replay do; the LES send path does not and has no CSP to judge). Names = wheel-view stock names, every name with LES executions and, while `value_exposure().active`, the value book's names; shares and cost come from `wheel_shares.book_shares` (value only while active); a database failure propagates like the rest of the context. A held name with no entry, no basis or fewer than 15 stored bars blocks (fail closed, R-B3). *Cost if wrong:* a held name with no price history gets no new put until bars exist (plan's own cost); with `stacking_rule` off (the ship default, and always in live) it is only recorded. **R-9d:** one existing test newly failed on a held name with no facts: `test_tech_cap_stacking.py::test_tech_cap_off_records_only` (`limits_would` gained `stacking_underwater_block`). Fixed by giving the file's `ctx()` helper benign facts (basis $100, ATR 3, no other books) for every `TECH` name, since those tests are about the other limits; no other existing test changed. **R-9e:** the off-switch generator record names the rule (`stacking would underwater_halve: 10 -> 5`); the gate's `limits_would` carries the full reason name and `LIMIT_RECORD_KINDS` maps both new reasons to `stacking_record`. Reason text added to `formatters.py`, `routers/options.py` and `_evaluation.py`. Beyond the plan: 6 tests in `test_tech_cap_stacking.py` (the plan's four plus the basis blend / fail-closed gaps and the one-lot gate halve) and 4 context tests in `test_envelope_r7.py` (`book_shares`, the facts from every book, value off adds none, positions-free context) |
| Task 10: large slots count every book | done | (this commit) | **Section B exit:** full suite 6,381 passed / 1 skipped (411 s; baseline 6,346 + 35: Task 7 +7, Task 8 +7, Task 9 +17, Task 10 +4); ruff clean (865 files formatted); mypy clean (398 files); G1 fences 111 passed; G2 grep prints nothing; G3 `-k live` 2 passed; tsc clean (Task 7) | 2026-11-19 | **R-10a:** the plan's wording of the first test (two names already large in `positions` plus an LES holding) cannot show the LES effect at `max_large_positions: 2` (the slots are full without it), so the test uses one large name in `positions` and one LES holding: with the LES book empty a third name's large lot passes, with `TQQQ` at $70,000 it is refused `large_position_slot_full`; a small LES holding (under the 10% threshold) takes no slot, and an unreadable LES book adds nothing. The generator test sizes the same case to nothing (a $52,000 lot) and the gate refuses it with the same reason. Tests patch `les_exposure` in `src.engine.risk_engine` and `src.strategies.cash_secured_put`, where each imports it. **R-10b (section note):** pytest is +35 over the Section A baseline, not +22, because Tasks 7-9 each carry a few more tests than the plan lists (R-7b, R-9e). *Cost if wrong:* none |
| Section C entry | done | | C1: Section B exit holds (5 commits incl. the bridge fix a21d098): pytest 6,383 passed / 1 skipped, ruff clean, mypy clean (398 files), G1 111 passed, G2 empty, G3 2 passed. C2-C4 pass. **Orchestrator ruling O-B1:** the plan's R7 code made the hedge bridge end at week 26; ruled it ends at the first phase's end (spec §3.10 / OR9: the bridge runs during the 13-week glide), fixed in a21d098. *Cost if wrong:* none (paper-only). Operator said 'continue to the end': sections C-H run without the between-section stop; Task 29's stop, the reviewer choice and any merge/push still ask | 2026-11-19 | |
| Task 11: share origin | done | (this commit) | focused: `test_share_origin` 9 passed (the plan's 7 + a repair/value-sell case + a split case), `test_regime_fence` and `test_web_fence` green; ruff clean; mypy clean (399 files); full suite at Task 13 | 2026-11-19 | **R-11a:** `option_book(row, wheel_contracts, wheel_days=None)`: the plan's signature has no trade date, yet its rule says the match is on the same trade date; the optional `wheel_days` (contract to the ET dates the wheel traded it, from `wheel_contracts()`) adds the date test, and without it the contract alone matches. A `system` option row reads `wheel` (the scoreboard's book names). *Cost if wrong:* a caller that omits `wheel_days` reclaims a manual trade in a contract the wheel also traded on another date. **R-11b:** a sell with a `manual:` ref, an `Ex` code or no ref takes wheel and manual lots FIFO together (the plan names only the no-ref case); `repair:` and a call assignment take wheel first, then manual. *Cost if wrong:* a `manual:` sell attributes P&L to the wheel column when it should be manual (Task 21 can revisit when the `manual:` source exists). **R-11c:** a sell with no lot to take (HIMS: the `Ex` sell of 1,000 precedes the assignment of 3,000) is a deficit: the next buy in the same pool (wheel/manual together, or value, les, hedge each alone) covers it first and the sold flow is re-originated to that buy's origin, so the pair nets to wheel 2,000 and its flows to wheel. An uncovered deficit's flow stays `wheel` (placeholder) and `open_lots` never shows a short. *Cost if wrong:* an unmatched sell's cash lands in the wheel column. **R-11d:** `Lot.cost` is per share (the buy's price, commission excluded); a flow's `cash` carries the commission. **R-11e:** the ARCHITECTURE folder-guide row is written here; the Task 34 sweep refines it. The loader `tests/fixtures/run1_executions.py` creates one wheel candidate and SELL fill per distinct (underlying, strike, expiry) of the non-superseded `A;C` put rows |
| Task 12: benchmark closes | done | (this commit) | focused: `test_benchmark_closes` 7 passed, `test_data_providers`, `test_research_config`, `test_hedge_fence`, `test_web_fence`, `test_config_keys` green; `py_compile scripts/run_research_worker.py` ok; ruff clean; mypy clean (401 files); full suite at Task 13 | 2026-11-19 | **R-12a:** the provider's `adjusted_closes(symbols, period)` reads `Adj Close` and `Close` from one `auto_adjust=False` download (`Adj Close` is what `auto_adjust=True` calls `Close`), so a single fetch fills both table columns; it returns `{symbol: {date: (adj, close or None)}}` and is added to the `BulkPriceProvider` protocol and `YFinanceBulkPriceProvider`. *Cost if wrong:* none (same adjusted numbers). **R-12b:** `research.benchmarks` / `research.benchmark_hour_et` are direct keys of `ResearchCfg` and get a new `research:` block in `config/examples/settings.yaml` (the example had none). A provider exception inside `refresh_benchmarks` is caught per batch (logged, returns 0 for it), so `run_job` still heartbeats. **R-12c:** `benchmark_view` reads `obs_date` text with plain `sqlite3` (no SQLAlchemy), and takes a date range as the plan's signature says. ARCHITECTURE rows written here |
| Task 13: the scoreboard | done | (this commit) | full suite 6,417 passed / 1 skipped (405 s; Section B exit 6,383 + 34: Task 11 +9, Task 12 +7, Task 13 +18); `test_scoreboard` 18 passed, `test_web_fence` / `test_regime_fence` / `test_config_keys` green; ruff clean; mypy clean (404 files) | 2026-11-19 | **R-13a:** `MandateState` is a plain frozen dataclass in the new `src/common/scoreboard_types.py` (standard library only; on the regime fence list with `src/storage/stabilisation.py`), re-used by `scoreboard.py`, so the storage module never imports the reporting tier. *Cost if wrong:* none. **R-13b:** `mandate_state` names the beta leg before the drawdown leg when both breach; `beta_window` is None while the beta is unmeasured. `legs_excess(acct, bench, *, window=20, band_pct=3.0)` classifies a session by the benchmark's trailing window ending the session BEFORE it, so the first 20 sessions of a run are in no leg (all three read 0.0 until then; keyword defaults added because the plan's signature has no config argument). *Cost if wrong:* the leg split is empty for a run's first month. **R-13c:** `pnl_by_book` assumes the window starts at a run boundary (flat of options; stock held then valued at cost; an option open before `since` contributes its end mark but not its earlier premium). Stock marks come from the latest portfolio snapshot (cost with no price); spreads through the new `spreads_view.pnl_between(start, end)` (the plan names the view but its only function was daily); the hedge book through `hedge_view.pnl_today` summed over weekdays (skipped when no programme exists); ledger rows tagged `spreads` / `hedge` are left out of the option cash so nothing is counted twice. An unreadable spreads db omits the `spreads` key and lists a gap. **R-13d:** the Run 1 line is computed by `run1_figures()` from the two boundaries and the benchmark's closes on those dates (None until both boundaries and both end closes exist); the benchmark's base is the close on the run's boundary DATE (Run 2's boundary is 13:53 ET, the close is 2 hours later). *Cost if wrong:* a few basis points in the first session. **R-13e:** `usd_series` skips a snapshot captured before `pnl.NET_LIQ_USD_FROM` (SGD era) and reads the cutoffs through the `pnl` module attribute, so the existing test fixture that zeroes them applies; the run's first point is the boundary's own NLV (the boundary day's snapshot or journal row is ignored); the EOD stores nothing when no boundary exists (`_store_mandate_state`, one `mandate_days` row a day, upserted). `put_write` takes `dte` and `delta` keywords (defaults 35, 0.25) and the config values are passed by `build_scoreboard`. CLAUDE.md's reporting-tier paragraph and ARCHITECTURE rows are written here |
| Task 14: the headline, the protection-status line, `GET /scoreboard` | done | (this commit) | full suite 6,426 passed / 1 skipped (417 s; Task 13's 6,417 + 9: `test_scoreboard_lines` 6, `test_api_scoreboard` 3); G1 fences 105 passed with `test_openapi_current`; ruff clean; mypy clean (406 files); `docs/web/openapi.json` and `web/lib/api-types.ts` regenerated (the latter from the local file, as R-7d) | 2026-11-19 | **R-14a:** `GET /scoreboard` calls `build_scoreboard` / `protection_statuses`, which read through the storage engine's `session_scope`, not the API's `mode=ro` engine: the builders are shared with the EOD run and the plan says the router reads through them. The one precedent is `routers/universe.py`; no test forbids it and the reporting tier cannot write (fenced). *Cost if wrong:* the API process opens a second (read-write handle, read-only use) engine on the trading DB; if the operator wants a strict `mode=ro` read, the builders need a session parameter (a follow-up, not a rename). **R-14b:** the plan's 'old realised headline becomes `premium booked (assignments book zero): $X`' is the metrics block's `Premium ... cashflow` line, now `premium booked (assignments book zero): +$142` (inside the code block, unescaped); the existing test that asserted 'cashflow' was updated to the new label (`test_format_eod_summary_labels_figure_as_premium_booked`). The scoreboard lines and the protection block are optional keyword arguments of `format_eod_summary` (and positional of `format_account`), so every other caller is unchanged; with no run boundary the EOD omits the scoreboard lines and still sends the protection block. **R-14c:** `protection_statuses()` reads: repair proposals as `on` always (they have no switch, tap-only) with `last_fired` the newest `repair_proposals.day`; the slow breaker's `last_fired` is its trip record's `at` (a reset rewrites the record, so a reset trip is forgotten); LES `last_fired` is the newest `les_signals.asof` (any recorded signal, as the plan words it), not the newest non-zero tier; `hedge_view.last_order_day()` added for the bridge. *Cost if wrong:* a `last fired` date that is a record date, not a decision date. **R-14d:** `/account` builds the three headline lines (not the extra legs/Run 1 lines) and the protection block from `approval_service._scoreboard_headline`, best-effort. `docs/web/api.md` and ARCHITECTURE rows written here |
| Task 15: the web Home headline (da-vinci) | done | (this commit) | **Section C exit:** vitest 1,650 passed (156 files; baseline 1,639 + 11: `MandateCard` 7, `ProtectionStrip` 3, `HomePage` +1); tsc clean; eslint clean; da-vinci lint (`scripts/lint.py`) clean; **G4 scratch build** green (`next build` in the scratchpad copy); pytest 6,426 passed / 1 skipped (Task 14's run, no Python changed since: Section B exit 6,383 + 43), ruff and mypy clean (406 files); G1 fences, G2, G3 pass (see the section exit run) | 2026-11-19 | da-vinci invoked first (web/DESIGN.md `ratified`; Home is an existing surface, so no workshop and no new token: the cards inherit Card, StatusWord, the hatch and the muted/flag tokens). **R-15a:** both cards sit under the All strategy filter only (the mandate is the whole account's); the Mandate card and Protections strip share one `GET /scoreboard` query. A breach is `StatusWord tone=flag` reading `Breach: beta|drawdown` (DESIGN.md: flag amber is warnings, loss colour is signed money only), the breach sentence quotes only the payload's two drawdowns (the thresholds are not in the payload). **R-15b:** the plan's 'the hero's realised figure' has no literal figure in `AccountHero` (its delta is the account value's); the realised figure on the hero is the calendar button, so its `title` and the calendar sheet's caption now read 'premium booked (assignments book zero)' (the button's `aria-label` and the sheet title are unchanged). *Cost if wrong:* a caption, not a number. **R-15c:** vitest +11 not +6 (the plan's list plus unknown, no-boundary, load-failure and filter cases). `web/DESIGN.md` Surfaces and Decision Log, `web/CLAUDE.md` and ARCHITECTURE updated |
| Section D entry | done | | D1: Section C exit holds (5 commits): pytest 6,426 passed / 1 skipped, ruff clean, mypy clean (406 files), vitest 1,650 passed, tsc and eslint clean, G1 111 passed, G2 empty, G3 2 passed, G4 green (implementer). D2 anchors all found; D3 prints 5. **Orchestrator ruling O-C1 (Task 14 design question):** `GET /scoreboard` reads through the storage engine's `session_scope` (via `build_scoreboard`, as the plan's Task 14 mandates) rather than the API's `mode=ro` engine; `portfolio.py` cites design invariant §4.2 (API reads through its read-only engine; the universe composer is the one documented exception). Ruled: it stands as a second documented exception, because `build_scoreboard` and everything under it (share_origin, run boundaries, switches) read through `session_scope` and converting them to take a session factory is a large refactor for a read-only path that the reporting-tier fence already proves writes nothing. *Cost if wrong:* the API process opens a second read-write handle on `trading.db`; to be listed for the operator at the end with the follow-up (a session parameter on the builders) and noted in the Task 34 doc sweep | 2026-11-19 | |
| Task 16: gate canaries | done | (this commit) | focused: `test_canaries` 20 passed (the plan's 5 + 15), `test_regime_fence` / `test_web_fence` / `test_eval_skills` green, `-k "eod or envelope or repair"` 248 passed; ruff clean; mypy clean (407 files); full suite at Task 18 | 2026-11-19 | **R-16a:** the canary name is the first `actively_wheeling` name that is not leveraged, a spreads or a hedge underlying and has a beta in the inputs (and an SMH beta if it is a semis name); its spot is a synthetic $100, not "a spot in the inputs", because a flat book carries none and every scenario is homogeneous in price (the loss as a share of NLV is the same at any price). *Cost if wrong:* none (a name with no beta reads `unmeasured`, which fails the session). **R-16b:** the line is sized from the room's limit, but the S20 check then runs against `get_envelope_cfg().s20_limit_pct` (read in the canary), so a stale or loosened S20 limit fails (`test_a_loose_config_fails_its_canary` patches `src.engine.canaries.get_envelope_cfg`, since `get_envelope_cfg()` builds a fresh object each call). The group cap and underwater canaries are sized from the same config value they test, as the plan words them, so they catch a broken validator or wiring (and, for underwater, a threshold above 20% of NLV), not a loosened `tech_cap_pct`. *Cost if wrong:* a loosened `tech_cap_pct` passes its canary. **R-16c:** no sizing context (`build_sizing_context` returned None or raised) reads `unmeasured` for `group_cap`, `stacking`, `underwater` and `sleeve`; no leveraged ETF in `sizing.leverage` reads `sleeve` `off`; `leveraged_sizing.enabled: false` reads `sleeve` `fail` (the cap is then not 0). A canary that raises is a `fail`, never skipped. *Cost if wrong:* a data gap shuts the gate for 10 sessions, visibly. **R-16d:** in live the day is stored and the alert reads off (Global Constraints: the canaries' alerts are paper only); the alert goes to the main chat through `send_notice(..., thread="main")`. An EOD whose canary step could not store a row leaves a gap, which keeps the gate shut (`canary_history_short`). **R-16e:** the sleeve with a path checks that a lot one unit over `sleeve_room_usd` (in dollars: `(contracts that fit + 1) x unit > room`) is refused; a zero room passes. An unreadable LES book (`inf` room) is `unmeasured` |
| Task 17: the activation ledger | done | (this commit) | focused: `test_activation` 26 passed; fences (`test_regime_fence`, `test_value_fence`, `test_spreads_fence`, `test_news_fence`, `test_web_fence`, `test_hedge_fence`, `test_eval_skills`, `test_wheel_spreads_isolation`) green; `-k "config or eod or start or fence or format or activation or canar or scoreboard or isolation"` 645 passed; `py_compile scripts/run_*.py` ok (never imported); ruff clean; mypy clean (409 files); full suite at Task 18 | 2026-11-19 | **R-17a:** `scripts/run_boundary.py` is a CLI, not a daemon (R-1a), so it records no start (R-D3: "each long-running entrypoint") and `test_every_run_script_records_its_start` names it as the one exemption; the other eight `run_*.py` each carry one `record_process_start("<label>")` line, the label from `scripts/start.py` (`eod` for the EOD). `run_approval_service.py` and `run_eod.py` have no `main()` of their own (they call `src.notify.approval_service.main` and `src.orchestrator.eod_report.main`), so the call sits before that `main()` call; `run_value.py` imports it lazily inside `main()` and `tests/test_value_fence.py`'s entrypoint allow-list gains `src.storage.process_starts` (a named, extended allowance; `system_settings` only, no wheel layer). *Cost if wrong:* none. **R-17b:** `StabilisationDayRow` (the `stabilisation_days` table) and the `stabilisation_days(since)` reader land here, not in Task 18, because the ledger's `stabilisation_days:10` detector (a Task 17 test) reads them; Task 18 adds `save_gate_day`, `gate_open` and the gate. *Cost if wrong:* none. **R-17c:** `ActivationItem` carries a seventh field, `process` (default `"none"`), so the EOD line can name the stale daemon; a missing start record or a git that cannot compare reads `unknown` (never `present`), and `summary_line` adds `· unknown: N` when any item is unknown. `switch_on:slow_breaker` is present for any threshold other than `off`. Run-scoped detectors count from the current boundary's day (every row when none is marked; the gate itself reads shut with no boundary). *Cost if wrong:* the EOD line is one clause longer. **R-17d:** the EOD line rides `format_eod_summary(..., gate_lines=...)` (a new optional keyword, MarkdownV2-escaped after the protection block) so the gate line (Task 18) and this one share a place; no new formatter function |
| Task 18: the P7 stabilisation gate | done | (this commit) | full suite 6,493 passed / 1 skipped (420 s; baseline 6,426 + 67: Task 16 +20, Task 17 +26, Task 18 +21); `test_stabilisation_gate` 15 + 6 gate tests in `test_envelope_switches`; G3 `-k live` green; ruff clean; mypy clean (410 files) | 2026-11-19 | **R-18a:** the new refusal broke nine existing tests that turn a gated value on (`test_envelope_switches` x2, `test_les_orders` fixture and `test_refused_in_live_even_with_a_tap`, `test_leveraged_sleeve` x2, `test_spreads_service` x2, `test_index_1x_and_t20`, `test_les_replay`): each now opens the gate first through `tests.conftest.open_gate()` (a stored open row for today), and no assertion was weakened. `test_refused_in_live_even_with_a_tap` stores the `on` in paper before going live, because the gate also refuses it in live (`run(store=False)`). *Cost if wrong:* none (tests only). **R-18b:** `gate_open()` reads shut in live as well (reason `envelope_not_on`), and a gate row older than 4 calendar days reads `gate_row_stale`, a missing one `no_gate_row`, an unreadable table `gate_unreadable`. With no run boundary marked `gate_inputs` returns empty sequences, so the gate is shut by `canary_history_short` (fail closed; the Run 2 start needs its boundary anyway). Only sessions on or after the current boundary's day count, and S10 over L(t) counts from `max(glide start, boundary day)`. *Cost if wrong:* a Run 2 started with no boundary row cannot open the gate. **R-18c:** the EOD stores a shut row with reason `inputs_unreadable` when an input cannot be read (rather than leaving a gap), after the canaries and before the activation line; the line is `P7 gate: shut (<reasons>)` / `P7 gate: open`, sent through `format_eod_summary(gate_lines=...)`. `apply_reports` reports a refused PASS in its notice (`<id> PASS: <switch> -> <value> not applied: <reason>`), once per EOD while the gate stays shut. *Cost if wrong:* one extra notice a day. **R-18d:** `scripts.envelope gate` prints the last 20 rows (newest first) and `gate open now: <bool>`; the existing `stabilisation` subcommand (envelope spec §3.8's three conditions for raising a limit) is a different thing and is untouched |
| Task 19: P5(b) escalation | done | (this commit) | full suite 6,515 passed / 1 skipped (423 s; Task 18's 6,493 + 22 new in `test_escalation`; one existing test adjusted, below); ruff clean; mypy clean (411 files); fences green | 2026-11-19 | **R-19a:** the drawdown needs the high's day to net out the flows since it, so `portfolio_snapshots.window_high_and_day` is added (`window_high_net_liq` now calls it, behaviour unchanged); the plan lists neither file. Net flows are the ledger's `deposit` / `withdrawal` cash events on or after the high's ET day (a non-USD event is converted at `fx_rates`, left out and logged with no rate). *Cost if wrong:* none (the account has no deposit or withdrawal on record). **R-19b:** `evaluate_escalation` leaves the state alone when the drawdown cannot be measured (no snapshots, no net liquidation); only an **unreadable row** reads active (`is_active()`), and `is_active()` is False in live. The threshold test is `drawdown >= escalation_pct` (15.0% exactly activates). It is evaluated in the order poll (notice to the main chat), the scan (`send_notice`) and the EOD (`_evaluate_escalation_step`, main chat). *Cost if wrong:* an unmeasurable drawdown neither escalates nor clears. **R-19c:** the generator refuses with the same reason before sizing (`REASON_ESCALATION_CSP_STOP` in `_evaluation.py`), and a screen with no `envelope` while the escalation is active stops every put, as the gate does. The pass-1 reason is placed right after the roll flag, before the sleeve block. Reason text added to `formatters._REJECT_REASON_LABELS` and `routers/options._REASON_LABELS`. **R-19d (must-answer):** while active the EOD posts today's new proposals marked (`run_repair_step(..., must_answer=)`) and every earlier pending one again (`run_must_answer_step(..., before=today)`), so one session never posts a card twice; a Hold button (`repair:<id>:hold`) only replies 'Send /hold <id> <your reason>'. `/hold` needs an id and a reason, moves a **pending** proposal to `held` (`hold_reason`, `decided_by` telegram, a new nullable column through `_ADDED_COLUMNS`) and sells nothing; a held proposal is no longer re-posted but keeps its shadow marks. `hold`/`pending_proposals` live in `repair_proposals.py`. **R-19e:** `tests/test_execution.py::test_process_queued_orders_auto_trips_halt_on_drawdown` (a 15% drawdown) now also sees the escalation notice in `bot.send_message`; it filters that one notice out and asserts it separately, and the halt alert's two destinations are still asserted exactly. Help text, README, SETUP (commands and troubleshooting) and ARCHITECTURE rows written here |
| Task 20: the unintended-position alarm | done | (this commit) | **Section D exit:** full suite 6,534 passed / 1 skipped (420 s; Section C exit 6,426 + 108: Task 16 +20, Task 17 +26, Task 18 +21, Task 19 +22, Task 20 +19); ruff clean; mypy clean (412 files); G1 fences 111 passed; G2 grep prints nothing; G3 `-k live` 3 passed; `py_compile scripts/run_*.py` ok | 2026-11-19 | **R-20a:** `Explained` gains one field beyond the plan's copy, `hedge_short` (default empty): a hedge vertical's short leg is the hedge book's own position, and with only `hedge_long` it would raise `size_unexplained` every day it is open. The plan's two pure tests pass unchanged. *Cost if wrong:* none (an alarm only). **R-20b:** `spreads_view.open_legs()` (and the plain `OpenSpreadLeg`) is added, because the plan's `run_position_audit` reads 'spreads_view open legs' and the view had only P&L functions; it lists the short leg at `-contracts` and the long wing at `+contracts` of every real-mode (`paper` / `live`) spread still `open` or `expiring`, on `spreads.underlying`. *Cost if wrong:* none. **R-20c:** an unreadable hedge or spreads book (`None`), a broken view, a broker that cannot say or any other failure skips the cycle (logged, `[]` returned, no message): without the hedge book the audit cannot tell its longs from strays and would alarm on each. A send that fails is not recorded in `position_audit_seen:<ET date>`, so the next cycle retries it the same day; the function returns the incidents actually sent. The wheel's open shorts are Σ SELL − Σ BUY of `fills` per contract (every candidate on it), contracts expired before `today` left out. A `short_stock` message names the symbol (the pure rule's detail does not). **R-20d:** the EOD runs it with the connection open (`_run_position_audit_step(ib)`, its own `Bot`, skipped with a warning when Telegram is not configured); the intraday loop calls it after `reconcile_external_closes`, in its own try. The replay test (`test_the_replay_alarms_before_expiry`) seeds the Oct 23 HIMS candidates and fills (the rows are in `docs/runs/run-1/evidence/data/`) and a fake `ib.positions()`, with `today=2026-10-23`: both incidents are sent, one containing `+10 HIMS 2026-10-30 28P`, a week before the Oct 30 expiry. **Section D note:** pytest is +108 over the Section C exit, not +40: each task carries many more tests than the plan lists (each task above) and nine existing tests gained `open_gate()` (R-18a) |
| Section E entry | done | | E1: Section D exit holds (5 commits, top 41ea5a3): pytest 6,534 passed / 1 skipped, ruff clean, mypy clean (412 files), G1 111 passed, G2 empty, G3 3 passed, `py_compile scripts/run_*.py` ok. E2 anchors found; E3 prints nothing | 2026-11-19 | |
| Task 21: the manual stock source and the budget | done | (this commit) | full suite 6,547 passed / 1 skipped (420 s; Section D exit 6,534 + 13 new: `test_discretionary_gate` 13); ruff clean; mypy clean (413 files); `test_stock_orders`, `test_canaries`, `test_regime_fence`, `test_config_keys` green | 2026-11-19 | **R-21a:** `envelope.without_shares(inputs, symbol, qty)` already exists (E13, Tasks 31-32: it takes shares out of the wheel's stock lines and leaves value and LES lines alone), so `manual_s10_use` loops over it instead of adding a mapping form; a manual-origin count for a name the book holds no stock line for takes no S10 (those shares are not in the book), and a book the base measure cannot value is `None`. *Cost if wrong:* a ledger-manual share count the broker does not hold is read as zero risk, not as unmeasured. **R-21b:** a manual buy whose `manual_shares` is `None` (the origin book could not be read; `stock_orders.manual_origin_shares` returns `None` on any exception) reads `discretionary_unmeasured` and is refused, alone, beside whatever the envelope says; an unmeasured envelope is `envelope_unmeasured` alone (the budget is not computed). *Cost if wrong:* a ledger failure blocks `/buy` until it reads. **R-21c:** the budget is tested on the after-book `manual_s10_use(inputs + the buy's line, manual_shares + qty)`, the override is any non-blank `override_reason`; the 10-character floor is the callers' (Tasks 22-23). The `discretionary_budget` canary is added at the end of `CANARY_NAMES` and `tests/test_canaries.py::NAMES` gained it (the one existing-test change). **R-21d:** `discretionary.set_status` is atomic on `pending` (a repeated tap or an expired intent never acts twice); `status="pending"` records numbers or a reason without deciding; `record_result` fills the outcome after a claim (Task 22 may add a post-claim transition). ARCHITECTURE rows and the config row written here |
| Task 22: `/buy`, `/sell` and the drain | done | (this commit) | full suite run once on the finished code: 6,557 passed / 3 failed / 1 skipped, the three being `tests/test_reason_label_parity.py` (the new reason labels were in `formatters.py` only); fixed by adding the same labels to `routers/options.py` and the file re-run green (17 passed); the full gate is re-run at the Section E exit. ruff clean; mypy clean (414 files); fences, `test_command_schemas`, `test_write_path_invariants`, `test_openapi_current` green; `test_discretionary_flow` 13 passed | 2026-11-19 | **R-22a:** `discretionary_orders.prepare` does not call `stock_orders.gate_now`: it needs the book the gate read (for the envelope before and after), so `stock_orders` gained `gate_book(ib, intent, mid) -> (verdict, book)`, which `send_time_gate` and so the send-time re-gate now run through, unchanged in behaviour. *Cost if wrong:* none. **R-22b:** an over-budget intent is claimed only with a typed reason: `claim` raises `reason_required` and leaves the intent `pending` (a stale Send tap, or a web confirm with no reason, asks for the reason instead of burning the intent); the send-time gate still enforces `discretionary_over_budget`, so a price move into over-budget after a no-reason card refuses at send. `intent` statuses beyond the plan: a claimed (`sent`) intent the stock order path refuses moves on to `refused` (`set_status(..., expect=("sent",))`). **R-22c:** the web send (`discretionary_confirm`) runs the order as a background task (`start_send`), as the repair tap does, so the drain is not held for the 5-minute fill timeout; the command result is `status: sent` (claimed) and the outcome is read from the intent. **R-22d (design, flagged):** `discretionary_confirm` is added to `_LIVE_CONFIRM_KINDS` (it reaches an order; the plan is silent), so in live a web send needs the second confirmation like `approve`; `discretionary_order` does not (it sends nothing). *Cost if wrong:* one extra click in live; paper is unchanged. **R-22e:** the card uses `→` (the plan's spelling) and reads `-0.0` as `0.0`; the card's `disc:<id>:send` callback is routed in `handle_button` and the callback pattern gained `disc`. New command kinds documented in `docs/web/commands.md`; `docs/web/openapi.json` and `web/lib/api-types.ts` regenerated from the local app and file. Telegram `/buy` `/sell` `/buyreason` are in `/help`, README, SETUP and ARCHITECTURE; `discretionary_orders.py` joins the regime fence's deterministic list |
| Task 23: the web order form (da-vinci) | done | (this commit) | **Section E exit:** full suite 6,567 passed / 1 skipped (425 s; Section D exit 6,534 + 33: Task 21 +13, Task 22 +13, Task 23 +7); vitest 1,665 passed (158 files; baseline 1,650 + 15: `ManualOrder` 11, `manual` 3, titles 1); tsc clean; eslint clean; da-vinci lint (`scripts/lint.py`) clean; **G4 scratch build** green (`/trades/manual` 5.13 kB); ruff clean; mypy clean (416 files); G1 fences 111 passed; G2 grep prints nothing; G3 `-k live` passed; `py_compile scripts/run_*.py` ok; `test_openapi_current` green | 2026-11-19 | da-vinci invoked first (web/DESIGN.md `ratified`; the form extends Trades, so no workshop and no new token: Card, the stub's perforation and figure face, StatusWord, SegmentedControl, Button, the Field classes). **R-23a:** the route is `/trades/manual` (a static segment beside `[approvalId]`), reached from a quiet "Manual order" link in the Trades title row; the component lives in `web/features/trade/` as the plan names it and `web/lib/api.ts` is **not** modified (the two reads are `useQuery` hooks in `features/trade/manual.ts` over the existing `apiFetch`). *Cost if wrong:* none. **R-23b:** the budget read: `used_points` is `budget_used_before` of the newest buy intent that carries a stored measurement, labelled with its `measured_at`; a sale's intent carries none and is skipped; all null before the first check. The API also reads a pending intent past ten minutes as `expired` (the drain's sweep only runs when something touches the row), and returns the gate's reason codes parsed out of `result` as `reasons`. *Cost if wrong:* an old budget reading on the page until the next check (it says when it was measured). **R-23c (Step 4 shortfall):** the API tests were written with the router in one pass, not watched failing first. **R-23d (da-vinci finish, small-edit path):** lint and the pre-flight ran; the browser inspection at 1440 and 390 px and the fresh finish reviewer did NOT run (no browser tool, and this session may not spawn subagents), and `web/DESIGN.md` says so; `ManualOrder` is therefore unreviewed against the render and should get the reviewer pass before the operator relies on it. **R-23e:** vitest +15 not about +6 (every state of the form: over budget, refused, sale, live, expired, bad input). `docs/web/api.md`, ARCHITECTURE (router and web rows), `web/DESIGN.md` (Trades Surfaces, Decision Log) written here. **Section E notes:** pytest +33 over the Section D exit (not +22: each task carries more tests than the plan lists); the full suite was last run after Task 23's final edit |
| Section F entry | done | | F1: Section E exit holds (3 commits, top 63a3c21): pytest 6,567 passed / 1 skipped, ruff clean, mypy clean (416 files), vitest 1,665 passed, tsc and eslint clean, G1 111 passed, G2 empty, G3 3 passed. F2 anchors all found. **Orchestrator ruling O-F1:** one subagent covers Tasks 24-28, so it runs at the section's higher effort (high), not medium for 25-27. *Cost if wrong:* none (tokens). Open from E: R-22d (`discretionary_confirm` needs the live second confirmation: accepted, one extra click in live); Task 23's UI got lint and pre-flight only, no browser pass or finish reviewer | 2026-11-19 | |
| Task 24: the universe review report | done | (this commit) | focused: `test_universe_review` 8 passed, `test_web_fence` / `test_regime_fence` green; ruff clean; mypy clean (417 files); full suite at Task 25 | 2026-11-19 | **R-24a:** the IV/RV median is the median of the daily IV / HV30 ratios over the paired days (R-F1 says "median of daily IV over HV30"; a ratio of two medians would differ on a trending series); HV30 is computed from `price_history` closes in the module (30 trailing log returns, annualised, a fraction like `iv_history`). *Cost if wrong:* a flag threshold read against a slightly different statistic, human-read only. **R-24b:** a name whose beta is on `shock_inputs`'s fallback shows `n/a`, never the fallback figure; `corr_book` needs 20 shared days with the account's time-weighted daily returns (`usd_series` + `twr`). *Cost if wrong:* none (display). **R-24c:** `list_name` is the most specific list (`actively_wheeling`, `would_own`, `watchlist`, `indexes`, `leveraged_etfs`); extra flag `iv_rv_unmeasured` beside the plan's `unmeasured` (liquidity); `tech_linked_share` is the share inside the list, `outside_share` its complement. The markdown writer lives in the script (a reporting module writes no file). *Cost if wrong:* none |
| Task 25: reviewer prompt and record cleanups | done | (this commit) | full suite 6,580 passed / 1 failed / 1 skipped on the finished code (the one being `tests/test_claude.py::test_build_prompt_injects_scan_time_spot_prices`, which asserted the removed `STALE` banner: fixed, see R-25b; re-run green with the new tests, 64 passed); `test_strategist_cleanup` 6 passed (red first: 6 failed against the old source); ruff clean; mypy clean | 2026-11-19 | **R-25a:** the stored `model` is worked out at persist time from the review's `backend` stamp and the config (`ollama:<claude.ollama_model>`, else `claude.model_for("review")`, else `cli-default` when none is pinned), not stamped by the runner on the review object (the plan lists no runner edit in this task). A reused review is stamped with the config at its reuse. *Cost if wrong:* a stored model id can differ from the one that ran if the config changed between the review and its reuse; a record only. **R-25b:** the existing `test_build_prompt_injects_scan_time_spot_prices` pinned the `STALE` banner R-F2 deletes; it now asserts the block's `carries NO prices` pointer. The `=== SCAN-TIME SPOT PRICES` header lost its "NOT the stale figures above" clause for the same reason, and the INTENT of the `KEY RULES` list is kept (the AAPL/MSFT yield figure became a structural statement; a HACK/CRWD and IGV overlap rule was added). The decision rubric's separate line "Most gate-passing trades are sell" is untouched (the plan names only the "Default to" wording). *Cost if wrong:* none. **R-25c:** `scan.py` imports `PROMPT_VERSION` from `src.claude.prompts.strategist` (a module it already reaches through `runner`); `roll.py`'s version is set here and bumped again by Task 27. *Cost if wrong:* none |
| Task 26: news cleanups | done | (this commit) | focused: `test_news_cleanup` 19 passed (red first: 16 failed), `-k "dossier or picture or news or claude"` 1,143 passed, `test_news_fence` / `test_config_keys` green; ruff clean; mypy clean; full suite at Task 27 | 2026-11-19 | **R-26a:** the new key is top level (`NewsCfg.actuals_lookback_days`, `ge=1`, default 14), as the plan's `news.actuals_lookback_days` reads. *Cost if wrong:* none. **R-26b:** the term-structure checks read the ratio from the fact sheet's `VIX/VIX3M` fact (rounded to 2 places, so a ratio of 1.004 reads 1.00 and contradicts neither word); `validate_drafts` and `_alive_stories` gained a `term_ratio=None` keyword (None means no check), and `build_picture` passes it. *Cost if wrong:* a story titled with the wrong word survives a day only if the backdrop has no ratio. **R-26c:** a story line ends `(written <Mon DD>)` from `prose_at`; the profile line uses `profile_at` (else `prose_at`); both are in the dossier word budget, and `_shorten` allows for the suffix. A dossier with no prose time shows no suffix. *Cost if wrong:* three words fewer for the story in the compact note |
| Task 27: the roll prompt | done | (this commit) | `test_roll_prompt` 9 passed (red first: 8 failed); roll/monitor/runner/render tests (100 passed); full suite 6,609 passed / 1 skipped (429 s; baseline 6,567 + 42: Task 24 +8, Task 25 +6, Task 26 +19, Task 27 +9); ruff clean; mypy clean (417 files) | 2026-11-19 | **R-27a:** the plan names the two `build_roll_prompt` callers (`runner.py`, `ollama_runner.py`) but R-F4 says the caller of the review passes the values, so `monitor.intraday` gained `roll_review_context(pos, quote, fund)` and passes it at both `review_roll` call sites (`_review_send_persist` gained an optional `fund`). The prompt itself falls back to the quote's underlying price for `Spot` and to the snapshot's `unrealized_pnl` for `Unrealised`. *Cost if wrong:* a file the plan's list does not name was edited; a failed context read gives `n/a`, never a missing review. **R-27b:** the entry credit is `profit_take.net_entry_credit_per_share` (the opening SELL fills, net of their commission), not the chain credit the loss trigger reads; the basis is `adjusted_cost_basis_for(...) or the stock line's average cost`, from the latest portfolio snapshot (R-9a's rule). *Cost if wrong:* a rolled chain shows its last leg's credit, labelled `Entry credit`. **R-27c:** `roll.py`'s `PROMPT_VERSION` is `2026-11-19.2` (Task 25 set `.1`); the existing test stub for `review_roll` in `test_roll_review_proposal.py` gained `**context` for the new keywords. *Cost if wrong:* none |
| Task 28: score the spreads plans; forward scoring | done | (this commit) | `test_free_streams` 18 passed (red first: collection error before the module existed); `test_spreads_view`, `test_news_fence`, `test_web_fence`, `test_spreads_fence`, `test_regime_fence` green (83); `py_compile` ok on both scripts; ruff clean; mypy clean (418 files); **Section F exit:** full suite 6,627 passed / 1 skipped (428 s; baseline 6,567 + 60: Task 24 +8, Task 25 +6, Task 26 +19, Task 27 +9, Task 28 +18); G1 fences 111 passed; G2 grep prints nothing; G3 `-k live` 3 passed | 2026-11-19 | **R-28a:** the plan's "fades beat the >= 7% rule" is read against the rule's **population** (every stored symbol-day with a one-day drop of 7% or more, bought at that close), because on a drop day an `overreaction_likely` fade and the rule buy the same close and would otherwise be identical; the comparison is cluster-mean fade less the rule's mean on the same event days, and the `unclear` large movers (spec §10.8) are scored the same way for reference. The event day is the post's ET date from 09:30 (the bar must exist), else the previous session; these definitions are in the pre-registration note, committed before any score was computed. *Cost if wrong:* a different statistic in a human-read smoke test. **R-28b:** both scripts write the one named file `data/reports/free_streams_<date>.md` with both streams (each prints only its own), so running either refreshes it. *Cost if wrong:* none. **R-28c:** `spreads_view.day_plans()` (new, `mode=ro`, plain SQL) and `news.store.queries.posts_with_subject` (new, Session-parameterised) are the two new readers; a failed brief's null plan reads as no bias. Skip-condition scoring (fired / held) and the base rate (majority direction over the directional days) are mine within the note's wording. *Cost if wrong:* none (display) |
| Section G entry | done | | G-1: Section F exit holds (5 commits, top 946bca9): pytest 6,627 passed / 1 skipped, ruff clean, mypy clean (418 files), G1 111 passed, G2 empty, G3 3 passed. G-2 anchors all found (`clamp_multiple` at config.py:1826, v4 hash, `Drivers`, CLAUDE.md text). G-3: 59 passed. Open from F, for the operator: the decision rubric still says 'Most gate-passing trades are sell' (strategist.py:751); the plan names only the 'Default to' wording so it was left | 2026-11-19 | |
| Task 29: diagnose the GOOGL/META fair value (STOP AND ASK) | done (diagnosis committed first as 2739c91, which stopped at R-G1; the operator then ruled and the fix is this commit) | (this commit) | focused: `test_value_fair_value_sanity` 20 passed (red first: collection error on the missing helper and key; the sanity test then failed at 0.2988 on a five-year fixture, fixed by giving the fixtures the sixth year the 5-year growth needs), `test_value_note` +2, `test_value_config` +2; `-k "value or config or note or claude or fence or research"` 1,549 passed; G1 fences 111 passed; ruff clean; mypy clean (418 files); full suite at Task 32 | 2026-11-19 | **Operator ruling on R-G1 (asked via AskUserQuestion, answered 2026-11-19, source: the operator):** (1) **P1 at 50%**: for an operating name whose TTM FCF margin is under 50% of its own 5-year median margin, `normalised_fcf`'s base is the cyclical path's base (the 5-year median margin x TTM revenue), A/B/D and P/TBV unchanged, under a new rule key `value.rules.valuation.ttm_margin_min_share` (0.5) in `config/examples/value.yaml`; (2) **the sanity quarantine is added now** (Step 4 as written). **Root cause (Steps 1-2): not a units fault and not a data fault; a method fault.** *Inputs are right.* Re-running `select_ttm` on the stored companyfacts payload as of 2026-11-18 reproduces the stored scorecard: GOOGL diluted shares 12.368B (the Q3 10-Q; EDGAR market cap $3,460B against yfinance $3,472B), revenue TTM $471.1B ($38.09 a share), operating cash flow TTM $179.6B, capex (`PaymentsToAcquirePropertyPlantAndEquipment`) TTM $159.8B, so FCF TTM $19.7B ($1.60 a share), SBC TTM $30.4B. META 2.573B shares, revenue $241.6B ($93.90 a share), OCF $133.1B, capex $104.4B, FCF $28.65B ($11.13 a share), SBC $26.9B. MSFT (control) 7.446B shares, revenue $346.4B ($46.53), OCF $195.9B, capex $135.9B, FCF $59.96B ($8.05), SBC $12.6B. *The method is the fault.* Every method's base is `normalised_fcf` = TTM FCF less `sbc_share` x TTM SBC (`src/value/scorecard.py:66-84`), taken as the steady state; during the 2026 capex ramp that base is a trough (TTM capex over OCF: GOOGL 89% against 32% in FY2023, META 78%, MSFT 69%). Deep value deducts all SBC: GOOGL base -$0.86 a share, so A and B are `absent` and there is no deep fair value; the growth list deducts half: $0.367 a share, D = $10.86 (0.039x price $281.45). META deep: base $0.663, A $9.47, B $14.53, fair value $12.00 (0.020x of $611.79); META growth: base $5.90, D $200.57 (0.328x). MSFT, the sane control, is also outside the plan's [0.3, 3] band: deep $96.34 (0.192x), growth $143.40 (0.285x). So it is the AI-capex cohort, not a GOOGL/META oddity. Universe: 40 of 541 stored list fair values are below 0.3x price (17 of 123 in the trading universe), 12 are above 3x, 11 outside [0.1, 10]; the 15 lists whose TTM FCF margin is under half their own 5-year median have a median fair value / price of 0.49, the other 497 have 0.775. 21 `value_effective` rows have a margin of safety below -500%. *The menu's inputs are not poisoned:* `bounds_for` and Claude's old drivers read `margin x revenue_ps_ttm` from the 5-year FCF-margin range, never the TTM base (which is why Claude's uncapped values were $112.60 and $293.06); only Python's baseline (X, the price gate, the margin of safety) is. Task 30's `build_menu` returns None where Python has no fair value (GOOGL deep_value). **Classification (Step 3):** not a data or units fix inside `src/research/ingest/` or the scorecard's unit handling. Any repair changes `normalised_fcf`'s formula (`scorecard.py`, outside the `value_rules` hash, which covers `value.rules` only) and needs a new rule key, so R-G1 applies and the section stops here. **Post-P1 fair value / price from the fixtures** (the diagnosis' filed figures, six fiscal years and the TTM; they reproduce the live scorecard exactly with the key at 0): GOOGL growth 10.9 -> 200.4 (0.039x -> 0.712x), GOOGL deep none -> 96.7 (0.343x); META growth 200.6 -> 877.0 (0.328x -> 1.433x), META deep 12.0 -> 378.5 (0.020x -> 0.619x); MSFT control unchanged at deep 96.3 (0.192x), growth 143.4 (0.285x). **R-29d (the commit split; the implementer's choice, the operator left it open):** the new key changes `ruleset_hash`, so a v4 label would raise at load; the key and `ruleset_version: v5` (config default and example) land in this commit **unpinned** (no `FROZEN['v5']` yet), and the pin lands with Task 33 once Task 32 has removed `clamp_multiple` (a second hash change, so pinning now would mean re-pinning). v4 stays pinned at `be30d1eaa915`; every commit is gate-green. `test_value_config` now asserts v1-v4's pins, that v5 is the example version, and that the rules hash without `valuation.ttm_margin_min_share` equals `FROZEN['v4']` (v5 differs from v4 only by the key, until Task 32); the version literals in `test_value_dry_run`, `test_value_service` and `test_api_value_lookup` follow the example to v5 and its hash literal is replaced by the two-way digest check. *Cost if wrong:* between this commit and Task 33 the v5 label is unpinned (a rule edit would not raise); nothing runs this branch and the pin lands before any merge. **R-29e (the trigger's basis; the operator should know):** the trigger compares the TTM margin and the median margin on the same SBC basis as the base it would replace (deep value deducts all SBC, growth half), where the diagnosis compared a pre-SBC TTM margin with an SBC-basis median. On that basis **MSFT's ratios are 0.58 (deep) and 0.60 (growth), above 50%, so the reset does not fire and MSFT stays at 0.192x / 0.285x, outside the plan's [0.3, 3]**: `test_googl_and_meta_fair_values_are_sane` therefore covers GOOGL and META (all four list values inside the band) and MSFT is the control that shows the reset leaves a non-trough name alone. Across the stored universe at 50% the reset fires on 27 lists of 15 names (in the trading universe only GOOGL and META); at 60% it would fire on 32 and catch MSFT, at 70% on 38. *Cost if wrong:* MSFT keeps a baseline at 0.19-0.29x price; a threshold of 0.6 would reset it (a rule change, the operator's call). **R-29f:** `ttm_margin_min_share` is 0 to turn the reset off (so the `normalised_fcf` function's default is 0.0 and a caller that does not pass it sees the old behaviour); the config validator holds it in [0, 1]; a cyclical name already takes the median base; a bank, insurer or REIT is untouched; no positive median, no TTM FCF or revenue, or no 5-year history reads as no trough. **R-29g (the quarantine, ruled in as a fence placement):** `sanity_quarantined(fair_value, price)` is in `src/common/value_text.py`, not in `src/value/claude_valuation.py` as Step 4 names it, because `src/claude/value_context.py` and `src/common/value_view.py` may reach only `value_text` and `src.value` is off-limits to them (the value fence); the single implementation avoids two copies, and `src/value/` does not use it. `value_view.read_notes` now reads the file's `price`, sets the new `ListNote.withheld` when either Python's or the effective (Claude's) fair value is outside [0.1, 10] times the price (inclusive band; a fair value with no usable price is withheld, no fair value is not), and the renderer prints `fair value withheld (failed the sanity band)` in place of the fair value, the margin and the put ceiling (all three come from the number), keeping the verdict. *Cost if wrong:* a name with no stored price loses its numbers in the VALUE NOTE (display only; nothing reads the note but a prompt that can only lower a CSP). **R-29h:** the plan's red test `test_googl_and_meta_fair_values_are_sane` runs on the fixtures; the ARCHITECTURE rows for `scorecard.py`, `value_text.py`, `value_view.py` and `value_context.py` are written here (the config row and STATUS entry follow in Task 33). The operator's private `config/value.yaml` needs `ruleset_version: v5` and `ttm_margin_min_share: 0.5` before it runs this branch (an Operator to-do; the private copy was not touched). R-29c (a six-name research extract) stands; no `data/*.db` was opened for writing |
| Task 30: the scenario menu | done | (this commit) | focused: `test_value_menu` 10 passed (red first: collection error on the missing names), `test_value_claude_valuation` and `test_value_claude` green (the shared helper leaves `claude_fair_value`'s outputs unchanged); `tests/test_value_*.py` + `test_api_value*.py` 759 passed; ruff clean; mypy clean (418 files); full suite at Task 32 | 2026-11-19 | **R-30a:** `build_menu` and the quantile code are as R-G2/R-G3 state; the value arithmetic moved into `_drivers_value(card, bounds, kept, rules) -> (value, terminal_share, unreliable)`, which `claude_fair_value` now calls too (one implementation of the DCF / justified P/TBV for the old drivers path and the menu, until Task 32 retires the former). It adds one guard the old code lacked, `discount <= terminal` on the P/TBV leg (unreachable under the config's bounds), reported as `ROTE at or below growth`. *Cost if wrong:* none. **R-30b:** an item with a non-positive base (`the cash flow is not positive`) or a failed terminal check stays on the menu as a `MenuItem` with `value=None` and its reason in `dropped` (the plan says dropped and recorded; five items always, so the record shows the drivers it would have had). **R-30c (observation for the operator, not a change):** because R-G2 puts growth at the linear midpoint of its range, scenario C is not Python's own value: on the Steady Co fixture C is $28.5 against Python's $46.9, since growth runs from -10% to realised + 5 points and its midpoint (4.9%) sits below the realised 14.7%. Python's baseline stays X, so a chosen C can lower the effective fair value; E is 83.1. ARCHITECTURE's `claude_valuation.py` row written here |
| Task 31: the analyst returns a letter | done | (this commit) | focused: `test_value_ai` 12 passed (new: the letter cases, a number is never read, the menu prompt, Ollama reads X; a mutation that lets any string through the parser fails `test_a_letter_on_the_menu_is_kept_and_anything_else_is_x`), `test_value_claude` 23 passed (adapted to letters), `test_value_menu` 11; `tests/test_value_*.py` + `test_api_value*.py` + G1 fences 844 passed; ruff clean; mypy clean (418 files); full suite at Task 32 | 2026-11-19 | **R-31a (the commit bridge):** `ListCall` loses `drivers`, so `claude_verdicts.accept` cannot read them; to keep this commit green without doing Task 32's work, it takes the drivers of the menu item the letter names (`_scenario_drivers`; X, a dropped item or no menu has none) and still values them with `claude_fair_value` and its 1.5x cap, which Task 32 retires. Nothing is stored for the letter yet (the `letter`, `method` and `menu_json` columns are Task 32). *Cost if wrong:* none; interim. **R-31b (written code-first):** the types, the parser and the bridge had to compile together, so the code was written before its tests; the new parser test was then shown to detect the failure it guards (a mutation letting any string through fails it). **R-31c (`reasons`):** R-G6's reply shape has `reasons: [fact ids]`; `ListCall.reasons` parses up to six short ids (60 characters, one line, deduplicated), the prompt asks for them and the schema carries them; they are recorded in Task 32's `menu_json` and **never checked** (no id registry exists). `why` stays as the one-line prose it is today. *Cost if wrong:* an extra optional field. **R-31d (the strict letter):** only exactly an uppercase letter the list's menu offers counts (a scenario Python dropped is not offered, so E on a dropped E reads X; `"d"`, `" D"`, `12.5`, `True`, a list and a missing letter are X). A reply for a list with no menu reads X. **R-31e (Ollama):** `Analyst.read` forces every list's letter to X on an Ollama answer, on top of `value/` never reading an Ollama row as an opinion (both layers, as the plan's test names). **R-31f:** the interactive skill's `reference/output-schema.json` is regenerated from `OUTPUT_SCHEMA` (a test keeps them equal) and two lines of `.claude/skills/value/SKILL.md` stop naming drivers and the 1.5x cap. `PROMPT_VERSION` is `value-v2`. The between-filings rule (a re-read may lower, never raise, on the same accession) now compares the chosen scenarios' values; an X re-read on the same filing keeps the earlier opinion, as an unusable one did |
| Task 32: effective value from the letter; the extreme-letter breaker | done | (this commit) | red first (collection error on the missing `menu_fair_value`, then the new claude/config/report tests failing); full suite 6,670 passed / 1 skipped (428 s; Section G entry 6,627 + 43: Task 29 +24, Task 30 +10, Task 31 +2, Task 32 +7, net of the retired cap and clamp tests; the Task 31 row's `test_value_menu` 11 counts that file's `menu_view` test); ruff clean (910 files formatted); mypy clean (418 files) | 2026-11-19 | **R-32a (X, the ruling the plan leaves open; the operator should confirm):** X is read as the **whole** baseline, not Claude's verdict over Python's number: the stored opinion for an X row carries `fair_value=None`, and `effective()` (unchanged) returns Python's verdict and value for it (`decided_by=python`). So a deliberate X, an out-of-menu letter and an Ollama reply all behave alike, and Claude's READY with no scenario cannot move the value book. The alternative (Claude's verdict stands, bounded by gates on Python's own fair value) would let an LLM verdict decide without a Python-valued scenario. *Cost if wrong:* an X with READY does not lift a name the operator expected it to. **R-32b (the breaker's denominator):** the extreme share is A or E over **all** the trading universe's letters X included (`night_counts` `letters` / `extreme`), above `breaker.extreme_share_max` (0.35) with a sample floor of `breaker.min_values` (8) letters, the floor the retired cap leg used; exactly 35% does not trip (a 1e-9 tolerance guards the float). Old (v4) nights carry neither key, so they count as 0 toward this leg: the extreme leg's window starts with the first v5 night; the READY leg still reads old nights' READY counts, unchanged as the plan says. *Cost if wrong:* an X-heavy month dilutes the share; counting only A-E letters would trip sooner. **R-32c:** `claude_fair_value`, `clamp_drivers` and `rules.claude.clamp_multiple` are removed; `ClaudeValue` is now `(fair_value, python_fair_value, unreliable, drivers, letter)` (`uncapped`, `clamp_bound`, `clamps`, `terminal_share` gone); the `clamp_rate_pct` field of `ValueClaudeBreakerCfg` stays, read by nothing, so a private `value.yaml` copied from the v4 example still loads (every model forbids unknown keys) and the example drops it; `rules.claude.clamp_multiple` is the one the operator to-do 2 already says to delete. A config that still spells `clamp_multiple` is refused. **R-32d (rows):** `value_claude_verdicts` gains `method` (`TEXT DEFAULT 'drivers_v1'`, so every old row reads `drivers_v1`; a row built without a method is also `drivers_v1`, `accept` writes `menu_v1`), `letter` and `menu_json` (every item's letter, value, dropped reason and drivers, Python's baseline and Claude's `reasons`, recorded and never checked); the old `uncapped` / `clamp_bound` columns stay (NULL / false on new rows) because the API reads them. A `drivers_v1` row is **no opinion** (`opinions` skips it), so the first v5 night starts Claude's effect afresh, as spec §10.9 item 6 says (a new window); a new menu read supersedes it. *Cost if wrong:* the book's Claude opinions lapse until each name is read again (the book idles by default: `value.book.enabled` ships false and `apply_live` false). **R-32e:** the between-filings rule is kept on letters (a higher scenario on the same accession keeps the earlier letter, `clamps_json` says so; an X or dropped re-read keeps the earlier opinion). **R-32f (display lag, flagged not changed):** the API (`/value/...`, `cap_applied`, driver `chosen`/`used`) and the web still read Claude's value as clamped drivers and a cap: for a `menu_v1` row `clamps_json` is empty and `cap_applied` is false, so the page shows the scenario's drivers unclamped; its wording (and `value_report`'s JSON, which now also prints `method` and `letter`) is a Task 34 doc / follow-up item, outside Section G's files. `src/value/report.py::claude_section` now prints extreme letters instead of the clamp. ARCHITECTURE rows for `claude_valuation`, `claude_verdicts`, `effective`, `store` written here |
| Task 33: ruleset v5, CLAUDE.md, the value fence | done | (this commit) | **Section G exit:** full suite 6,671 passed / 1 skipped (431 s; Section G entry 6,627 + 44: Task 29 +24, Task 30 +10, Task 31 +2, Task 32 +7, Task 33 +1); ruff clean (910 files formatted); mypy clean (418 files); G1 fences 112 passed; G2 grep prints nothing; G3 `-k live` 3 passed; `py_compile scripts/value_report.py` ok | 2026-11-20 | **v5 is pinned** (`FROZEN['v5'] = '4a6f404ef2f8'`, with the plan's comment plus the base reset and the note that the menu code is outside the hash); `ruleset_id(cfg)` with the examples returns `('v5', '4a6f404ef2f8')`. The red steps: `test_v1_to_v5_are_pinned_and_the_example_is_v5` failed on `KeyError: 'v5'` before the pin; `test_the_analyst_returns_no_number` (an `ast` walk: `ListCall` has no float, int or `Drivers` field and its `letter` is a `MenuLetter`; no name `Drivers` in any `src/value_ai/` module) already passed because Task 31 built to it, and a mutation adding a float field to `ListCall` fails it. **R-33a (found by the full run):** freezing v5 made `tests/test_value_fair_value_sanity.py`'s reset-off configs, which change a rule, refuse to load (`value ruleset v5 is frozen ...`); the `_cfg` helper now gives them an unfrozen label (`v5-reset-<share>`), as a test of a changed rule should. **R-33b (CLAUDE.md):** the second written exception's sentence is rewritten as the plan words it, plus the operator's ruling that Python's baseline (what X means) now takes the median-margin base for a capex-ramp trough, the breaker clause (READYs run away from the baseline's, or extreme letters A or E pass a set share of the month's calls), `an Ollama-produced verdict, a malformed reply or a missing or out-of-menu letter means Python's baseline`, and the `value_claude_verdicts` sentence (letter, whole menu, chosen value; rows before v5 are `drivers_v1` and no opinion); the value fence's `src/value_ai/` paragraph now says the analyst returns a letter and a verdict enum, names the new fence test and says `src/value/` builds the menu. No other CLAUDE.md text changed. **R-33c (docs beyond the task's list):** SETUP §19 item 9 (the operator-facing Claude paragraph still described drivers, the 1.5x cap and the clamp-rate breaker) now states the letter, the no-cap value, the extreme-letter breaker and the private-copy edits (`ruleset_version: v5`, delete `rules.claude.clamp_multiple`, add `claude.breaker.extreme_share_max` and, optionally, `rules.valuation.ttm_margin_min_share`, whose code default is 0.5); the ARCHITECTURE `value.yaml` row and a STATUS section for Track V are written here, the rest of the doc sweep is Task 34. **Open for the operator (not decided here):** MSFT's ratios (0.58 and 0.60) leave it unreset at 50% (R-29e); X means the whole baseline (R-32a); the API and web still describe Claude's value as clamped drivers and a cap (R-32f); the menu's C scenario sits below Python's own value on the Steady Co fixture (R-30c). |
| Section H entry | done | | H1: Section G exit holds (5 code commits, top 8ef813d; Task 29 diagnosis in 2739c91): pytest 6,671 passed / 1 skipped, ruff clean, mypy clean (418 files), G1 112 passed, G2 empty, G3 3 passed. **Operator ruling O-G1 (R-G1, asked 2026-11-19):** P1 at 50% (a name whose TTM FCF margin is under 50% of its 5-year median margin takes the 5-year-median-margin base) and the sanity quarantine added now. Orchestrator reading of R-32a (accepted, for the operator to confirm): an X letter means Python's whole baseline, Claude's verdict not applying | 2026-11-19 | |
| Task 34: the doc sweep | done | (this commit) | docs only, no Python touched: full suite 6,671 passed / 1 skipped (428 s; equals the Section G exit); ruff clean; mypy clean (418 files); `test_openapi_current` green | 2026-11-20 | **R-34a:** most per-task entries (ARCHITECTURE folder guide, config rows, `docs/web/api.md` and `commands.md`, the README and SETUP Telegram tables) were already written by Tasks 1-33, and were verified against the code, not rewritten. This commit adds: CLAUDE.md (the `manual:` source paragraph, Plan A's modules on the regime-family list, the gate's switch refusal where the switches are described, `universe_review.py` and `free_streams.py` in the reporting tier; hard line 12 is not added, D10); the envelope spec's dated notes under §3.4.1 (E4: second glide, S20) and §3.4.4 (E15: stacking across books); STATUS.md's Run 2 index entry (built, deferred, ten known limitations and open items) and two Not-built rows; SETUP §20 (the second glide and S20, the P7 gate and its guarded switches) and §21 (what the EOD and gates show in Run 2, the after-merge checklist); ARCHITECTURE's plain-English paragraph, EOD paragraph, key invariants 13 and 15 and two operational-risk rows; `docs/web/commands.md`'s live-confirm kind list (it omitted `discretionary_confirm`, `value_approve`, `value_trim`) and `docs/web/architecture.md`'s second §4.2 exception (O-C1). *Cost if wrong:* none (docs only). **R-34b:** `UNIVERSE_RESEARCH.md` does not exist in this worktree (untracked/absent), so the HACK and IGV sections (Step 2) were skipped; Task 25 added their `_UNIVERSE_CONTEXT` rows. The calibration note in `config/examples/risk_limits.yaml` was left as is (Step 3) and is STATUS limitation 9. **R-34c:** the web API and page wording of Claude's value as clamped drivers and a cap (R-32f) is listed as a limitation, not changed (docs and display files outside Task 34's scope) |
| **Operator rulings after the review (2026-11-20)** | done | (this commit) | red first for each new behaviour (X + READY applied with Python's fair value, X + Ollama not, X with a failed validation not, the between-filings rule with X; the capex condition: flat ratio not reset, ramp reset, no history no reset, GOOGL and META still reset, MSFT unchanged), then green; `tests/test_value_*.py` + `test_api_value*.py` + `test_watchdog_value.py` 796 passed; **full suite 6,700 passed / 1 skipped** (434 s; baseline 6,677 + 23); ruff clean (910 files formatted); mypy clean (418 files); G1 fences 112 passed; G2 grep prints nothing; G3 `-k live` 3 passed. **Final v5 hash: `90b7327aaba2`** (was `4a6f404ef2f8` before `capex_ramp_min_ratio`; v1-v4 pins untouched, v4 `be30d1eaa915`) | 2026-11-20 | **O-G2:** (1) an X letter on a valid CLI verdict no longer means Python's whole baseline: Claude's verdict decides the effective verdict, bounded by Python's price and timing gates exactly as in the second written exception, and the fair value used is Python's own (the verdict, not a number, is Claude's); a missing or malformed reply, an Ollama reply or a verdict that fails validation still means Python's baseline. (2) P1 gains a capex condition: the base resets only when the margin collapse coincides with a capex ramp (orchestrator pins the default: TTM capex/OCF at least 1.5x the name's own 5-year median capex/OCF; no capex history means no reset). v5 is not yet deployed, so its hash is re-pinned. *Cost if wrong:* (1) a Claude verdict READY on a name Python's own value says is expensive can still be stopped only by Python's price and timing gates; (2) a name whose margin collapse is not capex stays at the old baseline **Done as ruled.** **Post-change fair value / price from the fixtures** (the Task 29 diagnosis figures; identical to the Task 29 table, because the capex condition holds for both names): GOOGL deep 96.7 (0.343x), growth 200.4 (0.712x); META deep 378.5 (0.619x), growth 877.0 (1.433x); MSFT control unchanged, deep 96.3 (0.192x), growth 143.4 (0.285x), with the reset off the same. TTM capex/OCF against the 5-year median: GOOGL 0.890 vs 0.344 (2.59x), META 0.785 vs 0.408 (1.92x), MSFT 0.694 vs 0.375 (1.85x: it would pass the capex condition, but its TTM margin is 0.58-0.60 of its median, so the margin leg never fires; MSFT does not change). **R-O2a (how X carries Python's value):** `claude_valuation.menu_fair_value` returns Python's own fair value for X (and for any letter that is not A-E), so `effective()` is unchanged and the verdict is bounded by Python's own ceiling and timing gate with no new code path; the stored `value_claude_verdicts.fair_value` for an X row is Python's value (equal to `python_fair_value`; the drivers are empty). *Cost if wrong:* the web shows Claude's value equal to Python's on an X row (display only). **R-O2b:** X where Python has no fair value (no menu) has no value to stand on, so it stays Python's whole baseline (Python's verdict is then NO or UNKNOWN in practice). *Cost if wrong:* none. **R-O2c:** a stored scenario letter whose scenario Python drops tonight (the filed inputs moved) still gives no opinion, i.e. Python's baseline, as before: only the parse-time drop-to-X (a letter outside the menu or a dropped scenario) takes the X path. *Cost if wrong:* a name whose scenario lapses loses Claude's verdict until it is read again. **R-O2d (between filings):** X's value is Python's baseline, so on the same accession an X after a lower scenario keeps the scenario (stored with this read's verdict and `raised between filings` in `clamps_json`), an X after a higher scenario replaces it, and an X after an equal X is accepted; a letter naming a dropped scenario still keeps the earlier opinion. *Cost if wrong:* an X re-read can be stored over a scenario it would have been kept under, or the reverse. **R-O2e (breaker):** an X READY that Python's gates pass is a Claude-decided READY (`decided_by=claude`), so it now counts in the READY leg as a scenario letter does; X stays in the extreme leg's denominator (R-32b unchanged). *Cost if wrong:* the READY leg trips sooner or later by the X READYs. **R-O2f (prompt):** the analyst's prompt now says X means Python's baseline value and the verdict still applies (`_MENU_HELP` and the menu line); `PROMPT_VERSION` stays `value-v2` (main has `value-v1`, so `value-v2` has not run anywhere). *Cost if wrong:* none. **R-O2g (the capex condition's details; the ruling left these to the implementer):** the ratio's history is the newest five filed years (`years[:5]`, the margin median's) with capex present and OCF positive; the TTM OCF must be positive and the TTM capex present; no usable year, or a zero median ratio (no capex to compare with), means no reset, as the ruling's fail-to-baseline says; `capex_ramp_min_ratio` is validated at 0 or above (0 means no ramp is needed but the history still is), the `normalised_fcf` function's default is 1.5 (its `ttm_margin_min_share` default stays 0, so a caller must still opt in to the reset). *Cost if wrong:* a zero-capex name with a margin collapse stays on its TTM base. **R-O2h (the re-pin):** v5 is not deployed, so its pin moved from `4a6f404ef2f8` to `90b7327aaba2`; `test_value_config` pins v1-v5, and the test that v5 = v4 + the base-reset keys - `clamp_multiple` now takes both valuation keys out. The operator's private `config/value.yaml` needs `rules.valuation.capex_ramp_min_ratio: 1.5` beside `ttm_margin_min_share` (its code default is 1.5, so the hash is the same without it; an operator to-do, the private copy was not touched). **R-O2i (not changed):** the Mastermind spec §10.9's line that X means Python's baseline, and R-32a/R-32f's wording in the Task 32 row above, are history and were left; the web and API still show Claude's value as clamped drivers (R-32f), now also an X row's value equal to Python's. |
| **Final merge and restart (2026-11-20 SGT)** | done | ff-only to `main` at 59e87c4 (branch `feat/run-2-foundations`, 41 commits) | Operator said merge and restart. Private configs updated first (backups in the session scratchpad): `risk_limits.yaml` (7 envelope keys), `settings.yaml` (`scoreboard:`, `research:`), `news.yaml` (`actuals_lookback_days`), `value.yaml` (`ruleset_version: v5`, `ttm_margin_min_share`, `capex_ramp_min_ratio`, `claude.breaker.extreme_share_max`; `clamp_multiple` and `clamp_rate_pct` removed); the real config loads and the v5 hash is `90b7327aaba2`, equal to `FROZEN`. `./ibkr restart` 2026-11-19T18:31:43Z: all health checks OK (the Gateway's startup 10141 errors cleared on attempt 3). Boundary state found: Run 2 already marked (2026-11-18T18:53:54Z, $588,867, by the operator at 09:04Z), slow window rewindowed to it, close-flat 0 to close. The glide record (written before Task 7) read one-phase, so `reset-glide --yes` re-anchored it; the next live measurement wrote `s10_target2 10.0, weeks2 26` from 2026-11-18 | 2026-11-20 | **Run 1 not marked:** `mark_boundary` refuses an earlier run after Run 2 exists (runs and instants must increase together), so reports label Run 1 only through the hard-coded line; marking it would need a hand SQL row. **Book not flat at the check:** one short PLTR 150P (exp 2026-11-27) opened in Run 2, after the boundary; NLV $588,801 against the boundary's $588,867 |
| Whole-branch review | done (Opus, high effort) | | 0 Critical, 1 Important, 9 Minor; mergeable once I1 is fixed. Review: `scratchpad/review/whole-branch-review.md` | 2026-11-20 | **Rulings (orchestrator confirmed each in the code, 2026-11-20):** I1 close-flat on an empty wheel view; M1 canary step gap; M2 purge after a failed rollup; M8 corrupt plan row; M9 `manual:` ledger wording (the ledger tags `system`; `share_origin.py` reads the ref); the strategist rubric's "Most gate-passing trades are sell"; M3-M7 and the fair-value band check go to STATUS known limitations. R-E3's text above is left as written: it says the ledger tags `manual`, which is wrong (the stock-order path writes an `OrderRow`, so the tag is `system`); CLAUDE.md, ARCHITECTURE.md and SETUP.md now say so. |
| Fix pass | done | (this commit) | red first for each item; gate in the commit message's report: full suite, ruff, mypy, G1-G3 | 2026-11-20 | **R-FP1 (I1):** close-flat takes a plain `previous_had_holdings` flag (the prior EOD's snapshot, read before today's is saved) and closes nothing when the view is empty and the flag is set; the second flat EOD closes. The CLI keeps no guard (explicit operator action). **R-FP2 (M1):** a raising canary step stores a one-result `step_error` day (`unmeasured`, so it reads fail). **R-FP3 (M2):** `rollup_daily` returns `None` on failure (`0` still means nothing to roll up); `_retention_step` skips `purge_old_risk_verdicts` then, and the portfolio-snapshot prune still runs. **R-FP4 (M8):** a corrupt plan row reads as `failed=True` (the scorer counts it missing). **R-FP5 (M9):** wording only, in four docs. **R-FP6:** the rubric sentence removed, `PROMPT_VERSION` 2026-11-20.1. **R-FP7:** STATUS known limitations 10-15 (M3-M7 and the missing fair-value band check). |

## Roadmap

Plan A builds Run 2's deterministic foundations and Track V. **Plan B (the Mastermind knowledge layer)** is written
after Plan A merges: the §8 fact layer (book truth, the 45-day calendar, the §8.5 track record, whose account summary
reads Task 13's scoreboard and Task 1's run boundary), the post-close brief and the 08:45 check (§9), record-only R0 on
every decision episode, the structured roll review (§10.4), the hedge roles C1-C4 (§10.6), Track D shadow (§10.8), HP
(§10.7) applied in paper only once Task 18's gate reads open, and R1 applied in paper (§10.1). Plan B waits on: Plan A
merged and running; the activation ledger (Task 17) showing E2's signals present (§15: "E2 complete" means its
signals, not its merge); Task 18's gate computed for at least 10 sessions; and P1's "done when" (the mandate state
posted for 10 sessions).

## Code facts (verified against `main` at ff77916 and DB copies of 2026-11-19)

- **F1.** There is no `envelope_glide` row yet; `envelope_switch:envelope_enforce` reads `on` (cli, 2026-11-19
  05:08:44Z) and `slow_breaker` reads `15`. The first live measurement after Task 2 writes the glide anchored at the
  run boundary's date.
- **F2.** `start_glide` (`src/storage/envelope_state.py:105-130`) writes `start_date = today`; `limits_on`
  (`:137-142`) is one linear phase; `room_for` (`:145-195`) builds `EnvelopeRoom` with no S20 field;
  `admits` (`src/engine/envelope.py:76-91`) tests S10, U_ew and (switch) T20.
- **F3.** The slow window high is `window_high_net_liq(sessions, since=slow_breaker.reset_at())`
  (`src/execution/circuit_breakers.py:362-372`); `slow_breaker.reset()` (`src/storage/slow_breaker.py`) writes only
  when tripped. `evaluate_slow_breaker` runs from `src/execution/approval.py:498` and `src/orchestrator/scan.py:1480`.
- **F4.** `attach_fill_to_campaign` (`src/storage/campaigns.py:89-148`) attaches a SELL fill to any open campaign on
  the symbol; `_auto_close` (`:67-86`) never closes an assigned campaign; `mark_campaign_assigned` (`:197-237`) is
  called only from the EOD's position-diff assignment detector (`src/orchestrator/eod_report.py:728`). The GOOGL
  assignments of 2026-10-26 (`broker_executions` 209-212, codes `A;O` / `A;C`) fell inside the Oct 24-26 Gateway
  outage (Run 1 record §9).
- **F5.** `purge_old_risk_verdicts(days=14)` (`src/storage/risk_verdicts.py:43`) and `prune_portfolio_snapshots`
  (`src/storage/portfolio_snapshots.py:138`) run from `src/orchestrator/eod_report.py:779-783`. `envelope_snapshots`
  is never pruned. `risk_verdicts` holds ~10k rows a day, 99% `stage='generator'` (151,555 rows, ~3 MB/day of JSON).
- **F6.** The stacking rule: `stacking_action` / `stacking_for` (`src/engine/regime_limits.py:487-532`), applied in the
  gate at `src/engine/risk_engine.py:522-545` and in the generator at `src/strategies/cash_secured_put.py:325-340`;
  `SizingContext` is `src/common/schemas.py:721-770`, built by `src/regime/context.py:488` for scan and send.
- **F7.** Large slots: `seed_budgets(..., extra_exposure=vx.by_name)` at `src/engine/risk_engine.py:330-337` and
  `src/strategies/cash_secured_put.py:188-194`. Manual shares are already in `positions`; LES shares are not
  (`get_positions()` drops them) and are not in `extra_exposure`.
- **F8.** `validate_stock_order` (`src/engine/risk_engine.py:1015-1090`) knows sources `repair` and `les`;
  `StockOrderIntent.source` is `Literal["repair", "les"]` (`src/common/schemas.py:883-903`);
  `STOCK_REF_PREFIXES = ("repair:", "les:")` (`src/execution/stock_orders.py:50`). The ledger tags an execution with no
  known prefix and no matching `OrderRow` as `manual`; one matching an `OrderRow.ib_order_id` as `system`
  (`src/ledger/ingest.py:327-350`).
- **F9.** `_UNIVERSE_CONTEXT` is `src/claude/prompts/strategist.py:24-110` (Jun-2026 prices and IV prose; no HACK/IGV
  rows); "Default to \"sell\"" is at `:705-715`; `_persist_memory` is called at `src/orchestrator/scan.py:2063`; the
  actuals look-back is `src/news/collectors.py:265` (`timedelta(days=2)`); a new story title is accepted at
  `src/news/picture.py:333`; the roll prompt's `Entry delta` is `src/claude/prompts/roll.py:46`; `ClaudeReviewRow`
  (`src/storage/models.py:95-103`) stores no model or prompt version.
- **F10.** `price_history` stores unadjusted closes (`auto_adjust=False`, `src/data/yfinance_backend.py:184`) for SPY,
  QQQ, SMH, ^VIX, ^VXN; JEPI/JEPQ/XYLD/QYLD have none. `broker_cash_events` has 7 `interest` rows and no deposit or
  withdrawal. The journal has 41 rows; rows dated before 2026-10-09 carry NLV in SGD.
- **F11.** The value driver path: `Drivers` (`src/common/value_ai_types.py`), `bounds_for` / `clamp_drivers` /
  `two_stage_dcf` / `claude_fair_value` with the `clamp_multiple` cap (`src/value/claude_valuation.py`), the breaker
  (`src/value/claude_verdicts.py:266-381`), `FROZEN` rulesets v1-v4 (`src/value/ruleset.py`), `ruleset_version: "v4"`
  (`src/common/config.py:2078`).
- **F12.** The intraday loop (`src/notify/approval_service.py:1978-2100`) runs reconciliation at step 1b, before the
  halt check; the EOD `run()` (`src/orchestrator/eod_report.py:608-790`) runs every session, halted or not.

## Rulings made up front

Every open engineering choice is settled here, with what it costs if it is wrong. Sonnet never decides design: a
question not answered here is a stop-and-ask.

**Section A**

- **R-A1, the `run_boundary` schema (§16.0 "the plan writer must settle").** Table `run_boundaries`: `run` (unique int),
  `boundary_at` (naive UTC), `boundary_date` (the ET session date), `nlv_usd`, `note`, `created_at`. Runs and instants
  strictly increase together; a boundary is never rewritten (`mark_boundary` raises). Run 1's start may be marked too
  (`run 1`, 2026-06-22 20:00Z, $787,576) so reports can label Run 1; Run 2 is 2026-11-18 18:53:54Z, $588,867 (Run 1
  record front matter). *Cost if wrong:* a mistyped mark needs a hand SQL delete; the CLI prints the row and needs
  `--yes`, so that is one deliberate step.
- **R-A2, the glide anchor and its reset.** `start_glide` dates the record from the current run boundary's ET date when
  one exists on or before today (R7: "measured from the run boundary"); the start level is unchanged
  (`max(round_up(S10_gross), target)`), so on a flat book L(t) = 15% from day one. `scripts.envelope reset-glide`
  deletes the record; it needs `--yes`, and refuses when the latest `live` snapshot's S10_gross is above
  `s10_target_pct` unless `--allow-above-target` is also given (a reset with a full book would re-anchor L(t) above the
  target, the P9 failure). *Cost if wrong:* a deliberate above-target re-anchor needs one extra flag.
- **R-A3, the slow re-window.** `slow_breaker.rewindow(at)` writes `reset_at` without a trip (refused while tripped:
  that is `reset`'s job). P5's escalation reads the same window (Task 19). `run_boundary mark` does **not** reset the
  glide or the window itself: the SETUP procedure runs the three commands in order, so each re-anchor is one auditable
  command, and `run_boundary show` prints all three states. *Cost if wrong:* a skipped step is visible in `show`.
- **R-A4, close-flat.** `close_flat_campaigns(positions)` closes every open campaign whose symbol has no open short
  option and no shares in the wheel view (`get_positions()`, which holds manual shares too), with payload
  `closed_by = "close_flat:<ET date>"`. CLI `python -m scripts.campaigns close-flat [--dry-run]`; the EOD runs it after
  the assignment reconcile. *Cost if wrong:* none to the book (nothing is open on the name); a later put starts a new
  campaign, which is the point.
- **R-A5, the assignment backstop.** Whatever Task 4's diagnosis finds, the ledger becomes a second, idempotent source:
  at EOD every `broker_executions` row with `sec_type='OPT'`, `codes` containing `A`, `quantity > 0` (the short leg
  closed by assignment) and not superseded marks the open campaign of its underlying assigned (`right` from the row),
  once per execution `dedupe_key` (kept in the campaign payload `assignment_keys`). Two puts assigned the same day add
  their shares. *Cost if wrong:* a double mark is prevented by the key; a missed one is what this exists to catch.
- **R-A6, run-scoped retention.** `portfolio_snapshots` and `envelope_snapshots`: no row at or after
  `run_boundary.retention_floor()` (the previous run's start) is deleted; before any boundary exists the day-based rules
  stand (`envelope_snapshots` keeps everything, as today). `risk_verdicts`: `stage='generator'` rows keep 14 days (they
  are 99% of the table, ~3 MB/day); every other stage keeps from the floor; before pruning, the EOD writes a permanent
  `risk_verdict_daily` rollup (`day`, `stage`, `reason`, `n`) for every day not yet rolled up. *Cost if wrong:*
  per-candidate generator detail older than 14 days is lost; every count survives (N4's "never fired" is answerable).

**Section B**

- **R-B1, the second glide (R7).** Keys `envelope.s10_target2_pct: 10.0`, `envelope.glide2_end_week: 26`; L(t) steps
  linearly each week from `s10_target_pct` at week 13 to 10% at week 26, then stays. U_ew keeps one phase. The glide
  record carries `s10_target2` and `weeks2`; a record without them (written before this plan) reads one-phase.
  *Cost if wrong:* none known; the levels are the operator's ruling.
- **R-B2, the S20 limit (R7, D12).** `envelope.s20_limit_pct: 25.0`, a **fixed** level (not glided), on S20_gross
  (`ShockResult.s20`, the no-long-option convention), under the same `envelope_enforce` switch as S10. `admits` adds
  reason `s20_budget` when S20 after the trade is above the limit **and** the trade raises S20 (the `_above` rule).
  It reaches every admission S10 reaches: the generator's `max_contracts_under`, the gate, the send-time re-gate, value
  buys (`envelope_s20_budget`), stock buys. The snapshot stores `s20_limit`. *Cost if wrong:* S20 binds before S10 on a
  convex book, by design.
- **R-B3, R11's underwater rule.** `underwater_stacking` as prototyped (Task 9). "Held" is the name's shares in every
  book (wheel view, which includes manual shares; value; LES) at spot plus its open short-put strikes x 100 x
  contracts. Basis: the wheel-adjusted basis (`adjusted_cost_basis_for`) for wheel-view shares and the ledger average
  cost for value and LES shares, share-weighted. ATR(14) from the last 30 `price_history` bars through
  `src.analytics.technicals.atr14_series`. Shares held but no spot, basis or ATR: **block** (fail closed). Same
  `stacking_rule` switch (on); reasons `stacking_underwater_block` / `stacking_underwater_halve`; halving uses the
  existing halve arithmetic (`base // 2`, so a 1-lot base blocks). *Cost if wrong:* a held name with no price history
  gets no new put until bars exist.
- **R-B4, large slots across books.** Both `seed_budgets` call sites pass `extra_exposure` = the value book's
  `by_name` (when active, as today) **plus** `les_exposure().by_name` (LES shares; `leverage_of` already weights
  them). Manual shares are already in `positions`. An unreadable LES book adds nothing here (the envelope already fails
  closed on it). *Cost if wrong:* an LES holding takes a large slot, which R11 asks for.

**Section C**

- **R-C1, share origin (N2, §6A P4 a).** Per symbol, stock executions in time order build FIFO lots, each with an
  origin: an `A`-coded buy whose same-instant option leg (`A;C`, a put) matches a contract the wheel sold (a `fills`
  row with that underlying, right, strike, expiry) is **wheel**; `orderRef` `value:` / `les:` / `hedge:` is that book;
  `manual:` or no ref is **manual**; `repair:` sells reduce wheel lots first, then manual. A sell with no ref (TWS)
  reduces non-value/LES/hedge lots FIFO. A call assignment (`A`-coded sell with a short call leg) reduces wheel lots
  first. An `Ex`-coded long-put exercise is a sell with no ref. Option executions: `book` from the ledger, except a
  `manual`-tagged option row whose contract matches a wheel `fills` row on the same trade date is **wheel** (the CSV/Flex
  rows of N2). MARA's Jun 24 put is a system fill, so its shares are wheel by this rule (the Run 1 record kept them
  manual for comparability; noted, not changed). *Cost if wrong:* a misattributed lot moves P&L between the wheel and
  manual columns; the fixture tests pin the Run 1 cases.
- **R-C2, the benchmark data (§17's "put-write diagnostic's data source").** The research worker gains a nightly job
  `benchmark_refresh` writing adjusted closes (yfinance `auto_adjust=True` through `src/data/`) for SPY, QQQ, JEPI, JEPQ,
  XYLD and QYLD into a new research-DB table `benchmark_closes`; the scoreboard reads it through a new neutral
  `src/common/benchmark_view.py` (`mode=ro`, plain SQL). Not a universe edit. VIX and VXN come from `price_history`
  (`^VIX`, `^VXN`). The put-write diagnostic is Black-Scholes at VIX (SPY) and VXN (QQQ), labelled `[M]`.
  *Cost if wrong:* one extra nightly fetch; a provider outage shows the benchmarks as unmeasured, never as zero.
- **R-C3, the USD series.** One value per ET session: the last `portfolio_snapshots` row of the day where one exists,
  else the journal's EOD NLV. Journal rows dated before 2026-10-09 are SGD and are converted at the `fx_rates` SGD row
  on or before the date (none: the row is dropped and listed in `gaps`). Flows are `broker_cash_events` of type
  `deposit` or `withdrawal`; returns are time-weighted (`(V_t − F_t)/V_{t−1} − 1`); interest is return, not flow.
  *Cost if wrong:* the SGD-era Run 1 line differs by the ±$3k the record already states.
- **R-C4, the mandate state (R6).** Per session of the current run: the beta leg uses the 60-session OLS beta of daily
  account returns on the benchmark's once 60 sessions exist, else the 20-session beta once 20 exist, else it is not
  measured; it breaches above 1.0. The drawdown leg compares each series' drawdown from its own run high:
  breach when `dd_account > 1.1 × dd_benchmark + 1.0` points (the absolute point is measurement noise on a near-flat
  book; key `scoreboard.dd_abs_tolerance_pts: 1.0`). State `breach` (naming the leg) when any measured leg breaches,
  `in` when the drawdown leg is measured and nothing breaches, `unmeasured` only when the NLV or benchmark series is
  missing that session. Market legs for the excess-return split: the benchmark's trailing 20-session return ≥ +3% is
  `up`, ≤ −3% `down`, else `calm`. *Cost if wrong:* the alarm fires a point late; it gates nothing (an alert and a
  P7 input only).
- **R-C5, the put-write diagnostic.** 50/50 capital, cash-secured; sell the 35-calendar-day 0.25-delta put on SPY (IV
  = VIX/100) and QQQ (IV = VXN/100) when the previous one closes; close at the wheel's profit-take fraction
  (`config/settings.yaml` value the wheel uses) else hold to expiry, settled at intrinsic; marked daily by
  Black-Scholes at that day's index; no rolls. *Cost if wrong:* it omits the roll policy, and says so on its label.
- **R-C6, attribution everywhere (§6A P4 a).** The scoreboard reports P&L by book: wheel, manual, spreads, les, hedge,
  value; every figure labelled "system" excludes `manual`; the mandate covers the whole account. Run 1 appears only as
  the one labelled line of §8.5 item 3, never mixed into Run 2 figures.

**Section D**

- **R-D1, the canary set (§16.0 "the plan writer must settle").** Daily at EOD, in-process, from today's book, each
  canary calls one **pure validator** with today's real config, switches and caps, and must get its reason:
  S10 (`envelope.admits` → `shock_budget`), U_ew (→ `gross_budget`), S20 (→ `s20_budget`) on a synthetic short-put line
  sized to breach; per name (`risk_engine._cumulative_reasons` → `concentration_limit` or `large_position_slot_full`);
  the group cap (`regime_limits.tech_cap_reason` → `tech_linked_cap`); stacking (`stacking_action` with a synthetic ITM
  short → `block`, and `underwater_stacking` → `block`); the leveraged sleeve (`regime_limits.per_trade_cap` on
  the first leveraged ETF in `sizing.leverage` must be 0 while `sleeve_path` gives no path: the 465ff29 bar); the discretionary budget (`discretionary_budget_reason`, Task 21).
  No order, no approval row, no quote request: the envelope inputs are built on stored IV. **Not**
  `validate_candidates`: its pass 1 would reject a synthetic card for an unrelated reason first. *Cost if wrong:* a
  canary checks the validator and today's config, not the wiring between them; the gate tests already pin the wiring.
- **R-D2, canary outcomes.** `pass` (rejected with the expected reason), `fail` (passed, or rejected for anything
  else), `off` (its switch is off: `tech_cap`, `stacking_rule`; never a failure), `unmeasured` (the envelope could not
  be valued): **unmeasured counts as fail** for P7 (fail closed). A session's result is `fail` if any canary is `fail`
  or `unmeasured`. *Cost if wrong:* a data gap shuts the gate for 10 sessions, visible in the ledger.
- **R-D3, the activation ledger (P3 c, e).** A committed reference file `config/activation_ledger.yaml` lists items
  (`id`, `title`, `target_date`, `detector`, `process`); detectors are a fixed set of deterministic queries (Task 17).
  Each long-running entrypoint records `process_start:<name>` (`pid`, `started_at`, `head`) at start; a process is
  **stale** when `git diff --quiet <head> HEAD -- src config/examples` reports a difference; a stale process marks its
  items `blocked_stale`. *Cost if wrong:* git must be on the path of the EOD process; without it every item reads
  `unknown`, never `present`.
- **R-D4, the gate's store and reach (R9, D22, D29).** One `stabilisation_days` row per session (open, reasons, inputs).
  `gate_open()` is False when the newest row is older than 4 calendar days, missing or unreadable. `set_switch` refuses
  a risk-adding value while the gate is shut: `leveraged_entry=on`, `leveraged_sleeve=on`, `spreads_paper=on`,
  `index_1x=on` (the hedge switches and every limit switch are exempt: risk-reducing). `apply_reports` obeys the same
  refusal. Plan B's HP application reads `gate_open()`; no HP code exists in Plan A. *Cost if wrong:* the operator
  cannot turn those switches on early: that is hard line 12.
- **R-D5, escalation (R8, P5 b).** Key `envelope.escalation_pct: 15.0`. Drawdown = (window high − (NLV − net flows
  since the high's day)) / window high on the slow window (Task 2's `reset_at` start), evaluated in the order poll, the
  scan and the EOD. Not latched: active while the drawdown ≥ 15%. While active: the Rules Engine refuses an opening CSP
  with `escalation_csp_stop` unless the measured room shows S10_gross ≤ L(t) (an unmeasured room stops it); every
  pending repair proposal is posted as a must-answer card each session; "Hold" needs `/hold <id> <reason>`, logged in
  `repair_proposals`. Paper only: in live every path reads off (P5 c is the live precondition, out of scope). *Cost if
  wrong:* CSPs stop for as long as the book sits above L(t) in a 15% drawdown, which is the ruling.
- **R-D6, the alarm (P8).** `audit` as prototyped (Task 20), run after step 1b of the intraday loop and at EOD; each
  incident is sent once per ET day per `(kind, contract)` (a `system_settings` key `position_audit_seen:<ET date>`), to
  the main chat; it changes nothing. *Cost if wrong:* a spurious alarm is one message a day.

**Section E**

- **R-E1, the budget (R10, D25).** Key `envelope.discretionary_budget_points: 5.0`. Manual S10 use =
  S10_gross(book) − S10_gross(book without the manual-origin shares), the shares from `share_origin`. A `/buy` must still
  pass `admits` (S10, U_ew, S20, T20) on live IV, hard; the budget is the soft limit inside it: within budget one tap
  sends; over budget needs a second tap with a typed reason (`discretionary_over_budget` otherwise). A `/sell` never
  meets the budget and may take at most the wheel view's shares less 100 per open short call
  (`stock_sell_uncovers_call`), never a value or LES share. Card text states: "At the 10% second target the budget
  stays 5 points, so the system's own room shrinks to 5." *Cost if wrong:* a buy over L(t) must go through TWS, which
  stays ungated and is reported by E13's manual-buy notice.
- **R-E2, the typed reason.** Telegram: the over-budget card says "reply `/buyreason <id> <reason>`"; the web form has a
  reason field (≥ 10 characters). Logged in `discretionary_intents.reason` and the order snapshot.
- **R-E3, intents.** One `discretionary_intents` row per request (`pending` → `sent` / `refused` / `expired` /
  `cancelled`), expiring after 10 minutes; the web posts kind `discretionary_order` then `discretionary_confirm`, both
  drained by `approval_service`; the API still writes only `app_commands`. `orderRef = "manual:<intent id>"`; the
  ledger tags `manual` (no new exclusion); the shares stay in W.

**Section F**

- **R-F1, the universe report (R12, D28).** Per name: 1-year median of daily IV (`iv_history`, unflagged) over
  HV30 from `price_history`; beta to SPY and QQQ (`shock_inputs.betas`); correlation of daily returns to the book's
  (the scoreboard series); liquidity = share of the name's `candidates` quotes in the last 60 days with
  (ask − bid)/mid ≤ 10%, a pass at ≥ 70% over ≥ 20 quotes (fewer: `unmeasured`); the wheel's realised record
  (`src/reporting/pnl.py` legs). Flags `iv_rv_below_1_05`, `liquidity_fail`, and the whole-list check "≥ 1/3 of
  `actively_wheeling` outside `regime.tech_linked`". Read-only, human-read; the `universe.yaml` edit is the operator's.
- **R-F2, the reviewer prompt.** `_UNIVERSE_CONTEXT` keeps tiers and structural rules only (no price, no IV rank, no
  "researched Jun-2026" banner), and gains HACK and IGV rows. The rubric loses "Default to \"sell\"": "Judge each
  candidate on the FACTS and NEWS: sell, wait or skip, citing a specific FACT (F#) or NEWS item (N#) for any wait or
  skip, and for a sell when the facts are mixed." `_persist_memory` is no longer called (the table stays, read by
  nothing new). `claude_reviews` gains `model` and `prompt_version`; `PROMPT_VERSION` constants live in
  `strategist.py` and `roll.py` and are bumped by hand with any prompt edit (a test pins their format).
- **R-F3, news.** The actuals look-back becomes `news.actuals_lookback_days: 14`. A new picture story whose title says
  "inverted" or "backwardation" while VIX/VIX3M < 1, or "contango" while it is > 1, is dropped; an alive story whose
  stored title contradicts today's ratio is ended by Python. Dossier prose lines are rendered with "(written
  <Mon DD>)".
- **R-F4, the roll prompt.** Adds `Spot`, `Entry credit`, `Unrealised`, `Basis` (the wheel-adjusted basis for a call)
  and `Next earnings`; `Entry delta` becomes `Delta now` (it is the position's current delta).
- **R-F5, the free streams (§10.8, §11.9, H16).** Read-only scripts: `scripts/score_spreads_plans.py` scores the stored
  day plans' bias against SPY open-to-close and every skip condition that parses as "below/above <level>"; the rest are
  counted `unscorable`. `scripts/score_news_verdicts.py` scores every `overreaction_likely` / `further_*_likely` post at
  +1/+3/+5 sessions against the "buy any ≥ 7% one-day drop" rule, clustered by event day. A pre-registration note
  (`docs/runs/run-2/preregistration-free-streams.md`) fixes both before the first forward row.

**Section G**

- **R-G1, the stop.** Task 29 diagnoses the GOOGL/META fair value first. **If the fix changes a value rule (any key
  under `value.rules`, or code the `value_rules` hash cannot see that changes a fair value), stop and ask.**
- **R-G2, the quantiles (§16.0 "the plan writer must settle").** Linear inside each `Range` from `bounds_for`:
  `q(r, p) = r.lo + p × (r.hi − r.lo)`. Growth, margin and ROTE take the item's percentile; discount takes `1 − p`;
  terminal growth takes `lo` for A and B, the midpoint for C, `hi` for D and E. A 0.10, B 0.30, C 0.50, D 0.70, E 0.90.
- **R-G3, items.** Each item's value is Python's: `two_stage_dcf` (dcf method) or the justified P/TBV formula (ptbv),
  exactly as `claude_fair_value` computes today. An item failing the 75% terminal check, or with a non-positive base, is
  dropped and recorded; X ("no view") is always present and means Python's baseline.
- **R-G4, the cap and the rules version.** `rules.claude.clamp_multiple` is removed; `ruleset_version` becomes `v5`,
  frozen in `FROZEN` when Task 33 lands; v4 rows stay labelled `drivers_v1` in a new `value_claude_verdicts.method`
  column (`menu_v1` from v5).
- **R-G5, the extreme-letter breaker.** Key `value.claude.breaker.extreme_share_max: 0.35` over
  `breaker.sessions` nights: the share of A or E letters among the trading universe's letters above it trips the
  breaker; the READY-runaway leg is kept unchanged; the cap-binding leg is removed.
- **R-G6, the prompt.** Claude sees the menu (letters, each item's drivers and Python's value per share) and returns
  `{list: {"letter": "A".."E"|"X", "verdict": READY|WATCH|WAIT|NO, "reasons": [fact ids], "kill_triggers": [...]}}`.
  A missing or malformed letter is X.

## Global Constraints

- The core invariant, every fence and the two written exceptions in root `CLAUDE.md` stay. No LLM output selects,
  sizes, prices or gates anything built here, except Track V's menu letter inside the second written exception (Task
  33 rewrites its text). Fence tests are only ever **extended** (a new allowance named in its task), never weakened.
- New deterministic modules import no enrichment and join `tests/test_regime_fence.py`'s deterministic list:
  `src/storage/run_boundary.py`, `src/engine/stabilisation.py`, `src/engine/canaries.py`, `src/storage/stabilisation.py`,
  `src/storage/activation.py`, `src/storage/escalation.py`, `src/execution/position_audit.py`,
  `src/storage/share_origin.py`, `src/storage/discretionary.py`.
- `src/reporting/scoreboard.py`, `universe_review.py` and `free_streams.py` follow the reporting tier's rules: no
  writes, no `src.claude` import, never imported by `engine/`, `execution/` or `strategies/` (`tests/test_web_fence.py`).
  That fence greps the **source text** for `src.claude` and for `session.add`/`commit`: never write those strings in a
  reporting module, not even in a docstring.
- Paper only: every new path reads off in live (`Config.is_live`): escalation, the canaries' alerts, the gate's switch
  refusal still applies in live (it only refuses), the discretionary path follows `validate_stock_order` (manual orders
  are allowed in live only through the same gates; they are tap-only by construction).
- `req_fresh_mkt_data` only; `LimitOrder` at mid only; `qualifyContractsAsync` before every order.
- Never import or run `scripts/run_*` (they start services that fight the live daemons): check them with
  `python -m py_compile`. Never touch private `config/*.yaml`, `data/value_filing_reads.json` or account data; DB
  inspection only on copies in the session scratchpad.
- Gates (from the worktree root): Python tasks `ruff format <touched files> && python -m pytest -q && ruff check . &&
  mypy src`; web tasks `cd web && npx vitest run && npx tsc --noEmit && npm run lint`. `tests/test_scan_timeout.py` is a
  known flake: alone-and-green means "scan timeout flake" in the log. After an API change regenerate
  `docs/web/openapi.json` and `web/lib/api-types.ts` (the command in `docs/web/api.md`); `tests/test_openapi_current.py`
  stays green.

**Shared checks (every section exit):**

- **G1, fences:** `python -m pytest -q tests/test_web_fence.py tests/test_eval_skills.py tests/test_regime_fence.py tests/test_news_fence.py tests/test_spreads_fence.py tests/test_value_fence.py tests/test_hedge_fence.py tests/test_wheel_spreads_isolation.py` all pass.
- **G2, no direct market data:** `grep -rn "\.reqMktData(" src | grep -v "src/ibkr/market_data.py"` prints nothing.
- **G3, live-off:** `python -m pytest -q tests/test_envelope_switches.py -k live` passes.
- **G4, scratch web build (Tasks 15, 23 only):** `S="$SCRATCH/g4/web" && mkdir -p "$S" && rsync -a --exclude node_modules --exclude .next web/ "$S/" && ln -s "$PWD/web/node_modules" "$S/node_modules" && (cd "$S" && npm run build); rm "$S/node_modules"; rm -rf "$SCRATCH/g4"` with `SCRATCH` the session scratchpad (literal path).

## Review Focus

1. **A re-anchor can never raise L(t) above the target with a full book** (R-A2): `reset-glide` with an above-target
   live snapshot refuses without the flag → Task 2 test `test_reset_glide_refuses_above_target_without_the_flag`.
2. **An assigned share is never counted as manual** (N2): the Oct 26 GOOGL and Oct 30/Nov 6 HIMS sequences attribute
   to the wheel → Task 11 tests on the evidence CSVs.
3. **Fail closed** on a missing ATR/basis (R11), an unmeasured canary, an unreadable or stale gate row, an unmeasured
   room under escalation → Tasks 9, 16, 18, 19.
4. **The discretionary path can never sell a value or LES share, uncover a call, or skip the envelope on a buy** → Task
   21 tests.
5. **Track V's letter can never type a number**: an out-of-menu letter, a number in place of a letter, or an Ollama
   reply means X (Python's baseline) → Task 31 tests.
6. **SGD-era rows never reach a USD figure unconverted** (N3): a pre-Oct 9 journal row with no FX rate is dropped and
   listed → Task 13 test.

---

## File structure

```
config/activation_ledger.yaml                     CREATE  (Task 17; committed reference data)
config/examples/{risk_limits,settings,news,value}.yaml   MODIFY (Tasks 7-9, 13, 19, 21, 26, 32)
src/common/{config,envelope_types,schemas,value_ai_types}.py   MODIFY
src/common/benchmark_view.py                      CREATE  (Task 12) research.db mode=ro, plain SQL
src/storage/run_boundary.py                       CREATE  (Task 1)
src/storage/{models,db,system_settings,envelope_state,slow_breaker,campaigns,risk_verdicts,portfolio_snapshots,wheel_shares,envelope_switches}.py  MODIFY
src/storage/{share_origin,stabilisation,activation,escalation,discretionary,process_starts}.py   CREATE (Tasks 11, 16-19, 21)
src/engine/{envelope,regime_limits,risk_engine}.py MODIFY (Tasks 8, 9, 19, 21)
src/engine/{stabilisation,canaries}.py            CREATE  (Tasks 16, 18)
src/execution/position_audit.py                   CREATE  (Task 20)
src/execution/{stock_orders,approval}.py          MODIFY  (Tasks 19, 21)
src/regime/context.py                             MODIFY  (Task 9)
src/strategies/cash_secured_put.py                MODIFY  (Tasks 9, 10, 19)
src/orchestrator/{eod_report,scan}.py             MODIFY  (Tasks 3-5, 13, 14, 16-20, 25)
src/reporting/{scoreboard,universe_review}.py     CREATE  (Tasks 13, 24)
src/research/ingest/benchmarks.py, store/models.py, ingest/jobs.py   CREATE/MODIFY (Task 12)
src/notify/{formatters,approval_service,command_drain}.py   MODIFY (Tasks 14, 19, 22)
src/api/routers/{scoreboard,discretionary}.py, models/*   CREATE (Tasks 14, 23)
src/claude/prompts/{strategist,roll}.py, src/claude/runner.py   MODIFY (Tasks 25, 27)
src/news/{collectors,picture}.py, src/common/dossier_text.py   MODIFY (Task 26)
src/value/{claude_valuation,claude_verdicts,effective,ruleset}.py, src/value_ai/{prompts,parse}.py   MODIFY (Tasks 29-33)
scripts/{run_boundary,campaigns,activation,universe_report,score_spreads_plans,score_news_verdicts}.py   CREATE
scripts/envelope.py                               MODIFY  (Tasks 2, 18)
scripts/run_*.py                                  MODIFY  (Task 17: one record_process_start line each; py_compile only)
web/features/home/*, web/features/trade/*         MODIFY/CREATE (Tasks 15, 23)
docs/runs/run-2/preregistration-free-streams.md   CREATE  (Task 28)
CLAUDE.md, ARCHITECTURE.md, SETUP.md, STATUS.md, UNIVERSE_RESEARCH.md, docs/web/*, the envelope spec   (doc steps, Task 34)
tests/test_*.py                                   CREATE/MODIFY per task
```

---

## Section A: Run 2 tooling (Tasks 1-6) · model: sonnet (effort high) · early-merge candidate

**Reads:** this plan's Rulings R-A1 to R-A6 and code facts F1-F5; Mastermind spec §6A P8-P9; the Run 1 record §6.2,
§9 and §10; `src/storage/envelope_state.py`; `src/storage/slow_breaker.py`; `scripts/envelope.py`;
`src/storage/campaigns.py`; `src/orchestrator/eod_report.py:608-790`; `src/storage/risk_verdicts.py`;
`src/storage/portfolio_snapshots.py:99-160`.

**A0. Setup (orchestrator, before the entry checks).**

- [ ] `df -h .` shows ≥ 10 GiB free, else stop and ask (the disk had 17 GiB on 2026-11-19).
- [ ] `git worktree add .claude/worktrees/run-2-foundations -b feat/run-2-foundations main`; in it symlink the main
  checkout's `.venv` and `web/node_modules`, then `IBKR_CONFIG_USE_EXAMPLES=1 .venv/bin/python -c "from src.storage.db import init_db; init_db()"`.
  Every later command runs from the worktree root; never `cd web` to build.

**Entry checks:**

- [ ] **A1.** `git log --oneline -1` shows the commit of this plan over ff77916; `git status --short` is empty (symlinks
  ignored).
- [ ] **A2.** Each prints a line: `grep -n "def start_glide" src/storage/envelope_state.py`;
  `grep -n "def reset() -> dict" src/storage/slow_breaker.py`; `grep -n "if sell_qty > 0 and buy_qty >= sell_qty and not row.assigned:" src/storage/campaigns.py`;
  `grep -n "purge_old_risk_verdicts()" src/orchestrator/eod_report.py`; `grep -n "def window_high_net_liq" src/storage/portfolio_snapshots.py`.
- [ ] **A3.** Nothing already exists: `ls src/storage/run_boundary.py scripts/run_boundary.py scripts/campaigns.py 2>&1 | grep -c "No such"` prints 3;
  `grep -rn "run_boundar\|reset_glide\|rewindow" src scripts` prints nothing.
- [ ] **A4.** Baseline green: the Python gate and the web gate. Record pytest/mypy/vitest counts in the Section A entry
  row (6,320 tests collected at ff77916: expect 6,319 passed / 1 skipped on a full checkout; mypy ~395 files).

**Section exit:** six commits after A0; pytest = baseline + Tasks 1-6 tests (about +24); G1, G3 pass. Then the
early-merge question.

### Task 1: Run boundaries

**Files:** Create `src/storage/run_boundary.py`, `scripts/run_boundary.py`, `tests/test_run_boundary.py`; modify
`src/storage/models.py` (append `RunBoundaryRow`), `tests/test_regime_fence.py` (deterministic list).

**Interfaces:**
- Produces: `RunBoundary(run: int, at: datetime, day: date, nlv_usd: float, note: str)`;
  `mark_boundary(run, at, nlv_usd, note="") -> RunBoundary`; `current() -> RunBoundary | None`;
  `boundary_for(run) -> RunBoundary | None`; `all_boundaries() -> list[RunBoundary]`;
  `retention_floor() -> datetime | None`. Every Plan A report and Tasks 2, 5, 13, 16-19 read these.

- [ ] **Step 1: Write the failing tests** in `tests/test_run_boundary.py` (copy; the Task 2 tests join this file later):

```python
"""Run 2 foundations Tasks 1-2: run boundaries, the glide reset and anchor, the slow re-window."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from src.storage import run_boundary as rb

RUN2_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def test_mark_writes_the_boundary_with_its_et_date() -> None:
    b = rb.mark_boundary(2, RUN2_AT, 588_867.0, "Run 1 liquidated")
    assert (b.run, b.day, b.nlv_usd) == (2, date(2026, 11, 18), 588_867.0)
    assert b.at == RUN2_AT and rb.current() == b


def test_a_boundary_is_never_rewritten_or_out_of_order() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    for run, at in ((2, RUN2_AT + timedelta(days=1)), (3, RUN2_AT), (1, RUN2_AT + timedelta(days=1))):
        with pytest.raises(ValueError):
            rb.mark_boundary(run, at, 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT.replace(tzinfo=None) + timedelta(days=1), 1.0)
    with pytest.raises(ValueError):
        rb.mark_boundary(3, RUN2_AT + timedelta(days=1), 0.0)


def test_retention_floor_is_the_previous_runs_start() -> None:
    assert rb.retention_floor() is None
    run1 = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)
    rb.mark_boundary(1, run1, 787_576.0)
    assert rb.retention_floor() == run1
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert rb.retention_floor() == run1


def test_the_cli_marks_only_with_yes_and_show_prints_every_row(capsys) -> None:
    from scripts import run_boundary as cli

    assert cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867"]) == 1
    assert rb.current() is None  # without --yes nothing is written
    assert cli.main(["mark", "--run", "2", "--at", "2026-11-18T18:53:54Z", "--nlv", "588867", "--yes"]) == 0
    assert cli.main(["show"]) == 0
    out = capsys.readouterr().out
    assert "run 2" in out and "2026-11-18" in out and "588,867" in out
```

- [ ] **Step 2: Run** `python -m pytest -q tests/test_run_boundary.py` → FAIL (`ModuleNotFoundError: src.storage.run_boundary`).
- [ ] **Step 3: Implement.** Append to `src/storage/models.py`:

```python
class RunBoundaryRow(Base):
    """One run boundary (Mastermind spec §6A P9; Run 2 foundations Task 1): the moment run
    ``run`` starts, in UTC, and the account's net liquidation then. Written only by
    ``src/storage/run_boundary.py::mark_boundary`` (``python -m scripts.run_boundary mark``);
    every Run 2 report reads it. Runs and times strictly increase together."""

    __tablename__ = "run_boundaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run: Mapped[int] = mapped_column(Integer, unique=True)
    boundary_at: Mapped[datetime] = mapped_column(DateTime)  # naive UTC
    boundary_date: Mapped[date] = mapped_column(Date)  # the ET session date of boundary_at
    nlv_usd: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
```

  Create `src/storage/run_boundary.py`:

```python
"""Run boundaries (Mastermind spec §6A P9, ruling R5; Run 2 foundations Task 1).

A run is a labelled stretch of the paper account's life: Run 1 ended with the liquidation of
2026-11-18, Run 2 started from cash. ``run_boundaries`` holds one row per run start (UTC instant,
ET session date, net liquidation in USD). Every Run 2 report (the scoreboard, the slow window, the
glide anchor, retention) reads it through this module. Deterministic tier: no enrichment import.

* ``mark_boundary`` refuses a run number or an instant that does not strictly follow the last
  one, and a non-positive NLV: a boundary is history and is never rewritten.
* ``current`` is the newest boundary (None before the first ``mark``).
* ``retention_floor`` is the start of the run before the current one (else the current one's
  start, else None): history at or after it is never pruned, so the current run plus one is
  always kept (§6A P8, lesson N4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.storage.db import session_scope
from src.storage.models import RunBoundaryRow

_ET = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class RunBoundary:
    run: int
    at: datetime  # aware UTC
    day: date  # ET session date
    nlv_usd: float
    note: str = ""


def _from_row(row: RunBoundaryRow) -> RunBoundary:
    at = row.boundary_at if row.boundary_at.tzinfo else row.boundary_at.replace(tzinfo=UTC)
    return RunBoundary(row.run, at, row.boundary_date, float(row.nlv_usd), row.note or "")


def all_boundaries() -> list[RunBoundary]:
    """Every boundary, oldest first. Raises when the table cannot be read."""
    with session_scope() as s:
        rows = s.execute(select(RunBoundaryRow).order_by(RunBoundaryRow.run)).scalars().all()
        return [_from_row(r) for r in rows]


def current() -> RunBoundary | None:
    rows = all_boundaries()
    return rows[-1] if rows else None


def boundary_for(run: int) -> RunBoundary | None:
    return next((b for b in all_boundaries() if b.run == run), None)


def retention_floor() -> datetime | None:
    """The instant before which history may be pruned: the previous run's start, else the
    current run's, else None (no boundary: the callers keep their day-based retention)."""
    rows = all_boundaries()
    if not rows:
        return None
    return rows[-2].at if len(rows) >= 2 else rows[-1].at


def mark_boundary(run: int, at: datetime, nlv_usd: float, note: str = "") -> RunBoundary:
    """Write run *run*'s boundary. ``ValueError`` when *at* is naive, *nlv_usd* is not positive,
    or the run number or instant does not strictly follow the newest boundary."""
    if at.tzinfo is None:
        raise ValueError("the boundary instant must carry a timezone")
    if not nlv_usd > 0:
        raise ValueError(f"net liquidation must be positive, got {nlv_usd}")
    at_utc = at.astimezone(UTC)
    last = current()
    if last is not None and (run <= last.run or at_utc <= last.at):
        raise ValueError(
            f"run {run} at {at_utc.isoformat()} does not follow run {last.run} at "
            f"{last.at.isoformat()}: a boundary is never rewritten"
        )
    with session_scope() as s:
        s.add(
            RunBoundaryRow(
                run=run,
                boundary_at=at_utc.replace(tzinfo=None),
                boundary_date=at_utc.astimezone(_ET).date(),
                nlv_usd=float(nlv_usd),
                note=note,
            )
        )
    out = boundary_for(run)
    assert out is not None
    return out
```

  Create `scripts/run_boundary.py` (pattern of `scripts/envelope.py`: `main(argv) -> int`, `init_db()` first,
  `setup_logging()` under `__main__`): `show` prints one line per boundary — `run N  <ISO UTC>  (ET <date>)  NLV $X  <note>`
  (NLV with thousands separators) — then the glide record (`_glide_text` of `scripts/envelope.py`) and the slow window
  start (`slow_breaker.reset_at()`), and `no boundary yet` when empty; `mark --run N --at ISO --nlv X [--note TEXT]
  [--yes]` prints the row it would write and returns 1 without `--yes`; with `--yes` writes it, prints it, sends
  `send_notice("Run boundary marked: run N at ... NLV $X")`, returns 0; a `ValueError` prints `error: ...` and returns 1.
  `--at` accepts a trailing `Z`. Add `src/storage/run_boundary.py` to `tests/test_regime_fence.py`'s `DETERMINISTIC`.
- [ ] **Step 4: Run** `python -m pytest -q tests/test_run_boundary.py tests/test_regime_fence.py` → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(runs): run boundaries, the mark and show commands"`.

### Task 2: The glide reset and anchor; the slow re-window

**Files:** Modify `src/storage/envelope_state.py`, `src/storage/slow_breaker.py`, `src/storage/system_settings.py`,
`scripts/envelope.py`, `tests/test_run_boundary.py`.

**Interfaces:**
- Consumes: Task 1's `current()`.
- Produces: `envelope_state.glide_anchor(today: date) -> date`; `envelope_state.reset_glide() -> GlideRecord | None`;
  `slow_breaker.rewindow(at: datetime | None = None) -> datetime`; `system_settings.delete_setting(key) -> bool`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_run_boundary.py`; add the imports
  `from src.common.envelope_types import ShockResult`, `from src.storage import envelope_state as st`,
  `from src.storage import envelope_switches as sw`, `from src.storage import slow_breaker`,
  `from src.storage.system_settings import get_setting_strict, set_setting`):

```python
def _flat(s10: float = 0.0, uew: float = 0.0) -> ShockResult:
    return ShockResult(
        s10=s10, s20=2 * s10, g10=s10, p20=2 * s10, t20=s10, s_smh=s10, s10_vol10=s10,
        s10_net=s10, s20_net=2 * s10, g10_net=s10, p20_net=2 * s10, t20_net=s10, s_smh_net=s10,
        s10_vol10_net=s10, uew=uew,
    )  # fmt: skip


def test_the_glide_starts_at_the_run_boundary_flat_at_the_target() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    sw.set_switch("envelope_enforce", "on", source="cli")
    rec = st.start_glide(_flat(0.3, 0.05), date(2026, 11, 20))
    assert rec.start_date == date(2026, 11, 18)
    assert (rec.s10_start, rec.uew_start) == (15.0, 1.25)


def test_reset_glide_removes_the_record_and_the_next_start_rewrites_it() -> None:
    sw.set_switch("envelope_enforce", "on", source="cli")
    old = st.start_glide(_flat(24.0, 1.4), date(2026, 11, 17))
    assert old.s10_start == 24.0
    assert st.reset_glide() == old
    assert st.load_glide() is None and get_setting_strict(st.GLIDE_KEY) is None
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert st.start_glide(_flat(0.0), date(2026, 11, 19)).s10_start == 15.0
    assert st.reset_glide() is not None and st.reset_glide() is None


def test_reset_glide_refuses_above_target_without_the_flag(monkeypatch, capsys) -> None:
    from scripts import envelope as cli

    sw.set_switch("envelope_enforce", "on", source="cli")
    st.start_glide(_flat(24.0, 1.4), date(2026, 11, 17))
    st.save_snapshot(_flat(23.0, 1.3), source="live", enforce="on", measured=True,
                     s10_limit=24.0, uew_limit=1.4, t20_limit=None)  # fmt: skip
    assert cli.main(["reset-glide"]) == 1  # no --yes
    assert cli.main(["reset-glide", "--yes"]) == 1  # live S10 23% > 15% target
    assert st.load_glide() is not None
    assert cli.main(["reset-glide", "--yes", "--allow-above-target"]) == 0
    assert st.load_glide() is None


def test_rewindow_restarts_the_window_without_a_trip() -> None:
    stamp = slow_breaker.rewindow(RUN2_AT)
    assert stamp == RUN2_AT and slow_breaker.reset_at() == RUN2_AT
    assert not slow_breaker.is_tripped()
    state = json.loads(get_setting_strict(slow_breaker.KEY) or "{}")
    assert state["rewindow"] is True


def test_rewindow_refuses_while_tripped() -> None:
    set_setting(slow_breaker.KEY, json.dumps({"tripped": True, "at": "x"}))
    with pytest.raises(ValueError):
        slow_breaker.rewindow(RUN2_AT)
    assert slow_breaker.is_tripped()


def test_the_cli_rewindow_takes_an_instant(capsys) -> None:
    from scripts import envelope as cli

    assert cli.main(["rewindow-slow-breaker", "--at", "2026-11-18T18:53:54Z"]) == 0
    assert slow_breaker.reset_at() == RUN2_AT
```

- [ ] **Step 2: Run** them → FAIL (`AttributeError: reset_glide`, `rewindow`; `start_date == 2026-11-20`).
- [ ] **Step 3: Implement.**
  - `src/storage/system_settings.py`, before `get_autonomy_level`:

```python
def delete_setting(key: str) -> bool:
    """Delete *key*; True when a row was removed. Raises when the table cannot be written."""
    with session_scope() as s:
        row = s.query(SystemSettingRow).filter_by(key=key).first()
        if row is None:
            return False
        s.delete(row)
        return True
```

  - `src/storage/envelope_state.py`: in `start_glide` replace `GlideRecord(today, ...)` with
    `GlideRecord(glide_anchor(today), ...)`; add before `_step`:

```python
def glide_anchor(today: date) -> date:
    """The glide's start date: the current run boundary's ET date when one exists on or before
    *today* (R7: "measured from the run boundary"), else *today*. A boundary that cannot be read
    raises (the caller fails closed)."""
    from src.storage.run_boundary import current

    b = current()
    return b.day if b is not None and b.day <= today else today


def reset_glide() -> GlideRecord | None:
    """Delete the glide record (``python -m scripts.envelope reset-glide``; Run 2 foundations
    Task 2). Returns the record removed, or None when there was none. The next live measurement
    while ``envelope_enforce`` is ``on`` writes a fresh one from that measurement."""
    from src.storage.system_settings import delete_setting

    old = load_glide()
    delete_setting(GLIDE_KEY)
    return old
```

    Update the module docstring's first bullet: "written once ... dated from the run boundary (`glide_anchor`) ...
    deleted only by `reset_glide`".
  - `src/storage/slow_breaker.py`, at the end:

```python
def rewindow(at: datetime | None = None) -> datetime:
    """Restart the drawdown window at *at* (default now) without a trip (Run 2 foundations Task 2):
    a run boundary, or any operator-chosen point, becomes the window's start exactly as a human
    reset does. ``ValueError`` while tripped (that is ``reset``'s job, and it records what it
    cleared); an unreadable row raises, never overwritten."""
    state = read_state()
    if state and state.get("tripped"):
        raise ValueError("the slow breaker is tripped: use reset-slow-breaker")
    stamp = (at or datetime.now(UTC)).astimezone(UTC)
    set_setting(
        KEY, json.dumps({"tripped": False, "reset_at": stamp.isoformat(), "rewindow": True})
    )
    return stamp
```

  - `scripts/envelope.py`: two subcommands (and the usage docstring). `reset-glide [--yes] [--allow-above-target]`:
    no `--yes` → print the record it would delete, return 1; `latest_snapshot("live")` with
    `result.s10 > get_envelope_cfg().s10_target_pct` and no `--allow-above-target` → print
    `refused: the latest live S10_gross is X% above the Y% target; a new glide would start above it` and return 1;
    else `reset_glide()`, print and `send_notice("Envelope glide reset by hand: ... The next live measurement starts a
    new one from the run boundary.")`, return 0. `rewindow-slow-breaker [--at ISO]`: `slow_breaker.rewindow(at)`,
    print and notice; a `ValueError` prints `error: ...` and returns 1.
- [ ] **Step 4: Run** `python -m pytest -q tests/test_run_boundary.py tests/test_envelope.py tests/test_slow_breaker_switch.py` → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(envelope): the glide anchors at the run boundary; reset-glide and rewindow-slow-breaker"`.

### Task 3: Campaigns: close-flat

**Files:** Modify `src/storage/campaigns.py`, `src/orchestrator/eod_report.py`; create `scripts/campaigns.py`,
`tests/test_campaign_close_flat.py`.

**Interfaces:**
- Produces: `campaigns.close_flat_campaigns(positions: list[PositionSnapshot], *, today: date, dry_run: bool = False) -> list[str]`
  (the campaign ids closed, or that would be).

- [ ] **Step 1: Write the failing tests** `tests/test_campaign_close_flat.py` (`db` fixture; seed `CampaignRow`s
  directly):
  - `test_an_open_campaign_with_nothing_held_closes`: a GOOGL campaign `open`, `assigned=True`; positions hold no
    GOOGL → closed, `closed_date == today`, `payload["closed_by"] == "close_flat:2026-11-19"`.
  - `test_shares_or_an_open_short_keep_it_open`: positions with 100 GOOGL shares → stays open; with one short GOOGL put
    → stays open.
  - `test_dry_run_changes_nothing`: returns the id, the row stays `open`.
  - `test_a_later_put_starts_a_new_campaign_after_close_flat`: close-flat, then `attach_fill_to_campaign("GOOGL", "c9", "cash_secured_put", "SELL", 2.0, 1)`
    → a second row is created; `adjusted_cost_basis_for("GOOGL", shares_held=100, avg_cost=300.0)` ignores the closed
    one (returns 300.0 or the whole-position basis with no prior premium).
- [ ] **Step 2: Run** → FAIL (`AttributeError: close_flat_campaigns`).
- [ ] **Step 3: Implement** `close_flat_campaigns` in `src/storage/campaigns.py`: held symbols = every position with
  `sec_type == "STK"` and `position != 0`, or `sec_type == "OPT"` and `position < 0` (key `underlying or symbol`,
  upper-cased); every `status == "open"` campaign whose symbol is not held is closed (`status="closed"`,
  `closed_date=today`, payload `closed_by`); never raises (log and return what was closed). `scripts/campaigns.py
  close-flat [--dry-run]` connects nothing: it reads positions from the latest `portfolio_snapshots` row
  (`src/storage/portfolio_snapshots.py` readers; none → print `no portfolio snapshot: refusing` and return 1), prints
  each id. In `src/orchestrator/eod_report.py` step 6b, after the `mark_campaign_assigned` loop and Task 4's backstop,
  call `close_flat_campaigns(positions, today=today)` inside the same try.
- [ ] **Step 4: Run** → PASS; `python -m pytest -q tests/test_build_campaigns.py tests/test_campaign_basis.py` stays green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(campaigns): close-flat closes campaigns with nothing held"`.

### Task 4: The assignment backstop (the GOOGL flag)

**Files:** Modify `src/storage/campaigns.py`, `src/orchestrator/eod_report.py`; create
`tests/test_campaign_assignment_backstop.py`; fixture rows from `docs/runs/run-1/evidence/data/broker_executions.csv`
(ids 209-212, 219-222) and `campaigns.csv` (row 4).

**Interfaces:**
- Produces: `campaigns.mark_assignments_from_ledger(since: date) -> int` (assignments newly recorded).

- [ ] **Step 1: Diagnose (no code yet).** On a scratch copy of `data/income_system.db`
  (`sqlite3 "file:data/income_system.db?mode=ro" ".backup $SCRATCH/db/income.db"`), list GOOGL's `position_snapshots`
  rows for 2026-10-23..10-28 and the EOD log lines for those dates (`logs/`), and write in the Progress log which of
  these held: (a) the EOD did not run on Oct 26 (the Gateway outage, Run 1 record §9), (b) the position-diff detector
  ran but missed both puts (two strikes, one name), (c) it marked a campaign that was not open. Record the finding as a
  ruling; the fix below is required in every case (R-A5).
- [ ] **Step 2: Write the failing tests:**
  - `test_the_oct_26_googl_assignments_mark_the_campaign`: seed an open GOOGL campaign whose legs are wheel fills for
    the 350P and 345P (Oct 26 expiry, 1 contract each) and the four ledger rows 209-212 (live) plus their superseded
    Flex twins 219-222 (`superseded_by` set) → `mark_assignments_from_ledger(date(2026, 10, 20)) == 2`; the campaign is
    `assigned`, `payload["assigned_shares"] == 200`, and both `dedupe_key`s are in `payload["assignment_keys"]`.
  - `test_the_backstop_is_idempotent`: a second call returns 0 and changes nothing.
  - `test_a_call_assignment_flags_without_a_basis`: an `A`-coded short-call row marks `assigned` and leaves
    `adjusted_cost_basis` as it was.
  - `test_the_diff_detector_and_the_backstop_do_not_double_count`: `mark_campaign_assigned("GOOGL", 350.0, "P", cid)`
    first, then the backstop → `assigned_shares` stays 200 for the two puts, not 300.
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement** `mark_assignments_from_ledger`: rows of `BrokerExecutionRow` with `sec_type == "OPT"`,
  `codes` containing `"A"` (split on `;`), `quantity > 0`, `superseded_by IS NULL`, `trade_date >= since`, ordered by
  `trade_time`; for each, the open campaign on `underlying`; skip when its `dedupe_key` is in
  `payload["assignment_keys"]`; else call the same logic as `mark_campaign_assigned` with `assignment_price=strike`,
  `right=row.right`, and the candidate id of the campaign leg whose fill matches (underlying, right, strike, expiry),
  then append the key. Make `_record_assignment` accumulate shares across distinct assigned legs (key the record by
  leg candidate id inside the payload) so two puts give 200 and a repeat of the same leg adds nothing. In the EOD step
  6b, call `mark_assignments_from_ledger(today - timedelta(days=10))` after the diff loop (the window covers a Gateway
  outage of a week).
- [ ] **Step 5: Run** the new tests and `tests/test_campaign_basis.py tests/test_campaign_rollup_semantics.py` → PASS.
- [ ] **Step 6: Gate and commit.** `git commit -m "fix(campaigns): a ledger backstop marks every assignment, once"`.

### Task 5: Run-scoped retention

**Files:** Modify `src/storage/risk_verdicts.py`, `src/storage/portfolio_snapshots.py`, `src/storage/models.py`
(`RiskVerdictDailyRow`), `src/orchestrator/eod_report.py:776-783`; create `tests/test_run_retention.py`.

**Interfaces:**
- Consumes: `run_boundary.retention_floor()`.
- Produces: `risk_verdicts.rollup_daily(upto: date) -> int`; `purge_old_risk_verdicts(days=14)` and
  `prune_portfolio_snapshots(days)` keep everything at or after the floor.

- [ ] **Step 1: Write the failing tests** `tests/test_run_retention.py`:
  - `test_snapshots_at_or_after_the_floor_survive_pruning`: boundaries run 1 (2026-06-22) and run 2 (2026-11-18);
    snapshots dated 2026-06-01, 2026-07-01, 2026-11-19 with `now` 2027-03-01 and `days=30` → only the 2026-06-01 row
    is deleted.
  - `test_without_a_boundary_the_day_rule_stands`: no boundary → rows older than 30 days go.
  - `test_generator_rows_keep_14_days_other_stages_keep_the_run`: `risk_verdicts` rows `stage="generator"` and
    `stage="risk_gate"` 20 days old, a boundary 60 days back → the generator row goes, the gate row stays.
  - `test_the_daily_rollup_counts_every_reason_before_pruning`: three rows on one day with reasons
    `["shock_budget"]`, `["shock_budget", "iv_rank_low"]`, `["iv_rank_low"]` → `risk_verdict_daily` has
    `(day, stage, "shock_budget", 2)` and `(..., "iv_rank_low", 2)`; a second `rollup_daily` adds nothing.
  - `test_envelope_snapshots_are_never_pruned`: the EOD prune step leaves every `envelope_snapshots` row.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `RiskVerdictDailyRow` (`risk_verdict_daily`: `day` Date, `stage` String(16), `reason`
  String(48), `n` Integer; `UniqueConstraint(day, stage, reason)`). `rollup_daily(upto)`: for each ET day < `upto` with
  `risk_verdicts` rows and no rollup row for that day, insert the counts (a `REJECT` row counts each reason once; a
  `PASS` row counts reason `"pass"`). Pruning: the cutoff is `min(now - days, floor)` when a floor exists, else
  `now - days`; for `risk_verdicts`, `stage == 'generator'` uses `now - 14 days` always, other stages the floor rule.
  In the EOD, call `rollup_daily(today)` before `purge_old_risk_verdicts()`. Never raises (log), as today.
- [ ] **Step 4: Run** → PASS; `tests/test_portfolio_snapshots.py` green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(storage): run-scoped retention and a permanent verdict rollup"`.

### Task 6: The Run 2 boundary procedure (SETUP)

**Files:** Modify `SETUP.md` (new §21 "Starting a run", and the scripts table), `ARCHITECTURE.md` (folder guide:
`src/storage/run_boundary.py`, `scripts/run_boundary.py`, `scripts/campaigns.py`; the new tables), `STATUS.md`.

- [ ] **Step 1:** Write SETUP §21 as a numbered checklist (spec §6A P9 steps 1-5, with the commands this section built):
  1. Stop new openings: `/halt` (or `/autonomy observe`); cancel open approvals; reject open repair proposals.
  2. Close in one RTH session (limit orders at or near mid): buy back every short put, then sell every share line;
     never let a short expire into assignment.
  3. Let the ledger and the reconciler book it; check `python -m scripts.healthcheck` shows no position, and that no
     open approval or repair proposal refers to a closed position.
  4. `python -m scripts.campaigns close-flat --dry-run`, then without `--dry-run`.
  5. Mark: `python -m scripts.run_boundary mark --run N --at <the last liquidation execution, UTC> --nlv <the first flat snapshot's NLV> --yes`.
  6. Re-anchor: `python -m scripts.envelope reset-glide --yes` (only if a glide record exists; it refuses above
     target without the flag) and `python -m scripts.envelope rewindow-slow-breaker --at <the same instant>`.
  7. Check: `python -m scripts.run_boundary show` prints the boundary, "no glide record" (or a record dated from the
     boundary at the target) and the window start; then `/resume`.
  Add the Run 2 values as the worked example (2026-11-18T18:53:54Z, $588,867). Add three rows to the SETUP scripts table.
- [ ] **Step 2:** `STATUS.md`: "Run boundaries, glide reset/anchor, slow re-window, close-flat, the assignment
  backstop and run-scoped retention: built (Plan A Section A)".
- [ ] **Step 3: Gate and commit.** `git commit -m "docs(setup): starting a run, the boundary procedure"`.

**Early merge.** Ask the operator: "Merge Section A to main now and restart?" (see the Execution model).

---

## Section B: Envelope levels (Tasks 7-10) · model: sonnet (effort xhigh)

**Reads:** Rulings R-B1 to R-B4, code facts F2, F6, F7; Mastermind §6A P2 and P4 d; envelope spec §3.4.1 and §3.4.4;
`src/storage/envelope_state.py`; `src/engine/envelope.py`; `src/common/envelope_types.py`;
`src/engine/regime_limits.py:415-535`; `src/engine/risk_engine.py:318-345, 520-545`;
`src/strategies/cash_secured_put.py:170-345`; `src/regime/context.py:488-600`; `src/value/risk.py`;
`src/value/stage3.py:200-259`; `tests/test_envelope.py`; `tests/test_tech_cap_stacking.py`.

**Entry checks:**

- [ ] **B1.** Section A's exit holds (its six commits in `git log --oneline main..HEAD`, or on `main` after the early
  merge); the gate is green; record the counts.
- [ ] **B2.** Each prints a line: `grep -n "def limits_on" src/storage/envelope_state.py`;
  `grep -n "if room.t20_limit is not None and _above" src/engine/envelope.py`;
  `grep -n "def stacking_for" src/engine/regime_limits.py`; `grep -n "extra_exposure=vx.by_name" src/engine/risk_engine.py src/strategies/cash_secured_put.py`
  (two lines); `grep -n "ENVELOPE_GROSS = " src/value/risk.py`.
- [ ] **B3.** Nothing exists: `grep -rn "s20_budget\|s10_target2\|underwater_stacking" src` prints nothing.

**Section exit:** four commits; pytest = Section A exit + about 22; G1-G3 pass.

### Task 7: R7's second glide

**Files:** Modify `src/common/config.py` (`RiskEnvelopeCfg`), `config/examples/risk_limits.yaml` (`envelope:`),
`src/storage/envelope_state.py`, `scripts/envelope.py` (`_glide_text`), `src/api/models/envelope.py` +
`src/api/routers/envelope.py` (glide fields), `src/notify/formatters.py` (the glide line); create
`tests/test_envelope_r7.py`.

**Interfaces:**
- Produces: `GlideRecord.s10_target2: float | None`, `GlideRecord.weeks2: int | None` (defaulted, so every existing
  constructor call stays valid); `RiskEnvelopeCfg.s10_target2_pct = 10.0`, `.glide2_end_week = 26`,
  `.s20_limit_pct = 25.0` (Task 8 reads the last); `RiskEnvelopeGlide.s10_target2: float | None`, `.weeks2: int | None`.

- [ ] **Step 1: Write the failing tests** `tests/test_envelope_r7.py`:

```python
"""Run 2 foundations Section B: R7's second glide and the S20 limit; R11's underwater rule."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from src.analytics.shock import measure
from src.common.envelope_types import BookLine, ShockInputs
from src.engine import envelope as env
from src.storage import envelope_state as st

DAY = date(2026, 11, 18)
NLV = 1_000_000.0


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _two_phase(s10_start: float = 15.0) -> st.GlideRecord:
    return st.GlideRecord(DAY, s10_start, 1.25, 13, 15.0, 1.25, 10.0, 26)


def test_the_second_glide_steps_from_week_13_to_10_percent_at_week_26() -> None:
    rec = _two_phase()
    assert st.limits_on(rec, DAY)[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13 + 6))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 14))[0] == pytest.approx(15.0 - 5.0 / 13)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 20))[0] == pytest.approx(15.0 - 5.0 * 7 / 13)
    for days in (7 * 26, 7 * 26 + 1, 900):
        assert st.limits_on(rec, DAY + timedelta(days=days)) == pytest.approx((10.0, 1.25))
    assert st.glide_end(rec) == DAY + timedelta(days=182)
    assert st.glide_span(rec, DAY + timedelta(days=400)).week == 26


def test_a_first_phase_above_target_still_reaches_15_at_week_13() -> None:
    rec = _two_phase(24.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 6))[0] == pytest.approx(24.0 - 9.0 * 6 / 13)


def test_a_one_phase_record_written_before_r7_still_reads() -> None:
    raw = (
        '{"start_date": "2026-11-18", "s10_start": 23.0, "uew_start": 1.37, "weeks": 13, '
        '"s10_target": 15.0, "uew_target": 1.25}'
    )
    rec = st.parse_glide(raw)
    assert rec.s10_target2 is None and rec.weeks2 is None
    assert st.limits_on(rec, DAY + timedelta(days=400))[0] == pytest.approx(15.0)
    assert st.parse_glide(st._dump(_two_phase())) == _two_phase()


def test_a_new_glide_carries_the_second_phase(monkeypatch) -> None:
    from src.storage import envelope_switches as sw

    sw.set_switch("envelope_enforce", "on", source="cli")
    rec = st.start_glide(measure(_inputs()), DAY)
    assert (rec.s10_target2, rec.weeks2) == (10.0, 26)


def test_the_example_config_carries_r7_and_r11() -> None:
    from src.common.config import get_envelope_cfg

    cfg = get_envelope_cfg()
    assert (cfg.s10_target2_pct, cfg.glide2_end_week, cfg.s20_limit_pct) == (10.0, 26, 25.0)
    assert (cfg.stacking.underwater_block_pct, cfg.stacking.underwater_atr) == (10.0, 2.0)


def test_the_config_refuses_a_second_target_above_the_first() -> None:
    from src.common.config import RiskEnvelopeCfg

    with pytest.raises(ValueError):
        RiskEnvelopeCfg(s10_target_pct=15.0, s10_target2_pct=16.0)
    with pytest.raises(ValueError):
        RiskEnvelopeCfg(glide_weeks=13, glide2_end_week=13)


def _inputs(*lines: BookLine) -> ShockInputs:
    return ShockInputs(
        lines=tuple(lines), betas={"SPY": 1.0, "QQQ": 1.5}, betas_smh={"SPY": 0.8, "QQQ": 1.2},
        leverage={}, governing={}, tech_linked=frozenset(), semis=frozenset(), nlv=NLV,
    )  # fmt: skip
```

  (`test_the_example_config_carries_r7_and_r11` also covers Task 9's keys; it goes red until Task 9.)
- [ ] **Step 2: Run** `python -m pytest -q tests/test_envelope_r7.py` → FAIL (`GlideRecord` takes 6 arguments).
- [ ] **Step 3: Implement.**
  - `RiskEnvelopeCfg`: add `"s10_target2_pct", "glide2_end_week", "s20_limit_pct"` to `KEYS` after `"glide_weeks"`,
    and the fields after `glide_weeks`:

```python
    # R7 (Mastermind §6A P2): a second glide from s10_target_pct at week glide_weeks down to
    # s10_target2_pct at week glide2_end_week; and S20_gross <= s20_limit_pct as an admission test.
    s10_target2_pct: float = Field(default=10.0, gt=0, lt=100)
    glide2_end_week: int = Field(default=26, ge=2)
    s20_limit_pct: float = Field(default=25.0, gt=0, lt=100)
```

    and a validator after `trim_points`:

```python
    @model_validator(mode="after")
    def _second_glide(self) -> RiskEnvelopeCfg:
        if self.s10_target2_pct > self.s10_target_pct:
            raise ValueError("envelope.s10_target2_pct must not exceed s10_target_pct")
        if self.glide2_end_week <= self.glide_weeks:
            raise ValueError("envelope.glide2_end_week must be after glide_weeks")
        return self
```

    `config/examples/risk_limits.yaml` `envelope:` gains the three keys with one-line comments
    (`# R7: the second glide's target, % of NLV at SPY -10%`, `# R7: the week the second glide reaches it`,
    `# R7: S20_gross admission limit, % of NLV at SPY -20% (fixed, not glided)`).
  - `GlideRecord` gains `s10_target2: float | None = None` and `weeks2: int | None = None` (last); `parse_glide`
    reads them with `.get` (None when absent); `_dump` writes them; `start_glide` passes
    `cfg.s10_target2_pct, cfg.glide2_end_week`. Replace `limits_on`, `glide_end` and `glide_span`:

```python
def limits_on(record: GlideRecord, day: date) -> tuple[float, float]:
    """(S10 limit, U_ew limit) on *day*: linear weekly steps to the first targets over ``weeks``;
    then (R7) S10 steps on from ``s10_target`` to ``s10_target2`` by week ``weeks2``, and stays.
    U_ew has one phase."""
    k = _step(record, day)
    s10 = record.s10_start - (record.s10_start - record.s10_target) * k / record.weeks
    uew = record.uew_start - (record.uew_start - record.uew_target) * k / record.weeks
    if record.s10_target2 is not None and record.weeks2 is not None:
        k2 = max(0, min(record.weeks2, (day - record.start_date).days // 7)) - record.weeks
        if k2 > 0:
            span = record.weeks2 - record.weeks
            s10 = record.s10_target - (record.s10_target - record.s10_target2) * k2 / span
    return s10, uew


def _last_week(record: GlideRecord) -> int:
    return record.weeks2 if record.weeks2 is not None else record.weeks


def glide_end(record: GlideRecord) -> date:
    """The day the last phase reaches its target (week ``weeks2`` with R7's second glide)."""
    return record.start_date + timedelta(days=7 * _last_week(record))


def glide_span(record: GlideRecord, day: date) -> GlideSpan:
    """The glide's start, end and the 1-based week *day* falls in (capped at the last week)."""
    last = _last_week(record)
    week = min(last, max(0, (day - record.start_date).days) // 7 + 1)
    return GlideSpan(record.start_date, glide_end(record), week, last)
```

  - `scripts/envelope.py::_glide_text`, the formatters' glide line and `RiskEnvelopeGlide` (`s10_target2`, `weeks2`)
    show "15.0% by week 13, then 10.0% by week 26" when the second phase exists. Regenerate the OpenAPI files.
- [ ] **Step 4: Run** `python -m pytest -q tests/test_envelope_r7.py -k "not example_config" tests/test_envelope.py tests/test_api_envelope.py tests/test_openapi_current.py` → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(envelope): R7's second glide to 10% by week 26"`.

### Task 8: The S20 admission limit

**Files:** Modify `src/common/envelope_types.py` (`EnvelopeRoom`, `EnvelopeSnapshot`), `src/storage/envelope_state.py`
(`room_for`, `save_snapshot`, `snapshot_from_row`), `src/storage/models.py` + `src/storage/db.py::_ADDED_COLUMNS`
(`envelope_snapshots.s20_limit FLOAT`), `src/engine/envelope.py`, `src/engine/risk_engine.py` (docstrings),
`src/execution/executor.py:117` (the reason tuple), `src/notify/formatters.py:140, 763-766`,
`src/api/routers/options.py:146-149`, `src/reporting/survivability.py:388`, `src/value/risk.py`, `src/value/stage3.py`,
`src/value/cards.py:57`, `src/api/models/envelope.py` + router (`s20_limit`); test `tests/test_envelope_r7.py`,
`tests/test_value_risk.py` (or the existing value-risk test file).

**Interfaces:**
- Produces: `EnvelopeRoom.s20_gross: float = 0.0`, `EnvelopeRoom.s20_limit: float | None = None` (defaulted, last);
  `EnvelopeSnapshot.s20_limit: float | None = None`; `envelope.S20_BUDGET = "s20_budget"`;
  `value.risk.ENVELOPE_S20 = "envelope_s20_budget"`; `ValueEnvelope.s20_per_dollar`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_envelope_r7.py`):

```python
def test_admits_refuses_s20_over_25_percent_even_under_l_of_t() -> None:
    # 1,466 QQQ shares at $500 (beta 1.5) = $733k: S10 11%, S20 22%, U_ew 0.73. Six 470 puts lift
    # S20 over 25 while S10 stays under its 15 limit and U_ew under 1.25: only s20_budget binds.
    book = _inputs(BookLine("QQQ", "stock", 1466, 500.0))
    before = measure(book)
    room = st.room_for(before, enforce="record", t20_on=False, today=DAY, may_start=False)
    assert room.s20_limit == 25.0 and room.s20_gross == pytest.approx(before.s20)
    put = BookLine("QQQ", "short_put", 6, 500.0, strike=470.0, dte=30, iv=0.25)
    after = measure(replace(book, lines=book.lines + (put,)))
    assert after.s10 < room.s10_limit and after.s20 > 25.0 and after.uew < room.uew_limit
    assert env.admits(room, book, [put]) == [env.S20_BUDGET]


def test_a_trade_that_lowers_s20_passes_above_the_limit() -> None:
    book = _inputs(BookLine("QQQ", "stock", 2000, 500.0))  # S20 30% already
    room = st.room_for(measure(book), enforce="record", t20_on=False, today=DAY, may_start=False)
    call = BookLine("QQQ", "short_call", 5, 500.0, strike=520.0, dte=30, iv=0.25)
    assert env.S20_BUDGET not in env.admits(room, book, [call])


def test_with_added_carries_s20_and_the_snapshot_stores_its_limit() -> None:
    book = _inputs(BookLine("QQQ", "stock", 1000, 500.0))
    room = st.room_for(measure(book), enforce="record", t20_on=False, today=DAY, may_start=False)
    put = BookLine("QQQ", "short_put", 2, 500.0, strike=480.0, dte=30, iv=0.25)
    room2, _ = env.with_added(room, book, [put])
    assert room2.s20_gross > room.s20_gross and room2.s20_limit == 25.0
    env.record_snapshot(measure(book), room, "stored", nlv=NLV)
    snap = st.latest_snapshot("stored")
    assert snap is not None and snap.s20_limit == 25.0
```

  In the value-risk test file add `test_a_value_buy_over_s20_is_refused`: a `ValueEnvelope` whose room has
  `s20_gross=24.5, s20_limit=25.0` and `s20_per_dollar` such that the buy adds 1 point → reasons include
  `envelope_s20_budget`; with the room's `s20_limit=None` it does not.
- [ ] **Step 2: Run** → FAIL (`EnvelopeRoom` has no `s20_limit`).
- [ ] **Step 3: Implement.** `EnvelopeRoom`: append `s20_gross: float = 0.0` and `s20_limit: float | None = None`.
  `room_for` passes `s20_gross=result.s20, s20_limit=cfg.s20_limit_pct`. `admits`, after the T20 test:

```python
    if room.s20_limit is not None and _above(after.s20, room.s20_limit, room.s20_gross):
        reasons.append(S20_BUDGET)
```

  `with_added`: `replace(room, s10_gross=after.s10, uew=after.uew, t20_gross=after.t20, s20_gross=after.s20)`.
  `record_snapshot` passes `s20_limit=room.s20_limit` to `save_snapshot` (new keyword, default None) which writes the new
  column; `snapshot_from_row` reads it (`getattr(row, "s20_limit", None)`). Every reason map gains `s20_budget`
  ("would push the loss at SPY -20% (S20) over its 25% limit"; measure label `S20`); `executor.py:117` and
  `survivability._ENVELOPE_REASONS` include it. Value book: `ENVELOPE_S20 = "envelope_s20_budget"`;
  `ValueEnvelope.s20_per_dollar: Mapping[str, float]`; `after_buy` moves `s20_gross` by `cost * s20 * 100`; the check
  in `validate` mirrors the S10 check against `room.s20_limit` (skipped when None); `stage3.py:237` computes
  `s20_per_dollar` exactly as it computes `s10_per_dollar` but from the scenario at SPY −20% (`β × 0.20 / NLV`,
  leverage-capped as the S10 rate is); `cards.py` text "the account's loss at SPY -20% (S20) would pass 25%".
- [ ] **Step 4: Run** `python -m pytest -q tests/test_envelope_r7.py -k "not example_config" tests/test_envelope.py tests/test_envelope_gate.py tests/test_value_fence.py` and the value-risk tests → PASS. Then the **full** suite. Prototyped: exactly two existing tests newly fail on `s20_budget`, `tests/test_envelope.py::test_admits_rejects_a_put_that_breaches_l_of_t` (its expected list gains `s20_budget`: the SPY book's S20 is over 25%) and `::test_max_contracts_under_room_trims` (build its room with `replace(room, s20_limit=None)`: it tests S10's trim). Any other existing test whose fixture book has S20 > 25% — fix each by building its room with `s20_limit=None` (via `replace(room, s20_limit=None)`) **only** where the test is about another limit, and list every such test in the Progress log ruling.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(envelope): S20_gross <= 25% as an admission limit"`.

### Task 9: R11 underwater stacking across books

**Files:** Modify `src/common/config.py` (`StackingCfg`), `config/examples/risk_limits.yaml`
(`envelope.stacking`), `src/common/schemas.py` (`SizingContext`), `src/regime/context.py`, `src/engine/regime_limits.py`,
`src/engine/risk_engine.py:522-545`, `src/strategies/cash_secured_put.py:325-345`, `src/strategies/_evaluation.py:48-51`,
`src/storage/wheel_shares.py`, `src/notify/formatters.py` (reason text); test `tests/test_envelope_r7.py`,
`tests/test_tech_cap_stacking.py`.

**Interfaces:**
- Produces: `regime_limits.underwater_stacking(...) -> Stacking` (below); `regime_limits.stacking_detail(ctx, symbol, *, expiry, spot, positions, net_liq) -> tuple[Stacking, str | None]`
  (the action and its reason name, or `("none", None)`); `stacking_for` keeps its signature and returns
  `stacking_detail(...)[0]` with `net_liq=0.0` meaning "no underwater test" (its existing callers are unchanged until
  this task moves them); `SizingContext.underwater: dict[str, UnderwaterFacts]`; `UnderwaterFacts(other_shares: float, other_cost: float | None, basis: float | None, atr14: float | None)`
  in `src/common/schemas.py`; `wheel_shares.book_shares(book: str, symbols: list[str]) -> dict[str, WheelShares]`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_envelope_r7.py`):

```python
from src.engine.regime_limits import underwater_stacking


@pytest.mark.parametrize(
    ("shares", "held", "spot", "basis", "atr", "want"),
    [
        (0, 0.0, 50.0, 80.0, 2.0, "none"),  # no shares: the per-name rule judges it
        (1000, 120_000.0, 100.0, 105.0, 3.0, "none"),  # 5 under, 2 ATR = 6: not that far
        (1000, 120_000.0, 100.0, 107.0, 3.0, "block"),  # 7 under, >= 10% of NLV
        (1000, 99_000.0, 99.0, 107.0, 3.0, "halve"),  # 8 under, 9.9% of NLV
        (1000, 100_000.0, 100.0, 107.0, 3.0, "block"),  # exactly 10%: block
        (1000, 50_000.0, 50.0, None, 3.0, "block"),  # no basis: fail closed
        (1000, 50_000.0, 50.0, 60.0, None, "block"),  # no ATR: fail closed
    ],
)
def test_underwater_stacking(shares, held, spot, basis, atr, want) -> None:
    got = underwater_stacking(
        shares=shares, held_usd=held, nlv=NLV, spot=spot, basis=basis, atr14=atr,
        block_pct=10.0, underwater_atr=2.0,
    )  # fmt: skip
    assert got == want
```

  (Move the `underwater_stacking` import into the file's import block: ruff E402.) In `tests/test_tech_cap_stacking.py`
  (reuse its `ctx`, `gate`, `card` helpers) add:
  - `test_the_gate_blocks_a_put_on_a_large_underwater_holding`: positions hold 1,200 NVDA at $100 (manual shares count:
    they are in the wheel view), `ctx.underwater["NVDA"] = UnderwaterFacts(0, None, basis=110.0, atr14=3.0)`,
    `stacking_rule=on`, NLV $1M → the NVDA put's reasons include `stacking_underwater_block`.
  - `test_value_shares_count_toward_held`: 600 wheel-view NVDA plus `other_shares=600` at cost $110 → `held_usd` 120k →
    `block`; with `other_shares=0` → `halve` (60k).
  - `test_off_switch_records_and_does_not_refuse`: `stacking_rule=off` → no reason; the verdict's would-limits carry
    `stacking_underwater_block`.
  - `test_the_generator_halves_or_blocks_like_the_gate`: the CSP generator on the halve case sends `contracts // 2` and
    records `stacking_underwater_halve` as its binding limit; on 1 lot it refuses.
- [ ] **Step 2: Run** → FAIL (`ImportError: underwater_stacking`).
- [ ] **Step 3: Implement.**
  - `StackingCfg`: add `"underwater_block_pct", "underwater_atr"` to `KEYS` and

```python
    # R11 (Mastermind §6A P4 d): a name held across every book (shares plus open short-put
    # strikes) at >= underwater_block_pct of NLV and > underwater_atr x ATR(14) below its
    # wheel-adjusted basis blocks a new wheel CSP; a smaller holding that far under halves it.
    underwater_block_pct: float = Field(default=10.0, gt=0, le=100)
    underwater_atr: float = Field(default=2.0, gt=0)
```

    and both keys in `config/examples/risk_limits.yaml` under `envelope.stacking`.
  - `src/engine/regime_limits.py`, before `stacking_for`:

```python
REASON_UNDERWATER_BLOCK = "stacking_underwater_block"
REASON_UNDERWATER_HALVE = "stacking_underwater_halve"


def underwater_stacking(
    *,
    shares: float,
    held_usd: float,
    nlv: float,
    spot: float | None,
    basis: float | None,
    atr14: float | None,
    block_pct: float,
    underwater_atr: float,
) -> Stacking:
    """R11 (Mastermind §6A P4 d), pure. *shares* is the name's share count across every book;
    *held_usd* is those shares at *spot* plus the strike x 100 x contracts of its open short puts.
    No shares held: ``"none"`` (the per-name rule above judges a puts-only name). Shares held but
    no usable spot, basis, ATR or NLV: ``"block"`` (fail closed). Otherwise, when the spot is more
    than *underwater_atr* x *atr14* below *basis*: ``"block"`` at *held_usd* >= *block_pct* of
    *nlv*, else ``"halve"``; not that far under: ``"none"``."""
    if shares <= 0:
        return "none"
    if spot is None or basis is None or atr14 is None or not (spot > 0 and atr14 > 0 and nlv > 0):
        return "block"
    if basis - spot <= underwater_atr * atr14 + 1e-9:
        return "none"
    return "block" if held_usd >= block_pct / 100.0 * nlv - 1e-6 else "halve"
```

    `stacking_detail`: per-name action from `stacking_action` (reason `stacking_block` / `stacking_halve`); when
    `net_liq > 0`, the underwater action with `shares` = wheel-view shares of the symbol in *positions* plus
    `ctx.underwater[sym].other_shares`, `held_usd` = shares × spot + Σ open short-put strike × 100 × |contracts|, basis
    = share-weighted of `ctx.underwater[sym].basis` (wheel-view shares) and `other_cost` (other shares), `atr14` from
    the facts (a missing facts entry with shares held → basis/ATR None → block). The more severe action wins
    (`block` > `halve` > `none`); a tie keeps the per-name reason.
  - `SizingContext.underwater: dict[str, UnderwaterFacts] = Field(default_factory=dict)`. `build_sizing_context`
    (both scan and send paths, before the `for_send` return) fills it for every symbol with shares in *positions* or in
    the value/LES books: `basis` from `adjusted_cost_basis_for(sym, shares_held=wheel-view shares, avg_cost=position avg cost)`;
    `other_shares` / `other_cost` from `wheel_shares.book_shares("value", ...)` and `les_shares` (a new `book_shares`
    reusing `_count` with `BrokerExecutionRow.book == book`; value adds only while `value_exposure().active`);
    `atr14 = atr14_series(high, low, close).iloc[-1]` over `load_bars(sym, limit=30)` (fewer than 15 bars → None).
  - Gate (`risk_engine.py:522-545`) and generator (`cash_secured_put.py:325-345`): call `stacking_detail(...,
    net_liq=account.net_liquidation)` and use its reason name where `"stacking_block"` / `"stacking_halve"` are used
    today; the "off" path records the same name in `limits_would` / `would_limits` (`stacking_record`). Add the two
    reason names to `_evaluation.py` and the formatters' reason text ("the account already holds this name across its
    books, more than 2 ATR under its basis").
- [ ] **Step 4: Run** `python -m pytest -q tests/test_envelope_r7.py tests/test_tech_cap_stacking.py tests/test_envelope_rules_backtest.py` → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(envelope): R11 stacking across books, underwater by 2 ATR"`.

### Task 10: Large slots count every book

**Files:** Modify `src/engine/risk_engine.py:330-337`, `src/strategies/cash_secured_put.py:177-194`; test
`tests/test_large_slots_books.py` (create).

- [ ] **Step 1: Write the failing tests:** `test_les_shares_take_a_large_slot`: caps with `max_large_positions=2`,
  two names already large in `positions`, `les_exposure` monkeypatched to `{"TQQQ": <above the large threshold>}` → a
  new third name's put large enough to need a slot is refused `large_position_slot_full`; without the LES holding it
  passes. `test_the_generator_and_the_gate_agree`: the CSP generator sizes the same case to 0.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement:** at both sites, `extra = dict(vx.by_name)`; `lx = les_exposure()`; `if lx.readable: for s, v
  in lx.by_name.items(): extra[s] = extra.get(s, 0.0) + v`; pass `extra_exposure=extra`. (`leverage_of` already weights
  a leveraged name.)
- [ ] **Step 4: Run** → PASS; the full suite green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(engine): large slots count the LES book's shares"`.

---

## Section C: Attribution and the scoreboard (Tasks 11-15) · model: sonnet (effort high; Task 15 with da-vinci)

**Reads:** Rulings R-C1 to R-C6, code facts F8, F10; Mastermind §6A P1, P3 a, P4 a, §8.5 (the summary Plan B reads);
the Run 1 record §3, §5, §6.2, §8 (N2, N3, N4), §9 (HIMS); `docs/runs/run-1/evidence/data/{broker_executions,fills,campaigns,nlv_journal,fx_rates_sgd,benchmark_closes}.csv`;
`src/storage/wheel_shares.py`; `src/reporting/{pnl,account_value}.py`; `src/research/ingest/jobs.py`;
`src/research/store/models.py`; `src/common/value_inputs.py` (the research.db read pattern);
`src/orchestrator/eod_report.py:332-490`; `src/notify/formatters.py` (`format_account`, the EOD message);
`web/features/home/AccountHero.tsx`; `DESIGN.md`.

**Entry checks:**

- [ ] **C1.** Section B's exit holds; the gate is green; record the counts.
- [ ] **C2.** `ls docs/runs/run-1/evidence/data/broker_executions.csv docs/runs/run-1/evidence/data/fills.csv docs/runs/run-1/evidence/data/benchmark_closes.csv` lists three files.
- [ ] **C3.** Nothing exists: `ls src/reporting/scoreboard.py src/storage/share_origin.py src/common/benchmark_view.py 2>&1 | grep -c "No such"` prints 3.
- [ ] **C4.** `grep -n "def test_the_trading_path_never_imports_reporting" tests/test_web_fence.py` prints a line.

**Section exit:** five commits; pytest = Section B exit + about 30; vitest + ~6; G1-G4 pass.

### Task 11: Share origin

**Files:** Create `src/storage/share_origin.py`, `tests/test_share_origin.py`, `tests/fixtures/run1_executions.py` (a
loader that inserts the evidence CSV rows into a test DB); modify `tests/test_regime_fence.py`.

**Interfaces:**
- Produces: `Lot(symbol: str, origin: Origin, qty: float, cost: float, opened_at: datetime)` with
  `Origin = Literal["wheel", "manual", "value", "les", "hedge"]`;
  `open_lots(symbols: list[str] | None = None, *, as_of: datetime | None = None) -> dict[str, list[Lot]]`;
  `shares_by_origin(symbols=None) -> dict[str, dict[Origin, float]]`;
  `option_book(row: BrokerExecutionRow, wheel_contracts: set[tuple[str, str, float, date]]) -> str` (the R-C1 option
  rule); `stock_flows(since: datetime, until: datetime) -> list[OriginFlow]` with
  `OriginFlow(symbol, origin, qty, cash, at)` (signed qty; cash = proceeds + commission, the ledger's signs) for the
  scoreboard. Read-only (`session_scope` reads only); deterministic tier.

- [ ] **Step 1: Write the failing tests** (load the evidence rows through the fixture loader). `fills.csv` carries no
  contract, so the loader also creates, for every non-superseded `A;C` **put** row in `broker_executions.csv`, one wheel
  `CandidateRow` (that underlying, right, strike, expiry) and one SELL `FillRow` for it: the Run 1 record §5 lists every
  one of those assignments as the wheel's (MARA included, R-C1):
  - `test_the_oct_26_googl_assignment_is_wheel`: after rows 209-212, GOOGL's open lots are 200 shares `wheel` (cost
    $350 and $345); the Flex twins 219-222 (superseded) add nothing.
  - `test_a_buy_with_no_ref_is_manual`: an Oct 7 NVDA buy of 500 with no `order_ref` → `manual`.
  - `test_the_hims_long_put_exercise_reduces_lots_fifo_and_assignments_are_wheel`: the HIMS rows of Oct 30 - Nov 6
    (the `Ex` sell of 1,000 at $28 and the 3,000 assigned at $28) → net 2,000 `wheel`.
  - `test_the_run_1_liquidation_splits_by_origin`: replaying every evidence execution through 2026-11-18 18:54Z leaves
    no open lot, and the liquidation's sold shares split as: wheel = GOOGL 200, HIMS 2,000, PLTR 300, NVDA 300, MARA
    1,000 (R-C1: MARA's put was a system fill); manual = AMD 300, BAC 1,000, GOOGL 300, NVDA 500, SOXL 500.
  - `test_a_value_or_les_ref_keeps_its_book_and_a_manual_ref_is_manual`: synthetic rows with `order_ref` `value:7`,
    `les:3`, `manual:12` → those origins.
  - `test_a_tws_sell_takes_wheel_and_manual_fifo_but_never_value`: value 100 + manual 100 + wheel 100, an untagged sell
    of 150 → value 100 left, the other 150 taken oldest first.
  - `test_option_book_reclaims_a_manual_tagged_wheel_option`: a `manual`-tagged option row whose contract and trade
    date match a wheel fill → `"wheel"`; a TWS option with no matching fill → `"manual"`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** R-C1 exactly. The assignment test: the stock row's `codes` split on `;` contains `"A"`, and
  a non-superseded OPT row on the same underlying at the same `trade_time` with `"A"` in its codes, `right == "P"`, whose
  (underlying, right, strike, expiry) is in the wheel's contract set (from `FillRow` joined to `CandidateRow`, SELL
  fills) → `wheel`; the same with `right == "C"` is a call assignment (a sell, wheel lots first). Splits from
  `BrokerCorporateActionRow` scale lots as `wheel_shares._count` does (reuse `split_ratio`). Add the module to
  `tests/test_regime_fence.py`'s deterministic list.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(attribution): share origin from the assignment code and the ref"`.

### Task 12: Benchmark closes

**Files:** Create `src/research/ingest/benchmarks.py`, `src/common/benchmark_view.py`, `tests/test_benchmark_closes.py`;
modify `src/research/store/models.py` (`BenchmarkCloseRow`), `src/research/ingest/jobs.py` (the job),
`src/data/yfinance_backend.py` + the bulk-price provider protocol (an `adjusted_closes(symbols, period)` method via
`src/data/factory.py`), `config/examples/settings.yaml` (`research.benchmarks: [SPY, QQQ, JEPI, JEPQ, XYLD, QYLD]`,
`research.benchmark_hour_et: 18`), `src/common/config.py`.

**Interfaces:**
- Produces: `benchmark_view.adjusted_closes(symbols: list[str], start: date, end: date) -> dict[str, dict[date, float]]`
  (`mode=ro`, plain SQL, imports only `src.common.config` and the standard library; empty dict on an unreadable file).

- [ ] **Step 1: Write the failing tests:** `test_the_job_upserts_adjusted_closes` (provider stubbed: two symbols, three
  days; a second run overwrites, never duplicates; an empty frame writes nothing and deletes nothing);
  `test_the_view_reads_read_only` (`benchmark_view` on a tmp research DB returns the rows; on a missing file returns
  `{}`); `test_the_view_imports_nothing_from_src_but_config` (an `ast` walk, as `tests/test_hedge_fence.py` does for
  `hedge_view`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `BenchmarkCloseRow` (`benchmark_closes`: `symbol`, `obs_date`, `adj_close`, `close`,
  `source`; unique `(symbol, obs_date)`). `refresh_benchmarks()` fetches period `"2y"` on the first run for a symbol,
  `"1mo"` after. The job runs nightly at `research.benchmark_hour_et` through `run_job("benchmarks", ...)`. Seed note:
  `docs/runs/run-1/evidence/data/benchmark_closes.csv` is a test fixture only; the live table fills from the provider.
- [ ] **Step 4: Run** → PASS; `python -m py_compile scripts/run_research_worker.py`.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(research): nightly adjusted closes for the benchmarks"`.

### Task 13: The scoreboard

**Files:** Create `src/reporting/scoreboard.py`, `src/storage/stabilisation.py` (the `mandate_days` part),
`tests/test_scoreboard.py`; modify `src/storage/models.py` (`MandateDayRow`), `src/orchestrator/eod_report.py` (store
today's mandate state), `config/examples/settings.yaml` (`scoreboard:` block), `src/common/config.py`
(`ScoreboardCfg`).

**Interfaces:**
- Consumes: `run_boundary`, `share_origin.stock_flows/open_lots`, `benchmark_view.adjusted_closes`,
  `src.analytics.black_scholes`, `src/reporting/pnl.py` legs.
- Produces (all pure over plain inputs, plus one `build_scoreboard(today) -> Scoreboard` that reads):
  - `UsdPoint(day: date, nlv_usd: float, flow_usd: float, source: Literal["snapshot", "journal"])`;
    `usd_series(start: date, end: date) -> tuple[list[UsdPoint], list[str]]` (the series and its `gaps`, R-C3);
  - `twr(points) -> list[tuple[date, float]]` (daily returns, flows removed);
  - `benchmark_returns(closes, days) -> list[tuple[date, float]]` (50/50 SPY/QQQ, monthly rebalanced on the first
    session of each month);
  - `ols_beta(acct: list[float], bench: list[float]) -> float | None` (None under 2 points or zero variance);
  - `drawdown(returns) -> float` (current, from the series' own high, percent);
  - `mandate_state(acct_returns, bench_returns, cfg) -> MandateState` with
    `MandateState(state: Literal["in", "breach", "unmeasured"], leg: Literal["beta", "drawdown"] | None, beta: float | None, beta_window: int | None, dd_account: float | None, dd_benchmark: float | None)` (R-C4);
  - `legs_excess(acct, bench) -> dict[Literal["up", "calm", "down"], float]`;
  - `put_write(vix: dict[date, float], vxn: dict[date, float], spy: dict[date, float], qqq: dict[date, float], start: date, end: date, *, profit_take: float) -> list[tuple[date, float]]` (R-C5; returns the diagnostic's value index, label `[M]`);
  - `pnl_by_book(since, until) -> dict[str, float]` (wheel, manual, spreads, les, hedge, value: stock by origin flows
    plus marks at the latest snapshot; options by `share_origin.option_book`; spreads from `src/api/spreads_db.py`'s
    read pattern is **not** importable here, so read `data/spreads.db` through `src/common/spreads_view.py`);
  - `Scoreboard` (frozen dataclass): `run`, `start`, `today`, `nlv_usd`, `return_pct`, `bench_return_pct`,
    `excess_pct`, `drawdown_pct`, `bench_drawdown_pct`, `mandate: MandateState`, `beta20`, `beta60`, `by_book`,
    `legs`, `put_write_pct`, `funds: dict[str, float | None]` (JEPI, JEPQ, XYLD, QYLD returns over the run),
    `run1_line: str | None` (§8.5 item 3, from `boundary_for(1)` and the Run 1 record figures:
    `"Run 1 (Jun 22 – Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark −6.5%; see docs/runs/run-1"`,
    computed from the series when both boundaries exist), `gaps: list[str]`;
  - storage: `stabilisation.save_mandate_day(day, state: MandateState)`, `mandate_days(since: date) -> list[tuple[date, str]]`.

- [ ] **Step 1: Write the failing tests** `tests/test_scoreboard.py` (pure functions on literal inputs; one DB test):
  - `test_sgd_era_rows_are_converted_and_unconverted_ones_are_gaps`: journal rows 2026-10-07 (SGD 1,046,465, fx
    0.78125) and 2026-10-09 (USD 786,836); an SGD row with no rate → dropped, its date in `gaps`.
  - `test_twr_removes_a_deposit`: 100 → 110 with a +10 deposit that day → return 0.0.
  - `test_the_benchmark_rebalances_monthly`: SPY +10%, QQQ 0% in month 1, both 0% in month 2 → the month-2 weights are
    50/50 again (the index after month 2 equals after month 1).
  - `test_beta_and_drawdown_known_values`: account returns = 2 × benchmark → beta 2.0; a 10% fall from a high → 10.0.
  - `test_mandate_state_legs`: 25 sessions, account = 1.2 × benchmark → `breach`, leg `beta`, `beta_window` 20; 15
    sessions → beta not measured, `in` unless drawdown breaches; `dd_account` 5.0, `dd_benchmark` 3.0 → breach
    (5.0 > 1.1 × 3.0 + 1.0); `dd_account` 4.2 → in.
  - `test_put_write_flat_market_earns_the_premium`: constant SPY/QQQ and VIX = VXN = 20 for 70 days → index rises
    by roughly two premiums (> 0, < 4%).
  - `test_the_run_1_line_reproduces_the_record`: boundaries run 1 (2026-06-22 20:00Z, $787,576) and run 2
    (2026-11-18 18:53:54Z, $588,867), `benchmark_closes.csv` (SPY and QQQ columns) as the closes → the Run 1 line
    reads −25.2% (±0.1) against the 50/50 benchmark −6.5% (±0.2) (Run 1 record front matter: −25.23 and −6.45;
    Run 1 booked no deposit or withdrawal, so its return is the boundary NLV ratio).
  - `test_manual_pnl_never_reaches_the_system_figure`: by-book with a manual loss → `by_book["manual"]` carries it and
    a `system` total (`wheel + spreads + les + hedge + value`) excludes it.
  - `test_eod_stores_the_mandate_state_once_a_day` (DB): two EOD calls the same day → one `mandate_days` row.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** to the interfaces and R-C3 to R-C6. Config `scoreboard:` keys `beta_long_sessions: 60`,
  `beta_short_sessions: 20`, `beta_max: 1.0`, `dd_multiple: 1.1`, `dd_abs_tolerance_pts: 1.0`, `leg_window_sessions: 20`,
  `leg_band_pct: 3.0`, `put_write_dte: 35`, `put_write_delta: 0.25`. The EOD stores today's state after the journal is
  written (`build_scoreboard(today)` in a try; failure logs and stores nothing). `MandateDayRow` (`mandate_days`:
  `day` unique, `state`, `leg`, `payload` JSON).
- [ ] **Step 4: Run** → PASS; `tests/test_web_fence.py` green (no writes in `src/reporting/`, no `src.claude`).
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(reporting): the R6 scoreboard and the daily mandate state"`.

### Task 14: The headline, the protection-status line, `GET /scoreboard`

**Files:** Modify `src/notify/formatters.py` (`format_scoreboard_lines`, `format_protection_status`, `format_account`,
the EOD message builder), `src/orchestrator/eod_report.py` (`_send_eod_telegram`), `src/notify/approval_service.py`
(`handle_account_command`), `src/storage/envelope_switches.py` (`last_fired`); create `src/api/routers/scoreboard.py`,
`src/api/models/scoreboard.py`, `tests/test_scoreboard_lines.py`, `tests/test_api_scoreboard.py`.

**Interfaces:**
- Produces: `format_scoreboard_lines(sb: Scoreboard) -> list[str]`; `ProtectionStatus(name: str, value: str, changed_at: datetime | None, last_fired: date | None)`;
  `protection_statuses() -> list[ProtectionStatus]` (in `src/storage/envelope_switches.py`, deterministic, reads only);
  `format_protection_status(items) -> str`; `GET /scoreboard` → `ScoreboardOut` (every `Scoreboard` field plus
  `protections: list[ProtectionStatusOut]`).

- [ ] **Step 1: Write the failing tests:**
  - `test_the_headline_leads_with_return_drawdown_mandate`: the first three lines are
    `"NLV +1.2% vs 50/50 +0.8% (excess +0.4 pts)"`, `"Drawdown 0.6% (benchmark 0.4%)"`,
    `"Mandate: in (beta 0.62 over 20 sessions)"`; a breach reads `"Mandate: BREACH (drawdown 5.0% vs 1.1 x 3.0% + 1.0)"`.
  - `test_premium_is_secondary_and_labelled`: the EOD message contains `"premium booked (assignments book zero)"` after
    the scoreboard lines, never before.
  - `test_protection_status_lists_every_protection`: names in order — envelope enforce, slow breaker, stacking rule,
    group cap, leveraged sleeve, repair proposals, hedge bridge, LES — each `on` / `record` / `off` (the slow breaker
    reads its threshold as on, e.g. `on (15%)`), the date it last changed (the switch record's `set_at`) and the date it
    last fired: `shock_budget`/`gross_budget`/`s20_budget` in `risk_verdict_daily` or `risk_verdicts` (envelope),
    the trip record (slow breaker), `stacking_*` reasons (stacking), `tech_linked_cap` (group cap),
    `leveraged_*`/`sleeve_*` (sleeve), the newest `repair_proposals` row (repair), the newest `hedge_orders` row through
    `hedge_view` (bridge), the newest `les_signals` entry (LES); `never` when none.
  - `test_api_scoreboard_reads_only` (the API test DB fixture): 200 with the fields; the API writes no table.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** The EOD message: the scoreboard lines first, then the protection-status line, then the
  existing sections; the old realised headline becomes `"premium booked (assignments book zero): $X"`. `/account`
  shows the same three headline lines and the protection line above the balances. The API router reads through
  `build_scoreboard` (read-only) and `protection_statuses`; register it in the API app; regenerate the OpenAPI files.
- [ ] **Step 4: Run** → PASS; `tests/test_openapi_current.py` green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(notify): the scoreboard headline and the protection-status line"`.

### Task 15: The web Home headline (da-vinci)

**Files:** Create `web/features/home/MandateCard.tsx` (+ `.test.tsx`), `web/features/home/ProtectionStrip.tsx`
(+ test); modify `web/features/home/HomePage.tsx`, `web/features/home/AccountHero.tsx`, `web/lib/api.ts` (the
`getScoreboard` call).

- [ ] **Step 1: Invoke the `da-vinci` skill** (it reads `DESIGN.md`); follow its direction for both components.
- [ ] **Step 2: Write the failing vitest tests:** `MandateCard` renders, in order, the NLV return against the 50/50, the
  drawdown, the mandate state (with the breached leg in the alert colour token), then the three market-leg excess
  figures and a "Run 1" footnote line when `run1_line` is present; a `null` beta reads "beta: not enough sessions".
  `ProtectionStrip` renders the eight protections with their state and "last fired" date, `never` in a muted token.
  `HomePage` shows `MandateCard` above `AccountHero`'s premium line, and the hero's realised figure is labelled
  "premium booked (assignments book zero)".
- [ ] **Step 3: Implement** to da-vinci's direction and the tests. No new colours outside `DESIGN.md` tokens.
- [ ] **Step 4: Run** the web gate and G4 → green.
- [ ] **Step 5: Commit.** `git commit -m "feat(web): the mandate card and the protection strip on Home"`.

---

## Section D: Liveness and gates (Tasks 16-20) · model: sonnet (effort xhigh)

**Reads:** Rulings R-D1 to R-D6, code facts F3, F12; Mastermind §6A P3, P5, P7, P8, §3 hard line 12; the Run 1 record
§9 (HIMS error 103) and `docs/runs/run-1/evidence/logs/03-hims-error-103-oct23.log`; `src/engine/risk_engine.py:137-200,
214-345, 660-700`; `src/engine/regime_limits.py:415-535`; `src/storage/envelope_switches.py`;
`src/orchestrator/repair_cards.py`; `src/storage/repair_proposals.py`; `src/notify/approval_service.py:390-530,
1978-2100, 2455-2480`; `src/execution/approval.py:480-510`; `src/orchestrator/scan.py:1470-1490`;
`src/execution/reconciliation.py:472-500`; `src/common/hedge_view.py`; `src/common/spreads_view.py`.

**Entry checks:**

- [ ] **D1.** Section C's exit holds; the gate is green; record the counts.
- [ ] **D2.** Each prints a line: `grep -n "def _cumulative_reasons" src/engine/risk_engine.py`;
  `grep -n "def tech_cap_reason" src/engine/regime_limits.py`; `grep -n "def underwater_stacking" src/engine/regime_limits.py`;
  `grep -n "def save_mandate_day" src/storage/stabilisation.py`; `grep -n "await reconcile_external_closes(ib_exec, bot, chat_id)" src/notify/approval_service.py`.
- [ ] **D3.** Nothing exists: `ls src/engine/canaries.py src/engine/stabilisation.py src/execution/position_audit.py src/storage/escalation.py config/activation_ledger.yaml 2>&1 | grep -c "No such"` prints 5.

**Section exit:** five commits; pytest = Section C exit + about 40; G1-G3 pass.

### Task 16: Gate canaries

**Files:** Create `src/engine/canaries.py`, `tests/test_canaries.py`; modify `src/storage/stabilisation.py`
(`canary_days`), `src/storage/models.py` (`CanaryDayRow`), `src/orchestrator/eod_report.py`,
`tests/test_regime_fence.py`.

**Interfaces:**
- Produces: `CanaryResult(name: str, outcome: Literal["pass", "fail", "off", "unmeasured"], expected: tuple[str, ...], got: tuple[str, ...])`;
  `run_canaries(account: AccountSnapshot, positions: list[PositionSnapshot], envelope: tuple[EnvelopeRoom, ShockInputs] | None, sizing: SizingContext | None) -> list[CanaryResult]`
  (pure: no I/O beyond config and switch reads); `session_outcome(results) -> Literal["pass", "fail"]` (R-D2);
  `stabilisation.save_canary_day(day, results)`, `canary_days(since: date) -> list[tuple[date, str]]`.
  Task 21 adds the `discretionary_budget` canary.

- [ ] **Step 1: Write the failing tests** `tests/test_canaries.py` (a flat book, NLV $600k, stored-IV inputs built with
  `shock_inputs.build_inputs(..., beta_map=..., ivs=...)` so no price history is read):
  - `test_every_canary_rejects_on_a_flat_book`: switches `stacking_rule=on`, `tech_cap=on`; every result is `pass`
    and `session_outcome(...) == "pass"`; the names are exactly `s10, uew, s20, per_name, group_cap, stacking,
    underwater, sleeve`.
  - `test_a_switch_off_reads_off_not_fail`: `tech_cap=off` → `group_cap` is `off`; `session_outcome` stays `pass`.
  - `test_a_loose_config_fails_its_canary`: monkeypatch `get_envelope_cfg().s20_limit_pct` to 99 → `s20` is `fail`
    (the synthetic line no longer breaches), `session_outcome == "fail"`.
  - `test_an_unmeasured_envelope_fails_closed`: `envelope=None` → `s10`, `uew`, `s20` are `unmeasured` and the session
    is `fail`.
  - `test_canaries_place_nothing`: a spy on `src.execution.stock_orders.execute_stock_order`, `ib.placeOrder` and
    `req_fresh_mkt_data` sees no call; no `approvals` or `orders` row is written.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** R-D1 and R-D2. Construction: the canary symbol is the first name of
  `effective_universe()["actively_wheeling"]` that is not leveraged, not a spreads or hedge underlying, with a spot in
  the inputs; the group-cap symbol the first such name in `regime.tech_linked`. Envelope canaries add one `BookLine`
  short put at 0.95 x spot, 30 DTE, IV 0.30, `qty = ceil(needed)` where `needed` makes the target measure exceed its
  limit by 1 point (S10, S20) or 0.05 (U_ew) by one-contract increments of `measure` (stop at 10,000 contracts → `fail`),
  and require the target reason in `envelope.admits(room, inputs, [line])`. Per-name: a card whose collateral is
  `caps.large_ticker_collateral + 1` through `_cumulative_reasons(cand, sector, caps, seed_budgets(positions, ...))` →
  `concentration_limit` or `large_position_slot_full`. Group cap: `tech_cap_reason(sizing, sym, tech_exposure=0.0,
  new_weighted=cap_pct / 100 * net_liq + 1.0, net_liq=net_liq, cap_pct=get_envelope_cfg().tech_cap_pct)` → `tech_linked_cap`. Stacking: `stacking_action(expiry, spot, shorts=[(spot * 1.1, expiry)], ...)`
  → `block`. Underwater: `underwater_stacking(shares=1000, held_usd=0.2 * nlv, spot=50, basis=60, atr14=1, ...)` with
  today's config → `block`. Sleeve: `per_trade_cap(sizing, <first name in sizing.leverage>, 10, None) == 0` while
  `sleeve_path(sizing, that name, None)[0] is None` (the `leveraged_sizing.csp_mode: drawdown_only` bar of 465ff29);
  with a sleeve path, `pass` when `sleeve_room_usd` is 0 or a `sleeve_*` reason is returned for a lot one unit over the
  room. `csp_mode: normal` makes it `fail`, which is the point. The EOD builds the stored-IV
  inputs and room as `src/orchestrator/repair_cards.py::build_and_store` does, with `envelope.room(..., may_start=False)`,
  runs the canaries, saves the day, and sends one alert (main chat) when the outcome is `fail`:
  `"Canary FAILED: <names> did not reject (<got>). The P7 gate stays shut for 10 sessions."` Add the module to the
  deterministic list.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(engine): daily gate canaries on today's book"`.

### Task 17: The activation ledger

**Files:** Create `config/activation_ledger.yaml`, `src/storage/activation.py`, `src/storage/process_starts.py`,
`scripts/activation.py`, `tests/test_activation.py`; modify `src/storage/models.py` (`ActivationSignalRow`),
`src/orchestrator/eod_report.py`, every `scripts/run_*.py` `main()` (one line), `tests/test_regime_fence.py`.

**Interfaces:**
- Produces: `process_starts.record_process_start(name: str) -> None` (system_settings `process_start:<name>` =
  `{"pid", "started_at", "head"}`, `head` from `git rev-parse HEAD` or null; never raises);
  `activation.evaluate(today: date, *, repo: Path) -> list[ActivationItem]` with
  `ActivationItem(id, title, target_date, status: Literal["present", "pending", "overdue", "blocked_stale", "unknown"], first_seen: date | None, detail: str)`;
  `activation.mark_manual(item_id: str, note: str)`.

- [ ] **Step 1: Write the committed ledger** `config/activation_ledger.yaml` (dates are the operator's to edit;
  `process` names the daemon whose code produces the signal):

```yaml
# The activation ledger (Mastermind spec §6A P3 c, e): each item is a control and the observable live signal that
# shows it works. "Merged" is not "active": an item is present only when its signal is seen. Detectors are a fixed
# set (src/storage/activation.py). Edit target dates here; a new detector is a code change.
items:
  - {id: envelope_on, title: "Envelope enforce on (paper)", target_date: 2026-11-21, detector: "switch_on:envelope_enforce", process: approval_service}
  - {id: glide_started, title: "Glide record written from the run boundary", target_date: 2026-11-24, detector: glide_record, process: approval_service}
  - {id: first_s10_reject, title: "First S10-reasoned reject", target_date: 2026-12-19, detector: "first_reason:shock_budget|s20_budget", process: approval_service}
  - {id: stacking_live, title: "Stacking rule on and first stacking reject", target_date: 2026-12-19, detector: "first_reason:stacking_block|stacking_halve|stacking_underwater_block|stacking_underwater_halve", process: approval_service}
  - {id: slow_breaker_on, title: "Slow breaker on", target_date: 2026-11-21, detector: "switch_on:slow_breaker", process: approval_service}
  - {id: canaries_clean_10, title: "10 consecutive clean canary sessions", target_date: 2026-12-05, detector: "canary_clean_streak:10", process: eod}
  - {id: mandate_posted_10, title: "Mandate state posted for 10 sessions (P1 done-when)", target_date: 2026-12-05, detector: "mandate_days:10", process: eod}
  - {id: gate_computed_10, title: "P7 gate computed for 10 sessions", target_date: 2026-12-05, detector: "stabilisation_days:10", process: eod}
  - {id: repair_answered, title: "First repair proposal answered", target_date: 2027-01-15, detector: repair_answered, process: approval_service}
  - {id: calibration_ruled, title: "max_risk_units_per_* re-derived and ruled (P3 d)", target_date: 2026-12-05, detector: manual, process: none}
```

- [ ] **Step 2: Write the failing tests** `tests/test_activation.py`: each detector on seeded rows (`switch_on`,
  `glide_record`, `first_reason` against `risk_verdict_daily` and `risk_verdicts`, `canary_clean_streak`,
  `mandate_days`, `stabilisation_days`, `repair_answered` = a `repair_proposals` row decided by a human, `manual` =
  `mark_manual`); `present` keeps its first-seen date in `activation_signals`; past the target and absent →
  `overdue`; `test_a_stale_process_blocks_its_items`: `process_start:approval_service` with a `head` whose
  `git diff --quiet <head> HEAD -- src config/examples` differs (a tmp git repo with two commits) → its items read
  `blocked_stale`; no git → `unknown`; `test_every_run_script_records_its_start`: each `scripts/run_*.py` contains
  `record_process_start(` (a text check; never import them).
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement** (R-D3). `ActivationSignalRow` (`activation_signals`: `item_id` unique, `first_seen`,
  `last_seen`, `detail`). The EOD evaluates the ledger after the canaries and the gate (Task 18) and appends one line to
  the EOD message: `"Activation: 6/10 present · overdue: first_s10_reject · stale: approval_service"`.
  `scripts/activation.py show` prints the table; `mark ID --note TEXT` records a manual item. In each `scripts/run_*.py`
  add `record_process_start("<label from scripts/start.py>")` as the first statement of `main()` (the EOD script uses
  `eod`), then `python -m py_compile scripts/run_*.py`. Add both new storage modules to the deterministic list.
- [ ] **Step 5: Run** → PASS.
- [ ] **Step 6: Gate and commit.** `git commit -m "feat(ops): the activation ledger and process start records"`.

### Task 18: The P7 stabilisation gate

**Files:** Create `src/engine/stabilisation.py`, `tests/test_stabilisation_gate.py`; modify
`src/storage/stabilisation.py` (`stabilisation_days`, `gate_open`), `src/storage/models.py` (`StabilisationDayRow`),
`src/storage/envelope_switches.py` (`set_switch`, `apply_reports`), `src/orchestrator/eod_report.py`,
`scripts/envelope.py` (`gate` subcommand), `tests/test_regime_fence.py`, `tests/test_envelope_switches.py`.

**Interfaces:**
- Produces: `GateInputs`, `GateState`, `gate_state(inp) -> GateState` (pure, below); `stabilisation.save_gate_day(day,
  state, inputs)`; `stabilisation.gate_open(today: date | None = None) -> bool` (R-D4); `GATED_SWITCH_VALUES:
  dict[str, frozenset[str]] = {"leveraged_entry": {"on"}, "leveraged_sleeve": {"on"}, "spreads_paper": {"on"},
  "index_1x": {"on"}}` in `envelope_switches`. Plan B reads `gate_open()` for HP.

- [ ] **Step 1: Write the failing tests** `tests/test_stabilisation_gate.py` (pure part, copy):

```python
"""Run 2 foundations Task 18: the P7 gate rule (pure)."""

from __future__ import annotations

from src.engine.stabilisation import GateInputs, gate_state

CLEAN = ["pass"] * 10


def test_the_gate_opens_only_when_every_condition_is_clear() -> None:
    ok = GateInputs("on", False, [False] * 30, ["in"] * 20, CLEAN)
    assert gate_state(ok).open and gate_state(ok).reasons == ()
    assert gate_state(GateInputs("record", False, [], [], CLEAN)).reasons[0] == "envelope_not_on"
    assert "envelope_not_on" in gate_state(GateInputs("on", True, [], [], CLEAN)).reasons


def test_more_than_five_sessions_over_l_of_t_shuts_it() -> None:
    five = GateInputs("on", False, [False] + [True] * 5, [], CLEAN)
    six = GateInputs("on", False, [False] + [True] * 6, [], CLEAN)
    broken = GateInputs("on", False, [True] * 6 + [False], [], CLEAN)
    assert gate_state(five).open and gate_state(broken).open
    assert gate_state(six).reasons == ("over_limit_streak",)


def test_a_breach_in_the_last_20_sessions_shuts_it_unmeasured_does_not() -> None:
    old = GateInputs("on", False, [], ["breach"] + ["in"] * 20, CLEAN)
    recent = GateInputs("on", False, [], ["in"] * 19 + ["breach"], CLEAN)
    unmeasured = GateInputs("on", False, [], ["unmeasured"] * 20, CLEAN)
    assert gate_state(old).open and gate_state(unmeasured).open
    assert gate_state(recent).reasons == ("mandate_breach",)


def test_canaries_need_ten_clean_sessions() -> None:
    assert gate_state(GateInputs("on", False, [], [], ["pass"] * 9)).reasons == (
        "canary_history_short",
    )
    failed = GateInputs("on", False, [], [], ["fail"] + ["pass"] * 9)
    aged = GateInputs("on", False, [], [], ["fail"] + ["pass"] * 10)
    assert gate_state(failed).reasons == ("canary_failed",) and gate_state(aged).open
```

  And (DB) in the same file: `test_the_gate_reads_shut_when_missing_or_stale` (no row → False; a row 5 days old →
  False; today's open row → True); `test_inputs_come_from_the_current_run` (only sessions on or after the current
  boundary's day count; `over_limit` = per ET day, the last `live` `envelope_snapshots` row with `measured` true,
  `s10 > s10_limit`, from the glide's start date); and in `tests/test_envelope_switches.py`:
  `test_a_shut_gate_refuses_risk_adding_switches` (`set_switch("leveraged_entry", "on", source="cli")` raises
  `ValueError` naming the gate's reasons; `"record"` and `"off"` pass; `stacking_rule=on` passes) and
  `test_apply_reports_respects_the_gate` (a PASS report for `spreads_paper` while shut leaves it off and returns a
  message saying why).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `src/engine/stabilisation.py` (copy):

```python
"""The P7 stabilisation gate, the pure rule (Mastermind spec §6A P7, rulings R9, D22, D29).

The gate is shut while any of these holds (each a reason code):

* ``envelope_not_on``: ``envelope_enforce`` does not read ``on``, or the process is live;
* ``over_limit_streak``: S10_gross above L(t) on more than 5 consecutive measured sessions;
* ``mandate_breach``: a ``breach`` mandate state on any of the last 20 sessions;
* ``canary_failed``: a canary set that did not reject on any of the last 10 sessions;
* ``canary_history_short``: fewer than 10 canary sessions in the current run (P9: the gate opens
  only after 10 clean canary sessions).

Deterministic tier: pure, no I/O. ``src/storage/stabilisation.py`` gathers the inputs and stores
one row per session.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

MandateState = Literal["in", "breach", "unmeasured"]
CanaryDay = Literal["pass", "fail"]

OVER_LIMIT_SESSIONS = 5
MANDATE_SESSIONS = 20
CANARY_SESSIONS = 10


@dataclass(frozen=True, slots=True)
class GateInputs:
    enforce: str
    is_live: bool
    over_limit: Sequence[bool]  # per measured session since the glide started, oldest first
    mandate: Sequence[MandateState]  # per session of the current run, oldest first
    canaries: Sequence[CanaryDay]  # per session of the current run, oldest first


@dataclass(frozen=True, slots=True)
class GateState:
    open: bool
    reasons: tuple[str, ...]


def _trailing_true(flags: Sequence[bool]) -> int:
    n = 0
    for f in reversed(flags):
        if not f:
            break
        n += 1
    return n


def gate_state(inp: GateInputs) -> GateState:
    reasons: list[str] = []
    if inp.is_live or inp.enforce != "on":
        reasons.append("envelope_not_on")
    if _trailing_true(inp.over_limit) > OVER_LIMIT_SESSIONS:
        reasons.append("over_limit_streak")
    if "breach" in list(inp.mandate)[-MANDATE_SESSIONS:]:
        reasons.append("mandate_breach")
    recent = list(inp.canaries)[-CANARY_SESSIONS:]
    if "fail" in recent:
        reasons.append("canary_failed")
    if len(recent) < CANARY_SESSIONS:
        reasons.append("canary_history_short")
    return GateState(open=not reasons, reasons=tuple(reasons))
```

  `StabilisationDayRow` (`stabilisation_days`: `day` unique, `open` Boolean, `reasons` JSON, `inputs` JSON).
  `set_switch`: when `value in GATED_SWITCH_VALUES.get(name, ())` and not `gate_open()`, raise
  `ValueError("the P7 stabilisation gate is shut (<reasons>): <name>=<value> waits for it (hard line 12)")`;
  `apply_reports` catches it and reports the refusal. The EOD computes the gate after the canaries and the mandate
  state, saves the day, and adds a line `"P7 gate: shut (canary_history_short)"` / `"P7 gate: open"`. `scripts.envelope
  gate` prints the last 20 rows. Add `src/engine/stabilisation.py` to the deterministic list.
- [ ] **Step 4: Run** → PASS; G3 green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(engine): the P7 stabilisation gate, computed daily, guarding risk-adding switches"`.

### Task 19: P5(b) escalation at 15%

**Files:** Create `src/storage/escalation.py`, `tests/test_escalation.py`; modify `src/common/config.py`
(`RiskEnvelopeCfg.escalation_pct`), `config/examples/risk_limits.yaml`, `src/execution/circuit_breakers.py`
(`evaluate_escalation`), `src/execution/approval.py:498` and `src/orchestrator/scan.py:1480` (call it beside
`evaluate_slow_breaker`), `src/orchestrator/eod_report.py` (call it; post must-answer cards),
`src/engine/risk_engine.py` (pass-1 reason), `src/strategies/cash_secured_put.py` (the same refusal, early),
`src/orchestrator/repair_cards.py` and `src/notify/sender.py` (must-answer card), `src/notify/approval_service.py`
(`/hold`), `src/storage/repair_proposals.py` (`hold_reason`), `src/notify/formatters.py`.

**Interfaces:**
- Produces: `escalation.state() -> dict | None`; `escalation.is_active() -> bool` (False in live and on an unreadable
  row? **No: an unreadable row reads active**, fail closed, as the slow breaker does); `circuit_breakers.escalation_drawdown(nlv: float) -> float | None`;
  `circuit_breakers.evaluate_escalation(nlv: float) -> str | None` (the notice when it changes state); reason
  `"escalation_csp_stop"`; `repair_proposals.hold(proposal_id: int, *, by: str, reason: str) -> bool`.

- [ ] **Step 1: Write the failing tests** `tests/test_escalation.py`:
  - `test_drawdown_on_the_slow_window_net_of_flows`: snapshots high $600k after `reset_at`, NLV $500k, a $20k
    withdrawal after the high → drawdown (600 − (500 + 20)) / 600 = 13.3% (not 16.7%).
  - `test_activates_at_15_and_clears_below`: 15.0% → active, notice "Escalation ON ..."; next call at 14.9% → inactive,
    notice "Escalation off ..."; a repeat at the same state returns None.
  - `test_the_gate_stops_a_csp_while_over_l_of_t`: active, room `s10_gross 16 > s10_limit 15` → the CSP's reasons
    include `escalation_csp_stop`; room `14 <= 15` → not; `envelope=None` → included (fail closed); a covered call or a
    roll → never.
  - `test_live_never_escalates`: `is_live` → `evaluate_escalation` returns None and the gate adds nothing.
  - `test_hold_needs_a_reason`: `/hold 7` with no text replies with the usage and records nothing; `/hold 7 waiting for
    earnings` sets the proposal `held` with the reason and `decided_by="telegram"`.
  - `test_must_answer_cards_repost_daily`: two EOD runs on consecutive sessions while active → each posts every
    still-pending proposal, marked "Must answer: escalation at X%".
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** R-D5. State key `escalation_state`: `{"active": bool, "since", "drawdown_pct", "high",
  "nlv"}`. Net flows since the high's day: `broker_cash_events` `deposit` (+) / `withdrawal` (−) on or after that ET day,
  added back to NLV. The pass-1 check sits with the other opening-only checks (CSP, not a roll):

```python
        if is_csp and not is_roll and escalation_active:
            room_ok = (
                envelope is not None
                and envelope[0].measured
                and envelope[0].s10_gross <= envelope[0].s10_limit + 1e-9
            )
            if not room_ok:
                reasons.append("escalation_csp_stop")
```

  with `escalation_active = (not get_config().is_live) and escalation.is_active()` read once per call. Register
  `CommandHandler("hold", handle_hold_command)`; the card button "Hold" replies "Send /hold <id> <your reason>".
  Formatter text for the reason: "a 15% drawdown on the slow window: no new put until S10 is back under L(t)".
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(breakers): P5(b) escalation at a 15% drawdown, must-answer repair cards"`.

### Task 20: The unintended-position alarm

**Files:** Create `src/execution/position_audit.py`, `tests/test_position_audit.py`; modify
`src/notify/approval_service.py` (after step 1b), `src/orchestrator/eod_report.py`, `tests/test_regime_fence.py`.

**Interfaces:**
- Produces: `BrokerLine`, `Explained`, `Incident`, `audit(lines, explained) -> list[Incident]` (pure, below);
  `async run_position_audit(ib: IB, bot, chat_id) -> list[Incident]` (builds the lines from `ib.positions()` converted
  with every book included, the wheel's open shorts from `fills` net of buy-backs per contract via the
  `reconciliation._net_short_qty` pattern, `hedge_view` open legs, `spreads_view` open legs; sends each new incident
  once per ET day per `(kind, key)`).

- [ ] **Step 1: Write the failing tests** `tests/test_position_audit.py` (pure part, copy; the wiring tests follow):

```python
"""Run 2 foundations Task 20: the P8 alarm rule (pure) and its replay of Oct 23."""

from __future__ import annotations

from datetime import date

from src.execution.position_audit import BrokerLine, Explained, audit

OCT30, NOV6 = date(2026, 10, 30), date(2026, 11, 6)


def test_the_oct_23_hims_sequence_raises_the_alarm() -> None:
    # The account after the duplicate (Run 1 record §9): +10 long Oct 30 28P, 20 short Nov 6 28P,
    # while the wheel's own fills explain 10 short Nov 6 28P and no Oct 30 position.
    lines = [
        BrokerLine("HIMS", "OPT", 10, "P", 28.0, OCT30),
        BrokerLine("HIMS", "OPT", -20, "P", 28.0, NOV6),
    ]
    explained = Explained(wheel_short={("HIMS", "P", 28.0, NOV6): 10.0})
    kinds = sorted(i.kind for i in audit(lines, explained))
    assert kinds == ["long_option_unexplained", "size_unexplained"]


def test_hedge_and_spreads_legs_explain_their_longs_and_short_stock_alarms() -> None:
    xnd = ("XND", "P", 300.0, NOV6)
    spy = ("SPY", "P", 580.0, NOV6)
    lines = [
        BrokerLine("XND", "OPT", 2, "P", 300.0, NOV6),
        BrokerLine("SPY", "OPT", 1, "P", 580.0, NOV6),
        BrokerLine("AMD", "STK", -100),
        BrokerLine("NVDA", "STK", 500),
    ]
    out = audit(lines, Explained(spreads={spy: 1.0}, hedge_long={xnd: 2.0}))
    assert [(i.kind, i.symbol) for i in out] == [("short_stock", "AMD")]
```

  Wiring tests: `test_the_replay_alarms_before_expiry` (seed `fills`/`candidates` from the Oct 23 HIMS rows — orders 159
  partial 3 and 160 filled 10, the buy-backs of Oct 30 — and a fake `ib.positions()` returning the post-15:34Z book →
  one message containing `+10 HIMS 2026-10-30 28P` is sent, dated 2026-10-23, a week before the Oct 30 expiry);
  `test_an_incident_is_sent_once_a_day`; `test_the_audit_never_raises` (a broken `hedge_view` → logs, no message, no
  exception).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `src/execution/position_audit.py` (copy, then add `run_position_audit` below it):

```python
"""The unintended-position alarm, the pure rule (Mastermind spec §6A P8, lesson L10).

After each intraday cycle the broker's positions are compared with what the books explain:

* ``long_option_unexplained``: a long option no book holds (the hedge book's legs and the spreads
  book's long wings explain theirs);
* ``short_stock``: any negative share count;
* ``size_unexplained``: a short option larger than the wheel's open shorts plus the spreads book's
  on that contract.

Pure: the caller (``run_position_audit``) builds ``Explained`` from ``fills``/``orders``, the hedge
view and the spreads view, and sends each new incident once per ET day.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

ContractKey = tuple[str, str, float, date]  # (underlying, "P"/"C", strike, expiry)
IncidentKind = Literal["long_option_unexplained", "short_stock", "size_unexplained"]


@dataclass(frozen=True, slots=True)
class BrokerLine:
    symbol: str
    sec_type: str  # "STK" or "OPT"
    qty: float  # signed: contracts or shares
    right: str | None = None
    strike: float | None = None
    expiry: date | None = None

    def key(self) -> ContractKey | None:
        if (
            self.sec_type != "OPT"
            or self.right is None
            or self.strike is None
            or self.expiry is None
        ):
            return None
        return (
            self.symbol.upper(),
            self.right.upper()[0],
            round(float(self.strike), 4),
            self.expiry,
        )


@dataclass(frozen=True, slots=True)
class Explained:
    wheel_short: Mapping[ContractKey, float] = field(default_factory=dict)  # open contracts, >= 0
    spreads: Mapping[ContractKey, float] = field(default_factory=dict)  # signed contracts
    hedge_long: Mapping[ContractKey, float] = field(default_factory=dict)  # long contracts, >= 0


@dataclass(frozen=True, slots=True)
class Incident:
    kind: IncidentKind
    symbol: str
    detail: str
    key: ContractKey | None = None


def audit(lines: list[BrokerLine], explained: Explained) -> list[Incident]:
    out: list[Incident] = []
    for ln in lines:
        if not ln.qty:
            continue
        if ln.sec_type == "STK":
            if ln.qty < 0:
                out.append(Incident("short_stock", ln.symbol.upper(), f"{ln.qty:g} shares"))
            continue
        key = ln.key()
        if key is None:
            continue
        spread = explained.spreads.get(key, 0.0)
        if ln.qty > 0:
            covered = max(0.0, spread) + explained.hedge_long.get(key, 0.0)
            if ln.qty > covered + 1e-9:
                out.append(
                    Incident(
                        "long_option_unexplained",
                        key[0],
                        f"+{ln.qty:g} {key[0]} {key[3]} {key[2]:g}{key[1]}; books explain {covered:g}",
                        key,
                    )
                )
        else:
            covered = explained.wheel_short.get(key, 0.0) + max(0.0, -spread)
            if -ln.qty > covered + 1e-9:
                out.append(
                    Incident(
                        "size_unexplained",
                        key[0],
                        f"{ln.qty:g} {key[0]} {key[3]} {key[2]:g}{key[1]}; books explain -{covered:g}",
                        key,
                    )
                )
    return out
```

  Wire `run_position_audit(ib_exec, bot, chat_id)` into the intraday loop right after `reconcile_external_closes`
  (same try block, its own except) and into the EOD after the positions are read. Message:
  `"⚠ Position the books do not explain: <detail>. Check TWS; nothing was changed."` Add the module to the deterministic
  list.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(execution): the unintended-position alarm, with the Oct 23 replay"`.

---

## Section E: The discretionary path (Tasks 21-23) · model: sonnet (effort high; Task 23 with da-vinci)

**Reads:** Rulings R-E1 to R-E3, code fact F8; Mastermind §6A P4 b-c; envelope spec §3.7 item 4 (E13);
`src/engine/risk_engine.py:1003-1090`; `src/execution/stock_orders.py`; `src/execution/repair_orders.py`;
`src/common/schemas.py:883-903`; `src/notify/approval_service.py:390-530`; `src/notify/command_drain.py`;
`src/api/commands.py`; `docs/web/commands.md`; `src/storage/share_origin.py` (Task 11); `src/engine/canaries.py`
(Task 16).

**Entry checks:**

- [ ] **E1.** Section D's exit holds; the gate is green; record the counts.
- [ ] **E2.** Each prints a line: `grep -n 'source: Literal\["repair", "les"\]' src/common/schemas.py`;
  `grep -n 'STOCK_REF_PREFIXES = ("repair:", "les:")' src/execution/stock_orders.py`;
  `grep -n "def shares_by_origin" src/storage/share_origin.py`; `grep -n "def run_canaries" src/engine/canaries.py`.
- [ ] **E3.** `grep -rn "discretionary" src` prints nothing.

**Section exit:** three commits; pytest + about 22; vitest + ~6; G1-G4 pass.

### Task 21: The manual stock source and the budget

**Files:** Create `src/storage/discretionary.py`, `tests/test_discretionary_gate.py`; modify `src/common/schemas.py`
(`StockOrderIntent.source`, `.override_reason`), `src/common/config.py` (`discretionary_budget_points`),
`config/examples/risk_limits.yaml`, `src/engine/risk_engine.py` (`validate_stock_order`, `discretionary_budget_reason`),
`src/engine/envelope.py` (`manual_s10_use`), `src/execution/stock_orders.py` (prefixes, `send_time_gate`),
`src/storage/models.py` (`DiscretionaryIntentRow`), `src/engine/canaries.py` (the budget canary),
`tests/test_regime_fence.py`.

**Interfaces:**
- Produces: `StockOrderIntent.source: Literal["repair", "les", "manual"]`, `.override_reason: str | None = None`;
  `envelope.manual_s10_use(inputs: ShockInputs, manual_shares: Mapping[str, float]) -> float | None`
  (S10_gross(book) − S10_gross(`without_shares` of each manual-origin count); None when either is unmeasured);
  `risk_engine.discretionary_budget_reason(use_after: float | None, budget: float, *, override: bool) -> str | None`
  (`"discretionary_unmeasured"` on None, `"discretionary_over_budget"` above budget without override, else None);
  `validate_stock_order(..., manual_shares: Mapping[str, float] | None = None)`;
  `discretionary` storage: `create_intent(side, symbol, qty, by) -> int`, `load_intent(id)`,
  `set_status(id, status, *, result=None, reason=None, numbers=None) -> bool` (atomic on `pending`),
  `expire_stale(now) -> int` (10 minutes, R-E3).

- [ ] **Step 1: Write the failing tests** `tests/test_discretionary_gate.py`:
  - `test_a_manual_buy_inside_the_budget_passes`: a flat book plus manual-origin 0 shares; a buy whose S10 use after is
    4.0 points → PASS (envelope room wide).
  - `test_over_budget_needs_an_override`: use after 5.5 → `discretionary_over_budget`; with `override_reason="..."` →
    PASS.
  - `test_the_envelope_is_still_hard`: room S10 limit below the buy's S10 after → `shock_budget` even with an override.
  - `test_manual_use_counts_only_manual_origin_shares`: 1,000 wheel-origin NVDA and 500 manual-origin NVDA →
    `manual_s10_use` equals the S10 of the 500 manual shares (± measure noise), never of the wheel's.
  - `test_a_manual_sell_never_takes_value_or_les_or_uncovers_a_call`: attribution with value 100, W 300, 2 short calls
    → selling 101 reads `stock_sell_uncovers_call`; selling 400 reads `stock_sell_not_wheel_shares`; a sell is never
    budget-tested.
  - `test_a_manual_order_must_be_tapped`: `tapped=False` → `stock_not_tapped` (R10: tap-only by construction).
  - `test_the_ref_is_manual_and_the_fill_reconcilers_skip_it`: `is_stock_order_id("manual:7")` is True.
  - `test_the_budget_canary_rejects`: `run_canaries` now includes `discretionary_budget` and it reads `pass`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** In `validate_stock_order`: `source == "manual"` requires `tapped` (`stock_not_tapped`
  otherwise); a manual SELL uses the repair sell rule (wheel view less covered-call shares); a manual BUY runs the
  existing envelope test, then `discretionary_budget_reason(manual_s10_use(after inputs, manual_shares + qty), cfg
  budget, override=bool(order.override_reason))`. `send_time_gate` passes `share_origin.shares_by_origin()`'s
  `manual` counts. `STOCK_REF_PREFIXES = ("repair:", "les:", "manual:")`. `DiscretionaryIntentRow`
  (`discretionary_intents`: `id`, `side`, `symbol`, `qty`, `status`, `created_at`, `decided_at`, `requested_by`
  (`telegram` | `web`), `reason`, `numbers` JSON (S10/S20/U_ew/T20/L(t) before and after, budget used before/after),
  `order_ref`, `result`). Config `envelope.discretionary_budget_points: 5.0` (`# R10: S10 points manual buys may use;
  over it needs a second tap and a reason`). The canary: `discretionary_budget_reason(budget + 1, budget, override=False)
  == "discretionary_over_budget"`.
- [ ] **Step 4: Run** → PASS; `tests/test_stock_orders.py` green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(engine): the manual stock source and the 5-point discretionary budget"`.

### Task 22: `/buy`, `/sell` and the drain

**Files:** Modify `src/notify/approval_service.py` (handlers, the callback pattern), `src/notify/command_drain.py`
(two kinds), `src/notify/formatters.py` (`format_discretionary_card`), `src/api/models/commands.py` (`CommandKind` gains
`discretionary_order` and `discretionary_confirm`, with their payload models where the other kinds have them), `docs/web/commands.md`; create `src/execution/discretionary_orders.py`, `tests/test_discretionary_flow.py`.

**Interfaces:**
- Consumes: Task 21's storage and gate; `stock_orders.gate_now`, `execute_stock_order`.
- Produces: `discretionary_orders.prepare(ib, intent_id) -> PreparedIntent` (decision-time gate, the before/after numbers,
  writes `numbers`, returns `within_budget: bool`, `reasons`); `discretionary_orders.send(ib, intent_id, *, reason: str | None) -> str`;
  Telegram `/buy SYM QTY`, `/sell SYM QTY`, `/buyreason ID TEXT`; callback `disc:<id>:send|cancel`; command kinds
  `discretionary_order` (`{side, symbol, qty}`) and `discretionary_confirm` (`{intent_id, reason?}`).

- [ ] **Step 1: Write the failing tests** `tests/test_discretionary_flow.py` (fake `ib`, the stock-order fakes of
  `tests/test_stock_orders.py`):
  - `test_buy_posts_a_card_with_before_and_after`: `/buy NVDA 10` → one intent `pending`; the card text has S10, S20,
    U_ew, T20 and L(t) before → after, "budget left 5.0 → 3.8 pts", and the sentence "At the 10% second target the
    budget stays 5 points, so the system's own room shrinks to 5."; buttons Send / Cancel.
  - `test_within_budget_one_tap_sends_manual_ref`: tap Send → `execute_stock_order` called with
    `StockOrderIntent(side="BUY", source="manual", ref_id="<id>", tapped=True)`; the order's `order_ref` is `manual:<id>`.
  - `test_over_budget_requires_buyreason`: the card shows "Over the budget: reply /buyreason <id> <reason>" and no Send
    button; `/buyreason <id> short` (under 10 characters) is refused; `/buyreason <id> earnings drift, sized half` sends
    with `override_reason` and logs the reason on the intent and in the order snapshot.
  - `test_a_refused_buy_says_why_and_sends_nothing`: the decision gate refuses `shock_budget` → card "Refused: ..." and
    status `refused`.
  - `test_the_web_kinds_drain_into_the_same_path`: an `app_commands` `discretionary_order` → an intent and the same card
    in Telegram; `discretionary_confirm` with a reason sends; the API process wrote only `app_commands`.
  - `test_intents_expire_after_ten_minutes`: a 11-minute-old pending intent cannot be sent (`expired`).
  - `test_sell_needs_one_tap_and_no_reason`: `/sell NVDA 100` → card → Send → a SELL `manual` order.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** to the interfaces; the Telegram handlers run inside `approval_service` (registered next to
  `/value`), every DB step via `asyncio.to_thread`, the send as its own task (as `_handle_repair_button` does); an
  unconnected `ib_exec` marks the intent `refused` ("broker not connected: nothing was sent"). The send-time gate is
  `execute_stock_order`'s (fresh quote). Update `docs/web/commands.md` with both kinds, and the three Telegram commands
  in the ARCHITECTURE/SETUP/README tables (Task 34 checks them).
- [ ] **Step 4: Run** → PASS; `python -m pytest -q tests/test_web_fence.py` green (the API still writes one table).
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(notify): /buy and /sell through the stock order path, tap-only"`.

### Task 23: The web order form (da-vinci)

**Files:** Create `src/api/routers/discretionary.py` (`GET /discretionary/intents/{id}`, `GET /discretionary/budget`,
read-only), `src/api/models/discretionary.py`, `web/features/trade/ManualOrder.tsx` (+ test), a route under the
existing Trade or Portfolio area chosen by da-vinci; modify `web/lib/api.ts`; regenerate the OpenAPI files.

- [ ] **Step 1: Invoke the `da-vinci` skill** (it reads `DESIGN.md`).
- [ ] **Step 2: Write the failing tests:** the API returns an intent's status and `numbers`, and the budget used and
  left (`manual_s10_use` from the latest live snapshot's inputs is not available in the API: read the latest stored
  value the drain wrote on the newest intent, and label it with its time); the API writes nothing. Vitest:
  `ManualOrder` posts `discretionary_order`, polls the intent, shows before → after for S10, S20, U_ew, T20 and L(t)
  and the budget, shows a required reason field (≥ 10 characters) only when over budget, and posts
  `discretionary_confirm`; a refused intent shows its reasons; the 5-point sentence of R-E1 appears.
- [ ] **Step 3: Implement** to da-vinci's direction and the tests.
- [ ] **Step 4: Run** the Python gate, the web gate and G4 → green.
- [ ] **Step 5: Commit.** `git commit -m "feat(web): the manual order form with the envelope before and after"`.

---

## Section F: Universe report and Phase 0 cleanups (Tasks 24-28) · model: sonnet (effort medium for 25-27; high for 24, 28)

**Reads:** Rulings R-F1 to R-F5, code fact F9; Mastermind §6A P6, §2.1, §10.8 (the free streams), §11.9, §15's
Phase 0 row; `src/claude/prompts/strategist.py`; `src/claude/prompts/roll.py`; `src/orchestrator/scan.py:189-260,
2055-2070`; `src/claude/runner.py`; `src/news/collectors.py:250-300`; `src/news/picture.py:300-480`;
`src/common/dossier_text.py`; `src/analytics/shock_inputs.py` (betas); `UNIVERSE_RESEARCH.md`.

**Entry checks:**

- [ ] **F1.** Section E's exit holds; the gate is green; record the counts.
- [ ] **F2.** Each prints a line: `grep -n "ARE STALE" src/claude/prompts/strategist.py`;
  `grep -n 'Default to "sell"\|Default "$' src/claude/prompts/strategist.py`; `grep -n "_persist_memory(top" src/orchestrator/scan.py`;
  `grep -n "timedelta(days=2)" src/news/collectors.py`; `grep -n "Entry delta" src/claude/prompts/roll.py`.

**Section exit:** five commits; pytest + about 25; G1-G3 pass.

### Task 24: The universe review report

**Files:** Create `src/reporting/universe_review.py`, `scripts/universe_report.py`, `tests/test_universe_review.py`.

**Interfaces:**
- Produces: `NameReview(symbol, list_name, iv_rv_median: float | None, beta_spy, beta_qqq, corr_book: float | None, liquidity_share: float | None, liquidity_quotes: int, wheel_trades: int, wheel_pnl: float, flags: tuple[str, ...])`;
  `review(today: date) -> tuple[list[NameReview], dict[str, object]]` (the names and the list checks:
  `tech_linked_share`, `outside_share_ok`); pure helpers `iv_rv_median(iv_by_day, rv_by_day) -> float | None` (≥ 120
  paired days, else None), `liquidity(quotes) -> tuple[float | None, int]`.
- [ ] **Step 1: Failing tests:** the median on a known series; a name with IV/RV 1.02 gets `iv_rv_below_1_05`; 19 quotes
  → `unmeasured`, 20 quotes 13 tight → share 0.65 → `liquidity_fail`; 8 of 20 `actively_wheeling` outside
  `tech_linked` → `outside_share_ok` True (≥ 1/3), 6 of 20 → False; the report module writes nothing (fence).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-F1; `scripts/universe_report.py` prints a table sorted by flags
  then symbol and writes `data/reports/universe_review_<date>.md` (a file, not a DB row). **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(reporting): the universe review report (R12)"`.

### Task 25: Reviewer prompt and record cleanups

**Files:** Modify `src/claude/prompts/strategist.py`, `src/orchestrator/scan.py:2063`, `src/storage/models.py`
(`ClaudeReviewRow.model`, `.prompt_version`) + `src/storage/db.py::_ADDED_COLUMNS`, the code that writes
`ClaudeReviewRow` (`src/orchestrator/scan.py:677`), `src/claude/prompts/roll.py` (`PROMPT_VERSION` only);
test `tests/test_strategist_cleanup.py`.
- [ ] **Step 1: Failing tests:** `_UNIVERSE_CONTEXT` contains no `$` followed by a digit, no "IV rank", no "Jun-2026",
  and contains `HACK` and `IGV`; the full-universe rubric contains no "Default to" and contains "citing a specific FACT";
  the single-ticker rubric likewise; a scan cycle with reviews calls no `_persist_memory` (spy) and writes no
  `claude_memory` row; a stored review row carries `model` (the backend's model id, `ollama:<model>` for Ollama) and
  `prompt_version` matching `^\d{4}-\d{2}-\d{2}\.\d+$`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-F2. HACK row: "HACK (cybersecurity ETF): diversified, liquid;
  overlaps CRWD and PANW-style names — not independent of a held cyber name"; IGV row: "IGV (software ETF): overlaps
  MSFT/ORCL/CRM and the AI-software trade; correlated with QQQ". Set `PROMPT_VERSION = "2026-11-19.1"` in both prompt
  modules. Delete the `_persist_memory` call (keep the function for one release with a docstring "unused since
  2026-11-19 (Mastermind Phase 0)"; Task 34 notes it in STATUS). **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "fix(claude): no stale prices, no default verdict, no write-only memory; versioned review rows"`.

### Task 26: News cleanups

**Files:** Modify `src/news/collectors.py:265`, `src/common/config.py` + `config/examples/news.yaml`
(`actuals_lookback_days: 14`), `src/news/picture.py:333` and the alive-story loop (`:440-450`),
`src/common/dossier_text.py` (prose line dates); tests `tests/test_news_cleanup.py`.
- [ ] **Step 1: Failing tests:** an Oct CPI row scheduled 9 days ago with no actual is polled again (it was not with 2
  days); a new story titled "Term structure inverted" with VIX/VIX3M 0.91 is dropped, the same title at 1.05 kept; an
  alive story titled "...contango..." at 1.08 is ended (`active=False`, `ended_on` today); a dossier prose line renders
  with "(written Nov 10)".
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-F3 (a pure `title_contradicts(title: str, ratio: float | None) ->
  bool` in `src/news/picture.py`, case-insensitive on "inverted", "inversion", "backwardation", "contango"; None ratio →
  False). **Step 4: Run** → PASS; `tests/test_news_fence.py` green.
- [ ] **Step 5: Gate and commit.** `git commit -m "fix(news): a 14-day actuals look-back, term-structure titles checked, dated prose"`.

### Task 27: The roll prompt

**Files:** Modify `src/claude/prompts/roll.py` and its two callers (`src/claude/runner.py:448`,
`src/claude/ollama_runner.py:439`); test `tests/test_roll_prompt.py`.
- [ ] **Step 1: Failing test:** the prompt for a short put with spot $98, entry credit $1.20, unrealised −$340, next
  earnings 2026-12-04 contains `Spot:`, `Entry credit:`, `Unrealised:`, `Next earnings:` and `Delta now:`, and no
  `Entry delta`; a covered call also shows `Basis:` (the wheel-adjusted basis); a missing value prints `n/a`, never 0.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-F4 (new keyword arguments with None defaults; the caller passes
  what it has: spot from the live quote's underlying, entry credit from the position's opening fill, unrealised from
  the position snapshot, basis from `adjusted_cost_basis_for`, earnings from the candidate's `next_earnings` or the
  earnings provider the blackout uses). **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "fix(claude): the roll prompt shows spot, credit, P&L, basis, earnings"`.

### Task 28: Score the spreads plans; start the forward scoring

**Files:** Create `src/reporting/free_streams.py`, `scripts/score_spreads_plans.py`, `scripts/score_news_verdicts.py`,
`docs/runs/run-2/preregistration-free-streams.md`, `tests/test_free_streams.py`.
- [ ] **Step 1: Write the pre-registration note first** (before any score is computed, R-F5): the hypotheses (the plan's
  bias predicts SPY open-to-close sign better than the base rate; `overreaction_likely` fades beat the ≥ 7% one-day-drop
  rule at +1/+3/+5 sessions), the windows (spreads plans: every stored non-failed plan to date, then forward; news: posts
  from the note's commit date forward, the earlier 13 calls reported separately as a smoke test), the clustering (by
  event day), the exclusions (`failed=1` plans and plans written by Ollama count as missing), and "no edge" as the
  expected result. Commit it in this task's commit.
- [ ] **Step 2: Failing tests** on fixtures: a bearish plan on a day SPY rose open-to-close scores a miss; "Skip if SPY
  trades below the gamma flip at 775.4" parses (`below`, 775.4) and scores against the day's low; prose skip conditions
  count `unscorable`; a news `overreaction_likely` on a −8% day scores +1/+3/+5 returns against the rule's entry the
  same day; results cluster by event day (two posts on one day are one cluster).
- [ ] **Step 3: Run** → FAIL. **Step 4: Implement** read-only over `spreads.db` (through `src/common/spreads_view.py`;
  add a `day_plans()` reader there if missing, `mode=ro`) and `news.db` (through `src.news.store.readonly` + `queries`,
  which the reporting tier may read), SPY bars from `price_history`. The scripts print a summary and write
  `data/reports/free_streams_<date>.md`. **Step 5: Run** → PASS; `tests/test_news_fence.py` and `tests/test_web_fence.py`
  green.
- [ ] **Step 6: Gate and commit.** `git commit -m "feat(reporting): score the spreads plans and the news verdicts, pre-registered"`.

---

## Section G: Track V, value verdict menus (Tasks 29-33) · model: sonnet (effort xhigh)

**Reads:** Rulings R-G1 to R-G6, code fact F11; Mastermind §10.9, §2.1 (the VALUE NOTE finding), §2.2 (the value
verdict), §17 (the GOOGL/META root cause); CLAUDE.md's second written exception and the value fence;
`src/value/{valuation,claude_valuation,claude_verdicts,effective,ruleset,scorecard,store}.py`;
`src/value_ai/{prompts,parse,analyst}.py`; `src/common/value_ai_types.py`; `tests/test_value_claude_valuation.py`;
`tests/test_value_claude.py`; `tests/test_value_fence.py`.

**Entry checks:**

- [ ] **G-1.** Section F's exit holds; the gate is green; record the counts.
- [ ] **G-2.** Each prints a line: `grep -n "clamp_multiple: float = 1.5" src/common/config.py`;
  `grep -n '"v4": "be30d1eaa915"' src/value/ruleset.py`; `grep -n "class Drivers" src/common/value_ai_types.py`;
  `grep -n "Claude returns drivers, Python" CLAUDE.md`.
- [ ] **G-3.** `python -m pytest -q tests/test_value_fence.py tests/test_value_claude_valuation.py tests/test_value_claude.py` passes.

**Section exit:** five commits (Task 29 may stop the section); pytest + about 25; G1-G3 pass.

### Task 29: Diagnose the GOOGL/META fair value (STOP AND ASK on a rule change)

**Files:** Create `tests/test_value_fair_value_sanity.py`; a diagnosis note in the Progress log (and, if code changes,
the files the diagnosis names).

- [ ] **Step 1: Reproduce on copies.** `sqlite3 "file:data/value.db?mode=ro" ".backup $SCRATCH/db/value.db"` and the
  research DB likewise. For GOOGL and META (and one sane control, e.g. MSFT), print every input of Python's fair value
  by list and method from the stored scorecard (`value_ticker_files`, `value_ticker_history` payloads): shares
  outstanding and its source tag, revenue/share TTM, FCF/share and its SBC adjustment, the normalised base, the
  method values A/B/D, the discount rate, and the final fair value. Expected sizes: GOOGL ~12.1B diluted shares, META
  ~2.5B; fair values within 0.3-3× price for a profitable mega-cap.
- [ ] **Step 2: Name the root cause** in the Progress log: a units fault (e.g. a share count summed across classes
  or read in thousands; FCF in a different unit from shares), a data fault (a wrong XBRL concept or period), or a
  method fault (a formula that is right in units but wrong for the company class). Quote the numbers.
- [ ] **Step 3: Classify the fix.** A data or units fix inside `src/research/ingest/` or the scorecard's unit handling
  that changes **no** `value.rules` key and no method → proceed: write `test_googl_and_meta_fair_values_are_sane` (the
  repaired inputs give fair value / price inside [0.3, 3]) red, fix, green. **A fix that changes a rule key or a
  method's formula: STOP. Report the diagnosis and the proposed rule change to the orchestrator, which asks the
  operator (R-G1). Do not continue to Task 30 without the ruling.**
- [ ] **Step 4: The quarantine stays on** until this task is merged: confirm `tests/` already pins "fair value /
  price outside [0.1, 10] → withheld" (§15 Phase 0); if no such check exists, add `sanity_quarantined(fv, price) ->
  bool` in `src/value/claude_valuation.py` and apply it where the VALUE NOTE is built (`src/claude/value_context.py`
  reads `value_view`: withhold the note's number and say "fair value withheld (failed the sanity band)").
- [ ] **Step 5: Gate and commit.** `git commit -m "fix(value): <root cause>; the sanity quarantine pinned"`.

### Task 30: The scenario menu

**Files:** Modify `src/value/claude_valuation.py`; create `tests/test_value_menu.py`.

**Interfaces:**
- Produces: `MenuItem(letter: Literal["A", "B", "C", "D", "E"], drivers: Drivers, value: float | None, dropped: str | None)`;
  `Menu(list_name: str, items: tuple[MenuItem, ...], python_fair_value: float | None)`;
  `PCTL: dict[str, float] = {"A": 0.10, "B": 0.30, "C": 0.50, "D": 0.70, "E": 0.90}`;
  `quantile(r: Range, p: float) -> float`; `build_menu(card, list_name, rules) -> Menu | None` (None when
  `bounds_for` is None or Python has no fair value).

- [ ] **Step 1: Failing tests:** `quantile(Range(lo=0.0, hi=0.10), 0.3) == 0.03`; for a dcf card, item A takes growth
  and margin at p=0.10, discount at p=0.90, terminal at `lo`; item C at the midpoints; item E growth 0.90, discount
  0.10, terminal `hi`; every value equals `two_stage_dcf(margin × revenue_ps, growth, discount, terminal,
  dcf_years).value`; values ascend A ≤ B ≤ C ≤ D ≤ E on a normal card; an item over the 75% terminal share is
  `dropped="terminal value above 75% of the whole"` with `value=None`; a ptbv card uses ROTE the same way and the P/TBV
  formula; X is not a `MenuItem` (it is Python's baseline, carried as `python_fair_value`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-G2/R-G3 reusing `bounds_for` and `two_stage_dcf` unchanged.
  **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(value): Python builds a five-scenario menu from the filed-history bounds"`.

### Task 31: The analyst returns a letter

**Files:** Modify `src/common/value_ai_types.py` (`ListCall.letter`, remove `Drivers` from `ListCall`; `AnalystRequest.menus`),
`src/value_ai/prompts.py`, `src/value_ai/parse.py`, the value service code that builds the request
(`grep -rn "AnalystRequest(" src`); tests `tests/test_value_claude.py`, `tests/test_value_menu.py`.

**Interfaces:**
- Produces: `MenuView(list_name: str, items: list[MenuItemView], python_fair_value: float | None)` and
  `MenuItemView(letter: str, value: float | None, drivers: dict[str, float])` in `value_ai_types` (plain, pydantic);
  `AnalystRequest.menus: list[MenuView]` (replacing `bounds`); `ListCall.letter: Literal["A", "B", "C", "D", "E", "X"] = "X"`.
  `Drivers` and `DriverBounds` stay importable for reading v4 rows only (docstring says so), never sent or parsed.
- [ ] **Step 1: Failing tests:** the prompt lists each list's items with letter, drivers and value and X ("no view:
  Python's baseline"), and contains no "drivers (fractions" help text; `parse` maps `{"letter": "D", "verdict": "WATCH"}`
  to `ListCall(letter="D", verdict="WATCH")`; a letter outside the menu (a dropped item, "F", a number, `12.5`) → X;
  a reply carrying a `drivers` object is ignored (no field reads it); an Ollama backend reply → X for every list
  (`backend == "ollama"` is never effective, as today).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-G6 (`PROMPT_VERSION` of `src/value_ai/prompts.py` bumped).
  **Step 4: Run** → PASS; `tests/test_value_fence.py` green (`src/value_ai/` still imports nothing from `src.value`:
  the menu travels as `MenuView`, built by `src/value/`).
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(value_ai): Claude chooses a menu letter, never a number"`.

### Task 32: The effective value from the letter; the extreme-letter breaker

**Files:** Modify `src/value/claude_valuation.py` (`claude_fair_value` → `menu_fair_value`), `src/value/claude_verdicts.py`,
`src/value/effective.py`, `src/value/store.py` (`_ADDED_COLUMNS["value_claude_verdicts"]`: `method TEXT DEFAULT
'drivers_v1'`, `letter VARCHAR(1)`, `menu_json TEXT`), `src/common/config.py` (`ValueClaudeBreakerCfg.extreme_share_max`;
drop `ValueClaudeRulesCfg.clamp_multiple`), `config/examples/value.yaml`; tests `tests/test_value_claude.py`,
`tests/test_value_menu.py`.
- [ ] **Step 1: Failing tests:** the effective fair value is the chosen item's Python value; X → Python's baseline; no
  1.5× cap applies (an E above 1.5× Python's value stands); a stored row carries `method="menu_v1"`, the letter and the
  whole menu; a pre-existing row reads `method == "drivers_v1"` and is excluded from the new window's breaker counts;
  the breaker trips when A or E is more than 35% of the trading universe's letters over `breaker.sessions` nights and
  not at 35%; the READY-runaway leg still trips as before; the cap-binding leg no longer exists.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** R-G4/R-G5. Price and timing gates, size tiers,
  `value.risk.validate` twice, `apply_live: false`, the tap rule for exits only Claude's value would fire, and the
  `claude` shadow track are unchanged (no test outside those named here changes). **Step 4: Run** → PASS.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(value): the effective value is the chosen scenario; the extreme-letter breaker"`.

### Task 33: Ruleset v5, CLAUDE.md, the value fence

**Files:** Modify `src/value/ruleset.py` (`FROZEN["v5"]`), `src/common/config.py` (`ruleset_version: "v5"`),
`config/examples/value.yaml`, `CLAUDE.md` (the second written exception), `tests/test_value_fence.py`,
`ARCHITECTURE.md` (src/value/ section), `STATUS.md`.
- [ ] **Step 1: Failing test:** `ruleset_id(cfg)` with the examples returns `("v5", <hash>)` and `FROZEN["v5"]` equals it;
  a fence test `test_the_analyst_returns_no_number` (an `ast` walk: no `float` field on `ListCall`; `src/value_ai/`
  never names `Drivers` outside a comment).
- [ ] **Step 2: Run** → FAIL. **Step 3:** compute the hash (`python -c "from src.common.config import get_config;
  from src.value.ruleset import ruleset_hash; print(ruleset_hash(get_config().value.rules))"` with examples), pin it with
  the comment "v5 (Plan A Track V): v4 less `rules.claude.clamp_multiple`; Claude chooses a scenario letter (Mastermind
  §10.9, R14)". Rewrite CLAUDE.md's sentence "That fair value is never a number Claude typed: Claude returns drivers,
  Python clamps each into a bound taken from the company's own filed history, does the arithmetic and caps the result
  at 1.5x Python's own (`src/value/claude_valuation.py`)." to: "That fair value is never a number Claude typed: Claude
  chooses one of five scenarios Python builds from the company's filed history (bear to bull, each driver at a fixed
  quantile of its bound), or X for Python's baseline; Python computes each scenario's value
  (`src/value/claude_valuation.py::build_menu`)." and the breaker clause to "a breaker stops it applying when Claude's
  READYs run away from the baseline's or its extreme letters (A or E) pass a set share of the month's calls". Update the
  `value_claude_verdicts` sentence (it now holds the menu and the letter). **Step 4: Run** → PASS; G1 green.
- [ ] **Step 5: Gate and commit.** `git commit -m "feat(value): ruleset v5; CLAUDE.md's second exception now names the menu"`.

---

## Section H: Docs and finish (Task 34) · model: sonnet (effort high); then review and fix pass

**Entry checks:** **H1.** Section G's exit holds; the gate is green; record the counts.

### Task 34: The doc sweep

- [x] **Step 1:** Walk CLAUDE.md's doc-update table against `git diff --stat main..HEAD` and act on every matching row:
  ARCHITECTURE.md (every new module, table and command: `run_boundaries`, `risk_verdict_daily`, `mandate_days`,
  `canary_days`, `stabilisation_days`, `activation_signals`, `discretionary_intents`, `benchmark_closes`; the scoreboard
  and universe-review reports; the canaries, the gate, escalation, the alarm; `/buy`, `/sell`, `/buyreason`, `/hold`);
  SETUP.md (§21 from Task 6, the scripts table, the Telegram commands table, §20's switch table: the gated switches);
  README.md (the Telegram commands table); STATUS.md (built / deferred: P5 c, Plan B; known limitations: the canaries
  test validators not wiring, the put-write diagnostic omits rolls, R-C1's MARA classification); `docs/web/commands.md`;
  `config/examples/*` comments. CLAUDE.md: the regime-family deterministic list gains Plan A's modules; the
  stock-order section gains the `manual:` source ("tap-only at every autonomy level; over the 5-point budget it needs a
  second tap and a typed reason"); the reporting-tier section names `scoreboard.py`, `universe_review.py`,
  `free_streams.py`; hard line 12 is **not** added yet (D10: with Plan B's Phase 3), but the gate's switch refusal is
  described where the switches are.
- [x] **Step 2:** The envelope spec: a dated note under §3.4.1 (E4: "amended by Mastermind R7: a second glide to 10% by
  week 26 and S20 ≤ 25%, built in Plan A Tasks 7-8") and under §3.4.4 (E15: "amended by R11: stacking across books,
  Plan A Task 9"). `UNIVERSE_RESEARCH.md`: HACK and IGV sections if missing (Task 25 added their prompt rows).
- [x] **Step 3:** The P3 d calibration note in `config/examples/risk_limits.yaml` stays until the operator rules
  (Operator to-do 6); STATUS lists it as an open defect.
- [x] **Step 4: Gate and commit.** `git commit -m "docs: Plan A, the run-2 foundations"`.

**After Task 34:** the orchestrator asks which reviewer (opus high or sonnet xhigh), runs the whole-branch review, confirms
each finding in the code, runs one sonnet fix pass (high), and **asks before merge or push**.

**Daemons do not hot-reload.** After the merge: `./ibkr restart` (approval_service, EOD, monitor, spreads, news, value,
research worker, API all touched: process starts, retention, the gate, the research job, the API routes). Restart the
trading service before the API. Record the restart in the Progress log; the activation ledger's stale check confirms it
the next EOD.

---

## Operator to-dos

1. **The Run 2 boundary (after the early merge of Section A).** Follow SETUP §21 with the Run 2 values: confirm the
   book is flat (`python -m scripts.healthcheck`), `python -m scripts.campaigns close-flat --dry-run` then for real,
   `python -m scripts.run_boundary mark --run 1 --at 2026-06-22T20:00:00Z --nlv 787576 --note "Run 1 start" --yes`,
   `python -m scripts.run_boundary mark --run 2 --at 2026-11-18T18:53:54Z --nlv 588867 --note "Run 1 liquidated; Run 2 from cash" --yes`,
   `python -m scripts.envelope reset-glide --yes` only if a glide record exists, and
   `python -m scripts.envelope rewindow-slow-breaker --at 2026-11-18T18:53:54Z`. If you apply an **IBKR paper reset**,
   do it before marking Run 2 and use the NLV after the reset (it books no cash event, so the scoreboard would read it
   as a return).
2. **Private config** (worktree sessions cannot edit them): copy the new keys into `config/risk_limits.yaml`
   (`envelope.s10_target2_pct`, `glide2_end_week`, `s20_limit_pct`, `stacking.underwater_block_pct`,
   `stacking.underwater_atr`, `escalation_pct`, `discretionary_budget_points`), `config/settings.yaml`
   (`research.benchmarks`, `research.benchmark_hour_et`, `scoreboard:`), `config/news.yaml`
   (`actuals_lookback_days`), `config/value.yaml` (`ruleset_version: v5`, drop `rules.claude.clamp_multiple`, add
   `claude.breaker.extreme_share_max`). Never `git add` them.
3. **Rule on Task 29's diagnosis** if it stops for a value-rule change.
4. **The universe edit (R12).** After Task 24's first report, edit `config/universe.yaml` so `actively_wheeling`
   names meet IV/RV ≥ 1.05 and the liquidity pass and at least a third sit outside `regime.tech_linked`; then the doc
   rule (`UNIVERSE_RESEARCH.md`, `_UNIVERSE_CONTEXT`).
5. **The reviewer** for the whole-branch review: opus high (usual) or sonnet xhigh.
6. **P3 d, calibration debts.** Run `python -m scripts.capacity_report` and rule on `max_risk_units_per_ticker_pct` /
   `..._sector_pct`; then `python -m scripts.activation mark calibration_ruled --note "<ruling>"` and remove the "do
   not trust" note from `config/examples/risk_limits.yaml` in a one-line commit.
7. **Hedge capture (out of Plan A's scope):** XND fails with error 354 (no index data subscription: add the Nasdaq
   index market-data subscription in IBKR, or set `hedge_instrument` aside); the QQQ menu is empty with 16 of 36 legs
   qualified (undiagnosed: a separate fix).
8. **Restart and watch:** after the final merge, `./ibkr restart`, then over the next 10 sessions check the EOD's
   activation line, the canary outcomes and the P7 gate line; Plan B is written when the Roadmap's conditions hold.
9. **Keep `leveraged_entry` at `record` and HP unapplied** until `python -m scripts.envelope gate` reads open (the
   switch now refuses `on` while it is shut).

## Self-review (run by the plan's author, 2026-11-19)

**Spec coverage against §16.0, for the rulings in Plan A's scope:**

| Ruling / decision | Where |
|---|---|
| R5 / Run 2 (§6A P9): boundary, re-anchors, close-flat, one session, campaigns | Tasks 1-4, 6; Operator to-do 1 |
| R6 / D23 / D11 (account metric): mandate, benchmark, beta ≤ 1.0, drawdown ≤ 1.1×, excess by leg, diagnostics, alert not gate | Tasks 12-15 (R-C2 to R-C6) |
| R7 / D24: second glide to 10% by week 26; S20 ≤ 25% | Tasks 7-8 |
| R8 / D27: escalation at 15% in paper (P5 b) | Task 19; P5 c out of scope (live precondition, Roadmap/STATUS) |
| R9 / D22 / D29: the P7 gate; LES `on` and HP wait for it | Task 18 (switch refusal; `gate_open()` for Plan B's HP); hard line 12's CLAUDE.md text waits for Plan B (D10) |
| R10 / D25: `/buy`, `/sell`, 5-point budget, TWS ungated, shares in W, `book="manual"` | Tasks 21-23 |
| R11 / D26: stacking across books; large slots count every book | Tasks 9-10 |
| R12 / D28: the universe report and its bars | Task 24; Operator to-do 4 |
| R13 / D18: the §8.5 format | Plan B; Task 13 supplies its account summary and the Run 1 line |
| R14 / D15: value verdict to menus now | Tasks 29-33 |
| D12: S20 as a gating measure | Task 8 |
| D16: records start in Run 2 | Tasks 1, 13 (every window from the boundary) |
| D20 / H16: score the spreads plans; forward-score news verdicts and the spreads bias | Task 28 |
| P1 headline change; P3 a protection status | Tasks 14-15 |
| P3 b canaries; P3 c activation ledger; P3 d calibration; P3 e stale daemons | Tasks 16, 17; Operator to-do 6; Task 17 |
| P4 a attribution (N2) | Tasks 11, 13 |
| P8 alarm; the campaign record; retention (N4) | Tasks 20, 4, 5 |
| §15 Phase 0 row: `_UNIVERSE_CONTEXT`, the value quarantine and diagnosis, S19, dated dossiers, roll prompt, default-to-sell, `claude_memory`, the look-back, model/prompt versions, spreads plans, free streams | Tasks 25, 29, 26, 26, 27, 25, 25, 26, 25, 28, 28 |
| §16.0 "plan writer must settle": quantiles, canary set, `run_boundary` schema, put-write source | R-G2, R-D1, R-A1, R-C2/R-C5 |

**Out of scope, named:** P5 (c) and the live cutover; every Claude rung and the brief (Plan B); LES `on`, the hedge
bridge, the spreads move to SPXW, sleeve changes; the hedge capture faults (Operator to-do 7).

**Step scan, types, proportion.** Every code step names its file, signature and test; gate math, schemas, migrations
and the pure rules carry full code (prototyped green); reports and UI carry contracts and test names. Names checked
across tasks: `retention_floor`, `glide_anchor`, `reset_glide`, `rewindow`, `underwater_stacking`, `stacking_detail`,
`UnderwaterFacts`, `shares_by_origin`, `manual_s10_use`, `discretionary_budget_reason`, `gate_open`,
`GATED_SWITCH_VALUES`, `save_mandate_day`, `save_canary_day`, `build_menu`, `MenuView`, `ListCall.letter`. The plan is
longer than the code it pins only where the code is the ruling (the gate math).
