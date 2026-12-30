import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { apiFetchMock, renderWithQuery } from "@/lib/test-query";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { candidate, response, run } from "./fixtures";

const nav = vi.hoisted(() => ({ query: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: nav.replace }),
  usePathname: () => "/research/candidates",
  useSearchParams: () => new URLSearchParams(nav.query),
}));
import { CandidatesPage } from "./CandidatesPage";

const PATH = "/community/candidates";
const show = (data: object, query = "") => {
  nav.query = query;
  return renderWithQuery(<CandidatesPage />, { [PATH]: data });
};

describe("the frame", () => {
  it("leads back to Research, then the title and the dek, and says it changes nothing", async () => {
    const view = show(response());
    expect(screen.getByRole("link", { name: "Back to Research" })).toHaveAttribute("href", "/research");
    expect(screen.getByRole("heading", { level: 1, name: "Weekly candidates" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "Names worth a look, checked once a week from the market and options forums. This page changes nothing: you decide, on Universe.",
      ),
    ).toBeInTheDocument();
    await screen.findByText("Ran Fri 11 Dec, 3 days ago. 2 of 3 sources read. Market screen checked 60 of 412.");
    expect(view.container.innerHTML).not.toContain("\u2014");
  });

  it("holds its place while loading, and says a failed read in words", async () => {
    nav.query = "";
    apiFetchMock.mockImplementation(() => new Promise(() => {}));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const first = render(
      <QueryClientProvider client={qc}>
        <CandidatesPage />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status", { name: "Loading the weekly candidates" })).toBeInTheDocument();
    first.unmount();
    apiFetchMock.mockImplementation(async () => {
      throw new Error("down");
    });
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc2}>
        <CandidatesPage />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("The weekly candidates could not be loaded right now.")).toBeInTheDocument();
  });
});

describe("the states of spec 7.6", () => {
  it("off and never run: how to switch it on", async () => {
    show(response({ enabled: false, state: "never_run", run: null, age_days: null }));
    expect(
      await screen.findByText(
        "The weekly check is off. It is switched on with community.enabled in config/settings.yaml, or run once by hand with python -m scripts.run_community.",
      ),
    ).toBeInTheDocument();
  });

  it("on and never run: the next time, in ET and in Singapore", async () => {
    show(
      response({
        state: "never_run",
        run: null,
        age_days: null,
        schedule: { run_day: "friday", run_time_et: "12:30", next_due_et: "2026-12-11T12:30:00-05:00" },
      }),
    );
    expect(
      await screen.findByText(
        "No weekly check has finished yet. The next is due Fri 11 Dec at 12:30 ET (Sat 01:30 Singapore).",
      ),
    ).toBeInTheDocument();
  });

  it("ran with nothing passed: says so, then the run's notes and sources verbatim", async () => {
    show(
      response({
        run: run({
          tickers: [],
          below_bar: [],
          notes: ["Reddit was skipped: it asked for a login.", "The screen found nothing new."],
        }),
      }),
    );
    expect(await screen.findByText("No name passed this week.")).toBeInTheDocument();
    // shown under the sentence, and again in the closed "Where it looked"
    expect(screen.getAllByText("Reddit was skipped: it asked for a login.")[0]).toBeVisible();
    expect(screen.getAllByText("The screen found nothing new.")[0]).toBeVisible();
  });

  it("nothing worth considering but other names: the same sentence, the other chips still count", async () => {
    show(response({ run: run({ tickers: [candidate("AMD", { group: "watch" })], below_bar: [] }) }));
    expect(await screen.findByText("No name passed this week.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Watch\s*1$/ })).toBeInTheDocument();
  });

  it("off with an old report: shows the report with a line saying so", async () => {
    show(response({ enabled: false }));
    expect(await screen.findByText("The weekly check is off. This is the last report, from Fri 11 Dec.")).toBeInTheDocument();
    expect(screen.getByText("NVDA")).toBeInTheDocument();
  });

  it("stale: a flag word and the age", async () => {
    show(response({ stale: true, age_days: 16 }));
    expect(await screen.findByText("Out of date")).toHaveAttribute("data-tone", "flag");
    expect(screen.getByText("The newest report is 16 days old, so a run may have failed.")).toBeInTheDocument();
  });

  it("run missed: a flag word and where the log is", async () => {
    show(response({ run_missed: true }));
    expect(await screen.findByText("Did not finish")).toHaveAttribute("data-tone", "flag");
    expect(screen.getByText("This week's run wrote no report. Its log is logs/community.log.")).toBeInTheDocument();
  });

  it("newest unreadable: a hatched n/a and the older report's day", async () => {
    show(response({ unreadable_newer: ["2026-12-18"], run: run({ day: "2026-12-04" }), age_days: 10 }));
    const line = await screen.findByText(/The newest report could not be read\. Showing the one from Fri 4 Dec\./);
    expect(line.closest("p")?.querySelector(".hatch")).toHaveTextContent("n/a");
  });

  it("nothing readable at all", async () => {
    show(response({ state: "unreadable", run: null, age_days: null, unreadable_newer: ["2026-12-11"] }));
    expect(await screen.findByText(/No weekly report could be read\./)).toBeInTheDocument();
  });

  it("partly missing: each gap in its own line", async () => {
    show(
      response({
        run: run({
          account_known: false,
          screen: null,
          claude_status: "no view this week: asking it failed",
        }),
      }),
    );
    expect(await screen.findByText("The market screen did not run.")).toBeInTheDocument();
    expect(screen.getByText("Not read this week: EliteTrader (skipped).")).toBeInTheDocument();
    expect(screen.getByText("Claude: no view this week: asking it failed.")).toBeInTheDocument();
    expect(
      screen.getByText("The account size was not known, so each put's share of the account is n/a."),
    ).toBeInTheDocument();
  });
});

describe("a name's card", () => {
  it("names the name, why it surfaced, and both verdicts, Claude's labelled as Claude's", async () => {
    show(response());
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    const c = within(card);
    expect(c.getByRole("link", { name: "NVDA" })).toHaveAttribute("href", "/stock/NVDA");
    expect(c.getByText("NVDA Corp (synthetic)")).toBeInTheDocument();
    expect(c.getByText("New this week")).toBeInTheDocument();
    expect(c.getByText("3 people said they sold puts on it, across 2 sources.")).toBeInTheDocument();
    const verdict = c.getAllByText("Worth considering").find((el) => el.hasAttribute("data-tone"));
    expect(verdict).toHaveAttribute("data-tone", "neutral");
    expect(c.getByText("Claude's view")).toBeInTheDocument();
    expect(c.getByText("A steady business with liquid options.")).toBeInTheDocument();
  });

  it("flags only Too risky", async () => {
    show(response({ run: run({ tickers: [candidate("RSK", { group: "too_risky", python: { verdict: "TOO_RISKY", reasons: ["swings too far"], notes: [] } })] }) }), "show=notfit");
    expect(await screen.findByText("Too risky")).toHaveAttribute("data-tone", "flag");
  });

  it("a name outside the research directory is text, not a link, and says why it cannot be added", async () => {
    show(
      response({
        run: run({
          tickers: [
            candidate("NEW", {
              known_to_research: false,
              addable: { watchlist: false, would_own: false, reason_not: "not_in_research" },
            }),
          ],
        }),
      }),
    );
    const card = (await screen.findByRole("article", { name: /NEW/ })) as HTMLElement;
    expect(within(card).queryByRole("link", { name: "NEW" })).toBeNull();
    expect(within(card).queryByRole("link", { name: "Stock page" })).toBeNull();
    expect(within(card).queryByRole("link", { name: "Add on Universe" })).toBeNull();
    expect(
      within(card).getByText("Not in the research list yet, so it cannot be added here. Add it in config/universe.yaml."),
    ).toBeInTheDocument();
  });

  it("Claude's view is a hatched n/a with its status in words when it has none", async () => {
    show(response({ run: run({ claude_status: "not asked (turned off for this run)", tickers: [candidate("NVDA", { claude: null })] }) }));
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    const view = within(card).getByText("Claude's view").closest("div") as HTMLElement;
    expect(view.querySelector(".hatch")).toHaveTextContent("n/a");
    expect(view).toHaveTextContent("not asked (turned off for this run)");
  });

  it("shows the put's figures, and hatches the share of the account when the account was not known", async () => {
    show(response({ run: run({ account_known: false, tickers: [candidate("NVDA")] }) }));
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    const c = within(card);
    expect(c.getByText("$50.00, 18 Dec")).toBeInTheDocument();
    expect(c.getByText("$5,000")).toBeInTheDocument();
    const share = c.getByText("Of the account").closest("div") as HTMLElement;
    expect(share.querySelector(".hatch")).toHaveTextContent("n/a");
  });

  it("holds Python's reasons in a closed Every check, and the lists it is already on as chips", async () => {
    show(response({ run: run({ tickers: [candidate("NVDA", { lists_now: ["watchlist"], python: { verdict: "ADD", reasons: ["passes every check"], notes: ["one note"] } })] }) }));
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    const toggle = within(card).getByRole("button", { name: /Every check/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(within(card).getByText("passes every check")).toBeVisible();
    expect(within(card).getByText("one note")).toBeInTheDocument();
    expect(within(card).getByText("Already on")).toBeInTheDocument();
    expect(within(card).getByText("Watchlist")).toBeInTheDocument();
  });

  it("warns about a missing sector tag directly above Add on Universe", async () => {
    show(response({ run: run({ tickers: [candidate("NVDA", { sector_tag_now: null })] }) }));
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    const warning = within(card).getByText(
      "No sector tag yet. Set it in config/universe.yaml (suggested: tech) before adding this, or the sector limit will not count it.",
    );
    const next = warning.nextElementSibling as HTMLElement;
    expect(within(next).getByRole("link", { name: "Add on Universe" })).toHaveAttribute(
      "href",
      "/research/universe?add=NVDA&list=watchlist",
    );
  });

  it("offers no sector warning for a tagged name, and links the would-own list when only that is addable", async () => {
    show(response({ run: run({ tickers: [candidate("NVDA", { addable: { watchlist: false, would_own: true, reason_not: null } })] }) }));
    const card = (await screen.findByRole("article", { name: /NVDA/ })) as HTMLElement;
    expect(within(card).queryByText(/No sector tag yet/)).toBeNull();
    expect(within(card).getByRole("link", { name: "Add on Universe" })).toHaveAttribute(
      "href",
      "/research/universe?add=NVDA&list=would_own",
    );
  });

  it("a leveraged fund says so and can still be added", async () => {
    show(response({ run: run({ tickers: [candidate("TQQ", { leveraged: true })] }) }));
    const card = (await screen.findByRole("article", { name: /TQQ/ })) as HTMLElement;
    expect(within(card).getByText("Leveraged fund")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Add on Universe" })).toBeInTheDocument();
  });

  it("never looks approved: no lime anywhere, and a link to Universe, not a button that adds", async () => {
    const view = show(response());
    await screen.findByRole("article", { name: /NVDA/ });
    expect(view.container.innerHTML).not.toMatch(/bg-primary|text-primary|on-primary|lime/);
    expect(screen.queryByRole("button", { name: /^Add/ })).toBeNull();
    expect(apiFetchMock.mock.calls.every(([path]) => String(path).startsWith("/community/candidates"))).toBe(true);
  });

  it("holds no link or button inside another", async () => {
    const view = show(response({ run: run({ tickers: [candidate("NVDA", { sector_tag_now: null, lists_now: ["watchlist"] })] }) }));
    await screen.findByRole("article", { name: /NVDA/ });
    expectNoNestedInteractive(view.container);
  });
});

describe("the chips", () => {
  it("count each group, default to Worth considering, and write the choice to the address", async () => {
    show(response());
    expect(await screen.findByRole("button", { name: /^Worth considering\s*1$/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /^Code and Claude disagree\s*0$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Not a fit\s*0$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Already yours\s*0$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Too few people\s*1$/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Other/ })).toBeNull();
    expect(screen.queryByRole("article", { name: /AMD/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Watch\s*1$/ }));
    expect(nav.replace).toHaveBeenCalledWith("/research/candidates?show=watch", { scroll: false });
  });

  it("opens the group named in the address, and shows an Other chip for a name with no group", async () => {
    show(response({ run: run({ tickers: [candidate("OLD", { group: null })] }) }), "show=other");
    expect(await screen.findByRole("article", { name: /OLD/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Other\s*1$/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("lists the names with too few people, without a link", async () => {
    show(response(), "show=few");
    const row = (await screen.findByText(/1 person mentioned it/)).closest("li") as HTMLElement;
    expect(row).toHaveTextContent("ZZZ");
    expect(screen.queryByRole("link", { name: "ZZZ" })).toBeNull();
  });

  it("reads a junk value in the address as Worth considering", async () => {
    show(response(), "show=nonsense");
    expect(await screen.findByRole("article", { name: /NVDA/ })).toBeInTheDocument();
  });
});

describe("the review of your current names", () => {
  const own = (symbol: string, verdict: "KEEP" | "WATCH" | "REMOVE", over = {}) => ({
    symbol, verdict, line: `${symbol} line.`, kept_by_operator: false, unmeasured: 0, ...over,
  });

  it("counts the verdicts, then lists each name with its reason", async () => {
    show(response({ run: run({ universe: [own("SOXL", "REMOVE", { kept_by_operator: true }), own("AMD", "WATCH"), own("NVDA", "KEEP")] }) }));
    const toggle = await screen.findByRole("button", { name: /Your current names: 1 to remove, 1 to watch, 1 to keep/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    const rows = within(screen.getByRole("list", { name: "Your current names" })).getAllByRole("listitem");
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent("SOXL");
    expect(rows[0]).toHaveTextContent("Remove");
    expect(rows[0]).toHaveTextContent("You chose to keep it");
    expect(rows[0]).toHaveTextContent("SOXL line.");
    expect(within(rows[1]).getByRole("link", { name: /AMD/ })).toHaveAttribute("href", "/stock/AMD");
    expect(screen.queryByText(/could not be measured/)).toBeNull();
  });

  it("says when figures were missing, so a watch is not read as a finding", async () => {
    show(response({ run: run({ universe: [own("AMD", "WATCH", { unmeasured: 5 }), own("NVDA", "KEEP")] }) }));
    fireEvent.click(await screen.findByRole("button", { name: /Your current names/ }));
    expect(screen.getByText(/1 of 2 names has a figure that could not be measured/)).toBeInTheDocument();
  });

  it("is absent from a report written before the review existed", async () => {
    show(response({ run: run({ universe: [] }) }));
    await screen.findByRole("button", { name: /Where it looked/ });
    expect(screen.queryByRole("button", { name: /Your current names/ })).toBeNull();
  });
});

describe("where it looked and how to read it", () => {
  it("holds the sources with status words, the screen's counts and the notes, closed", async () => {
    show(response({ run: run({ notes: ["a verbatim note"] }) }));
    const toggle = await screen.findByRole("button", { name: /Where it looked/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(screen.getByText("Reddit")).toBeInTheDocument();
    expect(screen.getByText("Skipped")).toBeInTheDocument();
    expect(screen.getByText(/412 names on the lists that are not already yours/)).toBeInTheDocument();
    expect(screen.getByText("a verbatim note")).toBeInTheDocument();
  });

  it("closes with the report's caveats", async () => {
    show(response());
    const toggle = await screen.findByRole("button", { name: /How to read this/ });
    fireEvent.click(toggle);
    expect(screen.getByText(/A name being popular is not a reason to own it/)).toBeInTheDocument();
  });
});
