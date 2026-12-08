"""Nasdaq Trader's published symbol directory: every security listed on the US exchanges.

Two pipe-delimited text files, published for exactly this use, no key. Test issues and symbols with
a class or preferred suffix (``BRK.B``, ``ABC$A``) are left out: one ticker string has to work for
every consumer (the rule ``universe.yaml`` follows). Never raises; half a list is no list.
"""

from __future__ import annotations

import logging

import httpx

from src.data.protocols import ListedSecurity

log = logging.getLogger(__name__)

_BASE = "https://www.nasdaqtrader.com/dynamic/SymDir"
_FILES = (("nasdaqlisted.txt", "Symbol"), ("otherlisted.txt", "ACT Symbol"))
_HEADERS = {"User-Agent": "symbol-directory-client/1.0"}


def _parse(text: str, symbol_column: str) -> list[ListedSecurity]:
    lines = text.splitlines()
    if not lines:
        return []
    header = lines[0].split("|")
    column = {name: i for i, name in enumerate(header)}
    out = []
    for line in lines[1:]:
        parts = line.split("|")
        if len(parts) != len(header) or line.startswith("File Creation Time"):
            continue
        symbol = parts[column[symbol_column]].strip()
        if parts[column["Test Issue"]] == "Y" or not symbol.isalpha():
            continue
        out.append(
            ListedSecurity(
                symbol=symbol.upper(),
                name=parts[column["Security Name"]].strip(),
                is_etf=parts[column["ETF"]] == "Y",
            )
        )
    return out


class NasdaqTraderListedProvider:
    """``ListedSecuritiesProvider`` over the two published files."""

    def listed(self) -> list[ListedSecurity]:
        out: list[ListedSecurity] = []
        try:
            for name, symbol_column in _FILES:
                response = httpx.get(f"{_BASE}/{name}", headers=_HEADERS, timeout=30.0)
                response.raise_for_status()
                rows = _parse(response.text, symbol_column)
                if not rows:
                    return []
                out += rows
        except (httpx.HTTPError, KeyError) as exc:
            log.warning("symbol directory unavailable: %s", exc)
            return []
        return out
