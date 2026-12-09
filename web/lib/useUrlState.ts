"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

/** A plausible ticker (spec 2026-12-09 section 6.11). */
export const SYMBOL = /^[A-Z0-9.\-]{1,10}$/;

/**
 * One piece of a page's state kept in the address, so Back (and a reload, and the trail) returns to
 * it. It generalises useViewParam: `allowed` is a list of values, or a pattern a value is read
 * upper-cased against (SYMBOL). A missing value, one off the list or one the pattern refuses reads as
 * `fallback`. Setting writes with router.replace, never push, so a filter never fills the history
 * (the trail replaces its top entry); setting the fallback, or "", removes the parameter. Every other
 * parameter is kept. A page using this must render inside <Suspense> (Next's useSearchParams rule).
 */
export function useUrlState<T extends string>(
  key: string,
  allowed: readonly T[] | RegExp,
  fallback: T,
): [T, (value: T) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get(key) ?? "";
  let value: T = fallback;
  if (allowed instanceof RegExp) {
    const upper = raw.trim().toUpperCase();
    if (upper !== "" && allowed.test(upper)) value = upper as T;
  } else if ((allowed as readonly string[]).includes(raw)) {
    value = raw as T;
  }

  const set = useCallback(
    (v: T) => {
      const next = new URLSearchParams(params.toString());
      if (v === fallback || v === "") next.delete(key);
      else next.set(key, v);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [params, router, pathname, key, fallback],
  );

  return [value, set];
}
