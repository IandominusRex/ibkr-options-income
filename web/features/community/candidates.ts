import { dayWords } from "@/lib/where";
import type { Candidate, CandidateRun, Candidates, Verdict } from "./types";

/**
 * The words and sums of the Weekly candidates page, kept apart from the markup so each sentence is
 * pinned by a test. Every figure comes from the payload; `addable` is worked out by the API, so
 * nothing here decides whether a name may be added.
 */

const plural = (n: number, one: string, many: string = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export function agoWords(days: number): string {
  if (days <= 0) return "today";
  return `${plural(days, "day")} ago`;
}

/** "Ran Fri 11 Dec, 3 days ago. 7 of 9 sources read. Market screen checked 60 of 412." */
export function statusLine(data: Candidates): string | null {
  const run = data.run;
  if (!run) return null;
  const day = dayWords(run.day) ?? run.day;
  const ago = data.age_days === null || data.age_days === undefined ? "" : `, ${agoWords(data.age_days)}`;
  const read = run.sources.filter((s) => s.status === "ok" || s.status === "partial").length;
  const parts = [`Ran ${day}${ago}.`, `${read} of ${plural(run.sources.length, "source")} read.`];
  if (run.screen) parts.push(`Market screen checked ${run.screen.checked} of ${run.screen.pool}.`);
  return parts.join(" ");
}

/** "Why it surfaced": every reason that applies, in a fixed order, and never one that does not. */
export function whySentence(why: Candidate["why"]): string {
  const across = plural(why.sources.length, "source");
  const people = (n: number) => plural(n, "person", "people");
  const parts: string[] = [];
  if (why.put_people > 0) parts.push(`${people(why.put_people)} said they sold puts on it, across ${across}.`);
  else if (why.call_people > 0) parts.push(`${people(why.call_people)} said they sold covered calls on it, across ${across}.`);
  else if (why.wheel_people > 0) parts.push(`${people(why.wheel_people)} said they run the wheel on it, across ${across}.`);
  else if (why.people > 0) parts.push(`${people(why.people)} mentioned it, across ${across}.`);
  if (why.from_screen) parts.push("On the market screen.");
  if (why.pasted_pages > 0) parts.push(`On ${plural(why.pasted_pages, "page")} you saved.`);
  if (why.added_by_you) parts.push("You asked for it.");
  return parts.length > 0 ? parts.join(" ") : "No reason was recorded for this name.";
}

export type ChipKey = "consider" | "differ" | "watch" | "notfit" | "mine" | "few" | "other";

export const CHIPS: { key: ChipKey; label: string }[] = [
  { key: "consider", label: "Worth considering" },
  { key: "differ", label: "Code and Claude disagree" },
  { key: "watch", label: "Watch" },
  { key: "notfit", label: "Not a fit" },
  { key: "mine", label: "Already yours" },
  { key: "few", label: "Too few people" },
  { key: "other", label: "Other" },
];

export const CHIP_KEYS = CHIPS.map((c) => c.key) as readonly ChipKey[];

/** A report group's chip: Skip and Too risky are both "Not a fit"; a run file with no group is "Other". */
export function chipOf(group: Candidate["group"] | undefined): ChipKey {
  switch (group) {
    case "consider":
    case "differ":
    case "watch":
    case "mine":
      return group;
    case "skip":
    case "too_risky":
      return "notfit";
    default:
      return "other";
  }
}

export function chipCounts(run: CandidateRun): Record<ChipKey, number> {
  const counts: Record<ChipKey, number> = { consider: 0, differ: 0, watch: 0, notfit: 0, mine: 0, few: run.below_bar.length, other: 0 };
  for (const t of run.tickers) counts[chipOf(t.group)] += 1;
  return counts;
}

/** Python's verdict in plain words; for a name already on a list, Add reads as Keep (as the report does). */
export function verdictWord(verdict: Verdict, group: Candidate["group"] | undefined): string {
  if (verdict === "ADD") return group === "mine" ? "Keep" : "Worth considering";
  if (verdict === "WATCH") return "Watch";
  if (verdict === "SKIP") return "Skip";
  return "Too risky";
}

export function addSentence(reason: NonNullable<Candidate["addable"]["reason_not"]>): string {
  if (reason === "reserved") return "Reserved for the credit spreads book.";
  if (reason === "index") return "Index funds are managed in config/universe.yaml.";
  return "Not in the research list yet, so it cannot be added here. Add it in config/universe.yaml.";
}

export type AddList = "watchlist" | "would_own";

/** The list the "Add on Universe" link opens on: a suggested list that can be added, else any that can. */
export function addTarget(t: Candidate): { list: AddList; href: string } | null {
  const order: AddList[] = ["watchlist", "would_own"];
  const suggested = t.suggested_lists.filter((l): l is AddList => order.includes(l as AddList));
  const list = [...suggested, ...order].find((l) => t.addable[l]);
  if (!list) return null;
  return { list, href: `/research/universe?add=${encodeURIComponent(t.symbol)}&list=${list}` };
}

/** The sector limit skips a name with no tag, so say so whenever an add is offered for one. */
export function sectorWarning(t: Candidate): string | null {
  if (t.sector_tag_now || !addTarget(t)) return null;
  const hint = t.suggested_sector ? ` (suggested: ${t.suggested_sector})` : "";
  return `No sector tag yet. Set it in config/universe.yaml${hint} before adding this, or the sector limit will not count it.`;
}

export const LIST_WORDS: Record<string, string> = {
  indexes: "Indexes",
  watchlist: "Watchlist",
  would_own: "Would own",
  actively_wheeling: "Actively wheeling",
};

export type FigureLine = { label: string; value: string | null };

const usd = (n: number, digits = 2) =>
  `$${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;

/** The put the wheel would look at, one line per measurement; null is a measurement the scan could not take. */
export function figureLines(t: Candidate, accountKnown: boolean): FigureLine[] {
  const f = t.facts;
  const has = (v: number | null | undefined): v is number => v !== null && v !== undefined && !Number.isNaN(v);
  const expiry = f.expiry ? dayWords(f.expiry)?.replace(/^\w+ /, "") : null;
  let earnings: string | null = null;
  if (has(f.days_to_earnings)) {
    earnings = f.days_to_earnings <= 0 ? "today" : `in ${plural(f.days_to_earnings, "day")}`;
  }
  let share: string | null = null;
  if (accountKnown && has(f.collateral_pct)) share = f.collateral_pct < 1 ? "under 1%" : `${Math.round(f.collateral_pct)}%`;
  return [
    { label: "Price", value: has(f.price) ? usd(f.price) : null },
    { label: "Put strike", value: has(f.put_strike) ? `${usd(f.put_strike)}${expiry ? `, ${expiry}` : ""}` : null },
    { label: "Delta", value: has(f.put_delta) ? f.put_delta.toFixed(2) : null },
    { label: "Implied volatility", value: has(f.iv_pct) ? `${Math.round(f.iv_pct)}%` : null },
    { label: "Against realised", value: has(f.iv_rv) ? `${f.iv_rv.toFixed(2)}x` : null },
    { label: "Spread", value: has(f.spread_pct) ? `${f.spread_pct.toFixed(1)}%` : null },
    { label: "Open interest", value: has(f.open_interest) ? f.open_interest.toLocaleString("en-US") : null },
    { label: "Set aside", value: has(f.collateral_usd) ? usd(f.collateral_usd, 0) : null },
    { label: "Of the account", value: share },
    { label: "Earnings", value: earnings },
  ];
}

const PART = (parts: Intl.DateTimeFormatPart[], type: string) => parts.find((p) => p.type === type)?.value ?? "";

function zoneWords(date: Date, timeZone: string, withDay: boolean): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const time = `${PART(parts, "hour")}:${PART(parts, "minute")}`;
  const day = `${PART(parts, "weekday")} ${PART(parts, "day")} ${PART(parts, "month")}`;
  return withDay ? `${day} at ${time}` : `${PART(parts, "weekday")} ${time}`;
}

/** "Fri 11 Dec at 12:30 ET (Sat 01:30 Singapore)", or null for no time or one that does not parse. */
export function dueWords(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return `${zoneWords(date, "America/New_York", true)} ET (${zoneWords(date, "Asia/Singapore", false)} Singapore)`;
}

/** The report's own caveats ("How to read this"), in the page's words. */
export const HOW_TO_READ: string[] = [
  "A name being popular is not a reason to own it. Forum posts can be hype or pumping.",
  "The screen reads committed lists (the S&P 500 plus set funds and other large names), not every US stock. Passing it says a name can be traded, not that it is a good company.",
  "Your saved pages are counted as pages, not people. People are counted once each.",
  "Which tickers a post means is worked out by simple rules, so some will be missed or wrong.",
  "Market figures are free delayed data, not your broker's quotes.",
  "Claude saw only the figures and counts, never the posts. Its view of a company comes from its own training and may be out of date.",
  "Check the sector tag and the list before adding anything.",
];

export const SOURCE_WORDS = { ok: "Read", partial: "Partly read", skipped: "Skipped", failed: "Failed" } as const;

/** The gaps in a run that was written but not whole: each one its own line. */
export function partialLines(run: CandidateRun): string[] {
  const lines: string[] = [];
  const missed = run.sources.filter((s) => s.status === "skipped" || s.status === "failed");
  if (missed.length > 0) lines.push(`Not read this week: ${missed.map((s) => `${s.name} (${s.status})`).join(", ")}.`);
  if (!run.screen) lines.push("The market screen did not run.");
  if (!run.claude_status.startsWith("views for")) lines.push(`Claude: ${run.claude_status || "no status was recorded"}.`);
  if (!run.account_known) lines.push("The account size was not known, so each put's share of the account is n/a.");
  return lines;
}

/** Research's one-card summary (Task 36): the count worth considering and the day, or the state in words. */
export function summaryWords(data: Candidates | undefined, failed: boolean): string {
  if (!data) return failed ? "Could not be loaded right now." : "Loading.";
  if (data.state === "never_run") return data.enabled ? "No weekly check has finished yet." : "The weekly check is off.";
  if (data.state === "unreadable" || !data.run) return "The newest report could not be read.";
  const day = dayWords(data.run.day) ?? data.run.day;
  const worth = data.run.tickers.filter((t) => t.group === "consider").length;
  return `${worth} worth considering, ran ${day}`;
}
