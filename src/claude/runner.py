"""Shell out to `claude -p` and return structured ClaudeReview objects.

If the CLI is unavailable, times out, or returns unparseable output, returns []
so the orchestrator can fall back to the deterministic Rules-Engine-approved list.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from src.claude import cli, fact_context, ollama_runner
from src.claude.cli import is_usage_limit, log_usage, should_fall_back
from src.claude.dossier_context import load_dossier_block
from src.claude.fact_context import FactContext
from src.claude.parser import parse_claude_output, parse_journal_output, parse_roll_output
from src.claude.picture_context import load_picture_block
from src.claude.plan_context import PlanBlock
from src.claude.prompts.eod import build_eod_prompt
from src.claude.prompts.roll import build_roll_prompt
from src.claude.prompts.strategist import build_prompt
from src.claude.value_context import load_value_block
from src.common.config import get_config
from src.common.grounding import FACT_ID, extract_numbers, ground_text
from src.common.schemas import (
    AccountSnapshot,
    ClaudeReview,
    EODSummary,
    FundamentalStats,
    IVStats,
    MarketConditions,
    OptionQuote,
    PositionSnapshot,
    RollAlert,
    RollReview,
    TechnicalStats,
    TradeCandidate,
)

# {symbol: (IVStats, TechnicalStats, FundamentalStats)} — raw analytics passed through to the
# prompt builder so each candidate is annotated with its underlying's signals (enrichment only).
AnalyticsMap = dict[str, tuple[IVStats, TechnicalStats, FundamentalStats]]

log = logging.getLogger(__name__)


def _build_cmd(cfg: object, *, model: str | None = None) -> list[str]:
    """Assemble the hardened `claude` headless command (N3).

    Beyond `--output-format`, this constrains the unattended subprocess so a prompt-injection
    or runaway can't drive tools or the filesystem: a single agentic turn, an explicit tool
    denylist, an optional pinned model, and an optional effort level. All are config-tunable
    (see ClaudeCfg); a falsy value omits the corresponding flag. The flags don't change the JSON envelope, so the
    parser path is unaffected.

    ``claude.slim_context`` (2026-10-15) additionally strips the interactive session's ambient
    context (``cli.build_cmd``); the caller then runs it from ``claude.workdir``
    (``_headless_cwd``). *model* overrides ``cfg.model`` for one call kind (``ClaudeCfg.model_for``).
    """
    chosen = model or cfg.model  # type: ignore[attr-defined]
    if getattr(cfg, "slim_context", False):
        return cli.build_cmd(
            cfg.cli_command,  # type: ignore[attr-defined]
            model=chosen,
            effort=getattr(cfg, "effort", ""),
            disallowed_tools=cfg.disallowed_tools,  # type: ignore[attr-defined]
            max_turns=cfg.max_turns,  # type: ignore[attr-defined]
            output_format=cfg.output_format,  # type: ignore[attr-defined]
            slim=True,
        )
    cmd = [cfg.cli_command, "--output-format", cfg.output_format]  # type: ignore[attr-defined]
    if cfg.max_turns:  # type: ignore[attr-defined]
        cmd += ["--max-turns", str(cfg.max_turns)]  # type: ignore[attr-defined]
    if chosen:
        cmd += ["--model", chosen]
    if getattr(cfg, "effort", ""):
        cmd += ["--effort", cfg.effort]  # type: ignore[attr-defined]
    if cfg.disallowed_tools:  # type: ignore[attr-defined]
        cmd += ["--disallowedTools", cfg.disallowed_tools]  # type: ignore[attr-defined]
    return cmd


def _headless_cwd(cfg: object) -> Path | None:
    """The directory a slim call runs from (``claude.workdir``, created on demand), else None.

    claude walks up from its cwd looking for CLAUDE.md, so this must be outside the repo
    (``ClaudeCfg`` validates that). A directory that cannot be created is logged and the call
    runs from the inherited cwd - heavier, never broken.
    """
    if not getattr(cfg, "slim_context", False):
        return None
    workdir = getattr(cfg, "workdir", "")
    if not workdir:
        return None
    path = Path(workdir).expanduser()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        log.warning("claude: cannot create workdir %s - running from the inherited cwd", path)
        return None
    return path


def _run_cli_outcome[T](
    prompt: str,
    prefix: str,
    parse_fn: Callable[[str], T | None],
    *,
    cmd: list[str] | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> tuple[T | None, str | None]:
    """Shared subprocess retry loop for every CLI-backed enrichment call: roll, EOD
    journal, news, and (M7) the summary layer's ``claude_cli`` backend.

    Retries up to ``max_retries`` on TimeoutExpired or empty/unparseable output;
    returns immediately on FileNotFoundError. Calls _log_cost on success.

    Returns ``(parsed, error)``; ``error`` is ``None`` on success, else one of ``cli_missing``,
    ``timeout``, ``usage_limit`` (the plan's limit was reached), ``cli_error`` (any other non-zero
    exit: auth expiry) or ``bad_envelope`` (exit 0, unparseable). A timeout in ANY attempt makes the error ``timeout`` (the budget is
    spent). ``cli.should_fall_back`` turns the error into the Ollama-fallback decision.

    ``cmd``/``timeout_seconds``/``max_retries`` default to the ``claude.*`` config
    (roll and the EOD journal, unchanged from before this was parameterised). A caller
    with its own timeout/retry budget — the summary layer uses
    ``research.summary.timeout_seconds`` rather than ``claude.timeout_seconds`` — passes
    its own values so it need not duplicate this subprocess loop.
    """
    cfg = get_config().claude
    cmd = cmd if cmd is not None else _build_cmd(cfg)
    timeout = timeout_seconds if timeout_seconds is not None else cfg.timeout_seconds
    retries = max_retries if max_retries is not None else cfg.max_retries
    error = "cli_error"
    timed_out = False
    cwd = _headless_cwd(cfg)
    for attempt in range(retries + 1):
        try:
            result = subprocess.run(
                cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd
            )
        except subprocess.TimeoutExpired:
            log.warning("%s: timed out (attempt %d)", prefix, attempt + 1)
            timed_out = True
            continue
        except FileNotFoundError:
            log.warning("claude: CLI not found — skipping %s", prefix)
            return None, "cli_missing"
        if result.returncode != 0 and not result.stdout:
            log.warning("%s: rc=%d, no stdout (attempt %d)", prefix, result.returncode, attempt + 1)
            error = "cli_error"
            continue
        if is_usage_limit(result.stdout):
            log.warning("%s: usage limit reached — not retrying", prefix)
            return None, ("timeout" if timed_out else "usage_limit")
        parsed = parse_fn(result.stdout)
        if parsed is not None:
            _log_cost(result.stdout, prefix)
            return parsed, None
        log.warning("%s: unparseable output (attempt %d)", prefix, attempt + 1)
        error = "cli_error" if result.returncode != 0 else "bad_envelope"
    log.error("%s: all %d attempt(s) failed", prefix, retries + 1)
    return None, ("timeout" if timed_out else error)


def note_researched(symbols: list[str]) -> None:
    """Tell the news process these names, and the market, were just researched.

    A review is research on the name: its dossier (and the market picture) are rebuilt ahead of
    their schedule (``src/news/touches.py``), so what Claude learned here is not left out of what
    it knows next time. One insert per name; never raises, never blocks a review.
    """
    try:
        import src.news.briefs as briefs

        for symbol in sorted({s for s in symbols if s}):
            briefs.note_researched(symbol, "review")
        briefs.note_researched(None, "review")
    except Exception:
        log.debug("could not note %s as researched", symbols, exc_info=True)


@dataclass(frozen=True)
class ReviewCall:
    """One candidate-review call and what came of it (Mastermind B1 Task 16): the reviews (after
    grounding), the cause when none came back (R-F6), the backend that served them, the R-E5 stamp
    (``model``, ``effort``, ``prompt_version``, ``prompt_hash``, the fact layer's ``context_version``
    inside ``ctx``), the fact snapshot the prompt showed (``ctx``) and what grounding removed.
    ``plan_shown`` (Mastermind B2, R-D1) is True when this call's reviewer was shown today's plan,
    False when it was not although a plan existed (a held-out scan, or the local reviewer, which is
    shown none) and None when there was no plan; ``plan_brief_id`` is that plan's newest brief."""

    reviews: list[ClaudeReview]
    error: str | None
    backend: str | None
    model: str
    effort: str
    prompt_version: str
    prompt_hash: str
    ctx: FactContext
    ungrounded: int
    invalid_ids: int
    n_requested: int = 0
    plan_shown: bool | None = None
    plan_brief_id: int | None = None


@dataclass(frozen=True)
class RollCall:
    """One roll-review call and what came of it; the fields of ``ReviewCall`` with one review."""

    review: RollReview | None
    error: str | None
    backend: str | None
    model: str
    effort: str
    prompt_version: str
    prompt_hash: str
    ctx: FactContext
    ungrounded: int
    invalid_ids: int


_REVIEW_GROUNDED = (
    "why_attractive",
    "risks",
    "tradeoffs",
    "assignment_considerations",
    "rolling_considerations",
    "summary",
    "size_reason",
)
_ROLL_GROUNDED = ("rationale", "risks")


def _empty_ctx() -> FactContext:
    return FactContext("", {}, 0, fact_context.context_version())


def _stamp_fields(cfg: object, kind: str, backend: str | None) -> tuple[str, str, str, str]:
    """``(model, effort, prompt_version, prompt_hash)`` for a call of *kind* served by *backend*
    (R-E5): the local model as ``ollama:<model>``, else the model pinned for the call kind
    (``cli-default`` when none is)."""
    if backend == "ollama":
        model = f"ollama:{getattr(cfg, 'ollama_model', '')}"
    else:
        model = getattr(cfg, "model_for", lambda _k: "")(kind) or "cli-default"
    effort = getattr(cfg, "effort", "") or "default"
    if kind == "review":
        from src.claude.prompts.strategist import PROMPT_VERSION
    else:
        from src.claude.prompts.roll import PROMPT_VERSION
    return str(model)[:64], str(effort), PROMPT_VERSION, fact_context.prompt_hash(kind)


def _prompt_refs(prompt: str) -> list[float]:
    """Every number the prompt shows (R-D3: the references a grounded sentence may use)."""
    return sorted({v for v, _d, _m in extract_numbers(prompt)})


def _id_is_shown(fid: str, prompt: str, ctx: FactContext) -> bool:
    """A fact-layer id (``BK3``) is shown only when ``ctx`` shows it (a stale block shows none);
    any other id (``F3``, ``N2``, ``META:F3``) is shown when it appears in the prompt text."""
    if FACT_ID.fullmatch(fid):
        return fid in ctx.facts
    return re.search(rf"(?<![\w:]){re.escape(fid)}(?!\w)", prompt) is not None


def _ground_fields(
    obj: object, fields: tuple[str, ...], evidence: list[str], prompt: str, ctx: FactContext
) -> tuple[dict[str, object], int, int]:
    """Grounded values for *fields* of *obj* (R-D3), the number of sentences removed and the
    number of cited ids the call did not show; ``update["evidence"]`` holds the valid ids."""
    refs = _prompt_refs(prompt)
    update: dict[str, object] = {}
    dropped = 0
    for name in fields:
        text = getattr(obj, name, "") or ""
        if not text:
            continue
        g = ground_text(text, [], ctx.facts, extra_refs=refs)
        if g.dropped:
            update[name] = g.text
            dropped += g.dropped
    cited = list(dict.fromkeys(evidence))
    valid = [i for i in cited if _id_is_shown(i, prompt, ctx)]
    update["evidence"] = valid
    return update, dropped, len(cited) - len(valid)


def _ground_reviews(
    reviews: list[ClaudeReview], prompt: str, ctx: FactContext
) -> tuple[list[ClaudeReview], int, int]:
    out: list[ClaudeReview] = []
    dropped = invalid = 0
    for r in reviews:
        if not isinstance(r, ClaudeReview):
            out.append(r)
            continue
        update, d, i = _ground_fields(r, _REVIEW_GROUNDED, r.evidence, prompt, ctx)
        out.append(r.model_copy(update=update))
        dropped += d
        invalid += i
    return out, dropped, invalid


def _ground_roll(review: RollReview, prompt: str, ctx: FactContext) -> tuple[RollReview, int, int]:
    update, dropped, invalid = _ground_fields(review, _ROLL_GROUNDED, review.evidence, prompt, ctx)
    return review.model_copy(update=update), dropped, invalid


def review_candidates_call(
    candidates: list[TradeCandidate],
    account: AccountSnapshot,
    market_conditions: MarketConditions | None = None,
    spot_prices: dict[str, float] | None = None,
    sector_context: str | None = None,
    single_ticker: bool = False,
    analytics: AnalyticsMap | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    plan_block: PlanBlock | None = None,
) -> ReviewCall:
    """Review candidates via the configured `claude.backend` and report the whole call.

    "cli" (default): `claude -p` only. "ollama": local model only. "cli_then_ollama": try
    `claude -p`, fall back to the local model when it fails for any reason except a timeout
    (a usage limit, a missing CLI, an error envelope, unparseable output). The reviews are [] on
    any failure and the ``error`` says why; on a fallback the error is the CLI's and the
    ``backend`` is ``ollama``.

    sector_context / single_ticker: forwarded to the prompt builder so a `/scan TICKER` deep-dive
    gets the sector backdrop and the extra plain-English ``summary`` (see strategist.build_prompt).
    analytics: per-symbol raw signals annotated onto each candidate in the prompt (enrichment).
    picture_block / dossier_block: the shared market picture and the reviewed names' dossier
    notes, pre-rendered by the scan (``picture_context`` / ``dossier_context``); prompt text only.
    The fact layer (book, market state, events, names, track record; ``fact_context``) is built
    here for the CLI path only (``claude.facts.enabled``): the local reviewer gets none (R-E2).
    value_block: the VALUE NOTE on the reviewed names (``value_context``); when not given it is
    read here (value.db, read-only; behind ``value.prompt_note.enabled``; never raises) and shown
    to either backend. Prompt text only: it moves no gate.
    plan_block: today's plan as this scan's reviewer may see it (``plan_context.build``: empty
    when the scan is held out). Its text reaches the CLI prompt only; the call records whether it
    was shown. Prompt text only: it moves no gate.

    With ``claude.facts.enabled`` every grounded text field (R-D3) loses each sentence holding a
    number the prompt did not show, and ``evidence`` keeps only ids the prompt showed; the counts
    are on the call. Every review comes back stamped with the backend that produced it (``"cli"``
    or ``"ollama"``): the stamp is the runner's, never the model's, and it is what keeps a local
    model's size suggestion from ever being applied (``engine.regime_limits.claude_cut``).
    """
    cfg = get_config().claude
    note_researched([c.underlying for c in candidates])
    if value_block is None:
        value_block = load_value_block([c.underlying for c in candidates], datetime.now(UTC))
    kwargs: dict[str, Any] = dict(
        candidates=candidates,
        account=account,
        market_conditions=market_conditions,
        spot_prices=spot_prices,
        sector_context=sector_context,
        single_ticker=single_ticker,
        analytics=analytics,
        picture_block=picture_block,
        dossier_block=dossier_block,
        value_block=value_block,
    )
    facts_on = _facts_enabled(cfg)
    n = len(candidates)

    def _done(
        reviews: list[ClaudeReview],
        error: str | None,
        backend: str,
        ctx: FactContext,
        prompt: str,
    ) -> ReviewCall:
        ungrounded = invalid = 0
        if facts_on and reviews and prompt:
            reviews, ungrounded, invalid = _ground_reviews(reviews, prompt, ctx)
        reviews = [
            r.model_copy(update={"backend": backend})
            if isinstance(r, ClaudeReview) and r.backend is None
            else r
            for r in reviews
        ]
        model, effort, version, phash = _stamp_fields(cfg, "review", backend)
        plan_id = plan_block.brief_id if plan_block is not None else None
        plan_shown = plan_block.shown if plan_block is not None else None
        if backend == "ollama" and plan_id is not None:
            plan_shown = False  # the local reviewer is shown no plan
        return ReviewCall(
            reviews,
            error,
            backend,
            model,
            effort,
            version,
            phash,
            ctx,
            ungrounded,
            invalid,
            n,
            plan_shown,
            plan_id,
        )

    def _local() -> tuple[list[ClaudeReview], str]:
        sink: list[str] = []
        extra: dict[str, Any] = {"prompt_sink": sink} if facts_on else {}
        reviews = ollama_runner.review_candidates(**kwargs, **extra)
        return reviews, (sink[-1] if sink else "")

    if cfg.backend == "ollama":
        reviews, prompt = _local()
        error = None if reviews or n == 0 else ("no_review" if cfg.enabled else "disabled")
        return _done(reviews, error, "ollama", _empty_ctx(), prompt)

    ctx = _review_ctx(cfg, [c.underlying for c in candidates])
    sink: list[str] = []
    extra: dict[str, Any] = {"prompt_sink": sink} if facts_on else {}
    if plan_block is not None and plan_block.text:
        extra["plan_block"] = plan_block.text
    reviews, error = _review_candidates_cli_outcome(**kwargs, fact_block=ctx.text or None, **extra)
    if not reviews and cfg.backend == "cli_then_ollama" and should_fall_back(error):
        log.warning("claude unavailable (%s) — using ollama", error)
        reviews, prompt = _local()
        return _done(reviews, error, "ollama", _empty_ctx(), prompt)
    return _done(reviews, error, "cli", ctx, sink[-1] if sink else "")


def review_candidates(
    candidates: list[TradeCandidate],
    account: AccountSnapshot,
    market_conditions: MarketConditions | None = None,
    spot_prices: dict[str, float] | None = None,
    sector_context: str | None = None,
    single_ticker: bool = False,
    analytics: AnalyticsMap | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
) -> list[ClaudeReview]:
    """The reviews of :func:`review_candidates_call`; [] on any failure."""
    return review_candidates_call(
        candidates,
        account,
        market_conditions,
        spot_prices,
        sector_context,
        single_ticker,
        analytics,
        picture_block,
        dossier_block,
        value_block,
    ).reviews


def _facts_enabled(cfg: object) -> bool:
    """``claude.facts.enabled`` as an exact bool (a test double's config reads off)."""
    return getattr(getattr(cfg, "facts", None), "enabled", False) is True


def _review_ctx(cfg: object, names: list[str]) -> FactContext:
    """The fact context for a candidate review of *names*; empty when facts are off."""
    if not _facts_enabled(cfg):
        return _empty_ctx()
    return fact_context.review_context(names, datetime.now(UTC))


def _roll_ctx(cfg: object, underlying: str, now: datetime) -> FactContext:
    """The fact context for a roll review of *underlying*; empty when facts are off."""
    if not _facts_enabled(cfg):
        return _empty_ctx()
    return fact_context.roll_context(underlying, now)


def _review_candidates_cli(*args: Any, **kwargs: Any) -> list[ClaudeReview]:
    """The reviews alone; the dispatcher uses ``_review_candidates_cli_outcome``."""
    return _review_candidates_cli_outcome(*args, **kwargs)[0]


def _stamp(reviews: list[ClaudeReview], backend: str) -> list[ClaudeReview]:
    """Reviews marked with the backend that produced them (the parser leaves it blank)."""
    return [r.model_copy(update={"backend": backend}) for r in reviews]


def _review_candidates_cli_outcome(
    candidates: list[TradeCandidate],
    account: AccountSnapshot,
    market_conditions: MarketConditions | None = None,
    spot_prices: dict[str, float] | None = None,
    sector_context: str | None = None,
    single_ticker: bool = False,
    analytics: AnalyticsMap | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    fact_block: str | None = None,
    prompt_sink: list[str] | None = None,
    plan_block: str | None = None,
) -> tuple[list[ClaudeReview], str | None]:
    """Shell out to `claude -p`, parse output → (list[ClaudeReview], error). [] on any failure.

    picture_block / dossier_block / fact_block / plan_block: the pre-rendered market picture, name
    notes, fact layer and today's plan (enrichment, prompt text only). The reviews returned are
    stamped ``backend="cli"``.
    market_conditions: optional macro snapshot (VIX) injected as enrichment context.
    spot_prices: optional scan-time {symbol: spot} so Claude reasons from current levels rather
    than the stale static universe anchors (N17).
    analytics: per-symbol raw signals annotated onto each candidate in the prompt (enrichment).
    """
    cfg = get_config().claude

    if not cfg.enabled:
        log.info("claude: disabled by config — skipping review")
        return [], "disabled"

    if not candidates:
        log.info("claude: no candidates to review")
        return [], None

    prompt = build_prompt(
        candidates,
        account,
        market_conditions=market_conditions,
        spot_prices=spot_prices,
        sector_context=sector_context,
        single_ticker=single_ticker,
        analytics=analytics,
        picture_block=picture_block,
        fact_block=fact_block,
        dossier_block=dossier_block,
        value_block=value_block,
        plan_block=plan_block,
    )

    if prompt_sink is not None:
        prompt_sink.append(prompt)

    # Pass prompt via stdin rather than -p to avoid ARG_MAX (~128 KB) limits
    # when the candidate list + history grows large.
    cmd = _build_cmd(cfg, model=cfg.model_for("review"))
    cwd = _headless_cwd(cfg)
    candidate_ids = [c.candidate_id for c in candidates]
    error = "cli_error"
    timed_out = False

    for attempt in range(cfg.max_retries + 1):
        try:
            result = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=cfg.timeout_seconds,
                cwd=cwd,
            )
        except subprocess.TimeoutExpired:
            log.warning(
                "claude: timed out after %.0fs (attempt %d)", cfg.timeout_seconds, attempt + 1
            )
            timed_out = True
            continue
        except FileNotFoundError:
            log.warning("claude: CLI not found — is 'claude' on PATH?")
            return [], "cli_missing"

        if is_usage_limit(result.stdout):
            log.warning("claude: usage limit reached — not retrying")
            return [], ("timeout" if timed_out else "usage_limit")

        if result.returncode != 0:
            log.warning(
                "claude: non-zero returncode %d (attempt %d) stderr=%s",
                result.returncode,
                attempt + 1,
                result.stderr[:200] if result.stderr else "",
            )
            error = "cli_error"
            if not result.stdout:
                continue  # transient — retry
            # stdout present despite non-zero rc: try to parse it
            reviews = parse_claude_output(result.stdout, candidate_ids)
            if reviews:
                return _stamp(reviews, "cli"), None
            continue

        reviews = parse_claude_output(result.stdout, candidate_ids)
        if reviews:
            _log_cost(result.stdout, "claude review")
            return _stamp(reviews, "cli"), None

        log.warning("claude: output parsed to empty list (attempt %d)", attempt + 1)
        error = "bad_envelope"

    log.error("claude: all %d attempt(s) failed — returning []", cfg.max_retries + 1)
    return [], ("timeout" if timed_out else error)


def review_roll_call(
    alert: RollAlert,
    pos: PositionSnapshot,
    quote: OptionQuote,
    *,
    proposal: str | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    spot: float | None = None,
    entry_credit: float | None = None,
    unrealised: float | None = None,
    basis: float | None = None,
    next_earnings: date | None = None,
) -> RollCall:
    """Roll/hold/close recommendation via the configured `claude.backend`, with the whole call.

    ``review`` is None on any failure (the caller proceeds without Claude's input) and ``error``
    says why. Intended to be called from a ThreadPoolExecutor so it doesn't block asyncio.
    *picture_block* is the pre-rendered market picture; when not given the stored picture is
    read (news.db, read-only; one small read, never raises) and shown either backend.
    *dossier_block* is the rolled name's dossier note; when not given, the full note of the
    underlying is read the same way (an explicit empty string means none). *value_block* is the
    value book's note on the rolled underlying (``value_context``), read the same way and shown to
    either backend; context only. The fact layer for the underlying (``fact_context``) is built
    here for the CLI path only (``claude.facts.enabled``); the local reviewer gets none (R-E2).
    *spot* / *entry_credit* / *unrealised* / *basis* / *next_earnings* are the position facts the
    roll prompt shows (``n/a`` when None; the spot and P&L fall back to the quote's and the
    snapshot's); the caller passes what it has. Prompt text only: they move no gate.

    With ``claude.facts.enabled`` the review's ``rationale`` and ``risks`` lose each sentence
    holding a number the prompt did not show, and ``evidence`` keeps only the ids it showed
    (R-D3). The review comes back stamped with its backend (the runner's word, never the model's).
    """
    cfg = get_config().claude
    now = datetime.now(UTC)
    facts: dict[str, Any] = {
        "spot": spot,
        "entry_credit": entry_credit,
        "unrealised": unrealised,
        "basis": basis,
        "next_earnings": next_earnings,
    }
    underlying = alert.underlying or pos.underlying or pos.symbol
    note_researched([underlying])
    if picture_block is None:
        picture_block = load_picture_block(now)
    if dossier_block is None:
        dossier_block = load_dossier_block([underlying], now, compact=False)
    if value_block is None:
        value_block = load_value_block([underlying], now)
    facts_on = _facts_enabled(cfg)
    base: dict[str, Any] = dict(
        proposal=proposal,
        picture_block=picture_block,
        dossier_block=dossier_block,
        value_block=value_block,
        **facts,
    )

    def _done(
        review: RollReview | None, error: str | None, backend: str, ctx: FactContext, prompt: str
    ) -> RollCall:
        ungrounded = invalid = 0
        if isinstance(review, RollReview):
            if facts_on and prompt:
                review, ungrounded, invalid = _ground_roll(review, prompt, ctx)
            review = review.model_copy(update={"backend": backend})
        model, effort, version, phash = _stamp_fields(cfg, "roll", backend)
        return RollCall(
            review, error, backend, model, effort, version, phash, ctx, ungrounded, invalid
        )

    def _local() -> tuple[RollReview | None, str]:
        sink: list[str] = []
        extra: dict[str, Any] = {"prompt_sink": sink} if facts_on else {}
        review = ollama_runner.review_roll(alert, pos, quote, **base, **extra)
        return review, (sink[-1] if sink else "")

    if cfg.backend == "ollama":
        review, prompt = _local()
        error = None if review is not None else ("no_review" if cfg.enabled else "disabled")
        return _done(review, error, "ollama", _empty_ctx(), prompt)

    ctx = _roll_ctx(cfg, underlying, now)
    sink: list[str] = []
    extra: dict[str, Any] = {"prompt_sink": sink} if facts_on else {}
    review, error = _review_roll_cli(
        alert, pos, quote, fact_block=ctx.text or None, **base, **extra
    )
    if review is None and cfg.backend == "cli_then_ollama" and should_fall_back(error):
        log.warning("claude unavailable (%s) — using ollama for the roll review", error)
        review, prompt = _local()
        return _done(review, error, "ollama", _empty_ctx(), prompt)
    return _done(review, error, "cli", ctx, sink[-1] if sink else "")


def review_roll(
    alert: RollAlert,
    pos: PositionSnapshot,
    quote: OptionQuote,
    *,
    proposal: str | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    spot: float | None = None,
    entry_credit: float | None = None,
    unrealised: float | None = None,
    basis: float | None = None,
    next_earnings: date | None = None,
) -> RollReview | None:
    """The review of :func:`review_roll_call`; None on any failure."""
    return review_roll_call(
        alert,
        pos,
        quote,
        proposal=proposal,
        picture_block=picture_block,
        dossier_block=dossier_block,
        value_block=value_block,
        spot=spot,
        entry_credit=entry_credit,
        unrealised=unrealised,
        basis=basis,
        next_earnings=next_earnings,
    ).review


def _review_roll_cli(
    alert: RollAlert,
    pos: PositionSnapshot,
    quote: OptionQuote,
    *,
    proposal: str | None = None,
    picture_block: str | None = None,
    dossier_block: str | None = None,
    value_block: str | None = None,
    fact_block: str | None = None,
    prompt_sink: list[str] | None = None,
    spot: float | None = None,
    entry_credit: float | None = None,
    unrealised: float | None = None,
    basis: float | None = None,
    next_earnings: date | None = None,
) -> tuple[RollReview | None, str | None]:
    """Shell out to `claude -p` for a focused roll/hold/close recommendation.

    Returns ``(None, error)`` on any failure — the caller proceeds without Claude's input.
    """
    cfg = get_config().claude
    if not cfg.enabled:
        log.info("claude: disabled by config — skipping roll review")
        return None, "disabled"
    prompt = build_roll_prompt(
        alert,
        pos,
        quote,
        proposal=proposal,
        picture_block=picture_block,
        dossier_block=dossier_block,
        value_block=value_block,
        fact_block=fact_block,
        spot=spot,
        entry_credit=entry_credit,
        unrealised=unrealised,
        basis=basis,
        next_earnings=next_earnings,
    )
    if prompt_sink is not None:
        prompt_sink.append(prompt)
    return _run_cli_outcome(
        prompt,
        "claude roll",
        parse_roll_output,
        cmd=_build_cmd(cfg, model=cfg.model_for("roll")),
    )


def write_journal_narrative(summary: EODSummary) -> str | None:
    """EOD journal narrative via the configured `claude.backend`.

    Returns the narrative string, or None on any failure — the caller writes
    JournalRow without a narrative and sends Telegram without the journal paragraph.
    """
    cfg = get_config().claude
    picture_block = load_picture_block(datetime.now(UTC))

    if cfg.backend == "ollama":
        return ollama_runner.write_journal_narrative(summary, picture_block=picture_block)

    narrative, error = _write_journal_narrative_cli(summary, picture_block=picture_block)
    if narrative is None and cfg.backend == "cli_then_ollama" and should_fall_back(error):
        log.warning("claude unavailable (%s) — using ollama for the EOD journal", error)
        return ollama_runner.write_journal_narrative(summary, picture_block=picture_block)
    return narrative


def _write_journal_narrative_cli(
    summary: EODSummary, *, picture_block: str | None = None
) -> tuple[str | None, str | None]:
    """Shell out to `claude -p` for an EOD journal narrative. ``(None, error)`` on any failure."""
    cfg = get_config().claude
    if not cfg.enabled:
        log.info("claude: disabled by config — skipping EOD journal")
        return None, "disabled"
    return _run_cli_outcome(
        build_eod_prompt(summary, picture_block=picture_block),
        "claude eod",
        parse_journal_output,
        cmd=_build_cmd(cfg, model=cfg.model_for("eod")),
    )


def _log_cost(raw: str, kind: str = "claude") -> None:
    """Best-effort cost + per-call-kind usage logging from the envelope; never raises."""
    try:
        envelope = json.loads(raw)
        cost = envelope.get("total_cost_usd")
        if cost is not None:
            log.info("claude: call cost $%.6f USD", cost)
    except Exception:
        pass
    log_usage(log, kind, raw)
