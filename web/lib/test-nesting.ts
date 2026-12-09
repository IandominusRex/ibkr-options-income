import { expect } from "vitest";

const INTERACTIVE = "a[href], button, input, select, textarea, [role='button'], [role='link'], [tabindex]:not([tabindex='-1'])";

/**
 * Fails when an interactive element sits inside another (a link in a link, a button in a link):
 * invalid HTML and a trap for a screen reader (spec 2026-12-09 rule R1). Run it on every row surface.
 */
export function expectNoNestedInteractive(container: ParentNode): void {
  const nested = [...container.querySelectorAll(INTERACTIVE)].filter((el) => el.parentElement?.closest(INTERACTIVE));
  expect(nested.map((el) => el.outerHTML.slice(0, 120))).toEqual([]);
}
