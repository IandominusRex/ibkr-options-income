import { describe, expect, it } from "vitest";
import pkg from "./package.json";

// The console must never listen on the network (audit 2026-12-15, finding A12-F01):
// its proxy adds the owner's API token to whatever request reaches it, so the only
// safe place to listen is this computer. The route's Host and Origin checks are the
// second lock; this is the first.
describe("the console's server scripts", () => {
  it.each(["dev", "start"])("%s binds to 127.0.0.1 only", (name) => {
    const script = (pkg.scripts as Record<string, string>)[name];
    expect(script).toMatch(/(^|\s)-H 127\.0\.0\.1(\s|$)/);
  });

  it("names no script that listens on every interface", () => {
    for (const script of Object.values(pkg.scripts as Record<string, string>)) {
      expect(script).not.toMatch(/0\.0\.0\.0|--hostname\s+::/);
    }
  });
});
