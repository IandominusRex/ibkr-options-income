import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({
  back: vi.fn(),
  push: vi.fn(),
  pathname: "/stock/BAC",
  params: new URLSearchParams(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: nav.back, push: nav.push, replace: vi.fn() }),
  usePathname: () => nav.pathname,
  useSearchParams: () => nav.params,
}));

import { TRAIL_KEY } from "@/lib/trail";
import type { Crumb } from "@/lib/where";
import { BackLink, PageTrail } from "./BackLink";
import { Breadcrumb } from "./Breadcrumb";
import { NavTrailProvider, useCrumb } from "./NavTrail";

const T: Crumb = { href: "/trades?day=2026-12-08&view=history", label: "Trades, Tue 8 Dec" };
const P: Crumb = { href: "/positions/BAC/2026-12-18_P42", label: "BAC $42 put" };

function seed(trail: Crumb[]) {
  sessionStorage.setItem(TRAIL_KEY, JSON.stringify(trail));
}

// jsdom cannot navigate: stop a link's default action before it reaches the document (the links'
// own handlers still run, so a Back through history is still seen).
const stop = (e: Event) => e.preventDefault();
afterEach(() => document.removeEventListener("click", stop, true));

beforeEach(() => {
  document.addEventListener("click", stop, true);
  sessionStorage.clear();
  nav.back.mockReset();
  nav.pathname = "/stock/BAC";
  nav.params = new URLSearchParams();
});

describe("BackLink", () => {
  it("on a cold load names the page under this one but navigates by link, not history", async () => {
    seed([T, P]);
    render(
      <NavTrailProvider>
        <BackLink />
      </NavTrailProvider>,
    );
    const link = await screen.findByRole("link", { name: "Back to BAC $42 put" });
    expect(link).toHaveAttribute("href", P.href);
    fireEvent.click(link);
    expect(nav.back).not.toHaveBeenCalled();
    expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toEqual([T, P, { href: "/stock/BAC", label: "BAC" }]);
  });

  it("leaves a modified click to the browser", async () => {
    seed([T, P]);
    render(
      <NavTrailProvider>
        <BackLink />
      </NavTrailProvider>,
    );
    fireEvent.click(await screen.findByRole("link", { name: "Back to BAC $42 put" }), { metaKey: true });
    expect(nav.back).not.toHaveBeenCalled();
  });

  it("with an empty trail falls back to the section parent and navigates", async () => {
    nav.pathname = "/trades/7";
    render(
      <NavTrailProvider>
        <BackLink />
      </NavTrailProvider>,
    );
    const link = await screen.findByRole("link", { name: "Back to Trades" });
    expect(link).toHaveAttribute("href", "/trades");
    fireEvent.click(link);
    expect(nav.back).not.toHaveBeenCalled();
    await waitFor(() => expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toHaveLength(1));
  });

  it("drops a hostile stored entry and falls back", async () => {
    seed([{ href: "//evil.example", label: "Trades" }]);
    nav.pathname = "/news/BAC";
    render(
      <NavTrailProvider>
        <BackLink />
      </NavTrailProvider>,
    );
    expect(await screen.findByRole("link", { name: "Back to News" })).toHaveAttribute("href", "/news");
  });

  it("shows nothing on a top-level destination", () => {
    nav.pathname = "/portfolio";
    const { container } = render(
      <NavTrailProvider>
        <BackLink />
      </NavTrailProvider>,
    );
    expect(container.querySelector("a")).toBeNull();
  });
});

function Named() {
  useCrumb("BAC proposal");
  return <BackLink />;
}

describe("useCrumb", () => {
  it("lets a page name its own entry", async () => {
    nav.pathname = "/trades/7";
    seed([T]);
    render(
      <NavTrailProvider>
        <Named />
      </NavTrailProvider>,
    );
    await waitFor(() =>
      expect(JSON.parse(sessionStorage.getItem(TRAIL_KEY) ?? "[]")).toEqual([T, { href: "/trades/7", label: "BAC proposal" }]),
    );
  });
});

describe("Breadcrumb", () => {
  it("shows the path, this page last and not a link, only from 768px", async () => {
    seed([T, P]);
    render(
      <NavTrailProvider>
        <Breadcrumb />
      </NavTrailProvider>,
    );
    const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(crumbs).toHaveClass("hidden", "md:block");
    expect(screen.getByRole("link", { name: "Trades, Tue 8 Dec" })).toHaveAttribute("href", T.href);
    expect(screen.getByRole("link", { name: "BAC $42 put" })).toBeInTheDocument();
    expect(screen.getByText("BAC")).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("link", { name: "BAC" })).toBeNull();
  });

  it("shows four crumbs at most, with an ellipsis for older ones", async () => {
    seed([
      { href: "/trades/1", label: "One" },
      { href: "/trades/2", label: "Two" },
      { href: "/trades/3", label: "Three" },
      { href: "/trades/4", label: "Four" },
      { href: "/trades/5", label: "Five" },
    ]);
    render(
      <NavTrailProvider>
        <Breadcrumb />
      </NavTrailProvider>,
    );
    await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(screen.getByText("Earlier pages")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Two" })).toBeNull();
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["Three", "Four", "Five"]);
  });

  it("on a cold load every crumb navigates by link (history is used only on a pushed visit)", async () => {
    seed([T, P]);
    render(
      <NavTrailProvider>
        <Breadcrumb />
      </NavTrailProvider>,
    );
    fireEvent.click(await screen.findByRole("link", { name: "Trades, Tue 8 Dec" }));
    expect(nav.back).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("link", { name: "BAC $42 put" }));
    expect(nav.back).not.toHaveBeenCalled();
  });

  it("PageTrail holds both", async () => {
    seed([T, P]);
    render(
      <NavTrailProvider>
        <PageTrail />
      </NavTrailProvider>,
    );
    expect(await screen.findByRole("link", { name: "Back to BAC $42 put" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toBeInTheDocument();
  });
});
