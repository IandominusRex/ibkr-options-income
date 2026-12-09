import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { ProtectionStrip } from "./ProtectionStrip";
import { PROTECTION_WORDS } from "./scoreboard";

// The names as `src/storage/envelope_switches.py::protection_statuses` prints them.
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

function protections(over: Record<string, Partial<{ value: string; last_fired: string | null }>> = {}) {
  return NAMES.map((name, i) => ({
    name,
    value: name === "slow breaker" ? "on (15%)" : i % 3 === 0 ? "on" : i % 3 === 1 ? "record" : "off",
    changed_at: null,
    last_fired: name === "envelope enforce" ? "2026-11-12" : name === "LES" ? "2026-11-14" : null,
    ...over[name],
  }));
}

describe("ProtectionStrip (Risk limits and Extra-risk features)", () => {
  it("splits the eight names: six under Risk limits, two under Extra-risk features, with the new names", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections() } });
    const limits = await screen.findByRole("region", { name: "Risk limits" });
    const extra = await screen.findByRole("region", { name: "Extra-risk features" });
    expect(within(limits).getAllByRole("listitem")).toHaveLength(6);
    expect(within(extra).getAllByRole("listitem")).toHaveLength(2);
    for (const name of [
      "Market-fall limit",
      "Slow loss brake",
      "Stacking limit",
      "Tech cap",
      "Risk-reduction suggestions (always active, tap only)",
      "Index put insurance, practice account only",
    ]) {
      expect(within(limits).getByRole("button", { name })).toBeInTheDocument();
    }
    expect(within(extra).getByRole("button", { name: "Puts on 3x funds (TQQQ, SOXL)" })).toBeInTheDocument();
    expect(within(extra).getByRole("button", { name: "Leveraged entry signal" })).toBeInTheDocument();
    expect(screen.queryByText("Protections")).toBeNull();
    expect(screen.queryByText("envelope enforce")).toBeNull();
  });

  it("puts each card before the next and keeps the captions in words", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections() } });
    const limits = await screen.findByRole("region", { name: "Risk limits" });
    const extra = await screen.findByRole("region", { name: "Extra-risk features" });
    expect(limits.compareDocumentPosition(extra) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(
      within(limits).getByText(
        "Rules that can make a new trade smaller, or refuse it. Active: stepping in. Recording only: measuring what it would do, changing nothing. Off: neither.",
      ),
    ).toBeInTheDocument();
    expect(within(extra).getByText("Off unless you turn them on. They add risk rather than limit it.")).toBeInTheDocument();
  });

  it("reads on as Active, record as Recording only and off as Off", async () => {
    renderWithQuery(<ProtectionStrip />, {
      "/scoreboard": {
        protections: protections({
          "envelope enforce": { value: "on" },
          "stacking rule": { value: "record" },
          "group cap": { value: "off" },
        }),
      },
    });
    const limits = await screen.findByRole("region", { name: "Risk limits" });
    const rows = within(limits).getAllByRole("listitem");
    expect(within(rows[0]).getByText("Active")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Recording only")).toBeInTheDocument();
    expect(within(rows[3]).getByText("Off")).toBeInTheDocument();
  });

  it("reads the slow brake's threshold from the payload, never from the copy", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections({ "slow breaker": { value: "on (12%)" } }) } });
    expect(await screen.findByText("Active at 12% below its recent high")).toBeInTheDocument();
    expect(screen.queryByText(/15%/)).toBeNull();
  });

  it("an off slow brake reads Off", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections({ "slow breaker": { value: "off" } }) } });
    const limits = await screen.findByRole("region", { name: "Risk limits" });
    const row = within(limits).getAllByRole("listitem")[1];
    expect(within(row).getByText("Off")).toBeInTheDocument();
  });

  it("says when each last acted, never, or (for the signal and the suggestions) what the date is", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections({ "repair proposals": { last_fired: "2026-11-13" } }) } });
    expect(await screen.findByText("Last acted Nov 12")).toBeInTheDocument();
    expect(screen.getByText("Last suggested Nov 13")).toBeInTheDocument();
    expect(screen.getByText("Last signal recorded Nov 14")).toBeInTheDocument();
    expect(screen.getAllByText("Has not acted yet").length).toBeGreaterThanOrEqual(4);
    expect(screen.queryByText(/fired/i)).toBeNull();
    expect(screen.getAllByText("Has not acted yet")[0]).toHaveClass("text-muted");
    expect(screen.getByText("Last acted Nov 12")).not.toHaveClass("text-muted");
  });

  it("an unknown name renders raw with a muted note, so a new switch cannot ship unexplained unnoticed", async () => {
    renderWithQuery(<ProtectionStrip />, {
      "/scoreboard": { protections: [...protections(), { name: "new switch", value: "on", changed_at: null, last_fired: null }] },
    });
    expect(await screen.findByText("new switch")).toBeInTheDocument();
    const note = screen.getByText("No plain-English description yet");
    expect(note).toHaveClass("text-muted");
  });

  it("knows every name the Python side prints (the mapping has all eight)", () => {
    expect(Object.keys(PROTECTION_WORDS).sort()).toEqual([...NAMES].sort());
  });

  it("explains a limit's name on tap, in place", async () => {
    renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: protections() } });
    const btn = await screen.findByRole("button", { name: "Market-fall limit" });
    fireEvent.click(btn);
    expect(btn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Caps how much a sudden 10% market fall could cost/)).toBeVisible();
  });

  it("renders nothing while there is nothing to list", async () => {
    const { container } = renderWithQuery(<ProtectionStrip />, { "/scoreboard": { protections: [] } });
    await new Promise((r) => setTimeout(r, 20));
    expect(container.querySelector("section")).toBeNull();
  });

  it("holds no config threshold in its static copy (the slow brake's share comes from the payload)", () => {
    const src = readFileSync(join(__dirname, "ProtectionStrip.tsx"), "utf8") + readFileSync(join(__dirname, "scoreboard.ts"), "utf8");
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    expect(code).not.toMatch(/\b15\s*%/);
    expect(code.replace("moves 1%", "")).not.toMatch(/(?<![\[\w.-])\d+(?:\.\d+)?\s*%(?!\])/);
  });
});
