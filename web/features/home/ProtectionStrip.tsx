"use client";

import clsx from "clsx";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { shortDay, useScoreboard } from "./scoreboard";

/**
 * The eight protections and when each last fired (Run 2 foundations Task 15): the state as a word
 * (on, record, off; the slow breaker reads its threshold), then "Last fired <day>", or "never" in
 * the muted token. Read-only, from the same GET /scoreboard the mandate card reads.
 */
export function ProtectionStrip() {
  const { data } = useScoreboard();
  const items = data?.protections ?? [];
  if (!data || items.length === 0) return null;
  return (
    <Card aria-labelledby="protections-title" className="mt-4">
      <h2 id="protections-title" className="text-[1.0625rem] font-bold">
        Protections
      </h2>
      <ul className="mt-2 grid gap-x-6 sm:grid-cols-2">
        {items.map((p) => {
          const day = shortDay(p.last_fired);
          return (
            <li key={p.name} className="flex items-center justify-between gap-3 border-b border-border py-1.5 last:border-b-0">
              <span className="flex min-w-0 flex-wrap items-center gap-x-2">
                <span className="text-sm font-semibold">{p.name}</span>
                <StatusWord>{p.value}</StatusWord>
              </span>
              <span className={clsx("shrink-0 text-[0.8125rem]", day ? "text-content" : "text-muted")}>
                Last fired {day ?? "never"}
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
