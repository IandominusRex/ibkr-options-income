# Mastermind B2: Brief and Authority Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task (one Sonnet subagent per section on the labelled effort, with a stop between sections: the operator's token-light method). The plan has two parts. **Part 1 (Sections A to F)** needs no gate beyond B1 running: it is built, reviewed and merged record-only, with `mastermind.enabled: false` shipped. **Part 2 (Sections G and H)** is the hedge's half (C1 and HP) and opens only when its entry checks name their gates as met. Every section opens with **entry checks** that must all pass before its first task starts. **Task 18 (web) starts by invoking the `da-vinci` skill**, and so does any subagent given it (say so in its prompt). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Mastermind's daily cycle record-only (spec §9: the ~17:30 ET post-close brief, the 08:45 ET deterministic pre-open check, conditional amendments, the call governor), its own database and process, the trading path's one view of the plan (`plan_view`), the plan's cap as the second input to the `claude_cut` clamp (shipped at R0: logged, never applied), the plan-blind holdout, the R0 shadow on blocked lots and repair proposals, the probability guardrail, and, behind their gates, the C1 stance and Claude's paper put budget (HP), with the hard lines and the HP exception written into CLAUDE.md.

**Architecture:** `src/mastermind/` (enrichment) is a one-shot process (`scripts/run_mastermind.py --kind brief|check|amend`) the launcher schedules like `scripts.run_eod`; it reads the B1 fact layer and the trading DB read-only, reaches Claude only through `src.claude.cli` (slim, from `mastermind.workdir` outside the repo) and writes only `data/mastermind.db` (`MastermindBase`). The trading path reads the plan only through `src/common/plan_view.py` (`mode=ro`, imports only config, returns clamped ints, enums and letters for today's ET date), at queue time in the sender and again at send time in `process_queued_orders`; everything else reads it through `src/common/brief_view.py`. The plan cap enters `regime_limits.claude_cut` as `min(det, review_cut, plan_cap)` and applies only while a new `plan_cap` rung (B1's `claude_rungs`) and the `cut` rung both read above R0; B2 ships `plan_cap` at R0. HP sends through the existing hedge executor with `hedge:claude:<id>` refs, gated by `validate_hedge` (HP's own terms) at decision and send time, paper only, and only while the P7 gate is open.

**Tech Stack:** Python 3.12, ib_async, SQLAlchemy/SQLite, Pydantic, pytest, python-telegram-bot, FastAPI; Next.js 15 / React 19 / Tailwind v4 / Vitest for Task 18.

**Spec:** `docs/superpowers/specs/2026-11-12-mastermind-design.md` revision 5 (§ numbers below are its sections; §16.0 is the authoritative ruling table). B2 implements §9 (all), §10.1, §10.5, §10.6 C1, §10.7, §11.2 (the holdout), §11.3 revision 4, §11.4, §11.11 (C1), §11.12, §12, §13, §3 into CLAUDE.md (D10, D22) and §7's endorsement. It builds on Plan B1, `docs/superpowers/plans/2026-11-20-mastermind-b1-knowledge-and-measurement.md` (merged at 2d87734, recorded at 4d7c05a), and on Plan A, `docs/superpowers/plans/2026-11-19-run-2-foundations.md`. The envelope spec `docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.10 governs the hedge book HP shares.

## Execution model

| Section | Tasks | Model | Effort | Why this model |
|---|---|---|---|---|
| **A, Foundations** | 1-3 | sonnet | high | A new SQLite file and its fence; one deterministic diagnosis; store code given in full |
| **B, The plan, its views and the plan input** | 4-7 | sonnet | **xhigh** | The validator, the trading path's view, the second clamp input at queue and send time: all money or fence code, prototyped |
| **C, The brief process** | 8-12 | sonnet | **xhigh** | A new process, the call governor, the deterministic check, triggers in the trading process, the launcher |
| **D, The reviewer sees the plan; the records** | 13-16 | sonnet | **xhigh** | The holdout, new episode kinds, the guardrail, the pre-registration and the new rung |
| **E, The web page** | 17-18 | sonnet | high; high + da-vinci (18) | Read-only API and one card |
| **F, Part 1 docs, review, merge** | 19 | sonnet (docs, high); then **opus** high whole-branch review; sonnet fix pass (high) | high | Doc sweep (no hard lines yet: they land with Part 2, D10) |
| **G, The hedge roles: C1 and HP (gated)** | 20-24 | sonnet | **xhigh** | An automatic opening buy (the written exception), its gate, its budget, its record; prototyped |
| **H, Part 2 docs, CLAUDE.md, review, merge** | 25 | sonnet (docs, high); then **opus** high review; sonnet fix pass (high) | high | The hard lines 1-12 and the HP exception into CLAUDE.md |

**Run order and dependencies.** A → B → C → D → E → F (review, fix, merge question) → *wait for Part 2's gates* → G → H (review, fix, merge question). B needs A (the store, the fence). C needs B (the validator, `plan_view`). D needs C (brief rows, triggers) and B (the availability log). E needs B-D. G needs Part 1 merged and running, plus its entry gates. H needs G.

**How a section runs (the orchestrator).** The main session is a Sonnet orchestrator at high effort. For each section:

1. Run the section's **entry checks** yourself, in order. **Any check fails: stop**, report the output, do not start the section. A failure that belongs to the previous section is fixed there (reopen its last task, record the ruling). A **gate** check that fails (Section G's) is not a defect: report it and stop; Part 2 waits.
2. All pass: add a "Section X entry" row to the Progress log (gate result, date) in the worktree.
3. Spawn **one** subagent for the section with `model: sonnet` and `effort` from the table (pass `effort` on every spawn). Its prompt names this plan, the section, the section's **Reads** list, and for Task 18: "Invoke the `da-vinci` skill before any UI code; never run `next build` or `next dev` inside `web/` (the operator's `.next` is shared): use G4's scratch copy." Tell it to commit each task, fill its Progress log row in the same commit (status, commit, gate, date, every ruling with its cost-if-wrong), and stop on any red gate it cannot attribute to its own change.
4. Verify the report yourself: `git log --oneline main..HEAD`, `git status --short`, gate counts against the section exit, and G1-G4 below.
5. **Stop and ask the operator before the next section.**

After Section F's Task 19 and after Section H's Task 25: spawn **one opus** subagent at **high** effort with superpowers:requesting-code-review over `main..feat/mastermind-b2` (Part 1) or `main..feat/mastermind-b2-hedge` (Part 2); the orchestrator confirms each finding in the code; one **sonnet** fix pass (high). **Ask before merge or push.**

**How to apply a step (for the implementer).** Steps give the exact names, signatures, keys, reasons and test names. Where a code block is given, copy it (it was prototyped green on a code-only copy of `main` at 4d7c05a); elsewhere write the code to the stated behaviour under the stated tests, red first. Line numbers are from `main` at 4d7c05a: if an anchor does not match, stop and report rather than guess. Every new config key goes into the committed `config/examples/<file>.yaml` with a one-line comment and into its pydantic class with the stated default; the operator's private copy is an Operator to-do. Every new trading-DB ORM class goes in `src/storage/models.py` after `DiscretionaryIntentRow` (the file's last class at 4d7c05a), is created by `init_db()`'s `create_all`, and is listed in ARCHITECTURE.md by the docs task. Every `data/mastermind.db` class goes in `src/mastermind/store.py`.

**Commit counts.** Each task is one commit and fills its own Progress log row. Writing this plan adds one commit on `main`. Each review fix pass adds one commit.

### Global gates (every task, before its commit)

- **G1** `python -m pytest -q` green apart from the tests the worktree baseline (A0) records as already failing.
- **G2** `ruff check .` clean and `ruff format --check` clean on the files the task touched.
- **G3** `mypy src` clean.
- **G4** The fence files, by name, green: `python -m pytest -q tests/test_regime_fence.py tests/test_eval_skills.py tests/test_web_fence.py tests/test_value_fence.py tests/test_news_fence.py tests/test_spreads_fence.py tests/test_hedge_fence.py tests/test_mastermind_b1_fence.py tests/test_mastermind_b2_fence.py` (the last from Task 2 on). For web tasks also `npx vitest run`, `npx tsc --noEmit` and `ESLINT_USE_FLAT_CONFIG=false npx eslint .` run in a scratch copy of `web/` (rsync without `.next`, `node_modules` symlinked), never inside `web/`.

### A0: worktree setup (orchestrator, before Section A)

- [x] From the main checkout (on `main`, clean apart from the untracked `data/value_filing_reads.json`): `git worktree add .claude/worktrees/mastermind-b2 -b feat/mastermind-b2 main`.
- [x] Symlink the main `.venv` into the worktree and, for Section E, `web/node_modules` into its `web/`.
- [x] In the worktree: `.venv/bin/python -c "from src.storage.db import init_db; init_db()"` (else four monitor tests fail "no such table: fills").
- [x] Baseline: `python -m pytest -q`, `ruff check .`, `mypy src`, the G4 fence files (the B2 fence file does not exist yet). Record counts and every failing test name in the "A0 setup" row. A test that fails on the clean checkout is fixed in the test only when the cause is a pinned date (the R-A0 pattern of Plan A); anything else is reported and the plan stops.
- [x] Part 2 (before Section G): `git worktree add .claude/worktrees/mastermind-b2-hedge -b feat/mastermind-b2-hedge main` from the main checkout after Part 1 is merged, the same symlinks and `init_db()`, and a fresh baseline row "A0' setup (Part 2)".

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| **Plan written** | done | (this file, committed on `main`) | Prototyped on a code-only copy of `main` at 4d7c05a (`git archive`, the main `.venv` symlinked, `init_db()` run): Task 1's store and config, Task 2's fence, Task 4's validator, Task 5's `plan_view`, Task 6's clamp, availability log, sender and send-time re-read, Task 20's `HedgeHpCfg` and `banked_units`, Task 21's menu, Task 23's `HpContext` and `validate_hedge` branch. **104 new tests green** (`test_plan_view` 14, `test_plan_input` 30, `test_mastermind_plan` 11, `test_validate_hedge_hp` 23, `test_hp_menu` 6, `test_mastermind_b2_fence` 14; `banked_units` 6, run apart); ruff clean and format clean (909 files); mypy clean (443 files); the nine fence files 134 passed, apart from the not-a-git-repo gitignore test. Full suite on a pristine copy: base 7,090 passed / 3 failed / 1 skipped; prototype 7,188 passed (+98) / 3 failed / 1 skipped; the 3 are the same three gitignore tests (no `.git` in a code-only copy), compared test by test. Two fence trips found and fixed in the prototype: `tests/test_regime_fence.py::test_claude_cut_is_the_only_llm_value_reaching_contracts` (the review's `max_contracts` may be read only as a `claude_cut` argument and every count reaching an order must be a `claude_cut` result: Task 6's sender code is shaped by it), and the import probe (the fact layer loads `src.engine.stabilisation`: `TRANSITIVE_ALLOWED`). A first full run contaminated by edits made while it ran showed 10 spurious failures; it was discarded | 2026-11-28 | Rulings R-A1 to R-H3 below, made up front. Prerequisites measured 2026-11-28 (read-only): see "B2's prerequisites" |
| **A0 setup** | done | (with this row) | Worktree `.claude/worktrees/mastermind-b2` on `feat/mastermind-b2` from `main` 756bb32; `.venv` and `web/node_modules` symlinked; `init_db()` run (the worktree's own `data/income_system.db`, no private config, no `.env`). Baseline: `pytest -q` **7093 passed, 1 skipped, 0 failed**; `ruff check .` clean; `ruff format --check .` 960 files already formatted; `mypy src` clean (437 files); the eight fence files **121 passed** (the B2 fence does not exist yet) | 2026-11-29 | none |
| **Section A entry** | passed | (with this row) | Check 1: the A0 row above. Check 2: every daemon in `ps` started 2026-11-29 22:48-22:49 JST, after 2d87734 (2026-11-25 22:59 +0900); `main` 756bb32 is one commit on 4d7c05a touching only this plan file. Check 3: `claude_cut` `:918`, `class Config(BaseModel)` `:3204`, `capture_once` `:295`, all as written | 2026-11-29 | none |
| **Task 1** (database and config) | done | (with this row) | G1: `pytest -q` **7097 passed, 2 skipped, 0 failed** (a first full run of the same tree failed one test, `tests/test_qualify_cache.py::test_answers_are_kept_when_the_symbol_is_cancelled_mid_qualification`: a 0.3 s `wait_for` around a SQLite-backed cache write, in code this task does not touch; the file passed 8 of 8 times alone and the unchanged full re-run was green). G2: `ruff check .` clean, `ruff format --check` clean on the 5 touched Python files. G3: `mypy src` clean (439 files). G4: the eight fence files **121 passed** (the B2 fence arrives in Task 2). `tests/test_mastermind_store.py` 4 passed, 1 skipped (Task 5) | 2026-11-29 | (1) `get_config()` also builds the field (`mastermind=MastermindCfg(**(settings.get("mastermind") or {}))`): the file list names the field, not the loader, and `Config` is built keyword by keyword, so without it the operator's `mastermind:` block (and `enabled: true`) would be ignored; one added test, `test_get_config_reads_the_mastermind_block`, seen failing without the line. *Cost if wrong:* none, one loader line. |
| **Task 2** (the B2 fence) | done | (with this row) | G1: `pytest -q` **7106 passed, 7 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check` clean on the 3 touched files. G3: `mypy src` clean (439 files). G4: the nine fence files **130 passed, 5 skipped** (the Task 5 and Task 6 marks). Guards checked against temporary violating modules (removed): all 8 un-skipped B2 guards that can fail did, and so did the two list edits (`test_eval_skills`, `test_regime_fence`) | 2026-11-29 | (1) `import pytest` added to the given fence file: the code block omits it and the step's skip marks need it. *Cost if wrong:* none. |
| **Task 3** (hedge capture funnel) | done | (with this row) | G1: `pytest -q` **7109 passed, 7 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check` clean (965 files). G3: `mypy src` clean (439 files). G4: the nine fence files **130 passed, 5 skipped**. **Section A exit** (`test_mastermind_store`, `test_mastermind_b2_fence`, `test_hedge_capture`, `test_hedge_capture_funnel`, `test_config_keys`): **52 passed, 6 skipped** (the Task 5 and 6 marks). `tests/test_hedge_bridge.py` green in the full run | 2026-11-29 | (1) A capture with no expiry in the window, or nothing wanted, still raises as before, so the instrument keeps its last funnel (dated by its older `captured_at`) and the cause is the capture's error line; `no_expiry` and `nothing_wanted` come from `funnel_of` only. The task names no change to that raise, and the bridge's `quote_menu` returns None on it. *Cost if wrong:* `--funnel` shows an older funnel for such a day. (2) `with_delta` and `delta_in_band` count every quote, two-sided or not (`build_menu` needs a long leg's delta, not its price); `priced` is the items with a debit. *Cost if wrong:* another stage name on a mixed capture; every count is stored. (3) `capture.load_funnels()` added beside the listed interfaces, the one reader of the stored JSON (the store step and `--funnel`). *Cost if wrong:* none |
| **Section A verification** | passed | (with this row) | Orchestrator re-run at e4f47e1: `pytest -q` **7109 passed, 7 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 965 files; `mypy src` clean (439 files); the nine fence files 130 passed, 5 skipped; the Section A exit gate 52 passed, 6 skipped. `git diff main..HEAD` for `src/hedge/capture.py` read: the menu rules are unchanged. The Task 1 flake (`test_qualify_cache`) passed in the baseline and in this run | 2026-11-29 | The operator answered the Section A stop with "complete to the end" (2026-11-29): the between-section stops are waived for Sections B to F; entry checks, red-gate stops and the ask before merge or push stand |
| **Section B entry** | passed | (with this row) | Check 1: the Section A verification row; the stop answered (above). Check 2: `import src.mastermind.store` exits 0; `_plan_claude_cut` `:465`, `pending = retrimmed` `:683`, `tap_only` `:858`, all as written | 2026-11-29 | none |
| **Task 4** (the plan's validator) | done | (with this row) | G1: `pytest -q` **7120 passed, 7 skipped, 0 failed** (re-run 00:06-00:15 JST on the unchanged tree). The first run, started about 23:56 JST on 2026-11-29, read 7118 passed, 7 skipped, **2 failed**: `tests/test_write_path_invariants.py::test_no_promote_path_exists_for_a_gate_rejected_contract` and `::test_the_promote_handler_runs_the_real_rules_engine`. Cause: the run crossed local midnight: `tests/test_drain_promote.py:38` fixes `_EXPIRY = date.today() + 24` at collection and `_FakeChain.will_price` (`:92`) calls `date.today()` again at run time, so the two expiries differed by a day (`contract_not_priced`); the file passed 16 of 16 alone. G2: `ruff check .` clean, `ruff format --check` clean on the 2 files. G3: `mypy src` clean (440 files). G4: the nine fence files **130 passed, 5 skipped**. `tests/test_mastermind_plan.py` 11 passed (seen failing first) | 2026-11-30 | (1) Orchestrator ruling: committed on the green re-run; the two failures are the midnight crossing, in tests and code this task does not touch. *Cost if wrong:* a real fault in the promote tests would show again on a run that does not cross midnight (every later gate run). |
| **Task 5** (the two views) | done | (with this row) | G1: `pytest -q` **7155 passed, 3 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check` clean on the 6 touched files. G3: `mypy src` clean (442 files). G4: the nine fence files **134 passed, 2 skipped** (the Task 6 marks). `tests/test_plan_view.py` 15 passed (the 14 given plus one), `tests/test_brief_view.py` 15 passed; both files seen failing first, and the added `plan_view` test seen failing against the query as the plan writes it | 2026-11-30 | (1) Orchestrator ruling: `amended_since` filters `failed = 0` (R-B3; the given query lacked it). *Cost if wrong:* after a failed amendment the lot waits out the 20 minutes instead of queueing at once; inert at R0. (2) `brief_view.latest_window` reads `kind = 'brief'` only: an amendment is not a brief. *Cost if wrong:* an amendment on another model would not move the window. (3) `day_state` reads `("plan", None)` when any CLI row for the day that did not fail stored items, an amendment's included, as `plan_view` does. *Cost if wrong:* a day whose brief failed counts as a plan day once an amendment planned a name. (4) "The brief whose plan day follows *day*" (`views`, `brief_for_views`) is the CLI brief with a later plan day that was written on ET date *day* (`mm_briefs.created_at`) or holds views of *day*: the view may import only config, so it has no trading calendar, and a later day's brief never stands in for a failed one. *Cost if wrong:* a brief whose `created_at` is not the run's instant and that holds no view is not found, and the day's episodes read the run's cause; Task 9 stamps `created_at` from the run |
| **Task 6** (the plan input at queue and send time) | done | (with this row) | G1: `pytest -q` **7196 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 973 files. G3: `mypy src` clean (443 files). G4: the nine fence files **136 passed**, none skipped (the Task 6 marks removed, and the fence file's now unused `import pytest`). Step 9's files 237 passed. `tests/test_plan_input.py` 39 passed (the 30 given plus 9 for the rulings; seen failing first, then 7 of the 9 seen failing against the code exactly as the plan writes it, the 30 given passing against it) | 2026-11-30 | (1) Orchestrator ruling: the sender freezes `plan_input="apply"` only when both rungs apply, the cut config and the day record were readable, and `cut_applies` with the day's counters for this candidate returns True, so live record-only, `apply_in_paper: false` and a tripped breaker freeze `"record"`; it is judged for every opening CSP, one with no queue-time cut too, with no new alert or counter. `_trim_to_plan` is as written and reads no breaker (R-B7). The given code froze it from the rungs alone, against R-B4 (`cut_applies` governs the combined number), spec §10.1 (the breaker covers both inputs) and the core invariant (live record-only). It only narrows what Claude applies. *Cost if wrong:* a `send` row's `why` may read `rung_r0` for any record-only freeze (the `queue` row holds the real reason when the plan bound at queue time), and a breaker-refused lot is not re-cut at send. (2) Orchestrator ruling: `opened[name]` grows only for an opening CSP (R-B2; the given line also charged a covered call or a roll queued on the name in the same batch). *Cost if wrong:* a `hold` cap read as looser than a reading that counts every contract on the name. (3) Two comments in the given code (`TradeCandidate.plan_input`, `plan_view`'s docstring) and one in the sender named `src/execution/executor.py` for the send-time re-read; they name `approval.py`, where it is. *Cost if wrong:* none |
| **Task 7** (the `plan_cap` lever) | done | (with this row) | G1: `pytest -q` **7204 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 974 files. G3: `mypy src` clean (443 files). G4: the nine fence files **136 passed**. `tests/test_claude_rungs_b2.py` 8 passed (seen failing first; the live test also seen failing against the steps as written). `tests/test_mastermind_b1_fence.py` unchanged: `PREREG_VERSION` stays `b1-v1`. `scripts/claude_rungs.py` takes its levers from `LEVERS`: unchanged | 2026-11-30 | (1) Orchestrator ruling: `_apply_live` reads `claude_cut.apply_live` for `plan_cap` as for `cut` (R-B5); the steps did not name it, so live would have asked for `plan_cap` in `claude.rungs.apply_live` instead. *Cost if wrong:* the plan input cannot be switched live apart from the cut. (2) Orchestrator ruling: `tests/test_api_claude_b1.py`'s lever assertion gains `plan_cap` (outside the task's file list: `GET /claude/rungs` lists every lever). *Cost if wrong:* none |
| **Section B verification** | passed | (with this row) | Orchestrator re-run at 37d1bf0: `pytest -q` **7204 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 974 files; `mypy src` clean (443 files); the nine fence files **136 passed**; the Section B exit gate **294 passed**. The `sender.py`, `approval.py` and `regime_limits.py` diff read: the send-time freeze is as ruled. For the Part 1 review (not changed now): (1) at R0 an opening CSP queued with no review now rewrites an earlier same-day `claude_cut` row to the full size ("a later review kept the deterministic size") and drops it from the breaker's zeroed set, which B1 did not do; (2) a failed `send` record write leaves the cap unapplied; (3) `opened_today` counts by the order's creation day | 2026-11-30 | The Section B rulings above were made by the orchestrator, each narrowing or following a stated ruling (R-B2 to R-B7, spec §10.1) |
| **Section C entry** | passed | (with this row) | Check 1: the Section B verification row; the stop answered ("complete to the end"). Check 2: the two imports exit 0; `_eod_tick` `:372`, the bridge hedge comment `:2295`, as written; `def roll_context` is at `:168`, not `:169` | 2026-11-30 | The `roll_context` anchor is off by one in the plan, not moved code: `src/claude/fact_context.py` is unchanged since 4d7c05a, where `git show` also prints `:168`, and the name is unique. Read as a plan typo, not a failed check; the operator was told at the time. *Cost if wrong:* none to code |
| **Task 8** (the brief's context and prompt) | done | (with this row) | G1: `pytest -q` **7224 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check` clean on the 10 touched files. G3: `mypy src` clean (447 files). G4: the nine fence files **136 passed**. `tests/test_mastermind_context.py` 18 passed (seen failing first), `tests/test_brief_view.py` 17 passed (2 new, seen failing first), `tests/test_fact_context.py` green | 2026-11-30 | (1) Orchestrator ruling (note 1): `brief_view.falsifiers(day)` and `FalsifierView` added, read-only: the newest CLI brief's thesis falsifiers, then each name's newest item's, each with the key of the fact it cites from the row that stored it (`thesis` returns no falsifier). *Cost if wrong:* none to any gate. (2) `plan.level_symbol` and `plan.falsifier_state` (pure) added: a level's symbol is read from its fact key (`name.<SYM>.support.N`, `gex.<SYM>.<level>`, the only two level facts built today); any other key reads `unmeasured`. *Cost if wrong:* a later level fact with a new key shape is never measured until named there. (3) `context.build_amend_inputs(now, names)` added beside `build_inputs`: the flagged names' facts, today as the plan day, no `BL#` / `RP#` / `PQ#` and no booleans (an amendment answers with items only). *Cost if wrong:* an amendment cannot answer a menu. (4) The questions order is the task's (held names alphabetical, then the rest alphabetical), not R-D5's "largest NLV share first": `trading_read` may not read the snapshot's account field. *Cost if wrong:* five other questions; nothing reads them. (5) The prompt adds, inside the listed sections: today's and the plan day under the role; in the rules the names an item may be about, which shown facts are levels and the answer words; the yesterday lines say the ids are the last brief's and never to be cited. The interface's `(fact id, state)` tuple carries no name or level, so those booleans tell Claude little. *Cost if wrong:* a reviewer adding the symbol starts a new prompt window. (6) `brief_context` is empty only when `mastermind.facts_max_tokens` is 0 (the interface's rule); `claude.facts.enabled: false` does not empty it. *Cost if wrong:* facts reach the brief while the reviews show none. (7) For the Part 1 review: `fact_context.py` is in `CONTEXT_MODULES`, so this edit changes `context_version` and opens a new B1 measurement window at the merge restart |
| **Task 9** (the governor, the brief call and the process) | done | (with this row) | G1: `pytest -q` **7246 passed, 1 skipped, 0 failed** (a first run read 7245 passed, 1 failed: `tests/test_activation.py::test_every_run_script_records_its_start`, caused by this task's new script, ruling 1; the whole suite re-run after the fix). G2: `ruff check .` clean, `ruff format --check` clean on the 5 touched Python files. G3: `mypy src` clean (449 files). G4: the nine fence files **136 passed**. `py_compile scripts/run_mastermind.py` ok. `tests/test_mastermind_brief.py` 22 passed (seen failing first, at import) | 2026-11-30 | (1) `tests/test_activation.py` (outside the task's files): `run_mastermind.py` records no process start and joins `run_boundary.py` in the new `NOT_DAEMONS` set. A start record is a write to the trading DB, which R-C1 ("writes nothing" while disabled), R-A3 and the architecture ("writes only `data/mastermind.db`") rule out, and a one-shot loads current code on every run, so it is never stale. *Cost if wrong:* the activation ledger does not know when the Mastermind last ran; the fix is one `record_process_start` after the enabled check and a label. (2) The thesis and the operator notes are grounded against the shown facts (spec §8.6): an ungrounded sentence is removed and counted (`thesis_sentences`, `notes`); a thesis falsifier that is not a shown level, or past the third, counts `bad_falsifier`. *Cost if wrong:* a sentence dropped that a person would keep. (3) A call is one attempt and one `mm_briefs` row, so a retry spends the budget: the `degrade_model` call is the second of the `1 + brief_retries` calls (`brief_retries: 0` means no degrade call either), and an amendment retries the same way within the day's remaining calls. `governor.calls_left(kind, plan_day, *, intraday, session)` is that count; a brief may run while no brief run for its plan day ended `ok`. *Cost if wrong:* an amendment with one call left gets no retry. (4) A crash inside a run closes it `missing` with cause `error` (not in R-C3's list) and re-raises to the process's own boundary. *Cost if wrong:* a cause label. (5) A `max_new_lots` above 2^31-1 is stored as 2^31-1 (SQLite holds no more; the cap is clamped at apply time). *Cost if wrong:* none. (6) `governor.open_run` / `close_run` hold the run rows, and `brief.call_model`, `add_attempts`, `add_items`, `finish` and `oversize` are public so amendments share the brief's call path. *Cost if wrong:* none. (7) For the Part 1 review: a run the launcher kills leaves its row `running` (read as a missing day, cause `no_plan`) and its call in flight is not counted. *Cost if wrong:* a mislabelled day; a killed amendment's triggers are polled again |
| **Task 10** (the 08:45 check and amendments) | done | (with this row) | G1: `pytest -q` **7281 passed, 1 skipped, 0 failed** (run 22:48-22:57 JST on the committed tree). G2: `ruff check .` clean, `ruff format --check` clean on the 6 touched Python files. G3: `mypy src` clean (451 files). G4: the nine fence files **136 passed**. `tests/test_mastermind_check.py` 34 passed, `tests/test_brief_view.py` 18 passed (both seen failing first) | 2026-11-30 | (1) Orchestrator ruling (2026-11-30): a market-wide trigger row names only its subject (regime and index_shock: the index; breaker: none); `run_intraday` expands any market-wide trigger to every name in today's plan, unioned with the `name_move` names; an empty union means no call and no `mm_runs` row, as an idle poll. *Cost if wrong:* a market-wide amendment covers more names than the operator intended (a longer prompt, the same call budget; record-only in B2). (2) Orchestrator-accepted: a fired thesis falsifier is `Flag(symbol=None)`, recorded and amending no name by itself, so a check with only that flag ends `ok` and calls nothing. *Cost if wrong:* a broken thesis amends nothing in Part 1; Part 2 may want it to carry a letter. (3) Orchestrator-accepted: a falsifier reads the pre-market price, else the previous session's close, and only no price at all is `unmeasured`; the gap check with no pre-market price is unmeasured and never flags. *Cost if wrong:* a level already broken at the close flags again in the morning, at most one more amendment. (4) A pre-market bar counts only when dated that ET day. *Cost if wrong:* none; it reads unmeasured. (5) Only today's triggers amend; one left unconsumed from an earlier day is ignored. *Cost if wrong:* a trigger recorded after a day's last poll gets no amendment. (6) A print flag needs a consensus (R-C5's word; news.db's own surprise also falls back to the forecast). *Cost if wrong:* a release with a forecast and no consensus is never flagged. (7) A check that cannot amend its flagged names closes `missing` with `late` or `budget` and starts no amendment run; the check row holds the flags. The deadline is judged when the check starts the amendment, not when it ends. *Cost if wrong:* an amendment begun at 09:19 lands after 09:20. (8) A trigger is consumed by every stored attempt of an amendment, a failed one too; a poll refused for budget consumes nothing, so while the budget is spent each poll with an unconsumed trigger writes another `missing` `budget` run (R-C2 as written). *Cost if wrong:* up to about 60 such rows on a busy day; no call. (9) `brief_view.planned_names(day)` added (read-only), and `trading_read` imports pandas and the ATR series inside `atr14` so an idle poll loads neither (R-C7). *Cost if wrong:* none. (10) The earnings reader is `get_fundamental_stats(...).next_earnings` (the task's Consumes line; R-C5 names the cache column), which may refresh the fundamentals cache in the trading DB, as B1's event facts already do. *Cost if wrong:* R-A3's "never written" has that one indirect cache write |
| **Task 11** (intraday triggers and the pause) | done | (with this row) | G1: `pytest -q` **7312 passed, 1 skipped, 0 failed** (23:01-23:10 JST). G2: `ruff check .` clean, `ruff format --check` clean on the 6 touched Python files. G3: `mypy src` clean (452 files). G4: the nine fence files **136 passed**. `tests/test_mastermind_triggers.py` 31 passed (seen failing first), with `tests/test_plan_input.py`, `test_claude_cut.py` and the intraday loop tests green | 2026-11-30 | (1) Orchestrator ruling (2026-11-30): a market-wide row names only its subject (regime and index_shock: the index; breaker: none), so (kind, names, ET day) records each index once a day; the amendment poll expands them (Task 10). *Cost if wrong:* a market-wide amendment covers more names than the operator intended (a longer prompt, the same call budget; record-only in B2). (2) Orchestrator note (R-C8 with Section B's apply condition): a lot pauses only where the plan input applies to it: both rungs, an opening cash-secured put, a plan item on the name, the cut config and day record readable and `cut_applies` for that candidate (new `sender._cut_may_apply`, also used by `_plan_claude_cut`), so live record-only, `apply_in_paper: false`, a tripped breaker and a `cut` rung at R0 never pause. The given block lacked the put and `cut_applies` conditions (a covered call or a roll on a planned name would have been held back). An `add` item pauses too: the input applies to the lot. *Cost if wrong:* a lot waits up to 20 minutes for an amendment that could not change it. (3) `detect` does nothing while `mastermind.enabled` is false (the config's "nothing else changes"; no price calls and no rows from the trading process). *Cost if wrong:* no trigger history from before the brief is turned on. (4) The paused row is written in a savepoint and a failure is logged, as the queue row is: unguarded, one failed write would have lost the whole auto-queue batch. *Cost if wrong:* a pause with no row. (5) `recent` reads None from an unreadable table: no pause. *Cost if wrong:* one lot not held back. (6) A price counts only from a bar dated that ET day; the previous close and the ATR are the stored bars before it; the thresholds are "at least"; held names are positions with a non-zero count. *Cost if wrong:* with a missing EOD bar the move is measured from an older close and may trigger early. (7) The regime baseline is the labels at the day's first call (the task's text), not the ones the brief saw (R-C6's words). *Cost if wrong:* a change made before the first intraday call is not a trigger. (8) For the Part 1 review: after the 20 minutes the lot is judged as before, the unamended plan cap included (the given block drops nothing); whether "the deterministic answer" should drop the cap is to be decided before `plan_cap` is promoted. (9) For the Part 1 review: `detect` is awaited inside the intraday cycle (the given step), so once enabled a slow price provider delays the rest of that cycle by its fetches (SPY, QQQ and each held name) |
| **Task 12** (the launcher) | done | (with this row) | G1: `pytest -q` **7332 passed, 1 skipped, 0 failed** (23:12-23:21 JST). G2: `ruff check .` clean, `ruff format --check .` 989 files. G3: `mypy src` clean (452 files). G4: the nine fence files **136 passed**. `tests/test_launcher_mastermind.py` 20 passed (seen failing first); `tests/test_start_scheduler.py` and `test_start_launcher.py` green. **Section C exit** (`test_mastermind_context`, `test_mastermind_brief`, `test_mastermind_check`, `test_mastermind_triggers`, `test_launcher_mastermind`, `test_fact_context`, `test_mastermind_b1_fence`, `test_launcher*`): **158 passed**; `py_compile scripts/run_mastermind.py scripts/start.py` ok. Neither entrypoint was run and no real call was made (no `data/mastermind.db`, no `mastermind.workdir`) | 2026-11-30 | (1) The loop calls the Mastermind tick inside its own `try` that logs: a scheduling fault never stops the supervisor of the trading daemons. *Cost if wrong:* a lasting fault logs every 10 seconds. (2) `_start_mastermind` closes its log handle after the spawn (the EOD's stays open): a poll every five minutes would leak about 66 handles a day. *Cost if wrong:* none. (3) `_kill_hung_eod` takes a `label` (default `EOD`) and also kills a hung Mastermind run. *Cost if wrong:* none. (4) A brief or check missed while the launcher was down catches up when it starts, brief first, as the task's "at or after" says; a check caught up after 09:20 records `late` and calls nothing. *Cost if wrong:* a brief written late in the evening. (5) A slot whose state file cannot be saved stays used in memory; a spawn that raises leaves its slot free and is retried. *Cost if wrong:* after a restart that day the run fires again (the governor refuses a second good brief). (6) An amendment poll's start and clean end log at debug level. *Cost if wrong:* the launcher log does not list the polls; each run is in `logs/mastermind.log` |
| **Section C verification** | passed | (with this row) | Orchestrator re-run at cac49c1: `pytest -q` **7332 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 989 files; `mypy src` clean (452 files); the nine fence files **136 passed**; the Section C exit gate **158 passed**; `py_compile scripts/run_mastermind.py scripts/start.py` ok. Read: the `sender.py` and `approval_service.py` diff, and `tests/test_activation.py` (outside the file lists: `run_mastermind.py` joins the non-daemons that record no process start). `fact_context.py` is in `CONTEXT_MODULES`, so Task 8's edit changes `context_version`: **merging starts a new B1 measurement window**. For the Part 1 review (not changed now): (1) the pause lifts after 20 minutes but the unamended plan cap then still applies, while R-C8 and spec §9.1 say the lot proceeds on the deterministic answer (inert at R0; settle before `plan_cap` is promoted); (2) `mastermind_triggers.detect` is awaited inline in the intraday cycle and, once enabled, makes price calls with no explicit timeout; (3) a killed run stays `running`, its in-flight call is uncounted and a child `claude` may outlive it; (4) a budget-refused amendment poll writes a `missing budget` run every 5 minutes | 2026-11-30 | The operator, during Section C: "stop before section D". Section D has no entry row and was not started |
| **Section D entry** | passed | (with this row) | Check 1: the Section C verification row; the operator answered the stop ("continue", 2026-12-01). Check 2: `review_candidates_call` `runner.py:313`, `review_outcomes.record(review_call` `scan.py:2131`, `_CLAUDE_KINDS` `episodes.py:80`, `KINDS` `episode_report.py:34`, all as written. The stop after this section (the operator reads the pre-registration) stands | 2026-12-01 | Orchestrator pre-flight rulings for Tasks 13-16, from reading the task text against the Section A-C code. (P1) Task 13: the PLAN block prints no id of the brief's: `until_event` and a falsifier's `fact` are the brief's positional ids (`EV2`, `NM4`), which name other facts in the reviewer's prompt, so an event end reads "until an event" and a falsifier reads as its fact's key, level and direction. *Cost if wrong:* the reviewer learns less of the plan. (P2) Task 14: a lot whose `queue` row reads `why="paused"` (held back, never judged against the plan) is missing `paused`; a lot with no item on a day that has a plan is missing `omitted`. *Cost if wrong:* a cause label in the coverage counts. (P3, provisional, the operator rules at the Section D stop) Task 16: the holdout route to `plan_cap`'s binding bar follows spec §5.1 and D1 ("the reviewer ignoring the plan"). Task 16's sentence reads the other way (the review cutting more when shown the plan). Built to the spec: met when, among lots the plan restricted (room below the deterministic size), the share the review cut when shown is less than 10 points above the share when held out, at least 20 in each arm; both shares are printed. *Cost if wrong:* the second route of one promotion bar; nothing applies at R0. (P4) Task 16: `eod_report._RUNG_RECORDS` gains `("plan_cap", "plan")` with a test, since the pre-registration applies b1-v1's demotion rules to `plan_cap` and no task names the file. *Cost if wrong:* none; a demotion only lowers. (P5) Task 16: `blocked` and `repair` episodes have no risk-unit-days, so the b1 metric is n/a for them; the `ease` and `repair` reports also carry per-policy dollar totals under both valuations, descriptive only. *Cost if wrong:* an extra report field |
| **Task 13** (the PLAN block and the holdout) | done | (with this row) | G1: `pytest -q` **7359 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 991 files. G3: `mypy src` clean (453 files). G4: the nine fence files **136 passed**. `tests/test_plan_context.py` 27 passed (seen failing first at import; `test_a_reused_review_never_read_another_plan` also seen failing with the plan-arm check removed). Step 4's files 586 passed | 2026-12-01 | (1) `PROMPT_VERSION` is `2026-12-01.1`, not `2026-12-b2.1`: the pinned format `YYYY-MM-DD.N` (`tests/test_strategist_cleanup.py`) refuses the plan's string. *Cost if wrong:* a label. (2) The reuse path also compares the stored reviews' plan with the scan's (`review_outcomes.plan_of`, `scan._read_the_same_plan`): the plan key in the hash alone does not keep R-D1's "a reused review never read another plan", because `_load_prior` takes the newest review of each candidate, so a held-out scan could be handed a shown one. *Cost if wrong:* more review calls on plan days (the arm follows the scan id, so an intraday cycle reuses only when the newest stored review is of its own arm, about 5 in 8 of otherwise reusable cycles). (3) P1 applied: no brief id is printed; ids the thesis cites read `[ref]`, a falsifier its fact's key, direction and level, an event end "until an event"; reasons and notes are left out. *Cost if wrong:* wording. (4) A line's lots read as Python reads the stance: `hold` clamped to `mastermind.max_new_lots`, `no_adds` and `reduce` "up to 0", `add` "no cap on new lots" (the interface's "up to <n>" would say an `add` caps). *Cost if wrong:* wording. (5) `brief_id` and the key name the newest brief or amendment holding today's items, so an amendment to an unreviewed name also ends reuse. *Cost if wrong:* a review call. (6) A call the local model served records `plan_shown` false when a plan existed (it saw none); null only with no plan. The holdout reading takes CLI reviews only. *Cost if wrong:* a label. (7) `/scan TICKER` is shown no plan (the task wires the full scan, and that path records no outcome). *Cost if wrong:* the deep-dive's reviewer does not know the plan. (8) The holdout test asserts the held-out share is 0.25 +/- 0.03 (the task says "shown share"; R-D1 shows the plan to the other 75%). *Cost if wrong:* none. (9) With no plan the fingerprint carries nothing, so the reuse hash is unchanged in the shipped state. *Cost if wrong:* none. For the Part 1 review: numbers in the plan's prose become grounding references for the reviewer's own sentences, as the market picture's do; the header's "Python applies none of it today" must change before `plan_cap` is promoted |
| **Task 14** (the plan, blocked and repair episodes) | done | (with this row) | G1: `pytest -q` **7394 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 992 files. G3: `mypy src` clean (453 files). G4: the nine fence files **136 passed**. `tests/test_episodes_b2.py` 33 passed (seen failing first, at import), `tests/test_brief_view.py` 20 passed (2 new, seen failing first); Step 4's files, with the EOD, rung and API tests, 257 passed | 2026-12-01 | (1) A `plan` episode's B is the queue row's `deterministic`, the size the sender capped, not the entry's, which a later scan may have re-saved; `inputs.contracts` and the dumb rule (the entry's halve-or-not) follow it. The rest of `inputs` is the entry's, with `plan_room`, `brief_id` and the queue row's `applied`. *Cost if wrong:* on a re-sized card the menu differs from the entry's. (2) P2 applied: `paused`, and `omitted` for a lot with no item on a plan day. (3) A pick whose brief row cannot be read is missing `no_plan`: a pick with no stamp would turn a report's window "mixed". *Cost if wrong:* a cause label. (4) `attach_views` leaves every day before the first brief run alone, so the shipped state records exactly what it did. A day "has no brief" when `brief_for_views` names none; its cause is then the newest brief run of the next session only. *Cost if wrong:* a cause label. (5) `omitted` only for a row the brief was shown. The covered-call floor (not on the menu: `_UNSHOWN_BLOCKED`, pinned to `trading_read` by a test), a row made after the brief ran and a proposal already decided stay `not_asked`. *Cost if wrong:* coverage labels. (6) A B1 defect fixed: the EOD records episodes before its repair step builds the day's proposals, so the daily flow recorded no `repair` episode at all, and the brief's repair views had nothing to attach to. `_record_repairs` now takes every unrecorded proposal of a day up to the run's, under its own day (seen failing). *Cost if wrong:* repair episodes appear a run later, and the first run backfills from Run 2's boundary. (7) `brief_view` gains `view_picks(day, kind)`, keyed by `ref_id`, and `brief_by_id(id)`. For the Part 1 review: a cap that bound only at send time is in no episode, so the tail rule cannot see its loss; the brief's blocked menu includes record-only rows (`envelope_record`, `tech_cap_record`, `stacking_record`) that blocked nothing; a `regime_floor_lot`'s stored "deterministic" value is the let-through lot's |
| **Task 15** (the probability guardrail's resolution and report) | done | (with this row) | G1: `pytest -q` **7411 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 994 files. G3: `mypy src` clean (453 files). G4: the nine fence files **136 passed**. `tests/test_probability_guardrail.py` 17 passed (seen failing first, at import, then 16 of them against the script with no code behind it); `py_compile scripts/probability_report.py` ok; the script was run only by its test, on a temp database | 2026-12-01 | (1) A question is settled only from a stored close dated its own `resolve_on`; with none it waits, however long (another day's close never stands in). *Cost if wrong:* a question on a halted or delisted name is never scored. (2) `run_brief` settles inside its own `try`, before the budget check, so a budget-refused brief still settles; amendments do not. *Cost if wrong:* none to any gate. (3) A range of the reliability table includes its lower edge, the last one 1.0; empty ranges are listed; `resolution` and the Brier figures are None with nothing scored, `skill` None when the market's Brier is 0. *Cost if wrong:* none. (4) `--since` keeps questions by the date they resolve on; the script also prints the asked, unanswered and waiting counts. *Cost if wrong:* none |
| **Task 16** (the levers' reports and the pre-registration) | done | (with this row) | G1: `pytest -q` **7457 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 995 files. G3: `mypy src` clean (453 files). G4: the nine fence files **136 passed**; one later run of them on the same tree (2026-12-01 22:12 JST, after the machine slept) read 135 passed, 1 failed, the test's name not captured, and it did not come back in the runs after it (27 runs, all 136 passed). Orchestrator check on the same tree (2026-12-01 22:25-22:35 JST): the full suite again **7457 passed, 1 skipped, 0 failed**, and the nine fence files 15 more runs, all 136 passed. The one failure stays unexplained. `tests/test_episode_report_b2.py` 46 passed (seen failing first, at import; its two pre-registration tests also seen failing before the file existed). `py_compile scripts/episode_report.py` ok. **Section D exit** (`test_plan_context`, `test_episodes`, `test_episodes_b2`, `test_probability_guardrail`, `test_episode_report`, `test_episode_report_b2`, `test_api_claude_b1`, `test_strategist*`, `test_scan*`): **329 passed**. `test_openapi_current` green in the full run: the OpenAPI document did not change. The pre-registration is committed; the operator reads it at this stop | 2026-12-01 | (1) P3 (provisional): `reviewer_ignores_the_plan`, in whole numbers, so exactly 10 points is not under it. An arm holds the lots the plan restricted whose Claude review's call recorded shown or held out. A lot's review is the candidate's newest CLI review that ET day, no later than the first live order created for it that day (a later scan's review of a queued lot is not the one the sender read). *Cost if wrong:* the second route of one bar; nothing applies at R0. (2) A session counts toward `sessions_ge_60` only from the first session a brief was run for: the task's "days with a `queue` row" would count the days before the brief was turned on, since the log is written then too. *Cost if wrong:* promotion later, never earlier. (3) The claim audit bar is read when the report is built (the task), not again at sign-off (R-D6 says "at the sign-off date"), and `consecutive_passes` has no recency limit; the pre-registration says both. *Cost if wrong:* a sign-off on a stale audit. (4) P5: `ease` and `repair` carry `bars: {}`, `bars_met: false`, `grant`, per-policy dollars under both valuations and the count of picks. `episode_stats` gains `total`, and its matched placebo now departs at Claude's rate on every kind but `entry` (for `blocked` and `repair` it read the baseline); entry and roll figures are unchanged. *Cost if wrong:* a descriptive figure. (5) P4: `eod_report._RUNG_RECORDS` gains `("plan_cap", "plan")`; tested for the posterior rule, the tail rule, a short record, a shadow rung and the cut left alone; the breaker rule leaves a reducing lever and the live startup check already covers it. (6) `tests/test_api_claude_b1.py`'s lever list updated (outside the task's files); `docs/web/api.md` still says the route lists `cut` and `exits` (Task 17 edits it). *Cost if wrong:* none. For the Part 1 review: the tail and posterior rules cannot see a send-time cut, read all windows since Run 2, and do not demote on a window change in paper; a demoted rung can be promoted again on the old signed report while its window holds (the pre-registrations say a fresh record; no code does); the `cut` record counts a plan-set size as the review's applied cut; the window records the model alias and covers only the brief's prompt file and the fact blocks; the claim audit never samples a brief |
| **Task 13 fix** (orchestrator: the scan reads no review record) | done | (with this row) | G1: `pytest -q` **7460 passed, 1 skipped, 0 failed**. G2: `ruff check .` clean, `ruff format --check .` 995 files. G3: `mypy src` clean (453 files). G4: the nine fence files **137 passed**. Section D exit gate **331 passed**. The three new tests (`test_the_trading_path_only_writes_the_review_records`, `test_a_reused_review_keeps_its_plan_across_cycles`, `test_an_old_claude_reviews_table_gains_the_plan_key`) seen failing first | 2026-12-01 | Found at Section D verification: Task 13 had the scan read `review_outcomes` (`plan_of`) to decide whether to reuse a stored review, and reworded the store's docstring to allow it. CLAUDE.md's B1 fence says nothing on the trading path reads that record to decide anything; the fence test covered only `engine/`, `execution/` and `strategies/`. (1) The plan arm now travels on the review row the scan already reads: `claude_reviews.plan_key` (added by `init_db()`), written with each review and copied when one is reused; `plan_of` removed and the docstring restored. The reuse rule (R-D1) is unchanged. (2) The fence test now covers `orchestrator/`, `monitor/` and `notify/`: they may only call `review_outcomes.record`. *Cost if wrong:* one more review call where a reuse was allowed. Task 19 lists the column in ARCHITECTURE.md |
| **Section D verification** | passed | (with this row) | Orchestrator re-run at c16f636: `pytest -q` **7460 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 995 files; `mypy src` clean (453 files); the nine fence files **137 passed**; the Section D exit gate **331 passed**; `py_compile scripts/episode_report.py scripts/probability_report.py` ok. Read: the diffs of the report, statistics, episodes, end-of-day, scan, runner, prompt and storage changes, `plan_context.py`, and the pre-registration. Two usage limits and the machine sleeping interrupted the section; the one unexplained fence failure (Task 16 row) did not recur in three further full runs or in the repeated fence runs | 2026-12-01 | Confirmed in the code: on `main` the end-of-day run records episodes before its repair step builds that day's proposals (the only writer), so B1's daily flow records no `repair` episode today; this branch records them one run later and the first run backfills from the Run 2 boundary. For the Part 1 review (not changed now): (1) the PLAN header "Python applies none of it today" must change before `plan_cap` is promoted; (2) a cap that binds only at send time is in no episode, so the tail and posterior rules cannot see it; (3) demotion reads all windows since Run 2, a window change in paper demotes nothing, and a demoted rung can be promoted again on the old signed report; (4) the `cut` record counts a plan-set size as the review's applied cut; (5) the brief's blocked menu includes record-only rows, and a floor lot's `deterministic` value is the let-through lot's; (6) the plan arm in the reuse rule costs extra review calls on plan days; (7) numbers in the plan's prose become grounding references for the reviewer. For the merge: the reviewer prompt changed, so a new B1 `cut` window opens (with Task 8's context change); `init_db()` adds columns to `review_outcomes` and `claude_reviews`, so a trading process must start before the API reads them. Stopped here as the plan requires: the operator reads the pre-registration and rules on P3 before Section E |
| **Section D rulings** (operator, applied by the orchestrator) | done | (with this row) | G1: `pytest -q` **7457 passed, 1 skipped, 0 failed** (three fewer than before: the holdout rule's cases went with it). G2: `ruff check .` clean, `ruff format --check .` 995 files. G3: `mypy src` clean (453 files). G4: the nine fence files **137 passed**. Section D exit gate **326 passed**. The changed tests seen failing first (23) | 2026-12-02 | The operator read the questions on 2026-12-02 and ruled, replacing P3 and part of R-D6 and Task 16: (1) **the holdout route is removed.** Found while explaining it: as built (P3, over restricted lots) it passed whenever the binding route failed and each arm had 20 lots, even in a record where the cap never took a contract, because the review had then cut every restricted lot in both arms; confirmed with made-up records before ruling. The orchestrator had recommended it and withdrew that. The report prints the two arms' figures; no bar reads them (`reviewer_ignores_the_plan` removed). (2) **The binding bar** (`binds_where_review_did_not`) needs at least 10 puts over at least 5 ET days; one put sufficed before. (3) **The audit bar** (`claim_audit_4_recent_weeks`) also needs the newest passing week to have ended no more than 21 days before the report is built (`claim_audits.passing_run`). The audit still samples no brief. The pre-registration, the spec (§5.1 R1, D1) and Operator to-do 7 (the model id) are updated. Then, by the operator's choice, **stopped** for a re-read before Section E. *Cost if wrong:* a promotion bar too strict to be met; the file is a new version only after the brief is turned on, so it can still change |
| **Task 17** (`GET /claude/plan`) | done | (with this row) | G1: `pytest -q` **7474 passed, 1 skipped, 0 failed** (7457 at the end of Section D; +17: 12 route tests in `tests/test_api_claude_plan.py`, 5 reader tests in `tests/test_brief_view.py`; the run began before the hold-clamp test and its three-line router change, after which the 13 route tests, `test_brief_view.py`, `test_api_claude*.py`, `test_openapi_current.py` and the nine fence files were re-run: **232 passed**). G2: `ruff check .` clean, `ruff format --check .` 996 files. G3: `mypy src` clean (453 files). G4: the nine fence files green (inside the 232). The new tests seen failing first (the readers on a missing attribute, the route on 404). `docs/web/openapi.json` regenerated with the command `tests/test_openapi_current.py` prints (insertions only), `docs/web/api.md` has the new route and the episodes route's five levers and the rungs route's five levers | 2026-12-02 | Orchestrator rulings E1-E6 applied as written. (1) The route's falsifier states are the check's stored `{fact, state}` joined to `brief_view.falsifiers(day)` by the positional fact id, each falsifier used once in the stored order, a state with no match dropped (E4: no id leaves the API). A check is written before any amendment, so the ids come from one brief in the normal flow. *Cost if wrong:* after an amendment whose own fact snapshot reuses an id (`LV1`), a state may carry another falsifier's key and level on the card. (2) The `brief` stamp is the newest CLI call of kind `brief` for the day (the one `thesis` reads), never an amendment; items may come from an amendment. *Cost if wrong:* the card's cost line names the brief and not an amendment's call. (3) A `hold` item's `max_new_lots` is shown clamped to `mastermind.max_new_lots`, as `plan_view` reads it (the other stances as stored: 0). Found while writing the card text: the stored count is Claude's unclamped number. *Cost if wrong:* none. (4) The response adds `check.at` and a thesis falsifier's `symbol: null`; the strip is the 20 sessions ending at the shown day (the day itself is shown as asked), oldest first; `availability.rows` counts every `queue` row of the 20 sessions, a paused lot included. *Cost if wrong:* a count differing from the report's by a paused row. (5) `brief_view` gains `plan_brief`, `brief_cost`, `check` and `day_states` (plain SQL, `mode=ro`, nothing raises); `day_states` calls `day_state` per day, up to 40 small reads for one request. *Cost if wrong:* a slower route on a slow disk; one batched query replaces it |
| **Task 18** (the "Today's plan" card) | done | (with this row) | Web, in a scratch copy of `web/` (rsync without `.next`, `node_modules` symlinked; no `next build`, no `next dev`, no dev server): `npx vitest run` **163 files, 1,725 tests passed** (162 / 1,705 at the Section E entry: +1 file, `PlanCard.test.tsx` 13 tests, and +7 in the existing episodes, rungs and page test files); `npx tsc --noEmit` clean; `ESLINT_USE_FLAT_CONFIG=false npx eslint .` **exactly the 6 pre-existing `react/no-unescaped-entities` errors**, in the same five files, none new; da-vinci's `lint.sh` on the seven changed source files exit 0. `lib/api-types.ts` regenerated with the allowed command in `web/` (identical to the scratch copy's). Python (tree unchanged by this task): G1 `pytest -q` **7475 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 996 files; `mypy src` clean (453 files); the nine fence files **137 passed**; `tests/test_api_claude*.py tests/test_web_fence.py tests/test_openapi_current.py` **94 passed**. The new web tests were seen failing first (the card's import unresolved, then the rows and words absent). da-vinci was invoked first (Design Read: the More > What Claude knows surface of the web console, Read mode, mobile-first; DESIGN.md `ratified`; an existing surface, so no workshop, no new route and no contract rewrite); the small-edit path of `finish.md`: lint, the pre-flight checklist. No screenshot, no render and no reviewer subagent: **source-checked only**, nothing was seen in a browser or either theme | 2026-12-02 | (1) The card is appended after Claim audit (the plan says "appended"); its own hook `usePlan` (`/claude/plan`, 5-minute refetch) and a `plan.ts` of words, so a failing route is a sentence in its own card. The 20-day strip is solid ink against hatched cells with a screen-reader label and a text count ("A plan on 18 of the last 20 days."): state is texture and words, never colour alone. *Cost if wrong:* a layout; at 390 px the 20 cells are about 13 px wide and not interactive. (2) With `enabled` false the card shows the flag word "The Mastermind is off" and not "No plan for this day" (E2). (3) E6 applied, plus two things it did not name that its words required: `EpisodesCard` read `bars_met: false` and an empty `bars` for the `ease` and `repair` reports (they carry `grant` and no bar), which would print "Bars not met" with nothing under it, so a report with no bar now says "Record only" and why (keyed by lever, not by the `grant` code); and the episode counts gain the `plan` kind ("Plan caps") and the `blocked` kind reads "Blocked lots" (was "Blocked"). *Cost if wrong:* a label. (4) `web/DESIGN.md` (the surface bullet and a Decision Log entry) and `web/CLAUDE.md` (layout) updated; no new token, colour, font, radius or elevation. (5) A stance's words follow R-B2: `reduce` is "No new puts, and a wish to hold less" (it also reaches the repair record as an endorsement, never a sale). *Cost if wrong:* a label |
| **Section E verification** | passed | (with this row) | Orchestrator re-run at 430a725: `pytest -q` **7475 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 996 files; `mypy src` clean (453 files); the nine fence files **137 passed**; the Section E exit gate (`test_api_claude*`, `test_web_fence`, `test_openapi_current`) **94 passed**. Web, in a scratch copy of `web/` (no `next build`, no dev server): `npx vitest run` **163 files, 1,725 tests passed** (baseline 162 / 1,705), `npx tsc --noEmit` clean, `npx eslint .` the same 6 old errors in the same 5 files and none new. Read: the route, its models, the new `brief_view` readers and the card's wording helpers | 2026-12-02 | **Not seen in a browser:** no dev server was started, so neither theme nor the 390 px layout of the new card was looked at, and da-vinci's finish reviewer was not run. For the Part 1 review (not changed now): (1) `_plan_check` joins the check's stored falsifier states to the falsifiers' keys by the brief's positional fact id, each used once, and drops a state with no match: after an amendment whose own fact snapshot reuses an id, a state could show another falsifier's key and level; storing the key, direction and level with each state in the check would remove the join; (2) the card's `would_bind_without_review` is the report's `binds_where_review_did_not` count, not its `would_bind_with_no_cli_review`; (3) the route reads `mastermind.db` up to about 40 times a request and its `brief`, `check` and `availability` sections come from two stores that can disagree briefly after an amendment |
| **Section E entry** | passed | (with this row) | Check 1: the Section D verification and rulings rows; the operator answered the stop (read the pre-registration, ruled on 2026-12-02, then "continue to the end"). Web baseline in a scratch copy (rsync without `.next`, `node_modules` symlinked): `npx vitest run` **162 files, 1,705 tests passed**; `npx tsc --noEmit` clean; `ESLINT_USE_FLAT_CONFIG=false npx eslint .` **6 errors, all `react/no-unescaped-entities` in five files nothing here touches** (`features/home/PayCard.tsx` twice, `RealisedCalendar.tsx`, `TodayTrades.tsx`, `WhyDisclosure.tsx`, `features/trades/HistoryView.tsx`), the same six B1's Task 28 recorded: the web gate is "no error beyond those" | 2026-12-02 | Orchestrator pre-flight rulings for Tasks 17-18, from reading the task text against the code. (E1) The route's default day is today's ET date when it is a session, else the next session; `?day=YYYY-MM-DD` shows any other. *Cost if wrong:* the card shows an older plan between the 17:30 brief and midnight. (E2) The response also carries `enabled` (`mastermind.enabled`), so the card can say the Mastermind is off instead of reading "no plan" every day while it ships off. *Cost if wrong:* none. (E3) `brief_view` gains the readers the route needs (`mm_checks`; a brief's latency and cost; the state of the last 20 sessions): plain SQL, `mode=ro`, imports only config. `brief_view.plan_items` needs names, so the route passes `planned_names(day)`. (E4) The response carries none of the brief's positional ids (`reasons`, a falsifier's `fact`, an `EV#`): a falsifier is its key, direction and level, an event end is a flag. (E5) `availability` counts the last 20 sessions of `plan_cap_records` `queue` rows read through the API's own read-only session (no import of `src.claude.eval`, which loads the scoreboard); `would_bind` is `with_plan < review_cut`, `would_bind_without_review` the same where the review was absent or kept the full size, as the report's bar counts it. *Cost if wrong:* a count differing from the report's by definition. (E6) Task 18 also gives the three new levers (`plan_cap`, `ease`, `repair`) and the three new bar names their words in `RungsCard` and `EpisodesCard`, and nothing else of those cards changes. *Cost if wrong:* a label |
| **Task 19** (the Part 1 doc sweep) | done | (with this row) | G1: `pytest -q` **7475 passed, 1 skipped, 0 failed** (the Section E baseline; docs only). G2: `ruff check .` clean, `ruff format --check .` 996 files. G3: `mypy src` clean (453 files). G4: the nine fence files **137 passed**. `git diff --stat main..HEAD` (before this commit) 91 files, +13582 -276 | 2026-12-02 | Docs only: `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `CLAUDE.md`, this plan; `README.md` (its layout table lists `src/` as one row) and `How the scan works.md` (no `market_data.*` rule changed) are unchanged. (1) The b2-v1 bars are written as the operator's 2026-12-02 rulings left them (the Section D rulings row), not as Task 19's text had them: no holdout bar (the holdout is figures only; the old "anchoring reading needs >= 20 candidates each way" is not written anywhere), the binding bar at least 10 puts over at least 5 days, the audit bar 4 consecutive passing weeks with the newest ended no more than 21 days before the report is built, sessions >= 60 from the first brief. *Cost if wrong:* a doc names a bar the code does not read. (2) The docs also cover what the task text omitted and later work added: `src/claude/plan_context.py`, `src/common/plan_view.py` and `brief_view.py`, every `src/mastermind/` module, `plan_caps.py`, `mastermind_triggers.py`, `claude_rungs`' `plan_cap` lever (`Lever.prereg`), the reports `plan_cap`, `ease`, `repair`, the EOD's demotion of `plan_cap`, `claude_reviews.plan_key`, `TradeCandidate.plan_input`, `GET /claude/plan` and the card, `scripts/start.py`'s `--no-mastermind`, `./ibkr logs mastermind`, the hedge capture funnel, the B1 fence test's new rule (the scan, monitor and notifier only write the review records), and the B1 repair-episode fix. *Cost if wrong:* a stale line. (3) `CLAUDE.md` changed in four places only (the doc-table row for the b2 pre-registration, the `claude_cut` exception's second input, one Mastermind paragraph after the fact-layer paragraph, the doc-update row); the hard lines and the HP exception are not written (they land with Part 2, Task 25); no other paragraph's wording changed and the B1 fence paragraph is not weakened (nothing on the trading path reads a plan item, brief or view to decide anything but the cap above). *Cost if wrong:* a fence sentence an operator reads as broader than the tests. (4) `SETUP.md` §23 says the brief should be turned on only when `claim_audit report` reads 4 of 4, tells the operator to set `mastermind.model` to a full id if a model update should start a new window (the alias carries on), and gives the restart note (trading processes first). Its troubleshooting rows read `mm_runs` with `sqlite3 -readonly`. *Cost if wrong:* an operator command that needs adjusting. (5) `mm_hp_letters` and `mm_stances` are documented as existing and written by nothing (Part 2), and `plan_view.hp_letter` as called by nothing, which the code shows; Task 19's "eight tables" stands. (6) STATUS.md's new Built entry sits above B1's, and its "P5 (c) / Plan B" row now says Part 1 is built and Part 2 and B3 stay deferred; the Part 1 review items carried from the Section D and E verification rows are listed as known limitations. (7) This row follows the last row of the table (Section E entry, which sits after the Section E verification row in the file) rather than the verification row itself. *Cost if wrong:* none |
| **Part 1 review fixes** (sonnet fix pass, after the Opus whole-branch review) | done | (with this row) | G1: `pytest -q` **7483 passed, 1 skipped, 0 failed** (7475 + 8 new tests). G2: `ruff check .` clean, `ruff format --check .` 996 files. G3: `mypy src` clean (453 files). G4: the nine fence files **137 passed**. F1 (docs only): the Mastermind now says it keeps its state only in `mastermind.db`, its own reads are `trading_read.py` (`mode=ro`), the B1 fact builders read through the storage session and write nothing, and the one write outside is the fundamentals-cache refresh (CLAUDE.md, ARCHITECTURE.md x2, SETUP.md, STATUS.md). F2 RED→GREEN `tests/test_regime_send_time.py::test_a_zero_contract_order_still_reaches_the_gate_and_is_refused` (stayed `queued`, not cancelled) with the guard `test_an_order_the_plan_cancelled_at_send_time_is_not_sent`; `approval.py` keeps an order out of `planned` only when `_trim_to_plan` cancelled it. F3 RED→GREEN `tests/test_plan_input.py::test_a_later_cycle_that_keeps_the_size_says_why[no_review]` (the `[review]` case keeps the old words). F4 RED→GREEN `tests/test_mastermind_check.py::test_an_amendment_is_stamped_after_the_trigger_it_answers`: `run_amendment(answers_after=)`, rows stamped `max(now, newest trigger + 1 s)`, the ET day still from `now`. F5: `_amendment` derives its `day` from the trigger instant it answers (`trigger_ago`, default 5); new deterministic `tests/test_mastermind_triggers.py::test_amended_since_matches_the_amendment_to_the_triggers_own_et_day` (trigger 23:58 ET on D-1, amendment 00:03 ET: day D-1 True, day D False, the old helper's value) passes at once, as it pins existing reader behaviour. F6 RED→GREEN `tests/test_api_claude_plan.py::test_the_thesis_carries_no_positional_id`; `brief_view.strip_brief_ids`, used by `plan_context` and the route. F7: `NOT_MASTERMIND` is discovered (every directory under `src/` but `mastermind`, plus `src/*.py`); it passed on the discovered set (no offender in `api`, `data`, `ops` or `backtest`), and went red (`['src/ops/__init__.py'] == []`) with a temporary `import src.mastermind` in `src/ops/__init__.py`, then green with it removed. F8 RED→GREEN `tests/test_hedge_capture.py::test_a_failed_funnel_write_is_not_a_capture_error`. F9 (docs only): Operator to-do 13's pre-promotion list (a)-(g); STATUS limitations 4 (reworded to cite §9.1), 12 (pause with the budget spent) and 13 (`rung_r0` label) added. | 2026-12-02 | **Ruling 1 (F2's premise):** `_trim_to_regime` never returns zero contracts (it leaves the frozen count when the regime allows nothing), so the regime-zero path the review described already passed; the reachable zero-contract case is an order frozen at zero, which is what the RED test uses. The fix is the one specified. Cost if wrong: none, the guard is strictly narrower than before. **Ruling 2 (F4):** the amendment's context is built at the stamped instant, not the poll's start; the stamp moves at most to the newest read trigger + 1 s. Cost if wrong: a facts timestamp up to a trigger's lag later. **Ruling 3 (F9, (b)):** limitation 4 already covered (b), so it was reworded, not duplicated. Cost if wrong: none. |
| **Section F verification** | passed | (with this row) | Orchestrator re-run at b35c3fd: `pytest -q` **7483 passed, 1 skipped, 0 failed**; `ruff check .` clean, `ruff format --check .` 996 files; `mypy src` clean (453 files); the nine fence files **137 passed**. `main` is untouched at 756bb32 (this branch is 30 commits ahead; nothing pushed). The Opus whole-branch review (high effort, over `main..15a60a0`, reading only) found **no money or safety defect on the trading path**: every route to a size goes through `claude_cut`'s `min`, any unreadable plan, rung, cut config or day record falls to the deterministic size or to `record`, and while `mastermind.enabled` is false and `plan_cap` reads R0 no order size changes. Its confirmed findings were fixed in b35c3fd (the "Part 1 review fixes" row): the docs said the Mastermind writes only `mastermind.db` (it also refreshes `fundamentals_cache` through `get_fundamental_stats`); an amendment could be stamped before the trigger it answers; a test failed within five minutes of ET midnight; `GET /claude/plan` printed the brief's positional ids; the B2 fence's list of packages was incomplete; a failed funnel write was reported as a capture error; and a new filter on zero-contract orders. | 2026-12-02 | **Orchestrator correction:** I re-graded that last finding from nit to important, wrongly. `_trim_to_regime` never returns zero contracts (it returns the order unchanged when the regime allows nothing), so only an order frozen at zero contracts was affected, as the reviewer said; the fix is harmless and narrower. The other findings stood as graded. **Deferred, all inert at R0 or at R1 only:** the pre-promotion list in Operator to-do 13 (the PLAN header wording, the pause after 20 minutes, a pause with no amendment budget, a send-time-only cut in no episode, a re-promotion on an old signed report, the `cut` record counting a plan-set size, the `rung_r0` label) and `STATUS.md`'s limitations. **Not traced:** whether numbers in the plan's prose become grounding references for the reviewer (the thesis is itself grounded when the brief is written). **Not seen in a browser:** the Today's plan card. **For the merge:** a new B1 `cut` measurement window opens (the reviewer prompt and the fact context changed); `init_db()` adds columns to `review_outcomes` and `claude_reviews`, so a trading process must start before the API reads them; the first end-of-day run after it backfills the `repair` episodes B1 never recorded; Operator to-dos 1 to 3 follow the merge, and nothing in this branch changes an order until the operator turns the Mastermind on and promotes `plan_cap` |
| **A0' setup (Part 2)** | done | (with this row) | Worktree `.claude/worktrees/mastermind-b2-hedge` on `feat/mastermind-b2-hedge` from `main` ee953d9 (Part 1 merged and pushed); `.venv` and `web/node_modules` symlinked; `init_db()` run (the worktree's own `data/income_system.db`, the shipped example configs, no private config, no `.env`). Baseline: `pytest -q` **7483 passed, 1 skipped, 0 failed**; `ruff check .` clean; `ruff format --check .` 996 files; `mypy src` clean (453 files); the nine fence files **137 passed** | 2026-12-02 | none |
| **Section G entry** | passed, two checks waived by the operator | (with this row) | Check 1 (Part 1 merged and running): merged to `main` (ee953d9, pushed 2026-12-02), **not running**: no daemon has restarted since, which the operator still owes; the build needs none of it. Check 2 (the instrument gate): **failed, and waived by the operator** ("waive the gate and build it now", 2026-12-02). Over the 7 sessions with any `hedge_quotes` row (read-only), XND had a priced default item on **5** (20, 23, 24 Nov, 30 Nov, 1 Dec) and QQQ on 5; the gate (15 of the last 20) cannot be met before about 15 Dec, and the capture funnel (`--funnel`) holds nothing until the daemons run the merged code. Check 3: the operator ruled to start Part 2. Check 4 (recorded; not a gate for the build): the P7 gate is shut, `canary_history_short`, newest stored row 2026-12-01, 4 canary sessions of 10. Check 5: `validate_hedge` is `risk_engine.py:1209`, `HedgeContext` `schemas.py:1026` (F11 says `:1021`: Part 1 added a field above it) | 2026-12-02 | Orchestrator pre-flight rulings for Section G. (G1) The waiver is recorded here and in `STATUS.md`, which says a **re-review of Part 2 is owed once at least 15 of the last 20 captured sessions carry a priced XND default item**, before `hedge.hp.enabled` is set; Task 25 keeps that note current. *Cost if wrong:* HP built against a menu that the real quotes do not fit; it ships disabled and cannot send until the P7 gate opens, so only the build effort is at risk. (G2) Line anchors in `src/hedge/capture.py` have moved (Part 1's Task 3 funnel and the review fix that guards `_store_funnel`): work by name, not by line. (G3) Task 22 edits `src/mastermind/prompts.py`, so the brief's `prompt_hash` changes when Part 2 merges: a new b2-v1 measurement window for `plan_cap` (pre-registration section 12), and that report needs one window, so sessions recorded before the merge would not count. Merging Part 2 early costs the least. *Cost if wrong:* a `plan_cap` record that restarts at the Part 2 merge. (G4) `hedge.hp.enabled` ships `false`: no menu, no letter and no send until the operator sets it, and `validate_hedge` refuses a `hedge:claude:` order while the P7 gate is shut |
| **Task 20** (HP's state, its units and the hedge book's split) | done | (with this row) | G1: `pytest -q` **7506 passed, 1 skipped, 1 failed** (521 s; 7483 at the A0' baseline + 24 new tests): the one failure is the documented timing flake `tests/test_qualify_cache.py::test_answers_are_kept_when_the_symbol_is_cancelled_mid_qualification`, which passes alone (14 passed); the "re-run the full suite once" is Task 21's full run, on the tree that holds this commit. G2: `ruff check .` clean, `ruff format --check .` 999 files. G3: `mypy src` clean (454 files). G4: the nine fence files **137 passed**. `tests/test_hp_state.py` 24 passed (seen failing first: collection error, `HedgeHpCfg` not importable); with `test_hedge*.py`, `test_book_facts*.py`, `test_position_audit*.py`, `test_shock*.py`, `test_config_keys.py` 213 passed. `py_compile scripts/hp.py` ok (not run against any database but a test's temp file) | 2026-12-02 | (1) `HedgeHpCfg` is the plan's class with validators added: `send_window_et` zero-padded `HH:MM`, opening before it closes; `tenors`, `delta_bands` and `long_delta` ordered and in range; tenors x bands x {outright, vertical} at most 8 (the menu has eight letters, `LETTERS[len(out)]` would raise past it). *Cost if wrong:* a private config the operator mistypes refuses at load instead of building a wrong menu. (2) HP's state is one `system_settings` row (`hp_state`, JSON); an unstored, unreadable or malformed row reads as never started and record-only; `start` is fixed once (a second `start` returns the first); `reset` and `stop` keep the start and do nothing for an HP never started. *Cost if wrong:* an HP the operator meant to restart needs the row deleted by hand. (3) `hedge_view.hp_buys()` is added (not in the task's interface list): the ET day of each HP opening order that spent a unit (a fill, or an order still submitted or working; a cancelled or rejected order with no fill spent none). Task 23's bank, pace and year cap read it. *Cost if wrong:* a working order counts as a spent unit until it settles. (4) `src/hedge/store.py` gains the readers `load_hp_menu`, `hp_decisions` and dataclasses beside the two writers (Tasks 21-24 read them); the bridge's `open_hedges` / `spend` callers read `source="bridge"` as listed, and `context.build_context` filters the one `open_hedges()` it already reads for the bridge's open premium (one snapshot) while `spend(source="bridge")` is a second read. *Cost if wrong:* none. (5) `config/examples/risk_limits.yaml` gains the commented `hedge.hp:` block (`enabled: false`); `tests/test_hedge_fence.py` lists the two new row classes. `src/storage/hp_state.py` was already on `tests/test_regime_fence.py`'s deterministic list. *Cost if wrong:* none |
| **Task 21** (HP's menu and its capture) | done | (with this row) | G1: `pytest -q` **7526 passed, 1 skipped, 0 failed** (531 s; the Task 20 row's one flake did not recur, so its "re-run once" is this run, on the tree holding Tasks 20 and 21). G2: `ruff check .` clean, `ruff format --check .` 1002 files. G3: `mypy src` clean (455 files). G4: the nine fence files **137 passed**. `tests/test_hp_menu.py` 6 passed (given verbatim; seen failing first: `src.hedge.hp_menu` not importable), `tests/test_hp_capture.py` 13 passed, with `test_hedge_capture*.py` 49 passed. Not run against a broker: every quote is a fake | 2026-12-02 | (1) `src/hedge/hp_menu.py` is the task's text plus `item_json`, the one place a menu item becomes its stored JSON (`hedge_hp_menus.items`: `letter`, `item_key`, `kind`, `expiry`, `dte`, `legs` [`action`, `con_id`, `strike`, `bid`, `ask`, `delta`, `iv`], `debit`, `contracts`, `cost`, `payoff_per_dollar`). (2) `capture_once` builds HP's menu when `hedge.hp.enabled` and the run is the day's last slot: `capture.is_last_slot` (the newest capture time that has passed, ET, is the last of `capture_times_et`), so a late restart's single run of the last slot still builds it, and a failure is `out.errors["hp"]` and never stops the bridge's rows. `_menu`'s underlying/chain half moved to `_underlying_chain` (same errors) so both read it; `_RUN_TIMEOUT_SECONDS` 240 to 360 for HP's menu and marks. *Cost if wrong:* a slow capture cut at 360 s loses HP's menu for the day (the brief then shows no block). (3) The HP menu is stored in `hedge_hp_menus` only: its legs are **not** written to `hedge_quotes`, so the instrument gate (R-G3) and the H4 report never see HP rows beside the bridge's. HP's marks are: `hp-mark` rows (`HP_MARK_KEY`), `is_default` false, which both readers skip. *Cost if wrong:* none. (4) The mark capture quotes the legs of HP's open positions first, then of its `shadow` decisions (not `refused` ones: no unit was there to spend) still above `exit_dte` days, newest decision first, each contract once, at most `HP_MARK_MAX` (20); older shadow legs past the cap fall to the record's Black-Scholes fallback (Task 24). *Cost if wrong:* an older shadow position valued on the fallback rather than a capture. (5) A menu with no run boundary and no `nlv0_usd` has unit 0 and is stored empty (nothing fits). `store.load_hp_menu_by_id` is added for Tasks 23-24 |
| **Task 22** (the C1 stance and the HP letter in the brief) | done | (with this row) | G1: `pytest -q` **7554 passed, 1 skipped, 0 failed** (530 s; 7526 after Task 21 + 28 new tests; two comment and error-guard lines in `context.py` were added after the run, and the 205 tests of the Mastermind and fence files were re-run on the final tree)**. G2: `ruff check .` clean, `ruff format --check .` 1003 files. G3: `mypy src` clean (455 files). G4: the nine fence files **137 passed**. `tests/test_mastermind_hp_letter.py` 28 passed (seen failing first: `HpBlock` not importable); with the brief, context, check, triggers, plan-view, brief-view, plan and B2-fence files 235 passed. No real call was made: the Claude CLI is faked in every test | 2026-12-02 | (1) **G3: the brief's `prompt_hash` changes** (`PROMPT_VERSION` `2026-12-b2.2`, the existing `YYYY-MM-b2.N` form; `tests/test_mastermind_context.py` pinned the old string and now the new): a new b2-v1 measurement window for `plan_cap`; merging Part 2 early costs the least. *Cost if wrong:* a `plan_cap` record that restarts at the Part 2 merge. (2) The HP and C1 blocks are shown, and the `hedge` object asked for, only when `hedge.hp.enabled` **and** a menu is stored for the session (`context.hp_block`): shipped, neither, so a shipped brief reads and stores exactly what it did, apart from the hash. C1's stance is therefore recorded only on days an HP menu was built (`hold` and `cash_in` need a bridge in any case, R-G1). An amendment is asked for the letter only (a `HEDGE LETTER` section, `{\"hedge\": {\"hp_letter\", \"reasons\"}}`, no stance). *Cost if wrong:* no C1 record while HP is off. (3) `plan_view.hp_amended_since(menu_id, since, now)` is added (not in the task text): R-G5's \"within 30 minutes of an amendment\" needs to know an amendment carried a letter and when, and `plan_view` read only the letter; it is the `amended_since` pattern (a bool, `mode=ro`, CLI and not-failed rows only), and `tests/test_mastermind_b2_fence.py`'s pinned public set and return-type pins gained it. *Cost if wrong:* none (a bool of today's own plan). (4) Validation (`plan.validate_hedge`): an off-menu letter reads `N`; a missing or non-object `hedge` stores `N` and `none` (`hedge_missing`), one with no shown reason the same (`hedge_no_reason`); an `add` stance that names no letter of the menu, or a stance outside the list, reads `none` (`hedge_bad_stance`); a brief stores one letter row and one stance row, an amendment a letter row only, and only when it names a letter with a shown reason (otherwise the brief's letter stands: a malformed amendment cannot withdraw a buy). *Cost if wrong:* an amendment that meant `N` and said it badly leaves the brief's letter in force. (5) `hedge_view` gains `hp_menu(send_day)` and `hp_state_view()` (plain SQL) with `HpMenuView` / `HpItemView`; the block's units banked use the pure `hp_state.banked_units` over `hedge_view.hp_buys()`. No menu id and no unit count of another day reaches the prompt |
| **Task 23** (HP's gate and its cycle) | done | (with this row) | G1: `pytest -q` **7601 passed, 1 skipped, 0 failed** (529 s; 7554 after Task 22 + 47 new tests; a docstring line in `risk_engine.py` was re-wrapped after the run and the 4 hedge and gate test files re-run)**. G2: `ruff check .` clean, `ruff format --check .` 1006 files. G3: `mypy src` clean (456 files). G4: the nine fence files **137 passed**. `tests/test_validate_hedge_hp.py` 23 passed (given verbatim; seen failing first: `HpContext` not importable), `tests/test_hp_cycle.py` 24 passed (written before the cycle existed); with `test_validate_hedge.py`, `test_hedge*.py` and `test_hp_*.py` 223 passed. Every broker object is a fake; the Rules Engine's check in the cycle tests is the real `validate_hedge` | 2026-12-02 | (1) **Shadow means the order would otherwise have passed.** The cycle records `shadow` only when every reason is one of `hp_gate_shut`, `hp_record_only`, `hedge_halted`, `hedge_slow_breaker` and the gate or record-only state is among them (the breaker and the halt are the cases spec §10.7 keeps valuing); a letter that also fails a unit, pace, cap or band reason is `refused` (`shadow_or_refused`), because a real HP would not have bought it and the record is \"the same record without the fills\" (D29). The task's literal reading (`hp_gate_shut` among the reasons is `shadow`) would value a buy with no banked unit. *Cost if wrong:* fewer shadow rows while the gate is shut and the bank is empty. An HP never started records nothing at all (the cycle idles `not_started`); the letters stay in `mm_hp_letters`. (2) **One decision a trigger, not a session.** The task says one row per session per menu; an amendment that carries a letter after the window's decision would then never send. `_due` reads the newest decision row for the menu and owes another only when `plan_view.hp_amended_since(menu, that decision's time)` is true and the amendment is within `amend_send_minutes` (30); the window's own decision blocks a repeat in the window. Decision rows are dated by the cycle's `now`. A letter's send is always bounded by `hp_pace` (one buy a session) whatever the trigger. *Cost if wrong:* at most one extra decision row; never a second buy. (3) A cycle with nothing to quote or sell never connects: an `N` letter is a `no_buy` row written without the broker; `scan_running` defers a buy or a sale but not an `N`; the amendment window needs RTH (`is_rth`). A decision that raises after the order may have reached the broker records `error` and still blocks a repeat in that trigger (`hp_buys` counts a working order). (4) Exits are Python's and are never gated by the P7 gate or HP's record-only state: `validate_hedge` returns for a close before `_hp_reasons`, so a sale at 21 days always passes the common checks only. An HP position at or past expiry on a cash-settled index is booked at the last captured spot (`_settle`, an estimate, as the bridge's); a QQQ position past expiry is left to a human. (5) HP's open positions are not written to `hedge_marks` (only the bridge marks): the daily loss leg sees an HP buy as its cash on the buy day and nothing after, which is the pessimistic side; the envelope's net measures read HP's legs from the `hp-mark` quotes. *Cost if wrong:* the daily leg does not credit an HP gain until the sale. (6) The cycle builds its own context (`_Run`: the account and, for a buy only, the book and the instrument's beta, read once; a sale reads neither); the HP context fails closed: an unreadable book or buys list is record-only. `hp_record.breaker_reasons` is read through `importlib` and reads no reason until Task 24 lands it |
| **Task 24** (HP's and C1's record, HP's breaker) | done | (with this row) | G1: `pytest -q` **7625 passed, 1 skipped, 0 failed** (536 s; 7601 after Task 23 + 24 new tests; a one-line cleanup of an unused parameter in `scripts/hp_report.py` was made after the run and the files below re-run)**. G2: `ruff check .` clean, `ruff format --check .` 1009 files. G3: `mypy src` clean (457 files). G4: the nine fence files **137 passed**. `tests/test_hp_record.py` 23 passed (written before the module existed), `test_episode_report_b2.py` 42 passed (its two pre-registration tests updated, one added); `py_compile scripts/hp.py scripts/hp_report.py` ok. The report was run only by its test, on a temp database. **Section G exit gate:** G1-G4 as above; `pytest -q tests/test_hp_state.py tests/test_hp_menu.py tests/test_hp_capture.py tests/test_mastermind_hp_letter.py tests/test_validate_hedge.py tests/test_validate_hedge_hp.py tests/test_hp_cycle.py tests/test_hp_record.py tests/test_hedge*.py` **274 passed**; `py_compile scripts/hp.py scripts/hp_report.py` ok | 2026-12-02 | (1) **Section 15 of the pre-registration is filled and nothing else in the file changed** (`git diff` touches only section 15). `test_the_preregistration_has_its_sections_in_order` now pins \"Filled by Mastermind B2 Task 24\" and the absence of \"To be filled\"; a new test checks section 15's numbers against `hp_record` and the shipped `hedge.hp` terms. (2) **\"Per unit\" is per budget unit**: net P&L divided by the decision's `unit_usd` (the breaker's \"6 units\" and \"4 units\" are in the same measure), not per dollar of premium; the premium-dollar view is the S&P prior's own. The entry is the re-quoted mid (the decision's `debit`: the cycle records it for a sent decision too, not the fill's price, which is in `hedge_fills`) plus the half-spread of each leg from the menu's capture. `hp_record.value` returns `(rule, expiry-or-None)`, and None while the exit is not measured. *Cost if wrong:* a unit read differently at the 12-month review. (3) Marks (`hp_record.marks`): the captured mid of the same `conId` that session, else Black-Scholes at that contract's last captured IV on the session's captured instrument spot, labelled `bs_fallback`; the plan's \"spot scaled from the session's captured spot ratio\" is read as the session's own captured spot (Black-Scholes needs no scaling), and the module never names the stored IV history (an AST test checks names, imports and strings, not the docstring). (4) Controls: the schedule buys the default item (the best minimum payoff per premium dollar over the five scenarios, ties to the lower cost then the letter: most OTM items pay nothing at -10%, so ties are the usual case) on the first session with a menu on or after each accrual day; random timing draws as many sessions as Claude had **measured** buys in the state from the sessions with a banked unit, so a draw and Claude's total are compared like for like; Claude's item mix is the cell (kind, short or long tenor at 45 days, near or far long delta at 0.25). *Cost if wrong:* a control a little off the spec's \"same menu\" wording. (5) **The breaker** (`breaker_reasons`, called once an ET session by Task 23's `_breaker_step`): `loss_6_units` over the buys *sent* since the start (realised at the rule exit, else marked net of the exit spreads, an unmeasured position at cost), `trail_4_units` the same buys against the schedule control over the last `breaker_trail_months` months, `account_breaker` a halt whose source is `breaker` or the slow breaker; any figure that cannot be measured trips nothing. Only the human `scripts.hp reset` clears it. (6) C1 (`c1`) is pure over stance rows the caller reads: the hedge package may not name `brief_view` or `mm_stances` (the B2 fence), so `scripts/hp_report.py` reads the stances through `brief_view` and hands them in. The per-down-leg reading takes the bridge's `down_legs` from `src.reporting.hedge` in the script (the reporting tier may read the hedge book; the hedge package may not import it). *Cost if wrong:* none |
| **Section G verification** | passed | (with this row) | Orchestrator re-run at 7cf2a1b: `pytest -q` **7625 passed, 1 skipped, 0 failed** (baseline 7483); `ruff check .` clean, `ruff format --check .` 1009 files; `mypy src` clean (457 files); the nine fence files **137 passed**; the Section G exit gate **274 passed**; `py_compile scripts/hp.py scripts/hp_report.py` ok. Read: the whole `risk_engine.py` diff (`_hp_reasons`, the `is_hp` branches of `validate_hedge`), `src/hedge/hp.py` (the cycle, `_decide`, `_due`, `build_hp_context`, `_Run.gate`), the schema additions and the service wiring. What I checked: an HP order passes `validate_hedge` only with HP's own context (`hedge_claude_reserved` otherwise, `hedge_claude_live` and `hedge_paper_only` in live); the context is rebuilt on every call (`_Run.gate`), so the decision-time and send-time gates both read the P7 gate, the record-only state and the buy counts fresh; the contract count is `min(menu, what one unit buys at the re-quote)`, downward only; the cycle idles in live and with `hedge.hp.enabled` false, fails closed on an unreadable book, and cannot send while the P7 gate is shut (it records `shadow`); the only LLM output used is a letter of Python's menu, through `plan_view.hp_letter`. Nothing was run against a live broker or the live database | 2026-12-02 | For the Part 2 review (not changed now): (1) HP's open positions are not written to `hedge_marks`, so the daily loss leg sees an HP buy as cash on the buy day and nothing after; (2) a QQQ HP position past expiry is left to a human, and only a cash-settled index position is booked, as an estimate; (3) re-read the `is_hp` branch of `validate_hedge` for the two blocks it replaces (the bridge's windows and budget); (4) the breaker's trailing-schedule test counts only sent buys against the schedule control and can fire when HP did nothing in a rally; (5) the amendment window relies on `created_at` ordering between a decision row and an amendment row; (6) the prompt shows an HP menu to amendments when one exists: check the token cost on the first enabled day; (7) `hp_record.marks()` loads every stored quote each call. **Waived gate:** the instrument gate was waived, so the re-review noted in `STATUS.md` is owed once 15 of the last 20 captured sessions carry a priced XND item, before `hedge.hp.enabled` is set. Merging Part 2 changes the brief's `prompt_hash` (`PROMPT_VERSION` `2026-12-b2.2`): a new b2-v1 window for `plan_cap` |
| **Task 25** (the hard lines and the HP exception into CLAUDE.md; the Part 2 doc sweep) | done | (with this row) | G1: `pytest -q` **7625 passed, 1 skipped, 0 failed** (539 s; the Section G baseline; docs only). G2: `ruff check .` clean, `ruff format --check .` 1009 files. G3: `mypy src` clean (457 files). G4: the nine fence files **137 passed**. No source, test or config file changed | 2026-12-02 | Docs only: `CLAUDE.md`, `.opencode/agent/ibkr.md`, `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, this plan; `README.md` (no command added; its line "the one exception is a reduce-only cut" now understates the written exceptions: left for the operator, see ruling 6) and `How the scan works.md` are unchanged. (1) **Every HP statement was read against the code before it was written** (`hp.py`, `hp_menu.py`, `hp_record.py`, `hp_state.py`, `_hp_reasons`, `validate_hedge`, `plan_view.py`, `HedgeHpCfg`, the example config, `scripts/hp.py`). Where Task 25's quoted text and the code differ I wrote the code: (a) a gated letter is `shadow` only when no other HP term also refuses it (`shadow_or_refused`), else `refused`; (b) `hp_record_only` also reads an HP never started; (c) the breaker's "6 units lost" counts the buys *sent* since the start, and a `reset` is followed by a new trip at the next session's first cycle if the figure stands; (d) the VIX/VXN exemption covers the stress block only: the halt and the slow breaker still bind HP, and a close needs only what is held (it returns before `_hp_reasons`, so a sale at 21 days is not stopped by the P7 gate); (e) the hedge package reads `plan_view.hp_amended_since` as well as `hp_letter`. *Cost if wrong:* a sentence in the binding file that the code does not do. (2) **The hard lines** are twelve one-sentence lines before "The fence" section, each with only tests that exist (checked by name). Line 4 (survivability before every grant) says what the code does: the harness is built and human-read, and no code refuses a rung on its result; line 3 names no enforcing test but the shipped-terms config test. *Cost if wrong:* an operator reads a line as mechanically enforced when it is a rule for the operator's grants. (3) The HP exception sits after the value verdict's "Said outright" paragraph (a third written exception). The hedge fence's `hedge:claude:` bullet now says it is HP's, the package list gains `hp.py`, `hp_menu.py`, `hp_record.py`, the Placement bullet's "no LLM output reaches any of it" gains "but HP's menu letter", and the Mastermind paragraph's "nothing on the trading path reads a plan item ... but the cap" gains HP's letter. No other paragraph's wording changed. (4) `.opencode/agent/ibkr.md` restates the `claude_cut` plan input and both other exceptions in one block, and points at the hard lines (it had not mentioned the value verdict before). (5) `STATUS.md`: the "in progress" framing is now a Built entry; **the re-review note and its conditions (15 of the last 20 captured sessions with a priced XND default item, before `hedge.hp.enabled`) are kept**; the Section G verification row's seven review items and Tasks 20-24's rulings are listed as known limitations; older Built entries that said `hedge:claude:` was reserved or refused carry a dated "since B2 Part 2" note rather than a rewrite. (6) `README.md` is not edited (no table rule requires it); its safety bullet names the `claude_cut` reduce-only cut as the one exception and was already narrower than `CLAUDE.md` (the value verdict). *Cost if wrong:* a public summary the operator may want widened. (7) `SETUP.md` §20 gains the HP section (the five conditions, `scripts.hp start|show|stop|reset`, `scripts.hp_report`, the P7 dependency, the 12-month review, C1), a Part 2 checklist after §23's Part 1 checklist (restart, the `hedge.hp:` block copied into the private `risk_limits.yaml` with `enabled: false`, the `plan_cap` window opened by the prompt change) and one troubleshooting row. *Cost if wrong:* an operator command that needs adjusting |
| **Part 2 review fixes (sonnet fix pass)** | done | (with this row) | G1: `pytest -q` **7645 passed, 1 skipped, 0 failed** (544 s; 7625 at f812182 + 20 new tests; no flake). G2: `ruff check .` clean, `ruff format --check .` 1009 files. G3: `mypy src` clean (457 files). G4: the nine fence files **137 passed**; the HP and hedge files 294 passed. `RED→GREEN` per item (each test seen failing first, for the reason stated): **F1** `tests/test_hp_record.py::test_controls_are_measured_on_a_menu_whose_contracts_were_never_captured` (RED: `primary.scored` 0, the contract had no mark); `marks(..., menus=)` registers each stored HP-menu leg as a capture on the menu's session and as the source of its strike, expiry, IV and spot, so a later session reads `bs_fallback`; `build_record`, `breaker_reasons` and `scripts/hp_report.py` pass their menus. **F2** `tests/test_hp_cycle.py::test_a_shadow_decision_spends_the_virtual_unit_so_a_second_letter_is_refused` (RED: second letter `shadow`, not `refused`) with `::test_the_context_counts_shadow_decisions_as_virtual_buys_when_hp_cannot_be_real` (RED: bank 1, pace 0), `::test_a_shadow_position_is_no_longer_open_at_its_exit_day` and `::test_a_live_hp_counts_only_real_orders` (guard). **F3** `tests/test_hp_record.py::test_shadow_decisions_are_mine_for_the_trailing_comparison` (RED: `trail_4_units` with one shadow decision). **F4** `tests/test_hp_record.py::test_a_reset_opens_a_new_window_for_the_loss_and_trailing_measures` (RED: loss re-trips after reset) and `tests/test_hp_state.py::test_the_window_opens_at_the_start_and_at_each_reset` (RED: no `window_from`), `::test_an_old_stored_state_without_a_window_reads_the_start`; `scripts/hp.py reset` prints the window and calls `reset(today_et())`. **F5** `tests/test_hedge_executor.py::test_an_hp_chase_never_sends_a_limit_above_the_unit`, `::test_a_tick_that_rounds_above_the_cap_is_not_sent`, `::test_an_opening_limit_that_rounds_above_the_cap_is_lowered` (RED: `execute_hedge()` took no `max_debit`; the bridge guard `::test_the_bridges_chase_still_goes_up_to_the_ceiling` and the existing executor tests stayed green) and `tests/test_hp_cycle.py::test_the_executor_is_told_the_most_a_share_may_cost_so_a_buy_is_one_unit` (RED: not passed); hard line 10 in `CLAUDE.md` names the new test. **F6** `tests/test_hp_cycle.py::test_a_cash_settled_position_is_not_booked_on_its_expiry_day` and `::test_a_physically_settled_position_past_expiry_is_left_to_a_human` (RED: both positions were booked); settlement now only for a cash-settled index and `expiry < today`, any other instrument leaves a note. **F7, F8, F9** docs only: `STATUS.md` (loss leg reworded; F8 and F9 added to HP's known limitations). **F10** `tests/test_mastermind_hp_letter.py::test_the_prior_is_shown_only_inside_the_studied_vix_range` (RED: 0.20 shown at VIX 41.2); `PROMPT_VERSION` `2026-12-b2.3` (the two pinning tests and `STATUS.md` follow). **F11** `tests/test_validate_hedge_hp.py::test_an_hp_buy_on_another_instrument_is_refused`, `::test_an_hp_buy_carrying_a_roll_is_refused_and_still_meets_the_halt` (RED: no `hp_instrument`, no `hp_roll`), `::test_the_new_hp_reasons_are_not_shadow_reasons`; the file's `hp_cand` helper now builds on `hedge.hp.instrument` (XND) and one qqq-route assertion uses XND. Docs: `CLAUDE.md` HP exception, `ARCHITECTURE.md`, `SETUP.md` section 20 (the breaker and `reset`), `STATUS.md`; **pre-registration section 15 only** of `docs/runs/run-2/preregistration-mastermind-b2.md` changed (HP has sent nothing, so it may still change), and `tests/test_episode_report_b2.py` pins the new phrases. The `STATUS.md` re-review-owed note is untouched | 2026-12-02 | (1) **F4:** the breaker window opens at the start and at each `reset` (`HpState.window_from`); a stored state without it reads the start. *Cost if wrong:* HP can lose another 6 units before it trips again, and it is the operator's reset that allows it. (2) **F2:** while the gate is shut or HP is record-only (and started), shadow decisions are virtual buys for the bank, pace, 365-day cap and open cost (open until `exit_dte` days from expiry); a live HP counts real orders only. *Cost if wrong:* a shadow track slightly more or less like a real HP. (3) **F3:** "mine" in the trailing comparison is the `sent` and `shadow` decisions, as `controls()` defines it; the loss leg still counts `sent` only (a real loss). (4) **F5:** the chase ceiling is `max(approved, min(approved x 1.05, max_debit))`, and a limit a tick rounds above the cap is lowered (opening) or skipped (a chase); a vertical's cap is a penny, an outright's the option tick, so an off-tick cap can lose a few cents of fill. *Cost if wrong:* a fill a tick or two worse than the old chase, never a second unit. (5) **F6:** past-expiry HP positions are handled before the connection (a cash-settled index is booked; any other gets a note in `HpCycle.notes` and a log line, no Telegram message, so a stuck QQQ position does not repeat one every cycle); on the expiry day itself a sale is tried as an ordinary exit. *Cost if wrong:* the operator reads a held-over QQQ position in the log and notes, not in Telegram. (6) **F10:** `PROMPT_VERSION` moves to `2026-12-b2.3`: the new b2-v1 window for `plan_cap` (Part 2's merge point) restarts at the same merge as the `b2.2` row. *Cost if wrong:* none beyond that row's. (7) **F11:** `hp_roll` and `hp_instrument` are not shadow reasons (`shadow_or_refused` refuses them), and an HP buy now meets the halt and slow-breaker checks whether or not it names a roll (`if is_hp or not cand.self_funding_roll`); no existing check was weakened or reordered. *Cost if wrong:* none (HP had no rolls) |
| **Section H verification** | passed | (with this row) | Orchestrator re-run at 77e6757: `pytest -q` **7645 passed, 1 skipped, 0 failed** (Section G ended at 7625; the fix pass added 20 tests); `ruff check .` clean, `ruff format --check .` 1009 files; `mypy src` clean (457 files); the nine fence files **137 passed**; the HP and hedge files **294 passed**; the publish scan of `main..HEAD` (private files, account-number and key shapes, e-mail addresses) found nothing; 9 commits ahead of `main` (ee953d9). The Opus whole-branch review (high effort) found the **gate and the letter channel sound**: a `hedge:claude:` order cannot pass `validate_hedge` without HP's context, in live, with the P7 gate shut, over one unit or outside any term; the context is rebuilt at both gates; the count only goes down; the cycle fails closed; and with HP disabled the brief's sections are unchanged. It found real defects in the record and the money edge, which I confirmed in the code and the fix pass (77e6757) repaired, each with a test seen failing first: the controls could not be measured because HP's menu quotes sit in no stored capture (the record now reads the stored menus); shadow decisions used up no unit, pace or cap; the trailing breaker could trip HP for what it was barred from doing; a `reset` could not restore HP after a loss trip (a reset now opens a new breaker window); the executor's chase could spend up to 5% over one unit (HP now passes a per-share cap); an HP position was booked as settled on its expiry day and QQQ as cash-settled; the prior shown to Claude covered VIX above 35; and two gate gaps (no roll, one instrument). Left as documented limitations: a send window missed to a scan leaves no decision row; an amendment is stamped when its run starts; the daily loss leg sees an HP sale as that day's gain | 2026-12-02 | **Waived gate, still owed:** the instrument gate was waived, so the re-review in `STATUS.md` is owed once 15 of the last 20 captured sessions carry a priced XND item, before `hedge.hp.enabled` is set. **For the merge:** the brief's prompt file changes again (`PROMPT_VERSION` `2026-12-b2.3`), so the `plan_cap` window restarts at the merge: merge before the Mastermind first runs (the daemons restarted at 12:04 JST on 2026-12-02, before the operator's private config turned the Mastermind on, so they need one more restart, and that restart can carry Part 2); `init_db()` adds `hedge_hp_menus` and `hedge_hp_decisions`; `hedge.hp` ships `enabled: false`, and HP needs the private `risk_limits.yaml` block, `python -m scripts.hp start --yes` and the P7 gate, none of which this merge does; Operator to-dos 9 to 11 follow |

## Roadmap

**B2 (this plan)** builds Phase 3 of §15 (brief, record-only) and Phase 4's machinery without applying it: the plan input ships at R0, so nothing a brief writes changes a size until the operator promotes the `plan_cap` rung on a signed, pre-registered report (§5.1 R1 row; D1). The one grant B2 applies is the operator's own: HP in paper, once the P7 gate opens (D29).

**B3, "Mastermind hedge proposals and Track D" (written later).** C2 "buy puts now" and C3 "cash in / roll down" proposals and C4's shape pick at the bridge's scheduled rolls (§10.6, H12) need a running bridge (`hedge_instrument` reads `none`, no programme exists: R-G1); Track D's shadow menus need a new after-close capture of about 13 names' chains and daily leg marks (§10.8, R-G2). Also the L1 promotion itself (Phase 4: a ruling on the b2-v1 record after ≥ 60 sessions), R2 select (Phase 5) and the risk-changing rungs R3, R4, auto R5, X2 (Phase 6+), each with its own written exception.

### B2's prerequisites (measured 2026-11-28 with read-only reads: sqlite `mode=ro`, `ps`, logs)

| Prerequisite (B1 Roadmap) | State on 2026-11-28 | What it gates in B2 |
|---|---|---|
| B1 merged and running; B1's Operator to-dos 1-6 | Merged at 2d87734 (2026-11-25); every daemon restarted 2026-11-28 23:48 JST, after the merge; Run 1 marked (`run_boundaries` holds runs 1 and 2). No session has run since the restart: `review_outcomes` and `decision_episodes` are empty. To-do 7 (the one-week `claude_usage` check) is owed | Section A entry |
| Blinded claim audit: 4 consecutive passing weeks (`python -m scripts.claim_audit report`) | **Not met.** 0 samples, 0 weeks. Earliest possible: ISO weeks 2026-W49 to W52 all pass, so about 2026-12-28; a quiet week breaks the run (B1 Task 26 ruling 4) | **Turning the brief on** (`mastermind.enabled: true`, Operator to-do 4): not the build or the merge |
| P7 gate open (`python -m scripts.envelope gate`) | **Shut.** `gate_status()` reads `gate_row_stale`; the last row (2026-11-23) reads `canary_history_short` with 3 of 10 canary sessions; the EOD stored no row on 2026-11-24. Earliest open: after about 7 more sessions with stored rows, about 2026-12-08 | HP's paper application (D29: `validate_hedge` refuses `hp_gate_shut`); any rung promotion (B1 R-G5) |
| A hedge instrument that quotes (HP and C1 only) | **Changed since B1's Roadmap.** XND quotes two-sided since 2026-11-20 10:30 ET (error 354 last seen 2026-11-19 14:30 ET): 76-156 legs a session on 11-20, 11-23, 11-24. QQQ's menu was empty on both 2026-11-23 captures ("no put in the delta band was quoted") and fine on 11-18, 11-19, 11-20, 11-24: intermittent, undiagnosed (Task 3 diagnoses it). The system was down 2026-11-25 to 11-28 | Section G entry (R-G3: 15 of the last 20 sessions with a priced XND default item) |

## Code facts (verified against `main` at 4d7c05a and read-only DB reads of 2026-11-28)

- **F1.** `regime_limits.claude_cut(deterministic, suggested, backend) -> int` is `src/engine/regime_limits.py:918-934`; `cut_applies` `:937-965`. Callers: `src/notify/sender.py:486`, `src/claude/eval/episodes.py:235` (three-argument form).
- **F2.** The auto branch is `sender._auto_queue_candidates` (`src/notify/sender.py:563-723`); its cut planner `_plan_claude_cut` `:465-537` returns `None` for no review; `_CutPlan` `:413-423`; the cut config and day counters are read only `if review_map:` (`:600-607`); the per-candidate call `:621-630`; `queued.append` `:684`; the override record `:688-698`. `claude_rungs.applies(name)` never raises (an unknown lever reads `False`).
- **F3.** The send-time pass is `approval.process_queued_orders` (`src/execution/approval.py:434`); its regime trim `_trim_to_regime` (`:247-314`) shrinks an order and rewrites its snapshot; the trims end at `pending = retrimmed` (`:683`), right before the second Rules Engine pass (`:685`). `tests/test_mastermind_b1_fence.py::test_the_engine_never_imports_the_rungs` forbids `claude_rungs` anywhere under `src/engine`, `src/execution`, `src/strategies`.
- **F4.** `TradeCandidate` (`src/common/schemas.py:784`) ends with `tap_only: bool = False` (`:858`); the frozen approval/order snapshot is `candidate.model_dump(mode="json")` (`sender.py:656`).
- **F5.** `claude_rungs` (`src/storage/claude_rungs.py`): `PREREG_VERSION = "b1-v1"` `:30`; `Lever(name, rungs, shipped, risk, call_kind)` `:36-50` with `call_kind: Literal["review","roll","none"]`; `latest_window` reads `review_outcomes` `:126-131`; `_evidence_blockers` compares `report["prereg_version"]` with `PREREG_VERSION` `:161` and the four stamp keys `:165-167`; `sign_off` `:212-220`. `tests/test_mastermind_b1_fence.py::test_the_prereg_versions_agree` pins `claude_rungs.PREREG_VERSION == episode_report.PREREG_VERSION == "b1-v1"`.
- **F6.** The episode recorder (`src/claude/eval/episodes.py`): `_CLAUDE_KINDS` `:80`, `PREREG_VERSION = "b1-v1"` `:83`, the steps tuple `:156-161`, `_record_blocked` `:549-585` and `_record_repairs` `:588-620` write `claude_pick=None, missing_cause="not_asked"`; `_resolve_one` `:864-876`; `_to_episode` `:939-968` passes `row.kind` as the `Episode.kind` (`Literal["entry","roll"]` in `episode_stats.py:43`). `DecisionEpisodeRow.kind` is `String(8)`. `episode_report.KINDS = {"cut": "entry", "exits": "roll"}` `:34`, `build_report` writes `"prereg_version": PREREG_VERSION` `:151`. The API spells the levers at `src/api/routers/claude_context.py:365` (`_EPISODE_LEVERS`), kept equal to `KINDS` by a test.
- **F7.** The fact layer's entry points: `fact_context.review_context` / `roll_context` (`src/claude/fact_context.py:146-186`), `_assemble(builders, budgets, total, now)` `:113-134`. `tests/test_mastermind_b1_fence.py::test_only_the_runner_and_the_prompt_tests_import_the_fact_context` (`:109-119`) allows only `src/claude/runner.py`. Importing `src.reporting.book_facts` loads `src.engine` and `src.engine.stabilisation` (through `src/storage/stabilisation.py:29`), nothing else of the engine (probe, 2026-11-28).
- **F8.** The scan's review: `scan.py:2085-2131` (`_build_review_context`, `_candidates_review_hash(top, vix, picture_version=..., dossier_keys=...)`, `review_candidates_call(..., picture_block=..., dossier_block=...)`, `review_outcomes.record(review_call, kind="review", ref=result.run_id)`). `ReviewCall` is `src/claude/runner.py:190-206`; `review_candidates_call` `:313-409`. `ReviewOutcomeRow` `src/storage/models.py:1096-1124`; additive columns go in `_ADDED_COLUMNS` (`src/storage/db.py:28`).
- **F9.** The launcher (`scripts/start.py`): `SERVICES` `:66-102`, `EOD_*` constants `:104-107`, `_find_stale_pids` patterns `:190-194`, the EOD state and tick `:290-416`, the loop's EOD call `:546-556`, the parser `:419-433`. `ibkr logs <name>` tails `logs/<name>.log` (`ibkr:63-74`).
- **F10.** The approval service's intraday loop (`src/notify/approval_service.py:2218`): rung demotion `:2280-2282`, the bridge hedge cycle `:2295-2303`, the hedge capture `:2316-2325`.
- **F11.** `validate_hedge` (`src/engine/risk_engine.py:1209-1344`): `hedge_claude_reserved` for any `hedge:claude:` ref `:1246-1249`; the bridge's windows `:1280-1293`; the H3 budget `:1304-1314`; the stress block, halt and slow breaker `:1333-1343`. `HedgeContext` `src/common/schemas.py:1021-1052`. `HedgeCfg` `src/common/config.py:3045-3127` (KEYS `:3059-3074`). `HEDGE_CLAUDE_PREFIX = "hedge:claude:"` `src/common/books.py:46`.
- **F12.** `hedge_view.open_hedges()` and `spend()` read every hedge order and fill with no source split (`src/common/hedge_view.py:157-245`); callers: `hedge/manager.py:352,429,511,515,555`, `hedge/context.py:145,160`, `reporting/book_facts.py:746`, `execution/position_audit.py:198`, `engine/risk_engine.py:205`, `analytics/shock_inputs.py:283`.
- **F13.** The hedge capture (`src/hedge/capture.py`): `capture_once` `:295-309` records "the menu was empty (no put in the delta band was quoted)" for an instrument whose `build_menu` returned no item, with no stage count; `_menu` `:250-285`; `quote_contracts` waits `_CHUNK_TIMEOUT_SECONDS = 6.0` for bid, ask, both sizes and `modelGreeks.delta`. `menu.build_menu` (`src/hedge/menu.py:134-197`) needs a delta and `0.15 <= |delta| <= 0.30`.
- **F14.** `cli.run_claude(prompt, *, cli_command, model, effort, timeout_seconds, cwd, disallowed_tools, slim=True, usage_kind)` returns `CliResult(text, error, latency_ms, cost_usd, raw)` with `error` in `cli_missing | timeout | cli_error | bad_envelope`; `cli.is_usage_limit(raw)` (`src/claude/cli.py:154-229`).
- **F15.** Data on 2026-11-28: `hedge_quotes` QQQ 2026-11-24 `P565@20270219` mid $14.41 (a $1,441 contract), XND `P226@20270219` mid $4.825 delta −0.171 (a $482.50 contract) at spot 261.06; the Run 2 boundary NLV is $588,867, so one HP unit at 0.1% is $588.87. `envelope_switch:hedge_instrument` reads `none`; `hedge_programme` and `hedge_orders` are empty. **`portfolio_snapshots.account` holds the account id: never copy a row into a fixture or a doc.**
- **F16.** `scripts/claim_audit.py` and `scripts/envelope.py` call `init_db()` before any subcommand; the orchestrator reads their state with `mode=ro` SQL instead, or runs them knowing `init_db` is a schema no-op on a migrated DB.

## Rulings made up front

Every open engineering choice is settled here, with what it costs if it is wrong. Sonnet never decides design: a question not answered here is a stop-and-ask.

**Section A**

- **R-A1, the store.** `data/mastermind.db`, its own engine and `MastermindBase` in `src/mastermind/store.py` (the `src/spreads/store.py` pattern, WAL), created by `init_mastermind_db()`, which `scripts/run_mastermind.py` calls on every run (the trading process never creates it). Tables (code in Task 1): `mm_runs`, `mm_briefs`, `mm_plan_items`, `mm_checks`, `mm_views`, `mm_probabilities`, `mm_hp_letters`, `mm_stances`. Naive-UTC timestamps; `day` is the ET session a row serves. *Cost if wrong:* a column added later through the spreads `_ADDED_COLUMNS` pattern.
- **R-A2, config.** A `mastermind:` block in `settings.yaml` (`MastermindCfg`, code in Task 1), not a new private file: `enabled: false` shipped, so the launcher schedules nothing and the process exits at once until the operator turns it on (Operator to-do 4). The model is `opus` (§9.1) at effort `high`; the call timeout 420 s (§9.4); the brief 1 + 1 retry; amendments ≤ 3 a day, ≤ 2 of them intraday (§9.1, §9.4). *Cost if wrong:* a key renamed in the example and the private copy.
- **R-A3, the trading DB is read, never written, by `src/mastermind/`.** The brief reads trading tables through one module, `src/mastermind/trading_read.py` (`mode=ro`, plain SQL), plus the B1 fact builders (which read through `session_scope` and write nothing, `test_reporting_never_writes_anything`). Intraday trigger rows are written by the trading process into its own DB (§12). *Cost if wrong:* none to any gate.
- **R-A4, the QQQ diagnosis is a count, not a fix.** Task 3 adds a per-stage funnel to every capture (chain expiries in the window, contracts wanted, qualified, with an ask, two-sided, with a delta, with |delta| in the band, items, priced items), logged and stored as `system_settings` `hedge_capture_funnel` (JSON, the last capture per instrument), printed by `python -m scripts.hedge_capture_report --funnel`. The menu rules do not change. *Cost if wrong:* the next empty QQQ capture still names its stage, which is the point.

**Section B**

- **R-B1, the plan's items (§9.3).** Each name item: `symbol` (a name the brief was asked about: held names plus the universe's `would_own` and `actively_wheeling`), `stance` in `add | hold | no_adds | reduce`, `max_new_lots` a plain integer ≥ 0, `until` an ISO date within 45 days or a shown `EV#` id (or absent), `reasons` (shown fact ids; at least one), `falsifier` `{fact, direction}` naming a shown `level=True` fact (its value copied by Python), and an optional `note` whose numbers must be grounded (B1's `ground_text`). Per-item validation drops and counts by cause (`malformed`, `unknown_symbol`, `duplicate`, `bad_stance`, `bad_lots`, `no_reason`, `bad_until`, `ungrounded`); an unshown id is removed and counted (`invalid_ids`) and the item kept if a reason remains; a missing or non-level falsifier keeps the item and counts `no_falsifier`. *Cost if wrong:* items dropped or kept on a stricter or looser reading; every drop is counted on the brief row.
- **R-B2, stance to cap (Python).** `no_adds` and `reduce` cap new CSP contracts on the name today at 0; `hold` at `max_new_lots` clamped to `mastermind.max_new_lots` (20); `add` has no cap (recorded for R0, no effect, §9.3). The cap counts **contracts of new cash-secured puts opened on the name in that ET session**, charged against orders already queued, working or filled today (`plan_caps.opened_today`). `reduce` also reaches the repair record as Claude's endorsement (R-D4), never an automatic sale. *Cost if wrong:* a `hold` cap read per order rather than per day allows more lots than the plan meant; the daily reading is the stricter.
- **R-B3, today only.** `plan_view` reads only rows whose `day` is today's ET date, `backend = 'cli'`, `failed = 0`; the newest item per symbol wins (an amendment supersedes the brief). A brief at 17:30 on day D writes `day` = the next trading session. A plan never carries over. *Cost if wrong:* none; a missing plan is the deterministic system.
- **R-B4, the plan input is the same exception and the same breaker (D1).** `claude_cut` gains keyword-only `plan_cap` and `plan_backend` (code in Task 6): `min(det, review_cut, plan_cap)`, a plan cap counting only with `plan_backend == "cli"` and as a plain integer ≥ 0. The sender applies the plan's part only while **both** `claude_rungs.applies("cut")` and `claude_rungs.applies("plan_cap")` read true; `cut_applies` (live record-only, the paper switch, the breaker) then governs the combined number exactly as it governs the review's. The breaker's denominator counts a candidate with a CLI review or, while the plan input applies, a CLI plan cap. *Cost if wrong:* none in B2: `plan_cap` ships at R0.
- **R-B5, the new lever and its interaction with B1's rung storage.** `claude_rungs.LEVERS` gains `"plan_cap": Lever("plan_cap", ("R0", "R1"), "R0", "reducing", "brief", prereg="b2-v1")`. `Lever` gains a `prereg: str` field (the four B1 levers read `"b1-v1"`); `_evidence_blockers` and `sign_off` compare the report's `prereg_version` with `lever.prereg`; `latest_window("brief")` reads `brief_view.latest_window()` (the newest CLI brief's model, effort, prompt hash, context version). `PREREG_VERSION = "b1-v1"` stays (B1's fence pins it). Demoting `cut` also stops the plan input (R-B4's "both"); demoting `plan_cap` leaves the review's cut alone. Promotion needs the P7 gate, a signed b2-v1 `plan_cap` report and, in live, `claude_cut.apply_live`. *Cost if wrong:* a lever whose report cannot be signed; promotion stays blocked, never granted.
- **R-B6, the availability log (§10.1).** `plan_cap_records` (`PlanCapRecordRow`, trading DB, one writer `src/storage/plan_caps.py`): one `queue` row per auto-opened CSP the sender considered (with or without a plan or a review) and one `send` row per send-time re-read, unique per (candidate, phase, ET day). It holds the plan item, its room, the review's backend and cut, the combined number, the attribution (plan first, then the review on the remainder) and whether the plan's part was applied. A plan that would have bound is a record, never a `sizing_actions` row, while the input is at R0. *Cost if wrong:* a column the report wants later; the raw numbers are all there.
- **R-B7, send time (§12: "re-read at send time").** `process_queued_orders` re-reads `plan_view.csp_cap` for every queued auto CSP after the regime trim (`_trim_to_plan`, code in Task 6). The sender freezes its rung reading on the order as `TradeCandidate.plan_input` (`"apply"` / `"record"`; `"off"` for every other order) because execution may not read a rung (F3). `"apply"` lowers the order (never raises it), cancels it at zero and records a `claude_cut` sizing action; `"record"` writes the `send` row only. The send-time re-read does not consult the breaker; its applied zeroes enter the next queue-time count through their `claude_cut` rows. *Cost if wrong:* a send-time zero outside the day's breaker share for one cycle; inert in B2.
- **R-B8, `brief_view` is everyone else's window.** `src/common/brief_view.py` (`mode=ro`, plain SQL, imports only `src.common.config`) serves the episode recorder, the API, the reviewer's PLAN block, `claude_rungs.latest_window("brief")` and the reports: briefs, items with their text, views, questions, HP letters, run causes. The engine, execution and strategies never name it (a fence test). *Cost if wrong:* none.

**Section C**

- **R-C1, the one-shot process.** `scripts/run_mastermind.py --kind brief|check|amend [--now ISO]`: its own exception boundary (every failure is an `mm_runs` row with its cause and exit code 0, so the launcher never restarts it in a loop), no IBKR connection, no clientId, `init_mastermind_db()` first. `mastermind.enabled: false` exits 0 with one log line and writes nothing. *Cost if wrong:* none.
- **R-C2, the governor (§9.4, D8, D17).** Per plan day: at most one brief run with 1 + `brief_retries` calls; at most `amendments_per_day` amendment calls, of which at most `intraday_amendments_per_day` come from intraday triggers; past a budget the run records `missing` with cause `budget` and calls nothing. Retries: one on `timeout`, `cli_error` or `bad_envelope`; never on a usage limit, except one call on `mastermind.degrade_model` when it is set (ships empty) and stamped with that model (a separate window). A prompt over `prompt_max_tokens` is not sent (cause `oversize`). **Ollama is never called** (no code path names it). *Cost if wrong:* a missed brief on a transient error the second retry would have saved; recorded as missing.
- **R-C3, missing causes.** B1's R-F6 causes plus `budget`, `oversize`, `parse` (the reply is not the JSON object), `late` (a pre-open amendment past `amend_deadline`), `disabled`, `no_trigger`, `no_plan` (an episode on a day with no CLI brief). A missing, failed or invalid plan means the deterministic system and the day is recorded with its cause (§9.3). *Cost if wrong:* a cause label.
- **R-C4, the brief's inputs.** The B1 fact layer through a new `fact_context.brief_context(names, now)` (the five blocks, budgets BOOK 3,500, MARKET 1,500, EVENTS 2,500, NAMES 6,000, TRACK 1,500, scaled to `mastermind.facts_max_tokens` 16,000), plus Python's own numbered menus: `BL#` today's non-Claude `sizing_actions` (ladder-blocked and regime-trimmed lots, each with its deterministic and sent contracts; menu `sent` / `deterministic`), `RP#` today's open `repair_proposals` (menu `take` / `skip`), `PQ#` the guardrail's questions, the deterministic regime per index, and yesterday's falsifiers as booleans (fired / held / unmeasured), never yesterday's prose (§9.3). The brief is told `add` has no effect and is not graded. No web, no tools (§3 line 8, D3). *Cost if wrong:* a longer prompt; Operator to-do 8 measures it.
- **R-C5, the 08:45 check (deterministic, §9.1).** For the day's plan: (a) every falsifier (thesis and items) against the last settled close (`price_history`) and the pre-market price (`src.data.factory.get_intraday_price_provider()`, 5-minute bars incl. pre-market; unavailable = `unmeasured`, never fired); (b) every High-impact econ event of the morning whose actual differs from its consensus by more than its playbook `tolerance` (news.db through `src.news.store.readonly` and `queries`, the playbook through `src.news.playbook.load_playbook`); (c) a planned name reporting before the open today (`fundamentals_cache.next_earnings_date == today`); (d) a planned name whose pre-market price is more than `gap_atr` (1.5) ATR14 from its last close. Each flag names its item; an amendment runs for the flagged names only, in the same process, if the budget allows and before `amend_deadline` (09:20). *Cost if wrong:* an amendment more or less; record-only in B2.
- **R-C6, intraday triggers (§9.1, §12).** A trading-DB table `mastermind_triggers` (`MastermindTriggerRow`, one writer `src/storage/mastermind_triggers.py`), written by the approval service's intraday loop: `regime` (an index's stored regime label differs from the one the day's brief saw), `breaker` (a breaker halt or the slow breaker), `index_shock` (SPY or QQQ at least `index_shock_pct` 2% below the prior close, from the intraday price provider), `name_move` (a held name at least `name_move_atr` 2 ATR14 from its prior close). Deduplicated per (kind, names, ET day). Nothing on the order path waits for or calls the Mastermind. *Cost if wrong:* one more or fewer amendment trigger a day; ≤ 2 intraday calls a day bound it.
- **R-C7, the launcher (§12).** `scripts/start.py` schedules three one-shots like the EOD: `brief` once per trading day at `brief_time` (17:30 ET), `check` once per trading day at `check_time` (08:45), `amend` polled every `trigger_poll_minutes` (5) from `intraday_from` to `intraday_until` (09:30-15:00) on trading days; at most one Mastermind run alive; a run past `run_timeout_minutes` (20) is killed like a hung EOD; state in `data/mastermind_scheduler_state.json` (`{"brief": date, "check": date}`); `--no-mastermind` skips it; `mastermind.enabled: false` spawns nothing. An amend poll with no unconsumed trigger exits in under a second (it reads the trigger table read-only before importing the prompt stack). *Cost if wrong:* 78 short-lived processes a day at most.
- **R-C8, the pause (§9.1).** Exists only while the plan input applies (R-B4's "both"): an auto CSP on a name with a `mastermind_triggers` row younger than `pause_minutes` (20) and no CLI amendment naming it since (`plan_view.amended_since`) is not queued this cycle (an `availability` row says `why="paused"`); after 20 minutes it proceeds on the deterministic answer. While the input is record-only nothing pauses. *Cost if wrong:* none in B2.

**Section D**

- **R-D1, the plan-blind holdout (§11.2).** A scan's reviewer sees the PLAN block unless `int(sha256(run_id)[:8], 16) % 100 < holdout_pct` (25): the scan's own id decides, so the split is reproducible and blind to the candidates. `review_outcomes` gains `plan_shown` (bool, null when no plan existed) and `plan_brief_id`. The PLAN block is LLM prose and says so in its header; Ollama gets none (B1 R-E2). The review hash for reuse (S5) includes the plan key, so a reused review never read another plan. `strategist.PROMPT_VERSION` is bumped (a new window). *Cost if wrong:* a holdout share off by a little on few scans.
- **R-D2, the `plan` episode (§10.1, §11.2).** One per auto CSP `queue` row of `plan_cap_records` whose candidate is in the verdict ledger: menu `"0"`..`"B"` (B the deterministic size), baseline `B`, Claude's pick `min(B, plan_room)` (the plan alone; `B` with no cap), the dumb rule `same_bet_halve`, always-skip `"0"`, clustered by ET day, valued exactly as an `entry` (`_resolve_entry`); `_to_episode` reads kind `plan` as an `Episode` of kind `entry`. A day with no CLI plan item for the name is missing with the day's brief cause (`no_plan` when no brief run exists). Windows carry the brief's stamp and `prereg_version: "b2-v1"`. *Cost if wrong:* a pick measured as the plan alone, which is what the lever is.
- **R-D3, the R0 shadow on blocked lots and the "would ease" record (§10.5, D9).** The brief at 17:30 on day D gives a view on each of D's `BL#` items (`sent` = keep the block, `deterministic` = would ease) and a market-level `would_ease` with its `regime_read`. The EOD of the next session attaches them to D's `blocked` episodes: a view becomes `claude_pick` with the brief's window; an item the brief omitted is missing `omitted`; no brief is the run's cause. Report lever `ease` (kind `blocked`). Never applied (D9). *Cost if wrong:* a view a day late on the record, never on a size.
- **R-D4, the endorsement of repair proposals (§7).** The same mechanism over `RP#` (`take` = endorse, `skip`), report lever `repair` (kind `repair`). The brief chooses which to endorse with reasons tied to fact ids; the card and the tap are unchanged (P10: tap-only); every proposal is shadow-valued tapped or not (B1). A `reduce` stance on a name with an open proposal counts as `take` only if the brief also says so on its `RP#`. *Cost if wrong:* none to any order.
- **R-D5, the probability guardrail (§11.4, §17).** Up to `probability_questions` (5) exogenous questions a brief, built by Python: for the planned names with a close and a stored IV (largest NLV share first), "P(<SYM> closes at or above <K> on <date>)", the date 5 sessions ahead, K the listed-strike-free level `round(close × exp(−0.5 × iv × sqrt(5/252)), 2)`; the market baseline is `black_scholes.prob_otm_d2(close, K, dte=<calendar days to the date>, iv=<the stored IV as a decimal>, right="P")` (a put's N(d2) is P(S_T ≥ K)), stored with the question. Claude's answer is validated to [0, 1]. Python resolves each at its date's settled close; `scripts/probability_report.py` prints n, Brier, Brier skill against the baseline, resolution and a 5-bucket reliability table. **It feeds nothing**; it is cut at the Phase 4 ruling if no lever reads it (Operator to-do 12). *Cost if wrong:* five lines a brief.
- **R-D6, the pre-registration (§11.1).** `docs/runs/run-2/preregistration-mastermind-b2.md`, version `b2-v1`, committed in Task 16 before the first brief can run (the window opens when the operator sets `mastermind.enabled: true`). It covers the `plan_cap` lever (the §5.1 R1 bar: ≥ 60 sessions record-only; it binds where the review did not on at least one candidate, or the holdout shows the reviewer ignoring the plan; it beats the matched random cut at the 5th-percentile lower bound; the claim audit's 4 passing weeks at the sign-off date; and B1's bars on the `plan` episodes), the `ease` and `repair` records (R0, never a grant), the guardrail (never a criterion), and, in its HP section (filled by Task 24), §11.12. *Cost if wrong:* a new version file before the window opens.

**Section E**

- **R-E1, the API and the page.** `GET /claude/plan` (today's plan items, the newest brief's stamp, cost and cause, the 08:45 check's flags, the last 20 plan days' state by cause, the availability log's last 20 sessions, and from Part 2 the HP state) read through `brief_view` and the storage readers; one "Today's plan" card appended to `/more/claude`. Read-only; the API still writes only `app_commands`. *Cost if wrong:* a card's layout.

**Section G (Part 2)**

- **R-G1, C2, C3 and C4 go to B3.** They act on the bridge's programme, and none runs: `hedge_instrument` reads `none`, `hedge_programme` is empty (F15). Building them now is untestable in the field. *Cost if wrong:* if a bridge starts before B3, its scheduled rolls buy the default item with no shadow C4 pick (C4 is record-only anyway) and no C2/C3 proposal is made (a tap adds no authority).
- **R-G2, Track D goes to B3.** Its menu needs a daily after-close capture of about 13 names' chains and daily marks of every idea's legs until exit, a second capture system on the line budget, for a record whose bar is 2-4 years away (§11.13). *Cost if wrong:* about 30-60 of the 250 ideas a later start forgoes; no money.
- **R-G3, Section G's instrument gate.** HP's instrument is `hedge.hp.instrument` (XND), or the `hedge_instrument` switch's value when it names XND or QQQ. The section opens when the bridge capture priced a default item on that instrument on at least 15 of the last 20 sessions with a capture (`hedge_quotes`, `is_default` with a mid), and Task 3's funnel shows no unexplained empty stage on it in those 20. *Cost if wrong:* Part 2 starts later than the data would allow.
- **R-G4, HP's mechanics (§10.7, H13, H14).** Unit = `unit_pct_nlv0` (0.1%) of NLV0, NLV0 being the Run 2 boundary's `nlv_usd` ($588,867, unit $588.87) unless `hedge.hp.nlv0_usd` is set; units accrue from `hp_state.started_on` (set by `python -m scripts.hp start`): one on the start day and one every 30 days, at most 3 banked (an accrual over the cap is lost), less one per buy (`banked_units`, code in Task 20); at most 12 buys in any 365 days (`hp_year_cap`: day 0 plus 12 accruals would allow 13); one buy a session; ≤ 3 units open at cost. The menu (code in Task 21): tenors 30-45 and 60-90 days to the **send day**, long |delta| bands 0.25-0.35 ("about 0.30") and 0.15-0.20, outright and vertical (≥ 10% of spot wide), lettered A-H in that fixed order, an item only when one unit buys a whole contract and both legs quote within 10% of mid; `N` (no buy) always, the default. Built at the day's last capture slot (14:30 ET) and stored as one `hedge_hp_menus` row. *Cost if wrong:* one unit's timing.
- **R-G5, HP's channel.** The brief (17:30) or an amendment names a letter (`hedge.hp_letter`) with reasons and a falsifier; `plan_view.hp_letter(menu_id, letters)` returns it or `N`. `src/hedge/hp.py` sends in `send_window_et` (10:00-10:30) the next session, or within `amend_send_minutes` (30) of an amendment's letter: it re-quotes the item's legs (`executor.quote_candidate`), recomputes the contracts **downward only** (`min(menu contracts, contracts_for_unit(unit, fresh debit))`), runs `validate_hedge` with HP's context at decision time and `execute_hedge` with the same gate at send time. While the P7 gate is shut (D29) the decision is recorded `shadow` with the gate's reasons and nothing is sent; the letter is valued in shadow. Exits are Python's: a sale at `exit_dte` (21) days left, through the same executor and gate. *Cost if wrong:* a buy a session later.
- **R-G6, HP's gate (code in Task 23).** A `hedge:claude:` order passes `validate_hedge` only with an `HpContext` (`hedge_claude_reserved` otherwise, so the bridge's context can never send one), never in live (`hedge_paper_only`, `hedge_claude_live`), and only under HP's terms (`hp_gate_shut`, `hp_record_only`, `hp_no_unit`, `hp_spend`, `hp_open_cap`, `hp_pace`, `hp_year_cap`, `hp_dte`, `hp_delta`, `hp_quote_wide`, `hp_vertical_width`, `hp_budget_unmeasured`) in place of the bridge's windows, budget and stress block (H14: paper only); every common check still binds (structure, two-sided fresh quotes, max loss, the clash rules, the QQQ route, the delta cap, the halt, the slow breaker). *Cost if wrong:* a refused buy; never an unbounded one.
- **R-G7, HP's book.** HP's `hedge_id` starts `hp` and its ref is `hedge:claude:<hedge_id>`; the ledger already tags `hedge:` refs `book="hedge"`. `hedge_view.open_hedges(source=...)` and `spend(source=...)` gain `source: Literal["all", "bridge", "hp"] = "all"`; the bridge's programme and H3 budget read `bridge`, HP's budget reads `hp`, every other reader keeps `all` (every hedge leg is a hedge: no headroom credit, hard line 9; counted in S10_net and the daily loss leg). *Cost if wrong:* the bridge's budget charged for HP's puts (refuses bridge buys early), never the reverse.
- **R-G8, HP's record and breaker (§11.12, §11.3 revision 4).** Every HP decision (sent, shadow, no buy) and the schedule control are valued per unit spent from captured mids of the same `conId` (the day's capture, or HP's own mark capture of open and shadow legs at 14:30), with the measured half-spread on entry and exit; when a leg has no capture that session, Black-Scholes at the leg's last captured IV and the captured spot ratio, labelled `bs_fallback`; **never `iv_history`**. Controls: the schedule (one unit on each accrual day, the default item), random timing (1,000 draws, seed 20261128, from banked sessions, within each VIX state < 15, 15-25, ≥ 25, with Claude's item mix and with the default item; Claude's percentile reported), no hedge, the block counterfactual (buys made at VIX ≥ 25 removed). The breaker (evaluated at HP's first cycle each session): cumulative realised and marked loss ≥ 6 units since the start, or ≥ 4 units behind the schedule control over any rolling 6 months, or any breaker halt or slow breaker, sets `hp_state.record_only` with its reason; only `python -m scripts.hp reset` clears it. *Cost if wrong:* a shadow value off by a spread; the stop is human-reset.
- **R-G9, C1 (§10.6, §11.11).** The brief's `hedge.stance` in `hold | add | cash_in | none` with a reason and a falsifier; `add` names a letter of the same HP menu (no bridge menu exists, R-G1). Stored in `mm_stances`; record only. Valued as R-G8 values an HP letter (the `add` item against `none`); `hold` and `cash_in` against no programme value as `none` and are counted, not scored, until a bridge runs. *Cost if wrong:* C1's `add` valued on HP's tenors rather than the bridge's.

**Section H**

- **R-H1, CLAUDE.md.** The core invariant gains its second half: §3's hard lines 1-12 verbatim in substance (D10, D22), and a **third written exception, HP**, worded in Task 25 (paper only, refused live by the Rules Engine, applied only while the P7 gate is open, Claude chooses when and a menu letter of Python's menu, a fixed unit, no headroom credit, Python's exits, its breaker). The `claude_cut` exception's text gains the plan input (R-B4, R-B5). The fences gain `src/mastermind/`, `plan_view`, `brief_view`. *Cost if wrong:* wording of the binding file, reviewed by Opus and read by the operator before the merge.
- **R-H2, `.opencode/agent/ibkr.md`** restates the invariant; it is updated with the same exceptions. *Cost if wrong:* an opencode session with a stale restatement.
- **R-H3, the restarts.** Part 1: `./ibkr restart` (approval service and monitor pick up the plan input, the triggers, the holdout; the launcher picks up the Mastermind schedule; the API the plan route). Part 2: `./ibkr restart` again (the HP cycle and capture). The Mastermind process and the EOD load fresh code each run. *Cost if wrong:* stale daemons (project memory: they never hot-reload).

## Global Constraints

- Paper only. The Rules Engine (`src/engine/risk_engine.py`) stays the only path to an order; HP's orders pass `validate_hedge` twice.
- No LLM output reaches a gate, a weight, a strike, a price or an exit. Claude's plan reaches a size only through `claude_cut` (lower only, CLI only, R0 shipped); its HP letter reaches an order only as a letter of Python's menu, with Python's size, price, gate and exit (hard lines 2, 10).
- Ollama never plans and never yields a cap or a letter (hard line 7, D8): no module in `src/mastermind/` names it, and `plan_view` reads only `backend = 'cli'` rows.
- `src/mastermind/` imports nothing from `src.engine`, `src.execution`, `src.strategies`, `src.orchestrator`, `src.monitor`, `src.notify`, `src.spreads*`, `src.value*`, `src.hedge`, `src.ledger`, `src.api`, `src.ibkr` or `ib_async`, and from `src.claude` only `cli` and `fact_context`; nothing outside it imports it (scripts aside); only it constructs `Mm*Row` rows.
- `plan_view` and `brief_view` open `mode=ro`, use plain SQL and import only `src.common.config`.
- `tests/test_web_fence.py::test_reporting_never_imports_the_enrichment_loop` is a **substring** check: no file under `src/reporting/` may contain the dotted reasoning-layer package name, not even in a docstring. Write "the reasoning layer" instead. `tests/test_mastermind_b2_fence.py` parses imports with `ast` instead, so a docstring there is safe; `tests/test_mastermind_b1_fence.py`'s trading-path checks are substring checks too (never write `brief_view`, `claude_rungs` or `review_outcomes` in a file under `src/engine`, `src/execution`, `src/strategies`).
- Every Claude row carries model, effort, prompt version, prompt hash, context version and backend.
- Never import or run a `scripts.run_*` service module (`run_api`, `run_approval_service`, `run_eod`, `run_monitor`, `run_news`, `run_research_worker`, `run_spreads`, `run_value`) and **never run `scripts.run_mastermind` against the live DB**: use `py_compile`, tests, and DB copies (`--now` and a patched `_resolve_url`).
- Never `git add` a private config, `data/`, or anything holding an account id.
- Work only in the worktree `.claude/worktrees/mastermind-b2` on `feat/mastermind-b2` (Part 2: `mastermind-b2-hedge`).

## Review Focus

1. **A brief that runs late or twice.** The launcher restarted at 17:40 must not fire a second brief; a brief whose call outlives 17:30's run must be killed at 20 minutes and recorded `missing` (Task 12 tests `test_a_restart_after_the_brief_fires_nothing`, `test_a_hung_run_is_killed_and_the_slot_stays_used`).
2. **Yesterday's plan read today.** A plan for Friday must give nothing on Monday, and a brief written on Friday evening for Monday must not apply on Saturday (Task 5 test `test_only_todays_cli_plans_are_read`; Task 9 test `test_a_friday_brief_serves_monday`).
3. **One name, two lots in a day.** A `hold 3` cap is charged against what the name already opened, across scans and in the same batch (Task 6 test `test_hold_is_charged_against_what_the_name_opened_today`).
4. **The reviewer anchors on the plan.** The holdout split is by scan id, reproducible, and the reuse hash changes with the plan (Task 13 tests `test_the_holdout_is_a_quarter_of_scans_by_run_id`, `test_a_new_plan_breaks_review_reuse`).
5. **An HP letter for a menu that changed.** A letter for yesterday's menu id, or a letter not on the menu the hedge side holds, is no buy; a re-quote that costs more than the unit lowers the count, and to zero sends nothing (Task 5 test `test_hp_letter_is_one_of_todays_menu_letters_or_no_buy`; Task 23 test `test_a_dearer_requote_lowers_the_count_never_raises_it`).

## File structure

| Path | New / changed | Responsibility | Task |
|---|---|---|---|
| `src/mastermind/__init__.py`, `store.py`, `src/common/config.py` (`MastermindCfg`), `config/examples/settings.yaml`, `tests/conftest.py` | new / changed | The database, the config, the test isolation | 1 |
| `tests/test_mastermind_b2_fence.py`, `tests/test_eval_skills.py`, `tests/test_regime_fence.py` | new / changed | The fence | 2 (grows) |
| `src/hedge/capture.py`, `scripts/hedge_capture_report.py` | changed | The capture funnel | 3 |
| `src/mastermind/plan.py` | new | The validator | 4 |
| `src/common/plan_view.py`, `src/common/brief_view.py` | new | The two read-only views | 5 |
| `src/engine/regime_limits.py`, `src/storage/plan_caps.py`, `src/storage/models.py`, `src/common/schemas.py`, `src/notify/sender.py`, `src/execution/approval.py` | changed / new | The plan input at queue and send time, the availability log | 6 |
| `src/storage/claude_rungs.py` | changed | The `plan_cap` lever | 7 |
| `src/claude/fact_context.py`, `src/mastermind/trading_read.py`, `context.py`, `prompts.py`, `questions.py` | changed / new | The brief's inputs and prompt | 8 |
| `src/mastermind/governor.py`, `brief.py`, `scripts/run_mastermind.py` | new | The call, the governor, the process | 9 |
| `src/mastermind/check.py`, `amend.py` | new | The 08:45 check and amendments | 10 |
| `src/storage/mastermind_triggers.py`, `src/notify/approval_service.py`, `src/notify/sender.py` | new / changed | Triggers and the pause | 11 |
| `scripts/start.py`, `ibkr` | changed | The schedule | 12 |
| `src/claude/plan_context.py`, `src/claude/runner.py`, `src/claude/prompts/strategist.py`, `src/orchestrator/scan.py`, `src/storage/review_outcomes.py`, `src/storage/db.py` | new / changed | The PLAN block and the holdout | 13 |
| `src/claude/eval/episodes.py`, `episode_stats.py` | changed | `plan` episodes; blocked and repair views | 14 |
| `src/mastermind/questions.py`, `scripts/probability_report.py` | new | The guardrail's resolution and report | 15 |
| `src/claude/eval/episode_report.py`, `scripts/episode_report.py`, `src/api/routers/claude_context.py`, `docs/runs/run-2/preregistration-mastermind-b2.md` | changed / new | The levers' reports and the pre-registration | 16 |
| `src/api/routers/claude_context.py`, `src/api/models/claude_context.py`, `web/features/claude-context/*` | changed | The page | 17-18 |
| `src/storage/hp_state.py`, `scripts/hp.py`, `src/common/hedge_view.py`, `src/hedge/store.py`, `src/hedge/manager.py`, `src/hedge/context.py`, `src/common/config.py` (`HedgeHpCfg`), `src/storage/models.py` | new / changed | HP's config, state, units, tables and the book split | 20 |
| `src/hedge/hp_menu.py`, `src/hedge/capture.py` | new / changed | HP's menu and its capture | 21 |
| `src/mastermind/context.py`, `brief.py`, `store.py` | changed | The C1 stance and the HP letter in the brief | 22 |
| `src/engine/risk_engine.py`, `src/common/schemas.py`, `src/hedge/hp.py`, `src/notify/approval_service.py` | changed / new | HP's gate and cycle | 23 |
| `src/hedge/hp_record.py`, `scripts/hp_report.py` | new | HP's and C1's record, HP's breaker | 24 |
| `CLAUDE.md`, `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `README.md`, `.opencode/agent/ibkr.md` | changed | Docs | 19, 25 |

---

# Part 1 (no gate beyond B1 running; merged record-only)

## Section A: Foundations (Tasks 1-3) · model: sonnet (effort high)

**Entry checks.**
1. The A0 row is filled and its baseline recorded.
2. B1 is running: `ps -eo lstart,command | grep -E "scripts\.(start|run_)"` shows every daemon started after 2026-11-25 22:59 +0900 (the 2d87734 commit); `git log --oneline -1 main` is 4d7c05a or a descendant that only touches docs.
3. `grep -n "^def claude_cut" src/engine/regime_limits.py` prints `:918`; `grep -n "^class Config(BaseModel)" src/common/config.py` prints `:3204`; `grep -n "def capture_once" src/hedge/capture.py` prints `:295`.

**Reads:** CLAUDE.md (the core invariant, the news and value fences, the doc-update table); spec §12; this plan's R-A1 to R-A4, F9, F13; `src/spreads/store.py:262-335` (the engine pattern); `tests/test_value_fence.py:1-80, 157-310` (the fence style); `tests/test_regime_fence.py:20-110`; `tests/test_eval_skills.py:118-160`; `src/hedge/capture.py`; `scripts/hedge_capture_report.py:262-282`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_mastermind_store.py tests/test_mastermind_b2_fence.py tests/test_hedge_capture.py tests/test_hedge_capture_funnel.py tests/test_config_keys.py` green.

### Task 1: The database and the config

**Files:** Create `src/mastermind/__init__.py`, `src/mastermind/store.py`, `tests/test_mastermind_store.py`. Modify `src/common/config.py` (insert `MastermindCfg` before `class Config(BaseModel):` at `:3204`; add `mastermind: MastermindCfg = Field(default_factory=MastermindCfg)` after `value:` at `:3227`; add `mastermind_db_url_abs()` and `mastermind_workdir()` before `contract_cache_url_abs` at `:3284`), `config/examples/settings.yaml` (a `mastermind:` block at the end, every key with its comment), `tests/conftest.py` (the autouse fixture below, before `def hedge_db` at `:111`), `.gitignore` (`data/mastermind_scheduler_state.json`; `data/*.db` is already ignored: check with `git check-ignore data/mastermind.db`).

**Interfaces:**
- Produces: `MastermindCfg` (fields below), `Config.mastermind`, `Config.mastermind_db_url_abs() -> str`, `Config.mastermind_workdir() -> Path`; `src.mastermind.store`: `MastermindBase`, the eight `Mm*Row` classes, `get_mastermind_engine()`, `reset_engine()`, `init_mastermind_db()`, `mastermind_session()` (a context manager yielding a `Session`, commit on exit), `_resolve_url()` (patched in tests).

- [x] **Step 1: Write `tests/test_mastermind_store.py`** with:
  - `test_init_creates_only_mastermind_tables`: point `store._resolve_url` at `tmp_path / "mastermind.db"`, `reset_engine()`, `init_mastermind_db()`; `sqlite3` lists exactly `{"mm_runs", "mm_briefs", "mm_plan_items", "mm_checks", "mm_views", "mm_probabilities", "mm_hp_letters", "mm_stances"}`; `MastermindBase.metadata.tables` and `src.storage.models.Base.metadata.tables` share no name.
  - `test_a_session_commits_and_rolls_back`: a row added in a session that raises is not stored; one in a clean session is.
  - `test_the_shipped_config_is_off_and_outside_the_repo`: `get_config().mastermind.enabled is False`, `model == "opus"`, `timeout_seconds == 420.0`, `brief_retries == 1`, `amendments_per_day == 3`, `intraday_amendments_per_day == 2`, `pause_minutes == 20`, `holdout_pct == 25`; `MastermindCfg(workdir=str(ROOT / "x"))` raises `ValidationError`; `MastermindCfg(brief_time="5:30")` raises.
  - `test_the_conftest_keeps_tests_off_the_operators_file`: `store._resolve_url()` does not end in `/data/mastermind.db` under the repo, and `src.common.plan_view._path()` (Task 5; mark the test `skipif` the module is absent until then) points under the session temp dir.
- [x] **Step 2: Run** `python -m pytest -q tests/test_mastermind_store.py`. Expected: FAIL (`ModuleNotFoundError: src.mastermind`).
- [x] **Step 3: Create `src/mastermind/__init__.py` and `src/mastermind/store.py`** (all eight tables prototyped green):

```python
"""The Mastermind (spec §9, §12): the post-close brief, the pre-open check and amendments.

Enrichment tier. Reaches Claude only through ``src.claude.cli`` (slim, from
``mastermind.workdir``, outside the repo). Writes only ``data/mastermind.db``; the trading path
reads the plan only through ``src.common.plan_view``. Imports nothing from the trading path,
the other books or the hedge package (``tests/test_mastermind_b2_fence.py``).
"""
```

```python
"""``data/mastermind.db``: the Mastermind's own SQLite file (Mastermind B2 Task 1; spec §12).

A separate engine and ``MastermindBase`` (the ``src/spreads/store.py`` pattern), so ``create_all``
can never build a Mastermind table in the trading DB or a wheel table here. Timestamps are naive
UTC. Only ``src/mastermind/`` constructs these rows (``tests/test_mastermind_b2_fence.py``); the
trading path reads them only through ``src/common/plan_view.py`` and everyone else through
``src/common/brief_view.py``, both ``mode=ro`` plain SQL.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from src.common.config import get_config


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class MastermindBase(DeclarativeBase):
    pass


class MmRunRow(MastermindBase):
    """One run of ``scripts/run_mastermind.py`` (brief, check or amend): its day and how it ended.
    ``status`` is ``ok``, ``missing`` (with its ``cause``, R-F6 plus ``budget``, ``late``,
    ``disabled``, ``no_trigger``) or ``running`` (a run that never finished reads as one)."""

    __tablename__ = "mm_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8))  # brief | check | amend
    day: Mapped[date] = mapped_column(Date, index=True)  # the plan day the run serves
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="running")
    cause: Mapped[str | None] = mapped_column(String(20), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")


class MmBriefRow(MastermindBase):
    """One brief or amendment call (the ``spread_day_plans`` pattern, spec §9.3): prompt, raw
    response, the R-E5 stamp plus ``backend``, latency, cost and ``failed``. ``day`` is the ET
    session the plan applies to (a brief at 17:30 serves the next session). Only a row with
    ``backend == "cli"`` and ``failed`` false can carry a plan the trading path reads."""

    __tablename__ = "mm_briefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(8))  # brief | amend
    day: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    backend: Mapped[str] = mapped_column(String(8), default="cli")
    model: Mapped[str] = mapped_column(String(64), default="")
    effort: Mapped[str] = mapped_column(String(12), default="")
    prompt_version: Mapped[str] = mapped_column(String(16), default="")
    prompt_hash: Mapped[str] = mapped_column(String(12), default="")
    context_version: Mapped[str] = mapped_column(String(12), default="")
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(String(20), nullable=True)
    failed: Mapped[bool] = mapped_column(Boolean, default=False)
    prompt_text: Mapped[str] = mapped_column(Text, default="")
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    thesis: Mapped[str] = mapped_column(Text, default="")
    regime_read: Mapped[str | None] = mapped_column(String(12), nullable=True)
    would_ease: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    falsifiers: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[dict] = mapped_column(JSON, default=dict)  # opportunities / avoids (operator)
    facts: Mapped[dict] = mapped_column(
        JSON, default=dict
    )  # the shown fact snapshot {id: [key, text, values, level]}
    dropped: Mapped[dict] = mapped_column(JSON, default=dict)  # {reason: count}
    n_items: Mapped[int] = mapped_column(Integer, default=0)
    names: Mapped[list] = mapped_column(JSON, default=list)  # an amendment's names
    trigger_ids: Mapped[list] = mapped_column(JSON, default=list)


class MmPlanItemRow(MastermindBase):
    """One validated name item of a brief or an amendment (spec §9.3). Only valid items are
    stored; the brief row counts the dropped ones by reason."""

    __tablename__ = "mm_plan_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    stance: Mapped[str] = mapped_column(String(8))  # add | hold | no_adds | reduce
    max_new_lots: Mapped[int] = mapped_column(Integer, default=0)
    until_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    until_event: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MmHpLetterRow(MastermindBase):
    """Claude's paper put budget letter for one session's menu (spec §10.7): ``letter`` is a menu
    letter or ``N`` (no buy); ``day`` is the session Python would send in."""

    __tablename__ = "mm_hp_letters"
    __table_args__ = (UniqueConstraint("brief_id", name="uq_mm_hp_letters_brief"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    menu_id: Mapped[int] = mapped_column(Integer)
    letter: Mapped[str] = mapped_column(String(1))
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MmCheckRow(MastermindBase):
    """One 08:45 deterministic check (spec §9.1): the flags (``[{symbol, cause, detail}]``), every
    falsifier's state (``[{fact, state}]``, ``fired`` / ``held`` / ``unmeasured``) and what could
    not be read (``unmeasured``: ``premarket``, ``news``)."""

    __tablename__ = "mm_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    flags: Mapped[list] = mapped_column(JSON, default=list)
    falsifiers: Mapped[list] = mapped_column(JSON, default=list)
    unmeasured: Mapped[list] = mapped_column(JSON, default=list)


class MmViewRow(MastermindBase):
    """Claude's view on one menu Python posed in a brief (spec §10.5, §7): ``kind`` ``blocked``
    (a ``sizing_actions`` row of the brief's ET day; ``pick`` ``sent`` = keep the block,
    ``deterministic`` = would ease) or ``repair`` (a ``repair_proposals`` row; ``take`` /
    ``skip``). ``ref`` is the prompt's id (``BL3``), ``ref_id`` the trading-DB row's id."""

    __tablename__ = "mm_views"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET day of the viewed rows
    kind: Mapped[str] = mapped_column(String(8))  # blocked | repair
    ref: Mapped[str] = mapped_column(String(8))
    ref_id: Mapped[int] = mapped_column(Integer)
    pick: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list] = mapped_column(JSON, default=list)


class MmProbabilityRow(MastermindBase):
    """One exogenous question of the guardrail (spec §11.4): Python's level and resolution date,
    the market-implied probability N(d2) stored when asked, Claude's answer, and the outcome once
    Python resolves it. Never read by a lever."""

    __tablename__ = "mm_probabilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    key: Mapped[str] = mapped_column(String(8))  # PQ1..
    symbol: Mapped[str] = mapped_column(String(16))
    level: Mapped[float] = mapped_column(Float)
    resolve_on: Mapped[date] = mapped_column(Date, index=True)
    market_p: Mapped[float] = mapped_column(Float)
    claude_p: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1: closed at or above
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MmStanceRow(MastermindBase):
    """The C1 hedge stance of a brief (spec §10.6): ``stance`` ``hold`` / ``add`` / ``cash_in`` /
    ``none``, ``letter`` the HP menu letter an ``add`` names (else ``N``). Record only."""

    __tablename__ = "mm_stances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    brief_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    stance: Mapped[str] = mapped_column(String(8))
    menu_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    letter: Mapped[str] = mapped_column(String(1), default="N")
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    falsifier: Mapped[dict | None] = mapped_column(JSON, nullable=True)


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _resolve_url() -> str:
    """Absolute sqlite URL for mastermind.db. Patched in tests."""
    return get_config().mastermind_db_url_abs()


def get_mastermind_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        url = _resolve_url()
        if url.startswith("sqlite:///"):
            Path(url[len("sqlite:///") :]).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, future=True)

        @event.listens_for(_engine, "connect")
        def _set_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        _SessionLocal = sessionmaker(bind=_engine, future=True, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    """Forget the engine (tests point ``_resolve_url`` at a temp file between cases)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine, _SessionLocal = None, None


def init_mastermind_db() -> None:
    MastermindBase.metadata.create_all(get_mastermind_engine())


@contextmanager
def mastermind_session() -> Iterator[Session]:
    get_mastermind_engine()
    assert _SessionLocal is not None
    s = _SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
```

- [x] **Step 4: `MastermindCfg`** in `src/common/config.py`, exactly:

```python
class MastermindCfg(BaseModel):
    """The Mastermind's one-shot brief, pre-open check and amendments (Mastermind B2; spec §9, §12).

    ``enabled`` false (shipped) means the launcher schedules nothing and ``scripts.run_mastermind``
    exits at once; nothing else changes. Every call is a slim ``claude -p`` from ``workdir``
    (outside the repo); Ollama never plans (§9.4, D8)."""

    enabled: bool = False
    db_url: str = "sqlite:///data/mastermind.db"
    brief_time: str = "17:30"  # ET, trading days: the post-close brief (Opus)
    check_time: str = "08:45"  # ET, trading days: the deterministic pre-open check
    amend_deadline: str = "09:20"  # ET: a pre-open amendment not done by now is recorded late
    intraday_from: str = "09:30"  # ET: intraday amendments on a trigger, from ...
    intraday_until: str = "15:00"  # ... until (the entry cutoff)
    trigger_poll_minutes: int = Field(default=5, ge=1)
    model: str = "opus"  # the brief's and the amendments' model (a CLI alias or an id)
    effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "high"
    degrade_model: str = ""  # on a usage limit only, one retry on this model ("" = none)
    timeout_seconds: float = Field(default=420.0, gt=0)  # one CLI call (§9.4: 420 s)
    run_timeout_minutes: int = Field(default=20, ge=1)  # the launcher kills a run past this
    brief_retries: int = Field(default=1, ge=0, le=1)  # §9.4: brief 1 + 1 retry
    amendments_per_day: int = Field(default=3, ge=0, le=3)  # §9.4: all amendments, a day
    intraday_amendments_per_day: int = Field(default=2, ge=0, le=2)  # §9.1: <= 2 on a trigger
    pause_minutes: int = Field(default=20, ge=0, le=20)  # §9.1: only once the plan input applies
    holdout_pct: int = Field(default=25, ge=0, le=100)  # §11.2: scans whose reviewer sees no plan
    max_new_lots: int = Field(default=20, ge=0)  # the clamp on an item's max_new_lots
    facts_max_tokens: int = Field(default=16000, ge=0)  # the fact blocks in the brief
    prompt_max_tokens: int = Field(default=40000, ge=1000)  # a larger brief is not sent
    gap_atr: float = Field(default=1.5, gt=0)  # the 08:45 check: an overnight gap this many ATR
    name_move_atr: float = Field(default=2.0, gt=0)  # intraday trigger: a held name +/- this ATR
    index_shock_pct: float = Field(default=2.0, gt=0)  # intraday trigger: SPY or QQQ -this %
    probability_questions: int = Field(default=5, ge=0, le=10)  # §11.4: the guardrail's count
    workdir: str = "~/.cache/ibkr-mastermind"

    @field_validator(
        "brief_time", "check_time", "amend_deadline", "intraday_from", "intraday_until"
    )
    @classmethod
    def _times(cls, v: str) -> str:
        return _hhmm(v)

    @field_validator("workdir")
    @classmethod
    def _outside_repo(cls, v: str) -> str:
        p = Path(v).expanduser()
        if not p.is_absolute():
            raise ValueError("mastermind.workdir must be absolute or start with ~")
        if p.resolve() == ROOT or ROOT in p.resolve().parents:
            raise ValueError("mastermind.workdir must be outside the repo")
        return v
```

  and in `Config`:

```python
    def mastermind_db_url_abs(self) -> str:
        """Resolve the relative mastermind sqlite path against the project root."""
        url = self.mastermind.db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def mastermind_workdir(self) -> Path:
        """Where the brief's headless calls run: ``~`` expanded, outside the repo (validated)."""
        return Path(self.mastermind.workdir).expanduser()
```

- [x] **Step 5: The conftest fixture**, exactly:

```python
@pytest.fixture(autouse=True)
def _mastermind_db_in_tmp(monkeypatch, tmp_path_factory):
    """The trading path reads the plan through src/common/plan_view.py (Mastermind B2). No test
    may read or write the operator's data/mastermind.db: by default the views point at a file
    that does not exist (no plan) and the store at a per-session temp file; a test that needs a
    plan patches ``_path`` / ``_resolve_url`` itself."""
    base = tmp_path_factory.getbasetemp()
    monkeypatch.setattr("src.common.plan_view._path", lambda: base / "no_plan" / "mastermind.db")
    monkeypatch.setattr(
        "src.mastermind.store._resolve_url", lambda: f"sqlite:///{base / 'mm' / 'mastermind.db'}"
    )
```

  In this commit leave out the fixture's `src.common.plan_view._path` line (the module arrives in Task 5, and a string target that cannot be imported fails even with `raising=False`); Task 5 adds it back exactly as shown.
- [x] **Step 6: The example config.** Append to `config/examples/settings.yaml` a `mastermind:` block listing every `MastermindCfg` field with its default and a one-line comment (copy the field comments); first line `# Mastermind B2 (spec §9, §12): the post-close brief, the 08:45 check, amendments. Off until the claim audit passes 4 weeks (SETUP.md §23).`
- [x] **Step 7: Run** the Step 1 file and `tests/test_config_keys.py`. Expected: PASS.
- [x] **Step 8: Commit** `feat(mastermind): data/mastermind.db, its base and the mastermind config block`, with the Progress log row.

### Task 2: The B2 fence

**Files:** Create `tests/test_mastermind_b2_fence.py`. Modify `tests/test_eval_skills.py` (`_ENRICHMENT_ONLY` at `:118-137`: add `"src.mastermind"`, `"src.common.brief_view"`, `"src.claude.plan_context"`), `tests/test_regime_fence.py` (`ENRICHMENT` at `:26-33`: add `"src.mastermind"`; `DETERMINISTIC` at `:36-103`: add `SRC / "common" / "plan_view.py"`, `SRC / "storage" / "plan_caps.py"`, `SRC / "storage" / "mastermind_triggers.py"`, `SRC / "storage" / "hp_state.py"`, each with a comment naming its B2 task; the list already skips a file that does not exist yet).

**Interfaces:** Produces the fence constants later tasks extend: `FORBIDDEN_FOR_MASTERMIND`, `CLAUDE_ALLOWED`, `NOT_MASTERMIND`, `TRANSITIVE_ALLOWED`, `VIEWS`.

- [x] **Step 1: Write `tests/test_mastermind_b2_fence.py`** exactly as below (prototyped green against Tasks 1, 4-6). In this commit decorate with `@pytest.mark.skip(reason="Task 5")` `test_the_views_are_read_only_plain_sql_and_import_only_config`, `test_plan_view_returns_only_clamped_ints_enums_and_letters` and `test_an_ollama_plan_never_yields_a_cap_or_an_hp_letter`, and with `@pytest.mark.skip(reason="Task 6")` `test_the_send_time_regate_rereads_plan_view` and `test_claude_cuts_plan_input_ignores_a_non_cli_backend`; Tasks 5 and 6 remove the decorators.

```python
"""Mastermind B2's fence (spec §12, hard lines 7-11; plan Global Constraints), in the style of
``tests/test_value_fence.py``: imports parsed with ``ast`` (``tests/test_spreads_fence.py``'s
parser, so ``from src import x``, relative imports and ``importlib`` count), writer checks for
the DB-mediated path an import check cannot see, and a ``sys.modules`` probe. The file grows
with the plan; each task appends its own."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import typing
from pathlib import Path

from tests.test_spreads_fence import _reaches, imported_modules

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
MASTERMIND = sorted((SRC / "mastermind").rglob("*.py"))

# What src/mastermind/ may never import (§12): the trading path, the other books, the hedge
# package, the notifier and the broker. From the reasoning layer only the CLI and the fact context.
FORBIDDEN_FOR_MASTERMIND = (
    "src.engine",
    "src.execution",
    "src.strategies",
    "src.orchestrator",
    "src.monitor",
    "src.notify",
    "src.spreads",
    "src.spreads_ai",
    "src.value",
    "src.value_ai",
    "src.hedge",
    "src.ledger",
    "src.api",
    "src.ibkr",
    "ib_async",
)
CLAUDE_ALLOWED = ("src.claude.cli", "src.claude.fact_context")
# Everything that runs in or beside the trading process, and the other books: none of it may
# import the Mastermind (it reads the plan only through src/common/plan_view.py).
NOT_MASTERMIND = (
    "engine",
    "execution",
    "strategies",
    "orchestrator",
    "monitor",
    "notify",
    "regime",
    "storage",
    "ibkr",
    "hedge",
    "spreads",
    "spreads_ai",
    "value",
    "value_ai",
    "ledger",
    "reporting",
    "common",
    "analytics",
    "research",
    "news",
    "claude",
)
# Loaded transitively by the fact layer the brief reads (book_facts -> storage.stabilisation ->
# the P7 gate's pure rule): no order path, no gate on an order, no broker. Nothing else of the
# engine may load with the Mastermind.
TRANSITIVE_ALLOWED = {"src.engine", "src.engine.stabilisation"}
VIEWS = ("plan_view.py",)


def test_the_mastermind_package_exists() -> None:
    assert (SRC / "mastermind" / "__init__.py").is_file()
    assert (SRC / "mastermind" / "store.py").is_file()


def test_mastermind_imports_no_trading_path_no_other_book_and_no_hedge() -> None:
    offenders = [
        f"{p.relative_to(ROOT)} -> {m}"
        for p in MASTERMIND
        for m in FORBIDDEN_FOR_MASTERMIND
        if _reaches(imported_modules(p), m)
    ]
    assert offenders == []


def test_mastermind_reaches_the_reasoning_layer_only_through_the_cli_and_the_fact_context() -> None:
    offenders = [
        f"{p.relative_to(ROOT)} -> {m}"
        for p in MASTERMIND
        for m in imported_modules(p)
        if _reaches({m}, "src.claude") and not any(_reaches({m}, ok) for ok in CLAUDE_ALLOWED)
    ]
    assert offenders == []


def test_mastermind_never_calls_ollama() -> None:
    """Hard line 7, D8: Ollama never writes a plan or a letter. No module names the local model."""
    for p in MASTERMIND:
        text = p.read_text(encoding="utf-8").lower()
        assert "run_ollama" not in text and "ollama_runner" not in text, p


def test_nothing_outside_the_mastermind_imports_it() -> None:
    offenders = [
        f"{p.relative_to(ROOT)}"
        for pkg in NOT_MASTERMIND
        for p in sorted((SRC / pkg).rglob("*.py"))
        if _reaches(imported_modules(p), "src.mastermind")
    ]
    assert offenders == []


def test_the_hedge_package_and_the_mastermind_never_import_each_other() -> None:
    for p in sorted((SRC / "hedge").rglob("*.py")):
        assert not _reaches(imported_modules(p), "src.mastermind"), p
    for p in MASTERMIND:
        assert not _reaches(imported_modules(p), "src.hedge"), p


_ROW = re.compile(r"(?<!class )\bMm[A-Za-z]+Row\(")


def test_only_src_mastermind_constructs_mastermind_rows() -> None:
    """``data/mastermind.db`` has one writer package (a ``class`` statement is a definition)."""
    writers = {
        p.relative_to(ROOT).as_posix()
        for p in [*SRC.rglob("*.py"), *(ROOT / "scripts").rglob("*.py")]
        if (SRC / "mastermind") not in p.parents and _ROW.search(p.read_text(encoding="utf-8"))
    }
    assert writers == set(), writers


def test_the_views_are_read_only_plain_sql_and_import_only_config() -> None:
    for name in VIEWS:
        path = SRC / "common" / name
        text = path.read_text(encoding="utf-8")
        assert "mode=ro" in text, name
        mods = imported_modules(path)
        src_imports = {m for m in mods if m.startswith("src")}
        assert src_imports <= {"src.common.config", "src.common.config.get_config"}, src_imports
        assert not _reaches(mods, "sqlalchemy"), name
        for writer in ("INSERT", "UPDATE ", "DELETE", "session_scope", "commit("):
            assert writer not in text, (name, writer)


def test_plan_view_returns_only_clamped_ints_enums_and_letters() -> None:
    """§12: the trading path reads validated ints and enums for today's date, nothing else (no
    prose, no float, no reason). The return types are pinned; the values are pinned by
    tests/test_plan_view.py."""
    from src.common import plan_view

    hints = typing.get_type_hints(plan_view.PlanCap)
    assert hints == {"stance": str, "cap": int | None, "brief_id": int}
    assert typing.get_type_hints(plan_view.csp_caps)["return"] == dict[str, plan_view.PlanCap]
    assert typing.get_type_hints(plan_view.csp_cap)["return"] == plan_view.PlanCap | None
    assert typing.get_type_hints(plan_view.hp_letter)["return"] is str
    assert typing.get_type_hints(plan_view.amended_since)["return"] is bool
    public = {n for n in vars(plan_view) if not n.startswith("_") and callable(vars(plan_view)[n])}
    assert {
        n for n in public if getattr(vars(plan_view)[n], "__module__", "") == plan_view.__name__
    } == {"PlanCap", "csp_caps", "csp_cap", "amended_since", "hp_letter"}


def test_the_send_time_regate_rereads_plan_view() -> None:
    """The send-time pass in ``process_queued_orders`` calls ``_trim_to_plan``, which reads
    ``plan_view.csp_cap`` again (a plan built at 17:30 applies at 15:00 the next day)."""
    text = (SRC / "execution" / "approval.py").read_text(encoding="utf-8")
    trim = text[text.index("def _trim_to_plan(") : text.index("def _persist_gate_tags(")]
    assert "plan_view.csp_cap(" in trim
    body = text[text.index("async def process_queued_orders(") :]
    assert "_trim_to_plan(" in body


def test_claude_cuts_plan_input_ignores_a_non_cli_backend() -> None:
    from src.engine.regime_limits import claude_cut

    for backend in ("ollama", None, "", "CLI", "cli_then_ollama"):
        assert claude_cut(5, None, None, plan_cap=0, plan_backend=backend) == 5
    assert claude_cut(5, None, None, plan_cap=0, plan_backend="cli") == 0


def test_an_ollama_plan_never_yields_a_cap_or_an_hp_letter() -> None:
    """The view reads only ``backend = 'cli'`` rows; an Ollama row is no plan (hard line 7)."""
    text = (SRC / "common" / "plan_view.py").read_text(encoding="utf-8")
    assert text.count("b.backend = 'cli'") >= 2 and text.count("b.failed = 0") >= 2


def test_the_engine_and_execution_never_read_the_rungs_for_the_plan() -> None:
    """The plan input's rung travels as the frozen ``plan_input`` field: the executor side never
    names the rung store (B1's fence) nor the Mastermind's other view."""
    for pkg in ("engine", "execution", "strategies"):
        for p in sorted((SRC / pkg).rglob("*.py")):
            text = p.read_text(encoding="utf-8")
            assert "claude_rungs" not in text and "brief_view" not in text, p


def test_importing_the_mastermind_loads_no_wheel_layer_and_no_ib_async() -> None:
    code = (
        "import importlib, json, pkgutil, sys\n"
        "import src.mastermind as m\n"
        "for x in pkgutil.walk_packages(m.__path__, 'src.mastermind.'):\n"
        "    importlib.import_module(x.name)\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    env = {**os.environ, "IBKR_CONFIG_USE_EXAMPLES": "1"}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True
    )
    loaded = set(json.loads(out.stdout.strip().splitlines()[-1])) - TRANSITIVE_ALLOWED
    bad = [m for m in FORBIDDEN_FOR_MASTERMIND if _reaches(loaded, m)]
    assert bad == []
```

- [x] **Step 2: Run** it and the three edited fence files. Expected: PASS (the import probe sees only `src.mastermind` and `src.mastermind.store`).
- [x] **Step 3: Commit** `test(mastermind): the B2 fence`, with the Progress log row.

### Task 3: The hedge capture funnel (the QQQ diagnosis)

**Files:** Modify `src/hedge/capture.py` (`_menu` `:250-285`, `capture_instrument` `:227-235`, `CaptureOutcome` `:288-292`, `capture_once` `:295-309`), `scripts/hedge_capture_report.py` (`main` `:262-278`: a `--funnel` flag). Create `tests/test_hedge_capture_funnel.py`.

**Interfaces:**
- Produces: `capture.Funnel` (frozen dataclass: `expiries_in_window: int`, `wanted: int`, `qualified: int`, `with_ask: int`, `two_sided: int`, `with_delta: int`, `delta_in_band: int`, `items: int`, `priced: int`, `stage: str`), `capture.funnel_of(wanted: int, qualified: int, quotes: list[HedgeQuote], items: list[HedgeMenuItem], cfg: HedgeCfg, expiries: int) -> Funnel` (pure), `CaptureOutcome.funnels: dict[str, Funnel]`, `FUNNEL_KEY = "hedge_capture_funnel"`.
- `stage` names the first count that is zero, in the order above (`"ok"` when `priced > 0`): `no_expiry`, `nothing_wanted`, `none_qualified`, `no_ask`, `none_two_sided`, `no_delta`, `delta_out_of_band`, `no_item`, `none_priced`.

- [x] **Step 1: Write `tests/test_hedge_capture_funnel.py`:** `test_funnel_names_the_first_empty_stage` (quotes with asks and no `modelGreeks` give `stage == "no_delta"`; deltas of 0.08 give `"delta_out_of_band"`; one 0.20-delta two-sided put gives `"ok"`); `test_capture_once_stores_and_logs_the_funnel` (the existing `tests/test_hedge_capture.py` fakes for `_menu`, one instrument empty, `get_setting(FUNNEL_KEY)` holds both instruments' funnels with `captured_at`, and the outcome's error string for the empty one ends `(stage: no_delta)`); `test_the_report_prints_the_funnel` (`main(["--funnel"])` prints one line per instrument with every count and the stage, writes no report file).
- [x] **Step 2: Run** it. Expected: FAIL (`funnel_of` missing).
- [x] **Step 3: Implement.** `_menu` returns `(spot, items, funnel)`; `quote_menu` keeps its `(spot, items)` return (it drops the funnel); `capture_instrument` returns `(records, funnel)`; `capture_once` stores `{name: {**asdict(funnel), "captured_at": iso}}` under `FUNNEL_KEY` with `set_setting` (merge with the stored JSON so an instrument that raised keeps its last funnel), appends `f" (stage: {funnel.stage})"` to the empty-menu error, and logs one INFO line per instrument with the funnel. The menu rules are unchanged (R-A4).
- [x] **Step 4: Run** the new file and `tests/test_hedge_capture.py`, `tests/test_hedge_bridge.py`. Expected: PASS.
- [x] **Step 5: Commit** `feat(hedge): a stage funnel on every capture, to diagnose the empty QQQ menu`, with the Progress log row.

## Section B: The plan, its views and the plan input (Tasks 4-7) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section A's exit gate passed and the operator answered the stop.
2. `python -c "import src.mastermind.store"` exits 0; `grep -n "^def _plan_claude_cut" src/notify/sender.py` prints `:465`; `grep -n "            pending = retrimmed" src/execution/approval.py` prints `:683`; `grep -n "    tap_only: bool = False" src/common/schemas.py` prints `:858`.

**Reads:** CLAUDE.md (the core invariant's `claude_cut` exception); spec §3 (lines 2, 7), §9.3, §10.1, §12; this plan's R-B1 to R-B8, F1-F5; `src/engine/regime_limits.py:918-966`; `src/notify/sender.py:395-723`; `src/execution/approval.py:247-320, 600-720`; `src/storage/claude_rungs.py`; `src/common/grounding.py`; `src/common/fact_types.py:40-60`; `tests/test_claude_cut.py:1-120, 246-345`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_mastermind_plan.py tests/test_plan_view.py tests/test_brief_view.py tests/test_plan_input.py tests/test_claude_cut.py tests/test_claude_rungs.py tests/test_claude_rungs_b2.py tests/test_claude_rungs_wiring.py tests/test_regime_send_time.py tests/test_autonomy.py tests/test_write_path_invariants.py` green.

### Task 4: The plan validator

**Files:** Create `src/mastermind/plan.py`, `tests/test_mastermind_plan.py`.

**Interfaces:**
- Consumes: `src.common.fact_types.Fact`; `src.common.grounding.ground_text`.
- Produces: `STANCES`, `HORIZON_DAYS = 45`, `MAX_FALSIFIERS = 3`, `Falsifier(fact, direction, level)`, `PlanItem(symbol, stance, max_new_lots, until_day, until_event, reasons, falsifier, note)`, `Validated(items, dropped, invalid_ids, no_falsifier)`, `parse_falsifier(raw, shown) -> Falsifier | None`, `validate_items(raw, *, shown, names, today) -> Validated`, `validate_falsifiers(raw, shown) -> tuple[tuple[Falsifier, ...], int]`, `validate_letter(raw, letters) -> str`, `validate_views(raw, *, menus, shown) -> dict[str, tuple[str, tuple[str, ...]]]`, `validate_probabilities(raw, keys) -> dict[str, float]`.

- [x] **Step 1: Write `tests/test_mastermind_plan.py`** exactly:

```python
"""Mastermind B2 Task 4: per-item validation of the plan (spec §9.3, §8.6)."""

from __future__ import annotations

from datetime import date

from src.common.fact_types import Fact
from src.mastermind.plan import (
    Falsifier,
    validate_falsifiers,
    validate_items,
    validate_letter,
    validate_probabilities,
    validate_views,
)

TODAY = date(2026, 12, 1)
SHOWN = {
    "BK3": Fact("account.s10", "S10 gross 9.8% of NLV", (9.8,)),
    "NM4": Fact("name.NVDA.support.1", "NVDA support $178.20", (178.2, 3.1, 1.2), level=True),
    "NM5": Fact("name.NVDA.sma", "NVDA close $184 vs SMA50 $190.10", (184.0, 190.1)),
    "EV2": Fact("earnings.NVDA", "NVDA reports 2026-12-03 amc", (2.0,)),
}
NAMES = {"NVDA", "AMD"}


def _item(**kw) -> dict:
    base = {
        "symbol": "NVDA",
        "stance": "no_adds",
        "max_new_lots": 0,
        "until": "EV2",
        "reasons": ["EV2", "NM5"],
        "falsifier": {"fact": "NM4", "direction": "below"},
        "note": "Earnings inside the window; close sits under the SMA50 of $190.10.",
    }
    base.update(kw)
    return base


def _v(entries: list) -> object:
    return validate_items(entries, shown=SHOWN, names=NAMES, today=TODAY)


def test_a_good_item_is_kept_with_its_python_level() -> None:
    out = _v([_item()])
    (item,) = out.items
    assert (item.symbol, item.stance, item.max_new_lots, item.until_event) == (
        "NVDA",
        "no_adds",
        0,
        "EV2",
    )
    assert item.falsifier == Falsifier("NM4", "below", 178.2)  # the fact's value, not Claude's
    assert out.dropped == {} and out.invalid_ids == 0


def test_each_bad_item_is_dropped_by_cause_and_the_rest_stands() -> None:
    out = _v(
        [
            _item(symbol="TSLA"),  # not asked about
            _item(stance="raise"),
            _item(max_new_lots=-1),
            _item(max_new_lots=True),
            _item(max_new_lots=1.5),
            _item(reasons=[]),
            _item(reasons=["BK99"]),  # only an unshown id
            _item(until="2027-03-01"),  # past the 45-day horizon
            _item(until="next week"),
            _item(note="Support at $150.00 will hold."),  # a number no fact shows
            "not an item",
            _item(symbol="amd", stance="hold", max_new_lots=2, reasons=["BK3"], falsifier=None),
        ]
    )
    assert [i.symbol for i in out.items] == ["AMD"]
    assert out.dropped == {
        "unknown_symbol": 1,
        "bad_stance": 1,
        "bad_lots": 3,
        "no_reason": 2,
        "bad_until": 2,
        "ungrounded": 1,
        "malformed": 1,
    }
    assert out.invalid_ids == 1 and out.no_falsifier == 1


def test_an_unshown_id_is_removed_and_the_item_kept() -> None:
    (item,) = _v([_item(reasons=["EV2", "BK99"])]).items
    assert item.reasons == ("EV2",)


def test_a_second_item_for_a_name_is_a_duplicate() -> None:
    out = _v([_item(), _item(stance="hold")])
    assert len(out.items) == 1 and out.dropped == {"duplicate": 1}


def test_a_falsifier_must_be_a_shown_python_level() -> None:
    for bad in (
        {"fact": "NM5", "direction": "below"},  # not a level
        {"fact": "NM9", "direction": "below"},  # not shown
        {"fact": "NM4", "direction": "sideways"},
        {"level": 150.0, "direction": "below"},  # a typed number is never a falsifier
    ):
        (item,) = _v([_item(falsifier=bad)]).items
        assert item.falsifier is None


def test_max_new_lots_is_not_clamped_at_validation() -> None:
    (item,) = _v([_item(stance="hold", max_new_lots=500)]).items
    assert item.max_new_lots == 500  # plan_view clamps; claude_cut takes min(plan, det)


def test_a_date_until_inside_the_horizon_is_kept() -> None:
    (item,) = _v([_item(until="2026-12-10")]).items
    assert item.until_day == date(2026, 12, 10)


def test_thesis_falsifiers_keep_at_most_three() -> None:
    f = {"fact": "NM4", "direction": "below"}
    kept, bad = validate_falsifiers([f, f, f, f, {"fact": "BK3", "direction": "above"}], SHOWN)
    assert len(kept) == 3 and bad == 2


def test_a_letter_must_be_on_pythons_menu() -> None:
    assert validate_letter("B", {"A", "B"}) == "B"
    for bad in ("C", "b", None, 2, ""):
        assert validate_letter(bad, {"A", "B"}) == "N"


def test_views_need_a_posed_ref_a_menu_pick_and_a_shown_reason() -> None:
    menus = {"BL1": ("sent", "deterministic"), "RP1": ("take", "skip")}
    out = validate_views(
        [
            {"ref": "BL1", "pick": "deterministic", "reasons": ["BK3"]},
            {"ref": "RP1", "pick": "sell_now", "reasons": ["BK3"]},
            {"ref": "RP2", "pick": "take", "reasons": ["BK3"]},
            {"ref": "RP1", "pick": "take", "reasons": ["BK99"]},
        ],
        menus=menus,
        shown=SHOWN,
    )
    assert out == {"BL1": ("deterministic", ("BK3",))}


def test_probabilities_are_numbers_in_zero_one_for_posed_questions() -> None:
    out = validate_probabilities(
        [
            {"key": "q1", "p": 0.62},
            {"key": "q2", "p": 1.2},
            {"key": "q3", "p": True},
            {"key": "q9", "p": 0.5},
            {"key": "q4", "p": "0.4"},
            {"key": "q5", "p": 0},
        ],
        {"q1", "q2", "q3", "q4", "q5"},
    )
    assert out == {"q1": 0.62, "q5": 0.0}
```

- [x] **Step 2: Run** it. Expected: FAIL (`ModuleNotFoundError`).
- [x] **Step 3: Create `src/mastermind/plan.py`** exactly:

```python
"""The plan's validator (Mastermind B2 Task 4; spec §9.3, §8.6).

Validation is **per item**: an item with no shown reason, an ungrounded number, a bad enum or a
name the brief was not asked about is dropped and counted by cause, and the rest of the plan
stands. ``max_new_lots`` is checked only for being a plain integer >= 0: the apply-time clamp is
``min(plan, deterministic)`` in ``regime_limits.claude_cut``, because the deterministic size does
not exist until scan time. Pure: plain data in, plain data out; no I/O.

Every number a stored item carries is a Python number or a plain count: a falsifier is a shown
Python level (a fact with ``level=True``, its value copied from the fact, never typed by Claude)
and a direction; a menu answer is a letter Python offered; a probability is the one number Claude
types, and it reaches only the guardrail's record (§11.4), never a lever.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from src.common.fact_types import Fact
from src.common.grounding import ground_text

STANCES = ("add", "hold", "no_adds", "reduce")
HORIZON_DAYS = 45  # an item's ``until`` date may be at most this far out (the event horizon)
MAX_FALSIFIERS = 3  # the thesis carries 2-3 (§9.3); more are dropped


@dataclass(frozen=True, slots=True)
class Falsifier:
    fact: str  # the shown fact id of a Python level
    direction: Literal["above", "below"]  # a close above / below the level falsifies
    level: float  # the fact's own value, copied by Python


@dataclass(frozen=True, slots=True)
class PlanItem:
    symbol: str
    stance: str
    max_new_lots: int
    until_day: date | None
    until_event: str | None
    reasons: tuple[str, ...]
    falsifier: Falsifier | None
    note: str


@dataclass(frozen=True, slots=True)
class Validated:
    items: tuple[PlanItem, ...]
    dropped: dict[str, int]  # cause -> count of items dropped
    invalid_ids: int  # cited ids the brief did not show (removed; the item kept if one remains)
    no_falsifier: int  # items kept without a checkable falsifier


def _plain_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def parse_falsifier(raw: object, shown: Mapping[str, Fact]) -> Falsifier | None:
    """``{"fact": "NM4", "direction": "below"}`` naming a shown ``level=True`` fact, else None."""
    if not isinstance(raw, Mapping):
        return None
    fid, direction = raw.get("fact"), raw.get("direction")
    fact = shown.get(fid) if isinstance(fid, str) else None
    if fact is None or not fact.level or not fact.values or direction not in ("above", "below"):
        return None
    return Falsifier(str(fid), direction, float(fact.values[0]))


def _reasons(raw: object, shown: Mapping[str, Fact]) -> tuple[tuple[str, ...], int]:
    if not isinstance(raw, list):
        return (), 0
    ids = [x for x in raw if isinstance(x, str)]
    valid = tuple(dict.fromkeys(i for i in ids if i in shown))
    return valid, len(set(ids) - set(valid))


def _until(
    raw: object, shown: Mapping[str, Fact], today: date
) -> tuple[bool, date | None, str | None]:
    """``(ok, until_day, until_event)``. Missing is fine (the plan ends with its day anyway)."""
    if raw is None or raw == "":
        return True, None, None
    if isinstance(raw, str) and raw.startswith("EV") and raw in shown:
        return True, None, raw
    if isinstance(raw, str):
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            return False, None, None
        if today <= d <= today + timedelta(days=HORIZON_DAYS):
            return True, d, None
    return False, None, None


def validate_items(
    raw: object,
    *,
    shown: Mapping[str, Fact],
    names: Collection[str],
    today: date,
) -> Validated:
    """The brief's ``names`` list, item by item (§9.3)."""
    dropped: Counter[str] = Counter()
    invalid = no_falsifier = 0
    items: list[PlanItem] = []
    allowed = {n.upper() for n in names}
    seen: set[str] = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            dropped["malformed"] += 1
            continue
        sym = str(entry.get("symbol") or "").upper()
        if not sym or sym not in allowed:
            dropped["unknown_symbol"] += 1
            continue
        if sym in seen:
            dropped["duplicate"] += 1
            continue
        stance = entry.get("stance")
        if stance not in STANCES:
            dropped["bad_stance"] += 1
            continue
        lots = entry.get("max_new_lots", 0)
        if not _plain_int(lots) or lots < 0:
            dropped["bad_lots"] += 1
            continue
        reasons, bad = _reasons(entry.get("reasons"), shown)
        invalid += bad
        if not reasons:
            dropped["no_reason"] += 1
            continue
        ok, until_day, until_event = _until(entry.get("until"), shown, today)
        if not ok:
            dropped["bad_until"] += 1
            continue
        note = str(entry.get("note") or "")
        if ground_text(note, (), shown).dropped:
            dropped["ungrounded"] += 1
            continue
        falsifier = parse_falsifier(entry.get("falsifier"), shown)
        no_falsifier += falsifier is None
        seen.add(sym)
        items.append(
            PlanItem(sym, str(stance), int(lots), until_day, until_event, reasons, falsifier, note)
        )
    return Validated(tuple(items), dict(dropped), invalid, no_falsifier)


def validate_falsifiers(
    raw: object, shown: Mapping[str, Fact]
) -> tuple[tuple[Falsifier, ...], int]:
    """The thesis falsifiers: up to ``MAX_FALSIFIERS`` checkable ones; the count dropped."""
    out: list[Falsifier] = []
    bad = 0
    for entry in raw if isinstance(raw, list) else []:
        f = parse_falsifier(entry, shown)
        if f is None or len(out) >= MAX_FALSIFIERS:
            bad += 1
        else:
            out.append(f)
    return tuple(out), bad


def validate_letter(raw: object, letters: Collection[str]) -> str:
    """A menu answer: one of *letters* (Python's), else ``"N"`` (no buy / no pick: the default)."""
    return raw if isinstance(raw, str) and raw in set(letters) else "N"


def validate_views(
    raw: object, *, menus: Mapping[str, Collection[str]], shown: Mapping[str, Fact]
) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Claude's view on each menu Python posed (a blocked lot, a repair proposal): ``{ref: (pick,
    reasons)}`` for every entry whose ``ref`` Python offered, whose ``pick`` is on that ref's menu
    and which cites at least one shown fact. Anything else is left out (the episode reads it as no
    pick)."""
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        ref, pick = entry.get("ref"), entry.get("pick")
        if not isinstance(ref, str) or ref not in menus or ref in out:
            continue
        if not isinstance(pick, str) or pick not in set(menus[ref]):
            continue
        reasons, _ = _reasons(entry.get("reasons"), shown)
        if reasons:
            out[ref] = (pick, reasons)
    return out


def validate_probabilities(raw: object, keys: Collection[str]) -> dict[str, float]:
    """``{question key: p}`` for each posed question answered with a number in [0, 1]."""
    out: dict[str, float] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, Mapping):
            continue
        key, p = entry.get("key"), entry.get("p")
        if not isinstance(key, str) or key not in set(keys) or key in out:
            continue
        if isinstance(p, bool) or not isinstance(p, int | float) or not 0.0 <= float(p) <= 1.0:
            continue
        out[key] = float(p)
    return out
```

- [x] **Step 4: Run** it. Expected: 11 passed.
- [x] **Step 5: Commit** `feat(mastermind): the plan's per-item validator`, with the Progress log row.

### Task 5: The two views

**Files:** Create `src/common/plan_view.py`, `src/common/brief_view.py`, `tests/test_plan_view.py`, `tests/test_brief_view.py`. Modify `tests/conftest.py` (add Task 1's `plan_view._path` line back; add `monkeypatch.setattr("src.common.brief_view._path", lambda: base / "no_plan" / "mastermind.db")`), `tests/test_mastermind_b2_fence.py` (remove the Task 5 `skipif` marks; `VIEWS = ("plan_view.py", "brief_view.py")`; add `test_the_trading_path_never_names_brief_view` (no file under `src/engine`, `src/execution`, `src/strategies`, `src/hedge` contains `brief_view`)).

**Interfaces:**
- Produces (`plan_view`, code below): `PlanCap(stance: str, cap: int | None, brief_id: int)`, `csp_caps(symbols, now=None) -> dict[str, PlanCap]`, `csp_cap(symbol, now=None) -> PlanCap | None`, `amended_since(symbol, since) -> bool`, `hp_letter(menu_id, letters, now=None) -> str`, `STANCES`, `NO_BUY = "N"`, `HP_LETTERS`.
- Produces (`brief_view`, all returning frozen dataclasses or plain values, `None` / empty when the file is missing or unreadable, never raising): `BriefStamp(brief_id, kind, day, created_at, model, effort, prompt_version, prompt_hash, context_version, backend, failed, error)`; `latest_window() -> dict | None` (the newest `cli`, not-failed brief's `{"model", "effort", "prompt_hash", "context_version"}`); `day_state(day) -> tuple[str, str | None]` (`("plan", None)` when a CLI brief for *day* stored items, else `("missing", cause)` with the brief run's cause or `no_plan`); `plan_items(day, names) -> list[PlanItemView]` (`PlanItemView(symbol, stance, max_new_lots, until_day, until_event, reasons, falsifier, note, brief_id, created_at)`, newest per symbol); `views(day, kind) -> dict[str, tuple[str, tuple[str, ...], int]]` (`{ref: (pick, reasons, brief_id)}` of the brief whose plan day follows *day*; `kind` `blocked` | `repair`); `brief_for_views(day) -> BriefStamp | None` (that brief); `thesis(day) -> tuple[str, str | None, bool | None] | None` (thesis, regime read, would ease); `questions(due_on_or_before) -> list[QuestionView]`; `hp_letters(day) -> list[HpLetterView]`, `stances(day) -> list[StanceView]` (Part 2 reads them; Task 5 builds them over the empty tables); `runs(since) -> list[RunView]` (kind, day, status, cause).

- [x] **Step 1: Write `tests/test_plan_view.py`** exactly (prototyped):

```python
"""Mastermind B2 Task 5: the trading path's only view of the plan (spec §12)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.common import plan_view
from src.mastermind import store

# 2026-12-01 is a Tuesday; 15:00Z is 10:00 ET.
NOW = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture
def mmdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "mastermind.db"
    monkeypatch.setattr(store, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(plan_view, "_path", lambda: path)
    store.reset_engine()
    store.init_mastermind_db()
    yield path
    store.reset_engine()


def _brief(
    *,
    day: date = TODAY,
    kind: str = "brief",
    backend: str = "cli",
    failed: bool = False,
    at: datetime = datetime(2026, 11, 30, 22, 30),
    names: list[str] | None = None,
) -> int:
    with store.mastermind_session() as s:
        row = store.MmBriefRow(
            run_id=1,
            kind=kind,
            day=day,
            backend=backend,
            failed=failed,
            created_at=at,
            names=names or [],
        )
        s.add(row)
        s.flush()
        return int(row.id)


def _item(brief_id: int, symbol: str, stance: str, lots: int, *, day: date = TODAY) -> None:
    with store.mastermind_session() as s:
        s.add(
            store.MmPlanItemRow(
                brief_id=brief_id, day=day, symbol=symbol, stance=stance, max_new_lots=lots
            )
        )


def test_no_file_reads_as_no_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan_view, "_path", lambda: tmp_path / "absent.db")
    assert plan_view.csp_caps(["NVDA"], NOW) == {}
    assert plan_view.hp_letter(1, {"A"}, NOW) == "N"
    assert plan_view.amended_since("NVDA", NOW) is False


def test_stances_map_to_caps(mmdb: Path) -> None:
    b = _brief()
    _item(b, "NVDA", "no_adds", 3)
    _item(b, "AMD", "reduce", 2)
    _item(b, "MSFT", "hold", 2)
    _item(b, "AAPL", "add", 4)
    caps = plan_view.csp_caps(["nvda", "AMD", "MSFT", "AAPL", "TSLA"], NOW)
    assert caps["NVDA"] == plan_view.PlanCap("no_adds", 0, b)
    assert caps["AMD"].cap == 0
    assert caps["MSFT"].cap == 2
    assert caps["AAPL"].cap is None  # add: recorded, no effect
    assert "TSLA" not in caps


def test_hold_is_clamped_to_the_config_limit(mmdb: Path) -> None:
    b = _brief()
    _item(b, "MSFT", "hold", 10_000)
    assert plan_view.csp_cap("MSFT", NOW).cap == 20  # mastermind.max_new_lots


@pytest.mark.parametrize(
    "kwargs",
    [{"backend": "ollama"}, {"failed": True}, {"day": date(2026, 11, 30)}],
)
def test_only_todays_cli_plans_are_read(mmdb: Path, kwargs: dict) -> None:
    b = _brief(**kwargs)
    _item(b, "NVDA", "no_adds", 0, day=kwargs.get("day", TODAY))
    assert plan_view.csp_cap("NVDA", NOW) is None


def test_an_amendment_supersedes_the_brief(mmdb: Path) -> None:
    b = _brief()
    _item(b, "NVDA", "no_adds", 0)
    a = _brief(kind="amend", at=datetime(2026, 12, 1, 14, 50), names=["NVDA"])
    _item(a, "NVDA", "hold", 1)
    assert plan_view.csp_cap("NVDA", NOW) == plan_view.PlanCap("hold", 1, a)


@pytest.mark.parametrize("stance,lots", [("raise", 2), ("hold", -1)])
def test_a_bad_stored_item_is_ignored(mmdb: Path, stance: str, lots: int) -> None:
    b = _brief()
    _item(b, "NVDA", stance, lots)
    assert plan_view.csp_cap("NVDA", NOW) is None


def test_an_unreadable_file_reads_as_no_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database")
    monkeypatch.setattr(plan_view, "_path", lambda: bad)
    assert plan_view.csp_caps(["NVDA"], NOW) == {}
    assert plan_view.hp_letter(1, {"A"}, NOW) == "N"


def test_amended_since_reads_todays_cli_amendments_after_the_instant(mmdb: Path) -> None:
    _brief(kind="amend", at=datetime(2026, 12, 1, 14, 40), names=["NVDA"])
    assert plan_view.amended_since("nvda", datetime(2026, 12, 1, 14, 30, tzinfo=UTC))
    assert not plan_view.amended_since("NVDA", datetime(2026, 12, 1, 14, 45, tzinfo=UTC))
    assert not plan_view.amended_since("AMD", datetime(2026, 12, 1, 14, 30, tzinfo=UTC))


def _letter(brief_id: int, menu_id: int, letter: str, *, day: date = TODAY) -> None:
    with store.mastermind_session() as s:
        s.add(store.MmHpLetterRow(brief_id=brief_id, day=day, menu_id=menu_id, letter=letter))


def test_hp_letter_is_one_of_todays_menu_letters_or_no_buy(mmdb: Path) -> None:
    b = _brief()
    _letter(b, 7, "C")
    assert plan_view.hp_letter(7, {"A", "B", "C"}, NOW) == "C"
    assert plan_view.hp_letter(7, {"A", "B"}, NOW) == "N"  # not on the menu the hedge side holds
    assert plan_view.hp_letter(8, {"A", "B", "C"}, NOW) == "N"  # another menu


def test_hp_letter_from_ollama_or_another_day_is_no_buy(mmdb: Path) -> None:
    b = _brief(backend="ollama")
    _letter(b, 7, "C")
    assert plan_view.hp_letter(7, {"C"}, NOW) == "N"
    c = _brief(day=date(2026, 11, 30))
    _letter(c, 7, "C", day=date(2026, 11, 30))
    assert plan_view.hp_letter(7, {"C"}, NOW) == "N"


def test_hp_letter_never_returns_a_letter_outside_a_to_h(mmdb: Path) -> None:
    b = _brief()
    _letter(b, 7, "Z")
    assert plan_view.hp_letter(7, {"Z"}, NOW) == "N"
```

- [x] **Step 2: Write `tests/test_brief_view.py`:** `test_latest_window_is_the_newest_cli_brief` (an Ollama row and a failed row newer than a CLI row are skipped); `test_day_state_names_the_cause` (`("plan", None)`; a failed run's `("missing", "timeout")`; a day with no run `("missing", "no_plan")`); `test_views_belong_to_the_brief_after_the_day` (a brief written on 2026-12-01 at 22:30Z with `day=2026-12-02` holds the views of 2026-12-01's blocked lots: `views(date(2026,12,1), "blocked")` returns them; `views(date(2026,12,2), ...)` does not); `test_plan_items_carry_their_text_for_the_reviewer`; `test_a_missing_or_corrupt_file_reads_empty` (every function).
- [x] **Step 3: Run** both. Expected: FAIL (modules missing).
- [x] **Step 4: Create `src/common/plan_view.py`** exactly:

```python
"""The trading path's only view of the Mastermind's plan (Mastermind B2 Task 5; spec §12).

``data/mastermind.db`` opened ``mode=ro`` with plain SQL; imports only ``src.common.config`` (the
``value_view`` / ``hedge_view`` pattern), so the sender, the executor and the hedge package may
read it and nothing else of the Mastermind. Every function returns validated, clamped integers,
enums and letters **for today's ET date** only: a plan never carries over (§9.1). Only a plan
row written by the Claude CLI (``backend == "cli"``) and not failed is read: an Ollama-written,
failed or missing plan returns nothing, which means the deterministic system (§3 line 7, §9.3).
Nothing here raises: an unreadable file reads as no plan.

It is re-read at send time (``src/execution/executor.py``): a plan built at 17:30 applies at
15:00 the next day under a possibly different regime.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from src.common.config import get_config

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
STANCES = ("add", "hold", "no_adds", "reduce")
NO_BUY = "N"
HP_LETTERS = frozenset("ABCDEFGH")


@dataclass(frozen=True, slots=True)
class PlanCap:
    """One name's plan item for today, as the trading path may read it.

    ``cap`` is the most contracts of new cash-secured puts the item allows on the name today:
    ``0`` for ``no_adds`` and ``reduce``, the clamped ``max_new_lots`` for ``hold``, ``None`` for
    ``add`` (recorded for R0 and no effect, §9.3). ``brief_id`` names the row it came from."""

    stance: str
    cap: int | None
    brief_id: int


def _path() -> Path:
    url = get_config().mastermind_db_url_abs()
    return Path(url[len("sqlite:///") :] if url.startswith("sqlite:///") else url)


def _today(now: datetime | None) -> date:
    at = now or datetime.now(UTC)
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(_ET).date()


def _connect() -> sqlite3.Connection | None:
    path = _path()
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def _plain_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _cap(stance: str, lots: int, limit: int) -> int | None:
    if stance in ("no_adds", "reduce"):
        return 0
    if stance == "hold":
        return max(0, min(lots, limit))
    return None


def csp_caps(symbols: Iterable[str], now: datetime | None = None) -> dict[str, PlanCap]:
    """Today's plan cap per name in *symbols* (upper-cased keys); a name with no valid CLI item
    today is absent. The newest item wins (an amendment supersedes the brief)."""
    wanted = {s.upper() for s in symbols if s}
    if not wanted:
        return {}
    day = _today(now).isoformat()
    limit = int(get_config().mastermind.max_new_lots)
    try:
        con = _connect()
        if con is None:
            return {}
        with con:
            rows = con.execute(
                "SELECT i.symbol, i.stance, i.max_new_lots, i.brief_id "
                "FROM mm_plan_items i JOIN mm_briefs b ON b.id = i.brief_id "
                "WHERE i.day = ? AND b.day = ? AND b.backend = 'cli' AND b.failed = 0 "
                "ORDER BY b.created_at, b.id, i.id",
                (day, day),
            ).fetchall()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no plan cap", exc_info=True)
        return {}
    out: dict[str, PlanCap] = {}
    for symbol, stance, lots, brief_id in rows:
        sym = str(symbol).upper()
        if sym not in wanted or stance not in STANCES or not _plain_int(lots) or lots < 0:
            continue
        if not _plain_int(brief_id):
            continue
        out[sym] = PlanCap(stance, _cap(stance, lots, limit), brief_id)  # later rows win
    return out


def csp_cap(symbol: str, now: datetime | None = None) -> PlanCap | None:
    """``csp_caps`` for one name."""
    return csp_caps([symbol], now).get(symbol.upper())


def amended_since(symbol: str, since: datetime) -> bool:
    """True when a CLI amendment for today written after *since* (aware or naive UTC) names
    *symbol* (the 20-minute pause ends early once it has, §9.1). False when unreadable."""
    at = since if since.tzinfo else since.replace(tzinfo=UTC)
    stamp = at.astimezone(UTC).replace(tzinfo=None).isoformat(sep=" ")
    day = _today(at).isoformat()
    try:
        con = _connect()
        if con is None:
            return False
        with con:
            rows = con.execute(
                "SELECT names FROM mm_briefs WHERE kind = 'amend' AND day = ? AND backend = 'cli' "
                "AND created_at > ?",
                (day, stamp),
            ).fetchall()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no amendment seen", exc_info=True)
        return False
    sym = symbol.upper()
    for (names,) in rows:
        try:
            listed = json.loads(names) if isinstance(names, str) else []
        except ValueError:
            continue
        if isinstance(listed, list) and sym in {str(n).upper() for n in listed}:
            return True
    return False


def hp_letter(menu_id: int, letters: Collection[str], now: datetime | None = None) -> str:
    """Claude's letter for today's paper put budget menu *menu_id*: one of *letters* (the menu's
    own letters, as the hedge package holds them), else ``"N"`` (no buy, the default). Anything
    else (another menu, another day, a non-CLI or failed row, an unknown letter) is ``"N"``."""
    allowed = {x for x in letters if x in HP_LETTERS}
    day = _today(now).isoformat()
    try:
        con = _connect()
        if con is None:
            return NO_BUY
        with con:
            row = con.execute(
                "SELECT h.letter FROM mm_hp_letters h JOIN mm_briefs b ON b.id = h.brief_id "
                "WHERE h.day = ? AND h.menu_id = ? AND b.backend = 'cli' AND b.failed = 0 "
                "ORDER BY b.created_at DESC, h.id DESC LIMIT 1",
                (day, int(menu_id)),
            ).fetchone()
        con.close()
    except Exception:
        log.warning("plan_view: mastermind.db unreadable: no buy", exc_info=True)
        return NO_BUY
    letter = str(row[0]) if row and row[0] is not None else NO_BUY
    return letter if letter in allowed else NO_BUY
```

- [x] **Step 5: Create `src/common/brief_view.py`** to the Interfaces above, in `plan_view`'s pattern (`_path()` from `get_config().mastermind_db_url_abs()`, `sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)`, plain `SELECT`s, every function wrapped so an error logs a warning and returns the empty value). It imports only the standard library and `src.common.config`.
- [x] **Step 6: Run** both files and the fence. Expected: PASS (plan_view: 14 passed).
- [x] **Step 7: Commit** `feat(mastermind): plan_view for the trading path, brief_view for everyone else`, with the Progress log row.

### Task 6: The plan's cap as the second input to `claude_cut`, at queue and at send time

**Files:** Modify `src/engine/regime_limits.py` (`claude_cut` `:918-934`), `src/common/schemas.py` (after `tap_only` `:858`), `src/storage/models.py` (append `PlanCapRecordRow`), `src/notify/sender.py` (`:51` imports; `_CutPlan` `:413-423`; `_plan_claude_cut` `:465-537`; `_auto_queue_candidates` `:594-700`), `src/execution/approval.py` (imports `:14`, `:32`, `:44-50`, `:63`; `_trim_to_plan` before `_persist_gate_tags` `:317`; the call after `pending = retrimmed` `:683`). Create `src/storage/plan_caps.py`, `tests/test_plan_input.py`. Modify `tests/test_mastermind_b2_fence.py` (remove the Task 6 `skipif` marks).

**Interfaces:**
- Consumes: `plan_view.csp_caps`, `plan_view.csp_cap`, `plan_view.PlanCap` (Task 5); `claude_rungs.applies` (B1).
- Produces: `claude_cut(deterministic, suggested, backend, *, plan_cap=None, plan_backend=None) -> int`; `TradeCandidate.plan_input: Literal["off", "record", "apply"] = "off"`; `PlanCapRecordRow` (`plan_cap_records`); `plan_caps.attribution(deterministic, review_cut, with_plan, plan_room) -> tuple[int, int]`, `plan_caps.opened_today(session, names, day, *, exclude=()) -> dict[str, int]`, `plan_caps.PlanCapRecord`, `plan_caps.record(rec, session) -> None`; `_CutPlan.plan_record`; `_plan_claude_cut(..., plan=None, plan_room=None, plan_applied=False)`; `approval._trim_to_plan(session, order_row, candidate, today) -> tuple[TradeCandidate, str | None]`.

- [x] **Step 1: Write `tests/test_plan_input.py`** exactly (prototyped; it reuses `tests/test_claude_cut.py`'s `_Harness`, `_csp`, `_cc`, `_review`). Move the six send-time imports to the file's top import block when you copy it (the prototype appended them):

```python
"""Mastermind B2 Task 6: the plan's cap as the second input to the claude_cut clamp (spec §10.1,
D1). CSP only; ``min(det, review_cut, plan_cap)``; a plan cap counts only from the CLI; record-only
while the ``plan_cap`` rung is R0 (shipped); the availability log on every candidate; the breaker
covers both inputs."""

from __future__ import annotations

from datetime import date

import pytest

from src.common.config import get_config
from src.common.market_hours import today_et
from src.common.plan_view import PlanCap
from src.common.schemas import OrderState
from src.engine.regime_limits import claude_cut
from src.execution import approval
from src.notify import sender
from src.storage import claude_rungs
from src.storage.models import OrderRow, PlanCapRecordRow
from tests.test_claude_cut import _cc, _csp, _Harness, _review


@pytest.mark.parametrize(
    ("suggested", "backend", "plan_cap", "plan_backend", "expected"),
    [
        (None, None, None, None, 10),  # neither input: the deterministic size
        (3, "cli", None, None, 3),  # the review alone, as before
        (None, None, 4, "cli", 4),  # the plan alone
        (3, "cli", 5, "cli", 3),  # min of the three
        (6, "cli", 2, "cli", 2),
        (None, None, 0, "cli", 0),  # no_adds
        (None, None, 4, "ollama", 10),  # a plan cap counts only from the CLI
        (None, None, 4, None, 10),
        (None, None, 15, "cli", 10),  # above the card changes nothing
        (None, None, -1, "cli", 10),  # malformed: ignored
        (None, None, True, "cli", 10),  # a bool is not a count
        (None, None, 2.0, "cli", 10),  # a float is not a count
        (12, "cli", 4, "cli", 4),  # an out-of-range review is ignored, the plan still counts
    ],
)
def test_the_clamp_takes_the_minimum_of_the_valid_inputs(
    suggested, backend, plan_cap, plan_backend, expected
) -> None:
    got = claude_cut(10, suggested, backend, plan_cap=plan_cap, plan_backend=plan_backend)
    assert got == expected


def test_the_one_and_three_argument_forms_are_unchanged() -> None:
    assert claude_cut(10, 3, "cli") == 3
    assert claude_cut(10, 3, "ollama") == 10


@pytest.fixture()
def h(db, monkeypatch) -> _Harness:
    monkeypatch.setitem(get_config().risk, "claude_cut", {})
    return _Harness(db, monkeypatch)


def _plan(monkeypatch, caps: dict[str, PlanCap]) -> None:
    monkeypatch.setattr(sender.plan_view, "csp_caps", lambda names, now=None: dict(caps))


def _rungs(monkeypatch, *, cut: bool = True, plan: bool = False) -> None:
    monkeypatch.setattr(
        claude_rungs, "applies", lambda name: {"cut": cut, "plan_cap": plan}.get(name, False)
    )


def _records(h: _Harness) -> list[PlanCapRecordRow]:
    with h.db() as s:
        rows = s.query(PlanCapRecordRow).order_by(PlanCapRecordRow.id).all()
        s.expunge_all()
        return rows


async def test_record_only_by_default_sends_the_full_size_and_logs_the_plan(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=False)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    assert order.snapshot["plan_input"] == "record"
    (rec,) = _records(h)
    assert (rec.plan_stance, rec.plan_cap, rec.plan_room, rec.brief_id) == ("no_adds", 0, 0, 12)
    assert (rec.review_cut, rec.with_plan, rec.plan_attr, rec.review_attr) == (10, 0, 10, 0)
    assert rec.applied is False and rec.why == "rung_r0"
    assert h.actions() == []  # a plan that would have bound is a record, not a sizing action


async def test_applied_no_adds_queues_nothing_and_records_the_cut(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    assert h.orders() == []
    (action,) = h.actions("claude_cut")
    assert (action.deterministic_contracts, action.sent_contracts) == (10, 0)
    assert action.reason.startswith("plan no_adds (brief 12")
    (rec,) = _records(h)
    assert rec.applied is True and rec.with_plan == 0


async def test_the_plan_applies_without_a_review(h, monkeypatch) -> None:
    """The availability case (§10.1): the plan exists before the session; a candidate the
    review never saw is still capped once the plan input applies."""
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 4, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 4
    (rec,) = _records(h)
    assert rec.review_backend is None and rec.review_cut == 10 and rec.with_plan == 4


async def test_hold_is_charged_against_what_the_name_opened_today(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 3, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=2), _csp("c2", contracts=5, strike=60.0)], [])
    sent = [o.snapshot["contracts"] for o in h.orders()]
    assert sent == [2, 1]  # the second lot gets the room the first left
    recs = _records(h)
    assert [r.plan_room for r in recs] == [3, 1]


async def test_attribution_is_plan_first_then_the_review_on_the_remainder(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("hold", 5, 3)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 2)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 2
    (rec,) = _records(h)
    assert (rec.plan_attr, rec.review_attr) == (5, 3)


async def test_the_plan_needs_the_cut_rung_too(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, cut=False, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    assert order.snapshot["plan_input"] == "record"


async def test_calls_and_rolls_are_never_capped_or_logged(h, monkeypatch) -> None:
    _plan(monkeypatch, {"AAPL": PlanCap("no_adds", 0, 1), "TQQQ": PlanCap("no_adds", 0, 1)})
    _rungs(monkeypatch, plan=True)
    await h.queue([_cc("cc1"), _csp("r1", roll=True)], [])
    assert all(o.snapshot["contracts"] > 0 for o in h.orders())
    assert all(o.snapshot["plan_input"] == "off" for o in h.orders())
    assert _records(h) == []


async def test_no_plan_today_logs_the_missing_plan_beside_a_review(h, monkeypatch) -> None:
    _plan(monkeypatch, {})
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 4)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 4  # the review-only path, as before
    (rec,) = _records(h)  # the availability log's denominator: a reviewed CSP with no plan
    assert (rec.plan_state, rec.review_backend, rec.review_cut, rec.with_plan) == (
        "none",
        "cli",
        4,
        4,
    )


async def test_a_csp_with_neither_input_is_logged_too(h, monkeypatch) -> None:
    _plan(monkeypatch, {})
    await h.queue([_csp("c1", contracts=10)], [])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10
    (rec,) = _records(h)
    assert rec.plan_state == "none" and rec.review_backend is None and rec.with_plan == 10


async def test_the_breaker_covers_plan_zeroes(h, monkeypatch) -> None:
    _plan(monkeypatch, {"TQQQ": PlanCap("no_adds", 0, 12)})
    _rungs(monkeypatch, plan=True)
    h.seed_zero_cuts(4)  # four earlier applied zeroes of four reviewed: the breaker is past 50%
    await h.queue([_csp("c1", contracts=10)], [_review("c1", None)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 10  # the breaker stops the plan's zero too
    assert h.actions("claude_cut_unapplied")[0].reason.startswith("breaker:")
    assert order.state == OrderState.QUEUED


async def test_an_unreadable_plan_leaves_the_review_cut_alone(h, monkeypatch) -> None:
    def boom(names, now=None):
        raise RuntimeError("disk")

    monkeypatch.setattr(sender.plan_view, "csp_caps", boom)
    _rungs(monkeypatch, plan=True)
    await h.queue([_csp("c1", contracts=10)], [_review("c1", 3)])
    (order,) = h.orders()
    assert order.snapshot["contracts"] == 3  # the review's cut, as before B2
    (rec,) = _records(h)
    assert rec.plan_state == "none"


# --------------------------------------------------------------------------- #
# The send-time re-read (src/execution/approval.py::_trim_to_plan)
# --------------------------------------------------------------------------- #


def _order(s, cand, *, state=OrderState.QUEUED) -> OrderRow:
    row = OrderRow(
        candidate_id=cand.candidate_id, state=state, snapshot=cand.model_dump(mode="json")
    )
    s.add(row)
    s.flush()
    return row


def _send_plan(monkeypatch, item: PlanCap | None) -> list[str]:
    calls: list[str] = []

    def fake(symbol, now=None):
        calls.append(symbol)
        return item

    monkeypatch.setattr(approval.plan_view, "csp_cap", fake)
    return calls


def test_send_time_record_leaves_the_order_and_logs_it(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "record"})
    with db() as s:
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, today_et())
        assert (out.contracts, note, row.state) == (5, None, OrderState.QUEUED)
        rec = s.query(PlanCapRecordRow).one()
        assert (rec.phase, rec.with_plan, rec.applied, rec.why) == ("send", 0, False, "rung_r0")


def test_send_time_apply_charges_the_other_orders_and_trims(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("hold", 3, 9))
    other = _csp("c0", contracts=2)
    cand = _csp("c1", contracts=5, strike=60.0).model_copy(update={"plan_input": "apply"})
    with db() as s:
        _order(s, other, state=OrderState.FILLED)
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, today_et())
        assert out.contracts == 1 and note is not None and "3 -> 1" not in note
        assert row.snapshot["contracts"] == 1
        rec = s.query(PlanCapRecordRow).one()
        assert (rec.plan_room, rec.with_plan, rec.applied) == (1, 1, True)


def test_send_time_apply_zero_cancels_the_order(db, monkeypatch) -> None:
    _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "apply"})
    with db() as s:
        row = _order(s, cand)
        out, _ = approval._trim_to_plan(s, row, cand, today_et())
        assert out.contracts == 0 and row.state == OrderState.CANCELLED


def test_send_time_reads_nothing_for_a_tapped_card_a_call_or_a_roll(db, monkeypatch) -> None:
    calls = _send_plan(monkeypatch, PlanCap("no_adds", 0, 9))
    with db() as s:
        for cand in (
            _csp("c1"),  # plan_input "off": a human-tapped card
            _cc("cc1").model_copy(update={"plan_input": "apply"}),
            _csp("r1", roll=True).model_copy(update={"plan_input": "apply"}),
        ):
            row = _order(s, cand)
            out, note = approval._trim_to_plan(s, row, cand, today_et())
            assert out.contracts == cand.contracts and note is None
    assert calls == []


def test_send_time_unreadable_plan_leaves_the_order(db, monkeypatch) -> None:
    def boom(symbol, now=None):
        raise RuntimeError("disk")

    monkeypatch.setattr(approval.plan_view, "csp_cap", boom)
    cand = _csp("c1", contracts=5).model_copy(update={"plan_input": "apply"})
    with db() as s:
        row = _order(s, cand)
        out, note = approval._trim_to_plan(s, row, cand, date(2026, 12, 1))
        assert out.contracts == 5 and note is None
```

- [x] **Step 2: Run** it. Expected: FAIL (`claude_cut() got an unexpected keyword argument 'plan_cap'`).
- [x] **Step 3: `claude_cut`** in `src/engine/regime_limits.py`, replacing `:918-934` exactly:

```python
def claude_cut(
    deterministic: int,
    suggested: int | None,
    backend: str | None,
    *,
    plan_cap: int | None = None,
    plan_backend: str | None = None,
) -> int:
    """The contract count to send after Claude's size suggestion and the plan's cap: the
    deterministic size, or a smaller number. The one place an LLM value reaches a size, and it
    can only lower: ``min(deterministic, review_cut, plan_cap)`` (Mastermind spec §10.1, D1).

    The review's *suggested* counts only when the review came from the Claude CLI (``backend ==
    "cli"``: a local model's number is never applied), is a plain integer (not a bool, a float or
    text) and ``0 <= suggested <= deterministic``. The plan's *plan_cap* (the clamped cap
    ``src/common/plan_view.py`` returns, less what the name already opened today) counts only when
    the plan came from the CLI (``plan_backend == "cli"``) and is a plain integer ``>= 0``; above
    *deterministic* it changes nothing. Everything else returns what the other input allows, and
    with neither, *deterministic*. ``0`` means "not now". Pure: takes plain values, imports
    nothing from the reasoning layer.
    """
    n = deterministic
    if (
        backend == "cli"
        and isinstance(suggested, int)
        and not isinstance(suggested, bool)
        and 0 <= suggested <= deterministic
    ):
        n = suggested
    if (
        plan_backend == "cli"
        and isinstance(plan_cap, int)
        and not isinstance(plan_cap, bool)
        and plan_cap >= 0
    ):
        n = min(n, plan_cap)
    return n
```

- [x] **Step 4: `TradeCandidate.plan_input`** after `tap_only` in `src/common/schemas.py`:

```python
    # Auto-opened CSP only (Mastermind B2 Task 6): the sender's reading of the plan input when it
    # queued the order, frozen so the send-time re-read (src/execution/executor.py) knows whether
    # the plan's cap may lower the size ("apply") or is only recorded ("record"); "off" for every
    # other order. The executor never reads a rung itself.
    plan_input: Literal["off", "record", "apply"] = "off"
```

- [x] **Step 5: `PlanCapRecordRow`** appended to `src/storage/models.py` exactly:

```python
class PlanCapRecordRow(Base):
    """The plan input's availability log (Mastermind B2 Task 6; spec §10.1, D1): one row per
    auto-opened cash-secured put the sender considered (``phase="queue"``) and per send-time
    re-read of the plan (``phase="send"``). ``plan_stance`` / ``plan_cap`` / ``brief_id`` are
    today's CLI plan item for the name (null: no plan item; ``plan_state`` says whether the day
    had a plan at all), ``plan_room`` the cap less what the name already opened today,
    ``review_cut`` what the review alone gives, ``with_plan`` what both give
    (``min(det, review, plan)``), ``plan_attr`` / ``review_attr`` the contracts each input takes,
    plan first and the review on the remainder, and ``applied`` whether the plan's part changed
    what was queued or sent (the ``plan_cap`` rung above R0). Written only by
    ``src/storage/plan_caps.py``; nothing on the trading path reads a row back."""

    __tablename__ = "plan_cap_records"
    __table_args__ = (
        UniqueConstraint("candidate_id", "phase", "day", name="uq_plan_cap_records_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET session
    phase: Mapped[str] = mapped_column(String(8))  # queue | send
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    deterministic: Mapped[int] = mapped_column(Integer)
    plan_state: Mapped[str] = mapped_column(String(8))  # plan | none (no CLI plan item today)
    plan_stance: Mapped[str | None] = mapped_column(String(8), nullable=True)
    plan_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    plan_room: Mapped[int | None] = mapped_column(Integer, nullable=True)
    brief_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_backend: Mapped[str | None] = mapped_column(String(8), nullable=True)
    review_cut: Mapped[int] = mapped_column(Integer)
    with_plan: Mapped[int] = mapped_column(Integer)
    plan_attr: Mapped[int] = mapped_column(Integer, default=0)
    review_attr: Mapped[int] = mapped_column(Integer, default=0)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    why: Mapped[str | None] = mapped_column(String(24), nullable=True)
```

- [x] **Step 6: Create `src/storage/plan_caps.py`** exactly:

```python
"""The plan input's availability log and today's opened contracts per name (Mastermind B2 Task 6;
spec §10.1, D1). Deterministic tier: reads and writes the trading DB only, imports no enrichment.

``attribution`` splits a combined cut between the two inputs, plan first and then the review on
the remainder (§10.1). ``opened_today`` is what a ``hold`` cap is charged against: contracts of
cash-secured puts on the name in orders created today (ET) that are queued, working or filled.
``record`` writes one ``plan_cap_records`` row (idempotent per candidate, phase and day).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.schemas import OrderState
from src.storage.models import OrderRow, PlanCapRecordRow

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_COUNTED = (OrderState.QUEUED, OrderState.SUBMITTED, OrderState.FILLED, OrderState.PARTIAL)


def attribution(
    deterministic: int, review_cut: int, with_plan: int, plan_room: int | None
) -> tuple[int, int]:
    """``(plan_attr, review_attr)``: the contracts the plan takes first (``deterministic`` less
    ``min(deterministic, plan_room)``), then what the review takes from the remainder. Their sum
    is ``deterministic - with_plan``."""
    after_plan = deterministic if plan_room is None else min(deterministic, max(0, plan_room))
    plan_attr = deterministic - after_plan
    return plan_attr, max(0, after_plan - with_plan)


def _et_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=_ET).astimezone(UTC)
    return start.replace(tzinfo=None), (start + timedelta(days=1)).replace(tzinfo=None)


def opened_today(
    session: Session, names: Iterable[str], day: date, *, exclude: Iterable[int] = ()
) -> dict[str, int]:
    """Contracts of new cash-secured puts per name (upper-cased) in orders created on ET *day*
    that are queued, submitted, partly or fully filled, leaving out the order ids in *exclude*
    (the order being sent). A roll's new leg is not counted."""
    wanted = {n.upper() for n in names}
    start, end = _et_bounds(day)
    skip = set(exclude)
    out: dict[str, int] = defaultdict(int)
    for oid, snap in session.execute(
        select(OrderRow.id, OrderRow.snapshot).where(
            OrderRow.created_at >= start,
            OrderRow.created_at < end,
            OrderRow.state.in_(_COUNTED),
        )
    ):
        if oid in skip:
            continue
        s = snap or {}
        sym = str(s.get("underlying") or "").upper()
        if sym in wanted and s.get("strategy") == "cash_secured_put" and not s.get("roll_from"):
            out[sym] += int(s.get("contracts") or 0)
    return dict(out)


@dataclass(frozen=True, slots=True)
class PlanCapRecord:
    day: date
    phase: str  # queue | send
    candidate_id: str
    underlying: str
    deterministic: int
    plan_stance: str | None
    plan_cap: int | None
    plan_room: int | None
    brief_id: int | None
    review_backend: str | None
    review_cut: int
    with_plan: int
    applied: bool
    why: str | None = None


def record(rec: PlanCapRecord, session: Session) -> None:
    """Write *rec* once per (candidate, phase, ET day); a later call that day updates the row."""
    plan_attr, review_attr = attribution(
        rec.deterministic, rec.review_cut, rec.with_plan, rec.plan_room
    )
    row = session.scalar(
        select(PlanCapRecordRow).where(
            PlanCapRecordRow.candidate_id == rec.candidate_id[:64],
            PlanCapRecordRow.phase == rec.phase,
            PlanCapRecordRow.day == rec.day,
        )
    )
    if row is None:
        row = PlanCapRecordRow(candidate_id=rec.candidate_id[:64], phase=rec.phase, day=rec.day)
        session.add(row)
    row.underlying = rec.underlying.upper()[:16]
    row.deterministic = rec.deterministic
    row.plan_state = "plan" if rec.plan_stance is not None else "none"
    row.plan_stance = rec.plan_stance
    row.plan_cap = rec.plan_cap
    row.plan_room = rec.plan_room
    row.brief_id = rec.brief_id
    row.review_backend = rec.review_backend
    row.review_cut = rec.review_cut
    row.with_plan = rec.with_plan
    row.plan_attr = plan_attr
    row.review_attr = review_attr
    row.applied = rec.applied
    row.why = (rec.why or None) and str(rec.why)[:24]
```

- [x] **Step 7: The sender.** Imports: replace `from src.storage import claude_rungs` (`:51`) with

```python
from src.common import plan_view
from src.common.plan_view import PlanCap
from src.storage import claude_rungs, plan_caps
```

  and `from datetime import UTC, datetime, timedelta` with `from datetime import UTC, date, datetime, timedelta`. `_CutPlan` gains, after `announce`:

```python
    plan_record: plan_caps.PlanCapRecord | None = None  # the plan input's availability row
```

  `_plan_claude_cut` is replaced exactly by:

```python
def _plan_claude_cut(
    c: TradeCandidate,
    review: ClaudeReview | None,
    cfg: ClaudeCutCfg,
    day: _CutDay,
    *,
    is_live: bool,
    rung_applied: bool = True,
    plan: PlanCap | None = None,
    plan_room: int | None = None,
    plan_applied: bool = False,
) -> _CutPlan | None:
    """Read Claude's size suggestion and today's plan cap for one auto candidate. None: leave the
    candidate alone.

    Only an opening cash-secured put is looked at: covered calls and rolls are never cut.
    ``claude_cut`` (pure, in the engine package) is the only thing that turns the review's number
    and the plan's cap into a size, and it can only lower it (``min(det, review, plan)``, spec
    §10.1). *plan* is today's CLI plan item for the name (``plan_view``), *plan_room* its cap less
    what the name already opened today; the plan's part changes the size only when
    *plan_applied* (the ``plan_cap`` rung above R0, read by the caller). Every opening CSP gets
    its availability row (``plan_record``), with a plan or without, applied or not: the log is
    the evidence the plan input is promoted on (D1). The counters in *day* move as a side
    effect.
    """
    if c.strategy != Strategy.CASH_SECURED_PUT or c.roll_from is not None:
        return None
    backend = review.backend if review is not None else None
    plan_backend = "cli" if plan is not None else None
    applied_room = plan_room if plan_applied else None
    # The review's number is read only as a claude_cut argument, and every count that can reach
    # the order is claude_cut's (tests/test_regime_fence.py): n is what is sent, n_review the
    # review alone, n_both both inputs whether or not the plan's part applies.
    if review is not None:
        n_review = claude_cut(c.contracts, review.max_contracts, backend)
        n_both = claude_cut(
            c.contracts,
            review.max_contracts,
            backend,
            plan_cap=plan_room,
            plan_backend=plan_backend,
        )
        n = claude_cut(
            c.contracts,
            review.max_contracts,
            backend,
            plan_cap=applied_room,
            plan_backend=plan_backend,
        )
    else:
        n_review = claude_cut(c.contracts, None, None)
        n_both = claude_cut(c.contracts, None, None, plan_cap=plan_room, plan_backend=plan_backend)
        n = claude_cut(c.contracts, None, None, plan_cap=applied_room, plan_backend=plan_backend)
    counted = backend == "cli" or (plan_applied and plan is not None and plan_room is not None)
    reviewed_before = len(day.reviewed - {c.candidate_id})
    if counted and c.candidate_id not in day.reviewed:
        day.reviewed.add(c.candidate_id)
        day.dirty = True

    def _record(applied: bool, why: str | None) -> plan_caps.PlanCapRecord:
        return plan_caps.PlanCapRecord(
            day=date.fromisoformat(day.day),
            phase="queue",
            candidate_id=c.candidate_id,
            underlying=c.underlying,
            deterministic=c.contracts,
            plan_stance=plan.stance if plan is not None else None,
            plan_cap=plan.cap if plan is not None else None,
            plan_room=plan_room,
            brief_id=plan.brief_id if plan is not None else None,
            review_backend=backend,
            review_cut=n_review,
            with_plan=n_both,
            applied=applied and plan_applied and n_both < n_review,
            why=why if n_both < n_review else None,
        )

    if n >= c.contracts:
        # Nothing to override. If an earlier review of this candidate today cut it, the record
        # must say that a later one did not, or it would claim a trade that was in fact sent.
        day.zeroed.discard(c.candidate_id)
        why = None if plan_applied else "rung_r0"
        if c.candidate_id in day.cut_rows:
            return _CutPlan(
                c,
                True,
                "claude_cut",
                c.contracts,
                c.contracts,
                "a later review kept the deterministic size",
                plan_record=_record(False, why),
            )
        return _CutPlan(c, True, "", c.contracts, c.contracts, "", plan_record=_record(False, why))
    plan_bound = plan_applied and n_both < n_review
    detail = review.size_reason if review is not None and review.size_reason else "no reason given"
    if plan_bound and plan is not None:
        detail = f"plan {plan.stance} (brief {plan.brief_id}, room {plan_room}); review: {detail}"
    applies, why = cut_applies(
        is_live=is_live,
        zeroed_today=len(day.zeroed - {c.candidate_id}),
        reviewed_today=reviewed_before,
        cfg=cfg,
        rung_applied=rung_applied,
    )
    if not applies:
        if why == "breaker" and not day.breaker_alerted:
            day.breaker_alerted = True
            day.dirty = True
            day.tripped = (len(day.zeroed - {c.candidate_id}), reviewed_before)
        return _CutPlan(
            c,
            True,
            "claude_cut_unapplied",
            c.contracts,
            c.contracts,
            f"{why}: Claude suggested {n}: {detail}",
            plan_record=_record(False, why),
        )
    announce = n > 0 or c.candidate_id not in day.zeroed
    if n == 0:
        day.zeroed.add(c.candidate_id)
    else:
        day.zeroed.discard(c.candidate_id)
    day.cut_rows.add(c.candidate_id)
    rec = _record(True, None if plan_applied else "rung_r0")
    if n == 0:
        return _CutPlan(c, False, "claude_cut", c.contracts, 0, detail, announce, rec)
    cut = c.model_copy(
        update={
            "contracts": n,
            "collateral": c.strike * n * 100,
            "sizing": with_claude_cut(c.sizing, c.contracts, n, detail),
        }
    )
    return _CutPlan(cut, True, "claude_cut", c.contracts, n, detail, announce, rec)
```

  In `_auto_queue_candidates`, the config read (`:594-607`) becomes:

```python
    # Claude's size cut: read the config and today's counters before the write session opens. Any
    # failure here means no cut (the deterministic size goes), never a failed queue.
    review_map = {r.candidate_id: r for r in reviews or []}
    cut_cfg: ClaudeCutCfg | None = None
    cut_day: _CutDay | None = None
    rung_applied = True
    # The plan input (Mastermind B2, spec §10.1): today's CLI plan caps for the opening CSPs, read
    # through plan_view, applied only while both the cut rung and the plan_cap rung are above R0.
    csp_names = [
        c.underlying
        for c in candidates
        if c.strategy == Strategy.CASH_SECURED_PUT and c.roll_from is None
    ]
    plan_map: dict[str, PlanCap] = {}
    plan_applied = False
    opened: dict[str, int] = {}
    if review_map or csp_names:
        try:
            cut_cfg = get_claude_cut_cfg()
            cut_day = _load_cut_day()
            rung_applied = claude_rungs.applies("cut")  # R0 records the cut, never applies it
        except Exception:
            logger.warning("Claude cut: config unreadable — no cut applied", exc_info=True)
            cut_cfg = cut_day = None
        try:
            plan_map = plan_view.csp_caps(csp_names)
            plan_applied = rung_applied and claude_rungs.applies("plan_cap")
        except Exception:
            logger.warning("plan input: unreadable — no plan cap", exc_info=True)
            plan_map, plan_applied = {}, False
```

  the per-candidate call (`:621-630`) becomes:

```python
            plan: _CutPlan | None = None
            name = candidate.underlying.upper()
            if cut_cfg is not None and cut_day is not None:
                item = plan_map.get(name)
                room: int | None = None
                if item is not None and item.cap is not None:
                    if name not in opened:
                        day_et = date.fromisoformat(cut_day.day)
                        opened[name] = plan_caps.opened_today(s, [name], day_et).get(name, 0)
                    room = max(0, item.cap - opened[name])
                plan = _plan_claude_cut(
                    candidate,
                    review_map.get(candidate.candidate_id),
                    cut_cfg,
                    cut_day,
                    is_live=bool(cfg.is_live),  # type: ignore[attr-defined]
                    rung_applied=rung_applied,
                    plan=item,
                    plan_room=room,
                    plan_applied=plan_applied,
                )
            if plan is not None and plan.plan_record is not None:
                try:
                    with s.begin_nested():
                        plan_caps.record(plan.plan_record, s)
                except Exception:
                    logger.warning("plan cap record failed for %s", candidate.candidate_id)
            if candidate.strategy == Strategy.CASH_SECURED_PUT and candidate.roll_from is None:
                # Frozen for the send-time re-read (src/execution/executor.py): the executor may
                # not read a rung, so the sender's reading travels with the order.
                candidate = candidate.model_copy(
                    update={"plan_input": "apply" if plan_applied else "record"}
                )
                if plan is not None:
                    plan.candidate = plan.candidate.model_copy(
                        update={"plan_input": candidate.plan_input}
                    )
```

  after `queued.append(candidate)` (`:684`) add

```python
            if name in opened:
                opened[name] += candidate.contracts  # a later lot on the name today is charged
```

  and the override record's guard (`:688`) becomes `if plan is not None and plan.kind:` (a `_CutPlan` with `kind == ""` carries only the availability row).
- [x] **Step 8: The send-time re-read** in `src/execution/approval.py`. Imports: `from datetime import UTC, date, datetime`; `from src.common import plan_view` and `from src.common.market_hours import is_rth, today_et` (replacing `:32`); `claude_cut,` first in the `src.engine.regime_limits` import (`:44`); `from src.storage import plan_caps` before `from src.storage.db import session_scope` (`:63`). Insert before `def _persist_gate_tags(` exactly:

```python
def _trim_to_plan(
    session: Session, order_row: OrderRow, candidate: TradeCandidate, today: date
) -> tuple[TradeCandidate, str | None]:
    """The plan's cap re-read at send time (Mastermind B2 Task 6; spec §12): returns
    ``(candidate, note)``.

    Only an auto-opened CSP whose frozen ``plan_input`` is ``record`` or ``apply`` is read
    (``plan_view.csp_cap``; a roll, a call and a human-tapped card are ``off``). The cap is
    charged against what the name already opened today, this order left out. Every read writes
    the ``send`` row of the availability log. Only ``apply`` changes the order, and only
    downward (``claude_cut``): fewer contracts replace the frozen snapshot; zero cancels the
    order. The sizing action is recorded as the queue-time cut is. Never raises: a failed read
    leaves the order as it is.
    """
    if (
        candidate.plan_input == "off"
        or candidate.strategy != Strategy.CASH_SECURED_PUT
        or candidate.roll_from is not None
    ):
        return candidate, None
    name = candidate.underlying.upper()
    try:
        item = plan_view.csp_cap(name)
        room: int | None = None
        if item is not None and item.cap is not None:
            used = plan_caps.opened_today(session, [name], today, exclude=[order_row.id])
            room = max(0, item.cap - used.get(name, 0))
        old = candidate.contracts
        n = claude_cut(old, None, None, plan_cap=room, plan_backend="cli" if item else None)
        apply = candidate.plan_input == "apply" and n < old
        with session.begin_nested():
            plan_caps.record(
                plan_caps.PlanCapRecord(
                    day=today,
                    phase="send",
                    candidate_id=candidate.candidate_id,
                    underlying=name,
                    deterministic=old,
                    plan_stance=item.stance if item is not None else None,
                    plan_cap=item.cap if item is not None else None,
                    plan_room=room,
                    brief_id=item.brief_id if item is not None else None,
                    review_backend=None,
                    review_cut=old,
                    with_plan=n,
                    applied=apply,
                    why=None if n >= old else ("rung_r0" if not apply else None),
                ),
                session,
            )
    except Exception:
        log.warning("plan cap at send: unreadable for order_id=%s", order_row.id, exc_info=True)
        return candidate, None
    if not apply or item is None:
        return candidate, None
    text = f"the plan's cap read at send time ({item.stance}, brief {item.brief_id}): {old} -> {n}"
    trimmed = candidate.model_copy(
        update={"contracts": n, "collateral": candidate.strike * n * 100}
    )
    record_action(
        cand=candidate,
        kind="claude_cut",
        deterministic=old,
        sent=n,
        reason=text,
        order_id=order_row.id,
        session=session,
    )
    if n == 0:
        order_row.state = OrderState.CANCELLED
        order_row.detail = text
    else:
        order_row.snapshot = trimmed.model_dump(mode="json")
    return trimmed, text
```

  and after `pending = retrimmed` (`:683`), before the second Rules Engine pass:

```python
        # --- The plan's cap, re-read at send time (Mastermind B2, spec §12): it can only shrink
        # the order, and only while the frozen plan_input says "apply"; every read is logged. ---
        planned: list[tuple[OrderRow, TradeCandidate]] = []
        for order_row, candidate in pending:
            candidate, plan_text = _trim_to_plan(session, order_row, candidate, today_et())
            if plan_text is not None:
                notify_msgs.append(
                    f"Order {candidate.underlying} {candidate.strike:g}P {plan_text}."
                )
            if candidate.contracts > 0:
                planned.append((order_row, candidate))
        pending = planned
```

- [x] **Step 9: Run** `tests/test_plan_input.py tests/test_claude_cut.py tests/test_claude_rungs_wiring.py tests/test_autonomy.py tests/test_regime_send_time.py tests/test_write_path_invariants.py tests/test_drain_promote.py` and the fence files. Expected: PASS (`test_plan_input.py` 30 passed).
- [x] **Step 10: Commit** `feat: the plan's cap as the second claude_cut input, logged at queue and send time (R0)`, with the Progress log row.

### Task 7: The `plan_cap` lever

**Files:** Modify `src/storage/claude_rungs.py` (`Lever` `:36-43`, `LEVERS` `:45-50`, `latest_window` `:126-131`, `_evidence_blockers` `:161`, `sign_off` `:217`), `scripts/claude_rungs.py` (the lever choices come from `LEVERS`: check), `tests/test_mastermind_b1_fence.py` (only if `test_the_prereg_versions_agree` needs the per-lever reading: it keeps `PREREG_VERSION == "b1-v1"`). Create `tests/test_claude_rungs_b2.py`.

**Interfaces:**
- Consumes: `brief_view.latest_window()` (Task 5).
- Produces: `Lever(name, rungs, shipped, risk, call_kind, prereg="b1-v1")` with `call_kind: Literal["review", "roll", "brief", "none"]`; `LEVERS["plan_cap"] = Lever("plan_cap", ("R0", "R1"), "R0", "reducing", "brief", "b2-v1")`; `latest_window("brief")` returns `brief_view.latest_window()`.

- [x] **Step 1: Write `tests/test_claude_rungs_b2.py`:** `test_plan_cap_ships_at_r0_and_applies_false`; `test_a_b1_report_cannot_promote_plan_cap` (a signed report with `prereg_version: "b1-v1"` blocks with "the report is not under pre-registration b2-v1"); `test_sign_off_checks_the_levers_own_prereg` (a `plan_cap` report under `b2-v1` with `bars_met: true` signs; under `b1-v1` raises `ValueError`); `test_the_brief_window_comes_from_mastermind_db` (patch `brief_view.latest_window` to a dict; a report whose window has the same four stamp keys plus `prereg_version` is not blocked on the window); `test_the_b1_levers_keep_b1_v1`; `test_promotion_still_needs_the_p7_gate`; `test_demoting_cut_stops_the_plan_input` (with `cut` at R0 and `plan_cap` stored R1, the sender's `plan_applied` is false: reuse `tests/test_plan_input.py::test_the_plan_needs_the_cut_rung_too`'s setup through the real `claude_rungs`).
- [x] **Step 2: Run** it. Expected: FAIL (unknown lever `plan_cap`).
- [x] **Step 3: Implement** to the Interfaces: `Lever` gains the trailing field `prereg: str = "b1-v1"`; `_evidence_blockers` reads `lever.prereg` where it read `PREREG_VERSION`, and its message names it; `sign_off` likewise; `latest_window`:

```python
def latest_window(call_kind: str) -> dict | None:
    """The newest stamp of *call_kind*: ``review_outcomes`` for a review or a roll (B1 Task 16),
    the newest CLI brief in ``data/mastermind.db`` for ``brief`` (B2, through the read-only
    ``src/common/brief_view.py``). Imported lazily."""
    if call_kind == "brief":
        from src.common.brief_view import latest_window as _brief

        return _brief()
    from src.storage.review_outcomes import latest_window as _latest

    return _latest(call_kind)
```

- [x] **Step 4: Run** the new file, `tests/test_claude_rungs.py`, `tests/test_claude_rungs_wiring.py`, `tests/test_mastermind_b1_fence.py`. Expected: PASS.
- [x] **Step 5: Commit** `feat(rungs): the plan_cap lever (R0 | R1, b2-v1), its window from the brief`, with the Progress log row.

## Section C: The brief process (Tasks 8-12) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section B's exit gate passed and the operator answered the stop.
2. `python -c "from src.common.plan_view import csp_caps; from src.mastermind.plan import validate_items"` exits 0; `grep -n "^def roll_context" src/claude/fact_context.py` prints `:169`; `grep -n "^def _eod_tick" scripts/start.py` prints `:372`; `grep -n "1a''''. The bridge hedge" src/notify/approval_service.py` prints `:2295`.

**Reads:** spec §9.1-9.4, §12, §16.0 (D7, D8, D17); this plan's R-C1 to R-C8, F7, F9, F10, F14; `src/claude/cli.py`; `src/claude/fact_context.py`; `src/spreads_ai/picker.py` and `src/value_ai/analyst.py` (a CLI caller's pattern); `scripts/start.py`; `src/notify/approval_service.py:2218-2350`; `src/news/store/queries.py:100-140`; `src/news/playbook.py`; `src/data/factory.py:239-256`; `src/storage/price_history.py`; `src/analytics/black_scholes.py` (`prob_otm_d2`).

**Exit gate.** G1-G4; `python -m pytest -q tests/test_mastermind_context.py tests/test_mastermind_brief.py tests/test_mastermind_check.py tests/test_mastermind_triggers.py tests/test_launcher_mastermind.py tests/test_fact_context.py tests/test_mastermind_b1_fence.py tests/test_launcher*.py` green; `python -m py_compile scripts/run_mastermind.py scripts/start.py` ok. **Never run `scripts.run_mastermind` against the live DB.**

### Task 8: The brief's context and prompt

**Files:** Modify `src/claude/fact_context.py` (add `BRIEF_BUDGETS`, `brief_context`; `CONTEXT_MODULES` unchanged), `tests/test_mastermind_b1_fence.py` (`test_only_the_runner_and_the_prompt_tests_import_the_fact_context` `:109-119`: allow `{"src/claude/runner.py", "src/mastermind/context.py"}`). Create `src/mastermind/trading_read.py`, `src/mastermind/context.py`, `src/mastermind/prompts.py`, `src/mastermind/questions.py`, `tests/test_mastermind_context.py`.

**Interfaces:**
- Consumes: `fact_context._assemble`, the five `build_*_block` builders (B1); `black_scholes.prob_otm_d2(spot, strike, dte, iv, right, r=0.05)` (`dte` in calendar days, `iv` a decimal); `brief_view.views`, `brief_view.thesis` (Task 5); `plan.STANCES`.
- Produces:
  - `fact_context.brief_context(names: Sequence[str], now: datetime) -> FactContext` (BRIEF_BUDGETS `{"BOOK": 3500, "MARKET": 1500, "EVENTS": 2500, "NAMES": 6000, "TRACK": 1500}`, total `get_config().mastermind.facts_max_tokens`; empty when that is 0).
  - `trading_read` (`mode=ro` plain SQL over `get_config().db_url_abs()`, never raising, empty on error): `BlockedLot(action_id, underlying, kind, regime, deterministic, sent, reason)` and `blocked_lots(day) -> list[BlockedLot]` (non-Claude `sizing_actions` of the ET day: every kind except `claude_cut`, `claude_cut_unapplied`, `cc_breakout_floor`); `RepairItem(proposal_id, symbol, kind, detail)` and `open_repairs(day)`; `held_names() -> list[str]` (the newest `portfolio_snapshots` row's position underlyings, upper-cased, no account field read); `last_close(symbol, on_or_before) -> tuple[date, float] | None` and `closes(symbol, since) -> list[tuple[date, float]]` (`price_history`); `stored_iv(symbol) -> float | None` (newest unflagged `iv_history`, as a decimal); `atr14(symbol) -> float | None` (Wilder over the last 60 bars); `regimes() -> dict[str, str]` (the stored regime label per index, from `system_settings` key the regime store uses: read `src/storage/regime_state.py` for the key and JSON shape); `triggers_after(trigger_id) -> list[TriggerView]` (Task 11's table).
  - `questions.Question(key, symbol, level, resolve_on, market_p)`; `questions.build(names, today, *, n, read=trading_read) -> list[Question]` (R-D5: held names first (alphabetical), then the rest; skip a name without a close or a stored IV; `level = round(close * exp(-0.5 * iv * sqrt(5/252)), 2)`; `resolve_on` = the 5th trading session after *today* (`market_hours.is_trading_day`); `market_p = round(prob_otm_d2(close, level, (resolve_on - today).days, iv, "P"), 4)`).
  - `context.BriefInputs(day, plan_day, facts: FactContext, names, blocked: dict[str, BlockedLot], repairs: dict[str, RepairItem], questions: dict[str, Question], regimes, yesterday: list[tuple[str, str]])`; `context.build_inputs(now) -> BriefInputs` (`plan_day` = the next trading session after *now*'s ET date; `names` = held names plus the universe's `would_own` and `actively_wheeling` (`src.common.universe.effective_universe()`), de-duplicated, upper-cased; `BL1..`, `RP1..`, `PQ1..` numbered in id order; `yesterday` = `(falsifier fact id, "fired" | "held" | "unmeasured")` from `brief_view.thesis` and the items of the day's plan against the day's settled close).
  - `prompts.PROMPT_VERSION = "2026-12-b2.1"`, `prompts.build_brief_prompt(inputs) -> str`, `prompts.build_amend_prompt(inputs, flagged: dict[str, str]) -> str`, `prompts.prompt_hash() -> str` (first 12 hex of SHA-256 of `src/mastermind/prompts.py`'s bytes, as `fact_context.prompt_hash` does).
- The prompt (one string; sections in this order, each with its header): the role ("You plan tomorrow's session for a cash-secured put and covered call book. Python decides every order; your plan can only lower how many new puts Python opens on a name, and today it is recorded, not applied."); the five fact blocks and `FACT_RULES`; `=== DETERMINISTIC REGIME ===`; `=== BLOCKED AND TRIMMED LOTS TODAY ===` (`BL#` lines with kind, regime, deterministic and sent contracts); `=== REPAIR PROPOSALS OPEN ===` (`RP#`); `=== QUESTIONS ===` (`PQ#` lines: "P(<SYM> closes at or above <level> on <date>)"; the market's probability is **not** shown, so the answer is Claude's own); `=== YESTERDAY'S FALSIFIERS ===` (booleans only, never yesterday's prose); the rules (stances and what each does to the cap, `add` has no effect and is not graded; every reason a shown id; a falsifier is a shown level id and a direction; no number that is not in a fact; `max_new_lots` an integer; at most 3 thesis falsifiers; no tools, no web); and the JSON schema:

```json
{"thesis": "3-5 sentences", "regime_read": "normal|cautious|stressed|crisis", "would_ease": false,
 "falsifiers": [{"fact": "MK3", "direction": "below"}],
 "names": [{"symbol": "NVDA", "stance": "no_adds", "max_new_lots": 0, "until": "EV2",
            "reasons": ["EV2", "NM5"], "falsifier": {"fact": "NM4", "direction": "below"}, "note": ""}],
 "blocked": [{"ref": "BL1", "pick": "sent", "reasons": ["MK2"]}],
 "repairs": [{"ref": "RP1", "pick": "take", "reasons": ["BK7"]}],
 "probabilities": [{"key": "PQ1", "p": 0.62}],
 "opportunities": ["operator note"], "avoids": ["operator note"]}
```

- [x] **Step 1: Write `tests/test_mastermind_context.py`:** `test_brief_context_uses_the_brief_budgets` (stub builders; the context's tokens ≤ `facts_max_tokens`); `test_blocked_lots_skip_claudes_own_kinds`; `test_held_names_never_read_the_account_field` (`trading_read.py`'s source does not contain `account`); `test_trading_read_opens_read_only` (source contains `mode=ro`, no `INSERT`, `UPDATE `, `DELETE`); `test_the_plan_day_is_the_next_session` (Friday 2026-12-04 17:30 ET → Monday 2026-12-07; 2026-12-24 → 2026-12-28); `test_questions_use_the_market_baseline_and_hide_it` (one name with close 100 and IV 0.40: `level == round(100*exp(-0.5*0.4*sqrt(5/252)),2)`, `0.5 < market_p < 0.75`; the prompt text has no `market_p` value); `test_the_prompt_shows_menus_and_yesterdays_booleans_only` (a stored thesis prose string is absent from the prompt; `BL1`, `RP1`, `PQ1` present); `test_the_prompt_hash_is_the_modules_bytes`.
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces. `context.py` is the only `src/mastermind/` module that imports `src.claude.fact_context`.
- [x] **Step 4: Run** it with `tests/test_fact_context.py tests/test_mastermind_b1_fence.py tests/test_mastermind_b2_fence.py`. Expected: PASS (the B2 import probe now loads the fact layer and still nothing forbidden beyond `TRANSITIVE_ALLOWED`).
- [x] **Step 5: Commit** `feat(mastermind): the brief's inputs, menus and prompt`, with the Progress log row.

### Task 9: The governor, the brief call and the process

**Files:** Create `src/mastermind/governor.py`, `src/mastermind/brief.py`, `scripts/run_mastermind.py`, `tests/test_mastermind_brief.py`.

**Interfaces:**
- Consumes: `cli.run_claude`, `cli.is_usage_limit`, `cli.CliResult` (F14); `context.build_inputs`, `prompts.*` (Task 8); `plan.validate_*` (Task 4); `store.*` (Task 1).
- Produces:
  - `governor.Budget(kind, allowed: bool, cause: str | None)`; `governor.may_run(kind: Literal["brief", "check", "amend"], plan_day, *, intraday: bool, session) -> Budget` (a brief: no `ok` brief run for *plan_day* yet; an amendment: fewer than `amendments_per_day` amendment calls for the day, and fewer than `intraday_amendments_per_day` intraday ones when *intraday*; `allowed=False, cause="budget"` otherwise); `governor.calls_left(...)`.
  - `brief.run_brief(now: datetime) -> int` (the `mm_runs` id): open an `mm_runs` row (`running`), check the budget, build inputs and prompt, refuse a prompt over `prompt_max_tokens` tokens (`oversize`), call `run_claude(prompt, cli_command=cfg.claude.cli_command, model=mm.model, effort=mm.effort, timeout_seconds=mm.timeout_seconds, cwd=cfg.mastermind_workdir(), disallowed_tools=cfg.claude.disallowed_tools, slim=cfg.claude.slim_context, usage_kind="mastermind_brief")`, retry per R-C2, parse the reply (`json.loads` of the text, or of the first `{`..last `}` span; not an object is `parse`), validate every section, and in one `mastermind_session` write the `mm_briefs` row (every call attempt gets its own row with `attempt` 1 or 2; only the stored plan's row has `failed=False`), its items, views (`kind` `blocked` / `repair`, `ref` = the `BL#` / `RP#` id, `ref_id` = the action or proposal id), questions (`mm_probabilities` with `market_p`, `claude_p`), the facts snapshot (`{id: [key, text, values, level]}`) and the `dropped` counts; then close the run `ok` or `missing` with its cause. A missing day stores no item (the deterministic system runs unchanged).
  - `scripts/run_mastermind.py`: `main(argv) -> int` with `--kind {brief,check,amend}` and `--now ISO` (tests only); `setup_logging()`, `init_mastermind_db()`, the `enabled` check (R-C1), dispatch to `brief.run_brief` / `check.run_check` / `amend.run_intraday` (Task 10), one `try/except Exception` around the dispatch that logs and returns 0. Imports `src.mastermind.*` lazily inside `main` after the `enabled` check, so a disabled or idle run loads nothing heavy.
- [x] **Step 1: Write `tests/test_mastermind_brief.py`** with a fake `run_claude` (an async function returning a `CliResult`) and a temp mastermind.db: `test_a_good_reply_stores_the_plan_and_its_stamp` (backend `cli`, model, effort, `prompt_hash`, `context_version`, latency, cost; items stored; views and questions stored; the run `ok`); `test_a_timeout_retries_once_then_records_missing` (two attempts, two `mm_briefs` rows `failed=True`, the run `missing` `timeout`, no item); `test_a_usage_limit_does_not_retry_unless_a_degrade_model_is_set` (one call; with `degrade_model="sonnet"` a second call on `sonnet`, stamped `sonnet`); `test_a_reply_that_is_not_json_is_parse`; `test_an_oversize_prompt_is_never_sent`; `test_a_second_brief_for_the_day_is_budget` (an `ok` run exists: no call, `missing` `budget`); `test_a_friday_brief_serves_monday` (now 2026-12-04 22:30Z: `day == 2026-12-07`); `test_invalid_items_are_dropped_and_counted_and_the_rest_stand`; `test_the_process_is_off_by_default_and_exits_zero` (`main(["--kind", "brief"])` with the shipped config writes no row, returns 0); `test_a_crash_inside_the_run_is_logged_and_exits_zero`; `test_the_runner_never_names_ollama` (source of `brief.py` and `scripts/run_mastermind.py` has no `ollama`).
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces.
- [x] **Step 4: Run** it, `python -m py_compile scripts/run_mastermind.py`, the fence files. Expected: PASS.
- [x] **Step 5: Commit** `feat(mastermind): the brief call, its governor and the one-shot process`, with the Progress log row.

### Task 10: The 08:45 check and the pre-open amendment

**Files:** Create `src/mastermind/check.py`, `src/mastermind/amend.py`, `tests/test_mastermind_check.py`.

**Interfaces:**
- Consumes: `brief_view.plan_items`, `brief_view.thesis` (Task 5); `trading_read.last_close`, `atr14` (Task 8); `src.data.factory.get_intraday_price_provider().get_intraday(symbol, interval="5m", days=1)`; `src.news.store.readonly` + `src.news.store.queries.econ_events_between`; `src.news.playbook.load_playbook().match(title)`; `src.analytics.fundamentals.get_fundamental_stats(symbol).next_earnings`.
- Produces: `check.Flag(symbol: str | None, cause: Literal["falsifier", "print", "earnings", "gap"], detail: str)`; `check.flags(day, now, *, premarket=..., econ=..., earnings=...) -> tuple[list[Flag], list[tuple[str, str]]]` (pure over injected readers: the flags, and every falsifier's `(fact id, "fired" | "held" | "unmeasured")`); `check.run_check(now) -> int` (writes the `mm_checks` row; if any flag and `governor.may_run("amend", day, intraday=False)` allows and now is before `amend_deadline`, runs `amend.run_amendment(now, names, causes, intraday=False)`; past the deadline the run records `late`); `amend.run_amendment(now, names, causes, *, intraday, trigger_ids=()) -> int` (the brief's call path with `prompts.build_amend_prompt`: only the flagged names' items; the reply's items for those names are stored under a new `mm_briefs` row of kind `amend` with `names` and `trigger_ids`; HP letters from Part 2 too); `amend.run_intraday(now) -> int` (reads `trading_read.triggers_after(<the newest consumed trigger id in today's amend rows>)`; none → exit with no row (R-C7: no `mm_runs` row for an idle poll); otherwise one amendment for the union of their names, `intraday=True`).
- A falsifier `below` fires when the pre-market price (else the last close) is below its level; `above` likewise; no price is `unmeasured`. A print is flagged when `|actual - consensus| > entry.tolerance` for a High-impact event released since the previous close (news.db through the read-only engine; a missing news.db flags nothing and the check row says `news unavailable`). The gap: `|premarket / last close - 1| * close > gap_atr * ATR14`.

- [x] **Step 1: Write `tests/test_mastermind_check.py`:** one test per cause with injected readers (`test_a_falsifier_below_its_level_flags_its_name`, `test_a_print_outside_its_playbook_tolerance_flags_every_planned_name`, `test_a_report_before_the_open_flags_the_name`, `test_a_gap_beyond_one_and_a_half_atr_flags_the_name`); `test_no_premarket_price_is_unmeasured_never_fired`; `test_a_flag_after_the_deadline_records_late_and_calls_nothing`; `test_the_amendment_budget_is_shared_with_intraday` (3 calls a day in total, 2 intraday); `test_an_idle_intraday_poll_writes_nothing`; `test_an_amendment_supersedes_only_its_names` (with `plan_view.csp_cap`).
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces.
- [x] **Step 4: Run** it and the fence files. Expected: PASS.
- [x] **Step 5: Commit** `feat(mastermind): the 08:45 deterministic check and amendments`, with the Progress log row.

### Task 11: Intraday triggers and the 20-minute pause

**Files:** Modify `src/storage/models.py` (append `MastermindTriggerRow`), `src/notify/approval_service.py` (a step `1a'''''` after the bridge hedge cycle at `:2295-2303`), `src/notify/sender.py` (the pause, inside the per-candidate block of Task 6, right after `item = plan_map.get(name)`; import `from src.storage import claude_rungs, mastermind_triggers, plan_caps`), `src/storage/plan_caps.py` (`why="paused"`). Create `src/storage/mastermind_triggers.py`, `tests/test_mastermind_triggers.py`.

**Interfaces:**
- Produces: `MastermindTriggerRow` (`mastermind_triggers`: `id`, `created_at` naive UTC, `day` ET date, `kind` `regime | breaker | index_shock | name_move`, `names` JSON list, `detail` text; unique (`kind`, `key`, `day`) with `key` the sorted names joined by commas); `mastermind_triggers.record(kind, names, detail, *, now=None) -> int | None` (`None` for a duplicate); `mastermind_triggers.recent(symbol, since) -> datetime | None` (the newest trigger naming *symbol*, or any market-wide `regime` / `breaker` / `index_shock` row, at or after *since*); `mastermind_triggers.detect(now) -> list[int]` (R-C6, deterministic, never raising: `regime` compares each index's stored label (`regime_state.load_regime_state()`) with the labels this function stored in `system_settings` key `mastermind_trigger_regimes` at its first call of the ET day, and records a change once; `breaker` reads `is_halted()` with `get_halt_source() == "breaker"` and `slow_breaker.is_tripped()`; `index_shock` and `name_move` read the last 5-minute bar of `get_intraday_price_provider().get_intraday(symbol, interval="5m", days=1)` against the prior settled close in `price_history`, and ATR14 (Wilder over 60 bars) computed in this module; held names come from the newest portfolio snapshot's positions (underlyings only). It may not import `src.mastermind`; it is on `tests/test_regime_fence.py`'s deterministic list).
- The pause (R-C8), in `_auto_queue_candidates` after the plan lookup and before `_plan_claude_cut`, only when `plan_applied`:

```python
            if plan_applied and item is not None:
                since = datetime.now(UTC) - timedelta(minutes=get_config().mastermind.pause_minutes)
                hit = mastermind_triggers.recent(name, since)
                if hit is not None and not plan_view.amended_since(name, hit):
                    plan_caps.record(  # the availability log says why the lot waited
                        plan_caps.PlanCapRecord(
                            day=date.fromisoformat(cut_day.day), phase="queue",
                            candidate_id=candidate.candidate_id, underlying=name,
                            deterministic=candidate.contracts, plan_stance=item.stance,
                            plan_cap=item.cap, plan_room=None, brief_id=item.brief_id,
                            review_backend=None, review_cut=candidate.contracts,
                            with_plan=candidate.contracts, applied=False, why="paused",
                        ),
                        s,
                    )
                    continue
```

  (`with_plan == deterministic` keeps `plan_caps.attribution` at zero for a pause row; the next cycle after 20 minutes queues it on the deterministic answer.)

- [x] **Step 1: Write `tests/test_mastermind_triggers.py`:** `test_each_kind_is_recorded_once_a_day`; `test_detect_reads_regime_changes_against_the_mornings_labels`; `test_an_index_down_two_percent_is_a_shock` (an injected provider); `test_a_held_name_two_atr_from_its_close_is_a_name_move`; `test_no_intraday_price_records_nothing`; `test_the_pause_exists_only_while_the_plan_input_applies` (the `tests/test_plan_input.py` harness: with `plan=False` a trigger changes nothing; with `plan=True` the lot is not queued, a `paused` row is written, and a CLI amendment naming the name after the trigger ends the pause); `test_the_pause_lasts_at_most_twenty_minutes`; `test_the_loop_step_never_raises` (a provider that raises).
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces; the loop step is

```python
            # 1a'''''. Mastermind triggers (B2, spec §9.1): regime change, breaker, index shock, a held
            #     name's 2-ATR move, recorded for the one-shot amendment the launcher spawns. Nothing
            #     on the order path waits for it.
            try:
                from src.storage.mastermind_triggers import detect

                await asyncio.to_thread(detect, datetime.now(UTC))
            except Exception:
                logger.exception("Intraday loop: Mastermind triggers failed")
```

- [x] **Step 4: Run** it, `tests/test_plan_input.py`, the fence files. Expected: PASS.
- [x] **Step 5: Commit** `feat: Mastermind triggers in the trading DB and the 20-minute pause (inert at R0)`, with the Progress log row.

### Task 12: The launcher

**Files:** Modify `scripts/start.py` (constants after `:104-107`; `_find_stale_pids` patterns `:190-194`; new functions after `_start_eod` `:407-416`; the parser `:419-433`; `main` `:440-556`), `ibkr` (the `logs` usage lines `:26`, `:66`: add `mastermind`). Create `tests/test_launcher_mastermind.py`.

**Interfaces:**
- Produces: `MASTERMIND_LABEL = "mastermind"`, `MASTERMIND_MODULE = "scripts.run_mastermind"`, `MASTERMIND_LOG = PROJECT_ROOT / "logs" / "mastermind.log"`, `MASTERMIND_STATE_FILE = PROJECT_ROOT / "data" / "mastermind_scheduler_state.json"`; `_read_mastermind_state() -> dict[str, date]`, `_write_mastermind_state(state)`; `_mastermind_due(now_et: datetime, state: dict[str, date], last_amend_poll: float | None, now_monotonic: float, mcfg) -> str | None` (pure: `"brief"` at or after `brief_time` on a trading day not yet fired, then `"check"` likewise at `check_time`, then `"amend"` when `intraday_from <= now < intraday_until` on a trading day and `trigger_poll_minutes` have passed since the last poll; `None` when `mcfg.enabled` is false); `_mastermind_tick(proc, start_time, state, last_poll, *, now_et, now_monotonic, mcfg, start_fn=None) -> tuple[proc, start_time, state, last_poll]` (supervises a running run with `_supervise_eod`'s logic and `run_timeout_minutes`; spawns at most one; a `brief` or `check` slot is marked used when spawned, so a kill or a restart never fires it twice that day); `_start_mastermind(kind) -> subprocess.Popen` (`[PYTHON, "-m", MASTERMIND_MODULE, "--kind", kind]`, logs to `MASTERMIND_LOG`); `--no-mastermind`.
- [x] **Step 1: Write `tests/test_launcher_mastermind.py`** (pure functions, fake procs, as the existing EOD launcher tests do; find them with `grep -ln "_eod_tick" tests/`): `test_nothing_is_due_while_disabled`; `test_the_brief_fires_once_after_its_time_on_a_trading_day`; `test_a_restart_after_the_brief_fires_nothing` (the state file holds today's brief); `test_the_check_fires_once_at_its_time`; `test_amend_polls_every_five_minutes_inside_the_window_only`; `test_one_run_at_a_time`; `test_a_hung_run_is_killed_and_the_slot_stays_used`; `test_a_holiday_fires_nothing` (2026-12-25); `test_the_stale_process_scan_knows_the_module`.
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement**; in `main`'s loop, after the EOD tick: `if not args.no_mastermind: mm_proc, mm_start, mm_state, mm_poll = _mastermind_tick(...)` with `mcfg = get_config().mastermind` read once at start; `_stop_all` terminates a live Mastermind run as it does the EOD.
- [x] **Step 4: Run** it, the existing launcher tests, `python -m py_compile scripts/start.py`. Expected: PASS.
- [x] **Step 5: Commit** `feat(launcher): schedule the Mastermind's brief, check and amendment polls`, with the Progress log row.

## Section D: The reviewer sees the plan; the records (Tasks 13-16) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section C's exit gate passed and the operator answered the stop.
2. `grep -n "^def review_candidates_call" src/claude/runner.py` prints `:313`; `grep -n "review_outcomes.record(review_call" src/orchestrator/scan.py` prints `:2131`; `grep -n "^_CLAUDE_KINDS" src/claude/eval/episodes.py` prints `:80`; `grep -n "^KINDS" src/claude/eval/episode_report.py` prints `:34`.

**Reads:** spec §10.5, §11.1-11.4, §7, §16.0 (D1, D9, D16, D17); this plan's R-D1 to R-D6, F5, F6, F8; B1's pre-registration `docs/runs/run-2/preregistration-mastermind-b1.md` (its fourteen sections are the template); `src/claude/eval/episodes.py`; `src/claude/eval/episode_report.py`; `src/claude/runner.py:180-410`; `src/orchestrator/scan.py:2070-2160`; `src/claude/prompts/strategist.py:20-30, 452-470`; `src/storage/review_outcomes.py`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_plan_context.py tests/test_episodes.py tests/test_episodes_b2.py tests/test_probability_guardrail.py tests/test_episode_report.py tests/test_episode_report_b2.py tests/test_api_claude_b1.py tests/test_strategist*.py tests/test_scan*.py` green; the pre-registration file exists and the operator has read it (the stop after this section: after `mastermind.enabled: true` it is fixed).

### Task 13: The PLAN block in the candidate review, and the holdout

**Files:** Create `src/claude/plan_context.py`, `tests/test_plan_context.py`. Modify `src/claude/runner.py` (`ReviewCall` `:190-206`: `plan_shown: bool | None = None`, `plan_brief_id: int | None = None`; `review_candidates_call` `:313`: a `plan_block: PlanBlock | None = None` parameter passed to the CLI prompt only), `src/claude/prompts/strategist.py` (`build_prompt(..., plan_block: str | None = None)`, placed after the fact blocks; `PROMPT_VERSION` bumped to `"2026-12-b2.1"`), `src/orchestrator/scan.py` (`_build_review_context` builds the plan block; the hash `:2092` gains `plan_version=plan.key`; the call `:2118` passes it), `src/storage/models.py` (`ReviewOutcomeRow`: `plan_shown: Mapped[bool | None]`, `plan_brief_id: Mapped[int | None]`), `src/storage/db.py` (`_ADDED_COLUMNS["review_outcomes"] = {"plan_shown": "BOOLEAN", "plan_brief_id": "INTEGER"}`), `src/storage/review_outcomes.py` (`record` writes both from the call).

**Interfaces:**
- Consumes: `brief_view.plan_items`, `brief_view.thesis`, `brief_view.day_state` (Task 5).
- Produces: `plan_context.PlanBlock(text: str, shown: bool | None, brief_id: int | None, key: str)`; `plan_context.holdout(run_id: str, pct: int) -> bool` (`int(hashlib.sha256(run_id.encode()).hexdigest()[:8], 16) % 100 < pct`); `plan_context.build(names, now, run_id) -> PlanBlock` (no CLI plan today: `PlanBlock("", None, None, "none")`; held out: `PlanBlock("", False, id, f"held:{id}")`; else the block and `True`). The block's header: `=== PLAN (written by a language model at <HH:MMZ>; context for you, not a Python fact; Python applies none of it today) ===`, then the thesis, then one line per reviewed name with an item: `<SYM>: <stance>, up to <n> new lots, until <date|EV#>; falsifier <fact text> <direction>`. The reasons' ids are not shown (they are the brief's ids, not this prompt's).
- [x] **Step 1: Write `tests/test_plan_context.py`:** `test_the_holdout_is_a_quarter_of_scans_by_run_id` (over 4,000 synthetic ids the shown share is within 0.25 ± 0.03, and one id always gives the same answer); `test_no_plan_reads_none_and_shows_nothing`; `test_the_block_is_labelled_llm_prose`; `test_only_reviewed_names_are_listed`; `test_ollama_gets_no_plan_block` (the runner's local path receives no `plan_block`); `test_a_new_plan_breaks_review_reuse` (two plan keys give two `_candidates_review_hash` values); `test_the_outcome_row_records_shown_and_the_brief`.
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces.
- [x] **Step 4: Run** it with `tests/test_strategist*.py tests/test_scan*.py tests/test_review_outcomes.py tests/test_fact_context.py` and the fence files. Expected: PASS.
- [x] **Step 5: Commit** `feat(claude): the plan in the candidate review, with a 25% plan-blind holdout`, with the Progress log row.

### Task 14: The new episodes: `plan`, and Claude's views on blocked lots and repair proposals

**Files:** Modify `src/claude/eval/episodes.py` (`_CLAUDE_KINDS` `:80`; the steps tuple `:156-161`: add `("plan", _record_plans)`; `_resolve_one` `:864-876`: `plan` resolves as `entry`; `_to_episode` `:939-968`: kind `plan` becomes `Episode` kind `entry`; a new `attach_views(today) -> int` called by `record_episodes` after the steps), `src/orchestrator/eod_report.py` (nothing: `record_episodes` is already called). Create `tests/test_episodes_b2.py`.

**Interfaces:**
- Consumes: `PlanCapRecordRow` (Task 6); `brief_view.views`, `brief_view.brief_for_views`, `brief_view.day_state`, `brief_view.runs` (Task 5).
- Produces: `PREREG_B2 = "b2-v1"` in `episodes.py`; `_record_plans(s, day, ctx)`; `attach_views(today: date) -> int`.
- `plan` (R-D2): one per `plan_cap_records` `queue` row of the day whose candidate has an `entry` episode that day; key `plan:<candidate_id>:<day>`; `inputs` = the entry episode's `inputs` plus `plan_room` and `brief_id`; `baseline = str(B)`; `claude_pick = str(min(B, plan_room))` when the row's `plan_state == "plan"` (`str(B)` when `plan_room` is null: an `add`), else `None` with `missing_cause` = `brief_view.day_state(day)[1]`; `window` = the brief's stamp (`brief_view` by `brief_id`) plus `prereg_version: PREREG_B2`; `applied = row.applied`.
- `attach_views` (R-D3, R-D4): for every `blocked` and `repair` episode with `claude_pick IS NULL` and `missing_cause = 'not_asked'` whose `day` is before *today*: the views of `brief_view.views(day, kind)`; a view whose `ref_id` matches the episode's `inputs["action_id"]` / `inputs["proposal_id"]` sets `claude_pick` (its `pick`), clears `missing_cause`, sets `window` to the brief's stamp with `prereg_version: PREREG_B2`; a brief exists but has no view for it: `missing_cause = "omitted"`; no brief for that day: the run's cause, or `no_plan`. Idempotent.
- [x] **Step 1: Write `tests/test_episodes_b2.py`:** `test_a_plan_episode_picks_the_plan_alone` (B 10, room 3: pick `"3"`; the review's cut is not in it); `test_an_add_item_picks_the_full_size`; `test_a_day_without_a_plan_is_missing_with_its_cause`; `test_plan_episodes_resolve_like_entries` (the same menu values as the entry); `test_views_attach_the_next_day_and_never_twice`; `test_an_omitted_lot_is_missing_omitted`; `test_a_view_never_attaches_to_its_own_day_before_the_brief`; `test_load_all_reads_plan_as_an_entry_episode`.
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement** to the Interfaces.
- [x] **Step 4: Run** it with `tests/test_episodes.py tests/test_episode_stats.py tests/test_mastermind_b1_fence.py`. Expected: PASS.
- [x] **Step 5: Commit** `feat(eval): plan episodes and Claude's views on blocked lots and repair proposals`, with the Progress log row.

### Task 15: The probability guardrail's resolution and report

**Files:** Modify `src/mastermind/brief.py` (`run_brief` resolves due questions first), `src/mastermind/questions.py` (`resolve`). Create `scripts/probability_report.py`, `tests/test_probability_guardrail.py`.

**Interfaces:**
- Produces: `questions.resolve(today: date, *, read=trading_read) -> int` (every `mm_probabilities` row with `resolve_on <= today` and no outcome: `outcome = int(close_on(resolve_on) >= level)` from the settled close; no close yet leaves it; writes through `mastermind_session`); `questions.report(rows) -> dict` (pure: `n`, `brier_claude`, `brier_market`, `skill = 1 - brier_claude / brier_market` (None when `brier_market == 0`), `resolution` (the Murphy decomposition's resolution term over 5 equal-width buckets), `buckets` (each: range, n, mean p, hit rate)); `scripts/probability_report.py` (`--since DATE`; prints the report; reads through `brief_view.questions`; writes nothing).
- [x] **Step 1: Write `tests/test_probability_guardrail.py`:** `test_resolution_uses_the_settled_close_at_the_date`; `test_an_unsettled_question_waits`; `test_brier_and_skill_against_the_market` (four rows with known values); `test_a_copy_of_the_market_scores_zero_skill`; `test_nothing_on_the_trading_path_names_the_guardrail` (no file under `src/engine`, `src/execution`, `src/strategies`, `src/notify` contains `mm_probabilities` or `probability_report`).
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement**; `run_brief` calls `questions.resolve(today)` inside its own `try` before the budget check (a resolution failure never stops a brief).
- [x] **Step 4: Run** it, `python -m py_compile scripts/probability_report.py`. Expected: PASS.
- [x] **Step 5: Commit** `feat(mastermind): resolve and report the probability guardrail (never a criterion)`, with the Progress log row.

### Task 16: The levers' reports and the pre-registration

**Files:** Modify `src/claude/eval/episode_report.py` (`KINDS` `:34`; `build_report` `:103-166`), `scripts/episode_report.py` (the `--lever` choices from `KINDS`), `src/api/routers/claude_context.py` (`_EPISODE_LEVERS` `:365`), `tests/test_mastermind_b1_fence.py` (`test_the_prereg_versions_agree`: also `episodes.PREREG_B2 == claude_rungs.LEVERS["plan_cap"].prereg == "b2-v1"` and the b2 file exists). Create `docs/runs/run-2/preregistration-mastermind-b2.md`, `tests/test_episode_report_b2.py`.

**Interfaces:**
- Produces: `KINDS = {"cut": "entry", "exits": "roll", "plan_cap": "plan", "ease": "blocked", "repair": "repair"}`; `PREREG_BY_LEVER = {"cut": "b1-v1", "exits": "b1-v1", "plan_cap": "b2-v1", "ease": "b2-v1", "repair": "b2-v1"}`; `build_report` writes `"prereg_version": PREREG_BY_LEVER[lever]`; for `plan_cap` the bars add `sessions_ge_60` (distinct ET days with a `queue` row of `plan_cap_records` in the period), `binds_where_review_did_not_or_holdout` (a `queue` row with `with_plan < review_cut` and `review_backend` null or `review_cut == deterministic`, **or** a holdout reading: among candidates with a plan item, the share the review cut when the plan was shown exceeds the share when held out by at least 10 points over ≥ 20 of each), `claim_audit_4_weeks` (`claim_audits.consecutive_passes() >= 4`), and the report carries the availability counts (`queue` rows by `plan_state`, rows where the plan would bind, of those with no CLI review); `ease` and `repair` reports carry `"grant": "never (D9)"` / `"tap-only (P10)"` and `bars_met: false` always.
- [x] **Step 1: Write `tests/test_episode_report_b2.py`:** `test_plan_cap_reports_under_b2_v1`; `test_the_plan_cap_bars_need_sixty_sessions_and_availability_or_holdout`; `test_the_claim_audit_bar_reads_the_audit_record`; `test_ease_and_repair_can_never_meet_their_bars`; `test_the_api_lever_list_equals_kinds`.
- [x] **Step 2: Run** it. Expected: FAIL.
- [x] **Step 3: Implement**, then **write `docs/runs/run-2/preregistration-mastermind-b2.md`** (version `b2-v1`), B1's fourteen sections in order with B2's values, each stated once: 1 Status (committed before the first brief can run; the window opens when the operator sets `mastermind.enabled: true`; a change is a new version file); 2 What is measured (`plan_cap` on `plan` episodes; `ease` on `blocked`; `repair` on `repair`; the guardrail; HP in section 15); 3 The mandate (as b1-v1); 4 The lever metric (b1-v1's R-F4, unchanged); 5 Valuation (b1-v1's, unchanged; `plan` values as `entry`); 6 Baselines and controls (as `entry`: baseline, matched placebo, `same_bet_halve`, always-skip); 7 Clustering (ET day, 2,000 resamples, seed 20261120); 8 Sample and coverage (≥ 100 scored `plan` episodes in one window, ≥ 60 sessions, the two legs); 9 Bars by class (`plan_cap` reducing: §5.1's R1 row as R-D6 states it, then the operator's judgment); 10 Promotion (R-B5: P7 gate, a signed b2-v1 report, `claude_cut.apply_live` in live; `paper_skip_promotion_gate` never applies); 11 Demotion (b1-v1's rules apply to `plan_cap`; demoting `cut` stops it); 12 Windows (the brief's model, effort, prompt hash, context version, `b2-v1`; the reviewer's window is separate); 13 Missing data (R-F6 plus R-C3's causes, by cause); 14 The holdout and the claim audit (R-D1's rule and the 10-point anchoring reading; the audit's 4 weeks); 15 **HP** (left as "filled by Task 24 before HP's first send", with §11.12's list as its outline).
- [x] **Step 4: Run** the new tests, `tests/test_episode_report.py`, `tests/test_api_claude_b1.py`, the B1 fence file. Expected: PASS.
- [x] **Step 5: Commit** `docs(run-2): pre-register the Mastermind B2 records (b2-v1); the plan_cap, ease and repair reports`, with the Progress log row.

## Section E: The web page (Tasks 17-18) · model: sonnet (effort high; Task 18 with da-vinci)

**Entry checks.** Section D's exit gate passed and the operator answered the stop (including the pre-registration read). The web baseline in a scratch copy (rsync `web/` without `.next`, `node_modules` symlinked): `npx vitest run` green; record the counts.

**Reads:** R-E1; `src/api/routers/claude_context.py`; `src/api/models/claude_context.py`; `web/features/claude-context/*`; `web/DESIGN.md`; `docs/web/api.md`.

**Exit gate.** G1-G4 with the web checks; `python -m pytest -q tests/test_api_claude*.py tests/test_web_fence.py tests/test_openapi_current.py` green.

### Task 17: `GET /claude/plan`

**Files:** Modify `src/api/routers/claude_context.py`, `src/api/models/claude_context.py`, `docs/web/openapi.json` (regenerated with the command B1 Task 27 used), `docs/web/api.md`. Create `tests/test_api_claude_plan.py`.

**Interfaces:** `GET /claude/plan` → `{"day": date, "state": "plan" | "missing", "cause": str | None, "brief": {model, effort, prompt_version, created_at, latency_ms, cost_usd} | None, "thesis": str | None, "regime_read": str | None, "would_ease": bool | None, "items": [{symbol, stance, max_new_lots, until, falsifier}], "check": {flags, falsifiers, unmeasured} | None, "days": [{day, state, cause}] (20), "availability": {sessions, rows, would_bind, would_bind_without_review}, "hp": null}` (Part 2 fills `hp`). Read through `brief_view` and a read-only query of `plan_cap_records`; the API writes nothing.
- [x] **Step 1: Tests:** `test_the_route_reads_without_a_mastermind_db` (state `missing`, cause `no_plan`, no 500); `test_the_route_shows_todays_items_and_the_check`; `test_the_api_still_writes_one_table` (the existing fence passes).
- [x] **Step 2: Run** red, **Step 3** implement, **Step 4** run green with `tests/test_openapi_current.py`.
- [x] **Step 5: Commit** `feat(api): GET /claude/plan, read-only`, with the Progress log row.

### Task 18: The "Today's plan" card (da-vinci)

**Files:** `web/features/claude-context/` (a `PlanCard` with its hook and test), `web/lib/api-types.ts` (regenerated: `npx openapi-typescript ../docs/web/openapi.json -o lib/api-types.ts`, the only command run inside `web/`), `web/DESIGN.md` (the surface bullet and Decision Log), `web/CLAUDE.md` (layout).

- [x] **Step 1:** Invoke `da-vinci`; read `web/DESIGN.md`; this extends an existing surface (no workshop, no new route).
- [x] **Step 2:** Tests first in the scratch copy: the card shows the day's state and cause, each item's stance in words ("no new puts", "hold: up to 2 new lots", "add: recorded, no effect"), the check's flags, the availability counts, the missing-day strip; an absent figure is a hatched n/a, never 0; the header says the plan is record-only.
- [x] **Step 3:** Implement; run `npx vitest run`, `npx tsc --noEmit`, `ESLINT_USE_FLAT_CONFIG=false npx eslint .` in the scratch copy; da-vinci's lint on the changed files.
- [x] **Step 4: Commit** `feat(web): today's plan on /more/claude (record-only)`, with the Progress log row.

## Section F: Part 1 docs, review and merge (Task 19) · model: sonnet (effort high); then the opus review and a sonnet fix pass

**Entry checks.** Section E's exit gate passed and the operator answered the stop.

**Reads:** CLAUDE.md's doc-update table; `git diff --stat main..HEAD`.

### Task 19: The Part 1 doc sweep

**Files:** `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `CLAUDE.md`, `README.md` (only the layout table: `src/mastermind/` is a new top-level `src/` package, so check whether the table lists `src/` packages; it lists top-level directories only, so it changes only if it does), `How the scan works.md` (unchanged: no `market_data.*` key changes), this plan's Progress log.

- [x] **Step 1: ARCHITECTURE.md.** The folder guide: `src/mastermind/` (every module of Tasks 1-15), `src/common/plan_view.py`, `brief_view.py`, `src/storage/plan_caps.py`, `mastermind_triggers.py`, `src/claude/plan_context.py`, `scripts/run_mastermind.py`, `scripts/probability_report.py`; `src/storage/`: `PlanCapRecordRow`, `MastermindTriggerRow`, the two `ReviewOutcomeRow` columns; `src/common/`: `TradeCandidate.plan_input`; a new "The Mastermind (B2)" section: the process and its schedule, `data/mastermind.db` and its eight tables, the views, the plan input at queue and send time with R0 shipped, the holdout, the episodes; the config section: `mastermind:`; the process/clientId model: the Mastermind holds no IBKR connection and no clientId.
- [x] **Step 2: SETUP.md.** The scripts table (`scripts.run_mastermind` (scheduled by the launcher; never by hand on the live DB), `scripts.probability_report`); a new §23 "The Mastermind (B2): the brief, record-only": what it does, `mastermind.enabled` and the claim-audit condition for turning it on, the schedule and `./ibkr logs mastermind`, the plan input at R0 and what promotion would take (a signed b2-v1 `plan_cap` report: `python -m scripts.episode_report --lever plan_cap`, then `python -m scripts.claude_rungs sign-off` / `promote`), the pause (only once promoted), reading the "Today's plan" card; troubleshooting rows ("no brief today: `mm_runs` says why: `python -m scripts.probability_report` / the card's missing strip").
- [x] **Step 3: STATUS.md.** Built: Part 1's list. Deferred: Part 2 (gated: HP, C1) and B3 (C2-C4, Track D, the L1 promotion). Known limitations: the brief's cost and latency at its context are unmeasured until it runs (Operator to-do 8); the pre-market price comes from yfinance; the holdout's anchoring reading needs ≥ 20 candidates each way; the guardrail is cut at Phase 4 if no lever reads it.
- [x] **Step 4: CLAUDE.md (Part 1 only).** The doc table: `docs/runs/run-2/preregistration-mastermind-b2.md`; the analytics-tiers section: `src/mastermind/` (enrichment, its own DB, the import rules of the Global Constraints), `plan_view` / `brief_view` and who may import each, the fence file; the `claude_cut` exception: "its second input, the Mastermind plan's cap (`min(det, review_cut, plan_cap)`, CLI-written plans only, read through `src/common/plan_view.py` at queue time and again at send time), applies only while both the `cut` and the `plan_cap` rungs read above R0; `plan_cap` ships at R0, so today the plan input is recorded (`plan_cap_records`), never applied". The doc-update table gains a row: "New module under `src/mastermind/` or a new key under `mastermind:` → ARCHITECTURE.md Mastermind section · SETUP.md §23 · CLAUDE.md fence paragraph". **The hard lines do not land here** (they land with Part 2, Task 25, D10: "when Phase 3 lands").
- [x] **Step 5: Run** G1-G4 and `git diff --stat main..HEAD`. Expected: green.
- [x] **Step 6: Commit** `docs: Mastermind B2 Part 1, the brief record-only`.

**After Task 19 (orchestrator).** Spawn the **opus** whole-branch reviewer at **high** effort with superpowers:requesting-code-review over `main..feat/mastermind-b2`, pointing it at this plan's Review Focus and Global Constraints; confirm each finding in the code; one **sonnet** fix pass (high) for the confirmed ones, one commit, its Progress log row. **Ask the operator before the merge.** On yes, from the main checkout: `git merge --ff-only feat/mastermind-b2`, then Operator to-dos 1-3.

# Part 2 (gated: C1 and HP)

## Section G: The hedge roles: C1 and HP (Tasks 20-24) · model: sonnet (effort xhigh)

**Entry checks (gates: any one failing stops Part 2 and is reported, not fixed).**
1. Part 1 is merged and running: Section F's merge row is filled and every daemon's start time is after the merge commit.
2. **The instrument gate (R-G3).** In the trading DB (`mode=ro`): over the last 20 `session_date`s with any `hedge_quotes` row, at least 15 have an `is_default = 1` row with a non-null `mid` for HP's instrument (`hedge.hp.instrument`, XND; or the `hedge_instrument` switch's XND/QQQ). `python -m scripts.hedge_capture_report --funnel` names no unexplained empty stage for it. Record the count in the entry row.
3. The operator has ruled to start Part 2 (HP is the operator's own grant, OR10; this is a confirmation, not a new ruling).
4. Not a gate for the section (HP's application waits for it in code): the P7 gate's state is recorded in the entry row (`python -m scripts.envelope gate`).
5. `grep -n "^def validate_hedge" src/engine/risk_engine.py` and `grep -n "^class HedgeContext" src/common/schemas.py` match F11 (or their post-merge equivalents: record them).

**Reads:** CLAUDE.md (the hedge fence; the core invariant's exceptions); spec §3 lines 9-12, §4 (the premium-cost rule), §10.6, §10.7, §11.3 revision 4, §11.11, §11.12, §16.3 (H13, H14), §16.4 (D29); envelope spec §3.10; this plan's R-G1 to R-G9, F11-F15; `src/hedge/*.py`; `src/common/hedge_view.py`; `src/engine/risk_engine.py:1170-1352`; `tests/test_validate_hedge.py`; `tests/test_hedge_fence.py`; `src/storage/stabilisation.py:198-243`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_hp_state.py tests/test_hp_menu.py tests/test_hp_capture.py tests/test_mastermind_hp_letter.py tests/test_validate_hedge.py tests/test_validate_hedge_hp.py tests/test_hp_cycle.py tests/test_hp_record.py tests/test_hedge*.py` green; `python -m py_compile scripts/hp.py scripts/hp_report.py` ok.

### Task 20: HP's state, its units and the hedge book's split

**Files:** Create `src/storage/hp_state.py`, `scripts/hp.py`, `tests/test_hp_state.py`. Modify `src/common/hedge_view.py` (`open_hedges` `:202`, `spend` `:236`: the `source` parameter; `_open` keys rows by `hedge_id`'s prefix), `src/hedge/manager.py` (`:352, 429, 511, 515, 555`: `source="bridge"`), `src/hedge/context.py` (`:145, 160`: the bridge's budget reads `source="bridge"`; `held_contracts` reads `"all"`), `src/hedge/store.py` (append `HedgeHpMenuRow` and `HedgeHpDecisionRow` writers; the classes go in `src/storage/models.py`), `src/common/config.py` (`HedgeHpCfg` before `class HedgeCfg` `:3045`; `"hp"` in `HedgeCfg.KEYS`; `hp: HedgeHpCfg = Field(default_factory=HedgeHpCfg)` after `t_minus_close_sessions` `:3093`), `config/examples/risk_limits.yaml` (a `hedge.hp:` block, every key commented, `enabled: false`), `tests/test_hedge_fence.py` (`test_only_src_hedge_writes_hedge_rows`: the two new row classes).

**Interfaces:**
- Produces: `HedgeHpCfg` (code below); `hedge_view.is_hp(hedge_id) -> bool` (`hedge_id.startswith("hp")`); `open_hedges(*, source: Literal["all", "bridge", "hp"] = "all")`, `spend(*, source=...)`; `hp_state.HpState(started_on: date | None, record_only: bool, reason: str, set_at: datetime | None)`, `hp_state.get() -> HpState` (unstored or unreadable: never started, record-only), `start(today)`, `set_record_only(reason)`, `reset()`, `banked_units(...)` (code below), `unit_usd(cfg, boundary_nlv) -> float`; `HedgeHpMenuRow` (`hedge_hp_menus`: `id`, `created_at`, `session_date`, `send_day`, `instrument`, `spot`, `unit_usd`, `items` JSON (each: `letter`, `item_key`, `kind`, `expiry`, `dte`, `legs` [{`action`, `con_id`, `strike`, `bid`, `ask`, `delta`, `iv`}], `debit`, `contracts`, `cost`, `payoff_per_dollar`)); `HedgeHpDecisionRow` (`hedge_hp_decisions`: `id`, `created_at`, `session_date`, `menu_id`, `letter`, `status` `sent | shadow | no_buy | refused | error`, `reasons` JSON, `hedge_id`, `order_id`, `contracts`, `debit`, `unit_usd`, `vix_close`); `scripts/hp.py` (`show`, `start --yes`, `reset --yes`, `stop --yes`; `stop` sets record-only with reason "operator").
- `HedgeHpCfg` (prototyped; with `year_buys_max`):

```python
class HedgeHpCfg(_KeyedCfg):
    """Claude's paper put budget, HP (Mastermind spec §10.7, H13, H14, D29; Mastermind B2 Task 22).

    Fixed terms the operator sets (hard line 10): one ``unit_pct_nlv0`` unit of NLV0 (the Run 2
    boundary's NLV unless ``nlv0_usd`` is set), accruing one per ``accrual_days`` from
    ``python -m scripts.hp start``, at most ``bank_max`` banked, at most ``open_units_max`` units
    open at cost, at most ``session_buys_max`` buy a session. Python's menu on ``instrument``:
    the ``tenors`` (days to expiry on the send day) x the ``delta_bands`` x {outright, vertical at
    least ``vertical_min_width_pct`` of spot wide}, each item on the menu only when one unit buys a
    whole contract; floors ``dte_floor``, ``long_delta[0]`` and ``quote_max_spread_pct``. Python
    sends in ``send_window_et`` the next session (within ``amend_send_minutes`` of an amendment),
    sells at ``exit_dte`` days left, and drops HP to record-only on ``breaker_loss_units`` units
    lost since the start or ``breaker_trail_units`` behind the schedule over
    ``breaker_trail_months``. ``validate_hedge`` refuses every ``hedge:claude:`` order in live and
    while the P7 gate is shut. ``enabled`` false (shipped) builds no menu and sends nothing."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "enabled",
        "instrument",
        "nlv0_usd",
        "unit_pct_nlv0",
        "accrual_days",
        "bank_max",
        "open_units_max",
        "session_buys_max",
        "year_buys_max",
        "tenors",
        "delta_bands",
        "dte_floor",
        "long_delta",
        "quote_max_spread_pct",
        "vertical_min_width_pct",
        "send_window_et",
        "amend_send_minutes",
        "exit_dte",
        "breaker_loss_units",
        "breaker_trail_units",
        "breaker_trail_months",
    )

    enabled: bool = False
    instrument: str = "XND"
    nlv0_usd: float | None = Field(default=None, gt=0)
    unit_pct_nlv0: float = Field(default=0.1, gt=0, le=0.5)
    accrual_days: int = Field(default=30, ge=1)
    bank_max: int = Field(default=3, ge=1, le=3)
    open_units_max: int = Field(default=3, ge=1, le=3)
    session_buys_max: int = Field(default=1, ge=1, le=1)
    year_buys_max: int = Field(default=12, ge=1, le=12)  # buys in any 365 days (1.2% of NLV0)
    tenors: list[tuple[int, int]] = Field(default_factory=lambda: [(30, 45), (60, 90)])
    delta_bands: list[tuple[float, float]] = Field(
        default_factory=lambda: [(0.25, 0.35), (0.15, 0.20)]
    )
    dte_floor: int = Field(default=30, ge=30)
    long_delta: tuple[float, float] = (0.10, 0.35)
    quote_max_spread_pct: float = Field(default=10.0, gt=0, le=10.0)
    vertical_min_width_pct: float = Field(default=10.0, ge=10.0)
    send_window_et: tuple[str, str] = ("10:00", "10:30")
    amend_send_minutes: int = Field(default=30, ge=1)
    exit_dte: int = Field(default=21, ge=1)
    breaker_loss_units: float = Field(default=6.0, gt=0)
    breaker_trail_units: float = Field(default=4.0, gt=0)
    breaker_trail_months: int = Field(default=6, ge=1)

    @field_validator("instrument")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()
```

- `banked_units` (prototyped), in `src/storage/hp_state.py`:

```python
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta


def banked_units(
    started_on: date,
    today: date,
    buys: Iterable[date],
    *,
    accrual_days: int = 30,
    bank_max: int = 3,
) -> int:
    """Units banked on *today*: one on *started_on* and one more every *accrual_days* after it,
    never more than *bank_max* held (an accrual that would pass the cap is lost: the point is
    *when*, not a schedule in disguise), less one per buy on or before *today* (a buy spends the
    oldest unit). Buys before *started_on* are ignored. Never negative."""
    if today < started_on:
        return 0
    spent = sorted(d for d in buys if started_on <= d <= today)
    units, accrual, i = 0, started_on, 0
    while accrual <= today:
        # buys strictly before this accrual come off first
        while i < len(spent) and spent[i] < accrual:
            units, i = max(0, units - 1), i + 1
        units = min(bank_max, units + 1)
        accrual += timedelta(days=accrual_days)
    while i < len(spent):
        units, i = max(0, units - 1), i + 1
    return units
```

- [x] **Step 1: Write `tests/test_hp_state.py`** with the units tests below (prototyped) and: `test_an_unstarted_hp_is_record_only`; `test_the_unit_is_a_tenth_of_a_percent_of_the_run_2_boundary` (`unit_usd` with boundary 588,867 is 588.867; `nlv0_usd` overrides); `test_reset_clears_record_only_and_keeps_the_start`; `test_the_bridge_reads_only_its_own_hedges` (an `hp…` order and a `h…` order: `open_hedges(source="bridge")` has one, `"all"` two; `spend(source="bridge")` excludes HP's fill); `test_the_cli_refuses_without_yes`.

```python
"""Mastermind B2 Task 20: HP's units (spec §10.7, ruling R-G4)."""

from __future__ import annotations

from datetime import date, timedelta

from src.storage.hp_state import banked_units

S = date(2026, 12, 1)

def test_one_unit_on_day_zero_and_one_more_every_thirty_days():
    assert banked_units(S, S, []) == 1
    assert banked_units(S, S + timedelta(days=29), []) == 1
    assert banked_units(S, S + timedelta(days=30), []) == 2
    assert banked_units(S, S + timedelta(days=60), []) == 3

def test_at_most_three_banked():
    assert banked_units(S, S + timedelta(days=365), []) == 3

def test_a_buy_spends_a_unit_and_the_bank_refills():
    assert banked_units(S, S, [S]) == 0
    assert banked_units(S, S + timedelta(days=30), [S]) == 1
    # day 100: three banked (days 0, 30, 60; day 90's accrual is lost at the cap), the buy takes
    # one; days 120, 150 and 180 bring it back to the cap
    assert banked_units(S, S + timedelta(days=100), [S + timedelta(days=100)]) == 2
    assert banked_units(S, S + timedelta(days=200), [S + timedelta(days=100)]) == 3

def test_spending_at_the_cap_makes_room_for_the_next_accrual():
    # full bank at day 60; buy on day 61; day 90 accrues back to 3
    assert banked_units(S, S + timedelta(days=61), [S + timedelta(days=61)]) == 2
    assert banked_units(S, S + timedelta(days=90), [S + timedelta(days=61)]) == 3

def test_accrual_alone_allows_thirteen_buys_in_a_year_so_the_gate_caps_twelve():
    # one buy every day it is possible: day 0 plus 12 accruals (R-G4: hp_year_cap stops the 13th)
    buys, d = [], S
    while d <= S + timedelta(days=364):
        if banked_units(S, d, buys) >= 1:
            buys.append(d)
        d += timedelta(days=1)
    assert len(buys) == 13


def test_before_the_start_is_zero_and_old_buys_ignored():
    assert banked_units(S, S - timedelta(days=1), []) == 0
    assert banked_units(S, S, [S - timedelta(days=5)]) == 1
```

- [x] **Step 2: Run** red, **Step 3** implement, **Step 4** run green with `tests/test_hedge*.py tests/test_book_facts*.py tests/test_position_audit*.py tests/test_shock*.py` (every `open_hedges` reader keeps `all`).
- [x] **Step 5: Commit** `feat(hedge): HP's state and units, its menu and decision tables, the bridge/HP split`, with the Progress log row.

### Task 21: HP's menu and its capture

**Files:** Create `src/hedge/hp_menu.py`, `tests/test_hp_menu.py`, `tests/test_hp_capture.py`. Modify `src/hedge/capture.py` (`capture_once`: after the instruments, at the last slot of `capture_times_et`, `await capture_hp(ib, now, cfg)` when `cfg.hp.enabled`; the HP mark capture of open HP legs and the legs of shadow decisions still above `exit_dte`, at most 20 contracts, written as `hedge_quotes` rows with `item_key` `hp-mark`).

**Interfaces:**
- Produces (prototyped): `LETTERS`, `NO_BUY`, `HpMenuItem(letter, item, contracts, cost, payoff_per_dollar)`, `contracts_for_unit(unit_usd, debit, multiplier) -> int`, `hp_strikes(strikes, expirations, spot, hcfg, *, send_day) -> list[tuple[date, float]]`, `build_hp_menu(quotes, spot, hcfg, *, send_day, unit_usd, multiplier=100) -> list[HpMenuItem]`; `capture.capture_hp(ib, now, cfg) -> int | None` (the stored `hedge_hp_menus` id: HP's instrument's spot and chain, `hp_strikes` for `send_day = next trading session`, `qualify_options_async`, `quote_contracts`, `build_hp_menu` with `unit_usd` from `hp_state`, one row written even when the menu is empty (so the brief says "no item fits a unit today")).
- `src/hedge/hp_menu.py` exactly:

```python
"""Claude's paper put budget menu (Mastermind B2 Task 21; spec §10.7, H13). Pure: no I/O.

Python builds it each session from captured quotes on the hedge book's instrument only: the
``hedge.hp.tenors`` (days to expiry counted from the **send day**, the next session) x the
``delta_bands`` x {outright, vertical}, one item per cell, lettered ``A``.. in that fixed order.
An item is on the menu only when one unit buys a whole contract (``contracts_for_unit >= 1``),
both legs are two-sided and no wider than ``quote_max_spread_pct`` of mid, its long |delta| is
at or above ``long_delta[0]`` and a vertical is at least ``vertical_min_width_pct`` of spot wide.
"No buy" (``N``) is always on the menu and is the default. No calls, no 0DTE, no other
underlying: the quotes come from the one instrument and every item is a put.

Claude chooses a letter; Python sets the contract count from the fixed unit (Claude never sizes)
and, at send time, recomputes it downward only (``src/hedge/hp.py``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from src.common.config import HedgeHpCfg
from src.hedge.menu import SCENARIO_MOVES, HedgeMenuItem, HedgeQuote, item_key, payoff_at

LETTERS = "ABCDEFGH"
NO_BUY = "N"
_LONG_GRID: tuple[float, ...] = (0.86, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98)
_SHORT_WIDTH_PCTS: tuple[float, ...] = (10.0, 15.0)


@dataclass(frozen=True, slots=True)
class HpMenuItem:
    letter: str
    item: HedgeMenuItem  # ``dte`` counted to the send day
    contracts: int  # floor(unit / (debit x multiplier)), at least 1
    cost: float  # contracts x debit x multiplier, dollars
    payoff_per_dollar: dict[str, float]  # scenario -> intrinsic payoff / premium (§11.12 prior)


def contracts_for_unit(unit_usd: float, debit: float | None, multiplier: int) -> int:
    """Whole contracts one unit buys at *debit* per share: ``floor(unit / (debit x mult))``;
    0 for a missing or non-positive debit."""
    if debit is None or not debit > 0 or not unit_usd > 0 or multiplier < 1:
        return 0
    return int(math.floor(unit_usd / (debit * multiplier) + 1e-9))


def _tenor_expiry(expirations: Iterable[date], lo: int, hi: int, send_day: date) -> date | None:
    mid = (lo + hi) / 2.0
    inside = [e for e in set(expirations) if lo <= (e - send_day).days <= hi]
    return min(inside, key=lambda e: (abs((e - send_day).days - mid), e)) if inside else None


def hp_strikes(
    strikes: Iterable[float],
    expirations: Iterable[date],
    spot: float,
    hcfg: HedgeHpCfg,
    *,
    send_day: date,
) -> list[tuple[date, float]]:
    """The (expiry, strike) puts worth quoting for the menu: per tenor, the listed expiry nearest
    its midpoint; the listed strikes nearest each long grid point and, below each, the listed
    strike at or just beyond 10% and 15% of spot. Sorted, de-duplicated."""
    listed = sorted({float(k) for k in strikes if k > 0})
    if not listed or spot <= 0:
        return []
    exps = list(expirations)
    chosen = sorted(
        {e for lo, hi in hcfg.tenors if (e := _tenor_expiry(exps, lo, hi, send_day)) is not None}
    )
    longs = sorted({min(listed, key=lambda k: abs(k - spot * g)) for g in _LONG_GRID})
    shorts: set[float] = set()
    for k in longs:
        for w in _SHORT_WIDTH_PCTS:
            below = [
                s
                for s in listed
                if s <= k - spot * max(w, hcfg.vertical_min_width_pct) / 100.0 + 1e-9
            ]
            if below:
                shorts.add(max(below))
    return sorted((e, k) for e in chosen for k in sorted({*longs, *shorts}))


def _ok_leg(q: HedgeQuote, hcfg: HedgeHpCfg) -> bool:
    spread = q.spread_pct
    return q.mid is not None and spread is not None and spread <= hcfg.quote_max_spread_pct + 1e-9


def build_hp_menu(
    quotes: Iterable[HedgeQuote],
    spot: float,
    hcfg: HedgeHpCfg,
    *,
    send_day: date,
    unit_usd: float,
    multiplier: int = 100,
) -> list[HpMenuItem]:
    """The lettered menu (without ``N``, which is always there). Empty when nothing fits a unit."""
    if spot <= 0 or not unit_usd > 0:
        return []
    puts = [q for q in quotes if q.right.upper().startswith("P") and _ok_leg(q, hcfg)]
    out: list[HpMenuItem] = []
    for lo, hi in hcfg.tenors:
        legs = [q for q in puts if lo <= (q.expiry - send_day).days <= hi]
        for dlo, dhi in hcfg.delta_bands:
            target = (dlo + dhi) / 2.0
            longs = [
                q
                for q in legs
                if q.delta is not None
                and dlo - 1e-9 <= abs(q.delta) <= dhi + 1e-9
                and abs(q.delta) >= hcfg.long_delta[0] - 1e-9
            ]
            for kind in ("outright", "vertical"):
                best: tuple[tuple[float, float, float, str], HpMenuItem] | None = None
                for long in longs:
                    shorts: list[HedgeQuote | None] = [None]
                    if kind == "vertical":
                        shorts = [
                            s
                            for s in legs
                            if s.expiry == long.expiry
                            and s.strike < long.strike
                            and (long.strike - s.strike) / spot * 100.0
                            >= hcfg.vertical_min_width_pct - 1e-9
                        ]
                    for short in shorts:
                        lmid = long.mid
                        assert lmid is not None
                        debit = lmid - (short.mid or 0.0) if short is not None else lmid
                        n = contracts_for_unit(unit_usd, debit, multiplier)
                        if n < 1:
                            continue
                        width = (long.strike - short.strike) / spot * 100.0 if short else None
                        menu_item = HedgeMenuItem(
                            item_key(long, short),
                            kind,
                            long.expiry,
                            (long.expiry - send_day).days,
                            long,
                            short,
                            debit,
                            abs(long.delta or 0.0),
                            width,
                        )
                        rank = (
                            abs(abs(long.delta or 0.0) - target),
                            width or 0.0,
                            debit,
                            menu_item.item_key,
                        )
                        if best is None or rank < best[0]:
                            ppd = {
                                k: payoff_at(menu_item, spot, m) / debit
                                for k, m in SCENARIO_MOVES.items()
                            }
                            best = (
                                rank,
                                HpMenuItem("", menu_item, n, n * debit * multiplier, ppd),
                            )
                if best is not None:
                    item = best[1]
                    out.append(
                        HpMenuItem(
                            LETTERS[len(out)],
                            item.item,
                            item.contracts,
                            item.cost,
                            item.payoff_per_dollar,
                        )
                    )
    return out
```

- [x] **Step 1: Write `tests/test_hp_menu.py`** exactly (prototyped), and `tests/test_hp_capture.py` (`test_the_hp_menu_is_captured_at_the_last_slot_only`, `test_an_empty_menu_is_stored_empty`, `test_hp_off_captures_nothing`, `test_marks_are_captured_for_open_and_shadow_legs`, with the existing capture fakes):

```python
"""Mastermind B2 Task 21: the paper put budget's menu (spec §10.7, H13). Pure."""

from __future__ import annotations

from datetime import date, timedelta

from src.common.config import HedgeHpCfg
from src.hedge.hp_menu import build_hp_menu, contracts_for_unit, hp_strikes
from src.hedge.menu import HedgeQuote

SEND = date(2026, 12, 2)
SPOT = 260.0  # XND
CFG = HedgeHpCfg()
UNIT = 589.0  # 0.1% of the Run 2 boundary NLV
E40 = SEND + timedelta(days=38)
E75 = SEND + timedelta(days=74)


def q(strike: float, expiry: date, delta: float, bid: float, ask: float) -> HedgeQuote:
    return HedgeQuote(strike, "P", expiry, bid, ask, 10, 10, delta, con_id=int(strike * 10))


def chain() -> list[HedgeQuote]:
    return [
        q(250.0, E40, -0.30, 4.80, 5.10),
        q(240.0, E40, -0.18, 2.40, 2.60),
        q(225.0, E40, -0.09, 1.00, 1.10),  # under the 0.10 floor: never a long leg
        q(215.0, E40, -0.05, 0.50, 0.55),
        q(245.0, E75, -0.29, 6.90, 7.30),  # 1 contract = $710: over a unit outright
        q(232.0, E75, -0.17, 3.60, 3.80),
        q(215.0, E75, -0.08, 1.70, 1.80),
        q(205.0, E75, -0.05, 1.00, 1.05),
    ]


def test_contracts_for_unit_is_a_floor_and_zero_without_a_price() -> None:
    assert contracts_for_unit(589.0, 2.50, 100) == 2
    assert contracts_for_unit(589.0, 5.89, 100) == 1
    assert contracts_for_unit(589.0, 5.90, 100) == 0
    assert contracts_for_unit(589.0, None, 100) == 0
    assert contracts_for_unit(589.0, -1.0, 100) == 0


def test_the_menu_is_lettered_in_cell_order_and_each_item_fits_a_unit() -> None:
    menu = build_hp_menu(chain(), SPOT, CFG, send_day=SEND, unit_usd=UNIT)
    assert [m.letter for m in menu] == list("ABCDEFG")[: len(menu)]
    for m in menu:
        assert m.contracts >= 1 and m.cost <= UNIT + 1e-6
        assert m.item.long.right == "P" and abs(m.item.long.delta or 0) >= 0.10
        assert 30 <= m.item.dte <= 90
        if m.item.short is not None:
            assert m.item.width_pct is not None and m.item.width_pct >= 10.0
    keys = [(m.item.kind, m.item.expiry, m.item.long.strike) for m in menu]
    assert ("outright", E75, 245.0) not in keys  # $710 buys no whole contract on $589
    assert ("vertical", E75, 245.0) in keys  # the vertical brings it inside the unit


def test_a_wide_quote_is_never_on_the_menu() -> None:
    wide = [q(240.0, E40, -0.18, 2.0, 2.6)]  # 26% of mid
    assert build_hp_menu(wide, SPOT, CFG, send_day=SEND, unit_usd=UNIT) == []


def test_nothing_fits_a_tiny_unit() -> None:
    assert build_hp_menu(chain(), SPOT, CFG, send_day=SEND, unit_usd=50.0) == []


def test_dte_is_counted_to_the_send_day() -> None:
    edge = SEND + timedelta(days=29)  # 30 at capture, 29 when Python would send
    assert (
        build_hp_menu([q(240.0, edge, -0.18, 2.4, 2.6)], SPOT, CFG, send_day=SEND, unit_usd=UNIT)
        == []
    )


def test_hp_strikes_pick_one_expiry_per_tenor() -> None:
    exps = [SEND + timedelta(days=d) for d in (10, 31, 38, 52, 66, 74, 120)]
    out = hp_strikes([float(k) for k in range(180, 280)], exps, SPOT, CFG, send_day=SEND)
    assert {e for e, _ in out} == {SEND + timedelta(days=38), SEND + timedelta(days=74)}
    assert all(k < SPOT for _, k in out)
```

- [x] **Step 2: Run** red, **Step 3** implement, **Step 4** run green with `tests/test_hedge_capture*.py`.
- [x] **Step 5: Commit** `feat(hedge): Claude's paper put budget menu, captured at the last slot`, with the Progress log row.

### Task 22: The C1 stance and the HP letter in the brief

**Files:** Modify `src/mastermind/context.py` (a `HEDGE` section from `hedge_view.hp_menu(send_day)`), `src/mastermind/prompts.py` (the block and the schema's `"hedge"` key; `PROMPT_VERSION` bumped), `src/mastermind/brief.py` and `amend.py` (validate and store), `src/common/hedge_view.py` (`hp_menu(send_day) -> HpMenuView | None`, `hp_state_view() -> dict | None`: plain SQL over `hedge_hp_menus` and the `system_settings` key). Create `tests/test_mastermind_hp_letter.py`.

**Interfaces:**
- The prompt's `=== YOUR PAPER PUT BUDGET (HP) ===` block: units banked, open at cost, the VIX close and its state (< 15, 15-25, ≥ 25), the S&P prior payoff per premium dollar for that state (0.43 / 0.70 / 0.20, labelled "[prior, S&P study]"), and one line per letter: kind, expiry, DTE, long strike and delta, short strike, contracts the unit buys, cost, payoff per premium dollar at −10% and −20%; then "N: no buy (the default)". The `=== HEDGE STANCE (C1) ===` rules: `hold | add | cash_in | none`; `add` names one of the same letters; it is recorded, never sent.
- The schema gains `"hedge": {"stance": "none", "stance_letter": "N", "hp_letter": "N", "reasons": ["MK2"], "falsifier": {"fact": "MK4", "direction": "below"}}`.
- Validation: `plan.validate_letter(raw, menu letters)` for both letters; reasons must be shown ids (else the letters read `N` and the stance `none`, counted `hedge_no_reason`); the HP letter is stored in `mm_hp_letters` with the menu's id and `day = menu.send_day`; the stance in `mm_stances`. An amendment may carry an `hp_letter` for the same menu (§10.7: "within 30 minutes of an amendment").
- [x] **Step 1: Tests:** `test_the_block_shows_pythons_letters_and_no_buy`; `test_an_off_menu_letter_reads_no_buy`; `test_a_letter_without_a_reason_reads_no_buy`; `test_the_letter_is_stored_for_the_send_day_menu`; `test_plan_view_returns_the_stored_letter` (end to end with `plan_view.hp_letter`); `test_an_empty_menu_shows_no_letters_and_stores_n`; `test_the_stance_is_recorded_only` (nothing under `src/hedge/` reads `mm_stances`).
- [x] **Step 2: Run** red, **Step 3** implement, **Step 4** run green with the fence files.
- [x] **Step 5: Commit** `feat(mastermind): the C1 stance and the HP letter in the brief`, with the Progress log row.

### Task 23: HP's gate and its cycle

**Files:** Modify `src/engine/risk_engine.py` (`validate_hedge` `:1209-1344` and its docstring; `_widest_spread_pct` and `_hp_reasons` before it), `src/common/schemas.py` (`HpContext` before `HedgeContext` `:1021`; `HedgeContext.hp` after `hedge_book_readable` `:1052`; `HedgeCandidate`'s docstring: "`hedge:claude:<id>` is Claude's paper put budget's, passed only with HP's own context"), `src/notify/approval_service.py` (after the bridge's cycle `:2295-2303`), `tests/test_hedge_fence.py` (`test_validate_hedge_lives_in_the_rules_engine_and_refuses_claude_refs`: keep its three asserts, add `"hp_gate_shut" in text` and `"hedge_claude_live" in text`). Create `src/hedge/hp.py`, `tests/test_validate_hedge_hp.py`, `tests/test_hp_cycle.py`.

**Interfaces:**
- `HpContext` and the `validate_hedge` changes (prototyped), exactly:

```python
class HpContext(BaseModel):
    """Claude's paper put budget as ``validate_hedge`` reads it (Mastermind B2 Task 22; spec §10.7),
    built fresh at decision and send time by ``src/hedge/hp.py``. ``p7_open`` is the P7 gate
    (D29); ``record_only`` HP's own breaker or an HP never started; ``unit_usd`` one unit in
    dollars; ``units_banked`` the units accrued less those spent; ``open_at_cost`` HP's open puts
    at cost; ``buys_this_session`` HP buys sent this ET session; ``buys_last_365`` in the last 365
    days."""

    p7_open: bool = False
    record_only: bool = True
    unit_usd: float = 0.0
    units_banked: int = 0
    open_at_cost: float = 0.0
    buys_this_session: int = 0
    buys_last_365: int = 0
```

```python
def _widest_spread_pct(cand: HedgeCandidate) -> float:
    """The widest leg's (ask - bid) / mid, in percent (0.0 when no leg is two-sided)."""
    worst = 0.0
    for leg in cand.legs:
        m = leg.mid
        if m is not None and leg.ask is not None and leg.bid is not None:
            worst = max(worst, (leg.ask - leg.bid) / m * 100.0)
    return worst


def _hp_reasons(cand: HedgeCandidate, ctx: HedgeContext, long_delta: float | None) -> list[str]:
    """Claude's paper put budget's own terms for an opening ``hedge:claude:`` buy (Mastermind
    spec §10.7, H13, H14, D29), in place of the bridge's windows, budget and stress block. The
    common checks (structure, quotes, max loss, the clash rules, the delta cap, the halt and the
    slow breaker) still run in ``validate_hedge``.

    ``hp_gate_shut`` while the P7 gate is shut (D29: letters are shadow-valued until it opens);
    ``hp_record_only`` while HP's breaker holds or HP was never started; ``hp_no_unit`` with no
    banked unit; ``hp_spend`` above one unit; ``hp_open_cap`` above ``open_units_max`` units open at
    cost; ``hp_pace`` past ``session_buys_max`` buys this session; ``hp_year_cap`` past
    ``year_buys_max`` in 365 days; ``hp_dte`` outside
    [``dte_floor``, the last tenor's end]; ``hp_delta`` outside ``long_delta``; ``hp_quote_wide``
    past ``quote_max_spread_pct``; ``hp_vertical_width`` for a vertical under
    ``vertical_min_width_pct`` of spot; ``hp_budget_unmeasured`` with no unit."""
    hcfg = get_hedge_cfg().hp
    hp = ctx.hp
    if hp is None:
        return []  # refused as hedge_claude_reserved
    out: list[str] = []
    if not hp.p7_open:
        out.append("hp_gate_shut")
    if hp.record_only:
        out.append("hp_record_only")
    unit = hp.unit_usd
    if not unit > 0:
        out.append("hp_budget_unmeasured")
    else:
        if hp.units_banked < 1:
            out.append("hp_no_unit")
        if cand.cost > unit + 1e-6:
            out.append("hp_spend")
        if hp.open_at_cost + cand.cost > hcfg.open_units_max * unit + 1e-6:
            out.append("hp_open_cap")
    if hp.buys_this_session >= hcfg.session_buys_max:
        out.append("hp_pace")
    if hp.buys_last_365 >= hcfg.year_buys_max:
        out.append("hp_year_cap")
    top = max(hi for _, hi in hcfg.tenors)
    if cand.dte is None or not hcfg.dte_floor <= cand.dte <= top:
        out.append("hp_dte")
    lo, hi = hcfg.long_delta
    if long_delta is None or not lo - 1e-9 <= long_delta <= hi + 1e-9:
        out.append("hp_delta")
    if _widest_spread_pct(cand) > hcfg.quote_max_spread_pct + 1e-9:
        out.append("hp_quote_wide")
    shorts = [leg for leg in cand.legs if leg.action == "SELL"]
    long = cand.long_leg
    if shorts and long is not None:
        width = (long.strike - shorts[0].strike) / cand.spot * 100.0 if cand.spot else 0.0
        if width < hcfg.vertical_min_width_pct - 1e-9:
            out.append("hp_vertical_width")
    return out
```

  and inside `validate_hedge` the four replacements (the ref check at `:1246-1251`, the windows at `:1280-1293`, the budget's `if` at `:1304`, the stress block at `:1333-1339`) read exactly:

```python
    is_hp = ref.startswith(HEDGE_CLAUDE_PREFIX)
    if is_hp:
        if ctx.hp is None:
            reasons.append("hedge_claude_reserved")  # only HP's own context may carry one
        if ctx.is_live:
            reasons.append("hedge_claude_live")
    elif not ref.startswith(HEDGE_ORDER_PREFIX):
        reasons.append("hedge_bad_ref")
```

```python
    long = cand.long_leg
    ld = abs(long.delta) if long is not None and long.delta is not None else None
    if is_hp:
        reasons += _hp_reasons(cand, ctx, ld)
    else:
        lo, hi = cfg.dte_window
        if cand.dte is None or not max(lo, cfg.dte_floor) <= cand.dte <= hi:
            reasons.append("hedge_dte_window")
        dlo, dhi = cfg.long_delta
        if ld is None or not (max(dlo, 0.15) - 1e-9 <= ld <= dhi + 1e-9):
            reasons.append("hedge_delta_window")
        if _widest_spread_pct(cand) > cfg.quote_max_spread_pct + 1e-9:
            reasons.append("hedge_quote_wide")
```

```python
    if is_hp:
        pass  # HP spends its own fixed unit (_hp_reasons), never the bridge's budget (§10.7)
    elif not ctx.nlv0 > 0 or not ctx.hedge_book_readable:
        reasons.append("hedge_budget_unmeasured")
    else:
```

```python
    if not cand.self_funding_roll:
        s = cfg.stress
        if is_hp:
            pass  # H14: HP is exempt from the VIX/VXN block, in paper only (live refuses above)
        elif ctx.vix_close is None or ctx.vxn_close is None or ctx.vxn_p90 is None:
            # fewer than 126 stored ^VXN closes (no p90) is unmeasured, never "calm": no new size
            reasons.append("hedge_stress_unmeasured")
        elif ctx.vix_close >= s.vix_close or ctx.vxn_close >= ctx.vxn_p90:
            reasons.append("hedge_stress_block")
```

- Produces: `hp.HpCycle(state: str, sent: int = 0, closed: int = 0, notes: tuple[str, ...] = ())`; `hp.run_hp_cycle(cfg=None, now=None, *, connect=None, notify=None, scan_running=False) -> HpCycle` (never raises; `"live"` in live, `"off"` with `hedge.hp.enabled` false, `"scan"` while a scan runs); `hp.build_hp_context(base: HedgeContext, *, today, cfg) -> HedgeContext` (`base.model_copy(update={"hp": HpContext(p7_open=stabilisation.gate_open(today), record_only=state.record_only or state.started_on is None, unit_usd=..., units_banked=banked_units(...), open_at_cost=sum(h.cost for h in hedge_view.open_hedges(source="hp")), buys_this_session=..., buys_last_365=...)})`, the bridge's budget fields left as they are and unused for an HP order); `hp.candidate_for(menu_row, letter, contracts, now) -> HedgeCandidate` (`hedge_id = f"hp{today:%Y%m%d}-{uuid4().hex[:6]}"`, `order_ref = f"hedge:claude:{hedge_id}"`, the item's legs with their con_ids, `debit`, `max_loss = debit * 100 * contracts`, `spot`, `dte` to today); `hp.contracts_now(menu_contracts, unit_usd, fresh_debit, multiplier) -> int` (`min(menu_contracts, contracts_for_unit(unit_usd, fresh_debit, multiplier))`: downward only).
- The cycle, in order (R-G5, R-G8): (1) the breaker check once per ET session (`hp_record.breaker_reasons(today)`, Task 24; until Task 24 lands it reads no reason); (2) exits: each open HP position at or under `exit_dte` days: `close_candidate` (the bridge's helper, `hp` ref) through `executor.execute_hedge` with `gate = lambda c: context.gate(build_hp_context(await context.build_context(...)), c)`; (3) inside `send_window_et`, or within `amend_send_minutes` of an amendment that carried a letter: the menu whose `send_day` is today, `letter = plan_view.hp_letter(menu.id, {i.letter for i in menu.items})`; `N` → a `no_buy` decision row; else the item re-quoted (`executor.quote_candidate`), `contracts_now(...)`, zero → `refused` `hp_spend`; the decision-time `validate_hedge` on HP's context; `hp_gate_shut` among the reasons → a `shadow` decision row with the reasons, nothing sent; other reasons → `refused`; pass → `execute_hedge` with the same gate at send time → `sent` (or `refused` / `error`) with the order id. One decision row per session per menu (a second cycle that day reads it and does nothing). It connects on clientId 32 (`manager._connect`) only when it has something to quote, and disconnects.
- [x] **Step 1: Write `tests/test_validate_hedge_hp.py`** exactly (prototyped):

```python
"""Mastermind B2 Task 22: ``validate_hedge`` for Claude's paper put budget (spec §10.7, H13, H14,
D29). The letter path ends here: a ``hedge:claude:`` order passes only with HP's own context, in
paper, with the P7 gate open, inside one fixed unit, and through every common check."""

from __future__ import annotations

import pytest

from src.common.schemas import HpContext
from tests.test_validate_hedge import cand, ctx, leg, reasons

UNIT = 650.0  # 0.1% of NLV0


def hp_cand(**kw):
    base = {"order_ref": "hedge:claude:hp1", "hedge_id": "hp1", "contracts": 1, "dte": 60}
    base.update(kw)
    return cand(**base)


def hp_ctx(**kw):
    hp = {"p7_open": True, "record_only": False, "unit_usd": UNIT, "units_banked": 1}
    hp.update(kw.pop("hp", {}))
    return ctx(hp=HpContext(**hp), **kw)


def test_a_clean_hp_outright_and_vertical_pass() -> None:
    assert reasons(hp_cand(), hp_ctx()) == []
    assert reasons(hp_cand(short=leg("SELL", 500.0)), hp_ctx()) == []


def test_the_bridges_context_refuses_an_hp_ref_as_reserved() -> None:
    assert "hedge_claude_reserved" in reasons(hp_cand(), ctx())


def test_hp_is_refused_in_live_whatever_its_context() -> None:
    r = reasons(hp_cand(), hp_ctx(is_live=True))
    assert {"hedge_paper_only", "hedge_claude_live"} <= set(r)


def test_hp_waits_for_the_p7_gate_d29() -> None:
    assert "hp_gate_shut" in reasons(hp_cand(), hp_ctx(hp={"p7_open": False}))


@pytest.mark.parametrize(
    ("hp", "code"),
    [
        ({"record_only": True}, "hp_record_only"),
        ({"units_banked": 0}, "hp_no_unit"),
        ({"unit_usd": 0.0}, "hp_budget_unmeasured"),
        ({"open_at_cost": 1_400.0}, "hp_open_cap"),  # 1,400 + 600 > 3 x 650
        ({"buys_this_session": 1}, "hp_pace"),
        ({"buys_last_365": 12}, "hp_year_cap"),
    ],
)
def test_the_budget_terms(hp: dict, code: str) -> None:
    assert code in reasons(hp_cand(), hp_ctx(hp=hp))


def test_one_unit_is_the_most_a_buy_may_spend() -> None:
    assert "hp_spend" in reasons(hp_cand(contracts=2), hp_ctx())  # 1,200 > 650


@pytest.mark.parametrize("dte", [29, 91, None])
def test_the_dte_floor_and_ceiling(dte) -> None:
    assert "hp_dte" in reasons(hp_cand(dte=dte), hp_ctx())


@pytest.mark.parametrize("delta", [-0.05, -0.40, None])
def test_the_long_delta_band(delta) -> None:
    assert "hp_delta" in reasons(hp_cand(long=leg(delta=delta)), hp_ctx())


def test_a_quote_wider_than_ten_percent_is_refused() -> None:
    wide = leg(bid=5.0, ask=6.0)  # 18% of mid; the bridge's own 8% does not apply to HP
    assert "hp_quote_wide" in reasons(hp_cand(long=wide, debit=5.5), hp_ctx())
    ok = leg(bid=5.75, ask=6.25)  # 8.3%: over the bridge's bar, inside HP's
    r = reasons(hp_cand(long=ok, debit=6.0), hp_ctx())
    assert "hp_quote_wide" not in r and "hedge_quote_wide" not in r


def test_a_vertical_narrower_than_ten_percent_of_spot_is_refused() -> None:
    assert "hp_vertical_width" in reasons(hp_cand(short=leg("SELL", 520.0)), hp_ctx())


def test_hp_is_exempt_from_the_stress_block_but_not_from_halts() -> None:
    stressed = hp_ctx(vix_close=40.0)
    assert "hedge_stress_block" not in reasons(hp_cand(), stressed)
    assert "hedge_stress_block" in reasons(cand(), ctx(vix_close=40.0))  # the bridge still is
    assert "hedge_halted" in reasons(hp_cand(), hp_ctx(halted=True))
    assert "hedge_slow_breaker" in reasons(hp_cand(), hp_ctx(slow_breaker_tripped=True))


def test_hp_skips_the_bridges_windows_and_budget() -> None:
    r = reasons(hp_cand(dte=40), hp_ctx(nlv0=0.0, net_premium_spent=1e9))
    assert not {"hedge_dte_window", "hedge_budget_unmeasured", "hedge_budget_net"} & set(r)


def test_the_common_checks_still_bind_hp() -> None:
    assert "hedge_contract_clash" in reasons(hp_cand(), hp_ctx(other_books_con_ids=[9001]))
    assert "hedge_qqq_route" in reasons(hp_cand(), hp_ctx(wheel_underlyings=["QQQ"]))
    assert "hedge_delta_cap" in reasons(hp_cand(contracts=1), hp_ctx(book_beta_delta=10_000.0))
    assert "hedge_quote_stale" in reasons(hp_cand(long=leg(quoted_at=None)), hp_ctx())


def test_an_hp_close_needs_only_what_is_held() -> None:
    close = hp_cand(intent="close", closes="hp1", debit=-5.0)
    assert reasons(close, hp_ctx(held_contracts={"hp1": 1.0})) == []
    assert "hedge_close_exceeds_held" in reasons(close, hp_ctx())
```

  and `tests/test_hp_cycle.py` (fake IB and executor, as `tests/test_hedge_bridge.py` does): `test_hp_idles_in_live_and_when_off`; `test_no_buy_records_a_decision_and_sends_nothing`; `test_a_shut_gate_records_a_shadow_decision_and_sends_nothing`; `test_an_open_gate_sends_one_unit_through_both_gates` (the order ref starts `hedge:claude:hp`); `test_a_dearer_requote_lowers_the_count_never_raises_it` (menu 2 contracts, the re-quote's debit doubles: 1; triples: 0 and `refused`); `test_a_letter_for_another_menu_is_no_buy`; `test_one_decision_a_session`; `test_hp_puts_are_sold_at_21_days`; `test_the_bridges_context_cannot_send_an_hp_order` (the manager's own gate refuses `hedge_claude_reserved`).
- [x] **Step 2: Run** red, **Step 3** implement (the gate code as above; the cycle to the Interfaces); the loop step after the bridge's:

```python
            # 1a''''' HP. Claude's paper put budget (Mastermind B2, spec §10.7): Python sends a letter
            #     of its own menu at a fixed unit, paper only, only while the P7 gate is open, gated by
            #     risk_engine.validate_hedge at decision and send time, on clientId 32.
            try:
                from src.hedge.hp import run_hp_cycle

                await run_hp_cycle(scan_running=bool(bot_data.get("scan_running")))
            except Exception:
                logger.exception("Intraday loop: HP cycle failed")
```

- [x] **Step 4: Run** the two files, `tests/test_validate_hedge.py`, `tests/test_hedge*.py`, the fence files. Expected: PASS (`test_validate_hedge_hp.py` 23 passed).
- [x] **Step 5: Commit** `feat(hedge): Claude's paper put budget, gated by validate_hedge, paper only, behind the P7 gate`, with the Progress log row.

### Task 24: HP's and C1's record, and HP's breaker

**Files:** Create `src/hedge/hp_record.py`, `scripts/hp_report.py`, `tests/test_hp_record.py`. Modify `src/hedge/hp.py` (the breaker step reads `hp_record.breaker_reasons`), `docs/runs/run-2/preregistration-mastermind-b2.md` (section 15, HP, from §11.12 and R-G8, before the first send).

**Interfaces:**
- Produces: `hp_record.Mark(con_id, day, mid, half_spread, source: Literal["capture", "bs_fallback"])`; `hp_record.marks(con_ids, since) -> dict[tuple[int, date], Mark]` (captured `hedge_quotes` mids for the con_id that session; else Black-Scholes at the leg's last captured IV with the spot scaled from the session's captured spot ratio, labelled `bs_fallback`; **`iv_history` is never read**: a test greps the module); `hp_record.value(decision, marks) -> tuple[float, float] | None` (net P&L per unit spent under the rule exit (the 21-day sale at the captured bid side) and at expiry; None while open); `hp_record.controls(decisions, sessions, *, seed=20261128, draws=1000) -> dict` (schedule, random timing by VIX state with Claude's mix and the default item, no hedge, the block counterfactual; Claude's percentile per state); `hp_record.c1(stances, marks) -> dict` (each `add` valued as its letter against `none`; `hold` and `cash_in` counted); `hp_record.breaker_reasons(today) -> list[str]` (`loss_6_units`, `trail_4_units`, `account_breaker`); `scripts/hp_report.py` (prints the record and the controls; `--since`; writes nothing).
- [x] **Step 1: Write `tests/test_hp_record.py`:** `test_marks_prefer_the_capture_and_label_the_fallback`; `test_the_record_never_reads_iv_history`; `test_a_bought_put_is_valued_per_unit_with_its_half_spreads`; `test_the_schedule_control_buys_the_default_on_each_accrual_day`; `test_random_timing_draws_within_the_vix_state_and_is_reproducible`; `test_the_breaker_trips_at_six_units_lost`; `test_the_breaker_trips_four_units_behind_the_schedule_in_six_months`; `test_any_account_breaker_sets_hp_record_only`; `test_c1_adds_are_valued_and_holds_counted`.
- [x] **Step 2: Run** red, **Step 3** implement, then fill the pre-registration's section 15 (primary metric, the four controls with their seed and draws, the per-down-leg reading, the state split beside the S&P prior, "a year shows cost, the state mix, execution and gross failures, nothing more", the breaker, the 12-month review; nothing in it promotes HP to live).
- [x] **Step 4: Run** it, `python -m py_compile scripts/hp_report.py`, the fence files. Expected: PASS.
- [x] **Step 5: Commit** `feat(hedge): HP's and C1's record on captured quotes, HP's breaker; pre-register HP`, with the Progress log row.

## Section H: Part 2 docs, CLAUDE.md, review and merge (Task 25) · model: sonnet (effort high); then the opus review and a sonnet fix pass

**Entry checks.** Section G's exit gate passed and the operator answered the stop.

### Task 25: The hard lines and the HP exception into CLAUDE.md; the Part 2 doc sweep

**Files:** `CLAUDE.md`, `.opencode/agent/ibkr.md`, `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `README.md` (the Telegram table only if a command was added: none is), this plan's Progress log.

- [x] **Step 1: CLAUDE.md, the core invariant's second half.** After the existing exceptions, a section "**The permanent hard lines (Mastermind spec §3, D10, D22)**" with lines 1-12 in substance (the Rules Engine as the only path, the menu channel, fixed-terms envelopes, survivability before every grant, human-held breakers, humans only, fallback = Python's baseline and Ollama never a lever value or a plan, tool-free deciding calls, long options earn no headroom, premium only from fixed-terms budgets, no live opening buy caused by Claude, authority follows compliance (the P7 gate)), each one sentence plus its enforcing test where one exists.
- [x] **Step 2: CLAUDE.md, the third written exception, HP** (spec §10.7; D29; H13, H14): "In paper, Claude may cause an opening buy of an index put on the hedge book's instrument: it chooses *when* to spend one fixed unit (0.1% of NLV0, accruing every 30 days, at most 3 banked, one buy a session, at most 3 units open at cost and 12 in any 365 days) and *which* letter of a menu Python built, valued and gated (`src/hedge/hp_menu.py`). Python sets the contract count from the unit and recomputes it downward only at send time, sends a `LimitOrder` at mid on qualified contracts quoted through `req_fresh_mkt_data`, gates it with `risk_engine.validate_hedge` at decision and again at send time, and sells it at 21 days to expiry. `validate_hedge` refuses every `hedge:claude:` order in live (`hedge_claude_live`), without HP's own context (`hedge_claude_reserved`) and while the P7 gate is shut (`hp_gate_shut`); until it opens the letters are valued in shadow. HP's puts earn no headroom (S10_gross and U_ew leave them out). An Ollama, malformed, ungrounded, stale or missing answer is no buy. HP's breaker (6 units lost, 4 behind the schedule in 6 months, any account breaker) drops it to record-only until `python -m scripts.hp reset`. It is exempt from the VIX ≥ 25 block in paper only; nothing promotes it to live." Name `tests/test_validate_hedge_hp.py` and `tests/test_mastermind_b2_fence.py`.
- [x] **Step 3: CLAUDE.md, the hedge fence.** `hedge:claude:<id>` is no longer "reserved and refused": it is HP's (Step 2); `src/hedge/hp.py`, `hp_menu.py`, `hp_record.py` join the package; the hedge package reads Claude's letter only through `src/common/plan_view.py` (`hp_letter`), which returns a letter of the menu the hedge side passes or `N`; `src.mastermind` never imports `src.hedge` and the reverse.
- [x] **Step 4: `.opencode/agent/ibkr.md`** restates the invariant with the same exceptions (R-H2).
- [x] **Step 5: ARCHITECTURE.md, SETUP.md, STATUS.md.** The folder guide for Tasks 20-24 (`src/storage/hp_state.py`, `HedgeHpMenuRow`, `HedgeHpDecisionRow`, `hedge.hp`); SETUP.md §20 (the hedge) gains HP: `python -m scripts.hp start|show|reset|stop`, `python -m scripts.hp_report`, the P7 dependency, the 12-month review; STATUS.md: HP built (paper, gated), C1 built (record only), B3's list deferred.
- [x] **Step 6: Run** G1-G4. **Step 7: Commit** `docs: the permanent hard lines and the HP exception in CLAUDE.md; Mastermind B2 Part 2`.

**After Task 25 (orchestrator).** The **opus** high review over `main..feat/mastermind-b2-hedge`, confirmed findings, one **sonnet** fix pass, **ask before the merge**; on yes `git merge --ff-only feat/mastermind-b2-hedge`, then Operator to-dos 9-11.

## Operator to-dos

1. **After the Part 1 merge: restart.** `./ibkr restart` (the approval service and the monitor pick up the plan input, the triggers and the holdout; the launcher the Mastermind schedule; the API `/claude/plan`). Check every process's start time is after the merge commit (daemons do not hot-reload). Nothing changes for any order: the plan input ships at R0 and the brief ships off.
2. **Private config.** Copy the `mastermind:` block from `config/examples/settings.yaml` into `config/settings.yaml` (git-ignored; never `git add` it); keep `enabled: false`.
3. **Read the b2-v1 pre-registration** at Section D's stop; once the brief is turned on it is fixed.
4. **Turn the brief on** only when `python -m scripts.claim_audit report` reads "consecutive passing weeks: 4 of 4" (earliest about 2026-12-28; keep auditing weekly, B1 Operator to-do 8): set `mastermind.enabled: true` in `config/settings.yaml` and `./ibkr restart` (the launcher reads the flag at start). The b2-v1 window opens with the first brief.
5. **Read the 08:45 check and the brief daily for the first two weeks** on `/more/claude` ("Today's plan"); a missing day says why.
6. **Watch QQQ's capture funnel** (`python -m scripts.hedge_capture_report --funnel`) after a few sessions and record what emptied the menu (Task 3); a fix, if one is needed, is its own ruling.
7. **Confirm `mastermind.model`** before turning the brief on (ships `opus`, an alias: if what it points to changes, the b2-v1 window carries on; a full model id makes a model update a new window) and leave `degrade_model` empty unless you want a Sonnet retry on a usage limit (it starts a separate window).
8. **One week after turning the brief on:** `python -m scripts.claude_usage --since <date>`; record the brief's context tokens, cost and latency (spec §17: unmeasured at 30-40K) in this plan's Progress log.
9. **Part 2 (when Section G's gates hold).** After the merge: `hedge.hp` into `config/risk_limits.yaml` (from the example, `enabled: false`), then `python -m scripts.hp start --yes` on the day you want accrual to begin, set `hedge.hp.enabled: true`, `./ibkr restart`. HP sends nothing until the P7 gate opens (`python -m scripts.envelope gate`); its letters are valued in shadow until then.
10. **H13's fallback.** If `hedge_hp_menus` shows no item fitting a unit on most sessions, rule whether to set `unit_pct_nlv0: 0.2` with `bank_max: 2` (H13).
11. **HP's review** twelve months after its first send, or on its breaker: `python -m scripts.hp_report`; rule continue or stop. Nothing in the record promotes HP to live.
12. **The guardrail's sunset.** At the Phase 4 ruling (the `plan_cap` promotion question), cut the probability questions if no lever reads them (§17).
13. **Promotion of the plan input (Phase 4)** is a ruling on `python -m scripts.episode_report --lever plan_cap` after ≥ 60 sessions; B2 expects no report to meet its bars before then. **Before promoting, settle:** (a) the PLAN block header says Python applies none of the plan today; (b) the 20-minute pause lifts but the unamended plan cap then still applies, while spec §9.1 says the deterministic answer; (c) `mastermind_triggers.recent` pauses on any trigger younger than the pause even when the amendment budget is spent and no amendment can come; (d) a cap that binds only at send time is in no episode, so the tail and posterior rules cannot see it; (e) a demoted rung can be promoted again on an old signed report; (f) the `cut` record counts a size the plan set as the review's applied cut; (g) `_trim_to_plan` labels every record-only send `rung_r0`.
14. **Write B3** (C2-C4, Track D) when a bridge programme runs and a capture budget for Track D is ruled.

## Self-review (run by the plan's author, 2026-11-28)

**Spec coverage.**

| Spec item | Task |
|---|---|
| §9.1 the post-close brief (Opus), the 08:45 deterministic check, pre-open and intraday amendments (≤ 2 intraday), the pause only once L1 applies, no carry-over | 8, 9, 10, 11, 12; pause 11 |
| §9.2 dropped calls (no debrief, no retro, no per-short section, few exogenous questions) | 8 (none built), 15 |
| §9.3 the plan format (thesis, falsifiers, name items, opportunities/avoids), per-item validation, the apply-time clamp, missing = deterministic, blind to yesterday's prose, falsifier booleans | 4, 8, 9, 6 |
| §9.4 per-kind governor, the outage plan, Ollama never plans, a 420 s timeout, `claude_usage` share | 9 (and Operator to-do 8) |
| §10.1 L1: CSP only, `min(det, review_cut, plan_cap)`, CLI only, record-only first, the availability log, the breaker over both inputs | 6, 7 |
| §10.5 D9: the "would ease" record and Claude's view on blocked lots, never applied | 8, 14, 16 |
| §7 Claude's endorsement of repair proposals, shadow-valued tapped or not | 8, 14, 16 |
| §10.6 C1 the daily stance (record) | 22, 24 |
| §10.6 C2, C3, C4 | **B3** (R-G1) |
| §10.7 HP: the unit, the bank, the pace, the menu, the channel, Python's exits, the VIX exemption (paper), no credit, the breaker, the review; D29: applied only once P7 opens | 20-24 |
| §10.8 Track D | **B3** (R-G2) |
| §11.2 the plan-blind holdout (25%) | 13 |
| §11.3 revision 4: bought options valued from captured leg quotes, BS a labelled fallback, never `iv_history` | 24 |
| §11.4 the probability guardrail: exogenous, Brier skill against N(d2), never a criterion, cut if unused | 8, 15 (Operator to-do 12) |
| §11.11 C1's valuation | 24 |
| §11.12 HP's pre-registration and controls | 16 (section 15 outline), 24 |
| §12 `src/mastermind/`, `data/mastermind.db`, `plan_view`, the one-shot process, triggers in the trading DB, no clientId, the fence tests (each listed one) | 1, 2, 5, 9, 11, 12; fences 2, 5, 6, 23 |
| §13 the wheel's review with the plan; covered calls untouched; spreads not fed the brief; value read sanity-bounded (the VALUE NOTE path is unchanged and the brief reads the fact layer only) | 6, 13 |
| §3 the hard lines 1-12 into CLAUDE.md (D10, D22) and the HP exception | 25 |
| §5.1 R1's evidence bar for the plan input | 16 |
| The empty QQQ menu, diagnosed (deterministic) | 3 |

**Deliberately left out.** The live cutover items (P5 (c)'s automatic de-risk, every `apply_live` flip); the L1 promotion itself (Phase 4, a ruling on the record); R2 select (Phase 5); the risk-changing rungs R3, R4, auto R5, X2 (Phase 6+); C2-C4 and Track D (B3); web research in the brief (D3: none in Phases 2-3); the cross-scan allocation regret test (§10.2, measured before anything replaces first-come).

**Rulings that change or narrow the spec's text.** R-G1 and R-G2 move C2-C4 and Track D to B3. R-G4 adds `hp_year_cap` because "one unit per 30 days" from a day-0 unit allows 13 buys in 365 days against §10.7's "12 months ≤ 12 units". R-G9 values C1's `add` on HP's menu (no bridge menu exists). R-D1 fixes the holdout by scan id. R-B2 reads `max_new_lots` per name per session.

**Placeholders and types.** Every name a later task uses is defined in an Interfaces block: `PlanCap` (Task 5) in Tasks 6, 11; `plan_caps.PlanCapRecord` (Task 6) in Tasks 11, 14; `brief_view.*` (Task 5) in Tasks 7, 13, 14, 16, 17; `Lever.prereg` (Task 7) in Task 16; `MmViewRow.ref_id` (Task 1) in Task 14; `HpMenuItem` (Task 21) in Tasks 22, 23; `HpContext` (Task 23) and `banked_units` (Task 20) in Task 23; `hp_record.breaker_reasons` (Task 24) in Task 23's cycle (it reads none until Task 24 lands, stated there).

**Proportion.** Prototyped code to copy (the views, the clamp and its two call sites, the validator, the store, HP's gate and menu, the units, the fence): about a third of the plan. The glue (the brief's call path, the check, the triggers, the launcher, the episodes, the reports, the API, the page, the HP cycle and record) is given by interface, behaviour and test name.
