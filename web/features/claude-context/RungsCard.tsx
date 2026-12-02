import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { etLabel } from "./format";
import { useRungs } from "./useClaudeContext";
import type { Rung } from "./types";

const LEVER_LABEL: Record<string, string> = {
  cut: "Size cut",
  select: "Pick from the menu",
  exits: "Roll and close exits",
  repair: "Repair proposals",
  plan_cap: "The plan's cap on new puts",
};
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function source(r: Rung): string {
  if (r.source === "shipped") return "Shipped default, never changed.";
  const by = r.source ? `Set by ${r.source}` : "Source n/a";
  return r.set_at ? `${by}, ${etLabel(r.set_at)}.` : `${by}.`;
}

function Row({ r }: { r: Rung }) {
  const blockers = r.blockers ?? [];
  const atTop = r.rung === r.granted_rung;
  return (
    <li className="border-t border-border py-3 first:border-t-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h3 className="text-sm font-bold">{LEVER_LABEL[r.lever] ?? cap(r.lever)}</h3>
        <StatusWord tone={r.rung === "R0" ? "neutral" : "flag"}>{`Rung ${r.rung}`}</StatusWord>
        <span className="text-[0.8125rem] text-muted">Top rung {r.granted_rung}</span>
      </div>
      <p className="mt-1 text-[0.8125rem] text-muted">{source(r)}</p>
      {atTop ? (
        <p className="mt-1 text-sm">At its top rung.</p>
      ) : blockers.length === 0 ? (
        <p className="mt-1 text-sm">Nothing stands between it and {r.granted_rung}: promotion is the operator&apos;s call.</p>
      ) : (
        <>
          <p className="mt-1 text-sm">Before it can reach {r.granted_rung}:</p>
          <ul aria-label={`${LEVER_LABEL[r.lever] ?? r.lever} blockers`} className="mt-1 list-disc pl-5 text-sm">
            {blockers.map((b) => (
              <li key={b} className="break-words">
                {b}
              </li>
            ))}
          </ul>
        </>
      )}
    </li>
  );
}

/** Claude's authority per lever: the rung it holds, who set it and what blocks the next one. */
export function RungsCard() {
  const { data, isError, isPending } = useRungs();
  return (
    <Card aria-labelledby="rungs-title">
      <h2 id="rungs-title" className="text-[1.0625rem] font-bold">
        Claude&apos;s rungs
      </h2>
      <p className="mt-1 text-[0.8125rem] text-muted">
        How much each lever may do. R0 means Claude only advises; demotion is always free, promotion needs evidence. Set
        by the operator&apos;s command, never from this page.
      </p>
      {isPending ? (
        <div role="status" aria-label="Loading Claude's rungs" aria-busy="true" className="mt-3 grid gap-2">
          <div className="h-4 w-40 rounded-md bg-sunk" />
          <div className="h-16 w-full rounded-xl bg-sunk" />
        </div>
      ) : isError || !data ? (
        <p className="mt-2 text-sm">Could not load Claude&apos;s rungs. The rest of the page is unaffected.</p>
      ) : data.length === 0 ? (
        <p className="mt-2 text-sm">No lever is listed.</p>
      ) : (
        <ul className="mt-2">
          {data.map((r) => (
            <Row key={r.lever} r={r} />
          ))}
        </ul>
      )}
    </Card>
  );
}
