import { act, fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { openBotSheet } from "@/lib/bot";
import { renderWithQuery } from "@/lib/test-query";
import { BotSheetHost } from "./BotSheetHost";

const controls = {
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
};

describe("BotSheetHost", () => {
  it("is closed until something calls openBotSheet(), then shows Bot controls, and closes", async () => {
    renderWithQuery(<BotSheetHost />, { "/options/controls": controls });
    expect(screen.queryByRole("dialog")).toBeNull();
    act(() => openBotSheet());
    expect(await screen.findByRole("dialog", { name: "Bot controls" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Halt/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says so, in the same sheet, when the controls could not be read", async () => {
    renderWithQuery(<BotSheetHost />, {});
    act(() => openBotSheet());
    expect(await screen.findByRole("dialog", { name: "Bot controls" })).toBeInTheDocument();
    expect(await screen.findByText("Bot status could not be loaded. Try again in a moment.")).toBeInTheDocument();
  });
});
