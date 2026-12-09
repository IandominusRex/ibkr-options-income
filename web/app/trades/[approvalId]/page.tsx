"use client";

import { use } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { PageTrail } from "@/components/nav/BackLink";
import { ApprovalDetailCard } from "@/components/options/ApprovalDetail";
import type { ApprovalDetail } from "@/components/options/types";
import { TEXT_LINK } from "@/components/nav/links";
import { ApiError, apiFetch } from "@/lib/api";

const SHELL = "mx-auto max-w-[1200px] px-4 py-3 md:px-7 md:py-4";

export default function ApprovalDetailPage({ params }: { params: Promise<{ approvalId: string }> }) {
  const { approvalId } = use(params);
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["options", "approval", approvalId],
    queryFn: () => apiFetch<ApprovalDetail>(`/options/approvals/${approvalId}`),
    // A 404 will not change on a retry; anything else is worth one more try.
    retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 1,
  });

  if (isLoading) {
    return (
      <div className={SHELL}>
        <PageTrail />
        <div role="status" aria-busy="true" aria-label="Loading the proposal">
          <div className="mt-2 h-8 w-64 rounded-xl bg-sunk" />
          <div className="mt-4 h-64 rounded-[18px] bg-surface" />
        </div>
      </div>
    );
  }
  if (isError || !data) {
    const missing = error instanceof ApiError && error.status === 404;
    return (
      <div className={SHELL}>
        <PageTrail />
        <h1 className="mt-2 text-2xl font-extrabold tracking-[-0.015em]">{missing ? "Not found" : "Not loaded"}</h1>
        <p className="mt-3 text-sm">
          {missing
            ? "This proposal does not exist or has been pruned."
            : "This proposal could not be loaded. Go back and open it again in a moment."}
        </p>
        <p className="mt-3 flex flex-wrap items-center gap-x-4 text-sm">
          <Link href="/trades?view=history" className={`${TEXT_LINK} inline-flex min-h-11 items-center md:min-h-0`}>
            Trades, History
          </Link>
          <Link href="/" className={`${TEXT_LINK} inline-flex min-h-11 items-center md:min-h-0`}>
            Home
          </Link>
        </p>
      </div>
    );
  }
  return (
    <div className={SHELL}>
      <ApprovalDetailCard detail={data} />
    </div>
  );
}
