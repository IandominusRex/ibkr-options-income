"use client";

import clsx from "clsx";
import type { ReactNode } from "react";
import { Caption } from "@/components/ui/Caption";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { Term } from "@/components/ui/Term";
import { UNKNOWN } from "@/lib/format";
import { LEGS, betaSentence, excessWords, longDay, mandateWords, plainPct, signedPct, signedPts, useScoreboard } from "./scoreboard";

function Unknown() {
  return <span className="hatch text-unknown">{UNKNOWN}</span>;
}

/**
 * One figure line: the label (a Term, so it opens its sentence in the left column) and the figure on
 * the right. The left cell takes what the figure leaves, so a sentence wraps there and never pushes
 * the figure off a phone.
 */
function Row({ label, children, sub }: { label: ReactNode; children: ReactNode; sub?: ReactNode }) {
  return (
    <li className="flex items-baseline justify-between gap-3 py-1.5">
      <span className="min-w-0 flex-1 basis-0 text-[0.8125rem] text-muted">{label}</span>
      <span className="tabular max-w-[65%] min-w-0 text-right text-sm font-semibold">
        {children}
        {sub && <span className="block text-[0.8125rem] font-normal text-muted">{sub}</span>}
      </span>
    </li>
  );
}

/**
 * The account against the market in one card (Run 2 foundations Task 15; reworded in web wayfinding
 * Section F, spec 2026-12-09 section 8.4): the account's return against the 50/50 SPY/QQQ mix, its
 * fall from its high against the mix's, whether the two promises hold (a breach names its leg in the
 * flag tone, a word and never colour alone), the points ahead or behind by market leg, and the one
 * labelled Run 1 line. Read-only: the numbers are Python's (GET /scoreboard) and nothing here sends
 * a command. Unknown is a hatched n/a, never zero. The start date comes from the payload and no
 * threshold the mandate is judged by is written here: the copy says "a set band".
 */
export function MandateCard() {
  const { data, isError } = useScoreboard();
  if (!data) {
    return isError ? (
      <Card as="div" className="mt-4">
        <p className="text-sm text-muted">
          The comparison with the market could not be loaded. It is asked for again every few minutes.
        </p>
      </Card>
    ) : (
      <div
        role="status"
        aria-busy="true"
        aria-label="Loading the comparison with the market"
        className="mt-4 h-40 rounded-[18px] bg-surface"
      />
    );
  }
  const m = data.mandate;
  const breach = m.state === "breach";
  const legs = data.legs ?? {};
  const haveLegs = Object.keys(legs).length > 0;
  const start = longDay(data.start);
  const startShort = start ? start.replace(/, \d{4}$/, "") : null;
  const ahead = excessWords(data.excess_pct);
  const bench = data.bench_return_pct;
  return (
    <Card aria-labelledby="mandate-title" className="mt-4">
      <h2 id="mandate-title" className="text-[1.0625rem] font-bold">
        Against the market
      </h2>
      <Caption>
        {`Two promises, measured against a half S&P 500, half Nasdaq-100 mix${start ? ` since ${start}` : ""}: do not swing more than it, and do not fall much further than it. The system calls this the mandate.`}
      </Caption>
      {data.run === null || data.run === undefined ? (
        <p className="mt-2 text-sm">No run boundary is marked yet, so the account is not measured against the market.</p>
      ) : (
        <>
          <div className="mt-2 text-[0.8125rem] text-muted">
            <Term slug="benchmark">
              {startShort ? `Since ${startShort}, against a 50/50 mix of SPY and QQQ` : "Against a 50/50 mix of SPY and QQQ"}
            </Term>
          </div>
          <ul className="mt-1 divide-y divide-border">
            <Row
              label={<Term slug="return">{startShort ? `Return since ${startShort}` : "Return since the run began"}</Term>}
              sub={bench === null || bench === undefined || Number.isNaN(bench) ? undefined : `50/50 mix ${signedPct(bench)}`}
            >
              {data.return_pct === null || data.return_pct === undefined ? <Unknown /> : signedPct(data.return_pct)}
            </Row>
            <Row label={<Term slug="excess-return">Ahead or behind</Term>}>{ahead ?? <Unknown />}</Row>
            <Row label={<Term slug="drawdown" />}>
              {data.drawdown_pct === null || data.drawdown_pct === undefined ? (
                <Unknown />
              ) : (
                <>
                  {plainPct(data.drawdown_pct)} (50/50 mix: {plainPct(data.bench_drawdown_pct)})
                </>
              )}
            </Row>
            <Row
              label={<Term slug="mandate">Within the promises</Term>}
              sub={
                breach && m.leg === "drawdown"
                  ? `its fall from its high ${plainPct(m.dd_account)} against the 50/50 mix's ${plainPct(m.dd_benchmark)}`
                  : undefined
              }
            >
              <span data-testid="mandate-state" className="inline-flex items-center gap-2">
                <StatusWord tone={breach ? "flag" : "neutral"}>{mandateWords(m)}</StatusWord>
              </span>
            </Row>
            <Row label={<Term slug="beta">How closely it follows the mix</Term>}>
              {m.state === "unmeasured" ? <Unknown /> : betaSentence(m)}
            </Row>
          </ul>
          <h3 className="mt-3 text-xs font-semibold tracking-[0.04em] text-muted">Where it got ahead or fell behind</h3>
          <Caption>
            Points ahead or behind the mix, added up by what the mix had done in the sessions just before: risen or fallen by
            more than a set band, or stayed within it.
          </Caption>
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
