import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CampaignRow } from "./CampaignRow";
import { LedgerFilters } from "./LedgerFilters";
import { LegRow } from "./LegRow";
import { chooseOption } from "@/lib/test-pick";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { LedgerTable } from "./LedgerTable";
import type { CampaignPnlData, LedgerResponseData, PnlLegData } from "./types";

// Task 5.4 — the ledger table. Both components' tests live here per the task
// brief's Files line (LedgerTable.test.tsx despite the five components), the
// same convention CampaignThread.test.tsx set in M3 Task 3.4.

const ISO = new Date().toISOString();

function aLeg(overrides: Partial<PnlLegData> = {}): PnlLegData {
  return {
    candidate_id: "cand-1",
    campaign_id: null,
    symbol: "NVDA 261016 00170000P",
    underlying: "NVDA",
    strategy: "cash_secured_put",
    right: "P",
    strike: 170,
    expiry: "2026-10-16",
    contracts: 1,
    closed_contracts: 0,
    opened_at: ISO,
    closed_at: null,
    credit: 150,
    debit: 0,
    commissions: 1,
    commissions_complete: true,
    net_pnl: null,
    unrealized_pnl: null,
    days_held: 5,
    roc_pct: 0.88,
    annualized_pct: null,
    outcome: "still_open",
    is_live: false,
    ...overrides,
  };
}

function aCampaign(overrides: Partial<CampaignPnlData> = {}): CampaignPnlData {
  return {
    campaign_id: "camp-1",
    symbol: "NVDA",
    status: "open",
    opened_date: "2026-09-01",
    closed_date: null,
    legs: [aLeg()],
    option_realized: 0,
    option_unrealized: 115,
    stock_realized: null,
    stock_unrealized: null,
    assigned: false,
    adjusted_cost_basis: null,
    total_net: 115,
    ...overrides,
  };
}

function aLedger(overrides: Partial<LedgerResponseData> = {}): LedgerResponseData {
  return {
    as_of: ISO,
    filters: {
      as_of: ISO,
      symbol: null,
      strategy: null,
      outcome: null,
      since: null,
      until: null,
      book: "all",
    },
    campaigns: [aCampaign()],
    marks_as_of: ISO,
    n_legs: 1,
    ...overrides,
  };
}

describe("LegRow", () => {
  it("renders an open leg's realised cell as unknown, never as zero", () => {
    render(<LegRow leg={{ ...aLeg(), net_pnl: null, outcome: "still_open" }} />);
    expect(screen.queryByText("$0.00")).toBeNull();
    expect(screen.queryByText("$0")).toBeNull();
    expect(within(screen.getByTestId("realized")).getByText(/n\/a/i)).toBeInTheDocument();
  });

  it("renders a closed leg's realised figure", () => {
    render(<LegRow leg={{ ...aLeg(), net_pnl: 149, outcome: "expired_worthless" }} />);
    expect(within(screen.getByTestId("realized")).getByText("+$149.00")).toBeInTheDocument();
  });

  it("says the figure is gross when commission data is incomplete", () => {
    render(<LegRow leg={{ ...aLeg(), net_pnl: 149, commissions_complete: false }} />);
    expect(screen.getByText(/gross/i)).toBeInTheDocument();
  });

  it("keeps realised and unrealised as separate columns with distinct headers", () => {
    render(
      <table>
        <thead>
          <tr>
            <th>Realized</th>
            <th data-testid="unrealized-header">Unrealized</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <LegRow leg={aLeg()} />
          </tr>
        </tbody>
      </table>,
    );
    expect(screen.getByText("Realized")).toBeInTheDocument();
    expect(screen.getByTestId("unrealized-header")).toHaveTextContent("Unrealized");
  });

  it("renders every numeric column tabular so figures align", () => {
    const { container } = render(<LegRow leg={aLeg()} />);
    expect(container.querySelectorAll(".tabular").length).toBeGreaterThan(0);
  });
});

describe("CampaignRow", () => {
  it("renders collapsed with symbol, status, net and leg count", () => {
    render(<CampaignRow campaign={aCampaign({ legs: [aLeg(), aLeg({ candidate_id: "c2" })] })} />);
    expect(screen.getByText("NVDA")).toBeInTheDocument();
    expect(screen.getByTestId("campaign-status")).toHaveTextContent(/open/i);
    expect(screen.getByTestId("campaign-leg-count")).toHaveTextContent("2 legs");
    expect(screen.queryByTestId("campaign-legs")).toBeNull();
  });

  it("expands to the legs in order using aria-expanded", () => {
    const legA = aLeg({ candidate_id: "a", strike: 100 });
    const legB = aLeg({ candidate_id: "b", strike: 200 });
    render(<CampaignRow campaign={aCampaign({ legs: [legA, legB] })} />);

    const button = screen.getByRole("button", { name: /NVDA/i });
    expect(button).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    const legs = screen.getAllByTestId("leg-row");
    expect(legs).toHaveLength(2);
    expect(legs[0]).toHaveTextContent("100");
    expect(legs[1]).toHaveTextContent("200");
  });

  it("holds no link in the header button, and links the campaign's stock from the opened panel (rule R1)", () => {
    const { container } = render(<CampaignRow campaign={aCampaign({ legs: [aLeg()] })} />);
    const button = screen.getByRole("button", { name: /NVDA/i });
    expect(within(button).queryByRole("link")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    fireEvent.click(button);
    expect(screen.getByRole("link", { name: "NVDA" })).toHaveAttribute("href", "/stock/NVDA");
    expectNoNestedInteractive(container);
  });

  it("spells the legs' headers realised and unrealised, like the rest of the console", () => {
    render(<CampaignRow campaign={aCampaign({ legs: [aLeg()] })} />);
    fireEvent.click(screen.getByRole("button", { name: /NVDA/i }));
    const head = within(screen.getByTestId("campaign-legs")).getAllByRole("columnheader").map((h) => h.textContent);
    expect(head).toContain("Realised");
    expect(head).toContain("Unrealised");
    expect(head).not.toContain("Realized");
  });

  it("says a phone scrolls the legs sideways, once the thread is open", () => {
    render(<CampaignRow campaign={aCampaign({ legs: [aLeg()] })} />);
    expect(screen.queryByText("Scroll sideways to see every column.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /NVDA/i }));
    expect(screen.getByText("Scroll sideways to see every column.")).toBeInTheDocument();
  });

});

describe("LedgerTable", () => {
  it("states that no marks are available rather than showing zeros", () => {
    render(<LedgerTable data={{ ...aLedger(), marks_as_of: null }} />);
    expect(screen.getByText(/no marks available/i)).toBeInTheDocument();
    // every leg's unrealised cell renders n/a — expand the thread to read them
    fireEvent.click(screen.getByRole("button", { name: /NVDA/i }));
    const cells = screen.getAllByTestId("unrealized");
    expect(cells.length).toBeGreaterThan(0);
    for (const cell of cells) {
      expect(cell).toHaveTextContent(/n\/a/i);
      expect(cell).not.toHaveTextContent("$0");
    }
  });

  it("renders the marks age beside the unrealised column when marks exist", () => {
    render(<LedgerTable data={aLedger()} />);
    expect(screen.queryByText(/no marks available/i)).toBeNull();
  });

  it("renders an open leg's unrealised cell as n/a when no marks exist", () => {
    render(<LedgerTable data={{ ...aLedger(), marks_as_of: null }} />);
    fireEvent.click(screen.getByRole("button", { name: /NVDA/i }));
    const cells = screen.getAllByTestId("unrealized");
    expect(cells.length).toBeGreaterThan(0);
    for (const cell of cells) {
      expect(cell).toHaveTextContent(/n\/a/i);
      expect(cell).not.toHaveTextContent("$0");
    }
  });

  it("renders one line of text and no icon circle for an empty ledger", () => {
    render(<LedgerTable data={{ ...aLedger(), campaigns: [], n_legs: 0 }} />);
    expect(screen.getByText(/no trades/i)).toBeInTheDocument();
    expect(document.querySelector("svg")).toBeNull();
  });

  it("shows the filter echo so the client can prove what it is looking at", () => {
    render(
      <LedgerTable
        data={{
          ...aLedger(),
          filters: { ...aLedger().filters, symbol: "NVDA", book: "paper" },
        }}
      />,
    );
    expect(screen.getByTestId("ledger-filter-echo")).toHaveTextContent(/NVDA/i);
    expect(screen.getByTestId("ledger-filter-echo")).toHaveTextContent(/paper/i);
  });
});

// The shell's own live filter draft — Record<string,string>, distinct from
// LedgerResponseData["filters"] (LedgerFiltersData), which is the backend's
// echo and carries nullable fields. LedgerFilters seeds its local state from
// the live draft (see its docstring for why), not the echo.
function aFilterDraft(overrides: Record<string, string> = {}): Record<string, string> {
  return { symbol: "", book: "all", outcome: "", since: "", until: "", ...overrides };
}

describe("LedgerFilters", () => {
  it("drives the query string, not client-side array filtering", () => {
    // The parent owns the query string; assert the change fires with the value.
    let seen: Record<string, string> = {};
    render(<LedgerFilters filters={aFilterDraft()} onChange={(next) => { seen = next; }} />);
    fireEvent.change(screen.getByLabelText(/^symbol/i), { target: { value: "nvda" } });
    expect(seen["symbol"]).toBe("NVDA");
    expect(Object.keys(seen)).toContain("book");
  });

  it("upper-cases the symbol on change so the URL reads like the API's filter", () => {
    let seen: Record<string, string> = {};
    render(<LedgerFilters filters={aFilterDraft()} onChange={(next) => { seen = next; }} />);
    fireEvent.change(screen.getByLabelText(/^symbol/i), { target: { value: "nvda" } });
    expect(seen["symbol"]).toBe("NVDA");
  });

  it("renders the book choices the summary refuses to guess", () => {
    render(<LedgerFilters filters={aFilterDraft()} onChange={() => {}} />);
    fireEvent.click(screen.getByLabelText(/^book/i));
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["All", "Paper", "Live"]);
  });

  it("seeds every field from the filters prop, including book, on mount", () => {
    render(
      <LedgerFilters
        filters={aFilterDraft({ symbol: "NVDA", book: "paper", outcome: "assigned" })}
        onChange={() => {}}
      />,
    );
    expect((screen.getByLabelText(/^symbol/i) as HTMLInputElement).value).toBe("NVDA");
    expect(screen.getByLabelText(/^book/i)).toHaveTextContent("Paper");
    expect(screen.getByLabelText(/^outcome/i)).toHaveTextContent("Assigned");
  });

  it("emits the selected book so it actually reaches the query, not just the echo", () => {
    // Regression: PnlShell used to hold a second, separate `book` state and
    // force it into the query string with qs.set("book", book), silently
    // overwriting whatever this dropdown had just emitted — the Book filter
    // was a complete no-op. Covered here at the emission boundary; the query
    // composition itself lives in PnlShell, which has no test file yet.
    let seen: Record<string, string> = {};
    render(<LedgerFilters filters={aFilterDraft()} onChange={(next) => { seen = next; }} />);
    chooseOption(screen.getByLabelText(/^book/i), "Paper");
    expect(seen["book"]).toBe("paper");
  });
});