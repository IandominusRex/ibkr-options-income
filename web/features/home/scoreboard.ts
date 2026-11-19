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
  { key: "up", label: "Up markets" },
  { key: "calm", label: "Calm markets" },
  { key: "down", label: "Down markets" },
];

/** The beta sentence: a null beta is "not enough sessions", never a number. */
export function betaWords(m: Scoreboard["mandate"]): string {
  if (m.beta === null || m.beta === undefined) return "beta: not enough sessions";
  return `beta ${m.beta.toFixed(2)} over ${m.beta_window ?? 0} sessions`;
}
