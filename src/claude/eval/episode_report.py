"""The human-read decision-episode report (Mastermind B1 Task 21; spec §11.1-11.7).

One report per lever: ``cut`` reads the ``entry`` episodes and ``exits`` the ``roll`` episodes;
since Mastermind B2, ``plan_cap`` reads the ``plan`` episodes, ``ease`` the ``blocked`` ones and
``repair`` the ``repair`` ones. It is the evidence a rung's sign-off references (Task 23 stores its
path and SHA-256), so every number comes from ``episode_stats`` (the pre-registered statistics)
over the resolved rows ``episodes.load_all`` returns, and the bars are the pre-registered ones
(``docs/runs/run-2/preregistration-mastermind-b1.md`` for ``cut`` and ``exits``, ``-b2.md`` for
the rest): at least 100 scored episodes, a bootstrap lower bound above 0 against every control,
the same sign under the expiry valuation, one window, and regime coverage (a down leg and an
up-or-calm leg of at least 10 sessions each, from the 50/50 SPY and QQQ benchmark's trailing
20-session return: at or above +3% up, at or below -3% down, else calm; the classification of a
session reads the 20 sessions before it, as ``scoreboard.legs_excess`` does).

``plan_cap`` adds three bars (R-D6): at least 60 sessions of record, the plan input binding where
the review did not or the holdout showing the reviewer ignoring the plan
(``reviewer_ignores_the_plan``), and the claim audit's four consecutive passing weeks.

``ease`` and ``repair`` are records only (D9; P10: a proposal stays tap-only): they have no bar and
never read met. Their episodes carry no risk-unit-days, so the lever metric reads n/a and the
report gives each policy's summed dollars and the count of each pick instead.

A record that does not meet the bars is still a report: it says ``bars_met: false`` and which
bar failed. Nothing here reaches a gate, a weight or a size, and nothing is promoted by running
it. The only files written are the JSON and the text beside it (``write_report``).
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from src.claude.eval import episode_stats as stats
from src.claude.eval.episodes import (
    PREREG_B2,
    PREREG_VERSION,
    Loaded,
    PlanLot,
    first_brief_day,
    load_all,
    plan_lots,
)
from src.common.benchmark_view import adjusted_closes
from src.reporting.scoreboard import benchmark_returns
from src.storage.claim_audits import consecutive_passes
from src.storage.stabilisation import mandate_days

Lever = Literal["cut", "exits", "plan_cap", "ease", "repair"]
KINDS: dict[str, str] = {
    "cut": "entry",
    "exits": "roll",
    "plan_cap": "plan",
    "ease": "blocked",
    "repair": "repair",
}
PREREG_BY_LEVER: dict[str, str] = {
    "cut": PREREG_VERSION,
    "exits": PREREG_VERSION,
    "plan_cap": PREREG_B2,
    "ease": PREREG_B2,
    "repair": PREREG_B2,
}
# The records no bar can grant, and why (pre-registration b2-v1, section 2).
GRANTS: dict[str, str] = {"ease": "never (D9)", "repair": "tap-only (P10)"}
MIN_PLAN_SESSIONS = 60
HOLDOUT_MIN_LOTS = 20  # in each arm
HOLDOUT_MARGIN_PTS = 10
AUDIT_WEEKS = 4
MIN_SCORED = 100
MIN_LEG_SESSIONS = 10
LEG_WINDOW = 20
LEG_BAND_PCT = 3.0
_LOOKBACK_DAYS = 60  # calendar days of benchmark history before `since` for the first 20 sessions
_POLICIES: tuple[str, ...] = ("claude", *stats.CONTROLS)
_MANDATE_STATES = ("in", "breach", "unmeasured")


def _sign(x: float | None) -> int | None:
    return None if x is None else (x > 0) - (x < 0)


def _diff(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def _window(loaded: Sequence[Loaded]) -> dict[str, Any] | str | None:
    """The window of the scored episodes (the ones Claude's version produced a pick for): its
    stamp when they share one, ``"mixed"`` when they span more than one, None when none scored."""
    keys = {
        json.dumps(item.window, sort_keys=True)
        for item in loaded
        if item.episode.claude is not None
    }
    if not keys:
        return None
    if len(keys) > 1:
        return "mixed"
    window: dict[str, Any] = json.loads(next(iter(keys)))
    return window


def _trailing_pct(returns: Sequence[float]) -> float:
    value = 1.0
    for r in returns:
        value *= 1.0 + r
    return (value - 1.0) * 100.0


def _legs(since: date, until: date) -> dict[str, int | None]:
    """The longest run of consecutive ``down`` sessions and of ``up`` or ``calm`` sessions in
    ``[since, until]`` by the benchmark's trailing return; both None when the benchmark cannot be
    read (an unreadable series is never a pass)."""
    closes = adjusted_closes(["SPY", "QQQ"], since - timedelta(days=_LOOKBACK_DAYS), until)
    days = sorted(set(closes.get("SPY", {})) & set(closes.get("QQQ", {})))
    rets = benchmark_returns(closes, days)
    if len(rets) <= LEG_WINDOW:
        return {"down": None, "up_or_calm": None}
    best = {"down": 0, "other": 0}
    run_kind, run = "", 0
    for i in range(LEG_WINDOW, len(rets)):
        day = rets[i][0]
        if not since <= day <= until:
            continue
        trailing = _trailing_pct([r for _, r in rets[i - LEG_WINDOW : i]])
        kind = "down" if trailing <= -LEG_BAND_PCT else "other"
        run = run + 1 if kind == run_kind else 1
        run_kind = kind
        best[kind] = max(best[kind], run)
    return {"down": best["down"], "up_or_calm": best["other"]}


def _mandate(since: date, until: date) -> dict[str, int]:
    counts = Counter(state for day, state in mandate_days(since) if day <= until)
    return {state: counts.get(state, 0) for state in _MANDATE_STATES}


def reviewer_ignores_the_plan(shown_cut: int, shown: int, held_cut: int, held: int) -> bool:
    """The holdout route of the ``plan_cap`` binding bar (spec §5.1 R1, D1; provisional until the
    operator rules on it): of the lots the plan restricted, the share the review cut when it was
    shown the plan is fewer than ``HOLDOUT_MARGIN_PTS`` percentage points above the share when
    the plan was held out, with at least ``HOLDOUT_MIN_LOTS`` lots in each arm. Whole numbers
    only, so exactly the margin is not under it."""
    if min(shown, held) < HOLDOUT_MIN_LOTS:
        return False
    return (shown_cut * held - held_cut * shown) * 100 < HOLDOUT_MARGIN_PTS * shown * held


def _availability(lots: Sequence[PlanLot]) -> dict[str, Any]:
    """The availability counts (§10.1): where the plan's cap would have taken contracts the
    review had not."""
    binding = [x for x in lots if x.with_plan < x.review_cut]
    states = Counter(x.plan_state for x in lots)
    return {
        "queue_rows": len(lots),
        "by_plan_state": {state: states.get(state, 0) for state in ("plan", "none")},
        "paused": sum(x.why == "paused" for x in lots),
        "would_bind": len(binding),
        "would_bind_with_no_cli_review": sum(x.review_backend != "cli" for x in binding),
        "binds_where_review_did_not": sum(
            x.review_backend is None or x.review_cut == x.deterministic for x in binding
        ),
    }


def _holdout(lots: Sequence[PlanLot]) -> dict[str, Any]:
    """Both arms of the holdout over the lots the plan restricted whose Claude review recorded
    whether it was shown the plan: the lots, how many the review cut and that share."""
    restricted = [
        x
        for x in lots
        if x.review_backend == "cli" and x.plan_room is not None and x.plan_room < x.deterministic
    ]
    arms: dict[str, dict[str, Any]] = {}
    for name, shown in (("shown", True), ("held_out", False)):
        arm = [x for x in restricted if x.plan_shown is shown]
        cut = sum(x.review_cut < x.deterministic for x in arm)
        arms[name] = {
            "lots": len(arm),
            "review_cut": cut,
            "share": cut / len(arm) if arm else None,
        }
    a, b = arms["shown"], arms["held_out"]
    return {
        **arms,
        "min_lots": HOLDOUT_MIN_LOTS,
        "margin_points": HOLDOUT_MARGIN_PTS,
        "ignores_the_plan": reviewer_ignores_the_plan(
            a["review_cut"], a["lots"], b["review_cut"], b["lots"]
        ),
    }


def _plan_cap_record(since: date, until: date) -> tuple[dict[str, Any], dict[str, bool]]:
    """What only the ``plan_cap`` report carries, and its own three bars (R-D6). A session of
    record is a day with a lot in the log, from the first session a brief was run for."""
    lots = plan_lots(since, until)
    started = first_brief_day()
    sessions = len({x.day for x in lots if started is not None and x.day >= started})
    availability = _availability(lots)
    holdout = _holdout(lots)
    passes = consecutive_passes()
    extra = {
        "sessions": sessions,
        "availability": availability,
        "holdout": holdout,
        "claim_audit_passes": passes,
    }
    bars = {
        "sessions_ge_60": sessions >= MIN_PLAN_SESSIONS,
        "binds_where_review_did_not_or_holdout": (
            availability["binds_where_review_did_not"] > 0 or holdout["ignores_the_plan"]
        ),
        "claim_audit_4_weeks": passes >= AUDIT_WEEKS,
    }
    return extra, bars


def _described(eps: Sequence[stats.Episode]) -> dict[str, Any]:
    """Each policy's summed dollars under both valuations, and the count of Claude's picks: a
    description for the records with no bar."""
    return {
        "dollars": {
            p: {v: stats.total(eps, p, v) for v in ("rules", "expiry")}  # type: ignore[arg-type]
            for p in _POLICIES
        },
        "picks": dict(sorted(Counter(e.claude for e in eps if e.claude is not None).items())),
    }


def build_report(
    lever: Lever, since: date, until: date, *, resamples: int = stats.RESAMPLES
) -> dict[str, Any]:
    """The report for *lever* over ET days *since* to *until*, as plain JSON-able data.

    ``metric`` is ``{policy: {rules, expiry}}`` in basis points per risk-unit-day (D11), ``edges``
    Claude's edge over each control under the primary valuation (``point``, and the bootstrap's
    5th-percentile ``lower``) with the sign of the same edge under the expiry valuation, ``legs``
    the longest down and up-or-calm runs in sessions, ``bars`` the pre-registered bars and
    ``bars_met`` true only when every one is. ``plan_cap`` also carries ``sessions``,
    ``availability``, ``holdout`` and ``claim_audit_passes``; ``ease`` and ``repair`` carry
    ``grant``, ``dollars`` and ``picks``, no bar, and ``bars_met`` false.
    """
    loaded = load_all(KINDS[lever], since, until)
    eps = [item.episode for item in loaded]
    scored = [e for e in eps if e.claude is not None]
    missing = Counter(
        item.missing_cause or "unknown" for item in loaded if item.episode.claude is None
    )
    metric = {
        p: {v: stats.metric(eps, p, v) for v in ("rules", "expiry")}  # type: ignore[arg-type]
        for p in _POLICIES
    }
    edges: dict[str, dict[str, Any]] = {}
    for control in stats.CONTROLS:
        edges[control] = {
            "point": _diff(metric["claude"]["rules"], metric[control]["rules"]),
            "lower": stats.lower_bound(stats.edges(eps, control, "rules", resamples=resamples)),
            "expiry_sign": _sign(_diff(metric["claude"]["expiry"], metric[control]["expiry"])),
        }
    legs = _legs(since, until)
    window = _window(loaded)
    bars: dict[str, bool] = {
        "episodes_ge_100": len(scored) >= MIN_SCORED,
        **{
            f"lower_gt_0_vs_{c}": edges[c]["lower"] is not None and edges[c]["lower"] > 0
            for c in stats.CONTROLS
        },
        "expiry_sign_agrees": all(
            edges[c]["expiry_sign"] is not None
            and edges[c]["expiry_sign"] == _sign(edges[c]["point"])
            and edges[c]["expiry_sign"] != 0
            for c in stats.CONTROLS
        ),
        "down_leg_ge_10": (legs["down"] or 0) >= MIN_LEG_SESSIONS,
        "up_or_calm_leg_ge_10": (legs["up_or_calm"] or 0) >= MIN_LEG_SESSIONS,
        "one_window": isinstance(window, dict),
    }
    extra: dict[str, Any] = {}
    if lever == "plan_cap":
        extra, own = _plan_cap_record(since, until)
        bars.update(own)
    elif lever in GRANTS:
        extra = {"grant": GRANTS[lever], **_described(eps)}
        bars = {}  # descriptive only, never a bar
    return {
        "lever": lever,
        "prereg_version": PREREG_BY_LEVER[lever],
        "window": window,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "episodes": len(eps),
        "scored": len(scored),
        "clusters": stats.clusters(eps),
        "missing_by_cause": dict(sorted(missing.items())),
        "metric": metric,
        "edges": edges,
        "legs": legs,
        "posterior_negative": stats.posterior_negative(eps, resamples=resamples),
        "mandate": _mandate(since, until),
        "bars": bars,
        "bars_met": bool(bars) and all(bars.values()),
        **extra,
    }


def _fmt(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x:+.{digits}f}"


def _arm(arm: Mapping[str, Any]) -> str:
    share = "n/a" if arm["share"] is None else f"{arm['share']:.0%}"
    return f"{arm['review_cut']} of {arm['lots']} ({share})"


def _plan_cap_lines(report: Mapping[str, Any]) -> list[str]:
    a, h = report["availability"], report["holdout"]
    states = ", ".join(f"{k} {v}" for k, v in a["by_plan_state"].items())
    return [
        "",
        f"sessions of record: {report['sessions']}",
        f"availability: {a['queue_rows']} lot(s) considered ({states}; paused {a['paused']}); "
        f"the plan would bind on {a['would_bind']} lot(s), {a['would_bind_with_no_cli_review']} "
        f"of them with no CLI review; on {a['binds_where_review_did_not']} where the review "
        "did not",
        "holdout, lots the plan restricted: the review cut the lot with the plan shown "
        f"{_arm(h['shown'])}, with the plan held out {_arm(h['held_out'])}",
        f"the reviewer reads as ignoring the plan (fewer than {h['margin_points']} points more "
        f"cuts when shown, at least {h['min_lots']} lots in each arm): "
        f"{'yes' if h['ignores_the_plan'] else 'no'}",
        f"claim audit: {report['claim_audit_passes']} consecutive passing week(s)",
    ]


def _dollar_lines(report: Mapping[str, Any]) -> list[str]:
    picks = ", ".join(f"{k} {v}" for k, v in report["picks"].items()) or "none"
    lines = ["", "dollars by policy (rules / expiry), descriptive only:"]
    for policy, d in report["dollars"].items():
        lines.append(f"  {policy:<9}{_fmt(d['rules'], 0):>10} /{_fmt(d['expiry'], 0):>10}")
    return [*lines, f"Claude's picks: {picks}"]


def render_text(report: Mapping[str, Any]) -> str:
    """The report as plain text for a human (and the file a sign-off hashes)."""
    w = report["window"]
    window = (
        "none scored yet"
        if w is None
        else "MIXED (the scored episodes span more than one window)"
        if w == "mixed"
        else ", ".join(f"{k} {v}" for k, v in w.items())
    )
    lines = [
        f"Decision-episode report: lever {report['lever']}, {report['since']} to {report['until']}",
        f"pre-registration {report['prereg_version']}",
        *([f"grant: {report['grant']}: a record only, with no bar"] if "grant" in report else []),
        f"window: {window}",
        f"episodes {report['episodes']}, scored {report['scored']}, clusters {report['clusters']}",
        "missing by cause: "
        + (", ".join(f"{k} {v}" for k, v in report["missing_by_cause"].items()) or "none"),
        "",
        "metric, basis points per risk-unit-day (rules / expiry):",
    ]
    for policy, m in report["metric"].items():
        lines.append(f"  {policy:<9}{_fmt(m['rules']):>10} /{_fmt(m['expiry']):>10}")
    lines += [
        "",
        "Claude's edge over each control, rules valuation (point, 5th-percentile lower bound):",
    ]
    for control, e in report["edges"].items():
        sign = {1: "+", -1: "-", 0: "0", None: "n/a"}[e["expiry_sign"]]
        lines.append(
            f"  {control:<9}{_fmt(e['point']):>10}{_fmt(e['lower']):>10}   expiry sign {sign}"
        )
    legs = report["legs"]
    posterior = report["posterior_negative"]
    lines += [
        "",
        f"market legs (sessions): down {legs['down']}, up or calm {legs['up_or_calm']}",
        "posterior P(Claude's mean effect < 0): "
        + ("n/a" if posterior is None else f"{posterior:.3f}"),
        "mandate days: " + ", ".join(f"{k} {v}" for k, v in report["mandate"].items()),
        *(_plan_cap_lines(report) if "availability" in report else []),
        *(_dollar_lines(report) if "dollars" in report else []),
        "",
        "bars:" if report["bars"] else "bars: none",
    ]
    lines += [f"  [{'x' if ok else ' '}] {name}" for name, ok in report["bars"].items()]
    lines.append(f"bars_met: {str(report['bars_met']).lower()}")
    return "\n".join(lines) + "\n"


def write_report(
    report: Mapping[str, Any], out_dir: Path = Path("data/episode_reports")
) -> tuple[Path, Path]:
    """Write the JSON and the text of *report* under *out_dir* (the only files this module
    writes), named by lever and period; returns ``(json path, text path)``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"episode-report_{report['lever']}_{report['since']}_{report['until']}"
    json_path, text_path = out_dir / f"{stem}.json", out_dir / f"{stem}.txt"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    text_path.write_text(render_text(report), encoding="utf-8")
    return json_path, text_path
