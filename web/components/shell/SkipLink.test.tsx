import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SkipLink } from "./SkipLink";

describe("SkipLink", () => {
  it("is a link to the page's content, hidden until it has focus", () => {
    render(<SkipLink />);
    const link = screen.getByRole("link", { name: "Skip to content" });
    expect(link).toHaveAttribute("href", "#main");
    expect(link).toHaveClass("sr-only");
    expect(link).toHaveClass("focus:not-sr-only");
  });
  it("is the first element it renders", () => {
    const { container } = render(<SkipLink />);
    expect(container.firstElementChild).toBe(screen.getByRole("link", { name: "Skip to content" }));
  });
});
