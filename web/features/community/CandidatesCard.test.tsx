import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { CandidatesCard } from "./CandidatesCard";
import { candidate, response, run } from "./fixtures";

const PATH = "/community/candidates";

describe("CandidatesCard, Research's one-card summary", () => {
  it("says how many are worth considering and when it ran, and links to the page", async () => {
    const view = renderWithQuery(<CandidatesCard />, {
      [PATH]: response({
        run: run({ tickers: [candidate("A"), candidate("B"), candidate("C"), candidate("D", { group: "watch" })] }),
      }),
    });
    expect(await screen.findByText("3 worth considering, ran Fri 11 Dec")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Weekly candidates" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Weekly candidates" })).toHaveAttribute("href", "/research/candidates");
    expectNoNestedInteractive(view.container);
  });

  it("says the state in words when there is no report", async () => {
    renderWithQuery(<CandidatesCard />, { [PATH]: response({ state: "never_run", run: null, age_days: null }) });
    expect(await screen.findByText("No weekly check has finished yet.")).toBeInTheDocument();
  });

  it("says the check is off when it is off and has never run", async () => {
    renderWithQuery(<CandidatesCard />, { [PATH]: response({ enabled: false, state: "never_run", run: null }) });
    expect(await screen.findByText("The weekly check is off.")).toBeInTheDocument();
  });

  it("says an unreadable report is one, never a count of zero", async () => {
    renderWithQuery(<CandidatesCard />, { [PATH]: response({ state: "unreadable", run: null }) });
    expect(await screen.findByText("The newest report could not be read.")).toBeInTheDocument();
  });

  it("says a failed read in words, and keeps its link", async () => {
    apiFetchMock.mockImplementation(async () => {
      throw new Error("down");
    });
    renderWithQuery(<CandidatesCard />, {});
    expect(await screen.findByText("Could not be loaded right now.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Weekly candidates" })).toBeInTheDocument();
  });

  it("flags a report that is out of date", async () => {
    renderWithQuery(<CandidatesCard />, { [PATH]: response({ stale: true, age_days: 16 }) });
    expect(await screen.findByText("Out of date")).toHaveAttribute("data-tone", "flag");
  });
});
