"""Hedge-menu quote capture (risk-envelope Task 16; spec §3.10.8 item 3, ruling H7).

Twice a session, at the fixed ET times in ``hedge.capture_times_et``, every candidate instrument
(XND, QQQ) is quoted: spot, the listed chain (``reqSecDefOptParams``), the contracts worth quoting
(``menu.candidate_strikes``, qualified with ``qualifyContractsAsync`` through the contract cache) and
bid / ask / size / model delta of each, into ``hedge_quotes`` (``store.record_capture``). The H4
report (``scripts/hedge_capture_report.py``) reads them after 20 sessions.

Capture only: this module places no order. ``quote_menu`` (Task 36) quotes the same menu for the
bridge's buy and roll, on the hedge's own connection; the order goes through ``executor.py``.

At the last slot of a session, with ``hedge.hp.enabled``, ``capture_hp`` also builds Claude's paper
put budget's menu (Mastermind B2 Task 21; ``src/hedge/hp_menu.py``) for the next session and stores
it (``hedge_hp_menus``), and quotes the legs of HP's open positions and of its shadow decisions
still above ``exit_dte`` (at most ``HP_MARK_MAX`` contracts) as ``hedge_quotes`` rows whose
``item_key`` is ``hp-mark``: captured mids to value them on (``src/hedge/hp_record.py``). Never a
default item, so the H4 report and the instrument gate do not read them.

Every capture also counts what survived each stage between the listed chain and a priced menu item
(``Funnel``; Mastermind B2 Task 3, ruling R-A4), logs it and keeps the last one per instrument in
``system_settings`` (``hedge_capture_report --funnel`` prints them), so an empty menu names the
stage at which it emptied. A count only: the menu rules do not read it.

Market data: every subscription goes through ``req_fresh_mkt_data`` (never ``ib.reqMktData``), in
chunks of at most ``hedge.capture_max_lines`` (10) lines, each chunk cancelled before the next opens.
``run_due_capture`` is called from ``approval_service``'s intraday loop on the scan connection and
only while no scan is running, so it takes a chain batch's place and never adds to one (the budget
``chain_batch_size + spreads.max_market_data_lines + reserved_monitor_lines <= max_concurrent_lines``
is checked at config load with the capture's lines in the batch's place).

Deterministic tier: imports no enrichment.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ib_async import IB, Index, Option, Stock

from src.common import hedge_view
from src.common.config import HedgeCfg, HedgeHpCfg, HedgeInstrumentCfg, get_hedge_cfg
from src.hedge import store
from src.hedge.hp_menu import build_hp_menu, hp_strikes, item_json
from src.hedge.menu import (
    HedgeMenuItem,
    HedgeQuote,
    build_menu,
    candidate_strikes,
    default_item,
)
from src.ibkr.contracts import (
    REQUEST_TIMEOUT_SECONDS,
    bounded,
    qualify_one_async,
    qualify_options_async,
)
from src.ibkr.market_data import req_fresh_mkt_data
from src.storage.system_settings import get_setting, set_setting

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
LAST_KEY = "hedge_capture_last"  # system_settings: the slot ("YYYY-MM-DD HH:MM", ET) last attempted
FUNNEL_KEY = "hedge_capture_funnel"  # system_settings: JSON, the last funnel per instrument
HP_MARK_KEY = "hp-mark"  # hedge_quotes.item_key of HP's own mark capture (Task 21)
HP_MARK_MAX = 20  # contracts the mark capture quotes at most
_POLL_SECONDS = 0.1
_CHUNK_TIMEOUT_SECONDS = (
    6.0  # a chunk waits this long for bid/ask/size/delta, then reads what it has
)
_SPOT_TIMEOUT_SECONDS = 8.0
_RUN_TIMEOUT_SECONDS = 360.0  # the whole capture: both instruments and HP's menu and marks


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v) or abs(v) >= 1e300:
        return None
    return v


def _pos(x: Any) -> float | None:
    v = _num(x)
    return v if v is not None and v > 0 else None


def _size(x: Any) -> float | None:
    v = _num(x)
    return v if v is not None and v >= 0 else None


def to_quote(contract: Any, ticker: Any) -> HedgeQuote:
    """One qualified option contract and its ticker as a ``HedgeQuote`` (no ib_async object leaves
    this function). A missing, NaN or non-positive bid/ask stays None."""
    exp = str(contract.lastTradeDateOrContractMonth)[:8]
    greeks = getattr(ticker, "modelGreeks", None)
    return HedgeQuote(
        strike=float(contract.strike),
        right="P" if str(contract.right).upper().startswith("P") else "C",
        expiry=date(int(exp[:4]), int(exp[4:6]), int(exp[6:8])),
        bid=_pos(getattr(ticker, "bid", None)),
        ask=_pos(getattr(ticker, "ask", None)),
        bid_size=_size(getattr(ticker, "bidSize", None)),
        ask_size=_size(getattr(ticker, "askSize", None)),
        delta=_num(getattr(greeks, "delta", None)) if greeks is not None else None,
        con_id=int(getattr(contract, "conId", 0) or 0) or None,
        iv=_pos(getattr(greeks, "impliedVol", None)) if greeks is not None else None,
    )


def _ready(pairs: list[tuple[Any, Any]]) -> bool:
    """Every ticker that has an ask also has its bid, both sizes and (for options) its delta."""
    for _, t in pairs:
        if _pos(getattr(t, "ask", None)) is None:
            return False
        g = getattr(t, "modelGreeks", None)
        if (
            _pos(getattr(t, "bid", None)) is None
            or _size(getattr(t, "bidSize", None)) is None
            or _size(getattr(t, "askSize", None)) is None
            or g is None
            or _num(getattr(g, "delta", None)) is None
        ):
            return False
    return True


def _ready_fn(pairs: list[tuple[Any, Any]]) -> Callable[[], bool]:
    """A predicate bound to this chunk (a lambda in the chunk loop trips ruff B023)."""
    return lambda: _ready(pairs)


async def _wait(ready: Callable[[], bool], timeout: float) -> None:
    """Poll until *ready()*, bounded by poll count so a patched sleep cannot spin."""
    for _ in range(max(1, int(timeout / _POLL_SECONDS))):
        if ready():
            return
        await asyncio.sleep(_POLL_SECONDS)


def _cancel(ib: IB, contract: Any) -> None:
    try:
        ib.cancelMktData(contract)
    except Exception:
        log.debug("hedge capture: cancelMktData failed for %s", getattr(contract, "conId", ""))


async def _spot(ib: IB, underlying: Any) -> float | None:
    """The underlying's last print (else the mid of a two-sided quote), one subscription."""
    t = req_fresh_mkt_data(ib, underlying, "", False, False)
    try:

        def have() -> bool:
            return _pos(getattr(t, "last", None)) is not None or (
                _pos(getattr(t, "bid", None)) is not None
                and _pos(getattr(t, "ask", None)) is not None
            )

        await _wait(have, _SPOT_TIMEOUT_SECONDS)
        last = _pos(getattr(t, "last", None))
        if last is not None:
            return last
        bid, ask = _pos(getattr(t, "bid", None)), _pos(getattr(t, "ask", None))
        return (bid + ask) / 2.0 if bid is not None and ask is not None else None
    finally:
        _cancel(ib, underlying)


async def quote_contracts(ib: IB, contracts: list[Any], *, max_lines: int) -> list[HedgeQuote]:
    """A ``HedgeQuote`` per qualified contract, in order, in chunks of at most *max_lines* (never
    over 10), each cancelled before the next chunk opens."""
    batch = max(1, min(10, max_lines))
    out: list[HedgeQuote] = []
    for i in range(0, len(contracts), batch):
        chunk = contracts[i : i + batch]
        pairs: list[tuple[Any, Any]] = []
        try:
            for c in chunk:
                pairs.append((c, req_fresh_mkt_data(ib, c, "", False, False)))
            await _wait(_ready_fn(pairs), _CHUNK_TIMEOUT_SECONDS)
            out.extend(to_quote(c, t) for c, t in pairs)
        finally:
            for c, _ in pairs:
                _cancel(ib, c)
    return out


def _pick_chain(params: list[Any], trading_class: str) -> Any | None:
    matches = [p for p in params if p.tradingClass == trading_class and p.expirations]
    if not matches:
        return None
    return max(matches, key=lambda p: (p.exchange == "SMART", len(p.expirations), len(p.strikes)))


def underlying_contract(name: str, icfg: HedgeInstrumentCfg) -> Any:
    if icfg.sec_type == "STK":
        return Stock(name, icfg.exchange, "USD")
    return Index(name, icfg.exchange, "USD")


def _records(
    instrument: str,
    items: list[HedgeMenuItem],
    default: HedgeMenuItem | None,
    spot: float,
    captured_at: datetime,
    needed: int,
) -> list[store.QuoteRecord]:
    session = captured_at.astimezone(_ET).date()
    out: list[store.QuoteRecord] = []
    for it in items:
        for leg, q in it.legs:
            out.append(
                store.QuoteRecord(
                    captured_at=captured_at,
                    session_date=session,
                    instrument=instrument,
                    item_key=it.item_key,
                    leg=leg,
                    is_default=default is not None and it.item_key == default.item_key,
                    con_id=q.con_id,
                    strike=q.strike,
                    right=q.right,
                    expiry=q.expiry,
                    spot=spot,
                    bid=q.bid,
                    ask=q.ask,
                    bid_size=q.bid_size,
                    ask_size=q.ask_size,
                    mid=q.mid,
                    delta=q.delta,
                    needed_contracts=needed,
                    iv=q.iv,
                )
            )
    return out


@dataclass(frozen=True)
class Funnel:
    """What survived each stage of one instrument's capture, in order. ``stage`` names the first
    count that is zero (``_STAGES``), or ``ok`` when none is."""

    expiries_in_window: int  # listed expiries inside the DTE window
    wanted: int  # contracts the menu asked to have quoted
    qualified: int
    with_ask: int
    two_sided: int  # a bid and an ask
    with_delta: int
    delta_in_band: int  # |delta| inside the long leg's band
    items: int  # menu items built
    priced: int  # items with a debit (every leg two-sided)
    stage: str


# The stage a capture takes when that count is the first zero, in the order of ``Funnel``'s counts.
_STAGES: tuple[str, ...] = (
    "no_expiry",
    "nothing_wanted",
    "none_qualified",
    "no_ask",
    "none_two_sided",
    "no_delta",
    "delta_out_of_band",
    "no_item",
    "none_priced",
)


def funnel_of(
    wanted: int,
    qualified: int,
    quotes: list[HedgeQuote],
    items: list[HedgeMenuItem],
    cfg: HedgeCfg,
    expiries: int,
) -> Funnel:
    """Count one capture's stages (pure). The delta counts are over every quote, two-sided or not,
    because ``build_menu`` needs a long leg's delta and not its price; the band is its own
    (``long_delta``, never under 0.15)."""
    lo, hi = cfg.long_delta
    deltas = [abs(q.delta) for q in quotes if q.delta is not None]
    with_ask = sum(1 for q in quotes if q.ask is not None)
    two_sided = sum(1 for q in quotes if q.mid is not None)
    in_band = sum(1 for d in deltas if lo - 1e-9 <= d <= hi + 1e-9 and d >= 0.15 - 1e-9)
    priced = sum(1 for it in items if it.debit is not None)
    counts = (
        expiries,
        wanted,
        qualified,
        with_ask,
        two_sided,
        len(deltas),
        in_band,
        len(items),
        priced,
    )
    stage = next((name for name, n in zip(_STAGES, counts, strict=True) if n == 0), "ok")
    return Funnel(*counts, stage=stage)


def load_funnels() -> dict[str, dict[str, Any]]:
    """The last stored funnel per instrument (its counts, ``stage`` and ``captured_at``); empty
    when none is stored or the stored value cannot be read."""
    try:
        data = json.loads(get_setting(FUNNEL_KEY) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _store_funnel(name: str, funnel: Funnel, now: datetime) -> None:
    """Replace one instrument's stored funnel; the others keep theirs."""
    stored = load_funnels()
    stored[name] = {**asdict(funnel), "captured_at": now.astimezone(UTC).isoformat()}
    set_setting(FUNNEL_KEY, json.dumps(stored))


async def capture_instrument(
    ib: IB, name: str, icfg: HedgeInstrumentCfg, cfg: HedgeCfg, now: datetime
) -> tuple[list[store.QuoteRecord], Funnel]:
    """One instrument's capture: spot, chain, the menu's legs quoted, the menu's rows and the
    stage counts. Raises on a failure (the caller logs it and moves on to the next instrument)."""
    spot, items, funnel = await _menu(ib, name, icfg, cfg, now)
    records = _records(
        name, items, default_item(items, spot), spot, now.astimezone(UTC), store.needed_contracts()
    )
    return records, funnel


async def quote_menu(
    ib: IB, name: str, icfg: HedgeInstrumentCfg, cfg: HedgeCfg, now: datetime
) -> tuple[float, list[HedgeMenuItem]] | None:
    """The instrument's spot and its menu quoted now, for the bridge's buy and roll (Task 36), on
    the hedge's own connection; None on any failure (logged)."""
    try:
        spot, items, _ = await _menu(ib, name, icfg, cfg, now)
        return spot, items
    except Exception:
        log.warning("hedge menu: %s could not be quoted", name, exc_info=True)
        return None


async def _underlying_chain(
    ib: IB, name: str, icfg: HedgeInstrumentCfg
) -> tuple[float, Any, list[date]]:
    """The underlying qualified and its spot, the listed chain of the instrument's trading class
    and that chain's expiries. Raises when any of them cannot be had."""
    und = underlying_contract(name, icfg)
    qualified = await qualify_one_async(ib, und)  # bounded: no answer is "did not qualify"
    if qualified is None or not getattr(und, "conId", 0):
        raise RuntimeError(f"{name}: the underlying did not qualify")
    spot = await _spot(ib, und)
    if spot is None:
        raise RuntimeError(f"{name}: no spot")
    params = await bounded(
        ib.reqSecDefOptParamsAsync(name, "", icfg.sec_type, und.conId),
        timeout=REQUEST_TIMEOUT_SECONDS,
        what=f"{name} option chain parameters",
    )
    if params is None:
        raise RuntimeError(f"{name}: the option chain parameters did not arrive")
    chain = _pick_chain(list(params), icfg.trading_class)
    if chain is None:
        raise RuntimeError(f"{name}: no option chain with tradingClass {icfg.trading_class}")
    expirations = [
        date(int(e[:4]), int(e[4:6]), int(e[6:8])) for e in chain.expirations if len(e) == 8
    ]
    return spot, chain, expirations


async def _menu(
    ib: IB, name: str, icfg: HedgeInstrumentCfg, cfg: HedgeCfg, now: datetime
) -> tuple[float, list[HedgeMenuItem], Funnel]:
    spot, chain, expirations = await _underlying_chain(ib, name, icfg)
    today = now.astimezone(_ET).date()
    wanted = candidate_strikes(chain.strikes, expirations, spot, cfg, today=today)
    if not wanted:
        raise RuntimeError(f"{name}: no expiry in the {list(cfg.dte_window)}-day window")
    contracts = [
        Option(
            name,
            f"{e:%Y%m%d}",
            k,
            "P",
            "SMART",
            multiplier=str(icfg.multiplier),
            tradingClass=icfg.trading_class,
        )
        for e, k in wanted
    ]
    good = await qualify_options_async(ib, contracts, chunk_size=cfg.capture_max_lines)
    quotes = await quote_contracts(ib, list(good), max_lines=cfg.capture_max_lines)
    items = build_menu(quotes, spot, cfg, today=today)
    lo, hi = cfg.dte_window
    in_window = sum(1 for e in set(expirations) if max(lo, cfg.dte_floor) <= (e - today).days <= hi)
    return spot, items, funnel_of(len(wanted), len(good), quotes, items, cfg, in_window)


@dataclass
class CaptureOutcome:
    slot: str
    rows: dict[str, int] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    funnels: dict[str, Funnel] = field(default_factory=dict)
    hp_menu_id: int | None = None  # the stored HP menu's id, when this capture built one


def _put(name: str, icfg: HedgeInstrumentCfg, expiry: date, strike: float) -> Option:
    return Option(
        name,
        f"{expiry:%Y%m%d}",
        strike,
        "P",
        "SMART",
        multiplier=str(icfg.multiplier),
        tradingClass=icfg.trading_class,
    )


def is_last_slot(now: datetime, times: list[str]) -> bool:
    """True when the newest capture time that has passed (ET) is the day's last one: the capture
    that runs it, however late the cycle reached it, is the day's last."""
    passed = [t for t in times if t <= now.astimezone(_ET).strftime("%H:%M")]
    return bool(passed) and max(passed) == max(times)


def _mark_targets(hcfg: HedgeHpCfg, today: date) -> list[tuple[date, float, str]]:
    """The (expiry, strike, leg) contracts HP's marks quote: the legs of its open positions on the
    HP instrument, then the legs of its shadow decisions still above ``exit_dte`` days, newest
    decision first; each contract once, at most ``HP_MARK_MAX``."""
    seen: dict[tuple[date, float], str] = {}
    for h in hedge_view.open_hedges(source="hp") or []:
        if h.instrument != hcfg.instrument or h.contracts <= 0:
            continue
        for leg in h.legs:
            seen.setdefault(
                (leg.expiry, float(leg.strike)), "long" if leg.action == "BUY" else "short"
            )
    menus: dict[int, store.HpMenuRecord | None] = {}
    for d in reversed(
        store.hp_decisions(since=today - timedelta(days=max(hi for _, hi in hcfg.tenors) + 10))
    ):
        if d.status != "shadow":
            continue
        if d.menu_id not in menus:
            menus[d.menu_id] = store.load_hp_menu_by_id(d.menu_id)
        menu = menus[d.menu_id]
        item = next((i for i in menu.items if i.get("letter") == d.letter), None) if menu else None
        if menu is None or item is None or menu.instrument != hcfg.instrument:
            continue
        expiry = date.fromisoformat(str(item["expiry"]))
        if (expiry - today).days <= hcfg.exit_dte:
            continue
        for leg in item["legs"]:
            seen.setdefault(
                (expiry, float(leg["strike"])), "long" if leg["action"] == "BUY" else "short"
            )
    return [(e, k, label) for (e, k), label in seen.items()][:HP_MARK_MAX]


async def _capture_hp_marks(
    ib: IB, cfg: HedgeCfg, icfg: HedgeInstrumentCfg, spot: float, now: datetime
) -> int:
    """HP's mark capture: the legs of its open positions and shadow decisions quoted now, written
    as ``hp-mark`` rows beside the day's captures. The rows written."""
    hcfg = cfg.hp
    session = now.astimezone(_ET).date()
    targets = _mark_targets(hcfg, session)
    if not targets:
        return 0
    labels = {(e, k): label for e, k, label in targets}
    contracts = [_put(hcfg.instrument, icfg, e, k) for e, k, _ in targets]
    good = await qualify_options_async(ib, contracts, chunk_size=cfg.capture_max_lines)
    quotes = await quote_contracts(ib, list(good), max_lines=cfg.capture_max_lines)
    rows = [
        store.QuoteRecord(
            captured_at=now.astimezone(UTC),
            session_date=session,
            instrument=hcfg.instrument,
            item_key=HP_MARK_KEY,
            leg=labels.get((q.expiry, q.strike), "long"),
            is_default=False,
            con_id=q.con_id,
            strike=q.strike,
            right=q.right,
            expiry=q.expiry,
            spot=spot,
            bid=q.bid,
            ask=q.ask,
            bid_size=q.bid_size,
            ask_size=q.ask_size,
            mid=q.mid,
            delta=q.delta,
            iv=q.iv,
        )
        for q in quotes
    ]
    return store.record_capture(rows)


async def capture_hp(ib: IB, now: datetime, cfg: HedgeCfg | None = None) -> int | None:
    """Build and store Claude's paper put budget's menu for the next session (the id of the
    ``hedge_hp_menus`` row), then take the marks of HP's open and shadow legs. One row is written
    even when no item fits a unit, so the brief can say so. None when HP is off. Raises when the
    instrument's spot or chain cannot be had (the caller logs it; the bridge's capture is done)."""
    from src.common.market_hours import next_session
    from src.storage import hp_state, run_boundary

    cfg = cfg or get_hedge_cfg()
    hcfg = cfg.hp
    if not hcfg.enabled:
        return None
    icfg = cfg.instruments.get(hcfg.instrument)
    if icfg is None:
        raise RuntimeError(f"hp: {hcfg.instrument} is not a configured hedge instrument")
    session = now.astimezone(_ET).date()
    send_day = next_session(session)
    spot, chain, expirations = await _underlying_chain(ib, hcfg.instrument, icfg)
    wanted = hp_strikes(chain.strikes, expirations, spot, hcfg, send_day=send_day)
    quotes: list[HedgeQuote] = []
    if wanted:
        contracts = [_put(hcfg.instrument, icfg, e, k) for e, k in wanted]
        good = await qualify_options_async(ib, contracts, chunk_size=cfg.capture_max_lines)
        quotes = await quote_contracts(ib, list(good), max_lines=cfg.capture_max_lines)
    boundary = run_boundary.current()
    unit = hp_state.unit_usd(hcfg, boundary.nlv_usd if boundary is not None else None)
    menu = build_hp_menu(
        quotes, spot, hcfg, send_day=send_day, unit_usd=unit, multiplier=icfg.multiplier
    )
    menu_id = store.record_hp_menu(
        session_date=session,
        send_day=send_day,
        instrument=hcfg.instrument,
        spot=spot,
        unit_usd=unit,
        items=[item_json(m) for m in menu],
        created_at=now,
    )
    log.info(
        "hedge capture: HP menu %d for %s: %d item(s), unit $%.2f",
        menu_id,
        send_day,
        len(menu),
        unit,
    )
    try:
        await _capture_hp_marks(ib, cfg, icfg, spot, now)
    except Exception:  # the marks are the record's; a failure never loses the menu
        log.warning("hedge capture: HP marks failed", exc_info=True)
    return menu_id


async def capture_once(ib: IB, now: datetime, *, cfg: HedgeCfg | None = None) -> CaptureOutcome:
    """Capture every configured instrument at *now*; one instrument's failure never stops the
    next. Writes the rows through ``store.record_capture`` and returns what happened."""
    cfg = cfg or get_hedge_cfg()
    out = CaptureOutcome(slot=now.astimezone(_ET).strftime("%Y-%m-%d %H:%M"))
    for name, icfg in cfg.instruments.items():
        try:
            records, funnel = await capture_instrument(ib, name, icfg, cfg, now)
            out.rows[name] = store.record_capture(records)
            out.funnels[name] = funnel
            try:
                _store_funnel(name, funnel, now)
            except Exception:  # the funnel is a diagnostic: a failed write loses only it
                log.warning("hedge capture: %s funnel not stored", name, exc_info=True)
            log.info(
                "hedge capture: %s funnel %s",
                name,
                " ".join(f"{k}={v}" for k, v in asdict(funnel).items()),
            )
            if not records:
                out.errors[name] = (
                    "the menu was empty (no put in the delta band was quoted)"
                    f" (stage: {funnel.stage})"
                )
        except Exception as exc:
            log.warning("hedge capture: %s failed", name, exc_info=True)
            out.errors[name] = f"{type(exc).__name__}: {exc}"
    if cfg.hp.enabled and is_last_slot(now, cfg.capture_times_et):
        try:
            out.hp_menu_id = await capture_hp(ib, now, cfg)
        except Exception as exc:  # HP's menu never stops what the bridge's capture wrote
            log.warning("hedge capture: the HP menu failed", exc_info=True)
            out.errors["hp"] = f"{type(exc).__name__}: {exc}"
    return out


def due_slot(now: datetime, times: list[str], last: str) -> str | None:
    """The newest capture time that has passed today (ET) and is not the one last attempted, as
    ``"YYYY-MM-DD HH:MM"``; None when nothing is due. A restart late in the session therefore
    runs one capture, never one per missed time."""
    et = now.astimezone(_ET)
    passed = [t for t in times if t <= et.strftime("%H:%M")]
    if not passed:
        return None
    slot = f"{et:%Y-%m-%d} {max(passed)}"
    return None if slot == last else slot


async def run_due_capture(
    ib: IB, now: datetime | None = None, *, scan_running: bool = False
) -> CaptureOutcome | None:
    """Run the capture when a slot is due and no scan holds the chain lines. The slot is marked
    attempted when it runs, so a failed capture is not retried every cycle (the next slot, or
    tomorrow's, is the next sample). Never raises."""
    if scan_running:
        return None
    try:
        cfg = get_hedge_cfg()
        now = now or datetime.now(UTC)
        slot = due_slot(now, cfg.capture_times_et, get_setting(LAST_KEY))
        if slot is None:
            return None
        set_setting(LAST_KEY, slot)
        outcome = await asyncio.wait_for(
            capture_once(ib, now, cfg=cfg), timeout=_RUN_TIMEOUT_SECONDS
        )
        log.info("hedge capture %s: rows=%s errors=%s", slot, outcome.rows, outcome.errors)
        return outcome
    except Exception:
        log.warning("hedge capture failed", exc_info=True)
        return None
