# Web Wayfinding, Weekly Candidates and Plain English (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task
> (one Sonnet subagent per section, at the model and effort the Execution model gives, with a stop between sections:
> the operator's token-light method). Each section opens with **entry checks** that must all pass before its first task
> starts. **Every task that touches UI starts by invoking the `da-vinci` skill**, and so does any subagent given one of
> those tasks (say so in its prompt). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the console move like a mainstream website and then deeper (a per-tab trail behind every Back link, a
desktop breadcrumb, a phone top bar, every name, contract, proposal and day linked to its pages), show the weekly
community scan on a read-only Research child page, and explain the console's own vocabulary in plain English on tap,
with one glossary.

**Architecture:** Web first. A pure trail (`web/lib/where.ts`, `web/lib/trail.ts`) kept in `sessionStorage` by one
provider in the root layout feeds `BackLink` and `Breadcrumb`; link pieces and a `NameLinks` bar in
`web/components/nav/` carry the depth; `useUrlState` moves view state into the address so Back restores it. The scan's
page reads a new owner-only, read-only `GET /community/candidates` served by the API's own file reader
(`src/api/community_files.py`, standard library and `src.common.config` only); the scan writes one more field (`group`)
into its own run file. The Telegram end-of-day "Mandate:" line follows the console's new words. **No trading
behaviour changes: no gate, no sizing, no order path, no config value, no new command kind, no new web write** (the
API still writes only `app_commands`). The protected `DecideControls`, `ConfirmAction`, `CommandReceipt`,
`HaltControl`, `AutonomyControl` and `RollModeControl` (and `web/lib/commands.ts`, `web/lib/receipt.ts`) stay
byte-identical.

**Tech Stack:** Next.js 15 App Router, React 19, Tailwind CSS v4, @tanstack/react-query, lucide-react, cmdk, Vitest +
Testing Library. Python 3.12, FastAPI, pydantic, pytest (Sections G and H only).

**Spec:** `docs/superpowers/specs/2026-12-09-web-wayfinding-and-plain-english-design.md` (revision 2; the operator
approved its four section-12 decisions on 2026-12-09: build the phone top bar; the console renames Mandate and
Protections and Telegram's "Mandate:" line follows; leveraged names show "Leveraged fund" and stay addable; approval
detail opened from Home returns to Home). `web/DESIGN.md` is the visual authority, `web/CLAUDE.md` the web invariants,
root `CLAUDE.md` the fences, the doc-update table and the Progress-log rule. Where this plan and the spec differ, the
plan follows the code; every difference is in **Rulings and deviations** below.

## How the code is given (read this first)

**Five tasks carry exact code as `git diff` patches, embedded at the end of this plan** (blocks `P1` to `P5`). They are
the foundations every later task builds on: the trail and its words (`P1`), the trail provider, `BackLink` and
`Breadcrumb` (`P2`), `useUrlState` (`P3`), the link pieces, `NameLinks` and the nested-link test helper (`P4`), and the
glossary data file with its test (`P5`). Each was written in a throwaway prototype (a detached worktree of `main` at
`3b9e93f` in the planning session's scratchpad, `web/node_modules` and `.venv` symlinked, `init_db()` run), committed
one task at a time, and the patch is that commit's diff. All five are new files only. Each was then re-applied in
order to a clean checkout of `3b9e93f` and the tree compared equal to the prototype (see the Plan written row).

**Every other task is precise instructions, not code**: the files, the signatures, the exact copy, the tests' names and
assertions, the commands and what done looks like. The implementer writes the bodies. Those tasks are Tasks 1-6, 9-11,
13-26, 28-39. They are instructions because they edit existing components whose finish is da-vinci's call, or (Section
G) Python whose tests need pytest runs the planning session did not make on a 98%-full disk.

- **Never retype a patch.** Extract it with the helper written in A0 (`<S>/ww/plan_block.py`, `<S>` = the executing
  session's scratchpad directory, written out in full each time), check its SHA-256 against the table below, then
  `git apply --check` it.
- The helper restores a blank context line an editor may have stripped; these five patches have none (new files
  only), so the extracted file is byte for byte the block. Edit this plan only with the Edit tool (Progress log rows,
  checkboxes), which leaves the blocks alone.
- **Recreating the prototype** (only if a reviewer asks): `git worktree add --detach <S>/proto 3b9e93f`, symlink
  `web/node_modules`, then `git apply` `P1` to `P5` in order. Nothing else was in it.

| Block | SHA-256 of the extracted file | New files | Needs (imports) |
|---|---|---|---|
| `P1` | `83543360f9f2c08e8d6b0ebdd2e837ee5fd2b690b2ece2091dfcbfe70893a323` | `web/lib/where.ts`, `where.test.ts`, `trail.ts`, `trail.test.ts` | `main` |
| `P2` | `f43a3b1cee70840b43d0f62c2898a16407f362b150297e671852db3b78848c4e` | `web/components/nav/NavTrail.tsx`, `BackLink.tsx`, `Breadcrumb.tsx`, `click.ts`, `BackLink.test.tsx` | `P1` |
| `P3` | `b5d41a34388f11d724b7db693fb7c501ae60b8e49ec94f51c1443f2242d80435` | `web/lib/useUrlState.ts`, `useUrlState.test.tsx` | `main` |
| `P4` | `bcbcb95d491fa720254d2bb9e57a23b81d603a81c57334c522e80034a779de18` | `web/components/nav/links.tsx`, `links.test.tsx`, `NameLinks.tsx`, `NameLinks.test.tsx`, `web/lib/test-nesting.ts` | `P1` |
| `P5` | `fdc04c5a1523f57e9d4553eeea978298cede7e86c22d1dca8cf59a896a197afe` | `web/features/explain/glossary.ts`, `glossary.test.ts` | `main` |

**The interfaces the patches produce** (later tasks use exactly these names):

- `web/lib/where.ts`: `type Crumb = { href: string; label: string }`; `labelFor(href): string | null`;
  `fallbackFor(pathname): Crumb | null`; `isRoot(pathname, wide): boolean`; `isSafeHref(href): href is string`;
  `normalise(href)`; `pathOf(href)`; `dayWords("2026-12-08") === "Tue 8 Dec"`; `positionWords(underlying, slug)`;
  `HREF_MAX = 200`.
- `web/lib/trail.ts`: `stepTrail(trail, next, wide)`, `refineTop(trail, pathname, label)`, `readTrail(raw)`,
  `TRAIL_KEY = "trail"`, `TRAIL_MAX = 12`.
- `web/components/nav/NavTrail.tsx`: `NavTrailProvider` (mount once), `useTrail()`, `useCrumb(label: string | null)`.
- `web/components/nav/BackLink.tsx`: `BackLink`, `PageTrail` (the BackLink, and from 768px the Breadcrumb beside it),
  `useBackTarget()`. `web/components/nav/Breadcrumb.tsx`: `Breadcrumb`, `CRUMBS_SHOWN = 4`.
- `web/lib/useUrlState.ts`: `useUrlState<T>(key, allowed: readonly T[] | RegExp, fallback: T): [T, (v: T) => void]`
  (writes with `router.replace`; the fallback or `""` removes the parameter); `SYMBOL = /^[A-Z0-9.\-]{1,10}$/` (a
  pattern reads its value upper-cased).
- `web/components/nav/links.tsx`: `TickerLink({ symbol, to?: "stock" | "news" | "ledger" | "value" })`,
  `ContractLink({ underlying, expiry, right, strike })`, `ProposalLink({ approvalId, query? })` (worded "Proposal"),
  `DayLink({ date })`, `tickerHref`, `contractHref`, `contractWords`, `dayHref`, `TEXT_LINK` (the underlined inline-link
  class). `web/components/nav/NameLinks.tsx`: `NameLinks({ symbol, current?: NamePage, extra?: { label, href }[] })`,
  `type NamePage = "stock" | "positions" | "wheel" | "value" | "ledger" | "news"`.
- `web/lib/test-nesting.ts`: `expectNoNestedInteractive(container)`.
- `web/features/explain/glossary.ts`: `GLOSSARY: readonly GlossaryEntry[]` (40 entries, `{ slug, label, aka?, short,
  long?, source }`), `glossaryEntry(slug)`, `glossaryHref(slug) === "/explain#term-<slug>"`.

## Execution model

| Section | Tasks | Model | Effort | Why this model and effort |
|---|---|---|---|---|
| **A, Quick wins** (spec Phase 1) | 1-6 | **sonnet** | high | Many small edits, but in the shared shell (rail, tab bar, layout, refresh) and in copy that tests pin; da-vinci first. |
| **B, Trail and top bar** (Phase 2) | 7-11 | **sonnet** | high | Three patches, then the layout, the seven back links, a shared sheet host and the phone bar: shared state on every page. |
| **C, Depth 3a** (Trades, Position, Proposal, Stock; walk W1) | 12-17 | **sonnet** | high | One patch, then four surfaces, a new card and the owner's walk in a browser. |
| **D, Depth 3b** (Home, Portfolio, Research; W2) | 18-21 | **sonnet** | high | URL state on three views and links on three pages. |
| **E, Depth 3c** (News, Ledger, Activity, What Claude knows, palette; W3, W4) | 22-26 | **sonnet** | high | The rest of the inventory and the grep sweep that must leave no site unclassified. |
| **F, Plain English** (Phase 4) | 27-32 | **sonnet** | high | Copy whose every sentence must be true to the code; a new primitive; Home's two cards. |
| **G, Weekly candidates** (Phase 5) | 33-37 | **sonnet** | high | Python (the scan's field, a new API window under two fences) and a new page with nine states. |
| **H, Telegram wording** (Phase 6) | 38 | **sonnet** | medium | One function's three strings and their test. |
| **I, Finish** | 39 | **sonnet** high, a fresh agent | as listed | The acceptance walks at both widths and the da-vinci finish; then one **opus** whole-branch review (high) and one **sonnet** fix pass (high). |

**Order.** A, B, C, D, E, F, G, H, I on one branch. Sections A, B and F do not depend on each other; C, D and E need
B (the trail, `useUrlState`); G's page uses C's `TickerLink` (built before it in this order); H needs F's words. The
operator may reorder within those rules (for the owner's own example first: B then C), and may merge after any section
exit on a yes; the Opus review then covers what is left.

**How a section runs (the orchestrator).** The main session is a Sonnet orchestrator (effort high). For each section:

1. Run the section's **entry checks** yourself, in order. **Any check fails: stop**, report the output, do not start
   the section. A failure that belongs to the previous section is fixed there (record the ruling) first.
2. All pass: add a "Section X entry" row to the Progress log (gate result, date) in the worktree.
3. Spawn **one** subagent for the section with `model` and `effort` from the table (pass `effort` on every spawn). Its
   prompt: "You are executing Section X of `docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md` in
   the worktree `<W>` (the absolute path). The session scratchpad is `<S>` (the absolute path); the patch helper is
   `<S>/ww/plan_block.py`. Read the plan's 'How the code is given', 'Rulings and deviations', 'Global Constraints' and
   your section only, plus the files the section lists under Reads. Apply each patch exactly as its steps say; never
   retype a patch; never edit a protected file; never build or run `next dev` inside `web/`; never run pytest in the
   main checkout. Invoke the `da-vinci` skill before any UI step and give it the section's Spec for da-vinci paragraph.
   Commit each task with its message, ticking its boxes and filling its Progress log row in the same commit (status,
   commit, gate, date, every ruling with its cost-if-wrong). Stop on any red gate you cannot attribute to your own
   change."
4. Verify the report yourself: `git log --oneline main..HEAD`, `git status --short`, the gate counts against the
   section exit, G1, G2, G7 and (from Section B) G8.
5. **Stop and ask the operator before the next section.**

After Section I's Task 39: one **opus** whole-branch review (superpowers:requesting-code-review, effort high) over
`main..HEAD` with the Review Focus below, as a subagent; the orchestrator confirms each finding in the code; one
**sonnet** fix pass (high), each fix test first. Ask before merge or push; fill the Merge, Push and Restart rows after
each happens.

**Commit counts.** A0 adds one commit on `main` (this plan and the spec). Each task is one commit and fills its own
Progress log row; a "Section X entry" row rides in the next task's commit. A review fix pass adds one commit.

## Progress log

| Section / task | Status | Commits | Gate | Date | Rulings |
|---|---|---|---|---|---|
| **Plan written** | done | (plan file only) | Written 2026-12-09 against `main` `3b9e93f`. Every file:line in this plan was re-read in the planning session (the spec's were re-checked, not copied; differences are in Rulings and deviations). **Prototype** (detached worktree `<scratchpad>/wt` of `3b9e93f`, `.venv` and `web/node_modules` symlinked, `init_db()` run; removed after): baseline vitest **1725 in 163 files**, `tsc --noEmit` and `npm run lint` clean. Five task commits, then each patch re-applied in order to a clean checkout of `3b9e93f`: **P1** vitest 1790 in 165 files; **P2** 1800 in 166; **P3** 1805 in 167; **P4** 1818 in 169; **P5** 1861 in 170; `tsc --noEmit` clean after each; lint clean at the end; the applied tree equal to the prototype (`git diff --cached` empty). P2 and P4 apply on `main` alone too (new files) but import P1. **Red checks** (each task's source files moved aside, tests kept): P1 2 test files failed, no tests ran; P2 1 / none; P3 1 / none; P4 2 / none; P5 1 / none. G3 exit 0; G5 over `web/components/nav web/lib web/features/explain` one pre-existing line, `web/features/explain/ExplainPage.test.tsx:62` (a test file's em dash assertion); G2 and G7 as defined below. **P1 re-checked after one comment fix** (its `dayWords` doc comment said "Mon 8 Dec"; now "Tue 8 Dec", R1): all five re-applied to a fresh detached worktree of `3b9e93f`, vitest 1861 in 170 files, tsc and lint clean, G5 the one known line; worktree removed. **Not run:** pytest (Python is instructions only; disk 8.7 GiB free at 98%), any browser, `next build`, the da-vinci critique. |
| **A0 setup** | done | `4ab1cca` (plan and spec on `main`, over `3b9e93f`) | Worktree `/Users/ianlim/Desktop/IBKR Investments/.claude/worktrees/web-wayfinding` on `feat/web-wayfinding`; `.venv` and `web/node_modules` symlinked; `init_db()` run; patch helper written; P1-P5 SHA-256 all match the table; disk 8.7 GiB free at 98% | 2026-12-09 | Ruling: the operator told the orchestrator to run "everything ... without stopping", so the plan's "stop and ask the operator before the next section" is not followed; each section still gates on its entry checks and a red gate that cannot be attributed to the section's own change stops the run. Cost if wrong: the operator sees all nine sections at once instead of one at a time (the branch is local and unmerged, so nothing is hard to undo). Ruling: red checks that need `git stash` use `git stash push -u -m "<unique-tag>"`, capture the SHA, `git stash apply <sha>` and drop it by tag (the stash stack is shared with other worktrees), never a bare `pop`. Cost if wrong: none |
| **Section A entry** | done | (rides in Task 1) | A1 branch at `4ab1cca`, status clean; A2 web baseline vitest **1725 in 163 files**, `tsc --noEmit` clean, lint clean; A3 G1 empty, G2 the 20 listed lines, G3 exit 0, G7 one line (`web/app/layout.tsx:55`). Python baseline (A2, run by the orchestrator in the worktree, 784 s): **7945 passed, 1 skipped**, `ruff check .` clean, `mypy src` clean on **475 source files**. The run left a 2.1 GiB pytest temp tree under `/private/var/folders/.../T/pytest-of-ianlim` that took the disk from 8.7 to 5.5 GiB free; the orchestrator removed it (7.6 GiB free). Ruling: before every Python gate (Sections G, H, I) check `df -h /System/Volumes/Data` for 6 GiB or more, and after every full pytest run delete that run's own `pytest-of-ianlim` temp directory (no pytest running first). Cost if wrong: a full disk with the daemons live | 2026-12-09 | none |
| **Task 1: nav ownership, the tab bar, the rail** | done | this commit | Red: 5 tests failed on exactly the new assertions (nav, Rail Main/wordmark, TabBar Main, count, 12px). Green: vitest **1730 in 163 files** (+5), `tsc --noEmit` and lint clean; da-vinci small-edit path (lint over changed files clean) | 2026-12-09 | Ruling: no `TabBar.test.tsx` exists (TabBar is tested in `components/shell/shell.test.tsx`), so the TabBar assertions went into that file's TabBar block, new tests added there; cost if wrong: none (test location). Ruling: the badge sits at the icon's top-right corner inside a `relative` wrapper span (`-top-1.5 left-3`, 11px bold, `tabular`), the same lime pill as the rail; cost if wrong: 1px placement, da-vinci/owner can nudge |
| **Task 2: the skip link** | done | this commit | Red: module missing (no tests ran). Green: vitest **1732 in 164 files** (+2, +1 file), `tsc --noEmit` and lint clean, da-vinci lint clean | 2026-12-09 | Ruling: `titles.test.ts` needed no mock for `SkipLink` (a plain anchor, no imports), so it is unchanged; cost if wrong: none. Ruling: the focused pill adds a 1px `border-control` border (no shadow, per DESIGN.md) so it reads against the page; cost if wrong: one class |
| **Task 3: refresh has one meaning** | done | this commit | Red: 15 tests failed on exactly the new or renamed assertions (RefreshButton, RefreshControl, PortfolioPage). Green: vitest **1735 in 164 files** (+3), `tsc --noEmit` and lint clean, da-vinci lint clean; G2 still the 20 lines, G1 empty | 2026-12-09 | Ruling: `BrokerRefresh` takes no `label` (it always reads "Update from IBKR", "Updating" while in flight), so the `label="Refresh the account"` and `label="Refresh this position"` props were removed at the four call sites (`AccountHero.tsx`, `PositionPage.tsx`); cost if wrong: none (they would have been ignored). Ruling: the page icon shows its label with `group-focus-visible:not-sr-only` and grows with `focus-visible:px-3` instead of an absolutely placed tooltip; cost if wrong: the icon widens by a label on focus, da-vinci's call. Ruling: `RefreshControl.test.tsx` and `PortfolioPage.test.tsx` queried `/refresh/i` and "Refresh"; they now query "Update from IBKR" (no test found the old "Refresh the account" names). Cost if wrong: none |
| **Task 4: search pages and the Manual order button** | done | this commit | Red: 3 tests failed on exactly the new assertions. Green: vitest **1738 in 164 files** (+3), `tsc --noEmit` and lint clean, da-vinci lint clean | 2026-12-09 | Ruling: "Trades, Proposals" is inserted after "Trades, History" (not before), because `pages.test.ts` pins "trad" to rank Trades then Trades, History; cost if wrong: palette order only. Ruling: the Manual order pill copies `NewsTickerPage`'s LINK classes exactly (`bg-sunk`, 17px bold, `hover:bg-sunk-deep`); da-vinci may judge 17px too large beside Refresh at 390px; cost if wrong: one class |
| **Task 5: two names, scope lines, one spelling, the All line** | done | this commit | Red: 15 tests failed on exactly the new or renamed strings. Green: vitest **1742 in 164 files** (+4), `tsc --noEmit` and lint clean, da-vinci lint clean | 2026-12-09 | Ruling: the Fills and orders scope sentence is "The system's orders and fills (the wheel, then credit spreads) and IBKR's own executions, in three lists that are never merged.", not the proposed "Orders the system's books sent, with their fills and IBKR's executions.", because `FillsView` lists the wheel's orders only (credit spreads record filled orders only, and show under Fills), the wheel's and the spreads' fills, and IBKR's executions in three separate lists; the proposal implied spread orders and a merge. Cost if wrong: one sentence. Ruling: "one spelling" went beyond R13's three sites to "Realised total" (`SummaryPanel`, with its tiles' tests and `PayView.test`) and `BreakdownTable`'s "Realized" header, since "Unrealised total" beside "Realized total" would leave two spellings on one card; `LedgerTable.test`'s own `<th>` fixture is test markup and unchanged; cost if wrong: copy. Ruling: History's and Fills' lines are plain text (no link) as the task gives the words; "Activity, Ledger" is not linked here (Section B-E link work owns links); cost if wrong: one link. Ruling: also `WatchlistTable`'s remove-failed sentence now reads "You still follow it." (it said "still on your watchlist", the same card); cost if wrong: copy. Ruling: the "Account-wide cards are under All." line sits directly under the hero, above where Mandate and Protections show under All; cost if wrong: placement |
| **Task 6: More, the target link, the wrong sentence, docs** | done | this commit | Red: 6 tests failed on exactly the new assertions (More x3, PayCard, ExplainPage, SummaryCard). Green: vitest **1745 in 164 files** (+3), `tsc --noEmit` and lint clean, da-vinci lint clean on changed non-test files, G3 exit 0 | 2026-12-09 | Ruling: the six group headings are `h2` and the cards inside them (Theme, Monthly income target, Credits) are now `h3`, so the page has no heading level skipped; this touched `TargetCard.tsx` (both of its states, `id="target-title"` kept so `/more#target-title` still lands), whose tests find it by name only; cost if wrong: a heading level. Ruling: Home's phone order in DESIGN.md now reads strategy switcher, hero, (All only) the mandate card and the protections strip, proposals banner, pay, market card, positions, value card, Done today, which is what `HomePage.tsx` renders; the plan's wording "the market comparison and risk cards" means the mandate card and protections strip; cost if wrong: doc wording. Ruling: the new "no cap" assertion for `ExplainPage` is a separate `it` placed after the em dash test, so the known G5 line stays at `ExplainPage.test.tsx:62`; cost if wrong: none. Ruling: DESIGN.md `updated=` bumped to 2026-12-09 per amend mode and a Decision Log entry added; the Refresh, Links and Skip link rules are new paragraphs under Components; cost if wrong: doc only. Ruling: Portfolio's donut also renames its aria summary ("Cash set aside for puts 22.5%") and doc comment; the "secured against puts, of $X buying power" sum line is a different phrase and unchanged. Noted for the operator: `WorthBlock.tsx:78` still mentions the 1.5x cap (out of scope) |
| **Section A exit** | done | this commit | Six task commits after A0 (`git log --oneline main..HEAD` exactly six); web gate green, vitest **1745 in 164 files** (baseline 1725 in 163), `tsc --noEmit` and lint clean; G1 empty; G2 the same 20 lines; G3 exit 0; G5 over the Section A folders prints no non-test line, only three test files' em dash assertions, all pre-existing and untouched by this section (`web/components/pnl/SystemPanel.test.tsx:20`, `:82` and the known `web/features/explain/ExplainPage.test.tsx:62`); G7 one line, `web/app/layout.tsx:57` (it was `:55` before the skip link was added); `git status --short` clean after this commit | 2026-12-09 | Ruling: G5 listed only `ExplainPage.test.tsx:62` as known, but `SystemPanel.test.tsx:20,82` also print (a test file, over `web/components/pnl`, which the Section A folder list names; the plan's prototype G5 did not cover `components/pnl`); both are test assertions on an em dash and not copy; cost if wrong: none. Ruling: no `da-vinci` browser inspection or fresh reviewer ran (small-edit path, no browser/dev server allowed in `web/`, and the agent may not dispatch subagents); the finish is deferred to Task 39 as the plan says; cost if wrong: a visual issue (badge placement, the 17px Manual order pill, Update from IBKR width at 390px) is found later rather than now |
| **Section B entry** | done | (rides in Task 7) | B1 six Section A commits on the branch (`f809cfb7`..`215e949e`), status clean, web gate **1745 in 164 files**, tsc and lint clean, G1 empty, G2 the 20 lines, G7 one line (`web/app/layout.tsx:57`); B2 `git apply --check` of P1, P3, P2 each clean; B3 `where.ts` and `components/nav` absent. Orchestrator re-ran the gate itself. G5 over Section A's folders: only test-file em-dash assertions (`ExplainPage.test.tsx:62` known; `components/pnl/SystemPanel.test.tsx:20,82` unchanged from `main`, not in the plan's known list because the prototype's G5 folders did not include `web/components/pnl`) | 2026-12-09 | none |
| **Task 7: the trail's words, the trail, useUrlState (P1, P3)** | done | this commit | P1 and P3 each `git apply --check` clean, applied; red: the three files moved aside gave `3 failed (3)` test files, no tests; green: the three files 70 passed (where 55, trail 10, useUrlState 5), full vitest **1815 in 167 files** (+70, +3 files), `tsc --noEmit` and lint clean | 2026-12-09 | none |
| **Task 8: the trail provider, BackLink, Breadcrumb (P2)** | done | this commit | P2 `git apply --check` clean, applied; red: the four source files moved aside gave `1 failed (1)`, no tests; green: BackLink 10 passed, `components/nav app` 107 passed, full vitest **1825 in 168 files** (+10, +1 file), `tsc --noEmit` and lint clean; G7 one line (`web/app/layout.tsx:59`) | 2026-12-09 | Ruling: `NavTrailProvider` wraps the skip link's sibling `div` and the palette inside `Providers` (the skip link stays outside it, it needs no trail); the wrapped lines were re-indented; cost if wrong: none. `titles.test.ts` needed no `NavTrail` mock (it passes unchanged), so none was added; cost if wrong: none |
| **Task 9: the seven back links become PageTrail** | done | this commit | Red: 7 tests failed on exactly the new assertions (ApprovalDetail trail test, Position cold open and trail, Stock, Universe, News ticker, What Claude knows, Explain "Back to More"). Green: vitest **1826 in 168 files** (net +1 test: +1 Position, +1 Explain, +1 Manual order page file, ApprovalDetail 3 back tests became 1 trail test, `BackToLedger.test.tsx` deleted), `tsc --noEmit` and lint clean; G1 empty; no `BackToLedger` or `BackToTrades` left; `BackToLedger.tsx` deleted | 2026-12-09 | Ruling: the Proposal page's cold open ("Back to Trades") is pinned by the existing ApprovalDetail card test and the Manual order page by a new `app/trades/manual/page.test.tsx` (ManualOrder stubbed); `app/trades/[approvalId]/page.tsx` itself (`use(params)`) has no test of its own, its loading and not-found states render the same `PageTrail`; cost if wrong: an untested page shell. Ruling: the ledger pages' three tests already named "Back to Activity, Ledger" so they only gained `useRouter` in their `next/navigation` mock; the Position test that said "Home" now says "Back to Portfolio"; `ExplainPage`'s 44px-links test skips the Back link (it is `md:min-h-8`, its own row); cost if wrong: test wording. Ruling: `tradesReturnQuery`, `viewReturnQuery` and `detailHref` left in place for Task 17, as the task says (`tradesReturnQuery` is no longer imported by `ApprovalDetail.tsx`); `PositionPage` calls `useCrumb` before its early returns (hooks order), with null while loading |
| **Task 10: the phone top bar, one bot sheet, the halted banner** | done | this commit | Red: new modules missing (`lib/bot`, `TopBar`, `BotSheetHost`) so their suites and `shell.test`, `CommandPalette.test` could not load, plus 1 failed assertion in `pages.test` (`action` undefined). Green: vitest **1838 in 171 files** (+12 tests, +3 files: TopBar 6, BotSheetHost 2, `lib/bot.test.ts` 1, pages 1, palette 1, HaltedBanner button 1; BotCard's open test rewritten), `tsc --noEmit` and lint clean; G1 empty; G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); da-vinci lint over the Section folders: only `web/components/search/CommandPalette.test.tsx:191` (a pre-existing test em dash assertion, on `main`) | 2026-12-09 | Ruling: the plan's "`banner`-free `header`" is built literally: `<header role="presentation" class="... md:hidden">`, so the page has no banner landmark from it; cost if wrong: one landmark a screen reader could have used (change the role attribute). Ruling: the chip is a `StatusWord` inside a 44px button ("Running · paper" neutral, "Wheel halted" flag, no mode when halted), a muted "Bot status unknown" text when the controls fail and a labelled `status` placeholder while loading, so unknown is never "running"; `BotSheetHost` shows the same sheet with "Bot status could not be loaded. Try again in a moment." (or "Loading the bot's status.") when no controls are known rather than rendering controls on an unknown state; cost if wrong: copy. Ruling: the halted banner's "Bot controls" is an inline underlined bold button (no 44px padding, it sits in a sentence); cost if wrong: tap size on a phone, da-vinci's call. Ruling: `BotCard` keeps its card words ("Bot running · mode"), only its open mechanism changed; the Bot controls palette entry's href is `#bot` and `pages.test` skips action entries for its route check; its hint is "Halt or resume the wheel, the autonomy rung". Ruling: this is a new surface (TopBar), so da-vinci's Finish asks for a browser inspection at 1440 and 390 px and a fresh reviewer; neither can run here (no browser or dev server in `web/`, no subagent), so both are deferred to Task 39 as in Section A; only the lint ran. Cost if wrong: a visual issue (48px bar spacing, chip placement beside Search, safe-area inset needing `viewport-fit=cover`) found later |
| **Task 11: PageHeader, and Section B's docs** | done | this commit | Red: `PageHeader` module missing (1 file failed, no tests). Green: vitest **1840 in 172 files** (+2 tests, +1 file; every existing heading test stayed green), `tsc --noEmit` and lint clean; G1 empty; G2 the same 20 lines; G3 exit 0 (one `WARN` for the unranked `## Navigation`); G4 green (`next build` from a scratch copy, 21 route rows); G5 no non-test line (only test-file em dash assertions); G7 one line, G8 one line | 2026-12-09 | Ruling: `PageHeader` adopted on Trades, Portfolio, Activity, Research, News, Universe, How it works, What Claude knows, the news ticker page, Manual order, and the ledger Import and Trades pages (those with a plain title); skipped: Position, Stock and Proposal (status words and a roll/contract subline beside the title), the ledger ticker page (monospace symbol title), not-found and error states, Home (hero), More (its own groups); cost if wrong: those headers keep their old markup, no behaviour change. Ruling: `PageHeader` is a `div`, not a `header` element, so no page gains a banner landmark; its actions row aligns centre with no dek and start with one; cost if wrong: 4px alignment on Trades/Portfolio/Activity, da-vinci's call. Ruling: the "Navigation" section is a new unranked `## Navigation` in `web/DESIGN.md` (the checker preserves it with a WARN, exit 0) placed before Do's and Don'ts; its fallback table is what `lib/where.ts` does (the ledger fallback reads "Activity, Ledger"); cost if wrong: doc placement. Ruling: `web/CLAUDE.md` FactCard mentions corrected (`explain/FactCard` no longer exists) and the command-site notes now list G2's five `web/features` files; `ARCHITECTURE.md` gets one Section B bullet in the web folder guide and `STATUS.md` a Section B entry; cost if wrong: doc wording. Ruling: `ExplainPage.test.tsx`'s known G5 line is now `:73` (a test was added above it) |
| **Section B exit** | done | this commit | Five task commits after Section A (`git log --oneline main..HEAD` eleven in all); web gate green, vitest **1840 in 172 files** (Section A 1745 in 164), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0; G4 green, 21 route rows (scratch build removed); G5 over the Section B folders prints only test-file em dash assertions, all pre-existing on `main` (`components/options/{AssessedRow,AutonomyControl,CommandReceipt,DecideControls,HaltControl}.test.tsx`, which Section A's folder list did not cover, and `features/explain/ExplainPage.test.tsx:73`); G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); `git status --short` clean after this commit | 2026-12-09 | Ruling: no da-vinci browser inspection or fresh finish reviewer ran for the new TopBar (no browser or dev server may run in `web/`, no subagent); deferred to Task 39 as in Section A; cost if wrong: a visual issue found later. Disk was 5.5 GiB free (99%) during the scratch build |
| **Section C entry** | done | (rides in Task 12) | C1 Sections A and B on the branch (eleven commits, `f809cfb7`..`feb6bc11`); status clean apart from this plan's own Progress log edit; web gate re-run by the orchestrator **1840 in 172 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G3 exit 0, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; C2 `git apply --check` of P4 clean. Section B's G4 build: 21 route rows | 2026-12-09 | Ruling: the section-exit walks (W1 here, W2 in D, W3 and W4 in E) need a browser against a served build, which a section subagent does not drive; they are recorded in Task 39's walk table and the Section C/D/E exit rows say "walk deferred to Task 39". The trail, `useUrlState` and link logic are pinned by unit tests in each section. Cost if wrong: a navigation defect found at the end instead of at the section exit |
| **Task 12: the link pieces and NameLinks (P4)** | done | this commit | P4 `git apply --check` clean, applied; red: `links.tsx`, `NameLinks.tsx` and `test-nesting.ts` moved aside gave `2 failed (2)` test files, no tests; green: the two files 13 passed, full vitest **1853 in 174 files** (+13 tests, +2 files), `tsc --noEmit` and lint clean | 2026-12-09 | none |
| **Task 13: the Traded, sent and proposal cards** | done | this commit | Red (the four edited components restored to `HEAD`, `tradeLinks.ts` moved aside): 8 failed on exactly the new or renamed assertions (`tradeLinks` file could not load, 4 `TradeCard` links, `TodayTrades` Proposal, `NeedsYou` symbol link, Position page Proposal, History sent card and rows). Green: vitest **1864 in 176 files** (+11 tests, +2 files), `tsc --noEmit` and lint clean, G1 empty, da-vinci lint no non-test line over `features/home features/trades features/position` | 2026-12-09 | Ruling: no `TradeCard.test.tsx` existed (TradeCard was tested through `TodayTrades.test.tsx`), so a new one was created; the old `Details` assertions in `TodayTrades.test`, `PositionPage.test` now say `Proposal`; cost if wrong: none. Ruling: `TARGET` in `links.tsx` is now exported (the Position link, a plain `next/link` with `TEXT_LINK`, needs the same 44px target; it is not a `ContractLink` because a spread or value trade has other addresses); cost if wrong: one `export`. Ruling: the Traded card's link row is `Proposal · Position · SYM` with aria-hidden dots, no `Details` pill and no query (the card never carried `tradesReturnQuery`); the sent card (History) and `ProposalCard` keep their `Details` pill and gain the symbol link as a shrink-0 text link at the end of the same button row; cost if wrong: 390px width of the three-item row, da-vinci's call |
| **Task 14: the Proposal page** | done | this commit | Red (`ApprovalDetail.tsx` and the page restored to `HEAD`): 4 failed on exactly the new assertions (the pills with and without Position, the not-found and failed-load ways out). Green: vitest **1869 in 177 files** (+5 tests, +1 file), `tsc --noEmit` and lint clean, G1 empty | 2026-12-09 | Ruling: the page had no test, so `app/trades/[approvalId]/page.test.tsx` is new (React 19 `use(params)` needs a `Suspense` and `await act(render)`); it also pins the failed-load state (a 500, not a 404), which gets the same two links, because "Not loaded" is as lost as "Not found"; cost if wrong: none. Ruling: `NameLinks` sits in the header under the status line (inside the title block, outside the decision card); the Position pill needs `order_id`, a known expiry and a right of C or P (the type says `string`, so it is narrowed); cost if wrong: none |
| **Task 15: the Position page** | done | this commit | Red (`PositionPage.tsx` and `Headlines.tsx` still old): 3 failed on exactly the new assertions (`NameLinks` under the title and no Ticker news link, the shares card's wheel link, the not-found state's links). Green: vitest **1871 in 177 files** (+3 tests), `tsc --noEmit` and lint clean, G1 empty, da-vinci lint no non-test line over `features/position` | 2026-12-09 | Ruling: `NameLinks` on a position page has no `current` page (a single position is none of the six pills; "Your positions" leads to the list); cost if wrong: one pill reads as a link to the same name's list. Ruling: `Headlines` has no test file; its "Ticker news" absence is pinned in `PositionPage.test.tsx`; with the link gone its title row lost its flex wrapper; cost if wrong: none. Ruling: the wheel link is its own line under the card's sentence ("All of AAPL's wheel"); cost if wrong: placement |
| **Task 16: the Stock page and the "Your SYM" card** | done | this commit | Red (`StockPage.tsx`, `ValueBlock.tsx` at `HEAD`, `YourName.tsx` moved aside): `YourName.test.tsx` could not load, 5 other tests failed on exactly the new or updated assertions (pills with Stock current, Your name second, not-found links, value list link, the two order tests). Green: vitest **1881 in 178 files** (+10 tests, +1 file), `tsc --noEmit` and lint clean, G1 empty, da-vinci lint no non-test line over `features/stock features/stock-value`, G4 green (21 route rows, scratch build removed) | 2026-12-09 | Ruling: `YourName` makes a fourth read, `/value/SYM` under the key `["value","ticker",SYM]` (the value block's and `NameLinks`' own), only to know whether the Value file link may be offered on the empty sentence; cost if wrong: none (shared cache). Ruling: the card is silent about spreads (`buildPositionRows(groups, [], today)` as the interface says), so a SPY spread is not listed on SPY's stock page; cost if wrong: SPY only. Ruling: a read still pending or `source: none` positions is shown as unread ("Your BAC positions could not be loaded right now."), not as none; a value book that reads `available: false` is its own sentence; the card shows a loading placeholder until all three reads have settled; cost if wrong: copy. Ruling: a proposal row shows title, a status word and `raised <date and time>` (no premium on the right, the Proposals views already carry it); cost if wrong: one column. Ruling: layout per R19, one placed grid (chart, Your SYM, left rest, right rest); with `items-start` the right column's rest starts at row 2, so on a wide screen a gap shows under Your SYM when the chart is taller (da-vinci's call at the Task 39 browser pass); `StockPage.test`'s column-width test now reads the left rest column by the Checks section; cost if wrong: layout classes. Ruling: a list's name in the value block links to `/research?list=<list_name>`; Research reads that parameter only from Section D's Task 18, until then the link opens Research on its default list; cost if wrong: none |
| **Task 17: walk W1, Trades' query, Section C's docs** | done (W1 deferred) | this commit | Docs only (`web/DESIGN.md` Components, Navigation R1-R4, Surfaces for Position, Stock and Trades' proposal page, Decision Log; `web/CLAUDE.md` invariant and folder entries; `ARCHITECTURE.md`; `STATUS.md`). Gate: vitest **1881 in 178 files**, `tsc --noEmit` and lint clean; G1 empty; G2 20 lines; G3 exit 0; G4 green (21 route rows, removed); G5 only test-file em dash assertions; G7 and G8 one line each | 2026-12-09 | Ruling (orchestrator's): Step 1 (walk W1 in a browser) was not run here, no browser or served build is available to a section agent; it is Task 39's. So Step 2 takes its "Otherwise" branch: `tradesReturnQuery`, `viewReturnQuery`, `detailHref`'s `query` argument and their tests are KEPT (W1 did not restore the day at either width through Back because it was not run); the hand-carried query stays until Task 39 has walked it. Cost if wrong: dead code and a longer address until W1 passes. Ruling: DESIGN.md says R1-R4 under Navigation (the plan's "four rules R1-R4"), the "Your SYM" card, `NameLinks` and the link pieces under Components; cost if wrong: doc placement |
| **Section C exit** | done | this commit | Six task commits after Section B (`git log --oneline main..HEAD` seventeen in all); web gate green, vitest **1881 in 178 files** (Section B 1840 in 172; +41 tests, +6 files), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0; G4 green, 21 route rows (scratch build removed); G5 over the Section C folders prints only test-file em dash assertions, all pre-existing on `main` (`components/options/{AssessedRow,AutonomyControl,CommandReceipt,DecideControls,HaltControl}.test.tsx`); G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); walk W1 deferred to Task 39 (ruling in Section C entry row); `git status --short` clean after this commit | 2026-12-09 | Ruling: no da-vinci browser inspection or fresh finish reviewer ran for the new link rows, `NameLinks` placement, the Your SYM grid (a gap under Your SYM when the chart is taller, 390px width of the Review, Details and symbol row); deferred to Task 39 as in Sections A and B; cost if wrong: a visual issue found later. Disk was 7.6 GiB free during the scratch builds |
| **Section D entry** | done | (rides in Task 18) | D1 Sections A-C on the branch (seventeen commits, head `d71d525e`), status clean apart from this row, web gate re-run by the orchestrator **1881 in 178 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G3 exit 0, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; disk 7.6 GiB free | 2026-12-09 | Ruling (as Section C entry): W2 (Task 21 Step 4) is deferred to Task 39's walk table. Cost if wrong: as stated there |
| **Task 18: list, q, symbol and status in the address** | done | this commit | Red: 6 tests failed on exactly the new assertions (Research seeded and written, Portfolio `?q=` seeded and written, Campaigns seeded and written). Green: vitest **1886 in 178 files** (+5 tests: +6 new, 1 old Campaigns test replaced), `tsc --noEmit` and lint clean, G1 empty, da-vinci lint no non-test line over `features/research features/portfolio` | 2026-12-09 | Ruling: Campaigns' symbol field, like Portfolio's search, keeps its typed text local, seeded from `useUrlState("symbol", SYMBOL, "")`, and writes the address only when the trimmed upper-cased text is a plausible symbol or empty (a controlled input bound straight to `router.replace` would drop characters and the cursor); the API call still reads the local text; cost if wrong: a Back that changes only `?symbol=` does not update the field. Ruling: `app/research/page.tsx` gained a `Suspense` (it now uses `useSearchParams`, which a static build refuses without one; Portfolio's page already has it); cost if wrong: none. Ruling: existing Research, Portfolio and Campaigns tests now mock `next/navigation` (a static `params` and a `replace` spy, as `useUrlState.test.tsx` does) so a click is asserted as a `replace` call, not a re-render: the old Research "click a tab and see MSFT" and the old Campaigns "click Open, then type, and see the API calls" tests became "seeded from the address" and "writes to the address" tests; cost if wrong: none. Section D entry row rides in this commit |
| **Task 19: Home's value and sector cards** | done | this commit | Red: 2 tests failed on exactly the new assertions (the value card's two links, the sector movers' links). Green: vitest **1888 in 178 files** (+2 tests), `tsc --noEmit` and lint clean, da-vinci lint no non-test line over `components/value components/home` | 2026-12-09 | Ruling: the old funding test's regex `/AAPL is waiting for.../` no longer matches an `li` whose first words are a link (getByText reads an element's own text nodes), so it now reads `/is waiting for \$1,200\.00 of cash/`; the new test pins the whole sentence by text content; cost if wrong: none. Ruling: the sector mover "-" (no priced name) stays a hatched n/a with no link, pinned; `TickerLink` brings its 44px phone target, so a mover line may grow to 44px high on a phone (da-vinci's call at Task 39); cost if wrong: line height on a phone. Ruling: proposal titles inside `ValueProposalRow` ("Buy 20 AAPL") are not linked, the task names only `:79` and `:128`; cost if wrong: one link |
| **Task 20: Portfolio's name cards, campaigns and calendar** | done | this commit | Red: 4 tests failed on exactly the new assertions (name card link and wheel link, no wheel link on a failed read, campaign name and legs, calendar contracts). Green: vitest **1892 in 178 files** (+4 tests), `tsc --noEmit` and lint clean, da-vinci lint no non-test line over `features/portfolio`; `expectNoNestedInteractive` passes on each | 2026-12-09 | Ruling: "The wheel" is a quiet muted underlined link under the card's summary line (not `TEXT_LINK`, which is bold ink), with the 44px phone `TARGET`; its accessible name is just "The wheel" (the article is already labelled by the name); cost if wrong: a screen reader hears "The wheel" per card, one aria-label. Ruling: the campaigns read is a `useQuery` in `PositionsView` (key `["portfolio","campaigns","open",""]`, `/portfolio/campaigns?status=open`, 30 s), the same key the Campaigns view uses for status open with no symbol; a read that is pending or fails offers no wheel link (never read as "no wheel"); cost if wrong: none. Ruling: `Leg` takes the campaign's `symbol` for the contract's underlying (a leg carries none); a leg with no expiry, side or strike is text, not a link (same as a pruned one); cost if wrong: one link. Ruling: the calendar contract keeps its old words (`entryTitle`) as the link's text; cost if wrong: none |
| **Task 21: Research, walk W2, Section D's docs** | done (W2 deferred) | this commit | Red: 1 test failed on exactly the new assertion (the card's symbol link). Green: vitest **1893 in 178 files** (+1 test), `tsc --noEmit` and lint clean; G1 empty; G2 20 lines; G3 exit 0; G5 no line over the Section D folders; G7 and G8 one line each. Docs: `web/DESIGN.md` Surfaces (Home, Portfolio, Research) and Decision Log, `STATUS.md`, `ARCHITECTURE.md` | 2026-12-09 | Ruling: W2 (Step 4) not run; deferred to Task 39 (ruling in the Section C entry row). Cost if wrong: a defect in Research, Quality growth, a name, its value block, News, Back twice found at the end. Ruling: the task names the card's links "Stock page" and "Assessed puts" but the code's two buttons are "See the value file" and "Sell a put up to $X"; the code wins and they are unchanged, pinned by the new test; cost if wrong: none. Ruling: the card's symbol links on every verdict (WAIT and WATCH cards too), since the value block exists for any scored name; cost if wrong: none. Ruling: `ARCHITECTURE.md` got a Section D bullet beside Section C's, which the task's doc list did not name; cost if wrong: one bullet |
| **Section D exit** | done | this commit | Four task commits after Section C (`git log --oneline main..HEAD` twenty-one in all); web gate green, vitest **1893 in 178 files** (Section C 1881; +12 tests, no new file), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0 (the known `## Navigation` WARN); G5 over `web/features/research web/features/portfolio web/components/value web/components/home web/features/stock-value` prints nothing; G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); no G4 build (Section D's exit does not list it); `git status --short` clean after this commit | 2026-12-09 | Ruling: W2 not run; deferred to Task 39 (ruling in the Section C entry row). Ruling: no da-vinci browser inspection or fresh finish reviewer ran (small-edit path, no browser or dev server, no subagent); visual checks owed at Task 39: the 44px `TickerLink` target in a sector mover line and in a value-card row on a phone, the "The wheel" link's placement under a name card's summary line, the leg link in a Campaigns row; cost if wrong: a visual issue found later |
| **Section E entry** | done | (rides in Task 22) | E1 Sections A-D on the branch (twenty-one commits, head `88d92d50`), status clean apart from this row, web gate re-run by the orchestrator **1893 in 178 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G3 exit 0, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; disk 7.4 GiB free | 2026-12-09 | Ruling (as Section C entry): W3 and W4 (Task 26 Step 2) are deferred to Task 39's walk table. Cost if wrong: as stated there |
| **Task 22: News and Fills filters in the address** | done | this commit | Red: 8 tests failed on exactly the new assertions (News seeded, junk reads as All, group written, symbol written; Fills seeded, junk reads as defaults, written, window passed from the address). Green: vitest **1900 in 178 files** (+7 tests), `tsc --noEmit` and lint clean, G1 empty | 2026-12-09 | Ruling: `app/news/page.tsx` gained a `Suspense` (the feed now calls `useSearchParams`; Activity's page already has one). Ruling: News' symbol field keeps its typed text local, seeded from the address, and writes it on every change while it is a plausible symbol or empty (as Campaigns does); the 300 ms debounce still decides when the query follows; cost if wrong: a Back that changes only `?symbol=` does not update the field. Ruling: Fills' `days` is read through `useUrlState<string>` over the window values "7", "30", "90", "365" (default "30") and converted with `Number`; the default list and window remove their parameter, and `view=fills` is kept. Ruling: the old tests that clicked a chip or window and then expected the re-render (NewsFeed "switches group", FillsView "passes the chosen window", "shows ... fills", "keeps IBKR's executions apart") now seed the address instead, since a static `next/navigation` mock does not re-render; the write is asserted as a `replace` call; `NewsPage.test` and `FillsView.test` gained the mock. Cost if wrong: none. Section E entry row rides in this commit |
| **Task 23: News ticker and Ledger pages** | done | this commit | Red: 5 tests failed on exactly the new or renamed assertions (news ticker `NameLinks` and no "Stock page", ledger ticker `NameLinks`, `TradePanel` two links, the two roll-up links' new name and underline). Green: vitest **1904 in 178 files** (+4 tests), `tsc --noEmit` and lint clean; `expectNoNestedInteractive` passes on a trades row and on the panel | 2026-12-09 | Ruling: the roll-up links (`TickerTable`, `LedgerOverview` upcoming expiries) are now `TickerLink to="ledger"`, so their accessible name is "AMZN in the ledger" (the old tests found them as "AMZN"; they were renamed); cost if wrong: none. Ruling: `NameLinks` sits directly under the title on both pages (news ticker: between the header and the brief request; ledger ticker: under the monospace symbol), and the news ticker header keeps Refresh as its one action; cost if wrong: placement. Ruling: `TradePanel`'s two links are one line under the outcome pill (the panel is a sheet, so links in it are not on a row surface); the contract link reads "NVDA $138 put" and addresses `/positions/NVDA/<expiry>_<right><strike>` even for a closed trade, whose page may say it holds nothing (the plan names `ContractLink` for it); cost if wrong: a link to a page that reads "not held" for an expired contract. R6: no feed-card change |
| **Task 24: Activity orders and legs, What Claude knows** | done | this commit | Red: 4 tests failed on exactly the new assertions (orders symbol and Proposal links, the campaign's panel link, Plan items' links, Names' links). Green: vitest **1909 in 178 files** (+5 tests), `tsc --noEmit` and lint clean, G1 empty; `expectNoNestedInteractive` passes on the orders list, the campaign row (collapsed and open) and the plan card | 2026-12-09 | Ruling: `CampaignRow`'s header is itself a `<button aria-expanded>`, so a symbol link inside it would nest a link in a button (rule R1/R5); the campaign's `TickerLink` is in the opened panel instead ("The campaign's stock: NVDA", first line of the legs panel), and the header stays link-free (pinned); a campaign that is never opened shows no link; cost if wrong: one tap more. Ruling: `LegRow`'s `{leg.underlying}` cell stays plain text (it repeats the campaign's symbol that the panel line already links); listed in Task 26's table. Ruling: `Name` (the `NamesCard` row, also rendered by `NameNotes` on the Stock and Position pages) takes `link` (default true) and `NameNotes` passes `false`: a page about AMD should not link AMD's own notes heading to AMD's stock page, which on the Stock page is the page itself; cost if wrong: one link on two pages. Ruling: an order's `ProposalLink` is its own line under the order's detail (a `p` inside the `li`, which is not a link); the order's contract is not linked (the task names the symbol and the proposal only); cost if wrong: one link. The `h3` is kept around the link in `PlanCard` and `Name`; "No notes yet for X, Y." (`missing.join`) stays plain text, it is a list of names without a dossier |
| **Task 25: the palette's name rows** | done | this commit | Red: 5 tests failed on exactly the new assertions (the four rows, the leave-out and the include cases, the arrow-key test's option count). Green: vitest **1917 in 178 files** (+8 tests: 4 `it.each` rows, 1 order, 3 cache cases, minus none), `tsc --noEmit` and lint clean; G1 empty; G7 one line (`web/app/layout.tsx:62`) | 2026-12-09 | Ruling: the palette reads the cached positions with `useQuery({ queryKey: ["portfolio","positions"], enabled: false })` (reactive to the cache, never fetching), so a read that has not answered gives `data` undefined and the row shows; `source: "none"` also shows it (as `NameLinks`); cost if wrong: none. Ruling: because the hook needs a `QueryClient`, every palette test now renders through a `renderPalette` wrapper with a client (the layout already has one); the palette's own file needed no other change. Ruling: every ticker hit gets its four rows (8 rows for the two hits of "AAP"), grouped under Tickers and listed in the order stock, news, ledger, positions; the three added rows carry hints "Headlines and notes", "Trades and cost basis", "Open options and shares" (not the company name, which stays on the stock row); the old arrow-key test now steps through 8 options; cost if wrong: a longer list under a search with many hits (the list scrolls at 60vh); the ETF word stays on the stock row only |
| **Task 26: the grep sweep, walks W3 and W4, Section E's docs** | done (W3 and W4 deferred) | this commit | Sweep run from the worktree: 135 hits (134 before this task's two fixes). Fixed test first (red: `FillsTable` link and contract assertions, 4 renamed `$185 put` texts, the new `HistoryView` order-link test): `FillsTable` (a fill's stock a `TickerLink`, the contract words after it) and `HistoryView`'s `OrderRow` (a working order with no proposal gets a `TickerLink`; one with a proposal is a row that is a link and stays text). Green: vitest **1919 in 178 files** (+2 tests), `tsc --noEmit` and lint clean. Docs: `web/DESIGN.md` Surfaces (Activity, News, What Claude knows), the palette paragraph and a Decision Log entry (G3 exit 0), `STATUS.md`, `ARCHITECTURE.md`. **Sweep table, every hit classified** (L link, R1 inside a row that is a link or a button, O the page's own subject, T title or label beside a link to the same name in the same card, C command or decision sentence, P not shown text: a prop, key, id, URL, aria-label, input value, test id or comment). **L (32):** components/home/SectorCard.tsx 66; components/ledger/LedgerOverview.tsx 163; components/ledger/TickerTable.tsx 66; components/ledger/TickerView.tsx 50; components/ledger/TradePanel.tsx 83,84; components/nav/links.tsx 61; components/news/CalendarColumn.tsx 68; components/options/ApprovalDetail.tsx 90; components/options/FillsTable.tsx 50; components/options/OrdersTable.tsx 71; components/pnl/CampaignRow.tsx 61; components/search/CommandPalette.tsx 168,169,170; components/universe/UniverseList.tsx 198; components/value/ValueCard.tsx 80,129; features/claude-context/NamesCard.tsx 53; features/claude-context/PlanCard.tsx 28; features/home/ProposalCard.tsx 83; features/home/TradeCard.tsx 120; features/portfolio/CalendarView.tsx 52; features/portfolio/CampaignsView.tsx 44,70; features/portfolio/PositionsView.tsx 87; features/position/PositionPage.tsx 106,145,185; features/research/OpportunityCard.tsx 35; features/trades/HistoryView.tsx 103,126. **R1 (8, no link by rule R1):** components/home/WatchlistTable.tsx 150 (inside the row's own link to /stock/SYM), 248 (a search hit picker button); components/ledger/TradesTable.tsx 51 (the row opens the trade; its panel links); components/options/AssessedBrowser.tsx 147 (the group header is a disclosure button; its panel is the contract rows, command sites, so no link added); components/pnl/CampaignRow.tsx 41 (header button; the panel links); components/pnl/SummaryPanel.tsx 156 (the best/worst button opens the leg in the ledger; with no handler it is a plain label with no destination); components/universe/AddSymbol.tsx 155 (a picker button); features/trades/HistoryView.tsx 124 (an order with a proposal: the row is a link to it). **O (9, the page is about this name):** components/ledger/TickerView.tsx 49; components/stock/PriceChart.tsx 140,148; features/position/Headlines.tsx 28,38; features/position/PositionPage.tsx 99; features/position/UnderlyingChart.tsx 142,159; features/stock-value/ClaudeBlock.tsx 45. **T (5):** components/ledger/TradePanel.tsx 76 (the sheet's title line, with the links on the next line); components/pnl/LegRow.tsx 23 (repeats the campaign's symbol, linked once in the panel line above the legs); features/home/ProposalCard.tsx 20 (the proposal's title; its `TickerLink` is in the same card's button row); features/home/ProposalsBanner.tsx 19,20 (a summary of what waits, naming proposals; the banner's button leads to them). **C (10, command or decision text):** components/options/AssessedRow.tsx 224 (an OCC contract symbol in a confirm sentence); components/options/DecideControls.tsx 250 (protected, G1); components/options/RollProposal.tsx 230; components/universe/AddSymbol.tsx 183,186,187,188 (the add confirmation); components/value/ValueProposalRow.tsx 79,80 (the decide sheet; Task 19 ruling); features/trade/ManualOrder.tsx 304 (the order confirmation). **P (71, not shown text):** app/ledger/ticker/[symbol]/page.tsx 11; app/stock/[symbol]/page.tsx 8; components/home/WatchlistTable.tsx 53,60,78,146,181,238; components/ledger/TickerTable.tsx 64; components/ledger/TickerView.tsx 52; components/ledger/TradesView.tsx 84; components/news/CalendarColumn.tsx 62; components/news/NewsFeed.tsx 65; components/options/ApprovalDetail.tsx 68,103,105; components/options/AssessedBrowser.tsx 121,139; components/options/RollProposal.tsx 23; components/pnl/CampaignRow.tsx 39; components/pnl/LedgerFilters.tsx 70; components/search/CommandPalette.tsx 155; components/stock/PriceChart.tsx 38; components/universe/AddSymbol.tsx 149; components/universe/UniverseList.tsx 87,192,205,212,226,244; features/claude-context/NamesCard.tsx 50,52,80,83,129,175; features/claude-context/PlanCard.tsx 192; features/home/PositionRowItem.tsx 43; features/home/ProposalCard.tsx 31,33; features/home/TradeCard.tsx 110; features/portfolio/CalendarView.tsx 145; features/portfolio/CampaignsView.tsx 86,105,156; features/portfolio/PositionsView.tsx 80,89,288; features/position/Headlines.tsx 20; features/position/PositionPage.tsx 110,195,219,220,231,233; features/position/UnderlyingChart.tsx 54,140,163; features/research/OpportunityCard.tsx 23; features/research/TopOpportunities.tsx 57; features/stock-value/AnalyseButton.tsx 27; features/stock-value/ClaudeBlock.tsx 65; features/stock-value/ValueBlock.tsx 131; features/stock/StockPage.tsx 124; features/trade/ManualOrder.tsx 214; features/trades/SpreadsView.tsx 94,102,136,137,139,140 | 2026-12-09 | Ruling (orchestrator's): Step 2 (walks W3 and W4 in a browser) was not run: W3 and W4 not run; deferred to Task 39 (ruling in the Section C entry row). Cost if wrong: a navigation defect in the Home, proposal, symbol, Ledger, contract path (W3) or Activity, Ledger, ticker, Stock, Your positions path (W4) found at the end. Ruling: the sweep's two fixes were beyond Tasks 22-25's list: `FillsTable` (a plain-row symbol) and `HistoryView`'s non-link order row; `FillsTable` now splits the old one-text title "AAPL $185 put" into a stock link and "$185 put" (four existing assertions changed); cost if wrong: two links. Ruling: the sweep's regexp only catches a braced identifier; symbols built into strings by a helper (`executionTitle`, `rollTitle`, `entryTitle`, `orderContract`) are not in it, so a plain-text symbol inside such a string is not classified here; cost if wrong: unlinked symbols in the Ledger executions list, History's Not-traded rows and similar |
| **Section E exit** | done | this commit | Five task commits after Section D (`git log --oneline main..HEAD` twenty-six in all); web gate green, vitest **1919 in 178 files** (Section D 1893 in 178; +26 tests, no new file), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0 (the known `## Navigation` WARN); G5 over `web/components/news web/features/news web/features/activity web/components/ledger web/components/options web/components/pnl web/features/claude-context web/components/search` prints no non-test line, only test-file em dash assertions all on `main` (`components/news/NewsCard.test.tsx:85`, `components/options/{AssessedRow,AutonomyControl,CommandReceipt,DecideControls,HaltControl}.test.tsx`, `components/pnl/SystemPanel.test.tsx:20,82`, `components/search/CommandPalette.test.tsx:266`); G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); the sweep table in Task 26's row (135 hits, every one classified); W3 and W4 not run; deferred to Task 39 (ruling in the Section C entry row); `git status --short` clean after this commit | 2026-12-09 | Ruling: no da-vinci browser inspection or fresh finish reviewer ran (no browser or dev server in `web/`, no subagent); deferred to Task 39 as in Sections A-D. Visual checks owed there: the four-row ticker hits in the palette at 390px, the `NameLinks` row placement under the news and ledger ticker titles, the panel's "The campaign's stock" line, the 44px `TickerLink` in a Fills row and an order row; cost if wrong: a visual issue found later. Ruling: no G4 build (Section E's exit does not list it); `next build` needs `Suspense` around the new `useSearchParams` caller, which `app/news/page.tsx` has; cost if wrong: a static build error found at Task 39's build |
| **Section F entry** | done | (rides in Task 27) | F1 the branch at `17689f4a` (twenty-six commits), status clean apart from this row, web gate re-run by the orchestrator **1919 in 178 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; F2 `git apply --check` of P5 clean; disk 7.1 GiB free | 2026-12-09 | none |
| **Task 27: the glossary (P5), every source re-read** | done | this commit | P5 `git apply --check` clean, applied; red: `glossary.ts` moved aside gave `1 failed (1)`, no tests; green: `glossary.test.ts` 43 passed (40 entries), full vitest **1962 in 179 files** (+43 tests, +1 file), `tsc --noEmit` and lint clean | 2026-12-09 | **All 40 sources re-read** (scoreboard.py, shock.py, regime.py, market.ts, SETUP.md §20, assignment_risk.py, portfolio.py, ibkr/portfolio.py, monitor/triggers.py, campaigns.py, iv.py, schemas.py, options.py, proposal.ts, strategy.ts, positions.ts, StageBadge, BotCard, HaltedBanner, DrainWarning, spreads.yaml, docs/runs/README.md); P5's sentence kept where true. **Corrected (each a ruling, cost if wrong: one sentence, no behaviour):** (1) `stacking-limit`: the code also blocks after two puts sent today, so the sentence now lists a put expiring soon, an in-the-money put, two puts sent today or a deep loss (`SETUP.md:2411-2418`, R11 underwater rule). (2) `leveraged-fund-puts`: below the 200-day average the sleeve needs a bottoming signal, not a pullback, so "pullback or bottoming signal". (3) `leveraged-entry-signal`: it is `record` (nothing sent) until turned on, buys on a pullback or a breadth washout, and sells on a trend break; the P5 "by itself on a trend signal" was loose. (4) `credit-spread`: the traded book is a same-day (0DTE) SPY spread (`config/examples/spreads.yaml:8`), not "each day". (5) `moneyness`: adds "Out: the other side" (the code's third state; at-the-money is within a fixed 1% band of spot, left unquoted). (6) `adjusted-cost`: the code is IBKR's average cost less the premium of the legs before each assignment, spread over all shares held (`whole_position_basis`), so "your average share cost, less the premium collected before the assignment, spread over the shares you hold". (7) `iv-rank`: it is `(current - low) / (high - low)` over up to 365 stored daily readings, clamped 0-100, so "between its lowest (0) and highest (100) of the past year". (8) `assessed-stages`: re-read against `schemas.py:1098-1112` and `StageBadge.tsx`; dedupe is per (stock, strategy), so "a better strike for the same stock and strategy"; the "Where a contract dropped out" lead moved into the label. (9) `put-cash`: the account's `buying_power` is IBKR's AvailableFunds (equity less initial margin, `ibkr/portfolio.py:343-348`, which says it is not the 2-4x BuyingPower tag), so "the buying power shown (IBKR's available funds)". (10) `excess-liquidity`: "IBKR can begin closing positions" is not in the repo (only the spreads gate reads a floor on it), so the sentence now says what the code does: IBKR's figure, equity above the maintenance margin, read not calculated. (11) `autonomy`: from `AutonomyLevel`'s docstring each rung is named (Observe nothing, Manual only on your tap, Whitelist listed names, Full anything that passes every check) and closing is `automation.auto_close_enabled`. (12) `not-draining`: the drain heartbeat is compared with twice the poll interval (`options.py:1296-1304`), and DrainWarning says a click "will not be applied until the drain is back", so the sentence is "checks on a timer; when it has not lately, a tap waits in the queue until it is back" (P5's "wait until it next checks" was not what the code does). (13) `open-pnl`: it is IBKR's `unrealizedPNL` (`ibkr/portfolio.py:284`), so "at the current price, from IBKR; not banked until you close it". (14) Source line numbers re-pathed for `excess-return` (`scoreboard.py:598-600`, not `:8-11`), `s10-gross` (`shock.py:32-35,157-192`; `:220-236` is U_ew), `stock-exposure` (`shock.py:220-237`), `net-liquidation` (`portfolio.py:214-217`), `put-cash`, `maintenance-margin`, `csp`, `cc`, `run` (`docs/runs/README.md:4-5,39-40`), `campaign`, `roll-alert`. Re-read and left as P5 wrote them: mandate (R-C4: beta over `beta_max` or drawdown over the benchmark's, "swing more" and "fall much further" are true), benchmark, drawdown, beta, risk-limits, slow-loss-brake (R16: wheel CSP budget halved, spreads open nothing, only `reset-slow-breaker` clears it), tech-cap, repair-suggestions, index-put-insurance, recording-only, regime, risk-envelope, glide, cc, roll-alert, net-delta, maintenance-margin, paper, halted. No config number is quoted anywhere. **Operator to-do (not edited, Python):** none found; one naming note: the API field `buying_power` is IBKR's AvailableFunds, and the console labels it "buying power" |
| **Task 28: Term, Caption and the stub cue** | done | this commit | Red: `Term` and `Caption` modules missing (2 files failed to load, no tests) and 1 Stub assertion failed on exactly the new dotted-underline check. Green: vitest **1973 in 181 files** (+11 tests: Term 7, Caption 2, Stub 2; +2 files), `tsc --noEmit` and lint clean, da-vinci lint no non-test line over `components/ui features/portfolio`; da-vinci small-edit path (extending the ratified system: no new token, colour, radius or shadow) | 2026-12-09 | Ruling: "Enter and Space open" is the native button's own click (no `userEvent` in this repo and jsdom does not turn a key into a click), so `Term` carries no key handler for them and its test asserts a native `button type="button"` and a click; cost if wrong: none (the browser does it). Ruling: Escape is handled on the wrapper span, only while open, with `stopPropagation` so it does not also close a Sheet around it; focus returns to the label. Ruling: the underline colour is `decoration-muted` (the token behind `text-muted`; the spec's "ink-muted"). Ruling: the sentence is a `block` span under the label, 13px like a Caption (the stub's own line is 12px; kept as it was). Ruling: `Term` imports the glossary from `features/explain` (the plan's own interface); an unknown slug throws outside production and is plain text in production. Ruling: `Term` must not sit inside a row that is itself a link (it is a button): Task 31 handles Home's position rows with that in mind. Ruling: `EnvelopeCard`'s `Measure` hint became `<Caption>` with the same classes (its text and tests unchanged). |
| **Task 29: Home's Against the market, Risk limits and Extra-risk features** | done | this commit | Red (the three source files restored to `HEAD`, tests kept): 19 failed on exactly the new assertions (card name, caption, rows, state words, legs, the six-and-two split, state words, slow brake from the payload, last lines, unknown name, the eight-name mapping, the HomePage region names). Green: vitest **1987 in 181 files** (+14 tests), `tsc --noEmit` and lint clean, da-vinci lint no non-test line over `features/home features/explain components/ui` | 2026-12-09 | **Final console words for Task 38 to match.** Card "**Against the market**"; caption "Two promises, measured against a half S&P 500, half Nasdaq-100 mix since <start, e.g. Nov 18, 2026>: do not swing more than it, and do not fall much further than it. The system calls this the mandate."; state words "**Within limits**", "**Over the limit: swings more than the market**", "**Over the limit: has fallen further than the market**", "**Not measured yet**"; the row "Within the promises" carries them; the card "**Risk limits**" (Market-fall limit, Slow loss brake, Stacking limit, Tech cap, Risk-reduction suggestions (always active, tap only), Index put insurance, practice account only) with state words Active / Recording only / Off and the slow brake "Active at <share from the payload> below its recent high"; the card "**Extra-risk features**" (Puts on 3x funds (TQQQ, SOXL), Leveraged entry signal); last lines "Last acted <day>" / "Has not acted yet", "Last suggested <day>" / "Has not suggested yet", "Last signal recorded <day>" / "No signal recorded yet". Rulings (cost-if-wrong is copy only unless noted): (1) the caption says "do not swing more than it, and do not fall much further than it", not the spec's "swing no more than it, and fall no further than it", because the drawdown leg breaches only above a set multiple of the mix's drawdown plus a set margin (`scoreboard.py` `mandate_state`), so "no further" overstated it (the glossary `mandate` entry says the same). (2) The start date reads "Nov 18, 2026" in the caption and "Nov 18" in the lines, both from `ScoreboardOut.start`. (3) "Since <start>, against a 50/50 mix of SPY and QQQ" is a full-width line under the caption and is the `benchmark` Term, not header-right text: a Term's sentence opens under its line, which needs a line of its own. (4) Rows: "Return since <start>" (Term `return`) with "+1.2%" and the sub-line "50/50 mix +0.8%"; "Ahead or behind" (Term `excess-return`) with "ahead by 0.4 pts" or "behind by ..." (zero reads "level with the mix"); "Fall from its high" (Term `drawdown`) "0.6% (50/50 mix: 1.2%)"; "Within the promises" (Term `mandate`); and beta moved from a sub-line to its own row, label "How closely it follows the mix" (Term `beta`), value "Moves about 0.85% when the 50/50 mix moves 1% (last 60 sessions)" (the 0.85 and 60 from the payload; 1% is the definition, not config), "Not enough sessions yet" when null: a sentence cannot open inside the figure column. Terms sit only in the label column (it takes the width the figure leaves). (5) Legs: "Where it got ahead or fell behind" with a Caption "Points ahead or behind the mix, added up by what the mix had done in the sessions just before: risen or fallen by more than a set band, or stayed within it" (R17: "a set band"). (6) Added glossary entry `return` (41 entries now; traced to `scoreboard.py:8-11,590-600`: time-weighted, flows removed). (7) A switch name the mapping does not know is listed under Risk limits, raw, with "No plain-English description yet"; the test `knows every name the Python side prints` pins the eight. (8) `HomePage.test` region names changed with the copy. (9) The static-copy test reads the two files' source (comments stripped) and fails on a figure with %, pts or sessions beside it (bar "1%") and on 1.1, 3.0, 20, 60 (`beta_max`, `dd_multiple`, `dd_abs_tolerance_pts`, `leg_band_pct`, `leg_window_sessions`). **Operator to-do (Python, not edited):** the sleeve's `last_fired` (`envelope_switches.py` `_reason_fired("leveraged_%", "sleeve_%")`) and the others' are the newest day a gate reason of that name appeared in the risk verdicts; for a sleeve that is Off that date is a refusal of a leveraged put, so "Last acted" can name a day the sleeve opened nothing. The console shows the spec's words; the field could be renamed or documented later. |
| **Task 30: How it works, the Glossary card** | done | this commit | Red: 5 tests failed on exactly the new assertions (the nine-heading order, the Glossary card and its 41 anchors, the aka lines, the "Risk limits and the market comparison" card, the palette's Glossary entry). Green: vitest **1991 in 181 files** (+4 tests), `tsc --noEmit` and lint clean, da-vinci lint no non-test line over `features/explain features/search`; the existing PARTS-links-in-`pages.ts` test and `pages.test.ts` (already splits on `?` and `#`) stay green | 2026-12-09 | Ruling: the new "Risk limits and the market comparison" card is a `PARTS` entry (id `limits`, "See it on" Home and Portfolio, both in `pages.ts`), placed before "Where to look"; the Glossary card is last. Its sentences were checked against `scoreboard.py` and SETUP section 20: a breach "changes no order by itself" (alert and gate input only) and "a recent one keeps the extra-risk features from being turned on" (the P7 gate's `mandate_breach` shuts it, and a shut gate refuses `leveraged_entry` and `leveraged_sleeve` set `on`); no number from config appears (the test bans a figure beside %, pts, sessions or weeks). Ruling: an entry whose `aka` is a list of values the console shows (regime, autonomy, assessed-stages) reads "Shown as ..." instead of "The system calls this ..." (the spec's one pattern read as "The system calls this Normal, Cautious, ..."); cost if wrong: copy. Ruling: the `glide` entry's `aka` "Glide week 3 of 13" became "Glide week N of M" (13 is config). Ruling: the Glossary lists entries in the data file's order, one open card, no sub-headings. |
| **Task 31: captions and Terms across the console; hover-only titles retired** | done | this commit | Red: 16 tests failed on exactly the new or renamed assertions (DrainWarning 3, BotSheet 2, BotCard, RefreshButton, EnvelopeCard caption, SummaryCard put-cash Term, Universe 2, What Claude knows dek, TopOpportunities, PositionsCard Terms, AccountHero title, Money title). Green: vitest **2003 in 181 files** (+12 tests, no new file; 3 research tests that pinned "no button" now count the Terms), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G7 and G8 one line each; da-vinci lint no non-test line over the section's folders | 2026-12-09 | Ruling: Home's position rows are links, so their "open P&L", "Assignment likely" and moneyness words cannot be Terms inside the row (a button in a link); the three Terms (`open-pnl`, `assignment-likely`, `moneyness`) sit in one line under the Positions title, above the search; cost if wrong: a reader must look away from the row to the line. Ruling: three glossary entries were added for Research (`margin-of-safety`, `entry-ceiling`, `half-sale`), each re-read against `src/value/scorecard.py:231-233`, `effective.py:87-88`, `exits.py:322-329` and `src/api/routers/value.py:137`; the card's Margin of safety label is a Term, and the entry ceiling and half sale (drawn on the bar inside a `role=img`) are explained by one Caption above the cards, with no config number (the required margin and the half-sale share are config values, so the copy says "the margin of safety it requires" and "part of a held name"); cost if wrong: the Caption repeats across tabs. Ruling: the Universe tags are in a row that is not a link, but a block sentence in a flex row of tags would break it, so Wheeling and Dip-watch are explained by one Caption under the Would own card's purpose line, re-read against `config/examples/universe.yaml:6-17`: "Wheeling names are rescanned each cycle when they move by a set amount. Dip-watch names are looked at only when the price falls by a set share." (the 0.5% and 3% live in `market_data.*`, so no number); the strike band has its own Caption shown only when a band is on the card (`yaml:247-253`: a fraction either side of spot, "0.45 means 45% each way" is the yaml's own example); cost if wrong: caption wording. Ruling: What Claude knows already had a per-card caption on Regime and limits, Rungs and Episodes (their text unchanged and true to their cards); the only change is the page dek, which said "nothing here changes a limit, a size or an order" and now says "Read-only: this page sends no command" (the page-level claim is retired, per the plan); cost if wrong: none. Ruling: the Bot sheet's paper mode is a Term on the word "paper" (a live mode stays plain text, since the glossary has no live entry), and autonomy is a Term line "What each autonomy level means" above the protected AutonomyControl, which is untouched (G1 empty); cost if wrong: none. Ruling (R15): `DrainWarning`, `RefreshButton` and `BotCard` now say "The trading service has not picked up your requests lately" (the warning ends "A tap below is queued and will not be applied until the service is back."); `CommandReceipt` keeps its words; the glossary entry `not-draining` keeps its `aka` of the receipt's phrase; cost if wrong: two wordings for one state in the receipt only. Ruling: `Money`'s `title={freshnessText(asOf)}` was hover-only, no caller passes `asOf` and nothing visible or aria-labelled duplicates it, so it was removed (the `asOf` prop stays in `MoneyProps`, now unread); cost if wrong: none. Ruling: the realised-calendar button's hover `title` became an `aria-describedby` on a visually hidden span with the same words ("Daily premium booked (assignments book zero)"; its meaning is not rewritten, the sheet beneath says it visibly); cost if wrong: sighted mouse users lose a tooltip, the sheet says it. Ruling: the scenario caption sits under the scenario list as the plan words it ("Each line is the estimated loss in one market-fall scenario, as a share of the account"); `put-cash` is a Term in the donut legend (the svg label and the "Cash set aside for puts" name are unchanged); cost if wrong: none |
| **Task 32: section 8.6, verify then write; Section F's docs** | done | this commit | Red: 9 tests failed on exactly the new assertions (Tile term, the three ledger capital tiles, the news Textbook and Actual columns, Phase and Regime, Blended score, Verdicts agreed, Baseline win rate, the gamma word, kill triggers and re-evaluations, the list Terms, Net so far). Green: vitest **2028 in 181 files** (+25 tests over Task 31's 2003), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0; G5 no non-test line; G7 and G8 one line each | 2026-12-09 | TRACED and explained (each entry's `source` is in the glossary; files read): Contributed, Capital utilised and Available capital (`src/reporting/trade_ledger.py:858-876,908-910`: deposits less withdrawals; open short-put strikes, spread widths and open shares at cost; contributed plus profit less utilised); News Textbook (`src/news/playbook.py`, `alerts.py:89`) and Actual (`src/news/reaction.py:76-103`, `followup.py:126`); spreads gamma (`src/spreads/gex.py:1-60`, `risk.py:70-80`: the sign of net dealer gamma from prior-close open interest); Blended score (`src/engine/scoring.py`, `src/claude/eval/score_metrics.py`), Verdicts agreed and Baseline win rate (`src/orchestrator/scan.py:680-686`, `src/claude/eval/baseline.py`, `src/api/routers/pnl.py:399-426`); Home Net so far (`src/reporting/pay.py:100-153`, both the options net and the value-only net, explained on the stub line); the technicals' Phase and Regime (`src/analytics/technicals.py:263-325`); Deep value and Quality growth (`src/value/scorecard.py:254-262,408-431`, `config/examples/value.yaml:150-158`); Kill triggers (`src/value/kill_triggers.py`, `claude_verdicts.py:101-110,242`); Re-evaluations (`src/value/reevaluate.py:1-25`). NOT TRACED, no explanation added: "Premium booked (assignments book zero)". Files read: `src/reporting/day.py:877-925` (`build_month_calendar` sums each leg's `net_pnl`), `src/reporting/pnl.py:120-200` and `src/reporting/legs.py:96-150` (an ASSIGNED option leg books its premium kept, `credit - commissions`, not zero), `src/orchestrator/eod_report.py:106-140` (the Telegram EOD figure is built from today's fills, where an assignment is no fill, so it is zero) and `src/notify/formatters.py:2252` (the only place the phrase is written). The words are true of the Telegram EOD figure and the calendar's own code books the premium; the web label is left exactly as it was (its meaning is not rewritten) and the claim is an operator to-do. Operator to-dos (Python or wording, not changed here): the calendar label above; NewsCard.tsx:51 hard-codes "Actual (15m)" while the window is the config's `reaction.window_min`; the Task 29 `last_fired` wrinkle. Ruling: each Term sits in a label column or on its own line (Phase and Regime and kill triggers get a line of their own because their label is a pill or a Claude label; the list name on a Research card, the ledger tiles, the news header cells, the score headlines and the gamma word are labels in place); cost if wrong: layout, da-vinci's call at Task 39. Ruling: three tests that counted buttons (SystemPanel, SystemView, the Research cards) now ignore or count a Term (a button with `aria-controls` that only opens a sentence); cost if wrong: none. Ruling: the technical "Regime" entry is labelled "Regime (stock)" so the Glossary has one "Regime" (the market's); cost if wrong: none. Docs: `web/DESIGN.md` (Components Term, Caption and the stub cue; Surfaces Home's three cards and How it works' Glossary; Decision Log), `web/CLAUDE.md` (the glossary invariant, the explain folder), `ARCHITECTURE.md` (a Section F bullet and the MandateCard row), `SETUP.md:2721`, `STATUS.md` (a Section F entry with the to-dos). The glossary has 62 entries |
| **Section F exit** | done | this commit | Six task commits after Section E (`git log --oneline main..HEAD` thirty-two in all); web gate green, vitest **2028 in 181 files** (Section E 1893 in 178; +135 tests, +3 files), `tsc --noEmit` and lint clean; G1 empty; G2 the 20 lines; G3 exit 0 (the known `## Navigation` WARN aside); G5 over the Section F folders prints no non-test line; G7 one line (`web/app/layout.tsx:62`); G8 one line (`web/components/shell/BotSheetHost.tsx:26`); no G4 build (Section F's exit does not list it); `git status --short` clean after this commit | 2026-12-09 | Exact final console words of the Home cards (Task 29): "Against the market" (rows Return since <date>, Ahead or behind, Drawdown, Within the promises, How closely it follows the mix, then the excess by market); "Risk limits" and "Extra-risk features" (state words Active, Recording only, Off, the slow brake "Active at <share>% below its recent high"; "Last acted <day>" or "Has not acted yet"). Ruling: no da-vinci browser inspection or fresh finish reviewer ran for the new primitives and cards (no browser or dev server may run in `web/`, no subagent); deferred to Task 39 as in Sections A-E; owed there: the Term sentence stacking inside a flex label column (Portfolio donut legend, ledger tiles, Positions card's Terms line, Research card), the news table header cells at 390px, the Bot sheet's Terms beside the protected controls, Home's two split cards. Cost if wrong: a visual issue found later |
| **Section G entry** | done | (rides in Task 33) | G-E1 Sections A-F on the branch (thirty-two commits, head `9ffd7597`), status clean apart from this row, web gate re-run by the orchestrator **2028 in 181 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G3 exit 0, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`. G-E2 disk 7.0 GiB free; the full Python gate was **not re-run**: `git diff --stat main -- src tests scripts config docs/web` is empty, so the A2 baseline (**7945 passed, 1 skipped**, ruff clean, mypy 475 files) is the tree's Python state; G6 run: **106 passed** (the six fence and isolation files), the run's pytest temp tree removed afterwards. G-E3 `grep -rn "community" src/api` prints nothing | 2026-12-09 | Ruling: the entry's full Python gate is satisfied by the A2 baseline because no Python, test, config or docs/web file changed in Sections A-F (the diff above). Cost if wrong: a Python regression from the web work, which cannot exist as no Python file changed; Task 37 runs the full gate on the finished section anyway |
| **Task 33: the scan stores each name's group** | done | this commit | Red: all 6 new tests in `tests/test_community_groups.py` failed on exactly the new assertions (no `assign_groups`, no `group` field, the sentence missing). Green: `tests/test_community_groups.py tests/test_community_run.py tests/test_community_fence.py` **34 passed**; `ruff check src/community tests/test_community_groups.py` clean; `mypy src/community` clean (14 files). Disk 7.1 GiB free at entry | 2026-12-09 | Ruling: `assign_groups` maps names to groups by object identity (`id(row)`) through `Groups`, so the markdown and the stored field share the one grouping, and returns copies (`model_copy`), leaving its input unchanged (a test pins it); cost if wrong: none. Ruling: the new `Group` Literal sits in `schemas.py` beside `TickerReport` and the field is typed `Group \| None`; cost if wrong: none. Ruling: the markdown sentence reads "To add a name, edit `config/universe.yaml` yourself, or add it on the console's Universe page." (the task's wording appended); the Telegram summary's "Nothing was changed. Add names yourself." is left as it is; cost if wrong: one Telegram line that does not name the page. |
| **Task 34: GET /community/candidates** | done | this commit | Red: `tests/test_api_community.py` could not import `community_files` (module missing), the new fence and isolation entries absent. Green: full Python gate **7977 passed, 1 skipped** (baseline 7945 + 32), `ruff check .` clean, `mypy src` clean on **478** source files (baseline 475); G6 (`test_web_fence`, `test_value_fence`, `test_eval_skills`, `test_openapi_current`, `test_community_fence`, `test_store_isolation`) green, re-run after the last model change (98 passed with `test_api_community`); contract regenerated with the plan's two commands, additions only; web `tsc --noEmit` and lint clean against the new `api-types.ts` (vitest 2089 in 184 files with the later tasks' working tree). Disk 8.5 GiB free after deleting the run's temp tree | 2026-12-09 | Ruling: the models share a base `_Out` with `json_schema_serialization_defaults_required`, so the generated web types mark every field present (`x: T[]`, not `x?: T[]`) and the page needs no `undefined` guards; cost if wrong: none (a type-level choice, openapi diff only). Ruling: `addable` is false for both lists when `reason_not` is `index` (the plan's rule lists only the reasons and the booleans); cost if wrong: an index fund that could be added to a list is shown with the config sentence instead of a link. Ruling: a research-directory read that fails reads `known_to_research` false and `reason_not` `not_in_research` (the route still answers 200), so a name that cannot be checked is never offered for adding; cost if wrong: a name looks unaddable while research.db is unreadable. Ruling: the router (not `community_files.py`) imports `src.common.books` and `src.common.universe` for `reserved` and `lists_now`, so the reader keeps to the standard library and `src.common.config`, pinned by two new fence tests (imports; no write call); cost if wrong: none. Ruling: `lists_now` reads the four lists in the scan's own words (`indexes`, `watchlist`, `would_own`, `actively_wheeling`); `sector_tag_now` is `effective_universe()['sectors'][SYM]` or null. Ruling: `unreadable_newer` lists the unreadable files newer than the one shown, newest first (all of them when none read); `next_due_et` is always computed (even when the check is off), `enabled` tells the page what to say. |
| **Task 35: the Weekly candidates page** | done | this commit | da-vinci invoked first (existing surface family, small-edit path: lint over the changed files, no browser available so the bounded render inspection and the fresh finish reviewer are deferred to Task 39). Red: the test files were written before `CandidatesPage.tsx`, `candidates.ts` and the fixtures existed (modules missing); after implementing, 3 tests failed on test-side duplicates only (notes shown twice, "Worth considering" shown on the verdict word and on Claude's word, a row matcher) and were fixed in the tests. Green: `features/community` **46 tests** for this task (candidates.test 17, CandidatesPage.test 29) plus `titles.test` 27; full web gate: vitest **2089 in 184 files** (the tree also held Task 36's uncommitted files then; baseline 2028 in 181), `tsc --noEmit` and lint clean; G4 scratch build green, route table **22 rows** including `/research/candidates` (5.33 kB), scratch copy removed; G5 over the Section G folders prints no non-test line; G1 empty; G2 still the 20 lines; G3 exit 0; G7 one line (`web/app/layout.tsx:62`); G8 one line (`BotSheetHost.tsx:26`) | 2026-12-09 | Ruling: both "Skip" and "Too risky" names sit under the "Not a fit" chip (the plan names a chip for `skip` only; spec 7.4 has no Too risky chip); the verdict word still reads "Too risky" with the flag tone; cost if wrong: a Too risky name is one chip over from where an operator expects it. Ruling: for a name already on a list (group `mine`) Python's ADD reads "Keep", as the markdown report's own `_word` does, not "Worth considering"; cost if wrong: copy. Ruling: the open group is `?show=` through `useUrlState` (`consider` default, junk reads as the default), so Back from a stock page returns to it; the page needs the Suspense in `app/research/candidates/page.tsx` (added). Ruling: the "Other" chip shows only when a name has no group (or is the open one); every other chip shows with its count, 0 included. Ruling: the "Too few people" chip lists `below_bar` names as plain text with no link (the scan does not say whether research knows them); cost if wrong: a name with a page is not linked. Ruling: Claude's reason "" (dropped as ungrounded) reads "Its reason was left out because it used a number that is not in the data." (the report's own meaning); a name with no Claude view shows a hatched n/a and `claude_status` verbatim. Ruling: the sector warning sits in a sunk block as the first child of the actions block, with the pills row as its next sibling, so it is directly above the "Add on Universe" link; the add list is the first suggested list the API says is addable, else the first addable of watchlist, would own; a name with no addable list shows the API's reason sentence in place of the link. Ruling: the "nothing readable" state (not in the spec's table) reads "No weekly report could be read. The files from <days> could not be opened or are not reports." with a hatched n/a; "Did not finish" is also shown on the never-run card when a slot was spawned. Ruling: figure lines are a two-column definition list in the stub face (label in the sans face, value mono, perforation rule above); 44px pills; one column on a phone, `lg:grid-cols-2`; all unverified visually until Task 39. Ruling: the page's `?show=` chips use SegmentedControl `chips` appearance, so the 44px phone hit area comes from the primitive. |
| **Task 36: where it is reached; Universe's ?add=** | done | this commit | da-vinci invoked first (small-edit path, lint only; browser inspection deferred to Task 39). Red: tests written first for `CandidatesCard`, Research's order, Universe's line and `?add=`/`?list=`, `AddSymbol`'s `initialTerm`, More's row, `pages.ts`, the stock not-found link (modules and props absent); one test of mine then failed on a wrong expectation (an unknown `list` reads as the watchlist, see the ruling) and was corrected. Green: full web gate vitest **2089 in 184 files** (+61 and +3 files over Section F's 2028 in 181, across Tasks 35 and 36), `tsc --noEmit` clean, lint clean; G1 empty; G2 the same 20 lines (no `submitUniverseCommand` call after mount is a test); G5 over the Section G folders no non-test line; G7 and G8 one line each | 2026-12-09 | Ruling: Research's summary is its own component `CandidatesCard` (h2 "Weekly candidates", the sentence "3 worth considering, ran Fri 11 Dec" or the state in words, a flag "Out of date" word when stale, and a secondary pill "Open Weekly candidates"), sharing the page's query key through `useCandidates`; the plan's "Weekly candidates: 3 worth considering..." is the heading plus the sentence; cost if wrong: copy. Ruling: `UniversePage` reads `?add=` (SYMBOL, upper-cased) and `?list=` through `useUrlState`; a `list` that is not watchlist or would_own reads as the watchlist (the helper's fallback), a bad `add` as none, and the name goes only to the matching list's `AddSymbol`; `app/research/universe/page.tsx` gained the Suspense that `useSearchParams` needs; cost if wrong: a stray `?list=indexes` puts the name in the watchlist's field (never sent). Ruling: `AddSymbol.initialTerm` fills the field, focuses it and calls `scrollIntoView` (guarded for jsdom); the search already runs on a term, so the hits appear, but nothing is picked, no dialog opens and no command is submitted (tests). Ruling: More's row sits between Universe and News with the sub-line "Names worth a look this week, from the weekly scan"; the palette entry is the plan's, `pages.test` route list grown. Ruling: the stock page's not-found state links Weekly candidates after Research (R24). |
| **Task 37: Section G's docs** | done except Step 4 | this commit | Docs: `ARCHITECTURE.md` (src/api rows for `community_files.py`, `routers/community.py`, `models/community.py`; `main.py` mount; `src/community/` `group`; the web route list), `SETUP.md` §24 (the page, the states, a troubleshooting row), `STATUS.md`, `docs/web/api.md`, `web/DESIGN.md` (Weekly candidates surface, Universe `?add=`, More, Decision Log), `web/CLAUDE.md`. Gate: full Python **7977 passed, 1 skipped**, ruff clean, mypy **478** files; G6 green; vitest **2089 in 184 files**, tsc and lint clean. **Step 4 pending the merge and the first populated report** (not ticked, not mine) | 2026-12-09 | Ruling: Step 4 stays open by the orchestrator's instruction; the "First real report checked" row is untouched. Ruling: no Telegram command or config key was added, so README and `config/examples` need no change. Cost if wrong: none |
| **Section G exit** | done | this commit (Task 37) | Five task commits (33-37), 37 commits on the branch. Full Python gate **7977 passed, 1 skipped** (baseline 7945 + 32), ruff clean, mypy **478** files (baseline 475). G6 green. Web gate: vitest **2089 in 184 files** (baseline 2028 in 181), tsc and lint clean; G4 scratch build green in Task 35 (route `/research/candidates` present). G1 empty; G2 the same 20 lines; G3 exit 0; G5 over the Section G folders no non-test line; G7 `web/app/layout.tsx:62`; G8 `web/components/shell/BotSheetHost.tsx:26`; `git status --short` clean after the commit. Browser walks and the finish review deferred to Task 39 | 2026-12-09 | Ruling: no browser exists in this run, so G-walks are skipped as the orchestrator said. Cost if wrong: a visual defect in the new page, caught in Task 39 |
| **Section H entry** | done | (rides in Task 38) | H1 Sections A-G on the branch (thirty-seven commits, head `30c69bc3`), status clean apart from this row; orchestrator re-ran: targeted pytest (fence files, `test_community_groups`, `test_api_community`, `test_community_run`) **160 passed**, `ruff check .` clean, `mypy src` clean on **478 files**, web gate **2089 in 184 files**, tsc and lint clean, G1 empty, G2 the 20 lines, G3 exit 0, G7 and G8 one line each; `src/api/community_files.py` imports the standard library and `src.common.config` only and no module under `src/api` imports `src.community` (docstring mentions only). H2 disk 8.6 GiB free, `tests/test_scoreboard_lines.py` **6 passed** | 2026-12-09 | none |
| **Task 38: Telegram's "Mandate:" line** | done | this commit | Red (`formatters.py` restored to `HEAD`, tests edited): 2 of 6 tests failed on exactly the five new strings (the headline test with the in/breach drawdown/breach beta lines, the unmeasured and no-beta test). Green: scoreboard lines 6 passed; full Python gate **7977 passed, 1 skipped** (622 s), `ruff check .` clean, `mypy src` clean on **478 files**; G6 **110 passed**; web gate vitest **2089 in 184 files**, `tsc --noEmit` and lint clean; G1 empty. Disk 8.6 GiB free before the run; the run's `pytest-of-ianlim` tree removed after G6 | 2026-12-09 | Ruling: only the third line of `format_scoreboard_lines` changed, with the five strings verbatim (the two breach strings are built from two literals joined, so the output is the plan's single string); `format_protection_status` and the NLV, Drawdown and Excess lines untouched (R26). Cost if wrong: none beyond copy. Ruling: `SETUP.md` (the scoreboard paragraph) and `ARCHITECTURE.md` (`src/notify/` formatters entry) now describe the new words; `README.md` has no "Mandate:" (grep). Cost if wrong: doc wording. Ruling: the red step ran by restoring `formatters.py` after the implementation was written, not before; same evidence, order differs. Cost if wrong: none |
| **Section H exit** | done | this commit | One task commit after Section G (`git log --oneline main..HEAD` thirty-eight in all); Python gate green (7977 passed, 1 skipped, ruff clean, mypy 478 files), G6 110 passed, web gate 2089 in 184 files with tsc and lint clean, G1 empty; `git status --short` clean after this commit | 2026-12-09 | none |
| **Section I entry** | done | (rides in Task 39) | I1 every section's exit row (A-H) filled; branch at `9fa47321` (thirty-eight commits), status clean apart from this row; Python: Section H's full gate **7977 passed, 1 skipped**, `ruff check .` clean, `mypy src` clean on **478 files**, G6 **110 passed**; the orchestrator re-ran the formatter, scoreboard-lines and fence tests (**38 passed**) and ruff; web gate **2089 in 184 files**, tsc and lint clean; G1 empty, G2 the 20 lines, G3 exit 0, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; G4 green in Section G (route table lists `/research/candidates`); disk 6.7 GiB free | 2026-12-09 | Ruling: the walks run against a scratch build served with a **dummy** `API_TOKEN` and an unreachable `API_URL`. The real token lives only in the operator's private `web/.env.local`, and Global Constraints say never to touch `.env` or a private config from the worktree, so the orchestrator did not read it. Walks W1-W4 need the live API's data (a traded put, a waiting proposal, a ledger trade) and so are **not run**; W5, W6, W7 and the page chrome at both widths are run against error and empty states. W1-W4's steps stay in the walk table for the operator. Cost if wrong: a data-dependent navigation defect that the unit tests (`P1`-`P4`, the section tests) did not catch is found by the operator, not before the merge |
| **Task 39: acceptance walks W1-W7 and the da-vinci finish** | done | this commit | **Build and serve:** G4 scratch build under the scratchpad (never in `web/`), route table 22 rows incl. `/research/candidates`; served with a dummy `API_TOKEN` and `API_URL=http://127.0.0.1:9` on port 3102 (rebuilt twice after fixes); browser: Playwright, 1440x900 and 390x844, light and dark (the app's own `ibkr-theme` key in `localStorage`), plus 767/768/1024 for the breakpoints; every page rendered its failed or loading state, then `Bot status unknown` in the phone bar and `Bot status unavailable` in the rail (never `Running`); the tab-bar badge and the Weekly candidates populated state were also looked at with browser-side stubs of one read each (`/api/options/approvals?status=pending` with 12 rows; `/api/community/candidates` with the synthetic fixture shape), no command pressed, nothing sent; server stopped and scratch build removed at the end. **Walks:** W1-W4 not run (need the live API's data; steps kept for the operator below). W5, W6, W7 pass at both widths, with the finds below fixed. Over 19 routes x 2 widths: no horizontal scroll (`scrollWidth == clientWidth`), no link inside a link or button in the DOM, no em dash or banned word in any rendered text. Top bar 48px, wordmark link, Search button 44px, tab bar five tabs at 56x44, rail from 768px, breadcrumb from 768px (hidden at 767), skip link appears on the first Tab (fixed, 12px in, 134x44), `Term` opens its sentence in place (Home's Open P&L), the Glossary card renders on `/explain` at both widths, dark theme legible on every page seen. **da-vinci** (critique, audit, polish; DESIGN.md ratified, G3 exit 0): four fixes, each test first: (1) `PageHeader` actions sit beside the title and the dek has its own full-width line (News's Refresh icon sat on a row of its own at 390 and Research's pills under its dek; the first attempt capped the dek itself at 65ch, which let a wide row keep it on the title's line, caught in the browser, so the dek's wrapper now carries `basis-full`); (2) `RefreshButton scope="broker"` is `whitespace-nowrap shrink-0` ("Update from IBKR" stacked over three lines at 390 on Home); (3) `PositionPage` drops `-mr-2` on the labelled button (it hung 8px past the gutter, loaded and not found); (4) `TickerView`'s failed and no-history states keep `NameLinks current="ledger"` (W6: the name's Stock page was not one tap away there). **Left, with reasons:** (a) Home's Strategy track wraps `Value` onto a second row at 390 (the primitive's documented, designed wrap with its `max-md:gap-y` and 44px hit boxes; pre-existing and shared by every page that uses it; cost: one ragged control); (b) the Stock page's row-1 gap under "Your SYM" at 1024px+ (R19): cannot be judged without a loaded chart; the chart is 280px, so an unheld name's short Your SYM card leaves a hole under it; the fix (two lg columns with `display: contents` below lg and CSS `order`) puts DOM order out of step with the phone's visual order, which R19 had rejected; left for the operator's look on live data; (c) `viewport-fit=cover` not added: `web/app/layout.tsx` has no viewport export, so `env(safe-area-inset-top)` on the top bar is 0 (a no-op, harmless); adding it would put content under the notch in landscape and the tab bar has no left or right inset; cost: none today; (d) a `Term` opened in a flex row of labels (Home's Positions header) pushes its siblings below the sentence; kept, the sentence stays beside its own label; (e) the tab-bar badge (a 12 looked at) and the Manual order pill (140x44, 17px type) are fine; the Traded card and the bot chip are skeletons for about 3 seconds, then words. **Docs cross-check:** `ARCHITECTURE.md` had three stale spots (`BackToLedger` twice, no `SkipLink`), fixed; `SETUP.md` section 24 and the "Against the market:" line, `STATUS.md`, `docs/web/api.md`, `docs/web/openapi.json` and `web/lib/api-types.ts` already carry the branch's changes (grep found each new module and the route); `web/DESIGN.md` Page header paragraph and Decision Log updated. No config key, Telegram command, command kind or ORM model, so those rows do not fire. **Gate:** vitest **2093 in 184 files** (baseline 2089 in 184: +4 tests, no new file), `tsc --noEmit` and lint clean; G1 empty; G2 20 lines; G3 exit 0; G5 over `web/components/ui web/components/shell web/components/ledger web/features/position` prints nothing; G7 `web/app/layout.tsx:62`; G8 `web/components/shell/BotSheetHost.tsx:26`; no Python touched, so no Python gate | 2026-12-09 | Ruling: W1-W4 not run (orchestrator ruling: dummy token, dead upstream; cost if wrong: a data-dependent navigation defect the unit tests missed is found by the operator). Ruling: W5's "after one hop two entries" is shown from a cold `/stock/ZZZZ` (trail 1 entry, News pill, trail 2 entries, BackLink cuts it back to 1), because a cold `/trades/<id>` that does not load has only top-level links (`/trades?view=history` and `/` start the trail again by rule 1, as designed) and no deeper hop; its cold state shows `Back to Trades`, `Trades, History` and `Home`, and no `NameLinks` (R18: the not-found knows no symbol); cost if wrong: none. Ruling: the walks used the app's own `localStorage` theme key and browser stubs of two reads, not the Theme control or the real API; cost if wrong: none. Ruling: screenshots stay in the scratchpad, not committed. Ruling: da-vinci's Strategy wrap, the R19 gap and `viewport-fit` are left (above); each is a design call, not a defect with a safe test-first fix; cost if wrong: they are found on the operator's phone |
| **Whole-branch review (opus)** | done | (review only; report `ww/opus-review.md` in the session scratchpad) | Opus (effort high) read `main..b06a72b9` (39 commits) in six passes, read-only. Verified clean: protected files byte-identical, G2 the same 20 files, the API route writes nothing and imports no `src.community`, `community_files.py` imports only the standard library and `src.common.config`, `where.ts`/`isSafeHref` drop hostile entries, hydration agrees, `addable` server-side, no lime on the candidates page, Telegram's five strings exact, no em dash, banned word, hex or raw palette class added; only `BackToLedger.test.tsx` deleted (with its component). Verdict **with fixes**: **C1** (Critical, orchestrator-confirmed in `BackLink.tsx:18-26,46-48`, `Breadcrumb.tsx:37,50-52`, `trail.ts:23`): "Back to X" calls `router.back()` whenever the trail has two entries, but a return to a page already in the trail (rule 3) is a forward navigation, so on the spec's own walk (Trades day T, put P, BAC stock S, the put again) the trail is `[T,P]` while history is `T,P,S,P` and "Back to Trades" lands on S; a same-page hash link (the "Value file" pill) adds a history entry the trail ignores. **I1** (Important, confirmed `NavTrail.tsx:57-62`): a stale stored trail is trusted on a fresh page load (a bookmark opened in a tab that holds `[Home, BAC]`), so Back can leave the app; `BackLink.test.tsx`'s first test pins exactly that. **I2** (Important, confirmed `PositionsView.tsx:154-155`, same in `CampaignsView.tsx:122-123`, `NewsFeed.tsx:29-38`): the search text is seeded once from the address, so the palette's new `/portfolio?q=SYM` row, opened on Portfolio, changes the address and trail but not the list. **Minor**: M1 `run_missed` (`community.py:186`) compares the slot with the newest readable run; M2 two config numbers in static copy (`glossary.ts:98` "two puts sent today" is `envelope.stacking.same_day_fills`, `UniverseList.tsx:83` "0.45 means 45%"); M3 wrong field names in `docs/web/api.md`; M4 `detailHref`'s `?view=history&day=` is read by nothing now and `ProposalCard.tsx:45`'s comment is wrong. Declined to judge (set aside by the reviewer): visual layout (Task 39's), a server request per keystroke (existing pattern), Term target size, the landmark name (R22), the halted banner's button size (Section B), spec-fixed wording, a cosmetic bot-sheet remount, scan counts defaulting to 0, a breadcrumb key collision reachable only from tampered storage | 2026-12-09 | Ruling: all of C1, I1, I2 and M1-M4 are fixed in the fix pass. Ruling on M4: the hand-carried `?view=history&day=` stays (Task 17 Step 2 removes it only after W1 passes, and W1 did not run); only the wrong comment changes. Cost if wrong: dead query parameters stay until the operator's W1 |
| **Review fix pass (sonnet)** | done | `26718bea` (C1, I1), `6477b704` (I2), `e35a0214` (M2, M4), `33485221` (M1, M3), and this row's commit | Every fix test first (red for the right reason, then green). **C1/I1:** `NavTrailProvider` now exposes `aligned` (`{ len }` or null), set only for a visit that is not the first in the document, is a rule 4 push (`isPushStep` in `lib/trail.ts`), had no `popstate` since the previous visit, and left `history.length` exactly one longer than at the previous labelled visit; `BackLink` and `Breadcrumb` call `router.back()` only through `mayUseHistory` (`click.ts`: plain click, aligned, and `history.length` still equal at click time), else the link navigates. The provider works the step out from a ref outside any updater. A first visit whose `performance` navigation entry says `navigate` ignores the stored trail (`reload` and `back_forward` keep it; no entry keeps it). New `NavTrail.test.tsx` (10 tests: the spec's walk, push then one `router.back()` for link and crumb, hash push before the click, hash push between visits, popstate, first visit with two stored entries, navigate/reload/back_forward) and `trail.test.ts` `isPushStep` tests; `BackLink.test.tsx`'s stale-storage test and the cold-load crumb test now assert link navigation. **I2:** one hook, `lib/useSyncedSymbolText.ts` (with its own tests), used by `PositionsView`, `CampaignsView` and `NewsFeed`; the three view tests use a reactive `useSearchParams` mock to change the address from outside, and each has a multi-word-search-not-clobbered test. **M1:** `run_missed` compares the slot with the newest run file of any kind, so an unreadable file for the slot is `unreadable` and never also missed (2 new tests; response model unchanged, `openapi.json` and `api-types.ts` unchanged). **M2:** the stacking-limit entry now says "a set number sent today" (kept to 30 words, no number; a test pins it); the strike band caption now says "as a decimal share of the price, not a percent" (no example). **M3:** `docs/web/api.md` Weekly candidates section rewritten against `src/api/models/community.py` (`why.new_this_week`, `python`, `claude {verdict, reason}`, `addable`, and so on). **M4:** comment corrected, the query stays. The plan's A0 list and the Section A, B, C and G entry checks are ticked; Task 17 Step 1, Task 21 Step 4, Task 26 Step 2 and Task 37 Step 4 stay unticked (not run). Gates: web **2119 in 186 files** (baseline 2093 in 184), tsc and lint clean; Python full gate **7979 passed, 1 skipped**, `ruff check .` clean, `mypy src` clean on **478 files** (`ww/py-fix.txt`); G6 **110 passed**; G1 empty, G2 the same 20 files, G3 exit 0, G5 no non-test line, G7 `web/app/layout.tsx:62`, G8 `web/components/shell/BotSheetHost.tsx:26`; disk 13 GiB free | 2026-12-09 | Rulings: (1) `aligned` is deliberately conservative: a full browser history (length stops growing past its cap), a reload and a cold load all read null, so Back follows the link there; cost if wrong: a few Back clicks land by a fresh navigation (scroll not restored) instead of through history, never on the wrong page. (2) A `navigate`-type first load drops the stored trail, including a hard reload by a plain `<a>` inside the app; cost if wrong: Back shows the section parent once instead of the earlier page. (3) `useSyncedSymbolText` keeps a short queue of the values the view wrote (not one "last written" value) so a late address from an earlier keystroke cannot overwrite newer typing; cost if wrong: a write the router never reports stays queued and could make one later outside change to that exact value be ignored until another outside change. (4) M1 treats a slot whose file exists but does not open as not missed; cost if wrong: a run that crashed after writing a broken file shows "could not be read" and not "wrote no report". (5) M2's strike band caption drops the worked example rather than inventing one that might match a config value; cost if wrong: slightly less help reading a band |
| **Merge** (fast-forward onto `main`, on the operator's yes) | done | `main` fast-forwarded `4ab1cca0` to `39aa2e05` (the 44 branch commits), then this row's commit | No test run in the main checkout (live-data rule); the merged tree is the branch tip the review fix pass gated (web 2119 in 186 files, Python 7979 passed, 1 skipped, ruff and mypy clean) | 2026-12-10 | Operator's yes ("merge, push, and restart"). Rulings: (1) merged at 14:41 SGT (01:41 ET), after the 17:30 ET brief and the EOD run and before the 08:45 ET check, with no job mid-run in the value, research, EOD or Mastermind logs. (2) The worktree `.claude/worktrees/web-wayfinding` and its branch stay in place: walks W1-W4 and Task 17 Step 2 are still open |
| **Push** (on the operator's yes) | done | `origin/main` moved from `3b9e93f7` to this row's commit (carries `4ab1cca0`, the 44 branch commits and this commit) | `git rev-list origin/main..main` empty after the push | 2026-12-10 | Operator's yes |
| **Restart** (Python changed in G and H: `./ibkr restart` after the merge, on the operator's yes; record the `ps` start times of the `scripts.run_` processes only) | done | none | All seven `scripts.run_` processes (`approval_service`, `monitor`, `api`, `research_worker`, `spreads`, `news`, `value`) started **Thu 10 Dec 2026 14:41:42 SGT**, after the merge (14:41:30). `./ibkr status`: supervisor and gateway running, all 11 health checks OK. The API serves `/community/candidates` (in `openapi.json`; 401 without the token) | 2026-12-10 | Operator's yes. Note: `./ibkr restart` also restarts the opt-in gateway agent, so the services' first connect at 14:41:44 was refused (port closed, then Error 10141, the paper-trading disclaimer, while the Gateway finished logging in); each retried on its own: the approval service and the monitor were connected by 14:42:08, spreads by 14:42:14 (its "service started" line runs only after a connect). No other error in the post-restart log lines |
| **First real report checked** (Friday 11 December ET's run, or the first populated one: Task 37's last step) | | | | | |

*(Rows are filled as each task lands; a ruling is any deviation from the task text, and why, with its cost if wrong.)*

## Rulings and deviations (spec against code; the code wins)

Each was found by reading the file in the planning session. The spec is not edited; the plan carries the difference.

| # | Spec says | Code says (file:line) | Ruling | Cost if wrong |
|---|---|---|---|---|
| R1 | "Trades, Mon 8 Dec" (6.2, 6.7, 6.8) | 8 December 2026 is a Tuesday | Labels use the real weekday: "Trades, Tue 8 Dec" (`where.ts` `dayWords`, pinned by `where.test.ts`) | none |
| R2 | 6.11: Activity's `month` is local state set by `MonthStepper` | Already `?month=` through `web/features/activity/useMonthParam.ts:12-24` (`router.replace`), read in `PayView.tsx:25` | Nothing to build; `where.ts` names it ("Activity, Pay, December") | none |
| R3 | 6.4: the target heading id is at `TargetCard.tsx:191` | `:191` is the section with `aria-labelledby="target-title"`; the id is on the h2 at `:192` | Same anchor, `/more#target-title` | none |
| R4 | 6.10: Portfolio's campaign card is `CampaignRow.tsx:37` | `web/components/pnl/CampaignRow.tsx` is Activity Pay's legs table (`LedgerTable.tsx:5,44`); Portfolio's card is `Thread` in `web/features/portfolio/CampaignsView.tsx:48-100`, legs in `Leg` `:27-46` | Both get links: `Thread` in Task 20, `CampaignRow` in Task 24. `CampaignLeg` carries `right`, `strike`, `expiry` (nullable) and `known` (`web/lib/api-types.ts:2220-2238`), so a leg is a `ContractLink` when known and all three are present, else plain text | a leg without a link |
| R5 | 6.10: ledger trades list symbol and contract become links (`TradesTable.tsx:51`, `TradePanel.tsx:75`) | Each `<tr>` is itself interactive (`tabIndex={0}`, `onClick`, `onKeyDown`, `TradesTable.tsx:35-44`) | Rule R1: no link inside the row; `TradePanel` (the row's destination, `:73-76`) carries `TickerLink to="ledger"` and `ContractLink` | none |
| R6 | 6.10: "a ticker printed on a feed card links to its news brief (found by the grep)" | The spec's grep over `web/components/news` and `web/features/news` finds only `NewsFeed.tsx:55` (an input's value) and `CalendarColumn.tsx:62,68` (already a link) | Nothing to change | none |
| R7 | 6.9: positions and campaigns "both refresh every 60 seconds" | `CampaignsView.tsx:123` polls every 30 seconds | `NameLinks` polls campaigns at 30 s and positions at 60 s (`PositionsView.tsx:144`), like the views that share the keys | none |
| R8 | 6.9: Value file shown "when the name is on a value list" | `GET /value/SYM` returns `available` and `file` (`ValueTickerResponse`, `api-types.ts:7026-7036`; `ValueFileOut.lists`) | Shown when the read is pending, failed or `available: false`, or `file` is non-null | a pill for a name scored but on no list |
| R9 | 6.12 W2: "Back three times" | The value block is a fragment of the stock page; `where.ts` drops fragments, so it is not a trail entry | W2 is two Backs (stock page, then Research on Quality growth) | none |
| R10 | 6.12 W3: "Back four times: Home" | Home, BAC, Ledger, a contract is three Backs | W3 starts by opening the proposal's page from Home (Home, proposal, BAC, Ledger, contract: four Backs) | none |
| R11 | 6.5 item 9: "Your watchlist" at `WatchlistTable.tsx:97-99` | h2 at `:91-93`; the failed and empty sentences at `:68`, `:72`; the component's doc comment `:35` | All four change to "Names you follow" wording | copy |
| R12 | 6.5 item 5: "Ticker news" at `Headlines.tsx:31` | The link is at `:32` | Same site | none |
| R13 | 6.5 item 12: fix "Cumulative realized P&L" (`EquityChart.tsx:57-58`) | `:57`; the grep also finds "Realized", "Unrealized" headers (`components/pnl/CampaignRow.tsx:11-12`) and "Unrealized total" (`components/pnl/SummaryPanel.tsx:102`) | All three change to "realised"; `kind="realized"` props are code, not copy, and stay | copy |
| R14 | 6.5 item 7: palette gains Bot controls, Weekly candidates and Glossary in Phase 1 | `openBotSheet` arrives in Section B, the page in G, the Glossary card in F | Each entry lands with what it opens (Tasks 10, 36, 30). `features/search/pages.test.ts:29-30` holds a route list and splits on `?`: it grows and splits on `#` too; a Bot controls entry has no route, so `PageHit` gains an optional `action: "bot"` | none |
| R15 | 8.5 `not-draining`: "The trading service is not draining commands" becomes "has not picked up your requests lately" | The phrase also lives in `CommandReceipt.tsx:77` (protected, byte-identical) | Only `components/shell/DrainWarning.tsx:16-19` and `RefreshButton.tsx:30` change; the receipt keeps its words (Task 31) | two wordings for one state |
| R16 | 8.5 `slow-loss-brake`: "new put selling is halved" | The half is config (`envelope.slow_breaker.csp_budget_fraction`, `SETUP.md:2364-2365`) | Section 4's rule: "the budget for new puts is cut and the spreads book opens nothing" (`P5`) | none |
| R17 | 8.4: legs "with the band from the payload" | `ScoreboardOut` carries no band (`api-types.ts:5642`; `leg_band_pct` is config only, `config/examples/settings.yaml:574-583`) | Copy says "a set band"; adding the band to the payload is a later API change | none |
| R18 | 6.8 R2: the Proposal page's not-found state keeps `NameLinks` | `web/app/trades/[approvalId]/page.tsx`'s not-found knows no symbol ("This proposal does not exist or has been pruned.") | `PageTrail` plus links to Trades, History and Home | none |
| R19 | 6.9: "Your SYM" second on a phone, top of the right column from 1024px | `StockPage.tsx:131-167` holds two column containers | One placed grid of four items in DOM order (chart, Your SYM, left rest, right rest), Your SYM `lg:col-start-2 lg:row-start-1`; da-vinci judges any row-1 gap | layout classes |
| R20 | 6.2: breadcrumb from 768px; "on a phone only the BackLink shows" | n/a | `PageTrail` shows the BackLink at every width and the Breadcrumb beside it from 768px (spec 12 "the BackLink alone satisfies G6" implies the BackLink stays on a desktop) | clutter, da-vinci's call |
| R21 | 7.5: `AddSymbol` "learns to preselect" | `components/universe/AddSymbol.tsx:45-57` is a command site; a Watchlist add fires as soon as a hit is picked (`:113-118`) | `?add=` only prefills the field, focuses it and scrolls its list into view; it never picks a hit or sends anything (G2 unchanged) | none |
| R22 | 6.5 item 4: both landmarks named "Main" | Today "Sections" (`Rail.tsx:30`) and "Primary" (`TabBar.tsx:12`) | Both "Main"; tests that query the old names change | none |
| R23 | 6.4: Research's sub-line "Value book candidates, your watchlist and sectors" | 6.5 item 9 renames the watchlist "Names you follow" | "Value book candidates, names you follow and sectors" | copy |
| R24 | 6.10: the Stock page's not-found gets a Weekly candidates link | The page arrives in Section G | Universe and Research links in Task 16; Weekly candidates in Task 36 | none |
| R25 | 10, Phase 6: "the doc rows for `formatters.py` in `CLAUDE.md`'s table" | No new formatter function, so that row does not fire | `ARCHITECTURE.md`'s `src/notify/` text and `SETUP.md:2721` change; `README.md` has no "Mandate:" | none |
| R26 | 10, Phase 6: the builder greps `src/notify` for other renamed terms | `formatters.py:2157-2197` also prints "NLV ... vs 50/50 ... (excess ...)", "Drawdown ... (benchmark ...)" and "Excess by market"; `format_protection_status` (`:2204-2215`) prints "*Protections*" and the raw switch names | Spec 3 limits Phase 6 to the "Mandate:" line, so only that changes; the rest is listed for the operator (Operator to-dos) | Telegram half-renamed |
| R27 | 6.1: ledger Back target "Activity, Ledger" | `components/ledger/BackToLedger.tsx` says "Activity · Ledger" | The trail's words "Activity, Ledger" | none |
| R28 | 11: `web/CLAUDE.md`'s command-site list is stale | Confirmed: G2's grep lists `web/features/trade/ManualOrder.tsx` | Fixed in Task 11 | none |
| R29 | 6.5 item 6: "Asking IBKR for fresh data is always a labelled secondary button" | `RefreshButton.tsx` has two modes: `scope="broker"` (AccountHero `:47,86`, PositionPage `:141,181`) sends `refresh`; `scope="page"` reloads queries | The broker mode becomes a labelled secondary button, "Update from IBKR", same hook; the icon stays for `scope="page"` only; `components/portfolio/RefreshControl.tsx:52-55` "Refresh" becomes "Update from IBKR" | none |
| R30 | 6.3: "`BotSheet` is mounted once" | `BotCard.tsx` mounts its own `BotSheet` with its own `open` state | A `BotSheetHost` mounted once in the layout, opened by `openBotSheet()` (the `lib/search.ts` event pattern); `BotCard` calls it (G8) | none |
| R31 | 3/W5 "Back to Trades" for a cold `/trades/<id>` | `where.ts` `fallbackFor("/trades/7")` is `{ "/trades", "Trades" }` | As the spec | none |

## Global Constraints

- Core invariant, every fence and the three written exceptions in root `CLAUDE.md` are untouched. Nothing here places,
  sizes, prices or gates anything. Claude's words always carry a "Claude's ..." label and never sit on a button.
- The API writes exactly one trading-DB table (`app_commands`); the new route writes nothing.
  `tests/test_web_fence.py`, `test_community_fence.py`, `test_store_isolation.py`, `test_value_fence.py`,
  `test_eval_skills.py` and `test_openapi_current.py` stay green and unweakened. `src.community` is imported only by
  its package and `scripts/run_community.py`.
- UI: tokens only (no raw palette class, no hex); `.tabular` on numbers; lime only on the primary act (and the
  existing pending badge); unknown is a hatched `n/a`, never `$0` or blank; no state by colour alone; green and red
  only on signed money; no shadow except the sheet and the confirm dialog; 44px phone targets (24px for a stub line);
  `prefers-reduced-motion` respected. **Zero em dashes and none of "seamless", "robust", "unlock", "elevate" in any UI
  copy.** **No config threshold in static copy** (spec 4): a number that lives in config comes from the payload or
  the sentence says "a set share".
- Gates run from the worktree root. Web: `cd <W>/web && npx vitest run && npx tsc --noEmit && npm run lint`. Python
  (Sections G, H, I): `python -m pytest -q && ruff check . && mypy src`, only after `df -h /System/Volumes/Data` shows
  **at least 6 GiB free** (8.7 GiB on 2026-12-09); under that, stop and ask. `tests/test_scan_timeout.py` is a known
  flake: if it is the only failure, re-run it alone; green means "scan timeout flake" in the log. Never run pytest in
  the main checkout. The repo is not prettier-formatted: never run `prettier --write`.
- In a Bash call `cd` and variables do not persist: write `<S>` and `<W>` out as absolute paths every time. A red
  check for a new module moves the named source files to `<S>/ww/red/` and back; for an edited file it uses
  `git stash push -- <paths>` and always ends with `git stash pop`.
- Never import `scripts.run_*`; never run `ps` with full arguments (filter to `scripts.run_` names); never touch
  `data/`, a private config, `.env` or a running daemon from the worktree.

**Shared checks (referenced by every section exit):**

- **G1, protected files:** `git diff --stat main -- web/components/options/DecideControls.tsx web/components/options/ConfirmAction.tsx web/components/options/CommandReceipt.tsx web/components/options/HaltControl.tsx web/components/options/AutonomyControl.tsx web/components/options/RollModeControl.tsx web/lib/commands.ts web/lib/receipt.ts` prints nothing.
- **G2, command sites:** `grep -rln "submitCommand\|confirmCommand\|postCommand\|useCommand" web/features web/components web/lib | grep -v "\.test\." | sort`
  prints exactly these 20 lines (as on `3b9e93f`): `web/components/ledger/ImportView.tsx`,
  `web/components/ledger/TradePanel.tsx`, `web/components/news/BriefRequest.tsx`,
  `web/components/options/AssessedRow.tsx`, `web/components/options/AutonomyControl.tsx`,
  `web/components/options/DecideControls.tsx`, `web/components/options/HaltControl.tsx`,
  `web/components/options/RollModeControl.tsx`, `web/components/options/RollProposal.tsx`,
  `web/components/portfolio/RefreshControl.tsx`, `web/components/portfolio/useBrokerRefresh.ts`,
  `web/components/universe/AddSymbol.tsx`, `web/components/universe/UniverseList.tsx`,
  `web/components/value/ValueDecide.tsx`, `web/features/home/ReviewSheet.tsx`, `web/features/more/TargetCard.tsx`,
  `web/features/stock-value/AnalyseButton.tsx`, `web/features/trade/ManualOrder.tsx`,
  `web/features/trades/SubmittedWatcher.tsx`, `web/lib/commands.ts`.
- **G3, design spec:** `python3 ~/.claude/skills/da-vinci/scripts/design_md_check.py web/DESIGN.md` exits 0.
- **G4, scratch build** (never inside `web/`):
  `rm -rf <S>/ww/build && mkdir -p <S>/ww/build && rsync -a --exclude node_modules --exclude .next web/ <S>/ww/build/web/ && ln -s <W>/web/node_modules <S>/ww/build/web/node_modules`
  then `cd <S>/ww/build/web && npm run build`; the route table lists every route under `web/app` (record the row
  count; Section G adds `/research/candidates`). A `next/font/google` fetch error is transient: retry up to three
  times. Then `rm <S>/ww/build/web/node_modules` and `rm -rf <S>/ww/build` (Task 39 keeps it until its last step).
- **G5, da-vinci lint:** `python3 ~/.claude/skills/da-vinci/scripts/lint.py <folders>` prints no line for a non-test
  file, over every folder the section touched that exists. The one known line is
  `web/features/explain/ExplainPage.test.tsx:62` (a test file).
- **G6, fences:** `python -m pytest -q tests/test_web_fence.py tests/test_value_fence.py tests/test_eval_skills.py tests/test_openapi_current.py tests/test_community_fence.py tests/test_store_isolation.py` passes (disk check first).
- **G7, one palette:** `grep -rn "<CommandPalette" web/app web/components web/features | grep -v "\.test\."` prints
  exactly one line, in `web/app/layout.tsx`.
- **G8, one bot sheet** (from Task 10): `grep -rn "<BotSheet\b" web/app web/components web/features | grep -v "\.test\."`
  prints exactly one line, in `web/components/shell/BotSheetHost.tsx`.

**Extracting and applying a patch.** A0 extracts every block to `<S>/ww/<name>.out` and checks the hashes. A step
"Check and apply `Pn`" means, from `<W>`: `git apply --check <S>/ww/Pn.out` (prints nothing; any error: stop) then
`git apply <S>/ww/Pn.out`. If the file is missing (a new session), re-extract it:
`python3 <S>/ww/plan_block.py docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md Pn > <S>/ww/Pn.out && shasum -a 256 <S>/ww/Pn.out`.

## Review Focus

1. **Back never lands somewhere the user has not been**, and never leaves the app: a cold deep link (Telegram, a new
   tab, a bookmark) falls back to the section parent; a hostile `sessionStorage` entry is dropped; `router.back()` is
   used only for the entry under the top. Pinned by `P1`'s `readTrail`/`isSafeHref` tests and `P2`'s BackLink tests;
   walked in W5 (Task 39).
2. **Unknown is never none on the new surfaces**: a failed or pending read shows the `NameLinks` pill (`P4` tests), the
   "Your SYM" card says a read failed instead of "nothing" (Task 16 test), the candidates page's nine states (Task 35
   tests), `GET /community/candidates` answers 200 with `state` for any unreadable file (Task 34 tests).
3. **No link inside a link** on any row surface (`PositionRowItem`, History's order and Not-traded rows, the ledger
   trades row, `AssessedRow`, the candidates card): `expectNoNestedInteractive` in Tasks 13, 15, 16, 20, 23, 35.
4. **The candidates page never makes a name look approved**: no lime, the add is a link to Universe, `addable` is
   computed server-side, the sector warning shows whenever `sector_tag_now` is null and an add is offered, a name
   outside the research directory or reserved for spreads says why instead of linking (Task 34 and 35 tests).
5. **Every plain-English sentence is true to the code** and quotes no config number: each glossary `source` re-read
   (Task 27 row), the Home rewrite's thresholds absent from static copy (Task 29 test), Telegram's line (Task 38 test).

---

## File structure

```
docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md, the spec                COMMIT (A0, on main)
web/lib/nav.ts, components/shell/{Rail,TabBar,SkipLink(new),RefreshButton}.tsx,
  components/portfolio/RefreshControl.tsx, app/layout.tsx, features/search/pages.ts,
  features/trades/TradesPage.tsx, features/activity/views.ts, components/home/WatchlistTable.tsx,
  features/home/{HomePage,PayCard}.tsx, components/pnl/{EquityChart,CampaignRow,SummaryPanel}.tsx,
  app/more/page.tsx, features/explain/ExplainPage.tsx, features/portfolio/AccountDonut.tsx, DESIGN.md    MODIFY (A)
web/lib/{where,trail,useUrlState}.ts, components/nav/{NavTrail,BackLink,Breadcrumb}.tsx, click.ts       CREATE (P1-P3)
web/lib/bot.ts, components/shell/{BotSheetHost,TopBar}.tsx, components/ui/PageHeader.tsx               CREATE (B)
web/components/shell/{BotCard,HaltedBanner}.tsx, components/search/CommandPalette.tsx, the seven back
  links' pages, components/ledger/BackToLedger.tsx (deleted)                                            MODIFY (B)
web/components/nav/{links,NameLinks}.tsx, lib/test-nesting.ts                                          CREATE (P4)
web/features/stock/YourName.tsx                                                                         CREATE (C)
web/features/home/{TradeCard,ProposalCard}.tsx, features/trades/HistoryView.tsx,
  components/options/ApprovalDetail.tsx, features/position/{PositionPage,Headlines}.tsx,
  features/stock/StockPage.tsx, features/stock-value/ValueBlock.tsx                                     MODIFY (C, D)
web/features/{research/TopOpportunities,portfolio/PositionsView,portfolio/CampaignsView,
  portfolio/CalendarView,research/OpportunityCard}.tsx, components/{value/ValueCard,home/SectorCard}.tsx  MODIFY (D)
web/components/news/{NewsFeed,NewsTicker?}.tsx, features/news/NewsTickerPage.tsx, features/activity/FillsView.tsx,
  components/ledger/{TickerView,TradePanel,TickerTable,LedgerOverview}.tsx, components/options/OrdersTable.tsx,
  components/pnl/CampaignRow.tsx, features/claude-context/{PlanCard,NamesCard}.tsx                       MODIFY (E)
web/features/explain/glossary.ts (+ test)                                                                CREATE (P5)
web/components/ui/{Term,Caption}.tsx, features/explain/GlossaryCard.tsx                                 CREATE (F)
web/components/ui/Stub.tsx, features/home/{MandateCard,ProtectionStrip,scoreboard}.ts(x),
  features/explain/ExplainPage.tsx, components/shell/DrainWarning.tsx, many caption sites               MODIFY (F)
src/community/{schemas,report,runner}.py                                                                 MODIFY (G)
src/api/community_files.py, src/api/models/community.py, src/api/routers/community.py                   CREATE (G)
src/api/main.py, tests/conftest.py, tests/test_store_isolation.py, tests/test_community_fence.py,
  docs/web/{api.md,openapi.json}, web/lib/api-types.ts                                                    MODIFY (G)
tests/test_community_groups.py, tests/test_api_community.py                                             CREATE (G)
web/app/research/candidates/{layout,page}.tsx, web/features/community/*                                 CREATE (G)
src/notify/formatters.py, tests/test_scoreboard_lines.py                                                MODIFY (H)
ARCHITECTURE.md, SETUP.md, STATUS.md, web/CLAUDE.md, web/DESIGN.md                    MODIFY (with each section's last task)
```

---

## Section A: Quick wins (Tasks 1-6) · model: sonnet (effort high)

**Reads:** this section; `web/lib/nav.ts` and `nav.test.ts`; `web/components/shell/Rail.tsx` (lines 25-70),
`TabBar.tsx`, `RefreshButton.tsx`, `HaltedBanner.tsx`; `web/app/layout.tsx`; `web/components/portfolio/RefreshControl.tsx`
(lines 40-60); `web/features/search/pages.ts` and `pages.test.ts`; `web/features/trades/TradesPage.tsx` (lines 55-90);
`web/app/more/page.tsx`; `web/features/home/PayCard.tsx` (lines 185-200); `web/features/explain/ExplainPage.tsx` (lines
20-40); `web/DESIGN.md` Layout (302-322), Rail and tab bar (456-461), More (463).

**Spec for da-vinci (Tasks 1-6):** no new token, colour, radius or shadow. The Trades tab's badge is the rail's lime
pending count at the tab's icon corner; tab labels 12px (`text-xs`), five tabs still fit at 390px. "Skip to content"
is visually hidden until focused, then a pill at the top-left above everything. "Update from IBKR" is the secondary
`Button`; the page refresh icon stays the quiet round icon and shows its label beside it while focused. The Manual
order control is a secondary pill beside Refresh. More: six groups, each with a small muted heading (13px/600), rows
as today. Inline text links are underlined (offset 2px, ink): a rule written now, applied to ticker links in
Sections C-E.

**A0. Setup (orchestrator, before the entry checks).**

- [x] In the main checkout (`/Users/ianlim/Desktop/IBKR Investments`, on `main`): `git status --short` shows only
  `?? data/value_filing_reads.json` (a runtime file: leave it alone),
  `?? docs/superpowers/specs/2026-12-09-web-wayfinding-and-plain-english-design.md` and
  `?? docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md`.
- [x] Commit the two docs: `git add docs/superpowers/specs/2026-12-09-web-wayfinding-and-plain-english-design.md docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md`
  then `git commit -m "docs(plan): web wayfinding, weekly candidates and plain English"` (with the session's
  attribution lines). `git log --oneline -2` shows it over `3b9e93f`; if `main` moved past `3b9e93f`, run each patch's
  `git apply --check` in the worktree before going on, and stop on any failure.
- [x] `df -h /System/Volumes/Data` shows at least 6 GiB free. Below that, stop and ask.
- [x] Create the worktree, one command per call: `git worktree add .claude/worktrees/web-wayfinding -b feat/web-wayfinding main`;
  `ln -s "/Users/ianlim/Desktop/IBKR Investments/.venv" "/Users/ianlim/Desktop/IBKR Investments/.claude/worktrees/web-wayfinding/.venv"`;
  `ln -s "/Users/ianlim/Desktop/IBKR Investments/web/node_modules" "/Users/ianlim/Desktop/IBKR Investments/.claude/worktrees/web-wayfinding/web/node_modules"`;
  then from the worktree root `IBKR_CONFIG_USE_EXAMPLES=1 .venv/bin/python -c "from src.storage.db import init_db; init_db()"`.
  `<W>` = `/Users/ianlim/Desktop/IBKR Investments/.claude/worktrees/web-wayfinding`.
- [x] Write the patch helper (`<S>` = this session's scratchpad, absolute):

```bash
mkdir -p <S>/ww/red && cat > <S>/ww/plan_block.py <<'PY'
"""Print one fenced block of the web wayfinding plan, found by its marker comment.

Usage: python3 plan_block.py <plan.md> <NAME> > out
The block is the first four-backtick fence after the marker line for NAME. For a patch (NAME starts
with "P") an empty line is written back as one space: a diff's blank context line is a single space,
and an editor may have stripped it.
"""
import sys

plan, name = sys.argv[1], sys.argv[2]
text = open(plan, encoding="utf-8").read()
mark = text.index("<!-- block " + name + " -->\n")
fence = text.index("\n" + "`" * 4, mark) + 1
body = text.index("\n", fence) + 1
end = text.index("\n" + "`" * 4 + "\n", body)
lines = text[body:end].split("\n")
if name.startswith("P"):
    lines = [line if line else " " for line in lines]
sys.stdout.write("\n".join(lines) + "\n")
PY
```

- [x] From `<W>`: `for b in P1 P2 P3 P4 P5; do python3 <S>/ww/plan_block.py docs/superpowers/plans/2026-12-09-web-wayfinding-and-plain-english.md $b > <S>/ww/$b.out; done; shasum -a 256 <S>/ww/*.out`.
  Every line matches the table in "How the code is given". Any mismatch: stop.
- [x] Record A0 in the Progress log (commit hash, worktree path, hashes OK, free disk) in Task 1's commit.

**Entry checks:**

- [x] **A1. Starting point.** In `<W>`: `git log --oneline -2` shows the A0 commit over `3b9e93f`; `git status --short`
  is empty.
- [x] **A2. Baseline green.** `cd <W>/web && npx vitest run && npx tsc --noEmit && npm run lint`: vitest **1725 in 163
  files** on 2026-12-09 (record the count). Python baseline (disk check first): `python -m pytest -q && ruff check . &&
  mypy src` from `<W>`; record passed, skipped and the mypy file count (not measured at planning).
- [x] **A3. G1, G2, G3, G7 as defined.**

**Section exit:** six task commits after A0; web gate green (count recorded); G1, G2, G3, G5 (`web/lib web/components/shell
web/components/portfolio web/features/search web/features/trades web/features/activity web/components/home
web/features/home web/components/pnl web/app/more web/features/explain web/features/portfolio`), G7;
`git status --short` clean.

### Task 1: Nav ownership, the tab bar, the rail

**Files:** Modify `web/lib/nav.ts` (+ `nav.test.ts`), `web/components/shell/TabBar.tsx` (+ its test), `Rail.tsx` (+
`Rail.test.tsx`); any test that queries the navigation by the name "Sections" or "Primary"
(`grep -rn "Sections\"\|\"Primary\"\|name: \"Sections\|name: \"Primary" web --include=*.test.tsx`).

- [x] **Step 1: Failing tests.** `nav.test.ts`: `activeKey("/positions/BAC/2026-12-18_P42") === "portfolio"` and
  `phoneActiveKey` for the same path is `"portfolio"`; the "five phone tabs" test unchanged. `TabBar.test.tsx`: with the
  pending query answering 2 approvals, `getByRole("link", { name: "Trades, 2 waiting" })`; with 0, the name is
  "Trades"; each tab label has class `text-xs`; `getByRole("navigation", { name: "Main" })`. `Rail.test.tsx`:
  `getByRole("link", { name: "IBKR Income" })` has `href="/"`; `getByRole("navigation", { name: "Main" })`.
- [x] **Step 2: Run them:** `cd <W>/web && npx vitest run lib/nav.test.ts components/shell` fails on exactly the new
  assertions.
- [x] **Step 3: Implement.** `NAV`'s portfolio entry `match: ["/portfolio", "/positions"]` (`lib/nav.ts`). `TabBar`
  imports `usePendingCount()` from `Rail.tsx` (exported there) and renders the rail's badge on Trades with
  `aria-label={\`${item.label}, ${badge} waiting\`}` (the rail's pattern: the label at `Rail.tsx:56`, the badge at `:64-68`); `text-[11px]` (`:24`)
  becomes `text-xs`; `aria-label="Primary"` (`:12`) becomes `"Main"`. `Rail.tsx`: `aria-label="Sections"` (`:30`)
  becomes `"Main"`; the wordmark `div` (`:31`) becomes a `next/link` `Link href="/"` with the same classes.
- [x] **Step 4: Gate.** `npx vitest run lib components/shell` green; full web gate green.
- [x] **Step 5: Commit** `feat(web): positions belong to Portfolio; the Trades tab counts what waits; the wordmark goes home`
  with the Progress log row (and the A0 and Section A entry rows).

### Task 2: The skip link

**Files:** Create `web/components/shell/SkipLink.tsx` (+ `SkipLink.test.tsx`); modify `web/app/layout.tsx`;
`web/app/titles.test.ts` (mock the new import if its import fails, as `:8-11` mock the shell).

- [x] **Step 1: Failing test.** `SkipLink.test.tsx`: `getByRole("link", { name: "Skip to content" })` has
  `href="#main"` and class `sr-only` and `focus:not-sr-only`; it is the first element `render` produces.
- [x] **Step 2:** `npx vitest run components/shell/SkipLink.test.tsx` fails (module missing).
- [x] **Step 3: Implement.** `SkipLink()` returns that link. In `layout.tsx` render `<SkipLink />` first inside
  `Providers`, and give `<main>` `id="main"` and `tabIndex={-1}` (it has no id today).
- [x] **Step 4: Gate.** `npx vitest run components/shell app` green; full web gate green.
- [x] **Step 5: Commit** `feat(web): a skip link to the page's content`.

### Task 3: Refresh has one meaning

**Files:** Modify `web/components/shell/RefreshButton.tsx` (+ test), `web/components/portfolio/RefreshControl.tsx` (+
test); every test that finds the broker refresh by its old name
(`grep -rn "Refresh the account\|Refresh this position\|name: \"Refresh\"" web --include=*.test.tsx`).

- [x] **Step 1: Failing tests.** `RefreshButton.test.tsx`: `scope="broker"` renders `getByRole("button", { name:
  "Update from IBKR" })` (visible text, no `title`), still sends the `refresh` command through `useBrokerRefresh` and
  still shows its problem sentence; `scope="page"` renders a button whose accessible name is its `label`, with no
  `title` attribute, and a label element that is `sr-only` until focus (`group-focus-visible:not-sr-only` or
  equivalent). `RefreshControl`'s test: the button reads "Update from IBKR".
- [x] **Step 2:** the two test files fail on the new assertions.
- [x] **Step 3: Implement** (ruling R29). `BrokerRefresh` renders the secondary `Button` ("Update from IBKR",
  "Updating" while in flight, `aria-busy`), keeping `problem(...)` beside it; `PageRefresh` keeps the icon, drops
  `title={label}` (`:63`) and shows the label while focused. `BrokerRefresh`'s `title` (`:47`) goes with the icon.
  `RefreshControl.tsx:52-55` reads "Update from IBKR". Update the tests that found the old names.
- [x] **Step 4: Gate.** `npx vitest run components/shell components/portfolio features/home features/position` green;
  full web gate; G2 unchanged.
- [x] **Step 5: Commit** `feat(web): the icon reloads the page; asking IBKR is a labelled button`.

### Task 4: Search pages and the Manual order button

**Files:** Modify `web/features/search/pages.ts` (+ `pages.test.ts`), `web/features/trades/TradesPage.tsx` (+ test).

- [x] **Step 1: Failing tests.** `pages.test.ts`: `matchPages("manual")` includes `/trades/manual`; `matchPages("proposals")`
  includes `/trades?view=proposals`; `matchPages("ledger trades")` includes `/ledger/trades`; `matchPages("envelope")`
  includes `/portfolio#envelope-title`; the route list (`:29`) gains `/trades/manual` and `/ledger/trades` and the check
  splits each href on `?` and `#` (`p.href.split(/[?#]/)[0]`); "Activity, System" is now "Activity, Sizing and scores".
  `TradesPage.test.tsx`: the Manual order control is a link to `/trades/manual` with the secondary pill classes.
- [x] **Step 2:** both fail on the new assertions.
- [x] **Step 3: Implement.** Add four `PAGES` entries: `{ label: "Manual order", href: "/trades/manual", hint: "Buy or
  sell shares by hand", words: ["buy", "sell", "shares", "discretionary"] }`, `{ label: "Trades, Proposals", href:
  "/trades?view=proposals", hint: "What waits on you", words: ["approve", "waiting"] }`, `{ label: "Ledger trades",
  href: "/ledger/trades", hint: "Every trade IBKR reports", words: ["broker", "all trades"] }`, `{ label: "Risk
  envelope", href: "/portfolio#envelope-title", hint: "How much a market fall could cost", words: ["envelope", "s10",
  "risk", "limits"] }` (the anchor is `EnvelopeCard.tsx:189`, and `:227` in its other state); rename "Activity, System" to "Activity, Sizing and
  scores"; Research's hint "Top opportunities, names you follow, sectors". `TradesPage.tsx:66-71`: the muted Link
  becomes a Link styled as the secondary pill (the `NewsTickerPage.tsx` LINK pill classes are the model), same href.
- [x] **Step 4: Gate.** `npx vitest run features/search features/trades components/search` green; full web gate.
- [x] **Step 5: Commit** `feat(web): search finds Manual order, Proposals, Ledger trades and the risk envelope`.

### Task 5: Two names, scope lines, one spelling, the All line

**Files:** Modify `web/features/activity/views.ts`, `web/components/home/WatchlistTable.tsx`,
`web/features/research/ResearchPage.tsx` (its doc comment), `web/features/home/HomePage.tsx`,
`web/features/trades/HistoryView.tsx`, `web/features/activity/FillsView.tsx`, `web/components/pnl/EquityChart.tsx`,
`CampaignRow.tsx`, `SummaryPanel.tsx`; their tests (`ActivityPage.test.tsx:91`, `ResearchPage.test.tsx:37-50`,
`WatchlistTable.test.tsx:24,160-177`, the HomePage, HistoryView, FillsView, EquityChart and SummaryPanel tests).

- [x] **Step 1: Failing tests.** Activity's views read "Sizing and scores"; Research's h2 is "Names you follow"; the
  watchlist's empty and failed sentences are "You follow no names yet. Add a ticker above to start tracking it here." and
  "Names you follow could not be loaded right now."; Home under a strategy other than All shows the muted line
  "Account-wide cards are under All." and under All does not; History opens with "What the system proposed, sent and
  traded, one day at a time. IBKR's own record is under Activity, Ledger."; Fills and orders opens with one scope
  sentence written after reading what `FillsView` lists (proposed: "Orders the system's books sent, with their fills
  and IBKR's executions."; correct it to the code and record a ruling if it is not true); the equity chart's series
  reads "Cumulative realised P&L"; the legs headers read "Realised", "Unrealised"; the summary tile reads "Unrealised
  total" (ruling R13).
- [x] **Step 2:** the listed tests fail on the new strings.
- [x] **Step 3: Implement** each string at its site (`views.ts:10`; `WatchlistTable.tsx:35,68,72,91-93`, and its loading label at `:70` becomes "Loading names you follow";
  `HomePage.tsx:55-60` gains the line in the non-All branch; `EquityChart.tsx:57`; `CampaignRow.tsx:11-12`;
  `SummaryPanel.tsx:102`). `features/activity/fills.ts:27` and `ExecutionsList.tsx:15` say "System" for the system
  book, a different thing: unchanged.
- [x] **Step 4: Gate.** `npx vitest run features components` green; full web gate.
- [x] **Step 5: Commit** `feat(web): two names for two things, scope lines, one spelling of realised`.

### Task 6: More, the target link, the wrong sentence, docs

**Files:** Modify `web/app/more/page.tsx` (+ `page.test.tsx`), `web/features/home/PayCard.tsx` (+ `PayCard.test.tsx:64`),
`web/features/explain/ExplainPage.tsx` (+ `ExplainPage.test.tsx:54`), `web/features/portfolio/AccountDonut.tsx` (+
`SummaryCard.test.tsx:48,51`), `web/DESIGN.md`, `web/CLAUDE.md` (the More list at `:146-154`), `STATUS.md`; this plan.

- [x] **Step 1: Failing tests.** More: six groups with headings "Look things up" (Search, Research, Universe, News),
  "Records" (Ledger, Import a statement), "Learn" (How it works, What Claude knows), "Bot" (the bot card), "Settings"
  (Theme, Income target), "System" (status, Credits), in that order; no "Value book" row; Research's sub-line "Value
  book candidates, names you follow and sectors" (R23). PayCard: "Set a target in More" has `href="/more#target-title"`.
  ExplainPage: the `PARTS` sentence reads "...Claude's verdict decides Ready, Watch, Wait or No, and it picks one of
  five fair-value scenarios Python built from the company's filings, or none of them." and no part says "one and a
  half times". Portfolio's donut and summary read "Cash set aside for puts" (not "Buying power used").
- [x] **Step 2:** those tests fail.
- [x] **Step 3: Implement.** `app/more/page.tsx` (`LINKS :12-23`): regroup, drop the Value book row (`:17`), keep the
  Search row first. `PayCard.tsx:196` href. `ExplainPage.tsx:30` sentence (read the whole `PARTS` entry first; keep the
  rest of the card). `AccountDonut.tsx:118,132`. (`WorthBlock.tsx:78` also mentions the 1.5x cap: out of this spec's
  scope; record it for the operator.)
- [x] **Step 4: Docs.** `web/DESIGN.md` (amend mode): Layout (`:302-311`, Home's phone order now includes the market
  comparison and risk cards between the hero and pay, fixing the stale order); Components, a "Links" rule (inline text
  links always underlined, offset 2px, ink; a row link ends in a chevron); Rail and tab bar (`:456-461`: the tab bar's
  count, 12px labels, "Main", the wordmark link, the skip link); More (`:463`); Refresh (the two meanings split); a
  Decision Log entry. `web/CLAUDE.md` More list (`:146-154`). `STATUS.md`: a "Built (web wayfinding, Section A)" line.
- [x] **Step 5: Gate.** Full web gate; G1, G2, G3, G5 (Section A folders), G7.
- [x] **Step 6: Commit** `feat(web): More opens on navigation; How it works no longer states a removed cap` (+ the
  Section A exit row).

---

## Section B: Trail and top bar (Tasks 7-11) · model: sonnet (effort high)

**Reads:** this section and `P1`-`P3`; `web/app/layout.tsx`; `web/app/providers.tsx`; `web/lib/search.ts`;
`web/components/shell/{BotCard,BotSheet,HaltedBanner}.tsx`; `web/components/search/CommandPalette.tsx` (lines 120-175);
the seven back links: `web/components/options/ApprovalDetail.tsx:30-56,98`, `web/app/trades/[approvalId]/page.tsx`,
`web/app/trades/manual/page.tsx`, `web/components/ledger/BackToLedger.tsx` and its users
(`grep -rn "BackToLedger" web --include=*.tsx`), `web/features/position/PositionPage.tsx:25-32,134-149,172-182`,
`web/features/stock/StockPage.tsx:36-46,103-116`, `web/features/universe/UniversePage.tsx:65-71`,
`web/features/news/NewsTickerPage.tsx:23-29`, `web/features/claude-context/ClaudeContextPage.tsx:23-29`,
`web/features/explain/ExplainPage.tsx:93-100`.

**Spec for da-vinci (Tasks 9-11):** the BackLink is a chevron then "Back to <place>", `text-content`, 13px/600, 44px on
a phone, underline on hover; from 768px the breadcrumb sits beside it, muted chevrons, earlier crumbs underlined
links, the current page semibold ink, an ellipsis for more than four. The phone top bar: 48px, white (`bg-surface`),
hairline below, safe-area top inset; left the wordmark (a link home); right a 44px search icon button
(`aria-label="Search"`) and the bot chip ("Running · paper" neutral; "Wheel halted" the flag word); `HaltedBanner`
directly under it, its "Bot controls" now a button. No page title in the bar. `PageHeader`: back slot, 24px/800 h1, one
muted dek, actions right; Home keeps its hero.

**Entry checks:**

- [x] **B1.** Section A's six commits are on the branch (`git log --oneline main..HEAD`); `git status --short` empty;
  web gate green (record the count); G1, G2, G7.
- [x] **B2.** `git apply --check` of `<S>/ww/P1.out`, `P3.out` and `P2.out` each print nothing.
- [x] **B3.** `ls <W>/web/lib/where.ts <W>/web/components/nav` both fail (not there yet).

**Section exit:** five task commits after Section A; web gate green; G1, G2, G3, G4 (green; record the rows), G5
(`web/lib web/components/nav web/components/shell web/components/ui web/components/options web/components/ledger
web/features/position web/features/stock web/features/universe web/features/news web/features/claude-context
web/features/explain web/app`), G7, G8; `git status --short` clean.

### Task 7: The trail's words, the trail, useUrlState (P1, P3)

**Files:** Create (patches) `web/lib/where.ts`, `where.test.ts`, `trail.ts`, `trail.test.ts`, `useUrlState.ts`,
`useUrlState.test.tsx`; this plan.

**What it does:** the pure trail (four rules, cap 12, hostile entries dropped), the words for every route (spec 6.1,
6.7), and the address-state hook of spec 6.11. Nothing is mounted yet.

- [x] **Step 1: Check and apply `P1`, then `P3`.** `git status --short` shows `?? web/lib/trail.test.ts`,
  `?? web/lib/trail.ts`, `?? web/lib/useUrlState.test.tsx`, `?? web/lib/useUrlState.ts`, `?? web/lib/where.test.ts`,
  `?? web/lib/where.ts`.
- [x] **Step 2: Red check.** `mv <W>/web/lib/where.ts <W>/web/lib/trail.ts <W>/web/lib/useUrlState.ts <S>/ww/red/`, then
  `cd <W>/web && npx vitest run lib/where.test.ts lib/trail.test.ts lib/useUrlState.test.tsx` reports `3 failed (3)`
  test files and no tests; move the three files back.
- [x] **Step 3: Gate.** The three files: 70 passed. Full vitest = Section A's count + 3 files, + 70 tests; tsc, lint
  clean.
- [x] **Step 4: Commit** `feat(web): the trail's words and rules, and state that lives in the address` (+ the Section B
  entry row).

### Task 8: The trail provider, BackLink, Breadcrumb (P2)

**Files:** Create (patch) `web/components/nav/NavTrail.tsx`, `BackLink.tsx`, `Breadcrumb.tsx`, `click.ts`,
`BackLink.test.tsx`; modify `web/app/layout.tsx` (mount `NavTrailProvider`); `web/app/titles.test.ts` if its import
fails.

- [x] **Step 1: Check and apply `P2`.** `git status --short` shows `?? web/components/nav/`.
- [x] **Step 2: Red check.** Move `NavTrail.tsx BackLink.tsx Breadcrumb.tsx click.ts` to `<S>/ww/red/`;
  `npx vitest run components/nav/BackLink.test.tsx` reports `1 failed (1)`, no tests; move them back.
- [x] **Step 3: Mount it.** In `web/app/layout.tsx`, wrap the shell (the `flex h-dvh` div and the palette) in
  `<NavTrailProvider>` inside `Providers`. Nothing else changes. If `app/titles.test.ts` fails on the import, add
  `vi.mock("@/components/nav/NavTrail", () => ({ NavTrailProvider: ({ children }) => children }))` beside `:8-11`.
- [x] **Step 4: Gate.** `npx vitest run components/nav app`: BackLink 10 passed; full vitest = Task 7's + 1 file, + 10
  tests; tsc, lint clean; G7.
- [x] **Step 5: Commit** `feat(web): a trail of the pages this tab visited, read by Back and the breadcrumb`.

### Task 9: The seven back links become PageTrail

**Files:** Modify `web/components/options/ApprovalDetail.tsx` (not protected), `web/app/trades/[approvalId]/page.tsx`,
`web/app/trades/manual/page.tsx`, `web/features/position/PositionPage.tsx`, `web/features/stock/StockPage.tsx`,
`web/features/universe/UniversePage.tsx`, `web/features/news/NewsTickerPage.tsx`,
`web/features/claude-context/ClaudeContextPage.tsx`, `web/features/explain/ExplainPage.tsx`, the ledger pages that use
`BackToLedger`; delete `web/components/ledger/BackToLedger.tsx` and `BackToLedger.test.tsx` once no user remains;
their tests.

**Interfaces:** Consumes `PageTrail`, `useCrumb` (P2), `fallbackFor` (P1).

- [x] **Step 1: Failing tests** (one per page, in each page's own test file; mock `next/navigation` as
  `web/lib/useViewParam.test.tsx:4-9` does and wrap in `NavTrailProvider`): with an empty trail each page's back link reads the
  6.1 fallback: Proposal and Manual order "Back to Trades", Position "Back to Portfolio" (it said "Home"), Stock and
  Universe "Back to Research", News ticker "Back to News", What Claude knows and How it works "Back to More" (How it
  works had none), a ledger page "Back to Activity, Ledger". With `sessionStorage.trail` seeded
  `[{ href: "/", label: "Home" }]` and the pathname `/trades/7`, the Proposal page's link reads "Back to Home"
  (decision 4). The Proposal page names its entry: after its data loads, `sessionStorage.trail`'s top label is
  `"<UNDERLYING> proposal"`; the Position page's is `positionTitle(d)`.
- [x] **Step 2:** the page tests fail on the new names.
- [x] **Step 3: Implement.** Replace each bespoke link with `<PageTrail />` at the same place. `ApprovalDetail.tsx`:
  remove `BackLink`, `BackFromParams` and `BackToTrades` (`:34-56`) and their uses (`:98`, the two app pages); call
  `useCrumb(\`${a.underlying} proposal\`)` in `ApprovalDetailCard`. `PositionPage.tsx`: remove `BackLink` (`:25-32`);
  `useCrumb(d ? positionTitle(d) : null)`. `ExplainPage.tsx`: `<PageTrail />` above the header (`:93-100`). Leave
  `tradesReturnQuery`, `viewReturnQuery` and `detailHref` (`features/trades/useTradesView.ts:76-105`) in place: Task 17
  decides their removal after walk W1.
- [x] **Step 4: Gate.** `npx vitest run components features app` green; full web gate; G1 (ApprovalDetail is not
  protected; `DecideControls.tsx` untouched).
- [x] **Step 5: Commit** `feat(web): every nested page's Back retraces the path`.

### Task 10: The phone top bar, one bot sheet, the halted banner

**Files:** Create `web/lib/bot.ts`, `web/components/shell/BotSheetHost.tsx`, `TopBar.tsx` (+ tests); modify
`web/components/shell/BotCard.tsx`, `HaltedBanner.tsx`, `web/app/layout.tsx`, `web/features/search/pages.ts` (+ test),
`web/components/search/CommandPalette.tsx` (+ test).

**Interfaces:** Produces `OPEN_BOT_EVENT = "ibkr:open-bot"` and `openBotSheet(): void` in `web/lib/bot.ts` (the
`lib/search.ts` pattern); `BotSheetHost()` (listens for the event, reads the same `useControls()` the banner and the
card use, renders the one `BotSheet`); `TopBar()`. `PageHit` gains `action?: "bot"` (no route; `href` stays required:
use `"#bot"`, which `pages.test` skips for action entries).

- [x] **Step 1: Failing tests.** `TopBar.test.tsx`: a `banner`-free `header` with class `md:hidden`; the wordmark link
  `href="/"`; `getByRole("button", { name: "Search" })` dispatches `ibkr:open-search`; the chip reads "Running ·
  paper" when not halted and "Wheel halted" (a flag `StatusWord`) when halted; clicking it dispatches `ibkr:open-bot`.
  `BotSheetHost.test.tsx`: the sheet is closed, `openBotSheet()` opens "Bot controls", closing works.
  `HaltedBanner.test.tsx`: halted, the words end "Open Bot controls to resume." where "Bot controls" is a button that
  calls `openBotSheet()`. `BotCard.test.tsx`: its open control calls `openBotSheet()` and it renders no `BotSheet`.
  `pages.test.ts`: `matchPages("halt")` includes the Bot controls entry; `CommandPalette.test.tsx`: choosing it closes
  the palette and dispatches `ibkr:open-bot`.
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement** (ruling R30). In `layout.tsx` the content column becomes `<TopBar/>`, `<HaltedBanner/>`,
  `<main ...>`; `<BotSheetHost/>` mounts once beside `<CommandPalette/>`. `HaltControl`, `AutonomyControl`,
  `RollModeControl` and `BotSheet`'s content are untouched.
- [x] **Step 4: Gate.** `npx vitest run components/shell components/search features/search app` green; full web gate;
  G1, G7, G8.
- [x] **Step 5: Commit** `feat(web): a phone top bar with search and the bot's state; the halted banner opens the controls`.

### Task 11: PageHeader, and Section B's docs

**Files:** Create `web/components/ui/PageHeader.tsx` (+ test); modify the headers of Trades, Portfolio, Activity,
Research, News and the nested pages (lowest priority: the operator may skip this part, recorded "skipped" in the row);
`web/DESIGN.md`, `web/CLAUDE.md`, `ARCHITECTURE.md` (the web section's shell and lib entries), `STATUS.md`; this plan.

- [x] **Step 1: Failing test.** `PageHeader({ back?, title, dek?, actions? })` renders the back slot first, an `h1`
  with the title, the dek muted, the actions after the title in DOM order.
- [x] **Step 2: Implement and adopt** page by page; each page's existing heading tests stay green.
- [x] **Step 3: Docs.** `web/DESIGN.md` (amend mode): Layout (the phone top bar; "no header on a phone" no longer
  holds, `:302-311`), Components (`NavTrail`, `BackLink`, `Breadcrumb`, `PageTrail`, `TopBar`, `BotSheetHost`,
  `useUrlState`, `PageHeader`), a new **Navigation** section (the trail's four rules, the fallback table of spec 6.1,
  the URL-state rule of 6.11), Rail and tab bar (`:456-461`), the Trades rule at `:906-911` (Back remembers: the trail
  replaces the hand-carried query; from Home it returns Home), a Decision Log entry. `web/CLAUDE.md`: layout entries for
  `components/nav/`, the shell pieces, `lib/where.ts`, `lib/trail.ts`, `lib/useUrlState.ts`, `lib/bot.ts` (near
  `:251-266` and `:1008-1024`); correct the stale `FactCard` mentions (`:451`, `:459`) and the command-site notes
  (`:725-726`, `:755-756`: add `features/trade/ManualOrder.tsx`, R28). `ARCHITECTURE.md`'s web layer entries for the
  same. `STATUS.md` Section B line.
- [x] **Step 4: Gate.** Full web gate; G1-G5, G7, G8.
- [x] **Step 5: Commit** `feat(web): one page header; docs for the trail and the top bar` (+ Section B exit row).

---

## Section C: Depth 3a, Trades, Position, Proposal, Stock (Tasks 12-17) · model: sonnet (effort high)

**Reads:** this section and `P4`; `web/features/home/TradeCard.tsx` (lines 50-110), `types.ts` (`DayTrade`),
`positions.ts` (lines 40-190), `PositionRowItem.tsx`; `web/features/home/ProposalCard.tsx:70-85`;
`web/features/trades/HistoryView.tsx:60-140,220-290`; `web/components/options/ApprovalDetail.tsx`;
`web/features/position/{PositionPage,Headlines}.tsx`; `web/features/stock/StockPage.tsx`;
`web/features/stock-value/ValueBlock.tsx:30-70,125-160`; `src/reporting/day.py:705-800` (the trade keys).

**Spec for da-vinci (Tasks 13-16):** links are underlined ink (`TEXT_LINK`); a Traded card gains one link row under its
stub (Proposal · Position · SYM, 13px, wrapping); `NameLinks` is a row of secondary pills under a page's title
(wrapping on a phone, the current page plain muted text); "Your SYM" is one `Card` titled "Your SYM" holding the
position rows exactly as Home shows them, then "Recent proposals" with one muted line "The last two weeks or so", each
a row link; empty: "You hold no SYM and nothing is proposed."; a failed read is a sentence, never "none".

**Entry checks:**

- [x] **C1.** Sections A and B are on the branch; `git status --short` empty; web gate green; G1, G2, G7, G8.
- [x] **C2.** `git apply --check <S>/ww/P4.out` prints nothing.

**Section exit:** six task commits after Section B; web gate green; G1-G5 (`web/components/nav web/features/home
web/features/trades web/components/options web/features/position web/features/stock web/features/stock-value`), G7,
G8; walk W1 recorded at both widths; `git status --short` clean.

### Task 12: The link pieces and NameLinks (P4)

**Files:** Create (patch) `web/components/nav/links.tsx`, `links.test.tsx`, `NameLinks.tsx`, `NameLinks.test.tsx`,
`web/lib/test-nesting.ts`.

- [x] **Step 1: Check and apply `P4`.** `git status --short` shows the five new files.
- [x] **Step 2: Red check.** Move `links.tsx NameLinks.tsx` and `web/lib/test-nesting.ts` to `<S>/ww/red/`;
  `npx vitest run components/nav/links.test.tsx components/nav/NameLinks.test.tsx` reports `2 failed (2)`, no tests;
  move them back.
- [x] **Step 3: Gate.** The two files: 13 passed; full vitest + 2 files, + 13 tests; tsc, lint clean.
- [x] **Step 4: Commit** `feat(web): link pieces for names, contracts, proposals and days, and the NameLinks bar` (+
  Section C entry row).

### Task 13: The Traded, sent and proposal cards

**Files:** Modify `web/features/home/TradeCard.tsx` (+ test), `web/features/trades/HistoryView.tsx` (+ test),
`web/features/home/ProposalCard.tsx` (+ test), `web/features/position/PositionPage.tsx` (its two `TradeCard`s, `:197`,
`:208`).

**Interfaces:** `TradeCard` gains `here?: "position"`; a pure `tradeLinks(trade: DayTrade): { proposal: number | null;
position: string | null }` in `features/home/tradeLinks.ts` (+ test): the position href is `contractHref(...)` for a
`csp` or `cc` with `right`, `strike` and `expiry`; `/positions/<SYM>/spread-<id>` for a `spread`, the id parsed from
`key` (`spread:<id>:<action>`, `src/reporting/day.py:711,744`); `tickerHref(sym, "value")` for a `value` trade; null
otherwise.

- [x] **Step 1: Failing tests.** `tradeLinks.test.ts`: the four cases and a `spread` key that does not parse (null).
  `TradeCard.test.tsx`: links "Proposal" (`/trades/<id>`), "Position" and the symbol (`/stock/SYM`); no "Proposal"
  when `approval_id` is null; no "Position" when `here="position"`; "Details" is gone; `expectNoNestedInteractive`
  passes. `HistoryView.test.tsx`: a sent card shows the symbol link beside "Details"; a working-order row and a
  Not-traded row (whole-row links, `HistoryView.tsx:131,227`) contain no other link (`expectNoNestedInteractive`).
  `ProposalCard.test.tsx`: the symbol link beside "Details"; `DecideControls` renders unchanged.
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement.** `TradeCard.tsx:95-105`: the "Details" link becomes a link row (ProposalLink with the
  existing `detailHref` query, the Position link, TickerLink) under the stub. `HistoryView.tsx:94-100` and
  `ProposalCard.tsx:75-81` add a `TickerLink` beside their Details link, outside `DecideControls`. `PositionPage` passes
  `here="position"`.
- [x] **Step 4: Gate.** `npx vitest run features/home features/trades features/position components/options` green;
  full web gate; G1.
- [x] **Step 5: Commit** `feat(web): a traded card leads to its proposal, its position and its stock`.

### Task 14: The Proposal page

**Files:** Modify `web/components/options/ApprovalDetail.tsx` (+ `ApprovalDetail.test.tsx`),
`web/app/trades/[approvalId]/page.tsx` (+ test).

- [x] **Step 1: Failing tests.** Under the title, `getByRole("navigation", { name: "<SYM> pages" })`; with
  `order_id` set, its first pill is "Position" linking to `contractHref(underlying, expiry, right, strike)` (the
  `ApprovalDetail` type carries `underlying`, `right`, `strike`, `expiry`, `order_id`, `api-types.ts` `ApprovalDetail`);
  without an order, no Position pill; `DecideControls` is still rendered and byte-identical (G1). Not found: the page
  shows `PageTrail` and links "Trades, History" (`/trades?view=history`) and "Home" (ruling R18).
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement.** `NameLinks symbol={a.underlying} extra={orderId ? [{ label: "Position", href }] : []}`
  under the h1, beside (never inside) the decision card. An expiry of null means no Position pill.
- [x] **Step 4: Gate.** `npx vitest run components/options app` green; full web gate; G1.
- [x] **Step 5: Commit** `feat(web): a proposal leads to its name's pages and, once ordered, its position`.

### Task 15: The Position page

**Files:** Modify `web/features/position/PositionPage.tsx` (+ test), `Headlines.tsx` (+ test).

- [x] **Step 1: Failing tests.** Under the title, `NameLinks` for the underlying; `Headlines` has no "Ticker news"
  link (its News pill replaces it, `Headlines.tsx:32`); the wheel card (`:102-119`) has a link "All of <SYM>'s wheel"
  to `/portfolio?view=campaigns&symbol=<SYM>`; the not-found state (`:134-149`) shows `PageTrail` and `NameLinks` for the
  route's underlying; `expectNoNestedInteractive` passes on the page.
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement.** The underlying comes from the route (`decodeSegment`) so the not-found state has it.
- [x] **Step 4: Gate.** `npx vitest run features/position app/positions` green; full web gate.
- [x] **Step 5: Commit** `feat(web): a position leads to every page about its name, even when it is not found`.

### Task 16: The Stock page and the "Your SYM" card

**Files:** Create `web/features/stock/YourName.tsx` (+ test); modify `web/features/stock/StockPage.tsx` (+ test),
`web/features/stock-value/ValueBlock.tsx` (+ test).

**Interfaces:** `YourName({ symbol })` reads `["portfolio","positions"]` (`/portfolio/positions`, 60 s),
`["value","positions","open"]` (`/value/positions?status=open`), and `["options","approvals","symbol",SYM]`
(`/options/approvals?symbol=SYM&status=all&limit=5`; the route accepts `symbol`, `status=all`, `limit`,
`src/api/routers/options.py:388-408`). Rows: `buildPositionRows(groups for SYM, [], today)` plus
`buildValueRows(value positions for SYM)` (`features/home/positions.ts:85,167`), each a `PositionRowItem`; proposals
newest first, each a row link to `/trades/<id>` worded with the proposal's title.

- [x] **Step 1: Failing tests.** `YourName.test.tsx` (with `renderWithQuery`): positions and proposals listed; nothing
  held and nothing proposed: "You hold no BAC and nothing is proposed." (with the Value file link when the value read
  has a file); a failed positions read: "Your BAC positions could not be loaded right now." and never "You hold no";
  a failed proposals read likewise; `expectNoNestedInteractive`. `StockPage.test.tsx`: `NameLinks` with `current="stock"`;
  the DOM order chart, Your BAC, the rest; the not-found state (`:103-116`) shows `PageTrail`, `NameLinks` and links to
  Universe and Research (R24). `ValueBlock.test.tsx`: a list's name (`:39`) links to `/research?list=<list_name>`.
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement** (ruling R19): one placed grid of four items in DOM order; Your SYM
  `lg:col-start-2 lg:row-start-1`.
- [x] **Step 4: Gate.** `npx vitest run features/stock features/stock-value` green; full web gate; G4 green.
- [x] **Step 5: Commit** `feat(web): the stock page shows your positions and proposals in the name`.

### Task 17: Walk W1, Trades' query, Section C's docs

**Files:** possibly `web/features/trades/useTradesView.ts` (+ test) and its users; `web/DESIGN.md`, `web/CLAUDE.md`,
`ARCHITECTURE.md`, `STATUS.md`; this plan.

- [ ] **Step 1: Walk W1 in a browser** (deferred to Task 39, see the Task 17 row) at 1440px and at 390px, from a G4 scratch build served with
  `cd <S>/ww/build/web && npx next start -p 3102` (it proxies `/api` to the running API, read-only; **press no control
  that sends a command**: Approve, Reject, Halt, autonomy, roll mode, Analyse, Update from IBKR, Add). Trades, History
  on the latest day with a traded put (8 December 2026 if it has one; record the day used): its card, Position, Stock
  (the pill), the put in "Your SYM", then Back, Back: Trades on that day, not today. Record each step's BackLink words
  and, at 1440, the breadcrumb. Stop the server and remove the build.
- [x] **Step 2: Trades' hand-carried query.** Only if W1 restored the day at both widths through Back: remove
  `tradesReturnQuery`, `viewReturnQuery` and the `query` argument of `detailHref` (`useTradesView.ts:76-105`) and their
  uses (`ProposalCard`, `HistoryView`, `ProposalsView:34`, `TradeCard`), with their tests
  (`useTradesView.test.tsx:99-121`). Otherwise keep them and record why.
- [x] **Step 3: Docs.** `web/DESIGN.md` Components (`TickerLink`, `ContractLink`, `ProposalLink`, `DayLink`,
  `NameLinks`, the "Your SYM" card; the four rules R1-R4 in Navigation), Surfaces (Position, Stock, Trades' proposal
  page), Decision Log; `web/CLAUDE.md` the invariant "a name, contract, proposal or day that has a page is a link; a row
  that is a link holds none", `features/stock/YourName.tsx`; `ARCHITECTURE.md` web entries; `STATUS.md`.
- [x] **Step 4: Gate.** Full web gate; G1-G5, G7, G8.
- [x] **Step 5: Commit** `feat(web): the owner's walk retraces; docs for depth` (+ Section C exit row with W1's
  result).

---

## Section D: Depth 3b, Home, Portfolio, Research (Tasks 18-21) · model: sonnet (effort high)

**Reads:** this section; `web/features/research/TopOpportunities.tsx`, `OpportunityCard.tsx`;
`web/features/portfolio/{PositionsView,CampaignsView,CalendarView}.tsx`; `web/components/value/ValueCard.tsx:70-135`;
`web/components/home/SectorCard.tsx:55-70`.

**Spec for da-vinci:** a symbol in a card title is a `TickerLink` in the title's own type, underlined; a name card's
header gains a quiet "The wheel" link when the name has a campaign; a campaign leg and a calendar contract read as
underlined links inside their rows (the rows are not links).

**Entry checks:** D1 Sections A-C on the branch, clean, web gate green, G1, G2, G7, G8.

**Section exit:** four task commits after Section C; web gate green; G1-G5 (`web/features/research
web/features/portfolio web/components/value web/components/home web/features/stock-value`), G7, G8; W2 recorded.

### Task 18: list, q, symbol and status in the address

**Files:** Modify `TopOpportunities.tsx` (`:25`), `PositionsView.tsx` (`:138`), `CampaignsView.tsx` (`:108-109`) and
their tests.

- [x] **Step 1: Failing tests** (mock `next/navigation` as `useUrlState.test.tsx` does): Research seeded with
  `?list=quality_growth` shows Quality growth and fetches `/value/top?list=quality_growth`; choosing a list calls
  `router.replace` with `?list=...`. Portfolio seeded `?q=bac` fills the search with "BAC" and narrows to it; typing a
  plausible symbol writes `?q=`; typing "nvda put" narrows locally and removes `q` from the address. Campaigns seeded
  `?view=campaigns&symbol=BAC&status=open` sends `?status=open&symbol=BAC` to the API; the symbol field shows "BAC".
- [x] **Step 2:** those fail.
- [x] **Step 3: Implement** with `useUrlState("list", ["deep_value","quality_growth"], "deep_value")`,
  `useUrlState("symbol", SYMBOL, "")`, `useUrlState("status", ["all","open","closed"], "all")`. Portfolio's search keeps
  its typed text local, seeded from `useUrlState("q", SYMBOL, "")`, and writes the address only when the trimmed,
  upper-cased text is a plausible symbol or empty (multi-word search stays possible).
- [x] **Step 4: Gate.** `npx vitest run features/research features/portfolio` green; full web gate.
- [x] **Step 5: Commit** `feat(web): Research's list and Portfolio's filters live in the address` (+ Section D entry).

### Task 19: Home's value and sector cards

**Files:** Modify `web/components/value/ValueCard.tsx` (`:79`, `:128`), `web/components/home/SectorCard.tsx` (`:65`) and
tests.

- [x] **Step 1: Failing tests.** The value card's symbol is a link to `/stock/SYM#value-block-SYM`; the funding sentence's
  symbol likewise; a sector card's member symbol links to `/stock/SYM`; `expectNoNestedInteractive` on both cards.
- [x] **Step 2:** fail. **Step 3:** `TickerLink to="value"` and `TickerLink`. **Step 4:** `npx vitest run components/value
  components/home` and the full web gate. **Step 5: Commit** `feat(web): Home's value and sector names are links`.

### Task 20: Portfolio's name cards, campaigns and calendar

**Files:** Modify `PositionsView.tsx` (`NameCardView`, from `:75`), `CampaignsView.tsx` (`Thread :48-100`, `Leg
:27-46`), `CalendarView.tsx` (`Entry`, from `:28`) and tests.

- [x] **Step 1: Failing tests.** A name card's title is a `TickerLink`; when `/portfolio/campaigns?status=open` lists the
  name, the header has "The wheel" linking to `/portfolio?view=campaigns&symbol=SYM`; a campaign card's title is a
  `TickerLink`; a known leg with `right`, `strike` and `expiry` is a `ContractLink` (ruling R4), an unknown leg stays
  "Leg unavailable" with no link; a calendar entry's title is a `ContractLink` built from `e.underlying`, `day.expiry`,
  `e.right`, `e.strike` (`CalendarEntry`, `CalendarDay`, `api-types.ts:2140-2187`); `expectNoNestedInteractive` on each.
- [x] **Step 2:** fail. **Step 3:** implement; the name card's campaigns read is one `useQuery` over
  `/portfolio/campaigns?status=open` (key `["portfolio","campaigns","open",""]`, 30 s) in `PositionsView`.
- [x] **Step 4:** `npx vitest run features/portfolio` and the full web gate. **Step 5: Commit** `feat(web): Portfolio's names, legs and expiries link to their pages`.

### Task 21: Research, walk W2, Section D's docs

**Files:** Modify `web/features/research/OpportunityCard.tsx` (`:34`) and test; docs; this plan.

- [x] **Step 1:** failing test: the card's symbol links to `/stock/SYM#value-block-SYM`; "Stock page" and "Assessed
  puts" (`:79`, `:84`) stay. **Step 2:** fail. **Step 3:** `TickerLink to="value"`.
- [ ] **Step 4: Walk W2** (not run here; deferred to Task 39) at 1440 and 390 (G4 build, `next start -p 3102`, no command pressed): Research, choose Quality
  growth, a name, its value block, News (the pill), then Back twice (ruling R9): Research, still on Quality growth.
- [x] **Step 5: Docs.** `web/DESIGN.md` Surfaces (Research, Portfolio, Home), Decision Log; `STATUS.md`.
- [x] **Step 6: Gate and commit** `feat(web): value and growth names lead to their files; Back keeps the list` (+
  Section D exit row with W2).

---

## Section E: Depth 3c, News, Ledger, Activity, What Claude knows, palette (Tasks 22-26) · model: sonnet (effort high)

**Reads:** this section; `web/components/news/NewsFeed.tsx`; `web/features/news/NewsTickerPage.tsx`;
`web/features/activity/FillsView.tsx`; `web/components/ledger/{TickerView,TradesTable,TradePanel,TickerTable,
LedgerOverview}.tsx`; `web/components/options/OrdersTable.tsx`; `web/components/pnl/CampaignRow.tsx`;
`web/features/claude-context/{PlanCard,NamesCard}.tsx`; `web/components/search/CommandPalette.tsx`.

**Entry checks:** E1 Sections A-D on the branch, clean, web gate green, G1, G2, G7, G8.

**Section exit:** five task commits after Section D; web gate green; G1-G5 (`web/components/news web/features/news
web/features/activity web/components/ledger web/components/options web/components/pnl web/features/claude-context
web/components/search`), G7, G8; W3 and W4 recorded; the sweep table in Task 26's row.

### Task 22: News and Fills filters in the address

- [x] **Steps.** Failing tests then implementation: `NewsFeed.tsx:24-25` `group` and `symbol` through `useUrlState`
  (the 300 ms debounce, the 30-post limit and the 60 s poll unchanged; the field keeps typed text local and writes a
  plausible symbol); `FillsView.tsx:29-30` `list` (its values) and `days` (its allowed windows) through `useUrlState`.
  Gate `npx vitest run components/news features/activity` and the full web gate. Commit
  `feat(web): News and Fills filters live in the address` (+ Section E entry).

### Task 23: News ticker and Ledger pages

**Files:** `web/features/news/NewsTickerPage.tsx` (+ test), `web/components/ledger/TickerView.tsx`, `TradePanel.tsx`,
`TickerTable.tsx`, `LedgerOverview.tsx` (+ tests).

- [x] **Step 1: Failing tests.** The news ticker page shows `NameLinks current="news"` and no separate "Stock page"
  pill (`:37`); the ledger ticker page shows `NameLinks current="ledger"`; `TradePanel` (`:73-76`) shows
  `TickerLink to="ledger"` and a `ContractLink` (ruling R5); a ledger trades row (`TradesTable.tsx:35-44`) contains no
  link (`expectNoNestedInteractive`); the roll-up links (`TickerTable.tsx:66`, `LedgerOverview.tsx:162`) are underlined
  (`TickerLink to="ledger"`). Ruling R6: no feed-card change.
- [x] **Steps 2-5:** fail, implement, gate (`npx vitest run components/ledger features/news components/news` and full),
  commit `feat(web): the news and ledger pages of a name lead to its other pages`.

### Task 24: Activity orders and legs, What Claude knows

- [x] **Steps.** Failing tests then implementation: `OrdersTable.tsx:70` symbol a `TickerLink`, and an order with
  `approval_id` gets a `ProposalLink` in the same row (the `li` is not a link); `components/pnl/CampaignRow.tsx` (R4)
  the campaign's symbol a `TickerLink`; `PlanCard.tsx:26` and `NamesCard.tsx:51` symbols `TickerLink` (keep the h3
  around the link in PlanCard). `expectNoNestedInteractive` on each. Gate and commit
  `feat(web): orders, legs and Claude's plan name their stocks as links`.

### Task 25: The palette's name rows

**Files:** `web/components/search/CommandPalette.tsx` (`:140-150`, the ticker href at `:145`) and its test.

- [x] **Steps.** Failing test: a ticker hit "BAC" shows rows "BAC" (`/stock/BAC`), "BAC news" (`/news/BAC`), "BAC in the
  ledger" (`/ledger/ticker/BAC`) and, only when the cached `["portfolio","positions"]` data holds BAC, "Your BAC
  positions" (`/portfolio?q=BAC`); a cache that has not answered shows the row too (unknown is never none). Implement
  with `tickerHref` (P4). Gate and commit `feat(web): a name in search offers its news, ledger and positions`.

### Task 26: The grep sweep, walks W3 and W4, Section E's docs

- [x] **Step 1: Sweep.** From `<W>`:
  `grep -rnE '\{[A-Za-z_.?]*(underlying|symbol|ticker)\}' web/features web/components web/app --include='*.tsx' | grep -v "\.test\."`.
  Every hit is a link, an R1 or R4 exception, or a row added to a table in this task's Progress log row (file:line,
  class, reason). Fix any that should be a link, test first.
- [ ] **Step 2: Walks** at 1440 and 390 (G4 build, no command pressed). **W3** (ruling R10): Home, a waiting proposal's
  Details, the symbol, Ledger, a ledger trade's contract (in its panel), then Back four times: Home. **W4**: Activity,
  Ledger, a ticker, Stock, Your positions, then Back to the ticker.
- [x] **Step 3: Docs.** `web/DESIGN.md` Surfaces (News, Activity, What Claude knows), Decision Log; `STATUS.md`.
- [x] **Step 4: Gate and commit** `feat(web): no symbol left as plain text where it has a page` (+ Section E exit).

---

## Section F: Plain English (Tasks 27-32) · model: sonnet (effort high)

**Reads:** this section and `P5`; spec sections 8.1-8.6; `web/components/ui/Stub.tsx`;
`web/features/portfolio/EnvelopeCard.tsx:30-150`; `web/features/home/{MandateCard,ProtectionStrip}.tsx`, `scoreboard.ts`;
`src/storage/envelope_switches.py:360-390`; `src/reporting/scoreboard.py`; `web/features/explain/ExplainPage.tsx`.

**Spec for da-vinci:** a `Term` is its label with a dotted underline in `ink-muted`, a `button` that opens one sentence in
place beneath its line (no float, no shadow), ending "More on How it works"; a `Caption` is a muted 13px line under a
card title; an explained stub line's label gets the same dotted underline and nothing else; Home's two cards keep their
places and test ids; "Risk limits" and "Extra-risk features" are two cards in the strip's place; the Glossary card on
How it works lists each term (label, then "The system calls this <aka>." when there is one, then the sentence) with an
anchor per term.

**Entry checks:** F1 the branch clean, web gate green, G1, G2, G7, G8; F2 `git apply --check <S>/ww/P5.out` clean.

**Section exit:** six task commits; web gate green; G1-G5 (`web/features/explain web/components/ui web/features/home
web/features/portfolio web/features/claude-context web/components/universe web/features/stock-value
web/components/shell web/features/research`), G7, G8.

### Task 27: The glossary (P5), every source re-read

- [x] **Step 1: Check and apply `P5`.** `git status --short` shows the two new files.
- [x] **Step 2: Red check.** Move `web/features/explain/glossary.ts` to `<S>/ww/red/`; `npx vitest run
  features/explain/glossary.test.ts` reports `1 failed (1)`, no tests; move it back.
- [x] **Step 3: Re-read every entry's `source`** (40 entries; the spec's sources, re-pathed). Where the code says
  otherwise, correct `short` (and the test still passes: 30 words at most, no em dash, no banned word, no config
  number) and record each correction as a ruling. The one already made: R16 (`slow-loss-brake`). Re-read
  `assessed-stages` against `src/common/schemas.py:1098-1110` (the spec marks it "re-read before release").
- [x] **Step 4: Gate.** `glossary.test.ts` 43 passed (or more if entries change); full web gate.
- [x] **Step 5: Commit** `feat(web): one glossary, every sentence traced` (+ Section F entry).

### Task 28: Term, Caption and the stub cue

**Files:** Create `web/components/ui/Term.tsx`, `Caption.tsx` (+ tests); modify `Stub.tsx` (+ test),
`web/features/portfolio/EnvelopeCard.tsx` (its `Measure` hint uses `Caption`).

**Interfaces:** `Term({ slug, children? })` (label defaults to the entry's `label`); `Caption({ children, id? })`.

- [x] **Step 1: Failing tests.** `Term`: a `button` with `aria-expanded="false"` and `aria-controls` naming a hidden
  element holding the entry's `short` and a link "More on How it works" to `glossaryHref(slug)`; click, Enter and Space
  open it; Escape closes it and returns focus; an unknown slug throws in development (the glossary test also forbids
  it). `Caption`: a `p` with the muted 13px classes. `Stub`: an explained line's label has the dotted underline class;
  a plain line does not; the 24px minimum stays.
- [x] **Steps 2-5:** fail, implement, gate (`npx vitest run components/ui features/portfolio` and full), commit
  `feat(web): a Term opens its sentence in place; captions and the stub cue`.

### Task 29: Home's Against the market, Risk limits and Extra-risk features

**Files:** Modify `web/features/home/MandateCard.tsx`, `scoreboard.ts`, `ProtectionStrip.tsx` (+ tests).

- [x] **Step 1: Failing tests** (the spec 8.4 tables, word for word, with R17): the card is titled "Against the market"
  with the caption "Two promises, measured against a half S&P 500, half Nasdaq-100 mix since <start>: swing no more than
  it, and fall no further than it. The system calls this the mandate." (`<start>` from `ScoreboardOut.start`); the rows
  and state words of the 8.4 table ("Within limits", "Over the limit: swings more than the market", "Over the limit: has
  fallen further than the market", "Not measured yet", "Moves about 0.85% when the 50/50 mix moves 1% (last 60
  sessions)", "After the mix rose", "When it was flat", "After the mix fell"); `data-testid="mandate-state"` kept.
  Protections: a fixture of all eight names (`envelope enforce`, `slow breaker` as `on (15%)`, `stacking rule`, `group
  cap`, `repair proposals`, `hedge bridge`, `leveraged sleeve`, `LES`, as `src/storage/envelope_switches.py:362-385`
  names them) renders six under "Risk limits" and two under "Extra-risk features" with the 8.4 names and last lines; the
  slow brake reads "Active at 15% below its recent high" with 15 from the payload; an unknown name renders raw with "No
  plain-English description yet". No static string in the two files contains a digit from a config threshold
  (`beta_max`, `dd_multiple`, `dd_abs_tolerance_pts`, `leg_band_pct`, `leg_window_sessions`).
- [x] **Steps 2-5:** fail, implement (Terms for run, benchmark, return, excess, drawdown, beta, mandate and each switch
  slug), gate (`npx vitest run features/home` and full), commit `feat(web): Home says what the market comparison and the risk limits are`.

### Task 30: How it works, the Glossary card

- [x] **Steps.** Failing tests: `ExplainPage` renders a "Glossary" card with `id="glossary"` and one entry per
  `GLOSSARY` item, each with `id="term-<slug>"`; a "Risk limits and the market comparison" card; every `PARTS` link is
  still in `features/search/pages.ts` (the existing test). `pages.ts` gains `{ label: "Glossary", href:
  "/explain#glossary", hint: "What the console's words mean", words: ["glossary", "terms", "meaning", "define"] }`
  (R14). Implement `features/explain/GlossaryCard.tsx`. Gate and commit `feat(web): the glossary on How it works`.

### Task 31: Captions and Terms across the console; hover-only titles retired

- [x] **Steps.** Test first at each site, then implement: Portfolio's envelope scenario list caption ("Each line is the
  estimated loss in one market-fall scenario, as a share of the account"); "Cash set aside for puts" as a Term
  (`put-cash`); What Claude knows per-card captions for Regime and limits, Rungs and Episodes (never a page-level
  "changes nothing"); Universe tags (Would own, Dip-watch, Strike band) after re-reading
  `config/examples/universe.yaml:6-17,247-253`; Research's value words (Margin of safety, Entry ceiling, Half sale)
  after re-reading `src/value/`; Home position rows' "open P&L", "Assignment likely" and moneyness as Terms; the Bot
  sheet's autonomy and paper as Terms (around, never inside, the protected controls); `DrainWarning.tsx:16-19` and
  `RefreshButton.tsx:30` say "The trading service has not picked up your requests lately" (R15). Retire the hover-only
  `title` at `RealisedCalendar.tsx:283` (the sheet note moves onto the button; its meaning is not rewritten) and
  `components/portfolio/Money.tsx:25,38` (read what the title says first; keep it only where it duplicates visible text
  and an `aria-label`). Gate and commit `feat(web): captions and terms where the words were the system's own`.

### Task 32: Section 8.6, verify then write; Section F's docs

- [x] **Step 1.** For each 8.6 item (the ledger's three capital tiles, News "Textbook" and "Actual (15m)", spreads
  "gamma positive / negative", Sizing and scores' "Blended score", "Verdicts agreed", "Baseline win rate", Home "Net so
  far", the technicals' Phase and Regime, "Deep value" and "Quality growth", "Kill triggers", "Re-evaluations", and
  "Premium booked (assignments book zero)"): read the code that computes it. Traced: add a glossary entry with its
  source and a Term at the site (test first). Not traced: no explanation; record "not traced" with the files read.
- [x] **Step 2: Docs.** `web/DESIGN.md`: Components (`Term`, `Caption`, the stub cue), Surfaces (Home's two cards, How
  it works), the Mandate and Protections wording in Layout, Decision Log. `web/CLAUDE.md`: `features/explain/glossary.ts`
  is where a term's meaning lives, with its source. `ARCHITECTURE.md:2078` (the MandateCard and ProtectionStrip row:
  new names, the split). `SETUP.md:2721` ("Home shows them as the Against the market card and the Risk limits and
  Extra-risk features cards"). `STATUS.md`.
- [x] **Step 3: Gate and commit** `feat(web): only traced terms are explained; docs for plain English` (+ Section F exit).

---

## Section G: Weekly candidates (Tasks 33-37) · model: sonnet (effort high)

**Reads:** this section; spec section 7; `src/community/{schemas,report,runner,store}.py`;
`src/api/{deps,main}.py`; `src/api/routers/claude_context.py:370-456` (the file-reader model);
`src/api/routers/scoreboard.py` (a small router); `scripts/start.py:585-675` (the scheduler: the state file and
`_community_due`); `tests/conftest.py:60-125`; `tests/test_store_isolation.py:80-240`;
`tests/test_community_fence.py`; `tests/test_api_scoreboard.py` (the `client` fixture and `OWNER`);
`tests/test_api_commands.py:45-53` (seeding a `SymbolRow`); `web/components/universe/AddSymbol.tsx`;
`web/features/universe/UniversePage.tsx`; `web/features/research/ResearchPage.tsx`.

**Spec for da-vinci (Tasks 35-36):** a Research child page in Research's frame: `PageTrail`, h1 "Weekly candidates", the
dek of spec 7.4; the status line; chips (`SegmentedControl`, chips appearance, counts, 44px on a phone); one `Card` per
name (ticker, company, "New this week" word; "Why it surfaced" sentence; Python's verdict as a `StatusWord`, flag tone
only for Too risky; "Claude's view" labelled, hatched n/a when absent; the put's figure lines in the stub face, two to a
row on a phone; a closed "Every check" `Disclosure`; "Already on" chips; the sector warning directly above the add link;
two secondary pills "Stock page" and "Add on Universe", never lime). One column on a phone in DOM order, two from 1024px.
Research's summary card between Top opportunities and Names you follow; Universe's line under its title.

**Entry checks:**

- [x] **G-E1.** Sections A-F on the branch; clean; web gate green; G1, G2, G7, G8.
- [x] **G-E2.** `df -h /System/Volumes/Data` at least 6 GiB free; then the Python gate from `<W>` (record the counts)
  and G6.
- [x] **G-E3.** `grep -rn "community" <W>/src/api` prints nothing (no window yet).

**Section exit:** five task commits; Python gate green (counts recorded), G6; web gate green; G1-G5 (`web/features/community
web/app/research web/components/universe web/features/universe web/features/research web/app/more web/features/search`),
G7, G8; `git status --short` clean.

### Task 33: The scan stores each name's group

**Files:** Modify `src/community/schemas.py` (`TickerReport`, `:104-117`), `src/community/report.py` (`Groups :82-107`,
`render_markdown :185-200`), `src/community/runner.py` (`:372-385`); create `tests/test_community_groups.py`.

**Interfaces:** `TickerReport.group: Literal["consider", "differ", "watch", "skip", "too_risky", "mine"] | None = None`;
`report.assign_groups(scan: ScanReport) -> ScanReport` (a copy whose tickers carry the group `Groups` puts them in).

- [x] **Step 1: Failing tests.** One synthetic `ScanReport` with a ticker for each group (ADD with Claude ADD, ADD with
  Claude WATCH, WATCH, SKIP, TOO_RISKY, one already on a universe list): `assign_groups` sets `consider`, `differ`,
  `watch`, `skip`, `too_risky`, `mine`; for each group the symbols under its heading in `render_markdown(...)` equal
  those with that `group`; a run JSON written before this change (no `group` key) validates with `group is None`;
  `render_markdown` contains "or add it on the console's Universe page".
- [x] **Step 2:** `python -m pytest -q tests/test_community_groups.py` fails (no attribute).
- [x] **Step 3: Implement.** `runner.py`: `result = report.assign_groups(result)` before `store.save(...)` (`:385`);
  `report.py:196`'s sentence gains ", or add it on the console's Universe page".
- [x] **Step 4: Gate.** `python -m pytest -q tests/test_community_groups.py tests/test_community_run.py
  tests/test_community_fence.py`; `ruff check src/community tests/test_community_groups.py`; `mypy src/community`.
- [x] **Step 5: Commit** `feat(community): each name's group is stored in the run file` (+ Section G entry).

### Task 34: GET /community/candidates

**Files:** Create `src/api/community_files.py`, `src/api/models/community.py`, `src/api/routers/community.py`,
`tests/test_api_community.py`; modify `src/api/main.py` (`:61-77`, add `app.include_router(community.router)`),
`tests/conftest.py` (`_PATH_RESOLVERS` add `"src.api.community_files._resolve_dir": "community"`; `_FILE_ATTRIBUTES` add
`"src.api.community_files.SCHEDULER_STATE_FILE": "community_scheduler_state.json"`), `tests/test_store_isolation.py`
(`RESOLVERS` add `"community scan folder (api)": _attr("src.api.community_files", "_resolve_dir")` and `"community
scheduler state (api)": _attr("src.api.community_files", "SCHEDULER_STATE_FILE", call=False)`; `KNOWN_DATA_MODULES` add
`"src/api/community_files.py"`), `tests/test_community_fence.py` (a new test), `docs/web/openapi.json`,
`web/lib/api-types.ts`.

**Interfaces:**

- `src/api/community_files.py` (imports: the standard library and `src.common.config` only):
  `ROOT = Path(__file__).resolve().parents[2]`; `SCHEDULER_STATE_FILE = ROOT / "data" / "community_scheduler_state.json"`;
  `_resolve_dir() -> Path` (`get_config().community.output_dir`, relative to `ROOT` unless absolute, as
  `src/community/store.py:26-28`); `runs() -> Iterator[tuple[date, dict[str, Any] | None]]` (every
  `runs/community-<day>.json`, newest first by name; `None` for a file that cannot be read or parsed or is not an object;
  a name that is not a date is skipped; never raises); `last_slot() -> date | None` (the scheduler's `last_slot`,
  tolerant as `scripts/start.py:589-594`).
- `src/api/models/community.py` (pydantic; field names copied from `src/community/schemas.py`, which the API may not
  import; unknown is `None`, never `0`): `CommunityScheduleOut(run_day, run_time_et, next_due_et: datetime | None)`,
  `CommunitySourceOut(name, status: Literal["ok","partial","skipped","failed"], note, posts)`,
  `CommunityScreenOut(pool, passed, checked, dropped: dict[str, int], unread)`, `CommunityBelowBarOut(symbol, people,
  mentions, sources)`, `CommunityWhyOut(from_screen, put_people, call_people, wheel_people, selling_people, people,
  pasted_pages, pasted_kinds, added_by_you, sources, new_this_week)`, `CommunityVerdictOut(verdict:
  Literal["ADD","WATCH","SKIP","TOO_RISKY"], reasons, notes)`, `CommunityClaudeOut(verdict, reason)`,
  `CommunityFactsOut` (every `TickerFacts` measurement, each optional), `CommunityAddableOut(watchlist: bool,
  would_own: bool, reason_not: Literal["not_in_research", "reserved", "index"] | None)`, `CommunityTickerOut(symbol,
  name, is_etf, group, why, python, claude, facts, lists_at_run, lists_now, suggested_lists, suggested_sector,
  sector_tag_now: str | None, addable, reserved, leveraged, option_income_fund, known_to_research)`,
  `CommunityRunOut(day, generated_at, since, market_open, account_known, claude_status, notes, sources, screen, below_bar,
  tickers)`, `CandidatesResponse(as_of, enabled, schedule, state: Literal["ok","never_run","unreadable"], stale: bool,
  run_missed: bool, age_days: int | None, unreadable_newer: list[date], run: CommunityRunOut | None)`.
- `GET /community/candidates` (`router = APIRouter(tags=["community"])`, `OwnerUser`, `ResearchDb`): the first file from
  `runs()` that validates is the run; newer files that did not are `unreadable_newer`; `state` is `ok` with a run,
  `unreadable` with files and none valid, `never_run` with none; `age_days` is today ET minus the run's day; `stale` is
  `age_days > 7 + max_wait_days`; `run_missed` is `last_slot()` later than the run's day (or no run) and now ET past
  that slot's `run_time_et` plus `run_timeout_minutes`; `next_due_et` is the next `run_weekday` at `run_time_et` after
  now; `lists_now` and `sector_tag_now` from `effective_universe()` (`src/common/universe.py:97`, its `sectors` map is
  `{SYMBOL: sector}`); `known_to_research` is `research.get(SymbolRow, sym) is not None` (no 404); `reserved` is the
  run's flag or `src.common.books.is_spreads_underlying(sym)`; a list is addable only if it is `watchlist` or
  `would_own`, the name is known and not reserved, and it is not already on that list; `reason_not` is `reserved`, else
  `not_in_research`, else `index` when the only suggested list is `indexes`, else `None`. Writes nothing.

- [x] **Step 1: Failing tests** (`tests/test_api_community.py`, files written into the redirected folder; every fixture
  says it is synthetic): never run (`state` `never_run`, `run` null, `enabled` from config); ok (the run's tickers with
  their group); stale (a run older than 7 + `max_wait_days` days); unreadable newest with an older readable
  (`unreadable_newer` lists the newest day, `run.day` the older); all unreadable (`state` `unreadable`, 200 not 500); empty
  tickers; an older file with no `group` (`group` null); run missed (a scheduler `last_slot` after the run, past the
  timeout); `addable` for a name outside the research directory (`reason_not` `not_in_research`), a reserved name
  (`reserved`), an index suggestion (`index`), a known name (both lists true, or false for a list it is already on);
  owner-only (no token: 401). `tests/test_community_fence.py`:
  `test_the_api_reader_imports_only_config_and_the_standard_library` (with `_imports`: every import of
  `src/api/community_files.py` is `__future__`, in `sys.stdlib_module_names`, or `src.common.config`).
  `test_store_isolation.py` new entries pass.
- [x] **Step 2:** they fail (no module).
- [x] **Step 3: Implement**, then regenerate the contract from `<W>`:
  `python -c "import json; from src.api.main import create_app; print(json.dumps(create_app().openapi(), indent=2))" > docs/web/openapi.json`
  and `cd web && npx openapi-typescript ../docs/web/openapi.json -o lib/api-types.ts` (offline, `web/CLAUDE.md:81`).
- [x] **Step 4: Gate.** Disk check; full Python gate; G6 (`test_the_api_still_writes_exactly_one_table`,
  `test_only_its_own_command_imports_the_community_scan` green); web gate (api-types compile).
- [x] **Step 5: Commit** `feat(api): GET /community/candidates reads the weekly scan's newest report, read-only`.

### Task 35: The Weekly candidates page

**Files:** Create `web/app/research/candidates/layout.tsx` (metadata `{ title: "Weekly candidates" }`) and `page.tsx`
(mounts the feature inside `Suspense`), `web/features/community/{CandidatesPage.tsx, candidates.ts, types.ts}` (+
tests; fixtures in `web/features/community/fixtures.ts`, each labelled synthetic); modify `web/app/titles.test.ts`.

- [x] **Step 1: Failing tests.** `candidates.ts` (pure): the status line "Ran Fri 11 Dec, 3 days ago. 7 of 9 sources
  read. Market screen checked 60 of 412."; "Why it surfaced" ("On the market screen.", "3 people said they sold puts on
  it, across 2 sources.", "On 2 pages you saved.", "You asked for it."); the chip of each `group` ("Worth considering",
  "Code and Claude disagree", "Watch", "Not a fit", "Already yours", null as "Other") plus "Too few people" from
  `below_bar`; the add sentence per `reason_not` ("Not in the research list yet, so it cannot be added here. Add it in
  config/universe.yaml." / "Reserved for the credit spreads book." / "Index funds are managed in config/universe.yaml.").
  `CandidatesPage.test.tsx` for every row of spec 7.6 (off never run, on never run with the next due time in ET and
  Singapore, ran with nothing passed, off with an old report, stale, run missed, newest unreadable, partly missing,
  loading and API down) with the spec's words; a card's ticker links to `/stock/SYM` only when `known_to_research`;
  "Claude's view" label; Python's verdict word; collateral % hatched when `account_known` is false; the sector warning
  ("No sector tag yet. Set it in config/universe.yaml (suggested: <sector>) before adding this, or the sector limit will
  not count it.") directly above "Add on Universe" whenever `sector_tag_now` is null and an add is offered; "Leveraged
  fund" word for `leveraged`; "Add on Universe" links to `/research/universe?add=SYM&list=watchlist` (or `would_own`
  when that is the addable suggestion); no element has a lime class; `expectNoNestedInteractive`. `titles.test.ts`:
  "Weekly candidates".
- [x] **Steps 2-5:** fail, implement (`TickerLink` from P4 for the symbol), gate (`npx vitest run features/community app`
  and full web gate; G4 lists `/research/candidates`), commit `feat(web): the Weekly candidates page, read-only`.

### Task 36: Where it is reached; Universe's ?add=

- [x] **Steps.** Failing tests then implementation: Research shows a summary card between Top opportunities and Names
  you follow ("Weekly candidates: 3 worth considering, ran Fri 11 Dec", or the state in words) linking to the page;
  Universe shows "New names to consider: Weekly candidates" under its title; More's "Look things up" gains Weekly
  candidates; `pages.ts` gains `{ label: "Weekly candidates", href: "/research/candidates", hint: "Names worth a look
  this week", words: ["candidates", "scan", "community", "forum", "screen", "new names", "weekly"] }` (R14) and
  `pages.test`'s route list gains it; the Stock page's not-found state links Weekly candidates (R24). `AddSymbol` takes
  `initialTerm?: string`; `UniversePage` reads `?add=` (SYMBOL) and `?list=` (`watchlist` | `would_own`) and passes the
  term to that list's `AddSymbol`, focuses its field and scrolls it into view; nothing is picked or sent (ruling R21;
  test: no `submitUniverseCommand` call after mount). G2 unchanged. Gate and commit
  `feat(web): the weekly candidates are reached from Research, Universe, More and search`.

### Task 37: Section G's docs

- [x] **Step 1: Docs.** `ARCHITECTURE.md`: the `src/api/` folder guide (`:1247` on) rows for `community_files.py`,
  `models/community.py`, `routers/community.py`, and `main.py`'s mount list (`:1299`); the `src/community/` section
  (`:1808`) on `group`. `SETUP.md` section 24 (`:3021`): the page, what each state means. `STATUS.md`: the page built;
  the first real report still to check. `docs/web/api.md`: a "Weekly candidates" section for `GET /community/candidates`.
  `web/DESIGN.md`: a new Surfaces entry "Weekly candidates", Research, Universe and More amended, Decision Log.
  `web/CLAUDE.md`: `app/research/candidates`, `features/community`.
- [x] **Step 2: Gate.** Python gate (disk first), G6, web gate, G1-G5, G7, G8.
- [x] **Step 3: Commit** `docs: the weekly candidates page and its API window` (+ Section G exit row).
- [ ] **Step 4 (after the merge, operator-gated):** when the first populated report exists (Friday 11 December ET's
  run, if it found names), open the page against it and check each card against `reports/community-<day>.md`; fill the
  "First real report checked" row. Until then the page is built against synthetic fixtures only.

---

## Section H: Telegram wording (Task 38) · model: sonnet (effort medium)

**Reads:** `src/notify/formatters.py:2150-2215`; `tests/test_scoreboard_lines.py`.

**Entry checks:** H1 Sections A-G on the branch, clean; H2 disk check, then `python -m pytest -q tests/test_scoreboard_lines.py` green.

### Task 38: Telegram's "Mandate:" line

**Files:** Modify `src/notify/formatters.py` (`format_scoreboard_lines`, the third line, `:2176-2188`),
`tests/test_scoreboard_lines.py` (`:40`, `:47-53`, `:58`, `:64`); `ARCHITECTURE.md` (the `src/notify/` formatters
description of the scoreboard lines; grep `format_scoreboard_lines`); this plan.

- [x] **Step 1: Failing test** (the console's words, no em dash; the thresholds still come from config as today):
  `"Against the market: within limits (beta 0.62 over 20 sessions)"`;
  `"Against the market: OVER THE LIMIT, has fallen further than the market (drawdown 5.0% vs 1.1 x 3.0% + 1.0)"`;
  `"Against the market: OVER THE LIMIT, swings more than the market (beta 1.30 over 20 sessions, above 1.0)"`;
  `"Against the market: not measured yet"`; `"Against the market: within limits (beta not measured)"`.
- [x] **Step 2:** `python -m pytest -q tests/test_scoreboard_lines.py` fails on those.
- [x] **Step 3: Implement** the five strings. Nothing else in the function or in `format_protection_status` changes
  (ruling R26; the other terms are in Operator to-dos).
- [x] **Step 4: Gate.** Disk check; full Python gate; G6.
- [x] **Step 5: Commit** `feat(notify): the end-of-day line says "Against the market", as the console does` (+ Section H
  entry and exit rows).

---

## Section I: Finish (Task 39) · model: sonnet (effort high), a fresh agent

**Entry checks:** I1 every section's exit row filled; branch clean; web and Python gates green; G1-G8.

### Task 39: Acceptance walks W1-W7 and the da-vinci finish

- [x] **Step 1: Build and serve.** G4 scratch build; `npx next start -p 3102` from it (it proxies `/api` to the running
  API; read-only use only: press no control that sends a command).
- [x] **Step 2: The walks**, each at 1440px and at 390px, results in the table below and in this task's row.
- [x] **Step 3: da-vinci** critique, audit and polish over Home, Trades (History and a proposal), a position, a stock
  page, Portfolio, Research, Weekly candidates, News, a ledger ticker, More and How it works, light and dark; fix what it
  finds, each fix test first; record what it leaves and why.
- [x] **Step 4: Docs cross-check.** Every row of root `CLAUDE.md`'s doc table that this branch triggers is done:
  `ARCHITECTURE.md` (new API modules, web entries), `SETUP.md` (section 24, `:2721`), `STATUS.md`, `docs/web/api.md`,
  `docs/web/openapi.json`, `web/lib/api-types.ts`. No config key, Telegram command, command kind or ORM model was added.
- [x] **Step 5: Gate and commit** `chore(web): acceptance walks and the da-vinci finish`; stop the server; remove the
  build.

**Acceptance walks (spec 6.12; fill each cell with pass or what happened):**

| Walk | What is done | Expected | 1440px | 390px |
|---|---|---|---|---|
| **W1** | Trades, History on a day with a traded put; its card; Position; Stock; the put in "Your SYM"; Back; Back | Trades on that day, not today; the breadcrumb shows the path at every step at 1440 | not run: needs the live API's data; steps kept for the operator | not run: needs the live API's data; steps kept for the operator |
| **W2** | Research on Quality growth; a name; its value block; News; Back; Back (R9) | Research, still on Quality growth | not run: needs the live API's data; steps kept for the operator | not run: needs the live API's data; steps kept for the operator |
| **W3** | Home; a waiting proposal's page; the symbol; Ledger; a ledger trade's contract; Back four times (R10) | Home | not run: needs the live API's data; steps kept for the operator | not run: needs the live API's data; steps kept for the operator |
| **W4** | Activity, Ledger; a ticker; Stock; Your positions; Back; Back | The ledger ticker | not run: needs the live API's data; steps kept for the operator | not run: needs the live API's data; steps kept for the operator |
| **W5** | `/trades/<id>` opened in a new tab (no history) | "Back to Trades"; `NameLinks` work; after one hop the trail holds two entries (`sessionStorage.trail`) | pass: cold `/trades/7` (dead upstream): "Back to Trades" to `/trades`, links `Trades, History` and `Home`, trail one entry; cold `/stock/ZZZZ`: the NameLinks row shows its pills, one hop to News leaves two trail entries (`ZZZZ`, `ZZZZ news`), BackLink "Back to ZZZZ" cuts it to one | pass: the same, no horizontal scroll |
| **W6** | For each page type of spec 6.1, including the Stock and Position not-found states | The name's stock page and a top-level destination are each one tap away | pass: Home, Trades, Portfolio, Research, Weekly candidates, Universe, News, More, How it works, What Claude knows, Activity and its Ledger view, Ledger trades, Import, Stock, Position, News ticker and ledger ticker not-found states: the rail (seven top-level destinations) is always there and each name page has its Stock link; one gap found and fixed: the ledger ticker's failed and no-history states had no Stock link (now `NameLinks`) | pass: the same; the tab bar's five tabs (Home, Trades, Portfolio, Activity, More) are the top-level destinations, Research and News sit one tap under More |
| **W7** | Every row surface and the pills wrapped at 390px | No link inside a link (the tests); no horizontal scroll | pass: 19 routes, `scrollWidth == clientWidth`, no nested interactive element in the DOM, no em dash or banned word in rendered text; Weekly candidates with a synthetic four-name report: no scroll, cards in two columns | pass: the same at 390px; the NameLinks pills wrap in two rows on the stock and position pages; Home's Strategy track wraps `Value` onto a second row (left, see the Task 39 row) |

**Operator walk (W1-W4, as written; not run against the dummy upstream).** With the real console open: **W1** Trades, History on a day with a traded put; its card; the Position; the Stock page; the put in "Your SYM"; Back; Back; expect Trades on that day, not today, and at 1440px the breadcrumb showing the path at every step. **W2** Research on Quality growth; a name; its value block; News; Back; Back (two Backs, R9); expect Research, still on Quality growth. **W3** Home; a waiting proposal's page; the symbol; Ledger; a ledger trade's contract; Back four times (R10); expect Home. **W4** Activity, Ledger; a ticker; Stock; Your positions; Back; Back; expect the ledger ticker. Each at 1440px and at 390px.

**After Task 39:** the Opus review, the fix pass, then the operator's merge decision (Execution model).

---

## Operator to-dos

1. Approve this plan, or change a ruling, before A0.
2. After Section G merges: check the page against the first populated weekly report (Task 37 Step 4).
3. After a merge with Python (Sections G, H): `./ibkr restart` on your yes (the API serves the new route; the scan
   writes `group`; the EOD message uses the new line).
4. Decide whether Telegram's other lines follow the console (R26): the NLV line ("NLV +1.2% vs 50/50 +0.8% (excess +0.4
   pts)"), the drawdown line, "Excess by market" and the `*Protections*` block's raw switch names
   (`src/notify/formatters.py:2163-2215`).
5. Outside this plan: `src/api/routers/portfolio.py:258` counts an unknown delta as zero in net delta (spec 12);
   `formatters.py:2193` prints a missing market leg as `+0.0 pts` (`sb.legs.get(k, 0.0)`), the same rule broken in
   Telegram; `web/features/stock-value/WorthBlock.tsx:78` still mentions the removed 1.5x cap.

## Self-review (planning session)

- **Spec coverage.** 6.1 Task 1 and P1; 6.2 P1, P2, Tasks 8-9, 17; 6.3 Task 10; 6.4 Task 6; 6.5 items 1-4 Tasks 1-2,
  item 5 Task 6 (rule) and C-E (sites), item 6 Task 3, item 7 Tasks 4, 10, 30, 36, items 9-12 Task 5, item 8 C-E;
  6.6 Task 11; 6.7-6.9 P4, Tasks 13-16; 6.10 Tasks 13-26 row by row (R4-R6 for the three that differ); 6.11 P3, Tasks
  18, 22 (R2 for month); 6.12 Tasks 17, 21, 26, 39; 7.1-7.3 Task 33; 7.2 Task 34; 7.4-7.7 Tasks 35-36; 8.1-8.3 P5,
  Tasks 27-28; 8.4 Task 29; 8.5 P5 and Task 31; 8.6 Task 32; 9 each task's tests; 10 the section order; 11 the docs
  steps; 12 decisions 1-4 in Tasks 10, 29/38, 35, 9.
- **Patches against prose.** The five patches were run (gates in the Plan written row); every other task names its
  files, the test assertions with the spec's exact words, and the gate; none says "handle edge cases".
- **Not verified in the planning session:** any browser behaviour (router.back with the App Router, sessionStorage in a
  new tab, five wrapped pills at 390px; W1-W7 settle these), pytest, `next build`, the Python side's code, the copy of
  Task 5's Fills scope sentence and the 8.6 items (both marked verify-then-write), and Money.tsx's titles' content.

---

## Patches

Extract a block with `<S>/ww/plan_block.py` (A0) and check its SHA-256 against the table in "How the code is given". Never retype one.

### P1

Task 7. The trail's words and the pure trail: `web/lib/where.ts`, `where.test.ts`, `trail.ts`, `trail.test.ts`.

<!-- block P1 -->
````diff
diff --git a/web/lib/trail.test.ts b/web/lib/trail.test.ts
new file mode 100644
index 0000000..737fe44
--- /dev/null
+++ b/web/lib/trail.test.ts
@@ -0,0 +1,93 @@
+import { describe, expect, it } from "vitest";
+import { TRAIL_MAX, readTrail, refineTop, stepTrail } from "./trail";
+import type { Crumb } from "./where";
+
+const T: Crumb = { href: "/trades?day=2026-12-08&view=history", label: "Trades, Tue 8 Dec" };
+const P: Crumb = { href: "/positions/BAC/2026-12-18_P42", label: "BAC $42 put" };
+const S: Crumb = { href: "/stock/BAC", label: "BAC" };
+const N: Crumb = { href: "/news/BAC", label: "BAC news" };
+
+describe("stepTrail: the four rules", () => {
+  it("walks the owner's path and cuts back on a return (spec 6.2)", () => {
+    let trail = stepTrail([], T, false);
+    expect(trail).toEqual([T]);
+    trail = stepTrail(trail, P, false);
+    expect(trail).toEqual([T, P]);
+    trail = stepTrail(trail, S, false);
+    expect(trail).toEqual([T, P, S]);
+    trail = stepTrail(trail, P, false); // the put again, from "Your BAC"
+    expect(trail).toEqual([T, P]);
+  });
+
+  it("a top-level destination starts again", () => {
+    expect(stepTrail([T, P, S], { href: "/portfolio", label: "Portfolio" }, false)).toEqual([
+      { href: "/portfolio", label: "Portfolio" },
+    ]);
+  });
+
+  it("Research and News stack on a phone and are roots from 768px", () => {
+    const R: Crumb = { href: "/research", label: "Research" };
+    expect(stepTrail([{ href: "/more", label: "More" }], R, false)).toEqual([{ href: "/more", label: "More" }, R]);
+    expect(stepTrail([{ href: "/more", label: "More" }], R, true)).toEqual([R]);
+    const News: Crumb = { href: "/news", label: "News" };
+    expect(stepTrail([S], News, false)).toEqual([S, News]);
+    expect(stepTrail([S], News, true)).toEqual([News]);
+  });
+
+  it("a change of query on the same path replaces the top", () => {
+    const R1: Crumb = { href: "/research?list=deep_value", label: "Research, Deep value" };
+    const R2: Crumb = { href: "/research?list=quality_growth", label: "Research, Quality growth" };
+    expect(stepTrail([{ href: "/more", label: "More" }, R1], R2, false)).toEqual([{ href: "/more", label: "More" }, R2]);
+  });
+
+  it("stores the address in one form, so the same place compares equal", () => {
+    const sameDay = { href: "/trades?view=history&day=2026-12-08", label: "Trades, Tue 8 Dec" };
+    expect(stepTrail([], sameDay, false)).toEqual([T]);
+    expect(stepTrail([P, S, N], { href: "/stock/BAC", label: "BAC" }, false)).toEqual([P, S]);
+  });
+
+  it("keeps at most 12 entries, dropping the oldest", () => {
+    let trail: Crumb[] = [];
+    for (let i = 1; i <= 20; i += 1) trail = stepTrail(trail, { href: `/trades/${i}`, label: `Proposal ${i}` }, false);
+    expect(trail).toHaveLength(TRAIL_MAX);
+    expect(trail[0].href).toBe("/trades/9");
+    expect(trail[TRAIL_MAX - 1].href).toBe("/trades/20");
+  });
+
+  it("keeps a refined label when it cuts back", () => {
+    const named = refineTop([T, P], "/positions/BAC/2026-12-18_P42", "BAC $42 put, Dec 18");
+    expect(stepTrail([...named, S], P, false)[1].label).toBe("BAC $42 put, Dec 18");
+  });
+});
+
+describe("refineTop", () => {
+  it("renames the top only when it is the page asking", () => {
+    expect(refineTop([T, { href: "/trades/7", label: "Proposal" }], "/trades/7", "BAC proposal")[1].label).toBe("BAC proposal");
+    expect(refineTop([T, P], "/trades/7", "BAC proposal")).toEqual([T, P]);
+    expect(refineTop([], "/trades/7", "BAC proposal")).toEqual([]);
+  });
+});
+
+describe("readTrail: storage is untrusted", () => {
+  it("drops anything that is not a console address", () => {
+    const raw = JSON.stringify([
+      { href: "//evil.example", label: "x" },
+      { href: "javascript:alert(1)", label: "x" },
+      { href: "https://evil.example/trades", label: "x" },
+      { href: `/stock/${"A".repeat(200)}`, label: "x" },
+      { href: "/nowhere", label: "x" },
+      { href: "/stock/BAC", label: "" },
+      { href: "/stock/BAC" },
+      "junk",
+      null,
+      T,
+      S,
+    ]);
+    expect(readTrail(raw)).toEqual([T, S]);
+  });
+  it("is empty for nothing, junk or a non-list", () => {
+    expect(readTrail(null)).toEqual([]);
+    expect(readTrail("{")).toEqual([]);
+    expect(readTrail(JSON.stringify({ href: "/" }))).toEqual([]);
+  });
+});
diff --git a/web/lib/trail.ts b/web/lib/trail.ts
new file mode 100644
index 0000000..b44911f
--- /dev/null
+++ b/web/lib/trail.ts
@@ -0,0 +1,60 @@
+import { type Crumb, isRoot, isSafeHref, normalise, pathOf } from "@/lib/where";
+
+/** The sessionStorage key and the most entries the trail keeps (spec 2026-12-09 section 6.2). */
+export const TRAIL_KEY = "trail";
+export const TRAIL_MAX = 12;
+const LABEL_MAX = 80;
+
+/**
+ * The trail after visiting `next`, by the four rules, in order:
+ * 1. a top-level destination for this screen size starts the trail again;
+ * 2. the same path as the top entry (a view, day or filter changed) replaces the top;
+ * 3. an address already in the trail cuts the trail back to it (a Back, or a return);
+ * 4. anything else is pushed. The oldest entries fall off past TRAIL_MAX.
+ * Pure: the provider in components/nav/NavTrail.tsx owns the storage and the route.
+ */
+export function stepTrail(trail: readonly Crumb[], next: Crumb, wide: boolean): Crumb[] {
+  const entry = { href: normalise(next.href), label: next.label };
+  const path = pathOf(entry.href);
+  if (isRoot(path, wide)) return [entry];
+  const top = trail[trail.length - 1];
+  if (top && pathOf(top.href) === path) return [...trail.slice(0, -1), entry];
+  const at = trail.findIndex((c) => c.href === entry.href);
+  if (at >= 0) return [...trail.slice(0, at), { ...trail[at], href: entry.href }];
+  return [...trail, entry].slice(-TRAIL_MAX);
+}
+
+/** The trail with the top entry's words replaced, when the top is `pathname` (a page naming itself). */
+export function refineTop(trail: readonly Crumb[], pathname: string, label: string): Crumb[] {
+  const top = trail[trail.length - 1];
+  if (!top || pathOf(top.href) !== pathname || top.label === label) return [...trail];
+  return [...trail.slice(0, -1), { href: top.href, label: label.slice(0, LABEL_MAX) }];
+}
+
+/**
+ * The trail read back from storage. Anything that is not a list of `{ href, label }` with a console
+ * address (lib/where.ts isSafeHref) and a short label is dropped, so nothing outside the app can put
+ * a destination in it; unreadable storage is an empty trail.
+ */
+export function readTrail(raw: string | null): Crumb[] {
+  if (!raw) return [];
+  let parsed: unknown;
+  try {
+    parsed = JSON.parse(raw);
+  } catch {
+    return [];
+  }
+  if (!Array.isArray(parsed)) return [];
+  return parsed
+    .filter(
+      (c): c is Crumb =>
+        typeof c === "object" &&
+        c !== null &&
+        isSafeHref((c as Crumb).href) &&
+        typeof (c as Crumb).label === "string" &&
+        (c as Crumb).label.length > 0 &&
+        (c as Crumb).label.length <= LABEL_MAX,
+    )
+    .map((c) => ({ href: normalise(c.href), label: c.label }))
+    .slice(-TRAIL_MAX);
+}
diff --git a/web/lib/where.test.ts b/web/lib/where.test.ts
new file mode 100644
index 0000000..2f7c901
--- /dev/null
+++ b/web/lib/where.test.ts
@@ -0,0 +1,111 @@
+import { describe, expect, it } from "vitest";
+import { optionSlug } from "@/features/home/positions";
+import { dayWords, fallbackFor, isRoot, isSafeHref, labelFor, normalise } from "./where";
+
+describe("labelFor: every route pattern has words", () => {
+  it.each([
+    ["/", "Home"],
+    ["/trades", "Trades"],
+    ["/trades?view=history&day=2026-12-08", "Trades, Tue 8 Dec"],
+    ["/trades?view=proposals", "Trades, Proposals"],
+    ["/trades/manual", "Manual order"],
+    ["/trades/42", "Proposal"],
+    ["/portfolio", "Portfolio"],
+    ["/portfolio?view=campaigns", "Portfolio, Campaigns"],
+    ["/portfolio?view=campaigns&symbol=BAC", "BAC wheel"],
+    ["/portfolio?q=bac", "Portfolio, BAC"],
+    ["/positions/BAC/shares", "BAC shares"],
+    ["/positions/SPY/spread-7", "SPY spread"],
+    ["/activity", "Activity"],
+    ["/activity?view=ledger", "Activity, Ledger"],
+    ["/activity?month=2026-12", "Activity, Pay, December"],
+    ["/ledger/ticker/BAC", "BAC in the ledger"],
+    ["/ledger/trades", "Ledger trades"],
+    ["/ledger/import", "Import a statement"],
+    ["/research", "Research"],
+    ["/research?list=quality_growth", "Research, Quality growth"],
+    ["/research/universe", "Universe"],
+    ["/research/candidates", "Weekly candidates"],
+    ["/stock/bac", "BAC"],
+    ["/news", "News"],
+    ["/news/BAC", "BAC news"],
+    ["/more", "More"],
+    ["/more/claude", "What Claude knows"],
+    ["/explain", "How it works"],
+  ])("%s reads %s", (href, words) => {
+    expect(labelFor(href)).toBe(words);
+  });
+
+  it("names a contract from its address alone", () => {
+    expect(labelFor(`/positions/BAC/${optionSlug("2026-12-18", "P", 42)}`)).toBe("BAC $42 put");
+    expect(labelFor(`/positions/NVDA/${optionSlug("2027-01-15", "C", 182.5)}`)).toBe("NVDA $182.5 call");
+  });
+
+  it("ignores a fragment", () => {
+    expect(labelFor("/stock/BAC#value-block-BAC")).toBe("BAC");
+  });
+
+  it("formats a day, and refuses one that is not a day", () => {
+    expect(dayWords("2026-12-08")).toBe("Tue 8 Dec");
+    expect(dayWords("2026-02-30")).toBeNull();
+    expect(labelFor("/trades?view=history&day=junk")).toBe("Trades, History");
+  });
+});
+
+describe("isSafeHref: only the console's own addresses", () => {
+  it.each(["//evil.example", "javascript:alert(1)", "https://evil.example/trades", "/\\evil.example", "/stock/a b", "/nowhere", "", "/trades:x"])(
+    "refuses %s",
+    (href) => {
+      expect(isSafeHref(href)).toBe(false);
+      expect(labelFor(href)).toBeNull();
+    },
+  );
+  it("refuses an address over 200 characters", () => {
+    expect(isSafeHref(`/stock/${"A".repeat(200)}`)).toBe(false);
+  });
+  it("accepts a known route with a query", () => {
+    expect(isSafeHref("/trades?view=history&day=2026-12-08")).toBe(true);
+  });
+});
+
+describe("fallbackFor: Back with an empty trail (spec 6.1)", () => {
+  it.each([
+    ["/positions/BAC/shares", "/portfolio", "Portfolio"],
+    ["/stock/BAC", "/research", "Research"],
+    ["/research/universe", "/research", "Research"],
+    ["/research/candidates", "/research", "Research"],
+    ["/trades/42", "/trades", "Trades"],
+    ["/trades/manual", "/trades", "Trades"],
+    ["/ledger/ticker/BAC", "/activity?view=ledger", "Activity, Ledger"],
+    ["/ledger/trades", "/activity?view=ledger", "Activity, Ledger"],
+    ["/news/BAC", "/news", "News"],
+    ["/more/claude", "/more", "More"],
+    ["/explain", "/more", "More"],
+  ])("%s goes back to %s", (path, href, label) => {
+    expect(fallbackFor(path)).toEqual({ href, label });
+  });
+  it("a top-level destination has none", () => {
+    for (const p of ["/", "/trades", "/portfolio", "/activity", "/research", "/news", "/more"]) expect(fallbackFor(p)).toBeNull();
+  });
+});
+
+describe("isRoot", () => {
+  it("Research and News are roots only where the rail holds them", () => {
+    expect(isRoot("/research", false)).toBe(false);
+    expect(isRoot("/news", false)).toBe(false);
+    expect(isRoot("/research", true)).toBe(true);
+    expect(isRoot("/news", true)).toBe(true);
+    for (const p of ["/", "/trades", "/portfolio", "/activity", "/more"]) {
+      expect(isRoot(p, false)).toBe(true);
+      expect(isRoot(p, true)).toBe(true);
+    }
+    expect(isRoot("/stock/BAC", true)).toBe(false);
+  });
+});
+
+describe("normalise", () => {
+  it("sorts the query and drops the fragment", () => {
+    expect(normalise("/trades?view=history&day=2026-12-08#x")).toBe("/trades?day=2026-12-08&view=history");
+    expect(normalise("/stock/BAC#value-block-BAC")).toBe("/stock/BAC");
+  });
+});
diff --git a/web/lib/where.ts b/web/lib/where.ts
new file mode 100644
index 0000000..6a2aa52
--- /dev/null
+++ b/web/lib/where.ts
@@ -0,0 +1,179 @@
+import { VIEW_LABEL as ACTIVITY_VIEW } from "@/features/activity/views";
+import { VIEW_LABEL as PORTFOLIO_VIEW } from "@/features/portfolio/views";
+import { VIEW_LABEL as TRADES_VIEW } from "@/features/trades/views";
+import { decodeSegment } from "@/lib/segment";
+
+/**
+ * Where a console address is, in words. The trail (lib/trail.ts) stores `{ href, label }` entries and
+ * this module is the one place that names a route, checks that an address is one of the console's
+ * own, and says where Back goes when there is no trail (web/DESIGN.md Navigation; spec 2026-12-09
+ * sections 6.1 and 6.2). A contract's label comes from its address alone, so it needs no data.
+ */
+export type Crumb = { href: string; label: string };
+
+export const HREF_MAX = 200;
+
+const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
+const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", timeZone: "UTC" });
+const LISTS: Record<string, string> = { deep_value: "Deep value", quality_growth: "Quality growth" };
+
+/** "2026-12-08" as "Tue 8 Dec"; null for anything that is not a calendar day. */
+export function dayWords(iso: string): string | null {
+  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
+  if (!m) return null;
+  const t = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
+  if (t.getUTCDate() !== Number(m[3]) || t.getUTCMonth() !== Number(m[2]) - 1) return null;
+  return DAY.format(t);
+}
+
+function monthWords(ym: string): string | null {
+  const m = /^(\d{4})-(\d{2})$/.exec(ym);
+  if (!m || Number(m[2]) < 1 || Number(m[2]) > 12) return null;
+  return MONTH.format(new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1)));
+}
+
+const sym = (raw: string) => decodeSegment(raw).toUpperCase();
+
+/** A position slug ("2026-12-18_P42", "shares", "spread-7") in words, with its underlying. */
+export function positionWords(underlying: string, slug: string): string {
+  if (slug === "shares") return `${underlying} shares`;
+  if (/^spread-\d+$/.test(slug)) return `${underlying} spread`;
+  const m = /^\d{4}-\d{2}-\d{2}_([CP])(\d+(?:\.\d+)?)$/.exec(slug);
+  if (!m) return `${underlying} position`;
+  return `${underlying} $${m[2]} ${m[1] === "P" ? "put" : "call"}`;
+}
+
+type Route = {
+  pattern: RegExp;
+  label: (m: RegExpExecArray, q: URLSearchParams) => string;
+  /** Where Back goes with an empty trail; null for a top-level destination. */
+  fallback: Crumb | null;
+};
+
+const HOME: Crumb = { href: "/", label: "Home" };
+const TRADES: Crumb = { href: "/trades", label: "Trades" };
+const PORTFOLIO: Crumb = { href: "/portfolio", label: "Portfolio" };
+const RESEARCH: Crumb = { href: "/research", label: "Research" };
+const NEWS: Crumb = { href: "/news", label: "News" };
+const MORE: Crumb = { href: "/more", label: "More" };
+const LEDGER: Crumb = { href: "/activity?view=ledger", label: "Activity, Ledger" };
+
+function tradesLabel(q: URLSearchParams): string {
+  const view = q.get("view") ?? "";
+  const day = q.get("day");
+  const words = day ? dayWords(day) : null;
+  if (words && (view === "history" || view === "spreads" || view === "")) return `Trades, ${words}`;
+  const name = (TRADES_VIEW as Record<string, string>)[view];
+  return name ? `Trades, ${name}` : "Trades";
+}
+
+function portfolioLabel(q: URLSearchParams): string {
+  const view = q.get("view") ?? "";
+  const symbol = q.get("symbol");
+  const search = q.get("q");
+  if (view === "campaigns" && symbol) return `${symbol.toUpperCase()} wheel`;
+  if ((view === "" || view === "positions") && search) return `Portfolio, ${search.toUpperCase()}`;
+  const name = (PORTFOLIO_VIEW as Record<string, string>)[view];
+  return name ? `Portfolio, ${name}` : "Portfolio";
+}
+
+function activityLabel(q: URLSearchParams): string {
+  const view = q.get("view") ?? "";
+  const month = q.get("month");
+  const words = month ? monthWords(month) : null;
+  if (words && (view === "" || view === "pay")) return `Activity, Pay, ${words}`;
+  const name = (ACTIVITY_VIEW as Record<string, string>)[view];
+  return name ? `Activity, ${name}` : "Activity";
+}
+
+// Order matters: the first pattern that matches the path names it.
+const ROUTES: Route[] = [
+  { pattern: /^\/$/, label: () => "Home", fallback: null },
+  { pattern: /^\/trades$/, label: (_, q) => tradesLabel(q), fallback: null },
+  { pattern: /^\/trades\/manual$/, label: () => "Manual order", fallback: TRADES },
+  { pattern: /^\/trades\/(\d+)$/, label: () => "Proposal", fallback: TRADES },
+  { pattern: /^\/portfolio$/, label: (_, q) => portfolioLabel(q), fallback: null },
+  { pattern: /^\/positions\/([^/]+)\/([^/]+)$/, label: (m) => positionWords(sym(m[1]), decodeSegment(m[2])), fallback: PORTFOLIO },
+  { pattern: /^\/activity$/, label: (_, q) => activityLabel(q), fallback: null },
+  { pattern: /^\/ledger\/ticker\/([^/]+)$/, label: (m) => `${sym(m[1])} in the ledger`, fallback: LEDGER },
+  { pattern: /^\/ledger\/trades$/, label: () => "Ledger trades", fallback: LEDGER },
+  { pattern: /^\/ledger\/import$/, label: () => "Import a statement", fallback: LEDGER },
+  {
+    pattern: /^\/research$/,
+    label: (_, q) => (LISTS[q.get("list") ?? ""] ? `Research, ${LISTS[q.get("list") ?? ""]}` : "Research"),
+    fallback: null,
+  },
+  { pattern: /^\/research\/universe$/, label: () => "Universe", fallback: RESEARCH },
+  { pattern: /^\/research\/candidates$/, label: () => "Weekly candidates", fallback: RESEARCH },
+  { pattern: /^\/stock\/([^/]+)$/, label: (m) => sym(m[1]), fallback: RESEARCH },
+  { pattern: /^\/news$/, label: () => "News", fallback: null },
+  { pattern: /^\/news\/([^/]+)$/, label: (m) => `${sym(m[1])} news`, fallback: NEWS },
+  { pattern: /^\/more$/, label: () => "More", fallback: null },
+  { pattern: /^\/more\/claude$/, label: () => "What Claude knows", fallback: MORE },
+  { pattern: /^\/explain$/, label: () => "How it works", fallback: MORE },
+];
+
+function split(href: string): { path: string; query: URLSearchParams } {
+  const noHash = href.split("#")[0];
+  const at = noHash.indexOf("?");
+  return at < 0
+    ? { path: noHash, query: new URLSearchParams() }
+    : { path: noHash.slice(0, at), query: new URLSearchParams(noHash.slice(at + 1)) };
+}
+
+function routeOf(path: string): { route: Route; m: RegExpExecArray } | null {
+  for (const route of ROUTES) {
+    const m = route.pattern.exec(path);
+    if (m) return { route, m };
+  }
+  return null;
+}
+
+/** The path part of an address, without its query or fragment. */
+export function pathOf(href: string): string {
+  return split(href).path;
+}
+
+/**
+ * True only for one of the console's own addresses: a string of at most 200 characters that starts
+ * with a single "/", holds no scheme, backslash, space or control character, and whose path is a
+ * known route. Anything read back from storage passes through this before it can become a link.
+ */
+export function isSafeHref(href: unknown): href is string {
+  if (typeof href !== "string" || href.length === 0 || href.length > HREF_MAX) return false;
+  if (!href.startsWith("/") || href.startsWith("//")) return false;
+  if (/[\\\s\u0000-\u001f\u007f]/.test(href)) return false;
+  const { path } = split(href);
+  if (path.includes(":")) return false;
+  return routeOf(path) !== null;
+}
+
+/** The words for an address, or null when it is not a console address. */
+export function labelFor(href: string): string | null {
+  if (!isSafeHref(href)) return null;
+  const { path, query } = split(href);
+  const found = routeOf(path);
+  return found ? found.route.label(found.m, query) : null;
+}
+
+/** Where Back goes from `pathname` when the trail holds nothing before it (spec 6.1). */
+export function fallbackFor(pathname: string): Crumb | null {
+  return routeOf(pathname)?.route.fallback ?? null;
+}
+
+/**
+ * A top-level destination for this screen size: Home, Trades, Portfolio, Activity and More always;
+ * Research and News only from 768px up, where the rail holds them (a phone reaches them through More).
+ */
+export function isRoot(pathname: string, wide: boolean): boolean {
+  if (["/", "/trades", "/portfolio", "/activity", "/more"].includes(pathname)) return true;
+  return wide && (pathname === "/research" || pathname === "/news");
+}
+
+/** One address in a fixed form: the query sorted, the fragment dropped, so equal places compare equal. */
+export function normalise(href: string): string {
+  const { path, query } = split(href);
+  const entries = [...query.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
+  const qs = new URLSearchParams(entries).toString();
+  return qs ? `${path}?${qs}` : path;
+}
````

### P2

Task 8. The trail provider, BackLink, Breadcrumb: `web/components/nav/NavTrail.tsx`, `BackLink.tsx`, `Breadcrumb.tsx`, `click.ts`, `BackLink.test.tsx`. Needs P1.

<!-- block P2 -->
````diff
diff --git a/web/components/nav/BackLink.test.tsx b/web/components/nav/BackLink.test.tsx
new file mode 100644
index 0000000..3ad313b
--- /dev/null
+++ b/web/components/nav/BackLink.test.tsx
@@ -0,0 +1,182 @@
+import { fireEvent, render, screen, waitFor } from "@testing-library/react";
+import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
+
+const nav = vi.hoisted(() => ({
+  back: vi.fn(),
+  push: vi.fn(),
+  pathname: "/stock/BAC",
+  params: new URLSearchParams(),
+}));
+vi.mock("next/navigation", () => ({
+  useRouter: () => ({ back: nav.back, push: nav.push, replace: vi.fn() }),
+  usePathname: () => nav.pathname,
+  useSearchParams: () => nav.params,
+}));
+
+import { TRAIL_KEY } from "@/lib/trail";
+import type { Crumb } from "@/lib/where";
+import { BackLink, PageTrail } from "./BackLink";
+import { Breadcrumb } from "./Breadcrumb";
+import { NavTrailProvider, useCrumb } from "./NavTrail";
+
+const T: Crumb = { href: "/trades?day=2026-12-08&view=history", label: "Trades, Tue 8 Dec" };
+const P: Crumb = { href: "/positions/BAC/2026-12-18_P42", label: "BAC $42 put" };
+
+function seed(trail: Crumb[]) {
+  sessionStorage.setItem(TRAIL_KEY, JSON.stringify(trail));
+}
+
+// jsdom cannot navigate: stop a link's default action before it reaches the document (the links'
+// own handlers still run, so a Back through history is still seen).
+const stop = (e: Event) => e.preventDefault();
+afterEach(() => document.removeEventListener("click", stop, true));
+
+beforeEach(() => {
+  document.addEventListener("click", stop, true);
+  sessionStorage.clear();
+  nav.back.mockReset();
+  nav.pathname = "/stock/BAC";
+  nav.params = new URLSearchParams();
+});
+
+describe("BackLink", () => {
+  it("names the page under this one and goes back through history on a plain click", async () => {
+    seed([T, P]);
+    render(
+      <NavTrailProvider>
+        <BackLink />
+      </NavTrailProvider>,
+    );
+    const link = await screen.findByRole("link", { name: "Back to BAC $42 put" });
+    expect(link).toHaveAttribute("href", P.href);
+    fireEvent.click(link);
+    expect(nav.back).toHaveBeenCalledTimes(1);
+    expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toEqual([T, P, { href: "/stock/BAC", label: "BAC" }]);
+  });
+
+  it("leaves a modified click to the browser", async () => {
+    seed([T, P]);
+    render(
+      <NavTrailProvider>
+        <BackLink />
+      </NavTrailProvider>,
+    );
+    fireEvent.click(await screen.findByRole("link", { name: "Back to BAC $42 put" }), { metaKey: true });
+    expect(nav.back).not.toHaveBeenCalled();
+  });
+
+  it("with an empty trail falls back to the section parent and navigates", async () => {
+    nav.pathname = "/trades/7";
+    render(
+      <NavTrailProvider>
+        <BackLink />
+      </NavTrailProvider>,
+    );
+    const link = await screen.findByRole("link", { name: "Back to Trades" });
+    expect(link).toHaveAttribute("href", "/trades");
+    fireEvent.click(link);
+    expect(nav.back).not.toHaveBeenCalled();
+    await waitFor(() => expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toHaveLength(1));
+  });
+
+  it("drops a hostile stored entry and falls back", async () => {
+    seed([{ href: "//evil.example", label: "Trades" }]);
+    nav.pathname = "/news/BAC";
+    render(
+      <NavTrailProvider>
+        <BackLink />
+      </NavTrailProvider>,
+    );
+    expect(await screen.findByRole("link", { name: "Back to News" })).toHaveAttribute("href", "/news");
+  });
+
+  it("shows nothing on a top-level destination", () => {
+    nav.pathname = "/portfolio";
+    const { container } = render(
+      <NavTrailProvider>
+        <BackLink />
+      </NavTrailProvider>,
+    );
+    expect(container.querySelector("a")).toBeNull();
+  });
+});
+
+function Named() {
+  useCrumb("BAC proposal");
+  return <BackLink />;
+}
+
+describe("useCrumb", () => {
+  it("lets a page name its own entry", async () => {
+    nav.pathname = "/trades/7";
+    seed([T]);
+    render(
+      <NavTrailProvider>
+        <Named />
+      </NavTrailProvider>,
+    );
+    await waitFor(() =>
+      expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toEqual([T, { href: "/trades/7", label: "BAC proposal" }]),
+    );
+  });
+});
+
+describe("Breadcrumb", () => {
+  it("shows the path, this page last and not a link, only from 768px", async () => {
+    seed([T, P]);
+    render(
+      <NavTrailProvider>
+        <Breadcrumb />
+      </NavTrailProvider>,
+    );
+    const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
+    expect(crumbs).toHaveClass("hidden", "md:block");
+    expect(screen.getByRole("link", { name: "Trades, Tue 8 Dec" })).toHaveAttribute("href", T.href);
+    expect(screen.getByRole("link", { name: "BAC $42 put" })).toBeInTheDocument();
+    expect(screen.getByText("BAC")).toHaveAttribute("aria-current", "page");
+    expect(screen.queryByRole("link", { name: "BAC" })).toBeNull();
+  });
+
+  it("shows four crumbs at most, with an ellipsis for older ones", async () => {
+    seed([
+      { href: "/trades/1", label: "One" },
+      { href: "/trades/2", label: "Two" },
+      { href: "/trades/3", label: "Three" },
+      { href: "/trades/4", label: "Four" },
+      { href: "/trades/5", label: "Five" },
+    ]);
+    render(
+      <NavTrailProvider>
+        <Breadcrumb />
+      </NavTrailProvider>,
+    );
+    await screen.findByRole("navigation", { name: "Breadcrumb" });
+    expect(screen.getByText("Earlier pages")).toBeInTheDocument();
+    expect(screen.queryByRole("link", { name: "Two" })).toBeNull();
+    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["Three", "Four", "Five"]);
+  });
+
+  it("an earlier crumb navigates; only the one under the top uses history", async () => {
+    seed([T, P]);
+    render(
+      <NavTrailProvider>
+        <Breadcrumb />
+      </NavTrailProvider>,
+    );
+    fireEvent.click(await screen.findByRole("link", { name: "Trades, Tue 8 Dec" }));
+    expect(nav.back).not.toHaveBeenCalled();
+    fireEvent.click(screen.getByRole("link", { name: "BAC $42 put" }));
+    expect(nav.back).toHaveBeenCalledTimes(1);
+  });
+
+  it("PageTrail holds both", async () => {
+    seed([T, P]);
+    render(
+      <NavTrailProvider>
+        <PageTrail />
+      </NavTrailProvider>,
+    );
+    expect(await screen.findByRole("link", { name: "Back to BAC $42 put" })).toBeInTheDocument();
+    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toBeInTheDocument();
+  });
+});
diff --git a/web/components/nav/BackLink.tsx b/web/components/nav/BackLink.tsx
new file mode 100644
index 0000000..34b641a
--- /dev/null
+++ b/web/components/nav/BackLink.tsx
@@ -0,0 +1,66 @@
+"use client";
+
+import clsx from "clsx";
+import { ChevronLeft } from "lucide-react";
+import Link from "next/link";
+import { usePathname, useRouter } from "next/navigation";
+import { useHydrated } from "@/lib/useHydrated";
+import { type Crumb, fallbackFor, pathOf } from "@/lib/where";
+import { Breadcrumb } from "./Breadcrumb";
+import { isPlainClick } from "./click";
+import { useTrail } from "./NavTrail";
+
+/**
+ * Where Back goes from this page: the trail's entry under this page once the page is the top of the
+ * trail (after hydration), else the section parent of spec 6.1. `underTop` says the target is the
+ * page the browser's own history holds just before this one.
+ */
+export function useBackTarget(): { target: Crumb | null; underTop: boolean } {
+  const { trail } = useTrail();
+  const pathname = usePathname();
+  const hydrated = useHydrated();
+  const top = trail[trail.length - 1];
+  if (hydrated && trail.length >= 2 && top && pathOf(top.href) === pathname) {
+    return { target: trail[trail.length - 2], underTop: true };
+  }
+  return { target: fallbackFor(pathname), underTop: false };
+}
+
+const BACK =
+  "inline-flex min-h-11 items-center gap-1 text-[0.8125rem] font-semibold text-content underline-offset-2 hover:underline md:min-h-8";
+
+/**
+ * "Back to <where you were>". A real link (a new tab works); a plain click on the page just before
+ * this one in the trail goes back through the browser's history, so scroll and the page's own state
+ * come back with it. Nothing on a top-level destination.
+ */
+export function BackLink({ className }: { className?: string }) {
+  const router = useRouter();
+  const { target, underTop } = useBackTarget();
+  if (!target) return null;
+  return (
+    <Link
+      href={target.href}
+      className={clsx(BACK, className)}
+      onClick={(e) => {
+        if (underTop && isPlainClick(e)) {
+          e.preventDefault();
+          router.back();
+        }
+      }}
+    >
+      <ChevronLeft size={16} aria-hidden="true" />
+      Back to {target.label}
+    </Link>
+  );
+}
+
+/** The page's way back: the BackLink everywhere, and from 768px the breadcrumb beside it. */
+export function PageTrail({ className }: { className?: string }) {
+  return (
+    <div className={clsx("flex flex-wrap items-center gap-x-4", className)}>
+      <BackLink />
+      <Breadcrumb />
+    </div>
+  );
+}
diff --git a/web/components/nav/Breadcrumb.tsx b/web/components/nav/Breadcrumb.tsx
new file mode 100644
index 0000000..3313884
--- /dev/null
+++ b/web/components/nav/Breadcrumb.tsx
@@ -0,0 +1,65 @@
+"use client";
+
+import { ChevronRight } from "lucide-react";
+import Link from "next/link";
+import { usePathname, useRouter } from "next/navigation";
+import { useHydrated } from "@/lib/useHydrated";
+import { pathOf } from "@/lib/where";
+import { isPlainClick } from "./click";
+import { useTrail } from "./NavTrail";
+
+export const CRUMBS_SHOWN = 4;
+
+/**
+ * The trail as a path, from 768px up: earlier pages as links, this page last and not a link, at most
+ * four with an ellipsis for older ones. Nothing until the trail holds a page before this one.
+ */
+export function Breadcrumb() {
+  const { trail } = useTrail();
+  const pathname = usePathname();
+  const router = useRouter();
+  const hydrated = useHydrated();
+  const top = trail[trail.length - 1];
+  if (!hydrated || trail.length < 2 || !top || pathOf(top.href) !== pathname) return null;
+  const shown = trail.slice(-CRUMBS_SHOWN);
+  const older = trail.length > CRUMBS_SHOWN;
+  return (
+    <nav aria-label="Breadcrumb" className="hidden md:block">
+      <ol className="flex flex-wrap items-center gap-x-1 text-[0.8125rem] text-muted">
+        {older && (
+          <li className="flex items-center">
+            <span aria-hidden="true">…</span>
+            <span className="sr-only">Earlier pages</span>
+          </li>
+        )}
+        {shown.map((c, i) => {
+          const last = i === shown.length - 1;
+          const underTop = i === shown.length - 2;
+          return (
+            <li key={c.href} className="flex items-center gap-1">
+              {(i > 0 || older) && <ChevronRight size={14} aria-hidden="true" />}
+              {last ? (
+                <span aria-current="page" className="font-semibold text-content">
+                  {c.label}
+                </span>
+              ) : (
+                <Link
+                  href={c.href}
+                  className="inline-flex min-h-8 items-center font-semibold text-content underline underline-offset-2"
+                  onClick={(e) => {
+                    if (underTop && isPlainClick(e)) {
+                      e.preventDefault();
+                      router.back();
+                    }
+                  }}
+                >
+                  {c.label}
+                </Link>
+              )}
+            </li>
+          );
+        })}
+      </ol>
+    </nav>
+  );
+}
diff --git a/web/components/nav/NavTrail.tsx b/web/components/nav/NavTrail.tsx
new file mode 100644
index 0000000..76f65b7
--- /dev/null
+++ b/web/components/nav/NavTrail.tsx
@@ -0,0 +1,100 @@
+"use client";
+
+import { usePathname, useSearchParams } from "next/navigation";
+import { type ReactNode, Suspense, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
+import { TRAIL_KEY, readTrail, refineTop, stepTrail } from "@/lib/trail";
+import { type Crumb, labelFor } from "@/lib/where";
+
+type TrailValue = { trail: Crumb[]; refine: (pathname: string, label: string) => void };
+
+const TrailContext = createContext<TrailValue>({ trail: [], refine: () => {} });
+
+const WIDE = "(min-width: 768px)";
+
+function load(): Crumb[] {
+  try {
+    return readTrail(window.sessionStorage.getItem(TRAIL_KEY));
+  } catch {
+    return [];
+  }
+}
+
+function save(trail: Crumb[]): void {
+  try {
+    window.sessionStorage.setItem(TRAIL_KEY, JSON.stringify(trail));
+  } catch {
+    // Storage full or refused (a private window): the trail still works for this page's life.
+  }
+}
+
+/** Watches the route and reports each new address. In its own Suspense boundary (useSearchParams). */
+function Watcher({ onVisit }: { onVisit: (href: string) => void }) {
+  const pathname = usePathname();
+  const params = useSearchParams();
+  const qs = params.toString();
+  const href = qs ? `${pathname}?${qs}` : pathname;
+  useEffect(() => {
+    onVisit(href);
+  }, [href, onVisit]);
+  return null;
+}
+
+/**
+ * The trail of pages this tab has visited (lib/trail.ts), kept in sessionStorage under "trail" and
+ * mounted once in the root layout. The server render and the first paint have an empty trail; the
+ * first effect reads storage, so nothing differs at hydration. It never navigates: BackLink and
+ * Breadcrumb read it, and pages name themselves with useCrumb.
+ */
+export function NavTrailProvider({ children }: { children: ReactNode }) {
+  const [trail, setTrail] = useState<Crumb[]>([]);
+  const loaded = useRef(false);
+
+  const onVisit = useCallback((href: string) => {
+    const label = labelFor(href);
+    if (label === null) return; // not one of the console's addresses: leave the trail alone
+    const wide = typeof window.matchMedia === "function" && window.matchMedia(WIDE).matches;
+    // Storage is read once, outside the updater: React may run an updater twice.
+    const stored = loaded.current ? null : load();
+    loaded.current = true;
+    setTrail((prev) => {
+      const next = stepTrail(stored ?? prev, { href, label }, wide);
+      save(next);
+      return next;
+    });
+  }, []);
+
+  const refine = useCallback((pathname: string, label: string) => {
+    setTrail((prev) => {
+      const next = refineTop(prev, pathname, label);
+      if (next[next.length - 1]?.label === prev[prev.length - 1]?.label) return prev;
+      save(next);
+      return next;
+    });
+  }, []);
+
+  const value = useMemo(() => ({ trail, refine }), [trail, refine]);
+  return (
+    <TrailContext.Provider value={value}>
+      <Suspense fallback={null}>
+        <Watcher onVisit={onVisit} />
+      </Suspense>
+      {children}
+    </TrailContext.Provider>
+  );
+}
+
+export function useTrail(): TrailValue {
+  return useContext(TrailContext);
+}
+
+/**
+ * A page names its own trail entry once its data has loaded ("BAC proposal" for "/trades/7"). Null
+ * leaves the words lib/where.ts gave the address.
+ */
+export function useCrumb(label: string | null): void {
+  const { refine } = useTrail();
+  const pathname = usePathname();
+  useEffect(() => {
+    if (label) refine(pathname, label);
+  }, [label, pathname, refine]);
+}
diff --git a/web/components/nav/click.ts b/web/components/nav/click.ts
new file mode 100644
index 0000000..2832ade
--- /dev/null
+++ b/web/components/nav/click.ts
@@ -0,0 +1,6 @@
+import type { MouseEvent } from "react";
+
+/** A click the browser would treat as "open here": the only one Back may answer with history. */
+export function isPlainClick(e: MouseEvent): boolean {
+  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
+}
````

### P3

Task 7. Address state: `web/lib/useUrlState.ts`, `useUrlState.test.tsx`.

<!-- block P3 -->
````diff
diff --git a/web/lib/useUrlState.test.tsx b/web/lib/useUrlState.test.tsx
new file mode 100644
index 0000000..4b7ec4e
--- /dev/null
+++ b/web/lib/useUrlState.test.tsx
@@ -0,0 +1,60 @@
+import { act, renderHook } from "@testing-library/react";
+import { beforeEach, describe, expect, it, vi } from "vitest";
+
+const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn(), params: new URLSearchParams() }));
+vi.mock("next/navigation", () => ({
+  useRouter: () => ({ replace: nav.replace, push: nav.push }),
+  useSearchParams: () => nav.params,
+  usePathname: () => "/research",
+}));
+
+import { SYMBOL, useUrlState } from "./useUrlState";
+
+const LISTS = ["deep_value", "quality_growth"] as const;
+
+beforeEach(() => {
+  nav.replace.mockReset();
+  nav.push.mockReset();
+  nav.params = new URLSearchParams();
+});
+
+describe("useUrlState", () => {
+  it("is seeded from the address", () => {
+    nav.params = new URLSearchParams("list=quality_growth");
+    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("quality_growth");
+  });
+
+  it("reads a value off the list, or none, as the fallback", () => {
+    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("deep_value");
+    nav.params = new URLSearchParams("list=everything");
+    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("deep_value");
+  });
+
+  it("reads a symbol upper-cased, and refuses one that is not plausible", () => {
+    nav.params = new URLSearchParams("symbol=brk.b");
+    expect(renderHook(() => useUrlState("symbol", SYMBOL, "")).result.current[0]).toBe("BRK.B");
+    for (const bad of ["<script>", "TOOLONGSYMBOL", "A B", "%"]) {
+      nav.params = new URLSearchParams({ symbol: bad });
+      expect(renderHook(() => useUrlState("symbol", SYMBOL, "")).result.current[0]).toBe("");
+    }
+  });
+
+  it("writes with replace, keeping the other parameters, never push", () => {
+    nav.params = new URLSearchParams("view=campaigns");
+    const { result } = renderHook(() => useUrlState("list", LISTS, "deep_value"));
+    act(() => result.current[1]("quality_growth"));
+    expect(nav.replace).toHaveBeenCalledWith("/research?view=campaigns&list=quality_growth", { scroll: false });
+    expect(nav.push).not.toHaveBeenCalled();
+  });
+
+  it("setting the fallback or nothing removes the parameter", () => {
+    nav.params = new URLSearchParams("list=quality_growth");
+    const { result } = renderHook(() => useUrlState("list", LISTS, "deep_value"));
+    act(() => result.current[1]("deep_value"));
+    expect(nav.replace).toHaveBeenCalledWith("/research", { scroll: false });
+    nav.params = new URLSearchParams("symbol=BAC&view=campaigns");
+    const sym = renderHook(() => useUrlState("symbol", SYMBOL, ""));
+    act(() => sym.result.current[1](""));
+    expect(nav.replace).toHaveBeenLastCalledWith("/research?view=campaigns", { scroll: false });
+  });
+});
diff --git a/web/lib/useUrlState.ts b/web/lib/useUrlState.ts
new file mode 100644
index 0000000..e00735d
--- /dev/null
+++ b/web/lib/useUrlState.ts
@@ -0,0 +1,46 @@
+"use client";
+
+import { usePathname, useRouter, useSearchParams } from "next/navigation";
+import { useCallback } from "react";
+
+/** A plausible ticker (spec 2026-12-09 section 6.11). */
+export const SYMBOL = /^[A-Z0-9.\-]{1,10}$/;
+
+/**
+ * One piece of a page's state kept in the address, so Back (and a reload, and the trail) returns to
+ * it. It generalises useViewParam: `allowed` is a list of values, or a pattern a value is read
+ * upper-cased against (SYMBOL). A missing value, one off the list or one the pattern refuses reads as
+ * `fallback`. Setting writes with router.replace, never push, so a filter never fills the history
+ * (the trail replaces its top entry); setting the fallback, or "", removes the parameter. Every other
+ * parameter is kept. A page using this must render inside <Suspense> (Next's useSearchParams rule).
+ */
+export function useUrlState<T extends string>(
+  key: string,
+  allowed: readonly T[] | RegExp,
+  fallback: T,
+): [T, (value: T) => void] {
+  const params = useSearchParams();
+  const router = useRouter();
+  const pathname = usePathname();
+  const raw = params.get(key) ?? "";
+  let value: T = fallback;
+  if (allowed instanceof RegExp) {
+    const upper = raw.trim().toUpperCase();
+    if (upper !== "" && allowed.test(upper)) value = upper as T;
+  } else if ((allowed as readonly string[]).includes(raw)) {
+    value = raw as T;
+  }
+
+  const set = useCallback(
+    (v: T) => {
+      const next = new URLSearchParams(params.toString());
+      if (v === fallback || v === "") next.delete(key);
+      else next.set(key, v);
+      const qs = next.toString();
+      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
+    },
+    [params, router, pathname, key, fallback],
+  );
+
+  return [value, set];
+}
````

### P4

Task 12. The link pieces, NameLinks and the nesting helper: `web/components/nav/links.tsx`, `links.test.tsx`, `NameLinks.tsx`, `NameLinks.test.tsx`, `web/lib/test-nesting.ts`. Needs P1.

<!-- block P4 -->
````diff
diff --git a/web/components/nav/NameLinks.test.tsx b/web/components/nav/NameLinks.test.tsx
new file mode 100644
index 0000000..9314110
--- /dev/null
+++ b/web/components/nav/NameLinks.test.tsx
@@ -0,0 +1,87 @@
+import { screen, waitFor } from "@testing-library/react";
+import { describe, expect, it } from "vitest";
+import { renderWithQuery } from "@/lib/test-query";
+import { NameLinks } from "./NameLinks";
+
+const NOW = "2026-12-09T15:00:00Z";
+const positions = (underlyings: string[], source = "monitor") => ({
+  as_of: NOW,
+  source,
+  degraded: false,
+  groups: underlyings.map((u) => ({ as_of: NOW, underlying: u, stock: null, options: [] })),
+});
+const campaigns = (n: number) => ({
+  as_of: NOW,
+  campaigns: Array.from({ length: n }, (_, i) => ({ campaign_id: `c${i}`, symbol: "BAC" })),
+});
+const value = (file: boolean, available = true) => ({
+  as_of: NOW,
+  available,
+  symbol: "BAC",
+  computed: "stored",
+  file: file ? { symbol: "BAC" } : null,
+});
+const never = new Promise(() => {});
+
+const labels = () => screen.getAllByRole("listitem").map((li) => li.textContent);
+
+describe("NameLinks", () => {
+  it("shows every pill for a held name with a wheel and a value file", async () => {
+    renderWithQuery(<NameLinks symbol="bac" />, {
+      "/portfolio/positions": positions(["BAC"]),
+      "/portfolio/campaigns?symbol=BAC": campaigns(1),
+      "/value/BAC": value(true),
+    });
+    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]));
+    expect(screen.getByRole("navigation", { name: "BAC pages" })).toBeInTheDocument();
+    expect(screen.getByRole("link", { name: "Your positions" })).toHaveAttribute("href", "/portfolio?q=BAC");
+    expect(screen.getByRole("link", { name: "The wheel" })).toHaveAttribute("href", "/portfolio?view=campaigns&symbol=BAC");
+    expect(screen.getByRole("link", { name: "Value file" })).toHaveAttribute("href", "/stock/BAC#value-block-BAC");
+    expect(screen.getByRole("link", { name: "Ledger" })).toHaveAttribute("href", "/ledger/ticker/BAC");
+    expect(screen.getByRole("link", { name: "News" })).toHaveAttribute("href", "/news/BAC");
+  });
+
+  it("hides what a name not held has no use for", async () => {
+    renderWithQuery(<NameLinks symbol="BAC" />, {
+      "/portfolio/positions": positions(["NVDA"]),
+      "/portfolio/campaigns?symbol=BAC": campaigns(0),
+      "/value/BAC": value(false),
+    });
+    await waitFor(() => expect(labels()).toEqual(["Stock", "Ledger", "News"]));
+  });
+
+  it("shows a pill whose read has not answered", () => {
+    renderWithQuery(<NameLinks symbol="BAC" />, {
+      "/portfolio/positions": never,
+      "/portfolio/campaigns?symbol=BAC": never,
+      "/value/BAC": never,
+    });
+    expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]);
+  });
+
+  it("shows a pill whose read failed (unknown is never none)", async () => {
+    renderWithQuery(<NameLinks symbol="BAC" />, {});
+    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]));
+  });
+
+  it("an unreadable book or no snapshot still offers the pill", async () => {
+    renderWithQuery(<NameLinks symbol="BAC" />, {
+      "/portfolio/positions": positions([], "none"),
+      "/portfolio/campaigns?symbol=BAC": campaigns(0),
+      "/value/BAC": value(false, false),
+    });
+    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "Value file", "Ledger", "News"]));
+  });
+
+  it("the page you are on is plain text, and extra pills lead", async () => {
+    renderWithQuery(<NameLinks symbol="BAC" current="news" extra={[{ label: "Position", href: "/positions/BAC/shares" }]} />, {
+      "/portfolio/positions": positions(["BAC"]),
+      "/portfolio/campaigns?symbol=BAC": campaigns(0),
+      "/value/BAC": value(false),
+    });
+    await waitFor(() => expect(labels()).toEqual(["Position", "Stock", "Your positions", "Ledger", "News"]));
+    expect(screen.queryByRole("link", { name: "News" })).toBeNull();
+    expect(screen.getByText("News")).toHaveAttribute("aria-current", "page");
+    expect(screen.getByRole("link", { name: "Position" })).toHaveAttribute("href", "/positions/BAC/shares");
+  });
+});
diff --git a/web/components/nav/NameLinks.tsx b/web/components/nav/NameLinks.tsx
new file mode 100644
index 0000000..56501da
--- /dev/null
+++ b/web/components/nav/NameLinks.tsx
@@ -0,0 +1,90 @@
+"use client";
+
+import clsx from "clsx";
+import { useQuery } from "@tanstack/react-query";
+import Link from "next/link";
+import type { CampaignsResponse, PositionsResponse } from "@/components/portfolio/types";
+import type { ValueTicker } from "@/features/stock-value/types";
+import { apiFetch } from "@/lib/api";
+import { tickerHref } from "./links";
+
+export type NamePage = "stock" | "positions" | "wheel" | "value" | "ledger" | "news";
+
+type Pill = { key: NamePage | string; label: string; href: string };
+
+const PILL =
+  "inline-flex min-h-11 items-center rounded-full bg-sunk px-3.5 text-sm font-semibold text-content hover:bg-sunk-deep md:min-h-8";
+const HERE = "inline-flex min-h-11 items-center px-1.5 text-sm font-semibold text-muted md:min-h-8";
+
+/**
+ * One row of pills to every other page about a name (spec 2026-12-09 section 6.9): Stock, Your
+ * positions, The wheel, Value file, Ledger, News. A pill the name has no use for is hidden; one whose
+ * read has not answered or failed is shown, because its destination is right either way (unknown is
+ * never none). The page you are on is plain text marked current. The reads are the ones Home,
+ * Portfolio and the stock page already make, under the same query keys; no new endpoint.
+ */
+export function NameLinks({
+  symbol,
+  current,
+  extra = [],
+}: {
+  symbol: string;
+  current?: NamePage;
+  /** Pills for this page's own things, first in the row (a proposal's Position). */
+  extra?: { label: string; href: string }[];
+}) {
+  const sym = symbol.toUpperCase();
+  const enc = encodeURIComponent(sym);
+
+  const positions = useQuery({
+    queryKey: ["portfolio", "positions"],
+    queryFn: () => apiFetch<PositionsResponse>("/portfolio/positions"),
+    refetchInterval: 60_000,
+  });
+  const campaigns = useQuery({
+    queryKey: ["portfolio", "campaigns", "", sym],
+    queryFn: () => apiFetch<CampaignsResponse>(`/portfolio/campaigns?symbol=${enc}`),
+    refetchInterval: 30_000,
+  });
+  const value = useQuery({
+    queryKey: ["value", "ticker", sym],
+    queryFn: () => apiFetch<ValueTicker>(`/value/${enc}`),
+  });
+
+  const held =
+    !positions.data ||
+    positions.data.source === "none" ||
+    positions.data.groups.some((g) => g.underlying.toUpperCase() === sym);
+  const wheel = !campaigns.data || campaigns.data.campaigns.length > 0;
+  const filed = !value.data || !value.data.available || value.data.file != null;
+
+  const pills: Pill[] = [
+    ...extra.map((e) => ({ key: `extra:${e.label}`, ...e })),
+    { key: "stock", label: "Stock", href: tickerHref(sym) },
+    ...(held ? [{ key: "positions", label: "Your positions", href: `/portfolio?q=${enc}` }] : []),
+    ...(wheel ? [{ key: "wheel", label: "The wheel", href: `/portfolio?view=campaigns&symbol=${enc}` }] : []),
+    ...(filed ? [{ key: "value", label: "Value file", href: tickerHref(sym, "value") }] : []),
+    { key: "ledger", label: "Ledger", href: tickerHref(sym, "ledger") },
+    { key: "news", label: "News", href: tickerHref(sym, "news") },
+  ];
+
+  return (
+    <nav aria-label={`${sym} pages`}>
+      <ul className="flex flex-wrap items-center gap-2">
+        {pills.map((p) => (
+          <li key={p.key}>
+            {p.key === current ? (
+              <span aria-current="page" className={HERE}>
+                {p.label}
+              </span>
+            ) : (
+              <Link href={p.href} className={clsx(PILL)}>
+                {p.label}
+              </Link>
+            )}
+          </li>
+        ))}
+      </ul>
+    </nav>
+  );
+}
diff --git a/web/components/nav/links.test.tsx b/web/components/nav/links.test.tsx
new file mode 100644
index 0000000..9f0d541
--- /dev/null
+++ b/web/components/nav/links.test.tsx
@@ -0,0 +1,88 @@
+import { render, screen } from "@testing-library/react";
+import Link from "next/link";
+import { describe, expect, it } from "vitest";
+import { optionSlug } from "@/features/home/positions";
+import { expectNoNestedInteractive } from "@/lib/test-nesting";
+import { ContractLink, DayLink, ProposalLink, TickerLink, tickerHref } from "./links";
+
+describe("TickerLink", () => {
+  it("a bare symbol is the stock page, underlined", () => {
+    render(<TickerLink symbol="bac" />);
+    const a = screen.getByRole("link", { name: "BAC" });
+    expect(a).toHaveAttribute("href", "/stock/BAC");
+    expect(a.className).toContain("underline");
+  });
+  it("names a destination that is not the stock page", () => {
+    render(
+      <>
+        <TickerLink symbol="BAC" to="news" />
+        <TickerLink symbol="BAC" to="ledger" />
+        <TickerLink symbol="BAC" to="value" />
+      </>,
+    );
+    expect(screen.getByRole("link", { name: "BAC news" })).toHaveAttribute("href", "/news/BAC");
+    expect(screen.getByRole("link", { name: "BAC in the ledger" })).toHaveAttribute("href", "/ledger/ticker/BAC");
+    expect(screen.getByRole("link", { name: "BAC" })).toHaveAttribute("href", "/stock/BAC#value-block-BAC");
+  });
+  it("encodes a symbol", () => {
+    expect(tickerHref("brk/b")).toBe("/stock/BRK%2FB");
+  });
+});
+
+describe("ContractLink", () => {
+  it("builds the address optionSlug builds, and words the contract", () => {
+    render(<ContractLink underlying="BAC" expiry="2026-12-18" right="P" strike={42} />);
+    expect(screen.getByRole("link", { name: "BAC $42 put" })).toHaveAttribute(
+      "href",
+      `/positions/BAC/${optionSlug("2026-12-18", "P", 42)}`,
+    );
+  });
+});
+
+describe("ProposalLink", () => {
+  it("is worded Proposal and may carry Trades' return query", () => {
+    render(
+      <>
+        <ProposalLink approvalId={7} />
+        <ProposalLink approvalId={8} query="view=history&day=2026-12-08">
+          Proposal 8
+        </ProposalLink>
+      </>,
+    );
+    expect(screen.getByRole("link", { name: "Proposal" })).toHaveAttribute("href", "/trades/7");
+    expect(screen.getByRole("link", { name: "Proposal 8" })).toHaveAttribute("href", "/trades/8?view=history&day=2026-12-08");
+  });
+});
+
+describe("DayLink", () => {
+  it("opens the day in History, and leaves a non-day as text", () => {
+    render(
+      <>
+        <DayLink date="2026-12-08" />
+        <DayLink date="soon" />
+      </>,
+    );
+    expect(screen.getByRole("link", { name: "Tue 8 Dec" })).toHaveAttribute("href", "/trades?view=history&day=2026-12-08");
+    expect(screen.getByText("soon").tagName).toBe("SPAN");
+  });
+});
+
+describe("expectNoNestedInteractive", () => {
+  it("passes siblings and catches a link inside a link", () => {
+    const ok = render(
+      <div>
+        <TickerLink symbol="BAC" /> <ProposalLink approvalId={1} />
+      </div>,
+    );
+    expectNoNestedInteractive(ok.container);
+    ok.unmount();
+    const bad = render(
+      <Link href="/trades/1">
+        <span>
+          <button type="button">x</button>
+        </span>
+      </Link>,
+    );
+    expect(() => expectNoNestedInteractive(bad.container)).toThrow();
+  });
+});
diff --git a/web/components/nav/links.tsx b/web/components/nav/links.tsx
new file mode 100644
index 0000000..b615d2b
--- /dev/null
+++ b/web/components/nav/links.tsx
@@ -0,0 +1,120 @@
+import clsx from "clsx";
+import Link from "next/link";
+import type { ReactNode } from "react";
+import { optionSlug } from "@/features/home/positions";
+import { dayWords } from "@/lib/where";
+
+/**
+ * The link pieces of spec 2026-12-09 section 6.8: wherever a name, a contract, a proposal or a day
+ * that has a page is shown, it is one of these. Plain next/link; none sets state (the trail watches
+ * the route). A row that is itself a link holds none of them (rule R1).
+ */
+
+/** An inline text link: always underlined, so it never looks like text until hover (6.5 item 5). */
+export const TEXT_LINK = "font-semibold text-content underline decoration-1 underline-offset-2";
+/** A 44px target on a phone, the text's own height from 768px. */
+const TARGET = "inline-flex min-h-11 items-center md:min-h-0";
+
+export type TickerTarget = "stock" | "news" | "ledger" | "value";
+
+const enc = (s: string) => encodeURIComponent(s.toUpperCase());
+
+export function tickerHref(symbol: string, to: TickerTarget = "stock"): string {
+  const s = enc(symbol);
+  if (to === "news") return `/news/${s}`;
+  if (to === "ledger") return `/ledger/ticker/${s}`;
+  if (to === "value") return `/stock/${s}#value-block-${s}`;
+  return `/stock/${s}`;
+}
+
+const NAMED: Partial<Record<TickerTarget, (s: string) => string>> = {
+  news: (s) => `${s} news`,
+  ledger: (s) => `${s} in the ledger`,
+};
+
+/** A symbol, linked to its stock page by default; another destination is named in its accessible name. */
+export function TickerLink({
+  symbol,
+  to = "stock",
+  className,
+  children,
+}: {
+  symbol: string;
+  to?: TickerTarget;
+  className?: string;
+  children?: ReactNode;
+}) {
+  const upper = symbol.toUpperCase();
+  const name = NAMED[to]?.(upper);
+  return (
+    <Link href={tickerHref(upper, to)} aria-label={name} className={clsx(TEXT_LINK, TARGET, className)}>
+      {children ?? upper}
+    </Link>
+  );
+}
+
+export function contractHref(underlying: string, expiry: string, right: string, strike: number): string {
+  return `/positions/${encodeURIComponent(underlying)}/${optionSlug(expiry, right, strike)}`;
+}
+
+export function contractWords(underlying: string, right: string, strike: number): string {
+  return `${underlying} $${strike} ${right === "P" ? "put" : "call"}`;
+}
+
+/** One option contract's position page (the address optionSlug builds). */
+export function ContractLink({
+  underlying,
+  expiry,
+  right,
+  strike,
+  className,
+  children,
+}: {
+  underlying: string;
+  expiry: string;
+  right: "C" | "P";
+  strike: number;
+  className?: string;
+  children?: ReactNode;
+}) {
+  return (
+    <Link href={contractHref(underlying, expiry, right, strike)} className={clsx(TEXT_LINK, TARGET, className)}>
+      {children ?? contractWords(underlying, right, strike)}
+    </Link>
+  );
+}
+
+/** A proposal's page, worded "Proposal" (it was "Details"). `query` carries Trades' return view while it lasts. */
+export function ProposalLink({
+  approvalId,
+  query,
+  className,
+  children,
+}: {
+  approvalId: number;
+  query?: string;
+  className?: string;
+  children?: ReactNode;
+}) {
+  const href = query ? `/trades/${approvalId}?${query}` : `/trades/${approvalId}`;
+  return (
+    <Link href={href} className={clsx(TEXT_LINK, TARGET, className)}>
+      {children ?? "Proposal"}
+    </Link>
+  );
+}
+
+export function dayHref(date: string): string {
+  return `/trades?view=history&day=${date}`;
+}
+
+/** A day's trades on Trades, History. Text that is not a calendar day stays text. */
+export function DayLink({ date, className, children }: { date: string; className?: string; children?: ReactNode }) {
+  const words = dayWords(date);
+  if (words === null) return <span className={className}>{children ?? date}</span>;
+  return (
+    <Link href={dayHref(date)} className={clsx(TEXT_LINK, TARGET, className)}>
+      {children ?? words}
+    </Link>
+  );
+}
diff --git a/web/lib/test-nesting.ts b/web/lib/test-nesting.ts
new file mode 100644
index 0000000..23a786d
--- /dev/null
+++ b/web/lib/test-nesting.ts
@@ -0,0 +1,12 @@
+import { expect } from "vitest";
+
+const INTERACTIVE = "a[href], button, input, select, textarea, [role='button'], [role='link'], [tabindex]:not([tabindex='-1'])";
+
+/**
+ * Fails when an interactive element sits inside another (a link in a link, a button in a link):
+ * invalid HTML and a trap for a screen reader (spec 2026-12-09 rule R1). Run it on every row surface.
+ */
+export function expectNoNestedInteractive(container: ParentNode): void {
+  const nested = [...container.querySelectorAll(INTERACTIVE)].filter((el) => el.parentElement?.closest(INTERACTIVE));
+  expect(nested.map((el) => el.outerHTML.slice(0, 120))).toEqual([]);
+}
````

### P5

Task 27. The glossary: `web/features/explain/glossary.ts`, `glossary.test.ts`.

<!-- block P5 -->
````diff
diff --git a/web/features/explain/glossary.test.ts b/web/features/explain/glossary.test.ts
new file mode 100644
index 0000000..4ba4cbf
--- /dev/null
+++ b/web/features/explain/glossary.test.ts
@@ -0,0 +1,48 @@
+import { readFileSync, readdirSync, statSync } from "node:fs";
+import { join, resolve } from "node:path";
+import { describe, expect, it } from "vitest";
+import { GLOSSARY, glossaryEntry, glossaryHref } from "./glossary";
+
+const WEB = resolve(__dirname, "../..");
+const BANNED = /\b(seamless|robust|unlock|elevate)/i;
+
+function sources(dir: string): string[] {
+  return readdirSync(dir).flatMap((name) => {
+    const path = join(dir, name);
+    if (statSync(path).isDirectory()) return sources(path);
+    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
+  });
+}
+
+describe("the glossary's own rules (spec 2026-12-09 section 8.3)", () => {
+  it.each(GLOSSARY.map((e) => [e.slug, e] as const))("%s", (_, e) => {
+    expect(e.slug).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/);
+    expect(e.label.trim()).not.toBe("");
+    expect(e.source.trim()).not.toBe("");
+    const words = [e.label, e.aka ?? "", e.short, e.long ?? ""].join(" ");
+    expect(words).not.toMatch(/\u2014/);
+    expect(words).not.toMatch(BANNED);
+    expect(e.short.trim().split(/\s+/).length).toBeLessThanOrEqual(30);
+  });
+
+  it("slugs are unique", () => {
+    const slugs = GLOSSARY.map((e) => e.slug);
+    expect(new Set(slugs).size).toBe(slugs.length);
+  });
+
+  it("finds an entry and its anchor", () => {
+    expect(glossaryEntry("drawdown")?.label).toBe("Fall from its high");
+    expect(glossaryEntry("nothing")).toBeUndefined();
+    expect(glossaryHref("drawdown")).toBe("/explain#term-drawdown");
+  });
+
+  it("every Term the code uses has an entry", () => {
+    const used = new Set<string>();
+    for (const dir of ["app", "components", "features"]) {
+      for (const file of sources(join(WEB, dir))) {
+        for (const m of readFileSync(file, "utf8").matchAll(/<Term\b[^>]*?\bslug="([^"]+)"/g)) used.add(m[1]);
+      }
+    }
+    expect([...used].filter((slug) => glossaryEntry(slug) === undefined)).toEqual([]);
+  });
+});
diff --git a/web/features/explain/glossary.ts b/web/features/explain/glossary.ts
new file mode 100644
index 0000000..c8bcbb3
--- /dev/null
+++ b/web/features/explain/glossary.ts
@@ -0,0 +1,314 @@
+/**
+ * What the console's terms mean, written once (spec 2026-12-09 section 8.5). A `Term` reads `short`
+ * by slug; the Glossary card on How it works renders the lot. Every entry names its `source` (a
+ * file:line or a doc) for whoever keeps it true: a wrong risk explanation is worse than none, so a
+ * term with no traced meaning has no entry (section 8.6). `short` is one sentence of at most 30
+ * words; `aka` is what the system or IBKR calls it. glossary.test.ts holds the rules.
+ */
+export type GlossaryEntry = {
+  slug: string;
+  label: string;
+  aka?: string;
+  short: string;
+  long?: string;
+  source: string;
+};
+
+export const GLOSSARY: readonly GlossaryEntry[] = [
+  // Account and the market comparison
+  {
+    slug: "mandate",
+    label: "Against the market",
+    aka: "the mandate",
+    short:
+      "Two promises measured against a half S&P 500, half Nasdaq-100 mix: do not swing more than it, and do not fall much further than it.",
+    source: "src/reporting/scoreboard.py:14-17,244-266",
+  },
+  {
+    slug: "benchmark",
+    label: "50/50 mix",
+    aka: "the 50/50 SPY and QQQ benchmark",
+    short: "Half SPY (an S&P 500 fund) and half QQQ (a Nasdaq-100 fund), used as the yardstick for the account.",
+    source: "src/reporting/scoreboard.py:12-13",
+  },
+  {
+    slug: "run",
+    label: "Run",
+    aka: "Run 2",
+    short: "A run is a period of the account under one set of rules. Run 2 began when the account restarted from cash.",
+    source: "CLAUDE.md, the docs/runs/ row",
+  },
+  {
+    slug: "net-liquidation",
+    label: "Net liquidation",
+    aka: "NLV",
+    short: "What the account would be worth if everything were sold at current prices, cash included. IBKR's figure.",
+    source: "src/api/routers/portfolio.py:226",
+  },
+  {
+    slug: "drawdown",
+    label: "Fall from its high",
+    aka: "drawdown",
+    short: "How far the account is below its highest value of this period, right now.",
+    source: "src/reporting/scoreboard.py:228-234",
+  },
+  {
+    slug: "beta",
+    label: "Beta",
+    aka: "beta",
+    short: "How much the account tends to move when the 50/50 mix moves. 1.0 is as much; below 1.0 is calmer.",
+    source: "src/reporting/scoreboard.py:252-258",
+  },
+  {
+    slug: "excess-return",
+    label: "Ahead or behind",
+    aka: "excess return",
+    short: "The account's return minus the 50/50 mix's return, in percentage points. Positive means ahead.",
+    source: "src/reporting/scoreboard.py:8-11",
+  },
+  // Risk limits
+  {
+    slug: "risk-limits",
+    label: "Market-fall limit",
+    aka: "envelope enforce",
+    short:
+      "Caps how much a sudden 10% market fall could cost. When active, a new put that would break the cap is made smaller or refused.",
+    source: "SETUP.md:2300-2307",
+  },
+  {
+    slug: "slow-loss-brake",
+    label: "Slow loss brake",
+    aka: "slow breaker",
+    short:
+      "If the account falls a set share below its recent high, the budget for new puts is cut and the spreads book opens nothing. Only you can reset it.",
+    source: "SETUP.md:2359-2370",
+  },
+  {
+    slug: "stacking-limit",
+    label: "Stacking limit",
+    aka: "stacking rule",
+    short:
+      "Stops puts piling up on one stock: halves or blocks a new put when that name already has a near-dated, in-the-money or deeply losing position.",
+    source: "SETUP.md:2411-2418",
+  },
+  {
+    slug: "tech-cap",
+    label: "Tech cap",
+    aka: "group cap",
+    short: "Keeps tech-linked shares and puts under a set share of the account before another tech put. 3x funds count triple.",
+    source: "SETUP.md:2407-2411",
+  },
+  {
+    slug: "repair-suggestions",
+    label: "Risk-reduction suggestions",
+    aka: "repair proposals",
+    short:
+      "Each evening the system may suggest ways to lower risk, such as selling a call on shares or trimming. Nothing happens unless you tap.",
+    source: "SETUP.md:2481-2494",
+  },
+  {
+    slug: "index-put-insurance",
+    label: "Index put insurance",
+    aka: "hedge bridge",
+    short: "In the practice account only, the system may buy index puts as insurance while the risk limits tighten.",
+    source: "SETUP.md:2326-2333; CLAUDE.md, the hedge fence",
+  },
+  {
+    slug: "leveraged-fund-puts",
+    label: "Puts on 3x funds",
+    aka: "leveraged sleeve",
+    short: "Off unless turned on. Allows small puts on 3x funds (TQQQ, SOXL) after a pullback signal. More risk, not less.",
+    source: "SETUP.md:2379-2391",
+  },
+  {
+    slug: "leveraged-entry-signal",
+    label: "Leveraged entry signal",
+    aka: "LES",
+    short:
+      "In the practice account only, the system buys and sells shares of 3x funds (TQQQ, SOXL) by itself on a trend signal. More risk, not less.",
+    source: "SETUP.md:2499-2510",
+  },
+  {
+    slug: "recording-only",
+    label: "Recording only",
+    aka: "record",
+    short: "The rule measures and logs what it would have done, but changes nothing yet.",
+    source: "SETUP.md:2285-2310",
+  },
+  {
+    slug: "regime",
+    label: "Market regime",
+    aka: "Normal, Cautious, Stressed, Crisis",
+    short: "The system's read of market stress, from the VIX and price trends. Above Normal, it opens fewer and smaller new puts.",
+    source: "src/analytics/regime.py:1-22; web/features/market/market.ts:9-16",
+  },
+  {
+    slug: "risk-envelope",
+    label: "Risk envelope",
+    short: "Limits on how much a market fall could cost the account.",
+    source: "SETUP.md:2285-2291",
+  },
+  {
+    slug: "s10-gross",
+    label: "S10 gross",
+    short:
+      "Estimated loss if the market drops 10% at once, as a share of the account, with no credit for options you hold long.",
+    source: "src/analytics/shock.py:220-236; CLAUDE.md, hard line 9",
+  },
+  {
+    slug: "stock-exposure",
+    label: "Stock exposure",
+    aka: "U_ew",
+    short: "Shares you hold or could be made to buy, with 3x funds counted triple, as a multiple of the account.",
+    source: "SETUP.md:2285-2291",
+  },
+  {
+    slug: "glide",
+    label: "Glide",
+    aka: "Glide week 3 of 13",
+    short: "The limits tighten a little each week until they reach the target.",
+    source: "SETUP.md:2292-2295,2326-2329",
+  },
+  // Trading words
+  {
+    slug: "csp",
+    label: "Cash-secured put",
+    aka: "CSP",
+    short: "You are paid now to agree to buy 100 shares per contract at a set price, with that cash set aside.",
+    source: "web/features/home/proposal.ts:66-68",
+  },
+  {
+    slug: "cc",
+    label: "Covered call",
+    aka: "CC",
+    short: "You are paid now to agree to sell 100 shares you own at a set price.",
+    source: "web/lib/strategy.ts",
+  },
+  {
+    slug: "credit-spread",
+    label: "Credit spread",
+    short:
+      "A separate system sells one SPY option and buys another each day, the bought one capping the loss. Practice account only.",
+    source: "CLAUDE.md, the spreads fence",
+  },
+  {
+    slug: "assignment-likely",
+    label: "Assignment likely",
+    short:
+      "A sold option deep in the money and close to expiry, so you may be made to buy (a put) or sell (a call) the shares.",
+    source: "src/common/assignment_risk.py:30-51",
+  },
+  {
+    slug: "moneyness",
+    label: "In, at or out of the money",
+    short:
+      "In the money: the stock is past your strike (below it for a put, above it for a call). At the money: very close to it.",
+    source: "src/api/routers/portfolio.py:69,163-178",
+  },
+  {
+    slug: "roll-alert",
+    label: "Roll alert",
+    short:
+      "The system's monitor flagged this option. Open it to see why and whether to roll it, meaning swap it for a later or different contract.",
+    source: "src/monitor/triggers.py",
+  },
+  {
+    slug: "open-pnl",
+    label: "Open P&L",
+    short: "What you would gain or lose by closing now at today's price. Not banked yet.",
+    source: "web/features/home/positions.ts:114",
+  },
+  {
+    slug: "net-delta",
+    label: "Net delta exposure",
+    short: "Roughly how much your holdings move with stock prices: +120 means about like owning 120 shares.",
+    source: "src/api/routers/portfolio.py:256-258",
+  },
+  {
+    slug: "campaign",
+    label: "Campaign",
+    aka: "the wheel on a name",
+    short: "One stock's whole wheel: the first put, any shares assigned, the calls sold on them, until it ends.",
+    source: "web/features/search/pages.ts:15",
+  },
+  {
+    slug: "adjusted-cost",
+    label: "Adjusted cost",
+    short: "Your share cost after subtracting the option premium collected on this name before you were assigned.",
+    source: "src/storage/campaigns.py:500-511",
+  },
+  {
+    slug: "iv-rank",
+    label: "IV rank",
+    short:
+      "Where this stock's implied volatility sits against its own history, 0 to 100. High means its options pay sellers more.",
+    source: "src/analytics/iv.py:30-108",
+  },
+  {
+    slug: "assessed-stages",
+    label: "Where a contract dropped out",
+    aka: "Filtered, Gate rejected, Below score floor, Lost dedupe, Capped out, Passed",
+    short:
+      "Where a contract dropped out: strategy screens, a safety rule, the minimum score, a better strike on the same name, the cap on new trades, or surfaced for you.",
+    source: "src/common/schemas.py:1098-1110",
+  },
+  // Account figures and the bot
+  {
+    slug: "put-cash",
+    label: "Cash set aside for puts",
+    aka: "Buying power used",
+    short: "Cash set aside for your short puts, as a share of IBKR's buying power. It is not IBKR's own margin-used figure.",
+    source: "src/api/routers/portfolio.py:250-263",
+  },
+  {
+    slug: "maintenance-margin",
+    label: "Maintenance margin",
+    short: "The minimum equity IBKR requires you to keep. IBKR's own figure.",
+    source: "IBKR's term, passed through (src/api/routers/portfolio.py:226-228)",
+  },
+  {
+    slug: "excess-liquidity",
+    label: "Excess liquidity",
+    short: "How far you are above that minimum. If it reaches zero, IBKR can begin closing positions.",
+    source: "IBKR's term, passed through",
+  },
+  {
+    slug: "autonomy",
+    label: "Autonomy",
+    aka: "Observe, Manual, Whitelist, Full",
+    short:
+      "How much the system may open without a tap, from Observe (nothing) to Full (anything that passes every check). Closing is a separate switch.",
+    source: "src/common/schemas.py:95-106",
+  },
+  {
+    slug: "paper",
+    label: "Paper",
+    short: "Practice trading with pretend money. Live is real money.",
+    source: "web/components/shell/BotCard.tsx",
+  },
+  {
+    slug: "halted",
+    label: "Wheel halted",
+    short: "No new cash-secured put or covered call orders are sent until you resume. Credit spreads have their own halt.",
+    source: "web/components/shell/HaltedBanner.tsx",
+  },
+  {
+    slug: "not-draining",
+    label: "Requests not picked up",
+    aka: "The trading service is not draining commands",
+    short: "Taps here wait until the trading service next checks.",
+    source: "src/api/routers/options.py:1260-1264",
+  },
+];
+
+const BY_SLUG = new Map(GLOSSARY.map((e) => [e.slug, e]));
+
+/** The entry for a slug, or undefined (glossary.test.ts fails any Term whose slug has none). */
+export function glossaryEntry(slug: string): GlossaryEntry | undefined {
+  return BY_SLUG.get(slug);
+}
+
+/** The anchor of a term on How it works. */
+export function glossaryHref(slug: string): string {
+  return `/explain#term-${slug}`;
+}
````
