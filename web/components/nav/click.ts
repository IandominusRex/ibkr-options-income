import type { MouseEvent } from "react";

/** A click the browser would treat as "open here": the only one Back may answer with history. */
export function isPlainClick(e: MouseEvent): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}
