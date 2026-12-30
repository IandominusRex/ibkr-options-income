"""Centralized configuration: loads YAML config files + .env secrets.

Usage:
    from src.common.config import get_config
    cfg = get_config()
    cfg.ibkr.host
    cfg.risk.portfolio["max_risk_units_per_ticker_pct"]
    cfg.secrets.telegram_bot_token
"""

from __future__ import annotations

import functools
import logging
import os
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.common.schemas import MarketRegime

# Project root = two levels up from this file (src/common/config.py -> root).
ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
EXAMPLES_DIRNAME = "examples"  # config/examples/<name>.yaml: the committed templates

# The operator's own tuning (accounts, limits, weights, universe) lives in these files, which are
# git-ignored; the repo ships a template of each under ``config/examples/`` (same file name). A
# missing private file falls back to its example (loudly), and ``IBKR_CONFIG_USE_EXAMPLES=1`` forces the examples (the test
# suite sets it, so tests never depend on one operator's settings).
PRIVATE_CONFIG_FILES = (
    "settings.yaml",
    "risk_limits.yaml",
    "scoring_weights.yaml",
    "universe.yaml",
    "spreads.yaml",
    "news.yaml",
    "value.yaml",
)
USE_EXAMPLES_ENV = "IBKR_CONFIG_USE_EXAMPLES"

log = logging.getLogger(__name__)


class Secrets(BaseSettings):
    """Secrets sourced from .env / environment. Never logged, never committed."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ibkr_account: str = Field(default="", alias="IBKR_ACCOUNT")
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", alias="TELEGRAM_CHAT_ID")
    telegram_thread_scan: str = Field(default="2", alias="TELEGRAM_THREAD_SCAN")
    telegram_thread_csp: str = Field(default="52", alias="TELEGRAM_THREAD_CSP")
    telegram_thread_cc: str = Field(default="54", alias="TELEGRAM_THREAD_CC")
    telegram_thread_buy: str = Field(default="56", alias="TELEGRAM_THREAD_BUY")
    telegram_thread_account: str = Field(default="58", alias="TELEGRAM_THREAD_ACCOUNT")
    live_trading: bool = Field(default=False, alias="LIVE_TRADING")
    reddit_client_id: str = Field(default="", alias="REDDIT_CLIENT_ID")
    reddit_client_secret: str = Field(default="", alias="REDDIT_CLIENT_SECRET")
    reddit_user_agent: str = Field(default="ibkr-options-scanner/1.0", alias="REDDIT_USER_AGENT")
    web_api_token: str = Field(default="", alias="WEB_API_TOKEN")
    sec_contact_email: str = Field(default="", alias="SEC_CONTACT_EMAIL")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    # Trade ledger (docs/superpowers/specs/2026-10-04-trade-ledger-design.md §5.2, §7).
    ibkr_flex_token: str = Field(default="", alias="IBKR_FLEX_TOKEN")
    ibkr_flex_query_id: str = Field(default="", alias="IBKR_FLEX_QUERY_ID")
    google_sheets_credentials_path: str = Field(default="", alias="GOOGLE_SHEETS_CREDENTIALS_PATH")
    ledger_sheet_id: str = Field(default="", alias="LEDGER_SHEET_ID")
    # Daily credit spreads (docs/superpowers/plans/2026-10-07-daily-credit-spreads.md).
    telegram_thread_spreads: str = Field(default="", alias="TELEGRAM_THREAD_SPREADS")
    # News thread (docs/superpowers/specs/2026-10-09-news-thread-design.md).
    telegram_thread_news: str = Field(default="", alias="TELEGRAM_THREAD_NEWS")
    # The value book's thread (docs/superpowers/specs/2026-10-28-value-swing-book-design.md §9.7).
    telegram_thread_value: str = Field(default="", alias="TELEGRAM_THREAD_VALUE")
    finnhub_api_key: str = Field(default="", alias="FINNHUB_API_KEY")
    # The weekly community ticker scan (src/community/). Its Reddit source reuses
    # REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET above; empty = that source is skipped.
    telegram_thread_community: str = Field(default="", alias="TELEGRAM_THREAD_COMMUNITY")
    bluesky_handle: str = Field(default="", alias="BLUESKY_HANDLE")
    bluesky_app_password: str = Field(default="", alias="BLUESKY_APP_PASSWORD")


class ReconnectCfg(BaseModel):
    max_retries: int = 5
    backoff_base_seconds: float = 2.0


class IBKRCfg(BaseModel):
    host: str = "127.0.0.1"
    paper_port: int = 7497
    live_port: int = 7496
    # One clientId per process (CLAUDE.md): engine, monitor, backfill, exec, scan, spreads (30),
    # value (31), hedge (32, risk-envelope Task 35), healthcheck. Refused at load if two share one.
    client_ids: dict[str, int] = Field(default_factory=dict)
    market_data_type: int = 1
    connect_timeout_seconds: float = 15.0
    reconnect: ReconnectCfg = Field(default_factory=ReconnectCfg)

    @field_validator("client_ids")
    @classmethod
    def _unique_client_ids(cls, v: dict[str, int]) -> dict[str, int]:
        seen: dict[int, str] = {}
        for name, cid in v.items():
            if cid in seen:
                raise ValueError(
                    f"ibkr.client_ids.{name} and ibkr.client_ids.{seen[cid]} share clientId {cid}: "
                    "every process needs its own"
                )
            seen[cid] = name
        return v


class ProfitTakeTier(BaseModel):
    """One row of ``scheduler.profit_take_schedule``: a profit-take % for a strategy and an
    entry-DTE range. A short matches when its strategy agrees (or the row says ``any``) and
    its DTE on the day it was sold is ``<= max_entry_dte``."""

    strategy: Literal["any", "cash_secured_put", "covered_call"] = "any"
    max_entry_dte: int = Field(ge=0)
    pct: float = Field(gt=0, lt=100)


class SchedulerCfg(BaseModel):
    timezone: str = "America/New_York"
    eod_report: str = "16:15"
    intraday_poll_seconds: int = 60
    intraday_loop_minutes: int = 15  # how often the intraday scan+profit-take loop fires
    profit_take_pct: float = 50.0  # close a short position once this % of premium is captured
    # Optional DTE-keyed overrides of profit_take_pct; first matching row wins, no match (or an
    # unknown entry DTE) falls back to profit_take_pct. Empty = the flat profit_take_pct.
    profit_take_schedule: list[ProfitTakeTier] = Field(default_factory=list)
    entry_cutoff: str = "15:00"  # no new entries surfaced/queued after this ET time
    # Hard ceiling on a single EOD run (scripts.run_eod), enforced by the scripts.start
    # supervisor loop, not by run_eod itself. A hung run (IBKR account-summary/IV requests
    # never returning) used to block every later EOD indefinitely — the launcher only spawned
    # a new one once eod_proc.poll() was not None (2026-09-29 incident: one run was still
    # alive >11h after it started). Past this many minutes the launcher SIGTERMs, then
    # SIGKILLs after STOP_GRACE_SECONDS, and a new run may be scheduled the next trading day.
    eod_timeout_minutes: int = 60
    # Ceiling (minutes) on one step of the intraday cycle (audit O4-F05, ruling R-5). A read-only
    # step (hedge quote capture, fill reconciliation, the position audit, the data-farm probe) past
    # it is cancelled and the cycle goes on; a step that may have an order in flight (profit-take,
    # loss exit, the breaker check, capital release, the hedge, HP, LES, the Mastermind triggers)
    # is never cancelled, only alerted once.
    intraday_step_timeout_minutes: int = Field(default=12, ge=1)

    @field_validator("eod_report", "entry_cutoff")
    @classmethod
    def _valid_hhmm(cls, v: str) -> str:
        """Fail loud at config load on a malformed HH:MM time.

        Without this, a typo like ``entry_cutoff: "3pm"`` raises ValueError deep inside
        the intraday loop's ``is_new_entry_window`` call and silently kills the task
        (SYSTEM_REVIEW F3). Catching it here turns a silent runtime death into a clear
        startup error.
        """
        parts = v.split(":")
        if len(parts) != 2:
            raise ValueError(f"time must be 'HH:MM', got {v!r}")
        try:
            h, m = int(parts[0]), int(parts[1])
        except ValueError as exc:
            raise ValueError(f"time must be 'HH:MM' with integer fields, got {v!r}") from exc
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError(f"time out of range (00:00–23:59), got {v!r}")
        return v


class MarketDataCfg(BaseModel):
    max_concurrent_lines: int = 90
    chain_batch_size: int = 40
    request_throttle_seconds: float = 0.25
    quote_sleep_seconds: float = 2.0  # wait after reqMktData(snapshot=True)
    # Per-batch ceiling on the option-chain quote wait (event-driven: a batch returns as soon as
    # every line has bid/ask + OI). Was a hard-coded 2s until 2026-10-09, when a live probe on
    # real-time data showed a 30-line batch's quotes landing at ~2.5-3s (6/30 by 2s, 30/30 by
    # 3s) — so ~94% of quotes were cancelled empty and rejected as `illiquid_no_quote`. 8s, not
    # 4s: ib_async sends at most 45 requests/s, so a later batch's 40 cancels + 40 new requests
    # push its last ticks to 4-6.4s (AMD live: 153/363 quoted at 4s, 363/363 at 8s+).
    chain_quote_ceiling_seconds: float = 8.0
    # A batch whose quotes have stopped arriving for this long (with at least one in) returns:
    # the rest are strikes with no market, and waiting out the ceiling on every such batch would
    # cost the whole ceiling per batch on illiquid symbols.
    chain_quote_settle_seconds: float = 2.5
    # Once every line in a batch has a bid/ask, wait at most this much longer for the remaining
    # open-interest ticks (tick 101). Some OI ticks never arrive (4/30 in the same probe), and
    # without this every batch would burn the full ceiling waiting for them.
    chain_oi_grace_seconds: float = 0.75
    # N6 — strike band. The chain is scanned across strikes within ±band of spot. A fixed 15%
    # band excludes the ~0.25-delta strike on high-IV names (at IV≈100%/30DTE it sits 20–30%
    # OTM), so SOXL/LABU/TSLL/MARA etc. never produced candidates. The band now scales with the
    # symbol's stored IV: band = max(strike_band_pct, strike_band_iv_mult · IV · √(DTE/365)).
    strike_band_pct: float = 0.15  # floor / fallback when IV is unknown
    strike_band_iv_mult: float = 1.5  # ≈1.5σ at the longest in-scope expiry
    # S8 — ceiling on the *IV-scaled* band. At IV≈0.8/45DTE the formula returns ±42%, which on a
    # high-IV ETF explodes the qualified-strike count → many more 40-contract batches → more fixed
    # per-batch waits. Cap the auto-computed band here (an explicit `universe.yaml → strike_bands`
    # per-symbol override is a deliberate choice and is NOT clamped).
    strike_band_max_pct: float = 0.40

    # Hard ceiling on the number of strikes kept per symbol after band-filtering. A high-IV name
    # at a wide band with dense ($2.50) strike spacing can yield 120+ in-band strikes; the full
    # cartesian (strikes × expirations × 2 rights) then becomes a several-hundred-contract
    # qualifyContractsAsync burst. Many (expiration, strike) combos don't exist for weekly
    # expirations, so that burst floods IBKR with reqContractDetails — tripping a pacing lockout
    # that wedges the session (this is exactly what hung the 2026-06-22 scan on SMH: 128 strikes
    # × 3 exp × 2 = 768 contracts). Keep only the N strikes nearest spot — that always covers the
    # in-scope deltas. 0 disables the cap.
    max_strikes_per_symbol: int = 80

    # Per-chunk timeout for chunked option-contract qualification. qualifyContractsAsync is
    # issued in `chain_batch_size` chunks paced by `request_throttle_seconds`; each chunk is
    # bounded by this so a chunk that never resolves (non-existent contracts, pacing) returns
    # whatever qualified instead of hanging the whole symbol and being killed mid-flight by the
    # outer symbol_timeout (the cancellation is what wedged the ib_async session on 2026-06-22).
    qualify_timeout_seconds: float = 20.0

    # Contract lookup cache (2026-10-10, docs/superpowers/plans/2026-10-10-contract-cache.md).
    # Every IBKR process records each option contract's conId — or "IBKR has no such contract" —
    # in one shared SQLite file and asks IBKR only for contracts it hasn't seen today. Prices are
    # never cached; only identity, which can't change before expiry.
    contract_cache_enabled: bool = True
    contract_cache_db_url: str = "sqlite:///data/contracts.db"
    # Every process qualifies contracts one chunk at a time through one shared file lock, so the
    # spreads GEX build and the wheel scan interleave chunks instead of timing each other out.
    # A chunk's qualify_timeout_seconds starts AFTER the lock is acquired. Waiting longer than
    # this proceeds unlocked (logged) — the lock can slow a scan, never stop it.
    qualify_lock_wait_seconds: float = 30.0

    # Hard ceiling on a single symbol's option-chain fetch during /scan. Without this, a
    # qualifyContractsAsync/reqMktData call that never gets a response (IBKR pacing
    # violation, competing-session lockout, or a hung TWS) stalls the whole scan
    # indefinitely — the orchestrator never reaches the next symbol or the Telegram send
    # step. On timeout the symbol is skipped (quotes=[]) and the scan continues.
    symbol_timeout_seconds: float = 90.0

    # Last-resort fallback for the spot price (only reached when the reqMktData snapshot
    # has neither a live tick nor a previous close — both NaN). ib_async's
    # reqHistoricalData defaults to a 60s timeout, which on a weekend/no-subscription
    # session was the dominant cost of /scan (~60s × every symbol). Bound it tightly here
    # since by this point we're just hoping for a cached daily bar, not a live quote.
    spot_history_timeout_seconds: float = 10.0

    # Half-dead-socket guards. When TWS loses its upstream link to IBKR (Error 1100) the
    # exec-socket handshake stays up, so ib.isConnected() returns True and cached calls
    # (account summary) still resolve — but every data-farm request silently never ticks.
    # A scan that trusts isConnected() then grinds the whole universe at
    # symbol_timeout_seconds each (~115 min for 46 symbols), monopolising the single
    # intraday loop so every later 15-min cycle is starved (observed 2026-06-24 02:00 SGT).
    #
    # health_probe_*: before each intraday scan, one snapshot quote on health_probe_symbol
    #   must return a usable tick/close within health_probe_timeout_seconds; if not, the
    #   cycle is skipped and a forced reconnect is triggered (drops the half-dead socket so
    #   AutoReconnect rebuilds it). The probe also classifies the failure from the IBKR
    #   error codes observed during its window (2026-09-09): 1100 lost-farm, 10197
    #   competing live session (reconnect won't fix — close the other login), 354/10089-91
    #   no subscription, 1101/1102 flap, or generic. That diagnosis reaches the operator
    #   messages only, never any gating.
    # max_consecutive_chain_timeouts: mid-scan circuit breaker — this many symbols timing
    #   out back-to-back aborts the run (ScanResult.aborted_unhealthy) instead of plowing
    #   through the rest. 0 disables the breaker.
    health_probe_symbol: str = "SPY"
    health_probe_timeout_seconds: float = 15.0
    max_consecutive_chain_timeouts: int = 3
    # A failed chain fetch is not a scan: it is retried next cycle, at most this many times a
    # name an ET day (src/orchestrator/scan_retries.py).
    max_fetch_retries_per_day: int = 3

    # S1 — intraday materiality gate. The 15-min loop re-runs the same scan body ~26×/session;
    # re-fetching the full universe chain (80% of wall-clock) every cycle is wasteful when only
    # held positions and materially-moved would_own names can change a decision. A would_own
    # name is re-fetched intraday only once its live spot drifts ≥ this fraction from the spot at
    # its last fetch; held names and names that cleared the score floor last cycle always fetch.
    # Manual /scan and the first-cycle forced full sweep fetch actively_wheeling ∪ held names
    # unconditionally; dip_watch names get seed-only unless they gapped ≥3% overnight (2026-08-28).
    intraday_rescan_move_pct: float = 0.005  # 0.5%
    # Safety net: force a full intraday sweep of `actively_wheeling` ∪ held names when a symbol
    # hasn't been refreshed in this many minutes, so a quiet-but-drifting name can't go stale
    # indefinitely. Checked PER SYMBOL (2026-08-27), not "the whole core sweeps together the
    # moment the single stalest one goes over the line" — that old rule let one quiet name (e.g.
    # GLD on a slow week) drag every other actively_wheeling name into a synchronized burst each
    # time. Per-symbol staleness means each name's clock runs from its own last fetch, so
    # frequently-moving and rarely-moving names desynchronize naturally — refreshes spread out
    # over time with no explicit batch/rotation schedule needed. 0 disables the periodic sweep
    # entirely (gate purely by move/held/cleared). Overridden to 120 in settings.yaml; this
    # default only matters if that key is ever removed. `dip_pull_in_pct` names are event-
    # triggered only and deliberately excluded from this timer (see below).
    force_full_scan_minutes: float = 120.0
    # Held stock positions used to be unconditionally material every intraday cycle (a CC
    # candidate refresh on every held name, every 15 min, regardless of movement) — the single
    # biggest fixed IBKR chain-fetch cost in the loop. Now gated: re-fetched intraday only once
    # the live spot has *risen* ≥ this fraction from the spot at its last fetch — directional
    # (2026-08-27), since a new CC candidate needs room to sell an OTM strike, which a drop
    # doesn't create; existing-position risk (delta drift, assignment, rolls) is handled
    # continuously by the separate event-driven monitor, not this gate. A dropping held name is
    # still caught within `force_full_scan_minutes`. A brand-new position with no baseline yet is
    # always fetched once.
    held_position_move_pct: float = 0.02  # 2%
    # `would_own` names outside `actively_wheeling` (universe.yaml) are not scanned every cycle
    # at all — they're an opportunistic CSP allowlist, not the core rotation. They're pulled
    # into a cycle's scan only when the live spot has *dropped* at least this fraction from the
    # spot at its last fetch (a rally is never a CSP entry signal, so this check is directional,
    # unlike `intraday_rescan_move_pct`). Excluded from `force_full_scan_minutes`. At startup /
    # manual /scan, the same threshold is checked bidirectionally against the persisted baseline
    # — a gap in either direction ≥3% is a legitimate CSP setup at the open; a quiet overnight
    # name gets seed-only (yfinance baseline, no chain fetch) — 2026-08-28.
    dip_pull_in_pct: float = 0.03  # 3%
    # Per-cycle wall-clock ceiling on option-chain fetching in the intraday loop (2026-08-28).
    # 0 disables it. The gate keeps a normal cycle tiny (measured: median 1 material symbol,
    # mean 3.8 over 125 real cycles), but its filtering power collapses when correlation goes to
    # 1: a broad -3% day makes every would_own name material at once, and at a measured ~37s
    # mean per fetch that is a ~28-minute sweep inside a 15-minute cycle. An overrun doesn't just
    # run long — it sets `scan_running`, so the NEXT cycle's scan is skipped entirely (profit-take
    # and loss-exit checks still run; they precede the scan in the loop). The budget converts one
    # oversized burst into consecutive full-speed cycles that each finish on time, with the
    # remainder carried forward via `ScanResult.unreached_symbols` -> next cycle's
    # `must_include_symbols`. Sized as: cycle (900s) - per-cycle fixed overhead (~120s of
    # analytics+sentiment for EVERY symbol material or not, scoring, review, Telegram) - one
    # worst-case symbol's `symbol_timeout_seconds` (150s) of overshoot, since the budget can only
    # be checked between symbols. Never applies to a manual /scan (intraday=False), which is
    # operator-initiated and expected to sweep in full. Re-derived 2026-09-30 (final review I2)
    # against the bounded review: 350 + 165 (in-flight symbol) + 45 (other fixed work) + 300
    # (review deadline + floor) = 860s < 900s — full arithmetic in config/settings.yaml.
    chain_fetch_budget_seconds: float = 350.0

    # P3-P4 M1 — minimum minutes between automatic portfolio snapshots written by the
    # intraday monitor. A `refresh` command ignores this: an operator asking for a
    # fetch gets one. The gate reads `portfolio_snapshots`' newest captured_at from the
    # DB, so a monitor restart cannot burst snapshots.
    portfolio_snapshot_interval_minutes: int = 15

    # Reference symbols (risk-envelope Task 9, 2026-11-14): read by the EOD run and nothing else,
    # never part of the universe. SPY left the universe for the spreads book and its stored IV
    # stopped on 2026-10-05 (`Config._spreads_isolated` forbids it there); the IV sanity check
    # (Task 10) and the leveraged entry signal read ^VIX/^VXN closes from `price_history`.
    # `reference_iv_symbols` join the EOD daily-IV capture, `reference_price_symbols` the daily
    # price append (and `scripts/backfill_prices.py`).
    reference_iv_symbols: list[str] = Field(default_factory=lambda: ["SPY"])
    reference_price_symbols: list[str] = Field(default_factory=lambda: ["SPY", "^VIX", "^VXN"])

    # R4 (week review 2026-12-22): the order in which equal-priority names go in a budgeted
    # intraday cycle. It only breaks ties inside `scan.py::_fetch_priority`'s own ranking (a
    # retry, a name that cleared the floor and a bigger mover still come first), so the budget
    # still only demotes. Absent or empty = today's alphabetical order; a name not on the list
    # goes after the listed ones, alphabetically. A value that is not a list of names reads as
    # empty (the feature is off; it never raises into the scan).
    scan_priority: list[str] = Field(default_factory=list)

    @field_validator("scan_priority", mode="before")
    @classmethod
    def _scan_priority_upper(cls, v: object) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list | tuple) or not all(isinstance(x, str) for x in v):
            return []
        return [x.strip().upper() for x in v if x.strip()]

    @model_validator(mode="after")
    def _enforce_line_budget(self) -> MarketDataCfg:
        """`max_concurrent_lines` is the account's ~100-line market-data cap. A single chain
        batch holds `chain_batch_size` simultaneous lines, so the batch must not exceed the cap
        (N15: previously this key was read by nothing — fail loud at config load instead)."""
        if 0 < self.chain_fetch_budget_seconds < self.symbol_timeout_seconds:
            raise ValueError(
                f"market_data.chain_fetch_budget_seconds ({self.chain_fetch_budget_seconds}) is "
                f"below symbol_timeout_seconds ({self.symbol_timeout_seconds}) — the budget must "
                "leave room for at least one worst-case symbol, or a slow first symbol would "
                "consume the whole cycle and starve every later one. Use 0 to disable it."
            )
        if self.chain_batch_size > self.max_concurrent_lines:
            raise ValueError(
                f"market_data.chain_batch_size ({self.chain_batch_size}) exceeds "
                f"max_concurrent_lines ({self.max_concurrent_lines}) — a batch can't request "
                "more simultaneous market-data lines than the account cap."
            )
        if self.strike_band_max_pct < self.strike_band_pct:
            raise ValueError(
                f"market_data.strike_band_max_pct ({self.strike_band_max_pct}) is below the "
                f"floor strike_band_pct ({self.strike_band_pct}) — the IV-scaled band cap can't "
                "be tighter than its floor."
            )
        return self


class ClaudeFactsCfg(BaseModel):
    """The read-only fact layer in the review and roll prompts (Mastermind B1, spec §8)."""

    enabled: bool = True  # false = the prompts as before B1 (no fact blocks)
    # The monitor records each short's live mark at most this often (RTH only).
    roll_mark_minutes: int = Field(default=5, ge=1)
    # The most the fact blocks add to one candidate review / one roll review (characters / 4).
    review_max_tokens: int = Field(default=3000, ge=0)
    roll_max_tokens: int = Field(default=2000, ge=0)


class ClaudeRungsCfg(BaseModel):
    """Claude's rungs (Mastermind B1 Task 23): which levers may apply in live, and the tail rule."""

    apply_live: list[str] = Field(default_factory=list)  # lever names; "cut" reads claude_cut
    tail_demotion_usd: float = 2500.0  # one applied decision losing more than this vs baseline


class ClaudeCfg(BaseModel):
    cli_command: str = "claude"
    timeout_seconds: float = 180.0
    max_retries: int = 1
    output_format: str = "json"
    enabled: bool = True
    # C11 — inject a per-candidate on-demand backtest (compact) into the strategist prompt so the
    # reasoning layer sees how the exact strike/DTE/delta behaved historically. OFF by default: it
    # adds a yfinance fetch per candidate at prompt-build time. Enrichment only (verdict/ranking).
    backtest_in_prompt: bool = False
    # N3 — headless-subprocess hardening. The CLI runs unattended ~26+×/day on the trading
    # machine; the fence isolates Claude's *output* from execution, but the subprocess itself
    # must be unable to use tools or touch the filesystem. These flags constrain it.
    max_turns: int = 1  # single agentic turn — no tool-use loops (0 = don't pass the flag)
    model: str = ""  # pin a model id (e.g. "claude-sonnet-4-6"); empty = CLI default
    # --effort for the CLI call (low|medium|high|xhigh|max); empty = CLI default, no flag. Bounds
    # thinking tokens — ~60% of a Sonnet 4.6 review's output when measured 2026-10-09.
    effort: Literal["", "low", "medium", "high", "xhigh", "max"] = ""
    # Space-separated tool denylist passed to --disallowedTools. Empty = don't pass the flag.
    disallowed_tools: str = "Bash Edit Write Read Glob Grep WebFetch WebSearch NotebookEdit Task"

    # --- Headless call weight (2026-10-15) ---
    # Run from the repo with everything loaded, a `claude -p` call carried ~40K tokens of ambient
    # Claude Code context (skills, CLAUDE.md, MCP tools, hooks, tool definitions) around prompts
    # of 0.3K-10K. `slim_context` strips it (cli.build_cmd): measured on CLI 2.1.295, a trivial
    # call went 37.7K -> 0.6K tokens, and replayed roll/news/scan prompts parsed identically.
    # False restores the old command and runs from the repo cwd - the kill switch if a CLI update
    # changes what these flags mean. See STATUS.md "Headless call weight".
    slim_context: bool = True
    # Where headless calls run. MUST be outside the repo: claude walks up from its cwd and would
    # load this repo's CLAUDE.md (and its auto-memory) into every call. Must be absolute (or ~).
    workdir: str = "~/.cache/ibkr-claude"
    # Model per call kind; "" = `model` above. Every kind follows `model` (Sonnet) by default.
    # Haiku was audited 2026-10-15 (blinded Opus audit, 8 scan reviews + 18 news cards, STATUS.md
    # "headless call weight") and NOT adopted: on scan reviews it omitted the action-level / downtrend
    # warnings and existing same-ticker exposure in 8 of 8 outputs and once quoted collateral 5x too
    # low; on news it reversed the VIX/VIX3M term structure in 2 of 18. It saves ~$1/week on top of
    # the slim call and uses the same tokens, so the setting stays for you to try, not on.
    review_model: str = ""
    roll_model: str = ""
    eod_model: str = ""
    # An LLM paragraph on the button-less roll / assignment-risk INFO alerts (delta drift, loss
    # multiple, DTE, ...). Off: those alerts are deterministic facts, the decision card (which
    # does get a review) is the actionable one, and a strike breach used to fire both - two calls
    # in the same minute for one event.
    review_info_alerts: bool = False
    # The 15-min scan reuses a prior Claude review when the top candidates' (coarsened) signals
    # are unchanged. A reused review is never older than this many minutes; 0 disables reuse.
    review_reuse_minutes: int = 120

    @field_validator("workdir")
    @classmethod
    def _workdir_outside_repo(cls, v: str) -> str:
        p = Path(v).expanduser()
        if not p.is_absolute():
            raise ValueError("claude.workdir must be absolute or start with ~")
        if p.resolve() == ROOT or ROOT in p.resolve().parents:
            raise ValueError(
                "claude.workdir must be outside the repo: claude would load the repo's CLAUDE.md"
            )
        return v

    @field_validator("review_reuse_minutes")
    @classmethod
    def _reuse_non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("claude.review_reuse_minutes must be >= 0")
        return v

    def model_for(self, kind: Literal["review", "roll", "eod"]) -> str:
        """The model for a call kind: its own override, else the shared ``model``."""
        return getattr(self, f"{kind}_model") or self.model

    # --- Local-LLM (Ollama) backend ---
    # "cli": claude -p only (default). "ollama": local model only. "cli_then_ollama": try
    # claude -p first, fall back to the local Ollama model if the CLI is unavailable, times
    # out, or returns unparseable output. Same fence applies regardless of backend — Ollama
    # output goes through the same ClaudeReview/RollReview validation before it can influence
    # a verdict.
    backend: str = "cli"
    ollama_host: str = "http://localhost:11434"
    # Defaults match config/settings.yaml (final review minor, 2026-09-30) — see its comments for
    # the measurements behind each value.
    ollama_model: str = "qwen3.5:4b"
    ollama_timeout_seconds: float = 180.0
    # Context window (tokens) requested from Ollama. Must cover the *whole* prompt PLUS the
    # generated JSON, or Ollama silently left-truncates the prompt (dropping the universe context
    # + candidates at the start) and/or cuts the output mid-JSON → unparseable → dropped reviews.
    # MEASURED 2026-09-30 on the production-shaped 10-candidate prompt: 12,461 prompt tokens
    # (13,693-13,863 with the Task 11 NEWS block / research turn) + 2,222-2,630 generated.
    # 24576 leaves ~40% headroom. Larger values cost more KV-cache RAM; lower it if the model OOMs.
    ollama_num_ctx: int = 24576
    # How long Ollama keeps the model resident after a call. A scan fires several calls
    # (candidates, then per-roll intraday); without this each reload adds seconds of latency.
    ollama_keep_alive: str = "2m"
    # Sampling temperature. Low = more deterministic JSON; the review task wants discipline, not
    # creativity. Tunable for experimentation without a code change.
    ollama_temperature: float = 0.2

    # --- Task 11: keyless news search + bounded tool-calling research turn ---
    # Single switch for the whole feature (see SETUP.md "Using the Ollama backend" — set False
    # to fully revert to Task 10's single-shot behaviour with no NEWS block and no research
    # turn). When True, `ollama_runner.review_candidates` builds a static `=== NEWS ===` block
    # (`src.claude.news_context`) and runs a bounded `/api/chat` tool-calling round
    # (`src.claude.ollama_tools`) before the final structured call.
    tool_research_enabled: bool = True
    # Recent headlines per candidate symbol in the static NEWS block.
    news_per_symbol: int = 5
    # Lookback window (days) for both the static NEWS block and the research turn's searches.
    news_days: int = 7
    # Hard cap on the NEWS block's total item count, applied after cross-symbol dedupe — keeps
    # the block bounded regardless of how many candidates/symbols a scan reviews at once.
    news_max_items: int = 25
    # How many `search_news` tool calls the model may make in the bounded research turn.
    max_tool_rounds: int = 2
    # Client-side timeout for the research turn's `/api/chat` POST — separate from
    # `ollama_timeout_seconds` (the final structured call) since the tool round is a smaller,
    # faster exchange (a handful of search results, not a full multi-candidate review).
    tool_research_timeout_seconds: float = 60.0
    # Final review I2 — the review path's single shared deadline is
    # tool_research_timeout_seconds + ollama_timeout_seconds. The NEWS fetch may use only its
    # first `news_fetch_budget_seconds`; `review_min_call_seconds` is the floor below which the
    # final chat is skipped and which the single-shot fallback always gets (so the whole review
    # is bounded by the deadline + this floor). See config/settings.yaml for the sizing.
    news_fetch_budget_seconds: float = 30.0
    review_min_call_seconds: float = 60.0

    # --- Mastermind B1: the read-only fact layer in the review and roll prompts ---
    facts: ClaudeFactsCfg = Field(default_factory=ClaudeFactsCfg)
    rungs: ClaudeRungsCfg = Field(default_factory=ClaudeRungsCfg)
    # Mastermind B1 Task 17 (X1): the most close / let-it-assign proposals from Claude's roll review
    # shown on roll cards per ET day. Tap-only: a human taps, the existing close path sends.
    x1_max_per_day: int = Field(default=3, ge=0)


class DataCfg(BaseModel):
    """Backend selection for the ``src/data/`` provider abstraction layer.

    Each key names the active backend for one of the three Protocols in
    :mod:`src.data.protocols`. Phase 2 ships only the ``yfinance`` backend; ``fmp`` is
    accepted (the stub exists in :mod:`src.data.fmp_backend`) but raises
    ``NotImplementedError`` on use, so the swap path is documented but not wired.
    """

    price_provider: str = "yfinance"
    fundamentals_provider: str = "yfinance"
    news_provider: str = "yfinance"
    # Task 11 — keyless free-text news search (vs. `news_provider`'s per-symbol headlines).
    # Backs the strategist prompt's NEWS block and the Ollama research turn's `search_news`
    # tool. Only "google_news" (src/data/google_news_backend.py) is implemented.
    news_search_provider: str = "google_news"
    symbol_directory_provider: str = "edgar"
    filings_provider: str = "edgar"
    bulk_price_provider: str = "yfinance"
    # News service sources (docs/superpowers/specs/2026-10-09-news-thread-design.md §5.1).
    econ_schedule_provider: str = "forexfactory"
    econ_actuals_provider: str = "nasdaq"
    earnings_calendar_provider: str = "nasdaq"
    intraday_price_provider: str = "yfinance"


class ResearchDatabaseCfg(BaseModel):
    url: str = "sqlite:///data/research.db"


class ResearchApiCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8787
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])


class ResearchTiersCfg(BaseModel):
    materialization_budget_seconds: float = 8.0
    warm_refresh_hour_et: int = 4
    directory_refresh_days: int = 7


class EdgarProviderCfg(BaseModel):
    user_agent_product: str = "IBKR-Income-System/1.0"
    max_requests_per_second: float = 10.0
    timeout_seconds: float = 20.0


class ResearchProvidersCfg(BaseModel):
    edgar: EdgarProviderCfg = Field(default_factory=EdgarProviderCfg)


class ResearchSummaryCfg(BaseModel):
    backend: str = "claude_cli"
    model: str = "claude-sonnet-4-6"
    timeout_seconds: int = 120
    cache_ttl_hours: int = 24

    @field_validator("backend")
    @classmethod
    def _known_backend(cls, v: str) -> str:
        allowed = {"claude_cli", "claude_cli_then_ollama", "anthropic", "openai", "ollama"}
        if v not in allowed:
            raise ValueError(
                f"research.summary.backend must be one of {sorted(allowed)}, got {v!r}"
            )
        return v


class ResearchCfg(BaseModel):
    database: ResearchDatabaseCfg = Field(default_factory=ResearchDatabaseCfg)
    api: ResearchApiCfg = Field(default_factory=ResearchApiCfg)
    tiers: ResearchTiersCfg = Field(default_factory=ResearchTiersCfg)
    providers: ResearchProvidersCfg = Field(default_factory=ResearchProvidersCfg)
    summary: ResearchSummaryCfg = Field(default_factory=ResearchSummaryCfg)
    # Run 2 foundations Task 12 (R-C2): the scoreboard's benchmarks (adjusted closes, nightly)
    benchmarks: list[str] = Field(
        default_factory=lambda: ["SPY", "QQQ", "JEPI", "JEPQ", "XYLD", "QYLD"]
    )
    benchmark_hour_et: int = 18


class StorageCfg(BaseModel):
    db_url: str = "sqlite:///data/income_system.db"
    iv_history_parquet: str = "data/iv_history.parquet"
    # P3-P4 M1 — days of intraday portfolio history kept. Pruned by the EOD run; see
    # Web plan/P3-P4-design.md §4.2: a year of intraday history needs a rollup, not a
    # longer retention here.
    portfolio_snapshot_retention_days: int = 30


class LoggingCfg(BaseModel):
    level: str = "INFO"
    file: str = "logs/system.log"


class ApprovalCfg(BaseModel):
    ttl_minutes: int = 60


class EntryChaseCfg(BaseModel):
    """How an opening order (a new short put or call) is chased toward a fill (R5, week review
    2026-12-22). Read only by ``src/execution/executor.py``, and only while
    ``execution.reprice_enabled`` is true. Closes, rolls, the hedge executor and stock orders keep
    ``execution.reprice_*`` / ``fill_timeout_minutes``. It can only walk the limit price down
    toward the bid and stop: a floor bounds how far, and it never changes a size or a count."""

    interval_seconds: int = Field(default=40, ge=10)  # wait between steps
    max_reprices: int = Field(default=4, ge=0, le=8)  # steps before the order waits out its timeout
    step_pct: float = Field(
        default=0.25, gt=0, le=1
    )  # fraction of the distance to the bid per step
    timeout_minutes: float = Field(default=7.0, gt=0, le=15)  # the order is cancelled after this
    # The limit never goes below the initial mid less this share, nor below the fresh bid plus a
    # quarter of the fresh spread, nor below `min_live_premium_ratio` x the approved premium.
    max_concession_pct: float = Field(default=3.0, ge=0, le=10)
    # Re-run the send-time gate on the fresh quote before each step; any reason ends the chase
    # and the order is cancelled through the usual settle path.
    regate_each_reprice: bool = True


class ExecutionCfg(BaseModel):
    transmit_only_in_rth: bool = True
    fill_timeout_minutes: int = 5
    poll_interval_seconds: int = 30
    quote_timeout_seconds: float = 10.0  # max wait for live bid/ask before order
    # --- Limit-order repricing (chase logic) ---
    # When an order has not filled, step its limit toward the far quote side to chase a fill
    # rather than only waiting out fill_timeout_minutes then cancelling. Default OFF — it is an
    # unverified broker-path behaviour pending live-paper validation (see STATUS.md).
    reprice_enabled: bool = False
    reprice_interval_seconds: float = 45.0  # wait between reprice steps
    max_reprices: int = 2  # number of reprice steps before giving up (then cancel on timeout)
    reprice_step_pct: float = 0.34  # fraction of the remaining distance to the bid/ask per step
    # Entries only (R5): drives `executor.py::execute_candidate`'s wait and chase while
    # `reprice_enabled` is true. A value that does not validate reads as None: entries then fall
    # back to the `reprice_*` / `fill_timeout_minutes` settings above, logged once, and nothing
    # else is affected.
    entry_chase: EntryChaseCfg | None = Field(default_factory=EntryChaseCfg)

    @field_validator("entry_chase", mode="before")
    @classmethod
    def _entry_chase_or_off(cls, v: object) -> object:
        if v is None or isinstance(v, EntryChaseCfg):
            return v
        try:
            return EntryChaseCfg.model_validate(v)
        except Exception as exc:  # a bad block switches only this feature off, never the load
            logging.getLogger(__name__).warning(
                "execution.entry_chase is invalid (%s): entries use the execution.reprice_* "
                "settings instead",
                exc,
            )
            return None


class RollTriggerCfg(BaseModel):
    """When a breached short is acted on (roll redesign 2026-10-11)."""

    breach_delta: float = Field(
        default=0.50, gt=0, lt=1
    )  # |delta| at/above which a short is breached
    evaluate_within_dte: int = Field(
        default=10, ge=0
    )  # a breach is acted on only at/inside this DTE…
    min_extrinsic: float = Field(default=0.10, ge=0)  # …or once its extrinsic ($/sh) is this thin
    min_minutes_after_open: int = Field(
        default=15, ge=0
    )  # no alerts/evaluations in the opening print
    reevaluate_minutes: int = Field(default=30, ge=1)  # re-check a breached short this often


class RollExDivCfg(BaseModel):
    days_ahead: int = Field(default=5, ge=0)
    buffer: float = Field(
        default=0.05, ge=0
    )  # a short call's extrinsic must exceed dividend + buffer


class RollCspCfg(BaseModel):
    # "roll_if_credit": roll a breached would-own put for a net credit, else let it assign.
    # "assign": let it assign without trying a roll.
    when_assignable: Literal["roll_if_credit", "assign"] = "assign"
    # An in-the-money put rolls only DOWN and for a credit: the new assignment cost (new strike
    # minus the net credit) must sit at least this % under the old strike (operator ruling
    # 2026-11-12: a same-strike roll three days out for $0.05 is noise, not a trade).
    # None turns the rule off (the shipped config sets 1.0).
    itm_min_basis_drop_pct: float | None = Field(default=None, ge=0)


class RollCcCfg(BaseModel):
    keep_shares: bool = False  # True: roll a breached call up-and-out rather than lose shares
    max_debit: float = Field(default=0.25, ge=0)  # $/sh a keep-shares call roll may pay


class RollNewLegCfg(BaseModel):
    max_expiries: int = Field(default=3, ge=1)  # later expirations fetched for a roll
    target_dte_max: int = Field(
        default=35, ge=1
    )  # furthest new expiry, independent of the entry window
    strikes_outward: int = Field(
        default=5, ge=0
    )  # listed strikes beyond the current one, away from spot
    max_quote_lines: int = Field(
        default=10, ge=2, le=40
    )  # roll fetch batch — inside the monitor's lines
    min_net_credit: float = Field(
        default=0.05, ge=0
    )  # $/sh floor for a credit roll (two legs' costs)


class RollLimitsCfg(BaseModel):
    max_rolls_per_chain: int = Field(default=1, ge=0)
    max_extension_days: int = Field(default=28, ge=0)  # beyond the chain's original expiry


class RollExecCfg(BaseModel):
    reprice_steps: int = Field(
        default=3, ge=0
    )  # combo walks mid → natural in this many steps; 0 = off
    # Roll orders for one short that may go unfilled (cancelled or refused at send) in an ET day
    # before the policy stops proposing a roll and falls back to its no-roll answer.
    max_attempts_per_day: int = Field(default=3, ge=1)


class RollCfg(BaseModel):
    """Roll policy (docs/superpowers/plans/2026-10-11-roll-redesign.md). Human-edited config;
    nothing in the eval loop may move it. Read by the roll generator, the Rules Engine and the
    roll executor alike, so the three cannot disagree."""

    trigger: RollTriggerCfg = Field(default_factory=RollTriggerCfg)
    ex_div: RollExDivCfg = Field(default_factory=RollExDivCfg)
    csp: RollCspCfg = Field(default_factory=RollCspCfg)
    cc: RollCcCfg = Field(default_factory=RollCcCfg)
    new_leg: RollNewLegCfg = Field(default_factory=RollNewLegCfg)
    limits: RollLimitsCfg = Field(default_factory=RollLimitsCfg)
    exec: RollExecCfg = Field(default_factory=RollExecCfg)


def _warn_if_roll_block_missing(settings: dict[str, Any]) -> None:
    """Loud log when settings.yaml has no ``roll:`` block (2026-10-11 roll redesign).

    The private settings file is the operator's own copy, so a new block in the template does
    not reach it by itself. Without one, ``RollCfg``'s conservative defaults apply (put →
    assign, call → called away) and no roll is ever proposed — silently, unless this says so.
    """
    if "roll" not in settings:
        log.warning(
            "config/settings.yaml has no `roll:` block — using RollCfg defaults (no CSP or CC "
            "is ever rolled). Copy the `roll:` block from config/examples/settings.yaml."
        )


def _load_roll_cfg(settings: dict[str, Any]) -> RollCfg:
    _warn_if_roll_block_missing(settings)
    return RollCfg(**(settings.get("roll") or {}))


class MonitorCfg(BaseModel):
    delta_ceiling: float = 0.45
    dte_threshold: int = 7
    iv_spike_pct: float = 40.0
    ex_div_days_ahead: int = 5
    # N20 — when True, a roll trigger generates a roll candidate and sends it with Approve/Reject
    # buttons (tap → QUEUED ROLL OrderRow → execute_roll), instead of an alert-only message.
    # Default False: the two-leg BAG sign convention is unverified on a live account, so rolls
    # stay alert-only until that is confirmed on paper (see STATUS.md live-verification list).
    roll_execution_enabled: bool = False
    # C4 — assignment-risk alert: fires when |delta| ≥ threshold AND DTE ≤ dte window.
    # Targets deep-ITM shorts near expiry where action (roll/close/assign) is required.
    assignment_alert_delta: float = 0.70
    assignment_alert_dte: int = 21
    # Informational management-point alert. Roll economics live in the top-level `roll:` block.
    manage_at_dte: int = 21


class AutomationCfg(BaseModel):
    """Circuit breakers for AUTOMATED mode (SYSTEM_REVIEW Phase 2).

    These bound *activity* and *losses* — the cumulative risk gate only bounds exposure.
    The `/halt` Telegram kill switch is a separate, persisted toggle in system_settings.
    """

    # Max NEW-exposure entry orders the system may open per ET trading day (auto or manual).
    # 0 disables the cap.
    max_auto_trades_per_day: int = 10
    # Auto-trip the kill switch when today's MARK-TO-MARKET loss exceeds this % of net liq.
    # Measured from the prior position snapshot's unrealized P&L, NOT from fill cashflow —
    # an income desk always has positive cashflow on a day it sells premium, so the old
    # cashflow-based measure read a drawdown as a profit.
    daily_loss_halt_pct: float = 3.0
    # Auto-trip when net liquidation falls this % below its highest level of the last
    # `drawdown_window_days` sessions (a rolling window, not an all-time peak: a standing
    # drawdown must not halt every morning). Catches the slow bleed no single day trips. 0 disables.
    drawdown_halt_pct: float = 6.0
    drawdown_window_days: int = 3
    # Buy to close when cost-to-close reaches this multiple of the entry credit. 0 disables.
    max_loss_multiple: float = 2.0
    # Risk-REDUCING actions run on this switch, independent of the autonomy level — that
    # governs opening exposure. Closing risk should never wait for a tap.
    auto_close_enabled: bool = True
    # Task 12 (scan-loop remediation) — PAPER-ONLY override of the autonomy promotion evidence
    # gate (system_settings.promotion_blockers' >=20 fills / >=60% fill rate / >=1 close
    # requirement) so the paper account can run on FULL to observe end-to-end behaviour without
    # first accumulating that history. `promotion_blockers` ignores this flag entirely — with a
    # warning — whenever `Config.is_live` is True, so it can never bypass the evidence gate on a
    # live account. Code default is False; `config/settings.yaml` sets it True for this paper
    # run. Set back to False before any live cutover (see STATUS.md "Live cutover gate").
    paper_skip_promotion_gate: bool = False


class GatewayRecoveryCfg(BaseModel):
    """Automatic IB Gateway restart on an Error 10197 competing-live-session block
    (``src/ops/gateway_control.py``). A Gateway that hit 10197 does not regain the live-data
    entitlement when the other session logs out — only a fresh login clears it (2026-10-02:
    ~16h blocked until a manual restart). Only acts when the ``com.ibkr.gateway`` launchd
    agent (IBC auto-login) is loaded; a hand-started Gateway can't log itself back in.
    """

    enabled: bool = True
    # Minimum minutes between two restarts — a session still genuinely holding the data
    # would otherwise get a restart every 15-min cycle.
    cooldown_minutes: int = 30
    # Per ET trading day. Once spent, the block message tells the operator to find the
    # other session instead of restarting again.
    max_restarts_per_day: int = 3
    # How long to wait for the old Gateway process group to exit before SIGKILL. Relaunching
    # while it is still alive trips start_gateway.sh's duplicate-instance guard, which exits
    # without starting anything (verified 2026-10-02 with `launchctl kickstart -k`).
    stop_timeout_seconds: int = 30
    # How long to wait for the relaunched Gateway's API port to accept connections.
    port_wait_seconds: int = 90


class WatchdogCfg(BaseModel):
    """Out-of-process health watchdog (``src/ops/watchdog.py``, ``scripts/watchdog.py``),
    run every ``interval_seconds`` under launchd/cron — never inside the processes it
    watches. See ``watchdog.py``'s module docstring for the outage this exists to catch.
    """

    interval_seconds: int = 300
    heartbeat_max_age_minutes: int = 10
    # Two 15-min intraday-loop cycles + slack.
    scan_max_age_minutes: int = 35
    # Ignore the first minutes after the open — the loop's first cycle hasn't landed yet.
    scan_grace_minutes: int = 20
    iv_max_stale_trading_days: int = 3
    # scheduler.eod_report + this many minutes before `eod_completed` is checked.
    eod_grace_minutes: int = 90
    # The news service (scripts/run_news.py) beats data/news.db's heartbeat every loop
    # iteration; checked only while news.enabled.
    news_max_age_minutes: int = 30
    # A High-impact release this many hours past its time with no actual, while the actuals source
    # has not answered with data for as long, alerts once a day (checked only while news.enabled).
    econ_actuals_overdue_hours: int = Field(default=3, ge=1)
    # The value service's nightly run (scripts/run_value.py): one must have finished within this
    # many hours of the newest session close (it runs the next morning). Checked only while the
    # private config/value.yaml exists (Part 6, ruling 15).
    value_grace_hours: int = 26
    # The value process beats ``value_drain_heartbeat`` after every pass over its command queue;
    # older than this alerts. The nightly run holds the queue (111 minutes at most in 40 nights).
    value_drain_max_age_minutes: int = Field(default=180, ge=30)
    # One supervised service restarted this many times within an hour by the launcher is a crash
    # loop (audit A13-F04, R-16); read from data/launcher_restarts.json.
    restart_alert_count: int = Field(default=5, ge=2)
    # A watchdog run starting more than this many minutes after the previous one posts "watchdog
    # was not running from X to Y" (the host slept, or the job stopped); R-16.
    gap_alert_minutes: int = Field(default=30, ge=5)
    realert_minutes: int = 60
    # Optional external dead-man switch (e.g. a healthchecks.io ping URL), GETed on every run
    # where every check passes — the only thing that can notice the Mac itself being off or
    # asleep, since no local process runs at all in that case.
    deadman_url: str = ""


class ScoreboardCfg(BaseModel):
    """The R6 scoreboard's tunables (Run 2 foundations Task 13, rulings R-C4, R-C5). Display and
    one alert input only: nothing here reaches a gate, a weight or a size."""

    beta_long_sessions: int = 60  # the account's beta to the 50/50 uses this many sessions
    beta_short_sessions: int = 20  # ... else this many, once that many exist
    beta_max: float = 1.0  # the beta leg breaches above this
    dd_multiple: float = 1.1  # the drawdown leg breaches above dd_multiple x benchmark's ...
    dd_abs_tolerance_pts: float = 1.0  # ... plus this many points (noise on a near-flat book)
    leg_window_sessions: int = 20  # the benchmark's trailing return that names the market leg
    leg_band_pct: float = 3.0  # up at or above +band, down at or below -band, else calm
    put_write_dte: int = 35  # the put-write diagnostic's expiry (calendar days)
    put_write_delta: float = 0.25  # ... and the put's absolute delta


class LedgerCfg(BaseModel):
    """Trade ledger tunables (docs/superpowers/specs/2026-10-04-trade-ledger-design.md §8).

    ``account`` pins the IBKR account the ledger tracks. Empty means "lock to the account of the
    first CSV/Flex import" (R8) — live fills never set the lock, so a paper session can't claim
    the ledger before the real history is imported.
    """

    account: str = ""
    live_sweep_minutes: int = 5
    sheets_min_interval_seconds: int = 60
    upload_max_bytes: int = 5_242_880
    flex_poll_timeout_seconds: float = 600.0
    flex_poll_interval_seconds: float = 10.0
    fx_max_gap_days: int = 7
    # Google Sheet tab gids the mirror writes into (role -> gid; roles: options, credit_spreads,
    # buy_and_hold, tickers, summary). With credit_spreads mapped, spreads-book legs go to that
    # tab and leave the options tab; without it they stay in options. Empty = legacy mode:
    # create/own the three "(auto)" tabs. A role left out is simply not written, so the
    # operator's other tabs are never touched.
    sheets_tabs: dict[str, int] = Field(default_factory=dict)

    @field_validator("sheets_tabs")
    @classmethod
    def _known_tab_roles(cls, v: dict[str, int]) -> dict[str, int]:
        unknown = set(v) - {"options", "credit_spreads", "buy_and_hold", "tickers", "summary"}
        if unknown:
            raise ValueError(f"unknown ledger.sheets_tabs roles: {sorted(unknown)}")
        if len(set(v.values())) != len(v):
            raise ValueError("ledger.sheets_tabs gids must be distinct")
        return v


def _hhmm(v: str) -> str:
    """Zero-padded 'HH:MM' only — the spreads schedule is compared as strings."""
    parts = v.split(":")
    if len(parts) != 2 or not all(len(p) == 2 and p.isdigit() for p in parts):
        raise ValueError(f"time must be zero-padded 'HH:MM', got {v!r}")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"time out of range (00:00–23:59), got {v!r}")
    return v


#: How long past ``ai.pick_timeout_seconds`` the spreads service waits before giving up on a pick
#: itself: the picker's own CLI timeout normally answers first, so this is the backstop.
SPREADS_PICK_GRACE_SECONDS = 30.0


class SpreadsScheduleCfg(BaseModel):
    map_time: str = "09:31"
    map_refresh_minutes: int = 60
    entry_start: str = "09:35"
    entry_end: str = "13:30"
    entry_check_minutes: int = 5
    manage_interval_seconds: int = 30
    force_close: str = "15:45"
    eod_summary: str = "16:10"
    skip_early_close_days: bool = True

    @field_validator("map_time", "entry_start", "entry_end", "force_close", "eod_summary")
    @classmethod
    def _valid_time(cls, v: str) -> str:
        return _hhmm(v)

    @model_validator(mode="after")
    def _ordered(self) -> SpreadsScheduleCfg:
        if not (self.map_time <= self.entry_start < self.entry_end <= self.force_close):
            raise ValueError(
                "spreads schedule must satisfy map_time <= entry_start < entry_end <= force_close"
            )
        if self.force_close >= self.eod_summary:
            raise ValueError("spreads schedule: eod_summary must be after force_close")
        return self


class SpreadsGexCfg(BaseModel):
    symbol: str = "SPX"
    sec_type: Literal["IND", "STK"] = "IND"
    trading_class: str = "SPXW"
    exchange: str = "CBOE"
    # None = the live ratio (traded spot ÷ GEX-source spot), recomputed with every map: SPY drifts
    # below SPX/10 as dividends accrue. A number pins it (0.1 for XSP, 1.0 for SPX itself).
    scale_to_underlying: float | None = None
    strike_band_pct: float = 0.03
    expiries: int = 2
    flip_search_pct: float = 0.03
    flip_buffer_pct: float = 0.002
    # Traded by default and tagged regime="negative" in the trade log (operator decision,
    # 2026-10-07: paper account, gather the data first). "skip" restores the stricter rule.
    negative_gamma_action: Literal["skip", "allow"] = "allow"


class SpreadsEntryCfg(BaseModel):
    """When, and on which side, a spread may be sold (src/spreads/tape.py::trigger)."""

    trigger: Literal["move", "always"] = "move"
    min_move_em: float = 0.5
    max_move_em: float | None = 1.5
    stall_minutes: int = 10
    max_tape_age_seconds: float = 120.0
    gap_day_pct: float = 0.003  # tag only — never gates

    @model_validator(mode="after")
    def _band(self) -> SpreadsEntryCfg:
        if self.min_move_em < 0 or self.stall_minutes < 0:
            raise ValueError("spreads entry: min_move_em and stall_minutes must be >= 0")
        if self.max_move_em is not None and self.max_move_em <= self.min_move_em:
            raise ValueError("spreads entry: max_move_em must be above min_move_em (or null)")
        return self


class SpreadsEventCfg(BaseModel):
    """A scheduled event: no new entries all ``day``, or only until ``until`` ET when it is set."""

    day: date
    until: str | None = None
    label: str = ""

    @field_validator("until")
    @classmethod
    def _valid_until(cls, v: str | None) -> str | None:
        return None if v is None else _hhmm(v)


class SpreadsSelectionCfg(BaseModel):
    sides: list[Literal["put", "call"]] = [
        "put",
        "call",
    ]  # pydantic copies list defaults per instance
    width: float = 5.0
    short_delta_max: float = 0.15
    em_multiple: float = 1.0
    em_straddle_factor: float = 1.0
    wall_buffer_pct: float = 0.001
    min_credit_pct_of_width: float = 0.05
    max_leg_spread_pct: float = 0.30
    strike_band_pct: float = 0.03
    # The pick menu when ai.enabled (docs/superpowers/specs/2026-10-12-spreads-claude-picker-design.md
    # §4.2): 1 = the baseline strike only; 2 = + one strike inside it; n >= 3 = + up to n - 2
    # strikes further out. Every item is gated and sized by risk.validate before Claude sees it.
    menu_size: int = 4

    @model_validator(mode="after")
    def _menu(self) -> SpreadsSelectionCfg:
        if not 1 <= self.menu_size <= 13:  # 2 sides x 13 = 26 letters, A-Z
            raise ValueError("spreads selection: menu_size must be 1-13")
        return self


class SpreadsRiskCfg(BaseModel):
    # Sizing (risk-envelope Task 4, ruling E2): every cap is a share of the account's net
    # liquidation, read from the process's own account stream each entry check.
    max_loss_pct_of_nlv: float = 0.005  # one spread's full max loss; sets the contract count
    max_total_risk_pct_of_nlv: float = 0.005  # every open spread together
    max_daily_loss_pct_of_nlv: float = 0.01  # today's realised + open loss: no entries today
    max_monthly_loss_pct_of_nlv: float = 0.02  # month to date: no entries until a human reset
    min_excess_liquidity_pct_of_nlv: float = 0.40  # whole-account floor (the wheel shares margin)
    # The book's own capital (starting capital + its realized P&L): the P&L report only.
    starting_capital_usd: float = 100_000.0
    # Legacy (the caps before Task 4): read so an older private copy still loads, then ignored.
    max_loss_pct_of_capital: float = 0.10
    max_total_risk_pct_of_capital: float = 0.10
    max_daily_loss_pct_of_capital: float = 0.10
    min_excess_liquidity_usd: float = 10_000.0
    max_contracts: int = 100  # sanity ceiling against a bad quote sizing to an absurd count
    max_open_spreads: int = 2
    max_trades_per_day: int = 2
    one_side_per_day: bool = True
    max_quote_age_seconds: float = 20.0
    events: list[SpreadsEventCfg] = Field(default_factory=list)
    # Kinds in config/macro_calendar.yaml (src/common/macro_calendar.py) that block new entries
    # all day (risk-envelope Task 3, ruling E2): FOMC decision days by default; the 08:30 prints
    # land before the entry window and block only when listed here.
    calendar_block: list[Literal["FOMC", "CPI", "PPI", "NFP", "PCE"]] = ["FOMC"]
    ex_dividend_dates: list[date] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fractions(self) -> SpreadsRiskCfg:
        if self.starting_capital_usd <= 0:
            raise ValueError("spreads risk: starting_capital_usd must be positive")
        for name in (
            "max_loss_pct_of_capital",
            "max_total_risk_pct_of_capital",
            "max_daily_loss_pct_of_capital",
        ):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(f"spreads risk: {name} is a fraction in (0, 1], e.g. 0.10 for 10%")
        return self

    @model_validator(mode="after")
    def _nlv_fractions(self) -> SpreadsRiskCfg:
        for name in (
            "max_loss_pct_of_nlv",
            "max_total_risk_pct_of_nlv",
            "max_daily_loss_pct_of_nlv",
            "max_monthly_loss_pct_of_nlv",
            "min_excess_liquidity_pct_of_nlv",
        ):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(
                    f"spreads risk: {name} is a fraction in (0, 1], e.g. 0.005 for 0.5%"
                )
        return self


class SpreadsExitsCfg(BaseModel):
    profit_take_pct: float = 50.0
    stop_debit_multiple: float = 2.0
    close_on_short_strike_touch: bool = True
    max_hold_minutes: int | None = 150
    let_expire: bool = False  # SPY settles in shares; True only for cash-settled XSP/SPX
    let_expire_max_debit: float = 0.05


class SpreadsExecutionCfg(BaseModel):
    order_ttl_seconds: float = 60.0
    reprice_steps: int = 3
    reprice_tick: float = 0.01
    close_ttl_seconds: float = 30.0
    close_max_concession: float = 0.10
    # The cost standard (risk-envelope Task 5, spec §3.2f): every simulated fill and every cost
    # Claude reads pays, per leg, the measured median crossing plus a stated margin, and IBKR's
    # commission plus the exchange fee per contract. Re-measure with python -m scripts.spreads_costs.
    shadow_slippage_per_leg: float = (
        0.01  # measured: credit_mid − credit_natural, $0.01 on 165 candidates
    )
    slippage_margin_per_leg: float = 0.01
    commission_per_contract: float = 0.65  # IBKR's schedule, per leg
    # Per traded class (trading_class), USD per contract per leg; None = not yet taken from IBKR's
    # published schedule, which blocks trading and the cost report for that class.
    exchange_fees: dict[str, float | None] = {"SPY": 0.0, "SPXW": None, "XSP": None}

    @model_validator(mode="after")
    def _costs(self) -> SpreadsExecutionCfg:
        if self.shadow_slippage_per_leg < 0 or self.slippage_margin_per_leg < 0:
            raise ValueError("spreads execution: slippage and its margin must be >= 0")
        if self.commission_per_contract < 0:
            raise ValueError("spreads execution: commission_per_contract must be >= 0")
        if any(v is not None and v < 0 for v in self.exchange_fees.values()):
            raise ValueError("spreads execution: exchange_fees must be >= 0 (or null)")
        return self


class SpreadsBacktestCfg(BaseModel):
    thetadata_url: str = "http://127.0.0.1:25503"
    cache_dir: str = "data/spreads_bt"
    option_symbol: str = "SPXW"
    index_symbol: str = "SPX"
    trade_scale: float = 10.0
    fill_haircut: float = 0.5


EffortLevel = Literal["", "low", "medium", "high", "xhigh", "max"]


class SpreadsAiCfg(BaseModel):
    """Claude picks the day's spread from a gate-approved menu, or skips
    (docs/superpowers/specs/2026-10-12-spreads-claude-picker-design.md). The menu is built,
    gated and sized by deterministic code before Claude sees it; Claude returns a letter."""

    enabled: bool = False
    brief_model: str = "claude-opus-5-5"
    brief_effort: EffortLevel = "medium"  # Opus at medium for the day plan (2026-10-14)
    pick_model: str = "claude-opus-5-5"
    pick_effort: EffortLevel = "high"  # measured 2026-10-12: ~16 s for a pick-sized prompt
    # On cli_error (how a usage limit surfaces) a call retries once on this model, inside the
    # same timeout. "" disables the retry.
    fallback_model: str = "claude-sonnet-5-5"
    fallback_effort: EffortLevel = "high"
    # After the Claude calls fail (not on a timeout) the local Ollama model answers the same
    # prompt, inside the same timeout. False = Claude only, then the baseline pick.
    ollama_fallback: bool = True
    brief_timeout_seconds: float = 120.0
    pick_timeout_seconds: float = 45.0
    max_pick_calls_per_day: int = 4  # pick decisions; a fallback retry is part of its decision
    max_headlines: int = 20
    # Outside the repo: claude -p walks up from its cwd and would load the project CLAUDE.md.
    workdir: str = "~/.cache/ibkr-spreads-ai"

    @model_validator(mode="after")
    def _bounds(self) -> SpreadsAiCfg:
        if self.brief_timeout_seconds <= 0 or self.pick_timeout_seconds <= 0:
            raise ValueError("spreads ai: timeouts must be positive")
        if self.max_pick_calls_per_day < 1:
            raise ValueError("spreads ai: max_pick_calls_per_day must be >= 1")
        if self.max_headlines < 0:
            raise ValueError("spreads ai: max_headlines must be >= 0")
        return self


class SpreadsWingCaptureCfg(BaseModel):
    """SPXW/XSP wing-quote capture in shadow (risk-envelope Task 17; spec §3.3, ruling E3).

    When the SPY baseline candidate is built, the service quotes the same vertical on ``symbol``'s
    ``trading_class`` at each of ``widths`` index points (at the SPY candidate's distance in expected
    moves), and XSP's ``xsp_width``-wide one (0 turns XSP off), into ``spread_wing_quotes``. Quote
    capture only: it never orders, and it stays inside ``max_market_data_lines``."""

    enabled: bool = True
    symbol: str = "SPX"
    trading_class: str = "SPXW"
    widths: list[float] = [25.0, 10.0]
    xsp_width: float = 5.0

    @model_validator(mode="after")
    def _valid(self) -> SpreadsWingCaptureCfg:
        if not self.widths or any(w <= 0 for w in self.widths):
            raise ValueError("spreads wing_capture: widths needs at least one positive width")
        if self.xsp_width < 0:
            raise ValueError("spreads wing_capture: xsp_width must be >= 0 (0 = off)")
        return self


class SpreadsCfg(BaseModel):
    """Daily credit-spread system (config/spreads.yaml). See the plan's Design section."""

    enabled: bool = False
    mode: Literal["shadow", "paper"] = "shadow"
    underlying: str = "SPY"
    underlying_sec_type: Literal["STK", "IND"] = "STK"
    trading_class: str = "SPY"
    exchange: str = "SMART"
    book_underlyings: list[str] = [
        "SPY",
        "SPX",
        "XSP",
    ]  # pydantic copies list defaults per instance
    order_ref_prefix: str = "CS:"
    db_url: str = "sqlite:///data/spreads.db"
    max_market_data_lines: int = 30
    # Lines the wheel's IntradayMonitor keeps open (one per short option it watches) while a
    # scan batch and the spreads book are both quoting — counted against the login's cap.
    reserved_monitor_lines: int = 20
    halt_file: str = "data/spreads.halt"
    schedule: SpreadsScheduleCfg = Field(default_factory=SpreadsScheduleCfg)
    entry: SpreadsEntryCfg = Field(default_factory=SpreadsEntryCfg)
    gex: SpreadsGexCfg = Field(default_factory=SpreadsGexCfg)
    selection: SpreadsSelectionCfg = Field(default_factory=SpreadsSelectionCfg)
    risk: SpreadsRiskCfg = Field(default_factory=SpreadsRiskCfg)
    exits: SpreadsExitsCfg = Field(default_factory=SpreadsExitsCfg)
    execution: SpreadsExecutionCfg = Field(default_factory=SpreadsExecutionCfg)
    backtest: SpreadsBacktestCfg = Field(default_factory=SpreadsBacktestCfg)
    ai: SpreadsAiCfg = Field(default_factory=SpreadsAiCfg)
    wing_capture: SpreadsWingCaptureCfg = Field(default_factory=SpreadsWingCaptureCfg)

    @model_validator(mode="after")
    def _underlying_in_book(self) -> SpreadsCfg:
        book = {s.upper() for s in self.book_underlyings}
        if self.underlying.upper() not in book:
            raise ValueError(
                f"spreads.underlying {self.underlying!r} must be listed in book_underlyings {sorted(book)}"
            )
        return self

    @model_validator(mode="after")
    def _fee_known(self) -> SpreadsCfg:
        """An enabled book must know the exchange fee of the class it trades (risk-envelope
        Task 5): a cost standard with an unknown fee would flatter every simulated fill."""
        if self.enabled and self.execution.exchange_fees.get(self.trading_class) is None:
            raise ValueError(
                f"spreads execution.exchange_fees has no fee for trading_class "
                f"{self.trading_class!r}: fill it from IBKR's published schedule"
            )
        return self

    @model_validator(mode="after")
    def _ai_fits(self) -> SpreadsCfg:
        if not self.ai.enabled:
            return self
        if not self.enabled:
            raise ValueError("spreads ai.enabled needs spreads enabled: true")
        if self.ai.pick_timeout_seconds >= self.schedule.entry_check_minutes * 60:
            raise ValueError(
                "spreads ai.pick_timeout_seconds must be shorter than schedule.entry_check_minutes"
            )
        # The loop reads a finished pick only once per interval, and drops one older than twice this.
        longest_wait = self.ai.pick_timeout_seconds + SPREADS_PICK_GRACE_SECONDS
        if self.schedule.manage_interval_seconds >= longest_wait:
            raise ValueError(
                "spreads schedule.manage_interval_seconds must be shorter than "
                f"ai.pick_timeout_seconds + {SPREADS_PICK_GRACE_SECONDS:g} ({longest_wait:g} s)"
            )
        return self


NewsCategory = Literal["government", "geopolitics", "macro", "markets", "ticker"]


class NewsFeedCfg(BaseModel):
    name: str
    url: str
    category: NewsCategory


class NewsSourcesCfg(BaseModel):
    rss_feeds: list[NewsFeedCfg] = Field(default_factory=list)
    macro_queries: list[str] = Field(default_factory=list)
    google_news_days: int = 3
    rss_poll_minutes: int = 5
    macro_poll_minutes: int = 10
    ticker_round_robin_minutes: int = 30
    econ_poll_minutes: int = 60
    econ_fast_poll_seconds: int = 30
    econ_pending_poll_seconds: int = 120
    econ_fast_window_before_min: int = 2
    econ_fast_window_after_min: int = 10
    earnings_poll_hours: int = 6
    finnhub_per_minute: int = 50
    # Probed 2026-10-09: Nasdaq's economicevents?date=D returns ET day D-1's US releases.
    # scripts/news_probe.py re-checks this; set to 0 if the probe says so.
    nasdaq_econ_date_offset_days: int = 1
    nasdaq_earnings_date_offset_days: int = 0


class NewsClusterCfg(BaseModel):
    similarity: float = 0.5
    window_hours: int = 48


class NewsTaggingCfg(BaseModel):
    rumor_terms: list[str] = Field(default_factory=list)
    forward_terms: list[str] = Field(default_factory=list)
    topic_terms: dict[str, list[str]] = Field(default_factory=dict)
    aliases: dict[str, list[str]] = Field(default_factory=dict)
    # Law-firm class-action solicitations: they name the ticker and look like stock news, but
    # carry no information about the move. Kept out of ticker cards, headlines and digests.
    noise_terms: list[str] = Field(
        default_factory=lambda: [
            "securities fraud lawsuit",
            "securities class action",
            "class action lawsuit",
            "lead plaintiff",
            "investors have opportunity to lead",
            "investors who lost",
            "shareholder alert",
            "investor alert",
            "reminds investors",
            "encourages investors",
            "deadline alert",
            "law firm",
        ]
    )


class NewsAlertsCfg(BaseModel):
    index_symbols: list[str] = Field(default_factory=lambda: ["SPY", "QQQ", "DIA"])
    index_levels_down: list[float] = Field(default_factory=lambda: [-1.0, -2.0, -3.0])
    index_levels_up: list[float] = Field(default_factory=lambda: [2.0, 3.0])
    critical_index_level: float = -2.0
    vix_jump_pct: float = 15.0
    vix_levels: list[float] = Field(default_factory=lambda: [25.0, 30.0])
    held_sigma: float = 2.0
    universe_sigma: float = 3.0
    ticker_scan_minutes: int = 5
    # A macro print whose actual first arrives more than this long after its release (the
    # service was down, or the source was late) is not alerted: a day-old print posted as news
    # reads as current and is not.
    macro_max_late_minutes: int = 180
    geo_min_sources: int = 2
    geo_reaction_pct: float = 0.5
    geo_reaction_window_min: int = 30
    geo_topics: list[str] = Field(
        default_factory=lambda: [
            "war",
            "ceasefire",
            "sanctions",
            "tariff",
            "fed",
            "fiscal",
            "energy",
        ]
    )
    max_per_hour: int = 6
    max_edits: int = 3


class NewsReactionCfg(BaseModel):
    window_min: int = 15
    max_wait_min: int = 35
    instruments_rth: dict[str, str] = Field(
        default_factory=lambda: {
            "stocks": "SPY",
            "bonds": "^TNX",
            "dollar": "UUP",
            "gold": "GLD",
            "oil": "USO",
            "vol": "^VIX",
        }
    )
    instruments_ext: dict[str, str] = Field(
        default_factory=lambda: {
            "stocks": "ES=F",
            "bonds": "ZN=F",
            "dollar": "DX-Y.NYB",
            "gold": "GC=F",
            "oil": "CL=F",
        }
    )


class NewsQuietCfg(BaseModel):
    tz: str = "Asia/Singapore"
    start: str = "00:00"
    end: str = "07:00"
    critical_breaks_quiet: bool = True

    @field_validator("start", "end")
    @classmethod
    def _valid_hhmm(cls, v: str) -> str:
        return _hhmm(v)

    @field_validator("tz")
    @classmethod
    def _valid_tz(cls, v: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"news.quiet_hours.tz: unknown time zone {v!r}") from exc
        return v


class NewsDigestCfg(BaseModel):
    premarket: str = "08:00"
    close: str = "16:30"
    week_ahead_weekday: int = 6  # Monday=0 … Sunday=6
    week_ahead_time: str = "18:00"
    max_threads: int = 6
    max_movers: int = 5
    # A digest whose time passed more than this long ago (the service was down) is skipped,
    # not posted late: a pre-market brief at 15:00 ET reads as current and is not.
    max_late_minutes: int = 120

    @field_validator("premarket", "close", "week_ahead_time")
    @classmethod
    def _valid_hhmm(cls, v: str) -> str:
        return _hhmm(v)


class NewsLlmCfg(BaseModel):
    backend: Literal["cli", "ollama", "cli_then_ollama"] = (
        "cli"  # claude -p only; cli_then_ollama also falls back when it fails (not on a timeout)
    )
    model: str = "claude-sonnet-5-5"
    ollama_model: str = ""  # empty = claude.ollama_model
    timeout_seconds: float = 120.0
    max_calls_per_day: int = 44  # 30 general + 10 picture + 4 dossier at the shipped shares
    # Of max_calls_per_day, this many are kept for triage and picture builds: general calls (the
    # card writer, digests, briefs) stop at max - reserved, so a selloff day's alert storm cannot
    # starve the picture. The total cap still holds for everyone.
    reserved_for_picture: int = Field(default=10, ge=0)


class NewsTriageCfg(BaseModel):
    """Three-pile triage (spec section 7): the ranked batch, its schedule, and the market-reaction
    check that promotes a dismissed story late (safeguard 2)."""

    enabled: bool = True
    batch_size: int = Field(default=40, ge=1)  # clusters the model sees per call
    rth_batch_times: list[str] = Field(default_factory=lambda: ["10:30", "12:30", "14:30"])  # ET
    promote_index_move_pct: float = Field(default=1.0, gt=0)  # a macro story: SPY/QQQ move
    promote_ticker_residual_pct: float = Field(default=3.0, gt=0)  # ticker move net of beta x SPY
    promote_window_min: int = Field(default=60, ge=1)
    max_promotions_per_hour: int = Field(default=2, ge=0)

    @field_validator("rth_batch_times")
    @classmethod
    def _valid_times(cls, v: list[str]) -> list[str]:
        return [_hhmm(t) for t in v]


class NewsPictureCfg(BaseModel):
    """The market picture (spec section 8): how often it is rebuilt and when a story ends."""

    enabled: bool = True
    max_rebuilds_per_day: int = Field(default=4, ge=1)
    # A market touch (a /scan or a review) rebuilds the picture once it is this old (still capped).
    touch_min_age_min: int = Field(default=90, ge=0)
    max_stories: int = Field(default=5, ge=1, le=5)  # the model's answer schema holds five
    story_window_days: int = Field(default=7, ge=1)  # a story needs support inside this window
    story_min_new_clusters: int = Field(default=2, ge=1)  # ... of at least this many new clusters
    story_match_jaccard: float = Field(
        default=0.3, gt=0, le=1
    )  # ticker/tag/topic overlap to attach
    staleness_hours: float = Field(default=26.0, gt=0)  # readers are told a picture is stale


class NewsDossierHealthCfg(BaseModel):
    """Debt/equity bands for a stock's health label, in yfinance's unit (percent: 150 = 1.5x)."""

    de_strong: float = Field(default=100.0, gt=0)
    de_weak: float = Field(default=200.0, gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> NewsDossierHealthCfg:
        if self.de_strong > self.de_weak:
            raise ValueError("dossier.health: de_strong must not exceed de_weak")
        return self


class NewsDossierCfg(BaseModel):
    """Per-name dossiers (spec section 16): the hourly numbers refresh, the batched prose build and
    its daily call budget."""

    enabled: bool = True
    batch_size: int = Field(default=6, ge=1)  # names per LLM call
    max_calls_per_day: int = Field(default=4, ge=0)  # its own cap (0: no prose builds)
    facts_refresh_min: int = Field(default=60, ge=1)  # deterministic refresh, no LLM
    prose_min_interval_hours: float = Field(
        default=6.0, ge=0
    )  # prose rebuilt on change, at most this often
    profile_days: int = Field(default=7, ge=1)  # the profile is rewritten this often
    story_window_days: int = Field(default=7, ge=1)  # clusters a story may cite
    max_event_days: int = Field(default=45, ge=1)  # an event must fall within this many days
    staleness_hours: float = Field(default=26.0, gt=0)  # readers are told old prose is old
    max_names_in_review: int = Field(default=8, ge=1)  # compact notes in a full-scan prompt
    keep_days: int = Field(default=30, ge=1)  # older rows are deleted
    # A /scan, a trade review or a roll review "touches" a name (src/news/touches.py): its prose is
    # then due again, ahead of the other names, once this long after its last prose. Still under
    # max_calls_per_day. touch_enabled=false ignores every touch (and the picture's).
    touch_enabled: bool = True
    researched_min_interval_min: int = Field(default=180, ge=0)
    touch_keep_days: int = Field(default=3, ge=1)  # touches older than this are deleted
    health: NewsDossierHealthCfg = Field(default_factory=NewsDossierHealthCfg)


class NewsSentimentCfg(BaseModel):
    model: Literal["vader", "finbert"] = "vader"
    lookback_hours: int = 72
    half_life_hours: float = 24.0


class NewsGroundingCfg(BaseModel):
    rel_tol: float = 0.02


class NewsFlagsCfg(BaseModel):
    large_move_sigma: float = 2.0
    oversold_rsi: float = 30.0
    earnings_outsized: float = 1.5
    earnings_muted: float = 0.5
    sector_share: float = 1 / 3


class NewsBriefsCfg(BaseModel):
    poll_seconds: int = 5
    dedupe_minutes: int = 10


class NewsCfg(BaseModel):
    """News service (config/news.yaml). See docs/superpowers/specs/2026-10-09-news-thread-design.md."""

    enabled: bool = True
    db_url: str = "sqlite:///data/news.db"
    charts_dir: str = "data/news_charts"
    retention_days: int = 30
    # How far back a scheduled release with no actual yet is polled again (Run 2 foundations
    # Task 26: two days left the Oct CPI row without its actual for good).
    actuals_lookback_days: int = Field(default=14, ge=1)
    lookback_hours: dict[str, int] = Field(
        default_factory=lambda: {
            "government": 168,
            "geopolitics": 168,
            "macro": 168,
            "markets": 36,
            "ticker": 72,
        }
    )
    source_rank: list[str] = Field(default_factory=list)
    tape_symbols_rth: list[str] = Field(
        default_factory=lambda: ["SPY", "QQQ", "DIA", "IWM", "^VIX", "^TNX", "UUP", "GLD", "USO"]
    )
    tape_symbols_ext: list[str] = Field(
        default_factory=lambda: ["ES=F", "NQ=F", "ZN=F", "DX-Y.NYB", "GC=F", "CL=F"]
    )
    sources: NewsSourcesCfg = Field(default_factory=NewsSourcesCfg)
    cluster: NewsClusterCfg = Field(default_factory=NewsClusterCfg)
    tagging: NewsTaggingCfg = Field(default_factory=NewsTaggingCfg)
    alerts: NewsAlertsCfg = Field(default_factory=NewsAlertsCfg)
    reaction: NewsReactionCfg = Field(default_factory=NewsReactionCfg)
    quiet_hours: NewsQuietCfg = Field(default_factory=NewsQuietCfg)
    digests: NewsDigestCfg = Field(default_factory=NewsDigestCfg)
    llm: NewsLlmCfg = Field(default_factory=NewsLlmCfg)
    sentiment: NewsSentimentCfg = Field(default_factory=NewsSentimentCfg)
    grounding: NewsGroundingCfg = Field(default_factory=NewsGroundingCfg)
    flags: NewsFlagsCfg = Field(default_factory=NewsFlagsCfg)
    briefs: NewsBriefsCfg = Field(default_factory=NewsBriefsCfg)
    triage: NewsTriageCfg = Field(default_factory=NewsTriageCfg)
    picture: NewsPictureCfg = Field(default_factory=NewsPictureCfg)
    dossier: NewsDossierCfg = Field(default_factory=NewsDossierCfg)


class WebCfg(BaseModel):
    """Display settings for the web console (web/). Nothing here reaches the trading path."""

    # Monthly income target as a percent of the month-start net liquidation value
    # (1.0 = 1% a month). None = no target; the pay card then says "No target set".
    monthly_income_target_pct: float | None = None

    @field_validator("monthly_income_target_pct")
    @classmethod
    def _sane_pct(cls, v: float | None) -> float | None:
        if v is not None and not (0 < v <= 20):
            raise ValueError(
                "web.monthly_income_target_pct must be > 0 and <= 20 (percent per month)"
            )
        return v


# ── The value book (docs/superpowers/specs/2026-10-28-value-swing-book-design.md) ─────────────
# Every model forbids unknown keys: a misspelt threshold silently ignored would leave the
# operator believing a rule changed when it did not.

_REGIMES = (MarketRegime.NORMAL, MarketRegime.CAUTIOUS, MarketRegime.STRESSED, MarketRegime.CRISIS)


class _ValueModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValueDataQualityCfg(_ValueModel):
    """Spec §6.3: a failure here is UNKNOWN, never FAIL."""

    min_annual_periods: int = 5
    max_filing_age_days: int = 200
    market_cap_tolerance: float = 0.10  # EDGAR vs yfinance market cap, as a fraction
    min_price_sessions: int = 210
    stale_item_days: int = 200  # a line item this far behind the newest filing is dropped


class ValueClassificationCfg(_ValueModel):
    """Spec §6.4-6.5. Industry names are GICS sub-industries (the snapshot) and yfinance
    industries (names outside it)."""

    bank_industries: list[str] = Field(
        default_factory=lambda: [
            "Diversified Banks",
            "Regional Banks",
            "Banks - Diversified",
            "Banks - Regional",
            "Consumer Finance",
            "Investment Banking & Brokerage",
        ]
    )
    insurer_industries: list[str] = Field(
        default_factory=lambda: [
            "Property & Casualty Insurance",
            "Multi-line Insurance",
            "Reinsurance",
            "Life & Health Insurance",
            "Insurance - Property & Casualty",
            "Insurance - Diversified",
            "Insurance - Reinsurance",
            "Insurance - Specialty",
            "Insurance - Life",
        ]
    )
    combined_ratio_industries: list[str] = Field(
        default_factory=lambda: [
            "Property & Casualty Insurance",
            "Multi-line Insurance",
            "Reinsurance",
            "Insurance - Property & Casualty",
            "Insurance - Diversified",
            "Insurance - Reinsurance",
            "Insurance - Specialty",
        ]
    )
    reit_marker: str = "REIT"
    cyclical_industries: list[str] = Field(
        default_factory=lambda: [
            "Semiconductors",
            "Semiconductor Materials & Equipment",
            "Semiconductor Equipment & Materials",
            "Steel",
            "Copper",
            "Gold",
            "Commodity Chemicals",
            "Chemicals",
            "Fertilizers & Agricultural Chemicals",
            "Agricultural Inputs",
            "Integrated Oil & Gas",
            "Oil & Gas Exploration & Production",
            "Oil & Gas Equipment & Services",
            "Oil & Gas Refining & Marketing",
            "Oil & Gas Integrated",
            "Oil & Gas E&P",
            "Automobile Manufacturers",
            "Auto Manufacturers",
            "Homebuilding",
            "Residential Construction",
            "Construction Machinery & Heavy Transportation Equipment",
            "Agricultural & Farm Machinery",
            "Farm & Heavy Construction Machinery",
            "Passenger Airlines",
            "Airlines",
        ]
    )
    cyclical_fcf_margin_stdev_pts: float = 8.0
    preprofit_loss_years_min: int = 3  # net loss in this many of the last 5 years


class ValueHealthCfg(_ValueModel):
    """Spec §6.4, operating companies (the cyclical keys relax two counts, §6.4)."""

    piotroski_min: int = 6
    altman_z_min: float = 1.8
    profitable_years_min: int = 4
    fcf_positive_years_min: int = 3
    net_debt_to_ebitda_max: float = 3.0
    interest_coverage_min: float = 4.0
    beneish_m_max: float = -1.78
    dilution_max_pct: float = 3.0
    assumed_interest_rate: float = 0.08  # implied coverage when interest expense is untagged
    cyclical_profitable_years_min: int = 3
    cyclical_fcf_positive_years_min: int = 3


class ValueBankCfg(_ValueModel):
    """Spec §6.4, banks and insurers."""

    profitable_years_min: int = 4
    rote_median_min_pct: float = 10.0
    rote_stdev_max_pts: float = 4.0
    nco_multiple_max: float = 1.5
    require_cet1: bool = False
    cet1_min_pct: float = 6.5  # the 4.5% regulatory minimum + 2 points
    combined_ratio_max_pct: float = 100.0
    combined_ratio_years_min: int = 4


class ValueValuationCfg(_ValueModel):
    """Spec §6.5."""

    discount_rate_deep: float = 0.09
    discount_rate_growth: float = 0.08
    g_floor: float = 0.02
    terminal_growth: float = 0.025
    dcf_years: int = 10
    reverse_dcf_haircut: float = 0.7
    realised_cap_deep: float = 0.15
    realised_cap_growth: float = 0.20
    growth_sbc_share: float = 0.5
    terminal_value_max_share: float = 0.75
    # Run 2 Task 29 (operator ruling R-G1, 2026-11-19): an operating name whose TTM FCF margin (on
    # the list's SBC basis) is under this share of its own 5-year median margin takes the cyclical
    # path's base (the median margin x TTM revenue); 0 turns the reset off.
    ttm_margin_min_share: float = 0.5
    # O-G2 (operator, 2026-11-20): the reset needs a capex ramp too: the TTM capex / operating cash
    # flow at least this multiple of the name's own 5-year median ratio. No capex or OCF history, or
    # a non-positive OCF, means no reset.
    capex_ramp_min_ratio: float = 1.5

    @model_validator(mode="after")
    def _rates_above_growth(self) -> ValueValuationCfg:
        for name in ("discount_rate_deep", "discount_rate_growth"):
            if getattr(self, name) <= self.terminal_growth:
                raise ValueError(f"value valuation.{name} must exceed terminal_growth")
        if self.discount_rate_deep <= self.g_floor:
            raise ValueError("value valuation.discount_rate_deep must exceed g_floor")
        if self.dcf_years < 2:
            raise ValueError("value valuation.dcf_years must be at least 2")
        if not 0.0 <= self.ttm_margin_min_share <= 1.0:
            raise ValueError("value valuation.ttm_margin_min_share must be between 0 and 1")
        if self.capex_ramp_min_ratio < 0.0:
            raise ValueError("value valuation.capex_ramp_min_ratio must not be negative")
        return self


class ValueGrowthListCfg(_ValueModel):
    """Spec §6.0, the quality-growth entry rule."""

    revenue_cagr_min_pct: float = 10.0
    fcf_ps_cagr_min_pct: float = 10.0
    roic_median_min_pct: float = 15.0
    gross_margin_stdev_max_pts: float = 5.0


class ValueMarginCfg(_ValueModel):
    """Spec §6.0 and §9.6: the required margin of safety, in percent, by market regime."""

    deep_value: dict[MarketRegime, float] = Field(
        default_factory=lambda: dict(zip(_REGIMES, (25.0, 30.0, 35.0, 40.0), strict=True))
    )
    quality_growth: dict[MarketRegime, float] = Field(
        default_factory=lambda: dict(zip(_REGIMES, (10.0, 15.0, 20.0, 25.0), strict=True))
    )
    review_above_pct: float = 60.0

    @model_validator(mode="after")
    def _every_regime(self) -> ValueMarginCfg:
        for name in ("deep_value", "quality_growth"):
            missing = set(_REGIMES) - set(getattr(self, name))
            if missing:
                raise ValueError(f"value margin_of_safety.{name} lacks {sorted(missing)}")
        return self


class ValueTimingCfg(_ValueModel):
    """Spec §6.6."""

    earnings_window_sessions: int = 10
    recent_report_days: int = 70  # a report this recent dates the next one past the window
    rs_bottom_pct: float = 30.0
    low_lookback_sessions: int = 63
    new_low_window_sessions: int = 5


class ValueExitsCfg(_ValueModel):
    """Spec §7: the exit engine's three policies. Under ``rules:``, so every key is in the
    ruleset fingerprint: changing an exit, or the live policy, is a version bump (spec §7)."""

    live_policy: Literal["full", "value", "hold12"] = "value"  # pre-registered (revision 3)
    initial_stop_atr: float = 3.0  # full: average cost - 3 x ATR(14) ...
    initial_stop_max_pct: float = 15.0  # ... never wider than 15% below it
    arm_at_pct: float = 50.0  # full: arm the trail at entry + 50% of the way to fair value
    trail_atr: float = 3.0  # full: highest close since entry - 3 x ATR(14), never below cost
    trail_atr_after_half: float = 2.0  # ... tightened to 2 x ATR(14) once half is sold
    half_sell_pct: float = 50.0  # full and value: the share sold at the first close >= fair value
    peak_rsi_high: float = 75.0  # full: RSI(14) above this while armed ...
    peak_rsi_cross: float = 70.0  # ... then back below this sells the rest
    thesis_piotroski_max: int = 3  # every policy: F-score at or below this is a thesis exit
    thesis_altman_z_below: float = 1.8  # ... Altman Z below this (distress)
    thesis_fv_below_price_pct: float = 90.0  # ... fair value below 90% of the price, under SMA50
    catastrophe_stop_pct: float = 30.0  # value and hold12: close 30% below the average cost
    hold12_sessions: int = 252

    @model_validator(mode="after")
    def _sane(self) -> ValueExitsCfg:
        for name in ("initial_stop_max_pct", "arm_at_pct", "half_sell_pct"):
            if not 0.0 < getattr(self, name) <= 100.0:
                raise ValueError(f"value exits.{name} must be in (0, 100]")
        if not 0.0 < self.catastrophe_stop_pct < 100.0:
            raise ValueError("value exits.catastrophe_stop_pct must be in (0, 100)")
        if self.peak_rsi_cross >= self.peak_rsi_high:
            raise ValueError("value exits.peak_rsi_cross must be below peak_rsi_high")
        return self


_SECTOR_ETFS = {
    # GICS sectors (the snapshots) and yfinance's names (names outside them), SPDR sector ETFs.
    "Communication Services": "XLC",
    "Consumer Discretionary": "XLY",
    "Consumer Cyclical": "XLY",
    "Consumer Staples": "XLP",
    "Consumer Defensive": "XLP",
    "Energy": "XLE",
    "Financials": "XLF",
    "Financial Services": "XLF",
    "Health Care": "XLV",
    "Healthcare": "XLV",
    "Industrials": "XLI",
    "Information Technology": "XLK",
    "Technology": "XLK",
    "Materials": "XLB",
    "Basic Materials": "XLB",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
}


class ValueReevaluationCfg(_ValueModel):
    """Spec §7.1: when a held or shadow position's plan is re-evaluated, and how. Under
    ``rules:``, so every key is in the ruleset fingerprint (v3)."""

    abnormal_z: float = 3.0  # trigger 1: |one-session residual z| at or above this is Major
    raw_move_pct: float = 10.0  # ... the backstop when the history is too short for a z
    drift_z: float = 3.0  # trigger 2: |cumulative residual z| over drift_sessions, Minor
    drift_sessions: int = 5
    beta_sessions: int = 250  # the residual model's beta window (sessions before the day)
    sigma_sessions: int = 60  # the residual's standard deviation, prior sessions, day excluded
    min_history_sessions: int = 120  # fewer aligned returns than this: the raw backstop only
    sector_etfs: dict[str, str] = Field(default_factory=lambda: dict(_SECTOR_ETFS))
    fallback_etf: str = "SPY"  # a sector with no ETF in the map
    major_8k_items: list[str] = Field(default_factory=lambda: ["1.03", "3.01", "4.02"])
    minor_8k_items: list[str] = Field(
        default_factory=lambda: ["1.01", "2.01", "2.05", "2.06", "4.01", "5.02"]
    )
    news_multiple: float = 4.0  # trigger 5: 24-hour items at least 4 x the 30-day daily median
    news_min_items: int = 5  # ... and at least 5 items
    regime_states: list[MarketRegime] = Field(
        default_factory=lambda: [MarketRegime.STRESSED, MarketRegime.CRISIS]
    )
    quiet_days: int = 90  # trigger 8: this many days with no re-evaluation
    debounce_sessions: int = 3  # a trigger this close to an open re-evaluation joins it
    down_shock_atr: float = 0.5  # full only: the stop rises to the shock low - 0.5 x ATR before

    @model_validator(mode="after")
    def _sane(self) -> ValueReevaluationCfg:
        if min(self.abnormal_z, self.drift_z, self.raw_move_pct, self.news_multiple) <= 0:
            raise ValueError("value reevaluation thresholds must be positive")
        if self.drift_sessions < 2 or self.sigma_sessions < 10:
            raise ValueError("value reevaluation.drift_sessions >= 2, sigma_sessions >= 10")
        if self.min_history_sessions < self.sigma_sessions + 2:
            raise ValueError("value reevaluation.min_history_sessions must exceed sigma_sessions")
        if self.beta_sessions < self.min_history_sessions:
            raise ValueError("value reevaluation.beta_sessions must be >= min_history_sessions")
        if set(self.major_8k_items) & set(self.minor_8k_items):
            raise ValueError("value reevaluation: an 8-K item is either major or minor")
        if self.debounce_sessions < 0 or self.quiet_days < 1 or self.down_shock_atr < 0:
            raise ValueError("value reevaluation: debounce >= 0, quiet_days >= 1, shock ATR >= 0")
        return self


_KILL_BOUNDS: dict[str, tuple[float, float]] = {
    # spec §8.4: the menu's numeric predicates and the range Claude's threshold is held to
    "revenue_growth_below": (-30.0, 10.0),  # latest fiscal year's revenue growth, percent
    "net_debt_to_ebitda_above": (1.0, 6.0),
    "dilution_above": (1.0, 10.0),  # diluted share count growth, percent a year
    "gross_margin_below": (0.0, 90.0),  # latest fiscal year's gross margin, percent
}


class ValueClaudeRulesCfg(_ValueModel):
    """Spec §8.2 and §8.4: the bounds the scenario menu is built from (since v5 Claude chooses a
    letter and Python sets each scenario's drivers at a fixed quantile of these bounds; there is
    no clamp on the value and no 1.5x cap), the kill-trigger menu's threshold ranges and trigger
    6's nearness. Under ``rules:``, so every key is in the ruleset fingerprint. Growth and margins
    are fractions, like ``rules.valuation``; ``*_pts`` and ``*_pct`` are percent."""

    growth_floor: float = -0.10  # FCF/share growth, years 1-5: never below -10% ...
    growth_cap: float = 0.30  # ... never above 30% ...
    growth_over_realised: float = 0.05  # ... nor the realised 5-year CAGR + 5 points
    terminal_min: float = 0.0
    terminal_max: float = 0.025
    discount_max: float = 0.12  # the floor is the list's Python rate (rules.valuation)
    margin_band_pts: float = 5.0  # normalised FCF margin: +-5 points of the 5-year median
    rote_band_pts: float = 4.0  # banks and insurers: sustainable ROTE +-4 points of the median
    max_kill_triggers: int = 5
    kill_bounds: dict[str, tuple[float, float]] = Field(default_factory=lambda: dict(_KILL_BOUNDS))
    kill_near_pct: float = 10.0  # trigger 6: a predicate within 10% of its threshold

    @model_validator(mode="after")
    def _sane(self) -> ValueClaudeRulesCfg:
        if not self.growth_floor < 0 < self.growth_cap or self.growth_over_realised < 0:
            raise ValueError("value rules.claude: growth_floor < 0 < growth_cap")
        if not 0 <= self.terminal_min <= self.terminal_max < self.discount_max:
            raise ValueError("value rules.claude: 0 <= terminal_min <= terminal_max < discount_max")
        if self.margin_band_pts <= 0 or self.rote_band_pts <= 0:
            raise ValueError("value rules.claude: the margin and ROTE bands must be positive")
        if not 1 <= self.max_kill_triggers <= 8 or not 0 < self.kill_near_pct < 100:
            raise ValueError("value rules.claude: 1-8 kill triggers, kill_near_pct in (0, 100)")
        if set(self.kill_bounds) != set(_KILL_BOUNDS):
            raise ValueError(f"value rules.claude.kill_bounds keys are {sorted(_KILL_BOUNDS)}")
        if any(lo >= hi for lo, hi in self.kill_bounds.values()):
            raise ValueError("value rules.claude.kill_bounds: each low must be below its high")
        return self


class ValueRulesCfg(_ValueModel):
    """Every key that can change a verdict. Hashed into the ruleset fingerprint (spec §6.8)."""

    data_quality: ValueDataQualityCfg = Field(default_factory=ValueDataQualityCfg)
    classification: ValueClassificationCfg = Field(default_factory=ValueClassificationCfg)
    health: ValueHealthCfg = Field(default_factory=ValueHealthCfg)
    banks: ValueBankCfg = Field(default_factory=ValueBankCfg)
    valuation: ValueValuationCfg = Field(default_factory=ValueValuationCfg)
    quality_growth: ValueGrowthListCfg = Field(default_factory=ValueGrowthListCfg)
    margin_of_safety: ValueMarginCfg = Field(default_factory=ValueMarginCfg)
    timing: ValueTimingCfg = Field(default_factory=ValueTimingCfg)
    exits: ValueExitsCfg = Field(default_factory=ValueExitsCfg)
    reevaluation: ValueReevaluationCfg = Field(default_factory=ValueReevaluationCfg)
    claude: ValueClaudeRulesCfg = Field(default_factory=ValueClaudeRulesCfg)


class ValueUniverseCfg(_ValueModel):
    """Spec §6.1. The trading universe is ``universe.yaml``'s would_own + watchlist plus the
    trading snapshot; the evidence universe is the wider snapshot."""

    trading_snapshot: str = "config/value_universe.csv"
    evidence_snapshot: str = "config/value_evidence_universe.csv"
    share_class_primary: dict[str, str] = Field(
        default_factory=lambda: {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA"}
    )
    # Names the operator adds by hand to the TRADING list (W-13). Scored by every Python gate
    # like any trading name; not part of the hashed `rules:`.
    extra_names: list[str] = Field(default_factory=list)

    @field_validator("extra_names", mode="before")
    @classmethod
    def _clean_extra_names(cls, v: Any) -> Any:
        if v is None:
            return []
        if not isinstance(v, list):
            return v
        seen: list[str] = []
        for item in v:
            name = str(item).strip().upper()
            if name and name not in seen:
                seen.append(name)
        return seen


class ValueTickerFileCfg(_ValueModel):
    """Spec §6.9."""

    follow_days: int = 30
    mos_band_pts: float = 5.0  # a history row when the margin of safety crosses a band
    fair_value_change_pct: float = 1.0  # ... or fair value moves by more than this


class ValueResearchSweepCfg(_ValueModel):
    """The research worker's nightly enqueue of every value name's filings and bars."""

    enabled: bool = True
    hour_et: int = 2


class ValueServiceCfg(_ValueModel):
    """The value process (``scripts/run_value.py``, Part 2): no IBKR connection, no clientId."""

    run_hour_et: int = 6  # score once the research worker's 02:00 sweep has drained
    poll_seconds: int = 600  # how often the process checks whether a new session has closed
    market_facts_workers: int = 4  # parallel yfinance reads for market cap and earnings
    min_filings_coverage_pct: float = 90.0  # wait until the sweep has filed this share of names

    @model_validator(mode="after")
    def _sane(self) -> ValueServiceCfg:
        if not 0 <= self.run_hour_et <= 23:
            raise ValueError("value service.run_hour_et must be 0-23")
        if not 0.0 <= self.min_filings_coverage_pct <= 100.0:
            raise ValueError("value service.min_filings_coverage_pct must be 0-100")
        if self.poll_seconds < 30 or self.market_facts_workers < 1:
            raise ValueError("value service.poll_seconds >= 30 and market_facts_workers >= 1")
        return self


class ValueTelegramCfg(_ValueModel):
    """Part 6: the value process's command poll and its nightly digest (rulings 7, 13)."""

    commands_poll_seconds: int = 15
    digest_enabled: bool = True
    no_progress_months: int = (
        9  # a review card: held this long, never past entry + 10% of the way to fair value
    )
    fv_drop_pct: float = (
        10.0  # a review card: fair value down this much since entry while the price is not
    )

    @model_validator(mode="after")
    def _sane(self) -> ValueTelegramCfg:
        if not 5 <= self.commands_poll_seconds <= 300:
            raise ValueError("value telegram.commands_poll_seconds must be 5-300")
        return self


class ValuePromptNoteCfg(_ValueModel):
    """Part 6, ruling 9: the VALUE NOTE in the wheel's trade review, roll review and /scan NAME."""

    enabled: bool = True


class ValueClaudeModelsCfg(_ValueModel):
    """Spec §8.5: a model per call kind; "" = ``claude.model``. A cheaper model takes a kind only
    after it passes the blinded claim-level audit, recorded in STATUS.md."""

    verdict: str = ""
    filing: str = ""
    review: str = ""


class ValueClaudeBreakerCfg(_ValueModel):
    """Spec §8.2's breaker: over the last ``sessions`` nightly runs, Claude's READY count above
    ``ready_multiple`` x the baseline's (and at least ``min_ready``), or its extreme letters (A or
    E) above ``extreme_share_max`` of the trading universe's letters (at least ``min_values`` of
    them; Run 2 Track V, ruling R-G5, replacing the cap-binding leg), stops Claude's verdict
    applying until the operator resets it (``python -m scripts.value_claude --reset-breaker``)."""

    sessions: int = 20
    ready_multiple: float = 3.0
    min_ready: int = 5  # a handful of READYs never trips it while the baseline has none
    extreme_share_max: float = 0.35  # A or E above this share of the letters trips it
    min_values: int = 8  # the extreme share is read over at least this many letters
    # Retired with the 1.5x cap in v5 and read by nothing; kept so a private value.yaml copied
    # from the v4 example still loads (``_ValueModel`` refuses unknown keys).
    clamp_rate_pct: float = 25.0

    @model_validator(mode="after")
    def _share(self) -> ValueClaudeBreakerCfg:
        if not 0.0 < self.extreme_share_max <= 1.0:
            raise ValueError("value claude.breaker.extreme_share_max must be in (0, 1]")
        return self


def _outside_repo(v: str, key: str) -> str:
    p = Path(v).expanduser()
    if not p.is_absolute():
        raise ValueError(f"{key} must be absolute or start with ~")
    if p.resolve() == ROOT or ROOT in p.resolve().parents:
        raise ValueError(f"{key} must be outside the repo: claude would load the repo's CLAUDE.md")
    return v


class ValueClaudeCfg(_ValueModel):
    """Spec §8: Claude as the analyst (``src/value_ai/``). Operational keys, not rules: they
    decide when Claude reads and whether its verdict applies, never how a number is computed."""

    enabled: bool = False  # Claude reads spend the subscription's tokens: on by the operator
    apply_live: bool = False  # live: Claude's verdict and fair value are recorded, not applied
    ollama_fallback: bool = False  # an Ollama reply is stored labelled, never effective
    workdir: str = "~/.cache/ibkr-value-ai"  # outside the repo (cli.build_cmd's rule)
    models: ValueClaudeModelsCfg = Field(default_factory=ValueClaudeModelsCfg)
    effort: Literal["", "low", "medium", "high", "xhigh", "max"] = ""
    timeout_seconds: float = 240.0
    filing_timeout_seconds: float = 420.0
    standard_reads_per_day: int = 15
    deep_reads_per_day: int = 3
    top_per_list: int = 15  # the automatic set: the top healthy names per list (trading)
    stale_fv_pct: float = 5.0  # Python's fair value moved more than this: re-read the name
    max_age_days: int = 30  # a verdict older than this is re-read when the budget allows
    max_headlines: int = 12
    breaker: ValueClaudeBreakerCfg = Field(default_factory=ValueClaudeBreakerCfg)

    @field_validator("workdir")
    @classmethod
    def _workdir_outside_repo(cls, v: str) -> str:
        return _outside_repo(v, "value claude.workdir")

    @model_validator(mode="after")
    def _sane(self) -> ValueClaudeCfg:
        if self.timeout_seconds <= 0 or self.filing_timeout_seconds <= 0:
            raise ValueError("value claude: timeouts must be positive")
        if min(self.standard_reads_per_day, self.deep_reads_per_day, self.top_per_list) < 0:
            raise ValueError("value claude: budgets must be >= 0")
        if self.stale_fv_pct <= 0 or self.max_age_days < 1 or self.max_headlines < 0:
            raise ValueError("value claude: stale_fv_pct > 0, max_age_days >= 1")
        return self


class ValueTiersCfg(_ValueModel):
    """Spec §9.5 (§6.0's table): size by the effective margin of safety, per list. Each row is
    (margin from, in percent; size, in percent of the book's ceiling); the highest row the margin
    reaches applies, below the first row nothing is bought."""

    deep_value: list[tuple[float, float]] = Field(
        default_factory=lambda: [(25.0, 3.0), (35.0, 5.0), (45.0, 8.0)]
    )
    quality_growth: list[tuple[float, float]] = Field(
        default_factory=lambda: [(10.0, 3.0), (20.0, 5.0), (30.0, 8.0)]
    )

    @model_validator(mode="after")
    def _sane(self) -> ValueTiersCfg:
        for rows in (self.deep_value, self.quality_growth):
            froms = [f for f, _ in rows]
            if not rows or froms != sorted(froms) or any(not 0 < s <= 100 for _, s in rows):
                raise ValueError("value book.tiers: rows ascend by margin; sizes in (0, 100]")
        return self


class ValueReleaseCfg(_ValueModel):
    """Capital release (operator, 2026-10-30; spec revision 4): when a valid value buy cannot be
    funded, the wheel closes cash-secured puts at breakeven or better (never at a loss),
    preferring those at least ``preferred_profit_pct`` of max profit captured, fewest closes that
    release enough. Deterministic; the Rules Engine gates each close twice."""

    enabled: bool = True
    min_profit_pct: float = 0.0  # breakeven: the close never realises a loss
    preferred_profit_pct: float = 25.0
    max_closes_per_request: int = 3
    max_closes_per_day: int = 4
    max_release_pct_per_day: float = 10.0  # collateral released per ET day, % of net liq
    request_ttl_hours: float = 30.0  # a request not funded by then lapses
    cooldown_days: int = 3  # after a lapsed request, none for that name for this long
    max_spread_pct: float = 25.0  # a quote wider than this (of the mid) is not closed into

    @model_validator(mode="after")
    def _sane(self) -> ValueReleaseCfg:
        if self.min_profit_pct < 0:
            raise ValueError("value book.release.min_profit_pct must be >= 0: never at a loss")
        if self.preferred_profit_pct < self.min_profit_pct:
            raise ValueError("value book.release.preferred_profit_pct >= min_profit_pct")
        if min(self.max_closes_per_request, self.max_closes_per_day) < 1:
            raise ValueError("value book.release: at least one close")
        return self


class ValueBookCfg(_ValueModel):
    """Stage 3, money in paper (spec §9 as amended by revision 4, 2026-10-30): the value book holds
    **no cash back**. Its caps are ceilings on what it may hold, not reservations; a valid buy that
    cannot be funded asks the wheel to release capital. Risk configuration, not rules: nothing here
    changes a verdict, so it is outside the ruleset hash."""

    enabled: bool = False  # no order of any kind without it; paper only whatever it says
    ceiling_pct_of_net_liq: float = 30.0  # the book's cost at most this share of net liq
    name_cap_pct: float = 8.0  # of the ceiling, per name
    max_positions: int = 20
    max_list_share_pct: float = 70.0  # of the ceiling, per list
    tiers: ValueTiersCfg = Field(default_factory=ValueTiersCfg)
    tranches: int = 3
    tranche_min_sessions: int = 5  # sessions between two tranches of one name
    illiquid_adv_pct: float = 1.0  # a position above this share of 20-day dollar volume
    trend_brake_ceiling_pct: float = 50.0  # SPY under its 10-month SMA: entries stop, ceiling x
    drawdown_stop_pct: float = 15.0  # the book down this far from its high: entries stop
    drawdown_trim_pct: float = 25.0  # ... this far: a tap-only proposal to trim to half
    quote_max_age_seconds: float = 30.0  # a send-time quote older than this is stale
    cycle_minutes: int = 15  # the RTH cycle: reconcile, send, fund
    proposal_ttl_hours: float = 30.0  # a proposal not acted on by then expires
    attribution_grace_hours: float = 36.0  # unexplained shares older than this freeze the name
    fill_timeout_seconds: float = 120.0
    release: ValueReleaseCfg = Field(default_factory=ValueReleaseCfg)

    @model_validator(mode="after")
    def _sane(self) -> ValueBookCfg:
        if not 0 < self.ceiling_pct_of_net_liq <= 100:
            raise ValueError("value book.ceiling_pct_of_net_liq must be in (0, 100]")
        if not 0 < self.name_cap_pct <= 100 or not 0 < self.max_list_share_pct <= 100:
            raise ValueError("value book: name_cap_pct and max_list_share_pct in (0, 100]")
        if self.max_positions < 1 or self.tranches < 1 or self.cycle_minutes < 1:
            raise ValueError("value book: max_positions, tranches, cycle_minutes >= 1")
        if not self.drawdown_stop_pct < self.drawdown_trim_pct:
            raise ValueError("value book: drawdown_stop_pct < drawdown_trim_pct")
        return self


class ValueCfg(_ValueModel):
    """The value book (config/value.yaml). Parts 1-4: the scorecard, the shadow record, its
    re-evaluations and Claude as the analyst; nothing that trades."""

    ruleset_version: str = "v5"
    db_url: str = "sqlite:///data/value.db"
    universe: ValueUniverseCfg = Field(default_factory=ValueUniverseCfg)
    ticker_file: ValueTickerFileCfg = Field(default_factory=ValueTickerFileCfg)
    research_sweep: ValueResearchSweepCfg = Field(default_factory=ValueResearchSweepCfg)
    service: ValueServiceCfg = Field(default_factory=ValueServiceCfg)
    rules: ValueRulesCfg = Field(default_factory=ValueRulesCfg)
    claude: ValueClaudeCfg = Field(default_factory=ValueClaudeCfg)
    book: ValueBookCfg = Field(default_factory=ValueBookCfg)
    telegram: ValueTelegramCfg = Field(default_factory=ValueTelegramCfg)
    prompt_note: ValuePromptNoteCfg = Field(default_factory=ValuePromptNoteCfg)


class _KeyedCfg(BaseModel):
    """A config block whose YAML keys are listed by name in ``KEYS``.

    ``risk_limits.yaml`` is an untyped dict, so a mistyped tunable (``vol_cautios``) would be
    dropped by pydantic and leave the shipped default quietly in force, which for a limit that
    shrinks position sizes means the operator believes a limit is set when it is not. A block
    that subclasses this refuses a key it does not list, at first use. ``KEYS`` must equal the
    model's fields (``tests/test_regime_classifier.py`` asserts it); it is also what lets
    ``tests/test_config_keys.py`` see that every YAML key is read.
    """

    KEYS: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="before")
    @classmethod
    def _reject_unknown_keys(cls, data: Any) -> Any:
        if isinstance(data, dict) and cls.KEYS:
            unknown = sorted(str(k) for k in data if k not in cls.KEYS)
            if unknown:
                raise ValueError(f"unknown key(s) {unknown}; the keys here are {list(cls.KEYS)}")
        return data


_DEFAULT_REGIME_BUDGET: dict[MarketRegime, float] = {
    MarketRegime.NORMAL: 1.0,
    MarketRegime.CAUTIOUS: 0.7,
    MarketRegime.STRESSED: 0.4,
    MarketRegime.CRISIS: 0.1,
}
_DEFAULT_INDEX_1X_BUDGET: dict[MarketRegime, float] = {
    MarketRegime.NORMAL: 1.0,
    MarketRegime.CAUTIOUS: 1.0,
    MarketRegime.STRESSED: 0.8,
    MarketRegime.CRISIS: 0.5,
}
_DEFAULT_REGIME_PER_TRADE: dict[MarketRegime, float] = {
    MarketRegime.NORMAL: 1.0,
    MarketRegime.CAUTIOUS: 0.6,
    MarketRegime.STRESSED: 0.3,
    MarketRegime.CRISIS: 0.1,
}
_DEFAULT_REGIME_DAILY: dict[MarketRegime, int | None] = {
    MarketRegime.NORMAL: None,
    MarketRegime.CAUTIOUS: 6,
    MarketRegime.STRESSED: 3,
    MarketRegime.CRISIS: 1,
}
# Guaranteed lots per governing index per ET day past a full scaled budget (spec decision 31).
_DEFAULT_REGIME_FLOOR: dict[MarketRegime, int] = {
    MarketRegime.NORMAL: 0,
    MarketRegime.CAUTIOUS: 2,
    MarketRegime.STRESSED: 1,
    MarketRegime.CRISIS: 1,
}


def _fill_regimes(v: Any, default: dict[MarketRegime, Any]) -> Any:
    """Before-validator body: the regimes the YAML omitted take their shipped default."""
    if v is None:
        return dict(default)
    if isinstance(v, dict):
        merged: dict[Any, Any] = {k.value: val for k, val in default.items()}
        merged.update(v)
        return merged
    return v


class RegimeCspCfg(_KeyedCfg):
    """CSP limits per market regime (config/risk_limits.yaml -> regime.csp)."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "budget_multiplier",
        "budget_multiplier_by_class",
        "per_trade_fraction",
        "max_new_per_day",
        "floor_new_per_day",
    )

    budget_multiplier: dict[MarketRegime, float] = Field(
        default_factory=lambda: dict(_DEFAULT_REGIME_BUDGET)
    )
    # Budget multipliers by tail class (risk-envelope Task 24, spec §3.8, ruling E10): the one class
    # is ``index_1x`` (``portfolio.broad_index_etfs``), whose puts are cut less in stress. Applied
    # only while the ``index_1x`` switch is on; recorded as ``index_1x_record`` while it is off.
    budget_multiplier_by_class: dict[str, dict[MarketRegime, float]] = Field(
        default_factory=lambda: {"index_1x": dict(_DEFAULT_INDEX_1X_BUDGET)}
    )
    per_trade_fraction: dict[MarketRegime, float] = Field(
        default_factory=lambda: dict(_DEFAULT_REGIME_PER_TRADE)
    )
    max_new_per_day: dict[MarketRegime, int | None] = Field(
        default_factory=lambda: dict(_DEFAULT_REGIME_DAILY)
    )
    floor_new_per_day: dict[MarketRegime, int] = Field(
        default_factory=lambda: dict(_DEFAULT_REGIME_FLOOR)
    )

    @field_validator("floor_new_per_day", mode="before")
    @classmethod
    def _fill_floor(cls, v: Any) -> Any:
        return _fill_regimes(v, _DEFAULT_REGIME_FLOOR)

    @field_validator("floor_new_per_day")
    @classmethod
    def _floor_non_negative(cls, v: dict[MarketRegime, int]) -> dict[MarketRegime, int]:
        for regime, value in v.items():
            if value < 0:
                raise ValueError(f"regime.csp.floor_new_per_day[{regime.value}] must be >= 0")
        return v

    @field_validator("budget_multiplier", mode="before")
    @classmethod
    def _fill_budget(cls, v: Any) -> Any:
        return _fill_regimes(v, _DEFAULT_REGIME_BUDGET)

    @field_validator("budget_multiplier_by_class", mode="before")
    @classmethod
    def _fill_classes(cls, v: Any) -> Any:
        out: dict[str, Any] = {"index_1x": dict(_DEFAULT_INDEX_1X_BUDGET)}
        if isinstance(v, dict):
            for name, mapping in v.items():
                if name != "index_1x":
                    raise ValueError(
                        f"regime.csp.budget_multiplier_by_class: unknown class {name!r} "
                        "(the only class is index_1x)"
                    )
                out[name] = _fill_regimes(mapping, _DEFAULT_INDEX_1X_BUDGET)
        return out

    @field_validator("budget_multiplier_by_class")
    @classmethod
    def _class_fraction_valid(
        cls, v: dict[str, dict[MarketRegime, float]]
    ) -> dict[str, dict[MarketRegime, float]]:
        for name, mapping in v.items():
            for regime, value in mapping.items():
                if not (0.0 <= value <= 1.0):
                    raise ValueError(
                        f"regime.csp.budget_multiplier_by_class.{name}[{regime.value}] must be "
                        f"between 0 and 1; it is {value}"
                    )
        return v

    @field_validator("per_trade_fraction", mode="before")
    @classmethod
    def _fill_fraction(cls, v: Any) -> Any:
        return _fill_regimes(v, _DEFAULT_REGIME_PER_TRADE)

    @field_validator("max_new_per_day", mode="before")
    @classmethod
    def _fill_daily(cls, v: Any) -> Any:
        return _fill_regimes(v, _DEFAULT_REGIME_DAILY)

    @field_validator("budget_multiplier", "per_trade_fraction")
    @classmethod
    def _fraction_in_unit_interval(cls, v: dict[MarketRegime, float]) -> dict[MarketRegime, float]:
        for regime, value in v.items():
            if not (0.0 <= value <= 1.0):
                raise ValueError(
                    f"regime.csp fractions must be between 0 and 1; {regime.value} is {value}"
                )
        return v

    @field_validator("max_new_per_day")
    @classmethod
    def _daily_limit_non_negative(
        cls, v: dict[MarketRegime, int | None]
    ) -> dict[MarketRegime, int | None]:
        for regime, value in v.items():
            if value is not None and value < 0:
                raise ValueError(f"regime.csp.max_new_per_day[{regime.value}] must be >= 0")
        return v


class RegimeIndexIntradayCfg(_KeyedCfg):
    """Day-move escalation thresholds for one index, in percent (negative numbers)."""

    KEYS: ClassVar[tuple[str, ...]] = ("stressed", "crisis")

    stressed: float
    crisis: float

    @model_validator(mode="after")
    def _ordered(self) -> RegimeIndexIntradayCfg:
        if not (self.crisis <= self.stressed <= 0):
            raise ValueError(
                "regime.thresholds.intraday: need crisis <= stressed <= 0 "
                f"(got stressed {self.stressed}, crisis {self.crisis})"
            )
        return self


class RegimeIntradayCfg(_KeyedCfg):
    """Intraday escalation: an index's move on the day, or the live VIX (spec section 4)."""

    KEYS: ClassVar[tuple[str, ...]] = ("SPY", "QQQ", "vix_stressed", "vix_crisis")

    SPY: RegimeIndexIntradayCfg = Field(
        default_factory=lambda: RegimeIndexIntradayCfg(stressed=-2.0, crisis=-3.5)
    )
    QQQ: RegimeIndexIntradayCfg = Field(
        default_factory=lambda: RegimeIndexIntradayCfg(stressed=-2.5, crisis=-4.0)
    )
    vix_stressed: float = 30.0
    vix_crisis: float = 40.0


class RegimeThresholdsCfg(_KeyedCfg):
    """Classifier thresholds (config/risk_limits.yaml -> regime.thresholds)."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "vol_cautious",
        "vol_stressed",
        "vol_crisis",
        "vol_pct_cautious",
        "vol_pct_min_vol",
        "term_stressed",
        "term_crisis",
        "slow_drawdown_pct",
        "slow_ret_1m_pct",
        "ease_contango_days",
        "min_days_in_regime",
        "ease_max_notches",
        "intraday",
    )

    vol_cautious: float = 22.0  # VIX close, both indices (ruling 15)
    vol_stressed: float = 28.0
    vol_crisis: float = 36.0
    # The 1-year percentile counts only at the 90th percentile AND a VIX of at least
    # ``vol_pct_min_vol`` (ruling 39: the 80th fired at a VIX of 20.0 after a calm year).
    vol_pct_cautious: float = 90.0
    vol_pct_min_vol: float = 20.0
    term_stressed: float = 1.00  # VIX/VIX3M at or above: backwardation -> at least stressed
    term_crisis: float = 1.10
    slow_drawdown_pct: float = 10.0  # slow signals may add at most one notch
    slow_ret_1m_pct: float = -5.0
    ease_contango_days: int = 3
    min_days_in_regime: int = 2
    # How far one easing step may go toward the day's classification (2026-11-12: one notch at a
    # time held a crisis base for a week after the VIX was back to 19 and the curve in contango).
    ease_max_notches: int = 1
    intraday: RegimeIntradayCfg = Field(default_factory=RegimeIntradayCfg)

    @model_validator(mode="after")
    def _ordered(self) -> RegimeThresholdsCfg:
        if not (self.vol_cautious <= self.vol_stressed <= self.vol_crisis):
            raise ValueError("regime.thresholds: need vol_cautious <= vol_stressed <= vol_crisis")
        if self.term_stressed > self.term_crisis:
            raise ValueError("regime.thresholds: need term_stressed <= term_crisis")
        if self.ease_max_notches < 1:
            raise ValueError("regime.thresholds: ease_max_notches must be >= 1")
        if self.ease_contango_days < 0 or self.min_days_in_regime < 0:
            raise ValueError("regime.thresholds: day counts must be >= 0")
        return self


# The ladder's minimum gap below the last lot, in percent, per market regime (spec section 6).
_DEFAULT_LADDER_GAP: dict[MarketRegime, float] = {
    MarketRegime.NORMAL: 5.0,
    MarketRegime.CAUTIOUS: 5.0,
    MarketRegime.STRESSED: 5.0,
    MarketRegime.CRISIS: 7.0,
}


class RegimeLadderCfg(_KeyedCfg):
    """The scale-in ladder (config/risk_limits.yaml -> regime.ladder, spec section 6).

    Under the ladder a further CSP lot on a name is accepted only once the price has fallen
    into a zone worked out from the name's own technicals. It applies to a name when its market
    regime is one of ``regimes`` or a name-level trigger holds (a sharp fall of the name, a
    near-the-money short put on it, a recent loss exit on it).
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "regimes",
        "min_gap_pct",
        "min_gap_atr",
        "band_atr",
        "broken_atr",
        "anchor_survival_days",
        "name_drawdown_atr",
        "name_drawdown_sessions",
        "recovery_closes",
        "near_money_atr",
        "loss_exit_same_day_block",
    )

    regimes: list[MarketRegime] = Field(
        default_factory=lambda: [MarketRegime.STRESSED, MarketRegime.CRISIS]
    )
    min_gap_pct: dict[MarketRegime, float] = Field(
        default_factory=lambda: dict(_DEFAULT_LADDER_GAP)
    )
    min_gap_atr: float = 1.5
    band_atr: float = 0.5
    broken_atr: float = 1.0
    anchor_survival_days: int = 5
    name_drawdown_atr: float = 2.5  # drawdown from the recent high, in ATRs
    name_drawdown_sessions: int = 10
    recovery_closes: int = 2  # counted only after the anchor lot's fill date (ruling 37)
    near_money_atr: float = 0.5  # a short put with spot <= strike + this x ATR fires the ladder
    loss_exit_same_day_block: bool = True

    @field_validator("min_gap_pct", mode="before")
    @classmethod
    def _fill_gap(cls, v: Any) -> Any:
        return _fill_regimes(v, _DEFAULT_LADDER_GAP)

    @field_validator("min_gap_pct")
    @classmethod
    def _gap_positive(cls, v: dict[MarketRegime, float]) -> dict[MarketRegime, float]:
        for regime, value in v.items():
            if not (0.0 < value < 100.0):
                raise ValueError(f"regime.ladder.min_gap_pct[{regime.value}] must be in (0, 100)")
        return v

    @model_validator(mode="after")
    def _sane(self) -> RegimeLadderCfg:
        for name in (
            "min_gap_atr",
            "band_atr",
            "broken_atr",
            "name_drawdown_atr",
            "near_money_atr",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"regime.ladder.{name} must be >= 0")
        if self.anchor_survival_days < 0 or self.recovery_closes < 1:
            raise ValueError(
                "regime.ladder: anchor_survival_days must be >= 0 and recovery_closes >= 1"
            )
        if self.name_drawdown_sessions < 2:
            raise ValueError("regime.ladder.name_drawdown_sessions must be >= 2")
        return self


class RegimeBottomingCfg(_KeyedCfg):
    """The bottoming signal (config/risk_limits.yaml -> regime.bottoming, spec section 6b).

    A deterministic sign that a bottom is forming eases one notch: an index's regime at the
    market level, a single lot at the current zone at the name level. ``signal_delta_max`` must
    stay above the strategy's ``delta_min`` or no lot could ever pass (`get_regime_cfg` checks).
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "vix_spike_pct",
        "spike_sessions",
        "off_peak_pct",
        "rsi_oversold",
        "rsi_lookback",
        "signal_delta_max",
        "signal_lot_every_sessions",
    )

    vix_spike_pct: float = 25.0  # the VIX rose at least this much from its window low to its peak
    spike_sessions: int = 10
    off_peak_pct: float = 15.0  # live VIX at least this far below the spike peak
    rsi_oversold: float = 30.0
    rsi_lookback: int = 5
    signal_delta_max: float = 0.25  # must exceed cash_secured_put.delta_min (checked at load)
    signal_lot_every_sessions: int = 3

    @model_validator(mode="after")
    def _sane(self) -> RegimeBottomingCfg:
        if self.vix_spike_pct <= 0 or not (0 < self.off_peak_pct < 100):
            raise ValueError("regime.bottoming: vix_spike_pct > 0 and 0 < off_peak_pct < 100")
        if self.spike_sessions < 3 or self.rsi_lookback < 1 or self.signal_lot_every_sessions < 1:
            raise ValueError(
                "regime.bottoming: spike_sessions >= 3, rsi_lookback >= 1, "
                "signal_lot_every_sessions >= 1"
            )
        if not (0 < self.signal_delta_max < 1):
            raise ValueError("regime.bottoming.signal_delta_max must be in (0, 1)")
        return self


_DEFAULT_TECH_LINKED = [
    "QQQ",
    "TQQQ",
    "SMH",
    "SOXX",
    "SOXL",
    "NVDA",
    "AMD",
    "AVGO",
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "META",
    "PLTR",
    "MAGS",
    "HACK",
    "IGV",
    "CRWD",
    "NBIS",
    "IONQ",
    "RGTI",
    "BABA",
    "TSLL",
    "MARA",
]


class LesTiersCfg(_KeyedCfg):
    """The Leveraged Entry Signal's tiers, as a leverage-weighted share of net liquidation (L4).

    ``pullback`` 3.0 and ``washout`` 6.0 are what `analytics.leveraged_entry.les_signal` returns;
    ``below_trend`` 1.5 is applied by the sleeve only on the bottoming path below the 200-day
    (Task 23), never by the signal.
    """

    KEYS: ClassVar[tuple[str, ...]] = ("pullback", "washout", "below_trend")

    pullback: float = Field(default=3.0, ge=0)
    washout: float = Field(default=6.0, ge=0)
    below_trend: float = Field(default=1.5, ge=0)


class LesCfg(_KeyedCfg):
    """The Leveraged Entry Signal (``regime.leveraged_entry``; risk-envelope Task 10a, ruling L1).

    ``governing`` maps each leveraged ETF to the unleveraged index the signal is computed on.
    ``trend`` = close above its ``sma_trend``-day average; ``pullback`` = trend and (RSI(``rsi_n``)
    under ``rsi_max`` or close under the ``sma_pullback``-day average); ``washout`` = pullback and the
    Nasdaq-100 breadth oscillator at or under ``washout_osc`` on any of the last ``washout_sessions``
    sessions; ``trend break`` = ``break_closes`` consecutive closes under the 200-day. ``pace_sessions``
    (one LES buy per ETF per that many sessions) is read by the share buys (Task 32a);
    ``source_gap_flag`` is the RANA-point gap at which the two breadth sources are flagged.
    ``pullback_only`` lists governed ETFs with no washout tier (the breadth count is the Nasdaq-100's,
    so it says nothing about LABU's XBI): their signal has the trend and pullback legs only.
    Record only: the signal is stored by the EOD run and nothing trades on it yet.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "governing",
        "pullback_only",
        "sma_trend",
        "sma_pullback",
        "rsi_n",
        "rsi_max",
        "washout_osc",
        "washout_sessions",
        "tiers",
        "break_closes",
        "pace_sessions",
        "source_gap_flag",
    )

    governing: dict[str, str] = Field(default_factory=lambda: {"TQQQ": "QQQ", "SOXL": "SOXX"})
    # W-12 (2026-12-23): leveraged ETFs whose index has no Nasdaq-100 breadth washout leg (LABU on
    # XBI): pullback and trend legs only. Every entry must be a key of ``governing``.
    pullback_only: list[str] = Field(default_factory=list)
    sma_trend: int = Field(default=200, ge=2)
    sma_pullback: int = Field(default=50, ge=2)
    rsi_n: int = Field(default=2, ge=2)
    rsi_max: float = Field(default=5.0, gt=0, lt=100)
    washout_osc: float = -40.0
    washout_sessions: int = Field(default=5, ge=1)
    tiers: LesTiersCfg = Field(default_factory=LesTiersCfg)
    break_closes: int = Field(default=2, ge=1)
    pace_sessions: int = Field(default=3, ge=1)
    source_gap_flag: float = Field(default=10.0, gt=0)

    @field_validator("governing")
    @classmethod
    def _upper(cls, v: dict[str, str]) -> dict[str, str]:
        return {str(k).upper(): str(s).upper() for k, s in v.items()}

    @field_validator("pullback_only")
    @classmethod
    def _upper_pullback_only(cls, v: list[str]) -> list[str]:
        return [str(s).upper() for s in v]

    @model_validator(mode="after")
    def _pullback_only_is_governed(self) -> LesCfg:
        ungoverned = sorted(set(self.pullback_only) - set(self.governing))
        if ungoverned:
            raise ValueError(
                f"regime.leveraged_entry.pullback_only names {ungoverned}, "
                "which are not keys of regime.leveraged_entry.governing"
            )
        return self


class RegimeCfg(_KeyedCfg):
    """The deterministic market regime and what it does to CSP sizing (spec sections 4-5).

    Lives in ``config/risk_limits.yaml -> regime:`` (the risk dict itself stays untyped) and is
    parsed by :func:`get_regime_cfg`. A missing block means the shipped defaults.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "enabled",
        "tech_linked",
        "csp",
        "thresholds",
        "ladder",
        "bottoming",
        "leveraged_entry",
    )

    enabled: bool = True
    # Names governed by the stricter of the SPY and QQQ regimes. An explicit list: the sector
    # tags misclassify e.g. TSLL (consumer) and MARA (crypto). File-only, out of reach of the web.
    tech_linked: list[str] = Field(default_factory=lambda: list(_DEFAULT_TECH_LINKED))
    csp: RegimeCspCfg = Field(default_factory=RegimeCspCfg)
    thresholds: RegimeThresholdsCfg = Field(default_factory=RegimeThresholdsCfg)
    ladder: RegimeLadderCfg = Field(default_factory=RegimeLadderCfg)
    bottoming: RegimeBottomingCfg = Field(default_factory=RegimeBottomingCfg)
    leveraged_entry: LesCfg = Field(default_factory=LesCfg)

    @field_validator("tech_linked")
    @classmethod
    def _upper(cls, v: list[str]) -> list[str]:
        return [str(s).upper() for s in v]


# The leverage multiples the tiers below are defined for (the YAML keys are ints; compared as
# strings here so a mistyped "x3" or 4 fails with a clear message).
_LEVERAGE_FACTORS: tuple[str, ...] = ("2", "3")
_LEVERAGE_TIERS: tuple[str, ...] = ("calm", "stressed")
_DEFAULT_LEVERAGE_FRACTION: dict[str, dict[int, float]] = {
    "calm": {2: 0.8, 3: 0.6},
    "stressed": {2: 0.5, 3: 0.3},
}
# The shipped map of leveraged ETF -> daily leverage. A leveraged name in universe.yaml's
# `leveraged_etfs` that is missing from the operator's map is treated as 3x (the strictest).
_DEFAULT_LEVERAGE: dict[str, int] = {
    "TQQQ": 3,
    "UPRO": 3,
    "SOXL": 3,
    "DPST": 3,
    "LABU": 3,
    "TSLL": 2,
}


def _leveraged_fraction_defaults() -> dict[Literal["calm", "stressed"], dict[int, float]]:
    return {
        "calm": dict(_DEFAULT_LEVERAGE_FRACTION["calm"]),
        "stressed": dict(_DEFAULT_LEVERAGE_FRACTION["stressed"]),
    }


class LeveragedSleeveCfg(_KeyedCfg):
    """The leveraged-ETF drawdown sleeve's own windows (``leveraged_sizing.sleeve``; risk-envelope
    Task 23, spec §3.5, rulings E7 and L1-L4).

    ``dte`` and ``delta`` are the sleeve's DTE and absolute-delta windows, replacing the cash-secured
    put's own bands for a sleeve lot (the recommended 0.15-0.20 sits under ``cash_secured_put.
    delta_min``, so each is checked on its own: ``0 < lo < hi < 1``). ``sigma_drawdown`` and
    ``iv_rank_min`` are conditions 2 and 3, which apply only on the below-200-day path;
    ``every_sessions`` is the pace (one lot per name per that many sessions) and ``max_open_lots`` the
    number of sleeve puts that may be open at once. The size cap is the LES tier (``regime.
    leveraged_entry.tiers``), leveraged-weighted, not a key here.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "sigma_drawdown",
        "iv_rank_min",
        "dte",
        "delta",
        "every_sessions",
        "max_open_lots",
    )

    sigma_drawdown: float = Field(default=1.0, gt=0)
    iv_rank_min: float = Field(default=50.0, ge=0, le=100)
    dte: tuple[int, int] = (7, 14)
    delta: tuple[float, float] = (0.15, 0.20)
    every_sessions: int = Field(default=3, ge=1)
    max_open_lots: int = Field(default=2, ge=1)

    @field_validator("dte")
    @classmethod
    def _dte_valid(cls, v: tuple[int, int]) -> tuple[int, int]:
        if not (0 < v[0] <= v[1]):
            raise ValueError(f"leveraged_sizing.sleeve.dte {list(v)} must satisfy 0 < low <= high")
        return v

    @field_validator("delta")
    @classmethod
    def _delta_valid(cls, v: tuple[float, float]) -> tuple[float, float]:
        if not (0.0 < v[0] < v[1] < 1.0):
            raise ValueError(
                f"leveraged_sizing.sleeve.delta {list(v)} must satisfy 0 < low < high < 1"
            )
        return v


class LeveragedSizingCfg(_KeyedCfg):
    """A smaller per-trade size for 2x and 3x leveraged ETFs, in every regime (ruling 35).

    ``per_trade_fraction`` is a fraction of ``cash_secured_put.max_contracts`` multiplied by the
    regime's own per-trade fraction: **calm** when the name's regime is normal and no ladder
    trigger holds on it, **stressed** otherwise. Not a regime limit: ``/regime off`` and
    ``regime.enabled: false`` leave it on; ``enabled: false`` here switches it off.

    ``csp_mode`` (operator, 2026-11-14): ``drawdown_only`` (the default) gives a leveraged ETF
    no cash-secured put at all outside the drawdown sleeve (``regime_limits.sleeve_lot``, Task
    23); ``normal`` restores decision 32's ``max(1, ...)`` lot. ``sleeve`` is that sleeve's windows.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "enabled",
        "per_trade_fraction",
        "leverage",
        "csp_mode",
        "sleeve",
    )

    enabled: bool = True
    csp_mode: Literal["drawdown_only", "normal"] = "drawdown_only"
    sleeve: LeveragedSleeveCfg = Field(default_factory=LeveragedSleeveCfg)
    per_trade_fraction: dict[Literal["calm", "stressed"], dict[int, float]] = Field(
        default_factory=lambda: _leveraged_fraction_defaults()
    )
    leverage: dict[str, int] = Field(default_factory=lambda: dict(_DEFAULT_LEVERAGE))

    @field_validator("per_trade_fraction", mode="before")
    @classmethod
    def _fill_tiers(cls, v: Any) -> Any:
        merged: dict[Any, dict[Any, Any]] = {
            t: dict(f) for t, f in _DEFAULT_LEVERAGE_FRACTION.items()
        }
        if isinstance(v, dict):
            for tier, factors in v.items():
                if tier not in _LEVERAGE_TIERS:
                    raise ValueError(f"leveraged_sizing.per_trade_fraction: unknown tier {tier!r}")
                if not isinstance(factors, dict):
                    raise ValueError(f"leveraged_sizing.per_trade_fraction.{tier} must be a map")
                merged[tier].update(factors)
        return merged

    @field_validator("per_trade_fraction")
    @classmethod
    def _tiers_valid(
        cls, v: dict[Literal["calm", "stressed"], dict[int, float]]
    ) -> dict[Literal["calm", "stressed"], dict[int, float]]:
        for tier, factors in v.items():
            for factor, fraction in factors.items():
                if str(factor) not in _LEVERAGE_FACTORS:
                    raise ValueError(
                        f"leveraged_sizing.per_trade_fraction.{tier}: leverage {factor!r} is not "
                        f"one of {list(_LEVERAGE_FACTORS)}"
                    )
                if not (0.0 < fraction <= 1.0):
                    raise ValueError(
                        f"leveraged_sizing.per_trade_fraction.{tier}.{factor} must be in (0, 1]"
                    )
        return v

    @field_validator("leverage")
    @classmethod
    def _leverage_valid(cls, v: dict[str, int]) -> dict[str, int]:
        out: dict[str, int] = {}
        for symbol, factor in v.items():
            if str(factor) not in _LEVERAGE_FACTORS:
                raise ValueError(
                    f"leveraged_sizing.leverage.{symbol}: {factor!r} is not one of "
                    f"{list(_LEVERAGE_FACTORS)}"
                )
            out[str(symbol).upper()] = int(factor)
        return out


_DEFAULT_IV_VOL_INDEX: dict[str, str] = {"SPY": "^VIX", "QQQ": "^VXN", "TQQQ": "^VXN"}


class IvSanityCfg(_KeyedCfg):
    """The IV sanity check on ``iv_history`` writes (risk-envelope Task 10, ruling P7).

    An index ETF in ``vol_index`` (symbol -> the volatility index it is compared with) is flagged
    when its ratio to that index leaves ``index_ratio_band`` times the median ratio of its prior 60
    sessions; every other symbol when its IV leaves ``single_band`` times its own prior 20-session
    median. Fewer than ``min_history`` prior unflagged rows means never flagged. Flagged rows are
    kept (the daily append stays idempotent) and skipped by every reader. Lives in
    ``config/risk_limits.yaml -> iv_sanity:``; a missing block means these defaults.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "index_ratio_band",
        "single_band",
        "vol_index",
        "min_history",
    )

    index_ratio_band: tuple[float, float] = (0.6, 1.4)
    single_band: tuple[float, float] = (0.5, 2.0)
    vol_index: dict[str, str] = Field(default_factory=lambda: dict(_DEFAULT_IV_VOL_INDEX))
    min_history: int = Field(default=10, ge=1)

    @field_validator("index_ratio_band", "single_band")
    @classmethod
    def _band_valid(cls, v: tuple[float, float]) -> tuple[float, float]:
        lo, hi = v
        if not (0.0 < lo < 1.0 < hi):
            raise ValueError(f"iv_sanity band {list(v)} must satisfy 0 < low < 1 < high")
        return v

    @field_validator("vol_index")
    @classmethod
    def _upper(cls, v: dict[str, str]) -> dict[str, str]:
        return {str(k).upper(): str(s) for k, s in v.items()}


class SlowBreakerCfg(_KeyedCfg):
    """The slow drawdown breaker spanning books (risk-envelope Task 22; spec §3.4.5, ruling E14).

    ``window_sessions`` is the rolling high the account's net liquidation is measured against;
    ``csp_budget_fraction`` multiplies the total CSP allocation while the breaker is tripped. The
    drawdown threshold itself is the ``slow_breaker`` switch's value (off, 8, 10, 12 or 15 percent).
    """

    KEYS: ClassVar[tuple[str, ...]] = ("window_sessions", "csp_budget_fraction")

    window_sessions: int = Field(default=20, ge=2)
    csp_budget_fraction: float = Field(default=0.5, gt=0, le=1)


class StackingCfg(_KeyedCfg):
    """The stacking rule's thresholds (risk-envelope Task 25; spec §3.4.4, ruling E15): a new
    cash-secured put is halved when the name has an open short put whose expiry is within
    ``overlap_days`` of the new one, and blocked when the name has an in-the-money short put or
    ``same_day_fills`` or more cash-secured puts sent today. R11 (Run 2 foundations Task 9) adds the
    underwater rule across books: ``underwater_block_pct`` and ``underwater_atr``."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "overlap_days",
        "same_day_fills",
        "underwater_block_pct",
        "underwater_atr",
    )

    overlap_days: int = Field(default=7, ge=0)
    same_day_fills: int = Field(default=2, ge=1)
    # R11 (Mastermind §6A P4 d): a name held across every book (shares plus open short-put
    # strikes) at >= underwater_block_pct of NLV and > underwater_atr x ATR(14) below its
    # wheel-adjusted basis blocks a new wheel CSP; a smaller holding that far under halves it.
    underwater_block_pct: float = Field(default=10.0, gt=0, le=100)
    underwater_atr: float = Field(default=2.0, gt=0)


class RiskEnvelopeCfg(_KeyedCfg):
    """The risk envelope (risk-envelope plan Tasks 12-13; spec §3.4, rulings E4, E5, P5, H7, H8).

    ``s10_target_pct`` / ``uew_target`` are where the glide L(t) ends after ``glide_weeks``
    weekly steps; S10's limit then steps on to ``s10_target2_pct`` by ``glide2_end_week`` (R7), and
    ``s20_limit_pct`` is a fixed admission limit on S20_gross. Betas are Blume (0.67 β + 0.33) over ``beta_sessions`` daily log returns of
    ``price_history``; fewer than ``beta_min_sessions`` means ``beta_fallback`` and a flag.
    ``semis_names`` move in the S-SMH scenario by their beta to SMH; ``governing`` maps a
    leveraged ETF to the index whose beta it moves by; ``soxx_proxy``'s beta stands in for SOXX
    until SOXX has its own history. Live IV is read in chunks of ``live_iv_batch`` lines (at most
    10), each waited on for ``live_iv_timeout_seconds``. ``t20_trigger_points`` is H8's trigger:
    the first measured session on which T20_gross - S10_gross exceeds it turns the ``t20_limit``
    switch on (paper), once (Task 13). ``slow_breaker`` is Task 22's; ``tech_cap_pct`` and ``stacking`` are Task 25's. Lives in
    ``config/risk_limits.yaml -> envelope:``; a missing block means these defaults.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "s10_target_pct",
        "uew_target",
        "glide_weeks",
        "s10_target2_pct",
        "glide2_end_week",
        "s20_limit_pct",
        "discretionary_budget_points",
        "beta_sessions",
        "beta_min_sessions",
        "beta_fallback",
        "semis_names",
        "governing",
        "soxx_proxy",
        "live_iv_batch",
        "live_iv_timeout_seconds",
        "t20_trigger_points",
        "slow_breaker",
        "tech_cap_pct",
        "stacking",
        "trim_points",
        "escalation_pct",
    )

    s10_target_pct: float = Field(default=15.0, gt=0, lt=100)
    uew_target: float = Field(default=1.25, gt=0)
    glide_weeks: int = Field(default=13, ge=1)
    # R7 (Mastermind §6A P2): a second glide from s10_target_pct at week glide_weeks down to
    # s10_target2_pct at week glide2_end_week; and S20_gross <= s20_limit_pct as an admission test.
    s10_target2_pct: float = Field(default=10.0, gt=0, lt=100)
    glide2_end_week: int = Field(default=26, ge=2)
    s20_limit_pct: float = Field(default=25.0, gt=0, lt=100)
    beta_sessions: int = Field(default=250, ge=20)
    beta_min_sessions: int = Field(default=120, ge=10)
    beta_fallback: float = Field(default=1.5, gt=0)
    semis_names: list[str] = Field(
        default_factory=lambda: ["SMH", "SOXX", "SOXL", "NVDA", "AMD", "AVGO"]
    )
    governing: dict[str, str] = Field(default_factory=lambda: {"TQQQ": "QQQ", "SOXL": "SOXX"})
    soxx_proxy: str = "SMH"
    live_iv_batch: int = Field(default=10, ge=1, le=10)
    live_iv_timeout_seconds: float = Field(default=8.0, gt=0)
    t20_trigger_points: float = Field(default=3.0, gt=0)
    slow_breaker: SlowBreakerCfg = Field(default_factory=SlowBreakerCfg)
    # E15: leverage-weighted tech-linked exposure (stock market value + short-put strike x 100) may not
    # exceed this % of net liquidation for a new tech-linked put (behind the ``tech_cap`` switch).
    tech_cap_pct: float = Field(default=60.0, gt=0)
    stacking: StackingCfg = Field(
        default_factory=StackingCfg
    )  # behind the ``stacking_rule`` switch
    # Task 31: a trim proposal sells the shares that take this many points off S10_gross.
    trim_points: float = Field(default=1.0, gt=0, le=20)
    # P5 (b), Run 2 foundations Task 19: at a flows-adjusted drawdown of this % on the slow window
    # (paper only) no new cash-secured put opens unless S10_gross is at or under L(t), and every
    # pending repair proposal is posted daily as a must-answer card.
    escalation_pct: float = Field(default=15.0, gt=0, lt=100)
    # R10 (Run 2 foundations Task 21): the S10 points the operator's manual buys (``/buy``) may use;
    # over it a buy needs a second tap and a typed reason. The envelope stays hard inside it.
    discretionary_budget_points: float = Field(default=5.0, gt=0, lt=100)

    @model_validator(mode="after")
    def _second_glide(self) -> RiskEnvelopeCfg:
        if self.s10_target2_pct > self.s10_target_pct:
            raise ValueError("envelope.s10_target2_pct must not exceed s10_target_pct")
        if self.glide2_end_week <= self.glide_weeks:
            raise ValueError("envelope.glide2_end_week must be after glide_weeks")
        return self

    @field_validator("semis_names")
    @classmethod
    def _upper_list(cls, v: list[str]) -> list[str]:
        return [str(s).upper() for s in v]

    @field_validator("governing")
    @classmethod
    def _upper_map(cls, v: dict[str, str]) -> dict[str, str]:
        return {str(k).upper(): str(g).upper() for k, g in v.items()}


class HedgeInstrumentCfg(_KeyedCfg):
    """One hedge instrument's contract fields (risk-envelope Task 16; spec §3.10.4).

    ``sec_type``/``exchange`` name the underlying (an index or a stock); the options are SMART-routed
    with ``trading_class``. ``multiplier`` is the option multiplier (100 for both candidates)."""

    KEYS: ClassVar[tuple[str, ...]] = ("sec_type", "exchange", "trading_class", "multiplier")

    sec_type: Literal["IND", "STK"]
    exchange: str
    trading_class: str
    multiplier: int = Field(default=100, ge=1)


def _default_hedge_instruments() -> dict[str, HedgeInstrumentCfg]:
    return {
        "XND": HedgeInstrumentCfg(
            sec_type="IND", exchange="NASDAQ", trading_class="XND", multiplier=100
        ),
        "QQQ": HedgeInstrumentCfg(
            sec_type="STK", exchange="SMART", trading_class="QQQ", multiplier=100
        ),
    }


class HedgeBudgetCfg(_KeyedCfg):
    """The bridge's premium budget (risk-envelope Task 34; spec §3.10.3, ruling H3), in percent of
    NLV0 (net liquidation on the bridge's first day, fixed in dollars): net premium over the bridge
    (paid less received) at most ``net_pct_nlv0``; cumulative net premium at most
    ``pace_pct_per_month`` x (months elapsed + ``pace_months_allowance``); open premium at cost at
    most ``open_at_cost_pct_nlv0``."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "net_pct_nlv0",
        "pace_pct_per_month",
        "pace_months_allowance",
        "open_at_cost_pct_nlv0",
    )

    net_pct_nlv0: float = Field(default=1.0, gt=0, le=5)
    pace_pct_per_month: float = Field(default=0.25, gt=0)
    pace_months_allowance: float = Field(default=2.0, ge=0)
    open_at_cost_pct_nlv0: float = Field(default=0.6, gt=0, le=5)

    def caps(self, nlv0: float, months: float) -> tuple[float, float, float]:
        """(net, pace, open at cost) caps in dollars for *nlv0* after *months* (pace never above
        net)."""
        net = self.net_pct_nlv0 / 100.0 * nlv0
        pace = (
            self.pace_pct_per_month / 100.0 * nlv0 * (max(0.0, months) + self.pace_months_allowance)
        )
        return net, min(net, pace), self.open_at_cost_pct_nlv0 / 100.0 * nlv0


class HedgeStressCfg(_KeyedCfg):
    """The stress block (risk-envelope Task 34; spec §3.10.6, ruling H6): no new hedge size on a
    session after a ^VIX close at or above ``vix_close``, or a ^VXN close at or above its
    ``vxn_percentile`` percentile over the last ``vxn_window_sessions`` stored closes."""

    KEYS: ClassVar[tuple[str, ...]] = ("vix_close", "vxn_percentile", "vxn_window_sessions")

    vix_close: float = Field(default=25.0, gt=0)
    vxn_percentile: float = Field(default=90.0, gt=0, lt=100)
    vxn_window_sessions: int = Field(default=252, ge=20)


class HedgeHpCfg(_KeyedCfg):
    """Claude's paper put budget, HP (Mastermind spec §10.7, H13, H14, D29; Mastermind B2 Task 20).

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

    @field_validator("send_window_et")
    @classmethod
    def _window(cls, v: tuple[str, str]) -> tuple[str, str]:
        lo, hi = _hhmm(v[0]), _hhmm(v[1])
        if not lo < hi:
            raise ValueError(f"hedge.hp.send_window_et {list(v)} must open before it closes")
        return (lo, hi)

    @model_validator(mode="after")
    def _menu_fits_its_letters(self) -> HedgeHpCfg:
        for lo, hi in self.tenors:
            if not 0 < lo <= hi:
                raise ValueError(f"hedge.hp.tenors {[lo, hi]} must satisfy 0 < low <= high")
        for lo_d, hi_d in self.delta_bands:
            if not 0.0 < lo_d <= hi_d < 1.0:
                raise ValueError(
                    f"hedge.hp.delta_bands {[lo_d, hi_d]} must satisfy 0 < low <= high < 1"
                )
        lo_l, hi_l = self.long_delta
        if not 0.0 < lo_l <= hi_l < 1.0:
            raise ValueError(f"hedge.hp.long_delta {[lo_l, hi_l]} must satisfy 0 < low <= high < 1")
        if len(self.tenors) * len(self.delta_bands) * 2 > 8:
            raise ValueError(
                "hedge.hp: tenors x delta_bands x {outright, vertical} is at most 8 letters"
            )
        return self


class HedgeCfg(_KeyedCfg):
    """The index hedge's settings (risk-envelope Tasks 16, 33-36; spec §3.10.3-§3.10.9, H3-H6, H9).

    ``underlyings`` (Task 33) are what the hedge book may trade. ``budget``, ``stress``,
    ``max_hedge_delta_share`` and ``t_minus_close_sessions`` (Task 34) are what
    ``risk_engine.validate_hedge`` and the bridge read. The capture: ``instruments`` are the candidates
    (XND first, QQQ the fallback), ``capture_times_et`` the two fixed times a session the menu's legs
    are quoted, ``capture_max_lines`` the market-data lines open at once while it does (at most 10,
    cancelled between chunks). The menu holds outright puts and put verticals ``vertical_min_width_pct``
    of spot wide or more, expiring in ``dte_window`` days (never under ``dte_floor``), whose long leg's
    |delta| is in ``long_delta``. ``quote_max_spread_pct`` is H4's median quoted-spread bar and
    ``commission_per_contract`` the IBKR commission per contract per leg the H4 cost comparison adds.
    Lives in ``config/risk_limits.yaml -> hedge:``; a missing block means these defaults."""

    KEYS: ClassVar[tuple[str, ...]] = (
        "underlyings",
        "instruments",
        "capture_times_et",
        "capture_max_lines",
        "dte_window",
        "dte_floor",
        "long_delta",
        "vertical_min_width_pct",
        "quote_max_spread_pct",
        "commission_per_contract",
        "budget",
        "stress",
        "max_hedge_delta_share",
        "t_minus_close_sessions",
        "hp",
    )

    # Task 33 (H9): the underlyings the hedge book may trade. An index underlying (XND) is the
    # hedge book's alone: ``Config._hedge_isolated`` refuses it in the universe or the spreads book,
    # and ``books.is_hedge_underlying`` attributes its positions and executions by underlying.
    underlyings: list[str] = Field(default_factory=lambda: ["XND", "QQQ"])
    instruments: dict[str, HedgeInstrumentCfg] = Field(default_factory=_default_hedge_instruments)
    capture_times_et: list[str] = Field(default_factory=lambda: ["10:30", "14:30"])
    capture_max_lines: int = Field(default=10, ge=1, le=10)
    dte_window: tuple[int, int] = (60, 120)
    dte_floor: int = Field(default=45, ge=0)
    long_delta: tuple[float, float] = (0.15, 0.30)
    vertical_min_width_pct: float = Field(default=10.0, gt=0, lt=100)
    quote_max_spread_pct: float = Field(default=8.0, gt=0)
    commission_per_contract: float = Field(default=0.65, ge=0)
    # Task 34: what validate_hedge reads beyond the menu's windows (H3, H5, H6, §3.10.4).
    budget: HedgeBudgetCfg = Field(default_factory=HedgeBudgetCfg)
    stress: HedgeStressCfg = Field(default_factory=HedgeStressCfg)
    max_hedge_delta_share: float = Field(default=0.5, gt=0, le=1)
    t_minus_close_sessions: int = Field(default=2, ge=0, le=10)
    # Mastermind B2 Task 20: Claude's paper put budget (spec §10.7); ships off.
    hp: HedgeHpCfg = Field(default_factory=HedgeHpCfg)

    @field_validator("underlyings")
    @classmethod
    def _upper_underlyings(cls, v: list[str]) -> list[str]:
        return [str(x).upper() for x in v]

    @field_validator("instruments")
    @classmethod
    def _upper_instruments(cls, v: dict[str, HedgeInstrumentCfg]) -> dict[str, HedgeInstrumentCfg]:
        return {str(k).upper(): c for k, c in v.items()}

    @field_validator("capture_times_et")
    @classmethod
    def _times(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("hedge.capture_times_et needs at least one time")
        return sorted(_hhmm(t) for t in v)

    @field_validator("dte_window")
    @classmethod
    def _window(cls, v: tuple[int, int]) -> tuple[int, int]:
        lo, hi = v
        if not 0 < lo <= hi:
            raise ValueError(f"hedge.dte_window {list(v)} must satisfy 0 < low <= high")
        return v

    @field_validator("long_delta")
    @classmethod
    def _delta(cls, v: tuple[float, float]) -> tuple[float, float]:
        lo, hi = v
        if not 0.0 < lo <= hi < 1.0:
            raise ValueError(f"hedge.long_delta {list(v)} must satisfy 0 < low <= high < 1")
        return v


class ClaudeCutCfg(_KeyedCfg):
    """Claude's reduce-only size cut on auto-opened cash-secured puts (spec section 9).

    ``apply_in_paper`` / ``apply_live`` say whether a cut Claude makes changes the size that is
    sent; when it does not, the cut is still recorded (``claude_cut_unapplied``), so the question
    "does not following the system pay?" keeps being answered without risking the live book.
    The circuit breaker stops applying cuts for the rest of the ET day once Claude has cut at
    least ``breaker_min`` auto CSPs to zero and those are more than ``breaker_pct`` percent of the
    day's reviewed auto CSPs: a prompt or schema regression cannot silently stop the book.
    """

    KEYS: ClassVar[tuple[str, ...]] = ("apply_in_paper", "apply_live", "breaker_min", "breaker_pct")

    apply_in_paper: bool = True
    apply_live: bool = False
    breaker_min: int = Field(default=4, ge=1)
    breaker_pct: float = Field(default=50, gt=0, le=100)


class PremiumTrialCfg(_KeyedCfg):
    """The premium trial (config/risk_limits.yaml -> premium_trial; operator ruling 2026-12-08).

    While on, a cash-secured put that fails only the premium tests (``premium_below_fair_value``,
    ``iv_rv_below_minimum``) may open as a lot of ``contracts``: at most ``max_new_per_day`` new
    lots an ET day, and open trial puts at most ``max_open_collateral_pct`` of net liquidation.
    Every other gate still binds, and the put's bid-ask spread may be at most ``max_spread_pct`` of
    mid (week review R1b: a thin premium on a wide market is the pattern that did not fill; an
    unknown spread is not covered). Trial lots are walked in the order ``rank_spread_penalty`` sets
    (R6): their score less a penalty per point of spread over 2%. Paper only: in live it is off whatever this says.
    ``start_date`` (an ET date, or null) is the first session it may open one. A leveraged ETF is
    never included.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "enabled",
        "start_date",
        "contracts",
        "max_new_per_day",
        "max_open_collateral_pct",
        "max_spread_pct",
        "rank_spread_penalty",
    )

    enabled: bool = False
    start_date: date | None = None
    contracts: int = Field(default=1, ge=1)
    max_new_per_day: int = Field(default=1, ge=0)
    max_open_collateral_pct: float = Field(default=15.0, ge=0, le=100)
    max_spread_pct: float = Field(default=6.0, gt=0, le=10)
    # R6 (week review 2026-12-22): among trial lots only, the gate walks them by
    # ``blended_score - rank_spread_penalty * max(0, spread_pct - 2.0)``, so a near-tie goes to
    # the cleaner market. It only reorders trial lots, which already follow every ordinary put;
    # 0 is plain score order.
    rank_spread_penalty: float = Field(default=1.0, ge=0, le=10)


_VRP_LANE_NAMES = ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "V", "BAC", "QQQ", "MAGS"]
_VRP_LANE_NAMES_LOW_DELTA = ["NVDA", "AVGO", "CRWD", "VST", "PLTR"]


class VrpLaneCfg(_KeyedCfg):
    """The robust-RV premium lane (config/risk_limits.yaml -> income.vrp_lane; week review W-16).

    A lane lot is an opening cash-secured put on one of ``names`` / ``names_low_delta`` whose only
    failing reasons are the three premium tests; it passes when its credit is at least
    ``min_credit_ratio`` of Black-Scholes at RV* (the median of the ``rv_windows`` realized vols),
    IV over RV* is at least ``min_iv_rv_ratio``, its IV rank is at least ``min_iv_rank``, the market
    regime is at most ``regime_max``, its put spread is at most ``max_spread_pct`` and it is one of
    at most ``contracts`` contracts. Caps are in fixed terms: at most ``max_new_per_day`` new lots an
    ET day, ``max_per_name_open`` open per name, open lane collateral at most
    ``max_open_collateral_pct`` and one lot at most ``max_lot_collateral_pct`` of net liquidation.
    ``kill_loss_pct_nlv`` (realised plus marked lane P&L) and ``kill_min_lots`` (a negative mean after
    that many closed lots) trip a human-reset kill that turns the lane to record-only.

    ``names_low_delta`` lots are held to their own delta band, ``delta_min_low`` to ``delta_max_low``
    (each narrowed by the R2 edge margin at the floor only): the ordinary put band starts above
    ``delta_max_low``, so without it the list could never open a lot (review I-3, operator ruling
    2026-12-23). ``delta_min_low`` must be under ``delta_max_low``.

    ``mode`` ships ``record`` (the lane evaluates and writes its record; nothing opens): ``on`` is set
    by hand, only in paper, and only while the P7 stabilisation gate is open (hard line 12). ``off`` and
    ``on`` written bare in YAML load as booleans, so they are read as the words.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "mode",
        "start_date",
        "names",
        "names_low_delta",
        "delta_max",
        "delta_min_low",
        "delta_max_low",
        "rv_windows",
        "min_credit_ratio",
        "min_iv_rv_ratio",
        "min_iv_rank",
        "regime_max",
        "contracts",
        "max_new_per_day",
        "max_per_name_open",
        "max_open_collateral_pct",
        "max_lot_collateral_pct",
        "max_spread_pct",
        "kill_loss_pct_nlv",
        "kill_min_lots",
    )

    mode: Literal["off", "record", "on"] = "record"
    start_date: date | None = None
    names: list[str] = Field(default_factory=lambda: list(_VRP_LANE_NAMES))
    names_low_delta: list[str] = Field(default_factory=lambda: list(_VRP_LANE_NAMES_LOW_DELTA))
    delta_max: float = Field(default=0.25, gt=0, lt=1)
    delta_min_low: float = Field(default=0.15, gt=0, lt=1)
    delta_max_low: float = Field(default=0.20, gt=0, lt=1)
    rv_windows: list[int] = Field(default_factory=lambda: [20, 60, 120])
    min_credit_ratio: float = Field(default=0.85, gt=0, le=1)
    min_iv_rv_ratio: float = Field(default=0.80, gt=0)
    min_iv_rank: float = Field(default=20, ge=0, le=100)
    regime_max: Literal["normal", "cautious", "stressed", "crisis"] = "cautious"
    contracts: int = Field(default=1, ge=1, le=2)
    max_new_per_day: int = Field(default=3, ge=0, le=5)
    max_per_name_open: int = Field(default=1, ge=1, le=2)
    max_open_collateral_pct: float = Field(default=20, gt=0, le=30)
    max_lot_collateral_pct: float = Field(default=8, gt=0, le=10)
    max_spread_pct: float = Field(default=6.0, gt=0, le=10)
    kill_loss_pct_nlv: float = Field(default=0.4, gt=0, le=2)
    kill_min_lots: int = Field(default=20, ge=5)

    @field_validator("mode", mode="before")
    @classmethod
    def _yaml_booleans(cls, v: Any) -> Any:
        # An unquoted `on` / `off` in YAML 1.1 loads as True / False.
        if v is True:
            return "on"
        if v is False:
            return "off"
        return v

    @field_validator("names", "names_low_delta")
    @classmethod
    def _upper_names(cls, v: list[str]) -> list[str]:
        return [str(n).strip().upper() for n in v if str(n).strip()]

    @field_validator("rv_windows")
    @classmethod
    def _three_windows(cls, v: list[int]) -> list[int]:
        if len(v) != 3 or any(isinstance(w, bool) or w <= 0 for w in v):
            raise ValueError(f"vrp_lane.rv_windows {v} must be exactly three positive integers")
        return v

    @model_validator(mode="after")
    def _lists_do_not_overlap(self) -> VrpLaneCfg:
        both = sorted(set(self.names) & set(self.names_low_delta))
        if both:
            raise ValueError(f"vrp_lane.names and names_low_delta both list {both}")
        if self.delta_min_low >= self.delta_max_low:
            raise ValueError(
                f"vrp_lane.delta_min_low {self.delta_min_low} must be under delta_max_low "
                f"{self.delta_max_low}"
            )
        return self


class CcBreakoutCfg(_KeyedCfg):
    """The covered-call breakout rule (config/risk_limits.yaml -> cc_timing.breakout, spec 17).

    After an upside breakout on a held name, its covered-call strikes must clear a floor and
    its delta stay under a cap for ``lookback_sessions`` sessions (or until it fades). A call is
    pushed out; when nothing on the chain clears the strike floor and the delta cap, none is sold
    on that name that scan. It never loosens a limit or sizes anything. Its own
    switch: not a regime limit, so ``/regime off`` and ``regime.enabled: false`` leave it on.
    ``delta_max`` must stay above ``covered_call.delta_min`` (`get_cc_timing_cfg` checks), or no
    call could ever pass.
    """

    KEYS: ClassVar[tuple[str, ...]] = (
        "enabled",
        "lookback_sessions",
        "jump_atr",
        "volume_mult",
        "high_sessions",
        "fade_atr",
        "floor_atr",
        "delta_max",
    )

    enabled: bool = True
    lookback_sessions: int = 5  # a breakout governs strikes for this many sessions
    jump_atr: float = 1.5  # close-to-close rise, in ATR-14 of the day before
    volume_mult: float = 1.5  # the day's volume vs its 20-session average
    high_sessions: int = 60  # a close at this many sessions' high also counts as a breakout
    fade_atr: float = 1.0  # a later close this many ATRs below the breakout close ends it
    floor_atr: float = 1.0  # strike floor = max(next resistance, price + floor_atr x ATR)
    delta_max: float = 0.25  # must exceed covered_call.delta_min (checked at load)

    @model_validator(mode="after")
    def _sane(self) -> CcBreakoutCfg:
        if self.lookback_sessions < 1 or self.high_sessions < 20:
            raise ValueError(
                "cc_timing.breakout: lookback_sessions must be >= 1 and high_sessions >= 20"
            )
        if self.jump_atr <= 0 or self.volume_mult <= 0 or self.fade_atr <= 0 or self.floor_atr < 0:
            raise ValueError(
                "cc_timing.breakout: jump_atr, volume_mult and fade_atr must be > 0 and "
                "floor_atr >= 0"
            )
        if not (0 < self.delta_max < 1):
            raise ValueError("cc_timing.breakout.delta_max must be in (0, 1)")
        return self


class CcTimingCfg(_KeyedCfg):
    """Covered-call timing (config/risk_limits.yaml -> cc_timing:). One rule today: ``breakout``."""

    KEYS: ClassVar[tuple[str, ...]] = ("breakout",)

    breakout: CcBreakoutCfg = Field(default_factory=CcBreakoutCfg)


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
    # The fact build (the data the call is shown) must finish inside this, or the run is recorded
    # missing with cause facts_timeout instead of hanging until the launcher kills it (MM-3).
    fact_build_timeout_seconds: int = Field(default=180, ge=30, le=900)
    brief_retries: int = Field(default=1, ge=0, le=1)  # §9.4: brief 1 + 1 retry
    # A brief that ended missing with cause usage_limit is run again every usage_retry_minutes
    # until usage_retry_until_et on its plan day (week review R-16); apart from R-12's one retry.
    usage_retry_minutes: int = Field(default=30, ge=10, le=120)
    usage_retry_until_et: str = "08:30"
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
        "brief_time",
        "check_time",
        "amend_deadline",
        "intraday_from",
        "intraday_until",
        "usage_retry_until_et",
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


class CommunityFeedCfg(BaseModel):
    """One published RSS feed the community scan reads."""

    name: str
    url: str
    # True: a mention counts only when the post says something is being sold (general forums and
    # hashtags). False: strike notation such as "NVDA 150p" is enough (options-selling places).
    selling_only: bool = True

    @field_validator("url")
    @classmethod
    def _https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("community.feeds url must start with https://")
        return v


def _community_feeds() -> list[CommunityFeedCfg]:
    """The published feeds that need no sign-in (the example config lists the same)."""
    tags = ("coveredcalls", "cashsecuredputs", "wheelstrategy", "optionselling", "optionstrading")
    return [
        CommunityFeedCfg(
            name="elitetrader-options",
            url="https://www.elitetrader.com/et/forums/options.12/index.rss",
        ),
        CommunityFeedCfg(
            name="mastodon-thetagang",
            url="https://mastodon.social/tags/thetagang.rss",
            selling_only=False,
        ),
        *(
            CommunityFeedCfg(name=f"mastodon-{t}", url=f"https://mastodon.social/tags/{t}.rss")
            for t in tags
        ),
    ]


class CommunityRedditCfg(BaseModel):
    """Reddit through its official OAuth API (REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET)."""

    enabled: bool = True
    subreddits: list[str] = Field(
        default_factory=lambda: ["thetagang", "Optionswheel", "CoveredCalls"]
    )
    general_subreddits: list[str] = Field(default_factory=lambda: ["options"])
    listing_limit: int = Field(default=100, ge=1, le=100)  # posts per listing request
    comment_threads: int = Field(default=10, ge=0, le=25)  # busiest threads read, per subreddit


class CommunityBlueskyCfg(BaseModel):
    """Bluesky's official search API (BLUESKY_HANDLE / BLUESKY_APP_PASSWORD)."""

    enabled: bool = True
    queries: list[str] = Field(
        default_factory=lambda: ["cash secured put", "covered call", "thetagang", "sold puts"]
    )


class CommunityChecksCfg(BaseModel):
    """The scan's own risk lines. Everything the trading rules already set (option spread, open
    interest, IV against realised, earnings blackout, per-name caps) is read from
    config/risk_limits.yaml instead, so the two can never disagree."""

    min_price: float = Field(default=5.0, ge=0)
    min_market_cap_usd: float = Field(default=2_000_000_000, ge=0)  # stocks only
    min_dollar_volume_usd: float = Field(default=50_000_000, ge=0)  # shares traded a day
    max_realized_vol_pct: float = Field(default=90.0, gt=0)
    max_daily_move_pct: float = Field(default=25.0, gt=0)  # biggest one-day move, 60 sessions
    max_drawdown_pct: float = Field(default=55.0, gt=0)  # below the 1-year high


class CommunityRubricCfg(BaseModel):
    """The "solid stock" rubric behind the weekly scan's KEEP / WATCH / REMOVE verdict on every
    universe name and the gate on ADD (W-14, spec §9.2). Fixed numbers decided by a human; the rubric
    is advisory: it edits nothing. ``operator_keeps`` names a member the operator keeps whatever it
    reads, shown as "(kept by operator)"."""

    keep_max_vol_pct: float = Field(default=60.0, gt=0)  # 1-year realised vol
    remove_vol_pct: float = Field(default=80.0, gt=0)
    keep_max_fall_pct: float = Field(default=50.0, gt=0)  # worst fall from a 1-year high
    remove_fall_pct: float = Field(default=65.0, gt=0)
    move_day_pct: float = Field(
        default=8.0, gt=0
    )  # a day's |log return| above this is a large move
    keep_max_move_days: int = Field(default=8, ge=0)  # a year
    remove_move_days: int = Field(default=20, ge=0)
    keep_min_cap_usd: float = Field(default=50e9, ge=0)
    remove_cap_usd: float = Field(default=10e9, ge=0)
    keep_min_tradable_share: float = Field(default=0.20, ge=0, le=1)
    min_tradable_rows: int = Field(default=50, ge=1)  # in-band rows before the share is measured
    keep_min_active_share: float = Field(default=0.10, ge=0, le=1)
    activity_sessions: int = Field(default=30, ge=1)
    operator_keeps: list[str] = Field(default_factory=list)

    @field_validator("operator_keeps")
    @classmethod
    def _upper(cls, v: list[str]) -> list[str]:
        return [s.strip().upper() for s in v if s.strip()]


class CommunityClaudeCfg(BaseModel):
    """The one slim, tool-less ``claude -p`` call that gives Claude's view. No Ollama."""

    enabled: bool = True
    model: str = ""  # "" = claude.model
    effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "medium"
    timeout_seconds: float = Field(default=300.0, gt=0)
    workdir: str = "~/.cache/ibkr-community"

    @field_validator("workdir")
    @classmethod
    def _outside_repo(cls, v: str) -> str:
        p = Path(v).expanduser()
        if not p.is_absolute():
            raise ValueError("community.claude.workdir must be absolute or start with ~")
        if p.resolve() == ROOT or ROOT in p.resolve().parents:
            raise ValueError("community.claude.workdir must be outside the repo")
        return v


def _screen_extras() -> list[str]:
    """Liquid ETFs, then large US-listed names outside the S&P 500 (the example config lists the
    same)."""
    return (
        "QQQ IWM DIA XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY SMH SOXX IGV HACK XBI IBB KRE "
        "XOP XHB ITB GDX GLD SLV TLT HYG EEM EFA FXI KWEB ARKK JETS URA IBIT "
        "TSM ASML ARM BABA PDD MELI SHOP NVO SE NU CPNG SOFI SNOW NET MDB ZS"
    ).split()


class CommunityScreenCfg(BaseModel):
    """The market screen: names from committed lists, filtered on price data, then a limited number
    given the full option check each run, taking turns."""

    enabled: bool = True
    # CSV snapshots with a symbol column, relative to the repo (the S&P 500 by default).
    lists: list[str] = Field(default_factory=lambda: ["config/value_evidence_universe.csv"])
    extra_symbols: list[str] = Field(default_factory=_screen_extras)
    max_checks: int = Field(default=60, ge=1, le=120)  # names given the option check each run


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class CommunityCfg(BaseModel):
    """The weekly community ticker scan (src/community/, scripts/run_community.py).

    Report only and enrichment tier: it reads forum posts, checks the names with public market
    data, asks Claude for a view and writes a report. It never edits the universe or any config
    and nothing on the trading path reads it. ``enabled`` governs the launcher's weekly run only;
    ``python -m scripts.run_community`` runs whenever it is asked to."""

    enabled: bool = False
    output_dir: str = "data/community"
    # The weekly slot, ET. It must fall inside US market hours: free option quotes are zero
    # outside them. Friday 12:30 ET is Saturday 01:30 in Singapore (00:30 in US summer).
    run_day: Literal[
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
    ] = "friday"
    run_time_et: str = "12:30"
    # A missed slot runs at the next open session; after this many days it runs even if closed.
    max_wait_days: int = Field(default=4, ge=1, le=6)
    run_timeout_minutes: int = Field(default=30, ge=1)
    telegram: bool = True
    lookback_days: int = Field(default=7, ge=1, le=31)
    user_agent: str = "weekly-forum-digest/1.0"  # generic on purpose: no names, no addresses
    request_pause_seconds: float = Field(default=1.5, ge=0)
    # One market-data lookup that takes longer than this reads as unmeasured (W-14 U-2).
    request_timeout_seconds: int = Field(default=30, ge=5, le=120)
    min_people: int = Field(default=2, ge=1)  # distinct people selling before a name is checked
    max_tickers: int = Field(default=25, ge=1, le=40)  # names not already in the universe
    max_universe_tickers: int = Field(default=10, ge=0, le=40)
    max_pasted: int = Field(default=25, ge=0, le=60)  # names from pages you saved
    universe_review: bool = (
        True  # a KEEP / WATCH / REMOVE verdict for every would_own + watchlist name
    )
    rubric: CommunityRubricCfg = Field(default_factory=CommunityRubricCfg)
    screen: CommunityScreenCfg = Field(default_factory=CommunityScreenCfg)
    reddit: CommunityRedditCfg = Field(default_factory=CommunityRedditCfg)
    bluesky: CommunityBlueskyCfg = Field(default_factory=CommunityBlueskyCfg)
    feeds: list[CommunityFeedCfg] = Field(default_factory=_community_feeds)
    checks: CommunityChecksCfg = Field(default_factory=CommunityChecksCfg)
    claude: CommunityClaudeCfg = Field(default_factory=CommunityClaudeCfg)

    @field_validator("run_time_et")
    @classmethod
    def _time(cls, v: str) -> str:
        return _hhmm(v)

    @property
    def run_weekday(self) -> int:
        """Monday = 0, as :meth:`datetime.date.weekday`."""
        return _WEEKDAYS.index(self.run_day)


class Config(BaseModel):
    """Top-level config: settings.yaml sections + the rules/universe/weights dicts."""

    ibkr: IBKRCfg
    scheduler: SchedulerCfg
    market_data: MarketDataCfg
    claude: ClaudeCfg
    storage: StorageCfg
    logging: LoggingCfg
    approval: ApprovalCfg
    execution: ExecutionCfg
    monitor: MonitorCfg
    roll: RollCfg = Field(default_factory=RollCfg)
    automation: AutomationCfg
    watchdog: WatchdogCfg
    gateway_recovery: GatewayRecoveryCfg = Field(default_factory=GatewayRecoveryCfg)
    data: DataCfg = Field(default_factory=DataCfg)
    research: ResearchCfg = Field(default_factory=ResearchCfg)
    ledger: LedgerCfg = Field(default_factory=LedgerCfg)
    scoreboard: ScoreboardCfg = Field(default_factory=ScoreboardCfg)
    spreads: SpreadsCfg = Field(default_factory=SpreadsCfg)
    news: NewsCfg = Field(default_factory=NewsCfg)
    web: WebCfg = Field(default_factory=WebCfg)
    value: ValueCfg = Field(default_factory=ValueCfg)
    mastermind: MastermindCfg = Field(default_factory=MastermindCfg)
    community: CommunityCfg = Field(default_factory=CommunityCfg)
    # These three stay as plain dicts — they are tuning tables, not typed schemas,
    # so users can extend them in YAML without touching code.
    risk: dict[str, Any]
    universe: dict[str, Any]
    weights: dict[str, Any]
    secrets: Secrets

    @property
    def is_live(self) -> bool:
        return self.secrets.live_trading

    @property
    def ibkr_port(self) -> int:
        """Resolve the active port from the live/paper switch."""
        return self.ibkr.live_port if self.is_live else self.ibkr.paper_port

    def db_url_abs(self) -> str:
        """Resolve a relative sqlite path against the project root."""
        url = self.storage.db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def research_db_url_abs(self) -> str:
        """Resolve the relative research sqlite path against the project root."""
        url = self.research.database.url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def spreads_db_url_abs(self) -> str:
        """Resolve the relative spreads sqlite path against the project root."""
        url = self.spreads.db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def news_db_url_abs(self) -> str:
        """Resolve the relative news sqlite path against the project root."""
        url = self.news.db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def value_db_url_abs(self) -> str:
        """Resolve the relative value-book sqlite path against the project root."""
        url = self.value.db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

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

    def contract_cache_url_abs(self) -> str:
        """Resolve the relative contract-cache sqlite path against the project root."""
        url = self.market_data.contract_cache_db_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            rel = url[len("sqlite:///") :]
            return f"sqlite:///{(ROOT / rel).as_posix()}"
        return url

    def spreads_halt_path(self) -> Path:
        return ROOT / self.spreads.halt_file

    def claude_workdir(self) -> Path:
        """Where headless ``claude -p`` calls run: ``~`` expanded, outside the repo (validated)."""
        return Path(self.claude.workdir).expanduser()

    def value_ai_workdir(self) -> Path:
        """Where the value analyst's headless calls run: outside the repo (validated)."""
        return Path(self.value.claude.workdir).expanduser()

    def spreads_ai_workdir(self) -> Path:
        """``~`` is expanded and an absolute path used as-is; a relative path still resolves under
        ROOT (keeps old configs working, but it puts the repo's CLAUDE.md in the picker's context)."""
        p = Path(self.spreads.ai.workdir).expanduser()
        return p if p.is_absolute() else ROOT / p

    @model_validator(mode="after")
    def _spreads_isolated(self) -> Config:
        """The wheel and the spreads book may never share an underlying or overrun the line cap.

        Book membership is decided by underlying alone (positions carry no order tag; IBKR nets
        same-contract positions across clientIds), so an overlap here would silently merge the
        two books. Checked on every load, enabled or not.
        """
        book = {s.upper() for s in self.spreads.book_underlyings}
        wheel = {
            str(sym).upper()
            for value in self.universe.values()
            if isinstance(value, list)
            for sym in value
        }
        clash = sorted(book & wheel)
        if clash:
            raise ValueError(
                f"spreads.book_underlyings {clash} also appear in config/universe.yaml — the "
                "wheel and the spreads book may never share an underlying"
            )
        if self.spreads.enabled:
            # The hedge quote capture (risk-envelope Task 16) runs on the scan connection only
            # while no scan batch is open, so it takes a batch's place, never adds to one.
            hedge_lines = HedgeCfg(**(self.risk.get("hedge") or {})).capture_max_lines
            budget = (
                max(self.market_data.chain_batch_size, hedge_lines)
                + self.spreads.max_market_data_lines
                + self.spreads.reserved_monitor_lines
            )
            cap = self.market_data.max_concurrent_lines
            if budget > cap:
                raise ValueError(
                    f"market_data.chain_batch_size + spreads.max_market_data_lines + "
                    f"spreads.reserved_monitor_lines = {budget} exceeds "
                    f"market_data.max_concurrent_lines ({cap}), the market-data budget shared "
                    "by every clientId on the login"
                )
            if "spreads" not in self.ibkr.client_ids:
                raise ValueError("ibkr.client_ids.spreads must be set when spreads.enabled is true")
        if self.value.book.enabled and "value" not in self.ibkr.client_ids:
            raise ValueError("ibkr.client_ids.value must be set when value book.enabled is true")
        return self

    @model_validator(mode="after")
    def _hedge_isolated(self) -> Config:
        """The hedge book's index underlyings (XND) are its own (risk-envelope Task 33, H9).

        Positions carry no order tag and IBKR nets same-contract positions across clientIds, so an
        index hedge underlying is attributed by underlying alone: it may never appear in
        ``config/universe.yaml`` or ``spreads.book_underlyings``. No hedge underlying of any kind
        may be a spreads-book underlying (``books.py`` would tag it spreads). A stock-type hedge
        underlying that is a universe name (QQQ) is kept apart by the Rules Engine's QQQ-route
        rule instead (spec §3.10.0)."""
        hedge = HedgeCfg(**(self.risk.get("hedge") or {}))
        index_names = set(hedge_index_underlyings(hedge))
        book = {s.upper() for s in self.spreads.book_underlyings}
        wheel = {
            str(sym).upper()
            for value in self.universe.values()
            if isinstance(value, list)
            for sym in value
        }
        clash = sorted((index_names & (wheel | book)) | (set(hedge.underlyings) & book))
        if clash:
            raise ValueError(
                f"hedge.underlyings {clash} also appear in config/universe.yaml or "
                "spreads.book_underlyings: an index hedge underlying is the hedge book's alone, "
                "and no hedge underlying may be a spreads-book underlying"
            )
        return self


def example_path(name: str) -> Path:
    """``config/settings.yaml`` → ``config/examples/settings.yaml``."""
    return CONFIG_DIR / EXAMPLES_DIRNAME / name


def config_path(name: str) -> Path:
    """The file ``name`` is read from: the private copy, else its committed example."""
    path = CONFIG_DIR / name
    if name not in PRIVATE_CONFIG_FILES:
        return path
    example = example_path(name)
    if os.environ.get(USE_EXAMPLES_ENV) == "1":
        return example
    if path.exists() or not example.exists():
        return path
    log.warning(
        "config/%s not found; using the shipped defaults in config/%s/%s. Copy it to config/%s "
        "to keep your own settings (see SETUP.md §2).",
        name,
        EXAMPLES_DIRNAME,
        name,
        name,
    )
    return example


ARCHIVE_FILE = "universe_archive.yaml"
_archive_warned = False


def archived_tickers() -> frozenset[str]:
    """The upper-cased ``archived[].ticker`` names of ``config/universe_archive.yaml``: names the
    operator has ruled out. The weekly community scan leaves them out (W-14 U-1). Nothing else
    reads the file. A missing or unreadable file reads as the empty set, with one warning per
    process; it lives here because ``src/community/`` may not import ``yaml``."""
    global _archive_warned
    path = CONFIG_DIR / ARCHIVE_FILE
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return frozenset(
            str(item["ticker"]).strip().upper()
            for item in raw.get("archived") or []
            if isinstance(item, dict) and str(item.get("ticker") or "").strip()
        )
    except (OSError, yaml.YAMLError, AttributeError, TypeError):
        if not _archive_warned:
            _archive_warned = True
            log.warning("%s could not be read; no names are left out as archived", path)
        return frozenset()


def _load_yaml(name: str) -> dict[str, Any]:
    path = config_path(name)
    if not path.exists():
        raise FileNotFoundError(f"Missing config file: {path}")
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@functools.lru_cache(maxsize=1)
def get_config() -> Config:
    """Load and cache the full configuration. Call once; reused thereafter."""
    load_dotenv(ROOT / ".env", override=False)
    settings = _load_yaml("settings.yaml")
    return Config(
        ibkr=IBKRCfg(**settings.get("ibkr", {})),
        scheduler=SchedulerCfg(**settings.get("scheduler", {})),
        market_data=MarketDataCfg(**settings.get("market_data", {})),
        claude=ClaudeCfg(**settings.get("claude", {})),
        storage=StorageCfg(**settings.get("storage", {})),
        logging=LoggingCfg(**settings.get("logging", {})),
        approval=ApprovalCfg(**settings.get("approval", {})),
        execution=ExecutionCfg(**settings.get("execution", {})),
        monitor=MonitorCfg(**settings.get("monitor", {})),
        roll=_load_roll_cfg(settings),
        automation=AutomationCfg(**settings.get("automation", {})),
        watchdog=WatchdogCfg(**settings.get("watchdog", {})),
        gateway_recovery=GatewayRecoveryCfg(**settings.get("gateway_recovery", {})),
        data=DataCfg(**settings.get("data", {})),
        research=ResearchCfg(**_load_yaml("research.yaml")),
        ledger=LedgerCfg(**settings.get("ledger", {})),
        spreads=SpreadsCfg(**_load_yaml("spreads.yaml")),
        news=NewsCfg(**_load_yaml("news.yaml")),
        web=WebCfg(**(settings.get("web") or {})),
        value=ValueCfg(**_load_yaml("value.yaml")),
        mastermind=MastermindCfg(**(settings.get("mastermind") or {})),
        community=CommunityCfg(**(settings.get("community") or {})),
        risk=_load_yaml("risk_limits.yaml"),
        universe=_load_yaml("universe.yaml"),
        weights=_load_yaml("scoring_weights.yaml"),
        secrets=Secrets(),
    )


def get_regime_cfg() -> RegimeCfg:
    """The typed ``regime:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent).

    Parsed on every call (a small model; tests and the operator's edits both change the
    underlying dict) and raises ``ValueError`` (pydantic's ``ValidationError`` is one) on an
    invalid block, at first use rather than at import. ``bottoming.signal_delta_max`` must
    exceed ``cash_secured_put.delta_min``: a guard at or below it is an empty band (ruling 42).
    """
    risk = get_config().risk
    cfg = RegimeCfg(**(risk.get("regime") or {}))
    delta_min = float((risk.get("cash_secured_put") or {}).get("delta_min", 0.0))
    if cfg.bottoming.signal_delta_max <= delta_min:
        raise ValueError(
            f"regime.bottoming.signal_delta_max ({cfg.bottoming.signal_delta_max}) must be above "
            f"cash_secured_put.delta_min ({delta_min}): otherwise no signal lot could ever pass"
        )
    return cfg


def get_iv_sanity_cfg() -> IvSanityCfg:
    """The typed ``iv_sanity:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent)."""
    return IvSanityCfg(**(get_config().risk.get("iv_sanity") or {}))


def get_envelope_cfg() -> RiskEnvelopeCfg:
    """The typed ``envelope:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent)."""
    return RiskEnvelopeCfg(**(get_config().risk.get("envelope") or {}))


def get_hedge_cfg() -> HedgeCfg:
    """The typed ``hedge:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent)."""
    return HedgeCfg(**(get_config().risk.get("hedge") or {}))


def hedge_index_underlyings(hedge: HedgeCfg) -> tuple[str, ...]:
    """The hedge underlyings that are indexes (XND): attributed to the hedge book by underlying
    alone. A name with no instrument entry counts as an index (the conservative reading)."""
    return tuple(
        name
        for name in hedge.underlyings
        if (c := hedge.instruments.get(name)) is None or c.sec_type == "IND"
    )


def get_claude_cut_cfg() -> ClaudeCutCfg:
    """The typed ``claude_cut:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent)."""
    return ClaudeCutCfg(**(get_config().risk.get("claude_cut") or {}))


def get_premium_trial_cfg() -> PremiumTrialCfg:
    """The typed ``premium_trial:`` block of ``config/risk_limits.yaml`` (off when absent)."""
    return PremiumTrialCfg(**(get_config().risk.get("premium_trial") or {}))


def get_vrp_lane_cfg() -> VrpLaneCfg:
    """The typed ``income.vrp_lane:`` block of ``config/risk_limits.yaml`` (defaults when absent).

    Parses on every call and raises on a bad block; ``src.engine.vrp_lane.settings`` turns that
    into "the lane is off" so a mistyped block switches only the lane off.
    """
    block = (get_config().risk.get("income") or {}).get("vrp_lane")
    if block is None:
        return VrpLaneCfg()
    if not isinstance(block, dict):
        raise ValueError(f"income.vrp_lane must be a mapping, not {type(block).__name__}")
    return VrpLaneCfg(**block)


def vrp_lane_configured_on() -> bool:
    """True when the raw ``income.vrp_lane.mode`` says ``on``, whether or not the block loads.

    Read from the untyped mapping and never raising, so a mistyped block that still says ``on``
    counts (the premium trial yields to the lane on this, R-9; a block that will not load must not
    quietly bring the trial back). A bare YAML ``on`` loads as ``True`` and counts.
    """
    try:
        block = (get_config().risk.get("income") or {}).get("vrp_lane")
        if not isinstance(block, dict):
            return False
        mode = block.get("mode")
        return mode is True or (isinstance(mode, str) and mode.strip().lower() == "on")
    except Exception:
        return False


def get_leveraged_sizing_cfg() -> LeveragedSizingCfg:
    """The typed ``leveraged_sizing:`` block of ``config/risk_limits.yaml`` (defaults when absent)."""
    return LeveragedSizingCfg(**(get_config().risk.get("leveraged_sizing") or {}))


def get_cc_timing_cfg() -> CcTimingCfg:
    """The typed ``cc_timing:`` block of ``config/risk_limits.yaml`` (shipped defaults when absent).

    Parsed on every call and raises ``ValueError`` on an invalid block (a mistyped key included),
    at first use. ``breakout.delta_max`` must exceed ``covered_call.delta_min``: a guard at or
    below it is an empty band that would stop every call instead of pushing it out (ruling 42).
    """
    risk = get_config().risk
    cfg = CcTimingCfg(**(risk.get("cc_timing") or {}))
    delta_min = float((risk.get("covered_call") or {}).get("delta_min", 0.0))
    if cfg.breakout.delta_max <= delta_min:
        raise ValueError(
            f"cc_timing.breakout.delta_max ({cfg.breakout.delta_max}) must be above "
            f"covered_call.delta_min ({delta_min}): otherwise no call could ever pass"
        )
    return cfg
