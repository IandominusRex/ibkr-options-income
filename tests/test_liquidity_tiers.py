"""Liquidity tiers (operator ruling 2026-12-23): QQQ keeps the tight spread caps, every other name
the looser ``other_*`` ones. One helper decides the cap, and the generator, the Rules Engine's
decision-time mirror and the send-time gate all read it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from src.analytics.liquidity import (
    csp_spread_cap,
    csp_spread_wide,
    liquidity_failures,
    liquidity_spread_cap,
    live_spread_cap,
    score_liquidity,
    tight_symbols,
)
from src.common.config import get_config
from src.common.schemas import OptionQuote, OptionRight
from src.engine.risk_engine import validate_candidates, validate_live_quote
from src.reporting import universe_review as ur
from src.storage.models import RiskVerdictRow
from tests.test_engine import _account, _candidate


def _risk(monkeypatch: pytest.MonkeyPatch, **blocks: dict) -> None:
    """Merge *blocks* over the risk limits (a value of ``None`` deletes that key)."""
    cfg = get_config()
    out = dict(cfg.risk)
    for name, patch in blocks.items():
        block = dict(out.get(name, {}))
        for k, v in patch.items():
            if v is None:
                block.pop(k, None)
            else:
                block[k] = v
        out[name] = block
    monkeypatch.setattr(cfg, "risk", out)


def _quote(underlying: str, spread_pct: float, right: OptionRight = OptionRight.PUT) -> OptionQuote:
    """A quote whose spread is *spread_pct* of its mid (bid 1.00)."""
    ask = 1.0 * (200 + spread_pct) / (200 - spread_pct)
    return OptionQuote(
        underlying=underlying,
        right=right,
        strike=100.0,
        expiry=date.today() + timedelta(days=20),
        bid=1.0,
        ask=ask,
        volume=50,
        open_interest=500,
        iv=0.25,
        delta=-0.25 if right == OptionRight.PUT else 0.25,
    )


# ------------------------------------------------------------------ the helper


def test_the_shipped_config_ships_qqq_tight_and_the_other_caps() -> None:
    cfg = get_config().risk
    assert tight_symbols() == frozenset({"QQQ"})
    assert cfg["liquidity"]["other_max_bid_ask_spread_pct"] == 12.0
    assert cfg["cash_secured_put"]["other_max_spread_pct"] == 12.0
    assert cfg["live_execution"]["other_max_live_spread_pct"] == 15.0
    # the ordinary caps are as they were
    assert cfg["liquidity"]["max_bid_ask_spread_pct"] == 10.0
    assert cfg["cash_secured_put"]["max_spread_pct"] == 8.0
    assert cfg["live_execution"]["max_live_spread_pct"] == 10.0
    assert cfg["liquidity"]["min_open_interest"] == 100
    assert cfg["liquidity"]["min_option_volume"] == 10
    assert cfg["premium_trial"]["max_spread_pct"] == 6.0


def test_a_tight_name_keeps_the_ordinary_caps_and_another_gets_the_other_caps() -> None:
    cfg = get_config().risk
    assert liquidity_spread_cap("QQQ") == 10.0
    assert liquidity_spread_cap("AAPL") == 12.0
    assert csp_spread_cap("QQQ", cfg["cash_secured_put"]) == 8.0
    assert csp_spread_cap("AAPL", cfg["cash_secured_put"]) == 12.0
    assert live_spread_cap("QQQ", cfg["live_execution"]) == 10.0
    assert live_spread_cap("AAPL", cfg["live_execution"]) == 15.0


def test_the_symbol_is_case_insensitive_and_an_unknown_one_keeps_the_ordinary_cap() -> None:
    assert liquidity_spread_cap("qqq") == 10.0
    assert liquidity_spread_cap(" Qqq ") == 10.0
    assert liquidity_spread_cap(None) == 10.0
    assert liquidity_spread_cap("") == 10.0


def test_the_tight_list_is_read_case_insensitively(monkeypatch: pytest.MonkeyPatch) -> None:
    _risk(monkeypatch, liquidity={"tight_symbols": ["qqq", " spy "]})
    assert tight_symbols() == frozenset({"QQQ", "SPY"})
    assert liquidity_spread_cap("SPY") == 10.0


def test_absent_other_keys_change_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _risk(
        monkeypatch,
        liquidity={"other_max_bid_ask_spread_pct": None, "tight_symbols": None},
        cash_secured_put={"other_max_spread_pct": None},
        live_execution={"other_max_live_spread_pct": None},
    )
    cfg = get_config().risk
    for sym in ("QQQ", "AAPL"):
        assert liquidity_spread_cap(sym) == 10.0
        assert csp_spread_cap(sym, cfg["cash_secured_put"]) == 8.0
        assert live_spread_cap(sym, cfg["live_execution"]) == 10.0
    assert tight_symbols() == frozenset()


def test_an_empty_tight_list_with_other_keys_set_means_every_name_is_loose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _risk(monkeypatch, liquidity={"tight_symbols": []})
    cfg = get_config().risk
    assert liquidity_spread_cap("QQQ") == 12.0
    assert csp_spread_cap("QQQ", cfg["cash_secured_put"]) == 12.0
    assert live_spread_cap("QQQ", cfg["live_execution"]) == 15.0


def test_a_switched_off_ordinary_cap_is_off_for_every_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _risk(
        monkeypatch,
        cash_secured_put={"max_spread_pct": None},
        live_execution={"max_live_spread_pct": 0},
    )
    cfg = get_config().risk
    assert csp_spread_cap("AAPL", cfg["cash_secured_put"]) is None
    assert live_spread_cap("AAPL", cfg["live_execution"]) == 0.0  # 0 is off for the caller
    # a live block without either key reads the shipped 10.0 / 15.0
    assert live_spread_cap("QQQ", {}) == 10.0
    assert live_spread_cap("AAPL", {"other_max_live_spread_pct": 15.0}) == 15.0


# ------------------------------------------------------------ liquidity_failures


def test_an_eleven_percent_spread_fails_qqq_and_passes_aapl() -> None:
    assert "illiquid_spread_wide" in liquidity_failures(_quote("QQQ", 11.0))
    assert "illiquid_spread_wide" not in liquidity_failures(_quote("AAPL", 11.0))
    assert "illiquid_spread_wide" in liquidity_failures(_quote("AAPL", 13.0))


def test_a_covered_call_on_a_loose_name_passes_the_liquidity_gate_at_eleven_percent() -> None:
    call = _quote("AAPL", 11.0, OptionRight.CALL)
    assert liquidity_failures(call) == []
    assert liquidity_failures(_quote("QQQ", 11.0, OptionRight.CALL)) == ["illiquid_spread_wide"]


def test_the_roll_policy_keeps_the_ordinary_cap() -> None:
    assert liquidity_failures(_quote("AAPL", 11.0), tiered=False) == ["illiquid_spread_wide"]


def test_open_interest_and_volume_are_not_loosened() -> None:
    thin = _quote("AAPL", 5.0).model_copy(update={"open_interest": 99, "volume": 9})
    assert liquidity_failures(thin) == ["illiquid_oi_low", "illiquid_volume_low"]


def test_the_liquidity_score_keeps_one_scale_for_every_name() -> None:
    assert score_liquidity(_quote("AAPL", 5.0)) == score_liquidity(_quote("QQQ", 5.0))


# ------------------------------------------- generator, engine mirror, send-time gate


def test_the_put_cap_for_a_symbol_is_the_one_the_mirror_reads() -> None:
    csp = get_config().risk["cash_secured_put"]
    for sym, spread, wide in (("AAPL", 11.0, False), ("AAPL", 13.0, True), ("QQQ", 9.0, True)):
        quote = _quote(sym, spread)
        assert csp_spread_wide(quote.bid, quote.ask, csp, sym) is wide, (sym, spread)
        card = _candidate(underlying=sym).model_copy(
            update={"quote_bid": quote.bid, "quote_ask": quote.ask}
        )
        (verdict,) = validate_candidates([card], _account(), [])
        assert ("illiquid_spread_wide" in verdict.reasons) is wide, (sym, spread)


def test_the_generator_refuses_what_the_mirror_refuses() -> None:
    from src.strategies.cash_secured_put import screen_csp_candidates
    from tests.test_strategies import _account as s_account
    from tests.test_strategies import _fund, _iv, _put_quote, _tech

    def put(sym: str, spread: float):
        q = _quote(sym, spread).model_copy(update={"strike": 170.0, "delta": -0.25})
        return q.model_copy(update={"expiry": _put_quote().expiry})

    for sym, spread, passes in (("AAPL", 11.0, True), ("AAPL", 13.0, False), ("QQQ", 9.0, False)):
        result = screen_csp_candidates(
            sym, [put(sym, spread)], s_account(), _iv(sym), _tech(sym), _fund()
        )
        refused = any("illiquid_spread_wide" in r for _, r in result.rejected)
        assert refused is (not passes), (sym, spread, result.rejected)


def _fresh(underlying: str, bid: float, ask: float) -> OptionQuote:
    return OptionQuote(
        underlying=underlying,
        right=OptionRight.PUT,
        strike=150.0,
        expiry=date.today() + timedelta(days=30),
        bid=bid,
        ask=ask,
        delta=-0.25,
        greeks_source="ibkr",
    )


def test_the_send_time_cap_is_fifteen_for_a_loose_name_and_ten_for_qqq() -> None:
    def verdict(sym: str, spread: float):
        q = _quote(sym, spread)
        cand = _candidate(underlying=sym).model_copy(
            update={"premium": round((q.bid + q.ask) / 2, 2)}
        )
        return validate_live_quote(cand, _fresh(sym, q.bid, q.ask))

    assert "live_spread_wide" in verdict("AAPL", 16.0).reasons
    assert "live_spread_wide" not in verdict("AAPL", 14.0).reasons
    assert "live_spread_wide" in verdict("QQQ", 11.0).reasons
    assert "live_spread_wide" not in verdict("QQQ", 9.0).reasons


def test_a_card_that_passed_at_twelve_keeps_drift_room_at_send() -> None:
    cand = _candidate(underlying="AAPL").model_copy(update={"premium": 1.06})
    assert "live_spread_wide" not in validate_live_quote(cand, _fresh("AAPL", 1.00, 1.14)).reasons


# --------------------------------------------------------------- universe review


TODAY = date(2026, 11, 19)


def _row(sym: str, cid: str, bid: float, ask: float, at: datetime) -> RiskVerdictRow:
    return RiskVerdictRow(
        candidate_id=cid,
        run_id="r",
        symbol=sym,
        verdict="reject",
        stage="generator",
        reasons=[],
        liquidity={"bid": bid, "ask": ask, "spread_pct": None, "open_interest": 500},
        created_at=at,
    )


def test_a_name_is_measured_against_its_own_cap() -> None:
    assert ur.spread_cap("QQQ") == pytest.approx(0.08)  # the tighter of 10 and the put's 8
    assert ur.spread_cap("AAPL") == pytest.approx(0.12)


def test_the_session_share_counts_sessions_with_any_quote_in_the_cap() -> None:
    d = [date(2026, 11, 10) + timedelta(days=i) for i in range(4)]
    wide, ok = (1.00, 1.40), (1.00, 1.10)  # 33% and 9.5% of the mid
    rows = [
        (d[0], *wide),
        (d[0], *ok),  # one good strike rescues the session
        (d[1], *wide),
        (d[2], *ok),
        (d[3], None, 1.0),  # not countable: no session
    ]
    assert ur.session_share(rows, 0.12) == (pytest.approx(2 / 3), 3)
    assert ur.session_share([], 0.12) == (None, 0)


def test_the_flag_reads_the_session_share_not_the_quote_share() -> None:
    assert ur.flags_for(1.3, 0.2, 0.9) == ()  # most strikes dead, most days tradable
    assert ur.flags_for(1.3, 0.9, 0.65) == ("liquidity_fail",)
    assert ur.flags_for(1.3, 0.9, 0.70) == ()
    assert ur.flags_for(1.3, None, 0.9) == ("unmeasured",)


def test_the_review_uses_the_names_cap_and_sessions(db, monkeypatch) -> None:
    with db() as s:
        for sym in ("QQQ", "AAPL"):
            # ten sessions, two quotes each, both at 11% of the mid
            for day in range(10):
                at = datetime(2026, 11, 2 + day, 15, 0)
                for k in range(2):
                    s.add(_row(sym, f"{sym}{day}{k}", 1.00, 1.1167, at))
    monkeypatch.setattr(ur, "effective_universe", lambda: {"indexes": ["QQQ", "AAPL"]})
    names, _ = ur.review(TODAY)
    by = {n.symbol: n for n in names}
    assert by["AAPL"].spread_cap_pct == pytest.approx(12.0)
    assert by["AAPL"].liquidity_share == 1.0 and by["AAPL"].session_share == 1.0
    assert by["AAPL"].sessions == 10 and "liquidity_fail" not in by["AAPL"].flags
    assert by["QQQ"].spread_cap_pct == pytest.approx(8.0)
    assert by["QQQ"].liquidity_share == 0.0 and by["QQQ"].session_share == 0.0
    assert "liquidity_fail" in by["QQQ"].flags


def test_a_session_is_the_et_date_of_the_row(db, monkeypatch) -> None:
    with db() as s:
        # 01:00 UTC on the 11th is 20:00 ET on the 10th
        for i in range(20):
            s.add(_row("AAPL", f"a{i}", 1.00, 1.05, datetime(2026, 11, 11, 1, 0)))
    rows = ur._quote_rows(["AAPL"], TODAY)
    assert {d for d, _b, _a in rows["AAPL"]} == {date(2026, 11, 10)}
