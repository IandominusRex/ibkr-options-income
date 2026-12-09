import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";

const nav = vi.hoisted(() => ({ replace: vi.fn(), params: new URLSearchParams(), listeners: new Set<() => void>() }));
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  return {
  useRouter: () => ({ replace: nav.replace }),
  // Reactive, so a test can change the address from outside the view (the palette's row).
  useSearchParams: () =>
    useSyncExternalStore(
      (l) => {
        nav.listeners.add(l);
        return () => nav.listeners.delete(l);
      },
      () => nav.params,
      () => nav.params,
    ),
  usePathname: () => "/portfolio",
  };
});
beforeEach(() => {
  nav.replace.mockReset();
  nav.params = new URLSearchParams();
});

import { CampaignsView } from "./CampaignsView";

const leg = (id: string, over: Record<string, unknown> = {}) => ({
  as_of: "", candidate_id: id, strategy: "cash_secured_put", right: "P", strike: 180,
  expiry: "2026-11-20", known: true, ...over,
});
const campaign = (over: Record<string, unknown> = {}) => ({
  as_of: "", campaign_id: "c1", symbol: "NVDA", status: "open", opened_date: "2026-10-01",
  closed_date: null, legs: [leg("a"), leg("b")], total_premium_collected: 600, total_debit_paid: 0,
  net_premium: 600, assigned: false, adjusted_cost_basis: null, realized_stock_pnl: null, ...over,
});
const serve = (campaigns: unknown[]) =>
  renderWithQuery(<CampaignsView />, { "/portfolio/campaigns": { as_of: "", campaigns } });
const campaignCalls = () => apiFetchMock.mock.calls.map((c) => c[0]).filter((p) => String(p).startsWith("/portfolio/campaigns"));

describe("CampaignsView", () => {
  it("shows a thread with its status, its dates and its net premium, said to be before commissions", async () => {
    serve([campaign()]);
    expect(await screen.findByRole("heading", { name: "NVDA" })).toBeInTheDocument();
    const card = screen.getByRole("article");
    // "Open" is also a chip above the list, so the status word is read inside the card.
    expect(within(card).getByText("Open")).toBeInTheDocument();
    expect(within(card).getByText("Opened Oct 1, 2026 · 2 legs")).toBeInTheDocument();
    expect(within(card).getByText("+$600.00")).toBeInTheDocument();
    expect(within(card).getByText("net premium, before commissions")).toBeInTheDocument();
  });

  it("gives a closed thread's span and writes a loss with a real minus", async () => {
    serve([campaign({ status: "closed", closed_date: "2026-10-20", net_premium: -120 })]);
    const card = (await screen.findByRole("heading", { name: "NVDA" })).closest("article") as HTMLElement;
    expect(within(card).getByText("Oct 1, 2026 to Oct 20, 2026 · 2 legs")).toBeInTheDocument();
    expect(within(card).getByText("Closed")).toBeInTheDocument();
    expect(within(card).getByText("−$120.00")).toBeInTheDocument();
  });

  it("shows an assigned thread's adjusted cost basis and realised stock P&L, and an unassigned one's neither", async () => {
    serve([
      campaign({ assigned: true, adjusted_cost_basis: 172.4, realized_stock_pnl: 250 }),
      campaign({ campaign_id: "c2", symbol: "AMD" }),
    ]);
    const group = await screen.findByRole("group", { name: "NVDA assigned shares" });
    expect(within(group).getByText("$172.40")).toBeInTheDocument();
    expect(within(group).getByText("+$250.00")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "AMD assigned shares" })).toBeNull();
  });

  it("renders an unknown basis as a hatched n/a, never $0", async () => {
    serve([campaign({ assigned: true, adjusted_cost_basis: null, realized_stock_pnl: null })]);
    const group = await screen.findByRole("group", { name: "NVDA assigned shares" });
    const na = within(group).getAllByText("n/a");
    expect(na).toHaveLength(2);
    expect(na[0].closest("dd")).toHaveClass("hatch");
    expect(screen.queryByText("$0")).toBeNull();
  });

  it("keeps the legs behind a disclosure, and says when a leg's record was pruned", async () => {
    serve([campaign({ legs: [leg("a"), leg("b", { known: false, right: null, strike: null, expiry: null })] })]);
    const known = await screen.findByText("CSP $180 put");
    expect(known).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /2 legs/ }));
    expect(known).toBeVisible();
    expect(screen.getByText("Leg unavailable")).toBeVisible();
    expect(screen.getByText("b")).toBeInTheDocument();
  });

  it("links a campaign's name and each known leg with its contract, and a pruned leg stays plain", async () => {
    const { container } = serve([
      campaign({
        legs: [leg("a"), leg("b", { known: false, right: null, strike: null, expiry: null }), leg("c", { expiry: null })],
      }),
    ]);
    const card = (await screen.findByRole("heading", { name: "NVDA" })).closest("article") as HTMLElement;
    expect(within(card).getByRole("link", { name: "NVDA" })).toHaveAttribute("href", "/stock/NVDA");
    fireEvent.click(within(card).getByRole("button", { name: /3 legs/ }));
    const contract = within(card).getByRole("link", { name: "CSP $180 put" });
    expect(contract).toHaveAttribute("href", "/positions/NVDA/2026-11-20_P180");
    // A leg with no expiry has no page address, and a pruned leg has none either: text, not a link.
    expect(within(card).getAllByRole("link").map((l) => l.getAttribute("href"))).toEqual([
      "/stock/NVDA",
      "/positions/NVDA/2026-11-20_P180",
    ]);
    expect(within(card).getByText("Leg unavailable")).toBeInTheDocument();
    expectNoNestedInteractive(container);
  });

  it("asks the API for the status and symbol the address holds, not a client-side filter", async () => {
    nav.params = new URLSearchParams("view=campaigns&symbol=BAC&status=open");
    serve([campaign({ symbol: "BAC" })]);
    await screen.findByRole("heading", { name: "BAC" });
    expect(campaignCalls()).toContain("/portfolio/campaigns?status=open&symbol=BAC");
    expect(screen.getByLabelText("Symbol")).toHaveValue("BAC");
    expect(screen.getByRole("button", { name: "Open" })).toHaveAttribute("aria-pressed", "true");
  });

  it("writes a chosen status and a typed symbol to the address with replace", async () => {
    nav.params = new URLSearchParams("view=campaigns");
    serve([campaign()]);
    await screen.findByRole("heading", { name: "NVDA" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/portfolio?view=campaigns&status=open", { scroll: false });
    fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "nvda" } });
    expect(nav.replace).toHaveBeenLastCalledWith("/portfolio?view=campaigns&symbol=NVDA", { scroll: false });
    await waitFor(() => expect(campaignCalls()).toContain("/portfolio/campaigns?symbol=NVDA"));
    fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "" } });
    expect(nav.replace).toHaveBeenLastCalledWith("/portfolio?view=campaigns", { scroll: false });
  });

  it("says nothing matches the filters, in words", async () => {
    serve([]);
    expect(await screen.findByText("No campaigns match the current filters.")).toBeInTheDocument();
  });

  it("says it could not load, and that it tries again", async () => {
    renderWithQuery(<CampaignsView />, {});
    expect(await screen.findByText("Could not load campaigns.")).toBeInTheDocument();
    expect(screen.getByText("It tries again every 30 seconds.")).toBeInTheDocument();
  });
});

const setAddress = (q: string) =>
  act(() => {
    nav.params = new URLSearchParams(q);
    nav.listeners.forEach((l) => l());
  });

describe("CampaignsView follows the address", () => {
  it("asks for a symbol the address gains while the page is showing", async () => {
    nav.params = new URLSearchParams("view=campaigns");
    serve([campaign()]);
    await screen.findByRole("heading", { name: "NVDA" });
    setAddress("view=campaigns&symbol=BAC");
    expect(screen.getByLabelText("Symbol")).toHaveValue("BAC");
    await waitFor(() => expect(campaignCalls()).toContain("/portfolio/campaigns?symbol=BAC"));
  });

  it("keeps a multi-word entry that the view itself wrote as an empty address", async () => {
    nav.params = new URLSearchParams("view=campaigns&symbol=BAC");
    serve([campaign()]);
    await screen.findByLabelText("Symbol");
    fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "bac inc" } });
    setAddress("view=campaigns");
    expect(screen.getByLabelText("Symbol")).toHaveValue("bac inc");
  });
});
