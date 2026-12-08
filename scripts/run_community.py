"""Entrypoint: python -m scripts.run_community [--no-telegram] [--no-claude] [--no-screen]
[--symbols A,B] | --paste

The weekly community ticker scan (src/community/): a market screen of large names, the pages the
operator saved (``--paste``, or ``./ibkr paste``) and what options sellers say they are selling,
checked by code, with Claude's view, as a report. A one-shot with no IBKR connection and no
clientId; it changes no config and no trading data. The launcher runs it weekly while
``community.enabled`` is true; by hand it runs whenever asked. See SETUP.md §24.
"""

from __future__ import annotations

import sys

from src.community.runner import main

if __name__ == "__main__":
    sys.exit(main())
