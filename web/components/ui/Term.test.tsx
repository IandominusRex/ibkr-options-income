import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { glossaryEntry } from "@/features/explain/glossary";
import { Term } from "./Term";

describe("Term", () => {
  it("is a native button with the entry's label, closed, naming a hidden sentence", () => {
    render(<Term slug="drawdown" />);
    const entry = glossaryEntry("drawdown");
    const btn = screen.getByRole("button", { name: entry!.label });
    expect(btn.tagName).toBe("BUTTON");
    expect(btn).toHaveAttribute("type", "button");
    expect(btn).toHaveAttribute("aria-expanded", "false");
    const panel = document.getElementById(btn.getAttribute("aria-controls")!);
    expect(panel).not.toBeNull();
    expect(panel).not.toBeVisible();
    expect(panel).toHaveTextContent(entry!.short);
  });

  it("draws its label with a dotted underline in the muted ink, and nothing floats", () => {
    render(<Term slug="drawdown">drawdown</Term>);
    const btn = screen.getByRole("button", { name: "drawdown" });
    expect(btn.className).toContain("decoration-dotted");
    expect(btn.className).toContain("decoration-muted");
    const panel = document.getElementById(btn.getAttribute("aria-controls")!)!;
    expect(panel.className).not.toMatch(/absolute|fixed|shadow/);
  });

  it("a click opens the sentence in place, with a link to its place on How it works", () => {
    render(<Term slug="beta" />);
    const btn = screen.getByRole("button", { name: "Beta" });
    fireEvent.click(btn);
    expect(btn).toHaveAttribute("aria-expanded", "true");
    const panel = document.getElementById(btn.getAttribute("aria-controls")!)!;
    expect(panel).toBeVisible();
    expect(panel).toHaveTextContent(glossaryEntry("beta")!.short);
    expect(screen.getByRole("link", { name: "More on How it works" })).toHaveAttribute("href", "/explain#term-beta");
    fireEvent.click(btn);
    expect(btn).toHaveAttribute("aria-expanded", "false");
  });

  it("Escape closes it and returns focus to the label", () => {
    render(<Term slug="beta" />);
    const btn = screen.getByRole("button", { name: "Beta" });
    fireEvent.click(btn);
    const link = screen.getByRole("link", { name: "More on How it works" });
    link.focus();
    fireEvent.keyDown(link, { key: "Escape" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    expect(btn).toHaveFocus();
  });

  it("Escape on a closed term does nothing", () => {
    render(<Term slug="beta" />);
    const btn = screen.getByRole("button", { name: "Beta" });
    fireEvent.keyDown(btn, { key: "Escape" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
  });

  it("two terms on one page get their own panels", () => {
    render(
      <>
        <Term slug="beta" />
        <Term slug="drawdown" />
      </>,
    );
    const a = screen.getByRole("button", { name: "Beta" });
    const b = screen.getByRole("button", { name: "Fall from its high" });
    expect(a.getAttribute("aria-controls")).not.toBe(b.getAttribute("aria-controls"));
  });

  it("an unknown slug throws outside production, so a typo cannot ship quietly", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Term slug="no-such-term" />)).toThrow(/no-such-term/);
    spy.mockRestore();
  });
});
