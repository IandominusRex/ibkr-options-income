import { existsSync } from "node:fs";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PAGES } from "@/features/search/pages";
const nav = vi.hoisted(() => ({ pathname: "/explain" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(),
}));
import { ExplainPage, PARTS } from "./ExplainPage";
import { GLOSSARY } from "./glossary";

describe("ExplainPage", () => {
  it("leads back to More", () => {
    render(<ExplainPage />);
    expect(screen.getByRole("link", { name: "Back to More" })).toHaveAttribute("href", "/more");
  });

  it("is titled How it works, with its sections in a fixed order, the Glossary last", () => {
    render(<ExplainPage />);
    expect(screen.getByRole("heading", { level: 1, name: "How it works" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "A day, from scan to order",
      "Who decides what",
      "Three books in one account",
      "Sizing and the market",
      "Rolls, assignment and freeing cash",
      "What keeps it safe",
      "Risk limits and the market comparison",
      "Where to look",
      "Glossary",
    ]);
  });

  it("links only to pages the console has (every link is in the search palette's page list)", () => {
    const known = new Set(PAGES.map((p) => p.href));
    for (const part of PARTS) for (const w of part.where) expect(known.has(w.href), w.href).toBe(true);
    render(<ExplainPage />);
    expect(screen.getAllByRole("link", { name: "Trades" })[0]).toHaveAttribute("href", "/trades");
  });

  it("states the core rule and both written exceptions as Claude's limits, not as Claude trading", () => {
    const { container } = render(<ExplainPage />);
    const text = container.textContent ?? "";
    expect(text).toContain("it is the only path to an order");
    expect(text).toContain("It never places, prices or gates an order");
    expect(text).toContain("Claude may lower, never raise, the contract count");
    expect(text).toContain("only recorded in live");
    expect(text).toContain("the console never sends an order itself");
  });

  it("says what a halt covers, who sizes, how a release is approved and how the value fair value is made", () => {
    const { container } = render(<ExplainPage />);
    const text = container.textContent ?? "";
    expect(text).toContain(
      "A halt from the console stops new wheel and value-book orders until you lift it; credit spreads have their own halt.",
    );
    expect(text).toContain(
      "Python sets every size; Claude can only lower the count of a put the system opens on its own, as above.",
    );
    expect(text).toContain("from SPY, QQQ and the VIX");
    expect(text).toContain("on Home, Trades and News");
    expect(text).toContain(
      "That buy can follow a Ready that Claude's verdict decided, and a release needs no tap of its own: it inherits the buy's approval. Python checks every step twice, and the close never pays more than the entry credit less the required profit.",
    );
    expect(text).toContain(
      "Claude's verdict decides Ready, Watch, Wait or No, and it picks one of five fair-value scenarios Python built from the company's filings, or none of them.",
    );
    expect(text).not.toContain("Every size is Python's.");
  });

  it("uses no em dash and none of the banned words", () => {
    const { container } = render(<ExplainPage />);
    const text = container.textContent ?? "";
    expect(text).not.toContain("—");
    expect(text).not.toMatch(/seamless|robust|unlock|elevate/i);
  });

  it("states no cap on the value book's fair value, which Python no longer applies", () => {
    const { container } = render(<ExplainPage />);
    expect(container.textContent ?? "").not.toContain("one and a half times");
  });

  it("replaces the eight-tab explainer, which is gone, and the search list describes the new page", () => {
    // vitest runs from web/, so this is web/components/explain.
    expect(existsSync("components/explain")).toBe(false);
    expect(PAGES.find((p) => p.href === "/explain")?.hint).toBe("The system in plain English");
  });

  it("has a Glossary card with one entry per term, each with its own anchor", () => {
    const { container } = render(<ExplainPage />);
    const card = container.querySelector("section#glossary") ?? container.querySelector("#glossary");
    expect(card).not.toBeNull();
    expect(within(card as HTMLElement).getByRole("heading", { level: 2, name: "Glossary" })).toBeInTheDocument();
    const entries = (card as HTMLElement).querySelectorAll("[id^='term-']");
    expect(entries).toHaveLength(GLOSSARY.length);
    for (const e of GLOSSARY) {
      const el = container.querySelector(`#term-${e.slug}`);
      expect(el, e.slug).not.toBeNull();
      expect(el).toHaveTextContent(e.label);
      expect(el).toHaveTextContent(e.short);
    }
  });

  it("says what the system calls a term when it has another name, and only then", () => {
    const { container } = render(<ExplainPage />);
    expect(container.querySelector("#term-mandate")).toHaveTextContent("The system calls this the mandate.");
    expect(container.querySelector("#term-risk-limits")).toHaveTextContent("The system calls this envelope enforce.");
    expect(container.querySelector("#term-regime")).toHaveTextContent("Shown as Normal, Cautious, Stressed, Crisis.");
    expect(container.querySelector("#term-credit-spread")).not.toHaveTextContent("The system calls this");
  });

  it("has a Risk limits and the market comparison card that quotes no config threshold", () => {
    const part = PARTS.find((p) => p.title === "Risk limits and the market comparison");
    expect(part).toBeDefined();
    const body = part!.body.join(" ");
    expect(body).toContain("Against the market");
    expect(body).toContain("Extra-risk features");
    expect(body).not.toMatch(/\d+(\.\d+)?\s*(%|pts|sessions|weeks)/);
  });

  it("is reached from the palette as Glossary, at the card's anchor", () => {
    const hit = PAGES.find((p) => p.label === "Glossary");
    expect(hit?.href).toBe("/explain#glossary");
    expect(hit?.hint).toBe("What the console's words mean");
  });

  it("makes each link a 44px row on a phone", () => {
    render(<ExplainPage />);
    // The page's Back link is its own row (44px on a phone, 32px from 768px); the rest are the "Where to look" links.
    for (const link of screen.getAllByRole("link", { name: /^(?!Back to)/ })) expect(link).toHaveClass("min-h-11", "md:min-h-0");
  });
});
