"""Mastermind B1 Task 21: the human-read decision-episode report (pure over ``load_all``)."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.claude.eval import episode_report
from src.claude.eval.episode_report import build_report, render_text, write_report
from src.claude.eval.episode_stats import Episode
from src.claude.eval.episodes import PREREG_VERSION, Loaded
from src.storage.models import MandateDayRow
from src.storage.stabilisation import mandate_days as stored_mandate_days

SINCE = date(2026, 12, 1)
UNTIL = date(2027, 3, 15)
WINDOW = {
    "model": "sonnet",
    "effort": "default",
    "prompt_hash": "aaaaaaaaaaaa",
    "context_version": "bbbbbbbbbbbb",
    "prereg_version": PREREG_VERSION,
}


def _weekdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _episode(i: int, day: date, per_contract: float, claude: int | None, size: int = 4) -> Episode:
    items = {str(k): (k * per_contract, k * per_contract) for k in range(size + 1)}
    return Episode(
        f"e{i}",
        "entry",
        day.isoformat(),
        day,
        items,
        1_000.0,
        str(size),
        None if claude is None else str(claude),
        str(size // 2),
        "0",
        size,
    )


def _loaded(
    eps: list[Episode], *, window: dict | None = None, cause: str | None = None
) -> list[Loaded]:
    return [Loaded(e, dict(window or WINDOW), cause if e.claude is None else None) for e in eps]


def _skilled(n_days: int = 70, per_day: int = 2, seed: int = 11) -> list[Episode]:
    rng = random.Random(seed)
    out: list[Episode] = []
    for day in _weekdays(SINCE, UNTIL)[:n_days]:
        for _ in range(per_day):
            v = rng.gauss(20.0, 150.0)
            out.append(_episode(len(out), day, v, 0 if v < 0 else 4))
    return out


def _benchmark(*, fall_from: int = 70, fall_days: int = 15, flat: float = 100.0) -> dict:
    """SPY and QQQ alike: flat, then a 1%-a-session fall for ``fall_days``, then flat again."""
    days = _weekdays(date(2026, 9, 1), date(2027, 3, 31))
    closes, price = {}, flat
    for n, day in enumerate(days):
        if fall_from <= n < fall_from + fall_days:
            price *= 0.99
        closes[day] = price
    return {"SPY": dict(closes), "QQQ": dict(closes)}


@pytest.fixture(autouse=True)
def _no_benchmark(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: {})
    monkeypatch.setattr(episode_report, "mandate_days", lambda since: [])


def _patch(monkeypatch, loaded: list[Loaded]) -> None:  # noqa: ANN001
    monkeypatch.setattr(episode_report, "load_all", lambda kind, since, until: loaded)


def test_a_short_record_meets_no_bar(monkeypatch) -> None:  # noqa: ANN001
    _patch(monkeypatch, _loaded(_skilled(n_days=5, per_day=2)))
    report = build_report("cut", SINCE, UNTIL, resamples=100)
    assert report["episodes"] == 10 and report["scored"] == 10
    assert report["bars_met"] is False
    assert report["bars"]["episodes_ge_100"] is False
    assert report["prereg_version"] == "b1-v1" == episode_report.PREREG_VERSION


def test_an_empty_record_meets_nothing(monkeypatch) -> None:  # noqa: ANN001
    _patch(monkeypatch, [])
    report = build_report("exits", SINCE, UNTIL, resamples=100)
    assert (report["episodes"], report["scored"], report["clusters"]) == (0, 0, 0)
    assert report["window"] is None and report["posterior_negative"] is None
    assert report["bars_met"] is False and not any(report["bars"].values())
    assert "bars_met: false" in render_text(report)


def test_a_skilled_synthetic_record_meets_its_bars(monkeypatch) -> None:  # noqa: ANN001
    loaded = _loaded(_skilled())
    assert len(loaded) == 140
    _patch(monkeypatch, loaded)
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: _benchmark())
    report = build_report("cut", SINCE, UNTIL, resamples=300)
    assert report["scored"] == 140 and report["clusters"] == 70
    assert report["window"] == WINDOW
    for control in ("baseline", "placebo", "dumb", "skip"):
        assert report["edges"][control]["lower"] > 0, control
        assert report["edges"][control]["expiry_sign"] == 1, control
    assert report["legs"]["down"] >= 10 and report["legs"]["up_or_calm"] >= 10
    assert report["bars"] == dict.fromkeys(report["bars"], True)
    assert report["bars_met"] is True
    assert report["metric"]["claude"]["rules"] > report["metric"]["baseline"]["rules"]
    text = render_text(report)
    assert "bars_met: true" in text and "[x] one_window" in text


def test_a_record_with_no_down_leg_is_not_enough(monkeypatch) -> None:  # noqa: ANN001
    _patch(monkeypatch, _loaded(_skilled()))
    flat = _benchmark(fall_days=0)
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: flat)
    report = build_report("cut", SINCE, UNTIL, resamples=300)
    assert report["legs"]["down"] == 0 and report["legs"]["up_or_calm"] >= 10
    assert report["bars"]["down_leg_ge_10"] is False and report["bars_met"] is False


def test_an_unreadable_benchmark_is_never_a_pass(monkeypatch) -> None:  # noqa: ANN001
    _patch(monkeypatch, _loaded(_skilled()))
    report = build_report("cut", SINCE, UNTIL, resamples=300)
    assert report["legs"] == {"down": None, "up_or_calm": None}
    assert report["bars"]["down_leg_ge_10"] is False and report["bars_met"] is False


def test_mixed_windows_never_meet_the_bars(monkeypatch) -> None:  # noqa: ANN001
    eps = _skilled()
    half = len(eps) // 2
    other = {**WINDOW, "prompt_hash": "cccccccccccc"}
    _patch(monkeypatch, _loaded(eps[:half]) + _loaded(eps[half:], window=other))
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: _benchmark())
    report = build_report("cut", SINCE, UNTIL, resamples=300)
    assert report["window"] == "mixed"
    assert report["bars"]["one_window"] is False and report["bars_met"] is False
    assert "MIXED" in render_text(report)


def test_missing_causes_are_counted(monkeypatch) -> None:  # noqa: ANN001
    scored = _skilled(n_days=3, per_day=1)
    gone = [_episode(100 + i, SINCE + timedelta(days=i), 10.0, None) for i in range(3)]
    loaded = _loaded(scored) + [
        Loaded(gone[0], dict(WINDOW), "timeout"),
        Loaded(gone[1], dict(WINDOW), "timeout"),
        Loaded(gone[2], dict(WINDOW), "ollama"),
    ]
    _patch(monkeypatch, loaded)
    report = build_report("cut", SINCE, UNTIL, resamples=50)
    assert report["episodes"] == 6 and report["scored"] == 3
    assert report["missing_by_cause"] == {"ollama": 1, "timeout": 2}
    assert "missing by cause: ollama 1, timeout 2" in render_text(report)


def test_the_lever_picks_its_episode_kind(monkeypatch) -> None:  # noqa: ANN001
    seen: list[str] = []

    def spy(kind, since, until):  # noqa: ANN001, ANN202
        seen.append(kind)
        return []

    monkeypatch.setattr(episode_report, "load_all", spy)
    build_report("cut", SINCE, UNTIL, resamples=10)
    build_report("exits", SINCE, UNTIL, resamples=10)
    assert seen == ["entry", "roll"]


def test_the_files_land_in_the_out_dir(monkeypatch, tmp_path: Path) -> None:  # noqa: ANN001
    _patch(monkeypatch, _loaded(_skilled(n_days=5)))
    report = build_report("cut", SINCE, UNTIL, resamples=50)
    json_path, text_path = write_report(report, tmp_path / "out")
    assert json_path.parent == text_path.parent == tmp_path / "out"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "episode-report_cut_2026-12-01_2027-03-15.json",
        "episode-report_cut_2026-12-01_2027-03-15.txt",
    ]
    assert json.loads(json_path.read_text(encoding="utf-8")) == json.loads(json.dumps(report))
    assert text_path.read_text(encoding="utf-8") == render_text(report)


def test_the_mandate_state_is_carried(db, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(episode_report, "mandate_days", stored_mandate_days)  # the real reader
    monkeypatch.setattr(episode_report, "load_all", lambda kind, since, until: [])
    with db() as s:
        for day, state in (
            (date(2026, 11, 30), "breach"),  # before the period
            (date(2026, 12, 1), "in"),
            (date(2026, 12, 2), "breach"),
            (date(2026, 12, 3), "in"),
            (date(2027, 3, 16), "unmeasured"),  # after it
        ):
            s.add(MandateDayRow(day=day, state=state, payload={}))
    report = build_report("cut", SINCE, UNTIL, resamples=10)
    assert report["mandate"] == {"in": 2, "breach": 1, "unmeasured": 0}
    assert "mandate days: in 2, breach 1, unmeasured 0" in render_text(report)


def test_the_cli_prints_an_unmet_bar_on_an_empty_record(db, monkeypatch, tmp_path, capsys) -> None:  # noqa: ANN001
    from scripts import episode_report as cli

    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: {})
    out_dir = tmp_path / "reports"
    assert cli.main(["--lever", "cut", "--out-dir", str(out_dir)]) == 0
    out = capsys.readouterr().out
    assert "bars_met: false" in out and str(out_dir) in out
    assert len(list(out_dir.iterdir())) == 2


def test_a_sign_that_flips_under_the_expiry_valuation_fails_its_bar(monkeypatch) -> None:  # noqa: ANN001
    """The promotion needs the same sign under both valuations (spec §11.3): this record wins
    under the rules and loses under the expiry marks."""
    flipped = []
    for e in _skilled():
        items = {k: (rules, -rules) for k, (rules, _) in e.items.items()}
        flipped.append(
            Episode(
                e.key,
                e.kind,
                e.cluster,
                e.day,
                items,
                e.ru,
                e.baseline,
                e.claude,
                e.dumb,
                e.skip,
                e.size,
            )
        )
    _patch(monkeypatch, _loaded(flipped))
    monkeypatch.setattr(episode_report, "adjusted_closes", lambda symbols, start, end: _benchmark())
    report = build_report("cut", SINCE, UNTIL, resamples=300)
    assert all(report["edges"][c]["lower"] > 0 for c in ("baseline", "placebo", "dumb", "skip"))
    assert report["bars"]["expiry_sign_agrees"] is False
    assert report["bars_met"] is False


def test_episodes_with_no_pick_do_not_make_the_window_mixed(monkeypatch) -> None:  # noqa: ANN001
    """The window is the one Claude's picks were made under: a call that failed carries no pick."""
    scored = _loaded(_skilled(n_days=4))
    gone = [_episode(900, SINCE, 5.0, None)]
    other = {**WINDOW, "model": None, "effort": None}
    _patch(monkeypatch, scored + _loaded(gone, window=other, cause="timeout"))
    report = build_report("cut", SINCE, UNTIL, resamples=20)
    assert report["window"] == WINDOW
