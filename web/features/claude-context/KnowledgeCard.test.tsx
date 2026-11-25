import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { KnowledgeCard } from "./KnowledgeCard";
import type { Knowledge, KnowledgeBlock } from "./types";

afterEach(cleanup);

// All data below is synthetic: shaped like GET /claude/knowledge, not read from the account.

const block = (name: string, facts: [string, string][], stale = false): KnowledgeBlock => ({
  name,
  as_of: null,
  stale,
  facts: facts.map(([id, text]) => ({ id, text })),
});

const snapshot = (over: Partial<NonNullable<Knowledge["review"]>> = {}) => ({
  at: "2026-11-25T14:30:00Z", // 9:30 AM ET
  age_minutes: 30,
  fact_tokens: 700,
  blocks: [
    block("BOOK", [
      ["BK1", "NLV 100,000"],
      ["BK2", "cash 40,000"],
    ]),
    block("MARKET STATE", [["MK1", "SPY calm"]]),
    block("EVENTS", [], true),
    block("NAMES", [], true),
    block("TRACK RECORD", [["TR1", "win rate 70%"]]),
  ],
  ...over,
});

const serve = (data: Knowledge) =>
  renderWithQuery(<KnowledgeCard />, { "/claude/knowledge": data });

const base = (over: Partial<Knowledge> = {}): Knowledge => ({
  as_of: "2026-11-25T15:00:00Z",
  review: snapshot(),
  roll: snapshot({ age_minutes: 5, fact_tokens: 300, blocks: [block("BOOK", [["BK1", "short put 205"]])] }),
  ...over,
});

describe("Knowledge card", () => {
  it("shows each snapshot's time, age and size, and each block's facts as id and text", async () => {
    serve(base());
    const review = within(await screen.findByRole("group", { name: "Candidate review" }));
    expect(review.getByText(/Recorded Nov 25, 9:30 AM ET, 30 min ago\. About 700 tokens of facts\./)).toBeInTheDocument();
    fireEvent.click(review.getByRole("button", { name: /BOOK/ }));
    const facts = within(review.getByRole("list", { name: "BOOK facts" }));
    expect(facts.getByText("BK1")).toBeInTheDocument();
    expect(facts.getByText("NLV 100,000")).toBeInTheDocument();
    expect(facts.getByText("cash 40,000")).toBeInTheDocument();
    expect(review.getByText("2 facts")).toBeInTheDocument();
    const roll = within(screen.getByRole("group", { name: "Roll review" }));
    expect(roll.getByText(/5 min ago/)).toBeInTheDocument();
  });

  it("marks a stale block with the word STALE and the hatch, and shows none of its facts", async () => {
    serve(base());
    const review = within(await screen.findByRole("group", { name: "Candidate review" }));
    const events = review.getByRole("button", { name: /EVENTS/ });
    const badge = within(events).getByText("STALE");
    expect(badge.className).toContain("hatch");
    fireEvent.click(events);
    const panel = within(events.closest("li") as HTMLElement);
    expect(panel.getByText(/showed no fact from this block/)).toBeInTheDocument();
    expect(review.queryByRole("list", { name: "EVENTS facts" })).toBeNull();
    // A block that has facts carries no STALE badge.
    expect(within(review.getByRole("button", { name: /BOOK/ })).queryByText("STALE")).toBeNull();
  });

  it("says so when no review or roll review has been recorded", async () => {
    serve(base({ review: null, roll: null }));
    expect(await screen.findByText("No candidate review has been recorded yet.")).toBeInTheDocument();
    expect(screen.getByText("No roll review has been recorded yet.")).toBeInTheDocument();
  });

  it("says a prompt carried no facts when the snapshot has no blocks", async () => {
    serve(base({ roll: snapshot({ blocks: [], fact_tokens: 0 }) }));
    const roll = within(await screen.findByRole("group", { name: "Roll review" }));
    expect(roll.getByText("That prompt carried no facts.")).toBeInTheDocument();
  });

  it("says when the age is unknown rather than printing a number", async () => {
    serve(base({ review: snapshot({ age_minutes: Number.NaN }) }));
    const review = within(await screen.findByRole("group", { name: "Candidate review" }));
    expect(review.getByText(/age n\/a/)).toBeInTheDocument();
  });

  it("says the request failed in a sentence", async () => {
    renderWithQuery(<KnowledgeCard />, {});
    await waitFor(() => expect(screen.getByText(/Could not load the facts the prompts showed/)).toBeInTheDocument());
  });

  it("draws a skeleton while the request is out", () => {
    serve(base());
    expect(screen.getByRole("status", { name: "Loading what the prompts showed" })).toBeInTheDocument();
  });
});
