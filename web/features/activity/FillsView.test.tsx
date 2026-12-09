import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";

const nav = vi.hoisted(() => ({ replace: vi.fn(), params: new URLSearchParams() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: nav.replace }),
  useSearchParams: () => nav.params,
  usePathname: () => "/activity",
}));
beforeEach(() => {
  nav.replace.mockReset();
  nav.params = new URLSearchParams();
});

import { FillsView } from "./FillsView";

const world = (over: Record<string, unknown> = {}) => ({
  "/options/orders": { as_of: "", orders: [] },
  "/options/fills": { as_of: "", fills: [] },
  "/spreads/orders": { as_of: "", available: true, underlying: "SPY", orders: [] },
  "/ledger/executions": {
    as_of: "", days: 30, limit: 200, truncated: false,
    executions: [{
      id: 1, source: "live", exec_id: "e1", trade_time: "2026-10-22T18:31:07Z", trade_date: "2026-10-22",
      underlying: "NVDA", sec_type: "OPT", right: "P", strike: 165, expiry: "2026-11-20", multiplier: 100,
      currency: "USD", quantity: -1, price: 2.35, proceeds: 235, commission: -1.3, codes: "O", book: "system",
      ib_order_id: 11, perm_id: 900,
    }],
  },
  ...over,
});
const calls = () => apiFetchMock.mock.calls.map((c) => String(c[0]));

describe("FillsView", () => {
  it("opens on the system's orders and says whose record it is", async () => {
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByText(/The system's record: the wheel orders it sent to IBKR/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Orders" })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText(/No working orders/i)).toBeInTheDocument();
  });

  it("opens with one sentence on what the page lists, true to its three lists", async () => {
    renderWithQuery(<FillsView />, world());
    expect(
      await screen.findByText(
        "The system's orders and fills (the wheel, then credit spreads) and IBKR's own executions, in three lists that are never merged.",
      ),
    ).toBeInTheDocument();
  });

  it("ends with where each day's trades and their reasons are", async () => {
    renderWithQuery(<FillsView />, world());
    const link = await screen.findByRole("link", { name: "Trades, History" });
    expect(link).toHaveAttribute("href", "/trades?view=history");
    expect(link.parentElement).toHaveTextContent("Each day's trades, with their reasons, are under Trades, History.");
  });

  it("shows the system's fills and the credit-spread fills under their own headings", async () => {
    nav.params = new URLSearchParams("view=fills&list=fills");
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByRole("heading", { name: "Wheel" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Credit spreads" })).toBeInTheDocument();
    expect(await screen.findByText("No fills in the last 30 days.")).toBeInTheDocument();
    expect(await screen.findByText("No credit spread orders in the last 30 days.")).toBeInTheDocument();
  });

  it("keeps IBKR's executions apart, with their own source line, and does not reconcile them", async () => {
    nav.params = new URLSearchParams("view=fills&list=ibkr");
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByText("Sold 1 NVDA $165 put · Nov 20")).toBeInTheDocument();
    expect(screen.getByText(/IBKR's record: every execution the ledger holds/)).toBeInTheDocument();
    expect(screen.getByText(/if they disagree, the disagreement is the finding/)).toBeInTheDocument();
    // The system's own fills list is empty in this world, and this view does not pretend otherwise.
    expect(screen.queryByText("No fills in the last 30 days.")).toBeNull();
  });

  it("passes the window in the address to every list", async () => {
    nav.params = new URLSearchParams("view=fills&list=fills&days=90");
    const { unmount } = renderWithQuery(<FillsView />, world());
    await screen.findByText("No fills in the last 90 days.");
    const seen = calls();
    expect(seen).toContain("/options/fills?days=90&limit=500");
    expect(seen).toContain("/spreads/orders?days=90&limit=200");
    unmount();
    nav.params = new URLSearchParams("view=fills&list=ibkr&days=90");
    renderWithQuery(<FillsView />, world());
    await screen.findByText("Sold 1 NVDA $165 put · Nov 20");
    expect(calls()).toContain("/ledger/executions?days=90&limit=200");
  });

  it("defaults the window to 30 days", async () => {
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByRole("button", { name: "30 days" })).toHaveAttribute("aria-pressed", "true");
  });

  it("reads the list and the window from the address", async () => {
    nav.params = new URLSearchParams("view=fills&list=fills&days=7");
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByRole("button", { name: "Fills" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "7 days" })).toHaveAttribute("aria-pressed", "true");
  });

  it("a list or window the page does not offer reads as Orders and 30 days", async () => {
    nav.params = new URLSearchParams("view=fills&list=nope&days=45");
    renderWithQuery(<FillsView />, world());
    expect(await screen.findByRole("button", { name: "Orders" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "30 days" })).toHaveAttribute("aria-pressed", "true");
  });

  it("writes the list and the window to the address, keeping the view, and the bare form for the defaults", async () => {
    nav.params = new URLSearchParams("view=fills");
    renderWithQuery(<FillsView />, world());
    fireEvent.click(await screen.findByRole("button", { name: "At IBKR" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/activity?view=fills&list=ibkr", { scroll: false });
    fireEvent.click(screen.getByRole("button", { name: "A year" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/activity?view=fills&days=365", { scroll: false });
    fireEvent.click(screen.getByRole("button", { name: "30 days" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/activity?view=fills", { scroll: false });
  });
});
