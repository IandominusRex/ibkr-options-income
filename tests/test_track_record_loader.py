"""Mastermind B1 Task 12: the TRACK RECORD block's loader (reads the trading DB, writes nothing)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.common.fact_types import DAILY, is_stale, render_block
from src.common.fact_types import tokens as text_tokens
from src.common.scoreboard_types import MandateState
from src.reporting import run_record, track_record
from src.reporting.scoreboard import Scoreboard
from src.reporting.track_record import build_track_block, class_of
from src.storage import run_boundary
from src.storage.models import CampaignRow, CandidateRow, FillRow, SizingActionRow

NOW = datetime(2026, 11, 25, 15, 0, tzinfo=UTC)  # Wed 10:00 ET; the last close was Tue 21:00Z
BOUNDARY_AT = datetime(2026, 11, 18, 18, 53, 54, tzinfo=UTC)  # a Wednesday, Run 2's start
OPEN = datetime(2026, 11, 19, 15, 0)  # naive UTC, as every stored fill is
CLOSE = datetime(2026, 11, 20, 16, 0)
RUN1 = "Run 1 (Jun 22 - Nov 18, 2026), pre-envelope rules, closed: -25.2% vs benchmark -6.5%"


def _board(**kw) -> Scoreboard:  # noqa: ANN003
    base = dict(
        run=2,
        start=date(2026, 11, 18),
        today=date(2026, 11, 25),
        return_pct=0.4,
        bench_return_pct=0.9,
        excess_pct=-0.5,
        drawdown_pct=1.2,
        bench_drawdown_pct=0.8,
        mandate=MandateState("in", None, None, None, 1.2, 0.8),
        beta20=0.35,
    )
    base.update(kw)
    return Scoreboard(**base)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _record(db, monkeypatch) -> None:  # noqa: ANN001
    """Run 2 marked, the scoreboard and the Run 1 record replaced by plain values."""
    run_boundary.mark_boundary(2, BOUNDARY_AT, 588_867.0, "Run 1 liquidated")
    monkeypatch.setattr(track_record, "build_scoreboard", lambda today: _board())
    monkeypatch.setattr(run_record, "run1_line", lambda *a, **k: (RUN1, None))


def _legs(
    db,  # noqa: ANN001
    symbol: str,
    outcomes: list[tuple[float, float, str | None]],
    *,
    prefix: str | None = None,
    opened: datetime = OPEN,
    closed: datetime = CLOSE,
    regime: str | None = "normal",
    right: str = "P",
    strategy: str = "cash_secured_put",
) -> None:
    """One closed leg per ``(credit $, debit $, close reason)``: net P&L = credit - debit."""
    prefix = prefix or f"{symbol}-{regime}-{right}-{opened:%m%d}"
    with db() as s:
        for i, (credit, debit, reason) in enumerate(outcomes):
            cid = f"{prefix}-{i}"
            s.add(
                CandidateRow(
                    candidate_id=cid,
                    run_id="r",
                    strategy=strategy,
                    underlying=symbol,
                    right=right,
                    strike=100.0,
                    expiry=date(2026, 12, 18),
                    payload={"sizing": {"regime": regime}} if regime else {},
                )
            )
            s.add(
                FillRow(
                    order_id=1,
                    candidate_id=cid,
                    action="SELL",
                    filled_qty=1,
                    avg_price=credit / 100,
                    commission=0.0,
                    filled_at=opened,
                )
            )
            s.add(
                FillRow(
                    order_id=1,
                    candidate_id=cid,
                    action="BUY",
                    filled_qty=1,
                    avg_price=debit / 100,
                    commission=0.0,
                    close_reason=reason,
                    filled_at=closed,
                )
            )


def _action(
    db,  # noqa: ANN001
    *,
    rules: float | None,
    expiry: float | None,
    kind: str = "regime_ceiling",
    resolved: bool = True,
    created: datetime = datetime(2026, 11, 20, 15, 0),
    underlying: str = "NVDA",
    regime: str = "normal",
    right: str = "P",
    key: str = "k1",
) -> None:
    with db() as s:
        s.add(
            SizingActionRow(
                candidate_id=key,
                underlying=underlying,
                strategy="cash_secured_put" if right == "P" else "covered_call",
                right=right,
                strike=100.0,
                expiry=date(2026, 12, 18),
                premium=1.0,
                kind=kind,
                regime=regime,
                deterministic_contracts=10,
                sent_contracts=3,
                reason="x",
                action_day=created.date(),
                record_key=key,
                created_at=created,
                shadow_pnl_rules=rules,
                shadow_pnl_expiry=expiry,
                resolved_at=created + timedelta(days=5) if resolved else None,
            )
        )


def _texts(block) -> list[str]:  # noqa: ANN001
    return [f.text for f in block.facts]


def test_summary_lines_come_first(db) -> None:  # noqa: ANN001
    _legs(
        db,
        "NVDA",
        [(100, 40, "profit_take"), (100, 250, "loss_exit")],
    )
    _legs(db, "AMD", [(100, 40, "roll")])
    _action(db, rules=120.0, expiry=80.0)

    block = build_track_block(NOW, [])

    assert [f.key for f in block.facts] == [
        "track.account",
        "track.trades",
        "track.sizing",
        "track.run1",
    ]
    assert _texts(block) == [
        "Run 2 since 2026-11-18: account +0.4% vs benchmark +0.9% (excess -0.5 pts); beta20 0.35 "
        "beta60 n/a; drawdown 1.2% vs benchmark 0.8%; mandate in",
        "system trades closed this run: n=3, win 67%, avg -$10, loss exits 1, assigned 0, rolled 1",
        "sizing limits this run: 1 resolved actions withheld $120 (rules) / $80 (expiry)",
        RUN1,
    ]
    assert (block.name, block.prefix, block.max_age) == ("TRACK RECORD", "TR", DAILY)
    assert render_block(block, NOW).splitlines()[1].startswith("TR1 Run 2 since 2026-11-18")


def test_the_trades_line_reads_zero_closed_trades_as_n_a(db) -> None:  # noqa: ANN001
    block = build_track_block(NOW, [])
    assert _texts(block)[1] == (
        "system trades closed this run: n=0, win n/a, avg n/a, loss exits 0, assigned 0, rolled 0"
    )
    assert _texts(block)[2] == "sizing limits this run: 0 resolved actions"


def test_claude_cut_rows_are_not_counted(db) -> None:  # noqa: ANN001
    _action(db, rules=120.0, expiry=80.0, key="a")
    base = _texts(build_track_block(NOW, []))[2]
    assert base == "sizing limits this run: 1 resolved actions withheld $120 (rules) / $80 (expiry)"

    _action(db, rules=500.0, expiry=500.0, kind="claude_cut", key="b")
    _action(db, rules=300.0, expiry=300.0, kind="claude_cut_unapplied", key="c")
    assert _texts(build_track_block(NOW, []))[2] == base

    # an unresolved action, and one from before the run began, leave it unchanged too
    _action(db, rules=None, expiry=None, resolved=False, key="d")
    _action(db, rules=900.0, expiry=900.0, created=datetime(2026, 11, 10, 15, 0), key="e")
    assert _texts(build_track_block(NOW, []))[2] == base


def test_run1_legs_are_never_cells(db) -> None:  # noqa: ANN001
    # twelve Run 1 trades, one of them opened on the boundary day before the boundary instant and
    # one opened before it but closed after it: none belongs to Run 2
    run1 = datetime(2026, 10, 1, 15, 0)
    _legs(db, "NVDA", [(100, 40, None)] * 10, prefix="r1a", opened=run1, closed=run1)
    _legs(db, "NVDA", [(100, 40, None)], prefix="r1b", opened=datetime(2026, 11, 18, 10, 0))
    _legs(db, "NVDA", [(100, 40, None)], prefix="r1c", opened=datetime(2026, 11, 17, 15, 0))
    _legs(db, "NVDA", [(100, 40, None)] * 3, prefix="r2")

    block = build_track_block(NOW, ["NVDA"])

    assert "n=3," in _texts(block)[1]
    assert not any(t.startswith("NVDA ") or t.startswith("class:") for t in _texts(block))
    assert "2 cell(s) under n=10 not shown" in block.note  # NVDA and its class, n=3 each


def test_a_cell_needs_ten_closed_trades(db) -> None:  # noqa: ANN001
    _legs(db, "NVDA", [(100, 40, None)] * 9)
    block = build_track_block(NOW, ["NVDA"])
    assert not any(t.startswith("NVDA ") for t in _texts(block))

    _legs(db, "NVDA", [(100, 40, "profit_take")], prefix="tenth")
    block = build_track_block(NOW, ["NVDA"])
    cells = [f for f in block.facts if f.key.startswith("track.cell.")]
    assert [f.key for f in cells] == [
        "track.cell.NVDA.csp.normal",
        "track.cell.class:tech_linked.csp.normal",
    ]
    assert cells[0].text.startswith("NVDA csp in normal: n=10, win 100% (95% 72%-100%), avg $60")
    assert 10.0 in cells[0].values and 100.0 in cells[0].values  # every number it shows


def test_cells_split_by_strategy_and_regime_and_name_what_is_unknown(db) -> None:  # noqa: ANN001
    _legs(db, "NVDA", [(100, 40, None)] * 10, regime="cautious")
    _legs(db, "NVDA", [(100, 40, None)] * 10, regime=None, prefix="nosizing")
    _legs(
        db,
        "NVDA",
        [(100, 40, None)] * 10,
        regime=None,
        right="C",
        strategy="covered_call",
        prefix="cc",
    )
    block = build_track_block(NOW, ["nvda"])  # a symbol is matched upper-cased
    keys = [f.key for f in block.facts if f.key.startswith("track.cell.NVDA")]
    assert sorted(keys) == [
        "track.cell.NVDA.cc.unknown",
        "track.cell.NVDA.csp.cautious",
        "track.cell.NVDA.csp.unknown",
    ]


def test_a_name_is_matched_by_its_class(db) -> None:  # noqa: ANN001
    assert class_of("TQQQ") == "class:leveraged"
    assert class_of("QQQ") == "class:index"  # also tech-linked: the earlier class wins
    assert class_of("nvda") == "class:tech_linked"
    assert class_of("JPM") == "class:other"

    _legs(db, "TQQQ", [(100, 40, None)] * 6)
    _legs(db, "SOXL", [(100, 40, None)] * 4)  # another leveraged ETF: the class cell pools both
    texts = _texts(build_track_block(NOW, ["TQQQ"]))
    assert not any(t.startswith("TQQQ ") for t in texts)  # six trades: under ten
    assert any(t.startswith("class:leveraged csp in normal: n=10") for t in texts)
    assert not any(t.startswith("SOXL ") for t in texts)  # a name the call is not about


def test_a_cell_carries_the_sizing_limits_it_withheld(db) -> None:  # noqa: ANN001
    _legs(db, "NVDA", [(100, 40, None)] * 10)
    _action(db, rules=100.0, expiry=40.0, key="a")
    _action(db, rules=50.0, expiry=10.0, key="b")
    _action(db, rules=70.0, expiry=70.0, key="c", regime="stressed")  # another cell's
    _action(db, rules=70.0, expiry=70.0, key="d", kind="claude_cut")  # never counted
    cell = next(
        f for f in build_track_block(NOW, ["NVDA"]).facts if f.key.endswith("NVDA.csp.normal")
    )
    assert cell.text.endswith("sizing limits withheld $150 (rules) / $50 (expiry)")


def test_an_assigned_leg_is_counted_as_assigned(db) -> None:  # noqa: ANN001
    # a short that expired past its date inside a campaign flagged assigned
    with db() as s:
        s.add(
            CandidateRow(
                candidate_id="asg",
                run_id="r",
                strategy="cash_secured_put",
                underlying="JPM",
                right="P",
                strike=100.0,
                expiry=date(2026, 11, 20),
                payload={},
            )
        )
        s.add(
            FillRow(
                order_id=1,
                candidate_id="asg",
                action="SELL",
                filled_qty=1,
                avg_price=1.0,
                commission=0.0,
                filled_at=OPEN,
            )
        )
        s.add(
            CampaignRow(
                campaign_id="c-asg",
                symbol="JPM",
                status="open",
                opened_date=OPEN.date(),
                leg_candidate_ids=["asg"],
                payload={},
                assigned=True,
            )
        )
    assert (
        "n=1, win 100%, avg $100, loss exits 0, assigned 1, rolled 0"
        in _texts(build_track_block(NOW, []))[1]
    )


def test_the_block_respects_a_smaller_call_budget(db) -> None:  # noqa: ANN001
    names = [f"N{i:02d}" for i in range(30)]
    for sym in names:
        _legs(db, sym, [(100, 40, None)] * 10)

    full = build_track_block(NOW, names)
    assert full.dropped == 0
    assert text_tokens(render_block(full, NOW)) > 700  # so the smaller budget has to bite

    small = build_track_block(NOW, names, max_tokens=700)
    rendered = render_block(small, NOW)
    assert text_tokens(rendered) <= 700
    assert small.dropped > 0
    assert f"({small.dropped} more left out by the size limit)" in rendered
    assert _texts(small)[:3] == _texts(full)[:3]  # the summary is never the part dropped
    assert rendered.count("\n") + 1 <= track_record.MAX_LINES


def test_the_default_block_stays_inside_forty_lines(db) -> None:  # noqa: ANN001
    names = [f"M{i:02d}" for i in range(60)]
    for sym in names:
        _legs(db, sym, [(100, 40, None)] * 10)
    block = build_track_block(NOW, names)
    rendered = render_block(block, NOW)
    assert rendered.count("\n") + 1 <= track_record.MAX_LINES
    assert text_tokens(rendered) <= track_record.MAX_TOKENS
    assert block.dropped > 0


def test_the_block_is_as_of_the_last_close_and_survives_the_weekend(db) -> None:  # noqa: ANN001
    _legs(db, "NVDA", [(100, 40, None)])
    friday_evening = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
    block = build_track_block(friday_evening, [])
    assert block.as_of == datetime(2026, 11, 20, 21, 0, tzinfo=UTC)  # Friday's 16:00 ET close
    assert block.max_age == DAILY
    assert not is_stale(block, datetime(2026, 11, 23, 14, 30, tzinfo=UTC))  # Monday 09:30 ET
    assert is_stale(block, datetime(2026, 11, 24, 21, 30, tzinfo=UTC))  # a skipped refresh


def test_a_block_built_before_the_first_close_reads_the_session_before(db) -> None:  # noqa: ANN001
    monday_morning = datetime(2026, 11, 23, 14, 30, tzinfo=UTC)
    block = build_track_block(monday_morning, [])
    assert block.as_of == datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
    assert not is_stale(block, monday_morning)


def test_a_later_closing_leg_moves_the_as_of(db) -> None:  # noqa: ANN001
    after_hours = datetime(2026, 11, 24, 22, 0)
    _legs(db, "NVDA", [(100, 40, None)], closed=after_hours)
    assert build_track_block(NOW, []).as_of == datetime(2026, 11, 24, 22, 0, tzinfo=UTC)


def test_no_run_boundary_reads_stale_and_shows_no_fact(db, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(run_boundary, "current", lambda: None)
    block = build_track_block(NOW, ["NVDA"])
    assert block.as_of is None and block.facts == ()
    assert render_block(block, NOW) == "=== TRACK RECORD (STALE since unknown; not shown) ==="


def test_an_unreadable_scoreboard_reads_n_a_and_says_so(db, monkeypatch) -> None:  # noqa: ANN001
    def boom(today: date) -> Scoreboard:
        raise RuntimeError("no benchmark data")

    monkeypatch.setattr(track_record, "build_scoreboard", boom)
    block = build_track_block(NOW, [])
    assert _texts(block)[0].startswith("Run 2 since 2026-11-18: account n/a vs benchmark n/a")
    assert "unavailable: scoreboard" in block.note
