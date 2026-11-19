import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { ManualOrder } from "./ManualOrder";

const { submitCommand, confirmCommand } = vi.hoisted(() => ({ submitCommand: vi.fn(), confirmCommand: vi.fn() }));
vi.mock("@/lib/commands", async () => {
  const actual = await vi.importActual<typeof import("@/lib/commands")>("@/lib/commands");
  return { ...actual, submitCommand, confirmCommand };
});

const NUMBERS = {
  over_budget: false,
  s10_before: 6,
  s10_after: 7.2,
  s20_before: 12,
  s20_after: 14.4,
  uew_before: 0.9,
  uew_after: 0.98,
  t20_before: 8,
  t20_after: 8.6,
  s10_limit: 15,
  s20_limit: 25,
  uew_limit: 1.25,
  t20_limit: null,
  budget: 5,
  budget_used_before: 1,
  budget_used_after: 2.2,
  budget_left_before: 4,
  budget_left_after: 2.8,
  mid: 800,
  measured_at: "2026-11-19T15:00:00Z",
};

function intent(over: Record<string, unknown> = {}) {
  return {
    as_of: "2026-11-19T15:00:05Z",
    id: 7,
    side: "BUY",
    symbol: "NVDA",
    qty: 10,
    status: "pending",
    created_at: "2026-11-19T15:00:00Z",
    decided_at: null,
    requested_by: "web",
    reason: null,
    numbers: NUMBERS,
    order_ref: null,
    result: null,
    reasons: [],
    expires_at: "2099-11-19T15:10:00Z",
    ...over,
  };
}

const BUDGET = {
  as_of: "2026-11-19T15:00:05Z",
  budget_points: 5,
  used_points: 1,
  left_points: 4,
  measured_at: "2026-11-19T14:00:00Z",
  intent_id: 3,
  s10_target2_pct: 10,
};

function command(id: number, status: string, result: Record<string, unknown> | null = null, extra = {}) {
  return {
    id,
    kind: "x",
    status,
    result,
    needs_confirmation: false,
    confirm_token: null,
    created_at: "2026-11-19T15:00:00Z",
    applied_at: null,
    as_of: "2026-11-19T15:00:00Z",
    created: true,
    ...extra,
  };
}

function render(it = intent(), extra: Record<string, unknown> = {}) {
  submitCommand.mockImplementation(async (kind: string) =>
    kind === "discretionary_order" ? command(11, "pending") : command(12, "pending"),
  );
  return renderWithQuery(<ManualOrder />, {
    "/discretionary/budget": BUDGET,
    "/discretionary/intents/7": it,
    "/commands/11": command(11, "applied", { intent_id: 7, status: "pending" }),
    "/commands/12": command(12, "applied", { intent_id: 7, status: "sent" }),
    ...extra,
  });
}

async function check(symbol = "nvda", shares = "10") {
  fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: symbol } });
  fireEvent.change(screen.getByLabelText("Shares"), { target: { value: shares } });
  fireEvent.click(screen.getByRole("button", { name: "Check the order" }));
  await screen.findByRole("heading", { name: /NVDA/ });
}

beforeEach(() => {
  submitCommand.mockReset();
  confirmCommand.mockReset();
});
afterEach(cleanup);

describe("ManualOrder", () => {
  it("posts discretionary_order and shows S10, S20, U_ew, T20 and L(t) before and after, and the budget left", async () => {
    render();
    await check();
    expect(submitCommand).toHaveBeenCalledWith("discretionary_order", { side: "BUY", symbol: "NVDA", qty: 10 });
    const stub = screen.getByRole("group", { name: "The envelope before and after this buy" });
    expect(within(stub).getByText("6.0% → 7.2%")).toBeInTheDocument();
    expect(within(stub).getByText("12.0% → 14.4%")).toBeInTheDocument();
    expect(within(stub).getByText("0.90 → 0.98")).toBeInTheDocument();
    expect(within(stub).getByText("8.0% → 8.6%")).toBeInTheDocument();
    expect(within(stub).getByText("L(t) 15.0%")).toBeInTheDocument();
    expect(within(stub).getByText("limit 25.0%")).toBeInTheDocument();
    expect(within(stub).getByText("no limit")).toBeInTheDocument();
    expect(within(stub).getByText("4.0 → 2.8")).toBeInTheDocument();
    expect(screen.getByText("Limit at the mid, $800.00 on a fresh quote. It is checked again on a new quote when sent.")).toBeInTheDocument();
  });

  it("states the 5-point sentence and the budget as last measured", async () => {
    render();
    expect(
      await screen.findByText("At the 10% second target the budget stays 5 points, so the system's own room shrinks to 5."),
    ).toBeInTheDocument();
    expect(screen.getByText("1.0 of 5 pts")).toBeInTheDocument();
    expect(screen.getByText(/As measured on the last order check, Nov 19, 2026, 2:00 PM UTC/)).toBeInTheDocument();
  });

  it("says the budget is not measured yet rather than showing zero", async () => {
    render(intent(), { "/discretionary/budget": { ...BUDGET, used_points: null, left_points: null, measured_at: null, intent_id: null } });
    expect(await screen.findByText("Not measured yet: it is measured when you check an order.")).toBeInTheDocument();
    expect(screen.queryByText(/0.0 of 5 pts/)).not.toBeInTheDocument();
  });

  it("within the budget there is no reason field and Send posts discretionary_confirm without one", async () => {
    render();
    await check();
    expect(screen.queryByLabelText("Reason for going over the budget")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(submitCommand).toHaveBeenCalledWith("discretionary_confirm", { intent_id: 7 }));
  });

  it("over the budget a reason of at least 10 characters is required before Send", async () => {
    render(intent({ numbers: { ...NUMBERS, over_budget: true, budget_left_after: -2.5 } }));
    await check("nvda", "50");
    const reason = await screen.findByLabelText("Reason for going over the budget");
    const send = screen.getByRole("button", { name: "Send" });
    expect(screen.getByText("Over the budget")).toBeInTheDocument();
    expect(send).toBeDisabled();
    fireEvent.change(reason, { target: { value: "too short" } });
    expect(send).toBeDisabled();
    expect(screen.getByText(/1 more to go/)).toBeInTheDocument();
    fireEvent.change(reason, { target: { value: "earnings drift, sized half" } });
    expect(send).toBeEnabled();
    fireEvent.click(send);
    await waitFor(() =>
      expect(submitCommand).toHaveBeenCalledWith("discretionary_confirm", {
        intent_id: 7,
        reason: "earnings drift, sized half",
      }),
    );
  });

  it("a refused intent shows its reasons in words and offers no Send", async () => {
    render(intent({ status: "refused", reasons: ["shock_budget", "stock_no_quote"], result: "refused: shock_budget, stock_no_quote" }));
    await check();
    expect(await screen.findByText("Refused. Nothing was sent.")).toBeInTheDocument();
    expect(screen.getByText("would push the loss at SPY -10% (S10) over today's limit")).toBeInTheDocument();
    expect(screen.getByText("no fresh two-sided quote")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
  });

  it("a sale carries no budget test and needs no reason", async () => {
    render(intent({ side: "SELL", qty: 100, numbers: { over_budget: false, mid: 800 } }));
    fireEvent.click(screen.getByRole("button", { name: "Sell" }));
    await check("nvda", "100");
    expect(submitCommand).toHaveBeenCalledWith("discretionary_order", { side: "SELL", symbol: "NVDA", qty: 100 });
    expect(await screen.findByText("A sale lowers risk, so there is no budget test and no reason is needed.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "The envelope before and after this buy" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("in live a send needs the second confirmation", async () => {
    render();
    await check();
    submitCommand.mockImplementation(async () => command(12, "pending", null, { needs_confirmation: true, confirm_token: "tok" }));
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    const confirm = await screen.findByRole("button", { name: "Confirm in live" });
    expect(screen.getByText("The account is live. Confirm once more to place this order.")).toBeInTheDocument();
    fireEvent.click(confirm);
    await waitFor(() => expect(confirmCommand).toHaveBeenCalledWith(12, "tok"));
  });

  it("a sent intent shows what the order did, and a failed confirm says why", async () => {
    render(intent({ status: "sent", result: "BUY 10 of 10 NVDA @ 800.00 (filled)", order_ref: "manual:7" }));
    await check();
    expect(await screen.findByText("BUY 10 of 10 NVDA @ 800.00 (filled)")).toBeInTheDocument();
    expect(screen.getByText("manual:7")).toBeInTheDocument();
    cleanup();
    render(intent(), { "/commands/12": command(12, "failed", { reason: "intent_expired" }) });
    await check();
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That order expired after ten minutes and nothing was sent. Start again.");
  });

  it("an expired intent says nothing was sent and Start over clears the form", async () => {
    render(intent({ status: "expired" }));
    await check();
    expect(await screen.findByText(/expired after ten minutes and nothing was sent/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.getByRole("button", { name: "Check the order" })).toBeInTheDocument();
    expect(screen.getByText(/Nothing is checked yet/)).toBeInTheDocument();
  });

  it("does not check a bad symbol or a fractional share count", () => {
    render();
    const go = screen.getByRole("button", { name: "Check the order" });
    expect(go).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "NV DA!" } });
    fireEvent.change(screen.getByLabelText("Shares"), { target: { value: "2.5" } });
    expect(go).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Symbol"), { target: { value: "BRK.B" } });
    fireEvent.change(screen.getByLabelText("Shares"), { target: { value: "3" } });
    expect(go).toBeEnabled();
  });
});
