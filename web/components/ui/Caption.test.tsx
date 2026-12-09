import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Caption } from "./Caption";

describe("Caption", () => {
  it("is a muted 13px line of text", () => {
    render(<Caption>Two promises, measured against a mix.</Caption>);
    const p = screen.getByText("Two promises, measured against a mix.");
    expect(p.tagName).toBe("P");
    expect(p.className).toContain("text-muted");
    expect(p.className).toContain("text-[0.8125rem]");
  });
  it("takes an id so a heading can point at it", () => {
    render(<Caption id="why">Why</Caption>);
    expect(screen.getByText("Why")).toHaveAttribute("id", "why");
  });
});
