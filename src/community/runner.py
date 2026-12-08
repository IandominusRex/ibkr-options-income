"""One weekly run: read the forums, count who is selling what, check each name, ask Claude, write
the report and post the short summary. ``scripts/run_community.py`` is the command; the launcher
runs it weekly while ``community.enabled`` is true."""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src.common.config import Config, get_config
from src.common.logging import setup_logging
from src.common.market_hours import is_rth
from src.community import analyst, book, extract, notify, report, sources, store, verdict
from src.community.metrics import Providers, build_facts
from src.community.schemas import ForumPost, ScanReport, SourceReport, TickerReport, TickerTally
from src.data.factory import (
    get_fundamentals_provider,
    get_listed_securities_provider,
    get_option_chain_provider,
    get_price_provider,
)
from src.data.protocols import ListedSecuritiesProvider, ListedSecurity

log = logging.getLogger("community")

_ET = ZoneInfo("America/New_York")
_BELOW_BAR_SHOWN = 40


def _providers() -> Providers:
    return Providers(get_price_provider(), get_fundamentals_provider(), get_option_chain_provider())


def _listed_provider() -> ListedSecuritiesProvider:
    return get_listed_securities_provider()


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _collect(cfg: Config, since: datetime) -> tuple[list[ForumPost], list[SourceReport]]:
    secrets = cfg.secrets
    with sources.make_client(cfg.community.user_agent) as client:
        return sources.collect(
            cfg.community,
            reddit_id=secrets.reddit_client_id,
            reddit_secret=secrets.reddit_client_secret,
            bluesky_handle=secrets.bluesky_handle,
            bluesky_password=secrets.bluesky_app_password,
            since=since,
            client=client,
        )


def _symbol_list(base: Path, notes: list[str]) -> dict[str, ListedSecurity]:
    listed = _listed_provider().listed()
    if listed:
        store.save_listed(base, listed)
    else:
        listed = store.load_listed(base)
        notes.append(
            "The exchange's symbol list could not be fetched; "
            + ("an earlier copy was used." if listed else "so no names were checked.")
        )
    return {s.symbol: s for s in listed}


def _choose(
    cfg: Config,
    rows: list[TickerTally],
    listed: dict[str, ListedSecurity],
    marks: dict[str, list[str]],
    typed: Sequence[str],
    notes: list[str],
) -> tuple[list[TickerTally], list[TickerTally], set[str]]:
    """``(names to check, names below the bar, names typed in)``."""
    c = cfg.community
    enough = [r for r in rows if r.selling_people >= c.min_people]
    new = [r for r in enough if r.symbol not in marks][: c.max_tickers]
    mine = [r for r in enough if r.symbol in marks][: c.max_universe_tickers]
    chosen = new + mine
    by_symbol = {r.symbol: r for r in rows}
    added: set[str] = set()
    unknown = []
    for raw in typed:
        symbol = raw.strip().upper()
        if not symbol:
            continue
        if symbol not in listed:
            unknown.append(symbol)
            continue
        added.add(symbol)
        if all(r.symbol != symbol for r in chosen):
            chosen.append(by_symbol.get(symbol) or TickerTally(symbol=symbol))
    if unknown:
        notes.append(f"Not on the exchange list, so not checked: {', '.join(unknown)}.")
    picked = {r.symbol for r in chosen}
    below = [r for r in rows if r.selling_people and r.symbol not in picked]
    return chosen, below[:_BELOW_BAR_SHOWN], added


def run(
    now: datetime,
    *,
    use_claude: bool = True,
    send: bool = True,
    out_dir: Path | None = None,
    symbols: Sequence[str] = (),
) -> Path:
    """Write the week's report and return its path."""
    cfg = get_config()
    c = cfg.community
    base = out_dir or store._resolve_dir()
    since = now - timedelta(days=c.lookback_days)
    today = now.astimezone(_ET).date()
    notes: list[str] = []

    posts, source_reports = _collect(cfg, since)
    if not any(s.name.startswith("r/") and s.status != "failed" for s in source_reports):
        notes.append(
            "Reddit, where most of this talk happens, was not read, so the picture is thin."
        )
    listed = _symbol_list(base, notes)
    rows = extract.tally(posts, listed)
    marks = book.universe_marks(cfg.universe)
    chosen, below, added = _choose(cfg, rows, listed, marks, symbols, notes)

    market_open = is_rth(now)
    nlv = book.net_liquidation() if chosen else None
    if chosen and not market_open:
        notes.append("The US market was closed, so option prices were mostly unavailable.")
    if chosen and nlv is None:
        notes.append("Account size unknown (no portfolio snapshot), so size checks did not run.")
    if listed and not any(row.selling_people >= c.min_people for row in rows):
        notes.append(
            f"No forum name had {c.min_people} or more people saying they sold it this week."
        )

    rules = verdict.rules_from(cfg)
    reserved = {s.upper() for s in cfg.spreads.book_underlyings}
    leveraged = {str(s).upper() for s in cfg.universe.get("leveraged_etfs") or []}
    earlier = store.previous(base, today)
    seen_before = (
        {t.facts.symbol for t in earlier.tickers} | {t.symbol for t in earlier.below_bar}
        if earlier
        else None
    )
    providers = _providers()
    tickers: list[TickerReport] = []
    for row in chosen:
        symbol = row.symbol
        facts = build_facts(
            listed[symbol],
            providers=providers,
            risk=cfg.risk,
            leveraged_etfs=leveraged,
            nlv=nlv,
            today=today,
            market_open=market_open,
        )
        tickers.append(
            TickerReport(
                tally=row,
                facts=facts,
                baseline=verdict.baseline(facts, rules, reserved=symbol in reserved),
                universe_lists=marks.get(symbol, []),
                suggested_lists=verdict.suggest_lists(facts, reserved=symbol in reserved),
                suggested_sector=verdict.suggest_sector(facts),
                new_this_week=seen_before is not None and symbol not in seen_before,
                added_by_you=symbol in added,
                reserved=symbol in reserved,
            )
        )
        _pause(c.request_pause_seconds)

    if use_claude:
        try:
            views, claude_status = analyst.ask(tickers, rules)
        except Exception:  # noqa: BLE001 - the report is written with or without Claude
            log.warning("community: asking Claude failed", exc_info=True)
            views, claude_status = {}, "no view this week: asking it failed"
        for ticker in tickers:
            ticker.claude = views.get(ticker.facts.symbol)
    else:
        claude_status = "not asked (turned off for this run)"

    result = ScanReport(
        day=today,
        generated_at=now,
        since=since,
        sources=source_reports,
        tickers=tickers,
        below_bar=below,
        claude_status=claude_status,
        account_known=nlv is not None,
        market_open=market_open,
        notes=notes,
    )
    path = store.save(base, result, report.render_markdown(result))
    log.info("community: report written to %s (%d names checked)", path, len(tickers))
    if send and c.telegram:
        notify.send(report.telegram_summary(result, str(path)))
    return path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Weekly report on what options sellers are talking about (changes nothing)"
    )
    parser.add_argument("--no-telegram", action="store_true", help="write the report only")
    parser.add_argument("--no-claude", action="store_true", help="skip Claude's view")
    parser.add_argument("--output-dir", type=Path, help="write somewhere other than output_dir")
    parser.add_argument(
        "--symbols", default="", help="comma-separated tickers to check as well, e.g. HIMS,PLTR"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    setup_logging()
    try:
        run(
            datetime.now(UTC),
            use_claude=not args.no_claude,
            send=not args.no_telegram,
            out_dir=args.output_dir.resolve() if args.output_dir else None,
            symbols=[s for s in args.symbols.split(",") if s.strip()],
        )
    except Exception:
        log.exception("community: the run failed")
        return 1
    return 0
