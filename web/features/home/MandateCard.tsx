"use client";

import clsx from "clsx";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { UNKNOWN } from "@/lib/format";
import { LEGS, betaWords, plainPct, signedPct, signedPts, useScoreboard } from "./scoreboard";

function Unknown() {
  return <span className="hatch text-unknown">{UNKNOWN}</span>;
}

function Row({ label, children, sub }: { label: string; children: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <li className="flex items-baseline justify-between gap-3 py-1.5">
      <span className="text-[0.8125rem] text-muted">{label}</span>
      <span className="tabular min-w-0 text-right text-sm font-semibold">
        {children}
        {sub && <span className="block text-[0.8125rem] font-normal text-muted">{sub}</span>}
      </span>
    </li>
  );
}

/**
 * The R6 mandate in one card (Run 2 foundations Task 15): the account's return against the 50/50
 * SPY/QQQ, its drawdown against the benchmark's, whether the mandate holds (a breach names its leg
 * in the flag tone, a word and never colour alone), the excess return by market leg, and the one
 * labelled Run 1 line. Read-only: the numbers are Python's (GET /scoreboard) and nothing here
 * sends a command. Unknown is a hatched n/a, never zero.
 */
export function MandateCard() {
  const { data, isError } = useScoreboard();
  if (!data) {
    return isError ? (
      <Card as="div" className="mt-4">
        <p className="text-sm text-muted">The mandate could not be loaded. It is asked for again every few minutes.</p>
      </Card>
    ) : (
      <div role="status" aria-busy="true" aria-label="Loading the mandate" className="mt-4 h-40 rounded-[18px] bg-surface" />
    );
  }
  const m = data.mandate;
  const unmeasured = m.state === "unmeasured";
  const breach = m.state === "breach";
  const legs = data.legs ?? {};
  const haveLegs = Object.keys(legs).length > 0;
  return (
    <Card aria-labelledby="mandate-title" className="mt-4">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h2 id="mandate-title" className="text-[1.0625rem] font-bold">
          Mandate
        </h2>
        {data.run !== null && data.run !== undefined && (
          <span className="text-[0.8125rem] text-muted">Run {data.run} against the 50/50 SPY and QQQ</span>
        )}
      </div>
      {data.run === null || data.run === undefined ? (
        <p className="mt-2 text-sm">No run boundary is marked yet, so the mandate is not measured.</p>
      ) : (
        <>
          <ul className="mt-2 divide-y divide-border">
            <Row
              label="NLV return"
              sub={data.excess_pct === null || data.excess_pct === undefined ? undefined : `excess ${signedPts(data.excess_pct)}`}
            >
              {data.return_pct === null || data.return_pct === undefined ? (
                <Unknown />
              ) : (
                <>
                  {signedPct(data.return_pct)} vs 50/50 {signedPct(data.bench_return_pct)}
                </>
              )}
            </Row>
            <Row label="Drawdown">
              {data.drawdown_pct === null || data.drawdown_pct === undefined ? (
                <Unknown />
              ) : (
                <>
                  {plainPct(data.drawdown_pct)} (benchmark {plainPct(data.bench_drawdown_pct)})
                </>
              )}
            </Row>
            <Row
              label="Mandate"
              sub={
                breach && m.leg === "drawdown"
                  ? `account drawdown ${plainPct(m.dd_account)} against the benchmark's ${plainPct(m.dd_benchmark)}`
                  : unmeasured
                    ? undefined
                    : betaWords(m)
              }
            >
              <span data-testid="mandate-state" className="inline-flex items-center gap-2">
                <StatusWord tone={breach ? "flag" : "neutral"}>
                  {unmeasured ? "Not measured" : breach ? `Breach: ${m.leg}` : "In"}
                </StatusWord>
              </span>
            </Row>
          </ul>
          <h3 className="mt-3 text-xs font-semibold tracking-[0.04em] text-muted">Excess return by market</h3>
          <ul className="mt-1 grid gap-x-4 sm:grid-cols-3">
            {LEGS.map((l) => (
              <li key={l.key} className="flex items-baseline justify-between gap-3 py-1 sm:block">
                <span className="text-[0.8125rem] text-muted">{l.label}</span>{" "}
                <span className={clsx("tabular text-sm font-semibold sm:block")}>
                  {haveLegs ? signedPts(legs[l.key]) : <Unknown />}
                </span>
              </li>
            ))}
          </ul>
          {data.run1_line && <p className="mt-3 border-t border-border pt-2 text-[0.8125rem] text-muted">{data.run1_line}</p>}
        </>
      )}
    </Card>
  );
}
