"""The unintended-position alarm, the pure rule (Mastermind spec §6A P8, lesson L10).

After each intraday cycle the broker's positions are compared with what the books explain:

* ``long_option_unexplained``: a long option no book holds (the hedge book's legs and the spreads
  book's long wings explain theirs);
* ``short_stock``: any negative share count;
* ``size_unexplained``: a short option larger than the wheel's open shorts plus the spreads book's
  on that contract.

Pure: the caller (``run_position_audit``) builds ``Explained`` from ``fills``/``orders``, the hedge
view and the spreads view, and sends each new incident once per ET day.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from sqlalchemy import select

from src.common import hedge_view, spreads_view
from src.common.market_hours import today_et
from src.storage.db import session_scope
from src.storage.models import CandidateRow, FillRow
from src.storage.system_settings import get_setting, set_setting

log = logging.getLogger(__name__)

ContractKey = tuple[str, str, float, date]  # (underlying, "P"/"C", strike, expiry)
IncidentKind = Literal["long_option_unexplained", "short_stock", "size_unexplained"]


@dataclass(frozen=True, slots=True)
class BrokerLine:
    symbol: str
    sec_type: str  # "STK" or "OPT"
    qty: float  # signed: contracts or shares
    right: str | None = None
    strike: float | None = None
    expiry: date | None = None

    def key(self) -> ContractKey | None:
        if (
            self.sec_type != "OPT"
            or self.right is None
            or self.strike is None
            or self.expiry is None
        ):
            return None
        return (
            self.symbol.upper(),
            self.right.upper()[0],
            round(float(self.strike), 4),
            self.expiry,
        )


@dataclass(frozen=True, slots=True)
class Explained:
    wheel_short: Mapping[ContractKey, float] = field(default_factory=dict)  # open contracts, >= 0
    spreads: Mapping[ContractKey, float] = field(default_factory=dict)  # signed contracts
    hedge_long: Mapping[ContractKey, float] = field(default_factory=dict)  # long contracts, >= 0
    # A hedge vertical's short leg (Run 2 foundations Task 20): open contracts, >= 0. Not in the
    # spec's rule, which names only the hedge's longs, but a vertical's short leg is the hedge
    # book's own position and would otherwise alarm every day it is open.
    hedge_short: Mapping[ContractKey, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Incident:
    kind: IncidentKind
    symbol: str
    detail: str
    key: ContractKey | None = None


def audit(lines: list[BrokerLine], explained: Explained) -> list[Incident]:
    out: list[Incident] = []
    for ln in lines:
        if not ln.qty:
            continue
        if ln.sec_type == "STK":
            if ln.qty < 0:
                out.append(Incident("short_stock", ln.symbol.upper(), f"{ln.qty:g} shares"))
            continue
        key = ln.key()
        if key is None:
            continue
        spread = explained.spreads.get(key, 0.0)
        if ln.qty > 0:
            covered = max(0.0, spread) + explained.hedge_long.get(key, 0.0)
            if ln.qty > covered + 1e-9:
                out.append(
                    Incident(
                        "long_option_unexplained",
                        key[0],
                        f"+{ln.qty:g} {key[0]} {key[3]} {key[2]:g}{key[1]}; books explain {covered:g}",
                        key,
                    )
                )
        else:
            covered = (
                explained.wheel_short.get(key, 0.0)
                + max(0.0, -spread)
                + explained.hedge_short.get(key, 0.0)
            )
            if -ln.qty > covered + 1e-9:
                out.append(
                    Incident(
                        "size_unexplained",
                        key[0],
                        f"{ln.qty:g} {key[0]} {key[3]} {key[2]:g}{key[1]}; books explain -{covered:g}",
                        key,
                    )
                )
    return out


# --------------------------------------------------------------------------- the runner


def _expiry_of(raw: Any) -> date | None:
    """A contract's ``lastTradeDateOrContractMonth`` (``YYYYMMDD``) as a date; None for a month-only
    or unparseable value."""
    text = str(raw or "").strip()
    if len(text) < 8 or not text[:8].isdigit():
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def broker_lines(ib: Any) -> list[BrokerLine]:
    """The broker's positions as ``BrokerLine``s, every book included (``ib.positions()``: unlike
    ``get_positions()`` nothing is left out). Only stock and options are audited. This is the one
    place an ``ib_async`` position is converted; nothing raw leaves it."""
    out: list[BrokerLine] = []
    for p in ib.positions():
        c = p.contract
        sec = str(getattr(c, "secType", "") or "").upper()
        symbol = str(getattr(c, "symbol", "") or "")
        if not symbol or not p.position:
            continue
        if sec == "STK":
            out.append(BrokerLine(symbol, "STK", float(p.position)))
        elif sec == "OPT":
            out.append(
                BrokerLine(
                    symbol,
                    "OPT",
                    float(p.position),
                    str(getattr(c, "right", "") or "")[:1].upper() or None,
                    float(getattr(c, "strike", 0.0) or 0.0) or None,
                    _expiry_of(getattr(c, "lastTradeDateOrContractMonth", "")),
                )
            )
    return out


def wheel_short(today: date) -> dict[ContractKey, float]:
    """The wheel's open short contracts from its own fills: per contract (every candidate on it),
    Σ SELL − Σ BUY of ``fills``, the ``reconciliation._net_short_qty`` pattern; a buy-back is filed
    under the candidate that sold the contract. Contracts that expired before *today* are left out;
    a contract net flat or long reads zero and is not listed."""
    with session_scope() as s:
        rows = s.execute(
            select(
                CandidateRow.underlying,
                CandidateRow.right,
                CandidateRow.strike,
                CandidateRow.expiry,
                FillRow.action,
                FillRow.filled_qty,
            )
            .join(FillRow, FillRow.candidate_id == CandidateRow.candidate_id)
            .where(CandidateRow.expiry >= today)
        ).all()
    net: dict[ContractKey, float] = {}
    for underlying, right, strike, expiry, action, qty in rows:
        key = (str(underlying).upper(), str(right).upper()[:1], round(float(strike), 4), expiry)
        sign = -1.0 if (action or "SELL").upper() == "BUY" else 1.0
        net[key] = net.get(key, 0.0) + sign * float(qty or 0.0)
    return {k: v for k, v in net.items() if v > 1e-9}


def explained_books(today: date) -> Explained:
    """What the books explain: the wheel's open shorts, the hedge book's legs and the spreads book's
    legs. **Raises** when the hedge or the spreads book cannot be read: an audit that cannot tell
    what those books hold would raise a false alarm on every hedge long, so ``run_position_audit``
    skips the cycle (logged) rather than guess."""
    hedges = hedge_view.open_hedges()
    legs = spreads_view.open_legs()
    if hedges is None:
        raise RuntimeError("the hedge book could not be read")
    if legs is None:
        raise RuntimeError("the spreads book could not be read")
    hedge_long: dict[ContractKey, float] = {}
    hedge_short: dict[ContractKey, float] = {}
    for h in hedges:
        for leg in h.legs:
            key = (
                h.instrument.upper(),
                leg.right.upper()[:1],
                round(float(leg.strike), 4),
                leg.expiry,
            )
            book = hedge_long if leg.action.upper() == "BUY" else hedge_short
            book[key] = book.get(key, 0.0) + h.contracts
    spreads: dict[ContractKey, float] = {}
    for sl in legs:
        key = (sl.underlying.upper(), sl.right.upper()[:1], round(float(sl.strike), 4), sl.expiry)
        spreads[key] = spreads.get(key, 0.0) + sl.qty
    return Explained(
        wheel_short=wheel_short(today),
        spreads=spreads,
        hedge_long=hedge_long,
        hedge_short=hedge_short,
    )


def _incident_id(inc: Incident) -> str:
    if inc.key is None:
        return f"{inc.kind}|{inc.symbol}"
    u, right, strike, expiry = inc.key
    return f"{inc.kind}|{u}|{right}|{strike:g}|{expiry.isoformat()}"


def _seen_key(day: date) -> str:
    return f"position_audit_seen:{day.isoformat()}"


def _seen(day: date) -> set[str]:
    raw = get_setting(_seen_key(day), "")
    try:
        data = json.loads(raw) if raw else []
    except ValueError:
        return set()
    return {str(x) for x in data} if isinstance(data, list) else set()


def message(inc: Incident) -> str:
    detail = inc.detail if inc.key is not None else f"{inc.symbol} {inc.detail}"
    return f"⚠ Position the books do not explain: {detail}. Check TWS; nothing was changed."


async def run_position_audit(
    ib: Any, bot: Any, chat_id: str, *, today: date | None = None
) -> list[Incident]:
    """Audit the broker's positions against the books and send each **new** incident once per ET day
    per ``(kind, contract)`` to the main chat (R-D6); returns the incidents sent. A send that fails
    is not recorded, so the next cycle tries again. It reads and alerts only: it places, cancels and
    changes nothing. **Never raises**: a failure (a broker that cannot say, a book that cannot be
    read) is logged and the cycle skipped."""
    try:
        day = today or today_et()
        lines = await asyncio.to_thread(broker_lines, ib)
        explained = await asyncio.to_thread(explained_books, day)
        incidents = audit(lines, explained)
        if not incidents:
            return []
        seen = await asyncio.to_thread(_seen, day)
        sent: list[Incident] = []
        for inc in incidents:
            ident = _incident_id(inc)
            if ident in seen:
                continue
            try:
                await bot.send_message(chat_id=chat_id, text=message(inc))
            except Exception:
                log.exception("position audit: the alarm for %s was not sent", ident)
                continue
            seen.add(ident)
            sent.append(inc)
            log.warning("position audit: %s", inc.detail)
        if sent:
            await asyncio.to_thread(set_setting, _seen_key(day), json.dumps(sorted(seen)))
        return sent
    except Exception:
        log.exception("position audit failed")
        return []
