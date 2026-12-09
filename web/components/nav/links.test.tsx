import { render, screen } from "@testing-library/react";
import Link from "next/link";
import { describe, expect, it } from "vitest";
import { optionSlug } from "@/features/home/positions";
import { expectNoNestedInteractive } from "@/lib/test-nesting";
import { ContractLink, DayLink, ProposalLink, TickerLink, tickerHref } from "./links";

describe("TickerLink", () => {
  it("a bare symbol is the stock page, underlined", () => {
    render(<TickerLink symbol="bac" />);
    const a = screen.getByRole("link", { name: "BAC" });
    expect(a).toHaveAttribute("href", "/stock/BAC");
    expect(a.className).toContain("underline");
  });
  it("names a destination that is not the stock page", () => {
    render(
      <>
        <TickerLink symbol="BAC" to="news" />
        <TickerLink symbol="BAC" to="ledger" />
        <TickerLink symbol="BAC" to="value" />
      </>,
    );
    expect(screen.getByRole("link", { name: "BAC news" })).toHaveAttribute("href", "/news/BAC");
    expect(screen.getByRole("link", { name: "BAC in the ledger" })).toHaveAttribute("href", "/ledger/ticker/BAC");
    expect(screen.getByRole("link", { name: "BAC" })).toHaveAttribute("href", "/stock/BAC#value-block-BAC");
  });
  it("encodes a symbol", () => {
    expect(tickerHref("brk/b")).toBe("/stock/BRK%2FB");
  });
});

describe("ContractLink", () => {
  it("builds the address optionSlug builds, and words the contract", () => {
    render(<ContractLink underlying="BAC" expiry="2026-12-18" right="P" strike={42} />);
    expect(screen.getByRole("link", { name: "BAC $42 put" })).toHaveAttribute(
      "href",
      `/positions/BAC/${optionSlug("2026-12-18", "P", 42)}`,
    );
  });
});

describe("ProposalLink", () => {
  it("is worded Proposal and may carry Trades' return query", () => {
    render(
      <>
        <ProposalLink approvalId={7} />
        <ProposalLink approvalId={8} query="view=history&day=2026-12-08">
          Proposal 8
        </ProposalLink>
      </>,
    );
    expect(screen.getByRole("link", { name: "Proposal" })).toHaveAttribute("href", "/trades/7");
    expect(screen.getByRole("link", { name: "Proposal 8" })).toHaveAttribute("href", "/trades/8?view=history&day=2026-12-08");
  });
});

describe("DayLink", () => {
  it("opens the day in History, and leaves a non-day as text", () => {
    render(
      <>
        <DayLink date="2026-12-08" />
        <DayLink date="soon" />
      </>,
    );
    expect(screen.getByRole("link", { name: "Tue 8 Dec" })).toHaveAttribute("href", "/trades?view=history&day=2026-12-08");
    expect(screen.getByText("soon").tagName).toBe("SPAN");
  });
});

describe("expectNoNestedInteractive", () => {
  it("passes siblings and catches a link inside a link", () => {
    const ok = render(
      <div>
        <TickerLink symbol="BAC" /> <ProposalLink approvalId={1} />
      </div>,
    );
    expectNoNestedInteractive(ok.container);
    ok.unmount();
    const bad = render(
      <Link href="/trades/1">
        <span>
          <button type="button">x</button>
        </span>
      </Link>,
    );
    expect(() => expectNoNestedInteractive(bad.container)).toThrow();
  });
});
