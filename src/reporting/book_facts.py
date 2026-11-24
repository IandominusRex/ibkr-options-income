"""Book truth for Claude (Mastermind spec §8.1; Mastermind B1 Tasks 6-7).

Pure core: plain inputs in, ``Fact`` lines out. Every money figure is computed here, once, so the
prompt, the web page and the audit packet show the same numbers. ``prob_otm`` is N(d2), labelled
as such (delta is not P(assignment)); the IV behind it is the short's own, implied from its mid at
the mark's spot, else the stored IV, and the line names which. Read-only reporting tier: imports
nothing from the reasoning layer; the loader (Task 7) reads the trading DB and writes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING

from src.analytics.black_scholes import implied_vol, prob_otm_d2
from src.common.fact_types import Fact
from src.common.schemas import AccountSnapshot, PositionSnapshot

if TYPE_CHECKING:  # a type only: the pure core loads no storage module
    from src.storage.envelope_switches import ProtectionStatus

MULT = 100


@dataclass(frozen=True, slots=True)
class ShortMark:
    """The monitor's latest live read of one short (``roll_answers`` kind ``mark``)."""

    at: datetime
    spot: float | None
    mid: float | None
    delta: float | None


@dataclass(frozen=True, slots=True)
class PolicyAnswer:
    """The roll policy's latest answer for one short (``roll_answers`` kind ``decision``, or a
    mark's ``no_trigger`` / ``standing:<action>`` reason)."""

    at: datetime
    action: str  # "none" | "roll" | "assign" | "close" | "hold" | "let_called_away" | "defer"
    reason: str
    source: str  # "policy" | "dry_run" | "mark"


def _money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


def _label(p: PositionSnapshot) -> str:
    und = (p.underlying or p.symbol).upper()
    right = p.right.value if p.right else "?"
    exp = p.expiry.strftime("%b %d") if p.expiry else "?"
    return f"{und} {exp} {p.strike:g}{right}"


def position_facts(
    p: PositionSnapshot,
    *,
    today: date,
    mark: ShortMark | None,
    close: float | None,
    stored_iv: float | None,
    atr: float | None,
    answer: PolicyAnswer | None,
) -> list[Fact]:
    """The §8.1 per-position lines for one short option. ``n/a`` is written for anything
    unknown; nothing unknown is ever shown as zero."""
    assert p.sec_type == "OPT" and p.strike is not None and p.expiry is not None and p.right
    key = f"pos.{p.con_id or p.symbol}"
    label = _label(p)
    qty = abs(p.position)
    right = p.right.value
    spot = mark.spot if mark and mark.spot else close
    spot_src = "live" if mark and mark.spot else "close"
    mid = mark.mid if mark and mark.mid else p.market_price
    dte = (p.expiry - today).days
    out: list[Fact] = []

    credit = abs(p.avg_cost) * qty  # IBKR's option avg_cost is per contract
    if p.unrealized_pnl is not None and credit > 0:
        pct = p.unrealized_pnl / credit * 100
        out.append(
            Fact(
                f"{key}.pnl",
                f"{label} x{qty:g}: unrealised {_money(p.unrealized_pnl)} ({pct:+.0f}% of the "
                f"{_money(credit)} credit)",
                (p.unrealized_pnl, pct, credit),
            )
        )
    if spot:
        cushion = spot - p.strike if right == "P" else p.strike - spot
        pct = cushion / spot * 100
        atrs = cushion / atr if atr else None
        atr_txt = f", {atrs:+.1f} ATR" if atrs is not None else ""
        out.append(
            Fact(
                f"{key}.distance",
                f"{label}: spot ${spot:,.2f} ({spot_src}), {'OTM' if cushion >= 0 else 'ITM'} by "
                f"${abs(cushion):,.2f} ({pct:+.1f}%{atr_txt}), DTE {dte}",
                tuple(x for x in (spot, abs(cushion), pct, atrs, float(dte)) if x is not None),
            )
        )
        intrinsic = max(p.strike - spot, 0.0) if right == "P" else max(spot - p.strike, 0.0)
        if mid is not None:
            extrinsic = max(mid - intrinsic, 0.0) * MULT * qty
            out.append(
                Fact(
                    f"{key}.extrinsic",
                    f"{label}: extrinsic left {_money(extrinsic)} (mid ${mid:.2f})",
                    (extrinsic, mid),
                )
            )
        # Put: buying the shares at the strike against today's price. Call: the shares go at the
        # strike against today's price. Positive = a cost against the market.
        cost = (p.strike - spot) * MULT * qty if right == "P" else (spot - p.strike) * MULT * qty
        out.append(
            Fact(
                f"{key}.assign_cost",
                f"{label}: if assigned at today's price, {_money(cost)} "
                f"{'against' if cost >= 0 else 'in favour of'} the account",
                (abs(cost),),
            )
        )
        iv, iv_src = None, ""
        if mid is not None and dte > 0:
            iv, iv_src = implied_vol(mid, spot, p.strike, dte, right), "implied from mid"
        if iv is None and stored_iv:
            iv, iv_src = stored_iv, "stored IV"
        prob = prob_otm_d2(spot, p.strike, dte, iv, right) if iv else None
        delta = mark.delta if mark and mark.delta is not None else None
        parts = []
        if delta is not None:
            parts.append(f"delta {delta:+.2f}")
        if prob is not None:
            parts.append(f"prob_otm {prob:.2f} [N(d2), {iv_src} {iv:.0%}]")
        if parts:
            out.append(
                Fact(
                    f"{key}.odds",
                    f"{label}: " + ", ".join(parts) + " (neither is P(assignment))",
                    tuple(x for x in (delta, prob, (iv or 0) * 100) if x is not None),
                )
            )
    if answer is not None:
        out.append(
            Fact(
                f"{key}.policy",
                f"{label}: roll policy says {answer.action} ({answer.reason}; "
                f"{answer.source} {answer.at:%H:%MZ})",
            )
        )
    return out


def name_facts(
    name: str,
    positions: Sequence[PositionSnapshot],
    *,
    spot: float | None,
    basis: float | None,
) -> list[Fact]:
    """The §8.1 per-name lines: shares, wheel-adjusted basis, the shares' unrealised P&L, open
    shorts, and the exposure if every put is assigned (shares at spot plus put strikes)."""
    mine = [p for p in positions if (p.underlying or p.symbol).upper() == name]
    shares = sum(p.position for p in mine if p.sec_type == "STK")
    shorts = [p for p in mine if p.sec_type == "OPT" and p.position < 0]
    puts = sum(
        (p.strike or 0.0) * MULT * abs(p.position)
        for p in shorts
        if p.right and p.right.value == "P"
    )
    out: list[Fact] = []
    if shares:
        stock = next(p for p in mine if p.sec_type == "STK")
        pnl = stock.unrealized_pnl
        basis_txt = f", wheel-adjusted basis ${basis:,.2f}" if basis else ""
        pnl_txt = f", unrealised {_money(pnl)}" if pnl is not None else ""
        out.append(
            Fact(
                f"name.{name}.shares",
                f"{name}: {shares:,.0f} shares{basis_txt}{pnl_txt}",
                tuple(x for x in (shares, basis, pnl) if x is not None),
            )
        )
    if spot and (shares or puts):
        exposure = shares * spot + puts
        out.append(
            Fact(
                f"name.{name}.exposure",
                f"{name}: {len(shorts)} open short(s); exposure if every put is assigned "
                f"{_money(exposure)}",
                (float(len(shorts)), exposure),
            )
        )
    return out


def committed_collateral(positions: Sequence[PositionSnapshot]) -> float:
    """Every short put's strike x 100 x contracts (the collateral the puts commit)."""
    return sum(
        (p.strike or 0.0) * MULT * abs(p.position)
        for p in positions
        if p.sec_type == "OPT" and p.position < 0 and p.right and p.right.value == "P"
    )


def gross_nominal(positions: Sequence[PositionSnapshot], spots: Mapping[str, float]) -> float:
    """Long stock at market plus put collateral (nominal; U_ew is the envelope's)."""
    stock = sum(
        abs(p.market_value)
        if p.market_value is not None
        else abs(p.position) * spots.get((p.underlying or p.symbol).upper(), 0.0)
        for p in positions
        if p.sec_type == "STK" and p.position > 0
    )
    return stock + committed_collateral(positions)


# --------------------------------------------------------------------------------------------
# The account lines (spec §8.1 "Account"; plan ruling R-B5)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EnvelopeRead:
    """The newest ``envelope_snapshots`` row as plain values (every scenario loss in percent of
    NLV, gross and net of long options; ``uew`` a ratio of NLV)."""

    captured_at: datetime
    s10: float
    s20: float
    g10: float
    p20: float
    t20: float
    s_smh: float
    s10_net: float
    s20_net: float
    g10_net: float
    p20_net: float
    t20_net: float
    s_smh_net: float
    uew: float
    s10_limit: float | None
    s20_limit: float | None
    uew_limit: float | None
    cash_after_itm: float | None
    nlv: float | None
    enforce: str


@dataclass(frozen=True, slots=True)
class ScoreboardRead:
    """The R6 scoreboard's headline figures (percent, except the betas)."""

    return_pct: float | None
    bench_return_pct: float | None
    excess_pct: float | None
    beta20: float | None
    beta60: float | None
    drawdown_pct: float | None
    bench_drawdown_pct: float | None
    mandate_state: str
    mandate_leg: str | None


@dataclass(frozen=True, slots=True)
class AccountInputs:
    account: AccountSnapshot
    positions: tuple[PositionSnapshot, ...]
    spots: Mapping[str, float]  # underlying -> spot used for the book (live mark, else close)
    envelope: EnvelopeRead | None  # the newest envelope_snapshots row, as plain values
    scenario_pct: Mapping[str, float | None]  # {"-5": ..., "+5": ...}: index_move_loss, stored IV
    drawdown_3s: float | None  # percent, circuit_breakers' 3-session window
    drawdown_slow: float | None  # percent, the slow window
    halted: bool
    halt_source: str
    slow_tripped: bool
    sectors: Mapping[str, str]  # underlying -> sector (universe.yaml)
    tech_linked: frozenset[str]
    sleeve_switch: str
    les_value: float | None
    hedge_line: str  # hedge_view summary, "none open" when empty
    scoreboard: ScoreboardRead | None
    protections: tuple[ProtectionStatus, ...]
    gate_open: bool
    gate_reasons: tuple[str, ...]
    manual_s10_points: float | None
    budget_points: float


def _hm(at: datetime) -> str:
    return f"{at:%H:%MZ}"


def _exposure_by_name(
    positions: Sequence[PositionSnapshot], spots: Mapping[str, float]
) -> dict[str, float]:
    """Per underlying: long shares at spot plus every short put's strike x 100 x contracts
    (what the name would cost if every put were assigned). A share line with no price is left
    out, never counted as zero."""
    out: dict[str, float] = {}
    for p in positions:
        name = (p.underlying or p.symbol).upper()
        if p.sec_type == "STK" and p.position > 0:
            spot = spots.get(name)
            value = p.position * spot if spot else p.market_value
            if value is not None:
                out[name] = out.get(name, 0.0) + abs(value)
        elif (
            p.sec_type == "OPT"
            and p.position < 0
            and p.right is not None
            and p.right.value == "P"
            and p.strike
        ):
            out[name] = out.get(name, 0.0) + p.strike * MULT * abs(p.position)
    return out


def account_facts(inp: AccountInputs) -> list[Fact]:
    """The §8.1 account lines in the R-B5 order. An input that is ``None`` (unknown) leaves its
    line out: nothing unknown is ever shown as zero. Envelope lines end ``(envelope HH:MMZ)``,
    the index +/-5% clauses ``[stored IV]``."""
    acct = inp.account
    nlv = acct.net_liquidation
    env = inp.envelope
    stamp = f" (envelope {_hm(env.captured_at)})" if env else ""
    out: list[Fact] = []

    def add(key: str, text: str, *values: float | None) -> None:
        out.append(Fact(f"account.{key}", text, tuple(v for v in values if v is not None)))

    add("nlv", f"NLV {_money(nlv)}", nlv)
    add("cash", f"cash {_money(acct.total_cash)}", acct.total_cash)
    if nlv > 0:
        cushion = acct.excess_liquidity / nlv * 100
        add(
            "cushion",
            f"margin cushion {cushion:.1f}% of NLV (excess liquidity {_money(acct.excess_liquidity)})",
            cushion,
            acct.excess_liquidity,
        )
    if env and env.cash_after_itm is not None:
        add(
            "cash_after_itm",
            f"cash after every in-the-money put is assigned {_money(env.cash_after_itm)}{stamp}",
            env.cash_after_itm,
        )
    collateral = committed_collateral(inp.positions)
    add("collateral", f"committed put collateral {_money(collateral)}", collateral)
    deployable = acct.total_cash - collateral
    add(
        "deployable",
        f"deployable cash (cash less committed collateral) {_money(deployable)}",
        deployable,
    )
    if nlv > 0:
        gross = gross_nominal(inp.positions, inp.spots) / nlv * 100
        add(
            "gross",
            f"gross exposure, nominal {gross:.1f}% of NLV (long stock at market plus put collateral)",
            gross,
        )
    if env:
        limit = f" (limit {env.uew_limit:.2f})" if env.uew_limit is not None else ""
        add(
            "uew",
            f"U_ew (exposure-weighted gross) {env.uew:.2f} x NLV{limit}{stamp}",
            env.uew,
            env.uew_limit,
        )
        for key, label, gross_v, net_v, lim in (
            ("s10", "S10 (SPY -10%)", env.s10, env.s10_net, env.s10_limit),
            ("s20", "S20 (SPY -20%)", env.s20, env.s20_net, env.s20_limit),
            ("g10", "G10 (one-day -10% gap)", env.g10, env.g10_net, None),
            ("p20", "P20 (-20% over ten sessions)", env.p20, env.p20_net, None),
            ("t20", "T20 (tech-linked names -20%)", env.t20, env.t20_net, None),
            ("s_smh", "S-SMH (semiconductors -30%)", env.s_smh, env.s_smh_net, None),
        ):
            limit_txt = f", limit {lim:.1f}%" if lim is not None else ""
            add(
                key,
                f"{label}: loss {gross_v:.1f}% of NLV gross, {net_v:.1f}% net of long options"
                f"{limit_txt}{stamp}",
                gross_v,
                net_v,
                lim,
            )
        if env.s10_limit is not None:
            room = env.s10_limit - env.s10
            where = (
                f"{room:.1f} points under L(t)" if room >= 0 else f"{-room:.1f} points over L(t)"
            )
            add(
                "headroom",
                f"headroom {where} (S10 gross {env.s10:.1f}% against a limit of "
                f"{env.s10_limit:.1f}%){stamp}",
                room,
                env.s10,
                env.s10_limit,
            )
    if inp.sleeve_switch or inp.les_value is not None:
        parts = [f"switch {inp.sleeve_switch}"] if inp.sleeve_switch else []
        if inp.les_value is not None:
            parts.append(f"LES shares {_money(inp.les_value)}")
        add("sleeve", "leveraged sleeve: " + ", ".join(parts), inp.les_value)
    dd_parts: list[str] = []
    dd_vals: list[float | None] = []
    if inp.drawdown_3s is not None:
        dd_parts.append(f"3-session {inp.drawdown_3s:.1f}%")
        dd_vals.append(inp.drawdown_3s)
    if inp.drawdown_slow is not None:
        dd_parts.append(f"slow window {inp.drawdown_slow:.1f}%")
        dd_vals.append(inp.drawdown_slow)
    breaker = f"halted by {inp.halt_source or 'unknown'}" if inp.halted else "clear"
    slow = "tripped" if inp.slow_tripped else "clear"
    add(
        "drawdown",
        "drawdown from the high: "
        + (", ".join(dd_parts) if dd_parts else "not measured")
        + f"; breaker {breaker}; slow breaker {slow}",
        *dd_vals,
    )
    exposure = _exposure_by_name(inp.positions, inp.spots)
    if nlv > 0 and exposure:
        top = sorted(exposure.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        by_sector: dict[str, float] = {}
        for name, value in exposure.items():
            sector = inp.sectors.get(name)
            if sector:
                by_sector[sector] = by_sector.get(sector, 0.0) + value
        tech = sum(v for n, v in exposure.items() if n in inp.tech_linked)
        names = ", ".join(f"{n} {v / nlv * 100:.1f}%" for n, v in top)
        sectors = ", ".join(
            f"{s} {v / nlv * 100:.1f}%"
            for s, v in sorted(by_sector.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        text = f"concentration (shares at spot plus put strikes, % of NLV): top names {names}"
        if sectors:
            text += f"; sectors {sectors}"
        text += f"; tech-linked group {tech / nlv * 100:.1f}%"
        add(
            "concentration",
            text,
            *[v / nlv * 100 for _, v in top],
            *[v / nlv * 100 for v in by_sector.values()],
            tech / nlv * 100,
        )
    clauses: list[str] = []
    scen_vals: list[float | None] = []
    down5, up5 = inp.scenario_pct.get("-5"), inp.scenario_pct.get("+5")
    if down5 is not None:
        clauses.append(f"index -5%: {down5:.1f}% [stored IV]")
        scen_vals.append(down5)
    if env:
        clauses.append(f"index -10%: {env.s10:.1f}%{stamp}")
        scen_vals.append(env.s10)
    if up5 is not None:
        clauses.append(f"index +5%: {up5:.1f}% [stored IV]")
        scen_vals.append(up5)
    if clauses:
        add(
            "scenario",
            "gross loss in an index move, % of NLV (negative = a gain): " + "; ".join(clauses),
            *scen_vals,
        )
    add("hedge", f"hedge book: {inp.hedge_line}")
    sb = inp.scoreboard
    if sb is not None:
        if sb.return_pct is not None:
            bench = (
                f" against the 50/50 SPY/QQQ {sb.bench_return_pct:+.1f}%"
                if sb.bench_return_pct is not None
                else ""
            )
            excess = f" (excess {sb.excess_pct:+.1f} points)" if sb.excess_pct is not None else ""
            out.append(
                Fact(
                    "score.return",
                    f"return since the run began {sb.return_pct:+.1f}%{bench}{excess}",
                    tuple(
                        v
                        for v in (sb.return_pct, sb.bench_return_pct, sb.excess_pct)
                        if v is not None
                    ),
                )
            )
        if sb.beta20 is not None or sb.beta60 is not None:
            b = [
                f"{label} {v:.2f}"
                for label, v in (("20-session", sb.beta20), ("60-session", sb.beta60))
                if v is not None
            ]
            out.append(
                Fact(
                    "score.beta",
                    "realised beta to the 50/50 SPY/QQQ: " + ", ".join(b),
                    tuple(v for v in (sb.beta20, sb.beta60) if v is not None),
                )
            )
        if sb.drawdown_pct is not None:
            bench_dd = (
                f" (the 50/50: {sb.bench_drawdown_pct:.1f}%)"
                if sb.bench_drawdown_pct is not None
                else ""
            )
            out.append(
                Fact(
                    "score.drawdown",
                    f"drawdown from the run's high-water mark {sb.drawdown_pct:.1f}%{bench_dd}",
                    tuple(v for v in (sb.drawdown_pct, sb.bench_drawdown_pct) if v is not None),
                )
            )
        leg = f" ({sb.mandate_leg} leg)" if sb.mandate_leg else ""
        out.append(Fact("score.mandate", f"mandate state: {sb.mandate_state}{leg}"))
    if inp.protections:
        out.append(
            Fact(
                "protections",
                "protections: " + "; ".join(f"{p.name} {p.value}" for p in inp.protections),
            )
        )
    out.append(
        Fact(
            "gate.p7",
            "P7 gate: open"
            if inp.gate_open
            else f"P7 gate: shut ({', '.join(inp.gate_reasons) or 'no reason recorded'})",
        )
    )
    if inp.manual_s10_points is not None:
        out.append(
            Fact(
                "budget.discretionary",
                f"discretionary budget: {inp.manual_s10_points:.1f} of {inp.budget_points:g} "
                "S10 points used",
                (inp.manual_s10_points, inp.budget_points),
            )
        )
    return out
