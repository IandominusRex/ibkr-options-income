import { VIEW_LABEL as ACTIVITY_VIEW } from "@/features/activity/views";
import { VIEW_LABEL as PORTFOLIO_VIEW } from "@/features/portfolio/views";
import { VIEW_LABEL as TRADES_VIEW } from "@/features/trades/views";
import { decodeSegment } from "@/lib/segment";

/**
 * Where a console address is, in words. The trail (lib/trail.ts) stores `{ href, label }` entries and
 * this module is the one place that names a route, checks that an address is one of the console's
 * own, and says where Back goes when there is no trail (web/DESIGN.md Navigation; spec 2026-12-09
 * sections 6.1 and 6.2). A contract's label comes from its address alone, so it needs no data.
 */
export type Crumb = { href: string; label: string };

export const HREF_MAX = 200;

const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", timeZone: "UTC" });
const LISTS: Record<string, string> = { deep_value: "Deep value", quality_growth: "Quality growth" };

/** "2026-12-08" as "Tue 8 Dec"; null for anything that is not a calendar day. */
export function dayWords(iso: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return null;
  const t = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  if (t.getUTCDate() !== Number(m[3]) || t.getUTCMonth() !== Number(m[2]) - 1) return null;
  return DAY.format(t);
}

function monthWords(ym: string): string | null {
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  if (!m || Number(m[2]) < 1 || Number(m[2]) > 12) return null;
  return MONTH.format(new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1)));
}

const sym = (raw: string) => decodeSegment(raw).toUpperCase();

/** A position slug ("2026-12-18_P42", "shares", "spread-7") in words, with its underlying. */
export function positionWords(underlying: string, slug: string): string {
  if (slug === "shares") return `${underlying} shares`;
  if (/^spread-\d+$/.test(slug)) return `${underlying} spread`;
  const m = /^\d{4}-\d{2}-\d{2}_([CP])(\d+(?:\.\d+)?)$/.exec(slug);
  if (!m) return `${underlying} position`;
  return `${underlying} $${m[2]} ${m[1] === "P" ? "put" : "call"}`;
}

type Route = {
  pattern: RegExp;
  label: (m: RegExpExecArray, q: URLSearchParams) => string;
  /** Where Back goes with an empty trail; null for a top-level destination. */
  fallback: Crumb | null;
};

const HOME: Crumb = { href: "/", label: "Home" };
const TRADES: Crumb = { href: "/trades", label: "Trades" };
const PORTFOLIO: Crumb = { href: "/portfolio", label: "Portfolio" };
const RESEARCH: Crumb = { href: "/research", label: "Research" };
const NEWS: Crumb = { href: "/news", label: "News" };
const MORE: Crumb = { href: "/more", label: "More" };
const LEDGER: Crumb = { href: "/activity?view=ledger", label: "Activity, Ledger" };

function tradesLabel(q: URLSearchParams): string {
  const view = q.get("view") ?? "";
  const day = q.get("day");
  const words = day ? dayWords(day) : null;
  if (words && (view === "history" || view === "spreads" || view === "")) return `Trades, ${words}`;
  const name = (TRADES_VIEW as Record<string, string>)[view];
  return name ? `Trades, ${name}` : "Trades";
}

function portfolioLabel(q: URLSearchParams): string {
  const view = q.get("view") ?? "";
  const symbol = q.get("symbol");
  const search = q.get("q");
  if (view === "campaigns" && symbol) return `${symbol.toUpperCase()} wheel`;
  if ((view === "" || view === "positions") && search) return `Portfolio, ${search.toUpperCase()}`;
  const name = (PORTFOLIO_VIEW as Record<string, string>)[view];
  return name ? `Portfolio, ${name}` : "Portfolio";
}

function activityLabel(q: URLSearchParams): string {
  const view = q.get("view") ?? "";
  const month = q.get("month");
  const words = month ? monthWords(month) : null;
  if (words && (view === "" || view === "pay")) return `Activity, Pay, ${words}`;
  const name = (ACTIVITY_VIEW as Record<string, string>)[view];
  return name ? `Activity, ${name}` : "Activity";
}

// Order matters: the first pattern that matches the path names it.
const ROUTES: Route[] = [
  { pattern: /^\/$/, label: () => "Home", fallback: null },
  { pattern: /^\/trades$/, label: (_, q) => tradesLabel(q), fallback: null },
  { pattern: /^\/trades\/manual$/, label: () => "Manual order", fallback: TRADES },
  { pattern: /^\/trades\/(\d+)$/, label: () => "Proposal", fallback: TRADES },
  { pattern: /^\/portfolio$/, label: (_, q) => portfolioLabel(q), fallback: null },
  { pattern: /^\/positions\/([^/]+)\/([^/]+)$/, label: (m) => positionWords(sym(m[1]), decodeSegment(m[2])), fallback: PORTFOLIO },
  { pattern: /^\/activity$/, label: (_, q) => activityLabel(q), fallback: null },
  { pattern: /^\/ledger\/ticker\/([^/]+)$/, label: (m) => `${sym(m[1])} in the ledger`, fallback: LEDGER },
  { pattern: /^\/ledger\/trades$/, label: () => "Ledger trades", fallback: LEDGER },
  { pattern: /^\/ledger\/import$/, label: () => "Import a statement", fallback: LEDGER },
  {
    pattern: /^\/research$/,
    label: (_, q) => (LISTS[q.get("list") ?? ""] ? `Research, ${LISTS[q.get("list") ?? ""]}` : "Research"),
    fallback: null,
  },
  { pattern: /^\/research\/universe$/, label: () => "Universe", fallback: RESEARCH },
  { pattern: /^\/research\/candidates$/, label: () => "Weekly candidates", fallback: RESEARCH },
  { pattern: /^\/stock\/([^/]+)$/, label: (m) => sym(m[1]), fallback: RESEARCH },
  { pattern: /^\/news$/, label: () => "News", fallback: null },
  { pattern: /^\/news\/([^/]+)$/, label: (m) => `${sym(m[1])} news`, fallback: NEWS },
  { pattern: /^\/more$/, label: () => "More", fallback: null },
  { pattern: /^\/more\/claude$/, label: () => "What Claude knows", fallback: MORE },
  { pattern: /^\/explain$/, label: () => "How it works", fallback: MORE },
];

function split(href: string): { path: string; query: URLSearchParams } {
  const noHash = href.split("#")[0];
  const at = noHash.indexOf("?");
  return at < 0
    ? { path: noHash, query: new URLSearchParams() }
    : { path: noHash.slice(0, at), query: new URLSearchParams(noHash.slice(at + 1)) };
}

function routeOf(path: string): { route: Route; m: RegExpExecArray } | null {
  for (const route of ROUTES) {
    const m = route.pattern.exec(path);
    if (m) return { route, m };
  }
  return null;
}

/** The path part of an address, without its query or fragment. */
export function pathOf(href: string): string {
  return split(href).path;
}

/**
 * True only for one of the console's own addresses: a string of at most 200 characters that starts
 * with a single "/", holds no scheme, backslash, space or control character, and whose path is a
 * known route. Anything read back from storage passes through this before it can become a link.
 */
export function isSafeHref(href: unknown): href is string {
  if (typeof href !== "string" || href.length === 0 || href.length > HREF_MAX) return false;
  if (!href.startsWith("/") || href.startsWith("//")) return false;
  if (/[\\\s\u0000-\u001f\u007f]/.test(href)) return false;
  const { path } = split(href);
  if (path.includes(":")) return false;
  return routeOf(path) !== null;
}

/** The words for an address, or null when it is not a console address. */
export function labelFor(href: string): string | null {
  if (!isSafeHref(href)) return null;
  const { path, query } = split(href);
  const found = routeOf(path);
  return found ? found.route.label(found.m, query) : null;
}

/** Where Back goes from `pathname` when the trail holds nothing before it (spec 6.1). */
export function fallbackFor(pathname: string): Crumb | null {
  return routeOf(pathname)?.route.fallback ?? null;
}

/**
 * A top-level destination for this screen size: Home, Trades, Portfolio, Activity and More always;
 * Research and News only from 768px up, where the rail holds them (a phone reaches them through More).
 */
export function isRoot(pathname: string, wide: boolean): boolean {
  if (["/", "/trades", "/portfolio", "/activity", "/more"].includes(pathname)) return true;
  return wide && (pathname === "/research" || pathname === "/news");
}

/** One address in a fixed form: the query sorted, the fragment dropped, so equal places compare equal. */
export function normalise(href: string): string {
  const { path, query } = split(href);
  const entries = [...query.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const qs = new URLSearchParams(entries).toString();
  return qs ? `${path}?${qs}` : path;
}
