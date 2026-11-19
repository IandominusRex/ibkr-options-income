# Commands — the intent queue runbook

> **For the operator at 3pm on a bad day.** This is the only part of the web layer that
> can move money. Every kind is documented here: what it does, what its payload looks
> like, what applies it, and how it fails.

## The model

A web click does not mutate the trading system directly. It enqueues a **command** —
a row in `app_commands` — and the trading process's **drain loop** applies it. This
means:

- A click that arrives while TWS is down still enqueues; the drain applies it when TWS
  comes back (or immediately, for commands that don't need the broker).
- A duplicate click (two taps on Approve) produces **one** command, not two — the
  second `POST` returns the first command's id with `200`, not a second `201`.
- In **live mode**, order-reaching intents get a `confirm_token` and sit `pending`
  until a second `POST /commands/{id}/confirm` supplies it. Paper mode skips this.

## Routes

| Method | Path | Auth | Notes |
|---|---|---|---|
| `POST` | `/commands` | owner | Enqueue an intent. `201` if new, `200` if dedupe returned the existing row (kinds with no dedupe key — halt/resume/set_autonomy/set_roll_mode/set_income_target/refresh/universe_add/universe_remove/news_brief/value_snapshot/value_analyse/value_refresh — always get `201`). For `kind: "universe_add"`/`"universe_remove"` specifically, an unknown `symbol` (not in the research symbol directory) is `404` here too, and a `universe_add` of a spreads-book underlying (SPY/SPX/XSP) is `422` `reserved_for_spreads_book`, before a command row can exist — the same check `POST`/`DELETE /universe/{list_name}/{symbol}` already do, closing a path that would otherwise let this generic route bypass those thin wrappers' validation. |
| `GET` | `/commands/{id}` | owner | Read one command's status (through the read-only engine). `404` if unknown. |
| `POST` | `/commands/{id}/confirm` | owner | Supply the `confirm_token` for a live-mode order-reaching intent. `204` on success. `403` on a wrong or missing token (the token is NOT cleared). `409` when the command is not awaiting confirmation. |
| `POST` | `/universe/{list_name}/{symbol}` | owner | Thin wrapper: creates a `universe_add` intent. `422` if `list_name` is not `would_own`/`watchlist`. `404` if `symbol` is not a known SEC filer. `422` (`reserved_for_spreads_book`) for a spreads-book underlying (SPY/SPX/XSP). Response is the same `CommandStatus` shape as `POST /commands`. See `docs/web/api.md` and the `universe_add` section below. |
| `DELETE` | `/universe/{list_name}/{symbol}` | owner | Thin wrapper: creates a `universe_remove` intent. Same `422`/`404` as above, plus `409` when removing an `actively_wheeling` symbol from `would_own`. See the `universe_remove` section below. |

Every route requires the `owner` role. A viewer token gets `403`.

## Request body

```json
{ "kind": "approve", "payload": { "approval_id": 42 } }
```

A wrong-shaped `payload` returns `422` with the validation errors.

## Response — `CommandStatus`

| Field | Type | Notes |
|---|---|---|
| `id` | int | The command id |
| `kind` | string | The `CommandKind` |
| `status` | `"pending"` \| `"applied"` \| `"failed"` \| `"expired"` | |
| `result` | object \| null | What happened — on failure, `{reason, detail}` |
| `needs_confirmation` | bool | `true` when a live-mode `confirm_token` is outstanding |
| `confirm_token` | string \| null | Present only while a live-mode token is outstanding — the owner supplies it back via the confirm route; cleared on confirm, absent in paper mode |
| `created` | bool | (POST only) `true` if a new row was inserted, `false` if a dedupe returned the existing one |
| `created_at` | datetime | |
| `applied_at` | datetime \| null | |
| `as_of` | datetime | Response envelope stamp |

### The live-mode flow, as an ordered list

When `LIVE_TRADING=true` and the kind can reach an order (`approve`, `promote`,
`roll_request`, `discretionary_confirm`, `value_approve`, `value_trim`; the API's
`_LIVE_CONFIRM_KINDS`), one click is not enough. Follow these steps:

1. Click **Approve** (or the equivalent action) in the console. A first
   confirmation dialog opens showing the exact contract and contract count.
2. Confirm the first dialog. The API stores the intent with a `confirm_token`
   and returns `needs_confirmation: true`. **Nothing has been applied yet** —
   the drain skips this command until the token is released.
3. A **second, clearly labelled LIVE confirmation** opens in the console. This
   is not a repeat of the first dialog: it names the kind, says this is the
   mandatory live-trading release, and reminds you the execution-time
   `[CONFIRM LIVE]` Telegram step still fires afterwards.
4. Release it. The console `POST /commands/{id}/confirm` with the token; on
   `204` the token is cleared and the **next drain cycle** applies the intent.
5. If you cancel the second dialog instead, the intent stays queued awaiting
   confirmation. It does not apply; it expires with the approval TTL.

A wrong token never clears the field — the command stays pending, fail closed.
The token expires with `approval.ttl_minutes`; the drain's expiry sweep moves
an unconfirmed command to `expired`, never applies it. In paper mode no token
is issued, steps 2-4 do not happen, and the drain applies normally.

---

## Every kind

### `approve` — approve a pending approval

- **Payload:** `{ approval_id: int }`
- **Dedupe key:** `approve:{approval_id}`
- **Applied by:** M3. The drain's handler calls `_process_button(approval_id,
  "approve")` — the exact function the Telegram Approve button runs, unchanged.
  Sets `ApprovalRow.status = approved`, copies the frozen N2a snapshot onto a
  `QUEUED` `OrderRow`, and the executor picks it up when the exec connection is
  available.
- **Already decided is not a failure.** If Telegram got there first,
  `_process_button` returns "Already {status}" and mutates nothing; the command
  is still marked `applied` with that text in `result.decision`. The four
  idempotency layers (spec §4.5) mean a replayed or racing approve can never
  create a second order.
- **TWS down does not lose the decision.** The approve needs no broker
  connection: it creates a `QUEUED` order, and `process_queued_orders` submits
  it when the exec connection returns.
- **Live mode:** `needs_confirmation = true` — requires a `POST /commands/{id}/confirm`
  before the drain will process it.
- **Failure modes:** `approval_not_found` (no such `approval_id`).
- **Milestone:** M3.

### `reject` — reject a pending approval

- **Payload:** `{ approval_id: int }`
- **Dedupe key:** `reject:{approval_id}`
- **Applied by:** M3. The drain's handler calls `_process_button(approval_id,
  "reject")` unchanged: sets `ApprovalRow.status = rejected` and records the
  `USER_REJECTED` outcome. No order is created. An already-decided approval
  applies neutrally, same as approve.
- **Live mode:** No confirmation needed — rejecting cannot reach an order.
- **Failure modes:** `approval_not_found`.
- **Milestone:** M3.

### `promote` — promote an assessed contract to the approval queue

- **Payload:** `{ candidate_id: str, symbol: str, strategy: str, strike: float, expiry: date, value_put: bool = false }`
  — `value_put` (value book Part 5, declared in the schema since Part 6 ruling 8) marks a value-suggested
  put; the drain checks its strike against the value book's ceiling (`above_value_ceiling` below).
- **Dedupe key:** `promote:{candidate_id}`, scoped to `status == "pending"` rows only (fixed
  2026-09-11 — see STATUS.md's former "Remaining known issues" entry). `candidate_id` is stable
  across rescans, so a global dedupe key used to permanently block a fresh promote of the same
  contract once the first request had already been applied — days or months later, re-promoting
  after the original approval expired silently no-op'd with the OLD command's stale `applied`
  receipt instead of actually re-pricing and re-gating. `enqueue_command` now only matches an
  existing row for this key while it is still `pending` — two clicks while one is in flight still
  collapse to one command, but once that command is applied/failed/expired the key is live again.
- **Applied by:** M4 Task 4.2. The drain handler (`src/notify/command_drain.py`'s `_promote`)
  re-prices and re-gates the requested contract **right now** — it re-runs the single-ticker
  pricing path (`src.orchestrator.scan._price_and_gate_ticker`: fresh chain, fresh analytics,
  the real CC/CSP screens, the real score, the real Rules Engine) for `payload.symbol`, then
  searches the gate-passed output for the exact `(strategy, strike, expiry)` requested. Only on
  a match that still clears the gate does it call
  `src.execution.promote_pipeline.queue_promoted_for_approval`, which persists the fresh
  `TradeCandidate` as a `CandidateRow` and raises a **PENDING** `ApprovalRow` (frozen snapshot,
  N2a) — mirroring `roll_pipeline.queue_roll_candidate`'s `has_active_order` guard, so a
  replayed drain against a candidate that already has an active order is `applied` (not
  failed) with `result = {"approval_id": null, "note": "order_already_active"}` rather than a
  second order. `has_active_order` checks for an `OrderRow`, not an `ApprovalRow`, so this
  guards against a second *order*, not against every replay timing: a replay landing in the
  narrow window after the first approval is raised but before its command is marked `applied`
  (no `OrderRow` exists yet) can still raise a second PENDING approval for the same candidate.
  Pre-existing in the `roll_pipeline` pattern this mirrors, not introduced by this milestone.
  Nothing from the stored `RiskVerdictRow` reaches the approval except the
  `(candidate_id, symbol, strategy, strike, expiry)` used to select which contract to look for
  — every number on the resulting approval comes from this fresh run.
- **Live mode:** `needs_confirmation = true`.
- **Failure modes:** `broker_unavailable` (no `ib` — see below), plus the table below.
- **Reachable from the console since Task 4.3:** the Assessed tab's `<AssessedRow/>`
  renders a Promote button on any row where `promotable` is true, opens the same
  `ConfirmAction` → `submitCommand` → `CommandReceipt` shape `<DecideControls/>` uses for
  approve/reject (including the live-mode second confirmation), and on `applied` links to
  the new approval via `result.approval_id`. A `score_floor` row's confirmation additionally
  shows the score and this table's configured-minimum note, so promoting below a
  self-configured bar is not a surprise.
- **Milestone:** M4 (Task 4.2 backend, Task 4.3 frontend).

**The promote failure-reason table (Task 4.2).** If `ib is None` the command fails immediately
with `broker_unavailable` — a promote needs a fresh chain and cannot be honestly served without
one. Otherwise, when the fresh run does not end in a new PENDING approval, the command fails
with the most specific reason available:

| Situation | `reason` | `detail` |
|---|---|---|
| The chain fetch failed **or** the fresh analytics/account fetch failed outright | `chain_unavailable` | the provider's message (chain fetch), or `{"stage": "analytics" \| "account", "detail": <human text>}` (analytics/account fetch — `_price_and_gate_ticker` raised `TickerPricingAborted` before a chain was even screened) |
| The contract no longer prices | `contract_not_priced` | how many contracts were priced |
| The Rules Engine now rejects it | `gate_rejected` | the verdict's `reasons` list, verbatim |
| It priced but scored below the floor | `score_below_minimum` | the score and the threshold |
| A value-suggested put (`value_put: true`, value book Part 5) is struck above the value book's ceiling, or the name has none | `above_value_ceiling` | the strike and the ceiling (`null` when none) |

`chain_unavailable` is deliberately one reason covering two internal causes: a chain-fetch
failure and an analytics/account-fetch failure both mean the same thing to the operator — there
is no fresh, honest price for this ticker right now — so an analytics/account-fetch failure is
not given its own fifth reason code; it folds into `chain_unavailable`, with the failed stage
named in `detail` instead.

A `gate_rejected` outcome is a success of the design, not a bug — the gate changing its mind
between the original scan and the promote is exactly the mechanism working, so its reasons are
surfaced verbatim, never softened or summarized.

**The promotable-stage guard (Task 4.1).** `POST /commands` refuses a `promote` before any
`app_commands` row is created, unless the candidate's most recently assessed `risk_verdicts` row
(`candidate_id` is not unique — the same candidate can be assessed differently across scan runs,
so this means the newest by `created_at`) is at one of exactly three stages. This is spec §5.2's
promotable table, verbatim:

| Stage | Meaning | Promotable |
|---|---|---|
| `GENERATOR` | failed a strategy filter (delta band, DTE, liquidity, ROC) | **no** |
| `RISK_GATE` | failed the deterministic Rules Engine | **no** |
| `SCORE_FLOOR` | cleared the gate, scored below `min_candidate_score` | **yes, flagged** |
| `DEDUPE` | a better strike for the same underlying and strategy won | **yes** |
| `TOP_N` | good enough, but `max_new_positions_per_run` was already full | **yes** |
| `PASSED` | surfaced for approval | already an approval |

`DEDUPE` and `TOP_N` mean the Rules Engine said yes and the score floor said yes; only the
ranking dropped the contract — promoting one is the operator disagreeing with a ranking, which
is a judgment call the operator is entitled to make. `SCORE_FLOOR` is promotable but flagged,
because the contract fell below a bar the operator themselves configured.

`RISK_GATE` and `GENERATOR` are never promotable — the gate saying no is the whole point of the
gate — and `PASSED` is refused because it already has an approval. A refusal is `409` with
`{"reason": "stage_not_promotable", "stage": <the stage>}` and **leaves no command row behind**,
so the assessed browser cannot accumulate failed intents against contracts that were never
eligible. An unknown `candidate_id` (no assessed row at all) is `404`, not `409`. The guard reads
through the read-only trading-database engine, never the write-scoped command engine.

### `roll_request` — ask the system to propose a roll for an open short

- **Payload:** `{ position_symbol: str }` — the OCC symbol of the open short, exactly as
  `GET /options/shorts` returns it.
- **Dedupe key:** `roll_request:{position_symbol}`, scoped to `status == "pending"` rows only
  (fixed 2026-09-11, same defect and fix as `promote` above) — a bare symbol is a permanent key,
  so before this fix a second `roll_request` for a symbol months later, on an entirely different
  position, deduped to the first, already-`applied` command and silently no-op'd instead of
  proposing a fresh roll.
- **Applied by:** M5 Task 5.1; decision path replaced by the 2026-10-11 roll redesign
  (docs/superpowers/plans/2026-10-11-roll-redesign.md). The drain handler
  (`src/notify/command_drain.py`'s `_roll_request`) resolves the position from a live portfolio
  read and calls `src.execution.roll_pipeline.evaluate_roll(..., manual=True)` — **the same call
  the intraday monitor makes** on a strike breach. `evaluate_roll` runs the targeted roll fetch
  (the short itself + a few same-or-better later strikes), the roll policy
  (`strategies/roll_policy.decide`: roll / assign / let called away / close / hold), a
  decision-time Rules Engine pass, and — only for a `roll` — raises a **PENDING** `ApprovalRow`
  with the frozen snapshot. Two steps, never one: this proposes; the operator approves the
  proposal through the same path as every other approval (§6.1). No order is placed by a roll
  request. The operator asked, so no trigger gate applies (a web request can ask about a short
  that is not breached); the policy and its limits apply unchanged.
- **Result on success:** `{"approval_id": int, "candidate_id": str}` — link the receipt to
  `/options/{approval_id}`.
- **The web roll is the monitor's roll.** Both paths call `evaluate_roll`; the roll's economics
  live in `config/settings.yaml → roll:` (`RollCfg`) and the roll policy, and the handler adds no
  bounds of its own and relaxes none. `tests/test_write_path_invariants.py` pins that no economic
  token leaks into the drain and that both paths share the one decision function.
- **Live mode:** `needs_confirmation = true`.
- **Failure modes:** the table below — five distinguishable outcomes, each rendered honestly.
  `position_not_found` (the OCC symbol is not in the live portfolio) is a sixth.
- **Milestone:** M5 (Task 5.1 backend, Task 5.2 frontend); roll redesign 2026-10-11.

**The roll_request reason table.** If `ib is None` the command fails immediately with
`broker_unavailable`. Otherwise, when the policy does not end in a new PENDING roll approval, the
command fails with the most specific reason available:

| Situation | `reason` | `detail` |
|---|---|---|
| `ib is None` | `broker_unavailable` | none |
| The position is not an open short option (a long, or a stock) | `not_an_open_short` | none |
| The roll fetch returned nothing, or no quote for the short itself | `chain_unavailable` | `{"detail": str}` |
| The policy decided anything other than a roll (assign / let called away / close / hold), or the Rules Engine refused the constructed roll | `no_qualifying_roll` | `{"decision": action, "reason": code}` — e.g. `{"decision": "assign", "reason": "net_below_floor"}` |
| A PENDING roll approval or a working roll order already exists for this short (matched by conId, else contract) | `roll_already_working` | `{"approval_id": int}` — the in-flight proposal (`-1` for a working order with no approval row) |

`roll_already_working` is checked by `roll_pipeline.pending_roll_approval_for` before any fetch,
against the short being rolled rather than a candidate id — so it holds however the new leg's
strike or expiry would rank on a fresh chain.

### `halt` — halt the system

- **Payload:** `{ reason: str = "" }` — capped at 200 characters (`422` past that:
  the reason is rendered by `/status` and the console's halt banner, and an
  unbounded string in a settings value is a rendering bug waiting to happen).
  Unknown keys are `422`. An empty reason is stored as
  `"halted from the web console"` so `/status` and the console always say something.
- **Dedupe key:** `None` (may repeat — halting an already-halted system is `applied`,
  not `failed`; the operator's intent is satisfied either way).
- **Applied by:** M6 Task 6.1. Sets the same `execution_halted` kill switch
  Telegram's `/halt` sets (`system_settings.set_halted`) — one halt flag, read
  through `HALT_KEY` by every consumer. Auto-close still runs (closing risk should
  never wait for a human tap). Applies with TWS down: halting matters most
  exactly when something is wrong, and "TWS is unreachable" is a common shape of
  wrong.
- **Live mode:** No confirmation needed, by design — a halt must never be slowed by
  a second step (the live token is for intents that can reach an order; a halt is
  not one). Pinned by `tests/test_write_path_invariants.py::
  test_control_kinds_never_require_live_confirmation`.
- **Notification:** the handler sends a Telegram message, so a halt raised from the
  browser is visible to the operator wherever they are.
- **Failure modes:** none (beyond a dead drain, which the receipt states in words).
- **Milestone:** M6, built.

### `resume` — resume the system after a halt

- **Payload:** `{}` (empty; unknown keys are `422`, so a client typo is caught
  rather than ignored).
- **Dedupe key:** `None` (may repeat). Resuming an un-halted system is `applied`,
  not `failed` — the same idempotency shape as halt.
- **Applied by:** M6 Task 6.1. Clears the kill switch via `set_halted(False)` and
  records who released it in the command's `result` (`released_by`), because
  releasing the kill switch re-arms execution. Applies with TWS down.
- **Live mode:** No confirmation needed (same asymmetry as halt). The console side
  is deliberately heavier: resume requires the typed word RESUME while halt is one
  click — failing to halt when you meant to costs far more than halting when you
  did not.
- **Notification:** the handler sends a Telegram message.
- **Failure modes:** none (beyond a dead drain).
- **Milestone:** M6, built.

### `set_roll_mode` — auto-execute rolls or propose them

- **Payload:** `{ mode: "auto" | "propose" }` — anything else, or an unknown key, is `422` at
  parse time.
- **Dedupe key:** `None` (repeatable; setting the same mode twice is harmless).
- **Applied by:** `command_drain._set_roll_mode`. Persists `system_settings.roll_mode`, which
  `may_auto_roll` reads each time `roll_pipeline.evaluate_roll` queues a roll: `auto` (default)
  approves and queues it without a tap when the autonomy rung allows; `propose` leaves it PENDING
  for an Approve tap. The Rules Engine gate, the queue re-gate and the send-time check are the same
  either way. No evidence gate: `propose` is the conservative side.
- **Live mode:** No confirmation needed (control kind — it cannot reach an order by itself).
- **Notification:** the handler sends a Telegram message.
- **Failure modes:** none (beyond a dead drain). Never needs the broker.
- **Web:** `RollModeControl`, beside `AutonomyControl` in the controls strip and the Bot sheet;
  `GET /options/controls` returns `roll_mode`.

### `set_income_target` — the monthly income goal on Home's pay card

- **Payload:** `{ mode: "off" | "fixed" | "pct_of_account" | "pct_of_amount", amount?, pct?, base? }`.
  `fixed` needs `amount` (USD a month, up to 1,000,000); `pct_of_account` needs `pct` (percent a
  month, `0 < pct <= 20`, the same bound as `web.monthly_income_target_pct`); `pct_of_amount`
  needs `pct` and `base` (USD, up to 1,000,000,000); `off` takes nothing. A field that does not
  belong to the mode, a missing one, an out-of-range one or an unknown key is `422` at parse time.
- **Dedupe key:** `None` (repeatable; the last write wins).
- **Applied by:** `command_drain._set_income_target`. Persists `system_settings.income_target`
  (JSON) and returns `{ target, previous }`. `GET /pnl/target` and `GET /pnl/month` read it; with no
  row they fall back to the legacy `web.monthly_income_target_pct`, and an explicit `off` row beats
  that fallback.
- **Live mode:** No confirmation needed. It is display only: nothing in the Rules Engine, sizing,
  scan or execution path reads it.
- **Notification:** none.
- **Failure modes:** none (beyond a dead drain). Never needs the broker.
- **Web:** the target card on More (`features/more/TargetCard`).

### `set_autonomy` — change the autonomy level

- **Payload:** `{ level: "observe" | "manual" | "whitelist" | "full" }` — anything
  outside the four rungs is `422` at parse time, before a command row exists, and
  is never coerced. Unknown keys are `422`.
- **Dedupe key:** `None` (may repeat — setting the same level twice is harmless).
- **Applied by:** M6 Task 6.1. Persists the new level through
  `system_settings.set_autonomy_level`, the same key Telegram's `/autonomy` writes.
  Promotion is refused the same way Telegram refuses it — `promotion_blockers` must
  be empty — so the web is not the rung ladder's back door. Demotion (including a
  same-rung no-op) always applies.
- **Live mode:** No confirmation needed (control kind).
- **Notification:** the handler sends a Telegram message.
- **Failure modes:** `promotion_refused` (`result.detail.blockers` carries the
  unmet criteria, rendered by the receipt). Reads the trading DB (local SQLite),
  never the broker.
- **Milestone:** M6, built.

### `universe_add` — add a symbol to a universe list

- **Payload:** `{ symbol: str, list_name: "would_own" | "watchlist" }`
- **Dedupe key:** `None` (may repeat — an add/remove is an idempotent upsert, same shape
  as halt/resume/set_autonomy; repeating one just re-applies). Fixed in the M7 final-review
  round: a stable `universe_add:{list_name}:{symbol}` key let a later, semantically different
  request against the same symbol dedupe to an already-`applied` row from an earlier request
  (e.g. remove -> add -> remove would silently no-op on the second remove).
- **Reachable from the console since Task 7.4:** `POST /universe/{list_name}/{symbol}` is a
  thin wrapper that validates and enqueues this exact intent, returning the same
  `CommandStatus` shape `POST /commands` returns — see the route in the table above.
- **Applied by:** M7 Task 7.4. The drain handler (`src/notify/command_drain.py`'s
  `_universe_add`) upserts a `UniverseOverrideRow` with `action="add"` via
  `src.storage.universe_overrides.set_override`, then calls
  `invalidate_universe_cache()` so the edit is live in this process at once, not up to 60s
  later. Idempotent: repeating it re-applies the same upsert, same idempotency shape as
  halt/resume/set_autonomy. Sends no Telegram notification — a universe edit is reversible,
  non-urgent config, not a safety-critical control. Applies with `ib is None`.
- **Live mode:** No confirmation needed.
- **Failure modes:** none — all real validation happens **before** a command row can exist,
  at the API boundary: `list_name` outside `{would_own, watchlist}` is `422` (enforced by
  `Literal` typing on both the `POST /universe/{list_name}/{symbol}` path parameter and
  `UniversePayload.list_name`, so `sectors`/`leveraged_etfs`/`strike_bands`/
  `actively_wheeling` can never become a command), and an unknown `symbol` (not in the
  research symbol directory) is `404` — checked both by `POST /universe/{list_name}/{symbol}`
  and, since the M7 final-review round, by the generic `POST /commands` route too
  (`src/api/deps.py::assert_known_symbol`, shared by both), so the generic route can no
  longer be used to bypass the thin wrapper's symbol check. A `universe_add` of a spreads-book
  underlying (SPY/SPX/XSP — `config/spreads.yaml → book_underlyings`) is `422`
  `reserved_for_spreads_book` at both routes (`src/api/deps.py::assert_not_reserved`). The one
  drain-side failure is defence in depth for that same case: `_universe_add` fails
  `reserved_for_spreads_book`, and the composer drops any older `add` row for such a symbol.
  Every other command that reaches the drain is valid and applies.
- **Milestone:** M7, built (Task 7.4; boundary check closed at the generic route in the
  final-review round).

### `universe_remove` — remove a symbol from a universe list

- **Payload:** `{ symbol: str, list_name: "would_own" | "watchlist" }`
- **Dedupe key:** `None` (may repeat — an add/remove is an idempotent upsert, same shape
  as halt/resume/set_autonomy; repeating one just re-applies).
- **Reachable from the console since Task 7.4:** `DELETE /universe/{list_name}/{symbol}` is
  a thin wrapper that validates and enqueues this exact intent.
- **Applied by:** M7 Task 7.4. The drain handler (`_universe_remove`) upserts a
  `UniverseOverrideRow` with `action="remove"` — **never `clear_override`**: a remove always
  means "record an override that suppresses this symbol," whether it started in the YAML
  base or was itself an override-add; deleting the row would silently do nothing for a
  YAML-base symbol. Also calls `invalidate_universe_cache()`. Sends no Telegram
  notification. Applies with `ib is None`.
- **Live mode:** No confirmation needed.
- **Failure modes:** none — same boundary-first validation as `universe_add` (including the
  generic `POST /commands` route's `404` check since the final-review round), plus one more
  check specific to removal: removing a symbol that is in `actively_wheeling` **from
  `would_own`** is `409` with `{"reason": "actively_wheeling", "symbol": ...}` — you cannot
  stop being willing to own something you are actively wheeling. This guard is
  `would_own`-only, mirroring the composer's own remove-guard (`src/common/universe.py`):
  removing the same symbol from `watchlist` is harmless and is not blocked. It is enforced
  only by the thin `DELETE /universe/{list_name}/{symbol}` wrapper, not by the generic
  `POST /commands` route — the composer's own remove-guard in `effective_universe()` makes
  that asymmetry safe regardless of which route an override row came in through, so only the
  symbol-existence check needed closing at the generic route. As with `universe_add`, a
  command that reaches the drain is always valid and always applies.
- **Milestone:** M7, built (Task 7.4; boundary check closed at the generic route in the
  final-review round).

### `refresh` — capture the portfolio now

- **Payload:** `{}` (empty)
- **Dedupe key:** `None` (may repeat — two refreshes in a row both apply; there is nothing
  to dedupe because each writes its own snapshot row)
- **Applied by:** the `_refresh` handler in `src/notify/command_drain.py` (registered
  2026-09-09, P3/P4 M1 Task 1.4). It fetches current positions and account values through
  the drain's live IB connection and appends **one** `portfolio_snapshots` row with
  `source="refresh"`. It ignores the monitor's interval gate — that gate is the monitor's
  cadence control, not a rate limit on the operator — but the row it writes still counts
  toward the gate, because the gate reads the table's newest `captured_at`.
- **Sent from:** the Refresh button on Portfolio and the refresh icon (`components/shell/RefreshButton`, `scope="broker"`) on Home and on a position's page, through the one `useBrokerRefresh` flow. When the command ends the page asks for every query again; a `broker_unavailable` or `failed` result, or a drain that is not draining, is said in words beside the icon and the page keeps its last reading.
- **Live mode:** No confirmation needed. A refresh creates no candidate, no approval, and no
  order — it is a data capture, not a trade intent, and it reaches no order path at any
  point (asserted by `tests/test_drain_refresh.py`).
- **Failure modes:** `broker_unavailable` (no IB connection at drain time — the handler
  refuses to write a row of whatever the last known state was; also raised when the
  positions/account fetch itself fails), and `snapshot_failed` (the write returned `None` —
  a storage failure, reported as its own reason rather than `handler_error`).
- **Result:** `{"captured_at": "<iso UTC>", "positions": <int>, "snapshot_id": <int>}` — the
  receipt says what was actually captured, not just "applied".
- **Notifications:** none. A refresh is reversible, non-urgent, and not a safety-critical
  control (the same reasoning that keeps `universe_add`/`universe_remove` silent while
  halt/resume notify).
- **Milestone:** M1 of P3/P4 (built, Task 1.4).

### `ledger_import` — import an IBKR Activity Statement CSV into the trade ledger

- **Payload:** `{ filename: str (<= 200 chars), content: str }` — `content` is the CSV text as
  the browser read it (the web proxy is JSON-only, so this travels as a string, not a file
  upload). `content`'s size is enforced server-side against `ledger.upload_max_bytes` (default 5
  MiB, config) at parse time via a `field_validator` — `422` past that, read fresh on every
  validation so lowering the config value actually narrows what `POST /commands` accepts, not
  just a client-side hint.
- **Dedupe key:** `None` (may repeat). Two imports of the same statement are harmless: `ingest`
  dedupes every row by its own key, so a replayed or duplicate import changes nothing.
- **Applied by:** docs/superpowers/plans/2026-10-05-trade-ledger.md Tasks 1-12. The drain's
  `_ledger_import` handler (`src/notify/command_drain.py`) is `async def` — parsing a multi-MB
  statement and ingesting it (hashing every row, the order/exec twin-match pass) is CPU-bound
  work, so the whole parse-and-ingest runs inside one `asyncio.to_thread` call rather than
  blocking the event loop the command-drain cycle and every other in-flight handler share. It
  rejects a `.pdf` upload before parsing (by filename extension or a literal `%PDF` content
  prefix), then calls `src.ledger.activity_csv.parse_activity_csv` and
  `src.ledger.ingest.ingest(..., source="csv")` — the same code path
  `python -m scripts.ledger_import` uses for a CLI import (`SETUP.md` §15). **The uploaded
  content never lingers:** a `finally` block (`_strip_upload`) overwrites the command row's
  payload with `{"filename", "content_bytes": <size>}` once the import has been handled —
  applied or failed — so a 5 MB statement is never retained in `app_commands`. That strip is
  itself wrapped in its own try/except so a failure in it can never mask the real result or
  `CommandFailed` the import itself produced.
- **Result on success:** `{"run_id": int, "counts": {...}, "warnings": int}` — `counts` is the
  same per-kind breakdown (`new`/`duplicate`/`superseded`/`cash_new`/…) `ingest` always returns.
- **Live mode:** No confirmation needed — importing a statement cannot reach an order.
- **Failure modes:** `pdf_not_supported` (the upload is a PDF, not the CSV export of an Activity
  Statement — IBKR's PDF statements aren't parsed); `not_an_activity_statement` (`detail`: the
  parser's message — the text isn't a recognisable IBKR Activity Statement CSV at all, e.g. a
  foreign file); `parse_errors` (the CSV parsed, but at least one Trades-section row was
  unreadable, which poisons the whole import rather than risk silently dropping executions);
  `account_mismatch` (the statement's account doesn't match the account the ledger is already
  locked to — see the account-lock note in `CLAUDE.md`/`STATUS.md`). The latter two failures
  carry `{"run_id": int, "errors": [...]}` in `detail` — the parse errors or ingest result that
  caused the refusal.
- **Reachable from:** the upload control on `/ledger/import` (`components/ledger/ImportView.tsx`
  reads the file as text and submits `{filename, content}`), `POST /commands` directly, or
  `python -m scripts.ledger_import` (the CLI, same code path).
- **Milestone:** Trade ledger (docs/superpowers/plans/2026-10-05-trade-ledger.md, backend Tasks
  1-12, web pages Tasks 13-16).

### `ledger_annotate` — edit an operator note/tag/outcome-override on a ledger trade

- **Payload:** `{ order_key: str (exactly 16 lowercase-hex chars), notes?: str (<= 2000 chars),
  tags?: list[str] (<= 20 items, each <= 32 chars), outcome_override?: LedgerOutcome | "" | null,
  exclude_from_stats?: bool }` — every field but `order_key` is optional, and **only the fields
  actually present in the request are applied** (`model_fields_set`, not truthiness): an omitted
  `notes` leaves the existing note untouched, while an explicit `notes: ""` clears it.
  `outcome_override: ""` is the sentinel that clears a prior override back to `None` — a real
  outcome string never collides with it, since `""` isn't a `LedgerOutcome` value.
- **Dedupe key:** `None` (may repeat). The handler is an upsert keyed on `order_key`'s own
  uniqueness, same idempotency shape as `halt`/`resume`/`set_autonomy`/the universe kinds —
  repeating an annotate just re-applies the same (or a different) set of edits, last write wins.
- **Applied by:** docs/superpowers/plans/2026-10-05-trade-ledger.md Tasks 1-12. The drain's
  `_ledger_annotate` handler calls `src.ledger.annotations.annotate`, the only writer of
  `trade_annotations` — it upserts a row for `order_key` (creating one with blank defaults if
  none exists yet) and applies only the keys the payload actually set. `order_key` is the
  source-independent key `src/reporting/trade_ledger.py::group_orders` derives (contract + ET
  date + sign + \|qty\| + an ordinal, deliberately excluding price), so an annotation survives
  any later re-import of the same history.
- **Result:** `{"order_key": str, "updated": [<sorted field names that were actually set>]}`.
- **Live mode:** No confirmation needed — an annotation is operator metadata, never an order.
- **Failure modes:** none beyond the generic (no `CommandFailed` path in this handler — an
  unknown `order_key` simply creates a fresh, otherwise-blank annotation row rather than 404ing,
  since the ledger has no independent notion of "that trade doesn't exist" at the annotation
  layer).
- **Reachable from:** the trade panel on `/ledger/trades` and `/ledger/ticker/[symbol]`
  (`components/ledger/TradePanel.tsx`), or `POST /commands` directly.
- **Milestone:** Trade ledger (backend Tasks 1-12, web pages Tasks 13-16).

### `ledger_ca_reviewed` — flag a corporate action as human-reviewed

- **Payload:** `{ corporate_action_id: int }`.
- **Dedupe key:** `None` (may repeat — re-flagging an already-reviewed action is harmless).
- **Applied by:** docs/superpowers/plans/2026-10-05-trade-ledger.md Tasks 1-12. The drain's
  `_ledger_ca_reviewed` handler calls `src.ledger.annotations.mark_corporate_action_reviewed`,
  which sets `BrokerCorporateActionRow.reviewed = True` for the given id. Corporate actions are
  **flagged for human review, never auto-applied to cost basis** — this command only records
  that a human looked at it; it changes no financial figure.
- **Result:** `{"corporate_action_id": int}`.
- **Live mode:** No confirmation needed.
- **Failure modes:** `not_found` (no `BrokerCorporateActionRow` with that id).
- **Reachable from:** the corporate-actions list on `/ledger/import`
  (`components/ledger/ImportView.tsx`, fed by `GET /ledger/imports`), or `POST /commands` directly.
- **Milestone:** Trade ledger (backend Tasks 1-12, web pages Tasks 13-16).

### `news_brief` — ask for an on-demand news brief

- **Payload:** `{ symbol: str }` — `^\$?[A-Za-z][A-Za-z0-9.\-]{0,9}$`, extra keys refused. A leading
  `$` and lower case are accepted and normalised (`$nvda` → `NVDA`).
- **Dedupe key:** `None` (may repeat). The news process dedupes instead: a symbol already
  `pending`/`running`, or finished within `news.briefs.dedupe_minutes`, returns the existing request id.
- **Applied by:** docs/superpowers/plans/2026-10-09-news-thread.md Task 30. The drain's
  `_news_brief` handler makes one `news_requests` insert through
  `src.news.briefs.enqueue_brief(symbol, "web")` — the only `src.news` module this process may import
  (spec §10.7). The news process (`scripts/run_news.py`) claims the request, collects fresh headlines,
  builds the card, posts it to the News thread and explains it. The drain creates no candidate,
  approval or order and sends **no Telegram message**: the brief itself is the notification.
- **Result:** `{"request_id": int, "symbol": str}`.
- **Live mode:** No confirmation needed — it cannot reach an order.
- **Failure modes:** `invalid_symbol` (the symbol fails `normalize_symbol`; the API's payload pattern
  normally stops this first, so it only appears for a row written around the API).
- **Reachable from:** the "Request fresh brief" action on `/news/[symbol]`, which then polls
  `GET /news/ticker/{symbol}` for the brief, or `POST /commands` directly. Telegram's
  `/news TICKER` enqueues the same request directly (`origin: "telegram"`), not through this kind.
- **Milestone:** News thread (docs/superpowers/plans/2026-10-09-news-thread.md Tasks 28-30).

### `discretionary_order` — open a manual `/buy` or `/sell` intent (Run 2 foundations Task 22)

- **Payload:** `{ side: "BUY" | "SELL", symbol: str, qty: int }` — symbol `^\$?[A-Za-z][A-Za-z0-9.\-]{0,9}$`
  (a leading `$` and lower case are normalised), `qty` a whole number from 1 to 1,000,000, extra keys refused.
- **Dedupe key:** `None` (each request is its own intent).
- **Applied by:** the drain's `_discretionary_order` handler: `src.execution.discretionary_orders.request`
  writes one `discretionary_intents` row (`requested_by: "web"`), measures it (a fresh quote and the Rules
  Engine's gate on live IV; the envelope before and after and the budget used) and posts the same card as
  Telegram's `/buy` to the account thread. **It sends nothing.** A gate refusal (any reason but the budget
  alone) leaves the intent `refused`; a buy over `envelope.discretionary_budget_points` (5) stays `pending`
  with `over_budget: true`, and needs a typed reason (at least 10 characters) on the confirm.
- **Result:** `{"intent_id": int, "status": "pending" | "refused", "within_budget": bool,
  "over_budget": bool, "reasons": [str], "numbers": {s10_before, s10_after, s20_*, uew_*, t20_*, the limits,
  budget, budget_used_*, budget_left_*, mid, measured_at, over_budget}}`. The web then polls
  `GET /discretionary/intents/{id}` (read-only).
- **Live mode:** No confirmation: it opens an intent and sends nothing.
- **Failure modes:** none of its own; a refusal is a normal result (`status: "refused"` and the reasons), and an
  unconnected broker refuses the intent with `broker not connected: nothing was sent`.
- **Reachable from:** the manual order form (`ManualOrder`, Task 23), or `POST /commands` directly.

### `discretionary_confirm` — send a manual intent (Run 2 foundations Task 22)

- **Payload:** `{ intent_id: int, reason?: str }` — `reason` (at most 500 characters) is required, at least 10
  characters, only when the intent was measured over the budget; extra keys refused.
- **Dedupe key:** `None` (the intent's atomic claim is the guard: a second confirm cannot send twice).
- **Applied by:** `_discretionary_confirm`: `discretionary_orders.start_send` claims the intent atomically
  (`pending` to `sent`) and runs the order as a background task, so the drain is not held for the fill timeout.
  The order is the stock order path's: a `LimitOrder` at the mid of a fresh quote on a qualified contract, gated
  by `risk_engine.validate_stock_order` at decision time and again at send time, with
  `orderRef = "manual:<intent_id>"` written before `placeOrder`. A send-time refusal (the envelope is hard, a
  reason does not override it) moves the intent to `refused` with its reasons. The reason is logged on the
  intent and in the order's snapshot.
- **Result:** `{"intent_id": int, "status": "sent", "order_ref": "manual:<id>"}`; read the outcome from
  `GET /discretionary/intents/{id}` (`status`, `result`).
- **Live mode:** Needs the second confirmation (`confirm_token`), like `approve`: it reaches an order.
- **Failure modes:** `intent_unknown`, `intent_expired` (older than ten minutes), `intent_not_pending` (already
  sent, refused, cancelled), `reason_required` (over the budget with no typed reason of at least 10 characters;
  nothing is claimed), `broker_unavailable` (the intent is refused). `detail.text` carries the sentence.
- **Reachable from:** the manual order form (Task 23), or `POST /commands` directly. Telegram's `/buy`, `/sell`,
  `/buyreason` and the card's Send / Cancel buttons use the same module and write the same table.

---

## The value book's kinds (value book Part 6, spec §9.7)

**Drained by the value process (`scripts/run_value.py`), not by `approval_service`.** The six
`value_*` kinds are listed in `src/common/value_commands.VALUE_KINDS` (standard library only, so the
API, `approval_service` and the value process share it without importing each other).
`command_drain.drain_once` reads pending commands **excluding** these kinds, so they are never failed
as `unknown_kind`; its TTL sweep (`approval.ttl_minutes`) still expires one the value process never
picked up. The value process claims them every `value.telegram.commands_poll_seconds` (15 s), applies
each inside `data/value.db` through `src/value/commands.py` (value.db commits first, then the command is
marked; a crash between the two re-runs an idempotent handler, which answers `already_<status>`), and
marks it applied or failed. A command with an outstanding live `confirm_token` is skipped, as in the
trading drain. Telegram's value buttons (`vbook:` callback data) enqueue the same kinds with
`requested_by: "telegram"`; the value process posts the outcome to `TELEGRAM_THREAD_VALUE`.

| Kind | Sent by | Payload | Dedupe key | Live mode | Result | Failure reasons |
|---|---|---|---|---|---|---|
| `value_approve` | web, Telegram | `{ proposal_id: int >= 1, fingerprint: str }` (10 hex, `value_commands.proposal_fingerprint`), extra keys refused | `value_approve:{proposal_id}` | `needs_confirmation = true`; the value process then refuses it (`not_paper`) | `{proposal_id, decision: "approved", symbol, kind}` | `no_such_proposal`, `stale_proposal` (the fingerprint no longer matches the row: an old card), `already_<status>` (the proposal is in a different state: approve after a reject, say), `expired`, `not_paper`. The decision already being the one asked for (a double tap, a re-run after a crash) is an applied result `{..., already: true}`, never a second decision |
| `value_reject` | web, Telegram | as `value_approve` | `value_reject:{proposal_id}` | no confirmation; refused (`not_paper`) | `{proposal_id, decision: "rejected", symbol, kind}` | as `value_approve` |
| `value_trim` | Telegram (the drawdown trim card) | `{ episode: str }` (10 hex, `value_commands.trim_episode`) | `value_trim:{episode}` | `needs_confirmation = true`; refused (`not_paper`) | `{episode, proposals: [id, ...]}`: one approved half-size sell per filled position | `no_trim_offered`, `stale_proposal` (the episode was reset, the offer is over 30 hours old, or the drawdown has eased back under `book.drawdown_trim_pct`), `not_paper`; a second trim of the same episode is an applied `{episode, proposals: [], already: true}` |
| `value_snapshot` | web (a ticker file shown) | `{ symbol: str, fingerprint: object }` (empty: the stored file) | none from the form; the on-open lookup (`src/api/value_lookup.py`) sends `value_snapshot:{SYMBOL}:{fingerprint key}` for a stale or absent file (a second open while one waits is the same row) and, for a fresh stored file, one empty-fingerprint `value_snapshot:{SYMBOL}:viewed:{date}` a day per name (checked in any status) that only marks the name viewed | no confirmation; allowed in live (read side) | `{symbol}` (+ `detail: "moved"` when the value process's own recomputation from the carried inputs differs: the research worker moved since); a name with nothing stored and nothing carried is scored like `value_refresh` | `bad_fingerprint`, `research_unavailable`, `no_data`, `invalid_symbol` |
| `value_analyse` | web, Telegram (`/value NAME analyse`) | `{ symbol: str }` | none (repeatable) | no confirmation; allowed in live | `{symbol, queued: true}`: a Claude read queued at the "request" priority (Part 4's per-day caps still apply) | `claude_off` (`value.claude.enabled` is false), `invalid_symbol` |
| `value_refresh` | web, Telegram (`/value NAME`) | `{ symbol: str }` | none (repeatable) | no confirmation; allowed in live | `{symbol, universe, as_of}`: the name scored on the newest settled session and stored (`lookup` unless it is in a universe); from Telegram the fresh one-name card is posted to the Value thread | `research_unavailable`, `no_data`, `invalid_symbol` |

Every kind may also fail `handler_error` (an exception in the handler, with its text) or `unknown_kind`
(a kind the value process has no handler for).

**What an approval does, and may cause.** Approving changes the proposal row only: the value process's
next RTH cycle (`value.book.cycle_minutes`) re-gates the buy or sale on a fresh quote at send time
(`src/value/risk.py::validate`) and only clientId 31 sends. **A `value_approve` of a buy may cause
capital-release closes of wheel cash-secured puts without another tap** (value book Part 5 ruling 7: a
release inherits its buy's approval). Each close is gated by `risk_engine.validate_release` at decision
and send time and never pays more than the entry credit less the required profit. The trim's sells are
re-gated at send time and capped by the sell cap, like any other value sale.

---

## The drain loop

The drain runs inside `approval_service` (the process that holds the exec connection).
Every `interval` seconds it:

1. Expires stale commands past their TTL (`approval.ttl_minutes`).
2. Reads all `pending` commands, except the value book's kinds (the value process drains those; see above).
3. For each: if a `confirm_token` is outstanding, **skips** it (not an error — it's
   waiting for a human). Otherwise calls the registered handler.
4. A handler that throws marks **its own** command `failed` and the loop continues —
   one bad command never stalls the queue.
5. An unknown kind is **failed** with `unknown_kind`, not left pending.
6. Commands that don't need the broker (`reject`, `halt`, `resume`, `set_autonomy`,
   universe edits) apply even when `ib is None` (TWS down).
7. Writes `command_drain_heartbeat` to `system_settings` **after** the cycle completes
   (never before), so a hung handler cannot make the loop look healthy. M2's
   `/options/controls` reads this to tell an operator their click is queued and
   nothing is picking it up.

In M1, `HANDLERS` was empty — the only observable behaviour was the unknown-kind
path, the expiry sweep, and the heartbeat. This was deliberate: the machinery was
proven before anything could use it. **Since M3**, `approve` and `reject` are
registered. A handler raising `CommandFailed` fails its own command with that
machine-readable reason (rendered humanised on the receipt); any other exception
is recorded as `handler_error` with the exception text.