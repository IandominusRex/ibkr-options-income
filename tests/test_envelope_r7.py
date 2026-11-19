"""Run 2 foundations Section B: R7's second glide and the S20 limit; R11's underwater rule."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.analytics.shock import measure
from src.common.envelope_types import BookLine, ShockInputs
from src.storage import envelope_state as st

DAY = date(2026, 11, 18)
NLV = 1_000_000.0


@pytest.fixture(autouse=True)
def _trading_db(db):
    return db


def _two_phase(s10_start: float = 15.0) -> st.GlideRecord:
    return st.GlideRecord(DAY, s10_start, 1.25, 13, 15.0, 1.25, 10.0, 26)


def test_the_second_glide_steps_from_week_13_to_10_percent_at_week_26() -> None:
    rec = _two_phase()
    assert st.limits_on(rec, DAY)[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13 + 6))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 14))[0] == pytest.approx(15.0 - 5.0 / 13)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 20))[0] == pytest.approx(15.0 - 5.0 * 7 / 13)
    for days in (7 * 26, 7 * 26 + 1, 900):
        assert st.limits_on(rec, DAY + timedelta(days=days)) == pytest.approx((10.0, 1.25))
    assert st.glide_end(rec) == DAY + timedelta(days=182)
    assert st.glide_span(rec, DAY + timedelta(days=400)).week == 26


def test_a_first_phase_above_target_still_reaches_15_at_week_13() -> None:
    rec = _two_phase(24.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 13))[0] == pytest.approx(15.0)
    assert st.limits_on(rec, DAY + timedelta(days=7 * 6))[0] == pytest.approx(24.0 - 9.0 * 6 / 13)


def test_a_one_phase_record_written_before_r7_still_reads() -> None:
    raw = (
        '{"start_date": "2026-11-18", "s10_start": 23.0, "uew_start": 1.37, "weeks": 13, '
        '"s10_target": 15.0, "uew_target": 1.25}'
    )
    rec = st.parse_glide(raw)
    assert rec.s10_target2 is None and rec.weeks2 is None
    assert st.limits_on(rec, DAY + timedelta(days=400))[0] == pytest.approx(15.0)
    assert st.parse_glide(st._dump(_two_phase())) == _two_phase()


def test_a_new_glide_carries_the_second_phase(monkeypatch) -> None:
    from src.storage import envelope_switches as sw

    sw.set_switch("envelope_enforce", "on", source="cli")
    rec = st.start_glide(measure(_inputs()), DAY)
    assert (rec.s10_target2, rec.weeks2) == (10.0, 26)


def test_the_example_config_carries_r7() -> None:
    from src.common.config import get_envelope_cfg

    cfg = get_envelope_cfg()
    assert (cfg.s10_target2_pct, cfg.glide2_end_week, cfg.s20_limit_pct) == (10.0, 26, 25.0)


def test_the_config_refuses_a_second_target_above_the_first() -> None:
    from src.common.config import RiskEnvelopeCfg

    with pytest.raises(ValueError):
        RiskEnvelopeCfg(s10_target_pct=15.0, s10_target2_pct=16.0)
    with pytest.raises(ValueError):
        RiskEnvelopeCfg(glide_weeks=13, glide2_end_week=13)


def _inputs(*lines: BookLine) -> ShockInputs:
    return ShockInputs(
        lines=tuple(lines), betas={"SPY": 1.0, "QQQ": 1.5}, betas_smh={"SPY": 0.8, "QQQ": 1.2},
        leverage={}, governing={}, tech_linked=frozenset(), semis=frozenset(), nlv=NLV,
    )  # fmt: skip
