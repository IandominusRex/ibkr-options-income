"""GET /scoreboard: the R6 scoreboard and the protection statuses (Run 2 foundations Task 14).

Read-only, owner-only. ``build_scoreboard`` and ``protection_statuses`` only read the trading
database (the reporting tier writes nothing, ``tests/test_web_fence.py``), through the storage
engine's session like ``routers/universe.py``'s one documented read; nothing is stored here (the
EOD run stores the daily mandate state). Unknown is ``null``, never ``0``.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter

from src.api.deps import OwnerUser
from src.api.models.scoreboard import MandateStateOut, ProtectionStatusOut, ScoreboardOut
from src.common.market_hours import today_et
from src.reporting.scoreboard import build_scoreboard
from src.storage.envelope_switches import protection_statuses

router = APIRouter(tags=["scoreboard"])


@router.get("/scoreboard", response_model=ScoreboardOut)
def get_scoreboard(_user: OwnerUser) -> ScoreboardOut:
    board = build_scoreboard(today_et())
    return ScoreboardOut(
        as_of=datetime.now(UTC),
        run=board.run,
        start=board.start,
        today=board.today,
        nlv_usd=board.nlv_usd,
        return_pct=board.return_pct,
        bench_return_pct=board.bench_return_pct,
        excess_pct=board.excess_pct,
        drawdown_pct=board.drawdown_pct,
        bench_drawdown_pct=board.bench_drawdown_pct,
        mandate=MandateStateOut(**board.mandate.as_dict()),  # type: ignore[arg-type]
        beta20=board.beta20,
        beta60=board.beta60,
        by_book=dict(board.by_book),
        legs=dict(board.legs),
        put_write_pct=board.put_write_pct,
        funds=dict(board.funds),
        run1_line=board.run1_line,
        gaps=list(board.gaps),
        protections=[
            ProtectionStatusOut(
                name=p.name, value=p.value, changed_at=p.changed_at, last_fired=p.last_fired
            )
            for p in protection_statuses()
        ],
    )
