import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { UNKNOWN } from "@/lib/format";

/** GET /scoreboard (Run 2 foundations Task 14): the R6 scoreboard and the protection statuses. */
export type Scoreboard = components["schemas"]["ScoreboardOut"];
export type Protection = components["schemas"]["ProtectionStatusOut"];

const MINUS = "−";

export function useScoreboard() {
  return useQuery({
    queryKey: ["scoreboard"],
    queryFn: () => apiFetch<Scoreboard>("/scoreboard"),
    refetchInterval: 300_000,
  });
}

/** "+1.2%" / "−2.0%"; the hatched-word n/a for an unknown. */
export function signedPct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return UNKNOWN;
  const r = Math.round(v * 10) / 10;
  return r < 0 ? `${MINUS}${Math.abs(r).toFixed(1)}%` : `+${r.toFixed(1)}%`;
}

/** "+0.4 pts" / "−2.8 pts". */
export function signedPts(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return UNKNOWN;
  const r = Math.round(v * 10) / 10;
  return r < 0 ? `${MINUS}${Math.abs(r).toFixed(1)} pts` : `+${r.toFixed(1)} pts`;
}

/** "0.6%" for a drawdown (positive points from the series' own high). */
export function plainPct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return UNKNOWN;
  return `${v.toFixed(1)}%`;
}

const DAY = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

/** "Nov 12" from a `YYYY-MM-DD` day, read as written so no day shifts with the viewer's zone. */
export function shortDay(day: string | null | undefined): string | null {
  if (!day) return null;
  const d = new Date(`${day}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? null : DAY.format(d);
}

/** The market legs in the order the card lists them, with the words it shows. */
export const LEGS: { key: "up" | "calm" | "down"; label: string }[] = [
  { key: "up", label: "After the mix rose" },
  { key: "calm", label: "When it was flat" },
  { key: "down", label: "After the mix fell" },
];

const LONG_DAY = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

/** "Nov 18, 2026" from a `YYYY-MM-DD` day, read as written; null when there is none. */
export function longDay(day: string | null | undefined): string | null {
  if (!day) return null;
  const d = new Date(`${day}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? null : LONG_DAY.format(d);
}

/** "ahead by 0.4 pts" / "behind by 0.6 pts" / "level with the mix"; null for an unknown. */
export function excessWords(v: number | null | undefined): string | null {
  if (v === null || v === undefined || Number.isNaN(v)) return null;
  const r = Math.round(v * 10) / 10;
  if (r === 0) return "level with the mix";
  return `${r > 0 ? "ahead by" : "behind by"} ${Math.abs(r).toFixed(1)} pts`;
}

/** What the beta means in a sentence; a null beta is "not enough sessions", never a number. */
export function betaSentence(m: Scoreboard["mandate"]): string {
  if (m.beta === null || m.beta === undefined) return "Not enough sessions yet";
  const window = m.beta_window ? ` (last ${m.beta_window} sessions)` : "";
  return `Moves about ${m.beta.toFixed(2)}% when the 50/50 mix moves 1%${window}`;
}

/** The mandate's state as the words the card shows. */
export function mandateWords(m: Scoreboard["mandate"]): string {
  if (m.state === "unmeasured") return "Not measured yet";
  if (m.state === "breach") {
    return m.leg === "drawdown"
      ? "Over the limit: has fallen further than the market"
      : "Over the limit: swings more than the market";
  }
  return "Within limits";
}

export type ProtectionGroup = "limit" | "extra";

/**
 * What each switch is called in the console and which glossary entry explains it: the names are the
 * ones `src/storage/envelope_switches.py::protection_statuses` prints. `acted` and `never` are the
 * last line's two forms. A name not listed here renders raw with a note, so a new switch cannot
 * ship unexplained without a test noticing.
 */
export const PROTECTION_WORDS: Record<
  string,
  { label: string; slug: string; group: ProtectionGroup; acted: string; never: string }
> = {
  "envelope enforce": { label: "Market-fall limit", slug: "risk-limits", group: "limit", acted: "Last acted", never: "Has not acted yet" },
  "slow breaker": { label: "Slow loss brake", slug: "slow-loss-brake", group: "limit", acted: "Last acted", never: "Has not acted yet" },
  "stacking rule": { label: "Stacking limit", slug: "stacking-limit", group: "limit", acted: "Last acted", never: "Has not acted yet" },
  "group cap": { label: "Tech cap", slug: "tech-cap", group: "limit", acted: "Last acted", never: "Has not acted yet" },
  "repair proposals": {
    label: "Risk-reduction suggestions (always active, tap only)",
    slug: "repair-suggestions",
    group: "limit",
    acted: "Last suggested",
    never: "Has not suggested yet",
  },
  "hedge bridge": {
    label: "Index put insurance, practice account only",
    slug: "index-put-insurance",
    group: "limit",
    acted: "Last acted",
    never: "Has not acted yet",
  },
  "leveraged sleeve": {
    label: "Puts on 3x funds (TQQQ, SOXL)",
    slug: "leveraged-fund-puts",
    group: "extra",
    // its gate reasons are refusals, on or off: while off it refuses every one of these puts
    acted: "Last refused a put",
    never: "Has not refused a put yet",
  },
  LES: {
    label: "Leveraged entry signal",
    slug: "leveraged-entry-signal",
    group: "extra",
    acted: "Last signal recorded",
    never: "No signal recorded yet",
  },
};

/** The switch's state as a word. The slow brake's share is read from its own value, `on (12%)`. */
export function protectionState(p: Protection): string {
  const value = p.value.trim();
  const brake = /^on \((\d+(?:\.\d+)?)%\)$/.exec(value);
  if (p.name === "slow breaker" && brake) return `Active at ${brake[1]}% below its recent high`;
  if (value === "on") return "Active";
  if (value === "record") return "Recording only";
  if (value === "off") return "Off";
  return value;
}
