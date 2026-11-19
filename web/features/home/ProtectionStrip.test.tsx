import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { ProtectionStrip } from "./ProtectionStrip";

const NAMES = [
  "envelope enforce",
  "slow breaker",
  "stacking rule",
  "group cap",
  "leveraged sleeve",
  "repair proposals",
  "hedge bridge",
  "LES",
];

function protections() {
  return NAMES.map((name, i) => ({
    name,
    value: name === "slow breaker" ? "on (15%)" : i % 3 === 0 ? "on" : i % 3 === 1 ? "record" : "off",
    changed_at: null,
    last_fired: name === "envelope enforce" ? "2026-11-12" : null,
  }));
}

describe("ProtectionStrip", () => {
  it("lists the eight protections in order with their state and when each last fired", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections() } });
    const card = await screen.findByRole("region", { name: "Protections" });
    const rows = within(card).getAllByRole("listitem");
    expect(rows).toHaveLength(8);
    rows.forEach((r, i) => expect(r.textContent?.startsWith(NAMES[i])).toBe(true));
    expect(within(rows[1]).getByText("on (15%)")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Last fired Nov 12")).toBeInTheDocument();
  });

  it("reads 'never' in the muted token and a date in the ink token", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections() } });
    const never = (await screen.findAllByText("Last fired never"))[0];
    expect(never).toHaveClass("text-muted");
    expect(screen.getByText("Last fired Nov 12")).not.toHaveClass("text-muted");
  });

  it("renders nothing while there is nothing to list", async () => {
    const { container } = renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: [] } });
    await new Promise((r) => setTimeout(r, 20));
    expect(container.querySelector("section")).toBeNull();
  });
});
