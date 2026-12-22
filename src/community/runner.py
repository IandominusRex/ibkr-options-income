"""One weekly run: screen the market for names, read the forums and the pages the operator saved,
check each name, ask Claude, write the report and post the short summary. With ``--paste`` it only
saves the names on a copied page. ``scripts/run_community.py`` is the command; the launcher runs it
weekly while ``community.enabled`` is true."""

from __future__ import annotations

import argparse
import functools
import logging
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from src.common.config import Config, archived_tickers, get_config
from src.common.logging import setup_logging
from src.common.market_hours import minutes_since_open
from src.community import (
    analyst,
    book,
    extract,
    notify,
    paste,
    report,
    rubric,
    screen,
    sources,
    store,
    verdict,
)
from src.community.metrics import Providers, build_facts, with_timeout
from src.community.schemas import (
    ForumPost,
    RubricLine,
    ScanReport,
    ScreenSummary,
    SourceReport,
    TickerReport,
    TickerTally,
    UniverseRow,
    Verdict,
)
from src.data.factory import (
    get_daily_bars_provider,
    get_fundamentals_provider,
    get_listed_securities_provider,
    get_option_chain_provider,
    get_price_provider,
)
from src.data.protocols import (
    DailyBarsProvider,
    ListedSecuritiesProvider,
    ListedSecurity,
    PriceProvider,
)

log = logging.getLogger("community")

_ET = ZoneInfo("America/New_York")
_BELOW_BAR_SHOWN = 40
_CHUNK = 100  # symbols in one batched price download
_HISTORY = "1y"
_MIN_COVERAGE = 0.5  # of the pool must have prices, or the screen does not run
_MAX_ASKED = 60  # names in Claude's one call
_SETTLE_MINUTES = 30  # after the open, before option quotes are worth reading


def _providers() -> Providers:
    return Providers(get_price_provider(), get_fundamentals_provider(), get_option_chain_provider())


def _listed_provider() -> ListedSecuritiesProvider:
    return get_listed_securities_provider()


def _bars_provider() -> DailyBarsProvider:
    return get_daily_bars_provider()


def _pause(seconds: float) -> None:
    time.sleep(seconds)


class _Downloaded:
    """The price source for the option checks: the screen's downloaded bars where it has them."""

    def __init__(self, bars: dict[str, pd.DataFrame], source: PriceProvider) -> None:
        self._bars = bars
        self._source = source

    def get_ohlcv(self, symbol: str, lookback_days: int = 365) -> pd.DataFrame:
        frame = self._bars.get(symbol)
        if frame is None:
            return self._source.get_ohlcv(symbol, lookback_days=lookback_days)
        return frame

    def get_last_price(self, symbol: str) -> float | None:
        return self._source.get_last_price(symbol)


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


def _symbol_list(
    base: Path, notes: list[str], timeout_seconds: float = 30.0
) -> dict[str, ListedSecurity]:
    listed = (
        with_timeout(_listed_provider().listed, timeout_seconds * 2, what="the symbol list") or []
    )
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
    skip: frozenset[str] = frozenset(),
) -> tuple[list[TickerTally], list[TickerTally], set[str]]:
    """``(names to check, names below the bar, names typed in)``. *skip* (the archive's names) is
    never taken from the forums; a name you type in yourself is still checked."""
    c = cfg.community
    left_out = sorted({r.symbol for r in rows if r.symbol in skip})
    if left_out:
        notes.append(
            f"{len(left_out)} archived name(s) named in the forums were left out: "
            f"{', '.join(left_out)}."
        )
    rows = [r for r in rows if r.symbol not in skip]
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


def _screen(
    cfg: Config,
    base: Path,
    today: date,
    *,
    listed: dict[str, ListedSecurity],
    taken: set[str],
    rules: verdict.Rules,
    nlv: float | None,
    notes: list[str],
) -> tuple[list[str], ScreenSummary | None, dict[str, pd.DataFrame]]:
    """``(names to check, what was done, their daily bars)``. *taken* are the names already
    yours, reserved or leveraged."""
    names = screen.pool(cfg.community.screen, primary=cfg.value.universe.share_class_primary)
    pool = [s for s in names if s in listed and s not in taken]
    provider = _bars_provider()
    bars: dict[str, pd.DataFrame] = {}
    for start in range(0, len(pool), _CHUNK):
        if start:
            _pause(cfg.community.request_pause_seconds)
        chunk = pool[start : start + _CHUNK]
        got = with_timeout(
            functools.partial(provider.daily_bars, chunk, _HISTORY),
            cfg.community.request_timeout_seconds * 4,
            what="the price download",
        )
        for symbol, frame in (got or {}).items():
            bars[symbol] = frame[frame.index.date < today]  # settled days only
    if not pool or len(bars) < len(pool) * _MIN_COVERAGE:
        notes.append(
            "The market screen did not run: prices could not be downloaded "
            f"({len(bars)} of {len(pool)} names)."
        )
        return [], None, {}
    window = int((cfg.risk.get("iv") or {}).get("realized_vol_window", 20))
    passed, dropped = screen.prefilter(bars, pool, rules, window=window, nlv=nlv)
    last_checked, keep = store.screen_history(base, today)
    picked = screen.pick(
        passed, last_checked=last_checked, keep=keep, limit=cfg.community.screen.max_checks
    )
    done = ScreenSummary(pool=len(pool), passed=len(passed), checked=len(picked), dropped=dropped)
    return picked, done, bars


def _les_names(cfg: Config) -> set[str]:
    """The leveraged ETFs the leveraged-entry rule governs (they pass the rubric's leverage row)."""
    governing = ((cfg.risk.get("regime") or {}).get("leveraged_entry") or {}).get("governing") or {}
    return {str(s).upper() for s in governing}


def _review_universe(
    cfg: Config,
    marks: dict[str, list[str]],
    checked: dict[str, TickerReport],
    *,
    listed: dict[str, ListedSecurity],
    providers: Providers,
    leveraged: set[str],
    today: date,
) -> list[UniverseRow]:
    """The rubric's verdict on every ``would_own`` and ``watchlist`` name (W-14, R-21). A name this
    run already checked reuses its facts; the rest are read without their option chains."""
    c = cfg.community
    members = sorted(s for s, lists in marks.items() if {"would_own", "watchlist"} & set(lists))
    if not members:
        return []
    tradable = book.wheel_tradability(members)
    active = book.gate_activity(members, c.rubric.activity_sessions)
    les = _les_names(cfg)
    keeps = set(c.rubric.operator_keeps)
    rows: list[UniverseRow] = []
    for position, symbol in enumerate(members, start=1):
        done = checked.get(symbol)
        if done is not None:
            facts = done.facts
        else:
            log.info("community: rubric facts for %s (%d of %d)", symbol, position, len(members))
            security = listed.get(symbol) or ListedSecurity(
                symbol=symbol, name=symbol, is_etf="indexes" in marks[symbol]
            )
            facts = build_facts(
                security,
                providers=providers,
                risk=cfg.risk,
                leveraged_etfs=leveraged,
                nlv=None,
                today=today,
                market_open=False,
                timeout_seconds=c.request_timeout_seconds,
                move_day_pct=c.rubric.move_day_pct,
                with_options=False,
            )
            _pause(c.request_pause_seconds)
        found, results = rubric.member_verdict(
            facts,
            tradable=tradable.get(symbol, (None, 0)),
            active=active.get(symbol),
            les_names=les,
            cfg=c.rubric,
        )
        rows.append(
            UniverseRow(
                symbol=symbol,
                name=facts.name,
                lists=marks[symbol],
                verdict=found,
                rows=[RubricLine(name=r.name, level=r.level, text=r.text) for r in results],
                kept_by_operator=symbol in keeps,
                line=rubric.line(found, results),
            )
        )
    return rows


def _to_ask(tickers: list[TickerReport]) -> list[TickerReport]:
    """Claude's names: everything someone named, then the screen's that could still be added."""
    named = [
        t
        for t in tickers
        if not t.from_screen or t.tally.selling_people or t.pasted_pages or t.added_by_you
    ]
    open_ones = [t for t in tickers if t not in named]
    for level in (Verdict.ADD, Verdict.WATCH):
        named += [t for t in open_ones if t.baseline.verdict is level]
    return named[:_MAX_ASKED]


def run(
    now: datetime,
    *,
    use_claude: bool = True,
    send: bool = True,
    use_screen: bool = True,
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

    archived = archived_tickers()
    posts, source_reports = _collect(cfg, since)
    log.info("community: sources read (%d posts from %d sources)", len(posts), len(source_reports))
    if not any(s.name.startswith("r/") and s.status != "failed" for s in source_reports):
        notes.append(
            "Reddit was not read (it needs an app Reddit already approved). "
            "Save pages you read with ./ibkr paste to include them."
        )
    listed = _symbol_list(base, notes, c.request_timeout_seconds)
    log.info("community: symbol list loaded (%d symbols)", len(listed))
    rows = extract.tally(posts, listed)
    marks = book.universe_marks(cfg.universe)
    chosen, below, added = _choose(cfg, rows, listed, marks, symbols, notes, archived)
    if listed and not any(row.selling_people >= c.min_people for row in rows):
        notes.append(
            f"No forum name had {c.min_people} or more people saying they sold it this week."
        )

    saved = {
        symbol: found
        for symbol, found in store.pasted_since(
            base, today - timedelta(days=c.lookback_days)
        ).items()
        if symbol in listed
    }
    left_out_pasted = sorted(set(saved) & archived)
    if left_out_pasted:
        notes.append(
            f"{len(left_out_pasted)} archived name(s) from pages you saved were left out: "
            f"{', '.join(left_out_pasted)}."
        )
    saved = {s: found for s, found in saved.items() if s not in archived}
    saved_names = sorted(saved, key=lambda s: (-saved[s][0], s))[: c.max_pasted]

    rules = verdict.rules_from(cfg)
    reserved = {s.upper() for s in cfg.spreads.book_underlyings}
    leveraged = {str(s).upper() for s in cfg.universe.get("leveraged_etfs") or []}
    open_for = minutes_since_open(now)
    market_open = open_for is not None and open_for >= _SETTLE_MINUTES
    screening = use_screen and c.screen.enabled and bool(listed)
    nlv = book.net_liquidation() if chosen or saved_names or screening else None

    screened: list[str] = []
    summary: ScreenSummary | None = None
    bars: dict[str, pd.DataFrame] = {}
    if screening and market_open:
        screened, summary, bars = _screen(
            cfg,
            base,
            today,
            listed=listed,
            taken=set(marks) | reserved | leveraged | archived,
            rules=rules,
            nlv=nlv,
            notes=notes,
        )
    elif screening:
        notes.append(
            "The market screen did not run: it needs live option prices, and the US market was "
            "closed or had only just opened."
        )

    if summary is not None:
        log.info(
            "community: screen done (%d in the pool, %d passed, %d checked)",
            summary.pool,
            summary.passed,
            summary.checked,
        )
    else:
        log.info("community: screen did not run")
    by_symbol = {r.symbol: r for r in rows}
    have = {r.symbol for r in chosen}
    screen_only = set(screened) - have - set(saved_names)
    for symbol in [*saved_names, *screened]:
        if symbol not in have:
            chosen.append(by_symbol.get(symbol) or TickerTally(symbol=symbol))
            have.add(symbol)
    below = [r for r in below if r.symbol not in have]

    if chosen and not market_open:
        notes.append(
            "The US market was closed or had only just opened, so option prices were not read."
        )
    if chosen and nlv is None:
        notes.append("Account size unknown (no portfolio snapshot), so size checks did not run.")

    earlier = store.previous(base, today)
    seen_before = (
        {t.facts.symbol for t in earlier.tickers} | {t.symbol for t in earlier.below_bar}
        if earlier
        else None
    )
    providers = _providers()
    if bars:
        providers = Providers(
            _Downloaded(bars, providers.prices), providers.fundamentals, providers.chains
        )
    les_names = _les_names(cfg)
    tickers: list[TickerReport] = []
    for position, row in enumerate(chosen, start=1):
        symbol = row.symbol
        log.info("community: facts for %s (%d of %d)", symbol, position, len(chosen))
        facts = build_facts(
            listed[symbol],
            providers=providers,
            risk=cfg.risk,
            leveraged_etfs=leveraged,
            nlv=nlv,
            today=today,
            market_open=market_open,
            timeout_seconds=c.request_timeout_seconds,
            move_day_pct=c.rubric.move_day_pct,
        )
        if symbol in screened and facts.has_options is False:
            # Yahoo answers some errors with an empty list; every name on these lists has options
            facts.has_options = None
            facts.notes.append("the option list came back empty, taken as a failed read")
        pages, kinds = saved.get(symbol, (0, []))
        tickers.append(
            TickerReport(
                tally=row,
                facts=facts,
                baseline=verdict.baseline(
                    facts,
                    rules,
                    reserved=symbol in reserved,
                    rubric=c.rubric,
                    les_names=les_names,
                ),
                universe_lists=marks.get(symbol, []),
                suggested_lists=verdict.suggest_lists(facts, reserved=symbol in reserved),
                suggested_sector=verdict.suggest_sector(facts),
                new_this_week=seen_before is not None
                and symbol not in seen_before
                and symbol not in screen_only,
                added_by_you=symbol in added,
                reserved=symbol in reserved,
                from_screen=symbol in screened,
                pasted_pages=pages,
                pasted_kinds=kinds,
            )
        )
        _pause(c.request_pause_seconds)

    if summary is not None:
        summary.unread = sum(
            1
            for t in tickers
            if t.from_screen
            and (
                t.facts.has_options is None or (t.facts.has_options and t.facts.spread_pct is None)
            )
        )
        if summary.unread:
            notes.append(
                f"Options could not be read for {summary.unread} screened names; they get another "
                "turn next run."
            )

    reviewed: list[UniverseRow] = []
    if c.universe_review:
        reviewed = _review_universe(
            cfg,
            marks,
            {t.facts.symbol: t for t in tickers},
            listed=listed,
            providers=providers,
            leveraged=leveraged,
            today=today,
        )
        log.info("community: universe review done (%d names)", len(reviewed))

    if use_claude:
        log.info("community: asking Claude about %d names", len(_to_ask(tickers)))
        try:
            views, claude_status = analyst.ask(_to_ask(tickers), rules)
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
        screen=summary,
        universe=reviewed,
    )
    result = report.assign_groups(result)
    path = store.save(base, result, report.render_markdown(result))
    log.info("community: saved the report to %s (%d names checked)", path, len(tickers))
    if send and c.telegram:
        notify.send(report.telegram_summary(result, str(path)))
    return path


def paste_in(now: datetime, out_dir: Path | None = None) -> int:
    """Save the names on a copied page, and say what was kept. Runs no scan."""
    base = out_dir or store._resolve_dir()
    page = paste.read_page()
    if not page.strip():
        print("Nothing to read: copy a page first (select all, then copy) and run this again.")
        return 1
    listed = _symbol_list(base, [])
    if not listed:
        print("The exchange's symbol list could not be fetched, so nothing was saved. Try later.")
        return 1
    selling, others = paste.named(page, listed)
    also = f" Named with no sign of selling: {', '.join(others[:20])}." if others else ""
    if not selling:
        print("No name being sold was found on that page, so nothing was saved." + also)
        return 1
    day = now.astimezone(_ET).date()
    kept = ", ".join(f"{s} ({'/'.join(kinds)})" for s, kinds in sorted(selling.items()))
    if store.add_paste(base, day, paste.digest(page), selling):
        print(f"Saved: {kept}.{also}")
    else:
        print(f"That page was already saved: {kept}.")
    if get_config().community.enabled:
        print("They are checked at the next weekly run.")
    else:
        print(
            "The weekly run is off (community.enabled), so check them by hand while the US market "
            "is open: .venv/bin/python -m scripts.run_community"
        )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Weekly report of names worth considering for the wheel (changes nothing)"
    )
    parser.add_argument(
        "--paste",
        action="store_true",
        help="save the names on a page you copied (piped text, else the clipboard) and stop",
    )
    parser.add_argument("--no-screen", action="store_true", help="leave the market screen out")
    parser.add_argument("--no-telegram", action="store_true", help="write the report only")
    parser.add_argument("--no-claude", action="store_true", help="skip Claude's view")
    parser.add_argument("--output-dir", type=Path, help="write somewhere other than output_dir")
    parser.add_argument(
        "--symbols", default="", help="comma-separated tickers to check as well, e.g. HIMS,PLTR"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    setup_logging("community")
    out_dir = args.output_dir.resolve() if args.output_dir else None
    try:
        if args.paste:
            return paste_in(datetime.now(UTC), out_dir)
        run(
            datetime.now(UTC),
            use_claude=not args.no_claude,
            send=not args.no_telegram,
            use_screen=not args.no_screen,
            out_dir=out_dir,
            symbols=[s for s in args.symbols.split(",") if s.strip()],
        )
    except Exception:
        log.exception("community: the run failed")
        return 1
    return 0
