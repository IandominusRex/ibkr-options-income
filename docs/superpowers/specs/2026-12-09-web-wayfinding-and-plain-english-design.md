# Design: web wayfinding, the Weekly candidates page, and plain-English labels

**Date:** 2026-12-09
**Status:** Revision 2, awaiting operator approval of the whole. Nothing is built; no code, config or DESIGN.md has
changed. The operator approved the four decisions in section 12 on 2026-12-09 and, in the same message, widened the
scope: navigation must go much deeper (every name, contract, proposal and day linked to its pages, and back retracing
any path). That is section 6.2 (rewritten) and 6.7 to 6.12 (new).
**Supersedes:** nothing. Extends `web/DESIGN.md` (ratified; the visual authority) and `web/CLAUDE.md` (layout and
invariants). Several rules in `web/DESIGN.md` change if this is approved (section 11 lists each).
**Size:** a project. Six phases (section 10), each shippable on its own.

---

## 1. Context and intent

The web console is well built at the component level: unknown is never zero, state is told in words, receipts never
overstate. Three things stop it feeling like a normal website to someone who has not built it.

1. **Moving around.** There is no shared "where am I, how do I get back". Each nested page hard-codes a back link to one
   parent whatever page you came from, one page has no back link at all, position pages highlight nothing in the rail or
   tab bar, and on a phone Research, News and search sit inside More, below three settings cards.
2. **The weekly scan is invisible.** The weekly screen for names worth adding to the universe (`src/community/`) writes a
   report to disk and a Telegram summary. The web shows none of it.
3. **The vocabulary is the system's own.** Home opens on "Mandate", "NLV return", "Breach: beta", "Protections",
   "envelope enforce", "LES". A layman cannot read the top third of the home page, and nothing links a term to an
   explanation. The one plain-English page (How it works) has a sentence that is now wrong.

4. **Depth (added by the operator after the first draft).** The pages are islands. On Trades, History for 8 December a
   BAC cash-secured put is a card whose only way out is "Details"; the ticker, the position, the stock page, the news and
   the ledger entry for the same thing are not linked, and the stock page does not mention that you have a put on it. The
   owner's example: from that put go to BAC the stock, and back to the put, and the same for value, growth, research,
   news, activity and home. I read that as a rule, not a list: wherever a name, a contract, a proposal or a day is
   shown, it is a link to its own page, every page about a name leads to every other page about that name, and back
   retraces the path actually taken, however long. This is the part of the spec I did not hand to the two audit agents;
   I read the link sites myself (section 6.10 is the inventory).

The owner asked for: (1) navigation as clear as a mainstream website, then deeper; (2) the weekly scan on a relevant page;
(3) vague labels explained, on hover or in a small line below. This spec answers all three. It changes no trading
behaviour.

## 2. How the findings were produced

Two independent, read-only audits ran over the same three questions: a Sonnet agent (xhigh, emphasis on breadth: every
route and every visible string) and an Opus agent (high, emphasis on judgement: the shape of the navigation, the scan
page, the 25 terms that matter most). Each cited `file:line` and marked each claim verified or inferred. I then
re-read the cited code for every claim this spec depends on.

**Agreed by both, independently** (high confidence): position pages have no current-nav item; back links are fixed to one
parent; Research and News are hidden on a phone; More has a duplicate row and opens on settings; a phone has no visible
search; ticker links look like text until hover; "Manual order" is a muted link missing from search; the refresh icon has
two meanings; there is no skip link; the tab labels are 11px against a 12px rule; Mandate and Protections are unreadable
to a layman; hover-only `title` text is not acceptable; there is no tooltip primitive and no glossary; the scan needs an
API file reader of its own and a child page of Research; a name added from the web skips the sector limit.

**Disagreements, resolved against the code:**

| Point | Resolution |
|---|---|
| Are stub "explained lines" a good pattern? Opus: the best in the console. Sonnet: nobody will find them. | Both right. `components/ui/Stub.tsx:46-54` makes an explained line a plain button with no cue. Keep the pattern, add the cue (section 8.3). |
| Does `FactCard` exist to reuse? `web/CLAUDE.md` and Opus say yes. | No. It is not in the code (grep finds nothing). `web/CLAUDE.md` is stale on it. Not used here. |
| Where does the Add action live: on the candidates page (Sonnet) or on Universe (Opus)? | On Universe, linked with `?add=`. Keeps the new page read-only and adds no command site (section 6.5). |
| Can the web add every name the scan proposes? Opus did not see the limit; Sonnet did. | No. `assert_known_symbol` (`src/api/deps.py:75-89`) returns 404 unless the symbol is in the research directory; the Sonnet agent's read-only lookup found XLE, GDX, IWM, SMH, TLT and ARKK absent from it. The API must say so per name (section 6.3). |
| Slow breaker, "Buying power used", autonomy wording. | Opus's are the better sourced and match `SETUP.md:2359-2370`, `portfolio.py:260-263` and `schemas.py:95-106`. Used. |
| Opus's idea of one page-level caption on What Claude knows: "nothing here changes a trade". | Rejected. That page's Regime and limits card shows limits that do change trades. Captions there are per card. |

**Found by one agent and checked by me:** the API treats an unknown option delta as zero in the account net delta
(`src/api/routers/portfolio.py:258`, `p.delta or 0.0`) while Portfolio's name card shows n/a for the same case. This breaks
the "unknown is never zero" rule. It is outside this spec's scope and is listed as a separate bug in section 12.

The raw audit reports are local scratch files and may be cleared; this spec carries every finding it relies on
(section 13 is the register).

## 3. Goals, non-goals, anti-goals

**Goals**
- G1. From any page, a first-time user can tell where they are, and get back to where they came from in one tap.
- G2. On a phone, every top-level destination, search and the bot's state are reachable in one tap from any page.
- G3. This week's scan results are readable on the web with the same honesty as the report, and a human can act on one
  through the existing, reviewed universe flow.
- G4. Every label a non-expert would not follow has a plain sentence, on tap and keyboard as well as hover, written once
  and checked by tests for length and banned words.
- G5. No explanation is wrong. A definition is written only after it is traced to code or docs.
- G6. **Back retraces the path.** From any page, Back goes to the page you came from, named, however many steps you have
  taken (Trades day, a put, its stock, a news brief, and back through each). On a desktop the path is shown as a
  breadcrumb.
- G7. **No dead ends, one tap across.** From any page about a name, every other page about that name (its stock page, your
  positions in it, its wheel, its value file, its ledger, its news) is at most one tap away. A symbol, a contract, a
  proposal or a day that has a page is a link wherever it is shown.

**Non-goals**
- Not a redesign of the visual language (payslip, tokens, type). No new colour, radius or shadow.
- No change to what the system trades, sizes or gates. No change to the Rules Engine, the envelope, any switch or any
  config value.
- No new web write. The API still writes exactly one table (`app_commands`).
- Not carrying the strategy filter (`?strategy=`) between pages as a link parameter (the trail restores it on Back).
- The Telegram change is small and last (Phase 6, section 10): only the wording of the "Mandate:" line.
- No new API endpoint and no new write for the depth work: every link is a navigation, and the "Your SYM" card reads
  endpoints that exist (section 6.9).
- The scan page does not add, remove or tag anything itself.

**Anti-goals (a failure even if it technically works)**
- A tooltip that only appears on hover.
- A glossary that drifts from the code (a wrong risk explanation is worse than none).
- A candidates page that makes a name look approved. The report's own rule stands: nothing is ever added by code, and a
  name being popular is not a reason to own it.
- A back link that lands somewhere the user has not been.
- A link to a dead end: a stock page that says "unknown" with no way on, a position page for a contract the system never
  recorded with nothing but a back link.
- A link inside a link (a row that is a link and holds another link): invalid HTML, and a trap for screen readers.
- Back that loses the view: returning to Research on the wrong list tab, or to Trades on today instead of the day left.

## 4. Constraints

- **Visual authority:** `web/DESIGN.md`. Semantic tokens only; lime means act; no shadows beyond the review sheet and the
  confirm dialog; elevation by lightness; state never by colour alone; unknown is a hatched n/a, never 0; 44px touch
  targets on phones (24px for a stub line, WCAG 2.5.8); `prefers-reduced-motion` respected.
- **Copy rules (`web/CLAUDE.md`):** zero em dashes in UI copy; never "seamless", "robust", "unlock", "elevate". Claude's
  words always carry a "Claude's ..." label.
- **Protected components stay byte-identical:** `DecideControls`, `ConfirmAction`, `CommandReceipt`, `HaltControl`,
  `AutonomyControl`, `RollModeControl`. Explanations go around them (in `BotSheet`, in the surrounding card).
- **API fences:** the API is read-only and writes only `app_commands`. `src.community` may be imported only by its package
  and `scripts/run_community.py` (`tests/test_community_fence.py`), so the API gets its own reader. A new path under
  `data/` needs a redirect in `tests/conftest.py` and an entry in `tests/test_store_isolation.py`.
- **Tests never read the checkout's live `data/`.** Never run pytest in the main checkout (project memory); build in a
  worktree.
- **No hard-coded thresholds in static copy.** A limit that lives in config (60% tech cap, 15% brake, delta 0.70, 21 days,
  the 3% market band) is shown from the payload next to its label, or the sentence says "a set share". Static copy that
  quotes a number goes stale silently.

## 5. Approaches

Three decisions had real alternatives. Recommendation first, with the one I rejected.

**5.1 Wayfinding.**
- *Recommended:* a per-tab **trail** of the pages visited (section 6.2) feeding one `BackLink` and, on a desktop, a
  breadcrumb; every nested route owns a section so the nav always highlights; a slim phone top bar (wordmark, search,
  bot state); More reopened as a menu.
- *Rejected (my first draft):* an allow-listed `?from=` parameter on every link into a nested page. It holds one step, so
  a walk of Trades day, put, stock, news cannot return through the put; and every link site must remember to add it,
  which is how the current seven back links drifted.
- *Rejected:* `router.back()` alone. It carries no label ("back to what?"), and a deep link from Telegram has no
  history, so it would do nothing or leave the app. The trail uses it only where the trail says it is safe.
- *Rejected:* a sixth phone tab for Research. Five is the practical limit at 390px, and the owner's phone use is quick
  checks and approvals, which Home, Trades, Portfolio, Activity and More already serve.

**5.2 Where the weekly scan lives.**
- *Recommended:* a new child page of Research, `/research/candidates`, "Weekly candidates", with a summary card on
  Research, a link under Universe's title, a More row and a search entry. Both agents reached this independently.
- *Rejected:* inline on Research (three sections already; a weekly list beside daily ones mixes cadences); on Universe
  (the editor of what the system may trade; listing names that are not in it blurs its one risk-relevant fact); More (no
  context, no act path, already overloaded); Home (Home is today); News (a different process with its own provenance).
- *Name:* avoid "scan" (the console already uses it for the trading scan) and "community" (most of it is a market
  screen). "Weekly candidates" says what it is.

**5.3 How a term is explained.**
- *Recommended:* three layers, chosen by length. A **caption** (a permanent line under a card title) for what a card is;
  a **Term** (tap or keyboard, reveals one sentence in place) for a label inside a line; a **Glossary** card on How it
  works for the long form and the code names. Definitions live in one data file.
- *Rejected:* hover tooltips. Phones have no hover, `title` is not shown on keyboard focus, and WCAG 1.4.13 asks for
  content on hover to be dismissible and hoverable.
- *Rejected:* a floating popover. It needs a shadow (banned) and clips at the edge of a phone. The sentence opens in
  place, as a stub line does today.

**5.4 How deep the links go.**
- *Recommended:* three rules and four small pieces (section 6.7 to 6.9): every name, contract, proposal and day that has
  a page is a link; a card may hold several links but a row that is itself a link holds none; every page about a name
  carries a one-row `NameLinks` bar to the others; and the stock page gains a "Your SYM" card so the way back to the
  put exists. The inventory (6.10) applies the rules page by page.
- *Rejected:* a tabbed "name hub" (Overview, Positions, Trades, News, Ledger as tabs under `/stock/SYM`), the shape most
  finance sites use. It would move the ledger and news pages' content under the stock route, a much larger change, while
  the existing pages already have their own addresses and uses. `NameLinks` gives the same one-tap reach without moving
  anything.
- *Rejected:* a global "related" side panel. Hidden on a phone, duplicates the page's own links, and one more column.
- *Rejected:* hand-placed links with no rule. That is the current state and why most symbols are plain text.

## 6. Part A - Wayfinding

### 6.1 Ownership: every route belongs to a section

`lib/nav.ts` gives each destination `match` prefixes. Two routes belong to none, and one is mislabelled on a phone.

| Route | Section the nav highlights | Phone tab | Back target with an empty trail |
|---|---|---|---|
| `/positions/*` | **Portfolio** (add `/positions` to its `match`; today nothing) | Portfolio | Portfolio (today: Home) |
| `/stock/*` | Research | More | Research |
| `/research/universe`, `/research/candidates` | Research | More | Research |
| `/trades/[id]`, `/trades/manual` | Trades | Trades | Trades |
| `/ledger/*` | Activity | Activity | Activity, Ledger |
| `/news/[symbol]` | News | More | News |
| `/more/claude`, `/explain` | More | More | More |

"An empty trail" is a deep link from Telegram, a bookmark or a new tab. With a trail, Back goes where you were (6.2).
`/explain` gets a back link; today it has none (`features/explain/ExplainPage.tsx:93-100`).

### 6.2 The trail, `BackLink` and the breadcrumb

One mechanism replaces the seven bespoke back links (`ApprovalDetail`, `BackToLedger`, `PositionPage`, `StockPage`,
`UniversePage`, `NewsTickerPage`, `ClaudeContextPage`) and the one-step `from` this section first proposed. The owner's
walk (Trades day, a BAC put, BAC the stock, back to the put, back to the day) is a path of any length, so the app has to
remember the path.

**The trail.** A list of the in-app pages this tab has visited, kept in `sessionStorage` (key `trail`, at most 12
entries, each `{ href, label }`), maintained by one `NavTrail` provider mounted in the root layout that watches the
route (`usePathname` and `useSearchParams`, inside its own Suspense boundary). For each new location L, in this order:

1. **L is a root for this screen size** (Home, Trades, Portfolio, Activity and More everywhere; Research and News too from
   768px up, where they are in the rail; on a phone they are not tabs, so they stack on More): the trail becomes just L.
   Choosing a top-level destination starts fresh, as on a mainstream site.
2. **L has the same path as the top entry** (a view, day or filter changed through `router.replace`): replace the top entry.
3. **L equals an entry already in the trail:** cut the trail back to it. That is a Back, a browser Back, or a return to a
   page you were on, and it stops two pages bouncing between each other forever.
4. **Otherwise** push L.

Worked through on the owner's walk: Trades day `[T]`, the put `[T, P]`, BAC `[T, P, S]`. Back from S goes to P. From S,
tapping the put in "Your BAC" is rule 3, `[T, P]`, so Back from P goes to T. Back from P goes to T with the day still
8 December, because the entry is the full address.

**Reading it.** `BackLink` shows "Back to <label of the entry below the top>". With an empty trail it shows the fallback
in the 6.1 table. A label comes from `lib/where.ts`, which maps a route pattern to words ("Portfolio, Campaigns",
"Trades, Mon 8 Dec", "BAC $42 put", "BAC"); the contract label is derived from the address alone, so it needs no
data. A page may refine its own entry once its data has loaded with `useCrumb(label)`.

**Navigating.** The link is a real `<a href>` (open in a new tab works). A plain click whose target is the entry directly
under the top calls `router.back()`, so the browser restores scroll and the page's own state; any other click navigates
and cuts the trail. The builder checks in a real browser that returning to a Trades day restores that day (walk W1,
6.12); where `router.back()` and the trail ever disagree, the trail wins and the link navigates.

**Breadcrumb (768px and up).** Above the title, the trail as links with a chevron between, the current page last and not a
link, at most four shown with "..." for older ones: "Trades › Mon 8 Dec › BAC $42 put › BAC". A click on an earlier
crumb goes there and cuts the trail. It is a `nav` named "Breadcrumb" with `aria-current="page"` on the last. On a phone
only the BackLink shows.

**Look.** A chevron then the words, `text-content` (today's links are `text-muted`), 13px/600, 44px hit area on a phone.

**Safety.** Every entry read from `sessionStorage` is checked by `lib/where.ts` (starts with a single `/`, no scheme, no
`//`, at most 200 characters, matches a known route pattern) and dropped if it fails; nothing outside the app can put a
destination in the trail. A test pins `//evil.example`, `javascript:` and an absolute URL.

**Hydration.** The server render and the first paint use the fallback; after hydration (`useHydrated`) the BackLink
upgrades to the trail, so there is no mismatch. The words may change once, as the page loads.

**Trades' own mechanism** (`tradesReturnQuery`, `detailHref(id, query)`, `viewReturnQuery`): the trail stores the full
address, including `view`, `day` and `strategy`, so the hand-carried query is redundant. It stays until the trail is
verified in a browser; the builder then removes it with its tests (low priority, the builder's call).

**One behaviour changes** (decision 4, approved): opened from Home, the approval detail returns to Home. Today it returns to
Trades, which `web/DESIGN.md:909-910` records as intended.

### 6.3 The phone top bar

Below 768px there is no header, so no search, no app name and no bot state. Add a 48px bar above `<main>`:

```
+--------------------------------------------------+
| IBKR Income                      [search]  Running |   <- wordmark links home; search opens the palette;
+--------------------------------------------------+      the bot chip opens the existing bot sheet
```

- Left: the wordmark as a link to `/`. Right: a search icon button (44px, `aria-label="Search"`, calls the existing
  `openSearch()`), then a **bot chip**: "Running · paper" in neutral, "Wheel halted" as a flag word. Tapping it opens
  `BotSheet`. The sheet's `HaltControl`, `AutonomyControl` and `RollModeControl` are untouched.
- The page's own h1 stays in the page. The bar carries no page title, so nothing is duplicated.
- The back link stays in the page content on every breakpoint (one place, same look). The bar does not host it.
- Safe-area top inset applied. `HaltedBanner` sits directly below the bar.
- **Why a bot chip:** Halt is three taps from a phone's home today (More, the bot card, Halt), against `HaltControl`'s
  one-click intent. The chip makes the state visible on every page and takes a tap off the path (chip, then Halt).
- **`HaltedBanner` becomes actionable.** It says "Open Bot controls to resume" but is not tappable (verified,
  `components/shell/HaltedBanner.tsx`). "Bot controls" becomes a button that opens the sheet, at every width. To support
  this, `BotSheet` is mounted once (as the search palette is) and opened through a small `openBotSheet()` event; `BotCard`
  uses the same call.

### 6.4 More opens on navigation

Today More is: title, bot card, theme, income target, then a list with two rows to the same page (`app/more/page.tsx:13,17`).

New order, each group under a small heading:

1. **Look things up:** Search, Research, Universe, Weekly candidates, News.
2. **Records:** Ledger, Import a statement.
3. **Learn:** How it works, What Claude knows.
4. **Bot:** the bot card.
5. **Settings:** Theme, Income target.
6. **System:** status, Credits.

The "Value book" row is removed (it goes to Research, which already says so). Research's sub-line names it: "Value book
candidates, your watchlist and sectors". `PayCard`'s "Set a target in More" links to `/more#target-title` (the form's heading
id exists, `features/more/TargetCard.tsx:191`) instead of the top of More.

### 6.5 The small fixes (all S, all independent)

| # | Change | Evidence |
|---|---|---|
| 1 | Pending-trade count badge (lime, as the rail's) on the **Trades tab**, accessible name "Trades, 2 waiting". Today the count is desktop only. | `Rail.tsx:49,64-68`; `TabBar.tsx` has none |
| 2 | Tab labels 12px (11px today). The builder checks that five tabs still fit at 390px. | `TabBar.tsx:24`; DESIGN.md label size |
| 3 | Skip link, first focusable element: "Skip to content", focuses `<main id="main" tabIndex={-1}>`. | no skip link; 9 rail stops before content |
| 4 | Wordmark in the rail is a `Link` to `/`. Rail and tab bar landmarks both named "Main". | `Rail.tsx:30-31`, `TabBar.tsx:12` |
| 5 | **Link affordance.** Inline text links are always underlined (offset 2px, ink). Row links end in a chevron. The `TickerLink` of 6.8 replaces the bare bold-until-hover links in Universe, ledger, news calendar and news rows (built in Phase 3, with the rest of the depth work; Phase 1 only adds the underline rule). The muted 24px "Ticker news" link becomes a secondary pill (it becomes the News pill of `NameLinks`). | `UniverseList.tsx:192-194`, `LedgerOverview.tsx:162`, `TickerTable.tsx:66`, `CalendarColumn.tsx:66`, `Headlines.tsx:31` |
| 6 | **Refresh.** The icon keeps one meaning, reload this page, with a visible label on focus and `aria-label`. Asking IBKR for fresh data is always a labelled secondary button, "Update from IBKR" (Home hero, position page, Portfolio, which already has "Refresh"). | `RefreshButton.tsx:37-64`, `RefreshControl.tsx:52-54` |
| 7 | **Search palette gains the pages it lacks:** Manual order, Trades Proposals, Ledger trades, Risk envelope (Portfolio), Bot controls (opens the sheet), Weekly candidates, Glossary. "Manual order" on Trades becomes a secondary button instead of a muted caption link. | `features/search/pages.ts:8-28`, `TradesPage.tsx:66-71` |
| 8 | **Holdings link to their stock page.** Subsumed by 6.8 to 6.10 (the ticker links to its stock page everywhere, and the position page's title row gets `NameLinks`). A symbol the research service does not know still links; the stock page's "does not know" state is made a useful page (6.10) rather than the link being withheld. | grep finds no `/stock/` link in `features/position` or `features/portfolio` |
| 9 | Two names for two things: Activity's view "System" becomes "Sizing and scores" (More's "System status" stays); Research's "Your watchlist" becomes "Names you follow" (Universe's "Watchlist" stays). | `features/activity/views.ts:10`; `WatchlistTable.tsx:97-99` |
| 10 | Under any strategy other than All, Home shows one muted line: "Account-wide cards are under All." (Mandate and Protections vanish silently today.) | `HomePage.tsx:55-60` |
| 11 | Trades History, Activity "Fills and orders" and Ledger "All trades" are three similarly named lists. Each opens with one scope sentence (the ledger's already does). | `LedgerOverview.tsx:87-89` |
| 12 | One spelling: "realised" (used on most surfaces and the docs). Fix "Cumulative realized P&L". Found by the Sonnet audit only; the builder confirms with a grep first. | `EquityChart.tsx:57-58` |

### 6.6 Page headers (lowest priority in Part A)

Home hides its title (`sr-only`); the other top pages have a 24px h1 with differing deks and refresh placement. A
`PageHeader` (back slot, h1, one muted dek, actions at the right) replaces the hand-built headers on Trades, Portfolio,
Activity, Research, News and the nested pages. Home keeps its hero as its visual title. Do this last; it is consistency,
not a way-finding fault.

### 6.7 Depth: the things that have pages

The depth work starts from a short list of the things the console shows, and where each lives. Every one of them, wherever
it is shown, links to its page (rule R4 in 6.8).

| Thing | Its page | Address | Words in the trail |
|---|---|---|---|
| A name | Stock page | `/stock/SYM` | "BAC" |
| A short option you hold or held | Position page | `/positions/SYM/<expiry>_<C or P><strike>`, for example `/positions/BAC/2026-12-18_P42` (built by `optionSlug`) | "BAC $42 put" |
| Shares in a name | Position page | `/positions/SYM/shares` | "BAC shares" |
| A credit spread | Position page | `/positions/SYM/spread-<id>` | "BAC spread" |
| A value-book holding or candidate | Stock page, value block | `/stock/SYM#value-block-SYM` (`stockValueHref`) | "BAC" (a fragment is not part of the trail's identity) |
| A proposal, and so the trade it became | Proposal page | `/trades/<id>` | "BAC proposal", refined by the page |
| A day | Trades, History | `/trades?view=history&day=YYYY-MM-DD` | "Trades, Mon 8 Dec" |
| A name in the broker's ledger | Ledger ticker | `/ledger/ticker/SYM` | "BAC in the ledger" |
| A name's news | News ticker | `/news/SYM` | "BAC news" |
| The wheel on a name (all its puts, shares and calls) | Portfolio, Campaigns, filtered | `/portfolio?view=campaigns&symbol=SYM` | "BAC wheel" |
| Your holdings in a name | Portfolio, Positions, filtered | `/portfolio?q=SYM` | "Portfolio, BAC" |
| A value list (Deep value, Quality growth) | Research, that list | `/research?list=quality_growth` | "Research, Quality growth" |
| A weekly candidate | Weekly candidates | `/research/candidates` (Part B) | "Weekly candidates" |
| A month's pay | Activity, Pay | `/activity?month=YYYY-MM` (new; 6.11) | "Activity, Pay, December" |

"Growth" in the owner's list is the value book's second list, Quality growth; "value" is Deep value
(`features/research/TopOpportunities.tsx:12-13`). Both reach a name through its value block.

### 6.8 Link pieces and four rules

**Pieces** (all in `components/nav/`, all plain `next/link`; none sets state, the trail watches the route):
- `TickerLink({ symbol, to })`: the symbol in the row's own type, underlined (6.5 item 5), `to` is `stock` by default,
  or `news`, `ledger`, `value`. 44px target on a phone. A destination that is not the stock page is named in the text
  or the accessible name ("BAC news", "BAC in the ledger").
- `ContractLink({ underlying, expiry, right, strike })`: the position page of one contract, address from `optionSlug`.
- `ProposalLink({ approvalId })`: the proposal page, worded "Proposal".
- `DayLink({ date })`: Trades, History for that day. Home's calendar cell (`RealisedCalendar.tsx:66`) is the model.
- `NameLinks`, 6.9.

**Rules**
- **R1. A card may hold several links; a row that is itself a link holds none.** A link inside a link is invalid and a trap
  for screen readers. Where the whole row is the link (a working order, a not-traded proposal, a position row), the row
  stays as it is and its destination carries the other links through `NameLinks`. A table row that is not itself a link
  may hold several.
- **R2. No dead ends.** Every page about a name carries `NameLinks`; so does every page about one of its contracts or
  proposals. An error or "not found" state keeps the BackLink and `NameLinks` and says what to do next.
- **R3. A link names its destination** when the words alone do not ("Proposal", "BAC news", "BAC in the ledger"). A bare
  symbol always means the stock page.
- **R4. Plain text only where a link cannot go:** inside a row link (R1); inside a protected component (`DecideControls`
  prints the ticker and contract itself, `DecideControls.tsx:250`, and stays byte-identical, so its page puts
  `NameLinks` beside it); a page's own title; a chart label.

### 6.9 `NameLinks` and the "Your SYM" card

**`NameLinks`** is one row of secondary pills under a page's title (they wrap on a phone):

`Stock` · `Your positions` · `The wheel` · `Value file` · `Ledger` · `News`

| Pill | Goes to | Shown when |
|---|---|---|
| Stock | `/stock/SYM` | always |
| Your positions | `/portfolio?q=SYM` | the name is held, or the read has not answered (never hidden by a failed read) |
| The wheel | `/portfolio?view=campaigns&symbol=SYM` | a campaign exists for the name, or its read has not answered |
| Value file | `/stock/SYM#value-block-SYM` | the name is on a value list, or its read has not answered |
| Ledger | `/ledger/ticker/SYM` | always |
| News | `/news/SYM` | always |

The pill for the page you are on is plain text with `aria-current="page"`, not a link. A pill the name has no use for is
hidden, never disabled; one whose read failed is shown, because the destination is correct whether or not the name is
held ("unknown is never none"). The reads are existing ones: `/portfolio/positions`, `/portfolio/campaigns` (both
refresh every 60 seconds and are shared with Home and Portfolio through the query cache) and `/value/SYM` (the stock page
already reads it). No new endpoint.

It appears on: the Stock page, the Position page, the Proposal page, the News ticker page, the Ledger ticker page, a
Campaign card's header, and a Weekly candidates row (Stock and "Add on Universe").

**The "Your SYM" card** (Stock page): the way back to the put. Second block after the chart on a phone (the DOM order is
the phone order), top of the right column from 1024px. It holds:
- every open position in the name, the same rows Home and Portfolio show (`PositionRowItem`, so each row links to its
  position page);
- the name's recent proposals, newest first, from `GET /options/approvals?symbol=SYM&status=all&limit=5`, each a row link
  to the Proposal page. The API matches through the candidate row, which is purged after 14 days (its own docstring), so
  the card is headed "Recent proposals" and says it covers about two weeks;
- when there is nothing: "You hold no BAC and nothing is proposed." with the Value file link in place when it applies;
- when a read failed: it says that, never "none".

### 6.10 The inventory, page by page

Verified by reading the code (file:line); "Change" applies the rules in 6.8. The builder finds any site not listed with
`grep -rnE '\{[A-Za-z_.?]*(underlying|symbol|ticker)\}' web/features web/components web/app --include='*.tsx'` (minus tests) and makes each hit a link, an R1
or R4 exception, or a row in this table.

| Where | Today | Change |
|---|---|---|
| **Trades, History:** a Traded card (`TradeCard`, also Home's Done today and the Position page) | The title "BAC · Sold $42 put" is text; the only link is "Details" (`TradeCard.tsx:95-104`) | A link row under the stub: **Proposal** (the old "Details", now named), **Position** (`ContractLink`; for a value trade the value file; for a spread its position page), **BAC** (`TickerLink`). One change covers all three places; on the Position page the Position pill is the current page and is left out |
| **Trades, History and Home:** a sent card (`SentCard`), a proposal card (`ProposalCard`) | One "Details" link | The **BAC** pill beside it. `DecideControls` stays byte-identical; the links sit outside it |
| **Trades, History:** a working-order row, a Not-traded row | The whole row is a link to the proposal (`HistoryView.tsx:131,227`) | Unchanged (R1). The Proposal page carries `NameLinks` |
| **Home:** position rows (`PositionRowItem`, also Portfolio) | Whole row to the position page, or the value file (`positions.ts:108,125,141,182`) | Unchanged |
| **Home:** value cards (`ValueCard.tsx:79,128`), sector card (`SectorCard.tsx:65`) | Symbol is text | `TickerLink` (cards), value cards to the value file |
| **Home:** watchlist rows, realised calendar days | Already links (`WatchlistTable.tsx:145`, `RealisedCalendar.tsx:66`) | Unchanged |
| **Portfolio:** a name card (`PositionsView.tsx:84`) | Title is text | `TickerLink`; a "The wheel" link in the header when a campaign exists |
| **Portfolio:** a campaign card and its legs (`CampaignRow.tsx:37`) | Text, no link | `TickerLink` on the title; each leg a `ContractLink` when its payload carries expiry, right and strike (the builder confirms; otherwise the leg links to the name's ledger page) |
| **Portfolio:** the expiries calendar (`CalendarView`) | No link | Each contract it lists a `ContractLink` (the builder confirms it lists contracts and not only counts) |
| **Position page** (`PositionPage.tsx`) | Back always goes to Home (`:25-32`); no link to the name | Trail BackLink; `NameLinks` under the title (the muted "Ticker news" link, `Headlines.tsx:32`, becomes its News pill); the wheel card (`:103`) gains "All of BAC's wheel"; the not-found state (`:134-149`) keeps `NameLinks`, so a contract the system never recorded (for example a TWS trade reached from the ledger) still leads on |
| **Proposal page** (`ApprovalDetail.tsx`) | Only a back link (`:34-46`) | `NameLinks` under the title and, once an order exists for it, a **Position** pill. Beside `DecideControls`, never in it |
| **Stock page** (`StockPage.tsx`) | Back always goes to Research (`:36-46`); nothing about your holdings, the wheel, the ledger or the news brief | Trail BackLink; `NameLinks`; the "Your SYM" card; the value block's list names link to Research on that list; the not-found state (`:103-116`) gets links to Universe, Weekly candidates and Research |
| **Research:** an opportunity card (`OpportunityCard.tsx:34`) | Symbol is text; "Stock page" and "Assessed puts" exist (`:79,84`) | Symbol is a `TickerLink` to the value file; the two links stay |
| **Research:** the Deep value / Quality growth tabs | Local state (`TopOpportunities.tsx:25`) | `?list=` (6.11), so Back returns to the tab you left |
| **Weekly candidates** (Part B) | New | Symbol links to the stock page when the API says `known_to_research`; "Add on Universe" |
| **Universe** (`UniverseList.tsx:192`) | Ticker links to the stock page | Unchanged; trail BackLink |
| **News:** a ticker page (`NewsTickerPage.tsx`) | Back to News; one "Stock page" pill | Trail BackLink; `NameLinks` replaces the single pill. Calendar rows already link (`CalendarColumn.tsx:64`). A ticker printed on a feed card links to its news brief (found by the grep above) |
| **Activity:** the orders list (`OrdersTable.tsx:70`) | Symbol is text, no link | `TickerLink`; an order with an approval gets a Proposal link (a table row that is not a link may hold several) |
| **Activity, Ledger:** roll-up rows (`LedgerOverview.tsx:162`, `TickerTable.tsx:66`) | Link to the ledger ticker | Unchanged. The ticker page (`TickerView.tsx`) has no outward link today: it gains `NameLinks` |
| **Activity, Ledger:** the trades list (`TradesTable.tsx:51`, `TradePanel.tsx:75`) | Symbol and contract are text | `TickerLink` (to the ledger ticker); contract a `ContractLink` (a contract the system never recorded lands on the Position page's not-found state, which leads on) |
| **What Claude knows** (`PlanCard.tsx:26`, `NamesCard.tsx:51`) | Symbol is text | `TickerLink` |
| **Search palette** (`CommandPalette.tsx:145`) | A name hit goes to the stock page only | A name hit also offers News and Ledger, and Your positions when held, as rows under it |

### 6.11 State that must live in the address

Back can only return to a view the address describes. These live in local state today and lose their place when you leave
and come back. Each moves to a query parameter through a `useUrlState(key, allowed, fallback)` that generalises
`useViewParam` (`router.replace`, so a filter never fills the history, and the trail replaces its top entry). A value not on
the allow-list, or not a plausible symbol (`^[A-Z0-9.\-]{1,10}$`), reads as the fallback.

| Parameter | Page | Today | Priority |
|---|---|---|---|
| `list` (`deep_value`, `quality_growth`) | Research top opportunities | `useState` (`TopOpportunities.tsx:25`) | 1: the value and growth walks |
| `q` | Portfolio positions search | `useState` (`PositionsView.tsx:138`) | 1: the Your positions pill |
| `symbol`, `status` | Portfolio campaigns | `useState` (`CampaignsView.tsx:108-109`) | 1: the wheel pill |
| `month` (`YYYY-MM`) | Activity, Pay | local, set by `MonthStepper`'s `onChange` | 2 |
| `symbol`, `group` | News feed | `useState` (`NewsFeed.tsx:24-25`) | 2 |
| `list`, `days` | Activity, Fills and orders | `useState` (`FillsView.tsx:29-30`) | 2 |

Everything else stays local (a sheet open or shut, a form field).

### 6.12 The walks (the acceptance test of Part A)

The builder runs each in a real browser at desktop width and again at 390px, and records the result in the plan's Progress
log. Each is a path a person actually takes; none is a unit test.

- **W1, the owner's walk.** Trades, History, 8 December: the BAC put's card, then **Position**, then **Stock** on the
  position page, then the put in "Your BAC", then Back, Back: Trades on 8 December, not today. The breadcrumb shows the
  path at every step on a desktop.
- **W2, value and growth.** Research on **Quality growth**, a name, its value block, **News**, then Back three times:
  Research, still on Quality growth.
- **W3, from Home.** A waiting proposal on Home, **BAC**, **Ledger**, a ledger trade's contract, then Back four times:
  Home.
- **W4, from Activity.** Activity, Ledger, a ticker, **Stock**, **Your positions**, then Back to the ticker.
- **W5, cold.** `/trades/<id>` opened with no history (as from Telegram): the BackLink reads "Back to Trades",
  `NameLinks` work, and after one hop the trail has two entries.
- **W6, no dead ends.** For each page type in 6.1, the name's stock page and a top-level destination are each one tap away,
  including on the not-found states of the Stock and Position pages.
- **W7, rules.** No link inside a link (an automated check on the row surfaces, 9); no horizontal scroll at 390px with the
  pills wrapped.

## 7. Part B - Weekly candidates

### 7.1 What a run produces (verified)

Under `community.output_dir` (default `data/community`): `runs/community-<ET day>.json`, one full `ScanReport`, written
atomically; `reports/community-<day>.md` rendered from it; a Telegram summary. **No database table, no usernames, no post
text.** A run that crashes writes nothing. The launcher spawns it Fridays 12:30 ET (Saturday 01:30 Singapore) while
`community.enabled`, and records the last slot in `data/community_scheduler_state.json`.

The one file on disk today (`community-2026-12-08.json`) is empty (no tickers, no market screen, Reddit and Bluesky
skipped). The first real run is Friday 11 December (ET), which is Saturday 12 December in Singapore. **The page is built against synthetic fixtures labelled as such, and
checked against that first real report before it is called done.**

A ticker carries: who is selling it (distinct people by puts, calls, wheel, sources), the put the wheel would look at
(price, strike, delta, IV and IV/RV, spread, open interest, collateral in dollars and as a share of the account, risk
units, next earnings), Python's verdict (ADD, WATCH, SKIP, TOO_RISKY, with reasons), Claude's grounded view or null, which
universe lists it is on, the lists and sector tag it suggests, and flags (`new_this_week`, `added_by_you`, `reserved`,
`from_screen`, `leveraged`, pasted pages).

### 7.2 The API window

The API may not import `src.community` (`tests/test_community_fence.py`). It gets its own read-only file reader, modelled
on the episode-report reader in `src/api/routers/claude_context.py:379,441-452`.

- `src/api/community_files.py`: resolve `Path(get_config().community.output_dir)` (allowed: `src.common.config`); glob
  `runs/community-*.json`, newest first; plain `json.loads`; on `OSError` or `ValueError` fall to the next-newest and
  record "unreadable"; never raise. Optionally read the scheduler state file for the "missed" state.
- `src/api/models/community.py`: the API's own Pydantic models (field names duplicated; the scan's schemas cannot be
  imported). Unknown is `null`, never `0`.
- `src/api/routers/community.py`: `GET /community/candidates`, owner-only, read-only, registered in `src/api/main.py`.
- Writes nothing, so `test_the_api_still_writes_exactly_one_table` is unaffected.
- Tests and docs: a redirect in `tests/conftest.py` (beside line 90), an entry in `tests/test_store_isolation.py`
  (`RESOLVERS`, beside line 118; another for the scheduler file if read), a fence test that the reader imports only the
  standard library, pydantic and `src.common.config`, `docs/web/api.md`, `docs/web/openapi.json`
  (`tests/test_openapi_current.py`) and `web/lib/api-types.ts` via `gen:api`.

**Response shape** (outline; the builder fixes field names):

```
{
  "as_of": "...", "enabled": true,
  "schedule": { "run_day": "friday", "run_time_et": "12:30", "next_due_et": "2026-12-12T12:30:00-05:00" },
  "state": "ok | never_run | unreadable",
  "stale": false, "run_missed": false, "age_days": 3,
  "run": null | {
    "day": "...", "generated_at": "...", "market_open": true, "account_known": true,
    "claude_status": "...", "notes": ["..."],
    "sources": [{ "name": "Reddit", "status": "ok|partial|skipped|failed", "note": "...", "posts": 0 }],
    "screen": null | { "pool": 412, "passed": 180, "checked": 60, "dropped": {"...": 31}, "unread": 2 },
    "below_bar": [{ "symbol": "...", "people": 1, "mentions": 1, "sources": ["..."] }],
    "tickers": [{
      "symbol": "...", "name": "...", "is_etf": false,
      "group": "consider | differ | watch | skip | too_risky | mine | null",
      "why": { "from_screen": true, "put_people": 2, "call_people": 1, "wheel_people": 0,
               "pasted_pages": 0, "added_by_you": false, "sources": ["..."], "new_this_week": true },
      "python": { "verdict": "ADD", "reasons": ["..."], "notes": ["..."] },
      "claude": null | { "verdict": "WATCH", "reason": "..." },
      "facts": { "price": null, "put_strike": null, "put_delta": null, "iv_pct": null, "iv_rv": null,
                 "spread_pct": null, "open_interest": null, "collateral_usd": null, "collateral_pct": null,
                 "days_to_earnings": null, "...": null },
      "lists_at_run": ["watchlist"], "lists_now": ["watchlist", "would_own"],
      "suggested_lists": ["watchlist"], "suggested_sector": "tech", "sector_tag_now": null,
      "addable": { "watchlist": true, "would_own": false, "reason_not": null | "not in the research list" },
      "reserved": false, "leveraged": false, "known_to_research": true
    }]
  }
}
```

`lists_now` and `sector_tag_now` come from the effective universe the API already serves, so a name added since the run
says so. `addable` is computed server-side (section 7.4).

### 7.3 Two small changes on the scan's own side

Both are inside `src/community/`, which may change its own files.

1. **Store each ticker's `group` in the run JSON.** The grouping ("Worth considering", "Code and Claude disagree", Watch,
   Skip, "Too volatile or risky", "Already in your universe") exists only in the markdown renderer
   (`src/community/report.py:86-107`). Two implementations would drift. `TickerReport` gains an optional `group`, written by
   the same function that renders the markdown; an older file without it reads as `null` and the page shows it under
   "Other".
2. **The markdown report's line telling the operator to edit `config/universe.yaml` by hand** (`report.py:196`) gains
   "or add it on the console's Universe page", once the page exists.

Not in v1: a structured pass/fail list. `Baseline.reasons` lists failures only (an ADD carries "passes every check"), so
v1 shows Python's reasons verbatim. A `checks[]` list per name is a later change to the scan.

### 7.4 What the page shows

**Frame:** a Research child page. Back link "Back to Research". h1 "Weekly candidates". Dek: "Names worth a look, checked
once a week from the market and options forums. This page changes nothing: you decide, on Universe." Search entry words:
candidates, scan, community, forum, screen, new names, weekly.

**Status line** (the run, in words): "Ran Fri 11 Dec, 3 days ago. 7 of 9 sources read. Market screen checked 60 of 412." A
closed Disclosure "Where it looked" holds the sources with status words, the screen's counts and the report's `notes`
verbatim.

**Chips** (SegmentedControl, counts, 44px on a phone): Worth considering · Code and Claude disagree · Watch · Not a fit ·
Already yours · Too few people. Default Worth considering. Plain words replace the enum (`ADD` reads like a button).

**A name is one Card** (one idea: this name and why it surfaced):
- Ticker (a link to its stock page, only if the research directory knows it), company name, "New this week" as a word.
- **Why it surfaced**, one sentence: "On the market screen." / "3 people said they sold puts on it, across 2 sources." / "On 2
  pages you saved." / "You asked for it."
- **Two verdicts:** Python's as a status word (Worth considering, Watch, Skip, Too risky; flag tone only on Too risky), then
  "Claude's view" labelled as Claude's, with its grounded reason, or a hatched n/a with `claude_status` in words.
- **The put the wheel would look at**, as figure lines in the stub face: price, strike and delta, IV against realised
  volatility, spread, open interest, "$14,500 set aside, 9% of the account", earnings "in 12 days". A hatched n/a for each
  unknown; collateral % hatched when `account_known` is false.
- A closed Disclosure "Every check": Python's reasons and notes verbatim.
- "Already on: Watchlist" chips from `lists_now`.
- **Actions** (secondary pills, never lime; nothing is decided here): "Stock page" and "Add on Universe".

### 7.5 Acting on a name, and the sector warning

"Add on Universe" links to `/research/universe?add=SYM&list=watchlist|would_own`. **Universe has no such parameter today**
(grep finds no `searchParams` in `features/universe` or `components/universe`): `AddSymbol` learns to preselect from it.
The Would-own add still opens its `ConfirmAction` naming the put and assignment consequence, and nothing about that flow
changes. This keeps the candidates page read-only and adds no command site.

`addable` is computed in the API: a list is addable only if it is in {watchlist, would_own} (`sectors` and `indexes` are
file-only), the symbol is in the research directory (`assert_known_symbol`, `src/api/deps.py:75-89`), and the name is not
reserved for the spreads book. A name that cannot be added shows the reason in words instead of a link: "Not in the
research list yet, so it cannot be added here. Add it in config/universe.yaml." or "Index funds are managed in
config/universe.yaml."

**The sector warning (verified, important).** The web cannot set a sector tag (`sectors` is file-only), and a symbol with no
tag skips the sector concentration check (`src/engine/risk_engine.py:113-115` returns None; `:177` tests `if sector and ...`).
So on any card where `sector_tag_now` is null and the add link is offered, directly above the link:

> No sector tag yet. Set it in config/universe.yaml (suggested: tech) before adding this, or the sector limit will not
> count it.

A name flagged `leveraged` carries a "Leveraged fund" word. The add link is still offered: universe membership does not
permit a trade, and the leveraged-sleeve switch and the Rules Engine still govern any put on it (listed as an open item,
section 12).

### 7.6 States

| State | Detected by | What the page says |
|---|---|---|
| Off, never run | `enabled` false, no run file | "The weekly check is off. It is switched on with community.enabled in config/settings.yaml, or run once by hand with python -m scripts.run_community." |
| On, never run | no run file | "No weekly check has finished yet. The next is due Fri 11 Dec at 12:30 ET (Sat 01:30 Singapore)." |
| Ran, nothing passed | no tickers, or no Worth considering | "No name passed this week." then the run's `notes` verbatim and the sources (this is the real state today) |
| Off, old report | `enabled` false, a run exists | the report, with a flag line "The weekly check is off. This is the last report, from 11 Dec." |
| Stale | newest run older than 7 days plus `max_wait_days` | flag word "Out of date" and "The newest report is 16 days old, so a run may have failed." |
| Run missed | scheduler `last_slot` later than the newest run, past `run_timeout_minutes` | flag word "Did not finish" and "This week's run wrote no report. Its log is logs/community.log." |
| Newest unreadable | parse error, an older file readable | hatched n/a and "The newest report could not be read. Showing the one from Fri 4 Dec." |
| Partly missing | a source failed or skipped; `screen` null; `claude_status` not ok; `account_known` false | each in its own line; the Claude block hatched; collateral % hatched |
| Loading, API down | pending, or fetch error | a labelled `role="status"` block; "The weekly candidates could not be loaded right now." (as every page does) |

An unreadable file is always a 200 with `state`, never a 500.

### 7.7 Where it is reached, and the phone layout

Reached from: a one-card summary on Research between Top opportunities and Your watchlist ("Weekly candidates: 3 worth
considering, ran Fri 11 Dec"); a line under Universe's title ("New names to consider: Weekly candidates"); a More row; the
search palette. The rail needs nothing (`/research` already prefix-matches); a phone marks More current.

Phone (390px): one column in DOM order. Status line, wrapping chips, name cards (ticker row with the verdict words wrapping
under it, figure lines two to a row, the add warning, two full-width secondary pills), then closed Disclosures for the
screen, the sources and "How to read this" (the report's caveats, including "A name being popular is not a reason to
own it"). No table. From 1024px two columns.

## 8. Part C - Plain English

### 8.1 Principles

1. **Say what it is, then how it is measured, never the code name first.** The code name survives in the Glossary and in a
   Term's second line ("The system calls this the mandate").
2. **Three layers, by length.** A caption is two sentences at most. A Term is one sentence of 30 words or fewer. The
   Glossary holds the long form.
3. **Tap and keyboard first.** Nothing depends on hover.
4. **A state word stays a word.** Status words ("Over limit", "Recording only") keep their flag tone, never colour alone.
5. **No hard-coded thresholds** (section 4). A number comes from the payload.
6. **Honest unknown.** A term with no verified definition gets no explanation, not a guess (section 8.6).

### 8.2 The delivery rule

| What it is | Use | Example |
|---|---|---|
| What a whole card is | **Caption**, a muted 13px line under the card title, always visible | Under "Against the market" |
| A label inside a figure line or a sentence | **Term**, a dotted-underlined label that is a button | "Drawdown", "Assignment likely" |
| A concept needing a paragraph, a code name, or a list | **Glossary** entry, linked "What these mean" from the caption | Mandate, risk limits, regime |

Precedent in the console already: the stub's explained lines (`features/home/proposal.ts:51-81`), the envelope card's hint
under each measure (`EnvelopeCard.tsx:44-66`), the value card's breaker sentences (`components/value/ValueCard.tsx:24-66`).
Those are the standard the rest should meet.

### 8.3 New and changed pieces

- **`Term`** (`components/ui/`): the label drawn with a dotted underline in `ink-muted`, rendered as a `button` with
  `aria-expanded` and `aria-controls`. It reveals one sentence in place, beneath its line, never floating (no shadow, no
  clipping). Tap, click, Enter and Space toggle it; Escape closes it. The sentence ends with "More on How it works"
  linking to the Glossary anchor. A generalisation of the stub line: for use inside a row (`ExplainedLine`) and inside
  running text (`Term`). Mechanics are the builder's call; the contract above is fixed. No new token, colour, radius or
  shadow.
- **`Caption`**: the envelope card's `Measure` hint pulled out as a shared component.
- **The stub cue.** An explained stub line gets the same dotted underline on its label (and nothing else), so the one
  pattern reads the same everywhere. The 24px line height stays.
- **`features/explain/glossary.ts`**: one data file, `{ slug, label, short, long?, source }`. `Term` reads `short` by
  slug; the Glossary card renders the lot; `source` (a `file:line` or doc) is for maintainers and is required. A test
  checks: no em dashes, none of the banned words, `short` at most 30 words, unique slugs, every `<Term slug>` used in the
  code exists, every glossary slug is used or deliberately long-form only.
- **Glossary card on How it works** (`#glossary`, each term `#term-<slug>`), plus a new card "Risk limits and the market
  comparison" for the paragraph concepts. `PARTS`' "See it on" links must stay in `features/search/pages.ts` (a test holds
  it).
- **Retire hover-only `title` for definitions.** `RealisedCalendar.tsx:283`, `RefreshButton.tsx:47,63`, `Money.tsx:25,38`.
  Where a `title` stays it duplicates visible text and an `aria-label`.
- **Fix the wrong sentence.** `features/explain/ExplainPage.tsx:30` says Claude's fair value is "capped at one and a half
  times Python's own". The cap was removed in ruleset v5 (`config/examples/value.yaml:17`): Claude picks one of five
  scenarios Python built from the company's filings, or X for none. New sentence: "...Claude's verdict decides Ready, Watch,
  Wait or No, and it picks one of five fair-value scenarios Python built from the company's filings, or none of them."

### 8.4 Home: Mandate and Protections, rewritten

**The "Mandate" card** becomes **"Against the market"**. Caption: "Two promises, measured against a half S&P 500, half
Nasdaq-100 mix since <start date>: swing no more than it, and fall no further than it. The system calls this the mandate."
`<start date>` is `ScoreboardOut.start`.

| Today (`MandateCard.tsx`, `scoreboard.ts`) | New | Term sentence |
|---|---|---|
| "Run 2 against the 50/50 SPY and QQQ" | "Since <start>, against a 50/50 mix of SPY and QQQ" | run, benchmark |
| "NLV return" / "vs 50/50 +0.0%" / "excess +0.4 pts" | "Return since <start>" / "50/50 mix +0.0%" / "ahead by 0.4 pts" or "behind by" | return, benchmark, excess |
| "Drawdown 0.6% (benchmark 1.2%)" | "Fall from its high 0.6% (50/50 mix: 1.2%)" | drawdown |
| "Mandate" row: "In" | "Within the promises": **Within limits** | mandate |
| "Breach: beta" | **Over the limit: swings more than the market** | beta |
| "Breach: drawdown" | **Over the limit: has fallen further than the market** | drawdown |
| "Not measured" | **Not measured yet** | |
| "beta 0.85 over 60 sessions" | "Moves about 0.85% when the 50/50 mix moves 1% (last 60 sessions)" | beta |
| "Excess return by market" / "Up markets" / "Calm markets" / "Down markets" | "Where it got ahead or fell behind" / "After the mix rose" / "When it was flat" / "After the mix fell" | excess, with the band from the payload |

`data-testid="mandate-state"` and the existing test ids stay; the tests that pin the old strings are updated with the copy.

**The "Protections" card** is split in two, because two of its eight rows add risk when on and calling them protections is
wrong. `leveraged_sleeve` and `leveraged_entry` are in the P7 gate's risk-adding set (`GATED_SWITCH_VALUES`, root
`CLAUDE.md`); the card lists both as protections today (`src/storage/envelope_switches.py:379-385`). The split is by
name in the web mapping; deriving it from `GATED_SWITCH_VALUES` through the API is a later improvement that touches a
deterministic module.

**"Risk limits"** caption: "Rules that can make a new trade smaller, or refuse it. Active: stepping in. Recording only:
measuring what it would do, changing nothing. Off: neither."

| Code name | Shown as | Last line |
|---|---|---|
| envelope enforce | Market-fall limit | "Last acted <day>" / "Has not acted yet" |
| slow breaker `on (15%)` | Slow loss brake, "Active at 15% below its recent high" (the 15 comes from the payload) | same |
| stacking rule | Stacking limit | same |
| group cap | Tech cap | same |
| repair proposals | Risk-reduction suggestions (always active, tap only) | "Last suggested <day>" |
| hedge bridge | Index put insurance, practice account only | same |

**"Extra-risk features"** caption: "Off unless you turn them on. They add risk rather than limit it."

| Code name | Shown as | Last line |
|---|---|---|
| leveraged sleeve | Puts on 3x funds (TQQQ, SOXL) | "Last acted <day>" / "Has not acted yet" |
| LES | Leveraged entry signal | "Last signal recorded <day>" (LES's date is its newest recorded signal of any tier, so it can read a day nothing was bought) |

State words: `on` reads "Active", `record` reads "Recording only" (the envelope card already uses that wording,
`EnvelopeCard.tsx:111,137`), `off` reads "Off". A name the mapping does not know renders its raw name and a muted "No
plain-English description yet", and is logged by a test fixture so a new switch cannot ship unexplained unnoticed.

### 8.5 The glossary: what each term means

Every entry is traced. `Sources` are for the builder to re-verify; `short` is the Term sentence (30 words or fewer, no em
dashes). Delivery: **Cap**ion, **T**erm, **G**lossary.

**Account and the market comparison**

| Slug | Appears as | Short sentence | Sources |
|---|---|---|---|
| `mandate` | Mandate | Two promises measured against a half S&P 500, half Nasdaq-100 mix: do not swing more than it, and do not fall much further than it. | `scoreboard.py:14-17,244-266` |
| `benchmark` | 50/50 mix | Half SPY (an S&P 500 fund) and half QQQ (a Nasdaq-100 fund), used as the yardstick for the account. | `scoreboard.py:12-13` |
| `run` | Run 2 | A run is a period of the account under one set of rules. Run 2 began when the account restarted from cash. | root `CLAUDE.md` runs row |
| `net-liquidation` | NLV, Net liquidation | What the account would be worth if everything were sold at current prices, cash included. IBKR's figure. | `portfolio.py:226` |
| `drawdown` | Drawdown | How far the account is below its highest value of this period, right now. | `scoreboard.py:228-234` |
| `beta` | beta | How much the account tends to move when the 50/50 mix moves. 1.0 is as much; below 1.0 is calmer. | `scoreboard.py:252-258` |
| `excess-return` | excess | The account's return minus the 50/50 mix's return, in percentage points. Positive means ahead. | `scoreboard.py:8-11` |

**Risk limits**

| Slug | Appears as | Short sentence | Sources |
|---|---|---|---|
| `risk-limits` | envelope enforce | Caps how much a sudden 10% market fall could cost. When active, a new put that would break the cap is made smaller or refused. | `SETUP.md:2300-2307` |
| `slow-loss-brake` | slow breaker | If the account falls a set share below its recent high, new put selling is halved and spreads stop. Only you can reset it. | `SETUP.md:2359-2370` |
| `stacking-limit` | stacking rule | Stops puts piling up on one stock: halves or blocks a new put when that name already has a near-dated, in-the-money or deeply losing position. | `SETUP.md:2411-2418` |
| `tech-cap` | group cap | Keeps tech-linked shares and puts under a set share of the account before another tech put. 3x funds count triple. | `SETUP.md:2407-2411` |
| `repair-suggestions` | repair proposals | Each evening the system may suggest ways to lower risk, such as selling a call on shares or trimming. Nothing happens unless you tap. | `SETUP.md:2481-2494` |
| `index-put-insurance` | hedge bridge | In the practice account only, the system may buy index puts as insurance while the risk limits tighten. | `SETUP.md:2326-2333`, hedge fence |
| `leveraged-fund-puts` | leveraged sleeve | Off unless turned on. Allows small puts on 3x funds (TQQQ, SOXL) after a pullback signal. More risk, not less. | `SETUP.md:2379-2391` |
| `leveraged-entry-signal` | LES | In the practice account only, the system buys and sells shares of 3x funds (TQQQ, SOXL) by itself on a trend signal. More risk, not less. | `SETUP.md:2499-2510` |
| `recording-only` | record | The rule measures and logs what it would have done, but changes nothing yet. | `SETUP.md:2285-2310` |
| `regime` | Normal, Cautious, Stressed, Crisis | The system's read of market stress, from the VIX and price trends. Above Normal, it opens fewer and smaller new puts. | `regime.py:1-22`; `features/market/market.ts:9-16` |
| `risk-envelope` | Risk envelope | Limits on how much a market fall could cost the account. | `SETUP.md:2285-2291` |
| `s10-gross` | S10 gross | Estimated loss if the market drops 10% at once, as a share of the account, with no credit for options you hold long. | `shock.py:220-236`; root `CLAUDE.md` hard line 9 |
| `stock-exposure` | U_ew | Shares you hold or could be made to buy, with 3x funds counted triple, as a multiple of the account. | `SETUP.md:2285-2291` |
| `glide` | Glide week 3 of 13 | The limits tighten a little each week until they reach the target. | `SETUP.md:2292-2295,2326-2329` |

**Trading words**

| Slug | Appears as | Short sentence | Sources |
|---|---|---|---|
| `csp` | CSPs | You are paid now to agree to buy 100 shares per contract at a set price, with that cash set aside. | `proposal.ts:66-68` |
| `cc` | CCs | You are paid now to agree to sell 100 shares you own at a set price. | `lib/strategy.ts` |
| `credit-spread` | Credit spreads | A separate system sells one SPY option and buys another each day, the bought one capping the loss. Practice account only. | root `CLAUDE.md` spreads fence |
| `assignment-likely` | Assignment likely | A sold option deep in the money and close to expiry, so you may be made to buy (a put) or sell (a call) the shares. | `assignment_risk.py:30-51` |
| `moneyness` | In / At / Out of the money | In the money: the stock is past your strike (below it for a put, above it for a call). At the money: very close to it. | `portfolio.py:69,163-178` |
| `roll-alert` | Roll alert | The system's monitor flagged this option. Open it to see why and whether to roll it, meaning swap it for a later or different contract. | `monitor/triggers.py` |
| `open-pnl` | open P&L | What you would gain or lose by closing now at today's price. Not banked yet. | `home/positions.ts:114` |
| `net-delta` | Net delta exposure | Roughly how much your holdings move with stock prices: +120 means about like owning 120 shares. | `portfolio.py:256-258` |
| `campaign` | Campaigns | One stock's whole wheel: the first put, any shares assigned, the calls sold on them, until it ends. | `pages.ts:15` |
| `adjusted-cost` | Adjusted cost | Your share cost after subtracting the option premium collected on this name before you were assigned. | `campaigns.py:500-511` |
| `iv-rank` | IV rank | Where this stock's implied volatility sits against its own history, 0 to 100. High means its options pay sellers more. | `analytics/iv.py:30-108` |
| `assessed-stages` | Filtered, Gate rejected, Below score floor, Lost dedupe, Capped out, Passed | Where a contract dropped out: strategy screens, a safety rule, the minimum score, a better strike on the same name, the cap on new trades, or surfaced for you. | `schemas.py:1098-1110` (re-read before release) |

**Account figures and the bot**

| Slug | Appears as | Short sentence | Sources |
|---|---|---|---|
| `put-cash` | Buying power used (renamed "Cash set aside for puts") | Cash set aside for your short puts, as a share of IBKR's buying power. It is not IBKR's own margin-used figure. | `portfolio.py:250-263` |
| `maintenance-margin` | Maintenance margin | The minimum equity IBKR requires you to keep. IBKR's own figure. | IBKR term, passed through (`portfolio.py:226-228`) |
| `excess-liquidity` | Excess liquidity | How far you are above that minimum. If it reaches zero, IBKR can begin closing positions. | IBKR term, passed through |
| `autonomy` | Autonomy, Observe, Manual, Whitelist, Full | How much the system may open without a tap, from Observe (nothing) to Full (anything that passes every check). Closing is a separate switch. | `schemas.py:95-106` |
| `paper` | paper | Practice trading with pretend money. Live is real money. | `BotCard.tsx` |
| `halted` | Wheel halted | No new cash-secured put or covered call orders are sent until you resume. Credit spreads have their own halt. | `HaltedBanner.tsx` |
| `not-draining` | "The trading service is not draining commands" becomes "The trading service has not picked up your requests lately" | Taps here wait until the trading service next checks. | `options.py:1260-1264` |

Captions, not Terms, for: What Claude knows (per card: Regime and limits, Rungs, Episodes; never a page-level "changes
nothing"), Portfolio's envelope scenario list ("Each line is the estimated loss in one market-fall scenario, as a share of
the account"), the Universe tags (Would own, Dip-watch, Strike band: `config/examples/universe.yaml:6-17,246-251`), and the
Research value-book words (Margin of safety, Entry ceiling, Half sale), after the builder re-reads `src/value/`.

### 8.6 Not defined until verified

Neither audit could trace these to code. They get no explanation until a builder does; the plan carries each as a "verify,
then write" task. A wrong guess here is worse than silence.

- Ledger tiles: "Contributed capital", "Capital utilised", "Available capital" (`components/ledger/LedgerOverview.tsx:21-23`)
- News "Textbook" and "Actual (15m)" (`components/news/NewsCard.tsx:51`): what the fields measure
- Spreads "gamma positive / negative" (`features/trades/SpreadsView.tsx:243`): the sign is `src/spreads/gex.py:40`; the
  "calms or amplifies" reading is common market lore, not stated in this repo
- Activity System view: "Blended score", "Verdicts agreed", "Baseline win rate" (`components/pnl/SystemPanel.tsx:82,94,100`)
- Home "Net so far" (`PayCard.tsx`), the technicals "Phase" and "Regime" values, the Research list names "Deep value" and
  "Quality growth", and "Kill triggers" and "Re-evaluations"
- "Premium booked (assignments book zero)" (`RealisedCalendar.tsx:218,283`): the code shows an assigned put's realised figure
  is the premium kept and the stock leg is not modelled (`src/reporting/legs.py:105,113-116`), but what "book zero" means is
  not stated anywhere. Move the existing sheet note onto the button instead of a hover title; do not rewrite the meaning.

## 9. Testing

- `lib/nav.test`: `/positions/*` resolves to Portfolio; phone current for every route in section 6.1.
- `NavTrail` (a pure reducer over locations, so it is tested without a browser): the four rules in 6.2, including the
  owner's walk `[T] [T,P] [T,P,S]` and the return to P cutting it to `[T,P]`; a root resets it; on a phone Research and
  News stack on More and from 768px they are roots; a query-only change replaces the top; the cap of 12; entries read from
  storage that are `//evil.example`, `javascript:`, an absolute URL, over 200 characters or an unknown route are dropped;
  an empty trail on the server render.
- `BackLink` and `Breadcrumb`: the label from the entry below the top, the fallback per route in 6.1, a refined label from
  `useCrumb`, the breadcrumb hidden on a phone, at most four crumbs with "...", a click on an earlier crumb cuts the
  trail, `router.back()` only when the target is the entry under the top.
- `lib/where`: a label for every route pattern, and the contract label derived from the address alone.
- Link pieces: `ContractLink`'s address equals `optionSlug`'s; `TickerLink` names a non-stock destination;
  `NameLinks` for held, not held, read unanswered and read failed (the pill is shown for the last two), and the current
  pill is not a link; the "Your SYM" card for positions, proposals, nothing, and a failed read.
- Per surface: `TradeCard` renders its three links, and no Proposal link when `approval_id` is null; the
  Position page's `TradeCard` omits the Position pill; the Stock page, Position page and Proposal page carry `NameLinks`,
  including on their error states.
- **No link inside a link:** a helper `expectNoNestedInteractive(container)` runs on every row surface (working order,
  not-traded row, position row, assessed row) and on the card surfaces; axe runs on one page of each type.
- `useUrlState`: seeded from the address, written with `router.replace`, an off-list value reads as the fallback; one
  integration test per priority-1 parameter (choose Quality growth, open a name, go Back, still on Quality growth).
- The seven walks in 6.12, run in a real browser by the builder at both widths.
- `TopBar`: landmarks, the chip's states, the sheet opens; `HaltedBanner` opens it; the protected controls are untouched
  (their files byte-identical).
- Skip link focus; Trades tab badge and its accessible name; More order and the removed duplicate; `titles.test` for the
  new route.
- `glossary.test`: the checks in section 8.3. Home tests updated for the new copy; `mandate-state` and the other test ids
  kept. A Protections fixture of all eight names asserts each has a mapping and that the two extra-risk names are in the
  second group.
- API: `community_files` with fixtures for never run, ok, stale, unreadable (newest corrupt, older readable), empty
  tickers, an older file with no `group`, and run missed; `addable` for a name outside the research directory, a reserved
  name and an index suggestion; the fence test; `test_store_isolation`; `test_openapi_current`.
- Scan: `group` written to the JSON and identical to the markdown's grouping on one fixture.
- Fixtures for the page are synthetic and labelled as such. Final check against Friday 11 December's real report.

## 10. Phasing

Each phase is independent and shippable. Build in a worktree; never pytest in the main checkout.

| Phase | Contents | Size |
|---|---|---|
| **1. Quick wins** | 6.5 items 1 to 4, 6, 7 and 9 to 12 (5 and 8 move to Phase 3); the underline rule of item 5; the stale How it works sentence; the "Buying power used" rename; `/positions` into Portfolio's `match`; More's reorder and duplicate row; the `#target-title` link | S each |
| **2. Trail and top bar** | `NavTrail`, `lib/where.ts`, `BackLink`, `Breadcrumb`, `useCrumb`; the seven bespoke back links replaced; `useUrlState`; the top bar; `openBotSheet`; the actionable halted banner; `PageHeader` last; Trades' hand-carried query removed once the trail is verified | M |
| **3. Depth** | the link pieces (6.8), `NameLinks` and the "Your SYM" card (6.9), the inventory (6.10) in three slices that each ship alone: **3a** Trades, Position, Proposal, Stock (walk W1); **3b** Home, Portfolio, Research and the value lists (W2); **3c** News, Ledger, Activity, What Claude knows, the palette's name rows (W3, W4). The URL parameters in 6.11 ship with the slice that needs them | L |
| **4. Plain English** | `glossary.ts`, `Term`, `Caption`, the stub cue; Home's two cards (and the split); Glossary and Risk limits cards; Portfolio, Trades, Research and bot captions; each item in 8.6 as verify-then-write | M |
| **5. Weekly candidates** | the scan's `group`; the API window, models, router, tests and docs; `/research/candidates`; Research's summary card, Universe's line, More's row, the palette entry; Universe's `?add=` | M to L |
| **6. Telegram wording** | The "Mandate:" lines of the end-of-day scoreboard (`src/notify/formatters.py`, around lines 2159-2188) follow the console's terms from Phase 4, and their tests; the doc rows for `formatters.py` in `CLAUDE.md`'s table. The builder greps `src/notify` for the other renamed terms first and lists them in the plan | S |

**Order and dependencies.** Phase 3 needs Phase 2 (the trail and `useUrlState`). Phase 5's candidate rows use Phase 3's
`TickerLink` and `NameLinks`; if Phase 5 ships first it carries plain links and Phase 3 upgrades them. Phase 6 needs Phase 4's
final wording. Phases 1, 2 and 4 are independent of each other and can run in parallel in separate worktrees. If the
owner wants the biggest change first, build 2 then 3a: that is the BAC example end to end.

## 11. Documentation and DESIGN.md that change

- **`web/DESIGN.md`**, with a Decision Log entry (amend mode, affected sections only): Layout (a phone top bar; Mandate and
  Protections wording; Home's phone order, which is already stale at `DESIGN.md:306-308`); Components (`NavTrail`,
  `BackLink`, `Breadcrumb`, `TopBar`, `TickerLink`, `ContractLink`, `ProposalLink`, `DayLink`, `NameLinks`, the "Your SYM"
  card, `useUrlState`, `Term` and the stub cue, `Caption`); a new "Navigation" section stating the trail, the four rules of
  6.8 and the URL-state rule of 6.11; Surfaces for Home, More, How it works, Research, Universe, Position, Stock, Proposal,
  and a new "Weekly candidates"; the rule at `DESIGN.md:909-910` (approval detail returns to Trades) changes.
- **`web/CLAUDE.md`**: layout entries for `app/research/candidates`, `features/community`, `components/nav/`, the shell
  pieces; a new invariant ("a name, contract, proposal or day that has a page is a link; a row that is a link holds none");
  correct the stale `FactCard` mentions and the command-site list (`features/trade/ManualOrder.tsx` is also a command
  site).
- **`ARCHITECTURE.md`**: the `src/api/` folder guide (`community_files.py`, `models/community.py`, `routers/community.py`)
  and the `src/community/` note on `group`.
- **`SETUP.md` section 24**: the weekly scan now has a page; what each state means.
- **`STATUS.md`**: the page built, and that the first real report is still to be checked.
- **`docs/web/api.md`**, `docs/web/openapi.json`, `web/lib/api-types.ts`.
- Phase 6 (Telegram wording): `ARCHITECTURE.md`'s `src/notify/` description, `README.md`'s and `SETUP.md`'s Telegram text
  wherever they quote "Mandate:", per the mandatory-doc table; the builder greps for each.
- No new config key, no new Telegram command, no new command kind, no new ORM model: the mandatory-doc table's other rows
  do not apply.

## 12. Decisions, open items, and a separate bug

**Decided by the operator on 2026-12-09: yes to all four, as recommended:**
1. **The phone top bar:** build it (it changes `DESIGN.md`'s "no header on a phone").
2. **Renaming your own terms:** the console says "Against the market" and "Market-fall limit"; Telegram's end-of-day
   "Mandate:" line follows, as Phase 6. I asked this as "whether Telegram's wording should follow" and read the yes that way.
   If the operator meant to leave Telegram alone, drop Phase 6; nothing else depends on it.
3. **Leveraged names on the candidates page:** show a "Leveraged fund" word and still offer the add.
4. **Approval detail opened from Home returns to Home**, reversing `DESIGN.md:909-910`.

**Open for the operator:** none that changes what gets built. The calls below are mine; change any.

**Calls I made** (a sensible builder could have chosen otherwise; change any of them):
- **The trail, not `?from=`.** A per-tab list in `sessionStorage` (6.2). The cost is state that lives in the browser: it
  resets in a new tab, which falls back to the section parent.
- **Desktop breadcrumb.** Shown from 768px up, hidden on a phone, where the BackLink does the work. Drop it if it feels like
  clutter; the BackLink alone satisfies G6.
- **`NameLinks` hides a pill the name has no use for and shows one whose read failed.** The alternative, a disabled pill,
  adds a control that does nothing.
- **A bare symbol always links to the stock page**, even for a name the research service does not know; the stock page's
  not-found state is made useful instead of withholding the link.
- **"Your SYM" reads `GET /options/approvals?symbol=` and `GET /portfolio/positions`** rather than a new endpoint, so
  its proposals cover about two weeks (the API matches through a candidate row purged after 14 days).
- **"Growth" is the value book's Quality growth list** (and "value" its Deep value list), the only growth concept in the
  web code.
- **The phasing order** in section 10: trail and top bar first, then depth in three slices, with the owner's own example
  (3a) first.
- Route and name: `/research/candidates`, "Weekly candidates" (the two audits proposed "Weekly candidates" and "New names to
  consider"; I took the first, which avoids "scan").
- The page links to Universe to add, rather than hosting the add flow (section 7.5).
- The back link stays in page content, not in the phone bar.
- v1 shows the newest report only; an earlier-reports picker is later.
- v1 shows Python's reasons verbatim rather than a structured pass/fail list.
- Classifying two Protections rows as extra-risk by name in the web mapping, not through the API.
- The failed-run state reads the scheduler's state file plus a grace period; the runner is not changed to write a marker
  (a run killed by the launcher's timeout could not write one anyway).

**A separate bug, not in this spec:** `src/api/routers/portfolio.py:258` counts an option with an unknown delta as 0 in the
account's net delta (`(p.delta or 0.0)`), so the account figure can understate while the Portfolio name card shows n/a. It
breaks "unknown is never zero". It needs its own fix and test.

**Not verified for the depth work (6.2, 6.7 to 6.12):** I read the link sites in code; no agent audited them and no browser
was opened. Unobserved: how `router.back()` and the trail behave together under Next's App Router (scroll restoration,
the browser's forward button), whether a link opened in a new tab copies `sessionStorage`, and whether five wrapped pills
fit at 390px. The walks in 6.12 are there to settle these. I did not read every component that prints a ticker; the
grep in 6.10 is the builder's way to find the rest.

**Not verified by either audit:** no browser was opened, so hover, focus order, contrast and real hit areas are unobserved.
The claim that More's links start about 550px down a 390px phone is estimated from card order. Whether the owner's private
`config/settings.yaml` has `community.enabled: true` was not read (the example ships `false`). Whether the web Add path is
exercised by any name in a populated report is untested because no populated report exists.

## 13. Findings register

Source: **B** both audits independently, **O** Opus only, **S** Sonnet only. Status: **V** verified by me against the code,
**R** relayed from an agent's `file:line` read and not re-read by me.

| ID | Finding | Src | Status |
|---|---|---|---|
| N1 | Position pages: no current item in rail or tab (`lib/nav.ts:15-23`) | B | V |
| N2 | Back links fixed to one parent; seven bespoke copies | B | V (position, explain) |
| N3 | How it works has no back link | B | V |
| N4 | Phone hides Research, News, search, bot state under More; More opens on settings | B | V |
| N5 | More has a duplicate row (`more/page.tsx:13,17`) | B | V |
| N6 | Pending count on the rail only | O | V (TabBar has none) |
| N7 | No link from holdings to stock page | O | V (grep) |
| N8 | Halt is three taps on a phone; banner not tappable | S | V |
| N9 | Refresh icon, two meanings | B | R |
| N10 | Ticker links look like text until hover | B | R |
| N11 | No skip link | B | R |
| N12 | Manual order a muted link, missing from search | B | R |
| N13 | Tab label 11px | B | V |
| N14 | Wordmark not a link | B | R |
| N15 | Three similarly named trade lists | S | R |
| N16 | Two Systems, two Watchlists | O | R |
| N17 | "Set a target" lands at the top of More | O | R |
| C1 | No web surface for the scan | B | V |
| C2 | API needs its own file reader; may not import `src.community` | B | V (`test_community_fence.py`) |
| C3 | A web-added name skips the sector limit | B | V (`risk_engine.py:113-115,177`) |
| C4 | Web Add and stock page 404 for names outside the research directory | S | V (`deps.py:75-89`); the absent symbols R |
| C5 | Grouping exists only in the markdown renderer | O | R |
| C6 | A failed run leaves no trace but the scheduler state | B | R |
| C7 | Only an empty run exists on disk | B | V |
| J1 | Mandate, NLV return, Breach, Protections unreadable | B | V |
| J2 | Protections lists two risk-adding features as protections | O | V (`envelope_switches.py:379-385`) |
| J3 | How it works says a removed 1.5x cap applies | O | V (`value.yaml:17`) |
| J4 | Stub explained lines have no cue | S | V (`Stub.tsx:46-54`) |
| J5 | `title=` is hover-only | B | R |
| J6 | No Term primitive, no glossary; `FactCard` does not exist | B | V |
| J7 | "Buying power used" is cash secured over buying power | O | V (`portfolio.py:260-263`) |
| J8 | Slow breaker definition | O | V (`SETUP.md:2359-2370`) |
| J9 | Autonomy governs opening only | O | V (`schemas.py:95-106`) |
| J10 | Net delta counts unknown as 0 | O | V (`portfolio.py:258`) |
| J11 | Mixed realised and realized | S | R |
| D1 | Back is one fixed parent, so a path of more than one step cannot be retraced (seven bespoke links; Position's always says Home, Stock's always Research) | Operator + me | V (`PositionPage.tsx:25-32`, `StockPage.tsx:36-46`) |
| D2 | The Traded card's only link is "Details" to the proposal; the ticker and contract are text | Operator + me | V (`TradeCard.tsx:56-108`) |
| D3 | The Proposal page has no link but Back, so a proposal leads nowhere | Me | V (`ApprovalDetail.tsx:34-46`; no other `Link`) |
| D4 | The Stock page says nothing of your positions, proposals, wheel, ledger or news brief | Operator + me | V (`StockPage.tsx`; no read of positions) |
| D5 | Symbols and contracts are text in Portfolio name and campaign cards, Activity orders, ledger trades, Home value and sector cards, What Claude knows | Me | V (`PositionsView.tsx:84`, `CampaignRow.tsx:37`, `OrdersTable.tsx:70`, `TradesTable.tsx:51`, `ValueCard.tsx:79`, `SectorCard.tsx:65`, `PlanCard.tsx:26`) |
| D6 | The ledger ticker page has no outward link | Me | V (grep: no `href` in `TickerView.tsx`) |
| D7 | The Research list tab, Portfolio search and campaign filters, News feed filters, Activity's month and fills list are local state, so Back returns to the default | Operator (value, growth) + me | V (`TopOpportunities.tsx:25`, `PositionsView.tsx:138`, `CampaignsView.tsx:108-109`, `NewsFeed.tsx:24-25`, `FillsView.tsx:29-30`) |
| D8 | The Portfolio and Position pages' working links (row to position page) are real and shared; a row that is a link must not hold another | Me | V (`PositionRowItem`, `HistoryView.tsx:131,227`) |
