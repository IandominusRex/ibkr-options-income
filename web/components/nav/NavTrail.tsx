"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { TRAIL_KEY, isPushStep, readTrail, refineTop, stepTrail } from "@/lib/trail";
import { type Crumb, labelFor } from "@/lib/where";

/**
 * Set only when the trail's second-from-top entry is provably the browser's previous history entry:
 * `len` is `window.history.length` right after the visit. Null everywhere else.
 */
export type Aligned = { len: number };

type TrailValue = { trail: Crumb[]; aligned: Aligned | null; refine: (pathname: string, label: string) => void };

const TrailContext = createContext<TrailValue>({ trail: [], aligned: null, refine: () => {} });

const WIDE = "(min-width: 768px)";

function load(): Crumb[] {
  try {
    return readTrail(window.sessionStorage.getItem(TRAIL_KEY));
  } catch {
    return [];
  }
}

/** True when the browser says this document is a fresh load by address (not a reload or a history return). */
function freshLoad(): boolean {
  try {
    const entry = performance.getEntriesByType?.("navigation")[0] as PerformanceNavigationTiming | undefined;
    return entry?.type === "navigate";
  } catch {
    return false;
  }
}

function save(trail: Crumb[]): void {
  try {
    window.sessionStorage.setItem(TRAIL_KEY, JSON.stringify(trail));
  } catch {
    // Storage full or refused (a private window): the trail still works for this page's life.
  }
}

/** Watches the route and reports each new address. In its own Suspense boundary (useSearchParams). */
function Watcher({ onVisit }: { onVisit: (href: string) => void }) {
  const pathname = usePathname();
  const params = useSearchParams();
  const qs = params.toString();
  const href = qs ? `${pathname}?${qs}` : pathname;
  useEffect(() => {
    onVisit(href);
  }, [href, onVisit]);
  return null;
}

/**
 * The trail of pages this tab has visited (lib/trail.ts), kept in sessionStorage under "trail" and
 * mounted once in the root layout. The server render and the first paint have an empty trail; the
 * first effect reads storage, so nothing differs at hydration. It never navigates: BackLink and
 * Breadcrumb read it, and pages name themselves with useCrumb.
 */
export function NavTrailProvider({ children }: { children: ReactNode }) {
  const [trail, setTrail] = useState<Crumb[]>([]);
  const [aligned, setAligned] = useState<Aligned | null>(null);
  // The trail as of the last visit or refinement, so a visit works out its own step outside any updater.
  const trailRef = useRef<Crumb[]>([]);
  const loaded = useRef(false);
  const lastLen = useRef<number | null>(null); // history.length at the previous labelled visit
  const popped = useRef(false); // a popstate since the previous visit

  useEffect(() => {
    const onPop = () => {
      popped.current = true;
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const onVisit = useCallback((href: string) => {
    const wasPopped = popped.current;
    popped.current = false;
    const label = labelFor(href);
    if (label === null) return; // not one of the console's addresses: leave the trail alone
    const wide = typeof window.matchMedia === "function" && window.matchMedia(WIDE).matches;
    const first = !loaded.current;
    loaded.current = true;
    // A fresh load by address, bookmark or link ignores whatever an earlier page in this tab stored;
    // a reload or a history return keeps it.
    const prev = first ? (freshLoad() ? [] : load()) : trailRef.current;
    const next = stepTrail(prev, { href, label }, wide);
    const len = window.history.length;
    const inStep = !first && !wasPopped && lastLen.current !== null && len === lastLen.current + 1;
    lastLen.current = len;
    trailRef.current = next;
    save(next);
    setTrail(next);
    setAligned(inStep && isPushStep(prev, next) ? { len } : null);
  }, []);

  const refine = useCallback((pathname: string, label: string) => {
    const prev = trailRef.current;
    const next = refineTop(prev, pathname, label);
    if (next[next.length - 1]?.label === prev[prev.length - 1]?.label) return;
    trailRef.current = next;
    save(next);
    setTrail(next);
  }, []);

  const value = useMemo(() => ({ trail, aligned, refine }), [trail, aligned, refine]);
  return (
    <TrailContext.Provider value={value}>
      <Suspense fallback={null}>
        <Watcher onVisit={onVisit} />
      </Suspense>
      {children}
    </TrailContext.Provider>
  );
}

export function useTrail(): TrailValue {
  return useContext(TrailContext);
}

/**
 * A page names its own trail entry once its data has loaded ("BAC proposal" for "/trades/7"). Null
 * leaves the words lib/where.ts gave the address.
 */
export function useCrumb(label: string | null): void {
  const { refine } = useTrail();
  const pathname = usePathname();
  useEffect(() => {
    if (label) refine(pathname, label);
  }, [label, pathname, refine]);
}
