"""Persistence for assessed contracts — what the scan looked at and why it passed.

Every scan prices contracts and sets most of them aside. Until now that decision left no
durable trace: generator-stage filters emitted an aggregate log counter, gate-stage verdicts
were in-memory only, and dedupe/top-N losers vanished entirely. So a question like "why did
NVDA never produce a CSP in July — was it IV rank, the delta band, or did it keep losing the
slot to a better strike?" had no answer once the Telegram status message rolled over.

This module writes one :class:`RiskVerdictRow` per assessed contract per run. Read-only
forensics and calibration data for the ideal zone; nothing in the pipeline reads it back, so
it can never affect a trading decision.

Best-effort throughout: a write failure is logged and swallowed. Losing an audit row must
never abort a scan.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from src.common.schemas import AssessedContract
from src.storage.db import session_scope
from src.storage.models import RiskVerdictDailyRow, RiskVerdictRow

log = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")


def record_assessments(run_id: str, assessed: list[AssessedContract]) -> int:
    """Persist every contract *assessed* during run *run_id*. Returns the number written."""
    if not assessed:
        return 0
    try:
        rows = [_to_row(run_id, item) for item in assessed]
        with session_scope() as s:
            s.add_all(rows)
        return len(rows)
    except Exception:
        log.warning("record_assessments(%s) failed — audit trail skipped", run_id, exc_info=True)
        return 0


def rollup_daily(upto: date) -> int | None:
    """Count every ET day before *upto* that has ``risk_verdicts`` rows and no rollup yet into
    ``risk_verdict_daily`` (stage, reason, n); returns the rows written (Run 2 foundations Task 5,
    R-A6). A rejected verdict counts each of its reasons once, a passed one counts ``pass``. A day
    already rolled up is never touched, and *upto*'s own day (still filling) is never rolled up.
    Never raises: a failure logs and returns ``None`` (review M2), which is not the same as ``0``
    ("nothing to roll up"); the EOD skips the purge on ``None`` so a day whose counts were not
    saved keeps its source rows."""
    try:
        with session_scope() as s:
            done = {d for (d,) in s.execute(select(RiskVerdictDailyRow.day).distinct()).all()}
            counts: dict[tuple[date, str, str], int] = {}
            for at, stage, verdict, reasons in s.execute(
                select(
                    RiskVerdictRow.created_at,
                    RiskVerdictRow.stage,
                    RiskVerdictRow.verdict,
                    RiskVerdictRow.reasons,
                )
            ).all():
                day = at.replace(tzinfo=UTC).astimezone(_ET).date()
                if day >= upto or day in done:
                    continue
                labels = ["pass"] if (verdict or "").lower() == "pass" else list(reasons or [])
                for reason in labels:
                    key = (day, stage or "", str(reason)[:48])
                    counts[key] = counts.get(key, 0) + 1
            s.add_all(
                RiskVerdictDailyRow(day=d, stage=st, reason=r, n=n)
                for (d, st, r), n in counts.items()
            )
        return len(counts)
    except Exception:
        log.exception("risk_verdicts daily rollup failed")
        return None


def purge_old_risk_verdicts(days: int = 14, *, now: datetime | None = None) -> int:
    """Delete assessment rows past their retention. Returns the number deleted.

    ``stage = 'generator'`` rows (99% of the table, ~3 MB a day of JSON) keep *days* days. Every
    other stage keeps *days* days too unless a run boundary exists, in which case none at or
    after the retention floor (the previous run's start) is deleted (Run 2 foundations Task 5,
    R-A6). An unreadable boundary table keeps those stages whole. A scan writes hundreds of rows
    per run and ~26 runs a day, so without pruning this table would dominate the database.
    """
    now = now or datetime.now(UTC)
    cutoff = (now - timedelta(days=days)).replace(tzinfo=None)
    try:
        from src.storage.run_boundary import retention_floor

        floor = retention_floor()
        other_cutoff: datetime | None = (
            cutoff if floor is None else min(cutoff, floor.replace(tzinfo=None))
        )
    except Exception:
        log.warning("run boundary unreadable: keeping every non-generator verdict", exc_info=True)
        other_cutoff = None
    try:
        with session_scope() as s:
            deleted = (
                s.query(RiskVerdictRow)
                .filter(RiskVerdictRow.stage == "generator", RiskVerdictRow.created_at < cutoff)
                .delete(synchronize_session=False)
            )
            if other_cutoff is not None:
                deleted += (
                    s.query(RiskVerdictRow)
                    .filter(
                        or_(RiskVerdictRow.stage != "generator", RiskVerdictRow.stage.is_(None)),
                        RiskVerdictRow.created_at < other_cutoff,
                    )
                    .delete(synchronize_session=False)
                )
        if deleted:
            log.info("Pruned %d risk_verdicts row(s) past retention (%d days)", deleted, days)
        return int(deleted or 0)
    except Exception:
        log.exception("risk_verdicts purge failed")
        return 0


def _quote_spread_pct(bid: float | None, ask: float | None) -> float | None:
    """Same formula as ``OptionQuote.spread_pct``, recomputed from the candidate's own
    denormalized bid/ask since a persisted row never holds an ``OptionQuote``."""
    if bid is None or ask is None:
        return None
    mid = (bid + ask) / 2
    if not mid:
        return None
    return round((ask - bid) / mid * 100, 2)


def _to_row(run_id: str, item: AssessedContract) -> RiskVerdictRow:
    cand = item.candidate
    zone = cand.ideal
    return RiskVerdictRow(
        candidate_id=cand.candidate_id,
        run_id=run_id,
        symbol=cand.underlying,
        strategy=cand.strategy.value,
        strike=cand.strike,
        expiry=cand.expiry,
        verdict="pass" if item.passed else "reject",
        stage=item.stage.value,
        reasons=list(item.reasons),
        blended_score=cand.blended_score,
        premium=cand.premium,
        ideal_lo=zone.strike_lo if zone else None,
        ideal_hi=zone.strike_hi if zone else None,
        min_credit=zone.min_credit if zone else None,
        liquidity={
            "bid": cand.quote_bid,
            "ask": cand.quote_ask,
            "spread_pct": _quote_spread_pct(cand.quote_bid, cand.quote_ask),
            "open_interest": cand.open_interest,
            "volume": cand.option_volume,
        },
    )
