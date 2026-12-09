import { describe, expect, it } from "vitest";
import {
  addSentence,
  addTarget,
  chipCounts,
  chipOf,
  dueWords,
  figureLines,
  sectorWarning,
  statusLine,
  verdictWord,
  whySentence,
} from "./candidates";
import { candidate, facts, response, run } from "./fixtures";

describe("statusLine", () => {
  it("says when it ran, how long ago, the sources read and the screen", () => {
    expect(statusLine(response())).toBe(
      "Ran Fri 11 Dec, 3 days ago. 2 of 3 sources read. Market screen checked 60 of 412.",
    );
  });

  it("counts a partly read source as read, and says today and one day", () => {
    const partial = run({
      sources: [
        { name: "A", status: "partial", note: "", posts: 1 },
        { name: "B", status: "failed", note: "", posts: 0 },
      ],
    });
    expect(statusLine(response({ run: partial, age_days: 0 }))).toContain("Ran Fri 11 Dec, today. 1 of 2 sources read.");
    expect(statusLine(response({ run: partial, age_days: 1 }))).toContain("Ran Fri 11 Dec, 1 day ago.");
  });

  it("leaves the screen sentence out when the screen did not run, and says nothing without a run", () => {
    expect(statusLine(response({ run: run({ screen: null }) }))).not.toContain("Market screen");
    expect(statusLine(response({ run: null, state: "never_run" }))).toBeNull();
  });
});

describe("whySentence", () => {
  const why = candidate("X").why;
  const quiet = { ...why, put_people: 0, call_people: 0, wheel_people: 0, selling_people: 0, people: 0, sources: [] };
  it("names the forums, the screen, the saved pages and the operator's own ask", () => {
    expect(whySentence({ ...quiet, from_screen: true })).toBe("On the market screen.");
    expect(whySentence(why)).toBe("3 people said they sold puts on it, across 2 sources.");
    expect(whySentence({ ...why, put_people: 1, selling_people: 1, sources: ["bluesky"] })).toBe(
      "1 person said they sold puts on it, across 1 source.",
    );
    expect(whySentence({ ...quiet, pasted_pages: 2 })).toBe("On 2 pages you saved.");
    expect(whySentence({ ...quiet, added_by_you: true })).toBe("You asked for it.");
  });

  it("joins every reason that applies, and never invents one", () => {
    expect(whySentence({ ...why, from_screen: true, pasted_pages: 1 })).toBe(
      "3 people said they sold puts on it, across 2 sources. On the market screen. On 1 page you saved.",
    );
    expect(whySentence(quiet)).toBe("No reason was recorded for this name.");
  });

  it("falls back to calls, then the wheel, then a mention", () => {
    const two = ["a", "b"];
    expect(whySentence({ ...quiet, call_people: 2, sources: two })).toBe(
      "2 people said they sold covered calls on it, across 2 sources.",
    );
    expect(whySentence({ ...quiet, wheel_people: 2, sources: two })).toBe(
      "2 people said they run the wheel on it, across 2 sources.",
    );
    expect(whySentence({ ...quiet, people: 2, sources: two })).toBe("2 people mentioned it, across 2 sources.");
  });
});

describe("chips", () => {
  it("names the report's groups in plain words", () => {
    expect(chipOf("consider")).toBe("consider");
    expect(chipOf("differ")).toBe("differ");
    expect(chipOf("watch")).toBe("watch");
    expect(chipOf("skip")).toBe("notfit");
    expect(chipOf("too_risky")).toBe("notfit");
    expect(chipOf("mine")).toBe("mine");
    expect(chipOf(null)).toBe("other");
  });

  it("counts each chip, and Too few people from the names under the bar", () => {
    const r = run({
      tickers: [
        candidate("A"),
        candidate("B", { group: "skip" }),
        candidate("C", { group: "too_risky" }),
        candidate("D", { group: null }),
      ],
    });
    expect(chipCounts(r)).toEqual({ consider: 1, differ: 0, watch: 0, notfit: 2, mine: 0, few: 1, other: 1 });
  });
});

describe("verdictWord", () => {
  it("uses plain words, and reads Add as Keep on a name already on a list", () => {
    expect(verdictWord("ADD", "consider")).toBe("Worth considering");
    expect(verdictWord("WATCH", "watch")).toBe("Watch");
    expect(verdictWord("SKIP", "skip")).toBe("Skip");
    expect(verdictWord("TOO_RISKY", "too_risky")).toBe("Too risky");
    expect(verdictWord("ADD", "mine")).toBe("Keep");
  });
});

describe("what can be added, and the sector warning", () => {
  it("says why a name cannot be added, in words", () => {
    expect(addSentence("not_in_research")).toBe(
      "Not in the research list yet, so it cannot be added here. Add it in config/universe.yaml.",
    );
    expect(addSentence("reserved")).toBe("Reserved for the credit spreads book.");
    expect(addSentence("index")).toBe("Index funds are managed in config/universe.yaml.");
  });

  it("picks the suggested list that can be added, else any list that can", () => {
    expect(addTarget(candidate("A"))).toEqual({ list: "watchlist", href: "/research/universe?add=A&list=watchlist" });
    expect(addTarget(candidate("A", { suggested_lists: ["indexes", "would_own"] }))?.list).toBe("would_own");
    expect(
      addTarget(candidate("A", { addable: { watchlist: false, would_own: true, reason_not: null } }))?.list,
    ).toBe("would_own");
    expect(
      addTarget(candidate("A", { addable: { watchlist: false, would_own: false, reason_not: null } })),
    ).toBeNull();
    expect(
      addTarget(candidate("A", { addable: { watchlist: false, would_own: false, reason_not: "reserved" } })),
    ).toBeNull();
  });

  it("warns about a missing sector tag only when an add is offered", () => {
    const untagged = candidate("A", { sector_tag_now: null });
    expect(sectorWarning(untagged)).toBe(
      "No sector tag yet. Set it in config/universe.yaml (suggested: tech) before adding this, or the sector limit will not count it.",
    );
    expect(sectorWarning({ ...untagged, suggested_sector: null })).toBe(
      "No sector tag yet. Set it in config/universe.yaml before adding this, or the sector limit will not count it.",
    );
    expect(sectorWarning(candidate("A"))).toBeNull();
    expect(
      sectorWarning(candidate("A", { sector_tag_now: null, addable: { watchlist: false, would_own: false, reason_not: "reserved" } })),
    ).toBeNull();
  });
});

describe("figureLines", () => {
  it("reads each measurement in words and figures", () => {
    const lines = Object.fromEntries(figureLines(candidate("A"), true).map((l) => [l.label, l.value]));
    expect(lines).toEqual({
      Price: "$52.50",
      "Put strike": "$50.00, 18 Dec",
      Delta: "-0.20",
      "Implied volatility": "41%",
      "Against realised": "1.30x",
      Spread: "1.2%",
      "Open interest": "1,500",
      "Set aside": "$5,000",
      "Of the account": "9%",
      Earnings: "in 12 days",
    });
  });

  it("hatches every unknown, and the share of the account when the account was not known", () => {
    const bare = candidate("A", { facts: facts() });
    expect(figureLines(bare, true).every((l) => l.value === null)).toBe(true);
    const lines = Object.fromEntries(figureLines(candidate("A"), false).map((l) => [l.label, l.value]));
    expect(lines["Of the account"]).toBeNull();
    expect(lines["Set aside"]).toBe("$5,000");
  });

  it("says under 1% and earnings today or tomorrow plainly", () => {
    const f = (over: Parameters<typeof facts>[0]) => Object.fromEntries(figureLines(candidate("A", { facts: facts(over) }), true).map((l) => [l.label, l.value]));
    expect(f({ collateral_pct: 0.4 })["Of the account"]).toBe("under 1%");
    expect(f({ days_to_earnings: 0 }).Earnings).toBe("today");
    expect(f({ days_to_earnings: 1 }).Earnings).toBe("in 1 day");
  });
});

describe("dueWords", () => {
  it("gives the slot in ET and in Singapore", () => {
    expect(dueWords("2026-12-11T12:30:00-05:00")).toBe("Fri 11 Dec at 12:30 ET (Sat 01:30 Singapore)");
  });

  it("is null for nothing or a bad time", () => {
    expect(dueWords(null)).toBeNull();
    expect(dueWords("soon")).toBeNull();
  });
});
