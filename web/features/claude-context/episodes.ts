type Raw = Record<string, unknown>;

/** What a stored episode report holds, read defensively: the report is a JSON file the page does
 *  not control, so any field that is missing or the wrong type reads as unknown (null), never 0. */
export type EpisodeReport = {
  since: string | null;
  until: string | null;
  episodes: number | null;
  scored: number | null;
  clusters: number | null;
  /** The measurement window: its stamp, "mixed", or null when nothing was scored. */
  window: Record<string, string> | "mixed" | null;
  missing: { cause: string; count: number }[];
  metric: { policy: string; rules: number | null; expiry: number | null }[];
  edges: { control: string; point: number | null; lower: number | null; expirySign: number | null }[];
  legs: { down: number | null; upOrCalm: number | null };
  bars: { name: string; met: boolean }[];
  barsMet: boolean | null;
};

const POLICY_ORDER = ["claude", "baseline", "placebo", "dumb", "skip"];

const isObj = (x: unknown): x is Raw => typeof x === "object" && x !== null && !Array.isArray(x);
const num = (x: unknown): number | null => (typeof x === "number" && Number.isFinite(x) ? x : null);
const str = (x: unknown): string | null => (typeof x === "string" && x ? x : null);

function windowOf(x: unknown): EpisodeReport["window"] {
  if (x === "mixed") return "mixed";
  if (!isObj(x)) return null;
  return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, String(v)]));
}

/** The report for one lever, or null when the lever has none (or it is not an object). */
export function readReport(r: unknown): EpisodeReport | null {
  if (!isObj(r)) return null;
  const metric = isObj(r.metric) ? r.metric : {};
  const edges = isObj(r.edges) ? r.edges : {};
  const legs = isObj(r.legs) ? r.legs : {};
  const bars = isObj(r.bars) ? r.bars : {};
  const missing = isObj(r.missing_by_cause) ? r.missing_by_cause : {};
  const policies = Object.keys(metric).sort(
    (a, b) => (POLICY_ORDER.indexOf(a) + 1 || 99) - (POLICY_ORDER.indexOf(b) + 1 || 99),
  );
  return {
    since: str(r.since),
    until: str(r.until),
    episodes: num(r.episodes),
    scored: num(r.scored),
    clusters: num(r.clusters),
    window: windowOf(r.window),
    missing: Object.entries(missing).flatMap(([cause, n]) => (num(n) === null ? [] : [{ cause, count: n as number }])),
    metric: policies.map((policy) => {
      const m = isObj(metric[policy]) ? (metric[policy] as Raw) : {};
      return { policy, rules: num(m.rules), expiry: num(m.expiry) };
    }),
    edges: Object.entries(edges).map(([control, e]) => {
      const v = isObj(e) ? e : {};
      return { control, point: num(v.point), lower: num(v.lower), expirySign: num(v.expiry_sign) };
    }),
    legs: { down: num(legs.down), upOrCalm: num(legs.up_or_calm) },
    bars: Object.entries(bars).map(([name, met]) => ({ name, met: met === true })),
    barsMet: typeof r.bars_met === "boolean" ? r.bars_met : null,
  };
}

const BAR_LABEL: Record<string, string> = {
  episodes_ge_100: "At least 100 scored episodes",
  expiry_sign_agrees: "The expiry valuation agrees in sign with every control",
  down_leg_ge_10: "At least 10 sessions in a down leg",
  up_or_calm_leg_ge_10: "At least 10 sessions in an up or calm leg",
  one_window: "One measurement window",
  // The plan's cap (pre-registration b2-v1, section 9).
  sessions_ge_60: "At least 60 sessions of record",
  binds_where_review_did_not: "The plan bound on at least 10 puts over at least 5 days where the review did not",
  claim_audit_4_recent_weeks: "Four passing weeks of the claim audit in a row, the newest ending within 21 days",
};

/** A bar's name in words ("lower_gt_0_vs_placebo" reads "Lower bound above 0 against placebo"). */
export function barLabel(name: string): string {
  if (BAR_LABEL[name]) return BAR_LABEL[name];
  const m = /^lower_gt_0_vs_(.+)$/.exec(name);
  return m ? `Lower bound above 0 against ${m[1]}` : name;
}
