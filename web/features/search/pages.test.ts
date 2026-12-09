import { describe, expect, it, vi } from "vitest";
import { OPEN_SEARCH_EVENT, openSearch } from "@/lib/search";
import { PAGES, matchPages } from "./pages";

describe("matchPages", () => {
  it("finds nothing for a blank term", () => {
    expect(matchPages("")).toEqual([]);
    expect(matchPages("   ")).toEqual([]);
  });

  it("puts a page whose name starts with the term first", () => {
    expect(matchPages("trad").map((p) => p.label).slice(0, 2)).toEqual(["Trades", "Trades, History"]);
  });

  it("matches a page's words, not only its name", () => {
    expect(matchPages("regime").map((p) => p.href)).toEqual(["/more/claude"]);
  });

  it("needs every word typed, in any order", () => {
    expect(matchPages("ledger activity").map((p) => p.href)).toEqual(["/activity?view=ledger"]);
  });

  it("ignores case and lists at most five", () => {
    expect(matchPages("ACTIVITY").length).toBeLessThanOrEqual(5);
    expect(matchPages("a").length).toBe(5);
  });

  it("finds Manual order, Proposals, Ledger trades and the risk envelope", () => {
    expect(matchPages("manual").map((p) => p.href)).toContain("/trades/manual");
    expect(matchPages("proposals").map((p) => p.href)).toContain("/trades?view=proposals");
    expect(matchPages("ledger trades").map((p) => p.href)).toContain("/ledger/trades");
    expect(matchPages("envelope").map((p) => p.href)).toContain("/portfolio#envelope-title");
  });

  it("calls the sizing record Sizing and scores, and Research's hint names the followed names", () => {
    expect(PAGES.map((p) => p.label)).toContain("Activity, Sizing and scores");
    expect(PAGES.map((p) => p.label)).not.toContain("Activity, System");
    expect(PAGES.find((p) => p.href === "/research")?.hint).toBe("Top opportunities, names you follow, sectors");
  });

  it("finds the Weekly candidates page by what someone would type for it", () => {
    for (const word of ["candidates", "scan", "community", "forum", "screen", "new names", "weekly"]) {
      expect(matchPages(word).map((p) => p.href)).toContain("/research/candidates");
    }
    expect(PAGES.find((p) => p.href === "/research/candidates")).toMatchObject({
      label: "Weekly candidates",
      hint: "Names worth a look this week",
    });
  });

  it("finds Bot controls by halt, and marks it as an action rather than a route", () => {
    const hit = matchPages("halt").find((p) => p.label === "Bot controls");
    expect(hit?.action).toBe("bot");
    expect(hit?.href).toBe("#bot");
  });

  it("links only to routes the console has, and never to a write", () => {
    const routes = ["/", "/trades", "/portfolio", "/activity", "/research", "/research/universe", "/research/candidates", "/news", "/more", "/more/claude", "/explain", "/ledger/import", "/trades/manual", "/ledger/trades"];
    for (const p of PAGES.filter((x) => !x.action)) expect(routes).toContain(p.href.split(/[?#]/)[0]);
    expect(new Set(PAGES.map((p) => p.href)).size).toBe(PAGES.length);
  });

  it("carries no em dash in a label or a hint", () => {
    for (const p of PAGES) expect(`${p.label} ${p.hint}`).not.toContain("—");
  });
});

describe("openSearch", () => {
  it("dispatches the one event the palette listens for", () => {
    const seen = vi.fn();
    window.addEventListener(OPEN_SEARCH_EVENT, seen);
    openSearch();
    window.removeEventListener(OPEN_SEARCH_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
  });
});
