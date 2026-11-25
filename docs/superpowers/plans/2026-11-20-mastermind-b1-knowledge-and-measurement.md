# Mastermind B1: Knowledge and Measurement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task (one Sonnet subagent per section on the labelled effort, with a stop between sections: the operator's token-light method). The plan has ten sections (A to J); each opens with **entry checks** that must all pass before its first task starts. **Task 28 (web) starts by invoking the `da-vinci` skill**, and so does any subagent given it (say so in its prompt). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Claude's two existing calls (the candidate review and the roll review) the read-only fact layer of spec
§8 (book truth, market state, a 45-day event horizon, per-name levels, the §8.5 track record, freshness and grounding),
make the roll review structured with tap-only close/assign proposals (X1), and build the measurement substrate of §11
(decision episodes valued under the fixed rule, controls, clustered inference, the pre-registration, rung storage with
automatic demotion, and the blinded claim audit), granting Claude no new authority.

**Architecture:** The fact layer is deterministic and read-only: `src/reporting/` (book truth, events, names, track
record), `src/analytics/` (market state), shared shapes in `src/common/fact_types.py` and grounding in
`src/common/grounding.py`. The trading processes write only two new record tables the fact layer reads
(`roll_answers` from the monitor; `review_outcomes` from the scan and the monitor) plus the structured roll reviews and
X1 proposals. The episode recorder, the valuation and the statistics live behind the `src/claude/eval/` fence (EOD
writes them; nothing on the trading path reads them). Rung state lives in `system_settings` through
`src/storage/claude_rungs.py`; the engine reads it only as a plain bool passed into `cut_applies`. No new process, no
`mastermind.db`, no LLM output reaches a gate, a weight or a size beyond the existing `claude_cut`.

**Tech Stack:** Python 3.12, ib_async, SQLAlchemy/SQLite, Pydantic, scipy, pytest, python-telegram-bot; FastAPI;
Next.js 15 / React 19 / Tailwind v4 / Vitest for Task 28.

**Spec:** `docs/superpowers/specs/2026-11-12-mastermind-design.md` revision 5 (§ numbers below are its sections; §16.0
is the authoritative ruling table). B1 implements §8 (all of it), §15 Phase 2 ("facts go into the existing reviewer and
roll prompts first"), §10.4 (the structured roll review and X1), §11.1-11.3 and §11.5-11.7, and §5.2. It builds on
Plan A, `docs/superpowers/plans/2026-11-19-run-2-foundations.md` (merged at 59e87c4, recorded at 2a13dfc). The Run 1
record `docs/runs/run-1/README.md` and its `evidence/data/` CSVs are fixture material: Run 1 episodes may be analysed,
labelled, but count toward no bar (§6A P9).

## Execution model

| Section | Tasks | Model | Effort | Why this model |
|---|---|---|---|---|
| **A, Housekeeping** | 1-2 | sonnet | medium | A storage check and a front-matter reader, full code here (prototyped) |
| **B, Book truth and the dry-run roll answer** | 3-7 | sonnet | **xhigh** | Money math, a new trading-process writer, the roll pipeline; prototyped |
| **C, Market state, events, names** | 8-11 | sonnet | high | Read-only builders over stored data; one news-side change |
| **D, Track record and grounding** | 12-14 | sonnet | **xhigh** | The §8.5 size discipline and the grounding checker; prototyped |
| **E, Facts into the existing prompts** | 15-17 | sonnet | high | Prompt wiring, the structured roll review, X1 on the existing card |
| **F, The measurement substrate** | 18-21 | sonnet | **xhigh** | Valuation, controls, clustered inference; prototyped |
| **G, Pre-registration and rungs** | 22-24 | sonnet | **xhigh** | Authority storage, startup re-validation, automatic demotion |
| **H, The blinded claim audit** | 25-26 | sonnet | high | Sampler, blinding, rubric record |
| **I, The web page** | 27-28 | sonnet | high; high + da-vinci (28) | Read-only API and one page section set |
| **J, Docs and finish** | 29 | sonnet (docs, high); then **opus** high whole-branch review; sonnet fix pass (high) | high | Doc sweep |

**Run order and dependencies.** A → B → C → D → E → F → G → H → I → J → review → fix pass → merge question. E needs B-D
(the blocks it wires in). F needs E (the review outcomes and structured roll reviews it scores) and B (the roll
answers). G needs F (the report a sign-off references). H needs E (the fact snapshots on `review_outcomes`). I needs
F-H.

**How a section runs (the orchestrator).** The main session is a Sonnet orchestrator at high effort. For each section:

1. Run the section's **entry checks** yourself, in order. **Any check fails: stop**, report the output, do not start
   the section. A failure that belongs to the previous section is fixed there (reopen its last task, record the ruling).
2. All pass: add a "Section X entry" row to the Progress log (gate result, date) in the worktree.
3. Spawn **one** subagent for the section with `model: sonnet` and `effort` from the table (pass `effort` on every
   spawn). Its prompt names this plan, the section, the section's **Reads** list, and for Task 28: "Invoke the
   `da-vinci` skill before any UI code; never run `next build` or `next dev` inside `web/` (the operator's `.next` is
   shared): use G4's scratch copy." Tell it to commit each task, fill its Progress log row in the same commit (status,
   commit, gate, date, every ruling with its cost-if-wrong), and stop on any red gate it cannot attribute to its own
   change.
4. Verify the report yourself: `git log --oneline main..HEAD`, `git status --short`, gate counts against the section
   exit, and G1-G4 below.
5. **Stop and ask the operator before the next section.**

After Section J: spawn **one opus** subagent at **high** effort with superpowers:requesting-code-review over
`main..feat/mastermind-b1` (the operator's method); the orchestrator confirms each finding in the code; one **sonnet**
fix pass (high). **Ask before merge or push.**

**How to apply a step (for the implementer).** Steps give the exact names, signatures, keys, reasons and test names.
Where a code block is given, copy it (it was prototyped green on a code-only copy of `main` at 2a13dfc); elsewhere write
the code to the stated behaviour under the stated tests, red first. Line numbers are from `main` at 2a13dfc: if an
anchor does not match, stop and report rather than guess. Every new config key goes into the committed
`config/examples/<file>.yaml` with a one-line comment and into its pydantic class with the stated default; the
operator's private copy is an Operator to-do. Every new ORM class goes in `src/storage/models.py` (after
`RunBoundaryRow`, `:1043`), is created by `init_db()`'s `create_all`, and is listed in ARCHITECTURE.md by Task 29.

**Commit counts.** Each task is one commit and fills its own Progress log row. This plan adds one commit on `main`. A
review fix pass adds one commit.

### Global gates (every task, before its commit)

- **G1** `python -m pytest -q` green apart from the tests the worktree baseline (A0) records as already failing.
- **G2** `ruff check .` clean and `ruff format --check` clean on the files the task touched.
- **G3** `mypy src` clean.
- **G4** The fence files, by name, green: `python -m pytest -q tests/test_regime_fence.py tests/test_eval_skills.py
  tests/test_web_fence.py tests/test_value_fence.py tests/test_news_fence.py tests/test_spreads_fence.py
  tests/test_hedge_fence.py`. For web tasks also `npx vitest run`, `npx tsc --noEmit` and `npx eslint .` run in a
  scratch copy of `web/` (rsync without `.next`, `node_modules` symlinked), never inside `web/`.

### A0: worktree setup (orchestrator, before Section A)

- [ ] From the main checkout (on `main`, clean apart from the untracked `data/value_filing_reads.json`):
  `git worktree add .claude/worktrees/mastermind-b1 -b feat/mastermind-b1 main`.
- [ ] Symlink the main `.venv` into the worktree and, for Section I, `web/node_modules` into its `web/`.
- [ ] In the worktree: `.venv/bin/python -c "from src.storage.db import init_db; init_db()"` (else four monitor tests
  fail "no such table: fills").
- [ ] Baseline: `python -m pytest -q`, `ruff check .`, `mypy src`, the G4 fence files. Record counts and every failing
  test name in the "A0 setup" row. A test that fails on the clean checkout is fixed in the test only when the cause is
  a pinned date (the R-A0 pattern of Plan A); anything else is reported and the plan stops.

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| **Plan written** | done | (this file, committed on `main`) | Prototyped Sections A, B, D, F and Task 23 (Tasks 1-3, 4's block core, 5's dry run, 6's pure core, 12's renderer, 13, 18, 19, 22's simulation, 23) on a code-only copy of `main` at 2a13dfc: 65 new tests green; ruff clean; mypy clean (427 files); the seven fence files green apart from the not-a-git-repo gitignore test. Full suite: base 6,607 passed / 93 failed / 1 skipped; prototype 6,668 passed / 93 failed (+61; the 4 simulation tests ran apart). The 93 are environmental and the same in both (no trading DB in a code-only copy: 35 checked one by one). One fence trip found and fixed: `test_reporting_never_imports_the_enrichment_loop` is a substring check (Global Constraints) | 2026-11-20 | Rulings R-A1 to R-I2 below, made up front |
| A0 setup | done | c8e46eb (branch base) | Baseline on the worktree: 6,700 passed / 1 skipped / 0 failed (435 s); ruff clean; mypy clean (418 files); the seven fence files 105 passed. Worktree `.claude/worktrees/mastermind-b1`, `.venv` and `web/node_modules` symlinked, `init_db()` run | 2026-11-24 | none |
| Section A entry | done | | All 3 entry checks pass (A0 row filled; branch on c8e46eb = main head; F1 grep 1 line, F2 grep 2 lines) | 2026-11-24 | none |
| Task 1: Run boundaries in any order | done | see git log | G1 6,702 passed / 1 skipped / 0 failed; G2 ruff clean; G3 mypy clean; G4 fence files green; tests/test_run_boundary.py 12 passed | 2026-11-24 | R-A1 as written, no deviation. Tests were appended and the code replaced in one pass (not shown red first). Cost if wrong: none to any gate; a mistyped mark needs a hand SQL delete |
| Task 2: The Run 1 line from the record | done | see git log | G1 6,706 passed / 1 skipped / 0 failed; G2 ruff clean; G3 mypy clean; G4 fence files 105 passed; section exit gate (test_run_boundary, test_run_record, test_scoreboard) green | 2026-11-24 | R-A2 as written. `run1_figures` deleted, `_run1_line` delegates. The now-unused `scoreboard._signed` helper and `MINUS` constant were left in place (no caller; removal is optional tidy, zero behaviour cost). Cost if wrong: a later edit of the record front matter changes the line, which is right |
| Section B entry | done | | Section A exit gate green (139 passed incl. fences, orchestrator-verified); anchors :537 and :166 match; the `queue_roll_candidate` assignment is at :425, not :427 (the file is unchanged since the plan's base, so the plan's figure was off by two; the code is as described); operator pre-authorised A-C in one go | 2026-11-24 | Ruling: proceed on the :425 anchor, the text and call match F3 — cost if wrong: the Task 5 implementer re-reads the area |
| Task 3: N(d2), implied vol, the ±5% scenarios | done | see git log | G1 6,715 passed / 1 skipped / 0 failed (+9); G2 ruff clean and format clean on the touched files; G3 mypy clean (419 files); G4 fence files 105 passed; tests/test_bs_d2_and_iv.py 7 passed, tests/test_shock*.py 28 passed | 2026-11-24 | Steps 3's code copied as written; tests as written (the two test_shock tests use that file's own `_inputs` / `_stock` / `_opt` builders). Red shown for the new pure-math file (ImportError on `implied_vol`); the two `test_shock` additions were appended in the same pass as the code (their red was the missing `shock.index_move_loss`, not run separately). Cost if wrong: none to any gate; both helpers are display-only |
| Task 4: Fact blocks and freshness | done | see git log | G1 6,720 passed / 1 skipped / 0 failed (+5); G2 ruff clean and format clean on the touched files; G3 mypy clean (420 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 106 passed; tests/test_fact_layer_core.py 4 passed, tests/test_mastermind_b1_fence.py 1 passed | 2026-11-24 | Red shown (ModuleNotFoundError on `src.common.fact_types`). Code copied as written, plus `import math` / `replace`, the freshness constants, `tokens()` (characters / 4, rounded up) and `trim()`. Rulings: (1) `trim` returns a block with no `as_of` unchanged (it renders no facts, so there is nothing to fit); (2) the plan's test file shows two block tests under "first three": I added `test_a_fresh_block_grounds_its_ids` as the third, plus the trim test; (3) the trim test uses short fact texts ("fact 3"): with 50-character facts nothing fits 30 tokens next to the header and the dropped-line, so the plan's phrase "keeps its first facts" could not hold. Cost if wrong: none; display-only shapes, no consumer yet |
| Task 5: The roll answers and the dry run | done | see git log | G1 6,739 passed / 1 skipped / 0 failed (+19); G2 ruff clean and format clean on the touched files; G3 mypy clean (421 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 106 passed; tests/test_roll_answers.py 8 passed, tests/test_roll_evaluate.py (+2), tests/test_monitor_roll_eval.py (+9), `tests/test_monitor*.py tests/test_roll*.py` 290 passed with test_config_keys, test_write_path_invariants and test_run_retention | 2026-11-24 | Red shown first (collection ImportError on `roll_answers`; 11 tests failed in the two existing files). R-B2 as written. Rulings: (1) the RTH test in `handle_roll_trigger` is `not window_open and minutes_since_open() is None` (the plan's literal `minutes_since_open(now)` takes a datetime, and `now` here is the monotonic float); in production the window being open implies RTH so the two are the same, and it keeps `tests/test_monitor.py`'s and `tests/test_roll_review_proposal.py`'s patched `_alert_window_open` working untouched. Cost if wrong: none; (2) steps 2-5 live in a helper `_mark_and_dry_run` that `handle_roll_trigger` awaits before the alert-window return, not inline; same order and conditions, plus R-B2's "no decision row younger than `reevaluate_minutes`" via `roll_answers.decided_since` (the plan's step 4 lists only the in-memory `last_dry` clock; the table check survives a monitor restart and is what R-B2 and the `decided_since` interface are for; `last_dry` is set before it so a hit is not re-read every tick). Cost if wrong: one dry run fewer after a restart; (3) the `standing` set (a DB read) is read only when a mark or a dry run is due, not on every tick (the live path's own check is unchanged and still runs after the throttle); (4) the whole mark / dry-run helper is inside one try/except that logs: a record must never break the monitor, and `tests/test_monitor.py` hands it MagicMock configs; (5) `record_decision` is written right after `evaluate_roll` in the live branch only, so the `ib is None` broker_unavailable deferral (no `evaluate_roll`) is not recorded; (6) `RollAnswerRow` sits after `RunBoundaryRow` (before `MandateDayRow`), `created_at` carries `default=_utcnow` as every other row does; `ClaudeFactsCfg` fields carry `ge` bounds (minutes ge 1, tokens ge 0), defaults as stated; (7) `tests/test_monitor_roll_eval.py::_handle` gained `minutes=` / `ev=` / `bot=` (default unchanged: the window forced open) and three extra tests beyond the plan's list (`test_a_deferral_is_recorded_too`, `test_a_dry_run_waits_for_a_recent_decision_in_the_table`, `test_no_dry_run_for_an_untriggered_short_or_with_the_window_open`) plus two retention tests in tests/test_roll_answers.py. Cost if wrong: a label; the monitor writes a mark row per short every five minutes in RTH and never reads one back to decide anything |
| Task 6: Book truth, the pure core | done | see git log | G1 6,754 passed / 1 skipped / 0 failed (+15); G2 ruff clean and format clean on the touched files; G3 mypy clean (422 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 106 passed; tests/test_book_facts_core.py 15 passed | 2026-11-24 | Red shown (ModuleNotFoundError on `src.reporting.book_facts`). The plan's core block copied unchanged (extracted programmatically from the plan, so the prototyped text is exact); the 10 plan tests passed as written. R-B5 as written. Rulings: (1) `ProtectionStatus` is imported under `TYPE_CHECKING` (the dataclass lives in `src/storage/envelope_switches.py`), so the pure core loads no storage module at import; Task 7 imports that module for real; (2) the plan fixes only some wording of `account_facts`; the rest is mine and is in the module: `account.scenario` is ONE fact (R-B5 lists one key) with a clause per move, `-5%` and `+5%` ending `[stored IV]`, `-10%` being the envelope's S10 gross ending `(envelope HH:MMZ)`, all as loss in percent of NLV (negative = a gain); `account.cushion` is excess liquidity / NLV; `account.sleeve`, `account.drawdown` and `account.hedge` print what they have and never a zero for a `None`; `score.*` lines are left out when their figure is `None`, `score.mandate` and `protections` and `gate.p7` always print; (3) `account.drawdown` always prints (the breaker states are known booleans) and says `not measured` when neither percentage is; (4) the plan lists four `account_facts` tests, not three (`test_account_lines_follow_r_b5_order`, `test_unknown_account_inputs_leave_their_line_out`, `test_headroom_is_the_limit_less_s10`, `test_the_gate_line_names_its_reasons`) plus one of mine for the breaker text and the concentration line. Cost if wrong: the wording of a prompt line, never a gate or a size |
| Task 7: Book truth, the loader and the block | done | see git log | G1 6,767 passed / 1 skipped / 0 failed (+13); G2 ruff clean and format clean on the touched files; G3 mypy clean (422 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 108 passed; **Section B exit gate** (`tests/test_bs_d2_and_iv.py test_fact_layer_core.py test_roll_answers.py test_roll_evaluate.py test_monitor_roll_eval.py test_book_facts_core.py test_book_facts_loader.py test_mastermind_b1_fence.py`) 82 passed | 2026-11-24 | Red shown for the loader (ImportError on `build_book_block`); the two fence tests were green at once (they are invariants over files that already complied). `load_stopouts` and `_fallback_close_parts` ported verbatim from `src/claude/book_context.py`, and `test_stopouts_are_ported_unchanged` compares the two on the same rows. R-B3 and the Task 7 source list as written. Rulings: (1) the newest `envelope_snapshots` row of any source is read through `envelope_state.latest_snapshot()`; a row that is not `measured` is treated as absent (an incomplete measurement reads low, so it is not shown) and the block's note says `unavailable: envelope`; (2) `scenario_pct` is `None` for a side whose `index_move_loss` names any unmeasured symbol (the put with no stored IV, a name with no beta), the note then says `unavailable: scenario`, and `budget.discretionary` goes with it when `manual_s10_use` is `None`; (3) a mark older than `BOOK_RTH` is not live (the close stands in); the policy answer shown is the newest of the latest decision row and a `no_trigger` / `standing:<action>` mark, and an answer older than `BOOK_CLOSED` (18 h) is dropped so a Wednesday answer is never read on Friday (the line carries only HH:MMZ); (4) `circuit_breakers._drawdown_raw` returns `None` both when unmeasured and when NLV is at its high, so the 3-session drawdown is left out in either case (the slow window, which returns 0.0 at the high, still prints); (5) ATR14 is a pure Wilder recursion over 60 `price_history` bars (the same arithmetic as `technicals.atr14_series`, no pandas); (6) `src.engine.envelope` and `src.execution.circuit_breakers` are imported inside the loader's functions (the reporting tier reads them; neither is imported at module load); (7) the scoreboard is cached 10 minutes per process in `_SCOREBOARD_CACHE` (the loader tests reset it); (8) a fully stale snapshot still builds every fact and `render_block` withholds them (no early return; cheaper paths can come with Task 15). Cost if wrong: a fact line's wording or a note, never a number a gate reads |
| Section C entry | done | | Section B exit gate green (187 passed incl. fences, ruff, mypy 422 files; orchestrator-verified; full G1 6,767 passed per implementer); `import src.common.fact_types, src.reporting.book_facts` exits 0; the F11 and `order_due` greps match; operator pre-authorised A-C in one go | 2026-11-24 | none |
| Task 8: Market state | done | see git log | G1 6,783 passed / 1 skipped / 0 failed (+16); G2 ruff clean and format clean on the touched files; G3 mypy clean (423 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py (and test_spreads_view) 130 passed; tests/test_market_state.py 16 passed | 2026-11-24 | Red shown (ImportError on `src.analytics.market_state`). Rulings: (1) breadth reads the merged oscillator through `les_state.latest_osc(252)` (rows of whichever source the merge picked, `tt` or `own`), not `source == 'tt'` rows alone: `osc` is written only on the picked row, so a tt-only read would go stale on any day the own count wins. Cost if wrong: the oscillator's source label differs; same series; (2) `rv_iv.<SYM>` shows RV/IV (realised over implied) with both legs and the ratio's 1-year percentile, the ratio history being each stored-IV date with 21 closes behind it; realised is a sample stdev of 20 log returns times sqrt(252), as a fraction; (3) `as_of` is the session-close instant of the newest daily close used (16:00 ET when the calendar has none); **concern, not decided here**: with `DAILY` = 26 h the block reads STALE from about 02:00 ET after a close, so a Monday scan before the first new close, or any post-holiday morning, withholds MARKET STATE (and NAMES, Task 10, which uses the same `as_of`). A Friday close is 65 h old on Monday at 09:30 ET. The plan fixes both the `as_of` rule and the 26 h limit; the operator may want a trading-day-aware limit before Section E wires the block into a prompt. Cost if wrong: the block is withheld on those mornings and the review runs without it, labelled STALE; (4) `GexView.regime` carries the stored string (`positive`/`negative`/`unknown`); the GEX facts are four: `gex.SPY` and three `level=True` levels; (5) the regime fact lines show the stored `RegimeInputs` (VIX, VIX/VIX3M, 52-week drawdown) and leave an input out when `None`; (6) tests added beyond the plan's list: `test_percentile_rank_uses_the_last_252`, `test_realised_vol_annualises_with_root_252`, `test_short_history_reads_na_not_a_number`, `test_an_empty_database_gives_an_unknown_block`, `test_vol_percentile_is_na_under_126_closes`, `test_module_imports_no_enrichment`, and two for `latest_gex_map` (newest row, no file). Cost if wrong: a label; nothing here reaches a gate |
| Task 9: The 45-day event horizon | done | see git log | G1 6,806 passed / 1 skipped / 0 failed, run once over the tree holding Tasks 9 and 10 together (the commit for Task 9 is a subset of the tested tree; Task 10 added +10 tests, Task 9 +13); G2 ruff clean and format clean; G3 mypy clean (425 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py green (147 passed with the three new test files); tests/test_event_facts.py 13 passed | 2026-11-24 | Red shown by taking the module away (collection error on `src.reporting.event_facts`); the tests were written first, run only after the code. Rulings: (1) `monthly_opex` moves a holiday third Friday to the session before it (2026-06-19 Juneteenth lists 2026-06-18), `third_friday` itself stays the plain third Friday as specified. Cost if wrong: one opex line a day off in a holiday month; (2) facts sort by (date, kind order unresolved < macro < opex < earnings < exdiv, key); an overdue print dates at its own ET day so it sorts first; (3) a news.db econ row joins a calendar event when its ET date and HH:MM equal the event's and its playbook key is in the kind's family (cpi/core_cpi, pce/core_pce, nfp/unemployment/avg_hourly_earnings, fomc_rate, ppi, retail_sales) or its title holds the kind's word; consensus, forecast and previous are shown with their title; (4) `values` hold counts and quantities (days, implied %, medians, the numbers parsed from consensus/forecast/previous), never calendar dates or HH:MM; (5) `realised_moves` also skips a date whose before- or after-close is more than 5 calendar days from it (a hole in the data would otherwise read as a move); (6) the realised moves' closes are `load_bars(symbol, 800)` after a `get_ohlcv` top-up of the store, and `price_history` holds about one year, so most names show 3-4 reports, not 8: the line says `last <k>`; (7) the unresolved list reads from `now - actuals_lookback_days` and applies R-C6's 30-minute rule, so it shows the same events the news service alerts on; a missing or unreadable news.db leaves consensus and overdue prints out and says so in the note; (8) `src.news` is imported inside `_econ_rows` only (readonly session + queries). Extra tests: `test_monthly_opex_lists_each_month_in_range`, `test_a_holiday_third_friday_moves_to_the_thursday`, `test_earnings_outside_the_window_or_past_are_left_out`, `test_exdividend_is_shown`, `test_consensus_comes_from_news_db_only_at_the_same_time`, `test_a_missing_news_db_is_named_in_the_note`. Cost if wrong: a label or a line's wording, never a gate |
| Task 10: Per-name facts | done | see git log | G1 6,806 passed / 1 skipped / 0 failed (the shared run above); G2 ruff clean and format clean; G3 mypy clean (425 files); G4 fence files green (147 passed); tests/test_name_facts.py 10 passed | 2026-11-24 | Red shown by taking the module away (collection error on `src.reporting.name_facts`). Rulings: (1) `iv_rank` ranks the newest stored IV against the min and max of the last 252 stored IVs, clamped to 0-100, `None` under 126 or a flat range; the loader passes the newest stored IV as today (no live chain); (2) the close, SMAs and ATR come from the stored daily bars (`load_bars(symbol, 400)`), so the NAMES close is the last settled close, not live; the same `as_of` rule and the same morning-staleness concern as Task 8 ruling (3); (3) supports are `support_levels(frame, spot=close, atr=ATR14, broken_atr=get_regime_cfg().ladder.broken_atr)` (the scale-in ladder's own call, up to three, nearest first, `level=True`; each shows the gap in percent and ATRs); (4) 8-Ks: `filings_between(session, names, today-30d, today)`, form exactly `8-K`, newest first (so a size trim drops the oldest), uncapped per name, items shown as given or `no item tags`; the item numbers are in `values`; a missing or unreadable research.db leaves them out and the note says `8-Ks (research.db)`; (5) a name with no stored bars is left out and named in the note, and a block with no name read has `as_of=None` (reads stale, shows no fact); (6) `build_names_block(now, names)` has no extra parameter. Extra tests beyond the plan's list: `test_iv_rank_reads_the_last_252_only`, `test_atr14_reuses_the_technicals_series`, `test_a_name_with_no_prices_is_named_in_the_note`, `test_block_shape`. Cost if wrong: a label or a line's wording, never a gate |
| Task 11: News side: retail sales, missing actuals, dossier priority | done | see git log | G1 6,817 passed / 1 skipped / 0 failed (+11); G2 ruff clean and format clean on the touched files; G3 mypy clean (425 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py, with `tests/test_spreads*.py`, `tests/test_news*.py`, `tests/test_dossier*.py` 1,237 passed; **Section C exit gate** (`test_market_state test_event_facts test_name_facts test_news_missing_actuals test_news_dossier_priority test_macro_calendar test_mastermind_b1_fence`) green | 2026-11-24 | **R-C5 done, two reads agreed:** `https://www.census.gov/retail/release_schedule.html` was read twice through WebFetch with two different prompts (the first listed every Advance Monthly Retail Trade date, the second quoted the table rows verbatim from 2026-11-21 on) and both gave the same thirteen dates, all at 8:30: 2026-12-16, 2027-01-15, 02-17, 03-16, 04-16, 05-14, 06-16, 07-16, 08-16, 09-16, 10-15, 11-16, 12-15 (every one a weekday). The first read also listed 2026-11-17, which is before the calendar's range, so it is not recorded; the page lists the release for the December 2027 data month as "to be announced", so there is no January 2028 row. The file header names the source and the read date and says a human spot-check against census.gov is still owed (Operator to-do 5). Both reads were of the same summarising fetch tool, as the BLS rows were. Cost if wrong: a retail-sales row a day off shows on the EVENTS block and nothing else (spreads blocks nothing new: `spreads.risk.events.calendar_block` keeps its own `Literal` of five kinds, unchanged). Rulings: (1) the plan names `Collectors.overdue_actuals`; the class is `Collector`, the method is there; (2) the service's `_alert_missing_actuals` runs on every econ-actuals poll (after `refresh_econ_actuals`, before the early return on no new actuals), does nothing when there is no publisher (and writes no marker then), and writes the `actual_missing:<event_key>` marker after the send whether or not the send returned an id (a Telegram outage then costs one lost warning, never a message every fast poll); (3) `order_due(items, *, near=None)` keeps its one-argument form so the two existing order tests are untouched; `dossier.events_within(session, symbols, latest, today)` computes `near` from `earnings_events` in the next 10 days and from a dossier fact labelled ex-dividend whose display holds an ISO date (the dossier carries no such fact today, so only earnings fire; the hook is for when one is added), and `build_dossier_prose` calls it once after `due` is built; (4) the existing `tests/test_macro_calendar.py` assertions that listed five kinds, three source hosts and the December 2026 order were widened for RETAIL; two tests added (`test_retail_is_a_kind`, `test_the_calendar_still_loads_sorted`); (5) red shown for the six missing-actuals and three priority tests (8 failed on the missing methods, one more on the old signature); the macro tests were written after the calendar change, not run red. Extra tests: `test_overdue_actuals_stays_inside_the_look_back`, `test_no_publisher_alerts_nothing_and_marks_nothing`, `test_the_old_order_is_unchanged_without_events`, `test_events_within_ten_days_reads_earnings_and_a_dossier_ex_dividend`. Cost if wrong: one extra Telegram line on a late feed; a reorder of the dossier queue only |
| Section D entry | done | 8cb283f | Section C exit gate green (163 passed incl. fences; ruff/mypy clean; orchestrator-verified); `run1_line` imports; `_NUM` at news/grounding.py:12; operator said continue D and E. Before D: R-D2a (daily limit counts trading time) ruled and built, 8cb283f | 2026-11-25 | R-D2a: Monday-morning staleness fix; cost if wrong: a block shown one non-trading day later than strict 26 h |
| Task 12: The track record | done | see git log | G1 6,844 passed / 1 skipped / 0 failed (+24 over the 6,820 baseline; the 23 new tests plus one earlier addition); G2 ruff clean and format clean on the touched files; G3 mypy clean (426 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 109 passed; tests/test_track_record_block.py 7 and tests/test_track_record_loader.py 16 passed | 2026-11-25 | Red shown (collection ImportError on `src.reporting.track_record`). The plan's pure core was copied unchanged; the loader was written to the stated behaviour. **R-D2a: the block is `DAILY`, so a block built after Friday's close reads fresh on Monday morning and stale on Tuesday evening (tested).** Rulings: (1) **`as_of` is the later of the last session close at or before `now` and the newest closed leg's close (orchestrator-approved 2026-11-25).** The plan's "the newest closed leg's close or the scoreboard's day" read as the leg alone would withhold the whole block, summary included, after any quiet 26 trading hours, against §8.5 "the account summary, always". Cost if wrong: a block that cannot go stale in a call that builds it, or one withheld a little early; (2) the run is `run_boundary.current()` (Run 2 today) for the scoreboard and the legs, and legs are also filtered by the boundary instant (`opened_at >= boundary.at`) on top of `build_legs(since=boundary.day)`, since the day filter is by ET date and a Run 1 trade opened on the boundary day before the boundary instant would pass it. Cost if wrong: none; (3) a cell's strategy is taken from the leg's right (put `csp`, call `cc`), so a roll's new short is labelled by its right; a name has one class, in R-D1's order (leveraged, index, tech_linked, other). Cost if wrong: a cell grouping, display only; (4) the sizing line reads `SizingActionRow` directly (`src/reporting/` may not name the reasoning-layer package, so `summarize` cannot be imported): resolved rows created at or after the boundary, kind not `claude_cut*` (excluded always: B1 never reaches 100 resolved), a `cc_breakout_floor` row whose covered call was sold that ET day left out as the report leaves it out; with no resolved action the line reads `0 resolved actions` with no dollar figure. Cost if wrong: one line's figure; (5) the block's facts are the three summary lines, the Run 1 line and the cells; `dropped` is the size limit's drops; the note carries `unavailable: ...` and `N cell(s) under n=10 not shown` (the pure renderer's trailing line is not a fact); the loader shrinks `render_track`'s budget until the rendered block (header, ids, note, dropped line) fits `max_tokens` and 40 lines; no run boundary gives `as_of=None` (reads stale, shows nothing). Cost if wrong: a cell fewer than the pure renderer alone would show; (6) the plan's docstring pointer to a nonexistent `track_record_facts` now says "the loader at the bottom of this module"; Run 1 fact values are the `%` figures in its line (dates excluded, as in the event facts); the scoreboard is not cached (Task 15 may); `build_legs(session_scope, ...)` carries the same `# type: ignore[arg-type]` as `eod_facts.py`; docs left to Task 29 as in Tasks 1-11; (7) tests beyond the plan's five loader tests: zero-trades and unknown-scoreboard lines, an unresolved and a pre-run sizing row, cells split by strategy and regime, a class cell, a cell's own sizing annotation, an assigned leg, the 700-token and 40-line limits, the weekend and holiday freshness, a later-closing leg, no boundary. Cost if wrong: none |
| Task 13: Grounding, shared | done | see git log | G1 6,848 passed / 1 skipped / 0 failed (+4: the three grounding tests and the fence test); G2 ruff clean and format clean on the touched files; G3 mypy clean (427 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 110 passed; tests/test_fact_layer_core.py, tests/test_news_grounding.py, tests/test_dossier_*.py and tests/test_news_picture*.py 355 passed with the fence file (the news tests unchanged) | 2026-11-25 | Red shown (collection ModuleNotFoundError on `src.common.grounding`). `src/common/grounding.py` copied as written. `src/news/grounding.py` now imports `NUM, SENT, extract_numbers, grounded` from it and keeps `_NUM, _SENT = NUM, SENT`; its own `extract_numbers` / `grounded` bodies are removed, and `src/news/dossier.py:65`, `src/news/explain.py:16` and `src/news/picture.py:54` are untouched (they still import the same names from `src.news.grounding`). Rulings: (1) `grounded` takes an `Iterable[float]` where the news copy took a `list[float]`: a superset, every existing call still works. Cost if wrong: none; (2) `FACT_ID` is defined here for Tasks 15 and 16 and nothing reads it yet; (3) the fence test allows `__future__`, `re`, `collections.abc`, `dataclasses` and `src.common.fact_types` and nothing else. Cost if wrong: none |
| Task 14: Freshness on the existing blocks | done | see git log | G1 6,854 passed / 1 skipped / 0 failed (+6); G2 ruff clean and format clean on the touched files; G3 mypy clean (427 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 110 passed; tests/test_claude*.py, test_strategist*.py, test_dossier_*.py, test_picture*.py, test_news_picture*.py with the Section D files 633 passed; **Section D exit gate** (`test_track_record_block test_track_record_loader test_fact_layer_core test_news_grounding test_strategist_picture test_dossier_*`) green | 2026-11-25 | Red shown (4 of the 5 new tests failed; `test_a_name_without_prose_dates_is_not_marked_stale` was green at once, an invariant over code that already complied). Rulings: (1) **dossier prose = `story`, `story_evidence`, `reported` and `events`, everything `prose_at` dates (orchestrator-accepted 2026-11-25); the facts, health, health_why, sentiment and the profile (dated by its own `profile_at`) stay.** Cost if wrong: a withheld dossier shows its Python facts only; (2) weekdays are counted strictly after the prose's ET day, up to and including now's (no holiday calendar: "weekdays", as the plan says), stale when more than 3: Friday prose is fresh through Wednesday and withheld from Thursday; (3) the label is one line under the name's header, `(prose STALE since <ET date>; not shown)`, and the block's first line reads `=== NAME NOTES === (the prose below is written by a language model and dated; it is not a Python fact)`; (4) `dossier_context` now renders per name through `render_dossier` (public) and joins them, so a withheld name can have the renderer's own `PROSE IS STALE` line switched off (`_NO_AGE_LABEL_HOURS`) and its label put in its place; `_HEADER` repeats the neutral renderer's header and `test_the_block_header_is_the_neutral_renderers_header` keeps the two equal; the neutral `dossier_text.py` and `picture_text.py` are untouched, so every other reader is unchanged; (5) a picture older than 6 h (wall-clock, a non-`DAILY` limit) renders `=== MARKET PICTURE (STALE since <UTC time>; not shown) ===` from `render_block`; a younger one whose rebuild failed still shows the neutral `PICTURE IS STALE` line; `None` still reads `(unavailable)`; (6) **noted, not changed:** `picture_key` and `prose_key` (the review-reuse fingerprints) do not change when a picture or prose crosses its limit, as they did not at the old 26 h label; the plan does not ask for it. Cost if wrong: a reused review may have read a picture or prose that would now be withheld. Extra tests: no-prose-date name, header equality |
| Section E entry | done | | Section D exit gate green (475 passed incl. all fences; ruff clean; mypy 427 files; orchestrator-verified; implementers' full G1 6,854 passed); the five `build_*_block` imports exit 0; two `PROMPT_VERSION` lines; `handle_close_short` at :576; operator said continue D and E | 2026-11-25 | none |
| Task 15: The fact context in both reviews | done | see git log | G1 6,869 passed / 1 skipped / 0 failed (+15); G2 ruff clean and format clean on the touched files; G3 mypy clean (427 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 112 passed; tests/test_fact_context.py 17 passed. **Ceiling counts** (`-s -k ceiling`, every block stubbed far over its budget): review 2,904 tokens (limit 3,000), roll 1,894 (limit 2,000) | 2026-11-25 | Red shown (collection ImportError on `src.claude.fact_context`, module taken away). Rulings: (1) **the ceiling counts everything the fact layer adds, FACT_RULES included**: the block budgets (R-E1's 800/400/300/400/1,100 and 500/300/200/300/700) are scaled by (ceiling - rules - separators) / sum, so BOOK is about 760 not 800; the test `tokens <= 3000` is the literal ceiling. Cost if wrong: about 5% fewer facts in each block; (2) **with `claude.facts.enabled: false` the review prompt reads as before except that the retired `=== YOUR BOOK ===` block (R-B4) is gone**: the rubric's evidence line and the schema's evidence line keep their old wording unless a `fact_block` is given (`strategist.build_prompt`), the roll prompt adds nothing; the `PROMPT_VERSION`s are bumped regardless (`2026-11-25.1` both). Cost if wrong: none; (3) **the local Ollama reviewer lost its book block** (R-E2 gives it no fact block and `book_context` is deleted; `book_block` is out of `build_prompt`, `runner`, `ollama_runner`). Cost if wrong: Ollama reviews with no book, as the spec rules; (4) the runner builds the context only on the CLI path and only when `claude.facts.enabled is True` (an exact bool, `_facts_enabled`, so a test double's config reads off); on `cli_then_ollama` it is built before the CLI call and discarded if the call falls back. Names are the reviewed underlyings (a roll: the one underlying), not the old block's sector-related names; (5) `_build_review_context(candidates, positions, spots)` keeps its unused `positions` / `spots` parameters so no caller changes; (6) `src/api/claude_calls.py`: the `trade_review` tile's "Your book" becomes `Block("Facts", "=== BOOK", "src/claude/fact_context.py")` (the plan's `BOOK · MARKET STATE · ...` is not a banner of any prompt, so the render test could never see it; `=== BOOK` is, and the module docstring holds it) and the `roll_review` tile gains the same block, since the roll prompt now carries it; `test_the_tiles_are_the_seven_calls_with_the_plans_blocks` and `test_claude_calls_render.py` updated; the web fixtures under `web/` are static and untouched; (7) tests moved: the three `render_book` tests are deleted with the module, the stop-out test is ported to `tests/test_fact_context.py` against `book_facts.load_stopouts` (plus the no-snapshot `close:` path), and `test_stopouts_are_ported_unchanged` no longer imports the deleted module: the two functions were compared by source text before the deletion (identical, `_STOPOUT_DAYS` 5 both). Two fence tests added to `tests/test_mastermind_b1_fence.py` and `src.claude.fact_context` added to `test_eval_skills._ENRICHMENT_ONLY`. Docs left to Task 29. Cost if wrong: none; display and prompt text only |
| Task 16: Review outcomes and the structured roll review | done | see git log | G1 6,896 passed / 1 skipped / 0 failed (+27); G2 ruff clean and format clean on the touched files; G3 mypy clean (429 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py green; tests/test_review_outcomes.py 11 and tests/test_roll_review_structured.py 16 passed; the Section E test list that exists so far (fact_context, review_outcomes, roll_review_structured, strategist*, roll*, claude*, scan*, monitor*) green | 2026-11-25 | **Red not shown:** the code was written before the two test files (the runner refactor had to compile before any test could import `ReviewCall`); the tests were then run green and read for teeth (the unshown-id, ungrounded-sentence, mismatch and monitor tests each assert a value only the new code produces). R-D3 and R-E3 as written. Rulings: (1) `review_candidates_call` / `review_roll_call` are the dispatchers and `review_candidates` / `review_roll` return their `.reviews` / `.review`; the CLI outcome functions keep their tuple returns and take an optional `prompt_sink` (the grounding needs the prompt text); `ollama_runner.review_candidates` and `review_roll` gained the same `prompt_sink` parameter (passed only when facts are on). `ReviewCall` also carries `n_requested` (the plan's field list had none and `review_outcomes` needs it). (2) **Grounding and id filtering run only with `claude.facts.enabled`**, so facts off leaves a review exactly as the model wrote it; the stamp and the outcome row are recorded either way. With facts on: a fact-layer id (`BK3`) is valid only when the context shows it, any other id (`F3`, `N2`, `META:F3`) when it appears in the prompt text; the references for numbers are every number the prompt shows (`extract_numbers` over the prompt) plus the shown facts' values. (3) the usage-limit message now maps to error `usage_limit` (was `cli_error`) in `_run_cli_outcome` and the review CLI outcome; `should_fall_back` is unchanged and treats it like `cli_error`; three tests updated for the new cause. (4) on a `cli_then_ollama` fallback the call's `backend` is `ollama`, its `error` is the CLI's cause and its `ctx` is empty (Ollama saw no facts); a pure-Ollama call with no review reads `no_review` (or `disabled`). (5) the roll prompt asks for `stance` only when a fact block and a proposal are given, and for `evidence` when a fact block is given, so facts off keeps today's roll schema. (6) `family()` sends anything not `roll` or `close` (including an unrecognised recommendation) to `hold`. (7) the scan records an outcome for the full-universe review only (`review_candidates_call` in `run_scan`); the `/scan TICKER` path and the info-alert review keep the list-returning functions and record nothing; a reused (S5) review gets no stamp columns. (8) `roll_answers.record_decision` returns the row id; the monitor writes the outcome after the review returns and the `roll_reviews` row only when a review came back, with the decision's `answer_id`. (9) tests that stood in for `review_candidates` on the full-scan path now stand in for `review_candidates_call` (`tests/review_call_helpers.py`: `review_call`, `roll_call`, `as_call`) and the monitor tests patch `review_roll_call`. Cost if wrong: an outcome row missing for a ticker scan; a sentence dropped from a card that cites a number the prompt did not show |
| Task 17: X1 tap-only proposals | done | see git log | G1 6,925 passed / 1 skipped / 0 failed (+29); G2 ruff clean and format clean on the touched files; G3 mypy clean (430 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py green; tests/test_x1_proposals.py 29 passed; **Section E exit gate** (`test_fact_context test_review_outcomes test_roll_review_structured test_x1_proposals test_strategist* test_roll* test_claude* test_scan* test_monitor*` with config-key, write-path and retention tests and the fence files) 818 passed | 2026-11-25 | Red shown (collection ImportError, `src/storage/x1_proposals.py` taken away). R-E4 as written; Review Focus 5 is `test_a_tap_on_a_closed_short_records_not_open` (no order sent, row `not_open`). Rulings: (1) `decide` returns `(None, False, None)` when the families agree or Claude says `roll`; a disagreement that is not shown keeps its `close` / `hold` proposal with the reason (the plan's "None proposal when ... the backend is not cli (then `suppressed=\"ollama\"` is recorded only if a disagreement existed)" is read so: the row exists to be recorded); check order ollama, ungrounded, no_tap, cap; `no_tap` is a `hold` against a `close` policy or an auto-approved roll (a `close` proposal against an auto-approved roll is still shown). (2) **an auto-approved roll's card has no roll buttons, so a shown X1 close adds its button alone** (`_decision_markup(..., auto=True, x1=...)`); the plan only says "beside the existing buttons". Cost if wrong: one tappable button on a card that otherwise has none. **Corrected by the whole-branch review (C1, 2026-11-25): the close path's own idempotency does NOT block a second close against a roll** (`_close_blocked` looks only at orders under the close candidate id, and a roll combo's `OrderRow` carries the NEW leg's candidate id), so the X1 button and the roll could both buy back the same short. Fixed in the fix pass: see R-E4a. (3) with `monitor.roll_execution_enabled` false there is no markup at all and the card says "the buttons are off" (`format_roll_decision(x1_buttons=False)`); the proposal is still recorded as shown. (4) `claude.x1_max_per_day` is `Field(default=3, ge=0)`, in `config/examples/settings.yaml` under `claude:`. (5) the tap handler marks `failed` when the broker is not connected, `not_open`, `no_quote`, else the close result (`filled` / `partial` / `working` / `skipped`, anything else `failed`); an unauthorised tap marks nothing; an old `close_short:<conId>` callback is unchanged and passes `note=""`. (6) `X1ProposalRow` carries `day` (ET `Date`) for the per-day cap; `shown_today` counts shown rows only. Nothing here places an order: the proposal is a record and a button, the tap goes through `close_short_position` with `CloseReason.DEFENSIVE` and `note="x1:<id>"`. Docs left to Task 29. Cost if wrong: one extra button a human may ignore |
| Section F entry | done | | Section E exit gate green (786 passed incl. all fences; ruff clean; mypy 430 files; orchestrator-verified; implementer's full G1 6,925 passed); `latest_window` and `family` import; `_rules_mark` found; operator said continue to the end (Sections F-J, then review and fix pass; merge/push still asks) | 2026-11-25 | none |
| Task 18: The shared valuation | done | see git log | G1 6,931 passed / 1 skipped / 0 failed (+6); G2 ruff clean and format clean on the touched files; G3 mypy clean (431 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 112 passed; tests/test_episode_valuation.py 6 passed, tests/test_sizing_counterfactual.py (47 tests, unchanged) and tests/test_api_pnl_sizing.py green | 2026-11-25 | Red shown (collection ModuleNotFoundError on `src.claude.eval.valuation`). `valuation.py` and the `_rules_mark` body copied as written; the five now-unused imports were tidied (`bs_price` is no longer imported by `sizing_counterfactual`, `rules_value` is). Rulings: (1) `_rules_mark` keeps its `expiry_pnl` parameter (the call site is unchanged) but no longer reads it: `rules_value` computes the same expiry value itself, so a row whose entry IV is missing still returns None and one whose expiry has settled still returns the expiry value; `_expiry_close` and `_intrinsic` in `sizing_counterfactual` are left in place (the plan changes `_rules_mark` only). (2) `src/claude/eval/valuation.py` imports `src.engine.capital.risk_units`: the eval package may read the engine (the fence stops the engine reaching `eval/`, and `test_skills_never_reach_the_engine` stays green). Cost if wrong: none to any gate; a duplicated expiry helper, no behaviour difference |
| Task 19: The episode statistics | done | see git log | G1 6,937 passed / 1 skipped / 0 failed (+6); G2 ruff clean and format clean on the touched files; G3 mypy clean (432 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 112 passed; tests/test_episode_stats.py 6 passed (about 1 s) | 2026-11-25 | Red shown (collection ModuleNotFoundError on `src.claude.eval.episode_stats`). The test file and the module were extracted programmatically from the plan (the prototyped text is exact), with one edit: the module docstring's pointer to `docs/superpowers/specs/2026-11-20-mastermind-b1-preregistration.md` (a file that does not exist) now names R-G1's `docs/runs/run-2/preregistration-mastermind-b1.md`, written by Task 22. No code line changed. Cost if wrong: none; a docstring |
| Task 20: The episode recorder | done | see git log | G1 6,972 passed / 1 skipped / 0 failed (+35: 32 in tests/test_episodes.py, 3 fence tests); G2 ruff clean and format clean on the touched files; G3 mypy clean (433 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 115 passed; `tests/test_episodes.py tests/test_eod*.py tests/test_eval_skills.py tests/test_regime_fence.py` green | 2026-11-25 | Red shown for the module (collection ImportError with `episodes.py` moved away) and for the EOD wiring test (it failed until the two calls were added); a mutation pass broke the stacking rule, the boundary floor, the roll agreement mapping and the unsettled-expiry wait one at a time and each was caught (dropping the key pre-check is caught by the table's unique key, not by a test). Where the plan is silent I read it as follows (none is a gate or a size; each is a label or a record choice): (1) **`PREREG_VERSION = "b1-v1"` is defined in `episodes.py`** (the recorder needs it in this task and the report is Task 21), and Task 21's `episode_report` re-exports it; the plan said the report module defines it. Cost if wrong: none; one import path. (2) **Entry**: B is the candidate payload's `contracts`; the review is the newest `claude_reviews` row of that ET day; a CLI `max_contracts` outside `0..B` is `invalid` (R-F6; the plan names the cause without defining it), no review reads the outcome row's `error` else `no_review`; `ollama` and an unstamped backend are missing; roll candidates and non-CSPs are skipped; an entry with no entry IV never resolves (`rules_value` is None: never zero). Cost if wrong: an episode counted under a different cause. (3) **Roll**: one episode per short per ET day, the first non-`defer` `source=policy` decision (a deferral decides nothing); its inputs come from the newest `roll_answers` mark within 30 minutes (mid, IV x 100) and the newest `portfolio_snapshots` position within a day (strike, expiry, qty, credit = |avg_cost| / 100), a roll's new leg from its approval's frozen candidate; a decision with no mark or position is not recorded (logged only). Claude's pick is `policy` when its derived family equals the policy's (so the stats' departure test `claude != baseline` is right), else its family; `roll` against a non-roll policy is `off_menu`; no review looks for the call's `review_outcomes` row within 15 minutes (its `error`, else `no_review`), none: `not_asked`. The `hold` item is the profit-take walk on the original credit with no loss line (R-F2 names none). Cost if wrong: a roll missing or labelled differently. (4) **Realised replacement (R-F2) is built for a taken `roll` only** (the approval's order filled, the old short's BUY fills and the new short's realised lot value); a taken `close` or `hold` keeps its shadow value because nothing links a fill to the decision. **Open question for the operator**: say if close/hold realisation is wanted. Cost if wrong: a taken close is valued at the decision mid, not its fill. (5) **blocked** copies the resolved `sizing_actions` shadow pair (`sent` is 0, `deterministic` the withheld contracts' value) and **repair** follows the proposal's `shadow_value`, refreshed at each EOD (a re-marked value would otherwise freeze at day 0); neither is asked, both read `not_asked`. A row with a missing value under either rule is not loaded for scoring. (6) `load_all` (episode, window, cause) was added beside the plan's `load_episodes` because the report needs the window and the cause. (7) the recorder takes only `ledger.updated_at >= the run 2 boundary instant`; `run` is the newest run whose boundary is at or before it. Three fence tests added to tests/test_mastermind_b1_fence.py (one writer of the table, the trading path never names it, `episode_stats` is pure). Docs left to Task 29 |
| Task 21: The episode report | done | see git log | G1 6,985 passed / 1 skipped / 0 failed (+13); G2 ruff clean and format clean on the touched files; G3 mypy clean (434 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 115 passed; `py_compile scripts/episode_report.py` ok; **Section F exit gate** (`test_episode_valuation test_episode_stats test_episodes test_episode_report test_sizing_counterfactual test_eval_skills`) 109 passed | 2026-11-25 | Red shown (collection ImportError with no `episode_report` module). The CLI was also run once against an empty scratch copy of the database (`Config.db_url_abs` patched, `adjusted_closes` stubbed) and prints `bars_met: false` and the two paths, which is the Section G entry check. A mutation pass (the window bar, the leg classifier, the expiry-sign bar, the scored-only window) was caught by a test each, after two tests were added for the last two (a record that wins under the rules and loses under the expiry marks; a failed call's episode must not make the window mixed). Rulings where the plan is silent (display and record only; no gate, weight or size): (1) **`PREREG_VERSION` is imported from `episodes.py`** (Task 20 ruling 1), so `episode_report.PREREG_VERSION` is `"b1-v1"` but is not defined in that module. (2) `build_report` reads `episodes.load_all` (episode, window, cause) and takes a keyword-only `resamples` (default 2,000, the pre-registered count; the tests use fewer); the CLI takes `--out-dir` beside `--lever`, `--since` (default run 2's boundary day, else today) and `--until` (today, ET). (3) `window` is the single window of the **scored** episodes (the ones Claude's version made a pick for), `"mixed"` when they span more than one, None when none scored; an episode whose call failed carries no pick and so names no window. (4) The bars are `episodes_ge_100` (scored), `lower_gt_0_vs_<control>` for each of baseline, placebo, dumb and skip, `expiry_sign_agrees` (each control's expiry-valued point edge has the same non-zero sign as its rules-valued one), `down_leg_ge_10`, `up_or_calm_leg_ge_10` and `one_window`. `edges[control].expiry_sign` is the sign of the expiry-valued point edge. (5) Legs: the 50/50 SPY and QQQ benchmark (`scoreboard.benchmark_returns` over `benchmark_view.adjusted_closes`, 60 calendar days of look-back) classifies each session in the period by the trailing 20-session return ending the session before (at or below -3% down, else up-or-calm, as `legs_excess` does); `legs` is the longest run of each in sessions, both None when the benchmark cannot be read (never a pass). (6) `mandate` counts the stored `mandate_days` states in the period; the text file is what a sign-off hashes, named `episode-report_<lever>_<since>_<until>.{json,txt}`. Docs (SETUP scripts table, ARCHITECTURE) left to Task 29. Cost if wrong: a bar's wording or the legs' count, read by a human before any sign-off |
| Section G entry | done | | Section F exit gate green (219 passed incl. fences; ruff clean; mypy 434 files; orchestrator-verified; implementer's full G1 6,985 passed); `scripts.episode_report --lever cut` prints `bars_met: false` (its output files in the untracked `data/episode_reports/` removed, not committed); `cut_applies` at :937; `enforce_live_autonomy_evidence()` is at :2604, not :2580 (Section E added lines above it; same call). Operator said continue to the end | 2026-11-25 | Ruling (Section F's open question): realised-value replacement of a taken `close` or `hold` stays deferred, the shadow value at the decision mid stands (no stored link ties a fill to the decision; adding one is a new write path on the trading side); cost if wrong: taken closes/holds are valued at the decision mid, not the fill. Ruling: the plan's "operator has read the pre-registration" stop after Section G is carried to the merge question, since the pre-registration binds nothing until the merge restart opens the record window |
| Task 22: The demotion simulation and the pre-registration | done | see git log | G1 6,989 passed / 1 skipped / 0 failed (+4); G2 ruff clean and format clean on the touched files; G3 mypy clean (435 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 115 passed; tests/test_demotion_sim.py 4 passed (about 1 s) | 2026-11-25 | Red shown (collection ModuleNotFoundError on `src.claude.eval.demotion_sim`). The test file and `demotion_sim.py` copied as written. The Step 4 table at 20,000 trials, seed 1, matches the plan's expected figures exactly (good lever 26 weeks: (0.90, 10) 0.141 / 0.144, (0.95, 20) 0.044 / 0.049; harmful (0.95, 20) 0.245 / 0.465) and is pasted into the pre-registration's section 11, with the zero-edge rows as well. `docs/runs/run-2/preregistration-mastermind-b1.md` (version `b1-v1`) has the plan's fourteen sections in order, each value once, with R-G5, R-H1 and R-H2 verbatim; sections 4 to 8 restate R-F2 to R-F5 (formula, units, the 1:1 tail rate, the baseline's risk-unit-days as the denominator, controls, 2,000 resamples, seed 20261120, the legs of Plan A's R-C4). Rulings: (1) the header names the two `PREREG_VERSION` carriers (`claude_rungs.py`, written by Task 23 in the next commit, and `episodes.py`); (2) section 5 states the two-sign rule once, where the valuation is, and section 7 the bar (the controls, not zero). Cost if wrong: wording of a document the operator reads; once the B1 restart opens the window a change is a new version file. Docs (ARCHITECTURE.md folder guide) left to Task 29 as in Tasks 1-21 |
| Task 23: Rung storage and promotion blockers | done | see git log | G1 7,015 passed / 1 skipped / 0 failed (+26: 22 in tests/test_claude_rungs.py, 4 fence tests); G2 ruff clean and format clean on the touched files; G3 mypy clean (436 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 119 passed; `py_compile scripts/claude_rungs.py` ok | 2026-11-25 | Red shown (collection ImportError on `src.storage.claude_rungs`; three of the four fence tests failed before the module existed). The plan's test file and module were extracted programmatically (the prototyped text is exact), then the changes below. **Deviation, a defect in the plan's block, not a design choice:** `_evidence_blockers` compared `report["window"]` with `review_outcomes.latest_window(kind)` for equality, but the report's window is the episode rows' window, which carries five keys (`prereg_version` besides model, effort, prompt_hash, context_version) while `latest_window` returns the four stamp keys, so a real report could never equal it and every promotion would have been blocked as "the report's window is not the current window" (the plan's tests pass only because they use `window: None` against an empty table). Added `_stamp()`: both sides are reduced to the four stamp keys before the comparison; the pre-registration version stays its own check (`report.prereg_version`). Tested by `test_the_window_check_compares_the_stamp_keys_only` (match, a changed prompt hash, no review yet). Cost if wrong: if a later session wants the five-key form, `_stamp` is one function; the failure mode of either reading is a blocked promotion, never an applied one. Other rulings: (1) `ClaudeRungsCfg` and the `settings.yaml` example block as written, `ClaudeCfg.rungs` after `facts`; `src/storage/claude_rungs.py` added to `tests/test_regime_fence.py`'s DETERMINISTIC list (and asserted by `test_the_rung_module_is_on_the_regime_fence_list`); (2) the CLI (`scripts/claude_rungs.py`: `show`, `promote`, `demote`, `sign-off`) sends no Telegram notice and imports no `scripts.run_*`; `promote` prints its blockers and writes nothing while any exist even with `--yes`; `sign-off` also takes `--yes`; an unreadable or missing report file is an error line and exit 1; (3) the fence test for the rung keys looks for the bare substrings `claude_rung:` and `claude_rung_evidence:` in every file under `src/` and `scripts/` other than the module (the plan's quoted form would let an f-string through); (4) tests beyond the plan's list: window stamp keys, a lever with no call has no window, a target that is not a rung and an unknown lever, an unreadable row reads R0, live promotion needs `apply_live`, the config ships empty and 2500, the slow breaker demotes too, an operator halt is not a breaker, the CLI test, and the fence tests `test_the_prereg_versions_agree` and `test_the_rung_module_is_on_the_regime_fence_list`. Nothing reads a rung yet (Task 24 wires the sender). Docs left to Task 29. Cost if wrong: a label or a message; no lever is promoted by this commit |
| Task 24: Rung reads, startup re-validation, automatic demotion | done | see git log | G1 7,039 passed / 1 skipped / 0 failed (+24, all in tests/test_claude_rungs_wiring.py); G2 ruff clean and format clean on the touched files; G3 mypy clean (436 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 119 passed; **Section G exit gate** (`tests/test_demotion_sim.py test_claude_rungs.py test_claude_rungs_wiring.py test_claude_cut.py test_regime_limits*.py`) 139 passed; the pre-registration file `docs/runs/run-2/preregistration-mastermind-b1.md` exists in the branch (the operator's read of it is carried to the merge question) | 2026-11-25 | Red shown (23 of the 24 new tests failed; the one green, `test_a_cut_at_r1_applies_as_before`, is the unchanged path). A mutation pass (the sender passing `rung_applied=True` always) failed three tests and was reverted. R-G6 and the Task 24 interfaces as written. Rulings: (1) `cut_applies(..., rung_applied: bool = True)` returns `(False, "rung_r0")` first; the engine module imports nothing new and its text never names the rung module (fence). The sender reads `claude_rungs.applies("cut")` once per auto-queue call, inside the same guard as the cut config read, and passes the bool into `_plan_claude_cut`; an unreadable rung reads R0 (tested), so a failed read records the cut, never applies it. The reason string starts `rung_r0:` and the row is `claude_cut_unapplied` exactly as for `paper_record_only`; a cut to zero at R0 still sends the order. (2) Startup: `approval_service._enforce_live_rungs_at_startup()` runs right after the autonomy-evidence check in `_run_service`, logs a warning and sends the plan's notice text. (3) Intraday: the loop has no breaker-evaluation step of its own (breakers are evaluated at approval, scan and monitor and persist the halt), so `_demote_rungs_on_breaker()` runs each cycle after the profit-take and loss-exit checks and before the capital release, which reads the halt as the breakers left it; one notice naming the levers that changed. (4) EOD: `eod_report._demote_rungs_from_the_record(today)` runs after `resolve_episodes` in its own guard: the breaker rule, then for each of `cut` / `entry` and `exits` / `roll` that is above R0, the posterior rule and then the tail rule over the resolved episodes since run 2's boundary day; a lever already at R0 is skipped (nothing to take away, no bootstrap run), so `exits` is untouched in B1. Notices carry the lever, the rule and the numbers. (5) `inputs["applied"]`: an entry is true when a `claude_cut` sizing action on the candidate that ET day sent fewer contracts than the deterministic size; a record-only cut, a later review that kept the size, another day's cut and no action are false; rolls are false. `Loaded` gained a trailing `applied: bool = False` (existing constructors unchanged) and `episodes.worst_applied_loss(loaded)` is the tail rule's input (the largest baseline-minus-Claude rules value over applied scored episodes, None when there are none). (6) The posterior rule reads every scored episode of the lever since the boundary (applied or not), as the plan's text says; only the tail rule is limited to applied ones. Cost if wrong: a lever demoted a little earlier or later than an applied-only posterior would; demotion is reversible only by a signed promotion. (7) The wiring tests import `_Harness`, `_csp`, `_review` from `tests/test_claude_cut.py` and the entry and roll seeds from `tests/test_episodes.py` rather than copy them. Concerns, not decided here: the posterior and tail rules read episodes of every window since the boundary, so a prompt change does not reset them (the plan's wording); a live `cut` is demoted at each live startup until `claude_cut.apply_live` is true and a signed evidence report exists, which is the intended hard-line-12 behaviour. Docs (ARCHITECTURE.md, SETUP.md, STATUS.md, CLAUDE.md) left to Task 29. Cost if wrong: a label or a notice; B1 still grants nothing |
| Section H entry | done | | Section G exit gate green (258 passed incl. all fences; ruff clean; mypy 436 files; orchestrator-verified; implementer's full G1 7,039 passed); pre-registration file present; `review_outcomes.record` imports. The operator's read of the pre-registration is carried to the merge question (ruling at the Section G entry row) | 2026-11-25 | none |
| Task 25: The audit sampler and the blinded packet | done | see git log | G1 7,048 passed / 1 skipped / 0 failed (+9: 7 in tests/test_claim_audit.py, 2 fence tests); G2 ruff clean and format clean on the touched files; G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 121 passed; `py_compile scripts/claim_audit.py` ok | 2026-11-25 | Red shown (collection ImportError on `src.storage.claim_audits`). Rulings, none changing R-H1's text: (1) the draw pool is the week's `review_outcomes` with a non-empty fact snapshot AND `n_returned > 0` (a call that returned no review leaves nothing to audit and would sit unanswered forever, holding its week at `passed=None`); sorted by id, then `rng.sample(pool, 2)` with `random.Random(f"audit:{year}-W{week:02d}")`. Cost if wrong: a failed call never gets sampled; the pre-registered text says only "carry a fact snapshot", so a reader who wants failed calls drawn changes one filter. (2) The ISO week is cut at Monday 00:00 America/New_York (outcomes store naive UTC), not at UTC midnight. Cost if wrong: an outcome made in the five hours either side of a Sunday-Monday boundary lands in the neighbouring week. (3) The packet shows the sample id and week (needed to record answers) but not the outcome id, the candidate id, the run id or any stamp; the file name is `<week>-sample-<id>.md`. A review outcome shows every `claude_reviews` row of the call (by `outcome_id`) beside its candidate's underlying, strategy, strike, expiry, premium and contracts; a roll outcome shows its `roll_reviews` row beside the policy's action, reason and detail. Cost if wrong: wording of a human-read file. (4) `sample_week` is idempotent by week (existing samples return their paths; a missing packet file is rewritten from the stored snapshot). `claim_audits.py` is not on `tests/test_regime_fence.py`'s deterministic list (nothing deterministic imports it and the fence tests assert the trading path never names it); two fence tests added instead. Docs (ARCHITECTURE.md folder guide, SETUP.md) left to Task 29 as in Tasks 1-24 |
| Task 26: The audit record and the weekly verdict | done | see git log | G1 7,063 passed / 1 skipped / 0 failed (+15, all in tests/test_claim_audit.py); G2 ruff clean and format clean on the touched files; G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 121 passed; **Section H exit gate**: `tests/test_claim_audit.py` 22 passed and `py_compile scripts/claim_audit.py` ok | 2026-11-25 | Red shown (15 failures, AttributeError on the missing functions). The eight listed tests plus seven more (the validation cases, the exactly-10-percent boundary, the run's three break cases, a half-answered week). Rulings where the plan is silent: (1) a `supported`, `overstated` or `understated` claim must cite at least one fact id and every id must be in the packet's snapshot; `hallucinated` may cite none (nothing may support it) but any id it does cite must be in the snapshot; `judgment` and `unverifiable` are exempt from the check, as the plan says. Cost if wrong: a stricter or looser answer file; the verdict counts do not change. (2) An empty claims list is refused (an answered sample must hold an item; an empty answer would leave its week pending forever). (3) The misstated bound is exact integer arithmetic, `misstated * 10 <= factual`, not a float product. (4) `consecutive_passes` counts back from the newest answered week and requires each week in the run to be the ISO week directly before the next: a failed week, an unanswered (pending) week, or a week with no sample row breaks the run. Cost if wrong: strict, so B2's four-week gate can come later than a looser count would say, never earlier; a quiet week with nothing to sample therefore delays the gate. (5) A week with several samples is pending until every sample is answered; its counts sum across samples. (6) CLI `record` reads the packet's `claims:` YAML list. The CLI was only `py_compile`d, not run (it opens the live DB). Docs (ARCHITECTURE.md, SETUP.md scripts table) left to Task 29 |
| Section I entry | done | | Section H exit gate green (143 passed incl. fences; ruff clean; mypy 437 files; orchestrator-verified; implementer's full G1 7,063 passed). Web baseline in a scratch copy (rsync without `.next`, `node_modules` symlinked) at /private/tmp/claude-501/-Users-ianlim-Desktop-IBKR-Investments/e1104ffb-dc6a-49ae-afb3-31157e361eaa/scratchpad/webcopy: vitest 158 files / 1,665 tests passed. Ruling: Task 25's sampling pool excludes calls that returned no review (`n_returned > 0`), a one-filter change; accepted | 2026-11-25 | none |
| Task 27: The read-only API | done | see git log | G1 7,075 passed / 1 skipped / 0 failed (+12, all in tests/test_api_claude_b1.py); G2 ruff clean and format clean on the touched files; G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py and tests/test_api_claude_context.py 177 passed; docs/web/openapi.json regenerated (tests/test_openapi_current.py green) | 2026-11-25 | Red shown (the module-level names were missing: 2 failures and 10 fixture errors before the code). Rulings, none changing R-I1's text: (1) the stored snapshot holds only the facts a prompt showed (id and text), so a block's `as_of` is not stored and always reads `null`; a block is `stale: true` when the snapshot shows none of its ids (stale, unbuildable or empty), and a snapshot with no fact at all (facts disabled) has `blocks: []`; the five blocks always appear in the order BOOK, MARKET STATE, EVENTS, NAMES, TRACK RECORD. Cost if wrong: the page cannot tell a stale block from an empty one, and cannot print a block's own age (it shows the snapshot's); storing `as_of` per block on `review_outcomes` would fix it in a later task. (2) `/claude/episodes` lists the two levers `episode_report.py` reports on (`cut`, `exits`), spelled in the router and kept equal to `KINDS` by a test, because importing the report module would load the scoreboard and benchmark readers into the API; the newest report is the last `episode-report_<lever>_*.json` by name (the ISO dates sort), an unreadable file is `null`. The counts are over every `decision_episodes` kind, `missing_by_cause` counting rows with a cause. (3) `/claude/rungs` and `/claude/audits` read through the storage readers (`claude_rungs.get_rung` / `claude_rung_blockers`, `claim_audits.week_verdicts`), imported inside the handlers; blockers are listed only while the rung is below the lever's granted rung, and an unreadable blocker check reads as one sentence, never a 500. Cost if wrong: none to any gate; these readers open the trading DB through the storage engine as `src/api/routers` already does elsewhere. (4) `docs/web/openapi.json` regenerated with the plan's own command in this commit (the contract test is in G1); `web/lib/api-types.ts` regenerates in Task 28 with its consumers |
| Task 28: The /more/claude sections (da-vinci) | done | see git log | G1 7,075 passed / 1 skipped / 0 failed (no Python change since Task 27); G2 ruff clean; G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 121 passed; web checks in the scratch copy (rsync without `.next`, `node_modules` symlinked): `npx vitest run` 162 files / 1,705 tests passed (baseline 158 / 1,665: +4 files, +40 tests), `npx tsc --noEmit` clean, `npx eslint .` see ruling 5; da-vinci `lint.py` on the changed files exit 0; **Section I exit gate** (`tests/test_api_claude*.py tests/test_web_fence.py`) 80 passed | 2026-11-25 | da-vinci invoked first (Step 2: `web/DESIGN.md` ratified; extends an existing surface, so no workshop and no new route). Red shown for the web tests: the four card modules and `episodes.ts` were removed from the scratch copy and every card test and the page test failed on the missing import; the components had been written before the tests, so that is the only red. Rulings: (1) each card reads its own route through its own hook (`useKnowledge`, `useEpisodes`, `useRungs`, `useAudits`) and degrades alone (skeleton, a sentence on failure, an empty sentence, hatched n/a for an absent figure), so the existing page's `/claude/context` flow is unchanged; one existing page test counted every `apiFetch` call, and now counts only the context request. Cost if wrong: none. (2) The snapshot stores no per-block `as_of` (Task 27 ruling 1), so a block shows its fact count or the hatched STALE word and the card header shows the snapshot's time and age; a block's own as-of line prints only if the API ever sends one. (3) The episode report is a JSON file the page does not control, so `episodes.ts::readReport` reads every field defensively (a wrong type is null, shown as a hatched n/a, never 0); the lever and bar names are shown in words with a fallback to the raw name. (4) `web/lib/api-types.ts` regenerated from the committed contract with `npx openapi-typescript ../docs/web/openapi.json -o lib/api-types.ts` (the only command run inside `web/`); no `next build` or `next dev`. `web/DESIGN.md` (surface bullet and Decision Log) and `web/CLAUDE.md` (layout) updated; no new token. (5) `npx eslint .` needs `ESLINT_USE_FLAT_CONFIG=false` (the repo has `.eslintrc.json`, ESLint 9 finds no flat config); with it, six `react/no-unescaped-entities` errors remain in files this task did not touch (`features/home/PayCard.tsx`, `RealisedCalendar.tsx`, `TodayTrades.tsx`, `WhyDisclosure.tsx`, `features/trades/HistoryView.tsx`), none in the claude-context files. Not fixed here (outside the task). No screenshot or finish reviewer: no dev server and no subagents, so the finish path's inspection and fresh review were not run |
| Section J entry | done | | Section I exit gate green (177 passed across the fence files and API tests; ruff clean; mypy 437 files; web vitest 162 files / 1,705 tests and tsc clean in the scratch copy; orchestrator-verified; implementer's full G1 7,075 passed). The operator's answer to the stop is the standing instruction "continue to the end" (2026-11-25); the merge question is still asked before any merge or push. Carried: six pre-existing `react/no-unescaped-entities` eslint errors in home/trades files, outside B1 | 2026-11-25 | none |
| Task 29: The doc sweep | done | see git log | G1 7,075 passed / 1 skipped / 0 failed (no Python change in this task); G2 ruff clean and format clean (960 files); G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py 121 passed; `git status` shows only the doc files, the plan and `.opencode/agent/ibkr.md` (no `data/` output) | 2026-11-25 | Docs only: ARCHITECTURE.md (folder-guide rows for every new module, the deleted `book_context.py`, the new tables and `ClaudeReviewRow` columns, `RollReview` fields, the config row, the Claude, Rolling, EOD and fence sections, a fact-layer data-flow diagram, invariants 16 and 17, the X1 button), SETUP.md (new section 22: fact blocks, config keys, the X1 button, rungs, the episode report, the weekly audit, scripts and the post-merge checklist; the section 21 text and `run_boundary mark` row corrected; one troubleshooting row; the X1 button in the Telegram table), STATUS.md (a Built entry with Deferred to B2 and twelve known limitations; the Plan B row now says B1 built, B2 deferred), CLAUDE.md (the `cut` rung sentence, the fact-layer paragraph with the substring-check trap, the regime-family list, the `eval/` fence paragraph, the pre-registration row, one doc-update row), `docs/web/api.md` (the four `/claude/*` routes) and `.opencode/agent/ibkr.md` (its restated exception now says the cut applies only at R1). Rulings: (1) **CLAUDE.md says the breaker rule demotes any risk-changing lever, not the `cut`.** The plan's wording lists the breaker among the `cut`'s demotions, but `claude_rungs.LEVERS` marks `cut` as `reducing` and `sync_breaker_demotions` demotes `risk == "changing"` levers only (as the pre-registration section 11 says), so the `cut` is demoted by the live startup check and the posterior and tail rules; STATUS limitation 5 says so. Cost if wrong: a sentence. (2) `src/analytics/market_state.py` and `src/storage/claude_rungs.py` were already on `tests/test_regime_fence.py`'s deterministic list (Tasks 8 and 23), so that file is unchanged; `claim_audits.py` stays off it (Task 25 ruling 4). (3) No command kind and no Telegram command was added, so `docs/web/commands.md` and README's Telegram table are untouched. (4) `data/episode_reports/` and `data/claim_audits/` are **not** in `.gitignore` (only `data/envelope_reports/les_cache/` and a few other data paths are), so the docs say never to `git add` them instead of calling them git-ignored; adding the two lines to `.gitignore` is a one-line follow-up for the operator. (5) Figures are copied from the Progress log rows and the pre-registration (3,000 and 2,000 token ceilings with the counted 2,904 and 1,894, 0.95 over at least 20 clusters, `tail_demotion_usd` 2,500, 4 consecutive weeks, 8 factual claims and 10 percent for a passing audit week); none is new. Not verified from code, taken from the plan: the Operator to-do 6/7 expectations (10.5K and 4.7K tokens of context) and the Run 1 mark command's figures. Cost if wrong: wording of docs |
| Whole-branch review (opus, high) | done | | Reviewer ran 26 B1 and fence test files, 400 tests, all green | 2026-11-25 | **Verdict: merge after fixes.** Findings C1 and I1-I5 were confirmed by the orchestrator in the code; M1-M7 as listed in the fix-pass row. Categories with no findings: the fences hold (no path from the fact layer, the rungs, the episodes or the audits into engine, execution or strategies); `claude_cut` applies only at R1; Ollama never applies a cut; the breaker demotes only risk-changing levers; N(d2) and the implied vol are correct; the nearest-rank tail loss is correct; the ISO-week cut and the closed-day ageing are correct; R-A1's ordering is correct; the migrations are additive |
| Fix pass (sonnet, high) | done | see git log (`fix: B1 review pass, ...`) | G1 7,093 passed / 1 skipped / 0 failed (+18 over the 7,075 baseline); G2 ruff clean and format clean (960 files); G3 mypy clean (437 files); G4 the seven fence files plus tests/test_mastermind_b1_fence.py and tests/test_openapi_current.py 122 passed; `git status` shows no untracked data/ output | 2026-11-25 | Each fix test-first (red shown, then green). **C1** done as R-E4a: (a) `handle_close_short` refuses any close tap while `pending_roll_approval_for(pos)` is not None, records the X1 result `roll_pending` and tells the operator to reject the roll first; (b) `x1_proposals.decide` records a `close` proposal against an auto-approved roll as `suppressed="roll_queued"` (no button; the old `(roll, close, auto)` shown row in `tests/test_x1_proposals.py` became suppressed); (c) `execute_roll` refuses before `placeOrder` when `position_manager.close_order_working(short)` (QUEUED or SUBMITTED close for the same short) and marks the order `REJECTED close_working`; the change is minimal, no wide execution change. Tests cover both orders of arrival (tap while a roll is pending, tap while a roll order is SUBMITTED, roll while a close is SUBMITTED). The Task 17 ruling (2) now carries the correction (the close path's idempotency does not block a roll). A `close` proposal against a roll that is still pending approval is still shown, and its tap is refused with a message. **I1** done as R-D2b: `BOOK_SNAPSHOT_RTH = 20 minutes` for the block (R-B3, R-D2, the constants line, SETUP.md, ARCHITECTURE.md updated), `BOOK_RTH` stays 5 minutes for the live-mark test; the pre-registration names no BOOK limit, so it is untouched; tests at 6, 14 and 19 minutes (fresh) and 21 (stale), and the old 6-minute stale test moved to 21. **I2** done: `Episode.policy_family` (optional, default None, set by `_to_episode` from `inputs["policy_family"]` for roll rows) is left out of the placebo's alternatives; test with -500, -500, -100 at departure rate 1.0 gives -100; no stored schema change (the field is derived from `decision_episodes.inputs`; the report's stored shape is unchanged, its roll placebo number changes). **I3** done: `scan._load_prior` returns the review with its `_PriorStamp` and `_persist_candidates(reused=...)` copies model, effort, prompt_version, prompt_hash, context_version, backend and outcome_id from the source row; test shows the entry episode's window equals the original call's. **I4** done as R-G2a: the EOD demotion's posterior and cluster count read `episode_stats.applications(...)` (episodes where Claude departed from the baseline), matching section 11 and R-F5/R-G2 (each application an independent cluster with an effect); the pre-registered numbers are untouched, the report's statistics and the tail rule unchanged; tests: 20 review days with 3 $1 cuts do not demote, 20 departing clusters that mostly lose do. **I5** done: `EconEventView.expects_actual` (playbook key, or a forecast, previous or consensus) gates `Collector.overdue_actuals` and the EVENTS `unresolved.*` facts; FOMC Meeting Minutes and speeches are neither alerted nor a fact, a CPI row with a forecast and no actual still is (the missing-actual tests' rows gained a forecast). **M1** done: X1 gets 0 valid ids when `claude.facts.enabled` is false. **M2** done as wording only: R-E5 now says a `roll_reviews` row's stamp is read through its `outcome_id`; no column added. **M5** done: `scripts.claim_audit sample` refuses the current or a later ISO week unless `--allow-partial` (docstring, SETUP.md §22, tests). `.gitignore` gained `data/episode_reports/` and `data/claim_audits/`; SETUP.md now says both are git-ignored. **Carried, not fixed:** M3 (grounding references every number in the prompt, looser than R-D3's fact blocks and candidate lines: a design change for the operator), M4 (a window's model reads `cli-default` when none is pinned), M6 (entry and roll episodes with no entry IV never resolve and carry no missing cause), M7 (unverified: a dry-run `evaluate_roll` may write `risk_verdicts` rows); also in STATUS.md |
| Merge and restart | merged | 2d87734 | Fast-forward merge of feat/mastermind-b1 into main at the operator's instruction (2026-11-25); not pushed. Restart (`./ibkr restart`), the Run 1 mark and the one-week `claude_usage` check are the operator's (Operator to-dos 1, 2, 7). Private `config/settings.yaml` already carries `claude.facts`, `claude.rungs` and `claude.x1_max_per_day` | 2026-11-25 | none |

## Roadmap

**B1 (this plan)** builds Phase 2 of §15 and the measurement and authority machinery Phase 3 will run on. It grants
nothing: `claude_cut` keeps its existing state (R1 applied in paper, record-only in live); every other lever is R0.

**B2, "Mastermind brief and authority" (written later, against B1's code).** Contents: `data/mastermind.db` and its
`MastermindBase`; `src/mastermind/` (enrichment) and the one-shot `scripts/run_mastermind.py --kind brief|check|amend`
launched like `scripts.run_eod`; the ~17:30 ET post-close brief, the 08:45 deterministic pre-open check and conditional
amendments (§9); `src/common/plan_view.py` and the L1 plan cap as the second input to the `claude_cut` clamp,
record-only first (§10.1); the 20-minute pause on amendments; the plan-blind holdout (§11.2); the probability guardrail
(§11.4); the per-kind call governor (§9.4, D8); the hedge roles C1-C4 (§10.6), HP (§10.7) and Track D (§10.8); Claude's
endorsement of repair proposals (§7); the R0 shadow on ladder-blocked and regime-trimmed lots and the "would ease"
record (§10.5); the VIX/VXN conditional payoff per premium dollar (§8.1, revision 4); and the hard lines 1-12 into
CLAUDE.md (D10).

**B2 waits on:**
- B1 merged and running (restarts done, Operator to-dos 1-6 done);
- the blinded claim audit passing for the pre-registered 4 consecutive weeks (§8.6, §15 Phase 2 gate; Task 26 reports
  it);
- the P7 gate open (`python -m scripts.envelope gate` reads open);
- for HP and C1-C4 only, a hedge instrument that quotes: XND returns IBKR error 354 (no index data subscription) and
  the QQQ hedge menu is empty and undiagnosed.

## Code facts (verified against `main` at 2a13dfc and read-only DB copies of 2026-11-20)

- **F1.** `run_boundaries` holds one row: run 2, 2026-11-18 18:53:54Z, $588,867, "Run 1 liquidated". `mark_boundary`
  refuses any run or instant not after the newest row (`src/storage/run_boundary.py:75-81`), so Run 1's start cannot
  be marked today. The Run 1 record's front matter: `start_date: 2026-06-22`, `end_date: 2026-11-18`,
  `nlv_usd.start: 787576`, `return_pct.from_start: -25.23`, `benchmarks_pct.start_to_end.spy_qqq_50_50: -6.45`.
- **F2.** `scoreboard.run1_figures` / `_run1_line` (`src/reporting/scoreboard.py:524-550`) compute Run 1 from
  `benchmark_closes`, which is empty in `research.db` on 2026-11-20, so the line is `None` today. Consumers:
  `src/notify/formatters.py:2093`, `src/api/routers/scoreboard.py:45`.
- **F3.** `evaluate_roll` (`src/execution/roll_pipeline.py:272-433`) returns the pending approval's id when one exists
  (`:296-303`) and queues a new approval for a gate-passed roll (`:427`); `validate_candidates` is pure (writes no row).
  `handle_roll_trigger` (`src/monitor/intraday.py:537-648`) runs as a task on **every ticker of every short**
  (`:912-928`) in the monitor process (`scripts/run_monitor.py`); it returns before anything outside the alert window
  (`:561-562`). Its Claude review is shown on the card and never stored (`_persist_decision`, `:481-497`, stores the
  decision and the approval id).
- **F4.** `portfolio_snapshots.positions` carry `delta: null` and no spot (sample 2026-11-19 20:45Z); an option's
  `avg_cost` is per contract ($226.07 for a $2.26 credit). `envelope_snapshots` carries s10/s20/g10/p20/t20/s_smh gross
  and net, uew, the limits, nlv and `cash_after_itm`. **`portfolio_snapshots.account` holds the account id: never copy
  a row into a fixture or a doc.**
- **F5.** `python -m scripts.claude_usage --since 2026-11-10`: `claude review` 7,438 context tokens a call (4 calls),
  `claude roll` 2,642 (110 calls). The "~1K since 2026-10-15" figure is the slim overhead, not the call size.
- **F6.** Strategist: `PROMPT_VERSION` `src/claude/prompts/strategist.py:24`; per-candidate FACTS F1-F7 `:305-405`;
  `build_prompt` `:452-788` (rubric and schema `:746-788`). The `=== YOUR BOOK ===` block is
  `src/claude/book_context.py::build_book_block`, built in `src/orchestrator/scan.py:364-393` and listed for the web at
  `src/api/claude_calls.py:44`. Roll prompt: `src/claude/prompts/roll.py:11` (`PROMPT_VERSION`), `:29-146`.
- **F7.** `ClaudeReview.evidence` exists (`src/common/schemas.py:1119-1124`); `RollReview` (`:1157-1173`) has no
  stance, evidence or backend. `parse_roll_output` `src/claude/parser.py:195-207`. `ClaudeReviewRow` stores `model` and
  `prompt_version` (`src/storage/models.py:95-107`); additive columns go in `_ADDED_COLUMNS` (`src/storage/db.py:28`).
  The runner's dispatchers drop the CLI error (`src/claude/runner.py:185-243`, `:362-444`).
- **F8.** News grounding's number helpers are `src/news/grounding.py:12-57`; `src/news/dossier.py:65` and
  `src/news/picture.py:54` import them.
- **F9.** `sizing_counterfactual._rules_mark` (`:213-242`) and `_expiry_close` (`:146-159`) are the fixed valuation;
  the EOD already imports the eval package (`src/orchestrator/eod_report.py:26-29`).
- **F10.** `promotion_blockers` / `enforce_live_autonomy_evidence` are `src/storage/system_settings.py:258-320`, the
  latter called at `src/notify/approval_service.py:2580`. A breaker halt is `set_halted(True, reason,
  source="breaker")` (`src/execution/approval.py:520`); the slow breaker trips in `circuit_breakers.py:387-420`.
  `cut_applies` is `src/engine/regime_limits.py:937-956`, called once from `src/notify/sender.py:500`.
- **F11.** `MacroEvent.kind` is `Literal["FOMC","CPI","PPI","NFP","PCE"]` (`src/common/macro_calendar.py:29`): no
  retail sales. Spreads reads `events_on` and blocks only the kinds its config lists (`src/spreads/service.py:734,1122`).
- **F12.** The earnings blackout reads `FundamentalStats.next_earnings` (`fundamentals_cache.next_earnings_date`). Past
  report dates: `get_earnings_history().past_report_dates(sym, limit)` (yfinance; `src/data/factory.py:221`).
  `price_history` holds about one year (362 rows for most names), so eight past reports need `get_ohlcv`'s history.
- **F13.** `breadth_counts` source `tt` covers 2016-11-01..2026-11-18 (2,526 rows). `gex_maps` (spreads.db) holds
  session_date, as_of, spot, net_gex, regime, flip, call_wall, put_wall, expected_move; outside `src/api/` and
  `src/spreads/` only `src/common/spreads_view.py` opens spreads.db.
- **F14.** `IndexRegime.inputs` (`src/common/schemas.py:260-300`) stores vol, vol_pct_1y, term_ratio, sma50, sma200,
  drawdown_52w_pct, ret_1m/3m, rv20 for SPY and QQQ in the regime record (`load_regime_state`).
- **F15.** `dossier.order_due` (`src/news/dossier.py:641-647`) orders held, then researched, then count.
  `refresh_econ_actuals` (`src/news/collectors.py:254-296`) never alerts on a miss; the news package imports nothing
  from `src.notify` (it posts through its own `Publisher`); `src/news/store/state.py` has `set_state` / `get_state`.
- **F16.** `/more/claude` is `web/app/more/claude/page.tsx` → `web/features/claude-context/`; its API is
  `src/api/routers/claude_context.py` (prefix `/claude`).
- **F17.** `scripts/run_boundary.py` is a one-shot CLI (Plan A's tests import it), not a service: the "never import
  `scripts.run_*`" rule covers the service entrypoints (`run_api`, `run_approval_service`, `run_eod`, `run_monitor`,
  `run_news`, `run_research_worker`, `run_spreads`, `run_value`).

## Rulings made up front

Every open engineering choice is settled here, with what it costs if it is wrong. Sonnet never decides design: a
question not answered here is a stop-and-ask.

**Section A**

- **R-A1, boundaries in any order.** `mark_boundary` accepts a run inserted before an existing one when, across every
  row, run ids and instants still increase together; a run already marked is refused ("never rewritten"), and so is an
  equal instant. `current()` stays the highest run. Run 1 is marked on the live DB by the operator after the merge
  (Operator to-do 2): `--run 1 --at 2026-06-22T20:00:00Z --nlv 787576 --note "Run 1 start"`. *Cost if wrong:* none to
  any gate; a mistyped mark needs a hand SQL delete, as before.
- **R-A2, the Run 1 line from the record.** `src/reporting/run_record.py::run1_line()` reads the front matter of
  `docs/runs/run-1/README.md` (`return_pct.from_start`, `benchmarks_pct.start_to_end.spy_qqq_50_50`, `start_date`,
  `end_date`) and returns `"Run 1 (Jun 22 - Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark −6.5%; see
  docs/runs/run-1"` only when `start_date` equals run 1's boundary ET date and `end_date` run 2's; otherwise `None`
  and a reason. The scoreboard's `_run1_line` calls it and `run1_figures` is removed (spec §2.4: "where they differ,
  the record governs"). *Cost if wrong:* a later edit of the record's front matter changes the line, which is right.

**Section B**

- **R-B1, `prob_otm`.** N(d2) (`black_scholes.prob_otm_d2`, r = 0.05 as every `bs_*`), at the short's own IV implied
  from its mid at the mark's spot; when the mid cannot be inverted, the latest `iv_history` IV; the line names which
  ("implied from mid" / "stored IV") and says neither number is P(assignment). *Cost if wrong:* a label, not a gate.
- **R-B2, the roll answers.** New table `roll_answers` (`RollAnswerRow`), written only by `src/storage/roll_answers.py`
  from the monitor: kind `mark` (con_id, spot, mid, delta, iv, `trigger_state` = `no_trigger` / `standing:<action>` /
  the trigger name) at most once per `claude.facts.roll_mark_minutes` (5) per short, RTH only; kind `decision` (action,
  reason, detail, `source` = `policy` | `dry_run`, approval id) after every `evaluate_roll`. The **dry run** is
  `evaluate_roll(..., dry_run=True)`: the same decision and decision-time gate, no approval queued, approval id always
  `None` (also on the pending-roll path). The monitor runs it for a triggered short only while the alert window is
  closed in RTH (the first `roll.trigger.min_minutes_after_open` minutes) and no decision row is younger than
  `roll.trigger.reevaluate_minutes`. Retention: rows before `run_boundary.retention_floor()` are deleted by the EOD
  retention step. *Cost if wrong:* one chain fetch per triggered short per 30 minutes in the first minutes of a session.
- **R-B3, the BOOK block.** Freshness 20 minutes in RTH (R-D2b: the monitor's 15-minute snapshot plus jitter; this read "5 minutes" until the whole-branch review), 18 hours outside it (`as_of` = the snapshot's `captured_at`).
  Order: account lines, scoreboard lines, protection and gate lines, then the call's names (per name, then per
  position). S10, S20, G10, P20, T20, S-SMH, U_ew and `cash_after_itm` come from the newest `envelope_snapshots` row
  (live IV), labelled with its time; index ±5% come from `shock.index_move_loss` on the snapshot positions at stored IV,
  labelled "[stored IV]". *Cost if wrong:* two scenario lines at stored IV, labelled.
- **R-B4, `YOUR BOOK` retires.** The fact BOOK block replaces it in the review prompt; its stop-out lines are ported
  verbatim into `src/reporting/book_facts.py::load_stopouts` (same 5-day window), and Task 15 deletes
  `src/claude/book_context.py` and moves its tests. *Cost if wrong:* none; the same lines, read once.
- **R-B5, account lines (exact keys).** `account.nlv`, `account.cash`, `account.cushion` (excess liquidity / NLV),
  `account.cash_after_itm`, `account.collateral` (committed put collateral) and `account.deployable` (cash minus
  collateral), `account.gross` (nominal: long stock at market plus put collateral, / NLV) and `account.uew`,
  `account.s10`, `account.s20`, `account.g10`, `account.p20`, `account.t20`, `account.s_smh` (each gross and net),
  `account.headroom` (L(t) minus S10 gross), `account.sleeve` (switch state and LES market value),
  `account.drawdown` (3-session and slow-window drawdown, breaker and slow-breaker state), `account.concentration`
  (top 3 names, each sector, the tech-linked group, as % of NLV of shares at spot plus put strikes), `account.scenario`
  (index −5%, −10%, +5%), `account.hedge` (`hedge_view`: open legs or "none open"), `score.return`, `score.beta`,
  `score.drawdown`, `score.mandate`, `protections` (one line, the eight `protection_statuses`), `gate.p7` (open or
  shut with reasons), `budget.discretionary` (manual S10 points used of 5). *Cost if wrong:* a missing line.

**Section C**

- **R-C1, market state.** `src/analytics/market_state.py`, deterministic, from stored data only: per index (SPY, QQQ)
  the regime and its stored inputs; VIX and VXN with 1-year percentiles; SPY and QQQ realised (20-session) against
  implied (`iv_history`) with the ratio's 1-year percentile; sector relative strength (XLK, XLF, XLV, XLE, XLI, XLP,
  XLU, XLY, XLC, SMH, SOXX: 20-session return minus SPY's, ranked, each with its 1-year percentile); Nasdaq-100 breadth
  (`breadth_counts` `tt`, the oscillator and its percentile); the newest SPY GEX map (`level=True` on flip, call wall,
  put wall). **Dropped in B1** (§8.2 "sourced and costed, or dropped"): HYG/LQD credit and index skew have no keyless
  source in the estate; adding one is a new provider, a later ruling. *Cost if wrong:* two inputs absent, as today.
- **R-C2, percentiles.** The share of the last 252 stored observations at or below today's value; fewer than 126
  observations reads `n/a`. *Cost if wrong:* a label.
- **R-C3, earnings.** The next date is `fundamentals_cache.next_earnings_date` (the blackout's source). The implied move
  is `IV30 × spot × sqrt((days to the report + 1)/365)` from the newest `iv_history` IV, labelled "[M] IV30 move, not a
  straddle". The realised moves are `|close after / close before − 1|` over the two sessions around each of the last 8
  `past_report_dates` (bmo and amc both inside), closes from `price_history` then `get_ohlcv`; the line shows the
  median, the max and n. Cached per (symbol, ET day) in-process. *Cost if wrong:* an implied move that reads low near
  earnings, labelled as such.
- **R-C4, other dates.** Ex-dividend from the cached `FundamentalStats.ex_dividend_date`; monthly opex is the third
  Friday; macro dates from `macro_calendar` for 45 days; consensus only from `news.db econ_events` (through
  `src.news.store.readonly`), which holds about one week.
- **R-C5, retail sales.** `MacroEvent.kind` gains `RETAIL`; Task 11 adds the Census advance retail-sales dates to
  `config/macro_calendar.yaml` (source `https://www.census.gov/retail/release_schedule.html`, read twice
  independently, as the BLS rows were). If the page cannot be read twice in agreement, no row is added and Operator
  to-do 5 carries it. Spreads blocks nothing new (its config lists the kinds it blocks).
- **R-C6, missing actuals.** The news service alerts once per event (state key `actual_missing:<event_key>`) when a
  `High` impact event is 30 minutes past its `scheduled_at`, inside the look-back, with no actual, through its own
  `Publisher.send`: `"⚠️ Data alert: <title> (<HH:MM> ET) has no actual 30 minutes after release. The event horizon
  shows it unresolved."` *Cost if wrong:* one extra message on a late feed.
- **R-C7, dossier priority.** `order_due` key becomes (not held, no earnings or ex-dividend within 10 days, not
  researched, −count, name). *Cost if wrong:* a reorder of the dossier queue only.
- **R-C8, the NAMES block.** Per name: IV rank (252 stored IVs), ATR14, SMA50 and SMA200 with the distance, the ladder
  supports (`support_levels`, `level=True`), and 8-Ks of the last 30 days (`value_inputs.filings_between`, form
  `8-K`, date and items). The value view stays the existing VALUE NOTE block, which already withholds a fair value
  outside [0.1, 10] (Plan A Task 29); IV term and skew stay in the candidate's analytics lines. Neither is repeated.

**Section D**

- **R-D1, track record data.** Run 2 legs only (`pnl.build_legs(since=run 2's boundary date)`, closed). A cell's regime
  is `payload.sizing.regime` of the opening candidate (else `unknown`); classes: `class:leveraged`
  (`is_leveraged_etf`), `class:index` (`portfolio.broad_index_etfs`), `class:tech_linked` (`regime.tech_linked`),
  `class:other`. Counterfactuals: the resolved non-Claude `sizing_actions` of the cell, both valuations. Claude's own
  rows (`claude_cut*`) are excluded until 100 are resolved (§11.8). *Cost if wrong:* a cell grouping, display only.
- **R-D2, freshness limits.** BOOK 20 min (RTH; was 5, see R-D2b) / 18 h; picture 6 h; dossier prose 3 weekdays; EVENTS, TRACK RECORD,
  MARKET STATE and NAMES 26 h (the spec's "1 day" plus EOD jitter). A stale block renders `STALE since <time>; not
  shown` and contributes no fact id. Dossier prose past its limit is dropped and labelled; the dossier's structured
  facts stay. *Cost if wrong:* a block withheld a little early or late.
- **R-D2b, the BOOK block's RTH limit is 20 minutes (whole-branch review I1, fix pass 2026-11-25).** The block's `as_of`
  is the newest `portfolio_snapshots.captured_at`, which the monitor writes every
  `market_data.portfolio_snapshot_interval_minutes` = 15, so a 5-minute limit read the block stale on about two calls in
  three (a limit that never admits a snapshot the system itself writes defeats the block). The block's limit is now
  `BOOK_SNAPSHOT_RTH = timedelta(minutes=20)` (one interval plus jitter). `BOOK_RTH` (5 minutes) stays as the age a
  live short mark must be under (the monitor writes marks every 5). *Cost if wrong:* an account line up to 20 minutes
  old shown as fresh (each line names its time).
- **R-E4a, one buy-back per short (whole-branch review C1, fix pass 2026-11-25).** (a) `handle_close_short` refuses any
  tap (X1 or the plain Close now) while `roll_pipeline.pending_roll_approval_for(pos)` is not None (a pending roll
  approval or a roll order working), saying so, and records the X1 result `roll_pending`; (b) a `close` proposal against
  an auto-approved (queued) roll is recorded `suppressed="roll_queued"` and shows no button; (c) the roll executor
  refuses at send time, before placing the combo, when a close for the same short is QUEUED or SUBMITTED
  (`position_manager.close_order_working`, the same working-order test as `_close_blocked`), marking the roll order
  `REJECTED` `close_working`. A `close` proposal against a roll that is still pending approval is still shown (the tap is
  then refused with a message; Reject the roll first). *Cost if wrong:* a refused tap the operator re-taps after the roll
  resolves.
- **R-D2a, the daily limit counts trading time (orchestrator ruling 2026-11-25, after Section C's report).** The 26-hour
  `DAILY` limit would have read MARKET STATE and NAMES (and EVENTS, TRACK RECORD) as STALE every Monday morning and
  after each holiday (a Friday 16:00 ET close is 65 h old at Monday 09:30 ET). `fact_types.is_stale` now takes each
  non-trading ET day since the block's `as_of` off a `DAILY` block's age (`market_hours.is_trading_day`); every other
  limit stays wall-clock; a skipped trading day still reads stale. `fact_types` may now import `zoneinfo` and
  `src.common.market_hours` (itself standard library only; the B1 fence asserts both). *Cost if wrong:* a block shown
  one non-trading day later than a strict 26 h would show it.
- **R-D3, grounding.** Relative tolerance 2%; the news rule for which numbers must be grounded; the references are
  every number the call's prompt shows (fact blocks and candidate lines). Grounded fields: candidate review
  `why_attractive`, `risks`, `tradeoffs`, `assignment_considerations`, `rolling_considerations`, `summary`,
  `size_reason`; roll review `rationale`, `risks`. An ungrounded sentence is removed before the card and the record,
  counted on `review_outcomes.ungrounded`; an evidence id the call did not show is removed and counted. *Cost if
  wrong:* a dropped sentence on a card.

**Section E**

- **R-E1, token ceilings.** Added by the fact blocks: **≤ 3,000 tokens a review call** (BOOK 800, MARKET 400, EVENTS
  300, NAMES 400, TRACK 1,100) and **≤ 2,000 a roll call** (BOOK 500, MARKET 300, EVENTS 200, NAMES 300, TRACK 700),
  tokens = characters / 4; each block drops its last facts to fit and says how many. The §8.5 hard limit (40 lines,
  1.5K) still binds TRACK first. Expected after restart: review ≤ 10.5K context a call, roll ≤ 4.7K (Operator to-do 7
  measures). *Cost if wrong:* about $0.01 a call.
- **R-E2, Ollama.** The local model gets no fact block (a 4B model's window), and its output is never a lever value or
  a scored pick: its episodes are missing with cause `ollama`. `claude.facts.enabled: false` restores today's prompts.
- **R-E3, the structured roll review.** `RollReview` gains `stance: Literal["agree","disagree"] | None`,
  `evidence: list[str]` and `backend`. `recommendation` stays the preferred action. Python derives the stance from
  `recommendation`'s family (`roll`; `close`; `hold` = assign, let called away, hold) against the policy's; a stated
  stance that contradicts it is stored and counted `stance_mismatch`, and the derived one is scored.
- **R-E4, X1.** A CLI review whose family differs from the policy's and is `close` or `hold`, with at least one valid
  evidence id, becomes a proposal (`x1_proposals`): `close` adds a `🛑 Close now (Claude)` button
  `close_short:<conId>:x1:<id>` (the same handler, `close_short_position`, `CloseReason.DEFENSIVE`); `hold` against a
  pending roll adds the line "Claude would let it assign: tap Reject to keep the short"; against an auto-approved roll
  or a `close` decision it is recorded with `shown=False, suppressed="no_tap"`. At most `claude.x1_max_per_day` (3)
  are shown per ET day; the rest are recorded `suppressed="cap"`. Every proposal is shadow-valued by Section F, tapped
  or not. `roll` against a non-roll policy is recorded `off_menu` and scored as no pick. *Cost if wrong:* one more
  button a human may ignore.
- **R-E5, stamps.** On every `claude_reviews` and `review_outcomes` row, and on a `roll_reviews` row through its `outcome_id` (the row carries only `backend` and `outcome_id`; the stamp is read from the `review_outcomes` row it names, review M2): `model`, `effort`
  (`claude.effort` or `default`), `prompt_version`, `prompt_hash` (first 12 hex of SHA-256 of the prompt module's
  source bytes), `context_version` (first 12 hex of SHA-256 of the fact layer's module sources, in a fixed list),
  `backend`. A window (§11.1) is one (model, effort, prompt_hash, context_version, pre-registration version).

**Section F**

- **R-F1, episodes.** `decision_episodes` (`DecisionEpisodeRow`, unique `episode_key`), written only by
  `src/claude/eval/episodes.py` at EOD from stored rows; idempotent. Kinds: `entry` (a gate-passed CSP in the
  verdict ledger; menu `"0"`..`"B"` contracts, baseline `B`, Claude's pick `claude_cut(B, max_contracts, backend)`),
  `roll` (a `roll_answers` decision of source `policy`; menu `policy`, `close`, `hold`, and `roll` when the policy
  rolled; Claude's pick the derived family), `blocked` (a non-Claude `sizing_actions` row; menu `sent` /
  `deterministic`; not asked), `repair` (a `repair_proposals` row; menu `take` / `skip`; not asked). Records start at
  run 2's boundary instant.
- **R-F2, item values (per episode, dollars).** Entry item k: k × the per-contract value (exact realised where the lot
  traded, else `valuation.rules_value` / `expiry_value`). Roll items from the decision instant: `close` = −mid × 100 ×
  qty; `hold` = rules: walk from the decision day at the decision IV with the profit-take on the original credit, else
  −intrinsic at expiry × 100 × qty; expiry: −intrinsic × 100 × qty; `roll` = −old mid × 100 × qty plus the new leg's
  `rules_value` / `expiry_value` × qty; the item actually taken is replaced by its realised value once its fills close.
  Risk-unit-days: `valuation.risk_unit_days` of the baseline item.
- **R-F3, controls.** Placebo, matched: entries apply Claude's mean kept fraction to each full size; rolls spread
  Claude's departure rate over the non-policy items. Dumb rule: entries `same_bet_halve` (B // 2 when the newest
  snapshot before the candidate holds the underlying, or a put was sold that ET day on another `regime.tech_linked`
  name and this one is tech-linked; else B); rolls `close`. Always-skip: entries `"0"`; rolls `hold`.
- **R-F4, the lever metric (D11).** `(S − L95) / RU × 10,000` in basis points per risk-unit-day (definitions in
  Task 19). Exchange rate 1:1. Every report carries the window's mandate state (D11, revision 5).
- **R-F5, inference.** Cluster bootstrap, entries by ET day, rolls by the short; 2,000 resamples, seed 20261120; the
  lower bound is the 5th percentile of Claude's edge over each control; promotion evidence needs it above 0 against
  all four, the same sign under expiry, ≥ 100 episodes, and one ≥ 10-session down leg and one ≥ 10-session up or calm
  leg (legs as Plan A's R-C4: the 50/50's trailing 20-session return ≥ +3% up, ≤ −3% down, else calm).
- **R-F6, missing causes.** `no_review`, `timeout`, `cli_error`, `bad_envelope`, `cli_missing`, `usage_limit`,
  `disabled`, `ollama`, `invalid`, `off_menu`, `not_asked`. Reported by cause, never dropped silently.

**Section G**

- **R-G1, the pre-registration.** `docs/runs/run-2/preregistration-mastermind-b1.md`, committed in Task 22, before the
  first B1 episode can be recorded (the record window opens at the merge restart). Its text is fixed in Task 22.
- **R-G2, the demotion rule.** The spec's rule (posterior > 0.9 after 10 clusters) false-demotes a lever with a $100
  edge 14.1% of the time by week 26 at 1.3 applications a week and 14.4% at 4 (20,000 trials, SD $1,000, prototyped):
  above the 10% target. **Pre-registered instead: posterior > 0.95 with at least 20 clusters**, 4.4% and 4.9%. Its
  power is low and stated: a −$100 lever is demoted 25% / 46% of the time by week 26. The tail rule (one application
  whose loss against the baseline exceeds `claude.rungs.tail_demotion_usd`, ships 2,500, Operator to-do 6) and the
  breaker rule stand beside it. *Cost if wrong:* a bad lever survives longer; the tail and breaker rules bound it.
- **R-G2a, the demotion reads applications (whole-branch review I4, fix pass 2026-11-25).** R-G2's simulation (and the
  pre-registration's section 11) makes each *application* an independent cluster with an effect. The EOD demotion
  therefore evaluates the posterior and the cluster count over the episodes where Claude's pick departs from the
  baseline (`episode_stats.applications`), not over every scored episode: days on which Claude agreed are not
  zero-effect clusters (twenty review days with three $1 cuts gave a posterior of 0.9625 and demoted, where the
  simulation's rule sees three clusters). The report's own statistics and the tail rule are unchanged, and the
  pre-registered numbers are untouched. *Cost if wrong:* a lever that cuts rarely is judged on fewer clusters, so it
  needs 20 cuts, not 20 review days, before it can be demoted on the posterior.
- **R-G3, levers.** `cut` (R0 | R1, reducing, ships at R1: the existing exception), `select` (R0 | R2, reducing),
  `exits` (R0 | X2, reducing), `repair` (R0 | R5-R, changing). Unstored = the shipped rung.
- **R-G4, storage.** `system_settings` keys `claude_rung:<lever>` (JSON: rung, set_at, source, reason) and
  `claude_rung_evidence:<lever>` (JSON: report path, its SHA-256, the window, the pre-registration version, signed_by,
  signed_at). Sources: `operator`, `startup`, `breaker`, `posterior`, `tail`. Only `src/storage/claude_rungs.py` writes
  them (a fence test).
- **R-G5, promotion.** `claude_rung_blockers(lever, target)`: empty for a demotion or no-op; otherwise the P7 gate must
  read open, a signed evidence record must exist whose report file still hashes the same, names this window and this
  pre-registration version and says `bars_met: true`; in live the lever must be in `claude.rungs.apply_live` (`cut`
  reads `claude_cut.apply_live`). `automation.paper_skip_promotion_gate` is never read.
- **R-G6, the cut at R0.** `cut_applies(..., rung_applied=False)` returns `(False, "rung_r0")`, so the sender records
  `claude_cut_unapplied` rows exactly as for `paper_record_only`.

**Section H**

- **R-H1, sampling.** Two reviews per ISO week, drawn with `random.Random(f"audit:{iso_year}-W{week:02d}")` from that
  week's `review_outcomes` that carry a fact snapshot; the packet omits model, backend, effort and
  prompt versions; the unblinding key is a `claim_audit_samples` row.
- **R-H2, the rubric and the bar.** Each claim is one of `supported`, `hallucinated`, `overstated`, `understated`,
  `judgment`, `unverifiable`, citing the fact id it was checked against. A week passes with ≥ 8 factual claims judged,
  0 `hallucinated`, and `overstated` + `understated` ≤ 10% of factual claims (`judgment` excluded). **B2's gate: 4
  consecutive passing weeks.** The audit never feeds a gate in code.

**Section I**

- **R-I1, the API.** `GET /claude/knowledge` (the newest review and roll `review_outcomes` fact snapshots with their
  block headers and age), `GET /claude/episodes` (the newest report JSON per lever plus counts by kind and missing
  cause), `GET /claude/rungs` (each lever's rung, source, time and `claude_rung_blockers` to the next rung),
  `GET /claude/audits` (weeks, verdicts, claim counts). Read-only; the API still writes only `app_commands`.
- **R-I2, the page.** Four sections appended to the existing `/more/claude` page, in that order. No new route.

## Global Constraints

- Paper only. The Rules Engine (`src/engine/risk_engine.py`) stays the only path to an order. B1 grants no authority:
  `claude_cut` keeps R1 in paper (record-only in live), every other lever is R0.
- No LLM output reaches a gate, a weight, a size, a strike, a price or an exit; the X1 close is tapped by a human and
  sent through `close_short_position`.
- The fact layer writes nothing (`tests/test_web_fence.py::test_reporting_never_writes_anything`) and imports nothing
  from `src.claude`; `src/engine/`, `src/execution/` and `src/strategies/` import neither `src.reporting` nor
  `src.claude.eval`.
- Every fact carries `as_of` and `source`; a stale block shows no fact.
- `tests/test_web_fence.py::test_reporting_never_imports_the_enrichment_loop` is a **substring** check: no file under
  `src/reporting/` may contain the dotted reasoning-layer package name, not even in a docstring (the prototype tripped
  it once). Write "the reasoning layer" instead.
- Every Claude row carries model, effort, prompt version, prompt hash, context version and backend.
- No new process, no `mastermind.db`, no `src/mastermind/`.
- Never import or run a `scripts.run_*` service module (F17); use `py_compile` and DB copies.
- Never `git add` a private config, `data/`, or anything holding an account id.
- Work only in the worktree `.claude/worktrees/mastermind-b1` on `feat/mastermind-b1`.

## Review Focus

1. **A Gateway outage leaves no live mark.** The BOOK block falls back to the daily close and labels it `(close)`;
   nothing reads zero (Task 6 test `test_the_close_stands_in_without_a_live_mark_and_says_so`, Task 7 test
   `test_a_stale_snapshot_withholds_the_block`).
2. **Ticker storms.** `handle_roll_trigger` runs per ticker; marks and dry runs must be throttled per short (Task 5 test
   `test_marks_are_written_at_most_once_per_window`, `test_a_dry_run_runs_once_per_reevaluate_window`).
3. **The EOD re-run.** `eod_rerun` runs the EOD twice; the episode recorder and its resolver are idempotent (Task 20
   test `test_recording_twice_writes_each_episode_once`).
4. **Citing what was not shown.** An id from a stale block, or an invented one, is invalid and removed; a sentence with
   an unshown number is dropped (Task 13 tests; Task 16 test `test_an_unshown_id_is_removed_and_counted`).
5. **A tap on a closed short.** An X1 Close tapped after the short closed sends nothing and records `not_open` (Task 17
   test `test_a_tap_on_a_closed_short_records_not_open`).

## File structure

| Path | New / changed | Responsibility | Task |
|---|---|---|---|
| `src/storage/run_boundary.py`, `src/reporting/run_record.py`, `src/reporting/scoreboard.py` | changed / new / changed | Boundaries in any order; the Run 1 line from the record | 1-2 |
| `src/analytics/black_scholes.py`, `src/analytics/shock.py` | changed | `prob_otm_d2`, `implied_vol`; `index_move_loss` | 3 |
| `src/common/fact_types.py` | new | `Fact`, `FactBlock`, rendering, freshness, trimming | 4 |
| `src/storage/roll_answers.py`, `src/execution/roll_pipeline.py`, `src/monitor/intraday.py` | new / changed / changed | Marks, decisions, the dry run | 5 |
| `src/reporting/book_facts.py` | new | Book truth: pure core and loader | 6-7 |
| `src/analytics/market_state.py` | new | Market-state facts | 8 |
| `src/reporting/event_facts.py`, `src/common/macro_calendar.py`, `config/macro_calendar.yaml` | new / changed / changed | The 45-day horizon | 9, 11 |
| `src/reporting/name_facts.py` | new | Per-name levels, value line, 8-Ks | 10 |
| `src/news/collectors.py`, `src/news/service.py`, `src/news/dossier.py` | changed | Missing-actual alert, dossier priority | 11 |
| `src/reporting/track_record.py` | new | The §8.5 block | 12 |
| `src/common/grounding.py`, `src/news/grounding.py` | new / changed | Shared grounding | 13 |
| `src/claude/picture_context.py`, `src/claude/dossier_context.py` | changed | §8.6 freshness on the existing blocks | 14 |
| `src/claude/fact_context.py`, `src/claude/prompts/*.py`, `src/claude/runner.py`, `src/orchestrator/scan.py`, `src/claude/book_context.py` | new / changed / deleted | The fact context in both calls | 15 |
| `src/storage/review_outcomes.py`, `src/storage/roll_reviews.py`, `src/common/schemas.py`, `src/claude/parser.py` | new / changed | Outcomes, stamps, the structured roll review | 16 |
| `src/storage/x1_proposals.py`, `src/notify/formatters.py`, `src/notify/approval_service.py` | new / changed | X1 | 17 |
| `src/claude/eval/valuation.py`, `src/claude/eval/sizing_counterfactual.py` | new / changed | The shared valuation | 18 |
| `src/claude/eval/episode_stats.py` | new | Metric, controls, bootstrap, posterior | 19 |
| `src/claude/eval/episodes.py` | new | Recorder and resolver | 20 |
| `scripts/episode_report.py`, `src/claude/eval/episode_report.py` | new | The human-read report | 21 |
| `src/claude/eval/demotion_sim.py`, `docs/runs/run-2/preregistration-mastermind-b1.md` | new | The simulation; the pre-registration | 22 |
| `src/storage/claude_rungs.py`, `scripts/claude_rungs.py` | new | Rungs, blockers, sign-off, demotion | 23 |
| `src/engine/regime_limits.py`, `src/notify/sender.py`, `src/notify/approval_service.py`, `src/orchestrator/eod_report.py` | changed | Rung reads and automatic demotion | 24 |
| `src/storage/claim_audits.py`, `scripts/claim_audit.py` | new | The blinded audit | 25-26 |
| `src/api/routers/claude_context.py`, `src/api/models/claude_context.py`, `web/features/claude-context/*` | changed | The page | 27-28 |
| `tests/test_mastermind_b1_fence.py` | new | B1's fence assertions | 4 onwards (grows) |

---

## Section A: Housekeeping (Tasks 1-2) · model: sonnet (effort medium)

**Entry checks.**
1. The A0 row is filled and its baseline recorded.
2. `git -C .claude/worktrees/mastermind-b1 log --oneline -1` shows the branch on `main`'s head (2a13dfc or a later
   docs-only commit).
3. `grep -n "run <= last.run or at_utc <= last.at" src/storage/run_boundary.py` prints one line (F1);
   `grep -n "def run1_figures\|def _run1_line" src/reporting/scoreboard.py` prints two (F2).

**Reads:** CLAUDE.md; this plan's Code facts, R-A1, R-A2; `src/storage/run_boundary.py`; `src/reporting/scoreboard.py`
`:520-560`; `tests/test_run_boundary.py`; `tests/test_scoreboard.py:180-216`; the front matter of
`docs/runs/run-1/README.md`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_run_boundary.py tests/test_run_record.py tests/test_scoreboard.py`
green.

### Task 1: Run boundaries in any order

**Files:** Modify `src/storage/run_boundary.py:8-10` (docstring) and `:68-96` (`mark_boundary`). Test
`tests/test_run_boundary.py`.

**Interfaces:** Produces `mark_boundary(run, at, nlv_usd, note="") -> RunBoundary` (signature unchanged; new ordering
rule R-A1).

- [ ] **Step 1: Append the failing tests** to `tests/test_run_boundary.py`:

```python
RUN1_AT = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)


def test_an_earlier_run_may_be_marked_after_a_later_one() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0, "Run 1 liquidated")
    b1 = rb.mark_boundary(1, RUN1_AT, 787_576.0, "Run 1 start")
    assert (b1.run, b1.day) == (1, date(2026, 6, 22))
    assert [b.run for b in rb.all_boundaries()] == [1, 2]
    assert rb.current() is not None and rb.current().run == 2  # current stays the newest run
    assert rb.retention_floor() == RUN1_AT


def test_an_inserted_run_must_keep_runs_and_instants_in_step() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    with pytest.raises(ValueError, match="already marked"):
        rb.mark_boundary(2, RUN1_AT, 1.0)
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(1, RUN2_AT + timedelta(days=1), 1.0)  # run 1 after run 2's instant
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(1, RUN2_AT, 1.0)  # the same instant
    with pytest.raises(ValueError, match="increase together"):
        rb.mark_boundary(3, RUN1_AT, 1.0)  # run 3 before run 2
    assert [b.run for b in rb.all_boundaries()] == [2]
```

- [ ] **Step 2: Run** `python -m pytest -q tests/test_run_boundary.py -k "earlier_run or in_step"`. Expected: FAIL
  ("does not follow run 2").
- [ ] **Step 3: Replace the order check** in `mark_boundary` (the `last = current()` block) with:

```python
    at_utc = at.astimezone(UTC)
    rows = all_boundaries()
    if any(b.run == run for b in rows):
        raise ValueError(f"run {run} is already marked: a boundary is never rewritten")
    for b in rows:
        if (b.run < run) != (b.at < at_utc) or b.at == at_utc:
            raise ValueError(
                f"run {run} at {at_utc.isoformat()} breaks the order of run {b.run} at "
                f"{b.at.isoformat()}: runs and instants must increase together"
            )
```

  and the docstring bullet to: "``mark_boundary`` refuses a run number already marked, a non-positive NLV, and any row
  that would break the order: across every boundary, runs and instants increase together. An earlier run may be marked
  after a later one (Run 1's start after Run 2's, Mastermind B1 Task 1); a boundary is history and is never rewritten."
- [ ] **Step 4: Run** `python -m pytest -q tests/test_run_boundary.py`. Expected: PASS (12 tests; the existing
  `test_a_boundary_is_never_rewritten_or_out_of_order` still passes).
- [ ] **Step 5: Commit** `feat(run-boundary): mark an earlier run when runs and instants stay in step` with the
  Progress log row.

### Task 2: The Run 1 line from the record

**Files:** Create `src/reporting/run_record.py`, `tests/test_run_record.py`. Modify `src/reporting/scoreboard.py`
(`_run1_line` `:540-550`; delete `run1_figures` `:524-537`), `tests/test_scoreboard.py:189-214`.

**Interfaces:** Produces `run_record.run1_line(path=RUN1_RECORD) -> tuple[str | None, str | None]` (line, why) and
`front_matter(path) -> dict`. Task 12 consumes `run1_line`.

- [ ] **Step 1: Write `tests/test_run_record.py`:**

```python
"""Mastermind B1 Task 2: the Run 1 line from the run's own record."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.reporting.run_record import RUN1_RECORD, front_matter, run1_line
from src.storage import run_boundary as rb

RUN1_AT = datetime(2026, 6, 22, 20, 0, tzinfo=UTC)
RUN2_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def test_the_committed_record_has_the_figures_the_line_reads() -> None:
    fm = front_matter(RUN1_RECORD)
    assert fm["return_pct"]["from_start"] == pytest.approx(-25.23)
    assert fm["benchmarks_pct"]["start_to_end"]["spy_qqq_50_50"] == pytest.approx(-6.45)


def test_the_line_needs_both_boundaries() -> None:
    assert run1_line() == (None, "run 1 or run 2 boundary not marked")
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert run1_line()[0] is None


def test_the_line_reads_the_record_when_the_dates_agree() -> None:
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    rb.mark_boundary(1, RUN1_AT, 787_576.0)
    assert run1_line() == (
        "Run 1 (Jun 22 – Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark "
        "−6.5%; see docs/runs/run-1",
        None,
    )


def test_a_record_that_disagrees_with_the_boundaries_is_withheld(tmp_path: Path) -> None:
    rb.mark_boundary(1, datetime(2026, 6, 23, 20, 0, tzinfo=UTC), 787_576.0)
    rb.mark_boundary(2, RUN2_AT, 588_867.0)
    assert run1_line() == (None, "run 1 record and boundaries disagree")
    bad = tmp_path / "README.md"
    bad.write_text("no front matter\n")
    assert run1_line(bad) == (None, "run 1 record unreadable")
```

- [ ] **Step 2: Run** it. Expected: FAIL (`ModuleNotFoundError: src.reporting.run_record`).
- [ ] **Step 3: Create `src/reporting/run_record.py`:**

```python
"""The Run 1 line every report shows, read from the run's own record (Mastermind spec §8.5 item 3
and §2.4 "where they differ, the record governs"; Mastermind B1 Task 2).

``docs/runs/run-1/README.md`` opens with YAML front matter that holds the run's authoritative
figures. The line is shown only when the record's dates agree with the ``run_boundaries`` rows
for runs 1 and 2, so a record and a boundary that disagree are never shown as one fact.
Read-only reporting tier: it opens one committed file and reads the boundaries.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from src.storage import run_boundary

RUN1_RECORD = Path(__file__).resolve().parents[2] / "docs" / "runs" / "run-1" / "README.md"
MINUS = "−"


def front_matter(path: Path) -> dict:
    """The YAML between the first two ``---`` lines of *path*; ``{}`` when there is none."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    data = yaml.safe_load(text[4:end])
    return data if isinstance(data, dict) else {}


def _signed(value: float) -> str:
    rounded = round(value, 1)
    return f"{MINUS}{abs(rounded):.1f}%" if rounded < 0 else f"{rounded:.1f}%"


def run1_line(path: Path = RUN1_RECORD) -> tuple[str | None, str | None]:
    """``(line, None)``, or ``(None, why)`` when the record or a boundary is missing or the
    record's dates disagree with the boundaries."""
    b1, b2 = run_boundary.boundary_for(1), run_boundary.boundary_for(2)
    if b1 is None or b2 is None:
        return None, "run 1 or run 2 boundary not marked"
    try:
        fm = front_matter(path)
        start, end = fm["start_date"], fm["end_date"]
        account = float(fm["return_pct"]["from_start"])
        bench = float(fm["benchmarks_pct"]["start_to_end"]["spy_qqq_50_50"])
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError):
        return None, "run 1 record unreadable"
    if start != b1.day or end != b2.day:
        return None, "run 1 record and boundaries disagree"
    span = f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
    return (
        f"Run 1 ({span}), pre-envelope rules, closed: {_signed(account)} vs benchmark "
        f"{_signed(bench)}; see docs/runs/run-1",
        None,
    )
```

- [ ] **Step 4: Point the scoreboard at it.** `_run1_line()` becomes `return run_record.run1_line()[0]` (import
  `from src.reporting import run_record`); delete `run1_figures`. In `tests/test_scoreboard.py` replace
  `test_the_run_1_line_reproduces_the_record` with `test_the_scoreboard_shows_the_records_run_1_line` (marks both
  boundaries, asserts `sb._run1_line() == run_record.run1_line()[0]` and that it ends `"see docs/runs/run-1"`), keep
  `test_the_run_1_line_is_none_until_both_boundaries_exist`, and drop the now-unused `_evidence_closes` helper if
  nothing else uses it.
- [ ] **Step 5: Run** `python -m pytest -q tests/test_run_record.py tests/test_scoreboard.py tests/test_scoreboard_lines.py
  tests/test_api_scoreboard.py`. Expected: PASS.
- [ ] **Step 6: Commit** `feat(reporting): the Run 1 line reads the run's own record`.

---

## Section B: Book truth and the dry-run roll answer (Tasks 3-7) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section A's exit gate passed and the operator answered the stop.
2. `grep -n "approval_id = queue_roll_candidate" src/execution/roll_pipeline.py` prints `:427`;
   `grep -n "def handle_roll_trigger" src/monitor/intraday.py` prints `:537`; `grep -n "def scenario_loss"
   src/analytics/shock.py` prints `:166`.

**Reads:** CLAUDE.md (core invariant, the reporting tier, the regime family); spec §8.1; this plan's F3, F4, F10, R-B1
to R-B5; `src/analytics/black_scholes.py`; `src/analytics/shock.py`; `src/execution/roll_pipeline.py:272-445`;
`src/monitor/intraday.py:440-650, 860-930`; `src/storage/envelope_switches.py:268-380`; `src/reporting/scoreboard.py`;
`src/common/hedge_view.py`; `src/common/books.py` (`les_exposure`); `src/claude/book_context.py:163-243`
(`load_stopouts`, ported in Task 7).

**Exit gate.** G1-G4; `python -m pytest -q tests/test_bs_d2_and_iv.py tests/test_fact_layer_core.py
tests/test_roll_answers.py tests/test_roll_evaluate.py tests/test_monitor_roll_eval.py tests/test_book_facts_core.py
tests/test_book_facts_loader.py tests/test_mastermind_b1_fence.py` green.

### Task 3: N(d2), implied vol, the ±5% scenarios

**Files:** Modify `src/analytics/black_scholes.py` (append), `src/analytics/shock.py` (after `scenario_loss`,
`:193`). Test `tests/test_bs_d2_and_iv.py`, `tests/test_shock.py` (append).

**Interfaces:** Produces `prob_otm_d2(spot, strike, dte, iv, right, r=0.05) -> float | None`,
`implied_vol(price, spot, strike, dte, right, r=0.05, *, lo=0.01, hi=5.0, tol=1e-5) -> float | None`,
`shock.index_move_loss(inputs: ShockInputs, index_move: float, *, include_long: bool) -> tuple[float, tuple[str, ...]]`.

- [ ] **Step 1: Write `tests/test_bs_d2_and_iv.py`:**

```python
"""Mastermind B1 Task 3: N(d2) and implied volatility (pure math)."""

from __future__ import annotations

import math

import pytest

from src.analytics.black_scholes import bs_delta, bs_price, implied_vol, prob_otm_d2


def test_prob_otm_is_n_d2_not_one_minus_delta() -> None:
    p = prob_otm_d2(100.0, 95.0, 30, 0.30, "P")
    delta = bs_delta(100.0, 95.0, 30, 0.30, "P")
    assert p is not None and delta is not None
    assert p == pytest.approx(0.7261, abs=1e-3)
    assert 1 - abs(delta) - p > 0.02  # 1 - |delta| is N(-d1): a different, larger number here


def test_put_and_call_at_the_same_strike_sum_to_one() -> None:
    put = prob_otm_d2(100.0, 100.0, 45, 0.25, "P")
    call = prob_otm_d2(100.0, 100.0, 45, 0.25, "C")
    assert put is not None and call is not None
    assert put + call == pytest.approx(1.0)


@pytest.mark.parametrize("args", [(0, 95, 30, 0.3), (100, 95, 0, 0.3), (100, 95, 30, 0.0)])
def test_degenerate_inputs_give_none(args) -> None:
    assert prob_otm_d2(*args, "P") is None


def test_implied_vol_round_trips_a_price() -> None:
    price = bs_price(100.0, 95.0, 30, 0.42, "P")
    assert price is not None
    iv = implied_vol(price, 100.0, 95.0, 30, "P")
    assert iv is not None and iv == pytest.approx(0.42, abs=1e-3)


def test_implied_vol_refuses_a_price_below_intrinsic() -> None:
    disc = 95.0 * math.exp(-0.05 * 30 / 365) - 80.0
    assert implied_vol(disc - 1.0, 80.0, 95.0, 30, "P") is None
    assert implied_vol(0.0, 100.0, 95.0, 30, "P") is None
```

  and append to `tests/test_shock.py` (reuse its existing `ShockInputs` fixture builder):
  `test_index_move_loss_matches_s10_at_minus_ten` (`index_move_loss(inputs, -0.10, include_long=False)` equals
  `scenario_loss(inputs, "S10", include_long=False)`) and `test_index_move_loss_is_a_gain_on_a_rally`
  (`index_move_loss(inputs, +0.05, include_long=False)[0] < 0` for a long-only book).
- [ ] **Step 2: Run** both files. Expected: FAIL (import errors).
- [ ] **Step 3: Append to `src/analytics/black_scholes.py`:**

```python
def prob_otm_d2(
    spot: float,
    strike: float,
    dte: int,
    iv: float,
    right: str,
    r: float = 0.05,
) -> float | None:
    """The risk-neutral probability the option expires out of the money: ``N(d2)`` for a put,
    ``N(-d2)`` for a call (Mastermind spec §8.1, labelled "N(d2)" wherever shown). It is not the
    probability of assignment (early exercise, the path) and not 1 - |delta| (that is N(d1)).
    Args mirror :func:`bs_delta`; None on degenerate inputs."""
    if spot <= 0 or strike <= 0 or dte <= 0 or iv <= 0:
        return None
    t = dte / 365.0
    try:
        sqrt_t = math.sqrt(t)
        d2 = (math.log(spot / strike) + (r - 0.5 * iv * iv) * t) / (iv * sqrt_t)
    except (ValueError, ZeroDivisionError):
        return None
    return float(norm.cdf(d2)) if right == "P" else float(norm.cdf(-d2))


def implied_vol(
    price: float,
    spot: float,
    strike: float,
    dte: int,
    right: str,
    r: float = 0.05,
    *,
    lo: float = 0.01,
    hi: float = 5.0,
    tol: float = 1e-5,
) -> float | None:
    """The Black-Scholes volatility (decimal) that prices *price* per share, by bisection on
    [*lo*, *hi*]. None when the price is not inside the model's range at that spot (below the
    discounted intrinsic value, or above the price at *hi*), or the inputs are degenerate."""
    if price <= 0 or spot <= 0 or strike <= 0 or dte <= 0:
        return None
    p_lo, p_hi = (
        bs_price(spot, strike, dte, lo, right, r),
        bs_price(spot, strike, dte, hi, right, r),
    )
    if p_lo is None or p_hi is None or not p_lo <= price <= p_hi:
        return None
    a, b = lo, hi
    for _ in range(100):
        mid = (a + b) / 2.0
        p = bs_price(spot, strike, dte, mid, right, r)
        if p is None:
            return None
        if abs(p - price) < tol:
            return mid
        if p < price:
            a = mid
        else:
            b = mid
    return (a + b) / 2.0
```

  and add to `src/analytics/shock.py`:

```python
def index_move_loss(
    inputs: ShockInputs, index_move: float, *, include_long: bool
) -> tuple[float, tuple[str, ...]]:
    """The book's loss at an index move of *index_move* (a fraction: -0.05 is SPY -5%) as percent
    of NLV, built exactly as S10 (each name by its Blume beta, a leveraged ETF at leverage x its
    governing index's beta, full revaluation), and the symbols it could not value. Display only
    (Mastermind B1, the BOOK block's -5% / +5% lines); no gate reads it."""
    if not inputs.nlv > 0:
        return 0.0, ("NLV",)
    total = 0.0
    missing: set[str] = set()
    for line in _counted(inputs.lines, include_long):
        try:
            move = name_move(line.symbol, index_move, inputs, scenario="S10")
        except KeyError:
            missing.add(line.symbol.upper())
            continue
        pnl = line_pnl(line, move)
        if pnl is None:
            missing.add(line.symbol.upper())
            continue
        total += pnl
    return -total / inputs.nlv * 100.0, tuple(sorted(missing))
```

- [ ] **Step 4: Run** both files and `tests/test_shock*.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(analytics): N(d2), implied vol and an index-move loss for the fact layer`.

### Task 4: Fact blocks and freshness

**Files:** Create `src/common/fact_types.py`, `tests/test_fact_layer_core.py` (the block tests; Task 13 appends the
grounding tests), `tests/test_mastermind_b1_fence.py`.

**Interfaces:** Produces `Fact`, `FactBlock`, `PREFIXES`, `is_stale`, `fact_ids`, `render_block`, `shown_facts` (code
below) plus `trim(block: FactBlock, max_tokens: int) -> FactBlock` (drops facts from the end until
`tokens(render_block(...)) <= max_tokens`, adding the count to `dropped`; never drops below zero facts) and the
freshness constants `BOOK_RTH = timedelta(minutes=5)` (a live short mark; the BOOK block itself ages by `BOOK_SNAPSHOT_RTH = timedelta(minutes=20)`, R-D2b), `BOOK_CLOSED = timedelta(hours=18)`, `PICTURE =
timedelta(hours=6)`, `DOSSIER_WEEKDAYS = 3`, `DAILY = timedelta(hours=26)`.

- [ ] **Step 1: Write the block tests** (`tests/test_fact_layer_core.py`, the first three tests and fixtures below)
  plus `test_trim_drops_from_the_end_and_counts` (a 10-fact block trimmed to 30 tokens keeps its first facts, its
  `dropped` grows by the number removed, and its rendering fits) and **`tests/test_mastermind_b1_fence.py`** with
  `test_fact_types_imports_only_the_standard_library` (an `ast` walk of `src/common/fact_types.py`: every import is
  `__future__`, `dataclasses`, `datetime`, `math` or `collections.abc`).

```python
"""Mastermind B1 Tasks 2 and 11: fact blocks and grounding (pure)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.common.fact_types import Fact, FactBlock, fact_ids, render_block, shown_facts

NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


def _book(as_of: datetime | None = NOW - timedelta(minutes=2)) -> FactBlock:
    return FactBlock(
        "BOOK",
        "BK",
        (
            Fact("account.nlv", "NLV $588,727", (588_727.0,)),
            Fact("pos.PLTR.prob_otm", "PLTR 150P prob_otm 0.81 [N(d2)]", (150.0, 0.81)),
            Fact("name.PLTR.support", "PLTR support $148.20", (148.20,), level=True),
        ),
        as_of,
        timedelta(minutes=5),
        "portfolio_snapshots",
        dropped=2,
    )


def test_a_fresh_block_renders_ids_in_order_and_says_what_was_dropped() -> None:
    text = render_block(_book(), NOW)
    assert text.splitlines()[0] == ("=== BOOK (as of 2026-11-20 14:58Z; portfolio_snapshots) ===")
    assert "BK1 NLV $588,727" in text and "BK3 PLTR support $148.20" in text
    assert text.endswith("(2 more left out by the size limit)")


def test_a_stale_block_shows_no_fact_and_grounds_nothing() -> None:
    stale = _book(NOW - timedelta(minutes=6))
    assert render_block(stale, NOW) == ("=== BOOK (STALE since 2026-11-20 14:54Z; not shown) ===")
    assert shown_facts([stale], NOW) == {}
    assert "STALE since unknown" in render_block(_book(None), NOW)
```

- [ ] **Step 2: Run** them. Expected: FAIL (import error).
- [ ] **Step 3: Create `src/common/fact_types.py`:**

```python
"""The Mastermind fact layer's shared shapes (spec §8, §8.6; Mastermind B1 Task 2).

Every fact is built by deterministic Python, carries ``as_of`` and ``source``, and is read-only:
Claude reads facts, never writes one. A block renders as ``=== NAME (as of ...; source) ===``
followed by one ``<prefix><n> <text>`` line per fact. Ids are positional (``BK1``, ``BK2`` ...)
and stable within one rendered prompt, which is all grounding needs. Standard library only, so
the reporting tier, the analytics tier and the reasoning layer can all import it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

PREFIXES = ("BK", "MK", "EV", "NM", "TR")


@dataclass(frozen=True, slots=True)
class Fact:
    key: str  # a stable semantic key ("account.nlv", "pos.NVDA 261127P205.prob_otm")
    text: str  # the line as shown, without its id
    values: tuple[float, ...] = ()  # every number the line shows, for grounding
    level: bool = False  # a Python price level a falsifier may cite (§8.6)


@dataclass(frozen=True, slots=True)
class FactBlock:
    name: str  # "BOOK" | "MARKET STATE" | "EVENTS (45 DAYS)" | "NAMES" | "TRACK RECORD"
    prefix: str  # one of PREFIXES
    facts: tuple[Fact, ...]
    as_of: datetime | None  # aware UTC; None = unknown, which reads stale
    max_age: timedelta  # the §8.6 freshness limit
    source: str
    dropped: int = 0  # facts left out by a size limit; the block says so
    note: str = ""  # one line shown under the header (a label, a gap)


def is_stale(block: FactBlock, now: datetime) -> bool:
    """True when the block has no ``as_of`` or is older than its ``max_age`` at *now*."""
    return block.as_of is None or now - block.as_of > block.max_age


def fact_ids(block: FactBlock) -> dict[str, Fact]:
    """``{"BK1": fact, ...}`` in render order."""
    return {f"{block.prefix}{i}": f for i, f in enumerate(block.facts, 1)}


def _when(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%d %H:%MZ")


def render_block(block: FactBlock, now: datetime) -> str:
    """The block as prompt text. A stale block renders as its header with ``STALE since ...``
    and no facts (§8.6: labelled and dropped), so nothing stale can be cited or grounded."""
    if is_stale(block, now):
        since = _when(block.as_of) if block.as_of else "unknown"
        return f"=== {block.name} (STALE since {since}; not shown) ==="
    assert block.as_of is not None
    lines = [f"=== {block.name} (as of {_when(block.as_of)}; {block.source}) ==="]
    if block.note:
        lines.append(block.note)
    lines += [f"{fid} {fact.text}" for fid, fact in fact_ids(block).items()]
    if block.dropped:
        lines.append(f"({block.dropped} more left out by the size limit)")
    return "\n".join(lines)


def shown_facts(blocks: list[FactBlock], now: datetime) -> dict[str, Fact]:
    """Every fact id a prompt built from *blocks* shows (stale blocks show none)."""
    out: dict[str, Fact] = {}
    for b in blocks:
        if not is_stale(b, now):
            out.update(fact_ids(b))
    return out
```

  then add the constants above and `trim` (use `math.ceil(len(text) / 4)` for tokens).
- [ ] **Step 4: Run** them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(common): the fact layer's block shape and freshness`.

### Task 5: The roll answers and the dry run

**Files:** Create `src/storage/roll_answers.py`, `tests/test_roll_answers.py`. Modify `src/storage/models.py` (new
`RollAnswerRow`), `src/execution/roll_pipeline.py:272-433`, `src/monitor/intraday.py` (`RollEvalState` `:447-453`,
`handle_roll_trigger` `:537-648`), `src/common/config.py` (`ClaudeCfg`: `facts`), `config/examples/settings.yaml`,
`src/orchestrator/eod_report.py` (`_retention_step` `:814`). Test also `tests/test_roll_evaluate.py`,
`tests/test_monitor_roll_eval.py`.

**Interfaces:**
- Produces `RollAnswerRow` (`roll_answers`): `id`, `created_at` (naive UTC), `kind` (`"mark"` | `"decision"`),
  `position_symbol` (String 32, index), `con_id` (int, nullable, index), `underlying` (String 16, index), `spot`,
  `mid`, `delta`, `iv` (floats, nullable), `trigger_state` (String 40, nullable), `action` (String 20, nullable),
  `reason` (String 80, nullable), `detail` (Text, default ""), `source` (String 8, nullable: `policy` | `dry_run`),
  `approval_id` (int, nullable).
- Produces `roll_answers.record_mark(pos: PositionSnapshot, quote: OptionQuote, trigger_state: str, *, now: datetime)
  -> None`, `record_decision(pos, decision: RollDecision, *, source: Literal["policy","dry_run"], approval_id: int |
  None, now: datetime) -> None`, `latest_marks(con_ids: Iterable[int]) -> dict[int, RollAnswerRow]`,
  `latest_decisions(con_ids) -> dict[int, RollAnswerRow]`, `decided_since(con_id: int, since: datetime) -> bool`,
  `purge_before(at: datetime) -> int`. All writes swallow and log errors (a record must never break the monitor).
- Produces `evaluate_roll(..., dry_run: bool = False)`.
- Config `ClaudeFactsCfg` on `ClaudeCfg.facts`: `enabled: bool = True`, `roll_mark_minutes: int = 5`,
  `review_max_tokens: int = 3000`, `roll_max_tokens: int = 2000`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_roll_evaluate.py`, appended:

```python
async def test_a_dry_run_decides_the_same_and_queues_nothing(wired, db) -> None:
    from src.storage.models import ApprovalRow

    decision, approval_id = await _evaluate(dry_run=True)
    assert decision.action == "roll" and decision.candidate is not None
    assert approval_id is None
    with db() as s:
        assert s.query(ApprovalRow).count() == 0
    live, live_id = await _evaluate()  # the live path still queues after a dry run
    assert live.action == "roll" and live_id is not None


async def test_a_dry_run_never_returns_the_pending_id(wired, db) -> None:
    _, live_id = await _evaluate()
    decision, approval_id = await _evaluate(dry_run=True)
    assert live_id is not None and decision.reason == "roll_pending" and approval_id is None
```

  - `tests/test_roll_answers.py`: `test_record_mark_and_latest` (two marks for one con_id, `latest_marks` returns the
    newer), `test_record_decision_keeps_source_and_approval` (`source="dry_run"`, `approval_id=None` round-trips),
    `test_decided_since`, `test_purge_before_keeps_the_floor`, `test_a_write_failure_is_swallowed` (monkeypatch
    `session_scope` to raise; `record_mark` returns `None`).
  - `tests/test_monitor_roll_eval.py`, appended (reuse its fixtures and clock patching):
    `test_marks_are_written_at_most_once_per_window` (ten ticks for one short within 5 minutes in RTH write one
    `mark`; a tick 5 minutes later writes a second), `test_no_mark_outside_rth`,
    `test_an_untriggered_short_marks_no_trigger` (`trigger_state == "no_trigger"`),
    `test_a_standing_answer_marks_standing` (`trigger_state == "standing:assign"`),
    `test_a_policy_decision_is_recorded` (an evaluation inside the window writes a `decision` row with
    `source="policy"` and the approval id),
    `test_a_dry_run_runs_once_per_reevaluate_window` (a triggered short in the first
    `roll.trigger.min_minutes_after_open` minutes calls `evaluate_roll(..., dry_run=True)` once across ten ticks,
    records `source="dry_run"`, sends no Telegram message and queues no approval).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: `evaluate_roll(dry_run=)`.** Add the parameter (last, default `False`); on the pending path return
  `decision, (None if dry_run else existing)`; replace the `else:` that queues (`:426`) with `elif not dry_run:`; add
  to the docstring: "*dry_run* (Mastermind B1 Task 5) computes the same decision, decision-time gate included, and
  queues nothing: the approval id is always None."
- [ ] **Step 4: The model, the storage module, the config.** `RollAnswerRow` as above in `src/storage/models.py`,
  docstring naming its only writer. `src/storage/roll_answers.py` with the functions above (session_scope; naive UTC).
  `ClaudeFactsCfg` and its block in `config/examples/settings.yaml` under `claude:`:

```yaml
  facts:                     # Mastermind B1: the read-only fact layer in the review and roll prompts
    enabled: true            # false = the prompts as before B1 (no fact blocks)
    roll_mark_minutes: 5     # the monitor records each short's live mark at most this often (RTH)
    review_max_tokens: 3000  # fact blocks added to a candidate review, at most (characters / 4)
    roll_max_tokens: 2000    # fact blocks added to a roll review, at most
```

- [ ] **Step 5: The monitor.** In `RollEvalState` add `last_mark: dict[str, float]` and `last_dry: dict[str, float]`
  (monotonic seconds, per position symbol). In `handle_roll_trigger`, before the alert-window return:
  1. if `minutes_since_open(now)` is `None`, return `None` (outside RTH: no mark, as before);
  2. compute `trigger` (moved up from `:564`); compute `standing = _decisions_sent_today(pos.symbol) & _STANDING`;
  3. if `t - state.last_mark.get(key, -inf) >= cfg.claude.facts.roll_mark_minutes * 60`: `record_mark(pos, quote,
     "no_trigger" if trigger is None else (f"standing:{sorted(standing)[0]}" if standing else trigger), now=...)`
     and set `last_mark`;
  4. if the alert window is closed and `trigger` is set and `not standing` and
     `t - state.last_dry.get(key, -inf) >= cfg.roll.trigger.reevaluate_minutes * 60` and `ib is not None`: set
     `last_dry`, `decision, _ = await evaluate_roll(ib, live, chat_id=chat_id, ttl_minutes=..., dry_run=True)` (with
     `live` built as at `:582`),
     `record_decision(pos, decision, source="dry_run", approval_id=None, now=...)`, and return `None` (no card, no
     review);
  5. otherwise the existing flow; after `evaluate_roll` (`:590-592`) add `record_decision(pos, decision,
     source="policy", approval_id=approval_id, now=...)` for every decision, `defer` included.
  The dry-run task runs inside the same `inflight` guard as the live one.
- [ ] **Step 6: Retention.** In `eod_report._retention_step` call `roll_answers.purge_before(floor)` when
  `run_boundary.retention_floor()` is not `None`.
- [ ] **Step 7: Run** the three test files and `tests/test_monitor*.py tests/test_roll*.py`. Expected: PASS.
- [ ] **Step 8: Commit** `feat(monitor): record each short's live mark and the roll policy's answer, with a dry run`.

### Task 6: Book truth, the pure core

**Files:** Create `src/reporting/book_facts.py` (the pure core; Task 7 appends the loader),
`tests/test_book_facts_core.py`.

**Interfaces:** Produces `ShortMark`, `PolicyAnswer`, `position_facts(...)`, `name_facts(...)`,
`committed_collateral(...)`, `gross_nominal(...)` (code below), and
`account_facts(inp: AccountInputs) -> list[Fact]` with

```python
@dataclass(frozen=True, slots=True)
class AccountInputs:
    account: AccountSnapshot
    positions: tuple[PositionSnapshot, ...]
    spots: Mapping[str, float]  # underlying -> spot used for the book (live mark, else close)
    envelope: EnvelopeRead | None  # the newest envelope_snapshots row, as plain values
    scenario_pct: Mapping[str, float | None]  # {"-5": ..., "+5": ...}: index_move_loss, stored IV
    drawdown_3s: float | None  # percent, circuit_breakers' 3-session window
    drawdown_slow: float | None  # percent, the slow window
    halted: bool
    halt_source: str
    slow_tripped: bool
    sectors: Mapping[str, str]  # underlying -> sector (universe.yaml)
    tech_linked: frozenset[str]
    sleeve_switch: str
    les_value: float | None
    hedge_line: str  # hedge_view summary, "none open" when empty
    scoreboard: ScoreboardRead | None
    protections: tuple[ProtectionStatus, ...]
    gate_open: bool
    gate_reasons: tuple[str, ...]
    manual_s10_points: float | None
    budget_points: float
```

  `EnvelopeRead` (captured_at, s10, s20, g10, p20, t20, s_smh and each `_net`, uew, s10_limit, s20_limit, uew_limit,
  cash_after_itm, nlv, enforce) and `ScoreboardRead` (return_pct, bench_return_pct, excess_pct, beta20, beta60,
  drawdown_pct, bench_drawdown_pct, mandate_state, mandate_leg) are frozen dataclasses in the same module.
  `account_facts` emits exactly the R-B5 keys, in that order, each with its numbers in `values`; a `None` input leaves
  its line out (never zero); the envelope lines end `(envelope HH:MMZ)`; the ±5% lines end `[stored IV]`; `gate.p7`
  reads `P7 gate: open` or `P7 gate: shut (<reasons>)`; `budget.discretionary` reads
  `discretionary budget: <used> of <budget> S10 points used`.

- [ ] **Step 1: Write `tests/test_book_facts_core.py`:**

```python
"""Mastermind B1 Task 6: book truth's pure core."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.common.schemas import OptionRight, PositionSnapshot
from src.reporting.book_facts import (
    PolicyAnswer,
    ShortMark,
    committed_collateral,
    gross_nominal,
    name_facts,
    position_facts,
)

TODAY = date(2026, 11, 20)
AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


def _put(strike: float = 150.0, qty: float = -1.0, pnl: float | None = -181.59) -> PositionSnapshot:
    return PositionSnapshot(
        symbol="PLTR  261127P00150000",
        sec_type="OPT",
        position=qty,
        avg_cost=226.07,
        market_price=4.08,
        unrealized_pnl=pnl,
        right=OptionRight.PUT,
        strike=strike,
        expiry=date(2026, 11, 27),
        underlying="PLTR",
        con_id=932594859,
    )


def _facts(**kw):  # noqa: ANN003
    args = dict(
        today=TODAY,
        mark=ShortMark(AT, 151.0, 4.10, -0.42),
        close=149.0,
        stored_iv=0.55,
        atr=6.0,
        answer=None,
    )
    args.update(kw)
    return {f.key.rsplit(".", 1)[1]: f for f in position_facts(_put(), **args)}


def test_unrealised_is_a_share_of_the_credit() -> None:
    f = _facts()["pnl"]
    assert f.text == "PLTR Nov 27 150P x1: unrealised -$182 (-80% of the $226 credit)"


def test_distance_uses_the_live_spot_and_atr() -> None:
    f = _facts()["distance"]
    assert f.text == "PLTR Nov 27 150P: spot $151.00 (live), OTM by $1.00 (+0.7%, +0.2 ATR), DTE 7"


def test_the_close_stands_in_without_a_live_mark_and_says_so() -> None:
    f = _facts(mark=None)["distance"]
    assert "spot $149.00 (close), ITM by $1.00" in f.text


def test_assignment_cost_and_extrinsic() -> None:
    facts = _facts()
    assert facts["assign_cost"].text == (
        "PLTR Nov 27 150P: if assigned at today's price, -$100 in favour of the account"
    )
    assert facts["extrinsic"].text == "PLTR Nov 27 150P: extrinsic left $410 (mid $4.10)"


def test_prob_otm_is_n_d2_from_the_shorts_own_iv() -> None:
    f = _facts()["odds"]
    assert f.text.startswith("PLTR Nov 27 150P: delta -0.42, prob_otm 0.5")
    assert "[N(d2), implied from mid" in f.text and f.text.endswith("(neither is P(assignment))")


def test_stored_iv_is_used_and_named_when_the_mid_cannot_be_inverted() -> None:
    f = _facts(mark=ShortMark(AT, 140.0, 5.0, None))["odds"]  # mid under intrinsic
    assert "stored IV 55%" in f.text


def test_unknowns_are_left_out_never_zero() -> None:
    facts = _facts(mark=None, close=None, stored_iv=None, atr=None)
    assert set(facts) == {"pnl"}
    facts = {
        f.key: f
        for f in position_facts(
            _put(pnl=None),
            today=TODAY,
            mark=None,
            close=None,
            stored_iv=None,
            atr=None,
            answer=None,
        )
    }
    assert facts == {}


def test_the_policys_answer_is_shown_with_its_source() -> None:
    a = PolicyAnswer(AT, "none", "no_trigger", "mark")
    assert _facts(answer=a)["policy"].text == (
        "PLTR Nov 27 150P: roll policy says none (no_trigger; mark 15:00Z)"
    )


def test_name_lines_and_exposure() -> None:
    stock = PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        unrealized_pnl=-900.0,
        underlying="PLTR",
    )
    lines = {f.key: f.text for f in name_facts("PLTR", [stock, _put()], spot=151.0, basis=157.5)}
    assert lines["name.PLTR.shares"] == (
        "PLTR: 100 shares, wheel-adjusted basis $157.50, unrealised -$900"
    )
    assert lines["name.PLTR.exposure"] == (
        "PLTR: 1 open short(s); exposure if every put is assigned $30,100"
    )


def test_collateral_and_gross() -> None:
    stock = PositionSnapshot(
        symbol="PLTR",
        sec_type="STK",
        position=100.0,
        avg_cost=160.0,
        market_value=15_100.0,
        underlying="PLTR",
    )
    assert committed_collateral([stock, _put(qty=-2.0)]) == pytest.approx(30_000.0)
    assert gross_nominal([stock, _put(qty=-2.0)], {}) == pytest.approx(45_100.0)
```

  and add `account_facts` tests: `test_account_lines_follow_r_b5_order` (a full `AccountInputs` yields the R-B5 keys in
  order), `test_unknown_account_inputs_leave_their_line_out` (`envelope=None` removes the S10..U_ew and headroom
  lines; `scoreboard=None` the four `score.*` lines), `test_headroom_is_the_limit_less_s10`
  (`s10=11.2, s10_limit=15.0` → `account.headroom` text contains `3.8 points under L(t)`),
  `test_the_gate_line_names_its_reasons`.
- [ ] **Step 2: Run** it. Expected: FAIL (import error).
- [ ] **Step 3: Create `src/reporting/book_facts.py`** with the prototyped core below, then add `AccountInputs`,
  `EnvelopeRead`, `ScoreboardRead` and `account_facts` to the tests' contract.

```python
"""Book truth for Claude (Mastermind spec §8.1; Mastermind B1 Tasks 6-7).

Pure core: plain inputs in, ``Fact`` lines out. Every money figure is computed here, once, so the
prompt, the web page and the audit packet show the same numbers. ``prob_otm`` is N(d2), labelled
as such (delta is not P(assignment)); the IV behind it is the short's own, implied from its mid at
the mark's spot, else the stored IV, and the line names which. Read-only reporting tier: imports
nothing from the reasoning layer; the loader (Task 7) reads the trading DB and writes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from src.analytics.black_scholes import implied_vol, prob_otm_d2
from src.common.fact_types import Fact
from src.common.schemas import PositionSnapshot

MULT = 100


@dataclass(frozen=True, slots=True)
class ShortMark:
    """The monitor's latest live read of one short (``roll_answers`` kind ``mark``)."""

    at: datetime
    spot: float | None
    mid: float | None
    delta: float | None


@dataclass(frozen=True, slots=True)
class PolicyAnswer:
    """The roll policy's latest answer for one short (``roll_answers`` kind ``decision``, or a
    mark's ``no_trigger`` / ``standing:<action>`` reason)."""

    at: datetime
    action: str  # "none" | "roll" | "assign" | "close" | "hold" | "let_called_away" | "defer"
    reason: str
    source: str  # "policy" | "dry_run" | "mark"


def _money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def _label(p: PositionSnapshot) -> str:
    und = (p.underlying or p.symbol).upper()
    right = p.right.value if p.right else "?"
    exp = p.expiry.strftime("%b %d") if p.expiry else "?"
    return f"{und} {exp} {p.strike:g}{right}"


def position_facts(
    p: PositionSnapshot,
    *,
    today: date,
    mark: ShortMark | None,
    close: float | None,
    stored_iv: float | None,
    atr: float | None,
    answer: PolicyAnswer | None,
) -> list[Fact]:
    """The §8.1 per-position lines for one short option. ``n/a`` is written for anything
    unknown; nothing unknown is ever shown as zero."""
    assert p.sec_type == "OPT" and p.strike is not None and p.expiry is not None and p.right
    key = f"pos.{p.con_id or p.symbol}"
    label = _label(p)
    qty = abs(p.position)
    right = p.right.value
    spot = mark.spot if mark and mark.spot else close
    spot_src = "live" if mark and mark.spot else "close"
    mid = mark.mid if mark and mark.mid else p.market_price
    dte = (p.expiry - today).days
    out: list[Fact] = []

    credit = abs(p.avg_cost) * qty  # IBKR's option avg_cost is per contract
    if p.unrealized_pnl is not None and credit > 0:
        pct = p.unrealized_pnl / credit * 100
        out.append(
            Fact(
                f"{key}.pnl",
                f"{label} x{qty:g}: unrealised {_money(p.unrealized_pnl)} ({pct:+.0f}% of the "
                f"{_money(credit)} credit)",
                (p.unrealized_pnl, pct, credit),
            )
        )
    if spot:
        cushion = spot - p.strike if right == "P" else p.strike - spot
        pct = cushion / spot * 100
        atrs = cushion / atr if atr else None
        atr_txt = f", {atrs:+.1f} ATR" if atrs is not None else ""
        out.append(
            Fact(
                f"{key}.distance",
                f"{label}: spot ${spot:,.2f} ({spot_src}), {'OTM' if cushion >= 0 else 'ITM'} by "
                f"${abs(cushion):,.2f} ({pct:+.1f}%{atr_txt}), DTE {dte}",
                tuple(x for x in (spot, abs(cushion), pct, atrs, float(dte)) if x is not None),
            )
        )
        intrinsic = max(p.strike - spot, 0.0) if right == "P" else max(spot - p.strike, 0.0)
        if mid is not None:
            extrinsic = max(mid - intrinsic, 0.0) * MULT * qty
            out.append(
                Fact(
                    f"{key}.extrinsic",
                    f"{label}: extrinsic left {_money(extrinsic)} (mid ${mid:.2f})",
                    (extrinsic, mid),
                )
            )
        # Put: buying the shares at the strike against today's price. Call: the shares go at the
        # strike against today's price. Positive = a cost against the market.
        cost = (p.strike - spot) * MULT * qty if right == "P" else (spot - p.strike) * MULT * qty
        out.append(
            Fact(
                f"{key}.assign_cost",
                f"{label}: if assigned at today's price, {_money(cost)} "
                f"{'against' if cost >= 0 else 'in favour of'} the account",
                (abs(cost),),
            )
        )
        iv, iv_src = None, ""
        if mid is not None and dte > 0:
            iv, iv_src = implied_vol(mid, spot, p.strike, dte, right), "implied from mid"
        if iv is None and stored_iv:
            iv, iv_src = stored_iv, "stored IV"
        prob = prob_otm_d2(spot, p.strike, dte, iv, right) if iv else None
        delta = mark.delta if mark and mark.delta is not None else None
        parts = []
        if delta is not None:
            parts.append(f"delta {delta:+.2f}")
        if prob is not None:
            parts.append(f"prob_otm {prob:.2f} [N(d2), {iv_src} {iv:.0%}]")
        if parts:
            out.append(
                Fact(
                    f"{key}.odds",
                    f"{label}: " + ", ".join(parts) + " (neither is P(assignment))",
                    tuple(x for x in (delta, prob, (iv or 0) * 100) if x is not None),
                )
            )
    if answer is not None:
        out.append(
            Fact(
                f"{key}.policy",
                f"{label}: roll policy says {answer.action} ({answer.reason}; "
                f"{answer.source} {answer.at:%H:%MZ})",
            )
        )
    return out


def name_facts(
    name: str,
    positions: Sequence[PositionSnapshot],
    *,
    spot: float | None,
    basis: float | None,
) -> list[Fact]:
    """The §8.1 per-name lines: shares, wheel-adjusted basis, the shares' unrealised P&L, open
    shorts, and the exposure if every put is assigned (shares at spot plus put strikes)."""
    mine = [p for p in positions if (p.underlying or p.symbol).upper() == name]
    shares = sum(p.position for p in mine if p.sec_type == "STK")
    shorts = [p for p in mine if p.sec_type == "OPT" and p.position < 0]
    puts = sum(
        (p.strike or 0.0) * MULT * abs(p.position)
        for p in shorts
        if p.right and p.right.value == "P"
    )
    out: list[Fact] = []
    if shares:
        stock = next(p for p in mine if p.sec_type == "STK")
        pnl = stock.unrealized_pnl
        basis_txt = f", wheel-adjusted basis ${basis:,.2f}" if basis else ""
        pnl_txt = f", unrealised {_money(pnl)}" if pnl is not None else ""
        out.append(
            Fact(
                f"name.{name}.shares",
                f"{name}: {shares:,.0f} shares{basis_txt}{pnl_txt}",
                tuple(x for x in (shares, basis, pnl) if x is not None),
            )
        )
    if spot and (shares or puts):
        exposure = shares * spot + puts
        out.append(
            Fact(
                f"name.{name}.exposure",
                f"{name}: {len(shorts)} open short(s); exposure if every put is assigned "
                f"{_money(exposure)}",
                (float(len(shorts)), exposure),
            )
        )
    return out


def committed_collateral(positions: Sequence[PositionSnapshot]) -> float:
    """Every short put's strike x 100 x contracts (the collateral the puts commit)."""
    return sum(
        (p.strike or 0.0) * MULT * abs(p.position)
        for p in positions
        if p.sec_type == "OPT" and p.position < 0 and p.right and p.right.value == "P"
    )


def gross_nominal(positions: Sequence[PositionSnapshot], spots: Mapping[str, float]) -> float:
    """Long stock at market plus put collateral (nominal; U_ew is the envelope's)."""
    stock = sum(
        abs(p.market_value)
        if p.market_value is not None
        else abs(p.position) * spots.get((p.underlying or p.symbol).upper(), 0.0)
        for p in positions
        if p.sec_type == "STK" and p.position > 0
    )
    return stock + committed_collateral(positions)
```

- [ ] **Step 4: Run** it. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reporting): book truth's pure core (N(d2), assignment cost, account lines)`.

### Task 7: Book truth, the loader and the block

**Files:** Modify `src/reporting/book_facts.py` (append the loader). Create `tests/test_book_facts_loader.py`. Append
to `tests/test_mastermind_b1_fence.py`.

**Interfaces:** Produces `build_book_block(now: datetime, names: Sequence[str] | None = None) -> FactBlock` (prefix
`BK`, name `BOOK`, source `portfolio_snapshots + envelope_snapshots + roll_answers`, `as_of` = the newest
`portfolio_snapshots.captured_at`, `max_age` per R-B3) and `load_stopouts(*, days: int = 5, today: date | None = None)
-> dict[str, list[str]]` (ported verbatim from `src/claude/book_context.py:163-243`, with its helper
`_fallback_close_parts`). With `names=None` the block covers every held underlying; with names, the account lines plus
those names (per name: `name_facts`, then `position_facts` for each short, then its stop-outs as `stopout.<name>.<n>`
facts).

Sources (all read-only): `load_latest_portfolio_snapshot()`; the newest `EnvelopeSnapshotRow`; `roll_answers.latest_marks`
/ `latest_decisions` by con_id (a mark older than `BOOK_RTH` is not live: `ShortMark` is `None` for it); spot fallback
the newest `price_history` close; `iv_history` newest per underlying (decimal); ATR14 from `price_history` (Wilder,
14 sessions); basis `campaigns.adjusted_cost_basis_for(...) or avg_cost`; `shock_inputs.build_inputs(positions,
nlv=..., value_by_name={}, les_by_name=books.les_by_name_for_envelope(), ivs=shock_inputs.stored_ivs(underlyings))` then
`shock.index_move_loss` at -0.05 and +0.05; `circuit_breakers._drawdown_raw` and `slow_drawdown`;
`system_settings.is_halted` / `get_halt_source`; `slow_breaker.is_tripped`; `get_switch("leveraged_sleeve")`;
`books.les_exposure()`; `hedge_view`; `scoreboard.build_scoreboard(today)` (cached for 10 minutes per process);
`envelope_switches.protection_statuses()`; `stabilisation.gate_status(today)`; manual S10 use as
`engine.envelope.manual_s10_use(inputs, {s: o["manual"] for s, o in share_origin.shares_by_origin().items() if o.get("manual")})`; universe sectors and `regime.tech_linked`. Every
source is wrapped: a failure leaves its input `None` and adds its name to the block's `note` (`"unavailable: ..."`),
never raises.

- [ ] **Step 1: Write `tests/test_book_facts_loader.py`** on the `db` fixture with seeded rows (a portfolio snapshot
  with **account `"DU0000000"`**, one short put and 100 shares; an envelope snapshot; one mark and one decision):
  `test_the_block_shows_account_lines_then_the_names` (rendered order), `test_a_live_mark_beats_the_close`,
  `test_a_stale_mark_is_not_live` (a mark 6 minutes old → the position line says `(close)`),
  `test_a_stale_snapshot_withholds_the_block` (snapshot 6 minutes old during RTH → `render_block` shows `STALE`),
  `test_a_failing_source_is_named_not_raised` (monkeypatch `build_scoreboard` to raise → block renders, `note`
  contains `scoreboard`), `test_stopouts_are_ported_unchanged` (seed a loss-exit close two days ago; `book_facts.load_stopouts()` equals
  `src.claude.book_context.load_stopouts()` on the same rows; Task 15 replaces the comparison with the literal lines
  when it deletes the module).
  Append to `tests/test_mastermind_b1_fence.py`: `test_the_fact_layer_never_imports_the_reasoning_layer` (no file
  among `src/reporting/book_facts.py`, `run_record.py`, and later `event_facts.py`, `name_facts.py`,
  `track_record.py`, `src/analytics/market_state.py` contains `src.claude`) and
  `test_the_trading_path_never_imports_the_fact_layer` (no file under `src/engine`, `src/execution`, `src/strategies`
  contains `book_facts`, `event_facts`, `name_facts`, `track_record`, `market_state` or `fact_types`).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement the loader** to the interface above.
- [ ] **Step 4: Run** it with `tests/test_web_fence.py`. Expected: PASS (`test_reporting_never_writes_anything` still
  green: no `session.add` in the module).
- [ ] **Step 5: Commit** `feat(reporting): the BOOK fact block`.

---

## Section C: Market state, events, names (Tasks 8-11) · model: sonnet (effort high)

**Entry checks.**
1. Section B's exit gate passed and the operator answered the stop.
2. `python -c "import src.common.fact_types, src.reporting.book_facts"` exits 0 in the worktree.
3. `grep -n 'Literal\["FOMC", "CPI", "PPI", "NFP", "PCE"\]' src/common/macro_calendar.py` prints one line (F11);
   `grep -n "def order_due" src/news/dossier.py` prints `:641`.

**Reads:** CLAUDE.md (the analytics tiers, the news fence rules 1-7, the spreads fence's `spreads_view` rule); spec
§8.2-8.4; this plan's F11-F15, R-C1 to R-C8; `src/common/fact_types.py`; `src/storage/regime_state.py`;
`src/common/spreads_view.py`; `src/analytics/support_levels.py`; `src/analytics/technicals.py:165-195`;
`src/common/macro_calendar.py`; `src/news/collectors.py:254-296`; `src/news/service.py:606-700`;
`src/news/dossier.py:584-650`; `src/common/value_inputs.py:365-399`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_market_state.py tests/test_event_facts.py tests/test_name_facts.py
tests/test_news_missing_actuals.py tests/test_news_dossier_priority.py tests/test_macro_calendar.py
tests/test_mastermind_b1_fence.py` green.

### Task 8: Market state

**Files:** Create `src/analytics/market_state.py`, `tests/test_market_state.py`. Modify `src/common/spreads_view.py`
(add `latest_gex_map`), `tests/test_regime_fence.py` (add `src/analytics/market_state.py` to the deterministic list).

**Interfaces:**
- Produces `percentile_rank(history: Sequence[float], value: float, *, min_obs: int = 126, window: int = 252) -> float
  | None` (the share, 0-100, of the last *window* observations at or below *value*; `None` under *min_obs*).
- Produces `spreads_view.latest_gex_map() -> GexView | None` (a frozen dataclass of the newest `gex_maps` row: session
  date, as_of, spot, net_gex, regime, flip, call_wall, put_wall, expected_move; `mode=ro`, plain SQL, `None` when the
  file or table is missing).
- Produces `build_market_block(now: datetime) -> FactBlock` (prefix `MK`, name `MARKET STATE`, `max_age = DAILY`,
  `as_of` = the newest daily close used). Facts, in order, per R-C1: `regime.SPY`, `regime.QQQ` (effective regime, base,
  since; vol, term ratio, 52-week drawdown from `IndexRegime.inputs`), `vol.VIX`, `vol.VXN` (close and percentile),
  `rv_iv.SPY`, `rv_iv.QQQ` (20-session realised, stored IV, ratio, ratio percentile), `rs.<ETF>` for the R-C1 list
  sorted by RS (each: 20-session return minus SPY's in points, and its percentile), `breadth.ndx` (latest `tt`
  oscillator and its percentile), `gex.SPY` (spot, net GEX sign and regime, flip, call wall, put wall, expected move;
  the three levels with `level=True`, each as its own fact `gex.SPY.flip` / `.call_wall` / `.put_wall`). A missing
  input leaves its fact out and names it in `note`.
- Pure helpers in the module: `realised_vol(closes: Sequence[float], n: int = 20) -> float | None` (annualised close-
  to-close, √252), `relative_strength(etf: Sequence[float], spy: Sequence[float], n: int = 20) -> float | None`.

- [ ] **Step 1: Write `tests/test_market_state.py`:** `test_percentile_rank_counts_at_or_below`
  (`percentile_rank(list(range(200)), 150) == pytest.approx(75.5, abs=0.5)` with the 252 window over 200 values ->
  151/200), `test_percentile_rank_needs_126_observations`, `test_realised_vol_of_a_constant_series_is_zero`,
  `test_relative_strength_is_the_return_difference_in_points`, `test_the_block_orders_regime_vol_rv_rs_breadth_gex`
  (seeded `price_history`, `iv_history`, `breadth_counts`, a regime record, and `latest_gex_map` monkeypatched),
  `test_gex_levels_are_python_levels` (the three `gex.SPY.*` facts carry `level=True`),
  `test_a_missing_source_is_named_in_the_note` (no `gex_maps` → no `gex` fact, `note` names `gex map`),
  `test_dropped_inputs_never_appear` (no fact key contains `hyg`, `lqd` or `skew`).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** `latest_gex_map` (pattern of `spreads_view.day_plans`) and `market_state.py` to the
  interface (reads: `PriceHistoryRow`, `IVHistoryRow` unflagged, `BreadthCountRow` source `tt`, `load_regime_state`).
  Add the module to `tests/test_regime_fence.py`'s deterministic list.
- [ ] **Step 4: Run** it with `tests/test_regime_fence.py tests/test_spreads_fence.py tests/test_web_fence.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(analytics): the MARKET STATE fact block (keyless, stored data only)`.

### Task 9: The 45-day event horizon

**Files:** Create `src/reporting/event_facts.py`, `tests/test_event_facts.py`.

**Interfaces:**
- Pure: `third_friday(year: int, month: int) -> date`; `monthly_opex(start: date, end: date) -> list[date]`;
  `implied_move_pct(iv: float, days_to_event: int) -> float` (`iv × sqrt((days + 1)/365) × 100`);
  `realised_moves(closes: Mapping[date, float], report_dates: Sequence[date]) -> list[float]` (percent
  `|close after / close before − 1| × 100`, the before-close the last session strictly before the report date and the
  after-close the first session strictly after it; a date without both closes is skipped).
- Produces `build_events_block(now: datetime, names: Sequence[str]) -> FactBlock` (prefix `EV`, name `EVENTS (45
  DAYS)`, `max_age = DAILY`, `as_of` = now's ET date start). Facts sorted by date, then kind: `macro.<day>.<kind>`
  (from `macro_calendar.events_between(today, today + 45 days)`, with consensus/forecast/previous when `news.db`
  `econ_events` holds a row at the same ET time and playbook key or title), `opex.<day>`,
  `earnings.<name>` (`<name> earnings <date> (<n> days): implied <x>% [M] IV30 move, not a straddle; last <k> realised
  moves median <m>%, max <M>%`), `exdiv.<name>`, and `unresolved.<event_key>` for a High-impact event past its time
  with no actual (R-C6's condition), reading `"<title> <HH:MM> ET: no actual yet"`. Earnings past dates and closes are
  cached per (symbol, ET day) in a module dict.
- Reads `news.db` only through `src.news.store.readonly.read_only_session()` and `src.news.store.queries`
  (`econ_events_between`, `earnings_between`), imported **inside the function** (CLAUDE.md news rule 6 pattern; never
  `src.news.store.session`, which `tests/test_news_fence.py::test_api_process_never_loads_the_rw_engine` guards);
  `fundamentals_cache` through `src.analytics.fundamentals.get_fundamental_stats` (cache-first; it fetches only on a
  cold cache, as the scan does).

- [ ] **Step 1: Write `tests/test_event_facts.py`:** `test_third_friday` (2026-12 → 2026-12-18, 2027-01 →
  2027-01-15), `test_implied_move_pct` (`implied_move_pct(0.50, 3) == pytest.approx(5.234, abs=1e-3)`),
  `test_realised_moves_span_the_report` (closes 100 on the day before, 110 the day after → 10.0; a missing after-close
  is skipped), `test_the_block_lists_45_days_sorted` (a fixed `now`, a monkeypatched calendar with one FOMC on day 3
  and one CPI on day 50 → only the FOMC), `test_earnings_line_reads_the_blackouts_date` (a cached `FundamentalStats`
  with `next_earnings` → the line uses it and `[M]`), `test_an_unresolved_print_is_shown` (an `econ_events` row in a tmp
  news DB, High impact, 40 minutes past, no actual), `test_no_earnings_history_says_n_0` (empty past dates → the line
  reads `last 0 realised moves` and shows no median).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface.
- [ ] **Step 4: Run** it with `tests/test_news_fence.py tests/test_web_fence.py tests/test_mastermind_b1_fence.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(reporting): the 45-day EVENTS fact block`.

### Task 10: Per-name facts

**Files:** Create `src/reporting/name_facts.py`, `tests/test_name_facts.py`.

**Interfaces:** Pure `iv_rank(history: Sequence[float], today: float) -> float | None` (min-max rank over the last 252
stored IVs, `None` under 126), `atr14(bars: pd.DataFrame) -> float | None` (reuse `technicals.atr14_series`).
Produces `build_names_block(now: datetime, names: Sequence[str]) -> FactBlock` (prefix `NM`, name `NAMES`, `max_age =
DAILY`). Per name, in order: `name.<N>.iv_rank`, `name.<N>.atr`, `name.<N>.sma` (close vs SMA50 and SMA200, the
distance in % and ATRs), `name.<N>.support.<i>` (up to three ladder supports below the close, `level=True`, from
`support_levels` on `price_history` bars), `name.<N>.8k.<i>` (8-Ks filed in the last 30 days, through
`value_inputs.research_read()` and `filings_between`, form `8-K`: date and item numbers). The value view stays the
existing VALUE NOTE block, which already withholds a fair value outside [0.1, 10] (Plan A Task 29); NAMES does not
repeat it.

- [ ] **Step 1: Write `tests/test_name_facts.py`:** `test_iv_rank_min_max`, `test_iv_rank_needs_126`,
  `test_supports_are_levels_below_the_close`, `test_sma_line_reads_points_and_atrs`,
  `test_recent_8ks_only` (a 45-day-old 8-K is left out; a 10-day-old one shows its items),
  `test_no_research_db_leaves_8ks_out_and_says_so`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface.
- [ ] **Step 4: Run** it with `tests/test_value_fence.py tests/test_web_fence.py tests/test_mastermind_b1_fence.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(reporting): the NAMES fact block (levels, supports, recent 8-Ks)`.

### Task 11: News side: retail sales, missing actuals, dossier priority

**Files:** Modify `src/common/macro_calendar.py:29`, `config/macro_calendar.yaml`, `src/news/collectors.py` (new
method beside `refresh_econ_actuals`), `src/news/service.py` (call it in the econ-actuals loop), `src/news/dossier.py:641-647`.
Create `tests/test_news_missing_actuals.py`, `tests/test_news_dossier_priority.py`; append to
`tests/test_macro_calendar.py`.

**Interfaces:** `MacroEvent.kind` adds `"RETAIL"`. `Collectors.overdue_actuals(now: datetime) -> list[EconEventView]`
(High impact, `scheduled_at <= now − 30 min`, inside `actuals_lookback_days`, `actual is None`, and no state key
`actual_missing:<event_key>`); the service sends R-C6's text for each through its `Publisher.send` and then
`set_state("actual_missing:<event_key>", now.isoformat())`. `order_due` key per R-C7 (earnings from `news.db
earnings_events` within 10 days; ex-dividend from the dossier's own facts when present).

- [ ] **Step 1: Write the failing tests:** `test_retail_is_a_kind` and `test_the_calendar_still_loads_sorted`
  (macro calendar); `test_an_overdue_high_print_alerts_once` (two calls, one alert),
  `test_a_print_inside_30_minutes_does_not_alert`, `test_a_medium_print_does_not_alert`,
  `test_an_actual_clears_it`; `test_held_then_event_within_ten_days_then_researched`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** For the calendar rows: read `https://www.census.gov/retail/release_schedule.html` (the
  Advance Monthly Retail Trade release dates) twice, independently; add each 2026-11-21..2027-12-31 date as
  `{day: "...", kind: RETAIL, time_et: "08:30", source: "https://www.census.gov/retail/release_schedule.html"}`,
  keep the file sorted by day, and add a header line naming the source and the read date. **If the two reads
  disagree, or the page cannot be read, add no row** and record it in the Progress log (Operator to-do 5 carries it).
- [ ] **Step 4: Run** them with `tests/test_news_fence.py tests/test_spreads*.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(news): alert on a missing High-impact actual; events first in the dossier queue;
  retail-sales dates`.

---

## Section D: Track record and grounding (Tasks 12-14) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section C's exit gate passed and the operator answered the stop.
2. `python -c "from src.reporting.run_record import run1_line"` exits 0; `grep -n "^_NUM = re.compile"
   src/news/grounding.py` prints `:12` (F8).

**Reads:** CLAUDE.md; spec §8.5, §8.6, §11.8; this plan's R-D1 to R-D3; `src/reporting/pnl.py:51-200`;
`src/reporting/scoreboard.py`; `src/claude/eval/sizing_counterfactual.py:353-407` (`summarize`); `src/news/grounding.py`;
`src/claude/picture_context.py`; `src/claude/dossier_context.py`; `src/common/fact_types.py`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_track_record_block.py tests/test_track_record_loader.py
tests/test_fact_layer_core.py tests/test_news_grounding.py tests/test_strategist_picture.py
tests/test_dossier_*.py` green.

### Task 12: The track record

**Files:** Create `src/reporting/track_record.py`, `tests/test_track_record_block.py`, `tests/test_track_record_loader.py`.

**Interfaces:** Pure `Cell`, `wilson`, `tokens`, `cell_line`, `render_track` (code below). Produces
`build_track_block(now: datetime, names: Sequence[str], *, max_tokens: int = MAX_TOKENS) -> FactBlock` (prefix `TR`,
name `TRACK RECORD`, `max_age = DAILY`, `as_of` = the newest closed leg's close or the scoreboard's day; `dropped` = the
size limit's drops). The summary lines, always first: (1) `Run <n> since <date>: account <r>% vs benchmark <b>%
(excess <x> pts); beta20 <b20> beta60 <b60>; drawdown <d>% vs benchmark <bd>%; mandate <state>` from
`build_scoreboard(today)` (unmeasured parts read `n/a`); (2) `system trades closed this run: n=<n>, win <w>%, avg
<$a>, loss exits <l>, assigned <a>, rolled <r>` from the run's closed legs (R-D1); (3) `sizing limits this run:
<k> resolved actions withheld <$rules> (rules) / <$expiry> (expiry)` from resolved non-Claude `sizing_actions`; then
`run_record.run1_line()[0]` when present. *names* maps to cells by name and by class (each name's class added).

- [ ] **Step 1: Write `tests/test_track_record_block.py`:**

```python
"""Mastermind B1 Task 9: the §8.5 track-record block (pure)."""

from __future__ import annotations

import pytest

from src.reporting.track_record import Cell, cell_line, render_track, tokens, wilson

SUMMARY = ["Run 2 since 2026-11-18: +0.4% vs benchmark +0.9% (excess -0.5 pts)", "mandate: in"]


def _cell(name: str, n: int, wins: int | None = None) -> Cell:
    return Cell(name, "csp", "normal", n, n - 2 if wins is None else wins, 42.0, 1, 0, 2)


def test_wilson_matches_the_textbook_interval() -> None:
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.4902, abs=1e-3) and hi == pytest.approx(0.9433, abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)


def test_cells_under_ten_are_suppressed_and_counted() -> None:
    lines, dropped, suppressed = render_track(
        SUMMARY, [_cell("NVDA", 12), _cell("AMD", 9)], None, {"NVDA", "AMD"}
    )
    assert lines[:2] == SUMMARY
    assert any(x.startswith("NVDA csp in normal: n=12") for x in lines)
    assert not any(x.startswith("AMD") for x in lines)
    assert (dropped, suppressed) == (0, 1)
    assert lines[-1] == "(0 cell(s) dropped by the size limit; 1 under n=10 not shown)"


def test_only_the_calls_names_and_classes_appear() -> None:
    lines, _, _ = render_track(
        SUMMARY, [_cell("NVDA", 12), _cell("class:leveraged", 15)], None, {"class:leveraged"}
    )
    assert any(x.startswith("class:leveraged") for x in lines)
    assert not any(x.startswith("NVDA") for x in lines)


def test_run1_is_one_line_after_the_summary() -> None:
    run1 = "Run 1 (Jun 22 - Nov 18, 2026), pre-envelope rules, closed: -25.2% vs benchmark -6.5%"
    lines, _, _ = render_track(SUMMARY, [], run1, set())
    assert lines == [*SUMMARY, run1]


def test_the_size_limit_drops_the_lowest_n_cells_first() -> None:
    cells = [_cell(f"N{i:02d}", 10 + i) for i in range(60)]
    names = {c.name for c in cells}
    lines, dropped, _ = render_track(SUMMARY, cells, None, names)
    assert len(lines) <= 40 and tokens(lines) <= 1500
    assert dropped > 0
    shown = [x.split()[0] for x in lines if x.startswith("N")]
    assert "N59" in shown and "N00" not in shown  # highest n kept, lowest dropped
    assert lines[-1].startswith(f"({dropped} cell(s) dropped by the size limit")


def test_the_summary_is_never_dropped() -> None:
    long_summary = [f"summary line {i} " + "x" * 200 for i in range(35)]
    lines, dropped, _ = render_track(long_summary, [_cell("NVDA", 50)], None, {"NVDA"})
    assert lines[:35] == long_summary and dropped == 1


def test_a_cell_line_shows_both_valuations_when_known() -> None:
    c = Cell("NVDA", "csp", "caution", 11, 9, -12.5, 2, 1, 3, 310.0, -95.0)
    assert cell_line(c).endswith("sizing limits withheld $310 (rules) / -$95 (expiry)")
```

  and `tests/test_track_record_loader.py` on seeded rows (closed legs since a run 2 boundary, sizing actions, a
  monkeypatched scoreboard): `test_summary_lines_come_first`, `test_claude_cut_rows_are_not_counted`
  (`claude_cut` and `claude_cut_unapplied` rows leave the sizing line unchanged), `test_run1_legs_are_never_cells`
  (legs before the run 2 boundary count nowhere), `test_a_cell_needs_ten_closed_trades`,
  `test_the_block_respects_a_smaller_call_budget` (`max_tokens=700` → the rendered block is ≤ 700 tokens and states
  its drops).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Create `src/reporting/track_record.py`** with the prototyped core, then the loader:

```python
"""The track record Claude reads (Mastermind spec §8.5, ruling D18 / R13; Mastermind B1 Task 9).

A deterministic block rebuilt from scratch on every call, with a hard size limit:

1. the account summary, always (the Run 2 scoreboard lines, then the system's own trades);
2. per-cell lines only where earned: a cell is (name or class) x strategy x regime, shown only at
   n >= 10 closed trades, with a Wilson interval on the win rate, and only for the names the call
   is about;
3. Run 1 as one labelled line, never cells;
4. at most 40 lines and about 1.5K tokens (characters / 4): past it the lowest-n cells drop first,
   and the block says how many were dropped and how many were under n = 10.

Claude's own opinions, prose and lever record never appear here (decision 1; §11.8 shows its
scorecard only from n >= 100, which B1 never reaches). Read-only reporting tier: pure functions
here, the loader in ``track_record_facts``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

MIN_N = 10
MAX_LINES = 40
MAX_TOKENS = 1500


@dataclass(frozen=True, slots=True)
class Cell:
    name: str  # an underlying, or "class:<leveraged|index|tech_linked|other>"
    strategy: str  # "csp" | "cc"
    regime: str  # the regime at the opening ("normal", "caution", ... or "unknown")
    n: int  # closed trades
    wins: int  # closed with net P&L > 0
    avg_pnl: float  # dollars per trade
    loss_exits: int
    assignments: int
    rolls: int
    withheld_rules: float | None = None  # the deterministic sizing actions' value in the cell
    withheld_expiry: float | None = None


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson score interval for *wins* of *n* (both bounds in [0, 1])."""
    if n <= 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def tokens(lines: Sequence[str]) -> int:
    """The block's size estimate: characters / 4, rounded up."""
    return math.ceil(sum(len(x) + 1 for x in lines) / 4)


def _money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def cell_line(c: Cell) -> str:
    lo, hi = wilson(c.wins, c.n)
    line = (
        f"{c.name} {c.strategy} in {c.regime}: n={c.n}, win {c.wins / c.n:.0%} "
        f"(95% {lo:.0%}-{hi:.0%}), avg {_money(c.avg_pnl)}, loss exits {c.loss_exits}, "
        f"assigned {c.assignments}, rolled {c.rolls}"
    )
    if c.withheld_rules is not None and c.withheld_expiry is not None:
        line += (
            f"; sizing limits withheld {_money(c.withheld_rules)} (rules) / "
            f"{_money(c.withheld_expiry)} (expiry)"
        )
    return line


def render_track(
    summary: Sequence[str],
    cells: Sequence[Cell],
    run1_line: str | None,
    names: set[str],
    *,
    min_n: int = MIN_N,
    max_lines: int = MAX_LINES,
    max_tokens: int = MAX_TOKENS,
) -> tuple[list[str], int, int]:
    """``(lines, dropped, suppressed)``. *summary* lines always come first (they are never
    dropped), then *run1_line*, then the earned cells for *names* (a cell named
    ``class:<x>`` is wanted when *names* holds it), highest n first. *suppressed* counts the wanted
    cells under *min_n*; *dropped* the earned cells the size limit removed, lowest n first."""
    wanted = [c for c in cells if c.name in names]
    earned = sorted((c for c in wanted if c.n >= min_n), key=lambda c: (-c.n, c.name, c.regime))
    suppressed = len(wanted) - len(earned)
    head = list(summary) + ([run1_line] if run1_line else [])
    kept = list(earned)
    dropped = 0

    def build() -> list[str]:
        out = head + [cell_line(c) for c in kept]
        if dropped or suppressed:
            out.append(
                f"({dropped} cell(s) dropped by the size limit; {suppressed} under n={min_n} "
                "not shown)"
            )
        return out

    lines = build()
    while kept and (len(lines) > max_lines or tokens(lines) > max_tokens):
        kept.pop()  # the lowest-n cell
        dropped += 1
        lines = build()
    return lines, dropped, suppressed
```

- [ ] **Step 4: Run** them with `tests/test_web_fence.py tests/test_mastermind_b1_fence.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reporting): the §8.5 TRACK RECORD block`.

### Task 13: Grounding, shared

**Files:** Create `src/common/grounding.py`. Modify `src/news/grounding.py:12-57` (import the shared helpers). Append to
`tests/test_fact_layer_core.py`, `tests/test_mastermind_b1_fence.py`.

**Interfaces:** Produces `NUM`, `SENT`, `FACT_ID`, `extract_numbers`, `grounded`, `Grounded`, `ground_text`,
`level_is_python` (code below). `src/news/grounding.py` keeps every public name it has today (`extract_numbers` and
`grounded` re-exported) so `src/news/dossier.py:65` and `src/news/picture.py:54` are unchanged.

- [ ] **Step 1: Append the grounding tests** to `tests/test_fact_layer_core.py` (and add
  `from src.common.grounding import ground_text, level_is_python` to its imports):

```python
def test_ungrounded_sentences_are_dropped_and_counted() -> None:
    facts = fact_ids(_book())
    g = ground_text(
        "The book is worth $588,700. PLTR could fall to $120 next week. Hold 2 sessions.",
        ["BK1", "BK9", "BK1"],
        facts,
    )
    assert g.text == "The book is worth $588,700. Hold 2 sessions."
    assert g.dropped == 1
    assert g.valid_ids == ("BK1",) and g.invalid_ids == ("BK9",)


def test_extra_refs_ground_the_calls_own_numbers() -> None:
    g = ground_text("The credit is $1.85.", [], {}, extra_refs=[1.85])
    assert g.dropped == 0


def test_a_falsifier_level_must_be_a_python_level() -> None:
    facts = fact_ids(_book())
    assert level_is_python(148.2, facts)
    assert not level_is_python(150.0, facts)  # a strike is a number, not a level
```

  and to the fence file `test_shared_grounding_imports_only_the_standard_library_and_fact_types`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Create `src/common/grounding.py`:**

```python
"""Deterministic grounding, shared (Mastermind spec §8.6; Mastermind B1 Task 11).

Generalised from ``src/news/grounding.py`` (which now imports its number helpers from here):
every number Claude writes that must be grounded (a ``$``, a unit, a decimal, or above 10) has
to match a number some fact shown in the call carries, within a relative tolerance; a sentence
holding an ungrounded number is dropped and counted. Cited ids must be ids the call showed.
Falsifier levels must be Python levels (a fact with ``level=True``) or are labelled judgments.
Standard library only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from src.common.fact_types import Fact

NUM = re.compile(r"(?<![A-Za-z0-9])(\$)?([-+]?\d[\d,]*(?:\.(\d+))?)\s?(%|bps|bp|σ|x|×|[KMB]\b)?")
SENT = re.compile(r"(?<=[.!?;])\s+")
FACT_ID = re.compile(r"\b(?:BK|MK|EV|NM|TR)\d+\b")


def extract_numbers(text: str) -> list[tuple[float, int, bool]]:
    """``(value, decimals, must_ground)`` for every number in *text*: a ``$``, a unit, a decimal
    point or a magnitude above 10 must be grounded; a bare small integer ("2 sessions") need not."""
    out = []
    for m in NUM.finditer(text):
        dollar, raw, dec, unit = m.group(1), m.group(2), m.group(3), m.group(4)
        try:
            v = float(raw.replace(",", ""))
        except ValueError:
            continue
        decimals = len(dec) if dec else 0
        must = bool(dollar or unit or dec) or abs(v) > 10
        out.append((v, decimals, must))
    return out


def grounded(value: float, decimals: int, refs: Iterable[float], rel_tol: float) -> bool:
    step = 10**-decimals if decimals else 0.5
    for r in refs:
        tol = max(rel_tol * abs(r), step)
        if abs(value - r) <= tol or abs(abs(value) - abs(r)) <= tol:
            return True
    return False


@dataclass(frozen=True, slots=True)
class Grounded:
    text: str  # the text with every ungrounded sentence removed
    dropped: int  # sentences removed
    valid_ids: tuple[str, ...]  # cited ids the call showed, in citation order
    invalid_ids: tuple[str, ...]  # cited ids it did not


def ground_text(
    text: str,
    cited: Sequence[str],
    facts: Mapping[str, Fact],
    *,
    rel_tol: float = 0.02,
    extra_refs: Iterable[float] = (),
) -> Grounded:
    """Drop every sentence of *text* holding a must-ground number that no shown fact (or
    *extra_refs*: the call's own candidate numbers) carries; split the cited ids into valid and
    invalid. Ids written inside the prose are not evidence and are not checked here."""
    refs = [v for f in facts.values() for v in f.values] + list(extra_refs)
    kept: list[str] = []
    dropped = 0
    for sentence in SENT.split(text.strip()) if text.strip() else []:
        ok = all(grounded(v, d, refs, rel_tol) for v, d, must in extract_numbers(sentence) if must)
        if ok:
            kept.append(sentence)
        else:
            dropped += 1
    valid = tuple(dict.fromkeys(i for i in cited if i in facts))
    invalid = tuple(dict.fromkeys(i for i in cited if i not in facts))
    return Grounded(" ".join(kept), dropped, valid, invalid)


def level_is_python(level: float, facts: Mapping[str, Fact], *, rel_tol: float = 0.002) -> bool:
    """True when *level* equals a Python level (a fact with ``level=True``) within *rel_tol*;
    otherwise the caller labels the level a judgment (§8.6)."""
    refs = [v for f in facts.values() if f.level for v in f.values]
    return any(abs(level - r) <= rel_tol * abs(r) for r in refs)
```

  In `src/news/grounding.py` replace the `_NUM` / `_SENT` definitions and the `extract_numbers` / `grounded` bodies
  with `from src.common.grounding import NUM, SENT, extract_numbers, grounded` and
  `_NUM, _SENT = NUM, SENT  # shared with the fact layer (src/common/grounding.py)`.
- [ ] **Step 4: Run** the two files and every `tests/test_news_grounding.py tests/test_dossier_*.py
  tests/test_news_picture*.py`. Expected: PASS (60 news tests unchanged in the prototype).
- [ ] **Step 5: Commit** `refactor(grounding): one shared checker for news and the fact layer`.

### Task 14: Freshness on the existing blocks

**Files:** Modify `src/claude/picture_context.py:39-46` (`render_picture_block`), `src/claude/dossier_context.py:30-80`
(`_DEFAULT_STALENESS_HOURS`, `dossier_block`). Tests `tests/test_strategist_picture.py` and `tests/test_dossier_readers.py`
(append).

**Interfaces:** The picture block: a picture older than `PICTURE` renders `=== MARKET PICTURE (STALE since <time>;
not shown) ===`. The dossier block: per name, prose older than `DOSSIER_WEEKDAYS` weekdays is dropped and replaced by
`(prose STALE since <date>; not shown)`; the structured facts stay; the block's first line gains `(the prose below is
written by a language model and dated; it is not a Python fact)`.

- [ ] **Step 1: Write the tests:** `test_a_picture_older_than_six_hours_is_withheld`,
  `test_dossier_prose_older_than_three_weekdays_is_dropped` (a Friday note read on the next Thursday),
  `test_dossier_prose_on_a_weekend_counts_weekdays_only` (Friday prose read on Monday is fresh),
  `test_the_dossier_block_labels_llm_prose`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** using `fact_types.PICTURE` and `DOSSIER_WEEKDAYS` (`numpy.busday_count` or a weekday loop).
- [ ] **Step 4: Run** them and `tests/test_claude*.py tests/test_strategist*.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(claude): §8.6 freshness on the picture and dossier blocks`.

---

## Section E: Facts into the existing prompts (Tasks 15-17) · model: sonnet (effort high)

**Entry checks.**
1. Section D's exit gate passed and the operator answered the stop.
2. `python -c "from src.reporting.book_facts import build_book_block; from src.analytics.market_state import
   build_market_block; from src.reporting.event_facts import build_events_block; from src.reporting.name_facts import
   build_names_block; from src.reporting.track_record import build_track_block"` exits 0.
3. `grep -n '^PROMPT_VERSION' src/claude/prompts/strategist.py src/claude/prompts/roll.py` prints two lines;
   `grep -n "def handle_close_short" src/notify/approval_service.py` prints `:576`.

**Reads:** CLAUDE.md (core invariant, "How Claude is invoked", the fence, the analytics tiers); spec §8.6, §10.4,
§11.1; this plan's F5-F7, F10, R-D3, R-E1 to R-E5; `src/claude/runner.py`; `src/claude/parser.py`;
`src/claude/prompts/strategist.py:440-790`; `src/claude/prompts/roll.py`; `src/orchestrator/scan.py:350-395, 580-700,
2025-2080`; `src/monitor/intraday.py:537-650`; `src/notify/formatters.py:2302-2370`;
`src/notify/approval_service.py:576-640, 2660-2675`; `src/api/claude_calls.py`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_fact_context.py tests/test_review_outcomes.py
tests/test_roll_review_structured.py tests/test_x1_proposals.py tests/test_strategist*.py tests/test_roll*.py
tests/test_claude*.py tests/test_scan*.py tests/test_monitor*.py` green.

### Task 15: The fact context in both reviews

**Files:** Create `src/claude/fact_context.py`, `tests/test_fact_context.py`. Modify
`src/claude/prompts/strategist.py` (`PROMPT_VERSION`, `build_prompt` gains `fact_block`), `src/claude/prompts/roll.py`
(`PROMPT_VERSION`, `build_roll_prompt` gains `fact_block`), `src/claude/runner.py` (both dispatchers build and pass it
on the CLI path), `src/orchestrator/scan.py:364-393` (no `book_block`), `src/api/claude_calls.py:44`. Delete
`src/claude/book_context.py`; move what its tests in `tests/test_claude_calls_render.py` and
`tests/test_strategist_picture.py` covered to the fact-context tests (stop-outs are already covered by Task 7).

**Interfaces:**

```python
CONTEXT_MODULES = (
    "src/common/fact_types.py",
    "src/reporting/book_facts.py",
    "src/analytics/market_state.py",
    "src/reporting/event_facts.py",
    "src/reporting/name_facts.py",
    "src/reporting/track_record.py",
    "src/claude/fact_context.py",
)

FACT_RULES = (
    "FACTS are numbered BK# (book), MK# (market state), EV# (events), NM# (names) and TR# (track "
    "record), each built by Python with its time. Cite the ids you rely on in evidence. Every number "
    "you write must be one shown in this prompt: a sentence with any other number is removed before "
    "anyone reads it. Your training knowledge of prices, levels and stories is stale: never cite it. "
    "Prose marked as written by a language model is context, not a fact."
)


@dataclass(frozen=True, slots=True)
class FactContext:
    text: str  # the rendered blocks plus FACT_RULES; "" when disabled
    facts: dict[str, Fact]  # every id the text shows
    tokens: int
    context_version: str


def context_version() -> str: ...  # first 12 hex of sha256 over CONTEXT_MODULES' bytes, cached
def review_context(names: Sequence[str], now: datetime) -> FactContext: ...
def roll_context(underlying: str, now: datetime) -> FactContext: ...
```

  `review_context` builds BOOK (names), MARKET STATE, EVENTS (names), NAMES (names), TRACK RECORD (names) and trims
  each to R-E1's review budget (`fact_types.trim`); `roll_context` the same for one underlying with the roll budget.
  A block whose builder raises is replaced by `=== <NAME> (unavailable) ===` and logged; nothing raises. With
  `claude.facts.enabled` false both return `FactContext("", {}, 0, context_version())`.
  `build_prompt(..., fact_block: str | None = None)` inserts it after the PORTFOLIO SUMMARY (where `book_block` was)
  and the rubric line becomes `'Put the F#/N#/BK#/MK#/EV#/NM#/TR# ids you relied on in "evidence". Do not restate
  numbers that are not shown.'`; `build_roll_prompt(..., fact_block=None)` inserts it before `=== SYSTEM PROPOSAL ===`.
  Both `PROMPT_VERSION`s become the commit's date with `.1`. The runner calls `review_context` / `roll_context` only
  on the CLI path (R-E2) and passes `fact_block=ctx.text`.

- [ ] **Step 1: Write `tests/test_fact_context.py`:** `test_review_facts_fit_the_ceiling` (seed 30 positions, a full
  market, 20 events, 10 names, 60 cells: `review_context(...).tokens <= 3000` and every block's header is present),
  `test_roll_facts_fit_the_ceiling` (`<= 2000`), `test_a_failing_builder_is_named_not_raised`,
  `test_disabled_means_no_facts`, `test_context_version_changes_with_a_fact_module` (monkeypatch `CONTEXT_MODULES` to
  a tmp copy, edit one byte, the hash changes), `test_the_review_prompt_carries_the_facts_and_the_rules`
  (`build_prompt(..., fact_block=ctx.text)` contains `BK1` and `FACT_RULES`, and no `=== YOUR BOOK ===`),
  `test_ollama_gets_no_fact_block` (monkeypatch the backend to `ollama`; the Ollama runner receives no
  `fact_block`), `test_the_roll_prompt_places_facts_before_the_proposal`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** `fact_context.py`, the prompt parameters, the runner wiring, the scan change, the
  `claude_calls.py` listing (`Block("Facts", "BOOK · MARKET STATE · EVENTS · NAMES · TRACK RECORD",
  "src/claude/fact_context.py")` in place of "Your book"), and delete `src/claude/book_context.py`.
- [ ] **Step 4: Run** the Section E test list. Expected: PASS. Then `python -m pytest -q -s tests/test_fact_context.py -k ceiling` (the two ceiling
  tests print their token counts) and record both counts in the Progress log row.
- [ ] **Step 5: Commit** `feat(claude): the fact layer in the candidate and roll reviews (≤ 3,000 / 2,000 tokens)`.

### Task 16: Review outcomes and the structured roll review

**Files:** Create `src/storage/review_outcomes.py`, `src/storage/roll_reviews.py`, `tests/test_review_outcomes.py`,
`tests/test_roll_review_structured.py`. Modify `src/storage/models.py` (`ReviewOutcomeRow`, `RollReviewRow`; five
columns on `ClaudeReviewRow`), `src/storage/db.py:28` (`_ADDED_COLUMNS["claude_reviews"]`), `src/common/schemas.py:1157`
(`RollReview`), `src/claude/parser.py:195-250`, `src/claude/prompts/roll.py` (schema), `src/claude/runner.py`,
`src/orchestrator/scan.py:651-698, 2055-2075`, `src/monitor/intraday.py:598-643`.

**Interfaces:**
- `ReviewOutcomeRow` (`review_outcomes`): `id`, `created_at`, `kind` (`review` | `roll`), `ref` (the run id or the
  position symbol), `backend` (nullable), `model`, `effort`, `prompt_version`, `prompt_hash`, `context_version`,
  `error` (String 20, nullable: R-F6's causes), `n_requested`, `n_returned`, `fact_tokens`, `facts` (JSON `{id:
  text}`), `ungrounded` (int), `invalid_ids` (int).
- `RollReviewRow` (`roll_reviews`): `id`, `created_at`, `position_symbol`, `con_id`, `answer_id` (the
  `roll_answers.id` of the decision it reviewed), `outcome_id` (`review_outcomes.id`), `policy_action`,
  `recommendation`, `family`, `stated_stance` (nullable), `derived_stance`, `stance_mismatch` (bool), `evidence`
  (JSON list of valid ids), `rationale`, `risks`, `backend`.
- `ClaudeReviewRow` gains `effort`, `prompt_hash`, `context_version`, `backend` (String, nullable) and `outcome_id`
  (Integer, nullable: its `review_outcomes` row); added columns.
- `RollReview` gains `stance: Literal["agree", "disagree"] | None = None` (anything else reads `None`, a
  `field_validator(mode="before")`), `evidence: list[str] = []`, `backend: Literal["cli", "ollama"] | None = None`
  (the parser blanks it; the runner stamps it, as `ClaudeReview`).
- `roll_answers.record_decision(...)` returns the new row's id (`int | None`).
- Runner: `@dataclass(frozen=True) class ReviewCall: reviews: list[ClaudeReview]; error: str | None; backend: str |
  None; model: str; effort: str; prompt_version: str; prompt_hash: str; ctx: FactContext; ungrounded: int;
  invalid_ids: int` and `review_candidates_call(...) -> ReviewCall` (the current `review_candidates` body; the old name
  stays as `return review_candidates_call(...).reviews`); likewise `RollCall` and `review_roll_call(...)`. Grounding
  (R-D3) runs inside both, on either backend, with `refs` = every number of the prompt text: `ground_text` on each
  grounded field, invalid evidence ids removed, counts summed. The CLI's usage-limit message maps to error
  `usage_limit`.
- `family(action: str) -> Literal["roll", "close", "hold"]` and `derived_stance(policy_action, recommendation) ->
  Literal["agree", "disagree"]` in `src/storage/roll_reviews.py` (pure; `assign`, `let_called_away` and `hold` are
  `hold`).
- `review_outcomes.record(call: ReviewCall | RollCall, *, kind, ref) -> int | None`, `latest_window(kind) -> dict |
  None` (the newest row's `{model, effort, prompt_hash, context_version}`), `for_run(run_id) -> ReviewOutcomeRow |
  None`; `roll_reviews.record(...) -> int | None`. Writes swallow and log errors.

- [ ] **Step 1: Write the tests.** `tests/test_review_outcomes.py`: `test_a_cli_call_is_stamped`
  (every stamp column set; `facts` holds the shown ids), `test_a_timeout_is_recorded_with_its_cause`,
  `test_an_ollama_call_has_no_facts_and_says_ollama`, `test_latest_window`,
  `test_claude_review_rows_carry_the_new_stamps`, `test_an_unshown_id_is_removed_and_counted` (a review citing `BK9`
  when only `BK1..BK3` were shown keeps `["BK1"]` and records `invalid_ids == 1`),
  `test_an_ungrounded_sentence_never_reaches_the_card` (a `risks` sentence with `$999` not in the prompt is gone from
  the returned review and `ungrounded == 1`). `tests/test_roll_review_structured.py`:
  `test_family_and_derived_stance` (table: roll/roll agree; assign/hold agree; roll/close disagree; close/hold
  disagree), `test_a_contradicting_stated_stance_is_kept_and_flagged`, `test_a_bad_stance_reads_none`,
  `test_the_parser_blanks_a_model_written_backend`, `test_the_monitor_stores_the_review_with_its_decision` (a
  decision card with a CLI review writes one `roll_reviews` row whose `answer_id` is the decision's row).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** The roll prompt's schema adds `'  "stance": "<agree | disagree> with the system
  proposal",'` and `'  "evidence": ["<BK#/MK#/EV#/NM#/TR# id you relied on>", ...],'`; bump its `PROMPT_VERSION`
  again only if Task 15's commit is not the same day. The scan persists `record(call, kind="review", ref=run_id)` and
  stamps each `ClaudeReviewRow`; the monitor persists `record(call, kind="roll", ref=pos.symbol)` and then
  `roll_reviews.record(...)` after `record_decision`.
- [ ] **Step 4: Run** the Section E test list. Expected: PASS.
- [ ] **Step 5: Commit** `feat(claude): stamped review outcomes and a structured, grounded roll review`.

### Task 17: X1 tap-only proposals

**Files:** Create `src/storage/x1_proposals.py`, `tests/test_x1_proposals.py`. Modify `src/storage/models.py`
(`X1ProposalRow`), `src/common/config.py` (`ClaudeCfg.x1_max_per_day: int = 3`), `config/examples/settings.yaml`,
`src/monitor/intraday.py` (`_decision_markup` `:514-534`, `handle_roll_trigger`), `src/notify/formatters.py:2302-2370`,
`src/notify/approval_service.py:576-639`.

**Interfaces:**
- `X1ProposalRow` (`x1_proposals`): `id`, `created_at`, `day` (ET), `position_symbol`, `con_id`, `review_id`
  (`roll_reviews.id`), `policy_action`, `proposal` (`close` | `hold`), `shown` (bool), `suppressed` (String 16,
  nullable: `cap` | `no_tap` | `ungrounded` | `ollama`), `tapped_at` (nullable), `result` (String 20, nullable:
  `filled` | `partial` | `working` | `failed` | `skipped` | `not_open` | `no_quote`).
- `x1_proposals.decide(policy_action: str, recommendation: str, backend: str | None, valid_ids: int,
  *, auto_approved: bool, shown_today: int, cap: int) -> tuple[str | None, bool, str | None]` → `(proposal, shown,
  suppressed)`, pure, per R-E4: `None` proposal when the families agree, the recommendation is `roll`, or the backend
  is not `cli` (then `suppressed="ollama"` is recorded only if a disagreement existed); `ungrounded` when
  `valid_ids == 0`; `no_tap` for `hold` against an auto-approved roll or against `close`; `cap` when
  `shown_today >= cap`.
- `record(...) -> int | None`, `shown_today(day) -> int`, `mark_tapped(proposal_id: int, result: str) -> None`.
- Card: `format_roll_decision(..., x1: tuple[str, int] | None = None)` appends, when shown, `"*Claude proposes:
  close now* — tap below"` or `"*Claude would let it assign* — tap Reject to keep the short"`; the markup gains the
  button `🛑 Close now (Claude)` with `callback_data=f"close_short:{pos.con_id}:x1:{proposal_id}"` for a shown `close`
  (beside the existing buttons; not when `roll_execution_enabled` is false, then the card says the button is off).
- `handle_close_short` parses an optional `:x1:<id>` suffix; after the close it calls `mark_tapped(id, result)` and
  passes `note=f"x1:{id}"`; a short no longer open records `not_open`, no quote `no_quote`.

- [ ] **Step 1: Write `tests/test_x1_proposals.py`:** a `decide` table test (each R-E4 row), `test_the_cap_holds`
  (three shown, the fourth `cap`), `test_the_card_shows_a_close_proposal_and_its_button`,
  `test_a_hold_against_a_pending_roll_points_at_reject`, `test_an_auto_approved_roll_records_but_shows_nothing`,
  `test_ollama_never_proposes`, `test_a_tap_closes_through_close_short_position` (mock the broker as the existing
  close-button tests do; `close_short_position` gets `CloseReason.DEFENSIVE` and `note="x1:<id>"`; the row is
  `filled`), `test_a_tap_on_a_closed_short_records_not_open`, `test_an_old_callback_without_suffix_still_works`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface; the config line in `config/examples/settings.yaml` under `claude:`:
  `x1_max_per_day: 3   # Claude's close/assign proposals shown on roll cards per ET day (tap-only; the rest are recorded)`.
- [ ] **Step 4: Run** the Section E test list and `tests/test_regime_fence.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(roll): X1, Claude's tap-only close/assign proposals on the decision card`.

---

## Section F: The measurement substrate (Tasks 18-21) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section E's exit gate passed and the operator answered the stop.
2. `python -c "from src.storage.review_outcomes import latest_window; from src.storage.roll_reviews import family"`
   exits 0; `grep -n "def _rules_mark" src/claude/eval/sizing_counterfactual.py` prints `:213`.

**Reads:** CLAUDE.md (the fence: `src/claude/eval/`); spec §11.1-11.7; this plan's F9, R-F1 to R-F6, R-G2;
`src/claude/eval/sizing_counterfactual.py`; `src/claude/eval/ledger.py`; `src/reporting/legs.py`;
`src/storage/roll_answers.py`; `src/storage/roll_reviews.py`; `src/storage/review_outcomes.py`;
`src/storage/stabilisation.py` (`mandate_days`); `docs/runs/run-1/evidence/data/sizing_actions.csv`,
`verdict_ledger.csv`, `fills.csv` (fixture rows).

**Exit gate.** G1-G4; `python -m pytest -q tests/test_episode_valuation.py tests/test_episode_stats.py
tests/test_episodes.py tests/test_episode_report.py tests/test_sizing_counterfactual.py tests/test_eval_skills.py`
green.

### Task 18: The shared valuation

**Files:** Create `src/claude/eval/valuation.py`, `tests/test_episode_valuation.py`. Modify
`src/claude/eval/sizing_counterfactual.py:213-242` (`_rules_mark` calls `rules_value`).

**Interfaces:** Produces `OPTION_MULTIPLIER`, `intrinsic`, `expiry_close`, `expiry_value`, `rules_value`,
`risk_unit_days` (code below).

- [ ] **Step 1: Write `tests/test_episode_valuation.py`:**

```python
"""Mastermind B1 Task 18: the shared per-contract valuation of a short option (pure)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.claude.eval.valuation import expiry_close, expiry_value, risk_unit_days, rules_value

D0 = date(2026, 11, 2)
EXP = date(2026, 12, 4)


def _closes(start: float, step: float, days: int = 40) -> dict[date, float]:
    return {D0 + timedelta(days=i): start + step * i for i in range(days)}


def test_expiry_value_is_premium_less_intrinsic() -> None:
    closes = {EXP: 90.0}
    assert expiry_value(2.0, 95.0, "P", EXP, closes) == pytest.approx(-300.0)
    assert expiry_value(2.0, 95.0, "P", EXP, {EXP: 100.0}) == pytest.approx(200.0)


def test_a_missing_expiry_bar_is_never_papered_over() -> None:
    assert expiry_close({EXP - timedelta(days=1): 99.0}, EXP) is None
    holiday = {EXP - timedelta(days=1): 99.0, EXP + timedelta(days=3): 98.0}
    assert expiry_close(holiday, EXP) == 99.0


def test_the_rules_path_takes_profit_at_the_line() -> None:
    out = rules_value(
        2.0, 95.0, "P", D0, EXP, 30.0, _closes(100.0, 0.5), profit_pct=50.0, loss_multiple=0.0
    )
    assert out is not None
    value, exit_day = out
    assert value == pytest.approx(100.0, abs=15.0)  # about half the $200 premium
    assert exit_day < EXP


def test_the_rules_path_stops_a_leveraged_loss_at_its_line() -> None:
    out = rules_value(
        2.0, 95.0, "P", D0, EXP, 30.0, _closes(100.0, -1.0), profit_pct=50.0, loss_multiple=2.0
    )
    assert out is not None and out[0] <= -200.0 and out[1] < EXP


def test_no_iv_or_no_settled_expiry_means_no_rules_value() -> None:
    assert (
        rules_value(
            2.0, 95.0, "P", D0, EXP, None, _closes(100.0, 0.0), profit_pct=50.0, loss_multiple=0.0
        )
        is None
    )
    assert (
        rules_value(2.0, 95.0, "P", D0, EXP, 30.0, {D0: 100.0}, profit_pct=50.0, loss_multiple=0.0)
        is None
    )


def test_risk_unit_days_scale_with_days_held() -> None:
    one = risk_unit_days(95.0, 30.0, D0, EXP, D0 + timedelta(days=1))
    ten = risk_unit_days(95.0, 30.0, D0, EXP, D0 + timedelta(days=10))
    assert one > 0 and ten == pytest.approx(10 * one)
    assert risk_unit_days(95.0, None, D0, EXP, EXP) == 0.0
```

- [ ] **Step 2: Run** it. Expected: FAIL (import error).
- [ ] **Step 3: Create `src/claude/eval/valuation.py`:**

```python
"""The fixed valuation rule for one short option, per contract (Mastermind spec §11.3; Mastermind
B1 Task 18). Moved out of ``sizing_counterfactual._rules_mark`` so the sizing record and the
decision-episode record value a short the same way. Pure: closes in, dollars out.

* ``expiry_value``: premium less intrinsic value at the expiry close (the sensitivity).
* ``rules_value``: walk the daily closes from the action day, price the option each day with
  Black-Scholes at the entry IV, and exit at the system's profit-take line or, for a leveraged
  ETF, its loss line; with no exit, the expiry value (the primary).
* ``risk_unit_days``: ``engine.capital.risk_units`` of one contract times the days it is held
  under the rules path (at least 1).
"""

from __future__ import annotations

from datetime import date

from src.analytics.black_scholes import bs_price
from src.engine.capital import risk_units

OPTION_MULTIPLIER = 100


def intrinsic(strike: float, right: str, spot: float) -> float:
    return max(strike - spot, 0.0) if right == "P" else max(spot - strike, 0.0)


def expiry_close(closes: dict[date, float], expiry: date) -> float | None:
    """The close an option expiring *expiry* settles against: the bar on the expiry, else the last
    bar before it only when a later bar proves the market was shut (a holiday); else None."""
    if expiry in closes:
        return closes[expiry]
    earlier = [d for d in closes if d < expiry]
    later = [d for d in closes if d > expiry]
    if earlier and later:
        return closes[max(earlier)]
    return None


def expiry_value(
    premium: float, strike: float, right: str, expiry: date, closes: dict[date, float]
) -> float | None:
    close = expiry_close(closes, expiry)
    if close is None:
        return None
    return (premium - intrinsic(strike, right, close)) * OPTION_MULTIPLIER


def rules_value(
    premium: float,
    strike: float,
    right: str,
    action_day: date,
    expiry: date,
    entry_iv_pct: float | None,
    closes: dict[date, float],
    *,
    profit_pct: float,
    loss_multiple: float,
) -> tuple[float, date] | None:
    """``(value per contract, exit day)``, or None without an entry IV or a settled expiry."""
    exp_value = expiry_value(premium, strike, right, expiry, closes)
    if exp_value is None or not entry_iv_pct or entry_iv_pct <= 0:
        return None
    iv = entry_iv_pct / 100.0
    for day in sorted(d for d in closes if action_day <= d <= expiry):
        spot = closes[day]
        dte = (expiry - day).days
        price = (
            bs_price(spot, strike, dte, iv, right) if dte > 0 else intrinsic(strike, right, spot)
        )
        if price is None:
            continue
        if price <= (1 - profit_pct / 100.0) * premium:
            return (premium - price) * OPTION_MULTIPLIER, day
        if loss_multiple > 0 and price >= loss_multiple * premium:
            return (premium - price) * OPTION_MULTIPLIER, day
    return exp_value, expiry


def risk_unit_days(
    strike: float, entry_iv_pct: float | None, action_day: date, expiry: date, exit_day: date
) -> float:
    """One contract's risk units (collateral x IV x sqrt(DTE/365)) times the days held; 0 when IV
    is unknown (the episode then carries no risk-unit-days and the report says so)."""
    ru = risk_units(strike * OPTION_MULTIPLIER, entry_iv_pct, (expiry - action_day).days)
    return 0.0 if ru is None else ru * max((exit_day - action_day).days, 1)
```

  and replace `_rules_mark`'s body with:

```python
def _rules_mark(
    row: SizingActionRow, closes: dict[date, float], expiry_pnl: float, withheld: int
) -> float | None:
    """The exit-rule value of *withheld* contracts, or None without an entry IV to price with."""
    from src.execution.profit_take import resolve_profit_take_pct  # lazy: the trading path's rule

    cfg = get_config()
    right = OptionRight.PUT if _is_put(row) else OptionRight.CALL
    profit_pct = resolve_profit_take_pct(cfg.scheduler, right, (row.expiry - row.action_day).days)
    loss_multiple = (
        float(getattr(cfg.automation, "max_loss_multiple", 0.0) or 0.0)
        if is_leveraged_etf(row.underlying)
        else 0.0
    )
    out = rules_value(
        row.premium,
        row.strike,
        right.value,
        row.action_day,
        row.expiry,
        row.entry_iv,
        closes,
        profit_pct=profit_pct,
        loss_multiple=loss_multiple,
    )
    return None if out is None else out[0] * withheld
```

  (import `from src.claude.eval.valuation import rules_value`).
- [ ] **Step 4: Run** it with `tests/test_sizing_counterfactual.py` (47 tests unchanged in the prototype) and
  `tests/test_eval_skills.py`. Expected: PASS.
- [ ] **Step 5: Commit** `refactor(eval): one fixed valuation for sizing actions and decision episodes`.

### Task 19: The episode statistics

**Files:** Create `src/claude/eval/episode_stats.py`, `tests/test_episode_stats.py`.

**Interfaces:** `Episode`, `Valuation`, `Policy`, `CONTROLS`, `SEED`, `RESAMPLES`, `value`, `tail_loss`, `metric`,
`clusters`, `edges`, `lower_bound`, `posterior_negative` (code below). Definitions (pre-registered, R-F4/R-F5):
`S` = the summed value of the policy's picks over the scored episodes (a Claude pick present); `L95` = the negated 5th
percentile (nearest rank) of the policy's per-ET-day sums, floored at 0; `RU` = the summed baseline risk-unit-days.

- [ ] **Step 1: Write `tests/test_episode_stats.py`:**

```python
"""Mastermind B1 Task 19: the pre-registered episode statistics (pure)."""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from src.claude.eval.episode_stats import (
    Episode,
    edges,
    lower_bound,
    metric,
    posterior_negative,
    tail_loss,
)

D0 = date(2026, 11, 23)


def _entry(i: int, per_contract: float, claude: int | None, size: int = 4) -> Episode:
    items = {str(k): (k * per_contract, k * per_contract) for k in range(size + 1)}
    return Episode(
        f"e{i}",
        "entry",
        str(D0 + timedelta(days=i)),
        D0 + timedelta(days=i),
        items,
        1_000.0,
        str(size),
        None if claude is None else str(claude),
        str(size // 2),
        "0",
        size,
    )


def test_the_metric_is_value_less_tail_over_the_baselines_risk() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -300.0, 4)]
    # S = 400 - 1200 = -800; daily sums 400, -1200; L95 = 1200; RU = 2000
    assert metric(eps, "baseline") == pytest.approx((-800 - 1200) / 2000 * 10_000)
    assert tail_loss(eps, "skip", "rules") == 0.0


def test_missing_picks_are_left_out_of_the_score() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -300.0, None)]
    assert metric(eps, "baseline") == pytest.approx((400 - 0) / 1000 * 10_000)


def test_the_placebo_trades_as_much_as_claude_without_choosing() -> None:
    eps = [_entry(0, 100.0, 4), _entry(1, -100.0, 0)]  # Claude keeps 50% on average
    m = metric(eps, "placebo")
    # placebo: 0.5 x 400 + 0.5 x (-400) = 0; tail: day 2 sum is -200 -> L95 200
    assert m == pytest.approx((0 - 200) / 2000 * 10_000)


def _world(skill: bool, n: int = 120, seed: int = 7) -> list[Episode]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        v = rng.gauss(20.0, 150.0)
        pick = (0 if v < 0 else 4) if skill else rng.choice([0, 4])
        out.append(_entry(i, v, pick))
    return out


def test_a_skilled_cutter_clears_every_control_at_the_lower_bound() -> None:
    eps = _world(skill=True)
    for control in ("baseline", "placebo", "dumb", "skip"):
        lb = lower_bound(edges(eps, control, resamples=400))
        assert lb is not None and lb > 0, control


def test_a_random_cutter_does_not_clear_the_placebo() -> None:
    eps = _world(skill=False)
    lb = lower_bound(edges(eps, "placebo", resamples=400))
    assert lb is not None and lb < 0


def test_the_posterior_reads_a_harmful_lever_as_negative() -> None:
    eps = [_entry(i, 100.0, 0) for i in range(30)]  # Claude zeroes every winner
    p = posterior_negative(eps, resamples=400)
    assert p is not None and p > 0.95
    assert posterior_negative(eps[:1]) is None
```

- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Create `src/claude/eval/episode_stats.py`:**

```python
"""The pre-registered statistics of the decision-episode record (Mastermind spec §11.2-11.7;
Mastermind B1 Task 19; pre-registration ``docs/superpowers/specs/2026-11-20-mastermind-b1-
preregistration.md``). Pure: plain episodes in, numbers out.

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
  departure from the policy, spread evenly over the non-policy items.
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
    kind: Literal["entry", "roll"]
    cluster: str  # entries: the ET day; rolls: the short's symbol
    day: date
    items: Mapping[str, tuple[float, float]]  # item -> (rules $, expiry $)
    ru: float  # the baseline item's risk-unit-days
    baseline: str
    claude: str | None  # None: no valid CLI pick (a missing episode, counted apart)
    dumb: str
    skip: str
    size: int = 0  # entries: the deterministic contracts B; items are "0".."B"


def _placebo_rate(eps: Sequence[Episode]) -> tuple[float, float]:
    """(entries' mean kept fraction, rolls' departure rate) over the episodes Claude picked."""
    kept = [int(e.claude) / e.size for e in eps if e.kind == "entry" and e.claude and e.size]
    left = [e.claude != e.baseline for e in eps if e.kind == "roll" and e.claude]
    return (sum(kept) / len(kept) if kept else 1.0), (sum(left) / len(left) if left else 0.0)


def value(e: Episode, policy: Policy, v: Valuation, rates: tuple[float, float]) -> float:
    i = _V[v]
    if policy == "placebo":
        if e.kind == "entry":
            return rates[0] * e.items[str(e.size)][i]
        others = [val[i] for k, val in e.items.items() if k != e.baseline]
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
```

- [ ] **Step 4: Run** it. Expected: PASS (6 tests; ~1 s).
- [ ] **Step 5: Commit** `feat(eval): the pre-registered episode statistics (metric, placebo, bootstrap, posterior)`.

### Task 20: The episode recorder

**Files:** Create `src/claude/eval/episodes.py`, `tests/test_episodes.py`. Modify `src/storage/models.py`
(`DecisionEpisodeRow`), `src/orchestrator/eod_report.py` (`run()`, after `resolve_actions`).

**Interfaces:**
- `DecisionEpisodeRow` (`decision_episodes`): `id`, `episode_key` (String 120, unique: `<kind>:<ref>:<ET day>`),
  `kind` (`entry` | `roll` | `blocked` | `repair`), `run` (int), `day` (date), `cluster` (String 40), `underlying`,
  `ref` (String 64), `baseline`, `claude_pick` (nullable), `dumb_pick`, `skip_pick` (String 16), `size` (int),
  `missing_cause` (String 16, nullable), `inputs` (JSON: what the valuation needs), `window` (JSON: model, effort,
  prompt_hash, context_version, prereg_version), `menu` (JSON `{item: [rules, expiry]}`, null until resolved), `ru`
  (float, nullable), `resolved_at` (nullable), `created_at`. Written only by `src/claude/eval/episodes.py`.
- `record_episodes(day: date) -> int` (idempotent on `episode_key`; never before run 2's boundary instant; returns rows
  written), `resolve_episodes(now: datetime) -> int` (values every unresolved row whose items can be valued: an entry
  when its expiry has settled or its lot closed; a roll when its expiry has settled; `blocked` and `repair` copy the
  resolved `sizing_actions` / `repair_proposals` shadow values), `load_episodes(kind: str, since: date, until: date)
  -> list[episode_stats.Episode]` (resolved rows only).
- Sources per R-F1; item values per R-F2; controls per R-F3 (`same_bet_halve` computed at record time from the
  newest `portfolio_snapshots` row before the candidate's `created_at` and that day's put `fills`); missing causes per
  R-F6 from `review_outcomes.for_run(run_id)` (entries) and `roll_reviews` / `review_outcomes` (rolls).
- EOD: `record_episodes(today)` then `resolve_episodes(now)`, each in its own `try/except` that logs and continues
  (the pattern of `resolve_actions`).

- [ ] **Step 1: Write `tests/test_episodes.py`** on seeded rows (fixture values copied by hand from
  `docs/runs/run-1/evidence/data/sizing_actions.csv` and `verdict_ledger.csv`, with dates moved after a run 2
  boundary; no account id): `test_an_entry_episode_records_the_menu_and_claudes_pick` (B = 3, a CLI review with
  `max_contracts=1` → items `"0".."3"`, `claude_pick == "1"`, `dumb_pick` per `same_bet_halve`),
  `test_an_ollama_review_is_missing_with_its_cause`, `test_a_failed_call_is_missing_with_its_cause` (`timeout`),
  `test_a_roll_episode_reads_the_decision_and_the_review` (policy `roll`, review `close` → `claude_pick == "close"`),
  `test_blocked_and_repair_episodes_are_not_asked`, `test_recording_twice_writes_each_episode_once`,
  `test_nothing_before_the_run_2_boundary`, `test_an_entry_resolves_at_expiry_under_both_valuations` (closes seeded;
  `menu["3"] == [3 × rules, 3 × expiry]`), `test_a_traded_lot_resolves_at_its_realised_value`,
  `test_a_roll_resolves_close_hold_and_roll_items` (R-F2 formulas on a seeded path), `test_an_unsettled_expiry_waits`
  (no expiry bar → unresolved, never zero), `test_load_episodes_returns_stats_episodes`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface; add the two EOD calls.
- [ ] **Step 4: Run** it with `tests/test_eod*.py tests/test_eval_skills.py tests/test_regime_fence.py`. Expected:
  PASS (`test_skills_never_reach_the_engine` green: nothing under `src/engine`, `src/execution`, `src/strategies`
  names `src.claude.eval`).
- [ ] **Step 5: Commit** `feat(eval): record and value every decision episode from the Run 2 boundary`.

### Task 21: The episode report

**Files:** Create `src/claude/eval/episode_report.py`, `scripts/episode_report.py`, `tests/test_episode_report.py`.

**Interfaces:** `build_report(lever: Literal["cut", "exits"], since: date, until: date) -> dict` and
`write_report(report: dict, out_dir: Path = Path("data/episode_reports")) -> tuple[Path, Path]` (JSON and text; the
only files it writes; a lever maps to its episode kind: `cut` → `entry`, `exits` → `roll`). The JSON keys:
`lever`, `prereg_version` (`PREREG_VERSION = "b1-v1"`, defined in this module), `window` (the episodes' single window, or `"mixed"` when
they span more than one: then `bars_met` is false), `since`, `until`, `episodes`, `scored`, `clusters`,
`missing_by_cause`, `metric` (`{policy: {rules, expiry}}`), `edges` (`{control: {point, lower}}` under rules, plus
`expiry_sign` per control), `legs` (`{down: longest run, up_or_calm: longest run}` in sessions), `posterior_negative`,
`mandate` (counts of `mandate_days` states in the period), `bars` (`{name: bool}` for: ≥ 100 episodes; lower bound
> 0 against each control; expiry sign agrees; a ≥ 10-session down leg; a ≥ 10-session up or calm leg; one window),
`bars_met` (all true). CLI: `python -m scripts.episode_report --lever cut [--since YYYY-MM-DD] [--until ...]`
prints the text and the two paths; read-only apart from the two files.

- [ ] **Step 1: Write `tests/test_episode_report.py`:** `test_a_short_record_meets_no_bar` (10 episodes → `bars_met`
  false and the `>= 100 episodes` bar false), `test_a_skilled_synthetic_record_meets_its_bars` (monkeypatch
  `load_episodes` with 140 skilled episodes over 70 days and legs from a monkeypatched benchmark series),
  `test_mixed_windows_never_meet_the_bars`, `test_missing_causes_are_counted`, `test_the_files_land_in_the_out_dir`,
  `test_the_mandate_state_is_carried`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** (legs from `benchmark_view.adjusted_closes(["SPY","QQQ"], ...)` and Plan A's R-C4 rule).
- [ ] **Step 4: Run** it and `python -m py_compile scripts/episode_report.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(eval): the human-read episode report (the evidence a rung's sign-off references)`.

---

## Section G: Pre-registration and rungs (Tasks 22-24) · model: sonnet (effort xhigh)

**Entry checks.**
1. Section F's exit gate passed and the operator answered the stop.
2. `python -m scripts.episode_report --lever cut` runs on the worktree DB and prints `bars_met: false` (an empty
   record meets nothing).
3. `grep -n "def cut_applies" src/engine/regime_limits.py` prints `:937`; `grep -n "enforce_live_autonomy_evidence()"
   src/notify/approval_service.py` prints `:2580`.

**Reads:** CLAUDE.md (core invariant and its exceptions, hard line 12's gate, the regime family list); spec §5.2, §11.1,
§11.5-11.7, §16.0 (D6, D11, D16, D22); this plan's F10, R-G1 to R-G6; `src/storage/system_settings.py:190-330`;
`src/storage/stabilisation.py:198-245`; `src/engine/regime_limits.py:918-960`; `src/notify/sender.py:464-530, 590-625`;
`src/notify/approval_service.py:2570-2590` and its intraday loop (`:1978-2100`); `src/orchestrator/eod_report.py:830-1050`.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_demotion_sim.py tests/test_claude_rungs.py
tests/test_claude_rungs_wiring.py tests/test_claude_cut.py tests/test_regime_limits*.py` green; the pre-registration file
exists in the branch and the operator has read it (the stop after this section).

### Task 22: The demotion simulation and the pre-registration

**Files:** Create `src/claude/eval/demotion_sim.py`, `tests/test_demotion_sim.py`,
`docs/runs/run-2/preregistration-mastermind-b1.md`.

**Interfaces:** `demotion_rates(*, mean, rate, threshold, min_clusters, sd=1000.0, weeks=26, trials=20_000, seed=1)
-> dict[int, float]` (code below).

- [ ] **Step 1: Write `tests/test_demotion_sim.py`:**

```python
"""Mastermind B1 Task 22: the pre-registered demotion rule's false-demotion rate (R-G2)."""

from __future__ import annotations

import pytest

from src.claude.eval.demotion_sim import demotion_rates


@pytest.mark.parametrize("rate", [1.3, 4.0])
def test_the_pre_registered_rule_meets_the_ten_percent_target(rate: float) -> None:
    good = demotion_rates(mean=100.0, rate=rate, threshold=0.95, min_clusters=20, trials=4000)
    assert good[26] <= 0.10


def test_the_specs_first_rule_misses_the_target() -> None:
    good = demotion_rates(mean=100.0, rate=1.3, threshold=0.90, min_clusters=10, trials=4000)
    assert good[26] > 0.10


def test_a_harmful_lever_is_demoted_more_often_than_a_good_one() -> None:
    bad = demotion_rates(mean=-100.0, rate=4.0, threshold=0.95, min_clusters=20, trials=4000)
    good = demotion_rates(mean=100.0, rate=4.0, threshold=0.95, min_clusters=20, trials=4000)
    assert bad[26] > 3 * good[26]
```

- [ ] **Step 2: Run** it. Expected: FAIL (import error).
- [ ] **Step 3: Create `src/claude/eval/demotion_sim.py`:**

```python
"""The false-demotion simulation behind the pre-registered demotion rule (Mastermind spec §11.7;
Mastermind B1 Task 22, ruling R-G2). Human-read evidence for the pre-registration; nothing reads it.

Each trial runs *weeks* weeks; applications arrive Poisson(*rate*) a week, each an independent
cluster with effect ~ Normal(*mean*, *sd*) dollars; at the end of each week, once at least
*min_clusters* exist, the rule demotes when P(mean < 0) under a normal approximation of the
posterior (flat prior: ``Phi(-mean / se)``) exceeds *threshold*. The result is the share of
trials demoted by weeks 6, 13 and 26.
"""

from __future__ import annotations

import math
import random
from statistics import NormalDist

_N = NormalDist()


def _poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p < limit:
            return k
        k += 1


def demotion_rates(
    *,
    mean: float,
    rate: float,
    threshold: float,
    min_clusters: int,
    sd: float = 1000.0,
    weeks: int = 26,
    trials: int = 20_000,
    seed: int = 1,
) -> dict[int, float]:
    """``{6: p, 13: p, 26: p}``: the share of trials demoted by each week."""
    rng = random.Random(seed)
    by = {6: 0, 13: 0, 26: 0}
    for _ in range(trials):
        n, total, squares, when = 0, 0.0, 0.0, None
        for week in range(1, weeks + 1):
            for _ in range(_poisson(rng, rate)):
                x = rng.gauss(mean, sd)
                n, total, squares = n + 1, total + x, squares + x * x
            if when is None and n >= min_clusters:
                m = total / n
                var = (squares - n * m * m) / (n - 1) if n > 1 else sd * sd
                se = math.sqrt(max(var, 1e-9) / n)
                if _N.cdf(-m / se) > threshold:
                    when = week
        for k in by:
            if when is not None and when <= k:
                by[k] += 1
    return {k: v / trials for k, v in by.items()}
```

- [ ] **Step 4: Run** it (about 1 s). Expected: PASS. Then print the full table with 20,000 trials and paste it into
  the pre-registration: `python -c "from src.claude.eval.demotion_sim import demotion_rates as d; ..."` over
  (mean, rate) in {100, 0, −100} × {1.3, 4.0} for (0.90, 10) and (0.95, 20). Expected at 20,000 trials, seed 1:
  good lever (0.90, 10) 26 weeks 0.141 / 0.144; (0.95, 20) 0.044 / 0.049; harmful (0.95, 20) 0.245 / 0.465.
- [ ] **Step 5: Write `docs/runs/run-2/preregistration-mastermind-b1.md`** (version `b1-v1`), with these sections and
  values, each stated once:
  1. **Status.** Committed before the first B1 episode can be recorded (the window opens at the B1 merge restart). No
     metric, control, bar or rule here changes after data is seen; a change is a new version file committed before the
     new window's first episode.
  2. **What is measured.** Lever `cut` on `entry` episodes (Claude's suggested size on a gate-passed CSP) and lever
     `exits` on `roll` episodes (Claude's preferred action on a roll-policy decision). `select` and `repair` keep R0
     records with no Claude pick in B1 (`not_asked`); no evidence for them is possible until B2 asks.
  3. **The account mandate.** Every report carries the window's `mandate_days` states; no promotion while the mandate
     reads `breach` in the last 20 sessions (it is also P7 condition 3).
  4. **The lever metric (D11).** R-F4, with its formula and units, the 1:1 tail exchange rate, and why the denominator
     is the baseline's risk-unit-days.
  5. **The valuation rule.** R-F2: rules primary, expiry sensitivity, exact realised value where a lot traded; both
     signs must agree for promotion.
  6. **Baselines and controls.** R-F3: baseline, matched placebo, dumb rule, always-skip.
  7. **Clustering and inference.** R-F5: clusters, 2,000 resamples, seed 20261120, the 5th-percentile lower bound
     against every control.
  8. **Sample and coverage.** ≥ 100 scored episodes in one window; a ≥ 10-session down leg and a ≥ 10-session up or
     calm leg (legs per Plan A R-C4).
  9. **Bars by class.** Risk-reducing levers (`cut`, `exits`): all of 4-8, then the operator's judgment on the report
     (a judgment gate, §11.5). Risk-changing levers (auto `repair`, R3, R4): additionally a full shadow decider book
     over both legs and the §3 survivability replay; not available in B1.
  10. **Promotion.** R-G5, verbatim, including that `paper_skip_promotion_gate` never applies.
  11. **Demotion.** Statistical: P(mean effect < 0) > **0.95** with ≥ **20** clusters, checked at each EOD; the table
      from Step 4 with its assumptions (Poisson applications, independent clusters, SD $1,000, normal-approximation
      posterior) and the statement that the spec's (0.9, 10) rule failed the ≤ 10% target. Tail: one applied decision
      losing more than `claude.rungs.tail_demotion_usd` against the baseline. Breakers: any breaker halt or slow
      breaker demotes every risk-changing lever. Demotion is never blocked; re-promotion needs a fresh record.
  12. **Windows.** (model, effort, prompt hash, context version, pre-registration version); a change starts a new
      window; a report spanning two windows meets no bar. Run 1 and anything before the B1 restart count toward no bar.
  13. **Missing data.** R-F6's causes, reported by cause; an Ollama-backed or invalid pick is missing, never a pick.
  14. **The blinded claim audit.** R-H1 and R-H2 verbatim: two reviews a week, the rubric, the weekly pass rule, and
      B2's gate of 4 consecutive passing weeks.
- [ ] **Step 6: Commit** `docs(run-2): pre-register the Mastermind B1 records (b1-v1)` with the code.

### Task 23: Rung storage and promotion blockers

**Files:** Create `src/storage/claude_rungs.py`, `scripts/claude_rungs.py`, `tests/test_claude_rungs.py`. Modify
`src/common/config.py` (`ClaudeRungsCfg`; `ClaudeCfg.rungs`), `config/examples/settings.yaml`,
`tests/test_regime_fence.py` (add `src/storage/claude_rungs.py` to the deterministic list),
`tests/test_mastermind_b1_fence.py`.

**Interfaces:** `PREREG_VERSION`, `Lever`, `LEVERS`, `RungState`, `get_rung`, `applies`, `demote`,
`latest_window`, `claude_rung_blockers`, `set_rung`, `sign_off`, `enforce_live_rungs`, `sync_breaker_demotions`,
`apply_posterior_demotion`, `apply_tail_demotion` (code below). Config:

```python
class ClaudeRungsCfg(BaseModel):
    """Claude's rungs (Mastermind B1 Task 23): which levers may apply in live, and the tail rule."""

    apply_live: list[str] = Field(default_factory=list)  # lever names; "cut" reads claude_cut
    tail_demotion_usd: float = 2500.0  # one applied decision losing more than this vs baseline
```

```yaml
  rungs:                       # Mastermind B1: Claude's authority per lever (python -m scripts.claude_rungs)
    apply_live: []             # levers allowed to apply in live; "cut" reads risk_limits claude_cut.apply_live
    tail_demotion_usd: 2500    # one applied decision losing more than this vs the baseline demotes its lever at once
```

  CLI `python -m scripts.claude_rungs show | promote --lever L --to R --reason TEXT --yes | demote --lever L --reason
  TEXT --yes | sign-off --lever L --report PATH --by NAME --yes`: each write prints what it will do and returns 1
  without `--yes`; `promote` prints the blockers and writes nothing while any exist; `show` prints every lever's rung,
  source, time and blockers to its granted rung.

- [ ] **Step 1: Write `tests/test_claude_rungs.py`:**

```python
"""Mastermind B1 Task 23: rung storage, blockers, sign-off and demotion."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.storage import claude_rungs as cr
from src.storage.system_settings import get_setting_strict, set_halted, set_setting


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


@pytest.fixture()
def gate_open(monkeypatch):
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (True, ()))


def _report(tmp_path: Path, **over) -> Path:  # noqa: ANN003
    data = {
        "lever": "select",
        "prereg_version": cr.PREREG_VERSION,
        "bars_met": True,
        "window": None,
    }
    data.update(over)
    path = tmp_path / "select.json"
    path.write_text(json.dumps(data))
    return path


def test_unstored_levers_read_their_shipped_rung() -> None:
    assert cr.get_rung("cut").rung == "R1" and cr.applies("cut")
    for name in ("select", "exits", "repair"):
        assert cr.get_rung(name).rung == "R0" and not cr.applies(name)


def test_a_malformed_record_grants_nothing() -> None:
    set_setting("claude_rung:cut", "{not json")
    assert cr.get_rung("cut").rung == "R0" and not cr.applies("cut")
    set_setting("claude_rung:cut", json.dumps({"rung": "R4", "set_at": None}))
    assert cr.get_rung("cut").rung == "R0"


def test_demotion_is_free_and_idempotent() -> None:
    assert cr.claude_rung_blockers("cut", "R0") == []
    assert cr.demote("cut", source="operator", reason="test") is True
    assert cr.demote("cut", source="operator", reason="again") is False
    assert cr.get_rung("cut").source == "operator"


def test_promotion_needs_the_gate(monkeypatch, tmp_path: Path) -> None:
    import src.storage.stabilisation as st

    monkeypatch.setattr(st, "gate_status", lambda today=None: (False, ("canary_failed",)))
    blockers = cr.claude_rung_blockers("select", "R2")
    assert any("P7 stabilisation gate is shut: canary_failed" in b for b in blockers)
    assert "no signed evidence report" in blockers


def test_a_signed_report_that_meets_its_bars_unblocks(gate_open, tmp_path: Path) -> None:
    path = _report(tmp_path)
    cr.sign_off("select", path, signed_by="operator")
    assert cr.claude_rung_blockers("select", "R2") == []
    assert cr.set_rung("select", "R2", reason="report signed") == []
    assert cr.get_rung("select").rung == "R2"


def test_a_changed_report_blocks_again(gate_open, tmp_path: Path) -> None:
    path = _report(tmp_path)
    cr.sign_off("select", path, signed_by="operator")
    path.write_text(path.read_text().replace("true", "true "))
    assert cr.claude_rung_blockers("select", "R2") == [
        "the signed evidence report is missing or changed since it was signed"
    ]


def test_sign_off_refuses_a_report_that_misses_its_bars(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="bars"):
        cr.sign_off("select", _report(tmp_path, bars_met=False), signed_by="operator")
    with pytest.raises(ValueError, match="lever"):
        cr.sign_off("select", _report(tmp_path, lever="cut"), signed_by="operator")


def test_the_paper_skip_flag_is_never_read() -> None:
    text = Path(cr.__file__).read_text(encoding="utf-8")
    assert "paper_skip_promotion_gate" not in text.replace(
        "``automation.paper_skip_promotion_gate`` is never read", ""
    ).replace("``paper_skip_promotion_gate`` is never consulted", "")


def test_live_startup_demotes_a_rung_without_evidence(monkeypatch) -> None:
    cfg = cr.get_config().model_copy(deep=True)
    monkeypatch.setattr(type(cfg), "is_live", property(lambda self: True))
    monkeypatch.setattr(cr, "get_config", lambda: cfg)
    assert cr.enforce_live_rungs() == ["cut"]  # shipped R1, no evidence, apply_live false
    assert cr.get_rung("cut").rung == "R0" and cr.get_rung("cut").source == "startup"


def test_paper_startup_changes_nothing() -> None:
    assert cr.enforce_live_rungs() == []
    assert cr.get_rung("cut").rung == "R1"


def test_a_breaker_demotes_changing_levers_only() -> None:
    set_setting("claude_rung:repair", json.dumps({"rung": "R5-R", "set_at": None}))
    assert cr.sync_breaker_demotions() == []  # nothing tripped
    set_halted(True, "Daily mark-to-market loss", source="breaker")
    assert cr.sync_breaker_demotions() == ["repair"]
    assert cr.get_rung("cut").rung == "R1"  # reducing: kept
    assert cr.get_rung("repair").source == "breaker"


def test_the_posterior_rule_waits_for_twenty_clusters() -> None:
    assert cr.apply_posterior_demotion("cut", 0.99, 19) is False
    assert cr.apply_posterior_demotion("cut", 0.95, 20) is False  # strictly above
    assert cr.apply_posterior_demotion("cut", 0.951, 20) is True
    assert json.loads(get_setting_strict("claude_rung:cut") or "{}")["source"] == "posterior"


def test_the_tail_rule() -> None:
    assert cr.apply_tail_demotion("cut", 2_400.0, 2_500.0) is False
    assert cr.apply_tail_demotion("cut", 2_600.0, 2_500.0) is True
```

  plus a CLI test `test_the_cli_writes_only_with_yes` and fence tests in `tests/test_mastermind_b1_fence.py`:
  `test_only_the_rung_module_writes_rung_keys` (no file under `src/` or `scripts/` other than
  `src/storage/claude_rungs.py` contains the strings `"claude_rung:"` or `"claude_rung_evidence:"`),
  `test_the_engine_never_imports_the_rungs` (no file under `src/engine`, `src/execution`, `src/strategies` contains
  `claude_rungs`), `test_the_prereg_versions_agree` (`claude_rungs.PREREG_VERSION ==
  episode_report.PREREG_VERSION`).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Create `src/storage/claude_rungs.py`:**

```python
"""Claude's authority per lever: the rung (Mastermind spec §5.2, §11.7, hard line 12; Mastermind B1
Tasks 23-24).

Each lever's rung lives in ``system_settings`` (``claude_rung:<lever>``) beside the autonomy level
and is changed in exactly four ways: an operator command (``python -m scripts.claude_rungs``), the
live startup check, a breaker, and the pre-registered demotion rules. **Demotion is always free;
promotion needs the P7 gate open and a signed, pre-registered evidence report**, and in live the
lever's ``apply_live`` flag. ``automation.paper_skip_promotion_gate`` is never read here: a rung
earned without evidence defeats the point.

The engine never imports this module: the sender reads ``applies("cut")`` and passes a plain bool
to ``regime_limits.cut_applies``. Deterministic tier: no enrichment import, no LLM output.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from src.common.config import get_claude_cut_cfg, get_config
from src.storage.system_settings import get_halt_source, get_setting_strict, is_halted, set_setting

log = logging.getLogger(__name__)

PREREG_VERSION = "b1-v1"  # docs/runs/run-2/preregistration-mastermind-b1.md
RUNG_KEY = "claude_rung:{}"
EVIDENCE_KEY = "claude_rung_evidence:{}"
Source = Literal["operator", "startup", "breaker", "posterior", "tail"]


@dataclass(frozen=True, slots=True)
class Lever:
    name: str
    rungs: tuple[str, str]  # (shadow, granted)
    shipped: str  # the rung an unstored lever reads
    risk: Literal["reducing", "changing"]
    call_kind: Literal["review", "roll", "none"]  # whose review_outcomes stamp its window


LEVERS: dict[str, Lever] = {
    "cut": Lever("cut", ("R0", "R1"), "R1", "reducing", "review"),
    "select": Lever("select", ("R0", "R2"), "R0", "reducing", "review"),
    "exits": Lever("exits", ("R0", "X2"), "R0", "reducing", "roll"),
    "repair": Lever("repair", ("R0", "R5-R"), "R0", "changing", "none"),
}


@dataclass(frozen=True, slots=True)
class RungState:
    lever: str
    rung: str
    set_at: datetime | None
    source: str
    reason: str


def _lever(name: str) -> Lever:
    if name not in LEVERS:
        raise ValueError(f"unknown lever {name!r}; levers are {sorted(LEVERS)}")
    return LEVERS[name]


def get_rung(name: str) -> RungState:
    """The lever's rung. Unstored: the shipped rung. Stored but unreadable or not one of the
    lever's rungs: R0 (an authority record that cannot be read grants nothing)."""
    lever = _lever(name)
    try:
        raw = get_setting_strict(RUNG_KEY.format(name))
    except Exception:
        log.warning("claude rung %s unreadable: R0", name, exc_info=True)
        return RungState(name, "R0", None, "unreadable", "")
    if raw is None:
        return RungState(name, lever.shipped, None, "shipped", "")
    try:
        data = json.loads(raw)
        rung = str(data["rung"])
        if rung not in lever.rungs:
            raise ValueError(rung)
        at = datetime.fromisoformat(data["set_at"]) if data.get("set_at") else None
        return RungState(name, rung, at, str(data.get("source", "")), str(data.get("reason", "")))
    except Exception:
        log.warning("claude rung %s malformed: R0", name, exc_info=True)
        return RungState(name, "R0", None, "malformed", "")


def applies(name: str) -> bool:
    """True when the lever's rung is above R0 (its exception may apply). Never raises."""
    try:
        return get_rung(name).rung != "R0"
    except Exception:
        return False


def _write(name: str, rung: str, source: Source, reason: str) -> None:
    set_setting(
        RUNG_KEY.format(name),
        json.dumps(
            {
                "rung": rung,
                "set_at": datetime.now(UTC).isoformat(),
                "source": source,
                "reason": reason,
            }
        ),
    )


def demote(name: str, *, source: Source, reason: str) -> bool:
    """Set the lever to R0. Free: no evidence, never blocked. True when it changed anything."""
    if get_rung(name).rung == "R0":
        return False
    _write(name, "R0", source, reason)
    log.warning("claude rung %s demoted to R0 (%s): %s", name, source, reason)
    return True


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def latest_window(call_kind: str) -> dict | None:
    """The newest ``review_outcomes`` stamp of *call_kind* (model, effort, prompt hash, context
    version), or None. Imported lazily: the table is Task 16's."""
    from src.storage.review_outcomes import latest_window as _latest

    return _latest(call_kind)


def _evidence_blockers(lever: Lever) -> list[str]:
    raw = get_setting_strict(EVIDENCE_KEY.format(lever.name))
    if raw is None:
        return ["no signed evidence report"]
    try:
        ev = json.loads(raw)
        path = Path(ev["report"])
        if not path.is_file() or _sha256(path) != ev["sha256"]:
            return ["the signed evidence report is missing or changed since it was signed"]
        report = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return ["the evidence record cannot be read"]
    blockers: list[str] = []
    if report.get("lever") != lever.name:
        blockers.append(f"the report is for {report.get('lever')!r}, not {lever.name!r}")
    if report.get("prereg_version") != PREREG_VERSION:
        blockers.append(f"the report is not under pre-registration {PREREG_VERSION}")
    if report.get("bars_met") is not True:
        blockers.append("the report does not meet the pre-registered bars")
    if lever.call_kind != "none" and report.get("window") != latest_window(lever.call_kind):
        blockers.append("the report's window is not the current window")
    return blockers


def _apply_live(lever: Lever) -> bool:
    if lever.name == "cut":
        return bool(get_claude_cut_cfg().apply_live)
    return lever.name in set(get_config().claude.rungs.apply_live)


def claude_rung_blockers(name: str, target: str) -> list[str]:
    """Unmet conditions for moving *name* to *target*; empty means allowed. Demotion and no-op are
    always allowed. Promotion needs the P7 gate open (hard line 12), the signed evidence report,
    and in live the lever's apply_live flag. ``paper_skip_promotion_gate`` is never consulted."""
    lever = _lever(name)
    if target not in lever.rungs:
        return [f"{target!r} is not a rung of {name!r} ({'/'.join(lever.rungs)})"]
    current = get_rung(name).rung
    if lever.rungs.index(target) <= lever.rungs.index(current):
        return []
    from src.storage.stabilisation import gate_status

    blockers: list[str] = []
    try:
        open_, reasons = gate_status()
    except Exception:
        open_, reasons = False, ("unreadable",)
    if not open_:
        blockers.append("the P7 stabilisation gate is shut: " + ", ".join(reasons))
    blockers += _evidence_blockers(lever)
    if get_config().is_live and not _apply_live(lever):
        blockers.append(f"{name} has no apply_live flag")
    return blockers


def set_rung(name: str, target: str, *, reason: str) -> list[str]:
    """The operator's command. Writes only when ``claude_rung_blockers`` is empty; returns the
    blockers (empty on success)."""
    blockers = claude_rung_blockers(name, target)
    if not blockers:
        _write(name, target, "operator", reason)
    return blockers


def sign_off(name: str, report: Path, *, signed_by: str) -> None:
    """Record the operator's sign-off on an evidence report (its path and SHA-256). ``ValueError``
    when the report is not for this lever, not under this pre-registration, or misses its bars."""
    lever = _lever(name)
    data = json.loads(report.read_text(encoding="utf-8"))
    if data.get("lever") != lever.name or data.get("prereg_version") != PREREG_VERSION:
        raise ValueError("the report is not this lever's under this pre-registration")
    if data.get("bars_met") is not True:
        raise ValueError("the report does not meet the pre-registered bars")
    set_setting(
        EVIDENCE_KEY.format(name),
        json.dumps(
            {
                "report": str(report.resolve()),
                "sha256": _sha256(report),
                "window": data.get("window"),
                "prereg_version": PREREG_VERSION,
                "signed_by": signed_by,
                "signed_at": datetime.now(UTC).isoformat(),
            }
        ),
    )


def enforce_live_rungs() -> list[str]:
    """At the startup of a live process, demote every lever above R0 that lacks its evidence or its
    apply_live flag (``enforce_live_autonomy_evidence``'s pattern). No-op in paper. Returns the
    demoted levers."""
    if not get_config().is_live:
        return []
    out: list[str] = []
    for name, lever in LEVERS.items():
        if get_rung(name).rung == "R0":
            continue
        missing = _evidence_blockers(lever) + ([] if _apply_live(lever) else ["no apply_live"])
        if missing and demote(name, source="startup", reason="; ".join(missing)):
            out.append(name)
    return out


def sync_breaker_demotions() -> list[str]:
    """Demote every risk-changing lever above R0 while a breaker halt or the slow breaker stands
    (§11.7 rule 3). Idempotent; run every intraday cycle and at EOD. Returns the demoted levers."""
    from src.storage import slow_breaker

    try:
        tripped = (is_halted() and get_halt_source() == "breaker") or slow_breaker.is_tripped()
    except Exception:
        log.warning("breaker state unreadable: no demotion this pass", exc_info=True)
        return []
    if not tripped:
        return []
    return [
        n
        for n, lever in LEVERS.items()
        if lever.risk == "changing" and demote(n, source="breaker", reason="a breaker tripped")
    ]


def apply_posterior_demotion(
    name: str,
    posterior: float | None,
    clusters: int,
    *,
    threshold: float = 0.95,
    min_clusters: int = 20,
) -> bool:
    """The pre-registered statistical rule (R-G2): demote when P(mean effect < 0) > *threshold*
    with at least *min_clusters* clusters. Never before *min_clusters*."""
    if posterior is None or clusters < min_clusters or posterior <= threshold:
        return False
    return demote(
        name,
        source="posterior",
        reason=f"P(effect < 0) = {posterior:.3f} over {clusters} clusters",
    )


def apply_tail_demotion(name: str, worst_loss: float | None, limit: float) -> bool:
    """§11.7 rule 2: one applied decision whose loss against the baseline exceeds *limit* dollars
    demotes at once."""
    if worst_loss is None or worst_loss <= limit:
        return False
    return demote(name, source="tail", reason=f"one decision lost ${worst_loss:,.0f} vs baseline")
```

  then the config class and example block, the CLI, and the fence-list entry.
- [ ] **Step 4: Run** them with G4. Expected: PASS.
- [ ] **Step 5: Commit** `feat(storage): Claude's rungs, promotion blockers and free demotion`.

### Task 24: Rung reads, startup re-validation, automatic demotion

**Files:** Modify `src/engine/regime_limits.py:937-956`, `src/notify/sender.py:500-505`,
`src/notify/approval_service.py:2580-2585` and its intraday loop, `src/orchestrator/eod_report.py` (`run()`),
`src/claude/eval/episodes.py` (`inputs["applied"]`). Create `tests/test_claude_rungs_wiring.py`.

**Interfaces:**
- `cut_applies(*, is_live, zeroed_today, reviewed_today, cfg, rung_applied: bool = True)`: returns
  `(False, "rung_r0")` first when `rung_applied` is false (R-G6); the sender passes
  `rung_applied=claude_rungs.applies("cut")`. The engine module still imports nothing new.
- Startup: right after `enforce_live_autonomy_evidence()`, `demoted = enforce_live_rungs()`; log a warning and send
  one notice `"Live startup: Claude rung(s) <names> demoted to R0 (no evidence or apply_live)"` when non-empty.
- Intraday loop (each cycle, after the breakers are evaluated): `sync_breaker_demotions()`; a non-empty result sends
  `"Breaker: Claude rung(s) <names> demoted to R0"`.
- EOD (after `resolve_episodes`): `sync_breaker_demotions()`; then for `(lever, kind)` in `(("cut", "entry"),
  ("exits", "roll"))`: `eps = load_episodes(kind, since=<run 2 boundary day>, until=today)`;
  `apply_posterior_demotion(lever, posterior_negative(eps), clusters(eps))`; `apply_tail_demotion(lever, worst, cfg)`
  where `worst` is the largest `items[baseline].rules − items[claude].rules` over the resolved episodes with
  `inputs["applied"]` true (`None` when there are none). Each demotion sends one notice naming the lever, the rule and
  the numbers.
- `episodes.record_episodes` sets `inputs["applied"]`: entries true when a `claude_cut` sizing action on the candidate
  that day has `sent_contracts < deterministic_contracts`; rolls false in B1 (X2 is R0).

- [ ] **Step 1: Write `tests/test_claude_rungs_wiring.py`:** `test_a_cut_at_r0_is_recorded_not_applied` (demote
  `cut`; the sender's plan for a CLI cut is `claude_cut_unapplied` with reason starting `rung_r0:`),
  `test_a_cut_at_r1_applies_as_before` (unchanged sender test path), `test_cut_applies_checks_the_rung_first`,
  `test_live_startup_demotes_and_notifies`, `test_a_breaker_halt_demotes_on_the_next_cycle`,
  `test_the_eod_demotes_on_the_posterior` (seed 25 resolved, applied entry episodes where Claude's cut lost every
  time → `cut` demoted with source `posterior`), `test_the_eod_does_not_demote_under_twenty_clusters`,
  `test_the_eod_tail_rule` (one applied episode losing $3,000 against the baseline → demoted with source `tail`).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface.
- [ ] **Step 4: Run** it with `tests/test_claude_cut.py tests/test_regime_limits*.py tests/test_regime_fence.py
  tests/test_eval_skills.py tests/test_eod*.py`. Expected: PASS
  (`test_claude_cut_is_the_only_llm_value_reaching_contracts` unchanged).
- [ ] **Step 5: Commit** `feat(rungs): the cut reads its rung; live startup, breaker and EOD demotion`.

---

## Section H: The blinded claim audit (Tasks 25-26) · model: sonnet (effort high)

**Entry checks.**
1. Section G's exit gate passed and the operator answered the stop (and has read the pre-registration).
2. `python -c "from src.storage.review_outcomes import record"` exits 0.

**Reads:** spec §8.6; the operator's quality bar (memory "LLM quality bar": no hallucination, understatement or
overstatement, judged claim by claim); this plan's R-H1, R-H2; `src/storage/review_outcomes.py`;
`src/storage/roll_reviews.py`; `docs/runs/run-2/preregistration-mastermind-b1.md` §14.

**Exit gate.** G1-G4; `python -m pytest -q tests/test_claim_audit.py` green; `python -m py_compile
scripts/claim_audit.py`.

### Task 25: The audit sampler and the blinded packet

**Files:** Create `src/storage/claim_audits.py`, `scripts/claim_audit.py` (`sample`), `tests/test_claim_audit.py`.
Modify `src/storage/models.py` (`ClaimAuditSampleRow`, `ClaimAuditItemRow`). A candidate review's packet finds its
review rows by `claude_reviews.outcome_id` (Task 16).

**Interfaces:**
- `ClaimAuditSampleRow` (`claim_audit_samples`): `id`, `week` (`"2026-W48"`), `outcome_id`, `packet_path`,
  `created_at`; unique (`week`, `outcome_id`). `ClaimAuditItemRow` (`claim_audit_items`): `id`, `sample_id`, `n`,
  `claim` (Text), `fact_ids` (JSON), `verdict` (String 16), `note` (Text), `auditor` (String 40), `created_at`.
- `sample_week(year: int, week: int, *, out_dir: Path = Path("data/claim_audits")) -> list[Path]`: draws two outcomes
  of that ISO week with a non-empty `facts` snapshot, `random.Random(f"audit:{year}-W{week:02d}")`, writes one
  Markdown packet each, records the samples; idempotent (a week already sampled returns its packets).
- The packet: the rubric (R-H2's six verdicts, one line each, and "a factual claim is any statement a fact could
  confirm or contradict"); `FACTS SHOWN` (the snapshot, id and text); `THE CALL'S SUBJECT` (the candidate's
  strike/expiry/premium/contracts or the short and the policy's decision); `THE REVIEW` (the grounded fields as shown
  on the card); an answer template:

```yaml
claims:
  - claim: "<one sentence, quoted or paraphrased from the review>"
    fact_ids: ["BK3"]
    verdict: supported   # supported | hallucinated | overstated | understated | judgment | unverifiable
    note: ""
```

  The packet never shows the model, backend, effort, prompt version, prompt hash or context version.

- [ ] **Step 1: Write the tests:** `test_two_per_week_reproducibly`, `test_resampling_a_week_is_idempotent`,
  `test_the_packet_is_blinded` (none of the stamp values, nor `cli`/`ollama`/a model id, appears in the packet text),
  `test_the_packet_carries_the_facts_and_the_review`, `test_a_week_without_outcomes_samples_nothing`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** them. Expected: PASS.
- [ ] **Step 5: Commit** `feat(audit): sample two reviews a week into blinded claim-audit packets`.

### Task 26: The audit record and the weekly verdict

**Files:** Modify `src/storage/claim_audits.py`, `scripts/claim_audit.py` (`record`, `report`), `tests/test_claim_audit.py`.

**Interfaces:** `record_answers(sample_id: int, answers: list[dict], *, auditor: str) -> int` (validates: verdict in
the six; `fact_ids` all in the packet's snapshot unless the verdict is `judgment` or `unverifiable`; refuses a sample
already answered; returns the items written); `@dataclass WeekVerdict(week, samples, factual, hallucinated,
misstated, passed: bool | None)` (`None` while a sample is unanswered); `week_verdicts() -> list[WeekVerdict]` and
`consecutive_passes() -> int` (the run of passing weeks ending at the newest answered week). R-H2's rule:
`passed = factual >= 8 and hallucinated == 0 and misstated <= 0.10 × factual`, where factual counts `supported`,
`hallucinated`, `overstated`, `understated` and misstated is overstated + understated. CLI `record --sample ID
--answers FILE.yaml --by NAME`, `report` (each week, its counts and verdict, then `consecutive passing weeks: n of
4`).

- [ ] **Step 1: Write the tests:** `test_a_clean_week_passes`, `test_one_hallucination_fails_the_week`,
  `test_misstatement_over_ten_percent_fails`, `test_fewer_than_eight_factual_claims_is_not_a_pass`,
  `test_an_unknown_fact_id_is_refused`, `test_judgment_claims_need_no_fact`, `test_consecutive_passes_count_from_the_newest`,
  `test_an_unanswered_week_is_pending`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** them and `python -m py_compile scripts/claim_audit.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(audit): record claim verdicts and the weekly pass (B2's gate is 4 in a row)`.

---

## Section I: The web page (Tasks 27-28) · model: sonnet (effort high; Task 28 with da-vinci)

**Entry checks.**
1. Section H's exit gate passed and the operator answered the stop.
2. `web/node_modules` is symlinked in the worktree; G4's scratch copy of `web/` builds its tests (`npx vitest run`)
   green before any change.

**Reads:** `web/CLAUDE.md`, `web/DESIGN.md`; `web/features/claude-context/*`; `src/api/routers/claude_context.py`;
`src/api/models/claude_context.py`; this plan's R-I1, R-I2; `tests/test_web_fence.py`.

**Exit gate.** G1-G4 (including the web checks in the scratch copy); `python -m pytest -q tests/test_api_claude*.py
tests/test_web_fence.py` green.

### Task 27: The read-only API

**Files:** Modify `src/api/routers/claude_context.py`, `src/api/models/claude_context.py`. Create
`tests/test_api_claude_b1.py`.

**Interfaces:** R-I1's four routes, owner-only like the existing ones:
`GET /claude/knowledge` → `{review: Snapshot | null, roll: Snapshot | null}`, `Snapshot = {at, age_minutes,
fact_tokens, blocks: [{name, as_of | null, stale: bool, facts: [{id, text}]}]}` (blocks parsed from the stored
`facts` ids by prefix); `GET /claude/episodes` → `{levers: [{lever, report: <the newest JSON under
data/episode_reports for the lever> | null}], counts: {kind: {recorded, resolved, missing_by_cause}}}`;
`GET /claude/rungs` → `[{lever, rung, granted_rung, source, set_at, blockers: [str]}]`;
`GET /claude/audits` → `{weeks: [WeekVerdict], consecutive_passes, needed: 4}`. All read through the API's read-only
session or the storage readers; no write.

- [ ] **Step 1: Write `tests/test_api_claude_b1.py`:** one test per route on seeded rows, plus
  `test_the_b1_routes_write_nothing` (the four handlers' source contains no `session.add`, `commit` or
  `command_session`).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** it with `tests/test_web_fence.py`. Expected: PASS
  (`test_the_api_still_writes_exactly_one_table` green).
- [ ] **Step 5: Commit** `feat(api): read-only knowledge, episodes, rungs and audit routes`.

### Task 28: The /more/claude sections (da-vinci)

**Files:** Modify `web/features/claude-context/ClaudeContextPage.tsx`, `types.ts`, `useClaudeContext.ts`. Create
`KnowledgeCard.tsx`, `EpisodesCard.tsx`, `RungsCard.tsx`, `AuditCard.tsx` and their tests.

**Interfaces:** Four sections appended in R-I2's order. Knowledge: each block's name, its age and a `STALE` badge
(state never by colour alone: badge text plus `.hatch` on stale), its facts as id + text in Red Hat Mono. Episodes:
per lever the metric by policy (both valuations), each control's edge and lower bound, the bars as a checklist,
`bars_met`, missing counts by cause; "no report yet" when null. Rungs: lever, rung, its source and time, and the
blockers to the next rung as a list. Audit: weeks with counts and verdict, and `n of 4 consecutive passing weeks`.

- [ ] **Step 1: Invoke the `da-vinci` skill** (it reads `web/DESIGN.md`); follow `web/CLAUDE.md`.
- [ ] **Step 2: Write the component tests** (each card renders its data, its empty state and its unknown state).
- [ ] **Step 3: Run** them in the scratch copy. Expected: FAIL.
- [ ] **Step 4: Implement**; run `npx vitest run`, `npx tsc --noEmit`, `npx eslint .` in the scratch copy. Expected:
  green.
- [ ] **Step 5: Commit** `feat(web): what Claude sees, its record, its rungs and its audit on /more/claude`.

---

## Section J: Docs and finish (Task 29) · model: sonnet (effort high); then the opus review and a sonnet fix pass

**Entry checks.** Section I's exit gate passed and the operator answered the stop.

**Reads:** CLAUDE.md's doc-update table; `git diff --stat main..HEAD`.

### Task 29: The doc sweep

**Files:** `ARCHITECTURE.md`, `SETUP.md`, `STATUS.md`, `CLAUDE.md`, `.opencode/agent/ibkr.md` (only if its restated
core invariant changes), this plan's Progress log.

- [x] **Step 1: ARCHITECTURE.md.** The folder guide entries for every new module (Tasks 2-27) and the deleted
  `src/claude/book_context.py`; `src/storage/` gains `RollAnswerRow`, `ReviewOutcomeRow`, `RollReviewRow`,
  `X1ProposalRow`, `DecisionEpisodeRow`, `ClaimAuditSampleRow`, `ClaimAuditItemRow` and the new `ClaudeReviewRow`
  columns; `src/common/` gains `fact_types.py`, `grounding.py` and the `RollReview` fields; the data-flow section gains
  the fact layer (sources → blocks → prompt → grounding → card and record) and the EOD episode step; the config section
  gains `claude.facts`, `claude.x1_max_per_day`, `claude.rungs`; the src/notify commands table is unchanged (no new
  command) but the roll decision card's X1 button is described.
- [x] **Step 2: SETUP.md.** The scripts table: `scripts.episode_report`, `scripts.claude_rungs`, `scripts.claim_audit`
  (with `scripts.run_boundary mark --run 1`'s new allowance); a short "The Mastermind knowledge layer (B1)" subsection:
  what the fact blocks are, `claude.facts.enabled`, the weekly audit routine, the X1 button, how to read an episode
  report, and that no rung moves without the P7 gate and a signed report; the troubleshooting row "a review card lost
  a sentence: grounding removed a number the prompt did not show".
- [x] **Step 3: STATUS.md.** Built: B1's list. Deferred to B2: the Roadmap's list. Known limitations: the IV30 implied
  earnings move is not a straddle; HYG/LQD and index skew dropped; only ~1 year of `price_history` (percentiles need
  126 observations); the demotion rule's low power (R-G2); `select` and `repair` cannot earn evidence until B2 asks;
  retail-sales dates (if Operator to-do 5 is open).
- [x] **Step 4: CLAUDE.md.** In the core invariant's `claude_cut` exception: "it applies only while the `cut` lever's
  rung (`src/storage/claude_rungs.py`) reads R1; demotion is automatic (live startup without evidence, breaker,
  the pre-registered posterior and tail rules)". The analytics-tiers section: the fact layer modules and their tier
  (reporting: `book_facts`, `event_facts`, `name_facts`, `track_record`, `run_record`; analytics: `market_state`;
  common: `fact_types`, `grounding`; enrichment: `src/claude/fact_context.py`), the rule that the fact layer imports
  nothing from the reasoning layer and the trading path imports none of it, and a warning that
  `test_reporting_never_imports_the_enrichment_loop` is a substring check (never write the dotted reasoning-layer
  package name in a reporting file, even in a docstring). The regime family list gains `src/analytics/market_state.py`
  and `src/storage/claude_rungs.py`. The fence section: `src/claude/eval/` gains `valuation.py`, `episode_stats.py`,
  `episodes.py`, `episode_report.py`, `demotion_sim.py` (human-read; EOD writes `decision_episodes`; nothing on the
  trading path reads them). The documentation table: `docs/runs/run-2/preregistration-mastermind-b1.md`.
- [x] **Step 5: Run** G1-G4 and `git diff --stat main..HEAD`. Expected: green.
- [x] **Step 6: Commit** `docs: Mastermind B1, the knowledge layer and the measurement substrate`.

**After Task 29 (orchestrator).** Spawn the **opus** whole-branch reviewer at **high** effort with
superpowers:requesting-code-review over `main..feat/mastermind-b1`, pointing it at this plan's Review Focus and Global
Constraints; confirm each finding in the code; one **sonnet** fix pass (high) for the confirmed ones, one commit, its
Progress log row. **Ask the operator before the merge.** On yes, from the main checkout: `git merge --ff-only
feat/mastermind-b1`, then Operator to-do 1.

## Operator to-dos

1. **Restart after the merge.** `./ibkr restart` (approval service, monitor, news, API pick up B1; the EOD and the
   scripts load fresh code each run). Check every process's start time is after the merge commit (daemons do not
   hot-reload). The record window opens here.
2. **Mark Run 1** on the live DB: `python -m scripts.run_boundary mark --run 1 --at 2026-06-22T20:00:00Z --nlv 787576
   --note "Run 1 start" --yes`, then `python -m scripts.run_boundary show`.
3. **Private config.** Copy `claude.facts`, `claude.x1_max_per_day` and `claude.rungs` from
   `config/examples/settings.yaml` into `config/settings.yaml` (git-ignored; never `git add` it).
4. **Read the pre-registration** (`docs/runs/run-2/preregistration-mastermind-b1.md`) at the Section G stop, before the
   merge: after the restart it is fixed.
5. **Calendars.** If Task 11 could not add the retail-sales rows, add them from the Census schedule; the BLS
   spot-check the macro calendar's header already owes still stands.
6. **Confirm `claude.rungs.tail_demotion_usd`** (ships $2,500).
7. **One week after the restart:** `python -m scripts.claude_usage --since <restart date>`; expect `claude review` ≤
   10.5K context a call and `claude roll` ≤ 4.7K (R-E1); record the result in this plan's Merge row.
8. **Weekly:** `python -m scripts.claim_audit sample`, audit both packets (or ask a Claude Code session to, by the
   rubric), `python -m scripts.claim_audit record ...`, then `report`. B2 waits for 4 consecutive passing weeks.
9. **When curious, never as a gate:** `python -m scripts.episode_report --lever cut` and `--lever exits`. Sign off a
   report (`python -m scripts.claude_rungs sign-off`) only when its bars are met and you have read it; B1 expects none
   to be.
10. **X1 cards.** A "Close now (Claude)" button is a proposal; ignoring it is a valid answer and is recorded too.
11. **Write B2** when the Roadmap's conditions hold.

## Self-review (run by the plan's author, 2026-11-20)

**Spec coverage.**

| Spec item | Task |
|---|---|
| §8.1 per position: spot, unrealised $ and %, distance in $, % and ATRs, delta, `prob_otm` N(d2), DTE, extrinsic, cost if assigned | 3, 6 |
| §8.1 per name: shares, wheel-adjusted basis, unrealised, open shorts, exposure if every put is assigned | 6, 7 |
| §8.1 account: NLV, cash, cushion, cash after ITM assignment, collateral vs deployable, gross nominal and U_ew, S10/S20/G10/P20 with L(t) and headroom, sleeve use, drawdown windows and breakers, concentration, scenarios −5/−10/+5, T20 and S-SMH gross and net, hedge book | 6, 7 |
| §8.1 revision 5: scoreboard, protection status, discretionary budget (and the P7 gate) | 6, 7 |
| §8.1 sources: the dry-run roll answer in the trading process's own table | 5 |
| §8.2 market state, keyless; breadth, credit and skew sourced or dropped | 8 |
| §8.3 macro dates, earnings with implied vs 8 realised, ex-dividend, opex, missing actuals alert | 9, 11 |
| §8.4 dossier dated and prioritised, Python levels, value view banded, 8-Ks and piles | 10, 11, 14 (piles stay in the dossier block) |
| §8.5 summary first, n ≥ 10 cells with Wilson, Run 1 one line, 40 lines / 1.5K, lowest n dropped and counted | 2, 12 |
| §8.6 freshness table, grounding, falsifier levels, LLM prose labelled, stale-knowledge line, the blinded audit | 4, 13, 14, 15, 25, 26 |
| §15 Phase 2: facts into the existing reviewer and roll prompts | 15 |
| §10.4 structured roll review, scored by short; X1 on the existing card, capped, shadow-valued tapped or not | 16, 17, 20 |
| §11.1 pre-registration and stamps | 16, 22 |
| §11.2 episodes, controls, missing days with cause (the plan-blind holdout is B2: no plan exists) | 20 |
| §11.3 fixed valuation (exact where traded; bought-option quotes are B2's) | 18, 20 |
| §11.5 risk normalisation, clustering, lower bound against controls, regime coverage, bars by class | 19, 21, 22 |
| §11.6 honest time to evidence | 22 (stated in the pre-registration) |
| §11.7 statistical rule with its simulated false-demotion rate, tail rule, breakers | 22, 24 |
| §5.2 rung storage, `claude_rung_blockers`, no paper skip, startup re-validation, automatic demotion | 23, 24 |
| §11.9 the spreads plans scored: Plan A Task 28 already did; not extended (no gap found) | none |
| Housekeeping: Run 1 boundary; the Run 1 line from the record | 1, 2 |

**Deliberately left to B2** (the Roadmap): `mastermind.db`, `src/mastermind/`, the one-shot process, the brief, the
08:45 check and amendments, `plan_view`, the L1 plan cap, the 20-minute pause, the plan-blind holdout, the
probability guardrail (§11.4), the call governor, C1-C4, HP, Track D, the VIX/VXN payoff-per-premium line, the
endorsement of repair proposals, the R0 shadow of Claude's view on blocked lots and "would ease", the hard lines into
CLAUDE.md, and the scoring of captured long-option quotes (§11.3 revision 4).

**Rulings that change the spec's text.** R-G2 replaces §11.7's (0.9, 10) rule, which fails its own ≤ 10% target, with
(0.95, 20), stated with its numbers in the pre-registration. R-C1 drops HYG/LQD and skew, as §8.2 allows. R-B4 retires
the `YOUR BOOK` block that §2.1 found incomplete.

**Placeholders and types.** No step says "TBD" or "handle edge cases"; every name a later task uses is defined in an
Interfaces block: `FactBlock`/`Fact` (Task 4) in Tasks 6-15; `roll_answers.record_decision` returns an id (Task 16
changes Task 5's `None` return, stated in both); `review_outcomes.latest_window` (Task 16) is what Task 23's
`latest_window` reads (the prototype stubbed it); `episode_stats.Episode` (Task 19) is what Task 20's
`load_episodes` returns; `claude_rungs.PREREG_VERSION` (Task 23) is what Task 21's report writes (Task 21 runs before
Task 23: it defines the constant `PREREG_VERSION = "b1-v1"` in `src/claude/eval/episode_report.py`, and Task 23's
module imports nothing from eval, so the two are kept equal by `test_the_prereg_versions_agree` in Task 23's fence
file).

**Proportion.** About 3,800 lines, of which about 2,000 are the prototyped code and red tests to copy (the money, gate,
record and fence code the method asks for in full). The prose, about 1,800 lines, is the decisions; the glue modules
(loaders, the recorder, the report, the API, the page) are given by interface and test name, not by body.
