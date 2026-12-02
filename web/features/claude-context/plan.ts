import { shortDay } from "./format";
import type { PlanItem } from "./types";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "Wed, Dec 2" for a "YYYY-MM-DD" plan day, read as written so it never shifts with the viewer's zone. */
export function weekdayDay(isoDate: string): string {
  const t = Date.parse(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(t)) return "date n/a";
  return `${WEEKDAYS[new Date(t).getUTCDay()]}, ${shortDay(isoDate)}`;
}

/** Why a day has no plan, in a phrase that reads after "no plan," and, capitalised, on its own. */
const CAUSE: Record<string, string> = {
  no_plan: "no brief was run",
  budget: "the day's call budget was spent",
  oversize: "the reply was too long",
  parse: "the reply could not be read",
  late: "an amendment came too late",
  disabled: "the Mastermind was off",
  no_trigger: "nothing called for an amendment",
};

export function causePhrase(cause: string | null | undefined): string {
  if (!cause) return "no reason was recorded";
  return CAUSE[cause] ?? cause.replace(/_/g, " ");
}

const lots = (n: number) => `${n} new ${n === 1 ? "lot" : "lots"}`;

/** What a stance means to the system today (R-B2): a cap on new cash-secured puts, or nothing. */
export function stanceWords(item: Pick<PlanItem, "stance" | "max_new_lots">): string {
  switch (item.stance) {
    case "no_adds":
      return "No new puts";
    case "reduce":
      return "No new puts, and a wish to hold less";
    case "hold":
      return `Hold: up to ${lots(item.max_new_lots)}`;
    case "add":
      return "Add: recorded, no effect";
    default:
      return "Stance n/a";
  }
}

export function untilWords(item: Pick<PlanItem, "until" | "until_event">): string {
  if (item.until) return `Until ${shortDay(item.until)}`;
  return item.until_event ? "Until a scheduled event" : "Until the day ends";
}

export function level(x: number): string {
  return x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** A latency as seconds: "91 s", "4.2 s"; null when it was not measured. */
export function seconds(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms < 0) return null;
  const s = ms / 1000;
  return `${s >= 10 ? Math.round(s) : Number(s.toFixed(1))} s`;
}

export function usd(x: number | null | undefined): string | null {
  return x === null || x === undefined || !Number.isFinite(x) || x < 0 ? null : `$${x.toFixed(2)}`;
}

const UNREAD: Record<string, string> = { premarket: "pre-market prices", news: "news" };
export const unreadWord = (k: string) => UNREAD[k] ?? k.replace(/_/g, " ");
