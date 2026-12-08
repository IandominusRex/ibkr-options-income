"""The community scan's ticker extraction and counting (src/community/extract.py): pure Python,
no network. Symbols are validated against the exchange's own list, jargon and English words are
not tickers, and people are counted once however often they post."""

from __future__ import annotations

import pytest

from src.community.extract import mentions, tally
from src.community.schemas import ForumPost
from src.data.protocols import ListedSecurity

_NAMES = (
    "NVDA PLTR SOFI HOOD AMD HIMS SPY AI BE NOW ON IT ALL A F T V P S DTE CC DD IV CSP ITM OTM "
    "ATM EPS PM OPEN SO IBKR ER PT OI YOLO CEO USA ETF EOD LOW HIGH CASH PLAY NEXT REAL GOOD "
    "LOVE CAN GO HAS WELL MA RUN SMH RKLB MARA MSTR TSLA AAPL SOXL BTC STO BTO DM TA LEAP ROI FOR "
    "USD MTD YTD IVR XYZ DRIP BP PDT POP EOW"
).split()
LISTED = {s: ListedSecurity(symbol=s, name=f"{s} Corp", is_etf=s in {"SPY", "SMH"}) for s in _NAMES}


def found(text: str, *, title: str = "", selling_only: bool = False) -> dict[str, set[str]]:
    post = ForumPost(source="test", author="a", title=title, text=text, selling_only=selling_only)
    return {symbol: set(kinds) for symbol, kinds in mentions(post, LISTED)}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sold NVDA 150p for next week", {"NVDA": {"put"}}),
        ("Selling covered calls on SOFI and HOOD", {"SOFI": {"call"}, "HOOD": {"call"}}),
        ("CSP on PLTR, CC on AMD", {"PLTR": {"put"}, "AMD": {"call"}}),
        ("sold 5 NVDA puts and 2 AMD calls", {"NVDA": {"put"}, "AMD": {"call"}}),
        ("Sold puts on NVDA, AMD, PLTR", {"NVDA": {"put"}, "AMD": {"put"}, "PLTR": {"put"}}),
        ("Wheeling HIMS since March", {"HIMS": {"wheel"}}),
        ("STO 2x $RKLB 12/18 40p @ 1.10", {"RKLB": {"put"}}),
        ("my cash-secured put on TSLA got assigned", {"TSLA": {"put"}}),
        ("sold $spy puts this morning", {"SPY": {"put"}}),
        ("PLTR 12/18 $150 put, collected premium", {"PLTR": {"put"}}),
        ("bought back my MARA puts for a 50% win, sold them Monday", {"MARA": {"put"}}),
    ],
)
def test_what_people_are_selling(text: str, expected: dict[str, set[str]]) -> None:
    assert found(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "My CSP DTE was 30 and IV was high. Did my DD on AI.",
        "ITM, OTM or ATM? The EPS beat, CEO said so. YOLO in the USA before EOD.",
        "BE careful out there, sold puts at the BE price",
        "I would sell puts on it NOW but not ON this one",
        "F this market, A total mess",
        "SOLD PUTS ON ALL MY STOCKS TODAY WHAT A WIN FOR ME",
        "IBKR margin is great for selling puts",
        "SPX 6000p is the play",  # an index, not a listed security
        "see https://example.com/NVDA/PLTR for a chart",
        "P&L this week was great, S&P 500 puts expired",
        "paid $100 for the book, DM me, PT raised before ER, OI is huge",
        "ZZZZ and QQQQ 50p",  # not listed
        "YOU'RE going to love this, WE'LL SEE",
        "sold puts: MTD 900 USD, YTD great, IVR high, PDT rule, DRIP on, POP 80, EOW",
        "if you sell a put on XYZ and it drops, your BP is tied up",
    ],
)
def test_jargon_words_and_unlisted_text_are_not_tickers(text: str) -> None:
    assert found(text) == {}


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("$NOW 800p sold", "NOW"),
        ("sold BE 25p today", "BE"),
        ("sold F 10p for a few bucks", "F"),
        ("$AI puts sold again", "AI"),
        ("selling $IBKR 150 puts", "IBKR"),
        ("RUN 12p, sold three", "RUN"),
    ],
)
def test_a_word_like_ticker_needs_a_dollar_sign_or_a_strike(text: str, symbol: str) -> None:
    assert found(text) == {symbol: {"put"}}


def test_a_ticker_list_in_capitals_is_not_shouting() -> None:
    assert set(found("NVDA, AMD, PLTR, SOFI, HOOD - sold puts on all of these")) == {
        "NVDA",
        "AMD",
        "PLTR",
        "SOFI",
        "HOOD",
    }


def test_buying_options_is_a_mention_but_not_selling() -> None:
    assert found("I bought NVDA 150p as a hedge") == {"NVDA": set()}
    assert found("loaded up on AMD calls, to the moon") == {"AMD": set()}


def test_the_title_supplies_the_context_a_line_lacks() -> None:
    got = found("PLTR\nSOFI", title="What CSPs are you selling this week?")
    assert got == {"PLTR": {"put"}, "SOFI": {"put"}}


def test_a_general_forum_counts_only_selling_posts() -> None:
    assert found("NVDA earnings were great, 150p IV crush", selling_only=True) == {}
    assert found("sold a NVDA 150p", selling_only=True) == {"NVDA": {"put"}}
    assert found("NVDA 150p", selling_only=False) == {"NVDA": {"put"}}
    assert found("NVDA 150p", selling_only=True) == {}


def test_a_trade_log_heading_covers_the_lines_under_it() -> None:
    log = (
        "Todays Trades CSP\n# NVDA 10/20 $18p for +$28\n# SOFI 10/20 $17 for +$21\n"
        "Rolled (4)\n# PLTR 10/13 $8.5p to 10/20 for +$48\n"
        "Scalp\n# SPY 10/20 $435c for $20\nCC\n# HIMS 10/20 $21c for $21"
    )
    got = found(log, selling_only=True)
    assert got == {"NVDA": {"put"}, "SOFI": {"put"}, "PLTR": {"put"}, "HIMS": {"call"}}


def test_a_heading_does_not_spill_into_prose() -> None:
    text = "I like selling puts.\nUnrelated, my cousin works at NVDA and says things are busy."
    assert found(text, selling_only=True) == {}


def test_cash_covered_is_the_same_as_cash_secured() -> None:
    assert found("a cash-covered put on HIMS", selling_only=True) == {"HIMS": {"put"}}


def _post(author: str, text: str, source: str = "reddit:thetagang") -> ForumPost:
    return ForumPost(source=source, author=author, text=text)


def test_one_account_cannot_push_a_name() -> None:
    posts = [_post("pumper", f"sold MARA {n}p, MARA to the moon") for n in range(10, 30)]
    posts += [_post("alice", "sold NVDA 150p"), _post("bob", "sold a NVDA put")]
    rows = tally(posts, LISTED)
    assert [r.symbol for r in rows] == ["NVDA", "MARA"]
    nvda, mara = rows
    assert (nvda.selling_people, nvda.put_people, nvda.mentions) == (2, 2, 2)
    assert (mara.selling_people, mara.people) == (1, 1)


def test_the_same_text_from_many_accounts_counts_once() -> None:
    spam = "Sold HIMS 30p, easiest money ever, join my group"
    rows = tally([_post(f"bot{n}", spam) for n in range(8)], LISTED)
    assert [(r.symbol, r.selling_people) for r in rows] == [("HIMS", 1)]


def test_people_are_counted_per_side_and_source() -> None:
    posts = [
        _post("alice", "sold a SOFI put"),
        _post("alice", "now selling SOFI covered calls"),
        _post("alice", "sold SOFI puts again", source="bluesky"),
        _post("carol", "SOFI looks strong"),
    ]
    (row,) = tally(posts, LISTED)
    assert (row.put_people, row.call_people, row.selling_people, row.people) == (2, 1, 2, 3)
    assert row.sources == ["bluesky", "reddit:thetagang"]
    assert "alice" not in row.model_dump_json()  # names are never kept


def test_one_account_in_two_feeds_of_a_site_is_one_person() -> None:
    posts = [
        ForumPost(source=feed, platform="mastodon.social", author="x@mastodon.social", text=text)
        for feed, text in (("mastodon-a", "sold SOFI puts"), ("mastodon-b", "SOFI csp again"))
    ]
    (row,) = tally(posts, LISTED)
    assert (row.people, row.selling_people) == (1, 1)


def test_posts_with_no_known_author_count_as_one_person_per_source() -> None:
    posts = [_post("", f"sold PLTR {n}p") for n in range(20, 25)]
    (row,) = tally(posts, LISTED)
    assert row.selling_people == 1
