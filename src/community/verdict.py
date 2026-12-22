"""Python's verdict on one name, from its facts alone: TOO_RISKY, SKIP, WATCH or ADD.

The trading rules' own lines (option spread, open interest, implied against realised volatility,
the earnings blackout and the per-name caps) are read from ``config/risk_limits.yaml``; the risk
lines they do not set live in ``community.checks``. A figure that could not be measured can never
produce ADD. ADD means "worth considering": nothing is ever added by code.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from src.common.config import CommunityChecksCfg, CommunityRubricCfg, Config
from src.community import rubric as rubric_mod
from src.community.schemas import Baseline, TickerFacts, Verdict


@dataclass(frozen=True, slots=True)
class Rules:
    checks: CommunityChecksCfg
    max_spread_pct: float
    min_open_interest: int
    min_iv_rv: float
    earnings_blackout_days: int
    name_cap_pct: float
    large_cap_pct: float
    risk_units_cap_pct: float


def rules_from(cfg: Config) -> Rules:
    liquidity = cfg.risk.get("liquidity") or {}
    portfolio = cfg.risk.get("portfolio") or {}
    return Rules(
        checks=cfg.community.checks,
        max_spread_pct=float(liquidity.get("max_bid_ask_spread_pct", 10.0)),
        min_open_interest=int(liquidity.get("min_open_interest", 100)),
        min_iv_rv=float((cfg.risk.get("iv") or {}).get("min_iv_rv_ratio", 1.05)),
        earnings_blackout_days=int(
            (cfg.risk.get("events") or {}).get("earnings_blackout_days", 14)
        ),
        name_cap_pct=float(portfolio.get("max_collateral_per_ticker_pct", 10.0)),
        large_cap_pct=float(portfolio.get("max_pct_per_ticker_large", 25.0)),
        risk_units_cap_pct=float(portfolio.get("max_risk_units_per_ticker_pct", 5.0)),
    )


def _usd(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:,.1f}B"
    if value >= 1e6:
        return f"${value / 1e6:,.0f}M"
    return f"${value:,.0f}"


def _too_risky(f: TickerFacts, r: Rules) -> list[str]:
    out = []
    c = r.checks
    if f.leveraged:
        out.append(
            "leveraged or inverse fund: it decays over time, and being assigned leaves you holding it"
        )
    if f.price is not None and f.price < c.min_price:
        out.append(f"share price ${f.price:.2f} is under ${c.min_price:.0f}")
    if not f.is_etf and f.market_cap is not None and f.market_cap < c.min_market_cap_usd:
        out.append(f"small company (market value {_usd(f.market_cap)})")
    if f.realized_vol_pct is not None and f.realized_vol_pct > c.max_realized_vol_pct:
        out.append(f"the price swings very hard ({f.realized_vol_pct:.0f}% a year)")
    if f.max_daily_move_pct is not None and f.max_daily_move_pct > c.max_daily_move_pct:
        out.append(f"it moved {f.max_daily_move_pct:.0f}% in a single day recently")
    return out


def _skip(f: TickerFacts, r: Rules, *, reserved: bool) -> list[str]:
    out = []
    if reserved:
        out.append("reserved for the daily spreads book, so the wheel may not trade it")
    if f.option_income_fund:
        out.append("a fund that already sells options for income")
    if f.has_options is False and f.price is not None:
        out.append("no options are listed")
    if f.dollar_volume is not None and f.dollar_volume < r.checks.min_dollar_volume_usd:
        out.append(f"the shares trade too little ({_usd(f.dollar_volume)} a day)")
    if f.spread_pct is not None:
        if f.spread_pct > r.max_spread_pct:
            out.append(f"the option's buy and sell prices are too wide apart ({f.spread_pct:.0f}%)")
        if f.open_interest is not None and f.open_interest < r.min_open_interest:
            out.append(f"too little open interest in the put ({f.open_interest})")
    if f.collateral_pct is not None and f.collateral_pct > r.large_cap_pct:
        out.append(
            f"one put would tie up {f.collateral_pct:.0f}% of the account "
            f"(your limit is {r.large_cap_pct:.0f}%)"
        )
    return out


def _watch(f: TickerFacts, r: Rules) -> list[str]:
    out = []
    if f.price is None:
        out.append("no price data")
    elif f.realized_vol_pct is None or f.max_daily_move_pct is None:
        out.append("too little price history to judge its swings")
    if f.has_options is not False and (f.spread_pct is None or f.iv_pct is None):
        out.append("option prices could not be read, so premium and liquidity are unchecked")
    if f.price is not None and f.collateral_pct is None:
        out.append("account size unknown, so the size of one put is unchecked")
    if f.spread_pct is not None and f.open_interest is None:
        out.append("open interest unknown")
    if f.price is not None and f.dollar_volume is None:
        out.append("trading volume unknown")
    if not f.is_etf and f.price is not None and f.market_cap is None:
        out.append("company size unknown")
    if not f.is_etf and f.price is not None and f.next_earnings is None:
        out.append("next earnings date unknown, so the earnings blackout is unchecked")
    if f.below_high_pct is not None and f.below_high_pct > r.checks.max_drawdown_pct:
        out.append(f"it has fallen: {f.below_high_pct:.0f}% below its 1-year high")
    if f.iv_rv is not None and f.iv_rv < r.min_iv_rv:
        out.append(
            f"options are cheap for how much it moves ({f.iv_rv:.2f}x, you want {r.min_iv_rv:.2f}x)"
        )
    if f.days_to_earnings is not None and f.days_to_earnings <= r.earnings_blackout_days:
        out.append(f"earnings in {f.days_to_earnings} days")
    if f.risk_units_pct is not None and f.risk_units_pct > r.risk_units_cap_pct:
        out.append("one contract is more than your per-stock risk limit")
    return out


ADD_LABEL = "passes the rubric, liquidity and IV/RV"  # U-5: what "ADD" means, said plainly


def baseline(
    facts: TickerFacts,
    rules: Rules,
    *,
    reserved: bool = False,
    rubric: CommunityRubricCfg | None = None,
    les_names: Collection[str] = (),
) -> Baseline:
    """The most serious level with a reason wins; every reason is kept for the report.

    With a *rubric* (R-22) ADD also needs the rubric's KEEP on its six market rows: a WATCH or an
    unmeasured row caps the name at WATCH, a REMOVE row makes it TOO_RISKY."""
    risky, watch = _too_risky(facts, rules), _watch(facts, rules)
    if rubric is not None:
        _, rows = rubric_mod.market_verdict(facts, cfg=rubric, les_names=les_names)
        risky += [f"rubric: {r.text}" for r in rows if r.level == "remove"]
        watch += [f"rubric: {r.text}" for r in rows if r.level in ("watch", "unmeasured")]
    levels = (
        (Verdict.TOO_RISKY, risky),
        (Verdict.SKIP, _skip(facts, rules, reserved=reserved)),
        (Verdict.WATCH, watch),
    )
    verdict = next((level for level, reasons in levels if reasons), Verdict.ADD)
    reasons = [reason for _, found in levels for reason in found]
    if verdict is Verdict.ADD:
        reasons = [ADD_LABEL]
    notes = []
    pct = facts.collateral_pct
    if pct is not None and rules.name_cap_pct < pct <= rules.large_cap_pct:
        notes.append(f"one put needs a large-position slot ({pct:.0f}% of the account)")
    if "depositary" in facts.name.lower():
        notes.append("a foreign company's US listing, with extra delisting risk")
    return Baseline(verdict=verdict, reasons=reasons, notes=notes)


def suggest_lists(facts: TickerFacts, *, reserved: bool = False) -> list[str]:
    """Where a human would add it in universe.yaml (never ``actively_wheeling``)."""
    if reserved or facts.leveraged:
        return []
    return ["indexes" if facts.is_etf else "watchlist", "would_own"]


_INDUSTRY_TAGS = (
    ("semiconductor", "semis"),
    ("biotech", "biotech"),
    ("aerospace", "aerospace"),
    ("telecom", "telecom"),
)
_SECTOR_TAGS = {
    "Technology": "tech",
    "Communication Services": "tech",
    "Financial Services": "financials",
    "Healthcare": "healthcare",
    "Consumer Cyclical": "consumer",
    "Consumer Defensive": "consumer",
    "Energy": "energy",
    "Utilities": "utilities",
    "Industrials": "industrials",
    "Real Estate": "real_estate",
    "Basic Materials": "materials",
}
_FUND_TAGS = (
    ("digital asset", "crypto"),
    ("bond", "bonds"),
    ("government", "bonds"),
    ("technology", "tech"),
    ("health", "healthcare"),
    ("energy", "energy"),
    ("financial", "financials"),
    ("precious metals", "materials"),
    ("utilities", "utilities"),
)


def suggest_sector(facts: TickerFacts) -> str:
    """A suggested ``sectors:`` tag; "set by hand" when Python cannot tell."""
    if facts.is_etf:
        category = (facts.category or "").lower()
        return next((tag for word, tag in _FUND_TAGS if word in category), "index")
    industry = (facts.industry or "").lower()
    for word, tag in _INDUSTRY_TAGS:
        if word in industry:
            return tag
    return _SECTOR_TAGS.get(facts.sector or "", "set by hand")
