"""The market screen and the saved-pages command (src/community/screen.py, paste.py).

The screen starts from committed lists, drops names on price data alone, and gives a limited number
the full option check each run, taking turns. A saved page keeps ticker symbols only: none of its
text is written anywhere."""

from __future__ import annotations

import io
import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import CommunityScreenCfg, get_config
from src.community import paste, runner, screen, store, verdict
from src.community.schemas import SourceReport
from src.data.protocols import ListedSecurity
from tests.test_community_run import NOW, TODAY, _Cli, _Market, _posts

_PRIVATE = "my handle is zed_private and I think this is great"


def _bars(price: float = 100.0, *, swing: float = 0.01, volume: int = 5_000_000) -> pd.DataFrame:
    closes = [price * (1 + swing if i % 2 else 1 - swing) for i in range(259)] + [price]
    return pd.DataFrame(
        {"Close": closes, "Volume": [volume] * 260},
        index=pd.date_range(end=TODAY, periods=260, freq="B"),
    )


def _rules() -> verdict.Rules:
    return verdict.rules_from(get_config())


# -- the pool ---------------------------------------------------------------------------------------


def test_the_pool_is_the_committed_lists_plus_the_extra_names(tmp_path: Path) -> None:
    (tmp_path / "list.csv").write_text(
        "# as_of: 2026-10-29 source: test\nsymbol,name,sector,industry,cik\n"
        "AAA,A,x,y,1\nBRK.B,B,x,y,2\nCCC,C,x,y,3\n"
    )
    cfg = CommunityScreenCfg(lists=["list.csv", "missing.csv"], extra_symbols=["ccc", "QQQ", " "])
    assert screen.pool(cfg, tmp_path) == ["AAA", "BRK-B", "CCC", "QQQ"]
    # a second share class counts as its primary, so a company you hold is never offered again
    assert screen.pool(cfg, tmp_path, primary={"aaa": "AAAX"}) == ["AAAX", "BRK-B", "CCC", "QQQ"]


def test_the_shipped_pool_is_a_few_hundred_names() -> None:
    names = screen.pool(CommunityScreenCfg())
    assert len(names) > 450 and "QQQ" in names and len(names) == len(set(names))


# -- the price filter -------------------------------------------------------------------------------


def test_names_are_dropped_on_price_data_alone_and_counted() -> None:
    bars = {
        "GOOD": _bars(),
        "BUSY": _bars(volume=9_000_000),
        "CHEAP": _bars(3.0, volume=60_000_000),
        "THIN": _bars(volume=1_000),
        "WILD": _bars(swing=0.09),
        "DEAR": _bars(900.0),
        "FELL": _bars().assign(Close=lambda f: [300.0] * 100 + list(f["Close"][100:])),
    }
    passed, dropped = screen.prefilter(bars, [*bars, "NODATA"], _rules(), window=20, nlv=200_000.0)
    assert [p.symbol for p in passed] == ["BUSY", "GOOD"]  # most traded first
    assert dropped == {
        "share price too low": 1,
        "shares trade too little": 1,
        "price swings too hard": 1,
        "too expensive for the account": 1,
        "fallen too far": 1,
        "no price history": 1,
    }


def test_an_unknown_account_size_drops_nothing_for_price() -> None:
    passed, _ = screen.prefilter({"DEAR": _bars(900.0)}, ["DEAR"], _rules(), window=20, nlv=None)
    assert [p.symbol for p in passed] == ["DEAR"]


# -- taking turns -----------------------------------------------------------------------------------


def _passed(*symbols: str) -> list[screen.Passed]:
    return [screen.Passed(s, 1e9 - i) for i, s in enumerate(symbols)]


def test_names_take_turns_and_last_weeks_passes_are_looked_at_again() -> None:
    passed = _passed("A", "B", "C", "D", "E")
    assert screen.pick(passed, last_checked={}, keep=[], limit=2) == ["A", "B"]
    seen = {"A": TODAY - timedelta(days=7), "B": TODAY - timedelta(days=7)}
    assert screen.pick(passed, last_checked=seen, keep=[], limit=2) == ["C", "D"]
    # a name that passed last week keeps its place; one no longer passing the filter does not
    assert screen.pick(passed, last_checked=seen, keep=["B", "GONE"], limit=2) == ["B", "C"]
    # never checked goes first, then the longest ago
    older = {"A": TODAY - timedelta(days=21), "B": TODAY - timedelta(days=7)}
    older |= {s: TODAY - timedelta(days=14) for s in ("C", "D")}
    assert screen.pick(passed, last_checked=older, keep=[], limit=3) == ["E", "A", "C"]


# -- the whole run ----------------------------------------------------------------------------------

_POOL = ["GOOD", "ALSO", "WILD", "NVDA", "SPY"]


class _Bars:
    def __init__(self) -> None:
        self.asked: list[list[str]] = []

    def daily_bars(self, symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
        self.asked.append(list(symbols))
        return {s: _bars(swing=0.09 if s == "WILD" else 0.01) for s in symbols}


class _ScreenMarket(_Market):
    def __init__(self) -> None:
        self.history_requests: list[str] = []

    def get_ohlcv(self, symbol: str, lookback_days: int = 365) -> pd.DataFrame:
        self.history_requests.append(symbol)
        return super().get_ohlcv(symbol, lookback_days)

    def listed(self) -> list[ListedSecurity]:
        extra = [ListedSecurity(symbol=s, name=f"{s} Corp") for s in ("GOOD", "ALSO", "WILD")]
        return [*super().listed(), *extra, ListedSecurity(symbol="SPY", name="SPY", is_etf=True)]


@pytest.fixture
def world(monkeypatch, tmp_path):
    market, bars = _ScreenMarket(), _Bars()
    monkeypatch.setattr(runner, "_providers", lambda: runner.Providers(market, market, market))
    monkeypatch.setattr(runner, "_listed_provider", lambda: market)
    monkeypatch.setattr(runner, "_bars_provider", lambda: bars)
    monkeypatch.setattr(runner.screen, "pool", lambda cfg, **kwargs: list(_POOL))
    monkeypatch.setattr(
        runner,
        "_collect",
        lambda cfg, since: ([], [SourceReport(name="Bluesky", status="skipped")]),
    )
    monkeypatch.setattr(runner.book, "net_liquidation", lambda: 200_000.0)
    monkeypatch.setattr(runner, "_pause", lambda seconds: None)
    sent: list[str] = []
    monkeypatch.setattr(runner.notify, "send", lambda text: sent.append(text) or True)
    cli = _Cli(
        {"tickers": [{"symbol": "GOOD", "verdict": "ADD", "reason": "Calm and easy to trade."}]}
    )
    monkeypatch.setattr("src.claude.cli.asyncio.create_subprocess_exec", cli)
    return {"market": market, "bars": bars, "cli": cli, "sent": sent, "out": tmp_path / "c"}


def _data(out: Path, day: date = TODAY) -> dict:
    return json.loads((out / "runs" / f"community-{day.isoformat()}.json").read_text())


def test_the_screen_checks_new_names_that_pass_the_price_filter(world) -> None:
    path = runner.run(NOW, out_dir=world["out"])
    data = _data(world["out"])
    # NVDA is already in the universe, SPY belongs to the spreads book, WILD swings too hard
    assert [t["facts"]["symbol"] for t in data["tickers"]] == ["ALSO", "GOOD"]
    assert all(t["from_screen"] and not t["new_this_week"] for t in data["tickers"])
    assert data["screen"]["pool"] == 3 and data["screen"]["passed"] == 2
    assert data["screen"]["dropped"] == {"price swings too hard": 1}
    assert world["bars"].asked == [["ALSO", "GOOD", "WILD"]] or world["bars"].asked == [
        ["GOOD", "ALSO", "WILD"]
    ]
    assert world["market"].history_requests == []  # the batch download is reused
    text = path.read_text()
    assert "## The market screen" in text and "market screen" in world["sent"][0].lower()
    assert "Worth considering: ALSO, GOOD" in world["sent"][0]
    assert "found by a market screen" in world["cli"].proc.prompt


def test_claude_is_asked_only_about_screened_names_that_could_be_added(world) -> None:
    class _Dear(_ScreenMarket):
        def get_info(self, symbol: str) -> dict:
            info = super().get_info(symbol)
            return {**info, "marketCap": 1_000_000} if symbol == "ALSO" else info

    world["market"].__class__ = _Dear
    runner.run(NOW, out_dir=world["out"], send=False)
    prompt = world["cli"].proc.prompt
    assert "=== GOOD ===" in prompt and "=== ALSO ===" not in prompt  # ALSO: too small a company


def test_next_week_the_screen_moves_on_to_names_not_yet_checked(world, monkeypatch) -> None:
    c = get_config().community
    one = c.model_copy(update={"screen": c.screen.model_copy(update={"max_checks": 1})})
    cfg = get_config().model_copy(update={"community": one})
    monkeypatch.setattr(runner, "get_config", lambda: cfg)
    cli = _Cli({"tickers": []})
    monkeypatch.setattr("src.claude.cli.asyncio.create_subprocess_exec", cli)
    monkeypatch.setattr(runner.book, "net_liquidation", lambda: None)  # so nothing is a "pass"

    runner.run(NOW - timedelta(days=7), out_dir=world["out"], send=False)
    first = [t["facts"]["symbol"] for t in _data(world["out"], TODAY - timedelta(7))["tickers"]]
    runner.run(NOW, out_dir=world["out"], send=False)
    second = [t["facts"]["symbol"] for t in _data(world["out"])["tickers"]]
    assert len(first) == len(second) == 1 and first != second


def test_with_the_market_closed_the_screen_does_not_run(world) -> None:
    path = runner.run(NOW + timedelta(days=1), out_dir=world["out"], send=False)
    assert world["bars"].asked == [] and "did not run" in path.read_text()


def test_a_failed_price_download_is_said_and_nothing_is_guessed(world, monkeypatch) -> None:
    class _Nothing:
        def daily_bars(self, symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
            return {}

    monkeypatch.setattr(runner, "_bars_provider", _Nothing)
    path = runner.run(NOW, out_dir=world["out"], send=False)
    assert _data(world["out"])["tickers"] == [] and "could not be downloaded" in path.read_text()


def test_unreadable_options_are_not_called_unlisted_and_get_another_turn(world) -> None:
    class _Limited(_ScreenMarket):
        def expirations(self, symbol: str) -> list[date] | None:
            return None

    world["market"].__class__ = _Limited
    path = runner.run(NOW, out_dir=world["out"], send=False)
    rows = _data(world["out"])["tickers"]
    assert {t["baseline"]["verdict"] for t in rows} == {"WATCH"}
    assert "no options are listed" not in path.read_text()
    assert _data(world["out"])["screen"]["unread"] == 2
    assert store.screen_history(world["out"], TODAY + timedelta(days=1))[0] == {}


# -- saved pages ------------------------------------------------------------------------------------


def _listed() -> dict[str, ListedSecurity]:
    return {s: ListedSecurity(symbol=s, name=s) for s in ("HOOD", "PLTR", "NVDA", "GOOD", "ONCE")}


def test_a_page_gives_the_names_being_sold_and_the_others_apart() -> None:
    page = (
        f"r/thetagang\nzed_private 3h\n{_PRIVATE}\nSold a PLTR 150p today.\n"
        "Covered calls on HOOD for me.\nAnyone watching NVDA?\n"
    )
    selling, others = paste.named(page, _listed())
    assert selling == {"PLTR": ["put"], "HOOD": ["call"]} and others == ["NVDA"]


def test_saving_a_page_keeps_symbols_only_and_counts_it_once(tmp_path: Path) -> None:
    page = f"{_PRIVATE}\nSold a PLTR 150p today."
    assert store.add_paste(tmp_path, TODAY, paste.digest(page), {"PLTR": ["put"]})
    assert not store.add_paste(tmp_path, TODAY, paste.digest(page + "  "), {"PLTR": ["put"]})
    assert store.add_paste(tmp_path, TODAY, paste.digest("other"), {"PLTR": ["call"]})
    saved = (tmp_path / "pasted.json").read_text()
    assert "zed_private" not in saved and "150p" not in saved
    found = store.pasted_since(tmp_path, TODAY - timedelta(days=7))
    assert found == {"PLTR": (2, ["call", "put"])}
    assert store.pasted_since(tmp_path, TODAY + timedelta(days=1)) == {}


def test_old_saved_pages_are_dropped_from_the_file(tmp_path: Path) -> None:
    store.add_paste(tmp_path, TODAY - timedelta(days=60), "old", {"PLTR": ["put"]})
    store.add_paste(tmp_path, TODAY, "new", {"HOOD": ["call"]})
    assert "PLTR" not in (tmp_path / "pasted.json").read_text()


def test_the_paste_command_reads_a_piped_page_and_says_what_it_found(
    world, monkeypatch, capsys
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{_PRIVATE}\nSold GOOD 95p. Watching NVDA."))
    assert runner.main(["--paste", "--output-dir", str(world["out"])]) == 0
    said = capsys.readouterr().out
    assert "GOOD" in said and "NVDA" in said and "zed_private" not in said
    assert not (world["out"] / "reports").exists()  # saving a page runs no scan
    everything = "".join(p.read_text() for p in world["out"].rglob("*") if p.is_file())
    assert "zed_private" not in everything


def test_the_paste_command_reads_the_clipboard_when_nothing_is_piped(monkeypatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))

    class _Done:
        returncode = 0
        stdout = "Sold PLTR 150p"

    calls: list[list[str]] = []
    monkeypatch.setattr(paste.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or _Done())
    assert paste.read_page() == "Sold PLTR 150p" and calls == [["pbpaste"]]


@pytest.mark.parametrize("page", ["", "nothing here about any company"])
def test_a_page_with_no_names_saves_nothing(world, monkeypatch, capsys, page: str) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(page))
    monkeypatch.setattr(runner.paste, "_clipboard", lambda: "")
    assert runner.main(["--paste", "--output-dir", str(world["out"])]) == 1
    assert not (world["out"] / "pasted.json").exists() and capsys.readouterr().out


def test_saved_names_are_checked_at_the_next_run(world, monkeypatch) -> None:
    store.add_paste(world["out"], TODAY, "page", {"ONCE": ["put"], "NVDA": ["call"]})
    path = runner.run(NOW, out_dir=world["out"], send=False)
    rows = {t["facts"]["symbol"]: t for t in _data(world["out"])["tickers"]}
    assert rows["ONCE"]["pasted_pages"] == 1 and not rows["ONCE"]["from_screen"]
    assert rows["NVDA"]["pasted_kinds"] == ["call"]  # already in the universe: still shown
    assert "your saved pages" in path.read_text()
    assert "saved by the reader" in world["cli"].proc.prompt


def test_forum_names_still_work_beside_the_screen(world, monkeypatch) -> None:
    monkeypatch.setattr(
        runner,
        "_collect",
        lambda cfg, since: (_posts(), [SourceReport(name="r/thetagang", status="ok", posts=7)]),
    )
    runner.run(NOW, out_dir=world["out"], send=False)
    rows = {t["facts"]["symbol"]: t for t in _data(world["out"])["tickers"]}
    assert rows["QWE"]["tally"]["selling_people"] == 2 and not rows["QWE"]["from_screen"]
    assert rows["GOOD"]["from_screen"]


def test_the_screen_can_be_left_out_of_a_run(world) -> None:
    runner.run(NOW, out_dir=world["out"], send=False, use_screen=False)
    assert world["bars"].asked == [] and _data(world["out"])["screen"] is None


# -- the data source --------------------------------------------------------------------------------


def test_daily_bars_come_from_one_batched_download(monkeypatch) -> None:
    from src.data import yfinance_backend as yb

    index = pd.date_range("2026-12-01", periods=3, freq="B")
    frame = pd.DataFrame(
        [[10.0, 20.0, 100, 200], [11.0, float("nan"), 100, 200], [12.0, 21.0, 100, 200]],
        index=index,
        columns=pd.MultiIndex.from_tuples(
            [("Close", "AAA"), ("Close", "BBB"), ("Volume", "AAA"), ("Volume", "BBB")]
        ),
    )
    monkeypatch.setattr(yb, "_download_closes", lambda symbols, period: frame)
    out = yb.YFinanceDailyBarsProvider().daily_bars(["AAA", "BBB", "CCC"], "1y")
    assert sorted(out) == ["AAA", "BBB"]
    assert list(out["BBB"]["Close"]) == [20.0, 21.0] and list(out["AAA"]["Volume"]) == [100] * 3

    def boom(symbols: list[str], period: str) -> pd.DataFrame:
        raise OSError("down")

    monkeypatch.setattr(yb, "_download_closes", boom)
    assert yb.YFinanceDailyBarsProvider().daily_bars(["AAA"], "1y") == {}


def test_a_failed_expiry_list_is_unknown_not_empty(monkeypatch) -> None:
    from src.data import yfinance_backend as yb

    class _Ticker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        @property
        def options(self) -> tuple[str, ...]:
            if self.symbol == "BAD":
                raise RuntimeError("rate limited")
            return ()

    monkeypatch.setattr(yb.yf, "Ticker", _Ticker)
    provider = yb.YFinanceOptionChainProvider()
    assert provider.expirations("NONE") == [] and provider.expirations("BAD") is None
