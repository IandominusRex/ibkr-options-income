"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageTrail } from "@/components/nav/BackLink";
import { TickerLink } from "@/components/nav/links";
import { Card } from "@/components/ui/Card";
import { Disclosure } from "@/components/ui/Disclosure";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { StatusWord } from "@/components/ui/StatusWord";
import { ClaudeLabel, Hatched } from "@/features/stock-value/parts";
import { useUrlState } from "@/lib/useUrlState";
import { dayWords } from "@/lib/where";
import {
  addSentence,
  addTarget,
  CHIPS,
  CHIP_KEYS,
  chipCounts,
  chipOf,
  dueWords,
  figureLines,
  HOW_TO_READ,
  LIST_WORDS,
  partialLines,
  sectorWarning,
  SOURCE_WORDS,
  statusLine,
  verdictWord,
  whySentence,
  type ChipKey,
} from "./candidates";
import type { Candidate, CandidateRun, Candidates } from "./types";
import { useCandidates } from "./useCandidates";

// A link to another page, drawn like the console's secondary button. Never lime: nothing here acts.
const PILL =
  "inline-flex min-h-11 items-center justify-center rounded-full bg-sunk px-[18px] text-[0.9375rem] font-bold text-content hover:bg-sunk-deep";

const DEK =
  "Names worth a look, checked once a week from the market and options forums. This page changes nothing: you decide, on Universe.";

/**
 * Weekly candidates (the community scan's page, spec 2026-12-09 section 7): a Research child page that
 * reads the newest weekly report through `GET /community/candidates` and draws one card per name. It is
 * read-only: it sends no command, never makes a name look approved (no lime, and "Add on Universe" is a
 * link whose own page asks the questions), and says every state of the weekly check in words. Which
 * group is open lives in `?show=`, so Back from a stock page returns to it.
 */
export function CandidatesPage() {
  const { data, isError } = useCandidates();

  let body: ReactNode;
  if (!data && isError) {
    body = <p className="mt-4 text-sm">The weekly candidates could not be loaded right now.</p>;
  } else if (!data) {
    body = (
      <div role="status" aria-busy="true" aria-label="Loading the weekly candidates" className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="h-48 rounded-[18px] bg-surface" />
        <div className="h-48 rounded-[18px] bg-surface" />
      </div>
    );
  } else {
    body = <Report data={data} />;
  }

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-3 md:px-7 md:py-4">
      <PageHeader back={<PageTrail />} title="Weekly candidates" dek={DEK} />
      {body}
    </div>
  );
}

type OwnVerdict = CandidateRun["universe"][number]["verdict"];
const OWN_VERDICT: Record<OwnVerdict, string> = { REMOVE: "Remove", WATCH: "Watch", KEEP: "Keep" };

/** One sentence of a state, with a flag word or a hatched n/a in front when the state is a fault. */
function Note({ lead, children }: { lead?: ReactNode; children: ReactNode }) {
  return (
    <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
      {lead}
      <span>{children}</span>
    </p>
  );
}

function MissedNote() {
  return (
    <Note lead={<StatusWord tone="flag">Did not finish</StatusWord>}>
      This week&apos;s run wrote no report. Its log is logs/community.log.
    </Note>
  );
}

function Report({ data }: { data: Candidates }) {
  const run = data.run;

  if (!run) {
    const unreadable = data.state === "unreadable";
    const due = dueWords(data.schedule.next_due_et);
    let words: string;
    if (unreadable) {
      const days = data.unreadable_newer.map((d) => dayWords(d) ?? d).join(", ");
      words = `No weekly report could be read. The files from ${days} could not be opened or are not reports.`;
    } else if (!data.enabled) {
      words =
        "The weekly check is off. It is switched on with community.enabled in config/settings.yaml, or run once by hand with python -m scripts.run_community.";
    } else {
      words = `No weekly check has finished yet.${due ? ` The next is due ${due}.` : ""}`;
    }
    return (
      <div className="mt-4">
        <Card className="grid gap-2">
          <Note lead={unreadable ? <Hatched>n/a</Hatched> : undefined}>{words}</Note>
          {data.run_missed && <MissedNote />}
        </Card>
      </div>
    );
  }

  const day = dayWords(run.day) ?? run.day;
  return (
    <>
      <div className="mt-4 grid gap-2">
        <p className="text-sm font-semibold">{statusLine(data)}</p>
        {!data.enabled && <Note>{`The weekly check is off. This is the last report, from ${day}.`}</Note>}
        {data.stale && (
          <Note lead={<StatusWord tone="flag">Out of date</StatusWord>}>
            {`The newest report is ${data.age_days ?? "many"} days old, so a run may have failed.`}
          </Note>
        )}
        {data.run_missed && <MissedNote />}
        {data.unreadable_newer.length > 0 && (
          <Note lead={<Hatched>n/a</Hatched>}>
            {`The newest report could not be read. Showing the one from ${day}.`}
          </Note>
        )}
        {partialLines(run).map((line) => (
          <Note key={line}>{line}</Note>
        ))}
      </div>
      <Names run={run} />
      <div className="mt-6 grid gap-3">
        {run.universe.length > 0 && <CurrentNames rows={run.universe} />}
        <Disclosure summary={<span className="text-sm font-semibold">Where it looked</span>}>
          <WhereItLooked run={run} />
        </Disclosure>
        <Disclosure summary={<span className="text-sm font-semibold">How to read this</span>}>
          <ul className="grid list-disc gap-1 pl-5 text-[0.8125rem] text-muted">
            {HOW_TO_READ.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </Disclosure>
      </div>
    </>
  );
}

function Names({ run }: { run: CandidateRun }) {
  const [show, setShow] = useUrlState<ChipKey>("show", CHIP_KEYS, "consider");
  const counts = chipCounts(run);
  const options = CHIPS.filter((c) => c.key !== "other" || counts.other > 0 || show === "other").map((c) => ({
    value: c.key,
    label: c.label,
    count: counts[c.key],
  }));
  const rows = run.tickers.filter((t) => chipOf(t.group) === show);

  let list: ReactNode;
  if (show === "few") {
    list =
      run.below_bar.length === 0 ? (
        <p className="text-sm text-muted">Nothing in this group this week.</p>
      ) : (
        <Card>
          <p className="text-[0.8125rem] text-muted">
            Names too few people mentioned to be checked. They are not looked at further.
          </p>
          <ul className="mt-2 grid gap-1 text-sm">
            {run.below_bar.map((b) => (
              <li key={b.symbol}>
                <span className="tabular font-semibold">{b.symbol}</span>
                {` ${b.people} ${b.people === 1 ? "person" : "people"} mentioned it`}
                {b.sources.length > 0 ? `, in ${b.sources.join(", ")}` : ""}.
              </li>
            ))}
          </ul>
        </Card>
      );
  } else if (rows.length === 0) {
    list = (
      <div className="grid gap-2 text-sm">
        <p>{show === "consider" ? "No name passed this week." : "Nothing in this group this week."}</p>
        {show === "consider" && run.notes.length > 0 && (
          <ul className="grid list-disc gap-1 pl-5 text-muted">
            {run.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        )}
      </div>
    );
  } else {
    list = (
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        {rows.map((t) => (
          <NameCard key={t.symbol} t={t} run={run} />
        ))}
      </div>
    );
  }

  return (
    <section aria-label="Names" className="mt-5">
      <SegmentedControl label="Group" appearance="chips" options={options} value={show} onChange={setShow} />
      <div className="mt-4">{list}</div>
    </section>
  );
}

function NameCard({ t, run }: { t: Candidate; run: CandidateRun }) {
  const titleId = `cand-${t.symbol}`;
  const target = addTarget(t);
  const warning = sectorWarning(t);
  const claude = t.claude;
  const lines = figureLines(t, run.account_known);
  const checks = [...t.python.reasons, ...t.python.notes, ...t.facts.notes];
  return (
    <Card as="article" aria-labelledby={titleId} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <div className="min-w-0">
          <h3 id={titleId} className="text-[1.0625rem] font-bold">
            {t.known_to_research ? (
              <TickerLink symbol={t.symbol} className="font-bold" />
            ) : (
              <span className="tabular">{t.symbol}</span>
            )}
          </h3>
          <p className="text-xs text-muted">{t.name}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {t.why.new_this_week && <StatusWord>New this week</StatusWord>}
          {t.leveraged && <StatusWord>Leveraged fund</StatusWord>}
        </div>
      </div>

      <div>
        <p className="text-xs font-semibold tracking-[0.04em] text-muted">Why it surfaced</p>
        <p className="mt-0.5 text-sm">{whySentence(t.why)}</p>
      </div>

      <div className="grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold tracking-[0.04em] text-muted">Python&apos;s verdict</span>
          <StatusWord tone={t.python.verdict === "TOO_RISKY" ? "flag" : "neutral"}>
            {verdictWord(t.python.verdict, t.group)}
          </StatusWord>
        </div>
        <div className="grid gap-0.5">
          {claude ? (
            <>
              <ClaudeLabel label="Claude's view" note={verdictWord(claude.verdict, t.group)} />
              <p className="max-w-[65ch] text-sm">
                {claude.reason || "Its reason was left out because it used a number that is not in the data."}
              </p>
            </>
          ) : (
            <>
              <ClaudeLabel label="Claude's view" />
              <p className="text-sm text-muted">
                <Hatched>n/a</Hatched> {run.claude_status}
              </p>
            </>
          )}
        </div>
      </div>

      <div>
        <p className="text-xs font-semibold tracking-[0.04em] text-muted">The put the wheel would look at</p>
        <dl className="tabular mt-1 grid grid-cols-2 gap-x-4 gap-y-1.5 border-t-2 border-dashed border-perforation pt-2 font-mono text-[0.84375rem] font-medium">
          {lines.map((l) => (
            <div key={l.label} className="min-w-0">
              <dt className="font-sans text-xs font-normal text-muted">{l.label}</dt>
              <dd className="m-0">{l.value ?? <Hatched>n/a</Hatched>}</dd>
            </div>
          ))}
        </dl>
      </div>

      <Disclosure summary={<span className="text-sm font-semibold">Every check</span>}>
        {checks.length === 0 ? (
          <p className="text-[0.8125rem] text-muted">No reasons were recorded.</p>
        ) : (
          <ul className="grid list-disc gap-1 pl-5 text-[0.8125rem]">
            {checks.map((c, i) => (
              <li key={`${i}-${c}`}>{c}</li>
            ))}
          </ul>
        )}
      </Disclosure>

      {t.lists_now.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-semibold tracking-[0.04em] text-muted">Already on</span>
          {t.lists_now.map((l) => (
            <StatusWord key={l}>{LIST_WORDS[l] ?? l}</StatusWord>
          ))}
        </div>
      )}

      <div className="mt-auto grid gap-2">
        {warning && <p className="rounded-xl bg-sunk px-3 py-2 text-[0.8125rem]">{warning}</p>}
        <div className="flex flex-wrap gap-2">
          {t.known_to_research && (
            <Link href={`/stock/${encodeURIComponent(t.symbol)}`} className={PILL}>
              Stock page
            </Link>
          )}
          {target && (
            <Link href={target.href} className={PILL}>
              Add on Universe
            </Link>
          )}
        </div>
        {!target && t.addable.reason_not && (
          <p className="text-[0.8125rem] text-muted">{addSentence(t.addable.reason_not)}</p>
        )}
      </div>
    </Card>
  );
}

/** The weekly check of the names already on a list. Advisory, like the rest of the page: closed, and no action. */
function CurrentNames({ rows }: { rows: CandidateRun["universe"] }) {
  const count = (v: OwnVerdict) => rows.filter((r) => r.verdict === v).length;
  const gaps = rows.filter((r) => r.unmeasured > 0).length;
  const title = `Your current names: ${count("REMOVE")} to remove, ${count("WATCH")} to watch, ${count("KEEP")} to keep`;
  return (
    <Disclosure summary={<span className="text-sm font-semibold">{title}</span>}>
      <div className="grid gap-3 text-[0.8125rem]">
        <p className="text-muted">
          Each name on your watchlist and would-own list, held to the same fixed checks every week. Nothing is changed: edit your lists yourself.
        </p>
        {gaps > 0 && (
          <Note lead={<Hatched>n/a</Hatched>}>
            {`${gaps} of ${rows.length} names ${gaps === 1 ? "has" : "have"} a figure that could not be measured. A missing figure is never a pass, so such a name reads Watch or Remove.`}
          </Note>
        )}
        <ul aria-label="Your current names" className="grid gap-2">
          {rows.map((r) => (
            <li key={r.symbol} className="grid gap-0.5">
              <span className="flex flex-wrap items-center gap-1.5">
                <TickerLink symbol={r.symbol} className="font-bold" />
                <StatusWord tone={r.verdict === "REMOVE" ? "flag" : "neutral"}>{OWN_VERDICT[r.verdict]}</StatusWord>
                {r.kept_by_operator && <StatusWord>You chose to keep it</StatusWord>}
              </span>
              <span className="text-muted">{r.line}</span>
            </li>
          ))}
        </ul>
      </div>
    </Disclosure>
  );
}

function WhereItLooked({ run }: { run: CandidateRun }) {
  const screen = run.screen;
  const dropped = screen ? Object.entries(screen.dropped).sort((a, b) => b[1] - a[1]) : [];
  return (
    <div className="grid gap-3 text-[0.8125rem]">
      <ul className="grid gap-1">
        {run.sources.map((s) => (
          <li key={s.name} className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-semibold">{s.name}</span>
            <StatusWord>{SOURCE_WORDS[s.status]}</StatusWord>
            <span className="tabular text-muted">{s.posts} posts read</span>
            {s.note && <span className="text-muted">{s.note}</span>}
          </li>
        ))}
      </ul>
      {screen ? (
        <div className="grid gap-0.5">
          <p>{`${screen.pool} names on the lists that are not already yours, ${screen.passed} passed on price, size and money traded, ${screen.checked} given the option check this run.`}</p>
          {screen.unread > 0 && <p>{`Options could not be read for ${screen.unread} of them.`}</p>}
          {dropped.length > 0 && <p>{`Left out: ${dropped.map(([why, n]) => `${why} (${n})`).join(", ")}.`}</p>}
        </div>
      ) : (
        <p>
          The market screen did not run <Hatched>n/a</Hatched>
        </p>
      )}
      {run.notes.length > 0 && (
        <ul className="grid list-disc gap-1 pl-5 text-muted">
          {run.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
