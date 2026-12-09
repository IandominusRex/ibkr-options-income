import { type Crumb, isRoot, isSafeHref, normalise, pathOf } from "@/lib/where";

/** The sessionStorage key and the most entries the trail keeps (spec 2026-12-09 section 6.2). */
export const TRAIL_KEY = "trail";
export const TRAIL_MAX = 12;
const LABEL_MAX = 80;

/**
 * The trail after visiting `next`, by the four rules, in order:
 * 1. a top-level destination for this screen size starts the trail again;
 * 2. the same path as the top entry (a view, day or filter changed) replaces the top;
 * 3. an address already in the trail cuts the trail back to it (a Back, or a return);
 * 4. anything else is pushed. The oldest entries fall off past TRAIL_MAX.
 * Pure: the provider in components/nav/NavTrail.tsx owns the storage and the route.
 */
export function stepTrail(trail: readonly Crumb[], next: Crumb, wide: boolean): Crumb[] {
  const entry = { href: normalise(next.href), label: next.label };
  const path = pathOf(entry.href);
  if (isRoot(path, wide)) return [entry];
  const top = trail[trail.length - 1];
  if (top && pathOf(top.href) === path) return [...trail.slice(0, -1), entry];
  const at = trail.findIndex((c) => c.href === entry.href);
  if (at >= 0) return [...trail.slice(0, at), { ...trail[at], href: entry.href }];
  return [...trail, entry].slice(-TRAIL_MAX);
}

/**
 * True when `next` came from `prev` by rule 4: one new entry was appended after the old top (the old
 * top is now second from the top). A root restart, a same-path replace and a return that cuts the
 * trail are not pushes. Only a push leaves the browser's history one entry longer in step with the trail.
 */
export function isPushStep(prev: readonly Crumb[], next: readonly Crumb[]): boolean {
  const oldTop = prev[prev.length - 1];
  const under = next[next.length - 2];
  const top = next[next.length - 1];
  if (!oldTop || !under || !top) return false;
  if (under.href !== oldTop.href || top.href === oldTop.href) return false;
  return !prev.some((c) => c.href === top.href);
}

/** The trail with the top entry's words replaced, when the top is `pathname` (a page naming itself). */
export function refineTop(trail: readonly Crumb[], pathname: string, label: string): Crumb[] {
  const top = trail[trail.length - 1];
  if (!top || pathOf(top.href) !== pathname || top.label === label) return [...trail];
  return [...trail.slice(0, -1), { href: top.href, label: label.slice(0, LABEL_MAX) }];
}

/**
 * The trail read back from storage. Anything that is not a list of `{ href, label }` with a console
 * address (lib/where.ts isSafeHref) and a short label is dropped, so nothing outside the app can put
 * a destination in it; unreadable storage is an empty trail.
 */
export function readTrail(raw: string | null): Crumb[] {
  if (!raw) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  return parsed
    .filter(
      (c): c is Crumb =>
        typeof c === "object" &&
        c !== null &&
        isSafeHref((c as Crumb).href) &&
        typeof (c as Crumb).label === "string" &&
        (c as Crumb).label.length > 0 &&
        (c as Crumb).label.length <= LABEL_MAX,
    )
    .map((c) => ({ href: normalise(c.href), label: c.label }))
    .slice(-TRAIL_MAX);
}
