"""A page the operator copied while reading, turned into ticker symbols and nothing else.

The operator reads a forum themselves, copies the page and runs ``./ibkr paste``. The text is read
once, in memory: only the symbols it says are being sold (and by which kind of trade) and a hash of
the page, so the same page counts once, are kept (``store.add_paste``). Nothing is fetched.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
import sys
from collections.abc import Mapping

from src.community import extract
from src.community.schemas import ForumPost
from src.data.protocols import ListedSecurity

log = logging.getLogger(__name__)

_MAX_CHARS = 500_000  # far more than any page of comments


def _clipboard() -> str:
    try:
        done = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        log.warning("community: the clipboard could not be read: %s", exc)
        return ""
    return done.stdout if done.returncode == 0 else ""


def read_page() -> str:
    """What was piped in; with nothing piped, the clipboard (macOS)."""
    piped = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read(_MAX_CHARS)
    return (piped if piped.strip() else _clipboard())[:_MAX_CHARS]


def digest(page: str) -> str:
    """The same page, however it was spaced, gives the same digest."""
    return hashlib.sha256(" ".join(page.split()).encode()).hexdigest()


def named(
    page: str, listed: Mapping[str, ListedSecurity]
) -> tuple[dict[str, list[str]], list[str]]:
    """``({symbol: what is being sold}, symbols named with no sign of selling)``."""
    post = ForumPost(source="pasted", text=page, selling_only=False)
    found = extract.mentions(post, listed)
    selling = {symbol: sorted(kinds) for symbol, kinds in found if kinds}
    return selling, sorted(symbol for symbol, kinds in found if not kinds)
