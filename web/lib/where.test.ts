import { describe, expect, it } from "vitest";
import { optionSlug } from "@/features/home/positions";
import { dayWords, fallbackFor, isRoot, isSafeHref, labelFor, normalise } from "./where";

describe("labelFor: every route pattern has words", () => {
  it.each([
    ["/", "Home"],
    ["/trades", "Trades"],
    ["/trades?view=history&day=2026-12-08", "Trades, Tue 8 Dec"],
    ["/trades?view=proposals", "Trades, Proposals"],
    ["/trades/manual", "Manual order"],
    ["/trades/42", "Proposal"],
    ["/portfolio", "Portfolio"],
    ["/portfolio?view=campaigns", "Portfolio, Campaigns"],
    ["/portfolio?view=campaigns&symbol=BAC", "BAC wheel"],
    ["/portfolio?q=bac", "Portfolio, BAC"],
    ["/positions/BAC/shares", "BAC shares"],
    ["/positions/SPY/spread-7", "SPY spread"],
    ["/activity", "Activity"],
    ["/activity?view=ledger", "Activity, Ledger"],
    ["/activity?month=2026-12", "Activity, Pay, December"],
    ["/ledger/ticker/BAC", "BAC in the ledger"],
    ["/ledger/trades", "Ledger trades"],
    ["/ledger/import", "Import a statement"],
    ["/research", "Research"],
    ["/research?list=quality_growth", "Research, Quality growth"],
    ["/research/universe", "Universe"],
    ["/research/candidates", "Weekly candidates"],
    ["/stock/bac", "BAC"],
    ["/news", "News"],
    ["/news/BAC", "BAC news"],
    ["/more", "More"],
    ["/more/claude", "What Claude knows"],
    ["/explain", "How it works"],
  ])("%s reads %s", (href, words) => {
    expect(labelFor(href)).toBe(words);
  });

  it("names a contract from its address alone", () => {
    expect(labelFor(`/positions/BAC/${optionSlug("2026-12-18", "P", 42)}`)).toBe("BAC $42 put");
    expect(labelFor(`/positions/NVDA/${optionSlug("2027-01-15", "C", 182.5)}`)).toBe("NVDA $182.5 call");
  });

  it("ignores a fragment", () => {
    expect(labelFor("/stock/BAC#value-block-BAC")).toBe("BAC");
  });

  it("formats a day, and refuses one that is not a day", () => {
    expect(dayWords("2026-12-08")).toBe("Tue 8 Dec");
    expect(dayWords("2026-02-30")).toBeNull();
    expect(labelFor("/trades?view=history&day=junk")).toBe("Trades, History");
  });
});

describe("isSafeHref: only the console's own addresses", () => {
  it.each(["//evil.example", "javascript:alert(1)", "https://evil.example/trades", "/\\evil.example", "/stock/a b", "/nowhere", "", "/trades:x"])(
    "refuses %s",
    (href) => {
      expect(isSafeHref(href)).toBe(false);
      expect(labelFor(href)).toBeNull();
    },
  );
  it("refuses an address over 200 characters", () => {
    expect(isSafeHref(`/stock/${"A".repeat(200)}`)).toBe(false);
  });
  it("accepts a known route with a query", () => {
    expect(isSafeHref("/trades?view=history&day=2026-12-08")).toBe(true);
  });
});

describe("fallbackFor: Back with an empty trail (spec 6.1)", () => {
  it.each([
    ["/positions/BAC/shares", "/portfolio", "Portfolio"],
    ["/stock/BAC", "/research", "Research"],
    ["/research/universe", "/research", "Research"],
    ["/research/candidates", "/research", "Research"],
    ["/trades/42", "/trades", "Trades"],
    ["/trades/manual", "/trades", "Trades"],
    ["/ledger/ticker/BAC", "/activity?view=ledger", "Activity, Ledger"],
    ["/ledger/trades", "/activity?view=ledger", "Activity, Ledger"],
    ["/news/BAC", "/news", "News"],
    ["/more/claude", "/more", "More"],
    ["/explain", "/more", "More"],
  ])("%s goes back to %s", (path, href, label) => {
    expect(fallbackFor(path)).toEqual({ href, label });
  });
  it("a top-level destination has none", () => {
    for (const p of ["/", "/trades", "/portfolio", "/activity", "/research", "/news", "/more"]) expect(fallbackFor(p)).toBeNull();
  });
});

describe("isRoot", () => {
  it("Research and News are roots only where the rail holds them", () => {
    expect(isRoot("/research", false)).toBe(false);
    expect(isRoot("/news", false)).toBe(false);
    expect(isRoot("/research", true)).toBe(true);
    expect(isRoot("/news", true)).toBe(true);
    for (const p of ["/", "/trades", "/portfolio", "/activity", "/more"]) {
      expect(isRoot(p, false)).toBe(true);
      expect(isRoot(p, true)).toBe(true);
    }
    expect(isRoot("/stock/BAC", true)).toBe(false);
  });
});

describe("normalise", () => {
  it("sorts the query and drops the fragment", () => {
    expect(normalise("/trades?view=history&day=2026-12-08#x")).toBe("/trades?day=2026-12-08&view=history");
    expect(normalise("/stock/BAC#value-block-BAC")).toBe("/stock/BAC");
  });
});
