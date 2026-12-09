import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { apiFetch } from "@/lib/api";
import { OPEN_BOT_EVENT } from "@/lib/bot";
import { openSearch } from "@/lib/search";
import { CommandPalette } from "./CommandPalette";

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async (path: string) => ({
    as_of: "2026-09-02T00:00:00Z",
    query: path,
    results: path.includes("q=AAP")
      ? [
          { symbol: "AAP", name: "Advance Auto Parts", exchange: "NYSE", is_etf: false },
          { symbol: "AAPL", name: "Apple Inc.", exchange: "Nasdaq", is_etf: false },
        ]
      : path.includes("q=SPY")
        ? [{ symbol: "SPY", name: "SPDR S&P 500 ETF", exchange: "NYSE Arca", is_etf: true }]
        : [],
  })),
}));

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

/** The palette reads the portfolio's cached positions, so it renders inside a query client, as in the layout. */
function renderPalette(ui: React.ReactElement, qc: QueryClient = new QueryClient()) {
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const input = () => screen.getByRole("combobox", { name: "Search a ticker, company or page" });

function openWithShortcut() {
  fireEvent.keyDown(window, { key: "k", metaKey: true });
}

describe("CommandPalette", () => {
  beforeEach(() => push.mockClear());

  it("is closed until the shortcut fires", () => {
    renderPalette(<CommandPalette />);
    expect(screen.queryByPlaceholderText(/search/i)).toBeNull();
  });

  it("opens on meta+k and on ctrl+k", () => {
    const { unmount } = renderPalette(<CommandPalette />);
    openWithShortcut();
    expect(screen.getByPlaceholderText(/search/i)).toBeDefined();
    unmount();
    renderPalette(<CommandPalette />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByPlaceholderText(/search/i)).toBeDefined();
  });

  it("opens when anything calls openSearch(), so the rail, More and Research reach this one dialog", () => {
    renderPalette(<CommandPalette />);
    act(() => openSearch());
    expect(input()).toHaveFocus();
  });

  it("opens the bot sheet instead of navigating when Bot controls is chosen", () => {
    const seen = vi.fn();
    window.addEventListener(OPEN_BOT_EVENT, seen);
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "halt" } });
    fireEvent.click(screen.getByText("Bot controls"));
    window.removeEventListener(OPEN_BOT_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(push).not.toHaveBeenCalled();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("shows ticker results and navigates on select", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "AAP" } });
    await waitFor(() => expect(screen.getByText("Apple Inc.")).toBeDefined());
    fireEvent.click(screen.getByText("Apple Inc."));
    expect(push).toHaveBeenCalledWith("/stock/AAPL");
  });

  const BAC = { symbol: "BAC", name: "Bank of America", exchange: "NYSE", is_etf: false };
  const answerWith = (hits: unknown[]) =>
    vi.mocked(apiFetch).mockResolvedValueOnce({ as_of: "x", query: "BAC", results: hits } as never);
  const rowTitles = () => within(screen.getByRole("group", { name: "Tickers" })).getAllByRole("option").map((o) => o.firstChild?.textContent);
  const positions = (underlyings: string[], source = "monitor") => ({
    as_of: "x", source, degraded: false, groups: underlyings.map((u) => ({ as_of: "x", underlying: u, stock: null, options: [] })),
  });

  it("offers a ticker's news, ledger and positions beside its stock page", async () => {
    answerWith([BAC]);
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "BAC" } });
    await screen.findByText("Bank of America");
    expect(rowTitles()).toEqual(["BAC", "BAC news", "BAC in the ledger", "Your BAC positions"]);
  });

  it.each([
    ["BAC", "/stock/BAC"],
    ["BAC news", "/news/BAC"],
    ["BAC in the ledger", "/ledger/ticker/BAC"],
    ["Your BAC positions", "/portfolio?q=BAC"],
  ])("opens %s at %s", async (title, href) => {
    answerWith([BAC]);
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "BAC" } });
    await screen.findByText("Bank of America");
    fireEvent.click(within(screen.getByRole("group", { name: "Tickers" })).getByText(title).closest("[role=option]")!);
    expect(push).toHaveBeenCalledWith(href);
  });

  it("leaves out Your positions when the cached positions answered and hold no such name", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["portfolio", "positions"], positions(["AAPL"]));
    answerWith([BAC]);
    renderPalette(<CommandPalette />, qc);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "BAC" } });
    await screen.findByText("Bank of America");
    expect(rowTitles()).toEqual(["BAC", "BAC news", "BAC in the ledger"]);
  });

  it("offers Your positions when the cached positions hold the name", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["portfolio", "positions"], positions(["BAC"]));
    answerWith([BAC]);
    renderPalette(<CommandPalette />, qc);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "BAC" } });
    await screen.findByText("Bank of America");
    expect(rowTitles()).toContain("Your BAC positions");
  });

  it("offers Your positions when the positions read has no source, since unknown is never none", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["portfolio", "positions"], positions([], "none"));
    answerWith([BAC]);
    renderPalette(<CommandPalette />, qc);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "BAC" } });
    await screen.findByText("Bank of America");
    expect(rowTitles()).toContain("Your BAC positions");
  });

  it("lists the console's pages above the tickers, and opens a page", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "trades" } });
    const pages = screen.getByRole("group", { name: "Pages" });
    expect(pages).toHaveTextContent("Trades");
    fireEvent.click(screen.getAllByRole("option")[0]!);
    expect(push).toHaveBeenCalledWith("/trades");
  });

  it("marks an ETF in words", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "SPY" } });
    expect(await screen.findByText("ETF")).toBeInTheDocument();
  });

  it("moves through the results with the arrow keys and opens the active one with Enter", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "AAP" } });
    await screen.findByText("Apple Inc.");
    const options = screen.getAllByRole("option");
    // Each name offers four rows (its page, news, ledger, positions): AAP's four, then AAPL's four.
    expect(options).toHaveLength(8);
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    expect(input()).toHaveAttribute("aria-activedescendant", options[0]!.id);
    fireEvent.keyDown(input(), { key: "ArrowDown" });
    expect(input()).toHaveAttribute("aria-activedescendant", options[1]!.id);
    fireEvent.keyDown(input(), { key: "ArrowUp" });
    fireEvent.keyDown(input(), { key: "ArrowUp" });
    expect(input()).toHaveAttribute("aria-activedescendant", options[7]!.id);
    fireEvent.keyDown(input(), { key: "ArrowDown" });
    for (let i = 0; i < 4; i++) fireEvent.keyDown(input(), { key: "ArrowDown" });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(push).toHaveBeenCalledWith("/stock/AAPL");
  });

  it("says nothing matches only once the search has answered", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    expect(screen.getByRole("status")).toHaveTextContent("Type a ticker, a company or a page.");
    fireEvent.change(input(), { target: { value: "zzzz" } });
    expect(screen.getByRole("status")).not.toHaveTextContent("No ticker or page matches");
    expect(await screen.findByText('No ticker or page matches "zzzz".')).toBeInTheDocument();
  });

  it("says the tickers are being searched while the answer is pending and no page matches", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "zzzz" } });
    expect(screen.getByRole("status")).toHaveTextContent("Searching tickers.");
    expect(await screen.findByText('No ticker or page matches "zzzz".')).toBeInTheDocument();
    expect(screen.getByRole("status")).not.toHaveTextContent("Searching tickers.");
  });

  it("says the ticker search failed in words, and still lists the pages", async () => {
    vi.mocked(apiFetch).mockRejectedValueOnce(new Error("down"));
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "news" } });
    expect(await screen.findByText("Tickers could not be searched right now.")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Pages" })).toHaveTextContent("News");
  });

  it("closes on a tap on the scrim and on Close, which a phone has instead of Escape", () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.mouseDown(screen.getByTestId("search-scrim"));
    expect(screen.queryByRole("dialog")).toBeNull();
    openWithShortcut();
    fireEvent.mouseDown(screen.getByRole("dialog"));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders as a labelled dialog", () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    const dialog = screen.getByRole("dialog", { name: "Search the console" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
  });

  it("clears the search term and results on reopen, not stale from last time", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "AAP" } });
    await waitFor(() => expect(screen.getByText("Apple Inc.")).toBeDefined());

    fireEvent.keyDown(window, { key: "Escape" });
    openWithShortcut();

    expect((input() as HTMLInputElement).value).toBe("");
    expect(screen.queryByText("Apple Inc.")).toBeNull();
  });

  it("returns focus to whatever had it when the palette opened, once it closes", () => {
    renderPalette(
      <div>
        <button>Trigger</button>
        <CommandPalette />
      </div>,
    );
    const trigger = screen.getByRole("button", { name: "Trigger" });
    trigger.focus();
    openWithShortcut();
    expect(input()).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(document.activeElement).toBe(trigger);
  });

  it("carries no em dash in what it says", async () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "zzzz" } });
    await screen.findByText('No ticker or page matches "zzzz".');
    expect(screen.getByRole("dialog").textContent).not.toContain("—");
  });
});

describe("CommandPalette, review fixes", () => {
  beforeEach(() => push.mockClear());

  /** jsdom has no layout, so model `md:hidden` (display:none from 768px): an element with that class has no boxes. */
  function modelDesktopLayout() {
    const spy = vi
      .spyOn(HTMLElement.prototype, "getClientRects")
      .mockImplementation(function (this: HTMLElement) {
        return (this.classList.contains("md:hidden") ? [] : [{}]) as unknown as DOMRectList;
      });
    return () => spy.mockRestore();
  }

  it("keeps Tab inside the dialog on a desktop, where Close is hidden and the input is the only stop", () => {
    const restore = modelDesktopLayout();
    try {
      renderPalette(<CommandPalette />);
      openWithShortcut();
      input().focus();
      expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(false);
      expect(fireEvent.keyDown(document, { key: "Tab", shiftKey: true })).toBe(false);
    } finally {
      restore();
    }
  });

  it("keeps a late older ticker answer from clearing the newer one", async () => {
    type Resolve = (v: unknown) => void;
    let resolveOld: Resolve = () => {};
    let resolveNew: Resolve = () => {};
    vi.mocked(apiFetch)
      .mockImplementationOnce(() => new Promise((r) => (resolveOld = r)))
      .mockImplementationOnce(() => new Promise((r) => (resolveNew = r)));
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "AAP" } });
    await waitFor(() => expect(apiFetch).toHaveBeenLastCalledWith("/research/search?q=AAP"));
    fireEvent.change(input(), { target: { value: "SPY" } });
    await waitFor(() => expect(apiFetch).toHaveBeenLastCalledWith("/research/search?q=SPY"));
    await act(async () => {
      resolveNew({
        as_of: "x",
        query: "SPY",
        results: [{ symbol: "SPY", name: "SPDR S&P 500 ETF", exchange: "NYSE Arca", is_etf: true }],
      });
    });
    expect(await screen.findByText("SPDR S&P 500 ETF")).toBeInTheDocument();
    await act(async () => {
      resolveOld({ as_of: "x", query: "AAP", results: [] });
    });
    expect(screen.getByText("SPDR S&P 500 ETF")).toBeInTheDocument();
  });

  it("does not open the highlighted result when Enter confirms an IME composition", () => {
    renderPalette(<CommandPalette />);
    openWithShortcut();
    fireEvent.change(input(), { target: { value: "trades" } });
    fireEvent.keyDown(input(), { key: "Enter", isComposing: true });
    expect(push).not.toHaveBeenCalled();
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(push).toHaveBeenCalledWith("/trades");
  });
});

describe("CommandPalette, controlled open", () => {
  it("renders open when the open prop is true, with no shortcut needed", () => {
    renderPalette(<CommandPalette open onOpenChange={() => {}} />);
    expect(screen.getByPlaceholderText(/search/i)).toBeDefined();
  });

  it("stays closed when the open prop is false", () => {
    renderPalette(<CommandPalette open={false} onOpenChange={() => {}} />);
    expect(screen.queryByPlaceholderText(/search/i)).toBeNull();
  });

  it("calls onOpenChange(false) on Escape rather than managing its own state", () => {
    const onOpenChange = vi.fn();
    renderPalette(<CommandPalette open onOpenChange={onOpenChange} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
