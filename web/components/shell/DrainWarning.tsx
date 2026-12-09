"use client";

import { relativeAge } from "@/lib/format";

/**
 * The "has not picked up your requests" line that sits beside the halt and autonomy controls wherever they
 * render: in the shell's bot sheet and on Trades (`components/shell/BotSheet.tsx`). Shared so the
 * two surfaces cannot drift apart. The caller renders it only when `drain_healthy` is false.
 */
export function DrainWarning({ lastSeen }: { lastSeen: string | null }) {
  return (
    <p
      className="rounded-xl bg-flag px-3 py-2.5 text-[0.8125rem] text-on-flag"
      data-testid="drain-dead-warning"
    >
      The trading service has not picked up your requests lately
      {lastSeen ? ` (last seen ${relativeAge(lastSeen)})` : " (it has never run)"}
      . A tap below is queued and will not be applied until the service is back.
    </p>
  );
}
