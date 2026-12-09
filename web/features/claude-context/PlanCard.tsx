import clsx from "clsx";
import { TickerLink } from "@/components/nav/links";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { FigureLines, type FigureRow } from "./FigureLines";
import { etLabel, shortDay } from "./format";
import { causePhrase, level, seconds, stanceWords, unreadWord, untilWords, usd, weekdayDay } from "./plan";
import { usePlan } from "./useClaudeContext";
import type { Plan, PlanCheck, PlanItem } from "./types";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** A value Python has no figure for: hatched, never blank and never zero. */
function Na() {
  return <span className="hatch px-1 text-unknown">n/a</span>;
}

function known(text: string | null): FigureRow["value"] {
  return text ?? "n/a";
}

function Item({ item }: { item: PlanItem }) {
  const f = item.falsifier;
  return (
    <li className="border-t border-border py-2.5 first:border-t-0">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <h3 className="text-sm font-bold">
          <TickerLink symbol={item.symbol} />
        </h3>
        <p className="text-sm font-semibold">{stanceWords(item)}</p>
      </div>
      <p className="mt-0.5 text-[0.8125rem] text-muted">{untilWords(item)}</p>
      <p className="mt-0.5 text-[0.8125rem] text-muted">
        {f ? `Wrong if ${f.key} is ${f.direction} ${level(f.level)}` : <>Wrong if: <Na /></>}
      </p>
    </li>
  );
}

const STATE_WORD = { fired: "Fired", held: "Held", unmeasured: "Not measured" } as const;

function FalsifierState({ state }: { state: string }) {
  if (state === "fired") return <StatusWord tone="flag">Fired</StatusWord>;
  if (state === "held") return <StatusWord tone="neutral">{STATE_WORD.held}</StatusWord>;
  return (
    <span className="hatch whitespace-nowrap rounded-[6px] px-2 py-px text-xs font-semibold tracking-[0.04em] text-unknown">
      {STATE_WORD.unmeasured}
    </span>
  );
}

function Check({ check }: { check: PlanCheck | null | undefined }) {
  return (
    <section aria-labelledby="plan-check-title" className="mt-4 border-t border-border pt-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h3 id="plan-check-title" className="text-sm font-bold">
          The 08:45 check
        </h3>
        <span className="text-[0.8125rem] text-muted">{check ? etLabel(check.at) : <Na />}</span>
      </div>
      {!check ? (
        <p className="mt-1 text-sm">No check has run for this day.</p>
      ) : (
        <>
          {(check.flags ?? []).length === 0 ? (
            <p className="mt-1 text-sm">No flag was raised.</p>
          ) : (
            <ul aria-label="Flags raised" className="mt-1">
              {(check.flags ?? []).map((f, i) => (
                <li key={i} className="border-t border-border py-1.5 first:border-t-0">
                  <p className="text-sm font-semibold">
                    {f.symbol ?? "Plan"}: {f.cause.replace(/_/g, " ")}
                  </p>
                  <p className="break-words text-[0.8125rem] text-muted">{f.detail}</p>
                </li>
              ))}
            </ul>
          )}
          {(check.falsifiers ?? []).length > 0 && (
            <ul aria-label="Falsifiers checked" className="mt-2">
              {(check.falsifiers ?? []).map((f, i) => (
                <li
                  key={i}
                  className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-border py-1.5 first:border-t-0"
                >
                  <span className="min-w-0 break-words text-[0.8125rem]">
                    {f.symbol ?? "Thesis"}: {f.key} {f.direction} {level(f.level)}
                  </span>
                  <FalsifierState state={f.state} />
                </li>
              ))}
            </ul>
          )}
          {(check.unmeasured ?? []).length > 0 && (
            <p className="mt-1 text-[0.8125rem] text-muted">
              Could not read: {(check.unmeasured ?? []).map(unreadWord).join(", ")}
            </p>
          )}
        </>
      )}
    </section>
  );
}

function Strip({ days }: { days: Plan["days"] }) {
  const list = days ?? [];
  const plans = list.filter((d) => d.state === "plan").length;
  return (
    <section aria-labelledby="plan-strip-title" className="mt-4 border-t border-border pt-3">
      <h3 id="plan-strip-title" className="text-sm font-bold">
        Days with a plan
      </h3>
      <ul aria-label="The last 20 plan days" className="mt-2 grid grid-cols-20 gap-[3px]">
        {list.map((d) => {
          const label = `${shortDay(d.day)}: ${d.state === "plan" ? "plan" : `no plan, ${causePhrase(d.cause)}`}`;
          return (
            <li
              key={d.day}
              title={label}
              className={clsx(
                "h-6 rounded-[4px] border border-unknown",
                d.state === "plan" ? "bg-content" : "hatch bg-sunk",
              )}
            >
              <span className="sr-only">{label}</span>
            </li>
          );
        })}
      </ul>
      <div className="mt-1 flex justify-between text-xs text-muted">
        <span>{list.length ? shortDay(list[0].day) : ""}</span>
        <span>{list.length ? shortDay(list[list.length - 1].day) : ""}</span>
      </div>
      <p className="mt-1 text-[0.8125rem] text-muted">
        Solid: a plan. Hatched: none, so the deterministic system ran the day on its own.
      </p>
      <p className="mt-0.5 text-sm">
        A plan on {plans} of the last {list.length} days.
      </p>
    </section>
  );
}

function Body({ plan }: { plan: Plan }) {
  const brief = plan.brief;
  const items = plan.items ?? [];
  const a = plan.availability;
  const noSession = a.sessions === 0;
  const count = (n: number) => (noSession ? "n/a" : String(n));
  return (
    <>
      {!plan.enabled && (
        <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <StatusWord tone="flag">The Mastermind is off</StatusWord>
          <span>No brief is scheduled, so every day reads as having no plan.</span>
        </div>
      )}
      {plan.state === "plan" ? (
        <div className="mt-3">
          <p className="text-sm font-bold">Plan in place</p>
          {plan.thesis && (
            <p className="mt-1 text-sm">
              <span className="text-[0.8125rem] font-semibold text-muted">Claude&apos;s thesis </span>
              {plan.thesis}
            </p>
          )}
          {plan.regime_read && (
            <p className="mt-1 text-[0.8125rem] text-muted">
              Claude reads the regime as {plan.regime_read}
              {plan.would_ease === true ? " and would ease a blocked lot." : "."}
            </p>
          )}
          <FigureLines
            label="The brief"
            rows={[
              { label: "Model", value: brief ? `${brief.model}, ${brief.effort}` : "n/a", unknown: !brief },
              { label: "Written", value: brief ? etLabel(brief.created_at) : "n/a", unknown: !brief },
              {
                label: "Took",
                value: known(brief ? seconds(brief.latency_ms) : null),
                unknown: !brief || seconds(brief.latency_ms) === null,
              },
              {
                label: "Cost",
                value: known(brief ? usd(brief.cost_usd) : null),
                unknown: !brief || usd(brief.cost_usd) === null,
              },
            ]}
          />
          <ul aria-label="Plan items" className="mt-3">
            {items.map((i) => (
              <Item key={i.symbol} item={i} />
            ))}
          </ul>
          {items.length === 0 && <p className="mt-2 text-sm">The brief named no name.</p>}
        </div>
      ) : (
        plan.enabled && (
          <div className="mt-3">
            <p className="text-sm font-bold">No plan for this day</p>
            <p className="mt-1 text-sm">{cap(causePhrase(plan.cause))}.</p>
            <p className="mt-0.5 text-sm text-muted">The deterministic system runs the day on its own.</p>
          </div>
        )
      )}
      <Check check={plan.check} />
      <section aria-labelledby="plan-avail-title" className="mt-4 border-t border-border pt-3">
        <h3 id="plan-avail-title" className="text-sm font-bold">
          Where the plan would bind
        </h3>
        <p className="mt-1 text-[0.8125rem] text-muted">
          The last 20 sessions with a put queued. Its cap is logged beside each put; it is not applied while its rung is
          R0.
        </p>
        <FigureLines
          label="Where the plan would have cut a lot"
          rows={[
            { label: "Sessions with a put queued", value: count(a.sessions), unknown: noSession },
            { label: "Puts considered", value: count(a.rows), unknown: noSession },
            { label: "Puts the plan would have cut below the review", value: count(a.would_bind), unknown: noSession },
            {
              label: "of them where the review had not cut",
              value: count(a.would_bind_without_review),
              unknown: noSession,
            },
          ]}
        />
      </section>
      <Strip days={plan.days} />
    </>
  );
}

/** The Mastermind's plan for the session, read from the brief, the 08:45 check and the plan log. */
export function PlanCard() {
  const { data, isError, isPending } = usePlan();
  return (
    <Card aria-labelledby="plan-title">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 id="plan-title" className="text-[1.0625rem] font-bold">
          Today&apos;s plan
        </h2>
        {data && <span className="text-[0.8125rem] font-semibold text-muted">{weekdayDay(data.day)}</span>}
      </div>
      <p className="mt-1 text-[0.8125rem] text-muted">
        Claude&apos;s brief for the next session, one stance per name. The review of a new put may read it. In paper, that
        review can lower how many contracts are sent automatically, never raise it.
      </p>
      {isPending ? (
        <div role="status" aria-label="Loading today's plan" aria-busy="true" className="mt-3 grid gap-2">
          <div className="h-4 w-40 rounded-md bg-sunk" />
          <div className="h-24 w-full rounded-xl bg-sunk" />
        </div>
      ) : isError || !data ? (
        <p className="mt-2 text-sm">Could not load today&apos;s plan. The rest of the page is unaffected.</p>
      ) : (
        <Body plan={data} />
      )}
    </Card>
  );
}
