"use client";

import Link from "next/link";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { summaryWords } from "./candidates";
import { useCandidates } from "./useCandidates";

// A link to another page, drawn like the console's secondary button. Never lime: it acts on nothing.
const PILL =
  "inline-flex min-h-11 items-center justify-center rounded-full bg-sunk px-[18px] text-[0.9375rem] font-bold text-content hover:bg-sunk-deep";

/**
 * Research's one-card summary of the weekly scan (between Top opportunities and Names you follow): how many
 * names are worth considering and the day it ran, or the state in words, and a link to the page. It reads
 * `GET /community/candidates` and sends nothing.
 */
export function CandidatesCard() {
  const { data, isError } = useCandidates();
  return (
    <Card as="section" aria-labelledby="weekly-title">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="min-w-0">
          <h2 id="weekly-title" className="text-[1.0625rem] font-bold">
            Weekly candidates
          </h2>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-2 text-[0.8125rem] text-muted">
            {data?.stale && <StatusWord tone="flag">Out of date</StatusWord>}
            <span>{summaryWords(data, isError)}</span>
          </p>
        </div>
        <Link href="/research/candidates" className={PILL}>
          Open Weekly candidates
        </Link>
      </div>
    </Card>
  );
}
