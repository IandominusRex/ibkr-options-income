# Pre-open Touch-ups Implementation Plan

## Read first: audit summary and handoff (added 2026-12-03)

**What this plan is.** The outcome of a read-only pre-open audit of the four merged plans (risk envelope, Run 2 foundations, Mastermind B1, Mastermind B2 Parts 1 and 2) by three reviewers (Sonnet high, Sonnet xhigh, Opus high) who then argued each other's findings down with evidence. The full finding table, the disputes and the rulings are in "Audit record" and "Rulings made up front" below; this block is the short version. Nothing in the plan has been implemented.

**Verdict (all three, after the rebuttals): conditional go.** The code, the operator's private configs and the migration would not break at the restart or the open, and no path was found where a Claude, Ollama, malformed, stale or missing output can raise a size, touch a close, a roll or a covered call, or block the scan or send path. The conditions were two operator actions: the `./ibkr restart` (done 2026-12-02 21:24 local) and AC power with the lid open (a lid-close sleep on battery lost the 30 Nov EOD, canary, mandate and P7 rows).

**What was wrong, and where it is fixed.**

| # | Finding | Grade | Fix |
|---|---|---|---|
| 1 | The prompt header, `ROLE`, `AMEND_ROLE`, CLAUDE.md, STATUS.md, ARCHITECTURE.md and SETUP.md say the plan is "recorded, not applied", but `cut` ships at **R1** (`src/storage/claude_rungs.py:50`), so Claude's review cut already applies in paper and, from the first brief, the reviewer sees each name's plan stance. A stance such as "up to 0 new lots" can lower a CSP **only through the review's own cut** (down only, under the cut's breaker, never a close, a roll or a covered call); `plan_cap`'s own cap is still recorded only. The operator kept it (R-T1). | Wording defect | Task 1 |
| 2 | `amend.run_intraday` needs no brief, so a held name's 2-ATR move can fire up to two Opus amendment calls on a day with no brief, and `brief_view.day_state` then reads an amendment-only day as "plan". | SHOULD-FIX (R-T3) | Task 2 |
| 3 | The launcher's EOD and Mastermind child kill timers use `time.monotonic()`, which stops during macOS sleep, so a run that straddles a sleep is not killed on time. | SHOULD-FIX (R-T4) | Task 3 |
| 4 | Doc nits: `config/breadth_constituents.yaml` wrongly "does not exist"; `UNIVERSE_RESEARCH.md` path; the XND/QQQ capture now prices; two cited tests do not exist; `scripts/value_claude.py` missing from ARCHITECTURE.md; known limitations for the deferred items; an AC-power and sleep troubleshooting row. | NIT | Task 4 |

**Corrected claims (so no one repeats them).** Two reviewers first said both rungs read R0 and nothing changes a size (wrong: `cut` is R1; retracted). One guessed IBKR flaps caused the missing EODs (wrong: operator stops plus one sleep; retracted). Pinning `mastermind.model` is optional, not a task (R-T5).

**Deliberately not built (R-T6).** A paused lot returns only on the next regenerating scan (latent until `plan_cap` is promoted); an orphaned `claude -p` child after a killed parent (no process group); the `detect` yfinance wall-clock limit; a same-day EOD respawn after a timeout kill; a watchdog check for Mastermind failures; the B1 record effectively starting 2026-12-01.

**Still on the operator.** Keep the Mac on AC with the lid open for the whole session; optionally pin `mastermind.model` to `claude-opus-5-5` (only before a brief, or the pin opens a new window); add `hedge.hp.*` to the private `risk_limits.yaml` only when enabling HP; commit and merge decisions stay the operator's.

**State observed at 14:22 local Thu 2026-12-03 (observed, not analysed).** `main` @ `50c0f8e`, no worktrees, this file untracked, no touch-up code written. The Mac is on AC (80%). `data/mastermind.db` exists with a last-modified time of 06:30 local, the first brief's slot. Nothing else was re-checked after the 21:24 restart.

**Time map (US Eastern is UTC-5 in December, local is UTC+8: add 13 hours).**

| Event | ET | Local |
|---|---|---|
| Mastermind deterministic check | 08:45 | 21:45 same day |
| Open, amendment polls begin | 09:30 | 22:30 |
| Amendment polls end | 15:00 | 04:00 next day |
| Close | 16:00 | 05:00 next day |
| Daily brief | 17:30 | 06:30 next day |

"Last night's run" is the session of **Wed 2026-12-02** (22:30 Wed to 05:00 Thu local), the EOD after it, and the first brief (06:30 Thu local). It is the first session on the Part 1 and Part 2 code with `mastermind.enabled: true`. **The merge window for this plan** (after a brief, before the next 08:45 ET check) is open from 06:30 local Thursday until 21:45 local Thursday, provided the 06:30 brief succeeded. Implementation still waits for the operator's go.

### Handoff to the review agent

You are a fresh, read-only reviewer. Read `CLAUDE.md` first (binding invariants), then this plan's "Audit record" and "Rulings made up front", then skim `STATUS.md` and `ARCHITECTURE.md` as needed. **Job:** (1) review the whole system once over, that is the four plans' implementation on `main`, spot-verifying in code, tests, config and live data and never trusting a Progress-log claim; and (2) review last night's run (the session, the EOD and the first brief above) and say whether everything is operating as intended. For the run, check at least: (a) process health since the 21:24 restart (every daemon up, no crash loop, IBKR flaps, any Mac sleep or battery period between 22:30 and 05:00, which is what broke 30 Nov); (b) the scan and send path (scans ran, approvals, orders, fills, errors; `claude_cut` rows applied against `claude_cut_unapplied`; `sizing_actions`; the reviewer's `=== PLAN ===` block, which should have read "no plan" because no brief existed during that session, and if it did not, why); (c) the Mastermind (the 08:45 check created `data/mastermind.db`; amendment polls ran, and **any amendment on a day with no brief is evidence for Task 2**; the 06:30 brief's row: state, failed or not, model, effort, prompt hash, cost, grounding strips, whether the stances are sane and claim no authority the plan does not have; the Today's plan card; `./ibkr logs mastermind`); (d) the EOD for 2026-12-02 (finished, and wrote its canary, mandate, P7 and episode rows; `logs/eod.log`, `logs/eod_rerun.log`; the P7 count was 4 of 10); (e) the B1 window stamps (`context_version` was `699ad37b62e4`, `PROMPT_VERSION` `2026-12-b2.3`). Then say whether any finding adds to, removes from or regrades a task in this plan.

**Constraints (the audit's, unchanged).** Read-only on the repo and the live system: no edit to a tracked or private-config file, no `git commit/checkout/reset/clean/stash/worktree`, no `./ibkr start|stop|restart`, no `kill`. Never import or run `scripts.run_*`; never run anything that connects to IBKR or sends a Telegram message; never invoke the `claude` CLI; never read `.env`. Open live SQLite files only read-only (`sqlite3 'file:data/income_system.db?mode=ro'`) or work on a copy with its `-wal`/`-shm` (never copy the 2 GB `research.db`). Put temp files in your own scratchpad. Python is `.venv/bin/python`; macOS has no `timeout`. Do not rerun the full suite (7,645 passed, 1 skipped at `50c0f8e`); run targeted tests only. The live system reads the private `config/*.yaml`, which the tests do not, so check config mismatches against the real files. Do not implement this plan.

**Deliverable.** A report file in your scratchpad, then a reply of at most 400 words with its absolute path: (1) a verdict paragraph (operating as intended: yes, no or conditional, and the conditions); (2) findings, each with an ID, a severity (`BLOCKER`: broke or mis-traded or will at the next open; `SHOULD-FIX`; `NIT`), the evidence (file:line, command and output excerpt, row counts), your confidence and what would refute it, and the smallest fix (code, doc or operator action); (3) what you verified and how; (4) what you did not check. "No defect found, here is the evidence" is a valid result. Concede quickly when shown wrong.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task (one Sonnet subagent per section on the labelled effort, with a stop between sections: the operator's token-light method; "continue to the end" lifts the stops). Steps use checkbox (`- [ ]`) syntax. This plan is small: four tasks and a review.

**Goal:** Close the few defects and wording errors that three independent reviewers (Sonnet high, Sonnet xhigh, Opus high) found when they audited the four merged plans (risk envelope, Run 2 foundations, Mastermind B1, Mastermind B2 Parts 1 and 2) for the 2026-12-02 open, and argued each other down to a ranked list. Everything else they checked was working, and nothing here changes a gate, a size or an order.

**Architecture:** No new module. One wording change to what the reviewer and the brief are told about the plan (so it is true), one guard in the amendment poll (an amendment amends a brief), one clock change in the launcher's child-process deadlines (wall clock, not the monotonic clock that stops in sleep), and a doc sweep.

**Tech Stack:** Python 3.12, pytest, ruff, mypy. No web or API change.

**Spec / evidence:** `docs/superpowers/specs/2026-11-12-mastermind-design.md` (D1: the reviewer sees the plan; §9.3-9.4 amendments); `docs/runs/run-2/preregistration-mastermind-b2.md` (§9, §12, §14; fixed, **not edited here**: a change to it is a new version file). The audit record is in "Audit record" below; the three reports and the rebuttals lived in the session scratchpad and are summarised there.

## Execution model

| Section | Tasks | Model | Effort | Why this model |
|---|---|---|---|---|
| **A, Say what the plan does** | 1 | sonnet | high | Prompt and header text, five doc rows; a test per sentence |
| **B, Amendments and deadlines** | 2-3 | sonnet | **xhigh** | The amendment poll (Claude calls, a trading-day path) and the launcher supervisor (a mistake stops the daemons) |
| **C, Doc nits** | 4 | sonnet | high | Documentation only |
| **D, Review and merge** | 5 | opus (high) review; sonnet (high) fix pass | high | One whole-branch review of a small diff; ask before merge |

**Run order.** A → B → C → D. Independent of each other apart from the doc rows Task 1 and Task 4 both touch (Task 4 runs after Task 1).

**How a section runs (the orchestrator).** As in `2026-11-28-mastermind-b2-brief-and-authority.md`: run the section's entry checks yourself (any failure: stop and report); add a "Section X entry" row to the Progress log; spawn **one** subagent for the section with `model: sonnet` and `effort` from the table (pass `effort` on every spawn), naming this plan, the section and its **Reads**; verify the report yourself (`git log --oneline main..HEAD`, `git status --short`, gate counts, G1-G4); stop and ask before the next section unless the operator said "continue to the end". After Task 4, spawn **one opus** subagent at **high** effort with superpowers:requesting-code-review over `main..fix/preopen-touchups`; confirm each finding in code yourself, grade by effect, one sonnet (high) fix pass for Critical and Important, then **ask before merge or push**.

**Merge window (a live-system rule, not optional).** The launcher, the daemons and every one-shot process read the **main checkout's files**, so a merge changes the code the next one-shot run loads while the daemons still run the old code. Implement in the worktree at any time, but **merge only between the Mastermind brief (17:30 ET) and the next day's 08:45 ET check**, then run **one** `./ibkr restart` (trading processes before the API) and confirm every daemon's `ps` start time is after the merge commit.

### Global gates (every task, before its commit)

- **G1** `python -m pytest -q` green (baseline at `50c0f8e`: 7,645 passed, 1 skipped, 0 failed).
- **G2** `ruff check .` clean and `ruff format --check` clean on the files the task touched.
- **G3** `mypy src` clean.
- **G4** The fence files, by name, green: `python -m pytest -q tests/test_regime_fence.py tests/test_eval_skills.py tests/test_web_fence.py tests/test_value_fence.py tests/test_news_fence.py tests/test_spreads_fence.py tests/test_hedge_fence.py tests/test_mastermind_b1_fence.py tests/test_mastermind_b2_fence.py`.

### A0: worktree setup (orchestrator, before Section A)

- [x] From the main checkout (on `main`, clean apart from the untracked `data/value_filing_reads.json`): `git worktree add .claude/worktrees/preopen-touchups -b fix/preopen-touchups main`.
- [x] Symlink the main `.venv` into the worktree; in it: `.venv/bin/python -c "from src.storage.db import init_db; init_db()"` (else four monitor tests fail "no such table: fills").
- [x] Baseline: `python -m pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src`, the G4 files. Record counts and every failing test name in the "A0 setup" row (the one test that failed once at B2's Task 16 and never again is `tests/test_qualify_cache.py::test_answers_are_kept_when_the_symbol_is_cancelled_mid_qualification`: a 0.3 s `wait_for` around a SQLite write; run it alone before calling it a regression).
- [x] Record the two window stamps before any edit, to compare after Task 1: `python - <<'PY'` printing `src.claude.fact_context.context_version()` (the restart of 2026-12-02 21:24 left it at `699ad37b62e4`) and `src.mastermind.prompts.prompt_hash()` with `PROMPT_VERSION` (`2026-12-b2.3`).

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| **Plan written** | done | (this file; commit it with Task 1) | Written from the three reviewers' reports and rebuttals; every code anchor below was read on `main` @ `50c0f8e` in this session | 2026-12-02 | R-T1 to R-T6 below |
| **Operator actions** | restart done; AC power pending | n/a | `./ibkr restart` by the operator at 21:24 local: every daemon's `ps` start time is 21:24:26-31, the Gateway came back, `approval_service` and the monitor reconnected (PAPER, clientIds 14 and 12), the launcher logged "Mastermind on trading days (ET): brief 17:30, check 08:45, amendment polls 09:30 to 15:00". At 21:25 the Mac was still on battery (21%, discharging). | 2026-12-02 | none |
| **Summary and handoff** | written | (this file) | "Read first" block at the top: audit summary, state at 14:22 local 2026-12-03, time map, handoff to a fresh read-only review agent (whole system plus the 2026-12-02 session, EOD and first brief) | 2026-12-03 | none |
| **Post-session review** (read-only, one reviewer) | done | n/a | Findings R-1 to R-9, in "Amendments" below. R-1: the reviewer's own targeted tests, run from the main checkout, emptied the live `fundamentals_cache` and `sentiment_cache` | 2026-12-03 | none |
| **Gate investigation** (why nothing passed on 2026-12-02) | done | n/a | Intentional, no defect: see "Gate investigation" below | 2026-12-03 | R-T7 |
| **Cache restore** (R-1, operator asked for all fixes) | done | n/a | `INSERT OR IGNORE` from `data/backups/income_system_20261202_211652_364457.db`: `fundamentals_cache` 0 to 38, `sentiment_cache` 0 to 30 | 2026-12-03 | none |
| **A0 setup** | done | n/a | Baseline at `50c0f8e` in the worktree: `pytest -q` **7645 passed, 1 skipped, 0 failed** (564.7 s); `ruff check .` clean; `ruff format --check .` 1009 files; `mypy src` clean (457 files); the nine fence files **137 passed**. Worktree, `.venv` and `web/node_modules` symlinks, `init_db()` on the worktree's own database. Stamps before any edit (recomputed): `context_version` `699ad37b62e4`, review prompt hash `03b03ddf76df` (roll `9d76e1d011b1`), `PROMPT_VERSION` `2026-12-b2.3`, brief prompt hash `932369385aa5` | 2026-12-03 | R-T8 (one agent runs every task with no stop between sections) |
| **Task 6** (tests never touch the checkout's live data, R-1) | done | (with this row) | `pytest -q` **7684 passed, 1 skipped, 0 failed** in 578.8 s (+2.5% on the baseline), run with a passive audit hook on every open and `sqlite3.connect` under `data/` (subprocesses too): **no access**. `ruff check .` clean, `ruff format --check` clean on the 2 touched test files, `mypy src` clean (457 files), the nine fence files **137 passed**. `tests/test_store_isolation.py` (39 tests) seen failing first: 22 failed before the fixture; the `monkeypatch.undo()` test fails against the old conftest | 2026-12-03 | **Audit found** (same hook over the unfixed suite in a scratch copy of `50c0f8e` with stand-in files): `data/income_system.db`, `data/research.db` and `data/news.db` opened, `data/sentiment_history.json` read and written; spreads, value, mastermind and contracts databases and the report folders were not reached, and are redirected anyway. Rulings: (1) the redirect of every default resolver is installed once for the session, not through `monkeypatch`: the first version did, and four tests that call `monkeypatch.undo()` half way then opened the trading database (the audit caught it). *Cost if wrong:* a test that undoes to reach a real default gets the test folder's (none does). (2) Of the `Config` resolvers only `db_url_abs`, `contract_cache_url_abs` and `spreads_halt_path` are wrapped, and only for a path inside `data/` (six tests assert the other defaults); the other stores are redirected at their module resolvers. *Cost if wrong:* code that calls another `Config` resolver directly in a test would still see `data/` (the audit saw none). (3) Each test's trading engine is opened without loading the config: another autouse fixture clears the config cache every test, so `_init` reloaded all the YAML (first full run 755.9 s, +34%). *Cost if wrong:* none seen; before this change one engine already existed when each test started. (4) The guard also fails on a new `data/` setting or a new module naming `data/`. (5) Not covered: `get_config` still loads `.env` in tests, `logs/test.log` is still written, and a subprocess a test starts gets no redirect (today they only import modules). *Cost if wrong:* a future subprocess test that opens a store would reach `data/`. (6) The audit hook and its logs are scratch tooling, not committed |
| **Section A entry** | passed | n/a | A0 recorded; `Python applies none of it today` at `plan_context.py:85`, `recorded, not applied` at `prompts.py:24` and `:29`, `claude_rungs.py:50` ships `cut` at R1 | 2026-12-03 | none |
| **Task 1** (wording; window stamp R-3; `ROLE` R-6) | done | (with this row) | `pytest -q` **7688 passed, 1 skipped, 0 failed** (580.8 s); `ruff check .` clean, `ruff format --check` clean on the 8 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**; the Section A tests green. 4 new tests seen failing first (the changed header assertion too) | 2026-12-03 | **Windows:** `context_version` `699ad37b62e4` to `2635e4e129f3`; review prompt hash `03b03ddf76df` unchanged (roll `9d76e1d011b1` unchanged); `PROMPT_VERSION` `2026-12-b2.3` to `2026-12-b2.4`; brief prompt hash `932369385aa5` to `b184f937c2f4`. Rulings: (1) `ROLE` and `AMEND_ROLE` share one constant, `_AUTHORITY`, with R-6's exact sentences. (2) R-3: `plan_context.py` is in `CONTEXT_MODULES`; the context version is shared, so the **roll** review's window changes too, not only `cut` and `plan_cap`. *Cost if wrong:* one day of roll history sits in the old window. (3) `PlanCard.tsx:209` ("not applied while its rung is R0") is about `plan_cap` and true: it stays. The same card's description ("Record only: it changes no size, no gate and no order") and the API model's "record-only today" are not true of a stance reaching the review's cut; **left unchanged** because the plan rules out a web or API change, and said so in STATUS.md and SETUP.md §23. *Cost if wrong:* the web page overstates "record only" until reworded. (4) STATUS.md known limitation 8 now says the header and both roles must change again before `plan_cap` is promoted (the new text says the cap is not applied). (5) SETUP.md §23's "At R0 nothing a brief writes changes a size" was false and is replaced; the heading is now "What it changes before you promote it" |
| **Task 7** (overdue prints carry their date, R-4) | done | (with this row) | `pytest -q` **7689 passed, 1 skipped, 0 failed** (582.3 s); `ruff check .` clean, `ruff format --check` clean on the 2 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**. Both tests seen failing first | 2026-12-03 | **Window:** `context_version` `2635e4e129f3` to `6b6b38d8a7e7` (`event_facts.py` is a context module); review prompt hash `03b03ddf76df`, `PROMPT_VERSION` `2026-12-b2.4` and brief prompt hash `b184f937c2f4` unchanged. Rulings: (1) the line reads `Nov 25 08:30 ET: <title>, no actual yet`, the macro lines' `<Mon D> <HH:MM> ET: <what>` form. (2) The date is not added to the fact's `values`, as no dated line adds its day: a candidate or roll review may quote it (its references are every number the prompt shows), a brief item note that quotes it is dropped as ungrounded, as one quoting a macro release's day already is. *Cost if wrong:* a brief item is lost when its note names the print's day |
| **Section B entry** | passed | n/a | `run_intraday` at `amend.py:118`; `day_state` `:218`, `planned_names` `:283`, `thesis` `:466` in `brief_view.py`; `monotonic` in `start.py` at the listed lines. No operator stop (R-T8) | 2026-12-03 | none |
| **Task 2** (an amendment needs a brief) | done | (with this row) | `pytest -q` **7695 passed, 1 skipped, 0 failed** (586.3 s); `ruff check .` clean, `ruff format --check` clean on the 3 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**. 6 new tests: 5 seen failing first (the amendment-with-a-brief test passes before and after) | 2026-12-03 | (1) Spec §9.1, §9.3-9.4 and §10.7 read: every amendment amends "today's plan"; nothing lets one stand alone, so R-T3 stands and `day_state` is unchanged. (2) The guard runs before the amendment store and the triggers are read; the triggers stay unconsumed (corrected 2026-12-07 by the Task 5 review: no later brief takes them up, since a brief always plans the next session, so on a day with no brief they are never consumed). (3) The 08:45 check's amendment (`run_check`) does not go through `run_intraday` and already needs planned names. (4) An HP letter from an amendment now needs a brief too. *Cost if wrong:* on a day with no brief a held name's move or a market trigger gets no Claude call, and no amendment letter for HP (no buy, the safe side). (5) `has_brief` and `thesis` share one `WHERE` clause, `_PLAN_BRIEFS` |
| **Task 8** (a later regime move is still a trigger, R-5) | done | (with this row) | `pytest -q` **7696 passed, 1 skipped, 0 failed** (602.5 s); `ruff check .` clean, `ruff format --check` clean on the 3 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**. The new test and the changed "recorded once" assertion seen failing first (a move of both to CRISIS recorded nothing) | 2026-12-03 | (1) The dedup key of a regime row is `<INDEX>:<label>`; `record` gains `label=`. No column or constraint change, and rows already stored keep their old keys. (2) The stored labels become the last ones seen, written after the rows, so a failed write is compared and tried again. A move back to the morning's label is a trigger when no move to it was recorded that day. (3) The open's reclassification stays a trigger (R-C6's words), as ruled; Task 11's ruling (1) changes for `regime` only. (4) `recent`, `affected`, `consumed_trigger_id` and `triggers_after` read `kind`, `names` and ids, never `key`; the test covers the amendment readers and the pause's `recent`. *Cost if wrong:* a regime that flips on a threshold records up to one row per label per index a day; the amendment budget (two intraday calls) bounds the calls, and where the plan input applies (not at R0) a new row restarts a lot's 20-minute pause |
| **Task 3** (wall-clock deadlines in the launcher) | done | (with this row) | `pytest -q` **7699 passed, 1 skipped, 0 failed** (596.0 s; the files were unchanged between the edit at 16:53 and the run's end at 17:03); `ruff check .` clean, `ruff format --check` clean on the 4 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**; `py_compile scripts/start.py` ok; the launcher was not started. 3 new tests seen failing first (18 failures with the renamed keyword in the older tests) | 2026-12-03 | (1) Step 1: `data/eod_scheduler_state.json` holds `{"last_run": date}` and `data/mastermind_scheduler_state.json` holds `{"brief"|"check": date}`; no clock reading is persisted. (2) The keyword is `now` in all five helpers; the run loop passes `time.time()` to both ticks; the two grace loops stay on `time.monotonic()` (asserted by reading `start.py` with `ast`). (3) The amendment-poll spacing is wall clock too (the Interfaces list `_mastermind_due`). *Cost if wrong:* a backward system-clock step delays the next poll or deadline by the step; a forward step kills early. (4) The older tests' renames are in `tests/test_start_scheduler.py` and `tests/test_launcher_mastermind.py` (its `mono` helper argument is now `clock`) |
| **Task 9** (the macro actuals source and its alert, R-2) | done | (with this row) | `pytest -q` **7719 passed, 1 skipped, 0 failed** (586.8 s); `ruff check .` clean, `ruff format --check` clean on the 8 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**. 20 new tests seen failing first. **Live check** (read-only GETs through the new provider, plain headers): the 11-25 releases (47 of 49 US rows with an actual; the live `news.db`'s pending Core PCE m/m and Prelim GDP q/q, read `mode=ro`, resolve to 0.3% and 4.3%), the 12-02 releases (19 of 19), the 12-02 earnings calendar (39 rows); `/usr/bin/curl` (the launchd PATH's) answered 200 | 2026-12-03 | **Diagnosis** (read-only GETs, generic headers): `httpx` (HTTP/1.1) and `urllib` got 403 "Access Denied" from Akamai with the old browser headers, plain headers and none; `curl` got 200 with the browser headers (HTTP/1.1 and HTTP/2) and with `User-Agent: calendar-client/1.0` (its own default UA drew an HTTP/2 stream error). The refusal keys on the client, not on headers, date or protocol version. Rulings: (1) The change to the request: the system `curl`, plain headers (the browser masquerade, `Origin` and `Referer` are gone), `-q`, https only, no redirects, a size cap; httpx when there is no `curl`. No dependency and no key; `curl_cffi` browser impersonation was **not** used. *Cost if wrong:* it relies on the edge accepting `curl`, which it may stop doing; if the operator regards choosing a client the filter admits as getting round it, revert `_fetch` and pick another source (options: the keyless BLS API for CPI, PPI and payrolls only; yfinance's economic calendar, a POST this session was not allowed to try). (2) **Beyond the task text:** the collector's row choice is fixed in the same commit (`actual_row`), because restoring the source would have restored wrong figures: on the recorded 11-17 response the first-match rule gave "Retail Sales m/m" the core figure (0.6% for 0.2%), and on 11-13 "PPI m/m" got Core PPI's row. Own title first, then playbook key; several rows are narrowed by the schedule's previous, then consensus; still several, no actual. Replayed over the 17 releases of 11-05 to 11-25: only the Retail Sales actual differs (and PPI's consensus and previous). *Cost if wrong:* a release the old rule filled stays missing. (3) The warning is once an hour per calendar (economic and earnings share the transport and the breaker). (4) The watchdog check fails when a High release that prints a number is `econ_actuals_overdue_hours` (3, new `watchdog` key, in the example config) past due **and** `source_ok:econ_actuals` is that old or missing; one unmatched release while the source answers stays the news service's own warning; it re-alerts once per ET day, as `iv_history` does; a missing `news.db` is left to the `news` check; it is appended after the `value` check. (5) `tests/conftest.py` now refuses the calendar request in every test. (6) Not recovered: releases before 11-19 are outside the 14-day look-back |
| **Task 10** (an all-skipped cycle says so, R-8) | done | (with this row) | `pytest -q` **7727 passed, 1 skipped, 0 failed** (579.7 s); `ruff check .` clean, `ruff format --check` clean on the 2 touched Python files; `mypy src` clean (457 files); the nine fence files **137 passed**. Seen failing first: the five new skipped-cycle cases and the strengthened existing intraday test | 2026-12-03 | (1) The message is "no chain fetched this cycle: 30/30 names moved too little (chain re-fetch skipped)"; the clause is not appended to it. It keeps the "N/N names moved too little" words the existing test and operator know. (2) When every name was skipped but some were material (the chain fetch budget demoted them), it says "all 30 names were skipped" and claims nothing about movement. (3) It applies to a full sweep too (a universe of quiet dip-watch names). Fetches that failed, and a cycle with nothing fetched, failed or skipped, keep "market may be closed"; a covered-call screen with no shares still says that first, with the skip clause after it. (4) `How the scan works.md` gained a sentence |
| **Task 6 follow-up: the per-test folders filled the disk** | done | (with this row) | Targeted runs only, as the orchestrator ruled: the guard (40 tests) and the nine fence files **177 passed**; the guard plus `tests/test_[a-c]*.py` **1760 passed**, leaving only `template.db` and the outside-a-test folder (764 KB) in the stores folder; `ruff check .`, `ruff format --check` (2 files) and `mypy src` clean. The new test seen failing first ("a finished test's folder was kept", 42 folders left) | 2026-12-03 | **Defect in Task 6, mine:** each test kept its folder (a 0.8 MB copy of the database), about 8 GB a full run in pytest's temporary directory, which keeps three runs. The final audited run (started 18:29) filled the data volume (about 0.1 GB free around 18:33-18:36) while the daemons ran; I removed only the temporary folders my own runs made today (`pytest-1663` to `-1666`, verified by `stores0/template.db`; `pytest-1553` of 12-02 left), freeing about 12 GB. The live logs show no disk or database error since 18:00 (orchestrator and my read-only search), and the watchdog's checks stayed ok. Ruling: the fixture deletes the test's folder at teardown. The tests' own `tmp_path` files still accumulate, as before Task 6 (the same subset leaves 889 MB with the old fixtures, 709 MB with the new ones). That interrupted run produced no result |
| **Section C entry** | passed | n/a | Sections A and B's gates passed; `docs/archive/UNIVERSE_RESEARCH.md` and `config/breadth_constituents.yaml` exist | 2026-12-03 | none |
| **Task 4** (doc nits, amended) | done | (with this row) | Final full run on this tree, with the data audit: `pytest -q` **7728 passed, 1 skipped, 0 failed** (577.9 s, +2% on the baseline), **no access under `data/`**; `ruff check .` clean, `ruff format --check .` 1010 files; `mypy src` clean (457 files); the nine fence files **137 passed**. Disk for that run: 13.4 GiB free at the start, 11.3 GiB at the lowest and at the end; the run's temporary folder peaked at 2.1 GiB (the tests' own `tmp_path` files), the stores folder at 1.6 MB, leaving only `template.db` and the outside-a-test folder; 13 GiB free after removing that run's folder. No code file changed in this task | 2026-12-03 | (1) A-1 also fixed `SETUP.md`'s breadth paragraph ("it does not exist yet") and STATUS's Task 10a limitation, beyond the named lines. (2) A-2: both CLAUDE.md rows and README's broken link name `docs/archive/UNIVERSE_RESEARCH.md`; the comment in `strategist.py` is left, since any edit there changes the review prompt hash. (3) A-5: re-read 2026-12-03: 1,033 `hedge_quotes` rows (QQQ 411 on 7 sessions from 11-18, XND 622 on 6 from 11-20). (4) A-7: both cited tests did exist; `2f8b614` removed them with the pre-redesign roll generator (2026-10-11). The text now says so and names today's tests. (5) A-8: only the `scripts/` row was missing. (6) The volatility limitation's figures were rechecked from NVDA's stored closes: HV30 106 over the returns to 12-01, 52 without 11-20 and 11-23, 99 with 11-23 but not 11-20, so the text says one very large session can **nearly** double HV30. (7) The AC-power row is about AC power, with the 12-02/03 lid-closed-on-AC session as evidence. (8) A disk-space note in SETUP §9, ARCHITECTURE and STATUS follows the disk incident above |
| **Web plan card** (added by the operator, 2026-12-07) | done | (with this row) | Targeted: the card's test seen failing first; web suite **1725 passed** (163 files), `tsc --noEmit` and `next lint` clean, `tests/test_openapi_current.py` and `tests/test_web_fence.py` **25 passed**, ruff clean on the one Python file | 2026-12-07 | (1) The operator's request lifts the earlier "no web or API change" for this card and the route's description only. (2) The "Record only" word is removed rather than reworded: it was false for the card as a whole; the plan's own cap says it is not applied while its rung is R0 under "Where the plan would bind". (3) The sentence is worded as "may" and "in paper": a quarter of scans are plan-blind, and live is record-only. *Cost if wrong:* the card overstates the plan's reach while the `cut` rung reads R0 |
| **Task 5** (review, fix pass, merge) | done | `a152c0d` and the commit with this row | Opus (high) review of `50c0f8e..f3096e7`: **0 Critical, 0 Important, 5 Minor**; its targeted run 398 passed. Full gates on `a152c0d`: `pytest -q` **7730 passed, 1 skipped, 1 failed** (`test_activation.py::test_the_cli_shows_and_marks`: a fixed target date of 12-05 expired; neither the test nor its code is in the branch); after dating it from today that file **26 passed** (the full suite was not run again for a one-test change). `ruff check .` clean, `ruff format --check` clean on 32 files plus `tests/test_activation.py`, `mypy src` clean (457 files), the nine fence files **137 passed** | 2026-12-07 | (1) Minor 1 fixed, not only ledgered (a reproducible wrong figure; the change only narrows the match): a core release never takes a headline row's figure, or the reverse (3 tests, seen failing). (2) Minor 2 fixed: the Task 2 ruling's text. (3) Minor 3 **ledgered, not fixed**: `tests/test_store_isolation.py` scans `src/` only for new `data/` names; a new test of a script that names `data/` would not be caught. (4) Minor 4: between merge and restart the running `approval_service` stamps reviews with a context version that matches no window; restart right after the merge. (5) Minor 5: the new `econ_actuals` watchdog check runs the new code at once and may alert once before the restarted news service backfills; no `deadman_url` is configured. (6) The reviewer's declined-to-judge lines are accepted as set aside. (7) The operator said "start the review, merge and push" (2026-12-07), which answers Step 4; the restart was not asked of this session |

## Amendments (2026-12-03): the post-session review and the gate investigation

The operator asked for every fix to be implemented by one agent. This section **overrides** the tasks below where they differ.

**Run order.** 6 → 1 → 7 → 2 → 8 → 3 → 9 → 10 → 4. Task 5 stays the orchestrator's. Task 6 goes first so no later test run can touch live data.

- **R-T7 (gate investigation).** No change to any gate, threshold, weight or size.
- **R-T8 (operator, 2026-12-03).** One agent, all tasks, no stop between sections. It commits per task on `fix/preopen-touchups`; no merge, no push.

### Gate investigation (why nothing passed on 2026-12-02): intentional

26 of 26 cycles ran and no candidate passed. 890 verdict rows failed **only** the fair-value floor (`premium_below_fair_value`); the 26 that reached the risk gate failed `iv_rv_below_minimum` (AVGO also `earnings_blackout`). Checked: (1) stored floors reproduce from Black-Scholes at HV30 plus 10% at the live spot (NVDA, QQQ); (2) the price history agrees with `research.db`, and IBKR live quotes confirm the 23 Nov gap (NVDA 161-170 against a cached close of 125.53, BE 175.5 against 142.45); (3) private `income`, `iv`, `cash_secured_put`, `ideal_zone` and `liquidity` blocks equal the examples; (4) on history to 12-01 every one of the 30 names has stored IV / RV20 below the 1.05 floor, and only BAC has IV at or above HV30. Both gates compare today's implied volatility with backward-looking realised volatility that still holds the November sell-off and rebound. One property is the operator's to rule, not a defect: two sessions (11-20, 11-23) double NVDA's HV30 (106 against 51 without them). The 11-23 return leaves the 20-return window about 12-23 and the 30-return window about 2027-01-08. The seven dip-watch names with no chain that session are the documented seed-only rule.

### Task 6: Tests never read or write the checkout's live data (R-1) · first

**Evidence.** `tests/conftest.py:50-59` (`_clear_daily_caches`) calls `cache.clear_all()`, which deletes `fundamentals_cache` and `sentiment_cache` (`src/common/cache.py:43-44`) in the configured database; no autouse fixture redirects the trading database. `tests/test_event_facts.py::test_no_earnings_history_says_n_0` reads live IV and fails in the main checkout.

- [x] By default, every test's trading database is a temporary one with the schema in place, set up **before** `_clear_daily_caches` runs, with the storage engine globals reset. Existing `db`, `client` and similar fixtures still override it.
- [x] Audit every other store and file a test can reach by default (research, spreads, value, news, mastermind, contracts, and files under `data/`), and redirect any that is not already. State what you found.
- [x] A guard test fails if a default path resolves inside the checkout's `data/`. Seen failing first. Keep the full suite's run time within about 20% of the baseline.
- [x] Docs where the test conventions are described.

### Task 1 additions (R-3, R-6)

- **R-3.** The B1 review window is (model, effort, prompt hash of `strategist.py`, `context_version`, prereg). `plan_context.py` is in neither digest, so a header edit opens no window (reproduced). Add `"src/claude/plan_context.py"` to `fact_context.CONTEXT_MODULES`, with a failing test first. Section A's exit gate then holds: `context_version` and the brief prompt hash change; the review prompt hash does not.
- **R-6.** `ROLE` and `AMEND_ROLE` may not say the plan reaches the reviewer of *each* put (`mastermind.holdout_pct` 25; the Ollama reviewer gets none). Use "Your plan may be shown to the reviewer of a new put, whose cut Python can apply (down only, never up); the plan's own cap on a name is recorded, not applied." The test string is `may be shown to the reviewer`.

### Task 7: Overdue prints carry their date (R-4)

`src/reporting/event_facts.py:311` renders `"{title} {HH:MM} ET: no actual yet"`; on 12-02 the brief was shown 11-25 prints that read as that day's. Put the date in the text, in the form the block's other dated facts use; check `src/common/grounding.py` treats it as they are treated. Failing test first. `src/reporting/` may not contain the dotted reasoning-layer package name.

### Task 8: A later regime move is still a trigger (R-5)

The approval loop runs `mastermind_triggers.detect` (`approval_service.py:2321`) before the cycle's scan, so the day's baseline is yesterday's record. On 12-02 the scan's daily reclassification was recorded as two intraday `regime` triggers, and `record` dedups on (kind, index, day) against the morning labels (`mastermind_triggers.py:71, :135`), so a later move that day records nothing (reproduced: both to CRISIS, nothing).

**Ruling.** The open's reclassification stays a trigger (the brief did not see it: R-C6's words). Every later move to a label not yet recorded for that index that day is also a trigger: compare with the last labels seen and put the new label in the dedup key. This changes Task 11's ruling (1) for `regime` only. Amendment budgets bound the calls. Check `recent`, `affected`, `consumed_trigger_id` and the pause still read the rows correctly. Failing test first; the existing "recorded once" assertion changes to match this ruling.

### Task 9: The macro actuals source and its alert (R-2)

**Evidence.** `news_state` `source_ok:econ_actuals` is `2026-11-10T11:10:14Z`; no High-impact print since has an actual; `api.nasdaq.com/api/calendar/economicevents` answered 403 to the backend's headers for three dates on 12-03; `src/data/nasdaq_backend.py:54` logs it at DEBUG; the watchdog's news check is a heartbeat only. `src/mastermind/check.py::_surprises` needs an actual, so the 08:45 print flag cannot fire.

- [x] Diagnose the 403 with read-only GETs of public endpoints (generic client headers, nothing personal in any request).
- [x] If a change to the request or to a keyless public source is **verified live** to return actuals, make it behind the existing provider protocol, with parser tests on a recorded, trimmed response. If nothing can be verified, change no source, add no API key or dependency, and say so plainly with the options.
- [x] Either way: a rate-limited WARNING when the source refuses, and a watchdog check that alerts when a High-impact print that expects a number is well overdue and `source_ok:econ_actuals` is stale. Read `news.db` only through the read-only engine and shared queries (news fence). Failing tests first; no test reaches the network.
- [x] Docs: STATUS.md, ARCHITECTURE.md, SETUP.md troubleshooting, and config examples if a key is added.

### Task 10: A cycle that skipped every name says so (R-8)

In the 03:30 cycle the materiality gate skipped 30 of 30 and Telegram read "no option chain data returned this cycle — market may be closed" (`src/orchestrator/scan.py:1289`). When nothing was fetched because every name was skipped, say that (once, not twice with the suffix already appended). Keep the outage wording for real failures. Failing test first.

### Task 4 additions (R-7, R-9, gate)

- A-5 figures are now 1,033 `hedge_quotes` rows (QQQ 411 on 7 sessions, XND 622 on 6): re-read them before writing.
- A-8: `value_claude` is mentioned in ARCHITECTURE.md's value section; only the `scripts/` table row is missing.
- The troubleshooting row is about **AC power**. On 12-02/03 the lid was closed on AC from 00:13 and the EOD and brief ran; on 11-30 a lid-close on battery lost the day.
- STATUS.md known limitations: after a volatility spike the two realised-volatility gates can block all opening premium for weeks, and a single large session can double HV30 (the gate investigation's figures). Do not list C-2/R-5 as deferred; it is fixed here.

## Audit record (2026-12-02, three reviewers, read-only, then a rebuttal round)

**Verdict of all three:** conditional go. The code, the private configs and the migration path will not break at the restart or the open; no path was found where a Claude, Ollama, malformed, stale or missing output can raise a size, touch a close, a roll or a covered call, or block the scan or send path. Conditions were two operator actions: AC power, and the restart (done).

**Checked and working (what the reviewers verified, with how).** Every repo path the four plans name exists; all 62 test names the plans and docs cite exist (305 fence and rung tests and 354 Mastermind, HP and plan-input tests re-ran green); the operator's real private configs load through the new code with no error and differ from the examples only by the absent `hedge.hp.*` (defaults equal the example, HP off); `init_db()` on a copy of the live database added only `hedge_hp_menus` and `hedge_hp_decisions` (twice, 0.02 s, no row loss); `plan_view`, `brief_view` and `plan_context` read "no plan" without `data/mastermind.db` and no reader creates it; the first brief's inputs built on a database copy in 5.3 s (243 facts, about 4.6k tokens of a 40k limit, no Claude call); all 456 `src` modules import with the private config and 67 scripts compile; the logs show no plan-related traceback (IBKR 1100/1102 flaps, Telegram polling and yfinance only); 4 canary and gate rows (all pass, the P7 gate shut at 4 of 10 sessions) and hedge quotes priced for XND and QQQ on 7 sessions. No finding touched the Rules Engine, the sender, the sizing or the fences.

**Findings, with the grade they ended at after the argument.**

| ID | Finding | Final grade | Disposition |
|---|---|---|---|
| B-1 = C-5 | The Mac was on battery (23% at 21:15, 21% at 21:25); on 30 Nov the lid closed on battery mid-session and the EOD hung ~16 h; no canary, mandate or P7 row for that day | **BLOCKER (operator)** | Operator: AC power, lid open. SETUP note in Task 4 |
| B-2 | `./ibkr restart` mandatory: daemons ran `ee953d9` (Part 1) from 12:04 and had read the config before `mastermind.enabled: true` | Required (operator) | **Done 21:24** |
| C-1 | `cut` ships at **R1** (`src/storage/claude_rungs.py:50`; no stored rung row), so Claude's review cut applies in paper (12 `claude_cut` rows, newest 2026-11-30), and from the first brief the reviewer prompt carries each name's plan stance ("up to 0 new lots"). A and B had wrongly said "both rungs read R0, nothing changes a size" and retracted it. C withdrew it as a code defect (spec D1 designs it; the 25% plan-blind holdout measures it; pre-registration §9 leaves such puts out of the `binds_where_review_did_not` bar on purpose) | Wording defect + operator re-confirmation | **Operator kept it (R-T1)**; Task 1 fixes the wording |
| C-2 | `run_intraday` (`src/mastermind/amend.py:118-137`) needs no brief: a held name's 2-ATR move fires an amendment (up to 2 Opus calls) even when no brief exists, and `brief_view.day_state` then counts an amendment-only day as "plan" | A: SHOULD-FIX; B, C: NIT. Orchestrator: fix (R-T3) | Task 2 |
| B-4 = C-4 (part) | The supervisor's EOD and Mastermind kill timers, the amendment-poll spacing and the stop grace use `time.monotonic()` (`_supervise_eod` `:381`, `_supervise_mastermind` `:518`, the poll spacing `:483`, the grace loops `:270, :642`, fed by the call sites `:723, :737`), which stops during sleep, so a run that straddles a sleep is never killed on time | SHOULD-FIX after the open (A, C); NIT (B). Orchestrator: fix the two child deadlines (R-T4) | Task 3 |
| B-3 | `mastermind.model` is the alias `opus`; `mm_briefs` stores the alias, not the resolved model | NIT (pre-registration §12 accepts the alias; `claude.model` is already pinned) | Operator choice, no task (R-T5) |
| A-1 | STATUS.md:710, :1062 and SETUP.md:2616 say `config/breadth_constituents.yaml` does not exist; it does (101 tickers, 2026-11-17) | NIT (doc) | Task 4 |
| A-2 | CLAUDE.md's doc table points at a root `UNIVERSE_RESEARCH.md` that lives in `docs/archive/` | NIT (doc) | Task 4 |
| A-5 | STATUS.md:537 and :601 still say XND returns error 354 and the QQQ menu is empty; both now price | NIT (doc) | Task 4 |
| A-7, A-8 | STATUS.md:3167 cites two tests that do not exist; `scripts/value_claude.py` is not in ARCHITECTURE.md | NIT (doc, not from the four plans) | Task 4 |
| A-3 | `mastermind_triggers.detect` makes yfinance 5-minute-bar calls inside each 15-minute cycle with no wall-clock limit (a thread inside a try, with a breaker and a ~10 s provider timeout) | NIT (A and C regraded it; B kept SHOULD-FIX) | Deferred |
| A-4 | No EOD for sessions 11-24, 11-25, 11-27 (the operator stopped the launcher 11-24 23:37 to 11-25 19:24 and 11-25 23:13 to 11-28 23:48; the launcher re-runs a missed EOD only on the same ET day) and 11-30 (sleep). Not an IBKR flap (A's first guess, retracted) | Observation; explains P7 at 4 of 10 and 1 episode row | None (operator stops are not defects) |
| A-6, B-8 | Private `risk_limits.yaml` lacks `hedge.hp.*` | NIT | Operator: add the block only when enabling HP |
| C-3 | A paused lot returns only when a later scan regenerates it (up to the 120-minute full scan, not `pause_minutes`) | NIT, latent (only after `plan_cap` is promoted) | Deferred |
| C-4 (rest) | A killed Mastermind run, a killed EOD or a daemon killed mid-call leaves its `claude -p` child running (SIGTERM/SIGKILL to the parent only; no process group) | NIT | Deferred |
| B-5, B-6, B-7 | The B1 record effectively starts 2026-12-01; no watchdog check for Mastermind failures; the restart opened a new B1 window (`context_version` `5de526d3db4d` to `699ad37b62e4`) | NIT / INFO | Deferred; window rule in R-T1 |

**Disputes and who won.** (1) *Is the plan "recorded, never applied"?* A and B said yes; C proved `cut` reads R1 and the orchestrator confirmed it in `claude_rungs.py:50`; A and B retracted. (2) *Is C-1 a defect?* C withdrew it after reading D1 and pre-registration §9/§12/§14: by design, with false wording. (3) *Does a pin of `mastermind.model` matter?* A and B withdrew SHOULD-FIX; C agreed it is optional. (4) *Did IBKR flaps cause the missing EODs?* No: operator stops and one sleep (A retracted). (5) *Is C-2 more than a nit?* Not settled by the reviewers (A: SHOULD-FIX; B, C: NIT); the orchestrator rules in R-T3.

## Rulings made up front

- **R-T1 (operator, 2026-12-02): keep the plan visible to the reviewer and `cut` at R1; fix the wording.** The operator chose "Keep it, fix the wording" over demoting `cut` to R0 and over hiding the plan until `plan_cap` is promoted. The spec's D1 and the 25% plan-blind holdout stand. *Cost:* Task 1 changes the reviewer's prompt text and the brief's prompt, which opens one new B1 `cut` window (the reviewer prompt) and one new `plan_cap` window (the brief prompt hash); on 2026-12-02 the record holds one review and no brief, so little is lost. Do not change those texts again without weighing the same cost. STATUS.md:467 item 8 had deferred this wording to "before `plan_cap` is promoted"; the operator pulled it forward.
- **R-T2: C-1 is not a code defect.** What it means for the operator, said plainly: with `cut` at R1, `apply_in_paper` true and `plan_cap` at R0, a plan stance such as "up to 0 new lots" can lower a CSP's contract count **only through the review's own cut** (down only, under the cut's breaker, never above the deterministic size, never a close, a roll or a covered call). `plan_cap`'s own cap is still recorded, never applied.
- **R-T3: an amendment needs a brief (Task 2).** Amendments exist to amend a brief (spec §9.4); with `cut` at R1 an amendment-only "plan" could cut a CSP although no brief was written. Read §9.3-9.4 first (Task 2, Step 1): if the spec intends an amendment to stand alone, stop, do not change `run_intraday`, and record the ruling (then make `day_state` say "amended", not "plan").
- **R-T4: the supervisor's child-process deadlines use the wall clock (Task 3).** The deadline's purpose is "do not let this child outlive its window", which is real time. *Cost if wrong:* an EOD that straddled a long sleep and would have recovered is now killed on wake (today it is also lost, only later). The EOD is still not re-run the same day after a timeout kill; that stays as it is (deferred).
- **R-T5: pinning `mastermind.model` is the operator's choice, not a task.** Each Mastermind run is a fresh process that re-reads `settings.yaml`; if pinned (`claude-opus-5-5`, as the spreads picker already uses), do it **before the first brief at 17:30 ET (06:30 local Thu)**, or the pin opens a window after it.
- **R-T6: not built, on purpose (Deferred minors).** C-3 (latent until promotion); C-4 and the `start_new_session` / `os.killpg` change (touches every headless call; the orphan finishes on its own); A-3's `detect` timeout; a same-day EOD respawn after a timeout kill; B-6's watchdog check; B-5. Each is listed in STATUS.md's known limitations by Task 4.

## Global Constraints

- Paper only. No change to the Rules Engine, `claude_cut`, `plan_view`, the sender, `approval.py`, the hedge package or any fence file's rules. If a fence test needs editing, stop and ask.
- No Claude call in any test: the CLI is stubbed as in the existing Mastermind tests.
- Never import or run a `scripts.run_*` service module; never run `scripts.run_mastermind` against the live database; use tests and database copies. Never `git add` a private config, `data/`, or anything holding an account id.
- Never edit `docs/runs/run-2/preregistration-mastermind-b2.md` or `-b1.md` (a change is a new version file).
- `src/reporting/` must not contain the dotted reasoning-layer package name, even in a docstring (`tests/test_web_fence.py::test_reporting_never_imports_the_enrichment_loop` is a substring check).
- Work only in the worktree `.claude/worktrees/preopen-touchups` on `fix/preopen-touchups`.

## Review Focus

1. **Every new sentence is true.** The header, `ROLE` and `AMEND_ROLE` may not say or imply that `plan_cap` is applied, that Python applies a stance itself, or that the plan changes a close, a roll or a covered call; and may not still say "recorded, not applied" about the plan as a whole.
2. **An amendment with a brief is unchanged.** The guard must not stop the amendment a brief's day is entitled to, including the 08:45 check's own amendment (`run_check` path) and a trigger consumed after a failed run.
3. **No monotonic value persisted or mixed.** Every `now` handed to `_supervise_eod`, `_eod_tick`, `_supervise_mastermind`, `_mastermind_due` and `_mastermind_tick` and every stored start time (`eod_start_time`, `start_time`, `last_amend_poll`) comes from `time.time()`; none is written to `data/eod_scheduler_state.json` or `data/mastermind_scheduler_state.json` or compared with a monotonic reading.
4. **The doc rows say what the code does**, in the same words in CLAUDE.md, STATUS.md, ARCHITECTURE.md and SETUP.md.

## File structure

| File | Task | Change |
|---|---|---|
| `src/claude/plan_context.py` | 1 | The `=== PLAN ===` header text |
| `src/mastermind/prompts.py` | 1 | `ROLE`, `AMEND_ROLE`, `PROMPT_VERSION` to `2026-12-b2.4` |
| `CLAUDE.md`, `STATUS.md`, `ARCHITECTURE.md`, `SETUP.md` | 1, 4 | Wording rows; doc nits; known limitations; the AC-power note |
| `src/mastermind/amend.py`, `src/common/brief_view.py` | 2 | `has_brief`; the guard in `run_intraday` |
| `scripts/start.py` | 3 | Wall-clock `now` for the child deadlines |
| `tests/test_plan_context.py`, `tests/test_mastermind_brief.py`, `tests/test_mastermind_check.py` (the amendment poll's tests), `tests/test_start_launcher.py` and `tests/test_launcher_mastermind.py` | 1-3 | One failing test per change first |

---

# Section A: Say what the plan does (Task 1) · model: sonnet (effort high)

**Entry checks.**
1. A0 done; the baseline row is in the Progress log.
2. `grep -n "Python applies none of it today" src/claude/plan_context.py` prints `:85`; `grep -n "recorded, not applied" src/mastermind/prompts.py` prints `:24` and `:29`; `sed -n 50p src/storage/claude_rungs.py` shows `"cut": Lever("cut", ("R0", "R1"), "R1", ...`.

**Reads:** this plan's R-T1, R-T2; spec D1; `docs/runs/run-2/preregistration-mastermind-b2.md` §9, §12, §14; `src/claude/plan_context.py`; `src/mastermind/prompts.py`; CLAUDE.md's `claude_cut` second-input paragraph and Mastermind paragraph; STATUS.md:408 and :467; ARCHITECTURE.md:270.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_plan_context.py tests/test_mastermind_brief.py tests/test_mastermind_context.py tests/test_mastermind_b2_fence.py tests/test_mastermind_b1_fence.py` green; the two stamps from A0 recorded again (both changed, by design).

### Task 1: The reviewer and the planner are told the truth

**Files:** Modify `src/claude/plan_context.py`, `src/mastermind/prompts.py`, `CLAUDE.md`, `STATUS.md`, `ARCHITECTURE.md`, `SETUP.md` (§23); tests in `tests/test_plan_context.py` and `tests/test_mastermind_brief.py`.

**Interfaces:** none new. The exact texts:
- Header (`plan_context._render`): `=== PLAN (written by a language model at HH:MMZ; context for you, not a Python fact. Python applies none of it itself: only the cut you return can lower a size) ===`
- `ROLE`: `"You plan tomorrow's session for a cash-secured put and covered call book. Python decides every order. Your plan is shown to the reviewer of each new put, whose cut Python can apply (down only, never up); the plan's own cap on a name is recorded, not applied."`
- `AMEND_ROLE`: the same two sentences after `"... flagged the names below. Python decides every order."`
- `PROMPT_VERSION = "2026-12-b2.4"`.
- Docs, one statement in the same words everywhere: *`plan_cap` ships at R0, so the plan's own cap is recorded, never applied; the plan's stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut` rung (R1 shipped, paper), so a stance can lower a CSP only through that cut.*

- [x] **Step 1: Write the tests.** `tests/test_plan_context.py::test_the_plan_header_says_only_the_reviewers_cut_can_lower_a_size` (the rendered block's first line contains `only the cut you return` and not `applies none of it today`); `tests/test_mastermind_brief.py::test_the_roles_say_the_plan_reaches_the_reviewer` (`ROLE` and `AMEND_ROLE` contain `shown to the reviewer`, contain `the plan's own cap on a name is recorded, not applied`, and neither says `today it is recorded`); `::test_the_prompt_version_was_bumped` (`PROMPT_VERSION == "2026-12-b2.4"`).
- [x] **Step 2: Run** them. Expected: FAIL (3).
- [x] **Step 3: Implement** the three text changes. Fix any existing test that pins the old strings (`grep -rn "recorded, not applied\|applies none" tests/`), changing the expected text only.
- [x] **Step 4: Docs.** CLAUDE.md (the `claude_cut` second-input paragraph's "so today the plan input is recorded (`plan_cap_records`), never applied" and the Mastermind paragraph: add the statement above; keep "no other plan field reaches an order"); STATUS.md:408 area (same statement) and :467 item 8 (the header wording is now done: replace the item with the statement and a note that the wording changed on this date); ARCHITECTURE.md:270 and the Mastermind section; SETUP.md §23 (one sentence where the plan card or the PLAN block is described). `web/features/claude-context/PlanCard.tsx:209` ("it is not applied while its rung is ...") is about `plan_cap` and stays if still true; read it and rule.
- [x] **Step 5: Run** Step 1's tests with the exit gate's list. Expected: PASS. Record `context_version()` and `prompt_hash()` before and after in the Progress log row (the new windows).
- [x] **Step 6: Commit** `fix: say that the plan reaches the reviewer and the review's cut applies in paper` (with this plan file).

---

# Section B: Amendments and deadlines (Tasks 2-3) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section A's exit gate passed and the operator answered the stop.
2. `grep -n "def run_intraday" src/mastermind/amend.py` prints `:118`; `grep -n "def day_state\|def planned_names\|def thesis" src/common/brief_view.py` prints `:218`, `:283`, `:466`; `grep -n "monotonic" scripts/start.py` lists `:270, :272, :364-:559` (the `now_monotonic` parameters of `_supervise_eod`, `_eod_tick`, `_mastermind_due`, `_supervise_mastermind`, `_mastermind_tick`), `:642, :644, :723, :737`.

**Reads:** this plan's R-T3, R-T4; spec §9.3-9.4; `src/mastermind/amend.py`; `src/common/brief_view.py:200-310, :461-483`; `scripts/start.py:255-290, :355-560, :630-745`; `tests/test_start_launcher.py`, `tests/test_launcher_mastermind.py`; the amendment poll's tests in `tests/test_mastermind_check.py` (`amend.run_intraday(MIDDAY)` at `:503-551`).

**Exit gate.** G1-G4; `python -m pytest -q tests/test_mastermind_check.py tests/test_mastermind_triggers.py tests/test_start_launcher.py tests/test_launcher_mastermind.py tests/test_mastermind_b2_fence.py` green.

### Task 2: An intraday amendment needs a brief

**Files:** Modify `src/common/brief_view.py` (add `has_brief`), `src/mastermind/amend.py` (`run_intraday`); tests in `tests/test_mastermind_check.py`.

**Interfaces:** `brief_view.has_brief(day: date) -> bool`: True when a CLI brief (`kind = 'brief'`, `backend = 'cli'`, `failed = 0`) exists for plan day *day*, sharing `thesis`'s WHERE clause; False, never raising, on an unreadable store (same `log.warning(_UNREADABLE, ...)` pattern). `run_intraday` returns 0 before it reads the triggers when `not brief_view.has_brief(day)`; it consumes nothing and calls no model.

- [x] **Step 1: Read spec §9.3-9.4.** If it says an amendment may stand without a brief, stop, ledger the ruling (R-T3's fallback) and skip to Task 3.
- [x] **Step 2: Write the tests:** `test_no_brief_no_intraday_amendment` (a held name's trigger today, no brief row: `run_intraday` returns 0, the stubbed CLI is never called, `consumed_trigger_id(day)` is unchanged); `test_with_a_brief_the_intraday_amendment_still_runs` (the same trigger with a brief that planned the name: the amendment runs as before); `test_a_failed_brief_is_no_brief` (`failed = 1` brief: returns 0); `test_has_brief_reads_unreadable_store_as_false`.
- [x] **Step 3: Run** them. Expected: FAIL (the first three; the fourth for the missing function).
- [x] **Step 4: Implement** to the Interfaces. The existing `amend.run_intraday(MIDDAY)` tests in `tests/test_mastermind_check.py` (`:503-551`) may run with no brief: give each a brief row through the file's own fixture, changing no assertion.
- [x] **Step 5: Run** Step 2's tests with the exit gate's list. Expected: PASS.
- [x] **Step 6: Commit** `fix(mastermind): an intraday amendment needs a brief`.

### Task 3: The launcher's child deadlines use the wall clock

**Files:** Modify `scripts/start.py`; tests in `tests/test_start_launcher.py` and `tests/test_launcher_mastermind.py`.

**Interfaces:** `_supervise_eod`, `_eod_tick`, `_supervise_mastermind`, `_mastermind_due` and `_mastermind_tick` take `now` (a `time.time()` reading) in place of `now_monotonic`, and the run loop passes `time.time()` at `:723` and `:737`; the stored `eod_start_time`, `start_time` and `last_amend_poll` are wall-clock readings. The two grace loops (`:270-272`, `:642-644`) are seconds-long and stay on `time.monotonic()`.

- [x] **Step 1: Check** what `data/eod_scheduler_state.json` and `data/mastermind_scheduler_state.json` persist (`EOD_STATE_FILE` `:115`, `MASTERMIND_STATE_FILE` `:121`): a monotonic reading must never be written there; record the finding. If one is, stop and ask.
- [x] **Step 2: Write the tests:** `test_an_eod_past_its_timeout_in_wall_clock_is_killed` (start at `t0`, `now = t0 + 16 * 3600`, timeout 60 min: the kill branch fires); `test_a_mastermind_run_past_its_timeout_in_wall_clock_is_killed`; `test_the_run_loop_clocks_the_child_deadlines_by_the_wall_clock` (read `scripts/start.py` as text: `time.monotonic()` appears only in the two grace loops; the calls to the tick helpers pass `time.time()`). Rename the keyword in every existing test that passes `now_monotonic=` (`grep -n now_monotonic tests/`).
- [x] **Step 3: Run** them. Expected: FAIL (the third; the first two fail on the renamed keyword).
- [x] **Step 4: Implement** the rename and the two call sites.
- [x] **Step 5: Run** `tests/test_start_launcher.py tests/test_launcher_mastermind.py tests/test_mastermind_b2_fence.py` and `python -m py_compile scripts/start.py`. Expected: PASS. Do not start the launcher.
- [x] **Step 6: Commit** `fix(launcher): time the EOD and Mastermind children by the wall clock, not the sleep-stopped monotonic clock`.

---

# Section C: Doc nits (Task 4) · model: sonnet (effort high)

**Entry checks.** Sections A and B's exit gates passed; `ls docs/archive/UNIVERSE_RESEARCH.md config/breadth_constituents.yaml` both exist.

**Reads:** STATUS.md around `:537, :601, :710, :1062, :3167`; SETUP.md `:2616` and its troubleshooting table; CLAUDE.md's documentation table; ARCHITECTURE.md's `scripts/` folder guide.

**Exit gate.** G1-G4 (docs only: pytest, ruff, mypy stay green; no code file changed in this task).

### Task 4: The docs match the system

**Files:** Modify `STATUS.md`, `SETUP.md`, `CLAUDE.md`, `ARCHITECTURE.md`.

- [x] **Step 1: A-1.** STATUS.md:710 and :1062 and SETUP.md:2616: `config/breadth_constituents.yaml` exists (101 tickers as of 2026-11-17); the operator to-do is to refresh it after the December Nasdaq-100 reconstitution.
- [x] **Step 2: A-2.** CLAUDE.md's doc table: the `UNIVERSE_RESEARCH.md` row names its real path (`docs/archive/UNIVERSE_RESEARCH.md`), after `grep -rn "UNIVERSE_RESEARCH" src/ CLAUDE.md` confirms what `src/claude/prompts/strategist.py` and the table say; change a path, not a rule.
- [x] **Step 3: A-5.** STATUS.md:537 and :601: XND and QQQ both price in `hedge_quotes` (825 rows on 7 sessions as of 2026-12-02); the error-354 text becomes history.
- [x] **Step 4: A-7, A-8.** STATUS.md:3167: remove or correct the two citations of tests that do not exist (`tests/test_drain_roll.py::test_an_in_flight_roll_is_caught_even_when_no_longer_top_ranked`, `tests/test_roll_pipeline.py::test_defensive_roll_reads_position_delta_from_the_chain`; find the real names with `grep`); ARCHITECTURE.md's `scripts/` guide gets a `scripts/value_claude.py` entry.
- [x] **Step 5: Known limitations (STATUS.md).** One line each for the deferred minors in R-T6 (C-3, C-4, A-3, the same-day-only EOD catch-up, B-6, B-5), each with its one-line cost.
- [x] **Step 6: SETUP.md troubleshooting row.** "The Mac sleeps or runs on battery mid-session and the EOD or a Mastermind run never finishes": run on AC with the lid open (`caffeinate -s` holds only on AC); on 2026-11-30 a clamshell sleep on battery lost that day's EOD, canary, mandate and P7 rows; the deadlines are wall-clock since this plan.
- [x] **Step 7: Run** G1-G4. **Commit** `docs: stale paths, the XND/QQQ capture, known limitations and the AC-power note`.

---

# Section D: Review and merge (Task 5) · model: opus (high) review; sonnet (high) fix pass

### Task 5: The review, the fix pass and the merge question

- [x] **Step 1:** Spawn **one opus** subagent at **high** effort with superpowers:requesting-code-review over `main..fix/preopen-touchups`, this plan's Review Focus verbatim, and the Progress log's rulings. It reads the diff and the code around it; it does not edit.
- [x] **Step 2:** Confirm every finding in code yourself; grade by effect; Critical and Important go to **one** sonnet (high) fix pass, each fix RED→GREEN, full gates after; Minor is ledgered in the Progress log.
- [x] **Step 3:** Full gates (G1-G4) on the worktree head; record counts.
- [x] **Step 4: Ask the operator before merge or push**, naming the merge window (the merge-window rule above), that main is public, and that one `./ibkr restart` follows the merge. On "merge": `git merge --ff-only fix/preopen-touchups` from the main checkout **inside the window**, then the restart, then `ps` start times after the merge commit and one line of `./ibkr logs mastermind`.
- [ ] **Step 5:** Remove the worktree and branch after the merge.

---

## Operator to-dos (not code)

1. **AC power, lid open, before every session.** Pending as of 21:25 on 2026-12-02 (21% on battery).
2. `./ibkr restart` for today's open: **done 21:24**. A second restart follows Task 5's merge.
3. Optional, **before the first brief (17:30 ET = 06:30 local Thu)**: set `mastermind.model: claude-opus-5-5` in the private `config/settings.yaml` (R-T5). No restart needed.
4. Watch the first session: `./ibkr logs mastermind` (the 08:45 ET check writes an `ok` row and creates `data/mastermind.db`; the first brief runs at 17:30 ET), the "Today's plan" card on `/more/claude` (never seen in a browser), and `python -m scripts.claude_usage` (the B1 usage check due 2026-12-02).
5. Carried from the four plans, none needed for the open: the ThetaData spreads backtest, the E10 and H5 research replays, the `calibration_ruled` ruling, the weekly claim audit (0 samples; four passing weeks are the original condition for `plan_cap`), the BLS macro-date spot-check, refresh `config/breadth_constituents.yaml` after the December Nasdaq-100 reconstitution.
6. HP stays off. Enabling later needs: the `hedge.hp` block in the private `risk_limits.yaml` (absent today, defaults equal the example), `python -m scripts.hp start --yes`, `hedge.hp.enabled: true`, the P7 gate open (4 of 10 sessions on 2026-12-02), and the owed HP re-review (15 of the last 20 captured sessions with a priced XND item).
