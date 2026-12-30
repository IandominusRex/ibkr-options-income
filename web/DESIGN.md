---
version: alpha
name: IBKR Income
description: A private options-income console for one operator who approves deterministic covered-call and cash-secured-put proposals, checked at a desk during US hours (Singapore night) and on a phone in daylight.
colors:
  primary: "#a6eb6e"
  primary-deep: "#8fdb55"
  on-primary: "#111410"
  on-primary-dark: "#0f110f"
  ground: "#f2f4ef"
  surface: "#ffffff"
  sunk: "#e6eadf"
  sunk-deep: "#d9ded3"
  ink: "#111410"
  ink-muted: "#575d55"
  control-edge: "#7a8276"
  hairline: "#dce0d7"
  perforation: "#c9cfc2"
  gain: "#187a42"
  loss: "#c8322f"
  flag: "#fff1d6"
  on-flag: "#6b4500"
  unknown: "#61685d"
  ground-dark: "#0f110f"
  surface-dark: "#191c19"
  sunk-dark: "#232723"
  sunk-deep-dark: "#2c312c"
  ink-dark: "#eef1eb"
  ink-muted-dark: "#a3aa9f"
  control-edge-dark: "#7d8579"
  hairline-dark: "#262a26"
  perforation-dark: "#3a4038"
  gain-dark: "#5bd58a"
  loss-dark: "#ff7468"
  flag-dark: "#3a2e12"
  on-flag-dark: "#f5cf7a"
  unknown-dark: "#8a9286"
typography:
  display:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 2.875rem
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: -0.025em
  headline:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 1.5rem
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: -0.015em
  title:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 1.0625rem
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: -0.01em
  body:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.5
  caption:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 0.8125rem
    fontWeight: 400
    lineHeight: 1.45
  control:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 0.84375rem
    fontWeight: 600
    lineHeight: 1.5
  label:
    fontFamily: "Hanken Grotesk, system-ui, sans-serif"
    fontSize: 0.75rem
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: 0.04em
  figure:
    fontFamily: "Red Hat Mono, ui-monospace, monospace"
    fontSize: 0.84375rem
    fontWeight: 500
    lineHeight: 1.45
    fontFeature: '"tnum" 1'
rounded:
  sm: 6px
  md: 12px
  lg: 18px
  sheet: 24px
  full: 999px
spacing:
  xxs: 2px
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.title}"
    rounded: "{rounded.full}"
    padding: 11px 18px
  button-primary-hover:
    backgroundColor: "{colors.primary-deep}"
    textColor: "{colors.on-primary}"
  button-secondary:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink}"
    typography: "{typography.title}"
    rounded: "{rounded.full}"
    padding: 11px 18px
  button-secondary-hover:
    backgroundColor: "{colors.sunk-deep}"
    textColor: "{colors.ink}"
  button-quiet:
    textColor: "{colors.ink}"
    typography: "{typography.title}"
    rounded: "{rounded.full}"
    padding: 11px 18px
  button-quiet-hover:
    backgroundColor: "{colors.sunk}"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: 16px 18px
  disclosure:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: 10px 12px
  stub:
    textColor: "{colors.ink}"
    typography: "{typography.figure}"
  status-word:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: 1px 8px
  status-word-flag:
    backgroundColor: "{colors.flag}"
    textColor: "{colors.on-flag}"
  status-word-today:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
  strategy-switch:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.control}"
    rounded: "{rounded.full}"
    padding: 4px
  strategy-switch-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.ground}"
  range-chip:
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.full}"
    padding: 4px 11px
  range-chip-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.ground}"
  filter-chip:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.full}"
    padding: 4px 11px
  filter-chip-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.ground}"
  meter:
    backgroundColor: "{colors.sunk}"
    rounded: "{rounded.full}"
    height: 8px
  meter-fill:
    backgroundColor: "{colors.primary}"
  rail:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.body}"
    width: 200px
  tab-bar:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    height: 64px
  sheet:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
    padding: 24px
  bot-card:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink}"
    typography: "{typography.caption}"
    rounded: "{rounded.md}"
    padding: 10px
    halted-banner:
    backgroundColor: "{colors.flag}"
    textColor: "{colors.on-flag}"
    typography: "{typography.body}"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: 8px 12px
  calendar-day:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    height: 52px
  calendar-day-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.ground}"
---
<!-- da-vinci schema=1 status=ratified updated=2026-12-09 -->
# Design System: IBKR Income

## Overview

**The payslip.** Options income is a wage your capital earns, so the console reads like one: every
proposed trade and every month ends in a short perforated stub (premium in, buybacks and
commissions out, net, and what that is a year). The account value still leads the home screen, as
in any brokerage app, but the payslip is what this console has that a brokerage app does not. It
shows the money the system is *earning*, line by line, in sums you can check by eye.

The mood is calm, plain and exact: sage-tinted paper, white cards, near-black ink, and one bright
lime that only ever means "act here". It borrows Robinhood's quiet hierarchy (one huge number, a
chart, rows without table chrome), Wise's transparent arithmetic and consequence-first sentences,
and Puthouse's trade-at-a-glance cards with the reasoning beside them. It refuses the casino
(confetti, celebratory flashes, streaks), the marketing page, the SaaS KPI-tile grid, crypto neon,
and pages crammed with everything at once.

Key characteristics: one bold number per region; everything secondary collapsed behind a
disclosure until asked for; math as a visible sum, never a bare percentage; words for states, not
colours; nothing animated except the thing you just touched.

## Colors

**Restrained.** Tinted neutrals carry the whole interface; lime is reserved for primary actions;
green, red and amber are reserved for meaning. Every light token has a `-dark` twin with the same
role.

- **Sage paper** (`ground` / `ground-dark`): the page itself. A green-grey tint, so white cards sit
  on it by lightness alone.
- **Card white** (`surface` / `surface-dark`): every card, the rail, the tab bar, sheets.
- **Pressed sage** (`sunk`, `sunk-deep` / `sunk-dark`): fills *inside* a card: the Why disclosure,
  secondary buttons, unselected chips, the meter track.
- **Ink** (`ink` / `ink-dark`): text, the hero chart line, the selected chip fill, the focus ring.
  **Muted ink** (`ink-muted` / `ink-muted-dark`) for labels and secondary lines (6.1:1 on paper,
  6.8:1 on white, 5.5:1 on pressed sage; 6.4:1 and up in dark).
- **Lime** (`primary`, hover `primary-deep`, label `on-primary`): primary buttons (Review, and the
  phone's proposals banner Open), the pending-count badge, the pay meter fill, and the one "Expires
  today" status. Nothing decorative: text selection is an ink fill, never lime.
- **Gain / Loss** (`gain`, `loss` and dark twins): signed money only, always paired with a `+`/`−`
  sign or the words "open P&L", never as the only signal.
- **Flag amber** (`flag` with `on-flag`): warnings that need attention without being a loss,
  such as "Assignment likely", a degraded data source, or a stale quote.
- **Unknown** (`unknown` / `unknown-dark`): the hatch texture behind "n/a". Unknown is never zero.
  As text the grey passes AA anywhere small "n/a" sits: 5.76:1 on white, 5.20:1 on paper and
  4.72:1 on pressed sage (dark: 5.35:1 on the card, 5.90:1 on the page, 4.72:1 on the pressed
  fill). Only the hover fill (`sunk-deep`) falls to AA-large (4.21:1 light, 4.13:1 dark), and a
  hover is transient. The hatch carries the state either way.
- **Control edge** (`control-edge`): input and checkbox borders (3.6:1 on paper, 4.0:1 on white).
  **Hairline** and **perforation** are decorative separators only and never the sole boundary of a
  control.

**The Lime Means Act Rule.** Lime appears only where tapping does something primary. A screen with
lime on two competing buttons has one too many.

**The Words First Rule.** No state is shown by colour alone: gain carries a sign, flags carry a
word, unknown carries texture and "n/a", selected carries an ink fill. This keeps the existing
`web/CLAUDE.md` honesty rule intact.

## Typography

**Hanken Grotesk** carries everything: display and headings at 800 (the hero number included, at
every size), titles at 700, UI and body at 400 to 600. Its default figures are tabular (verified: "1111"
and "0000" set at equal width), so money columns align without a second face. **Red Hat Mono** is
the stub voice: every perforated sum, the ledger, and fill prices, where the typewriter cadence says
"this is arithmetic".

Scale (fixed rem, ratio about 1.2, no fluid headings on these Operate surfaces): display 46px for
the hero number (38px on phones), headline 24px for page titles, title 17px for card titles and
buttons, body 14px, caption 13px for secondary lines (sub-lines under a row or a figure, the
"Account value" label, the pay pace line, the bot card), control 13.5px semibold for the strategy switcher and the theme toggle (four
segments at 17px do not fit a 390px phone), label 12px semibold with slight tracking for eyebrows,
chips and status words, figure 13.5px mono at 500. Prose (the Explain pages, Claude's review text, news explanations) keeps a 65 to
75 character measure; tables may run wider.

Replaces IBM Plex Sans and Mono, which `web/CLAUDE.md` currently names. That file changes with
the build.

## Layout

Desktop: a 200px rail on the left with Home, Trades, Portfolio, Activity, Research, News, More, and
the bot card pinned at its foot. From 1024px up, Home adds a 340px right column for "needs you" with "Done today" under it; below 1024px the first becomes a one-line proposals banner under the hero and the second moves to the foot of the page. Content max width is
1200px. Below 768px the rail disappears, and a bottom tab bar (Home, Trades, Portfolio, Activity,
More) takes its place, with the pending count on Trades at its icon corner and 12px labels, and a 48px **top bar**
(white, hairline below, the safe-area inset above) carries the wordmark, a Search button and the bot's state, so
"no header on a phone" no longer holds: the bar holds no page title, each page names itself. Everything is one column, in this order on Home: strategy switcher, hero, (under All only) the mandate
card, which holds the account against the market, and the protections strip, then the proposals banner, October pay, the market card, positions, the value card (under All and Value) and Done today. Under any
strategy but All a muted line, "Account-wide cards are under All.", stands where the mandate and the protections would be.

Spacing runs on a 4px base (2, 4, 8, 12, 16, 24, 32, 48). Cards pad 16 to 18px; card stacks gap
16px; sections inside a page gap 24px. Touch targets are at least 44px on phones: compact pills
(the strategy switcher, range and filter chips, the theme toggle) keep their look and carry a
centred 44px hit area below 768px, with row gaps wide enough that wrapped rows never overlap, and
the range chips spread across the phone's width. The one exception is a stub line (24px, WCAG
2.5.8 AA): a 44px line would break the payslip's arithmetic rhythm. DENSITY 5: rows
are compact (about 11px vertical padding), but every card shows one idea, and anything secondary
sits behind a disclosure.

**The One Idea Per Card Rule.** A card answers one question (what am I earning this month, what
needs me, what do I hold). A second question gets a second card or a disclosure, never a cramped
second half.

## Elevation & Depth

Tonal layering only: paper ground, white surface, pressed-sage fills inside. No drop shadows on
cards, buttons or rows, and never a border plus a shadow on one element. A hairline separates rows
inside a card. The single exception is the review **sheet** and the confirm dialog, which rise over
a black scrim at 50% (light) or 60% (dark). The sheet carries one soft ambient shadow so it reads as
lifted off the page beneath: the `--shadow-sheet` token (`0 -8px 40px` black at 18% light, 50%
dark, where lightness does the lifting and the shadow only separates the sheet from the scrim).

## Shapes

Gently rounded throughout: 6px for status words, 12px for inner blocks (the Why disclosure,
inputs), 18px for cards, 24px for the top corners of sheets, fully round for buttons, chips, the
count badge and the meter. The recurring silhouette is the **perforation**: a 2px dashed rule that
opens every stub, the console's only ornament.

## Components

**Proposal card** (Trades and Home): eyebrow with the strategy in words (CASH-SECURED PUT, COVERED
CALL, CREDIT SPREAD), expiry and days left at the right, then a title ("AAPL · Sell $180 put"), then
one consequence-first sentence. Below it, the **Why this trade** disclosure (Claude's review,
collapsed by default, sitting *above* the stub; it carries For, Against and If challenged lines and
is labelled as Claude's view), then the stub, then Review (primary, opens the review sheet) and
Details (secondary, the full approval page). A roll's title names both legs
("NVDA · Roll $250 put Oct 23 → Oct 28", or "$250 → $245 put" when the strike moves), its
sentence says what it buys back and what it sells, and its stub sums Buy back, Sell and the
Net credit (or Net debit) at the quotes it was priced at, which the stub says, so a quote
never reads as a fill. A roll frozen before the 2026-10-11 redesign carries no legs and says
so. Approve and reject happen only inside the sheet,
behind the existing confirmation, so the card itself never decides anything in one tap. Review says
it opens a dialog (`aria-haspopup`). States: loading (a labelled block), empty ("Nothing needs you
right now."), error (a sentence that names the retry), pending, submitted (the receipt replaces the
buttons), decided (the decision line replaces them), and decided elsewhere or expired (a flag
sentence in the review sheet, from the approval's own status, which the open sheet polls). There is
no "stale data" state: the API carries no stale signal for a proposal, and its premium is the
frozen scan quote, which the card never presents as a live price.

**Stub**: the perforation, then two to four `figure` lines, then a total line with a hairline above.
Each line is a button (at least 24px tall) that toggles a one-sentence explanation beneath it. Unknown inputs render
"n/a" with hatch; a total built on an unknown says so in words instead of summing. An explained line's label
carries the same dotted underline as a Term, and nothing else changes (the line stays a button).

**Term** (`components/ui/Term.tsx`, web wayfinding Section F): a word the system coined, shown as its label with a
dotted underline in the muted ink (`decoration-muted`), a native `button` with `aria-expanded` and `aria-controls`.
It opens one sentence in place beneath its line (13px muted, no float, no shadow, no popover) that ends with a link,
"More on How it works", to the term's anchor in the Glossary. Escape closes it and returns focus to the label. It
reads `features/explain/glossary.ts` by slug; an unknown slug throws outside production. A Term is placed in a label
column or on its own line, never inside a row that is itself a link (`PositionRowItem`), never inside the figure
column and never inside a protected control; the explanation of a word on a link row sits in one line of Terms above
the rows. **Caption** (`components/ui/Caption.tsx`): a muted 13px line under a card title that says what the card
is, always visible. A caption never states a number that lives in config ("a set share", "a set band").

**October pay card** (Home): collapsible. Closed, it shows the title (never wrapped; on a narrow
phone the whole figure drops below the title, and "of $target" never splits from its amount), net so far against target, the lime
meter, and "71% of target · 18 days left". Open, it shows the month's stub. The target is set on
More (see the **Income target card**): a fixed amount, a percent of the month-start account value,
or a percent of an amount the operator names. With no target it says "No target set" and links to
More ("Set a target in More", below the disclosure, because a link inside the disclosure's button
would nest interactive elements); a percent of the account with no month-start value (the first
month after install, a journal gap) says "Target n/a · needs the month's opening account value"
(hatched n/a); either way the meter is hatched. An unknown progress reads "n/a of target" (hatched
n/a). One day left reads "1 day left". Under All, a month in which the value book sold shares
adds a second, separate stub beneath the pay stub ("Value book, realised"), so the share sale never
reads as a line of the sum above it: it is a capital gain, outside the net, the meter and the target.
Under Value the card is "November value book" with that realised result, the commissions ("not
recorded": value.db holds none, a hatched n/a) and the net; an unread book is a flag word "Value
book unavailable" and a sentence, with n/a, never $0. When the spreads book cannot be read, a flag word "Spreads
unavailable" and a sentence say so: a spreads-only month shows n/a, never $0, keeps its target and
reads "n/a of target", and an all-strategies month says its total leaves spreads out.

**Strategy switcher**: a segmented control on a white pill track, one button per kind of trade:
All, CSPs, CCs, Credit spreads and Value, each with its live count (Value's is the value book's
proposals that wait on a tap, from `GET /value/book`; no count when that book cannot be read). It
sits at the very top of Home and Trades; Trades has no Value, since the book has no proposals or
history there, and reads `?strategy=value` as All. The selected button takes an ink fill (never lime or green) and `aria-pressed`. It scopes
everything below the hero: proposals, October pay (that strategy's premium and stub), and
positions. The account-value hero stays account-wide, because account value cannot be split by
strategy honestly. The choice is kept in the URL (`?strategy=csp`), so a link or reload keeps it.
On Trades it also picks which views exist: the wheel (All, CSPs, CCs) gets Proposals, History and
Assessed; Credit spreads gets Spreads only, so the view chips are hidden there.
The Positions card carries the same tabs as smaller chips, plus Shares. Under Value, October pay
becomes the value book's own stub with no target meter ("The income target counts options income
only."); the book's proposals are decided on the Value card, and "Needs you" lists each one as a row that
jumps to it (see **Surfaces, Home**).

**Account hero** (Home): "Account value", the number (display, 38px on phones, 46px from 768px),
then today's signed change in words ("+$1,234.50 (0.50%) today"; a genuine zero is neutral ink; an
unknown change reads "n/a today · last value <date>", hatched n/a), then the line chart (ink, no
fill, never animated in) and the range chips, with a **calendar button** at the end of the chip row (it opens the realised P&L calendar). The chart library's licence link is the Credits card on More, and its own logo is off so nothing sits on the line. The chart scrubs by pointer and, as a slider, by
keyboard (arrows, Home, End); the number follows the scrub. Loading is a hero-shaped skeleton.
In market hours (09:30-16:00 New York time, weekdays) a headline older than 30 minutes, the
positions card's rule, shows the flag word "Delayed" and its age beside "Account value"; a last
close after 16:00 or at a weekend is the right headline and is never flagged.

**Positions card** (Home): the title, "Sorted by expiry", a search field (the **Search field**), filter chips (All, CSPs, CCs, Credit spreads, Value, Shares, each with its count, which follows the search), then position rows.
The value book's shares are rows of their own under a "Value book" group heading (list, average cost, next exit
as words, open P&L), never merged into the wheel's share row on the same name: the two counts stay apart,
and the Shares chip counts the wheel's only. An unreadable value book is said in words ("The value book could not
be read, so its shares are not listed."), never "none". A delayed portfolio snapshot shows a
flag word "Delayed" and its age; an unreadable spreads book is said in words ("Credit spreads are
unavailable right now."), never shown as "none open".

**Position row**: the whole row is a link to the position's page (a muted chevron at its right edge says so). Ticker and contract bold, then a status word, then a muted sub-line (expiry,
coverage, % of premium kept); value right-aligned with its label beneath ("sold for", "open P&L").
Status words: Expires today (lime); Assignment likely and In the money (flag); At the money and
Out of the money (sunk). They come only from fields the API returns (expiry, assignment risk,
moneyness). A position with none of those known shows no status word rather than a guessed one.

**Roll card** (Position page, a held short option only): "Roll", then each alert the monitor
fired on this contract (the trigger as a flag word, its age, the detail, and Claude's stored
view labelled "Claude's view"), or "No roll alert has fired on this contract."; one sentence
("Proposing a roll prices one now and raises it for your approval. Nothing trades until you
approve it."); then **Propose a roll** (secondary, never lime), which opens the existing
confirmation; the command receipt follows, and "No qualifying roll" is a plain answer, not an
error. Home's position rows carry a flag word **Roll alert** when an alert has fired on that
contract.

**Needs you** (Home, from 1024px): a right column of proposal cards under "Needs you · N
proposals". Below 1024px it becomes the **proposals banner**: one card, "2 proposals need you",
the first names, and a lime Open that goes to Trades. A value proposal waiting on a tap is named
there too, and a banner with only value proposals reads "1 value proposal needs you" with a secondary
Show that jumps to the Value card instead of the lime Open.

**Review sheet**: a bottom sheet on phones, a right-side sheet on desktop, portaled to the page so
a resize across a breakpoint never hides it. One step at a time:
(1) the trade, its stub and Why, with Approve; (2) the existing confirmation (exact contract and
count); (3) in live mode only, the separate LIVE confirmation. Then the command receipt in place.
Focus is trapped, Escape closes, and focus returns to the trigger; when the focused control leaves
the page (a confirmed decision disables Approve), focus goes back to the sheet, which shows an
inset ink ring only to keyboard users. **Exception (2026-10-14):** Approve, Reject and both
confirmations are the existing protected safety components (`DecideControls`, `ConfirmAction`),
which keep their legacy bordered `rounded-sm` buttons, so Approve in the sheet is not lime and not
round. Restyling them is a separate, reviewed change to safety files; until then the sheet's own
type and spacing frame them.

**Bot card** (rail foot; on phones, on More): running or halted in words ("Bot running · paper",
"Wheel halted · paper"), mode (paper or live), the autonomy rung, and a flag line when the trading
service is not draining commands; a labelled loading block holds its place. It opens the Bot sheet
(`aria-haspopup`): Halt is one tap; Resume needs the typed word RESUME; rung changes confirm first;
the not-draining warning sits above the controls. The same exception as the review sheet applies:
`HaltControl`, `AutonomyControl` and `RollModeControl` (Auto-execute or Propose only; a native select like the rung's, confirmed only when moving to Auto-execute) keep their legacy bordered Halt and native selects. Halted
state also shows a full-width flag banner on every page, worded for the wheel ("Wheel trading is
halted"), since credit spreads have their own halt.

**Rail and tab bar**: the 200px white rail opens with the wordmark, then an outlined **Search** field
(the magnifier, "Search" and a muted "⌘K") that opens the search palette, then the seven destinations
with an ink-on-sage current row and the lime pending count on Trades (Research's icon is a telescope, so
the magnifier means search alone); the wordmark is a link home. Both the rail and the tab bar are the one
"Main" navigation (the rail from 768px, the tab bar below it). The phone tab bar (64px, white, hairline above)
holds Home, Trades, Portfolio, Activity and More with 12px labels and the same lime pending count at the Trades
icon's corner (the link's name reads "Trades, 2 waiting"), and marks More current on Research, Universe,
stock and News pages, which a phone reaches through More. A position's page belongs to Portfolio.

**Top bar** (`TopBar`, phones only): 48px, `surface` white, a hairline below, the safe-area top inset above it. The
wordmark ("IBKR Income", a link home) on the left; on the right the bot chip and a 44px Search icon button
(`aria-label="Search"`, opens the one palette). The chip is a `StatusWord` in a 44px button: "Running · paper"
neutral, or "Wheel halted" in the flag word; it opens Bot controls. While the controls load a labelled block holds
its place; if they cannot be read it says "Bot status unknown" in muted text, never "Running". It has no page title
and is not a banner landmark (`role="presentation"`). The halted banner sits directly under it, and its words end
with "Bot controls" as an underlined button that opens the same sheet.

**Bot sheet host** (`BotSheetHost`): the console's one Bot controls sheet, mounted once in the root layout and opened by
`openBotSheet()` (`lib/bot.ts`, an event like `lib/search.ts`) from the rail's bot card, the top bar's chip, the halted
banner and the palette's Bot controls entry. If the controls could not be read it says so instead of showing controls.
Its content is `BotSheet`, unchanged.

**Back link, breadcrumb and page trail** (`BackLink`, `Breadcrumb`, `PageTrail` in `components/nav/`): the Back link is a
chevron then "Back to <place>", `text-content`, 13px/600, 44px tall on a phone and 32px from 768px, underlined on hover.
It is a real link (a new tab works); a plain click on the page just before this one in the trail goes back through
the browser's history, so scroll and the page's own state return. From 768px the breadcrumb sits beside it: muted
chevrons, earlier pages as underlined links, this page last in semibold ink and not a link, at most four shown with an
ellipsis for older ones. `PageTrail` is the pair; a page names its own entry with `useCrumb` ("BAC proposal" for
`/trades/7`, "AAPL $180 put" for a position). `NavTrailProvider` (`components/nav/NavTrail.tsx`) is mounted once in the
root layout and keeps the trail in `sessionStorage`.

**Page header** (`PageHeader`): the back slot first (`PageTrail`, none on a top-level page), the 24px/800 title as the
page's one h1, one muted line under it (the dek, at most 65 characters wide) and the page's actions on the right of
the title (Refresh, a link to a sibling page), in that DOM order; to the eye the dek takes its own full-width line under
the title and the actions, so a phone keeps the actions beside the title instead of dropping them under the sentence. A plain div, not a banner landmark. Trades, Portfolio,
Activity, Research, News, Universe, How it works, What Claude knows, the news ticker page, Manual order and the two
ledger pages that have a plain title use it; Home keeps its hero, and the Position, Stock, Proposal and ledger ticker pages keep their own
headers, which carry status words and a figure face beside the title.

**`useUrlState`** (`lib/useUrlState.ts`): one piece of a page's state kept in the address, so Back, a reload and the
trail return to it: a value from a list, or a ticker-shaped value read upper-cased. It writes with `router.replace`
(never a push), the default value removes the parameter, and every other parameter is kept.

**More**: six groups, each under a small muted heading (13px/600): Look things up (a Search row first, since a phone has no rail and no shortcut, then Research, Universe and News), Records (Ledger, Import a statement), Learn (How it works, What Claude knows), Bot (the bot card), Settings (the theme toggle, the income target card) and System (system status, Credits: the chart library's licence link). There is no Value book row: the book has no page of its own, and its candidates lead Research.

**Regime and limits card** (What Claude knows): "Regime and limits", with when it was recorded at the right of the title. Per index (SPY, QQQ) a heading, the regime as a status word (flag amber above normal, neutral at normal), one plain line (the daily base, what raised it today, a bottoming-signal ease, or "Matches the daily base") and the CSP limits as figure lines under a perforation: Budget and Per trade as a percent of the normal limit, New puts a day ("No limit" or the count), Guaranteed lots a day. Up to three flag lines come first when they apply, each a flag word with one sentence beside it, in this order: "Off in config", "Suspended today" (`/regime off`, the limits shown are not applied) and "Cuts paused today" (today's circuit breaker has tripped: "The circuit breaker tripped, so Claude's size cuts are recorded but not applied until tomorrow"). Below the indices, the leveraged-ETF ceilings grouped by multiple ("3x (TQQQ, SOXL): 60% of the regime's size when calm, 30% when the name or its market is under stress") and Claude's size cuts as a sentence ("applied (paper)", "recorded only (live)"). When today's circuit breaker has tripped (Claude zeroed most of the day's auto puts) the cut sentence says so itself ("applied (paper), paused today.") so it is true when read alone, and the flag line above carries the state. The breaker is a flag word, not a plain sentence: it is the one state on the card besides `/regime off` that changes what happens today, so it joins that stack, in the first screen at phone width, instead of sitting below both indices. What the limits mean sits in a closed plain Disclosure. No regime yet: "No regime recorded yet" with a hatched n/a.

**Picture card** (What Claude knows): the stories first, each a bold title, "since Oct 12", and, when Claude wrote one, a "Claude's description" line and its evidence ids in the figure face; a stale picture says so above them in a flag line with the time and says to treat the stories as out of date. The numbers (figure lines numbered F1, F2 to match the evidence ids), SPY's seasonality (with a neutral "Weak signal" word) and the coming events sit in a closed plain Disclosure. The card's header says when it was rebuilt, in New York time; the other cards put their own time or window ("Recorded", "Last 7 days", a count) in the same place.

**Call row** (What Claude knows): the call's name in bold and its blocks as a wrapping row of neutral status-word chips. The chips are not controls: they are list items, with no hover state and no pointer.

**Dropped row** (What Claude knows): the story's headline, a muted line "Claude's reason: ..." with the judgement time, and for a story the market promoted afterwards a flag word "Promoted" with "The market moved +1.2% after it." The first five show; "Show all N" reveals the rest. A line says how many stories nobody reviewed.

**Name row** (What Claude knows): ticker bold, then words (Held; Stock, ETF or Leveraged ETF; Health with its first reason on the next line, flag amber for weak, "Health" with a hatched n/a when a stock's fundamentals could not be read, and no health word at all for a fund, which has none), then an inline "Claude's story" label ahead of the story and its evidence ids (or a hatched n/a and "No story right now."), a small label "Reported in news (not computed by the system)" above a short list of figures Claude quoted from the cited news (at most three, one per line with a gap between them, each ending in "Evidence: C8123" in the figure face on one unbroken run; the list is a labelled `ul`), shown only when there are some and never inside the story's own line, an inline "Upcoming" label ahead of each verified date and title, each followed by a small muted note "(title: Claude; date found in C8123)" with the cluster id in the figure face on one unbroken run (only the date is checked against the cited news; the title is Claude's own words, and the note says so, as the prompt's note does), and a muted line "Notes rebuilt 1:00 PM ET" or, when the last rebuild failed, a flag word "Stale" with the time of the notes. A plain Disclosure ("Profile and numbers") holds "Claude's summary, general knowledge" and the numbered facts.

**Disclosure**: a summary row with a round chevron chip that rotates 180°, `aria-expanded` on a
real button, focus ring in ink. The whole pressed-sage block is the button (at least 44px tall);
the panel appears in place beneath it.

**Buttons**: primary lime, secondary pressed sage, quiet (no fill, sage on hover, e.g. the sheet's
44px Close), all fully round, 17px title type. Hover deepens one step;
focus-visible draws a 2px ink ring at 3px offset; pressed scales to 0.98 when motion is allowed;
disabled drops to muted ink (a primary or secondary button on sunk, with no lime; a quiet button stays transparent and only dims); loading keeps the label and adds "…" (no spinner when the wait is a
command poll, since the receipt already states progress).

**Range chips** (1D 1W 1M 3M YTD All): selected is an ink fill, never lime or green, so selected
never reads as "up".

**Status word**: label type on a 6px-rounded fill: neutral (muted on sage), flag (amber), today
(lime, "Expires today" only).

**Trade card** (Home, "Done today", and the Position page): a proposal card's anatomy for a trade that
has happened. Eyebrow in words (OPENED, CLOSED or ROLLED, then the kind of trade; a value-book fill reads BOUGHT or SOLD · VALUE BOOK) with the fill's
clock time (New York) or, on the Position page, its date; a title ("AAPL · Sold $180 put",
"KO · Bought back $68 put", "NVDA · Rolled $160 call to $165"); one sentence (an opened trade: what
you collected and the consequence; a closed or rolled one: the reason); the reasoning collapsed
above the stub (an opened trade: Claude's review, labelled; a close or roll: "Why it closed" or
"Why it was rolled", "the system's rules", plus "and Claude's view" when a line is Claude's, which
carries Claude's name in its label; a value fill's title is "Bought 10 GOOGL" or "Sold 5 GOOGL", its reasoning
"Why it was bought" or "Why it was sold" with Claude's call labelled as Claude's, and its stub is the price a share
and the cost, or the realised result, with no commission line because the book records none); then the stub, which sums the whole trade (opened: Premium,
Commission, On $X held, A year; closed: Premium collected, Bought back, Commissions, Net P&L, with
"Net on this leg" for a roll). An opened or rolled card says who approved it under its sentence
("Approved by the system", "Approved by you, on the web", "Approved by you, in Telegram"), from
the stored record only; a card whose decider was not recorded says nothing rather than guess.
Details (secondary) links to the approval when there is one. No
lime: nothing on it decides anything. The filter pills above the stack are filter chips.

**In-flight order row** (Trades, History, today only): the ticker and the contract bold, then a
state word (Queued, Submitted; Partial is the one flag word), then one line in the figure face:
the limit price, the filled count, the time it was sent (New York) and paper or live, with n/a
hatched where a price is unknown. The humanised detail sits beneath when there is one. A row with
an approval is a link to it (a muted chevron says so). Under the list, one sentence says a working
order is cancelled in IBKR for now, because the web cannot cancel one until order control is built (its own track, after Part 4).
No lime, no button.

**Not-traded row** (Trades, History): the Position row's anatomy. The whole row opens the approval's
detail page. Title in bold with the outcome as a status word (Expired, Rejected, Order cancelled,
Order rejected), then a muted line saying who decided and when it was raised ("Approved by the
system · raised 2:39 AM ET", "Rejected by you, in Telegram · raised 2:39 AM ET", "Expired
unanswered"), from the stored record only; the premium is right-aligned with its label beneath, or
a roll's net labelled "net, as priced".

**History** (Trades): one New York day. The day line ("Mon, Oct 19 · today") with previous and next
(the nearest day with wheel activity, 44px) and Today when the day is not today; then In flight
(today only: the cards you approved in this browser, with their receipts, then the working
orders), Traded (Home's trade cards, two columns from 1024px; this section says so when the
day had none) and Not traded, in that order. A section with nothing in it is left out, except
Traded. Under All, one line sends credit spreads to their switcher.

**Spreads books** (Trades, Credit spreads): the day's spreads as rows grouped by book, each in its
own card: the paper book first, the baseline book (simulated, always the deterministic pick) beside
it from 1024px, then the shadow book when it has rows. A row is "SPY 763/758 put spread", a status
word, the contracts and credit, and the credit taken or the P&L realised at the right; only a
paper spread links to its position page. A paper spread carries **The menu Claude saw**, collapsed
(a Disclosure): the outcome sentence, "Claude's view:" with Claude's reason, then the lettered menu
under a perforation, each row a letter, the strikes, Baseline, Claude's pick and what became of the
chosen item as words (Sent only when the spread filled; otherwise "Chosen, did not trade" with the
stored reason, or "Chosen, no result recorded yet"), and its figures in the stub face. **Other picks** follow as short cards (a skip, a fallback with
nothing sent, a send refusal, a pick whose spread is not on record), each with its menu collapsed.
A menu that no longer parses says "This menu could not be read." beside a small hatched mark, never
with the hatch drawn over the sentence. No lime.

**Assessed card** (Trades, Assessed): one card per symbol. The symbol, its stage counts in words
("score floor: 1 · risk gate: 2", never colour alone) and a chevron open the contracts; each row is
a stage word (Gate rejected is the one flag word), the contract, the reasons in plain sentences
and the score and premium in the figure face. **Promote** is secondary, and only on a row the
system says can be promoted; a row that cannot says why in a sentence instead of a disabled
button. Two labelled filters (Stage, Symbol) sit above the cards.

**Realised calendar** (Home chart, a sheet): each day's realised P&L for a month, as a labelled
table (Mon to Sun), a month total ("Realised in October"), previous and next month (44px). A day
with closes is a `calendar-day` button (no fill at rest, because gain and loss at 12px need white
under them to clear 4.5:1; a ring on hover; an ink fill when selected) showing the day and a
signed figure without the currency sign, which the month total carries ("+413", "−231", "+1.7K", "+12K"; the gain and loss colours never carry it alone); a day
nothing closed is plain text, never "$0". A tapped day lists what closed with each reason and its
result. The month total and each day include the value book's sales; they are named apart, never left silently inside
the options total: a line under the month total ("Includes the value book: +$400.00 from 1 sale"), the figure in the day's
accessible name, and "Of this day's total, the value book" above a tapped day's closes (the sale itself labelled
"Value book"). An unread value book is a flag word and a sentence. A footnote says it is options and credit spreads after
commissions, that share sales are not included (the value book's are the one exception), and that a blank day is not a flat one.

**Search field** (Positions card): a `field` with a magnifier, a screen-reader label (never the
placeholder alone), 16px text so iOS does not zoom, and a Clear button once it has text. Commas
ask for several names; the chips' counts say what each would show with the search applied.

**Field** (More's income target, the search): white `surface` with a `control-edge` border (an
error draws it in loss), 12px radius, the label above, the error below in words, an ink focus ring
on the wrapper when the input has keyboard focus.

**Select** (Activity's Book and Outcome, the ledger Trades filters): the `field` as its trigger with a
chevron that turns 180ms ease-out; the list opens under it as a white panel on a `control-edge` border
(tonal, no shadow; it opens upward when there is no room below), 12px radius, options 44px tall on a
phone and 36px from 768px. The option under the pointer or the arrow keys is pressed sage; the chosen one
is heavier and carries a check, so selection is never colour alone. Arrows, Home, End, type-ahead, Enter
or Space to choose, Escape to close with focus back on the trigger. It replaces the browser's own list so
that the dropdown looks like the rest of the console on every device.

**Date picker** (Activity's Since and Until, System's window, the ledger Trades dates): the `field` as its
trigger, the day written short ("Oct 28, 2026") or "Any day" in muted ink for no day, a calendar glyph at
the right. The panel is the Select's panel: the month between two quiet arrows, the weekdays in 12px
semibold muted, then the days Monday-first (the market week) as 40px circles, 44px on a phone. The chosen
day is an ink fill (never lime), today is a hairline ring, a day outside `min` or `max` is struck through
and cannot be chosen, and a blank is a blank, not a greyed day from the next month. A foot row carries Today
and Clear as quiet text buttons. Arrows move a day or a week, Page Up and Down a month (with Shift a year),
Home and End the week's ends, Escape closes.

**Refresh has two meanings, and two looks** (2026-12-09). **The page refresh** (Stock, News, a news ticker, Trades,
Activity): a quiet round icon button (the circular arrows, muted ink, pressed sage on hover, 44px on a phone) that
spins while it works and asks every query on the page again; nothing is sent. It carries no `title`: its name
(for example "Refresh trades") is read aloud always and shows beside the icon while the button has keyboard focus.
**Asking IBKR** (Home's hero, a position's page, Portfolio): a labelled secondary button, "Update from IBKR"
("Updating" while it works), never an icon alone. It sends the `refresh` command, which reads the live positions and
account from the broker, and then asks for every query on the page again. It says nothing when it worked; when it
did not, a muted sentence sits beside it ("The broker is not connected. These figures are the last reading.").
Never lime: a refresh decides nothing.

**Links** (2026-12-09): an inline text link in prose or beside a figure is always underlined (offset 2px, ink),
because colour alone must not say "link"; a link that is a whole row ends in a chevron instead. A link drawn as a
button is a pill: secondary (sage) for a place to go, lime only for the primary act on the page. Ticker, contract,
proposal and day links in Sections C to E of the wayfinding plan follow this rule.

**Link pieces** (`TickerLink`, `ContractLink`, `ProposalLink`, `DayLink` in `components/nav/links.tsx`; 2026-12-09, Section C):
a name, a contract, a proposal or a day that has a page is one of these, underlined ink (`TEXT_LINK`, 44px tall on a
phone and the text's own height from 768px). `TickerLink` goes to the stock page unless it says otherwise (`to="news"`,
`"ledger"`, `"value"`, named in its accessible name: "BAC news"); `ContractLink` to the contract's position page;
`ProposalLink` is worded "Proposal" (it was "Details"); `DayLink` to Trades, History for that day and stays plain text
when the text is not a calendar day. None sets state: the trail watches the route.

**NameLinks** (`components/nav/NameLinks.tsx`): one row of secondary pills under a page's title, to every other page
about a name: Stock, Your positions, The wheel, Value file, Ledger, News. It wraps on a phone (44px pills; 32px from
768px). The page you are on is plain muted text marked `aria-current="page"`, not a link. A pill the name has no use for
is left out; one whose read has not answered, or failed, is shown (unknown is never none). A page's own pills
(a proposal's Position) come first. It reads Home's, Portfolio's and the stock page's own queries under their own keys.

**Traded card links** (`TradeCard`): one row under the stub, `Proposal · Position · SYM` at 13px, wrapping, with the
dots hidden from a screen reader. A trade with no approval has no Proposal link; on the position's own page the Position
link is left out; a value trade's Position link is its stock page's value block. The sent card and the proposal card
keep their "Details" pill and gain the symbol as a text link beside it.

**Your SYM card** (`features/stock/YourName.tsx`, on the stock page): one card titled "Your SYM" holding the name's
position rows exactly as Home draws them (the wheel's, then the value book's), then "Recent proposals" with one muted
line "The last two weeks or so" and each proposal as a row link to its page. Empty: "You hold no SYM and nothing is
proposed." (with a Value file link when the value book has one). A read that failed is a sentence ("Your SYM positions
could not be loaded right now."), never "none".

**Skip link** (2026-12-09): the first element of every page, "Skip to content", hidden until it has keyboard focus,
then a pill at the top-left above everything (white, one hairline border, no shadow) that jumps to `<main id="main">`.

**Income target card** (More): "Monthly income target": none, a fixed amount, a percent of the
account, or a percent of an amount you name (chips); the fields of the chosen mode with a
plain-English line saying what it means this month ("2% of $100,000 is $2,000 a month."); Save
(primary lime: it is the card's one action), disabled until the draft differs from what is stored;
the command receipt beneath. It says where a config value comes from. Display only: nothing here
reaches an order, so no confirmation step.

**Meter**: an 8px sage track with a lime fill; unknown is the hatched track with no fill, never 0%.

**Account card** (Portfolio): the title, with the age of the reading in words at its right ("Updated 7m
ago") and a flag word "Delayed" when it is older than 30 minutes or degraded; the API's note verbatim in
a pressed-sage block; then the hero, a two-ring donut with net liquidation at its centre (the whole dollars
large and the cents small and muted, "stale" in words when the figure is stale). The outer ring is buying
power used (cash secured against short puts over buying power) and the inner ring is cash as a share of the
account; each is written beside the donut as its title, its percent at 26px/800 and the sum behind it
("$391,600.00 secured against puts, of $536,351.45 buying power"), so no number is read off an arc, and a
miniature of each ring (thick ink, thin grey) keys it without colour. Under the donut, two blocks of figure
lines under perforations (margin and risk; the book), side by side from 640px. On a phone the legend sits
under the donut. A figure we do not have is a hatched n/a and its ring an empty track, never a zero; a ring
never animates in.

**Envelope card** (Portfolio): the title and one neutral status word for what the limits do today ("Not enforced
yet", "Enforced" or "Off"; flag tone only for "Unmeasured"), the volatility label and the age of the measurement at
the right ("Stored IV · Measured 3h ago"), then three short lines: what the status means, which volatility the
options used, the glide week. The two headline measures are blocks of a 13px label, the reading at 26px/800
(tabular, hatched n/a when unknown) and a caption, with figure lines under a perforation in the stub face (limit
today, target, net of long options). The other scenarios are one FigureLines list, each value "gross / net" in the
mono face, a row we cannot value one hatched n/a. A closed Disclosure holds every switch's state in words. A word
("Over limit"), never a colour, says a reading is past its limit.

**Name card** (Portfolio, Positions): one card per underlying. The header holds the ticker bold with its
flag words ("Weak health", "Event <date>") and a muted line of what the name is made of ("100 shares · avg
$182.40 · 1 cash-secured put"), with the price at its right at 20px/800 and where it came from beneath it
("Last price", or "Close Oct 27" for a name held only through options; a hatched n/a when there is none).
Under it the name's open P&L as the card's hero (26px/800, signed, gain or loss with the sign and the words
"open P&L"; n/a when any row's figure is unknown, never the sum of the known ones), then a strip of labelled
figures with no boxes: the shares' value and cost basis (the premium-adjusted one, labelled so, when there is
one), net delta in shares, next expiry with its days, and cash secured by the short puts. The strip follows
the type chip, so a CSP view carries no shares figures. A perforation, then Home's position rows, each
opening the contract's page, and under each option a muted figure line: delta (and where it came from), the
mark and the value. Credit spreads are one more card, "SPY credit spreads".

**Campaign thread** (Portfolio, Campaigns): the symbol and a status word, the net premium at the right
labelled "net premium, before commissions", the opening date and leg count beneath; an assigned thread adds
its adjusted cost basis and realised stock P&L as figure lines under a perforation. The legs sit behind a
disclosure, and a leg whose candidate was pruned reads "Leg unavailable".

**Expiry day** (Portfolio, Calendar): the date and the days left in the title row; each contract a row with
its status words and, at the right, what happens at expiry in a sentence ("Expires worthless",
"Consequence unknown"). A short whose name has a verified event date before the expiry carries "Event
<date> before expiry" as a neutral status word; only the date is shown, because the event's title is
Claude's.

**Month stepper** (Activity, Pay): previous, the month, "This month" when away from it, and next, each arrow
44px. Next stops at this month and previous at the month the system began. The month is a stub, always open:
the title, the meter when a target is set, the lines (Premium collected, Bought back, Commissions) and a
total, "Net so far" with the days left for this month and "Net for the month" for a past one. A month in
which nothing was opened or closed shows its genuine zeros and says so in a sentence.

**Order row**, **Fill row** and **Execution row** (Activity, Fills and orders): the contract bold with its
state words, a muted line (when, in New York time, and the book), and figures in the stub face (limit,
filled, average fill, commission) with n/a hatched where a price is unknown. Each list is headed by whose
record it is ("The system's record", "IBKR's record") and the three are never merged. An order that a rule
or Claude's cut sized carries one line in words under its figures: "Claude's cut" in the flag tone beside
"Sent 1 of 3 contracts", with the reason labelled "Claude's reason:" when it is Claude's and "Rule:" (its
codes spelled out) for every other kind. A credit spread is "SPY 763/758 put spread", and an unreadable
spreads file says "unavailable", never "none".

**Sizing record** (Activity, System): one line per kind of action ("Scale-in ladder · never sent", "Claude's
size cut") with its counts in words ("5 actions · 2 valued so far · 8 contracts held back") and two marks at
the right in the stub face, "to expiry" and "exit rules". A mark carries no gain or loss colour, because a
positive number is what the action cost, not what the account earned. A guaranteed lot reads the other way
and says so: its line counts "contracts let through", and a positive number is what those lots earned. A mark we cannot value is a hatched
n/a, a pushed-out line carries no money, and rows not yet valued are counted and never valued. An empty
record says "No sizing actions on record yet." and shows no zeros.

**Ledger figure lines** (Activity, Ledger, and the ledger's own pages): the ledger's tiles as figure lines in
the stub face under a perforation, outcomes as status words, and a trade's detail in the Sheet. A table
that is wider than a phone scrolls inside its own card and says "Scroll sideways to see every column." on a
phone, and a chart names each series in words. The pages lead back to Activity, Ledger with a back link in
place of a sub-navigation.

**Search palette** (the whole console, web overhaul Part 6): one dialog, mounted once in the root layout,
opened by ⌘K or Ctrl+K anywhere and by the rail's Search row, More's Search row and Research's Search button.
A white 18px panel at most 576px wide, 12vh from the top over the scrim (no shadow: the scrim does the
lifting), with 16px gutters on a phone. The input row is the magnifier, a 16px input ("Search a ticker,
company or page", so iOS does not zoom) and, on a phone, a quiet Close. Under a hairline, the results in two
labelled groups, **Pages** first (the console's own pages from a fixed list in the web: "Trades, History",
"Activity, Ledger", "What Claude knows" ..., at most five) then **Tickers** (`GET /research/search`, the
symbol bold and the company muted, "ETF" as a neutral status word; from 2026-12-09 each hit offers four rows: the
stock page, "SYM news", "SYM in the ledger" and "Your SYM positions", the last left out only when the cached
positions have answered and do not hold the name); each row is 44px on a phone and 40px from
768px, and the active one is pressed sage. The arrow keys move, Enter opens, Escape or a tap on the scrim
closes, focus goes back where it was. One status line says what is going on in words: "Type a ticker, a
company or a page.", "Searching tickers." (while the first answer is pending and no page matches), "No ticker or page matches "xyz"." (only once the search has answered), "Tickers could
not be searched right now." (pages still listed). A muted foot line from 768px names the keys. It reads and
navigates; it sends nothing. No lime.

**Not-found and error pages** (the whole console, web overhaul Part 4): one `not-found.tsx` and one `error.tsx` at
the root, each a single Card on the 720px page frame. The words are fixed. Not found: "This page does not exist",
"The address may be old or mistyped. Nothing was changed.", and one secondary pill link to Home. Error: "This page
could not be shown", "Nothing was changed. The rest of the console still works.", a "Reference <digest>" line in
the stub face when the error carries one, and one secondary "Try again" button that calls `reset`. One action
each, never lime: neither repeats nor starts an act on the account, and the error's own message stays in the
console, never on the screen. There is no loading boundary, because every page draws its own `role="status"`
skeleton, and no global error page, because the root layout renders no data.

## Navigation

Wayfinding (web wayfinding spec 2026-12-09, Section B). The console keeps a **trail** of the pages this tab visited, in
`sessionStorage` under `trail`, twelve entries at most. Four rules decide each new address, in order: a top-level
destination for this screen size (Home, Trades, Portfolio, Activity and More; from 768px also Research and News)
starts the trail again; the same path as the top entry (a view, day or filter changed) replaces the top; an address
already in the trail cuts the trail back to it; anything else is added. An entry read back from storage that is not
one of the console's own addresses is dropped, so nothing outside the app can become a Back target. Back goes to the
trail's entry under this page; with none (a cold deep link from Telegram, a new tab, a bookmark) it goes to the page's
section parent:

| Page | Back goes to when the trail is empty |
|---|---|
| A proposal (`/trades/7`), Manual order | Trades |
| A position | Portfolio |
| A stock page, Universe, Weekly candidates | Research |
| A ticker's news page | News |
| What Claude knows, How it works | More |
| A ledger page (ticker, trades, import) | Activity, Ledger |
| A top-level destination | nothing |

**State in the address.** A page's view, filter, day or symbol that Back should return to lives in the URL
(`useUrlState`, `useViewParam`), never in component state alone, and changing it replaces the history entry rather
than adding one. The trail names a view in words ("Trades, Tue 8 Dec", "Portfolio, Campaigns").

**Four rules for links** (Section C). **R1:** a card may hold several links; a row that is itself a link holds none
(a working order, a not-traded proposal, a position row, a proposal row in "Your SYM"): the row stays whole and its
destination carries the other links through `NameLinks`. **R2:** no dead ends; every page about a name, one of its
contracts or one of its proposals carries `NameLinks`, and its not-found or failed state keeps the Back link and says
where to go next. **R3:** a link names its destination when the words alone do not ("Proposal", "BAC news"); a bare
symbol always means the stock page. **R4:** plain text only where a link cannot go: inside a row link, inside a
protected component (`DecideControls` prints the ticker and contract itself, so its page puts `NameLinks` beside it),
a page's own title and a chart label.

## Do's and Don'ts

- Do end every trade and every income figure in a stub or a sentence; never a bare percentage.
- Do collapse secondary detail (Claude's review, the month's breakdown, alternatives) behind a
  disclosure, closed by default.
- Do write consequences in plain English: "If AAPL closes under $180 on Nov 21, you buy 100 shares
  at $180."
- Do render unknown values as "n/a" with hatch, never "$0" or "0%".
- Don't use lime for anything that is not a primary action, the pay meter, the count badge or
  "Expires today".
- Don't celebrate: no confetti, flashes, streaks or sounds on fills.
- Don't animate chart data in, and don't use a shadow anywhere except the sheet and dialog.
- Don't put an em dash in UI copy, and don't use "seamless", "robust", "unlock" or "elevate".
- Don't let Claude's text look like a decision: it is always labelled as Claude's view and never
  sits on a button.
- Approved exceptions to da-vinci tells: none.

## Motion

MOTION 2. Only touched things move: disclosures (the chevron rotates 180ms ease-out; the panel
appears in place, with no height animation),
sheets (slide in 240ms ease-out; they close immediately for now, see Open Decisions), button press
(scale 0.98, 90ms). Exits are faster than entrances. Charts never animate their data in; scrubbing updates the hero number instantly. Under
`prefers-reduced-motion` every transition is removed, the press scale is dropped, and sheets appear
in place.

## Brief

A private web console for a semi-autonomous options-income system on Interactive Brokers. Python
scans, scores and gates covered calls and cash-secured puts deterministically; a separate process
trades daily SPY credit spreads. Claude reviews proposals but can never place, size or gate an order.
The web proposes intents (approve, promote, roll, halt) that the trading service drains; it never
trades directly.

**Mechanism:** a deterministic Rules Engine proposes each trade and you approve it, so the screen
has to show why the gate let it through and exactly what happened after you approved, not sell the
trade.

**Users and scene:** one operator in Singapore. At a desk during US market hours (21:30 to 04:00
SGT), in long sessions in a dim room. On a phone in daylight for quick checks and approvals. Often
tired at night, so states must be unambiguous and the destructive or irreversible paths deliberate.

| Setting | Value |
|---|---|
| Platform | web (responsive: desktop rail, phone tab bar) |
| Stack | Next.js 15 App Router, React 19, Tailwind CSS v4, react-query, cmdk, lightweight-charts, recharts |
| Design system | none (own components on Tailwind v4 tokens; lucide-react icons) |
| Dials | VARIANCE 3, MOTION 2, DENSITY 5 |
| Theme | both: light default, dark toggle, and a "follow OS" option |
| Accessibility | WCAG 2.2 AA; 44px touch targets on phone; no state by colour alone |

**Evidence on hand:** real account, position, P&L, ledger, approval and news data through the API.
No logo, favicon or brand assets yet. Must not fabricate: prices, fills, targets, probabilities or
any figure the API does not return; mockups label their data synthetic.

**Brand commitments:** the product name in the shell is "IBKR Income" (inferred). Lime on primary
actions is the user's explicit choice.

**Must remain untouched:** the honesty rules (n/a with hatch, never colour alone, receipts never
overstate, charts never animate in); the safety friction (confirm before any order intent, one-tap
halt, typed RESUME, the second LIVE confirmation); stable URLs (`/options/[id]`, `/stock/[symbol]`,
`/ledger/...` keep working or redirect); copy rules (no em dashes, the banned words).

## Inspirations

- **Robinhood.** Take: one huge number over a scrubbable chart with range chips; quiet list rows
  without table chrome; a focused review step before an order. Leave: true-black canvas, neon
  green, Capsule Sans, celebratory motion.
- **Wise.** Take: transparent line-by-line math; consequence-first plain English; one bright accent
  on chunky round buttons; one decision per step. Leave: the marketing-scale 900-weight display
  type and its exact lime.
- **Puthouse.** Take: each proposed trade as a card judged at a glance; income progress as the
  headline goal; the AI's reason beside the trade; a clearly visible bot state. Leave: any claim of
  autonomy the system does not have.
- **Anti-references:** casino or gamified brokerage; marketing-page layouts; generic SaaS KPI-tile
  grids; crypto neon, glow and glassmorphism; cluttered pages that show everything at once.

## Surfaces

### Home
Operate. Dials as the project default.
- **THESIS:** the account as a payslip: value on top, this month's earnings as a stub, then what
  you hold. Refuses the brokerage home where account value is the only number.
- **OWN-WORLD:** sage paper, white cards, ink hero line, perforated stubs, lime only on Review (and
  the phone banner's Open), the pay meter, the pending count and "Expires today".
- **STORY:** you see what the account is worth, whether this month's income is on pace, what needs
  you, and which positions need watching, in that order of glance.
- **Names are links (2026-12-09, Section D):** the value book card's held names and the name in its "is waiting
  for cash" sentence link to that name's value block on its stock page; a Sectors row's best and worst movers link
  to the stock page (a sector with no priced name keeps its hatched n/a and no link). The links are the underlined
  `TickerLink`, in the line's own type.
- **FIRST VIEWPORT:** desktop: the strategy switcher (All, CSPs, CCs, Credit spreads) across the
  very top; hero number, delta and 1M chart with range chips top-left; collapsed
  October pay card below it; positions card below that; the "Needs you" column of proposal cards on the right with "Done today" under it. Phone: strategy switcher, hero, chart, one-line proposals banner, October pay,
  positions, Done today.
- **FORM:** the payslip, candidate 1 of 7 (Claude's pick), roll seed 1090290943, revised by the
  user: Why collapsible above the stub, pay card collapsible, positions beneath it.
- **FINISH:** unreviewed and undocumented is unfinished.
- **Market card (2026-10-23):** a white card between the pay card and Positions: SPY and QQQ as status
  words (flag amber above normal) with a plain line each and what that does to new puts, the
  "Suspended today" / "Cuts paused today" flag words, three stories ("since" dates, the descriptions
  stay on What Claude knows) and a link there. A position row gains "Weak health" (flag) and a near
  "Event <date>" word from its name's notes. Read-only; no lime.
- **Value card (2026-11-05):** a white card after Positions, under All and under Value, titled "Value book" with "$7,200 of $30,000 in use" at the right of the title. A perforated stub
  does the sum (Ceiling, In use as a minus, Room left as the total). Below it the breakers as words: flag
  amber "Trend brake on", "Drawdown stop on" and "Trim offered" each with a sentence, a hatched n/a word when a
  breaker is unknown, "No breaker is on." when none is. The trim has no button here: the line reads "Trim to
  half is offered in Telegram." A name waiting for cash is a plain sentence. "Held" lists each name (list,
  shares, average cost, the next exit as words, "sell half at $180.00"; a hatched n/a after the plain label
  "Next exit:" when none is set) with its value at the right; "Proposals" lists each open proposal (the
  trade, list and reason in words, who proposed it, the cost of a buy). A proposal that waits on a tap carries
  the card's one lime control, Review (on the first waiting proposal only; any further waiting one has a secondary Review), and how long it has left; one that does not reads "Approved by the
  system" (or "Approved by your tap") with a neutral word for where it stands (Approved, Waiting for cash,
  Order sent). Review opens the sheet with the trade in a sentence, who proposed it (Claude's number is named
  as Claude's), why, and Approve and Reject as the sheet's secondary and quiet buttons, never lime and never
  carrying Claude's words. Approve opens the confirm dialog first, whose sentence says what the tap may cause
  ("Approving lets the system buy 20 shares of AAPL at its next check, sized at the close of $182.40, at the mid of
  a fresh quote. If cash is short it may close up to 2 of your wheel's cash-secured puts at breakeven or better to fund it."; for a sale that
  only Claude's number makes, it opens with "Only Claude's number makes this sale."). A receipt follows the
  command; an approved one says nothing has been sent yet, because the order goes out at the next check; a
  stale card reads "This card is out of date; refresh it." Unavailable reads "The value book has not written
  anything yet."; off reads "The value book is off." No new token, colour, font, radius or elevation.

- **Against the market, Risk limits and Extra-risk features (2026-12-09, web wayfinding Task 29; replace the
  Mandate card and the Protections strip below, which keep their places and test ids):** "Against the market" has a
  Caption (two promises against a half S&P 500, half Nasdaq-100 mix: do not swing more than it, do not fall much
  further), then the rows "Return since <date>", "Ahead or behind", the drawdown, "Within the promises" (the mandate
  state), "How closely it follows the mix" (beta, with its window and value from the payload) and the excess by
  market. "Risk limits" and "Extra-risk features" are two cards in the strip's place, each with a Caption, each
  protection a Term label, its state in a word (Active, Recording only, Off, the slow brake with its share from the
  payload) and "Last acted <day>" or "Has not acted yet". Gain and loss colour is not used. Terms never sit in a figure column. No new token, colour, font, radius or elevation.
- **Mandate card and Protections (2026-11-19, Run 2 foundations Task 15; wording replaced 2026-12-09):** two white cards between the hero and
  the pay card, under All only (the mandate is the whole account's). "Mandate" reads, in order, the NLV return
  against the 50/50 SPY and QQQ with the excess beneath it, the drawdown against the benchmark's, the mandate
  state as a status word (neutral "In", flag "Breach: beta" or "Breach: drawdown" with the two drawdowns in a
  sentence, hatched "Not measured"; a null beta reads "beta: not enough sessions"), then "Excess return by market"
  as three figures (Up, Calm, Down markets) and, when there is one, the Run 1 line as a muted footnote. Gain and
  loss colour is not used: these are percents, not signed money, and the flag word carries the breach. "Protections"
  lists the eight protections as name, state word and "Last fired <day>", with `never` in the muted ink. The
  hero's calendar is labelled "Booked in {month}, after fees" with a line saying an assigned option counts the
  premium it kept, not what its shares did (2026-12-30; it read "premium booked (assignments book zero)"). Read-only, no lime. No new token, colour,
  font, radius or elevation.
### Position
Operate. Dials as the project default. Added 2026-10-15 at the operator's request: pressing a
Positions row opens the contract itself. The composition is the operator's (chart on top, the
news directly under it), so da-vinci's structure workshop was skipped: pinned beats roll.
- **THESIS:** a position is the trade it began as. The underlying's chart leads, with your strike
  drawn across it; the initial trade is summed in a stub; the headlines sit under the chart.
  Refuses the greeks table: what you were paid, what it is worth now and what the stock is doing
  are the three things this page answers.
- **OWN-WORLD:** the payslip. Sage paper, an ink chart line with a dashed strike line (the
  perforation, as a rule across the chart), white cards, a stub that sums the initial trade. No
  lime. Its one action, Propose a roll on a held short option, is secondary: it raises a roll for
  approval and never trades.
- **STORY:** where the stock is against your strike, what you were paid and what that is as a
  return, what the position is doing now, and what the news says, in that order of glance.
- **FIRST VIEWPORT:** desktop: back link, the contract as a title with its status words, then two
  columns: the chart with its range chips (1M, 3M, 6M, 1Y) and the headlines directly beneath it
  on the left; the initial trade card (the Why disclosure, the stub) and the "Now" card in a
  340px column on the right. Phone: title, chart, the trade, now, headlines (the trade is worth
  more than the news on a small screen, so it comes before it).
- **FORM:** one grid placed by CSS so the DOM order is the phone order: chart, trade, headlines.
  Mirrors Home's two columns (content left, a 340px column right).
- **FINISH:** unreviewed and undocumented is unfinished.
- **Name links (2026-12-09, Section C):** `NameLinks` sit under the title block (no current page: a position is none
  of the pills), the headlines card has no "Ticker news" link of its own (the News pill replaces it), a shares
  position's wheel card carries "All of SYM's wheel", and a position that is not found keeps the Back link and the
  pills for the route's underlying. The initial and closing trade cards leave out their own Position link.
- **Name notes (2026-10-23):** under the headlines, a card with the name's notes exactly as What Claude knows
  lists them (Python's health and numbers, Claude's story and summary labelled as Claude's). The stock page
  and a news ticker page carry the same card.

### Trades
Operate. Dials as the project default. Built in web overhaul Part 2
(docs/superpowers/plans/2026-10-19-web-overhaul-2-trades.md).
- **THESIS:** what the wheel did and why, a day at a time, and the few things that wait on you.
  The account runs on full autonomy, so the page leads with what happened, not with an empty
  queue. Refuses the order-management grid: a proposal is a card you judge, a trade is the card
  Home shows, an order or a passed-over proposal is a sentence with a state word, and a spreads
  menu is the menu Claude saw, kept as the reason under the spread it opened.
- **OWN-WORLD:** the payslip. Proposal and trade cards exactly as on Home (lime only on Review);
  in-flight orders and not-traded proposals as rows without table chrome; who approved a trade
  in words ("Approved by the system"), from the record only; the spreads menu as a lettered list
  under a perforation, its figures in the stub face. Nothing on History or Spreads is an action
  apart from the unchanged decide flow inside a sent card's receipt.
- **STORY:** what needs me (Proposals), what the wheel did today or on any day (History: in
  flight, traded, not traded), what the scan passed over and why (Assessed), and, under Credit
  spreads, what each book traded and the menu behind it (Spreads).
- **FIRST VIEWPORT:** the title, the strategy switcher (All, CSPs, CCs, Credit spreads, with
  pending counts), the view chips (Proposals, History, Assessed; Proposals carries the pending
  count, History the in-flight count), a flag line when the trading service is not draining
  commands, then the view. With no view in the URL the page opens on Proposals when something
  waits on you and on History otherwise, decided once per visit. Proposals: ticker chips (from
  two tickers up), then proposal cards, one column below 1024px and two from 1024px. History: the
  day with Today (away from today only, to the left of the arrows so they never move), previous and next
  (next from a past day goes to the following day with trades, or back to today when none is left), then In
  flight (today only), Traded, Not traded. Credit
  spreads has one view, so its chips are hidden and Spreads shows.
- **FORM:** one page; the view and the day live in the URL (`?view=history&day=2026-10-09`)
  beside the strategy (`?strategy=csp`), so a link or a reload keeps all three. Review opens the
  review sheet exactly as on Home; approving moves the card to History's In flight at once, and
  a failed command hands it back.
- **FINISH:** unreviewed and undocumented is unfinished.

- **Market and sizing (2026-10-23):** the Proposals view opens with the Market card (regimes only). History
  gains "Held back or trimmed" between Traded and Not traded: one row per put the regime, the ladder, the
  leveraged-ETF limit or Claude's cut held back or made smaller, a status word for the rule, "Sent 1 of 3
  contracts" or "Held back: 0 of 2 contracts sent", and the reason with its codes in words. Claude's
  cut is the flag tone and its reason is labelled as carrying Claude's words.
- **Value taps in Needs you and the banner (2026-11-05):** under All and Value, "Needs you" lists each value
  proposal that waits on a tap as a compact card after the wheel's cards: the eyebrow "Value book", the trade
  ("Buy 10 GOOGL"), how long it has left, its cost (a hatched n/a when unknown; "sells at the next check" for a
  sale) and one secondary pill, "Review in the Value book", that jumps to the Value card. It is a link, never a
  button named Review, Approve or Reject: the same proposal on one screen with two lime Reviews would break the
  lime rule and mount two decide flows on one command, so the Value card keeps the only decide flow and its one
  lime Review. The heading counts both ("Needs you · 1 proposal · 1 value"; under Value, "Needs you · 1 value").
  An unreadable book says "The value book could not be read, so a value proposal may be waiting."; a read book
  with nothing waiting says "No value proposal waits on you." under Value and nothing under All. On a phone the
  banner counts and names them too ("GOOGL buy"); its lime Open goes to Trades only when a wheel proposal
  waits, and a banner of value proposals alone carries the secondary Show. No new token, colour, font, radius or
  elevation.
- **Unknown is said, and Back remembers (2026-11-05):** History's In flight and Not traded sections say "In-flight
  orders could not be loaded right now." or "Proposals that did not trade could not be loaded right now." when
  their read failed, never nothing, and a Not traded read that hit its 200-proposal limit adds "Only the newest 200
  proposals over these days could be read, so an older one may be missing." A card's Details link carries the view,
  the day (not today) and the strategy (not All) it was opened from, and Back on the proposal's page returns to the
  page the trail holds before it (Back remembers: the trail replaces the hand-carried query; from Home it returns
  Home), or to plain Trades on a cold open. Credit spreads keeps its day in `?day=`
  as History does. No new token, colour, font, radius or elevation.
- **Manual order (2026-11-19, Run 2 foundations Task 23):** a quiet "Manual order" link beside Refresh in the
  Trades title row opens `/trades/manual`, under a Trades back link. One card to fill (Buy or Sell, symbol, whole
  shares, "Check the order" secondary; Start over replaces it once an order is checked) and the discretionary
  budget beneath it (used of 5 points as last measured, with the time, a hatched n/a before the first check, and
  the sentence "At the 10% second target the budget stays 5 points, so the system's own room shrinks to 5."). The
  checked order is a second card: title, a status word (Ready to send, Over the budget, Sent, Refused, Expired),
  one sentence on the limit price, then a stub in the stub face: S10, S20, U_ew and T20 before and after, each
  with its limit (L(t) for S10 and U_ew, "no limit" when T20 is not on), and the budget left before and after as the
  total line. Over the budget a labelled reason field (at least 10 characters, a count of what is missing) must
  be filled before the one lime Send enables; a sale shows no stub and no reason ("A sale lowers risk, so there is
  no budget test"). A refusal is the flag word with each reason in words; in live a second lime "Confirm in live"
  replaces Send. Every figure is Python's (the form computes nothing). Built from Card, Stub's perforation and
  line type, StatusWord, SegmentedControl, Button and the Field classes; no new token, colour, font, radius or
  elevation. Not inspected in a browser and not sent to the finish reviewer (built without a browser tool).

### Portfolio
Operate. Dials as the project default. Built in web overhaul Part 3
(docs/superpowers/plans/2026-10-23-web-overhaul-3-portfolio-activity.md).
- **THESIS:** what you hold, name by name, and how old that reading is. Home is the glance; this
  page is the register. Refuses the brokerage positions grid: a name is a card with its shares,
  its contracts as the rows Home shows, and one total that never hides a figure we do not have.
- **OWN-WORLD:** the payslip. Sage paper, white cards, rows without table chrome, the account in
  figure lines under a perforation. Lime only on an "Expires today" word. A figure we do not have
  is a hatched n/a, and a total over a missing figure is n/a, not the rest added up.
- **STORY:** how fresh is this reading and what is the account (the Account card); what do I hold
  (Positions); how did each wheel go (Campaigns); what expires when, and what happens then
  (Calendar).
- **Filters live in the address (2026-12-09, Section D):** Positions' search is `?q=` (kept only while the typed
  text is a plausible symbol; a longer search narrows locally and removes it), Campaigns' status and symbol are
  `?status=` and `?symbol=`, so Back from a name's page returns to the same view. A name card's title is a
  `TickerLink`; when the name has an open campaign its header also carries a quiet "The wheel" link to
  `/portfolio?view=campaigns&symbol=SYM`. A campaign's name is a link, a leg that names a whole contract (side,
  strike and expiry) is a `ContractLink` and one that does not stays text; a Calendar contract is a
  `ContractLink`. The rows are never links themselves where they hold one of these.
- **FIRST VIEWPORT:** the title with Refresh at its right; the Account card (the age of the
  reading in words, a Delayed word when it is older than 30 minutes or degraded, the API's note
  verbatim, then the account and the exposure as two blocks of figure lines, side by side from
  640px); the view chips (Positions, Campaigns, Calendar); then the view. A phone is one column in
  that order.
- **FORM:** one page; the view lives in the URL (`?view=campaigns`). Positions: a search field,
  the type chips (All, CSPs, CCs, Credit spreads, Value, Shares) with counts, then one card per name,
  two columns from 1024px: the ticker bold with its flag words ("Weak health", "Event <date>")
  and the name's open P&L at the right, then Home's rows (shares, then each option contract, each
  a link to the contract's page) with a muted figure line beneath each option (delta and where it
  came from, the mark, the value). Credit spreads are one more card. Campaigns: Status chips
  (All, Open, Closed), a labelled Symbol field, then one card per thread: the symbol, a status
  word, the net premium labelled "before commissions", the legs behind a disclosure; an assigned
  thread adds its adjusted cost basis and realised stock P&L. Calendar: horizon chips (14 to 180
  days), then one card per expiry day (the date and the days left), each contract a row with its
  moneyness and what happens at expiry in a sentence.
- **FINISH:** unreviewed and undocumented is unfinished.
- **Market picture (2026-10-23):** each name carries the same "Weak health" and near "Event
  <date>" words it has on Home. A short option whose name has a verified event date before its
  expiry carries "Event <date> before expiry" on the Calendar. The date is Python's (checked
  against the cited news); the event's title is Claude's and is not shown here.
- **Value book on Portfolio (2026-11-05):** the Value chip sits between Credit spreads and Shares (Home's order) and
  counts the book's open positions; under All and Value a "Value book" card sits after the name cards, one row per
  held name in Home's row (list, average cost, next exit, open P&L or a hatched n/a), each row a link to the stock
  page's value block. The wheel's own share row on the same name stays a separate row on its own card. An unreadable
  book says "The value book could not be read, so its shares are not listed."; a readable empty one, "The value book
  holds no shares." Campaigns and Calendar have no Value tab. Home's value rows link to the same place.
- **Risk envelope on Portfolio (2026-11-14):** one card after the Account card and before the view chips, outside
  the switched view like the Account card (`GET /envelope`, one read, every 60 seconds). It says what the limits do
  today in a word beside the title ("Not enforced yet" while the switch is `record`, "Enforced", "Off"), the glide
  week as "Glide week 3 of 13 · ends Feb 16, 2027" ("Glide not started" without a record) and which volatility the
  option values used ("Stored IV" or "Live IV", with the age), the stored one with a sentence that it is the last
  end-of-day volatility and not live quotes. Two measures side by side from 640px: S10 gross and U_ew, each the
  reading large with an "Over limit" word when it is past its limit, then figure lines for the limit today, the
  target the glide ends at and, for S10, the reading net of long options. Under them one compact list of the other
  scenarios (S10 at +10 vol points, S20, G10, P20, T20, S-SMH) with gross beside net, then cash after every ITM put is
  assigned and the T20 limit when one is set, then a closed disclosure of every switch's state in words ("Recording
  only", "Trips at 10% drawdown", "Down to 95% of cost basis") with where a changed one came from. A measure we do not
  have is a hatched n/a, never a zero; a partly measured book says "Unmeasured" in a flag word and names the symbols.
  Display only: the card sends nothing and reaches no command. No new token, colour, font, radius or elevation.

### Activity
Operate. Dials as the project default. Built in web overhaul Part 3. Ledger and stub figures use
the figure face.
- **THESIS:** what the money did, and whether the records agree. Pay answers what the account
  earned; Ledger what IBKR says happened; Fills and orders what the system sent, what it recorded
  as filled and what IBKR executed, in three lists that are never merged; System how the scoring
  and the size limits have done. Refuses a single merged feed: the sources can disagree, and
  seeing that is the audit.
- **OWN-WORLD:** the payslip, read as a ledger. Stubs for months, hairline rows in the figure
  face for lists, no table chrome on phones, a labelled source on every list ("The system's
  record", "At IBKR"), words for states. Lime only on the pay meter. Nothing here is an action
  except the filters, the month stepper, the CSV links and the statement import (its own page).
- **STORY:** what did I earn this month and since the start (Pay); what does the broker ledger say
  (Ledger); what was sent, what filled, what IBKR executed (Fills and orders); how have the score
  and the size limits paid (System).
- **Names are links and the lists live in the address (2026-12-09, Section E):** Fills and orders' list and window
  are `?list=` (orders, fills, ibkr) and `?days=` (7, 30, 90, 365) beside `?view=`; the default list and window leave
  the address bare. An order's and a fill's stock is a `TickerLink`, and an order that has a proposal gets a
  "Proposal" link under its detail; a ledger trades row holds no link (the row opens the trade), and the trade's
  sheet carries "SYM in the ledger" and the contract's `ContractLink`; a ledger roll-up's ticker links to that
  ticker's ledger page; a ledger ticker page shows the `NameLinks` pills (Ledger current). A P&L campaign's header is a
  button, so its stock is linked from the opened panel ("The campaign's stock").
- **FIRST VIEWPORT:** the title and the view chips (Pay, Ledger, Fills and orders, System). Pay:
  the month stepper (previous, the month, next, "This month"), the month's stub open (premium
  collected, bought back, commissions, net so far, the pay meter when a target is set), then the
  record since the system began, the equity curve and the legs.
- **FORM:** one page; the view in `?view=`, the Pay month in `?month=YYYY-MM`. Ledger: the ledger's
  overview (tiles as figure lines, the two charts, the tables by strategy, book and ticker, upcoming
  expiries) with links to its Trades and Import pages; those pages and a ticker's page keep their
  own routes under `/ledger/` and say how to get back. Fills and orders: three chips (Orders,
  Fills, At IBKR) and a window (7, 30, 90 days, a year), each list headed by its source. System:
  the sizing record first (one line per kind of action: rows, valued so far, contracts withheld, and
  two marks, worded so that a positive number is what the action cost), then the score-vs-outcome
  evidence with its read-only sentences first.
- **FINISH:** unreviewed and undocumented is unfinished.
- **Value on At IBKR (2026-11-05):** the book chips on the At IBKR list gain Value (after Manual); a value-book
  execution carries the word "Value book". The ledger's Trades filter has no Value choice, since its trades are option
  trades and the book trades shares.
- **Value book in Pay (2026-11-05):** the month's stub is options income as before; a month in which the value book
  sold shares adds the second "Value book, realised" stub beneath it, and an unread value book is a flag word
  "Value book unavailable". The meter and the target never take the sale. A value book that is off and has never
  written anything is not flagged on any of these figures (it has no sales to miss); a book that is on but cannot be read,
  or whose read has failed or not arrived, still is.
- **Honest words and the cross-links (2026-11-05):** Pay's by-strategy table names the wheel's two strategies in words
  ("Cash-secured puts", "Covered calls"; any other label as the API names it). A `?month=` before the system began opens
  its first month. A ledger trade's stock gain reads a hatched n/a only when shares were called away and the gain is
  unknown, and stays blank where there is nothing to know. A credit-spread fill list the API capped says "Only the newest
  200 are listed." Trades, History ends with "IBKR's own record of each fill is under Activity, Fills and orders." and
  Fills and orders ends with "Each day's trades, with their reasons, are under Trades, History.", each a secondary text
  link. No new token, colour, font, radius or elevation.
- **Market and sizing (2026-10-23):** an order in the Orders list says what shaped its size
  ("Claude's cut · Sent 1 of 3 contracts"). System opens with the sizing record, the review the
  live-cutover gate asks for. Claude's cut is labelled as Claude's wherever its reason shows.

### Research
Read. Search, watchlist, sectors, the stock page, and Universe. VARIANCE 3, DENSITY 6. Recomposed 2026-11-06 (web
overhaul Part 6) on the Stock page's frame.

- **THESIS:** what is worth a look today. The value book's candidates lead; the names the operator follows and
  how each sector is doing follow them.
- **The list is in the address (2026-12-09, Section D):** Top opportunities' list is `?list=deep_value` or
  `?list=quality_growth` (the default list leaves the address bare), so Back from a name's page returns to the list
  that was open. A card's symbol is a `TickerLink` to the stock page's value block, on every verdict; "See the value
  file" and "Sell a put up to" stay as they are.
- **FIRST VIEWPORT:** the title "Research" (24px, 800) with one muted line ("What the value book would buy, the
  names you follow, and how each sector is doing."), Search (secondary, the magnifier; it opens the search
  palette) and Universe (a secondary pill link) at the right, wrapping under the title on a phone; then
  "Top opportunities" (17px, 700) with one muted line and the strip.
- **FORM:** the 1200px frame (`px-4` on a phone, `px-7` from 768px). Top opportunities full width; then one grid
  as Stock's: "Your watchlist" left and the Sectors card in a 340px column right from 1024px, each column one
  `minmax(0,1fr)` track; the DOM order is the phone order.
- **Your watchlist:** a white card. The title, the count at the right ("3 names"), one muted line ("Names you
  follow here, so their quotes stay fresh. The scan's own watchlist is on Universe.", Universe a link), the
  field "Follow a name" (a typeahead over the symbol directory; a pick adds at once: no order consequence, so no
  dialog), then a row per name: the ticker bold and the company muted, a muted line "IV rank 80.0 · 3 of 5 checks
  pass · Earnings Nov 19, 2026", the price at the right with "-1.25% today" under it (signed, never green or red:
  a price move is not money) and "Delayed" as a flag word on a stale quote, and a quiet "Remove". The row is a
  link to the stock page. Unknowns are hatched n/a (never "0 of 0"); loading holds its place; a failed read, add
  or remove is a sentence, and so is a failed ticker search in the "Follow a name" field. On a phone the quote
  sits at the right of the name, the facts take the full width under both (each fact whole, so a line breaks
  only between two) and Remove has its own 44px row; from 768px the row is one line, as above.
- **Sectors by IV rank:** one white card, a row per sector in the API's order: the name bold with "IV rank 42.0
  (3 with history)" at the right, then "3 names · +1.50% today", then "Best MSFT +2.00% · worst AAPL -1.00%", all in muted ink
  apart from the names; no green or red. Loading holds its place; empty and failed are sentences.

- **Top opportunities (2026-11-05):** a strip above the watchlist, headed "Top opportunities", with two tabs on
  the strategy-switch track, Deep value and Quality growth (only the list on view is fetched). Up to ten white
  cards a list in two columns from 768px, READY first, then Watch, then Wait. A card names the stock, the list,
  and the verdict as a neutral status word, with one line on who decided it ("Python only", or "Claude's verdict
  decides this. Python's gates still apply."). One static bar follows: a sunk track with the price as a filled
  dot, the entry ceiling as a dashed tick, fair value as a tall tick (the half sale sits at the same price today
  and shares its label: "Fair value, half sale") and the stop as a short muted tick when the API supplies one;
  the span between price and fair value is a slightly darker fill. Every mark carries a two-line label, the name
  and the number, in rows under the track so none overlaps; a thin leader joins a lower row's label to its mark.
  A level with no number is not drawn: a line under the bar reads "Not on the bar: Stop" and a hatched n/a (the
  stop is unknown for every name today). Then the margin of safety as a figure line (hatched n/a when unknown),
  "Python's reasons" (up to three plain sentences from the baseline's reason codes), and the file's age ("Scorecard
  1 day old"; a hatched n/a when unknown). The two links are secondary pills, never lime, because they act on
  nothing: "See the value file" (READY only) goes to the stock page's value block, which reads the file (the book's decide flow lives on Home's Value card, not here);
  "Sell a put up to $190.00" appears only when the book has a put ceiling and the latest scan has a passed
  cash-secured put at or under it, and opens Trades, Assessed on that name. The strip sends no command and has no
  button but the two tabs. Since web overhaul Part 6 Claude's one-line note (`claude_note`, from Claude's own
  reads only) follows Python's reasons in a pressed-sage block labelled "Claude's note" with "its reading, not a
  gate" beside it, at most 65 characters wide; a name Claude has not read for the list shows no label at all. It
  is never on a button. Unavailable
  reads "The value book has not written anything yet."; an empty list names the list. No new token, colour,
  font, radius or elevation.

- **Value block (2026-11-05):** a white card on the stock page under the name notes, titled "Value book on
  GOOGL" with the file's age at the right ("Scorecard of Nov 4, 2026, 1 day old"; "Worked out just now from the
  latest filings" when the page recomputed it on open; "Fetching the filings" while it is pending, and the page
  asks again every five seconds). The verdict comes first, one row per list: the list, the state as a neutral
  status word (Ready, Watch, Wait, No), who decided it in words ("Python's rules decide this." or "Claude's
  verdict decides this. Python's baseline is Wait."), then "Fair value $215.00 · price $182.40 · margin of
  safety 15.1%" and, for a held name, one line "Plan: stop $140.00 · sell half at $215.00 · then trail". Under
  it the spec's three questions as headed sections. "Is the business still doing its job?" lists the quality
  and health checks, failing ones first, each with a Pass word (a flag word for Fail, a hatched n/a for
  unknown), what it read and the bar it was held to, then the kill triggers under the label "Kill triggers
  Claude set, checked by Python" with Far, Near (flag) or Fired (flag) and the room left in words. "What is it
  worth?" has, per list, Python's methods with the value at the right and a "Median" word on the one the fair
  value is the median of, then, in a sunk box, "Claude's fair value" with the scenario it chose (or
  that it chose none), that scenario's drivers and Python's own value, and Python's baseline and Claude's verdict as two lines when
  they differ; the reverse-DCF sentence closes it. "How much, and when?" has the holding for a held name, and per
  list the timing word, the margin of safety the regime asks against the name's own, the entry ceiling and the
  baseline's reason in words. A held name's re-evaluations follow as a short dated list (date, list, a Major flag
  word, what fired, the stop before and after). "What Claude wrote" closes the card: one muted line says when
  Claude read and which scorecard it sits beside ("Read Nov 2, 2026, before the scorecard of Nov 4, 2026" when
  the scorecard has moved on), then "Claude's thesis", "Claude's bear case" and "Claude's review" each as a
  bold label with "read Nov 2, 2026" beside it and the text at most 65 characters wide, the quoted filings in a
  closed Disclosure, and "Run Claude's analysis". That button is secondary, never lime (it asks for a read and
  changes no order state), has no confirmation, and is followed by the command receipt; "Claude's reads are off
  in config." answers a `claude_off` reply, and an applied one says the read is queued and that the card looks
  again for ten minutes. A name the book cannot score says why in one sentence ("The value book does not score
  GOOGL: ..."); unavailable reads "The value book has not written anything yet."; unknown figures are hatched
  n/a. Since web overhaul Part 5, "How much, and when?" also says the size tier per priced list ("At this margin of
  safety a buy aims at 5% of the book's ceiling, in 3 tranches."; a hatched "Size if bought n/a" when the margin is
  unknown) and a held name's tranche plan ("1 of 3 tranches bought (the last on Oct 20, 2026). Tranche 2 waits for
  a higher low, at least 10 sessions after the last, and passes the value gate again first."). No new
  token, colour, font, radius or elevation.

### Weekly candidates
Read. `/research/candidates`, added 2026-12-09 (web wayfinding Section G) on the Research and Universe frames; an extension of the
ratified system, so no workshop and no new token, colour, font, radius or elevation. THESIS: names the weekly community scan
found worth a look, and which of them the operator might add, with nothing here able to add one.
- **FIRST VIEWPORT:** a trail back to Research, the title "Weekly candidates", one muted line ("Names worth a look, checked once a
  week from the market and options forums. This page changes nothing: you decide, on Universe."), one status line ("Ran Fri 11
  Dec, 3 days ago. 2 of 3 sources read. Market screen checked 60 of 412."), then notes and the chips.
- **FORM:** chips in the address (`?show=`): Worth considering (default), Differs from Claude, Watch, Not a fit, Already on a list,
  Too few people, each with its count. A card per name, two columns from 1024px: the ticker (a link to its stock page only when
  research knows it), "New this week" and "Leveraged fund" words, why it surfaced, Python's verdict as a status word (the flag
  tone only for Too risky), Claude's view labelled and hatched n/a when it gave none, mono figure lines, a closed "Every check",
  and two secondary pills, "Stock page" and "Add on Universe". The Universe link is never lime and never reads as an approval;
  a sector warning sits directly above it, and a name that cannot be added shows a sentence in its place.
- **Your current names** (2026-12-30): a closed disclosure whose summary counts the verdicts ("3 to remove, 5 to watch, 20 to
  keep"), one row a name inside: the ticker, Keep / Watch / Remove as a status word (the flag tone only for Remove), "You chose
  to keep it" where it applies, and Python's reason in one line. A figure that could not be measured is said, never a pass.
- **STATES, in words:** never run, off, out of date and did not finish (flag words), nothing readable, nothing passed this week.
- **Reached from:** a summary card on Research, a row in More, the search palette, the stock page's not-found state, and a line
  under Universe's title. No browser inspection has run (Task 39's).

### Universe
Read and Operate. The names the scan covers, recomposed 2026-11-06 (web overhaul Part 6) on the Stock page's frame.
- **FIRST VIEWPORT:** a back link to Research, the title "Universe" (24px, 800) and one muted line ("The names
  the scan covers. Would own and Watchlist take add and remove here; Indexes and Actively wheeling are set in
  config/universe.yaml."), then the list cards.
- **FORM:** one white card per list in the API's order (Indexes, Watchlist, Would own, Actively wheeling), two
  `minmax(0,1fr)` columns from 1024px, one below. A card: the list's name (17px, 700) with "12 names" at the
  right, one muted line on what the list is for (Would own: "The cash-secured-put allowlist: the system may sell
  puts on these names, so it may be assigned their shares."), the read-only note on the two file-managed lists
  ("Managed in config/universe.yaml. No add or remove control here."), the add field on the two others, then
  hairline rows: the ticker bold (a link to the stock page, 44px on a phone), the sector, "Wheeling" or
  "Dip-watch" as neutral status words on Would own, "Strike band 0.85", and a quiet Remove. An override keeps its
  badge (who and when, and Revert) under the row, and a removed base name stays listed, struck through. A
  failed command is a sentence, never red.
- **`?add=` and `?list=` (2026-12-09, Section G):** coming from Weekly candidates, the name is typed into that list's add field, the field is
  focused and scrolled to, and the search runs; nothing is picked, no dialog opens and no command is sent until the operator acts.
  A `list` other than Watchlist or Would own reads as the Watchlist.
- **Safety, unchanged:** adding to Would own opens the existing confirmation, which names the cash-secured put
  and the assignment; Watchlist adds at once; every change is a command with its receipt. `sectors` stays
  file-only, so nothing here reaches the concentration limits.
- **The proposal page (2026-12-09, Section C):** `NameLinks` sit under the title, beside and never inside the decision
  card, with a "Position" pill first once the proposal has an order and a known expiry. A proposal that is not found,
  or not loaded, keeps the Back link and links to Trades, History and Home. A traded card's link row and a sent or
  proposal card's symbol link are described under Components.
- No new token, colour, font, radius or elevation.

### Stock
Read. One name, and everything the system knows about it. VARIANCE 3, DENSITY 6. Recomposed 2026-11-06 (web
overhaul Part 5) on the Position page's frame.
- **THESIS:** a name is a price and the verdicts on it. The chart leads, with the value book's levels drawn
  across it; the value book's verdict comes straight after when the book would buy the name at a price (Ready,
  Watch or Wait on a list) or holds it.
- **OWN-WORLD:** the payslip. Sage paper; ink candles (an up day hollow, a down day filled: direction by shape,
  never by colour), the 50-day average as a thin ink line and the 200-day as a thin muted one, volume as light
  bars along the foot (the perforation tone), and the value book's fair value, entry ceiling, half sale and stop as dashed muted rules
  labelled on the price axis (two levels at one price share a label: "Fair value, Half sale $215.00"). White
  cards for every section. No lime: the page's one command, "Run Claude's analysis" in the value block, is
  secondary.
- **STORY:** the price and how fresh it is; where it sits against the value book's levels; the value book's
  verdict; the checks; the technicals; the statements as filed; then the news service's notes, the headlines,
  the crowd's tone and a model's written summary.
- **FIRST VIEWPORT:** desktop: a back link to Research, the ticker as the title (24px, 800), the name, exchange
  and "ETF" on a muted line, then the last price at 24px with "Delayed" as a flag word when it is stale and its
  age beside it (a hatched "Last price n/a" when there is none); then two columns: the chart (280px tall, on the
  paper) with one line of words under it naming every series, and the news service's notes in the 340px column on
  the right. Phone: title, price, chart, then the cards in DOM order.
- **FORM:** one grid as Position's (content left, a 340px column right from 1024px; the DOM order is the phone
  order). Left: chart, the value block when it leads, Checks, Technicals, Financial statements (the tables
  behind a closed disclosure, "Revenue, profit, balance sheet and cash flow, as filed"), the value block when it
  does not lead. Right: the notes, News, Sentiment, Model summary. Each section is a white card titled at
  17px/700; one still being built says "Building this section. It will appear shortly." and one that cannot be
  shown says the API's reason as written.
- **Words, not colours:** a check's state is a word (Fail is a flag word); the ribbon fills a passed check and
  outlines a failed one, both in ink; a warning carries "Caution" (flag) or "Note". Headline tone and the
  sentiment change are words and signs, never green or red, because they are not money. An unknown figure is a
  hatched n/a.
- **Model summary:** labelled by the model that wrote it ("Written by <model>, a language model that decides
  nothing"), because the summary backend can be Claude or another model; Claude's own words on this page are in
  the value block, each labelled as Claude's. "Generate summary" is a secondary button.
- **Name links and Your SYM (2026-12-09, Section C):** `NameLinks` (Stock current) sit under the name and price; the
  page is one placed grid of four items in the phone's order (the chart, Your SYM, the rest of the left column, the
  rest of the right), and from 1024px Your SYM is the top of the right column. Each list's name in the value block links
  to that list on Research. The not-found state adds links to Universe and Research.
- **Errors:** a name the research service does not know reads "The research service does not know ZZZZ. Check
  the ticker, or add it to the watchlist on Research."; any other failure reads "This page could not be loaded.
  It tries again when you reopen it."
- No new token, colour, font, radius or elevation.

### News
- **JOB:** Read. What moved, what is scheduled this week, and what the news service made of it. The one
  write is a ticker page's brief request (a `news_brief` command the news process drains). Nothing here trades.
- **FORM:** the Stock and Research frame (1200px, `px-4` on a phone, `px-7` from 768px; the 24px/800 title and a
  muted line, Refresh at the right). The Market card full width (regimes, up to six stories with each description
  labelled as Claude's, one line on the last 7 days of triage), then two single-track columns from 1024px
  (`minmax(0,1fr)` and 340px): **Latest** on the left, **This week** on the right. The DOM order is the phone order.
- **Latest:** the title, "The news service's posts, newest first, 30 at most.", the group chips (All, Macro,
  Market, Tickers, Earnings, Briefs: the chips appearance, ink when chosen, a 44px hit area on a phone) and a
  labelled "Filter by symbol" field (the shared field: 16px, 44px tall). Then the posts as white cards. Loading
  holds a block; a failed read, a service that has not written yet, and no match ("No posts match ZZZ in this
  group.") are sentences.
- **A post:** the emoji, the title (17px/700), a flag-amber "Critical" word, the time (Singapore, then New York) in
  muted tabular figures; the service's headline line with its sources as underlined inline links that say they
  open a new tab; the facts; the reaction grid; then the explanation in a pressed-sage block labelled "The news
  model's reading" ("Claude, or the local model when Claude cannot be reached; it trades nothing"), never as
  Claude's alone, because the news model falls back to a local one. The verdict is an outlined ink pill whose icon
  and words carry the direction: a forecast is not money, so it is never green or red ("Unclear" is muted). A
  digest says once that its readings and verdicts are the news model's.
- **This week:** one white card, "The next 7 days, in Singapore time with New York time beside it.", the economic
  releases ("0.4% vs 0.3% forecast", a missing forecast hatched) and the earnings (the ticker a link to its news
  page, 44px on a phone, a neutral "Held" word, the day and BMO/AMC) as quiet rows. Empty, not yet written,
  loading and failed are each said; the card never vanishes.
- **The feed's filters are in the address (2026-12-09, Section E):** the group is `?group=` and the symbol `?symbol=`
  (the typed text stays in the field and reaches the address only while it is a plausible symbol; the query still
  follows 300ms after the last keystroke), so Back returns to the filtered feed.
- **A ticker page** (`/news/SYM`): a back link to News, the ticker as the title and Refresh, then the `NameLinks`
  pills for the name (News current; the old "Stock page" pill is the Stock pill), then "Request fresh brief" (the secondary button; its receipt beside it; a refused
  request is a plain sentence, never red). Then the next earnings, the latest brief (a post card with its chart),
  the market picture's notes on the name, and "Recent stories": one card of rows, the headline bold, the source
  count, and up to two sources as links (44px on a phone, "(opens in a new tab)"). One column at most 820px wide.

### How it works
- **JOB:** Read. The system in plain English for the operator: what runs, who decides, and where to see it.
- **FORM:** the Stock and Research frame; the title and one muted line; then seven white cards in one column at
  most 820px wide, in this order: A day, from scan to order; Who decides what; Three books in one account; Sizing
  and the market; Rolls, assignment and freeing cash; What keeps it safe; Where to look. Each card is a 17px/700
  title, two to four short paragraphs at most 65 characters wide, and a "See it on" line of underlined links (44px
  rows on a phone) to the pages that show it. Static copy (`features/explain/ExplainPage.tsx`), no request; every
  sentence traceable to root `CLAUDE.md` or the code. Claude's limits and its two written exceptions are stated as
  limits. It replaced the eight-tab System Explanation pages (2026-11-07). From 2026-12-09 an eighth card, "Glossary", lists
  every term the console explains in place (`GlossaryCard`, data in `features/explain/glossary.ts`): the label, then
  "The system calls this <aka>." when the console's own words differ, then the sentence, with an anchor per term
  (`#term-<slug>`) that a Term's "More on How it works" opens. A term whose meaning was not traced to the code has no
  entry.

### More
Read and Operate. Six groups, each under a small muted heading: Look things up (Search, Research, Universe, Weekly candidates, News), Records (Ledger, statement import), Learn (How it works, What Claude knows), Bot (the bot card), Settings (Theme, the monthly income target) and System (system status, Credits). The Value book has no row: it has no page of its own (its candidates lead Research, and each name's file is on its stock page).

### What Claude knows
Read. Dials as the project default; the only thing that moves is a disclosure. Added 2026-10-22 for
the market picture build (docs/superpowers/plans/2026-10-20-market-picture.md, Task 22), reached from
a row on More at `/more/claude`. The composition is the operator's: the spec (section 11) pinned
"mockup option A" (the picture and the limits on top, one tile per Claude call, the dropped stories,
then the names), so da-vinci's structure workshop was skipped: pinned beats roll.
- **Names are links (2026-12-09, Section E):** each name in the Names card and each stock in Today's plan is a
  `TickerLink` to its stock page, inside the same heading. The same notes row on a stock's or a position's own page
  keeps the name as plain text, since that page is already about the name.
- **THESIS:** Claude is only as good as what it is shown, so show the operator exactly that. The
  page answers, in order: what does the system think the market is and what does that do to new
  puts; what is the picture Claude reads; which Claude call reads which blocks; what did Claude
  throw away; what is on file about each name. Refuses a settings-page look, a tile grid and every
  control: it shows, and nothing on it changes a limit, a size or an order.
- **OWN-WORLD:** the payslip, read as a reference sheet. Sage paper, white cards, one idea per card;
  Python's numbers in the stub face (figure lines under a perforation); regimes and states as words
  (a regime is a status word, flag amber for anything above normal); every piece of Claude's prose
  carries a label that says it is Claude's ("Claude's description", "Claude's reason", "Claude's
  story", "Claude's summary, general knowledge", and an upcoming event's title, "title: Claude;
  date found in C8123"), and a figure Claude quoted from the news carries
  the label "Reported in news (not computed by the system)" and sits apart from the story, which
  holds only the system's numbers; none of it sits on a button; a story Claude has not
  written, a health label that could not be worked out and a missing number are hatched `n/a`, never blank
  and never zero (only the "n/a" token is hatched, never the words around it). No lime: there is
  nothing here to act on.
- **STORY:** the regime and the limits it puts on new puts, with whether they are suspended today;
  the picture (stories first, the numbers behind them closed); the seven Claude calls and the
  blocks each reads; the stories dropped as noise, with Claude's reason and any the market later
  promoted; then one row per name.
- **FIRST VIEWPORT:** a back link to More, the title and a one-sentence dek, then the Regime and
  limits card: the flag lines that apply first (off in config, suspended today, cuts paused today),
  then SPY and QQQ as status words with a plain line each (base, raised today, eased) and each
  index's CSP limits as figure lines (budget, per trade, new puts a day, guaranteed lots), then the leveraged-ETF
  ceilings and Claude's cut mode as sentences (the cut sentence adds "paused today" when the circuit
  breaker has tripped). One column up to 720px wide at every size; two limit blocks side by side from 640px.
- **FORM:** one column in this DOM order on every viewport: Regime and limits, Market picture, What
  each call reads (a row per call, its blocks as non-interactive status-word chips, not a tile
  grid), Dropped as noise (the first five rows, the rest on request), Names (a row per name: ticker,
  words, Claude's story, the figures quoted from the news under their own label when there are
  any, upcoming dates, with the profile and the numbers behind a plain disclosure). Data arrives from one request, `GET /claude/context`; the page is read-only.
  Degrades by section: no news service says so in a sentence and the regime still shows; no regime
  says "No regime recorded yet" with a hatched n/a; a failed request is a sentence naming the retry.
- **FINISH:** unreviewed and undocumented is unfinished.
- **MASTERMIND B1 SECTIONS (2026-11-25, plan 2026-11-20-mastermind-b1 Task 28):** four cards appended after
  Names, in this order, in the same one column, each reading its own route (`/claude/knowledge`, `/episodes`,
  `/rungs`, `/audits`) so one failing is a sentence in its own card and the rest of the page stands. What the
  prompts showed (the newest candidate review's and roll review's facts: a disclosure per block, facts as id and
  text in the stub face, a block the prompt showed none of carries the word STALE on the hatch and shows no fact;
  a block's own as-of time is not stored, so the snapshot's time and age are what is shown); Claude's record (per
  lever the metric by policy under both valuations, each control's edge with its lower bound and expiry sign as
  figure lines, the bars as a Met / Not met checklist in words, "No report yet" when there is none); Claude's
  rungs (a row per lever: the rung as a status word, flag above R0, its top rung, who set it and when, the blockers
  to the next rung as a list); Claim audit (weeks newest first with counts and a Passed / Failed word, a week with
  an unanswered sample is a hatched Pending, and "n of 4 consecutive passing weeks"). Every figure is Python's and
  an absent figure is a hatched n/a, never a zero. No lime, no control, no new token.
- **TODAY'S PLAN (2026-12-02, plan 2026-11-28-mastermind-b2 Task 18):** a fifth Mastermind card appended after Claim
  audit, reading its own route (`/claude/plan`), so it failing is a sentence in its own card. The header is "Today's
  plan" with the plan day ("Wed, Dec 2") at the right, and the sentence under it says what the plan can reach: the
  review of a new put may read it, and in paper that review can lower an automatic put's contracts, never raise them.
  The card carries no "Record only" word, which was false for the card as a whole: only the plan's own cap is logged and
  not applied, and "Where the plan would bind" says that. When the Mastermind is off (`mastermind.enabled` false, the shipped
  state) a flag word "The Mastermind is off" says so, and no "No plan for this day" appears: every day would read so
  for the wrong reason. A day with a plan says "Plan in place", Claude's thesis (labelled as Claude's), the regime
  it reads, and figure lines for the brief (model and effort, when it was written, how long it took, what it cost; a
  figure not measured is a hatched n/a, never zero or $0.00). Each item is a row: the ticker, its stance in words ("No
  new puts", "Hold: up to 2 new lots", "Add: recorded, no effect", "No new puts, and a wish to hold less"), "Until Dec
  4" / "Until a scheduled event" / "Until the day ends", and "Wrong if gex.SPY.put_wall is below 590.00" (a hatched
  n/a when the item named none). A day with none says "No plan for this day" and why in words (the day's call budget
  was spent, no brief was run, an amendment came too late), then that the deterministic system runs the day alone.
  Below it the 08:45 check (its time, each flag as "NVDA: gap" with its detail, "No flag was raised", each falsifier
  with a word Held, Fired in flag amber, or Not measured on the hatch, and "Could not read: news"; no check is a
  hatched n/a and "No check has run for this day"), the availability counts as figure lines ("Where the plan would bind":
  sessions, puts considered, puts the plan would have cut below the review, and of them where the review had not cut;
  all four a hatched n/a before the first session) and the strip of the last 20 plan days: 20 small cells, solid ink for a
  plan and hatched for none, each named for assistive technology ("Nov 14: no plan, the day's call budget was spent"),
  with the first and last date under it, a legend and "A plan on 18 of the last 20 days." State is texture and words,
  never colour alone. Nothing here carries a brief's own ids. The record card and the rungs card also gained the plan's
  cap, the blocked-lot view and repair proposals in words, and a record that no bar can grant (the blocked-lot view,
  repair) reads "Record only" with why, not "Bars not met". No lime, no control, no new token.

## Agent Prompt Guide

Quick reference: paper `#f2f4ef` with white `#ffffff` cards, ink `#111410`, muted `#575d55`, lime
`#a6eb6e` for primary actions only, gain `#187a42`, loss `#c8322f`, flag `#fff1d6`/`#6b4500`; dark twins
end in `-dark`. Hanken Grotesk (800 headings, tabular by default) and Red Hat Mono for stubs. Tonal
elevation, no shadows except the sheet; 18px cards, round buttons; dashed perforation opens every
stub.

- "Build the Trades proposals list per web/DESIGN.md: Operate, payslip world, proposal cards with
  the Why disclosure above the stub, lime only on Review."
- "Restyle the Ledger table per web/DESIGN.md: Red Hat Mono figures, hairline rows, n/a with hatch
  for unknowns, no table borders."

Iteration: change one component at a time and name it by its `components:` key; add variants as
sibling keys; re-run the check after edits.

## Open Decisions

- **Monthly income target: RESOLVED 2026-10-15.** The operator sets it on More (none, a fixed amount, a percent of the account, or a percent of an amount); `web.monthly_income_target_pct` remains the fallback. The meter reads "No target set" until one is set.
- **Product name in the shell: RESOLVED 2026-11-07.** "IBKR Income", as built (the operator took the default).
- **Logo and favicon: RESOLVED 2026-11-07.** The wordmark is the text "IBKR Income" in Hanken Grotesk 800; the
  favicon is a text mark, an ink "I" on a sage-paper rounded square (`web/app/icon.svg`, the paper and ink values,
  no new colour). No drawn logo.
- **Icons: RESOLVED 2026-11-07.** lucide-react, as built.
- **Sheet exit: RESOLVED 2026-11-07.** The sheet closes immediately (the review sheet unmounts with its approval);
  no 180ms exit. Motion's "Exits are faster than entrances" holds for every other exit.
- **The decide controls' look: RESOLVED 2026-11-07.** The protected `DecideControls`, `ConfirmAction`,
  `HaltControl` and `AutonomyControl` keep their legacy bordered look inside sheets: the recorded exception to the
  round-button rule, so the safety controls are never restyled without their own review.
- **A disabled quiet button: RESOLVED 2026-11-07.** A quiet button that cannot be pressed (History's and Spreads'
  day arrows at the end of the range, Activity's month stepper at the first month and at this month, and the value
  decide sheet's Reject, `components/value/ValueDecide.tsx`, which is `variant="quiet" disabled={inFlight}` beside
  a sunk Approve) stays transparent and only dims; a disabled primary or secondary still drops to muted ink on sunk
  (`components/ui/Button.tsx`).
- **The unknown grey: RESOLVED 2026-10-14.** The light `unknown` is now `#61685d` (4.72:1 on
  pressed sage, 5.20:1 on paper, 5.76:1 on white), so small "n/a" passes AA anywhere, including the
  legacy pages that Parts 2-4 have yet to restyle.

## Decision Log

- 2026-12-09: **Web wayfinding, Task 39: the finish** (browser walk, critique, audit and polish over the built console at 1440
  and 390px, light and dark, against a scratch build with an unreachable API, so every read showed its failed or loading
  state). Four fixes, none a new token, colour, font, radius or elevation: `PageHeader` keeps the actions beside the
  title and the dek on its own line (a phone had dropped a lone Refresh icon under News's sentence); "Update from IBKR"
  holds one line (it stacked over three at 390px on Home); the Position page's labelled button no longer hangs 8px past
  the gutter (the old icon's negative margin); the ledger ticker's failed and no-history states keep the name's
  `NameLinks`. Left, with reasons, in the plan's Task 39 row: the wrapped Strategy track on Home at 390px (the
  primitive's documented wrap), the Stock page's row-1 gap under "Your SYM" on wide screens (needs a loaded chart to
  judge and a DOM-order trade-off to fix), `viewport-fit=cover` (not added: the top bar's safe-area inset is a no-op
  without it, which is harmless).
- 2026-12-09: **Web wayfinding, Section G: Weekly candidates** (plan Tasks 33-37). Extends the ratified system, so no workshop
  and no new token, colour, radius or shadow. A read-only page over the weekly community scan; the add is a link to Universe's
  prefilled add field and never lime; `addable` is computed by the API, not the page; a summary card on Research, a row on More,
  a palette entry. Skip and Too risky share the "Not a fit" chip. Browser inspection and the finish review are Task 39's.
- 2026-12-09: **Web wayfinding, Section F: plain English** (plan Tasks 27-32). Extends the ratified system, so no
  workshop and no new token, colour, radius or shadow. New primitives `Term` and `Caption`, the dotted-underline cue
  on an explained stub line, one glossary (`features/explain/glossary.ts`, every entry naming its `source`), Home's
  "Against the market" with "Risk limits" and "Extra-risk features" in place of the Mandate and Protections wording,
  captions and Terms across the console, and hover-only titles retired (the calendar button's note is now its
  description, the freshness title on `Money` is gone). Rule: a plain-English sentence is written only after the code
  that computes the thing was read; an item that could not be traced has no explanation. One item was not traced:
  "Premium booked (assignments book zero)" (see the plan's Task 32 row). Not inspected in a browser and not sent to
  the finish reviewer; both are Task 39's.
- 2026-12-09: **Web wayfinding, Section E** (plan 2026-12-09-web-wayfinding-and-plain-english Tasks 22-26). Extends
  existing surfaces, so no structure workshop and no new route. News' group and symbol and Fills and orders' list and
  window live in the address; the news ticker page, the ledger ticker page, a ledger trade's sheet, orders, fills,
  campaign panels, Today's plan, the Names card and the search palette's ticker rows lead to the name's other pages;
  no row that is itself a button or a link holds a link (rule R1), so a ledger trades row and a campaign header link
  from their opened panel. The grep sweep over `{...symbol|underlying|ticker}` classified every hit (the table is in
  the plan's Progress log, Task 26). Walks W3 and W4 were not run (no browser or served build may run here): they are
  Task 39's. Not inspected in a browser and not sent to the finish reviewer; both are Task 39's. No new token,
  colour, font, radius or elevation.
- 2026-12-09: **Web wayfinding, Section D** (plan 2026-12-09-web-wayfinding-and-plain-english Tasks 18-21). Extends
  existing surfaces, so no structure workshop and no new route. Research's list and Portfolio's search, status and
  symbol live in the address; Home's value and sector names, Portfolio's names, legs and calendar contracts, and
  Research's cards link to their pages; a name card with an open campaign gains a quiet "The wheel" link. Walk W2 was
  not run (no browser or served build may run here): it is Task 39's. Not inspected in a browser and not sent to the
  finish reviewer; both are Task 39's. No new token, colour, font, radius or elevation.
- 2026-12-09: **Web wayfinding, Section C** (plan 2026-12-09-web-wayfinding-and-plain-english Tasks 12-17). Extends
  existing surfaces, so no structure workshop and no new route. New link pieces (`TickerLink`, `ContractLink`,
  `ProposalLink`, `DayLink`) and the `NameLinks` pill row; a Traded card's "Details" button becomes a link row
  (Proposal, Position, the symbol); the Proposal and Position pages carry `NameLinks` (and keep them when not found);
  the stock page gains `NameLinks` and the "Your SYM" card, laid out as one placed grid. Four link rules (R1 to R4) are
  in Navigation. Walk W1 was not run (no browser or served build may run here): it is Task 39's, and Trades' hand-carried
  return query is kept until it has been walked. Not inspected in a browser and not sent to the finish reviewer; both
  are Task 39's. No new token, colour, font, radius or elevation.
- 2026-12-09: **Web wayfinding, Section B** (plan 2026-12-09-web-wayfinding-and-plain-english Tasks 7-11). Extends
  existing surfaces, no structure workshop and no new route. A trail of the pages this tab visited, with a Back link
  and a breadcrumb on the seven nested pages; a 48px phone top bar (wordmark, Search, the bot's state) that replaces
  "no header on a phone"; one Bot controls sheet opened from four places; the halted banner's "Bot controls" is a
  button; `PageHeader` (back slot, title, dek, actions); `useUrlState`. New Navigation section. Not inspected in a
  browser and not sent to the finish reviewer (no browser or dev server in `web/`); both are Task 39's. No new
  token, colour, font, radius or elevation.
- 2026-12-09: **Web wayfinding, Section A** (plan 2026-12-09-web-wayfinding-and-plain-english Tasks 1-6). Extends
  existing surfaces, so no structure workshop and no new route. The phone tab bar counts what waits on Trades and its
  labels are 12px; the rail and the tab bar are both the "Main" navigation and the wordmark links home; a skip link;
  Refresh splits into the page icon (label on focus, no `title`) and the labelled "Update from IBKR" button; inline
  links are underlined (a new Links rule); More opens as six headed groups; Home's phone order is corrected to
  include the mandate card and protections strip. Copy: "Sizing and scores", "Names you follow", "Cash set aside
  for puts", one spelling of "realised". No new token, colour, font, radius or elevation.
- 2026-12-07: **Today's plan says what the plan can reach.** Removed the card's "Record only" word and the sentence
  "it changes no size, no gate and no order": the candidate review is shown the plan and its cut applies in paper. Copy
  only; no new token, colour, font, radius or elevation.
- 2026-12-02: **Today's plan on What Claude knows** (plan 2026-11-28-mastermind-b2 Task 18). Added `PlanCard` (Surfaces,
  What Claude knows) after Claim audit, with `plan.ts` (the words: stances, causes, units) and a `usePlan` hook. Extends an
  existing surface, so no structure workshop and no new route. The 20-day strip is solid against hatched, so state never
  rests on colour; an unmeasured figure is a hatched n/a. The episodes and rungs cards name the three new levers (the
  plan's cap, blocked lots, repair proposals) and say "Record only" for a record no bar can grant. No new token, colour,
  font, radius or elevation.

- 2026-11-25: **Four Mastermind B1 sections on What Claude knows** (plan 2026-11-20-mastermind-b1 Task 28). Added
  `KnowledgeCard`, `EpisodesCard`, `RungsCard` and `AuditCard` (Surfaces, What Claude knows) after Names. Extends an
  existing surface, so no structure workshop and no new route. A stale block and an unanswered week are words on the
  hatch (STALE, Pending), a rung above R0 is a flag word, and the bars are a checklist of the words Met and Not met:
  state is never colour alone. No new token, colour, font, radius or elevation.

- 2026-11-19: **The manual order form on Trades** (Run 2 foundations Task 23). Added `ManualOrder` (a form card and an
  order card, Surfaces, Trades) at `/trades/manual`, reached by a quiet link in the Trades title row. It reuses the
  stub's perforation and figure face for the envelope before and after, so a quote never reads as a fill and an
  unknown is a hatched n/a. Lime stays on the single Send (or the live Confirm); a refusal is a flag word with its
  reasons in words, never red. No new token, colour, font, radius or elevation.

- 2026-11-19: **The mandate card and the protection strip on Home** (Run 2 foundations Task 15). Added the two cards
  (Surfaces, Home). A breach is a flag word with the leg named, not red, because the figures are percents and the
  Words First Rule keeps state off colour alone; an unknown is a hatched n/a; "never" is muted ink. The calendar's
  caption says the figure is premium booked and an assignment books zero. No new token, colour, font, radius or
  elevation.

- 2026-11-14: **The risk envelope card on Portfolio** (risk-envelope plan, Task 15). Added the Envelope card
  (Components) and its Surfaces bullet. The rules that shaped it: unknown is a hatched n/a and never a zero; an
  over-limit reading is said in a word, not a colour; "Not enforced yet" is a neutral word because a measurement
  that blocks nothing is not an alarm; the switches sit behind a closed disclosure because they are reference, not
  the reading. The hero figures use the Account card's display face (Hanken 800, tabular) and the figure lines the
  mono face. No new token, colour, font, radius or elevation.

- 2026-11-07: **The Open Decisions closed** (web overhaul Part 7, Task 9; the operator took all six defaults on
  2026-11-07). "IBKR Income" as a text wordmark, a text-mark favicon, lucide icons, the immediate sheet close, the
  protected decide controls' bordered look as the recorded exception, and a disabled quiet button that stays
  transparent and only dims (the shared Button rule changed for the quiet variant only; its four users are History's
  and Spreads' day arrows, Activity's month stepper and the value decide sheet's Reject). No new token, colour,
  font, radius or elevation.
- 2026-11-07: **How it works rebuilt small** (web overhaul Part 7, Task 6; the operator's answer (a)). Seven short
  cards of plain English replace the eight-tab System Explanation, which said nothing of spreads, the value book,
  regime sizing, capital release, the news thread or the roll redesign. No new token, colour, font, radius or
  elevation.
- 2026-11-07: **News on the payslip** (web overhaul Part 7, Tasks 3-5). The feed and the ticker page take the Stock
  and Research frame; the calendar is one card of rows that says when it is empty or failed instead of vanishing;
  the news verdict is an outlined ink pill (a forecast is not money); the explanation is labelled as the news
  model's reading, since the news model falls back to a local model; the ticker page links to the stock page
  (the operator's answer: keep the page). No new token, colour, font, radius or elevation.
- 2026-11-07: **Two Part 6 proposals taken** (web overhaul Part 7, Task 1; the operator's answer). The rail's
  Search row is an outlined field (a control-edge border on white) instead of a pressed-sage row, so the current
  destination is the only pressed-sage row in the rail; a sector's IV-rank count reads "(7 with history)" instead
  of a bare "(7)". No new token, colour, font, radius or elevation.
- 2026-11-07: **da-vinci finish of Research, Universe and search** (web overhaul Part 6, Task 15). Reviewed
  rendered at 320, 390 and 1440 px in both themes. Your watchlist's row was recomposed on a phone (the quote beside
  the name, the facts on the full width, Remove on its own 44px row; at 320px the facts had been squeezed to a
  word a line and "Delayed" collided with them), the palette says "Searching tickers." while a first answer is
  pending, and a failed ticker search in either Follow field says so instead of "No ticker matches yet." No new
  token, colour, font, radius or elevation.
- 2026-11-06: **Research, Universe and the search palette on the payslip** (web overhaul Part 6). Added the Search
  palette component (one dialog in the root layout: pages and tickers, the arrow keys, a status line in words),
  the rail's Search row (Research's icon became a telescope so the magnifier means search alone), More's Search
  row, and the Research and Universe Surfaces. The operator ruled that search finds tickers and the console's own
  pages from a fixed list (no API change) and that Research's list is "Your watchlist", apart from the scan's own
  on Universe. A watchlist or sector move is a price, not money, so it is signed and never green or red. No new
  token, colour, font, radius or elevation.

- 2026-11-06: **The stock page on the payslip** (web overhaul Part 5). Added the Stock surface. The chart keeps its
  candles (the HANDOFF's call: keep `PriceChart`, add the value book's levels) but draws them in ink with direction
  by shape, and the levels as dashed rules; every section is a card; the value block leads for a priced or held
  name; checks, headline tone and sentiment say their state in words, never in green or red, which stay for signed
  money. The written summary is labelled by its model, not as Claude's. No new token, colour, font, radius or
  elevation.
- 2026-11-05: **Not-found and error pages** (web overhaul Part 4, Task 15). Added the paragraph under
  Components and the two root boundaries (`app/not-found.tsx`, `app/error.tsx`). The rule that shaped them: a
  page that failed to draw is not a place to act, so each has one secondary action and no lime. No new token,
  colour, font, radius or elevation.
- 2026-11-05: **The value book on Portfolio and At IBKR; no flag for a book that never ran** (web overhaul Part 4,
  Task 10). Added the Value chip and the "Value book" card to Portfolio's Positions, the Value chip to At IBKR, and
  a link from every value row to the stock page's value block (Surfaces: Portfolio, Activity, Home). The rule that
  shaped the flag: unknown is never none, so a failed or pending book read keeps "Value book unavailable", and only
  a book read that says off and never written drops it. No new token, colour, font, radius or elevation.
- 2026-11-05: **Value taps in Needs you and the phone banner** (web overhaul Part 4, Task 9). Added the value
  rows to "Needs you" and the value count to the proposals banner (Components, Surfaces: Home). The rule that
  shaped it: the lime Review is the only act on a proposal, and a value proposal already has one on the Value
  card, so Needs you carries a secondary link that jumps there instead of a second Review (and a second decide
  flow polling the same command). No new token, colour, font, radius or elevation. Not changed: a banner with
  both kinds keeps its lime Open for Trades; the value ones are decided from the card below.
- 2026-11-05: **Honest words, Back remembers, a title on every route** (web overhaul Part 4, Tasks 11-14). The
  Surfaces bullets "Unknown is said, and Back remembers" (Trades) and "Honest words and the cross-links"
  (Activity) record the edits; every route now has its own tab title (no visual change). The rule that shaped
  them: unknown is never none, so a failed read says so in a sentence, and a link back returns you to where you
  were. No new token, colour, font, radius or elevation.
- 2026-11-05: **A value tap says when the value process is not checking** (web overhaul Part 4, Task 8). Added a
  note under a value tap's receipt while the command is pending: a flag-toned "Not checking" word and one
  sentence with when the value process last checked (or that it has not yet), shown only when the drain is stale.
  The rule that shaped it: the protected receipt names "the trading service" when a drain is stale, which is the
  wrong process for a value tap, so the value controls give the receipt a healthy drain and say the true thing
  themselves. Unknown (the book not read yet) is silent, not stalled. Composed from `StatusWord` and the muted
  caption size: no new token, colour, font, radius or elevation.
- 2026-11-05: **The value kind across Home** (value book Part 6, Section I). Added Value to the strategy
  switcher and taught the pay card, the Positions card, Done today and the realised calendar (and Activity's
  pay stub) to carry it (Components, Surfaces: Home and Activity). No new token, colour, font, radius or
  elevation. The value book's realised result is a separate stub, never a line inside the net, because the
  income target is the wheel's wage. Critique and audit at 1440px and 390px against a mock of the Home
  endpoints found two things, fixed: the realised line sat directly under the "Net so far" total and read as part
  of the sum (now its own stub under the pay stub), and a "Value book" status word repeated its group heading on
  every share row (removed). Not changed: at 390px the five-option switcher wraps to two rows, which is the
  control's own designed wrap. Not captured: dark.
- 2026-11-05: **Top opportunities on Research** (value book Part 6, Section H). Added the strip above the
  watchlist (Surfaces, Research) in `features/research/`. The price bar is a new component, not a new token:
  it uses only the sunk and border fills, the ink and muted text colours and the hatch, no animation, and its
  labels never rely on colour (each level has its own mark shape and a printed name and number). The strip is
  read-only and links only. Critique and audit at 1440px and 390px (light) against a mock of `GET /value/top`
  found two things, fixed: a lower row's leader line ran through another label (labels now sit over the leaders
  on the card's own fill) and the file's age floated under a short card (now pinned to the foot). Not captured:
  dark, because the scratch build follows the stored theme preference, not the OS.
- 2026-11-05: **Value block on the stock page** (value book Part 6, Section G). Added the "Value book on
  SYMBOL" card under the name notes (Surfaces, Research) in `features/stock-value/`, mounted with one line.
  The one command it sends, `value_analyse`, lives in `AnalyseButton` (confirm-less, with a receipt), so the
  `web/features` command grep now names `features/stock-value/AnalyseButton.tsx` and its test beside
  `features/more/TargetCard.tsx` and its test. "Run Claude's analysis" is a secondary button: it asks for a
  read and changes no order state, so it does not take lime. No new token, colour, font, radius or elevation.
  Critique and audit at 1440px and 390px, light and dark, against a mock of `GET /value/GOOGL`, found three
  things, fixed: Claude's read date was repeated beside every label in full (now said once under the heading,
  with a short "read Nov 2, 2026" beside each label), Python's baseline and Claude's verdict floated between two
  lists (now inside Claude's fair value box), and gate ids lost their acronyms ("Fcf positive", now "FCF
  positive").
- 2026-11-05: **Value card on Home** (value book Part 6, Section F). Added the "Value book" card after
  Positions (Surfaces, Home) and its decide flow in `components/value/`: a new `ValueDecide` that mirrors the
  protected `DecideControls` shape (confirm first, one command, a receipt, in-flight disable, persistence
  under `value:<proposal id>`) and sends `value_approve` / `value_reject` with the fingerprint from
  `GET /value/book`. Approve and Reject use the Button primitive as secondary and quiet inside the review
  sheet; lime stays on Review. No new token, colour, font, radius or elevation. Critique and audit at 1440px
  and 390px, light and dark, found three things, fixed: the missing next exit was one long hatched phrase
  (now a plain label and a hatched n/a), a waiting-for-cash word repeated beside its own sentence, and the
  sheet's expiry ran on after the reason in lower case.
- 2026-10-28: **Portfolio, Trades, Activity and refresh follow-ups**, at the operator's request. The Account
  card's hero is now a two-ring donut (net liquidation in the centre, buying power used outside, cash left
  inside) in place of two long figure blocks; the name card gains the price at its top right, the open P&L as
  its hero and a figure strip (`GET /portfolio/positions` gained `underlying_price`, its basis and date). The
  History and Spreads day stepper puts Today left of the arrows so the arrows never jump, and next from a past
  day returns to today when no later day has trades. Added **Select** and **Date picker** in place of the
  browser's native controls on Activity and the ledger Trades page, and a **Refresh button** on Home, a
  position's page, Stock, News, a news ticker, Trades and Activity. No new colour or token: the donut uses
  `content`, `muted` and `sunk`, the pickers the Field's edge and the chip's ink fill.
- 2026-10-28: **Web overhaul Part 3, Portfolio and Activity, built**
  (docs/superpowers/plans/2026-10-23-web-overhaul-3-portfolio-activity.md; the operator asked for it to be
  planned with its own rulings). Portfolio: three views in `?view=` and the Account card; Positions grouped
  by name over Home's rows, with totals that never hide an n/a; Campaigns with their money before
  commissions; the Calendar with event words on the expiries they precede. Activity: four views in
  `?view=`; Pay a month at a time (`?month=`) with the totals, the curve and the legs under one set of
  filters; the Ledger overview in the figure face, with its trades, ticker and import pages leading back to
  it; Fills and orders as three lists that are never merged; System with the sizing record above the score
  against outcome. `/ledger` redirects into Activity. New components: Account card, Name card, Campaign
  thread, Expiry day, Month stepper, Order row, Fill row and Execution row, Sizing record, Ledger figure
  lines. No new colour, font, radius, elevation or token, so no workshop. The da-vinci finish (Playwright at
  320, 390 and 1440px, light and dark, over a synthetic API) found what the tests could not see and fixed
  it without changing the system: a page-level grid with no column template sized its one column to its
  widest table, so the System view, Pay with a thread open and the ledger's pages clipped on a phone
  (they are now one `minmax(0, 1fr)` column and a table scrolls inside its card); tables that scroll on a
  phone say so; the ledger's chart axis ran into the sentence beneath it and its monthly chart named two
  bars by colour alone. The month stepper's disabled arrows join the open "disabled quiet button" decision.
  Protected files unchanged.
- 2026-10-23: **Market picture on the working surfaces.** The Market card (Home, Trades Proposals, News),
  name notes (position, stock and news ticker pages), "Weak health" and "Event" words on position rows
  and Trades History's "Held back or trimmed" list now show the market picture build where the operator
  already looks, instead of only on /more/claude. Everything is composed from existing parts (`Card`,
  `StatusWord`, the `Name` row, the perforated rules): no new colour, font, radius, elevation or token, so
  no workshop. Home's order (hero, pay, then market, then positions) keeps "what is the account doing"
  ahead of "what is the market doing". Verified in the running app against real data on Home, News and a
  stock page; Trades History needs the API restarted to serve `/claude/sizing`.
- 2026-10-22 (whole-branch review R7): **What Claude knows**, Name row: each upcoming event now
  carries a small muted note, "(title: Claude; date found in C8123)", after its date and title. The
  review found that only the date is checked against the cited news cluster (Python), while the
  title is Claude's and could be invented, yet the row showed both with the same weight and no
  label, and the prompt rendered the same event as if Python had verified it (`dossier_text.py` is
  fixed in the same pass). The note uses the page's existing words for Claude's text and the
  evidence-id style (figure face, one unbroken run); no new component, colour, font, radius,
  elevation or token. Small edit inside an existing surface: no workshop, no capture round; the
  muted text on the white card was measured earlier at 6.77:1 and no new pair is introduced.
- 2026-10-22 (later still): **What Claude knows**, Regime and limits card: today's circuit breaker is
  now an amber flag word, "Cuts paused today", with "The circuit breaker tripped, so Claude's size
  cuts are recorded but not applied until tomorrow" beside it, replacing the plain sentence added
  earlier today (operator decision in the open-items walk-through, plan Task 23 Step 0c; the
  earlier entry's "if it proves easy to miss, a flag word is the next step" is taken). It reuses
  `StatusWord` in the flag tone, as "Suspended today" does; no new component, colour, font, radius,
  elevation or token. The critique first placed it where the sentence was, after the cut-mode line;
  rendered at 390px that put it about a screen below the fold, under both index blocks, while
  "Suspended today" is in the first screen. So it joins the flag stack at the top (order: Off in
  config, Suspended today, Cuts paused today) and the cut-mode sentence gains ", paused today" when
  the breaker has tripped, so the standing line never says "applied" on its own while the pill says
  otherwise. Contrast measured: flag word 7.59:1 light (`#6b4500` on `#fff1d6`) and 8.92:1 dark
  (`#f5cf7a` on `#3a2e12`), the sentence 15.08:1 on the dark card; no horizontal scroll at 390.
- 2026-10-22 (later): **What Claude knows** gained two things, both from the operator's open-items
  walk-through (docs/superpowers/plans/2026-10-20-market-picture.md, Task 23 Step 0b). (1) The
  Regime and limits card says "Cuts paused today: the circuit breaker tripped." after the cut-mode
  sentence when today's breaker has tripped (`claude_cut_breaker_tripped_today`, read from the
  sender's day state). The operator asked for a plain sentence and no new component, so it is a
  `p` in body ink, not an amber status word like "Suspended today"; if it proves easy to miss, a
  flag word is the next step. (2) A Names row shows the figures Claude quoted from the cited news
  (`reported`, each already checked in Python against the cited cluster's text) under the label
  "Reported in news (not computed by the system)", apart from "Claude's story", with each item's
  cluster id as its evidence; nothing is shown when there are none. The critique found the items
  ran together when they wrapped at 390px and "Evidence:" split from its id; fixed with a gap
  between items and a non-breaking evidence run. No new component, colour, font, radius,
  elevation or token.
- 2026-10-22: Added the **What Claude knows** surface (`/more/claude`, a row on More) for the market
  picture build (docs/superpowers/plans/2026-10-20-market-picture.md, Task 22). Read mode over one
  request, `GET /claude/context`: the regime and its CSP limits, the picture, a row per Claude call
  with its prompt blocks, the stories dropped as noise, and a row per name. The composition was
  pinned by the operator's spec (mockup option A), so the structure workshop was skipped. The
  operator's plan said "tiles" for the calls; a grid of equal tiles is the KPI-tile grid this file
  refuses, so each call is a row with its blocks as chips. The plan's single top card is two cards
  (Regime and limits, Market picture), because it asked two questions. New components: Regime and
  limits card, Picture card, Call row, Dropped row, Name row. No new colour, font, radius,
  elevation or token. Claude's prose is labelled everywhere it appears; no lime.
- 2026-10-19: Web overhaul Part 2, Trades, built
  (docs/superpowers/plans/2026-10-19-web-overhaul-2-trades.md) and revised by the operator the same
  day for the account's full autonomy. `/trades` is the strategy switcher and three wheel views,
  Proposals, History and Assessed (Credit spreads has Spreads only), kept in `?view=`, with a smart
  default (Proposals when something waits on you, History otherwise, decided once per visit) and
  History's day in `?day=`. Who approved each trade is recorded (`approvals.decided_by`: the
  system, the web or Telegram) and shown in words, never guessed. A roll names both legs on the
  card, the History rows and the detail page, and sums to its net at the quotes it was priced at.
  The spreads books are trade-first, with the menu Claude saw kept as the reason, over the new
  `GET /spreads/picks`. The approval detail page is restyled, and its ideal zone no longer plots a
  premium on a strike axis (the strike against the strike zone; the premium against the least
  credit worth taking). Propose a roll moved from the Shorts table to the short option's own page
  (the **Roll card**), with a **Roll alert** word on Home's position rows; the controls strip left
  Trades (the bot card has them) and only the not-draining line stayed. New components: In-flight
  order row, Not-traded row, History, Spreads books, Assessed card, Roll card. No new colour, font,
  radius, elevation or token. The da-vinci finish moved the hatch off whole sentences (an
  unreadable menu, the IV-rank-unavailable tag) onto a small mark beside the words, since
  same-coloured lines through every letter made them hard to read. Open and proposed, not decided:
  a disabled quiet button (the day arrows) takes the sunk fill, so the one you cannot press looks
  more solid than the one you can; keeping it transparent would change the Buttons rule for every
  variant. Protected files unchanged, and the decide controls' look stays the recorded exception.
- 2026-10-15: Web Home follow-ups, at the operator's request
  (docs/superpowers/plans/2026-10-15-web-home-followups.md). Added the Trade card ("Done today" under
  Needs you, filter pills All / Opened / Closed / Rolled; Closed and Rolled give their reason and a
  stub that sums the whole trade to its realised P&L), the Realised calendar (a calendar button
  replaces "Chart by TradingView" at the end of the chart's range row), the Search field on the
  Positions card, row links to a new **Position** surface (chart on top, headlines directly under
  it, as the operator composed it, so the structure workshop was skipped: pinned beats roll), and
  the Income target card on More. New tokens: `field`, `calendar-day`, `calendar-day-selected` (no
  new colour, font, radius or elevation). The TradingView licence link moved from the chart to
  More's Credits card (the licence needs a link somewhere users can reach; deleting it would breach
  it). Lime appears once more: Save on the income target card, the card's one action.
- 2026-10-14: Ratified. The operator approved this file on 2026-10-14 after the Section E
  reconcile of the Part 1 build (web overhaul Part 1: Home, the three read-only routes, the shell
  and the primitives), including the `unknown` darkening below. Two recorded exceptions to the
  contract stand: the legacy bordered Approve, Reject and Halt buttons (and the native rung select)
  inside the sheets, which are protected safety files, and the 24px stub lines (WCAG 2.5.8). Two
  decisions stay open: the sheet's 180ms exit animation and the restyle of the decide controls.
- 2026-10-14: The operator darkened the light `unknown` token from `#6e7569` to `#61685d`
  (5.20:1 on paper, 4.72:1 on pressed sage, 5.76:1 on white, up from 4.30, 3.90 and 4.76), so small
  "n/a" text passes AA on every surface, including about 30 legacy files that set it on paper or
  sage. The dark twin `#8a9286` is unchanged (4.72:1 or better on the page, card and pressed fill).
  The `.hatch` stripes read slightly stronger in light. Resolves the "unknown grey" open decision.
- 2026-10-14: Section E review: added the `caption` type step (13px, the size every secondary
  line and the bot card already use; the `bot-card` token said 14px); the pay figure drops below
  its title as a whole on a narrow phone, never splitting "of" from its amount; the chart's
  TradingView credit is a text link beside the range chips instead of a logo over the line.
- 2026-10-14: Reconciled to the Part 1 build (web overhaul Task 14 Step 7), awaiting the
  operator's ratification: added the `control` type token (13.5px/600, the strategy switcher and
  theme toggle; 17px does not fit four segments at 390px) and the tokens `on-primary-dark`,
  `sunk-deep-dark`, `button-quiet`, `filter-chip`, `meter`, `bot-card`, `halted-banner`; the hero
  is 800 at every size; recorded the 44px phone hit areas and the 24px stub-line exception, the
  `--shadow-sheet` token, the legacy decide and bot controls as an exception inside the sheets, the
  proposal card's real states (no "stale data" state: the API has no stale signal), the account
  hero, positions card, needs-you column and banner, rail, tab bar and More; lime on the phone
  banner's Open; ink text selection; the sheet's immediate close (180ms exit moved to Open
  Decisions); spreads data resolved by `GET /spreads/positions`.
- 2026-10-13: Added the strategy switcher (All, CSPs, CCs, Credit spreads) at the top of Home and
  Trades, plus the same tabs on the Positions card, at the user's request. It scopes everything
  below the hero; the hero stays account-wide.
- 2026-10-13: Created from the thorough interview, replacing the dark-only IBM Plex world. Direction:
  the payslip (candidate 1 of 7, Claude's pick, roll seed 1090290943), revised by the user with a
  collapsible Why above the stub, a collapsible October pay card, and positions beneath it. Theme:
  light default with a dark toggle and a follow-OS option. Navigation: Home, Trades, Portfolio,
  Activity, Research, News, More. Monthly target is a percentage of account value.
- 2026-10-15: Added `RollModeControl` (Auto-execute or Propose only) beside `AutonomyControl` in the
  controls strip and the Bot sheet, at the user's request. It reuses the rung select's native
  styling and receipt, no new tokens.
