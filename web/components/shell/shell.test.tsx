import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ControlsResponse } from "@/components/options/types";
import { OPEN_BOT_EVENT } from "@/lib/bot";
import { renderWithQuery } from "@/lib/test-query";

const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => path.current }));

import { BotCard } from "./BotCard";
import { BotSheet } from "./BotSheet";
import { HaltedBanner } from "./HaltedBanner";
import { TabBar } from "./TabBar";

function controls(over: Record<string, unknown> = {}) {
  return {
    as_of: new Date().toISOString(),
    autonomy: { level: "approve", label: "Approve each trade" },
    rungs: [{ level: "approve", label: "Approve each trade" }],
    halted: false,
    halt_reason: null,
    halted_at: null,
    mode: "paper",
    drain_healthy: true,
    drain_last_seen: null,
    pending_commands: 0,
    ...over,
  };
}

function approvals(n: number) {
  return {
    as_of: new Date().toISOString(),
    approvals: Array.from({ length: n }, (_, i) => ({ id: i + 1, status: "pending" })),
  };
}

describe("TabBar", () => {
  it("has the five phone destinations with Home current", () => {
    renderWithQuery(<TabBar />, {});
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(nav).toBeInTheDocument();
    expect(screen.getAllByRole("link")).toHaveLength(5);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
  });
  it("counts what waits on the Trades tab, in words for screen readers", async () => {
    renderWithQuery(<TabBar />, { "/options/approvals": approvals(2) });
    const link = await screen.findByRole("link", { name: "Trades, 2 waiting" });
    expect(link).toHaveAttribute("href", "/trades");
    expect(link).toHaveTextContent("2");
  });
  it("shows no count when nothing waits", async () => {
    renderWithQuery(<TabBar />, { "/options/approvals": approvals(0) });
    expect(await screen.findByRole("link", { name: "Trades" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /waiting/ })).toBeNull();
  });
  it("sets every tab label at 12px", () => {
    renderWithQuery(<TabBar />, {});
    for (const link of screen.getAllByRole("link")) expect(link).toHaveClass("text-xs");
  });
  it.each(["/research", "/research/universe", "/stock/AAPL", "/news", "/news/AAPL"])(
    "marks More current on %s, which lives under More on a phone",
    (p) => {
      path.current = p;
      try {
        renderWithQuery(<TabBar />, {});
        expect(screen.getByRole("link", { name: "More" })).toHaveAttribute("aria-current", "page");
      } finally {
        path.current = "/";
      }
    },
  );
});

describe("BotCard", () => {
  it("states running, mode and rung in words", async () => {
    renderWithQuery(<BotCard />, { "/options/controls": controls() });
    expect(await screen.findByText("Bot running · paper")).toBeInTheDocument();
    expect(screen.getByText("Approve each trade")).toBeInTheDocument();
  });
  it("states halted in words", async () => {
    renderWithQuery(<BotCard />, { "/options/controls": controls({ halted: true }) });
    // The web halt is the wheel's switch; credit spreads have their own (I1).
    expect(await screen.findByText("Wheel halted · paper")).toBeInTheDocument();
  });
  it("says so when the trading service is not draining commands", async () => {
    renderWithQuery(<BotCard />, { "/options/controls": controls({ drain_healthy: false }) });
    expect(await screen.findByText("The trading service has not picked up your requests lately")).toBeInTheDocument();
  });
  it("asks the one bot sheet to open and renders no sheet of its own", async () => {
    const seen = vi.fn();
    window.addEventListener(OPEN_BOT_EVENT, seen);
    renderWithQuery(<BotCard />, { "/options/controls": controls() });
    fireEvent.click(await screen.findByRole("button", { name: /Bot running/ }));
    window.removeEventListener(OPEN_BOT_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("tells assistive tech that it opens a dialog", async () => {
    renderWithQuery(<BotCard />, { "/options/controls": controls() });
    expect(await screen.findByRole("button", { name: /Bot running/ })).toHaveAttribute("aria-haspopup", "dialog");
  });
  it("holds its place with a labelled loading state until the controls answer", () => {
    renderWithQuery(<BotCard />, { "/options/controls": new Promise(() => {}) });
    expect(screen.getByRole("status", { name: "Loading bot status" })).toBeInTheDocument();
  });
  it("says the status is unavailable when the controls fetch fails", async () => {
    renderWithQuery(<BotCard />, {});
    expect(await screen.findByText("Bot status unavailable")).toBeInTheDocument();
  });
});

describe("HaltedBanner", () => {
  it("ends with Bot controls as a button that asks the one bot sheet to open", async () => {
    const seen = vi.fn();
    window.addEventListener(OPEN_BOT_EVENT, seen);
    renderWithQuery(<HaltedBanner />, { "/options/controls": controls({ halted: true }) });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Open Bot controls to resume\.$/);
    fireEvent.click(screen.getByRole("button", { name: "Bot controls" }));
    window.removeEventListener(OPEN_BOT_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("renders nothing while trading runs", async () => {
    const { container } = renderWithQuery(<HaltedBanner />, { "/options/controls": controls() });
    await screen.findByTestId("halted-banner-probe");
    expect(container.querySelector('[role="alert"]')).toBeNull();
  });
  it("states the halt, its reason and its time as text", async () => {
    renderWithQuery(<HaltedBanner />, {
      "/options/controls": controls({
        halted: true,
        halt_reason: "daily loss limit",
        halted_at: "2026-10-13T14:05:00Z",
      }),
    });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Wheel trading is halted");
    expect(alert).toHaveTextContent("daily loss limit");
    expect(alert).toHaveTextContent("Oct 13, 2026");
  });
  it("omits the time for a breaker halt with no command row", async () => {
    renderWithQuery(<HaltedBanner />, {
      "/options/controls": controls({ halted: true, halt_reason: "breaker", halted_at: null }),
    });
    const alert = await screen.findByRole("alert");
    expect(alert).not.toHaveTextContent(/since/);
  });
  // Moved from ControlsStrip.test.tsx with the banner (Task 6), then scoped (Section B
  // review I1): this halt is the wheel's switch only. The spreads service honours its own
  // halt file, so a global "no new orders" would overstate it.
  it("says what the wheel halt stops, and that credit spreads have their own halt", async () => {
    renderWithQuery(<HaltedBanner />, {
      "/options/controls": controls({
        halted: true,
        halt_reason: "spread blew out",
        halted_at: "2026-09-07T09:41:00Z",
      }),
    });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No new CSP or covered-call orders are sent while halted");
    expect(alert).toHaveTextContent("Credit spreads have their own halt");
    expect(alert).not.toHaveTextContent(/No new orders will be queued/);
    expect(alert).not.toHaveTextContent(/profit-take/i);
  });
  // Final review m3: approving while halted still queues the order (neither _process_button
  // nor the command drain checks the halt); process_queued_orders holds it, and it can be
  // sent after a resume inside the approval's time limit. The banner must not say otherwise.
  it("never claims an approval made while halted is not queued", async () => {
    renderWithQuery(<HaltedBanner />, {
      "/options/controls": controls({ halted: true, halt_reason: "manual", halted_at: "2026-10-13T14:05:00Z" }),
    });
    const alert = await screen.findByRole("alert");
    expect(alert).not.toHaveTextContent(/queued or sent/);
    expect(alert).toHaveTextContent("An order approved now is held, and may still go out after you resume.");
    expect(alert).toHaveTextContent(/Open Bot controls to resume\.$/);
    expect(alert.textContent).not.toMatch(/[\u2014\u2013]/);
  });
});

function renderSheet(initial: ControlsResponse) {
  const onClose = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ui = (c: ControlsResponse) => (
    <QueryClientProvider client={qc}>
      <BotSheet open onClose={onClose} controls={c} />
    </QueryClientProvider>
  );
  const result = render(ui(initial));
  return { onClose, rerenderWith: (c: ControlsResponse) => result.rerender(ui(c)) };
}

describe("BotSheet", () => {
  it("warns beside the controls when the trading service has not picked up requests", () => {
    renderSheet(controls({ drain_healthy: false, drain_last_seen: null }) as ControlsResponse);
    const sheet = screen.getByRole("dialog", { name: "Bot controls" });
    const warning = screen.getByTestId("drain-dead-warning");
    expect(sheet).toContainElement(warning);
    expect(warning).toHaveTextContent("The trading service has not picked up your requests lately");
    expect(warning).toHaveTextContent("will not be applied until the service is back");
  });
  it("explains paper and autonomy in place, around the controls and not inside them", () => {
    renderSheet(controls() as ControlsResponse);
    const sheet = screen.getByRole("dialog", { name: "Bot controls" });
    const paper = within(sheet).getByRole("button", { name: "paper" });
    expect(paper).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(paper);
    expect(within(sheet).getByText(/Practice trading with pretend money/)).toBeVisible();
    const autonomy = within(sheet).getByRole("button", { name: "What each autonomy level means" });
    fireEvent.click(autonomy);
    expect(within(sheet).getByText(/How much it may open without a tap/)).toBeVisible();
    // The protected control's own radios and buttons hold no Term.
    const control = within(sheet).getByTestId("autonomy-control");
    expect(control).not.toContainElement(autonomy);
  });
  it("shows no drain warning while commands drain", () => {
    renderSheet(controls() as ControlsResponse);
    expect(screen.queryByTestId("drain-dead-warning")).toBeNull();
  });
  it("shows the drain warning if the drain dies while the sheet is open", () => {
    const { rerenderWith } = renderSheet(controls() as ControlsResponse);
    expect(screen.queryByTestId("drain-dead-warning")).toBeNull();
    rerenderWith(controls({ drain_healthy: false }) as ControlsResponse);
    expect(screen.getByTestId("drain-dead-warning")).toBeInTheDocument();
  });
  it("keeps the sheet open and the keys in the RESUME dialog when focus lands on the sheet panel", () => {
    // A click on the confirm dialog's prose or padding focuses the nearest focusable
    // ancestor: the sheet panel (Section B review I3).
    const { onClose } = renderSheet(controls({ halted: true, halt_reason: "manual" }) as ControlsResponse);
    const panel = screen.getByRole("dialog", { name: "Bot controls" });

    fireEvent.click(screen.getByTestId("resume-button"));
    expect(screen.getByRole("dialog", { name: "Resume execution" })).toBeInTheDocument();
    panel.focus();
    fireEvent.keyDown(panel, { key: "Escape" });
    // Escape cancels the RESUME dialog only; the bot sheet stays open.
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog", { name: "Resume execution" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Bot controls" })).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("resume-button"));
    const confirm = screen.getByRole("dialog", { name: "Resume execution" });
    panel.focus();
    fireEvent.keyDown(panel, { key: "Tab" });
    expect(confirm).toContainElement(document.activeElement as HTMLElement);
    panel.focus();
    fireEvent.keyDown(panel, { key: "Tab", shiftKey: true });
    expect(confirm).toContainElement(document.activeElement as HTMLElement);
    expect(onClose).not.toHaveBeenCalled();
  });
});
