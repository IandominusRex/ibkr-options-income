"""SQLAlchemy ORM models — the persisted state of the system.

Tables map roughly to pipeline stages: candidates produced, risk verdicts,
Claude reviews, approvals, orders, fills, the IV history used for IV Rank, and
the daily journal. Lightweight by design; JSON columns hold the richer Pydantic
payloads so the schema stays stable as those evolve.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CandidateRow(Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("candidate_id", name="uq_candidates_candidate_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)  # which scan produced it
    strategy: Mapped[str] = mapped_column(String(20))
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    right: Mapped[str] = mapped_column(String(1))
    strike: Mapped[float] = mapped_column(Float)
    expiry: Mapped[date] = mapped_column(Date)
    blended_score: Mapped[float] = mapped_column(Float, default=0.0)
    payload: Mapped[dict] = mapped_column(JSON)  # full TradeCandidate.model_dump()
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class RiskVerdictRow(Base):
    """The fate of every contract a scan priced — approved or not, and why not.

    Rejections used to be entirely ephemeral: generator-stage filters left only an aggregate
    log counter, gate-stage verdicts lived in memory until the run ended, and dedupe/top-N
    losers vanished. That made "why did NVDA never fire in July?" unanswerable after the fact.

    One row per assessed contract per run. `stage` says how far it got (see
    :class:`~src.common.schemas.AssessmentStage`); `reasons` is the raw code list the
    formatters humanize. The ideal-zone columns are denormalized so a historical row can be
    read without recomputing the zone from analytics that have since moved.

    Written best-effort by ``storage.risk_verdicts.record_assessments`` and pruned to 14 days
    by the EOD run.
    """

    __tablename__ = "risk_verdicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    symbol: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    strategy: Mapped[str | None] = mapped_column(String(20), nullable=True)
    strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    verdict: Mapped[str] = mapped_column(String(10))
    stage: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    reasons: Mapped[dict] = mapped_column(JSON)
    blended_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    premium: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Denormalized ideal zone (analytics/fair_value.py) as it stood at assessment time.
    ideal_lo: Mapped[float | None] = mapped_column(Float, nullable=True)
    ideal_hi: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_credit: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Quote microstructure behind a liquidity verdict (Task 7) — {bid, ask, spread_pct,
    # open_interest, volume} as they stood at assessment time, so a granular reject
    # (illiquid_oi_low, illiquid_spread_wide, ...) stays auditable without re-fetching the
    # chain. None when the candidate carried no quote microstructure (e.g. old rows predating
    # this column, or a candidate built outside the generators).
    liquidity: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ClaudeReviewRow(Base):
    __tablename__ = "claude_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)  # full ClaudeReview
    # What produced the review (Run 2 foundations Task 25): the backend's model id
    # (``ollama:<model>`` for the local model) and the prompt module's ``PROMPT_VERSION``.
    # Null on a row written before 2026-11-19. A record only: nothing reads it for a decision.
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The rest of the R-E5 stamp (Mastermind B1 Task 16): effort, the hashes of the prompt module
    # and of the fact layer's modules, the backend, and the ``review_outcomes`` row of the call.
    effort: Mapped[str | None] = mapped_column(String(12), nullable=True)
    prompt_hash: Mapped[str | None] = mapped_column(String(12), nullable=True)
    context_version: Mapped[str | None] = mapped_column(String(12), nullable=True)
    backend: Mapped[str | None] = mapped_column(String(8), nullable=True)
    outcome_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the call's reviewer read of today's plan (Mastermind B2, R-D1): "shown:<brief id>" or
    # "held:<brief id>", null with no plan. The scan compares it before it reuses the review.
    plan_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ApprovalRow(Base):
    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chat_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Who decided it (web overhaul Part 2, 2026-10-19): "system" (auto-approved on WHITELIST or
    # FULL autonomy, entries and rolls), "web" (the console, through the command drain) or
    # "telegram" (a tap). Null on a row decided before the column existed, and on an expiry.
    # A record for the console only: nothing on the trading path reads it.
    decided_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Frozen TradeCandidate payload the human was shown when this approval was raised (N2a).
    # Copied onto the OrderRow at approval time so execution runs the size/premium that was
    # actually approved, never a payload mutated by a later re-scan.
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class OrderRow(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("approval_id", name="uq_orders_approval_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    approval_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ib_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state: Mapped[str] = mapped_column(String(12), default="queued")
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    filled_qty: Mapped[float] = mapped_column(Float, default=0.0)
    avg_fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Frozen approved TradeCandidate payload (N2a). process_queued_orders executes THIS, not the
    # latest CandidateRow payload, so a 15-min re-scan that changes contracts/premium between
    # approval and execution can never alter the size the human approved. Nullable for rows
    # created before the freeze was introduced (execution falls back to CandidateRow then).
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # A CloseReason value on buy-to-close orders (position_manager); None on entries/rolls.
    # `detail` is overwritten on cancel/error, so the reason lives in its own column.
    close_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The IBKR orderRef of a stock order (risk-envelope Task 31): "repair:<id>" or "les:<id>",
    # written before placeOrder so the ledger can tag its fills. None on option orders.
    order_ref: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class SizingActionRow(Base):
    """One regime / leveraged-ETF / Claude-cut action on a cash-secured put (the counterfactual
    record, spec section 10): what the deterministic size would otherwise have been, what was
    sent, why, and later what the difference earned.

    Written only by `src/regime/actions.py::record_action` (an upsert keyed on ``record_key`` +
    ``kind`` + the ET day, so the same contract trimmed on every 15-minute scan counts once);
    resolved later by `src/claude/eval/sizing_counterfactual.py`. Read by a human through
    `scripts/sizing_report.py` — nothing here is ever read back by the engine, execution or
    sizing (the fence). ``record_key`` is the candidate id, or, for a CSP that was never sent,
    ``csp:<SYM>:<kind>:<ET day>`` so one blocked name is one row however many strikes were tried.
    """

    __tablename__ = "sizing_actions"
    __table_args__ = (
        UniqueConstraint("record_key", "kind", "action_day", name="uq_sizing_actions_key_kind_day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    strategy: Mapped[str] = mapped_column(String(20))
    right: Mapped[str] = mapped_column(String(1))
    strike: Mapped[float] = mapped_column(Float)
    expiry: Mapped[date] = mapped_column(Date)
    premium: Mapped[float] = mapped_column(Float)
    # regime_budget | regime_ceiling | leveraged_ceiling | regime_daily_limit | regime_floor_lot |
    # escalation_trim | scale_in_zone | loss_exit_cooldown | bottoming_lot | claude_cut |
    # claude_cut_unapplied | cc_breakout_floor
    kind: Mapped[str] = mapped_column(String(24))
    regime: Mapped[str] = mapped_column(String(12))
    picture_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    deterministic_contracts: Mapped[int] = mapped_column(Integer)
    sent_contracts: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text, default="")
    action_day: Mapped[date] = mapped_column(Date, index=True)  # the ET day of the action
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    realized_pnl_per_contract: Mapped[float | None] = mapped_column(Float, nullable=True)
    shadow_pnl_expiry: Mapped[float | None] = mapped_column(Float, nullable=True)
    shadow_pnl_rules: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    record_key: Mapped[str] = mapped_column(String(64))


class RepairProposalRow(Base):
    """One tap-only book-repair proposal (risk-envelope Task 30; spec §3.7 item 2, ruling P10).

    Written by the EOD run (`src/storage/repair_proposals.py`), one row per (day, kind, symbol);
    ``payload`` is the `RepairProposal` as built (the envelope before and after, the covered call
    for an overlay, the shares for a trim or de-lever). ``status`` is ``pending`` until a tap
    (``approved`` / ``rejected``), then ``sent`` / ``failed`` once a stock order ran (Tasks 31-32).
    ``shadow_value`` is what the proposal would have earned since it was built, re-marked every
    EOD from stored closes whether it was tapped or not (``shadow_marked_on`` the day it was).
    Nothing on the trading path reads it back: a human does.
    """

    __tablename__ = "repair_proposals"
    __table_args__ = (
        UniqueConstraint("day", "kind", "symbol", name="uq_repair_proposals_day_kind_symbol"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET day it was built
    kind: Mapped[str] = mapped_column(String(16))  # cc_overlay | stop_adding | trim | delever
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    s10_before: Mapped[float] = mapped_column(Float)
    s10_after: Mapped[float] = mapped_column(Float)
    uew_before: Mapped[float] = mapped_column(Float)
    uew_after: Mapped[float] = mapped_column(Float)
    s10_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    uew_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    shadow_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    shadow_marked_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # P5 (b) (Run 2 foundations Task 19): the typed reason of a ``held`` answer (``/hold <id> <reason>``).
    hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class IVHistoryRow(Base):
    """Daily implied-vol observations powering IV Rank/Percentile."""

    __tablename__ = "iv_history"
    __table_args__ = (UniqueConstraint("symbol", "obs_date", name="uq_iv_history_symbol_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    obs_date: Mapped[date] = mapped_column(Date, index=True)
    iv: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16), default="ibkr")
    # Set by the write path's sanity check (risk-envelope Task 10): an implausible observation is
    # kept, so the (symbol, date) uniqueness holds, and every reader skips it (`flagged IS NOT 1`).
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class BreadthCountRow(Base):
    """One day's Nasdaq-100 advancing / declining / unchanged counts from one source (Task 10a).

    ``source`` is ``tt`` (thetrading.tools history) or ``own`` (the nightly count from the
    constituent list's closes). ``osc`` is the merged series' breadth oscillator on the row the merge
    picked; ``flagged`` marks a day on which the two sources disagreed. Written only through
    `src.storage.les_state`.
    """

    __tablename__ = "breadth_counts"
    __table_args__ = (UniqueConstraint("day", "source", name="uq_breadth_counts_day_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(4))
    adv: Mapped[int] = mapped_column(Integer)
    dec: Mapped[int] = mapped_column(Integer)
    unch: Mapped[int] = mapped_column(Integer, default=0)
    osc: Mapped[float | None] = mapped_column(Float, nullable=True)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)


class LesSignalRow(Base):
    """The Leveraged Entry Signal for one governing index on one close (Task 10a): one row per
    (asof, index_symbol), the `LesSignal` fields and the reasons as JSON. Record only."""

    __tablename__ = "les_signals"
    __table_args__ = (UniqueConstraint("asof", "index_symbol", name="uq_les_signals_asof_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asof: Mapped[date] = mapped_column(Date, index=True)
    index_symbol: Mapped[str] = mapped_column(String(8))
    trend_up: Mapped[bool] = mapped_column(Boolean, default=False)
    pullback: Mapped[bool] = mapped_column(Boolean, default=False)
    washout: Mapped[bool] = mapped_column(Boolean, default=False)
    trend_break: Mapped[bool] = mapped_column(Boolean, default=False)
    tier_pct: Mapped[float] = mapped_column(Float, default=0.0)
    reasons: Mapped[list] = mapped_column(JSON, default=list)


class RiskVerdictDailyRow(Base):
    """A permanent per-day count of ``risk_verdicts`` by stage and reason (Run 2 foundations Task
    5, R-A6): written by ``risk_verdicts.rollup_daily`` before the per-candidate rows are pruned,
    so "did this reason ever fire?" stays answerable after ~3 MB/day of generator JSON is gone.
    A rejected row counts each of its reasons once; a passed row counts reason ``pass``."""

    __tablename__ = "risk_verdict_daily"
    __table_args__ = (UniqueConstraint("day", "stage", "reason", name="uq_risk_verdict_daily"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET date of the verdict
    stage: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(48))
    n: Mapped[int] = mapped_column(Integer)


class EnvelopeSnapshotRow(Base):
    """One measurement of the risk envelope (risk-envelope Task 13): every scenario loss, gross
    (no long option) and net, as percent of NLV, U_ew, the limits it was compared with, the
    ``envelope_enforce`` value, and whether it was measured. ``source`` is ``stored`` (the
    display snapshot on stored IV) or ``live`` (IBKR model IV, what the gate reads). Written by
    ``src/storage/envelope_state.py::save_snapshot`` only; read by the EOD line and
    ``GET /envelope``."""

    __tablename__ = "envelope_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(8))
    enforce: Mapped[str] = mapped_column(String(8))
    measured: Mapped[bool] = mapped_column(Boolean, default=False)
    s10: Mapped[float] = mapped_column(Float)
    s20: Mapped[float] = mapped_column(Float)
    g10: Mapped[float] = mapped_column(Float)
    p20: Mapped[float] = mapped_column(Float)
    t20: Mapped[float] = mapped_column(Float)
    s_smh: Mapped[float] = mapped_column(Float)
    s10_vol10: Mapped[float] = mapped_column(Float)
    s10_net: Mapped[float] = mapped_column(Float)
    s20_net: Mapped[float] = mapped_column(Float)
    g10_net: Mapped[float] = mapped_column(Float)
    p20_net: Mapped[float] = mapped_column(Float)
    t20_net: Mapped[float] = mapped_column(Float)
    s_smh_net: Mapped[float] = mapped_column(Float)
    s10_vol10_net: Mapped[float] = mapped_column(Float)
    uew: Mapped[float] = mapped_column(Float)
    unmeasured: Mapped[list] = mapped_column(JSON, default=list)
    unmeasured_net: Mapped[list] = mapped_column(JSON, default=list)
    s10_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    uew_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    t20_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    s20_limit: Mapped[float | None] = mapped_column(Float, nullable=True)  # R7 (Run 2 Task 8)
    nlv: Mapped[float | None] = mapped_column(Float, nullable=True)
    cash_after_itm: Mapped[float | None] = mapped_column(Float, nullable=True)
    reasons: Mapped[list] = mapped_column(JSON, default=list)


class HedgeQuoteRow(Base):
    """One captured hedge-menu leg quote (risk-envelope Task 16; spec §3.10.8 item 3): the bid, ask
    and displayed size of a put on the hedge instrument (XND or QQQ) as one item's long or short leg,
    at one capture. ``needed_contracts`` is the bridge size the Task 36 rule would want at that
    moment (0 until it exists); ``is_default`` marks the capture's default item. Written by
    ``src/hedge/store.py`` only; read by ``scripts/hedge_capture_report.py``."""

    __tablename__ = "hedge_quotes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    session_date: Mapped[date] = mapped_column(Date, index=True)
    instrument: Mapped[str] = mapped_column(String(8), index=True)
    item_key: Mapped[str] = mapped_column(String(48))
    leg: Mapped[str] = mapped_column(String(5))  # long | short
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    con_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strike: Mapped[float] = mapped_column(Float)
    right: Mapped[str] = mapped_column(String(1))
    expiry: Mapped[date] = mapped_column(Date)
    spot: Mapped[float] = mapped_column(Float)
    bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    bid_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    mid: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    needed_contracts: Mapped[int] = mapped_column(Integer, default=0)
    # The leg's model IV (decimal), from Task 36: the BS fallback for a hedge mark reads it.
    iv: Mapped[float | None] = mapped_column(Float, nullable=True)


class HedgeProgrammeRow(Base):
    """The bridge hedge programme (risk-envelope Task 33/36; spec §3.10.2-§3.10.3, H2, H3): one row
    per bridge. ``nlv0`` is net liquidation on the bridge's first day, fixed in dollars once;
    ``state`` is ``on`` or ``ended``; ``zero_size_sessions`` counts consecutive sessions the size
    rule asked for nothing (20 posts the review record). Written by ``src/hedge/store.py`` only."""

    __tablename__ = "hedge_programme"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state: Mapped[str] = mapped_column(String(8), default="on")
    instrument: Mapped[str] = mapped_column(String(8))
    started_on: Mapped[date] = mapped_column(Date)
    nlv0: Mapped[float] = mapped_column(Float)
    glide_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    zero_size_sessions: Mapped[int] = mapped_column(Integer, default=0)
    last_session: Mapped[date | None] = mapped_column(Date, nullable=True)
    review_posted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class HedgeOrderRow(Base):
    """One hedge order (risk-envelope Task 33; spec §3.10.10 items 5-7): an opening buy, a sale to
    close, or a booked cash settlement / lapse. ``order_ref`` is the broker ``orderRef``
    (``hedge:<hedge_id>``), written before ``placeOrder``. ``legs`` is the JSON list of
    ``{action, right, strike, expiry, con_id}``; ``closes`` names the position a close sells. The
    wheel's ``orders`` and ``fills`` never hold a hedge row. Written by ``src/hedge/store.py``."""

    __tablename__ = "hedge_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hedge_id: Mapped[str] = mapped_column(String(48), index=True)
    order_ref: Mapped[str] = mapped_column(String(64), index=True)
    instrument: Mapped[str] = mapped_column(String(8))
    intent: Mapped[str] = mapped_column(String(8))  # open | close
    kind: Mapped[str] = mapped_column(String(10))  # outright | vertical
    contracts: Mapped[int] = mapped_column(Integer)
    multiplier: Mapped[int] = mapped_column(Integer, default=100)
    debit_approved: Mapped[float] = mapped_column(Float)  # per share, positive = paid
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    state: Mapped[str] = mapped_column(String(12), default="submitted")
    ib_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filled_qty: Mapped[float] = mapped_column(Float, default=0.0)
    avg_fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    legs: Mapped[list] = mapped_column(JSON, default=list)
    closes: Mapped[str | None] = mapped_column(String(48), nullable=True)
    roll_of: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reason: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class HedgeFillRow(Base):
    """One hedge fill or booked event (risk-envelope Task 33): ``kind`` ``fill`` (an execution),
    ``settlement`` (an XND cash settlement at expiry) or ``lapse`` (a QQQ position left to lapse).
    ``qty`` is contracts, positive for an opening buy, negative for a sale or a settlement; ``cash``
    is the dollars moved (negative = paid). Written by ``src/hedge/store.py`` only."""

    __tablename__ = "hedge_fills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    hedge_id: Mapped[str] = mapped_column(String(48), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="fill")
    qty: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)  # per share, net
    cash: Mapped[float] = mapped_column(Float)
    commission: Mapped[float] = mapped_column(Float, default=0.0)
    exec_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    filled_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)


class HedgeMarkRow(Base):
    """One daily mark of an open hedge position (risk-envelope Task 36; spec §3.10.8 item 3): the
    net mark per share and the position's value in dollars, from the captured mid (``source``
    ``captured``) or a labelled Black-Scholes fallback (``bs``). Written by ``src/hedge/store.py``."""

    __tablename__ = "hedge_marks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_date: Mapped[date] = mapped_column(Date, index=True)
    hedge_id: Mapped[str] = mapped_column(String(48), index=True)
    contracts: Mapped[float] = mapped_column(Float)
    mark: Mapped[float] = mapped_column(Float)
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(8))  # captured | bs
    marked_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class PriceHistoryRow(Base):
    """Daily OHLCV bars (one settled session per row) backing the technical indicators
    and HV30. Bootstrapped by scripts/backfill_prices.py and kept fresh by a daily append;
    scans read from here and only fetch the missing tail from yfinance, instead of pulling a
    full 1y/3mo history per symbol every run.
    """

    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("symbol", "obs_date", name="uq_price_history_symbol_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    obs_date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0.0)
    source: Mapped[str] = mapped_column(String(16), default="yfinance")


class ScanStateRow(Base):
    """Per-symbol intraday-scan materiality state (S1/S10).

    One row per symbol, upserted whenever that symbol's option chain is actually fetched.
    The 15-min intraday loop reads this to decide which symbols need a fresh (expensive)
    chain fetch this cycle and which can be skipped: a held name is always material, a name
    that cleared the score floor last cycle is material, and a ``would_own`` name is material
    only once its live spot has drifted past ``market_data.intraday_rescan_move_pct`` from
    ``last_spot`` (the spot at its *last fetch* — or, for seed-only dip_watch names, the last
    yfinance probe — so slow drift still accumulates to a re-fetch). Manual ``/scan`` and
    the first intraday cycle fetch actively_wheeling ∪ held names and seed every row; they
    never read the gate. Dip_watch names that didn't gap overnight at startup are seed-only
    (``last_spot`` set from a yfinance probe, ``last_scanned_at`` NULL — see
    ``_persist_seed_only_baselines`` in orchestrator/scan.py, 2026-08-28).
    """

    __tablename__ = "scan_state"
    __table_args__ = (UniqueConstraint("symbol", name="uq_scan_state_symbol"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    last_spot: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cleared_floor: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


# ---------------------------------------------------------------------------
# Fundamentals disk cache
# ---------------------------------------------------------------------------


class FundamentalCacheRow(Base):
    """Persisted per-symbol fundamentals cache.

    ``symbol`` is the primary key. ``data_json`` stores the JSON representation of a
    :class:`~src.common.schemas.FundamentalStats` model (produced via ``model_dump_json``).
    ``fetched_at`` records when the row was populated, allowing TTL logic.
    ``next_earnings_date`` mirrors the ``next_earnings`` field of the cached stats so the
    earnings‑aware TTL can be evaluated without loading the JSON payload.
    """

    __tablename__ = "fundamentals_cache"

    symbol: Mapped[str] = mapped_column(String(16), primary_key=True)
    data_json: Mapped[str] = mapped_column(Text)  # JSON string of FundamentalStats
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    next_earnings_date: Mapped[date | None] = mapped_column(Date, nullable=True)


# ---------------------------------------------------------------------------
# Sentiment disk cache
# ---------------------------------------------------------------------------


class SentimentCacheRow(Base):
    """Cache for sentiment sub‑sources.

    ``source`` distinguishes the origin (``stocktwits``, ``news``, ``sentiment``).
    ``data_json`` stores a JSON payload specific to that source; ``fetched_at`` enables a 1‑day TTL.
    """

    __tablename__ = "sentiment_cache"

    symbol: Mapped[str] = mapped_column(String(16), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    data_json: Mapped[str] = mapped_column(Text)  # JSON of source‑specific fields
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class PositionSnapshotRow(Base):
    """Daily portfolio snapshot for assignment auto-detection (position diffing).

    One row per ET trading day, written by the EOD run. Assignment detection diffs the most
    recent prior snapshot against current positions: a short option that vanished plus a stock
    position that moved by ~100×contracts in the assignment direction is an assignment, not an
    expiry. (SYSTEM_REVIEW Phase 4 — assignment auto-detection.)
    """

    __tablename__ = "position_snapshots"
    __table_args__ = (UniqueConstraint("snapshot_date", name="uq_position_snapshots_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    payload: Mapped[list] = mapped_column(JSON)  # list[PositionSnapshot.model_dump(mode="json")]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class PortfolioSnapshotRow(Base):
    """A point-in-time capture of positions and account values, for the web portfolio.

    Deliberately separate from PositionSnapshotRow: that table is one row per ET trading day
    and assignment auto-detection depends on that contract (see src/claude/eval/assignment.py).
    This one is append-only and captured on an intraday cadence. Pruned by retention, not by
    a unique constraint — two rows may share a captured_at (a `refresh` command moments
    after a monitor write), and the newest id wins a tie.
    """

    __tablename__ = "portfolio_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True, default=_utcnow)
    source: Mapped[str] = mapped_column(String(8))  # "monitor" | "refresh" | "eod"
    account: Mapped[dict] = mapped_column(JSON)  # AccountSnapshot.model_dump(mode="json")
    positions: Mapped[list] = mapped_column(JSON)  # list[PositionSnapshot.model_dump(mode="json")]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class FillRow(Base):
    """One row per execution fill; order may have multiple (partial fills)."""

    __tablename__ = "fills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    ib_exec_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Order side: "SELL" (premium credit) or "BUY" (debit, e.g. a buy-to-close).
    # Used to sign the EOD option premium cashflow correctly.
    action: Mapped[str] = mapped_column(String(4), default="SELL")
    filled_qty: Mapped[float] = mapped_column(Float)
    avg_price: Mapped[float] = mapped_column(Float)
    commission: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_iv: Mapped[float | None] = mapped_column(Float, nullable=True)  # IV at execution time
    # A CloseReason value on BUY fills (why the short was bought back); None on SELL fills
    # and on BUY fills recorded before the reason was stamped (2026-10-11).
    close_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    filled_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class RollAlertRow(Base):
    """One row per fired roll-trigger alert; used for de-duplication and audit."""

    __tablename__ = "roll_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position_symbol: Mapped[str] = mapped_column(String(32), index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    trigger: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str] = mapped_column(Text)
    claude_recommendation: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ClaudeMemoryRow(Base):
    """Persistent record of Claude recommendations across scan runs.

    Enables Claude to learn from prior decisions by injecting this history into
    each new scan prompt. Outcomes are back-filled as approvals and fills happen.
    """

    __tablename__ = "claude_memory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_date: Mapped[date] = mapped_column(Date, index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    strategy_type: Mapped[str] = mapped_column(
        String(20)
    )  # covered_call | cash_secured_put | buy_to_own
    recommendation: Mapped[str] = mapped_column(String(20))  # sell | skip | buy | wait
    priority: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    rationale: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # filled | user_rejected | risk_rejected | expired | None
    outcome_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    candidate_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class VerdictLedgerRow(Base):
    """Outcome ledger — one row per Claude-reviewed candidate.

    Captures the full signal vector Claude saw, its verdict, and the deterministic baseline
    counterfactual at scan time; the realized trade outcome (assigned / expired / closed early,
    P&L) is back-filled by the reconciler when the position closes. This is the labeled history
    that powers verdict evaluation and the skill loop. Enrichment-layer only — the risk engine
    never reads it. Upserted on candidate_id so a re-scan refreshes the pre-outcome fields.
    """

    __tablename__ = "verdict_ledger"
    __table_args__ = (UniqueConstraint("candidate_id", name="uq_verdict_ledger_candidate_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    scan_date: Mapped[date] = mapped_column(Date, index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    strategy: Mapped[str] = mapped_column(String(20))
    right: Mapped[str] = mapped_column(String(1))
    strike: Mapped[float] = mapped_column(Float)
    expiry: Mapped[date] = mapped_column(Date)
    dte: Mapped[int] = mapped_column(Integer, default=0)
    signals: Mapped[dict] = mapped_column(JSON, default=dict)  # signal vector Claude saw
    # Claude verdict
    claude_recommendation: Mapped[str] = mapped_column(String(10), default="none")
    claude_priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claude_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    claude_rationale: Mapped[str] = mapped_column(Text, default="")
    # Deterministic baseline counterfactual
    baseline_recommendation: Mapped[str] = mapped_column(String(10), default="skip")
    baseline_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_score: Mapped[float] = mapped_column(Float, default=0.0)
    agreement: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Realized outcome (back-filled on close)
    outcome: Mapped[str] = mapped_column(String(20), default="still_open", index=True)
    outcome_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    realized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    filled: Mapped[bool] = mapped_column(Boolean, default=False)
    entry_premium: Mapped[float | None] = mapped_column(Float, nullable=True)
    contracts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class SystemSettingRow(Base):
    """Persistent key-value store for runtime system settings (e.g. automated_mode toggle)."""

    __tablename__ = "system_settings"
    __table_args__ = (UniqueConstraint("key", name="uq_system_settings_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), index=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class JournalRow(Base):
    """End-of-day narrative + metrics, written by the EOD orchestrator."""

    __tablename__ = "journal"
    __table_args__ = (UniqueConstraint("entry_date", name="uq_journal_entry_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    # Net option PREMIUM CASHFLOW for the day (credits − debits), not a paired realized P&L —
    # assignment stock-leg P&L is excluded. Column name kept for back-compat; surfaced to the
    # user as "premium cashflow" (N13).
    realized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    narrative: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class BuyCandidateRow(Base):
    """One buy-to-own recommendation per scan run, persisted so the web recommendations
    view can render what ``generate_buy_candidates`` produced without recomputing (which
    would mean a full scan per page load).

    Written by the orchestrator at both call sites (full scan and single-ticker
    ``/scan TICKER``). Single-ticker runs use a ``scan-`` prefixed ``run_id`` so
    ``latest_buy_candidates`` can filter them out: a ``/scan NVDA`` must never displace the
    whole recommendations list with one name. Display-only data; nothing reads this back
    into a gate, score, or sizing decision.
    """

    __tablename__ = "buy_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iv_rank: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_flag: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    technical_regime: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rationale: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    hv_30: Mapped[float | None] = mapped_column(Float, nullable=True)
    vrp: Mapped[float | None] = mapped_column(Float, nullable=True)
    rsi_14: Mapped[float | None] = mapped_column(Float, nullable=True)
    sma_50: Mapped[float | None] = mapped_column(Float, nullable=True)
    sma_200: Mapped[float | None] = mapped_column(Float, nullable=True)
    next_earnings: Mapped[date | None] = mapped_column(Date, nullable=True)
    dividend_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    est_monthly_cc_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    iv_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    fundamental_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    technical_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class AppCommandRow(Base):
    """An intent queued by the web layer for the trading process to act on.

    The bridge between a web click and a mutation inside the exec process: the API
    inserts a row here (the only table it may write — see ``src/api/commands.py``),
    and ``approval_service``'s command-drain loop applies it. Applying a command —
    mutating ``ApprovalRow``, inserting ``OrderRow``, and marking this row
    ``applied`` — is one transaction in the exec process (spec §4.2).

    ``dedupe_key`` is ``f"{kind}:{target}"`` for idempotent kinds (approve, reject,
    promote, roll_request) and ``NULL`` for kinds that may repeat harmlessly (halt,
    resume, set_autonomy, refresh, universe_add, universe_remove — the latter two
    joined this group in M7 after a stable key let a later remove dedupe to an
    earlier, already-applied command and silently no-op — and ledger_import,
    ledger_annotate, ledger_ca_reviewed, which joined in Task 8: an import is an
    idempotent upsert and an annotation is last-write-wins, so a dedupe key would only
    ever reject a legitimate second request). A NULL key never collides.

    Uniqueness on ``dedupe_key`` is enforced at the DB level by
    ``uq_app_commands_dedupe_key_pending`` — a partial index (``src/storage/db.py``'s
    ``_PARTIAL_INDEXES``, same shape as ``orders``' ``uq_orders_active_candidate``) scoped to
    ``status = 'pending'``, not a plain column constraint. ``promote``/``roll_request`` key on
    a target (``candidate_id`` / ``position_symbol``) that outlives one approval cycle, so a
    global unique constraint permanently blocked a fresh request once the first had already
    been applied — the exact defect STATUS.md's "Remaining known issues" described. See
    ``storage.app_commands.enqueue_command`` and ``db._ensure_app_commands_pending_only_dedupe``
    (the one-time rebuild that drops the old global constraint from a pre-existing table).
    """

    __tablename__ = "app_commands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    payload: Mapped[dict] = mapped_column(JSON)  # the intent's arguments
    dedupe_key: Mapped[str | None] = mapped_column(String(96), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    confirm_token: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CampaignRow(Base):
    """One wheel-strategy campaign — links all legs (CSP→assignment→CC→roll→close) under one P&L thread.

    A campaign groups every option position opened on a symbol since the first entry. Each fill
    (SELL = credit entry, BUY = debit close/roll) is aggregated into total_premium_collected,
    total_debit_paid, and net_premium so the operator can see cumulative income per symbol
    across a multi-leg wheel cycle. adjusted_cost_basis tracks stock cost after assignment.

    **`total_premium_collected`, `total_debit_paid`, and `net_premium` are gross of
    commissions.** `_rollup` (`src/storage/campaigns.py`) sums `avg_price * filled_qty * 100`
    per fill and never reads `FillRow.commission` — it is deliberately not subtracted. This is
    pinned by `tests/test_campaign_rollup_semantics.py` so it cannot silently drift; netting
    commissions into these fields would be a deliberate trading-behaviour change, not a bug fix.
    `src/reporting/legs.py` (from M4) reports the same underlying trades net of
    commissions, matching its `classify_outcome`'s `credit - debit -
    commissions` — so a campaign's `net_premium` and the net P&L of its legs differ by exactly
    the commission total; readers comparing the two must account for that gap explicitly.
    """

    __tablename__ = "campaigns"
    __table_args__ = (UniqueConstraint("campaign_id", name="uq_campaigns_campaign_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(10), default="open")  # "open" | "closed"
    opened_date: Mapped[date] = mapped_column(Date)
    closed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # JSON list of candidate_ids in leg order (earliest first).
    leg_candidate_ids: Mapped[list] = mapped_column(JSON, default=list)
    # Rolled-up financials — recomputed from FillRow on every attach (C6).
    total_premium_collected: Mapped[float] = mapped_column(Float, default=0.0)
    total_debit_paid: Mapped[float] = mapped_column(Float, default=0.0)
    net_premium: Mapped[float] = mapped_column(Float, default=0.0)
    # Assignment tracking.
    assigned: Mapped[bool] = mapped_column(Boolean, default=False)
    # Per-share stock cost after assignment: assignment_price − premium_collected/contracts/100.
    adjusted_cost_basis: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Realized P&L on the stock leg when shares are subsequently sold (CC assigned away).
    realized_stock_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class UniverseOverrideRow(Base):
    """An operator's manual add/remove of a symbol in the `would_own`/`watchlist` universe lists.

    Layered on top of `config/universe.yaml` rather than replacing it — the YAML stays the base
    list, this table holds only the deltas an operator has made through the web UI (consumed by
    `src/common/universe.py`, M7 Task 7.2). One row per `(symbol, list_name)`
    (`uq_universe_overrides_symbol_list`): `set_override` upserts, so a later override for the
    same pair replaces the earlier one in place — an add followed by a remove is one row with
    `action="remove"`, never two rows to reconcile at read time. `symbol` is upper-cased at write
    time (`src/storage/universe_overrides.py`) so `nvda` and `NVDA` collide into the same row.
    """

    __tablename__ = "universe_overrides"
    __table_args__ = (
        UniqueConstraint("symbol", "list_name", name="uq_universe_overrides_symbol_list"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    list_name: Mapped[str] = mapped_column(String(16))  # "would_own" | "watchlist" — nothing else
    action: Mapped[str] = mapped_column(String(8))  # "add" | "remove"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    created_by: Mapped[str] = mapped_column(String(64))  # user id; the audit trail


# --------------------------------------------------------------------------- #
# Trade ledger — whole-account broker truth (docs/superpowers/specs/2026-10-04-trade-ledger-design.md).
# Written only by src/ledger/ingest.py and src/ledger/annotations.py; read by
# src/reporting/trade_ledger.py. Never read by the engine, execution, or strategies.
# --------------------------------------------------------------------------- #
class BrokerExecutionRow(Base):
    """One IBKR execution (``source_kind="exec"``) or one order-level statement row (``"order"``).

    ``superseded_by`` is set on a row whose twin from a higher-priority feed exists (spec R2);
    builders ignore superseded rows. ``trade_time`` is naive UTC; ``trade_date`` is the
    US/Eastern date.
    """

    __tablename__ = "broker_executions"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_broker_executions_dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedupe_key: Mapped[str] = mapped_column(String(96))
    source_kind: Mapped[str] = mapped_column(String(8))  # "exec" | "order"
    source: Mapped[str] = mapped_column(String(8))  # "csv" | "flex" | "live"
    exec_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    perm_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ib_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    account: Mapped[str | None] = mapped_column(String(32), nullable=True)
    trade_time: Mapped[datetime] = mapped_column(DateTime)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    contract_ident: Mapped[str] = mapped_column(String(80), index=True)
    underlying: Mapped[str] = mapped_column(String(24), index=True)
    sec_type: Mapped[str] = mapped_column(String(4))
    right: Mapped[str | None] = mapped_column(String(1), nullable=True)
    strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    currency: Mapped[str] = mapped_column(String(3))
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    proceeds: Mapped[float] = mapped_column(Float)
    commission: Mapped[float] = mapped_column(Float, default=0.0)
    codes: Mapped[str] = mapped_column(String(32), default="")
    ibkr_realized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    occurrence_idx: Mapped[int] = mapped_column(Integer, default=0)
    superseded_by: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # "system" | "manual" | "spreads" | "value" (an orderRef of "value:<id>", spec §9.2) | "les"
    # (an "les:<id>" ref, risk-envelope Task 32a) | "hedge" ("hedge:<id>" or XND, Task 33)
    book: Mapped[str] = mapped_column(String(8), default="manual")
    order_ref: Mapped[str | None] = mapped_column(String(48), nullable=True)
    import_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class BrokerCashEventRow(Base):
    """Dividend, withholding, deposit/withdrawal, fee or interest cash line."""

    __tablename__ = "broker_cash_events"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_broker_cash_events_dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedupe_key: Mapped[str] = mapped_column(String(96))
    event_type: Mapped[str] = mapped_column(String(12))
    event_date: Mapped[date] = mapped_column(Date, index=True)
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text, default="")
    underlying: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(8))
    import_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class BrokerCorporateActionRow(Base):
    """Stored and flagged for human review — never auto-applied to cost basis (spec §3)."""

    __tablename__ = "broker_corporate_actions"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_broker_corporate_actions_dedupe_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedupe_key: Mapped[str] = mapped_column(String(96))
    event_date: Mapped[date] = mapped_column(Date)
    underlying: Mapped[str | None] = mapped_column(String(24), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    proceeds: Mapped[float] = mapped_column(Float, default=0.0)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(8))
    import_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class FxRateRow(Base):
    """USD per 1 unit of ``currency`` on ``rate_date`` (from Forex trades / Flex ConversionRates)."""

    __tablename__ = "fx_rates"
    __table_args__ = (UniqueConstraint("rate_date", "currency", name="uq_fx_rates_date_currency"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rate_date: Mapped[date] = mapped_column(Date, index=True)
    currency: Mapped[str] = mapped_column(String(3))
    usd_rate: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(8))


class LedgerImportRunRow(Base):
    """One ingest call — its source, outcome, counts and (capped) parse errors."""

    __tablename__ = "ledger_import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str | None] = mapped_column(String(200), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(8), default="running")
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)


class TradeAnnotationRow(Base):
    """Operator edits, keyed by the opening order's source-independent ``order_key`` (R3)."""

    __tablename__ = "trade_annotations"
    __table_args__ = (UniqueConstraint("order_key", name="uq_trade_annotations_order_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_key: Mapped[str] = mapped_column(String(16))
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    outcome_override: Mapped[str | None] = mapped_column(String(16), nullable=True)
    exclude_from_stats: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class RunBoundaryRow(Base):
    """One run boundary (Mastermind spec §6A P9; Run 2 foundations Task 1): the moment run
    ``run`` starts, in UTC, and the account's net liquidation then. Written only by
    ``src/storage/run_boundary.py::mark_boundary`` (``python -m scripts.run_boundary mark``);
    every Run 2 report reads it. Runs and times strictly increase together."""

    __tablename__ = "run_boundaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run: Mapped[int] = mapped_column(Integer, unique=True)
    boundary_at: Mapped[datetime] = mapped_column(DateTime)  # naive UTC
    boundary_date: Mapped[date] = mapped_column(Date)  # the ET session date of boundary_at
    nlv_usd: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class RollAnswerRow(Base):
    """The monitor's records about one short option (Mastermind B1 Task 5, ruling R-B2). Kind
    ``mark``: its live spot, option mid, delta and IV and the roll trigger's state, written at most
    once per ``claude.facts.roll_mark_minutes`` per short in RTH. Kind ``decision``: what
    ``evaluate_roll`` answered (action, reason, detail), ``source`` ``policy`` (the live path, with
    the approval it queued) or ``dry_run`` (the same decision, nothing queued). Written only by
    ``src/storage/roll_answers.py``, from the monitor; read by the BOOK fact block. Nothing on the
    trading path reads a row back to decide anything."""

    __tablename__ = "roll_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    kind: Mapped[str] = mapped_column(String(8))  # "mark" | "decision"
    position_symbol: Mapped[str] = mapped_column(String(32), index=True)
    con_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    spot: Mapped[float | None] = mapped_column(Float, nullable=True)
    mid: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    trigger_state: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str | None] = mapped_column(String(8), nullable=True)  # policy | dry_run
    approval_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ReviewOutcomeRow(Base):
    """One Claude review call and what came of it (Mastermind B1 Task 16, R-E5 and R-F6): kind
    ``review`` (a candidate review, ``ref`` = the scan's run id) or ``roll`` (a roll review,
    ``ref`` = the position symbol), the stamp that makes a measurement window (model, effort, the
    prompt module's hash, the fact layer's context version, backend), the cause when no review came
    back (``error``), how many reviews were asked for and returned, the fact snapshot the prompt
    showed (``facts``: ``{id: text}``) with its size, and what grounding removed. Written only by
    ``src/storage/review_outcomes.py`` from the scan and the monitor; nothing on the trading path
    reads a row back to decide anything."""

    __tablename__ = "review_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    kind: Mapped[str] = mapped_column(String(8), index=True)  # "review" | "roll"
    ref: Mapped[str] = mapped_column(String(64), index=True)
    backend: Mapped[str | None] = mapped_column(String(8), nullable=True)
    model: Mapped[str] = mapped_column(String(64))
    effort: Mapped[str] = mapped_column(String(12))
    prompt_version: Mapped[str] = mapped_column(String(16))
    prompt_hash: Mapped[str] = mapped_column(String(12))
    context_version: Mapped[str] = mapped_column(String(12))
    error: Mapped[str | None] = mapped_column(String(20), nullable=True)
    n_requested: Mapped[int] = mapped_column(Integer, default=0)
    n_returned: Mapped[int] = mapped_column(Integer, default=0)
    fact_tokens: Mapped[int] = mapped_column(Integer, default=0)
    facts: Mapped[dict] = mapped_column(JSON, default=dict)
    ungrounded: Mapped[int] = mapped_column(Integer, default=0)
    invalid_ids: Mapped[int] = mapped_column(Integer, default=0)
    # Mastermind B2 (R-D1): True shown today's plan, False not shown although one existed (held
    # out, or the local reviewer), None no plan (and every roll review).
    plan_shown: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    plan_brief_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RollReviewRow(Base):
    """One structured, grounded roll review beside the decision it reviewed (Mastermind B1 Task 16,
    R-E3): the policy's action, Claude's recommendation and its family, the stance Claude stated
    (if any) and the one Python derived from the recommendation (``stance_mismatch`` when they
    differ), the valid evidence ids and the grounded rationale and risks. Written only by
    ``src/storage/roll_reviews.py`` from the monitor; a record, never a gate."""

    __tablename__ = "roll_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    position_symbol: Mapped[str] = mapped_column(String(32), index=True)
    con_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    answer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # roll_answers.id
    outcome_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # review_outcomes.id
    policy_action: Mapped[str] = mapped_column(String(20))
    recommendation: Mapped[str] = mapped_column(String(40))
    family: Mapped[str] = mapped_column(String(8))  # roll | close | hold
    stated_stance: Mapped[str | None] = mapped_column(String(8), nullable=True)
    derived_stance: Mapped[str] = mapped_column(String(8))
    stance_mismatch: Mapped[bool] = mapped_column(Boolean, default=False)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    rationale: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[str] = mapped_column(Text, default="")
    backend: Mapped[str | None] = mapped_column(String(8), nullable=True)


class X1ProposalRow(Base):
    """One of Claude's tap-only roll-review proposals (Mastermind B1 Task 17, R-E4): its roll
    review disagreed with the roll policy and said ``close`` or ``hold`` (let it assign). ``shown``
    says whether the card carried it (a close proposal adds a button, a hold one a line);
    ``suppressed`` says why not (``cap``, ``no_tap``, ``roll_queued``, ``ungrounded``, ``ollama``). ``tapped_at`` and
    ``result`` are the human's tap on the close button and what the existing close path did. Written
    only by ``src/storage/x1_proposals.py``; the measurement values every proposal, tapped or not."""

    __tablename__ = "x1_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET session date
    position_symbol: Mapped[str] = mapped_column(String(32), index=True)
    con_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # roll_reviews.id
    policy_action: Mapped[str] = mapped_column(String(20))
    proposal: Mapped[str] = mapped_column(String(8))  # "close" | "hold"
    shown: Mapped[bool] = mapped_column(Boolean, default=False)
    suppressed: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tapped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # naive UTC
    # filled | partial | working | failed | skipped | not_open | no_quote | roll_pending
    result: Mapped[str | None] = mapped_column(String(20), nullable=True)


class DecisionEpisodeRow(Base):
    """One decision episode (Mastermind B1 Task 20, spec §11.2, ruling R-F1): a point where Python
    decided and a menu of items could have been picked instead. ``kind`` is ``entry`` (a
    gate-passed cash-secured put of the verdict ledger; menu ``"0"``..``"B"`` contracts), ``roll``
    (a short's first policy decision of the ET day; menu ``policy`` / ``close`` / ``hold`` and
    ``roll`` when the policy rolled), ``blocked`` (a non-Claude ``sizing_actions`` row),
    ``repair`` (a ``repair_proposals`` row) or ``plan`` (Mastermind B2: an auto-opened put with the
    plan's cap as its pick; menu as ``entry``). ``episode_key`` is ``<kind>:<ref>:<ET day>``, so a
    re-run of the EOD records nothing twice. ``baseline`` / ``claude_pick`` / ``dumb_pick`` /
    ``skip_pick`` are menu items (``claude_pick`` is null with a ``missing_cause`` when no valid
    CLI pick exists); ``inputs`` is what the valuation needs, ``window`` the model, effort, prompt
    hash, context version and pre-registration version the pick belongs to, ``menu`` the items'
    ``[rules, expiry]`` dollars (null until resolved) and ``ru`` the baseline item's
    risk-unit-days. Written only by ``src/claude/eval/episodes.py`` from the EOD run; nothing on
    the trading path reads a row back."""

    __tablename__ = "decision_episodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    episode_key: Mapped[str] = mapped_column(String(120), unique=True)
    # entry | roll | blocked | repair | plan
    kind: Mapped[str] = mapped_column(String(8), index=True)
    run: Mapped[int] = mapped_column(Integer)
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET day
    cluster: Mapped[str] = mapped_column(String(40))  # entries: the ET day; rolls: the short
    underlying: Mapped[str] = mapped_column(String(16))
    ref: Mapped[str] = mapped_column(String(64))
    baseline: Mapped[str] = mapped_column(String(16))
    claude_pick: Mapped[str | None] = mapped_column(String(16), nullable=True)
    dumb_pick: Mapped[str] = mapped_column(String(16))
    skip_pick: Mapped[str] = mapped_column(String(16))
    size: Mapped[int] = mapped_column(Integer, default=0)
    missing_cause: Mapped[str | None] = mapped_column(String(16), nullable=True)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    window: Mapped[dict] = mapped_column(JSON, default=dict)
    menu: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ru: Mapped[float | None] = mapped_column(Float, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # naive UTC


class ClaimAuditSampleRow(Base):
    """One review drawn for the blinded claim audit (Mastermind B1 Task 25, R-H1): the ISO week it
    was drawn for (``"2026-W48"``), the ``review_outcomes`` row it is (the unblinding key: the
    packet shows neither the stamp nor this id) and the packet file written for the human auditor.
    Unique per (week, outcome). Written only by ``src/storage/claim_audits.py``; a record for a
    human, never read by a gate, a weight or a size."""

    __tablename__ = "claim_audit_samples"
    __table_args__ = (UniqueConstraint("week", "outcome_id", name="uq_claim_audit_week_outcome"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week: Mapped[str] = mapped_column(String(10), index=True)
    outcome_id: Mapped[int] = mapped_column(Integer)  # review_outcomes.id
    packet_path: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC


class ClaimAuditItemRow(Base):
    """One judged claim of a sampled review (Mastermind B1 Task 26, R-H2): the claim, the fact ids
    it was checked against, the verdict (``supported`` / ``hallucinated`` / ``overstated`` /
    ``understated`` / ``judgment`` / ``unverifiable``), the auditor's note and who judged it.
    Written only by ``src/storage/claim_audits.py``."""

    __tablename__ = "claim_audit_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_id: Mapped[int] = mapped_column(Integer, index=True)  # claim_audit_samples.id
    n: Mapped[int] = mapped_column(Integer)
    claim: Mapped[str] = mapped_column(Text)
    fact_ids: Mapped[list] = mapped_column(JSON, default=list)
    verdict: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text, default="")
    auditor: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC


class MandateDayRow(Base):
    """The R6 mandate state as the EOD run stored it for one session (Run 2 foundations Task
    13): ``state`` is ``in`` / ``breach`` / ``unmeasured``, ``leg`` the breached leg, ``payload``
    the whole ``MandateState``. One row per ET day (the EOD upserts); the P7 stabilisation gate
    and the scoreboard's streak read it. A record for a human and an alert, never a gate input
    except the P7 gate's own read (Task 18)."""

    __tablename__ = "mandate_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    state: Mapped[str] = mapped_column(String(12))
    leg: Mapped[str | None] = mapped_column(String(12), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CanaryDayRow(Base):
    """One session's gate canaries as the EOD run stored them (Run 2 foundations Task 16): ``outcome``
    is ``pass`` or ``fail`` (R-D2: a failed or unmeasured canary fails the session), ``results`` the
    per-canary list (name, outcome, expected, got). One row per ET day (the EOD upserts). Read by the
    P7 stabilisation gate (Task 18) and the activation ledger (Task 17); a record, never an input to
    a limit."""

    __tablename__ = "canary_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    outcome: Mapped[str] = mapped_column(String(8))
    results: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ActivationSignalRow(Base):
    """One activation-ledger item whose live signal has been seen (Run 2 foundations Task 17, P3 c):
    ``first_seen`` is the first ET day the signal was observed and is never moved, ``last_seen`` the
    latest evaluation that still saw it, ``detail`` what was seen (or a manual item's note). Written
    only by ``src/storage/activation.py``; a record for a human and the EOD line, never a gate input."""

    __tablename__ = "activation_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    item_id: Mapped[str] = mapped_column(String(48), unique=True)
    first_seen: Mapped[date] = mapped_column(Date)
    last_seen: Mapped[date] = mapped_column(Date)
    detail: Mapped[str] = mapped_column(Text, default="")


class StabilisationDayRow(Base):
    """The P7 stabilisation gate as the EOD run computed it for one session (Run 2 foundations Tasks
    17-18, R-D4): ``open`` and the reason codes that shut it, with the inputs it read, as JSON. One row
    per ET day (the EOD upserts). ``gate_open()`` in ``src/storage/stabilisation.py`` reads the newest
    row, and treats a missing, unreadable or stale (over 4 days old) one as shut."""

    __tablename__ = "stabilisation_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    open: Mapped[bool] = mapped_column(Boolean, default=False)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class DiscretionaryIntentRow(Base):
    """One operator ``/buy`` or ``/sell`` request (Run 2 foundations Task 21; rulings R-E1 to R-E3).

    ``pending`` until it is sent, refused (a gate said no), cancelled (the Cancel tap) or expired
    (ten minutes), after which it can never be sent. ``numbers`` is the decision-time measurement
    (S10, S20, U_ew, T20 and L(t) before and after, the budget used before and after), ``reason``
    the typed reason over the budget, ``order_ref`` the ``manual:<id>`` the order carries and
    ``result`` what the stock order did. Written only by ``src/storage/discretionary.py``; the
    API reads it and writes nothing."""

    __tablename__ = "discretionary_intents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    side: Mapped[str] = mapped_column(String(4))  # BUY | SELL
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    requested_by: Mapped[str] = mapped_column(String(12), default="telegram")  # telegram | web
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    numbers: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    order_ref: Mapped[str | None] = mapped_column(String(48), nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)


class PlanCapRecordRow(Base):
    """The plan input's availability log (Mastermind B2 Task 6; spec §10.1, D1): one row per
    auto-opened cash-secured put the sender considered (``phase="queue"``) and per send-time
    re-read of the plan (``phase="send"``). ``plan_stance`` / ``plan_cap`` / ``brief_id`` are
    today's CLI plan item for the name (null: no plan item; ``plan_state`` says whether the day
    had a plan at all), ``plan_room`` the cap less what the name already opened today,
    ``review_cut`` what the review alone gives, ``with_plan`` what both give
    (``min(det, review, plan)``), ``plan_attr`` / ``review_attr`` the contracts each input takes,
    plan first and the review on the remainder, and ``applied`` whether the plan's part changed
    what was queued or sent (the ``plan_cap`` rung above R0). Written only by
    ``src/storage/plan_caps.py``; nothing on the trading path reads a row back."""

    __tablename__ = "plan_cap_records"
    __table_args__ = (
        UniqueConstraint("candidate_id", "phase", "day", name="uq_plan_cap_records_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET session
    phase: Mapped[str] = mapped_column(String(8))  # queue | send
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    underlying: Mapped[str] = mapped_column(String(16), index=True)
    deterministic: Mapped[int] = mapped_column(Integer)
    plan_state: Mapped[str] = mapped_column(String(8))  # plan | none (no CLI plan item today)
    plan_stance: Mapped[str | None] = mapped_column(String(8), nullable=True)
    plan_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    plan_room: Mapped[int | None] = mapped_column(Integer, nullable=True)
    brief_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_backend: Mapped[str | None] = mapped_column(String(8), nullable=True)
    review_cut: Mapped[int] = mapped_column(Integer)
    with_plan: Mapped[int] = mapped_column(Integer)
    plan_attr: Mapped[int] = mapped_column(Integer, default=0)
    review_attr: Mapped[int] = mapped_column(Integer, default=0)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    why: Mapped[str | None] = mapped_column(String(24), nullable=True)


class MastermindTriggerRow(Base):
    """One intraday trigger for the Mastermind (Mastermind B2 Task 11; spec §9.1, §12; plan R-C6),
    recorded by the approval service's intraday loop: a regime change, a breaker, an index shock or
    a held name's large move. ``names`` is the trigger's subject (the index, the held name,
    nothing for a breaker) and ``key`` those names sorted and joined by commas, followed for a
    regime move by ``:`` and the label moved to: one row per (kind, key, ET day). Written only by ``src/storage/mastermind_triggers.py``; read by the amendment
    poll and, while the plan input applies, by the sender's pause. Nothing sizes, prices or places
    an order from it."""

    __tablename__ = "mastermind_triggers"
    __table_args__ = (
        UniqueConstraint("kind", "key", "day", name="uq_mastermind_triggers_kind_key_day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)  # naive UTC
    day: Mapped[date] = mapped_column(Date, index=True)  # the ET session
    kind: Mapped[str] = mapped_column(String(16))  # regime | breaker | index_shock | name_move
    names: Mapped[list] = mapped_column(JSON, default=list)
    key: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text, default="")


class HedgeHpMenuRow(Base):
    """One session's menu for Claude's paper put budget, HP (Mastermind B2 Task 20; spec §10.7):
    what ``src/hedge/hp_menu.py`` built from the day's last capture, for the session Python would
    send in (``send_day``). ``items`` is the JSON list of the lettered items (``letter``,
    ``item_key``, ``kind``, ``expiry``, ``dte``, ``legs``, ``debit``, ``contracts``, ``cost``,
    ``payoff_per_dollar``); an empty list is a menu with no item that fits a unit. ``unit_usd`` is
    the unit the contract counts were set from. Written by ``src/hedge/store.py`` only; the
    Mastermind reads it through ``src/common/hedge_view.py`` and answers with a letter of it."""

    __tablename__ = "hedge_hp_menus"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    session_date: Mapped[date] = mapped_column(Date, index=True)  # the ET session captured
    send_day: Mapped[date] = mapped_column(Date, index=True)  # the session HP would send in
    instrument: Mapped[str] = mapped_column(String(8))
    spot: Mapped[float] = mapped_column(Float)
    unit_usd: Mapped[float] = mapped_column(Float)
    items: Mapped[list] = mapped_column(JSON, default=list)


class HedgeHpDecisionRow(Base):
    """One HP decision (Mastermind B2 Task 20; spec §10.7, §11.12): the letter Python read for a
    menu and what it did with it. ``status`` is ``sent`` (an order went out), ``shadow`` (the P7
    gate or HP's own record-only state kept it from sending: the letter is valued in shadow),
    ``no_buy`` (the letter was ``N``), ``refused`` (a re-quote, the count or the gate said no) or
    ``error``. ``reasons`` are the gate's or the cycle's codes; ``hedge_id`` and ``order_id`` name
    the position and order of a sent buy. Written by ``src/hedge/store.py`` only."""

    __tablename__ = "hedge_hp_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    session_date: Mapped[date] = mapped_column(Date, index=True)  # the ET session decided in
    menu_id: Mapped[int] = mapped_column(Integer, index=True)
    letter: Mapped[str] = mapped_column(String(1))
    status: Mapped[str] = mapped_column(String(8))  # sent | shadow | no_buy | refused | error
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    hedge_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contracts: Mapped[int] = mapped_column(Integer, default=0)
    debit: Mapped[float | None] = mapped_column(Float, nullable=True)  # per share, the fresh mid
    unit_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    vix_close: Mapped[float | None] = mapped_column(Float, nullable=True)
