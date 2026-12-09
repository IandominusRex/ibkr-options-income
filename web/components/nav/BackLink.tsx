"use client";

import clsx from "clsx";
import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useHydrated } from "@/lib/useHydrated";
import { type Crumb, fallbackFor, pathOf } from "@/lib/where";
import { Breadcrumb } from "./Breadcrumb";
import { isPlainClick } from "./click";
import { useTrail } from "./NavTrail";

/**
 * Where Back goes from this page: the trail's entry under this page once the page is the top of the
 * trail (after hydration), else the section parent of spec 6.1. `underTop` says the target is the
 * page the browser's own history holds just before this one.
 */
export function useBackTarget(): { target: Crumb | null; underTop: boolean } {
  const { trail } = useTrail();
  const pathname = usePathname();
  const hydrated = useHydrated();
  const top = trail[trail.length - 1];
  if (hydrated && trail.length >= 2 && top && pathOf(top.href) === pathname) {
    return { target: trail[trail.length - 2], underTop: true };
  }
  return { target: fallbackFor(pathname), underTop: false };
}

const BACK =
  "inline-flex min-h-11 items-center gap-1 text-[0.8125rem] font-semibold text-content underline-offset-2 hover:underline md:min-h-8";

/**
 * "Back to <where you were>". A real link (a new tab works); a plain click on the page just before
 * this one in the trail goes back through the browser's history, so scroll and the page's own state
 * come back with it. Nothing on a top-level destination.
 */
export function BackLink({ className }: { className?: string }) {
  const router = useRouter();
  const { target, underTop } = useBackTarget();
  if (!target) return null;
  return (
    <Link
      href={target.href}
      className={clsx(BACK, className)}
      onClick={(e) => {
        if (underTop && isPlainClick(e)) {
          e.preventDefault();
          router.back();
        }
      }}
    >
      <ChevronLeft size={16} aria-hidden="true" />
      Back to {target.label}
    </Link>
  );
}

/** The page's way back: the BackLink everywhere, and from 768px the breadcrumb beside it. */
export function PageTrail({ className }: { className?: string }) {
  return (
    <div className={clsx("flex flex-wrap items-center gap-x-4", className)}>
      <BackLink />
      <Breadcrumb />
    </div>
  );
}
