import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { apiFetchMock } from "@/lib/test-query";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/trades/999",
  useSearchParams: () => new URLSearchParams(),
}));

import Page from "./page";

async function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const params = Promise.resolve({ approvalId: "999" });
  await act(async () => {
    render(
      <QueryClientProvider client={qc}>
        <Suspense fallback={null}>
          <Page params={params} />
        </Suspense>
      </QueryClientProvider>,
    );
  });
}

describe("Proposal page, not found", () => {
  it("leads back by the trail and offers Trades, History and Home (ruling R18)", async () => {
    apiFetchMock.mockImplementation(async () => {
      throw new ApiError(404, "not found");
    });
    await mount();
    expect(await screen.findByText("This proposal does not exist or has been pruned.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Trades" })).toHaveAttribute("href", "/trades");
    expect(screen.getByRole("link", { name: "Trades, History" })).toHaveAttribute("href", "/trades?view=history");
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
  });

  it("says a failed load is not a missing proposal, with the same ways out", async () => {
    apiFetchMock.mockImplementation(async () => {
      throw new ApiError(500, "down");
    });
    await mount();
    expect(await screen.findByText(/could not be loaded/, undefined, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Trades, History" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument();
  });
});
