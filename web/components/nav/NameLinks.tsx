"use client";

import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { CampaignsResponse, PositionsResponse } from "@/components/portfolio/types";
import type { ValueTicker } from "@/features/stock-value/types";
import { apiFetch } from "@/lib/api";
import { tickerHref } from "./links";

export type NamePage = "stock" | "positions" | "wheel" | "value" | "ledger" | "news";

type Pill = { key: NamePage | string; label: string; href: string };

const PILL =
  "inline-flex min-h-11 items-center rounded-full bg-sunk px-3.5 text-sm font-semibold text-content hover:bg-sunk-deep md:min-h-8";
const HERE = "inline-flex min-h-11 items-center px-1.5 text-sm font-semibold text-muted md:min-h-8";

/**
 * One row of pills to every other page about a name (spec 2026-12-09 section 6.9): Stock, Your
 * positions, The wheel, Value file, Ledger, News. A pill the name has no use for is hidden; one whose
 * read has not answered or failed is shown, because its destination is right either way (unknown is
 * never none). The page you are on is plain text marked current. The reads are the ones Home,
 * Portfolio and the stock page already make, under the same query keys; no new endpoint.
 */
export function NameLinks({
  symbol,
  current,
  extra = [],
}: {
  symbol: string;
  current?: NamePage;
  /** Pills for this page's own things, first in the row (a proposal's Position). */
  extra?: { label: string; href: string }[];
}) {
  const sym = symbol.toUpperCase();
  const enc = encodeURIComponent(sym);

  const positions = useQuery({
    queryKey: ["portfolio", "positions"],
    queryFn: () => apiFetch<PositionsResponse>("/portfolio/positions"),
    refetchInterval: 60_000,
  });
  const campaigns = useQuery({
    queryKey: ["portfolio", "campaigns", "", sym],
    queryFn: () => apiFetch<CampaignsResponse>(`/portfolio/campaigns?symbol=${enc}`),
    refetchInterval: 30_000,
  });
  const value = useQuery({
    queryKey: ["value", "ticker", sym],
    queryFn: () => apiFetch<ValueTicker>(`/value/${enc}`),
  });

  const held =
    !positions.data ||
    positions.data.source === "none" ||
    positions.data.groups.some((g) => g.underlying.toUpperCase() === sym);
  const wheel = !campaigns.data || campaigns.data.campaigns.length > 0;
  const filed = !value.data || !value.data.available || value.data.file != null;

  const pills: Pill[] = [
    ...extra.map((e) => ({ key: `extra:${e.label}`, ...e })),
    { key: "stock", label: "Stock", href: tickerHref(sym) },
    ...(held ? [{ key: "positions", label: "Your positions", href: `/portfolio?q=${enc}` }] : []),
    ...(wheel ? [{ key: "wheel", label: "The wheel", href: `/portfolio?view=campaigns&symbol=${enc}` }] : []),
    ...(filed ? [{ key: "value", label: "Value file", href: tickerHref(sym, "value") }] : []),
    { key: "ledger", label: "Ledger", href: tickerHref(sym, "ledger") },
    { key: "news", label: "News", href: tickerHref(sym, "news") },
  ];

  return (
    <nav aria-label={`${sym} pages`}>
      <ul className="flex flex-wrap items-center gap-2">
        {pills.map((p) => (
          <li key={p.key}>
            {p.key === current ? (
              <span aria-current="page" className={HERE}>
                {p.label}
              </span>
            ) : (
              <Link href={p.href} className={clsx(PILL)}>
                {p.label}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}
