import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { UNKNOWN } from "@/lib/format";

/** GET /discretionary/intents/{id} and /discretionary/budget (Run 2 foundations Task 23): read-only. */
export type Intent = components["schemas"]["DiscretionaryIntent"];
export type IntentNumbers = components["schemas"]["IntentNumbers"];
export type Budget = components["schemas"]["DiscretionaryBudget"];

/** A reason typed over the budget is at least this long (R-E2; the drain and the Telegram command agree). */
export const MIN_REASON = 10;

export function useBudget() {
  return useQuery({
    queryKey: ["discretionary", "budget"],
    queryFn: () => apiFetch<Budget>("/discretionary/budget"),
    refetchInterval: 60_000,
  });
}

/** The intent, polled every 2 seconds while it is pending or sent, then left alone. */
export function useIntent(id: number | null) {
  return useQuery({
    queryKey: ["discretionary", "intent", id],
    queryFn: () => apiFetch<Intent>(`/discretionary/intents/${id}`),
    enabled: id !== null,
    refetchInterval: (query) => {
      const s = (query.state.data as Intent | undefined)?.status;
      return s === undefined || s === "pending" || s === "sent" ? 2_000 : false;
    },
  });
}

function trim(v: number, digits: number): string {
  const r = Math.round(v * 10 ** digits) / 10 ** digits;
  return (r === 0 ? 0 : r).toFixed(digits);
}

/** "6.0% → 7.2%"; the n/a word when either side is unknown. */
export function pctPair(before: number | null | undefined, after: number | null | undefined): string {
  if (before == null || after == null) return UNKNOWN;
  return `${trim(before, 1)}% → ${trim(after, 1)}%`;
}

/** "0.90 → 0.98" (U_ew is a ratio of net liquidation). */
export function ratioPair(before: number | null | undefined, after: number | null | undefined): string {
  if (before == null || after == null) return UNKNOWN;
  return `${trim(before, 2)} → ${trim(after, 2)}`;
}

/** "4.0 → 2.8" points of budget left. */
export function pointsPair(before: number | null | undefined, after: number | null | undefined): string {
  if (before == null || after == null) return UNKNOWN;
  return `${trim(before, 1)} → ${trim(after, 1)}`;
}

/** "limit 25.0%" / "no limit": how a figure sits against its limit. */
export function limitWords(limit: number | null | undefined, kind: "pct" | "ratio" = "pct"): string {
  if (limit == null) return "no limit";
  return kind === "pct" ? `limit ${trim(limit, 1)}%` : `limit ${trim(limit, 2)}`;
}

/** The sentence R-E1 asks the card to carry, from the budget and the second target (5 and 10 today). */
export function budgetSentence(budget: number, target2: number): string {
  const room = target2 - budget;
  return `At the ${trim(target2, 0)}% second target the budget stays ${trim(budget, 0)} points, so the system's own room shrinks to ${trim(room, 0)}.`;
}

const REASON_WORDS: Record<string, string> = {
  shock_budget: "would push the loss at SPY -10% (S10) over today's limit",
  gross_budget: "would push exposure-weighted gross (U_ew) over today's limit",
  t20_budget: "would push the loss in a 20% tech drop (T20) over today's limit",
  s20_budget: "would push the loss at SPY -20% (S20) over its limit",
  envelope_unmeasured: "the risk envelope could not be measured, so nothing is sent",
  discretionary_over_budget: "over the discretionary budget: a typed reason sends it",
  discretionary_unmeasured: "the budget could not be measured",
  stock_sell_not_wheel_shares: "more shares than the wheel owns (never a value or LES share)",
  stock_sell_uncovers_call: "would leave a short call uncovered",
  stock_book_unknown: "the name's share book could not be read",
  stock_no_quote: "no fresh two-sided quote",
  halted: "execution is halted (the kill switch), so no shares are bought",
  no_shares: "the share count must be at least 1",
  reserved_for_spreads_book: "this underlying belongs to the spreads book",
};

export function reasonWords(code: string): string {
  return REASON_WORDS[code] ?? code.replace(/_/g, " ");
}

const FAILURE_WORDS: Record<string, string> = {
  intent_unknown: "That order is not on record. Start again.",
  intent_expired: "That order expired after ten minutes and nothing was sent. Start again.",
  intent_not_pending: "That order was already decided, so nothing more was sent.",
  reason_required: `A reason of at least ${MIN_REASON} characters is needed over the budget.`,
  broker_unavailable: "The broker is not connected, so nothing was sent.",
};

/** A failed command's `result.reason` in words. */
export function failureWords(reason: unknown): string {
  return typeof reason === "string" && FAILURE_WORDS[reason] ? FAILURE_WORDS[reason] : "The order could not be sent.";
}
