import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { TradeCard } from "./TradeCard";
import type { DayTrade } from "./types";

afterEach(cleanup);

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
    roc_pct: 1.2,
    annualized_pct: 12,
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

describe("TradeCard links", () => {
  it("leads to the proposal, the position and the stock, and no longer says Details", () => {
    const { container } = render(<TradeCard trade={trade()} />);
    const card = screen.getByRole("article");
    expect(within(card).getByRole("link", { name: "Proposal" })).toHaveAttribute("href", "/trades/7");
    expect(within(card).getByRole("link", { name: "Position" })).toHaveAttribute("href", "/positions/BAC/2026-12-18_P42");
    expect(within(card).getByRole("link", { name: "BAC" })).toHaveAttribute("href", "/stock/BAC");
    expect(within(card).queryByRole("link", { name: "Details" })).toBeNull();
    expectNoNestedInteractive(container);
  });

  it("has no Proposal link when the trade has no approval", () => {
    render(<TradeCard trade={trade({ approval_id: null })} />);
    expect(screen.queryByRole("link", { name: "Proposal" })).toBeNull();
    expect(screen.getByRole("link", { name: "Position" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "BAC" })).toBeInTheDocument();
  });

  it("on the position's own page leaves out the Position link", () => {
    render(<TradeCard trade={trade()} here="position" />);
    expect(screen.queryByRole("link", { name: "Position" })).toBeNull();
    expect(screen.getByRole("link", { name: "Proposal" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "BAC" })).toBeInTheDocument();
  });

  it("a trade with nothing to lead to but its stock shows the symbol alone", () => {
    render(<TradeCard trade={trade({ approval_id: null, kind: "other" })} />);
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });
});
