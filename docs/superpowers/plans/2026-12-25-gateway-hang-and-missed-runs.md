# Stuck Gateway, Missed Runs and Regime Display Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A Gateway that stops answering is noticed and restarted, a failed fetch is retried, a sleeping Mac no
longer costs the day's report and brief, and the two misleading displays say what is true.

**Architecture:** An unanswered IBKR request becomes its own exception (a timeout), so the existing breaker sees
it. The intraday loop restarts the Gateway through the existing rate-limited `GatewayRestarter`. Sleep is read
from the gap between the wall clock and the monotonic clock. Nothing here touches the Rules Engine or sizing.

**Spec:** the design below, approved by the operator on 2026-12-25 ("Design" section).

## Progress log

| Task | Status | Commit | Gate | Date | Rulings |
|---|---|---|---|---|---|
| Baseline | running | e6665111 | | 2026-12-25 | Progress is recorded in this table, not a separate scratch ledger |
| 1 No answer is a timeout | done | task 1 commit | 39 passed (bounded, timeout, cache, roll) | 2026-12-25 | |
| 2 A failed fetch is retried | done | task 2 commit | 207 passed (retries, notify, timeout, materiality, sweep); mypy clean | 2026-12-25 | |
| 3 Restart a stuck Gateway | done | task 3 commit | 148 passed (gateway, notify) + 105 fence tests; mypy clean | 2026-12-25 | If the Gateway is silent the broker's open-order list may not answer: the database count (wheel, hedge) then decides, which does not see a spreads order |
| 4 Say what was not fetched | done | task 4 commit | 252 passed (notify, retries, scan); mypy clean | 2026-12-25 | `unfetched_summary(fetched, failed)` takes the two counts rather than the ScanResult, so scan_retries imports nothing from scan |
| 5 Sleep-killed runs keep their retry | done | task 5 commit | 89 passed (host_power, scheduler, launcher); ruff, mypy clean | 2026-12-25 | No `slept` flag in the EOD state file: nothing would read it. SleepClock reads both clocks itself, so scripts/start.py still has no run-loop `time.monotonic()` (its existing test) |
| 6 Battery alert | done | task 6 commit | 111 passed (watchdog, host_power, store isolation); ruff, mypy clean | 2026-12-25 | The `power` check does not stop the dead man's ping (a warning, not a failure). Tests stub `pmset` to AC power rather than refusing it |
| 7 /regime shows why | done | task 7 commit | 250 passed (every regime test file); ruff, mypy clean; checked read-only on the live regime state | 2026-12-25 | |
| 8 Leveraged label | done | task 8 commit | 96 passed (sleeve, sizing integration, wiring, limits); ruff, mypy clean | 2026-12-25 | |
| 9 Docs and gate | done | docs commit | 8691 passed, 1 skipped (baseline 8635 passed, 2 failed: both read source that was being edited mid-run, both pass now); ruff, mypy clean | 2026-12-25 | |
| Final review | self-review (no agent spawned) | d67e8a6e | same gate | 2026-12-25 | Only intraday runs spend the day's retries (a manual `/scan` queues nothing). The not-fetched warning promises a retry only for timeouts and errors. Deferred: a silent `/scan TICKER` existence check still says the ticker was not found |

## Design (approved)

1. A lookup IBKR does not answer counts as a timeout: stock contract, chain parameters, option contracts.
2. If the "3 timeouts in a row" breaker fires two cycles running and no order is working, restart the Gateway
   (shared cap with the 10197 restart: 30-minute cooldown, 3 a day).
3. When half a cycle's fetches fail, alert, say "N of M option chains were not fetched" instead of "no
   candidates", and do not count a cycle that fetched nothing as a completed scan.
4. A failed fetch is retried next cycle, at most 3 times a day per name.
5. An end-of-day run or brief killed across a sleep keeps its retry. The watchdog alerts on battery power.
6. `/regime` names the rule holding the regime and the close that would lift it. SOXL and TQQQ puts blocked by
   the leveraged-ETF rule are labelled so.

Not in scope: the FRED economic figures (waits for the operator's API key); the regime thresholds (unchanged).

## Global Constraints

- The Rules Engine stays the only path to an order; nothing here sizes, prices, selects or gates an order.
- No bare IBKR await: every `*Async` request is inside `bounded()` or `asyncio.wait_for`.
- Tests never touch launchctl, the real Gateway, `pmset` or the checkout's live `data/`.
- Never import `scripts.run_*`.
- Work only in this worktree. No merge, push or service restart without the operator's say-so.
- Gate: `.venv/bin/python -m pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/mypy src`.

## Review Focus

- A name IBKR answers "no such contract" for must stay an ERROR, not a timeout, or a bad ticker could restart
  the Gateway.
- A quiet cycle (every chain skipped) must raise no alert and must still count as a completed scan.
- A loop that was merely busy (restart back-off, killing a hung child) must not be read as a sleep.
- Dark wakes every 15 minutes must not burn the restored retry before the Mac is really awake.
- `/regime` must never say a regime is held by a rule that the classifier does not agree fired.

---

### Task 1: No answer is a timeout

**Files:** Modify `src/ibkr/contracts.py`, `src/ibkr/market_data.py`, `src/orchestrator/scan_pipeline.py`.
Test `tests/test_bounded_ibkr.py`, `tests/test_scan_timeout.py`.

**Interfaces (produces):** `class NoAnswerError(ValueError, TimeoutError)` in `contracts.py`;
`qualify_options_async(..., raise_if_silent: bool = False)`, which raises it when something was asked, nothing
answered and the cache supplied nothing.

- [x] **Step 1: Failing tests** for: an unanswered stock qualify raises `NoAnswerError` matching "timed out"; an
  empty answer raises `ValueError` that is not a `TimeoutError`; silent option qualification returns `[]` by
  default and raises with `raise_if_silent=True`; silent chain parameters raise from
  `get_option_chain_quotes_async`; two names raising `NoAnswerError` in a row set `aborted_unhealthy`.
- [x] **Step 2:** Run them; expect failures on the missing name.
- [x] **Step 3:** Implement. `qualify_stock_async` calls `asyncio.wait_for` itself so it can tell silence from an
  empty answer. `_fetch_chain` gets an `except NoAnswerError` clause before `except TimeoutError` that returns
  `ChainStatus.TIMEOUT` and says "no answer from IBKR, timed out".
- [x] **Step 4:** Run them; expect pass. **Step 5:** Commit `fix(ibkr): an unanswered lookup is a timeout`.

### Task 2: A failed fetch is retried

**Files:** Create `src/orchestrator/scan_retries.py`. Modify `src/orchestrator/scan.py`,
`src/notify/approval_service.py`, `src/common/config.py`, `config/examples/settings.yaml`.
Test `tests/test_scan_retries.py`.

**Interfaces (produces):** `take_retries(failed: Iterable[str], *, limit: int, today: date) -> set[str]`;
`ScanResult.retry_symbols: list[str]`; `market_data.max_fetch_retries_per_day: int = 3`. State lives in
`system_settings` key `scan_fetch_retries` as `{"day": iso, "counts": {symbol: n}}`.

- [x] **Step 1: Failing tests:** three retries then none, the count resets next ET day; a damaged record starts
  over; `limit=0` never retries; a scan whose fetch errors returns the name in `retry_symbols` and writes no
  `last_scanned_at` for it; past the limit it is stamped as before; the intraday queue is
  `unreached_symbols | retry_symbols`.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement: TIMEOUT and ERROR outcomes go to a `failed` list
  instead of `fetched`; after the loop, names past the limit are added back to `fetched`.
- [x] **Step 4:** Run; expect pass. **Step 5:** Commit `fix(scan): a failed fetch does not count as a scan`.

### Task 3: Restart a stuck Gateway

**Files:** Modify `src/ops/gateway_control.py`, `src/storage/orders.py`, `src/notify/approval_service.py`.
Test `tests/test_gateway_recovery_loop.py`, `tests/test_gateway_control.py`.

**Interfaces (produces):** `GatewayRestarter.restart(*, cap_advice: str | None = None)`;
`count_orders_at_broker() -> int` (SUBMITTED, plus PARTIAL whose cancel is unconfirmed);
`_restart_gateway(bot_data, *, cap_advice=None)` (renamed from `_restart_gateway_for_competing_session`);
`_recover_from_stalled_scan(ib_scan, bot_data) -> tuple[str | None, bool]`; `_ABORTS_BEFORE_RESTART = 2`.

- [x] **Step 1: Failing tests:** first aborted cycle only reconnects; the second in a row restarts and skips the
  reconnect; a clean cycle resets the count; a lease-skipped cycle leaves it; a working order (broker or
  database) blocks the restart and says so; a failed order check blocks it too.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement. Working orders = the larger of
  `reqAllOpenOrdersAsync()` (10 s bound, ignored if silent) and `count_orders_at_broker()` plus
  `src.hedge.store.working_orders()`.
- [x] **Step 4:** Run; expect pass. **Step 5:** Commit `feat(scan): restart a Gateway that stops answering`.

### Task 4: Say what was not fetched

**Files:** Modify `src/orchestrator/scan.py`, `src/orchestrator/scan_progress.py`, `src/notify/sender.py`,
`src/notify/approval_service.py`. Test `tests/test_scan_retries.py`, `tests/test_notify.py`.

**Interfaces (produces):** `unfetched_summary(result: ScanResult) -> str | None`: "N of M option chains were not
fetched" when failed >= 2 and failed x 2 >= fetched + failed, else None;
`send_candidates(..., empty_headline: str | None = None)`.

- [x] **Step 1: Failing tests:** 14 of 15 and 5 of 10 give text; 1 of 1, 3 of 10 and all-skipped give None; the
  empty-screen line carries the headline and not "no candidates"; the intraday loop posts one warning per 30
  minutes; a cycle with failures and no fetch does not set `SCAN_COMPLETED_KEY`; an all-skipped cycle does.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement. **Step 4:** Run; expect pass.
- [x] **Step 5:** Commit `feat(scan): report chains that were not fetched`.

### Task 5: Sleep-killed runs keep their retry

**Files:** Create `src/ops/host_power.py`. Modify `scripts/start.py`.
Test `tests/test_host_power.py`, `tests/test_start_scheduler.py`, `tests/test_launcher_mastermind.py`.

**Interfaces (produces):** `SleepClock.tick(wall: float, mono: float)`, `.slept_since(wall_start) -> bool`,
`.awake_for(wall) -> float`; `SLEEP_GAP_SECONDS = 60.0`; `AWAKE_BEFORE_RETRY_SECONDS = 300.0`;
`_eod_tick(..., sleep_clock=None)`, `_mastermind_tick(..., sleep_clock=None)`.

- [x] **Step 1: Failing tests:** a busy loop (wall and monotonic both advance) is no sleep; a wall gap the
  monotonic clock missed is one; an EOD killed across a sleep records no spent retry, waits 20 minutes and 300
  awake seconds, then runs; a retry that also sleeps is restored again; without a sleep the old one-retry rule
  holds; a brief killed across a sleep is spawned after 300 awake seconds while the check time is ahead, and not
  after it.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement; the state files gain `slept` (EOD) and
  `brief_slept` (Mastermind). **Step 4:** Run; expect pass.
- [x] **Step 5:** Commit `fix(start): a run killed across a sleep keeps its retry`.

### Task 6: Battery alert

**Files:** Modify `src/ops/host_power.py`, `src/ops/watchdog.py`, `tests/conftest.py`.
Test `tests/test_host_power.py`, `tests/test_watchdog.py`.

**Interfaces (produces):** `on_battery() -> bool` (False when `pmset` is missing or unreadable);
`power_check() -> Check` named `power`, re-alerting once per ET day like `iv_history`.

- [x] **Step 1: Failing tests:** "Battery Power" output reads True, "AC Power" and a failing command read False;
  the check fails on battery and is in `run_checks`; it re-alerts only on a new ET date.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement; conftest refuses the real `pmset` suite-wide.
- [x] **Step 4:** Run; expect pass. **Step 5:** Commit `feat(watchdog): alert when the Mac is on battery`.

### Task 7: /regime shows why

**Files:** Modify `src/notify/regime_notice.py`. Test `tests/test_regime_command.py`.

**Interfaces (produces):** `holding_reasons(ir: IndexRegime, th: RegimeThresholdsCfg) -> list[str]`.

- [x] **Step 1: Failing tests:** under the 200-day names the close and the average that clears it; a 10%
  drawdown names the price that clears it (52-week high x 0.9); over a grid of inputs `holding_reasons` is
  non-empty exactly when `classify_base` is above normal; a regime held only by the easing rule says what it is
  waiting for; a stale input is never given as a reason.
- [x] **Step 2:** Run; expect failure. **Step 3:** Implement. **Step 4:** Run; expect pass.
- [x] **Step 5:** Commit `feat(regime): /regime says what holds the regime`.

### Task 8: Leveraged label

**Files:** Modify `src/strategies/cash_secured_put.py`. Test `tests/test_leveraged_sleeve.py`.

- [x] **Step 1: Failing test:** a TQQQ put outside the sleeve in a normal regime carries `leveraged_ceiling`
  and not `regime_ceiling`; in a regime whose per-trade fraction is zero it still says `regime_ceiling`.
- [x] **Step 2:** Run; expect failure. **Step 3:** Use `ceiling_kind(...)`, as the Rules Engine already does.
- [x] **Step 4:** Run; expect pass. **Step 5:** Commit `fix(csp): label a leveraged-ETF block as such`.

### Task 9: Docs and gate

**Files:** `ARCHITECTURE.md`, `STATUS.md`, `SETUP.md`.

- [x] **Step 1:** Add `host_power.py` and `scan_retries.py` to the folder guide, the new config key, the restart
  trigger, the sleep rule, the `power` check, and troubleshooting rows. STATUS.md records the limits: the
  restart needs the breaker to fire, so a cycle with fewer than 3 names cannot trigger it; `deadman_url` pings
  only while every check passes.
- [x] **Step 2:** Run the full gate; expect no new failures against the baseline.
- [x] **Step 3:** Commit `docs: stuck-Gateway, sleep and regime display changes`.
