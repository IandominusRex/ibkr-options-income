# CLAUDE.md — IBKR Options Income System

Guidance for Claude Code when working in this repository.

## What this project is

A **semi-autonomous options-income trading system** for an Interactive Brokers account,
focused on selling **covered calls (CCs)** and **cash-secured puts (CSPs)**. Python does all
deterministic work (scanning, option-chain analysis, IV/Greeks, technicals, fundamentals,
scoring, monitoring, execution). Claude is the **reasoning/strategy layer**, invoked **without the
API** via the Claude Code CLI in headless mode (`claude -p`, JSON in/out) under the user's
subscription.

The build is feature-complete (paper-trading v1). **`ARCHITECTURE.md`** (how it's built) and
**`STATUS.md`** (what's built, what's deferred, known limitations) are the authoritative references —
read both before making structural changes.

## Documentation files — what they are and when to update them

| File | Audience | Purpose |
|---|---|---|
| **`README.md`** | Anyone, including public/portfolio viewers | Short pitch: what it does, Telegram commands, safety summary, fork/quickstart, and a top-level-only layout table. **Deliberately does not** carry the detailed pipeline walkthrough or a per-file layout — those live in `ARCHITECTURE.md` (moved out 2026-09-30 so a first-time reader isn't met with a wall of implementation detail) |
| **`SETUP.md`** | New users | Complete step-by-step guide from fresh machine to first live trade |
| **`ARCHITECTURE.md`** | Non-technical users and new contributors | The full technical deep dive: "The pipeline, stage by stage" (the detailed How-it-works/In-plain-English walkthrough — moved here from `README.md`), the folder-by-folder guide (every folder including `web/` and the root `ibkr` script), the process/clientId model, data-flow schemas, key invariants, and operational risk handling |
| **`STATUS.md`** | Claude and developers | What's built vs. deliberately not built, tech stack, unenforced config, items needing live verification, the live-cutover gate |
| **`docs/archive/UNIVERSE_RESEARCH.md`** | Claude Code + headless `claude -p` | Deep-research reference for every ticker: tier, verified prices/IV ranks (Jun 2026), CC vs CSP appropriateness, leveraged-ETF assignment rules, IV rank methodology, data-quality warnings. A compact version is injected into every trade-review prompt via `src/claude/prompts/strategist.py`. |
| **`How the scan works.md`** | Anyone | Operator-facing explanation of scan scheduling and the materiality gate: what `indexes`/`watchlist`/`would_own`/`actively_wheeling` each mean to the scan loop, the 15-min / 120-min clocks, the 0.5% / 2% / 3% thresholds and their directions, and a worked scenario. Update it whenever `market_data.*_pct`, `force_full_scan_minutes`, `intraday_loop_minutes`, or `_compute_material_symbols` changes |
| **`CLAUDE.md`** | Claude Code | Invariants, conventions, safety rules, change workflow — read before any structural change |
| **`ib_async_documentation.md`** | Claude and developers | Authoritative IBKR API reference — consult before guessing any ib_async signature |
| **`docs/runs/run-2/preregistration-mastermind-b1.md`** | Claude and developers | The pre-registration (`b1-v1`) of the B1 records: the lever metric, the valuation rule, the controls, clustering and inference, the bars by class, promotion and demotion (0.95 over at least 20 clusters, the tail rule, breakers), the windows and the blinded claim audit. Fixed once the B1 restart opens the record window: a change is a new version file |
| **`docs/runs/run-2/preregistration-mastermind-b2.md`** | Claude and developers | The pre-registration (`b2-v1`) of the B2 records (the Mastermind's brief, record-only): the `plan_cap` lever's bars (at least 60 sessions from the first brief; the plan's cap below what the review alone allowed on at least 10 puts over at least 5 days, with no review or a review that kept the full size; four consecutive passing claim-audit weeks, the newest ended no more than 21 days before the report is built; the holdout is figures only), the `ease` and `repair` records (no bar, never promotable), promotion and demotion, the windows. Fixed once the brief is turned on: a change is a new version file |
| **`docs/runs/run-2/mastermind-refinement.md`** | Claude and developers | The Mastermind's refinement protocol (week review R-18, D5): the Mastermind is kept as record-only context and improved in scheduled steps so each window measures one fixed version. The Monday review (`python -m scripts.mastermind_issues --week <ISO week>`, which prints the issue sources and writes nothing), the release rule (at most one release every 4 weeks, built only from queued issues, an early release only for a defect that makes a shown fact false, never an edit mid-window), what a release may never change (the pre-registrations' bars, the rungs, the envelope), the release log (date, the four G5 hashes, issues closed) and the issue queue. Not a pre-registration: it changes no bar |
| **`docs/runs/run-2/preregistration-vrp-lane.md`** | Claude and developers | The pre-registration (`vrp-v1`) of the robust-RV lane's records: the metric (realised P&L per lane lot as % of strike), the valuation, the control (the ordinary puts of the same sessions), the week-cluster bootstrap, the bars (at least 40 resolved lots over at least 20 sessions and 3 calendar weeks; mean at least 0; 5th percentile and worst lot no worse than -6% of strike; win rate at least 70%), no automatic promotion, the kill and the human reset, the windows. Fixed once the first lane lot opens: a change is a new version file |
| **`docs/runs/`** | Claude and developers | One record per account run (a period of the paper or live account under one rule set, between run-boundary dates): a machine-readable summary, the account curve, attribution, lessons with their status, incidents and what the next run changes. Each run is a folder, `docs/runs/run-N/`: `README.md` is the record, `evidence/logs/` and `evidence/data/` are the committed, scrubbed log excerpts and CSV extracts it cites, and the raw logs and full database copies stay local and git-ignored in `data/runs/run-N/` (two tiers; `MANIFEST.md` there lists them). `docs/runs/README.md` indexes the runs and holds the template. Updated at each run boundary. A record is evidence for a human or the plan, never an input to a gate, weight or size |

### Mandatory doc-update rule

> **This rule is enforced by a project hook.** A reminder fires after every Python file edit.
> Do not declare a task complete until docs are consistent with the code.

**After every prompt that results in a code change, review and update the relevant documentation
files before declaring the task complete.** Map the change to the table below and act on every
row that matches:

| What changed | Files to update |
|---|---|
| New file or module added | `ARCHITECTURE.md` folder guide (always) · `README.md` layout table only if it's a new top-level directory |
| Existing module renamed, moved, or deleted | Both above |
| New config key added to any YAML | Add it to the committed `config/examples/<name>.yaml` (the private copy is git-ignored) · `ARCHITECTURE.md` config/ section · `SETUP.md` if it affects setup |
| New script entrypoint added | `SETUP.md` scripts table · `ARCHITECTURE.md` `scripts/` folder-guide entry |
| **New Telegram command registered** in `approval_service.py` | `ARCHITECTURE.md` commands table (src/notify/ section) · `SETUP.md` "Using the Telegram bot" commands table · `README.md` Telegram commands table |
| **New formatter function added** to `formatters.py` | `ARCHITECTURE.md` src/notify/ table description |
| **New Pydantic schema** added to `schemas.py` | `ARCHITECTURE.md` src/common/ + data-flow sections |
| **New storage model** (ORM class) added to `models.py` | `ARCHITECTURE.md` src/storage/ section |
| Feature built / deferred, or a limitation changes | `STATUS.md` (what's built / not built / known limitations) |
| Bug fix that changes behaviour users would notice | `SETUP.md` troubleshooting table if relevant |
| **Ticker added/removed from `universe.yaml`** | `docs/archive/UNIVERSE_RESEARCH.md` — add/remove ticker section · `src/claude/prompts/strategist.py` `_NAME_PROSE` entry (hand-written tier and risk prose only: it may state no membership; would_own / actively_wheeling / CC-only is rendered from `effective_universe()` at build time by `universe_context`, so a membership change needs no prompt edit) |
| **New command kind registered** in `command_drain.py` | `docs/web/commands.md` |
| **New module under `src/reporting/`** | `ARCHITECTURE.md` folder guide · root `CLAUDE.md` analytics-tier section |
| **New module under `src/news/`** or a new key in `config/examples/news.yaml` | `ARCHITECTURE.md` `src/news/` section · `SETUP.md` §17 News thread if operator-facing · root `CLAUDE.md` news-fence section if it changes what the package may import |
| **New module under `src/spreads/`** or a new key in `config/examples/spreads.yaml` | `ARCHITECTURE.md` `src/spreads/` section · `SETUP.md` §16 if operator-facing · root `CLAUDE.md` spreads-fence section if it changes what the package may import |
| **New module under `src/value/` or `src/value_ai/`** or a new key in `config/examples/value.yaml` | `ARCHITECTURE.md` `src/value/` section · `SETUP.md` §19 if operator-facing · root `CLAUDE.md` value-fence section if it changes what the package may import · a `rules:` key also bumps `ruleset_version` once v1 is frozen |
| **New module under `src/hedge/`**, a new envelope module (`shock*`, `engine/envelope.py`, `engine/repair.py`, `execution/stock_orders.py`, `les.py`), or a new `envelope:` / `hedge:` key in `config/examples/risk_limits.yaml` | `ARCHITECTURE.md` folder guide · `SETUP.md` §20 if operator-facing · the deterministic list in `tests/test_regime_fence.py` · root `CLAUDE.md` regime-family or hedge-fence section if it changes what the package may import · a new switch also goes in `src/storage/envelope_switches.py` and `SETUP.md` §20's switch table |
| **New fact block** (`src/reporting/*_facts.py`, `src/reporting/track_record.py`, `src/analytics/market_state.py`), a change to `src/claude/fact_context.py`, or a new `claude.facts` / `claude.rungs` / `claude.x1_max_per_day` key | `ARCHITECTURE.md` folder guide and data-flow · `SETUP.md` §22 · the fact-layer paragraph in this file's analytics-tiers section · `CONTEXT_MODULES` in `fact_context.py` if it is a context module · `tests/test_regime_fence.py`'s list if it is deterministic tier |
| **New module under `src/mastermind/`** or a new key under `mastermind:` in `config/examples/settings.yaml` | `ARCHITECTURE.md` Mastermind section and `src/mastermind/` folder guide · `SETUP.md` §23 · the Mastermind paragraph in this file's analytics-tiers section · `tests/test_mastermind_b2_fence.py` (and `tests/test_regime_fence.py`'s list if it is a deterministic-tier module on the trading side) |

The goal: a user reading `README.md` or `ARCHITECTURE.md` should always get an accurate picture
of the current codebase, not a stale one.

## Running this repo in opencode

Sessions run in either **Claude Code** or **opencode** (the fallback when Claude usage limits are
hit, against Ollama Cloud models). opencode's instruction loader looks for `AGENTS.md`, then
`CLAUDE.md`, then `CONTEXT.md` at each directory level and stops at the first match it finds — so
this file is first-class there, not a workaround. **Never add an `AGENTS.md` anywhere in this
repo** — one anywhere in the walk-up chain would silently blank this file (and every invariant
above) for any opencode session started at or below it. **Do not run opencode's `/init` here** — it
writes an `AGENTS.md`, which at the root would do exactly that.

| File | Role |
|---|---|
| `opencode.json` | Ollama Cloud provider config (`:cloud`-tagged models, routed to Ollama's datacenter), the `instructions` list, `git push` / `reset --hard` / `clean` gated behind a confirmation prompt |
| `.opencode/ibkr-flow.md` | The operating-protocol delta for opencode — loaded into every session via `instructions`; this file (`CLAUDE.md`) remains authoritative on what the invariants *are* |
| `.opencode/agent/ibkr.md` | Primary agent (`temperature: 0.1`) restating the core invariant, the fence, and the analytics-tier split so a fresh opencode session can't drift from them |
| `.opencode/plugin/session-checks.js` | Mirrors the `PostToolUse` hook below via `tool.execute.after` — same reminder, same non-test-`.py` file match, still advisory only |

**Don't confuse this with the production Ollama backend.** `src/claude/ollama_runner.py`
(`config/settings.yaml → claude.backend: "ollama"`, see `SETUP.md` §14) runs a small **local** model
(`qwen3.5:4b` — Task 10, see `SETUP.md` §14 "Model choice" for the evaluated alternatives; no
`:cloud` tag) as the trading pipeline's own strategist reviewer at runtime —
an entirely different concern from opencode's Ollama Cloud models. Both talk to the same
`ollama serve` daemon on `localhost:11434`, but the local pulled models serve production review
calls; the `:cloud` models in `opencode.json` exist only for interactive coding sessions and require
`ollama signin` separately from anything the trading pipeline uses.

**What does not carry over is enforcement, though there is little to lose.** The `PostToolUse` hook
in `.claude/settings.json` fires after every Write/Edit of a non-test `.py` file and injects a
reminder to check the doc-update trigger table above — it only ever adds context, it cannot block
task completion, in Claude Code either. So opencode's lack of a hook mechanism here costs less than
it would in a repo whose enforcement is a blocking `Stop` hook: `.opencode/plugin/
session-checks.js` reproduces the same reminder, but either way, nothing in either harness can force
the update — run the pytest/ruff/mypy commands in `## Change workflow` and re-check the trigger
table yourself before calling a task done.

opencode loads config once at startup and does not hot-reload it; restart the session after editing
`opencode.json` or any file under `.opencode/`.

## Core invariant — never violate

**The Rules Engine (`src/engine/risk_engine.py`) is the only path to order execution (one exemption: the
wheel's option buy-backs, below), and it is deterministic Python with NO LLM involvement.** Claude reviews
and prioritizes; it must never place, size, or gate an order. A hallucinated or malformed Claude response must be unable to reach
the broker. The risk gate runs twice: once at decision time, once again at order-send time against
a fresh quote.

**What does not pass through it: buying back a wheel short.** A buy-to-close at the profit target, at the loss
line (leveraged ETFs only, after a roll was tried first) or on a tap of a card's close button goes straight to
`src/execution/position_manager.py::close_short_position`, with no Rules Engine check. This is by design: the gate
limits new exposure and a close only reduces it. The two automatic closes run at every autonomy level, during a
`/halt` and in live with no confirm tap, under one switch (`automation.auto_close_enabled`). They are still
deterministic Python: a `LimitOrder` at mid on a qualified contract and a fresh quote, for the open quantity, one
working close per contract, recorded as order and fill rows. No LLM output sends, sizes or prices one (Claude's X1
close proposal waits for a tap). The exemption covers nothing else: a roll is gated, and a capital release, which
uses the same function, passes `validate_release` twice first.

**One narrow exception (operator decisions, 2026-10-20/21 — `docs/superpowers/specs/2026-10-20-market-picture-design.md` §9, decisions 3, 15 and 33):**
Claude may **lower, never raise,** the contract count of an **auto-opened opening CSP**, through
one clamped integer function (`src/engine/regime_limits.py::claude_cut`). It is applied in paper
and **record-only in live** (`claude_cut.apply_live: false`) until the operator has reviewed the
record; a daily circuit breaker stops applying cuts when Claude zeroes most of the day's auto
CSPs, counted by name (distinct underlyings, not strikes: R-6, 2026-12-16). A missing, malformed, out-of-range or Ollama-produced value means the deterministic size.
**It applies only while the `cut` lever's rung (`src/storage/claude_rungs.py`) reads R1** (Mastermind B1,
2026-11-25): at R0 `cut_applies` returns `rung_r0`, the cut is recorded as `claude_cut_unapplied` and the
deterministic size stands. Demotion to R0 is automatic and free (the live startup check without a signed
evidence report or `apply_live`, a breaker for any risk-changing lever, the pre-registered posterior and tail
rules at EOD); promotion needs the P7 gate open, a signed report that meets the pre-registered bars
(`docs/runs/run-2/preregistration-mastermind-b1.md`) and, in live, `apply_live`. The engine never imports the
rung store: the sender reads `applies("cut")` and passes a plain bool.
**The cut's second input (Mastermind B2, 2026-12-02): the Mastermind plan's cap.** `claude_cut` now returns
`min(det, review_cut, plan_cap)`. The cap comes from the Claude-CLI-written plan only (an Ollama, failed or missing plan
is no plan), read through `src/common/plan_view.py` at queue time and again at send time (`src/execution/approval.py`),
and is charged against what the name already opened today. It applies only while **both** the `cut` and the `plan_cap`
rungs read above R0, only to an opening CSP the system auto-opens, only downward, and under the cut's own settings
(`apply_in_paper`, `apply_live`, the daily breaker); a lot may also wait up to `mastermind.pause_minutes` for an
amendment, only where the input applies. **`plan_cap` ships at R0, so the plan's own cap is recorded, never applied;
the plan's stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut`
rung (R1 shipped, paper), so a stance can lower a CSP only through that cut.** The cap's readings are in
`plan_cap_records`. Its promotion bars are `docs/runs/run-2/preregistration-mastermind-b2.md`'s;
no other plan field (a stance on a covered call or a roll, the hedge stance, the put-budget letter, Claude's views) reaches an order. Claude still never places, prices,
gates any other field, or touches a close, a roll or a covered call: its structured roll review can only
**propose** a close or a let-it-assign to a human (X1, a tap-only button on the roll decision card, sent through
the existing close path). Every override is recorded in `sizing_actions` (`scripts/sizing_report.py`) and
reviewed by a human before the live cutover.

**A second written exception: Claude's value verdict (operator decisions 2026-10-28/29 —
`docs/superpowers/specs/2026-10-28-value-swing-book-design.md` §8.2, §18).** On a name that passed
every Python health, earnings-quality, list-entry and data gate, Claude's validated verdict decides
the value book's effective verdict (READY / WATCH / WAIT / NO), bounded by Python's price and timing
gates, and its fair value replaces Python's in the entry ceiling and the margin of safety, and from
Part 5 the size tier and the wheel's value-suggested put ceiling. That fair value is never a number
Claude typed: Claude chooses one of five scenarios Python builds from the company's filed history
(bear to bull, each driver at a fixed quantile of its bound), or X for no scenario; Python
computes each scenario's value (`src/value/claude_valuation.py::build_menu`). **X is not "no
verdict" (operator ruling 2026-11-20):** it names no scenario, so no number moves and the fair
value used is Python's own baseline, but Claude's validated verdict still decides the effective
verdict, bounded by Python's price and timing gates exactly as with a scenario letter. Python's
baseline takes the 5-year median FCF margin as its base for an operating name whose
trailing-twelve-month margin is under half of it while its capex-to-operating-cash-flow ratio is at
least 1.5 times its own 5-year median (a capex-ramp trough, not a deteriorating business and not the
steady state: `rules.valuation.ttm_margin_min_share` and `capex_ramp_min_ratio`, operator rulings
2026-11-19 and 2026-11-20). It is applied in paper and
**record-only in live** (`value.claude.apply_live: false`) until the go-live review has read the
Claude-vs-baseline record; a breaker stops it applying when Claude's READYs run away from the
baseline's or its extreme letters (A or E) pass a set share of the month's calls; an Ollama-produced
verdict, a malformed reply or a verdict that fails validation means Python's baseline (a missing or
out-of-menu letter reads as X: Python's own value, the verdict still applying). Claude never
lifts a name over a gate or the Rules Engine, sets a price, a strike or a size directly, moves a
stop, or causes an automatic sale (an exit only Claude's value would fire waits for a tap).
`value_claude_verdicts` holds each verdict with its letter, the whole menu Python built and the
value used (the chosen scenario's, or Python's own for X; beside Python's own); rows written before
ruleset v5 are labelled `drivers_v1` and read as no opinion. The verdict that decides, and the baseline it replaced, are in
`value_effective`, and the `claude` shadow track measures it (`python -m scripts.value_report`).

**Said outright, because it is a consequence and not a side note:** a Claude-decided effective READY
that Python's gate passes can make the value book *auto-buy* (the autonomy ladder allows it; an X
verdict counts, since it decides on Python's own fair value even though it names no scenario), and an
auto buy short of cash opens a funding request whose capital-release closes of **wheel cash-secured
puts need no tap** (a release inherits its buy's approval, Part 5 ruling 7). So an LLM verdict can,
through two deterministic steps, cause the wheel to close puts. Python gates every step twice
(`value.risk.validate` at decision and send time, `risk_engine.validate_release` at decision and send
time on a fresh quote), the close may never pay more than the entry credit less the required profit,
and Claude selects, sizes, prices and gates nothing in it: with `value.claude.apply_live: false` it
reads as Python's baseline in live, the book idles in live in any case, and `value.book.enabled`
ships `false`.

**A third written exception: HP, Claude's paper put budget (Mastermind B2 Part 2, 2026-12-02 —
`docs/superpowers/specs/2026-11-12-mastermind-design.md` §10.7, D29, H13, H14).** **In paper only,** Claude may
cause an *opening buy* of an index put (an outright or a vertical) on the hedge book's instrument (`hedge.hp.instrument`,
XND shipped). It chooses *when* to spend one fixed unit and *which* letter of a menu Python built, valued and gated
from captured quotes (`src/hedge/hp_menu.py`: at most eight items, lettered A-H in a fixed order, `N` for no buy always
there and the default). The unit is 0.1% of NLV0 (`hedge.hp.unit_pct_nlv0`; NLV0 is the Run 2 boundary's net
liquidation unless `hedge.hp.nlv0_usd` is set). Units accrue from `python -m scripts.hp start --yes`: one that day and
one more every 30 days, at most 3 banked, an accrual over the cap lost. A buy spends one unit; **at most one buy a
session, at most 3 units open at cost, at most 12 buys in any 365 days.** Python sets the contract count from the unit
(the whole contracts one unit buys) and **at send time recomputes it downward only** (`src/hedge/hp.py::contracts_now`),
sends a `LimitOrder` at mid on `qualifyContractsAsync`-ed contracts quoted through `req_fresh_mkt_data`, gates it with
`risk_engine.validate_hedge` at decision time and again at send time on a fresh quote (`executor.execute_hedge`), and
**sells it at 21 days to expiry or fewer** (`hedge.hp.exit_dte`); a sale needs only what the book holds. Claude never
sets a unit, a count, a strike, a price, a tenor or an exit. The letter reaches the hedge package only through
`src/common/plan_view.py::hp_letter`, which returns a letter of the menu the hedge side passes or `N` (another day's or
another menu's letter, a non-CLI or failed row, an unknown letter and an unreadable store all read `N`): an
Ollama-produced, malformed, stale or missing answer is no buy.
**The Rules Engine refuses every `hedge:claude:` order** in live (`hedge_paper_only` and `hedge_claude_live`), without
HP's own context (`hedge_claude_reserved`: the bridge's context can never carry one), **while the P7 gate is shut**
(`hp_gate_shut`: the decision is then recorded `shadow`, when no other HP term refuses it, and the letter is valued in shadow from captured quotes) and
while HP is record-only (`hp_record_only`, which an HP never started also reads); its own terms (`hp_no_unit`,
`hp_spend`, `hp_open_cap`, `hp_pace`, `hp_year_cap`, `hp_roll`, `hp_instrument`, `hp_dte`, `hp_delta`, `hp_quote_wide`,
`hp_vertical_width`, `hp_budget_unmeasured`) stand in for the bridge's windows, budget and stress block, and every common check still binds
(structure, two-sided fresh quotes, max loss, the clash rules, the QQQ route, the delta cap, the halt and the slow
breaker). **HP is exempt from the VIX / VXN stress block in paper only.** HP's puts earn **no headroom** (S10_gross and
U_ew leave the whole hedge book out; only the net display counts them). **HP's breaker** (`hp_record.breaker_reasons`,
checked at HP's first cycle each session) sets it record-only at 6 units lost since the start or the last reset
(realised and marked), or HP's own series (its sent and shadow decisions) 4 units behind the schedule control over any
rolling 6 months, or any breaker halt or the slow breaker; a `reset` opens a new window on the reset day, so the loss
that tripped it does not trip it again; it can only lower HP, and **only `python -m scripts.hp reset --yes` clears it** (`scripts.hp stop` sets it by hand). The cycle idles
in live, and with `hedge.hp.enabled` false (shipped) no menu is built and nothing is sent. Nothing promotes HP to live:
a live opening buy caused by Claude needs its own later ruling (hard line 11). Enforced by
`tests/test_validate_hedge_hp.py`, `tests/test_hp_state.py`, `tests/test_hedge_fence.py` and
`tests/test_mastermind_b2_fence.py`; the record is `python -m scripts.hp_report`. While this decision cannot be real
(the gate shut or HP record-only) the shadow decisions count as virtual buys for the bank, the pace, the 365-day cap
and the open cost, so a letter a real HP could not buy is `refused`, not another shadow; and a buy's chase never goes
past the price at which its contracts cost one unit (`execute_hedge(max_debit=...)`).

**The stock order path (risk envelope Section I, 2026-11-15 — plan Tasks 31, 32, 32a; rulings P10, L5-L7).**
The wheel sends a share order through exactly one module, `src/execution/stock_orders.py`: a `LimitOrder` at the
mid of a fresh quote (`req_fresh_mkt_data`, a `qualifyContractsAsync`-ed contract), gated by
`risk_engine.validate_stock_order` at decision time and **again at send time on that fresh quote**, with its
`orderRef` (`"<source>:<id>"`) written to `orders.order_ref` **before** `placeOrder`. It is deterministic Python; no
LLM output selects, sizes, prices or gates it. **Every repair proposal, trim and de-lever is tap-only at every
autonomy level** (P10) — `validate_stock_order` refuses a repair order that was not tapped (`stock_not_tapped`),
and no auto-queue path builds one. **The one automatic stock path** is the Leveraged Entry
Signal's TQQQ/SOXL share buys and trend-break sells (`src/execution/les.py`), **paper only** (`les_paper_only`
refuses it in live, tapped or not) and behind the `leveraged_entry` switch (ships `record`: `les_record` rows,
nothing sent); each of its orders still goes through `stock_orders.py`, so its envelope check and both gates run.
`tests/test_regime_fence.py` keeps `stock_orders.py` and `les.py` on the deterministic list.

**The `manual:` source (Run 2 foundations Tasks 21-22; rulings R-E1 to R-E3).** The operator's own `/buy` and `/sell`
(Telegram, and the web form `/trades/manual` through the `discretionary_order` / `discretionary_confirm` commands)
are a third source on the same path: `orderRef = "manual:<intent id>"`, one `discretionary_intents` row per request
(it expires in 10 minutes), the same `stock_orders.py` limit order at mid and the same two gates
(`validate_stock_order` refuses a manual order with `discretionary_*` reasons). **It is tap-only at every autonomy
level; over the 5-point discretionary budget (`envelope.discretionary_budget_points`: the S10 points the
manual-origin shares may use) it needs a second tap and a typed reason.** The envelope stays hard inside the
budget: a buy that breaches S10, S20, U_ew or T20 on live IV is refused whatever the operator types. A `/sell`
meets no budget but may sell only the wheel view's shares less 100 per open short call, never a value or LES share.
No LLM output selects, sizes, prices or gates it, and the shares stay in the wheel's count W (the stock-order path writes an
`OrderRow`, so the ledger tags the fills `system`, not `manual`; the `manual:` ref is what `src/storage/share_origin.py` reads
to count them as manual-origin shares; TWS orders stay ungated, as before). `discretionary_orders.py` and `src/storage/discretionary.py`
are on the deterministic list.

**The permanent hard lines (Mastermind spec §3, D10, D22 — the core invariant's second half).** These never move,
at any rung; changing one is a change to the core invariant and needs its own ruling. The written exceptions above
are bounded by them (lines 1, 2, 10 and 11 in particular).

1. **The Rules Engine is the only path to an order**, at decision time and again at send time on a fresh quote
   (one exemption: the wheel's option buy-backs, described under the core invariant above);
   orders are `LimitOrder` at mid on qualified contracts quoted through `req_fresh_mkt_data`
   (`tests/test_eval_skills.py::test_skills_never_reach_the_engine`, `tests/test_hedge_fence.py`).
2. **The channel: Claude never types a number that reaches an order.** It chooses one item of a menu Python built,
   valued and gated; an integer in `0..B` against a Python-computed `B` counts as a menu (`claude_cut`). The value
   book's clamped drivers are the one grandfathered departure, under the second written exception until converted
   (`tests/test_claude_cut.py`, `tests/test_mastermind_b2_fence.py::test_plan_view_returns_only_clamped_ints_enums_and_letters`,
   `tests/test_value_fence.py::test_the_analyst_returns_no_number`).
3. **The envelope is set in fixed terms** (dollars, risk units, % of NLV, contract counts), never as a multiple of a
   Python estimate; a menu may be built relative to Python's baseline, but the envelope that bounds every menu may not
   be (no single test: HP's terms are fixed config keys, `tests/test_hp_state.py::test_the_shipped_config_is_off_and_matches_the_spec_terms`).
4. **Survivability before every grant.** Before a rung is granted Python replays the history with a decider that
   always picks the most aggressive allowed option and computes the analytic worst case (index -10%, single name -40%,
   the gap scenarios); the book must stay inside the operator's drawdown and margin bounds. The harness is built
   (`src/reporting/survivability.py`, `tests/test_survivability.py`) and read by a human; no code refuses a rung on its
   result.
5. **Breakers are deterministic and human-held:** the daily loss leg, the drawdown leg, the slow breaker, the kill
   switch and `LIVE_TRADING` (`tests/test_circuit_breakers.py`). HP's own breaker only lowers HP, and only a human
   reset clears it (`tests/test_hp_state.py`).
6. **Humans only:** `apply_live`, every rung change, the envelope, config, the universe, risk limits and the primary
   metric; Claude never edits its own envelope, metric, breakers or promotion state, and the evaluation machinery never
   feeds a gate, a weight or a size (`tests/test_claude_rungs.py`, `tests/test_mastermind_b1_fence.py`,
   `tests/test_eval_skills.py`, `tests/test_web_fence.py::test_the_api_still_writes_exactly_one_table`).
7. **Fallback is Python's baseline** for an Ollama-produced, malformed, ungrounded, stale or missing output, and
   Ollama never produces a lever value or a plan
   (`tests/test_mastermind_b2_fence.py::test_an_ollama_plan_never_yields_a_cap_or_an_hp_letter`,
   `::test_mastermind_never_calls_ollama`, `::test_claude_cuts_plan_input_ignores_a_non_cli_backend`).
8. **Isolation:** a call that decides has no tools, and untrusted text (news, web) never sits in the context of a
   tool-bearing call that can also decide (`tests/test_claude_cli.py::test_build_cmd_is_slim_by_default` pins the
   headless call's `--tools ""`).
9. **Long options earn no headroom.** Every admission test reads S10_gross, which counts no long option from any
   source (the hedge book, HP's puts, a Track D item, a put bought by hand in TWS); S10_net is display and
   survivability only (`tests/test_hedge_bridge.py::test_the_hedge_book_creates_no_headroom`).
10. **Premium is spent only from fixed-terms budgets the operator sets** (the bridge's and HP's unit); Claude never
    sets a budget, a unit, a contract count, a strike, a price, a tenor or an exit for a bought option, only a menu
    letter or "no buy" (`tests/test_validate_hedge_hp.py::test_one_unit_is_the_most_a_buy_may_spend`,
    `tests/test_hedge_executor.py::test_an_hp_chase_never_sends_a_limit_above_the_unit`).
11. **No live opening buy is caused by Claude.** HP is refused by the Rules Engine under `LIVE_TRADING=true`; going
    live needs its own later ruling (`tests/test_validate_hedge_hp.py::test_hp_is_refused_in_live_whatever_its_context`).
12. **Authority follows compliance (the P7 gate).** While `src/storage/stabilisation.py::gate_open()` reads shut, no
    Claude rung above R0 is granted or promoted and no automatic order path that adds risk leaves `record`; record-only
    work continues and demotion stays free (`tests/test_stabilisation_gate.py`,
    `tests/test_claude_rungs.py::test_promotion_needs_the_gate`,
    `tests/test_envelope_switches.py::test_a_shut_gate_refuses_risk_adding_switches`,
    `tests/test_validate_hedge_hp.py::test_hp_waits_for_the_p7_gate_d29`).

## The fence — the enrichment learning loop may not touch the deterministic layer

`src/claude/eval/` closes a read-only feedback loop around Claude's reviews: an **outcome ledger**
(`ledger.py`, `verdict_ledger`) logs every reviewed candidate's signals, verdict, and the
deterministic baseline; a **reconciler** (`reconcile.py`) back-fills the realized outcome on close;
**assignment auto-detection** (`assignment.py`) catches assignments the reconciler alone would miss;
and **score-vs-outcome analysis** (`score_metrics.py`, N22) buckets `blended_score` (and its
components) against realized win rate/P&L — evidence a human reads to decide, by hand, whether
`scoring_weights.yaml` should change.

**The fence is absolute:** none of this reaches the risk engine, `scoring_weights.yaml`,
`risk_limits.yaml`, or position sizing, all of which remain **human-edited config** — nothing in
`eval/` or `skills/` is importable from, or reachable by, the engine/execution/sizing path. When
extending this area: never let the ledger, the reconciler, or a score-vs-outcome finding feed a
gate, weight, or contract count directly. The guarantee is enforced by
`tests/test_eval_skills.py::test_skills_never_reach_the_engine` (checks for `src.claude.eval`/
`src.claude.skills` imports reaching the engine/execution/strategies path; carries a documented
one-way exception for `src.claude.memory`'s outcome-recording, which execution writes to but never
reads a decision from) — keep it green.

**Mastermind B1 (2026-11-25) extends the same fence with the measurement substrate.** `src/claude/eval/` gains
`valuation.py` (the one fixed valuation shared with `sizing_counterfactual.py`), `episode_stats.py` (pure
pre-registered statistics), `episodes.py` (the EOD run writes `decision_episodes`; it is the table's only writer),
`episode_report.py` (the report a rung's sign-off hashes) and `demotion_sim.py` (human-read). Everything here is
read by a human; the EOD's demotion step is the one consumer, and it can only lower a rung. Nothing on the
trading path reads a `decision_episodes`, `review_outcomes`, `roll_answers`, `roll_reviews`, `x1_proposals` or
claim-audit row to decide anything (`tests/test_mastermind_b1_fence.py`). Keep it green.

**Removed 2026-08-10** (see `STATUS.md` "Removed 2026-08-10"): the skill-proposal loop that used to
draft reasoning playbooks from this labeled history (`src/claude/skills/`, `scripts/propose_skill.py`,
`scripts/skills.py`) and verdict-EV scoring (`src/claude/eval/metrics.py`, `scripts/evaluate_verdicts.py`)
were both deleted — the verdict they measured is deliberately inert in auto mode and needed years of
closed trades to produce a meaningful held-out score. The outcome ledger and reconciler above were
kept; they are cheap and still useful. There is no promotion mechanism to gate anymore — everything
`eval/` produces is read by a human, never auto-applied. The web reads two of those human-facing reports,
both display only: `GET /pnl/system` (the score-vs-outcome report) and `GET /pnl/sizing` (web overhaul
Part 3, over `src/claude/eval/sizing_counterfactual.py::summarize`, recomputing nothing).

## Analytics tiers — which signals may influence ranking

`src/analytics/` is split into two tiers, and the split is load-bearing:

- **Deterministic tier** — `iv.py`, `technicals.py`, `fundamentals.py`, `liquidity.py`,
  `realized_vol.py`, `black_scholes.py`, `price_data.py`, `fair_value.py`. These may feed
  `engine/`, the strategy screens, and position sizing.
- **Enrichment tier** — `sentiment.py`, `sector_context.py`, `market_conditions.py` (the macro
  backdrop). These reach the Telegram cards and the reasoning prompt **only**. They must never be
  imported by `engine/`, `execution/`, or `strategies/`.

The same enrichment-tier rule extends outside `src/analytics/`: `src/claude/news_context.py`
(builds the strategist prompt's `=== NEWS ===` block) and `src/claude/ollama_tools.py` (the
bounded tool-calling research turn the local Ollama reviewer may run before judging — Task 11),
plus their keyless data-layer backend `src/data/google_news_backend.py`, reach the prompt and the
local reviewer only — never `engine/`, `execution/`, or `strategies/`. Enforced by
`tests/test_eval_skills.py::test_news_and_tool_research_never_reach_the_deterministic_layer`.
The market-picture modules follow the same rule: `src/claude/picture_context.py` and
`dossier_context.py`, the news-side `src/news/dossier.py` and the neutral renderers
`src/common/picture_text.py` and `dossier_text.py` (which import only `src.common.schemas`) reach
prompts, cards and the web page only, never `engine/`, `execution/` or `strategies/`; they are
covered by `tests/test_regime_fence.py` and `tests/test_news_fence.py`.
`src/spreads_ai/` is enrichment too (on `tests/test_eval_skills.py`'s list): it reads the
deterministic and enrichment analytics and `news.db`, and its only output is a menu letter
that the spreads service validates and re-gates.

**The fact layer (Mastermind B1, 2026-11-25) has one tier per module.** It is the read-only prompt context of
the two reviews (the candidate review and the roll review): *reporting tier* (read-only, like the rest of
`src/reporting/`): `book_facts.py`, `event_facts.py`, `name_facts.py`, `track_record.py` and `run_record.py`;
*deterministic tier* (on `tests/test_regime_fence.py`'s list): `src/analytics/market_state.py`; *neutral
shapes* (standard library, `src.common.fact_types` only): `src/common/fact_types.py` and `grounding.py`;
*enrichment tier* (on `tests/test_eval_skills.py`'s list): `src/claude/fact_context.py`, which renders the blocks
into the prompts and nothing else. The rules: the fact layer imports nothing from the reasoning layer, the
trading path (`engine/`, `execution/`, `strategies/`) imports none of it, every block carries its time and
source, a stale block shows no fact, and a number or id Claude writes that no shown fact carries is removed
before a card is built. **A trap:** `tests/test_web_fence.py::test_reporting_never_imports_the_enrichment_loop`
is a substring check, so no file under `src/reporting/` may contain the dotted name of the reasoning-layer
package, not even in a docstring (write "the reasoning layer"). Enforced by
`tests/test_mastermind_b1_fence.py`, `tests/test_web_fence.py` and `tests/test_regime_fence.py`; a change to any
module in `fact_context.CONTEXT_MODULES` is a new measurement window.

**The Mastermind (B2, 2026-12) is enrichment with its own database.** `src/mastermind/` (the post-close brief, the 08:45 check,
amendments; an intraday amendment only on a day with a brief) is on `tests/test_eval_skills.py`'s enrichment list and keeps its own state only in `data/mastermind.db` (its own `MastermindBase`;
only `src/mastermind/` constructs its rows). **The one write outside that file** is the fundamentals-cache refresh: `src.analytics.fundamentals.get_fundamental_stats`, which B1's event facts and `check.py::next_earnings` call, upserts a stale `FundamentalCacheRow` in the trading database, the same cache write the reviews' own context builders make. It imports nothing from the trading path, the other books, the hedge package, the
notifier, the ledger, the API or the broker (`ib_async`), and from the reasoning layer only `src.claude.cli` and
`src.claude.fact_context`; its own trading-database reads go through one module, `src/mastermind/trading_read.py` (`mode=ro`, plain
SQL); the B1 fact builders it calls read the trading database through the storage session and write nothing. Nothing outside it imports it, and it never calls Ollama (`scripts/run_mastermind.py` is a one-shot process, no IBKR
connection, no clientId). **The trading path reads the plan through exactly one window, `src/common/plan_view.py`** (`mode=ro`,
plain SQL, imports only `src.common.config`; deterministic tier, on `tests/test_regime_fence.py`'s list; it returns only
clamped integers, enums and letters, for today's ET date, from CLI-written rows that did not fail), as the sender and the
send-time pass of `approval.py` do. **Everyone else reads `src/common/brief_view.py`** (the same pattern, enrichment-side:
the episode recorder, the API, the reports, `src/claude/plan_context.py`), which `engine/`, `execution/`, `strategies/` and the
hedge package never name. `src/claude/plan_context.py` (the reviewer's `=== PLAN ===` block and the plan-blind holdout) is
enrichment tier: prompt text only, labelled as a language model's prose, and in `fact_context.CONTEXT_MODULES` (an edit
to it opens a new B1 window). `plan_cap` ships at R0, so the plan's own cap is recorded, never applied; the plan's
stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut` rung (R1
shipped, paper), so a stance can lower a CSP only through that cut. The two trading-side stores, `src/storage/plan_caps.py`
(the availability log, `plan_cap_records`) and `src/storage/mastermind_triggers.py` (the intraday triggers), are deterministic
tier and may not import the Mastermind. Nothing on the trading path reads a plan item, a brief or a view to decide anything
but the cap above and, in paper, HP's letter (the third written exception, read through `plan_view.hp_letter`), and the scan, the monitor and the notifier only **write** the review records
(`review_outcomes.record`). Enforced by `tests/test_mastermind_b2_fence.py`, `tests/test_mastermind_b1_fence.py`,
`tests/test_regime_fence.py` and `tests/test_eval_skills.py`. A change to the brief's prompt file, the configured model or effort, or the fact blocks (the context version, which also covers `plan_context.py`) is a new
measurement window for `plan_cap` (pre-registration section 12).

The trap: `analytics/fair_value.py` produces the ideal-price zone, and its output reaches the
deterministic layer through **two different fields of the same `IdealZone`, doing two different
jobs** — keep them straight:

- **`min_credit` gates.** Since D2 (remediation Task 5), `risk_engine.validate_candidates` rejects
  any candidate whose `premium` falls below `cand.ideal.min_credit` — Black-Scholes fair value at
  *realised* vol (HV30) plus `ideal_zone.min_credit_edge_pct` — with the reason
  `premium_below_fair_value`, under `income.require_vrp_edge` (ships `true`). The CSP and CC
  generators run the same check themselves so the operator sees the reason on the card. **Rolls
  are scoped out of this gate** (with the ROC and annualized-yield floors, and the IV-rank / IV/RV
  entry floors): a roll books `roc_pct = 0.0` and a breach roll pays under the new strike's fair
  value by design, so the gate rejected every one of them at the approval-queue re-gate. A roll's
  economics are the `roll:` block of `config/settings.yaml` (`RollCfg`, 2026-10-11 roll redesign),
  which the Rules Engine enforces itself (`roll_net_below_floor`, `roll_strike_worse`,
  `roll_contracts_mismatch`, `roll_debit_not_allowed`, `roll_limit_reached`, `roll_extension_cap`)
  and the roll executor re-checks at send time; its `ideal` stays populated for the card but never
  rejects. The roll *decision* (roll / assign / let called away / close / hold) is deterministic
  Python in `strategies/roll_policy.py` — no LLM output reaches it. A missing zone is data-unavailable and never rejects.
  A name-level bottoming signal lot is also scoped out of this floor (`regime_limits.vrp_waiver`: a
  CSP above its ladder zone while a bottom is forming, identified at send time by the tag frozen on
  the card, never when the regime limits are off), because it carries its own guards (the delta 0.25
  cap and one lot per name per 3 sessions).
  **Two more exemptions, paper only: the premium trial and the robust-RV lane.**
  *The premium trial* (operator ruling 2026-12-08; `premium_trial:` in `risk_limits.yaml`; `src/engine/premium_trial.py`):
  a put the sizer built as a trial lot (`TradeCandidate.premium_trial`, `contracts`) whose **only** reasons are
  `premium_below_fair_value` and/or `iv_rv_below_minimum`, and whose quoted spread is at most
  `premium_trial.max_spread_pct`, may pass, at most `max_new_per_day` new lots an ET day and
  `max_open_collateral_pct` of net liquidation open. It is off while `income.vrp_lane.mode` is set `on`.
  *The robust-RV lane* (operator rulings 2026-12-22; `income.vrp_lane:` in `risk_limits.yaml`;
  `src/engine/vrp_lane.py`, `src/storage/vrp_lane.py`; pre-registered in `docs/runs/run-2/preregistration-vrp-lane.md`):
  an opening put on a lane name (`names`, delta at most `delta_max`; `names_low_delta`, at most `delta_max_low` and at least `delta_min_low`
  plus the R2 edge margin: for these names only, `delta_out_of_range` is also set aside when the delta sits in that band, because the
  ordinary band starts above their cap, review I-3, operator ruling 2026-12-23; at send time the plain band
  `[delta_min_low, delta_max_low]` applies) of at most `contracts`
  (shipped 1) whose **only** reasons are `premium_below_fair_value`, `iv_rv_below_minimum` and/or
  `iv_rank_below_minimum` may pass when
  its premium is at least `min_credit_ratio` of Black-Scholes fair value at RV* (the median of HV20, HV60 and HV120;
  fewer than 121 bars refuses), IV/RV* is at least `min_iv_rv_ratio`, its IV rank at least `min_iv_rank`, the regime
  at most `regime_max` and its spread at most `max_spread_pct`; at most `max_new_per_day` new lots an ET day,
  `max_per_name_open` per name, `max_lot_collateral_pct` a lot and `max_open_collateral_pct` of net liquidation open.
  It ships `mode: record` (it records what it would have opened in `sizing_actions`, kind `vrp_lane_record`, and opens
  nothing; in `record` it changes no order, and a lot the premium trial takes is the trial's, never a lane lot), opens
  nothing while the P7 gate is shut (hard line 12), and a loss of `kill_loss_pct_nlv` of net liquidation (realised,
  with an assigned put valued at its expiry close, plus marked) or a negative mean after `kill_min_lots` closed lots
  sets it record-only until `python -m scripts.vrp_lane reset --yes` (hard lines 5 and 6). An unreadable or
  mistyped kill record or lane block counts as the lane off.
  Both: deterministic Python with no LLM output in any term, every cap in fixed terms (hard line 3), counted from the
  orders table and the broker's positions at decision time and again at send time; an unreadable record waives
  nothing; a leveraged ETF, a roll and a covered call are never one; off in live. Neither displaces an ordinary put on
  a name, and Claude's cut still applies to both. No other lot is exempt and every other gate still applies.
- **`zone_fit` only ranks, and still ships at `0.0`.** The separate `fair_value.zone_fit_score`
  hook blends into `technical_score` under the `zone_fit` weight in `scoring_weights.yaml`, which
  is `0.0` for both strategies — strike placement changes no ranking until a human raises it.

Both put `fair_value.py` firmly on the deterministic side — so it may read technicals, IV,
fundamentals, and Black-Scholes and nothing else. **That constraint matters more now than it did
when the zone was display-only:** a sentiment or macro term added to `fair_value.py` would no longer
merely reorder candidates, it would move `min_credit` and let news tone and crowd sentiment
**reject a trade outright**. Enforced by
`tests/test_eval_skills.py::test_fair_value_stays_in_the_deterministic_tier` and
`::test_macro_never_reaches_the_engine` — keep both green.

`fair_value.py` still has no reject path of its own: it computes and returns numbers, and the Rules
Engine is what refuses the order. The Rules Engine remains the sole path to an order.

**The community scan (2026-12) is enrichment and report only.** `src/community/` (the weekly screen for names
worth adding, `scripts/run_community.py`, `SETUP.md` §24) writes a report and files under `community.output_dir`
and nothing else: it reads the trading database only `mode=ro`, cannot write a config file (so it never edits the
universe), is imported by nothing but its own command, and Claude is shown only tickers, counts and figures, never
post or page text. It reads only sources that allow a script: **never add a source by imitating a browser, driving a
signed-in session or getting round a block.** Enforced by `tests/test_community_fence.py`.

### Regime sizing — a deterministic module family

The market regime, the scale-in ladder, the bottoming signal and the regime limits are
**deterministic tier**: `src/analytics/{regime,support_levels,scale_in,bottoming,seasonality,breakout,breadth,leveraged_entry,market_state}.py`,
`src/regime/`, `src/storage/regime_state.py`, `src/storage/les_state.py`, `src/storage/claude_rungs.py` (Claude's rungs, Mastermind B1: the engine reads one only as a plain bool), `src/data/breadth_backend.py` and
`src/engine/regime_limits.py`. They may feed the
sizer, the gate and sizing, and **none of them may import enrichment**: `src.claude`, `src.news`,
`src.spreads_ai`, `src.analytics.market_conditions`, `src.analytics.sentiment` or
`src.analytics.sector_context`. The news process reads the regime record only through
`src.storage.regime_state.load_regime_state` (and `regime_suspended`), and never writes it: the
trading process is the only writer. Enforced by `tests/test_regime_fence.py` — keep it green.

**The risk envelope joins the family (plan 2026-11-14-risk-envelope.md Tasks 11-13, 30-32a, 16 and 33-37).** Also
on `tests/test_regime_fence.py`'s deterministic list, so also barred from every enrichment module:
`src/analytics/shock.py` and `shock_inputs.py` (the pure scenario engine and its inputs — betas, stored IV, the
`BookLine` builder), `src/common/envelope_types.py`, `src/engine/envelope.py` (the glide and the measurement
record) with `src/storage/envelope_state.py`, `src/engine/repair.py` with `src/storage/repair_proposals.py`,
`src/execution/stock_orders.py` and `les.py`, every `src/hedge/` module and `src/common/hedge_view.py`. The
envelope's data-gated switches (`src/storage/envelope_switches.py`; in live every switch reads its default) are
read by the gate and set only by `python -m scripts.envelope switch` and the EOD run applying a replay's result
file, never by the engine. **The P7 stabilisation gate (Run 2 foundations Task 18; hard line 12's mechanism, the
line's own text waits for Plan B):** while `src/storage/stabilisation.py::gate_open()` reads shut, `set_switch`
(and so `apply_reports`) refuses a risk-adding value (`GATED_SWITCH_VALUES`: `leveraged_entry`, `leveraged_sleeve`,
`spreads_paper` and `index_1x` set `on`); every limit switch and every `off` / `record` value is exempt. The gate is
pure (`src/engine/stabilisation.py`), computed and stored once a session by the EOD run from the envelope's glide,
the mandate state and the gate canaries, and reads shut in live, with no boundary marked, or on a stale or
unreadable row. **Gross
(S10_gross) and U_ew skip every `book="hedge"` line** (H1, H10) — `shock_inputs.hedge_lines` hands the hedge book's
open legs back as lines for the **net** measures only, `shock.py` leaves them out of the gross sums — so the hedge
earns no headroom credit. A new envelope module must be added to that list.

**Run 2 foundations (plan 2026-11-19-run-2-foundations.md Tasks 1-22) adds Plan A's modules to the same list**,
so none of them may import enrichment either: `src/storage/run_boundary.py`, `share_origin.py` (the neutral
read-only share-origin reader that the reporting tier and the discretionary budget both read), `stabilisation.py`,
`activation.py`, `process_starts.py`, `escalation.py` and `discretionary.py`; `src/common/scoreboard_types.py`;
`src/engine/canaries.py` and `src/engine/stabilisation.py`; `src/execution/position_audit.py` and
`discretionary_orders.py`. The canaries, the gate, the activation ledger and the position alarm only measure, store
and alert: none sizes, prices or places an order. The P5 (b) escalation adds one Rules Engine reason,
`escalation_csp_stop`, paper only. `tests/test_regime_fence.py` holds the list; a new Plan A module goes on it.

### The third, read-only tier — `src/reporting/`

`src/reporting/` is downstream of everything and upstream of nothing. It holds the **paired
realised-P&L accounting rule** (`legs.py` — `fill_economics` and `classify_outcome`, **moved
verbatim** out of `src/claude/eval/reconcile.py` in P3-P4 M4 Task 4.1 so the reconciler and the
reporting layer share one implementation; `reconcile.py` imports them from there) plus the
read-only P&L builders over the trading DB (`pnl.py` — legs, campaigns, summary, equity curve).
It also holds `trade_ledger.py` — the whole-account trade-ledger builder (orders → FIFO trades →
outcomes/rolls/orphans, stock lots and wheel-adjusted cost basis, ticker roll-ups, FX, and the
USD portfolio summary; docs/superpowers/plans/2026-10-05-trade-ledger.md, Tasks 1-12). It is
read-only, like `pnl.py` — same no-writes rule, same tier. Web overhaul Part 1 added two more
read-only builders under the same rules:

- `account_value.py` — the Home hero's account-value series (EOD journal closes plus intraday
  portfolio snapshots; unknown is `None`, never `0`) and `month_start_value`;
- `pay.py` — `build_month_pay`, the month's pay stub from the same `PnlLeg` list plus plain
  `SpreadPayInput` values the API reads from `data/spreads.db` (it never imports `src.spreads`);
  its target is an `IncomeTarget` (a fixed amount, a percent of the account, or a percent of an
  amount the operator names), display only;
- `day.py` (web Home follow-ups, 2026-10-15) — the day's executed trades (`build_day_trades`:
  opened, closed, rolled, each with the reason, worked out from stored fills, the close reason and
  the roll policy's decision log, never generated; Claude's stored review or view passes through
  labelled `source: claude`), a month's daily realised P&L (`build_month_calendar`) and one
  contract's opening and closing cards (`build_position_story`). Same `PnlLeg` list and plain
  `SpreadDayInput` values, same no-writes rule, and it imports nothing from `src.claude`.

The risk envelope added three more under the same rules (plan 2026-11-14-risk-envelope.md Sections H and J):

- `replay.py` (Tasks 26-29a) — the shared plumbing of the replays and the survivability harness: `mode=ro` SQL
  readers over a copy of the trading database, `strike_for_delta`, `worst_drawdown`, and the writers of one
  `EnvelopeReportResult` file plus a text report under `data/envelope_reports/` (the only files it writes; no
  database row; an unreadable series is `passed=None`, never a PASS). `envelope_switches.apply_reports` consumes
  the result file; the replay never sets a switch itself;
- `survivability.py` (Task 26) — the analytic worst case and the two replayed paths; it imports `src.engine.envelope`
  (`max_contracts_under`) and `src.analytics.shock`, which this tier may read (the fence stops the trading path
  importing the tier, not the tier reading the engine);
- `hedge.py` (Task 37) — the bridge hedge's record (premium, cover ratio per down leg, execution against mid,
  rolling R²) and the review record, read through `src/common/hedge_view.py`; it imports no `src.hedge`
  (`tests/test_hedge_fence.py::test_the_reporting_side_never_imports_the_hedge_package`).

Run 2 foundations (Task 13) added `scoreboard.py` under the same rules: the R6 scoreboard (the account's USD
series, its time-weighted return and drawdown against the 50/50 SPY/QQQ, the mandate state, the P&L by book with
every "system" figure excluding `manual`, the `[M]` put-write diagnostic). The EOD run stores only its daily
mandate state, through `src/storage/stabilisation.py`; the trading path never imports the scoreboard. Two more
read-only builders sit beside it under the same rules (Tasks 24 and 28): `universe_review.py` (the universe review
report behind `scripts/universe_report.py`: IV/RV, betas, correlation with the book, liquidity, the wheel's record,
flags; a human reads it and edits `universe.yaml` by hand) and `free_streams.py` (the read-only scoring of the
spreads day plans and the news verdicts, behind `scripts/score_spreads_plans.py` and `scripts/score_news_verdicts.py`,
pre-registered in `docs/runs/run-2/preregistration-free-streams.md`). Neither feeds a gate, a weight or a size.
`put_day.py` (2026-12-08) counts the day's recorded put verdicts into the daily "why no puts" message the EOD run
posts to the puts thread; it reads the Mastermind's text only as a string its caller passes in.

The tier reads the whole book, including enrichment-side tables, which is why it stays on the
read side of the tier line exactly as `src/api/` and `src/research/` do:

- `src/reporting/` imports nothing from `src.claude`;
- `src/engine/`, `src/execution/` and `src/strategies/` may never import `src.reporting`.

Both asserted in `tests/test_web_fence.py` — `test_reporting_never_writes_anything` already
covers `trade_ledger.py` (it globs every file under `src/reporting/`), since the builder has no
`session.add`/`session.merge`/`session.delete`/`session.commit` call of its own. The one
inversion the fence allows: `src/claude/eval/reconcile.py` imports the neutral read-only
accounting module — the fence stops `eval/` reaching the **engine**, not `eval/` importing a
read-only module.

### The `src/ledger/` fence — the only writer of the broker-truth ledger tables

`src/ledger/` (`contracts.py`, `activity_csv.py`, `flex.py`, `live.py`, `ingest.py`,
`annotations.py`, `sheets_mirror.py`, `state.py`) is the **only** writer of the six
`broker_*`/ledger tables (`BrokerExecutionRow`, `BrokerCashEventRow`, `BrokerCorporateActionRow`,
`FxRateRow`, `LedgerImportRunRow`, `TradeAnnotationRow`) — every execution/CSV/Flex/live feed
normalises to a `ParsedStatement` and lands through `src/ledger/ingest.py::ingest`, never through
a second writer. The same fence applies here as everywhere else in the reporting tier: nothing
in `src/ledger/` is imported by `engine/`, `execution/`, or `strategies/`, and `src/ledger/`
imports nothing from `src.claude`, directly or at import time: `live.py` imports `src.execution.reconciliation`'s `_req_executions_bounded` lazily, inside its own wrapper, because a module-level import loaded `src.execution` and, through it, `src.claude.memory` into every process that attaches the ledger's commission hook, the spreads service included. Only the RTH sweep, which runs only inside `approval_service`, reaches it. `src/ledger/live.py` is the one place `ib_async` objects
(`Fill`/`Execution`/`CommissionReport`) are converted to the ledger's own `ParsedExecution`
schema — never passed across a module boundary raw, and never elsewhere in the ledger code.
Since the value book (Part 5, spec §9.2) every execution also carries the broker's `orderRef`
(`ParsedExecution.order_ref`, the `broker_executions.order_ref` column; the live and Flex feeds fill
it, and `ingest.py` backfills it onto an existing row), and `ingest.py` tags a `value:`-prefixed ref `book="value"` — the tag
`src/storage/wheel_shares.py` excludes when it computes the wheel's own share count.
Enforced by `tests/test_web_fence.py::test_the_trading_path_never_imports_the_ledger` (grepping
engine/execution/strategies for `src.ledger`/`trade_ledger`), `::test_the_ledger_never_imports_the_enrichment_layer`
and `::test_only_the_ledger_package_writes_the_ledger_tables` (only `src/ledger/` constructs the
six writer rows) — keep them green. The web `/ledger/*` pages are read-only over `GET /ledger/*`;
their two edits (annotations, corporate-action reviewed) and the CSV upload are intents drained by
`approval_service`, like every other web write.

### The spreads fence — `src/spreads/` is a second system, not a wheel module

`src/spreads/` (docs/superpowers/plans/2026-10-07-daily-credit-spreads.md) trades daily SPY
credit spreads in the **same IBKR account and Gateway** as the wheel, with its own process
(`scripts/run_spreads.py`, clientId 30), its own SQLite file (`data/spreads.db`, its own
`SpreadsBase`), its own config (the operator's private `config/spreads.yaml`; the repo commits
`config/examples/spreads.yaml`) and its own Telegram thread. The rules:

- **Book = underlying.** `config/spreads.yaml → book_underlyings` (SPY, SPX, XSP) must never appear in
  `config/universe.yaml` — `Config._spreads_isolated` refuses the overlap at load. Positions
  carry no order tag and IBKR nets same-contract positions across clientIds, so the underlying
  is the only sound separator; order ids are unique per clientId only and are never used.
- **The wheel learns about the spreads book only through `src/common/books.py`.** Three places:
  `get_positions()` drops spreads contracts by default (only `scripts/healthcheck.py` passes
  `include_spreads=True`), the rules engine rejects `reserved_for_spreads_book`, and ledger
  ingest tags `book="spreads"`. The web universe override refuses those underlyings too (`422`
  at both routes, refused in the drain, dropped by the composer), and the wheel's fill recovery
  requires the underlying to match even on an order-id match. No module outside `src/spreads/`
  imports `src.spreads`.
- **The breakers read the spreads book through a second, read-only window: `src/common/spreads_view.py`**
  (risk envelope Task 6; `mode=ro`, plain SQL, the `value_view` pattern, imports nothing from `src.spreads`).
  The wheel's daily loss leg (`src/execution/circuit_breakers.py`) adds the spreads book's P&L from it.
  It is the one module outside `src/api/` and `src/spreads/` that opens `data/spreads.db`, asserted by
  `tests/test_web_fence.py::test_outside_the_api_and_the_book_only_spreads_view_opens_the_spreads_file`. The
  hedge book has the same kind of window, `src/common/hedge_view.py` (see the hedge fence; its rule is
  `tests/test_hedge_fence.py::test_hedge_view_is_read_only_plain_sql_and_imports_only_config`).
- **`src/spreads/risk.py::validate` is the spreads system's only gate** — deterministic, no LLM,
  run at decision time and again at send time on fresh quotes. Its caps are **risk in shares of net liquidation**
  (risk envelope Task 4; `config/spreads.yaml → risk.*_pct_of_nlv`: one spread's max loss, all open risk, the day's
  loss, and a month stop that only `python -m scripts.spreads_reset_month` clears), read from the service's own
  account stream at every entry check (`starting_capital_usd` sizes nothing). The core invariant holds
  unchanged: nothing an LLM produces reaches a spreads order (the package imports nothing from
  `src.claude`). The entry trigger (`src/spreads/tape.py`) is deterministic too; it only decides
  *when* the chain is fetched and *which side* is offered to the gate, never a size.
- **Claude picks from the menu, never beyond it (`src/spreads_ai/`, 2026-10-12 spec).** With
  `spreads.ai.enabled`, the service builds a menu (one strike inside the baseline pick, the
  pick, up to two further out), gates and sizes every item with `risk.validate`, and hands it to
  a plug-in `Picker` that returns a letter or `skip`. The service maps the letter back to its
  own candidate (anything else → the baseline item), re-quotes it and re-runs `risk.validate`
  before the executor; Claude never sets a strike, a size, a price or an exit. A simulated
  `baseline` book always takes the deterministic pick beside it. `src/spreads/` imports nothing
  from `src.claude`, `src.news` or `src.spreads_ai`; `scripts/run_spreads.py` is the only module
  that imports `src.spreads_ai`; `src/spreads_ai/` imports nothing from `src.spreads`, the trading
  path, `src.notify`, `src.ledger` or `src.storage`, and reaches Claude only through
  `src.claude.cli` (which imports nothing from `src/`). Enforced by `tests/test_spreads_fence.py`.
- **The web API reads `data/spreads.db` only through `src/api/spreads_db.py`** (SQLite `mode=ro`,
  plain SQL; `GET /spreads/positions`, `GET /spreads/picks`, `GET /spreads/orders` and `GET /pnl/month`), never by importing `src.spreads`;
  asserted by `tests/test_web_fence.py::test_only_spreads_db_opens_the_spreads_file_in_the_api`.
- `src/spreads/` imports nothing from `src.claude`, `src.engine`, `src.execution`,
  `src.strategies`, `src.orchestrator`, `src.monitor`, `src.notify`, `src.reporting`, `src.api`,
  `src.research`; only `src/spreads/service.py` may import `src.ledger` / `src.storage`.
- At most `max_market_data_lines` (30) open lines; with spreads enabled,
  `market_data.chain_batch_size + max_market_data_lines + reserved_monitor_lines ≤
  market_data.max_concurrent_lines` is enforced at load. `req_fresh_mkt_data` only;
  `LimitOrder` only.
- In paper mode the broker is the truth for what a close may send: never close more than the
  broker holds, never send a second close while one is working (see `service.py`).
- `run()` idles when `LIVE_TRADING=true` — shadow/paper only until a separate live plan exists.

Enforced by `tests/test_spreads_fence.py` (imports parsed with `ast`, so `from src import
engine`, relative imports and `importlib` count, plus a `sys.modules` check that the spreads
process loads no wheel layer even transitively), `tests/test_wheel_spreads_isolation.py` and
`tests/test_spreads_config.py` — keep them green.

### The news fence — `src/news/` is enrichment with its own database

`src/news/` (docs/superpowers/specs/2026-10-09-news-thread-design.md §10) runs as its own process
(`scripts/run_news.py`, **no IBKR connection, no clientId**), with its own SQLite file
(`data/news.db`, its own `NewsBase`), its own config (private `config/news.yaml`; the repo commits
`config/examples/news.yaml` and the reference playbook `config/news_playbook.yaml`) and its own
Telegram thread (`TELEGRAM_THREAD_NEWS`). It explains news; it never trades. The rules:

1. `src/engine/`, `src/execution/`, `src/strategies/` and `src/spreads/` never import `src.news`.
   `src/spreads_ai/` (enrichment) may read `news.db` through `src.news.store.readonly` + `queries`;
   `src/spreads/` itself may not.
2. `src/news/` imports nothing from `src.engine`, `src.execution`, `src.strategies`, `src.spreads`,
   `src.orchestrator` or `src.notify.approval_service`. Reading the deterministic analytics tier
   (technicals, IV, realized vol, price data, sector context, market conditions) is allowed —
   enrichment may read deterministic, never the reverse.
3. Only `src/news/` constructs `NewsBase` rows: `data/news.db` has one writer package.
4. `src/analytics/sentiment.py` reads only the deterministic `news_items` columns
   (`det_sentiment`, `published_at`, `fetched_at`, `tickers`, `cluster_id`, `title`) through
   `src.news.store.readonly` — never `news_posts`, never an `Explanation`. **No LLM output reaches
   `ScoreCard.sentiment_score`, the risk engine or sizing** (spec D3, permanent). FinBERT is
   allowed because it is deterministic classification, not generation. Exception: the same narrow
   reduce-only cut above, since the market picture (news-derived) informs it.
5. `src.news` is on `tests/test_eval_skills.py`'s enrichment list.
6. `src/api/` reaches `news.db` only through `src/api/news_db.py`'s read-only engine and the
   Session-parameterised `src/news/store/queries.py`; it never imports `src.news.store.session`.
   The API still writes exactly one table (`app_commands`).
7. The only `src.news` module `src/notify/` may import is `src.news.briefs` (the `/news` command
   and the `news_brief` drain handler) — import it as `import src.news.briefs as briefs`, since an
   `ast` walk records `from src.news import briefs` as `src.news`. No LLM, ingest or publish code
   loads into `approval_service`.

Every number on a news card comes from deterministic code (the fact sheet, the playbook, the
measured reaction); the LLM only writes the explanation, which `src/news/grounding.py` checks
against those numbers before it posts. Enforced by `tests/test_news_fence.py`
(`test_trading_path_never_imports_news`, `test_news_never_imports_the_trading_path`,
`test_only_src_news_constructs_news_rows`, `test_notify_imports_only_the_brief_queue`,
`test_api_never_imports_the_rw_engine`, `test_api_process_never_loads_the_rw_engine`,
`test_sentiment_reads_only_deterministic_news_columns`, `test_brief_queue_stays_light`),
`tests/test_eval_skills.py::test_news_and_tool_research_never_reach_the_deterministic_layer` and
`tests/test_web_fence.py` — keep them green.

### The value fence — `src/value/` is deterministic and its own database

`src/value/` (docs/superpowers/specs/2026-10-28-value-swing-book-design.md) scores companies for
the value book. It is **deterministic tier**:

- It imports nothing from `src.claude`, `src.news`, `src.value_ai`, `src.spreads*`, `src.notify`,
  `src.api`, `src.engine`, `src.execution`, `src.strategies`, `src.orchestrator`, `src.monitor`,
  `src.ledger`, `src.reporting` or the enrichment analytics, and from `src.research` only
  `src.research.ingest.concepts` and `src.research.schemas`.
- Nothing on the trading path (engine, execution, strategies, orchestrator, monitor, notify) and
  nothing in spreads, news or claude imports `src.value`.
- Its scorecard modules are pure (no I/O): Part 6's API may import `src.value.scorecard` and
  `src.value.schemas` and nothing else from `src.value`.
- **One allowance for the risk envelope (plan Task 20, code fact C8).** The value book's buys are measured by the
  shock engine, so `src/value/stage3.py` — and only it — may import `src.analytics.shock`,
  `src.analytics.shock_inputs`, `src.storage.envelope_state`, `src.storage.envelope_switches` and
  `src.ibkr.live_iv`, **lazily inside its functions** (importing `src.value` still loads none of them), and the pure
  gate `src/value/risk.py` reads only the plain `src.common.envelope_types`. Never `src.engine`: the wheel's gate
  and its envelope stay out of the value package. Asserted by
  `tests/test_value_fence.py::test_stage3_may_import_the_shock_engine` and `::test_value_still_imports_no_engine`.
- Inputs come from the neutral read-only `src/common/value_inputs.py` (plain shapes in
  `value_types.py`), which imports no enrichment and no `src.value`. The research worker owns
  every SEC and price fetch; `src/value/` opens no SEC client.
- Only `src/value/` constructs `data/value.db` rows (`ValueBase`); `scripts/` is scanned too, and the
  dry-run script logs its run through `src.value.store.record_run`.
- The value process (`scripts/run_value.py`, Part 2) holds no IBKR connection of its own through
  Part 4 and, from Part 5, none at import: it hands `src/value/` earnings dates from `news.db` and
  yfinance market facts as plain data (`scripts/value_feed.py`), so `src/value/` never imports
  `src.news` or `src.data`. It is the only module that imports `src.value_ai` (Part 4), it is never
  imported itself, and importing `src/value/` with its feed loads no wheel layer, no Claude and no
  `ib_async` (a `sys.modules` test). From Part 5 the RTH cycle connects as clientId 31 for the
  length of one cycle and disconnects (`src/value/stage3.py`, the one module that imports
  `src.ibkr`, `src.storage.wheel_shares` and `src.storage.system_settings`, all lazily inside its
  functions; `src/value/executor.py` imports `src.ibkr.market_data` lazily likewise). Besides those,
  `src/value/` may read `src.common.books` (the attribution rule) and nothing else of the wheel.
- **`src/value_ai/` (Part 4) is enrichment** (on `tests/test_eval_skills.py`'s list): Claude as the
  analyst. It reaches Claude only through `src.claude.cli` (slim, from `value.claude.workdir`,
  outside the repo), reads `news.db` only through `src.news.store.readonly` and `queries`, and
  imports nothing from `src.value`, the trading path, `src.notify`, `src.ledger`, `src.storage` or
  `src.research`. It returns plain data (`src/common/value_ai_types.py`, pydantic only): a menu
  letter and a verdict enum per list, no number (`tests/test_value_fence.py::test_the_analyst_returns_no_number`
  keeps `ListCall` free of a numeric field and `src/value_ai/` from naming `Drivers`); the letter X
  names no scenario and its verdict applies on Python's own fair value (operator ruling 2026-11-20); `src/value/`
  builds the scenario menu it chooses from (`MenuView`), computes, grounds (`grounding.py`) and
  stores it, and reads its reads' cost and priority itself (`claude_reads.py`). Importing the analyst loads `src.claude.cli` alone from the
  reasoning layer (a `sys.modules` test).
- The exit engine (`src/value/exits.py`) is pure; every exit that would send reads Python's fair
  value (the half-sale target alone reads the effective one), and an exit only Claude's value would
  fire is a tap proposal (spec §7, revision 3). That covers `full`'s peak signal and its 2 x ATR
  tightening, which key off a close at or above Python's value. The static fair-value thesis rule
  (value below 90% of the price, price under the 50-day average) fires only on a session that
  re-marked fair value from a new filing. An exit-logic change after the first live row needs a
  `value_rules` bump even though the code is outside the hash.
- Held and shadow names that leave the universe stay fresh through a plain file, not an import:
  the value process writes `data/value_keep_fresh.json` (`src/common/value_keep_fresh.py`, stdlib
  only) after each night and the research sweep reads it. They are scored under `held:<universe>`
  and never open a new entry.
- Re-evaluation (Part 3, spec §7.1) is Python's: `src/value/residuals.py` and `reevaluate.py` are
  pure, and only a Major move (a shock, `full` only) or a Major 8-K item changes a plan. News volume
  and earnings dates arrive as plain data from `scripts/value_feed.py` and only ever open a
  re-evaluation. The EDGAR filing list and the going-concern read are research-worker jobs
  (`src/research/ingest/submissions.py`, `going_concern.py`); `src/value/` reads their table only
  through `src/common/value_inputs.py`.
- Parts 1–4 place, size and gate nothing: every shadow row is hypothetical. Claude's verdict (the
  second written exception under the core invariant) decides the effective verdict, the `claude`
  shadow track and `value_effective`: with a scenario letter on that scenario's value, with X on
  Python's own (operator ruling 2026-11-20).
- **Part 5 (Stage 3, paper only) trades.** Its gate is `src/value/risk.py::validate` (pure,
  deterministic, no model call, run at decision time and again at send time on a fresh quote); its
  orders go only through `src/value/executor.py` on clientId 31 (`LimitOrder` at mid,
  `qualifyContractsAsync`, `req_fresh_mkt_data`, `orderRef = "value:<id>"` written before
  `placeOrder`); `src/value/stage3.py` imports ib_async and `src.ibkr` inside its functions only, so
  importing `src.value` loads neither; the book idles when `LIVE_TRADING=true`. A sale only Claude's
  number would make always waits for a tap.
- **The wheel learns of the value book only through `src/common/value_view.py`** (value.db opened
  `mode=ro` with plain SQL; imports only `src.common.config`) and `src/common/books.py`
  (`attribute`, `value_sell_cap`, `value_exposure`); its own share count W comes from the ledger
  (`src/storage/wheel_shares.py`), never broker minus value. Nothing on the trading path imports
  `src.value`. While `value.book.enabled` is false these are inert and the wheel is unchanged, with
  one exact exception: if value.db exists but cannot be read, `wheel_view` still checks stock against
  the ledger's W, but only for the names in `data/value_keep_fresh.json` (the value process's held
  and shadow names; a missing file means the book never ran: none; an unreadable file, or the book
  being on, means every name); `value_exposure()` and `wheel_view` are off in live, where a paper
  value.db never feeds a gate. `capital_release` and `validate_release` refuse in live
  (`release_not_paper`).
- **Three more books are told apart by `orderRef` prefix, beside `value:` (risk envelope Tasks 32a and 33).**
  `src/common/books.py` holds the prefixes (`VALUE_ORDER_PREFIX`, `LES_ORDER_PREFIX = "les:"`,
  `HEDGE_ORDER_PREFIX = "hedge:"`) and `src/ledger/ingest.py` tags the execution: `les:<id>` becomes `book="les"` (the
  Leveraged Entry Signal's TQQQ/SOXL shares), `hedge:<id>` becomes `book="hedge"` (or an index underlying only the
  hedge trades, XND). `src/storage/wheel_shares.py` leaves `value`, `spreads`, `les` and `hedge` executions out of W,
  so **LES shares sit outside the wheel's count W, its covered calls and its trims** — `books.les_exposure()` reads
  them from the ledger and the envelope counts them at their leverage; a stock sell never takes one
  (`validate_stock_order`). A new book is a new prefix here and a new exclusion there, never an inference from the
  broker's position.
- **Capital release (revision 4, 2026-10-30)**: the value book holds no cash back; an approved buy
  short of cash opens a funding request, and the trading process (`src/execution/
  capital_release.py`, every intraday cycle) closes the fewest wheel cash-secured puts at breakeven
  or better, each gated by `risk_engine.validate_release` twice and sent through
  `position_manager.close_short_position` (`CloseReason.CAPITAL_RELEASE`). Deterministic; no LLM
  output selects, sizes, prices or gates a release; it inherits its buy's approval.
- **Part 6 (Telegram, the web, the book's surfaces) allowances and limits.**
  - The six `value_*` command kinds (`src.common.value_commands.VALUE_KINDS`, standard library only)
    are enqueued by the API and by `approval_service` (`vbook:` buttons) and drained only by the value
    process (`src/value/commands.py`); `command_drain` skips them. `scripts/run_value.py` imports
    `src.common.value_commands`, `src.value.commands` and, lazily inside `_drain_commands()` only,
    `src.storage.app_commands` and `src.storage.db`, so it still loads no wheel layer at import.
  - `approval_service` imports `src.common.value_commands` and `src.common.value_view`, never
    `src.value`. `src/common/value_view.py` gains the standard library's `json` and imports
    `src.common.value_commands` and `src.common.value_text` (pure) beside `src.common.config`.
  - `src/claude/value_context.py` (enrichment, on `tests/test_eval_skills.py`'s list) reaches the book
    only through `src.common.value_view` and `src.common.value_text`; nothing else under `src/claude/`
    imports them, and none imports `src.value`. The VALUE NOTE is prompt text that can at most lower a
    CSP's contract count through `claude_cut`.
  - **The API imports from `src.value` only `scorecard` and `schemas`**
    (`tests/test_value_fence.py::test_the_api_imports_only_scorecard_and_schemas_from_value`), reads
    value.db only through `src/api/value_db.py` (`mode=ro`,
    `test_only_value_db_opens_the_value_file_in_the_api`) and writes no value row: its one write is a
    `value_snapshot` / `value_*` command through `src.api.commands`. `src/common/value_freshness.py`
    (standard library only) holds the freshness key and the `value_rules` hash both sides share.

Enforced by `tests/test_value_fence.py` — keep it green.

### The hedge fence — `src/hedge/` is deterministic, its own book, paper only

`src/hedge/` (docs/superpowers/plans/2026-11-14-risk-envelope.md Tasks 16 and 33-37; spec §3.10) is the
index-hedge package: the quote capture (`menu.py`, `capture.py`), the book's store (`store.py`), the size rule
(`sizing.py`), the gate's inputs (`context.py`), the executor (`executor.py`), the Python-run bridge
(`manager.py`) and, since Mastermind B2 Part 2, HP, Claude's paper put budget (`hp.py` the cycle, `hp_menu.py` the menu,
`hp_record.py` the record and breaker; the third written exception above). The rules, enforced by
`tests/test_hedge_fence.py` and `tests/test_regime_fence.py`:

- **Placement.** `validate_hedge` lives in the Rules Engine (`src/engine/risk_engine.py`) and is the only gate in
  front of a hedge order: pure, deterministic, no LLM, run at decision time and again at send time on a fresh quote.
  The bridge runs inside the trading process (`approval_service`'s intraday loop, after the capital release) on
  its own clientId, **32** (`ibkr.client_ids.hedge`), connected for one hedge cycle and disconnected. Orders are
  `LimitOrder` at mid built only by `src/execution/order_builder.py` (`build_hedge_order`, a BAG from
  `build_hedge_combo` for a vertical, chased within the approved debit x 1.05), every leg `qualifyContractsAsync`-ed,
  quotes through `req_fresh_mkt_data` only, `placeOrder` only in `executor.py`. Python sizes, prices, selects and
  gates everything; **no LLM output reaches any of it** but HP's menu letter, which only chooses an item Python built
  (the third written exception). HP's cycle (`hp.run_hp_cycle`) runs after the bridge's, on the same clientId 32.
- **Paper only.** `validate_hedge` refuses every `hedge:` order in live (`hedge_paper_only`) and the manager idles
  in live (`Config.is_live`). The bridge starts only when `envelope_enforce` reads `on` and the `hedge_instrument`
  switch is set; it ends at the glide's end and posts a review record whose default is off.
- **Refs and the book.** Every hedge order carries `orderRef = "hedge:<id>"`, written to `hedge_orders` before
  `placeOrder`; the ledger tags it `book="hedge"` (by the ref, or by an index underlying only the hedge trades,
  XND). `hedge:claude:<id>` is **HP's** (Mastermind §10.7; the third written exception): `hedge_id` starts `hp`, the
  order is gated by `validate_hedge` under HP's own context only (`hedge_claude_reserved` without it, so the bridge
  can never send one), refused in live (`hedge_claude_live`) and while the P7 gate is shut (`hp_gate_shut`).
  **The hedge package reads Claude's letter only through `src/common/plan_view.py`** (`hp_letter`, and
  `hp_amended_since` for the amendment window), which returns a letter of the menu the hedge side passes or `N`;
  `src.mastermind` never imports `src.hedge` and the reverse
  (`tests/test_mastermind_b2_fence.py::test_the_hedge_package_and_the_mastermind_never_import_each_other`). HP's rows
  (`hedge_hp_menus`, `hedge_hp_decisions`) are among the tables only `src/hedge/` constructs.
- **Isolation.** The hedge book has its own tables (`hedge_programme`, `hedge_orders`, `hedge_fills`, `hedge_marks`,
  `hedge_quotes`): **only `src/hedge/` constructs them**, and the wheel's `orders` / `fills` never hold a hedge row.
  `reconcile_external_closes` skips an execution whose ref starts `hedge:`. `get_positions()` drops hedge contracts
  (XND by underlying, QQQ by `conId`); `wheel_shares` and the trade ledger leave `book="hedge"` out. XND may never
  be a universe or spreads-book name (`Config._hedge_isolated`); on the QQQ route the Rules Engine refuses a wheel
  QQQ opening while a QQQ hedge is open and the hedge while another book holds a QQQ share or short
  (`hedge_qqq_route`), and a contract one book holds is refused to the other (`hedge_contract_clash`). A QQQ
  hedge is closed by T-2 sessions with a lapse instruction if that fails: no exercise into shares.
- **No headroom credit (H1, H10).** S10_gross, U_ew and every admission test leave the whole hedge book out (a
  vertical's short leg too); only the net display measures count it. The breakers' daily leg reads the hedge's P&L
  **net** through `src/common/hedge_view.py`.
- **Everyone else's window** is `src/common/hedge_view.py` (`mode=ro`, plain SQL, imports only `src.common.config`
  and the standard library), as `spreads_view.py` is for spreads; `src/reporting/hedge.py` (read-only, imports no
  `src.hedge`) reports the record and `scripts/hedge_report.py` prints and posts it.
- **Imports.** It is **deterministic tier**: `src/hedge/` imports nothing from `src.claude`, `src.news`,
  `src.spreads*`, `src.value*` or the sentiment, sector and market-conditions analytics, even transitively (a
  `sys.modules` probe); `src.spreads`, `src.value` and the reasoning layer never import `src.hedge`.

## Reference documentation

- **`ib_async_documentation.md`** (root) is the **official ib_async documentation** for this
  project. Treat it as the source of truth for the IBKR API surface — connection patterns,
  `reqMktData`/`reqHistoricalData`/`reqSecDefOptParams`, contract objects (`Stock`, `Option`),
  order types, and event handling. Consult it before guessing IBKR API signatures.
- The library is `ib_async` (the maintained successor to `ib_insync`). Import as
  `from ib_async import ...`. Do **not** add the legacy `ib_insync` package.

## Architecture (see ARCHITECTURE.md for the full walkthrough)

```
orchestrator → market data (ibkr/) → analytics → strategies → decision engine
            → RULES ENGINE (gate) → Claude review (enrich) → Telegram approval
            → execution (re-validate vs rules + live quote) → IBKR
```

- Modules communicate **only** through the Pydantic schemas in `src/common/schemas.py`. Do not
  pass raw `ib_async` objects across module boundaries — convert to schemas first.
- **SQLite (via SQLAlchemy) is the integration backbone**: every pipeline stage persists, so runs
  are resumable/inspectable and Telegram/dashboard read one source of truth.
- Intraday monitoring is **event-driven** (ib_async events), not the batch pipeline.

## Conventions

- Python ≥ 3.12. Config in `config/*.yaml`; **secrets only in `.env`** (gitignored) — never log or
  commit them. `settings.yaml`, `risk_limits.yaml`, `scoring_weights.yaml`, `universe.yaml`,
  `spreads.yaml`, `news.yaml` and `value.yaml` are the operator's **private, git-ignored** copies; the repo commits
  a template of each in `config/examples/<name>.yaml` (`news_playbook.yaml` is committed reference
  data, not private).
  Never `git add` a private config file or anything holding an account number; tests read the
  examples (`IBKR_CONFIG_USE_EXAMPLES=1` in `tests/conftest.py`).
- **Tests never read or write the checkout's live `data/`.** The autouse
  `tests/conftest.py::_isolate_checkout_data` gives each test its own folder: a fresh copy of the
  trading database with the schema, and every other default store and data file pointed into it.
  A new store, a new `data/` setting or a new module that names `data/` needs a redirect there and
  an entry in `tests/test_store_isolation.py`, which fails until it has both.
- All tunables (deltas, DTE, IV thresholds, weights, concentration limits) live in
  `config/risk_limits.yaml` and `config/scoring_weights.yaml`. Change behavior there, not in code.
- One **clientId per process** (`config/settings.yaml → ibkr.client_ids`): the spreads service 30, the value
  book's Stage 3 cycle 31 and the bridge hedge **32** (`ibkr.client_ids.hedge`). The trading_skills MCP
  (20) and dashboard (21) use their own. Never reuse an id across concurrent processes: `IBKRCfg` refuses at load
  any `client_ids` map in which two names share an id (`src/common/config.py::_unique_client_ids`), so a private
  `settings.yaml` that reuses one fails to start.
- Money/quantities are explicit; option premiums are **per share** (×100 for contract value).
- Type-hint everything; keep modules small and single-purpose matching the `src/` layout.
- **analytics/strategies/engine never call `yfinance.*` directly; they go through `src/data/`**
  (Phase 2 provider abstraction). The factories in `src/data/factory.py` read
  `config/settings.yaml → data.*` to pick the active backend and cache it process-wide. A
  future FMP/Polygon swap is a config change, not a rewrite of every analytics module. IBKR is
  *not* a provider — it's the broker + execution path (`src/ibkr/`) and stays untouched (the
  IBKR greeks fallback in `src/ibkr/market_data.py` still calls `yfinance` directly, by design).
  The `src/backtest/` harness is also out of scope — it's an offline tool, not the live
  pipeline.

## Safety

- **Paper first.** Live trading is gated behind `LIVE_TRADING=true` in `.env` AND the live port.
  The connection manager prints a loud mode banner — keep it.
- Use `LimitOrder` at mid, never `MarketOrder`, for option entries.
- `qualifyContracts` every option contract before sending an order.
- **Never call `ib.reqMktData` directly — use `src.ibkr.market_data.req_fresh_mkt_data`.** ib_async
  keeps one `Ticker` per contract per connection and `cancelMktData` doesn't clear it, so a plain
  re-subscription hands back the previous subscription's bid/ask/greeks and every "quote ready?"
  poll passes instantly on stale data (2026-09-30: every approved order failed the send-time re-gate).
- Respect the market-data line limit (~100): batch option-chain requests and cancel between
  batches (`config/settings.yaml → market_data`).
- **No bare IBKR await.** Qualify and account requests go through `src/ibkr/contracts.py`'s `qualify_one_async` / `bounded` (or an `asyncio.wait_for`): ib_async's `RequestTimeout` does not cover the `*Async` calls, and a `None` result must take the path that sends nothing (`tests/test_bounded_ibkr.py`).

## Commands

```bash
python -m scripts.healthcheck        # connect + read account/positions
python -m pytest                     # tests (IBKR is mocked; no TWS needed)
ruff check . && ruff format .        # lint + format
mypy src                             # type check
```

Requires TWS or IB Gateway running with the API enabled (paper port 7497 by default) for anything
that touches IBKR. Tests do not require it.

## Change workflow

The build is feature-complete; there are no remaining phases. For any change:

1. **Verify** — run the full quality gate before declaring completion:
   ```bash
   python -m pytest -q    # all tests must pass
   ruff check .           # no lint issues
   mypy src               # no type errors
   ```
2. **Add/adjust tests** for the behaviour you changed — the suite is the safety net, since the system
   is paper-only and IBKR is mocked.
3. **Update docs** per the mandatory doc-update table above. If you build, defer, or change the status
   of a feature/limitation, reflect it in **`STATUS.md`**.
4. **Executing a plan** under `docs/superpowers/plans/`: keep the plan's **Progress log** current
   without being asked. After each task, tick its step checkboxes and update its row: status,
   commits, gate result, date, and every ruling (any deviation from the task text, and why). Commit
   that with the task. A plan with no Progress log gets one under its title. A new session resumes
   from that log and `git log`, never from memory. The `.superpowers/sdd/` ledger is git-ignored
   scratch, not the record.

## The web layer and the trading database

The API reads the trading database read-only and writes exactly one table, `app_commands`,
through `src/api/commands.py`. No other module may import `get_command_engine`. Enforced by
`tests/test_web_fence.py`.

`approvals.decided_by` records who decided an approval (the system, the web or Telegram) for the
console only: nothing in `src/engine/`, `src/strategies/` or `src/execution/` reads it, and
`tests/test_approval_decided_by.py::test_the_trading_path_never_reads_who_decided` keeps it that
way.

Every web action is an intent drained by `approval_service`, **except the value book's kinds
(`src/common/value_commands.VALUE_KINDS`), which the value process drains (spec §9.7):
`approval_service` only forwards a Telegram tap as the same intent and its drain never reads them**,
never a direct mutation from the API
process: the drain's approve/reject handlers call `_process_button` unchanged, never reimplement
it, and the Rules Engine remains the only path to an order — the web layer can propose (approve,
promote, roll_request, universe edits) but cannot gate or size anything itself.

Universe overrides (P2 M7, `src/common/universe.py::effective_universe()`) cover `would_own` and
`watchlist` only. `sectors` stays file-only — `config/universe.yaml` — precisely so the risk
engine's concentration limits stay unreachable from the web, at every layer (API `422`, the
schema's `Literal` type, and the composer's byte-identical passthrough for every other key).

P3 and P4 (portfolio, P&L, and `GET /pnl/system`'s read behind the `src/claude/eval/` fence)
added no write beyond the `refresh` command (Task 1.4) — the API still writes exactly one table
(`tests/test_web_fence.py::test_the_api_still_writes_exactly_one_table`, P3-P4 M6 Task 6.3). Part 3 of the web
overhaul (`GET /pnl/sizing`, `GET /ledger/executions`, `GET /spreads/orders`, the order `sizing` and fill
contract fields) adds no write either: `GET /ledger/executions` only reads the ledger tables, and nothing in
`src/ledger/` changes.

## How Claude is invoked in production (not the API)

`src/claude/runner.py` shells out to `claude -p "<prompt>" --output-format json`, passing context
(top candidates + portfolio summary + a specific question) and parsing a structured `ClaudeReview`
back. The call is **slim** (`claude.slim_context`, via `src/claude/cli.py::build_cmd`) and runs from
`claude.workdir`, **outside this repo**: `claude` walks up from its cwd and would load this file, the
skill list and the MCP tools into every call (~40K tokens around a 0.5K-10K prompt — 2026-10-15). Never
point `claude.workdir` or a spreads workdir inside the repo, and add a new headless caller through
`cli.build_cmd`/`runner._build_cmd`, not a second command. Models are per call kind
(`claude.review_model` etc.); `python -m scripts.claude_usage` shows where the tokens go. If the CLI is unavailable or output is unparseable, the pipeline **falls back** to shipping
the deterministic Rules-Engine-approved list — Claude is enrichment, never a dependency.
