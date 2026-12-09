import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
import { TickerView } from "./TickerView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/ledger/ticker/AMZN",
}));

const ISO = new Date().toISOString();
const DETAIL = {
  ticker: {
    symbol: "AMZN", currency: "USD", option_premium_gross: 578, option_net_pnl: 575.86, stock_realized: 0,
    dividends_net: 0, total_realized: 575.86, unrealized: null, n_trades: 2, n_open: 1, n_closed: 1,
    win_rate: 1, avg_premium: 177, best_trade: 175.86, worst_trade: 175.86, annualised_return_pct: 40,
    shares_held: 100, broker_avg_cost: 215, wheel_adjusted_basis: 209.2414, first_trade: "2025-10-03", last_trade: "2025-10-20",
  },
  trades: [], lots: [{ lot_key: "k", underlying: "AMZN", currency: "USD", acquired_date: "2025-10-10", source: "assigned", quantity: 100, remaining: 100, cost_per_share: 215 }],
  disposals: [], dividends: [],
  basis_walk: [
    { point_date: "2025-10-10", label: "Shares acquired", basis_per_share: 215 },
    { point_date: "2025-10-20", label: "Sell 235C Open", basis_per_share: 209.2414 },
  ],
};

describe("TickerView", () => {
  it("shows broker cost and wheel-adjusted basis side by side", async () => {
    renderWithQuery(<TickerView symbol="amzn" />, {
      "/ledger/tickers/AMZN": { as_of: ISO, detail: DETAIL },
      "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} },
    });
    expect(await screen.findByTestId("tile-broker-cost")).toHaveTextContent("$215.00");
    expect(screen.getByTestId("tile-wheel-basis")).toHaveTextContent("$209.24");
    expect(screen.getByText("assigned")).toBeInTheDocument();
    expect(screen.getAllByText(/Sell 235C Open/).length).toBeGreaterThan(0);
  });

  it("leads to the name's other pages with NameLinks, Ledger marked current", async () => {
    renderWithQuery(<TickerView symbol="amzn" />, {
      "/ledger/tickers/AMZN": { as_of: ISO, detail: DETAIL },
      "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} },
    });
    const nav = await screen.findByRole("navigation", { name: "AMZN pages" });
    expect(within(nav).getByRole("link", { name: "Stock" })).toHaveAttribute("href", "/stock/AMZN");
    expect(within(nav).getByRole("link", { name: "News" })).toHaveAttribute("href", "/news/AMZN");
    expect(within(nav).queryByRole("link", { name: "Ledger" })).toBeNull();
    expect(within(nav).getByText("Ledger")).toHaveAttribute("aria-current", "page");
  });

  it("says so when the ticker has no history", async () => {
    // Set the 404 BEFORE rendering: renderWithQuery would install its own map, and the
    // query fires during render's act() flush.
    apiFetchMock.mockImplementation(async () => { throw new ApiError(404, "No ledger history"); });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><TickerView symbol="ZZZZ" /></QueryClientProvider>);
    expect(await screen.findByText(/No ledger history for ZZZZ/)).toBeInTheDocument();
  });

  it("leads back to the Ledger view and keeps its figures as lines of one list", async () => {
    renderWithQuery(<TickerView symbol="amzn" />, {
      "/ledger/tickers/AMZN": { as_of: ISO, detail: DETAIL },
      "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} },
    });
    expect(await screen.findByRole("link", { name: "Back to Activity, Ledger" })).toHaveAttribute("href", "/activity?view=ledger");
    expect(screen.getByTestId("tile-broker-cost").closest("dl")).not.toBeNull();
  });

  it("leads back from the no-history state too", async () => {
    apiFetchMock.mockImplementation(async () => { throw new ApiError(404, "No ledger history"); });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><TickerView symbol="ZZZZ" /></QueryClientProvider>);
    expect(await screen.findByText(/No ledger history for ZZZZ/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Activity, Ledger" })).toBeInTheDocument();
  });

  it("keeps the name's other pages one tap away when the ledger has no history for it, or cannot load", async () => {
    for (const [error, text] of [
      [new ApiError(404, "No ledger history"), /No ledger history for ZZZZ/],
      [new ApiError(502, "boom"), /Could not load ZZZZ/],
    ] as const) {
      apiFetchMock.mockImplementation(async () => { throw error; });
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const { unmount } = render(<QueryClientProvider client={qc}><TickerView symbol="ZZZZ" /></QueryClientProvider>);
      expect(await screen.findByText(text)).toBeInTheDocument();
      const nav = screen.getByRole("navigation", { name: "ZZZZ pages" });
      expect(within(nav).getByRole("link", { name: "Stock" })).toHaveAttribute("href", "/stock/ZZZZ");
      expect(within(nav).getByText("Ledger")).toHaveAttribute("aria-current", "page");
      unmount();
    }
  });

  it("keeps the page in one column that cannot outgrow the phone, so its tables scroll inside their cards", async () => {
    renderWithQuery(<TickerView symbol="amzn" />, {
      "/ledger/tickers/AMZN": { as_of: ISO, detail: DETAIL },
      "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} },
    });
    expect(await screen.findByTestId("ticker-view")).toHaveClass("grid-cols-1");
  });
});
