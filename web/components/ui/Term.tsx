"use client";

import Link from "next/link";
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { glossaryEntry, glossaryHref } from "@/features/explain/glossary";

/** The link inside the sentence: inline text, so the 24px target rule does not apply. */
const MORE = "font-semibold text-content underline decoration-1 underline-offset-2";

/**
 * A word the console took from the system, with its meaning one tap away (spec 2026-12-09 section 8.3).
 * The label is a native button (so Enter and Space are the browser's click) drawn with a dotted
 * underline in the muted ink; it opens one sentence in place, below its line, never floating: no
 * shadow, no clipping, no layout animation. The sentence ends with a link to the Glossary on
 * How it works. Escape closes it and puts focus back on the label. The text comes from
 * `features/explain/glossary.ts` by slug; an unknown slug throws outside production (a typo
 * would otherwise ship an unexplained term), and in production the label is plain text.
 * Use it around the protected command controls, never inside them, and never inside a row that is a link.
 */
export function Term({ slug, children }: { slug: string; children?: ReactNode }) {
  const entry = glossaryEntry(slug);
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const button = useRef<HTMLButtonElement>(null);
  if (!entry) {
    if (process.env.NODE_ENV !== "production") throw new Error(`Term: no glossary entry for "${slug}"`);
    return <>{children}</>;
  }
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "Escape" || !open) return;
    e.stopPropagation();
    setOpen(false);
    button.current?.focus();
  };
  return (
    <span onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="cursor-pointer rounded-sm text-left underline decoration-dotted decoration-muted decoration-1 underline-offset-4"
      >
        {children ?? entry.label}
      </button>
      <span
        id={panelId}
        hidden={!open}
        className="mt-0.5 block font-sans text-[0.8125rem] font-normal leading-snug text-muted"
      >
        {entry.short}{" "}
        <Link href={glossaryHref(slug)} className={MORE}>
          More on How it works
        </Link>
      </span>
    </span>
  );
}
