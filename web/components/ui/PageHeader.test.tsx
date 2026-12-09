import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PageHeader } from "./PageHeader";

describe("PageHeader", () => {
  it("puts the back slot first, then the h1, the muted dek, then the actions, in that DOM order", () => {
    const { container } = render(
      <PageHeader
        back={<a href="/more">Back to More</a>}
        title="Universe"
        dek="The names the scan covers."
        actions={<button type="button">Refresh</button>}
      />,
    );
    const heading = screen.getByRole("heading", { level: 1, name: "Universe" });
    const back = screen.getByRole("link", { name: "Back to More" });
    const dek = screen.getByText("The names the scan covers.");
    const action = screen.getByRole("button", { name: "Refresh" });
    expect(dek).toHaveClass("text-muted");
    const order = [back, heading, dek, action];
    const all = Array.from(container.querySelectorAll("*"));
    expect(order.map((el) => all.indexOf(el))).toEqual([...order.map((el) => all.indexOf(el))].sort((a, b) => a - b));
    expect(back.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(heading.compareDocumentPosition(action) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("is only a title when given nothing else, and is not a banner landmark", () => {
    render(<PageHeader title="Trades" />);
    expect(screen.getByRole("heading", { level: 1, name: "Trades" })).toHaveClass("text-2xl", "font-extrabold");
    expect(screen.queryByRole("banner")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
