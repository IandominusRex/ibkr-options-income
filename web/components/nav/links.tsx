import clsx from "clsx";
import Link from "next/link";
import type { ReactNode } from "react";
import { optionSlug } from "@/features/home/positions";
import { dayWords } from "@/lib/where";

/**
 * The link pieces of spec 2026-12-09 section 6.8: wherever a name, a contract, a proposal or a day
 * that has a page is shown, it is one of these. Plain next/link; none sets state (the trail watches
 * the route). A row that is itself a link holds none of them (rule R1).
 */

/** An inline text link: always underlined, so it never looks like text until hover (6.5 item 5). */
export const TEXT_LINK = "font-semibold text-content underline decoration-1 underline-offset-2";
/** A 44px target on a phone, the text's own height from 768px. */
export const TARGET = "inline-flex min-h-11 items-center md:min-h-0";

export type TickerTarget = "stock" | "news" | "ledger" | "value";

const enc = (s: string) => encodeURIComponent(s.toUpperCase());

export function tickerHref(symbol: string, to: TickerTarget = "stock"): string {
  const s = enc(symbol);
  if (to === "news") return `/news/${s}`;
  if (to === "ledger") return `/ledger/ticker/${s}`;
  if (to === "value") return `/stock/${s}#value-block-${s}`;
  return `/stock/${s}`;
}

const NAMED: Partial<Record<TickerTarget, (s: string) => string>> = {
  news: (s) => `${s} news`,
  ledger: (s) => `${s} in the ledger`,
};

/** A symbol, linked to its stock page by default; another destination is named in its accessible name. */
export function TickerLink({
  symbol,
  to = "stock",
  className,
  children,
}: {
  symbol: string;
  to?: TickerTarget;
  className?: string;
  children?: ReactNode;
}) {
  const upper = symbol.toUpperCase();
  const name = NAMED[to]?.(upper);
  return (
    <Link href={tickerHref(upper, to)} aria-label={name} className={clsx(TEXT_LINK, TARGET, className)}>
      {children ?? upper}
    </Link>
  );
}

export function contractHref(underlying: string, expiry: string, right: string, strike: number): string {
  return `/positions/${encodeURIComponent(underlying)}/${optionSlug(expiry, right, strike)}`;
}

export function contractWords(underlying: string, right: string, strike: number): string {
  return `${underlying} $${strike} ${right === "P" ? "put" : "call"}`;
}

/** One option contract's position page (the address optionSlug builds). */
export function ContractLink({
  underlying,
  expiry,
  right,
  strike,
  className,
  children,
}: {
  underlying: string;
  expiry: string;
  right: "C" | "P";
  strike: number;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <Link href={contractHref(underlying, expiry, right, strike)} className={clsx(TEXT_LINK, TARGET, className)}>
      {children ?? contractWords(underlying, right, strike)}
    </Link>
  );
}

/** A proposal's page, worded "Proposal" (it was "Details"). `query` carries Trades' return view while it lasts. */
export function ProposalLink({
  approvalId,
  query,
  className,
  children,
}: {
  approvalId: number;
  query?: string;
  className?: string;
  children?: ReactNode;
}) {
  const href = query ? `/trades/${approvalId}?${query}` : `/trades/${approvalId}`;
  return (
    <Link href={href} className={clsx(TEXT_LINK, TARGET, className)}>
      {children ?? "Proposal"}
    </Link>
  );
}

export function dayHref(date: string): string {
  return `/trades?view=history&day=${date}`;
}

/** A day's trades on Trades, History. Text that is not a calendar day stays text. */
export function DayLink({ date, className, children }: { date: string; className?: string; children?: ReactNode }) {
  const words = dayWords(date);
  if (words === null) return <span className={className}>{children ?? date}</span>;
  return (
    <Link href={dayHref(date)} className={clsx(TEXT_LINK, TARGET, className)}>
      {children ?? words}
    </Link>
  );
}
