import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useSyncedSymbolText } from "./useSyncedSymbolText";

function setup(initial = "") {
  const write = vi.fn();
  const hook = renderHook(({ url }: { url: string }) => useSyncedSymbolText(url, write), { initialProps: { url: initial } });
  return { write, hook };
}

describe("useSyncedSymbolText", () => {
  it("starts from the address", () => {
    const { hook } = setup("BAC");
    expect(hook.result.current[0]).toBe("BAC");
  });

  it("follows a change the address got from outside (the palette's row)", () => {
    const { hook } = setup("");
    hook.rerender({ url: "KO" });
    expect(hook.result.current[0]).toBe("KO");
  });

  it("writes a plausible symbol upper-cased, and keeps the typed text as typed", () => {
    const { hook, write } = setup("");
    act(() => hook.result.current[1]("ko"));
    expect(write).toHaveBeenLastCalledWith("KO");
    expect(hook.result.current[0]).toBe("ko");
  });

  it("a multi-word search writes an empty address and is not clobbered by it", () => {
    const { hook, write } = setup("BAC");
    act(() => hook.result.current[1]("BAC INC"));
    expect(write).toHaveBeenLastCalledWith("");
    hook.rerender({ url: "" });
    expect(hook.result.current[0]).toBe("BAC INC");
  });

  it("an address that arrives late from the view's own earlier write does not clobber newer typing", () => {
    const { hook } = setup("");
    act(() => hook.result.current[1]("BA"));
    act(() => hook.result.current[1]("BAC"));
    hook.rerender({ url: "BA" });
    expect(hook.result.current[0]).toBe("BAC");
    hook.rerender({ url: "BAC" });
    expect(hook.result.current[0]).toBe("BAC");
  });

  it("an outside change to a value the view once wrote still follows", () => {
    const { hook } = setup("");
    act(() => hook.result.current[1]("BAC"));
    hook.rerender({ url: "BAC" });
    act(() => hook.result.current[1]("nvda put"));
    hook.rerender({ url: "" });
    hook.rerender({ url: "BAC" }); // the palette sends BAC again
    expect(hook.result.current[0]).toBe("BAC");
  });
});
