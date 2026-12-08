"""The weekly community ticker scan: what people in options-selling forums say they are selling,
checked by Python with public market data, with Claude's view beside it.

**Report only, enrichment tier.** It never edits ``universe.yaml`` or any config, and places,
sizes and gates nothing: a human reads the report and adds names by hand. Nothing on the trading
path imports this package. It imports no engine, execution, strategy, storage, notifier, ledger or
broker module; from the reasoning layer only ``src.claude.cli``. It keeps its own files under
``community.output_dir`` and reads the trading database only with SQLite ``mode=ro``. Forum text
is untrusted: no word of it ever reaches Claude (only symbols checked against the exchange list
and counts do), and no username is stored. Enforced by ``tests/test_community_fence.py``.
"""
