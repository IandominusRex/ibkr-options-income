import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn(), params: new URLSearchParams() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: nav.replace, push: nav.push }),
  useSearchParams: () => nav.params,
  usePathname: () => "/research",
}));

import { SYMBOL, useUrlState } from "./useUrlState";

const LISTS = ["deep_value", "quality_growth"] as const;

beforeEach(() => {
  nav.replace.mockReset();
  nav.push.mockReset();
  nav.params = new URLSearchParams();
});

describe("useUrlState", () => {
  it("is seeded from the address", () => {
    nav.params = new URLSearchParams("list=quality_growth");
    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("quality_growth");
  });

  it("reads a value off the list, or none, as the fallback", () => {
    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("deep_value");
    nav.params = new URLSearchParams("list=everything");
    expect(renderHook(() => useUrlState("list", LISTS, "deep_value")).result.current[0]).toBe("deep_value");
  });

  it("reads a symbol upper-cased, and refuses one that is not plausible", () => {
    nav.params = new URLSearchParams("symbol=brk.b");
    expect(renderHook(() => useUrlState("symbol", SYMBOL, "")).result.current[0]).toBe("BRK.B");
    for (const bad of ["<script>", "TOOLONGSYMBOL", "A B", "%"]) {
      nav.params = new URLSearchParams({ symbol: bad });
      expect(renderHook(() => useUrlState("symbol", SYMBOL, "")).result.current[0]).toBe("");
    }
  });

  it("writes with replace, keeping the other parameters, never push", () => {
    nav.params = new URLSearchParams("view=campaigns");
    const { result } = renderHook(() => useUrlState("list", LISTS, "deep_value"));
    act(() => result.current[1]("quality_growth"));
    expect(nav.replace).toHaveBeenCalledWith("/research?view=campaigns&list=quality_growth", { scroll: false });
    expect(nav.push).not.toHaveBeenCalled();
  });

  it("setting the fallback or nothing removes the parameter", () => {
    nav.params = new URLSearchParams("list=quality_growth");
    const { result } = renderHook(() => useUrlState("list", LISTS, "deep_value"));
    act(() => result.current[1]("deep_value"));
    expect(nav.replace).toHaveBeenCalledWith("/research", { scroll: false });
    nav.params = new URLSearchParams("symbol=BAC&view=campaigns");
    const sym = renderHook(() => useUrlState("symbol", SYMBOL, ""));
    act(() => sym.result.current[1](""));
    expect(nav.replace).toHaveBeenLastCalledWith("/research?view=campaigns", { scroll: false });
  });
});
