"""The "solid stock" rubric (W-14, spec §9.2): a KEEP / WATCH / REMOVE verdict for a name from fixed rows.

Pure and deterministic: figures in, a verdict and its rows out. The thresholds are
``community.rubric.*``, set by a human. The verdict is advisory (the report says what to change; the
operator edits ``universe.yaml`` by hand) and nothing here can be changed by Claude, whose one line per
name is shown the figures and the verdict. The same six market rows gate a candidate's ADD (R-22).

* REMOVE: any row reads REMOVE. KEEP: every row reads KEEP. WATCH: anything else.
* An unreadable figure is "unmeasured" and never a pass: a name with an unmeasured row is at most WATCH
  (unless another row says REMOVE).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Literal, NamedTuple

from src.common.config import CommunityRubricCfg
from src.community.schemas import TickerFacts

Level = Literal["keep", "watch", "remove", "unmeasured"]
Verdict = Literal["KEEP", "WATCH", "REMOVE"]


class RowResult(NamedTuple):
    name: str
    level: Level
    text: str


def _usd(value: float) -> str:
    return f"${value / 1e9:,.1f}B" if abs(value) >= 1e9 else f"${value / 1e6:,.0f}M"


def _graded(
    name: str,
    value: float | None,
    *,
    keep_max: float,
    remove_over: float,
    text: str,
    unit: str,
) -> RowResult:
    """Lower is better: KEEP at or under ``keep_max``, REMOVE over ``remove_over``, else WATCH."""
    if value is None:
        return RowResult(name, "unmeasured", f"{text} could not be measured")
    shown = f"{text} {value:.0f}{unit}"
    if value > remove_over:
        return RowResult(name, "remove", f"{shown} (over {remove_over:g}{unit})")
    if value > keep_max:
        return RowResult(name, "watch", f"{shown} (a keep needs {keep_max:g}{unit} or less)")
    return RowResult(name, "keep", shown)


def _vol(f: TickerFacts, cfg: CommunityRubricCfg) -> RowResult:
    return _graded(
        "volatility",
        f.vol_1y_pct,
        keep_max=cfg.keep_max_vol_pct,
        remove_over=cfg.remove_vol_pct,
        text="1-year volatility",
        unit="%",
    )


def _fall(f: TickerFacts, cfg: CommunityRubricCfg) -> RowResult:
    return _graded(
        "worst fall",
        f.worst_fall_1y_pct,
        keep_max=cfg.keep_max_fall_pct,
        remove_over=cfg.remove_fall_pct,
        text="worst fall from a 1-year high",
        unit="%",
    )


def _moves(f: TickerFacts, cfg: CommunityRubricCfg) -> RowResult:
    days = f.move_days_1y
    if days is None:
        return RowResult("big-move days", "unmeasured", "large-move days could not be measured")
    shown = f"{days:.0f} days of {cfg.move_day_pct:g}%+ moves in a year"
    if days > cfg.remove_move_days:
        return RowResult("big-move days", "remove", f"{shown} (over {cfg.remove_move_days})")
    if days > cfg.keep_max_move_days:
        return RowResult(
            "big-move days", "watch", f"{shown} (a keep needs {cfg.keep_max_move_days} or fewer)"
        )
    return RowResult("big-move days", "keep", shown)


def _size(f: TickerFacts, cfg: CommunityRubricCfg) -> RowResult:
    if f.is_etf:
        if f.leveraged:
            return RowResult("size", "keep", "a fund (its leverage is judged on its own row)")
        return RowResult("size", "keep", "an unleveraged fund")
    cap = f.market_cap
    if cap is None:
        return RowResult("size", "unmeasured", "market value could not be measured")
    if cap < cfg.remove_cap_usd:
        return RowResult(
            "size", "remove", f"market value {_usd(cap)} (under {_usd(cfg.remove_cap_usd)})"
        )
    if cap < cfg.keep_min_cap_usd:
        return RowResult(
            "size", "watch", f"market value {_usd(cap)} (a keep needs {_usd(cfg.keep_min_cap_usd)})"
        )
    return RowResult("size", "keep", f"market value {_usd(cap)}")


def _profit(f: TickerFacts, cfg: CommunityRubricCfg) -> RowResult:
    if f.is_etf:
        return RowResult("profitability", "keep", "a fund: no operating cash flow to judge")
    ocf, fcf = f.ocf_ttm, f.fcf_ttm
    if ocf is None:
        return RowResult("profitability", "unmeasured", "operating cash flow could not be measured")
    if ocf > 0:
        return RowResult("profitability", "keep", f"operating cash flow {_usd(ocf)} a year")
    if ocf < 0 and fcf is None:
        return RowResult(
            "profitability",
            "unmeasured",
            f"operating cash flow is {_usd(ocf)}; free cash flow unknown",
        )
    if ocf < 0 and fcf is not None and fcf < 0:
        return RowResult(
            "profitability",
            "remove",
            f"loses cash: operating cash flow {_usd(ocf)}, free cash flow {_usd(fcf)}",
        )
    return RowResult(
        "profitability", "watch", f"operating cash flow {_usd(ocf)} a year is not positive"
    )


def _leverage(f: TickerFacts, les_names: Collection[str]) -> RowResult:
    if not f.leveraged:
        return RowResult("leverage", "keep", "not a leveraged fund")
    if f.symbol.upper() in {s.upper() for s in les_names}:
        return RowResult(
            "leverage", "keep", "a leveraged fund, but one the leveraged-entry rule governs"
        )
    return RowResult("leverage", "remove", "a leveraged fund outside the leveraged-entry rule")


def _tradable(tradable: tuple[float | None, int], cfg: CommunityRubricCfg) -> RowResult:
    share, rows = tradable
    if share is None or rows < cfg.min_tradable_rows:
        return RowResult(
            "tradability",
            "unmeasured",
            f"only {rows} in-band option rows in the 14 days kept (needs {cfg.min_tradable_rows})",
        )
    if share <= 0:
        return RowResult(
            "tradability", "remove", "0% over the 14 days kept passed the liquidity rule"
        )
    shown = f"{share * 100:.0f}% of in-band strikes passed the liquidity rule"
    if share < cfg.keep_min_tradable_share:
        return RowResult(
            "tradability",
            "watch",
            f"{shown} (a keep needs {cfg.keep_min_tradable_share * 100:.0f}%)",
        )
    return RowResult("tradability", "keep", shown)


def _active(active: float | None, cfg: CommunityRubricCfg) -> RowResult:
    if active is None:
        return RowResult("activity", "unmeasured", "no risk-gate records to read")
    sessions = cfg.activity_sessions
    if active <= 0:
        return RowResult(
            "activity", "remove", f"never reached the risk gate in the last {sessions} sessions"
        )
    shown = f"reached the risk gate on {active * 100:.0f}% of the last {sessions} sessions"
    if active < cfg.keep_min_active_share:
        return RowResult(
            "activity", "watch", f"{shown} (a keep needs {cfg.keep_min_active_share * 100:.0f}%)"
        )
    return RowResult("activity", "keep", shown)


def _decide(rows: list[RowResult]) -> Verdict:
    levels = {r.level for r in rows}
    if "remove" in levels:
        return "REMOVE"
    return "KEEP" if levels == {"keep"} else "WATCH"


def _market_rows(
    f: TickerFacts, les_names: Collection[str], cfg: CommunityRubricCfg
) -> list[RowResult]:
    return [
        _vol(f, cfg),
        _fall(f, cfg),
        _moves(f, cfg),
        _size(f, cfg),
        _profit(f, cfg),
        _leverage(f, les_names),
    ]


def member_verdict(
    facts: TickerFacts,
    *,
    tradable: tuple[float | None, int],
    active: float | None,
    les_names: Collection[str],
    cfg: CommunityRubricCfg,
) -> tuple[Verdict, list[RowResult]]:
    """The verdict on a current universe name: the six market rows, then tradability and activity."""
    rows = [*_market_rows(facts, les_names, cfg), _tradable(tradable, cfg), _active(active, cfg)]
    return _decide(rows), rows


def market_verdict(
    facts: TickerFacts, *, cfg: CommunityRubricCfg, les_names: Collection[str] = ()
) -> tuple[Verdict, list[RowResult]]:
    """The six market rows only: what a candidate must pass for ADD (tradability and activity need
    the wheel's own records and apply to current members alone)."""
    rows = _market_rows(facts, les_names, cfg)
    return _decide(rows), rows


def failing(rows: list[RowResult]) -> list[RowResult]:
    """The rows that are not KEEP, REMOVE rows first."""
    order = {"remove": 0, "watch": 1, "unmeasured": 2}
    return sorted((r for r in rows if r.level != "keep"), key=lambda r: order[r.level])


def line(verdict: Verdict, rows: list[RowResult]) -> str:
    """One plain sentence from the rows that do not hold. Python's, so it cannot disagree with the
    verdict it sits beside."""
    bad = failing(rows)
    if not bad:
        return "Every row holds."
    lead = {"REMOVE": "Fails on", "WATCH": "Not a clear keep:", "KEEP": "Holds, but"}[verdict]
    return f"{lead} " + "; ".join(r.text for r in bad[:3]) + "."
