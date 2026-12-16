"""Portfolio & account readers built on a live ib_async.IB connection.

Converts raw ib_async objects into the typed schemas the rest of the system uses.
Phase 1 extends this (Greeks enrichment, margin detail); Phase 0 needs positions
and an account snapshot for the healthcheck.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date

from ib_async import IB, AccountValue

from src.common.books import attribute, is_hedge_underlying, is_spreads_underlying
from src.common.config import get_config
from src.common.logging import get_logger
from src.common.schemas import AccountSnapshot, OptionRight, PositionSnapshot
from src.ibkr.contracts import REQUEST_TIMEOUT_SECONDS

log = get_logger(__name__)


def _safe_num(val: object) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN check


async def enrich_positions_with_greeks_async(
    ib: IB, positions: list[PositionSnapshot]
) -> list[PositionSnapshot]:
    """Populate `.delta` on every option position in-place from live model greeks.

    `get_positions` returns positions without greeks (the portfolio feed carries none), so
    any consumer that needs net-delta exposure (the EOD report) must enrich first — otherwise
    delta is always None and net delta reads 0. Best-effort: positions whose greeks don't
    stream in time keep delta=None. Runs on the ib_async loop thread.

    Contracts are qualified before subscribing (fixed 2026-09-11): ``build_option`` returns
    an unqualified ``Option`` (``conId=0``), and ib_async's ``Contract.__hash__`` refuses to
    hash a contract with no ``conId`` — ``reqMktData`` hashes it internally
    (``Wrapper.startTicker``) before any network call, so every subscription raised
    ``ValueError`` immediately, silently caught below, and this function's ``delta`` output
    was always empty. Same qualify-then-subscribe order every other ``reqMktData`` call site
    in this codebase already uses (``executor._fetch_quote``, ``roll_executor._fetch_leg``,
    ``profit_take._quote_short``).
    """
    from typing import Any

    from src.ibkr.contracts import build_option, qualify_options_async
    from src.ibkr.market_data import req_fresh_mkt_data

    opt_positions = [
        p
        for p in positions
        if p.sec_type == "OPT" and p.strike and p.expiry and p.right is not None
    ]
    if not opt_positions:
        return positions

    pairs: list[tuple[PositionSnapshot, Any]] = []
    for p in opt_positions:
        # Re-checked for the type-narrower; the comprehension above already guarantees these.
        if p.strike is None or p.expiry is None or p.right is None:
            continue
        pairs.append((p, build_option(p.underlying or p.symbol, p.expiry, p.strike, p.right.value)))

    # Qualifies in place — a successfully-qualified contract's own `.conId` is populated on
    # the same object already held in `pairs`, so no correlation with the return value is
    # needed below.
    await qualify_options_async(ib, [c for _, c in pairs])

    wait = get_config().market_data.quote_sleep_seconds
    subscribed: list[tuple[PositionSnapshot, Any, Any]] = []
    for p, contract in pairs:
        if not getattr(contract, "conId", None):
            log.warning("greeks enrich: could not qualify contract for %s", p.symbol)
            continue
        try:
            ticker = req_fresh_mkt_data(ib, contract, "", False, False)
            subscribed.append((p, ticker, contract))
        except Exception:
            log.exception("greeks enrich: reqMktData failed for %s", p.symbol)

    # Give model greeks a moment to populate, then read + cancel.
    await asyncio.sleep(max(wait, 2.0))
    for p, ticker, contract in subscribed:
        greeks = getattr(ticker, "modelGreeks", None)
        if greeks is not None:
            p.delta = _safe_num(getattr(greeks, "delta", None))
        try:
            ib.cancelMktData(contract)
        except Exception:
            pass
    log.info("greeks enrich: updated delta on %d option position(s)", len(subscribed))
    return positions


def _parse_expiry(yyyymmdd: str) -> date | None:
    if not yyyymmdd:
        return None
    try:
        return date(int(yyyymmdd[0:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))
    except (ValueError, IndexError):
        return None


def _les_etfs_held(stock: list[PositionSnapshot]) -> set[str]:
    """The held stock names that an LES order can buy (``regime.leveraged_entry.governing``)."""
    from src.common.config import get_regime_cfg

    etfs = {k.upper() for k in get_regime_cfg().leveraged_entry.governing}
    return {(p.underlying or p.symbol).upper() for p in stock} & etfs


def _les_counts(stock: list[PositionSnapshot]) -> dict[str, float] | None:
    """The LES book's shares of the held LES ETFs (``wheel_shares.les_shares``), ``{}`` when no
    LES ETF is held (no read at all), None when the ledger cannot be read."""
    held = _les_etfs_held(stock)
    if not held:
        return {}
    try:
        from src.storage.wheel_shares import les_shares

        return {s: q for s, q in les_shares(sorted(held)).items() if q > 1e-9}
    except Exception:
        log.warning("LES share count unreadable: LES ETFs read fail-closed", exc_info=True)
        return None


def wheel_view(positions: list[PositionSnapshot]) -> list[PositionSnapshot]:
    """The wheel's own share of every stock position the value book may share (spec §9.2).

    With value.db readable, only names the value book holds or is buying change: each becomes
    ``min(W, broker - V claimed)`` shares (never below zero), at the wheel's own average cost from
    the ledger, so a race in which a value fill lands first makes the wheel see fewer shares, never
    more, and a value purchase never moves the wheel's covered-call strike floor. With value.db
    unreadable the stock positions in scope are checked against W and kept only where the broker
    agrees (no covered call on unexplained shares); scope is every name while the book is on, and
    while it is off only the names in ``data/value_keep_fresh.json`` (the value process's held and
    shadow names; a missing file means the book never ran: none; an unreadable one: every name).
    A name left with no wheel share is no longer a wheel line, but the shares the books cannot
    explain (``Attribution.risk_only``) come back as one extra ``risk_only=True`` line at the
    broker's own cost: they count in every risk measure and back no covered call and no sale
    (audit A10-F01, ruling R-10). In live the value book does not run: untouched.
    """
    from src.common.value_keep_fresh import read_keep_fresh_checked
    from src.common.value_view import read_book
    from src.storage.wheel_shares import wheel_shares

    cfg = get_config()
    stock = [p for p in positions if p.sec_type == "STK" and p.position]
    if not stock or cfg.is_live:
        return positions
    les = _les_counts(stock)
    book = read_book()
    scope: set[str] | None = None  # None: every name is in scope when value.db is unreadable
    if book is None and not cfg.value.book.enabled:
        listed = read_keep_fresh_checked()
        scope = None if listed is None else set(listed)
    shared = {
        (p.underlying or p.symbol).upper()
        for p in stock
        if (
            (scope is None or (p.underlying or p.symbol).upper() in scope)
            if book is None
            else book.holding(p.underlying or p.symbol).claimed > 0
            or book.holding(p.underlying or p.symbol).pending_sell > 0
        )
    }
    # The LES share book (risk-envelope Task 32a): every name with LES shares is attributed, so
    # the wheel sees min(W, broker - V claimed - L). An LES count that cannot be read puts every
    # held LES ETF in scope with no LES shares known: the wheel keeps W only where the broker
    # agrees with it (fail closed: no covered call on shares that may be LES shares).
    shared |= set(les) if les is not None else _les_etfs_held(stock)
    if not shared:
        return positions
    les = les or {}
    w = wheel_shares(sorted(shared))
    out: list[PositionSnapshot] = []
    for p in positions:
        sym = (p.underlying or p.symbol).upper()
        if p.sec_type != "STK" or sym not in shared:
            out.append(p)
            continue
        att = attribute(
            p.position,
            w[sym].shares,
            None if book is None else book.holding(sym),
            les=les.get(sym, 0.0),
        )
        if att.unexplained:
            log.warning(
                "value attribution %s: broker %.0f, wheel %.0f, value %.0f: the wheel uses %.0f, "
                "%.0f count as risk only",
                sym,
                att.broker,
                att.wheel,
                att.value_filled,
                att.wheel_view,
                att.risk_only,
            )
        if att.wheel_view > 0:
            ratio = att.wheel_view / p.position
            out.append(
                p.model_copy(
                    update={
                        "position": att.wheel_view,
                        "avg_cost": w[sym].avg_cost if w[sym].avg_cost is not None else p.avg_cost,
                        "market_value": None if p.market_value is None else p.market_value * ratio,
                        "unrealized_pnl": None
                        if p.unrealized_pnl is None
                        else p.unrealized_pnl * ratio,
                    }
                )
            )
        if att.risk_only > 0:
            # Shares the broker holds and no book explains yet (audit A10-F01, R-10): they leave
            # nothing out of the risk measures, and no seller or call writer may touch them.
            ratio = min(1.0, att.risk_only / p.position)
            out.append(
                p.model_copy(
                    update={
                        "position": att.risk_only,
                        "market_value": None if p.market_value is None else p.market_value * ratio,
                        "unrealized_pnl": None
                        if p.unrealized_pnl is None
                        else p.unrealized_pnl * ratio,
                        "risk_only": True,
                    }
                )
            )
    return out


def get_positions(
    ib: IB,
    *,
    include_spreads: bool = False,
    include_value: bool = False,
    include_hedge: bool = False,
) -> list[PositionSnapshot]:
    """Snapshot current positions (stocks and options) as typed objects.

    The daily credit-spread system trades in this same account. Its contracts
    (``config/spreads.yaml → book_underlyings``) are dropped by default, so no wheel consumer —
    the intraday monitor, profit-take, rolls, the scan's budget seeding, the approval re-gate,
    the EOD report — ever alerts on, sizes against, or closes a spread leg. Pass
    ``include_spreads=True`` only for an account-truth view (``scripts/healthcheck.py``).

    Stock the value book holds is likewise taken out (``wheel_view``, spec §9.2): the wheel sees
    only its own shares. ``include_value=True`` is the account-truth view (the healthcheck, and the
    value process, which reconciles both books itself).

    The hedge book's contracts (risk-envelope Task 33, H9) are dropped too: by underlying for an
    index only it trades (XND, ``books.is_hedge_underlying``) and by ``conId`` through
    ``src/common/hedge_view.py`` for a QQQ hedge, so no wheel monitor, budget or exit ever sees a
    hedge leg. ``include_hedge=True`` is the account-truth view (the healthcheck, the hedge
    manager). An unreadable hedge book drops only by underlying (logged): a QQQ long put left in
    is a long option, which every wheel monitor and the envelope's gross measures skip anyway.
    """
    out: list[PositionSnapshot] = []
    skipped = 0
    hedge_ids: frozenset[int] = frozenset()
    if not include_hedge:
        from src.common.hedge_view import hedge_con_ids

        found = hedge_con_ids()
        if found is None:
            log.warning("get_positions: the hedge book is unreadable; dropping XND only")
        else:
            hedge_ids = found
    for item in ib.portfolio():
        c = item.contract
        if not include_spreads and is_spreads_underlying(c.symbol):
            skipped += 1
            continue
        if not include_hedge and (
            is_hedge_underlying(c.symbol) or int(getattr(c, "conId", 0) or 0) in hedge_ids
        ):
            skipped += 1
            continue
        right = None
        strike = None
        expiry = None
        underlying = c.symbol
        if c.secType == "OPT":
            right = OptionRight.CALL if c.right.upper().startswith("C") else OptionRight.PUT
            strike = c.strike
            expiry = _parse_expiry(c.lastTradeDateOrContractMonth)
        out.append(
            PositionSnapshot(
                symbol=c.localSymbol or c.symbol,
                sec_type=c.secType,
                position=item.position,
                avg_cost=item.averageCost,
                market_price=item.marketPrice or None,
                market_value=item.marketValue or None,
                unrealized_pnl=item.unrealizedPNL or None,
                right=right,
                strike=strike,
                expiry=expiry,
                underlying=underlying,
                con_id=int(c.conId) if getattr(c, "conId", 0) else None,
            )
        )
    log.info("Fetched %d portfolio positions (%d spreads/hedge-book skipped)", len(out), skipped)
    return out if include_value else wheel_view(out)


# The account stream's USD exchange rate (base-currency units per USD). A plain account-update
# stream sends ``ExchangeRate``; the SGD-base paper account sends it only as
# ``$LEDGER-ExchangeRate`` (seen live 2026-10-09).
_FX_TAGS = frozenset({"ExchangeRate", "$LEDGER-ExchangeRate"})
# Last USD rate this process saw, per account — stands in when the stream briefly has none.
_LAST_USD_RATE: dict[str, float] = {}


class AccountCurrencyError(RuntimeError):
    """A non-USD account summary with no USD exchange rate to convert it by."""


def _usd_rate(ib: IB, account: str) -> float | None:
    for v in ib.accountValues(account):
        if getattr(v, "account", account) != account:
            continue
        rate = _safe_num(v.value) if v.tag in _FX_TAGS and v.currency == "USD" else None
        if rate is not None and rate > 0:
            _LAST_USD_RATE[account] = rate
            return rate
    return _LAST_USD_RATE.get(account)


def _build_account_snapshot(
    ib: IB, account: str, summary: Sequence[AccountValue]
) -> AccountSnapshot:
    """Every figure in USD. ``accountSummary`` reports in the account's base currency (SGD
    here), while strikes, premiums and collateral are USD — so a non-USD base is converted by
    the account stream's USD exchange rate. Without one this raises rather than pass a base
    figure off as USD; every caller already skips its pass on a snapshot failure."""
    rows = {row.tag: row.value for row in summary}
    currencies = {row.currency for row in summary if row.tag == "NetLiquidation"}
    base = next(iter(currencies), "USD") or "USD"
    rate = 1.0
    if base != "USD":
        found = _usd_rate(ib, account)
        if found is None:
            raise AccountCurrencyError(
                f"account {account} reports in {base} and no USD exchange rate is available"
            )
        rate = found

    def f(tag: str) -> float:
        try:
            return float(str(rows.get(tag) or 0.0)) / rate
        except (TypeError, ValueError):
            return 0.0

    snap = AccountSnapshot(
        account=account,
        net_liquidation=f("NetLiquidation"),
        total_cash=f("TotalCashValue"),
        # AvailableFunds = equity minus initial margin requirements, not the 2–4× leveraged
        # BuyingPower tag which would overstate available capital for margin accounts.
        buying_power=f("AvailableFunds"),
        maintenance_margin=f("MaintMarginReq"),
        excess_liquidity=f("ExcessLiquidity"),
    )
    # DEBUG and no account id (audit O4-F10): this line ran on every fetch and was excerpted
    # into the public run evidence.
    log.debug(
        "Account snapshot — NetLiq=%.2f AvailFunds=%.2f ExcessLiq=%.2f USD%s",
        snap.net_liquidation,
        snap.buying_power,
        snap.excess_liquidity,
        f" (from {base} at {rate:g} {base}/USD)" if base != "USD" else "",
    )
    return snap


async def get_account_snapshot_async(ib: IB, account: str) -> AccountSnapshot:
    """Pull key account values into a typed USD snapshot (async — use inside an event loop)."""
    # Bounded (audit O4-F05): a Gateway that never answers raises like any other snapshot
    # failure, which every caller already treats as "skip this pass".
    summary = await asyncio.wait_for(
        ib.accountSummaryAsync(account), timeout=REQUEST_TIMEOUT_SECONDS
    )
    return _build_account_snapshot(ib, account, summary)


def get_account_snapshot(ib: IB, account: str) -> AccountSnapshot:
    """Pull key account values into a typed USD snapshot (sync — only for standalone scripts)."""
    return _build_account_snapshot(ib, account, ib.accountSummary(account))
