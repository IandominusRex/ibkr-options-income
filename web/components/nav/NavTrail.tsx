"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { TRAIL_KEY, readTrail, refineTop, stepTrail } from "@/lib/trail";
import { type Crumb, labelFor } from "@/lib/where";

type TrailValue = { trail: Crumb[]; refine: (pathname: string, label: string) => void };

const TrailContext = createContext<TrailValue>({ trail: [], refine: () => {} });

const WIDE = "(min-width: 768px)";

function load(): Crumb[] {
  try {
    return readTrail(window.sessionStorage.getItem(TRAIL_KEY));
  } catch {
    return [];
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
  const loaded = useRef(false);

  const onVisit = useCallback((href: string) => {
    const label = labelFor(href);
    if (label === null) return; // not one of the console's addresses: leave the trail alone
    const wide = typeof window.matchMedia === "function" && window.matchMedia(WIDE).matches;
    // Storage is read once, outside the updater: React may run an updater twice.
    const stored = loaded.current ? null : load();
    loaded.current = true;
    setTrail((prev) => {
      const next = stepTrail(stored ?? prev, { href, label }, wide);
      save(next);
      return next;
    });
  }, []);

  const refine = useCallback((pathname: string, label: string) => {
    setTrail((prev) => {
      const next = refineTop(prev, pathname, label);
      if (next[next.length - 1]?.label === prev[prev.length - 1]?.label) return prev;
      save(next);
      return next;
    });
  }, []);

  const value = useMemo(() => ({ trail, refine }), [trail, refine]);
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
