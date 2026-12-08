"""The forum sources: Reddit's official OAuth API, Bluesky's official search API and published RSS
feeds.

Access rules (checked 2026-12-08, see SETUP.md §24): Reddit's unauthenticated ``.json`` pages and
its RSS feeds are gone, so Reddit is read only through the API with an app Reddit has approved. A
source that refuses or blocks is reported and left alone: one honest, generic User-Agent, no
browser impersonation, no retries around a block, and a pause between requests. Nothing here raises.
"""

from __future__ import annotations

import html
import logging
import re
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from src.common.config import CommunityCfg, CommunityFeedCfg
from src.community.schemas import ForumPost, SourceReport, SourceStatus

log = logging.getLogger(__name__)

_TIMEOUT = 20.0
_MAX_FEED_BYTES = 5_000_000
_MAX_TEXT = 6000  # characters of one post that are read
_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<(?:br|/p|/li|/div)[^>]*>", re.I)
_DC = "{http://purl.org/dc/elements/1.1/}"
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
_REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
_REDDIT_API = "https://oauth.reddit.com"
_BLUESKY_API = "https://bsky.social/xrpc"
_NOBODY = {"[deleted]", "[removed]"}
_BOTS = {"automoderator"}

Sleep = Callable[[float], None]


class Refused(Exception):
    """A source said no, or could not be reached."""

    def __init__(self, reason: str, *, status: int | None = None) -> None:
        super().__init__(reason)
        self.status = status


def make_client(user_agent: str, *, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": user_agent},
        timeout=_TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def _send(client: httpx.Client, method: str, url: str, **kwargs: Any) -> httpx.Response:
    try:
        response = client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise Refused(f"could not be reached ({type(exc).__name__})") from exc
    if response.status_code != 200:
        why = "rate limit reached" if response.status_code == 429 else "refused"
        raise Refused(f"{why} (HTTP {response.status_code})", status=response.status_code)
    return response


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise Refused("answered with something that is not data") from exc


def _plain(text: str) -> str:
    text = _TAG.sub(" ", _BREAK.sub("\n", html.unescape(text)))
    return html.unescape(text)[:_MAX_TEXT].strip()


# --------------------------------------------------------------------------- #
# Reddit (official OAuth API, application-only)
# --------------------------------------------------------------------------- #


def _reddit_author(name: object) -> str:
    return "" if not isinstance(name, str) or name in _NOBODY else name


def _reddit_get(
    client: httpx.Client, token: str, path: str, params: dict[str, Any], sleep: Sleep, pause: float
) -> Any:
    sleep(pause)
    response = _send(
        client,
        "GET",
        f"{_REDDIT_API}{path}",
        params={**params, "raw_json": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    try:  # Reddit says how many calls are left in the window; wait it out rather than run into it
        if float(response.headers["x-ratelimit-remaining"]) < 2:
            sleep(min(float(response.headers["x-ratelimit-reset"]), 60.0))
    except (KeyError, ValueError):
        pass
    return _json(response)


def _children(listing: Any) -> list[dict[str, Any]]:
    try:
        return [c for c in listing["data"]["children"] if isinstance(c, dict)]
    except (KeyError, TypeError):
        return []


def _walk(listing: Any) -> Iterator[dict[str, Any]]:
    """Every comment of a thread, replies included (collapsed "more" stubs are left)."""
    for child in _children(listing):
        if child.get("kind") != "t1":
            continue
        data = child.get("data") or {}
        yield data
        if isinstance(data.get("replies"), dict):
            yield from _walk(data["replies"])


def _reddit_post(
    data: dict[str, Any], source: str, *, selling_only: bool, since: datetime
) -> ForumPost | None:
    created = data.get("created_utc")
    if not isinstance(created, int | float):
        return None
    posted = datetime.fromtimestamp(created, UTC)
    author = _reddit_author(data.get("author"))
    if posted < since or author.lower() in _BOTS:
        return None
    return ForumPost(
        source=source,
        author=author,
        title=str(data.get("title") or "")[:500],
        text=str(data.get("selftext") or data.get("body") or "")[:_MAX_TEXT],
        posted_at=posted,
        selling_only=selling_only,
    )


def _read_subreddit(
    cfg: CommunityCfg,
    name: str,
    *,
    selling_only: bool,
    token: str,
    since: datetime,
    client: httpx.Client,
    sleep: Sleep,
) -> tuple[list[ForumPost], str]:
    """The subreddit's new and top-of-the-week posts, and the comments of its busiest threads.
    Returns the posts and, when comments could not all be read, why."""
    pause = cfg.request_pause_seconds
    limit = cfg.reddit.listing_limit
    source = f"reddit:{name}"
    threads: dict[str, dict[str, Any]] = {}
    for path, params in (("new", {"limit": limit}), ("top", {"t": "week", "limit": limit})):
        listing = _reddit_get(client, token, f"/r/{name}/{path}", params, sleep, pause)
        for child in _children(listing):
            data = child.get("data") or {}
            if child.get("kind") == "t3" and data.get("id"):
                threads[str(data["id"])] = data
    posts = [
        p
        for data in threads.values()
        if (p := _reddit_post(data, source, selling_only=selling_only, since=since))
    ]
    busiest = sorted(threads.values(), key=lambda d: d.get("num_comments") or 0, reverse=True)
    problem = ""
    for data in busiest[: cfg.reddit.comment_threads]:
        if not data.get("num_comments"):
            break
        try:
            thread = _reddit_get(
                client,
                token,
                f"/comments/{data['id']}",
                {"limit": 200, "depth": 5, "sort": "top"},
                sleep,
                pause,
            )
        except Refused as exc:
            problem = f"some comments {exc}"
            if exc.status == 429:
                break
            continue
        if not isinstance(thread, list) or len(thread) < 2:
            continue
        posts += [
            p
            for comment in _walk(thread[1])
            if (p := _reddit_post(comment, source, selling_only=selling_only, since=since))
        ]
    return posts, problem


def fetch_reddit(
    cfg: CommunityCfg,
    *,
    client_id: str,
    client_secret: str,
    since: datetime,
    client: httpx.Client,
    sleep: Sleep = time.sleep,
) -> tuple[list[ForumPost], list[SourceReport]]:
    if not cfg.reddit.enabled:
        return [], [SourceReport(name="Reddit", status="skipped", note="turned off in config")]
    if not client_id or not client_secret:
        note = "no app credentials (REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET in .env)"
        return [], [SourceReport(name="Reddit", status="skipped", note=note)]
    try:
        response = _send(
            client,
            "POST",
            _REDDIT_TOKEN_URL,
            auth=(client_id, client_secret),
            data={"grant_type": "client_credentials"},
        )
        token = str(_json(response)["access_token"])
    except (Refused, KeyError, TypeError) as exc:
        note = f"sign-in {exc}" if isinstance(exc, Refused) else "sign-in gave no token"
        return [], [SourceReport(name="Reddit", status="failed", note=note)]

    wanted = [(n, False) for n in cfg.reddit.subreddits]
    wanted += [(n, True) for n in cfg.reddit.general_subreddits]
    posts: list[ForumPost] = []
    reports: list[SourceReport] = []
    limited = ""
    for name, selling_only in wanted:
        label = f"r/{name}"
        if limited:
            reports.append(SourceReport(name=label, status="failed", note=limited))
            continue
        try:
            got, problem = _read_subreddit(
                cfg,
                name,
                selling_only=selling_only,
                token=token,
                since=since,
                client=client,
                sleep=sleep,
            )
        except Refused as exc:
            reports.append(SourceReport(name=label, status="failed", note=str(exc)))
            if exc.status == 429:
                limited = "not tried: Reddit's rate limit was reached"
            continue
        posts += got
        status: SourceStatus = "partial" if problem else "ok"
        reports.append(SourceReport(name=label, status=status, note=problem, posts=len(got)))
    return posts, reports


# --------------------------------------------------------------------------- #
# Bluesky (official API, app password)
# --------------------------------------------------------------------------- #


def fetch_bluesky(
    cfg: CommunityCfg,
    *,
    handle: str,
    password: str,
    since: datetime,
    client: httpx.Client,
    sleep: Sleep = time.sleep,
) -> tuple[list[ForumPost], SourceReport]:
    name = "Bluesky"
    if not cfg.bluesky.enabled:
        return [], SourceReport(name=name, status="skipped", note="turned off in config")
    if not handle or not password:
        note = "no app password (BLUESKY_HANDLE / BLUESKY_APP_PASSWORD in .env)"
        return [], SourceReport(name=name, status="skipped", note=note)
    try:
        response = _send(
            client,
            "POST",
            f"{_BLUESKY_API}/com.atproto.server.createSession",
            json={"identifier": handle, "password": password},
        )
        token = str(_json(response)["accessJwt"])
    except (Refused, KeyError, TypeError) as exc:
        note = f"sign-in {exc}" if isinstance(exc, Refused) else "sign-in gave no token"
        return [], SourceReport(name=name, status="failed", note=note)

    found: dict[str, ForumPost] = {}
    problem = ""
    for query in cfg.bluesky.queries:
        sleep(cfg.request_pause_seconds)
        try:
            data = _json(
                _send(
                    client,
                    "GET",
                    f"{_BLUESKY_API}/app.bsky.feed.searchPosts",
                    params={
                        "q": query,
                        "sort": "latest",
                        "limit": 100,
                        "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
            )
        except Refused as exc:
            problem = f"a search {exc}"
            if exc.status == 429:
                break
            continue
        for item in data.get("posts") or [] if isinstance(data, dict) else []:
            try:
                record = item["record"]
                posted = datetime.fromisoformat(str(record["createdAt"]).replace("Z", "+00:00"))
                if posted.tzinfo is None or posted < since:
                    continue
                found[str(item["uri"])] = ForumPost(
                    source="bluesky",
                    author=str(item["author"]["did"]),
                    text=str(record["text"])[:_MAX_TEXT],
                    posted_at=posted,
                    selling_only=True,  # a word search turns up anything
                )
            except (KeyError, TypeError, ValueError):
                continue
    posts = list(found.values())
    outcome: SourceStatus = "ok" if not problem else ("partial" if posts else "failed")
    return posts, SourceReport(name=name, status=outcome, note=problem, posts=len(posts))


# --------------------------------------------------------------------------- #
# Published RSS feeds
# --------------------------------------------------------------------------- #


def _feed_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _feed_author(item: ElementTree.Element) -> str:
    creator = (item.findtext(f"{_DC}creator") or "").strip()
    if creator:
        return creator
    link = urlsplit((item.findtext("link") or "").strip())
    first = link.path.strip("/").split("/", 1)[0]
    return f"{first[1:]}@{link.netloc}" if first.startswith("@") else ""  # Mastodon


def fetch_feed(
    feed: CommunityFeedCfg, *, since: datetime, client: httpx.Client
) -> tuple[list[ForumPost], SourceReport]:
    def failed(note: str) -> tuple[list[ForumPost], SourceReport]:
        return [], SourceReport(name=feed.name, status="failed", note=note)

    try:
        response = _send(client, "GET", feed.url)
    except Refused as exc:
        return failed(str(exc))
    if len(response.content) > _MAX_FEED_BYTES:
        return failed("the feed is too large")
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        return failed("not a feed (a challenge or error page)")
    if root.tag != "rss":
        return failed("not a feed (a challenge or error page)")
    posts = []
    for item in root.iter("item"):
        posted = _feed_date(item.findtext("pubDate"))
        if posted is None or posted < since:
            continue
        body = item.findtext(f"{_CONTENT}encoded") or item.findtext("description") or ""
        posts.append(
            ForumPost(
                source=feed.name,
                platform=urlsplit(feed.url).netloc,
                author=_feed_author(item),
                title=_plain(item.findtext("title") or "")[:500],
                text=_plain(body),
                posted_at=posted,
                selling_only=feed.selling_only,
            )
        )
    return posts, SourceReport(name=feed.name, status="ok", posts=len(posts))


# --------------------------------------------------------------------------- #
# All of them
# --------------------------------------------------------------------------- #


def collect(
    cfg: CommunityCfg,
    *,
    reddit_id: str,
    reddit_secret: str,
    bluesky_handle: str,
    bluesky_password: str,
    since: datetime,
    client: httpx.Client,
    sleep: Sleep = time.sleep,
) -> tuple[list[ForumPost], list[SourceReport]]:
    """Every post inside the window from every source, with one report line per source."""
    posts: list[ForumPost] = []
    reports: list[SourceReport] = []

    def run(name: str, fetch: Callable[[], tuple[list[ForumPost], Any]]) -> None:
        try:
            got, report = fetch()
        except Exception as exc:  # noqa: BLE001 - one source never ends the run
            log.warning("community: source %s failed", name, exc_info=True)
            got, report = [], SourceReport(name=name, status="failed", note=type(exc).__name__)
        posts.extend(got)
        reports.extend(report if isinstance(report, list) else [report])

    run(
        "Reddit",
        lambda: fetch_reddit(
            cfg,
            client_id=reddit_id,
            client_secret=reddit_secret,
            since=since,
            client=client,
            sleep=sleep,
        ),
    )
    run(
        "Bluesky",
        lambda: fetch_bluesky(
            cfg,
            handle=bluesky_handle,
            password=bluesky_password,
            since=since,
            client=client,
            sleep=sleep,
        ),
    )
    for feed in cfg.feeds:
        sleep(cfg.request_pause_seconds)
        run(feed.name, lambda feed=feed: fetch_feed(feed, since=since, client=client))  # type: ignore[misc]
    return posts, reports
