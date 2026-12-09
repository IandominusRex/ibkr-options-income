import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OPEN_BOT_EVENT } from "@/lib/bot";
import { OPEN_SEARCH_EVENT } from "@/lib/search";
import { renderWithQuery } from "@/lib/test-query";
import { TopBar } from "./TopBar";

function controls(over: Record<string, unknown> = {}) {
  return {
    as_of: new Date().toISOString(),
    autonomy: { level: "approve", label: "Approve each trade" },
    rungs: [],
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

describe("TopBar", () => {
  it("is a phone-only header with the wordmark as a link home, and is not a banner landmark", () => {
    const { container } = renderWithQuery(<TopBar />, { "/options/controls": controls() });
    const header = container.querySelector("header");
    expect(header).toHaveClass("md:hidden");
    expect(screen.queryByRole("banner")).toBeNull();
    expect(screen.getByRole("link", { name: "IBKR Income" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("opens the one palette from a 44px Search button", () => {
    renderWithQuery(<TopBar />, { "/options/controls": controls() });
    const seen = vi.fn();
    window.addEventListener(OPEN_SEARCH_EVENT, seen);
    const button = screen.getByRole("button", { name: "Search" });
    expect(button).toHaveClass("size-11");
    fireEvent.click(button);
    window.removeEventListener(OPEN_SEARCH_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("says Running and the mode in words, and opens the bot sheet", async () => {
    renderWithQuery(<TopBar />, { "/options/controls": controls() });
    const chip = await screen.findByRole("button", { name: "Running · paper" });
    expect(chip).toHaveAttribute("aria-haspopup", "dialog");
    const seen = vi.fn();
    window.addEventListener(OPEN_BOT_EVENT, seen);
    fireEvent.click(chip);
    window.removeEventListener(OPEN_BOT_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("says Wheel halted as a flag word when the wheel is halted", async () => {
    renderWithQuery(<TopBar />, { "/options/controls": controls({ halted: true }) });
    const chip = await screen.findByRole("button", { name: "Wheel halted" });
    expect(chip.querySelector('[data-tone="flag"]')).not.toBeNull();
  });

  it("holds its place while the controls load, and says the status is unknown when they fail", async () => {
    const { unmount } = renderWithQuery(<TopBar />, { "/options/controls": new Promise(() => {}) });
    expect(screen.getByRole("status", { name: "Loading bot status" })).toBeInTheDocument();
    unmount();
    renderWithQuery(<TopBar />, {});
    expect(await screen.findByText("Bot status unknown")).toBeInTheDocument();
  });

  it("carries no em dash", async () => {
    const { container } = renderWithQuery(<TopBar />, { "/options/controls": controls({ halted: true }) });
    await screen.findByRole("button", { name: "Wheel halted" });
    expect(container.textContent).not.toContain(String.fromCharCode(0x2014));
  });
});
