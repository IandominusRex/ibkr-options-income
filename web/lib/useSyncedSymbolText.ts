"use client";

import { useEffect, useRef, useState } from "react";
import { SYMBOL } from "./useUrlState";

/**
 * The text of a symbol filter box that also lives in the address (useUrlState with SYMBOL). The typed
 * text stays local, so a multi-word search is still possible; the address holds it only while it is a
 * plausible symbol (else ""). When the address changes from outside the view (the palette's "Your
 * SYM positions" row pushes `?q=SYM` while the page is showing), the text follows it. A change the
 * view itself wrote is recognised and never copied back over what is being typed: the values it wrote
 * wait in `pending` until the address reports them, in order.
 */
export function useSyncedSymbolText(urlValue: string, writeUrl: (value: string) => void): [string, (text: string) => void] {
  const [text, setTextState] = useState(urlValue);
  const pending = useRef<string[]>([]);
  const current = useRef(urlValue);

  useEffect(() => {
    current.current = urlValue;
    const at = pending.current.indexOf(urlValue);
    if (at >= 0) {
      pending.current = pending.current.slice(at + 1);
      return;
    }
    pending.current = [];
    setTextState(urlValue);
  }, [urlValue]);

  const setText = (next: string) => {
    setTextState(next);
    const sym = next.trim().toUpperCase();
    const value = sym === "" || SYMBOL.test(sym) ? sym : "";
    if (value !== current.current || pending.current.length > 0) pending.current = [...pending.current, value];
    writeUrl(value);
  };
  return [text, setText];
}
