import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/trades/manual",
  useSearchParams: () => new URLSearchParams(),
}));
// The form has its own suite; here it is a stand-in.
vi.mock("@/features/trade/ManualOrder", () => ({ ManualOrder: () => <p>form stand-in</p> }));

import Page from "./page";

describe("Manual order page", () => {
  it("leads back to Trades on a cold open, above its heading", () => {
    render(<Page />);
    expect(screen.getByRole("link", { name: "Back to Trades" })).toHaveAttribute("href", "/trades");
    expect(screen.getByRole("heading", { level: 1, name: "Manual order" })).toBeInTheDocument();
  });
});
