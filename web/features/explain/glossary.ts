/**
 * What the console's terms mean, written once (spec 2026-12-09 section 8.5). A `Term` reads `short`
 * by slug; the Glossary card on How it works renders the lot. Every entry names its `source` (a
 * file:line or a doc) for whoever keeps it true: a wrong risk explanation is worse than none, so a
 * term with no traced meaning has no entry (section 8.6). `short` is one sentence of at most 30
 * words; `aka` is what the system or IBKR calls it. glossary.test.ts holds the rules.
 */
export type GlossaryEntry = {
  slug: string;
  label: string;
  aka?: string;
  short: string;
  long?: string;
  source: string;
};

export const GLOSSARY: readonly GlossaryEntry[] = [
  // Account and the market comparison
  {
    slug: "mandate",
    label: "Against the market",
    aka: "the mandate",
    short:
      "Two promises measured against a half S&P 500, half Nasdaq-100 mix: do not swing more than it, and do not fall much further than it.",
    source: "src/reporting/scoreboard.py:14-17,244-266",
  },
  {
    slug: "benchmark",
    label: "50/50 mix",
    aka: "the 50/50 SPY and QQQ benchmark",
    short: "Half SPY (an S&P 500 fund) and half QQQ (a Nasdaq-100 fund), used as the yardstick for the account.",
    source: "src/reporting/scoreboard.py:12-13",
  },
  {
    slug: "run",
    label: "Run",
    aka: "Run 2",
    short: "A run is a period of the account under one set of rules. Run 2 began when the account restarted from cash.",
    source: "docs/runs/README.md:4-5,39-40",
  },
  {
    slug: "net-liquidation",
    label: "Net liquidation",
    aka: "NLV",
    short: "What the account would be worth if everything were sold at current prices, cash included. IBKR's figure.",
    source: "src/api/routers/portfolio.py:214-217",
  },
  {
    slug: "return",
    label: "Return since the run began",
    aka: "NLV return",
    short: "How much the account has grown or fallen since the run began, with deposits and withdrawals taken out so only the trading counts.",
    source: "src/reporting/scoreboard.py:8-11,590-600",
  },
  {
    slug: "drawdown",
    label: "Fall from its high",
    aka: "drawdown",
    short: "How far the account is below its highest value of this period, right now.",
    source: "src/reporting/scoreboard.py:228-234",
  },
  {
    slug: "beta",
    label: "Beta",
    aka: "beta",
    short: "How much the account tends to move when the 50/50 mix moves. 1.0 is as much; below 1.0 is calmer.",
    source: "src/reporting/scoreboard.py:252-258",
  },
  {
    slug: "excess-return",
    label: "Ahead or behind",
    aka: "excess return",
    short: "The account's return minus the 50/50 mix's return, in percentage points. Positive means ahead.",
    source: "src/reporting/scoreboard.py:598-600",
  },
  // Risk limits
  {
    slug: "risk-limits",
    label: "Market-fall limit",
    aka: "envelope enforce",
    short:
      "Caps how much a sudden 10% market fall could cost. When active, a new put that would break the cap is made smaller or refused.",
    source: "SETUP.md:2300-2307",
  },
  {
    slug: "slow-loss-brake",
    label: "Slow loss brake",
    aka: "slow breaker",
    short:
      "If the account falls a set share below its recent high, the budget for new puts is cut and the spreads book opens nothing. Only you can reset it.",
    source: "SETUP.md:2359-2370",
  },
  {
    slug: "stacking-limit",
    label: "Stacking limit",
    aka: "stacking rule",
    short:
      "Stops puts piling up: halves or blocks a new put when the name has a put expiring soon, an in-the-money put, two puts sent today or a deep loss.",
    source: "SETUP.md:2411-2418",
  },
  {
    slug: "tech-cap",
    label: "Tech cap",
    aka: "group cap",
    short: "Keeps tech-linked shares and puts under a set share of the account before another tech put. 3x funds count triple.",
    source: "SETUP.md:2407-2411",
  },
  {
    slug: "repair-suggestions",
    label: "Risk-reduction suggestions",
    aka: "repair proposals",
    short:
      "Each evening the system may suggest ways to lower risk, such as selling a call on shares or trimming. Nothing happens unless you tap.",
    source: "SETUP.md:2481-2494",
  },
  {
    slug: "index-put-insurance",
    label: "Index put insurance",
    aka: "hedge bridge",
    short: "In the practice account only, the system may buy index puts as insurance while the risk limits tighten.",
    source: "SETUP.md:2326-2333; CLAUDE.md, the hedge fence",
  },
  {
    slug: "leveraged-fund-puts",
    label: "Puts on 3x funds",
    aka: "leveraged sleeve",
    short: "Off unless turned on. Allows small puts on 3x funds (TQQQ, SOXL) after a pullback or bottoming signal. More risk, not less.",
    source: "SETUP.md:2379-2391",
  },
  {
    slug: "leveraged-entry-signal",
    label: "Leveraged entry signal",
    aka: "LES",
    short:
      "Practice account only, once turned on: buys 3x fund shares (TQQQ, SOXL) on a pullback or washout signal and sells them when the trend breaks. More risk, not less.",
    source: "SETUP.md:2499-2510",
  },
  {
    slug: "recording-only",
    label: "Recording only",
    aka: "record",
    short: "The rule measures and logs what it would have done, but changes nothing yet.",
    source: "SETUP.md:2285-2310",
  },
  {
    slug: "regime",
    label: "Market regime",
    aka: "Normal, Cautious, Stressed, Crisis",
    short: "The system's read of market stress, from the VIX and price trends. Above Normal, it opens fewer and smaller new puts.",
    source: "src/analytics/regime.py:1-22; web/features/market/market.ts:9-16",
  },
  {
    slug: "risk-envelope",
    label: "Risk envelope",
    short: "Limits on how much a market fall could cost the account.",
    source: "SETUP.md:2285-2291",
  },
  {
    slug: "s10-gross",
    label: "S10 gross",
    short:
      "Estimated loss if the market drops 10% at once, as a share of the account, with no credit for options you hold long.",
    source: "src/analytics/shock.py:32-35,157-192; CLAUDE.md, hard line 9",
  },
  {
    slug: "stock-exposure",
    label: "Stock exposure",
    aka: "U_ew",
    short: "Shares you hold or could be made to buy, with 3x funds counted triple, as a multiple of the account.",
    source: "src/analytics/shock.py:220-237; SETUP.md:2285-2291",
  },
  {
    slug: "glide",
    label: "Glide",
    aka: "Glide week N of M",
    short: "The limits tighten a little each week until they reach the target.",
    source: "SETUP.md:2292-2295,2326-2329",
  },
  // Trading words
  {
    slug: "csp",
    label: "Cash-secured put",
    aka: "CSP",
    short: "You are paid now to agree to buy 100 shares per contract at a set price, with that cash set aside.",
    source: "web/features/home/proposal.ts:66-69",
  },
  {
    slug: "cc",
    label: "Covered call",
    aka: "CC",
    short: "You are paid now to agree to sell 100 shares you own at a set price.",
    source: "web/features/home/proposal.ts:59-64; web/lib/strategy.ts:14-19",
  },
  {
    slug: "credit-spread",
    label: "Credit spread",
    short:
      "A separate system sells one same-day SPY option and buys another, the bought one capping the loss. Practice account only.",
    source: "config/examples/spreads.yaml:8; CLAUDE.md, the spreads fence",
  },
  {
    slug: "assignment-likely",
    label: "Assignment likely",
    short:
      "A sold option deep in the money and close to expiry, so you may be made to buy (a put) or sell (a call) the shares.",
    source: "src/common/assignment_risk.py:30-51",
  },
  {
    slug: "moneyness",
    label: "In, at or out of the money",
    short:
      "In the money: the stock is past your strike (below it for a put, above it for a call). At the money: very close to it. Out: the other side.",
    source: "src/api/routers/portfolio.py:69,163-178",
  },
  {
    slug: "roll-alert",
    label: "Roll alert",
    short:
      "The system's monitor flagged this option. Open it to see why and whether to roll it, meaning swap it for a later or different contract.",
    source: "src/monitor/triggers.py:284-330; web/features/home/PositionRowItem.tsx:40",
  },
  {
    slug: "open-pnl",
    label: "Open P&L",
    short: "The gain or loss on this position at the current price, from IBKR. Not banked until you close it.",
    source: "web/features/home/positions.ts:114; src/ibkr/portfolio.py:284",
  },
  {
    slug: "net-delta",
    label: "Net delta exposure",
    short: "Roughly how much your holdings move with stock prices: +120 means about like owning 120 shares.",
    source: "src/api/routers/portfolio.py:256-258",
  },
  {
    slug: "campaign",
    label: "Campaign",
    aka: "the wheel on a name",
    short: "One stock's whole wheel: the first put, any shares assigned, the calls sold on them, until it ends.",
    source: "src/storage/campaigns.py:1-8; web/features/search/pages.ts:15",
  },
  {
    slug: "adjusted-cost",
    label: "Adjusted cost",
    short: "Your average share cost, less the option premium collected on this name before the assignment, spread over the shares you hold.",
    source: "src/storage/campaigns.py:502-512",
  },
  {
    slug: "iv-rank",
    label: "IV rank",
    short:
      "Where this stock's implied volatility sits between its lowest (0) and highest (100) of the past year. High means its options pay sellers more.",
    source: "src/analytics/iv.py:30-108",
  },
  {
    slug: "assessed-stages",
    label: "Where a contract dropped out",
    aka: "Filtered, Gate rejected, Below score floor, Lost dedupe, Capped out, Passed",
    short:
      "Strategy screens, a safety rule, the minimum score, a better strike for the same stock and strategy, the cap on new trades, or passed and surfaced for you.",
    source: "src/common/schemas.py:1098-1112; web/components/options/StageBadge.tsx:5-12",
  },
  // Account figures and the bot
  {
    slug: "put-cash",
    label: "Cash set aside for puts",
    aka: "Buying power used",
    short:
      "Cash set aside for your short puts, as a share of the buying power shown (IBKR's available funds). It is not IBKR's own margin-used figure.",
    source: "src/api/routers/portfolio.py:251-263; src/ibkr/portfolio.py:343-352",
  },
  {
    slug: "maintenance-margin",
    label: "Maintenance margin",
    short: "The minimum equity IBKR requires you to keep. IBKR's own figure.",
    source: "IBKR's MaintMarginReq, passed through (src/ibkr/portfolio.py:351)",
  },
  {
    slug: "excess-liquidity",
    label: "Excess liquidity",
    short: "How far your equity is above that minimum, as IBKR works it out. The system reads it from IBKR and does not calculate it.",
    source: "IBKR's ExcessLiquidity tag, passed through (src/ibkr/portfolio.py:352)",
  },
  {
    slug: "autonomy",
    label: "Autonomy",
    aka: "Observe, Manual, Whitelist, Full",
    short:
      "How much it may open without a tap. Observe: nothing. Manual: only on your tap. Whitelist: listed names. Full: anything passing every check. Closing has its own switch.",
    source: "src/common/schemas.py:95-106",
  },
  {
    slug: "paper",
    label: "Paper",
    short: "Practice trading with pretend money. Live is real money.",
    source: "web/components/shell/BotCard.tsx",
  },
  {
    slug: "halted",
    label: "Wheel halted",
    short: "No new cash-secured put or covered call orders are sent until you resume. Credit spreads have their own halt.",
    source: "web/components/shell/HaltedBanner.tsx",
  },
  {
    slug: "not-draining",
    label: "Requests not picked up",
    aka: "The trading service is not draining commands",
    short: "The trading service checks for your taps on a timer. When it has not lately, a tap waits in the queue until it is back.",
    source: "src/api/routers/options.py:1296-1304; web/components/shell/DrainWarning.tsx",
  },
  // The value book's price words
  {
    slug: "margin-of-safety",
    label: "Margin of safety",
    short: "Fair value less the price, as a share of fair value. The bigger it is, the further the price sits below what the book thinks the company is worth.",
    source: "src/value/scorecard.py:231-232; src/value/effective.py:88",
  },
  {
    slug: "entry-ceiling",
    label: "Entry ceiling",
    short: "The highest price the book will pay: fair value less the margin of safety its rules require for that list.",
    source: "src/value/scorecard.py:233; src/value/effective.py:87",
  },
  {
    slug: "half-sale",
    label: "Half sale",
    short: "The book plans to sell a set share of a held name at the first close at or above fair value. The console draws it at fair value.",
    source: "src/value/exits.py:322-329; src/api/routers/value.py:137",
  },
];

const BY_SLUG = new Map(GLOSSARY.map((e) => [e.slug, e]));

/** The entry for a slug, or undefined (glossary.test.ts fails any Term whose slug has none). */
export function glossaryEntry(slug: string): GlossaryEntry | undefined {
  return BY_SLUG.get(slug);
}

/** The anchor of a term on How it works. */
export function glossaryHref(slug: string): string {
  return `/explain#term-${slug}`;
}
