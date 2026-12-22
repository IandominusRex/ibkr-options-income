"""ONE-SHOT EOD orchestrator: P&L + what changed + watchlist + Claude journal.

Steps:
  1. Connect to IBKR (clientId 11)
  2. Fetch positions + account snapshot
  3. Read today's fills for realized P&L
  4. Load the previous session's close as the delta baseline (eod_facts.load_baseline)
  5. Build EODSummary
  6. Call Claude for a narrative (best-effort; falls back gracefully)
  7. Write JournalRow to DB
  8. Send Telegram summary
  9. Disconnect

Usage:
    python -m scripts.run_eod
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.claude.eval.assignment import assigned_shorts
from src.claude.eval.episodes import record_episodes, resolve_episodes
from src.claude.eval.reconcile import reconcile
from src.claude.eval.sizing_counterfactual import resolve_actions
from src.claude.runner import write_journal_narrative
from src.common.config import get_config
from src.common.market_hours import is_trading_day, previous_session, today_et
from src.common.market_hours import next_session as next_trading_session
from src.common.schemas import (
    AccountSnapshot,
    EODDecision,
    EODSummary,
    EODTrade,
    EODWatch,
    OptionRight,
    PositionSnapshot,
    VerdictOutcome,
)
from src.common.universe import effective_universe
from src.ibkr.connection import IBKRConnection, suppress_account_summary_on_reconnect
from src.ibkr.portfolio import (
    enrich_positions_with_greeks_async,
    get_account_snapshot_async,
    get_positions,
)
from src.notify.formatters import format_eod_summary
from src.notify.robust_bot import RobustBot as Bot
from src.orchestrator.eod_facts import (
    Baseline,
    assignment_trades,
    load_baseline,
    movers,
    todays_decisions,
    todays_trades,
    watch_items,
)
from src.storage.campaigns import (
    close_flat_campaigns,
    has_wheel_holdings,
    mark_assignments_from_ledger,
    mark_campaign_assigned,
)
from src.storage.db import init_db, session_scope
from src.storage.models import FillRow, JournalRow
from src.storage.portfolio_snapshots import load_latest_portfolio_snapshot
from src.storage.positions import load_latest_position_snapshot, save_position_snapshot
from src.storage.system_settings import EOD_COMPLETED_KEY, get_setting, set_setting

logger = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")


def _today_et() -> date:
    """The current market-timezone (ET) calendar date.

    The journal is keyed on the ET trading day, so every date used to *write* a JournalRow must
    match the date used to *read* one back. The local wall-clock date can differ from ET (the EOD
    run typically fires next-morning local in UTC+8), so using `date.today()` to key the row while
    reading by ET silently breaks the yesterday→today baseline lookup — the unrealized Δ then
    collapses to the full unrealized value every day. Always anchor on ET.
    """
    return today_et()


def missed_sessions(last_completed: date | None, today: date) -> list[date]:
    """The trading sessions strictly between *last_completed* (the ET day of the last EOD that
    ran to its end) and *today*, oldest first.

    Weekends and market holidays are skipped (``src.common.market_hours``), so a Friday EOD that
    ran and a Monday run miss nothing. None when no EOD ever completed (nothing to measure the
    gap against). The EOD run uses it to back-fill what a killed or skipped run lost (R-11,
    2026-12-16: the runs of 10 and 11 Dec were killed and nothing ever re-recorded them)."""
    if last_completed is None or last_completed >= today:
        return []
    out: list[date] = []
    d = last_completed + timedelta(days=1)
    while d < today:
        if is_trading_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


EPISODE_LOOKBACK_SESSIONS = 5  # week review MM-5: how far back each EOD re-records episodes


def last_sessions(today: date, count: int = EPISODE_LOOKBACK_SESSIONS) -> list[date]:
    """The *count* trading sessions strictly before *today*, newest first (``previous_session``
    walked *count* times, so weekends and market holidays are skipped)."""
    out: list[date] = []
    cur = today
    for _ in range(count):
        cur = previous_session(cur)
        out.append(cur)
    return out


def _last_completed_day() -> date | None:
    """The ET day of the last ``eod_completed`` heartbeat, or None when it is missing or
    unreadable."""
    raw = get_setting(EOD_COMPLETED_KEY)
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(_ET).date()


def _missed_line(missed: list[date]) -> str:
    """The EOD message's line naming the sessions caught up."""
    names = ", ".join(d.strftime("%a %d %b") for d in missed)
    return (
        f"Missed session(s) caught up: {names}. IV bars and decision episodes were back-filled; "
        "mandate, canary and gate rows for those days are not reconstructed."
    )


# Per-request cap for the EOD IV backfill. ib_async's default reqHistoricalData timeout is ~60s;
# when IBKR's historical-data farm (HMDS) is down for a session, *every* symbol times out, turning
# a 2-minute EOD into a ~1-hour hang that blocks the (data-independent) P&L summary and Telegram
# send. We fail each request fast and trip a circuit breaker after a run of consecutive failures —
# a dead farm fails the same way for all symbols, so there is nothing to gain by grinding on.
_IV_REQUEST_TIMEOUT_S = 8.0
_IV_MAX_CONSECUTIVE_FAILURES = 5

# Hard cap on the account-summary fetch. Evidence (2026-09-29): during IBKR's nightly reset
# window the fetch looped on Error 322 ("Maximum number of account summary requests exceeded")
# through Gateway's 1100/1102 connectivity flaps for ~4 hours, blocking the whole EOD run
# (positions, P&L, and the Telegram send never ran). On timeout we fall back to the last
# `portfolio_snapshots` row instead of hanging — a stale account snapshot is still useful for
# the P&L narrative.
_ACCOUNT_SUMMARY_TIMEOUT_S = 120.0


def _compute_realized_pnl(today: date) -> tuple[float, int, list[int]]:
    """Return (premium_cashflow, fill_count, fill_ids) for the option fills on the *ET* trading day.

    This is the net option premium **cashflow** for the day — credits from sells minus
    debits from buys (e.g. a buy-to-close) — NOT a full realized-P&L that pairs opens with
    closes. For an income desk that only opens short premium it equals premium collected;
    signing by `action` keeps it correct the moment a closing buy is recorded so a roll's
    debit no longer reads as a gain.

    `today` is interpreted as a market-timezone (ET) calendar date. The day window is built
    at ET midnight and converted to UTC so it lines up with how fills are stored (UTC).
    This avoids the local-vs-UTC midnight gap that previously zeroed out P&L when the report
    ran between local midnight and the UTC-date rollover (e.g. early morning in UTC+8).
    """
    next_day = today + timedelta(days=1)
    today_start = datetime(today.year, today.month, today.day, tzinfo=_ET).astimezone(UTC)
    tomorrow_start = datetime(next_day.year, next_day.month, next_day.day, tzinfo=_ET).astimezone(
        UTC
    )
    with session_scope() as session:
        fills = (
            session.query(FillRow)
            .filter(FillRow.filled_at >= today_start, FillRow.filled_at < tomorrow_start)
            .all()
        )
        # SELL = credit (+), BUY = debit (−). Legacy/unset rows default to SELL.
        realized = sum(
            (-1.0 if (f.action or "SELL").upper() == "BUY" else 1.0)
            * f.avg_price
            * f.filled_qty
            * 100
            for f in fills
        )
        fill_ids = [f.id for f in fills]
    return realized, len(fill_ids), fill_ids


def _universe_symbols() -> list[str]:
    """Indexes ∪ watchlist ∪ would_own — the symbols whose IV history we keep fresh."""
    u = effective_universe()
    return sorted(
        set(u.get("indexes", [])) | set(u.get("watchlist", [])) | set(u.get("would_own", []))
    )


def _reference_iv_symbols() -> list[str]:
    """``market_data.reference_iv_symbols``: captured daily beyond the universe (SPY, 2026-11-14)."""
    return [str(s).upper() for s in get_config().market_data.reference_iv_symbols]


def _reference_price_symbols() -> list[str]:
    """``market_data.reference_price_symbols`` (SPY and the VIX family, never in the universe) plus
    every Leveraged Entry Signal governing index, so XBI (LABU's, W-12) is kept fresh without
    joining the universe."""
    from src.analytics.leveraged_entry import les_indexes
    from src.common.config import get_regime_cfg

    out = [str(s).upper() for s in get_config().market_data.reference_price_symbols]
    out.extend(les_indexes(get_regime_cfg().leveraged_entry))
    return list(dict.fromkeys(out))


# How far back the IV request reaches: a session the EOD missed (a kill, a sleep, a flap) is
# filled from the same request, up to this many trading days (A1-F03, 2026-12-16).
_IV_BACKFILL_DURATION = "10 D"


async def _append_one_iv(ib, sym: str, timeout: float) -> int:
    """Fetch one symbol's recent daily IV bars and store every one not already stored. Returns
    the number of rows inserted (0 when the history is already current). Exceptions propagate:
    the caller decides what a failure means (first-pass circuit-breaker bookkeeping, or a
    retry-pass outcome).

    The request spans :data:`_IV_BACKFILL_DURATION`, not the last two days, so a session whose
    EOD never completed is back-filled by the next run (2026-12-10/11: a killed run left a hole
    that nothing ever filled). ``append_observation`` skips a date already present, so the
    whole call is idempotent."""
    from src.ibkr.contracts import qualify_stock_async
    from src.storage.iv_history import append_observation

    stock = await qualify_stock_async(ib, sym)
    bars = await asyncio.wait_for(
        ib.reqHistoricalDataAsync(
            stock,
            endDateTime="",
            durationStr=_IV_BACKFILL_DURATION,
            barSizeSetting="1 day",
            whatToShow="OPTION_IMPLIED_VOLATILITY",
            useRTH=True,
            keepUpToDate=False,
        ),
        timeout=timeout,
    )
    inserted = 0
    for bar in bars or []:
        bar_date = bar.date if isinstance(bar.date, date) else bar.date.date()
        if append_observation(sym, bar_date, float(bar.close)):
            inserted += 1
    return inserted


def _iv_symbols(held: list[str]) -> list[str]:
    """Universe ∪ held symbols, never-observed first, then oldest observation first.

    Ordering by staleness (not alphabet) means a mid-run abort starves whichever names were
    freshest, not the same alphabetical tail every night (2026-09 TQQQ/UPRO/MAGS incident).
    """
    from src.storage.iv_history import latest_obs_dates

    symbols = sorted(
        set(_universe_symbols()) | {s.upper() for s in held} | set(_reference_iv_symbols())
    )
    last = latest_obs_dates(symbols)
    return sorted(symbols, key=lambda s: (s in last, last.get(s, date.min), s))


async def _append_daily_iv(ib, symbols: list[str]) -> None:
    """Append today's ATM IV observation per symbol so the IV-rank window stays current (N4).

    Without this the only writer to `iv_history` is the one-shot bootstrap backfill, so the
    trailing-year window ages silently — and IV rank is both the largest score weight and a hard
    gate. Reuses the backfill's `OPTION_IMPLIED_VOLATILITY` daily bar; `append_observation` skips
    a date already present, so a re-run (or a second EOD) is idempotent. Best-effort per symbol.

    A run of consecutive failures no longer aborts the rest of *symbols* unconditionally — it
    used to, and a chronic single-symbol failure (a delisted ticker, a contract IBKR can't
    qualify) silently froze `iv_history` for every symbol alphabetically after it for a month
    (2026-09-11 incident: only AAPL/AMZN, first in sort order, kept updating past 2026-08-12).
    The failure run now triggers ``probe_market_data_health`` — a cheap, already-used check —
    to tell a genuinely dead farm (bail, as before) from a handful of bad symbols on an
    otherwise-healthy connection (log it, reset the counter, keep going).

    After the main pass, every symbol that failed (but did not trip the dead-farm abort) gets
    exactly one more attempt at double the per-request timeout — a single slow response
    (network blip, a momentarily busy farm) shouldn't leave a symbol stale for a whole day.
    A confirmed dead-farm abort skips the retry pass entirely: retrying symbols the health
    probe already told us can't succeed is exactly the grinding the breaker exists to avoid.
    """
    from src.ibkr.market_data import probe_market_data_health

    inserted = 0
    consecutive_failures = 0
    failed_symbols: list[str] = []
    aborted = False
    for sym in symbols:
        try:
            inserted += int(await _append_one_iv(ib, sym, _IV_REQUEST_TIMEOUT_S))
            consecutive_failures = 0
        except Exception:
            logger.warning("EOD IV append failed for %s", sym, exc_info=True)
            consecutive_failures += 1
            failed_symbols.append(sym)
            if consecutive_failures >= _IV_MAX_CONSECUTIVE_FAILURES:
                probe = await probe_market_data_health(ib)
                if not probe.healthy:
                    # The farm itself is down (confirmed, not assumed) — every remaining
                    # symbol would burn the full per-request timeout for nothing. Bail so the
                    # (IV-independent) P&L summary and Telegram send are not delayed.
                    logger.warning(
                        "EOD: aborting IV append after %d consecutive failures — health probe "
                        "confirms the data farm is down (%s); iv_history will age until the "
                        "next run",
                        consecutive_failures,
                        probe.diagnosis or "unhealthy",
                    )
                    aborted = True
                    break
                # Connection is fine — this is a cluster of bad symbols, not a dead farm.
                # Skip them (already counted as failed) and keep going with the rest.
                logger.warning(
                    "EOD: %d consecutive IV-append failures (%s) but the health probe says "
                    "the connection is fine — treating as isolated bad symbols and continuing",
                    consecutive_failures,
                    ", ".join(failed_symbols[-consecutive_failures:]),
                )
                consecutive_failures = 0
        await asyncio.sleep(0.2)  # pace reqHistoricalData calls

    if not aborted and failed_symbols:
        retry_targets = list(dict.fromkeys(failed_symbols))  # de-dup, preserve order
        recovered = 0
        still_failed: list[str] = []
        for sym in retry_targets:
            try:
                inserted += int(await _append_one_iv(ib, sym, _IV_REQUEST_TIMEOUT_S * 2))
                recovered += 1
            except Exception:
                logger.warning("EOD IV retry failed for %s", sym, exc_info=True)
                still_failed.append(sym)
            await asyncio.sleep(0.2)
        logger.info("EOD: IV retry pass recovered %d/%d", recovered, len(retry_targets))
        failed_symbols = still_failed

    logger.info(
        "EOD: appended %d new IV observation(s) across %d symbols (%d failed: %s)",
        inserted,
        len(symbols),
        len(failed_symbols),
        ", ".join(failed_symbols) or "none",
    )


async def _append_daily_prices(symbols: list[str]) -> None:
    """Append today's settled daily OHLCV bar per symbol so the store stays current.

    The scan loader only persists bars strictly before *today* (the current session is still
    forming intraday); after the close those bars are final, so the EOD run captures today's
    settled bar here. yfinance is blocking, so each fetch runs in the default executor.
    `append_bars` skips dates already stored, so this is idempotent. Best-effort per symbol.
    """
    from src.analytics.price_data import _fetch_yf_bars
    from src.storage.price_history import append_bars

    loop = asyncio.get_running_loop()
    today = date.today()
    inserted = 0
    # the reference symbols (SPY, ^VIX, ^VXN) ride along; each symbol is fetched once
    symbols = list(dict.fromkeys([*symbols, *_reference_price_symbols()]))
    for sym in symbols:
        try:
            bars = await loop.run_in_executor(None, _fetch_yf_bars, sym, "5d")
            # Include today now that the session has settled; drop any future-dated rows.
            settled = [b for b in bars if b.obs_date <= today]
            inserted += await loop.run_in_executor(None, append_bars, sym, settled)
        except Exception:
            logger.debug("EOD price append failed for %s", sym, exc_info=True)
        await asyncio.sleep(0.05)
    logger.info("EOD: appended %d new daily price bar(s) across %d symbols", inserted, len(symbols))


def _load_yesterday_watchlist(today: date) -> list[str] | None:
    """The most recent earlier JournalRow's `tomorrow_watchlist`, or None if unavailable.

    Used to decide whether to reprint the (usually static) watchlist in full or collapse it to a
    count. None means "no prior entry" → treat as changed so the full list is shown.
    """
    with session_scope() as session:
        row = (
            session.query(JournalRow)
            .filter(JournalRow.entry_date < today)
            .order_by(JournalRow.entry_date.desc())
            .first()
        )
        if not row or not row.payload:
            return None
        wl = row.payload.get("eod_summary", {}).get("tomorrow_watchlist")
        return list(wl) if wl is not None else None


def _build_eod_summary(
    positions: list[PositionSnapshot],
    account: AccountSnapshot,
    realized_pnl: float,
    fill_count: int,
    yesterday_unrealized: float,
    watchlist: list[str],
    watchlist_changed: bool = True,
    *,
    baseline: Baseline | None = None,
    trades: list[EODTrade] | None = None,
    decisions: list[EODDecision] | None = None,
    watch: list[EODWatch] | None = None,
    next_session: date | None = None,
) -> EODSummary:
    """Compute EODSummary from live positions and DB history.

    *baseline* (the previous session's close, ``eod_facts.load_baseline``) wins over the bare
    *yesterday_unrealized* figure when given: it also carries the NLV and per-underlying marks
    the day-change figures need.
    """
    today = _today_et()

    unrealized_pnl = sum(p.unrealized_pnl or 0.0 for p in positions)
    base_unrealized = baseline.unrealized if baseline is not None else yesterday_unrealized
    unrealized_delta = unrealized_pnl - base_unrealized

    # Net delta exposure across the full portfolio:
    #   Options: delta * contracts * 100 (position is contract count; negative = short)
    #   Stocks:  1.0 * shares (each share = 1 delta; negative = short stock)
    net_delta = sum((p.delta or 0.0) * p.position * 100 for p in positions if p.sec_type == "OPT")
    net_delta += sum(p.position for p in positions if p.sec_type == "STK")

    # Drivers: the held underlyings whose unrealised P&L moved most since the baseline, across
    # every sec_type (a stock leg is often the day's biggest swing). Before 2026-10-14 this
    # ranked lifetime unrealised P&L, so a long-held winner led "today's drivers" every day.
    mover_pnl = movers(positions, baseline)
    top_movers_dedup = list(mover_pnl)
    nlv_change = (
        account.net_liquidation - baseline.nlv
        if baseline is not None and baseline.nlv is not None
        else None
    )

    return EODSummary(
        date=today,
        realized_pnl=realized_pnl,
        unrealized_pnl=unrealized_pnl,
        unrealized_pnl_delta=unrealized_delta,
        fills_today=fill_count,
        open_positions=len(positions),
        net_delta_exposure=net_delta,
        account=account,
        top_movers=top_movers_dedup,
        mover_pnl=mover_pnl,
        tomorrow_watchlist=watchlist,
        watchlist_changed=watchlist_changed,
        baseline_date=baseline.as_of if baseline is not None else None,
        nlv_change=nlv_change,
        next_session=next_session,
        trades=list(trades or []),
        decisions=list(decisions or []),
        watch=list(watch or []),
    )


def _write_journal(summary: EODSummary, narrative: str | None, fill_ids: list[int]) -> None:
    """Upsert the journal row for summary.date (idempotent if the EOD run repeats).

    Deliberately mirrors src/storage/positions.py::save_position_snapshot, which is already
    idempotent for exactly this reason: an EOD run that repeats must not lose the steps that
    follow it (the reconciler, assignment auto-detection, tomorrow's position baseline).
    """
    payload = {
        "eod_summary": summary.model_dump(mode="json"),
        "fills": fill_ids,
    }
    with session_scope() as session:
        row = session.query(JournalRow).filter_by(entry_date=summary.date).first()
        if row is None:
            session.add(
                JournalRow(
                    entry_date=summary.date,
                    realized_pnl=summary.realized_pnl,
                    unrealized_pnl=summary.unrealized_pnl,
                    narrative=narrative,
                    payload=payload,
                )
            )
        else:
            # Every field is replaced except `created_at` (identity: when the day's row was
            # first written is real history, not something a re-run should overwrite).
            row.realized_pnl = summary.realized_pnl
            row.unrealized_pnl = summary.unrealized_pnl
            row.narrative = narrative
            row.payload = payload
    logger.info("JournalRow upserted for %s", summary.date)


def _store_mandate_state(today: date) -> None:
    """Store today's R6 mandate state (Run 2 foundations Task 13): ``build_scoreboard`` is read-only,
    the one row per session is written here, replacing an earlier run's the same day. With no run
    boundary marked there is no mandate and nothing is stored; a failure logs and stores nothing."""
    try:
        from src.reporting.scoreboard import build_scoreboard
        from src.storage.stabilisation import save_mandate_day

        board = build_scoreboard(today)
        if board.run is not None:
            save_mandate_day(today, board.mandate)
    except Exception:
        logger.exception("EOD: the mandate state could not be stored — continuing")


def _canary_book(
    positions: list[PositionSnapshot], account: AccountSnapshot, today: date
) -> tuple[Any, Any]:
    """The inputs the gate canaries need (Run 2 foundations Task 16, R-D1): the stored-IV envelope
    (``(room, inputs)``, built as ``repair_cards.build_and_store`` builds it, ``may_start=False`` so
    it never starts the glide) and the sizing context. A part that cannot be built is None: its
    canaries then read unmeasured, which fails the session (fail closed)."""
    envelope_pair = None
    try:
        from src.analytics.shock_inputs import build_inputs, stored_ivs
        from src.common.books import les_by_name_for_envelope, value_exposure
        from src.engine.envelope import room as envelope_room

        exposure = value_exposure()
        value_by_name = dict(exposure.by_name) if exposure.active and exposure.readable else {}
        underlyings = sorted(
            {(p.underlying or p.symbol).upper() for p in positions if p.sec_type == "OPT"}
        )
        inputs = build_inputs(
            positions,
            nlv=account.net_liquidation,
            value_by_name=value_by_name,
            les_by_name=les_by_name_for_envelope(),
            ivs=stored_ivs(underlyings),
            today=today,
        )
        envelope_pair = (envelope_room(inputs, today=today, may_start=False), inputs)
    except Exception:
        logger.exception("EOD: the canary envelope could not be built")
    sizing = None
    try:
        from src.regime.context import build_sizing_context

        with session_scope() as s:
            sizing = build_sizing_context(
                now=datetime.now(UTC), session=s, for_send=False, positions=positions
            )
    except Exception:
        logger.exception("EOD: the canary sizing context could not be built")
    return envelope_pair, sizing


async def _run_canaries_step(
    positions: list[PositionSnapshot], account: AccountSnapshot, today: date
) -> str | None:
    """EOD step 6a'': run the gate canaries on today's book, store the day (``canary_days``) and,
    when the session fails, send one alert to the main chat (paper only: in live the canaries are
    stored and the alert reads off). Returns the session's outcome, or None when the step itself
    raised: it then stores a failed ``step_error`` day (review M1, best effort), because the gate
    reads the last 10 *stored* rows and a missing day would leave older passes holding it open.
    Never raises."""
    try:
        from src.engine.canaries import run_canaries, session_outcome
        from src.storage.stabilisation import save_canary_day

        envelope_pair, sizing = await asyncio.to_thread(_canary_book, positions, account, today)
        results = await asyncio.to_thread(run_canaries, account, positions, envelope_pair, sizing)
        outcome = session_outcome(results)
        save_canary_day(today, results)
        logger.info("EOD: gate canaries %s: %s", outcome, [(r.name, r.outcome) for r in results])
        if outcome == "fail" and not get_config().is_live:
            from src.notify.notices import send_notice

            bad = [r for r in results if r.outcome in ("fail", "unmeasured")]
            names = ", ".join(r.name for r in bad)
            got = "; ".join(f"{r.name}: {', '.join(r.got) or 'nothing'}" for r in bad)
            await send_notice(
                f"Canary FAILED: {names} did not reject ({got}). "
                "The P7 gate stays shut for 10 sessions.",
                thread="main",
            )
        return outcome
    except Exception:
        logger.exception("EOD: the gate canaries failed — continuing")
        try:
            from src.engine.canaries import CanaryResult
            from src.storage.stabilisation import save_canary_day

            save_canary_day(
                today,
                [CanaryResult("step_error", "unmeasured", ("the canary step ran",), ())],
            )
        except Exception:
            logger.exception("EOD: could not store the failed canary day — the gate may read a gap")
        return None


async def _evaluate_escalation_step(account: AccountSnapshot) -> float | None:
    """P5 (b) (Run 2 foundations Task 19): evaluate the drawdown escalation on the account's net
    liquidation, send the notice when its state changes (main chat), and return the drawdown percent
    while it is **active** (else None). Paper only: in live it does nothing. Never raises."""
    try:
        from src.execution.circuit_breakers import evaluate_escalation
        from src.storage import escalation

        notice = await asyncio.to_thread(evaluate_escalation, account.net_liquidation)
        if notice is not None:
            from src.notify.notices import send_notice

            await send_notice(notice, thread="main")
        if get_config().is_live or not await asyncio.to_thread(escalation.is_active):
            return None
        record = await asyncio.to_thread(escalation.state)
        return float(record["drawdown_pct"]) if record and "drawdown_pct" in record else None
    except Exception:
        logger.exception("EOD: the escalation step failed — continuing")
        return None


async def _run_position_audit_step(ib: Any) -> None:
    """EOD: audit the broker's positions against the books (P8) and alert on anything they do not
    explain, once per ET day per contract (an incident the intraday loop already sent is not sent
    again). Reads and alerts only. Never raises."""
    try:
        from src.execution.position_audit import run_position_audit

        cfg = get_config()
        token, chat_id = cfg.secrets.telegram_bot_token, cfg.secrets.telegram_chat_id
        if not token or not chat_id:
            logger.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — position audit skipped")
            return
        async with Bot(token=token) as bot:
            await run_position_audit(ib, bot, chat_id)
    except Exception:
        logger.exception("EOD: the position audit failed — continuing")


def _gate_line(today: date) -> str | None:
    """The P7 stabilisation gate for the EOD (Run 2 foundations Task 18): computed from the stored
    canaries, mandate states and envelope snapshots, stored as the day's ``stabilisation_days`` row,
    and worded as one line, ``P7 gate: open`` or ``P7 gate: shut (<reasons>)``. None when it could
    not even be stored; never raises."""
    try:
        from src.storage.stabilisation import compute_and_save_gate

        state = compute_and_save_gate(today)
        logger.info("EOD: P7 gate %s %s", "open" if state.open else "shut", state.reasons)
        return "P7 gate: open" if state.open else f"P7 gate: shut ({', '.join(state.reasons)})"
    except Exception:
        logger.exception("EOD: the P7 gate failed — continuing")
        return None


def _activation_line(today: date) -> str | None:
    """The activation ledger's one EOD line (Run 2 foundations Task 17): ``Activation: 6/10 present ·
    overdue: ... · stale: ...``. Evaluating the ledger also stores the first day each signal was seen.
    None when the ledger cannot be evaluated; never raises."""
    try:
        from src.storage import activation

        return activation.summary_line(activation.evaluate(today))
    except Exception:
        logger.exception("EOD: the activation ledger failed — continuing")
        return None


def _scoreboard_blocks(today: date) -> tuple[list[str] | None, str | None]:
    """The R6 headline lines (None with no run boundary marked) and the MarkdownV2 protection block
    for the EOD message (Run 2 foundations Task 14). Each is best-effort: a failure leaves its part
    out and the report goes out as it was."""
    lines: list[str] | None = None
    protection: str | None = None
    try:
        from src.notify.formatters import format_scoreboard_lines
        from src.reporting.scoreboard import build_scoreboard

        board = build_scoreboard(today)
        if board.run is not None:
            lines = format_scoreboard_lines(board)
    except Exception:
        logger.exception("EOD: the scoreboard lines failed — sending the report without them")
    try:
        from src.notify.formatters import format_protection_status
        from src.storage.envelope_switches import protection_statuses

        protection = format_protection_status(protection_statuses())
    except Exception:
        logger.exception("EOD: the protection line failed — sending the report without it")
    return lines, protection


def _envelope_section() -> str:
    """The risk envelope's EOD lines (risk-envelope Task 14): the day's latest snapshot (the
    live-IV one when it is from the same ET day as the latest stored-IV one, else the stored one,
    labelled), then the Leveraged Entry Signal for each governing index (QQQ, SOXX, XBI) with the newest
    breadth reading (not shown for a pullback-only ETF's index, whose signal has no washout leg).
    MarkdownV2. Never raises: an empty string leaves the report as it was."""
    try:
        from zoneinfo import ZoneInfo

        from src.notify.formatters import format_envelope_section, format_les_line
        from src.storage.envelope_state import latest_snapshot
        from src.storage.les_state import latest_osc, latest_signal

        et = ZoneInfo("America/New_York")
        live = latest_snapshot("live")
        stored = latest_snapshot("stored")
        snap = stored
        if live is not None and (
            stored is None
            or live.captured_at.astimezone(et).date() >= stored.captured_at.astimezone(et).date()
        ):
            snap = live
        osc = latest_osc(1)
        reading = osc[-1][1] if osc else None
        from src.analytics.leveraged_entry import les_indexes, washout_applies
        from src.common.config import get_regime_cfg

        lcfg = get_regime_cfg().leveraged_entry
        les = [
            format_les_line(
                latest_signal(ix),
                index=ix,
                osc=reading
                if any(washout_applies(e, lcfg) for e, g in lcfg.governing.items() if g == ix)
                else None,
            )
            for ix in les_indexes(lcfg)
        ]
        return format_envelope_section(snap, les)
    except Exception:
        logger.exception("EOD: the envelope section failed — sending the report without it")
        return ""


def _mastermind_health_line(day: date) -> str | None:
    """The Mastermind's one health line for *day*'s EOD message (week review Task 21), or None
    when the Mastermind is off or the line cannot be built: the message then goes out as it did
    before. *day* is the session this EOD reports on, whose plan day it is (the brief written the
    evening before, that morning's check, the day's amendments). Never raises."""
    try:
        if not get_config().mastermind.enabled:
            return None
        from src.common import brief_view
        from src.notify.formatters import format_mastermind_health

        return format_mastermind_health(brief_view.health(day))
    except Exception:
        logger.exception("EOD: the Mastermind health line failed — sending the report without it")
        return None


async def _send_eod_telegram(
    summary: EODSummary, narrative: str | None, gate_lines: list[str] | None = None
) -> None:
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = cfg.secrets.telegram_chat_id

    if not token or not chat_id:
        logger.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — skipping EOD send")
        return

    from src.notify.sender import thread_id

    thread_id_val = thread_id(cfg.secrets.telegram_thread_account)
    lines, protection = _scoreboard_blocks(summary.date)
    text = format_eod_summary(
        summary,
        narrative,
        scoreboard=lines,
        protection=protection,
        gate_lines=gate_lines,
        mastermind_line=_mastermind_health_line(summary.date),
    )
    section = _envelope_section()
    if section:
        text = f"{text}\n\n{section}"
    try:
        async with Bot(token=token) as bot:
            await bot.send_message(
                chat_id=chat_id,
                message_thread_id=thread_id_val,
                text=text,
                parse_mode="MarkdownV2",
            )
        logger.info("EOD summary sent to Telegram (thread=%s)", thread_id_val)
    except Exception:
        logger.exception("Failed to send EOD Telegram message")


PUT_DAY_SENT_KEY = "put_day_sent"  # the ET day whose "why no puts" message went out


async def _send_put_day(today: date, positions: list[PositionSnapshot], account: Any) -> None:
    """The daily "why no puts" message to the puts thread, once a trading day. Never fatal."""
    try:
        from src.common import brief_view
        from src.notify.formatters import format_put_day
        from src.notify.notices import send_notice
        from src.reporting.put_day import build_put_day

        if not is_trading_day(today) or get_setting(PUT_DAY_SENT_KEY) == today.isoformat():
            return
        plan = brief_view.thesis(today)
        report = build_put_day(
            today,
            positions=positions,
            net_liq=account.net_liquidation,
            thesis=brief_view.strip_brief_ids(plan[0]) if plan and plan[0] else None,
        )
        if await send_notice(format_put_day(report), thread="csp"):
            set_setting(PUT_DAY_SENT_KEY, today.isoformat())
    except Exception:
        logger.exception("EOD: the put-day message failed — continuing")


_OWN_COUNT_MIN_COVERAGE = 0.9  # share of the constituents that must have a close on both days


def record_breadth_and_les() -> dict[str, Any]:
    """Store the Nasdaq-100 breadth counts and the Leveraged Entry Signal (risk-envelope Task 10a).

    Blocking (network and SQLite): the EOD run calls it in a worker thread, and
    ``python -m scripts.breadth backfill`` calls it directly. Every insert is idempotent, so it is
    safe to repeat. Steps: (1) the thetrading.tools history through
    ``factory.get_breadth_provider``; (2) our own count for the latest session from the committed
    constituent list's closes (skipped when the list is missing or fewer than 90% of the names have
    a close on either of the last two days); (3) merge the two (our own wins, and the day is flagged,
    where they differ by more than ``source_gap_flag`` RANA points), compute and store the
    oscillator; (4) compute and store ``les_signal`` for each governing index (QQQ, SOXX, XBI) from the
    price store; an index whose every ETF is ``pullback_only`` (XBI for LABU) gets no washout leg. **Record only:** nothing reads the result for sizing yet. Returns a small summary.
    """
    import pandas as pd

    from src.analytics.breadth import count_from_closes, merge_counts, oscillator
    from src.analytics.leveraged_entry import les_indexes, les_signal, washout_applies
    from src.common.config import get_regime_cfg
    from src.common.schemas import BreadthCount
    from src.data.factory import get_breadth_provider, get_closes_provider
    from src.storage import les_state
    from src.storage.price_history import load_bars

    cfg = get_regime_cfg().leveraged_entry
    summary: dict[str, Any] = {"tt_new": 0, "own_new": 0, "signals": {}}
    summary["tt_new"] = les_state.record_counts(get_breadth_provider().history())

    constituents = les_state.load_constituents()
    if constituents:
        closes = get_closes_provider().closes(constituents, days=3)
        days = sorted(closes)
        if len(days) >= 2:
            prev, latest = closes[days[-2]], closes[days[-1]]
            need = _OWN_COUNT_MIN_COVERAGE * len(constituents)
            if len(prev) >= need and len(latest) >= need:
                adv, dec, unch = count_from_closes(prev, latest)
                summary["own_new"] = les_state.record_counts(
                    [BreadthCount(day=days[-1], adv=adv, dec=dec, unch=unch, source="own")]
                )
            else:
                logger.warning(
                    "EOD: own breadth count skipped: %d and %d of %d constituents have a close",
                    len(prev),
                    len(latest),
                    len(constituents),
                )

    merged, flagged = merge_counts(
        les_state.load_counts("tt"), les_state.load_counts("own"), gap=cfg.source_gap_flag
    )
    if merged:
        les_state.record_oscillator(merged, oscillator(merged), flagged)
    recent = les_state.latest_osc(cfg.washout_sessions + 5)

    for index in les_indexes(cfg):
        bars = load_bars(index, limit=400)
        if not bars:
            continue
        frame = pd.DataFrame(
            {"Close": [b.close for b in bars]},
            index=pd.DatetimeIndex([b.obs_date for b in bars]),
        )
        # a pullback-only ETF's index (XBI for LABU) is given no breadth: no washout leg (W-12)
        washout_on = any(washout_applies(e, cfg) for e, g in cfg.governing.items() if g == index)
        sig = les_signal(
            frame, recent if washout_on else [], cfg, index=index, washout_enabled=washout_on
        )
        les_state.record_signal(sig)
        summary["signals"][index] = {"asof": str(sig.asof), "tier_pct": sig.tier_pct}
    return summary


async def _record_breadth_and_les() -> None:
    """Run `record_breadth_and_les` in a worker thread. Never raises: record-only data."""
    try:
        summary = await asyncio.to_thread(record_breadth_and_les)
        logger.info("EOD: breadth and LES recorded: %s", summary)
    except Exception:
        logger.exception("EOD: breadth / LES recording failed — continuing")


async def _apply_envelope_reports() -> None:
    """Apply the PASSed result files (``src.storage.envelope_switches.apply_reports``) and send one
    notice per switch change. Never raises: a report or Telegram failure is logged only."""
    try:
        from src.notify.notices import send_notice
        from src.storage.envelope_switches import apply_reports

        for message in apply_reports():
            await send_notice(message)
    except Exception:
        logger.exception("EOD: applying envelope reports failed — continuing")


# The pre-registered levers the EOD run reads (Mastermind B1 R-G3): (lever, episode kind). Exits
# sits at R0 in B1, so its rule has nothing to demote until a rung is ever granted. ``plan_cap``
# (B2) is demoted by the same two rules over its own ``plan`` episodes.
_RUNG_RECORDS: tuple[tuple[str, str], ...] = (
    ("cut", "entry"),
    ("exits", "roll"),
    ("plan_cap", "plan"),
)


async def _demote_rungs_from_the_record(today: date) -> list[str]:
    """Apply the pre-registered demotion rules (Mastermind B1 Task 24; spec §11.7) and send one
    notice per demotion, naming the lever, the rule and the numbers. Returns the levers demoted.

    First the breaker rule (a breaker halt or the slow breaker demotes every risk-changing lever),
    then for each lever above R0 over the resolved episodes since run 2's boundary: the posterior
    rule (P(mean effect < 0) above 0.95 with at least 20 clusters, R-G2), then the tail rule (one
    applied decision whose loss against the baseline exceeds ``claude.rungs.tail_demotion_usd``).
    Demotion is free and never blocked. Reads the record, writes only the rung; nothing on the
    trading path reads it, and a failure here is the caller's to log."""
    from src.claude.eval.episode_stats import applications, clusters, posterior_negative
    from src.claude.eval.episodes import load_all, worst_applied_loss
    from src.notify.notices import send_notice
    from src.storage import claude_rungs, run_boundary

    demoted: list[str] = []
    notes: list[str] = []
    if breakers := claude_rungs.sync_breaker_demotions():
        demoted += breakers
        notes.append(f"Breaker: Claude rung(s) {', '.join(breakers)} demoted to R0")
    boundary = run_boundary.boundary_for(2)
    if boundary is not None:
        limit = float(get_config().claude.rungs.tail_demotion_usd)
        for lever, kind in _RUNG_RECORDS:
            if claude_rungs.get_rung(lever).rung == "R0":
                continue  # nothing above R0 to take away
            loaded = load_all(kind, boundary.day, today)
            # The pre-registered rule counts applications (R-F5, R-G2: each a cluster with an
            # effect), so only the episodes where Claude departed from the baseline enter it.
            eps = applications([item.episode for item in loaded])
            posterior, n = posterior_negative(eps), clusters(eps)
            if claude_rungs.apply_posterior_demotion(lever, posterior, n):
                demoted.append(lever)
                notes.append(
                    f"Claude rung {lever} demoted to R0 (posterior rule): P(effect < 0) = "
                    f"{posterior:.3f} over {n} clusters (above 0.95 with at least 20)"
                )
                continue
            worst = worst_applied_loss(loaded)
            if claude_rungs.apply_tail_demotion(lever, worst, limit):
                demoted.append(lever)
                notes.append(
                    f"Claude rung {lever} demoted to R0 (tail rule): one applied decision lost "
                    f"${worst:,.0f} against the baseline (limit ${limit:,.0f})"
                )
    for note in notes:
        await send_notice(note)
    return demoted


def _lane_marks(positions: list[PositionSnapshot], leg: Any) -> float | None:
    """The marked P&L of an open lane leg: the held put's unrealised P&L from *positions*, matched
    on (underlying, strike, expiry) as the reporting tier matches a leg; None when it holds none."""
    for pos in positions:
        if (
            pos.sec_type == "OPT"
            and pos.right is not None
            and pos.right.value == leg.right.value
            and (pos.underlying or pos.symbol) == leg.underlying
            and pos.strike == leg.strike
            and pos.expiry == leg.expiry
        ):
            return pos.unrealized_pnl
    return None


def _lane_realised(leg: Any, closes_of: dict[str, dict[date, float]]) -> float:
    """The realised P&L the kill counts for one closed lane leg (review I-4, 2026-12-23).

    A leg that expired in the money and was assigned reads, in the reporting tier's ``net_pnl``, as
    the premium kept: the put's loss is a stock position that tier does not model. The kill must
    see that loss, so an assigned put is valued at its expiry: ``valuation.expiry_value`` with the
    leg's own premium (its credit per share) against the underlying's stored daily close on the
    expiry date, times its contracts, less the buy-backs and commissions the leg carries. That is
    ``net_pnl`` less the intrinsic value at the expiry close times 100 times the contracts. An
    assigned leg is taken whole (``leg.contracts``): a part-closed one would over-count the loss,
    which is the safe side, and a lane lot is one contract.

    **Fails open, on purpose:** with no stored close for the expiry day the leg reads as it did
    before (the premium kept) and one warning says so; the kill runs every EOD over every lot since
    the reset, so a close that arrives later is counted by a later run. Every other leg is returned
    as ``net_pnl``.
    """
    net = float(leg.net_pnl or 0.0)
    if leg.outcome != VerdictOutcome.ASSIGNED or leg.right != OptionRight.PUT or not leg.contracts:
        return net
    from src.claude.eval import valuation
    from src.storage.price_history import load_bars

    if leg.underlying not in closes_of:
        closes_of[leg.underlying] = {b.obs_date: float(b.close) for b in load_bars(leg.underlying)}
    premium = leg.credit / (leg.contracts * valuation.OPTION_MULTIPLIER)
    value = valuation.expiry_value(premium, leg.strike, "P", leg.expiry, closes_of[leg.underlying])
    if value is None:
        logger.warning(
            "EOD: assigned lane lot %s (%s) has no stored expiry close for %s — read as the premium kept",
            leg.symbol,
            leg.underlying,
            leg.expiry,
        )
        return net
    return value * leg.contracts - leg.debit - leg.commissions


def vrp_lane_kill_check(
    today: date,
    *,
    positions: list[PositionSnapshot] | None = None,
    net_liq: float | None = None,
) -> list[str]:
    """The robust-RV lane's kill (week review W-16, Task 13): the reasons it turned record-only, [].

    Reads the lane's closed lots (realised P&L per lot, the reporting tier's leg builder, for the
    lane orders since the later of ``start_date`` and the last human reset; an **assigned** put is
    valued at its expiry close, ``_lane_realised``, not as the premium kept), the marked P&L of its
    open lots (from *positions*, else the latest stored snapshot) and the day's net liquidation
    (*net_liq*, else the latest stored account), asks ``vrp_lane.kill_reasons`` and, on a reason,
    stores the kill. Does nothing while the lane is off or already tripped: a later passing run never
    clears a kill, only ``scripts.vrp_lane reset`` does. NEVER raises: a failure (an unreadable
    record, an unknown net liquidation) is logged and trips nothing, because the gate reads an
    unreadable kill record as tripped on its own."""
    try:
        from src.engine import vrp_lane
        from src.reporting.pnl import build_legs
        from src.storage import vrp_lane as lane_store

        cfg = vrp_lane.settings()
        if cfg is None or vrp_lane.effective_mode(today) == "off":
            return []
        if lane_store.killed() is not None:
            return []
        starts = [d for d in (cfg.start_date, lane_store.last_reset()) if d is not None]
        ids = set(lane_store.lane_order_ids(max(starts) if starts else date.min))
        if not ids:
            return []
        if net_liq is None:
            snapshot = load_latest_portfolio_snapshot()
            net_liq = snapshot.account.net_liquidation if snapshot and snapshot.account else None
        if net_liq is None or net_liq <= 0:
            logger.warning("EOD: robust-RV lane kill not checked — net liquidation unknown")
            return []
        held = load_latest_position_snapshot() if positions is None else positions
        realised: list[float] = []
        marked = 0.0
        seen: set[tuple[str, float, date]] = set()
        closes_of: dict[str, dict[date, float]] = {}
        for leg in build_legs(session_scope):  # type: ignore[arg-type]
            if leg.candidate_id not in ids:
                continue
            if leg.net_pnl is not None:
                realised.append(_lane_realised(leg, closes_of))
                continue
            marked += leg.closed_realized_pnl or 0.0  # a part-closed lot's closed part
            key = (leg.underlying, leg.strike, leg.expiry)
            if key in seen:
                continue  # two lots on one contract share one broker position: mark it once
            seen.add(key)
            mark = _lane_marks(held, leg)
            if mark is None:
                logger.warning("EOD: open lane lot %s has no marked P&L — read as 0", leg.symbol)
            else:
                marked += mark
        reasons = vrp_lane.kill_reasons(
            realised_usd=realised, marked_usd=marked, net_liq=net_liq, cfg=cfg
        )
        if reasons:
            lane_store.trip("+".join(reasons))
            logger.warning("EOD: the robust-RV lane turned record-only: %s", ", ".join(reasons))
        return reasons
    except Exception:
        logger.exception("EOD: the robust-RV lane kill check failed — nothing tripped")
        return []


_LANE_KILL_WORDS = {
    "vrp_lane_loss": "its realised plus marked P&L is down by its loss limit of net liquidation",
    "vrp_lane_mean_negative": "its mean realised P&L per closed lot is negative",
}


async def _vrp_lane_kill_step(today: date, positions: list[PositionSnapshot], account: Any) -> None:
    """Run the lane's kill check and, when it trips, post one plain line. Never raises."""
    try:
        reasons = await asyncio.to_thread(
            vrp_lane_kill_check, today, positions=positions, net_liq=account.net_liquidation
        )
        if not reasons:
            return
        from src.notify.notices import send_notice

        why = " and ".join(_LANE_KILL_WORDS.get(r, r) for r in reasons)
        await send_notice(
            "The robust-RV lane turned record-only: "
            f"{why}. It opens nothing until a human resets it with "
            "`python -m scripts.vrp_lane reset --yes`."
        )
    except Exception:
        logger.exception("EOD: the robust-RV lane kill step failed — continuing")


async def _fetch_account_snapshot(ib, account: str) -> AccountSnapshot:
    """Fetch the account summary with a hard timeout; fall back to the last
    ``portfolio_snapshots`` row (logged as a WARNING) if IBKR never responds.

    See ``_ACCOUNT_SUMMARY_TIMEOUT_S`` for the incident this guards against. Re-raises the
    timeout when no fallback snapshot is available — the EOD run has no account data to
    report in that case, so failing loud beats fabricating one.
    """
    try:
        return await asyncio.wait_for(
            get_account_snapshot_async(ib, account), timeout=_ACCOUNT_SUMMARY_TIMEOUT_S
        )
    except TimeoutError:
        logger.warning(
            "EOD: account summary fetch exceeded %.0fs — falling back to the last "
            "portfolio_snapshots row",
            _ACCOUNT_SUMMARY_TIMEOUT_S,
        )
        snap = load_latest_portfolio_snapshot()
        if snap is None or snap.account is None:
            logger.error("EOD: no portfolio_snapshots row to fall back to")
            raise
        return snap.account


def _retention_step(today: date) -> None:
    """EOD step 8: roll the day's verdict counts up permanently, then prune. Run-scoped (Run 2
    foundations Task 5): nothing at or after the run-boundary retention floor is deleted from
    ``portfolio_snapshots`` or the non-generator ``risk_verdicts``; ``envelope_snapshots`` are
    never pruned."""
    from src.storage.portfolio_snapshots import prune_portfolio_snapshots
    from src.storage.risk_verdicts import purge_old_risk_verdicts, rollup_daily

    # Review M2: a failed rollup (None) must not be followed by the purge of its source rows.
    if rollup_daily(today) is None:
        logger.warning("EOD: verdict rollup failed — skipping the risk_verdicts purge")
    else:
        purge_old_risk_verdicts()
    prune_portfolio_snapshots(get_config().storage.portfolio_snapshot_retention_days)
    # Mastermind B1 Task 5: the roll answers are run-scoped too (nothing at or after the floor goes).
    try:
        from src.storage import roll_answers, run_boundary

        floor = run_boundary.retention_floor()
        if floor is not None:
            roll_answers.purge_before(floor)
    except Exception:
        logger.warning("EOD: roll_answers retention skipped", exc_info=True)


def _backup_stores_first() -> None:
    from src.storage.maintenance import backup_all_stores

    backup_all_stores()


async def run() -> None:
    init_db()
    cfg = get_config()
    mode = "*** LIVE TRADING ***" if cfg.is_live else "paper"
    logger.warning("=" * 60)
    logger.warning("  MODE: %s", mode)
    logger.warning(
        "  Account: %s  Port: %d", cfg.secrets.ibkr_account or "(not set)", cfg.ibkr_port
    )
    logger.warning("=" * 60)
    logger.info(
        "EOD report starting — account=%s live=%s",
        cfg.secrets.ibkr_account or "(not set)",
        cfg.is_live,
    )

    # 0. Snapshot every store before anything else runs (audit A13-F07, R-13): a run that hangs or
    #    is killed later still leaves tonight's starting state on disk.
    await asyncio.to_thread(_backup_stores_first)

    # 1. Connect to IBKR (async — we're already inside asyncio.run) and fetch portfolio data.
    #    Enrich option positions with live greeks so net-delta exposure is real, not 0.
    async with IBKRConnection("engine") as ib:
        # Prevent ib_async's own auto-resubscribe-on-1102 from racing the explicit fetch
        # below during a connectivity flap (mirrors the guard already applied to the
        # approval service's exec connection — src/ibkr/connection.py:402).
        suppress_account_summary_on_reconnect(ib)
        positions = get_positions(ib)
        account = await _fetch_account_snapshot(ib, cfg.secrets.ibkr_account)
        # The unintended-position alarm (P8, Run 2 foundations Task 20), with the connection open.
        await _run_position_audit_step(ib)
        try:
            await enrich_positions_with_greeks_async(ib, positions)
        except Exception:
            logger.exception("EOD: greeks enrichment failed — net delta may read 0")
        # Keep the IV-rank window current (N4) while the connection is open. Union in
        # currently-held stock symbols (not just the universe) so a position acquired
        # outside the watchlist/would-own lists still gets its IV tracked, and order by
        # staleness so a mid-run abort starves the freshest names, not the same
        # alphabetical tail every night.
        try:
            # The IV sanity check (Task 10) judges QQQ/SPY/TQQQ IV against the VIX family's close:
            # append the reference closes first so today's IV meets today's index close.
            await _append_daily_prices([])
        except Exception:
            logger.exception("EOD: reference price append failed — IV sanity may use older closes")
        try:
            held = [p.symbol for p in positions if p.sec_type == "STK"]
            await _append_daily_iv(ib, _iv_symbols(held=held))
        except Exception:
            logger.exception("EOD: daily IV append failed — iv_history may age")
    logger.info("Disconnected from IBKR")

    # Capture today's settled daily close into price_history so tomorrow's first scan needs no
    # OHLCV fetch. Uses yfinance (the technical layer's source), not IBKR — runs after the
    # disconnect. Best-effort: a failure just means the next scan fetches the tail itself.
    try:
        await _append_daily_prices(_universe_symbols())
    except Exception:
        logger.exception("EOD: daily price append failed — price_history may age")

    # The Nasdaq-100 breadth counts and the Leveraged Entry Signal (Task 10a), after the settled
    # closes are in. Record only; a failure just means no row tonight.
    await _record_breadth_and_les()

    # 2. Compute realized P&L from DB fills (anchored to the ET trading day).
    today = _today_et()
    # The sessions since the last EOD that ran to its end (a kill, a sleep, a flap): read before
    # this run's own heartbeat is written at the end.
    missed = missed_sessions(_last_completed_day(), today)
    if missed:
        logger.warning(
            "EOD: %d session(s) missed since the last completed run: %s",
            len(missed),
            ", ".join(d.isoformat() for d in missed),
        )
    realized_pnl, fill_count, fill_ids = _compute_realized_pnl(today)

    # 3. Baseline: the previous session's close (journal row, else the last intraday snapshot
    #    before today — a missed EOD no longer turns the change into the whole unrealised).
    baseline = load_baseline(today)

    # 3b. Assignment auto-detection runs before the summary so the report can say so.
    try:
        assigned = assigned_shorts(positions, today)
    except Exception:
        logger.exception("EOD: assignment detection failed — continuing")
        assigned = []

    # 4. Build the summary from facts: trades, roll decisions, and what is coming.
    watchlist = list(effective_universe().get("watchlist", []))
    prev_watchlist = _load_yesterday_watchlist(today)
    watchlist_changed = prev_watchlist is None or prev_watchlist != watchlist
    trades = todays_trades(today, since=baseline.as_of if baseline else None)
    trades += assignment_trades(assigned)
    summary = _build_eod_summary(
        positions,
        account,
        realized_pnl,
        fill_count,
        0.0,
        watchlist,
        watchlist_changed,
        baseline=baseline,
        trades=trades,
        decisions=todays_decisions(today),
        watch=watch_items(positions, today, breach_delta=cfg.roll.trigger.breach_delta),
        next_session=next_trading_session(today),
    )
    logger.info(
        "EODSummary: realized=%.2f unrealized=%.2f delta=%.2f (since %s) fills=%d trades=%d",
        summary.realized_pnl,
        summary.unrealized_pnl,
        summary.unrealized_pnl_delta,
        summary.baseline_date,
        summary.fills_today,
        len(summary.trades),
    )

    # 5. Call Claude for a narrative (non-blocking on failure).
    narrative = write_journal_narrative(summary)

    # 6. Persist to DB.
    _write_journal(summary, narrative, fill_ids)

    # 6a'. The R6 mandate state for today, stored once (the scoreboard reads the journal above).
    _store_mandate_state(today)

    # 6a''. The gate canaries (Task 16): each admission limit rejects a synthetic opening built
    #       from today's book, or the P7 gate stays shut. Stores one row a day; never fatal.
    await _run_canaries_step(positions, account, today)
    gate_lines: list[str] = []
    if missed:
        gate_lines.append(_missed_line(missed))

    # 6a'''. The P7 stabilisation gate (Task 18), after the canaries and the mandate state: stored
    #         once a day; the risk-adding switches and Plan B's HP application read it.
    gate_line = await asyncio.to_thread(_gate_line, today)
    if gate_line:
        gate_lines.append(gate_line)

    # 6a''''. The activation ledger (Task 17): each control and the live signal that shows it works.
    activation_line = await asyncio.to_thread(_activation_line, today)
    if activation_line:
        gate_lines.append(activation_line)

    # 6b. Reconcile the verdict outcome ledger (deterministic, DB-only). Attaches realized
    #     outcomes to closed trades so the enrichment layer accumulates labeled history.
    #     Assignment is auto-detected by diffing the prior position snapshot against today's
    #     positions (Phase 4) — a vanished short whose underlying stock moved ~100×contracts is
    #     assigned, not expired-worthless. Today's snapshot is then saved as tomorrow's baseline.
    try:
        reconcile(assigned_candidate_ids={sh.candidate_id for sh in assigned})
        # C6: roll the assignment through to the wheel campaign so adjusted cost basis is
        # maintained (put assignment) / the campaign is flagged assigned (call assignment).
        for sh in assigned:
            mark_campaign_assigned(
                sh.underlying,
                assignment_price=sh.strike,
                right=sh.right,
                candidate_id=sh.candidate_id,
            )
        # Run 2 foundations Task 4: the broker ledger as a second, idempotent source. The diff
        # detector above never sees a rolled leg or one already booked flat (the GOOGL Oct 26
        # assignments); the window covers a Gateway outage of a week.
        mark_assignments_from_ledger(today - timedelta(days=10))
        # Run 2 foundations Task 3: a campaign whose name holds no short and no shares is over
        # (a put assigned and called away leaves its assigned flag and basis behind otherwise).
        # Review I1: an empty view straight after a held one is a failed portfolio sync, not a
        # flat book; read the previous EOD's snapshot BEFORE today's is saved.
        close_flat_campaigns(
            positions,
            today=today,
            previous_had_holdings=has_wheel_holdings(load_latest_position_snapshot(before=today)),
        )
        save_position_snapshot(today, positions)
    except Exception:
        logger.exception("EOD: ledger reconciliation failed — continuing")

    # 6c. Value the sizing counterfactual record (regime trims and blocks, floor lots, Claude's
    #     cuts): what each action's withheld contracts earned once their expiry settles. A human
    #     reads it (scripts/sizing_report.py); nothing in the trading path ever does.
    try:
        resolve_actions(datetime.now(UTC))
    except Exception:
        logger.exception("EOD: sizing counterfactual resolution failed — continuing")

    # 6d. The decision-episode record (Mastermind B1 Task 20): every point where Python decided
    #     and a menu of items could have been picked (an entry's size, a short's roll decision,
    #     a blocked lot, a repair proposal), then each episode valued once its outcome can be
    #     known. Both are idempotent, so the `eod_rerun` second pass writes and values nothing
    #     twice. A human reads the report (scripts/episode_report.py); nothing in the trading
    #     path ever does.
    #     Each run looks back five sessions (week review MM-5): a session whose own run was killed
    #     or skipped, or whose views arrived after its run, is recorded by a later one. The record
    #     is idempotent on ``episode_key``, so a day already recorded writes nothing new.
    for day in sorted({*last_sessions(today), *missed, today}):  # oldest first (R-11, MM-5)
        try:
            record_episodes(day)
        except Exception:
            logger.exception("EOD: decision-episode recording failed for %s — continuing", day)
    try:
        resolve_episodes(datetime.now(UTC))
    except Exception:
        logger.exception("EOD: decision-episode valuation failed — continuing")

    # 6e. Claude's rungs (Mastermind B1 Task 24): the breaker rule, then the pre-registered
    #     posterior and tail rules over the valued episodes. Demotion only: a lever never moves up
    #     here, and the trading path reads nothing it computes. A notice per demotion.
    try:
        await _demote_rungs_from_the_record(today)
    except Exception:
        logger.exception("EOD: Claude rung demotion failed — continuing")

    # 6f. The robust-RV lane's kill (week review W-16, Task 13): after the day's fills are reconciled
    #     and the position snapshot is saved. Trips the lane to record-only on a loss or a negative
    #     record; only a human reset clears it. Never fatal.
    await _vrp_lane_kill_step(today, positions, account)

    # 7. Send Telegram.
    await _send_eod_telegram(summary, narrative, gate_lines)
    # ...and what opened or stopped the day's puts, in plain words.
    await _send_put_day(today, positions, account)

    # 7a. Data-gated envelope switches: a PASSed replay/capture report in data/envelope_reports/
    #     turns its switch on (paper only) and the operator is told. Best-effort, never fatal.
    await _apply_envelope_reports()

    # 7a'. Book repair (risk-envelope Task 30): today's tap-only proposals, each with S10 and
    #      U_ew before and after; every stored proposal re-marked (tapped or not). Nothing is
    #      sent from here: a card's Approve is the only way any of it acts. Never fatal.
    #      P5 (b) (Run 2 foundations Task 19): the escalation is evaluated first (paper only); while
    #      it is active the new cards are must-answer cards, and every earlier pending one is
    #      posted again, so each session puts every unanswered proposal in front of the operator.
    escalation_pct = await _evaluate_escalation_step(account)
    try:
        from src.orchestrator.repair_cards import run_must_answer_step, run_repair_step

        await run_repair_step(positions, account, today=today, must_answer=escalation_pct)
        if escalation_pct is not None:
            await run_must_answer_step(escalation_pct, before=today)
    except Exception:
        logger.exception("EOD: repair proposals failed — continuing")

    # 7b. Trade ledger: pull recent executions from the IBKR Flex Web Service (spec R6).
    #     Reporting only — a Flex failure never fails the EOD report. Runs after the Telegram
    #     send (not before), so a slow Flex poll (up to 10 min) never delays the operator's
    #     report (controller ruling, Task 10 F9a).
    try:
        from src.ledger.flex import run_flex_pull

        await asyncio.to_thread(run_flex_pull)
    except Exception:
        logger.exception("EOD: trade-ledger Flex pull failed — continuing")

    # 8. Prune the write-only audit table so SQLite stays bounded. Forensics-only — no
    # production code reads it back, so a bounded window costs nothing operationally.
    # Also prune the intraday portfolio snapshots to the configured retention (P3-P4 M1)
    # — the web portfolio needs days of history, not years (a year needs a rollup).
    from src.storage.maintenance import backup_all_stores

    _retention_step(today)

    # 9. Backup of every store again at the end (the first was taken before the IBKR connect).
    await asyncio.to_thread(backup_all_stores)

    # 10. Completion heartbeat — an ISO-8601 UTC timestamp a later watchdog check can compare
    # against "today" (ET) to detect a run that silently never finished (Task 5).
    set_setting(EOD_COMPLETED_KEY, datetime.now(UTC).isoformat())

    logger.info("EOD report complete")


def main() -> None:
    from src.common.logging import setup_logging

    setup_logging("eod")
    asyncio.run(run())


if __name__ == "__main__":
    main()
