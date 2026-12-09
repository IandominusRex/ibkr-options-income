import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { OrdersTable } from "./OrdersTable";

function withClient(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(),
}));

describe("OrdersTable", () => {
  it("renders the empty state when there are no working orders", async () => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockResolvedValue({ as_of: "x", orders: [] });
    withClient(<OrdersTable />);
    expect(await screen.findByText(/No working orders/i)).toBeDefined();
  });

  it("renders a null avg_fill_price as n/a, never 0.00", async () => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockResolvedValue({
      as_of: "x",
      orders: [
        {
          as_of: "x",
          id: 1,
          candidate_id: "c1",
          approval_id: null,
          underlying: "NVDA",
          strategy: "cash_secured_put",
          strike: 190.0,
          expiry: null,
          state: "submitted",
          limit_price: 3.25,
          filled_qty: 0,
          avg_fill_price: null,
          is_live: false,
          detail: null,
          created_at: "x",
          updated_at: "x",
        },
      ],
    });
    withClient(<OrdersTable />);
    expect(await screen.findByText("NVDA")).toBeDefined();
    const cells = screen.getAllByText("n/a");
    expect(cells.length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("$0.00")).toBeNull();
  });

  it("renders order state with a label, never colour alone", async () => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockResolvedValue({
      as_of: "x",
      orders: [
        {
          as_of: "x",
          id: 1,
          candidate_id: "c1",
          approval_id: null,
          underlying: "NVDA",
          strategy: "cash_secured_put",
          strike: 190.0,
          expiry: null,
          state: "submitted",
          limit_price: 3.25,
          filled_qty: 0,
          avg_fill_price: null,
          is_live: false,
          detail: null,
          created_at: "x",
          updated_at: "x",
        },
      ],
    });
    withClient(<OrdersTable />);
    expect(await screen.findByText("Submitted")).toBeDefined();
  });

  it("asserts no roll button exists", async () => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockResolvedValue({ as_of: "x", orders: [] });
    withClient(<OrdersTable />);
    await screen.findByText(/No working orders/i);
    expect(screen.queryAllByRole("button", { name: /roll/i })).toHaveLength(0);
  });

  it("shows a rejected order's humanised detail, and defaults to the Working filter", async () => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockImplementation(async (path: string) => {
      if (path.includes("state=working")) return { as_of: "x", orders: [] };
      if (path.includes("state=rejected")) {
        return {
          as_of: "x",
          orders: [
            {
              as_of: "x",
              id: 2,
              candidate_id: "c2",
              approval_id: 1,
              underlying: "TSLA",
              strategy: "cash_secured_put",
              strike: 260.0,
              expiry: null,
              state: "rejected",
              limit_price: 4.1,
              filled_qty: 0,
              avg_fill_price: null,
              is_live: true,
              detail:
                "Live re-validation failed: live mid collapsed well below the approved premium (price moved against the trade)",
              created_at: "x",
              updated_at: "x",
            },
          ],
        };
      }
      return { as_of: "x", orders: [] };
    });
    withClient(<OrdersTable />);
    // Working is the default filter, and there are none — so nothing rejected
    // is visible until the Rejected filter is picked.
    expect(await screen.findByText(/No working orders/i)).toBeDefined();
    expect(screen.queryByText(/TSLA/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Rejected" }));
    expect(await screen.findByText("TSLA")).toBeDefined();
    expect(
      screen.getByText(/live mid collapsed well below the approved premium/),
    ).toBeDefined();
    // Never a raw Python list repr like "['live_premium_collapse']".
    expect(screen.queryByText(/live_premium_collapse/)).toBeNull();
  });

  const order = (over: Record<string, unknown> = {}) => ({
    as_of: "x", id: 1, candidate_id: "c1", approval_id: null, underlying: "NVDA", strategy: "cash_secured_put",
    strike: 190.0, expiry: null, state: "filled", limit_price: 3.25, filled_qty: 1, avg_fill_price: 3.2,
    is_live: false, detail: null, created_at: "2026-10-22T18:31:00Z", updated_at: "x", sizing: [], ...over,
  });
  const serveOrders = async (orders: unknown[]) => {
    const { apiFetch } = await import("@/lib/api");
    (apiFetch as any).mockImplementation(async () => ({ as_of: "x", orders }));
    return apiFetch as any;
  };

  it("says what shaped an order's size, in words, and labels Claude's reason as Claude's", async () => {
    await serveOrders([order({ sizing: [{ kind: "claude_cut", deterministic_contracts: 3, sent_contracts: 1, reason: "Claude suggested 1" }] })]);
    withClient(<OrdersTable />);
    fireEvent.click(await screen.findByRole("button", { name: "All" }));
    expect(await screen.findByText("Claude's cut")).toBeInTheDocument();
    expect(screen.getByText("Sent 1 of 3 contracts.")).toBeInTheDocument();
    expect(screen.getByText(/Claude's reason:/)).toHaveTextContent("Claude's reason: Claude suggested 1");
  });

  it("words a rule's reason codes and does not call them Claude's", async () => {
    await serveOrders([order({ sizing: [{ kind: "regime_budget", deterministic_contracts: 2, sent_contracts: 1, reason: "trimmed (regime_budget)" }] })]);
    withClient(<OrdersTable />);
    fireEvent.click(await screen.findByRole("button", { name: "All" }));
    expect(await screen.findByText(/Rule:/)).toHaveTextContent("the market regime has shrunk the put budget");
    expect(screen.queryByText(/Claude's reason/)).toBeNull();
  });

  it("asks for the window on All and Rejected, never on Working", async () => {
    const api = await serveOrders([]);
    withClient(<OrdersTable days={90} />);
    await screen.findByText(/No working orders/i);
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    await screen.findByText(/No orders\./i);
    const paths = api.mock.calls.map((c: unknown[]) => String(c[0]));
    expect(paths).toContain("/options/orders?state=working&limit=200");
    expect(paths).toContain("/options/orders?state=all&days=90&limit=200");
  });

  it("says a working order is cancelled in IBKR for now", async () => {
    await serveOrders([]);
    withClient(<OrdersTable />);
    expect(await screen.findByText("A working order is cancelled in IBKR for now. The web cannot cancel one yet.")).toBeInTheDocument();
  });

  it("makes a partial fill the one flag word, and says when the list was cut at 200", async () => {
    await serveOrders(Array.from({ length: 200 }, (_, i) => order({ id: i + 1, candidate_id: `c${i}`, state: i === 0 ? "partial" : "filled" })));
    withClient(<OrdersTable />);
    fireEvent.click(await screen.findByRole("button", { name: "All" }));
    expect(await screen.findByText("Partial")).toHaveAttribute("data-tone", "flag");
    expect(screen.getByText("Showing the latest 200 orders. Choose a shorter window to see every order in it.")).toBeInTheDocument();
  });
  it("names the stock as a link, and a proposal's order also links to that proposal, in the same row", async () => {
    const { apiFetch } = await import("@/lib/api");
    const order = (id: number, approval_id: number | null) => ({
      as_of: "x", id, candidate_id: `c${id}`, approval_id, underlying: id === 1 ? "NVDA" : "AMD",
      strategy: "cash_secured_put", strike: 190.0, expiry: null, state: "submitted", limit_price: 3.25,
      filled_qty: 0, avg_fill_price: null, is_live: false, detail: null, created_at: "x", updated_at: "x",
    });
    (apiFetch as any).mockResolvedValue({ as_of: "x", orders: [order(1, 41), order(2, null)] });
    const { container } = withClient(<OrdersTable />);
    const nvda = await screen.findByRole("link", { name: "NVDA" });
    expect(nvda).toHaveAttribute("href", "/stock/NVDA");
    const row = nvda.closest("li") as HTMLElement;
    expect(within(row).getByRole("link", { name: "Proposal" })).toHaveAttribute("href", "/trades/41");
    const amd = screen.getByRole("link", { name: "AMD" });
    expect(amd).toHaveAttribute("href", "/stock/AMD");
    expect(within(amd.closest("li") as HTMLElement).queryByRole("link", { name: "Proposal" })).toBeNull();
    expectNoNestedInteractive(container);
  });
});