"""Mastermind B1 Tasks 2 and 11: fact blocks and grounding (pure)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from src.common.fact_types import (
    Fact,
    FactBlock,
    fact_ids,
    render_block,
    shown_facts,
    tokens,
    trim,
)
from src.common.grounding import ground_text, level_is_python

NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


def _book(as_of: datetime | None = NOW - timedelta(minutes=2)) -> FactBlock:
    return FactBlock(
        "BOOK",
        "BK",
        (
            Fact("account.nlv", "NLV $588,727", (588_727.0,)),
            Fact("pos.PLTR.prob_otm", "PLTR 150P prob_otm 0.81 [N(d2)]", (150.0, 0.81)),
            Fact("name.PLTR.support", "PLTR support $148.20", (148.20,), level=True),
        ),
        as_of,
        timedelta(minutes=5),
        "portfolio_snapshots",
        dropped=2,
    )


def test_a_fresh_block_renders_ids_in_order_and_says_what_was_dropped() -> None:
    text = render_block(_book(), NOW)
    assert text.splitlines()[0] == ("=== BOOK (as of 2026-11-20 14:58Z; portfolio_snapshots) ===")
    assert "BK1 NLV $588,727" in text and "BK3 PLTR support $148.20" in text
    assert text.endswith("(2 more left out by the size limit)")


def test_a_stale_block_shows_no_fact_and_grounds_nothing() -> None:
    stale = _book(NOW - timedelta(minutes=6))
    assert render_block(stale, NOW) == ("=== BOOK (STALE since 2026-11-20 14:54Z; not shown) ===")
    assert shown_facts([stale], NOW) == {}
    assert "STALE since unknown" in render_block(_book(None), NOW)


def test_a_fresh_block_grounds_its_ids() -> None:
    shown = shown_facts([_book()], NOW)
    assert list(shown) == ["BK1", "BK2", "BK3"] == list(fact_ids(_book()))
    assert shown["BK3"].level is True


def test_trim_drops_from_the_end_and_counts() -> None:
    facts = tuple(Fact(f"k{i}", f"fact {i}") for i in range(10))
    block = FactBlock("BOOK", "BK", facts, NOW, timedelta(hours=1), "test")
    small = trim(block, 30)
    assert 0 < len(small.facts) < 10
    assert small.facts == facts[: len(small.facts)]  # the first facts stay, the last go
    assert small.dropped == 10 - len(small.facts)
    assert tokens(render_block(small, NOW)) <= 30
    # a block that already fits is returned as it was, and an impossible limit empties it
    assert trim(block, 10_000) == block
    assert trim(block, 1).facts == ()
    # an earlier size limit's count is kept and added to
    again = trim(replace(block, dropped=3), 30)
    assert again.dropped == 3 + (10 - len(again.facts))


def _daily_block(as_of):
    from src.common.fact_types import DAILY, Fact, FactBlock

    return FactBlock("NAMES", "NM", (Fact("k", "t"),), as_of, DAILY, "test")


def test_a_daily_block_stays_fresh_over_a_weekend():
    from datetime import UTC, datetime

    from src.common.fact_types import is_stale

    close = datetime(2026, 11, 20, 21, 0, tzinfo=UTC)  # Fri 16:00 ET
    assert not is_stale(
        _daily_block(close), datetime(2026, 11, 23, 14, 30, tzinfo=UTC)
    )  # Mon 09:30 ET
    assert is_stale(
        _daily_block(close), datetime(2026, 11, 24, 21, 30, tzinfo=UTC)
    )  # Tue after close: a missed day


def test_a_daily_block_stays_fresh_over_a_holiday_weekend():
    from datetime import UTC, datetime

    from src.common.fact_types import is_stale

    close = datetime(2026, 11, 25, 21, 0, tzinfo=UTC)  # Wed 16:00 ET, then Thanksgiving Thu
    assert not is_stale(
        _daily_block(close), datetime(2026, 11, 27, 14, 30, tzinfo=UTC)
    )  # Fri 09:30 ET
    assert is_stale(
        _daily_block(close), datetime(2026, 11, 30, 14, 30, tzinfo=UTC)
    )  # Mon: Friday's close is missing


def test_a_non_daily_limit_is_wall_clock_over_a_weekend():
    from datetime import UTC, datetime, timedelta

    from src.common.fact_types import Fact, FactBlock, is_stale

    close = datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
    b = FactBlock("MARKET PICTURE", "MK", (Fact("k", "t"),), close, timedelta(hours=6), "test")
    assert is_stale(b, datetime(2026, 11, 23, 14, 30, tzinfo=UTC))


def test_ungrounded_sentences_are_dropped_and_counted() -> None:
    facts = fact_ids(_book())
    g = ground_text(
        "The book is worth $588,700. PLTR could fall to $120 next week. Hold 2 sessions.",
        ["BK1", "BK9", "BK1"],
        facts,
    )
    assert g.text == "The book is worth $588,700. Hold 2 sessions."
    assert g.dropped == 1
    assert g.valid_ids == ("BK1",) and g.invalid_ids == ("BK9",)


def test_extra_refs_ground_the_calls_own_numbers() -> None:
    g = ground_text("The credit is $1.85.", [], {}, extra_refs=[1.85])
    assert g.dropped == 0


def test_a_falsifier_level_must_be_a_python_level() -> None:
    facts = fact_ids(_book())
    assert level_is_python(148.2, facts)
    assert not level_is_python(150.0, facts)  # a strike is a number, not a level
