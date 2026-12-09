import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
import { YourName } from "./YourName";

afterEach(cleanup);

const NOW = "2026-12-09T15:00:00Z";
const put = {
  as_of: NOW, symbol: "BAC  261218P00042000", right: "P", strike: 42, expiry: "2026-12-18", dte: 9, contracts: 1, short: true,
  delta: -0.2, delta_source: "ibkr", market_price: 0.3, market_value: -30, unrealized_pnl: 70, moneyness: "otm",
  assignment_risk: false,
};
const positions = (groups: unknown[], source = "monitor") => ({ as_of: NOW, source, degraded: false, groups });
const group = (u: string, options: unknown[] = [put]) => ({ as_of: NOW, underlying: u, stock: null, options });
const valuePositions = (list: unknown[], available = true) => ({ as_of: NOW, available, status: "open", positions: list });
const vpos = { id: 3, symbol: "BAC", list_name: "deep_value", status: "open", shares: 20, avg_cost: 40, mark: 42, next_exit: null };
const approval = (id: number, over: Record<string, unknown> = {}) => ({
  as_of: "", id, candidate_id: `c${id}`, status: "approved", underlying: "BAC", strategy: "cash_secured_put", right: "P",
  strike: 42, expiry: "2026-12-18", contracts: 1, premium: 1, blended_score: 1, created_at: "2026-12-08T15:00:00Z",
  expires_at: null, decided_at: null, order_state: "filled", source: "scan", review: null, rationale_tags: [], ...over,
});
const proposals = (list: unknown[]) => ({ as_of: NOW, approvals: list });
const never = new Promise(() => {});

/** The answers of `ok()`, with the named paths failing (or replaced by the given body). */
function mountFailing(over: Record<string, unknown>) {
  const answers = ok(over);
  apiFetchMock.mockImplementation(async (path: string) => {
    const a = answers[path];
    if (a === "fail") throw new Error("down");
    if (a === undefined) throw new Error(`unmocked ${path}`);
    return a;
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <YourName symbol="BAC" />
    </QueryClientProvider>,
  );
}

const ok = (over: Record<string, unknown> = {}): Record<string, unknown> => ({
  "/portfolio/positions": positions([group("BAC"), group("KO")]),
  "/value/positions?status=open": valuePositions([vpos, { ...vpos, id: 4, symbol: "KO" }]),
  "/options/approvals?symbol=BAC&status=all&limit=5": proposals([approval(7), approval(6, { status: "expired", order_state: null })]),
  "/value/BAC": { as_of: NOW, available: true, symbol: "BAC", computed: "stored", file: null },
  ...over,
});

describe("YourName", () => {
  it("lists the name's positions as Home shows them, then its recent proposals, each a row link", async () => {
    const { container } = renderWithQuery(<YourName symbol="bac" />, ok());
    const card = await screen.findByRole("region", { name: "Your BAC" });
    await within(card).findByRole("link", { name: /BAC \$42 put/ });
    expect(within(card).getByRole("link", { name: /BAC \$42 put/ })).toHaveAttribute("href", "/positions/BAC/2026-12-18_P42");
    expect(within(card).getByRole("link", { name: /BAC · 20 shares/ })).toHaveAttribute("href", "/stock/BAC#value-block-BAC");
    expect(within(card).queryByText(/KO/)).toBeNull();
    expect(within(card).getByRole("heading", { level: 3, name: "Recent proposals" })).toBeInTheDocument();
    expect(within(card).getByText("The last two weeks or so")).toBeInTheDocument();
    const rows = within(card).getAllByRole("link", { name: /Sell \$42 put/ });
    expect(rows.map((r) => r.getAttribute("href"))).toEqual(["/trades/7", "/trades/6"]);
    expectNoNestedInteractive(container);
  });

  it("asks for the name's proposals only, newest five of every status", async () => {
    renderWithQuery(<YourName symbol="BAC" />, ok());
    await screen.findByRole("heading", { name: "Recent proposals" });
    expect(apiFetchMock.mock.calls.some((c) => c[0] === "/options/approvals?symbol=BAC&status=all&limit=5")).toBe(true);
  });

  it("says nothing is held or proposed, and offers the Value file when the book has one", async () => {
    renderWithQuery(
      <YourName symbol="BAC" />,
      ok({
        "/portfolio/positions": positions([group("KO")]),
        "/value/positions?status=open": valuePositions([]),
        "/options/approvals?symbol=BAC&status=all&limit=5": proposals([]),
        "/value/BAC": { as_of: NOW, available: true, symbol: "BAC", computed: "stored", file: { symbol: "BAC" } },
      }),
    );
    expect(await screen.findByText(/You hold no BAC and nothing is proposed\./)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("link", { name: "Value file" })).toHaveAttribute("href", "/stock/BAC#value-block-BAC"));
  });

  it("offers no Value file link when the name has none", async () => {
    renderWithQuery(
      <YourName symbol="BAC" />,
      ok({
        "/portfolio/positions": positions([]),
        "/value/positions?status=open": valuePositions([]),
        "/options/approvals?symbol=BAC&status=all&limit=5": proposals([]),
      }),
    );
    expect(await screen.findByText(/You hold no BAC and nothing is proposed\./)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Value file" })).toBeNull();
  });

  it("a failed positions read is a sentence, never none", async () => {
    mountFailing({ "/portfolio/positions": "fail" });
    expect(await screen.findByText("Your BAC positions could not be loaded right now.")).toBeInTheDocument();
    expect(screen.queryByText(/You hold no/)).toBeNull();
  });

  it("a failed proposals read is a sentence too, beside the positions that did load", async () => {
    mountFailing({ "/options/approvals?symbol=BAC&status=all&limit=5": "fail" });
    expect(await screen.findByText("Recent BAC proposals could not be loaded right now.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /BAC \$42 put/ })).toBeInTheDocument();
    expect(screen.queryByText(/You hold no/)).toBeNull();
  });

  it("an unread value book is said, and does not read as no shares", async () => {
    mountFailing({ "/value/positions?status=open": "fail", "/portfolio/positions": positions([]), "/options/approvals?symbol=BAC&status=all&limit=5": proposals([]) });
    expect(await screen.findByText("The value book could not be read, so its BAC shares are not listed.")).toBeInTheDocument();
    expect(screen.queryByText(/You hold no/)).toBeNull();
  });

  it("holds its place while the reads are pending", () => {
    apiFetchMock.mockImplementation(() => never as Promise<unknown>);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <YourName symbol="BAC" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status", { name: "Loading your BAC positions" })).toBeInTheDocument();
  });
});
