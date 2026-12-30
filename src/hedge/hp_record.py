"""HP's and C1's record on captured quotes, and HP's breaker (Mastermind B2 Task 24; spec §10.7,
§11.11, §11.12; plan rulings R-G8, R-G9). Pre-registered in
``docs/runs/run-2/preregistration-mastermind-b2.md`` section 15; **read by a human and by HP's own
breaker, and by nothing else**: no gate, weight or size reads it, and nothing here promotes HP to
live.

* ``marks`` values a contract on each session from the **captured mid of the same ``conId``** (the
  day's capture, or HP's own ``hp-mark`` capture), with the measured half-spread; a session with no
  capture reads Black-Scholes at the leg's last captured IV and the session's captured spot,
  labelled ``bs_fallback``. **``iv_history`` is never read.**
* ``value`` is one decision's net P&L **per unit** (``unit_usd``): entered at the re-quoted mid plus
  each leg's half-spread, sold at the first session at or under ``exit_dte`` days to expiry at the
  mid less each leg's half-spread (the rule exit), and at expiry for intrinsic value beside it. A
  position still open has no value.
* ``controls`` are the pre-registered comparators at equal spend (§11.12): the schedule (the default
  item on each accrual day), random timing within each VIX state with Claude's item mix and with the
  default item (1,000 draws, seed 20261128; Claude's percentile), no hedge, and the record without
  the buys made at VIX >= 25 (the block counterfactual).
* ``c1`` values the brief's ``add`` stances as their letter against none; ``hold`` and ``cash_in``
  are counted, not scored, until a bridge runs.
* ``breaker_reasons`` are HP's three stops: 6 units lost since the start or the last reset, 4 units
  behind the schedule over a rolling window (HP's sent and shadow decisions against it), any account
  breaker.

Deterministic tier: imports no enrichment.
"""

from __future__ import annotations

import logging
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from src.common import hedge_view
from src.common.config import HedgeHpCfg, get_hedge_cfg
from src.hedge import store

log = logging.getLogger(__name__)

SEED = 20261128
DRAWS = 1000
STATES = ("<15", "15-25", ">=25")
MULTIPLIER = 100


@dataclass(frozen=True, slots=True)
class Mark:
    """One contract's value on one session: the mid, the half-spread measured that session (None
    when it was not measured) and where it came from."""

    con_id: int
    day: date
    mid: float
    half_spread: float | None
    source: Literal["capture", "bs_fallback"]
    spot: float | None = None  # the instrument's captured spot that session


def vix_state(close: float | None) -> str | None:
    """``<15``, ``15-25`` or ``>=25`` (spec §11.12); None for an unknown close."""
    if close is None:
        return None
    return "<15" if close < 15 else "15-25" if close < 25 else ">=25"


# --------------------------------------------------------------------------- #
# Marks
# --------------------------------------------------------------------------- #


def _menu_quotes(menus: Iterable[store.HpMenuRecord], wanted: set[int]) -> list[store.QuoteRecord]:
    """Each HP-menu leg of a wanted contract as a capture on the menu's session. HP's menu quotes
    are deliberately not written to ``hedge_quotes``, and the mark capture quotes only held
    positions and shadow picks, so a contract that appears only on a stored menu (the schedule's
    default item, a random control's item, a C1 ``add`` letter) has its strike, expiry, IV and
    first mid here and nowhere else (F1; R-G8)."""
    out: list[store.QuoteRecord] = []
    for menu in menus:
        for item in menu.items:
            try:
                expiry = date.fromisoformat(str(item["expiry"]))
            except (KeyError, ValueError):
                continue
            for leg in _legs(item):
                cid = leg.get("con_id")
                if not cid or int(cid) not in wanted or leg.get("strike") is None:
                    continue
                bid, ask, mid = leg.get("bid"), leg.get("ask"), leg.get("mid")
                if mid is None and bid is not None and ask is not None:
                    mid = (float(bid) + float(ask)) / 2.0
                out.append(
                    store.QuoteRecord(
                        captured_at=menu.created_at,
                        session_date=menu.session_date,
                        instrument=menu.instrument,
                        item_key=str(item.get("item_key") or ""),
                        leg="long" if _sign(leg) > 0 else "short",
                        is_default=False,
                        con_id=int(cid),
                        strike=float(leg["strike"]),
                        right="P",
                        expiry=expiry,
                        spot=float(menu.spot),
                        bid=None if bid is None else float(bid),
                        ask=None if ask is None else float(ask),
                        bid_size=None,
                        ask_size=None,
                        mid=None if mid is None else float(mid),
                        delta=leg.get("delta"),
                        iv=leg.get("iv"),
                    )
                )
    return out


def marks(
    con_ids: Iterable[int],
    since: date | None = None,
    *,
    quotes: Sequence[store.QuoteRecord] | None = None,
    menus: Sequence[store.HpMenuRecord] | None = None,
) -> dict[tuple[int, date], Mark]:
    """``{(conId, session): Mark}`` for every session on or after *since* on which the contract's
    instrument was captured. The captured two-sided mid of that contract that session when there is
    one (the newest capture of the day); else Black-Scholes at the contract's last captured IV
    (``bs_fallback``, no half-spread), on the session's captured spot; a session where neither can
    be had has no mark. *menus* (the stored HP menus; every one from *since* when not given) count as
    captures of their legs on the menu's session, so a contract only ever seen on a menu is
    valued; a stored capture of the same day wins over a menu's quote."""
    from src.analytics.black_scholes import bs_price

    wanted = {int(c) for c in con_ids if c}
    stored = list(quotes) if quotes is not None else store.load_quotes()
    menu_rows = list(menus) if menus is not None else store.hp_menus(since=since)
    rows = sorted(
        [*_menu_quotes(menu_rows, wanted), *stored],
        key=lambda q: (q.session_date, q.captured_at),
    )
    # a menu's own spot is a session's spot too (a stored capture's spot overwrites it below)
    for m in menu_rows:
        if m.spot and m.spot > 0:
            rows.append(
                store.QuoteRecord(
                    captured_at=m.created_at,
                    session_date=m.session_date,
                    instrument=m.instrument,
                    item_key="hp-menu-spot",
                    leg="long",
                    is_default=False,
                    con_id=None,
                    strike=0.0,
                    right="P",
                    expiry=m.session_date,
                    spot=float(m.spot),
                    bid=None,
                    ask=None,
                    bid_size=None,
                    ask_size=None,
                    mid=None,
                    delta=None,
                )
            )
    rows.sort(key=lambda q: (q.session_date, q.captured_at))
    spots: dict[tuple[str, date], float] = {}
    captured: dict[tuple[int, date], store.QuoteRecord] = {}
    info: dict[int, store.QuoteRecord] = {}
    ivs: dict[int, list[tuple[date, float]]] = defaultdict(list)
    for q in rows:  # oldest first: the last of a day wins
        if q.spot and q.spot > 0:
            spots[(q.instrument, q.session_date)] = q.spot
        if q.con_id is None or q.con_id not in wanted:
            continue
        info[q.con_id] = q
        if q.mid is not None:
            captured[(q.con_id, q.session_date)] = q
        if q.iv and q.iv > 0:
            ivs[q.con_id].append((q.session_date, q.iv))
    out: dict[tuple[int, date], Mark] = {}
    sessions = sorted({d for (_, d) in spots if since is None or d >= since})
    for cid, q0 in info.items():
        for day in sessions:
            if (q0.instrument, day) not in spots:
                continue
            spot = spots[(q0.instrument, day)]
            hit = captured.get((cid, day))
            if hit is not None and hit.mid is not None:
                half = (
                    (hit.ask - hit.bid) / 2.0
                    if hit.ask is not None and hit.bid is not None
                    else None
                )
                out[(cid, day)] = Mark(cid, day, hit.mid, half, "capture", spot)
                continue
            seen = [iv for d, iv in ivs.get(cid, []) if d <= day] or [
                iv for _, iv in ivs.get(cid, [])
            ]
            if not seen:
                continue
            dte = (q0.expiry - day).days
            price = (
                max(0.0, q0.strike - spot)
                if dte <= 0
                else bs_price(spot, q0.strike, dte, seen[-1], "P")
            )
            if price is not None:
                out[(cid, day)] = Mark(cid, day, price, None, "bs_fallback", spot)
    return out


# --------------------------------------------------------------------------- #
# Valuing one item
# --------------------------------------------------------------------------- #


def _legs(item: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [leg for leg in item.get("legs") or [] if isinstance(leg, Mapping)]


def _sign(leg: Mapping[str, Any]) -> int:
    return 1 if str(leg.get("action")).upper() == "BUY" else -1


def entry_cost(item: Mapping[str, Any], entry_mid: float | None = None) -> float | None:
    """Per share: the re-quoted (else the menu's) mid plus each leg's half-spread, the price of
    crossing in. None when the item has no price."""
    mid = entry_mid if entry_mid is not None else item.get("debit")
    if mid is None:
        return None
    half = 0.0
    for leg in _legs(item):
        bid, ask = leg.get("bid"), leg.get("ask")
        if bid is not None and ask is not None:
            half += (float(ask) - float(bid)) / 2.0
    return float(mid) + half


@dataclass(frozen=True, slots=True)
class Valued:
    """One item's net P&L per unit: at the rule exit, at expiry, and marked at the newest mark.
    ``None`` is not measured (yet)."""

    rule: float | None
    expiry: float | None
    marked: float | None


def _rule_or_mark(v: Valued) -> float | None:
    """The realised figure, else the newest mark of a position still open."""
    return v.rule if v.rule is not None else v.marked


def _structure(
    item: Mapping[str, Any], day: date, table: Mapping[tuple[int, date], Mark]
) -> tuple[float, float] | None:
    """(the structure's mid per share, the sum of its legs' half-spreads) on *day*; None when a
    leg has no mark that day. A missing half-spread counts as zero."""
    mid = half = 0.0
    for leg in _legs(item):
        m = table.get((int(leg.get("con_id") or 0), day))
        if m is None:
            return None
        mid += _sign(leg) * m.mid
        half += m.half_spread or 0.0
    return mid, half


def value_item(
    item: Mapping[str, Any],
    *,
    unit_usd: float,
    marks_table: Mapping[tuple[int, date], Mark],
    entry_day: date,
    expiry: date,
    entry_mid: float | None = None,
    contracts: int | None = None,
    exit_dte: int = 21,
    multiplier: int = MULTIPLIER,
    as_of: date | None = None,
) -> Valued:
    """Net P&L per unit of buying *item* on *entry_day* (see the module's rules). *contracts* is the
    count bought (the item's own by default). The rule exit is the first session after the entry at
    or under *exit_dte* days to *expiry* on which every leg has a mark; with *as_of* given, only
    sessions up to it are read (the breaker's view)."""
    cost = entry_cost(item, entry_mid)
    n = int(contracts if contracts is not None else item.get("contracts") or 0)
    if cost is None or not cost > 0 or n < 1 or not unit_usd > 0:
        return Valued(None, None, None)
    days = sorted(d for (_, d) in marks_table if d > entry_day and (as_of is None or d <= as_of))
    days = list(dict.fromkeys(days))
    scale = multiplier * n / unit_usd

    def pnl(per_share_value: float) -> float:
        return (per_share_value - cost) * scale

    exit_value = None
    for d in days:
        if (expiry - d).days <= exit_dte:
            s = _structure(item, d, marks_table)
            if s is not None:
                exit_value = s[0] - s[1]  # sold: the longs at the bid, the shorts at the ask
                break
    marked = None
    for d in reversed(days):
        s = _structure(item, d, marks_table)
        if s is not None:
            marked = pnl(s[0] - s[1])
            break
    at_expiry = None
    leg_ids = [int(leg.get("con_id") or 0) for leg in _legs(item)]
    if days and days[-1] >= expiry:  # a session at or after expiry has been captured
        spot_day = max(
            (d for d in days if d <= expiry and any((cid, d) in marks_table for cid in leg_ids)),
            default=None,
        )
        spot = next(
            (
                marks_table[(cid, spot_day)].spot
                for cid in leg_ids
                if spot_day is not None and (cid, spot_day) in marks_table
            ),
            None,
        )
        if spot is not None:
            intrinsic = sum(
                _sign(leg) * max(0.0, float(leg.get("strike") or 0.0) - spot) for leg in _legs(item)
            )
            at_expiry = pnl(intrinsic)
    return Valued(None if exit_value is None else pnl(exit_value), at_expiry, marked)


def default_letter(items: Sequence[Mapping[str, Any]]) -> str | None:
    """The menu's default item (the schedule control's): the best minimum payoff per premium
    dollar over the scenarios, ties to the lower cost then the letter; None for an empty menu."""
    best: tuple[float, float, str] | None = None
    pick: str | None = None
    for it in items:
        ppd = it.get("payoff_per_dollar")
        if not isinstance(ppd, Mapping) or not ppd:
            continue
        rank = (
            -min(float(v) for v in ppd.values()),
            float(it.get("cost") or 0.0),
            str(it.get("letter")),
        )
        if best is None or rank < best:
            best, pick = rank, str(it.get("letter"))
    return pick


def _item(menu: store.HpMenuRecord, letter: str) -> dict[str, Any] | None:
    return next((i for i in menu.items if i.get("letter") == letter), None)


def _legs_ids(menus: Iterable[store.HpMenuRecord]) -> set[int]:
    return {
        int(leg["con_id"])
        for m in menus
        for item in m.items
        for leg in _legs(item)
        if leg.get("con_id")
    }


def value(
    decision: store.HpDecisionRecord,
    marks_table: Mapping[tuple[int, date], Mark],
    menu: store.HpMenuRecord | None = None,
    *,
    exit_dte: int = 21,
) -> tuple[float, float | None] | None:
    """One sent or shadow decision's net P&L per unit under the rule exit, and at expiry (None
    until expiry): None while the position is open (no exit measured), for another status, or when
    the decision's menu or letter cannot be read."""
    if decision.status not in ("sent", "shadow") or menu is None:
        return None
    item = _item(menu, decision.letter)
    if item is None or not decision.unit_usd:
        return None
    expiry = date.fromisoformat(str(item["expiry"]))
    v = value_item(
        item,
        unit_usd=decision.unit_usd,
        marks_table=marks_table,
        entry_day=decision.session_date,
        expiry=expiry,
        entry_mid=decision.debit,
        contracts=decision.contracts or None,
        exit_dte=exit_dte,
    )
    return None if v.rule is None else (v.rule, v.expiry)


# --------------------------------------------------------------------------- #
# The controls
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """One session HP had a menu for: the send day, its menu, the VIX close and whether a unit was
    banked on it (HP's own rules over the buys made)."""

    day: date
    menu: store.HpMenuRecord
    vix_close: float | None
    banked: bool


def _cell(item: Mapping[str, Any]) -> tuple[str, bool, bool]:
    """An item's menu cell: its kind, a short or long tenor, a near or far long strike, so Claude's
    mix can be asked of another session's menu (letters shift with what fits a unit)."""
    legs = _legs(item)
    long = next((leg for leg in legs if _sign(leg) > 0), {})
    delta = abs(float(long.get("delta") or 0.0))
    return str(item.get("kind")), int(item.get("dte") or 0) <= 45, delta >= 0.25


def _item_value(
    item: Mapping[str, Any],
    day: date,
    unit: float,
    table: Mapping[tuple[int, date], Mark],
    exit_dte: int,
) -> float | None:
    try:
        expiry = date.fromisoformat(str(item["expiry"]))
    except (KeyError, ValueError):
        return None
    return value_item(
        item, unit_usd=unit, marks_table=table, entry_day=day, expiry=expiry, exit_dte=exit_dte
    ).rule


def _accrual_days(started_on: date, last: date, accrual_days: int) -> list[date]:
    out, d = [], started_on
    while d <= last:
        out.append(d)
        d += timedelta(days=accrual_days)
    return out


def _schedule_buys(
    sessions: Sequence[SessionRecord], started_on: date | None, hcfg: HedgeHpCfg
) -> list[tuple[SessionRecord, Mapping[str, Any]]]:
    """What the schedule control buys: the default item of the first session with a menu on or
    after each accrual day (an empty menu buys nothing)."""
    out: list[tuple[SessionRecord, Mapping[str, Any]]] = []
    if started_on is None or not sessions:
        return out
    by_day = {s.day: s for s in sessions}
    ordered = sorted(by_day)
    for acc in _accrual_days(started_on, ordered[-1], hcfg.accrual_days):
        day = next((d for d in ordered if d >= acc), None)
        if day is None:
            continue
        letter = default_letter(by_day[day].menu.items)
        item = _item(by_day[day].menu, letter) if letter else None
        if item:
            out.append((by_day[day], item))
    return out


def _percentile(draws: Sequence[float], mine: float) -> float | None:
    """The share of *draws* at or under *mine*, in percent."""
    if not draws:
        return None
    return 100.0 * sum(1 for d in draws if d <= mine + 1e-12) / len(draws)


def controls(
    decisions: Sequence[store.HpDecisionRecord],
    sessions: Sequence[SessionRecord],
    marks_table: Mapping[tuple[int, date], Mark],
    *,
    started_on: date | None = None,
    hcfg: HedgeHpCfg | None = None,
    seed: int = SEED,
    draws: int = DRAWS,
) -> dict[str, Any]:
    """The pre-registered comparators at equal spend (module docstring). Every figure is in units
    (one unit = ``unit_usd``); a buy with no measured exit is counted under ``open`` and scored
    nowhere. Claude's buys are the ``sent`` and ``shadow`` decisions; the draws are reproducible."""
    hcfg = hcfg or get_hedge_cfg().hp
    by_day = {s.day: s for s in sessions}
    unit = next((s.menu.unit_usd for s in sessions if s.menu.unit_usd > 0), 0.0)
    exit_dte = hcfg.exit_dte

    claude: list[tuple[date, str | None, float | None, tuple[str, bool, bool] | None]] = []
    for d in decisions:
        if d.status not in ("sent", "shadow"):
            continue
        s = by_day.get(d.session_date)
        item = _item(s.menu, d.letter) if s else None
        got = value(d, marks_table, s.menu if s else None, exit_dte=exit_dte)
        claude.append(
            (
                d.session_date,
                vix_state(d.vix_close),
                None if got is None else got[0],
                _cell(item) if item else None,
            )
        )
    scored = [(day, st, v) for day, st, v, _ in claude if v is not None]
    out: dict[str, Any] = {
        "unit_usd": unit,
        "claude": {
            "buys": len(claude),
            "open": sum(1 for _, _, v, _ in claude if v is None),
            "total": sum(v for _, _, v in scored),
            "by_state": {
                st: {
                    "buys": sum(1 for _, s2, _, _ in claude if s2 == st),
                    "total": sum(v for _, s2, v in scored if s2 == st),
                }
                for st in STATES
            },
        },
        "no_hedge": {"total": 0.0},
        "block_counterfactual": {
            "total": sum(v for _, st, v in scored if st != ">=25"),
            "removed": sum(1 for _, st, v in scored if st == ">=25"),
        },
    }

    # the schedule: the default item on the first session with a menu on or after each accrual day
    sched: list[float] = []
    for sess, bought in _schedule_buys(sessions, started_on, hcfg):
        v = _item_value(bought, sess.day, unit, marks_table, exit_dte)
        if v is not None:
            sched.append(v)
    out["schedule"] = {"buys": len(sched), "total": sum(sched)}

    # random timing, within each VIX state: the same number of buys as Claude made in that state, on
    # sessions drawn from those with a unit banked, valued (a) as Claude's item mix, (b) as the default
    rng = random.Random(seed)
    for key, mix in (("random_mix", True), ("random_default", False)):
        per_state: dict[str, Any] = {}
        for st in STATES:
            mine = [(c, v) for _, s2, v, c in claude if s2 == st and v is not None]
            k = len(mine)  # the measured buys: a draw is compared like for like
            scored_state = [v for _, s2, v in scored if s2 == st]
            pool = [s for s in sessions if s.banked and vix_state(s.vix_close) == st]
            totals: list[float] = []
            if k and pool:
                for _ in range(draws):
                    total = 0.0
                    chosen = rng.sample(pool, min(k, len(pool)))
                    for n, s in enumerate(chosen):
                        cell = mine[n][0] if mix else None
                        item = None
                        if mix and cell is not None:
                            item = next((i for i in s.menu.items if _cell(i) == cell), None)
                        elif not mix:
                            letter = default_letter(s.menu.items)
                            item = _item(s.menu, letter) if letter else None
                        v = _item_value(item, s.day, unit, marks_table, exit_dte) if item else None
                        total += v or 0.0
                    totals.append(total)
            mine_total = sum(scored_state)
            per_state[st] = {
                "buys": sum(1 for _, s2, _, _ in claude if s2 == st),
                "measured": k,
                "pool": len(pool),
                "median": sorted(totals)[len(totals) // 2] if totals else None,
                "claude_total": mine_total,
                "claude_percentile": _percentile(totals, mine_total) if totals else None,
            }
        out[key] = per_state
    out["seed"], out["draws"] = seed, draws
    return out


# --------------------------------------------------------------------------- #
# C1
# --------------------------------------------------------------------------- #


def c1(
    stances: Sequence[Mapping[str, Any]],
    menus: Mapping[int, store.HpMenuRecord],
    marks_table: Mapping[tuple[int, date], Mark],
    *,
    exit_dte: int = 21,
) -> dict[str, Any]:
    """C1's record: each ``add`` stance valued as its letter's item against none (one unit at the
    menu's session); ``hold`` and ``cash_in`` are counted, not scored, until a bridge runs.
    *stances* are ``{"stance", "letter", "menu_id", "day"}`` mappings."""
    counts: dict[str, int] = defaultdict(int)
    values: list[float] = []
    open_adds = 0
    for s in stances:
        counts[str(s.get("stance"))] += 1
        if s.get("stance") != "add":
            continue
        menu = menus.get(int(s.get("menu_id") or 0))
        item = _item(menu, str(s.get("letter"))) if menu else None
        v = (
            _item_value(item, menu.session_date, menu.unit_usd, marks_table, exit_dte)
            if menu and item
            else None
        )
        if v is None:
            open_adds += 1
        else:
            values.append(v)
    return {
        "hold": counts["hold"],
        "cash_in": counts["cash_in"],
        "none": counts["none"],
        "add": {
            "n": counts["add"],
            "scored": len(values),
            "open": open_adds,
            "total": sum(values),
            "mean": sum(values) / len(values) if values else None,
        },
    }


# --------------------------------------------------------------------------- #
# The breaker
# --------------------------------------------------------------------------- #


def _sessions(
    menus: Sequence[store.HpMenuRecord],
    buys: Sequence[date],
    started_on: date,
    hcfg: HedgeHpCfg,
    vix: Mapping[date, float],
) -> list[SessionRecord]:
    from src.storage.hp_state import banked_units

    out = []
    for m in sorted(menus, key=lambda m: m.send_day):
        banked = (
            banked_units(
                started_on,
                m.send_day,
                [b for b in buys if b < m.send_day],
                accrual_days=hcfg.accrual_days,
                bank_max=hcfg.bank_max,
            )
            >= 1
        )
        out.append(SessionRecord(m.send_day, m, vix.get(m.send_day), banked))
    return out


def _vix_closes() -> dict[date, float]:
    from src.storage.price_history import load_bars

    return {b.obs_date: float(b.close) for b in load_bars("^VIX", limit=800) if b.close > 0}


def _account_breaker() -> bool:
    from src.storage import slow_breaker
    from src.storage.system_settings import get_halt_source, is_halted

    try:
        return (is_halted() and get_halt_source() == "breaker") or slow_breaker.blocks_new_entries()
    except Exception:
        log.warning("hp: the account breakers could not be read", exc_info=True)
        return False


def breaker_reasons(today: date) -> list[str]:
    """HP's breaker (spec §10.7; R-G8): ``loss_6_units`` (the cumulative realised and marked loss
    of the buys sent since the window opened, in units, at ``breaker_loss_units``), ``trail_4_units``
    (HP's own series, the ``sent`` and ``shadow`` decisions as ``controls`` defines it, net per unit
    at least ``breaker_trail_units`` behind the schedule control over the last
    ``breaker_trail_months`` months, both sides' open buys at their newest mark) and
    ``account_breaker`` (a breaker halt or the slow breaker). The window opens at the start and at each ``reset`` (``HpState.window_start``): decisions and
    sessions before it count for neither measure, so a reset restores HP and a fresh loss trips it
    again. Empty while HP was never started, and for any figure that cannot be measured."""
    from src.storage import hp_state

    hcfg = get_hedge_cfg().hp
    state = hp_state.get()
    reasons: list[str] = []
    if _account_breaker():
        reasons.append("account_breaker")
    window_from = state.window_start
    if state.started_on is None or window_from is None:
        return reasons
    try:
        all_decisions = [
            d for d in store.hp_decisions(since=window_from) if d.status in ("sent", "shadow")
        ]
        menu_rows = {m.id: m for m in _menus(window_from)}
        table = marks(
            _legs_ids(menu_rows.values()) | _held_con_ids(),
            window_from,
            menus=list(menu_rows.values()),
        )

        def net(d: store.HpDecisionRecord) -> float:
            menu = menu_rows.get(d.menu_id)
            item = _item(menu, d.letter) if menu else None
            if not item:
                return 0.0
            v = value_item(
                item,
                unit_usd=d.unit_usd or 0.0,
                marks_table=table,
                entry_day=d.session_date,
                expiry=date.fromisoformat(str(item["expiry"])),
                entry_mid=d.debit,
                contracts=d.contracts or None,
                exit_dte=hcfg.exit_dte,
                as_of=today,
            )
            return _rule_or_mark(v) or 0.0

        sent_value = sum(net(d) for d in all_decisions if d.status == "sent")
        if -sent_value >= hcfg.breaker_loss_units - 1e-9:
            reasons.append("loss_6_units")
        window = timedelta(days=int(hcfg.breaker_trail_months * 30.4375))
        buys = hedge_view.hp_buys() or []
        sessions = _sessions(list(menu_rows.values()), buys, state.started_on, hcfg, _vix_closes())
        mine = sum(net(d) for d in all_decisions if today - d.session_date <= window)
        # like for like: the schedule's open buys are marked as HP's own are
        schedule = [
            got
            for s, item in _schedule_buys(
                [s for s in sessions if today - s.day <= window], window_from, hcfg
            )
            if (
                got := _rule_or_mark(
                    value_item(
                        item,
                        unit_usd=s.menu.unit_usd,
                        marks_table=table,
                        entry_day=s.day,
                        expiry=date.fromisoformat(str(item["expiry"])),
                        exit_dte=hcfg.exit_dte,
                        as_of=today,
                    )
                )
            )
            is not None
        ]
        if schedule and mine - sum(schedule) <= -hcfg.breaker_trail_units + 1e-9:
            reasons.append("trail_4_units")
    except Exception:
        log.warning("hp: the breaker's record could not be measured", exc_info=True)
    return reasons


def _menus(since: date) -> list[store.HpMenuRecord]:
    return store.hp_menus(since=since)


def _held_con_ids() -> set[int]:
    return {
        leg.con_id
        for h in hedge_view.open_hedges(source="hp") or []
        for leg in h.legs
        if leg.con_id
    }


# --------------------------------------------------------------------------- #
# Down stretches and the whole record
# --------------------------------------------------------------------------- #


def pnl_by_day(
    positions: Sequence[tuple[store.HpDecisionRecord, store.HpMenuRecord]],
    marks_table: Mapping[tuple[int, date], Mark],
    days: Sequence[date],
    *,
    exit_dte: int = 21,
) -> dict[date, float]:
    """HP's cumulative net P&L in dollars on each of *days*, over the given sent decisions: a
    position is marked at its newest mark up to the day (net of the exit half-spreads, as a sale
    would be) until the rule exit, then held at the realised figure. A day before a position's entry
    adds nothing; a position with no mark yet adds nothing (it is at cost)."""
    out: dict[date, float] = {}
    for day in days:
        total = 0.0
        for d, menu in positions:
            item = _item(menu, d.letter)
            if item is None or not d.unit_usd or day <= d.session_date:
                continue
            v = value_item(
                item,
                unit_usd=d.unit_usd,
                marks_table=marks_table,
                entry_day=d.session_date,
                expiry=date.fromisoformat(str(item["expiry"])),
                entry_mid=d.debit,
                contracts=d.contracts or None,
                exit_dte=exit_dte,
                as_of=day,
            )
            per_unit = v.rule if v.rule is not None else v.marked
            total += (per_unit or 0.0) * d.unit_usd
        out[day] = total
    return out


def down_leg_reading(
    legs: Sequence[tuple[date, date, date | None, float]],
    hp_pnl: Mapping[date, float],
    book_nlv: Mapping[date, float],
) -> list[dict[str, Any]]:
    """For each pre-registered down stretch ``(start, trough, exit or None, trough move %)``: HP's
    P&L change from the start to the trough and to the exit, the book's NLV change over the same,
    and HP's value as a share of the book's loss (None when the book did not lose or a figure is
    missing). The legs come from ``src.reporting.hedge.down_legs`` (the bridge's reading)."""

    def at(series: Mapping[date, float], day: date | None) -> float | None:
        if day is None:
            return None
        known = [d for d in series if d <= day]
        return series[max(known)] if known else None

    rows: list[dict[str, Any]] = []
    for start, trough, exit_, move in legs:
        row: dict[str, Any] = {"start": start, "trough": trough, "exit": exit_, "move_pct": move}
        for label, end in (("trough", trough), ("exit", exit_)):
            h0, h1 = at(hp_pnl, start), at(hp_pnl, end)
            n0, n1 = at(book_nlv, start), at(book_nlv, end)
            hp_change = None if h0 is None or h1 is None else h1 - h0
            book_change = None if n0 is None or n1 is None else n1 - n0
            row[f"hp_{label}"] = hp_change
            row[f"book_{label}"] = book_change
            row[f"share_{label}"] = (
                hp_change / -book_change
                if hp_change is not None and book_change is not None and book_change < 0
                else None
            )
        rows.append(row)
    return rows


def build_record(
    since: date | None = None,
    today: date | None = None,
    *,
    stances: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The whole record as one mapping (what ``scripts/hp_report.py`` prints): the decisions by
    status, the primary per-unit values by VIX state with the S&P prior beside it, the controls,
    C1 (over the *stances* the caller read: ``{"stance", "letter", "menu_id", "day"}``; the hedge
    package does not read the Mastermind's records), the breaker's reasons and the state.
    Read-only."""
    from src.storage import hp_state

    hcfg = get_hedge_cfg().hp
    state = hp_state.get()
    today = today or date.today()
    start = since or state.started_on
    decisions = store.hp_decisions(since=start) if start else store.hp_decisions()
    menus = store.hp_menus(since=start)
    by_id = {m.id: m for m in menus}
    table = marks(_legs_ids(menus) | _held_con_ids(), start, menus=menus)
    vix = _vix_closes()
    buys = hedge_view.hp_buys() or []
    sessions = (
        _sessions(menus, buys, state.started_on, hcfg, vix) if state.started_on is not None else []
    )
    by_status: dict[str, int] = defaultdict(int)
    for d in decisions:
        by_status[d.status] += 1
    valued = [
        (d, value(d, table, by_id.get(d.menu_id), exit_dte=hcfg.exit_dte))
        for d in decisions
        if d.status in ("sent", "shadow")
    ]
    by_state: dict[str, dict[str, Any]] = {}
    labels = [
        *STATES,
        *(["unknown"] if any(vix_state(d.vix_close) is None for d, _ in valued) else []),
    ]
    for st in labels:
        mine = [(d, g) for d, g in valued if (vix_state(d.vix_close) or "unknown") == st]
        scored = [g[0] for _, g in mine if g is not None]
        by_state[st] = {
            "buys": len(mine),
            "scored": len(scored),
            "open": len(mine) - len(scored),
            "total": sum(scored),
            "mean": sum(scored) / len(scored) if scored else None,
            "prior_payoff_per_dollar": PRIOR.get(st),
        }
    expiry_values = [g[1] for _, g in valued if g is not None and g[1] is not None]
    record: dict[str, Any] = {
        "as_of": today,
        "state": {
            "started_on": state.started_on,
            "record_only": state.record_only,
            "reason": state.reason,
        },
        "decisions": dict(by_status),
        "primary": {
            "scored": sum(v["scored"] for v in by_state.values()),
            "open": sum(v["open"] for v in by_state.values()),
            "total_rule": sum(v["total"] for v in by_state.values()),
            "total_expiry": sum(expiry_values),
            "expiry_scored": len(expiry_values),
            "by_state": by_state,
        },
        "controls": controls(decisions, sessions, table, started_on=state.started_on, hcfg=hcfg),
        "c1": c1(stances, by_id, table, exit_dte=hcfg.exit_dte),
        "breaker": breaker_reasons(today),
    }
    return record


PRIOR = {"<15": 0.43, "15-25": 0.70, ">=25": 0.20}  # the S&P payoff per premium dollar (§11.12)
