"""``archived_tickers``: the names of ``config/universe_archive.yaml``, read by the weekly scan."""

from __future__ import annotations

import logging

import src.common.config as config


def test_archived_tickers_reads_the_file(tmp_path, monkeypatch) -> None:
    (tmp_path / "universe_archive.yaml").write_text(
        "archived:\n  - ticker: tsla\n    reason: x\n  - ticker: ARKK\n    reason: y\n"
    )
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    assert config.archived_tickers() == frozenset({"TSLA", "ARKK"})


def test_an_unreadable_archive_is_empty(tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "_archive_warned", False)
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        assert config.archived_tickers() == frozenset()  # missing
        (tmp_path / "universe_archive.yaml").write_text("archived: [unclosed")
        assert config.archived_tickers() == frozenset()  # damaged
    assert sum("could not be read" in r.message for r in caplog.records) == 1
