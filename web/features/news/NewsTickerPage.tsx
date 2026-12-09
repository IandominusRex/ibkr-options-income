"use client";

import { PageHeader } from "@/components/ui/PageHeader";
import { PageTrail } from "@/components/nav/BackLink";
import { NameLinks } from "@/components/nav/NameLinks";
import { RefreshButton } from "@/components/shell/RefreshButton";
import { BriefRequest } from "@/components/news/BriefRequest";
import { NewsTicker } from "@/components/news/NewsTicker";

/**
 * One name's news (web overhaul Part 7): the Stock and Research frame with a back link to News, the
 * ticker as the title, then the name's other pages (NameLinks, News current), the brief request and Refresh. The body
 * (`components/news/NewsTicker`) reads; the brief request is the page's one write, a `news_brief`
 * command the news process drains (unchanged).
 */
export function NewsTickerPage({ symbol }: { symbol: string }) {
  const sym = symbol.toUpperCase();
  return (
    <div className="mx-auto max-w-[1200px] px-4 py-3 md:px-7 md:py-4">
      <PageHeader
        back={<PageTrail />}
        title={sym}
        dek="The latest brief on this name, its notes and the stories the news service grouped."
        actions={<RefreshButton label={`Refresh ${sym} news`} />}
      />
      <div className="mt-3">
        <NameLinks symbol={sym} current="news" />
      </div>
      <div className="mt-4">
        <BriefRequest symbol={sym} />
      </div>
      <div className="mt-6 grid min-w-0 max-w-[820px] grid-cols-1 gap-4">
        <NewsTicker symbol={sym} />
      </div>
    </div>
  );
}
