/**
 * SYNTHETIC fixtures for the Weekly candidates tests. Nothing here is a real report, a real name's
 * figures or a real person: the page is built against these until the first populated run exists
 * (the plan's Task 37, step 4).
 */
import type { Candidate, CandidateRun, Candidates } from "./types";

type Facts = Candidate["facts"];

/** A name the scan measured nothing for: every figure unknown. */
export function facts(over: Partial<Facts> = {}): Facts {
  return {
    sector: null, industry: null, category: null, price: null, market_cap: null, dollar_volume: null,
    realized_vol_pct: null, max_daily_move_pct: null, below_high_pct: null, next_earnings: null,
    days_to_earnings: null, has_options: null, expiry: null, dte: null, put_strike: null, put_delta: null,
    iv_pct: null, iv_rv: null, spread_pct: null, open_interest: null, option_volume: null,
    collateral_usd: null, collateral_pct: null, risk_units_pct: null, notes: [],
    ...over,
  };
}

export function candidate(symbol: string, over: Partial<Candidate> = {}): Candidate {
  return {
    symbol,
    name: `${symbol} Corp (synthetic)`,
    is_etf: false,
    group: "consider",
    why: {
      from_screen: false,
      put_people: 3,
      call_people: 1,
      wheel_people: 0,
      selling_people: 3,
      people: 4,
      pasted_pages: 0,
      pasted_kinds: [],
      added_by_you: false,
      sources: ["reddit:thetagang", "bluesky"],
      new_this_week: true,
    },
    python: { verdict: "ADD", reasons: ["passes every check"], notes: [] },
    claude: { verdict: "ADD", reason: "A steady business with liquid options." },
    facts: facts({
      price: 52.5,
      put_strike: 50,
      put_delta: -0.2,
      expiry: "2026-12-18",
      iv_pct: 41,
      iv_rv: 1.3,
      spread_pct: 1.2,
      open_interest: 1500,
      collateral_usd: 5000,
      collateral_pct: 9,
      days_to_earnings: 12,
    }),
    lists_at_run: [],
    lists_now: [],
    suggested_lists: ["watchlist", "would_own"],
    suggested_sector: "tech",
    sector_tag_now: "tech",
    addable: { watchlist: true, would_own: true, reason_not: null },
    reserved: false,
    leveraged: false,
    option_income_fund: false,
    known_to_research: true,
    ...over,
  };
}

export function run(over: Partial<CandidateRun> = {}): CandidateRun {
  return {
    day: "2026-12-11",
    generated_at: "2026-12-11T17:30:00Z",
    since: "2026-12-04T17:30:00Z",
    market_open: true,
    account_known: true,
    claude_status: "views for 2 of 2 names",
    notes: [],
    sources: [
      { name: "Reddit", status: "ok", note: "", posts: 40 },
      { name: "Bluesky", status: "ok", note: "", posts: 12 },
      { name: "EliteTrader", status: "skipped", note: "no feed", posts: 0 },
    ],
    screen: { pool: 412, passed: 180, checked: 60, dropped: { price: 31 }, unread: 0 },
    below_bar: [{ symbol: "ZZZ", people: 1, mentions: 1, sources: ["bluesky"] }],
    tickers: [candidate("NVDA"), candidate("AMD", { group: "watch" })],
    universe: [],
    ...over,
  };
}

export function response(over: Partial<Candidates> = {}): Candidates {
  return {
    as_of: "2026-12-14T15:00:00Z",
    enabled: true,
    schedule: { run_day: "friday", run_time_et: "12:30", next_due_et: "2026-12-18T12:30:00-05:00" },
    state: "ok",
    stale: false,
    run_missed: false,
    age_days: 3,
    unreadable_newer: [],
    run: run(),
    ...over,
  };
}
