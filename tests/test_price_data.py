"""Tests for the incremental OHLCV cache: price_history store + price_data.get_ohlcv.

The point of this layer is that `/scan` and the 15-min loop read settled daily bars from
SQLite and only fetch the *missing tail* from yfinance — instead of pulling a full 1y/3mo
history per symbol every run. These tests drive a temp DB and a mocked yfinance fetch.
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

from src.common import cache
from src.storage.price_history import Bar, append_bars, latest_bar_date, load_bars


def _db_setup(tmp_path, monkeypatch) -> None:
    import src.storage.db as dbmod
    from src.common.config import Config

    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr(dbmod, "_SessionLocal", None)
    monkeypatch.setattr(Config, "db_url_abs", lambda self: f"sqlite:///{tmp_path / 't.db'}")
    dbmod.init_db()


def _bars(end: date, n: int, start_price: float = 100.0) -> list[Bar]:
    """n consecutive calendar-day bars ending at *end* (weekends don't matter for the test)."""
    out = []
    for i in range(n):
        d = end - timedelta(days=n - 1 - i)
        p = start_price + i
        out.append(Bar(obs_date=d, open=p, high=p + 1, low=p - 1, close=p, volume=1000.0))
    return out


# --------------------------------------------------------------------------- #
# price_history accessor
# --------------------------------------------------------------------------- #


def test_append_and_load_roundtrip(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    bars = _bars(date(2026, 1, 30), 5)
    assert append_bars("AAA", bars) == 5
    loaded = load_bars("AAA")
    assert [b.obs_date for b in loaded] == [b.obs_date for b in bars]  # ascending
    assert latest_bar_date("AAA") == date(2026, 1, 30)


def test_append_is_idempotent(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    bars = _bars(date(2026, 1, 30), 5)
    append_bars("AAA", bars)
    # Re-appending the same dates plus one new day inserts only the new day.
    extended = bars + [Bar(date(2026, 1, 31), 105, 106, 104, 105, 1000.0)]
    assert append_bars("AAA", extended) == 1
    assert len(load_bars("AAA")) == 6


# --------------------------------------------------------------------------- #
# get_ohlcv — incremental fetch behaviour
# --------------------------------------------------------------------------- #


def test_cold_store_fetches_full_history_and_persists(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    from src.analytics import price_data
    from src.common.market_hours import today_et

    # get_ohlcv treats today_et() (exchange time) as "today" when deciding which bar is
    # still forming — anchor the fixture there so it holds regardless of local timezone.
    today = today_et()
    fetched = _bars(today, 40)  # includes today (forming) + 39 prior

    with patch.object(price_data, "_fetch_yf_bars", return_value=fetched) as mk:
        df = price_data.get_ohlcv("AAA")

    mk.assert_called_once()
    # Settled bars persisted; today's forming bar excluded from the store.
    stored = [b.obs_date for b in load_bars("AAA")]
    assert today not in stored
    assert (today - timedelta(days=1)) in stored
    assert not df.empty
    assert today not in [ts.date() for ts in df.index]


def test_warm_store_makes_no_fetch(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    from src.analytics import price_data
    from src.common.market_hours import previous_session

    today = date.today()
    # Seed the store right up to the last completed session → nothing to fetch.
    append_bars("AAA", _bars(previous_session(today), 30))

    with patch.object(price_data, "_fetch_yf_bars") as mk:
        df = price_data.get_ohlcv("AAA")

    mk.assert_not_called()
    assert not df.empty


def test_gap_triggers_tail_fetch(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    from src.analytics import price_data
    from src.common.market_hours import today_et

    # get_ohlcv excludes bars on/after today_et() (exchange time) as still-forming — anchor
    # the fixture there so it holds regardless of local timezone.
    today = today_et()
    # Store is stale (ends well before the last completed session) → a fetch must happen.
    append_bars("AAA", _bars(today - timedelta(days=20), 10))
    tail = _bars(today, 20)

    with patch.object(price_data, "_fetch_yf_bars", return_value=tail) as mk:
        price_data.get_ohlcv("AAA")

    mk.assert_called_once()
    # The tail was appended up to the day before today (the current session is still forming).
    assert latest_bar_date("AAA") == today - timedelta(days=1)


def test_get_ohlcv_cached_per_day(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    cache.clear_all()
    from src.analytics import price_data

    today = date.today()
    fetched = _bars(today, 40)
    with patch.object(price_data, "_fetch_yf_bars", return_value=fetched) as mk:
        price_data.get_ohlcv("AAA")
        price_data.get_ohlcv("AAA")  # second call served from the daily cache
    assert mk.call_count == 1


# --------------------------------------------------------------------------- #
# Splits (audit A7-F02, plan Task 21): an overlap mismatch re-fetches the history
# --------------------------------------------------------------------------- #


def _scaled(bars: list[Bar], k: float) -> list[Bar]:
    return [Bar(b.obs_date, b.open * k, b.high * k, b.low * k, b.close * k, b.volume) for b in bars]


def _closes(symbol: str) -> dict[date, float]:
    return {b.obs_date: b.close for b in load_bars(symbol)}


def test_replace_bars_replaces_the_symbols_rows_and_no_others(tmp_path, monkeypatch):
    from src.storage.price_history import replace_bars

    _db_setup(tmp_path, monkeypatch)
    end = date(2026, 1, 30)
    append_bars("AAA", _bars(end, 5))
    append_bars("BBB", _bars(end, 3))
    new = _scaled(_bars(end, 4), 0.25)
    assert replace_bars("AAA", new) == 4
    assert _closes("AAA") == {b.obs_date: b.close for b in new}  # the fifth, older bar is gone
    assert len(load_bars("BBB")) == 3


def test_replace_bars_is_atomic(tmp_path, monkeypatch):
    """A failure part-way through leaves the old rows in place, not a half-written history."""
    from src.storage import price_history
    from src.storage.price_history import replace_bars

    _db_setup(tmp_path, monkeypatch)
    old = _bars(date(2026, 1, 30), 5)
    append_bars("AAA", old)

    real_row = price_history.PriceHistoryRow
    made = {"n": 0}

    def flaky(**kw):
        made["n"] += 1
        if made["n"] == 3:
            raise RuntimeError("disk full")
        return real_row(**kw)

    monkeypatch.setattr(price_history, "PriceHistoryRow", flaky)
    assert replace_bars("AAA", _scaled(old, 0.25)) == 0
    monkeypatch.setattr(price_history, "PriceHistoryRow", real_row)
    assert _closes("AAA") == {b.obs_date: b.close for b in old}


def test_replace_bars_with_nothing_keeps_what_is_stored(tmp_path, monkeypatch):
    from src.storage.price_history import replace_bars

    _db_setup(tmp_path, monkeypatch)
    append_bars("AAA", _bars(date(2026, 1, 30), 5))
    assert replace_bars("AAA", []) == 0
    assert len(load_bars("AAA")) == 5


def _tail_fixture(tmp_path, monkeypatch, stored_factor: float):
    """A store ending the day before the last completed session, holding *stored_factor* x the
    provider's closes on every date; returns (price_data, today, adjusted provider bars)."""
    _db_setup(tmp_path, monkeypatch)
    from src.analytics import price_data
    from src.common.market_hours import today_et

    today = today_et()
    fetched = _bars(today, 60)  # the provider's (split-adjusted) history, today forming
    stored_end = today - timedelta(days=4)
    stored = [b for b in fetched if b.obs_date <= stored_end]
    append_bars("AAA", _scaled(stored, stored_factor))
    return price_data, today, fetched


def test_an_overlap_mismatch_refetches_the_whole_history(tmp_path, monkeypatch):
    """A 4:1 split: the store holds pre-split closes (x4), the provider has adjusted them."""
    price_data, today, fetched = _tail_fixture(tmp_path, monkeypatch, 4.0)

    with patch.object(price_data, "_fetch_yf_bars", return_value=fetched) as mk:
        df = price_data.get_ohlcv("AAA")

    assert [c.args[1] for c in mk.call_args_list] == ["5d", "1y"]  # tail, then the whole history
    expected = {b.obs_date: b.close for b in fetched if b.obs_date < today}
    assert _closes("AAA") == expected  # every stored close is the adjusted one
    assert list(df["Close"]) == [expected[d] for d in sorted(expected)]


def test_a_dividend_size_difference_does_not_refetch(tmp_path, monkeypatch):
    """0.5% off (an adjusted-close revision) is not a split: the tail is appended only."""
    price_data, today, fetched = _tail_fixture(tmp_path, monkeypatch, 1.005)
    before = _closes("AAA")

    with patch.object(price_data, "_fetch_yf_bars", return_value=fetched) as mk:
        price_data.get_ohlcv("AAA")

    mk.assert_called_once()
    after = _closes("AAA")
    for d, close in before.items():
        assert after[d] == close  # settled bars are never rewritten
    assert latest_bar_date("AAA") == today - timedelta(days=1)  # and the missing tail arrived


def test_a_tail_that_cannot_be_compared_does_not_refetch(tmp_path, monkeypatch):
    """With fewer than two overlapping dates there is nothing to compare: append only."""
    price_data, today, fetched = _tail_fixture(tmp_path, monkeypatch, 4.0)
    last_stored = latest_bar_date("AAA")
    before = _closes("AAA")
    only_one_overlap = [b for b in fetched if b.obs_date >= last_stored]

    with patch.object(price_data, "_fetch_yf_bars", return_value=only_one_overlap) as mk:
        price_data.get_ohlcv("AAA")

    mk.assert_called_once()
    after = _closes("AAA")
    for d, close in before.items():
        assert after[d] == close  # still the x4 closes: nothing was replaced


def test_a_failed_refetch_keeps_the_stored_history(tmp_path, monkeypatch):
    """If the whole-history fetch returns too little, the store is not emptied."""
    price_data, today, fetched = _tail_fixture(tmp_path, monkeypatch, 4.0)
    before = _closes("AAA")
    calls = {"n": 0}

    def fetch(symbol, period):
        calls["n"] += 1
        return fetched if period == "5d" else []

    with patch.object(price_data, "_fetch_yf_bars", side_effect=fetch):
        price_data.get_ohlcv("AAA")

    assert calls["n"] == 2
    after = _closes("AAA")
    for d, close in before.items():
        assert after[d] == close


def test_refetch_history_replaces_a_symbols_bars(tmp_path, monkeypatch):
    _db_setup(tmp_path, monkeypatch)
    from src.analytics import price_data
    from src.common.market_hours import today_et

    today = today_et()
    fetched = _bars(today, 60)
    append_bars("AAA", _scaled(_bars(today - timedelta(days=30), 10), 4.0))

    with patch.object(price_data, "_fetch_yf_bars", return_value=fetched) as mk:
        n = price_data.refetch_history("AAA")

    mk.assert_called_once_with("AAA", "1y")
    settled = [b for b in fetched if b.obs_date < today]
    assert n == len(settled)
    assert _closes("AAA") == {b.obs_date: b.close for b in settled}


def test_backfill_refetch_flag_calls_refetch_history(monkeypatch):
    """`--refetch SYMBOL` re-fetches that one symbol and runs no other backfill."""
    from scripts import backfill_prices

    seen: list[str] = []
    monkeypatch.setattr(backfill_prices, "init_db", lambda: None)
    monkeypatch.setattr(backfill_prices, "refetch_history", lambda s: seen.append(s) or 7)
    monkeypatch.setattr(
        backfill_prices, "run_backfill", lambda: (_ for _ in ()).throw(AssertionError("full run"))
    )
    assert backfill_prices.main(["--refetch", "crwd"]) == 0
    assert seen == ["CRWD"]
