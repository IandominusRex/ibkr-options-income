import { describe, expect, it } from "vitest";
import { TRAIL_MAX, isPushStep, readTrail, refineTop, stepTrail } from "./trail";
import type { Crumb } from "./where";

const T: Crumb = { href: "/trades?day=2026-12-08&view=history", label: "Trades, Tue 8 Dec" };
const P: Crumb = { href: "/positions/BAC/2026-12-18_P42", label: "BAC $42 put" };
const S: Crumb = { href: "/stock/BAC", label: "BAC" };
const N: Crumb = { href: "/news/BAC", label: "BAC news" };

describe("stepTrail: the four rules", () => {
  it("walks the owner's path and cuts back on a return (spec 6.2)", () => {
    let trail = stepTrail([], T, false);
    expect(trail).toEqual([T]);
    trail = stepTrail(trail, P, false);
    expect(trail).toEqual([T, P]);
    trail = stepTrail(trail, S, false);
    expect(trail).toEqual([T, P, S]);
    trail = stepTrail(trail, P, false); // the put again, from "Your BAC"
    expect(trail).toEqual([T, P]);
  });

  it("a top-level destination starts again", () => {
    expect(stepTrail([T, P, S], { href: "/portfolio", label: "Portfolio" }, false)).toEqual([
      { href: "/portfolio", label: "Portfolio" },
    ]);
  });

  it("Research and News stack on a phone and are roots from 768px", () => {
    const R: Crumb = { href: "/research", label: "Research" };
    expect(stepTrail([{ href: "/more", label: "More" }], R, false)).toEqual([{ href: "/more", label: "More" }, R]);
    expect(stepTrail([{ href: "/more", label: "More" }], R, true)).toEqual([R]);
    const News: Crumb = { href: "/news", label: "News" };
    expect(stepTrail([S], News, false)).toEqual([S, News]);
    expect(stepTrail([S], News, true)).toEqual([News]);
  });

  it("a change of query on the same path replaces the top", () => {
    const R1: Crumb = { href: "/research?list=deep_value", label: "Research, Deep value" };
    const R2: Crumb = { href: "/research?list=quality_growth", label: "Research, Quality growth" };
    expect(stepTrail([{ href: "/more", label: "More" }, R1], R2, false)).toEqual([{ href: "/more", label: "More" }, R2]);
  });

  it("stores the address in one form, so the same place compares equal", () => {
    const sameDay = { href: "/trades?view=history&day=2026-12-08", label: "Trades, Tue 8 Dec" };
    expect(stepTrail([], sameDay, false)).toEqual([T]);
    expect(stepTrail([P, S, N], { href: "/stock/BAC", label: "BAC" }, false)).toEqual([P, S]);
  });

  it("keeps at most 12 entries, dropping the oldest", () => {
    let trail: Crumb[] = [];
    for (let i = 1; i <= 20; i += 1) trail = stepTrail(trail, { href: `/trades/${i}`, label: `Proposal ${i}` }, false);
    expect(trail).toHaveLength(TRAIL_MAX);
    expect(trail[0].href).toBe("/trades/9");
    expect(trail[TRAIL_MAX - 1].href).toBe("/trades/20");
  });

  it("keeps a refined label when it cuts back", () => {
    const named = refineTop([T, P], "/positions/BAC/2026-12-18_P42", "BAC $42 put, Dec 18");
    expect(stepTrail([...named, S], P, false)[1].label).toBe("BAC $42 put, Dec 18");
  });
});

describe("refineTop", () => {
  it("renames the top only when it is the page asking", () => {
    expect(refineTop([T, { href: "/trades/7", label: "Proposal" }], "/trades/7", "BAC proposal")[1].label).toBe("BAC proposal");
    expect(refineTop([T, P], "/trades/7", "BAC proposal")).toEqual([T, P]);
    expect(refineTop([], "/trades/7", "BAC proposal")).toEqual([]);
  });
});

describe("readTrail: storage is untrusted", () => {
  it("drops anything that is not a console address", () => {
    const raw = JSON.stringify([
      { href: "//evil.example", label: "x" },
      { href: "javascript:alert(1)", label: "x" },
      { href: "https://evil.example/trades", label: "x" },
      { href: `/stock/${"A".repeat(200)}`, label: "x" },
      { href: "/nowhere", label: "x" },
      { href: "/stock/BAC", label: "" },
      { href: "/stock/BAC" },
      "junk",
      null,
      T,
      S,
    ]);
    expect(readTrail(raw)).toEqual([T, S]);
  });
  it("is empty for nothing, junk or a non-list", () => {
    expect(readTrail(null)).toEqual([]);
    expect(readTrail("{")).toEqual([]);
    expect(readTrail(JSON.stringify({ href: "/" }))).toEqual([]);
  });
});

describe("isPushStep: only rule 4 appends a new entry", () => {
  const visit = (trail: Crumb[], next: Crumb) => isPushStep(trail, stepTrail(trail, next, false));

  it("is true for a new page after the top", () => {
    expect(visit([T], P)).toBe(true);
    expect(visit([T, P], S)).toBe(true);
  });

  it("is false for the first entry, a root restart, a same-path replace and a return that cuts", () => {
    expect(visit([], T)).toBe(false);
    expect(visit([T, P], { href: "/portfolio", label: "Portfolio" })).toBe(false);
    expect(visit([T, P], { href: "/positions/BAC/2026-12-18_P42?x=1", label: "BAC $42 put" })).toBe(false);
    expect(visit([T, P, S], P)).toBe(false);
  });

  it("is still true once the trail is full and the oldest entry falls off", () => {
    let trail: Crumb[] = [];
    for (let i = 1; i <= TRAIL_MAX; i += 1) trail = stepTrail(trail, { href: `/trades/${i}`, label: `Proposal ${i}` }, false);
    expect(visit(trail, { href: "/trades/99", label: "Proposal 99" })).toBe(true);
  });
});
