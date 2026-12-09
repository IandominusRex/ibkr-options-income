"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { tickerHref, TEXT_LINK } from "@/components/nav/links";
import type { ApprovalListResponse, ApprovalSummary } from "@/components/options/types";
import type { PositionsResponse } from "@/components/portfolio/types";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import type { ValuePositionsResponse } from "@/components/value/types";
import { PositionRowItem } from "@/features/home/PositionRowItem";
import { proposalTitle } from "@/features/home/ProposalCard";
import { buildPositionRows, buildValueRows } from "@/features/home/positions";
import { decisionWords } from "@/features/home/proposal";
import type { ValueTicker } from "@/features/stock-value/types";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

const STATUS_WORD: Record<string, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Expired",
};

const todayNewYork = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date());

/** One proposal as a row that is itself the link (so it holds no other link, rule R1). */
function ProposalRow({ a }: { a: ApprovalSummary }) {
  const decision = decisionWords(a.status, a.decided_by ?? null);
  return (
    <li className="border-t border-border first:border-t-0">
      <Link
        href={`/trades/${a.id}`}
        className="-mx-2 grid grid-cols-[1fr_16px] items-center gap-x-2.5 rounded-xl px-2 py-[11px] text-sm hover:bg-sunk"
      >
        <div className="min-w-0">
          <span className="font-bold">{proposalTitle(a)}</span>
          <span className="ml-1.5 align-[1px]">
            <StatusWord>{STATUS_WORD[a.status] ?? a.status}</StatusWord>
          </span>
          <div className="text-[0.8125rem] text-muted">
            {decision && decision !== STATUS_WORD[a.status] ? `${decision} · ` : ""}raised {formatDateTime(a.created_at)}
          </div>
        </div>
        <ChevronRight size={16} aria-hidden="true" className="text-muted" />
      </Link>
    </li>
  );
}

/**
 * "Your SYM" (spec 2026-12-09 section 6.9): what the account holds in this name, laid out as Home's
 * Positions card lays it out, then the last few proposals on it. Three reads Home and Trades already
 * make; an unread one is said in a sentence and never reads as "none" (unknown is never none). The
 * rows are links; none holds another link.
 */
export function YourName({ symbol }: { symbol: string }) {
  const sym = symbol.toUpperCase();
  const positions = useQuery({
    queryKey: ["portfolio", "positions"],
    queryFn: () => apiFetch<PositionsResponse>("/portfolio/positions"),
    refetchInterval: 60_000,
  });
  const value = useQuery({
    queryKey: ["value", "positions", "open"],
    queryFn: () => apiFetch<ValuePositionsResponse>("/value/positions?status=open"),
    refetchInterval: 60_000,
  });
  const proposals = useQuery({
    queryKey: ["options", "approvals", "symbol", sym],
    queryFn: () => apiFetch<ApprovalListResponse>(`/options/approvals?symbol=${encodeURIComponent(sym)}&status=all&limit=5`),
  });
  // The same read the value block and the name's pill row make, under the same key.
  const file = useQuery({
    queryKey: ["value", "ticker", sym],
    queryFn: () => apiFetch<ValueTicker>(`/value/${encodeURIComponent(sym)}`),
  });

  const positionsOut = positions.isError || positions.data?.source === "none";
  const valueOut = value.isError || value.data?.available === false;
  const proposalsOut = proposals.isError;
  const loading =
    (positions.isPending && !positions.isError) || (value.isPending && !value.isError) || (proposals.isPending && !proposals.isError);

  const mine = positions.data && !positionsOut ? positions.data.groups.filter((g) => g.underlying.toUpperCase() === sym) : [];
  const wheelRows = buildPositionRows(mine, [], todayNewYork());
  const valueRows = value.data?.available ? buildValueRows((value.data.positions ?? []).filter((p) => p.symbol.toUpperCase() === sym)) : [];
  const rows = [...wheelRows, ...valueRows];
  const recent = proposals.data?.approvals ?? [];
  const hasFile = file.data?.available === true && file.data.file != null;

  const titleId = `your-${sym}-title`;
  let body;
  if (loading) {
    body = <div role="status" aria-busy="true" aria-label={`Loading your ${sym} positions`} className="mt-3 h-20 rounded-xl bg-sunk" />;
  } else {
    const nothing = !positionsOut && !valueOut && !proposalsOut && rows.length === 0 && recent.length === 0;
    body = (
      <>
        {positionsOut && <p className="mt-2 text-sm text-muted">Your {sym} positions could not be loaded right now.</p>}
        {!positionsOut && valueOut && (
          <p className="mt-2 text-sm text-muted">The value book could not be read, so its {sym} shares are not listed.</p>
        )}
        {rows.length > 0 && <ul className="mt-1">{rows.map((r) => <PositionRowItem key={r.key} row={r} />)}</ul>}
        {proposalsOut && <p className="mt-2 text-sm text-muted">Recent {sym} proposals could not be loaded right now.</p>}
        {recent.length > 0 && (
          <section aria-labelledby={`${titleId}-recent`} className={rows.length > 0 ? "mt-3" : "mt-1"}>
            <h3 id={`${titleId}-recent`} className="text-sm font-bold">
              Recent proposals
            </h3>
            <p className="text-[0.8125rem] text-muted">The last two weeks or so</p>
            <ul className="mt-1">
              {recent.map((a) => (
                <ProposalRow key={a.id} a={a} />
              ))}
            </ul>
          </section>
        )}
        {nothing && (
          <p className="mt-2 text-sm text-muted">
            You hold no {sym} and nothing is proposed.
            {hasFile && (
              <>
                {" "}
                <Link href={tickerHref(sym, "value")} className={TEXT_LINK}>
                  Value file
                </Link>
              </>
            )}
          </p>
        )}
      </>
    );
  }

  return (
    <Card as="section" aria-labelledby={titleId}>
      <h2 id={titleId} className="text-[1.0625rem] font-bold">
        Your {sym}
      </h2>
      {body}
    </Card>
  );
}
