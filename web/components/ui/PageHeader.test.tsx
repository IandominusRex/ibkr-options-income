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

  it("keeps the actions beside the title and the dek on its own full-width row, so a phone never drops a lone Refresh under the sentence", () => {
    render(
      <PageHeader
        title="News"
        dek="What moved, what is scheduled this week, and what the news service made of it."
        actions={<button type="button">Refresh news</button>}
      />,
    );
    const heading = screen.getByRole("heading", { level: 1, name: "News" });
    const dek = screen.getByText(/What moved/);
    const action = screen.getByRole("button", { name: "Refresh news" }).parentElement as HTMLElement;
    const row = heading.parentElement as HTMLElement;
    // One flex row holds all three; the dek's own wrapper takes a whole line below the title and its actions. The
    // wrapper, not the dek: a 65ch cap on the dek itself would let a wide row keep it on the title's line.
    expect(row).toHaveClass("flex", "flex-wrap");
    expect(row).toContainElement(dek);
    expect(row).toContainElement(action);
    expect(dek.parentElement).toHaveClass("basis-full", "order-3");
    expect(dek).toHaveClass("max-w-[65ch]");
    expect(heading).toHaveClass("order-1");
    expect(action).toHaveClass("order-2");
  });
});
