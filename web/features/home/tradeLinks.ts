import { contractHref, tickerHref } from "@/components/nav/links";
import type { DayTrade } from "./types";

/**
 * Where an executed trade's card leads besides its proposal: the position page of the contract (a
 * put or call), of the spread (its id is in the key, `spread:<id>:<action>`), or the stock page's
 * value block (a value trade). Null when the card has nothing to lead to (never a guessed address).
 */
export function tradeLinks(trade: DayTrade): { proposal: number | null; position: string | null } {
  return { proposal: trade.approval_id, position: positionHref(trade) };
}

function positionHref(t: DayTrade): string | null {
  if (t.kind === "csp" || t.kind === "cc") {
    if (t.right === null || !t.expiry) return null;
    return contractHref(t.underlying, t.expiry, t.right, t.strike);
  }
  if (t.kind === "spread") {
    const parts = t.key.split(":");
    const id = parts.length === 3 && parts[0] === "spread" ? parts[1] : "";
    return id ? `/positions/${encodeURIComponent(t.underlying)}/spread-${id}` : null;
  }
  if (t.kind === "value") return tickerHref(t.underlying, "value");
  return null;
}
