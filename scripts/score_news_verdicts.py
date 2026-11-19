"""Score the news verdicts as fades at +1, +3 and +5 sessions (Mastermind spec 10.8, pre-registered in
docs/runs/run-2/preregistration-free-streams.md).

Read-only. Prints the forward window and the earlier-posts smoke test apart, clustered by event day, against
the buy-a-7%-drop rule, and writes ``data/reports/free_streams_<date>.md`` (both free streams;
a file, never a database row).

Run:
    python -m scripts.score_news_verdicts
"""

from __future__ import annotations

from pathlib import Path

from src.common.market_hours import today_et
from src.reporting.free_streams import combined_report, news_report

REPORT_DIR = Path("data/reports")


def main() -> int:
    today = today_et()
    print(news_report(today))
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"free_streams_{today.isoformat()}.md"
    out.write_text(combined_report(today), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
