"""Run 2 foundations Task 28: score the spreads plans and the news verdicts (R-F5), pre-registered
in docs/runs/run-2/preregistration-free-streams.md. Read-only, human-read."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.common.spreads_view import DayPlanRecord
from src.reporting import free_streams as fs

D = date(2026, 11, 10)


def _bar(day: date, o: float, h: float, low: float, c: float) -> fs.Bar:
    return fs.Bar(day, o, h, low, c)


def _plan(day: date = D, bias: str | None = "bearish", skips=(), failed=False, model="opus"):
    return DayPlanRecord(
        day=day, failed=failed, model=model, bias=bias, skip_conditions=tuple(skips)
    )


# --- the spreads plans --------------------------------------------------------------------


def test_a_bearish_plan_on_a_day_spy_rose_is_a_miss() -> None:
    score = fs.score_plan(_plan(bias="bearish"), _bar(D, 100.0, 102.0, 99.5, 101.0))
    assert score.status == "scored" and score.hit is False
    assert score.ret_oc == pytest.approx(0.01)
    assert fs.score_plan(_plan(bias="bullish"), _bar(D, 100.0, 102.0, 99.5, 101.0)).hit is True
    assert fs.score_plan(_plan(bias="neutral"), _bar(D, 100.0, 102.0, 99.5, 101.0)).hit is None
    # an unchanged day is a miss for either direction
    assert fs.score_plan(_plan(bias="bullish"), _bar(D, 100.0, 100.0, 99.0, 100.0)).hit is False


def test_a_skip_condition_parses_and_scores_against_the_days_low() -> None:
    text = "Skip if SPY trades below the gamma flip at 775.4"
    assert fs.parse_skip(text) == ("below", 775.4)
    assert fs.parse_skip("Skip if SPY breaks above 801") == ("above", 801.0)
    plan = _plan(skips=[text])
    fired = fs.score_plan(plan, _bar(D, 780.0, 782.0, 770.0, 772.0)).skips[0]
    assert (fired.direction, fired.level, fired.fired, fired.held) == ("below", 775.4, True, True)
    reverted = fs.score_plan(plan, _bar(D, 780.0, 782.0, 770.0, 779.0)).skips[0]
    assert reverted.fired is True and reverted.held is False
    quiet = fs.score_plan(plan, _bar(D, 780.0, 782.0, 777.0, 781.0)).skips[0]
    assert quiet.fired is False and quiet.held is False
    above = fs.score_plan(
        _plan(skips=["Skip if SPY above 801"]), _bar(D, 790.0, 803.0, 789.0, 802.0)
    ).skips[0]
    assert above.fired is True and above.held is True


def test_prose_skip_conditions_are_unscorable() -> None:
    for text in (
        "Skip if the Fed chair speaks before the open",
        "Skip if VIX trades above 30",  # not SPY
        "Skip if SPY falls below 1.5 percent on the day",  # not a SPY level
    ):
        assert fs.parse_skip(text) is None
    score = fs.score_plan(_plan(skips=["Skip if the Fed chair speaks"]), _bar(D, 1, 2, 0.5, 1.5))
    assert score.skips[0].direction is None and score.skips[0].fired is None


def test_failed_and_ollama_plans_count_as_missing() -> None:
    bar = _bar(D, 100.0, 102.0, 99.0, 101.0)
    assert fs.score_plan(_plan(failed=True), bar).status == "missing"
    assert fs.score_plan(_plan(model="ollama:qwen3.5:4b"), bar).status == "missing"
    assert fs.score_plan(_plan(), None).status == "no_bar"


def test_the_spreads_summary_has_a_base_rate_and_counts() -> None:
    days = [D + timedelta(days=i) for i in range(5)]
    # SPY: up, up, up, down, up -> the base rate of always calling "up" is 4/5
    opens_closes = [(100, 101), (100, 101), (100, 101), (100, 99), (100, 101)]
    bars = {
        d: _bar(d, o, max(o, c), min(o, c), c) for d, (o, c) in zip(days, opens_closes, strict=True)
    }
    plans = [
        _plan(days[0], "bearish", skips=["Skip if SPY below 99.5"]),
        _plan(days[1], "bullish"),
        _plan(days[2], "neutral"),
        _plan(days[3], "bearish"),
        _plan(days[4], "bullish", failed=True),
    ]
    _scores, summary = fs.score_spreads_plans(plans, bars)
    assert summary.n_plans == 5 and summary.n_missing == 1 and summary.n_neutral == 1
    assert summary.n_directional == 3 and summary.hits == 2  # the day-0 bearish call missed
    assert summary.hit_rate == pytest.approx(2 / 3)
    assert summary.base_rate == pytest.approx(2 / 3)  # up, up, down: always-up is 2/3
    assert summary.skips_total == 1 and summary.skips_fired == 0


# --- the news verdicts --------------------------------------------------------------------

EVENT = date(2026, 11, 11)  # a Wednesday


def _closes(symbol_path: dict[int, float]) -> dict[date, float]:
    """Closes on consecutive weekdays from 2026-11-09 (Mon): the path is {offset: close}."""
    days: list[date] = []
    d = date(2026, 11, 9)
    while len(days) < max(symbol_path) + 1:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return {days[i]: symbol_path[i] for i in sorted(symbol_path)}


def _drop_path() -> dict[date, float]:
    # Mon 100, Tue 100, Wed 92 (-8%), then 94, 95, 96, 97, 99
    return _closes({0: 100.0, 1: 100.0, 2: 92.0, 3: 94.0, 4: 95.0, 5: 96.0, 6: 97.0, 7: 99.0})


def _post(
    post_id: int = 1,
    at: datetime | None = None,
    verdict: str = "overreaction_likely",
    symbol: str = "ABC",
) -> fs.VerdictPost:
    return fs.VerdictPost(
        post_id=post_id,
        symbol=symbol,
        posted_at=at or datetime(2026, 11, 11, 18, 0, tzinfo=UTC),  # 13:00 ET
        verdict=verdict,
    )


def test_an_overreaction_post_scores_one_three_five_sessions_against_the_entry() -> None:
    score = fs.score_post(_post(), _drop_path())
    assert score is not None
    assert score.event_day == EVENT and score.move == pytest.approx(-0.08)
    assert score.rets[1] == pytest.approx(94 / 92 - 1)
    assert score.rets[3] == pytest.approx(96 / 92 - 1)
    assert score.rets[5] == pytest.approx(99 / 92 - 1)
    assert score.rule_triggered is True
    assert score.fade(1) == pytest.approx(94 / 92 - 1)  # a fade after a drop is a long
    assert score.hit(1) is True


def test_a_rise_is_faded_with_a_short_and_a_continuation_verdict_hits_when_it_continues() -> None:
    up = _closes({0: 100.0, 1: 100.0, 2: 108.0, 3: 106.0, 4: 105.0, 5: 104.0, 6: 103.0, 7: 102.0})
    rise = fs.score_post(_post(), up)
    assert rise is not None and rise.move == pytest.approx(0.08) and rise.rule_triggered is False
    assert rise.fade(1) == pytest.approx(-(106 / 108 - 1)) and rise.hit(1) is True
    cont = fs.score_post(_post(verdict="further_downside_likely"), _drop_path())
    assert cont is not None and cont.hit(1) is False  # it kept rising after the drop


def test_the_event_day_is_the_post_day_after_the_open_and_the_prior_session_before_it() -> None:
    closes = _drop_path()
    pre = fs.score_post(_post(at=datetime(2026, 11, 11, 12, 0, tzinfo=UTC)), closes)  # 08:00 ET
    assert pre is not None and pre.event_day == date(2026, 11, 10)
    assert pre.move == pytest.approx(0.0)
    sat = fs.score_post(_post(at=datetime(2026, 11, 14, 15, 0, tzinfo=UTC)), closes)
    assert sat is None  # a Saturday afternoon has no bar of its own
    assert fs.score_post(_post(verdict="priced_in"), closes) is None  # not a scored verdict
    assert fs.score_post(_post(), {}) is None  # no stored closes


def test_a_session_with_no_bar_yet_is_a_gap_never_zero() -> None:
    short = _closes({0: 100.0, 1: 100.0, 2: 92.0, 3: 94.0})
    score = fs.score_post(_post(), short)
    assert score is not None
    assert score.rets[1] == pytest.approx(94 / 92 - 1) and score.rets[3] is None
    assert score.fade(3) is None and score.hit(5) is None


def test_two_posts_on_one_event_day_are_one_cluster() -> None:
    a = fs.score_post(_post(1), _drop_path())
    b = fs.score_post(_post(2, symbol="ABC"), _drop_path())
    assert a is not None and b is not None
    other = fs.score_post(
        _post(3, at=datetime(2026, 11, 12, 18, 0, tzinfo=UTC), verdict="unclear"),
        _closes(
            {0: 100.0, 1: 100.0, 2: 100.0, 3: 90.0, 4: 91.0, 5: 92.0, 6: 93.0, 7: 94.0, 8: 95.0}
        ),
    )
    assert other is not None
    summary = fs.summarize_news([a, b, other], {}, forward_from=date(2026, 11, 1))
    over = summary.forward["overreaction_likely"]
    assert over.n_posts == 2 and over.n_clusters == 1
    assert over.mean_fade[1] == pytest.approx(94 / 92 - 1)
    assert summary.forward["unclear"].n_clusters == 1


def test_posts_before_the_registration_date_are_a_separate_smoke_test() -> None:
    old = fs.score_post(_post(at=datetime(2026, 11, 11, 18, 0, tzinfo=UTC)), _drop_path())
    assert old is not None
    summary = fs.summarize_news([old], {}, forward_from=date(2026, 11, 19))
    assert summary.forward == {} or all(g.n_posts == 0 for g in summary.forward.values())
    assert summary.smoke["overreaction_likely"].n_posts == 1


def test_the_rule_population_buys_every_seven_percent_drop() -> None:
    drop = _drop_path()
    flat = _closes({0: 50.0, 1: 50.0, 2: 49.0, 3: 49.5, 4: 49.5, 5: 49.5, 6: 49.5, 7: 49.5})
    pop = fs.rule_population({"ABC": drop, "FLAT": flat}, date(2026, 11, 1), date(2026, 11, 30))
    assert list(pop) == [EVENT]
    assert pop[EVENT][1] == pytest.approx(94 / 92 - 1)
    assert pop[EVENT][5] == pytest.approx(99 / 92 - 1)


def test_the_summary_compares_the_fades_with_the_rule() -> None:
    a = fs.score_post(_post(1), _drop_path())
    assert a is not None
    rule = {EVENT: {1: 0.01, 3: 0.02, 5: 0.03}}
    summary = fs.summarize_news([a], rule, forward_from=date(2026, 11, 1))
    over = summary.forward["overreaction_likely"]
    assert summary.rule_days["forward"] == 1
    assert summary.rule_mean["forward"][1] == pytest.approx(0.01)
    assert over.minus_rule[1] == pytest.approx((94 / 92 - 1) - 0.01)


# --- the readers --------------------------------------------------------------------------


def test_the_spreads_view_reads_the_stored_day_plans(tmp_path, monkeypatch) -> None:
    import src.common.spreads_view as view
    import src.spreads.store as st
    from src.common.schemas import (
        SpreadBriefResult,
        SpreadDayPlan,
        SpreadLlmCall,
        SpreadMarketSnapshot,
    )

    path = tmp_path / "spreads.db"
    monkeypatch.setattr(st, "_engine", None)
    monkeypatch.setattr(st, "_SessionLocal", None)
    monkeypatch.setattr(st, "_resolve_url", lambda: f"sqlite:///{path}")
    monkeypatch.setattr(view, "_path", lambda: path)
    st.init_spreads_db()
    now = datetime(2026, 11, 10, 14, 33, tzinfo=UTC)
    ok = SpreadBriefResult(
        plan=SpreadDayPlan(bias="bearish", skip_conditions=["Skip if SPY below 700"]),
        market=SpreadMarketSnapshot(),
        call=SpreadLlmCall(model="opus", effort="high", prompt_text="p"),
    )
    failed = SpreadBriefResult(
        plan=None,
        market=SpreadMarketSnapshot(),
        call=SpreadLlmCall(model="opus", effort="high", prompt_text="p", error="timeout"),
    )
    st.record_day_plan(date(2026, 11, 10), ok, now)
    st.record_day_plan(date(2026, 11, 11), failed, now + timedelta(days=1))
    plans = view.day_plans()
    assert plans is not None
    assert [(p.day, p.failed, p.bias, p.skip_conditions) for p in plans] == [
        (date(2026, 11, 10), False, "bearish", ("Skip if SPY below 700",)),
        (date(2026, 11, 11), True, None, ()),
    ]
    # review M8: one corrupt plan row is read as a failed (unscorable) plan, the rest still read
    import sqlite3

    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO spread_day_plans (day, failed, model, effort, plan, market, prompt_text, created_at) "
        "VALUES ('2026-11-09', 0, 'opus', 'high', '{oops', '{}', 'p', '2026-11-09 14:00:00')"
    )
    con.commit()
    con.close()
    plans = view.day_plans()
    assert plans is not None
    assert [(p.day, p.failed, p.bias) for p in plans] == [
        (date(2026, 11, 9), True, None),
        (date(2026, 11, 10), False, "bearish"),
        (date(2026, 11, 11), True, None),
    ]
    monkeypatch.setattr(view, "_path", lambda: tmp_path / "absent.db")
    assert view.day_plans() is None


def test_the_news_reader_returns_the_verdict_posts(news_db) -> None:
    from src.news.store.models import NewsPostRow
    from src.news.store.session import news_session

    def post(kind: str, subject: str | None, verdict: str | None, at: datetime) -> NewsPostRow:
        payload: dict = {"kind": kind}
        if verdict is not None:
            payload["explanation"] = {"verdict": verdict}
        return NewsPostRow(kind=kind, subject=subject, posted_at=at, payload=payload)

    with news_session() as s:
        s.add(post("ticker_move", "ABC", "overreaction_likely", datetime(2026, 11, 11, 18, 0)))
        s.add(post("ticker_move", "XYZ", "priced_in", datetime(2026, 11, 11, 18, 5)))
        s.add(post("digest_close", None, None, datetime(2026, 11, 11, 21, 0)))
        s.add(post("ticker_move", "ABC", "further_upside_likely", datetime(2026, 11, 12, 15, 0)))
    posts = fs.load_verdict_posts()
    assert [(p.symbol, p.verdict) for p in posts] == [
        ("ABC", "overreaction_likely"),
        ("ABC", "further_upside_likely"),
    ]
    assert posts[0].posted_at == datetime(2026, 11, 11, 18, 0, tzinfo=UTC)


def test_the_module_reads_only_and_stays_off_the_enrichment_loop() -> None:
    text = Path(fs.__file__).read_text()
    for banned in (
        "session.add",
        "session.merge",
        "session.delete",
        "session.commit",
        "src.claude",
    ):
        assert banned not in text


def test_the_news_report_reads_posts_and_closes_end_to_end(db, news_db) -> None:
    from src.news.store.models import NewsPostRow
    from src.news.store.session import news_session
    from src.storage.models import PriceHistoryRow

    with db() as s:
        for day, close in _drop_path().items():
            s.add(
                PriceHistoryRow(
                    symbol="ABC", obs_date=day, open=close, high=close, low=close, close=close
                )
            )
    with news_session() as s:
        s.add(
            NewsPostRow(
                kind="ticker_move",
                subject="ABC",
                posted_at=datetime(2026, 11, 11, 18, 0),
                payload={"explanation": {"verdict": "overreaction_likely"}},
            )
        )
    text = fs.news_report(date(2026, 11, 20), forward_from=date(2026, 11, 1))
    assert "verdict posts 1: scored 1" in text
    assert "overreaction_likely: posts 1, event-day clusters 1" in text


def test_the_scripts_write_the_combined_report(tmp_path, monkeypatch) -> None:
    from scripts import score_news_verdicts as news_script
    from scripts import score_spreads_plans as spreads_script

    for script in (news_script, spreads_script):
        monkeypatch.setattr(script, "REPORT_DIR", tmp_path / "reports")
        monkeypatch.setattr(script, "combined_report", lambda today: "# Free streams\n")
        monkeypatch.setattr(script, "today_et", lambda: date(2026, 11, 20))
    monkeypatch.setattr(news_script, "news_report", lambda today: "news\n")
    monkeypatch.setattr(spreads_script, "spreads_report", lambda today: "spreads\n")
    assert news_script.main() == 0 and spreads_script.main() == 0
    assert (tmp_path / "reports" / "free_streams_2026-11-20.md").read_text() == "# Free streams\n"
