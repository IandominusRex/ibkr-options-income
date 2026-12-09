"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV, phoneActiveKey } from "@/lib/nav";
import { usePendingCount } from "./Rail";

export function TabBar() {
  const current = phoneActiveKey(usePathname());
  const pending = usePendingCount();
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-40 flex justify-around border-t border-border bg-surface px-1.5 pt-2 pb-[max(env(safe-area-inset-bottom),12px)] md:hidden"
    >
      {NAV.filter((n) => n.phone).map((item) => {
        const on = item.key === current;
        const Icon = item.icon;
        const badge = item.key === "trades" && pending !== null && pending > 0 ? pending : null;
        return (
          <Link
            key={item.key}
            href={item.href}
            aria-current={on ? "page" : undefined}
            aria-label={badge !== null ? `${item.label}, ${badge} waiting` : undefined}
            className={clsx(
              "flex min-h-11 min-w-14 flex-col items-center justify-center gap-0.5 text-xs",
              on ? "font-bold text-content" : "text-muted",
            )}
          >
            <span className="relative">
              <Icon aria-hidden="true" size={20} strokeWidth={on ? 2.4 : 2} />
              {badge !== null && (
                <span
                  aria-hidden="true"
                  className="tabular absolute -top-1.5 left-3 rounded-full bg-primary px-[6px] text-[11px] font-bold leading-4 text-on-primary"
                >
                  {badge}
                </span>
              )}
            </span>
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
