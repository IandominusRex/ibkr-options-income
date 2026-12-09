"use client";

import clsx from "clsx";
import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useHydrated } from "@/lib/useHydrated";
import { type Crumb, fallbackFor, pathOf } from "@/lib/where";
import { Breadcrumb } from "./Breadcrumb";
import { mayUseHistory } from "./click";
import { type Aligned, useTrail } from "./NavTrail";

/**
 * Where Back goes from this page: the trail's entry under this page once the page is the top of the
 * trail (after hydration), else the section parent of spec 6.1. `underTop` says the target is
 * provably the page the browser's own history holds just before this one (a pushed visit; see
 * NavTrail's `aligned`), so history may stand in for the link.
 */
export function useBackTarget(): { target: Crumb | null; underTop: boolean; aligned: Aligned | null } {
  const { trail, aligned } = useTrail();
  const pathname = usePathname();
  const hydrated = useHydrated();
  const top = trail[trail.length - 1];
  if (hydrated && trail.length >= 2 && top && pathOf(top.href) === pathname) {
    return { target: trail[trail.length - 2], underTop: aligned !== null, aligned };
  }
  return { target: fallbackFor(pathname), underTop: false, aligned: null };
}

const BACK =
  "inline-flex min-h-11 items-center gap-1 text-[0.8125rem] font-semibold text-content underline-offset-2 hover:underline md:min-h-8";

/**
 * "Back to <where you were>". A real link (a new tab works); a plain click goes back through the
 * browser's history only when that is provably the same page (so scroll and the page's own state come
 * back with it), and follows the link otherwise. Nothing on a top-level destination.
 */
export function BackLink({ className }: { className?: string }) {
  const router = useRouter();
  const { target, underTop, aligned } = useBackTarget();
  if (!target) return null;
  return (
    <Link
      href={target.href}
      className={clsx(BACK, className)}
      onClick={(e) => {
        if (underTop && mayUseHistory(e, aligned)) {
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
