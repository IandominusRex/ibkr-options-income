import { describe, expect, it } from "vitest";
import { budgetSentence, failureWords, limitWords, pctPair, pointsPair, ratioPair, reasonWords } from "./manual";

describe("manual order words", () => {
  it("reads a pair of figures and the n/a word for an unknown", () => {
    expect(pctPair(6, 7.24)).toBe("6.0% → 7.2%");
    expect(pctPair(-0.01, 1.2)).toBe("0.0% → 1.2%");
    expect(ratioPair(0.9, 0.984)).toBe("0.90 → 0.98");
    expect(pointsPair(5, 3.8)).toBe("5.0 → 3.8");
    expect(pctPair(null, 2)).toBe("n/a");
    expect(limitWords(null)).toBe("no limit");
    expect(limitWords(1.25, "ratio")).toBe("limit 1.25");
  });

  it("builds the R-E1 sentence from the budget and the second target", () => {
    expect(budgetSentence(5, 10)).toBe("At the 10% second target the budget stays 5 points, so the system's own room shrinks to 5.");
  });

  it("names a reason in words and falls back to the code without underscores", () => {
    expect(reasonWords("s20_budget")).toContain("S20");
    expect(reasonWords("some_new_gate")).toBe("some new gate");
    expect(failureWords("reason_required")).toContain("10 characters");
    expect(failureWords(undefined)).toBe("The order could not be sent.");
  });
});
