import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
import { chooseOption } from "@/lib/test-pick";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { TradesView } from "./TradesView";
import type { LedgerTrade } from "./types";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/ledger/trades",
}));

const ISO = new Date().toISOString();

function aTrade(over: Partial<LedgerTrade> = {}): LedgerTrade {
  return {
    order_key: "0123456789abcdef", underlying: "NVDA", currency: "USD", side: "Sell", right: "P",
    strike: 138, expiry: "2025-06-27", multiplier: 100, lots: 1, order_date: "2025-06-17",
    open_time: ISO, close_date: "2025-06-27", dte: 10, days_held: 10, premium: 131,
    open_commission: -1.04, closes: [], outcome: "Bought back", computed_outcome: "Bought back",
    outcome_overridden: false, mixed_close: false, capital: 13800, pct_profit: 34.6467,
    net_pnl: 127, return_pct: 0.92, annualised_net_pct: 33.6, stock_gain: null, book: "manual",
    rolled_from: null, rolled_to: null, ibkr_realized_pnl: 127.69, exec_row_ids: [1, 2],
    notes: "", tags: [], exclude_from_stats: false, ...over,
  };
}

describe("TradesView", () => {
  it("renders the sheet columns and the sheet percentage", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} } });
    expect(await screen.findByText("34.65%")).toBeInTheDocument();
    for (const h of ["Sell/Buy", "Put/Call", "Order Date", "Expiry", "Ticker", "Lots", "Strike", "Premium", "Outcome", "DTE", "% Profit"]) {
      expect(screen.getByRole("columnheader", { name: h })).toBeInTheDocument();
    }
  });

  it("reads a hatched n/a for a called-away trade whose stock gain is unknown, and a blank for any other", async () => {
    renderWithQuery(<TradesView />, {
      "/ledger/trades": {
        as_of: ISO, n: 3, filters: {},
        trades: [
          aTrade({ order_key: "a", underlying: "AAA", outcome: "Called away", stock_gain: null }),
          aTrade({ order_key: "b", underlying: "BBB", outcome: "Expired", stock_gain: null }),
          aTrade({ order_key: "c", underlying: "CCC", outcome: "Called away", stock_gain: 250 }),
        ],
      },
    });
    const cell = async (ticker: string) => {
      const row = (await screen.findByText(ticker)).closest("tr") as HTMLElement;
      const head = screen.getAllByRole("columnheader").findIndex((h) => h.textContent === "Stock gain");
      return within(row).getAllByRole("cell")[head];
    };
    const called = await cell("AAA");
    expect(within(called).getByText("n/a")).toHaveClass("hatch");
    expect((await cell("BBB")).textContent).toBe("");
    expect((await cell("CCC")).textContent).toMatch(/250/);
  });

  it("puts the filters into the request and the CSV link", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} } });
    fireEvent.change(await screen.findByLabelText("Ticker"), { target: { value: "amzn" } });
    chooseOption(screen.getByLabelText("Outcome"), "Expired");
    await waitFor(() => {
      const paths = apiFetchMock.mock.calls.map((c) => String(c[0]));
      expect(paths.some((p) => p.includes("symbol=AMZN") && p.includes("outcome=Expired"))).toBe(true);
    });
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toContain("symbol=AMZN");
  });

  it("saves notes through a ledger_annotate command", async () => {
    renderWithQuery(<TradesView />, {
      "/ledger/trades/0123456789abcdef": { as_of: ISO, trade: aTrade(), executions: [] },
      "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} },
      "/commands/77": { id: 77, kind: "ledger_annotate", status: "applied", result: {}, needs_confirmation: false, confirm_token: null, created_at: ISO, applied_at: ISO, as_of: ISO },
      "/commands": { id: 77, kind: "ledger_annotate", status: "pending", result: null, needs_confirmation: false, confirm_token: null, created_at: ISO, applied_at: null, as_of: ISO, created: true },
    });
    fireEvent.click(await screen.findByText("NVDA"));
    fireEvent.change(await screen.findByLabelText("Notes"), { target: { value: "near-zero buyback" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      const post = apiFetchMock.mock.calls.find((c) => c[0] === "/commands");
      expect(post).toBeTruthy();
      const body = JSON.parse((post![1] as RequestInit).body as string);
      expect(body).toMatchObject({ kind: "ledger_annotate", payload: { order_key: "0123456789abcdef", notes: "near-zero buyback" } });
    });
    expect(await screen.findByText("Saved")).toBeInTheDocument();
  });

  it("filters by the spreads book", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} } });
    chooseOption(await screen.findByLabelText("Book"), "Spreads");
    await waitFor(() => {
      const paths = apiFetchMock.mock.calls.map((c) => String(c[0]));
      expect(paths.some((p) => p.includes("book=spreads"))).toBe(true);
    });
  });

  it("leads back to the Ledger view, and its page has a heading", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} } });
    expect(await screen.findByRole("link", { name: "Back to Activity, Ledger" })).toHaveAttribute("href", "/activity?view=ledger");
    expect(screen.getByRole("heading", { level: 1, name: "Ledger trades" })).toBeInTheDocument();
  });

  it("has neither the back link nor the heading when pinned to a ticker", async () => {
    renderWithQuery(<TradesView fixedSymbol="NVDA" />, { "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} } });
    await screen.findByText("0 trades");
    expect(screen.queryByRole("link", { name: "Back to Activity, Ledger" })).toBeNull();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });

  it("opens a trade from the keyboard as well as the mouse", async () => {
    renderWithQuery(<TradesView />, {
      "/ledger/trades/0123456789abcdef": { as_of: ISO, trade: aTrade(), executions: [] },
      "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} },
    });
    const row = (await screen.findByText("NVDA")).closest("tr") as HTMLElement;
    expect(row).toHaveAttribute("tabindex", "0");
    fireEvent.keyDown(row, { key: "Enter" });
    expect(await screen.findByRole("dialog", { name: "Trade" })).toBeInTheDocument();
  });

  it("shows the trade in the app's sheet and closes it", async () => {
    renderWithQuery(<TradesView />, {
      "/ledger/trades/0123456789abcdef": { as_of: ISO, trade: aTrade(), executions: [] },
      "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} },
    });
    fireEvent.click(await screen.findByText("NVDA"));
    const dialog = await screen.findByRole("dialog", { name: "Trade" });
    expect(await within(dialog).findByLabelText("Notes")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("holds no link in a trades row, because the row itself opens the trade (rule R1)", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} } });
    const row = (await screen.findByText("NVDA")).closest("tr") as HTMLElement;
    expect(within(row).queryByRole("link")).toBeNull();
    expectNoNestedInteractive(row);
  });

  it("links the trade's stock in the ledger and its contract from the panel, the row's destination", async () => {
    renderWithQuery(<TradesView />, {
      "/ledger/trades/0123456789abcdef": { as_of: ISO, trade: aTrade(), executions: [] },
      "/ledger/trades": { as_of: ISO, n: 1, trades: [aTrade()], filters: {} },
    });
    fireEvent.click(await screen.findByText("NVDA"));
    const dialog = await screen.findByRole("dialog", { name: "Trade" });
    expect(await within(dialog).findByRole("link", { name: "NVDA in the ledger" })).toHaveAttribute("href", "/ledger/ticker/NVDA");
    expect(within(dialog).getByRole("link", { name: "NVDA $138 put" })).toHaveAttribute("href", "/positions/NVDA/2025-06-27_P138");
    expectNoNestedInteractive(dialog);
  });

  it("keeps the page in one column that cannot outgrow the phone, so the sheet scrolls inside its card", async () => {
    renderWithQuery(<TradesView />, { "/ledger/trades": { as_of: ISO, n: 0, trades: [], filters: {} } });
    expect(await screen.findByTestId("trades-view")).toHaveClass("grid-cols-1");
  });
});
