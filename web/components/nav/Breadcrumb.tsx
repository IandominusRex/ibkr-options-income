"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useHydrated } from "@/lib/useHydrated";
import { pathOf } from "@/lib/where";
import { mayUseHistory } from "./click";
import { useTrail } from "./NavTrail";

export const CRUMBS_SHOWN = 4;

/**
 * The trail as a path, from 768px up: earlier pages as links, this page last and not a link, at most
 * four with an ellipsis for older ones. Nothing until the trail holds a page before this one.
 */
export function Breadcrumb() {
  const { trail, aligned } = useTrail();
  const pathname = usePathname();
  const router = useRouter();
  const hydrated = useHydrated();
  const top = trail[trail.length - 1];
  if (!hydrated || trail.length < 2 || !top || pathOf(top.href) !== pathname) return null;
  const shown = trail.slice(-CRUMBS_SHOWN);
  const older = trail.length > CRUMBS_SHOWN;
  return (
    <nav aria-label="Breadcrumb" className="hidden md:block">
      <ol className="flex flex-wrap items-center gap-x-1 text-[0.8125rem] text-muted">
        {older && (
          <li className="flex items-center">
            <span aria-hidden="true">…</span>
            <span className="sr-only">Earlier pages</span>
          </li>
        )}
        {shown.map((c, i) => {
          const last = i === shown.length - 1;
          const underTop = i === shown.length - 2;
          return (
            <li key={c.href} className="flex items-center gap-1">
              {(i > 0 || older) && <ChevronRight size={14} aria-hidden="true" />}
              {last ? (
                <span aria-current="page" className="font-semibold text-content">
                  {c.label}
                </span>
              ) : (
                <Link
                  href={c.href}
                  className="inline-flex min-h-8 items-center font-semibold text-content underline underline-offset-2"
                  onClick={(e) => {
                    if (underTop && mayUseHistory(e, aligned)) {
                      e.preventDefault();
                      router.back();
                    }
                  }}
                >
                  {c.label}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
