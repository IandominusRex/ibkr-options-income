import { describe, expect, it, vi } from "vitest";
import { OPEN_BOT_EVENT, openBotSheet } from "./bot";

describe("openBotSheet", () => {
  it("dispatches the one event the bot sheet host listens for", () => {
    const seen = vi.fn();
    window.addEventListener(OPEN_BOT_EVENT, seen);
    openBotSheet();
    window.removeEventListener(OPEN_BOT_EVENT, seen);
    expect(OPEN_BOT_EVENT).toBe("ibkr:open-bot");
    expect(seen).toHaveBeenCalledTimes(1);
  });
});
