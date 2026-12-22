"""R8 (week review 2026-12-22, Task 8): the open-IV flag, record only.

An opening put card made before 10:00 ET whose ATM IV runs ahead of its own contract's IBKR IV, or
of the prior close's IV, writes one ``sizing_actions`` row of kind ``open_iv_flag`` per name per
day. It changes no verdict, no size and no price: ``deterministic == sent``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.common.market_hours import today_et
from src.common.schemas import Strategy
from src.regime.actions import record_open_iv_flags
from src.storage.models import IVHistoryRow, SizingActionRow
from tests.test_engine import _candidate

ET = ZoneInfo("America/New_York")


def _at(hour: int, minute: int = 0) -> datetime:
    """Today's ET wall-clock time, as the scan's ``now``."""
    d = today_et()
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=ET).astimezone(UTC)


def _card(
    symbol: str = "BABA", *, atm_pct: float, own: float | None, source: str = "ibkr", cid=None
):
    c = _candidate(
        candidate_id=cid or f"{symbol}-1", underlying=symbol, contracts=2, current_iv=atm_pct
    )
    return c.model_copy(update={"quote_iv": own, "greeks_source": source})


def _flags(db) -> list[SizingActionRow]:
    with db() as s:
        rows = (
            s.query(SizingActionRow)
            .filter_by(kind="open_iv_flag")
            .order_by(SizingActionRow.id)
            .all()
        )
        s.expunge_all()
        return rows


def _prior(db, symbol: str, iv: float, days_back: int = 1, *, flagged: bool = False) -> None:
    with db() as s:
        s.add(
            IVHistoryRow(
                symbol=symbol,
                obs_date=today_et() - timedelta(days=days_back),
                iv=iv,
                flagged=flagged,
            )
        )


def test_a_card_at_1_10x_its_own_iv_is_flagged(db):
    n = record_open_iv_flags([_card(atm_pct=55.0, own=0.50)], now=_at(9, 40))
    assert n == 1
    (row,) = _flags(db)
    assert row.underlying == "BABA"
    assert row.deterministic_contracts == row.sent_contracts == 2
    assert "own" in row.reason.lower() and "1.10" in row.reason
    assert row.record_key == f"csp:BABA:open_iv_flag:{today_et().isoformat()}"


def test_1_09x_is_not(db):
    assert record_open_iv_flags([_card(atm_pct=54.5, own=0.50)], now=_at(9, 40)) == 0
    assert _flags(db) == []


def test_1_15x_the_prior_close_is_flagged(db):
    _prior(db, "PLTR", 0.50)
    # Its own contract IV agrees (ratio 1.0), but the ATM IV is 1.15x the prior close.
    c = _card("PLTR", atm_pct=57.5, own=0.575)
    assert record_open_iv_flags([c], now=_at(9, 37)) == 1
    (row,) = _flags(db)
    assert "prior close" in row.reason.lower()
    # 1.14x is not.
    c2 = _card("MSFT", atm_pct=57.0, own=0.57)
    _prior(db, "MSFT", 0.50)
    assert record_open_iv_flags([c2], now=_at(9, 37)) == 0


def test_the_prior_close_skips_flagged_and_same_day_rows(db):
    _prior(db, "PLTR", 0.10, days_back=1, flagged=True)  # a flagged (implausible) row is ignored
    _prior(db, "PLTR", 0.50, days_back=2)
    with db() as s:
        s.add(IVHistoryRow(symbol="PLTR", obs_date=today_et(), iv=0.10))  # today's: not "prior"
    from src.storage.iv_history import prior_iv

    assert prior_iv("PLTR", today_et()) == pytest.approx(0.50)
    assert prior_iv("NOPE", today_et()) is None


def test_a_card_after_ten_is_not_flagged(db):
    c = _card(atm_pct=80.0, own=0.50)
    assert record_open_iv_flags([c], now=_at(10, 0)) == 0
    assert record_open_iv_flags([c], now=_at(11, 30)) == 0
    assert _flags(db) == []
    assert record_open_iv_flags([c], now=_at(9, 59)) == 1


def test_a_non_ibkr_greek_source_has_no_own_iv_test(db):
    c = _card(atm_pct=80.0, own=0.50, source="black_scholes")
    assert record_open_iv_flags([c], now=_at(9, 40)) == 0  # no prior close either


def test_covered_calls_are_not_flagged(db):
    cc = _candidate(
        candidate_id="cc-1", strategy=Strategy.COVERED_CALL, current_iv=80.0
    ).model_copy(update={"quote_iv": 0.50})
    assert record_open_iv_flags([cc], now=_at(9, 40)) == 0


def test_one_row_per_name_per_day(db):
    a = _card(atm_pct=80.0, own=0.50, cid="BABA-a")
    b = _card(atm_pct=80.0, own=0.50, cid="BABA-b")
    record_open_iv_flags([a, b], now=_at(9, 36))
    record_open_iv_flags([a, b], now=_at(9, 51))  # the next cycle
    assert len(_flags(db)) == 1


def test_the_flag_changes_no_verdict(db):
    """The recorder takes the scored cards and returns a count: the cards are not touched."""
    c = _card(atm_pct=80.0, own=0.50)
    before = c.model_dump()
    record_open_iv_flags([c], now=_at(9, 40))
    assert c.model_dump() == before
    import inspect

    assert "open_iv_flag_enforce" not in inspect.getsource(record_open_iv_flags)


def test_a_recorder_failure_never_raises(db, monkeypatch):
    import src.regime.actions as actions

    def boom(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(actions, "record_action", boom)
    assert record_open_iv_flags([_card(atm_pct=80.0, own=0.50)], now=_at(9, 40)) == 0
    monkeypatch.setattr(actions, "prior_iv", boom)
    assert record_open_iv_flags([_card(atm_pct=80.0, own=None)], now=_at(9, 40)) == 0


def test_a_flag_row_is_no_action_in_the_counterfactual(db):
    """``deterministic == sent`` and no order: the row withholds nothing and values at zero."""
    from src.claude.eval.sizing_counterfactual import resolve_actions, summarize

    record_open_iv_flags([_card(atm_pct=80.0, own=0.50)], now=_at(9, 40))
    out = summarize(date(2020, 1, 1))
    bucket = next(v for k, v in out.items() if k.startswith("open_iv_flag"))
    assert bucket["contracts_withheld"] == 0
    resolve_actions(datetime.now(UTC) + timedelta(days=120))
    out = summarize(date(2020, 1, 1))
    bucket = next(v for k, v in out.items() if k.startswith("open_iv_flag"))
    assert bucket["contracts_withheld"] == 0
    assert bucket["pnl_expiry"] == 0 and bucket["pnl_rules"] == 0


def test_the_flag_row_is_never_linked_to_an_order(db):
    """``link_order`` joins only rows keyed by the candidate id; the flag's key is per name and
    day, so a later fill cannot turn it into a withheld-contracts row."""
    from src.regime.actions import link_order

    c = _card(atm_pct=80.0, own=0.50)
    record_open_iv_flags([c], now=_at(9, 40))
    link_order(c.candidate_id, 77)
    (row,) = _flags(db)
    assert row.order_id is None


def test_the_sizing_report_labels_the_flag_as_a_flag(db):
    from scripts.sizing_report import render
    from src.claude.eval.sizing_counterfactual import summarize

    record_open_iv_flags([_card(atm_pct=80.0, own=0.50)], now=_at(9, 40))
    text = render(summarize(date(2020, 1, 1)), None)
    assert "open_iv_flag · flag only" in text
    assert "open_iv_flag · sent smaller" not in text


def test_a_flag_is_not_a_blocked_lot_on_the_brief_menu(db):
    """Review I-2: a flag withheld nothing, so the Mastermind's menu of lots Python blocked or
    trimmed never offers it."""
    from src.mastermind import trading_read

    assert record_open_iv_flags([_card(atm_pct=55.0, own=0.50)], now=_at(9, 40)) == 1
    assert len(_flags(db)) == 1
    assert trading_read.blocked_lots(today_et()) == []
