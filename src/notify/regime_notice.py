"""Telegram text for the market regime: change notices and the ``/regime`` status.

A regime change is persisted as an unsent ``RegimeChange`` by ``src/regime/refresh.py`` (wherever
the refresh ran: the scan, or the order poll at send time) and announced here by the scan, which
already talks to Telegram (ruling 7). A change found at send time therefore reaches the operator
on the next scan, at most 15 minutes later. Notices go to the same chat and thread as order
notifications (the trades/orders thread).

Plain text, no Markdown: the texts carry arrows, percentages and free-form reasons.
"""

from __future__ import annotations

import logging
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.analytics.regime import ORDER, classify_base
from src.common.config import RegimeCfg, RegimeThresholdsCfg, get_config, get_regime_cfg
from src.common.schemas import (
    IndexRegime,
    MarketRegime,
    OrderState,
    RegimeChange,
    RegimeState,
    Strategy,
)
from src.notify.robust_bot import RobustBot as Bot
from src.notify.sender import thread_id
from src.storage.db import session_scope
from src.storage.models import OrderRow
from src.storage.regime_state import mark_changes_sent, unsent_changes

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")


def _limits(regime: MarketRegime, cfg: RegimeCfg) -> str:
    """What the regime does to new CSPs, in words."""
    budget = cfg.csp.budget_multiplier[regime]
    per_trade = cfg.csp.per_trade_fraction[regime]
    daily = cfg.csp.max_new_per_day[regime]
    if daily is None:
        cap = "no daily limit on new CSPs"
    else:
        cap = f"at most {daily} new CSP{'' if daily == 1 else 's'} today"
    return f"CSP budget {budget:.0%}, per-trade {per_trade:.0%}, {cap}"


def holding_reasons(ir: IndexRegime, th: RegimeThresholdsCfg) -> list[str]:
    """What keeps the daily base above normal, each with what would lift it.

    Mirrors ``analytics/regime.py::classify_base`` over the inputs the base was classified from:
    a stale or missing field is never a reason. Today's reading can sit below the base, held by
    the easing rule (``regime/refresh.py``); that is a reason of its own.
    """
    inp = ir.inputs
    stale = set(inp.stale)
    out: list[str] = []
    vol = None if "vol" in stale else inp.vol
    if vol is not None:
        if vol >= th.vol_cautious:
            out.append(f"VIX {vol:.1f}: clears below {th.vol_cautious:g}")
        pct = None if "vol_pct_1y" in stale else inp.vol_pct_1y
        if pct is not None and pct >= th.vol_pct_cautious and vol >= th.vol_pct_min_vol:
            out.append(
                f"VIX at the {pct:.0f}th percentile of the year: clears below the "
                f"{th.vol_pct_cautious:g}th, or with VIX under {th.vol_pct_min_vol:g}"
            )
    term = None if "term_ratio" in stale else inp.term_ratio
    if term is not None and term >= th.term_stressed:
        out.append(f"VIX/VIX3M {term:.2f}: clears below {th.term_stressed:.2f}")

    close = None if "index_close" in stale else inp.index_close
    if "index_close" not in stale:  # the slow rules: any of them adds one notch
        dd = None if "drawdown_52w_pct" in stale else inp.drawdown_52w_pct
        if dd is not None and dd >= th.slow_drawdown_pct:
            line = f"{dd:.1f}% below the 52-week high"
            if close is not None and dd < 100:
                clears = close / (1 - dd / 100) * (1 - th.slow_drawdown_pct / 100)
                line = f"closed {close:.2f}, {line}: a close above {clears:.2f} clears it"
            out.append(line)
        if close is not None and inp.sma200 is not None and close < inp.sma200:
            out.append(
                f"closed {close:.2f}, under the 200-day average: a close above "
                f"{inp.sma200:.2f} clears it"
            )
        if (
            close is not None
            and inp.sma50 is not None
            and close < inp.sma50
            and inp.ret_1m_pct is not None
            and inp.ret_1m_pct <= th.slow_ret_1m_pct
        ):
            out.append(
                f"closed {close:.2f}, under the 50-day average {inp.sma50:.2f} with "
                f"{inp.ret_1m_pct:+.1f}% on the month: a close above the average clears it, "
                f"and so does a month better than {th.slow_ret_1m_pct:+.1f}%"
            )

    today, _ = classify_base(inp, th)
    if ORDER.index(today) < ORDER.index(ir.base):
        out.append(
            f"today's reading is only {today.value}: easing waits for {th.ease_contango_days} "
            f"closes in a row with VIX below VIX3M (now {inp.contango_streak}) and "
            f"{th.min_days_in_regime} days at {ir.base.value} (since {ir.base_since:%a %d %b})"
        )
    return out


def format_regime_change(c: RegimeChange, cfg: RegimeCfg, *, working_opens: int) -> str:
    """One line for a regime change, e.g. ``QQQ regime -> stressed (QQQ -2.9% today): CSP budget
    40%, per-trade 30%, at most 3 new CSPs today.``

    When the regime tightened and opening orders are already working at the broker, a second
    sentence says they are unchanged (spec section 5: the operator is told).
    """
    why = f" ({'; '.join(c.why)})" if c.why else ""
    text = f"{c.index} regime -> {c.after.value}{why}: {_limits(c.after, cfg)}."
    tightened = ORDER.index(c.after) > ORDER.index(c.before)
    if tightened and working_opens > 0:
        if working_opens == 1:
            text += (
                "\n1 opening order already working at the broker is unchanged; "
                "cancel it in IBKR if you want it smaller."
            )
        else:
            text += (
                f"\n{working_opens} opening orders already working at the broker are unchanged; "
                "cancel them in IBKR if you want them smaller."
            )
    return text


def working_csp_opens() -> int:
    """Opening CSP orders submitted or part-filled at the broker (not queued, not closes)."""
    try:
        strategy = func.json_extract(OrderRow.snapshot, "$.strategy")
        with session_scope() as s:
            return int(
                s.execute(
                    select(func.count())
                    .select_from(OrderRow)
                    .where(
                        OrderRow.state.in_([OrderState.SUBMITTED.value, OrderState.PARTIAL.value]),
                        strategy == Strategy.CASH_SECURED_PUT.value,
                    )
                ).scalar_one()
            )
    except Exception:
        log.warning("regime notice: could not count working opening orders", exc_info=True)
        return 0


def coalesce_changes(pending: list[RegimeChange]) -> list[RegimeChange]:
    """The net change per index across *pending*: flips that cancel out say nothing.

    2026-11-12: a circuit-breaker halt paused the scan, and twelve queued crisis <-> stressed
    flips went out together a day late. Several changes for one index become one, from the first
    ``before`` to the last ``after``, with the last reasons and how many changes it stands for.
    """
    out: list[RegimeChange] = []
    for index in dict.fromkeys(c.index for c in pending):
        mine = [c for c in pending if c.index == index]
        first, last = mine[0], mine[-1]
        if first.before == last.after:
            continue
        if len(mine) == 1:
            out.append(last)
            continue
        since = first.at.astimezone(_ET).strftime("%a %H:%M ET")
        out.append(
            last.model_copy(
                update={
                    "before": first.before,
                    "why": [*last.why, f"{len(mine)} changes since {since}"],
                }
            )
        )
    return out


async def send_regime_changes() -> int:
    """Announce the unsent regime changes on Telegram, netted per index, in one message.

    Returns how many changes were marked sent. Best-effort: with no bot token, or when Telegram
    fails, the changes stay unsent and are retried on the next call. Only the changes read here
    are flagged, so one appended while this ran is not lost.
    """
    pending = unsent_changes()
    if not pending:
        return 0
    net = coalesce_changes(pending)
    if not net:  # every flip cancelled out: nothing to tell the operator
        mark_changes_sent(pending)
        return len(pending)
    cfg = get_config()
    token = cfg.secrets.telegram_bot_token
    chat_id = str(cfg.secrets.telegram_chat_id)
    if not token or not chat_id:
        return 0
    regime_cfg = get_regime_cfg()
    working = working_csp_opens()
    thread = thread_id(cfg.secrets.telegram_thread_account)
    text = "\n\n".join(format_regime_change(c, regime_cfg, working_opens=working) for c in net)
    try:
        async with Bot(token=token) as bot:
            await bot.send_message(chat_id=chat_id, message_thread_id=thread, text=text)
    except Exception:
        log.warning("regime notice: sending failed — will retry on the next scan", exc_info=True)
        return 0
    mark_changes_sent(pending)
    return len(pending)


def format_regime_status(
    state: RegimeState,
    cfg: RegimeCfg,
    *,
    suspended: bool,
    resumes_on: date | None = None,
) -> str:
    """The ``/regime`` reply: both indices, the limits each implies, and whether they apply."""
    as_of = state.as_of.astimezone(_ET).strftime("%H:%M")
    lines = [f"Market regime (as of {as_of} ET)", ""]
    for ir in (state.spy, state.qqq):
        head = f"{ir.index}: {ir.effective.value}"
        if "no_data" in ir.escalated_by:
            head += " (no market data yet: assumed normal until it can be read)"
        elif ir.eased_by_bottoming:
            head += f" (daily base {ir.base.value}, eased one notch by a bottoming signal)"
        elif ir.effective != ir.base:
            raised = "; ".join(ir.escalated_by) or "intraday"
            head += f" (daily base {ir.base.value}, raised today: {raised})"
        lines.append(head)
        lines.append(f"  {_limits(ir.effective, cfg)}.")
        inp = ir.inputs
        facts: list[str] = []
        if inp.vol is not None:
            facts.append(f"VIX {inp.vol:.1f}")
        if inp.term_ratio is not None:
            facts.append(f"VIX/VIX3M {inp.term_ratio:.2f}")
        if inp.day_change_pct is not None:
            facts.append(f"{ir.index} {inp.day_change_pct:+.1f}% today")
        if facts:
            lines.append("  " + ", ".join(facts))
        if inp.stale:
            lines.append("  stale inputs: " + ", ".join(inp.stale))
        if ir.base != MarketRegime.NORMAL:
            lines.extend(f"  Held by: {reason}." for reason in holding_reasons(ir, cfg.thresholds))
    lines.append("")
    lines.append("Tech-linked names follow the stricter of the two; every other name follows SPY.")
    if not cfg.enabled:
        lines.append("Regime limits are switched off in risk_limits.yaml (regime.enabled: false).")
    elif suspended:
        until = (
            f" until the next trading day's base ({resumes_on.isoformat()})" if resumes_on else ""
        )
        lines.append(f"Regime limits are SUSPENDED today{until}. /regime on resumes them now.")
    else:
        lines.append("Regime limits are active. /regime off suspends them for today.")
    return "\n".join(lines)
