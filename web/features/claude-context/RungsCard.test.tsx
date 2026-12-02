import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { RungsCard } from "./RungsCard";
import type { Rung } from "./types";

afterEach(cleanup);

// All data below is synthetic: shaped like GET /claude/rungs, not read from the account.

const rung = (lever: string, over: Partial<Rung> = {}): Rung => ({
  lever,
  rung: "R0",
  granted_rung: "R2",
  source: "shipped",
  set_at: null,
  blockers: [],
  ...over,
});

const data: Rung[] = [
  rung("cut", { rung: "R1", granted_rung: "R1" }),
  rung("select", {
    blockers: ["the P7 stabilisation gate is shut: no boundary", "no signed evidence report"],
  }),
  rung("exits", { granted_rung: "X2", source: "breaker", set_at: "2026-11-24T21:00:00Z" }),
  rung("repair", { granted_rung: "R5-R", blockers: ["repair has no apply_live flag"] }),
  rung("plan_cap", { granted_rung: "R1", blockers: ["no signed evidence report"] }),
];

const serve = (d: Rung[]) => renderWithQuery(<RungsCard />, { "/claude/rungs": d });
const row = (name: string) => within(screen.getByRole("heading", { name }).closest("li") as HTMLElement);

describe("Rungs card", () => {
  it("shows each lever's rung as a word, its top rung and where the rung came from", async () => {
    serve(data);
    await screen.findByRole("heading", { name: "Size cut" });
    const cut = row("Size cut");
    expect(cut.getByText("Rung R1").getAttribute("data-tone")).toBe("flag");
    expect(cut.getByText("Top rung R1")).toBeInTheDocument();
    expect(cut.getByText("Shipped default, never changed.")).toBeInTheDocument();
    expect(cut.getByText("At its top rung.")).toBeInTheDocument();
    expect(row("Pick from the menu").getByText("Rung R0").getAttribute("data-tone")).toBe("neutral");
  });

  it("shows who set a rung and when", async () => {
    serve(data);
    await screen.findByRole("heading", { name: "Roll and close exits" });
    expect(row("Roll and close exits").getByText("Set by breaker, Nov 24, 4:00 PM ET.")).toBeInTheDocument();
  });

  it("names the plan's cap lever in words", async () => {
    serve(data);
    await screen.findByRole("heading", { name: "The plan's cap on new puts" });
    expect(row("The plan's cap on new puts").getByText("Rung R0")).toBeInTheDocument();
  });

  it("lists the blockers to the next rung", async () => {
    serve(data);
    await screen.findByRole("heading", { name: "Pick from the menu" });
    const select = row("Pick from the menu");
    expect(select.getByText("Before it can reach R2:")).toBeInTheDocument();
    const list = within(select.getByRole("list", { name: "Pick from the menu blockers" }));
    expect(list.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "the P7 stabilisation gate is shut: no boundary",
      "no signed evidence report",
    ]);
  });

  it("says nothing stands in the way when a lever below its top rung has no blocker", async () => {
    serve(data);
    await screen.findByRole("heading", { name: "Roll and close exits" });
    expect(row("Roll and close exits").getByText(/Nothing stands between it and X2/)).toBeInTheDocument();
  });

  it("says the source is unknown when it is blank", async () => {
    serve([rung("select", { source: "", blockers: ["x"] })]);
    expect(await screen.findByText("Source n/a.")).toBeInTheDocument();
  });

  it("says no lever is listed for an empty answer", async () => {
    serve([]);
    expect(await screen.findByText("No lever is listed.")).toBeInTheDocument();
  });

  it("says the request failed in a sentence", async () => {
    renderWithQuery(<RungsCard />, {});
    await waitFor(() => expect(screen.getByText(/Could not load Claude's rungs/)).toBeInTheDocument());
  });
});
