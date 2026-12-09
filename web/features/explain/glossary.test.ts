import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { GLOSSARY, glossaryEntry, glossaryHref } from "./glossary";

const WEB = resolve(__dirname, "../..");
const BANNED = /\b(seamless|robust|unlock|elevate)/i;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

describe("the glossary's own rules (spec 2026-12-09 section 8.3)", () => {
  it.each(GLOSSARY.map((e) => [e.slug, e] as const))("%s", (_, e) => {
    expect(e.slug).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/);
    expect(e.label.trim()).not.toBe("");
    expect(e.source.trim()).not.toBe("");
    const words = [e.label, e.aka ?? "", e.short, e.long ?? ""].join(" ");
    expect(words).not.toMatch(/\u2014/);
    expect(words).not.toMatch(BANNED);
    expect(e.short.trim().split(/\s+/).length).toBeLessThanOrEqual(30);
  });

  it("slugs are unique", () => {
    const slugs = GLOSSARY.map((e) => e.slug);
    expect(new Set(slugs).size).toBe(slugs.length);
  });

  it("the stacking limit quotes no config number (same_day_fills is the operator's to change)", () => {
    const short = glossaryEntry("stacking-limit")?.short ?? "";
    expect(short).toContain("a set number sent today");
    expect(short).not.toMatch(/\b(two|three|four|five|\d+)\b/i);
  });

  it("finds an entry and its anchor", () => {
    expect(glossaryEntry("drawdown")?.label).toBe("Fall from its high");
    expect(glossaryEntry("nothing")).toBeUndefined();
    expect(glossaryHref("drawdown")).toBe("/explain#term-drawdown");
  });

  it("every Term the code uses has an entry", () => {
    const used = new Set<string>();
    for (const dir of ["app", "components", "features"]) {
      for (const file of sources(join(WEB, dir))) {
        for (const m of readFileSync(file, "utf8").matchAll(/<Term\b[^>]*?\bslug="([^"]+)"/g)) used.add(m[1]);
      }
    }
    expect([...used].filter((slug) => glossaryEntry(slug) === undefined)).toEqual([]);
  });
});
