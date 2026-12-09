"use client";

import clsx from "clsx";
import { Caption } from "@/components/ui/Caption";
import { Card } from "@/components/ui/Card";
import { StatusWord } from "@/components/ui/StatusWord";
import { Term } from "@/components/ui/Term";
import { PROTECTION_WORDS, protectionState, shortDay, useScoreboard, type Protection, type ProtectionGroup } from "./scoreboard";

const CAPTION: Record<ProtectionGroup, string> = {
  limit:
    "Rules that can make a new trade smaller, or refuse it. Active: stepping in. Recording only: measuring what it would do, changing nothing. Off: neither.",
  extra: "Off unless you turn them on. They add risk rather than limit it.",
};

/** One switch: its console name as a Term, its state as a word, and when it last acted. */
function Item({ p }: { p: Protection }) {
  const words = PROTECTION_WORDS[p.name];
  const day = shortDay(p.last_fired);
  return (
    <li className="border-b border-border py-1.5 last:border-b-0">
      <div className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 flex-1 basis-0 text-sm font-semibold">
          {words ? <Term slug={words.slug}>{words.label}</Term> : p.name}
        </span>
        <StatusWord>{protectionState(p)}</StatusWord>
      </div>
      {words ? (
        <p className={clsx("mt-0.5 text-[0.8125rem]", day ? "text-content" : "text-muted")}>
          {day ? `${words.acted} ${day}` : words.never}
        </p>
      ) : (
        <p className="mt-0.5 text-[0.8125rem] text-muted">No plain-English description yet</p>
      )}
    </li>
  );
}

function Group({ id, title, group, items }: { id: string; title: string; group: ProtectionGroup; items: Protection[] }) {
  if (items.length === 0) return null;
  return (
    <Card aria-labelledby={id} className="mt-4">
      <h2 id={id} className="text-[1.0625rem] font-bold">
        {title}
      </h2>
      <Caption>{CAPTION[group]}</Caption>
      <ul className="mt-2 grid gap-x-6 sm:grid-cols-2">
        {items.map((p) => (
          <Item key={p.name} p={p} />
        ))}
      </ul>
    </Card>
  );
}

/**
 * The risk switches and when each last acted (Run 2 foundations Task 15; split in two in web
 * wayfinding Section F, spec 2026-12-09 section 8.4): "Risk limits" for what can make a trade
 * smaller or refuse it, "Extra-risk features" for the two that add risk when on (the 3x-fund puts
 * and the leveraged entry signal). The split is by name in the web mapping (`PROTECTION_WORDS`); a
 * name it does not know is listed under Risk limits, raw, with a note. Read-only, from the same
 * GET /scoreboard the comparison card reads, and the slow brake's share comes from its own value.
 */
export function ProtectionStrip() {
  const { data } = useScoreboard();
  const items = data?.protections ?? [];
  if (!data || items.length === 0) return null;
  const extra = items.filter((p) => PROTECTION_WORDS[p.name]?.group === "extra");
  const limits = items.filter((p) => PROTECTION_WORDS[p.name]?.group !== "extra");
  return (
    <>
      <Group id="risk-limits-title" title="Risk limits" group="limit" items={limits} />
      <Group id="extra-risk-title" title="Extra-risk features" group="extra" items={extra} />
    </>
  );
}
