"""Claude's paper put budget, HP: the cycle (Mastermind B2 Task 23; spec §10.7, H13, H14, D29;
plan rulings R-G5, R-G6, R-G7, R-G8).

``run_hp_cycle`` is called once per intraday cycle from ``approval_service``'s loop, after the
bridge's. It **idles in live** (``Config.is_live``), idles with ``hedge.hp.enabled`` false (shipped)
and while a scan runs, and connects (clientId 32, ``ibkr.client_ids.hedge``) only when it has
something to quote, for that cycle alone, then disconnects.

* **Exits are Python's.** A position of HP's at ``exit_dte`` days to expiry or fewer is sold through
  the same executor and gate (no roll: each unit is its own trade).
* **The channel.** The brief names a letter of the day's menu (``hedge_hp_menus``, built by the
  capture at the last slot): Python reads it through ``src/common/plan_view.py`` only, which gives a
  letter of the menu it is shown or ``N``. Python sends in ``send_window_et`` on the send day, or
  within ``amend_send_minutes`` of an amendment that carried a letter: it re-quotes the item's legs
  (``executor.quote_candidate``), recomputes the contract count **downward only**
  (``contracts_now``), runs ``risk_engine.validate_hedge`` with HP's own context at decision time,
  and ``executor.execute_hedge`` runs it again at send time on a fresh quote. Nothing an LLM wrote
  selects a size, a price, a strike or an exit.
* **Shadow.** While the P7 gate is shut (D29) or HP is record-only (its breaker, or never started)
  the decision is recorded ``shadow`` with the gate's reasons and nothing is sent; the record
  (``src/hedge/hp_record.py``) values it from captured quotes. A letter the gate would also have
  refused for a unit, pace, cap or band reason is ``refused``: a real HP would not have bought it.
* **One decision a trigger.** A decision row per menu is read by the next cycle, which does nothing
  more in that window; an amendment that carried a letter after it opens one more.

Every HP order carries ``orderRef = "hedge:claude:<hedge_id>"`` (``hedge_id`` starts ``hp``), written
to ``hedge_orders`` before the order is sent. Deterministic tier: imports no enrichment.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.common import hedge_view, plan_view
from src.common.config import Config, HedgeCfg, HedgeHpCfg, get_config, get_hedge_cfg
from src.common.market_hours import is_rth
from src.common.schemas import (
    HedgeCandidate,
    HedgeContext,
    HedgeLeg,
    HpContext,
    RiskVerdict,
    Verdict,
)
from src.hedge import context as hedge_context
from src.hedge import executor, store
from src.hedge.hp_menu import contracts_for_unit
from src.storage import hp_state

log = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")

Notify = Callable[[str], Awaitable[Any]]
Gate = Callable[[HedgeCandidate], Awaitable[RiskVerdict]]

BREAKER_KEY = "hp_breaker_checked"  # system_settings: the ET day of the last breaker check
# Reasons that leave a letter "shadow" (it would otherwise have passed): the P7 gate, HP's own
# record-only state and the account's breakers (§10.7: a trip demotes HP and the record keeps
# valuing what Claude would have bought).
SHADOW_REASONS = frozenset({"hp_gate_shut", "hp_record_only", "hedge_halted", "hedge_slow_breaker"})


@dataclass
class HpCycle:
    """What one cycle did: ``live`` | ``off`` | ``idle`` | ``scan`` | ``no_client_id`` |
    ``unreadable`` | ``ran`` | ``error``."""

    state: str
    sent: int = 0
    closed: int = 0
    notes: tuple[str, ...] = ()


# --------------------------------------------------------------------------- #
# Pure pieces
# --------------------------------------------------------------------------- #


def contracts_now(
    menu_contracts: int, unit_usd: float, fresh_debit: float | None, multiplier: int
) -> int:
    """The contracts to send after the re-quote: the least of the menu's count and what one unit
    buys at the fresh debit. Downward only: a dearer item lowers it (to zero: nothing is sent),
    a cheaper one never raises it."""
    return max(0, min(int(menu_contracts), contracts_for_unit(unit_usd, fresh_debit, multiplier)))


def _et_day(now: datetime) -> date:
    return now.astimezone(_ET).date()


def _hhmm(now: datetime) -> str:
    return now.astimezone(_ET).strftime("%H:%M")


def in_send_window(now: datetime, window: tuple[str, str]) -> bool:
    return window[0] <= _hhmm(now) <= window[1]


def shadow_or_refused(reasons: list[str]) -> str:
    """``shadow`` when every reason is the gate's, HP's record-only state or an account breaker (the
    order would otherwise have passed), else ``refused``."""
    gated = {"hp_gate_shut", "hp_record_only"} & set(reasons)
    return "shadow" if gated and set(reasons) <= SHADOW_REASONS else "refused"


def build_hp_context(base: HedgeContext, *, today: date, cfg: HedgeCfg) -> HedgeContext:
    """*base* (the bridge's context read now) with HP's own context. Fails closed: an HP never
    started, or whose book cannot be read, is record-only; the P7 gate reads shut unless open."""
    from src.storage import run_boundary, stabilisation

    hcfg = cfg.hp
    state = hp_state.get()
    try:
        boundary = run_boundary.current()
    except Exception:
        log.warning("hp: the run boundary could not be read", exc_info=True)
        boundary = None
    unit = hp_state.unit_usd(hcfg, boundary.nlv_usd if boundary is not None else None)
    buys = hedge_view.hp_buys()
    book = hedge_view.open_hedges(source="hp")
    readable = buys is not None and book is not None
    p7_open = stabilisation.gate_open(today)
    record_only = state.record_only or state.started_on is None or not readable
    open_cost = sum(h.cost for h in book or [])
    if state.started_on is not None and not (p7_open and not record_only):
        # this decision cannot be real: the shadow decisions are the virtual buys, so a letter a
        # real HP could not have bought (no unit, past the pace or the caps) is refused, not
        # recorded as another shadow (F2; pre-registration section 15). A live HP counts only
        # real orders, so virtual units never reduce the real bank.
        virtual, virtual_cost = _virtual_buys(today, hcfg)
        buys = [*(buys or []), *virtual]
        open_cost += virtual_cost
    banked = 0
    if state.started_on is not None and buys is not None:
        banked = hp_state.banked_units(
            state.started_on, today, buys, accrual_days=hcfg.accrual_days, bank_max=hcfg.bank_max
        )
    hp = HpContext(
        p7_open=p7_open,
        record_only=record_only,
        unit_usd=unit,
        units_banked=banked,
        open_at_cost=open_cost,
        buys_this_session=sum(1 for d in buys or [] if d == today),
        buys_last_365=sum(1 for d in buys or [] if today - timedelta(days=365) < d <= today),
    )
    return base.model_copy(update={"hp": hp})


def _virtual_buys(today: date, hcfg: HedgeHpCfg) -> tuple[list[date], float]:
    """The shadow decisions on or before *today* as virtual buys: their ET days, and the open cost
    of those not yet at their exit (a shadow decision's ``debit`` x multiplier x contracts, open
    until its item is ``exit_dte`` days from expiry). A decision whose menu cannot be read still
    counts as a buy (at no cost)."""
    days: list[date] = []
    cost = 0.0
    cfg = get_hedge_cfg()
    for d in store.hp_decisions():
        if d.status != "shadow" or d.session_date > today:
            continue
        days.append(d.session_date)
        menu = store.load_hp_menu_by_id(d.menu_id)
        item = next((i for i in menu.items if i.get("letter") == d.letter), None) if menu else None
        if menu is None or item is None or d.debit is None:
            continue
        try:
            expiry = date.fromisoformat(str(item["expiry"]))
        except (KeyError, ValueError):
            continue
        if (expiry - today).days <= hcfg.exit_dte:
            continue
        icfg = cfg.instruments.get(menu.instrument.upper())
        multiplier = icfg.multiplier if icfg is not None else 100
        cost += float(d.debit) * multiplier * int(d.contracts or 0)
    return days, cost


def candidate_for(
    menu: store.HpMenuRecord, letter: str, contracts: int, now: datetime
) -> HedgeCandidate | None:
    """The opening order for *letter* of *menu*, at the menu's quotes and *contracts*; None when
    the letter is not on the menu. ``hedge_id`` starts ``hp`` and the ref is
    ``hedge:claude:<hedge_id>``; ``dte`` counts to today."""
    item = next((i for i in menu.items if i.get("letter") == letter), None)
    if item is None:
        return None
    today = _et_day(now)
    hid = f"hp{today:%Y%m%d}-{uuid.uuid4().hex[:6]}"
    expiry = date.fromisoformat(str(item["expiry"]))
    legs = [
        HedgeLeg(
            action=leg["action"],
            strike=float(leg["strike"]),
            expiry=expiry,
            con_id=leg.get("con_id"),
            bid=leg.get("bid"),
            ask=leg.get("ask"),
            delta=leg.get("delta"),
            iv=leg.get("iv"),
        )
        for leg in item["legs"]
    ]
    icfg = get_hedge_cfg().instruments.get(menu.instrument.upper())
    multiplier = icfg.multiplier if icfg is not None else 100
    debit = float(item["debit"])
    return HedgeCandidate(
        hedge_id=hid,
        order_ref=f"hedge:claude:{hid}",
        instrument=menu.instrument.upper(),
        kind=item["kind"],
        legs=legs,
        contracts=int(contracts),
        multiplier=multiplier,
        debit=debit,
        max_loss=debit * multiplier * int(contracts),
        spot=menu.spot,
        dte=(expiry - today).days,
        reason="hp_letter",
    )


def close_candidate(h: hedge_view.OpenHedge, contracts: float, reason: str) -> HedgeCandidate:
    """The sale of *contracts* of HP position *h* (its own legs, as opened), ref
    ``hedge:claude:<id>``."""
    cid = f"{h.hedge_id}x{uuid.uuid4().hex[:4]}"
    return HedgeCandidate(
        hedge_id=cid,
        order_ref=f"hedge:claude:{cid}",
        instrument=h.instrument,
        intent="close",
        kind="vertical" if len(h.legs) > 1 else "outright",
        legs=[
            HedgeLeg(
                action="BUY" if leg.action == "BUY" else "SELL",
                right="P" if leg.right == "P" else "C",
                strike=leg.strike,
                expiry=leg.expiry,
                con_id=leg.con_id,
            )
            for leg in h.legs
        ],
        contracts=int(contracts),
        multiplier=h.multiplier,
        debit=0.0,
        closes=h.hedge_id,
        reason=reason,
    )


# --------------------------------------------------------------------------- #
# The cycle
# --------------------------------------------------------------------------- #


async def _default_notify(text: str) -> Any:
    from src.notify.notices import send_notice

    return await send_notice(text)


def _unit_usd(hcfg: HedgeCfg) -> float:
    from src.storage import run_boundary

    try:
        boundary = run_boundary.current()
    except Exception:
        log.warning("hp: the run boundary could not be read", exc_info=True)
        boundary = None
    return hp_state.unit_usd(hcfg.hp, boundary.nlv_usd if boundary is not None else None)


def _breaker_reasons(today: date) -> list[str]:
    """HP's breaker (``hp_record.breaker_reasons``): the reasons it is tripped."""
    from src.hedge import hp_record

    return hp_record.breaker_reasons(today)


async def _breaker_step(today: date, say: Notify, notes: list[str]) -> None:
    """Once per ET session, at HP's first cycle: a tripped breaker sets HP record-only (only
    ``python -m scripts.hp reset`` clears it)."""
    from src.storage.system_settings import get_setting, set_setting

    if get_setting(BREAKER_KEY) == today.isoformat():
        return
    set_setting(BREAKER_KEY, today.isoformat())
    state = hp_state.get()
    if state.started_on is None or state.record_only:
        return
    reasons = _breaker_reasons(today)
    if not reasons:
        return
    why = ", ".join(reasons)
    hp_state.set_record_only(why)
    notes.append(f"breaker:{why}")
    await say(
        f"HP (Claude's paper put budget) is record-only: {why}. Clear it with scripts.hp reset."
    )


class _Run:
    """One cycle's broker side: the connection, the account and, for a buy, the book, each read
    once."""

    def __init__(self, ib: Any, cfg: Config, hcfg: HedgeCfg, today: date) -> None:
        self.ib, self.cfg, self.hcfg, self.today = ib, cfg, hcfg, today
        self._account: Any = None
        self._book: Any = None
        self._book_read = False

    async def account(self) -> Any:
        from src.ibkr.portfolio import get_account_snapshot_async

        if self._account is None:
            self._account = await get_account_snapshot_async(
                self.ib, self.cfg.secrets.ibkr_account or ""
            )
        return self._account

    async def book(self) -> Any:
        if not self._book_read:
            account = await self.account()
            self._book = await hedge_context.book_inputs(self.ib, account.net_liquidation)
            self._book_read = True
        return self._book

    async def context(self, *, opening: bool) -> HedgeContext:
        """The context ``validate_hedge`` reads, read now: the book and the instrument's beta only
        for an opening (the delta cap); a sale needs neither."""
        from src.hedge import sizing

        book = await self.book() if opening else None
        beta = sizing.instrument_beta(book, self.hcfg.hp.instrument) if book is not None else None
        base = await hedge_context.build_context(
            self.ib,
            cfg=self.hcfg,
            now=datetime.now(UTC),
            nlv0=0.0,
            months=0.0,
            book=book,
            instrument_beta=beta,
        )
        return build_hp_context(base, today=self.today, cfg=self.hcfg)

    async def gate(self, cand: HedgeCandidate) -> RiskVerdict:
        """The Rules Engine's check on *cand* under HP's context: decision time and, through
        ``execute_hedge``, again at send time on a fresh quote."""
        return hedge_context.gate(await self.context(opening=cand.intent == "open"), cand)


def _vix_close(hcfg: HedgeCfg) -> float | None:
    try:
        return hedge_context.read_stress(hcfg).vix_close
    except Exception:
        log.warning("hp: the VIX close could not be read", exc_info=True)
        return None


def _recorded(now: datetime, menu_id: int, letter: str, status: str, **kw: Any) -> None:
    """One decision row, dated by the cycle's own clock (the next cycle reads it against the
    amendments' times)."""
    store.record_hp_decision(
        session_date=_et_day(now),
        menu_id=menu_id,
        letter=letter,
        status=status,
        created_at=now,
        **kw,
    )


@dataclass(frozen=True, slots=True)
class _Due:
    menu: store.HpMenuRecord
    letter: str


def _due(now: datetime, today: date, hcfg: HedgeCfg) -> _Due | None:
    """The decision this cycle owes, if any: today's menu, inside the send window or within
    ``amend_send_minutes`` of an amendment that carried a letter, and not yet decided for this
    trigger (a decision row is read by the next cycle; an amendment letter written after it opens
    one more)."""
    hp = hcfg.hp
    menu = store.load_hp_menu(today)
    if menu is None or not is_rth(now):
        return None
    window = in_send_window(now, hp.send_window_et)
    amended = plan_view.hp_amended_since(
        menu.id, now - timedelta(minutes=hp.amend_send_minutes), now
    )
    if not window and not amended:
        return None
    decided = store.hp_decisions(menu_id=menu.id)
    if decided and not plan_view.hp_amended_since(menu.id, decided[-1].created_at, now):
        return None
    letters = {str(i.get("letter")) for i in menu.items}
    return _Due(menu, plan_view.hp_letter(menu.id, letters, now))


async def _decide(run: _Run, due: _Due, now: datetime, say: Notify) -> bool:
    """Re-quote the letter's item, recompute its count downward, gate it, and send it (or record
    why not). One decision row. True when an order went out."""
    menu, letter = due.menu, due.letter
    item = next(i for i in menu.items if i.get("letter") == letter)
    unit = _unit_usd(run.hcfg)
    vix = _vix_close(run.hcfg)
    cand = candidate_for(menu, letter, int(item["contracts"]), now)
    assert cand is not None  # the letter is on the menu: plan_view returned it from these letters
    priced = await executor.quote_candidate(run.ib, cand)
    if priced is None:
        _recorded(
            now,
            menu.id,
            letter,
            "refused",
            reasons=["hedge_no_quote"],
            unit_usd=unit,
            vix_close=vix,
        )
        await say(f"HP: letter {letter} not sent (a leg has no two-sided quote).")
        return False
    n = contracts_now(cand.contracts, unit, priced.debit, priced.multiplier)
    if n < 1:
        _recorded(
            now,
            menu.id,
            letter,
            "refused",
            reasons=["hp_spend"],
            debit=priced.debit,
            unit_usd=unit,
            vix_close=vix,
        )
        await say(f"HP: letter {letter} not sent (one unit no longer buys a whole contract).")
        return False
    sized = priced.model_copy(
        update={"contracts": n, "max_loss": max(0.0, priced.debit) * priced.multiplier * n}
    )
    verdict = await run.gate(sized)
    reasons = list(verdict.reasons)
    common = {"contracts": n, "debit": sized.debit, "unit_usd": unit, "vix_close": vix}
    if verdict.verdict != Verdict.PASS:
        status = shadow_or_refused(reasons)
        _recorded(now, menu.id, letter, status, reasons=reasons, **common)
        await say(
            f"HP: letter {letter} {'recorded in shadow' if status == 'shadow' else 'refused'}: "
            f"{', '.join(reasons)}."
        )
        return False
    # one unit is the most a buy may spend: the chase (to 1.05 x the approved mid) stops at it
    result = await executor.execute_hedge(
        run.ib, sized, gate=run.gate, max_debit=unit / (n * sized.multiplier)
    )
    filled = result.status in ("filled", "partial", "working") and (
        result.filled > 0 or result.status == "working"
    )
    status = "sent" if filled else ("error" if result.status == "error" else "refused")
    _recorded(
        now,
        menu.id,
        letter,
        status,
        reasons=result.reasons or ([] if filled else [result.status]),
        hedge_id=store.position_id(result.cand) if filled else None,
        order_id=result.order_id,
        contracts=int(result.filled) if result.filled else (n if filled else 0),
        debit=sized.debit,  # the re-quoted mid: the record's entry; the fill is in hedge_fills
        unit_usd=unit,
        vix_close=vix,
    )
    await say(
        f"HP: {result.cand.instrument} {result.cand.kind} {result.status} "
        f"{result.filled:g}/{n} (ref {result.cand.order_ref})."
        if filled
        else f"HP: letter {letter} not sent: {', '.join(result.reasons) or result.status}."
    )
    return filled


def _settle(h: hedge_view.OpenHedge, today: date) -> str | None:
    """Book an expired HP position of a cash-settled index at the last captured spot on or before
    its expiry (an estimate: the broker ledger holds the true cash). The line to tell the operator,
    or None when nothing could be booked (logged; tried again next cycle)."""
    from src.hedge.manager import settlement_value

    expiry = h.expiry or today
    spots = [q for q in store.load_quotes(instrument=h.instrument) if q.session_date <= expiry]
    if not spots:
        log.warning("hp: %s expired, but no captured spot to book its settlement", h.hedge_id)
        return None
    spot = spots[-1].spot
    value = settlement_value(h, spot)
    store.record_fill(
        hedge_id=h.hedge_id,
        qty=-h.contracts,
        price=value,
        multiplier=h.multiplier,
        kind="settlement",
    )
    return f"HP {h.hedge_id}: {h.instrument} settled in cash at {spot:,.2f} (estimate)."


async def _exit(run: _Run, h: hedge_view.OpenHedge, say: Notify) -> bool:
    """Sell HP position *h* (at ``exit_dte`` days or fewer): the same executor and gate. True when
    something was sold."""
    ctx = await run.context(opening=False)
    held = ctx.held_contracts.get(h.hedge_id, 0.0)
    if held < 1:
        log.warning("hp: %s is due to be sold but the broker holds none", h.hedge_id)
        return False
    cand = close_candidate(h, held, "exit_dte")
    priced = await executor.quote_candidate(run.ib, cand)
    if priced is None:
        log.info("hp: the sale of %s has no two-sided quote; tried again next cycle", h.hedge_id)
        return False
    verdict = await run.gate(priced)
    if verdict.verdict != Verdict.PASS:
        log.warning("hp: the sale of %s was refused: %s", h.hedge_id, verdict.reasons)
        return False
    result = await executor.execute_hedge(run.ib, priced, gate=run.gate)
    await say(
        f"HP {h.hedge_id}: sale {result.status} {result.filled:g}/{priced.contracts}"
        + (f" @ {result.avg_price:.2f}" if result.avg_price else "")
        + "."
    )
    return result.filled > 0


async def run_hp_cycle(
    cfg: Config | None = None,
    now: datetime | None = None,
    *,
    connect: Callable[[Config], Awaitable[Any]] | None = None,
    notify: Notify | None = None,
    scan_running: bool = False,
) -> HpCycle:
    """One HP cycle. Never raises; idles in live, with ``hedge.hp.enabled`` false and while a scan
    holds the market-data lines."""
    cfg = cfg or get_config()
    if cfg.is_live:
        return HpCycle("live")
    try:
        hcfg = get_hedge_cfg()
        if not hcfg.hp.enabled:
            return HpCycle("off")
        now = now or datetime.now(UTC)
        today = _et_day(now)
        say = notify or _default_notify
        notes: list[str] = []
        await _breaker_step(today, say, notes)
        book = hedge_view.open_hedges(source="hp")
        if book is None:
            log.warning("hp: the hedge book is unreadable; the cycle does nothing")
            return HpCycle("unreadable", notes=tuple(notes))
        if hp_state.get().started_on is None:
            return HpCycle("idle", notes=(*notes, "not_started"))
        exit_by = today + timedelta(days=hcfg.hp.exit_dte)
        exits = [
            h for h in book if h.contracts > 0 and not h.working and (h.expiry or today) <= exit_by
        ]
        due = _due(now, today, hcfg)
        if due is not None and due.letter == "N":
            _recorded(
                now,
                due.menu.id,
                "N",
                "no_buy",
                unit_usd=_unit_usd(hcfg),
                vix_close=_vix_close(hcfg),
            )
            due = None
        from src.common.config import hedge_index_underlyings
        from src.hedge import manager

        # past expiry (strictly: the day itself is still tradeable), as the bridge does: a
        # cash-settled index is booked at the last captured spot, any other instrument is left to a
        # human with a note and no booking
        index = set(hedge_index_underlyings(hcfg))
        for h in [x for x in exits if (x.expiry or today) < today]:
            try:
                if h.instrument in index:
                    if line := _settle(h, today):
                        await say(line)
                else:
                    log.warning("hp: %s is past expiry and not cash-settled: by hand", h.hedge_id)
                    notes.append(f"{h.hedge_id}: past expiry; check it by hand (not booked)")
            except Exception:
                log.exception("hp: the settlement of %s failed", h.hedge_id)
        exits = [h for h in exits if (h.expiry or today) >= today]
        if not exits and due is None:
            return HpCycle("idle", notes=tuple(notes))
        if "hedge" not in cfg.ibkr.client_ids:
            log.warning("hp: ibkr.client_ids.hedge is not set; HP cannot connect")
            return HpCycle("no_client_id", notes=tuple(notes))
        if scan_running:
            return HpCycle("scan", notes=tuple(notes))

        out = HpCycle("ran", notes=tuple(notes))
        ib = await (connect or manager._connect)(cfg)
        try:
            run = _Run(ib, cfg, hcfg, today)
            await executor.resolve_working(ib, today=today)
            for h in exits:
                try:
                    if await _exit(run, h, say):
                        out.closed += 1
                except Exception:
                    log.exception("hp: the exit of %s failed", h.hedge_id)
            if due is not None:
                try:
                    if await _decide(run, due, now, say):
                        out.sent += 1
                except Exception:
                    log.exception("hp: the decision on letter %s failed", due.letter)
                    _recorded(now, due.menu.id, due.letter, "error", reasons=["exception"])
        finally:
            try:
                ib.disconnect()
            except Exception:
                log.debug("hp: disconnect failed", exc_info=True)
        return out
    except Exception:
        log.exception("hp cycle failed")
        return HpCycle("error")
