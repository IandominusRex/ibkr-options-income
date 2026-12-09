import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { renderWithQuery } from "@/lib/test-query";
import { PlanCard } from "./PlanCard";
import type { Plan } from "./types";

afterEach(cleanup);

// All data below is synthetic: shaped like GET /claude/plan, not read from the account.

const days = (missing: Record<number, string> = {}): Plan["days"] =>
  Array.from({ length: 20 }, (_, i) => {
    const day = `2026-11-${String(i + 11).padStart(2, "0")}`;
    const cause = missing[i];
    return cause ? { day, state: "missing", cause } : { day, state: "plan", cause: null };
  });

const base: Plan = {
  as_of: "2026-12-02T15:00:00Z",
  day: "2026-12-02",
  enabled: true,
  state: "plan",
  cause: null,
  brief: {
    model: "opus",
    effort: "high",
    prompt_version: "v1",
    created_at: "2026-12-01T22:30:00Z",
    latency_ms: 91000,
    cost_usd: 1.25,
  },
  thesis: "Quiet tape; keep the wheel small into the print.",
  regime_read: "cautious",
  would_ease: false,
  items: [
    { symbol: "AAPL", stance: "hold", max_new_lots: 2, until: "2026-12-04", until_event: false, falsifier: null },
    {
      symbol: "AMD",
      stance: "add",
      max_new_lots: 0,
      until: null,
      until_event: false,
      falsifier: null,
    },
    {
      symbol: "NVDA",
      stance: "no_adds",
      max_new_lots: 0,
      until: null,
      until_event: true,
      falsifier: { key: "gex.SPY.put_wall", direction: "below", level: 590 },
    },
    { symbol: "TSLA", stance: "reduce", max_new_lots: 0, until: null, until_event: false, falsifier: null },
    { symbol: "META", stance: "hold", max_new_lots: 1, until: null, until_event: false, falsifier: null },
  ],
  check: {
    at: "2026-12-02T13:45:00Z",
    flags: [{ symbol: "NVDA", cause: "gap", detail: "pre-market 120.00 against a close of 110.00: 2.1 ATR" }],
    falsifiers: [
      { symbol: null, key: "gex.SPY.put_wall", direction: "below", level: 590, state: "held" },
      { symbol: "NVDA", key: "gex.SPY.put_wall", direction: "below", level: 590, state: "unmeasured" },
    ],
    unmeasured: ["news"],
  },
  days: days({ 3: "budget", 4: "no_plan" }),
  availability: { sessions: 12, rows: 30, would_bind: 5, would_bind_without_review: 2 },
  hp: null,
};

/** The card renders its title while the request is out: the check section only exists once it answered. */
const loaded = () => screen.findByRole("region", { name: "The 08:45 check" });

const serve = (over: Partial<Plan> = {}) => renderWithQuery(<PlanCard />, { "/claude/plan": { ...base, ...over } });

describe("Today's plan card", () => {
  it("names the plan day and says the review can read it and cut a put's size", async () => {
    serve();
    await loaded();
    expect(screen.getByRole("heading", { name: "Today's plan" })).toBeInTheDocument();
    expect(screen.getByText("Wed, Dec 2")).toBeInTheDocument();
    expect(screen.getByText(/the review of a new put may read it/i)).toBeInTheDocument();
    expect(screen.getByText(/can lower how many contracts are sent automatically, never raise it/i)).toBeInTheDocument();
    // The plan reaches the review, so the card as a whole may not claim to change nothing.
    expect(screen.queryByText("Record only")).not.toBeInTheDocument();
    expect(screen.queryByText(/changes no size/i)).not.toBeInTheDocument();
    // The plan's own cap is the part that is only logged, and it says so where the counts are.
    expect(screen.getByText(/it is not applied while its rung is R0/i)).toBeInTheDocument();
  });

  it("shows the day's state, the thesis and what the brief cost", async () => {
    serve();
    await loaded();
    expect(screen.getByText("Plan in place")).toBeInTheDocument();
    expect(screen.getByText("Quiet tape; keep the wheel small into the print.")).toBeInTheDocument();
    const lines = within(screen.getByRole("group", { name: "The brief" }));
    expect(lines.getByText("opus, high")).toBeInTheDocument();
    expect(lines.getByText("91 s")).toBeInTheDocument();
    expect(lines.getByText("$1.25")).toBeInTheDocument();
  });

  it("shows a figure that was not measured as a hatched n/a, never zero", async () => {
    serve({ brief: { ...base.brief!, latency_ms: null, cost_usd: null } });
    await loaded();
    const lines = within(screen.getByRole("group", { name: "The brief" }));
    const na = lines.getAllByText("n/a");
    expect(na).toHaveLength(2);
    na.forEach((el) => expect(el.className).toContain("hatch"));
    expect(lines.queryByText("0 s")).toBeNull();
    expect(lines.queryByText("$0.00")).toBeNull();
  });

  it("names each item's stock as a link inside its heading", async () => {
    const { container } = serve();
    await loaded();
    const aapl = screen.getByRole("heading", { name: "AAPL" });
    expect(within(aapl).getByRole("link", { name: "AAPL" })).toHaveAttribute("href", "/stock/AAPL");
    expect(screen.getByRole("link", { name: "NVDA" })).toHaveAttribute("href", "/stock/NVDA");
    expectNoNestedInteractive(container);
  });

  it("says each item's stance in words", async () => {
    serve();
    await loaded();
    const item = (s: string) => within(screen.getByRole("heading", { name: s }).closest("li") as HTMLElement);
    expect(item("AAPL").getByText("Hold: up to 2 new lots")).toBeInTheDocument();
    expect(item("META").getByText("Hold: up to 1 new lot")).toBeInTheDocument();
    expect(item("AMD").getByText("Add: recorded, no effect")).toBeInTheDocument();
    expect(item("NVDA").getByText("No new puts")).toBeInTheDocument();
    expect(item("TSLA").getByText("No new puts, and a wish to hold less")).toBeInTheDocument();
  });

  it("says when an item ends and what would show it wrong", async () => {
    serve();
    await loaded();
    const item = (s: string) => within(screen.getByRole("heading", { name: s }).closest("li") as HTMLElement);
    expect(item("AAPL").getByText("Until Dec 4")).toBeInTheDocument();
    expect(item("NVDA").getByText("Until a scheduled event")).toBeInTheDocument();
    expect(item("AMD").getByText("Until the day ends")).toBeInTheDocument();
    expect(item("NVDA").getByText("Wrong if gex.SPY.put_wall is below 590.00")).toBeInTheDocument();
    expect(item("AAPL").getByText("n/a").className).toContain("hatch");
  });

  it("says the Mastermind is off instead of reading no plan", async () => {
    serve({ enabled: false, state: "missing", cause: "no_plan", items: [], brief: null, thesis: null, check: null });
    await loaded();
    expect(screen.getByText("The Mastermind is off")).toBeInTheDocument();
    expect(screen.queryByText("No plan for this day")).toBeNull();
  });

  it("says why a day has no plan, in words", async () => {
    serve({ state: "missing", cause: "budget", items: [], brief: null, thesis: null, check: null });
    await loaded();
    expect(screen.getByText("No plan for this day")).toBeInTheDocument();
    expect(screen.getByText("The day's call budget was spent.")).toBeInTheDocument();
    expect(screen.getByText("The deterministic system runs the day on its own.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Plan items" })).toBeNull();
  });

  it("lists the 08:45 check's flags, falsifier states and what it could not read", async () => {
    serve();
    await loaded();
    const check = within(screen.getByRole("region", { name: "The 08:45 check" }));
    expect(check.getByText("NVDA: gap")).toBeInTheDocument();
    expect(check.getByText("pre-market 120.00 against a close of 110.00: 2.1 ATR")).toBeInTheDocument();
    expect(check.getByText("Held")).toBeInTheDocument();
    expect(check.getByText("Not measured")).toBeInTheDocument();
    expect(check.getByText("Could not read: news")).toBeInTheDocument();
  });

  it("says no flag was raised, and shows a missing check as a hatched n/a", async () => {
    const { unmount } = serve({ check: { ...base.check!, flags: [], falsifiers: [], unmeasured: [] } });
    await loaded();
    expect(screen.getByText("No flag was raised.")).toBeInTheDocument();
    unmount();
    serve({ check: null });
    await loaded();
    const missing = within(screen.getByRole("region", { name: "The 08:45 check" })).getByText("n/a");
    expect(missing.className).toContain("hatch");
    expect(screen.getByText("No check has run for this day.")).toBeInTheDocument();
  });

  it("counts where the plan would have cut a lot", async () => {
    serve();
    await loaded();
    const lines = within(screen.getByRole("group", { name: "Where the plan would have cut a lot" }));
    expect(lines.getByText("12")).toBeInTheDocument();
    expect(lines.getByText("30")).toBeInTheDocument();
    expect(lines.getByText("5")).toBeInTheDocument();
    expect(lines.getByText("2")).toBeInTheDocument();
  });

  it("shows no session yet as a hatched n/a, not as zero", async () => {
    serve({ availability: { sessions: 0, rows: 0, would_bind: 0, would_bind_without_review: 0 } });
    await loaded();
    const group = within(screen.getByRole("group", { name: "Where the plan would have cut a lot" }));
    expect(group.getAllByText("n/a")).toHaveLength(4);
    expect(group.queryByText("0")).toBeNull();
  });

  it("draws the last twenty plan days, each with its state and cause in words", async () => {
    serve();
    await loaded();
    const strip = within(screen.getByRole("list", { name: "The last 20 plan days" }));
    expect(strip.getAllByRole("listitem")).toHaveLength(20);
    expect(strip.getByText("Nov 11: plan")).toBeInTheDocument();
    expect(strip.getByText("Nov 14: no plan, the day's call budget was spent")).toBeInTheDocument();
    expect(strip.getByText("Nov 15: no plan, no brief was run")).toBeInTheDocument();
    expect(screen.getByText("A plan on 18 of the last 20 days.")).toBeInTheDocument();
  });

  it("says so in its own card when the request fails", async () => {
    renderWithQuery(<PlanCard />, {});
    await waitFor(() => expect(screen.getByText(/Could not load today's plan/)).toBeInTheDocument());
  });
});
