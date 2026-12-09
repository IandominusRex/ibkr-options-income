"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ChevronRight, Search } from "lucide-react";
import { BotCard } from "@/components/shell/BotCard";
import { SystemStatusCard } from "@/components/shell/SystemStatusCard";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { Card } from "@/components/ui/Card";
import { TargetCard } from "@/features/more/TargetCard";
import { openSearch } from "@/lib/search";

type Row = { href: string; label: string; sub: string };

const LOOK_UP: Row[] = [
  { href: "/research", label: "Research", sub: "Value book candidates, names you follow and sectors" },
  { href: "/research/universe", label: "Universe", sub: "The names the scan covers; edit would-own and watchlist" },
  { href: "/research/candidates", label: "Weekly candidates", sub: "Names worth a look this week, from the weekly scan" },
  { href: "/news", label: "News", sub: "Feed, calendar and ticker briefs" },
];

const RECORDS: Row[] = [
  { href: "/activity?view=ledger", label: "Ledger", sub: "Broker trades and per-ticker roll-ups" },
  { href: "/ledger/import", label: "Import a statement", sub: "Upload an IBKR activity CSV" },
];

const LEARN: Row[] = [
  { href: "/explain", label: "How it works", sub: "The system in plain English, and where to see it" },
  { href: "/more/claude", label: "What Claude knows", sub: "The market picture and what each Claude call reads" },
];

/** A small muted heading over one group of rows (web/DESIGN.md Surfaces, More). */
function Group({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section className="mt-6" aria-labelledby={id}>
      <h2 id={id} className="mb-2 text-[0.8125rem] font-semibold text-muted">
        {title}
      </h2>
      {children}
    </section>
  );
}

function LinkRow({ row }: { row: Row }) {
  return (
    <li className="border-t border-border first:border-t-0">
      <Link href={row.href} className="flex items-center justify-between gap-3 py-3">
        <span>
          <span className="block font-bold">{row.label}</span>
          <span className="block text-[0.8125rem] text-muted">{row.sub}</span>
        </span>
        <ChevronRight aria-hidden="true" size={18} className="text-muted" />
      </Link>
    </li>
  );
}

export default function MorePage() {
  return (
    <div className="mx-auto max-w-[720px] px-4 py-6 md:px-7">
      <h1 className="text-2xl font-extrabold tracking-[-0.015em]">More</h1>

      <Group id="more-look-up" title="Look things up">
        <Card as="div">
          <ul>
            <li>
              <button type="button" onClick={openSearch} className="flex w-full items-center justify-between gap-3 py-3 text-left">
                <span>
                  <span className="block font-bold">Search</span>
                  <span className="block text-[0.8125rem] text-muted">A ticker, a company or a page</span>
                </span>
                <Search aria-hidden="true" size={18} className="text-muted" />
              </button>
            </li>
            {LOOK_UP.map((row) => (
              <LinkRow key={row.label} row={row} />
            ))}
          </ul>
        </Card>
      </Group>

      <Group id="more-records" title="Records">
        <Card as="div">
          <ul>
            {RECORDS.map((row) => (
              <LinkRow key={row.label} row={row} />
            ))}
          </ul>
        </Card>
      </Group>

      <Group id="more-learn" title="Learn">
        <Card as="div">
          <ul>
            {LEARN.map((row) => (
              <LinkRow key={row.label} row={row} />
            ))}
          </ul>
        </Card>
      </Group>

      <Group id="more-bot" title="Bot">
        <BotCard />
      </Group>

      <Group id="more-settings" title="Settings">
        <Card>
          <h3 className="text-[1.0625rem] font-bold">Theme</h3>
          <p className="mt-1 text-sm text-muted">Light is the default. Follow OS switches with your device.</p>
          <div className="mt-3">
            <ThemeToggle />
          </div>
        </Card>

        <TargetCard />
      </Group>

      <Group id="more-system" title="System">
        <section aria-label="System status">
          <SystemStatusCard />
        </section>

        {/* The chart library's licence asks for a link to tradingview.com somewhere users can reach;
            the chart's own logo is off so it never sits on the line. */}
        <Card className="mt-4" as="section" aria-labelledby="credits-title">
          <h3 id="credits-title" className="text-[1.0625rem] font-bold">
            Credits
          </h3>
          <p className="mt-1 text-sm text-muted">
            Charts are drawn with Lightweight Charts, made by{" "}
            <a
              href="https://www.tradingview.com/"
              target="_blank"
              rel="noopener noreferrer"
              className="font-semibold text-content underline underline-offset-2"
            >
              TradingView<span className="sr-only"> (opens in a new tab)</span>
            </a>
            .
          </p>
        </Card>
      </Group>
    </div>
  );
}
