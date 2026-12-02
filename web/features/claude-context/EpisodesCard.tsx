import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { barLabel, readReport, type EpisodeReport } from "./episodes";
import { FigureLines, type FigureRow } from "./FigureLines";
import { shortDay, signedNumber } from "./format";
import { useEpisodes } from "./useClaudeContext";
import type { EpisodeCounts } from "./types";

const LEVER_LABEL: Record<string, string> = {
  cut: "Size cut on new puts",
  exits: "Roll and close decisions",
  plan_cap: "The plan's cap on new puts",
  ease: "Blocked lots Claude would let through",
  repair: "Repair proposals",
};
// A lever whose record no bar can grant (pre-registration b2-v1, section 2): said in words, with no bar list.
const NO_BAR: Record<string, string> = {
  ease: "No bar can grant this: Claude never gains the power to let a blocked lot through.",
  repair: "No bar can grant this: every repair is a tap, at every level of autonomy.",
};
const KIND_LABEL: Record<string, string> = {
  entry: "Entries",
  roll: "Rolls",
  plan: "Plan caps",
  blocked: "Blocked lots",
  repair: "Repairs",
};
const POLICY_LABEL: Record<string, string> = {
  claude: "Claude",
  baseline: "Python's baseline",
  placebo: "Placebo",
  dumb: "Dumb rule",
  skip: "Skip",
};
const SIGN: Record<string, string> = { "1": "+", "-1": "−", "0": "0" };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const count = (n: number | null) => (n === null ? "n/a" : String(n));

function pair(rules: number | null, expiry: number | null): FigureRow["value"] {
  if (rules === null && expiry === null) return "n/a";
  const f = (x: number | null) => (x === null ? "n/a" : signedNumber(x));
  return `${f(rules)} / ${f(expiry)}`;
}

function windowLine(w: EpisodeReport["window"]): string {
  if (w === null) return "No episode has been scored yet, so there is no measurement window.";
  if (w === "mixed") return "The scored episodes span more than one measurement window, so the bars cannot be met.";
  return `Window: ${Object.entries(w)
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`)
    .join(", ")}.`;
}

function Report({ r, lever }: { r: EpisodeReport; lever: string }) {
  const when = r.since && r.until ? `${shortDay(r.since)} to ${shortDay(r.until)}` : null;
  return (
    <div>
      <p className="mt-1 text-[0.8125rem] text-muted">
        {when ?? "Period n/a"}. Episodes {count(r.episodes)}, scored {count(r.scored)}, clusters {count(r.clusters)}.
      </p>
      <p className="mt-0.5 text-[0.8125rem] text-muted">{windowLine(r.window)}</p>
      {r.missing.length > 0 && (
        <p className="mt-0.5 text-[0.8125rem] text-muted">
          Not scored, by cause: {r.missing.map((m) => `${m.cause.replace(/_/g, " ")} ${m.count}`).join(", ")}.
        </p>
      )}
      <FigureLines
        label="Result by policy, basis points per risk-unit-day"
        rows={[
          { label: "Basis points per risk-unit-day", value: "rules / expiry" },
          ...r.metric.map((m) => ({
            label: POLICY_LABEL[m.policy] ?? cap(m.policy),
            value: pair(m.rules, m.expiry),
            unknown: m.rules === null && m.expiry === null,
          })),
        ]}
      />
      {r.edges.length > 0 && (
        <FigureLines
          label="Claude's edge over each control"
          rows={[
            { label: "Claude's edge over", value: "point (lower bound) expiry sign" },
            ...r.edges.map((e) => ({
              label: POLICY_LABEL[e.control] ?? cap(e.control),
              value: `${e.point === null ? "n/a" : signedNumber(e.point)} (${e.lower === null ? "n/a" : signedNumber(e.lower)}) ${
                e.expirySign === null ? "n/a" : (SIGN[String(e.expirySign)] ?? "n/a")
              }`,
              unknown: e.point === null && e.lower === null,
            })),
          ]}
        />
      )}
      <FigureLines
        label="Market legs, in sessions"
        rows={[
          { label: "Longest down leg", value: count(r.legs.down), unknown: r.legs.down === null },
          { label: "Longest up or calm leg", value: count(r.legs.upOrCalm), unknown: r.legs.upOrCalm === null },
        ]}
      />
      {r.bars.length === 0 ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <StatusWord>Record only</StatusWord>
          <span className="text-muted">{NO_BAR[lever] ?? "No bar applies to this record."}</span>
        </div>
      ) : (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            {r.barsMet === null ? (
              <span className="hatch px-1.5 text-unknown">n/a</span>
            ) : (
              <StatusWord tone={r.barsMet ? "neutral" : "flag"}>{r.barsMet ? "Bars met" : "Bars not met"}</StatusWord>
            )}
            <span className="text-muted">The pre-registered bars, all of which must hold.</span>
          </div>
          <ul aria-label="Bars" className="mt-2">
            {r.bars.map((b) => (
              <li key={b.name} className="flex items-baseline gap-2 border-t border-border py-1.5 text-sm first:border-t-0">
                <span className="w-14 flex-none text-[0.8125rem] font-semibold text-muted">{b.met ? "Met" : "Not met"}</span>
                <span className="min-w-0 break-words">{barLabel(b.name)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function Counts({ counts }: { counts: Record<string, EpisodeCounts> }) {
  const kinds = Object.keys(counts);
  if (kinds.length === 0) return <p className="mt-2 text-sm">No decision episode has been recorded yet.</p>;
  return (
    <FigureLines
      label="Episodes recorded"
      rows={kinds.map((k) => {
        const c = counts[k];
        const missing = Object.entries(c.missing_by_cause ?? {});
        return {
          label: KIND_LABEL[k] ?? cap(k),
          value: `${c.recorded} recorded, ${c.resolved} resolved${
            missing.length ? `, missing ${missing.map(([cause, n]) => `${cause.replace(/_/g, " ")} ${n}`).join(", ")}` : ""
          }`,
        };
      })}
    />
  );
}

/** The decision-episode record: Claude's pick against Python's controls, per lever, and the counts. */
export function EpisodesCard() {
  const { data, isError, isPending } = useEpisodes();
  return (
    <Card aria-labelledby="episodes-title">
      <h2 id="episodes-title" className="text-[1.0625rem] font-bold">
        Claude&apos;s record
      </h2>
      <p className="mt-1 text-[0.8125rem] text-muted">
        Each time Python decided and Claude could have picked differently, scored against Python&apos;s own controls. A
        human reads this; nothing here changes a gate, a weight or a size.
      </p>
      {isPending ? (
        <div role="status" aria-label="Loading Claude's record" aria-busy="true" className="mt-3 grid gap-2">
          <div className="h-4 w-40 rounded-md bg-sunk" />
          <div className="h-24 w-full rounded-xl bg-sunk" />
        </div>
      ) : isError || !data ? (
        <p className="mt-2 text-sm">Could not load Claude&apos;s record. The rest of the page is unaffected.</p>
      ) : (
        <>
          <ul className="mt-2">
            {(data.levers ?? []).map((l) => {
              const report = readReport(l.report);
              return (
                <li key={l.lever} className="border-t border-border py-3 first:border-t-0">
                  <h3 className="text-sm font-bold">{LEVER_LABEL[l.lever] ?? cap(l.lever)}</h3>
                  {report ? <Report r={report} lever={l.lever} /> : <p className="mt-1 text-sm">No report yet.</p>}
                </li>
              );
            })}
          </ul>
          <h3 className="mt-2 border-t border-border pt-3 text-sm font-bold">Episodes on file</h3>
          <Counts counts={data.counts ?? {}} />
        </>
      )}
    </Card>
  );
}
