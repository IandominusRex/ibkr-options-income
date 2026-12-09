"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageTrail } from "@/components/nav/BackLink";
import { TEXT_LINK } from "@/components/nav/links";
import type { ControlsResponse } from "@/components/options/types";
import { UniverseList } from "@/components/universe/UniverseList";
import type { UniverseResponse } from "@/components/universe/types";
import { apiFetch } from "@/lib/api";
import { SYMBOL, useUrlState } from "@/lib/useUrlState";

const ADD_LISTS = ["watchlist", "would_own"] as const;

/**
 * Universe (web overhaul Part 6): a back link to Research, the title and one line on what can be changed
 * here, then one card per list, two columns from 1024px. Would own and Watchlist take add and remove
 * through `components/universe` (a would-own add confirms first, naming the put and the assignment); the
 * other two lists are set in config/universe.yaml and say so. `sectors` stays file-only.
 *
 * `?add=SYM&list=watchlist|would_own` (from the Weekly candidates page) only fills that list's add field,
 * focuses it and scrolls it into view: nothing is picked or sent, so every add still goes through the
 * field's own hits and, for Would own, its confirmation. A junk value in either parameter is ignored.
 */
export function UniversePage() {
  const [add] = useUrlState<string>("add", SYMBOL, "");
  const [addList] = useUrlState<(typeof ADD_LISTS)[number]>("list", ADD_LISTS, "watchlist");
  const { data, isError } = useQuery({
    queryKey: ["universe"],
    queryFn: () => apiFetch<UniverseResponse>("/universe"),
  });

  // Defaults to healthy while loading, so an unloaded drain is never reported as dead.
  const { data: controls } = useQuery({
    queryKey: ["options", "controls"],
    queryFn: () => apiFetch<ControlsResponse>("/options/controls"),
    placeholderData: (prev) => prev,
    refetchInterval: 30_000,
  });
  const drainHealthy = controls?.drain_healthy ?? true;

  let body;
  if (!data && isError) {
    body = <p className="mt-4 text-sm">The universe could not be loaded right now.</p>;
  } else if (!data) {
    body = (
      <div role="status" aria-busy="true" aria-label="Loading the universe" className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="h-48 rounded-[18px] bg-surface" />
        <div className="h-48 rounded-[18px] bg-surface" />
      </div>
    );
  } else {
    // The names being wheeled now tell the two would-own tiers apart: Wheeling or Dip-watch.
    const activelyWheeling = new Set(
      (data.lists.find((list) => list.name === "actively_wheeling")?.entries ?? []).map((entry) => entry.symbol),
    );
    body = (
      <div className="mt-4 grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        {data.lists.map((list) => (
          <UniverseList
            key={list.name}
            list={list}
            sectors={data.sectors}
            strikeBands={data.strike_bands}
            drainHealthy={drainHealthy}
            activelyWheeling={activelyWheeling}
            initialTerm={add && list.name === addList ? add : undefined}
          />
        ))}
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-3 md:px-7 md:py-4">
      <PageHeader
        back={<PageTrail />}
        title="Universe"
        dek="The names the scan covers. Would own and Watchlist take add and remove here; Indexes and Actively wheeling are set in config/universe.yaml."
      />
      <p className="mt-2 text-sm text-muted">
        New names to consider:{" "}
        <Link href="/research/candidates" className={TEXT_LINK}>
          Weekly candidates
        </Link>
      </p>
      {body}
    </div>
  );
}
