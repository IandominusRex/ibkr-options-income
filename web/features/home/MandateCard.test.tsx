import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { MandateCard } from "./MandateCard";

function board(over: Record<string, unknown> = {}) {
  return {
    as_of: "2026-11-20T21:00:00Z",
    run: 2,
    start: "2026-11-18",
    today: "2026-11-20",
    nlv_usd: 595000,
    return_pct: 1.2,
    bench_return_pct: 0.8,
    excess_pct: 0.4,
    drawdown_pct: 0.6,
    bench_drawdown_pct: 0.4,
    mandate: { state: "in", leg: null, beta: 0.62, beta_window: 20, dd_account: 0.6, dd_benchmark: 0.4 },
    beta20: 0.62,
    beta60: null,
    by_book: {},
    legs: { up: 0.5, calm: -0.2, down: 1.3 },
    put_write_pct: null,
    funds: {},
    run1_line: null,
    gaps: [],
    protections: [],
    ...over,
  };
}

const order = (...els: HTMLElement[]) => {
  for (let i = 1; i < els.length; i++) {
    expect(els[i - 1].compareDocumentPosition(els[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
};

describe("MandateCard", () => {
  it("reads the return against the 50/50, the drawdown, the mandate, then the three market legs, in that order", async () => {
    renderWithQuery(<MandateCard />, { "/scoreboard": board() });
    const ret = await screen.findByText("+1.2% vs 50/50 +0.8%");
    expect(screen.getByText("excess +0.4 pts")).toBeInTheDocument();
    const dd = screen.getByText("0.6% (benchmark 0.4%)");
    const state = screen.getByText("In");
    expect(screen.getByText("beta 0.62 over 20 sessions")).toBeInTheDocument();
    const up = screen.getByText("Up markets");
    const calm = screen.getByText("Calm markets");
    const down = screen.getByText("Down markets");
    order(ret, dd, state, up, calm, down);
    expect(screen.getByText("+0.5 pts")).toBeInTheDocument();
    expect(screen.getByText("−0.2 pts")).toBeInTheDocument();
    expect(screen.getByText("+1.3 pts")).toBeInTheDocument();
    expect(state).toHaveAttribute("data-tone", "neutral");
    expect(screen.queryByText(/Run 1/)).toBeNull();
  });

  it("names a breached leg in the flag tone, with a word and never colour alone", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        drawdown_pct: 5,
        bench_drawdown_pct: 3,
        mandate: { state: "breach", leg: "drawdown", beta: null, beta_window: null, dd_account: 5, dd_benchmark: 3 },
      }),
    });
    const word = await screen.findByText("Breach: drawdown");
    expect(word).toHaveAttribute("data-tone", "flag");
    expect(word).toHaveClass("bg-flag", "text-on-flag");
    expect(screen.getByText("account drawdown 5.0% against the benchmark's 3.0%")).toBeInTheDocument();
  });

  it("says the beta is not measured yet rather than showing a number", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        mandate: { state: "in", leg: null, beta: null, beta_window: null, dd_account: 0.6, dd_benchmark: 0.4 },
      }),
    });
    expect(await screen.findByText("beta: not enough sessions")).toBeInTheDocument();
  });

  it("puts the Run 1 line in a muted footnote when there is one", async () => {
    const line = "Run 1 (Jun 22 – Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark −6.5%; see docs/runs/run-1";
    renderWithQuery(<MandateCard />, { "/scoreboard": board({ run1_line: line }) });
    const note = await screen.findByText(line);
    expect(note).toHaveClass("text-muted");
  });

  it("hatches every unknown figure and says so when no run is marked", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        return_pct: null,
        bench_return_pct: null,
        excess_pct: null,
        drawdown_pct: null,
        bench_drawdown_pct: null,
        legs: {},
        mandate: { state: "unmeasured", leg: null, beta: null, beta_window: null, dd_account: null, dd_benchmark: null },
      }),
    });
    const card = await screen.findByRole("region", { name: "Mandate" });
    expect(within(card).getByText("Not measured")).toBeInTheDocument();
    expect(within(card).getAllByText("n/a").length).toBeGreaterThanOrEqual(5);
    expect(within(card).queryByText("+0.0 pts")).toBeNull();
  });

  it("says the mandate is not measured when no run boundary is marked", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({ run: null, start: null, mandate: { state: "unmeasured" } }),
    });
    expect(await screen.findByText(/No run boundary is marked yet/)).toBeInTheDocument();
  });

  it("says it could not load, in words", async () => {
    renderWithQuery(<MandateCard />, {});
    expect(await screen.findByText(/The mandate could not be loaded/)).toBeInTheDocument();
  });
});
