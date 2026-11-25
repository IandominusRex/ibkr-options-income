import { Card } from "@/components/ui/Card";
import { Disclosure } from "@/components/ui/Disclosure";
import { ageLabel, etLabel } from "./format";
import { useKnowledge } from "./useClaudeContext";
import type { KnowledgeBlock, KnowledgeSnapshot } from "./types";

/** State is a word, and a stale block also carries the hatch: never colour alone (DESIGN.md). */
function StaleBadge() {
  return <span className="hatch rounded-[6px] px-2 py-px text-xs font-semibold tracking-[0.04em] text-unknown">STALE</span>;
}

function Block({ b }: { b: KnowledgeBlock }) {
  const facts = b.facts ?? [];
  return (
    <li className="mt-2">
      <Disclosure
        summary={
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-sm font-bold">{b.name}</span>
            {b.stale ? (
              <StaleBadge />
            ) : (
              <span className="text-[0.8125rem] text-muted">
                {facts.length} {facts.length === 1 ? "fact" : "facts"}
              </span>
            )}
            {b.as_of && <span className="text-[0.8125rem] text-muted">as of {etLabel(b.as_of)}</span>}
          </span>
        }
      >
        {b.stale ? (
          <p className="text-[0.8125rem] text-muted">
            The prompt showed no fact from this block: it was out of date, could not be built, or had nothing to say.
            Claude cannot cite it.
          </p>
        ) : (
          <ul aria-label={`${b.name} facts`} className="tabular grid gap-1 font-mono text-[0.84375rem] font-medium">
            {facts.map((f) => (
              <li key={f.id} className="flex gap-2">
                <span className="w-9 flex-none text-muted">{f.id}</span>
                <span className="min-w-0 break-words">{f.text}</span>
              </li>
            ))}
          </ul>
        )}
      </Disclosure>
    </li>
  );
}

function Snapshot({ title, snap, none }: { title: string; snap: KnowledgeSnapshot | null | undefined; none: string }) {
  const blocks = snap?.blocks ?? [];
  return (
    <div role="group" aria-label={title} className="mt-4 first:mt-3">
      <h3 className="text-sm font-bold">{title}</h3>
      {!snap ? (
        <p className="mt-1 text-sm">{none}</p>
      ) : (
        <>
          <p className="mt-0.5 text-[0.8125rem] text-muted">
            Recorded {etLabel(snap.at)}, {ageLabel(snap.age_minutes)}. About {snap.fact_tokens} tokens of facts.
          </p>
          {blocks.length === 0 ? (
            <p className="mt-1.5 text-sm">That prompt carried no facts.</p>
          ) : (
            <ul aria-label={`${title} blocks`}>
              {blocks.map((b) => (
                <Block key={b.name} b={b} />
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

/** The facts Python built into the newest candidate review and roll review, by block. */
export function KnowledgeCard() {
  const { data, isError, isPending } = useKnowledge();
  return (
    <Card aria-labelledby="knowledge-title">
      <h2 id="knowledge-title" className="text-[1.0625rem] font-bold">
        What the prompts showed
      </h2>
      <p className="mt-1 text-[0.8125rem] text-muted">
        The facts Python put in front of the newest candidate review and roll review, with the ids Claude may cite. A
        stale block is withheld, never shown.
      </p>
      {isPending ? (
        <div role="status" aria-label="Loading what the prompts showed" aria-busy="true" className="mt-3 grid gap-2">
          <div className="h-4 w-40 rounded-md bg-sunk" />
          <div className="h-11 w-full rounded-xl bg-sunk" />
        </div>
      ) : isError || !data ? (
        <p className="mt-2 text-sm">Could not load the facts the prompts showed. The rest of the page is unaffected.</p>
      ) : (
        <>
          <Snapshot title="Candidate review" snap={data.review} none="No candidate review has been recorded yet." />
          <Snapshot title="Roll review" snap={data.roll} none="No roll review has been recorded yet." />
        </>
      )}
    </Card>
  );
}
