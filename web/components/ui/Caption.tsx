import type { ReactNode } from "react";

/**
 * What a whole card is, in a line or two: a muted 13px line under the card's title, always
 * visible (spec 2026-12-09 section 8.2). A figure's own one-line hint uses it too.
 */
export function Caption({ children, id }: { children: ReactNode; id?: string }) {
  return (
    <p id={id} className="mt-1 text-[0.8125rem] text-muted">
      {children}
    </p>
  );
}
