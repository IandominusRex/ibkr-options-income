# tests/test_news_alerts.py
from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd

from src.common.config import get_config
from src.news import alerts as AL
from src.news.facts import Analytics
from src.news.playbook import load_playbook
from src.news.schemas import ItemView
from src.news.tape import Quote
from src.news.triggers import AlertCandidate

NOW = datetime(2026, 10, 14, 12, 31, tzinfo=UTC)


def _ctx() -> AL.AlertContext:
    an = Analytics(
        technicals=lambda s: None,
        iv=lambda s: None,
        sector=lambda s: None,
        quote=lambda s: Quote(symbol=s, last=100, prev_close=102, change_pct=-1.96),
        daily=lambda s: pd.DataFrame(),
        past_earnings=lambda s: [],
    )
    return AL.AlertContext(
        cfg=get_config(),
        an=an,
        pb=load_playbook(),
        now=NOW,
        today=date(2026, 10, 14),
        positions=[],
        held=set(),
        universe={"NVDA"},
        backdrop=None,
        tape={"SPY": Quote(symbol="SPY", change_pct=-2.1)},
    )


def test_pick_primary_by_rank() -> None:
    items = [
        ItemView(title="a", source_domain="yahoo.com", url="u1"),
        ItemView(title="b", source_domain="reuters.com", url="u2"),
    ]
    assert AL.pick_primary(items, ["reuters.com", "cnbc.com"]).url == "u2"
    assert AL.pick_primary([], ["reuters.com"]) is None


def test_the_card_names_the_configured_reaction_window() -> None:
    """The column was headed "15m" whatever ``news.reaction.window_min`` said."""
    from src.news.render import render_card
    from src.news.schemas import CardPayload, GridRow

    p = CardPayload(
        kind="macro_print",
        title="CPI hot",
        emoji="🔴",
        when=datetime(2026, 10, 14, 12, 30, tzinfo=UTC),
        grid=[GridRow(asset="stocks", textbook="🔴")],
        reaction_min=30,
    )
    assert "Actual (30m)" in render_card(p).text
    old = CardPayload.model_validate({**p.model_dump(), "reaction_min": None})
    assert "Actual (15m)" in render_card(old).text  # cards stored before the field existed


def test_macro_card_has_textbook_grid_and_pending_actual(news_db) -> None:
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            EconEventRow(
                event_key="k1",
                title="CPI m/m",
                playbook_key="cpi",
                scheduled_at=datetime(2026, 10, 14, 12, 30),
                impact="High",
                forecast="0.3%",
                previous="0.2%",
                actual="0.4%",
                surprise_dir="hot",
                alerted=False,
            )
        )
    c = AlertCandidate(
        kind="macro_print",
        subject="2026-10-14T12:30",
        critical=True,
        event_keys=["k1"],
        detail={"primary": "CPI m/m"},
    )
    p = AL.build_card(c, _ctx())
    assert p.emoji == "🔴" and "hotter" in p.title.lower()
    assert p.headline_line.startswith("CPI m/m 0.4% vs 0.3% est")
    stocks = next(g for g in p.grid if g.asset == "stocks")
    assert stocks.textbook == "🔴" and stocks.actual is None
    assert p.grid_note == "📈 reaction in ~15 min" and p.reaction_min == 15


def test_cluster_already_posted_becomes_update(news_db) -> None:
    from src.news.store.models import NewsPostRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    first = AL.CardPayload(
        kind="breaking", title="Ceasefire agreed", emoji="🕊️", when=NOW, cluster_ids=[7]
    )
    with news_session() as s:
        s.add(
            NewsPostRow(
                kind="breaking",
                subject="cluster:7",
                telegram_message_id=99,
                cluster_ids=[7],
                posted_at=naive_utc(NOW),
                payload=first.model_dump(mode="json"),
                critical=True,
                silent=False,
                edits=0,
                stage="facts",
            )
        )
    second = AL.CardPayload(
        kind="market_move", title="SPY +2%", emoji="🟢", when=NOW, cluster_ids=[7]
    )
    act = AL.plan_alert(
        AlertCandidate(kind="market_move", subject="SPY:+2", critical=False, cluster_ids=[7]),
        second,
        now=NOW,
        max_edits=3,
    )
    assert act.action == "update" and act.post_id is not None
    assert act.payload.updates and "SPY +2%" in act.payload.updates[0]


def test_update_cap_turns_into_reply(news_db) -> None:
    from src.news.store.models import NewsPostRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    base = AL.CardPayload(kind="breaking", title="x", emoji="•", when=NOW, cluster_ids=[8])
    with news_session() as s:
        s.add(
            NewsPostRow(
                kind="breaking",
                subject="cluster:8",
                telegram_message_id=5,
                cluster_ids=[8],
                posted_at=naive_utc(NOW),
                payload=base.model_dump(mode="json"),
                critical=True,
                silent=False,
                edits=3,
                stage="facts",
            )
        )
    act = AL.plan_alert(
        AlertCandidate(kind="breaking", subject="cluster:8b", critical=True, cluster_ids=[8]),
        base,
        now=NOW,
        max_edits=3,
    )
    assert act.action == "reply"


def _post(
    s, *, kind: str, subject: str, cluster_ids: list[int], payload: AL.CardPayload, edits: int = 0
) -> None:
    from src.news.store.models import NewsPostRow
    from src.news.store.queries import naive_utc

    s.add(
        NewsPostRow(
            kind=kind,
            subject=subject,
            telegram_message_id=1,
            cluster_ids=cluster_ids,
            posted_at=naive_utc(NOW),
            payload=payload.model_dump(mode="json"),
            critical=False,
            silent=False,
            edits=edits,
            stage="facts",
        )
    )


def test_same_kind_and_subject_becomes_update(news_db) -> None:
    from src.news.store.session import news_session

    first = AL.CardPayload(
        kind="ticker_move", subject="NVDA", title="NVDA -4.0%", emoji="📉", when=NOW
    )
    with news_session() as s:
        _post(s, kind="ticker_move", subject="NVDA", cluster_ids=[], payload=first)
    new = AL.CardPayload(
        kind="ticker_move", subject="NVDA", title="NVDA -6.0%", emoji="📉", when=NOW
    )
    act = AL.plan_alert(
        AlertCandidate(kind="ticker_move", subject="NVDA", critical=False, symbols=["NVDA"]),
        new,
        now=NOW,
        max_edits=3,
    )
    assert act.action == "update" and "NVDA -6.0%" in act.payload.updates[0]


def test_unrelated_or_stale_post_is_a_new_card(news_db) -> None:
    from datetime import timedelta

    from src.news.store.models import NewsPostRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    old = AL.CardPayload(kind="breaking", title="old", emoji="•", when=NOW, cluster_ids=[9])
    with news_session() as s:
        _post(s, kind="breaking", subject="cluster:3", cluster_ids=[3], payload=old)
        s.add(
            NewsPostRow(
                kind="breaking",
                subject="cluster:9",
                telegram_message_id=2,
                cluster_ids=[9],
                posted_at=naive_utc(NOW - timedelta(days=2)),
                payload=old.model_dump(mode="json"),
                critical=True,
                silent=False,
                edits=0,
                stage="facts",
            )
        )
    new = AL.CardPayload(kind="breaking", title="new", emoji="•", when=NOW, cluster_ids=[9])
    act = AL.plan_alert(
        AlertCandidate(kind="breaking", subject="cluster:9", critical=True, cluster_ids=[9]),
        new,
        now=NOW,
        max_edits=3,
    )
    assert act.action == "new" and act.post_id is None and act.payload is new


def test_market_move_card_lists_the_tape(news_db) -> None:
    c = AlertCandidate(
        kind="market_move",
        subject="SPY:-2",
        critical=False,
        symbols=["SPY"],
        detail={"change_pct": -2.1, "level": -2},
    )
    p = AL.build_card(c, _ctx())
    assert p.title == "SPY -2.1% (crossed -2%)" and p.emoji == "🔴"
    assert p.facts_line == "SPY -2.1%"


def test_breaking_card_takes_primary_source_by_rank(news_db) -> None:
    from src.news.store.models import NewsClusterRow, NewsItemRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    t = naive_utc(NOW)
    with news_session() as s:
        cl = NewsClusterRow(
            headline="Strait of Hormuz closed",
            category="macro",
            first_seen=t,
            last_seen=t,
            source_count=2,
            source_domains=["finance.yahoo.com", "reuters.com"],
            tickers=[],
            tags=[],
            topic_class="geopolitics",
        )
        s.add(cl)
        s.flush()
        cid = cl.id
        for dom, url in (("finance.yahoo.com", "https://y/1"), ("reuters.com", "https://r/1")):
            s.add(
                NewsItemRow(
                    url=url,
                    url_hash=url,
                    title_hash=url,
                    title="Strait of Hormuz closed",
                    source=dom,
                    source_domain=dom,
                    category="macro",
                    origin="rss",
                    fetched_at=t,
                    cluster_id=cid,
                    image_url=f"{url}.png",
                )
            )
    p = AL.build_card(
        AlertCandidate(kind="breaking", subject=f"cluster:{cid}", critical=True, cluster_ids=[cid]),
        _ctx(),
    )
    assert p.title == "Strait of Hormuz closed" and p.cluster_ids == [cid]
    assert p.preview_url == "https://r/1" and p.links[0].name == "reuters.com"


def test_ticker_move_without_cluster_says_no_catalyst(news_db) -> None:
    c = AlertCandidate(kind="ticker_move", subject="NVDA", critical=False, symbols=["NVDA"])
    p = AL.build_card(c, _ctx())
    assert p.title == "NVDA -2.0% · no identifiable catalyst" and p.emoji == "📉"
    assert p.facts is not None and p.facts.get("Move today") is not None


def test_alert_sharing_a_cluster_with_a_brief_is_a_new_card(news_db) -> None:
    """Final review: a brief (or digest) is not an alert card. A held-name alert sharing a
    cluster with an earlier /news brief was folded into the brief as a silent edit."""
    from src.news.store.session import news_session

    brief = AL.CardPayload(
        kind="brief", subject="NVDA", title="NVDA brief", emoji="📈", when=NOW, cluster_ids=[11]
    )
    with news_session() as s:
        _post(s, kind="brief", subject="NVDA", cluster_ids=[11], payload=brief)
    new = AL.CardPayload(
        kind="ticker_move",
        subject="NVDA",
        title="NVDA -6.0%",
        emoji="📉",
        when=NOW,
        cluster_ids=[11],
    )
    act = AL.plan_alert(
        AlertCandidate(
            kind="ticker_move", subject="NVDA", critical=True, symbols=["NVDA"], cluster_ids=[11]
        ),
        new,
        now=NOW,
        max_edits=3,
    )
    assert act.action == "new"


def test_brief_reads_72h_of_clusters_but_an_alert_only_24h(news_db) -> None:
    """Spec §7.5.2: a brief carries the matching clusters of the last 72 h."""
    from datetime import timedelta

    from src.news.store.models import NewsClusterRow
    from src.news.store.queries import naive_utc
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            NewsClusterRow(
                headline="Nvidia story from two days ago",
                category="ticker",
                first_seen=naive_utc(NOW - timedelta(hours=40)),
                last_seen=naive_utc(NOW - timedelta(hours=40)),
                source_domains=["x.com"],
                source_count=1,
                tickers=["NVDA"],
                tags=[],
                title_tokens=[],
            )
        )
    c = AlertCandidate(kind="ticker_move", subject="NVDA", critical=True, symbols=["NVDA"])
    assert AL.ticker_card(c, _ctx(), kind="brief").cluster_ids != []
    assert AL.ticker_card(c, _ctx(), kind="ticker_move").cluster_ids == []


def test_macro_card_carries_the_candidates_criticality(news_db) -> None:
    """A medium playbook release is a non-critical candidate; the card must not re-promote it
    (quiet hours read payload.critical)."""
    from src.news.store.models import EconEventRow
    from src.news.store.session import news_session

    with news_session() as s:
        s.add(
            EconEventRow(
                event_key="k2",
                title="Unemployment Claims",
                playbook_key="jobless_claims",
                scheduled_at=datetime(2026, 10, 14, 12, 30),
                impact="Medium",
                forecast="210K",
                actual="230K",
                surprise_dir="hot",
                alerted=False,
            )
        )
    c = AlertCandidate(
        kind="macro_print", subject="2026-10-14T12:30", critical=False, event_keys=["k2"]
    )
    assert AL.build_card(c, _ctx()).critical is False


def _asts_story(s, *, headline, items, source_count=1):
    """One cluster tagged ASTS; *items* are (title, tickers, published, url)."""
    from src.news.store.models import NewsClusterRow, NewsItemRow
    from src.news.store.queries import naive_utc

    cl = NewsClusterRow(
        headline=headline,
        category="ticker",
        first_seen=naive_utc(NOW),
        last_seen=naive_utc(NOW),
        source_count=source_count,
        tickers=["ASTS"],
    )
    s.add(cl)
    s.flush()
    for title, tickers, published, url in items:
        s.add(
            NewsItemRow(
                url_hash=url[-38:],
                title_hash=title[:38],
                title=title,
                url=url,
                source="Benzinga",
                category="ticker",
                origin="finnhub",
                published_at=naive_utc(published),
                fetched_at=naive_utc(published),
                tickers=tickers,
                image_url=f"{url}.jpg",
                cluster_id=cl.id,
            )
        )
    return cl.id


def test_ticker_card_leads_with_the_newest_item_naming_the_symbol(news_db) -> None:
    """2026-10-09 ASTS -14.4%: the card led with "Why Is Arm Stock Falling Thursday?" (the
    first title of a cluster that had absorbed one ASTS item), linked the Arm article and
    showed Arm's logo, ranked a law-firm lawsuit ad second, and buried the catalyst."""
    from datetime import timedelta

    from src.news.store.session import news_session

    with news_session() as s:
        absorbed = _asts_story(
            s,
            headline="Why Is Arm Stock Falling Thursday?",
            items=[
                ("Why Is Arm Stock Falling Thursday?", [], NOW - timedelta(hours=8), "u/arm"),
                (
                    "Why Is AST SpaceMobile Stock Falling Thursday?",
                    ["ASTS"],
                    NOW - timedelta(hours=6),
                    "u/asts-thu",
                ),
            ],
        )
        lawsuit = _asts_story(
            s,
            headline="ASTS Investors Have Opportunity to Lead Securities Fraud Lawsuit",
            items=[
                (
                    "ASTS Investors Have Opportunity to Lead Securities Fraud Lawsuit",
                    ["ASTS"],
                    NOW - timedelta(minutes=10),
                    "u/law",
                )
            ],
            source_count=2,
        )
        catalyst = _asts_story(
            s,
            headline="AST SpaceMobile Falls 6% as SpaceX Spectrum Deal Closes Off Option",
            items=[
                (
                    "AST SpaceMobile Falls 6% as SpaceX Spectrum Deal Closes Off Option",
                    ["ASTS", "RKLB"],
                    NOW - timedelta(hours=1),
                    "u/spectrum",
                )
            ],
        )
    c = AlertCandidate(kind="ticker_move", subject="ASTS", critical=True, symbols=["ASTS"])
    p = AL.ticker_card(c, _ctx(), kind="ticker_move")
    assert p.headline_line.startswith("AST SpaceMobile Falls 6%")
    assert p.preview_url == "u/spectrum" and p.image_url == "u/spectrum.jpg"
    assert [lk.url for lk in p.links] == ["u/spectrum"]
    assert p.cluster_ids == [catalyst, absorbed] and lawsuit not in p.cluster_ids


def test_an_absorbed_cluster_shows_its_symbol_item_not_its_first_title(news_db) -> None:
    from datetime import timedelta

    from src.news.store.session import news_session

    with news_session() as s:
        _asts_story(
            s,
            headline="Why Is Arm Stock Falling Thursday?",
            items=[
                ("Why Is Arm Stock Falling Thursday?", [], NOW - timedelta(hours=8), "u/arm"),
                (
                    "Why Is AST SpaceMobile Stock Falling Thursday?",
                    ["ASTS"],
                    NOW - timedelta(hours=6),
                    "u/asts-thu",
                ),
            ],
        )
    c = AlertCandidate(kind="ticker_move", subject="ASTS", critical=True, symbols=["ASTS"])
    p = AL.ticker_card(c, _ctx(), kind="ticker_move")
    assert p.headline_line == "Why Is AST SpaceMobile Stock Falling Thursday?"
    assert p.preview_url == "u/asts-thu" and [lk.url for lk in p.links] == ["u/asts-thu"]
