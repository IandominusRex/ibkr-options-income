"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { StatusWord } from "@/components/ui/StatusWord";
import { openBotSheet } from "@/lib/bot";
import { openSearch } from "@/lib/search";
import { useControls } from "./BotCard";

/** The bot's state in words, as a chip that opens Bot controls: "Running · paper", or "Wheel halted" as a flag word. */
function BotChip() {
  const { data, isError } = useControls();
  if (isError && !data) return <span className="px-2 text-[0.8125rem] text-muted">Bot status unknown</span>;
  if (!data) {
    // Holds the chip's place so nothing jumps when the controls answer.
    return <div role="status" aria-busy="true" aria-label="Loading bot status" className="h-6 w-28 rounded-[6px] bg-sunk" />;
  }
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      onClick={openBotSheet}
      className="inline-flex min-h-11 items-center rounded-lg px-1"
    >
      {data.halted ? <StatusWord tone="flag">Wheel halted</StatusWord> : <StatusWord>{`Running · ${data.mode}`}</StatusWord>}
    </button>
  );
}

/**
 * The phone's top bar (below 768px; the rail holds all of this from 768px): the wordmark as a link
 * home, a 44px search button that opens the one palette, and the bot's state. No page title: each
 * page names itself. Not a banner landmark: the rail is the console's navigation, and the halted
 * banner (a role="alert") sits directly under this bar.
 */
export function TopBar() {
  return (
    <header role="presentation" className="shrink-0 border-b border-border bg-surface pt-[env(safe-area-inset-top)] md:hidden">
      <div className="flex h-12 items-center justify-between gap-2 pl-4 pr-2">
        <Link href="/" className="text-[0.9375rem] font-extrabold">
          IBKR Income
        </Link>
        <div className="flex items-center gap-1">
          <BotChip />
          <button
            type="button"
            aria-label="Search"
            onClick={openSearch}
            className="inline-flex size-11 items-center justify-center rounded-lg text-muted hover:text-content"
          >
            <Search aria-hidden="true" size={20} strokeWidth={2} />
          </button>
        </div>
      </div>
    </header>
  );
}
