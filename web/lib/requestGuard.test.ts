import { afterEach, describe, expect, it } from "vitest";
import { refusal } from "./requestGuard";

// The console's one network rule: it answers only on the computer it runs on.
// Host and Origin are compared by name, never by port, and a name the operator
// adds (CONSOLE_ALLOWED_HOSTS) is the only way to widen it.

function call(
  method: string,
  headers: Record<string, string>,
  url = "http://localhost:3000/api/commands",
): Request {
  return new Request(url, { method, headers, body: method === "POST" ? "{}" : undefined });
}

const JSON_HEADERS = { "Content-Type": "application/json" };

afterEach(() => {
  delete process.env.CONSOLE_ALLOWED_HOSTS;
});

describe("the Host rule", () => {
  it("answers on localhost, 127.0.0.1 and [::1], with or without a port", () => {
    for (const host of ["localhost:3000", "localhost", "127.0.0.1:3000", "127.0.0.1", "[::1]:3000", "[::1]"]) {
      expect(refusal(call("GET", { Host: host }), "GET"), host).toBeNull();
    }
  });

  it("refuses the Mac's network address (a phone on the same Wi-Fi)", () => {
    const res = refusal(call("GET", { Host: "192.168.1.20:3000" }), "GET");
    expect(res?.status).toBe(403);
  });

  it("refuses a name that points at the Mac from elsewhere (DNS rebinding)", () => {
    const res = refusal(call("GET", { Host: "rebind.example.com:3000" }), "GET");
    expect(res?.status).toBe(403);
  });

  it("compares names without regard to case", () => {
    expect(refusal(call("GET", { Host: "LocalHost:3000" }), "GET")).toBeNull();
  });

  it("falls back to the address in the request URL when no Host header is present", () => {
    expect(refusal(new Request("http://localhost:3000/api/health"), "GET")).toBeNull();
    expect(refusal(new Request("http://192.168.1.20:3000/api/health"), "GET")?.status).toBe(403);
  });

  it("lets the operator add a name, and only that name", () => {
    process.env.CONSOLE_ALLOWED_HOSTS = " mac.example.ts.net , other.example.ts.net:3000 ";
    expect(refusal(call("GET", { Host: "mac.example.ts.net" }), "GET")).toBeNull();
    expect(refusal(call("GET", { Host: "other.example.ts.net:443" }), "GET")).toBeNull();
    expect(refusal(call("GET", { Host: "192.168.1.20:3000" }), "GET")?.status).toBe(403);
  });

  it("says why in a sentence that names no address and no secret", () => {
    const res = refusal(call("GET", { Host: "192.168.1.20:3000" }), "GET");
    expect(res?.detail).toMatch(/only answers on the computer it runs on/);
    expect(res?.detail).not.toMatch(/192\.168|Bearer|token/i);
  });
});

describe("the Origin rule for a write", () => {
  it("lets the console's own page write", () => {
    const req = call("POST", { Host: "localhost:3000", Origin: "http://localhost:3000", ...JSON_HEADERS });
    expect(refusal(req, "POST")).toBeNull();
  });

  it("refuses a write sent from another site's page", () => {
    const req = call("POST", { Host: "localhost:3000", Origin: "https://evil.example", ...JSON_HEADERS });
    expect(refusal(req, "POST")?.status).toBe(403);
  });

  it("refuses an Origin of null (a sandboxed frame or a file page)", () => {
    const req = call("POST", { Host: "localhost:3000", Origin: "null", ...JSON_HEADERS });
    expect(refusal(req, "POST")?.status).toBe(403);
  });

  it("refuses a delete from another site's page", () => {
    const req = call("DELETE", { Host: "localhost:3000", Origin: "https://evil.example" });
    expect(refusal(req, "DELETE")?.status).toBe(403);
  });

  it("refuses a browser that says the request is cross-site, even with no Origin", () => {
    const req = call("POST", { Host: "localhost:3000", "Sec-Fetch-Site": "cross-site", ...JSON_HEADERS });
    expect(refusal(req, "POST")?.status).toBe(403);
  });

  it("accepts same-origin and none (a typed address) as the fetch site", () => {
    for (const site of ["same-origin", "none"]) {
      const req = call("POST", { Host: "localhost:3000", "Sec-Fetch-Site": site, ...JSON_HEADERS });
      expect(refusal(req, "POST"), site).toBeNull();
    }
  });

  it("does not ask a read for an Origin: a page's own GET sends none", () => {
    expect(refusal(call("GET", { Host: "localhost:3000" }), "GET")).toBeNull();
  });
});

describe("the content-type rule for a POST", () => {
  it("refuses a POST that is not JSON (it would skip the browser's preflight)", () => {
    const text = call("POST", { Host: "localhost:3000", "Content-Type": "text/plain" });
    expect(refusal(text, "POST")?.status).toBe(415);
  });

  it("refuses a POST with no content type", () => {
    const bare = new Request("http://localhost:3000/api/commands", { method: "POST" });
    expect(refusal(bare, "POST")?.status).toBe(415);
  });

  it("accepts JSON with a charset, in any case", () => {
    const req = call("POST", { Host: "localhost:3000", "Content-Type": "Application/JSON; charset=utf-8" });
    expect(refusal(req, "POST")).toBeNull();
  });

  it("does not ask a DELETE for a content type", () => {
    expect(refusal(call("DELETE", { Host: "localhost:3000" }), "DELETE")).toBeNull();
  });
});
