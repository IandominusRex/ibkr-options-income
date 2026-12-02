import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { EpisodesCard } from "./EpisodesCard";
import { barLabel, readReport } from "./episodes";
import type { Episodes } from "./types";

afterEach(cleanup);

// All data below is synthetic: shaped like GET /claude/episodes, not read from the account.

const report = (over: Record<string, unknown> = {}) => ({
  lever: "cut",
  since: "2026-10-01",
  until: "2026-11-24",
  episodes: 140,
  scored: 120,
  clusters: 30,
  window: { model: "sonnet", effort: "high", prompt_hash: "abc123", context_version: "def456" },
  missing_by_cause: { no_review: 15, timeout: 5 },
  metric: {
    claude: { rules: 12.34, expiry: 8 },
    baseline: { rules: 10, expiry: 7.5 },
    placebo: { rules: -1.25, expiry: -2 },
    dumb: { rules: 3, expiry: 2 },
    skip: { rules: 0, expiry: 0 },
  },
  edges: {
    baseline: { point: 2.34, lower: 0.5, expiry_sign: 1 },
    placebo: { point: 13.6, lower: -1.2, expiry_sign: -1 },
  },
  legs: { down: 12, up_or_calm: 9 },
  bars: { episodes_ge_100: true, lower_gt_0_vs_placebo: false, down_leg_ge_10: true },
  bars_met: false,
  posterior_negative: 0.1,
  ...over,
});

const base = (over: Partial<Episodes> = {}): Episodes => ({
  as_of: "2026-11-25T15:00:00Z",
  levers: [
    { lever: "cut", report: report() },
    { lever: "exits", report: null },
  ],
  counts: {
    entry: { recorded: 140, resolved: 120, missing_by_cause: { no_review: 15, timeout: 5 } },
    roll: { recorded: 20, resolved: 18, missing_by_cause: {} },
  },
  ...over,
});

const serve = (data: Episodes) => renderWithQuery(<EpisodesCard />, { "/claude/episodes": data });
const lever = (name: string) => within(screen.getByRole("heading", { name }).closest("li") as HTMLElement);

describe("Episodes card", () => {
  it("shows a lever's period, counts, window and missing causes", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "Size cut on new puts" });
    const cut = lever("Size cut on new puts");
    expect(cut.getByText(/Oct 1 to Nov 24\. Episodes 140, scored 120, clusters 30\./)).toBeInTheDocument();
    expect(cut.getByText(/Window: model sonnet, effort high, prompt hash abc123, context version def456\./)).toBeInTheDocument();
    expect(cut.getByText("Not scored, by cause: no review 15, timeout 5.")).toBeInTheDocument();
  });

  it("shows the metric by policy under both valuations", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "Size cut on new puts" });
    const metric = within(lever("Size cut on new puts").getByRole("group", { name: /Result by policy/ }));
    expect(metric.getByText("Claude").nextSibling?.textContent).toBe("+12.3 / +8.0");
    expect(metric.getByText("Placebo").nextSibling?.textContent).toBe("−1.3 / −2.0");
    // A true zero is shown as a zero, not hidden.
    expect(metric.getByText("Skip").nextSibling?.textContent).toBe("0.0 / 0.0");
  });

  it("shows each control's edge, its lower bound and the expiry sign", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "Size cut on new puts" });
    const edges = within(lever("Size cut on new puts").getByRole("group", { name: "Claude's edge over each control" }));
    expect(edges.getByText("Python's baseline").nextSibling?.textContent).toBe("+2.3 (+0.5) +");
    expect(edges.getByText("Placebo").nextSibling?.textContent).toBe("+13.6 (−1.2) −");
  });

  it("lists the bars as a checklist in words, and says the bars are not met", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "Size cut on new puts" });
    const cut = lever("Size cut on new puts");
    expect(cut.getByText("Bars not met").getAttribute("data-tone")).toBe("flag");
    const bars = within(cut.getByRole("list", { name: "Bars" }));
    const rows = bars.getAllByRole("listitem").map((li) => li.textContent);
    expect(rows).toEqual([
      "MetAt least 100 scored episodes",
      "Not metLower bound above 0 against placebo",
      "MetAt least 10 sessions in a down leg",
    ]);
  });

  it("says Bars met when every bar holds", async () => {
    serve(base({ levers: [{ lever: "cut", report: report({ bars_met: true }) }] }));
    expect(await screen.findByText("Bars met")).toBeInTheDocument();
  });

  it("says no report yet for a lever without one", async () => {
    serve(base());
    await screen.findByRole("heading", { name: "Roll and close decisions" });
    expect(lever("Roll and close decisions").getByText("No report yet.")).toBeInTheDocument();
  });

  it("hatches a figure the report does not hold, never printing zero", async () => {
    serve(
      base({
        levers: [
          { lever: "cut", report: report({ metric: { claude: { rules: null } }, edges: {}, legs: {}, episodes: null }) },
        ],
      }),
    );
    await screen.findByRole("heading", { name: "Size cut on new puts" });
    const cut = lever("Size cut on new puts");
    const claude = cut.getByText("Claude").nextSibling as HTMLElement;
    expect(claude.textContent).toBe("n/a");
    expect(claude.className).toContain("hatch");
    expect(cut.getByText(/Episodes n\/a/)).toBeInTheDocument();
  });

  it("says the window is mixed, or that nothing was scored", async () => {
    serve(base({ levers: [{ lever: "cut", report: report({ window: "mixed" }) }, { lever: "exits", report: report({ window: null }) }] }));
    expect(await screen.findByText(/span more than one measurement window/)).toBeInTheDocument();
    expect(screen.getByText(/No episode has been scored yet/)).toBeInTheDocument();
  });

  it("shows the episode counts by kind with their missing causes", async () => {
    serve(base());
    const counts = within(await screen.findByRole("group", { name: "Episodes recorded" }));
    expect(counts.getByText("Entries").nextSibling?.textContent).toBe("140 recorded, 120 resolved, missing no review 15, timeout 5");
    expect(counts.getByText("Rolls").nextSibling?.textContent).toBe("20 recorded, 18 resolved");
  });

  it("says nothing has been recorded when there are no counts", async () => {
    serve(base({ counts: {} }));
    expect(await screen.findByText("No decision episode has been recorded yet.")).toBeInTheDocument();
  });

  it("says the request failed in a sentence", async () => {
    renderWithQuery(<EpisodesCard />, {});
    await waitFor(() => expect(screen.getByText(/Could not load Claude's record/)).toBeInTheDocument());
  });
});

describe("the Mastermind B2 levers", () => {
  const plain = (over: Record<string, unknown>) => report({ bars: {}, bars_met: false, ...over });

  it("names the three new levers in words", async () => {
    serve(
      base({
        levers: [
          { lever: "plan_cap", report: null },
          { lever: "ease", report: null },
          { lever: "repair", report: null },
        ],
      }),
    );
    await screen.findByRole("heading", { name: "The plan's cap on new puts" });
    expect(screen.getByRole("heading", { name: "Blocked lots Claude would let through" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Repair proposals" })).toBeInTheDocument();
  });

  it("says a record with no bar is record only, instead of bars not met", async () => {
    serve(
      base({
        levers: [
          { lever: "ease", report: plain({ lever: "ease", grant: "never (D9)" }) },
          { lever: "repair", report: plain({ lever: "repair", grant: "tap-only (P10)" }) },
        ],
      }),
    );
    await screen.findByRole("heading", { name: "Blocked lots Claude would let through" });
    const ease = lever("Blocked lots Claude would let through");
    expect(ease.getByText("Record only")).toBeInTheDocument();
    expect(ease.getByText("No bar can grant this: Claude never gains the power to let a blocked lot through.")).toBeInTheDocument();
    expect(ease.queryByText("Bars not met")).toBeNull();
    expect(ease.queryByRole("list", { name: "Bars" })).toBeNull();
    const repair = lever("Repair proposals");
    expect(repair.getByText("No bar can grant this: every repair is a tap, at every level of autonomy.")).toBeInTheDocument();
  });

  it("still lists the bars of the plan's cap", async () => {
    serve(
      base({
        levers: [
          {
            lever: "plan_cap",
            report: report({ lever: "plan_cap", bars: { sessions_ge_60: false, binds_where_review_did_not: true } }),
          },
        ],
      }),
    );
    await screen.findByRole("heading", { name: "The plan's cap on new puts" });
    const rows = within(lever("The plan's cap on new puts").getByRole("list", { name: "Bars" }))
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(rows).toEqual([
      "Not metAt least 60 sessions of record",
      "MetThe plan bound on at least 10 puts over at least 5 days where the review did not",
    ]);
  });

  it("counts the plan and blocked episodes in words", async () => {
    serve(base({ counts: { plan: { recorded: 3, resolved: 2, missing_by_cause: {} }, blocked: { recorded: 1, resolved: 0, missing_by_cause: {} } } }));
    const counts = within(await screen.findByRole("group", { name: "Episodes recorded" }));
    expect(counts.getByText("Plan caps").nextSibling?.textContent).toBe("3 recorded, 2 resolved");
    expect(counts.getByText("Blocked lots").nextSibling?.textContent).toBe("1 recorded, 0 resolved");
  });
});

describe("readReport", () => {
  it("reads anything that is not an object as no report", () => {
    expect(readReport(null)).toBeNull();
    expect(readReport("x")).toBeNull();
    expect(readReport([1])).toBeNull();
  });

  it("reads a wrong-typed field as unknown, never zero", () => {
    const r = readReport({ episodes: "140", metric: { claude: { rules: "1", expiry: 2 } }, bars_met: "yes" });
    expect(r?.episodes).toBeNull();
    expect(r?.metric[0]).toEqual({ policy: "claude", rules: null, expiry: 2 });
    expect(r?.barsMet).toBeNull();
  });

  it("orders the policies Claude first", () => {
    const r = readReport({ metric: { skip: {}, claude: {}, baseline: {} } });
    expect(r?.metric.map((m) => m.policy)).toEqual(["claude", "baseline", "skip"]);
  });
});

describe("barLabel", () => {
  it("names the pre-registered bars in words and leaves an unknown one as it is", () => {
    expect(barLabel("lower_gt_0_vs_dumb")).toBe("Lower bound above 0 against dumb");
    expect(barLabel("one_window")).toBe("One measurement window");
    expect(barLabel("sessions_ge_60")).toBe("At least 60 sessions of record");
    expect(barLabel("claim_audit_4_recent_weeks")).toBe(
      "Four passing weeks of the claim audit in a row, the newest ending within 21 days",
    );
    expect(barLabel("something_new")).toBe("something_new");
  });
});
