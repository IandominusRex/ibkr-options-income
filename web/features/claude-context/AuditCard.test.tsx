import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { AuditCard } from "./AuditCard";
import type { Audits, WeekVerdict } from "./types";

afterEach(cleanup);

// All data below is synthetic: shaped like GET /claude/audits, not read from the account.

const week = (w: string, over: Partial<WeekVerdict> = {}): WeekVerdict => ({
  week: w,
  samples: 2,
  factual: 9,
  hallucinated: 0,
  misstated: 0,
  passed: true,
  ...over,
});

const base = (over: Partial<Audits> = {}): Audits => ({
  as_of: "2026-11-25T15:00:00Z",
  weeks: [
    week("2026-W46", { passed: false, hallucinated: 1 }),
    week("2026-W47"),
    week("2026-W48", { factual: 0, passed: null }),
  ],
  consecutive_passes: 1,
  needed: 4,
  ...over,
});

const serve = (d: Audits) => renderWithQuery(<AuditCard />, { "/claude/audits": d });

describe("Audit card", () => {
  it("shows the run of passing weeks against the four B2 needs", async () => {
    serve(base());
    expect(await screen.findByText("1 of 4 consecutive passing weeks")).toBeInTheDocument();
  });

  it("lists the weeks newest first with their counts and a verdict word", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "2026-W48" });
    const heads = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(heads).toEqual(["2026-W48", "2026-W47", "2026-W46"]);
    const w47 = within(screen.getByRole("heading", { name: "2026-W47" }).closest("li") as HTMLElement);
    expect(w47.getByText("Passed").getAttribute("data-tone")).toBe("neutral");
    expect(w47.getByText(/2 reviews sampled, 9 factual claims judged, 0 hallucinated, 0 overstated or understated\./)).toBeInTheDocument();
    const w46 = within(screen.getByRole("heading", { name: "2026-W46" }).closest("li") as HTMLElement);
    expect(w46.getByText("Failed").getAttribute("data-tone")).toBe("flag");
    expect(w46.getByText(/1 hallucinated/)).toBeInTheDocument();
  });

  it("marks a week with an unanswered sample Pending, hatched, never Passed or Failed", async () => {
    serve(base());
    const w48 = within((await screen.findByRole("heading", { name: "2026-W48" })).closest("li") as HTMLElement);
    expect(w48.getByText("Pending").className).toContain("hatch");
    expect(w48.queryByText("Passed")).toBeNull();
    expect(w48.queryByText("Failed")).toBeNull();
  });

  it("says no week has been sampled, and still shows zero of four", async () => {
    serve(base({ weeks: [], consecutive_passes: 0 }));
    expect(await screen.findByText("No week has been sampled yet.")).toBeInTheDocument();
    expect(screen.getByText("0 of 4 consecutive passing weeks")).toBeInTheDocument();
  });

  it("shows the newest eight weeks and the rest on request", async () => {
    const weeks = Array.from({ length: 10 }, (_, i) => week(`2026-W${String(30 + i).padStart(2, "0")}`));
    serve(base({ weeks, consecutive_passes: 10 }));
    await screen.findByText("10 of 4 consecutive passing weeks");
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(8);
    fireEvent.click(screen.getByRole("button", { name: "Show all 10" }));
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(10);
  });

  it("says the request failed in a sentence", async () => {
    renderWithQuery(<AuditCard />, {});
    await waitFor(() => expect(screen.getByText(/Could not load the claim audit/)).toBeInTheDocument());
  });
});
