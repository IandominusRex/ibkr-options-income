import { Caption } from "@/components/ui/Caption";
import { Card } from "@/components/ui/Card";
import { GLOSSARY, type GlossaryEntry } from "./glossary";

/**
 * What the console's own name for a term is called in the system (spec 2026-12-09 section 8.5). An
 * entry that lists the values the console shows ("Normal, Cautious, ...") reads "Shown as ...";
 * one that is a single name reads "The system calls this ...".
 */
function akaLine(aka: string): string {
  return aka.includes(",") ? `Shown as ${aka}.` : `The system calls this ${aka}.`;
}

function Entry({ e }: { e: GlossaryEntry }) {
  return (
    <div id={`term-${e.slug}`} className="scroll-mt-20 border-b border-border py-2.5 last:border-b-0">
      <dt className="text-sm font-semibold">{e.label}</dt>
      <dd className="mt-0.5 max-w-[65ch] text-sm">
        {e.aka && <span className="block text-[0.8125rem] text-muted">{akaLine(e.aka)}</span>}
        {e.short}
      </dd>
    </div>
  );
}

/**
 * The Glossary on How it works (`#glossary`): every term the console explains, in the order the
 * glossary data file keeps them, each with its own anchor (`#term-<slug>`) that a Term's "More on
 * How it works" link lands on. Static: it reads `GLOSSARY` and nothing else.
 */
export function GlossaryCard() {
  return (
    <Card id="glossary" aria-labelledby="explain-glossary" className="scroll-mt-20">
      <h2 id="explain-glossary" className="text-[1.0625rem] font-bold">
        Glossary
      </h2>
      <Caption>What the console&apos;s words mean, one sentence each, with the system&apos;s own name for it where it has one.</Caption>
      <dl className="mt-2">
        {GLOSSARY.map((e) => (
          <Entry key={e.slug} e={e} />
        ))}
      </dl>
    </Card>
  );
}
