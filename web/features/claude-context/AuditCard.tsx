"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { useAudits } from "./useClaudeContext";
import type { WeekVerdict } from "./types";

const FIRST = 8;

function Verdict({ passed }: { passed: boolean | null | undefined }) {
  if (passed === null || passed === undefined) {
    return <span className="hatch rounded-[6px] px-2 py-px text-xs font-semibold tracking-[0.04em] text-unknown">Pending</span>;
  }
  return <StatusWord tone={passed ? "neutral" : "flag"}>{passed ? "Passed" : "Failed"}</StatusWord>;
}

function Row({ w }: { w: WeekVerdict }) {
  return (
    <li className="border-t border-border py-2.5 first:border-t-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h3 className="tabular font-mono text-sm font-semibold">{w.week}</h3>
        <Verdict passed={w.passed} />
      </div>
      <p className="mt-1 text-[0.8125rem] text-muted">
        {w.samples} {w.samples === 1 ? "review" : "reviews"} sampled, {w.factual} factual claims judged,{" "}
        {w.hallucinated} hallucinated, {w.misstated} overstated or understated.
      </p>
    </li>
  );
}

/** The blinded claim audit: each sampled week's verdict, and the run of passing weeks B2 needs. */
export function AuditCard() {
  const [all, setAll] = useState(false);
  const { data, isError, isPending } = useAudits();
  const weeks = [...(data?.weeks ?? [])].reverse();
  const shown = all ? weeks : weeks.slice(0, FIRST);
  return (
    <Card aria-labelledby="audit-title">
      <h2 id="audit-title" className="text-[1.0625rem] font-bold">
        Claim audit
      </h2>
      <p className="mt-1 text-[0.8125rem] text-muted">
        Two reviews a week are read claim by claim by a person who is not shown the model. A week passes with at least 8
        factual claims, none hallucinated and at most 10% overstated or understated.
      </p>
      {isPending ? (
        <div role="status" aria-label="Loading the claim audit" aria-busy="true" className="mt-3 grid gap-2">
          <div className="h-4 w-40 rounded-md bg-sunk" />
          <div className="h-16 w-full rounded-xl bg-sunk" />
        </div>
      ) : isError || !data ? (
        <p className="mt-2 text-sm">Could not load the claim audit. The rest of the page is unaffected.</p>
      ) : (
        <>
          <p className="mt-3 text-sm font-bold">
            {data.consecutive_passes} of {data.needed} consecutive passing weeks
          </p>
          {weeks.length === 0 ? (
            <p className="mt-1 text-sm">No week has been sampled yet.</p>
          ) : (
            <ul className="mt-1">
              {shown.map((w) => (
                <Row key={w.week} w={w} />
              ))}
            </ul>
          )}
          {weeks.length > FIRST && !all && (
            <div className="mt-2">
              <Button variant="secondary" onClick={() => setAll(true)}>
                Show all {weeks.length}
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
