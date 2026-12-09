import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, screen, within } from "@testing-library/react";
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
    bench_drawdown_pct: 1.2,
    mandate: { state: "in", leg: null, beta: 0.85, beta_window: 60, dd_account: 0.6, dd_benchmark: 1.2 },
    beta20: 0.62,
    beta60: 0.85,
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

describe("MandateCard (Against the market)", () => {
  it("is titled Against the market, with the caption and the start date from the payload", async () => {
    renderWithQuery(<MandateCard />, { "/scoreboard": board() });
    const card = await screen.findByRole("region", { name: "Against the market" });
    expect(
      within(card).getByText(
        "Two promises, measured against a half S&P 500, half Nasdaq-100 mix since Nov 18, 2026: do not swing more than it, and do not fall much further than it. The system calls this the mandate.",
      ),
    ).toBeInTheDocument();
    expect(within(card).getByText("Since Nov 18, against a 50/50 mix of SPY and QQQ")).toBeInTheDocument();
    expect(screen.queryByText(/Run 2/)).toBeNull();
  });

  it("reads the return, ahead or behind, the fall from its high, the promises, then the three market legs, in that order", async () => {
    renderWithQuery(<MandateCard />, { "/scoreboard": board() });
    const ret = await screen.findByText("Return since Nov 18");
    expect(screen.getByText("+1.2%")).toBeInTheDocument();
    expect(screen.getByText("50/50 mix +0.8%")).toBeInTheDocument();
    const ahead = screen.getByText("ahead by 0.4 pts");
    const dd = screen.getByText("Fall from its high");
    expect(screen.getByText("0.6% (50/50 mix: 1.2%)")).toBeInTheDocument();
    const promises = screen.getByText("Within the promises");
    const state = screen.getByText("Within limits");
    expect(screen.getByText("Moves about 0.85% when the 50/50 mix moves 1% (last 60 sessions)")).toBeInTheDocument();
    const up = screen.getByText("After the mix rose");
    const calm = screen.getByText("When it was flat");
    const down = screen.getByText("After the mix fell");
    expect(screen.getByText("Where it got ahead or fell behind")).toBeInTheDocument();
    order(ret, ahead, dd, promises, state, up, calm, down);
    expect(screen.getByText("+0.5 pts")).toBeInTheDocument();
    expect(screen.getByText("−0.2 pts")).toBeInTheDocument();
    expect(screen.getByText("+1.3 pts")).toBeInTheDocument();
    expect(state).toHaveAttribute("data-tone", "neutral");
    expect(state.closest("[data-testid='mandate-state']")).not.toBeNull();
  });

  it("says behind by when the account trails the mix", async () => {
    renderWithQuery(<MandateCard />, { "/scoreboard": board({ return_pct: 0.2, excess_pct: -0.6 }) });
    expect(await screen.findByText("behind by 0.6 pts")).toBeInTheDocument();
  });

  it("names an over-the-limit leg in the flag tone, in words and never colour alone", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        drawdown_pct: 5,
        bench_drawdown_pct: 3,
        mandate: { state: "breach", leg: "drawdown", beta: null, beta_window: null, dd_account: 5, dd_benchmark: 3 },
      }),
    });
    const word = await screen.findByText("Over the limit: has fallen further than the market");
    expect(word).toHaveAttribute("data-tone", "flag");
    expect(word).toHaveClass("bg-flag", "text-on-flag");
    expect(screen.getByText("its fall from its high 5.0% against the 50/50 mix's 3.0%")).toBeInTheDocument();
  });

  it("names a swing breach in words too", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        mandate: { state: "breach", leg: "beta", beta: 1.2, beta_window: 60, dd_account: 0.6, dd_benchmark: 1.2 },
      }),
    });
    const word = await screen.findByText("Over the limit: swings more than the market");
    expect(word).toHaveAttribute("data-tone", "flag");
  });

  it("says the beta is not measured yet rather than showing a number", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({
        mandate: { state: "in", leg: null, beta: null, beta_window: null, dd_account: 0.6, dd_benchmark: 1.2 },
      }),
    });
    expect(await screen.findByText("Not enough sessions yet")).toBeInTheDocument();
  });

  it("puts the Run 1 line in a muted footnote when there is one", async () => {
    const line = "Run 1 (Jun 22 – Nov 18, 2026), pre-envelope rules, closed: −25.2% vs benchmark −6.5%; see docs/runs/run-1";
    renderWithQuery(<MandateCard />, { "/scoreboard": board({ run1_line: line }) });
    const note = await screen.findByText(line);
    expect(note).toHaveClass("text-muted");
  });

  it("hatches every unknown figure and says Not measured yet when nothing is measured", async () => {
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
    const card = await screen.findByRole("region", { name: "Against the market" });
    expect(within(card).getByText("Not measured yet")).toBeInTheDocument();
    expect(within(card).getAllByText("n/a").length).toBeGreaterThanOrEqual(5);
    expect(within(card).queryByText("+0.0 pts")).toBeNull();
    expect(within(card).queryByText(/ahead by|behind by/)).toBeNull();
  });

  it("says the comparison is not measured when no run boundary is marked", async () => {
    renderWithQuery(<MandateCard />, {
      "/scoreboard": board({ run: null, start: null, mandate: { state: "unmeasured" } }),
    });
    expect(await screen.findByText(/No run boundary is marked yet/)).toBeInTheDocument();
  });

  it("says it could not load, in words", async () => {
    renderWithQuery(<MandateCard />, {});
    expect(await screen.findByText(/The comparison with the market could not be loaded/)).toBeInTheDocument();
  });

  it("explains its words on tap: the return, the fall, the promises and the swing", async () => {
    renderWithQuery(<MandateCard />, { "/scoreboard": board() });
    const card = await screen.findByRole("region", { name: "Against the market" });
    for (const name of ["Return since Nov 18", "Ahead or behind", "Fall from its high", "Within the promises", "How closely it follows the mix"]) {
      const btn = within(card).getByRole("button", { name });
      expect(btn).toHaveAttribute("aria-expanded", "false");
      fireEvent.click(btn);
      expect(btn).toHaveAttribute("aria-expanded", "true");
    }
    expect(within(card).getAllByRole("link", { name: "More on How it works" })).toHaveLength(5);
  });

  it("keeps a config threshold out of its static copy (the numbers come from the payload)", () => {
    const src = readFileSync(join(__dirname, "MandateCard.tsx"), "utf8") + readFileSync(join(__dirname, "scoreboard.ts"), "utf8");
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    // beta_max, dd_multiple, dd_abs_tolerance_pts, leg_band_pct, leg_window_sessions and the sessions
    // windows are config: a number followed by a unit, outside a class string's brackets, is a leak.
    const leaks = [...code.matchAll(/(?<![\[\w.-])(\d+(?:\.\d+)?)\s*(%|pts|points|sessions)/g)]
      .map((m) => m[0])
      .filter((t) => t.replace(/\s/g, "") !== "1%");
    expect(leaks).toEqual([]);
    expect(code).not.toMatch(/\b(?:1\.1|3\.0|20|60)\b(?!\.)/);
  });
});
