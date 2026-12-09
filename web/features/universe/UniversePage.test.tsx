import { cleanup, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
const nav = vi.hoisted(() => ({ pathname: "/research/universe", query: "" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.query),
}));
import { UniversePage } from "./UniversePage";

const entry = (symbol: string) => ({ symbol, overridden: false, removed: false, created_by: null, created_at: null });

const universe = {
  as_of: "x",
  lists: [
    { name: "indexes", overridable: false, entries: [entry("SPY")] },
    { name: "watchlist", overridable: true, entries: [entry("PLTR")] },
    { name: "would_own", overridable: true, entries: [entry("NVDA"), entry("KO")] },
    { name: "actively_wheeling", overridable: false, entries: [entry("NVDA")] },
  ],
  sectors: { NVDA: "Semis" },
  strike_bands: {},
  editable: true,
};

const controls = {
  as_of: "", autonomy: { level: "approve", label: "Approve each trade" }, rungs: [], halted: false,
  halt_reason: null, halted_at: null, mode: "paper", drain_healthy: true, drain_last_seen: null, pending_commands: 0,
};

describe("UniversePage", () => {
  it("leads back to Research, then the title and what can be changed here", async () => {
    renderWithQuery(<UniversePage />, { "/universe": universe, "/options/controls": controls });
    expect(screen.getByRole("link", { name: "Back to Research" })).toHaveAttribute("href", "/research");
    expect(screen.getByRole("heading", { level: 1, name: "Universe" })).toBeInTheDocument();
    expect(screen.getByText(/Would own and Watchlist take add and remove here/)).toBeInTheDocument();
  });

  it("draws one card per list, in the API's order, with each list's count", async () => {
    renderWithQuery(<UniversePage />, { "/universe": universe, "/options/controls": controls });
    await screen.findByRole("heading", { level: 2, name: "Indexes" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Indexes",
      "Watchlist",
      "Would own",
      "Actively wheeling",
    ]);
    expect(screen.getAllByText("2 names")).toHaveLength(1);
    expect(screen.getByTestId("wheeling-tag-NVDA")).toHaveTextContent("Wheeling");
    expect(screen.getByTestId("dip-watch-tag-KO")).toHaveTextContent("Dip-watch");
  });

  it("holds its place while loading, and says a failed read in words", async () => {
    apiFetchMock.mockImplementation(() => new Promise(() => {}));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const first = render(
      <QueryClientProvider client={qc}>
        <UniversePage />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status", { name: "Loading the universe" })).toBeInTheDocument();
    first.unmount();
    apiFetchMock.mockImplementation(async () => {
      throw new Error("down");
    });
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc2}>
        <UniversePage />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("The universe could not be loaded right now.")).toBeInTheDocument();
  });
});

describe("UniversePage, from the Weekly candidates page", () => {
  const open = (query: string) => {
    nav.query = query;
    return renderWithQuery(<UniversePage />, { "/universe": universe, "/options/controls": controls, "/research/search": { as_of: "x", query: "x", results: [] } });
  };

  it("says where new names come from, under the title, as a link", async () => {
    open("");
    expect(screen.getByText(/New names to consider:/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Weekly candidates" })).toHaveAttribute("href", "/research/candidates");
    nav.query = "";
  });

  it("opens with the name from ?add= in the field of the list ?list= names, and sends nothing", async () => {
    const view = open("add=nvda&list=would_own");
    const field = await screen.findByLabelText("Add a name to Would own");
    expect(field).toHaveValue("NVDA");
    expect(field).toHaveFocus();
    expect(screen.getByLabelText("Add a name to Watchlist")).toHaveValue("");
    expect(view.container.querySelector('[role="dialog"]')).toBeNull();
    expect(apiFetchMock.mock.calls.every(([path]) => !String(path).includes("/commands"))).toBe(true);
    nav.query = "";
  });

  it("defaults to the watchlist, and ignores a name it does not accept, and reads a list it does not accept as the watchlist", async () => {
    open("add=AMD");
    expect(await screen.findByLabelText("Add a name to Watchlist")).toHaveValue("AMD");
    cleanup();
    open("add=<b>&list=watchlist");
    expect(await screen.findByLabelText("Add a name to Watchlist")).toHaveValue("");
    cleanup();
    open("add=AMD&list=indexes"); // a list the web cannot change reads as the default, the watchlist
    expect(await screen.findByLabelText("Add a name to Watchlist")).toHaveValue("AMD");
    expect(screen.getByLabelText("Add a name to Would own")).toHaveValue("");
    nav.query = "";
  });
});
