# Project Status, Tech Stack & Known Limitations

The single source of truth for **what is built, what is intentionally not built, and what still
needs live verification**. Read this alongside `ARCHITECTURE.md` (how the system is built) before
making structural changes.

> **System status: paper-trading v1, feature-complete.** The full pipeline — market data →
> analytics → strategies → scoring → deterministic risk gate → Claude review → Telegram approval →
> execution → intraday monitor → EOD reporting — is implemented and covered by the test suite
> (IBKR mocked). The Streamlit dashboard has been archived to `Archive/dashboard/`.
> **Not yet validated on a live account.** Live cutover is gated behind
> `LIVE_TRADING=true` + the live port + a per-order second confirmation (see `SETUP.md` §11).
>
> **2026-08 remediation (Phases 1–3) is complete in code.** The capital model now sizes and gates in
> risk units, the income gate is a variance-risk-premium floor, loss-side exits and mark-to-market
> kill switches exist, and the MANUAL/AUTOMATED toggle is a four-rung autonomy ladder — defects
> D1–D6 in `docs/superpowers/specs/2026-08-10-remediation-and-ios-app-design.md` §1. **D7 was
> answered on 2026-12-30** from three months of paper trading: all five questions, in
> `docs/archive/live-validation-2026-08.md`. Nothing has run on a live account.

---

## Open items (the register, 2026-12-30)

**This is the one list of what is open.** Every open, owed or deferred item in this file was checked on 2026-12-30 against the
code, the live records and the logs (`docs/superpowers/plans/2026-12-30-status-open-items.md` has each one and what became of it).
The sections further down are history: they keep their own accepted limits, and an item closed since carries a dated note beside
it. When an item opens or closes, change this list.

**Yours to do**

| # | Item | Why it matters |
|---|---|---|
| 1 | Renew the IBKR Flex token, then `python -m scripts.ledger_flex_pull` | Expired: every pull since 2026-12-18 is refused (error 1012), so the ledger has only the live feed |
| 2 | Name an off-disk backup destination, or rule that there is none (R-13) | Every backup sits on the same disk as the databases |
| 3 | Set `watchdog.deadman_url` once `econ_actuals` reads ok | Nothing tells you when this Mac is off or asleep |
| 4 | Read the SPXW and XSP exchange fees from IBKR's fee page and fill them in `config/spreads.yaml` | They are `null`, and E3's cost report needs them. IBKR's site refuses automated reads |
| 5 | Run the spreads backtest on ThetaData | It decides `spreads_paper`, and it has never met a real Theta Terminal, so expect fixes |
| 6 | Run the weekly claim audit (`python -m scripts.claim_audit`) | No week has been sampled. `plan_cap` needs four passing weeks in a row |
| 7 | Look at the web pages in a browser: `/trades/manual`, the Weekly candidates page and the walks W1 to W4; then rule on `web/DESIGN.md`'s Open Decisions | Tested in code only |
| 8 | Reddit's app approval, if you want forum posts in the community scan (registration is reported due by 2027-01-12) | The scan runs without it |

**Yours to decide**

| # | Decision | What the records say |
|---|---|---|
| 9 | The slow breaker's threshold: 15 now, set by hand | Its replay picks 8. All four thresholds trip in the autumn fall (peak 22.6%); the false-alarm half of the test is weak |
| 10 | The risk-unit caps (P3 d): rule them right or re-derive, then `python -m scripts.activation mark calibration_ruled` | At $596,000 with no positions they bind on none of 20 names: the per-name ceiling or the 10-lot maximum always binds first |
| 11 | HP, Claude's paper put budget: on or off | The re-review is done and the menu has been buyable since 2026-12-16. `hedge.hp.enabled: true` without `scripts.hp start` only records |
| 12 | `claude_cut.apply_live`, before going live | 24 cuts on paper avoided about $4,900 of losses: helpful, small sample |
| 13 | Telegram `/buy` sends on one tap, the web asks for two | Decide before going live |
| 14 | The robust-RV lane's `mode` (now `record`) | No lane lot has opened. Its bars need 40 resolved lots |
| 15 | When to un-pause the spreads book (`enabled: false` since 2026-12-22) | Run the backtest first (item 5) |
| 16 | The Leveraged Entry Signal (`leveraged_entry`, now `record`) | Its replay meets the test but does not reproduce the spec's figures (Section H's table). If you accept that, `python -m scripts.envelope switch leveraged_entry on` lets it trade in paper |
| 17 | The stacking rule: keep it on? | You set it `on` by hand. On data to 2026-12-29 it catches 10 of 22 cut puts (14 needed) and blocks none of 14 profitable ones: it does little harm, and less good than hoped |

**A replay that passes changes nothing here by itself.** Eleven of the envelope's switches were set by hand on 2026-11-18 and 19, and
a report never overwrites a hand-set one (P11). Only `python -m scripts.envelope switch NAME VALUE` moves them: `envelope_enforce`,
`slow_breaker`, `stacking_rule`, `cc_basis_floor`, `leveraged_entry`, `leveraged_sleeve`, `leveraged_cc_auto`, `index_1x`,
`spreads_paper`, `hedge_instrument` and `hedge_monetisation`.

**Waiting for time, the market or a sample:** the P5 (c) live escalation (its own plan); E3, the move to SPXW (its cost report and a
flat book); the covered-call-floor replay (it needs shares to sell calls on); `plan_cap`'s 60 sessions; B1's
bars; a CSV and a Flex pull over the same dates; the Nasdaq-100 list and macro calendar refresh (March 2027); the first live use of
each path under "Still only tested with mocks".

**Held for the next Mastermind release** (each changes a prompt or the measurement window, so they go together; queue in
`docs/runs/run-2/mastermind-refinement.md`): `track_record` counts record-only actions; the value note still says "Claude's clamped";
the grounding check accepts any number in the prompt (M3); the plan's header and roles must change before `plan_cap` is promoted; and
a held lot whose pause ends without an amendment still meets the old cap.

**Checked and closed on 2026-12-30: do the system's fills agree with the broker's?** Option fills from 2026-10-06 to 12-29, grouped by
order, day and side: 150 of the 152 groups both sides hold are equal in contracts and cash. The other two are old and explained: a GOOGL
order booked with five of TQQQ's contracts on 2026-10-07 (recovery matched on the order id alone, fixed 2026-10-08; $610 of premium
that never was, in Run 1), and the HIMS roll of 2026-10-23 (3 of 10 booked). Of the nine only the system holds, two predate the
ledger and the seven closes of 2026-11-18 match the broker's own rows in contracts and price. IBKR's realised P&L report was not compared: that needs the Flex token (item 1).

**Not built, by decision:** the table under "Not built (deliberately deferred)".

---

## What is built

Every stage of the desk pipeline exists in `src/` and is exercised by `tests/`:

- **Market data** (`src/ibkr/`) — connection manager with backoff + `AutoReconnect`, batched option
  chains within the line limit, live Greeks/IV, historical IV backfill, portfolio/account snapshots.
- **Analytics** (`src/analytics/`) — IV rank/percentile (from `iv_history`). The live IV used for
  IV rank is interpolated to a constant 30-day maturity (`_atm_iv_at_30d`) so it matches the
  constant-maturity `OPTION_IMPLIED_VOLATILITY` series it is ranked against. Also: term structure
  & skew, **VRP** (IV% − HV30%, computed in `iv.py`, displayed on every candidate), **VIX** (fetched from
  yfinance `^VIX` once per scan via `market_conditions.py`, shown in scan completion summary),
  technicals + regime + **Phase 3** `Phase` enum / `relative_strength` / `TechnicalStats.phase` (see below), fundamentals (yfinance),
  liquidity gates, **composite social + news sentiment** (StockTwits self-tags + yfinance news headlines, both keyless,
  VADER-scored, with optional Reddit; see `sentiment.py`), Black-Scholes **full Greeks** fallback
  (`black_scholes.py` — delta/gamma/theta/vega/rho) for quotes missing IBKR model Greeks, plus an
  **American-option pricer** (`american_option.py`, Cox-Ross-Rubinstein binomial tree) exposing `american_price`
  and `early_exercise_premium` (Phase 1).
  **C1 (IV/RV richness gate):** `realized_vol.compute_realized_vol` (configurable 20d window) feeds
  `IVStats.iv_rv_ratio` = current_iv / realized_vol; the risk engine gates on `min_iv_rv_ratio` (default
  1.05) and the ratio is displayed on every Telegram approval card. Missing ratio is treated as data
  unavailable and never blocks a scan.
  **C4 (assignment-risk alerts):** `monitor/triggers.py::check_assignment_risk` fires when a short's
  `|delta| ≥ monitor.assignment_alert_delta` (default 0.70) AND `DTE ≤ monitor.assignment_alert_dte`
  (default 21). `intraday.py::fire_alerts` dispatches to the new `format_assignment_alert` formatter
  (Telegram card framing the decision as roll / close / let-assign). Both config keys are tunable in
  `settings.yaml`. Missing delta is treated as data unavailable — never blocks the monitor.
  VIX (and each candidate's VRP) is also injected into the Claude review prompt as a macro-vol
  regime hint — enrichment only, never a deterministic gate. Daily OHLCV (technicals + HV30) is
  served from an **incremental store** (`price_history` via `analytics/price_data.py`): scans read
  settled bars from SQLite and fetch only the missing tail from yfinance, instead of pulling a full
  1y/3mo history per symbol every run. Fundamentals are day-cached (`src/common/cache.py`); the live
  price is fetched fresh each call so it stays current.
- **Data abstraction layer** (`src/data/`) — a thin provider abstraction **(Phase 2, complete)** between the
  analytics layer and external market-data backends. `protocols.py` defines
  `PriceProvider`/`FundamentalsProvider`/`NewsProvider` interfaces; `factory.py` picks the active
  backend from `config/settings.yaml → data.*` and caches it process-wide; `yfinance_backend.py`
  is the active backend (the existing yfinance calls wrapped in a class — no behaviour change);
  `fmp_backend.py` is a stub raising `NotImplementedError` on use — the swap path is
  documented but not wired. Analytics, strategies, and the engine never call `yfinance.*` directly — they go through `src/data/`. A
  future FMP/Polygon swap is a config change, not a rewrite of every analytics module. IBKR is
  *not* a provider — it's the broker + execution path and stays untouched.
- **Strategies** (`src/strategies/`) — covered call, cash-secured put (would-own allowlist), rolling,
  buy-to-own.
- **Decision + safety** (`src/engine/`) — score normalization, weighted ranking, and the
  deterministic, portfolio-aware **Rules Engine**. Cumulative limits resolve through the shared
  `engine/capital.py` helper (`resolve_caps` / `max_contracts` / `seed_budgets`), which both
  `cash_secured_put.screen_csp_candidates` and `risk_engine.validate_candidates` call so the
  generator and the gate can no longer disagree about how big a position may be (D1):
  deployable-cash feasibility, per-ticker and per-sector concentration measured in **risk units**
  (`collateral × IV × √(DTE/365)` — share price is not a risk measure; a stricter raw-collateral
  cap is the fallback when IV is unknown), an explicit **counted large-position slot**
  (`large_position_slot_full`), and total cash-secured-put collateral against the deployable-cash
  CSP budget. Per candidate it gates on the **variance-risk-premium floor** (D2 — the primary
  income gate: `income.require_vrp_edge`, reject when `premium < candidate.ideal.min_credit`,
  reason `premium_below_fair_value`), the ROC/yield **noise** floors (`min_roc_pct: 0.15` /
  `min_annualized_yield_pct: 0.0`, no longer the primary gate), IV rank, IV/RV ratio, DTE window,
  delta (sign and range), contract count, and the earnings blackout — with a second live-quote gate
  at send time.
- **Claude** (`src/claude/`) — headless `claude -p` runner, resilient parser, prompt templates, and a
  persistent learning loop (`claude_memory`, all four outcomes recorded). Local-LLM (Ollama)
  backend (`ollama_runner.py`, `config/settings.yaml → claude.backend`): `"cli"` (`claude -p`
  only), `"ollama"` (local model only), or `"cli_then_ollama"` (try `claude -p`, fall back to
  local on failure). **Since 2026-10-09 this deployment runs `backend: "cli"`** — `claude -p` on
  `claude-sonnet-5-5` at `effort: medium` (measured: 16 s, ~1.5K output tokens per 3-candidate
  review, 3/3 parsed), `timeout_seconds: 120` × 2 attempts so the worst case stays inside the
  cycle's 300 s review budget (which is also why it is not `cli_then_ollama`), and an absolute
  `cli_command` because the launchd supervisor's PATH omits `~/.local/bin`. Before that it ran
  `backend: "ollama"` — `review_candidates`/`review_roll`/`write_journal_narrative` on a local
  `qwen3.5:4b` via Ollama (Task 10, `think: false`, `num_ctx: 24576`, `keep_alive: 2m` — both
  raised/lowered from the Task 10 originals in fix round 1 against a production-shaped
  re-measurement, see SETUP.md §14). The
  review path is schema-constrained (`format: REVIEW_SCHEMA`, a JSON Schema for
  `{"reviews": [...]}` — Ollama's structured-output mode); the strategist prompt injects a
  deterministic `F1`-`F7` FACTS block per candidate (F7, the gate-pass line, only on the
  full-universe path — fix round 1) and a DECISION RUBRIC so the model cites a
  fact (in the new `ClaudeReview.evidence` field) rather than deriving — and sometimes
  misreading — moneyness or earnings timing itself. Same `ClaudeReview`/`RollReview`
  validation and fail-soft contract regardless of backend. See
  SETUP.md §14. The launcher (`scripts.start`) and `scripts.healthcheck` call
  `ollama_runner.probe_ollama()` (a `GET /api/tags` reachability + configured-model check) on
  startup so a down server or unpulled model surfaces immediately — a WARN, never a hard failure,
  since the fail-soft path keeps the pipeline running deterministically without enrichment. Nothing
  in the system auto-starts Ollama; the Ollama.app (or `ollama serve`) must already be running.
  The only thing that remains `claude -p`-only is the `trading_skills` MCP (ad-hoc tool lookups
  during `claude -p`'s agentic loop) — that MCP loop is still inactive under `backend: "ollama"`.
  **Task 11 (2026-09-30)** gave `review_candidates` its own, much narrower tool-calling turn: a
  static `=== NEWS ===` block (`src/claude/news_context.py`, keyless Google News RSS search +
  yfinance headlines, `N1`-`Nk` ids) is injected into the prompt, then a bounded `/api/chat`
  round (`src/claude/ollama_tools.py`) lets the model call one `search_news` tool up to
  `claude.max_tool_rounds` times before the final structured (no-`tools`) call — see "News-grounded
  review" below and SETUP.md §14.
- **Verdict learning loop** (`src/claude/eval/`) — an **outcome ledger**
  (`verdict_ledger`) records, per Claude-reviewed candidate, the signal vector Claude saw + its
  verdict + the deterministic baseline; a **reconciler** back-fills the realized outcome
  (expired / closed-early / assigned / not-filled, P&L) when the trade closes (runs at EOD +
  `scripts.reconcile_outcomes`). **Score-vs-outcome analysis** (`scripts.evaluate_scores`, N22)
  buckets `blended_score` (and each component) by realized win rate / mean P&L, plus a per-signal
  correlation, over closed ledger rows — read-only evidence for whether `scoring_weights.yaml` is
  earning its keep. **The fence:** none of this reaches the risk engine, weights, or sizing, which
  stay human-edited config (enforced by `tests/test_eval_skills.py`).
- **Execution** (`src/execution/`) — mid-price limit-order builder (tick-aware), executor with fill
  monitoring + live second confirmation, approval→execution bridge.
- **Notify** (`src/notify/`) — stateless sender + long-running approval/command daemon (Telegram).
- **Phase classification + relative strength** (`src/analytics/technicals.py::classify_phase`/
  `_annualized_slope`, `src/common/schemas.py::Phase`) — a Minervini/Weinstein 4-stage classifier
  (`BASE`/`UPTREND`/`DISTRIBUTION`/`DOWNTREND`) computed from price vs. 50/200-day SMA, each SMA's
  own 21-bar annualized slope, and RSI; populates `TechnicalStats.phase`. **Deviates from the
  `docs/modernization/phase-3-phase-rs.md` design in one respect worth flagging:** that plan
  specified relative strength as the stock's return *relative to SPY's* (`stock_return /
  spy_return`); what shipped, `TechnicalStats.relative_strength`, is the stock's own 21-bar
  annualized price slope with no SPY comparison at all — a momentum measure, not a relative-strength
  one, despite the name and the `ScoreCard.relative_strength` field it feeds via
  `_scoring.relative_strength_score`. Both the phase gate and the score are inert today: `cash_
  secured_put.py`'s optional reject (`REASON_PHASE_DOWNTREND`, on `DOWNTREND` phase) is off by
  default (`risk_limits.yaml → cash_secured_put.reject_downtrend: false`), and `relative_strength`
  ships at weight `0.0` in `scoring_weights.yaml` alongside `zone_fit` — so today this only
  populates a display field, it changes no ranking and rejects nothing. **No test coverage**: the
  phase doc calls for a new `tests/test_technicals_phase.py` (phase classification across synthetic
  price series, RS boundary values, `reject_downtrend` on/off) and `TEM`/CSP/buy-candidate test
  extensions; none of that landed — `classify_phase`, `_annualized_slope`, and
  `REASON_PHASE_DOWNTREND` currently have zero direct test references anywhere in `tests/`. Safe
  to leave in this state only as long as both gates stay off/zero; write the tests (and settle
  whether `relative_strength` should actually compare to SPY) before raising either.
- **Buy-to-own recommendations** (`src/strategies/buy_candidates.py`) — still the pre-Phase-4 3-factor model (IV rank 40% / fundamental quality 30% / technical regime 30%); surfaced with score floor + count cap so only the strongest few names are shown, each carrying a deterministic rationale. **Phase 4 (the planned 6-factor rewrite adding Piotroski score, analyst-target upside, growth, beta, and the Phase 3 `relative_strength`/`phase` inputs — see `docs/modernization/phase-4-buy-recommendations.md`) has not been started**: none of those fields exist on `FundamentalStats`/`BuyCandidate` yet, despite `docs/modernization/README.md`'s phase index having briefly marked it complete.
- **Monitor** (`src/monitor/`) — event-driven intraday watch; all six triggers wired end-to-end:
  delta drift, the **mechanical management point** (`check_manage_at_dte`, `monitor.manage_at_dte`,
  default 21 — entries now sit at 7–28 DTE (tightened from 21–45), so a fresh entry can open as
  close as 7 DTE and be immediately past this management point; the roll trigger below fires at
  7 days, deep into the gamma window with little extrinsic left; 21 DTE is nominally the point
  where closing, rolling, or explicitly holding are all still available, though a short-dated
  entry now skips straight past it), the DTE threshold (`dte_threshold`, default 7),
  IV spike, ex-div, and **C4: assignment-risk**.
- **Orchestrators** (`src/orchestrator/`) — EOD report, plus the shared `/scan` pipeline split
  three ways: `scan.py` orchestrates (and stays the `run_scan`/`ScanResult` entry point),
  `scan_pipeline.py` produces the per-symbol data, and `scan_progress.py` owns all presentation —
  both the live progress messages and the end-of-run sends (`send_scan_results`).
  `scan_pipeline.py` imports nothing from `src/notify/` (enforced by a test), so a caller that
  only wants a `ScanResult` never acquires a Telegram dependency. `scan.py` still names three
  senders (`send_candidates`, `send_buy_list`, `send_account_snapshot`) and injects them into
  `send_scan_results` via `SendDeps` — a known, documented limit: the frozen scan tests
  monkeypatch those three as attributes of `src.orchestrator.scan`, so the references cannot move
  without editing them. Live in-chat progress comes from `_Tracker`, which edits **two** messages:
  a stage-by-stage checklist and a dashboard (progress bar + ETA, current-activity line, and a
  🔴-flagged running error log). Per-symbol dashboard edits are throttled to respect Telegram's
  edit-rate limits. VIX is fetched at scan start and shown in the completion message.
- **15-minute intraday loop** — runs inside the approval_service daemon every 15 minutes during
  RTH, **clock-aligned to ET quarter-hour marks** (9:30, 9:45, 10:00, ... via
  `src/common/market_hours.seconds_until_next_aligned_mark`) rather than process-start-relative,
  so cycle times are predictable and consistent across restarts. Each cycle starts by sending a
  short "🔄 Scan started · HH:MM ET" Telegram message (`src/common/market_hours.now_et_hhmm`) so an
  operator can see the schedule is firing on time even before any candidates/heartbeat are sent.
  Each cycle then: (1) checks short option positions for 50% profit-take threshold and
  loss-side exits (`max_loss_multiple` × entry credit), (2) runs a full scan — but new-entry scans
  stop after `scheduler.entry_cutoff` (default 15:00 ET); exit checks (profit + loss) run until
  the close. The whole cycle body is wrapped in a catch-all so
  one bad cycle cannot kill the loop. Behaviour depends on the autonomy rung (see below). RTH is now determined
  by the shared, **holiday-aware** `src/common/market_hours.is_rth` (the single source of truth
  for both the intraday loop and the order-transmission gate) — full-day NYSE holidays and 13:00
  ET early closes are respected, not just weekday + clock.
- **Four-rung autonomy ladder** (`/autonomy` Telegram command, Task 14) — replaces the old binary
  MANUAL/AUTOMATED toggle with `AutonomyLevel` (`OBSERVE < MANUAL < WHITELIST < FULL`), persisted
  in the `system_settings` SQLite table (`autonomy_level`/`autonomy_whitelist` keys) via
  `src/storage/system_settings.py`. The ladder governs **opening** new exposure only —
  `send_candidates` partitions each scan's candidates per-candidate: any candidate
  `may_auto_open(underlying)` clears (WHITELIST's listed symbols; anything at FULL) is queued
  directly for execution (no human tap); everything else gets an Approve/Reject card. At
  **OBSERVE** (the default for a fresh install) no candidate ever auto-opens and the
  Approve/Reject buttons are additionally withheld from every card — that rung proposes only, it
  never acts, not even on a human tap. **MANUAL** requires a tap on every trade, same as the old
  default. Promotion up a rung is refused by `system_settings.promotion_blockers()` until the
  account has demonstrated evidence (>=20 fills, >=60% fill rate, at least one risk-reducing close
  having fired) — autonomy is arrived at, not switched on; demotion is always permitted.
  **Loss-side exits (and profit-takes) are independent of autonomy level:** they fire
  automatically whenever the relevant threshold is reached — 50% premium captured for profit-takes,
  `max_loss_multiple` × entry credit for loss-exits — gated only by `automation.auto_close_enabled`
  (default true), not by the autonomy rung — closing risk should never wait for a human tap. Auto-close
  orders execute via `execution/position_manager.close_short_position` — which records an
  `OrderRow`/`FillRow`, cancels on timeout, and is idempotent at the contract level (SYSTEM_REVIEW
  F1). The deterministic risk gate still re-validates every new-exposure order before execution at
  every rung; buy-to-close (risk-reducing) skips the gate but is still recorded.
- **Automated-trading circuit breakers** (`src/execution/circuit_breakers.py`) — `max_auto_trades_per_day`
  bounds activity; two loss breakers bound *losses* (the risk gate only bounds exposure), and the
  intraday loop halts on whichever trips first (D3). `daily_loss_halt_pct` is enforced by
  `mark_based_loss`, which compares today's summed position `unrealized_pnl` against the prior day's
  snapshot — a genuine mark-to-market measure. It replaced the older `daily_loss_breached`, which
  summed FillRow credits/debits and so read a real drawdown as a *profit* on a day the system sold
  premium (that function and its tests are kept but no longer wired into `process_queued_orders`).
  `drawdown_halt_pct` is enforced by `drawdown_breached`, which trips when net liquidation falls below
  a trailing high-water mark (superseded 2026-11-05: a rolling 3-session high from `portfolio_snapshots`) — catching a
  slow bleed no single day's loss trips. A persisted `/halt` kill switch (auto-engaged on either breach)
  stops all transmission while still allowing profit-take closes. A cross-process scan lease prevents
  concurrent scans from breaching the market-data line cap. Nightly `data/backups/` snapshots protect
  the system of record.
- **Storage** (`src/storage/`) — SQLite + SQLAlchemy, WAL mode, lightweight column migration. Also hosts the Phase 5 disk cache tables (`fundamental_cache`, `sentiment_cache`) and the assessment audit trail (`risk_verdicts`).
- **Ideal-price zones** (`src/analytics/fair_value.py`) — every contract now carries an `IdealZone`:
  the strike band the technicals + IV imply (expected move, snapped to the symbol's own
  support/resistance, anchored to a 50d/200d SMA, widened for earnings/quality risk, floored at cost
  basis for a CC), the **minimum credit** worth accepting (Black-Scholes fair value at *realised* vol
  plus `min_credit_edge_pct`, never below the ROC/yield gates), and the underlying **action levels**
  (the spot that puts the anchor mid-band, and the nearest actionable `buy_below` share-entry level). Rendered on the
  approval card and the `/scan TICKER` card, and injected into the reasoning prompt so the model
  reconciles the offered contract against a reference instead of judging it in a vacuum. This is the
  first consumer of `TechnicalStats.support_levels`/`resistance_levels`, which were computed on every
  scan and read by nothing. **Two fields, two jobs — do not conflate them.** The strike band and
  action levels are display + optional ranking only (`scoring_weights.yaml → zone_fit` still ships
  at `0.0`, so strike placement changes no ranking until a human raises it), but **`min_credit` is a
  real gate as of D2**: `risk_engine.validate_candidates` rejects a candidate priced below it
  (`income.require_vrp_edge`, reason `premium_below_fair_value`), and the CC/CSP generators run the
  same check so the operator sees the reason on the card. `fair_value.py` itself still never rejects
  anything — it computes numbers and the Rules Engine refuses the order, so the Rules Engine remains
  the sole path to an order. Tunables in `risk_limits.yaml → ideal_zone` / `income`.
- **Hypothetical fair value for off-list / not-held tickers** (`run_ticker_scan`,
  `format_ticker_scan_result`) — `/scan TICKER` used to go silent on fair value whenever a
  strategy never priced a single contract: a CSP on a symbol outside `would_own` (e.g. `SOXL`,
  excluded as a leveraged ETF) short-circuits before the quote loop, and a CC with no shares held
  never runs the generator at all, so neither the near-miss path nor the "🎯 Levels" block had
  anything to show. Both cases now compute a standalone `IdealZone` via
  `fair_value.compute_ideal_zone` straight from `tech_stats`/`iv_stats`/`fund_stats` — no option
  chain required — at the strategy's configured mid-DTE, and render it as "_Informational fair
  value — not a recommendation:_" (`cc_hypothetical`/`csp_hypothetical`, rendered by
  `_hypothetical_zone_lines`). A `not_in_would_own` skip is additionally named on the card so the
  absence of a live CSP recommendation reads as a deliberate policy exclusion, not a gap. Purely
  display — never scored, gated, or fed back into the allowlist. **Escaping bug fixed same day
  (2026-08-14):** the "Ideal strike ... at ~Nd" line emitted a bare, unescaped `~` — MarkdownV2
  reads a lone `~` as an unpaired strikethrough delimiter and Telegram rejects the whole message
  with `BadRequest`, which `_ticker_edit_msg` swallows into a warning log — so `/scan TICKER`
  silently froze on its "Scanning…" placeholder for every off-`would_own` or not-held symbol
  (any leveraged ETF, or anything not currently owned). Now escaped (`\\~`); covered by
  `test_hypothetical_zone_has_no_unescaped_markdownv2_chars` in `test_ticker_scan_format.py` —
  the pre-existing `test_card_has_no_unescaped_markdownv2_parens` regression check existed but
  was never exercised against this code path. Along the way, `_near_miss_lines`
  was also fixed to render `_ideal_lines` for a real near-miss candidate: previously a contract
  rejected with `premium_below_fair_value` never showed what fair value actually was.
- **Every scan returns assessed candidates** — the strategy generators (`screen_cc_candidates` /
  `screen_csp_candidates`) now return the contracts they *rejected* alongside the ones they passed,
  each tagged with **every** gate it failed rather than just the first, ranked closest-to-passing.
  `decision_engine.select_top_candidates_detailed` reports dedupe/top-N losers that previously
  vanished. `ScanResult.assessed` collects all of it as `AssessedContract`s stamped with the stage
  they stopped at. Manual `/scan` and full sweeps render the full "🔎 Assessed — not approved" block
  (`format_assessed_contracts`); `/scan TICKER` renders it as "Other contracts considered". The
  15-min intraday loop is unchanged — it keeps the compact one-line near-miss digest, so this does
  not reintroduce the message flood S6 removed. **Closes the largest gap:** generator-stage
  rejections were the numerically dominant reason a scan surfaced nothing (e.g. `delta_range=74` on
  a 122-quote chain) and left no trace beyond one aggregate log line, so a symbol whose whole chain
  failed produced no candidate, no near-miss, and no explanation.
- **Assessment audit trail** (`src/storage/risk_verdicts.py`) — the long-dormant `risk_verdicts`
  table is now written: one row per assessed contract per run, with stage, reasons, and a
  denormalized ideal zone, pruned to 14 days at EOD. Write-only forensics; nothing reads it back.
- **Macro backdrop** (`src/analytics/market_conditions.py`) — extended beyond the single VIX number
  to the **VIX term ratio** (`^VIX/^VIX3M`; above 1 = backwardation), the **10-year yield** and its
  5-session change in bp, the **SPY 5-session return**, and **broad-market headline tone** (VADER over
  SPY/QQQ headlines, reusing `sentiment._fetch_news`). All keyless, day-cached except VIX/VIX3M, and
  independently fail-soft. Rendered on the `/scan TICKER` card and injected into the single-ticker
  prompt as a `MACRO BACKDROP` block. Enrichment only (asserted by
  `tests/test_eval_skills.py::test_macro_never_reaches_the_engine`).
- **Skipped-symbol transparency** (`src/notify/formatters.format_skip_reasons`) — full scans append a per-symbol breakdown of why each universe name produced no approved candidate (delta, DTE, IV rank, score floor, etc.) to the scan thread. Sent once per full sweep (not per intraday cycle).
- **P&L calendar** (`/calendar` command) — per-day realized cashflow view for the last 30 days, derived from `FillRow` records (SELL = credit, BUY = debit), with fill count and running total.
- **Richer order notification cards** (`format_order_notification`) — `action` parameter distinguishes BUY (close) vs SELL (open); fills display "Opened" / "Closed" wording with emoji; placed orders show "Close Order Placed" header for buy-to-close entries.
- **Dashboard** — read-only Streamlit views archived to `Archive/dashboard/` (optional `[dashboard]` extra; restore folder to `dashboard/` to reinstate).
- **Trade ledger backend** (`src/ledger/`, `src/reporting/trade_ledger.py`, `src/api/routers/ledger.py`) — a broker-truth ledger of every IBKR execution (CSV/Flex/live), rolled up into trades → tickers → a USD portfolio summary, with a read-only API and a one-way Google Sheets mirror. The web dashboard (`/ledger`, `/ledger/trades`, `/ledger/ticker/[symbol]`, `/ledger/import`) is built too — see "Built (2026-10-06 — trade ledger backend)" below for the full detail, the deferred-for-v1 list, and known limitations.

- **Market regime, regime sizing and the news expert** (2026-10-22, `src/analytics/{regime,support_levels,scale_in,bottoming,seasonality,breakout}.py`, `src/regime/`, `src/engine/regime_limits.py`, `src/news/{triage,stories,picture,noise_check,dossier}.py`, `GET /claude/context` and the web page `/more/claude`) — see "Built (2026-10-22 — market picture, regime sizing and the news expert)" below: a deterministic SPY/QQQ regime that shrinks new cash-secured puts, a scale-in ladder, Claude's reduce-only size cut, a covered-call breakout rule, and a news-side market picture and per-name dossiers that every Claude call reads. **Offline-tested only; nothing is live until the operator restarts `./ibkr`.**

---

## Tech stack

| Layer | Choice | Notes |
|---|---|---|
| Broker / data | **`ib_async`** | Maintained successor to `ib_insync`. Real-time + historical. Import as `from ib_async import ...` — never add the legacy `ib_insync`. |
| Numerics | `pandas`, `numpy`, `scipy` | Scoring and stats. Black-Scholes full Greeks (delta/gamma/theta/vega/rho) via `scipy.stats.norm` (`src/analytics/black_scholes.py`); American-option pricer via a Cox-Ross-Rubinstein binomial tree (`src/analytics/american_option.py`, Phase 1). |
| Fundamentals | `yfinance` | FCF, debt, earnings/ex-div dates (supplemental only). Cached to SQLite via `FundamentalCacheRow` (Phase 5) with earnings-aware invalidation. |
| Sentiment | `vaderSentiment` + `curl_cffi` + optional `praw` | Composite social/news sentiment; cached to SQLite via `SentimentCacheRow` (Phase 5). |
| Schemas | `pydantic` v2 | Typed contracts between modules (`src/common/schemas.py`). |
| Storage | **SQLite + SQLAlchemy** | Postgres is a config change away; not migrated. |
| Scheduling | **`scripts.start`** spawns the EOD one-shot at the configured ET time (last-run persisted to `data/eod_scheduler_state.json`); `asyncio` for the daemons | The launcher is a plain process supervisor with no `ib_async` loop and runs the EOD job as a subprocess — so the "never run a threaded scheduler in the same process as an `ib_async` loop" invariant holds. No cron job required. |
| Approval / notify | `python-telegram-bot` v21+ | Inline keyboards + callback handlers. |
| Claude | **Claude Code CLI (`claude -p`)** | Headless. Draws from the Claude **subscription limits** on every plan, Pro included — the Agent SDK credit split announced for 2026-06-15 was paused that day; since 2026-10-07 Max and Team plans also get monthly API credits that cover `claude -p` ([support article](https://support.claude.com/en/articles/17154008)). So it shares a budget with the operator's own interactive Claude use. **Active since 2026-10-09** — `claude.backend: "cli"`, `claude-sonnet-5-5` at `effort: medium`. A real 3-candidate review measured ~44K input tokens (only ~4K is the prompt; the rest is Claude Code's own system prompt plus this repo's CLAUDE.md) and ~1.5K output. |
| Claude tools | `trading_skills` MCP via `.mcp.json` (opt-in) | Ad-hoc lookups during roll reasoning. clientId 20. Requires `claude -p`; inactive in this deployment. |
| Local LLM (standby since 2026-10-09) | **Ollama** (`httpx` → `localhost:11434`), model `qwen3.5:4b` (Task 10, was `qwen3:8b`) | Was the sole backend for `review_candidates`/`review_roll`/`write_journal_narrative` until 2026-10-09 (`claude.backend: "ollama"`; one config flip back) (`think: false`, `num_ctx: 24576`, `keep_alive: 2m` — fix round 1, raised/lowered from Task 10's original `16384`/`10m` against a production-shaped re-measurement). Review path is schema-constrained (`format: REVIEW_SCHEMA`, a JSON Schema — not the bare `"json"` string roll/EOD still use). See SETUP.md §14 "Model choice" for the four-model evaluation and the fix-round-1 re-check. **Task 11:** `review_candidates` also runs one bounded `/api/chat` tool-calling turn (`src/claude/ollama_tools.py`, `search_news`) before the final call — live-verified `qwen3.5:4b` supports and uses it (`ollama list` reports `"tools"` in its capabilities). |
| News search (**active**, Task 11) | **Google News RSS** (keyless, `httpx` + stdlib `xml.etree.ElementTree`) | `data.news_search_provider: google_news` (`src/data/google_news_backend.py`). Backs the strategist prompt's `=== NEWS ===` block and the Ollama research turn's `search_news` tool. In-process 15-min per-query cache, `google_news` circuit breaker. `claude.tool_research_enabled: false` disables the whole feature. |
| Config | `PyYAML` + `python-dotenv` | YAML for rules/weights, `.env` for secrets. |
| Dashboard | `Streamlit` | Read-only views off SQLite. Archived to `Archive/dashboard/`. |
| Quality | `pytest`, `ruff`, `mypy` | IBKR mocked in tests. |

### Optional: the `trading_skills` MCP

`.mcp.json.example` registers the [`staskh/trading_skills`](https://github.com/staskh/trading_skills)
MCP so the headless `claude -p` subprocess can do ad-hoc lookups (`ib_portfolio`,
`ib_find_short_roll`, `option_greeks`, …) while reasoning about rolls. It is **opt-in**: copy it to
`.mcp.json` to enable (it auto-runs external code). It opens its own TWS connection on **clientId 20**
— never reuse that id. The deterministic engine never depends on it; its market data is delayed.

---

## Not built (deliberately deferred)

| Item | Status & reason |
|---|---|
| **Phase 1 extended Greeks + American pricer** | **Built.** Greeks are resolved in three tiers: (1) `_ticker_to_quote` reads the first available IBKR per-contract computation (`modelGreeks` → `lastGreeks` → `askGreeks` → `bidGreeks` via `_pick_greeks`) so a lagging model tick still yields genuine IBKR greeks (`greeks_source="ibkr"`); (2) `_enrich_greeks_from_ibkr_iv` BS-fills delta locally from an IBKR IV with no network call — Phase 1 extended this to fill **gamma/theta/vega** alongside delta (skipping only when all four greeks are already present); (3) only quotes IBKR could value neither greeks nor IV for fall through to the yfinance Black-Scholes download (`_enrich_greeks_yf`), now **instrumented** (logs how many quotes forced a Yahoo fetch + the elapsed time per symbol) and also filling gamma/theta/vega. Tiers 2/3 set `greeks_source="black_scholes"` so the F6 live gate still treats them as untrusted. The scan batch requests generic ticks `101,106` to capture the IBKR IV. **Phase 1 also added** `src/analytics/american_option.py` (Cox-Ross-Rubinstein binomial-tree American pricer + `early_exercise_premium`) and `bs_gamma`/`bs_theta`/`bs_vega`/`bs_rho` to `black_scholes.py` — the foundation for economic (non-heuristic) assignment triggers. |
| **Multi-leg / roll execution** | **Rebuilt 2026-10-11 (roll redesign — see the Built entry of that date; the generator, triggers and pipeline described below were replaced, the BAG combo itself kept).** **Built (Phase 4).** A `Strategy.ROLL` candidate is executed as one atomic BAG combo — BUY-to-close the old short + SELL-to-open the new short, no legging risk — via `src/execution/roll_executor.py::execute_roll` (`executor.execute_candidate` delegates instead of refusing). `order_builder.build_combo_roll_order` builds the BAG + net LimitOrder (credit → negative net-debit limit). Re-gates the new leg (`validate_live_quote` delta/live-greeks) + a net-credit floor, LIVE-mode [CONFIRM LIVE] tap, cancel-on-timeout, and writes two FillRows (BUY under the original short's id → ledger `closed_early`; SELL under the new id → monitor tracks it). **The combo limit-price sign is verified on paper: 12 rolls filled at the expected credit (2026-12-30).** **Wired end-to-end (N20):** when `monitor.roll_execution_enabled` is set, a roll trigger generates a candidate (`execution.roll_pipeline.queue_roll_for_approval`) and sends it with Approve/Reject buttons → QUEUED ROLL order → `execute_roll`. Code default OFF; **turned ON in `config/settings.yaml` on 2026-10-01** for the paper account, so the next approved roll is the D7 BAG-sign verification (Q3 of `docs/archive/live-validation-2026-08.md`) — every roll still needs an Approve tap. **Defensive rolls are now judged on risk, not yield (D4, Task 12):** `roll_pipeline.queue_roll_for_approval` passes `defensive=True`, which skips the ROC/annualized-yield tests and instead requires a `monitor.roll_defensive.min_delta_reduction` cut in \|delta\| within a bounded `max_debit`. |
| **Live limit-order repricing** | **Built (Phase 4 + C5); code default OFF, enabled in `config/settings.yaml` on paper 2026-10-02.** `order_builder.reprice_limit` + chase loops in all three execution paths: (1) entry SELL in `executor.execute_candidate` steps toward the bid (floor: `min_live_premium_ratio × approved premium`; since 2026-12-22 the entry follows its own `execution.entry_chase` block and a concession floor, see "Built (2026-12-22 — week review fixes, Section B: lot quality)"); (2) buy-to-close BUY in `position_manager.close_short_position` steps toward the ask; (3) roll BAG combo in `roll_executor.execute_roll` re-fetches per-leg bid/ask, recomputes the live net credit, and steps the BAG net-limit toward market (ceiling: `min_live_premium_ratio × approved credit`). All three gated by `execution.reprice_enabled` (code default false; the shipped paper config sets it true as of 2026-10-02 so the D7 amend question gets observed) — the `placeOrder` amend is unverified on a live account (D7 — Q2 of `docs/archive/live-validation-2026-08.md`, not yet run); see the live-verification list below. |
| **Unreachable quiet-cycle heartbeat (removed)** | `format_quiet_cycle` / `_send_quiet_heartbeat` could never fire in production: `send_candidates` and `send_buy_list` both return `True` on their *empty* path, so `if not cand_sent and not buy_sent` was never true. Only the mocked tests (which stubbed the return to `False`) ever exercised it. Rather than resurrect it — which would mean two messages per quiet cycle, exactly the flood S6 removed — the heartbeat, `ScanResult.quiet_cycle`, and the likewise orphaned `format_screen_empty` were deleted, and the materiality detail it carried (originally "N/M names moved <0.5%"; reworded 2026-08-27 to "N/M names moved too little" once three different thresholds applied — see the S1 row) now rides on the empty-screen diagnostic that is actually appended. |
| **`BuyCandidate.rationale`** | A deterministic one-liner built from the screen's own signals (IV richness, VRP, regime, quality, earnings proximity) in `buy_candidates.py` — Claude does **not** review buy-to-own names (only option candidates), by design. The buy-to-own screen applies a score floor + count cap (`scoring_weights.yaml → buy_to_own`, currently 10 names max). The Telegram message (`format_buy_list`) groups candidates by sector (indexes, tech, semis, financials, healthcare, …); all candidate cards are shown inline — the Telegram spoiler wrapping that previously hid each sector behind a "tap to reveal" toggle has been removed. Sectors are sourced from `universe.yaml → sectors` via the `BuyCandidate.sector` field. |
| **yfinance caching** | **Built, then upgraded to an incremental store.** Daily OHLCV (the 1y history for RSI/MACD/SMAs/ATR/support-resistance/regime **and** HV30) is persisted in the `price_history` table and loaded by `analytics/price_data.get_ohlcv`, which fetches **only the missing tail** from yfinance (or a full year when the store is empty) and is itself `@daily_cached` per calendar day in-process. So scans no longer pull full per-symbol histories every run — steady state makes zero yfinance history calls (the store is current); the 15-min loop reuses the day cache; and a cold process reads settled bars from SQLite instead of re-downloading a year. Seeded by `scripts/backfill_prices.py`, kept fresh by the EOD daily-bar append (mirrors the `iv_history` N4 pattern). `get_fundamental_stats` remains `@daily_cached`. Composite sentiment sources (`sentiment._fetch_stocktwits`, `_fetch_news`, `fetch_sentiment`) are each `@daily_cached` too (S4): each API is hit at most once per calendar day per symbol instead of ~26×/session. VIX is still fetched once per scan (cheap, moves intraday). `TechnicalStats.price` is NOT cached — `technicals._fetch_last_price` makes a separate, uncached `fast_info["lastPrice"]` lookup overlaid as today's bar so the scan-time spot price (N17) stays current; on error it falls back to the last settled close. |
| **Scan spot-snapshot + per-batch sleeps (S3/S7)** | **Optimized (Phase 1); OI-wait bug fixed 2026-08-14; ceiling fixed 2026-10-09.** **2026-10-09:** the per-batch ceiling was a hard-coded 2 s, but on real-time data a 30-40-line batch's quotes land at ~2.5-3 s (live probe: 6/30 NVDA quotes by 2 s, 30/30 by 3 s; 4/30 OI ticks never arrived) — so ~94% of quotes were cancelled empty, rejected `illiquid_no_quote`, and the session produced zero candidates. Now `market_data.chain_quote_ceiling_seconds` (8 s); once every line has a bid/ask the batch waits only `chain_oi_grace_seconds` (0.75 s) more for OI stragglers, and a batch whose quotes stop arriving for `chain_quote_settle_seconds` (2.5 s) returns early (`_await_batch_quotes`). **Why 8 s, found after the first restart:** a 4 s ceiling still scanned CC=0 CSP=0 — ib_async throttles outgoing messages to 45/s, so each later batch's 40 cancels + 40 new requests delay its first tick to ~1.6-2.9 s and its last to 4-6.4 s (AMD live: 153/363 quoted at 4 s, 363/363 at 10 s in about the same 70 s, since complete batches return early). Longer batches mean more `chain-fetch budget exhausted` deferrals; the 350 s budget was left as derived. The async chain fetch no longer issues a dedicated `reqMktData(snapshot=True)` + 2s `quote_sleep_seconds` per symbol when a cached daily close exists: `_resolve_spot_async` centres the strike band on `price_data.get_ohlcv`'s latest close and only falls back to the live snapshot (the `46a21bf` no-tick chain, preserved) for symbols without one. Per-batch quote waits and the fallback spot wait are **event-driven** (`_await_ready`), bounded by the old fixed wait as a *ceiling*. **`_quote_ready` originally only waited for bid/ask** — since the batch also requests generic tick `101` (open interest), which typically streams in *after* bid/ask, this let a batch cancel its line before OI ever arrived, leaving `open_interest` `None` on most quotes; `passes_liquidity_gates` treats a missing OI as an automatic fail, so this was silently rejecting ~97% of quotes as "illiquid" universe-wide (even AAPL/SPY/META) — see the 2026-08-14 session investigation. Fixed: `_quote_ready(ticker, right=...)` now also waits for that side's OI tick, still bounded by the same ceiling — a well-behaved batch still returns early once both bid/ask and OI arrive, otherwise it uses the full ceiling instead of racing ahead at ~0.2–0.5s. Greeks are still not blocked on (absent on delayed/paper data; the Black-Scholes fallback fills them). Cancel-between-batches line-cap discipline is unchanged. The yfinance greeks double-fetch (S2) is a separate, later phase of `SCAN_EFFICIENCY_PLAN.md`. |
| **Intraday materiality gate (S1/S10)** | **Built (Phase 2); extended 2026-08-27, corrected 2026-08-28.** The 15-min loop calls `run_scan(intraday=True)`, which gates the dominant per-symbol option-chain fetch via `_compute_material_symbols`. As of 2026-08-27, three separate thresholds apply instead of one: **held stock positions** are fetched only once their live `fast_info` spot has *risen* ≥ `market_data.held_position_move_pct` (default 2%, **directional — up only**) from their last-fetch baseline — previously unconditional every cycle regardless of direction, which was the single biggest fixed IBKR chain-fetch cost in the loop; up-only because a new CC candidate needs the room a rally creates (a drop doesn't open one), and existing-position risk (delta drift, assignment, rolls) is handled continuously by the separate event-driven monitor (`src/monitor/intraday.py`), not this gate — a dropping held name is still caught by the per-symbol staleness check below; **`actively_wheeling`** names (`universe.yaml`, the core rotation) are fetched once they drift ≥ `market_data.intraday_rescan_move_pct` (default 0.5%), same as before; **`would_own`-but-not-`actively_wheeling`** ("dip-watch") names are fetched only once their spot *drops* ≥ `market_data.dip_pull_in_pct` (default 3%, directional — a rally never counts, since it's never a CSP entry signal for a name outside the core rotation) — and dip-watch names are excluded from the periodic full-sweep safety net entirely. **The bucket rules are UNIONed, not selected between (2026-08-28):** a symbol in more than one bucket is tested against every rule that applies to it and any one firing is enough, so holding shares can never *reduce* a name's coverage — it only adds the rally trigger. (The old `if held / elif dip_watch / else` chain let `held` win outright, which silently demoted every held `actively_wheeling` name from the 0.5% either-way gate to 2%-up-only, shrinking the core rotation to just the names the operator didn't hold; the CSP screen runs for every `would_own` name regardless of holding, so a held wheel name has a live CSP reason to refetch on a dip that the CC-oriented held rule cannot see.) Each fetched symbol also records **its own** fetch timestamp rather than one shared run-level stamp, so a long sweep's cohort goes stale spread over the span the sweep took instead of all inside one later cycle — a burst longer than `intraday_loop_minutes` overruns the cycle and costs the next one. A per-cycle ceiling, `market_data.chain_fetch_budget_seconds` (600s, 2026-08-28; **350s** since 2026-09-30 — re-derived around the bounded review, see `How the scan works.md` §5b), caps how long one cycle may spend fetching chains: the gate's filtering collapses when correlation goes to 1 (a broad sell-off makes every `would_own` name material at once, ~23 min of fetching inside a 15-min cycle), and an overrun sets `scan_running`, skipping the NEXT cycle's scan outright. Over-budget symbols are demoted to immaterial (analytics still run) and carried in `ScanResult.unreached_symbols` to the next cycle's `must_include_symbols`, where `_fetch_priority` ranks them first — so a cluster drains over consecutive on-time cycles. Spending order is retry > cleared-floor > movers by multiple of their own bar (`_move_ratio`, the same function the gate uses as its boolean, so the two cannot drift) > staleness-only. Sized from a measured fit, `duration = 56s + 29.9s x fetches`: 900 - 56 - 150 (`symbol_timeout_seconds` of un-preemptable overshoot) = 694, rounded down to 600. Never applies to a manual /scan. **Spot-baseline guard (2026-08-28):** the OTM-only chain builder removed every both-rights strike, making put-call parity structurally impossible, so `infer_spot_from_quotes` silently fell back to a strike-quantized value (~0.8% error on a $150/$2.50-increment name) that flowed into `TechnicalStats.price` and became the materiality baseline — larger than the 0.5% gate it feeds. `require_parity=True` at the two `spot_override` call sites now returns None instead, falling through to the yfinance probe so baseline and probe share one source; `iv.py`'s own distance-ranking callers keep the loose fallback. Names that cleared the score floor last cycle are always material. A `force_full_scan_minutes` timer (default 120, raised from 90 on 2026-08-21) force-fetches an `actively_wheeling`/held name once **its own** last fetch exceeds that many minutes — checked **per symbol** (2026-08-27), not "sweep the whole core together the instant the single stalest name crosses the line": that old rule let one quiet name (e.g. MSFT on a slow week) drag every other `actively_wheeling` name into a synchronized burst together each time. Per-symbol staleness means a name's clock runs from its own last fetch, so frequently-moving names (already refreshing via the move gate) and rarely-moving ones naturally desynchronize — periodic refreshes spread out over time on their own, with no explicit batch/rotation schedule needed to get that effect. Dip-watch is never covered by this timer. The very first cycle (no baselines) sweeps everything; separately, `_intraday_scan_loop` also forces an unconditional full sweep on the first cycle it spawns after every process start (`bot_data["startup_full_sweep_done"]`), regardless of that timer — see "Bugs fixed (2026-08-21…)" below. Immaterial names skip the chain fetch (analytics still run for every name in `would_own` ∪ holdings, so the buy-to-own list stays complete); the `fast_info` price fetched by the materiality probe is also reused as `get_technical_stats`'s `cached_yf_price`, so an immaterial symbol's analytics don't pay for a second identical yfinance quote. The per-symbol baseline (`last_spot`/`last_scanned_at`/`cleared_floor`) lives in the `scan_state` table (`storage/scan_state.py`), written for every fetched symbol — the first intraday cycle (no baselines) sweeps actively_wheeling ∪ held names and seeds the gate. **Dip_watch seed-only at startup / manual /scan (2026-08-28):** the full-sweep path (the first cycle since process start, and manual `/scan`) no longer unconditionally chain-fetches dip_watch names. Each gets a yfinance probe; names that gapped ≥3% overnight (bidirectional — a gap-up is a legitimate CSP setup at the open via IV expansion / news; a gap-down is the dip rule) are fetched; quiet names and names with no persisted baseline (first-ever run) are seed-only — the probe price is persisted as `last_spot` with `last_scanned_at=NULL`, so the per-cycle rule (c) drop gate works from cycle 1 onward against a yfinance-sourced baseline, with no IBKR/yfinance mismatch. Manual `/scan` leaves `intraday=False` and runs the same full-sweep path; `/scan TICKER` still force-fetches a single named ticker on demand. The store is best-effort: a read/write failure degrades to "treat as material" (full fetch), never a wrong decision. |
| **LLM-skip + output suppression (S5/S6)** | **Built (Phase 4).** Both apply only to `run_scan(intraday=True)` (the 15-min loop); manual `/scan` always reviews fresh and sends in full. **S5:** `_candidates_review_hash` hashes the top candidates' `candidate_id` + a **coarse** fingerprint (`_review_fingerprint`: score/IV rank/delta/VRP/premium/VIX in small buckets, not the full-precision `_signal_vector` the ledger stores). A fingerprint freshly reviewed less than `claude.review_reuse_minutes` (120; 0 = off) ago — looked up in a bounded log of the last 12 fresh reviews (`review_reuse_log` system setting; was a single `last_review_hash`, so any tick or an intervening different set defeated it) — skips the `claude -p` subprocess and reuses the persisted `ClaudeReview`s via `_load_prior_reviews`. A reuse never refreshes the entry, so a review cannot extend its own life. Enrichment-only — the risk gate already ran, so it never affects gating (the fence; `test_skills_never_reach_the_engine` stays green). **S6:** `send_candidates` collapses a CC/CSP candidate that still has a live, same-score-band PENDING approval into one compact "unchanged" digest (its original card buttons stay actionable), and `send_buy_list` replaces an unchanged buy-to-own screen with a one-line "unchanged since HH:MM" digest — cutting ~26 near-identical card/buy-list blasts/day to one small digest on quiet cycles. **Buy-to-own sent once per day (2026-08-28):** on top of S6, `_intraday_scan_loop` now forwards `include_buy_list=True` into `run_scan` only on the first cycle each ET calendar day that completes cleanly — `send_scan_results` skips the `send_buy_list` call entirely on every other cycle that day (the screen is still scored every cycle; only the Telegram send is gated). A cycle that errors, aborts, or loses the scan lease doesn't mark the day "done," so the gate retries next cycle rather than silently skipping the day. Manual `/scan` is unaffected (`include_buy_list` defaults `True`). An intraday cycle that surfaces *nothing* is still not silent: `send_candidates` appends a timestamped `[HH:MM] … no candidates this cycle <reason>` line plus the closest near-miss to the thread's persisted status message, and the reason now carries the materiality clause ("N/M names moved too little (chain re-fetch skipped)" — reworded 2026-08-27, see the S1 row above for why no single percentage applies any more). A separate `format_quiet_cycle` heartbeat existed for this but could never fire — both send functions return `True` on their empty path — and has been removed rather than resurrected (see "Unreachable quiet-cycle heartbeat" above). |
| **Scan observability + band cap (S8/S9)** | **Built (Phase 5).** **S9:** when the intraday loop loses a cycle to an overrun (prior scan still running) or scan-lease contention, `_note_intraday_skip` increments a per-session skipped counter and sends a throttled (≤ once/30 min) Telegram warning; successful cycles increment a run counter, and both are shown in `/status` (`format_status` `scans_run`/`scans_skipped`) so intended (~26) vs actual is visible. **S8:** the IV-scaled strike band is now clamped to `[strike_band_pct, strike_band_max_pct]` (default cap 0.40) in `_strike_band_pct`, so an extreme-IV ETF can't generate a runaway qualified-strike/batch count; an explicit per-symbol override is exempt. A config validator rejects a cap below the floor. |
| **Telegram multi-thread routing** | **Complete. Phases 1–11 ✅.** Phases 1–9 (thread IDs, formatters, per-thread routing, LLM-skip integration, S6 suppression, premarket snapshot, system_settings keys, doc sweep, test stubs) are complete as previously documented. **Phase 10 (accumulated status messages):** "no candidates" and "unchanged" quiet cycles now *append* a `[HH:MM] …` timestamped line to a single persisted Telegram message (edited in-place via `_append_status`) instead of replacing it — so 4 quiet cycles in a row build a tidy timestamped log in one message rather than 4 separate messages. Body text is stored alongside the message-id in a `{key}_body` system_settings key; when the body exceeds 3800 chars the slate is wiped. A real candidate/buy-list send clears both keys so the next quiet cycle starts a fresh message. The old `_edit_or_send` is replaced by `_append_status`. **New-day rollover (2026-08-28):** the same wipe-and-resend now also triggers on the first quiet cycle of a new ET calendar day (tracked in a `{key}_date` system_settings key), regardless of body length, so a quiet cycle on a new trading day always starts its own message rather than appending to a message left over from a previous day — applies to all three screens (CC, CSP, buy-to-own) since they share `_append_status`. **Phase 11 (order notifications to topic 58):** `send_order_notification` in `sender.py` and `format_order_notification` in `formatters.py` send/edit plain-text order-status messages to `telegram_thread_account` (topic 58); each order gets one persistent message keyed by `order_notification_{order_id}_msg_id`. `executor.py` calls it on order placed, filled, live re-gate failure, IB rejection, and timeout; `approval.py` calls it for TTL-expiry, re-validation failure, and daily-trade-cap cancellations. The intraday scan loop calls `_update_pending_order_notifications` after each scan to push live underlying-price and option-mid updates to every SUBMITTED order's thread-58 message. |
| **Ledger assignment detection** | **Auto-detected (Phase 4).** The EOD run diffs the prior day's position snapshot (`position_snapshots` table) against current positions: a vanished short whose underlying stock moved ~100×contracts in the assignment direction is flagged `assigned` and fed to `reconcile(assigned_candidate_ids=…)` (`src/claude/eval/assignment.py`). The manual `scripts.reconcile_outcomes --assigned <id>` override still exists for corrections. Two residuals remain: (a) the `assigned` realized P&L is the option-leg premium only — stock-leg P&L is still not modelled in the ledger; (b) covered-call assignment needs a prior snapshot showing the held shares, so it isn't detected on the very first EOD run before any snapshot exists. |
| **Backtesting engine** | **Built (Phase 4); v2 added (N21); C10/C11 added (Competitive Phase 5).** `src/backtest/` simulates CC/CSP income over historical prices. **v1** synthesises premiums with Black-Scholes from trailing 30-day HV (a fair-value IV proxy → expected edge ≈ 0 by construction — it validates plumbing, not the edge). **v2** (`--use-stored-iv`) prices the entry premium from the symbol's stored daily IV (`iv_history`), so the run measures the variance-risk premium (IV−HV, reported as `mean_vrp_pct`); `--profit-take 0.5` simulates the 50% take rule and `--min-iv-rank` gates entries by IV rank, so the strategy hypothesis can be tested with/without gating. Reports premium, net P&L, win/assignment/profit-take rate, return on capital, annualized, buy-&-hold benchmark, and max drawdown via `scripts.backtest`. **C10** `src/backtest/earnings.py` adds earnings-cycle segmentation: `simulate_earnings_cycles` segments the price series by historical earnings dates (loaded via `data.load_earnings_dates` from yfinance), evaluates the strategy across each inter-earnings window (gating when the window is too narrow for the DTE), and optionally adds a vol-crush follow-on entry right after earnings. **C11** `scripts/backtest_candidate.py` adds an on-demand per-candidate CLI: `--compact` outputs a 4-line summary suitable for Claude injection; `--earnings` enables the earnings-cycle mode. **Phase 6** extracted the reusable core into `src/backtest/on_demand.py` (`params_from_candidate`, `run_backtest`, `summarize`, `backtest_candidate`) — the CLI is now a thin wrapper, and the **Claude-invocable action** is delivered: `strategist.build_prompt` injects a per-candidate backtest line when `claude.backtest_in_prompt` is enabled (default OFF). `report.compact_report` and `report.format_earnings_cycle_report` are the matching renderers. All still an approximation (no spread/slippage; daily marks for the profit-take walk) and fully isolated from the live broker/risk path (the fence — `on_demand.py` is never imported by `engine/`, `execution/`, or sizing). |
| **Campaign chaining (C6)** | **Built (Competitive Phase 4); cost-basis wired live in Phase 6.** `src/storage/campaigns.py` links each CSP→assignment→CC→roll→close sequence for a symbol into one P&L thread (`CampaignRow`). The executor calls `attach_fill_to_campaign` after every fill, which opens a campaign on the first SELL, appends subsequent fills as legs, and auto-closes when buy quantity equals sell quantity (unless assigned). `mark_campaign_assigned(symbol, assignment_price, right, candidate_id)` sets `assigned=True` and computes `adjusted_cost_basis = assignment_price − premium / assigned shares` for share-acquiring (put) assignments (per assigned share since 2026-10-13; it divided by 100 before). **Phase 6 closed a gap:** `mark_campaign_assigned` was previously only called in tests, so adjusted cost basis was never populated in production — the EOD reconciler now calls it for each detected assignment (`eval/assignment.assigned_shorts` surfaces the strike). `adjusted_cost_basis` now also feeds the covered-call gate directly (D5, remediation Task 6): `strategies/covered_call.py` reads a whole-position basis via `campaigns.adjusted_cost_basis_for(symbol, shares_held, avg_cost)` — IBKR's `avg_cost` less the premium of legs before each assignment, over every open assigned campaign — and uses it, falling back to IBKR's `avg_cost` when no open assigned campaign exists, for the `min_strike_vs_basis` comparison, collateral, ROC, breakeven, and the ideal-zone cost basis, so the wheel's already-collected premium affects which strikes are writable rather than being visible only on the `/campaigns` and `/campaigns open` Telegram commands, which still display the wheel P&L thread for each symbol. |
| **Phase 5 disk cache** | **Built.** Fundamentals (`src/analytics/fundamentals.py`) and sentiment (`src/analytics/sentiment.py`) are persisted to SQLite via `FundamentalCacheRow` and `SentimentCacheRow` (`src/storage/models.py`) with an earnings-aware TTL. The cache invalidates daily and on proximity to earnings so stale fundamentals do not leak through a blackout. |
| **ML regime detection, vol forecasting, Postgres migration, local-LLM hybrid** | Future ideas, not started. The FMP/Polygon provider swap is now a config change (Phase 2's `src/data/` abstraction), so the data-backend half of any future migration is a `config/settings.yaml → data.*` edit plus a new backend implementing the Protocols — not a rewrite of every analytics module. |
| **Claude's covered-call event hold and `/ccholds` (withdrawn 2026-10-21)** | **Deliberately not built.** The 2026-10-20 draft let Claude hold a covered call ahead of a Python-verified dated event. Research (spec section 18) did not support holding calls after a past jump, and the operator withdrew it (spec decision 34; plan Task 20 is a removed stub). What exists instead is the deterministic breakout rule, which only pushes strikes out. `tests/test_regime_fence.py::test_no_llm_value_reaches_a_covered_call` keeps any LLM value off a covered call. |
| **Claude power over covered calls, rolls, closes, strikes, prices and exits** | **Deliberately not built, and fenced.** Claude's one say on size is the reduce-only `max_contracts` cut of an auto-opened opening cash-secured put (`regime_limits.claude_cut`); there is no covered-call exception and no LLM value reaches a roll, a close, a strike, a price or an exit (`tests/test_regime_fence.py`). |
| **Dossiers for the spreads book** | **Deliberately not built.** `dossier_symbols` drops the spreads book's underlyings (the wheel and the spreads book never share an underlying); the spreads picker reads the market picture, not dossiers. |
| **News thread: spreads-book impact, IBKR real-time reaction data** | **Deferred.** The news cards' "your book" lines cover the wheel only (spreads legs are excluded from the portfolio snapshot); real-time reaction data via IBKR is out because the news process deliberately holds no IBKR connection. No LLM-derived news signal will ever enter ranking, gating or sizing (spec D3, permanent). |
| **Live trading for the spreads system; flow-based GEX; spreads web pages** | **Deliberately not built.** `src/spreads/service.py::run()` refuses `LIVE_TRADING=true` (shadow/paper only until a separate live plan exists). Intraday flow-based GEX needs a paid vendor feed — the map uses prior-close open interest. The spreads book has no web pages beyond the ledger's Book filter; `scripts.spreads_report` and the Telegram thread are its read side. |
| **E3: the spreads book to SPXW/XSP and SPY to the wheel (risk-envelope plan Task 39)** | **Deferred until its PASS notice.** Runs only after Task 17's cost report sets `spxw_ready` and the SPXW/XSP exchange fees are filled, from a fresh worktree off `main`, with the spreads book flat in SPY. Until then `SPY` stays reserved for the spreads book and `config/universe.yaml` may not hold it. |
| **Research sessions E10 and H5** | **Not built as scripts, on purpose.** The wheel-faithful index-class replay (switch `index_1x`) and the hedge monetisation replay (switch `hedge_monetisation`) are Claude Code research sessions that write an `EnvelopeReportResult` to `data/envelope_reports/`; until they do those switches stay `off` / `none`. |
| **Live trading for the bridge hedge** | **Deliberately not built.** `validate_hedge` refuses every `hedge:` order in live and the manager idles; going live needs its own plan and ruling. The `hedge:claude:` budget is HP, Claude's paper put budget (the third written exception, built in B2 Part 2): paper only, behind the P7 gate, disabled until the operator sets `hedge.hp.enabled`; live stays refused (`hedge_claude_live`). |
| **Stock orders without a tap** | **Deliberately not built (P10).** Repair proposals, trims and de-levers are tap-only at every autonomy level; the one automatic stock path is the Leveraged Entry Signal's TQQQ/SOXL buys and sells (`src/execution/les.py`), paper only, behind `leveraged_entry`. The operator's own `/buy` and `/sell` (the `manual:` source, Run 2 foundations) are tap-only too, and over the 5-point discretionary budget need a second tap and a typed reason. |
| **P5 (c), the live escalation; Plan B (the Mastermind knowledge layer)** | **P5 (c) deferred; Plan B split in two (2026-11-25).** The 15% escalation is paper only and reads `off` in live; P5 (c) is a live precondition with its own plan. **B1 is built** (the fact layer in both reviews, the structured roll review and X1, the measurement substrate, rungs and the blinded audit: see the Built entry of 2026-11-25), merged. **B2 Part 1 is built** (the brief, the check, amendments, the plan cap at R0, the call governor and the probability guardrail: see the Built entry of 2026-12-02, merged; on in this deployment); **B2 Part 2 is built** (HP, Claude's paper put budget, paper only and behind the P7 gate, shipping disabled, and C1, record only: see the Built entry of 2026-12-02 above, merged; the instrument gate was waived and the re-review it owed was done 2026-12-30); B3 (C2-C4, Track D, the L1 promotion) stays deferred. The permanent hard lines (D10) are in `CLAUDE.md`; hard line 12's mechanism, the switch refusal and the rung blockers, is built. |
| **Trade ledger web dashboard** (`/ledger`, `/ledger/trades`, `/ledger/ticker/[symbol]`, `/ledger/import`) | **Built (Tasks 13-16 of docs/superpowers/plans/2026-10-05-trade-ledger.md, on `feat/trade-ledger`).** Overview (tiles, cumulative-P&L curve, monthly bars, ticker table), the filterable trades table with CSV export and a trade panel that edits annotations (`ledger_annotate`), the per-ticker drill-down (wheel cost-basis walk, lots, dividends, every trade) and the import page (CSV upload via `ledger_import`, feed status, corporate actions with a mark-reviewed button, import history). All reads go through `GET /ledger/*`; all writes through the command queue. See `web/CLAUDE.md`/`ARCHITECTURE.md` `web/`. |
| **Trade ledger fence test** (`tests/test_web_fence.py::test_the_trading_path_never_imports_the_ledger`, `::test_the_ledger_never_imports_the_enrichment_layer`, `::test_only_the_ledger_package_writes_the_ledger_tables`) | **Built (Task 17 Step 1).** Asserts `engine/`/`execution/`/`strategies/` never import `src.ledger` or `trade_ledger`, `src/ledger/` imports nothing from `src.claude`, and only `src/ledger/` (plus the ORM definitions in `models.py`) constructs the six ledger-table rows. `test_reporting_never_writes_anything` separately covers `trade_ledger.py`'s no-writes rule. |
(Its operator to-dos, the private-config copies and the restart, are done.) |

---

## Built (2026-12-15 — full-system audit fixes, Section A: broker-confirmed order state)

Plan `docs/superpowers/plans/2026-12-15-full-system-audit-fixes.md` Tasks 1-6 (audit findings S-1: A3-F01, A4-F01, A3-F03,
A4-F04, A9-F02; and A3-F02, A3-F06, A3-F11, O1-F02, O4-F09), built on `fix/audit-A`; merged to `main` and restarted 2026-12-16.

- **Task 1 — `src/ibkr/order_state.py::settle_terminal`.** The one routine that confirms an order is gone with the
  broker's own open-order list before any executor records it cancelled or rejected (ruling R-1: an order the broker cannot
  confirm gone stays `submitted`, or `partial` with a fill, and the operator is told). Tasks 2-4 wire it into the entry,
  roll, close, spreads and hedge executors.
- **Task 2 — the entry executor (`src/execution/executor.py::execute_candidate`).** The timeout no longer cancels, sleeps
  and records: it hands the trade to `settle_terminal`, and a not-completely-filled order is recorded `cancelled` or
  `rejected` only when the broker confirms it gone. Unconfirmed: the row stays `submitted` (`partial` with a part fill, the
  fill still booked), its detail starts `cancel not confirmed`, one Telegram line goes out. The re-price re-checks
  `trade.isDone()` after the awaited requote, so a fill that lands while the quote is fetched is never "modified" (A3-F02).
  An exception after `placeOrder` keeps the row `submitted` and writes the broker's order id (A3-F11, O1-F02: it used to
  read `rejected`, which let the next scan queue a duplicate). An exception before `placeOrder` is still `rejected`.
  A `submitted` row left this way is ended by Task 6's resolver and a part fill is topped up by Task 5's recovery.
- **Task 5 — fill recovery that knows about rolls and part fills (`src/execution/reconciliation.py::reconcile_orphan_fills`).**
  A3-F03: a recovered roll used to book one blended `SELL` for its two executions (the sale of the new short and the
  buy-back of the old one are two contracts), and an order-id match skipped the contract check entirely. Now the
  execution must be on the order's contract and side whatever its id says (`_exec_matches_candidate`), and a roll
  (snapshot `roll_from`) is recovered leg by leg: a `SELL` under the roll candidate from the new leg's executions and
  a `BUY` under the short it closed (`roll_from.candidate_id`, else the system short on that contract, else the
  synthetic `roll-close:` id; `close_reason=roll`) from the old leg's. O4-F09 and R-1: a `partial` entry or roll is no
  longer skipped. What its FillRows already hold is subtracted by quantity, oldest execution first (the executor books
  one FillRow per fill and keeps only the last `execId` on it, so ids cannot say what is in), the rest is booked as new
  FillRows from the executions' own prices, and the row becomes `filled` once its approved quantity (both legs, for a
  roll) is in; a replay adds nothing. A top-up takes only executions of this very order id placed no earlier than the
  order (a reused id after a Gateway restart is another order's) and only for rows from the last 7 days. A roll whose
  other leg is not yet seen is `partial` until it is. Also: `reconciliation._STOCK_PREFIXES` now lists `manual:` as
  `stock_orders.STOCK_REF_PREFIXES` does, so a manual stock order that died before `placeOrder` is rejected, not
  reset to `queued` for the option poll to read as a candidate. *Not done:* a `partial` **close** is not topped up here (Section B). **Resolved 2026-12-30:** a close's later fill is booked too.
- **Task 6 — stale `submitted` rows (`reconciliation.resolve_stale_submitted`, run at the end of `reconcile_orphan_fills`,
  so after the recovery).** An entry or roll still `submitted` from an earlier ET day is moved to `cancelled` (detail
  `not at broker (stale)`) only when it has no fill, none of the broker's executions carries its id and underlying
  (an execution it could not place leaves it alone), and the broker's open orders (`order_state.broker_lists_order`)
  were read and do not list it. A broker that lists it, or cannot be read (the pass stops at the first unreadable
  answer), leaves it; so do today's rows, stock rows (`repair:` / `les:` / `manual:`, which keep
  `resolve_stale_stock_orders`), closes (`_recover_close_fill`) and `partial` rows (but see the Section K review below:
  a `partial` row with an unconfirmed cancel is now settled the same way). Until now such a row, which the
  executors now leave `submitted` when the cancel cannot be confirmed, would have blocked a second order on its
  candidate for good. *Known limit* (the one the close path has): `reqExecutions` reaches back only a few sessions, so a
  row that filled while the process was down the whole time ends `cancelled`; the trade ledger (Flex / CSV) holds the
  true fill.
- **Task 3 — the roll and close executors (`roll_executor.execute_roll`, `position_manager.close_short_position`).**
  Same rule as the entry path. The timeout and the walk/re-price no longer cancel-and-record on the library's word:
  `settle_terminal` cancels what is working and asks the broker's open orders, and a roll or close that is not
  completely filled is recorded `cancelled` / `rejected` only when the broker confirms it gone. Unconfirmed, the
  row stays `submitted` (`partial` with a part fill, both roll legs still booked), its detail starts `cancel not
  confirmed`, and one Telegram line goes out (the roll to its chat; a close, which has no chat, to the account
  thread through `send_notice`). A `submitted` roll row keeps `pending_roll_approval_for` truthy, so the monitor
  cannot propose a second roll of the same short, and `_close_blocked` keeps a second buy-to-close from going out
  (the HIMS 2026-10-23 and `Error 103` shape). A close's `CloseResult` is `working` / `cancel_not_confirmed` in
  that case (`partial` with the same detail when part filled); its callers already read `working` as "did not
  fill, check IBKR", and the approval service was left untouched (Section C edits it). The close's re-price also
  re-checks `trade.isDone()` after the awaited requote (A3-F02; the roll's walk has no await between its check
  and the modify). An exception after `placeOrder` keeps a roll `submitted` with the broker's order id (the close
  already did); only an exception before placement reads `rejected`.
- **Task 4 — the spreads and hedge executors (`src/spreads/executor.py::_work`, `src/hedge/executor.py::_work` / `_record`).**
  Same rule. A ladder step (spreads) or chase step (hedge) that the broker refuses reads Cancelled in ib_async while
  the combo is live; both executors used to report it as a plain cancel (A4-F01, A4-F04), so the spreads service
  could send a second spread and the hedge manager a second order on the same position. Each now hands a
  not-completely-filled order to `settle_terminal`. Spreads: confirmed gone is the ordinary `not_filled` / part
  fill; still listed (or unreadable) is the new `UNRESOLVED` reason `modify_rejected_live` when the library had
  already read the order done, else `cancel_unconfirmed`, with the existing block on entries and the alert; its
  watch keeps booking a later fill although ib_async reads the trade Cancelled. `SpreadExecutor` takes a
  `cancel_wait_seconds` (5.0, the library wait; tests shorten it). Hedge: an unconfirmed order is recorded
  `working` (detail `cancel not confirmed…`) and a lagging fill list is left to `resolve_working` until the broker
  confirms the order over.

## Built (2026-12-15 — full-system audit fixes, Section B: the breaker sees closes; a partial close can finish)

Plan Tasks 7-8 (A4-F02, O2-F04; A4-F03, A3-F08, A11-F03, O1-F03), built on `fix/audit-B`, stacked on `fix/audit-A`; merged to `main` and restarted 2026-12-16.

- **Task 7 — the daily leg counts realised closes (`circuit_breakers._closing_fills_today`, `_mark_delta`).** A close's
  BUY fill is filed under the open short's candidate id (the synthetic `close:` id stays on the `OrderRow`), so the
  `close:` filter found no production close and a loss exit, a manual close or a capital release could never push the 3%
  line (the drawdown leg, which reads net liquidation, still saw it). The fills are now found through the candidate's
  contract (a `close:` id on a fill, for a short the system never sold, is read from the id), keyed by contract. A
  holding still held but reduced contributes `unrealised now - baseline x share kept` and the part bought back
  contributes `(fill - baseline mark) x contracts bought back`, so a part-close reads as the loss or gain it realised
  and not as a gain. O2-F04: after a missed EOD the baseline can be several sessions old; the halt reason now ends
  `; measured from the YYYY-MM-DD snapshot, not the last session` when the baseline is older than the previous
  session (`storage.positions.latest_position_snapshot_date`). *Not changed:* the baseline is still the EOD
  position snapshot (the spec's alternative, the monitor's last portfolio snapshot, is not built); a roll's buy
  leg and an assignment stay neutral unless a BUY fill is on file.
- **Task 8 — a part-closed short can be finished, and is booked as part closed
  (`position_manager._close_blocked`, `reporting/legs.classify_outcome`, `reporting/pnl.build_legs`).** A buy-to-close
  that filled part of a short and ended `partial` used to block every later close of the rest (profit-take, loss exit,
  capital release, the Close button all answered "already working"). Now a `partial` close frees the remainder only when
  the broker confirmed it done (its detail does not start `cancel not confirmed`, Section A's marker for an order that
  may still fill) **and** the position passed in shows no more contracts than the fills say are still short; a stale
  position list, an unconfirmed partial, a working roll of the same short (O1-F03: the roll's order row carries the new
  leg's id, so the close's own id never saw it) and any QUEUED/SUBMITTED or FILLED close still block. The remainder is
  closed for the position's own size, never more than the broker holds. Reporting (A11-F03, ruling R-3): a leg with
  fewer contracts bought back than sold is `still_open` (it read `closed_early` with the whole premium realised: sell 7
  at 1.00, buy 2 at 0.40 booked 620, not 120). `PnlLeg.contracts` is the part still open, `closed_contracts` /
  `closed_realized_pnl` carry the closed part, and `net_pnl` stays `None`, so the closed-trade lists, the win rate and
  the calendar do not count it until the whole leg ends; the verdict ledger row gets no realised figure meanwhile.
  *Known limits:* a `partial` close whose cancel was never confirmed blocks the rest of the short for the rest of its
  ET day (from the next session the stale resolver settles it from the broker: Section K review), and a short
  the system never sold has no ledger to check a partial against, so it stays blocked after a part close. A part-closed
  leg's realised part is not in the month's pay or the calendar until the leg ends.

## Built (2026-12-15 — full-system audit fixes, Section C: the order loop and the controls)

Plan Tasks 9-13 (A4-F06, A3-F13; O1-F01; A3-F04; A3-F07, A3-F09, A3-F10; A7-F01, A3-F05, A7-F10), built on `fix/audit-C`,
stacked on `fix/audit-B`; merged to `main` and restarted 2026-12-16.

- **Task 9 — the loss breakers run every cycle (`approval.run_breaker_check`).** `evaluate_breakers` used to run only
  after the order pass found something QUEUED, so a daily-loss or drawdown breach on a quiet day set no halt and sent no
  alert until an order was queued (entries were still protected: the check ran just before sending). The check is now a
  function of its own, called by every order pass (unchanged behaviour) and once per intraday cycle after the loss-exit
  step (`_intraday_scan_loop`; skipped while already halted, a failed read is logged and the cycle goes on). The slow
  breaker and the escalation check are unchanged (the scan evaluates them).

- **Task 10 — a covered call and a share sale see each other (O1-F01).** The stock sell gate counted only the short calls
  already in the broker's positions and the send-time covered-call re-check counted only positions and its own pass, so a
  `/sell` (or a repair trim) sent while a covered call worked, or a call sent while a sale worked, could both pass and
  leave a naked call. `storage/orders.py` gains `working_stock_sell_shares` and `working_short_call_contracts`
  (QUEUED, SUBMITTED, or PARTIAL whose cancel is unconfirmed; a partial whose rest the broker confirmed cancelled has
  nothing in flight and counts none); `validate_stock_order(..., working_calls=)` adds the calls to the open ones
  (`stock_sell_uncovers_call`, LES sells included) and `uncovered_call_capacity` subtracts both. *Known limit:* the two
  checks are still read-then-act, not atomic; a tap landing in the same instant as the send can pass both.

- **Task 11 — the order loop never waits on its own write lock (A3-F04).** `process_queued_orders` opened one write
  session for its whole classification and, inside it, called `record_outcome` and `get_fundamental_stats`, each of which
  opens its own session: after the first flush the second waited out SQLite's 30 s busy timeout on the event loop
  (seen 2026-09-14 and 2026-10-15). Earnings dates are now read before the session opens
  (`_earnings_for_queue`; an order queued after that read waits for the next poll) and the outcome records are
  collected and written after it closes.

- **Task 12 — the kill switch binds, and `/halt` says whether it was stored (A3-F07, A3-F09, A3-F10; ruling R-4,
  confirmed by the operator 2026-12-16).** (1) `process_queued_orders` re-reads the halt before **every** send: an order
  claimed before a `/halt` or a breaker went back to `queued` (detail `halted before send`) instead of being sent minutes
  later; a breaker halt still lets a queued **roll** through (the 2026-10-15 ruling), an operator `/halt` stops rolls too.
  (2) `validate_stock_order(..., halted=)`: while halted every stock **buy** is refused (`halted`: `/buy`, repair buys, LES
  buys) and every stock **sell** is let through (LES trend-break sells, repair trims, `/sell`); both stock gates pass
  `is_halted()`. (3) `set_halted` writes its three keys in one transaction, reads them back and raises `HaltNotStored`;
  `/halt` and `/resume` reply `NOT stored` on it, the web `halt`/`resume` commands fail instead of reading `applied`, and
  a breaker trip that cannot be stored still stops its own pass and says so in the alert. `is_halted()` now fails
  **closed**: an unreadable store reads as halted, with an error line (the web banner and the book-facts display also
  read it, so an unreadable store shows as halted there). (4) The Close button runs its buy-to-close as a task, so
  `/halt` is not queued behind a close that waits for its fill. *Not changed:* `execute_candidate` itself does not
  re-read the halt (the pass's per-order check is the one before `placeOrder`); `/buy` and `/sell` confirmations in
  flight when a halt lands are re-gated at send time, which now refuses a buy. *Known limit:* a `/halt` taken while a
  reprice loop is already working an order does not cancel that working order.

- **Task 13 — repair cards can send, once (A7-F01, A3-F05, A7-F10).** The covered-call overlay's `ApprovalRow` was built
  with no `expires_at`, and `process_queued_orders` cancels an approval with none as "Approval missing TTL": a tapped
  overlay (the first repair tool for a book over its limit) was always cancelled, after the card had said "Approved -
  queued for execution". It now carries `approval.ttl_minutes` from the tap, so **the overlay can send** (re-gated on a
  fresh quote at send time, as any covered call; still never sent without the tap). A second Approve tap on a trim or
  de-lever started a second execution (a de-lever's second sell could run while the twin buy waited); the handler now
  acts only when its own tap made the pending-to-approved move (`RepairTap.approved_now`). No repair proposal has ever
  been sent in production (0 rows), so nothing already live changes.

## Built (2026-12-15 — full-system audit fixes, Section D: bounded IBKR awaits and a stuck intraday step)

Plan Tasks 14-15 (O4-F05, A4-F05, O4-F10; ruling R-5), built on `fix/audit-D`, stacked on `fix/audit-C`; merged to `main` and restarted 2026-12-16. 

- **Task 14 — no bare IBKR await.** ib_async's `RequestTimeout` does not cover the `*Async` calls, so a Gateway that stayed
  connected and stopped answering parked one intraday cycle for 2.5 trading hours (2026-12-11/14) and killed two EOD runs
  at the IV step. `src/ibkr/contracts.py` gains `bounded()` and `qualify_one_async()` (20 s, module constants); every
  `qualifyContractsAsync`, `reqSecDefOptParamsAsync` and `accountSummaryAsync` under `src/` now uses them or an
  `asyncio.wait_for`, and a timeout takes the path an empty answer already takes (no order is sent, no unqualified contract
  is carried on with). `tests/test_bounded_ibkr.py::test_no_bare_ibkr_awaits_remain` (an `ast` walk) keeps it so. The
  per-fetch account line is DEBUG and carries no account id (O4-F10).
- **Task 15 — a stuck intraday step cannot stop the rest (R-5).** `scheduler.intraday_step_timeout_minutes` (12). A read-only
  step (hedge quote capture, fill reconciliation, the position audit, the pre-scan data-farm probe) past it is cancelled with
  one alert and the cycle goes on; a step that may have an order in flight (profit-take, loss exit, the breaker check,
  capital release, the hedge cycle, HP, LES, the Mastermind triggers) is never cancelled, it posts one "overdue" alert and is
  awaited to its end. There is no automatic process restart. *Known limits:* an *overdue* step that really never returns
  still holds its cycle (with Task 14 every IBKR await inside it is bounded, so this should need a hang outside IBKR);
  the scan itself is spawned as a task and was never awaited by the loop; the watchdog's `scan_loop` alert is unchanged.

## Built (2026-12-16 — full-system audit fixes, Section E: what Claude is told)

Tasks 16-18 of `docs/superpowers/plans/2026-12-15-full-system-audit-fixes.md` (audit findings A5-F01 and
O3-F08, A5-F02 and A6-F04, A5-F03 and A1-F03's warning). Prompt text and one fact block only: no gate, size,
price or cut rule moved (R-8).

- **Universe table (D-1).** `strategist.universe_context(names)` replaces the hand-typed `_UNIVERSE_CONTEXT`. It lists
  only the names under review: their hand-written tier and risk prose (`_NAME_PROSE`, which states no membership; a
  test pins that) and a membership line rendered from `effective_universe()` at build time (`in would_own` and
  ACTIVELY_WHEELING or DIP-WATCH, `NOT in would_own: CC only`, or `membership unavailable`). The old table called ASTS
  "CC ONLY" while the universe held it in `would_own`, and Claude cut two ASTS puts to zero on it. Adding or removing a
  ticker no longer needs a strategist edit for membership (the CLAUDE.md doc-update row says so).
- **Trial lots (D-2).** A `premium_trial` candidate gets its own `F7` naming the waived fair-value floor and IV/RV
  minimum instead of "passed ... fair value, IV". Whether the cut applies to trial lots is unchanged (R-8: Stage 4).
- **Stale market state (D-4).** `market_state.build_market_block`: a regime record taken before the close of the newest
  session the block shows is dated in its line and named `regime record (stale)` in the note; every `rv_iv.*` line
  prints its stored IV's date, and when that IV is more than one session older than the newest close the ratio is left
  out and the note names `<SYM> implied vol (stale)`. (Why IV history stopped on 2026-12-09 is Task 25's.)
- **Operator:** needs `./ibkr restart` (trading service and the Mastermind run pick it up). `PROMPT_VERSION` is now
  `2026-12-16.1` and `market_state.py` is in `fact_context.CONTEXT_MODULES`, so **merging this section opens a new B1
  measurement window and a new `plan_cap` window (R-7)**: merge Sections E's three commits as one change and record the
  merge date in the plan's Progress log. The pre-registration files are untouched (a change there is a new version file).

## Built (2026-12-16 — full-system audit fixes, Section F: the cut breaker counts names)

Plan Task 19 (A2-F01, A6-F01; ruling R-6, confirmed by the operator), built on `fix/audit-F` stacked on `fix/audit-C`;
merged to `main` and restarted 2026-12-16. 

- **The daily breaker's unit is the name, not the strike (`src/notify/sender.py`).** Claude's cut breaker used to count
  candidate ids, so one name re-proposed at four strikes and cut to zero each time tripped it, and the veto then went
  off for every name for the rest of the day (the lot Claude rejected was sent). `_CutDay` now holds `reviewed_names`
  (underlyings of the Claude-CLI-reviewed auto CSPs) and `zeroed_by_name` (underlying -> its zeroed candidate ids);
  `_cut_may_apply` hands `cut_applies` the number of names other than the candidate's own with a zeroed candidate and
  the number of reviewed names other than its own. Unchanged: the thresholds (`breaker_min` 4, `breaker_pct` 50), the
  alert-once behaviour, a cut already counted not blocking itself, `regime_limits.cut_applies`, the rung and `apply_live`.
- **State compatibility.** The `claude_cut_state` setting gains `reviewed_names`. A state saved by the old code the same
  ET day (ids only) loads: each id maps to its underlying through today's `claude_cut` rows, any other id stands in as
  its own name (the old count), so nothing raises and the breaker is never weaker than before on the upgrade day. A
  state from another day resets as before; an unreadable record still means no cut applies.

## Built (2026-12-16 — full-system audit fixes, Section G: data that drives decisions)

Plan Tasks 20-22 (A1-F02, A1-F01 in part, A7-F02, A10-F01; rulings R-9, R-10), built on `fix/audit-G`, stacked on
`fix/audit-D`; merged to `main` and restarted 2026-12-16. The operator to-dos at the end of this block are done.

- **Task 20 — live IV is compared like with like (R-9).** `OptionQuote.iv_source` (`"ibkr"` default, `"yahoo"` only where
  `_enrich_greeks_yf` filled an IV that was missing); `_atm_iv_at_30d` skips Yahoo's. `get_iv_stats` uses a live ATM IV only
  below `stored x iv.live_band_ratio` (1.5; committed in `config/examples/risk_limits.yaml`, **absent from the operator's
  private `risk_limits.yaml` until they add it, and an absent key means no band**) of the last stored IV; above it the
  stored IV stands and a warning is logged. **The band is one-sided** (operator ruling 2026-12-16 in the Section K review,
  changing R-9's symmetric text): a live IV far below the stored one is a real IV crush and is used, because falling back
  to the older, higher stored IV would raise the IV rank and IV/RV ratio and could pass an entry floor the live IV fails. *Accepted in paper (A1-F01; 2026-12-30):* the Yahoo share of quotes is unchanged (38-62%), but 220 of the 284 entry and roll orders since 2026-09-30 carried IBKR's own greeks;
  whether a longer wait for IBKR greeks would help on this account is untested, and the delta gate, `prob_otm` and the
  assignment-safety score still read Yahoo deltas in paper (live refuses them at send, `live_greeks_required`). *Also
  unchanged:* the chain never reaches 30 days, so the interpolation still falls to the longest scanned expiry
  (`dte_max: 28`); `_chain_stats` (term slope, skew) still reads every quote's IV, Yahoo's included.
- **Task 21 — a split re-fetches the history (A7-F02).** The daily tail fetch compares its closes with the stored ones on
  the dates both hold (at least two; median relative difference over `_SPLIT_MISMATCH` = 2%); past it
  `price_data.refetch_history` replaces the symbol's whole history with a fresh year in one transaction
  (`price_history.replace_bars`, the only path that rewrites a settled bar), and a re-fetch under 30 settled bars changes
  nothing. `python -m scripts.backfill_prices --refetch SYMBOL` does it by hand. *Limits:* a split is noticed only on a day
  that fetches a tail (a current store makes no fetch until the next session); other caches in a running process (technicals,
  beta inputs) keep the old series until the next day or a restart; the CRWD rows were read on 2026-12-30 and show no split jump.
- **Task 22 — shares the ledger cannot yet explain still count as risk (A10-F01, R-10).** On a name the value book also
  holds, the broker's shares that no ledger row explains (a Friday assignment before Monday's Flex pull: broker 107, W 0,
  value 7) used to leave the wheel's view and with it the envelope (S10_gross, U_ew), the ticker caps and the breakers.
  `wheel_view` now adds one `PositionSnapshot(risk_only=True)` line for them (`Attribution.risk_only`). Readers that measure
  risk see it; every reader that sells, trims or writes a call skips it (the classification is in `ARCHITECTURE.md`'s
  `PositionSnapshot` row). *Limits:* a risk-only line also shows as an extra stock line on the Telegram portfolio cards and
  is merged into one stock row on the web Portfolio page; the daily-loss leg's mark delta sums the two lines of a name, so
  the shares moving to the wheel line when the ledger catches up change nothing. With value.db unreadable the fail-closed
  rule is wider than the plan's text: the wheel's own ledger shares that the view drops (the broker disagrees with W) also
  stay in risk as risk-only, so no held share disappears from a risk measure. `scripts/healthcheck.py` and the value process
  read the account truth (`include_value=True`) and see no such line.
- **Operator to-dos after the merge, all done (checked 2026-12-30: the band is in the private config and CRWD's stored closes show no split jump):** `./ibkr restart` (the trading and spreads services); add `live_band_ratio: 1.5` under
  `iv:` in the private `config/risk_limits.yaml` (without it there is no band); then `python -m scripts.backfill_prices
  --refetch CRWD` once, and read CRWD's split rows to confirm the old closes were on the pre-split basis
  (`sqlite3 "file:data/income_system.db?mode=ro" "select obs_date, close from price_history where symbol='CRWD' and
  obs_date between '2026-06-23' and '2026-06-26'"` should show the 4:1 jump before the re-fetch and none after).

## Built (2026-12-16 — full-system audit fixes, Section H: news failures are failures)

**A CLI error reply is not an answer (Task 23, A8-F01).** `src/claude/parser.py::_unwrap_cli` returns None for an
envelope with `is_error: true` (its `result` is the CLI's message, not the model's reply), so `_run_cli_outcome` reports
`bad_envelope` and the news chain falls back to Ollama; the strategist review, the roll review and the EOD journal
parsers read the same None as their existing "no review / no narrative" fallback. `news.explain.validated_call` no
longer turns a reply with no JSON object into an all-defaults answer: it retries once with the problem shown, then
fails. `TriageOutput.items`, `PictureDraft.stories` and `DigestReads.items` are required, so `{}` is a failure and
only an explicit `[]` is "nothing found".

**Keep polling until a release's actual arrives (Task 24, A8-F02; R-17).** New key `news.sources.econ_pending_poll_seconds`
(120, in `config/examples/news.yaml`; the private `news.yaml` falls back to the code default). `Collector.has_pending_actual(now,
max_late_minutes)` (pure, one local read) is true while a released event that carries a number lacks its actual and is
younger than `alerts.macro_max_late_minutes`; `NewsService._econ_interval` then polls at that interval instead of the
hourly one, and falls back to the slow interval after the late window, so a release that never prints does not poll
every two minutes forever. FOMC on 28 October and 9 December first showed up 221 minutes after release and was dropped.

**Restart.** Section H needs only the news service restarted.

---

## Built (2026-12-16 — full-system audit fixes, Section I: missed sessions and the watchdog)

Plan Tasks 25-27 (O2-F01, A6-F02, A4-F05, A1-F03, A7-F03, O4-F03, A6-F03, O2-F05, A13-F04, A13-F03; rulings R-11, R-12,
R-16), built on `fix/audit-I`, stacked on `fix/audit-D`; merged to `main` and restarted 2026-12-16. 

- **Task 25 — the EOD catches up and is retried once (R-11).** The daily IV request is `"10 D"` and stores every bar not
  already stored (a killed run's hole is back-filled). The next run lists the *trading* sessions since the last completed
  run (`eod_report.missed_sessions`: weekends and holidays are no miss), records each one's decision episodes before
  today's, and names them in the EOD message. **Mandate, canary, gate and journal rows for a missed day are not
  reconstructed** (they need that day's book). The launcher runs a killed or non-zero EOD once more the same ET day, not
  before 20 minutes after it failed; a second failure is not retried (`data/eod_scheduler_state.json` gains `retried_on` and
  `failed_at`; an old file loads). *Known limits:* a gap longer than ten sessions is not fully back-filled (the IV request);
  a launcher restart that stops a running EOD is not counted as a failure and is not retried.
- **Task 26 — a killed brief is retried; a killed run is closed (R-12).** `_supervise_oneshot` returns a third value (killed).
  A brief that was killed, or whose `mm_runs` record reads `missing` once it exits, is spawned once more the same plan day
  while that day's check time (the code's own `mastermind.check_time`, 08:45 ET) is still ahead; `brief_retry` in
  `data/mastermind_scheduler_state.json` records the spent retry (a second failure, or a launcher restart, runs no third).
  `governor.close_stale_runs` (called by `open_run`) closes a run still `running` past `run_timeout_minutes` as `missing`,
  cause `killed`. `brief_view.run_status(day, kind)` is new. *Known limits:* a retry is a fresh governor budget
  (`1 + brief_retries` calls, because `calls_left` does not subtract earlier attempts), so a brief that fails twice in one
  process and is retried can make up to four calls that day; a killed run's row is closed by the next run, so it reads
  `running` until then.
- **Task 27 — the watchdog sees the rest (R-16; A13-F04, A13-F03 folded).** Four new checks (`api_port`, `spreads`,
  `mastermind_brief`, `restarts`): the spreads service beats `spread_flags[heartbeat]` (at most once a minute, any tick of a
  trading day) and the watchdog reads it through `spreads_view.heartbeat_at` in RTH while spreads is enabled and not live; the
  brief check reads `brief_view.run_status`; the launcher appends each service restart to `data/launcher_restarts.json`
  (`src/common/launcher_restarts.py`, new) and `restarts` alerts at `watchdog.restart_alert_count` (5) in an hour; a watchdog
  run more than `watchdog.gap_alert_minutes` (30) after the previous posts "watchdog was not running from X to Y" once (the
  previous run's time is kept in `data/watchdog_state.json`, the watchdog's existing state file). `eod_check` compares
  `eod_completed` with the newest trading session whose report is due, not with today, so a missed session no longer turns
  "ok" at midnight ET or on a weekend (the false "recovered: eod"). The two new `watchdog:` keys are in `WatchdogCfg` and
  `config/examples/settings.yaml`; the private `config/settings.yaml` is untouched (code defaults apply). *Known limits:*
  the 08:45 check, the amendments, the research worker, the community scan and the value command drain are still not watched; (since 2026-12-30 the 08:45 check and the value command drain are: `mastermind_check`, `value_drain`) `api_port` is always checked, so a fork run with `--no-api` would alert; a missed past session keeps `eod` failing
  (hourly) over a weekend until an EOD completes; the restart count sees only restarts by the launcher (not a launchd
  restart of the launcher itself).

## Built (2026-12-16 — full-system audit fixes, Section J: logs, backups and reported numbers)

Plan Tasks 28-31 (A13-F01, A13-F02, A13-F07, A11-F01, A12-F02, A11-F02; rulings R-13, R-14, R-15), built on `fix/audit-J`,
stacked on `fix/audit-I`; merged to `main` and restarted 2026-12-16. Still open: the operator names an off-disk backup destination (R-13), or says there is none (register, item 2).

- **One log file per process (Task 28).** `setup_logging(process)` writes `logs/system-<process>.log` (5 MB x 5) for the
  names the entrypoints now pass: `approval`, `monitor`, `api`, `research`, `spreads`, `news`, `value`, `eod`, `mastermind`,
  `community` and `launcher`. A process that names none (a one-off script) keeps `logs/system.log`; a test run `logs/test.log`.
  Import-time `get_logger()` calls configure logging before `main()` can name itself, so a later named call rebuilds the
  handlers once. The launcher rotates each service's captured `logs/<service>.log` when its child starts and the file is
  over 10 MB, keeping five (`.1` to `.5`). The old shared `logs/system.log` is no longer written to; delete it when done.
  `scripts/claude_usage.py` reads every `*.log*` and was unchanged apart from its docstring.
- **Every store is backed up, early (Task 29).** `maintenance.backup_all_stores(keep=7)` snapshots `income_system.db`,
  `spreads.db`, `value.db`, `mastermind.db` and `news.db` with SQLite's online backup API into `data/backups/<store>_<stamp>.db`.
  The EOD run calls it before the IBKR connect and again at step 9, so **seven kept each means the newest seven snapshots
  per store, about three and a half days at two a day.** A missing store is skipped; a failing one is logged and the others
  still run (the EOD message does not mention a failed snapshot: it posts no warnings list for this). **Disk estimate to apply:
  stores x 7 x each store's size = 5 x 7 x size, so 35 x the average store.** Read `du -sh data/*.db` and multiply; the data
  volume has been tight before. **The off-disk copy waits for the operator:** no code copies off the disk until a destination
  is named (R-13).
- **Boundary sales are not Run 2 profit (Task 30).** `share_origin.stock_flows(since, until)` now covers `(since, until]`.
  `open_lots(as_of=since)` already holds an execution at the boundary instant, so the flow counted it a second time.
  The other time comparisons in the module (`_replay`'s `trade_time <= as_of`, `at <= as_of`, and `f.at <= until`) keep
  the inclusive upper end, which is the consistent half.
- **Live fills carry their real time (Task 31, traced).** `fill_to_execution` takes `Fill.time` (UTC, aware) when present
  instead of `Execution.time`, the gateway's zoneless clock that ib_async reads in the host's zone. A Flex row for the same
  exec id now overwrites `trade_time` and `trade_date` (`ingest._upsert_execution`); a CSV row does not; rows older than the
  Flex window are left as they are. Rows already stored keep their old time until a Flex statement covers them.

## Built (2026-12-16 — full-system audit fixes, Section K: the whole-branch review's fixes)

Fixes from the Opus review of the integrated branch `fix/audit-integrated` (Sections A to J merged); merged to `main` and restarted 2026-12-16.

- **No row stays "cancel not confirmed" for good.** A `partial` row whose detail starts `cancel not confirmed` (an entry,
  a roll or a close the executors left so because the rest may still fill, R-1) was never re-read: a part close kept
  `_close_blocked` refusing every later close of the rest of the short (profit-take, loss exit, the Close button), and a
  part-filled covered call kept its unfilled contracts in `working_short_call_contracts`, so a share sale of the name was
  refused. `resolve_stale_submitted` now settles such a row from an earlier ET day by the same rule as a stale
  `submitted` one (no execution of its id and underlying, the open orders read and not listing it): the fill stands, the
  state stays `partial`, the detail becomes `partial; the rest is not at the broker (stale)`. `reconcile_orphan_fills`
  reaches the resolver even when it has nothing to recover (a part close is never a recovery candidate). And a
  `submitted` row that reconciliation finds part-filled keeps the marker on its new `partial` detail, so the rest still
  counts as working (O1-F01) until the resolver hears from the broker. *Known limit:* a part close's later fill of the rest is still not booked (closes are not topped up); the next close is sized from the broker's position. **Resolved 2026-12-30:** it is booked now, by the same top-up the entries use.
- **The live-IV band is one-sided (changes R-9; operator ruling 2026-12-16).** R-9 as first confirmed was symmetric
  (`[stored / 1.5, stored x 1.5]`). The review found that a live IV more than a third below the stored one (an
  earnings IV crush at the open) fell back to the older, higher stored IV, which raised both the IV rank and the
  IV/RV ratio and could pass the two entry floors the live IV fails. Now only an upward spike (live above stored x
  `iv.live_band_ratio`) falls back to the stored IV; a live IV below it is always used, so a wrong low reading can only
  make those floors stricter. The premium, fair-value and return-on-capital gates were never affected.

## Built (2026-12-22 — week review fixes, Section A: safe restart)

- **`./ibkr restart` validates the config before it stops anything (O-7, Task 1).** A bad `config/spreads.yaml` made `stop`
  raise, `set -e` skipped `start` and every service stayed stopped. `restart` now runs `python -m scripts.launchd
  check-config` first: a config that does not load prints `config error: <one line>` and the restart is refused with
  nothing stopped (R-2: only that refuses; a mistyped feature block prints `warning: <block>: <problem>` and does not).
  Once the config loads, `restart` starts even when `stop` returned non-zero (R-1), printing the stop failure first.
- **`stop` never depends on a valid config (O-7, Task 2).** The gateway restarter that `stop` builds for a loaded
  `com.ibkr.gateway` used to call `get_config()`, so a bad YAML raised partway through the stop. On any failure it now logs
  one warning and builds from `settings.yaml`'s `gateway_recovery` and `ibkr` blocks alone (paper port unless `LIVE_TRADING`
  is true; shipped defaults if even those do not read).
- **To apply:** merge, then `./ibkr restart` (the launcher itself is the change; no private config key).

## Built (2026-12-22 — week review fixes, Section B: lot quality)

Operator rulings R-3 and R-7 (`docs/superpowers/specs/2026-12-22-week-review-after-audit-design.md` §9.5): every rule below only
refuses, reorders or lowers a limit; none raises a size, a count or a limit. A new key left out of a private config reads the
value shown here, because it can only refuse.

- **An opening put's spread is capped at 8% (R1a, Task 3).** `cash_secured_put.max_spread_pct` (8.0; absent = no put-only cap)
  adds `illiquid_spread_wide` in the CSP generator and, mirrored from the card's frozen bid and ask, in
  `risk_engine.validate_candidates`. Covered calls and rolls keep the global 10%. The percentage is worked out in one place,
  `analytics/liquidity.csp_spread_pct`.
- **A trial lot must be liquid (R1b, Task 3).** `premium_trial.max_spread_pct` (6.0, `PremiumTrialCfg`, in its `KEYS`): the sizer
  tags no trial lot on a wider or unknown spread and `covers()` refuses one, so the card and the gate agree. A bad value switches
  only the trial off.
- **An opening put's card sits a margin inside the delta band (R2, Task 4).** `cash_secured_put.delta_edge_margin` (0.015) and
  `delta_edge_margin_non_ibkr` (0.025; absent = 0.0, the plain band): the generator and `validate_candidates` hold an opening
  put's delta to `delta_min + m <= |delta| <= delta_max - m` (reason stays `delta_out_of_range`), `m` by the card's
  `greeks_source` (`strategies/_evaluation.delta_margin`). Covered calls, rolls and sleeve lots keep the plain band, and
  `validate_live_quote` keeps it too, so the three send rejections that sat within 0.012 of a band edge are not sent.
- **The send-time gate refuses a widened spread and a missing IBKR delta (R1c, R3, Task 5).** `validate_live_quote` adds
  `live_spread_wide` (fresh spread above `live_execution.max_live_spread_pct`, 10.0; an opening put or covered call, a roll
  exempt, R-3; absent = 10.0, 0/null = off) and `live_greeks_required` for an opening put whose fresh quote has no delta or
  non-IBKR greeks, in paper too (`live_execution.require_ibkr_delta_at_send`, true; absent = true; covered calls keep the paper
  fallback and live keeps `require_ibkr_greeks_when_live`). Both labels are in the Telegram and web reason maps, and the rejected
  order's detail now names the live spread. All six fills in the study week had live IBKR greeks, so the delta rule costs none.
- **Equal-priority names go in a configured order (R4, Task 6).** `market_data.scan_priority` (list; code default `[]`) breaks ties
  in a budgeted intraday cycle: the sweep key is (`_fetch_priority`, list position, name) in `scan.py::scan_order_key`, so a retry,
  a name that cleared the floor and a bigger mover still go first and the budget still only demotes. An empty list or an absent key is
  the old alphabetical order; the unbudgeted branch is untouched. See `How the scan works.md`.
- **A longer, finer entry chase with a concession cap and a per-step re-gate (R5, Task 7).** `execution.entry_chase` (`EntryChaseCfg`: 40 s,
  4 steps, step 0.25, 7 minutes, `max_concession_pct` 3.0, `regate_each_reprice` true) replaces `reprice_*` / `fill_timeout_minutes` for an
  **entry only**, while `execution.reprice_enabled` is true (R-4). Each step moves a quarter of the way to the fresh bid and never below
  `order_builder.concession_floor` (the initial mid less 3%, the fresh bid plus a quarter of the fresh spread, 0.8 x the approved premium);
  before each step `validate_live_quote` runs on a fresh quote with greeks and any reason (delta band, `live_spread_wide`,
  `live_greeks_required`, premium collapse) cancels the order through the settle path. Every step is logged in `orders.detail`. Closes, rolls,
  the hedge executor and stock orders are untouched. A 7-minute chase can delay the next order in the same send pass (accepted, R-4). A block
  that does not validate falls back to the old `reprice_*` chase for entries, logged.
- **The open-IV flag, record only (R8, Task 8).** `regime/actions.py::record_open_iv_flags`, called beside `record_envelope_verdicts` in the scan and
  the ticker deep-dive, writes one `sizing_actions` row of kind `open_iv_flag` per name per ET day for an opening put card made before 10:00 ET
  whose ATM IV is at least 1.10x its own IBKR contract IV or at least 1.15x the prior close's stored IV (R-5: either ratio). It changes no verdict,
  size or price and has **no enforce key**; refusing on it needs a later ruling, after a record shows flagged lots underperform. `deterministic ==
  sent` and the row is keyed per name, so the counterfactual withholds nothing for it (`scripts/sizing_report.py` labels it "flag only"). It is
  observation for the 12-07 BAC, 11-30 BABA and 12-17 PLTR opening-IV cases.
  **Record-only kinds are not blocked lots (review I-2, 2026-12-23):** `open_iv_flag` and `vrp_lane_record` are in `src/mastermind/trading_read.py::_NOT_BLOCKED` (so the brief's
  blocked-lot menu never offers them) and in `src/claude/eval/episodes.py::_RECORD_ONLY_KINDS` (so no B1 `blocked` episode is written for them); a test keeps the two lists in step.
  **Known, not fixed:** `src/reporting/track_record.py::_load_actions` (a hashed fact-layer module) still counts both kinds among the "sizing limits this run" actions once resolved
  (it skips only `claude_cut*` and a sold-call `cc_breakout_floor`); changing it opens a new B1 window and is the operator's call.
- **A trial lot's rank pays for a wide spread (R6, Task 9; R-6).** `premium_trial.rank_spread_penalty` (1.0, `PremiumTrialCfg`, in its `KEYS`):
  among trial lots only, `validate_candidates` walks them by `blended_score - penalty * max(0, spread% - 2)` (`premium_trial.rank_score`) instead of
  score alone, so one lot a day goes to the cleaner market on a near-tie. Ordinary puts still go before every trial lot; 0 or the trial off is the old
  order. It only reorders, so no size, count or limit changes.
- **To apply (operator, private files):** copy these keys from `config/examples/risk_limits.yaml` into your `config/risk_limits.yaml`,
  then `./ibkr restart` after the merge: `cash_secured_put.max_spread_pct: 8.0`, `cash_secured_put.delta_edge_margin: 0.015`,
  `cash_secured_put.delta_edge_margin_non_ibkr: 0.025`, `premium_trial.max_spread_pct: 6.0`, `live_execution.max_live_spread_pct: 10.0`,
  `live_execution.require_ibkr_delta_at_send: true`. **Three of them do nothing until copied:** an absent
  `cash_secured_put.max_spread_pct` means no put-only cap and absent delta margins read 0.0 (the plain band); the other three read
  their shipped values when absent (6.0, 10.0, true).
  In `config/settings.yaml` under `market_data:` add `scan_priority` (the committed example's list is `[NVDA, QQQ, MSFT, META, GOOGL, AMZN,
  AAPL, AVGO, PLTR, BAC, V, CRWD, HOOD, MAGS, IGV, HACK, BABA]`); **absent does nothing** (the alphabetical order stays).
  In `config/settings.yaml` under `execution:` add the `entry_chase:` block as in the example (`interval_seconds: 40`, `max_reprices: 4`,
  `step_pct: 0.25`, `timeout_minutes: 7`, `max_concession_pct: 3.0`, `regate_each_reprice: true`); **an absent block reads those shipped values
  anyway** (so the longer chase is live after the restart whether or not you copy it, while `reprice_enabled` is true).
  In `config/risk_limits.yaml` under `iv:` add `open_iv_flag_ratio: 1.10`, `open_iv_flag_vs_close: 1.15`, `open_iv_flag_until_et: "10:00"`; **an
  absent key reads those values** (the flag is record-only, so copying changes nothing but the thresholds).
  In `config/risk_limits.yaml` under `premium_trial:` add `rank_spread_penalty: 1.0`; **an absent key reads 1.0** (so the reorder applies after the
  restart whether or not you copy it, once the trial is enabled).

## Built (2026-12-22 — week review fixes, Section C: the robust-RV lane)

The lane is a new, narrow exemption under the core invariant (spec §9.4, W-16): deterministic, no LLM, paper only, behind the P7
gate, every cap in fixed terms, ships `record`. Tasks 10 and 11 built the pure pieces; **Task 12 wires them** into the generator, both
Rules-Engine gates, the record-mode recorder and the card; **Task 13 adds the EOD kill and the human-held reset**. **The lane opens nothing as shipped** (`mode: record`): it opens a put only when a
human sets `income.vrp_lane.mode: on`, the P7 gate reads open, the kill record is clear, and `premium_trial.enabled` is turned off (the trial
yields to a lane set `on`); the lane is off in live.

- **RV* and the lane's floor (Task 10).** `analytics/realized_vol.py::robust_rv(symbol, windows=(20, 60, 120))` is the median of
  `compute_realized_vol` over each window, None when any window is None (fewer than 121 bars). `analytics/fair_value.py::lane_min_credit`
  is `ratio` x the Black-Scholes put value at RV* (`bs_price`, the rate `min_credit_for` uses), None on a non-positive input, with no ROC
  floor and no `min_credit_edge_pct` term. Neither has a caller yet.
- **The lane's rules and its record (Task 11).** `src/engine/vrp_lane.py` (the rules: `qualifies`, `covers`, `has_room`, `kill_reasons`,
  `effective_mode`, `settings`, `config_error`), `src/storage/vrp_lane.py` (`lane_book`, `lane_order_ids` and the kill record on
  `system_settings` keys `vrp_lane_kill` / `vrp_lane_reset`: `killed()`, `trip()`, `reset()`, `last_reset()`; no new table), `VrpLaneCfg` /
  `get_vrp_lane_cfg()` / `vrp_lane_configured_on()` in `src/common/config.py`, `VrpLaneNote` and `TradeCandidate.vrp_lane` in `schemas.py`, and
  the example `income.vrp_lane` block in `config/examples/risk_limits.yaml` (`mode: record`, `start_date: 2026-12-23`). The rules follow R-8 (the
  block's place), R-11 (the shipped mode and start date), R-12 (an unreadable kill record reads as tripped), R-13 (any missing input is not a lane
  lot) and R-14 (the keys `delta_max`, `delta_max_low` and `max_spread_pct`). A `vrp_lane:` block that does not load switches only the lane off,
  `python -m scripts.launchd check-config` prints `warning: vrp_lane: <problem>` for it and the approval service's start-up check messages it. Both
  modules are on the regime fence's deterministic list. The kill and the reset command are Task 13's (below); the pre-registration is Task 14's.
- **The lane wired in (Task 12).** *Generator* (`strategies/cash_secured_put.py`): for a lane name (not the sleeve, a floor lot or a leveraged ETF)
  while `effective_mode` is not `off`, a put the engine would refuse on a lane-waivable reason (reasons exactly `[premium_below_fair_value]`, or none
  with IV/RV or IV rank under its floor) is tagged with a `VrpLaneNote` (RV* once per symbol, the lane floor at this strike and DTE; a missing
  input means no note) and sized down to `cfg.contracts`; in `on` its reasons are cleared so the engine decides, in `record` they are kept. **A put
  that passes every gate is never tagged or resized** (pinned by `test_ordinary_lots_are_byte_identical_with_the_lane_off`), **and in `record` a put the premium trial takes is the trial's (review I-1, 2026-12-23):** no lane note, no resize to the lane's contracts (`_trial_covers` in the generator; mode `on` turns the trial off), and `vrp_lane._is_lane_open` skips any snapshot with `premium_trial` set, so a trial lot never reaches the lane's counts, its kill or the pre-registration's lane lots (`test_a_trial_lot_is_never_a_lane_lot_in_record`). *Engine*
  (`risk_engine.validate_candidates`, decision time and the send-time re-gate): only while the lane is `on` (configured on, P7 gate open, kill clear),
  a covered lot's premium reasons are set aside, it walks after every ordinary and trial put, and it passes only with `vrp_lane.has_room` (the day's
  three lots, one per name, 20% of net liquidation open, the batch's own lane lots counted, else `vrp_lane_limit`); an unreadable `lane_book` waives
  nothing; every other reason (`earnings_blackout`, the delta band, the envelope, ...) still binds; Claude's cut downstream is untouched.
  `premium_trial.settings()` returns None while the lane is configured `on` (R-9), including a block that is mistyped but still says `on`.
  *Record mode* (R-10): `regime/actions.py::record_lane_actions`, called beside the open-IV flag in both scans, writes one `vrp_lane_record`
  `sizing_actions` row per name per ET day (at most `max_new_per_day` names a day) for a tagged lot that only a lane-waivable reason stopped and that
  `qualifies`, so the shadow mirrors what `on` would have sent; the sizing report reads it as "lane record", and it is not an override. The reason
  `vrp_lane_limit` has its label on both surfaces and a lane lot has a card line.
- **The kill, the reset and the status command (Task 13).** `eod_report.vrp_lane_kill_check(today, *, positions=None, net_liq=None)` is step 6f
  of the EOD run (after the rung demotion, before the EOD message; `_vrp_lane_kill_step` runs it in a thread and posts one plain line on a trip).
  While the lane is not `off` and not already tripped it reads the realised P&L per closed lane lot (the reporting tier's `build_legs`, for the
  lane's filled orders since the later of `start_date` and the last reset; **an assigned put is valued at its expiry close** (review I-4, 2026-12-23:
  `_lane_realised`, the leg's premium less the in-the-money value at the stored close on the expiry date, via `valuation.expiry_value`; with no stored close it fails open to
  the premium kept and logs one warning), the marked P&L of the open lots (the matching position's unrealised P&L;
  a part-closed lot's closed part counts as marked) and net liquidation, asks `kill_reasons` and stores the kill with `trip`. It never raises: an
  unreadable record or an unknown net liquidation logs and trips nothing (the gate reads an unreadable kill record as tripped by itself), and a
  later passing run never clears a kill. `python -m scripts.vrp_lane status|stop --yes|reset --yes` (no IBKR connection) prints the modes, the
  gate, the kill and today's use, trips `manual`, and clears the kill with a new loss window from today (hard lines 5 and 6). **The lane still ships
  `record` and opens nothing. `names_low_delta` now has its own delta band (review I-3, resolved 2026-12-23 by operator ruling, branch `fix/lane-delta-floor`):** the ordinary put band starts at 0.215 (0.225 for a non-IBKR delta) after R2's edge margin, above `delta_max_low` 0.20, so the list could never open a lot; the new key `income.vrp_lane.delta_min_low` (0.15) gives those names a lane band `delta_min_low` + margin to `delta_max_low` (0.165-0.20 on an IBKR delta), `delta_out_of_range` is lane-waivable for them only inside it (`vrp_lane.waivable`, `low_delta_band`), and the send-time check uses the plain band 0.15-0.20 (`risk_engine._lane_plain_band`); pinned by `tests/test_vrp_lane.py` (the band, the gate in `record` / `on`, send time, byte-identical when off). Likewise
  `envelope.governing` deliberately omits `LABU: XBI` (the LES maps it): mapping it would re-price a held LABU in `shock.name_move`; also pending a ruling (SETUP §20). Before setting `mode: on` by hand: the P7 gate reads open, the pre-registration (Task 14) is committed, Section D
  is merged, `premium_trial.enabled` is set false in the private `risk_limits.yaml` and the trading service is restarted (`SETUP.md` §18, "The
  robust-RV lane"). Limits: an open lane lot with no matching broker position is marked 0 (logged); the status command's open collateral counts
  working lots only (no broker positions there).
- **The pre-registration (Task 14).** `docs/runs/run-2/preregistration-vrp-lane.md` (version `vrp-v1`, 11 sections): the metric (realised P&L per
  lane lot as % of strike), the valuation (paired fills; an assigned lot at its expiry value), the control (the ordinary puts of the same sessions),
  the week-cluster bootstrap (10,000 resamples), the bars (at least 40 resolved lots over at least 20 sessions and 3 calendar weeks; mean at least 0;
  5th percentile and worst lot no worse than -6% of strike; win rate at least 70%), no automatic promotion, the kill and the human reset, the windows
  and the missing-data rules. **No code computes the bars yet** (no report script at this version). **Pending, operator to confirm:** the written
  change to `CLAUDE.md` (the premium trial's paragraph becomes "Two more exemptions, plus the docs-table row for this file") is prepared as a patch,
  not applied; until it lands, `CLAUDE.md` still says the premium trial is the only other exemption, and the lane's exemption is written only in
  the spec, this file, `ARCHITECTURE.md` and the `validate_candidates` docstring.

## Built (2026-12-23 — week review fixes, Section D: Mastermind release 1)

Section D is the plan's one window-opening release (spec §4, §9.3; rulings R-15 to R-18): its changes to the fact layer, the Mastermind's
prompt and the reviewer's prompt are one new measurement window for B1's levers and B2's `plan_cap`, recorded at the section's merge. Merge it as
one change.

- **MM-1, the regime record is fresh after the last refresh (Task 15).** `analytics/market_state.py::_fresh_after(day)` is the session's close
  less `scheduler.intraday_loop_minutes + 5` minutes (15:40 ET on a full day, 12:40 on a half day); the MARKET STATE block reads the regime
  record stale only when it was taken before that. The live refresh lands at 15:45:04 ET, which the old rule (taken before the close) read as
  stale in every post-close build. A record from the day before still reads stale. **Opens the window:** `context_version()` changes (this module is in
  `CONTEXT_MODULES`).
- **MM-2, a spent amendment budget stops the polling (Task 16).** `amend.run_intraday` reads `governor.calls_left("amend", day, intraday=True)`
  before `open_run` and returns 0 at 0, so a spent budget writes no `mm_runs` row (each 5-minute poll used to add a `missing`/`budget` run).
  `brief_view.amend_budget_spent(day)` (plain SQL, `mode=ro`, unreadable reads false) is true when the day's intraday amendments reach
  `mastermind.intraday_amendments_per_day` or all amendments reach `amendments_per_day`; `scripts/start.py::_mastermind_due` returns None
  for `amend` while it is true (any failure polls as before). The brief and the check are not gated. A trigger that arrives after the budget
  is spent stays unconsumed. Changes no window key.
- **MM-4, a name item is falsified only by its own level; one index-shock amendment a day (Task 17).** `plan.validate_items` removes a
  falsifier whose level belongs to another symbol (`level_symbol(fact.key) != the item's symbol`: an SPY level on an NVDA item), keeps the item
  with no falsifier, and counts it in `dropped["falsifier_not_own_name"]` and `no_falsifier` (R-17; an index item keeps its own index's level, and
  a thesis falsifier may still be an index level). `amend.run_intraday` ignores `index_shock` triggers once an amendment has taken one up today
  (kinds read through `trading_read.trigger_kinds`), and returns 0 when nothing else is left; a name move or a regime change still amends. The
  prompt's falsifier rule says so and `mastermind.prompts.PROMPT_VERSION` is `2026-12-b2.5`. **Opens the window for B2's `plan_cap`:** the
  Mastermind prompt hash changes. `plan.py` is not hashed but changes what a plan may hold, so it ships in the same release.
- **MM-3, a hang leaves a trace and fails fast (Task 18).** `brief.build_with_deadline(fn, seconds)` runs the fact build in a daemon thread and raises
  `FactBuildTimeout` past `mastermind.fact_build_timeout_seconds` (new key, 180, `30..900`); `run_brief` and `run_amendment` close the run `missing` with
  cause `facts_timeout` and call nothing. Every phase writes one INFO line with the run id and kind through `governor.phase` (`start` and `end (<status>[, <cause>])`
  in `open_run` / `close_run`, so the budget, oversize and error paths log too; `facts built`, `prompt sent`, `reply`, `validated`, `stored` in the call path). The process's root
  logger already reads `logging.level` (INFO), so the lines reach `logs/mastermind.log` unchanged; `scripts/run_mastermind.py` needed no edit. Changes no window key.
- **Usage-limit recovery (Task 19, R-16).** `MastermindCfg.usage_retry_minutes` (30, `10..120`) and `usage_retry_until_et` (`"08:30"`, validated `HH:MM` like
  the other times). `brief_view.latest_run(day, kind)` returns the newest run (`RunView` gains optional `started_at` / `finished_at`, filled only by it; unreadable
  reads None). `scripts/start.py::_usage_retry_due` (pure) is true when the plan day's newest brief run ended `missing` with cause `usage_limit`, now is before the
  cutoff on the plan day, and `usage_retry_minutes` have passed since the later of the last usage retry and that run's end; `_mastermind_tick` checks it after
  R-12's retry and records `brief_usage_retry` (epoch seconds) in memory and in `data/mastermind_scheduler_state.json`. No retry once any brief run is `ok`;
  another missing cause keeps only R-12's one retry. The launcher state is now `dict[str, Any]` (dates and one float). Changes no window key.
  **Review C-1 (2026-12-23):** both retries pass `--plan-day` to the child (`run_brief(now, plan_day=None)`, `context.build_inputs(now, plan_day=None)`); before it, a retry after midnight ET planned the session after the one it was asked to plan and could spend that day's budget. Invalid values are ignored with a warning. Changes no window key.
- **MM-5, episodes look back five sessions; a backfill script (Task 20).** The EOD's step 6d records the episodes of
  `sorted({*last_sessions(today), *missed, today})` (`eod_report.last_sessions`: `previous_session` walked five times), where it
  used to record only the sessions its own catch-up named missed and today. `record_episodes` is idempotent on `episode_key`, so
  re-recording costs a read. `python -m scripts.record_episodes --day YYYY-MM-DD [--day ...]` records named days (no IBKR, no
  Telegram). **The backfill of 2026-12-10 and 2026-12-11 is the operator's, after the merge (plan Task 20 Step 6): not run, and
  not run against live data in the build.** Changes no window key.
- **One Mastermind health line a day (Task 21).** `brief_view.health(day)` returns a `HealthView` (brief and check status, a missing brief's
  cause, `late`, the amendments and their cost, the plan's items, grounding removals; unreadable or absent store: None).
  `formatters.format_mastermind_health` writes the line and `format_eod_summary(..., mastermind_line=)` places it with the gate lines;
  `eod_report._mastermind_health_line` is None while `mastermind.enabled` is false and on any failure, so the message is then unchanged.
  The EOD reports the plan day of its own session (the brief written the evening before, that morning's check, the day's amendments).
  `late` is derived (R-16): the earliest `ok` brief run finished at or after 07:00 ET on the plan day. Changes no window key.
- **Plan items follow the universe (Task 22, item 8).** Already true, now pinned by tests: `context.brief_names()` is the held names plus
  `effective_universe()`'s `would_own` and `actively_wheeling`, and `plan.validate_items` drops an item on any other name as
  `dropped["unknown_symbol"]`, so an archived name (HIMS after the purge) gets no item unless it is still held. No code changed.
- **The reviewer's prompt follows the purge; lane lots get their own F7 (Task 23, W-11, R-26).** `strategist._NAME_PROSE` has no entry
  for HIMS, ASTS, SOFI, RGTI, NBIS, BE, RKLB, MARA or TSLL (a name with no prose still gets its membership line); VST's prose no longer cites BE
  and IONQ's no longer cites RGTI; `_NAME_RULES` drops the crypto, HIMS and VST/BE rules, the leveraged-ETF rule covers `{TQQQ, SOXL, LABU}` and the
  speculative rule `{IONQ}`. A candidate with `vrp_lane` set gets an `F7` naming the lane, its credit floor and RV* and IV/RV* (from the note alone) and
  that the ordinary fair-value, IV-rank and IV/RV floors were waived, and nothing about the size or the cut; it replaces the plain "passed ... fair
  value, IV" line, and a lot that also carries the trial tag shows both lines. `PROMPT_VERSION` is `2026-12-23.1`. **Opens the window for the reviewer:**
  `fact_context.prompt_hash('review')` changes (`501728c4184c` to `92a4d5e555aa`); `context_version`, `prompt_hash('roll')` and the Mastermind prompt hash do not.
  `docs/archive/UNIVERSE_RESEARCH.md` is an archive and keeps its sections for the archived names.
- **The refinement protocol and a weekly issues report (Task 24, R-18, D5).** `docs/runs/run-2/mastermind-refinement.md` keeps the Mastermind
  as record-only context and improves it in scheduled steps: a Monday review, the issue sources, at most one release every 4 weeks built only from
  queued issues (an early release only for a defect that makes a shown fact false), nothing edited mid-window, and what a release may never change
  (the bars, the rungs, the envelope). It holds the release log (release 1 is this section) and the issue queue, which starts empty.
  `python -m scripts.mastermind_issues --week YYYY-Www` prints the week's failed or late runs with causes, items dropped by reason, grounding
  removals, the 08:45 check's flags per day with the falsifiers fired, cost and latency per day, and a candidate-issue list; it reads
  `data/mastermind.db` `mode=ro` through `brief_view.week_runs`, `week_plans` and `week_flags` and writes nothing. The claim audit's findings are
  not in the store and are read by hand. The docs-table row in CLAUDE.md is delivered as a patch for the orchestrator.
- **Section D is the window-opening release.** MM-1 (the context version), MM-4 (the Mastermind prompt hash) and Task 23 (the reviewer's hash)
  together open one new B1 and `plan_cap` measurement window: `context_version`, review, roll and Mastermind hashes read
  `cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e` after it (baseline `111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`). Merge date: on merge
  (recorded in the plan's Progress log and in the refinement log).

## Built (2026-12-23 — week review fixes, Section E: the universe review)

- **U-1 (Task 25): the scan reads the archive.** `src/common/config.py::archived_tickers()` returns the upper-cased
  `archived[].ticker` names of `config/universe_archive.yaml` (a missing or damaged file is the empty set, one
  warning a process). The weekly community scan adds them to the names already taken, drops them from the forum
  and saved-page candidates and says in the report how many were left out; a name you type with `--symbols` is
  still checked. Nothing else reads the file.
- **U-2 (Task 26): a killed scan is retried once; each step logs; a hung lookup times out.** `_community_tick`
  runs the slot once more when the launcher killed the scan (state key `community_retry` beside `last_slot`; a
  second kill, or a restart after the retry, is not retried). The runner logs one INFO line per step.
  `metrics.with_timeout` (a daemon thread, no signal) wraps every provider call under
  `community.request_timeout_seconds` (30, 5-120): a hung lookup logs `community: <what> timed out` and the
  figure reads as unmeasured.
- **U-3 (Task 27): the monthly expiry and three strikes.** `_pick_expiry` prefers the standard monthly (third
  Friday) inside the wheel's DTE window, else the expiry nearest 21 days as before (a monthly that falls on a
  Thursday for a holiday is not recognised and falls back). `_option_facts` compares the three out-of-the-money
  puts nearest the target delta and keeps the tightest spread (only strikes inside the wheel's delta band when
  any of the three is); `TickerFacts.strikes_checked` and `best_of_three` record it (defaults 0 and false, so
  old stored reports still load).
- **W-14 (Task 28): a KEEP / WATCH / REMOVE verdict for every universe name.** `src/community/rubric.py` (pure) holds
  the fixed "solid stock" rubric: 1-year volatility, worst fall from a 1-year high, large-move days, size,
  profitability, leverage (an LES name passes), tradability (`book.wheel_tradability`, the wheel's own `generator`
  rows, at least 50 in-band rows else unmeasured) and activity (`book.gate_activity`, `risk_gate` rows over the last
  30 sessions). The report's "Current universe" section lists every `would_own` and `watchlist` name with the rows that
  fail and one line written by code from them (Claude is not asked about the members; the line cannot change the
  verdict). The rubric is advisory: a name in `community.rubric.operator_keeps` (for example HOOD) reads "REMOVE (kept by operator)". The same six market rows now gate "ADD" (renamed "passes the rubric,
  liquidity and IV/RV", U-5): WATCH caps it, REMOVE makes it too risky. New keys `community.universe_review` (true)
  and `community.rubric.*`. Since 2026-12-30 the Weekly candidates page shows it under "Your current names".
- **U-4 (Task 29): the universe review's liquidity reads the gate's own quotes.** `universe_review._quotes` reads
  `(bid, ask)` from the in-band `generator` rows' `liquidity` JSON in `risk_verdicts` (14 days kept) instead of the
  `candidates` payloads. The closing run of `python -m scripts.universe_report` is the operator's.

## Built (2026-12-23 — liquidity tiers: QQQ keeps the tight spread caps, every other name a looser one)

Operator ruling 2026-12-23 ("make the liquidity rule more flexible for names other than QQQ; QQQ is the most traded"), from a
read-only study of the last 14 days of in-band opening-put quotes: single names' put spreads cluster between 8% and 12% of mid, and
raising the opening-put cap from 8% to 12% for them takes the name-days with at least one tradable strike from 78 to 118 (megacaps
from about half the days to every day); 15% adds almost nothing, and loosening open interest or volume adds no day.

- **Four keys, one helper.** `liquidity.tight_symbols` (ships `[QQQ]`), `liquidity.other_max_bid_ask_spread_pct` (12.0),
  `cash_secured_put.other_max_spread_pct` (12.0), `live_execution.other_max_live_spread_pct` (15.0). A name on the tight list keeps
  10 / 8 / 10; every other name uses 12 / 12 / 15 (covered calls and puts at the liquidity gate, an opening put at the card and the
  Rules Engine's `illiquid_spread_wide` mirror, the send-time `live_spread_wide`). `analytics/liquidity.py::tiered_spread_cap` decides
  the cap, and the generator, `validate_candidates` and `validate_live_quote` all read it, so they cannot disagree. A missing
  `other_` key means the ordinary cap (nothing changes); an empty or missing tight list with an `other_` key set means every name is
  loose. Open interest (100), volume (10), the premium trial's and the lane's 6%, rolls (the roll policy's new-leg check passes
  `tiered=False`), capital release, hedge and spreads caps are unchanged. `score_liquidity` keeps its single scale (the ordinary
  cap), so ranking is unchanged.
- **Private copies.** Your `risk_limits.yaml` needs the four keys (copy them from `config/examples/risk_limits.yaml`) and a
  `./ibkr restart`; until then every name keeps today's caps.
- **The universe review measures tradability.** Each name is read against its own cap (QQQ 8% for a put, any other name 12%); the
  report adds `spread cap`, `quotes in cap (n)` and `sessions with a quote in cap (n)`, and `liquidity_fail` now reads the share of
  ET sessions with at least one in-band quote within the cap (under 70%), not the share of quotes. `unmeasured` is still under 20
  quotes. Existing tests that pinned the old metric or the old AAPL caps were changed (the `aapl_on_the_tight_list` fixture).
- **Not changed:** the Mastermind and reviewer hashes (`cb8b9c9f87ad 92a4d5e555aa 9d76e1d011b1 4282ee2f001e`). Live caveat: a 12%
  put pays a wider give-up at the mid, which the R1a fill-rate study (64% below 8%, 33% above) priced; watch fills in `sizing_report`.

## Built (2026-12-25 — stuck Gateway, missed runs and regime display)

After a day of a hung Gateway (2026-12-24) and an EOD report and brief lost to a sleeping Mac (2026-12-23). Plan:
`docs/superpowers/plans/2026-12-25-gateway-hang-and-missed-runs.md`.

- An IBKR lookup with no answer is a **timeout** (it was an error, which reset the breaker every time).
- A failed chain fetch is **retried**, not counted as scanned (at most 3 a name a day), and a mostly failed cycle
  says how many chains were not fetched instead of "no candidates".
- Two aborted scans in a row **restart the Gateway**, unless an order may be working.
- A run killed across a sleep **keeps its retry**; the watchdog warns when the Mac is on **battery**.
- `/regime` names the rule holding the regime and what would lift it; a TQQQ or SOXL put stopped by the
  leveraged-ETF rule is labelled so.

**Limits.**
- The restart needs the breaker to fire: a cycle that fetches fewer than three names cannot trigger it, and a
  scan that fails outright before its first chain is not counted.
- The pre-scan health probe (SPY) can pass on a hung Gateway, as it did on 2026-12-24; the breaker is what
  catches that.
- ~~A silent `/scan TICKER` existence check still says the ticker was not found.~~ **Resolved 2026-12-30:** it says the Gateway did not answer.
- A silent Gateway may not list open orders either; the database then decides, and it does not see a spreads order.
- A retry after a sleep still needs the Mac awake: nothing here wakes it.
- `watchdog.deadman_url` is empty. It pings only while every check passes, so set it once `econ_actuals` reads ok after the next restart (Yahoo's calendar now fills in for Nasdaq's).
- **Resolved 2026-12-30:** Nasdaq has refused since 2026-12-16, so Yahoo's economic calendar is the second source (no key). A Yahoo figure is used only when its previous reading matches the schedule's. It fills every covered December release that was blank; the FOMC rate, JOLTS, the GDP price index, the flash PMIs and the ECI have no Yahoo match and stay blank while Nasdaq refuses. FRED is no longer needed. The earnings calendar showed no fault: the season is quiet.

## Bugs fixed (2026-12-15 — the web console no longer listens on the network)

Audit finding A12-F01 (`docs/superpowers/specs/2026-12-15-full-system-audit-design.md`, W-1, severity S1): `next dev` and `next start` listened on every
interface and the proxy added the owner's API token to any caller's request, so anyone on the same network could read the account, approve
proposals, send manual orders through the discretionary path or change autonomy. Fixed: `dev` and `start` bind to `127.0.0.1`
(`web/package.json`, pinned by `web/package-scripts.test.ts`); `web/lib/requestGuard.ts` is called first in the proxy and refuses a foreign `Host`,
a write from another site's page (`Origin`, `Sec-Fetch-Site`) and a non-JSON POST; `CONSOLE_ALLOWED_HOSTS` (in `web/.env.local`) is the only way
to add a name. **A running console keeps the old bind until it is restarted** (a `next start` build also needs `npm run build`); a phone reaches it
through `tailscale serve` plus that variable (`SETUP.md` "The web frontend"). Not covered: the API itself was already on `127.0.0.1:8787`; the page
shells (no data) are still served to whoever can reach a console that was started another way.

## Built (web wayfinding, Section A — 2026-12-09: quick wins)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 1-6; the whole plan is built, merged and restarted 2026-12-10). A position's page belongs to Portfolio; the phone tab bar counts what waits on Trades and
both navigations are named "Main"; the rail's wordmark links home; a skip link; Refresh is split into the page icon
(label on focus) and the labelled "Update from IBKR" button; search finds Manual order, Proposals, Ledger trades and the
risk envelope; "Sizing and scores", "Names you follow" and "realised" are one name or spelling each, with scope lines on
History and Fills and orders and an "Account-wide cards are under All." line on Home; More opens as six headed groups
with no Value book row; How it works no longer states the removed one-and-a-half-times cap on the value book's fair
value; the donut reads "Cash set aside for puts". No trading behaviour, API, command or config changed. Known and left
alone: `WorthBlock.tsx:78` still mentions the 1.5x cap (out of this section's scope; for the operator).

## Built (web wayfinding, Section B — 2026-12-09: the trail and the phone top bar)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 7-11; merged and restarted 2026-12-10). Every nested page's Back now retraces the pages this tab visited (a trail in `sessionStorage`,
`web/lib/where.ts`, `trail.ts`, `web/components/nav/`), with a breadcrumb from 768px and a section-parent fallback for
a cold deep link; `useUrlState` is ready for the sections that move views into the address. A phone top bar
(wordmark, Search, the bot's state) replaces "no header on a phone"; one Bot controls sheet is opened from the rail,
the top bar, the halted banner and the search palette; `PageHeader` is the shared page head. No trading behaviour,
API, command or config changed. **Not done:** no browser inspection and no fresh design reviewer ran (no browser or
dev server may run in `web/`); the phone top bar's spacing and chip placement, the banner's inline "Bot controls"
button and the new headers are checked in Task 39. Position, Stock, Proposal and the ledger ticker page keep their own
headers (status words beside the title), recorded as skipped.

## Built (web wayfinding, Section C — 2026-12-09: links to names, contracts, proposals and days)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 12-17; merged and restarted 2026-12-10). The link pieces and the `NameLinks` bar exist; a Traded card leads to its proposal, its position and its
stock (the sent and proposal cards gain the symbol link beside "Details"); the Proposal page, the Position page (also
when not found) and the stock page carry `NameLinks`; the stock page shows a "Your SYM" card (the name's positions and
last five proposals) and each value list's name links to Research. No trading behaviour, API, command or config
changed. **Not done:** walk W1 (Trades, History, a card, Position, Stock, Back twice) needs a browser against a served
build and is Task 39's, so Trades' hand-carried return query (`tradesReturnQuery`, `viewReturnQuery`, `detailHref`'s
`query`) stays until it has been walked; no browser inspection or fresh design reviewer ran. `/research?list=` links
open Research on its default list until Section D's Task 18 makes Research read the parameter. A SPY spread is not
listed on SPY's "Your SPY" card (spreads are not read there).

## Built (web wayfinding, Section D — 2026-12-09: Home, Portfolio and Research link to names and keep their filters)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 18-21; merged and restarted 2026-12-10). Research's list (`?list=`) and Portfolio's search (`?q=`), campaign status and symbol (`?status=`,
`?symbol=`) live in the address, so Back returns to them; `/research?list=` links from the stock page now open the
named list. Home's value book names and sector movers, Portfolio's name cards, campaign names, legs and calendar
contracts, and Research's opportunity cards are links; a name card with an open campaign shows "The wheel". No trading
behaviour, API, command or config changed. **Not done:** walk W2 (Research, Quality growth, a name, its value block,
News, Back twice) needs a browser against a served build and is Task 39's; no browser inspection or fresh design
reviewer ran.

## Built (web wayfinding, Section E — 2026-12-09: News, Ledger, Activity, What Claude knows and search lead to a name's pages)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 22-26; merged and restarted 2026-12-10). News' group and symbol (`?group=`, `?symbol=`) and Fills and orders' list and window (`?list=`,
`?days=`) live in the address. The news ticker page and the ledger ticker page show the `NameLinks` pills; a ledger
trade's sheet links the stock in the ledger and its contract (the trades row itself holds no link); orders, fills,
a campaign's opened panel, Today's plan and the Names card name their stocks as links, and an order with a proposal
links to it; a search hit offers the stock, its news, its ledger page and its positions. A grep sweep over every
`{symbol}`, `{underlying}` and `{ticker}` in the web classified each hit as a link or an exception. No trading
behaviour, API, command or config changed. **Not done:** walks W3 (Home, a proposal, the symbol, Ledger, a trade's
contract, Back four times) and W4 (Activity, Ledger, a ticker, Stock, Your positions, Back) need a browser against a
served build and are Task 39's; no browser inspection or fresh design reviewer ran.

## Built (web wayfinding, Section F — 2026-12-09: plain English)

Web only (plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 27-32; no Python
changed). One glossary of the console's own words (`web/features/explain/glossary.ts`, each entry naming the code it
was read from), a `Term` that opens its sentence in place, a `Caption`, Home's "Against the market", "Risk limits"
and "Extra-risk features" in plain words, captions and Terms across Portfolio, the Bot sheet, Universe, Research,
What Claude knows, the ledger, News, spreads, the score report and the pay stub, and the Glossary card on How it
works. Hover-only titles were retired. **Known limitations (operator to-dos):** ~~the calendar's "Premium booked (assignments book zero)" is not traced; the news card header says "Actual (15m)" whatever the window~~ **Resolved 2026-12-30:** the calendar says "Booked in <month>, after fees" and that an assigned option counts the premium it kept, not what its shares did, and the card names the window it measured. `last_fired` for a gate-reason switch is the newest day a gate reason appeared, so "Last
acted" can name a refusal day for an Off switch. No browser walk or design review ran (Task 39's).

---

## Built (web wayfinding, Section G — 2026-12-09: the Weekly candidates page)

`GET /community/candidates` (`src/api/community_files.py`, `routers/community.py`, `models/community.py`: read-only,
owner-only, plain JSON, imports no `src.community`), each name's `group` stored in the run file by the scan, the page
`/research/candidates` (`web/features/community/`), a summary card on Research, a row on More, a palette entry, a link
from the stock page's not-found state, and Universe's `?add=SYM&list=` which only prefills the add field (nothing is
picked or sent). Plan `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` Tasks 33-37. **Known
limitations:** the page is built against synthetic fixtures only: **the first real report is still to be checked** against
`reports/community-<day>.md` (Task 37 Step 4, after the merge, when a populated report exists; the 11 December run may
find no names). No browser walk or design review ran (Task 39's). The "Too few people" list is plain text, since the scan
does not say whether research knows those names.

---

## Built (2026-12-08 — the weekly community ticker scan, report only)

`src/community/` + `scripts/run_community.py` (`SETUP.md` §24, `ARCHITECTURE.md` `src/community/`).
Finds names three ways (a screen of large stocks and funds; pages the operator saves with `./ibkr paste`,
tickers only; forums that allow a script), checks each, asks Claude for a view (one slim, tool-less call;
no Ollama) and writes `data/community/reports/community-<day>.md` plus a Telegram summary. The screen and
the saved pages were added on 2026-12-09 because Reddit cannot be read without an already-approved app and
the operator will not pay for X. Enrichment tier, fenced
(`tests/test_community_fence.py`); it changes no config and no trading data. Ships off
(`community.enabled: false`); the launcher runs it Friday 12:30 ET.

**Known limitations:**

- **Reddit needs an app Reddit already approved.** Unauthenticated JSON and RSS are gone; press reports
  say new API requests closed on 2026-10-31, registration is due by 2027-01-12 and public access ends in
  March 2027. These dates were not confirmed on Reddit's own pages (they block the tools used). The
  Reddit and Bluesky adapters are tested against mocked responses only: **neither has run against the
  real service.** Without a sign-in the forum feeds held 2 posts in the week of the build.
- **The screen is not the whole market:** a committed S&P 500 snapshot (2026-10-29, not refreshed by
  itself) plus a hand-written list of funds and large names. About 480 names pass its price filter, so at
  60 a run (last run's passes among them) one full pass takes eight weeks or more.
- **The screen judges tradability, not quality.** No earnings, balance sheet or valuation figure is read.
- **"Add" depends on the day:** a name whose premium is cheap this week reads "watch" however suitable it
  is, and comes round again only at its next turn.
- **Most screened names read "skip" on option liquidity** (47 of 60 on 2026-12-08, 44 of them for a gap
  over 10% on Yahoo's quotes). One expiry (nearest 21 days) and one strike are checked; on ten of the
  skipped names no other expiry in the window passed both the gap and open-interest rules either. Yahoo's
  quotes are delayed and may be wider than the broker's, which has not been compared.
- The screen runs only while the US market is open and from half an hour after the open; yfinance's quotes
  are delayed and unofficial (the library, which the whole system already uses, presents itself to Yahoo
  as a browser).
- The weekly run asks Yahoo for several hundred names during market hours from the same address as the
  trading services. It asks one at a time; a rate limit has not been seen, and has not been ruled out.
- A run by hand counts as the previous run for "new" marks, the screen's turns and its re-checked passes.
- RSS feeds are read whole before the size limit and parsed with the standard library.
- Saved pages are read by simple rules (as forum posts are): page furniture can be missed or misread, and
  a count is of pages, not people.
- Ticker reading is rule-based: lower-case names are missed, sarcasm and "never sell puts on X" are
  counted, and symbols that are also words need `$` or a strike.
- The `community.checks` lines (price, market value, volume, volatility, biggest day, drawdown) are
  first guesses, not tested against outcomes.
- Seen in passing, not changed: `src/analytics/sentiment.py` fetches StockTwits by imitating a Chrome
  browser (`curl_cffi`), and its Reddit source needs the same approved app.

**Branch review (Opus, 2026-12-09).** No critical finding; the whole branch, the first build included.
Fixed: an unknown earnings date, open interest, trading volume or biggest day can no longer read "add"; the
screen downloads one name at a time and asks Yahoo for a name's expiry list once; an empty expiry list for
a screened name is a failed read, not "no options"; unreadable names cannot take a slot every week; option
quotes are not read in the first half hour; the launcher does not start a run in the last half hour of a
session or run last week's slot on the morning of this week's; a very long line is read in pieces; Claude
is no longer told that missing figures mean a closed market.

---

## Built (2026-12-08 — the premium trial and the daily "why no puts" message)

**Why.** After the 20 and 23 November whipsaw, 90% of otherwise tradeable puts from 30 November to 7 December failed
only the premium tests (`premium_below_fair_value`, `iv_rv_below_minimum`), and nothing told the operator so plainly.

- **Premium trial** (paper only; `premium_trial:` in `risk_limits.yaml`, ships off; `src/engine/premium_trial.py`,
  `src/storage/premium_trial.py`): a put that fails only those two tests may open as a one-contract lot, one new lot a
  day, open trial puts at most 15% of net liquidation. Every other gate binds, Claude's cut included.
- **Daily message** (`src/reporting/put_day.py`, `formatters.format_put_day`): after the close the EOD run posts to the
  puts thread what opened, what stopped each name, the names never looked at, when a recent outsized market day leaves
  the test's windows, the trial's use and the Mastermind's text, labelled as Claude's words. Once a trading day.

**Branch review (Opus, 2026-12-08).** No critical finding. Fixed: a mistyped `premium_trial:` block now switches only
the trial off (and says so at start-up) instead of stopping every scan; a trial lot never takes the regime's guaranteed
floor; a trial lot writes no "would have trimmed" record; an expired put's order holds no trial room; the message keeps
names that passed and never opened, shows no trial line in live and survives a bad price row.

**Limitations.** A trial lot counts towards the regime's new-puts-a-day limit like any put. If the regime, leveraged
sizing and covered-call breakout blocks are all disabled there is no send-time context, so every queued trial lot is
cancelled at send and queued again by the next scan. A fill recovered after its order was marked cancelled can leave the
day's slot looking free. A trial put that is rolled or assigned stops counting towards the trial's 15%. The trial offers one
lot a scan, the best-scored; if Claude's review cuts it to zero nothing else is offered that scan. Outcomes are told apart only by `premium_trial` in the order's snapshot (no report of its own).
The Mastermind is not told a lot is a trial. The intraday "no candidates" line still names only the last gate's reasons.

---

## Bugs fixed (2026-12-03 — pre-open touch-ups)

Plan `docs/superpowers/plans/2026-12-02-pre-open-touchups.md` (its "Amendments (2026-12-03)" section), on `fix/preopen-touchups`.
The daemons run none of it until the merge and one `./ibkr restart`.

- **Tests read and wrote the checkout's live data (review R-1).** An autouse fixture cleared the daily caches in whatever trading
  database the config named, so a targeted test run from the main checkout emptied the live `fundamentals_cache` (38 rows) and
  `sentiment_cache` (30) on 2026-12-03 (restored from the post-EOD backup). `tests/conftest.py` now gives every test its own
  trading database (a copy of a fresh one with the schema) and points every other default store and data file into the same
  per-test folder; `tests/test_store_isolation.py` fails when one resolves inside `data/` or a new one appears. A run of the
  unfixed suite in a scratch copy opened `income_system.db`, `research.db` and `news.db` and read and wrote
  `sentiment_history.json`; the same audit of the fixed suite opens nothing under `data/`.
  Not covered: a test run still loads `.env` (`get_config` calls `load_dotenv`) and a subprocess a test starts gets none of the
  fixture's redirects (today the subprocess tests only import modules).
  **The first version of this fix filled the disk (same day):** it kept every test's folder, about 8 GB a full run in pytest's
  temporary directory, and a run on 2026-12-03 took the data volume to about 0.1 GB free while the daemons ran (about
  18:33-18:36 local; the live logs show no disk or database error). Each folder is now deleted when its test ends. A full run
  still writes a few GB of the tests' own temporary files, and pytest keeps three runs: check free space first.
- **The wording about what the plan can do was false (R-T1, R-6).** The `=== PLAN ===` header and the brief's and amendment's
  roles said the plan was recorded and not applied. `cut` ships at R1, so the review's cut applies in paper with the plan in
  front of the reviewer. The header now reads "Python applies none of it itself: only the cut you return can lower a size", and
  both roles say the plan may be shown to the reviewer of a new put, whose cut Python can apply (down only), while the plan's own
  cap is recorded, not applied (`PROMPT_VERSION` `2026-12-b2.4`). The web's "Today's plan" card said the same false thing
  ("it changes no size") and was reworded on 2026-12-07, with the API route's description.
- **An edit to the PLAN block opened no measurement window (R-3).** `src/claude/plan_context.py` was in neither the review's
  prompt hash nor the context version; it is now in `fact_context.CONTEXT_MODULES`. This branch opens one new window for the
  B1 `cut` record and the `plan_cap` record (and, because the context version is shared, the roll review's).
- **Overdue macro prints reached Claude with no date (R-4).** On 2026-12-02 the brief was shown 11-25 prints that read as that
  day's. The EVENTS line now reads `Nov 25 08:30 ET: Core PCE Price Index m/m, no actual yet`. The date is not a grounding
  value of the fact, as for the block's other dated lines: a candidate or roll review may quote it (its references are every
  number the prompt shows); a brief item note that quotes it is dropped, as one quoting a macro release's day already is.
- **An intraday amendment needed no brief (R-T3).** A held name's 2-ATR move could cause up to two Opus amendment calls on a
  day with no brief, and the day then read as planned. The intraday poll now asks `brief_view.has_brief` first and, with no
  CLI brief for the day, returns without calling a model or consuming a trigger. HP's amendment letter therefore needs a
  brief too.
- **The open's regime reclassification used up each index's trigger for the day (R-5).** The approval loop reads the regime
  before the cycle's scan, so the day's baseline is yesterday's record and the scan's daily reclassification is recorded as an
  intraday move (on purpose: the brief did not see it). The dedup then dropped every later move of that index (reproduced: both
  to CRISIS recorded nothing). Each move is now compared with the labels last seen, and one to a label not yet recorded for the
  index that day is a trigger. The two intraday amendment calls a day still bound the cost.
- **The launcher's kill deadlines stopped while the Mac slept (R-T4).** The EOD and Mastermind child timers used
  `time.monotonic()`, so a run that straddled a sleep was never killed on time. They, and the amendment-poll spacing, use the
  wall clock now; the stored scheduler state holds only dates, as before. A run that slept through its window is killed on
  wake. (Since 2026-12-16 the EOD is retried once the same day after a kill: audit Task 25.)
- **No macro actual from 2026-11-10, and nothing said so (R-2).** Nasdaq's edge answered 403 ("Access Denied") to Python's
  HTTP clients (httpx and urllib) with the old browser-like headers, with plain ones and with none, while `curl` on the same
  URL got 200 with either set: the refusal keys on the client, not on the headers or the date. The calendar is now asked
  through the system `curl` with plain headers (`calendar-client/1.0`, no browser masquerade, no redirects; httpx when there
  is no `curl`). Verified live on 2026-12-03 through the provider: the 11-25 releases (47 of 49 US rows with an actual), the
  12-02 ones (19 of 19) and the 12-02 earnings calendar (39 rows). A refusal is a WARNING at most once an hour, and the
  watchdog's new `econ_actuals` check alerts once a day when a High-impact release is 3 hours overdue and the source has
  been silent as long.
- **A release could take another row's figure.** Matching took the first row at the release time with the same playbook key
  or title, so on the recorded 11-17 response "Retail Sales m/m" got the core figure (0.6% for 0.2%), and on 11-13 "PPI m/m"
  got Core PPI's. A release now takes its own title first, then its playbook key (a core series never answers a headline one,
  or the reverse), and among several rows of one title the one matching the schedule's previous reading, else its consensus;
  still several, it stays without an actual.
  **Known limits:** the endpoint is undocumented and may refuse `curl` too; releases older than 14 days (11-10, 11-13, 11-17)
  are not asked for again; titles the playbook does not alias (the Philadelphia Fed index, GDP's price index) still get none.
- **A quiet cycle read as an outage (R-8).** When the materiality gate skipped all 30 names, Telegram said "no option chain
  data returned this cycle — market may be closed" during the session. It now says every name moved too little (or, if the
  fetch budget did it, that every name was skipped), once; the outage wording stays for fetches that failed.
- **Known limitations, left on purpose (pre-open ruling R-T6; the second, third and fourth were fixed on 2026-12-30: the launcher ends a killed run's children, the price calls have a 60 s budget, the watchdog has `mastermind_check`):**
  - A lot the Mastermind pause holds returns only when a later scan regenerates it (up to the 120-minute full scan, not
    `pause_minutes`). *Cost:* a held lot can wait up to two hours; latent until `plan_cap` is promoted.
  - A killed Mastermind run, a killed EOD or a daemon killed mid-call leaves its `claude -p` child running (the signal goes
    to the parent only; no process group). *Cost:* the orphaned call finishes on its own and spends usage.
  - Trigger detection's yfinance 5-minute calls have no wall-clock limit inside the intraday cycle (a thread inside a try,
    a breaker, the provider's ~10 s timeout). *Cost:* a slow provider delays the rest of that cycle.
  - The watchdog watches the Mastermind's brief (`mastermind_brief`, 2026-12-16) but not its 08:45 check or its amendments.
    *Cost:* a failed check or amendment shows only on the plan card, in the log and in `mm_runs`.
  - The B1 record effectively starts on 2026-12-01. *Cost:* the days before count toward no bar.
- **After a volatility spike the two realised-volatility gates can block all opening premium for weeks.** The fair-value floor
  (Black-Scholes at HV30 plus the edge) and the IV/RV minimum compare today's implied volatility with realised volatility that
  still holds the spike. On 2026-12-02 none of 26 cycles passed a candidate (890 verdicts failed only the fair-value floor, the
  26 that reached the risk gate failed IV/RV), and on history to 12-01 all 30 names had IV / RV20 under the 1.05 floor. One
  very large session can nearly double HV30: NVDA's +31.5% on 11-23 alone takes it from 52 to 99 (106 with 11-20's -14%); that
  return leaves the 20-return window about 12-23 and the 30-return window about 2027-01-08. No gate was changed (R-T7).

## Built (2026-12-02 — Mastermind B2 Part 2: HP, Claude's paper put budget, and C1; built with the instrument gate waived; re-reviewed 2026-12-30)

Plan `docs/superpowers/plans/2026-11-28-mastermind-b2-brief-and-authority.md` (Part 2: Tasks 20-25), merged and restarted by 2026-12-08. The plan's entry gate (R-G3)
was **not met** and the operator waived it (paper account): HP's instrument, XND, had a priced default item in 5 of the 7 sessions with a capture on 2026-12-02 (the gate
needs 15 of the last 20), and the capture funnel did not exist until the merged code runs. **Re-review done 2026-12-30 (the table in this entry). It was owed as follows:** once at least 15 of the last 20 captured sessions carry a
priced XND default item, check HP's menu against the real captures (`hedge_hp_menus`, `python -m scripts.hedge_capture_report --funnel`): that a unit of 0.1% of NLV0 buys a
whole contract on each tenor and delta band, that quotes sit within 10% of mid, and that C1's valuation reads real marks; then re-run an Opus review of Part 2 against that
record, **before `hedge.hp.enabled` is set**. HP ships disabled (the P7 gate, shut when this was written, is open since).

**The re-review (2026-12-30), offline, on 22 captured XND sessions and a unit of $588.87:**

| Question | Answer |
|---|---|
| Priced default item in at least 15 of the last 20 sessions | 20 of 20 |
| Quotes within 10% of mid | Not before 2026-12-14 (about 20-30% of mid); about 3% since |
| One unit buys a whole contract | Yes since 2026-12-16: all 7 sessions gave 1 to 4 items costing $346 to $554 |
| C1 and HP valuations read real marks | Partly: 80 captured marks, 316 Black-Scholes at the last captured IV |
| The 30-45 day tenor | Unmeasured: it is captured only while HP is on |

The code review found one defect, fixed the same day: HP's breaker compared its marked open buys with a schedule whose open buys were not marked. **Turning HP on stays the operator's call** (register, item 11).

- **Built.**
  1. *HP, Claude's paper put budget (the third written exception, `CLAUDE.md`).* In paper only, Claude names a letter of a menu Python built from the
     day's captured quotes (`src/hedge/hp_menu.py`, up to eight items on XND, `N` the default; stored in `hedge_hp_menus`); Python sets the contract
     count from one fixed unit (0.1% of NLV0; `src/storage/hp_state.py`: one unit on the start day and every 30 days, at most 3 banked, at most one buy a
     session, 3 units open at cost, 12 buys in 365 days), recomputes it downward only at send time, gates the order with `risk_engine.validate_hedge` at
     decision and send time and sells it at 21 days to expiry (`src/hedge/hp.py`, run once per intraday cycle after the bridge's, clientId 32). **Paper
     only and behind the P7 gate:** the Rules Engine refuses every `hedge:claude:` order in live, without HP's own context and while the gate is shut (the
     decision is then stored `shadow` and valued from captured quotes). **`hedge.hp.enabled` ships `false`** and HP starts only with `python -m scripts.hp
     start --yes`. HP's breaker (6 units lost since the start or the last reset, 4 behind the schedule over 6 months, any account breaker) drops it to record-only until `python -m
     scripts.hp reset --yes`. HP's puts earn no headroom. `src/common/plan_view.py::hp_letter` and `hp_amended_since` are the only way the hedge package reads
     Claude; the brief and the amendments are shown the menu and store the letter in `mm_hp_letters` (`src/mastermind/`, prompt version `2026-12-b2.3`).
  2. *C1, the bridge stance (record only).* `hold`, `add`, `cash_in` or `none` in the brief (`mm_stances`); `add` names a letter of the same HP menu and is valued
     against none; nothing sends it, and `hold` and `cash_in` are counted, not scored, until a bridge runs (no bridge menu exists).
  3. *The record.* `src/hedge/hp_record.py` and `python -m scripts.hp_report`: each decision valued per unit on captured mids of the same contract (Black-Scholes at the
     last captured IV, labelled, where a session has none; never `iv_history`), the four controls (the schedule, random timing with Claude's percentile, no hedge, the VIX >= 25
     block counterfactual) and HP's breaker. Pre-registered in `docs/runs/run-2/preregistration-mastermind-b2.md` section 15; **nothing in it promotes HP to live.**
  4. *The hedge book's split.* `hedge_view.open_hedges(source=)` and `spend(source=)` (`all`, `bridge`, `hp`) keep the bridge's H3 budget and programme off HP's positions.
  5. *The permanent hard lines (spec §3, D10, D22) and the HP exception are written into `CLAUDE.md`* and restated in `.opencode/agent/ibkr.md`.
- **Deferred on purpose.** HP's live use (a separate ruling and a change to hard line 11), B3 (C2-C4, Track D, the L1 promotion), a bridge-dependent C2-C4 and any C1 use beyond
  the record (no bridge menu exists: R-G1), raising the unit, and HP in live under `LIVE_TRADING=true`.
- **Known limitations and open items** (from the Section G verification and the Task 20-24 rows; for the Part 2 review).
  1. **The instrument gate was waived**; the re-review above answers it.
  2. **HP's open positions are not written to `hedge_marks`** (only the bridge marks), so the daily loss leg sees an HP buy as cash on the buy day (minus its cost) and nothing after, then the full proceeds as that day's gain on a sale day: not simply the
     pessimistic side, it can hide up to about 3 units of other losses on a sale day; the envelope's net measures read HP's legs from the `hp-mark` quotes.
  3. **A QQQ HP position past expiry is left to a human**; only a cash-settled index position (XND) is booked at expiry, at the last captured spot (an estimate).
  4. **The breaker's trailing test compares HP's sent and shadow decisions** with the schedule control and can still fire on noise (a cost stop). A `reset` opens a new window
     (`HpState.window_from`), so a loss that already tripped it does not trip it again; HP can lose another 6 units before it trips, and it is the operator's reset that allows it.
  5. **The amendment window relies on `created_at` ordering** between a decision row and an amendment row, and a decision that raised after the order may have reached the broker
     records `error` (a working order still counts as a spent unit until it settles).
  6. **The prompt shows an amendment the HP menu when one exists:** check the token cost on the first enabled day. `hp_record.marks()` loads every stored quote (and the HP menus) each call.
  7. **Merging Part 2 changes the brief's `prompt_hash`**: a new b2-v1 measurement window for `plan_cap`; merging early costs the least. A malformed amendment cannot withdraw a buy (the brief's
     letter stands).
  8a. **A send window missed because a scan or a long loop iteration covered it leaves no decision row** (the `scan` return in `run_hp_cycle` precedes the recorded row; recording
     one there would block a later retry inside the window).
  8b. **An amendment is stamped with the instant its run started**, so a letter written after a decision row in the same window can be ignored (it fails safe: no extra buy; the
     amended letter is lost).
  8. **Nothing in Part 2 ran against a broker or the live database:** every quote and order object in the tests is a fake. The first enabled day should be watched (the menu build, the
     letter, the re-quote and the first shadow row).

## Built (2026-12-02 — Mastermind B2 Part 1: the brief, record-only)

Plan `docs/superpowers/plans/2026-11-28-mastermind-b2-brief-and-authority.md` (Part 1: Tasks 1-19; spec
`docs/superpowers/specs/2026-11-12-mastermind-design.md` §5, §9-§12) on `feat/mastermind-b2`, **merged to `main` and pushed 2026-12-02 (`ee953d9`)**. The daemons run none of it
until `./ibkr restart` (trading processes before the API, so `init_db()` adds the new columns first). **It ships off
(`mastermind.enabled: false`; the operator turned it on in their private config on 2026-12-02, a paper account, waiving the claim-audit condition) and its new `plan_cap` rung grants Claude nothing:**
`plan_cap` ships at R0, so the plan's own cap is recorded, never applied; the plan's stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut` rung (R1 shipped, paper), so a stance can lower a CSP only through that cut. (Reworded 2026-12-03: the earlier text read as if nothing of the plan could reach a size.) Part 2 (the hedge roles) is a separate branch, gated.

- **Built.**
  1. *The process and its database.* `src/mastermind/` (`brief.py`, `check.py`, `amend.py`, `context.py`, `prompts.py`, `plan.py`,
     `governor.py`, `questions.py`, `store.py`, `trading_read.py`) and `scripts/run_mastermind.py --kind brief|check|amend`: a one-shot
     process (no IBKR connection, no clientId) that keeps its state only in `data/mastermind.db` (eight `mm_*` tables); its own trading-DB reads go through `trading_read.py` (`mode=ro`), the B1 fact builders it calls read through the storage session and write nothing, and the one write outside `mastermind.db` is the fundamentals-cache refresh (`get_fundamental_stats` upserts a stale `FundamentalCacheRow`, as the reviews' context builders do). The post-close brief
     (~17:30 ET, plan for the next session), the deterministic 08:45 ET check and amendments (pre-open for the flagged names, and up
     to two intraday on a trigger), under a per-plan-day call governor (a brief with `1 + brief_retries` calls, three amendments).
     Validation is per item: an item with no shown reason, an ungrounded number, a bad enum or an unasked name is dropped and counted;
     a falsifier is a Python level Claude chose from the shown facts, never a number it typed. The launcher schedules it
     (`scripts/start.py`, `--no-mastermind`, `data/mastermind_scheduler_state.json`, `./ibkr logs mastermind`).
  2. *The plan input.* `claude_cut` takes a second input, `plan_cap` (`min(det, review_cut, plan_cap)`), read through the trading
     path's only window `src/common/plan_view.py` at queue time (`notify/sender.py`) and again at send time (`execution/approval.py`),
     applied only while both the `cut` and `plan_cap` rungs read above R0 and under the cut's own settings. **At R0 every auto-opened
     put records a `plan_cap_records` row (what the plan, the review and both would have cut) and the deterministic size stands.**
     `TradeCandidate.plan_input` freezes the queue-time reading for the send-time re-read. The `plan_cap` lever is registered in
     `claude_rungs` (R0 | R1, pre-registration `b2-v1`, `Lever.prereg`).
  3. *The pause and the triggers.* The trading process records regime changes, breakers, index shocks and held-name moves
     (`mastermind_triggers`, `MastermindTriggerRow`); where the plan input applies, a lot waits up to `mastermind.pause_minutes` (20)
     for an amendment. Inert at R0 and while `mastermind.enabled` is false.
  4. *The reviewer sees the plan.* `src/claude/plan_context.py` renders today's plan as a labelled `=== PLAN ===` block in the
     candidate review, with a plan-blind holdout (`mastermind.holdout_pct`, 25, by the scan's id); `review_outcomes` gains
     `plan_shown` and `plan_brief_id`, `claude_reviews` gains `plan_key` (a reused review never read another plan). The local
     Ollama reviewer and `/scan TICKER` are shown none.
  5. *Records and reports.* New `plan`, and richer `blocked` and `repair`, episodes; `python -m scripts.episode_report --lever
     plan_cap|ease|repair` (`ease` and `repair` have no bar and can never promote); the EOD demotes `plan_cap` under the b1-v1 rules.
     The `plan_cap` bars (pre-registration `docs/runs/run-2/preregistration-mastermind-b2.md`): at least 60 sessions counted from the
     first brief; the plan's cap below what the review alone allowed on at least 10 puts over at least 5 days where the review was
     absent or kept the full size; 4 consecutive passing claim-audit weeks, the newest ended no more than 21 days before the report
     is built. **The holdout is figures only: no bar reads it** (operator rulings, 2026-12-02).
  6. *The probability guardrail.* Python's exogenous questions with the market's N(d2) beside Claude's probability, settled from
     the date's settled close; `python -m scripts.probability_report`. Calibration record only.
  7. *The views and the surfaces.* `src/common/brief_view.py` (everyone else's read-only window), `GET /claude/plan` and the
     "Today's plan" card on `/more/claude` (read-only; the `RungsCard` and `EpisodesCard` words for the new levers).
  8. *Housekeeping.* The hedge capture funnel (`src/hedge/capture.py`'s `Funnel`, the `hedge_capture_funnel` setting,
     `python -m scripts.hedge_capture_report --funnel`: where an instrument's menu emptied). `tests/test_mastermind_b2_fence.py`
     and a new test in `tests/test_mastermind_b1_fence.py` (the scan, monitor and notifier only write the review records).
- **Fixed in B1's record.** The end-of-day run used to record episodes before its repair step built that day's proposals (the only
  writer), so B1 recorded **no `repair` episode** in its daily flow. `_record_repairs` now takes every unrecorded proposal of a day up
  to the run's under its own day; the **first run after the merge backfills** from Run 2's boundary.
- **Deferred on purpose (Part 1's view; Part 2 is built above).** Part 2 (the hedge roles: C1 and HP) and B3 (C2-C4,
  Track D, the L1 promotion). In Part 1 `mm_hp_letters` and `mm_stances` existed in `data/mastermind.db` with nothing writing them; Part 2's brief writes both
  and `plan_view.hp_letter` is called by the HP cycle. The hard lines 1-12 are now in CLAUDE.md (Part 2, Task 25).
- **Known limitations and open items.**
  1. ~~The brief's cost and latency are unmeasured until it runs.~~ **Measured 2026-12-30:** 15 briefs, 40 s on average and 65 s at most. The prompt can hold 16,000 tokens of facts and a larger prompt than `prompt_max_tokens` is not sent.
  2. **The pre-market price comes from yfinance** (the 08:45 check's falsifiers and gap flags); a falsifier
     falls back to the previous close and with neither is `unmeasured`; the gap check has no fallback and never flags without it.
  3. **The probability guardrail is cut at the Phase 4 ruling if no lever reads it.**
  4. **The pause lifts after 20 minutes, but an unamended plan cap then still applies** (the lot is judged as before), while spec
     §9.1 says the deterministic answer; to be decided before `plan_cap` is promoted. Inert at R0.
  5. **Trigger detection is awaited in the intraday cycle** and, once `mastermind.enabled` is true, makes price calls (SPY, QQQ and
     each held name): a slow price provider delays the rest of that cycle.
  6. **A run the launcher kills stays `running`** (read as a missing day, cause `no_plan`) and its in-flight call is not counted
     against the budget; a killed amendment's triggers are polled again.
  7. **A cap that binds only at send time is in no episode**, so the tail and posterior rules cannot see its loss. **Demotion reads
     all windows since Run 2**, does not demote on a window change in paper, and a demoted rung can be promoted again on its old
     signed report while its window holds (the pre-registrations say a fresh record; no code enforces it).
  8. **The wording about what the plan does changed on 2026-12-03** (the `=== PLAN ===` header, the brief's and the amendment's
     role): `plan_cap` ships at R0, so the plan's own cap is recorded, never applied; the plan's stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut` rung (R1 shipped, paper), so a stance can lower a CSP only through that cut.
     **Before `plan_cap` is promoted** the header and both roles must change again (they say the cap is not applied); numbers in the
     plan's prose become grounding references for the reviewer's own sentences; the `cut` record counts a plan-set size as the
     review's applied cut; the blocked menu includes record-only rows (`envelope_record`, `tech_cap_record`, `stacking_record`) and a
     floor lot's stored "deterministic" value is the let-through lot's.
  9. **Review reuse costs more calls on plan days:** the plan arm is part of the reuse rule, so about 5 in 8 of otherwise reusable
     intraday cycles reuse a stored review.
  10. **The claim audit samples the candidate and roll reviews, never a brief**; the brief's own claims are checked only by the
      validator's grounding.
  11. **The route reads `mastermind.db` up to about 40 times a request** (`day_states`), and its `brief`, `check` and `availability`
      sections come from two stores that can disagree briefly after an amendment; a falsifier state's key is joined by the brief's
      positional fact id and can be another falsifier's after an amendment whose own snapshot reuses an id.
  12. **The pause (`mastermind_triggers.recent`) holds on any trigger younger than `pause_minutes`, even when the amendment budget is
      spent and no amendment can come**, so a lot can wait the full 20 minutes for nothing. Inert at R0. **Resolved 2026-12-30:** a spent amendment budget ends the pause at once.
  13. **`_trim_to_plan` labels every record-only send `rung_r0`**, including a send where the `cut` rung or a switch, not the
      `plan_cap` rung, is what kept the plan from applying. **Resolved 2026-12-30:** the send now names the setting that kept it (the queue's own `rung_r0` label was right).
  14. **Running live since 2026-12-08:** 15 briefs, 19 checks and 11 amendments completed by 2026-12-29. Not yet seen in a browser: the "Today's plan" card was
      tested with vitest, tsc and eslint only (no theme or 390 px review, no da-vinci finish review).
- **Operator to-dos** are the plan's list (also SETUP §23): restart after the merge (trading before the API), copy the `mastermind:`
  block into the private `settings.yaml` (it ships off), read the pre-registration before turning the brief on, pin
  `mastermind.model` to a full id if a model update should start a new window, and turn it on only when `python -m scripts.claim_audit report` reads 4 of 4. *(2026-12-30: all done except the last. The brief is on, and no claim-audit week has been sampled yet: register, item 6.)*

---

## Built (2026-11-25 — Mastermind B1: the knowledge layer and the measurement substrate)

Plan `docs/superpowers/plans/2026-11-20-mastermind-b1-knowledge-and-measurement.md` (Tasks 1-29, spec
`docs/superpowers/specs/2026-11-12-mastermind-design.md` revision 5 §8, §10.4, §11, §5.2) on `feat/mastermind-b1`. Merged and running; the record starts 2026-12-01. **B1 grants Claude nothing**: the reduce-only `claude_cut` keeps its state (applied in paper at rung R1, record-only
in live), every other lever is R0.

- **Built.**
  1. *The fact layer.* Five deterministic, read-only blocks with ids and freshness: BOOK (`src/reporting/book_facts.py`: live marks,
     N(d2), the roll policy's answer, scenario losses, cushion), MARKET STATE (`src/analytics/market_state.py`), EVENTS 45 days
     (`event_facts.py`, with retail-sales dates added to the macro calendar), NAMES (`name_facts.py`) and TRACK RECORD
     (`track_record.py`, at most 40 lines and 1,500 tokens, cells only at n >= 10). `src/common/fact_types.py` holds the shapes and the
     freshness limits (a stale block shows no fact); `src/common/grounding.py` is the shared number and id checker (the news
     grounding now imports it). `src/claude/fact_context.py` puts them in the candidate review (at most 3,000 tokens) and the roll
     review (2,000); with every block stubbed far over budget the counted ceilings were 2,904 and 1,894. `claude.facts.enabled: false`
     restores the prompts as before. `src/claude/book_context.py` is deleted (the local Ollama reviewer lost its book block).
  2. *Monitor records.* `roll_answers`: each watched short's live mark (every `claude.facts.roll_mark_minutes`, RTH) and the roll
     policy's answers, with a dry run of `evaluate_roll` while the alert window is closed.
  3. *Structured roll review and X1.* `RollReview` gains `stance`, `evidence` and `backend`; `roll_reviews` stores it beside its
     decision; a disagreement that says close or hold becomes an `x1_proposals` row and, up to `claude.x1_max_per_day` (3), a
     **Close now (Claude)** button or a line on the roll decision card. A tap goes through the existing close path; nothing is
     sent by the proposal itself.
  4. *Stamps and outcomes.* `review_outcomes` (one row per review call: model, effort, prompt version and hash, context version,
     backend, the cause when no review came back, the fact snapshot, what grounding removed) and the same stamp on
     `claude_reviews`.
  5. *Measurement.* One fixed valuation (`eval/valuation.py`, shared with the sizing record), the pre-registered statistics
     (`episode_stats.py`: lever metric, placebo, dumb and skip controls, clustered bootstrap, posterior), the EOD episode recorder
     and resolver (`episodes.py`, `decision_episodes`, from Run 2's boundary) and the human-read report
     (`python -m scripts.episode_report`). The pre-registration is `docs/runs/run-2/preregistration-mastermind-b1.md` (`b1-v1`).
  6. *Rungs.* `src/storage/claude_rungs.py` and `python -m scripts.claude_rungs`: `cut` ships R1, `select`, `exits` and `repair` R0;
     promotion needs the P7 gate open, a signed report meeting the pre-registered bars and, in live, `apply_live`; demotion is free
     and automatic (live startup without evidence, a breaker for risk-changing levers, the posterior rule at 0.95 over at least 20
     clusters, the tail rule at `claude.rungs.tail_demotion_usd`, $2,500). The engine reads a rung only as a plain bool.
  7. *The blinded claim audit.* `python -m scripts.claim_audit`: two reviews a week into blinded packets, a human's claim verdicts,
     a weekly pass (at least 8 factual claims judged, none hallucinated, at most 10 percent misstated) and the run of consecutive
     passing weeks: **B2's gate is 4 in a row.**
  8. *The page.* Four read-only routes (`/claude/knowledge`, `/episodes`, `/rungs`, `/audits`) and four sections on `/more/claude`.
  9. *Housekeeping.* `mark --run 1` after Run 2 is allowed (the order check is on runs and instants together); the Run 1 line reads
     the run's own record (`src/reporting/run_record.py`); the sizing record's valuation moved to `valuation.py` unchanged in effect.
- **Deferred to B2, on purpose** (the plan's Roadmap; B2 Parts 1 and 2 have since built most of it, see their entries above, and C2-C4 and Track D went to B3): `data/mastermind.db` and `src/mastermind/` with `scripts/run_mastermind.py
  --kind brief|check|amend`; the ~17:30 ET post-close brief, the 08:45 pre-open check and conditional amendments; the L1 plan cap as
  a second input to the `claude_cut` clamp (record-only first); the 20-minute pause on amendments; the plan-blind holdout; the
  probability guardrail; the per-kind call governor; the hedge roles C1-C4, HP and Track D; Claude's endorsement of repair
  proposals; the R0 shadow on ladder-blocked and regime-trimmed lots and the "would ease" record; the VIX/VXN conditional payoff per
  premium dollar; hard lines 1-12 into CLAUDE.md. B2 waits on B1 merged and running, four consecutive passing audit weeks, the P7
  gate open and, for HP and C1-C4, a hedge instrument that quotes (at B1, XND returned IBKR error 354 and the QQQ menu was empty; both price since: `hedge_quotes`
  held 1,033 rows on 2026-12-03, QQQ 411 over 7 sessions from 11-18 and XND 622 over 6 from 11-20).
- **Known limitations and open items.**
  1. **The IV30 implied earnings move is not a straddle** (`IV30 x sqrt((days + 1) / 365)`); it reads low near earnings and the line
     is labelled `[M] IV30 move, not a straddle`.
  2. **HYG/LQD credit and index skew are dropped** from MARKET STATE (no keyless source in the estate).
  3. **`price_history` holds about one year**, so percentiles need 126 observations (`n/a` under it) and an earnings line shows the
     last 3-4 reported moves, not 8.
  4. **The demotion rule has low power (ruling R-G2).** Pre-registered at 0.95 / 20 after the spec's 0.9 / 10 demoted a good lever
     (+$100 a cluster) 14% of the time by week 26; the pre-registered rule demotes it 4-5% of the time but a harmful lever
     (-$100) only 25% (1.3 applications a week) to 46% (4.0 a week) of the time by week 26.
  5. **`select` and `repair` cannot earn evidence until B2 asks** (no episode records a Claude pick for them); `exits` has episodes
     but sits at R0, so its posterior and tail rules have nothing to demote in B1. The breaker rule demotes only risk-changing
     levers (`repair`), so the reduce-only `cut` is demoted by the live-startup check and the posterior and tail rules.
  6. **A taken `close` or `hold` is valued at the decision mid**, not its fill (no stored link ties a fill to the decision; adding
     one is a new write path on the trading side). A taken `roll` does get the realised replacement.
  7. **The posterior rule reads the applications since Run 2's boundary** (the episodes where Claude's pick departed from the
     baseline, as the pre-registered simulation counts them; the tail rule reads every applied one), so a prompt change (a new window) does not reset
     them. A live `cut` is demoted at each live startup until `claude_cut.apply_live` is true and a signed report exists: intended.
  8. **`review_outcomes` stores the shown facts, not a block's own `as_of`**, so `/claude/knowledge` cannot tell a stale block from
     an empty one and prints the snapshot's time, not the block's.
  9. **The audit's sampling pool excludes calls that returned no review**, and its consecutive-week count is strict (a failed,
     unanswered or unsampled week breaks the run), so a quiet week delays B2's gate and never brings it forward.
  10. **Retail-sales dates** (`config/macro_calendar.yaml`) were read twice from the Census release schedule through a summarising fetch tool and agreed. **Resolved 2026-12-30:** every Census row was parsed from the raw page and matches.
  11. **The review-reuse fingerprints** (`picture_key`, `prose_key`) do not change when a picture or prose crosses its freshness
      limit, so a reused review may have read a block that would now be withheld.
  12. **Review fix pass (2026-11-25), carried.** The whole-branch review's M3 (grounding references every number in the prompt,
      looser than R-D3's "fact blocks and candidate lines": a design change for the operator), M4 (a window's model reads
      `cli-default` when none is pinned), M6 (entry and roll episodes with no entry IV never resolve and carry no missing cause)
      are left as they are; M7 is cleared (a dry-run `evaluate_roll` writes no `risk_verdicts` row: only the scan records assessments), and M6 has not occurred. A Close now (Claude)
      tap against a roll that is still pending approval is shown and then refused (reject the roll first).
  13. **Verified live since 2026-12-01 except the X1 tap** (no X1 proposal has been made) **and the claim audit** (no week sampled). When written, unverified were: the marks and dry runs in RTH, the X1 button and its tap, the fact blocks on a real Gateway day, the
      token ceilings on real calls (the counted ceilings used stubbed blocks), `scripts.claim_audit` (only compiled, not run against
      the live database) and the four `/more/claude` sections (vitest, tsc and da-vinci lint only: no browser review or finish
      reviewer). The six `react/no-unescaped-entities` eslint errors that predated B1 were fixed 2026-12-30. `npx eslint .`
      needs `ESLINT_USE_FLAT_CONFIG=false`.
- **Operator to-dos** are the plan's list (also SETUP §22): restart after the merge, mark Run 1, copy `claude.facts`,
  `claude.x1_max_per_day` and `claude.rungs` into the private `settings.yaml`, read the pre-registration before the restart, spot-check
  the retail-sales dates, confirm `tail_demotion_usd`, check `claude_usage` a week later, and run the weekly claim audit.

## Built (2026-11-20 — Run 2 foundations as a whole: what is built, what is deferred, what is not yet verified)

The index to the Run 2 foundations entries below (Sections A and G have their own), written by the Task 34 doc sweep.
Plan `docs/superpowers/plans/2026-11-19-run-2-foundations.md` (Plan A) Tasks 1-33 on `feat/run-2-foundations`.
All sections are merged to `main` (59e87c4) and restarted 2026-11-20. Spec: Mastermind `docs/superpowers/specs/2026-11-12-mastermind-design.md`
revision 5 (§6A P1-P9, §15 Phase 0, §10.9); it amends the risk-envelope spec §3.4.1 (E4) and §3.4.4 (E15) (dated notes there).

- **Built.** A: run boundaries, the glide anchor and reset, the slow re-window, close-flat, the assignment backstop, run-scoped
  retention (the Section A entry below). B: R7's second glide (L(t) to 10% by week 26) and the fixed S20 limit of 25% (`s20_budget`);
  R11's underwater stacking across every book (`stacking_underwater_block` / `_halve`, behind `stacking_rule`); large-position slots that
  count LES shares. C: share origin (`src/storage/share_origin.py`: wheel, manual, value, les, hedge from the broker ledger), the nightly
  benchmark closes, the R6 scoreboard (the account against a 50/50 SPY/QQQ, the mandate state, P&L by book, the `[M]` put-write diagnostic),
  `GET /scoreboard`, the EOD headline and protection-status lines, and the Home Mandate card and Protections strip. D: the daily gate
  canaries, the activation ledger with process-start records, the P7 stabilisation gate (it shuts the `on` value of `leveraged_entry`,
  `leveraged_sleeve`, `spreads_paper` and `index_1x`), P5 (b) escalation at a 15% drawdown (paper only: no new put unless S10 is at or under
  L(t); repair proposals become must-answer cards; `/hold <id> <reason>`) and the unintended-position alarm. E: the `manual:` stock source,
  `/buy`, `/sell` and `/buyreason`, the 5-point discretionary budget and the `/trades/manual` web form. F: the universe review report
  (`python -m scripts.universe_report`), the reviewer-prompt, news and roll-prompt cleanups (the "Default to" wording gone, `claude_reviews`
  gains `model` and `prompt_version`), and the read-only scoring of the spreads plans and the news verdicts. G: Track V, below.
- **Deferred, on purpose.** (1) **P5 (c)**, the live version of the escalation: a live precondition, out of Plan A; every escalation path reads
  `off` in live. (2) **Plan B**, the Mastermind knowledge layer (the fact layer, the post-close brief and 08:45 check, record-only R0, the
  structured roll review, the hedge roles, Track D shadow, HP and R1 applied in paper): written after Plan A merges and runs, and waits on the
  activation ledger showing its signals, the P7 gate computed for 10 sessions and the mandate state posted for 10. Hard line 12's CLAUDE.md
  text waits with it (D10); only its mechanism, the switch refusal, is built. (3) The hedge capture faults of the time (XND error 354, the QQQ
  menu) are past: both instruments price since (1,033 `hedge_quotes` rows on 2026-12-03). E3 stays as the risk-envelope
  entries list it.
- **Known limitations and open items.**
  1. **The canaries test validators and today's config, not the wiring**, and the group-cap and underwater canaries size their synthetic line
     from the same config value they test, so a loosened `tech_cap_pct` would not fail its canary (R-16b; accepted: they test the gate, and the setting is the operator's); only S10, U_ew and S20 read the live limit.
  2. **The put-write diagnostic omits rolls** (it says so on its label). R-C1's MARA classification differs from the Run 1 record: the Jun 24 put
     is a system fill, so its shares are wheel here and were kept manual there.
  3. **`GET /scoreboard` reads the trading DB through the storage engine's read-write `session_scope`**, a second documented exception beside the
     universe composer to design invariant §4.2 (orchestrator ruling O-C1). The follow-up is a session parameter on the builders.
  4. **The manual-order web form (`/trades/manual`) got lint and the da-vinci pre-flight only**: no browser check at 1440 and 390 px and no
     finish reviewer (R-23d). It should get that pass before the operator relies on it.
  5. **Fixed in the review pass (2026-11-20):** `close_flat_campaigns` closed every open campaign on an empty `get_positions` list, which a
     failed Gateway sync returns without raising. The EOD now closes nothing when the book reads empty and the previous EOD's snapshot held
     a stock or short option, so a genuinely flat book closes one EOD later (the CLI stays an explicit operator action). The canary step
     stores a failed `step_error` day if it raises, `rollup_daily` returns `None` on failure so the EOD skips the verdict purge, and
     `spreads_view.day_plans` reads a corrupt plan row as a failed plan.
  6. **Fixed in the review pass:** the strategist rubric's "Most gate-passing trades are sell" sentence is gone (`PROMPT_VERSION` 2026-11-20.1).
  7. **P1's 50% threshold resets only GOOGL and META in the trading universe.** MSFT (TTM-to-median 0.58-0.60) stays outside the [0.3, 3] band;
     a 0.6 threshold would catch it. **Closed:** the operator set 0.5 (`rules.valuation.ttm_margin_min_share`, ruled 2026-11-19).
  8. **The API and the web still word Claude's value as "clamped drivers and a cap"** though `menu_v1` rows carry no clamp (R-32f): a wording lag only. **Resolved 2026-12-30:** both say a scenario letter; the prompt note's wording waits for the next Mastermind release (it opens a measurement window).
  9. **The P3 d calibration note stays** in `config/examples/risk_limits.yaml` (the `max_risk_units_per_*` comment, "Re-derive ... before
     trusting them") until the operator rules (Operator to-do 6, `python -m scripts.activation mark calibration_ruled`); it is an open defect.
  10. **P1's reset fires on any positive-FCF margin collapse, not only a capex ramp** (review M3): an operating collapse with small positive
     FCF also takes the 5-year-median-margin base (a higher value). **Closed:** the capex condition was ruled and built 2026-11-20 (`capex_ramp_min_ratio` 1.5).
  11. **Live: Telegram `/buy` Send places on one tap, while the web confirm needs a second** (review M4). Decide before going live.
  12. **The discretionary budget reads manual shares from the ledger**, so a `/buy` that filled but is not yet ingested is under-counted by the
     next `/buy` (review M5). A soft limit only: the envelope stays hard.
  13. ~~The sleeve canary tests `sleeve_contracts`' arithmetic, not the gate's `sleeve_cap` wiring (review M6).~~ **Resolved 2026-12-30:** it runs the gate's own rule.
  14. **`spreads_view.open_legs` keys every leg on `spreads.underlying`** (review M7): a book trading SPX or XSP while the config says SPY would raise the position alarm daily. (By design: the config names the class the book trades, and the alarm is right if they differ.)
  15. **Nothing band-checks the effective fair value since v5 removed the cap** except the extreme-letter breaker; the sanity quarantine covers
     only the VALUE NOTE.
  16. **Live since 2026-11-20:** the start records, 20 clean canary sessions and an open P7 gate, and the glide. **Not yet seen live:** the 15% escalation and the position alarm (nothing has tripped them) and `/buy` and `/sell` (nobody has used them).
- **Operator to-dos** are the plan's list: mark the Run 2 boundary (SETUP §21), copy the new keys into the private configs, rule on the
  universe edit (R12) after the first `universe_report`, and keep `leveraged_entry` at `record` until `python -m scripts.envelope gate` reads open.

## Built (2026-11-19 — Run 2 foundations, Section G: Track V, the value verdict as a scenario menu)

Built (Plan A Section G, `docs/superpowers/plans/2026-11-19-run-2-foundations.md` Tasks 29-33), inside the second written
exception: Claude's value verdict chooses a letter and never types a number.

- **The GOOGL / META fair value** was a method fault, not a units or data fault: the base of every method was the trailing-twelve-month FCF
  less SBC, a trough in the 2026 capex ramp (GOOGL TTM capex 89% of operating cash flow). Operator ruling R-G1 (2026-11-19): an operating name
  whose TTM FCF margin is under 50% of its own 5-year median takes the median margin as its base (`rules.valuation.ttm_margin_min_share`). GOOGL
  and META land at 0.34-1.43x price on both lists; MSFT (ratios 0.58 and 0.60) is not reset and stays at 0.19x and 0.285x. **Operator ruling O-G2
  (2026-11-20) adds a capex condition** (`rules.valuation.capex_ramp_min_ratio`, 1.5): the reset fires only when TTM capex / operating cash flow is
  also at least 1.5 times the name's own 5-year median (GOOGL 2.6x, META 1.9x; MSFT's 1.85x would pass but its margin does not trigger), so a deteriorating
  business with a flat capex ratio is not reset; no capex or OCF history, or a non-positive OCF, means no reset.
- **The sanity quarantine:** the VALUE NOTE prints `fair value withheld (failed the sanity band)` for a list whose fair value is outside 0.1-10
  times the price (`value_text.sanity_quarantined`); the verdict stays.
- **The scenario menu** (`claude_valuation.build_menu`): five scenarios A-E, each driver at a fixed quantile of its filed-history bound; Claude
  returns a letter or X ("no view"), validated name by name (an out-of-menu letter or a number is X; an Ollama reply is forced to X and is never an opinion). The
  effective value is the chosen scenario's, with no 1.5x cap; **X means Python's own fair value with Claude's verdict still applying (operator ruling O-G2, 2026-11-20,
  reversing R-32a's "X means the whole baseline")**, bounded by Python's price and timing gates, so an X verdict can still make the value book auto-buy through
  the usual gates; the breaker's cap-binding leg is replaced by an extreme-letter leg
  (`claude.breaker.extreme_share_max` 0.35). `value_claude_verdicts` carries `method` (`menu_v1`; `drivers_v1` on every earlier row, which is no opinion),
  `letter` and `menu_json`. Ruleset **v5** is pinned (`90b7327aaba2`; re-pinned from `4a6f404ef2f8` for `capex_ramp_min_ratio` before any deployment).
- **Known limits:** (the API and the web described Claude's value as clamped drivers and a cap until 2026-12-30); the first v5
  night starts Claude's effect afresh (v4 opinions lapse until a name is read again); the menu's C scenario is not Python's own value (growth sits at the
  midpoint of its bound), so a chosen C can lower the effective value; an X verdict that Python's price or timing gates would stop still stops (it cannot lift a name over them).

## Built (2026-11-19 — Run 2 foundations, Section A: run tooling)

Run boundaries, the glide reset and anchor, the slow re-window, close-flat, the assignment backstop and run-scoped
retention: built (Plan A Section A, `docs/superpowers/plans/2026-11-19-run-2-foundations.md` Tasks 1-6). It adds no
authority and changes no gate.

- **Run boundaries** (`src/storage/run_boundary.py`, `scripts/run_boundary.py`): one `run_boundaries` row per run start, never rewritten. SETUP §21 is the procedure.
- **The glide** starts at the boundary's ET date; `scripts.envelope reset-glide` (refuses above target without a flag) and `rewindow-slow-breaker` re-anchor it and the slow window.
- **Campaigns**: `close-flat` (also nightly in the EOD) closes campaigns with nothing held; the assignment **backstop** reads the broker ledger, because the position-diff detector cannot see a rolled leg or one the external-close reconcile already booked flat (the GOOGL Oct 26 assignments, diagnosed in the plan's Progress log).
- **Retention** is run-scoped: nothing at or after the previous run's start is pruned from `portfolio_snapshots` or non-generator `risk_verdicts`; generator rows keep 14 days; a permanent `risk_verdict_daily` rollup keeps every count.
- **Known limits**: the backstop applies an assignment only to the open campaign of its underlying and never to one opened after it; a second assignment inside one open campaign accumulates until `close-flat` closes the campaign; it has run in the live daemons since 2026-11-19.

## Built (2026-11-18 — the risk envelope as a whole: what is built, what is deferred, what is not yet verified)

The index to the risk-envelope entries below (Sections B-J, newest first), written by the Section K doc sweep.
Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 1-37, merged to `main` and running since 2026-11-18. Spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md`. The branch passes the full suite (6,290 tests),
ruff and mypy.

- **Built.** A: the data-gated switches, notices and result files (`envelope_switches`, `scripts/envelope.py`,
  `notices.py`) and the static macro calendar (`config/macro_calendar.yaml`). B: the spreads book's fixes (the
  calendar and halt reach its gate, caps in shares of NLV with a month stop, the cost standard, its P&L in the
  wheel's daily loss leg, shadow until the paper bar). C: leveraged-ETF CSPs off by default, the universe
  template and SPY IV restarted, the IV sanity flag, the Nasdaq-100 breadth oscillator and the Leveraged Entry
  Signal (record only). D: the shock engine, its inputs, the envelope and its glide, the EOD lines, `GET /envelope`
  and the web card. E: hedge-menu and SPXW wing quote capture with their cost reports. F: the envelope gate
  (ships `record`), value-book buys under it, the index collateral class. G: the slow drawdown breaker, the
  leveraged sleeve, the `index_1x` multipliers and T20 limit, the tech-linked cap and the stacking rule. H: the
  survivability harness and the replays. I: tap-only book repair, the stock order path, trims, de-lever, LES share
  orders. J: the buy-to-open order path, `validate_hedge`, the bridge hedge, its record and fence.
- **Deferred, on purpose.** (1) **E3, the spreads move to SPXW and SPY to the wheel (plan Task 39)**, until the
  PASS notice (`spxw_ready` set from Task 17's cost report) and a flat-book cutover; it is a separate worktree and
  a separate plan task. (2) **The research sessions:** the wheel-faithful index-class replay (E10, `index_1x`)
  and the hedge monetisation replay (H5, `hedge_monetisation`) are not scripts; they are meant to be run as Claude
  Code research sessions that each write an `EnvelopeReportResult` file, so those switches stay at their defaults
  until then. (3) **Live plans for the spreads book and for the hedge:** both idle in live (`run()` refuses
  `LIVE_TRADING=true`; `validate_hedge` refuses every `hedge:` order, `hedge_paper_only`); going live needs its own
  plan and ruling. (4) **The stock path's tap-only rule (P10):** a repair proposal, a trim and a de-lever never go
  out without a human tap at any autonomy level; this is a ruling, not a gap, and the only automatic stock path is
  LES, paper only, behind `leveraged_entry`. (5) Claude's hedge roles and the `hedge:claude:` budget (the Mastermind;
  reserved and refused here when this was written; HP, built in B2 Part 2, is the `hedge:claude:` budget now, paper only and gated). (6) Continuing the bridge past its review record needs a fresh ruling (E4).
- **Known gaps and what needs verifying.** (1) **The replays were run on real data on 2026-12-30**, as dry runs on a copy of the database (no result file was written, so no switch moved); the results are in Section H below. The spreads backtest still needs the operator (ThetaData). (2) **`config/breadth_constituents.yaml`
  exists** (written 2026-11-18 from Nasdaq's weighting export and Invesco's QQQ holdings: 101 tickers as of 2026-11-17);
  refreshed 2026-12-30 after the December reconstitution (as of 2026-12-29; next: March 2027). (3) **The BLS dates** (39 CPI, PPI and Employment Situation rows of `config/macro_calendar.yaml`) were read a third time on 2026-12-30 and all agree (bls.gov refuses a plain download, so never from raw HTML). (4) **The SPXW and XSP exchange fees ship
  `null`** in the spreads example; fill them before E3 (a class with a `null` fee reads BLOCKED in the cost report).
  (5) **XND's contract fields and paper quotes work**: 2,271 captured quotes by 2026-12-29 (QQQ 1,858). (6) **Needs live-paper verification,
  mocked tests only so far:** the first tapped trim and de-lever (qualify, quote, fill, the ledger row's
  `orderRef`), the first LES buy once `leveraged_entry` is `on` (its `les:` ref reaching the ledger as
  `book="les"`), and the first bridge hedge order (the BAG sign of a vertical, XND's tick sizes, IBKR's behaviour
  on the QQQ `exerciseOptions` lapse instruction).
- **Operator to-dos:** `SETUP.md` §20, "After the merge: your checklist".

## Built (2026-11-15 — risk envelope Section I: book repair, the stock order path and LES shares)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 30-32 and 32a, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.7, §3.5.1, §2.7. Merged and running since 2026-11-18.

- **Tap-only repair proposals** (Task 30, `src/engine/repair.py`, `src/orchestrator/repair_cards.py`,
  `repair_proposals`): each EOD, covered-call overlays (the day's covered calls on still-uncovered shares) and,
  while S10 is above L(t), "stop adding" on the names with the largest S10 share; each card shows S10_gross and
  U_ew before and after beside L(t), and every proposal is shadow-valued each evening from stored closes, tapped or
  not. **The stock path's tap-only rule (P10):** a repair proposal, a trim and a de-lever are never sent at any
  autonomy level without a human tap; a `TradeCandidate.tap_only` card (the leveraged below-basis covered call
  while `leveraged_cc_auto` is off) is never auto-queued. The covered-call floor reads the `cc_basis_floor`
  switch under the configured `min_strike_vs_basis` (the ceiling).
- **The stock order path; trims** (Task 31, `src/execution/stock_orders.py`, `risk_engine.validate_stock_order`,
  `src/execution/repair_orders.py`): a `LimitOrder` at the mid of a fresh quote, gated at decision time and again
  at send time, its `orderRef` written to `orders.order_ref` before `placeOrder`; a sell never takes a value-book
  or LES share or a share under a short call; a buy must pass the envelope. A trim proposal (while S10 > L(t))
  sells the shares that take `envelope.trim_points` off S10, only on a tap. **Known limits:** stock fills are not
  written to `fills` (the ledger counts them); an order the broker never confirmed cancelled stays `submitted`
  until the next ET day (`resolve_stale_stock_orders`); a stock order that crashed before `placeOrder` is marked
  rejected at the next start. **Not yet seen (the list near the end of this file):** the first tapped trim on the paper account
  (qualify, quote, fill, the ledger row's `orderRef`).
- **De-lever** (Task 32, `engine.repair.delever_proposals`, `repair_orders.execute_delever`): a daily tap-only
  card per held leveraged ETF: sell its uncovered wheel shares, then (unless "Sell only") buy the governing twin
  at up to the same beta-dollars, sized to the share of the sell that filled; each leg is its own gated order and
  the twin buy must pass the envelope. S10 barely moves (same index beta-dollars); what goes is the gap and decay
  tail, which the card does not price.
- **LES share buys and trend-break sells** (Task 32a, `src/execution/les.py`): the one automatic stock path, paper
  only, behind `leveraged_entry` (ships `record`: `les_record` rows, nothing sent; refused in live always). LES
  shares are their own book (`les:<id>` -> ledger `book="les"`), outside the wheel's count W, its covered calls and
  its trims; `books.les_exposure()` now reads them from the ledger and the envelope counts them at leverage.
  **Known limits:** ~~the web trade ledger shows an `les` execution as "manual"~~ (**Resolved 2026-12-30:** `les` is a book of its own there);
  `capital.seed_budgets` and the tech-linked tally read the wheel's view and so leave LES shares out (the sleeve
  cap and the envelope count them). **Not yet seen (it needs the switch `on`):** the first LES buy's `orderRef` reaching
  the ledger as `book="les"`.

## Built (2026-11-15 — risk envelope Section H: replays and the harness)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 26-29 and 29a, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.4.4, §3.4.6, §3.5, §3.7.1, §2.4, §2.7. Merged. Every replay reads the trading database read-only and writes only its result file
and a text report under `data/envelope_reports/`; the EOD run turns a PASS on in paper (a FAIL or "no result" never
turns anything off, P11). **First run on real data 2026-12-30**, as dry runs on a copy of the database (data to 2026-12-29), so no result file exists and no switch moved:

| Replay | Result | What it means |
|---|---|---|
| Slow breaker (E14) | PASS at 8% | The real drawdown peaked at 22.6%, so all four thresholds trip in it; 8 is the lowest. The "at most 2 trips in the first year" half is weak evidence: it replays today's small book, whose worst fall was 0.9%. The switch is set to 15 by hand |
| Leveraged sleeve (E7) | FAIL | 8 lots, -$628 in all; one TQQQ put lost $1,144. The switch stays `off` |
| Tech cap and stacking (E15) | No result on its set window; FAIL on a longer one | To 2026-11-12: 9 `claude_cut` rows of the 10 required; each rule catches 8 of them. To 2026-12-29 (not the test the ruling set): of 22 cut rows the tech cap catches 8 and stacking 10, where 14 are needed; of 14 profitable opens they block 2 and 0 |
| Covered-call floor (E12) | No result | No shares are held, so there is no call to sell |
| Survivability harness | FAIL | Not a verdict on the envelope. The test asks that the most aggressive path (25.4% worst 20-session fall) be no worse than today's book left alone (5.7%), and today's book is nearly empty. No lot was admitted over a limit. It also wants 10 sessions in `record`, and there was 1 before the envelope was turned on |
| LES (L8) | No verdict: a human must look | It meets the test (Sharpe at least the 200-day filter's in 3 of 4 cells, a smaller worst fall than buy-and-hold in 4 of 4), but 12 of its figures differ from the spec's by more than 0.5 points. Filled on the same close only 2 differ, so the spec's figures were probably same-close fills, which cannot be traded. Prices from the 2026-11-19 cache |


- **The survivability harness** (Task 26, `src/reporting/survivability.py`, `scripts/envelope_harness.py`): the
  analytic worst case, and today's book replayed on the panel two ways (status quo against always-most-aggressive
  under the envelope). `passed` needs P2 and 10 record sessions with no P1 defect; a P2 pass with too few record
  sessions is "no result". It needs the envelope to have run in `record` for 10 sessions before it can PASS.
- **The tech-cap and stacking backtest** (Task 27, `scripts/envelope_rules_backtest.py`): each rule's production
  function replayed against the `claude_cut` rows and the profitable uncut system CSP opens of Oct 13-Nov 12; a
  rule passes on its own (trims or blocks at least 6 of 10 cut rows, blocks at most 25% of the profitable uncut
  opens) and writes its own result file (`E15_tech_cap.json`, `E15_stacking.json`).
- **The slow-breaker threshold replay** (Task 28, `scripts/slow_breaker_replay.py`): E14's pick of 8, 10, 12 or 15
  percent from a real-NLV slide check and a synthetic first-year episode count; writes `E14.json`, which the EOD
  run applies by setting the `slow_breaker` switch to the threshold (paper only). **An E14 replay with data always
  passes**: when no threshold qualifies it writes `passed: true` with the spec's fallback, 15 percent
  (`fell_back_to_15: yes` in the metrics, and the notice reads `E14 PASS (fallback: no threshold qualified)`); only a
  missing series gives no result. The real NLV series is the
  `portfolio_snapshots` history, which is short (it starts in October 2026); when it holds under 5 sessions of the
  slide the synthetic series stands in and the report says so.
- **The sleeve replay and the covered-call floor replay** (Task 29, `scripts/sleeve_replay.py`,
  `scripts/cc_floor_replay.py`): E7 (the lots the sleeve would have opened, valued under the wheel's leveraged
  rules; total P&L at least 0, no lot over 1% of NLV, at most 2 open) and E12 (floors 1.00, 0.95, 0.90 with a
  0.20-delta call; the lowest floor that nets at least 0 against 1.00 and does not raise S10 is applied), plus the
  leveraged class's own E12 result (`E12_leveraged.json`). **Approximations:** the sleeve's below-200-day path
  stands in the name's RSI turn and a higher close for the bottoming signal (the support condition is not
  replayed); the covered-call replay uses the snapshot's `avg_cost` as the basis (not the campaign-adjusted one).
- **The Leveraged Entry Signal replay** (Task 29a, `scripts/les_replay.py`): L8's four cells (synthetic 3x and
  real ETF, QQQ->TQQQ and SOXX->SOXL) for buy and hold, the 200-day filter and LES, on daily closes from 1999
  through the price provider; PASS when LES's Sharpe is at least the filter's in 3 cells and its drawdown is no
  worse than buy-and-hold's in all 4. It prints the spec §2.7 figures' reproduction gaps and writes no verdict on
  a gap over 0.5 points. Run 2026-12-30 as a dry run from cached prices (the table above); `LES.json` does not exist until the operator accepts it. The fill convention (a signal on a close is
  filled on the next close, the first return earned the session after) is this build's reading of "entry at the
  next close" and is compared against fill lag 0 in the output. `yfinance_backend._period_for_lookback` gained a
  `"max"` bucket for lookbacks over 3,660 days (it ended at `"10y"`).

## Built (2026-11-15 — risk envelope Section G: limits behind switches)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 22-25, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.4.3-3.4.5, §3.5, §3.8. Merged. Every limit is a deterministic reason in the Rules Engine or the sizer behind a data-gated switch
(`src/storage/envelope_switches.py`); in live every switch reads its default, so nothing here applies in live.

- **The slow drawdown breaker spanning books (Task 22, E14).** A 20-session net-liquidation drawdown leg
  (`circuit_breakers.evaluate_slow_breaker`) at the `slow_breaker` switch's threshold (off, 8, 10, 12 or 15
  percent; ships off). A trip writes `slow_breaker_tripped`: the spreads service opens nothing (Task 3's reader)
  and the wheel's total CSP allocation is multiplied by `csp_budget_fraction` (0.5) in the generator, the gate
  and the send-time re-fit. It is not a halt, and only a human resets it (`scripts.envelope reset-slow-breaker`,
  which restarts the window). Evaluated on every scan and every order poll. (Demoting Claude's risk-changing rungs came later, with the rungs: Mastermind B1.)
- **The leveraged sleeve (Task 23, E7, L1-L4).** Behind the `leveraged_sleeve` switch (ships off, off in live) a
  leveraged ETF may open a cash-secured put only inside the sleeve: above its governing index's 200-day the LES
  pullback is the signal (3% tier, 6% with the washout); below it only the bottoming signal + a sigma-60 drawdown +
  IV rank >= 50 at the 1.5% half tier. DTE 7-14, |delta| 0.15-0.20 (replacing the put's bands), one lot per name per
  3 sessions, two open; the size is the tier's room, leverage-weighted with every leveraged put and LES share, in whole
  lots rounded down. Reasons `sleeve_window`, `sleeve_pace`, `sleeve_cap` at the generator and the gate. A missing
  or stale (> 5 days) signal fails closed. (The LES share path is built: Task 32a.) **Accepted:** the below-trend path at send time trusts the card's frozen tag (no bars there); an LES signal's
  bottoming condition uses the name's ladder signal or its bucket's market flag (the governing index has no signal
  of its own).
- **The index class's multipliers and the T20 limit (Task 24, E10, H8).** `regime.csp.budget_multiplier_by_class.index_1x`
  ({normal 1.0, cautious 1.0, stressed 0.8, crisis 0.5}) replaces the {1.0, 0.7, 0.4, 0.1} budget multipliers for
  `portfolio.broad_index_etfs` (QQQ) while the `index_1x` switch is on (ships off, so recorded as `index_1x_record`
  while off; off in live). It eases both the name's budget and the total CSP allocation. The report that turns it on is a research session, not a script (E10, "Not built" above). The T20 limit was already wired in Task 13; Task 24 adds its
  end-to-end tests (`t20_limit` off: T20 is displayed only; on: `t20_budget` at the generator and the gate).
- **The tech-linked cap and the stacking rule (Task 25, E15).** `tech_cap` (ships off, off in live): leverage-weighted
  tech-linked exposure (stock + short-put strike x 100, TQQQ and SOXL at 3x, value-book stock added) may not exceed
  `envelope.tech_cap_pct` (60%) of NLV for a new tech-linked put (`tech_linked_cap`; the generator trims, the gate
  refuses). `stacking_rule` (ships off, off in live): halve a new put (rounded down; one lot is refused) when the name
  has an open short put within 7 days of the new expiry (`stacking_halve`); block it (`stacking_block`) on an ITM
  short put or 2 same-day sends. Off, each records what it would have done (`tech_cap_record`, `stacking_record`).
  The replay that turns each on (Task 27, E15: it must block or halve at least 6 of the 10 `claude_cut` rows and block at most 25% of profitable uncut opens) is built (`scripts/envelope_rules_backtest.py`; results in Section H: no pass yet). The operator set `stacking_rule` to `on` by hand on 2026-11-18. The halving counts short puts only (a covered call is not
  stacking) and the gate's halved size is half the card's capital-fitted base, so a card the generator halved always passes.

## Built (2026-11-15 — risk envelope Section F: the envelope gate)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 18-21, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.4.1-3.4.2, §3.5, §3.6, §3.10.7. Merged; **the operator set `envelope_enforce` to `on` on 2026-11-19 (paper).** The envelope ships at `record` (P1): every test below runs and its would-block reasons are written to `sizing_actions` (kind `envelope_record`); nothing is refused
until the switch is `on` (paper only; live always reads `record`).

- **No reason erased (Task 18, P4, code fact C1).** `risk_engine.validate_candidates` collects the value
  book's `combined_name_cap` and the envelope reasons apart and appends them after the regime rewrite to
  `regime_budget` and the guaranteed-floor clear, which used to erase them (HOOD 75P went out as a floor lot
  on 2026-11-09 at a nominal gross of 1.40).
- **U_ew replaces the wheel's nominal gross check (Task 18, ruling Q3).** The wheel no longer reads
  `portfolio.max_gross_notional_pct`; every opening CSP is tested against U_ew (`gross_budget`) and, with the
  live-IV inputs Task 19 supplies, S10_gross (`shock_budget`) and T20 when its switch is on (`t20_budget`).
  The value book keeps `max_gross_notional_pct` as its fundable gate.
- **Leverage weighting (Task 18, §3.5).** A leveraged ETF's stock and short-put collateral count at leverage in
  the per-ticker collateral tally (and so the large-position slot) and the CSP budget, in the generator, the
  gate and the send-time regime fit; cash and risk units stay at face. A held leveraged position above a third
  of the per-ticker cap now occupies a large slot.
- **S10_gross <= L(t) at the generator, the gate and send time (Task 19, P3, H7, Q4).** The CSP generator
  trims to the room (`envelope.max_contracts_under`), the scan's and the order poll's Rules Engine refuse a put
  still above it, and the executor re-prices the put's own line at the fresh quote's IV before `placeOrder`.
  The order poll measures the book on live IV itself. Covered calls, rolls and closes are never tested; a long
  option never makes room (gross). Missing live IV, a failed measurement or an unreadable switch fails closed
  (`envelope_unmeasured`). In `record` each of the five places writes an `envelope_record` row.
- **Candidate betas (2026-11-19 fix).** `shock_inputs.build_inputs` reads betas for the whole put universe (`candidate_symbols()`), not only the book's names; before, `envelope_enforce on` refused every put on a name not held `envelope_unmeasured` (seen in `record`: 69 of 96 rows).
- **Value-book buys under the envelope (Task 20, ruling Q2).** Each Stage 3 cycle measures the whole book on live IV (`stage3.value_envelope`) and every buy is gated at send time on S10_gross after the buy <= L(t) and U_ew <= its limit (`envelope_shock_budget`, `envelope_gross_budget`, `envelope_unmeasured`; stock is linear: beta x 0.10 / NLV per dollar). An envelope-blocked buy is refused outright and opens no funding request (`FUNDABLE` stays the nominal gross cap, which the value book keeps). The value book never starts the glide, so while `on` its buys wait (`envelope_unmeasured`) until the wheel's first live measurement has started it. In `record` the would-be refusals are kept on the proposal (`gate_json`, `envelope_record:` prefix), not in `sizing_actions` (the value fence keeps `src/value/` off the wheel's tables). T20 is not tested for a value buy.
- **The index collateral class (Task 21, spec §3.6, E9).** `portfolio.broad_index_etfs: [QQQ]` and `broad_index_etf_collateral_pct: 15.0`: one QQQ lot the account does not yet hold may reach 15% of net liq without a large-position slot (the sizer and the gate alike); a second lot needs a slot; sector, CSP, cash, U_ew and S10 still count it. SMH and SOXX are not in the class. The operator's private `risk_limits.yaml` needs the two keys (absent: no class).
- **Known limitations (Task 19):** a candidate's own line is priced at the IV its chain quote carried, which on a
  delayed-data paper account can be Yahoo's (the book's lines are always live IBKR IV); the generator and the
  gate run on the cycle's one measurement, so a strike sized early in a long scan meets a book that moved
  minutes later only at the order poll and the executor. With no envelope at all in `record` (a failed
  measurement), nothing is recorded (an unmeasured room is).

## Built (2026-11-14 — risk envelope Section B: the spreads book's fixes)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 3-7, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.2. Merged and running since 2026-11-18.

- **The calendar and the account's stops reach the spreads gate (Task 3).** FOMC decision days in the
  committed `config/macro_calendar.yaml` stop new spreads entries all day (`risk.calendar_block`,
  default `[FOMC]`; reason `macro_event_day`); the 08:30 prints are not blocked unless listed. The
  wheel's master halt and the slow drawdown breaker (`system_settings`, read strictly each cycle) stop
  new entries too (`account_halted`, `slow_breaker`); an unreadable state blocks and alerts; exits keep
  running. Before this, the only spreads halt was `data/spreads.halt` and the Oct 28 FOMC day traded.
  The slow breaker itself is Task 22 (Section G, below): its key is absent until it first trips.
- **Spreads risk in shares of net liquidation; the month stop (Task 4).** The spreads caps moved from
  the book's notional `starting_capital_usd` ($100k, 10% a trade: ~$10k, 1.5% of NLV) to the account's
  NetLiquidation: 0.5% of NLV per trade and in total, today's realised + open loss at 1% stops the day,
  the month to date at −2% sets a month stop only `python -m scripts.spreads_reset_month` clears, and the
  excess-liquidity floor is 40% of NLV. An unknown NLV blocks entries. `starting_capital_usd` only feeds
  the P&L report; the old capital keys load and are ignored. (The backtest sized off its replayed
  capital as an NLV stand-in until Task 7 gave it `--nlv`.)
- **The cost standard (Task 5).** Per leg: the measured median crossing ($0.01) plus a stated margin
  ($0.01), and IBKR's commission ($0.65) plus the class's exchange fee; the executor's shadow fills,
  the menu's break-evens (`be_nominal_exits`) and the picker's round-trip cost all read
  `src/spreads/menu.py`. `python -m scripts.spreads_costs` measures it against the record (read-only).
  **Known limitations:** (1) the SPXW and XSP exchange fees ship `null` (not taken from IBKR's fee page
  in this build): that blocks their cost report and refuses an enabled book trading either class at
  config load; fill them before the E3 cutover (Task 39). (2) The measured $0.01 is the crossing per
  spread side, and the standard charges $0.01 + $0.01 on each of two legs, so the modelled entry cost
  per side ($0.04) is unchanged from before and about 4× the measured crossing: conservative by
  design, re-measure before narrowing it. (3) Candidates carry no instrument column, so the report
  attributes every candidate to the configured `trading_class`.
- **The spreads book counts in the wheel's daily loss leg; the Nov 10 lessons pinned (Task 6).** The
  circuit breakers' daily mark-to-market leg adds the spreads book's real-mode (paper/live) P&L for
  the day, realised + open, when it is a loss, read through the new read-only
  `src/common/spreads_view.py`; the trip card names the loss by book. The late-fill path of `9da9e8a`
  and the broker/DB-mismatch entry block now each have a regression test that replays Nov 10.
  `src/common/spreads_view.py` is the second, read-only window beside `src/common/books.py` (in root `CLAUDE.md`'s spreads fence since; fenced in `tests/test_web_fence.py`).
- **Shadow until the paper bar; the backtest on the new standard (Task 7).** `mode: paper` trades paper
  only while the data-gated switch `spreads_paper` is `on`; otherwise the service trades the shadow
  book (day card: *shadow until the backtest passes*) and winds down any paper spread still open. The
  backtest sizes at the live shares of `--nlv` (default: the latest portfolio snapshot), fills on the
  cost standard, and `--report` writes the P8 paper bar to `data/envelope_reports/spreads_paper.json`,
  which the EOD run applies (a PASS turns the switch on, in paper only). **Owed by the operator:** the
  ThetaData run itself (Operator to-do 6): the harness has still never touched a real Theta Terminal,
  so expect fixes on first contact; until a PASS, the spreads book records shadow only. The switch is
  read at service start: `./ibkr restart` after it changes.

## Built (2026-11-14 — risk envelope Section E: quote capture)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 16-17, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.3, §3.10.4, §3.10.8. Merged and capturing since 2026-11-18. Capture only: no order path.

- **Hedge-menu quote capture** (`src/hedge/`, Task 16): XND and QQQ put legs (outright and verticals at least
  10% wide, 60-120 DTE, long |delta| 0.15-0.30) quoted twice a session (10:30 and 14:30 ET) into
  `hedge_quotes` from `approval_service`'s intraday loop, on the scan connection, at most ten lines at a time,
  waiting while a scan runs. `python -m scripts.hedge_capture_report` computes ruling H4 (XND if its median
  quoted spread is at most 8% of mid, its size covers the bridge on 80% of captures and its cost per protected
  point is at most 1.5x QQQ's, over at least 20 sessions; else QQQ) into `data/envelope_reports/H4.json` and
  `H4_fallback.json`. `src/hedge/` is on the regime fence's deterministic list and has `tests/test_hedge_fence.py`.
- **SPXW wing capture** (`src/spreads/wings.py`, `chain.py`, `service.py`, Task 17): with the SPY baseline
  candidate, the same vertical on SPXW (25- and 10-wide) and XSP (5-wide) is quoted at the same distance in
  expected moves into `spread_wing_quotes` (shadow data, quotes only, never an order, inside
  `max_market_data_lines`, after the entry decision, a failure costs only the sample).
  `python -m scripts.spxw_cost_report` compares all-in round-trip cost per $1,000 of max loss against SPY's
  over at least 15 sessions and writes `E3.json`; it needs the SPXW and XSP exchange fees (shipped `null`,
  which blocks it), and a PASS needs the spreads paper bar too and only notifies (`spxw_ready`; Task 39 is the
  cutover).
- **The hedge book** (Task 33, H9): its own tables (`hedge_programme`, `hedge_orders`, `hedge_fills`,
  `hedge_marks`, written only by `src/hedge/store.py`), `Strategy.HEDGE` / `HedgeCandidate`, the read-only
  `src/common/hedge_view.py`, `book="hedge"` in the ledger (by `hedge:` ref or the XND underlying), the
  hedge's contracts dropped from `get_positions()` (XND by underlying, QQQ by `conId`), `wheel_shares` and
  the trade ledger leaving hedge rows out, and `reconcile_external_closes` skipping `hedge:` refs. XND may
  never be a universe or spreads-book name (`Config._hedge_isolated`). The trade ledger's FIFO pairs a long
  open and close into one closed "Buy" trade (tested; spec §3.10.10's [U]).
- **`validate_hedge`** (Task 34): the Rules Engine's only gate in front of a hedge order (budget caps H3, max
  loss = debit, no naked short leg, `hedge.underlyings`, the contract clash both ways, the QQQ-route rule both
  ways, the H5 DTE and delta windows, a two-sided fresh quote within 8% of mid, the H6 stress block with the
  self-funding roll carve-out, halt and slow breaker, hedge delta at most 50% of the book's beta-delta, every
  `hedge:` order refused in live and `hedge:claude:` refused always when this was written; since B2 Part 2 a `hedge:claude:` order passes only under HP's own context, in paper, with the P7 gate open); scoped out of the income gates.
- **Hedge orders** (Task 35): `order_builder.build_hedge_order` (a BUY limit at mid to open, a SELL to close; a
  BAG for a vertical via `build_hedge_combo`) and `src/hedge/executor.py::execute_hedge` on clientId 32
  (`ibkr.client_ids.hedge`; client ids are now refused at load if two share one): every leg qualified, fresh
  quotes, re-gated at send time, the `hedge:<id>` row written before `placeOrder`, a chase never above the
  approved debit x 1.05, part fills booked, an unconfirmed cancel left working and settled later from the
  broker's executions. **Not yet seen (no hedge order has been sent):** the BAG sign for a vertical, XND's tick sizes and paper
  routing.
- **The bridge** (Task 36): `src/hedge/manager.py`, called once per intraday cycle from `approval_service`
  after the capital release; paper only (idles in live). Starts when `envelope_enforce` is `on` and the H4
  switch names XND or QQQ (NLV0 fixed that day); buys the default item (`src/hedge/sizing.py`, H5's size rule
  against the 15% target and the H3 budget, the delta cap), rolls at 30 DTE (only a self-funding roll under the
  stress block, a halt or the slow breaker), closes a QQQ position by T-2 with a lapse instruction when the
  close fails, books an XND cash settlement, monetises at 2x only behind `hedge_monetisation`, ends at the glide
  end (sold at its roll date) and posts the review record (default off) once. Hedge marks enter the daily loss
  leg net and the envelope's net measures; gross and U_ew skip the whole hedge book (H1, H10).
- **The record and the fence** (Task 37): `src/reporting/hedge.py` (read-only: premium, each down leg's cover
  ratio at the trough and at exit, execution against mid, the rolling 60-session R² of NLV on the instrument) and
  `python -m scripts.hedge_report [--review]`; `tests/test_hedge_fence.py` complete (`ast` imports, a `sys.modules`
  probe, the only-writer rule, `placeOrder` only in the executor); the CLAUDE.md hedge-fence section.
- **Deferred (the bridge):** the live hedge (refused in live by `validate_hedge` and idle in the manager; going live
  needs its own plan and ruling); Claude's hedge roles and the `hedge:claude:` budget (reserved and refused when this was written; built since as HP, B2 Part 2); monetisation (behind `hedge_monetisation`, `none` until the H5 research replay); the record's
  equal-S10 trim and always-on comparisons (need index option history: the H5 research session).
- **Known limitations (the bridge):** a CSV-only import of a QQQ hedge execution (no orderRef) lands in the ledger as
  `manual`; the stress block needs at least 126 stored ^VXN closes, else no new size; the hedge and LES cycles run
  inline in the intraday loop and can delay that cycle's scan start by up to the fill timeout.
- **Not yet seen (the bridge):** `ib.exerciseOptions` lapse behaviour in paper (action 2, override 1);
  the XND settlement is booked at the last captured spot (an estimate; the broker ledger holds the truth). (`needed_contracts` has come from Task 36's size rule since it was built.)
- **Known limitations (wings):** the wing's distance is the SPY short strike over the GEX `scale`, snapped to a listed strike at or beyond it (within one strike step of the same expected-move distance); XSP's trading class (`XSP`) is a guess that falls back to any class of the symbol that lists the expiry; the cost model charges the full mid-to-natural crossing in and out for every instrument alike (the measured crossing, not the shadow haircut), so it is conservative for all and compares like with like.
- **Known limitations:** (XND's contract fields, `IND` on `NASDAQ`, class `XND`, are confirmed: IBKR has priced them every session since 2026-11-20.) The
  default item is ranked by intrinsic payoff at the scenarios' index moves (a proxy; Task 36 replaces it). The
  H4 cost per protected point has no exchange fees (not yet taken from IBKR's schedule). A capture that fails is
  not retried until the next slot.

## Built (2026-11-14 — risk envelope Section D: measurement and displays)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 11-14, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.4.1-3.4.3, §3.4.7, §3.7.4, §3.10.8. Merged and running since 2026-11-18.

- **The shock engine** (`src/analytics/shock.py`, pure): S10, S20, G10, P20, T20, S-SMH and S10 at +10 vol
  points by full Black-Scholes revaluation, gross (no long option from any source: H1, H10) and net, plus
  U_ew. A line with no IV, spot or beta is unmeasured, never zero.
- **Its inputs** (`src/analytics/shock_inputs.py`, `src/ibkr/live_iv.py`): Blume betas from `price_history`
  (fallback 1.5, flagged; SOXX borrows SMH's), the latest unflagged stored IV, live IBKR model IV in chunks
  of at most ten lines; the value book counted once (C7). Config: `risk_limits.yaml -> envelope:`.
- **The envelope** (`src/engine/envelope.py`, `src/storage/envelope_state.py`): the glide record and L(t),
  `admits` / `max_contracts_under`, the H8 T20 trigger, and an `envelope_snapshots` row per measurement,
  written every scan cycle before the put generator runs (stored IV always; live IV unless the switch is
  `off`). `python -m scripts.envelope show` prints them; `... stabilisation` prints §3.8's conditions.
- **The displays** (Task 14): the EOD report's Risk envelope block and the two LES lines; a Telegram line
  per manual TWS stock buy (S10 and U_ew before and after, tomorrow's headroom; E13), checked on the
  ledger sweep's cadence during RTH, once per execution; `GET /envelope` (owner, read-only). The web
  card is Task 15.
- **Not yet:** the envelope gates nothing (Tasks 18-20 wire `admits` into the generator and the Rules
  Engine and record would-blocks in `sizing_actions`). The hedge book's marks are not in the inputs
  until the bridge marks them (Task 36; `hedge_view` exists from Task 33). The spreads book's SPY legs are not in S10 (`get_positions()`
  drops them; the harness counts the spreads book at its caps, Task 26).
- **Known limitations:** the manual-buy line reads the ledger, so it needs a ledger account locked by a
  CSV/Flex import and arrives up to one sweep interval after the fill; the API must start after the
  trading service has created `envelope_snapshots`. The live-IV read adds up to `live_iv_timeout_seconds` (8 s) per ten option
  positions to every scan cycle while the switch is not `off`; P20 values an option that expires inside the
  ten-day path at intrinsic on the path's last spot; a leveraged ETF with no `envelope.governing` entry
  (LABU, TSLL) moves by the larger of its own beta move and leverage x the index move.

## Built (2026-11-14 — risk envelope Section C: leveraged policy, universe, IV data, breadth and LES)

Plan `docs/superpowers/plans/2026-11-14-risk-envelope.md` Tasks 8-10 and 10a, spec
`docs/superpowers/specs/2026-11-13-risk-envelope-design.md` §3.5, §3.6, §3.10.8 and §2.7. Merged and running since 2026-11-18.

- **No leveraged CSP outside the drawdown sleeve (Task 8).** `leveraged_sizing.csp_mode` ships
  `drawdown_only`: `regime_limits.per_trade_cap` returns 0 for a leveraged ETF unless
  `regime_limits.sleeve_lot` is true, and `sleeve_lot` is a stub returning False until the sleeve is built
  (Task 23). **This changes decision 32 / ruling 35** (a leveraged ETF always kept at least one lot):
  `csp_mode: normal` restores it. `vrp_waiver` is False for a leveraged name, so a leveraged signal lot meets
  the credit-below-fair-value floor like any other lot. `leveraged_sizing.enabled: false` still means the
  name is treated as unleveraged (the policy is part of that block).
- **The universe template, SOXX and SPY's IV restarted (Task 9).** `config/examples/universe.yaml`: UPRO and
  DPST out of `indexes`, `would_own`, `actively_wheeling` and `leveraged_etfs` (their `sectors` tags,
  `strike_bands` and `leveraged_sizing.leverage` entries stay for a held lot); TQQQ and SOXL out of
  `actively_wheeling` (still `would_own`, dip-watch); QQQ into `actively_wheeling`; SOXX into `indexes`
  and `would_own` (dip-watch, `semis`, `regime.tech_linked`). `market_data.reference_iv_symbols` ([SPY])
  and `reference_price_symbols` ([SPY, ^VIX, ^VXN]) feed the EOD IV capture and the daily price append
  without touching the universe: SPY's IV stopped on 2026-10-05 when it left the universe for the spreads
  book. **Known limitations:** the research page's decay warning (driven by `leveraged_etfs`) no longer
  appears for UPRO or DPST, and the private `universe.yaml`, `risk_limits.yaml` and `settings.yaml` are not
  touched by an update (Operator to-dos 2 and 3); `UNIVERSE_RESEARCH.md` is now `docs/archive/UNIVERSE_RESEARCH.md`
  and was edited there.
- **The IV sanity flag; every reader skips flagged rows (Task 10).** `append_observation` flags an implausible
  daily IV (index ETFs by their ratio to ^VIX/^VXN against their own median ratio, every other name against its
  own 20-session median; fewer than 10 prior rows never flags) and sends one data alert per symbol per day. A
  flagged row is kept and **excluded everywhere** (IV rank, the strike band, the API, the backtest, the
  staleness checks); on 2026-11-05 QQQ's IV read 14.6 against a VXN of 38.3 and every reader took it at face
  value. **Known limitations:** the EOD run appends the VIX-family closes just before the IV capture, but the
  check falls back to the last close within five days when yfinance has no bar yet; (the ^VIX and ^VXN history is loaded: 282 and 279 closes by 2026-12-29); `scripts/backfill_iv.py` writes without flagging; the API reads `iv_history.flagged`,
  so the trading service must restart (it adds the column) before the API.
- **The Nasdaq-100 breadth oscillator and the Leveraged Entry Signal, recorded not acting (Task 10a).** `src/analytics/breadth.py` and `leveraged_entry.py` (pure, deterministic tier), `src/data/breadth_backend.py` (thetrading.tools history behind `factory.get_breadth_provider()`), `src/storage/les_state.py` (`breadth_counts`, `les_signals`), `scripts/breadth.py`. The EOD run stores the nightly counts, the oscillator and the signal for QQQ (-> TQQQ) and SOXX (-> SOXL); nothing reads it for sizing yet (Task 23 and Task 32a, behind the `leveraged_entry` switch, which ships `record`). **Known limitations:** (1) **The constituent list is kept by hand.** `config/breadth_constituents.yaml` was not in the build (the Wikipedia Nasdaq-100 article no longer carries a components table, so the plan's refresh could not run); it was written by hand on 2026-11-18 and refreshed 2026-12-30 (101 tickers as of 2026-12-29). `python -m scripts.breadth refresh-constituents` still refuses on a page without the table, so it is refreshed by hand from the index provider's list each quarter (next: March 2027). A day the thetrading.tools history lacks and the own count misses leaves the washout reading stale, so the signal never rises above the 3% pullback tier. (2) The thetrading.tools series comes from that provider's own stock universe and is licensed for personal use; its counts were not diffed against ours in this build. (3) The 10-point source gap is measured in RANA points per day, not on the smoothed oscillator. (4) **Survivorship bias in the history:** the feed's own caveat (read 2026-11-14) is that today's members are carried back through the whole series, so names removed from the index are absent, later additions count before they joined, and older readings are biased upward; it counts 98 of the index's 101 listed names with data. The 2016-2026 evidence behind the washout tier (spec §2.7) used this series, so the forward `record` period is the clean test. The feed's JSON shape (`{"data": [{"date", "ndx_advancing", "ndx_declining", ...}], ...}`, 2,523 rows from 2016-11-01) was checked once by hand on 2026-11-14 and is what `breadth_backend.py` parses.

## Bugs fixed (2026-11-12 — spreads late fill, regime flapping, roll noise)

From the week's logs (Nov 5–12):

- **Spreads: a late fill on an unresolved order is booked.** On Nov 10 a profit-take close whose
  cancel went unconfirmed filled 2 more lots 27 s after the executor reported 3. spreads.db kept a
  2-lot phantom, entries stayed blocked on the broker/DB mismatch through Nov 11 and 12, and the
  expired-but-open and "close before the bell" alerts repeated. `SpreadExecutor.late_fills()` now
  keeps watching an `UNRESOLVED` order and the service books what it fills (`_late_fills`); the
  phantom was settled by hand with `scripts.spreads_resolve`. The disconnected "URGENT" alert and
  the time-stop alert now count only spreads expiring today, and the URGENT one only fires
  between the time stop and 16:00 ET (it was paging at 9 PM ET about a past expiry).
- **Regime: the bottoming signal holds for the session.** A VIX sitting on the off-peak line
  (Nov 6) and a VIX/VIX3M of 0.99 against 1.00 (Nov 10) flipped crisis <-> stressed every scan.
  Once fired it now holds until the close unless a fresh breach cancels it or the index breaks the
  selloff low.
- **Regime notices are netted.** The Nov 10 circuit-breaker halt paused the scan (the only sender)
  and twelve queued flips went out together a day late. `coalesce_changes` sends one message, the
  net change per index; flips that cancel out send nothing.
- **Regime easing may go straight to the day's reading** (`regime.thresholds.ease_max_notches`,
  ships 3). The base stayed CRISIS from Nov 6 with the VIX back at 19 and the curve in contango
  (SPY read NORMAL, QQQ CAUTIOUS) because easing went one notch at a time. The contango-streak and
  days-in-regime gates still apply; easing never goes past the day's classification.
- **Roll noise.** One decision card per short per action per ET day (the approval id and reason
  are no longer in the key); an assign / hold / let-called-away answer stands for the day; a
  short under a decision gets no breach / delta / loss / assignment info alert; after
  `roll.exec.max_attempts_per_day` (3) unfilled roll orders the policy gives its no-roll answer.
- **ITM put rolls must roll down (operator ruling 2026-11-12).** `roll.csp.itm_min_basis_drop_pct`
  (ships 1.0): an in-the-money put rolls only to a lower strike, for a credit, with the new
  assignment cost (strike minus net credit) at least 1% under the old strike. Enforced by the roll
  constructor (`not_rolled_down`) and the Rules Engine (`roll_not_rolled_down`, via
  `RollOrigin.itm_at_proposal`); same-strike rolls three days out for $0.05 (NVDA 205P/210P) are
  gone. Rolls of out-of-the-money breaches keep the old rule.

## Built (2026-11-07 — web overhaul Part 7: News, More and How it works)

Plan: `docs/superpowers/plans/2026-11-07-web-overhaul-7-news-more-how-it-works.md` (branch `feat/web-overhaul-7`;
the plan's Progress log holds each task's commit, gate and rulings; commits `c9eb71e` to `a6f5d60` on the branch, nine task commits, then the docs commit (this one)). Web only: no API route or field, no Python file,
no command site, no protected file, no new token. The operator's five answers of 2026-11-07 (HANDOFF 5.4) are the
plan's rulings 2-6.

- **Carried (Tasks 1-2):** the rail's Search row is an outlined field, so the current page is the rail's only
  pressed-sage row; a sector's IV-rank count reads "(7 with history)"; on the stock page a sentiment source with no
  score and no count says n/a once, sample counts and the tranche sentence are tabular, and the statements' scroll
  hint shows below 1024px.
- **News (Tasks 3-5):** `features/news/NewsPage` and `NewsTickerPage` in the Stock/Research frame; the feed
  ("Latest") with shared chips and a labelled symbol field; the calendar as one card ("This week") that says empty,
  loading and failed instead of vanishing; a post's explanation labelled "The news model's reading" (the news model
  falls back to a local one); the verdict pill in ink (a forecast is not money); the ticker page links to the stock
  page, and its brief request is the secondary button (the `news_brief` command unchanged).
- **How it works (Tasks 6-7):** seven static cards in `features/explain/ExplainPage` replace the eight-tab System
  Explanation (`components/explain/`, 26 files, deleted), which predated spreads, the value book, regime sizing,
  capital release, the news thread and the roll redesign. A test holds every "See it on" link to a page the search
  palette lists.
- **More and the Open Decisions (Tasks 8-9):** a "Value book" row on More (to Research; the book has no page of its
  own); `web/DESIGN.md`'s six Open Decisions resolved on their defaults: the "IBKR Income" wordmark, a text-mark
  favicon (`web/app/icon.svg`), lucide icons, the immediate sheet close, the protected decide controls' bordered look
  as the recorded exception, and a disabled quiet button that stays transparent and only dims
  (`components/ui/Button.tsx`).
- **Known limitation:** How it works is hand-written copy; it must be edited when the system changes.

---

## Built (2026-11-06 — web overhaul Part 6: Research, Universe and search)

Plan: `docs/superpowers/plans/2026-11-06-web-overhaul-6-research-universe-search.md` (branch `feat/web-overhaul-6`;
the plan's Progress log holds each task's commit, gate and rulings; commits `725f26b` to `000143f` on the branch,
thirteen task commits plus the plan's hash-log commits, then this docs commit; no Progress-log ruling changed
behaviour, each was a log-cell correction or a gate run on existing paths only). Part 6 puts Research and Universe on the
payslip, mounts the search palette in the shell, shows Claude's note on Top opportunities and closes four carried
minors. It adds no API route or field, no command site and no token, colour, font, radius or elevation; the
protected decide, confirm, receipt, halt, autonomy and roll-mode components, `lib/commands.ts` and `lib/receipt.ts`
are byte-identical to `main`. The operator ruled on three questions (2026-11-06): search finds tickers and the
console's own pages from a fixed list in the web (no API change); Research's list is "Your watchlist", apart from the
scan's own on Universe (copy only); the stock page holds its value block until `GET /value/{symbol}` answers.

**Built, one line per task:**

- **Carried fixes (Tasks 1-4):** the five `generateMetadata` layouts decode their segment through
  `lib/segment.ts::decodeSegment` (a malformed `%` keeps the raw segment instead of throwing); save-side tests pin
  that `DecideControls` and the roll flow write a pending command and an open live step to storage; the stock page
  mounts its value block once, after the value read answers, in the slot the answer picks; the position page's trade
  column is one `grid-cols-1` track and its headline links are 44px on a phone.
- **Search (Tasks 5-7):** `features/search/pages.ts` (the console's pages and `matchPages`), `lib/search.ts`
  (`openSearch`, one event); `components/search/CommandPalette` restyled in place as a combobox (Pages, then Tickers;
  the arrow keys, Enter, Escape, a tap on the scrim or Close; a status line in words) and mounted once in the root
  layout; the rail's Search row (Research's icon is now a telescope), More's Search row, Research's Search button.
- **Research (Tasks 8-11):** "Your watchlist" (`components/home/WatchlistTable`, restyled in place: a card of rows,
  the move signed but not coloured, unknown hatched, loading and failure in words); the Sectors card
  (`SectorGrid`/`SectorCard` restyled in place, no green or red); `features/research/ResearchPage` (the frame,
  Search, a Universe link, Top opportunities, then the two cards); Claude's note on `OpportunityCard`, labelled as
  Claude's and never on a button.
- **Universe (Tasks 12-13):** `features/universe/UniversePage` (a back link to Research, the title, one card per list
  in two columns from 1024px, loading and failure in words); `UniverseList`, `AddSymbol` and `OverrideBadge` restyled
  in place (each list says what it is for, Wheeling and Dip-watch as status words, 44px targets, failures in plain
  words). The would-own confirmation, its consequence text and the command flow are unchanged; `sectors` stays
  file-only.

**Deferred:** the value block still remounts in the rare case that a Claude read flips the lead while the page is
open (it then loses a terminal receipt; a pending one is restored from storage). Global search does not list held
positions or waiting proposals (operator ruling: tickers and pages).

## Built (2026-11-06 — web overhaul Part 5: the stock page)

Plan: `docs/superpowers/plans/2026-11-06-web-overhaul-5-stock-page.md` (branch `feat/web-overhaul-5`; the plan's
Progress log holds each task's commit, gate and rulings; commits `0a9ed58` to `c845334` on the branch, then the review fix pass; no ruling changed
behaviour apart from the changes listed under "After the build" below). Part 5 recomposes `/stock/[symbol]` on the payslip and
gives the value book's figures their place on it. It adds no command site (the page's only one is still the value
block's `AnalyseButton`) and no token, colour, font, radius or elevation; the protected decide, confirm, receipt,
halt, autonomy and roll-mode components, `lib/commands.ts` and `lib/receipt.ts` are byte-identical to `main`.

**Built, one line per task:**

- **API (Task 1):** `GET /value/{symbol}` lists carry `size_pct` (the size tier the effective margin of safety
  reaches, capped at the name cap; `null` when the margin is unknown, never 0) and `tranches`; a held name's `plan`
  carries `tranches_done`, `tranches`, `tranche_min_sessions` and `last_tranche_on`; `GET /value/top` items carry
  `claude_note` (Claude's own `why` on one line, CLI reads only). The API still imports only `scorecard` and
  `schemas` from `src.value`; `_size_pct` mirrors `src.value.sizing.tier_pct` and a test holds them equal.
- **Contract (Task 2):** `docs/web/openapi.json` and `web/lib/api-types.ts` regenerated; the typed value fixtures
  gained the new keys.
- **The stock page (Tasks 3-5):** `features/stock/` (`StockPage`, `StockSection`, `stock.ts`); a back link to
  Research, the ticker, name and last price with "Delayed" in words; the chart and the cards in one grid as the
  position page's; the value block first for a name the book would buy at a price or holds, else at the foot;
  `SectionShell` deleted.
- **The chart (Task 4):** `PriceChart` draws ink candles (up hollow, down filled), light volume bars, the two averages
  and the value book's fair value, entry ceiling, half sale and stop as dashed lines, with a sentence for a screen
  reader and a line of words naming every series; loading, empty and failed states in words.
- **Size and tranches (Task 6):** the value block's "How much, and when?" says the size tier per priced list and a
  held name's tranche plan.
- **The sections (Tasks 7-9):** Checks, Technicals, Sentiment, News, the statements and the model summary restyled
  in place: state words (Fail as a flag word, "Caution" on a warning), hatched n/a, no green or red on anything that
  is not money, "Generate summary" a secondary button, the summary labelled by its model.

**After the build (Task 11 and the review fix pass), what changed:**

- **Task 11 (`c845334`, found by looking at 320 and 390 px):** both columns of the page's grid are one
  `grid-cols-1` (`minmax(0,1fr)`) track, so a wide statements table scrolls inside its card and never widens the
  page; the statements card says "Scroll sideways to see every column." on a phone (hidden from 768 px up); the News
  headline link is a 44 px target on a phone and says "(opens in a new tab)" to a screen reader.
- **Chart scale (review fix pass):** the candle series takes an `autoscaleInfoProvider` that widens the price scale
  to every named level, because lightweight-charts keeps price lines out of the autoscale range and a fair value far
  from the year's bars (1.43x the price) fell off the canvas while the label said it was drawn. The volume bars and
  the averages are unaffected.
- **Tranche wording (review fix pass):** for the second tranche the sentence says "at least" the larger of
  `tranche_min_sessions` and ten sessions after the last, because `tranche_due` needs ten sessions of lows before its
  higher-low test can run; a later tranche still says `tranche_min_sessions`.
- **A test only (review fix pass):** `tests/test_api_value.py` now holds the API's size tier to
  `src.value.sizing.target_cost` divided by the ceiling at name caps of 2, 4, 6 and 8, so the cap binds in the test
  (the example config's cap equals its top tier).

**Deferred:**

- "What changed since last time" still has no field of its own (value book Part 6 ruling G5): a held name's
  re-evaluations carry it.
- The chart shows one year with no range chips and no pointer readout (the bars endpoint is fixed at a year; the
  position page's chips slice closes only).
- Top opportunities shows `claude_note` since web overhaul Part 6, and the search palette is in the shell since
  Part 6.

## Built (2026-11-05 — drawdown window, hero change per range, spreads card health)

- **The drawdown breaker no longer halts every morning.** The log showed `Drawdown $108-123K from
  high-water mark` tripping on the first cycle of every ET day since ~Oct 20: the mark was an
  all-time peak (`nlv_high_water_mark_usd` = $780K, seeded Oct 12) that net liquidation had fallen
  14-17% below, and a `/resume` acknowledgement lapsed at midnight, so a *standing* drawdown
  re-halted new entries each day until a manual tap. The mark is now the highest net liquidation of
  the last `automation.drawdown_window_days` (3) sessions (`portfolio_snapshots.window_high_net_liq`, read from
  the monitor's 15-minute snapshots, so it is current even on days the breaker never runs), `drawdown_halt_pct` ships at 6.0 (was 10.0; the 3% daily-loss line is the
  one-bad-day trip), and a drawdown `/resume` holds for the window instead of one ET day (a
  daily-loss resume still lapses at its day's end). A slow grind that stays under 6% over three
  sessions no longer stops anything. The all-time-peak row is not migrated: the window re-seeds from
  the first cycle after the restart. Tests: `tests/test_circuit_breakers.py`, `test_breaker_ack.py`.
- **Home hero change follows the range chip.** `AccountValueSeries` gains `change`, `change_pct`,
  `change_since` (1d: since the previous close, so a weekend shows the last session's move instead
  of `n/a`; 1w/1m/3m/ytd: since the last close at or before the window start, else the first point;
  all: the first point). `change_today*` keep their strict "today" meaning and the hero stops
  reading them. The caption names the range ("past month") or, on 1d off-hours, "last session
  (Oct 16, 2026)". `n/a` now means only "no earlier value on file".
- **1m, 3m, YTD and All no longer show the same change.** The journal's USD history starts
  2026-10-09 (earlier days were written in SGD and dropped), so all four ranges measured from the
  same day. The SGD days (back to 2026-06-23) are now converted at the stored `fx_rates` SGD rate
  (it moved ~0.5% over the whole history), and a baseline close more than five days before the
  window is replaced by the window's first point (the journal has gaps). Only the daily ranges use
  them; the intraday snapshots and `month_start_value` still treat SGD as unknown. The converted
  points are approximate (rate on or just before the day), not broker USD figures.
- **Spreads day card carries the health lines.** The card shows `updated HH:MM ET`, a GEX map line
  (built HH:MM / N builds, or `failing since HH:MM`) and a Trades line (checks assessed, last
  check, what the entry loop is waiting for), re-stamped at least every 5 minutes while the session
  is live (`SpreadsService._heartbeat`). The separate "could not build the GEX map" and "GEX map is
  back" posts are gone (the card is the one message). Reversible: restore the two `notifier.send`
  calls in `_build_map` if the lack of a push on an outage matters.
- **Log sweep (Nov 3-5), CSP/CC/spreads: no code defects beyond the breaker.** The `No CSP/CC
  candidates passed filters` warnings are the filters working (SOXL CSPs `no_headroom` on cash,
  CCs `strike_below_basis` while under water; `delta_missing` on thin leveraged-ETF strikes). The
  `Can't find EId` / `cancelMktData: No reqId` errors are harmless duplicate cancels. Open and
  environmental, not fixed here: the competing-live-session block (error 10197), `Paper trading
  disclaimer must first be accepted` and refused connects around Gateway restarts (all services
  reconnect), and the Telegram `Updater` polling errors.

## Built (2026-11-05 — web overhaul Part 4: cleanup, honesty and the value gaps)

Plan: `docs/superpowers/plans/2026-11-05-web-overhaul-4-cleanup-honesty-value-gaps.md` (branch
`feat/web-overhaul-4`; the plan's Progress log holds each task's commit, gate and rulings). Part 4 deletes what
Parts 2 and 3 left unmounted, makes the console say "could not read" where it said "none", and gives the value
book the places on the web it was missing. It adds no command site (`grep -rln "submitCommand\|confirmCommand"
web/features` still prints only `TargetCard` and `AnalyseButton` and their tests) and no token, colour, font,
radius or elevation. The protected decide, confirm, receipt, halt, autonomy and roll-mode components,
`lib/commands.ts` and `lib/receipt.ts` are byte-identical to `main`.

**Built, one line per task:**

- **Task 1.** A wheel put closed to fund a value buy (`CloseReason.CAPITAL_RELEASE`) says so on Done today,
  History and the position page ("closed to fund a value-book buy, at breakeven or better"), not "the reason was
  not recorded" (`src/reporting/day.py`); a guard test pins that every close reason except `ROLL` has words.
- **Task 2.** The value process writes `value_drain_heartbeat` to the trading DB's `system_settings` after every
  drain (`scripts/run_value.py`, key in `src/common/value_commands.py`); `GET /value/book` serves
  `drain_healthy` and `drain_last_seen` (healthy within `max(2 x commands_poll_seconds, 300 s)`; never run is
  `false` with a null time, also on the `available: false` answer).
- **Task 3.** `GET /nav` is removed (nothing read it since Part 1).
- **Task 4.** `GET /spreads/orders` carries `truncated`, true when the window held more than `limit`.
- **Task 5.** `components/options/DecideControls.test.tsx`: the decide flow's 14 cases, ported from
  `ApprovalCard.test.tsx` onto `DecideControls` itself and mutation-checked, before the card went.
- **Task 6.** The roll flow's 12 cases appended to `RollCard.test.tsx` (the live mount of `useRollProposal`);
  `DrainWarning` moved unchanged to `components/shell/DrainWarning.tsx` (+ its 2-case test).
- **Task 7.** Sixteen unmounted files and their nine test files (100 tests) deleted: `ApprovalsList`,
  `ApprovalCard`, `ShortsTable`, `ShortsRow`, `ControlsStrip`, `PortfolioShell`, the old portfolio
  `SummaryPanel`, `PositionsPanel`, `PositionGroup`, `StockLegRow`, `OptionLegRow`, `CampaignsPanel`,
  `CampaignThread`, `CalendarPanel`, `PnlShell` and `LedgerNav`.
- **Task 8.** A value tap says when the value process is not checking (`components/value/ValueDrainNote`, under
  the `ValueDecide` and `AnalyseButton` receipts).
- **Task 9.** A value proposal waiting on a tap is a row in Home's "Needs you" and is named in the phone banner
  (`features/home/ValueWaiting`).
- **Task 10.** The value book on Portfolio (a Value chip and a "Value book" card) and on Activity's At IBKR
  list (a Value chip, "Value book" on a row); every value position row links to the stock page's value block;
  the "Value book unavailable" flag is hidden only for a book that is off and never wrote.
- **Task 11.** History says "could not be loaded right now" for a failed read, never nothing, and says when a
  read hit its 200-proposal limit.
- **Task 12.** Back to Trades returns to the Trades view, day and strategy you left; the Spreads day lives in
  `?day=`.
- **Task 13.** Pay's by-strategy table says "Cash-secured puts" / "Covered calls"; `?month=` before the record
  opens the first month; a ledger trade's stock gain reads a hatched `n/a` only for a "Called away" trade whose
  gain is unknown; a capped spread-fills list says so; History and Fills and orders link to each other.
- **Task 14.** Every route has its own tab title (`{ default: "IBKR Income", template: "%s · IBKR Income" }`;
  nine route `layout.tsx` files carry `metadata` for the client pages).
- **Task 15.** One root `app/not-found.tsx` and one root `app/error.tsx`.
- **Task 16.** This documentation pass. (Task 17, the fresh da-vinci finish with the dark captures, and the
  whole-branch review are recorded in the plan's Progress log.)

**Rulings that changed what an operator sees or does** (plan "Rulings made up front"):

- **5.** A value tap's receipt never says "the trading service is not draining commands" (the protected
  `CommandReceipt` names the wrong process for it): `ValueDecide` and `AnalyseButton` give the receipt a healthy
  drain and `ValueDrainNote` says the true thing. Its words: nothing when the drain is healthy or the book has
  not been read; "Not checking" and "The value process last checked for taps <Day, Mon D · h:mm PM ET>. This tap
  waits until it checks again." when stale; "The value process has not checked for taps yet." when it never
  ran; only while the command is pending. The receipt's own "accepted, waiting for the trading service" copy on
  a queued value tap stays (protected; a decision for Part 7).
- **7.** `value_available: false` keeps meaning "unreadable" in the backend. The web hides the "Value book
  unavailable" flag only when `GET /value/book` says `enabled: false` and `available: false`; a loading or
  failed book read keeps the flag.
- **15.** A value proposal on a tap is a compact row in "Needs you" with a secondary **Review in the Value book**
  that jumps to the Value card, which keeps the one decide flow and its one lime Review (two lime Reviews on one
  proposal would break the lime rule and poll one command twice). The heading counts both. On a phone the banner
  names value proposals too; its lime Open goes to Trades only when a wheel proposal waits, and a banner of
  value proposals alone carries a secondary Show. The same row also speaks for an on-but-unreadable book.
- **18.** History's In flight and Not traded show a sentence when their read failed; a Not traded read that hit
  200 says an older proposal may be missing.
- **19, 20.** Links from Trades views into `/trades/<id>` carry `view`, `day` and `strategy` (each validated;
  today and All are left out); Back goes to those three, a bare or Home-opened detail page to plain `/trades`.
  The Spreads view keeps its day in `?day=` like History.
- **21.** Pay's by-strategy words (any other label passes through as the API names it); a month before the system
  began opens the first month; the ledger's stock-gain `n/a` is only for "Called away"; "Only the newest 200 are
  listed." on a capped spread-fills list.
- **22.** One sentence each, as a link: History to Activity, Fills and orders, and back.
- **23.** Titles: Home keeps "IBKR Income"; the others are "Trades", "Proposal 42", "Portfolio", "Activity",
  "AAPL position", "Research", "Universe", "AAPL", "News", "AAPL news", "How it works", "More", "What Claude
  knows", "Ledger trades", "AAPL ledger", "Import a statement" and "Not found", each followed by " · IBKR Income".
- **24.** One root not-found page and one root error page, each with one secondary action (Go to Home; Try again)
  and never lime; the error page prints a "Reference <digest>" line and never the error's own message. No
  `loading.tsx` (every page draws its own skeleton) and no `global-error.tsx`.

**Tests:** pytest 5665 to 5669 (+1 skipped), vitest 1485 in 152 files to 1520 in 149 files.

**Done (the services were restarted several times since; the drain heartbeat and flags are served):** `./ibkr restart` after the merge. The **value process** writes the new drain heartbeat
only once it runs the new code, so until it is restarted `GET /value/book` reads "never run" and a value tap shows
"Not checking" even though the process is draining; the **API** serves `drain_healthy` / `drain_last_seen`,
`truncated` and the absence of `GET /nav` only after its restart (there is no API-only restart). Look once at
Home on a phone in dark mode with a value proposal waiting (ruling 15), and ratify or amend the `web/DESIGN.md`
Open Decisions before Part 7.

**Deferred (plan ruling 28, and what the sections' agents recorded):**

- Part 2's smart default on an empty Proposals, `activity_days` loading every snapshot, Part 3's
  `/ledger/executions` days+1 window, a name card's visible-leg P&L, `source: none` with spreads, class-name
  pins, and `SpreadFills`' raw `mode` stay deferred (cosmetic, or they cost more than they return). Spreads "Next
  onto today" was checked in Task 12: it already cleared the day rather than pinning a date, and a test now
  pins it. The ledger overview's "By book" labels stay the API's lowercase keys (option trades only).
- ~~No test pins that a pending `DecideControls` or `RollProposal` command is saved to storage~~ (both pinned since Part 6; found porting Tasks 5 and 6): the reload cases seed storage themselves, so removing the save effect leaves every case green;
  only restoring and clearing on a terminal state are pinned. A save-side case is a follow-up.
- ~~Home's `PositionsCard` still says "No portfolio snapshot has been captured yet." under the Value chip with an empty book.~~ It no longer does (checked 2026-12-30).
- **Accepted costs found in the whole-branch review (2026-11-05), documented and not fixed:**
  (a) a book switched off after it sold, whose value.db later cannot be read, answers `enabled: false,
  available: false` and so hides the "Value book unavailable" flag beside P&L (ruling 7: a book that is off
  and unreadable is read as never having written; the sales it made are the cost). (b) The mixed phone banner
  can read "2 proposals need you" with a wheel and a value proposal while its lime Open goes to Trades, where
  only the wheel one is listed (ruling 15; the value one is reached from the Needs you rows or the Value card).
  (c) An enabled book whose value.db does not exist yet reads "could not be read" (not strictly accurate; it
  errs safe). (d) The value drain heartbeat can read "Not checking" during a night run longer than 300 s,
  because the value process's `_tick` runs no drain between items; the note's time is the true last-seen
  time, and the comment in `src/api/routers/value.py` says so.
- The stale comments in the protected `AutonomyControl`, `HaltControl` and `DecideControls` (they name
  `ControlsStrip` and `ApprovalCard.test.tsx`), and comment-only mentions of deleted files inside four test files,
  stay as written.
- A History link omits today and All, so Back from a detail opened on today lands on today either way; a spread's
  position page exists only for a paper spread (`positionHref` keeps `paper`).
- `PayView` fetches the unfiltered month once before the record's first month is known (one wasted request, never
  left on screen); `strategyWord` passes any strategy label other than the two wheel strategies through raw.

---

## Built (2026-11-05 — value book Part 6: Telegram, the web and the book's surfaces)

Plan: `docs/superpowers/plans/2026-10-29-value-book-6-web-telegram.md`; spec revision 5 (§22). Paper only; the
book is still off until `value.book.enabled`.

- **Backend (Sections A-E).** The six `value_*` command kinds (`VALUE_KINDS`, `src/common/value_commands.py`),
  drained by the value process (the trading drain skips them); approve / reject carry the proposal fingerprint;
  the 25% drawdown's "trim to half" card; proposal, trim, re-evaluation and review cards and the nightly digest in
  `TELEGRAM_THREAD_VALUE`; `/value` (three forms) and the `vbook:` buttons; held-name triggers for names with no
  shadow entry; `is_fresh` on the cheap parts (`value_ticker_files.freshness_json`); the watchdog's nightly-run
  check (`watchdog.value_grace_hours`); the VALUE NOTE in the wheel's three review prompts; plain words for the
  Part 5 reason codes; value fills as their own book in the trade ledger; the read API (`GET /value/top|book|
  positions|{symbol}`, `strategy=value` on `/pnl/month|day|calendar`, the on-open recompute). An Opus
  whole-branch review of A-E found 0 Critical, 5 Important and 8 minors; one fix pass (`8e4003d`) closed them.
  Review fix pass rulings: a trim card is refused as `stale_proposal` after 30 hours (`TRIM_TTL_HOURS`) or once
  the stored drawdown is back under `book.drawdown_trim_pct` (the orchestrator's conservative, reversible ruling,
  to be flagged to the operator); a repeat tap on a decision already made is an idempotent success; the value
  process drains taps between the night, the Claude queue and the cycle.
- **Web (Sections F-I, all ran).** F: Home's Value card and the value decide flow (`components/value/`). G: the
  stock page's value block with "Run Claude's analysis" (`features/stock-value/`). H: Research's "Top
  opportunities" strip. I: a `value` kind across Home (filter, pay card and stub, positions, Done today, the
  realised calendar, Needs you). Vitest 1478 passed (1485 after the final fix pass).
- **Final whole-branch review (Opus, 0 Critical) and fix pass.** Fixed: a stale untrimmed trim offer ends its
  episode so a later breach is offered again (spec §22); one missing mark no longer fakes a drawdown (the reading
  waits); `totals`, `used_usd`, `read_positions` and `read_fills` share one running-average cost, so a re-entry's
  entry price and catastrophe floor are its own; the buy-confirm sentence no longer says "at up to" (the limit is
  the mid of a fresh quote); Home's `trim_offered` follows the same staleness rule as the tap; the value drain skips
  commands past the approval TTL and `mark_applied`/`mark_failed` only touch pending rows; an approve on a proposal
  the cycle already moved on is an idempotent success; one lime Review per card. **Still deferred:** `dedupe_key_seen`
  scans the command table (35 rows in total on 2026-12-30: no index needed); ~~a value sale whose realised P&L is unknown is left out of the month sum with no flag~~ (**Resolved 2026-12-30:** `value_n_unknown` counts it and the card says so); `trim_offer_stale` reads stored times as naive UTC, which they all are (by design).
- **Not built:** live trading for the value book (a separate live plan after spec §12's review); a web "trim"
  button (the trim button is Telegram only; the Home card shows the trim state); editing a proposal's size from a tap.
- **Known limitations.** A tap acts at the value process's next RTH cycle (a proposal is approved at once, sent at
  the next check after a fresh-quote gate). The on-open recompute needs filings in research.db. The VALUE NOTE is
  prompt text only and never moves the Rules Engine. `/value NAME` in Telegram compares dates only for staleness
  (the exact fingerprint test is the web's: `approval_service` may not import `src.value`). value.db holds no
  commissions, so a value sale's commissions are unknown on the pay stub and the calendar
  (`value_commissions_complete: false`). A stale-file view sends a `value_snapshot` carrying its input set and a
  fresh-file view sends an empty-fingerprint one (at most one a day per name) that only marks the name viewed.
  Part 5's still-open list is carried (the fault drills, the first real release close, clientId 31 beside the
  other daemons, `orderRef` through the live hook and a Flex pull; see the Part 5 entry).
- **Deferred (backend review and fix pass).** `/value/positions` matches re-entry windows for display only
  (orders carry no position id); ~~`vi.load_regime()` opens a read-write session in the API process for a read~~ (**Resolved 2026-12-30:** it takes the API's read-only session); `prose_key` ignores the VALUE NOTE (it lives in protected `src/orchestrator/scan.py`, so a reused review can predate a verdict change inside `claude.review_reuse_minutes`: accepted, since the note is context and at most lowers a size); (the VALUE NOTE chip is in `src/api/claude_calls.py`); the ticker roll-up's `_unrealized` includes value shares (by design: a ticker's page covers every book); ~~`send_cards` retries are noisy, and one refused card blocks the rest~~ (**Resolved 2026-12-30:** a permanent refusal is given up on and the next card goes out); Telegram burst rate limits on trim-created
  cards. (Fixed in the final fix pass, no longer deferred: `book.totals` now carries a running average cost shared
  with the API through `src/common/value_cost.py`, and a trim offer that went stale is no longer the end of the
  episode.)
- **Deferred (web, Sections F-I).** Top opportunities' Claude note is in the API since web overhaul Part 5
  (`ValueTopItem.claude_note`) and shown on the card since Part 6; its stop is always null today. The stock page
  shows the tranche plan and the size tier since Part 5. The calendar's value split costs one extra request per month opened (`GET /pnl/calendar?
  strategy=value`; the cell's figure is still the whole day, and `MonthPay.net` keeps value out). The
  `value_available=false` flag showed under All on installs that never ran the value process (value.db absent)
  until web overhaul Part 4 Task 10 (the web now hides it only when `/value/book` says the book is off and has
  never written; see "Built (2026-11-05 — web overhaul Part 4)"). The value process's drain heartbeat is served
  since Part 4 Section A (`GET /value/book` `drain_healthy`) and a value tap says it since Section D
  (`ValueDrainNote`). A held name's stop reads a hatched "stop n/a" until the half
  sale. Process gaps: no fresh reviewer-agent step ran for F-I (the da-vinci critique and audit ran in-thread),
  and dark-mode captures were not taken for several web sections (390px dark only for F; 1440px dark only for G;
  none for H and I's states); Part 4's Task 17 is that fresh review, with the dark captures (its Progress log
  row holds the result).
  - A capital-release close read "the reason was not recorded" on Done today, History and the position page
    until web overhaul Part 4 Section A (fixed).
- **Needs live verification** (paper; partly seen: the book's first buy, 7 META on 2026-11-20, was proposed, sent, filled and reached the ledger as `book="value"` with its `orderRef`): a real Telegram tap on a value card reaches the value process and the next RTH cycle sends; the trim card's button; the digest's first night; the watchdog's value line; and a
  stale card's tap answering "out of date".
- **Operator to-dos after the merge (done):** re-copy the value example's `telegram:` and `prompt_note:` blocks into the
  private `config/value.yaml` and `watchdog.value_grace_hours` into `config/settings.yaml` (defaults load without
  them); `./ibkr restart`, the trading service before the API; then the checks in `SETUP.md` §19.

## Built (2026-10-30 — value book Part 5: money in paper, capital release)

Plan: `docs/superpowers/plans/2026-10-29-value-book-5-money-paper.md`. Paper only; off until
`value.book.enabled`.

- Spec revision 4 (§21): no reserved pot; the book's caps are ceilings; a valid buy short of cash
  releases capital by closing wheel CSPs at breakeven or better (the Rules Engine's
  `validate_release`, twice; `capital.select_releases`; `src/execution/capital_release.py`).
- The value gate (`risk.py`), sizing and tranches (`sizing.py`), the book's rows (`book.py`), the
  executor on clientId 31 with `orderRef`, the night's proposals and the RTH cycle (`live.py`,
  `stage3.py`), plain notifications, `scripts/value_book.py`.
- Share attribution: `orderRef` through the live, Flex and ledger paths (`book="value"`), the
  wheel's own count W from the ledger (splits applied), the wheel's view `min(W, broker − V)`,
  fail-closed reads, the reconcile with a grace and a freeze, the sell cap, the seven fault drills
  as unit tests. The Rules Engine counts the value book (excess-liquidity claim, gross and combined
  caps, freezes); `promote` refuses `above_value_ceiling` for a value put.
- Known limitations: taps are a CLI until Part 6's buttons; the 25% "trim to half" drawdown
  proposal is Part 6's; a held name with no open shadow entry gets only the hourly check of
  triggers 1 and 4; W needs the ledger's whole history (import it before the first buy); a split
  freezes the name until `value_book --split` and `--clear`; not live: a separate live plan is
  needed.
- New in the trading path (the only Rules-Engine edits, each inert while `value.book.enabled` is
  false, except `wheel_view` with an unreadable value.db, see the review fixes below): `capital.py` (value claim, extra exposure, `ReleaseCandidate` / `release_reasons` /
  `select_releases`), `risk_engine.py` (`book_attribution_mismatch`, `value_book_unreadable`,
  `gross_notional_cap`, `combined_name_cap`, `validate_release` with the `release_*` reasons),
  `regime_limits.py` and `strategies/cash_secured_put.py` (the same claim), `ibkr/portfolio.py`
  (`wheel_view`, `include_value`), `execution/capital_release.py` and
  `position_manager.close_short_position(note=)`, one call in the approval service's intraday loop,
  and the ledger (`ParsedExecution.order_ref`, `broker_executions.order_ref`, `book="value"`).
  Operator rulings (2026-11-04): a value-suggested put struck above the value ceiling is refused at
  `promote` (`above_value_ceiling`); a release inherits its buy's approval; the combined name cap is
  15%.
- **Needs live verification** (the operator turned `value.book.enabled` on in paper; on 2026-12-30 these are seen working: clientId 31 connecting beside the other services, and the live `orderRef` tagging the first buy `book="value"`; still unseen are a release close, the drills on a real broker and the Flex side): the seven scripted fault drills
  (the unit-test versions in `tests/test_value_fault_drills.py` fake the broker); the first real
  release close (a `LimitOrder` at mid on a paper CSP, both gates on a fresh quote) and the buy it
  funds; that clientId 31 connects beside the other daemons and `orderRef` reaches the ledger
  through both the live hook and a Flex pull (so the freshly bought shares tag `book="value"` and
  W stays the wheel's); the grace window against a real Flex lag; the account's trade history
  imported into the ledger first.
- Whole-branch review fixes (2026-11-04, plan Progress log "Whole-branch review"): with the book
  off and value.db unreadable, `wheel_view` fail-closes only on the names in
  `data/value_keep_fresh.json` (a missing file: none; an unreadable file: every name; the book on:
  every name), so the wheel no longer fails open on concentration; `value_exposure()`/`wheel_view`
  are off in live and the release runner/gate refuse in live (`release_not_paper`); a release close
  is capped at the entry credit less `min_profit_pct` (order and every reprice), stops the set at
  the first close that does not fill, and subtracts only closes made after the funding request's
  `as_of` (the cycle that wrote `needed_usd`), skipping a request older than two cycles; a buy that
  misses its fill lapses its request (cooldown); a restart or unconfirmed cancel is resolved from the
  broker/ledger at the next cycle (`live.resolve_working_orders`); a tapped review-line buy is no
  longer re-refused; the sent-but-unfilled buy is earmarked; `price_stale_at_send` can now fire. **Fixed (2026-11-04, after the review):** the wheel's fill recovery
  (`reconciliation._exec_matches_candidate`) now refuses a stock execution and any execution
  tagged `value:` (review I-6). Same day, from the deferred minors: `read_book` fails closed on any
  half-migrated `value.db` (only a missing `value_orders` reads as an empty book) and on any error,
  not only `sqlite3.Error`; a crash in `accept` closes the Claude read as `failed` instead of
  re-spending the call each poll (Part 4 M6); the book's night passes the going-concern flag to
  the held names' exits; the half-sale proposal carries its fraction on the event (no string
  match); the capital-release day window is the Eastern midnight in UTC; a grounded fact needs a
  quote of at least 20 characters (M4d); the dilution kill trigger reads banks' `bank.dilution`;
  `opinions()` orders by id; the notifier test no longer posts to a real Telegram chat.
  **Accepted limits:** a covered-call roll on a frozen name is not refused (a design choice: refusing
  could force a called-away); the capital-release runner quotes every put while a request is open
  (bounded by the daily caps); the sector tally ignores the value book's holdings; also the `select_releases` pool of 20, `ingest` re-tagging on a non-value orderRef, an unexplained stock dropping out of the wheel's view until the freeze, and the prompt not stating the 20-character quote minimum.
- The new reason codes (`release_not_paper`, `book_attribution_mismatch`,
  `value_book_unreadable`, `gross_notional_cap`, `combined_name_cap`, `above_value_ceiling`, ...)
  have plain words on a wheel card since Part 6 (`formatters` and `routers/options` carry the same
  map; `tests/test_reason_label_parity.py`). `price_stale_at_send` is the exception: it is raised
  by the value gate only and is labelled in the value cards' own `VALUE_REASON_LABELS`
  (`src/value/cards.py`), not in those two maps.
- Value rows are their own book in the whole-account trade ledger since Part 6 (the account totals
  still count them); minors deferred by the whole-branch review are listed in the plan's Progress
  log.

## Built (2026-10-30 — value book Part 4: Claude as the analyst)

Plan: `docs/superpowers/plans/2026-10-29-value-book-4-claude-analyst.md`. Record-only: no order,
no Telegram, no web, no IBKR connection.

- `value_rules: v4` = v3 + `rules.claude` (driver bounds, the 1.5x clamp, kill-trigger ranges,
  trigger 6's nearness), frozen at `be30d1eaa915`; v1-v3 still hash as pinned.
- `src/value_ai/` (enrichment): the analyst, through the slim `src.claude.cli` from
  `value.claude.workdir`; versioned prompts with one output schema (shared with the skill); strict
  parsing; an Ollama fallback that is labelled and never decides.
- `src/value/`: Claude's fair value computed by Python from bounded drivers and capped
  (`claude_valuation.py`); the effective verdict (`effective.py`, `value_effective`); acceptance,
  the between-filings rule, opinions recomputed nightly, the breaker (`claude_verdicts.py`); the
  read queue with priorities and per-day caps (`claude_reads.py`); kill triggers evaluated nightly
  and trigger 6 (`kill_triggers.py`); grounded facts (`grounding.py`); the `claude` shadow track and
  the report's Claude-vs-baseline section.
- The research worker's `filing_sections` job (the newest 10-K/10-Q of held and READY names, sliced).
- `scripts/value_claude.py`, `value_report --symbol --json`, the interactive skill
  `.claude/skills/value/`. Root `CLAUDE.md` carries the second written exception under the core
  invariant.
- Known limitations: reads are off until `value.claude.enabled`; the standard read does not read the
  earnings release itself (the news clusters and, weeks later, the 10-Q's filing read stand in);
  grounded facts adjust no number yet (they feed `guidance_cut` / `customer_loss` and the display);
  `insider_selling_cluster` is not on the menu (no Form 4 feed); Claude's review of a held name
  (§7.1 step 3) is built and tested but has no held name to read until Part 5; the effective verdict
  is used by nothing that trades until Part 5; cheaper models per call kind wait for the blinded
  audit (spec §8.5); the claude track opens only while reads are on, so its record starts then.

## Built (2026-10-30 — value book Part 3: re-evaluation and Stage 1b)

Plan: `docs/superpowers/plans/2026-10-29-value-book-3-reevaluation.md`. Deterministic only: no
order, no Claude, no Telegram, no web, no IBKR connection.

- `value_rules: v3` = v2 + `rules.reevaluation`, frozen at `ad8841127029` (v1 and v2 still hash as
  pinned once the new blocks are removed); it also versions the exit-engine code below.
- The research worker's EDGAR `submissions` job (every value name, nightly: `filing_index` with
  forms and 8-K items) and `going_concern` job (the shadow record's names: each new 10-K/10-Q read
  once for an asserted doubt); the sweep also fetches SPY's and eleven sector ETFs' bars, and
  refetches the last weekday's bar every night (M2).
- Re-evaluation (spec §7.1) on every open READY shadow entry, every session: the sector-ETF residual
  model (z of 3, five-session drift, a 10% raw backstop), earnings, filings and 8-K items, news
  volume, the regime step, 90 quiet days; the three-session debounce; `value_reevaluations`; the
  original-plan twin of each leg; shock stops under `full` only; the 8-K 1.03/3.01/4.02 thesis exit
  (main plan only; the twin is untouched) and the going-concern thesis exit, under every policy.
- The corporate-action rebase: every recorded price level is multiplied by the ratio the provider
  rewrote the bars by (splits and dividend adjustments alike); Part 2's `rebase_needed` entries are
  re-opened. Controls are never frozen (M7); SPY's entry price is read on one basis (M8).
- Exit-engine minors: tonight's facts on tonight's session only (M1), unknown F-score components
  count against the exit (M5), Altman Z read on a new filing only (M6), the effective-only proposal
  once per episode (M14). M11's `sys.modules` probe now loads the lazy imports.
- Stage 1b: `src/value/backtest.py` and `scripts/value_backtest.py` (ten years of bars, cached in
  `data/value_backtest/`; the yfinance provider gained a 10y period).
- `value_report` prints the re-evaluations and each policy's re-evaluated vs original plan.
- Known limitations: trigger 6 (a Claude kill-trigger near firing) waited for Part 4 (built there); the hourly RTH
  check of triggers 1 and 4 and "pause adds" wait for held positions (Part 5); cards for Major and
  Minor re-evaluations wait for Part 6; the residual model needs 120 aligned sessions (the 10% raw
  move stands in before that); a single bar the provider corrects (not a corporate action) is
  rebased too; the going-concern read is a strict sentence pattern (it can miss a doubt phrased with
  "evaluated" or "could", by design, rather than sell on boilerplate); the backtest's caveats
  (survivorship twice, earnings and market-cap stand-ins, a normal regime, prices adjusted for later
  dividends) print with it, and a name whose share count jumps in a filing after a formation is not
  scored at that formation (as-filed shares vs split-adjusted prices; the names are printed). SEC load
  (M13): companyfacts every second night for ~520 filers (~1 GB), the submissions feed nightly
  (~520 small JSON reads), a handful of filing documents for held names.

## Built (2026-10-29 — value book Part 2: the value process and the shadow record)

Plan: `docs/superpowers/plans/2026-10-29-value-book-2-shadow-record.md`. Deterministic only: no
order, no Claude, no Telegram, no web, no IBKR connection.

- `scripts/run_value.py` (`value_service`, supervised, `--no-value`), `scripts/value_feed.py`,
  `src/value/service.py`: one transaction a night once a session has settled.
- The shadow record (`src/value/shadow.py`, `exits.py`, `ranked.py`; four `value.db` tables):
  baseline READY entries and control groups, the three exit policies, 21/63/126-session returns
  against SPY, the ranked monthly record. `scripts/value_report.py` with postmortems.
- `value_rules: v2` = v1's entry rules + `rules.exits`, frozen at `d07717fe5348`; `research_sweep`
  on, now refreshing every name's bars and SPY's nightly. M5 fixed (unscored names are filed on no
  list); M1–M4, M6–M8 still deferred (plan rulings 2 and 4).
- Known limitations: the baseline track only (Claude's is Part 4); no shock stops, re-evaluations or
  going-concern exit (Part 3); a split during a holding freezes the entry as `rebase_needed` until
  Part 3's rebase (the guard trips when the entry bar moved more than 25% from the recorded entry
  price, or when the bar on a leg's last stepped session moved more than 25% from the close the leg
  last saw there, so it still works once the entry bar has left the provider's ~2-year window);
  missed sessions are not back-filled (the next night scores the newest one; the
  exit legs still step every bar); controls carry fixed-horizon returns only; the ranked record forms
  on the first run of each month and its first period is partial; returns use yfinance bars with
  their survivorship bias; nothing sets `last_viewed_at` until Part 6, so no name is followed yet;
  the v1 fraction-valued keys stay fractions (M6).
- Whole-branch review fixes (2026-10-30): `full`'s peak exit and 2 x ATR tightening read Python's
  fair value only; the static fair-value thesis rule fires only on a re-mark session; a night that
  fails is retried at most hourly with its market facts cached for the session (CRITICAL after
  three failures); names held in the shadow record but out of the universe keep getting bars and
  filings through `data/value_keep_fresh.json` and are scored as `held:<universe>` (never opening a
  new entry). Deferred Minors are listed in the plan's Progress log.

## Built (2026-10-29 — value book Part 1: the scorecard and the calibration dry run)

Plan: `docs/superpowers/plans/2026-10-29-value-book-1-scorecard.md`; spec:
`docs/superpowers/specs/2026-10-28-value-swing-book-design.md`. Deterministic only: no order, no
Claude, no Telegram, no web, no daemon.

- `src/value/`: the pure scorecard (data quality, the operating/cyclical and bank/insurer health
  sets, methods A/B/D and justified P/TBV, the two lists' entry rules, timing, Python's baseline
  verdict), the rank score, `value.db` with the ticker file's latest rows and history, the
  funnel, the ruleset fingerprint.
- `src/common/value_inputs.py` / `value_types.py` / `value_universe.py`; `select_periods(as_of=)`
  and `select_ttm`; 23 value line items in `config/research_concepts.yaml`; the research
  worker's `prices` job kind and `value_sweep` (off).
- `scripts/value_dry_run.py`, `scripts/value_universe_snapshot.py`, the two snapshot CSVs.
- **Frozen:** `value_rules: v1` = `e1a1b3b096b1` on 2026-10-29; the operator's calibration
  decisions: growth valuation kept (`discount_rate_growth` 0.08, `growth_sbc_share` 0.5,
  `realised_cap_growth` 0.20); data-quality floors kept; `banks.require_cet1` set to `false` (12
  of 13 banks do not tag CET1 and no risk-weighted-assets concept exists to derive it); Consumer
  Finance and Investment Banking & Brokerage added to `bank_industries`; margin-of-safety bars
  and the 60% review line kept; ~2 GB of raw companyfacts accepted.
- Known limitations: with `banks.require_cet1` off, a bank's capital adequacy is not checked at
  all, even where CET1 is tagged (HBAN), and RF reads READY on P/TBV alone; dual-class filers
  whose EDGAR share count covers one class (V, MA, CMCSA, BRK-B, ...) fail the market-cap
  cross-check and read UNKNOWN; Beneish is UNKNOWN for 158 of 519 names (mostly no gross-margin
  inputs); method C is absent until point-in-time prices exist; the combined ratio is
  approximated from total benefits, losses and expenses; holidays are not known to the earnings
  window; prices carry yfinance's survivorship bias; Piotroski scores a missing component 0
  (plan ruling 18) and `long_term_debt or 0.0` gives untagged debt the debt-free point.

## Built (2026-10-28 — web overhaul Part 3: Portfolio and Activity, the sizing record, the audit lists)

`docs/superpowers/plans/2026-10-23-web-overhaul-3-portfolio-activity.md` (re-verified against `main` on
2026-10-28 before it was run). Two pages recomposed on the payslip design system for how the account runs,
and the market-picture build put where the operator audits the money. Three read-only API routes, two
response shapes extended, no schema change, nothing written, and nothing in the trading path changed.

**Built:**

- **Portfolio (`/portfolio`)** reads what you hold, name by name. The Account card (the age of the reading
  in words, a "Delayed" word at 30 minutes or when degraded, the API's note verbatim, the account and the
  exposure as figure lines) sits above three views kept in `?view=`: **Positions** (one card per name over
  Home's rows, with the name's open P&L, which is n/a when any row's figure is unknown, never the sum of
  the known ones; the "Weak health" and "Event" words from the market picture; credit spreads as one more
  card, and an unreadable spreads book said, never shown as none), **Campaigns** (the wheel threads, money
  labelled before commissions, an assigned thread's adjusted basis and realised stock P&L, a pruned leg
  as "Leg unavailable") and **Calendar** (the horizon in the request, an event word on a short whose name
  has a verified event date before its expiry). Refresh is the page's one write, unchanged.
- **Activity (`/activity`)** reads what the money did, in four views kept in `?view=`. **Pay** is one New
  York month at a time as a stub (`?month=`, the stepper stops at the month the system began), then one
  set of filters over the totals since the start, the equity curve and the legs with their CSV.
  **Ledger** is the broker-truth ledger's overview in the figure face, its trades, ticker and import
  pages leading back to it (`/ledger` redirects, 307, to `/activity?view=ledger`). **Fills and orders**
  is three lists that are never merged: the system's orders (each with the sizing that shaped it:
  "Claude's cut, Sent 1 of 3 contracts"), the system's fills (the credit-spread book's filled orders
  beside the wheel's; an unreadable file or table is "unavailable", never "none") and IBKR's own executions from
  the ledger, newest first, tagged by book. **System** is the sizing record (what the regime limits, the
  scale-in ladder, the leveraged-ETF ceiling and Claude's size cut held back, and what that would have
  earned, with the positive number worded as what the action cost, and for a guaranteed lot as what the
  lots the floor let through earned; the review the live-cutover gate asks
  for) above the score against outcome, whose read-only sentences are unchanged.
- **Three routes and two extended shapes** (`docs/web/api.md`): `GET /pnl/sizing` (read behind the eval
  fence, recomputing nothing), `GET /ledger/executions` and `GET /spreads/orders`; orders carry `sizing`
  and take `days`; fills name their contract and take `days` up to 365.
- Components that kept their job were restyled in place under their existing tests (the P&L tables and
  charts, the ledger tables, `OrdersTable`, `FillsTable`, `RefreshControl`); the legacy panels they
  replace were left unmounted (`PortfolioShell`, `SummaryPanel`, `PositionsPanel`, `PositionGroup`,
  `StockLegRow`, `OptionLegRow`, `CampaignsPanel`, `CampaignThread`, `CalendarPanel` under
  `components/portfolio/`, `PnlShell`, `LedgerNav`); they were deleted in web overhaul Part 4 (Task 7), with
  their live coverage ported first.
- The da-vinci finish looked at every page at 320, 390 and 1440px in both themes over a synthetic API and
  fixed what the tests could not see: a page-level grid with no column template was sized by its widest
  table, so System, Pay with a thread open and the ledger's pages clipped on a phone (they are now one
  column and a table scrolls inside its card, saying so in a sentence); the ledger's cumulative chart ran
  into the sentence under it, and its monthly chart named two bars by colour alone. No new colour, font,
  radius, elevation or token; the decide, confirm, receipt, halt, autonomy and roll-mode components and
  `lib/commands.ts` and `lib/receipt.ts` are byte-identical to `main`.
- Tests: pytest 4962 to 4993 (+31), vitest 1027 to 1267.

**Done (restarted since):** `./ibkr restart`. The **API** serves the new routes and shapes only after a restart (`GET /pnl/sizing`, `GET /ledger/executions`, `GET /spreads/orders`, the order `sizing` and the fill
contract fields). `./ibkr restart` restarts the whole supervised stack (there is no API-only restart); only
the API's code changed, so the trading service, the scan loop and the monitor come back on the same
behaviour. Until then the console degrades gracefully: an order with no `sizing` shows no sizing words, and a
fill with no contract says "Contract not on record".

**Known limitations and deferred (Part 3):**

- Not built, each needing trading-side computation and its own spec: the scale-in ladder's next-lot zone per
  held name (the scan computes it per candidate, not per held name), a "room left under the regime budget"
  card, and a governing regime per held name (the regime sizes entries, not holdings).
- The three fills lists are never reconciled, so a fill the system recorded and IBKR did not (or the
  reverse) is visible but not flagged. For credit spreads the system's record and the ledger's do not cover
  the same days.
- An IBKR execution with a commission of 0 reads "none recorded", because the feed cannot tell a free
  execution (an assignment, say) from one whose commission has not arrived.
- Lists are capped: 200 orders, 500 fills and 200 executions per window. The spread-fills list is capped at
  200; `GET /spreads/orders` has carried a `truncated` flag since Part 4 and the list says so ("Only the newest
  200 are listed.").
- Activity has no strategy switcher (P&L and the ledger carry their own filters, and the broker ledger spans
  both books).
- A working order cannot be cancelled from the web until order control is built (its own track, after Part 4); Fills and orders says it is
  cancelled in IBKR.
- "Trades, History tells each trade's story; one sentence on each page links to the other" was built in web
  overhaul Part 4 (Task 13): one link in each direction.
- The legacy files named above were deleted in web overhaul Part 4 (Task 7), after porting the tests that were
  the only coverage of live code.
- A disabled quiet button (the month stepper's disabled arrows, like History's day arrows) draws as a filled
  circle; the proposal to keep it transparent waits on the operator (`web/DESIGN.md` Open Decisions).

---

## Fixed (2026-10-27 — week log review: lost Telegram sends, cut-off messages, SGD in the account value, "in flight")

From a review of the week's logs (Oct 20-27):

- **Wheel Telegram sends retry** (`src/notify/robust_bot.py`): 11 roll alerts and 3 auto-queue notices
  were lost to a single `TimedOut` because every caller logged the failure and moved on (and the roll
  alert was still saved as sent). The wheel's bots are now `RobustBot`: 3 attempts, flood-control
  waits, timeouts raised from 5 s to 20 s. A timed-out send that had in fact been delivered can post
  a duplicate. **Not covered:** `src/news/` and `src/spreads/` (their own bots).
- **No message is cut off** (`src/notify/splitting.py`): the formatters sliced at 4000 characters
  (`/scan GOOGL` lost its Levels section). They no longer truncate; `RobustBot` splits MarkdownV2/plain
  text at paragraph/line boundaries, closing and reopening any open entity so each piece parses alone.
- **Account value is USD only:** SGD-era net liquidations (before 2026-10-09 17:00 UTC) are dropped
  from `/portfolio/value`, the pay stub's month start and the equity curve (`pnl.NET_LIQ_USD_FROM`).
  The October pay stub's "percent of account" target has no month-start value (the `pct_of_amount`
  mode in use is unaffected).
- **A /scan or a Claude review now updates "what Claude knows"** (`src/news/touches.py`): `/scan SYM`,
  `review_candidates` and `review_roll` call `briefs.note_researched`, which opens one row per name in
  news.db's `dossier_touches` (and one for the market). The news process then pulls that name's fresh
  headlines, and its dossier is due again 3 h after its last prose (`dossier.researched_min_interval_min`),
  ahead of the other names after the held ones; the market picture is rebuilt once it is 90 min old
  (`picture.touch_min_age_min`). A rebuild replaces the story and the reported figures and drops past
  events, so outdated lines go. **Limits:** the existing caps still apply (`dossier.max_calls_per_day`
  4 calls x 6 names, `picture.max_rebuilds_per_day` 4), so on a busy day a touch can wait until
  tomorrow; the dossier loop only runs from the pre-market digest to the close on trading days;
  names outside the universe and the book have no dossier, so their touch is only pruned.
- **Position-page charts no longer freeze** (2026-10-27): `/positions/GOOGL/shares` showed "GOOGL close
  $350.47" (Oct 15). The chart reads `research.db` `daily_bars`, which only the nightly warm tier
  refreshed (watchlist + names opened in Research in the last 7 days); a position page never counts as a
  view, so GOOGL (Oct 15), AMZN (Oct 14), AVGO (Oct 19) and AAPL (Sep 18) froze. Now `GET /research/{symbol}/bars`
  re-fetches a symbol whose newest bar is older than the last closed session (30-minute cooldown), and the
  nightly refresh also covers `would_own` + `actively_wheeling`. The shares card's "Last price" and the P&L
  come from the live portfolio snapshot and were always current; only the chart header was stale.
- **`partial` orders are no longer "in flight":** the executors cancel the unfilled rest at the fill
  timeout, so `partial` is final. `GET /options/orders?state=working`, the web `IN_FLIGHT_STATES` and
  the monitor's pending-roll check now count `queued`/`submitted` only (six stale `partial` orders,
  the oldest from Sep 30, had been showing as in flight). **By design:** `has_active_order` keeps
  `FILLED`/`PARTIAL` as "active" on purpose (an idempotency guard per candidate id), so a half-filled
  roll cannot be re-queued under the same candidate id. HIMS 2026-10-23 rolled 3 of 10 after a
  `Duplicate order id` error from IBKR and its Oct 30 $28 put shows as +10 in the account snapshot:
  the operator should look at it by hand (closed by time: that contract expired 2026-10-30 and HIMS left the universe 2026-12-22). **Qualified 2026-12-15 (audit fixes, Section A):** `partial` is final only
  when the broker confirmed the rest gone. A part-filled order whose cancel the broker could not confirm stays
  `partial` with a detail starting `cancel not confirmed`; it may still be working, the web's in-flight count
  (`queued`/`submitted` only) does not show it, and the operator got one Telegram line.

## Built (2026-10-22 — market picture, regime sizing and the news expert)

`docs/superpowers/plans/2026-10-20-market-picture.md` (spec `docs/superpowers/specs/2026-10-20-market-picture-design.md`,
operator decisions 1-39), built on `feat/market-picture`. Why: in the week of 2026-10-13 (SOXL -43%, TQQQ -19%,
the VIX never above 23) the reviewer said "sell" on all twelve TQQQ and SOXL candidates with nothing in its
prompt about the positions already open on those names, and the system re-entered the same names 18-55
minutes after stop-outs.

> **Verified by the offline test suite only.** Every test is offline (IBKR, Telegram, `claude -p`, Ollama and
> the data providers are mocked or stubbed). None of this has run against a real provider, a real model, the
> broker or the operator's database. Daemons do not hot-reload: **nothing is live until the operator restarts
> `./ibkr`** (trading service first, then the news service, then the API). Read the "Post-restart review"
> list below.

**Built:**

- **Market regime and regime sizing.** `src/analytics/regime.py` classifies SPY and QQQ separately (normal,
  cautious, stressed, crisis) from the VIX, its percentile and the VIX/VIX3M term ratio, with slow trend
  signals adding at most one notch and a one-way intraday escalation that expires at the close; the persisted
  `RegimeState` (`system_settings`, written only by the trading process) is refreshed every scan, announced
  on Telegram when it changes, and shown and suspended with `/regime`, `/regime off` and `/regime on`. The
  regime scales the CSP budgets, the per-trade ceiling and the number of new CSPs a day; a guaranteed floor of
  a few lots per index per day may still exceed the scaled budget (so a full book is not a complete stop);
  a tiered leveraged-ETF ceiling (2x and 3x ETFs, calm and stressed) applies in every regime and is not a
  regime limit (`/regime off` leaves it on). The sizer and the gate call the same pure functions
  (`src/engine/regime_limits.py`), and the order poll re-reads the regime at send time and can only trim a
  queued put. Missing or stale market data never reads as calm. Closes, profit-takes, loss exits and rolls are
  never limited, and a regime setting that cannot be read (a mistyped key in a typed block, or a `delta_min`
  raised to a guard's cap) holds only new puts and calls: the order poll still sends queued rolls (no sizing
  context), leaves every put and call QUEUED, and alerts once an ET day, and the approval service checks the
  blocks at start-up and alerts but still starts (whole-branch review R1, OI-T1).
- **The scale-in ladder and the same-day loss-exit block.** In a stressed market, or whenever a name-level
  trigger holds (the name fell hard, a short put on it is at or near the money, or it had a loss exit
  lately), a further CSP lot on a name is accepted only once the price has fallen into a support-based zone
  below its last lot; a loss exit on a name blocks new CSPs on it for the rest of that ET day. The send-time
  re-gate re-checks the zone against the live underlying price. `/regime off` lifts the zone, not the
  same-day block. **Replay of the real entries of 2026-09-30 to 10-20 with the rules as built**
  (`scripts/replay_week.py`, read-only): 40 CSP opens judged, 9 blocked, 4 trimmed, contracts 168 to 122,
  loss exits -$7,824 to -$3,274; the four must-catch entries of the week of 10-13 (SOXL 100P, TQQQ 75P / 70P,
  TQQQ 68P) are all blocked (`tests/test_week_replay.py`, a hard gate never to be loosened). The CSP P&L
  levels in the replay are not comparable with the spec's (no option marks are stored, so open legs are
  intrinsic-only).
- **The bottoming signal.** A deterministic sign that a bottom is forming eases a market regime one notch and
  lets one guarded lot into a falling name (delta at most 0.25, one per name per 3 sessions; the one-per-name
  guard is judged from the fresh signal at decision time and again at send time from the lots recorded as
  sent, whole-branch review R3, OI-T3). **Only that
  name-level signal lot is exempt from the variance-premium floor** (`premium_below_fair_value`, operator
  decision 2026-10-22, OI-B3): one rule (`regime_limits.vrp_waiver`) used by the generator and the gate,
  tagged on the card (`bottoming-signal lot: fair-value floor waived`), recorded in the sizing record, and
  held at send time to the delta cap against the live quote.
- **The news expert** (`src/news/`). Three-pile triage with a Python floor (an alert-rule story or a held
  name is never below pile 2), up to five multi-week stories whose survival Python decides, a grounded
  `MarketPicture` in `data/news.db` (regimes, numbered facts, upcoming events, SPY seasonality as a labelled
  weak signal, noise counts), and a market-reaction noise check that promotes a dismissed story when the market
  moves after it. `news.llm.max_calls_per_day` is 44: 30 general, 10 reserved for triage and picture builds,
  4 for the dossier.
- **Every Claude call reads the picture.** The trade review, `/scan TICKER`, the roll review, the EOD
  journal, the spreads picker and the news writer and digest show the model the same rendered block
  (`src/common/picture_text.py`). The trade reviewer also sees the book around the reviewed names (open
  options, shares, stop-outs of the last five days, net delta) and a note per name. The prior-recommendations
  block was removed from the strategist prompt (the `claude_memory` rows are still written and back-filled,
  just not injected).
- **Claude's size cut.** Claude may lower, never raise, the contract count of an auto-opened opening
  cash-secured put, through one clamped integer function (`regime_limits.claude_cut`): a Claude CLI review
  only (an Ollama-produced review never cuts), a plain integer from 0 to below the card's size. Applied in
  paper; **record-only in live** until `claude_cut.apply_live` is switched on; a daily circuit breaker stops
  applying cuts once at least 4 auto CSPs were cut to zero and they are more than 50% of the day's reviewed
  ones; every override, applied or not, is recorded. A manual or OBSERVE card shows `Claude suggests N of M`
  only when the cut would be honoured, and approval still sends M. This is the one exception to the core
  invariant in `CLAUDE.md`.
- **The counterfactual record and report.** Every regime trim, block, floor lot, ladder block, bottoming lot,
  Claude override and covered-call breakout row lands in `sizing_actions` (once per contract, kind and ET
  day); the EOD run values them (`src/claude/eval/sizing_counterfactual.py`, step 6c) and
  `python -m scripts.sizing_report` prints both marks side by side.
- **The covered-call breakout rule.** After an upside breakout on a held name (a close up at least 1.5 ATR on
  1.5x volume above resistance or at a 60-session high) its calls must sit at or above a strike floor and
  under a delta cap for 5 sessions or until a fade; it only pushes strikes out (when nothing clears, no call is
  sold on that name that scan), has its own switch (`/regime off` leaves it on), never touches rolls, and is
  re-checked at send time against the live delta.
- **Ticker dossiers.** One record per `would_own`, `actively_wheeling` and held name (about 33): Python writes
  the facts, a health label and the 7-day sentiment hourly (inside the dossier window) with no model call and verifies each event date
  against the cited news; Claude writes a short profile, the current story (only the name's own numbers),
  up to three quoted figures (the labelled `reported` line, each checked against the cited cluster's text)
  and proposed events, six names per call under its own 4-call daily cap, validated name by name. The trade,
  roll and `/scan` reviews read them; review reuse keys on the prose and events, not the hourly numbers.
- **The page.** `GET /claude/context` and the web page `/more/claude` ("What Claude knows") show the picture,
  the regime and its limits, the cut mode and whether today's breaker has tripped, what each of the seven
  Claude calls reads, the stories dropped as noise and the per-name notes, with every piece of Claude's text
  labelled as Claude's.
- **Where it shows on the web (2026-10-23).** A Market card on Home (regimes, flags, three stories), on
  Trades' Proposals view (regimes) and on News (stories with Claude's descriptions, the 7-day triage line); a
  name's notes on its position page, stock page and news ticker page; "Weak health" and a near "Event" word on
  Home position rows; and Trades History's "Held back or trimmed" list from `GET /claude/sizing`. Limits: a position
  row's event word only knows the dates in the name's dossier (verified from the news), not the earnings calendar.
- **Fixed 2026-10-23: the 10-year yield.** `^TNX` now quotes the yield directly (4.95), not x10; the code divided by
  10, so the picture and the macro backdrop told Claude "10y 0.50%" with the 5-day change a tenth of its size.
  `tnx_divisor` reads both quotes. Needs `./ibkr restart` to reach the running daemons.
- **Fences and checks.** `tests/test_regime_fence.py` (the regime family stays deterministic; the clamped cut is the only
  LLM value that reaches a size; no covered-call hold), the news and eval fences extended to the new modules,
  and `tests/test_claude_calls_render.py`.

**Deliberately not built** (see the "Not built" table): Claude's covered-call event hold (withdrawn 2026-10-21),
any Claude power over covered calls, rolls, closes, strikes, prices or exits, and dossiers for the spreads book.

**Known limitations:**

- **Shadow marks are an approximation.** The counterfactual's shadow values are Black-Scholes at the entry IV
  on daily closes, not real fills (`shadow_pnl_rules` exits at the system's own profit-take line, and a loss
  line for leveraged ETFs only, the only names the system stops out); a row with no entry IV is counted but has
  no rules mark. An order that never filled is moot (0 lots withheld), and so is a trim or floor-lot row the scan
  recorded for a card that never became an order (whole-branch review R4, OI-T5). Only exact values (some
  contracts traded) are real P&L.
- **The variance-premium floor still bites everywhere but name-level signal lots.** In the replay week it
  rejected 2,831 of 12,242 SOXL and TQQQ candidate evaluations (23%); it is waived for name-level signal lots
  only. Read how often the waiver fires (post-restart list).
- **The ladder can over-block a falling 3x ETF.** After the 10-16 TQQQ lot the zone was 55.95-59.23 against
  TQQQ at 70-72, so three entries on 10-19 (+$2,168 of winners) were blocked while it blocked -$4,246 of
  losers in the replay week. A 3x ETF down 20% stays blocked unless it falls about 15% more or closes above its
  20-day average and its anchor twice. Left as built (OI-B2); tune after the review below.
- **First lots opened before any signal are not protected** beyond the per-trade ceilings (the first lot on a
  name has no anchor and is free).
- **The event-date matcher takes explicit calendar dates only** (`Oct 22`, `22 October`, `10/22/2026`,
  `2026-10-22` and the like), checked against the text the model was shown (the headline and the first two
  items, summaries cut at 200 characters), never against the whole cluster; "next Tuesday" is not a date.
- **The dossier profile is unchecked general knowledge** (labelled so); Python checks the facts, the health
  label, each event's date and the quoted figures, not the profile or an event's title (the title is Claude's, and
  the prompts and the page label it so: whole-branch review R7). The story may use only the name's own numbers, so
  a model that cannot help quoting a figure outside `reported` loses the story; the first day builds a backlog
  of about 33 names at 24 a day, so a few wait for the second day; the refresh and the prose builds run only
  from the pre-market to the close digest time on trading days, so a name added at night has no notes until 08:00 ET; a whole-batch
  failure makes the loop wait an hour (also for alert- and earnings-triggered builds; deleting the
  `dossier_batch_failed` row in `news_state` ends it early).
- **A send-time trim to zero skips the per-trade trim (OI-S1, whole-branch review R5).** When the scaled budget
  fits none of a queued put, `trim_for_send` returns 0 and the order stays at its full card size, so the gate
  refuses it as `regime_ceiling` where a floor lot at the per-trade cap would have been allowed. It fails closed
  (less trading); the next scan proposes a fresh card. Deferred by the operator 2026-10-22.
- **The market bottoming ease can flap (OI-S2, whole-branch review R8).** The ease must re-fire on every refresh,
  so a failed or stale fetch puts the regime back to its stricter state with a "bottoming signal ended" notice
  and the next good refresh announces it again; outside RTH every eased day ends with an "ended" change. The flips
  only go toward the stricter state, so they are safe, but notices can repeat. Deferred by the operator
  2026-10-22; watch it on the first live days (post-restart list). Fix idea: keep the ease for the rest of the ET
  day unless an escalation threshold is breached.
- **Held-stock risk is out of scope.** The shares already owned (the week of 10-13 took them from +$3.8k to
  -$59k unrealised) are not managed by anything here.
- ~~The `close:delta_missing` forced close is a separate bug and still open~~ (spec section 14): two exits on Oct 15 were a data gap forcing a close. **Resolved 2026-12-30:** a roll target with no delta is now a candidate that waits for data, never a reason to close or to let the short be assigned.
- **A cut to zero can block a floor lot** (spec section 9 does not exempt the guaranteed floor); the daily
  breaker limits a bad day (OI-D1, review below).
- **Send-time re-checks are decision-time-light.** At send time no bars are fetched: the ladder re-check uses
  the zone frozen on the card against the live underlying price (`modelGreeks.undPrice`, else the price
  provider's last price; stub-tested only, OI-A3, OI-B6); a signal lot's delta cap and its one-lot-per-3-sessions
  guard are both re-checked at send time (from the tag frozen on the card, the live delta and the recorded lots),
  but the signal itself is not re-derived (no bars at send time); in live mode the send-time context is built before the
  confirm wait, so a loss exit during that wait is not seen (OI-B7); `/scan TICKER` records no counterfactual
  rows (OI-P2).
- **The breakout is worked out from completed daily bars**, so a breakout that happens today is first applied
  by tomorrow's scans (OI-E2); during one, no call may be sold on a name that scan if nothing clears the floor.
- **Two overlapping `run_triage` calls could collide** on `story_triage.cluster_id`'s unique key; no lock was
  added (triage runs at 10:30, 12:30 and 14:30 ET and the digests at other times; OI-C5).
- **The page** has had no screen-reader, Lighthouse or real-device pass (OI-F10); it has been rendered only
  against synthetic data (OI-F7); at 320 px with text at 200% the Regime card is wider than the viewport
  (pre-existing, OI-Q4); the Names list has no search or filter (OI-F11); the dropped list shows the latest
  100 of the week (OI-F5).
- **Claude's cut needs the Claude CLI.** With `claude.backend: ollama` (or after a `cli_then_ollama` fallback)
  the review is stamped `ollama` and never cuts. This deployment runs `cli`.

### Post-restart review (answered 2026-12-30)

Read from the live records and logs of 2026-10-22 to 2026-12-29. The table under this one is the original list.

| Question | Answer |
|---|---|
| Does the ladder block more winners than losers? | **No: leave it as it is.** 86 `scale_in_zone` rows, 83 valued, 287 lots held back. 44 would have won and 39 lost; together they would have lost $126,572 held to expiry, or $94,189 under the system's own exits. The largest losses avoided: HIMS $42,656, ASTS $36,951, NVDA $20,712 |
| Did Claude's cuts help? | **Slightly, on a small sample.** 24 cuts, 32 lots, which would have lost $4,837 to expiry ($4,874 with exits). The 16 reduced cards avoided $5,619; the 7 zeroed ones gave up $631. `claude_cut.apply_live` is still the operator's decision |
| The other limits (what the held-back lots would have made) | Regime budget +$13.4k to expiry, +$8.7k with exits; regime ceiling +$6.3k; daily limit +$3.7k; floor lots +$0.6k; loss-exit cooldown -$5.9k to expiry, +$0.4k with exits |
| How often did the premium-floor waiver fire? | Never: no bottoming signal lot has been offered |
| First-day checks | The regime is written every day; no "no market data yet", "on hold at start", "bottoming signal ended" or "ladder not re-checked" line in the logs or the orders |
| Dossiers | 4,930 versions over 30 names |

**Not measured:** how often dossier stories survive grounding, name by name (OI-E10, OI-E13).

| When | What to check | Items |
|---|---|---|
| First scan and first day | The first scan writes the persisted regime and `/regime` does not say "no market data yet" (yfinance answered for SPY, QQQ, ^VIX and ^VIX3M). | OI-A2 |
| First paper send of a ladder-name put | The order's `detail` does not say `ladder not re-checked: no underlying price` (the live price reached the send-time re-check). | OI-B6 |
| First scans | The breakout on real bars: every held name with 100+ shares loads 60+ sessions with a Volume column, a card shows the Breakout line only after a real breakout, and how often it fires (spec section 17 measured 0 to 7% of days per name). | OI-E5 |
| First day | `GET /claude/context` and `/more/claude` against the real `news.db` and trading DB (the picture, the dropped list, the dossiers, the limits; an old `news.db` still answers); the real length of the 33-name list, long stories, and how the picture's fact labels read. | OI-F2, OI-F7 |
| First day | The news prompts, the counterfactual resolver and the hourly dossier refresh against real providers: first run duration and any yfinance rate limiting. | OI-C6, OI-D9, OI-E8 |
| First restart | If a typed block in the private `risk_limits.yaml` was typed by hand: no alert saying new puts and calls are on hold at start-up, and none during the day (R1; the alert names the bad block). | OI-T1, OI-A1 |
| First live days | Whether "bottoming signal ended" and the next "bottoming:" notice repeat on one index (a failed or stale fetch, or the close) and whether the order poll's send-time sizes flip with it. | OI-S2 |
| After a day | Measured prompt sizes: `python -m scripts.claude_usage`. Offline fixture measurements are in the plan's Task 23 row (words times 1.3 as a token estimate); the notes add at most about 640 words to a full-scan review and the picture a few hundred. | OI-D4, OI-E14 |
| After about 4 weeks | **Ladder over-blocking:** read `scripts/sizing_report` `scale_in_zone` rows and the replay-week evidence, and tune `regime.ladder.recovery_closes` / `min_gap_*` if it blocks more winners than losers. | OI-B2 |
| After about 4 weeks | **Claude's floor-lot vetoes:** the `claude_overrides` group and the never-sent shadow P&L; decide `claude_cut.apply_live` (also a live-cutover gate step). | OI-D1 |
| After about 4 weeks | **How often the variance-premium waiver fired** (count `bottoming_lot` rows whose reason says "waived") **and what those lots did.** | OI-B3, OI-P3 |
| After about 4 weeks | **Dossier stories and reported figures surviving grounding** (per name, per day), and how often the one-hour whole-batch wait fired. | OI-E10, OI-E13, OI-P8, OI-P5 |

**At the restart (operator; done):** copy the new blocks into the private config (a private `risk_limits.yaml` with no
`regime:` block gets the shipped defaults and the regime is **enabled**), add `llm.max_calls_per_day: 44` (if it says 40) and the
`dossier:` block (its code defaults match the example) to the private `news.yaml`, keep `claude_cut.apply_live: false`, confirm TSLL's leverage factor,
and restart in order (trading service, news, API). `SETUP.md` section 18 has the steps.

---

## Web platform

A read-only research/investing web UI on top of the trading system. Roadmap:
`Web plan/OVERVIEW.md`; design: `Web plan/P0-P1-design.md`.

| Phase | Status |
|---|---|
| **P0 — Foundation** | **Built (M1 complete).** Research config (`config/research.yaml` + `ResearchCfg`), the research database schema (`src/research/store/`, 13 tables, a separate `Base` from the trading DB), the `scripts/run_api.py` entrypoint, the FastAPI app factory, the bearer-auth boundary (`src/api/auth.py`/`deps.py`), the `Sourced`/`Envelope` provenance primitives (`src/api/models/common.py`), the read-only trading-DB engine (SQLite `mode=ro`, `src/api/trading_db.py`), the meta routes (`/health`, `/me`, `/nav`), and the one-way web/trading import-fence test (`tests/test_web_fence.py`, 4 assertions green) are all built and verified end-to-end (`python -m scripts.run_api` serves all three routes; `data/research.db` created with all 13 tables). |
| **P1 — Research tier** | **Built (M2 complete).** The `SymbolDirectoryProvider` Protocol + factory (`src/data/protocols.py`, `src/data/factory.py`), the rate-limited/ETag-aware EDGAR client and directory backend (`src/data/edgar_backend.py`), the symbol-directory ingest (`src/research/ingest/symbols.py` — upserts, preserves enriched columns, never truncates on a failed fetch), `GET /research/search` (`src/api/routers/research.py` — exact/prefix/name-substring ranking), and the research worker process (`scripts/run_research_worker.py`, APScheduler, no IBKR connection/clientId, honest `worker_heartbeat` written only on a successful job and surfaced at `GET /health`) are all built and verified end-to-end — the worker's first run pulled 10,391 real symbols from SEC EDGAR and `GET /research/search` served correct results against them. The Next.js scaffold, dark token system, left rail, and `⌘K` command palette are landed (`web/`; `npm run build`/`lint`/`vitest run` all green, no raw palette class or hex literal outside `globals.css`'s token definitions). **Known gap, fixed 2026-09-13:** EDGAR's directory (both `company_tickers.json` and `company_tickers_exchange.json`, verified directly) omits `TQQQ`/`SOXL`/`UPRO` entirely — share classes of a shared trust CIK, not individually-registered filers — so search couldn't find three names that are part of the live scan universe (`universe.yaml → leveraged_etfs`). `config/symbol_directory_overrides.yaml` now supplements the directory by hand for exactly this case; `refresh_symbol_directory()` seeds it (never overwriting real EDGAR coverage), and `materialize()` was split to distinguish "no directory row at all" (unknown symbol, unchanged) from "a known symbol with no CIK" (now still runs technicals/sentiment/news/quote/checks, only fundamentals renders `unavailable`/no-filer) so the stock page for an override-seeded symbol isn't blank. Any *other* EDGAR-omitted ticker the universe ever adds needs the same manual entry — there is no automatic detection of the gap. |
| **P1 — Fundamentals pipeline** | **Built (M3 complete).** The `FilingsProvider` Protocol + `EdgarFilingsProvider` + `get_filings_provider()` factory (`src/data/protocols.py`, `src/data/edgar_backend.py`, `src/data/factory.py` — `get_company_facts(cik, *, etag=None) -> (dict, str | None)`, ETag-aware so a 304 reuses the cached payload; `EdgarClient` retries 403/429/5xx with `Retry-After`-aware backoff); the canonical line-item → us-gaap concept map and fact parsing (`config/research_concepts.yaml`, `src/research/schemas.py`, `src/research/ingest/concepts.py` — `LineItemSpec`, `load_concept_map`, `parse_facts` (skips malformed entries individually), `resolve_line_item` (pools facts across every alias concept a filer might use for the same
line item, None when no alias matches — see the 2026-09-11 fix note below for why stopping at
the first alias with any facts was wrong), `select_periods` (enforces `kind`, latest-`filed`-wins on ties for restatement precedence), `assert_units_supported` (rejects unsupported units, never coerces)); normalisation + persistence + cache read (`src/research/ingest/fundamentals.py` — `normalize` assembles annual + quarterly `PeriodStatement`s newest-first, unmapped items absent-not-zero; `load_cached_financials` rebuilds from the `financials` table alone — the warm path, no SEC fetch; `ingest_fundamentals` is the cold path, ETag-aware, caches the raw payload with its etag, persists `FinancialRow`s carrying `form` for full cache reconstruction, idempotent on re-ingest); bounded materialisation (`src/research/ingest/materialize.py` — `SectionState`/`MaterializeResult`/`materialize` is **cache-first** (warm view serves from rows, never SEC), a finished ingest is always `READY` with data even on budget overrun (`PENDING` never carries data), `reason` is a fixed user-facing string never `str(exc)`, `enqueue` dedup, `drain_ingest_jobs` with 3-attempt give-up, registered on a 30s `IntervalTrigger` in `jobs.py`); the per-section analysis endpoint (`GET /research/{symbol}` returning `AnalysisResponse` with `Section[NormalizedFinancials]` — 404 only for unknown symbols, slow sections degrade to 200+`reason`); and the ticker page (`web/app/stock/[symbol]/page.tsx`, `web/components/stock/{SectionShell,StatementsTable}.tsx`, `web/lib/format.ts` — `formatMoney`/`formatPeriod`, filing traceability in a `title` attribute (hyphen, not em dash, per web/CLAUDE.md), react-query polling while `pending`, unknown cells carry `.hatch` texture not colour alone, quarterly statements rendered alongside annual). `init_research_db()` (`src/research/store/session.py`) backfills columns a later milestone added to an existing table via `ALTER TABLE ... ADD COLUMN` — `create_all()` alone only creates missing tables, so a `data/research.db` left over from M1/M2 (missing `financials.form` and `company_facts_raw.etag`) 500'd on `GET /research/{symbol}` until this was added; covered by `tests/test_research_store.py::test_init_backfills_a_column_a_later_milestone_added`. All green: `python -m pytest -q` (1378 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run && npm run build && npm run lint`. **End-to-end live-SEC verification done**: `GET /research/AAPL` served real EDGAR data (5 annual + 8 quarterly periods, latest revenue $416.2B FY2025) and `/stock/AAPL` rendered it with working hover traceability; `GET /research/SPY` / `/stock/SPY` correctly rendered `unavailable` with "No XBRL financial statements filed for this symbol" (ETFs have no XBRL). |
| **P1 — Prices, technicals, news, sentiment** | **Built (M4 complete).** The `BulkPriceProvider` Protocol + `YFinanceBulkPriceProvider` + `get_bulk_price_provider()` factory (`src/data/protocols.py`, `src/data/yfinance_backend.py`, `src/data/factory.py` — the 4.1 licence check ruled stooq out — its CSV endpoint now sits behind a JS bot-verification challenge and a CAPTCHA-gated API key, unusable for unattended access, see `docs/web/data-sources.md`, checked 2026-09-04 — so yfinance is the cold tier's only backend). Daily-bars ingest (`src/research/ingest/prices.py` — upserts on `(symbol, date)`, never truncates on a failed fetch). Delayed intraday quotes for the warm tier (`src/research/ingest/quotes.py` — `warm_symbols()` = watchlisted + recently viewed (7d), `refresh_quotes()` guarded by `is_rth`, registered on a 15-min `IntervalTrigger` in `jobs.py`). News ingest (`src/research/ingest/news.py` — handles both yfinance shapes, VADER-scored, upserts on `(symbol, url)`). **Nightly warm-tier refresh wired 2026-09-08 (a P0-P1 audit finding):** the M4 build registered only the 15-min quote job — `ingest_daily_bars` and `ingest_news` had no production caller, so `daily_bars` held only manually seeded AAPL rows and every other ticker's chart was empty. `refresh_warm_tier` (in `quotes.py`) now runs both nightly at `research.tiers.warm_refresh_hour_et` (default 04:00 ET) for every warm symbol, per-symbol failure isolation; `directory_refresh_days` is consumed too (the default 7 maps to the Sunday 03:00 cron, any other value becomes an interval). Enrichment sections in `materialize.py` (`_technicals`/`_sentiment`/`_news`/`_quote` each guarded by `_section()` so one outage cannot cascade; sentiment is enrichment-tier and never an input to deterministic sections — a structural test guards this). The bars endpoint (`GET /research/{symbol}/bars?range=1y` — `BarsResponse` with `time`/`open`/`high`/`low`/`close`/`volume` in lightweight-charts' field names, server-side SMA 50/200). `AnalysisResponse` extended with `technicals`/`sentiment`/`news`/`quote` (`Sourced[float]`, stale after 30 min). Per-provider circuit breakers (`src/data/breaker.py` — consecutive-failure, `CircuitBreaker`/`get_breaker`/`breaker_states`, wired into `EdgarClient` and both yfinance providers; an open breaker returns the documented empty value without a network call, the affected section renders `UNAVAILABLE`, and `/health` reports `degraded` with `providers: {edgar: "closed", ...}`). Web: `PriceChart` (lightweight-charts candlestick + volume histogram, SMA 50/200 overlays, semantic colour tokens read from CSS, no entry animation), `TechnicalsPanel` (RSI/MACD/SMA/ATR + phase/regime badges, `null` renders `n/a` never `0`), `NewsPanel` (newest-first — enforced by an explicit sort in `ingest/news.py`, since the provider's own ordering isn't a documented contract; relative age via `lib/format.ts`'s `relativeAge`, `rel="noopener noreferrer"`, per-item sentiment chip with label+tint not colour-only), `SentimentPanel` (composite score, label, 1d delta, per-source sample counts — a source with no tracked count, e.g. Reddit, renders `n/a samples`, never a fabricated `0`). All panels wrapped in `SectionShell`; `<PriceChart/>` is not gated behind any section's state (it fetches `/bars` independently, so a technicals outage can't hide it). `page.tsx` shows the delayed quote (price, age, a `text-unknown` "delayed" tag once stale) beside the header and polls while *any* of fundamentals/technicals/sentiment/news is pending, not just fundamentals. **Post-implementation review** (of an earlier pass that covered Tasks 4.2–4.7 without 4.1) found and fixed: the `/bars` SMA200 was computed only from bars inside the display window, leaving most of a 1y chart's SMA200 null — fixed with a 400-day seed-buffer fetch computed-then-sliced (`src/api/routers/research.py`), which also needed `yfinance_backend.py`'s `_period_for_lookback` extended past its former 365-day/`"1y"` ceiling so `BulkPriceProvider`'s documented 400-day default lookback is actually honoured, not silently truncated; the quote's `Sourced.as_of` was stamped with request time instead of the `QuoteRow`'s own capture time, making `stale` always `False` — fixed by threading `quote_as_of` through `MaterializeResult`; naive `as_of` datetimes were normalised for the staleness *comparison* but not the *stored* value, so a browser's `Date` parser silently misread a delayed quote's age by the viewer's UTC offset — fixed in `Sourced.of` (`src/api/models/common.py`); nothing ever wrote `RecentlyViewedRow`, so the warm tier's "recently viewed" half was permanently empty — fixed by recording a view on every `GET /research/{symbol}`. All green: `python -m pytest -q` (1423 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (38 passed) `&& npm run build && npm run lint`. `web/lib/api-types.ts` generated from the live `/openapi.json`. **Live end-to-end browser verification done** (Playwright, `/stock/AAPL` against the real API + a real ingested `daily_bars`/fundamentals/news/sentiment payload): candlesticks render with SMA 50/200 visible across nearly the full year, technicals/fundamentals/sentiment/news all populate with real data, a manually-seeded 45-minute-old quote correctly displayed "$228.90 · 46m ago · delayed". **On-demand quote seed + real day-change (2026-09-14):** two bugs surfaced together by a user report that TQQQ/UPRO/SOXL/HOOD showed a blank price/day-change/checks/IV on the ticker page — the actual root cause was a stale `run_api` process serving pre-fix code from disk, but investigating it surfaced two real gaps fixed the same day. First, `materialize()`'s `_quote()` only ever read `QuoteRow`; a symbol's first-ever view had no quote until the next 15-min `refresh_quotes` RTH sweep — `_quote()` now falls through to a new `refresh_quote_for(symbol)` (`ingest/quotes.py`) on that one cache miss, the same on-demand pattern `/bars` already uses for `daily_bars`, and it is deliberately not RTH-gated (a quiet-hours view should still show the last close). Second, `change_pct` (the watchlist's "Day" column) was the delta between two consecutive 15-min polls — meaningless as a day change, and `None` for a symbol's entire first cycle since there was no earlier poll to diff against — replaced with `_day_change_pct()`, the change versus the most recent completed session's close in `daily_bars` (via `_prior_close()`, which itself seeds `daily_bars` on demand when none exist). Both functions are shared by `refresh_quotes` (the periodic sweep) and `refresh_quote_for` (the new on-demand seed) through one `_write_quote()` helper. All green: `python -m pytest -q` (2248 passed), `ruff check .`, `ruff format --check .`, `mypy src`. |
| **P1 — Checks engine (M5, complete 2026-09-05)** | The check catalogue (`config/research_checks.yaml`, 40 checks across 7 categories — value/growth/past/health/dividend for stocks, fund for ETFs, options for both) loaded by `src/research/checks/definitions.py` (`CheckOp`, `CheckDef`, `load_checks`, `checks_for`). The engine (`src/research/checks/engine.py` — `CheckState` PASS/FAIL/UNKNOWN/NOT_APPLICABLE, `CheckResult`, `CategoryScore`, `evaluate`, `summarize`) — `UNKNOWN` is never coerced to `FAIL`, `NOT_APPLICABLE` means the question does not apply (fundamental categories against an ETF), and category scores carry `evaluable` alongside `total` so the UI never reports "3 of 6" when two were unknown. Metric functions (`src/research/checks/metrics.py` — `METRICS` registry + `build_metrics` assembling the flat dict from `NormalizedFinancials` + quote + IV stats + fundamentals; percentage points not fractions; EDGAR-positive capex/dividends; None on zero/negative-sign denominators). ETF leverage warnings (`src/research/checks/warnings.py` — `Warning` model, `warnings_for`; derives the CC-only and deliberate-exception sets from `config/universe.yaml → leveraged_etfs` + `would_own`, no second hard-coded copy). **Task 5.5 (options-income + ETF fund-data sourcing):** `build_metrics` wires `get_iv_stats`/`get_fundamental_stats` (`src/analytics/iv.py`/`fundamentals.py`) into `iv_rank`/`current_iv`/`hv_30`/`vrp_points`; an off-universe symbol with no `iv_history` row gets an all-`None` `IVStats`, so these report `UNKNOWN` honestly rather than a fabricated percentile. `est_monthly_cc_yield_pct` reuses `src.strategies.buy_candidates._est_monthly_cc_yield` (scaled ×100 to percentage points), never reimplements the heuristic. `days_to_earnings` fixed a bug found independently by two review passes: `build_metrics` was reading `FundamentalStats.next_earnings_date`, a field that doesn't exist — the real field is `next_earnings` — so the check could never populate even with real data. ETF fund-metric sourcing (`expense_ratio`/`total_assets`/`avg_volume`/`inception_date`, new fields on `FundamentalStats`, populated in `get_fundamental_stats`'s ETF branch from the same yfinance `info` dict already fetched) was bundled into 5.5 per the Task 5.4 handoff note, since no other task owned it — **needs live verification against a real ETF yfinance pull**: which key (`netExpenseRatio` vs `annualReportExpenseRatio`) and unit (percent vs fraction) the installed yfinance version actually returns has not been confirmed, only handled defensively (see `src/analytics/fundamentals.py::_etf_expense_ratio`). `atm_open_interest`/`atm_spread_pct` remain passthrough-`None` by design — Milestone 6's on-demand options route (`GET /research/{symbol}/options`) still reports these `UNKNOWN` (via `coverage.option_chain: false`), since supplying real values needs a live IBKR option-chain connection in the API process, out of scope for P1. **Task 5.7 (category expansion + wire-up):** `src/research/checks/payload.py` (`ChecksPayload`, `CategoryPayload`, `build_checks_payload`) assembles `evaluate()` + `warnings_for()` into the payload the API and page use — a stock never gets a `fund` category (not even `NOT_APPLICABLE`: the question shouldn't be posed), an ETF gets all seven with the five fundamental categories `NOT_APPLICABLE` and their `note` explaining why. `MaterializeResult.checks`/`checks_state`/`checks_reason` (`src/research/ingest/materialize.py`) follow the same `_section()`-guarded (data, state, reason) contract as technicals/sentiment/news. `checks: Section[ChecksPayload]` on `AnalysisResponse`, populated in `GET /research/{symbol}` (`src/api/routers/research.py`). Web: `CheckRibbon` (`web/components/checks/CheckRibbon.tsx` — segments carry `data-state` not colour alone, `role="img"` + `aria-label`, score line reads "X of {evaluable}" never "X of {total}", `notApplicable` renders a dimmed track), `ChecksSection` (click-to-expand `<button aria-expanded>` per category ribbon, renders `Warning`s), `CheckRow` (statement + actual + threshold + state; `UNKNOWN` renders `actual` as `n/a` in `text-unknown`, never `0`), wired into `/stock/[symbol]` as the first section below the price chart. Full catalogue with every threshold and its rationale: `docs/web/checks.md`. All gates green: `python -m pytest -q` (1523 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (56 passed) `&& npm run build && npm run lint`. See `Web plan/milestones/P0-P1/M5-checks.md` for the full implementation log. |
| **P1 — Options lens, recommendations, sector cards, watchlist (M6, complete 2026-09-05)** | The site starts doing the Telegram buy-list card's job. **Persistence (Task 6.1):** `BuyCandidateRow` (`src/storage/models.py`) + `src/storage/buy_candidates.py` (`save_buy_candidates`/`latest_buy_candidates`/`latest_buy_candidates_from`) — the orchestrator persists `generate_buy_candidates`'s output at both call sites (`src/orchestrator/scan.py:1403` full scan, under `result.run_id`; `:1943` single-ticker `/scan TICKER`, under a `scan-{ticker}-{timestamp}` run id that `latest_buy_candidates`/`latest_buy_candidates_from` filter out — a `/scan NVDA` cannot displace the full-scan list). Display-only: nothing reads a row back into a gate, score, or sizing decision. **`GET /research/recommendations`** (Task 6.2) reads it back through the read-only trading engine (§4.3) with no re-scoring — a test asserts the returned scores equal the stored scores exactly, so the site and Telegram can never disagree. **`GET /research/{symbol}/options`** (Task 6.3) is the on-demand options-income lens: a universe symbol (one of `universe.yaml`'s four lists, the ~40-name "hot" tier) gets real `iv_rank`/`vrp_points` from read-only replicas of `analytics/iv.py`'s rank and HV30 formulas against `iv_history`/`price_history`; an off-universe ("cold") symbol with no history gets the same shape `UNKNOWN` rather than a percentile invented from a short series. Reuses the existing `checks/metrics.py::build_metrics` + `checks/payload.py::build_checks_payload` unmodified — only new, read-only inputs, not new metric/check code — and returns just the `options` category's checks plus leverage warnings (Task 5.4). `coverage.option_chain` is always `false` in P1 (no IBKR connection in the API process). **`GET /research/sectors`** (Task 6.4) aggregates `universe.yaml → sectors` membership: `change_pct` is `null` (never `0`) for a sector with no priced members, `avg_iv_rank` averages only members with real IV history and carries the contributing count, cards order by `avg_iv_rank` descending. **`GET /watchlist` + POST/DELETE** (Task 6.5) is user-scoped (`user_id`, default `"owner"`; a second user's items are never returned), idempotent (repeat POST is 200 not 201, repeat DELETE is 204), 404s an unknown symbol rather than creating an unresolvable row, and promotes an added symbol to the warm tier immediately. **`GET /universe`** (Task 6.6, §4.6) is read-only in P1 (`editable: false` — the client cannot render an edit affordance with no write path behind it); every `universe.yaml` list returns unmodified, in file order. Web: `web/components/home/{SectorGrid,SectorCard,WatchlistTable}.tsx`, `web/app/universe/page.tsx`, landing page (`web/app/page.tsx`) composes search → watchlist → sector grid. A verification pass (Sonnet) over the GLM-implemented tasks (6.2/6.4/6.5/6.6) found and fixed three real defects: `computed_at` on `/recommendations` could be re-stamped by a single-ticker scan (fixed by filtering `scan-`-prefixed runs out of that query too, matching the candidates-list filter); the watchlist's `next_earnings` was hardcoded `None` instead of reading `FundamentalCacheRow`; and a sector-ordering test was vacuously true (its assertion body was guarded by a condition that never fired). All six gates green: `python -m pytest -q` (1580 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (62 passed) `&& npm run build && npm run lint`. **Not built:** a frontend surface for the options lens (Task 6.3 is backend-only per the milestone plan — no ticker-page "options" tab wired up yet); the `universe_overrides` write path (P2). `format_buy_list` is untouched — the site runs in parallel with the Telegram card for two weeks before any cutover. See `Web plan/milestones/P0-P1/M6-options-recommendations.md` for the full implementation log and every ruling made along the way. |
| **P1 — AI summary (M7, complete 2026-09-05)** | A pluggable AI backend writes narrative over the numbers the deterministic layer already computed, and influences nothing. Built jointly: GLM took 7.3/7.4/7.6/7.7 plus a minimal 7.1/7.2 interface those tasks import; Sonnet hardened 7.1/7.2 to the full spec, fixed a real gap where 7.2's `claude_cli` backend had grown a second CLI invoker, and landed the spec's exact fence tests (7.5). **Provider protocol + context builder (Task 7.1):** `src/research/summary/protocol.py` (`Summary` Pydantic model + `SummaryProvider` Protocol), `src/research/summary/context.py` (`ResearchContext` + `build_context` — carries computed values only, never asks the model to calculate; `UNKNOWN` checks preserved as `UNKNOWN`; `caveats` always carries the quantitative limit). Tests in `tests/test_summary_context.py` (5 spec assertions, dedicated fixtures). **Claude CLI backend + shared prompt (Task 7.2):** `src/research/summary/prompt.py` (`build_prompt` — the contract: every number must appear in the context, never calculate, never recommend a trade, output strict JSON) and `src/research/summary/claude_cli.py` (`parse_summary` — shared across every backend, tolerates JSON wrapped in prose/fenced blocks, returns `None` on any failure). `ClaudeCliSummaryProvider` reuses `src/claude/runner.py`'s `_build_cmd`/`_run_cli` directly (generalised to accept an explicit `cmd`/`timeout_seconds`/`max_retries` so a caller with its own budget — `research.summary.timeout_seconds`, single attempt — need not duplicate the subprocess/retry/cost-logging loop; the two existing callers, roll review and the EOD journal, are unaffected since the new parameters default to the prior `claude.*`-config behaviour). Tests in `tests/test_summary_claude_cli.py` (6 spec assertions + 3 regression tests pinning the runner reuse, cost logging, and no-retry behaviour). **Three transport backends (Task 7.3):** `src/research/summary/anthropic.py` (Anthropic Messages API via `httpx`, no SDK dependency), `src/research/summary/openai.py` (OpenAI Chat Completions via `httpx`, `response_format: json_object`), `src/research/summary/ollama.py` (reuses the same `claude.ollama_*` config as `src/claude/ollama_runner.py`, not a second copy). Each fails soft: missing API key logs once and returns `None`; timeout/malformed response returns `None` (code-verified for all three backends; test coverage of the timeout/malformed case is uneven across backends — anthropic has no timeout test, openai has no timeout/malformed test, ollama has no malformed test — a minor gap, not a behaviour gap). The prompt and parser are genuinely shared — identical model output yields identical `Summary` across backends. New secrets `ANTHROPIC_API_KEY`/`OPENAI_API_KEY` added to `Secrets` (`src/common/config.py`) and `.env.example`. **Caching + on-demand trigger (Task 7.4):** `src/research/summary/service.py` (`summary_for` + `cached_summary_for` + `is_watchlisted`) — cache key `(symbol, model, prompt_hash, data_as_of)`, a changed `data_as_of` misses, a row older than `research.summary.cache_ttl_hours` is `stale`. `GET /research/{symbol}/summary` calls `cached_summary_for` first: on a hit or stale row it returns the cached summary with **no `materialize` call, no model call, no fetch**; on a miss it returns `unavailable` with a reason (still no fetch). `POST /research/{symbol}/summary` generates and caches on demand, fail-soft to `pending`. The provider's self-reported `Summary.model` (e.g. ollama's `qwen3:8b`) is preserved in the cached payload for attribution even though the cache **key**'s `model` is config-derived. **Summary panel (Task 7.6):** `web/components/stock/SummaryPanel.tsx` — no cached summary shows one line of text + a Generate button (no decorative icon circle, per the banned template); while generating the button is disabled with a loading state; a rendered summary shows thesis/bulls/bears/watch/caveats as distinct labelled regions (not one prose blob); an attribution line names the model and `data_as_of` so a stale summary is visibly stale; the caveats region is always rendered when present, never collapsed by default (the quantitative limit is the thing most likely to be papered over by fluent prose); a failed generation shows the reason and leaves the rest of the page untouched. Wired into `/stock/[symbol]` as the last section. **Fence extended (Task 7.5):** the spec's exact four fence tests landed in `tests/test_web_fence.py` — the checks engine and every `engine/`/`execution/`/`strategies` module never import `src.research.summary`, the summary layer never writes to any database but its own, and the recommendations route does not call `generate_buy_candidates`. (The reachability checks use the `src.research.summary` import-path substring rather than the plan's original bare `"summary"` substring — "summary" is already an ordinary word elsewhere in this codebase, e.g. `EODSummary`, `execution/roll_executor.py`'s `_leg_fill_summary` — so the bare form false-positived on code that never touches the AI summary layer.) All gates green: `python -m pytest -q` (1620 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (67 passed) `&& npm run build && npm run lint`. `docs/web/openapi.json` and `web/lib/api-types.ts` unchanged by the hardening pass (no public schema or route changed). |
| **P2 — Options console (M1+M2+M3 built 2026-09-06, reviewed; M4 Tasks 4.1+4.2+4.3+4.4 built 2026-09-06; M5 Tasks 5.1+5.2+5.3+5.4 built 2026-09-07; M6 Tasks 6.1+6.2+6.3+6.4 built 2026-09-07; M7 Tasks 7.1-7.7 built 2026-09-07 — P2 complete)** | **M1 — Write foundation:** the intent queue exists, the drain runs with no registered handlers, and no web action can reach an order until M3. `AppCommandRow` (`src/storage/models.py`) + `src/storage/app_commands.py` (enqueue/dedupe/mark/expire helpers); `src/api/models/commands.py` (`CommandKind` enum, typed payloads per kind, `validate_payload`, `dedupe_key_for`, `CommandStatus` — `UniversePayload.list_name` is `Literal["would_own", "watchlist"]` so `sectors`/`leveraged_etfs` fail parsing); `src/api/trading_db.py` gains a write-scoped `get_command_engine` + `command_session` with a `before_flush` listener (`WriteFenceViolation`) that rejects any flush targeting a non-`app_commands` table; `src/api/commands.py` is the only module allowed to import `get_command_engine`/`command_session` (`submit` enqueues, `get_status` reads through the read-only engine, `clear_confirm_token` clears a live-mode token after confirmation); `src/api/routers/commands.py` adds `POST /commands`, `GET /commands/{id}`, `POST /commands/{id}/confirm` (owner-only, dedupe returns 200 not 201, live-mode order-reaching intents get a `confirm_token`); `src/notify/command_drain.py` + `_command_drain_loop` in `approval_service` (fails unknown kinds loudly, isolates throwing handlers, skips commands awaiting confirmation, runs with `ib is None`, writes `command_drain_heartbeat` to `system_settings` after every cycle so `/options/controls` can tell a live drain from a dead one); `tests/test_web_fence.py` gains three P2 fence tests (write-handle leak — greps for both `get_command_engine` and `command_session`, command writer names no other table, trading path still never imports the web layer); the token proxy (`web/app/api/[...path]/route.ts`) moves `API_TOKEN` server-side — `NEXT_PUBLIC_API_TOKEN` is purged from the repo, the built bundle no longer contains the token. **M2 — Read surfaces:** the console exists and is worth opening, still unable to do anything. `GET /options/approvals` + `/approvals/{id}` (`src/api/routers/options.py`, `src/api/models/options.py`) — a four-table join (approval/candidate/risk-verdict/claude-review) through the read-only engine, snapshot-first when the candidate has been pruned, the five review fields rendered separately never as one blob. `GET /options/assessed` implements the promotable table from spec §5.2 exactly (`risk_gate`/`generator` never promotable), ranked like `scan.py::_rank_assessed`, `limit` caps the total across groups not per symbol. `GET /options/orders`, `/fills`, `/shorts` (nulls stay null — `avg_fill_price`/`mark`/`unrealized_pnl` never fabricate `0`; `shorts.as_of` is the snapshot's capture time, not request time). `GET /options/controls` reads `command_drain_heartbeat` against twice the poll interval — never reuses `/health`'s research-worker heartbeat, defaults to unhealthy, never `true` on a drain that has never run. Web: `web/app/options/page.tsx` + `[approvalId]/page.tsx`, `web/components/options/*` (`ApprovalsList`/`ApprovalCard`, `AssessedBrowser` with stage badges that are never colour-alone, `OrdersTable`/`FillsTable`/`ShortsTable`, `ControlsStrip`, `ApprovalDetail`/`ReviewPanel`/`IdealZoneBar`/`AlternativesTable`) — no approve/reject/promote/roll control anywhere, asserted by a frontend test. The rail flip (`src/api/routers/meta.py`) makes `/options` available. A Sonnet verification pass (2026-09-06) live-browser-tested every tab and the detail page against the real dev stack and found the console **completely unreachable** for reasons outside M1/M2's own code: `web/.env.local` still carried the pre-M1 `NEXT_PUBLIC_API_URL`/`NEXT_PUBLIC_API_TOKEN` names instead of the migrated `API_URL`/`API_TOKEN`, so every proxied request 500'd; and `app_commands` (M1 Task 1.1) had never been created in the real `data/income_system.db` because table creation only runs via the trading daemon's own `init_db()` startup path, which nobody had triggered since the model was added. Both are environment/ops gaps, not code defects, and are now fixed locally (`.env.local` corrected, `init_db()` run once). The pass also found and fixed two real code defects: `GET /options/approvals/{id}` raised `MultipleResultsFound` (500) whenever a candidate had been assessed across more than one scan run — completely ordinary, since `risk_verdicts` stores one row per assessed contract *per run* — fixed by ordering both the verdict and review lookups by `created_at` descending and taking the newest; and `web/app/options/[approvalId]/page.tsx` was missing `"use client"`, crashing on every real navigation to it (masked in tests by the component-level test harness). **None of M1 or M2 had ever been `git commit`ed** despite every task's checklist saying so — this is almost certainly why a later M3 session, working from git-tracked state, concluded the console UI "never landed" even though it existed on disk and worked once the environment gaps above were fixed; see `Web plan/milestones/P2/M3-approve-reject.md`'s correction note. All gates green after the fixes: `python -m pytest -q` (1755 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (100 passed) `&& npm run lint && npm run build`, plus a live click-through of every `/options` tab and an approval detail page with zero console errors. **M3 — Approve and reject (built 2026-09-06, opencode/glm-5.3):** the first web action that can cause an order to exist, through the exact Telegram code path. `src/notify/command_drain.py` registers `approve`/`reject` handlers that call `approval_service._process_button` **unchanged** (a monkeypatch test fails if a refactor forks the mutation); an already-decided approval is `applied` neutrally ("Already {status}" in `result.decision`), a replayed drain creates no second order (all four §4.5 idempotency layers hold, asserted in `tests/test_drain_approve_reject.py`), and neither handler needs `ib` — TWS down still queues the order. The drain stores a handler's result dict verbatim and gains `CommandFailed(reason, detail)` for machine-readable failures. The live-mode second confirmation now fails closed exactly per spec §4.6: a wrong/missing token is **403 and does not clear the field** (`tests/test_live_confirmation.py` covers token creation by kind, the drain's skip, the confirm-then-apply round-trip, the 403/409 split, and the TTL sweep), the outstanding `confirm_token` is surfaced through the owner-only `CommandStatus` so the frontend can complete the round-trip, and confirming a not-awaiting command is 409. `tests/test_write_path_invariants.py` asserts the phase invariants in one place: every `/options`+`/commands` route is owner-gated (globbed via route introspection), no route module imports the write handle, Telegram and the console cannot double-decide an approval into two orders, a crashed drain re-applies exactly once, and the API still holds no `ib_async` import. Web: `web/lib/receipt.ts` (`receiptState` — pending never renders as applied, `submitted` only when an order is working, `filled` only when a fill exists, stalled stated in words), `CommandReceipt` (the §9.2 signature component — intent id always visible, humanised failure reasons, no spinner when stalled), `ConfirmAction` (confirm dialog: exact contract/count, case-sensitive typed-word gate for M6's halt, focus trap + Escape + focus return, aria-modal, reduced-motion entry), `web/lib/commands.ts` (`submitCommand`/`confirmCommand`/`useCommandStatus` polling every 2s while pending, stopping at a terminal state), and `DecideControls` — the shared decide flow on both the approval card and the detail page: confirm dialog before any request, one `POST /commands`, controls disabled while in flight, a decided approval renders its decision not controls, 403 renders a permission message, and in live mode a distinct clearly-labelled second LIVE confirmation (cancelling it leaves the intent queued and unconfirmed, stated in the receipt). The M2 no-action-buttons guards evolved with the milestone: the controls now exist and are asserted wired through the confirm gate. **The existing execution-time `[CONFIRM LIVE]` path is untouched and still fires after a web live approve.** All gates green: `python -m pytest -q` (1776 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (130 passed) `&& npm run lint && npm run build`. **M4 — Promote, Tasks 4.1+4.2+4.3+4.4 (built 2026-09-06):** promote is now a real gated action, belt and braces. **Task 4.1 — the API-boundary promotable-stage guard:** `src/api/routers/commands.py`'s `assert_promotable` refuses `POST /commands` for a `promote` before any `app_commands` row exists unless the candidate's most recent `risk_verdicts` row is at `score_floor`/`dedupe`/`top_n` (spec §5.2's promotable table) — `risk_gate`/`generator` are never promotable, `passed` already has an approval, an unknown `candidate_id` is `404`, a non-promotable stage is `409 {"reason": "stage_not_promotable", "stage": ...}`. **Task 4.2 — the drain handler re-prices and re-gates for real:** `src/notify/command_drain.py`'s `promote` handler does not trust the stored row it was asked to promote — it re-runs the single-ticker pricing path (`src.orchestrator.scan._price_and_gate_ticker`, extracted from `run_ticker_scan` as a pure refactor — same chain fetch, analytics, CC/CSP screens, scoring, `validate_candidates` gate, and `record_assessments` audit write, zero behavior change to `run_ticker_scan` itself) for the requested symbol, searches the gate-passed output for the exact `(strategy, strike, expiry)`, and only then calls the new `src/execution/promote_pipeline.py::queue_promoted_for_approval` (mirrors `roll_pipeline.queue_roll_for_approval`'s `has_active_order` guard and `CandidateRow`/`ApprovalRow` upsert, minus the generation half — it takes the fresh `TradeCandidate` directly) to raise a PENDING approval. Nothing from the stored `RiskVerdictRow` reaches the approval except the tuple used to find the fresh match; every number on the approval — including a re-gate that now rejects (`gate_rejected`, reasons surfaced verbatim, by design) — comes from this run. Failure reasons (`broker_unavailable`, `chain_unavailable`, `contract_not_priced`, `gate_rejected`, `score_below_minimum`) are documented verbatim in `docs/web/commands.md`. `drain_once` now awaits a handler's result when it returns one (coroutine handlers, needed for promote's re-scan; every earlier sync handler is unaffected). All gates green: `python -m pytest -q` (1804 passed), `ruff check .`, `mypy src`. **Task 4.3 — the promote control and its receipt in the frontend (built 2026-09-06):** `AssessedBrowser`'s per-contract `<li>` was extracted into its own `web/components/options/AssessedRow.tsx` component (a pure, behavior-preserving extraction — every existing `AssessedBrowser.test.tsx` test kept passing unmodified), which now carries a Promote button rendered only when `promotable` is true and `strike`/`expiry` are both non-null (a promotable row with either unexpectedly null falls through to the non-promotable rendering rather than send `null` to the API). Promoting reuses the M3 decide flow exactly: `ConfirmAction` first (explaining in one sentence that the contract is priced and gated again and an approval appears only if it still passes; a `score_floor` row's dialog additionally shows the blended score and `promote_note`'s configured-minimum text verbatim), then `submitCommand("promote", {candidate_id, symbol, strategy, strike, expiry})` fires once, `useCommandStatus` polls to a terminal state, and `<CommandReceipt/>` renders the outcome unmodified (`order` is always `null` — a promote never has approve/reject's working-order lifecycle) — a live-mode response routes through the same second LIVE confirmation `DecideControls` uses. On `applied`, a "View approval" link to `/options/{approval_id}` renders when `result.approval_id` is non-null. `AssessedBrowser` now also fetches `GET /options/controls` itself (same pattern as `ApprovalsList`) so a promoted row's receipt can state a dead drain in words. All gates green: `python -m pytest -q` (1805 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (150 passed) `&& npm run lint && npm run build`. **Task 4.4 — the promote refusal tests (built 2026-09-06):** `tests/test_write_path_invariants.py` gains the belt-and-braces coverage for the whole milestone: `test_no_promote_path_exists_for_a_gate_rejected_contract` enqueues a promote command directly (bypassing Task 4.1's API-boundary guard entirely, the way a malformed or bypassed request would) for a `risk_gate`-staged contract and asserts the drain handler's own re-gate still refuses it; `test_the_promote_handler_runs_the_real_rules_engine` wraps (not mocks) `validate_candidates` with a spy to prove the real Rules Engine is what's called, not a stand-in; `test_promotable_stages_match_the_spec_exactly` pins `PROMOTABLE_STAGES == {"score_floor", "dedupe", "top_n"}` so a future edit that widens it fails here first. **M5 — Roll on demand, Tasks 5.1+5.2+5.3+5.4 (built 2026-09-07, opencode/glm-5.2):** the operator can ask the system to propose a roll for any open short, without waiting for the intraday monitor to fire an alert. Two steps, never one: the console proposes; the operator approves that proposal through M3's path. **Task 5.1 — the `roll_request` drain handler:** `src/notify/command_drain.py`'s `_roll_request` resolves the position from a live `get_positions(ib)` read, fetches a fresh chain + IV/technical stats through `src.execution.roll_pipeline.fetch_roll_inputs` (the shared chain-fetch path extracted from the monitor's `_try_queue_roll`, which was refactored to call it — behavior unchanged; the same three helpers composed inline are now one function two callers share, so the web and the monitor cannot drift on how a roll is priced), and calls `queue_roll_for_approval` **unchanged**. The handler disambiguates the pipeline's `None` **before** calling it: it runs `generate_roll_candidates(..., defensive=True)` itself to derive the same candidates the pipeline will choose from (same function, same inputs, same deterministic ids), and checks `_existing_roll_in_flight` against **every** one of them, not just the top-ranked one (post-M5 verification fix, 2026-09-07 — see "Bug fixed" note below) — covering both an active order (`active_order_for`, the new row-level companion to `has_active_order` in `src/storage/orders.py`) and an existing PENDING approval. Either → `roll_already_working` with `detail.approval_id` so the receipt links to the in-flight proposal; empty/failed chain → `chain_unavailable` with the provider message; no candidates → `no_qualifying_roll`; non-short or absent position → `not_an_open_short` / `position_not_found`; `ib is None` → `broker_unavailable`. The PENDING-approval check is what closes the monitor-vs-web race `has_active_order` alone would miss (the monitor's roll raises a PENDING `ApprovalRow`, no `OrderRow` until approved) — the milestone's headline acceptance criterion ("a monitor alert and a web request produce exactly one approval") requires it. `tests/test_drain_roll.py` carries the nine specified tests (seven from the plan + `position_not_found` + `chain_unavailable`), mocking only the IBKR/network boundary so the real `generate_roll_candidates` economics run. Failure reasons documented verbatim in `docs/web/commands.md`'s roll_request section. **Task 5.4 — roll degradation tests (built 2026-09-07):** `tests/test_write_path_invariants.py` gains three invariants: a behavioral tripwire + source scan proving the handler never reaches `execute_roll` directly (no `roll_executor` import, no `execute_roll(` call in `command_drain.py` or `roll_pipeline.py`); the verbatim token grep proving no `max_debit`/`min_delta_reduction`/`roc_pct` leaked into `command_drain.py`; and a `wraps`-spy on `generate_roll_candidates` at both call sites proving `defensive=True` flows through the handler's pre-check and the pipeline's internal call (the web roll is the monitor's roll). Reuses the `drain_env`/`fake_chain` fixtures from `tests/test_drain_roll.py` the same sanctioned way the file already imports the promote fixtures. **Task 5.2 — the roll control on the shorts list (built 2026-09-07):** `web/components/options/ShortsRow.tsx` extracted from `ShortsTable` (the same extraction `AssessedRow` got from `AssessedBrowser`), carrying the row's cells plus the confirm-then-submit-then-receipt flow that mirrors `AssessedRow`'s promote control exactly. The control is labelled "Propose a roll" (not "Roll" — the button does not roll the position, and the copy says so); `ConfirmAction` states plainly that the system will price a roll, raise it for approval, and nothing executes until that proposal is approved; `submitCommand("roll_request", {position_symbol})` fires once; `useCommandStatus` polls to terminal. `no_qualifying_roll` renders as a plain sentence in a `data-state="answered"` box (no `text-loss` chrome) — special-cased in `ShortsRow` so `CommandReceipt` stays untouched and every existing receipt test stays green. `roll_already_working` renders the failed receipt plus a "View the roll already in flight" link to `result.detail.approval_id`; success renders a "View approval" link to `result.approval_id`. The control is disabled while in flight and wired through the live-mode second confirmation (roll_request is in `_LIVE_CONFIRM_KINDS`). `ShortsTable` now fetches `GET /options/controls` (same pattern as `ApprovalsList`) so a roll receipt can state a dead drain in words; defaults healthy while loading. The M2 "asserts no roll button exists" guard evolved into the roll-control suite (17 tests in `ShortsTable.test.tsx`). **Task 5.3 — roll alerts on the shorts list (built 2026-09-07):** `_TRIGGER_LABELS` + `humanize_trigger` moved from `src/notify/formatters.py` to `src/monitor/triggers.py` (beside the codes they name); `formatters._humanize_trigger` is now an alias import, so every existing formatter caller works unchanged and the identity `formatters._humanize_trigger is triggers.humanize_trigger` is asserted in `tests/test_api_shorts.py`. `RollAlertSummary` gains `trigger_label` (humanised server-side via the shared mapping) and `claude_recommendation` (passed through from `RollAlertRow`, nullable). The API router imports `humanize_trigger` from `src.monitor.triggers` — not the notify layer — so the "API must not pull in the notify layer" fence holds. The web renders `trigger_label` verbatim, the alert age as text via `relativeAge`, and Claude's view labelled "Model opinion (Claude): ..." — distinct from any deterministic number on the row. A position with no alerts renders nothing extra (not "No alerts"). **A Sonnet verification pass (2026-09-07)** checked the opencode/glm-5.2 build against this plan and the live gate (test count, ruff, mypy, vitest, lint, build all reproduced exactly as claimed) and found one real defect in Task 5.1's own new code: `_roll_request` derived the same candidate `queue_roll_for_approval` would pick and checked only that single, top-ranked candidate for an in-flight roll. Under `defensive=True` every candidate's `roc_pct` is hardcoded `0.0` (rolls are judged on risk reduction, not yield, per D4), so `generate_roll_candidates`'s ROC-desc sort is a no-op tie and "the top-ranked candidate" is really just whichever qualifying quote the chain happened to list first — a property of chain order, not economics. Two fetches taken minutes apart (the monitor's, then the web's) can list the same qualifying strikes in a different order, so the monitor's already-PENDING candidate can silently drop to second-or-later without ceasing to qualify — and the handler would then fail to recognise it as in flight, racing the monitor into a second approval for the same position, exactly the case the milestone's headline acceptance criterion exists to prevent. Fixed by checking every one of `generate_roll_candidates`'s qualifying candidates against `_existing_roll_in_flight`, not just `candidates[0]` — bounded to the handful of strikes/expiries one chain fetch returns, so the cost is negligible. Its regression test (`test_an_in_flight_roll_is_caught_even_when_no_longer_top_ranked`, which flipped two qualifying candidates' chain order between the monitor's fetch and the web's) was removed with the pre-redesign roll generator on 2026-10-11 (`2f8b614`); the web request goes through `evaluate_roll` since, covered by `tests/test_drain_roll.py::test_a_pending_roll_is_roll_already_working` and `tests/test_roll_pipeline.py::test_a_working_roll_order_blocks_a_second_queue`. Also flagged, not fixed (pre-dates M5, lives in `rolling.py`'s N20-era economics, out of scope for a drain-handler fix): the same `roc_pct = 0.0` fact means the monitor's own roll selection has never actually picked the "best" defensive roll by any economic measure, only the first one the chain lists — worth a human look at whether defensive rolls should rank by delta-reduction, liquidity, or credit instead of an always-tied ROC. All gates green after the fix: `python -m pytest -q` (1827 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (163 passed) `&& npm run lint && npm run build`. **M6 — Controls, Tasks 6.1+6.2+6.3+6.4 (built 2026-09-07, opencode/glm-5.3):** halt, resume and the autonomy rung are reachable from the browser, with the confirmation weights deliberately asymmetric. **Task 6.1 — the drain handlers:** `src/notify/command_drain.py` registers `halt`/`resume`/`set_autonomy`, thin resolvers over the same `system_settings` helpers Telegram's `/halt`, `/resume`, `/autonomy` use (`set_halted`/`set_autonomy_level` — one halt flag, read through `HALT_KEY`; a token-grep test pins that the literal `execution_halted` never appears in the drain). All three apply with `ib is None`: halting matters most exactly when something is wrong, and "TWS is unreachable" is a common shape of wrong. Halt/resume are idempotent (`applied`, never `failed` — halting an already-halted system satisfies the intent; so does resuming an un-halted one, resolving the M1 doc's `not_halted` failure mode as a satisfied intent instead); an empty halt reason is stored as `"halted from the web console"` so `/status` and the console always say something; `resume` records who released the switch in the command's `result` (`released_by`); each handler sends a Telegram notification — the one place a handler notifies, because control-plane changes have no order-poll loop to report them later, and a halt raised from the browser must be visible wherever the operator is. `set_autonomy` enforces the same promotion evidence gate Telegram does (`promotion_blockers` must be empty, else the command fails with `promotion_refused` + `detail.blockers`) so the web is not the rung ladder's back door; demotion always applies. `tests/test_drain_controls.py` carries 13 tests including the six specified verbatim. **Task 6.2 — payload validation:** `HaltPayload.reason` is capped at 200 chars (`422` past it — the reason is rendered by `/status` and the halt banner, an unbounded string there is a rendering bug waiting to happen), and the empty-payload kinds (`halt`/`resume`/`set_autonomy`/`refresh`) are `extra="forbid"` so a client typo is caught rather than ignored — all at parse time, before a command row exists (asserted). Control kinds carry no `dedupe_key` (M1's convention, pinned) and are never in `_LIVE_CONFIRM_KINDS` — the deliberate asymmetry, stated in a comment at the set so it does not look like an oversight: the live token is for intents that can reach an order, and a halt must never be slowed by a second step (asserted for halt with `cfg.is_live` true). **Task 6.3 — the controls panel:** `web/components/options/HaltControl.tsx` (halt is ONE CLICK, no dialog — speed is the feature, and a test name says so; resume requires the typed word RESUME, disabled until it matches exactly case-sensitively) and `AutonomyControl.tsx` (four rungs rendered from the API's `rungs` array, never hardcoded; a rung change click-through confirms showing current and target rungs; a refused promotion renders `promotion refused` with the blockers through the receipt). `ControlsStrip` now hosts both plus an unmissable halted banner at the top of the console (reason and time as text, fill and text never colour alone; honest "unknown time" when no halt command row exists, e.g. a breaker trip) and a `drain_healthy: false` line stating "the trading service is not draining commands" beside the controls — a queued-but-undraining halt is this milestone's worst case. Both controls disable while their own command is in flight, render `CommandReceipt`, invalidate the controls query on terminal so the strip moves on the next poll, and route a live-mode response through the same second LIVE confirmation (unreachable in practice for these kinds, but the shape is shared). `ConfirmAction`'s docstring corrected: the typed word is used by `resume` in M6, not `halt` (the milestone refined design §9.3's first draft). `GET /options/controls` gains `halted_at`, derived from the most recent applied `halt` command's `applied_at` — the "no new setting keys" rule and the banner's "time it was halted" are reconciled without a new key, and a breaker-tripped halt honestly renders no time rather than a fabricated one. 22 new frontend tests across `HaltControl.test.tsx`, `AutonomyControl.test.tsx`, `ControlsStrip.test.tsx`. **Task 6.4 — controls invariants:** `tests/test_write_path_invariants.py` gains the three specified tests (parametrised every-control-kind-applies-without-a-broker over the reused `drain_env` fixture; `test_control_kinds_never_require_live_confirmation` pinning `_LIVE_CONFIRM_KINDS`; `test_the_halt_key_is_the_same_one_telegram_uses` with the verbatim token grep). All gates green: `python -m pytest -q` (1856 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (185 passed) `&& npm run lint && npm run build`. **A Sonnet verification pass (2026-09-07)** checked the opencode/glm-5.3 build against this plan and the live gate (all six commands reproduced exactly as claimed) and found one real defect: `GET /options/controls`' `halted_at` derivation had no lower bound, so a resumed web halt followed by a later, command-row-less halt (a circuit-breaker trip, or a Telegram `/halt` — neither writes an `AppCommandRow`) surfaced the *earlier* halt's timestamp instead of the honest `null` design decision 1 promised for exactly that case; the one existing null-case test only covered a fresh DB with no prior halt rows and never exercised the halt→resume→halt sequence. Fixed by bounding the halt lookup (`routers/options.py::controls`) to applied strictly after the most recent applied `resume` row. Regression test: `tests/test_api_controls.py::test_halted_at_does_not_leak_a_stale_timestamp_from_a_prior_halt_cycle`. All gates green after the fix: `python -m pytest -q` (1857 passed), `ruff check .`, `mypy src` (web gate unaffected, not re-run). **M7 — Universe editing (Tasks 7.1-7.7 built 2026-09-07):** the two soft universe lists — `would_own` and `watchlist` — become editable from the browser, without `sectors` or the risk engine ever becoming reachable from the web. **Task 7.1 — the override store:** `UniverseOverrideRow` (`src/storage/models.py`, unique on `(symbol, list_name)`) holds one row per operator add/remove — upper-cased `symbol`, `action: "add"|"remove"`, `created_by`/`created_at` audit trail; `src/storage/universe_overrides.py`'s `set_override`/`clear_override`/`all_overrides` each take an explicit `session`, and `set_override` is a total-replace upsert — a later call for the same pair overwrites `action`/`created_by`/`created_at` in place, so an add followed by a remove is one row, never two to reconcile at read time. **Task 7.2 — the composer:** `src/common/universe.py::effective_universe()` composes `universe_overrides` onto `config/universe.yaml`, returning a dict shaped exactly like `get_config().universe`. Only `would_own`/`watchlist` are overridable (`OVERRIDABLE_LISTS = frozenset({"would_own", "watchlist"})`); every other key — `sectors`, `strike_bands`, `indexes`, `actively_wheeling`, `leveraged_etfs` — passes through byte-identical, proven even against a stray override row inserted directly under `list_name="sectors"`. A `remove` override on a symbol currently in `actively_wheeling` is ignored when composing `would_own` — you cannot stop being willing to own something you are actively wheeling. An unreadable overrides table falls back to the YAML base untouched and logs a warning; it never raises and never empties the universe. A 60-second TTL cache (a plain `(dict, time.monotonic())` tuple) avoids a DB round-trip on every read; `invalidate_universe_cache()` forces recompute so a web edit is visible immediately in the process that applied it, not up to 60s later. Ordering is deterministic: YAML file order, then added symbols in `created_at` order. **Task 7.3 — six consumers migrated** from `get_config().universe` to `effective_universe()`: `src/strategies/cash_secured_put.py` (the CSP eligibility check — the single most consequential edit in the milestone, proven end-to-end by a test that adds an override and confirms `generate_csp_candidates` actually changes its output), `src/orchestrator/scan.py` (symbol selection), `src/orchestrator/eod_report.py` (two sites — the daily IV-history refresh set and the EOD watchlist report), and `src/api/routers/universe.py` / `routers/research.py` (three read sites across the two files). `src/engine/risk_engine.py`, `src/ibkr/market_data.py`'s `strike_bands`, and every `actively_wheeling`/`sectors` read elsewhere are deliberately untouched — not overridable. An autouse `tests/conftest.py` fixture resets the TTL cache around every test. **Task 7.4 — the write path:** `GET /universe` gains `lists: [{name, overridable, entries: [{symbol, overridden, removed, created_by, created_at}]}]` (four lists, `indexes`/`watchlist`/`would_own`/`actively_wheeling`, only the latter two `overridable`) and flips `editable` to `true`; `would_own`/`watchlist` entries are the union of the YAML base and every override row for that list, not just the filtered effective list, so a removed YAML-base symbol stays visible (greyed out) with a revert path. New routes `POST`/`DELETE /universe/{list_name}/{symbol}` (owner-only, thin wrappers over the same command-queue path `POST /commands` uses) narrow `list_name` to `Literal["would_own", "watchlist"]` so any other value is `422` before a command row can exist; an unknown symbol (checked against the research symbol directory) is `404`; removing an `actively_wheeling` symbol specifically from `would_own` is `409`. The drain handlers `_universe_add`/`_universe_remove` (`src/notify/command_drain.py`) call `set_override` — never `clear_override`, since a remove must always record an explicit suppressing row, even for a YAML-base symbol, because deleting the row would silently do nothing for one — then `invalidate_universe_cache()`. Neither handler can fail (all validation already happened at the API boundary) and neither sends a Telegram notification, deliberately — a universe edit is reversible, non-urgent config, unlike halt/resume/set_autonomy. **One fix-loop round, the only one across the whole milestone:** the initial `GET /universe` entries-union silently dropped a genuinely reachable state — a symbol added via override then removed again, leaving a non-base `action="remove"` row — fixed so every override row for a non-base symbol appears in `entries`, tagged `removed = (action == "remove")`. **Task 7.5 — the frontend:** `web/components/universe/{UniverseList,OverrideBadge,AddSymbol}.tsx` and a rewritten `web/app/universe/page.tsx` consume the new shape (`web/lib/commands.ts` gains `submitUniverseCommand`); add/remove controls render only on `would_own`/`watchlist`, with `indexes`/`actively_wheeling` rendered read-only and noted as YAML-managed. Adding to `would_own` opens a confirmation naming the actual consequence — the system may sell cash-secured puts on the symbol and the operator may be assigned its shares; adding to `watchlist` fires immediately with no dialog (a reporting list, never reaches an order). An overridden entry renders `OverrideBadge` (author, timestamp, a revert control that fires the opposite action of the entry's current state). The symbol picker is a typeahead over `GET /research/search`, so a typo cannot become a `404`. Every mutation renders `CommandReceipt` and stops polling at a terminal command status. The wheeling-vs-dip-watch tag the pre-M7 page showed within `would_own` was preserved. **Task 7.6 — the fence:** `tests/test_web_fence.py` gains three tests: no module under `src/claude/eval/` or `src/research/` can write a universe override; `src/engine/risk_engine.py` never mentions `effective_universe`/`universe_overrides` anywhere in its text; `OVERRIDABLE_LISTS == frozenset({"would_own", "watchlist"})` exactly, pinned so a future widening fails here first. All gates green: `python -m pytest -q` (1920 passed), `ruff check .` (clean), `mypy src` (clean), `cd web && npx vitest run` (203 passed) `&& npm run lint && npm run build` (both clean). **Final whole-branch review fix round (2026-09-07), one commit, seven findings:** `universe_add`/`universe_remove` lost their dedupe key in `dedupe_key_for` — a stable `f"{kind}:{list_name}:{symbol}"` key let a later, semantically different request (e.g. the second `remove` in remove→add→remove) dedupe to an earlier request's already-`applied` command row, so the API returned `200`/`applied` while the override table never actually changed; both kinds now join halt/resume/set_autonomy/refresh under `dedupe_key_for(...) is None`, so a repeat POST/DELETE always creates a fresh command (idempotent in effect via the upsert-only handlers, not via dedupe). The generic `POST /commands` route gained the same unknown-symbol `404` check (`src/api/deps.py::assert_known_symbol`, shared with the thin wrappers) the `POST`/`DELETE /universe/{list_name}/{symbol}` routes already had, closing a path that let an owner smuggle an override for a non-existent symbol straight past those wrappers. `GET /universe`'s `removed` field is now derived directly from the override row's `action` plus the `actively_wheeling` guard (matching `_compose_list`'s own guard condition) instead of from `effective_universe()`'s cached composed list — that cache is invalidated only in the exec process that runs the drain, so the API process's own cache instance could read up to 60s stale right after a removal, showing a just-removed symbol as still present with a revert badge that fired the wrong action. `created_at` is now normalized through `routers/options.py`'s `_as_utc` before serializing, so a naive SQLite timestamp doesn't silently render at the wrong relative age in a non-UTC browser. `effective_universe()` now copies (not aliases) every passthrough container one level deep, so its return value can never share object identity with the `lru_cache`-shared `sectors`/`indexes`/`actively_wheeling` config the risk engine reads. `test_the_overridable_set_matches_the_spec_exactly` now pins all four independent declarations of `{"would_own", "watchlist"}` (`OVERRIDABLE_LISTS`, `routers/universe.py::_OVERRIDABLE`, `UniversePayload.list_name`, and both route functions' `list_name` parameters), not just the first. `ARCHITECTURE.md` now notes `effective_universe()`'s `session_scope()` read (and `checks/warnings.py`'s transitive dependency on it) as a deliberate, documented exception to the API's read-only-trading-DB invariant. All gates green again: `python -m pytest -q`, `ruff check .`, `mypy src`, `cd web && npx vitest run`. **Not built, plainly:** no order ticket (spec §4.3, a standing P2 scope decision from M1, not new to this milestone); no Tailscale (same, standing since earlier milestones); and — the one limitation unique to this milestone, by deliberate design — **no override for `sectors`**: it feeds `risk_engine.py`'s concentration limits and stays file-only, unreachable from the web at every layer (API `422` via the `Literal` path-parameter type, the composer's byte-identical passthrough, and the fence test above). `clear_override` (Task 7.1) is built and independently tested but unused by any handler — revert is achieved through the opposite command (`POST`/`DELETE`), not a dedicated hard-revert route; it remains available for a future feature. No Telegram notification fires for a universe edit, deliberately. ~~`refresh`'s command kind (spec §6.6) still has no registered handler anywhere in the codebase~~ **Registered 2026-09-09** — P3/P4 M1 Task 1.4 (`src/notify/command_drain.py::_refresh`) gave it its handler: it captures positions + account values and writes one `portfolio_snapshots` row (`source="refresh"`), creating no approval and no order; `docs/web/commands.md` documents it. P3 (Portfolio), P4 (Profitability tracker), and P5 (Mobile) remain deferred — see the rows immediately below. |
| **P3 — Portfolio (M1 — the portfolio spine — built 2026-09-09, opencode/glm-5.3; M2 — the portfolio read API — built 2026-09-10, opencode/glm-5.3; M3 — the portfolio UI — built 2026-09-10)** | **M1:** nothing user-visible — no route, no component, no nav change. The API cannot ask IBKR anything, so the two processes that already hold an IB connection now write down what IBKR said, into a table the API reads. **The new table:** `PortfolioSnapshotRow` (`portfolio_snapshots`, `src/storage/models.py`) + `src/storage/portfolio_snapshots.py` — append-only, **no unique constraint** (two rows may share a `captured_at`: a refresh moments after a monitor write must not fail; newest `id` wins a tie), deliberately separate from `position_snapshots` (whose one-row-per-ET-day contract assignment auto-detection diffs — never written by anything new, pinned by a row-count test), pruned by the EOD run to `storage.portfolio_snapshot_retention_days` (default 30) beside `purge_old_risk_verdicts`; `save/load_latest/latest_capture_time/prune` never raise (the monitor calls save from a live event loop). **The two writers:** (1) the intraday monitor's `_maybe_write_snapshot` (`src/monitor/intraday.py`) — called at the *end* of `_refresh_subscriptions` with the positions that pass already fetched (never a second `get_positions`), rate-limited by `market_data.portfolio_snapshot_interval_minutes` (default 15) through a gate that reads the table's newest `captured_at` from the DB (a restart can't burst snapshots; a refresh's row counts toward the interval), RTH-only, account fetch under `asyncio.wait_for`, and wrapped so no exception can escape into `_refresh_loop` — a dead refresh task would silently stop roll alerts for every position opened after that moment, and that failure mode has its own test (`tests/test_monitor_snapshot.py`); (2) the `refresh` drain handler (`src/notify/command_drain.py::_refresh`, the command kind P2 left unregistered — now registered): captures positions + account now, writes one `source="refresh"` row, ignores the monitor's gate, fails `broker_unavailable` without a broker (never writes stale data as fresh), fails `snapshot_failed` on a bad write, sends no Telegram, and creates no approval and no order — the phase's no-new-order-path assertion lives in `tests/test_drain_refresh.py`. **The fallback chain:** `src/api/portfolio_source.py::read_portfolio` → `PortfolioReading` — three rungs (newest `portfolio_snapshots` row; else newest `position_snapshots` + the account block out of `journal.payload["eod_summary"]["account"]` (optional there, validated whole through `AccountSnapshot.model_validate`); else `source="none"`, `snapshot=None` — never a zeroed-out snapshot, because a portfolio page rendering zeros is indistinguishable from an account that's genuinely empty). A corrupt row on any rung falls through rather than failing; `as_of` is the capture time everywhere (via `as_utc_opt`), never request time. **Config keys:** `market_data.portfolio_snapshot_interval_minutes`, `storage.portfolio_snapshot_retention_days` (both documented in `ARCHITECTURE.md`/`SETUP.md`). **The read-side schema:** `PortfolioSnapshot` (`src/common/schemas.py`; `account` optional only on the API's eod rung). **M2:** four owner-only read routes (`src/api/routers/portfolio.py` + `src/api/models/portfolio.py`, mounted under `/portfolio`), all rendering what `read_portfolio` found — no second data path. `GET /summary`: account values as `Sourced` (`Source.IBKR`, `fresh_for` twice the snapshot interval — one missed capture reads stale) beside the exposure block (open positions/shorts/campaigns, net delta per the EOD formula, cash secured against short puts only at `strike × contracts × 100`, buying-power utilisation `null` not `0.0` when buying power is zero, assignment-risk count through the shared M0 predicate). `GET /positions`: grouped by underlying (a `null` `underlying` groups under its own symbol, never dropped), **both cost bases reported** — `avg_cost` from IBKR, `adjusted_cost_basis` from campaigns for assignment shares (both adjusted fields `null` otherwise), `unrealized_pnl` against the former and `unrealized_pnl_adjusted` against the latter so a profitable assigned position can't look like a loss; `moneyness` from the group's stock price else the latest `price_history` close (read-only, the same table `routers/research.py::_hv30_for` reads), `null` when unknown; `dte` `null` never `0`. `GET /campaigns`: the wheel threads with `status`/`symbol` filters, `opened_date` desc with open before closed at the same date, `as_of` request time (written on fill, not captured — documented in the route so nobody "fixes" it), financials gross of commissions (M0 Task 0.4), a pruned candidate still rendering as a leg with `known: false`; `load_campaigns`'s dicts now carry `leg_candidate_ids` for the join. `GET /calendar`: expiries grouped by date over `horizon_days` (default 45, max 365), the `consequence` table exactly as specified (ITM short put `assigned`; ITM short call `called_away` only with stock held, else `assigned`; short OTM/ATM `expires_worthless`; unknown moneyness `unknown` — a real value, never defaulted). Every route's `none` rung is a **200 with explicit emptiness** (`account: null` / `groups: []` / `days: []` + `source="none"` + a plain-words `note`), never a 404 and never zeros. 47 new tests across `tests/test_api_portfolio_{summary,positions,campaigns,calendar}.py`, plus shared fixtures in `tests/conftest.py` (`seed_portfolio_snapshot`, `seed_position_snapshot`, `seed_journal`, `seed_campaign`, `seed_assigned_campaign`, and the `short_put`/`short_call`/`long_put`/`stock` builders) that M4 reuses. `docs/web/openapi.json` and `web/lib/api-types.ts` regenerated (M0 Task 0.5's freshness test green). Gate: `python -m pytest -q` (2043 passed), `ruff check .`, `mypy src` all green. **A verification pass (2026-09-10, independent audit post-build) reproduced the full gate exactly as claimed and confirmed every artifact, then found and fixed four defects in the built code** (each with its own regression test, 47 → 53 across the four files, suite 2049): (1) `GET /positions`' `_stock_leg` called `storage.campaigns.adjusted_cost_basis_for` — which opens the storage engine's read-write `session_scope` from inside the API process — as its *primary* path, inverting the read-only-engine invariant the route itself documented; the read-only query is now primary (mirroring `adjusted_cost_basis_for`'s newest-open-assigned-campaign rule, also fixing a latent `MultipleResultsFound` on two assigned campaigns for one symbol); (2) `OptionLeg.right`/`strike` fabricated `"C"`/`0.0` for snapshots that carried neither and computed `moneyness` against the fabricated pair — both now `null` and `moneyness` requires all three of spot/right/strike; (3) the calendar's horizon gate used a UTC cutoff while its `dte` measured ET — two clocks in one route; both now ET; (4) `GET /campaigns` read the never-pruned `campaigns` table unbounded — now capped by a `limit` query param (default 50, max 200), the same discipline `load_campaigns` and the other list routes follow. **M3 (Tasks 3.1-3.6):** the `/portfolio` console itself — `Money` (`.hatch` unknown, signed figures, `kind`/`complete` rendered as words, never colour alone) and `FreshnessLabel` (Task 3.1); `PortfolioShell` mounting `SummaryPanel` once above a Positions/Campaigns/Calendar tab bar that never remounts it (Task 3.2); `PositionsPanel`/`PositionGroup` grouping stock and option legs by underlying, both cost bases reported (Task 3.3); `CampaignsPanel`/`CampaignThread` — collapsible wheel threads with a real backend-filtered `status`/`symbol` query, gross-of-commissions financials (Task 3.4); `CalendarPanel` and `RefreshControl` — the expiry grid with consequence text per entry, and the one write this page offers, a one-click `POST /commands{kind:"refresh"}` with no confirmation dialog (Task 3.5); the nav flip (`portfolio.available: true`) plus doc updates (Task 3.6). Every panel self-fetches its own route; what each reads from its response differs (`SummaryPanel` alone reads both `source` and `degraded`, `CampaignsPanel` reads neither — `CampaignsResponse` carries only `{as_of, campaigns}`). A whole-branch cross-cutting fix pass (2026-09-10) then closed six Important findings the six tasks' individual reviews couldn't see: `RefreshControl` now self-fetches `GET /options/controls` for the real `drain_healthy` instead of a hardcoded `true`; all four panels poll every 30s so the freshness label doesn't freeze at mount; `CampaignThread`'s `net_premium`/`adjusted_cost_basis`/`realized_stock_pnl` now pass `Money`'s `complete={false}`, since `/portfolio/campaigns` is documented gross of commissions. |
| **P4 — Profitability tracker (M4 — the P&L engine — built 2026-09-10, opencode/glm-5.3; M5 — the P&L surfaces — built 2026-09-11, opencode/glm-5.3; M6 — system performance and close-out — built 2026-09-11)** | **M4:** the paired realised-P&L accounting rule now exists once, in `src/reporting/` — a package the web layer may read and the trading path may not import (third, read-only analytics tier, both fence directions asserted in `tests/test_web_fence.py`). **Task 4.1 — the dependency inversion:** `fill_economics` and `classify_outcome` moved **verbatim** out of `src/claude/eval/reconcile.py` into `src/reporting/legs.py` (frozen dataclasses replace the tuples; the one addition is `commissions_complete`, which no existing caller reads). `reconcile.py` imports them from there — the fenced reconciler depends on the neutral read-only module, which the fence allows (`eval/` may import a read-only module; the fence stops it reaching the engine). The four reconcile test files pass **unchanged** at the recorded baseline (150). **Tasks 4.2–4.6 — the builders:** the six P&L schemas (`PnlLeg`/`CampaignPnl`/`PnlBucket`/`PnlSummary`/`EquityPoint`/`EquityCurve`, `src/common/schemas.py` — `PnlLeg.outcome` reuses `VerdictOutcome` so the reporting layer and the outcome ledger share one outcome vocabulary); `build_legs` (one `PnlLeg` per filled candidate, newest first; pruned candidates still produce legs with nulls; paper/live filterable and never silently mixed; assignment read from `CampaignRow.assigned`; `roc_pct` credit-over-collateral, `None` when collateral is unknown; `annualized_pct` `None` at `days_held=0`); `build_campaigns` (wheel threads; stock leg read from `CampaignRow`, never recomputed; `snapshot=None` means every unrealised field `None`, never zero; campaign-less legs land in synthetic per-symbol threads so thread legs always sum to the leg count; marks come from the same `PortfolioSnapshot` the portfolio page renders, and a closed leg's `unrealized_pnl` stays `None` forever); `build_summary` (pure; **raises `ValueError` on a mixed paper/live leg list** — the one raise in `src/reporting/`; `win_rate` `None` with nothing closed; `commissions_complete` is the AND of every leg's flag; best/worst chosen among closed legs only; buckets ordered realised-descending, ties by label); `equity_curve` (one point per `JournalRow`; `gaps` lists missed **trading days** — weekends/holidays are not gaps — never interpolated; `net_liquidation` read through `AccountSnapshot.model_validate` so payload drift surfaces as `None`, never a KeyError; `journal.realized_pnl` surfaces as `premium_cashflow` under its true name; `cumulative_realized` sums legs closed on or before each point). **Task 4.7 — the wheel-scenario suite:** five end-to-end scenarios (CSP expiring worthless, the full wheel with called-away stock, a roll chain, missing commission data, paper-vs-live side by side) with hand-written expected literals, plus the three cross-checks: the ledger and the reporting layer agree on every closed trade (one accounting rule — Task 4.1's whole point), the campaign rollup and the leg sum agree gross-vs-gross, and the gross and net views differ by exactly the commission total. **No routes and no UI** — the `/pnl/*` surfaces are M5. **Its fills were checked against the broker on 2026-12-30** (register, "Checked and closed"). *As written:* **its numbers have not been reconciled against a broker statement** — the engine is built and tested against seeded data; a live-verification pass comparing `build_legs` output against IBKR's own fills/P&L report remains outstanding, as it does for the rest of the web platform. Gate at close: `python -m pytest -q` (2141 passed), `ruff check .`, `mypy src` all green. **M5 (Tasks 5.1-5.7, built 2026-09-11, opencode/glm-5.3):** the `/pnl` surfaces — every route a thin renderer over `src/reporting/` (the single accounting rule holds at the API boundary too). **Task 5.1 — `GET /pnl/ledger` + `GET /pnl/summary`** (`src/api/routers/pnl.py` + `src/api/models/pnl.py`): `as_of` is request time (the ledger is computed on read) while `marks_as_of` is the snapshot time behind every unrealised figure, from the same single `read_portfolio` call the portfolio page reads (proven by a test comparing the two responses' stamps); filters echo back verbatim; `build_summary`'s mixed-book `ValueError` becomes a `422 {"reason": "mixed_book"}` answer, never a 500 and never a mixed total, while the ledger may still list both books; `n_legs` is checked at the client boundary against the sum of every campaign thread's leg count (synthetic threads included). **Task 5.2 — `GET /pnl/equity`:** `build_legs` feeds `equity_curve` unchanged; `book=all` allowed here deliberately (a curve is a display choice, not a headline total — the asymmetry with the summary is documented in three places so nobody "fixes" it); `premium_cashflow` never named `realized_pnl` anywhere in the response. **Task 5.3 — `GET /pnl/ledger.csv` + the proxy allowlist:** the CSV is built from the same `build_legs`/`build_campaigns` calls the JSON route uses, with unit-suffixed headers (`credit_usd`, `net_pnl_usd`, `roc_pct`, `days_held`), a `book` column, `None` as an empty cell (never `0`), and a dated `Content-Disposition` filename; the proxy (`web/app/api/[...path]/route.ts`) gains an explicit two-name `FORWARDED_RESPONSE_HEADERS` allowlist (`Content-Type`, `Content-Disposition`) — not a passthrough, with its own pinning test so a copy-all regression fails. **Tasks 5.4-5.6 — the UI** (`web/app/pnl/page.tsx` + `web/components/pnl/{PnlShell,LedgerTable,CampaignRow,LegRow,LedgerFilters,SummaryPanel,BreakdownTable,EquityChart}.tsx`): the ledger grouped by campaign with `<button aria-expanded>` threads; no unknown renders as a zero anywhere (open leg's realised is `n/a`, `win_rate: null` is `n/a`, `marks_as_of: null` renders "no marks available" and every unrealised cell `n/a`, gross qualifier on incomplete commissions); a `422 mixed_book` renders a labelled book-choice group in plain words — a normal situation, not an error state; the equity chart renders gaps as gaps (`connectNulls={false}`), never animates (`isAnimationActive={false}`), reads colours from CSS custom properties at mount, labels `premium_cashflow` under that name, states the start date in words, and mirrors its real props onto `data-series` wrapper elements because Recharts does not expose them as DOM attributes; filters drive the query string so the CSV export link carries the same filters (one composition in `PnlShell`, never two); `Money` reused from `components/portfolio/` in every leg/campaign/summary figure — no second money component; `FreshnessLabel`/`DegradedNotice` are not used on this page (the ledger and summary carry their own `marks_as_of`/`mixed_book` renderings instead). Best/worst legs in the summary link into the ledger tab (filtered to that leg's symbol, the closest cross-reference the ledger's filters expose). **Task 5.7 — nav flip + docs + regen:** `pnl` flipped `available: true` in `_SECTIONS` (every section now available, no note), `tests/test_api_meta.py` updated, `docs/web/api.md` documents all four routes with the `as_of` vs `marks_as_of` distinction and the `mixed_book` refusal, `web/CLAUDE.md` gains the `app/pnl/`+`components/pnl/` layout entries and the proxy-allowlist section, `README.md`/`ARCHITECTURE.md` rows updated, `docs/web/openapi.json` + `web/lib/api-types.ts` regenerated (freshness test green). **Conftest:** the M4 `db` fixture pointed the storage engine at a private `t.db` while the API client read `income_system.db` — invisible while builders were called directly, exposed the moment a route test crossed the boundary — so tests/conftest.py gained a `db` override that rebinds the storage engine to the client's file (via the `client` fixture) plus a shared `seed_wheel` fixture; M4's own suite passes unchanged at its recorded baseline. **The M4 broker-statement caveat still stands:** the engine and now the surfaces are built and tested against seeded data; a live-verification pass comparing the ledger against IBKR's own fills/P&L report remains outstanding. Gate at close: `python -m pytest -q` (2175 passed), `ruff check .`, `mypy src`, `cd web && npx vitest run` (334 passed, 42 files) `&& npm run lint && npm run build` — all six green. **Also fixed in passing (pre-existing flake, exposed at this timezone):** the portfolio calendar tests and the conftest position builders seeded expiries from the local clock while `routers/portfolio.py` measures dte and its horizon gate on the ET exchange calendar — whenever the two calendars straddle midnight (any evening after 8pm ET, or running the suite from a non-ET machine) every default-dte position lands one day past the 45-day horizon and the calendar tests fail on `days[0]`. The builders (`short_put`/`short_call`/`long_put`) and the calendar tests' `_day()`/boundary assertions now derive from `_et_today()` (tests/conftest.py), the same clock the route itself reads. **M6 (Tasks 6.1-6.4, built 2026-09-11):** the score-vs-outcome evidence `src/claude/eval/score_metrics.py` already produced gets its reader, and the two fences this phase leans on are enforced by tests rather than by intention. **Task 6.1 — `GET /pnl/system`:** the one P&L route that reads behind the `src/claude/eval/` fence, and the reason is written down in its own docstring and in `docs/web/api.md` — `CLAUDE.md` already says everything `eval/` produces "is read by a human, never auto-applied," and this route is that human's reader, not a breach of it. It calls `score_outcome_report(since, until)` and returns exactly what it gets (a test spies on the call and asserts exactly one), adds a new `VerdictAgreement` figure computed here from `ledger.load_records(closed_only=True)` (Claude-vs-baseline agreement rate plus each side's win rate, windowed on `outcome_date` the same way the report is), and answers the empty case with the report's own "nothing to correlate yet" note rather than a `404`. `agreement_rate`/`claude_win_rate`/`baseline_win_rate` are `null` with zero closed rows, never `0.0`. **Task 6.2 — the System tab:** `SystemPanel`/`ScoreBucketTable`/`CorrelationTable` (`web/components/pnl/`), wired into `PnlShell` as a third tab with its own since/until window state, independent of the ledger's filters. `SystemPanel` is presentational (a `data` prop, like `EquityChart`) since the shell owns the fetch. Every note in the report renders in full and in order — the read-only "re-derive the scoring config by hand" sentence is why the surface is allowed to exist, and it is not the UI's to paraphrase; a bucket with `n` under 5 is labelled "small sample" in words; `n_closed: 0` renders the note and no tables at all, never empty tables with `n/a` rows; the only controls anywhere on the tab are the two date inputs, asserted by a test that counts every button/input/select in the panel. **Task 6.3 — five new fence tests** (`tests/test_web_fence.py`): no module under `src/api/` can write the verdict ledger or reference the scoring config by filename; the API still writes exactly one table (re-asserting the P2 guarantee, with the same `trading_db.py` exception the existing P2 test already carries, since that module *defines* the write handle rather than using it); `src/reporting/` never touches a DB session; `save_portfolio_snapshot` still has exactly its two intended callers (the monitor and the drain). One real trip surfaced and was fixed during this task: `pnl_system`'s own docstring named the scoring config by its literal filename in prose, tripping the new check even though it was never a code reference — reworded, not weakened, since the fence's point is that the name should be unreachable from `src/api/` by grep. **Task 6.4 — close-out:** re-derived rather than re-asserted — every command failure reason in `src/notify/command_drain.py` (extracted correctly this time, accounting for the multi-line `CommandFailed(...)` calls the milestone's own literal grep missed, same class of gap the P2 close-out log already flagged) appears in `docs/web/commands.md`; `docs/web/openapi.json` and `web/lib/api-types.ts` both regenerate to an empty diff (generated directly from the checked-in `openapi.json` file rather than via `npm run gen:api` against `:8787`, since a live API instance was already running there for other purposes and was left untouched); `README.md`'s layout table and `ARCHITECTURE.md`'s folder guide were already accurate for every P3/P4 module before this pass (confirmed, not re-written). **P3 and P4 are both complete. Not built:** P5 (mobile/responsive shell), operator notes on legs and campaigns, a materialised P&L table, intraday equity history beyond the snapshot retention window, and any Tailscale or remote hosting. **The fills were checked against the broker on 2026-12-30 (register, "Checked and closed").** *As written:* **the ledger's numbers have not been reconciled against a broker statement** — every P&L figure across P3 and P4 is built and tested against seeded data; a live-verification pass comparing `build_legs`/`build_campaigns` output against IBKR's own fills/P&L report remains outstanding. Gate at close: see the implementation log in `Web plan/P3-P4-IMPLEMENTATION-PLAN.md` for the exact numbers. |
| **Web overhaul (Parts 1-7 built; Part 8 and order control not started, 2026-10-13 onward)** | **Part 1 built 2026-10-14** (`docs/superpowers/plans/2026-10-13-web-overhaul-1-foundation-home.md`): the payslip design system (`web/DESIGN.md`), the new shell and Home, and three read-only routes (`GET /portfolio/value`, `GET /pnl/month`, `GET /spreads/positions`). **Part 2 (Trades) built 2026-10-19** (`docs/superpowers/plans/2026-10-19-web-overhaul-2-trades.md`, see "Built (2026-10-19 — web overhaul Part 2)" below). **Part 3 (Portfolio and Activity) built 2026-10-28** (`docs/superpowers/plans/2026-10-23-web-overhaul-3-portfolio-activity.md`, see "Built (2026-10-28 — web overhaul Part 3)" below). **Part 4 (cleanup, honesty and the value gaps) built 2026-11-05** (`docs/superpowers/plans/2026-11-05-web-overhaul-4-cleanup-honesty-value-gaps.md`, see "Built (2026-11-05 — web overhaul Part 4)" above): it deleted the legacy files Parts 2 and 3 left unmounted, removed `GET /nav`, made unknown say "could not read" instead of none, gave the value book its places (the drain note, Needs you, Portfolio, At IBKR) and added route titles and the not-found and error pages. **Part 5 (the stock page) built 2026-11-06** (`docs/superpowers/plans/2026-11-06-web-overhaul-5-stock-page.md`, see "Built (2026-11-06 — web overhaul Part 5)" above). **Part 6 (Research, Universe and search) built 2026-11-06** (`docs/superpowers/plans/2026-11-06-web-overhaul-6-research-universe-search.md`, see "Built (2026-11-06 — web overhaul Part 6)" above). **Part 7 (News, More and How it works) built 2026-11-07** (`docs/superpowers/plans/2026-11-07-web-overhaul-7-news-more-how-it-works.md`, see "Built (2026-11-07 — web overhaul Part 7)" above). **Not started, no plan yet (HANDOFF section 5):** Part 8, the value record (gated on a month of paper record); and order control (cancelling a working order from the web), on its own track with a spec first. |
| **P5 — Mobile** | A native app is deliberately not built. The web console is responsive since web overhaul Part 1 (phone tab bar, bottom sheets, 44px phone targets on the new surfaces). |

Invariants (see `CLAUDE.md` and `Web plan/P0-P1-design.md` §4.3/§4.7 and `Web plan/P2-design.md` §4.2): the API process holds no
IBKR connection and no clientId; it reads the trading database through a read-only engine (SQLite `mode=ro`,
enforced at the engine, not by convention) and writes exactly one table — `app_commands` — through a separate
write-scoped engine guarded by a runtime `before_flush` listener (`tests/test_web_fence.py` asserts no module
outside `src/api/commands.py` imports `get_command_engine`); the trading system never imports `src.api` or
`src.research` (one-way import fence, `tests/test_web_fence.py`); the research and trading
databases are separate `Base`/engine pairs so `create_all()` can never cross-build.

---

## Fixed (2026-10-21 — spreads: the hourly GEX map "could not build"; Error 322 and phantom ERROR lines in the logs)

**What the logs showed.** The Telegram alert *"could not build the GEX map (no chain or no index
price) — no entries until it builds"* fired on every one of the 8 sessions from 9 to 20 Oct
(`spreads: no SPX index price (index-data subscription?) and no hint`, 29 times; SPY 6 times) — at
all hours, though 10:31 ET (the first hourly refresh) was the commonest time. The 5-minute retry
usually built the map, so entries were lost for minutes, not a day; on 14, 19 and 20 Oct the retry
failed too.

**Root cause (the part that is proved).** `IbkrSpreadsBroker.index_spot` stopped waiting as soon
as *either* the last print or the prior close arrived, but during regular hours it only uses the
last print. A fresh SPX subscription delivers `close` first (probed 2026-10-21 pre-market: close
at +0.5 s, `last` never), so the wait ended on the close with `last` still empty and the function
returned `None`.

**Second cause (found the same day, after the first fix had shipped and the alert fired again at
the open).** The new diagnostic read `SPX gave no price within 3.0s (last=None, close=None)` — not
even the close — at 09:31 ET and again on the 5-minute retry, while a separate connection running
the same code got SPX in 0.8 s. The Gateway's `usfarm.nj` market-data farm, which serves SPX, goes
dormant about two minutes after its last use (`Error 2108 … inactive but should be available upon
demand`); the hourly GEX map is its only user, so each build's first request woke a sleeping farm
(`2119 … connecting`, then `2104 … OK`) and the first price landed 2.7–3.4 s in. Measured with
idle gaps of 3/6/10/15 min: 2.72, 3.35, 2.84, 3.38 s, against the 3.0 s ceiling; an immediate
second subscription: 0.25–1.5 s. The retry five minutes later met a dormant farm again, which is
why failures came in runs and why the first refresh of the day failed most often (13:31 UTC map,
then 14:31 failed and 14:36 built, on 15, 16 and 20 Oct; 19 Oct failed one refresh later, 21 Oct is below). These farm messages are INFO in
ib_async and the log level hides them, so they never showed. A smaller, separate miss also
reproduced: a SPY subscribe 0.3 s after the tape's subscribe/cancel returned nothing in 2 of 40
trials (an immediate retry worked both times) — the same retry covers it.

**Fixed.**
- **`index_spot` waits for `last` in regular hours** (`src/spreads/chain.py`); the close still ends
  the wait after hours. A real absence of a last print still ends in `None` at `quote_wait_seconds`
  — the prior close is never passed off as a live spot.
- **A first subscription that brings nothing is retried once** (`index_spot(..., second_wait=…)`,
  `src/spreads/chain.py`): it cancels, subscribes again and waits again. The chain build
  (`fetch_chain`) waits up to `index_wake_seconds` (8 s) the second time, which is what a dormant
  farm needs; `spot()` (the exit checks and the send-time re-gate) waits its ordinary
  `quote_wait_seconds` (3 s), so a gate pays one more 3 s only on a miss and never sits on a feed
  that is still waking. Still `None` after the second wait (the chain build then retries in
  5 min). Live: 4 of 4 dormant-farm wakes recovered (1.55–3.27 s); 90 back-to-back SPY reads, one
  first-attempt miss, none left empty after the retry.
- **Error 322 in `spreads.log`** (156 lines): ib_async re-requests the account summary on every
  Error 1102, IBKR allows one at a time and the wheel's scan connection holds it, and the spreads
  never read the summary (they use `accountValues`). `make_ib()` removes that request with
  `suppress_account_summary_on_reconnect`. The monitor does call `accountSummaryAsync`, so the same
  suppression is not safe there; instead the **noise filter logs that Error 322 at INFO** (1,282
  lines in `monitor.log`, 751 in `approval.log`, all harmless: the connection that holds IBKR's one
  account-summary subscription is unaffected). Kept, not dropped: a summary that really stays
  empty after a reconnect (the June bug below) must stay greppable.
- **A map outage alerts once and announces its end** (`src/spreads/service.py`): the "could not
  build the GEX map" alert used to fire once a day with no all-clear, so it read as still broken
  after the 5-minute retry had already built the map. It now fires once per outage (and names
  the retry interval) and a `✅ GEX map is back (built HH:MM ET)` notice closes it (superseded 2026-11-05: both now live on the day card)
  (`notify.fmt_recovered`); a second outage the same day alerts again.
- **Phantom ERROR lines** (`src/common/logging.py`): the noise filter's *"(suppressed N further
  repeats)"* line took the level of the record that ended the run, so a run of INFO lines (the
  ledger's `no-op, discarding run row`) followed by any error logged as `ERROR src.ledger.ingest`.
  It now logs at the suppressed run's own level.

**Left unchanged then.**
- **The spreads book was close to inert — floor lowered, unvalidated.** Across ~120 armed checks
  (13–21 Oct) the best credit at the nearest eligible strike was $0.23 against the $0.25 floor; the
  only trade was the baseline book's on 15 Oct. **On 2026-10-21 the operator lowered
  `selection.min_credit_pct_of_width` from 0.05 to 0.03 ($0.25 → $0.15 on a 5-wide) in the private
  `config/spreads.yaml`** (the committed example still ships 0.05). By the logged credits that
  passes 17% of armed checks (19 of 110, on 6 of 7 sessions) instead of none. It is **not
  backtested** (ThetaData was down and `data/spreads_bt` empty): round-trip commission is ~$0.026/sh,
  17% of a $0.15 credit against 10% of $0.25, and Claude's 15 Oct skip put the break-even win rate at
  94.9% for a ~$0.14 credit while simple 2×-stop arithmetic gives ~78% — the gap is what the backtest
  must settle. Judge it on the paper book's and the baseline book's expectancy after costs; revert to
  0.05 if negative. The 0.15 delta cap, 1× expected-move distance and wall buffer are unchanged.
- **GOOGL put roll: about ten timed-out attempts before it filled** (20 Oct 00:48 – 21 Oct 02:18
  SGT; order 149 filled at a 0.40 net credit once the combo's natural net credit rose to 0.25). The
  walk's floor is 80% of the approved credit (`risk_limits.yaml → min_live_premium_ratio`), above
  the 0.05–0.25 the market paid for most of that time, so the system waited for a tighter combo
  instead of conceding the credit. Working as designed; the cost is a 5-minute combo order about
  every 30 minutes and log noise. The chain has since hit `roll_limit_reached`, so the GOOGL puts
  are now set to be assigned.

**Restart required** — the daemons do not hot-reload; `./ibkr restart` for the spreads fixes to
take effect.

Tests: `tests/test_spreads_chain.py` (a close-first/last-later subscription, the GEX chain on
that subscription, no-last-print still `None`), `tests/test_spreads_service.py`
(`make_ib` drops the 1102 account-summary request; one alert and one all-clear per map outage),
`tests/test_spreads_notify.py` (`fmt_recovered`), `tests/test_logging_noise_filter.py` (summary
level; Error 322 at INFO).

---

## Built (2026-10-19 — web overhaul Part 2: Trades, who approved each trade, the spreads picks route, the Roll card)

`docs/superpowers/plans/2026-10-19-web-overhaul-2-trades.md`, revised by the operator the same
day: on FULL autonomy the system approves and sends nearly every trade itself, so `/trades` leads
with what happened, not with an empty queue.

**Built:**

- **`/trades` recomposed** (`web/features/trades/`). The strategy switcher also picks the views: the
  wheel (All, CSPs, CCs) gets Proposals, History and Assessed; Credit spreads gets Spreads only. The
  view lives in `?view=`, History's day in `?day=`, beside `?strategy=`. With no `?view=` the page
  opens on Proposals when a proposal in the strategy waits on you and on History otherwise, decided
  once per visit. Retired names (`?view=working`, `?view=decided`) open History. The controls strip
  left the page (the bot card has Halt, Resume, the rung and roll mode); the "not draining
  commands" warning stayed above the view.
- **History** is one New York day at a time: In flight (the cards you approved here with their
  receipts, then working orders), Traded (Home's trade cards from `GET /pnl/day`) and Not traded
  (approvals raised that day that expired, were rejected, or were approved and then had their order
  cancelled or rejected). Previous and next jump to the nearest day with wheel activity.
- **Who approved each trade is recorded and shown.** The one schema change is the nullable
  `approvals.decided_by` (`system`, `web` or `telegram`), added through `_ADDED_COLUMNS` with no
  backfill and written where an approval is decided: the entry auto-queue and the roll pipeline on
  FULL (`system`), the command drain's indirection (`web`), `_process_button`'s default
  (`telegram`). The API exposes it on `ApprovalSummary` and on `/pnl/day`'s opened and rolled
  cards; the page says it in words ("Approved by the system"). It is a display record: nothing in
  `src/engine/`, `src/strategies/` or `src/execution/` reads it
  (`tests/test_approval_decided_by.py::test_the_trading_path_never_reads_who_decided`).
- **Rolls say what they roll.** `ApprovalSummary.roll_from` (the buy-back leg and the mids the roll
  was priced at, from the frozen snapshot) and `fill_price` on the same model. A roll's title, card,
  History row and detail page name both legs and sum to the net at those quotes, labelled as the
  quote, never a fill; `source` is `roll` whenever the snapshot says so, even after the candidate
  was pruned.
- **The spreads view, trade-first, over `GET /spreads/picks`** (read-only, through
  `src/api/spreads_db.py`): the day's spreads by book (paper and baseline side by side from
  1024px, shadow when it has rows), each paper spread carrying "The menu Claude saw" (the lettered
  menu, Claude's pick, what was sent, Claude's reason labelled as Claude's view) and every other
  pick under "Other picks". A stored menu that no longer parses says so and never breaks the day.
- **The approval detail page restyled** (the trade with its stub, Claude's review, the decision in
  its own column, who decided, a roll's two legs). The ideal zone no longer plots a premium on a
  strike axis: the strike is set against the strike zone and the premium against the least credit
  worth taking, as two sentences.
- **Propose a roll moved to the short option's own page** (`features/position/RollCard`: the alerts
  the monitor fired on that contract, Claude's stored view labelled, then the unchanged
  confirm-then-receipt flow, lifted out of `ShortsRow` into `useRollProposal`). Home's position
  rows carry a "Roll alert" word so the at-a-glance signal the Shorts table gave is not lost.
- **Assessed restyled** (a card per symbol, stage counts in words, Promote secondary, scoped to the
  strategy). The da-vinci finish moved the unknown hatch off whole sentences onto a small mark
  beside the words.
- Every order intent still goes through `DecideControls` → `ConfirmAction`; the protected files are
  byte-identical to `main`. No new colour, font, radius, elevation or token.

**Done (restarted since; the column exists and new approvals carry it):** `./ibkr restart` twice over. The API process serves `GET /spreads/picks`
and the new fields only after a restart, and the trading service (`approval_service`, the scan
loop, the monitor) writes `decided_by` only after one; until then new approvals read only
"Approved". The column is added by `init_db`'s `_ensure_added_columns`, and the API process never
runs `init_db`: `approval_service`, the monitor and the scripts (for example
`python -m scripts.healthcheck`) do. If the API is restarted onto this code before one of those has
migrated `data/income_system.db`, the approvals reads and `/pnl/day` answer 500 until the column
exists (seconds, under `./ibkr restart`). Restart the trading service first, or run
`python -m scripts.healthcheck` once, then the API.

**Known limitations (Part 2):**

- Approvals decided before the column existed, or before the trading service was restarted onto
  it, read only "Approved" (or "Rejected"): the decider is never guessed from timestamps.
- An in-flight roll order carries no option right, so it shows only under All, not under CSPs or
  CCs.
- Shadow and baseline spreads have no position page; only paper-book spreads link to one.
- The "Roll alert" word shows for any alert ever fired on that contract, not only an open one.
- A working order cannot be cancelled from the web until order control is built (its own track, after Part 4); History says it
  is cancelled in IBKR.
- The raw order and fill lists (`OrdersTable`, `FillsTable`) were unmounted until Part 3; they are
  now mounted on Activity, Fills and orders.
- The legacy files this part unmounted (`ApprovalsList`, `ApprovalCard`, `ShortsTable`,
  `ShortsRow`) were deleted in web overhaul Part 4 (Task 7); their decide-flow and roll-flow tests live on
  `DecideControls` and `RollCard`.
- The approval detail and Assessed pages state times in labelled UTC; Trades states New York clock
  times. A disabled quiet button (History's day arrows at the end of the range) draws as a filled
  circle; the proposal to keep it transparent waits on the operator (`web/DESIGN.md` Open Decisions).

---

## Built (2026-10-15 — headless call weight: slim `claude -p`, fewer calls; Haiku audited and not adopted)

**Why.** `claude -p` calls used 28% of a 5-hour session window, and the session limit was hit three
times in three days (13 Oct 05:29, 14 Oct 19:08, 15 Oct 01:29 SGT). Rebuilding the breakdown from
Claude Code's session transcripts (77 billed headless calls, 9-15 Oct; 36 more were rejected by the
limit): **~95% of every call's tokens were Claude Code's own ambient context, not the prompt.**
A roll prompt is ~1,100 characters (~0.5K tokens with the system prompt) and each roll call carried ~40K tokens, because
`runner.py` launched `claude` from the repo with the interactive session's skill list, the 35K-char
`CLAUDE.md`, `MEMORY.md`, the claude.ai MCP tools, the superpowers hook and every tool definition.

| Call | Billed | Context tokens | Share | Per call |
|---|---|---|---|---|
| Scan review | 25 | 1.20M | 37% | 48K (prompt ~10K; in the AVGO review 48% of it was other tickers' history) |
| News thread | 25 | 1.01M | 31% | 40K (prompt ~1.6K) |
| Roll review | 24 | 0.94M | 29% | 39K (prompt ~0.5K) |
| EOD journal, spreads picker | 3 | 0.12M | 3% | 39-40K |

**Measured (CLI 2.1.295), a "reply OK" call:** production 37,663 tokens → clean cwd 27,105 → +`--strict-mcp-config`
22,443 → +`--disable-slash-commands` 11,426 → +`--setting-sources project` 6,776 → +`--tools ""` and a short
`--system-prompt` **635**. Real prompts replayed through the production parsers: roll 40K → 1.2K,
news 41K → 2.2K, AVGO scan review 48K → 11K (→ **6.1K** with its irrelevant history filtered out), all parsed with the same
recommendation. Projected for a week like 9-15 Oct (scan 25 × 6.1K, news 25 × 2.2K, roll ~6 × 1.2K, other 3 × ~3K):
**3.27M → ~0.22M context tokens (−93%)**, before review reuse. End to end through the real runner: a roll call 1,124 tokens
($0.011 notional, was $0.14-0.18), a one-candidate scan review ~5.2K tokens (≈$0.03 on Sonnet). In dollars: $10.02 for the 83 logged calls,
10-15 Oct, ≈ $1.28 a week after the changes on Sonnet.

**Changed.**

- **Slim command** (`cli.build_cmd`, shared by `runner._build_cmd` and the spreads picker): the flags above plus
  `--no-session-persistence`. `claude.slim_context: false` restores the old command and cwd — the kill switch
  if a CLI update changes what a flag means. **No transcripts are written any more**; `scripts/claude_usage.py` is the record.
- **Clean workdir** (`claude.workdir`, `~/.cache/ibkr-claude`): validated absolute and outside the repo, because
  `claude` walks up from its cwd and would reload `CLAUDE.md`. The runner creates it on demand.
- **Model per call kind** (`claude.review_model`/`roll_model`/`eod_model`, `""` = `claude.model`; news keeps `news.llm.model`):
  the setting exists, **every kind stays on Sonnet** — Haiku was audited and not adopted (below).
- **Info alerts are facts only** (`claude.review_info_alerts: false`): delta drift, loss multiple, DTE and assignment
  risk carry no buttons; a strike breach used to fire that alert *and* the decision card, two calls in the same
  minute. The decision card still gets its review. The alert no longer says "Claude review unavailable" when
  the skip is deliberate (`review_skipped`).
- **Scan prompt history** is now only the reviewed candidates' own tickers (`strategist.build_prompt`).
- **Review reuse** — see the S5 row.
- **A usage limit is not retried** (`cli.is_usage_limit`, from the real envelope: `is_error`,
  `api_error: "usage_limit_reached"`, `api_error_status: 429`). The earlier "limit shape unverified" caveat in the
  Ollama-fallback entry below is closed.
- **`claude usage:` log line per call** (`kind`, `model`, `ctx`, `out`, `cost`) and `python -m scripts.claude_usage`
  (`--since`, `--by-day`): totals by call kind, deduplicated across `system.log` and the per-process logs.

**Haiku audited, not adopted.** A first check (parses, every number present in the prompt, verdict agreement, one blunt
adversarial headline) passed Haiku, but it cannot see a sentence that overstates, understates or invents something. A
second, **blinded** audit did: fresh Sonnet and Haiku outputs on the same 8 real scan prompts and 18 real news prompts,
judged by Opus in random A/B order for hallucination, overstatement and understatement; every flagged quote was verified
to exist in the output, and every major flag plus all of Haiku's scan understatement and hallucination flags were read by hand.

| Outputs with at least one… | Scan (8): Sonnet | Haiku | News (18): Sonnet | Haiku |
|---|---|---|---|---|
| understatement | 3 | **8** | 3 | 4 |
| hallucination | 1 | **5** | 11 | 12 |
| overstatement | 5 | 3 | 13 | 14 |
| major issue | 1 | **2** | 4 | 3 |
| judged the more misleading | 1 | **7** | 8 | 7 (3 equal) |
| cost per call (notional) | $0.035 | $0.0026 | $0.0097 | $0.0011 |

- **Scan: Haiku understates, systematically.** Of 8 outputs it dropped the deterministic "spot is X% on the wrong side of the
  action level — less cushion than the zone assumes" warning in 4 and the below-50d/200d downtrend or high-vol regime in 4, missed
  existing same-ticker exposure (prior fills in its own history) in 7, wrote that a cash-secured put "caps upside" in 4, and quoted collateral of
  **$19,250 for five $192.50 puts (it is $96,250)**. Sonnet erred once too ("only 3 of the 300 held shares are covered" for
  3 contracts = 300 shares). On the AVGO put both said SELL · 70%; only Sonnet said a 1σ move (~$20) reaches a strike ~$10 below spot.
- **News: no aggregate difference, and neither is clean.** Haiku read VIX/VIX3M = 0.93 as "inverted, near-term stress" in 2 of 18
  (0.93 is contango; Sonnet read it correctly). Sonnet instead supplied unsupported causes for market moves ("defensive rotation drove
  the move"). `src/news/grounding.py` checks numbers and evidence ids, **not causal or interpretive claims**; that gap exists on Sonnet too.
- **Roll** (earlier check): Haiku read the leveraged-ETF proposal ("never rolled; the 2× loss-line buyback remains the exit") as *close*
  3 of 3 times while saying "I agree". **EOD journal**: 2 samples, one call a day. **Spreads picker** (Opus) and the **research summary**
  were not assessed.
- **Not worth it anyway.** Haiku uses no fewer tokens (it wrote 2.7× more output on scan, 4.4× on news); it is ~9-14× cheaper per call.
  After the slim call the whole week is ≈ $1.28 on Sonnet against ≈ $0.25 on Haiku: about $1 a week for the risk above.
- **Limits of the audit:** the judge is an LLM (its flags are opinions, though its quotes were checked); one sample per prompt, no run-to-run
  variance; I did not read every minor Sonnet news flag.

**Known limitations.**

- The flags are measured on CLI 2.1.295 and `--setting-sources project` / `--tools ""` are CLI behaviour, not a
  contract; `claude.slim_context: false` is the way back. `--setting-sources project` also skips your *user-level*
  `~/.claude/settings.json` (hooks, plugins, and any `env` block): sign-in is unaffected (verified), but a variable set only there will not reach headless calls. A bucket edge can flap a fingerprint, bounded to two
  reviews by the log. The scan prompt itself is still ~10K tokens (universe context ~6.8K characters each call).
- The spreads picker and the research summary keep their models; interactive Claude Code sessions draw on the same
  5-hour pool and carry the same ambient context on every turn — not touched here.
- **Operator:** merge, then restart `./ibkr` — running daemons hold the old code (15 Oct 23:02 calls still cost $0.17).
  No config edit is needed: every new `claude.*` key has a code default equal to the template, and `news.yaml` is unchanged (Sonnet).

## Built (2026-10-15 — Ollama fallback for every `claude -p` call)

Every AI path now falls back to the local Ollama model when `claude -p` cannot answer (the 5-hour
and weekly usage limits, a missing CLI, an error envelope, unparseable output) — **never on a
timeout** (the scan-cycle budget is spent). One rule, `src/claude/cli.py::should_fall_back`.
Spec `docs/superpowers/specs/2026-10-15-ollama-fallback-design.md`, plan
`docs/superpowers/plans/2026-10-15-ollama-fallback.md`.

- **Wheel** (`runner.py`): the CLI helpers return `(value, error)`; `claude.backend: cli_then_ollama`
  (now set in the private `settings.yaml`) falls back for review, roll and EOD journal. `_run_cli` is now `_run_cli_outcome`.
- **News** (`news.llm.backend: cli_then_ollama`); **summary** (`research.summary.backend:
  claude_cli_then_ollama`, `chain.py`); **spreads picker** (`spreads.ai.ollama_fallback`, default
  true; third step after the Opus call and Sonnet retry, recorded as model `ollama:<model>`).
- The launcher and healthcheck probe Ollama when any of those paths can reach it.
- **Known limitations:** Ollama's answers come from a much smaller model (`qwen3.5:4b`); a summary
  Ollama wrote stays cached 24 h after the limit resets; there is no shared cooldown, so a limited CLI
  is retried (1-4 s) on every call; news' `cli_then_ollama` no longer falls back on a timeout. The
  real usage-limit failure shape and the spreads pick on `qwen3.5:4b` inside ~40 s were unverified then.
  **Checked 2026-12-30:** the limit was hit on 2026-11-18, 11-19, 12-01, 12-09 and 12-15; each call was recognised as `usage_limit`, not
  retried, and on 12-15 the candidate review and the EOD journal went to the local model. Its four spreads picks took 16 s at most. Operator: restart `./ibkr` to pick up the config.

## Built (2026-10-15 — web Home follow-ups: Done today, the realised calendar, position pages, search, a settable income target)

Five changes the operator asked for after web overhaul Part 1
(`docs/superpowers/plans/2026-10-15-web-home-followups.md`, whose Progress log has every commit,
gate and ruling).

- **Done today (Home).** The day's executed trades as cards in the proposal card's anatomy, with
  All / Opened / Closed / Rolled pills, under Needs you from 1024px and under Positions on a phone.
  Every card sums its whole trade in a stub (opened: premium, commission, return on what is held,
  a year; closed and rolled: premium collected, bought back, commissions, realised P&L). Closed and
  rolled cards say why: the close reason stamped on the buy-back fill, the roll policy's logged
  decision and trigger, the roll terms, with Claude's stored view labelled as Claude's. A roll is one
  card, paired on its combo order id. `GET /pnl/day` (`src/reporting/day.py`); spreads included.
- **Income target on More.** None, a fixed amount, a percent of the account's value, or a percent
  of an amount you name; `set_income_target` command, `system_settings.income_target`,
  `GET /pnl/target`. A web setting wins (an explicit "none" beats the config), and
  `web.monthly_income_target_pct` remains the fallback. The pay card links to More when there is none.
- **Position pages.** Each Positions row opens `/positions/{underlying}/{slug}`: the underlying's
  chart with the strike (or cost basis) drawn across it, the initial trade and how it ended (the same
  card as Done today), a Now card from the snapshot, and the headlines directly under the chart.
  `GET /portfolio/positions/{underlying}/{slug}`, `GET /research/{symbol}/headlines`.
- **Positions search.** Ticker or contract, commas for several names; the chips' counts follow it.
- **Realised calendar.** A calendar button replaces "Chart by TradingView" at the end of the chart's
  range row: each day's realised P&L for a month, a month total, and a tapped day's closes.
  `GET /pnl/calendar`. The chart library's licence link moved to a Credits card on More.

**Known limitations (Home follow-ups):**

- (The restart this entry owed was done; an income target has been saved through the web since.)
- The calendar and Done today read the system's own fills and the spreads book. Share sales, manual
  trades and anything the system did not place are not in them (they live in the trade ledger);
  the calendar says so. A day nothing closed is blank, not flat. Realised P&L follows the wheel's
  convention: an assigned put realises its premium, the shares' gain or loss waits in the basis.
- Done today shows today (New York) only; earlier days are reached through the calendar. An expiry or
  an assignment on the day is listed under Closed although it is not an execution.
- A roll's "Claude's view" appears only when a roll alert row stored one; a roll with no logged
  decision says the log was not found rather than inventing a trigger. The new leg of a roll is
  repeated on the position page of its own contract, not on the rolled card.
- The position page's chart is daily closes over 1M, 3M, 6M or 1Y (the research bars endpoint); a
  position the system did not open shows no initial trade. Headlines come from the keyless news
  provider and are an empty list when it is unreachable.
- The calendar is account-wide, not scoped by the strategy switcher (the hero is account-wide too).

## Fixed (2026-10-15 — `/resume` re-halted at once; rolls blocked by a breaker halt; roll-mode setting)

**What the 14–15 Oct logs showed.** (1) The daily-loss breaker tripped on a $25K mark-to-market
loss; `/resume` (web and Telegram) cleared the flag and the next 30-second poll re-measured the same
loss against the same prior-EOD baseline and halted again, for as long as the loss stood. (2) The
roll fix of 2026-10-14 (`cf379c6`: leveraged ETFs roll, the loss line rolls first, rolls run on
FULL autonomy) never ran that day: the main checkout sat on `feat/web-overhaul-1` until 23:30 SGT
and every daemon had started at 21:23 from that branch, which lacks the commit — hence the
"Leveraged ETF: never rolled" text, a GOOGL roll left PENDING, and TQQQ puts bought back with no
roll attempt. **Daemons do not hot-reload: restart them (`./ibkr restart`) after any merge or
branch switch.** The fix itself was already on `main`.

**Changed.**
- **`/resume` on a breaker halt records an acknowledgement** (`system_settings` key
  `breaker_ack`, one ET day). The next evaluation stores the loss/drawdown level the operator
  resumed through; the breaker halts again only after a *further full threshold* of loss
  (`daily_loss_halt_pct` × net liq, or `drawdown_halt_pct` × high-water mark), or on the next ET
  day. An operator `/halt` → `/resume` acknowledges nothing. New
  `circuit_breakers.evaluate_breakers` (called by `process_queued_orders`) holds the rule;
  `mark_based_loss` / `drawdown_breached` keep their old contracts.
- **The mark-to-market loss now counts what today's closes realized.** It used to sum current
  `unrealized_pnl` against the prior snapshot's, so a closed position's unrealized dropped out of
  the sum (a profit-take read as a loss, a loss exit as relief). `_mark_delta` compares like for
  like and prices a vanished position from today's `close:` buy-back fill against the snapshot
  mark. **Limitation:** a position that vanished with no `close:` fill (a roll, an assignment, an
  expiry, a manual trade) counts as neutral, and one opened and closed within the same day is
  missed.
- **A circuit-breaker halt no longer blocks rolls.** `process_queued_orders` runs a rolls-only pass
  while halted with source `breaker` (the re-gate and `execute_roll`'s send-time checks are
  unchanged; new entries stay blocked), and `may_auto_roll` ignores a breaker halt. An operator
  `/halt` still blocks every roll.
- **Roll mode (web Bot controls and the `/trades` controls strip).** `set_roll_mode` command →
  `system_settings` key `roll_mode`: `auto` (default; a roll the policy picks is approved and
  queued without a tap when the autonomy rung allows) or `propose` (left PENDING for an Approve
  tap). `GET /options/controls` returns `roll_mode`. Moving to `propose` applies at once; moving to
  `auto` is click-through confirmed. No Telegram command.

Tests: `tests/test_breaker_ack.py` (new), `test_command_schemas.py`, `test_api_controls.py`,
`web/components/options/RollModeControl.test.tsx`.

## Changed (2026-10-14 — 13 Oct log review: rolls, EOD report, spreads thread, news digest)

From the 2026-10-13 session's logs. Operator rulings in quotes.

- **Leveraged ETFs roll** ("roll on leveraged products allowed"). `roll_policy.decide` no longer
  short-circuits TQQQ/SOXL/UPRO/DPST/LABU/TSLL to `hold:leveraged_etf_no_roll`; the monitor
  no longer skips the fetch. They follow the same tree: a breached would-own put rolls for a
  net credit, else is assigned.
- **The loss line rolls before it closes** ("prefer rolling over closing in a loss; if there
  are no viable rolls, then reluctantly close"). The leveraged 2× loss exit
  (`profit_take.check_loss_exits`) asks `evaluate_roll(on_no_roll="close")` first; it buys back
  only when no roll qualifies, the Rules Engine refuses it, it was rejected or expired, or a
  roll order for that short already failed today (`roll_failed_today`). 13 Oct: the SOXL $130P
  was bought back at 2.4× (−$1,604) with no roll attempted. A put on a name we would not own
  also rolls when it can, closing only when it cannot.
- **Rolls run on FULL autonomy** ("it should roll on full autonomy"). `queue_roll_candidate`
  writes the approval APPROVED with its QUEUED order when `may_auto_open` — the entry
  auto-queue's shape; the approval-queue re-gate and `execute_roll`'s send-time check still
  run. Other rungs still wait for Approve. Rolls are exempt from the daily new-entry cap
  (`max_auto_trades_per_day`) — same size, no new exposure. The kill switch still blocks them.
- **EOD report rebuilt** (`orchestrator/eod_facts.py`). The unrealised Δ read the calendar day
  before, so every Monday and every day after a missed EOD showed the whole unrealised figure
  as the change (13 Oct: −$2,362, really +$6,635 since Mon 12 Oct; 12 Oct's EOD hung ~9 h with
  the Gateway flapping and was killed). The baseline is now the previous session's journal row,
  else the last intraday snapshot before today. The report lists every open / close / expiry /
  assignment with its P&L, the day's roll decisions, movers by change since the baseline (not
  lifetime unrealised), and a "Before <next session>" block (high-impact macro prints, shorts
  in the money or expiring within a week, earnings for held names). The journal prompt
  carries the same facts. The old "Tomorrow: N names (unchanged)" line is gone.
- **Spreads thread** — one day card per session edited in place (levels, plan as bullets,
  trades, live status) instead of seven map posts, a plan post and per-side "nothing to sell"
  posts; HTML event messages for opens, closes, picks, alerts and the EOD. The day plan runs
  Opus at **medium** (`spreads.ai.brief_effort`). The card's message id is in memory only: a
  restart posts a fresh card.
- **News digest truncated** — `render.split_message` hard-sliced a >4096-char section inside an
  `<a href>`; Telegram rejected the chunk and the rest of the 13 Oct close digest never posted.
  Splits now fall on paragraph/line/word boundaries and re-balance open tags across chunks.
  News LLM backend ships as `cli` (claude -p only, no Ollama fallback).
- **Log noise** — "Unknown contract" / "Error 200" for option strikes IBKR never listed (2,301
  lines on 13 Oct) are dropped by the logging noise filter; the contract cache's `qualify:` line
  already counts them.

**Closed 2026-12-30 (overtaken):** the floor was lowered to 0.03 on 2026-10-21, 3 paper and 37 baseline spreads have traded since, and the operator has paused the book (`enabled: false`) since 2026-12-22; when it runs again it trades shadow only until the backtest passes. As written then: spreads have never traded since go-live — on 13 Oct every armed check failed the
$0.25 credit floor (`min_credit_pct_of_width: 0.05`) against the 0.15 delta cap and 1× EM
distance on a ±1.2–1.9 point expected-move day. Needs a backtest-backed floor change, not made
here. The info-only roll alerts (delta drift) still carry a Claude "roll" recommendation that
can read as contradicting the deterministic policy.

---

## Built (2026-10-14 — web overhaul Part 1: the payslip design system, the new shell and Home)

Plan: `docs/superpowers/plans/2026-10-13-web-overhaul-1-foundation-home.md` (its Progress log has every
commit, gate and ruling). Visual authority: `web/DESIGN.md` (ratified by the operator on
2026-10-14).

**Built:**

- **Design system.** Light by default, dark and follow-OS by choice (no flash: `THEME_INIT_SCRIPT`),
  Hanken Grotesk and Red Hat Mono, sage paper / white cards / ink, lime only where tapping does
  something primary. The old semantic token names were re-pointed, so every legacy page reskinned.
- **Navigation.** Home, Trades, Portfolio, Activity, Research, News, More (rail from 768px, a
  five-tab bar on phones). Old URLs redirect with a 307 (`/options` → `/trades`, `/options/:id` →
  `/trades/:id`, `/pnl` → `/activity`, `/universe` → `/research/universe`). The bot card (rail foot,
  More on phones) opens Bot controls: one-tap halt, typed RESUME, confirmed rung changes, unchanged.
  A halted wheel shows a global banner, which says an order approved while halted is held and may
  still go out after a resume (neither approval path reads the halt; `process_queued_orders` holds
  the order and re-gates it if its approval has not expired). **`GET /nav` is no longer read by the web** (removed in
  Part 4, Task 3).
- **Home (`/`).** Strategy switcher (`?strategy=`), the account-value hero with a scrubbable,
  keyboard-operable chart and range chips (a "Delayed" flag word and the age when, in market
  hours, its headline is older than the positions card's 30 minutes; market holidays and early
  closes are not known to the web, so a holiday, or a half-day's afternoon, reads as delayed), the collapsible month's pay stub against
  the income target (`web.monthly_income_target_pct` until one is set on More), positions with status words (wheel and spreads), and on desktop
  the "Needs you" proposal cards whose Review opens the review sheet: the existing
  `DecideControls` → `ConfirmAction` flow, LIVE second confirmation included.
- **Read-only API.** `GET /portfolio/value` (`src/reporting/account_value.py`), `GET /pnl/month`
  (`src/reporting/pay.py`; premium in the month sold, buybacks in the month bought, commissions by
  side via the additive `PnlLeg.open_commissions`), `GET /spreads/positions` (`src/api/spreads_db.py`,
  `mode=ro`, never `src.spreads`). The API still writes exactly one table.

**Deferred at Part 1 (Part 2 was built 2026-10-19, Part 3 on 2026-10-28, Part 4 on 2026-11-05; see above):** Trades recomposed (strategy switcher, Proposals / Working / Decided /
Assessed / Spreads segments, full-width proposal cards, the spreads menu-and-pick view, "Propose a
roll" on position rows); Portfolio and Activity (positions / campaigns / expiry calendar on the new
rows; Pay / Ledger / Fills and orders / System); Research, stock page, Universe, News, Explain and
More restyled. (Built in Parts 2-4: `GET /nav` was removed in Part 4; folding the legacy
`components/<domain>` folders into `features/` was cut, so `components/` keeps its folders and new code goes in
`features/`.)

**Known limitations (Part 1):**

- The protected safety controls keep their legacy look inside the new sheets: `DecideControls` /
  `ConfirmAction` (bordered `rounded-sm` Approve / Reject, the LIVE dialog) and `HaltControl` /
  `AutonomyControl` (bordered Halt, a native rung select). Kept on purpose (operator ruling 2026-11-07, recorded as a `web/DESIGN.md` exception).
- On a phone Home shows a proposals banner that links to Trades; the review sheet opens from Home
  only on desktop (the "Needs you" column is from 1024px).
- The sheet closes instantly (no 180ms exit; an open decision in `web/DESIGN.md`).
- Legacy pages (Trades, Portfolio, Activity, Research, News, Ledger, Explain) keep their old layouts
  under the new tokens until Parts 2-4; about 30 of them set small `n/a` text in the unknown grey,
  which the operator darkened to `#61685d` on 2026-10-14 (5.20:1 on paper, 4.72:1 on pressed sage,
  AA) so it no longer waits on that restyle. Desktop system health (monitor, research worker,
  providers) now lives on More, not in the rail.
- Deferred review minors. **Resolved 2026-12-30:** fixed are the year-0000 month (now 422), an unreadable row in `data/spreads.db` (now "unavailable", not a 500), the hero's range error and empty 1D range, the sub-cent change, the negative day count, `Meter`'s `NaN%` and the halt receipt's wording. Accepted as they are: partly closed spreads reach
  the pay stub only at their final close, and `/pnl/month` reads at most 5,000 spread rows; a roll is recognised by its source
  only; the pay card's meter sits inside its toggle button (not announced as a progress bar) and
  the card keeps the previous strategy's figures while the next loads; a vitest mock of
  `@/lib/api` without `ApiError` has flaked once (rerun once; report if it recurs).

---

## Bugs fixed (2026-10-13 — 2026-10-12 RTH: wheel halted all day unseen, spreads checks silent)

- **The wheel's drawdown breaker compared an SGD high-water mark against USD net liq.** The
  HWM (`nlv_high_water_mark`, S$1,044,124, set 2026-10-06) predates `099fd0a`, which made the
  account snapshot report USD. Against US$786,836 it read as a $257,288 (24.6%) drawdown, so the
  first execution pass with a queued order (09:39 ET) tripped `/halt`; it tripped again 15 s
  after `/resume`, and every 15-min cycle then logged `execution halted — skipping new-entry
  scan`. The HWM now lives under `nlv_high_water_mark_usd`; the old row is never read, and the
  first USD reading re-seeds the mark (the real USD drawdown since 2026-10-06 was ~3%, under the
  10% cap). The halt itself is persisted: send `/resume` once the service runs the fix.
- **An armed spreads check with nothing to sell said nothing.** The trigger armed all day and
  the SPY chain was fetched every 5 min, but no strike past the action-zone boundary cleared
  both `short_delta_max` (0.15) and the `min_credit_pct_of_width` floor ($0.25 on a 5-wide),
  so `select_menu` returned nothing and `_entries` returned without a log line, a candidate row
  or a message. `selector.why_nothing` now explains the side (the boundary and what built it,
  then the nearest strike's credit against the floor, or the checks every strike failed); the
  service logs it at INFO on every such check and sends it on Telegram once per side per ET
  day. **Known limitation:** with a 1.0 × EM boundary, a 0.15 delta cap and a fixed $0.25
  floor, a 0DTE SPY spread rarely qualifies once the straddle shrinks after the first hour —
  only one candidate was recorded across 2026-10-09 and 2026-10-12. The selection tunables are
  the operator's call (the backtest decides); the new message shows how far off each check is.
- **A breaker halt hid behind "Scan started".** Each 15-min cycle posted `🔄 Scan started`
  before its halt check, then skipped the scan in the log only, and the watchdog's `scan_loop`
  check is deliberately quiet while halted, so after the single trip alert (main chat only) the
  session looked busy and did nothing. A halted cycle now posts `⏸ Scan skipped — execution
  halted: <reason> … /resume`; the breaker's alert also goes to the scan thread; and `set_halted`
  records who halted (`execution_halt_source`: `operator` or `breaker`), so the watchdog's new
  `halt` check re-alerts during RTH every `realert_minutes` while a breaker (or unknown-source)
  halt stands. An operator `/halt` stays quiet, as before.

## Bugs fixed (2026-10-13 — the wheel's adjusted cost basis; per-lot covered calls not built)

- **`mark_campaign_assigned` divided the campaign's premium by 100, not by the shares
  assigned.** Right only for a one-contract wheel. MARA (10 puts at $0.37, $370 in all) was
  stored at an adjusted basis of **8.30** instead of **11.63**, so the covered-call gate would
  have passed strikes from $8.30 — calls that sell below the real cost. The basis is now
  `strike − premium / (assigned contracts × 100)`, and the assignment (leg, strike, shares,
  premium of the legs before it) is recorded in the campaign's `payload`.
  `campaigns.repair_assigned_bases()` runs from `init_db()` and rebuilds rows the old formula
  wrote (MARA → 11.63 on the next start; dry-run on a copy of the live DB confirmed it).
- **The gate applied the newest campaign's basis to every share.** It now uses one basis for
  the whole position: IBKR's average cost less the premium of legs rolled or bought back before
  each assignment, over every open assigned campaign, spread across all shares held. IBKR's
  average cost already nets the assigned put's own premium (MARA: 11.6375 = 12 − 0.37 +
  commission), so subtracting the campaign's whole premium from it would count that premium
  twice. The web portfolio page renders the same number through the same pure function.
- **Per-lot covered calls: researched, deliberately not built.** Every current holding is a
  single lot (AMD, BAC, GOOGL, MARA, NVDA, SOXL), so per-lot and aggregate give identical
  answers. A covered call is not tied to a lot — on assignment IBKR delivers shares by the
  account's lot-matching method (FIFO default; Specific Lot is editable until 20:30 ET, and
  IBKR does not document that it applies to assignments), so per-lot strike rules would not
  control which shares go. For a Singapore tax resident who is a US non-resident alien, lot
  choice generally has no tax effect (verify with an adviser). Basis is a sunk cost; writing
  below it is an explicit choice already available through `covered_call.min_strike_vs_basis`.
  Revisit if holdings come to span several lots at very different prices and IBKR confirms
  specific-lot delivery on assignment.

## Built (2026-10-12 — Claude picks the daily credit spread)

Spec: `docs/superpowers/specs/2026-10-12-spreads-claude-picker-design.md`; plan: `docs/superpowers/plans/2026-10-12-spreads-claude-picker.md`. Ships `spreads.ai.enabled: false`.

- At 09:31 Claude writes a day plan (bias, risk flags, skip conditions, preferred distance). When the entry trigger fires, the service builds a menu (one strike inside the baseline pick, the pick, up to two further out), gates and sizes every item, and Claude returns a letter or `skip` (Opus/high for both calls by default, retried once on Sonnet/high on a `cli_error` such as a usage limit; ~16 s per pick when measured). The chosen spread is re-quoted and re-gated before the executor. A failed or off-menu reply trades the baseline item.
- A simulated `baseline` book always takes the deterministic pick, gated on its own capital and limits; both books take at most one spread per trigger episode. A skip stands until the trigger re-arms; at most `ai.max_pick_calls_per_day` (4) calls a day.
- Every pick is recorded with its menu, the conditions it saw, the prompt and the raw reply (`spread_picks`). `python -m scripts.spreads_report --mode paper --compare` compares the books by decision type and by condition (regime, move size, gap, VIX, trend, event, side, plan bias); `--day` shows one day in full; `--csv` exports every decision. `--compare`/`--day` read `--mode` (default `shadow`), so paper users pass `--mode paper`. `--compare` is scoped to that mode's picks and to trades opened since the first pick; a recorded pick with no main-book trade (stale, refused by the send-time re-gate, not filled) is `not_sent`, and `not_sent`/`fallback` decisions stay out of the by-condition tables (they remain in the by-decision rows and the choice distribution, which splits `took_outer_1`/`took_outer_2`).
- Send-path guards: a pick is not sent (recorded `send_rejected`) when the re-quote has no spot (`no_fresh_spot`) or when the pick resolves more than 2 × (`pick_timeout_seconds` + 30 s) after it started (`stale_pick`, e.g. after a Gateway disconnect). A service-side timeout records the real latency. Each book's exits run under their own guard, so a main-book failure cannot stop the baseline book's exits.
- `claude -p` runs from `spreads.ai.workdir` (default `~/.cache/ibkr-spreads-ai`, outside the repo): it walks up from its cwd and would otherwise load the project `CLAUDE.md` into every pick. The menu shows each strike's distance from the gamma flip (`dist_flip_pts`) and the prompt carries HV30.
- New: `src/spreads_ai/` (context, prompts, parse, picker), `src/claude/cli.py`, `src/spreads/menu.py`.

**Known limitations:**
- Paper fills (main book) and simulated fills (baseline) differ; `--compare` prints the fill bias so it can be separated from choice quality.
- The inside strike ignores the expected-move/wall boundary by design (only the delta cap and credit floor apply).
- The comparison needs ~50 decisions (2–3 months at 1–2 a day) before it means much.
- An episode whose whole menu fails the main gate has no pick row; its baseline trade counts only in the book totals.
- A pick in flight when the process restarts is lost without a row; the restarted service asks again on that episode.
- `stale_pick` assumes `schedule.manage_interval_seconds` stays under `ai.pick_timeout_seconds` + 30 s. **Resolved 2026-12-30:** the config refuses to load otherwise.
- With `entry.trigger: always` and both sides offered, a fallback trades the first side's baseline item, which can differ from the baseline book's spread.
- A transiently blocked main book at resolve time consumes the episode and a cap slot.

---

## Built (2026-10-11 — roll redesign: breach-triggered, credit-floored, one roll per chain)

Plan: `docs/superpowers/plans/2026-10-11-roll-redesign.md` (Progress log). Evidence:
`docs/research/2026-10-11-rolling-short-options.md`.

**Why.** The roll subsystem had never produced a roll: 54 roll alerts (2026-05-30 → 10-09), zero
roll candidates, approvals, orders or fills. **The 2026-10-02 entry below that says the delta fix
made roll alerts approvable was wrong in effect** — production kept logging `approvable=False`,
because four independent defects each blocked every roll: the chain fetch built only OTM contracts
inside the entry window (an ITM short was never priced); a 0.10 delta cut inside the 0.20-0.35 band
meant no short under 0.30Δ could roll; the generator allowed $0.50 debits the executor rejected; and
the Approve card never showed the candidate. 47 of the 54 alerts were 21/7-DTE timers on healthy
OTM shorts. The executor could also have closed the wrong short (nearest-dated, not the alerted
one), there was no roll limit, and alerts fired overnight.

**What changed.**
- **Trigger** (`strategies/roll_policy.roll_trigger`): a strike breach (spot through the strike or
  |Δ| ≥ 0.50) within 10 DTE or with ≤ $0.10 extrinsic, or a short call whose extrinsic no longer
  covers the next dividend (`FundamentalStats.dividend_per_share`; switch:
  `events.ex_dividend_assignment_guard`, no longer on the unenforced-key list). Evaluated during
  RTH from 09:45 ET, every 30 minutes while it holds (`monitor/intraday.handle_roll_trigger`).
- **Decision** (`roll_policy.decide`, operator rulings 2026-10-11): leveraged ETF → hold (2× buyback
  stays the exit); put not on `would_own` → Close button; would-own put → roll for a net credit
  (`roll.csp.when_assignable: roll_if_credit`), else assign; covered call → roll up-and-out with a
  debit ≤ $0.25/sh (`roll.cc.keep_shares: true`), else called away above basis / held below it.
- **Construction** (`strategies/rolling.construct_roll`): nearest later expiry, most favourable
  same-or-better strike, net ≥ $0.05 (or the capped debit), |Δ| not increasing, before earnings,
  one roll per chain, ≤ 28 days past the chain's original expiry; every rejection reason-coded.
- **Fetch** (`market_data.get_roll_chain_quotes_async`): the alerted contract + ≤ 18 same-or-better
  targets in 10-line batches — inside the monitor's reserved lines, seconds not minutes.
- **Gates**: a decision-time `validate_candidates` pass (rolls skip the IV entry floors; earnings
  only if the new expiry reaches them; `roll_limit_reached` / `roll_extension_cap` /
  `roll_origin_missing`), the approval-queue re-gate, and the executor's send-time checks from the
  same `RollCfg` (floor, |Δ| not increasing, live greeks in LIVE) — the new leg is no longer held to
  the entry delta band. The executor closes the exact short (`roll_from.con_id`), refuses a changed
  size, walks the combo mid → natural in 3 bounded steps, and attaches both fills to the campaign.
- **Card** (`format_roll_decision`): both legs, net per share and total, roll n of max, breakeven,
  reason and skipped-target counts; Claude reviews the proposal (may agree/disagree, never change).
- **Chain accounting** (`storage/roll_chains.py`): profit-take and loss lines use the chain's net
  credit, not a rolled leg's gross premium.
- **Info-only**: the 21/7-DTE timers, delta drift, IV spike, assignment risk and the non-leveraged
  loss line send alerts without buttons, RTH-gated.
- **Web** `roll_request` runs the same `evaluate_roll(manual=True)`; `no_qualifying_roll` now carries
  the decision. **Offline** `scripts/roll_backtest.py` compares assign / same-strike roll / close at
  a breach (BS at HV30, indicative).
- **Whole-branch review fixes:** the Rules Engine re-checks the roll's economics (floor, debit
  rights, strike direction, contract count) so all three gates enforce one `RollCfg`; the
  ex-dividend trigger applies to ITM calls only and ignores a past ex-date; a roll rejected or left
  to expire is not re-proposed the same ET day; the BUY leg is booked under `roll_from.candidate_id`
  and, without per-leg fills, leg prices net to the combo's actual fill; the chain credit includes
  the buy-back of a short opened outside the system and ignores partial closes of the open leg; the
  config loader warns when `settings.yaml` has no `roll:` block (the operator's private copy was
  updated with the rulings on 2026-10-11).
- Removed: `generate_roll_candidates`, `roll_pipeline.fetch_roll_inputs` /
  `queue_roll_for_approval`, `monitor.roll_defensive`, the mid-chasing roll repricer.

**Not built / caveats.** Every threshold is consensus or judgement on thin, SPY-only evidence (see
the research note); the backtest is BS-priced and models only the same-strike roll. (Answered since: 12 paper rolls have filled at the expected credit; `docs/archive/live-validation-2026-08.md`, Q3.)

## Built (2026-10-11 — close-reason labels and a DTE-keyed profit-take schedule)

From the profit-taking-by-DTE research (2026-10-11): the threshold barely moves expected profit,
closing friction is what decides it, and the system could not tell its own closes apart.

- **Close reason.** Every buy-to-close now records why: `CloseReason` (`profit_take`,
  `loss_exit`, `roll`, `manual`) on `orders.close_reason` and `fills.close_reason`, and
  `PnlLeg.close_reason` on `/pnl/*` legs. `close_short_position` takes it as a required keyword,
  so a new caller cannot forget it. Before this, the close path hard-coded
  `"buy-to-close (profit-take)"` — the 2026-10-02 GOOGL 335P loss exit is stored that way.
  Closes recorded before 2026-10-11 keep `close_reason = NULL`; they are not back-filled.
- **DTE-keyed profit-take.** `scheduler.profit_take_schedule` (default `[]`, so behaviour is
  unchanged) maps strategy + entry DTE to a profit-take %, first match wins, falling back to
  `profit_take_pct`. Entry DTE is the DTE on the ET date of the latest SELL fill
  (`storage/orders.py::position_opened_at`/`entry_dte`, moved out of `monitor/intraday.py`).
  The research suggests a higher target (≈70–75%) for short-dated CSPs and covered calls only
  once measured close cost exceeds ~2% of the credit per side; nothing is turned on by default.
- **Test isolation.** Four monitor tests read the real `data/income_system.db` (a fresh
  worktree failed them on "no such table"); they now use the isolated `db` fixture.
- Not built: a time stop (close at ≥50% once ~21 DTE remain — irrelevant at today's 7–28 DTE
  entries), spread-cost logging, and a backtest sweep of target × entry DTE.

## Fixed (2026-10-11 — News thread card quality, from the first day's posts in thread 4409)

- **Wrong-company headline.** The ASTS −14.4% card led with "Why Is Arm Stock Falling
  Thursday?", linked the Arm article and previewed Arm's logo. Benzinga's per-company template
  shared enough words that Arm and AST SpaceMobile cleared the 0.5 Jaccard and joined one
  cluster, whose first title is its headline. Clustering now compares `text.cluster_tokens`
  (template words like why/stock/falling/weekday removed), and a ticker card takes its
  headline, link and preview from the newest item that names the ticker (`ItemView.tickers`),
  ranking the cluster that holds it first (`alerts.rank_ticker_clusters`).
- **No explanation of the move.** The writer got an Arm story, Planet Labs and two law-firm
  lawsuit ads ahead of the spectrum-deal headline that explained it. Ticker cards now send
  only items naming the ticker, newest first, each dated (`[Benzinga, Oct 08]`), and
  `tagging.noise_terms` keeps class-action solicitations out of cards, headlines and digests.
- **Day-old macro print.** Thursday's jobless claims posted on Friday when the service first
  started (the actuals refresh looks back 2 days). A print first seen more than
  `alerts.macro_max_late_minutes` (180) after release is now logged and skipped.
- **Unanchored 🧠 reads.** That claims card's Ollama read ("Soft Jobs Data Triggers Risk-Off
  Rally", "Sell rallies… buy protection", evidence `[]`) passed grounding. An explanation
  citing no valid evidence is now withheld (`🧠 withheld (uncited)`), and grounding drops
  sentences that give trading instructions, cite F#/N# ids in prose, or comment on the inputs
  ("No AVGO price fact supplied", "N6 is about CrowdStrike"), in cards and digest reads alike.
  The writer prompt says so too.
- **Blank 📘 column.** An in-line print had no prior, so every textbook cell read "·". It now
  reads ⚪ (no textbook move) with an "in line" rationale.
- **Chart SMA200.** `Analytics.daily` fetched 260 days (yfinance `1y`, ~250 bars), so SMA200 drew
  only the last ~50 of the 130 bars shown. It now fetches 400 days.
- Not changed: the UMich card posting ~4 h after release. The poll-overshoot fix (87702c9) was
  already in; the service restarted at 16:58 UTC and first saw the actual at 17:58 UTC, which
  points at the source publishing late. With the new 180-minute cut, a print that late is now
  skipped instead.

## Bugs fixed (2026-10-09 — RTH log review: empty scans, missed econ prints, spreads never trading)

Found by reading the first RTH session after the news merge; each fix has a regression test.

- **Scan: zero CSP/CC candidates.** `_batch_quotes_async` cut every 40-line batch off at a
  hard-coded 2 s; real-time quotes land at ~2.5-3 s, so 94% were rejected `illiquid_no_quote`
  (~65% on earlier days). Now `market_data.chain_quote_ceiling_seconds` (8 s) plus
  `chain_oi_grace_seconds` (0.75 s) and `chain_quote_settle_seconds` (2.5 s) — see the S3/S7 row above.
- **News: econ prints missed their fast window.** `NewsService._econ_interval` slept a flat
  `econ_poll_minutes` (60) whenever it was outside a window, so a 13:22 UTC poll slept to 14:22
  over the 14:00 UoM print. The slow sleep is now capped at `Collector.seconds_to_next_fast_window`.
- **Spreads: every entry rejected.** `account_unknown` (the SGD account's `$LEDGER-ExchangeRate`
  tag) and `no_delta` / an empty GEX map (greeks read before they arrived) — see the spreads
  section's "Needs live verification" list.
- **Claude review back on the CLI** (`backend: "cli"`, `claude-sonnet-5-5`, new key
  `claude.effort: medium`). `claude: CLI not found` in every daemon was the launchd PATH, not a
  missing CLI; `cli_command` is now the absolute path.

**Found, not fixed (operator or separate change):**
- ~~The wheel read `accountSummary` without currency handling~~ **Fixed the same day:** on this
  SGD-base account every %-of-net-liq limit (and the circuit breaker's mark-loss %) was measured
  against S$ figures as if they were US$ — ~28% looser than configured. `AccountSnapshot` is now
  USD (`src/ibkr/portfolio.py`); live check: NetLiq US$795,856 vs IBKR's own
  `$LEDGER-NetLiquidationByCurrency` US$795,820. **Expect a one-time ~22% step down** in the
  stored net-liq history (`portfolio_snapshots`, the EOD journal's account) from 2026-10-09:
  earlier rows are S$ and were not rewritten.
- The Mac clamshell-slept on battery 03:09–13:10 SGT on 2026-10-09 (`caffeinate -s` holds only
  on AC), so the 2026-10-08 EOD never completed and wrote no journal row. `_supervise_eod`'s
  60-minute guard used `time.monotonic()`, which pauses while the machine sleeps (**fixed 2026-12-03**: wall clock).
- ~~Gateway auto-restarts mid-session~~ **Fixed 2026-10-10:** IBC's `AutoRestartTime` was blank, so Gateway
  kept its default 11:45 PM *machine-local* — 11:45 ET on this Singapore machine, killing the 23:45
  scan every trading day. Now `AutoRestartTime=10:00 AM` (22:00 ET) in `~/Applications/ibc/config.ini`.
  Same day, `scripts/ibc/start_gateway.sh` stopped pinning Gateway 10.47 and launches the newest
  installed `IB Gateway <version>` (10.47 is desupported 2026-12-15; minimum then 1050.1).
- **IB Gateway 10.51 since 2026-10-10** (10.47 removed). Verified live: IBC login, the 10:00 AM
  auto-restart applied, every clientId reconnected, quotes flow, and the account stream still sends
  `$LEDGER-ExchangeRate` (10.51 adds a `$LEDGER-` per-currency option, off by default on upgrade; the
  code reads both tag forms). 10.51's other API changes don't touch this code: `reqOpenOrders` now
  returns de-activated orders, but ib_async counts `Inactive` as done so `openTrades()` excludes them;
  `reqFundamentalData` was removed, and nothing here calls it (fundamentals come from yfinance).
- **Mitigated 2026-10-10 (contract cache, Tasks 1-2 of docs/superpowers/plans/2026-10-10-contract-cache.md): contract qualification is slow and erratic, and the spreads GEX build competes for it.** Each option contract is now looked up once and remembered in `data/contracts.db` (`src/ibkr/contract_cache.py`); non-existent strikes are remembered for the ET day. First live session (2026-10-09 ET, merged and
  restarted 14:11 ET): spreads re-quotes went fully cached (92 cached / 0 asked), and the cache reached
  1,650 contracts across 16 symbols within 40 minutes. Not yet fixed: chunks still time out when
  Gateway is slow (14:15 ET: 0 of 416 qualified; 14:45 ET: PLTR 13/136). A timed-out chunk used to
  discard every answer that did arrive inside it, because ib_async's `qualifyContractsAsync` gathers
  the whole chunk and `wait_for` cancelled it as a unit. **Fixed 2026-10-10:** each contract in a
  chunk is now its own request (`contracts._qualify_each`), so the timeout drops only the requests
  still out; what came back is returned and cached, and every slow cycle warms the cache a little
  (log: `chunk i-j — N of M answered within 20s`). It has run through every session since. Original finding:
  Since the evening of 2026-10-09 (on 10.47 and 10.51 alike) `reqContractDetails` latency swings
  from ~0.1 s to ~0.5 s per contract, and occasionally a batch doesn't return within 60 s. The
  scan's 20 s qualify chunks time out, and the 2026-10-10 01:00 scan reached only 3 of 20 symbols
  (GOOGL 0 qualified; AMD and AMZN hit `symbol_timeout_seconds`). The spreads service's startup
  GEX map was qualifying SPX chains at the same time, and its chunks timed out too. The likely fix
  is a per-day conId cache that also remembers non-existent strikes, so each contract is qualified
  once a day rather than every 15 minutes. The GEX build also got Error 354 (not subscribed) on
  some SPXW options.
- **Changed 2026-10-10: the forced full sweep is once per ET trading day, not once per process
  start** (Task 4 of docs/superpowers/plans/2026-10-10-contract-cache.md). Every restart used to
  force-fetch the option chain of all 20 actively-wheeled/held names, though `scan_state` is
  persisted and the normal materiality gate (with its 120-min `force_full_scan_minutes` timer) is
  correct right after a restart. The day is stored in `system_settings`
  (`intraday_full_sweep_et_date`); a manual `/scan` marks it too. The retry queue of symbols a
  cut-short cycle never reached is now persisted (`intraday_pending_retry_symbols`) so a restart
  doesn't drop it — the forced sweep used to cover for that.
- ~~`src/news/aliases.py::load_aliases` can race at startup~~ **Fixed 2026-10-11:** the write is
  an upsert (`INSERT … ON CONFLICT DO UPDATE`), so two loops fetching the same symbol no longer
  fail a poll with `UNIQUE constraint failed: ticker_aliases.symbol`.
- ~~`logs/approval.log` has no rotation (159 MB).~~ Rotated and compressed since 2026-12-16 (audit Section J).

## Changed (2026-10-09 — config templates moved to `config/examples/`)

The six committed templates (`settings`, `risk_limits`, `scoring_weights`, `universe`, `spreads`,
`news`) moved from `config/<name>.example.yaml` to `config/examples/<name>.yaml`, so `config/`
itself holds only the operator's git-ignored copies and the committed reference data
(`research*.yaml`, `news_playbook.yaml`, `symbol_directory_overrides.yaml`,
`universe_archive.yaml`). `src/common/config.py::example_path` is the one place that maps a
private file to its template; the fallback and `IBKR_CONFIG_USE_EXAMPLES=1` behave as before.
Older entries below (and archived plans) still name the old `*.example.yaml` paths.

## Built (2026-10-09 — the News thread: macro, market and ticker news with grounded implications)

Plan: `docs/superpowers/plans/2026-10-09-news-thread.md` (branch `feat/news-thread`, Tasks 1–34;
its Progress log carries every ruling). Spec: `docs/superpowers/specs/2026-10-09-news-thread-design.md`.
Setup: `SETUP.md` §17. Layout: `ARCHITECTURE.md` "The news thread" and `src/news/`.

- **M1 — store fills.** `src/news/` with its own `data/news.db` (ten tables, own `NewsBase`), RSS
  (conditional GET), Google News, yfinance, Finnhub (optional key), ForexFactory schedule, Nasdaq
  actuals and earnings timing, yfinance intraday; dedupe, deterministic tagging (tickers, aliases,
  rumor / quantified / forward-looking / scheduled, topic), clustering; `scripts/run_news.py`
  supervised by `scripts.start` (`--no-news`), `scripts/news_probe.py`.
- **M2 — deterministic cards.** Fact sheet + flags, the 📘 playbook (`config/news_playbook.yaml`),
  the 📈 measured reaction, Telegram HTML + charts, the publisher, quiet hours (SGT), triggers and
  the alert gate, alert assembly (new / 🔄 update / threaded reply), the three digests.
- **M3 — 🧠 explanations.** `claude -p` → Ollama → deterministic floor with a daily cap, editor +
  writer passes, numeric/evidence grounding, the two-stage post-then-edit flow.
- **M4 — sentiment and the reviewer read the store.** `sentiment.py` (deterministic headline
  sentiment only, recency-weighted) and `news_context.py` prefer `news.db`; optional FinBERT.
- **M5 — on demand.** `/news TICKER` / `/news`, the `news_brief` command kind, read-only
  `GET /news/*`, web `/news` and `/news/[symbol]`.
- **M6 — operable.** The watchdog's `news` heartbeat check (`watchdog.news_max_age_minutes`), docs.
- **Final whole-branch review fixes (2026-10-09):** ticker stories were missed behind busier
  clusters; briefs for non-universe tickers had no headlines and read 24 h instead of 72 h; an
  alert sharing a story with a brief was folded into the brief as a silent edit; the 5-minute
  earnings loop re-polled Nasdaq (~860 requests a day, no actuals there); every Medium US release
  alerted critically (now High = critical, Medium only with a playbook entry, non-critical); a
  digest headline stripped by grounding fell back to the same LLM text; Google News stories
  counted `news.google.com` as their one source; the breaking trigger read the day's change
  instead of the move after the story.

**Fence:** nothing in `src/news/` reaches ranking, the Rules Engine or sizing (CLAUDE.md "The
news fence"; `tests/test_news_fence.py`, `tests/test_eval_skills.py`, `tests/test_web_fence.py`).

**Verified live by 2026-12-30** (posts so far: 107 market moves, 83 ticker moves, 113 digests, 20 earnings, 11 macro prints, 23 VIX spikes), **except** the link-preview images, a `/news NVDA` round trip (no request has ever been made) and FinBERT, which is off. Nasdaq's actuals took 41 to 131 minutes when they came. The original list:
- `python -m scripts.news_probe` on the operator machine before go-live: every feed answers, and the
  inferred Nasdaq offset matches `news.sources.nasdaq_econ_date_offset_days`.
- The first CPI / NFP end to end: the fact card within ~2 min of the release, the 📈 + 🧠 edit
  within ~20 min, and how long after the release Nasdaq publishes the actual.
- yfinance futures/intraday bar delay as actually seen by the reaction window.
- Link-preview images rendering inside the forum topic.
- `/news NVDA` round trip in Telegram and "Request fresh brief" on the web; the web pages' visual
  check (Task 32 Step 5).
- The digests and the deterministic posting loops have only run against fakes in tests.
- FinBERT, if enabled (download, CPU cost per headline inside ingest).

**Known limitations:**
- ForexFactory's feed has no actuals; Nasdaq supplies them under a D+1 date key (probed 2026-10-09).
  Both endpoints are unofficial and can change or vanish; breakers, the probe script, the hourly refusal
  warning and the watchdog's `econ_actuals` check are the mitigation, and since 2026-12-30 Yahoo's economic calendar is asked when Nasdaq gives nothing. The calendar is asked with `curl`
  because its edge refuses Python's clients (2026-12-03). Nasdaq's economic calendar is not wired as a
  fallback schedule.
- Earnings-release alerts need `FINNHUB_API_KEY`: Finnhub is the only source of EPS actuals.
  Finnhub's free tier is personal-use only and 60 calls/min (the client stays under 50).
- yfinance futures and intraday quotes lag ~10 minutes, so 📈 can read "pending" until
  `reaction.max_wait_min`, then the card is finished with what exists.
- The scan's news sentiment reads the store once per symbol per day (`@daily_cached`).
- A single message block longer than 4096 characters is hard-split (it can cut through markup);
  an edit only rewrites the first chunk.
- The 📘 playbook is a textbook prior, not a forecast.
- The earnings "implied move" is IV30 scaled to one day: the news process holds no option chain,
  so it is not the nearest-expiry straddle.
- Ticker charts are daily only; the spec's optional intraday inset is not built.
- The heartbeat beats only when a loop iteration completes without raising, and per-source
  "last ok" only when the source answered with data. But the fast loops (briefs, follow-ups,
  digests) keep the heartbeat fresh while ingest alone fails, so a dead source shows up in
  `GET /news/status → sources_ok` and its breaker state, not as a watchdog alert.
- `GET /news/status` breaker states are as of the news process's last heartbeat (breakers
  live in that process's memory).
- The ticker sweep runs 04:00–20:00 ET on trading days only (every `ticker_scan_minutes` in
  RTH, every 30 min outside it): an overnight single-name move is seen at 04:00 ET.

**Fixed 2026-10-09 (the deferred minor findings from the branch's final reviews):** alerts the
hourly cap drops are held in `news_state` and roll into the next digest as "Also flagged (alert
cap)", listed once (marked digested, pruned after a week), and released if they post after all; `/news/status` reports breaker states;
the heartbeat skips iterations that raised; `source_ok` means "last good answer", not "last
polled"; a digest more than `digests.max_late_minutes` (120) past its time is skipped instead of
posted stale on restart; `/news TICKER` says the request is queued and why when the service is
disabled or has no recent heartbeat; a brief whose 🧠 step fails after posting is `done`, left at
the `fallback` stage, not `failed`, so a retry never posts a second card; a transient Telegram
edit failure no longer re-posts the card (only a refused edit does, e.g. the message was
deleted); FinBERT/VADER scoring and the first alias build run with no `news.db` write
transaction open; service store reads/writes run in threads, never on the event loop; the ticker
sweep reads each prior close once per day; Finnhub rows that are not objects (or carry non-string
fields) are skipped instead of raising; `/news/status` reads a corrupt stored timestamp as missing
instead of a 500; the web feed's symbol filter waits 300 ms after the last keystroke; and
duplicate `🔄 Update` lines no longer trigger a React duplicate-key warning.

## Built (2026-10-08 — daily credit spreads: an isolated SPY 0DTE system beside the wheel)

Plan: `docs/superpowers/plans/2026-10-07-daily-credit-spreads.md` (branch `feat/daily-credit-spreads`; its
**Progress log** has the per-task record and the rulings). Ships `enabled: false`, `mode: shadow`.

- `src/spreads/`: SPX-sourced GEX map (net gamma, flip, walls) plus the SPY expected move (levels scaled by the live SPY/SPX ratio), then candidate verticals beyond the action zone, then a deterministic gate (`risk.validate`, run twice), then a shadow or laddered paper BAG executor, then exit rules. Separate `data/spreads.db`, clientId 30, Telegram thread, supervisor service `spreads`.
- Entry rules borrowed from OPG's journal (2026-10-07 amendment): a session tape of the traded underlying (SPY's stock quote) and a deterministic trigger (sell only after a move of 0.5–1.5 × the day's expected move that has stalled 10 minutes, one side per day), entries from 09:35, event blocks with an optional `until` time, a 150-minute maximum hold. Negative gamma is traded by default and tagged.
- Trade log: every spread carries its entry tags (trigger and move size, gap day, gamma regime and levels, minutes after the open) plus holding time and MAE; `scripts.spreads_report` splits results by tag and exports CSV; `scripts.spreads_backtest` compares settings with `--profit-take`, `--trigger`, `--negative-gamma`.
- Sizing: every trade's max loss is 10% of the book's own capital ($100,000 plus its realized P&L, per mode), so size compounds both ways; open risk and the daily loss are capped at 10% too.
- Wheel isolation: `get_positions()` drops SPY/SPX/XSP by default (SPY also left the committed example universe; three wheel tests moved to QQQ); the rules engine rejects `reserved_for_spreads_book`; the web universe override refuses SPY/SPX/XSP (`422` at both routes, refused in the drain, dropped by the composer); config load refuses any wheel/spreads underlying overlap and, with spreads enabled, a market-data budget (`chain_batch_size` + `max_market_data_lines` + `reserved_monitor_lines`) over `market_data.max_concurrent_lines`; the wheel's fill recovery needs the underlying to match even on an order-id match. Enforced by `tests/test_spreads_fence.py` (imports parsed with `ast`, every module outside `src/spreads/` checked, plus a `sys.modules` check that the spreads process loads no wheel layer even transitively) and `tests/test_wheel_spreads_isolation.py`.
- Ledger: executions on spreads underlyings (an `SPXW` statement root counts as SPX) are tagged `book="spreads"` (labelled `Spread` in the strategy breakdown, filterable in `/ledger/trades` and the web ledger's Book filter). A vertical's two legs are paired, so win rate, the buckets and the ticker roll-up count one spread, its capital is its width, the monthly premium is its net credit, and a same-side re-entry is never a roll. The ledger stays on the real account; paper spreads results are read from `data/spreads.db` (`scripts.spreads_report --mode paper`). **Not handled:** rows already in the ledger keep their book (a re-import retags a row only when it backfills the row's order id), so SPY/SPX/XSP history imported before this change stays `manual`/`system`, while the same history imported fresh would land as `spreads`. **Also not handled:** pairing needs both legs filled in the same pieces (one combo fill splits evenly across its legs); legs without a `perm_id` that IBKR split unevenly (the short in 1+1, the long in 2) stay unpaired, so they count as separate legs in the win rate and are left out of capital utilised, without a warning.
- Reporting (`scripts.spreads_report`), a ThetaData minute-replay backtest (`scripts.spreads_backtest`), and `scripts.spreads_resolve` to settle by hand a spread the service can no longer close.
- **Fresh-context review fixes (2026-10-08):** a long leg nobody bids is worth 0, not unquoted (it used to block profit-takes and book a winner as a full max loss at the time stop); paper closes are capped at what the broker holds and wait out a still-working close; every paper tick re-reconciles; an order lost to a dropped socket or an unconfirmed cancel blocks entries; alerts keep coming while the Gateway is down; early-close sessions move the time stop with the close; one subscription per contract (a repeated leg leaked a line); commissions that arrive late are waited for or charged at the configured rate; the combo fill sign is checked. The plan's Progress log lists each one.
- **Fix-round review fixes (2026-10-08):** two spreads chained through a strike (B's short is A's long, which IBKR nets away) are closed in full while the broker matches `spreads.db`; the previous per-leg cap closed neither, not even at the time stop. A missing bid is no longer turned into a 0 bid in the quote layer (a bid tick that lands after its ask could fire an early profit-take and halve the expected move); `quote` waits a short grace for late bids, and only the exit math treats a missing bid as no-bid. A second, different broker mismatch the same day is alerted; a leg still at IBKR is never called settled; the ledger's win rate is decided in each trade's own currency, so a missing FX rate can't turn a win into a loss; `run()` alerts on a down Gateway after one connect attempt at startup.
- `ibkr.client_ids.spreads: 30` is in `config/examples/settings.yaml` and the operator's private `config/settings.yaml`. The spreads Telegram topic is `TELEGRAM_THREAD_SPREADS=4308` in `.env.example`; the operator's private `.env` needs the same line before the service sends its first message.

**Needs live verification before `mode: paper`:**
- ~~The BAG credit sign convention~~ **Verified on paper 2026-10-08** (Task 11 Step 9) with `scripts.spreads_combo_check --short 770 --long 765 --fill`: the opening BUY of the bag at a negative limit filled with `avgFillPrice -0.06` (a credit) and the close with `+0.08` (a debit), as the executor expects. The display-only check was skipped: this setup runs IB Gateway, which has no order window, and the fill check proves the same convention. The same run showed IBKR reporting the combo as a `secType=BAG` execution with commission 0 beside the two leg executions that carry the commission (about $0.87 per leg to open, $0.68 to close); the executor now ignores the BAG execution when it waits for commissions (review M5, fixed). (The wheel's roll combo uses its own order; verified since on 12 filled paper rolls.)
- **Seen since (checked 2026-12-30):** 321 GEX maps over 50 sessions (2026-10-08 to 12-21), 314 with a net GEX, so open interest and greeks arrive; the entry trigger armed on SPY's session stats. *As written:* the SPX index price arriving on the paper login (the Cboe index entitlement), and the SPY session stats (open, high, low, prior close) the entry trigger reads. Without them the trigger reports `stale_tape` / `no_move` and never arms.
- SPXW open interest (generic tick 101) populated at 09:31 ET.
- ~~`ExcessLiquidity` currency on this account~~ **Checked live 2026-10-09:** the account is SGD-base and its stream sends the rate only as `$LEDGER-ExchangeRate` (USD 1.281252), never a bare `ExchangeRate` — so `excess_liquidity()` was always `None` and every entry was rejected `account_unknown`. Fixed: both tags are read.
- **Fixed 2026-10-09: model greeks arrive after bid/ask.** Live SPY 0DTE: bid/ask/OI by ~2 s, greeks at 3-4 s. `quote` returned at the bids, so the first live candidate (09:54 ET) carried `no_delta` and the 10:36 ET GEX map had net GEX 0 / regime unknown. `quote` now waits up to `greeks_grace_seconds` (3 s) more for them.
- The ThetaData option symbol for SPX dailies (`SPXW` vs `SPX`), and the v3 parameter and CSV column names `ThetaDataClient` uses: it has only run against a mock transport, never a real Theta Terminal.
- ~~The service itself has never run against a Gateway.~~ It ran every session from 2026-10-09 until the operator paused it on 2026-12-22: 3 paper and 37 baseline spreads, GEX maps and day cards posted.
- **Resolved without a live check (2026-10-08 review): the wheel's fill recovery can't claim a spreads fill.** `src/execution/reconciliation.py` matched a recovered fill to a stuck wheel `OrderRow` by `orderId` alone, and order ids are unique per clientId only; it now requires the underlying to match too, so whether the wheel's `reqExecutions` sees clientId 30's executions no longer matters. (The original plan step could not have observed it anyway: the display-only combo check never fills.)

**Known limitations:**
- Account margin is shared: open spreads reduce the wheel's `ExcessLiquidity` budget. Both directions are conservative.
- GEX uses prior-close open interest and the standard dealer-positioning assumption. Intraday 0DTE flow is invisible.
- Shadow fills are modelled (mid − 2 × slippage); paper fills will differ.
- The backtest trades SPX as a SPY proxy (dividend drift between SPY and SPX/10 ignored).
- SPY settles in shares: every spread is closed by the 15:45 time stop, and a close that does not fill raises an "assignment" alert to close by hand before 16:00. `risk.ex_dividend_dates` (no new call spreads the day before or of SPY's ex-dividend date) is maintained by hand.
- Expiring spreads are settled in `spreads.db` at the last observed spot. A paper spread the broker no longer holds (assigned, or closed while the Gateway was down) is alerted and left for the operator to settle with `scripts.spreads_resolve`, using TWS or the ledger for the real price.
- `spreads.reserved_monitor_lines` (20) is an estimate of the wheel monitor's standing market-data lines (one per short option it watches), not a measured count.
- `risk.events` is maintained by hand.
- The entry trigger samples SPY every 30 seconds, so a high or low printed between samples is seen only through IBKR's session high/low, timed to the next sample. After a restart the stall clock starts again, so a restart can delay an entry by up to `stall_minutes`.
- The thresholds (`min_move_em` 0.5, `max_move_em` 1.5, `stall_minutes` 10, `max_hold_minutes` 150) are first guesses from OPG's journal, not fitted values. The backtest and the tagged trade log are how to check them.
- The portfolio snapshot (`get_positions` default) excludes spreads legs, so an open spread has no mark in the trade ledger: the ledger summary's `unrealized_usd` reads n/a while one is open (only once the snapshot account matches the ledger account, i.e. live).

## Built (2026-10-07 — private operator config; examples committed)

`config/settings.yaml`, `risk_limits.yaml`, `scoring_weights.yaml` and `universe.yaml` are now
git-ignored operator files; the repo commits `config/<name>.example.yaml` (the shipped defaults).
`src/common/config.py::config_path` reads the private copy, falls back to the example with a
warning, and always uses the example under `IBKR_CONFIG_USE_EXAMPLES=1`, which
`tests/conftest.py` sets so the suite never depends on one operator's settings (an
operator-set `ledger.account` had broken the ledger tests). `.gitignore` also now covers database
backups, IBKR statement exports, Google service-account keys and other credential files. Tests:
`tests/test_private_config.py`. **Not handled:** an existing clone that pulls this change sees
its tracked config files deleted; copy the examples back (`SETUP.md` §2b) before restarting.

## Fixed (2026-10-07 — lost and mis-attributed buy-to-close fills)

Found by comparing the paper account's IBKR Activity Statement (imported into the trade ledger)
with the trading DB: every system fill matched the broker, except that the system's own closes
were wrong in two ways.

- **A close that filled at IBKR was recorded as REJECTED.** On 2026-10-02 the profit-take
  close for TQQQ 74P (order 23) was placed, the Gateway dropped mid-reprice, and the except path
  in `position_manager.close_short_position` marked the order REJECTED. IBKR filled it 8s later
  (10 @ 0.49), and nothing could recover it: `reconcile_orphan_fills` only handled SELL entries
  with a `CandidateRow`, and `reconcile_external_closes` skips the system's own order ids. The DB
  thought the short was still open. **Fix:** an error after `placeOrder` now leaves the order
  SUBMITTED (it still blocks a second, stacking close), and `reconcile_orphan_fills` recovers
  `close:` orders by broker order id + contract, or expires one still SUBMITTED from an earlier
  ET day with no execution.
- **Every profit-take/loss-exit close filed its BUY fill under the synthetic `close:` id**, so
  the verdict-ledger reconciler and `/pnl/system` never paired it with the short it closed:
  five closed trades read `still_open` and would have become `expired_worthless` at expiry,
  booking the full premium as kept. **Fix:** the fill is attributed to the short it closes
  (`storage/orders.open_short_candidate_id`); the synthetic id stays on the `OrderRow` as the
  idempotency key. Rolls already did this.
- **A filled close blocked every later close of the same contract.** The close guard counted a
  FILLED close as active forever, so a re-sale of the same strike/expiry could never be
  auto-closed (profit-take and loss-exit would silently skip). **Fix:** `_close_blocked` lets a
  filled close block only until the contract is sold again.
- **Data repaired** (backup `data/income_system.db.bak-20261007-150529-pre-close-repair`): order
  23 → FILLED with its BUY fill from the statement; fills 12–16 re-attributed to their entry
  candidates; the verdict ledger now shows all six as `closed_early` with realized P&L.
- **Known limitations.** A close still SUBMITTED that actually filled on an *earlier* day while
  the exec connection was down the whole time is marked CANCELLED, because `reqExecutions` only
  returns recent executions; the trade ledger (Flex/CSV) still shows the true fill. IBKR order
  ids restarting after a Gateway restart remain a hazard for the *entry* reconciliation's
  order-id match; only the close path now also requires the contract. **Closed 2026-12-15 (audit fixes,
  Section A, Task 5):** the entry path's id match now needs the contract and the side too.
- Tests: `tests/test_close_fill_recovery.py`. The test suite also now resets `ledger.account` to
  `""` per test (`tests/conftest.py`), since an operator-set account broke the ledger tests.

## Built (2026-10-02 — automatic IB Gateway restart on an Error 10197 block; Gateway now under IBC)

- **Incident.** Every intraday scan from 07:37 to 23:16 SGT on 2026-10-02 was blocked by Error
  10197 ("No market data during competing live session"). The operator logged out of every other
  IBKR session, and the 23:16 cycle was *still* blocked; a manual Gateway restart cleared it at
  once. A Gateway that hit 10197 does not regain the live-data entitlement when the competing
  session ends — only a fresh login does — and the loop's recovery (`_force_scan_reconnect`)
  only rebuilds the local API socket, so it could never fix it.
- **Built.** `src/ops/gateway_control.py::GatewayRestarter`, called from the intraday loop's
  pre-scan probe branch whenever the observed codes include 10197: stops the `com.ibkr.gateway`
  launchd job's process group (SIGTERM, SIGKILL after `stop_timeout_seconds`), waits until it is
  gone, then a plain `launchctl kickstart`, so IBC logs in fresh from `.env`. Bounded by the new
  `gateway_recovery` block in `settings.yaml` (30-min cooldown, 3/day per ET day, off-switch), and
  refuses when the agent isn't loaded. The 🛑 *Scan blocked* message reports the outcome instead
  of "forcing a reconnect"; the socket reconnect is skipped once a restart has run. Other block
  causes (1100, flaps, no subscription) are unchanged.
- **Found while building it:** `launchctl kickstart -k` leaves Gateway **down** — it relaunches
  while the old JVM is still exiting and `start_gateway.sh`'s duplicate-instance guard exits 0
  (reproduced live 23:40). Hence stop-wait-start.
  **Fixed 2026-10-09:** `./ibkr stop` (and so `./ibkr restart`) had the same race by another
  route — `launchctl bootout` returns once the job's own pid exits, with the JVM still shutting
  down, so `restart`'s `bootstrap` hit the duplicate guard and Gateway stayed down until a second
  restart. `stop` now runs `GatewayRestarter.stop()` (the same group stop + wait) before
  `bootout`, and `start`'s bootstrap path waits for the API port and reports `FAILED` instead of
  `ok (reloaded)`. Verified live 2026-10-09: a single `./ibkr restart` stopped the old Gateway
  group, relaunched it, and reported `API port 4002 accepting connections`.
  Tests: `tests/test_launchd.py` (group stop precedes bootout; unkillable group
  fails `stop`; port wait after bootstrap), `tests/test_gateway_control.py` (`stop()`).
  `./ibkr start` had the same bug (it `kickstart -k`s every agent); a loaded gateway now goes
  through the same unthrottled `GatewayRestarter.stop_and_start()` instead — verified live
  23:52 (old JVM stopped, relaunched and logged in within ~11s).
- **`~/Applications/ibc/config.ini` credentials blanked** (they had been filled in, contrary to
  `SETUP.md`); IBC already took them from `.env` via `start_gateway.sh`'s args.
- **Gateway moved under IBC on this machine** (it had been hand-started). Two fixes were needed
  for `./ibkr install --with-gateway` to work at all: the agent now runs `start_gateway.sh` as a
  child of the venv python (`scripts/launchd.py`) because macOS TCC denied launchd's `/bin/bash`
  access under `~/Desktop` (exit 126), and IBC's unzipped scripts lacked the execute bit
  (`chmod u+x`, now a step in `SETUP.md`). IBC logs in unattended (no 2FA on the paper login).
- **Test-suite guard.** An existing loop test fed a 10197 probe through the loop with the
  restarter unmocked and restarted the live Gateway twice during development. The real
  `launchctl`/`os.killpg` calls now sit behind module-level `_run_cmd`/`_killpg`, which
  `tests/conftest.py::_forbid_real_gateway_restart` (autouse) replaces suite-wide.
- **Known limitations.** The cooldown/daily-cap state is in-memory (resets when the approval
  service restarts). Only the pre-scan probe triggers a restart — a 10197 that first shows up
  mid-scan (circuit breaker) or at order-send time is caught on the next cycle's probe. A restart
  that lands while an order is mid-send makes that order fail its send-time quote check (nothing
  is placed). If another session genuinely stays logged in, each restart only buys data until
  IBKR hands it back to that session — after 3 restarts the message tells the operator to find it.
- Tests: `tests/test_gateway_control.py` (stop-then-start, SIGKILL escalation, cooldown, daily
  cap and ET-day reset, agent not loaded, kickstart failure, port never opens),
  `tests/test_gateway_recovery_loop.py` (10197 → restart and no socket reconnect; refused restart
  → reconnect; non-10197 → unchanged), `tests/test_launchd.py` (python-wrapped gateway agent).

## Built (2026-10-06 — trade ledger backend: CSV/Flex/live ingestion, read-only API, Google Sheets mirror)

**docs/superpowers/plans/2026-10-05-trade-ledger.md, Tasks 1-17 — built and committed on
`feat/trade-ledger`: the backend (Tasks 1-12), the web dashboard (Tasks 13-16: `/ledger`,
`/ledger/trades`, `/ledger/ticker/[symbol]`, `/ledger/import`) and the fence tests + docs sweep
(Task 17).** A broker-truth ledger of *every*
execution the IBKR account has ever recorded — not just what this system itself placed — rolled
up into trades → tickers → a whole-account portfolio summary. Complements, and is deliberately
separate from, `src/reporting/pnl.py`/`GET /pnl/*` (the *system-performance* view, this system's
own orders only); the ledger is the *whole-account* view, covering manual TWS trades and
pre-system history too.

**Built:**
- **Ingestion** (`src/ledger/`) — `activity_csv.py` parses the IBKR Activity Statement CSV
  (order-level rows, multi-section, zero parse errors against the operator's real 2025-04 →
  2026-04 history); `flex.py` is the Flex Web Service client + XML parser (SendRequest →
  GetStatement polling with backoff on IBKR's `1018`/`1019` "not ready" codes, every error
  redacted before it can reach a log line with the token in it); `live.py` converts `ib_async`
  `Fill`/`Execution`/`CommissionReport` objects to the ledger's own schema — the one place that
  conversion happens. `ingest.py` is the single writer for all three feeds: a dedupe key per
  execution, an order/exec **twin pass** (`supersede_twins`) that matches an order-level
  CSV/Flex row against the matching exec-level Flex/live rows reporting the same fill and marks
  the lower-priority one `superseded_by` the survivor (codes copied across so an order-level
  row's `O`/`C`/`A`/`Ep` tokens aren't lost when a codeless live fill supersedes it), and
  `book="system"` tagging for rows whose `ib_order_id` matches a known trading-system order
  (since 2026-10-08, `book="spreads"` tagging by underlying runs first and is never overridden
  by an order-id match; see the daily credit spreads section).
- **The account lock (R8, amended).** The first CSV/Flex import with no `ledger.account`
  configured locks the ledger to that statement's account; a later import for a different
  account fails `account_mismatch`; a live fill for an unlocked or mismatched account is
  silently skipped (no trace at all), so a paper session run alongside real-account history can
  never pollute or claim the ledger. **The spec's original R8 named `IBKR_ACCOUNT` as the lock
  source; the plan's own `ledger.account`-or-first-import rule was adopted instead, because
  `IBKR_ACCOUNT` is the paper account in this v1 deployment** — using it as the lock would have
  locked the ledger to paper on day one. The spec is amended with a one-line note to this effect.
- **Unrealized P&L is account-matched, not assumed.** `build_book` only prices open ledger
  trades off the live position snapshot when that snapshot's own account equals the ledger's
  locked account — since the only snapshot source in this v1 deployment is the paper account,
  unrealized P&L currently reads `None` ("n/a") for the (real-account) ledger, never a
  paper-account number silently mislabelled as real. (Capital utilised is computed from ledger
  data and always has a value; "available capital" is `None` only when there are no deposits.
  The summary's `unrealized_usd` is also `None` whenever any open ticker lacks a mark, never a
  partial sum.) This resolves itself
  automatically once a real-account snapshot source exists (live cutover, or a real-account
  `refresh`) — no code change needed.
- **Live sweep is RTH-gated; the commission hook is not.** `attach_live_hook` records a fill the
  moment `commissionReportEvent` fires, at any hour. `live_sweep_loop`'s periodic
  `reqExecutions` catch-up sweep (reusing the exec process's own bounded
  `reconciliation._req_executions_bounded`) only runs during `is_rth()` — outside RTH it simply
  doesn't fire, relying on the event hook and the next Flex pull to have caught everything.
  Paper-account (or any non-tracked-account) fills are dropped before `ingest` is ever called —
  no run row, no execution row, nothing to clean up later.
- **The Flex pull runs inside the EOD report, not on its own nightly schedule (R6).**
  `src/orchestrator/eod_report.py` step 7b calls `run_flex_pull` after the Telegram send (not
  before), so a slow Flex poll (up to `ledger.flex_poll_timeout_seconds`, default 600s) never
  delays the operator's report; its failure is caught and logged, never failing the EOD run.
  `scripts/ledger_flex_pull.py` **exits 0 with a message, not an error, when Flex isn't
  configured** (`IBKR_FLEX_TOKEN`/`IBKR_FLEX_QUERY_ID` unset) — the ledger works CSV/live-only
  with no Flex query at all.
- **Secrets are redacted everywhere they could leak.** The Flex token never appears in a raised
  exception's message, traceback, or exception-chain context (`flex.py`'s `_request`/
  `_redacted_http_summary` — a token-bearing request URL is pulled apart into a safe summary
  *before* the real exception is re-raised, specifically because `raise ... from None` alone
  does not stop `str(exc.__context__)` from still containing the URL). The Sheets mirror
  redacts the configured sheet id and credentials path out of any error string before it is
  logged or stored in `system_settings` (`sheets_mirror.py`'s `_scrub_secrets`) — both are `.env`
  secrets that otherwise appear verbatim inside `requests`/`gspread` exception text.
- **`ledger.upload_max_bytes`** (default 5 MiB) is enforced on the `ledger_import` command
  payload itself (`LedgerImportPayload._enforce_upload_limit`, read fresh from config on every
  validation) — not just as a client-side hint.
- **The Google Sheets mirror is generation-driven, not polled blindly.** Every ingest or
  annotation bumps a `system_settings` generation counter (`src/ledger/state.py`); the mirror
  loop only attempts a sync when the generation is ahead of the last-synced value, throttled to
  at most once per `ledger.sheets_min_interval_seconds` (default 60s). It writes the tabs named
  in `ledger.sheets_tabs` (role → gid: `options`, `credit_spreads`, `buy_and_hold`, `tickers`,
  `summary`) as a full rewrite each time, and never reads or writes any tab not listed; with an
  empty map it falls back to three tabs it owns — `Ledger (auto)`, `Tickers (auto)`,
  `Summary (auto)`. When `credit_spreads` is mapped, the spreads book's legs go to that tab and
  leave `options`; unmapped, they stay in `options`.
- **Read-only API** (`GET /ledger/summary`, `/tickers`, `/tickers/{symbol}`, `/trades`,
  `/trades.csv`, `/trades/{order_key}`, `/imports`) and three command kinds
  (`ledger_import`/`ledger_annotate`/`ledger_ca_reviewed`) applied by the drain, same intent-
  queue pattern as every other web write — see `docs/web/commands.md`.

**Deferred from the spec for v1 (plan's reviewed scope cuts, F13):**
- Delta/IV captured at trade entry (the ledger has no option-chain connection, so these would
  need to come from the trading DB's own `candidates`/`risk_verdicts` rows at import time, not
  the broker statement — out of scope for v1).
- A campaign timeline view (the wheel-thread visualisation `GET /portfolio/campaigns` already
  has, extended to broker-truth trades).
- A roll-chain UI (visualising `rolled_from`/`rolled_to` as a connected chain rather than two
  separate trade rows).
- Per-line import errors surfaced in a UI (today they're in the `LedgerImportResult`/
  `LedgerImportRunRow.errors` JSON, readable via `GET /ledger/imports`; the `/ledger/import`
  page shows counts and the failure reason, not a per-line list).
- Drag-and-drop CSV upload (`/ledger/import` takes a file picker only).
- A timezone recorded on the import run row (`LedgerImportRunRow` has no `tz` column — every
  timestamp in the ledger is already normalised to UTC/ET at parse time, so this is a convenience
  field, not a correctness gap).

**Checked 2026-12-30 against 340 live executions, 40 Flex pulls and 2 CSV imports.** Items 1, 2 and 4 are settled; 3 and 5 are settled as far as the data goes. **Flex has been refused since 2026-12-18 (error 1012, token expired): the operator renews it (register, item 1).**
1. Assignments and exercises do arrive as Trades rows with their codes (`A;C`, `A;O`, `Ex;C`, `Ex;O`). A worthless expiry (`Ep`) has not been seen, because no option has expired open.
2. Flex times are New York time: all 16 trades present in both a CSV and a Flex pull agree, and assignments read 16:20 ET.
3. Every Flex row carries the broker's permanent order id and no execution is counted twice.
4. Manual trades show the same day (52 of them, 2026-10-07 to 2026-11-18).
5. No cash event is double-counted, but no CSV and Flex pull have covered the same dates yet.

**The original list:**
1. The Flex Trades section actually carries expiries, assignments, and exercises as execution-
   level rows with `openCloseIndicator`/`notes` codes (`O`/`C`/`A`/`Ep`) rather than needing the
   separate (unread-in-v1) Option Exercises/Assignments/Expirations section — verify with
   `python -m scripts.ledger_flex_pull --dry-run` against a real account's recent activity and
   confirm expiries/assignments show codes like `C;Ep`/`A;C`.
2. Flex's `dateTime` attribute is genuinely US/Eastern wall-clock (assumed by
   `parse_et_timestamp`) and not UTC or exchange-local for a non-US instrument.
3. Flex's `ibOrderID` attribute equals the same `permId` the IBKR API's `Execution.permId`
   reports for the same order — the twin pass's order/exec matching assumes these are the same
   number space.
4. Live manual-trade visibility (same-day, not next-EOD) genuinely depends on setting TWS's
   Master API client ID to 14 — verify a manual TWS fill shows up in the ledger same-day with
   the setting on, and only at the next EOD Flex pull with it off. Also confirm the exec
   process does not claim a manual fill as its own: `reconcile_orphan_fills`' contract-match
   fallback could book a manual TWS sell-to-open of the same contract as a recoverable
   SUBMITTED/REJECTED/CANCELLED order's fill.
5. Flex vs CSV cash-event dedupe: the cash-event keys omit the description and depend on the CSV
   "Date" and Flex `dateTime` agreeing for dividends. A mismatch would double-count dividends
   when both sources cover the same period; compare a CSV and a Flex pull of the same dates.

**Known limitations:**
- Paper-account fills are excluded once the ledger is locked to the real account (by design,
  R8) — this bot's own paper-mode trades won't appear in the ledger until live cutover.
- USD totals need FX rates; without a Flex backfill query (see `SETUP.md` §15 step 2) the rate
  table is sparse and `LedgerSummary.fx_incomplete` will be `true` more often than not.
- Corporate actions are flagged for human review (`BrokerCorporateActionRow.reviewed`) but never
  auto-applied to cost basis.
- Flex's `OptionEAE` (Exercises/Assignments/Expirations) section is not read in v1 — those events
  are expected to arrive as Trades rows with `openCloseIndicator`/`notes` codes instead (see live-
  verification item 1 above).
- The Sheets mirror is one-way (ledger → sheet only) and carries no unrealized P&L.
- There is no PDF statement import — `ledger_import` fails `pdf_not_supported` for a `.pdf`
  upload; only the CSV export of an Activity Statement is supported.
- The dashboard is read-mostly: the only edits are trade annotations and the corporate-action
  "reviewed" flag, both through the command queue (applied by the approval service, so they
  appear once the drain has run, not instantly). Uploads are capped at `ledger.upload_max_bytes`
  (5 MiB) and are sent as JSON text, not multipart.
- Unrealized P&L reads "n/a" until a position snapshot exists for the ledger's locked account
  (see "Unrealized P&L is account-matched" above), and stays "n/a" while any open ticker has no
  mark.
- Per-ticker `total_realized` excludes orphan closes (closing trades with no opening in the
  imported history), while the portfolio summary's `total_realized_usd` includes their IBKR
  realized P&L, so the sum of the ticker rows can differ from the Total profit tile.
- The P&L curve and monthly realised figures exclude interest and fees; the Total profit tile
  includes them. The Overview chart carries a caption saying so.

---

## Changed (2026-10-02 — loss line rolls instead of closing, except leveraged ETFs)

> **Superseded 2026-10-11** by the roll redesign (see that entry): the non-leveraged loss line is now an
> information-only alert, and the "no roll alert had ever been approvable" fix below did not in fact make
> any roll approvable — four other defects still blocked every one.

The loss exit (`automation.max_loss_multiple`, D3) bought back *every* short at 2× the credit.
On 2026-10-01 it closed 2× GOOGL $335P at $7.00 against a $2.98 credit (−$806) on a 4% dip with
the put still out of the money — on a name in `would_own`, where the worst case (assignment at
$335) is the plan. Now:

- **`profit_take.check_loss_exits` closes only shorts on `universe.yaml → leveraged_etfs`**
  (`common.universe.is_leveraged_etf`) — those can run against a short too fast to manage.
- **Every other short gets a `loss_multiple` roll alert** from the intraday monitor at the same
  line (`monitor/triggers.py::check_loss_multiple`), through the existing approvable-roll path
  (`roll_execution_enabled` → defensive roll candidate → Approve/Reject). It is an escalation
  trigger in the alert policy (not held back by an earlier alert that day) and repeats at most
  daily while the line holds. Rolls still need an Approve tap (superseded 2026-10-14: on FULL
  autonomy a gated roll is approved without one). If no defensive roll fits
  (`monitor.roll_defensive` bounds — e.g. the debit cap), the alert is alert-only and the
  position is held toward expiry or assignment.

**Bug fixed with it — no roll alert had ever been approvable.** `get_positions` carries no
greeks, so the position passed to `generate_roll_candidates` always had `delta=None`, and the
defensive branch (correctly fail-closed) rejected every candidate: all 60 production roll alerts
went out `approvable=False`. The monitor now fills the position's delta from the live quote, and
`generate_roll_candidates` falls back to the short's own chain quote (which also fixes the web
`roll_request` path). Still fail-closed when delta is unknown everywhere. Tests:
`tests/test_monitor.py` (loss-line section), `tests/test_loss_exits.py::test_loss_exit_does_not_close_a_non_leveraged_short`
(a third, `test_defensive_roll_reads_position_delta_from_the_chain`, was removed with the pre-redesign roll generator on
2026-10-11, `2f8b614`; `tests/test_monitor.py::test_roll_evaluation_gets_the_live_quote_delta` covers the live delta
reaching the roll policy today).

## Bugs fixed (2026-10-02 — monitor leaked a market-data line for every closed position)

ib_async keeps one `Ticker` per contract and maps it to only the *latest* reqId. The monitor's
roll-alert path fetches the underlying's option chain on the monitor's own connection; when that
chain includes the very contract the monitor is streaming, the chain fetch's `reqMktData` +
`cancelMktData` overwrote and then removed the monitor's mapping. When the position later closed,
`cancelMktData(contract)` logged "No reqId found" and IBKR kept streaming the line until reconnect
(GOOGL $335P: Error 10197 on reqId 10 for hours after the close; TQQQ and AMZN showed the same).
The monitor now records its own reqId at subscribe time and cancels by it
(`intraday._cancel_mkt_data`). Test:
`tests/test_monitor.py::test_unsubscribe_survives_another_subscriber_on_the_same_contract`.

## Bugs fixed (2026-10-02 — a system close's second execution was re-recorded as a manual close)

The GOOGL $335P loss exit (order 22) filled 2 contracts across two executions. `close_short_position`
writes one `FillRow` under the synthetic `close:` candidate id carrying only the last execution's
`execId`, so the next `reconcile_external_closes` pass saw the other execution as unrecorded, found
the original short still "net short" (the `close:` BUY lives under a different candidate id), and
wrote a spurious BUY 1 @ 7.00 against it plus a "♻️ manual close" message — double-counting the
debit. `reconcile_external_closes` now skips executions whose `orderId` belongs to a known
`OrderRow` (a system-placed close or roll records its own fill). Test:
`tests/test_notify.py::test_external_close_ignores_executions_of_our_own_close_order`.

**Data corrected by hand** (backup: `data/income_system.pre-fill8-fix.db`): the two GOOGL close
rows were merged into one `FillRow` (BUY 2 @ 7.00, order 22) under the original candidate
`50b68ea7c4028e24`, matching how manual closes and rolls are attributed; its verdict-ledger
`realized_pnl` went from −104.97 to −805.91, and the 2026-10-01 journal premium cashflow from −943
to −243.

Also: the "🛑 Loss exit closed" Telegram message was never delivered for a real fill — IBKR's
float fill quantity (`2.0`) was interpolated unescaped into MarkdownV2 and rejected with
"character '.' is reserved". Now formatted `:.0f`. Test:
`tests/test_loss_exits.py::test_loss_exit_result_escapes_float_fill_qty`.

## Bugs fixed (2026-10-01 — fill reconciler double-recorded a retry's execution)

GOOGL $335P order 15 (IBKR 78) timed out and was cancelled unfilled; the same candidate was
re-queued as order 17 (IBKR 94), which filled 2 @ 2.98 and was recorded. The next
`reconcile_orphan_fills` pass contract-matched order 94's execution to cancelled order 15 (its
`_exec_matches_candidate` fallback matches on contract when the order id differs) and wrote a
second `FillRow` with the same `execId`, sending "♻️ Recovered a missed fill". The broker held
2 contracts; the DB said 4. An execution is now claimable once: executions whose `execId` is
already recorded are skipped, and the contract fallback only applies to executions whose
`orderId` belongs to no known `OrderRow`. Test:
`tests/test_notify.py::test_reconcile_does_not_reclaim_another_orders_execution`.

Also: the monitor's `_load_opened_at` falls back to the latest submitted/partial/filled order
when no fill is recorded yet (IBKR reports the position before the executor writes its fill),
and an unknown open time is retried each refresh rather than cached.

## Changed (2026-10-01 — roll alerts: once per position, daily only while a roll is needed; roll execution on)

A TQQQ put opened at 9 DTE sent a "21-day management point" Roll Alert one minute after it
filled, then the same alert every 30 minutes until expiry. Three causes:

- **The DTE-window triggers describe a state, not an event.** `manage_dte` (≤ 21 DTE) and `dte`
  (≤ 7 DTE) stay true until expiry once crossed, and the only brake was the 30-minute
  `monitor.alert_cooldown_minutes`. Replaced by a fixed policy in
  `monitor/intraday.py::_select_fresh`: `manage_dte`/`dte` alert **once per position**; every
  other trigger re-alerts **at most once per ET day** while its condition still holds (and stops
  when it clears); a position gets **at most one alert per ET day**, except that the first
  `strike_breach` of the day always gets through. History is scoped to the current holding (the
  entry fill's `filled_at`), so re-opening the same contract starts clean.
  `monitor.alert_cooldown_minutes` is removed.
- **Entries now open inside the management window.** `risk_limits.yaml` enters at 7–28 DTE, but
  `manage_at_dte: 21` was written for 21–45 DTE entries. `check_all(..., entry_dte=)` skips a
  DTE-window trigger for a position opened already inside that window (entry DTE from the entry
  fill via `intraday._load_opened_at`); a position with no fill on record keeps the old
  behaviour.
- **Nothing flagged an actual breach.** New `triggers.check_strike_breach` (`strike_breach`,
  "strike breached") fires when the underlying is below a short put's strike or above a short
  call's, read from the option ticker's `undPrice` (`OptionQuote.underlying_price`, now filled by
  `_ticker_to_quote`).

**`monitor.roll_execution_enabled` is now `true`** in `config/settings.yaml` (code default still
`false`), so each alert that has a qualifying defensive roll carries Approve/Reject buttons. This was the paper run D7 asked for; the BAG sign convention is verified (12 filled rolls by 2026-12-30). Rolls are never auto-approved at any autonomy rung, and a Claude
"ROLL" verdict does not place an order.

Tests: `tests/test_monitor.py` — `test_strike_breach_*`,
`test_check_all_skips_expiry_window_triggers_for_position_opened_inside_them`,
`test_one_shot_trigger_never_repeats_even_next_day`,
`test_roll_needed_trigger_repeats_next_day_not_same_day`,
`test_one_alert_per_position_per_day_but_strike_breach_escalates`,
`test_alerts_before_the_position_opened_do_not_count`, `test_load_opened_at_and_entry_dte`,
`test_ticker_to_quote_carries_underlying_price`.

## Bugs fixed (2026-09-30 — duplicate roll alerts, placeholder review text, bare auto-queue card)

- **One management-point trigger sent ten identical Roll Alerts in a minute.** ib_async runs
  every `pendingTickersEvent` batch as its own task, so a tick burst called
  `monitor.intraday.fire_alerts` concurrently; the cooldown row (`roll_alerts`) is written only
  after the multi-second review + Telegram send, so every task passed `_is_recent_alert` first,
  and each one ran its own review (which is why the ten cards disagreed). `fire_alerts` now
  claims each `(position_symbol, trigger)` in an in-process `_IN_FLIGHT` set before any await
  and releases it after persisting; concurrent callers see the claim and drop out.
- **The local reviewer's `risks` sometimes read `<2-3 sentences on key risks>`** — the JSON
  template copied verbatim. `RollReview` now blanks any `roll_target`/`rationale`/`risks` value
  that is a bare `<…>` placeholder, and the card omits the empty line.
- **The 🤖 Auto-queued card showed only score and VRP.** Each trade now has a second line:
  contracts × premium/sh, total credit, ROC, annualized yield.

Tests: `tests/test_monitor.py::test_fire_alerts_concurrent_ticks_send_once` /
`::test_roll_review_blanks_echoed_prompt_placeholders`,
`tests/test_notify.py::test_auto_trade_notification_shows_premium_and_yield`.

## Bugs fixed (2026-09-30 — stale scan quotes: every approved order failed live re-validation)

Three approved orders (MARA 13.5C, TQQQ 72P, AMZN 235P) were rejected by the send-time re-gate
seconds after approval with `live_delta_out_of_range` (+ `live_premium_collapse` for two). The
re-gate was right; the scan had priced them from stale data.

- **Re-subscribed contracts read the previous subscription's ticker.** ib_async keeps one `Ticker`
  per contract per connection (`wrapper.tickers`, keyed by contract hash) and `cancelMktData`
  never clears it, so the scan's second fetch of a contract got an object already holding the
  last bid/ask/greeks/OI, `_quote_ready` passed on its first poll, and the candidate was priced
  from a quote 15–30 min old (the market had just opened, so these moved fast). New
  `src.ibkr.market_data.req_fresh_mkt_data` drops an *idle* cached ticker before subscribing
  (an actively-streaming one is left alone), and every short-lived subscribe → read → cancel
  site uses it — including the executor's `_refetch_bid_ask`, which meant the N11 chase loop had
  been "chasing" the placement-time bid/ask. The executor and roll executor also treat a NaN
  bid (a fresh ticker's initial value) as missing instead of as a quote.
- **The Black-Scholes greeks fallback used the prior close as spot.** `_resolve_spot_async`
  returns the cached daily close (fine for centring the strike band); it was also the spot for
  BS deltas, which overstated TQQQ's put delta after a ~2% gap and put it just above the 0.20
  floor. The fallback now uses `_bs_fill_spot_async` (median IBKR `undPrice` from the chain →
  live snapshot → cached close). New `OptionQuote.underlying_price` carries `undPrice`.
- **Re-gate rejects now say what they saw.** The log line and the order detail/Telegram failure
  reason include live mid vs approved premium and live Δ vs approved Δ; before, the live quote
  wasn't persisted anywhere.
- **Half-dollar strikes rendered as the next whole strike.** `{strike:.0f}` showed $13.50 as
  "$14" on approval cards and notifications; `formatters.fmt_strike` replaces it everywhere.

Tests: `tests/test_market_data.py` (`req_fresh_mkt_data`, `_bs_fill_spot_async`, `undPrice`
capture — including a test pinning the ib_async reuse behaviour itself),
`tests/test_execution.py::test_live_regate_reject_reports_live_vs_approved_numbers` /
`::test_fetch_quote_treats_nan_bid_as_missing`, `tests/test_phase3.py` strike formatting.

## Bugs fixed (2026-09-30 — scan-loop remediation final whole-branch review)

- **C1 — the launchd supervisor killed its own `caffeinate` wrapper, so sleep prevention was
  silently off.** `scripts/start.py::_find_stale_pids` matched any command line containing
  `scripts.start` and excluded only `os.getpid()`. The launchd job is
  `caffeinate -i -s <python> -m scripts.start`, so the wrapper matched and was SIGTERMed on every
  start (`logs/system.log`: "Found 1 stale process(es)" seconds after the job started;
  `pmset -g assertions` showed no caffeinate assertion). On macOS the job's own pid ends up
  running the Python image and the assertion is held by a caffeinate-labelled *child*, so the
  wrapper is not always an ancestor. The sweep now reads `ps -eo pid,ppid,command` and never
  returns this process, any of its ancestors (walked from `os.getppid()`), or any process whose
  argv[0] basename is `caffeinate`. A genuine stray (another session's daemon) is still killed.
  Tests: `tests/test_start_scheduler.py::test_find_stale_pids_spares_*`.
- **I1 — the live-startup autonomy backstop counted paper fills as live evidence.** Autonomy
  evidence (fills / fill rate / closes) is now counted only from rows whose `is_live` matches the
  running process (`system_settings._evidence_counts`), on the promotion path, the live-startup
  `enforce_live_autonomy_evidence()` backstop and `autonomy_progress()` alike; entry `OrderRow`s
  are now stamped with `is_live` at creation. See the corrected paragraph in the live-cutover gate
  below. Tests: `tests/test_autonomy.py::test_paper_fills_do_not_count_as_live_evidence` and
  siblings, `tests/test_notify.py::test_auto_queued_order_is_stamped_with_the_process_mode`,
  `tests/test_execution.py::test_process_button_stamps_the_order_with_the_process_mode`.
- **I2 — the review's new latency was never reconciled with the scan budget, the lease or the
  watchdog.** The Task 11 review (100-155s typical) could reach ~420-500s+ worst case: a 240s
  research path, then a *fresh* 180s single-shot fallback, plus a NEWS fetch of up to 11
  sequential queries with no overall bound. Now: (a) the whole review path shares **one**
  deadline `D = tool_research_timeout_seconds + ollama_timeout_seconds` (240s) — the NEWS fetch
  stops starting queries after its `claude.news_fetch_budget_seconds` share (30s; a real 11-query
  fetch measured 6.6s), the research turn's POST and tool calls respect `D`, the final chat is
  skipped below the floor, and the fallback gets `min(ollama_timeout_seconds, max(remaining,
  floor))` with the floor `claude.review_min_call_seconds` = 60s — review ≤ 300s; (b) the scan
  lease is renewed immediately before the review; (c) `market_data.chain_fetch_budget_seconds`
  re-derived from 600 to **350**: `350 + 165 (in-flight symbol) + 45 (other fixed work) + 300
  (review) = 860s < 900s`, each term measured over 225 logged intraday cycles (arithmetic in
  `config/settings.yaml` and `How the scan works.md` §5b; guarded by
  `tests/test_config_keys.py::test_intraday_cycle_budget_still_fits_with_the_bounded_review`);
  (d) the watchdog's `scan_max_age_minutes: 35` still holds — worst gap between two completions
  ≈ 29 min. **Trade-off to know about:** sell-off throughput roughly halves (~12 fetches/cycle vs
  ~20), so a 46-name cluster drains in ~1h rather than ~30 min; lengthening the cycle is an
  operator decision, not made here. Tests: `tests/test_ollama_runner.py::test_deadline_*`,
  `::test_research_turn_skips_searches_once_the_deadline_has_passed`,
  `tests/test_news_context.py::test_news_block_stops_fetching_at_the_deadline` (+2),
  `tests/test_scan_review_executor.py::test_scan_lease_is_renewed_immediately_before_the_review`.
- **I3 — `./ibkr stop` also unloaded the watchdog, so a stopped stack never alerted.**
  `scripts/launchd.py::cmd_stop`/`cmd_start` now act on `_stack_labels()` — every installed label
  except `com.ibkr.watchdog` (the supervisor, plus the gateway if installed); the watchdog is
  loaded only by `install` and unloaded only by `uninstall`, so `stop`/`start`/`restart` never
  touch it. Tests: `tests/test_launchd.py::test_stop_leaves_the_watchdog_loaded`,
  `::test_start_does_not_kickstart_the_watchdog`, `::test_uninstall_still_removes_the_watchdog`.
- **Found during the C1 verification: `./ibkr restart` raced launchd.** `launchctl bootout`
  returns before launchd has finished removing the job (the supervisor spends up to 10s stopping
  its daemons), so `restart`'s immediate `start` fell through to `bootstrap` and failed with
  "Bootstrap failed: 5: Input/output error", leaving the stack stopped (observed 2026-09-30
  05:25; completed by hand with `./ibkr start`). `cmd_stop` now polls `launchctl print` until the
  label is gone (up to `BOOTOUT_WAIT_SECONDS`, 30s) and exits 1 if it never unloads, so
  `restart` aborts rather than racing. Tests: `tests/test_launchd.py::test_stop_waits_*`,
  `::test_stop_reports_failure_if_a_label_never_unloads`.
- **M1 — the watchdog's `scan_loop` check alerted during intentional pauses.** The intraday loop
  skips its new-entry scan while halted and after `scheduler.entry_cutoff`, so
  `intraday_scan_completed` goes stale by design. `run_checks` now reads `is_halted()` and
  `is_new_entry_window(now, scheduler.entry_cutoff)` (DB + config, no IBKR) and `scan_loop_check`
  stays OK in both. A DB error reading the halt flag counts as not halted (alert, don't silence).
  Tests: `tests/test_watchdog.py::test_scan_loop_check_quiet_*`, `::test_run_checks_scan_loop_*`.
- **Minors (final review, 2026-09-30).** **M2:** the news fence
  (`tests/test_eval_skills.py::test_news_and_tool_research_never_reach_the_deterministic_layer`)
  now also forbids the tokens `get_news_search_provider` and `NewsSearchProvider` in
  engine/execution/strategies — verified to fail on a probe file importing the accessor.
  **M4:** `parser._parse_reviews` dedupes repeated `candidate_id`s (keeps the first, logs the
  repeats) and its "reviewed N/M" line counts distinct ids; new tests cover the dedupe and the
  `requested_ids` unknown-id drop. **Config drift:** `ClaudeCfg` code defaults now match
  `settings.yaml` (`qwen3.5:4b`, 180s, `num_ctx` 24576, `keep_alive` "2m" — guarded by
  `tests/test_config_keys.py::test_claude_cfg_code_defaults_match_the_shipped_yaml`), and
  `data.news_search_provider: google_news` is explicit in `settings.yaml`. **Research `days`:** a
  `search_news` call with no `days` now defaults to `claude.news_days`, not a hard-coded 7.
  **Flaky test:** `tests/test_scan_review_executor.py` asserts heartbeat ticks inside the review's
  own time window instead of a `< 0.5s` wall-clock margin. **Token numbers:** the stale
  "~6.3k input tokens + ~2k output" claim lived in `ClaudeCfg`'s `ollama_num_ctx` comment
  (`src/common/config.py`), not in ARCHITECTURE.md (already corrected there in `f57473a`); both
  now carry the measured 12,461 (13,693-13,863 with Task 11) + ~2,630.
- **M7 — SETUP troubleshooting** now covers an EOD lost to a supervisor restart (run
  `python -m scripts.run_eod` by hand).
- **M5 — SETUP §6c described the old install preflight** ("pgrep while the supervisor label isn't
  already loaded"). Rewritten to describe `scripts.launchd preflight` as it is: always runs,
  excludes the supervisor job's own process tree.

## Built (2026-09-30 — web console catches up with the scan-loop remediation)

The options console now shows what Tasks 9-12 added. It is display only; no gate, sizing or
autonomy path changed.

- **API:** `ClaudeReviewPayload` carries the Task 10 `summary` and `evidence` fields, both
  defaulting empty for pre-Task-10 reviews. `ApprovalSummary`/`ApprovalDetail` carry the frozen
  snapshot's `rationale_tags`. `docs/web/openapi.json` and `web/lib/api-types.ts` were regenerated
  from the file with `openapi-typescript`, not from the live API.
- **Approvals:** the card previews the review `summary` as the verdict, falling back to "Why"
  when there is none. The detail page's `ReviewPanel` leads with the summary and lists the cited
  `F#`/`N#` ids by kind (computed fact / news headline). The FACTS/NEWS text itself lived only in
  that scan's prompt, so the ids aren't links. A new `RationaleTags` component marks
  `iv_rank_unavailable` with hatch + unknown styling, so a neutral placeholder IV score is never
  read as real data.
- **Explainers:** "Claude's role" now describes the local Ollama reviewer, the FACTS/NEWS/rubric
  prompt, the read-only news tool and the sell/wait/skip + evidence output. The CLI/no-tool-access
  wording is gone. "The autonomy ladder" gained a callout for the paper-only
  `paper_skip_promotion_gate` and the live-startup demotion.
- **Partly built since:** More's System card shows each service's state and log on the web. The watchdog's own check list still shows only in `./ibkr status` and Telegram.

## Built (2026-09-30 — scan-loop remediation Task 12: paper-only promotion bypass → run on FULL autonomy)

The Task 14 autonomy ladder's `promotion_blockers` requires >=20 fills, >=60% fill rate, and
>=1 risk-reducing close before promoting past `manual` — evidence a fresh paper account has no
way to accumulate without first running at a rung that can generate it. Task 12 adds a single,
config-gated escape hatch so the paper account can observe genuine end-to-end auto-trade
behaviour (auto-queue → thread-58 order notification, no human tap) without waiting weeks for
that evidence, while keeping every **promotion request** always evidence-gated on a live account
(a second, startup-time guard added in fix round 1 below closes a related gap this original cut
missed — a rung already *stored*, reached earlier via the bypass, could otherwise carry into a
live process unchecked; see that subsection for the corrected, complete picture):

- **`AutomationCfg.paper_skip_promotion_gate: bool = False`** (`src/common/config.py`) — code
  default is off; `config/settings.yaml`'s `automation:` block sets it `true` for this paper
  deployment only, with a comment spelling out the evidence it skips and that it must be set
  back to `false` before any live cutover.
- **`system_settings.promotion_blockers(target)`** (`src/storage/system_settings.py`), right
  after the existing demotion early-return: when the flag is set, `cfg.is_live` decides
  everything — `False` logs a warning ("Promotion evidence gate SKIPPED (paper-only override)
  for %s") and returns `[]` (promotion allowed unconditionally); `True` logs a *different*
  warning ("… is set but LIVE_TRADING=true — ignored") and falls through to the normal
  fill/fill-rate/close evidence check untouched. There is no third state at **promotion time**: a
  live account always gets the full evidence gate on any `/autonomy <level>`/`set_autonomy`
  request, regardless of this flag. (This alone does not cover a rung reached *earlier*, on
  paper, that is simply already sitting in the shared DB when a process starts in live mode —
  see the fix-round-1 subsection below for the second guard that closes that gap.)
- **No new back door.** `promotion_blockers` is the one function Telegram's `/autonomy <level>`,
  the web `set_autonomy` drain handler, and the new `scripts/autonomy.py` CLI all call — none of
  the three special-cases the bypass or duplicates its logic, so there is exactly one promotion
  gate with exactly one override, reachable from every surface identically.
- **`scripts/autonomy.py`** (new) backs `./ibkr autonomy [level]` (the `ibkr` dispatcher for this
  already existed from Task 6, pointed at a script that didn't exist yet until now). No args
  prints the current rung, its fill/fill-rate/close evidence (`autonomy_progress()`), and either
  the blockers to the next rung or that it's eligible. An argument (any `AutonomyLevel` value,
  case-insensitive) attempts that move through `promotion_blockers`/`set_autonomy_level`; a
  refusal or an unknown level name prints to stderr and exits non-zero.
- **Tests:** `tests/test_autonomy.py` gains `test_paper_bypass_clears_blockers` (bypass +
  paper → `[]`), `test_bypass_ignored_when_live` (bypass + live → still blocked, fresh DB has 0
  fills), and `test_bypass_off_by_default` (a bare `AutomationCfg()` — not `get_config()`, which
  would read this deployment's `true` — pins the code default `False`). `tests/test_live_cutover.py`
  gains a matching cutover-precondition assertion. Because `config/settings.yaml` now ships the
  bypass **on**, two pre-existing tests that assumed a bare evidence-gate refusal
  (`test_autonomy.py::test_promotion_is_refused_without_evidence`,
  `test_drain_controls.py::test_set_autonomy_promotion_refused_carries_the_blockers`) had to
  explicitly monkeypatch the flag back to `False` to keep testing what they were written to
  test — the bypass, not the gate it wraps.

### Fix round 1 (2026-09-30) — a rung reached via the bypass could carry into a live process

**Finding:** `promotion_blockers` only runs when a promotion is *requested* (a `/autonomy
<level>`, a web `set_autonomy` command, or `scripts/autonomy.py <level>`). The autonomy rung
itself is persisted in `system_settings`, in the same `data/income_system.db` file, for both
paper and live processes — there is exactly one stored value, not one per mode. So: run paper
with `paper_skip_promotion_gate: true`, promote to `full` with zero fills (the intended use of
this task), later reset the flag to `false` and flip `LIVE_TRADING=true` **without** first
demoting — the stored `full` rung would carry straight into the live process with no re-check,
since nothing previously re-validated a rung already reached once a process starts. The original
wording above ("structurally impossible on a live account") overclaimed: it was accurate for a
promotion *request*, not for a rung already sitting in the DB when a process starts.

**Closed by a second, independent, startup-time guard:**

- **`system_settings.enforce_live_autonomy_evidence() -> AutonomyLevel | None`** (new). Trigger:
  `get_config().is_live`, the stored rung is above `manual`. Action: re-validates that *current*
  rung against the real fill/fill-rate/close evidence via a new `_evidence_blockers(target)`
  helper — factored out of `promotion_blockers`'s body specifically so this check could call it
  **directly**, bypassing `promotion_blockers` itself: `promotion_blockers(stored_rung)` would
  trivially return `[]` here via its own demotion/no-op early-return (`target == current rung` is
  never "a promotion" needing evidence), so calling it literally, as first proposed, would have
  made this guard a no-op. If `_evidence_blockers` finds unmet criteria, demotes to `manual`
  persistently via `set_autonomy_level`, logs a WARNING naming the blockers, and returns the OLD
  level; otherwise returns `None` (including, always, in paper mode — pure no-op there).
- **Called once at the top of `approval_service._run_service`** (`src/notify/approval_service.py`)
  — the process that acts on the autonomy rung to auto-queue orders — before any IBKR connection
  or background loop, so a demotion always lands before the intraday scan loop (where
  `sender.py`'s `may_auto_open` decides auto-queue vs. a human tap) or the order-poll loop can run
  against the old rung. Confirmed this is the only process that needs the call: `may_auto_open`/
  `get_autonomy_level` call sites across `src/` are `sender.py` (invoked from inside
  `approval_service`'s own event loop — the intraday loop and the manual `/scan` handler, not a
  separate process), `command_drain.py` (also inside `approval_service`), and the API's
  `/options/controls` read (`src/api/routers/options.py`, display-only, read-only by construction
  per the web fence). The monitor process (`src/monitor/`, `scripts/run_monitor.py`) never reads
  the rung at all — auto-close runs on `automation.auto_close_enabled`, independent of the ladder,
  by design.
- Sends a best-effort Telegram notice when it demotes (`formatters.format_autonomy_demotion`,
  new formatter) — wrapped in its own try/except, same discipline as the adjacent startup
  notification send: a failed Telegram send can never block startup.
- **Tests** (`tests/test_autonomy.py`, temp DBs only): `test_enforce_live_autonomy_evidence_demotes_full_without_evidence`
  (live + stored `full` + no evidence → demoted, returns `full`),
  `test_enforce_live_autonomy_evidence_leaves_full_with_evidence` (live + stored `full` +
  `_evidence_blockers` monkeypatched to `[]` → unchanged, returns `None`),
  `test_enforce_live_autonomy_evidence_is_a_noop_in_paper_mode` (paper + stored `full` + no
  evidence → unchanged), `test_enforce_live_autonomy_evidence_is_a_noop_at_or_below_manual`
  (live + stored `manual` → unchanged, no evidence required at/below `manual`), and
  `test_startup_calls_the_live_autonomy_enforcement_before_the_auto_act_loops` — a source-order
  check (`approval_service.py`'s text: the call's index precedes both the intraday-loop and
  order-poll-loop creation indices), in the same spirit as the `execution_halted` token-grep in
  `tests/test_write_path_invariants.py`, since `_run_service` needs a live Telegram token and real
  IBKR connections and so isn't otherwise unit-testable.

**Both guards together, correctly stated:** the promotion-time guard (`promotion_blockers`,
original cut) keeps a live **promotion request** always evidence-gated regardless of the paper
flag; the startup guard (`enforce_live_autonomy_evidence`, this fix round) keeps a rung *already
stored* — however it got there — from running unchecked on a live process. See the corrected
"Live cutover gate" section below for the operator-facing step this adds: demote to `manual`
before flipping `LIVE_TRADING=true` — the startup guard is the backstop, not the plan.

**Preconditions before the actual flip (not yet met on this machine, so it has not been run):**
Tasks 1, 3, 5 and 6 deployed; `./ibkr status` healthy; the watchdog silent through one full RTH
session; and `automation.max_auto_trades_per_day`/`daily_loss_halt_pct`/`drawdown_halt_pct`/
`auto_close_enabled` unchanged from their current values. As of this writing IB Gateway is down
on this machine and the watchdog has not yet run silently through a full RTH session, so **the override was enabled in `config/settings.yaml` but the autonomy level itself was still `observe` in the stored DB** (it has been `full` since, checked 2026-12-30) — the operator ran `./ibkr autonomy full` by hand once the preconditions
above actually hold; nothing in this task changes the stored rung itself. The Rules Engine,
concentration caps, and the send-time re-validation gate every order exactly as before —
autonomy only decides who taps Approve, never what passes the risk gate.

---

## Built (2026-09-30 — scan-loop remediation Task 11: news-grounded review — keyless news search + bounded tool-calling research turn)

Task 10 gave the local Ollama reviewer deterministic FACTS and a rubric that references `N#`
(news) ids, but no news actually reached the prompt. Task 11 closes that gap with two keyless
pieces, both gated off entirely by `claude.tool_research_enabled: false` (default `true`):

- **`src/data/google_news_backend.py`** — `GoogleNewsSearchProvider`, the new
  `NewsSearchProvider` Protocol's only backend (`data.news_search_provider: google_news`).
  Keyless Google News RSS search (`https://news.google.com/rss/search`), parsed with stdlib
  `xml.etree.ElementTree` (no new dependency), wrapped in a new `google_news` circuit breaker
  plus an in-process, 15-minute-TTL per-`(query, days)` cache (module-level dict — the plan is
  explicit this stays in-process, not a DB table). Never raises: a network error, non-2xx, or
  malformed XML degrade to `[]`.
- **`src/claude/news_context.py`** — `build_news_block(symbols, *, per_symbol, days, max_items)`
  renders the strategist prompt's `=== NEWS ===` block: one search per distinct candidate symbol
  (combining `GoogleNewsSearchProvider` with, for an actual ticker, the existing yfinance
  `NewsProvider.get_headlines`) plus 3 broad-market headlines for `"stock market today"`,
  deduped globally by normalised title, titles truncated to 140 chars, capped at `news_max_items`
  (25), numbered `N1`-`Nk`. `news_block_for_candidates` (the convenience wrapper
  `ollama_runner.review_candidates` and `scripts/review_eval.py` call) never raises. Threaded
  into `strategist.build_prompt(..., news_block=...)` as a plain string — `build_prompt` itself
  still does no I/O, matching every other optional context block (`analytics`, `spot_prices`,
  `sector_context`) — on both the full-universe and single-ticker (`/scan TICKER`) paths.
- **`src/claude/ollama_tools.py`** — `research_turn(prompt, cfg)`: one `/api/chat` turn with a
  `search_news` tool available and an explicit instruction the model may call it up to
  `claude.max_tool_rounds` (2) times "for anything the NEWS block leaves open" or not at all.
  Each call executes against `GoogleNewsSearchProvider` (capped 5 results/call) and is appended
  as a `role: "tool"` message numbered to continue the NEWS block's `N#` ids. Returns the
  accumulated messages (not a review) for the caller's own final call. **Any failure — a model
  without tool support, a timeout, a malformed `/api/chat` response — returns `None` and
  `ollama_runner.review_candidates` falls straight back to the Task 10 single-shot
  `_generate`/`/api/generate` path**; enrichment can only add a review, never block one.
  `ollama_runner._generate_chat` (new) makes the caller's separate final call:
  `/api/chat` with the research turn's message history, `format=REVIEW_SCHEMA`, and **no**
  `tools`.

**Fence:** all three modules are enrichment tier — `tests/test_eval_skills.py::
test_news_and_tool_research_never_reach_the_deterministic_layer` asserts none of
`src.claude.news_context`/`src.claude.ollama_tools`/`src.data.google_news_backend` is importable
from `src/engine/`, `src/execution/`, or `src/strategies/`.

**Live-verified against the real local model, 2026-09-30 (`qwen3.5:4b`, IB Gateway down, no
scan competing for RAM):**
- `python -m scripts.review_eval --model qwen3.5:4b --runs 2` (7 real stored candidates, the
  NEWS block wired into `_build_production_prompt`): `prompt_eval_count=10,248` both runs
  (deterministic), wall time 76.2s/88.7s, 7/7 reviewed both runs, 0/14 empty evidence — well
  inside `ollama_timeout_seconds: 180`. No candidate cited an `N#` id; a direct
  `build_news_block(["META", "AMZN"], ...)` call confirmed the block held 13 real, current
  headlines, and none of the 7 candidates had earnings inside its trade window or a
  thesis-breaking headline, so the DECISION RUBRIC's "cite `N#` only when it argues against
  `sell`" correctly produced zero citations rather than a broken/empty block.
- A direct live call to `ollama_tools.research_turn` (one META candidate) confirmed `qwen3.5:4b`
  **does** call `search_news` live: it asked `"META earnings October 2026 guidance"`, the tool
  ran against the real `GoogleNewsSearchProvider`, and the 3 new results were numbered continuing
  from the NEWS block's existing ids (`N9`-`N11`) — round-trip in 2.1s (warm).
- A full `ollama_runner.review_candidates(..., tool_research_enabled=True)` call for one
  candidate completed in 33.3s and returned a review citing NEWS ids (`N3`, `N5`).
- The fallback path (a model without tool support / an `/api/chat` error) is verified by mocked
  unit tests (`tests/test_ollama_runner.py`), not live — `qwen3.5:4b` supports tools
  (`ollama list`'s `capabilities` includes `"tools"`), so there was no live failure to observe;
  forcing one would mean breaking the local Ollama server on purpose.

Tests: `tests/test_data_providers.py` (Google News RSS parsing, never-raises, 15-min cache,
circuit breaker), `tests/test_news_context.py` (new — block numbering/dedupe/truncation/cap,
market-query inclusion, never-raises), `tests/test_ollama_runner.py` (new — the research turn
calls `search_news` once and the final call carries no `tools` + `format`; an `/api/chat` error
falls back to the single-shot path and still returns a review), `tests/test_eval_skills.py` (new
fence test). `python -m pytest -q` 2442 passed (baseline 2425 + 17 new), `ruff check .` clean,
`mypy src` clean.

### Fix round 1 (2026-09-30) — no-tool-call handling, an unbounded fallback gap, and event-loop blocking

Code review caught two real gaps in the first cut above, both fixed same-day:

1. **The no-tool-call path was wasteful and had a silent failure mode.** When the model made no
   `tool_calls`, `research_turn` used to return the accumulated messages anyway — feeding the
   model's *unconstrained* reply (no `format`) into a second, `format`-constrained `/api/chat`
   call for no benefit: on a full multi-candidate prompt that reply alone can run to ~1.7-2k
   tokens (close to or past `tool_research_timeout_seconds`), and appending it as a trailing
   assistant turn to the final call risked Ollama treating it as a prefill. Separately, if that
   final call's content parsed to zero reviews (or the call itself failed), there was **no
   fallback at all** — the review was simply lost and recorded as a hard failure. Fixed:
   - `ollama_tools.research_turn` now returns `None` (not the messages) whenever the model makes
     no `tool_calls` — `review_candidates` goes straight to the single-shot `_generate` path
     (the NEWS block stays in that prompt either way, since it's built once before either path).
   - `review_candidates` now falls back to the single-shot `_generate` path whenever the
     research-turn final call returns `None` **or** parses to an empty review list — previously
     only the `None` case was retried.
   - New tests: `test_research_turn_returns_none_when_model_makes_no_tool_calls`,
     `test_review_candidates_falls_back_when_model_makes_no_tool_calls`,
     `test_review_candidates_falls_back_when_final_chat_output_is_unparseable`
     (`tests/test_ollama_runner.py`).
2. **The full-scan review call blocked the event loop, and the research path's worst case had
   no shared ceiling.** `scan.py`'s full-scan call site (`run_scan`) called `review_candidates`
   synchronously inside an `async def` — unlike `run_ticker_scan`'s single-ticker `/scan TICKER`
   path, which already used `loop.run_in_executor`. With the research turn able to chain a news
   fetch, a tool-offer call, a final call, and (with the fix above) a single-shot fallback, the
   theoretical worst case reached ~500s of frozen ib_async/Telegram/progress. Fixed:
   - `run_scan`'s Claude-review call is now wrapped in `loop.run_in_executor`, matching
     `run_ticker_scan`. New test `tests/test_scan_review_executor.py` proves this with a
     concurrency check (a slow, synchronous mocked `review_candidates` no longer prevents a
     concurrently-scheduled heartbeat coroutine from making progress) — verified the test
     actually catches the regression by reverting the fix locally and confirming the test fails
     (0.60s observed vs. the 0.5s threshold) before re-applying it.
   - The research turn and its final chat call now share **one** deadline,
     `claude.tool_research_timeout_seconds + claude.ollama_timeout_seconds` (240s by default),
     tracked via real elapsed wall time (`time.monotonic()`) rather than assumed from config —
     `research_turn`'s own timeout only bounds its `/api/chat` POST, not the tool-*execution*
     time after it. `ollama_runner._generate_chat` gained a `timeout` parameter; the final call
     gets `max(overall_deadline - elapsed, _RESEARCH_MIN_FINAL_TIMEOUT_SECONDS)` (10s floor)
     instead of a fresh, unshared `ollama_timeout_seconds`. The single-shot `_generate` fallback
     keeps its own full, unshared `ollama_timeout_seconds` budget, unchanged, per the review's
     explicit ruling. New tests: `test_review_candidates_final_chat_call_gets_remaining_budget`,
     `test_review_candidates_final_chat_call_timeout_never_below_the_floor`.

**Live-measured, 2026-09-30, `qwen3.5:4b`, research turn ON, a real 10-candidate
production-shaped batch** (the same `review_eval`-style inputs as the original Step 5 run, widened
to `--since 2026-08-01` to reach 10 distinct candidates: 7× META, 1× AMZN, 1× SOXL, 1× XLU):
- **Wall time: 153.5s** — comfortably inside the 240s shared research-path deadline and far under
  the ~420-500s theoretical worst case (research pair + single-shot retry + news fetch).
- **The model called `search_news`**: query `"Meta earnings date October 2026"`, `days=7`
  (call 1: `/api/chat`, `tools` present, `prompt_eval_count=13,863`, `eval_count=45` — a short,
  compact tool-call response, not the ~1.7-2k-token unconstrained reply fix round 1 guards
  against in the *declined* case).
- **Final structured call**: `/api/chat`, no `tools`, `prompt_eval_count=13,693`,
  `eval_count=2,410`.
- **10/10 reviewed**, and — unlike the original Step 5 sample, which had no risk-relevant
  headlines — this batch produced real news-driven differentiation: SOXL came back `wait`
  (`evidence=['F6', 'N11']`, confidence 0.65) and XLU cited `N17`; the other 8 (all `sell`) cited
  `F#` facts, mostly `F5`/`F7`.
- This single run did not exercise the fallback-to-`_generate` path live (the research turn
  succeeded), which is expected — see the fix-round-1 unit tests above for that coverage.

Tests (fix round 1): `python -m pytest -q` 2448 passed (2442 + 6 new), `ruff check .` clean,
`mypy src` clean.

---

## Bugs fixed (2026-09-29 — scan-loop remediation Task 10: Ollama review — schema, FACTS, rubric)

Known limitation closed: the production strategist reviewer (a local Ollama model, since this
deployment has no `claude -p` access) always said `"wait"` and misread option moneyness/earnings
timing. Root cause: `format: "json"` only grammar-constrains *some* valid JSON, not a specific
shape, so the model improvised field names/nesting under load and dropped candidates from
multi-candidate prompts; and the prompt gave the model raw numbers (strike, spot, earnings date)
with no explicit "is this OTM/ITM" or "is this earnings date inside the trade" computation, so a
small local model routinely got both wrong. Baseline measured 2026-09-29 (old prompt): 6/6 `"wait"`
on single-candidate prompts, 1/3 candidates reviewed on a multi-candidate prompt.

Fix, all in `src/claude/`:
- **Schema-constrained structured output.** `ollama_runner._generate(prompt, cfg, schema=REVIEW_SCHEMA)`
  sends Ollama's `format` as a JSON Schema (`REVIEW_SCHEMA`, `{"reviews": [ClaudeReview-shaped, ...]}`)
  instead of the bare `"json"` string — Ollama's structured-output mode grammar-constrains every
  generated token to the schema. `review_roll`/`write_journal_narrative` keep `schema="json"`
  since their single-object payload was already reliable under the old mode.
- **Deterministic FACTS block.** `strategist._candidate_facts(c, spot)` computes seven numbered
  facts (`F1` moneyness/OTM-ITM with correct wording per right, `F2` breakeven cushion, `F3`
  earnings-vs-expiry timing, `F4` credit vs the fair-value floor, `F5` IV-rank bucket — or
  "unavailable" when `iv_rank is None`, consistent with Task 9's neutral-score treatment — `F6`
  IV/RV read, `F7` the gate-pass statement) in Python, so the model reads facts instead of
  deriving — and sometimes misreading — them. A `=== DECISION RUBRIC ===` block tells the model a
  gate-passing candidate defaults to `"sell"` unless it can cite a specific `F#`/`N#` id, and to
  record the ids it used in the new `ClaudeReview.evidence: list[str]` field.
- **Parser.** `_parse_reviews` now unwraps `{"reviews": [...]}` (in addition to a bare array or a
  single object); an optional `requested_ids` argument (threaded through both
  `parse_claude_output` and `parse_ollama_review_output`, from both `runner.py` and
  `ollama_runner.py`) drops any review whose `candidate_id` wasn't actually requested and logs how
  many of the requested ids came back reviewed.
- **`summary` requested on every path**, not just the single-ticker deep-dive (a short 2-3
  sentence version on the full-universe path; the single-ticker path keeps the longer SUMMARY
  GUIDE variant).
- **`scripts/review_eval.py`** (new) replays stored `candidates` rows through the local
  reviewer to validate a model/prompt change before committing to it — see SETUP.md §13. Writes
  none of `candidates`/approvals/orders/`claude_memory`/the verdict ledger, but (fix round 2)
  building a production-shaped prompt via `scan.py`'s `_fetch_analytics` means it can populate the
  same shared, idempotent `price_history`/`fundamentals_cache` caches a live scan populates.

**Re-evaluated against real stored candidates** (7 rows since 2026-09-14, all META/AMZN CSPs; 2
runs each): `qwen3.5:4b` (the new active model, 3.4 GB, down from `qwen3:8b`'s 5.2 GB) reviewed
14/14 across both runs with 0 empty-`evidence` reviews and no cold-start timeout; `qwen3:8b` and
`qwen3.5:9b` (6.6 GB) matched on a warm run but timed out (>120s) on a cold load; `gemma4:e4b-it-qat`
(6.1 GB) matched `qwen3.5:4b`'s results but at nearly double the download for no measured gain.
Full table and the rejected `think: true` / `ollama_num_ctx: 8192` experiments (both blew their
budgets — a `think: true` call on the same prompt didn't finish in 180s, and the real 7-candidate
prompt already measures 8,413 `prompt_eval_count` tokens, above 8192) are in SETUP.md §14 "Model
choice".

**Fix round 1 (2026-09-30):** review caught three defects in the above.

1. **The single-ticker prompt asserted a gate pass that didn't happen.** `F7` and the DECISION
   RUBRIC's opening line always claimed "already PASSED the deterministic Rules Engine", but
   `scan.py`'s single-ticker `/scan TICKER` path (`cc_near_miss`/`csp_near_miss`) can send a
   candidate that failed every gate — sometimes alongside a genuinely passed one in the same call.
   Fixed: `_candidate_facts(c, spot, *, gate_passed=True)` omits `F7` when `gate_passed=False`,
   and `build_prompt` passes `gate_passed=not single_ticker`; the single-ticker rubric now opens
   with a neutral "judge them on the FACTS and NEWS... rather than assuming a pass" line instead,
   keeping the same sell/wait/skip definitions and evidence instruction. Also fixed in passing
   (same file, same prompt text): the `=== YOUR TASK ===` line still said "return a JSON array"
   after the output contract had already moved to `{"reviews": [...]}` — now consistent.
2. **The eval didn't represent the production prompt.** `review_eval._run_once` built the prompt
   with no `analytics`/`market_conditions`/`history` — the real scan (`scan.py`) sends all three,
   and up to `risk_limits.yaml`'s `portfolio.max_new_positions_per_run` (10) candidates, not the
   7 the original eval used. Fixed: `review_eval.py` now reuses `scan.py`'s own
   `_fetch_analytics`/`_load_memory` and `analytics.market_conditions.get_market_conditions` (the
   exact functions the real scan calls, none needing IBKR) to build a production-shaped prompt,
   and reports the real `/api/generate` metadata (`prompt_eval_count`, `eval_count`, timings).
   Re-measured `qwen3.5:4b` at a 10-candidate batch, cold (`ollama stop` first) and warm — see
   SETUP.md §14 for the full table. Real usage (worst observed ~15,100 tokens) was 92% of the old
   `ollama_num_ctx: 16384` (inside the review's ~20%-of-capacity danger zone), so `ollama_num_ctx`
   moved to `24576`; cold wall time (110-114s) left only ~10s of margin under the old
   `ollama_timeout_seconds: 120`, so it moved to `180`. `qwen3.5:4b` still cleared the brief's bar
   on the production-shaped prompt (three of four runs got full distinct-candidate coverage; the
   fourth returned a duplicate `candidate_id` while missing a different one — a robustness gap
   `review_eval.py` now reports explicitly rather than miscounting as full coverage), so
   `qwen3:8b` was not re-run production-shaped (the ruling only required that if the active model
   failed the re-check).
3. **The `keep_alive` rejection rested on a false premise.** Fix round 0 argued 2-minute
   `keep_alive` would turn every 15-minute scan cycle into a cold load — but the scan cycle
   (`scheduler.intraday_loop_minutes: 15`) already exceeds the *old* `keep_alive: 10m`, so the
   scan loop's review call was **already** cold-loading every cycle regardless. Checked the other
   three callers (EOD, single-ticker, roll alerts) for a real 2-10 minute repeated-call gap that
   would benefit from staying warm — found clustered roll alerts land seconds apart (same
   executor), not 2-10 minutes apart, and the other two paths have no fixed cadence at all. No
   deterministic case for keeping `10m` was found, so `ollama_keep_alive` moved to `2m` per the
   review's ruling; the cold-load latency from finding 2 was folded into the `ollama_timeout_seconds`
   decision above.

All three corrections are in `config/settings.yaml`'s comment block (with the measurements) and
SETUP.md §14. `python -m pytest -q`: 2425 passed (2424 + 1 new — `_candidate_facts`'s
`gate_passed=False` case; two existing gate-neutral-framing tests were extended in place, not
added). `ruff check .` and `mypy src` clean.

## Bugs fixed (2026-09-29 — scan-loop remediation Task 9: missing IV rank scored neutral, not zero)

Known limitation closed: `cash_secured_put.py`/`covered_call.py` scored a symbol with no IV rank
(`iv_stats.iv_rank is None` — no or flat `iv_history`) as `iv_score=0.0`, under IV's 30% block
weight in both strategies. That contradicted the risk gate, which already treats a missing IV
rank as "data unavailable" and never rejects on it (`min_iv_rank` only fires on a real,
below-threshold number) — so a data gap silently scored *worse* than the gate's own worst
tolerated case, sinking the candidate below `min_candidate_score: 55` with no visible reason on
the card. Root-caused in the 2026-09-29 scan-loop post-mortem (R7): TQQQ/UPRO/MAGS had 1
`iv_history` row and BAC had 0, all from an EOD IV-append stall (fixed separately, Task 4);
`iv_score=0.0` alone cost TQQQ **9 points** of `blended_score` (0.30 × 30, the gap between a
zero score and its actual post-backfill IV rank of 30.15) — enough on its own to keep it under
the floor even before the append stall was diagnosed.

Fix: both generators now read `missing_iv_rank_score` from `scoring_weights.yaml` (new key,
default `50` = neutral) and use it for the `iv_score` component only when `iv_rank is None` — a
real `iv_rank` of `0.0` (bottom of the 52-week range) is unaffected and still scores `0`. Each
constructs its `TradeCandidate` with `rationale_tags=["iv_rank_unavailable"]` in the missing case,
which `engine/decision_engine.py::select_top_candidates_detailed` now **merges** into its own
computed tags instead of overwriting `rationale_tags` wholesale (the pre-existing
`model_copy(update={"rationale_tags": _build_tags(c)})` would otherwise have silently dropped a
generator-set tag before the candidate ever reached Claude/Telegram — caught in self-review, not
in the original brief's file list, and covered by a new regression test,
`test_engine.py::TestSelectTopCandidates::test_preserves_tags_a_generator_already_set`). The value
lives in config, not code, so an operator can set `missing_iv_rank_score: 0` to restore the old
behaviour. See "How the scan works.md" §10 for the full component arithmetic (before and after).
The score floor itself (`min_candidate_score: 55`) was deliberately left unchanged — see the same
section for why.

**Fix round 1 (2026-09-29):** `strategies/rolling.py` had the same `iv_score=... else 0.0` bug —
a roll on a name with thin IV history showed a misleading `iv_score=0.0` on the ScoreCard line of
the Claude prompt and Telegram card, with no `iv_rank_unavailable` tag. Fixed identically (read
`missing_iv_rank_score` from config, tag merged into the candidate's existing tags). Display-only:
roll candidates sort by `roc_pct` and never pass through `score_candidates` or the score floor, so
this changes no roll ranking, `max_debit`, or `min_delta_reduction` economics — only what the
operator sees on the card.

---

## Built (2026-09-29 — scan-loop remediation Task 5: out-of-process watchdog)

`src/ops/watchdog.py` + `scripts/watchdog.py` (`python -m scripts.watchdog`). A one-shot health
check meant to be scheduled by launchd/cron, entirely outside `scripts.start`'s supervised process
tree — the point being that it keeps working when the whole stack (the thing every other alert
path lives inside of) has already stopped, which is exactly what went unnoticed 2026-09-15..22.
No IBKR connection, no clientId.

Seven pure-function checks composed by `run_checks(now, cfg)`: `supervisor` (`pgrep -f
"scripts.start"`), `gateway_port` (TCP connect to the configured IBKR port), `command_drain` and
`monitor` (heartbeat staleness — `monitor` only checked during RTH), `scan_loop` (RTH +
post-open-grace staleness of `intraday_scan_completed`; quiet while halted or past
`scheduler.entry_cutoff` since the final review's M1 fix), `eod` (on a trading day, `eod_grace_minutes`
past `scheduler.eod_report`, `eod_completed` must be dated today in ET — means the run *finished*,
not that every step inside it succeeded), and `iv_history` (any universe∪held symbol's newest
`iv_history` row more than `iv_max_stale_trading_days` trading sessions old, reported as one
message listing every offending symbol). `decide_alerts` is the **pure** state machine — it makes
no Telegram call itself, only decides what's due and returns `(alerts, candidate_state)`; sends on
ok→fail, re-sends every `realert_minutes` while still failing (**`iv_history` is the one
exception: it re-sends at most once per ET calendar day**, matching the brief's "evaluated once
per day" — the shared 60-minute `realert_minutes` would otherwise re-fire it roughly hourly all
day), sends a recovery notice on fail→ok. `main()` only commits a check's `candidate_state` entry
— i.e. only records an alert as delivered — once `send_telegram` for that message actually
returns `True`; a failed send leaves the check's state exactly as it was before that cycle, so the
very next 5-minute run retries immediately rather than the outage silently reading as "already
alerted" for a full `realert_minutes`/day when nothing was ever delivered. `send_telegram` posts
plain text with no `parse_mode` through the raw Bot API — deliberately not
`src/notify/formatters.py`'s MarkdownV2 path, so an escaping bug elsewhere can never silence the
one channel reporting the stack is down. `main()` never raises — any unexpected exception is
caught and alerted as its own "watchdog crashed: …" message before returning a non-zero exit code.

New `WatchdogCfg` (`src/common/config.py`) + `config/settings.yaml → watchdog:` block:
`interval_seconds` (300), `heartbeat_max_age_minutes` (10), `scan_max_age_minutes` (35),
`scan_grace_minutes` (20), `iv_max_stale_trading_days` (3), `eod_grace_minutes` (90),
`realert_minutes` (60), `deadman_url` (`""`).

**Known limitation (by design, not a bug):** none of this can detect the Mac itself being powered
off or asleep — no watchdog process runs at all in that case, so nothing alerts. Set
`watchdog.deadman_url` to an external dead-man-switch service (e.g. healthchecks.io); the watchdog
GETs it on every run where every check passes, and that external service is what notices the pings
stopping. Scheduling the script itself (a launchd plist or cron entry) was left to the operator at
the time this task shipped — **Task 6 (below) now does that on macOS** via `./ibkr install`'s
`com.ibkr.watchdog` agent; a non-macOS operator still schedules `python -m scripts.watchdog` by
hand (cron/Task Scheduler).

24 tests in `tests/test_watchdog.py` (pure-function checks, the alert state machine, plain-text
Telegram send, `run_checks`/`main` composition with everything IBKR/DB/subprocess monkeypatched).

**Review round 1 fixes (same day):** (1) an unsent alert used to be recorded as sent — `main()`
saved `candidate_state` unconditionally regardless of whether `send_telegram` succeeded, so a
Telegram outage at the start of an incident silently ate the alert for a full `realert_minutes`
window; `decide_alerts` now returns `(alerts, candidate_state)` instead of committing state
itself, and `main()` only promotes a check's entry once its send is confirmed, otherwise leaving
that check's state untouched so the next cycle retries immediately. (2) `iv_history` was re-firing
on the same hourly `realert_minutes` cadence as every other check, contradicting the brief's
"evaluated once per day" — it now re-alerts at most once per ET calendar date while it stays
failing (`_alert_due`).

---

## Built (2026-09-29 — scan-loop remediation Task 6: launchd agents + `./ibkr` control script)

`scripts/launchd.py` + `ibkr` (repo root, executable). Turns Task 5's "scheduling is left to the
operator" into one command on macOS: `./ibkr install` writes and loads two launchd
`LaunchAgent`s (`com.ibkr.supervisor` — `caffeinate -i -s <venv-python> -m scripts.start`,
`KeepAlive`, `ThrottleInterval` 30s; `com.ibkr.watchdog` — `<venv-python> -m scripts.watchdog`,
`StartInterval = watchdog.interval_seconds`), plus an opt-in third (`com.ibkr.gateway`,
`./ibkr install --with-gateway`, `KeepAlive: false` since IBC owns Gateway's own restart cycle).
`render_plists(repo, python, *, with_gateway, watchdog_interval) -> dict[str, bytes]` is pure
(`plistlib.dumps`, no string templates — the repo path's space, `~/Desktop/IBKR Investments`,
is never a hand-rolled XML-escaping concern) and fully unit-tested; `install`/`uninstall`/
`start`/`stop`/`status` drive `launchctl bootstrap`/`bootout`/`kickstart -k`/`print` against
whichever labels are currently installed on disk (`start`/`stop` skip `com.ibkr.watchdog` since
the final review's I3 fix, 2026-09-30 — only `install`/`uninstall` load/unload it). `./ibkr` (bash) wraps that CLI plus `logs
<name>` (tails `logs/<name>.log`), `watchdog` (`python -m scripts.watchdog`, a manual one-shot
outside launchd), and a dispatcher for `autonomy` (Task 12 built the target script,
`scripts/autonomy.py` — see its own "Built" entry above). `install`
refuses to run over a `scripts.start` process launchd doesn't already own — two supervisors
would fight over clientIds (`config/settings.yaml → ibkr.client_ids`); see `cmd_preflight`/
`conflicting_scripts_start_pids` in the "Bugs fixed" entry right below for exactly how that's
decided (it always checks, on every install including a re-install, not just when the
supervisor label isn't loaded yet).

24 tests in `tests/test_launchd.py` (plist rendering, parser wiring, `launchctl print` output
parsing, and — added in review round 1, see the "Bugs fixed" entry right below — the
`preflight` conflict-guard's pure decision function against fake pgrep/ps/launchctl text; no
real subprocess/launchctl call in any test, matching `tests/test_start_launcher.py`'s own
pattern of testing only the pure/parser surface and leaving the subprocess plumbing itself to
live verification).

**Cleared (2026-12-30: the gateway, watchdog and supervisor agents are loaded and running on this machine).** As found at the time: the repo's `.venv/bin/python` — a symlink chain through python.org's macOS installer
"framework" build — hangs inside CPython's own interpreter bootstrap (`getpath_readlines`,
before any of this project's code runs) when spawned by the **real** system launchd, on the
machine this task was verified on. Reproduced with a bare `python -c "print(...)"` plist (no
caffeinate, no reference to this repo, `WorkingDirectory=/tmp`), so it is unrelated to this
task's own code, to the repo living under `~/Desktop`, and to `caffeinate` — it reproduces with
launchd alone. The same command run from an interactive shell (this session's own Bash tool)
works instantly. Most likely cause: the process has never been granted Full Disk Access /
Files-and-Folders TCC access as a background (non-interactive-session) agent — see `SETUP.md`
§6c's "Known environment caveat" for the exact fix to try (grant Full Disk Access to
`/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app`) and what it means for
verification below.

**What *was* and wasn't verified live, given that hang:** the launchd control plane itself —
install, `KeepAlive` respawning a killed pid within ~2s (well under the ~30s the brief asked
for), `stop`/`start` (bootout, then a `kickstart -k`→fallback-`bootstrap` round-trip), and the
watchdog's real Telegram alert/recovery cycle (`./ibkr stop` → `./ibkr watchdog` delivered a
real "⚠️ supervisor: scripts.start is not running" alert, confirmed by `data/watchdog_state.json`
recording `last_alert`; `./ibkr start` → `./ibkr watchdog` delivered a real "✅ recovered:
supervisor" and cleared it) — all of that depends only on **process existence**
(`pgrep -f scripts.start`), which the hang doesn't affect (a permanently-hanging process still
matches `pgrep`). All of it was verified live and works. What was **not** verified: the
supervised daemons (approval service, monitor, API, research worker, EOD) actually coming up
under launchd on this machine, since the supervisor process never gets past Python's own
bootstrap to import `scripts.start` at all — `logs/launchd-supervisor.log` stays empty and no
`scripts.run_*` child ever spawns. The stack was left installed and running (per the task's
instruction) with this caveat open; an operator on a machine without this TCC gate (or one who
grants the Full Disk Access above) should see it come up cleanly, since nothing in `scripts.
launchd`/`ibkr` is implicated.

**`command_drain`/`monitor`/`scan_loop` are not "unrelated, pre-existing" failures — they're the
signal this exact wedge produces.** `./ibkr status`'s `supervisor` check only proves the
*process* exists (`pgrep -f scripts.start`), which a permanently-hung process still satisfies.
`command_drain`'s heartbeat (written by `approval_service`'s drain loop) and `scan_loop`'s
completion marker only ever get fresh once that code actually starts running — which, wedged at
Python's own interpreter bootstrap, it never does. So a `supervisor: OK` alongside a stale (and
staying stale) `command_drain`/`monitor`/`scan_loop` on this same machine is not a second,
unrelated problem to investigate — it is corroborating evidence of the one problem above, and
exactly the kind of thing Task 5's watchdog exists to expose (a process that's alive but not
doing its job). An earlier draft of this task's own report described the review-time
`command_drain` failure as "pre-existing, unrelated"; that was imprecise for the reason above,
caught in review round 1.

---

## Bugs fixed (2026-09-29 — Task 6 review round 1: install conflict guard bypassed on re-install)

**The install conflict guard only ran when the supervisor label wasn't already loaded.**
`./ibkr install`'s original guard (`pgrep -f scripts.start` while `launchctl print
gui/$UID/com.ibkr.supervisor` failed, i.e. the label isn't loaded) skipped the check entirely
once the label *was* loaded — meaning a *re*-install (the label already loaded from a prior
`./ibkr install`) could never catch a second, terminal-launched `scripts.start` running
alongside it, exactly the two-supervisors-fighting-over-clientIds scenario the guard exists to
prevent.

**Fix:** `scripts/launchd.py` gains a `preflight` subcommand that always looks for
`scripts.start` processes (`pgrep -f scripts.start`), then excludes the ones that belong to the
launchd-managed supervisor's own process tree — its own pid (`launchctl print`'s `pid = N`)
plus every descendant of that pid (`ps -eo pid,ppid`, walked transitively by `_descendants`).
Any pgrep match left over after that exclusion is a genuine stray, and `cmd_preflight` refuses
(exit 1, message on stderr) if any remain. `conflicting_scripts_start_pids` — the actual
decision — is a pure function over three already-parsed inputs (`pgrep_pids: list[int]`,
`job_pid: int | None`, `ppid_map: dict[int, int]`), so it's unit-tested against fake
pgrep/ps/launchctl text with no real subprocess call anywhere in the test file; three parsing
helpers (`_parse_pgrep_pids`, `_parse_ps_ppid_map`, `_parse_launchctl_print_job_pid`) sit
between it and the real commands, the same split `_parse_launchctl_print`/`cmd_status` already
used. `ibkr`'s `install)` case now calls `python -m scripts.launchd preflight` and checks its
exit code, instead of the inline bash pgrep/launchctl check (which is now dead code, removed
along with the `SUPERVISOR_LABEL`/`GUI_TARGET` bash variables that only that check used).

13 new tests (24 total in `tests/test_launchd.py`): the three parsing helpers, `_descendants`
over a multi-level tree and a leaf pid, and `conflicting_scripts_start_pids` for exactly the
three scenarios review round 1 named — no label loaded with a stray, label loaded with only its
own tree (no conflict), and label loaded plus a stray (the case the original bug could never
catch).

Also fixed in the same round: **SETUP.md §4** ("Automating Gateway login with IBC") carried a
second, hand-written `com.ibkr.gateway` launchd plist recipe using `KeepAlive: true` and
`launchctl load` — contradicting the same label `./ibkr install --with-gateway` renders with
`KeepAlive: false` (IBC owns Gateway's own restart cycle). Rewritten to point at `./ibkr install
--with-gateway`; the dangling "load this alongside `com.ibkr.start.plist` (§6)" reference (that
plist never existed post-Task-6) is gone with it.

Live-verification note for this round: **no launchd command was run.** The operator is actively
working the TCC hang above and asked that the currently-installed agents be left exactly as
they are; every fix in this round was verified via `tests/test_launchd.py` (24 passed, all with
mocked/fake subprocess output — no real `pgrep`/`ps`/`launchctl` call), `ruff check
scripts/launchd.py tests/test_launchd.py`, `bash -n ibkr`, and the full `python -m pytest -q` /
`ruff check .` / `mypy src` gate.

---

## Bugs fixed (2026-09-29 — AMD/GOOGL option chain intermittently selected IBKR's adjusted trading class)

- **Symptom:** AMD and GOOGL (both had a corporate action in their history) intermittently
  returned zero option-chain quotes from a scan — the exact `expirations=[] strikes=0` failure
  mode the 2026-06-18 "scan diagnostics" fix above was written for, but the earlier fix's own
  condition (`exchange == "SMART" and expirations`) was satisfied by the wrong chain: IBKR's
  `reqSecDefOptParams` also lists an *adjusted* trading class after a split/spinoff (e.g. `2AMD`)
  which is itself SMART-routed and carries one expiry, one odd strike. Taking "the first SMART
  chain with expirations" therefore picked the adjusted chain whenever it happened to sort ahead
  of the standard `AMD`/`GOOGL` chain in `reqSecDefOptParams`'s response — order is not guaranteed
  call to call, so the bug was intermittent.
- **Fixed:** `src/ibkr/market_data.py::_select_chain(chains, symbol)` replaces the old two-step
  `next(...)` fallback in both `get_option_chain_quotes` and `get_option_chain_quotes_async` with
  an explicit ranking: `tradingClass == symbol` first, then `exchange == "SMART"`, then the most
  expirations, then the most strikes — so the standard class always outranks an adjusted one
  regardless of list order, and the old empty-expirations fallback behaviour is preserved as the
  last two tiebreakers. The winning chain's `tradingClass` is now threaded through
  `_build_chain_contracts` into `src/ibkr/contracts.py::build_option`'s new `trading_class`
  parameter, so the qualified contracts themselves are pinned to the standard class (not just
  the strike/expiration scope) and logged (`tc=%s`) alongside `expirations=`/`strikes=`.
  Regression tests: `tests/test_market_data.py::test_select_chain_prefers_standard_class_over_adjusted_regardless_of_order`
  and its siblings (SMART-among-same-class tiebreak, richest-chain fallback, none-when-empty),
  plus `test_build_chain_contracts_sets_trading_class`.

---

## Bugs fixed (2026-09-25 — `AutoReconnect` gave up permanently; Gateway restart never picked up)

- **Symptom:** the web status card showed "IBKR connection" disconnected for ~9.5 hours even
  though IB Gateway was running again. Gateway had been stopped by hand at 14:21 SGT; the monitor,
  exec and scan `AutoReconnect` loops each burned their 20 attempts (~16 min of 2s→60s backoff,
  all `Connection refused` on port 4002), logged `CRITICAL … giving up. Restart the process`, and
  never tried again. When Gateway came back at 23:50 nothing was left to notice.
- **Root cause:** P1-10 capped the loop at `max_reconnect_attempts` and made the give-up
  permanent (`_reconnect_loop` returned), and nothing re-armed it — the intraday scan loop only
  logs `ib_scan disconnected — skipping scan`, and `_force_scan_reconnect`'s `disconnect()` is a
  no-op on an already-dead socket.
- **Fixed** (`src/ibkr/connection.py`): the cap now ends the *fast* phase, not the loop. After
  `max_reconnect_attempts` retries the loop logs CRITICAL once and enters **watch mode** — every
  `max_backoff` seconds (60s) it makes a bare TCP connect to the Gateway port (`_port_open`, 2s
  timeout) and only runs `connectAsync` once the port answers. A failed handshake (Gateway still
  mid-login, clientId still held) stays in watch mode; `stop()` still ends it. The probe uses no
  clientId and emits none of ib_async's `API connection failed` lines (the down period used to
  log ~3 error lines a minute). No new config keys. P1-10's intent — no connect storm — is kept.
- ~~Still open: a daemon that *starts* while Gateway is already down never attaches an `AutoReconnect`.~~ **Resolved 2026-12-30:** it watches the port and connects by itself. **Watch mode is verified live:** `IBKR reconnected` is logged by `[exec]` (11), `[monitor]` (11) and `[scan]` (12). The check asked for was stopping and restarting Gateway and watching `logs/system.log` for
  `IBKR reconnected` on all three of `[monitor]`, `[exec]` and `[scan]`.

---

## Built (2026-09-23 — System Explanation console)

A ninth `web/` nav section, `System Explanation` (`GET /nav` key `explain`, `web/app/explain/`,
`web/components/explain/`), giving a non-technical reader a visual, plain-English walkthrough of
the whole pipeline in place of reading `README.md`/`ARCHITECTURE.md` directly. Static content
only — no react-query, no fetch, nothing added to the web/trading fence surface
(`tests/test_web_fence.py` untouched) — so it carries no degraded/fallback story the way every
data-backed section does. `<ExplainShell/>` owns one `useState<TabKey>` (same shape as
`PortfolioShell`/`PnlShell`) across eight subtabs — Overview, Data In, Finding Trades, The Risk
Gate, Claude's Role, Approval & Execution, Watching & Adjusting, This Dashboard — each mounting a
shared `<PipelineMap/>` (the five straight-line pipeline stages as clickable boxes, that subtab's
own box `aria-current`, plus the watching-loop and this-dashboard side nodes) so the map is both
a "you are here" diagram and real navigation, a `<TiesInto/>` chip list per panel giving a
reasoned link (not just a label) to every related subtab, and a `<SourceRefs/>` list bridging back
to the real modules for anyone who wants to go past the plain-English version. Content is adapted
from README.md's existing "How it works" walkthrough (the WebLayerPanel instead mirrors
`docs/web/architecture.md`'s two-engine-model description, which isn't in README.md); every
`SourceRefs` path was checked against the tree, not guessed. `tests/test_api_meta.py` extended for
the new nav section; `web/components/explain/*.test.tsx` covers the shell's tab switching, the
pipeline map's click-to-navigate and `aria-current` state, and that every one of the eight panels
renders its map, ties-into, and source refs.

**Same-day visual pass (still 2026-09-23):** the first cut leaned on prose paragraphs and one
uniform grey `Callout`; a user comparing it against the HTML risk-gate-audit artifact from the
prior conversation turn asked for that artifact's readability — colour, bolding, cards, boxes —
applied here too, without abandoning `web/CLAUDE.md`'s "dark only / semantic tokens only" house
law or inventing new palette entries. The fix reuses the app's existing four semantic tokens more
deliberately instead of adding a fifth: `Callout` gained a `tone` prop (info=focus, positive=gain,
caution=unknown), each tone also changing the border treatment (solid/dashed) so it still reads
without colour, matching the rule `StageBadge`/`CheckRibbon` already follow elsewhere in this app.
Two new shared pieces — `Tag` (a small tri-tone mono eyebrow) and `FactCard` (one bordered box per
fact, replacing bullet lists with card grids) — plus `RangeBar` (GatePanel's delta-band/DTE-window
visual; the first draft placed the bound labels inside the filled region and they collided on a
narrow band, fixed by moving them above the track). `ExecutionPanel` draws the four-rung autonomy
ladder as an increasing-fill bar row; `WatchingPanel`/`WebLayerPanel` render their enumerated lists
as wrapped chip rows.

Asked how far this should spread beyond `/explain`, the user scoped it to **explanatory surfaces
only** — help text, empty states, non-data panels — explicitly leaving live data tables, pills,
and charts (Options/Portfolio/P&L) untouched, since those already carry their own established,
tested semantics (`Money`, `StageBadge`, `CheckRibbon`) this shouldn't disturb. Two candidates were
surveyed and rejected on inspection: `EmptyState` and `DegradedNotice` both already document a
*deliberate* minimalism (no icon circle per the P1 design spec; "no loss colour, no alarm chrome —
a degraded reading is expected, not a failure") that this redesign would have contradicted, not
extended. `IdealZoneBar` and `stock/SummaryPanel` are live numeric/data visualisations already
using `gain`/`loss` correctly for their actual meaning — also left alone. The one clear match:
`components/options/ReviewPanel.tsx` — Claude's five-field trade review, previously five identical
plain `<h3>`/`<p>` sections with zero visual differentiation — rebuilt on `explain/FactCard` +
`Tag` (a new `bodyClass` prop on `FactCard` keeps the review's body text at its original, more
prominent `text-sm text-content` weight rather than the explain tab's smaller caption default),
tagged Bull case/Bear case/Balance/Watch for/If challenged. First cross-domain reuse of an
`explain/` component, following the precedent `pnl/` already set reusing `portfolio/Money`.

All green: `python -m pytest -q` (2267 passed), `ruff check .`, `mypy src/api/routers/meta.py`,
`cd web && npx vitest run` (446 passed, 34 of them new — one test file per new shared component
plus `ReviewPanel.test.tsx`) `&& npm run lint`.

**Two more same-day layout fixes:** the left rail scrolled away with the page on anything taller
than one screen — `app/layout.tsx`'s root row was `min-h-screen` (a page that scrolls as one
document), not a fixed-height frame with two independently scrolling panes. Changed to `h-screen
overflow-hidden` on the row, `overflow-y-auto` on both `<Rail/>` and `<main/>`, so the rail now
stays pinned regardless of how long a page's content runs. Separately, every `/explain` subtab's
content was capped at `max-w-[70ch]` — reasonable for the prose paragraphs, but it was also
squeezing every `FactCard` grid and `RangeBar` from the visual pass above down to prose width
whether or not they needed it. The cap is gone from `PanelShell` and `ExplainShell`'s own header
dek; content now runs the full width of the main pane on all eight subtabs.

---

## Removed 2026-08-10

Task 16 of the Phase 1–3 remediation plan
(`docs/superpowers/plans/2026-08-10-remediation-phases-1-3.md`) deleted four subsystems that had
accumulated but were not earning their keep. Each is gone from `src/`, `scripts/`, `config/`, and
the test suite — nothing in this list is "not built," it was built, used briefly or never, and
removed.

| Removed | Why |
|---|---|
| **Skill-proposal loop** (`src/claude/skills/`, `src/claude/eval/metrics.py`, `scripts/propose_skill.py`, `scripts/skills.py`, `scripts/evaluate_verdicts.py`, `config/skills/`, `ClaudeCfg.skills_enabled`) | Verdict scoring (calibration + EV vs the deterministic baseline) measured the calibration of a model whose verdict is deliberately inert in auto mode — the Rules Engine gates and sizes every trade; Claude only enriches — and needed years of closed trades to produce a meaningful held-out score. The skill loop that drafted reasoning playbooks from that scoring was accordingly unfounded. The **outcome ledger** and **close reconciler** (`src/claude/eval/ledger.py`, `reconcile.py`) are kept — they are cheap, and **score-vs-outcome analysis** (`score_metrics.py`, N22) still reads them to check whether `scoring_weights.yaml` is earning its keep. |
| **Named trading profiles** (`src/common/profile.py`, `config/profiles/`, the `/profile` Telegram command, `get_effective_risk()`/`get_effective_weights()`) | Four parameter overlays (`default`/`conservative`/`balanced`/`aggressive`) on a system that has not validated even one parameter set live. Every call site now reads `get_config().risk`/`get_config().weights` directly — mechanically identical to the `default` profile's behavior, since a profile was always just a deep-merge overlay on the same base config. |
| **`option_quotes` table** (`OptionQuoteRow`, `persist_chain_quotes`, `purge_old_option_quotes`) | Write-only: one row per symbol per scan, with a pruning job and zero readers. The S1/S10 intraday-materiality gate this was once thought to feed is served entirely by the separate `scan_state` table. |
| **`annualized_roc` scoring weight** (`ScoreCard.annualized_roc_score`, `strategies/_scoring.annualized_roc_score()`, the `annualized_roc` key in `scoring_weights.yaml`) | Shipped at `0.0` (off) since introduction and never raised — superseded by the VRP floor (D2, `income.require_vrp_edge`), which gates on the same "is this premium worth selling" question where the risk engine already checks it, rather than as an optional ranking dimension nobody enabled. |

Behavior is unchanged for every account currently running the `default` profile (i.e. all of
them) — this cleanup removes dead code paths, not live functionality.

---

## Bugs fixed (2026-09-16 — options console audit: stranded live confirmation, vanishing approved approvals, reload data loss, invisible live-regate rejections, dead review preview, contracts fallback bug, live-quote reason labels)

A comprehensive audit of `web/` (frontend), `src/api/routers/options.py` (backend), and the
Rules Engine gate-reason surfacing found several defects in the approve/track flow, on top of
an in-progress "M3b" branch (Submitted/Rejected tabs, `TickerPillBar`) that already had most of
the infrastructure but two live bugs in it. All fixed together; full suite green (2260 backend,
390 frontend), `ruff`/`mypy`/`npm run lint`/`npm run build` clean.

- **Live-mode Approve stranded its own second confirmation.** `DecideControls` moved a card to
  the Submitted tab the instant `submitCommand` resolved, even when `needs_confirmation: true` —
  but only ever restored a remounted card's `initialCommand` into the plain `command` slot, never
  `liveStep`. The LIVE confirmation dialog vanished with the old mount; the approval's server-side
  status was still `"pending"`, so the new mount also still offered fresh Approve/Reject buttons,
  inviting a duplicate command. **Fix:** `initialCommand.needs_confirmation` now routes to
  `liveStep` instead of `command` on mount. Also fixed a latent duplicate-submit window: `liveStep`
  now counts toward `inFlight` (there is no command id to poll until the token is released, so
  `current` alone missed it) — Approve/Reject were previously clickable while the dialog was open.
- **An approved approval had nowhere to be tracked.** The Rejected/Expired tab filtered to
  `status === "rejected" || "expired"` only; `onApprovalSettled` never fires for `applied`
  (correctly — the approval already left the pending query). Net effect: the one outcome most
  worth tracking — a trade that actually went through — silently dropped off both the Approvals
  and Submitted views with no history view anywhere. **Fix:** renamed to the Decided tab,
  filtering `status !== "pending"` (covers approved too).
- **A page reload during a pending live confirmation lost all state.** `submitted`
  (`app/options/page.tsx`) and `command`/`liveStep` (`DecideControls`) were plain `useState`,
  gone on reload — the card reappeared in Approvals with fresh, clickable buttons (the backend's
  `_process_button` idempotency already made a resulting double-approve a safe no-op, "Already
  approved", but the UX was still broken and confusing). **Fix:** `lib/commands.ts` gained
  `loadPersistedCommand`/`savePersistedCommand`/`loadAllPersistedCommands`, a small localStorage
  layer keyed by approval id. `DecideControls` falls back to it on mount whenever no
  `initialCommand` prop is given (a reload, or the detail page, which never received
  `initialCommand` from a parent at all — this fixes that surface too, for free); the options
  page seeds its `submitted` map from it after mount. Cleared once the command goes terminal.
- **A live order-send-time re-gate rejection was invisible in the web console.** `risk_engine
  .validate_live_quote`'s second gate (delta drift / collapsed mid / no live market between
  approval and order-send) can reject an order, and `GET /options/orders?state=rejected` already
  returned it with a `detail` reason — but `OrdersTable` only ever queried `state=working` and had
  no `detail` column, so the only place to see why a live order didn't fill was Telegram or the
  DB. **Fix:** added a Working/All/Rejected filter and a Detail column.
- **The 4 live-quote gate-reason codes had no human-readable label anywhere.** `live_no_mid`,
  `live_greeks_required`, `live_delta_out_of_range`, `live_premium_collapse` were missing from
  both `src/api/routers/options.py::_REASON_LABELS` and `src/notify/formatters.py
  ::_REJECT_REASON_LABELS` (kept in parity by `tests/test_reason_label_parity.py`). Worse,
  `src/execution/executor.py`'s live-regate-rejection path stored/announced the **raw Python list
  repr** of the reason codes — `row.detail` (what the new OrdersTable Detail column renders) read
  literally `"Live re-validation failed: ['live_premium_collapse']"`, and the same string went to
  Telegram and `send_order_notification`. **Fix:** added all 4 codes to both label dicts with
  identical phrasing; `executor.py` now humanises via `_humanize_reject_reason` before writing
  `row.detail` or building any message. New test:
  `tests/test_execution.py::test_execute_candidate_humanizes_live_regate_reasons`.
- **`ApprovalCard`'s why/risks preview was dead code.** It read `approval.review` via a type-cast
  hack, but `GET /options/approvals` (`ApprovalSummary`) never actually carried `review` — only
  the detail route did. The block never rendered in production. **Fix:** added `review:
  ClaudeReviewPayload | null` to `ApprovalSummary`, batch-fetched (one query, not N) in
  `list_approvals` via the new `_latest_reviews_by_candidate` helper; `ApprovalCard` now reads the
  real field, so triage from the list needs no click-through for the two most load-bearing review
  fields.
- **`_build_summary`'s contracts fallback was dead logic.** `contracts = snap_fields.get
  ("contracts") or (1 if cand is None else 1)` — both ternary branches evaluate to `1` regardless
  of `cand`. A pre-freeze approval with `snapshot=None` (predates the snapshot feature) always
  displayed `contracts=1` even when the joined `CandidateRow.payload` carried the real,
  possibly-multi-contract size — understating position size to the operator. **Fix:** falls back
  to `cand.payload.get("contracts", 1)`. New test:
  `test_contracts_falls_back_to_candidate_payload_when_snapshot_is_null`.
- **Data-completeness additions** (none were bugs, but closed gaps the audit flagged against
  "track everything, assess validity without extra round-trips"): `symbol`/`since`/`until` query
  params on `GET /options/approvals`; a new `GET /options/assessed/runs` endpoint listing past
  full-scan run ids (excludes `scan-`/`ticker-` single-ticker runs, same as `run=latest`) so the
  Assessed tab has something to browse history by, instead of requiring an already-known
  `run_id`; `order_id`/`fills` added to `ApprovalDetail` (one response now chains
  approval → order → fills, where before this took three separate requests across
  `/options/approvals/{id}`, `/options/orders`, `/options/fills`) with a corresponding Fills
  section on the approval detail page, rendered only when non-empty.

Docs updated: `docs/web/api.md` (Approvals/Orders/Assessed sections, the new `runs` endpoint),
`docs/web/openapi.json` (regenerated, `tests/test_openapi_current.py` green), `web/lib/api-types.ts`
(regenerated via `openapi-typescript` against the local `openapi.json`, not hand-edited),
`web/CLAUDE.md` (Decided tab, OrdersTable filter, DecideControls persistence, lib/commands.ts).

---

## Bugs fixed (2026-09-11 — permanent promote/roll_request dedupe keys; order-idempotency doc correction; large-position slot accounting; phantom near-miss ranking; fill-recovery doc correction; share-ownership re-check at execution; unqualified-contract subscriptions; fresh earnings re-check at execution)

Worked through the "Remaining known issues" list end to end. Two items closed:

- **`promote`/`roll_request` permanently dedupe against their first `applied` command.**
  `dedupe_key_for` keys `promote` on `candidate_id` and `roll_request` on the bare
  `position_symbol` — both stable for the life of a contract/position, unlike `approve`'s
  per-decision `approval_id`. `enqueue_command` matched a `dedupe_key` regardless of the
  existing row's status, so a *second* `roll_request` for a symbol — days or months later, on
  an entirely different position — deduped to the first, already-`applied` command:
  `200`/`created: false`/`status: "applied"`, no new command, the drain never ran, and
  `<ShortsRow/>` rendered the OLD command's result as this request's answer. `promote` had the
  identical shape: re-promoting after the first approval expired silently no-op'd with a stale
  "Applied" receipt. **Fix:** `enqueue_command` (`src/storage/app_commands.py`) now scopes its
  dedupe lookup to `status == "pending"` rows only — two clicks while one is in flight still
  collapse to one command, but once that command is applied/failed/expired the key is live
  again. This required a schema change: `AppCommandRow.dedupe_key` carried a **global** `UNIQUE`
  constraint, which would have rejected the second insert outright once the app layer allowed
  it through. Replaced with `uq_app_commands_dedupe_key_pending`, a partial unique index scoped
  to `status = 'pending'` (`src/storage/db.py`'s `_PARTIAL_INDEXES`, the same shape as
  `uq_orders_active_candidate`). SQLite has no `ALTER TABLE ... DROP CONSTRAINT`, so
  `db._ensure_app_commands_pending_only_dedupe` rebuilds any table still carrying the old
  constraint (copy rows into a fresh table, drop the old one, rename) — idempotent, runs once
  per DB on `init_db()`, a no-op on a table already migrated or created fresh.
  `approve`/`reject` are unaffected in practice: `_apply_approval_decision` already treats
  re-deciding an already-decided approval as a safe no-op ("Already approved"/"Already
  rejected"), so a fresh command row created after the first applied just replays that no-op
  instead of reusing the old row's response.
  **Tests:** `tests/test_storage_app_commands.py::test_a_dedupe_key_only_matches_a_pending_row`;
  `tests/test_storage_db_migrations.py` (4 new tests covering the rebuild itself — the old
  constraint is gone, pre-existing rows survive untouched, a re-promote after the migration
  gets a fresh row, and running `init_db()` twice is a no-op). Full suite green (2220 passed).
  Docs: `docs/web/commands.md`'s `promote`/`roll_request` sections, `ARCHITECTURE.md`'s
  `app_commands`/`app_commands.py`/`db.py` entries.
  **Operational note:** the migration runs the next time any process calls `init_db()` — it
  was not run against the live `data/income_system.db` in this session because
  `scripts.run_approval_service` had it open; restart that process to pick up the fix (the
  rebuild is transactional and safe, but not designed to race a concurrent writer on the table
  it is rebuilding).
- **"Order idempotency" bullet corrected — the residual race it described was already closed.**
  The bullet claimed the cross-approval race (two different approvals of the same candidate
  both slipping past the application-level `has_active_order` check) was still open, needing "a
  partial unique index on `orders.candidate_id`." That index (`uq_orders_active_candidate`) was
  already shipped, along with the `except IntegrityError` handling that turns a genuine race
  into a safe no-op, in an earlier "Harden automated-mode safety" commit — and both are covered
  by existing tests (`test_partial_index_blocks_two_working_orders`,
  `test_manual_approve_skips_duplicate_when_active_order_exists`). No code change; the bullet
  above is corrected in place rather than left to mislead the next reader.
- **Large-position slot: the check was cumulative, `charge`'s consumption of it was not — and
  neither was the seed.** `capital._fits`/`validate_candidates` correctly *require* a free
  slot whenever a ticker's cumulative collateral (existing book + the new lot) crosses
  `max_collateral_per_ticker_pct`, but `capital.charge` only marked a slot **used** when the
  accepted candidate's own *marginal* collateral crossed that threshold — so a chain of
  individually-small candidates on one ticker could cumulatively cross the cap without ever
  registering as large, letting more than `max_large_positions` tickers end up cumulatively
  over the 10%-of-NLV line. A second, previously-undocumented gap: `seed_budgets` never
  registered a ticker as large from EXISTING positions either, so a name already over the cap
  purely from the current book (no candidate had touched it yet this scan) didn't occupy a
  slot at all. **Fix:** `Budgets.large_slots_used: int` is now `Budgets.large_tickers: set[str]`
  — a slot belongs to a ticker, not to a candidate, so adding an already-large symbol is a
  no-op rather than a second slot consumed. `charge` adds the symbol whenever cumulative
  collateral (not marginal) exceeds the cap; `seed_budgets` takes an optional keyword-only
  `caps` and does the same for existing positions up front; both `_fits` and
  `validate_candidates`'s inline mirror now check `symbol not in budgets.large_tickers` before
  requiring a free slot, so a ticker that already holds one never needs a second. No dollar cap
  was ever breached by the old gap — the 25%-of-NLV `max_pct_per_ticker_large` ceiling, cash,
  the CSP budget, and the risk-unit caps are all still enforced cumulatively per candidate
  regardless — this closes the slot-counting gap itself.
  **Tests:** `tests/test_capital.py` —
  `test_charge_marks_the_large_slot_used_on_a_cumulative_not_marginal_crossing`,
  `test_seed_budgets_marks_a_ticker_already_over_cap_from_existing_positions_as_slotted`,
  `test_seed_budgets_without_caps_leaves_large_tickers_empty`. Full suite green (2223 passed).
- **"Closest near-miss" ranking could surface a phantom, unpriced contract instead of a genuine
  near-miss.** `_rank_assessed` (`src/orchestrator/scan.py`) sorted a cycle's rejected
  candidates by `AssessmentStage` first, then broke ties within a stage purely by
  `blended_score` — and `blended_score` (`engine/scoring.py`) is a weighted blend of
  iv/technical/fundamental/liquidity/assignment-safety scores with **no dependency on whether
  the contract has a live bid/ask or a nonzero premium**. When every candidate reaching a
  cycle's "closest" slot failed at the same early stage, a contract whose quote never priced
  (forced to $0.00, tagged `no_two_sided_market`) could still score in the normal range on the
  other four components and outrank a contract with a real, priced (if insufficient) premium —
  displacing a genuine near-miss with a phantom one on the Telegram card. **Fix:** the sort key
  now carries an extra tie-break — a contract tagged `REASON_NO_MARKET` always sorts below every
  priced peer in the same stage, however it scored; priced-vs-priced and unpriced-vs-unpriced
  ties still break by score exactly as before. Contracts are never excluded from
  `result.assessed` or the audit trail — only de-prioritized as the surfaced "closest miss".
  **Tests:** `tests/test_scan_near_misses.py` —
  `test_an_unpriced_phantom_does_not_outrank_a_genuine_priced_near_miss`,
  `test_two_unpriced_phantoms_still_break_ties_by_score`. Full suite green (2225 passed).
- **"Post-reconnect fill recovery" bullet corrected — the "startup only" residual it described
  was already closed.** The bullet claimed fill recovery ran only at process startup, so a fill
  landing during a mid-session reconnect would wait for the next restart. SYSTEM_REVIEW F7 (see
  below) already wired the same `reconcile_orphan_fills`/`reconcile_external_closes` into every
  intraday RTH cycle, not just startup — recovery now happens within one
  `intraday_loop_minutes` interval. Added
  `test_intraday_loop_runs_periodic_fill_reconciliation_when_exec_is_connected` as a direct
  regression guard on that wiring (previously only the recovery logic itself was tested, not
  the loop calling it every cycle). No code change; the bullet is corrected in place.
- **Share ownership at execution: CC candidates never re-verified underlying share ownership
  before sending the order.** If shares were sold (manually, or by an assignment the
  reconciler hadn't caught yet) between scan and execution, a naked call could result. **Fix:**
  a new `strategies.covered_call.uncovered_call_capacity(positions, underlying) -> int` helper
  (the same `floor(shares/100) - existing short calls` formula `screen_cc_candidates` sizes
  with, extracted so a read-only caller doesn't re-derive it) is checked in
  `execution/approval.py::process_queued_orders`'s Phase 1 re-validation — the same pass that
  already re-checks cumulative risk/concentration budgets — against the **fresh** position
  snapshot it already fetches for that pass (no new IBKR round-trip). Covered calls are never
  grouped/deduped by the risk gate, so two QUEUED calls on the same underlying from different
  scan cycles can both reach this loop; a per-underlying `cc_shares_committed` running tally
  (mirroring `capital.py`'s greedy budget-consumption model) makes the second one see what the
  first already claimed, not just the static snapshot, closing a batch-level gap the naive
  per-candidate version of this check would have missed. A rejection cancels the order with
  `insufficient_shares_at_execution` — additive only, same as every other send-time re-gate;
  never places a smaller order on the caller's behalf.
  **Tests:** `tests/test_strategies.py` — `test_uncovered_call_capacity_matches_the_screen`,
  `test_uncovered_call_capacity_ignores_other_underlyings`,
  `test_uncovered_call_capacity_zero_without_shares`; `tests/test_execution.py` —
  `test_process_queued_orders_rejects_covered_call_without_enough_shares`,
  `test_process_queued_orders_allows_covered_call_with_enough_shares`,
  `test_process_queued_orders_two_covered_calls_same_underlying_second_rejected`. Full suite
  green (2232 passed).
- **Unqualified contracts in monitor/greeks enrichment — worse than documented, and provably
  so without a live session.** The former bullet here said `cancelMktData` "may not match the
  subscription, leaking lines" and that it "needs a live session to verify actual impact." It
  didn't need one: `build_option` returns an unqualified `Option` (`conId=0`), and ib_async's
  own `Contract.__hash__` **raises `ValueError`** for a contract with no `conId` —
  `IB.reqMktData` hashes the contract internally (`Wrapper.startTicker`) before any network
  call, so the crash is 100% local and reproducible with no TWS/Gateway connection at all (a
  three-line script instantiating a real `ib_async.Option` and calling `hash()` on it
  demonstrates it). Both `IntradayMonitor._refresh_subscriptions` and
  `enrich_positions_with_greeks_async` built exactly this unqualified contract and passed it
  straight to `reqMktData`, wrapped in a bare `except Exception: log.exception(...)` that
  silently swallowed the crash — meaning **every** short-option market-data subscription in
  the intraday monitor, and **every** call to the greeks-enrichment helper, has always failed
  silently. Not a line leak: a complete, silent no-op. The monitor's `pendingTickersEvent`-driven
  roll/assignment triggers were never actually receiving live ticks for options through this
  path, and `enrich_positions_with_greeks_async`'s `.delta` output (feeding the EOD report's
  net-delta exposure) was always `None`. **Fix:** both call sites now qualify before
  subscribing — `enrich_positions_with_greeks_async` batches the whole request through
  `contracts.qualify_options_async` (mutates contracts in place, so the already-qualified
  object is reused for `reqMktData` and later `cancelMktData`, matching the pattern already
  used correctly elsewhere — `executor._fetch_quote`, `roll_executor._fetch_leg`,
  `profit_take._quote_short`); the monitor qualifies each newly-opened position's contract
  individually right before subscribing (new positions per refresh cycle are typically 0–2,
  so no batching/chunking concern the way a chain-fetch cartesian has). The monitor's own
  comment claiming "ib_async matches by reqId... a freshly-built unqualified Contract silently
  no-ops" was itself wrong and is corrected in place. **Tests:**
  `tests/test_ibkr_portfolio.py` (new file) —
  `test_enrich_positions_with_greeks_qualifies_before_subscribing`; `tests/test_monitor.py` —
  `test_refresh_subscriptions_qualifies_before_reqmktdata`. Both use a small `_RealishIB` test
  double that delegates to ib_async's REAL `Wrapper.startTicker`/`endTicker` instead of a
  generic `MagicMock` — a `MagicMock`'s `reqMktData` never raises regardless of whether the
  contract passed to it is qualified, which is exactly why this bug was invisible to every
  existing test that mocks `ib` generically (`test_double_subscribe_prevention_on_repeated_refresh`
  patches `build_option` to return a `MagicMock` outright). Two shared test fixtures
  (`test_monitor.py::_make_monitor`, `test_monitor_snapshot.py::_make_monitor_env`) needed
  `qualifyContractsAsync` added to their mock `ib` for the new `await` to resolve. Full suite
  green (2234 passed).
- **Overnight stale data: the send-time re-gate never re-checked earnings.**
  `validate_live_quote` (the executor's fresh-quote re-gate) checks delta and price but not
  DTE or earnings; those came from the scan-time DB record. A Friday-approved trade executing
  Monday morning never re-checked whether earnings had been announced over the weekend —
  `execution/approval.py`'s Phase 1 already recomputed a fresh `dte` from the stored expiry,
  but `next_earnings` stayed frozen at whatever the scan saw, so the earnings-blackout check
  inside `validate_candidates` (which Phase 1 already re-runs) judged a stale date. **Fix:**
  Phase 1 now also re-fetches `next_earnings` via `analytics.fundamentals.get_fundamental_stats`
  alongside the existing fresh-DTE recompute, before `validate_candidates` runs — no change to
  `risk_engine.py` itself, since the blackout check already reads whatever `next_earnings` the
  candidate carries. Kept cheap deliberately: `get_fundamental_stats` is TTL-cached (1 day when
  a known earnings date is within ±2 weeks of today, else 30), so this is a DB read in the
  common case, not a fresh yfinance call on every ~30s poll cycle for every queued order — a
  real yfinance round-trip during this work measured ~2.7s, which at even a handful of QUEUED
  orders per poll would have made the loop unacceptably slow if it fired unconditionally.
  Explicitly out of scope (see the `next_earnings=None` bypass entry below, reviewed the same
  day and left as-is by design): a candidate whose earnings date was *unknown* at scan time and
  only gets announced over the weekend is not caught by this fix, because the persistent cache's
  own TTL only drops to 1 day once a date is already known and imminent — `next_earnings=None`
  stays cached for up to 30 days. That is a narrower, accepted gap, not a regression from today.
  **Tests:** `tests/test_execution.py` —
  `test_process_queued_orders_uses_a_fresh_earnings_date_not_the_frozen_one` (uses the REAL risk
  engine, not a mocked verdict, so the blackout check actually runs); a new autouse
  `_no_network_fundamentals` fixture in the same file defaults every other test's
  `get_fundamental_stats` to a fast "no known earnings" stand-in, so the 14 pre-existing
  `process_queued_orders` tests don't silently start making real network calls now that Phase 1
  calls a new I/O boundary unconditionally. Full suite green (2235 passed).

## Bugs fixed (2026-09-11 — risk gate: a symbol's own candidates were competing against each other for its own shared budget)

Two weeks of paper-scan rejects showed 95 of 96 `concentration_limit` rejects were TQQQ — a
symbol the account held **zero** position in. `validate_candidates` (`src/engine/risk_engine.py`)
walked *every* pass-1 survivor through the cumulative, shared-budget checks (per-ticker/sector
risk units, the large-position slot, total CSP collateral, the cash buffer) individually, in
score order, exactly as designed for cross-symbol competition — but a single busy scan cycle can
produce a dozen-plus strikes/expiries for one active name, and nothing kept those siblings from
walking the same per-ticker budget one after another until it was gone, rejecting the rest of its
own name's candidates as "concentrated" against exposure that was never real.

- **Two-pass split.** Pass 1 (independent per-candidate gates: ROC/yield/VRP, IV rank/RV, DTE,
  delta, contracts, earnings, margin) is unchanged. Before pass 2, a new
  `_select_budget_representatives` helper groups pass-1 survivors by `(underlying, strategy)` and
  keeps only the single highest-scoring one per group — candidates are pre-sorted by
  `blended_score` desc, so the first survivor seen per group wins. Every other survivor in the
  group is rejected with a new reason, `dedupe_pre_gate`, *before* it ever touches `budgets`/
  `caps` — it never had a chance to compete for the shared budget at all, unlike before.
- **Covered calls and rolls are excluded from grouping entirely** — they never reached the shared
  budget checks before this fix either, so there's nothing on them to dedupe.
- **Cross-symbol competition is untouched.** Representatives from different symbols still walk
  pass 2 in the same score-sorted order as before, competing for the shared sector/CSP/cash caps
  exactly as D1/Phase B intended — this fix only stops a name from competing against itself.
- **New reason code labelled.** `dedupe_pre_gate` → "a better strike on this name already claimed
  the shared risk budget" in both `src/notify/formatters.py`'s `_REJECT_REASON_LABELS` and
  `src/api/routers/options.py`'s `_REASON_LABELS`, so the Telegram card and the web options view
  read it the same way instead of falling back to a de-snake-cased reject code.
- **Tests:** `tests/test_engine.py::TestBudgetDedupeAcrossSameSymbol` (4 new tests — only the
  best-scoring sibling reaches the budget, a representative that fails the cumulative gate is not
  replaced by a sibling, covered calls are never grouped, different symbols still compete by
  score) plus a rewritten `test_cumulative_concentration_across_same_ticker`;
  `tests/test_ticker_scan_format.py::test_dedupe_pre_gate_has_a_readable_label`. Full suite:
  `python -m pytest -q` — 2191 passed, 1 failed
  (`tests/test_write_path_invariants.py::test_every_options_route_requires_owner`, a pre-existing
  FastAPI internal `Dependant`-attribute break unrelated to this change).

### Follow-up, same day: where the dedupe applies, and where it deliberately does not

A whole-branch review of the change above found that putting the dedupe *inside*
`validate_candidates` applied it to every caller, including one that must never have it. Fixed,
plus two behaviour notes worth recording as accepted rather than rediscovered later.

- **The single-ticker deep-dive opts out.** `validate_candidates` now takes a keyword-only
  `dedupe_same_symbol: bool = True`. The default is what every batch caller wants. With `False`,
  every pass-1 survivor is its own budget representative, nothing is ever given
  `dedupe_pre_gate`, and the cumulative budgets are consumed greedily in score order exactly as
  before the two-pass split. `scan._price_and_gate_ticker` — the `/scan TICKER` deep-dive, and the
  `promote` handler that reuses its pricing path — passes `False`: it hands the gate every CC+CSP
  strike of **one** ticker, so the dedupe collapsed the whole view to a single "winning" strike and
  hid exactly the alternatives an operator opens it to compare. It also made the runner-up strike
  unpromotable (a `RISK_GATE` reject is not in `PROMOTABLE_STAGES`). That view is a browse/compare
  surface, not an execution-committing one — the real gate for anything promoted out of it is the
  order-approval re-validation below.
- **The order-approval re-gate deliberately keeps the dedupe ON.** `execution/approval.py` batches
  the whole pending-order queue through `validate_candidates` with the default. That queue can
  hold two approved-but-unexecuted orders on one underlying, approved in different scan cycles
  (`has_active_order` dedupes per `candidate_id`, not per name); only one of them should reach the
  shared budget, so collapsing them here is an extra safety property and fails closed. `dedupe_
  pre_gate` means something narrower at that gate than on a scan card, so the cancellation detail
  and the thread-58 failure notification now append "another approved order on the same underlying
  outranked this one" for that one reason — message only, no new reason code.
- **Accepted behaviour change: a full-scan dedupe loser is now REJECTED, not PASS-but-unpicked.**
  Before this fix, a same-symbol CSP runner-up that cleared the gate could be dropped from the
  final slate later, at the post-gate `"dedupe"` stage (`AssessmentStage.DEDUPE`,
  `dedupe_not_surfaced`) — a promotable stage. Moving the dedupe *before* the budget gate
  necessarily means the non-representative is now a `RISK_GATE` reject with reason
  `dedupe_pre_gate` instead, and is no longer promotable the way a pre-fix runner-up was. This is
  intended, not a regression: the runner-up is being set aside for the same reason it always was,
  just earlier and honestly. `AssessmentStage.DEDUPE` is now effectively unreachable for CSPs in
  the full-scan pipeline (`select_top_candidates_detailed` still emits it, but the gate no longer
  hands it two survivors from one group to choose between); it remains reachable for covered
  calls, which are never grouped. Nothing about the stage, the schema, or `PROMOTABLE_STAGES`
  changed.
- **`dedupe_pre_gate` is kept out of the "why did this scan find nothing" surfaces.** A contract
  whose only reason is `dedupe_pre_gate` cleared every economic gate and lost to a sibling — a
  useless "closest miss". `scan._lost_only_to_a_sibling` excludes it from `_near_misses` (the
  digest shows exactly one contract, so one busy name could otherwise take the slot from a genuine
  economic near-miss) and from both per-strategy/per-symbol rejection tallies. It stays in
  `result.assessed` and the persisted audit trail in full.
- **Tests:** `tests/test_engine.py::TestDedupeOptOut` (3) and
  `::TestBudgetDedupeAcrossSameSymbol::test_rolls_are_not_grouped_or_deduped`;
  `tests/test_drain_promote.py::test_the_deep_dive_shows_every_qualifying_strike_for_one_ticker`
  and `::test_promoting_the_lower_scored_sibling_still_succeeds` (both fail against the pre-fix
  code); `tests/test_scan_near_misses.py` (3); `tests/test_execution.py`'s two re-gate message
  tests; `tests/test_reason_label_parity.py` (4 — the two duplicated reason-label dicts can no
  longer drift apart silently). Full suite: `python -m pytest -q` — **2206 passed, 1 failed**. The
  one failure is the same pre-existing `test_write_path_invariants.py::test_every_options_route_requires_owner`
  break recorded above (a FastAPI internal `Dependant`-attribute error) — confirmed still
  reproducing on the current environment; it was never related to this work.

---

## Bugs fixed (2026-09-09 — M0 "Baseline and pre-existing defects": idempotent EOD, one assignment-risk predicate, P2 deferred findings closed)

`Web plan/milestones/P3-P4/M0-baseline-and-fixes.md`'s nine sub-tasks (0.2–0.10), all landed on
`main`. No new capability — this milestone exists to fix defects the P2 close-out review found
and record a baseline before P3/P4 build on top of it.

- **The EOD run is now idempotent on a same-day re-run** (Task 0.2, `src/orchestrator/eod_report.py`):
  a repeated run for the same day now upserts the journal row instead of inserting a duplicate, so
  reconciliation still works if the job is re-triggered (retry, manual re-run) after it already
  wrote once.
- **`/options/shorts`'s `assignment_risk` flag now uses the monitor's real 0.70/21 thresholds**
  (Task 0.3, `src/common/assignment_risk.py` — the one `is_assignment_risk`/
  `assignment_risk_thresholds` definition both `src/monitor/triggers.py` and
  `src/api/routers/options.py` read now) — **widened** from the API's previous hardcoded, wrong
  `0.70`/`7` (under a comment incorrectly calling `7` "the monitor's default"). A short between 8
  and 21 DTE that the monitor was already alerting on now also flips `assignment_risk` to `true`
  in the API response — a user-visible behavior change for anything reading that endpoint.
- **P2 M7's close-out log recorded seven minor findings as "deferred, not fixed"; four are now
  closed** (Task 0.7): a dead `log` logger and unused `import logging` removed from
  `src/storage/universe_overrides.py`; the unused, untyped `cfg` parameter dropped from
  `_universe_symbols` in `src/orchestrator/eod_report.py`; the redundant local
  `_reset_universe_cache` fixture removed from `tests/test_universe_consumers.py` (made
  redundant by the global `_clear_effective_universe_cache` autouse fixture); a `web/CLAUDE.md`
  doc misattribution corrected (submitUniverseCommand/CommandReceipt usage belongs to
  `AddSymbol`/`UniverseList`, not `OverrideBadge`). The remaining three (config-relative test path
  with no CWD guard, a config lookup called per-iteration instead of hoisted, a test pinning
  literal config values) were reviewed and parked as low-severity/stylistic, not fixed here.
- **The Next.js proxy (`web/app/api/[...path]/route.ts`) now fails soft on a body-read failure
  too, not just a connect failure** (final-review fix — the fetch() call was already wrapped in
  try/catch returning JSON 502/504, but the subsequent `await upstream.text()` was unprotected;
  a mid-response connection drop or a timeout firing while the body is still streaming now also
  returns the same JSON 502/504 shape instead of an uncaught exception that Next.js would render
  as its own HTML 500).
- Also: one shared `as_utc` helper (was duplicated between `src/api/trading_db.py` and
  `src/api/routers/options.py`); `docs/web/commands.md`'s `refresh` runbook entry corrected;
  `docs/web/openapi.json` pinned against the live app with a freshness test; the campaign
  rollup's gross-of-commissions semantics documented at the source
  (`src/storage/campaigns.py::_rollup`, `CampaignRow`).

---

## Bugs fixed (2026-09-09 — health-probe diagnosis: the "half-dead socket" block mislabelled its root cause)

The pre-scan health probe (`probe_market_data_health`) returned a bare `bool`, and the
intraday loop's 🛑 *Scan blocked* Telegram message hardcoded the explanation — *"This is the
Error 1100 (lost connectivity to IBKR) state"* — regardless of what actually failed. On
2026-09-08 22:30 ET the probe correctly detected an unhealthy farm, but the real cause was
`Error 10197` ("No market data during competing live session": another login on the same
account held the live-data entitlement), visible in the log 10s before the block. The message
told the operator a reconnect would recover it — advice that does nothing for 10197, where
the fix is closing the competing session (or a second username for the bot). The same
hardcoded label sat in the mid-scan circuit-breaker message and the manual-`/scan` mid-run
abort message.

- **`probe_market_data_health` now returns a `ProbeHealth` record** (`healthy`, `diagnosis`,
  `action_hint`, `error_codes`, `probe_symbol`, `probe_timeout`; `__bool__` keeps every legacy
  boolean call site working). While the probe runs it hooks `ib.errorEvent` — IBKR error
  codes arrive as events, not exceptions, so listening during the window is the only way to
  see *why* the farm is silent — and `_diagnose_probe_failure` classifies the failure:
  **1100** → Gateway lost its upstream link (the original half-dead case; reconnect usually
  recovers), **10197** → competing live session (reconnect will NOT fix; close the other
  login / use a second username), **354/10089–10091** → no market-data subscription (config/
  entitlement problem, not connectivity), **1101/1102** → the link is flapping right now
  (transient; next cycle), **no codes** → generic unreachable-farm. The listener is always
  unhooked in a `finally` so it can't leak for the process lifetime.
- **The block messages now carry diagnosis + observed codes + action hint.** The pre-scan
  block names the diagnosed root cause, echoes the observed IBKR error codes, and states the
  fix that actually helps (e.g. "A reconnect will NOT fix this. Close the other logged-in
  session…"). The mid-scan circuit-breaker block and the manual-`/scan` mid-run abort —
  which have no single observable code — stopped asserting "half-dead socket (Error 1100)"
  and instead point at the log to distinguish 10197 vs 1100. The ⚠️ throttled skip warning
  carries the diagnosis too.
- **Not changed:** the recovery mechanics. A failed probe still forces a reconnect (10197 is
  sometimes a transient post-Gateway-restart race, so best-effort reconnect remains
  correct), skips the cycle, and queues any unreached symbols. Diagnosis is purely
  operator-facing observability — it reaches nothing in `engine/`/`execution/` (the fence is
  untouched).
- Tests: `tests/test_market_data.py` grew per-cause probe tests (1100 / 10197 / 354 /
  1102-flap / hung qualify / codeless, plus listener-unhook assertions);
  `tests/test_notify.py` grew the intraday-loop regression — a 10197 probe must produce a
  block message naming 10197, must NOT contain the "Error 1100" label, must carry the
  action hint, and must still fire the forced reconnect and skip counter.

---

## Bugs fixed & wired (2026-09-08 — P0/P1/P2 final audit: token proxy + missing nightly warm refresh)

A whole-stack verification pass before P3 planning (every entrypoint imported, all 24 API
paths live-diffed against the committed OpenAPI spec, the frontend fetch surface checked
field-by-field against the Pydantic models, both DBs inspected). The trading pipeline, the
fences, and the backend wiring all checked out; three real defects were found and fixed,
plus one unbuilt wiring promised by the P0-P1 design.

- **The token proxy dropped the query string — ⌘K search, the universe-add typeahead, and
  the assessed filters were dead end to end.** `web/app/api/[...path]/route.ts` rebuilt the
  upstream target from the catch-all `params.path` alone; in Next.js 15 those params carry
  only path segments, so `?q=…` lived solely on `req.url` and never reached the backend.
  `GET /research/search` with no `q` hits its blank-query rule and returns `[]`, so the
  command palette showed "No match" forever and `AddSymbol`'s typeahead never rendered a
  pickable row — the M7 universe-add feature was unusable from a browser. The Assessed
  tab's `stage`/`symbol` filters silently did nothing; `?status=pending`, `?state=working`,
  `?days=7`, `?range=1y` survived only because each dropped value happened to equal the
  backend's default. **Fixed:** the proxy appends `new URL(req.url).search` to the target.
  Covered by `route.test.ts` ("forwards the query string").
- **The proxy threw on 204 responses — a successful live-mode LIVE confirmation reported
  "Nothing was sent", and watchlist remove looked broken in paper mode.** The proxy passed
  `await upstream.text()` (`""`) as the body of a `new Response(..., { status: 204 })`, which
  throws per the WHATWG spec (204 requires a null body) — the route handler crashed and the
  browser got a 500. Two backend routes return 204: `POST /commands/{id}/confirm` (the
  live-mode second confirmation for `approve`/`promote`/`roll_request`) and
  `DELETE /watchlist/{symbol}`. For the confirm route the token *was* cleared and the next
  drain cycle released the order — while the UI rendered "The command could not be created.
  Nothing was sent." **Fixed:** 204/304 and empty bodies pass a null body through.
  **`web/lib/api.ts` had the client-side half of the same bug** — an unconditional
  `res.json()` throws `SyntaxError` on a 204 — so `apiFetch` now returns `undefined` for
  204. Both covered by new tests (`route.test.ts` 204/304 cases, `lib/api.test.ts`).
  Live-verified end to end against a real `next start` + `scripts.run_api`: search with a
  query returns real EDGAR results through the proxy, and the watchlist DELETE comes back
  204 at the browser.
- **The nightly warm-tier refresh promised by the P0-P1 design was never built** —
  `ingest_daily_bars` and `ingest_news` had no production caller (only tests called them),
  `research.yaml`'s `warm_refresh_hour_et`/`directory_refresh_days` were read by nothing,
  and `data/research.db`'s `daily_bars` held only manually seeded AAPL rows, so every
  ticker page's price chart was empty except AAPL. **Wired:**
  `src/research/ingest/quotes.py` gains `refresh_warm_bars`/`refresh_warm_news`/
  `refresh_warm_tier` (per-symbol isolation; never raises; `ingest_daily_bars`' own
  never-delete-history guarantee applies), `jobs.py` registers the nightly `warm_refresh`
  job on a `CronTrigger(hour=warm_refresh_hour_et)` and derives the directory cadence from
  `directory_refresh_days` (7 → the Sunday 03:00 cron; otherwise an interval). Covered by
  seven new tests in `tests/test_ingest_quotes.py` including two scheduler-registration
  regressions and two end-to-end row-write integrations.

**Known gaps accepted and left as documented deferrals** (not fixed here): ~~the watchlist row's `checks` placeholder still returns zeros~~ (**Resolved 2026-12-30:** it counts the name's stored results); `ApprovalCard`'s `review` read is dead (the list
route never carried it); ~~a refused autonomy promotion does not render its `blockers` through `CommandReceipt`~~ (it does); `GET /research/recommendations` and `GET /research/{symbol}/options`
have no frontend consumer (the latter documented; the former is M6's "replaces the Telegram
buy card" surface that P3+ must wire); ~~`CommandKind.REFRESH` remains accepted-but-failing
(`unknown_kind` at the drain)~~ **registered 2026-09-09** (P3/P4 M1 Task 1.4 — it now writes a
`portfolio_snapshots` row; see `docs/web/commands.md`). None blocks P3.

*(Corrected 2026-09-09, M0 final-review pass: this entry previously also flagged
`docs/web/architecture.md:43` as overstating `refresh` as triggering a scan. That was fixed
before M0 began — the diagram there now reads "refresh → no handler — accepted then failed
(unknown_kind); not built yet", matching `docs/web/commands.md` exactly — so the line was
removed rather than left to describe a gap that no longer exists. Updated again 2026-09-09
by P3/P4 M1 Task 1.4: the handler now exists and the diagram reads "refresh → get_positions +
account → portfolio_snapshots".)

---

## Bugs fixed (2026-09-11 — IV-history circuit breaker starved the whole universe for a month; illiquid/data-outage conflation)

Prompted by a deep-dive into two weeks of real scan history (`risk_verdicts`, 38,858 evaluated
CSP/CC contracts, 2026-08-27→09-10) after CSP/CC output quality looked poor against a 0.5%/week
premium target. The headline read ("mostly low IV rank / market regime, not a bug") did not
survive the data: of the 185 candidates that cleared **every** generator screen (delta band,
DTE, liquidity, ROC, the 10%-over-fair-value VRP edge), 78 (42%) were still rejected at the Rules
Engine for `iv_rank_below_minimum`/`iv_rv_below_minimum` — RKLB, NVDA, ASTS — despite those exact
rows showing 0.6%–3%+ weekly premium; TQQQ CSPs with 0.67%–1.82% weekly premium repeatedly missed
`min_candidate_score: 55` by a few points. Two root causes, two fixes:

- **`_append_daily_iv`'s circuit breaker aborted the entire remaining alphabet, forever, on a
  cluster of unrelated per-symbol failures.** The breaker (`_IV_MAX_CONSECUTIVE_FAILURES = 5`,
  `src/orchestrator/eod_report.py`) was designed for a whole-farm HMDS outage, where every symbol
  fails identically and bailing early saves ~1 hour of dead requests. In production, a chronic
  failure in one or a few symbols (somewhere between AMZN and ARKK in the alphabetically-sorted
  universe) tripped the same breaker every day, and the unconditional `break` then killed IV
  history for every symbol after it — confirmed directly in `iv_history`: only AAPL/AMZN (first
  in sort order) stayed current to 2026-09-09; RKLB, NVDA, ASTS, TQQQ, MARA, HOOD and nearly the
  rest of the universe froze at 2026-08-12, with `eod.log` showing repeated "aborting IV append
  after 5 consecutive failures" on Aug 15/22/28 and Sep 9. Since `min_iv_rank: 30` is a hard gate
  and `iv` is the largest single scoring weight (0.30) in both strategies, this made iv_rank
  silently wrong for ~95% of the universe for a month. Fix: the failure run now calls the
  existing `probe_market_data_health` (already used by `approval_service`'s `/refresh` path)
  instead of assuming the worst — a confirmed-unhealthy probe still bails fast (old behaviour
  preserved for a genuine outage), but a healthy probe means the failures are isolated to a
  few bad symbols, so they're logged (now at WARNING with the symbol name and exception, not
  silent DEBUG) and skipped, and every symbol after them still gets attempted. Covered by
  `tests/test_eod.py::test_append_daily_iv_skips_isolated_bad_symbols_and_keeps_going` (17
  symbols, 7 chronically bad — asserts all 17 are still attempted and all 10 good ones get their
  observation) plus the two existing dead-farm tests, updated to mock the probe as unhealthy so
  they still assert the fast-bail path.
- **A symbol-wide IBKR data-feed outage was indistinguishable from genuine illiquidity.** Several
  scan cycles showed `illiquid`/`no_two_sided_market` on 100% of a symbol's *entire* chain —
  including TQQQ, UPRO, AMZN, and RKLB (e.g. 2026-09-11 02:16 SGT: 102/102 TQQQ puts, all with no
  live bid/ask) — correlated with 650 `Error 1100` events and thousands of `Error 200` events
  across the same two weeks. `passes_liquidity_gates` correctly fails a quote with no market (a
  missing spread can't clear the liquidity gate), but the per-symbol reject tally folded that in
  with ordinary thin-liquidity rejects, making a data outage look identical to a market genuinely
  short on premium. `ScreenResult.market_data_outage()` (`src/strategies/_evaluation.py`) now
  flags the case where every evaluated quote in a symbol's chain carried `no_two_sided_market`;
  both `screen_csp_candidates` and `screen_covered_call` (`src/strategies/cash_secured_put.py`,
  `covered_call.py`) log a distinct "data-feed outage suspected" warning ahead of the existing
  reject-tally line when it fires. This is a diagnostic signal only — it changes no gate, no
  score, and no ranking — so it does not touch the pre-existing "closest near-miss" ranking bug
  (an unpriced $0.00 contract can still out-rank a genuinely-priced near-miss via `blended_score`,
  which has no dependency on premium) — see "Remaining known issues" below; that fix was separate and followed on 2026-09-11 (an unpriced contract now sorts below every priced one). Covered by two new tests in `tests/test_strategies.py::TestCashSecuredPut`
  (a fully-unpriced chain logs the outage warning; a real-but-thin market does not).

Separately, whether to raise TQQQ's per-ticker concentration cap (96 `concentration_limit`
rejects in the same window, 95 of them TQQQ — its IV inflates risk-unit consumption fast) or
lower the `min_iv_rank`/`min_iv_rv_ratio` floors is a risk-tolerance policy call, not a bug —
deliberately left to the account owner rather than changed here.

All green: `python -m pytest -q` (2194 passed; the one pre-existing failure,
`test_write_path_invariants.py::test_every_options_route_requires_owner`, is an unrelated FastAPI
internal-API break — `Dependant` has no `.dependant` attribute on the installed FastAPI version —
reproduced identically on a clean checkout before these changes), `ruff check .`, `mypy src`.

---

## Bugs fixed (2026-09-11 — research worker sleep/wake resilience, cold-chart backfill, revenue tag pooling)

Prompted by a live incident: the research worker (`scripts.run_research_worker`) sat frozen
through a macOS sleep from 2026-09-08 to 2026-09-11 with no error logged, `/stock/META` and
`/stock/NVDA` rendered blank price charts, and NVDA's checks ribbon showed several UNKNOWN
value/growth metrics despite being one of the most-covered filers on EDGAR. Three separate
root causes, three separate fixes:

- **Scheduler silently dropped every job discovered late.** APScheduler's own default
  (`misfire_grace_time=1` second) treats a job whose due time is found more than a second in
  the past as "missed" and skips it rather than running it — after a multi-day macOS sleep (no
  `caffeinate`, no supervision) every job is always late, so nothing ran again until a human
  noticed and restarted the process by hand. `build_scheduler()` (`src/research/ingest/jobs.py`)
  now sets `job_defaults={"misfire_grace_time": None}`: a job is never considered missed, so
  whenever the process next gets CPU time (immediately on wake) it runs — `coalesce` (already
  the default) still collapses a multi-day backlog into one run rather than replaying every
  missed occurrence. Covered by
  `tests/test_ingest_quotes.py::test_a_job_discovered_days_late_still_runs_instead_of_misfiring`,
  which backdates a job's run time three days and asserts it executes rather than misfiring.
  Deliberately not a fix: this makes the worker *recover* from sleep, not immune to it — it
  still does nothing while the Mac is actually asleep, and can only run once the machine gets
  CPU time again (opening the lid, a scheduled wake). Running it under `caffeinate -s` (or a
  launchd job with the machine's sleep disabled) is the belt-and-suspenders fix if the gap
  itself — not just the silent non-recovery — needs to go away too.
- **`daily_bars` had no cold path.** The nightly `refresh_warm_tier` cron (04:00 ET) is the
  *only* thing that ever populated a symbol's price history, and it only covers symbols already
  "warm" (watchlisted, or viewed on a *prior* day) — a symbol viewed for the first time today
  rendered a permanently blank chart until tomorrow night's run, unlike fundamentals, which
  already had a synchronous cold-path fetch inside `materialize()`. `GET /research/{symbol}/bars`
  (`src/api/routers/research.py`) now does a one-time, best-effort `ingest_daily_bars` backfill
  when a symbol has zero rows, before serving the request — degrades to the existing "no bars →
  empty lists" contract on a provider failure, never a 500. Covered by four new tests in
  `tests/test_api_bars.py` (backfill triggers on a cold symbol, degrades cleanly when the
  backfill finds nothing or raises, and is skipped entirely for a symbol that already has bars).
  Live-verified: `GET /research/NVDA/bars` and `GET /research/META/bars` went from 0 rows to 251
  real bars through the actual proxy + API.
- **`resolve_line_item` stopped at the first XBRL tag alias with any facts.** A filer can switch
  which us-gaap concept it tags a line item under between fiscal years — NVIDIA tags revenue
  `RevenueFromContractWithCustomerExcludingAssessedTax` for FY19-22 and switches to `Revenues`
  for FY23-26 — and the old resolver locked onto whichever alias it checked first that had *any*
  data, silently dropping every other alias's periods. For NVDA specifically that meant `revenue`
  was populated for exactly one fiscal year (2022) and `UNKNOWN` for the four most recent ones,
  which cascaded into `price_to_sales`, `revenue_growth_yoy_pct`, `revenue_cagr_3y_pct`, and
  `net_margin_change_3y_pts` all reading UNKNOWN despite NVDA being fully covered by EDGAR.
  `resolve_line_item` (`src/research/ingest/concepts.py`) now pools facts across every alias
  concept instead of stopping at the first one; `Fact` gained a `concept` field so a pooled
  period still records which tag it actually came from, and `select_periods`'s existing
  "latest filed wins" rule arbitrates the rare case where two aliases both report the same
  period (no new precedence logic needed). Covered by two new tests in
  `tests/test_research_concepts.py` (disjoint periods across aliases both survive; a genuine
  same-period/same-filed-date tie still resolves the same way the old code did). Live-verified
  against the real EDGAR payload: NVDA now has revenue for all 5 annual periods (FY2022 $26.9B
  → FY2026 $215.9B) and none of the affected metrics resolve UNKNOWN. The remaining UNKNOWNs
  observed for NVDA (`atm_open_interest`, `atm_spread_pct`) are the documented, unrelated P1
  limitation that `coverage.option_chain` is always false — the API holds no live IBKR
  connection.

All green: `python -m pytest -q` (2192 passed), `ruff check .`, `mypy src`.

---

## Built (2026-08-28 — option-chain fetch: tightened DTE window + OTM-only cartesian)

Prompted by a "why does fetching a symbol take so long" investigation into
`src/ibkr/market_data.py`. Two independent changes:

- **`covered_call`/`cash_secured_put` `dte_min`/`dte_max` tightened from 21/45 to 7/28**
  (`config/risk_limits.yaml`). These keys are shared by the strategy screens' entry window and
  `risk_engine.validate_candidates`'s `dte_out_of_range` gate, so both narrow to the same
  shorter-dated focus. **Interacts with the monitor's `manage_at_dte` (default 21, see the
  Monitor bullet in "What is built" above):** a fresh entry can now open as close as 7 DTE,
  already past that 21-DTE management checkpoint on day one — worth a human look at whether
  `manage_at_dte` should come down too, not changed here since it's a separate, deliberate
  monitor-alert threshold.
- **`_build_chain_contracts` (`src/ibkr/market_data.py`)** replaces the inline
  `expirations × strikes × ("C", "P")` cartesian in `get_option_chain_quotes`/
  `get_option_chain_quotes_async` with an OTM-side-only cartesian: calls only at strikes ≥ spot,
  puts only at strikes ≤ spot. `covered_call.py`/`cash_secured_put.py` only ever keep OTM
  contracts (delta 0.20–0.35, both strategies alike as of 2026-09-23), so the ITM half of every
  (expiration, strike)
  pair was always qualified, quoted, and discarded downstream regardless. This is lossless —
  nothing that used to survive the strategy filters is dropped — and roughly halves the
  qualify/quote batch count (and therefore wall-clock fetch time, since `_batch_quotes`/
  `_batch_quotes_async` cost is linear in contract count) per symbol. **Does not address** the
  larger, already-known qualification waste from `reqSecDefOptParams`'s per-symbol strike union
  (see "Bugs fixed 2026-08-21" below) — that still needs a per-expiration `reqContractDetails`
  lookup to fix properly.

---

## Bugs fixed (2026-08-28 — quiet-cycle seed-only persistence clobbered real fetch timestamps)

Found in review before this branch of work was declared done. `_run_scan_body` called
`_persist_seed_only_baselines(probed_spots, material_symbols)` unconditionally, right after
computing `material_symbols` — outside the `if intraday: / else:` split. That helper was written
for the full-sweep dip_watch case only ("names that didn't gap overnight get seed-only, no chain
fetch"), but the unconditional call site meant a normal 15-min gated cycle (`force_full_sweep`
false) hit it too, for *every* probed-but-immaterial symbol regardless of bucket — not just
dip_watch. On any quiet cycle (the common case — that's the point of the gate), a probed
`actively_wheeling`/held symbol that didn't cross its move threshold had its real
`last_scanned_at` overwritten to `NULL` and `last_spot` rebased to that cycle's probe price.

Two consequences, both the opposite of what S1 exists to do:

- **Sticky-`last_spot` drift accumulation broke.** The gate's whole premise is that a small
  per-cycle move (e.g. −0.2%) accumulates against the *last real fetch* until it crosses the
  threshold. Rebasing to the current probe every quiet cycle meant each comparison was only ever
  against the immediately-prior cycle, so slow drift never accumulated to a fire.
- **The 120-min staleness net (rule f) fired every other cycle instead.** With `last_scanned_at`
  nulled, the *next* cycle's per-symbol staleness check saw `stamp is None` and force-refetched
  immediately — confirmed by tracing a quiet `actively_wheeling` name through repeated cycles:
  real fetch → probed-quiet (nulled) → forced refetch next cycle (stale) → probed-quiet (nulled)
  → forced refetch → … roughly a real chain fetch every ~30 min instead of every 120 min, a ~4x
  amplification of exactly the fixed cost this whole S1/dip-watch effort was cutting.

No existing test caught it: the only coverage of `_persist_seed_only_baselines` was unit-level
with hand-picked args, and nothing ran two consecutive `run_scan(intraday=True)` cycles checking
`scan_state` afterward. Reproduced directly against a real sqlite `scan_state` row before the fix,
then fixed by scoping the call site to an actual full sweep:
`if probed_spots and (force_full_sweep or not intraday):`. Regression test added:
`test_quiet_gated_cycle_does_not_null_a_real_fetch_timestamp`
(`tests/test_scan_materiality.py`) — seeds a real `last_scanned_at` via `bulk_upsert_scan_state`,
runs one gated `run_scan(intraday=True)` cycle with the symbol probed-but-unmoved, and asserts
the timestamp and `last_spot` are unchanged afterward (reading real persisted state, not a
mocked `get_scan_state`).

---

## Built (2026-08-28 — scan-abort retry queue + intraday live progress)

Direct follow-up to the 2026-08-27 half-dead-socket incident below: when the circuit breaker
aborted the 09:30 forced full sweep at 38/46 symbols, the 8 never-reached names (all dip-watch —
no `actively_wheeling`/held 120-min staleness net covers them) had no path back into the scan set
short of a 3% drop or another process restart. Two changes close that gap and make a slow/aborted
run visible while it's happening, instead of just after:

- **`ScanResult.unreached_symbols`** (`src/orchestrator/scan.py`): populated at the circuit
  breaker's abort point as `all_symbols[run_start:]`, where `run_start` backs up to the first
  symbol of the consecutive-timeout run that tripped the breaker — every symbol that failed for
  the shared root cause (dead socket), not just the one that happened to cross the threshold,
  plus everything genuinely never attempted after it.
- **`_compute_material_symbols(..., must_include=...)`** and `run_scan(...,
  must_include_symbols=...)`: force specific named symbols through the S1 materiality gate
  regardless of movement, without widening the fetch to anything else — cheaper than
  `force_full_sweep`, since everything else that cycle is already fresh in `scan_state`.
- **`_run_intraday_scan`** carries `bot_data["pending_retry_symbols"]` forward each cycle:
  passed as `must_include_symbols`, then fully replaced (not merged) from the new
  `result.unreached_symbols` afterward — symbols that get through drop out, newly-missed ones
  take their place. A `lease_skipped` cycle (another process held the scan lease) leaves the
  queue untouched rather than clearing it, since it produced no real result. Scoped to the
  intraday loop only — a manual `/scan` doesn't read or clear it (see `How the scan works.md`
  §4, "The retry queue," for the full mechanics and the known edge case this leaves).
- **🛑 *Scan blocked* now names the queued symbols** (`_notify_scan_blocked`'s new
  `retry_symbols` param) instead of just reporting that a block happened.
- **Live progress for the intraday loop**: `_run_intraday_scan` now sends its own
  "🔍 Scanning…" dashboard message and wires it as `run_scan`'s `dashboard_callback` — the same
  progress-bar-plus-current-symbol renderer (`_Tracker`) manual `/scan` already used, previously
  never wired up for the 15-min loop, which ran it with `dashboard_callback=None` (silent) by
  design. `_make_editor` (the message-editing closure) is now a shared module-level helper in
  `src/notify/approval_service.py` instead of duplicated per call site.

**Known limitation, not addressed here:** a symbol that individually times out *without*
tripping the 3-in-a-row breaker is not added to the retry queue — that's the older, separate
per-symbol-timeout behavior (the run continues normally), out of scope for this fix.

---

## Bugs fixed & operational mitigation (2026-08-27 — Gateway connectivity investigation)

Investigated a "data always feels stale/slow" report. A live diagnostic probe ruled out market
data entitlements — real-time stock quotes, IBKR-computed option greeks/IV/open-interest, and
zero subscription-error codes (354/10090/10091/10167/10197) came back cleanly. The real cause,
found by filtering `logs/system.log` down to one cleanly-bounded real process window: genuine
`Error 1100` ("half-dead socket") incidents during actual Friday RTH, plus a 5+ hour disconnected
stretch after Gateway's nightly forced restart, consistent with nobody being available (SGT
daytime = US pre-market/overnight for this account) to re-authenticate.

- **`pytest` runs were writing into the same `logs/system.log` as production**, discovered when a
  burst of ~200 near-simultaneous "RTH cycle starting" lines was initially mistaken for a crash
  loop before a `unittest/mock.py` frame in the traceback gave away that it was test
  failure-injection (`RuntimeError("boom")`, `RuntimeError("telegram down")`), not a real
  incident. **Fixed:** `src/common/logging.py`'s `setup_logging()` now routes the file handler to
  `logs/test.log` whenever `"pytest" in sys.modules` — pytest imports itself before collecting
  any test module, so this reliably separates the two before any module-level `get_logger()` call
  fires. Console output is unaffected.
- **Operational mitigation (not a code change): IBC-automated Gateway login.** The half-dead-socket
  detection/recovery already built into the intraday loop (see the 2026-06-23/06-24 entries below)
  is a complementary, later-stage layer — it recovers *during* a scan once Gateway is reachable
  again, but can't help while Gateway is sitting fully logged out for hours. `scripts/ibc/
  start_gateway.sh` (new) wraps [IBC](https://github.com/IbcAlpha/IBC) to automate the login
  screen and, once `AutoRestartTime` is set in Gateway's own Lock-and-Exit config, the daily
  restart without a fresh login/2FA. It cannot auto-approve an IBKR Mobile push-notification 2FA
  prompt — a human tap is still needed at minimum once a week (the mandatory Sunday cold restart).
  See `SETUP.md` §4 "Automating Gateway login with IBC".
- **Follow-up incident, same day:** a genuine `Error 1100` half-dead-socket episode hit during
  the 09:30 ET forced full sweep (3 consecutive symbol-level chain timeouts on TSLA/TTD/UBER
  aborted the run at 38/46 symbols, correctly producing the 🛑 *Scan blocked* Telegram message —
  see the 2026-06-24 half-dead-socket entry below; this was the circuit breaker working as
  designed, not a bug). Two real gaps surfaced while investigating it:
  - **`_NoiseFilter`'s consecutive-repeat suppression didn't fire for chain-probe noise.**
    `reqSecDefOptParams` returns strikes as the union across *all* expirations, so the
    expiration × strike × right cross-product in `get_option_chain_quotes[_async]` inevitably
    fires "Unknown contract" / "No security definition" for many combos that don't exist —
    expected noise the filter exists to collapse. But those "Unknown contract" lines alternate
    `right='C'`/`right='P'` every other line, and that token sat inside the filter's 120-char
    dedup key untouched by digit-normalisation, so consecutive lines never shared a key and the
    run-length suppression never engaged — a single symbol's chain fetch could emit hundreds of
    un-suppressed lines. **Fixed:** `_NoiseFilter` now normalises `right='[CP]'` before keying,
    same as it already does for digits.
  - **`/status` could hang forever with no reply during a half-dead socket.**
    `isConnected()` only reflects the TCP/exec-socket handshake, which the half-dead state
    leaves up — so `handle_status_command` took the "IBKR connected" branch and awaited
    `get_account_snapshot_async` (`accountSummaryAsync`) with no timeout, unlike every other
    live IBKR call site (`probe_market_data_health`, fill reconciliation, chain fetch) which
    already guards against exactly this state. **Fixed:** bounded by
    `market_data.health_probe_timeout_seconds`; on timeout it logs a warning and still replies
    with positions/pending-approvals/open-orders, just without the account-totals line. See the
    new `SETUP.md` troubleshooting row.
  - Also observed 3× `Error 10197` ("No market data during competing live session") during this
    incident — the existing `SETUP.md` troubleshooting row already covers it (check for another
    logged-in IBKR session/device on the same account); not a new gap, just confirmed live.
- **Second follow-up incident, same day: a stop/restart left an orphaned `run_approval_service`
  that starved the new session of both its clientIds and its Telegram polling.** `scripts/
  start.py`'s `_stop_all` sent `SIGTERM` to each child and called `sys.exit(0)` immediately, with
  no check that the child actually exited — a hung shutdown (mechanism not fully diagnosed;
  didn't respond to a manual `SIGTERM` either 30+ minutes later, only `SIGKILL`) left a survivor
  that kept polling Telegram (`telegram.error.Conflict: terminated by other getUpdates request`)
  and, transiently, held clientIds 14/15. The next `scripts.start` invocation's exec/scan
  connections lost the clientId race, exhausted `connect_with_retry`'s bounded attempts (~30s),
  and gave up — critically, **`AutoReconnect` is only ever attached after a connection succeeds
  once**, so a startup-connect failure has no retry path at all for the rest of that process's
  life. Symptom: `/status` → "IBKR connection unavailable" and `🔁 0 intraday scans run`
  indefinitely, even long after IB Gateway itself was healthy again (confirmed by the
  **monitor's** independent connection, which reconnected fine via its own persistent
  `AutoReconnect` loop) — because the intraday loop's `if not ib_scan.isConnected(): continue`
  guard silently skipped every cycle, including the forced full sweep that's supposed to fire on
  the first cycle after a restart. **Fixed:** `_stop_all` now waits up to `STOP_GRACE_SECONDS`
  (10s) for each child and SIGKILLs any that don't exit; `scripts.start` also now scans for and
  kills any *other* process running one of this project's own daemon modules before launching new
  ones, so a stray survivor — however it was orphaned — can no longer contest the new session.
  Live-validated the same day: on the very next restart the new startup scan caught and killed a
  leftover process before the daemons launched, and exec/scan/monitor all connected cleanly. See
  the new `SETUP.md` "Clean stop, guaranteed" note and troubleshooting row.
  - **Known limitation, not addressed by this fix** (**Resolved 2026-12-30:** a service that starts without the Gateway now connects by itself later): the underlying startup-connect-failure gap (no retry once `connect_with_retry` exhausts its bounded attempts) was still there in principle — this fix prevents the clientId collision that triggers it in the stop/restart
    case, but a `/status` that fails to connect for some *other* reason at startup (e.g. Gateway
    still mid-restart) would still need a manual restart to recover. Worth a follow-up: retry the
    initial connect in the background instead of giving up permanently.

---

## Bugs fixed (2026-08-21 — intraday full-sweep guarantee + overrun frequency)

- **A full 46-symbol intraday sweep routinely takes 15–25 minutes — longer than the 15-min
  cadence itself — because per-symbol option-chain qualification wastes most of its round trips
  on (strike, expiration, right) combinations that don't exist.** Investigated after a repeat of
  the "previous scan still running (overran the interval)" warning (first fixed structurally
  2026-08-13, above — this is about *why* full sweeps are slow enough to trigger it in the first
  place, not the scheduling bug itself). `reqSecDefOptParams` returns strikes as a union across
  *all* expirations for the underlying, not per-expiration, so `get_option_chain_quotes_async`'s
  `strikes × expirations × 2 rights` cartesian submits many contracts to `qualifyContractsAsync`
  that IBKR reports back as `Error 200: No security definition has been found`. Traced one
  instance: AAPL alone submitted ~300 candidate contracts and took ~24s of wall-clock qualify time
  before a single quote returned, almost entirely spent on doomed round trips. Across a 46-symbol
  universe that's 15–25 minutes for a full sweep — already at or past `scheduler.intraday_loop_minutes`
  (15) before profit-take/loss-exit/reconciliation are even counted. This qualification waste is
  not fixed here (would mean replacing the blind cartesian with a per-expiration
  `reqContractDetails` lookup in `src/ibkr/market_data.py` — a larger change; the "Built
  2026-08-28 — option-chain fetch" entry above trims the same cartesian's OTM-vs-ITM waste, a
  smaller, complementary cut that leaves this per-expiration-existence waste untouched); what
  changed here is when and how often the full sweep that pays this cost gets triggered:
  - `market_data.force_full_scan_minutes` raised from 90 to 120 minutes — fewer full sweeps per
    session means fewer chances to collide with the 15-min cadence, at the cost of a slightly
    longer staleness ceiling for quiet-but-drifting symbols.
  - **The full sweep at process start was previously incidental, not guaranteed:** it only
    happened because the overnight (or, as observed 2026-08-21, a 6-day idle) gap since the last
    fetch always happens to exceed the staleness timer — nothing enforced it directly, so a
    same-day restart shortly after a full sweep could fall straight into a narrow
    materiality-gated cycle with a stale full picture. `_compute_material_symbols` now accepts
    `force_full_sweep: bool`, which bypasses the staleness/materiality logic entirely.
    `_intraday_scan_loop` tracks `bot_data["startup_full_sweep_done"]` (in-memory — unset on every
    process restart) and passes `force_full_sweep=True` into the first cycle it actually gets to
    spawn a scan; a cycle that `continue`s earlier for an unrelated reason (halted, past
    `entry_cutoff`, unhealthy data-farm probe, or a still-running previous scan) leaves the flag
    unset, so the next eligible cycle forces it instead — the flag is only set at the point a scan
    is actually spawned, mirroring the existing `scan_running` lease pattern. A manual `/scan`
    already sweeps everything, so `handle_scan_command` sets the same flag to spare the next
    intraday cycle a redundant forced sweep.
  - `src/orchestrator/scan.py`: `_compute_material_symbols`, `run_scan`, `_run_scan_body` all gain
    a `force_full_sweep` parameter.
  - `src/notify/approval_service.py`: `_run_intraday_scan` gains `force_full_sweep`; the
    `startup_full_sweep_done` decision lives in `_intraday_scan_loop`; `handle_scan_command` sets
    the flag after a successful manual sweep.
  - `config/settings.yaml`: `market_data.force_full_scan_minutes: 120` (previously an unset code
    default of 90 in `src/common/config.py`, now explicit).
  - Regression tests: `tests/test_scan_materiality.py::test_force_full_sweep_bypasses_gate_entirely`,
    `tests/test_notify.py::test_run_intraday_scan_forwards_force_full_sweep` and
    `::test_intraday_loop_forces_full_sweep_only_on_first_spawned_cycle`.
  - **Known limitation, unchanged by this fix:** a full sweep can still overrun 15 minutes and
    cost one skipped cycle — this only guarantees *when* the mandatory full sweep happens
    (session start) and reduces *how often* it recurs (120 vs 90 min), it does not make any single
    full sweep faster. The qualification-waste root cause above remains open.

---

## Bugs fixed (2026-08-13 — intraday scan loop: scheduling and notification gaps)

- **Every 🛑 *Scan blocked* Telegram message since the 2026-06-24 fix (above) failed to send,
  swallowed by its own `except Exception` — the operator only ever saw the terser, throttled
  "cycle skipped" nuisance warning, never the detailed explanation.** `_notify_scan_blocked`
  interpolates its `reason` argument straight into a `parse_mode="MarkdownV2"` message
  (`f"*{reason}*\n{detail}\n\n..."`) without escaping it, but both real call sites in
  `_intraday_scan_loop` pass a plain-English reason containing literal parentheses —
  `"IBKR data farm not responding (half-dead socket)"` and `"IBKR data farm stopped responding
  mid-scan (half-dead socket)"`. Telegram's MarkdownV2 parser rejects unescaped `(`/`)` with
  `telegram.error.BadRequest: Can't parse entities: character '(' is reserved and must be escaped
  with the preceding '\'`, so `bot.send_message` raised on every call, was caught, and logged only
  as `Intraday loop: failed to send scan-blocked notice` — never surfaced to Telegram. Observed
  2026-08-13 00:00 ET: the SPY health probe correctly detected the half-dead socket and forced a
  reconnect, but the operator's only notification was `⚠️ Intraday scan cycle skipped:
  data-farm health probe failed (half-dead socket)...`, with no mention of *why* or that a
  reconnect was already in flight. The existing regression tests
  (`test_notify_scan_blocked_always_sends_with_detail`) used a mocked `bot.send_message` that
  doesn't validate MarkdownV2 syntax, so the bug shipped silently for seven weeks. **Fixed:**
  `_notify_scan_blocked` now escapes `reason` with the file's existing `_md_escape` helper (already
  used for `/scan TICKER` error text and the `/status` halt banner) before interpolating it.
  `detail` was already hand-escaped at both call sites and is unaffected.
  - Regression test: `tests/test_notify.py::test_notify_scan_blocked_escapes_reason_for_markdownv2`
    — asserts the real `"(half-dead socket)"` reason text is escaped in the outgoing text, not
    merely that `send_message` was called.

- **A manual `/scan` truncated mid-run by the half-dead-socket circuit breaker (`aborted_unhealthy`)
  looked identical to a normal, complete sweep — the operator had no way to tell, short of reading
  logs, that only part of the universe was actually fetched.** Unlike `_intraday_scan_loop`, which
  reads `ScanResult.aborted_unhealthy` and tells the operator (the fix above), `handle_scan_command`
  only ever checked `result.lease_skipped` — `run_scan` still sends whatever candidates it found
  regardless of how the run ended, so an early circuit-breaker abort produced a normal-looking
  results screen with no indication anything was cut short. Observed 2026-08-13 00:31–00:59 ET: a
  manual `/scan` hit three consecutive full `symbol_timeout_seconds` (150s) timeouts on SPY, TLT,
  and TSLA with zero IBKR response (no error code logged, unlike the Error-10197
  competing-live-session blocks earlier that session) — the circuit breaker correctly aborted after
  processing 35/46 symbols, but the operator only saw an ordinary "0 CC / 0 CSP / 10 buy candidates"
  result. **Fixed:** `_notify_manual_scan_outcome` (mirrors `_notify_scan_blocked`) now edits the
  `/scan` progress message on `aborted_unhealthy` with the processed/total symbol count and forces
  the same reconnect (`_force_scan_reconnect`) the intraday loop uses; the existing `lease_skipped`
  edit was folded into the same helper.
  - `src/notify/approval_service.py`: new `_notify_manual_scan_outcome`, called from
    `handle_scan_command`'s `_run_and_notify` in place of the old inline `lease_skipped` check.
  - Regression tests: `tests/test_notify.py::test_notify_manual_scan_outcome_*` (normal completion
    is a no-op, lease-skip still edits the message, an aborted run reports the partial count and
    reconnects, and a Telegram send failure doesn't block the reconnect).

- **A legitimately slow full sweep (not a dead socket) silently starved every later 15-min cycle —
  no log line, no skip notice, nothing.** `_intraday_scan_loop` `await`ed `run_scan(...)` directly
  inline, so it could not return to `while True`'s top to check the *next* aligned mark until the
  current scan finished. This is distinct from the 2026-06-24 half-dead-socket stall (above): that
  one only happens when the connection is actually dead, and the circuit breaker bails after 3
  consecutive timeouts specifically so this can't happen. A *healthy* connection fetching real data
  slowly trips no circuit breaker and previously blocked just the same. Observed 2026-08-13
  01:15–01:34+ ET: right after a service restart, no symbol had a `scan_state` baseline yet, so the
  S1 materiality gate saw the entire 46-symbol universe as material (`intraday materiality gate —
  46/46 symbols material`) instead of the usual filtered subset; several large chains (SMH, SNOW,
  RGTI, RKLB, TLT, TSLA, UBER) each took 50–60s fetching real quotes (Yahoo Greeks-fallback
  downloads), and the cumulative sweep was still processing symbol 39/46 at `01:34` — the `01:30`
  ET-13:30 cycle was never even attempted; no `RTH cycle starting` log line exists for it. **Fixed:**
  the scan is now spawned as its own task (`asyncio.create_task`) from a new `_run_intraday_scan`
  helper instead of being awaited inline, guarded by the same `bot_data["scan_running"]` lease
  manual `/scan` already uses (so the two still can't run concurrently) — the loop itself keeps
  running its per-mark checks (profit-takes, loss-exits, reconciliation, the health probe)
  synchronously and quickly every 15 minutes regardless of how long a previously-spawned scan is
  still taking; a still-running scan now correctly logs/notifies "previous scan still running" on
  the next mark instead of vanishing.
  - `src/notify/approval_service.py`: new `_run_intraday_scan` (extracted from the old inline block
    — `run_scan` call, `lease_skipped`/`aborted_unhealthy`/success handling, and the post-scan
    pending-order-notification update); `_intraday_scan_loop` now sets the lease and calls
    `asyncio.create_task(_run_intraday_scan(...))` instead of awaiting the equivalent block inline.
  - Regression tests: `tests/test_notify.py::test_run_intraday_scan_*` (the extracted helper's
    success/exception paths) and
    `test_intraday_loop_reaches_next_aligned_mark_while_scan_still_running` — drives the real loop
    with a `run_scan` that blocks on an `asyncio.Event` and asserts the profit-take check fires
    again on a later mark while that scan is still in flight (fails against the old inline-`await`
    code, which never reaches a second mark until the fake scan is released).

---

## Bugs fixed (2026-08-12 — final whole-branch review of the remediation branch)

The last pass over `remediation-phases-1-3` before merge, reviewing the branch as a whole rather
than task by task. Five defects and one dead constant; the first is a regression the branch itself
introduced.

- **Existing positions counted as ZERO against the risk-unit concentration caps.** D1 replaced the
  raw-collateral concentration cap with risk units (`collateral x IV x sqrt(DTE/365)`), but
  `capital.seed_budgets` only ever filled `ticker_collateral`: `ticker_risk` was never populated at
  all and `sector_risk` was only `setdefault`-ed to `0.0`. Both `capital._fits` and
  `risk_engine.validate_candidates` measure a candidate against those risk-unit tallies whenever
  the candidate's own `current_iv` is known — the normal path since Task 2 — so the per-ticker and
  per-sector caps only ever constrained a batch's candidates *against each other*, never against
  the book the account already held. `main`'s pre-branch `_seed_exposures` had seeded and checked
  both `ticker_exposure` and `sector_exposure` cumulatively, so this was a weakening of an existing
  control. **Fixed** by giving `seed_budgets` an optional `iv_of` lookup (default `None` = the old
  behaviour exactly): supplied, option positions charge `ticker_risk`/`sector_risk` at their own
  DTE; stock positions never do (no natural DTE), and neither does an expired or IV-less option.
  `validate_candidates` takes a matching optional `iv_by_symbol`, passed by the full scan sweep
  (from the analytics map it already built) and by `scripts/capacity_report.py` (from the IV map
  already in scope) — no new fetches on either. **Deliberately not threaded:** the order-approval
  re-validation gate (`execution/approval.py`), the single-ticker `/scan SYM` deep-dive and the CSP
  generator's own sizer, all of which would need a new network round-trip on a latency-sensitive
  path. Those three are covered instead by the **cumulative raw-collateral backstop** below.
- **The large-position slot compared the candidate's marginal collateral, not the account's
  cumulative exposure in that ticker.** `_fits` and `validate_candidates` both tested
  `cand.collateral > max_collateral_per_ticker_pct`, so a name already sitting at the ceiling
  looked empty to every new candidate — the same blindness as the risk-unit bug above, in the one
  check that was supposed to be the raw-collateral brake. (This was parked during Task 1 as a
  separate finding; it is closed here.) **Fixed** by comparing
  `budgets.ticker_collateral[symbol] + collateral` in both the IV-missing fallback and the
  large-slot/large-ceiling checks, in `capital._fits` and in `validate_candidates`'s inline copy.
  Cumulative is what makes this pair the backstop for the three un-threaded callers above:
  whatever they know about a candidate's own IV, one ticker can never exceed
  `max_pct_per_ticker_large` (25% of NLV) in raw collateral, and anything past
  `max_collateral_per_ticker_pct` (10%) is refused unless a slot is free. (`capital.charge`'s own
  slot-*consumption* bookkeeping is still marginal, not cumulative — a known, non-blocking gap;
  see "Remaining known issues" below.) **What it deliberately does NOT do** is make the 10% cap
  unconditional: a first large lot in an empty name
  (a $65k META put at $300k NLV) still reaches the slot and still trades, so D1's headline result
  is untouched — verified by re-running `scripts/capacity_report.py`, which is unchanged at 46/46
  with an identical binding distribution. An unconditional 10% check, measured on the same live
  snapshot, would have cut that to 33/46 with 13 symbols at zero lots and `large_ceiling`/
  `large_slot` never firing again. Regression tests: `tests/test_capital.py` (6 new),
  `tests/test_engine.py::TestConcentrationInRiskUnits` (3 new, including the no-`iv_by_symbol`
  order-approval shape).
- **Every ROLL was structurally rejected at the approval-queue re-gate.** The ROC floor, the
  annualized-yield floor and the D2 variance-risk-premium floor applied to all strategies. A
  defensive roll books `roc_pct = 0.0` by construction and pays a premium deliberately below the
  new strike's fair value — that is what a repair costs — so `validate_candidates` rejected every
  one of them on the second pass, *after* the operator had approved the card. **Fixed** by scoping
  those three gates to `_INCOME_STRATEGIES`. A roll's economics stay bounded by
  `strategies/rolling.py`'s own `monitor.roll_defensive` knobs (`max_debit`,
  `min_delta_reduction`, `require_breakeven_improvement`), which are untouched; `cand.ideal`
  remains populated on roll cards as display/audit.
- **`monitor.manage_at_dte` was configured but never read.** The key existed in `MonitorCfg` and
  `settings.yaml`, and `triggers.check_all` read `limits["manage_at_dte"]`, but `intraday.py`'s
  `limits` dict never carried it — so editing the key had zero effect and every management-point
  alert used the hardcoded 21-day fallback. **Fixed** (one line), with a test that fails without it.
- **The fence test had stopped covering the engine path.** `tests/test_eval_skills.py` checked a
  hand-maintained list of six modules that never gained `engine/capital.py` (position sizing and the
  concentration caps), `execution/circuit_breakers.py`, `profit_take.py` or `roll_pipeline.py`. It
  now globs `src/engine`, `src/execution` and `src/strategies` — the pattern the strategies
  directory already used — covering 19 modules, so the fence cannot silently stop covering new code.
- **`IVStats.current_iv` had no test with real quotes.** Every `get_iv_stats` test omitted `quotes`
  and every scan-pipeline test monkeypatched it wholesale, so `_atm_iv_at_30d`'s constant-maturity
  interpolation — which feeds position sizing, the concentration caps, `IdealZone.min_credit` and
  the IV/RV gate — had no coverage of its real code path. **Added** a three-expiry chain with
  distinct IVs (40/60/80% around a parity-recoverable $100 spot) asserting the 30-day interpolation
  lands at 47.5%, then feeding that `IVStats` into `capital.max_contracts`.
- **Dead duplicate constant.** `orchestrator/scan.py`'s `_ASSESSED_LIMIT` was left behind by the
  Task 17 orchestrator split; the live copy is `orchestrator/scan_progress.py:53`. Deleted.

## Bugs fixed (2026-08-10/11 — remediation Phases 1–3: capital, income, and loss management)

The 2026-08-10 full-system review (`docs/superpowers/specs/2026-08-10-remediation-and-ios-app-design.md`
§1) found that the deterministic layer could not trade the universe it was designed for, at the
account's actual size, for economically correct reasons — defects in the capital model (D1), the
income gate (D2), and loss management (D3), plus three narrower correctness bugs (D4, D5, D6)
discovered alongside them and one open measurement gap (D7). The remediation plan
(`docs/superpowers/plans/2026-08-10-remediation-phases-1-3.md`) closed **D1–D6** across Phase 1
(Tasks 1–9) and Phase 2 (Tasks 10–14); **D7 remains open** and is the one item on this list an
agent could not close — see its entry below. Regression tests: `tests/test_capital.py`,
`tests/test_account_sizing.py`, `tests/test_engine.py`, `tests/test_covered_call.py`,
`tests/test_iv.py`, `tests/test_loss_exits.py`, `tests/test_circuit_breakers.py`,
`tests/test_roll_pipeline.py`, `tests/test_monitor.py`, `tests/test_autonomy.py`.

- **D1 — CSP sizing and the concentration gate were never reconciled.** `screen_csp_candidates`
  sized to the *maximum affordable* lot (cash, the old 60% CSP budget, `max_contracts: 10`),
  knowing nothing about `max_pct_per_ticker: 5.0`; `validate_candidates` then **rejected rather
  than trimmed**. A single 1-lot CSP required `NLV >= 2000 x strike`, so at $300k NLV every strike
  above $150 was unreachable — excluding META, GOOGL, MSFT, and most of the Tier-1 core book.
  **Fixed:** `max_pct_per_ticker` was split into three constraints in their proper units —
  feasibility in cash, concentration in **risk units** (`collateral x IV x sqrt(DTE/365)`, so share
  price is no longer a risk measure), and deliberateness via an explicit counted large-position
  slot — behind one shared `engine/capital.py` helper (`resolve_caps` / `max_contracts` /
  `seed_budgets`) that both `cash_secured_put.screen_csp_candidates` and
  `risk_engine.validate_candidates` call, so the generator and the gate can no longer disagree
  about how big a position may be. **Measured:** `scripts/capacity_report.py` (Task 8, re-verified
  after this task's config change) shows **46/46 `would_own` symbols tradeable** at $300k NLV /
  $100k cash, including META (1 lot), MSFT, QQQ, and SPY, none of which could clear the old gate at
  that account size. `max_risk_units_per_ticker_pct` ships at `5.0`; the capacity report's
  per-symbol collateral column shows AMD's single lot alone consumes 3.06% of NLV in risk units
  (SMH 2.85%, NBIS 1.89%, QQQ 1.78%, META 1.77%) — the floor below which AMD becomes unreachable
  again, leaving only a 3.1–5.0 viable band. `5.0` is therefore a deliberate, human-reviewed choice
  at the *permissive* end of that band, not an inherited or arbitrary number — see
  `config/risk_limits.yaml`'s `CALIBRATION WARNING` comment.
- **D2 — the income floor was a hidden IV floor of roughly 25–30%.** `min_roc_pct: 1.0` combined
  with `min_annualized_yield_pct: 12.0` produced a binding floor of `max(1.0%, 12% x DTE/365)`.
  Verified with Black-Scholes at 30 DTE: SPY at 13.5% IV yielded 0.33% ROC at 0.20Δ and 0.66% at
  0.30Δ — rejected at every admissible delta; AAPL at 28% IV was rejected at 0.20Δ (0.71%) and
  passed only at 0.30Δ (1.62%). Every defensive diversifier deliberately added to `universe.yaml`
  (GLD, TLT, XLP, XLU, XLV, XLI, SPY, V, MA, WMT, COST) could never produce a CSP, and composed with
  D1 the emergent strategy was short puts on cheap, high-IV, speculative names only — the opposite
  of the documented Tier-1 core-income intent. **Fixed:** the variance-risk-premium floor already
  computed in `analytics/fair_value.py` (Black-Scholes fair value at *realised* vol HV30, plus
  `ideal_zone.min_credit_edge_pct`) was promoted from display to a real gate
  (`income.require_vrp_edge: true`, reason `premium_below_fair_value`); `min_roc_pct` dropped to
  `0.15` and `min_annualized_yield_pct` to `0.0`, both now noise floors only. The gate asks "am I
  being paid more than this risk is worth?" instead of "is the yield big enough?" — the hidden delta
  floor disappears as a side effect.
- **D3 (2026-08-11, Remediation Phase 2, Tasks 10, 11, 13, 14) — there was no loss management, and
  the one circuit breaker meant to catch a bad day could not see losses.** The only exits were the
  50% profit take, expiry, assignment, and *alert-only* roll triggers firing at DTE ≤ 7;
  `grep -i "stop_loss\|max_loss"` over `src/` and `config/` returned nothing. Short premium's whole
  risk lives in the left tail, so an unattended 15-minute loop that could only add exposure and
  harvest winners was the one configuration able to genuinely hurt the account. Compounding it,
  `circuit_breakers.daily_loss_breached` measured *realized cashflow* (summed `FillRow` credits and
  debits), so a day that sold premium into a 15% drawdown registered as a **profit** and the kill
  switch stayed open while the loop opened more shorts into the same move. **Fixed in four parts:**
  (a) `execution/profit_take.check_loss_exits` (Task 10) buys to close any short whose cost-to-close
  reaches `automation.max_loss_multiple` × the net entry credit (default `2.0`), running each
  intraday cycle through `position_manager.close_short_position` and notifying Telegram — including
  on the failure/partial/no-fill paths, so a close that did not actually happen is never reported as
  one; (b) `mark_based_loss` (Task 11) replaces the cashflow measure with a genuine mark-to-market
  one — today's summed position `unrealized_pnl` against the prior day's `position_snapshots` row,
  tripping at `automation.daily_loss_halt_pct` (3.0) — and the new `drawdown_breached` trips at
  `automation.drawdown_halt_pct` (10.0) below a trailing net-liquidation high-water mark, catching a
  slow bleed no single day trips; both are wired into `execution/approval.process_queued_orders`,
  which auto-engages the persisted `/halt` kill switch on whichever fires first (`daily_loss_breached`
  and its tests are kept for reference but are no longer called); (c) `check_manage_at_dte` (Task 13)
  adds the mechanical 21-DTE management point (`monitor.manage_at_dte`) so a position is reviewed
  while closing, rolling, and holding are all still viable, rather than first at `dte_threshold: 7`;
  (d) the **four-rung autonomy ladder** (Task 14) replaces the old binary MANUAL/AUTOMATED toggle so
  unattended *opening* is arrived at through evidence (`OBSERVE < MANUAL < WHITELIST < FULL`,
  promotion gated by `system_settings.promotion_blockers`), while risk-*reducing* closes run
  independently of the rung under `automation.auto_close_enabled` — closing risk never waits for a
  tap. See "What is built" above for the full behaviour of each.
- **D5 — the wheel's already-collected premium was invisible to the covered-call gate.**
  `campaigns.mark_campaign_assigned` computed `adjusted_cost_basis` (assignment price minus net
  premium per share) on a put assignment, but only the `/campaigns` Telegram formatter read it;
  `screen_cc_candidates` used IBKR's raw `avg_cost`, so `min_strike_vs_basis: 1.00` compared against
  the assignment price rather than the true, premium-reduced basis. **Fixed:** `covered_call.py`
  resolves cost basis via `campaigns.adjusted_cost_basis_for(symbol)` (falling back to IBKR's raw
  `avg_cost` when no open assigned campaign exists) and uses it for the `min_strike_vs_basis` gate,
  ROC, breakeven, and the ideal-zone cost basis — a wheel that collected premium on assignment can
  now write strikes below the assignment price without the gate reading that as locking in a loss.
- **D6 — IV rank compared two different measurements against each other.** `iv_history` stores
  IBKR's `OPTION_IMPLIED_VOLATILITY` daily bar (a ~30-day constant-maturity ATM index) while
  `current_iv` was overridden intraday by `_live_atm_iv` — the mean IV of the four strikes nearest
  spot in the nearest *scanned* expiry (~21–25 DTE). In contango this biased IV rank down; in
  backwardation, up — loosening `iv.min_iv_rank: 30` (a hard gate) exactly when the term structure
  inverted. **Fixed:** the live chain IV is now interpolated to a constant 30-day maturity
  (`_atm_iv_at_30d`, reusing the term-structure slope already computed by
  `_term_structure_slope`) before ranking, so numerator and denominator are the same measurement;
  when the chain carries fewer than two expiries it falls back to the stored daily observation
  rather than the nearest-expiry value.
- **D4 (2026-08-11, Remediation Phase 2, Task 12) — a defensive roll needed economics it could
  never produce, so the candidate list was empty exactly when the monitor fired.**
  `generate_roll_candidates` had one economics path — net credit required, plus
  `income.min_roc_pct`/`min_annualized_yield_pct` — appropriate for an *income* roll (rolling an
  unchallenged position forward for more premium) but wrong for a *defensive* roll (rescuing a
  challenged, deep-delta short from an adverse move): a 0.60-delta short usually cannot be rolled
  to a safer delta for a credit at all, so the roll-candidate list was empty precisely when
  `should_roll` fired. **Fixed:** the function takes a keyword-only `defensive: bool = False`.
  `defensive=True` skips the ROC/annualized-yield tests entirely and instead requires the new leg
  to cut `|delta|` by at least `monitor.roll_defensive.min_delta_reduction` (default `0.10`),
  permits a bounded net debit up to `max_debit` (default `$0.50`/share), and — when
  `require_breakeven_improvement` (default `true`) — requires the new strike to improve the
  breakeven whenever the roll isn't itself a credit. `roll_pipeline.queue_roll_for_approval`
  (the sole production caller of `generate_roll_candidates`, reached by both the Telegram roll
  flow and the intraday monitor's `_try_queue_roll`) now passes `defensive=True` unconditionally
  — every roll it generates originates from a monitor trigger, so income economics never applied
  there. Income rolls (`defensive=False`, the default) are unchanged and still require a net
  credit clearing the ROC/yield floor. Both paths already populate `TradeCandidate.ideal`
  (D2 follow-up, Task 5), so the VRP gate reaches ROLL candidates of either kind unchanged by this
  task. **Also fixed in the same task:** `rolling.py`'s DTE computation used local
  `datetime.date.today()` instead of `market_hours.today_et()` — a residual instance of the class
  of bug the 2026-08-06 output-fidelity audit fixed everywhere else it found it, missed here
  because `rolling.py` was out of that audit's scope. For an operator running east of US/Eastern
  (e.g. UTC+8), local `date.today()` can read a calendar day ahead of the exchange, so
  `should_roll`'s `pos_dte <= 21` trigger could fire a day early. Regression tests:
  `tests/test_roll_pipeline.py` (`test_defensive_roll_allows_a_bounded_debit`,
  `test_defensive_roll_rejects_a_debit_above_the_cap`,
  `test_defensive_roll_requires_delta_reduction`,
  `test_income_roll_still_requires_a_credit_and_roc`, `test_roll_dte_uses_et_not_local_date`).
  **Not in scope for this task:** `monitor.manage_at_dte` (added to `MonitorCfg`/`settings.yaml`
  by this task) is not yet read anywhere — wiring a mechanical close/roll/hold decision point at
  21 DTE is Task 13. (Task 13 added the trigger; the config key itself only became load-bearing in
  the 2026-08-12 final-review fix wave, which threaded it through `intraday.py`'s limits dict — see
  that section above.) **Correction (2026-08-11, code review, fix-round-1):** the delta-reduction
  check as first written (`if pos_delta_abs is not None and (pos_delta_abs - delta_abs) <
  min_reduction: continue`) silently skipped the whole safety check when the position snapshot
  carried no delta reading (`PositionSnapshot.delta` is `float | None`), letting a defensive roll
  through with zero verified delta reduction — a fail-*open* bug directly contradicting this
  task's own "must reduce \|delta\| by at least `min_delta_reduction`" spec. Changed to fail
  closed: `if pos_delta_abs is None or (pos_delta_abs - delta_abs) < min_reduction: continue` —
  an unknown starting delta now rejects the candidate instead of silently passing it. Covered by
  `test_defensive_roll_rejects_when_position_delta_is_unknown`.
- **D7 — ANSWERED 2026-12-30** (`docs/archive/live-validation-2026-08.md`): 77 of 132 entries sent filled (58%); a reprice keeps its order id; 12 rolls filled at the expected credit; IBKR greeks were on 220 of 284 orders, so the Question 4 hard stop is cleared; SOXL and MARA filled. *As written in August:* **every genuinely uncertain execution behaviour still sits behind a default-off flag and has never been exercised against a real broker.** `execution.reprice_enabled`
  and `monitor.roll_execution_enabled` are both `false`, and
  `live_execution.require_ibkr_greeks_when_live` is `true` on a data subscription that has never
  been observed populating `greeks_source == "ibkr"`. Closing this is **measurement, not code**: it
  needs a live TWS/IB Gateway paper session on port 4002 during regular trading hours, a human
  tapping Approve/Reject in Telegram, and ≥ 20 approved orders gathered across multiple sessions —
  none of which an agent can produce, which is why remediation Task 15 is the one task of the
  eighteen that is scaffolded rather than done. The record file, then empty, is **`docs/archive/live-validation-2026-08.md`**, carrying the spec's five questions (mid-limit fill rate by
  liquidity tier; whether the `reprice_enabled` amend modifies rather than duplicates an order;
  whether the BAG combo sign convention is right on a real roll; whether `greeks_source == "ibkr"`
  ever populates; whether Tier 3 names produce candidates end-to-end). **Hard gate, unchanged:** if
  Question 4 comes back 0%, `require_ibkr_greeks_when_live: true` will silently block 100% of live
  income trades — do not proceed toward live trading until that is resolved, or the flag is
  deliberately set `false` with the justification written into that file. Everything below under
  "Validated by mocked tests only" is the same gap seen from the other direction.

### Tradeable capacity at $300k (2026-08)

`scripts/capacity_report.py` is the regression check the unit suite structurally cannot be: the
1,129 tests ask "does the gate reject what it says it rejects" and never "what can this system
trade today," which is why D1 and D2 both passed CI for as long as they did. One row per `would_own`
symbol: how many contracts the account can support right now, and which constraint stops the next
one. Raw output of `python -m scripts.capacity_report --net-liq 300000 --cash 100000`, re-run
2026-08-12 after the final-review fix wave against the committed `risk_limits.yaml` (spot prices
come from live quotes, so the exact figures drift run to run; the binding reasons do not).

**Stale as of 2026-08-27:** the `would_own` list below is the *pre-restructure* one. The
2026-08-27 universe restructure kept the count at 46 but changed the composition — CRM/COIN/XLV/
XLP/TLT dropped out, TQQQ/UPRO/SOXL/MAGS were added — so this run does not cover the new names,
none of which have been through `capacity_report.py`. Re-run it before treating any of MAGS/TQQQ/
UPRO's collateral/risk-unit sizing as verified; nothing about the sizing *logic* changed, only
which symbols feed it.

```
SYMBOL        SPOT  LOTS   COLLATERAL  BINDING
----------------------------------------------
HIMS         30.51    10       27,460  none (hit hard_max)
MARA          9.68    10        8,710  none (hit hard_max)
RGTI         18.09    10       16,280  none (hit hard_max)
SLV          58.55    10       52,690  none (hit hard_max)
SOFI         17.98    10       16,180  none (hit hard_max)
TLT          82.19    10       73,970  none (hit hard_max)
TTD          13.56    10       12,200  none (hit hard_max)
UBER         78.54    10       70,690  none (hit hard_max)
XLE          60.93    10       54,840  none (hit hard_max)
XLF          57.80    10       52,020  none (hit hard_max)
XLU          43.63    10       39,270  none (hit hard_max)
XLP          84.69     9       68,598  large_ceiling
HOOD         94.38     8       67,952  large_ceiling
IGV         103.92     8       74,824  cash
HACK        118.80     7       74,844  cash
RKLB         80.01     7       50,407  ticker_risk
WMT         113.26     7       71,351  cash
BABA        127.85     6       69,036  cash
COIN        148.58     5       66,860  cash
CRM         197.47     4       71,088  cash
PLTR        174.94     4       62,980  large_ceiling
XLI         185.70     4       66,852  cash
XLK         186.09     4       66,992  cash
XLV         168.01     4       60,484  large_ceiling
AMZN        272.27     3       73,512  cash
CRWD        221.90     3       59,913  large_ceiling
DDOG        246.78     3       66,630  cash
NVDA        217.50     3       58,725  large_ceiling
AAPL        304.91     2       54,884  cash
GLD         400.96     2       72,172  cash
GOOGL       343.80     2       61,884  cash
HD          354.48     2       63,806  cash
IWM         300.99     2       54,178  cash
JPM         362.04     2       65,168  cash
NBIS        193.23     2       34,782  ticker_risk
NET         306.97     2       55,254  cash
SNOW        334.14     2       60,146  cash
TSLA        332.81     2       59,906  cash
V           362.82     2       65,308  cash
AMD         474.32     1       42,689  cash
MA          561.44     1       50,530  cash
META        599.12     1       53,921  cash
MSFT        503.81     1       45,343  cash
QQQ         718.45     1       64,661  cash
SMH         572.93     1       51,564  cash
SPY         770.56     1       69,350  cash

46/46 symbols tradeable at this account size.
Coverage: 46/46 requested symbols had usable price/IV data (0 skipped for missing data).
```

**Read it as the D1/D2 evidence, distinct from the tests passing.** Every one of the 46 `would_own`
symbols gets at least one lot — including SPY at $770, META at $599, QQQ at $718 and MSFT at $503,
none of which could clear the old `max_pct_per_ticker: 5.0` gate at this account size (a 1-lot CSP
used to require `NLV ≥ 2000 × strike`). The `Coverage:` line is load-bearing: it is computed from
the pre-filter requested population, so a data outage that silently dropped symbols would show up
as a shrinking numerator instead of a still-100%-looking fraction. Binding distribution: `cash` 27,
`none (hit hard_max)` 11, `large_ceiling` 6, `ticker_risk` 2 (RKLB, NBIS — the two high-IV names
where risk units bind before raw collateral, exactly the D2-shaped signal), `ticker_collateral` 0,
`sector_risk` 0, `csp_budget` 0, `large_slot` 0. Low-IV names being cash-bound rather than
concentration-bound is the model working as designed. The shift versus the 2026-08-11 run
(`cash` 26 -> 27, `large_ceiling` 7 -> 6) is spot drift, not a rule change — IGV, HACK and CRWD
moved across the 25%-of-NLV ceiling as their prices moved — and the 2026-08-12 fix wave's
risk-unit seeding cannot move this table at all, because the hypothetical `--net-liq/--cash`
branch runs with an empty position list. Re-run this after any change to
`risk_limits.yaml → portfolio` or `income`.

## Bugs fixed (2026-08-06 — output-fidelity audit: every user-facing surface rendered and reviewed)

Every formatter was rendered with realistic data and the output read as an operator would see it.
The notification layer itself held up well — quiet 15-min cycles emit **zero** new messages (the
per-thread status message is edited in place), empty states are all specific, and the source
footers are honest. The defects were concentrated in the **ideal-zone analytics** feeding the most
prominent block on every card, plus raw internals leaking into two alerts that fire on live
positions. None of them could reach an order **at that time**: `zone_fit` shipped (and still ships)
at `0.0`, so all four were display-only. That is no longer the whole story — D2 (2026-08-10) later
promoted the zone's `min_credit` to a real risk-engine gate, so an ideal-zone defect of this kind
*would* now be able to reject a trade. Regression tests: `tests/test_output_fidelity.py`.

- **Ideal credit compared the wrong two numbers (P0):** `compute_ideal_zone` priced `min_credit` at
  the band's **anchor** strike, and the card then rendered it against the **offered** contract's
  premium. Option value falls steeply with moneyness, so every strike above the anchor was
  systematically mislabelled — measured on AAPL (spot 232.40, 29 DTE, HV30 22.2%, anchor 240.32): a
  $250C at $2.31 read "below fair value" while trading at **2.0× its own $1.13 floor**, and a $255C
  at $1.42 at 2.4× its own. Since a typical 0.25–0.30Δ covered call sits *above* the anchor, the
  common case was a false warning against a good trade. **Fixed:** new
  `fair_value.zone_for_contract(zone, strike, iv, *, cost_basis)` re-prices the floor at the strike
  actually on offer; both generators call it per candidate. The band stays memoized per DTE.
- **ROC/yield floor used the wrong denominator for covered calls (P0, found while fixing the
  above):** `min_credit_for` (then private, `_min_credit`) divided by *strike* for both
  strategies, but a CC's gate is `premium/avg_cost` (only a CSP's is `premium/strike`). On a
  strike above basis — the normal case for a CC — this inflated the floor and made it **rise**
  with strike while fair value fell, so the floor was non-monotonic. **Fixed:** `min_credit_for`
  takes a `roc_basis`; CC passes cost basis, CSP passes strike.
- **"✓ in zone" endorsed at-the-money covered calls (P0):** `_snap_to_level` translated the whole
  band onto a nearby support/resistance level, preserving dollar width. Moneyness is non-linear, so
  that does **not** preserve the delta profile the width encodes. Same AAPL case: resistance at
  248.10 sat 2.0% inside `support_pull_pct: 3.0`, shifting the band from 237.59–253.15 (Δ0.44–0.16)
  to 232.54–248.10 (**Δ0.53**–0.22) — an inner edge $0.14 from spot. A 53-delta covered call
  rendered "✓ in zone", and the verdict was near-unfalsifiable (anything ATM to +7% passed).
  **Fixed:** the inner edge is clamped back to `em_lo_mult` after snapping, so the band stretches to
  reach the level instead of sliding through spot. Inner edge is now Δ0.42.
- **Two definitions of "today" (P0):** `date.today()` (server-local) was used in 16 modules while
  `OptionQuote.dte` used ET. For an operator in UTC+8 these disagree for most of the working day —
  visible *inside a single roll alert* as "`DTE=12 <= threshold=14`" beside "`DTE 13`", and reaching
  `risk_engine.py`'s earnings/DTE windows, `triggers.check_dte_threshold` (firing a day early), and
  `price_data`'s settled-bar check. This is the same class of bug as the 2026-06-24 EOD Δ-baseline
  skew, which was fixed locally rather than generally. **Fixed:** `market_hours.today_et()` is now
  the single definition of a market date; the two ad-hoc local `_today_et()` helpers
  (`eod_report`, `eval/reconcile`) delegate to it. `date.today()` remains only for genuinely local
  concerns (backtest fallbacks).
- **Raw debug text in roll / assignment alerts (P1):** `RollAlert.detail` rendered as
  `delta=0.46 > ceiling=0.45` and `DTE=12 <= threshold=14`, and trigger names as
  `delta_drift + dte` — a jarring contrast with the 22-entry `_REJECT_REASON_LABELS` table used
  elsewhere. **Fixed:** all five `check_*` functions write prose ("Delta 0.46 has drifted past the
  0.45 roll line — the short is tracking the underlying more closely than intended"), and
  `_TRIGGER_LABELS`/`_humanize_trigger` renders "Triggers: delta drift + nearing expiry".
- **OCC symbol leaked into the two position alerts (P1):** `format_profit_alert` and
  `format_auto_close_result` printed `AAPL  260818C00245000` (double space and all) while every
  other card rendered `AAPL $245C Sep 04` — the same contract was unrecognisable between messages.
  **Fixed:** both take the contract's parts and render via the new shared
  `formatters.contract_label()`; `profit_take.py`'s inline auto-close **error** message was leaking
  it too and now uses the same helper.

## Bugs fixed (2026-06-24 — EOD report quality & unrealized-Δ baseline)

After two live EOD reports surfaced a redundant, hard-to-read summary, the report was reworked and
a real bug was found:

- **Unrealized Δ baseline silently broken (date skew):** `_build_eod_summary` keyed the JournalRow
  on local `date.today()` while `_load_yesterday_unrealized` / `_compute_realized_pnl` read by the
  **ET** trading day. In UTC+8 the EOD run fires next-morning local, so the write date and read date
  differed — yesterday's row was never found and the unrealized Δ collapsed to the *full* unrealized
  value every day (visible in the first two reports: Δ exactly equalled the total). **Fixed:** a
  single `_today_et()` anchors the summary date so write and read align.
- **Narrative was ~70% redundant:** the Claude journal paragraph restated the figures already shown
  in the stats block (prompt literally said "Be specific about numbers"). **Fixed:** `prompts/eod.py`
  now instructs interpretation only — explain *why* it moved + one action for tomorrow, one sentence
  on a quiet day — and forbids restating the numbers.
- **Drivers line was always empty:** `top_movers` was built from option positions only, so a
  stock-only book (e.g. a wheeled/assigned holding) showed no driver. **Fixed:** movers now aggregate
  unrealized P&L by underlying across **all** sec_types; `EODSummary.mover_pnl` carries each one's
  P&L so the report renders "Drivers: NVDA -$7,673".
- **Formatting:** the metric block is now a ``` code fence ``` (columns actually align in Telegram's
  proportional font — the old manual space-padding did not), adds an **NLV/BP** line and the day's Δ
  as **% of NLV**; the "excludes assignment P&L" disclaimer is shown only when there was cashflow or
  fills (suppressed on flat days); and the static 30+ ticker watchlist collapses to "N names
  (unchanged)" unless it actually changed (`EODSummary.watchlist_changed`).

## Bugs fixed (2026-06-02 full-system audit — P0/P1 remediation)

All P0 and P1 bugs from the 2026-06-02 audit have been fixed:

**P0 (real-money risk — fixed):**
- **P0-01 TOCTOU double-order:** `OrderRow` now has `UniqueConstraint("approval_id")`; `_process_button` wraps the insert in `try/except IntegrityError` so concurrent Telegram callbacks produce exactly one order.
- **P0-02 Orphan SUBMITTED orders:** On startup, `_recover_orphan_orders()` resets SUBMITTED rows with no `ib_order_id` back to QUEUED.
- **P0-03 Stale candidate data on re-scan:** `_persist_candidates` deletes the existing row before inserting fresh data; `CandidateRow` has `UniqueConstraint("candidate_id")`.
- **P0-04 DB session held across IBKR I/O:** `process_queued_orders` fetches account/positions before opening the session, not inside it.
- **P0-05 Double-subscribe on AutoReconnect:** `_on_reconnect()` clears `_subscriptions` and `_entry_iv` before calling `_refresh_subscriptions`, preventing duplicate market-data lines.
- **P0-06 `cancelMktData` silent no-op:** `_subscriptions` now stores `(PositionSnapshot, Contract)` tuples; the original subscribed Contract object is used for cancellation.
- **P0-07 Stale spot price from `snapshot=True`:** `_get_spot` and `_get_spot_async` fall back to the snapshot's previous-close tick (`ticker.close`, no extra request) when `marketPrice()` is NaN/0, and only as a last resort to `reqHistoricalData` for the last daily close bar — bounded by `market_data.spot_history_timeout_seconds` (default 10s) instead of ib_async's 60s default, since this path was the dominant cost of `/scan` on weekends/no-subscription sessions (~60s × every symbol).
- **P0-08 CONFIRM LIVE uses pre-wait quote:** In live mode, `_fetch_quote`, `validate_live_quote`, and `build_limit_order` now execute *after* the CONFIRM LIVE event fires, not before.
- **P0-09/10/11 Test gaps:** Added `tests/test_buy_candidates.py` (full coverage), `test_connection.py` (AutoReconnect), and concurrent double-execution test in `test_execution.py`.

**P1 (should-fix — fixed):**
- **P1-01/02 Rolling ROC/collateral fiction:** ROC now uses `roll_credit / new_strike` (not entry premium); collateral is `strike × contracts × 100`.
- **P1-03 IBKR negative bid sentinel:** `_clean_bid()` in `market_data.py` converts −1.0 to `None`; `validate_live_quote` rejects `bid < 0` with `negative_bid_sentinel`.
- **P1-04 `bid=0` inconsistency:** `build_limit_order` now accepts `bid=0` with a valid ask; uses `ask/2` as effective mid for far-OTM options.
- **P1-05 Delta sign not validated:** `validate_candidates` rejects PUT candidates with positive delta and CALL candidates with negative delta (`delta_sign_mismatch`).
- **P1-06 `max_contracts` not enforced:** The `max_contracts` config key is now checked in `validate_candidates` (`contracts_exceeds_max` reason).
- **P1-07 Stale DTE in re-validation:** `process_queued_orders` recomputes DTE from `cand.expiry` before Phase 1 re-validation.
- **P1-08/19 Wrong buying power field:** `get_account_snapshot` populates `buying_power` from `AvailableFunds` (not the 2–4× leveraged `BuyingPower` tag); CSP sizing uses `excess_liquidity`.
- **P1-09 `_reconnecting` flag race:** `AutoReconnect._on_disconnect` sets `_reconnecting = True` synchronously before `create_task`.
- **P1-10 Infinite AutoReconnect loop:** `AutoReconnect` accepts `max_reconnect_attempts` (default 20); logs CRITICAL after exhaustion. *(2026-09-25: exhaustion no longer ends the loop — it drops to a Gateway-port watch mode; see "Bugs fixed (2026-09-25 …)".)*
- **P1-11 Per-candidate TTL:** `expires_at` is computed inside the candidate loop so each candidate has a fresh TTL window.
- **P1-12 Send failure leaves phantom PENDING:** On `bot.send_message` failure, the approval row is immediately marked EXPIRED so it never blocks execution.
- **P1-13 No Telegram on TTL-null cancel:** `process_queued_orders` now sends a Telegram notification when it cancels an order for missing TTL.
- **P1-14 Journal duplicate rows:** `JournalRow` has `UniqueConstraint("entry_date")`.
- **P1-15 ARG_MAX risk in Claude runner:** All three `subprocess.run` calls in `runner.py` now pass the prompt via `stdin` instead of `-p`, bypassing the 128 KB ARG_MAX limit.
- **P1-16 HV simple vs log returns:** `_compute_hv30` now uses log returns (`np.log(close / close.shift(1))`) matching IBKR's log-normal IV model.
- **P1-17 IV percentile with tiny history:** `iv_percentile` returns `None` when fewer than 30 observations are available.
- **P1-18 ATR score backwards:** The ATR contribution that penalised high-ATR stocks has been removed from `technical_score` in `_scoring.py`.
- **P1-20/21 Cron timezone and supervisor:** SETUP.md updated with `TZ=America/New_York` cron prefix and process supervisor examples.

**Previously fixed (2026-06-01 audit):**
- Double-execution poll loop, rolling collateral 10× undercount, DTE zero-division, live re-gate stale quotes, `expires_at=None` bypass, market-data line leak, AutoReconnect silent failure, IV percentile off-by-one, EOD net delta, DTE timezone, RTH boundary, migration concurrency, IV history uniqueness, ClaudeReview recommendation validation, bid=0 `_fetch_quote` acceptance, config drift.

## Bugs fixed (2026-06-12 system review — SYSTEM_REVIEW.md Phase 1)

The independent review in `SYSTEM_REVIEW.md` found 8 new findings (F1–F8) not covered by
the 2026-06-02 remediation. Phase 1 (the AUTOMATED-mode safety gate) is fixed; the remaining
findings are sequenced in `IMPROVEMENT_PLAN.md`.

- **F1 Auto-close bypassed the order infrastructure (P0 the moment AUTOMATED mode runs):** the
  profit-take auto-close called `ib.placeOrder` directly — no `OrderRow`/`FillRow`, no
  cancel-on-timeout, no idempotency. A working DAY close that didn't fill in time stayed open while
  the next intraday cycle placed a *second* buy-to-close (risking a net-long position); EOD cashflow
  omitted the BUY debit; and the verdict-ledger reconciler mislabeled the close as
  `expired_worthless`, corrupting learning-loop labels. **Fixed:** new
  `src/execution/position_manager.py::close_short_position` routes the close through the same
  `OrderRow`/`FillRow` lifecycle + cancel-on-timeout as entries, and is idempotent at the contract
  level (deterministic `close:` candidate id + `has_active_order`). `_auto_close_position` is now a
  thin Telegram-notification wrapper. Buy-to-close still skips the income Rules Engine gate (it is
  risk-reducing) but always records the order/fill.
- **F3 Malformed `entry_cutoff` silently killed the intraday loop:** `SchedulerCfg.eod_report`
  and `entry_cutoff` now have a Pydantic `HH:MM` validator (fail loud at config load),
  and the intraday-loop body is wrapped in a catch-all so a single bad cycle can never propagate out
  of `while True` and kill profit-takes/scans without an alert.
- **F4 entry-cutoff feature untested:** added `is_new_entry_window` boundary tests (15:00 exact,
  early-close day, holiday, custom cutoff, malformed string) and `SchedulerCfg` time-validation tests.

## Bugs fixed (2026-06-12 system review — SYSTEM_REVIEW.md Phase 2, pre-live cutover)

- **F2 No premium-collapse re-gate:** `validate_live_quote` now rejects a fill (`live_premium_collapse`)
  when the live mid drops below `risk_limits.yaml → live_execution.min_live_premium_ratio` (default
  0.80) of the approved premium — closing the IV-crush gap (approved at $2.50, filled at $0.60) the TTL
  only bounded.
- **F6 yfinance greeks could gate live trades:** in LIVE mode, `validate_live_quote` now requires
  IBKR-sourced live greeks (`live_greeks_required`) for income candidates — the paper Black-Scholes/
  yfinance delta fallback can no longer vet a real-money fill. Gated by
  `live_execution.require_ibkr_greeks_when_live` (default `true`). Paper mode keeps the degrade-on-
  missing-greeks behaviour.
- **AUTOMATED-mode circuit breakers + kill switch:** new `src/execution/circuit_breakers.py` enforces
  `automation.max_auto_trades_per_day` (cap on new-exposure entry orders per ET day, enforced in
  `process_queued_orders`), `automation.daily_loss_halt_pct` (auto-engages the kill switch when today's
  mark-to-market P&L, via `mark_based_loss`, drops this % of net liquidation vs. the prior position
  snapshot), and `automation.drawdown_halt_pct` (auto-engages when net liquidation, via
  `drawdown_breached`, falls this % below its trailing high-water mark). The `/halt` and `/resume`
  Telegram commands flip a persisted `execution_halted` switch checked by the order-poll loop, the
  auto-queue path, and the intraday loop; profit-take closes still run while halted (closing risk is
  always allowed). **Correction (2026-08-11, D3):** the loss breaker originally measured *realized
  cashflow* (`daily_loss_breached`/`realized_cashflow_today`, summed FillRow credits/debits), which
  reads a day the system sold premium into a real drawdown as a profit — the kill switch never tripped
  while new short positions kept opening into the same adverse move. `mark_based_loss` (and the new
  `drawdown_breached` slow-bleed catch) replace it in the wiring; the old function and its tests remain
  for reference but are no longer called from `process_queued_orders`.
- **F5 Cross-process concurrent scans:** a persisted scan lease (`system_settings.acquire_scan_lease`/
  `release_scan_lease`, wrapped around `run_scan`) serialises full scans across processes so concurrent
  `/scan` commands can't compete for the ~100 market-data line cap. The morning cron was removed — the
  15-min daemon loop's first cycle does a full sweep and is sufficient.
- **No DB backup story:** the EOD run now calls `maintenance.backup_database()` — a consistent online
  SQLite snapshot into `data/backups/`, rotated to the last 7. The system of record (orders, fills,
  learning history) is no longer a single point of failure.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 1: signal & approval integrity)

The independent Fable-5 review (`IMPROVEMENT_PLAN.md`, N1–N23) targeted the signal layer and
approval integrity. Phase 1 — the two findings that change *what gets traded* — is fixed:

- **N1 Regime scoring was inverted for short premium:** `technical_score` rewarded selling calls
  into BULLISH regimes and puts into BEARISH — the alignment for *buying* options, backwards for a
  premium seller (weight ~0.20–0.25 of the blend, so it systematically mis-ranked toward the
  riskiest regime/right combinations). **Fixed** in `src/strategies/_scoring.py`: a short put (CSP)
  is favoured in BULLISH (+10) and penalised in BEARISH (−5); a short call (CC) is favoured in
  BEARISH/SIDEWAYS (+10) and penalised in BULLISH (−5). A full (regime × right) matrix test pins
  the direction (`tests/test_strategies.py::test_technical_score_regime_matrix`).
- **N2a Approved order ≠ executed order:** `candidate_id` is a deterministic, date-free hash and
  `_persist_candidates` delete+reinserts the payload every re-scan, so the 15-min loop could change
  `contracts`/`premium` between approval and execution — and `_load_candidate` read the *latest*
  payload, executing a size the human never approved. **Fixed:** `ApprovalRow` and `OrderRow` now
  carry a frozen `snapshot` (the `TradeCandidate` payload at the moment it was shown/approved).
  `_send_with_session` and `_auto_queue_candidates` freeze it; `_process_button` copies the
  approval's snapshot onto the order; `execution/approval.py::_load_candidate` executes the OrderRow
  snapshot (falling back to `CandidateRow` only for legacy rows). The lightweight migration in
  `db.py` adds the two columns to existing DBs.
- **N2b Ledger signal-vector noise:** `record_verdicts` refreshed the verdict-ledger `signals` on
  every re-scan, so the row that eventually received the realized outcome no longer carried the
  signal vector of the scan that produced the fill. **Fixed:** once any `OrderRow` exists for the
  candidate, the pre-outcome fields are frozen (`_candidate_is_committed`), mirroring the N2a
  snapshot freeze. Recorded outcomes were already preserved.
- **N2c `candidate_id` composition:** documented in `make_candidate_id` — the id is deliberately
  **date-free** (the property that lets the 15-min loop dedupe via `has_active_order`); payload
  drift is handled by the N2a snapshot freeze, not by encoding the date. No stale "+date" docstring
  remained in `models.py`.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 2: AI-layer hardening)

- **N3 Unsandboxed `claude -p` subprocess:** the headless CLI ran ~26+×/day with only
  `--output-format json` — no turn cap, no tool restriction, no model pin. The fence isolates
  Claude's *output* from execution, but the subprocess itself had the user's default tool
  permissions. **Fixed:** `runner._build_cmd` now assembles every call site with `--max-turns`,
  `--disallowedTools`, and an optional `--model` pin, all config-driven
  (`claude.max_turns` / `disallowed_tools` / `model` in `settings.yaml`; shipped defaults:
  one turn, a full tool denylist, model pinned to `claude-sonnet-4-6`). The flags don't change
  the JSON envelope, so parsing is unaffected.
- **N9 Unbounded memory injection:** `_load_memory` had no limit, so 30 days × every scan's
  surfaced candidates grew into thousands of history lines per prompt (cost, latency, and an
  echo chamber of Claude's own prose). **Fixed:** `_load_memory` keeps ≤3 rows per symbol
  (outcomes first); `_persist_memory` upserts one `claude_memory` row per (symbol, strategy,
  day) — refreshed with the best-ranked candidate's verdict — instead of one row per candidate
  per 15-min cycle. A recorded outcome is never clobbered.
- **N12 auto-open semantics documented (design decision):** whenever the system opens a position
  without a human tap, it trades the **deterministic, gate-passing slate**; Claude's review is
  enrichment shown for the record but does **not** filter, gate, or reorder what executes — a
  "skip / confidence 0.9" verdict changes nothing. This is required by the fence (Claude must never
  gate an order). To raise the auto-open bar, raise `weights.min_candidate_score` (which applies at
  every rung) — never route it through Claude's verdict. `_auto_queue_candidates` queues the slate;
  the execution-time Rules-Engine re-gate and circuit breakers remain the only deterministic guards.
  *(Written when auto-open was the binary AUTOMATED half of a MANUAL/AUTOMATED toggle; Task 14
  replaced that with the four-rung ladder, so "auto-open" now means WHITELIST's listed symbols and
  anything at FULL. The semantics above are unchanged by that — only the name of the state is.)*
- **N17 Hardcoded universe prices would rot:** `strategist._UNIVERSE_CONTEXT` carries Jun-2026
  prices/IV ranks; over months Claude would anchor on wrong levels with high confidence.
  **Fixed:** the static block now opens with a STALE banner (figures are coarse qualitative
  anchors only), and the scan injects a **scan-time spot-price block** (from the technicals
  computed each scan) marked authoritative, so Claude reasons from current levels.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 3: data integrity & risk-engine accuracy)

- **N4 IV history was bootstrap-only:** the only writer to `iv_history` was the one-shot
  `scripts/backfill_iv.py`, so the IV-rank window aged silently — and IV rank is both the largest
  score weight (0.30) and a hard gate (`min_iv_rank`). **Fixed:** a new `src/storage/iv_history.py`
  centralises access; the EOD run appends one IV observation per universe symbol each day
  (`_append_daily_iv`, idempotent on `(symbol, date)`); and `/health` warns (with a new "IV history"
  status line) when any universe symbol's latest observation is older than 5 days or missing.
  **Hardened (2026-06-24):** `_append_daily_iv` no longer hangs the whole EOD report when IBKR's
  historical-data farm (HMDS) is down for the session. Each `reqHistoricalData` call is bounded by
  `_IV_REQUEST_TIMEOUT_S` (8s) via `asyncio.wait_for` instead of ib_async's 60s default, and a
  circuit breaker (`_IV_MAX_CONSECUTIVE_FAILURES`, 5) aborts the loop once a run of symbols all
  fail — a dead farm fails identically for every symbol, so grinding the full universe just delayed
  the (IV-independent) P&L summary and Telegram send by ~1 hour. On a dead farm the run now bails in
  ~40s, sends the summary on time, and lets `iv_history` age one day (it back-fills on the next
  healthy run). This mirrors the scan loop's half-dead-socket guard.
- **N5 Inconsistent exposure seeding:** `_seed_exposures` counted existing short puts at |option
  market value| (~1% of notional) for per-ticker/sector concentration but at strike×100 for the
  CSP-collateral tally, so a ticker with several working short puts looked nearly unexposed to the
  5%-per-ticker cap. **Fixed:** short puts now contribute strike×100×|contracts| to ticker/sector
  exposure too, matching exactly how a new CSP candidate is charged.
- **N6 ±15% strike band excluded the high-IV tier:** at IV≈100%/30 DTE a 0.25-delta strike sits
  20–30% OTM — outside a fixed ±15% band — so SOXL/LABU/TSLL/MARA/RGTI etc. rarely produced
  candidates. **Fixed:** `_strike_band_pct` scales the band with the symbol's stored IV
  (`max(strike_band_pct, strike_band_iv_mult · IV · √(DTE/365))`), with optional per-symbol
  `universe.yaml → strike_bands` overrides for the extreme-IV leveraged ETFs (so they work before
  their IV history is backfilled). *Live note, answered 2026-12-30:* SOXL has filled 4 times and MARA twice; RGTI never did and left the universe on 2026-12-22.
- **N10 Premium could be priced off a stale `last`:** `OptionQuote.mid` falls back to `last`, so a
  candidate's premium/ROC/yield/score could be computed from a prior-session print when the snapshot
  had no two-sided market. **Fixed:** added `OptionQuote.strict_mid` (no `last` fallback; accepts
  bid=0 with a positive ask) and the CC/CSP generators now price off it. The order builder already
  refused `last` at send time; the strategy layer now matches.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 4: operational robustness)

- **N7 Scan-lease TTL race:** a full ~60-symbol scan can exceed the 600 s lease TTL, so the lease
  could expire mid-scan and let a second scan start — the exact line-cap poisoning the lease
  prevents — and `release_scan_lease` unconditionally zeroed the key, possibly releasing a lease
  another process had since claimed. **Fixed:** the lease value is now `"<expiry>|<owner-token>"`;
  `acquire_scan_lease` returns a stable owner token, the scan loop calls `renew_scan_lease(token)`
  each symbol (heartbeat that extends the TTL), and both `renew` and `release` are compare-and-swap
  on the owner — a scan that overran and was re-claimed can neither renew nor clobber the new holder.
- **N8 A REJECTED order could have a real fill:** if the executor's monitor loop throws (e.g.
  `cancelOrder` on a dropped socket) the except path marks the order REJECTED, but the SELL may
  already have filled at the broker — leaving a live short with no FillRow (invisible to profit-take,
  no entry IV, mislabelled ledger). **Fixed:** `reconcile_orphan_fills` now sweeps REJECTED/CANCELLED
  orders that carry an `ib_order_id` in addition to SUBMITTED ones, so a fill that landed during the
  failure window is recovered. Pre-placement cancels (TTL/re-validation) have no `ib_order_id` and
  are correctly ignored.
- **N11 Chase repriced against a stale quote:** the reprice loop consumed `quote.bid/ask` captured
  before `placeOrder`, so 45–90 s later it chased a stale bid. **Fixed:** each chase step re-fetches
  the live bid/ask (`_refetch_bid_ask`) before computing the next limit. (Repricing remains default
  OFF pending live-paper verification — see the live-verification list.)
- **N14 Profit-take burned a fixed sleep per position:** `_check_profit_takes` slept the full
  `quote_timeout_seconds` for every short position each 15-min cycle. **Fixed:** it now polls for the
  bid/ask in 0.1 s steps and returns as soon as a two-sided market arrives (same pattern as
  `_fetch_quote`), bounded by the same timeout.
- **N13 EOD figure mislabelled "realized P&L":** the EOD figure is daily option premium *cashflow*
  (credits − debits), not a paired realized P&L, yet it flowed into the Telegram summary and Claude's
  narrative under the wrong name. **Fixed:** both boundaries now label it "premium cashflow" with a
  note that assignment stock-leg P&L is excluded; the `JournalRow.realized_pnl` column and
  `EODSummary.realized_pnl` field are retained (with clarifying comments) for back-compat.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 5: validation & strategy evidence)

- **N22 Scoring model was unvalidated:** nothing linked `blended_score` to realized outcomes,
  even though the verdict ledger stores exactly that. **Added** `src/claude/eval/score_metrics.py`
  + `scripts/evaluate_scores.py`: over closed ledger rows, it buckets `blended_score` (and each
  scorecard component) by realized win rate / mean P&L and reports a per-signal Pearson
  correlation. Read-only evidence to re-derive `scoring_weights.yaml` **by hand** — the fence
  forbids any automatic feedback into the engine. (This is the analysis tool; an actual
  weight change still awaits enough closed paper fills.)
- **N21 Backtest couldn't measure the edge:** v1 priced premiums at trailing HV (fair value ⇒
  edge ≈ 0). **Added** a v2 path — `simulate(..., iv_series=…)` prices entries from stored daily
  IV (`iv_history`, via `data.load_iv_series`), so the variance-risk premium is actually measured
  (`mean_vrp_pct`); `params.profit_take_pct` simulates the 50% take and `params.min_iv_rank` gates
  by IV rank. v1 behaviour is unchanged when no `iv_series` is supplied.
- **N20 Roll pipeline not wired:** `generate_roll_candidates` had no production caller and
  `execute_roll` was unreachable. **Wired** end-to-end: `execution/roll_pipeline.py::
  queue_roll_for_approval` (monitor `fire_alerts` → chain fetch → candidate → PENDING approval) →
  Telegram Approve → QUEUED ROLL order → `process_queued_orders` → `execute_roll`. Gated by
  `monitor.roll_execution_enabled` (default OFF) until the BAG sign convention is verified on live
  paper. `validate_candidates` now treats ROLL as exposure-neutral so the queue re-gate doesn't
  double-count the replaced leg.

## Bugs fixed (2026-06-13 — IMPROVEMENT_PLAN.md v2 Phase 6: hygiene / clarity)

- **N15 Silent gaps:** (a) universe symbols missing from `universe.yaml → sectors:` silently
  escaped the per-sector cap — the scan now warns at start, listing the unmapped symbols; (b)
  `market_data.max_concurrent_lines` was read by nothing — a `MarketDataCfg` validator now enforces
  `chain_batch_size ≤ max_concurrent_lines` (fail loud at config load); (c) the unenforced-config-key
  guard test now also covers `settings.yaml` (every leaf key must be referenced in `src/`).
- **N16 Mislabelled signals:** `prob_profit` (which is P(expire OTM) ≈ 1−|delta|, not P(profit))
  renamed to `prob_otm` across the schema, generators, prompt, ledger signal vector, and score
  report; the prompt line now reads "Prob. OTM (≈1−|Δ|)". `_adx_proxy`/`TechnicalStats.trend_strength`
  (ATR/price — a volatility measure, never ADX) renamed to `_atr_ratio`/`atr_ratio`.
- **N18 Drawdown-CC policy (explicit decision):** kept `min_strike_vs_basis: 1.00` — an underwater
  holding generates no covered calls (writing below basis would lock in a loss on assignment).
  Documented in code + `risk_limits.yaml`: lower the knob (e.g. 0.95) to allow below-basis writes.
- **N19 Morning volume gate:** the day-volume liquidity gate is now time-aware — before
  `liquidity.morning_volume_cutoff_et` (default 10:30 ET) it is skipped so a 9:45 scan doesn't reject
  liquid chains whose volume hasn't printed yet (OI + spread still apply). `volume_gate_active()` is
  injectable for deterministic tests.
- **N23 Trading logic in the notify layer:** the profit-take orchestration
  (`check_profit_takes` + `net_entry_credit_per_share` + the auto-close/alert glue) moved from
  `notify/approval_service.py` to `execution/profit_take.py`; the daemon re-exports it and the
  Telegram sends go through the passed bot. The intraday-loop *driver* stays in the daemon (its
  lifecycle), but the trading control flow no longer lives in `notify/`.

---

## Built (2026-06-24 — raw analytics surfaced to the AI layer + deep-dive hardening)

- **Raw technical / fundamental / IV-microstructure signals now reach the reasoning layer.**
  Previously the prompt only carried the opaque ScoreCard composites (`Tech=`/`Fund=`/`IV=`),
  while RSI, regime, SMA position, ATR/price, P/E, D/E, FCF, dividend/ex-div, IV-percentile,
  IV/RV, term-structure slope, and put/call skew were computed every scan and discarded before
  reaching Claude/Ollama (and `term_structure_slope`/`put_call_skew`/`iv_percentile` were dead —
  computed, some at chain-fetch cost, but consumed nowhere). `strategist.build_prompt` now takes an
  `analytics` map and annotates each candidate with a compact Technicals / Fundamentals / IV-structure
  block (`_analytics_lines`); `run_scan` and `run_ticker_scan` thread their `analytics_map` through
  `review_candidates` → `runner`/`ollama_runner` → `build_prompt`. This also fixes a latent
  mismatch where the single-ticker SUMMARY GUIDE asked the model to interpret "RSI/trend" that the
  prompt never supplied. Enrichment only — never reaches the engine (the fence). New prompt tests.
- **Single-ticker deep-dive no longer goes silent when nothing qualifies.** `run_ticker_scan`
  previously gated the macro/sector backdrop **and** the LLM Read behind a passing candidate, so a
  name with no gate-clearing contract lost both the "🌐 Market & Sector" line and the "🧠 Read".
  The backdrop is now always fetched, and the Read falls back to reviewing the closest near-miss per
  strategy (surfaced only as the overall `summary`, never as a per-candidate verdict). The prompt
  intro is gate-neutral for single-ticker so the framing stays honest when reviewing near-misses.

## Built (2026-06-24 — holistic single-ticker `/scan TICKER` deep-dive)

- **Educational, context-aware single-ticker scan:** `/scan TICKER` now produces a holistic read
  rather than just a verdict. New `src/analytics/sector_context.py` builds a `SectorContext`
  (yfinance GICS sector/industry → SPDR sector-ETF proxy, plus 1-month/5-day sector, SPY, and
  ticker returns and a relative-strength figure from the day-cached OHLCV store; fully fail-soft).
  `run_ticker_scan` gathers the ticker's prior-recommendation memory, `MarketConditions` (VIX), and
  the `SectorContext` off-thread (in parallel) and passes them to `review_candidates(...,
  single_ticker=True)`. The `single_ticker` flag switches `strategist.build_prompt` to inject the
  sector backdrop and request a new `ClaudeReview.summary` field — a plain-English synthesis that
  *explains what each metric (IV rank, VRP, delta, RSI, earnings) means*, reads the VIX regime and
  sector performance, and gives an overall sentiment. The card renders a deterministic
  "🌐 Market & Sector" line and a "🧠 Read" block, plus a `📌` assignment-considerations line under
  each contract verdict. Full-universe `/scan` is unchanged (the prompt omits `summary` to keep the
  buy-list concise). Enrichment only — none of this reaches the deterministic engine (the fence).
  Backed by `tests/test_sector_context.py` + new prompt/formatter tests (14 new tests).

## Built (2026-06-21 — C5: reprice extended to close and roll legs)

- **SmartPricing fill-walking extended to all three execution paths (C5):** `reprice_limit` chase
  loops now run in `position_manager.close_short_position` (BUY-to-close, steps toward ask) and
  `roll_executor.execute_roll` (BAG combo, re-fetches per-leg quotes, steps net-credit limit
  toward market with a floor of `min_live_premium_ratio × approved credit`), in addition to the
  existing entry-SELL path in `executor.execute_candidate`. All three gated by
  `execution.reprice_enabled` (default false) — live-paper verification of the `placeOrder` amend
  still required before enabling (see "Remaining known issues" below). 3 new tests cover the close
  and roll reprice paths.

## Bugs fixed (2026-06-18 — Ollama circuit breaker)

- **Ollama parse failures logged every cycle:** `qwen3` with `format: "json"` leaks `<think>`
  traces that produce malformed JSON, generating a WARNING on every scan cycle even when the model
  is persistently unhealthy. Added a module-level circuit breaker in `src/claude/ollama_runner.py`:
  after `_CIRCUIT_THRESHOLD` (3) consecutive connection errors or unparseable outputs the circuit
  opens, subsequent calls return empty immediately with only a DEBUG trace, and a single WARNING is
  logged when it opens. The circuit resets (with a recovery WARNING) on the first successful parse.
  All four public functions (`review_candidates`, `review_roll`, `write_journal_narrative`,
  `propose_skill`) participate.

## Bugs fixed (2026-06-24 — clientId collision on fast restart left /account & /status dark)

- **A quick stop→start cycle disabled the scan connection for the whole session:** the approval
  service's exec and scan connections (and the monitor) each did a single one-shot
  `connectAsync` with no retry. On a fast restart, IB Gateway still held the previous process's
  client IDs for a few seconds, so the new connect raced the old sockets' teardown and hit
  `Error 326` ("client id is already in use") → `Peer closed connection` → a connect
  `TimeoutError`. With no retry, that one failed attempt disabled the connection permanently:
  `/account`, `/status`, `/scan`, `/positions` (all served by the scan connection, clientId 15)
  reported "IBKR account unavailable" until the next manual restart. Observed 2026-06-24 03:42 —
  clientId 15 was the prior **half-dead** scan socket, which lingered longest on Gateway's side,
  so it specifically lost the race while the healthy exec/monitor ids reconnected. Fixed:
  - `src/ibkr/connection.py`: new shared `connect_with_retry(...)` — `connectAsync` with bounded
    exponential backoff (reuses `ibkr.reconnect.max_retries` / `backoff_base_seconds`), giving
    Gateway time to release a lingering clientId. Re-raises only after all attempts fail, so the
    caller's existing degrade-and-log path is unchanged.
  - `src/notify/approval_service._run_service` (exec + scan) and `src/monitor/intraday.py`
    (monitor) now connect through it.
  - `scripts/start.py`: a `STARTUP_GRACE_SECONDS` (default 4s, `0` disables) pause before
    launching daemons so a fast restart is unlikely to collide in the first place — the
    connect-retry is the backstop.
  - Regression tests: `tests/test_connection.py::test_connect_with_retry_*`.

## Bugs fixed (2026-06-24 — half-dead socket timed out every symbol and starved the intraday loop)

- **A mid-session half-dead socket made the intraday scan grind for ~2h and blocked every
  subsequent cycle:** sibling failure to the 2026-06-23 fix, but on the *scan* connection during
  a running session. After an evening of `Error 1100/1102` flapping, the scan socket settled into
  a state where `ib.isConnected()` returned `True` and account summary still resolved (cached/quick
  path), but every option-chain request silently never ticked. The 02:00 SGT cycle then timed out
  on **every** one of the 46 symbols at `symbol_timeout_seconds` (150s each ≈ 115 min). Because
  `_intraday_scan_loop` is a single sequential task that does not return to its top until
  `run_scan` finishes, the 02:15/02:30/.../03:45 aligned marks were all swallowed — nothing fired
  and every later cycle was blocked. The pre-existing `ib_scan.isConnected()` guard passed (TCP
  handshake intact) and the per-symbol timeout "worked" but had no circuit breaker. Fixed:
  - `src/orchestrator/scan.py`: a **circuit breaker** counts consecutive chain-fetch timeouts and,
    after `market_data.max_consecutive_chain_timeouts` (default 3) in a row, aborts the run
    (`ScanResult.aborted_unhealthy = True`) instead of grinding the rest of the universe. The
    counter resets on any fetch that returns (success or a non-timeout error — the farm answered).
  - `src/ibkr/market_data.py`: `probe_market_data_health(ib)` — a fully-bounded pre-scan liveness
    check (one snapshot quote on `market_data.health_probe_symbol`, default `SPY`, within
    `health_probe_timeout_seconds`, default 15s). `isConnected()` alone can't see a half-dead farm.
  - `src/notify/approval_service._intraday_scan_loop`: runs the health probe before each cycle; on
    failure (or on a mid-scan circuit-breaker abort) it **notifies the operator on Telegram with the
    exact reason** (`_notify_scan_blocked`), forces a reconnect (`_force_scan_reconnect` →
    `ib_scan.disconnect()`, which fires `disconnectedEvent` so `AutoReconnect` rebuilds the socket),
    and skips the cycle so the loop stays free for the next mark.
  - Regression tests: `tests/test_scan_timeout.py::test_consecutive_timeouts_abort_the_scan`,
    `tests/test_market_data.py::test_probe_*`, `tests/test_notify.py::test_notify_scan_blocked_*` /
    `test_force_scan_reconnect_disconnects_and_swallows`.

## Bugs fixed (2026-06-23 — half-dead socket hung the intraday scan loop)

- **15-min intraday scan never armed after a restart during a TWS connectivity drop:** when the
  approval service was (re)started while TWS had lost its upstream link to IBKR (Error 1100), the
  exec connection's socket handshake to TWS still succeeded, so `connectAsync` returned and `ib`
  was non-`None` — but every data request to TWS timed out (a *half-dead* socket). Startup
  fill-reconciliation (`reconcile_orphan_fills` → `reconcile_external_closes`) then called
  `await ib.reqExecutionsAsync()`, which resolves only on the broker's `execDetailsEnd` event.
  That event never arrived, so the bare `await` **hung forever**, blocking the rest of
  `_run_service` — including the `asyncio.create_task(_intraday_scan_loop(...))` that arms the
  15-minute scan. Observed 2026-06-22: the service hung from 23:33 until 00:48 (≈75 min, every
  scan from 23:45–00:30 missed), unblocking only when TWS fully dropped the socket and forced
  `reqExecutionsAsync` to raise. Fixed:
  - `src/execution/reconciliation.py`: both `reqExecutionsAsync()` calls now go through
    `_req_executions_bounded()`, which wraps them in `asyncio.wait_for(..., 30s)`; a timeout is
    logged and the reconciliation pass is skipped (returns `None`) instead of hanging.
  - `src/notify/approval_service._run_service`: the scan-only background loops (intraday +
    premarket) are now created **before** the startup reconciliation, so no IBKR-touching
    recovery step can ever gate the scan loop's creation.
  - Regression test: `tests/test_notify.py::test_reconcile_orphan_fills_does_not_hang_on_dead_socket`.

## Bugs fixed (2026-06-18 — account summary reconnect leak)

- **Error 322 / account summary never populated after reconnect:** `ib_async.IB._onError`
  fires `reqAccountSummaryAsync()` on **every** connected IB object that receives Error 1102
  (connectivity restored). With two concurrent objects — exec (clientId 14) and scan
  (clientId 15) — both reacted to 1102, generating two simultaneous `reqAccountSummary`
  subscriptions. IBKR allows only one per account; the second (and any subsequent) was
  rejected with Error 322, leaving `wrapper.acctSummary` empty for the entire session.
  Fixed in `src/ibkr/connection.py`:
  - `suppress_account_summary_on_reconnect(ib)` — patches the exec IB object so its
    `_onError` handler skips 1102; the exec connection never calls `accountSummaryAsync`.
  - `debounce_account_summary_on_reconnect(ib)` — patches the scan IB object so rapid
    1100/1102 flaps don't stack concurrent resubscription requests before the first resolves.
  Both helpers are applied in `_run_service` immediately after each IB object is created.

## Bugs fixed (2026-06-18 — scan diagnostics)

- **GOOGL/IWM/MA/PLTR silently skipped by scan:** `reqSecDefOptParams` for some symbols returns
  a SMART OptionChain with an empty `expirations` set (the real listings sit on an exchange-specific
  chain). The code was selecting the SMART chain unconditionally, producing `expirations=[]`, an empty
  raw-contract list, and the misleading "No qualified option contracts" warning. Fixed: both
  `get_option_chain_quotes` and `get_option_chain_quotes_async` now require a non-empty `expirations`
  field when selecting the SMART chain, falling back to any chain that carries expirations before
  giving up. These symbols now contribute to every scan.
- **SPY/QQQ always timed out:** Both have large, fully-liquid chains where nearly all 600+ contracts
  qualify and need live quotes — pushing past the previous 90s ceiling. `symbol_timeout_seconds`
  raised to 150 to accommodate them without risking indefinite hangs on truly stuck symbols.
- **CSP rejections fully silent:** `generate_csp_candidates` returned `[]` with no log output,
  making it impossible to diagnose why no CSPs were surfaced. Added the same per-filter rejection
  counters and `WARNING` log that the CC generator already emits (no_delta / delta_range / dte /
  no_bid_ask / liquidity / no_cash / roc / yield).

## Remaining known issues (not fixed — require live validation or design decision)
- **`close:delta_missing` forced close (found in the market-picture review, spec section 14).** Two exits on 2026-10-15 came from a data gap (no delta on the quote). **Resolved 2026-12-30:** a roll target with no delta waits for data; it no longer closes the short or lets it be assigned.
- **Order idempotency (fixed, including the race — this bullet was stale):** `candidate_id` is a
  deterministic hash, so a re-scan — especially the 15-min automated loop — regenerates the
  identical candidate. Both order-creation paths (`sender._auto_queue_candidates`,
  `approval_service._process_button`) consult `storage.orders.has_active_order` and refuse to
  create a second order when one is already QUEUED/SUBMITTED/FILLED/PARTIAL for that candidate.
  Combined with covered-call sizing that nets out existing short calls
  (`generate_cc_candidates(existing_short_calls=…)`), this closes the path where the automated
  loop stacked duplicate writes into naked short calls. The concurrent-race residual this bullet
  used to describe ("two concurrent callbacks for two different approvals of the same candidate
  could still race") was **already closed** by the time this line was last edited: `db.py`'s
  `_PARTIAL_INDEXES` has carried `uq_orders_active_candidate` — a DB-level partial unique index
  on `orders(candidate_id) WHERE state IN ('queued','submitted')` — since the "Harden
  automated-mode safety" commit, and `_process_button`'s `except IntegrityError` (turning the
  race into a safe "Already processing" no-op rather than a duplicate order or a crash) has
  covered it since the same commit. `tests/test_notify.py::test_partial_index_blocks_two_working_orders`
  exercises the DB constraint directly; `test_manual_approve_skips_duplicate_when_active_order_exists`
  exercises the full two-approvals-one-candidate path. Found stale during the 2026-09-11
  known-issues review — no code change needed here, only this correction.
- **Post-reconnect fill recovery (fixed, including the "continuously" residual — this bullet
  was stale).** `execution/reconciliation.py::reconcile_orphan_fills` queries
  `ib.reqExecutionsAsync()` and recovers any SUBMITTED order whose fill event was lost during a
  disconnect — matching by broker order id, then by contract — writing the missing FillRow,
  marking the order FILLED/PARTIAL, and notifying Telegram. It is strictly additive (only
  records proven fills; never cancels or resubmits), so it cannot cause a double trade. The
  "runs only at startup" residual this bullet used to describe was **already closed** by the
  time this line was last edited: SYSTEM_REVIEW F7 (see "Addressed SYSTEM_REVIEW.md findings"
  below) wired `reconcile_orphan_fills`/`reconcile_external_closes` into step 1b of every
  intraday RTH cycle (`approval_service._intraday_scan_loop`), not just the startup call — a
  fill that lands during a mid-session reconnect is recovered within one `intraday_loop_minutes`
  interval, not only on the next restart. Found stale during the 2026-09-11 known-issues review;
  `tests/test_notify.py::test_intraday_loop_runs_periodic_fill_reconciliation_when_exec_is_connected`
  added as a regression guard on the wiring itself (the recovery logic was already covered by
  `test_reconcile_recovers_missed_fill` and friends). No code change, only this correction.
- **`next_earnings=None` bypass (reviewed 2026-09-11, kept as-is by design):** When yfinance
  cannot provide an earnings date, the earnings blackout gate is skipped. ETFs never earn;
  individual stocks without calendar data pass silently — the two cases are indistinguishable
  from `FundamentalStats.next_earnings` alone (both are `None`), so there is no cheap way to
  warn on one and not the other. Considered and deliberately not changed: an opt-in
  `events.block_when_earnings_unknown` config flag (default off) would let an operator reject
  non-ETF candidates with no resolvable earnings date, but the decision was to leave today's
  permissive behavior in place rather than ship a new, off-by-default knob nobody asked to
  turn on. The related staleness gap — a *known* earnings date going stale between scan and
  execution — is fixed; see the "Overnight stale data" entry in the 2026-09-11 "Bugs fixed"
  section above.

**Addressed SYSTEM_REVIEW.md findings (see `IMPROVEMENT_PLAN.md`):**
- **F7 (fixed):** `src/execution/reconciliation.py` runs **periodically** from the intraday loop (not
  only at startup). `reconcile_orphan_fills` recovers SELL entry fills missed during a mid-session
  reconnect; `reconcile_external_closes` records a *manual buy-to-close in TWS* as a BUY FillRow
  attributed to the original short's `candidate_id` (idempotent on IBKR `execId`), so the verdict
  ledger labels it `closed_early` rather than `expired_worthless` and EOD cashflow includes the debit.
  (Note: a *system AUTOMATED auto-close* still records its BUY fill under the synthetic `close:`
  candidate id for contract-level idempotency — its EOD cashflow is correct, but its ledger row is not
  re-attributed; this is a narrower, separate item from the manual-close gap F7 raised.)
- **F8 (fixed):** `_check_profit_takes` now derives the entry credit from `_net_entry_credit_per_share`
  — the qty-weighted average of *all* SELL fills for the contract, net of entry commission — instead of
  the last single fill.

**Deferred structural items (hygiene — see `IMPROVEMENT_PLAN.md` Phase 3):**
- The profit-take/auto-close *orchestration* (`_check_profit_takes`, `_auto_close_position`) stays in
  `approval_service` because it drives Telegram notification; the reusable *close mechanics* are already
  factored into `execution/position_manager.close_short_position`, and broker reconciliation now lives
  in `execution/reconciliation.py`.
- Sync/async market-data twins (`_batch_quotes`/`_batch_quotes_async`, etc.) are **not** consolidated:
  the sync `_batch_quotes` is the version the line-cap/cancel-discipline tests exercise, so collapsing
  it risks weakening that coverage without a live session to re-validate. Deferred deliberately.

---

## Checked on paper, and what has still only been tested with mocks

This list was D7's. It was read against the paper account's own orders, fills and logs on 2026-12-30 (the five D7 answers
are in `docs/archive/live-validation-2026-08.md`). None of it has been seen on a live account.

**Seen working on the paper account:**

| Behaviour | Evidence (2026-09-30 to 2026-12-29) |
|---|---|
| Approve, fill, confirm, with the send-time gate and the put-budget sizing | 77 of 132 entries sent filled, 6 in part; 14 more were stopped before sending |
| Reprice amends one order | AAPL and HOOD orders stepped and filled under one broker id. One counter-case: HIMS, 2026-10-23, "Duplicate order id" |
| Roll combo sign and two-leg fill | 12 rolls filled, each at the credit its limit asked for or better |
| Loss exits without a tap | 13 filled, 16 cancelled tries |
| Profit-take closes without a tap | 37 filled, 5 cancelled tries |
| Circuit breakers engage the kill switch, `/resume` clears it | Tripped and resumed in October and November |
| Autonomy ladder | At `full` in paper |
| `AutoReconnect`, watch mode included | `IBKR reconnected` logged 11 to 12 times by each of the three connections |
| IBKR greeks before Yahoo's | IBKR greeks on 220 of 284 orders. Yahoo still enriches some quotes in most scans (2,175 log lines) |
| A slow symbol is skipped and the scan goes on | Seen, but a hung Gateway (2026-12-24) needed a restart; the automatic restart built for that has not fired yet |
| The market picture, the ladder, Claude's cut and the roll redesign | Running since October; the post-restart review above has the figures |

**Still only tested with mocks. Watch the first one of each:**

- **The stock order path** (`stock_orders.py`): no trim, de-lever, `/buy`, `/sell` or LES order has been sent. Check that it
  qualifies, fills on a fresh quote, and that its `repair:` / `manual:` / `les:` ref reaches the ledger.
- **The hedge orders** (`hedge/executor.py`): no bridge or HP order has been sent. Check the sign of a vertical, XND's tick size and
  the QQQ lapse instruction.
- **A capital release** (the value book closing a put to fund a buy), the **X1 close button** and a **value card tapped in Telegram**.
- **The 15% escalation and the unintended-position alarm:** nothing has tripped them.
- **A loss exit that fills only in part:** the message must not read as a completed stop.

---

## Live cutover gate

Do not flip `LIVE_TRADING=true` until **≥ 10–20 successful paper cycles** have filled and confirmed
back to Telegram. The full checklist is in `SETUP.md` §11. The three-layer guard
(`LIVE_TRADING=true` + live port + per-order `[CONFIRM LIVE]` second tap) and the loud startup banner
must both be verified on the first live run with a single small position.

**D7 gated this and is answered** (`docs/archive/live-validation-2026-08.md`, 2026-12-30). Its Question 4 hard stop is cleared: IBKR greeks arrive on this
subscription (220 of 284 orders). `require_ibkr_greeks_when_live: true` would still have refused the other 64, so read the first live
scan's share.
**Autonomy at cutover — reconciling "should be at `manual`" with Task 12's paper-on-`full` run:**
the ladder's promotion gate normally refuses to move past `manual` until the fill evidence
exists — **unless** `automation.paper_skip_promotion_gate` (Task 12) is bypassing it, which this
deployment deliberately does in paper mode so the account can be observed running genuinely
autonomous end-to-end cycles before cutover. That means the account will, by design, be sitting
at `whitelist`/`full` for some of the paper-validation period, not `manual` throughout — the
older "should be at manual" framing predates Task 12 and described a paper run with no bypass.
What must still be true **at the moment of cutover** is narrower and mandatory:

1. **Run `./ibkr autonomy manual` before setting `LIVE_TRADING=true`.** This is the primary step
   — demote deliberately, don't rely on a backstop to do it for you.
2. **Set `automation.paper_skip_promotion_gate: false`** in `config/settings.yaml` (see below).
3. **Re-confirm `monitor.roll_execution_enabled`.** Turned on for paper on 2026-10-01; leave it on for live only once at least one approved paper roll has filled with the right net credit/debit (met: 12 have).
4. **Review `scripts/sizing_report.py` output before going live** — including the leveraged-ETF
   ceiling, floor lots and Claude's overrides — and decide `claude_cut.apply_live`. Claude's size cut
   (reduce-only, spec section 9) is applied in paper and **record-only in live** (`apply_live: false`
   in `config/risk_limits.yaml`) until you have read that record and switched it on.

**`automation.paper_skip_promotion_gate` must be `false`.** Task 12 added a paper-only override
that lets `promotion_blockers` skip the fill-count evidence above; `config/settings.yaml` ships
it `true` for this paper deployment precisely so the paper account can run on `full` and be
observed end-to-end before live cutover, not as a value that should ever reach a live run.
`promotion_blockers` itself refuses to honor the flag whenever `Config.is_live` is `True` (it
logs a warning and falls through to the real evidence check instead) — but that guard only ever
fires at **promotion time**, when a `/autonomy <level>`/`set_autonomy` request is actually made.
Set this back to `false` in `config/settings.yaml` before flipping `LIVE_TRADING=true`, the same
way every other paper-only override in this checklist gets reset — do not rely on guard 2 below
in place of doing this.

**Two independent guards, not one — corrected wording (fix round 1, 2026-09-30):** an earlier
version of this section claimed the bypass was "structurally impossible on a live account," which
overclaimed. `promotion_blockers` only runs when a promotion is *requested*; the stored autonomy
rung itself lives in `system_settings`, in the same `data/income_system.db` file, for both paper
and live processes — there is exactly one stored value. A rung reached on paper via the bypass
(or via any earlier valid promotion) would, before this fix, carry straight into a live process
with zero re-validation the moment `LIVE_TRADING=true` was set, if step 1 above was skipped.
Closed by a second, startup-time guard: `system_settings.enforce_live_autonomy_evidence()`, called
once at the top of `approval_service._run_service` — the process that acts on the rung to
auto-queue orders — before either the intraday scan loop or the order-poll loop can run. On a
live process, if the *currently stored* rung is above `manual`, it re-checks that rung against the
real fill/fill-rate/close evidence (never the paper bypass) and demotes to `manual`, persistently,
if the evidence doesn't hold — logging a WARNING with the unmet criteria and sending a best-effort
Telegram notice (`format_autonomy_demotion`). This is the backstop, not the plan: step 1 above
(demote by hand before cutover) is still the operator's job; the startup check exists so a missed
step 1 does not silently run `full` live with no evidence.

**Corrected again (final review I1, 2026-09-30):** as first shipped, this backstop was *not* fail
safe. `_evidence_blockers` counted every `FillRow`/`OrderRow` regardless of their `is_live` column,
so after a paper `full` run with >=20 paper fills, >=60% paper fill rate and one paper close, the
live startup check passed on **paper** evidence and `full` carried into live anyway. The counts are
now filtered to `is_live == Config.is_live` (`system_settings._evidence_counts`, shared by the
promotion path, the startup backstop and the `/autonomy` progress display), so a live rung needs
live fills; and both entry-order writers (`sender._auto_queue_candidates`,
`approval_service._process_button`) now stamp `OrderRow.is_live` — before this they left it at the
column default `False`, so live entry attempts would have been counted as paper ones. It remains a
backstop that only fires at `approval_service` startup — step 1 is still the plan.

---

## Built (2026-12-23 — week review fixes, Section F: universe docs and LABU in the Leveraged Entry Signal)

- **Universe docs (Task 30, W-11).** The nine names of the 2026-12-22 speculative-name purge (HIMS, ASTS, SOFI, RGTI,
  NBIS, BE, RKLB, MARA, TSLL) are in `config/universe_archive.yaml` (26 -> 35 entries, each with its reason), and
  `docs/archive/UNIVERSE_RESEARCH.md` carries an "Archived — 2026-12-22" section in place of their research entries (it
  also notes AAPL and MSFT promoted to `actively_wheeling`). `config/examples/universe.yaml` gets a header comment only
  (R-23: the example is a test fixture; the private `config/universe.yaml` is the live universe); its membership is
  unchanged. The `_NAME_PROSE` edit in `strategist.py` is not here: it changes the reviewer's prompt hash, so it moves
  into the Mastermind release (W-15).
- **LABU in the Leveraged Entry Signal (Task 31, W-12; paper only, behind the `leveraged_entry` switch, which still ships
  `record`; no switch changed).** `regime.leveraged_entry.governing` gains `LABU: XBI` in the example and a new
  `pullback_only` key (`LesCfg.pullback_only`, default `[]`, example `[LABU]`; a name that is not a `governing` key is a
  config error). `les_indexes(cfg)` and `washout_applies(etf, cfg)` are new in `src/analytics/leveraged_entry.py`;
  `record_breadth_and_les` computes XBI's signal with the washout leg off and no breadth (trend and pullback only: tier
  3.0 or 0.0, a trend break still sells), the EOD LES line lists every governing index (QQQ, SOXX, XBI), and the EOD price
  append and `scripts/backfill_prices.py` take every governing index (XBI joins the reference symbols, not the universe).
  `envelope.governing` is **not** changed (see the concern in the Progress log: adding LABU there would change the
  shock measure of a held LABU, and `tests/test_shock_inputs.py` pins the envelope block to its defaults). Operator
  steps after the merge: add the two keys to the private `risk_limits.yaml`, then
  `python -m scripts.backfill_prices --refetch XBI`. Until XBI has 201 bars it has no signal and LABU is never bought.

---

## Built (2026-12-23 — week review fixes, Section G: value extra names)

- **`value.universe.extra_names` (Task 32, W-13).** A list in `config/value.yaml` (example: `[]`) of tickers the operator
  adds by hand to the value book's TRADING universe. The config upper-cases, de-duplicates (order kept) and drops blanks;
  `build_value_universe` normalises each (`BRK.B` -> `BRK-B`), maps share classes to their primary (`GOOG` -> `GOOGL`) and a
  name already in the universe adds nothing. The research sweep inherits it. An extra name is scored by every Python gate
  exactly as any trading name. Only `rules:` is hashed, so there is no `ruleset_version` bump
  (`test_the_ruleset_hash_is_unchanged_by_extra_names`). `value.book.enabled` still ships `false`. No CLAUDE.md change:
  the value fence's allowed imports are unchanged.
