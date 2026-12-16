# Web architecture

## Overview

The web layer is a Next.js frontend (`web/`) talking to a FastAPI backend (`src/api/`).
The backend runs as a separate process (`scripts/run_api.py`, port 8787) with no IBKR
connection and no clientId — it cannot reach the broker, by construction.

## The two-engine model (P2)

The API uses two SQLAlchemy engines on the same trading database
(`data/income_system.db`):

1. **The read-only engine** (`get_trading_engine`) opens the database via SQLite's
   `mode=ro` URI. Every route reads through this engine. An accidental INSERT raises
   `OperationalError` at the database layer — the guarantee is structural, not
   conventional.

2. **The write-scoped command engine** (`get_command_engine`) opens the same file
   read-write, but is imported from `src/api/commands.py` only. A `before_flush`
   listener (`WriteFenceViolation`) rejects any flush targeting a table other than
   `app_commands`, naming the offending table. `tests/test_web_fence.py` asserts no
   other module imports `get_command_engine`.

**Two documented exceptions to "every route reads through this engine"** (design invariant §4.2): the
universe composer (`routers/universe.py`) and, since Run 2 foundations (orchestrator ruling O-C1, 2026-11-19),
`GET /scoreboard` (`routers/scoreboard.py`). The scoreboard route calls `build_scoreboard` and
`protection_statuses`, which the EOD run shares and which read through the storage engine's `session_scope`: a
second read-write handle on the trading database used read-only (`src/reporting/` cannot write: it is fenced by
`tests/test_web_fence.py::test_reporting_never_writes_anything`). The follow-up that would remove the exception is a
session parameter on the builders (see STATUS.md).

The asymmetry is deliberate: **reads go through the read-only engine even for
commands** (`get_status` reads through `trading_session`, not `command_session`). The
write handle is used for inserts and nothing else.

```
console ──POST /commands──▶ API ──write-scoped engine──▶ app_commands (status=pending)
                             │
                             └────mode=ro engine───────▶ approvals · orders · fills
                                                         risk_verdicts · position_snapshots
                                                         system_settings · universe_overrides

approval_service._command_drain_loop        (every execution.poll_interval_seconds)
   approve / reject      → _process_button(approval_id, action)        [existing, unchanged]
   promote               → re-run single-ticker → gate → raise approval
   roll_request          → roll_pipeline.evaluate_roll(manual=True) → PENDING approval (roll only)
   halt / resume         → set_halted(True/False, reason)
   set_autonomy          → set_autonomy_level
   set_roll_mode         → set_roll_mode (auto | propose)
   set_income_target     → set_income_target (the pay card's monthly goal; display only)
    universe_add / remove → universe_overrides
    refresh               → get_positions + account → portfolio_snapshots (P3-P4 M1)
```

The drain runs inside `approval_service` (the process that holds the exec connection),
so applying a command — mutating `ApprovalRow`, inserting `OrderRow`, marking the
command `applied` — is one transaction with no partially-applied state to reason
about (spec §4.2). The drain writes `command_drain_heartbeat` to `system_settings`
at the end of every cycle (after the work, never before), so M2's `/options/controls`
can tell an operator their click is queued and nothing is picking it up.

The value process (`scripts/run_value.py`) drains the six `value_*` kinds itself (`command_drain` skips them,
`src/common/value_commands.VALUE_KINDS`) every `value.telegram.commands_poll_seconds` and between its slow
steps, and writes `value_drain_heartbeat` to `system_settings` after each drain, after the work. `GET
/value/book` reads it (`drain_healthy`, `drain_last_seen`), so a value tap's receipt can say the value
process is not checking (web overhaul Part 4).

## The portfolio snapshot spine (P3–P4)

The **write side** (P3–P4 M1) captures positions and account values into a `portfolio_snapshots`
table via two paths: the intraday monitor writes a row every 15 minutes (rate-gated, RTH-only),
and the operator can trigger an on-demand `refresh` command through the web console. The **read
side** (P3–P4 M2) serves four routes (`/portfolio/{summary,positions,campaigns,calendar}`) from a
three-rung fallback chain:

```
newest portfolio_snapshots row            source="monitor" | "refresh"
  ↓ (if empty)
newest position_snapshots + account       source="eod"
  ↓ (if both empty)
explicit empty state                      source="none", note="No snapshot captured yet"
```

The third rung is deliberate: a portfolio page rendering zeros from an empty database is
indistinguishable from a portfolio that is genuinely empty. The API's `read_portfolio` helper
returns a `PortfolioReading` with `source` and an optional plain-words `note`, so the UI can
render each rung distinctly — a monitored/refreshed account (fresh or stale), an EOD fallback
(daily snapshot), or "nothing captured yet" (brand new, no data at all). All values carry an
`as_of` timestamp derived from the row's capture time, never the request time, so the UI states
how old the data is. P3 M3 wired the four routes into the `/portfolio` console, and web overhaul Part 3 rebuilt it as
`features/portfolio/` (Part 4 deleted the first version's unmounted panels): `PortfolioPage` mounts `SummaryCard`
once at the top (it stays mounted across view changes, so a view change never refetches it), and three views
(`PositionsView`, `CampaignsView`, `CalendarView`) each self-fetch their own route rather than inheriting a
page-level assumption. What each reads from its response differs, though: `SummaryCard`, `PositionsView` and `CalendarView` read `source`
and `degraded` (and `SummaryCard` shows the API's `note` verbatim); `CampaignsResponse` carries neither field
(`{as_of, campaigns}` only — campaigns come from a live SQL read, not the snapshot freshness spine the other three
share), so `CampaignsView` reads neither.

## The API proxy

`web/lib/api.ts` fetches from `/api`, not from the upstream API directly. The proxy at
`web/app/api/[...path]/route.ts` injects `Authorization: Bearer ${API_TOKEN}` server-side.
`API_TOKEN` has no `NEXT_PUBLIC_` prefix, so Next.js cannot inline it into the client
bundle. This works under `next start` behind Tailscale; it does not survive a
Vercel-hosted frontend (a route handler in Vercel's cloud cannot reach a private API).

Because the proxy signs whatever reaches it, the console answers only on this computer (audit 2026-12-15, A12-F01):
`dev` and `start` bind to `127.0.0.1`, and `web/lib/requestGuard.ts` (called first in the route, before the token is read)
refuses a `Host` that is not `localhost`, `127.0.0.1` or `[::1]` (plus the names in `CONSOLE_ALLOWED_HOSTS`) with 403, a
POST or DELETE whose `Origin` or `Sec-Fetch-Site` says another site sent it with 403, and a POST that is not
`application/json` with 415. Behind Tailscale, `tailscale serve` proxies to the loopback address and the Tailscale name goes in
`CONSOLE_ALLOWED_HOSTS`.

## Databases

| Database | Owner | API access |
|---|---|---|
| `data/income_system.db` | the trading system | read-only (`mode=ro` URI) for every route; write-scoped for `app_commands` only |
| `data/research.db` | the research worker | read-write (the API's research routes read through a separate session) |

The two are separate `Base`/engine pairs so `create_all()` can never cross-build.

## Import fence

The web layer knows about the trading system. The trading system does not know the web
layer exists. `tests/test_web_fence.py` enforces this by grepping `engine/`,
`execution/`, and `strategies/` for `src.api` or `src.research` imports. `src/notify/`
is the exception — the drain loop lives there precisely because it is allowed to know
about both sides.

`src/reporting/` (P3-P4 M4) is the web layer's P&L engine — the paired realised-P&L builders the
`/pnl/*` surfaces read. It sits on the same read side of the fence as `src/api/` and
`src/research/`: it imports nothing from `src.claude`, and `engine/`/`execution/`/`strategies/`
may never import it (both asserted in `tests/test_web_fence.py`). One inversion is deliberate and
allowed: the fenced reconciler `src/claude/eval/reconcile.py` now imports the accounting rule
(`fill_economics` / `classify_outcome`) from the neutral read-only `src/reporting/legs.py`, not
the reverse — M4 Task 4.1 moved those functions **verbatim** out of the reconciler so both
consumers share one implementation. The fence stops `eval/` reaching the **engine**; it does not
stop `eval/` importing a read-only module.