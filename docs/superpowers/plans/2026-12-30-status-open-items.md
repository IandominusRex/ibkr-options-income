# STATUS.md open items: triage and fixes

**Goal:** the operator's request of 2026-12-30: go through every open item in `STATUS.md` and resolve it.

**Method:** every sentence in `STATUS.md` that says open, owed, deferred, not built, not verified, unmerged or known limit was
read (413 of them) and checked against the code, a read-only copy of the live databases, the logs and the private config's key
names. Each got one of six outcomes. What stays open is one list at the top of `STATUS.md`, "Open items".

| Outcome | Meaning |
|---|---|
| Fixed | Code or data changed on `fix/status-open-items`, with a test |
| Stale | Already done; the text was wrong and is corrected |
| Cleared | A "not verified" item that the live records now answer |
| Operator | Needs a decision, a login or a tap (register, items 1 to 17) |
| Waits | Needs time, a sample or a market event |
| By design | A limit that was chosen; it stays described beside its feature |

## Progress log

| Task | Status | Commit | Gate | Date | Rulings |
|---|---|---|---|---|---|
| 1 Triage | done | this file | | 2026-12-30 | Humans-only settings, pre-registrations, prompts and `CONTEXT_MODULES` files are not touched |
| 2 Roll target with no delta | done | 36975e68 | roll tests | 2026-12-30 | It waits for data: neither a close nor a let-assign |
| 3 Fills, `/scan`, watchdog, plan pause, `les` book, orphans | done | 82603fd9 | touched tests | 2026-12-30 | A watchdog check for the research worker and the community scan is not added: neither can affect an order |
| 4 Starting with the Gateway down | done | 30c8de5d | connection tests | 2026-12-30 | |
| 5 Community review: open files, web list | done | 6c768805 | community, vitest | 2026-12-30 | |
| 6 Lane bars report, sleeve canary | done | 118763ca | lane, canary, fence tests | 2026-12-30 | The report grants nothing |
| 7 News card window; economic figures | done | bdb56a72, 34717de7 | news tests | 2026-12-30 | Yahoo instead of FRED: no key, and its previous reading must match the schedule's |
| 8 Spreads rows, value sales, year 0000, names | done | ccfe543e | api, vitest | 2026-12-30 | |
| 9 HP re-review and breaker | done | 331af7b8 | hedge tests | 2026-12-30 | Done offline from captured quotes. `hedge.hp.enabled` stays the operator's |
| 10 Stored check results | done | 996ccbaa | research tests | 2026-12-30 | |
| 11 Value cards, read-only regime read | done | 97b50411 | value, notify tests | 2026-12-30 | |
| 12 Web wording, receipts, hero, eslint | done | 6c3e4f7e, ebcc2023, 1ee45196 | vitest, tsc, eslint | 2026-12-30 | The protected decide controls are not edited |
| 13 Nasdaq-100 list, release dates | done | 0aaa411e | breadth, macro tests | 2026-12-30 | bls.gov refuses a plain download, so its dates rest on three agreeing reads |
| 14 Replays on real data | done | docs only | | 2026-12-30 | Dry runs on a copy: no result file, no switch moved |
| 15 D7 answered | done | docs only | | 2026-12-30 | From the paper record, not the staged test first planned |
| 16 STATUS register, corrections, docs | done | 305523a9, 88834f45 and the commit after it | | 2026-12-30 | A dated note beside an old item; history is not deleted, except D7's list, replaced by its answers |
| 17 Final gate | done | this commit | pytest 8,774 passed, 1 skipped; ruff, mypy (488 files) clean; vitest 2,164 passed; tsc, eslint clean | 2026-12-30 | Self-reviewed only. Not merged, pushed or restarted: the operator's call |

## What was fixed

| Item (section of `STATUS.md`) | What changed |
|---|---|
| `close:delta_missing` (market picture; remaining known issues) | A roll target with no delta tick waits for data |
| A part close's later fill was never booked (audit B, K) | Booked by the same top-up entries use |
| Silent `/scan TICKER` (stuck Gateway) | Says the Gateway did not answer |
| 08:45 check and value drain not watched (audit I; R-T6) | Watchdog checks `mastermind_check`, `value_drain` |
| A killed run left its Claude call running (R-T6) | The launcher ends the run's children |
| Trigger prices with no time limit (R-T6; B2 item 5) | 60 seconds in all |
| Pause with a spent amendment budget (B2 item 12) | The pause ends at once |
| `_trim_to_plan`'s label (B2 item 13) | Names the setting that kept the plan from applying |
| `les` shown as "manual" (envelope I) | A book of its own; an unknown unrealized figure stays unknown |
| A service started without the Gateway (2026-08-27, 2026-09-25) | Watches the port and connects by itself |
| Community review not on the web, and ran out of open files | Shown under "Your current names"; one lookup thread |
| Sleeve canary tested arithmetic only (Run 2 item 13) | Runs the gate's own rule |
| No report against the lane's bars | `python -m scripts.vrp_lane report` |
| "Actual (15m)" and "assignments book zero" (wayfinding F) | The card names its window; the calendar says what it counts |
| No economic figures since 2026-12-16 (2026-12-25) | Yahoo's calendar as second source |
| HP breaker compared unlike things (found in the re-review) | Both sides marked the same way |
| Watchlist `checks` always zero (2026-09-08) | Counts stored results |
| A refused value card blocked the rest; a read-write session for a read (value Part 6) | Fixed |
| A value sale with no known result left out silently (value Part 6) | Counted and said |
| Claude's value described as clamped (Track V) | Described as a scenario letter |
| Web Part 1 minors | Year 0000, unreadable spreads rows, range errors, empty 1D range, sub-cent change, negative days, `NaN%`, receipt wording |
| `stale_pick` assumed a short interval (2026-10-12) | Checked when the config loads |
| Nasdaq-100 list, BLS and Census dates | Refreshed; read again and matching |
| Eslint errors (B1 item 13) | Clean |

## Still open

The register in `STATUS.md`. Nothing else in the file is open.
