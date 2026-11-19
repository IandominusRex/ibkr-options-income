"""Loader for the Run 1 evidence rows (``docs/runs/run-1/evidence/data/broker_executions.csv``).

Inserts every execution into the test DB under its original id (``superseded_by`` points at ids),
and, for every non-superseded ``A;C`` put row (an assignment of a put the account sold), one wheel
``CandidateRow`` plus one SELL ``FillRow`` for that contract: ``fills.csv`` carries no contract,
and the Run 1 record section 5 lists every one of those assignments as the wheel's.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from src.storage.models import BrokerExecutionRow, CandidateRow, FillRow

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "runs" / "run-1" / "evidence" / "data"


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _opt(text: str) -> str | None:
    return text if text != "" else None


def csv_rows() -> list[dict[str, str]]:
    with (EVIDENCE / "broker_executions.csv").open(newline="") as fh:
        return list(csv.DictReader(fh))


def load_run1_executions(session_scope: Callable[[], AbstractContextManager[Session]]) -> int:
    """Insert the evidence executions and the wheel's contracts; returns the row count."""
    rows = csv_rows()
    with session_scope() as s:
        for r in rows:
            s.add(
                BrokerExecutionRow(
                    id=int(r["id"]),
                    dedupe_key=r["dedupe_key"],
                    source_kind=r["source_kind"],
                    source=r["source"],
                    exec_id=_opt(r["exec_id"]),
                    trade_time=_dt(r["trade_time"]),
                    trade_date=date.fromisoformat(r["trade_date"]),
                    contract_ident=r["contract_ident"],
                    underlying=r["underlying"],
                    sec_type=r["sec_type"],
                    right=_opt(r["right"]),
                    strike=float(r["strike"]) if r["strike"] else None,
                    expiry=date.fromisoformat(r["expiry"]) if r["expiry"] else None,
                    multiplier=float(r["multiplier"] or 1.0),
                    currency=r["currency"],
                    quantity=float(r["quantity"]),
                    price=float(r["price"]),
                    proceeds=float(r["proceeds"]),
                    commission=float(r["commission"] or 0.0),
                    codes=r["codes"],
                    occurrence_idx=int(r["occurrence_idx"] or 0),
                    superseded_by=int(r["superseded_by"]) if r["superseded_by"] else None,
                    book=r["book"],
                    order_ref=_opt(r["order_ref"]),
                )
            )
        s.flush()
        seen: set[tuple[Any, ...]] = set()
        for r in rows:
            codes = r["codes"].split(";")
            if (
                r["sec_type"] != "OPT"
                or r["right"] != "P"
                or "A" not in codes
                or "C" not in codes
                or r["superseded_by"]
            ):
                continue
            key = (r["underlying"], r["strike"], r["expiry"])
            if key in seen:
                continue
            seen.add(key)
            cid = f"wheel-{r['underlying']}-{r['strike']}-{r['expiry']}"
            s.add(
                CandidateRow(
                    candidate_id=cid,
                    run_id="run1-fixture",
                    strategy="cash_secured_put",
                    underlying=r["underlying"],
                    right="P",
                    strike=float(r["strike"]),
                    expiry=date.fromisoformat(r["expiry"]),
                    payload={},
                )
            )
            s.add(
                FillRow(
                    order_id=0,
                    candidate_id=cid,
                    action="SELL",
                    filled_qty=1.0,
                    avg_price=1.0,
                    filled_at=_dt(r["trade_time"]),
                )
            )
    return len(rows)
