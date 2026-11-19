"""The scorecard: one pure function from inputs and config to Part 1 of a ticker file.

docs/superpowers/specs/2026-10-28-value-swing-book-design.md §6.3-6.7, §6.9. No I/O: the API
may import this module and compute a ticker file during a request (tests/test_value_fence.py).
"""

from __future__ import annotations

from statistics import median

from src.common.config import ValueCfg
from src.common.schemas import MarketRegime
from src.common.value_types import ValueInputs
from src.value import gates, timing, valuation
from src.value.metrics import Year, cagr, last_n, median_of, roic, stdev_of
from src.value.ruleset import ruleset_id
from src.value.schemas import (
    Check,
    CompanyClass,
    Fingerprint,
    GateState,
    ListEvaluation,
    ListName,
    MethodValue,
    ValueScorecard,
    Verdict,
    combine,
)

_FINANCIAL: tuple[CompanyClass, ...] = ("bank", "insurer")


def _regime(inputs: ValueInputs) -> MarketRegime:
    try:
        return MarketRegime(inputs.regime)
    except ValueError:
        return MarketRegime.NORMAL


def fingerprint(inputs: ValueInputs, version: str, digest: str) -> Fingerprint:
    fin, price = inputs.financials, inputs.price
    return Fingerprint(
        latest_accn=fin.latest_accn if fin else None,
        latest_filed=fin.latest_filed if fin else None,
        price_date=price.as_of if price else None,
        price_close=price.close if price else None,
        regime=inputs.regime,
        ruleset_version=version,
        ruleset_hash=digest,
    )


def _ttm(inputs: ValueInputs, item: str) -> float | None:
    point = inputs.financials.ttm.get(item) if inputs.financials else None
    return point.value if point is not None else None


def per_share_count(inputs: ValueInputs, years: list[Year]) -> float | None:
    """The newest weighted diluted count (a 10-Q's, else the last fiscal year's)."""
    fin = inputs.financials
    if fin is not None and fin.shares_latest:
        return fin.shares_latest
    return years[0].shares if years else None


def _median_margin_base(
    inputs: ValueInputs, years: list[Year], sbc_share: float
) -> tuple[float | None, float | None]:
    """The cyclical path's base and the median margin it is built from: the 5-year median of
    (FCF less *sbc_share* of SBC) / revenue, times TTM revenue. ``(None, None)`` without a
    margin or a TTM revenue."""
    margins = [
        (y.fcf - sbc_share * (y.sbc or 0.0)) / y.revenue
        for y in years[:5]
        if y.fcf is not None and y.revenue
    ]
    revenue = _ttm(inputs, "revenue")
    if not margins or revenue is None:
        return None, None
    med = median(margins)
    return med * revenue, med


def _capex_ramp(inputs: ValueInputs, years: list[Year], min_ratio: float) -> bool:
    """True when the TTM capex-to-operating-cash-flow ratio is at least *min_ratio* times the
    median of the same ratio over the newest five filed years (O-G2, operator ruling 2026-11-20):
    a capex ramp. It needs a positive TTM operating cash flow, a TTM capex and at least one filed
    year with both and a positive OCF, whose median ratio is positive; anything else (no capex or
    OCF history, a non-positive OCF) reads as no ramp."""
    ocf, capex = _ttm(inputs, "operating_cash_flow"), _ttm(inputs, "capital_expenditure")
    if ocf is None or capex is None or ocf <= 0.0:
        return False
    ratios = [
        y.capex / y.ocf
        for y in years[:5]
        if y.ocf is not None and y.capex is not None and y.ocf > 0.0
    ]
    if not ratios or median(ratios) <= 0.0:
        return False
    return capex / ocf >= min_ratio * median(ratios)


def _ttm_trough(
    inputs: ValueInputs,
    years: list[Year],
    sbc_share: float,
    median_margin: float | None,
    min_share: float,
    capex_ramp_min_ratio: float,
) -> bool:
    """True when the TTM FCF margin, on the same SBC basis as the base, is under *min_share* of
    the 5-year median margin (Run 2 Task 29, operator ruling R-G1) **and** the margin collapse
    coincides with a capex ramp (``_capex_ramp``, operator ruling O-G2): a capex-ramp trough, not a
    deteriorating business. It needs a positive median and a TTM FCF and revenue; anything else
    reads as no trough."""
    if min_share <= 0.0 or median_margin is None or median_margin <= 0.0:
        return False
    fcf, revenue = gates.ttm_fcf(inputs), _ttm(inputs, "revenue")
    if fcf is None or not revenue or revenue <= 0.0:
        return False
    ttm_margin = (fcf - sbc_share * (_ttm(inputs, "sbc") or 0.0)) / revenue
    return ttm_margin < min_share * median_margin and _capex_ramp(
        inputs, years, capex_ramp_min_ratio
    )


def normalised_fcf(
    inputs: ValueInputs,
    years: list[Year],
    company_class: CompanyClass,
    sbc_share: float,
    ttm_margin_min_share: float = 0.0,
    capex_ramp_min_ratio: float = 1.5,
) -> float | None:
    """TTM FCF less *sbc_share* of TTM SBC; for a cyclical, the 5-year median of that margin
    times TTM revenue. Untagged SBC counts as zero. An operating name whose TTM margin is under
    *ttm_margin_min_share* of its own 5-year median, while its TTM capex-to-OCF ratio is at least
    *capex_ramp_min_ratio* times its own 5-year median, takes the cyclical base too (a capex-ramp
    trough is not the steady state; a share of 0, the default, never resets)."""
    if company_class == "cyclical":
        return _median_margin_base(inputs, years, sbc_share)[0]
    if company_class == "operating" and ttm_margin_min_share > 0.0:
        base, med = _median_margin_base(inputs, years, sbc_share)
        if base is not None and _ttm_trough(
            inputs, years, sbc_share, med, ttm_margin_min_share, capex_ramp_min_ratio
        ):
            return base
    fcf = gates.ttm_fcf(inputs)
    if fcf is None:
        return None
    return fcf - sbc_share * (_ttm(inputs, "sbc") or 0.0)


def _fcf_ps_series(years: list[Year]) -> list[float | None]:
    return [None if y.fcf is None or not y.shares else y.fcf / y.shares for y in years]


def _fcf_margins(years: list[Year], sbc_share: float) -> list[float | None]:
    return [
        None if y.fcf is None or not y.revenue else (y.fcf - sbc_share * (y.sbc or 0.0)) / y.revenue
        for y in years
    ]


def claude_inputs(
    inputs: ValueInputs, years: list[Year], per_share: float | None, growth_sbc_share: float
) -> dict[str, float | None]:
    """What Claude's drivers are bounded by and Python's kill-trigger menu reads (spec §8.2,
    §8.4), all from filed history: the normalised FCF margin's 5-year median and best on each
    list's SBC basis (all of it for deep value, ``growth_sbc_share`` for quality growth), TTM
    revenue per share, and the newest year's revenue growth and gross margin (fractions)."""
    out: dict[str, float | None] = {}
    for prefix, share in (("fcf", 1.0), ("gfcf", growth_sbc_share)):
        margins = last_n(_fcf_margins(years, share))
        out[f"{prefix}_margin_median_5y"] = median(margins) if margins else None
        out[f"{prefix}_margin_best_5y"] = max(margins) if margins else None
    revenue = _ttm(inputs, "revenue")
    out["revenue_ps_ttm"] = None if revenue is None or not per_share else revenue / per_share
    newest, prior = (years[0], years[1]) if len(years) > 1 else (None, None)
    out["revenue_growth_1y"] = (
        newest.revenue / prior.revenue - 1.0
        if newest is not None and prior is not None and newest.revenue and prior.revenue
        else None
    )
    out["gross_margin_latest"] = years[0].gross_margin if years else None
    return out


def _verdict(
    health: GateState,
    health_checks: list[Check],
    entry: GateState,
    fair: float | None,
    price: float,
    ceiling: float | None,
    timing_state: GateState,
) -> tuple[Verdict, list[str]]:
    if health == "fail":
        failed = [c.id for c in health_checks if c.state == "fail"]
        return "NO", [f"health gate failed: {', '.join(failed)}"]
    if health == "unknown":
        unknown = [c.id for c in health_checks if c.state == "unknown"]
        return "UNKNOWN", [f"health gate unknown: {', '.join(unknown)}"]
    if entry != "pass":
        return "NO", [f"entry rule {entry}"]
    if fair is None or ceiling is None:
        return "NO", ["no fair value"]
    if price > ceiling:
        return "WAIT", [f"price {price:.2f} above the entry ceiling {ceiling:.2f}"]
    if timing_state != "pass":
        return "WATCH", [f"cheap enough; timing {timing_state}"]
    return "READY", ["healthy, cheap enough, timing passes"]


def _evaluate(
    list_name: ListName,
    *,
    inputs: ValueInputs,
    cfg: ValueCfg,
    health: GateState,
    health_checks: list[Check],
    entry_checks: list[Check],
    methods: list[MethodValue],
    use: tuple[str, ...],
    timing_checks: list[Check],
) -> ListEvaluation:
    rules = cfg.rules
    assert inputs.price is not None
    price = inputs.price.close
    required = getattr(rules.margin_of_safety, list_name)[_regime(inputs)]
    entry = combine(entry_checks) if entry_checks else "pass"
    fair = valuation.fair_value(methods, use)
    mos = None if fair is None else (fair - price) / fair
    ceiling = None if fair is None else fair * (1.0 - required / 100.0)
    timing_state = combine(timing_checks)
    verdict, reasons = _verdict(health, health_checks, entry, fair, price, ceiling, timing_state)
    return ListEvaluation(
        list_name=list_name,
        entry=entry,
        entry_checks=entry_checks,
        methods=methods,
        fair_value=fair,
        required_mos_pct=required,
        margin_of_safety=mos,
        entry_ceiling=ceiling,
        timing=timing_state,
        timing_checks=timing_checks,
        verdict=verdict,
        reasons=reasons,
        mos_review=mos is not None and mos * 100.0 > rules.margin_of_safety.review_above_pct,
    )


def growth_entry_checks(inputs: ValueInputs, years: list[Year], cfg: ValueCfg) -> list[Check]:
    """Spec §6.0: 5-year revenue CAGR >= 10% (or FCF/share CAGR >= 10%), 5-year median ROIC
    >= 15%, gross-margin standard deviation <= 5 points."""
    q = cfg.rules.quality_growth
    rev = cagr([y.revenue for y in years])
    fcf_ps = cagr(_fcf_ps_series(years))
    grows = [g for g in (rev, fcf_ps) if g is not None]
    if not grows:
        growth = Check(id="growth.cagr", state="unknown", threshold=q.revenue_cagr_min_pct)
    else:
        ok = (rev is not None and rev * 100 >= q.revenue_cagr_min_pct) or (
            fcf_ps is not None and fcf_ps * 100 >= q.fcf_ps_cagr_min_pct
        )
        growth = Check(
            id="growth.cagr",
            state="pass" if ok else "fail",
            actual=max(grows) * 100,
            threshold=q.revenue_cagr_min_pct,
            detail=f"revenue {_pct(rev)}, FCF/share {_pct(fcf_ps)}",
        )
    roic_med = median_of([roic(y) for y in years])
    gm_sd = stdev_of([y.gross_margin for y in years])
    return [
        growth,
        gates.check_at_least(
            "growth.roic_median",
            None if roic_med is None else roic_med * 100,
            q.roic_median_min_pct,
        ),
        gates.check_at_most(
            "growth.gross_margin_stdev",
            None if gm_sd is None else gm_sd * 100,
            q.gross_margin_stdev_max_pts,
        ),
    ]


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def build_scorecard(inputs: ValueInputs, cfg: ValueCfg) -> ValueScorecard:
    """Part 1 of the ticker file for one name. Never raises on missing data: it says UNKNOWN."""
    version, digest = ruleset_id(cfg)
    rules = cfg.rules
    card = ValueScorecard(
        symbol=inputs.symbol,
        as_of=inputs.as_of,
        ruleset_version=version,
        ruleset_hash=digest,
        company_class="etf" if inputs.classification.is_etf else "operating",
        classification=inputs.classification,
        data_quality="unknown",
        price=inputs.price.close if inputs.price else None,
        fingerprint=fingerprint(inputs, version, digest),
    )
    if inputs.classification.is_etf:
        return card.model_copy(
            update={"data_quality": "not_applicable", "not_applicable_reason": "ETF"}
        )

    years, shares = gates.build_years_for(inputs)
    dq_checks = gates.data_quality(inputs, years, shares, rules)
    dq = combine(dq_checks)
    company_class = gates.classify(inputs, years, rules)
    count = gates.edgar_shares(inputs)
    edgar_cap = count * inputs.price.close if count and inputs.price else None
    card = card.model_copy(
        update={
            "company_class": company_class,
            "data_quality": dq,
            "data_quality_checks": dq_checks,
            "market_cap_edgar": edgar_cap,
            "adjustments": shares.adjustments,
        }
    )
    if dq != "pass":
        return card
    assert inputs.price is not None

    v = rules.valuation
    nfcf = normalised_fcf(
        inputs, years, company_class, 1.0, v.ttm_margin_min_share, v.capex_ramp_min_ratio
    )
    gfcf = normalised_fcf(
        inputs,
        years,
        company_class,
        v.growth_sbc_share,
        v.ttm_margin_min_share,
        v.capex_ramp_min_ratio,
    )
    per_share = per_share_count(inputs, years)
    nfcf_ps = None if nfcf is None or not per_share else nfcf / per_share
    gfcf_ps = None if gfcf is None or not per_share else gfcf / per_share
    realised = cagr(_fcf_ps_series(years))
    implied = (
        None
        if nfcf_ps is None
        else valuation.implied_growth(
            inputs.price.close, nfcf_ps, v.discount_rate_deep, v.terminal_growth, v.dcf_years
        )
    )
    metrics: dict[str, float | None] = {
        "fcf_ttm": gates.ttm_fcf(inputs),
        "sbc_ttm": _ttm(inputs, "sbc"),
        "revenue_ttm": _ttm(inputs, "revenue"),
        "normalised_fcf_ps": nfcf_ps,
        "growth_fcf_ps": gfcf_ps,
        "per_share_count": per_share,
        "net_debt": gates.net_debt_latest(inputs),
        "roic_median_5y": median_of([roic(y) for y in years]),
        "gross_margin_stdev_5y": stdev_of([y.gross_margin for y in years]),
        "revenue_cagr_5y": cagr([y.revenue for y in years]),
        # Part 5: the value gate's liquidity check (spec §9.4 `illiquid`), 20-day dollar volume
        "adv_dollar_20": inputs.price.adv_dollar_20,
    }
    metrics.update(claude_inputs(inputs, years, per_share, v.growth_sbc_share))
    card = card.model_copy(
        update={
            "metrics": metrics,
            "reverse_dcf_implied_growth": implied,
            "realised_fcf_ps_cagr": realised,
        }
    )
    if company_class == "reit":
        return card.model_copy(update={"not_applicable_reason": "REIT: FFO is not reliably tagged"})
    if company_class not in _FINANCIAL and gates.preprofit(years, rules):
        return card.model_copy(update={"not_applicable_reason": "pre-profit"})

    deep_use: tuple[str, ...]
    if company_class in _FINANCIAL:
        health_checks = gates.financial_health(
            inputs, years, rules, insurer=company_class == "insurer"
        )
        rote_med = median_of(gates.rote_series(years))
        tbv_ps = gates.latest_tbv_per_share(inputs, years)
        metrics["rote_median_5y"] = rote_med
        metrics["tbv_ps"] = tbv_ps
        deep_methods = [valuation.method_ptbv(rote_med, tbv_ps, v)]
        deep_use = ("PTBV",)
    else:
        health_checks = gates.operating_health(
            inputs, years, edgar_cap, rules, cyclical=company_class == "cyclical"
        )
        deep_methods = [
            valuation.method_a(nfcf_ps, v),
            valuation.method_b(nfcf_ps, realised, v),
            valuation.method_c(),
        ]
        deep_use = ("A", "B", "C")
    health = combine(health_checks)
    earnings = timing.earnings_check(inputs.as_of, inputs.next_earnings, rules.timing)
    lists: dict[str, ListEvaluation] = {
        "deep_value": _evaluate(
            "deep_value",
            inputs=inputs,
            cfg=cfg,
            health=health,
            health_checks=health_checks,
            entry_checks=[],
            methods=deep_methods,
            use=deep_use,
            timing_checks=[
                earnings,
                *timing.deep_value_timing(inputs.price, inputs.rs_cutoff_6m, rules.timing),
            ],
        )
    }
    if company_class not in _FINANCIAL:
        lists["quality_growth"] = _evaluate(
            "quality_growth",
            inputs=inputs,
            cfg=cfg,
            health=health,
            health_checks=health_checks,
            entry_checks=growth_entry_checks(inputs, years, cfg),
            methods=[
                valuation.method_d(gfcf_ps, realised, v),
                valuation.method_c(),
                deep_methods[0],
            ],
            use=("D", "C"),
            timing_checks=[earnings, *timing.growth_timing(inputs.price, rules.timing)],
        )
    return card.model_copy(
        update={
            "metrics": metrics,
            "health": health,
            "health_checks": health_checks,
            "lists": lists,
        }
    )
