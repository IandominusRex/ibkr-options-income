"use client";

import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { RefreshButton } from "@/components/shell/RefreshButton";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { StatusWord } from "@/components/ui/StatusWord";
import { apiFetch } from "@/lib/api";
import { UNKNOWN } from "@/lib/format";
import { formatMoneyCell } from "@/lib/money";
import { HeroChart } from "./HeroChart";
import { RealisedCalendarButton } from "./RealisedCalendar";
import { formatDay, heroDelay, heroFigures } from "./hero";
import type { AccountValueResponse, RangeKey } from "./types";

const RANGES: { value: RangeKey; label: string }[] = [
  { value: "1d", label: "1D" },
  { value: "1w", label: "1W" },
  { value: "1m", label: "1M" },
  { value: "3m", label: "3M" },
  { value: "ytd", label: "YTD" },
  { value: "all", label: "All" },
];

const MINUS = "−";

/** Under half a cent prints as $0.00, so it is no change: neither a sign nor a colour. */
const isFlat = (v: number) => Math.abs(v) < 0.005;

function signedMoney(v: number): string {
  if (isFlat(v)) return "$0";
  return `${v > 0 ? "+" : MINUS}${formatMoneyCell(Math.abs(v))}`;
}

/** `now` is injectable for tests; the page passes nothing and each render reads the clock. */
export function AccountHero({ now }: { now?: Date } = {}) {
  const [range, setRange] = useState<RangeKey>("1m");
  const [hover, setHover] = useState<number | null>(null);
  const { data, isError } = useQuery({
    queryKey: ["portfolio", "value", range],
    queryFn: () => apiFetch<AccountValueResponse>(`/portfolio/value?range=${range}`),
    refetchInterval: 60_000,
  });

  // Drawn in the error state too: a range that fails must not take away the way to another one.
  const rangeChips = (
    <SegmentedControl
      label="Chart range"
      appearance="quiet"
      options={RANGES}
      value={range}
      onChange={(r) => {
        setHover(null);
        setRange(r);
      }}
      className="max-md:flex max-md:min-w-0 max-md:flex-1 max-md:justify-between"
    />
  );

  if (isError && !data) {
    return (
      <div>
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm text-muted">Account value is unavailable right now. This page keeps retrying.</p>
          <RefreshButton scope="broker" />
        </div>
        <div className="mt-2 flex">{rangeChips}</div>
      </div>
    );
  }
  if (!data) {
    // Shaped like the loaded hero (label, number, delta, chart) so nothing jumps when it lands.
    return (
      <div aria-busy="true" aria-label="Loading account value" role="status">
        <div className="h-4 w-28 rounded bg-sunk" />
        <div className="mt-2 h-10 w-56 rounded-xl bg-sunk md:h-12" />
        <div className="mt-2 h-4 w-40 rounded bg-sunk" />
        <div className="mt-3 h-[160px] w-full rounded-xl bg-sunk" />
      </div>
    );
  }

  const series = data.series;
  const f = heroFigures(series, hover, now ?? new Date());
  const flat = f.delta === null || isFlat(f.delta);
  // The range's change is null only when there is no earlier known value: keep the value, say
  // so, and name the day the value is from.
  const lastValueFrom =
    f.value !== null && f.delta === null && hover === null && series.latest_at
      ? ` · last value ${formatDay(series.latest_at)}`
      : "";
  // A degraded source says so in words (DESIGN.md flag amber): the positions card's Delayed
  // rule, in market hours only, so a legitimate last close is never flagged.
  const delay = heroDelay(series, now ?? new Date());
  return (
    <section aria-label="Account value">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8125rem] text-muted">
        <span>Account value</span>
        {delay !== null && (
          <>
            <StatusWord tone="flag">Delayed</StatusWord>
            <span>{delay}</span>
          </>
        )}
        {/* The icon is taller than the label row, so it hangs into the margins rather than grow the row. */}
        <RefreshButton scope="broker" className="-my-3 ml-auto" />
      </div>
      <div
        className={clsx(
          "tabular mt-0.5 text-[2.375rem] font-extrabold leading-[1.05] tracking-[-0.025em] md:text-[2.875rem]",
          f.value === null && "hatch w-fit text-unknown",
        )}
      >
        {f.value === null ? UNKNOWN : formatMoneyCell(f.value)}
      </div>
      <div
        className={clsx(
          "tabular mt-1 text-sm font-semibold",
          flat ? "text-muted" : f.delta! < 0 ? "text-loss" : "text-gain",
        )}
      >
        {f.delta === null ? (
          <>
            {/* Unknown carries the hatch as well as the word (DESIGN.md Words First). */}
            <span className="hatch">{UNKNOWN}</span>
            {` ${f.caption}${lastValueFrom}`}
          </>
        ) : (
          `${signedMoney(f.delta)} (${f.deltaPct === null ? UNKNOWN : `${Math.abs(f.deltaPct).toFixed(2)}%`}) ${f.caption}`
        )}
      </div>
      {series.points.length === 0 ? (
        <p className="mt-6 text-sm text-muted">
          {series.latest === null ? "No account history yet." : "Nothing recorded in this range yet."}
        </p>
      ) : (
        <HeroChart points={series.points} onHover={setHover} />
      )}
      {/* On a phone the range chips spread across the row and the calendar button sits at its end. */}
      <div className="mt-2 flex items-center justify-between gap-x-3">
        {rangeChips}
        {/* The daily realised P&L calendar. The chart library's licence link lives on More (Credits),
            not here, so the corner of the chart stays for the thing people use. */}
        <RealisedCalendarButton now={now} />
      </div>
    </section>
  );
}
