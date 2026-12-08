"""Which tickers a post names, and whether it says they are being sold (puts, calls, the wheel).

Pure Python, no model and no network. A word is a ticker only when the exchange lists it, and:

* options jargon that is also a symbol (CSP, CC, DTE, IV, DD, ITM ...) counts only as ``$XYZ``;
* a word that is also ordinary English or finance shorthand (BE, NOW, AI, ALL, F, PT, ER ...), or
  any word in an all-capitals sentence, counts only as ``$XYZ`` or with a strike (``BE 25p``);
* lower-case words never count unless written ``$xyz``.

Selling is read from the words around the ticker in the same clause, then the sentence, then the
post's title. Counting is by distinct people, so one account cannot push a name, and the same long
text posted by many accounts counts once.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from src.community.schemas import ForumPost, TickerTally
from src.data.protocols import ListedSecurity

_MAX_SENTENCE = 2000
_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_PHRASES = re.compile(r"\b(?:S&P|P&L|P/L|M&A|R&D|Q&A)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_CLAUSE = re.compile(r"[,;|]|&|\band\b|\bbut\b|\bthen\b", re.I)

_CASHTAG = re.compile(r"(?<![A-Za-z0-9])\$([A-Za-z]{1,5})(?![A-Za-z0-9])(?!\.[A-Za-z])")
_BARE = re.compile(
    r"(?<![A-Za-z0-9$.'’])([A-Z]{1,5})(?![A-Za-z0-9])"
    r"(?!\.[A-Z])(?!['’](?![sS]\b)[A-Za-z])"
)
# a strike straight after the ticker, with an optional expiry between: "F 10p", "PLTR 12/18 $150 put"
_NOTATION = re.compile(
    r"\s*(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?\s+"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\s+)?"
    r"\$?\d+(?:\.\d+)?\s?(?:p|c|puts?|calls?)(?![A-Za-z0-9])",
    re.I,
)

# Options jargon and shouted shorthand that happens to be a listed symbol: "$XYZ" only.
_CASHTAG_ONLY = frozenset(
    "CSP CC CCS PCS CDS IC DTE DD IV IVR IVP ITM OTM ATM STO BTO STC BTC EOD YOLO CEO USA ETF EPS".split()
)
# Ordinary words and finance shorthand that are also symbols: "$XYZ" or a strike. Every single
# letter is treated the same way.
_WORDS = frozenset(
    """
    AI AM AN ARE AS AT BE BY DO GO HE HI IF IN IS IT ME MY NO NOW OF OK ON OR SO TO UP US WE AH OH
    ALL ANY BIG BOX BOY BUT BUY CAN CAR CUT DAY EAT EYE FLY FUN GET GOT HAD HAS HOT HOW JOB KEY LET
    LOL LOW MAN NEW NOT OFF OLD ONE OUT OWN PAY PUT RUN SAY SEA SEE SET SIX SUN TAX TEN TOP TWO WAR
    WAS WAY WHO WHY WIN WOW YES YOU AGO AIR
    ALSO BACK BEAR BEEN BEST BOTH BULL CALL CASH COME COST DOWN EACH EASY EDGE EDIT EVEN EVER FAST
    FEEL FIND FREE FULL FUND GAIN GIVE GOOD HAVE HEAR HELP HERE HIGH HOLD HOPE HUGE IDEA INTO JUST
    KEEP KIND KNOW LAND LAST LEAP LESS LIFE LIKE LINE LONG LOOK LOSE LOSS LOVE MADE MAKE MANY MIND
    MOON MORE MOST MOVE MUCH NEED NEXT NICE ONLY OPEN OVER PAID PART PLAN PLAY PLUS POST PUTS RARE
    RATE REAL RIDE RISK ROLL SAFE SAME SAVE SELL SHOW SOLD SOME SPOT SUCH SURE TAKE TALK TECH TELL
    TERM THAN THAT THEM THEN THEY THIS TIME TRUE TURN TYPE VERY WAIT WANT WEEK WELL WHAT WHEN WILL
    WITH WORK YEAR ZERO CHART DELTA GAMMA LEAPS MONEY PRICE SHARE SOLID STOCK THETA TRADE VEGA
    WHERE WORTH
    APR APY ATH ATL ATR CPI DC DM DOJ DYOR EMA ER ES EU EV FCF FDA FED FOMO FTC FYI GDP GEX GLTA
    GTC HV IDK IMHO IMO IP IRA IRS MA MACD NFA NQ OI OP PC PE PM PPI PS PSA PT RH ROC ROI RSI RV
    SEC SMA TA TBH TD TIL TLDR TOS TT TV UK VIX WSB WTF AMA ELI IBKR
    ABC XYZ ADX AUD AUM BP BPR BPS BTD CAD CAGR DCA DRIP EM EOM EOW EOY EUR FAQ FD GBP GL HKD HSA
    LP MM MTD NAV OPEX OTC PDT PNL POP QTD RIP ROR ROTH RR SGD SL TBD TP USD VWAP WTD YTD
    """.split()
)

_PUT_SOLD = re.compile(
    r"\bcsps?\b|\bcash[\s-]*(?:secured|covered)\s+puts?\b|\bshort\s+puts?\b", re.I
)
_CALL_SOLD = re.compile(r"\bccs?\b|\bcovered[\s-]+calls?\b|\bshort\s+calls?\b", re.I)
_WHEEL = re.compile(r"\bwheel(?:ing|ed|s)?\b", re.I)
_PUT_WORD = re.compile(r"\bputs?\b", re.I)
_CALL_WORD = re.compile(r"\bcalls?\b", re.I)
_PUT_STRIKE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?\s?p(?![A-Za-z0-9])", re.I)
_CALL_STRIKE = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?\s?c(?![A-Za-z0-9])", re.I)
_SELL_VERB = re.compile(
    r"\b(?:sold|sell|sells|selling|sto|wrote|write|writes|writing|written|opened|collect|collected"
    r"|collecting|premium|assigned)\b",
    re.I,
)
_BUY_VERB = re.compile(
    r"\b(?:bought|buy|buying|bto|long|loaded|loading|hedge|hedged|hedging)\b", re.I
)
_CLOSING = re.compile(
    r"\b(?:(?:bought|buy|buying)\s+(?:\w+\s+){0,2}?back|(?:buy|buying|bought)\s+to\s+close|btc)\b",
    re.I,
)
_BUY_REACH = 30  # characters before an option word in which "bought" makes it a purchase
# trade logs: a short "CSP" line heads the lines under it; these words end such a section
_BUY_HEADING = re.compile(
    r"^[\s#*•-]*(?:bought|buy|buys|scalp|scalps|shares|dividends?|leaps)\b", re.I
)
_HEADING_WORDS = 6  # a heading is no longer than this
_ITEM_WORDS = 4  # a list line under it is no longer than this, or carries a strike


@dataclass(frozen=True, slots=True)
class _Anchor:
    start: int
    end: int
    kind: str  # "put" | "call" | "wheel"
    selling: bool

    def distance(self, start: int, end: int) -> int:
        return max(self.start - end, start - self.end, 0)


def _anchors(sentence: str, *, selling_only: bool) -> list[_Anchor]:
    """Every option word in *sentence*, each marked selling or not."""
    out: list[_Anchor] = []
    closing = _CLOSING.search(sentence) is not None
    sells = _SELL_VERB.search(sentence) is not None
    for pattern, kind in ((_PUT_SOLD, "put"), (_CALL_SOLD, "call"), (_WHEEL, "wheel")):
        out += [_Anchor(m.start(), m.end(), kind, True) for m in pattern.finditer(sentence)]
    for pattern, kind, strike in (
        (_PUT_WORD, "put", False),
        (_CALL_WORD, "call", False),
        (_PUT_STRIKE, "put", True),
        (_CALL_STRIKE, "call", True),
    ):
        for m in pattern.finditer(sentence):
            before = sentence[max(0, m.start() - _BUY_REACH) : m.start()]
            bought = _BUY_VERB.search(before) is not None and not closing
            # "NVDA 150p" is shorthand for a sold put in an options-selling place only
            selling = not bought and (sells or (strike and not selling_only))
            out.append(_Anchor(m.start(), m.end(), kind, selling))
    return out


def _nearest(anchors: list[_Anchor], start: int, end: int) -> set[str]:
    best = min(a.distance(start, end) for a in anchors)
    return {a.kind for a in anchors if a.distance(start, end) == best and a.selling}


def _kinds(
    sentence: str, anchors: list[_Anchor], start: int, end: int, title_kinds: set[str]
) -> set[str]:
    left = 0
    right = len(sentence)
    for m in _CLAUSE.finditer(sentence):
        if m.end() <= start:
            left = m.end()
        elif m.start() >= end:
            right = m.start()
            break
    clause = [a for a in anchors if a.start >= left and a.end <= right]
    if clause:
        return _nearest(clause, start, end)
    if anchors:
        selling = {a.kind for a in anchors if a.selling}
        return selling if len(selling) == 1 else _nearest(anchors, start, end)
    return set(title_kinds) if len(title_kinds) == 1 else set()


def _shouting(sentence: str) -> bool:
    words = re.findall(r"[A-Za-z]+", sentence)
    letters = "".join(words)
    if len(words) < 5 or sum(c.isupper() for c in letters) < 0.7 * len(letters):
        return False
    return sum(w.isupper() and (w in _WORDS or len(w) == 1) for w in words) >= 2


def _symbols(sentence: str, listed: Mapping[str, ListedSecurity]) -> list[tuple[str, int, int]]:
    """``(symbol, start, end)`` of every listed ticker *sentence* names."""
    found: list[tuple[str, int, int]] = []
    for m in _CASHTAG.finditer(sentence):
        symbol = m.group(1).upper()
        if symbol in listed:
            found.append((symbol, m.start(), m.end()))
    shouted = _shouting(sentence)
    for m in _BARE.finditer(sentence):
        symbol = m.group(1)
        if symbol not in listed or symbol in _CASHTAG_ONLY:
            continue
        needs_strike = shouted or len(symbol) == 1 or symbol in _WORDS
        if needs_strike and not _NOTATION.match(sentence, m.end()):
            continue
        found.append((symbol, m.start(), m.end()))
    return found


def _sentences(text: str) -> list[str]:
    cleaned = _PHRASES.sub(" ", _URL.sub(" ", text))
    # the work per sentence grows with its square, so a page pasted as one line is cut up
    return [
        part[i : i + _MAX_SENTENCE]
        for part in _SENTENCE.split(cleaned)
        if part.strip()
        for i in range(0, len(part), _MAX_SENTENCE)
    ]


def mentions(
    post: ForumPost, listed: Mapping[str, ListedSecurity]
) -> list[tuple[str, frozenset[str]]]:
    """``(symbol, what is being sold)`` for every ticker *post* names, one entry per symbol. The
    set is empty for a mention with no selling context; such a mention is left out altogether for
    a ``selling_only`` source."""
    title = _sentences(post.title)
    title_kinds = {
        a.kind for s in title for a in _anchors(s, selling_only=post.selling_only) if a.selling
    }
    out: dict[str, set[str]] = {}
    heading: set[str] = set()
    for sentence in title + _sentences(post.text):
        anchors = _anchors(sentence, selling_only=post.selling_only)
        symbols = _symbols(sentence, listed)
        words = len(re.findall(r"[A-Za-z]+", sentence))
        selling = {a.kind for a in anchors if a.selling}
        if _BUY_HEADING.match(sentence):
            heading = set()
        elif selling and not symbols and words <= _HEADING_WORDS:
            heading = selling
        strikes = _PUT_STRIKE.search(sentence) or _CALL_STRIKE.search(sentence)
        item = bool(heading) and (words <= _ITEM_WORDS or strikes is not None)
        for symbol, start, end in symbols:
            kinds = _kinds(sentence, anchors, start, end, title_kinds)
            if item and not kinds and not _BUY_VERB.search(sentence):
                named = {a.kind for a in anchors}  # a "18p" under "CSP" is a sold put
                kinds = heading & named if named else set(heading)
            out.setdefault(symbol, set()).update(kinds)
    return [
        (symbol, frozenset(kinds))
        for symbol, kinds in out.items()
        if kinds or not post.selling_only
    ]


_COPY_LENGTH = 40  # a text longer than this, posted again word for word, is counted once


def tally(posts: Iterable[ForumPost], listed: Mapping[str, ListedSecurity]) -> list[TickerTally]:
    """One row per symbol, the most-sold first. Authors are counted here and then forgotten."""
    people: dict[str, dict[str, set[tuple[str, str]]]] = {}
    mention_count: dict[str, int] = {}
    sources: dict[str, set[str]] = {}
    seen: set[str] = set()
    for post in posts:
        text = " ".join(f"{post.title} {post.text}".lower().split())
        if len(text) > _COPY_LENGTH:
            if text in seen:
                continue
            seen.add(text)
        # one account is one person across every subreddit or feed of the same site
        platform = post.platform or post.source.split(":", 1)[0]
        # an unknown author is one person per source: it can never inflate a count
        who = (platform, post.author.lower()) if post.author else (post.source, "")
        for symbol, kinds in mentions(post, listed):
            sets = people.setdefault(
                symbol, {"put": set(), "call": set(), "wheel": set(), "any": set()}
            )
            sets["any"].add(who)
            for kind in kinds:
                sets[kind].add(who)
            mention_count[symbol] = mention_count.get(symbol, 0) + 1
            sources.setdefault(symbol, set()).add(post.source)
    rows = [
        TickerTally(
            symbol=symbol,
            put_people=len(s["put"]),
            call_people=len(s["call"]),
            wheel_people=len(s["wheel"]),
            selling_people=len(s["put"] | s["call"] | s["wheel"]),
            people=len(s["any"]),
            mentions=mention_count[symbol],
            sources=sorted(sources[symbol]),
        )
        for symbol, s in people.items()
    ]
    rows.sort(key=lambda r: (-r.selling_people, -r.put_people, -r.people, -r.mentions, r.symbol))
    return rows
