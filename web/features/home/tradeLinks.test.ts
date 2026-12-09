import { describe, expect, it } from "vitest";
import { tradeLinks } from "./tradeLinks";
import type { DayTrade } from "./types";

function trade(over: Partial<DayTrade> = {}): DayTrade {
  return {
    key: "c1:opened",
    action: "opened",
    how: null,
    kind: "csp",
    source: "wheel",
    underlying: "BAC",
    right: "P",
    strike: 42,
    long_strike: null,
    expiry: "2026-12-18",
    contracts: 1,
    at: "2026-12-08T14:42:00Z",
    is_live: false,
    premium: 100,
    bought_back: null,
    commissions: 1,
    commissions_complete: true,
    net_pnl: null,
    capital: 4200,
    roc_pct: null,
    annualized_pct: null,
    pct_kept: null,
    dte_at_open: 10,
    days_held: null,
    reason: null,
    facts: [],
    approval_id: 7,
    review: null,
    rolled_to: null,
    ...over,
  };
}

describe("tradeLinks", () => {
  it("a put or a call leads to its contract's page, and to its proposal", () => {
    expect(tradeLinks(trade())).toEqual({ proposal: 7, position: "/positions/BAC/2026-12-18_P42" });
    expect(tradeLinks(trade({ kind: "cc", right: "C", strike: 45.5, approval_id: null }))).toEqual({
      proposal: null,
      position: "/positions/BAC/2026-12-18_C45.5",
    });
  });
  it("a put with no right has no position link", () => {
    expect(tradeLinks(trade({ right: null })).position).toBeNull();
  });
  it("a spread leads to spread-<id>, the id read from its key", () => {
    expect(tradeLinks(trade({ kind: "spread", source: "spreads", underlying: "SPY", key: "spread:s-12:opened", approval_id: null }))).toEqual({
      proposal: null,
      position: "/positions/SPY/spread-s-12",
    });
  });
  it("a spread key that does not parse has no position link", () => {
    expect(tradeLinks(trade({ kind: "spread", key: "nonsense" })).position).toBeNull();
    expect(tradeLinks(trade({ kind: "spread", key: "spread::opened" })).position).toBeNull();
  });
  it("a value trade leads to its stock page's value block", () => {
    expect(tradeLinks(trade({ kind: "value", source: "value", underlying: "GOOGL", key: "value:3:buy:x", approval_id: null }))).toEqual({
      proposal: null,
      position: "/stock/GOOGL#value-block-GOOGL",
    });
  });
  it("another kind has none", () => {
    expect(tradeLinks(trade({ kind: "other" })).position).toBeNull();
  });
});
