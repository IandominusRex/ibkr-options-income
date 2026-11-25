"""Book truth for Claude (Mastermind spec §8.1; Mastermind B1 Tasks 6-7).

Pure core: plain inputs in, ``Fact`` lines out. Every money figure is computed here, once, so the
prompt, the web page and the audit packet show the same numbers. ``prob_otm`` is N(d2), labelled
as such (delta is not P(assignment)); the IV behind it is the short's own, implied from its mid at
the mark's spot, else the stored IV, and the line names which. Read-only reporting tier: imports
nothing from the reasoning layer; the loader (Task 7) reads the trading DB and writes nothing.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from src.analytics import shock, shock_inputs
from src.analytics.black_scholes import implied_vol, prob_otm_d2
from src.common import books, hedge_view
from src.common.config import get_config, get_envelope_cfg, get_regime_cfg
from src.common.fact_types import BOOK_CLOSED, BOOK_RTH, BOOK_SNAPSHOT_RTH, Fact, FactBlock
from src.common.market_hours import is_rth, today_et
from src.common.schemas import AccountSnapshot, PositionSnapshot
from src.reporting.scoreboard import build_scoreboard
from src.storage import (
    campaigns,
    envelope_state,
    envelope_switches,
    roll_answers,
    share_origin,
    slow_breaker,
    stabilisation,
    system_settings,
)
from src.storage.db import session_scope
from src.storage.models import FillRow, OrderRow, RollAnswerRow
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot
from src.storage.price_history import Bar, load_bars

if TYPE_CHECKING:
    from src.storage.envelope_switches import ProtectionStatus

log = logging.getLogger(__name__)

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


# --------------------------------------------------------------------------------------------
# The loader (Mastermind B1 Task 7): reads the trading database, writes nothing
# --------------------------------------------------------------------------------------------

_ET = ZoneInfo("America/New_York")
_STOPOUT_DAYS = 5
_SOURCE = "portfolio_snapshots + envelope_snapshots + roll_answers"
_SCOREBOARD_TTL_SECONDS = 600.0
# today (ET) -> (monotonic seconds when read, the headline figures): the scoreboard walks the
# whole run's series, so a process reads it at most once per ten minutes.
_SCOREBOARD_CACHE: dict[date, tuple[float, ScoreboardRead]] = {}


def _aware(at: datetime) -> datetime:
    """A stored (naive UTC) time as an aware UTC datetime."""
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _strike(v: float) -> str:
    return f"{v:g}"


def _fallback_close_parts(candidate_id: str | None) -> tuple[str, float, str, date] | None:
    """``close:SOXL:20261016:130:P`` -> (underlying, strike, right, expiry), or None."""
    if not candidate_id or not candidate_id.startswith("close:"):
        return None
    parts = candidate_id.split(":")
    if len(parts) < 5:
        return None
    try:
        expiry = datetime.strptime(parts[2], "%Y%m%d").date()
        return parts[1].upper(), float(parts[3]), parts[4].upper(), expiry
    except ValueError:
        return None


def load_stopouts(*, days: int = _STOPOUT_DAYS, today: date | None = None) -> dict[str, list[str]]:
    """Loss-exit buy-to-close fills of the last *days* calendar days, by underlying, as lines like
    ``Oct 21: 78P Oct 23 x10 (sold $1.20, bought back $3.10)``. Read-only; never raises."""
    day = today or today_et()
    start = datetime.combine(day - timedelta(days=days), datetime.min.time(), tzinfo=_ET)
    since = start.astimezone(UTC).replace(tzinfo=None)
    out: dict[str, list[str]] = {}
    try:
        with session_scope() as s:
            fills = (
                s.query(FillRow)
                .filter(
                    FillRow.action == "BUY",
                    FillRow.close_reason == "loss_exit",
                    FillRow.filled_at >= since,
                )
                .order_by(FillRow.filled_at.desc())
                .all()
            )
            for fill in fills:
                snap = next(
                    (
                        snapshot
                        for (snapshot,) in s.query(OrderRow.snapshot).filter(
                            OrderRow.candidate_id == fill.candidate_id
                        )
                        if isinstance(snapshot, dict) and snapshot.get("underlying")
                    ),
                    None,
                )
                sold: float | None = None
                if snap is not None:
                    underlying = str(snap["underlying"]).upper()
                    strike = snap.get("strike")
                    right = snap.get("right")
                    try:
                        expiry: date | None = date.fromisoformat(str(snap.get("expiry"))[:10])
                    except ValueError:
                        expiry = None
                    sold = (
                        snap.get("premium")
                        if isinstance(snap.get("premium"), int | float)
                        else None
                    )
                else:
                    parsed = _fallback_close_parts(fill.candidate_id)
                    if parsed is None:
                        continue
                    underlying, strike, right, expiry = parsed
                when = fill.filled_at.replace(tzinfo=UTC).astimezone(_ET).date()
                contract = (
                    f"{_strike(float(strike))}{right} {expiry:%b %d}"
                    if isinstance(strike, int | float) and right and expiry
                    else "an option"
                )
                prices = f"bought back ${fill.avg_price:.2f}"
                if sold is not None:
                    prices = f"sold ${sold:.2f}, {prices}"
                out.setdefault(underlying, []).append(
                    f"{when:%b %d}: {contract} x{fill.filled_qty:g} ({prices})"
                )
    except Exception:  # noqa: BLE001 - a missing table or a locked file must not fail a review
        log.warning("book: could not read recent stop-outs", exc_info=True)
        return {}
    return out


def _atr14(bars: Sequence[Bar]) -> float | None:
    """Wilder ATR over the 14 sessions ending at the last bar (the same recursion as
    ``technicals.atr14_series``: the first true range seeds it, then one fourteenth of each
    surprise); None under 15 bars."""
    if len(bars) < 15:
        return None
    atr: float | None = None
    prev_close: float | None = None
    for b in bars:
        tr = (
            b.high - b.low
            if prev_close is None
            else max(b.high - b.low, abs(b.high - prev_close), abs(b.low - prev_close))
        )
        atr = tr if atr is None else atr + (tr - atr) / 14.0
        prev_close = b.close
    return atr


def _scoreboard_read(today: date) -> ScoreboardRead:
    cached = _SCOREBOARD_CACHE.get(today)
    if cached is not None and time.monotonic() - cached[0] < _SCOREBOARD_TTL_SECONDS:
        return cached[1]
    board = build_scoreboard(today)
    read = ScoreboardRead(
        return_pct=board.return_pct,
        bench_return_pct=board.bench_return_pct,
        excess_pct=board.excess_pct,
        beta20=board.beta20,
        beta60=board.beta60,
        drawdown_pct=board.drawdown_pct,
        bench_drawdown_pct=board.bench_drawdown_pct,
        mandate_state=board.mandate.state,
        mandate_leg=board.mandate.leg,
    )
    _SCOREBOARD_CACHE[today] = (time.monotonic(), read)
    return read


def _envelope_read() -> EnvelopeRead | None:
    """The newest ``envelope_snapshots`` row as plain values; None when there is none or it was not
    fully measured (an unmeasured scenario reads low, so it is left out, never shown as it is)."""
    snap = envelope_state.latest_snapshot()
    if snap is None or not snap.measured:
        return None
    r = snap.result
    return EnvelopeRead(
        captured_at=snap.captured_at,
        s10=r.s10,
        s20=r.s20,
        g10=r.g10,
        p20=r.p20,
        t20=r.t20,
        s_smh=r.s_smh,
        s10_net=r.s10_net,
        s20_net=r.s20_net,
        g10_net=r.g10_net,
        p20_net=r.p20_net,
        t20_net=r.t20_net,
        s_smh_net=r.s_smh_net,
        uew=r.uew,
        s10_limit=snap.s10_limit,
        s20_limit=snap.s20_limit,
        uew_limit=snap.uew_limit,
        cash_after_itm=snap.cash_after_itm,
        nlv=snap.nlv,
        enforce=snap.enforce,
    )


def _hedge_line() -> str:
    """The hedge book in one line: ``none open`` or each open hedge's instrument, kind, contracts,
    legs and expiry. Raises when the hedge database cannot be read (the caller names it)."""
    book = hedge_view.open_hedges()
    if book is None:
        raise RuntimeError("the hedge book could not be read")
    if not book:
        return "none open"
    parts: list[str] = []
    for h in book:
        legs = " / ".join(
            f"{'long' if leg.action == 'BUY' else 'short'} {leg.strike:g}{leg.right}"
            for leg in h.legs
        )
        state = ", working" if h.working else ""
        expiry = f" exp {h.expiry:%b %d}" if h.expiry else ""
        parts.append(f"{h.instrument} {h.kind} x{h.contracts:g} ({legs}){expiry}{state}")
    return "; ".join(parts)


def build_book_block(now: datetime, names: Sequence[str] | None = None) -> FactBlock:
    """The BOOK fact block at *now* (aware UTC): the account lines, then per name its shares and
    exposure, each short's position lines and the stop-outs of the last five days.

    *names* None covers every held underlying; names given cover exactly those. ``as_of`` is the
    newest ``portfolio_snapshots.captured_at``; the block is fresh for 20 minutes in RTH (the monitor's 15-minute
    snapshot plus jitter; R-D2b) and 18 hours outside it (R-B3). Every source is wrapped: one that fails leaves its input ``None`` and
    its name in the block's ``note`` (``unavailable: ...``); this function never raises."""
    unavailable: list[str] = []

    def read[T](label: str, fn: Callable[[], T], default: T) -> T:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - a source that fails is named, never raised
            log.warning("book facts: %s unavailable", label, exc_info=True)
            if label not in unavailable:
                unavailable.append(label)
            return default

    max_age = BOOK_SNAPSHOT_RTH if is_rth(now) else BOOK_CLOSED
    snap = load_latest_portfolio_snapshot()
    if snap is None or snap.account is None:
        return FactBlock(
            "BOOK", "BK", (), None, max_age, _SOURCE, note="unavailable: portfolio_snapshots"
        )
    from src.execution import circuit_breakers  # the breakers' own windows: read, never changed

    account = snap.account
    positions = tuple(snap.positions)
    today = now.astimezone(_ET).date()
    nlv = account.net_liquidation
    held = sorted(
        {(p.underlying or p.symbol).upper() for p in positions if p.sec_type in ("STK", "OPT")}
    )
    shorts = [p for p in positions if p.sec_type == "OPT" and p.position < 0]

    # The monitor's marks and the roll policy's answers, by contract
    con_ids = [p.con_id for p in shorts if p.con_id is not None]
    marks_rows: dict[int, RollAnswerRow] = read(
        "roll_answers", lambda: roll_answers.latest_marks(con_ids), {}
    )
    decision_rows: dict[int, RollAnswerRow] = read(
        "roll_answers", lambda: roll_answers.latest_decisions(con_ids), {}
    )
    live_marks: dict[int, ShortMark] = {}
    answers: dict[int, PolicyAnswer] = {}
    for cid, row in marks_rows.items():
        at = _aware(row.created_at)
        if now - at <= BOOK_RTH:  # an older mark is not live: the close stands in
            live_marks[cid] = ShortMark(at, row.spot, row.mid, row.delta)
        if row.trigger_state == "no_trigger":
            answers[cid] = PolicyAnswer(at, "none", "no_trigger", "mark")
        elif row.trigger_state and row.trigger_state.startswith("standing:"):
            answers[cid] = PolicyAnswer(at, row.trigger_state.split(":", 1)[1], "standing", "mark")
    for cid, row in decision_rows.items():
        at = _aware(row.created_at)
        newer = cid not in answers or at > answers[cid].at
        if newer and row.action:
            answers[cid] = PolicyAnswer(at, row.action, row.reason or "", row.source or "policy")
    # An answer from before the block's own freshness window says nothing about now.
    answers = {c: a for c, a in answers.items() if now - a.at <= BOOK_CLOSED}

    # Closes, ATR and the spot each name is read at (a live mark, else the newest close)
    closes: dict[str, float] = {}
    atrs: dict[str, float | None] = {}
    for name in held:
        bars = load_bars(name, limit=60)
        if bars and bars[-1].close > 0:
            closes[name] = bars[-1].close
        atrs[name] = _atr14(bars)
    spots = dict(closes)
    freshest: dict[str, datetime] = {}
    for p in shorts:
        mark = live_marks.get(p.con_id) if p.con_id is not None else None
        name = (p.underlying or p.symbol).upper()
        if mark and mark.spot and (name not in freshest or mark.at > freshest[name]):
            spots[name] = mark.spot
            freshest[name] = mark.at
    stored_iv: dict[str, float] = read("stored IV", lambda: shock_inputs.stored_ivs(held), {})

    # What the shock engine says at stored IV (the +/-5% lines) and the manual S10 use
    scenario: dict[str, float | None] = {"-5": None, "+5": None}
    manual_s10: float | None = None

    def measure() -> None:
        nonlocal manual_s10
        from src.engine import envelope  # the pure admission engine; read here for manual S10 only

        inputs = shock_inputs.build_inputs(
            list(positions),
            nlv=nlv,
            value_by_name={},
            ivs=stored_iv,
            les_by_name=books.les_by_name_for_envelope(),
            spots=spots,
        )
        for key, move in (("-5", -0.05), ("+5", 0.05)):
            loss, missing = shock.index_move_loss(inputs, move, include_long=False)
            scenario[key] = None if missing else loss
        by_origin = share_origin.shares_by_origin()
        manual = {s: o["manual"] for s, o in by_origin.items() if o.get("manual")}
        manual_s10 = envelope.manual_s10_use(inputs, manual)

    read("scenario", measure, None)
    if None in scenario.values() and "scenario" not in unavailable:
        unavailable.append("scenario")  # unmeasured (a name with no IV or beta), not shown as 0
    elif manual_s10 is None and "scenario" not in unavailable:
        unavailable.append("discretionary budget")

    def drawdown_3s() -> float | None:
        raw = circuit_breakers._drawdown_raw(nlv)
        return None if raw is None else raw[0] / raw[1] * 100.0

    def drawdown_slow() -> float | None:
        return circuit_breakers.slow_drawdown(nlv)

    shut: tuple[bool, tuple[str, ...]] = (False, ("unreadable",))  # an unreadable gate is shut
    gate_open, gate_reasons = read("p7 gate", lambda: stabilisation.gate_status(today), shut)
    les = read("LES book", books.les_exposure, None)
    envelope_read = read("envelope", _envelope_read, None)
    if envelope_read is None and "envelope" not in unavailable:
        unavailable.append("envelope")  # none stored yet, or its measurement was incomplete
    sectors_raw = get_config().universe.get("sectors") or {}
    inputs_for_account = AccountInputs(
        account=account,
        positions=positions,
        spots=spots,
        envelope=envelope_read,
        scenario_pct=scenario,
        drawdown_3s=read("drawdown", drawdown_3s, None),
        drawdown_slow=read("slow drawdown", drawdown_slow, None),
        halted=read("halt flag", system_settings.is_halted, False),
        halt_source=read("halt flag", system_settings.get_halt_source, ""),
        slow_tripped=read("slow breaker", slow_breaker.is_tripped, False),
        sectors={str(k).upper(): str(v) for k, v in sectors_raw.items()},
        tech_linked=frozenset(s.upper() for s in get_regime_cfg().tech_linked),
        sleeve_switch=read(
            "sleeve switch", lambda: envelope_switches.get_switch("leveraged_sleeve"), ""
        ),
        les_value=(les.gross if les is not None and les.readable else None),
        hedge_line=read("hedge", _hedge_line, "unavailable"),
        scoreboard=read("scoreboard", lambda: _scoreboard_read(today), None),
        protections=tuple(read("protections", envelope_switches.protection_statuses, [])),
        gate_open=gate_open,
        gate_reasons=gate_reasons,
        manual_s10_points=manual_s10,
        budget_points=get_envelope_cfg().discretionary_budget_points,
    )
    facts = account_facts(inputs_for_account)

    stopouts = load_stopouts(today=today)
    targets = held if names is None else [n.upper() for n in names]
    for name in targets:
        stock = next(
            (
                p
                for p in positions
                if p.sec_type == "STK" and (p.underlying or p.symbol).upper() == name
            ),
            None,
        )
        basis = None
        if stock is not None and stock.position:
            basis = (
                campaigns.adjusted_cost_basis_for(
                    name, shares_held=stock.position, avg_cost=stock.avg_cost
                )
                or stock.avg_cost
            )
        facts += name_facts(name, positions, spot=spots.get(name), basis=basis)
        mine = sorted(
            (p for p in shorts if (p.underlying or p.symbol).upper() == name),
            key=lambda p: (p.expiry or date.max, p.strike or 0.0),
        )
        for p in mine:
            if p.strike is None or p.expiry is None or p.right is None:
                continue
            facts += position_facts(
                p,
                today=today,
                mark=live_marks.get(p.con_id) if p.con_id is not None else None,
                close=closes.get(name),
                stored_iv=stored_iv.get(name),
                atr=atrs.get(name),
                answer=answers.get(p.con_id) if p.con_id is not None else None,
            )
        for n, line in enumerate(stopouts.get(name, []), 1):
            facts.append(Fact(f"stopout.{name}.{n}", f"{name}: stop-out {line}"))
    note = f"unavailable: {', '.join(unavailable)}" if unavailable else ""
    return FactBlock(
        "BOOK", "BK", tuple(facts), _aware(snap.captured_at), max_age, _SOURCE, note=note
    )
