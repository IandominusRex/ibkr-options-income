"use client";

import clsx from "clsx";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useBrokerRefresh } from "@/components/portfolio/useBrokerRefresh";
import { Button } from "@/components/ui/Button";

// The quiet round icon of the page refresh. It carries no `title` (hover-only text is invisible on a phone and to
// a keyboard): its label is read aloud always and shown beside the icon while the button has keyboard focus.
const ICON =
  "group inline-flex h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-full text-muted transition-transform duration-[90ms] " +
  "enabled:hover:bg-sunk enabled:hover:text-content motion-safe:enabled:active:scale-[0.98] disabled:cursor-default " +
  "focus-visible:px-3 md:h-9 md:min-w-9";

function Icon({ busy, label }: { busy: boolean; label: string }) {
  return (
    <>
      <RefreshCw size={18} strokeWidth={2.25} aria-hidden="true" className={clsx(busy && "motion-safe:animate-spin")} />
      <span className="sr-only text-xs font-semibold text-content group-focus-visible:not-sr-only">{label}</span>
    </>
  );
}

/** What a refresh that did not land says, in words; a refresh that worked says nothing. */
function problem(
  current: ReturnType<typeof useBrokerRefresh>["current"],
  drainHealthy: boolean,
  error: string | null,
): string | null {
  if (error) return error;
  if (!current) return null;
  if (current.status === "pending") return drainHealthy ? null : "The trading service has not picked up your requests lately.";
  if (current.status === "applied") return null;
  const reason = current.result && typeof current.result.reason === "string" ? current.result.reason : null;
  if (reason === "broker_unavailable") return "The broker is not connected. These figures are the last reading.";
  return "The refresh did not go through. These figures are the last reading.";
}

function BrokerRefresh({ className }: { className?: string }) {
  const { refresh, inFlight, current, error, drainHealthy } = useBrokerRefresh("all");
  const said = problem(current, drainHealthy, error);
  return (
    <span className={clsx("inline-flex items-center gap-1", className)}>
      {said && (
        <span role={error ? "alert" : "status"} className="max-w-[16rem] text-right text-[0.8125rem] leading-tight text-muted">
          {said}
        </span>
      )}
      {/* Asking IBKR for fresh data is a labelled secondary button, never lime: it decides nothing. */}
      <Button variant="secondary" aria-busy={inFlight} disabled={inFlight} onClick={refresh} className="shrink-0 whitespace-nowrap">
        <RefreshCw size={16} strokeWidth={2.25} aria-hidden="true" className={clsx(inFlight && "motion-safe:animate-spin")} />
        {inFlight ? "Updating" : "Update from IBKR"}
      </Button>
    </span>
  );
}

function PageRefresh({ label, className }: { label: string; className?: string }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  function refetch() {
    setBusy(true);
    // Every query the page holds is asked for again; it resolves once they have all answered.
    void qc.invalidateQueries().finally(() => setBusy(false));
  }
  return (
    <button type="button" aria-busy={busy} disabled={busy} onClick={refetch} className={clsx(ICON, className)}>
      <Icon busy={busy} label={label} />
    </button>
  );
}

/**
 * Refresh has two meanings, and two looks (web/DESIGN.md Components → Refresh).
 *
 * - `scope="page"` (Stock, News, Trades, Activity): the quiet round icon with the circular arrow, 44px on a
 *   phone, that spins while it works. Nothing is sent; every query the page holds is asked for again. Its
 *   `label` is its accessible name and shows beside the icon while it has focus.
 * - `scope="broker"` (Home, a position's page): the secondary button "Update from IBKR" (it takes no `label`):
 *   sends the `refresh` command, which reads the live
 *   positions and account from the broker and stores one snapshot, then asks for every query on the
 *   page again. If the broker is not connected or the trading service is down it says so beside the
 *   button, and the page keeps the last reading.
 *
 * Neither creates a candidate, an approval or an order. Neither is ever lime: lime means act, and
 * a refresh decides nothing.
 */
export function RefreshButton({
  scope = "page",
  label = "Refresh",
  className,
}: {
  scope?: "broker" | "page";
  label?: string;
  className?: string;
}) {
  return scope === "broker" ? <BrokerRefresh className={className} /> : <PageRefresh label={label} className={className} />;
}
