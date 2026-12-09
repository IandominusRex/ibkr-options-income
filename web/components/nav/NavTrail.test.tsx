import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({
  back: vi.fn(),
  push: vi.fn(),
  pathname: "/trades",
  params: new URLSearchParams(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ back: nav.back, push: nav.push, replace: vi.fn() }),
  usePathname: () => nav.pathname,
  useSearchParams: () => nav.params,
}));

import { TRAIL_KEY } from "@/lib/trail";
import type { Crumb } from "@/lib/where";
import { BackLink } from "./BackLink";
import { Breadcrumb } from "./Breadcrumb";
import { NavTrailProvider, useTrail } from "./NavTrail";

const T: Crumb = { href: "/trades?day=2026-12-08&view=history", label: "Trades, Tue 8 Dec" };
const P: Crumb = { href: "/positions/BAC/2026-12-18_P42", label: "BAC $42 put" };
const S: Crumb = { href: "/stock/BAC", label: "BAC" };

// The browser's history length, which a test moves the way a push, a replace or a hash link would.
let historyLength = 1;
const stop = (e: Event) => e.preventDefault();

function Probe() {
  const { aligned } = useTrail();
  return <output data-testid="aligned">{aligned === null ? "null" : String(aligned.len)}</output>;
}

function Tree() {
  return (
    <NavTrailProvider>
      <Probe />
      <BackLink />
      <Breadcrumb />
    </NavTrailProvider>
  );
}

function go(view: ReturnType<typeof render>, href: string, grow = 1) {
  const [path, qs = ""] = href.split("?");
  nav.pathname = path;
  nav.params = new URLSearchParams(qs);
  historyLength += grow;
  view.rerender(<Tree />);
}

const aligned = () => screen.getByTestId("aligned").textContent;

beforeEach(() => {
  document.addEventListener("click", stop, true);
  sessionStorage.clear();
  nav.back.mockReset();
  nav.pathname = "/trades";
  nav.params = new URLSearchParams();
  historyLength = 4;
  Object.defineProperty(window.history, "length", { configurable: true, get: () => historyLength });
});
afterEach(() => {
  document.removeEventListener("click", stop, true);
  vi.restoreAllMocks();
});

describe("the trail's alignment with the browser's history", () => {
  it("a pushed visit after the first is aligned, and Back then uses history once", async () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    expect(aligned()).toBe("null"); // the first visit in a document never aligns
    go(view, P.href);
    expect(aligned()).toBe(String(historyLength));
    fireEvent.click(await screen.findByRole("link", { name: `Back to ${T.label}` }));
    expect(nav.back).toHaveBeenCalledTimes(1);
  });

  it("the breadcrumb's second-from-top crumb uses history once on a pushed visit", async () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    go(view, P.href);
    const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
    fireEvent.click(crumbs.querySelector("a") as HTMLElement);
    expect(nav.back).toHaveBeenCalledTimes(1);
  });

  it("a return to a page already in the trail is not aligned: Back to Trades navigates, not history", async () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    go(view, P.href);
    go(view, S.href);
    go(view, P.href); // the put again: the browser holds T, P, S, P; the trail holds T, P
    expect(aligned()).toBe("null");
    const link = await screen.findByRole("link", { name: `Back to ${T.label}` });
    expect(link).toHaveAttribute("href", T.href);
    fireEvent.click(link);
    expect(nav.back).not.toHaveBeenCalled();
    fireEvent.click((await screen.findByRole("navigation", { name: "Breadcrumb" })).querySelector("a") as HTMLElement);
    expect(nav.back).not.toHaveBeenCalled();
  });

  it("a history entry added on the page after the visit (a hash link) stops history being used", async () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    go(view, P.href);
    historyLength += 1;
    fireEvent.click(await screen.findByRole("link", { name: `Back to ${T.label}` }));
    expect(nav.back).not.toHaveBeenCalled();
  });

  it("a hash push between two visits breaks the alignment of the next one", () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    go(view, P.href);
    go(view, S.href, 2); // a hash push on the put, then the visit
    expect(aligned()).toBe("null");
  });

  it("a popstate between two visits gives no alignment", () => {
    const view = render(<Tree />);
    go(view, T.href, 0);
    go(view, P.href);
    expect(aligned()).not.toBe("null");
    act(() => {
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    go(view, S.href);
    expect(aligned()).toBe("null");
    go(view, "/news/BAC"); // the popstate was consumed by one visit: the next push aligns again
    expect(aligned()).toBe(String(historyLength));
  });

  it("the first visit in a document never aligns, even with two stored entries", async () => {
    sessionStorage.setItem(TRAIL_KEY, JSON.stringify([T, P]));
    nav.pathname = S.href;
    render(<Tree />);
    const link = await screen.findByRole("link", { name: `Back to ${P.label}` });
    expect(aligned()).toBe("null");
    fireEvent.click(link);
    expect(nav.back).not.toHaveBeenCalled();
  });
});

describe("a fresh load ignores the stored trail (I1)", () => {
  const navType = (type: string) =>
    vi.spyOn(performance, "getEntriesByType").mockReturnValue([{ type }] as unknown as PerformanceEntryList);

  it("a navigate load starts from an empty trail: the section parent, never a stale page", async () => {
    sessionStorage.setItem(TRAIL_KEY, JSON.stringify([{ href: "/", label: "Home" }, S]));
    navType("navigate");
    nav.pathname = "/news/BAC";
    render(<Tree />);
    expect(await screen.findByRole("link", { name: "Back to News" })).toHaveAttribute("href", "/news");
    expect(screen.queryByRole("link", { name: "Back to BAC" })).toBeNull();
  });

  it("a reload keeps the stored trail", async () => {
    sessionStorage.setItem(TRAIL_KEY, JSON.stringify([{ href: "/", label: "Home" }, S]));
    navType("reload");
    nav.pathname = "/news/BAC";
    render(<Tree />);
    expect(await screen.findByRole("link", { name: "Back to BAC" })).toBeInTheDocument();
  });

  it("a history return keeps the stored trail", async () => {
    sessionStorage.setItem(TRAIL_KEY, JSON.stringify([{ href: "/", label: "Home" }, S]));
    navType("back_forward");
    nav.pathname = "/news/BAC";
    render(<Tree />);
    expect(await screen.findByRole("link", { name: "Back to BAC" })).toBeInTheDocument();
  });
});
