# Floorplan Map of This System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax. One agent does every task, in order, and starts no other agent.

**Goal:** An interactive map of this repo in `floorplan/`, made with [haydenschmitty/floorplan](https://github.com/haydenschmitty/floorplan) 0.11.0, where every part, file and web request has a true, plain-English name and description.

**Architecture:** Floorplan's own scripts scan the code, match the web console's requests to the API, check the result and build one self-contained page. The agent writes only the words and the structure: `architecture.json`, `descriptions/*.json` and `recent-work.json`. No application code changes.

**Tech Stack:** Node 24 (Floorplan has no dependencies), run from a verified clone. Nothing is installed.

**Spec:** the operator's request of 2026-12-30 ("I want to create a floorplan of this system"), the design below, and the tool's own `skills/floorplan/SKILL.md`.

## Progress log

| Task | Status | Result | Date | Rulings |
|---|---|---|---|---|
| Design check | done | the structure below was built in scratch: 824 files, 0 unassigned, every flow step connected | 2026-12-30 | Tests are left off the map (706 files; they import everything and bury the real links) |
| 1 Structure | done | scan 1,585 code files, no PROBLEMS; build 824 files, 0 unassigned, 84 routes, only the 8 accepted warnings, no plain-language warning; git status unchanged, no CLAUDE.local.md | 2026-12-30 | The Rulebook is described as the gate for every new trade, not "the only way to an order": profit-target and loss-limit buy-backs go through position_manager with no rule check (by design), and spreads and value book have their own gates. `claude.reviews` says "Claude or a local model": the shipped settings use the local model |
| 2 Describe the trading core | done | all wheel, books, claude, records and base worksheets filled, one at a time; 306 of 824 files described, no JSON errors on build | 2026-12-30 | none |
| 3 Describe the rest | done | all 55 worksheets filled; build shows 824/824 files and 84/84 requests, 71/71 parts, no review entries, only the 8 accepted warnings | 2026-12-30 | none |
| 4 Truth check | done | check script exits 0 (979 names, 1013 texts). Checked against code: 40 strongest claims (18 corrected), 40 more (9), the other 52 strong claims (15), 30 random others (3, one of them style). A lighter pass of the trading-core and web-action texts against each file's opening notes (3 more). 48 descriptions corrected in all, plus one file note and one tour line | 2026-12-30 | Added checks beyond the two batches of 40 because the correction rate stayed high. `project.summary` is exempt from the 200-character line in the script: Task 1 step 3 allows 1-3 sentences |
| 5 Recent work, page check, report | done | recent work: 2 tasks, 10 cards, no missing refs. Health: 1 important, 1 worth fixing (both read, neither dismissed). Map served at http://127.0.0.1:4378. Browser: top board has 9 parts and 8 outside services, Options wheel 8 parts, the Rulebook file card has name and description, Screens lists all 19 console pages, the three flows play through (7, 8 and 4 steps), no console errors after a reload. Final build 824/824 files, 84/84 requests, 8 accepted warnings; git status unchanged, no CLAUDE.local.md | 2026-12-30 | The map tool draws 6 web-request lines that do not exist (it matched local-model addresses, and one chat command in a code comment, to web routes) and cannot remove them: each now carries a "Not a real link" note through `edges` in architecture.json. The browser tool can only save inside the repo, so its files went to the git-ignored `.playwright-mcp/` and were moved to the scratchpad afterwards. The one console error seen came from my test script clicking a hidden button, not from a user action. Three wording fixes: "Special put lane rules" (was "Second premium trial"), "every new wheel trade" on the Rulebook part, "web data server" (was "main server") |
| Controller review | done | Random 36 descriptions and all of `src/engine`, `src/execution`, `src/hedge` and `src/claude` read; the strongest claims checked in the code, none wrong. Page draws, no console errors | 2026-12-30 | `web/app/api/**` and `web/lib/requestGuard.ts` moved from `web.kit` to a new part, `api.relay` "Relay from the console": the false links to the relay had put the Web console on the far right among the outside services |

## Global Constraints

- **Write only inside `floorplan/`, the scratchpad and this plan file.** `floorplan/` ignores itself in git. No application code, config, README or CLAUDE.md edit.
- **Never write `CLAUDE.local.md`** (no `--claude-md`), never add an `AGENTS.md`, never install the plugin, never publish the map (`--artifact`, `--export`) or put it online.
- `$S` is `skills/floorplan` inside a clone of the tool at commit `94f81b4` (0.11.0). Before first use, `node tools/checksums.mjs --check .` in the clone must say all files are identical.
- Every Floorplan script except `open.mjs` runs with `FLOORPLAN_UNATTENDED=1 FLOORPLAN_AGENT=claude`, from the repo root.
- **Never open** `.env`, `config/*.yaml` (use `config/examples/*.yaml`), `data/`, `logs/`, `reports/` or `research_notes/`. No account number, balance, position or dollar figure goes in any text.
- Never run anything in this repo's own `scripts/`, and never import `scripts.run_*`: that starts live services. No pytest: this is the live checkout and no code changes.
- Audience is `everyone`: follow `references/writing-descriptions.md`. Descriptions are one sentence, verb first, ideally under 140 characters, never over 200.
- The live trading system shares this Claude quota. If the time passes 21:00 Singapore, finish the current worksheet, build, and stop with a report.
- No push. One commit at the end, of this plan file only: `git add` it, then `git commit -m "docs(plan): floorplan map" -- <this file>`.

## Review Focus

1. **A description repeats an old claim from the docs instead of the code.** `ARCHITECTURE.md` still says "No order is ever placed without your explicit approval"; the autonomy ladder can open trades by itself. Checked in Task 4, step 2.
2. **A part that ships switched off is described as running.** Checked against the table in "Facts that must be right" in Task 4, step 3.
3. **Private figures or identifiers leak into the text.** Checked by the script in Task 4, step 1.
4. **The map touches git or the project.** `git status --short` before and after must differ only by this plan file. Checked in Tasks 1 and 5.
5. **The page builds but does not draw.** Checked in a real browser in Task 5.

## The structure (verified; use it exactly)

Top level: `project.name` "IBKR Options Income System"; `entrypoints` `scripts/start.py`, `scripts/run_approval_service.py`, `src/api/main.py`, `web/app/page.tsx`; `audience` `everyone`; `ignore` `tests/**` `Archive/**` `.opencode/**` `**/__init__.py` `web/**/*.test.{ts,tsx}` `web/lib/test-*.{ts,tsx}` `web/*.{ts,mjs}`. A dotted id's `parent` is the id without its last part.

| id | label | kind | paths |
|---|---|---|---|
| `web` | Web console | ui | `web/**` |
| `web.frame` | Menu and frame | feature | `web/components/{shell,nav,search}/**` `web/features/search/**` `web/app/{layout,providers,error,not-found}.tsx` `web/app/globals.css` |
| `web.home` | Home | feature | `web/{features,components}/home/**` `web/app/page.tsx` |
| `web.portfolio` | Portfolio and positions | feature | `web/features/{portfolio,position}/**` `web/components/portfolio/**` `web/app/{portfolio,positions}/**` |
| `web.trades` | Trade approvals | feature | `web/features/{trade,trades}/**` `web/components/{options,checks}/**` `web/app/trades/**` |
| `web.activity` | Activity and results | feature | `web/features/activity/**` `web/components/pnl/**` `web/app/activity/**` |
| `web.ledger` | Trade ledger screens | feature | `web/components/ledger/**` `web/app/ledger/**` |
| `web.research` | Research and watchlists | feature | `web/features/{research,universe,community}/**` `web/components/universe/**` `web/app/research/**` |
| `web.stock` | Stock pages | feature | `web/features/{stock,stock-value}/**` `web/components/{stock,value}/**` `web/app/stock/**` |
| `web.news` | News and market | feature | `web/features/{news,market}/**` `web/components/news/**` `web/app/news/**` |
| `web.more` | Claude and how it works | feature | `web/features/{claude-context,explain,more}/**` `web/app/{more,explain}/**` |
| `web.kit` | Shared building blocks | library | `web/components/ui/**` `web/lib/**` `web/app/api/**` |
| `api` | Web data server | service | `src/api/**` |
| `api.requests` | Requests it answers | feature | `src/api/routers/**` |
| `api.shapes` | Answer formats | library | `src/api/models/**` |
| `api.readers` | Record readers and sign-in | data | `src/api/*.py` |
| `wheel` | Options wheel | service | none (holds its children) |
| `wheel.scan` | Scan and daily routine | feature | `src/orchestrator/**` |
| `wheel.analysis` | Analyst bench | feature | `src/analytics/**` |
| `wheel.regime` | Market regime | feature | `src/regime/**` |
| `wheel.ideas` | Trade ideas | feature | `src/strategies/**` |
| `wheel.rules` | Rulebook | feature | `src/engine/**` |
| `wheel.orders` | Placing orders | feature | `src/execution/**` |
| `wheel.watch` | Intraday watch | worker | `src/monitor/**` |
| `wheel.telegram` | Telegram assistant | feature | `src/notify/**` |
| `books` | Separate trading books | service | none (holds its children) |
| `books.spreads` | Daily credit spreads | service | `src/spreads/**` `src/spreads_ai/**` |
| `books.value` | Value book | service | `src/value/**` |
| `books.value.scoring` | Scoring companies | feature | `src/value/{backtest,claude_valuation,funnel,gates,metrics,rank,ranked,ruleset,schemas,scorecard,scores,timing,valuation}.py` |
| `books.value.claude` | Claude as value analyst | feature | `src/value_ai/**` `src/value/{claude_reads,claude_verdicts,effective,grounding,kill_triggers}.py` |
| `books.value.trading` | Buying and selling | feature | `src/value/{book,executor,exits,live,reevaluate,residuals,risk,shadow,sizing,stage3}.py` |
| `books.hedge` | Index hedge | feature | `src/hedge/**` |
| `claude` | Claude's reasoning | feature | none (holds its children) |
| `claude.reviews` | Trade reviews | feature | `src/claude/**` |
| `claude.scorecard` | Checking Claude's record | feature | `src/claude/eval/**` |
| `claude.mastermind` | Mastermind daily plan | worker | `src/mastermind/**` |
| `news` | News and research | worker | none (holds its children) |
| `news.thread` | News thread | worker | `src/news/**` |
| `news.thread.gather` | Gathering the news | feature | `src/news/store/**` `src/news/{aliases,collectors,earnings,facts,ingest,links,reaction,stories,tagging,tape,text,touches}.py` |
| `news.thread.explain` | Explaining the news | feature | `src/news/{brief_builder,dossier,explain,grounding,llm,noise_check,picture,playbook,prompts,triage}.py` |
| `news.thread.post` | Posting the news | feature | `src/news/{alerts,briefs,charts,digests,followup,posting,publish,quiet,render,triggers}.py` |
| `news.research` | Company research | worker | `src/research/**` |
| `news.research.ingest` | Company data intake | worker | `src/research/ingest/**` |
| `news.research.summary` | Company summaries | feature | `src/research/summary/**` |
| `news.research.checks` | Company health checks | feature | `src/research/checks/**` |
| `news.community` | Weekly candidate scan | worker | `src/community/**` |
| `records` | Records and reports | data | none (holds its children) |
| `records.store` | Trading records | data | `src/storage/**` |
| `records.store.trades` | Orders and positions | data | `src/storage/{app_commands,approvals,buy_candidates,campaigns,discretionary,orders,portfolio_snapshots,positions,repair_proposals,risk_verdicts,roll_chains,scan_state,share_origin,wheel_shares}.py` |
| `records.store.switches` | Switches and safety states | data | `src/storage/{activation,claude_rungs,envelope_state,envelope_switches,escalation,hp_state,les_state,premium_trial,process_starts,regime_state,run_boundary,slow_breaker,stabilisation,system_settings,universe_overrides,vrp_lane}.py` |
| `records.store.claude` | Claude's answers on file | data | `src/storage/{claim_audits,mastermind_triggers,plan_caps,review_outcomes,roll_answers,roll_reviews,x1_proposals}.py` |
| `records.ledger` | Trade ledger intake | data | `src/ledger/**` |
| `records.reports` | Profit and risk reports | feature | `src/reporting/**` |
| `base` | Shared foundations | library | none (holds its children) |
| `base.broker` | Broker connection | library | `src/ibkr/**` |
| `base.feeds` | Market data sources | library | `src/data/**` |
| `base.common` | Common rules and settings | library | `src/common/**`; `exclude`: `src/common/{benchmark_view,books,brief_view,hedge_view,plan_view,spreads_view,value_inputs,value_view}.py` |
| `base.windows` | Read-only windows | library | `src/common/{benchmark_view,books,brief_view,hedge_view,plan_view,spreads_view,value_inputs,value_view}.py` |
| `ops` | Running the system | script | `scripts/**` |
| `ops.start` | Starting and watching | infra | `src/ops/**` `scripts/ibc/**` `scripts/{activation,autonomy,healthcheck,launchd,run_api,run_approval_service,run_community,run_eod,run_mastermind,run_monitor,run_news,run_research_worker,run_spreads,run_value,start,value_feed,watchdog}.py` |
| `ops.reports` | Reports and reviews | script | `scripts/*_report.py` `scripts/{campaigns,claim_audit,claude_usage,evaluate_scores,mastermind_issues,news_probe,review_eval,score_news_verdicts,score_spreads_plans,spreads_costs}.py` |
| `ops.replays` | Replays and backtests | script | `src/backtest/**` `scripts/{backtest,backtest_candidate,cc_floor_replay,envelope_harness,envelope_rules_backtest,export_week_fixture,les_replay,replay_week,roll_backtest,sleeve_replay,slow_breaker_replay,spreads_backtest,value_backtest,value_dry_run}.py` |
| `ops.tools` | Switches and data loading | script | `scripts/{backfill_iv,backfill_prices,breadth,claude_rungs,envelope,hp,ledger_flex_pull,ledger_import,reconcile_outcomes,record_episodes,run_boundary,spreads_combo_check,spreads_reset_month,spreads_resolve,value_book,value_claude,value_universe_snapshot,vrp_lane}.py` |

Outside services (`kind` `external`):

| id | label | packages | hosts |
|---|---|---|---|
| `ibkr` | Interactive Brokers | `pypi:ib_async` | `*.interactivebrokers.com` |
| `claudeai` | Claude | - | `api.anthropic.com` |
| `othermodels` | Backup AI models | - | `api.openai.com` |
| `telegram` | Telegram | `pypi:telegram` | `api.telegram.org` `t.me` |
| `db` | Databases on this Mac | `pypi:sqlalchemy` | - |
| `marketdata` | Market and news sources | `pypi:yfinance` `pypi:praw` `pypi:curl_cffi` | `finnhub.io` `news.google.com` `api.nasdaq.com` `www.nasdaqtrader.com` `en.wikipedia.org` `mastodon.social` `*.reddit.com` `bsky.social` `www.elitetrader.com` |
| `sec` | SEC company filings | - | `*.sec.gov` |
| `sheets` | Google Sheets | `pypi:gspread` | - |

Edges the scan cannot see:

| from | to | kind | label |
|---|---|---|---|
| `web/app/api/[...path]/route.ts` | `src/api/main.py` | http | every screen's request |
| `src/api/commands.py` | `src/notify/command_drain.py` | queue | web actions |
| `src/api/commands.py` | `src/value/commands.py` | queue | value book actions |
| `src/claude/cli.py` | `claudeai` | call | claude -p |
| `src/claude/runner.py` | `claudeai` | call | claude -p |
| `src/claude/ollama_runner.py` | `othermodels` | call | local model |
| `src/news/llm.py` | `othermodels` | call | local model |
| `src/research/summary/ollama.py` | `othermodels` | call | local model |
| `src/common/plan_view.py` | `src/mastermind/store.py` | data | reads the plan |
| `src/common/brief_view.py` | `src/mastermind/store.py` | data | reads the brief |
| `src/common/spreads_view.py` | `src/spreads/store.py` | data | reads the spreads book |
| `src/common/value_view.py` | `src/value/store.py` | data | reads the value book |
| `src/common/hedge_view.py` | `src/hedge/store.py` | data | reads the hedge book |
| `src/api/spreads_db.py` | `src/spreads/store.py` | data | reads the spreads book |
| `src/api/value_db.py` | `src/value/store.py` | data | reads the value book |
| `src/data/rss_backend.py` | `marketdata` | http | news feeds |
| `src/data/forexfactory_backend.py` | `marketdata` | http | economic calendar |
| `src/data/breadth_backend.py` | `marketdata` | http | market breadth |
| `src/data/nasdaq_backend.py` | `marketdata` | http | earnings and dividends |
| `src/ops/gateway_control.py` | `ibkr` | call | restarts the Gateway |
| `scripts/start.py` | `scripts/run_approval_service.py` `scripts/run_monitor.py` `scripts/run_api.py` `scripts/run_research_worker.py` `scripts/run_spreads.py` `scripts/run_news.py` `scripts/run_value.py` `scripts/run_eod.py` `scripts/run_mastermind.py` `scripts/run_community.py` (one edge each) | call | starts |

Flows (consecutive steps are connected; write a note for each step):

- `find-trade`, "How a trade is found": `wheel.scan` → `wheel.ideas` → `wheel.rules` → `wheel.scan` → `claude.reviews` → `wheel.telegram` → `telegram`
- `approve-trade`, "From your approval to an order": `web/components/options/DecideControls.tsx` → `web/lib/commands.ts` → `src/api/routers/commands.py` → `src/api/commands.py` → `src/notify/command_drain.py` → `src/notify/approval_service.py` → `src/execution/approval.py` → `src/engine/risk_engine.py`
- `take-profit`, "Closing a trade at its profit target": `src/notify/approval_service.py` → `src/execution/profit_take.py` → `src/execution/position_manager.py` → `ibkr`

Tour: `wheel` → `wheel.telegram` → `wheel.rules` → `claude` → `books` → `ibkr` → `records` → `web/features/home/HomePage.tsx`

The build's eight "holds N files and no smaller parts" warnings on `web.*` parts are accepted: each part is one screen area whose files sit in `features/`, `components/` and `app/`, so splitting by folder would say nothing.

## Facts that must be right

| Subject | What is true |
|---|---|
| Approval | A four-step autonomy setting decides what needs a tap: OBSERVE proposes only, MANUAL needs a tap for every trade, WHITELIST opens listed names itself, FULL opens anything that passes the rules |
| The Rulebook (`src/engine/risk_engine.py`) | The only way to an order. No AI in it. It runs when a trade is chosen and again just before sending, on a fresh price |
| Claude and the wheel | Explains and ranks. It can lower the size of a put the system opens by itself, never raise it, and never places or prices an order |
| Claude and the value book | Its verdict can decide whether a company is ready to buy, inside price and timing limits Python sets, in paper trading only |
| Claude and the index hedge | It may pick one item from a menu Python built, or none, in paper only; ships off |
| Web console | Asks; it never places an order. Its data server writes one list of requests, which the trading process picks up |
| Paper only | The value book, the index hedge and the daily spreads place no real-money order: they idle when live trading is on |
| Ships switched off (`config/examples/`) | Daily spreads (and then in shadow mode), the value book's orders and its Claude reads, Claude's hedge budget, the Mastermind, the weekly candidate scan |
| Weekly candidate scan | Writes a report; it never changes the list of names |
| "Backup AI models" | A small local model (Ollama) can stand in for Claude's reviews and the news text; OpenAI is an option for company summaries only |

Say "ships switched off" or "off unless turned on", never "is off": the operator's own settings are private and may differ.

---

### Task 1: Structure

**Files:** Create `floorplan/architecture.json`; generated `floorplan/.cache/scan.json`, `graph.json`, `index.html`.

- [x] **Step 1: Read** `SKILL.md`, `references/schema.md`, `references/choosing-boundaries.md` and `references/writing-descriptions.md` in the clone, and this repo's `README.md` and the "Folder-by-folder guide" of `ARCHITECTURE.md`. Save `git status --short` to the scratchpad.
- [x] **Step 2: Scan.** `node $S/scripts/scan.mjs .` Expected: 1 repo, about 1,585 code files, no PROBLEMS section.
- [x] **Step 3: Write `floorplan/architecture.json`** with the structure above, and real text for: `project.summary` (1-3 sentences), every node's `summary` (one sentence), every flow step's `note`, every tour stop's `title` and `note`, and a `description` on the two `queue` edges. Add 2-4 `annotations`, only for the riskiest files (`src/engine/risk_engine.py` is one).
- [x] **Step 4: Build.** `node $S/scripts/build.mjs .` Expected: no errors, `0 unassigned`, no `plain language:` warning, and only the eight accepted warnings.
- [x] **Step 5: Check the boundary.** `git status --short` equals the saved copy plus this plan file; `CLAUDE.local.md` does not exist. Update the Progress log.

### Task 2: Describe the trading core

**Files:** `floorplan/descriptions/<key>.json` for every `wheel.*`, `books.*`, `claude.*`, `records.*` and `base.*` worksheet.

- [x] **Step 1: Make the worksheets.** `node $S/scripts/describe.mjs .` It lists one worksheet per part under `floorplan/.cache/worksheets/`.
- [x] **Step 2: Fill them in, one worksheet at a time.** Read the worksheet, open any file whose purpose the digest leaves unclear (always for `utils`-like names, files over 1,000 lines, and any claim about who runs it or what it blocks), then write that JSON file in one go. Keep every key. Save each before starting the next, so an interruption loses at most one.
- [x] **Step 3: Build after every five or so worksheets.** Expected: `DESCRIPTIONS files X/824` rises and no JSON errors. After an interruption, build and then re-run `describe.mjs`: it lists only what is missing and keeps what is written.
- [x] **Step 4: Update the Progress log** with the count.

### Task 3: Describe the rest

**Files:** `floorplan/descriptions/<key>.json` for every `web.*`, `api.*`, `news.*` and `ops.*` worksheet.

- [x] **Step 1: Fill them in** as in Task 2. Name the 84 web requests from the caller's side ("Today's trades", not "GET day trades"). Screen files get the name a user would see on the page. For a script, say it is run by hand only if its own usage text says so; `scripts/start.py` starts the `run_*` ones.
- [x] **Step 2: Build.** Expected: `DESCRIPTIONS files 824/824 · routes 84/84` and no `review` entries. Update the Progress log.

### Task 4: Truth check

**Files:** Create `<scratchpad>/check_descriptions.mjs` (not in the repo).

- [x] **Step 1: Write and run the check script** over `floorplan/descriptions/*.json` and `architecture.json`. It exits 1 and lists every case of: an empty name or description; a description over 200 characters; two entries with the same description; a file name or code identifier in a description (`\w+_\w+`, `\w+\.(py|tsx?|mjs)`, `\w+\(\)`); developer words, using `jargonIn` from the clone's `scripts/lib/names.mjs`; an account number (`\bD?U\d{6,9}\b`); a dollar figure (`\$\s?\d`). Fix the text, not the check, until it exits 0. A word that is truly right in context may be allowed by name in the script, with the reason beside it.
- [x] **Step 2: Check 40 descriptions against the code.** Take 5 from each of `wheel`, `books`, `claude`, `records`, `base`, `news`, `api` and `web`, choosing the ones with the strongest claims ("only", "never", "always", "every", "must", "automatically"). Open each file and confirm every claim. Correct any that overstate, understate or invent. If more than 4 of the 40 needed a correction, check 40 more.
- [x] **Step 3: Check the facts table.** Search all the text for the subjects in "Facts that must be right" and correct anything that disagrees.
- [x] **Step 4: Rebuild**, re-run the script (exit 0), and record both counts (checked, corrected) in the Progress log.

### Task 5: Recent work, page check, report

**Files:** Create `floorplan/recent-work.json`.

- [x] **Step 1: Recent work.** `node $S/scripts/recent.mjs .`, then write one or two tasks from the commits of 2026-12-22 to 2026-12-25 (`request` is `""`, since nobody asked in this session), 3-12 items in all, each note saying what changed and why. Build. Expected: `RECENT WORK  N card(s) highlighted` and no missing refs.
- [x] **Step 2: Health.** Read every item in the build's HEALTH list and the code behind it. The "Anyone could change data" item is `web/app/api/[...path]/route.ts`; check whether `refusal()` in `web/lib/requestGuard.ts` stops outside requests before the token is read, and say so in the report. Do not dismiss anything on the map: that is the operator's call.
- [x] **Step 3: Start the map** with `node $S/scripts/open.mjs . --no-open` (no unattended variable) and note the URL.
- [x] **Step 4: Look at it in a browser** (Playwright tools; give screenshots an absolute scratchpad path). Confirm: the top board draws its nine parts and the outside services; opening `Options wheel` shows its eight parts; a `Rulebook` file card shows its name and description; Screens lists the console's pages; each of the three flows plays through; the browser console has no errors. Ask no question in the Ask bar: it spends quota. Leave the server running.
- [x] **Step 5: Check the boundary again** as in Task 1, step 5.
- [x] **Step 6: Finish.** Tick the steps, complete the Progress log, and make the one commit. Report: the URL, the file and request counts, the truth-check counts, the Health items with your reading of each, anything surprising in how the parts connect, and anything left undone.
