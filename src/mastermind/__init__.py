"""The Mastermind (spec §9, §12): the post-close brief, the pre-open check and amendments.

Enrichment tier. Reaches Claude only through ``src.claude.cli`` (slim, from
``mastermind.workdir``, outside the repo). Writes only ``data/mastermind.db``; the trading path
reads the plan only through ``src.common.plan_view``. Imports nothing from the trading path,
the other books or the hedge package (``tests/test_mastermind_b2_fence.py``).
"""
