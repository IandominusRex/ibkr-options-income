// The console's one network rule (audit 2026-12-15, finding A12-F01): the proxy at
// app/api/[...path]/route.ts adds the owner's API token to whatever reaches it, so a
// request that did not come from this computer's own page must stop before the token
// is read. `next dev` and `next start` are also bound to 127.0.0.1 in package.json;
// this is the second lock, for a server started some other way or reached through a
// forwarded name.
//
// Names are compared without the port. CONSOLE_ALLOWED_HOSTS (comma-separated names,
// for example a Tailscale name the operator serves the console under) is the only way
// to widen the rule.

export type Refusal = { status: number; detail: string };

const LOOPBACK = ["localhost", "127.0.0.1", "[::1]"];

/** The lower-cased name of a Host value or an origin's host, port removed; `[::1]` keeps its brackets. */
function nameOf(hostLike: string): string | null {
  const text = hostLike.trim().toLowerCase();
  if (text.startsWith("[")) {
    const end = text.indexOf("]");
    return end === -1 ? null : text.slice(0, end + 1);
  }
  const name = text.split(":")[0];
  return name === "" ? null : name;
}

function allowedNames(): Set<string> {
  const names = new Set(LOOPBACK);
  for (const entry of (process.env.CONSOLE_ALLOWED_HOSTS ?? "").split(",")) {
    const name = nameOf(entry);
    if (name) names.add(name);
  }
  return names;
}

function hostIsOurs(hostLike: string, allowed: Set<string>): boolean {
  const name = nameOf(hostLike);
  return name !== null && allowed.has(name);
}

/** Why this request must not reach the API, or null when it may. Reads nothing from the body. */
export function refusal(req: Request, method: string): Refusal | null {
  const allowed = allowedNames();

  const host = req.headers.get("host") ?? new URL(req.url).host;
  if (!hostIsOurs(host, allowed)) {
    return { status: 403, detail: "This console only answers on the computer it runs on." };
  }

  if (method === "POST" || method === "DELETE") {
    const notOurPage = {
      status: 403,
      detail: "This request did not come from the console's own page.",
    };

    const origin = req.headers.get("origin");
    if (origin !== null) {
      let originHost: string;
      try {
        originHost = new URL(origin).host;
      } catch {
        return notOurPage; // "null" (a sandboxed frame or a file page) and anything unparsable
      }
      if (!hostIsOurs(originHost, allowed)) return notOurPage;
    }

    const site = req.headers.get("sec-fetch-site");
    if (site !== null && site !== "same-origin" && site !== "none") return notOurPage;
  }

  if (method === "POST") {
    const type = (req.headers.get("content-type") ?? "").toLowerCase();
    if (!type.startsWith("application/json")) {
      return { status: 415, detail: "A write must be sent as JSON." };
    }
  }

  return null;
}
