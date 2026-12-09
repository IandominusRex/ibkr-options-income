import type { MouseEvent } from "react";

/** A click the browser would treat as "open here": the only one Back may answer with history. */
export function isPlainClick(e: MouseEvent): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}

/**
 * True when a click on Back may use the browser's history: a plain click, the trail aligned with it
 * after the visit (components/nav/NavTrail.tsx), and nothing pushed on this page since. Anything else
 * follows the link, which is always right; history only restores the scroll.
 */
export function mayUseHistory(e: MouseEvent, aligned: { len: number } | null): boolean {
  return aligned !== null && isPlainClick(e) && window.history.length === aligned.len;
}
