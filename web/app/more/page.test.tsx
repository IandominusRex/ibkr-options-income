import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithQuery } from "@/lib/test-query";
import { OPEN_SEARCH_EVENT } from "@/lib/search";
import { THEME_STORAGE_KEY } from "@/lib/theme";
import MorePage from "./page";

const status = { as_of: new Date().toISOString(), rows: [] };

const controls = {
  as_of: new Date().toISOString(),
  autonomy: { level: "approve", label: "Approve each trade" },
  rungs: [{ level: "approve", label: "Approve each trade" }],
  halted: false,
  halt_reason: null,
  halted_at: null,
  mode: "paper",
  drain_healthy: true,
  drain_last_seen: null,
  pending_commands: 0,
};

const target = { as_of: new Date().toISOString(), source: "none", target: { mode: "off", amount: null, pct: null, base: null } };
const month = { as_of: new Date().toISOString(), book: "paper", spreads_available: true, pay: { month: "2026-10-01", month_start_value: null } };
const served = { "/system/status": status, "/options/controls": controls, "/pnl/target": target, "/pnl/month": month };

describe("More page", () => {
  it("offers light, dark and follow-OS themes and persists the choice", () => {
    renderWithQuery(<MorePage />, served);
    const group = screen.getByRole("group", { name: "Theme" });
    expect(group).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Follow OS" }));
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
  });
  it("links to the pages that have no tab on a phone", () => {
    renderWithQuery(<MorePage />, served);
    expect(screen.getByRole("link", { name: /How it works/ })).toHaveAttribute("href", "/explain");
    expect(screen.getByRole("link", { name: /^Research/ })).toHaveAttribute("href", "/research");
    expect(screen.getByRole("link", { name: /News/ })).toHaveAttribute("href", "/news");
    expect(screen.getByRole("link", { name: /Import a statement/ })).toHaveAttribute("href", "/ledger/import");
    expect(screen.getByRole("link", { name: /How it works/ })).toHaveTextContent("The system in plain English, and where to see it");
  });

  it("opens on six groups, each with its own small heading, in this order", () => {
    renderWithQuery(<MorePage />, served);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["Look things up", "Records", "Learn", "Bot", "Settings", "System"]);
  });
  it("puts each row under its group", async () => {
    renderWithQuery(<MorePage />, served);
    const group = (name: string) => screen.getByRole("region", { name });
    const look = group("Look things up");
    expect(within(look).getByRole("button", { name: /^Search/ })).toBeInTheDocument();
    for (const n of ["Research", "Universe", "Weekly candidates", "News"]) expect(within(look).getByRole("link", { name: new RegExp(`^${n}`) })).toBeInTheDocument();
    const records = group("Records");
    for (const n of ["Ledger", "Import a statement"]) expect(within(records).getByRole("link", { name: new RegExp(`^${n}`) })).toBeInTheDocument();
    const learn = group("Learn");
    for (const n of ["How it works", "What Claude knows"]) expect(within(learn).getByRole("link", { name: new RegExp(`^${n}`) })).toBeInTheDocument();
    expect(await within(group("Bot")).findByRole("button", { name: /Bot running/ })).toBeInTheDocument();
    const settings = group("Settings");
    expect(within(settings).getByRole("group", { name: "Theme" })).toBeInTheDocument();
    expect(await within(settings).findByRole("heading", { name: "Monthly income target" })).toBeInTheDocument();
    const system = group("System");
    expect(within(system).getByRole("heading", { name: "Credits" })).toBeInTheDocument();
    expect(within(system).getByRole("region", { name: "System status" })).toBeInTheDocument();
  });
  it("has no Value book row, and describes Research as the value book's candidates, names you follow and sectors", () => {
    renderWithQuery(<MorePage />, served);
    expect(screen.queryByRole("link", { name: /^Value book/ })).toBeNull();
    expect(screen.getByRole("link", { name: /^Research/ })).toHaveTextContent("Value book candidates, names you follow and sectors");
  });
  it("offers Search first, for a phone, which has no rail and no shortcut", () => {
    renderWithQuery(<MorePage />, served);
    const seen = vi.fn();
    window.addEventListener(OPEN_SEARCH_EVENT, seen);
    fireEvent.click(screen.getByRole("button", { name: /^Search/ }));
    window.removeEventListener(OPEN_SEARCH_EVENT, seen);
    expect(seen).toHaveBeenCalledTimes(1);
  });
  it("links to What Claude knows, the page that shows the market picture and what each call reads", () => {
    renderWithQuery(<MorePage />, served);
    expect(screen.getByRole("link", { name: /What Claude knows/ })).toHaveAttribute("href", "/more/claude");
  });
  it("links to Universe, and to the Ledger view on Activity", () => {
    renderWithQuery(<MorePage />, served);
    expect(screen.getByRole("link", { name: /^Universe/ })).toHaveAttribute("href", "/research/universe");
    expect(screen.getByRole("link", { name: /^Ledger/ })).toHaveAttribute("href", "/activity?view=ledger");
  });
  it("is where the monthly income target is set", async () => {
    renderWithQuery(<MorePage />, served);
    expect(await screen.findByRole("heading", { name: "Monthly income target" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Target type" })).toBeInTheDocument();
  });
  it("carries the chart library's licence link, which is no longer on the chart", () => {
    renderWithQuery(<MorePage />, served);
    const link = screen.getByRole("link", { name: /TradingView/ });
    expect(link).toHaveAttribute("href", "https://www.tradingview.com/");
    expect(screen.getByRole("heading", { name: "Credits" })).toBeInTheDocument();
  });
  it("reaches the bot controls on a phone, where the rail is hidden", async () => {
    renderWithQuery(<MorePage />, served);
    expect(await screen.findByRole("button", { name: /Bot running/ })).toBeInTheDocument();
  });
});
