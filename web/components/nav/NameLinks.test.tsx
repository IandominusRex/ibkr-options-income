import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { NameLinks } from "./NameLinks";

const NOW = "2026-12-09T15:00:00Z";
const positions = (underlyings: string[], source = "monitor") => ({
  as_of: NOW,
  source,
  degraded: false,
  groups: underlyings.map((u) => ({ as_of: NOW, underlying: u, stock: null, options: [] })),
});
const campaigns = (n: number) => ({
  as_of: NOW,
  campaigns: Array.from({ length: n }, (_, i) => ({ campaign_id: `c${i}`, symbol: "BAC" })),
});
const value = (file: boolean, available = true) => ({
  as_of: NOW,
  available,
  symbol: "BAC",
  computed: "stored",
  file: file ? { symbol: "BAC" } : null,
});
const never = new Promise(() => {});

const labels = () => screen.getAllByRole("listitem").map((li) => li.textContent);

describe("NameLinks", () => {
  it("shows every pill for a held name with a wheel and a value file", async () => {
    renderWithQuery(<NameLinks symbol="bac" />, {
      "/portfolio/positions": positions(["BAC"]),
      "/portfolio/campaigns?symbol=BAC": campaigns(1),
      "/value/BAC": value(true),
    });
    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]));
    expect(screen.getByRole("navigation", { name: "BAC pages" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Your positions" })).toHaveAttribute("href", "/portfolio?q=BAC");
    expect(screen.getByRole("link", { name: "The wheel" })).toHaveAttribute("href", "/portfolio?view=campaigns&symbol=BAC");
    expect(screen.getByRole("link", { name: "Value file" })).toHaveAttribute("href", "/stock/BAC#value-block-BAC");
    expect(screen.getByRole("link", { name: "Ledger" })).toHaveAttribute("href", "/ledger/ticker/BAC");
    expect(screen.getByRole("link", { name: "News" })).toHaveAttribute("href", "/news/BAC");
  });

  it("hides what a name not held has no use for", async () => {
    renderWithQuery(<NameLinks symbol="BAC" />, {
      "/portfolio/positions": positions(["NVDA"]),
      "/portfolio/campaigns?symbol=BAC": campaigns(0),
      "/value/BAC": value(false),
    });
    await waitFor(() => expect(labels()).toEqual(["Stock", "Ledger", "News"]));
  });

  it("shows a pill whose read has not answered", () => {
    renderWithQuery(<NameLinks symbol="BAC" />, {
      "/portfolio/positions": never,
      "/portfolio/campaigns?symbol=BAC": never,
      "/value/BAC": never,
    });
    expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]);
  });

  it("shows a pill whose read failed (unknown is never none)", async () => {
    renderWithQuery(<NameLinks symbol="BAC" />, {});
    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "The wheel", "Value file", "Ledger", "News"]));
  });

  it("an unreadable book or no snapshot still offers the pill", async () => {
    renderWithQuery(<NameLinks symbol="BAC" />, {
      "/portfolio/positions": positions([], "none"),
      "/portfolio/campaigns?symbol=BAC": campaigns(0),
      "/value/BAC": value(false, false),
    });
    await waitFor(() => expect(labels()).toEqual(["Stock", "Your positions", "Value file", "Ledger", "News"]));
  });

  it("the page you are on is plain text, and extra pills lead", async () => {
    renderWithQuery(<NameLinks symbol="BAC" current="news" extra={[{ label: "Position", href: "/positions/BAC/shares" }]} />, {
      "/portfolio/positions": positions(["BAC"]),
      "/portfolio/campaigns?symbol=BAC": campaigns(0),
      "/value/BAC": value(false),
    });
    await waitFor(() => expect(labels()).toEqual(["Position", "Stock", "Your positions", "Ledger", "News"]));
    expect(screen.queryByRole("link", { name: "News" })).toBeNull();
    expect(screen.getByText("News")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Position" })).toHaveAttribute("href", "/positions/BAC/shares");
  });
});
