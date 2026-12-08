"""The community scan's forum sources (src/community/sources.py). Every request goes to an
``httpx.MockTransport``: no test touches the network. A source that has no credentials is skipped,
one that refuses is reported and left alone, and nothing pretends to be a browser."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from src.common.config import CommunityCfg, CommunityFeedCfg
from src.community import sources

NOW = datetime(2026, 12, 11, 17, 30, tzinfo=UTC)
SINCE = NOW - timedelta(days=7)
UA = "weekly-forum-digest/1.0"

Handler = Callable[[httpx.Request], httpx.Response]


def _client(handler: Handler, seen: list[httpx.Request] | None = None) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return handler(request)

    return sources.make_client(UA, transport=httpx.MockTransport(handle))


def _cfg(**reddit: object) -> CommunityCfg:
    return CommunityCfg(
        request_pause_seconds=0,
        reddit={"subreddits": ["thetagang"], "general_subreddits": [], **reddit},
        feeds=[],
    )


def _ts(days_ago: float) -> float:
    return (NOW - timedelta(days=days_ago)).timestamp()


def _listing(*children: dict) -> dict:
    return {"kind": "Listing", "data": {"children": list(children), "after": None}}


def _post(pid: str, author: str, title: str, body: str, days_ago: float, comments: int) -> dict:
    return {
        "kind": "t3",
        "data": {
            "id": pid,
            "author": author,
            "title": title,
            "selftext": body,
            "created_utc": _ts(days_ago),
            "num_comments": comments,
        },
    }


def _comment(author: str, body: str, days_ago: float, replies: dict | str = "") -> dict:
    return {
        "kind": "t1",
        "data": {
            "author": author,
            "body": body,
            "created_utc": _ts(days_ago),
            "replies": replies,
        },
    }


def _reddit_api(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/v1/access_token":
        return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
    assert request.headers["authorization"] == "Bearer tok"
    if path in ("/r/thetagang/new", "/r/thetagang/top"):
        return httpx.Response(
            200,
            json=_listing(
                _post("a1", "alice", "Weekly picks", "sold NVDA 150p", 1, 2),
                _post("a2", "AutoModerator", "Rules", "read them", 1, 0),
                _post("a3", "old", "Ancient", "sold AMD 100p", 40, 0),
            ),
        )
    if path == "/comments/a1":
        reply = _listing(_comment("carol", "sold SOFI puts", 0.5))
        return httpx.Response(
            200,
            json=[
                _listing(),
                _listing(
                    _comment("bob", "CC on PLTR", 0.7, reply),
                    _comment("[deleted]", "sold HOOD puts", 0.7),
                    {"kind": "more", "data": {"count": 3}},
                ),
            ],
        )
    return httpx.Response(404)


def test_reddit_uses_the_official_api_and_reads_posts_and_comments() -> None:
    seen: list[httpx.Request] = []
    with _client(_reddit_api, seen) as client:
        posts, reports = sources.fetch_reddit(
            _cfg(), client_id="id", client_secret="secret", since=SINCE, client=client
        )
    assert [(r.name, r.status) for r in reports] == [("r/thetagang", "ok")]
    texts = {p.text for p in posts}
    assert texts == {"sold NVDA 150p", "CC on PLTR", "sold SOFI puts", "sold HOOD puts"}
    by_text = {p.text: p for p in posts}
    assert by_text["sold HOOD puts"].author == ""  # a deleted account is nobody in particular
    assert by_text["sold NVDA 150p"].source == "reddit:thetagang"
    assert reports[0].posts == 4
    assert seen[0].url.host == "www.reddit.com"
    assert {r.url.host for r in seen[1:]} == {"oauth.reddit.com"}
    assert {r.headers["user-agent"] for r in seen} == {UA}


def test_a_general_subreddit_counts_only_selling_posts() -> None:
    cfg = _cfg(subreddits=[], general_subreddits=["thetagang"], comment_threads=0)
    with _client(_reddit_api) as client:
        posts, _ = sources.fetch_reddit(
            cfg, client_id="id", client_secret="secret", since=SINCE, client=client
        )
    assert posts and all(p.selling_only for p in posts)


def test_reddit_without_credentials_is_skipped_without_a_request() -> None:
    seen: list[httpx.Request] = []
    with _client(_reddit_api, seen) as client:
        posts, reports = sources.fetch_reddit(
            _cfg(), client_id="", client_secret="", since=SINCE, client=client
        )
    assert posts == [] and seen == []
    assert [(r.name, r.status) for r in reports] == [("Reddit", "skipped")]
    assert "REDDIT_CLIENT_ID" in reports[0].note


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_refused_reddit_login_stops_there(status: int) -> None:
    seen: list[httpx.Request] = []
    with _client(lambda r: httpx.Response(status), seen) as client:
        posts, reports = sources.fetch_reddit(
            _cfg(), client_id="id", client_secret="x", since=SINCE, client=client
        )
    assert posts == [] and len(seen) == 1
    assert [(r.status, str(status) in r.note) for r in reports] == [("failed", True)]


def test_a_rate_limit_stops_every_remaining_subreddit() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/access_token":
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(429)

    cfg = _cfg(subreddits=["thetagang", "Optionswheel", "CoveredCalls"])
    with _client(handler, seen) as client:
        _, reports = sources.fetch_reddit(
            cfg, client_id="id", client_secret="x", since=SINCE, client=client
        )
    assert len(seen) == 2  # the login and the first refused listing, nothing after
    assert [r.status for r in reports] == ["failed", "failed", "failed"]


_RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel><title>Options</title>
<item><title>Theta selling</title><pubDate>Wed, 09 Dec 2026 10:00:00 +0000</pubDate>
  <dc:creator>trader1</dc:creator>
  <content:encoded><![CDATA[<div><b>sold NVDA puts</b> again</div>]]></content:encoded></item>
<item><pubDate>Thu, 10 Dec 2026 10:00:00 +0000</pubDate>
  <link>https://mastodon.example/@optionsguy/1122</link>
  <description>&lt;p&gt;sold &lt;a&gt;#PLTR&lt;/a&gt; puts&lt;/p&gt;</description></item>
<item><title>old</title><pubDate>Sun, 01 Nov 2026 10:00:00 +0000</pubDate>
  <description>sold AMD puts</description></item>
</channel></rss>"""

FEED = CommunityFeedCfg(name="elitetrader-options", url="https://forum.example/index.rss")


def test_a_published_feed_is_read_with_authors_and_stripped_html() -> None:
    with _client(lambda r: httpx.Response(200, text=_RSS)) as client:
        posts, report = sources.fetch_feed(FEED, since=SINCE, client=client)
    assert (report.status, report.posts) == ("ok", 2)
    assert [(p.author, " ".join(p.text.split())) for p in posts] == [
        ("trader1", "sold NVDA puts again"),
        ("optionsguy@mastodon.example", "sold #PLTR puts"),
    ]
    assert all(p.selling_only for p in posts)


@pytest.mark.parametrize(
    ("response", "words"),
    [
        (httpx.Response(403), "403"),
        (httpx.Response(200, text="<html><body>Just a moment...</body>"), "not a feed"),
        (httpx.Response(200, text="<html></html>"), "not a feed"),
    ],
)
def test_a_feed_that_blocks_or_is_not_a_feed_is_reported(
    response: httpx.Response, words: str
) -> None:
    with _client(lambda r: response) as client:
        posts, report = sources.fetch_feed(FEED, since=SINCE, client=client)
    assert posts == [] and report.status == "failed" and words in report.note


def test_a_network_error_never_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with _client(handler) as client:
        posts, report = sources.fetch_feed(FEED, since=SINCE, client=client)
    assert posts == [] and report.status == "failed"


def _bluesky_api(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/xrpc/com.atproto.server.createSession":
        assert json.loads(request.content) == {"identifier": "me.test", "password": "app-pw"}
        return httpx.Response(200, json={"accessJwt": "jwt"})
    assert request.headers["authorization"] == "Bearer jwt"
    assert request.url.params["since"].startswith("2026-12-04")
    post = {
        "uri": "at://did:plc:1/app.bsky.feed.post/1",
        "author": {"did": "did:plc:1"},
        "record": {"text": "sold HIMS puts", "createdAt": "2026-12-09T10:00:00Z"},
    }
    return httpx.Response(200, json={"posts": [post]})


def test_bluesky_searches_once_per_query_and_keeps_one_copy_of_a_post() -> None:
    cfg = CommunityCfg(request_pause_seconds=0, bluesky={"queries": ["a", "b"]})
    seen: list[httpx.Request] = []
    with _client(_bluesky_api, seen) as client:
        posts, report = sources.fetch_bluesky(
            cfg, handle="me.test", password="app-pw", since=SINCE, client=client
        )
    assert [(p.author, p.text, p.selling_only) for p in posts] == [
        ("did:plc:1", "sold HIMS puts", True)
    ]
    assert (report.status, report.posts, len(seen)) == ("ok", 1, 3)


def test_bluesky_without_an_app_password_is_skipped() -> None:
    with _client(_bluesky_api) as client:
        posts, report = sources.fetch_bluesky(
            _cfg(), handle="", password="", since=SINCE, client=client
        )
    assert posts == [] and report.status == "skipped" and "BLUESKY_APP_PASSWORD" in report.note


def test_collect_reads_every_source_and_never_raises(monkeypatch) -> None:
    cfg = CommunityCfg(
        request_pause_seconds=0,
        feeds=[FEED, CommunityFeedCfg(name="broken", url="https://broken.example/x.rss")],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "broken.example":
            raise RuntimeError("unexpected")  # a bug in one source must not end the run
        return httpx.Response(200, text=_RSS)

    with _client(handler) as client:
        posts, reports = sources.collect(
            cfg,
            reddit_id="",
            reddit_secret="",
            bluesky_handle="",
            bluesky_password="",
            since=SINCE,
            client=client,
        )
    assert len(posts) == 2
    assert [(r.name, r.status) for r in reports] == [
        ("Reddit", "skipped"),
        ("Bluesky", "skipped"),
        ("elitetrader-options", "ok"),
        ("broken", "failed"),
    ]


def test_the_client_names_nobody() -> None:
    with sources.make_client(CommunityCfg().user_agent) as client:
        agent = client.headers["user-agent"]
    assert agent == UA
    for word in ("mozilla", "chrome", "ibkr", "@"):
        assert word not in agent.lower()
