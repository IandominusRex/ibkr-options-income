"""The value analyst (src/value_ai/): prompts, strict parsing, the call (value book spec §8)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from src.claude.cli import CliResult, OllamaSettings
from src.common.value_ai_types import (
    AnalystRequest,
    FilingSection,
    MenuItemView,
    MenuView,
    Range,
)
from src.value_ai.analyst import Analyst
from src.value_ai.context import AnalystContext, gather
from src.value_ai.parse import parse_reply
from src.value_ai.prompts import OUTPUT_SCHEMA, build_prompt

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
REQ = AnalystRequest(
    read_id=1,
    symbol="STDY",
    kind="standard",
    reason="top",
    lists=["deep_value", "quality_growth"],
    card_text="STDY · price 30.00",
    menus=[
        MenuView(
            list_name="deep_value",
            python_fair_value=46.85,
            items=[
                MenuItemView(
                    letter="A",
                    value=10.68,
                    drivers={"growth": 0.02, "terminal": 0.0, "discount": 0.117, "margin": 0.114},
                ),
                MenuItemView(
                    letter="B",
                    value=16.75,
                    drivers={"growth": 0.05, "terminal": 0.0, "discount": 0.111, "margin": 0.123},
                ),
                MenuItemView(
                    letter="C",
                    value=28.52,
                    drivers={
                        "growth": 0.049,
                        "terminal": 0.0125,
                        "discount": 0.105,
                        "margin": 0.134,
                    },
                ),
                MenuItemView(
                    letter="D",
                    value=50.94,
                    drivers={"growth": 0.13, "terminal": 0.025, "discount": 0.099, "margin": 0.146},
                ),
                MenuItemView(letter="E", value=None, drivers={"growth": 0.17, "margin": 0.16}),
            ],
        )
    ],
    kill_menu={"dilution_above": Range(lo=1.0, hi=10.0), "guidance_cut": None},
    model="claude-sonnet-4-6",
)
GOOD = {
    "lists": [
        {
            "list": "deep_value",
            "letter": "C",
            "verdict": "READY",
            "why": "cheap\nand healthy",
            "reasons": ["Item 7", "fcf_ttm", "fcf_ttm"],
        },
        {"list": "quality_growth", "verdict": "MAYBE", "why": ""},
        {"list": "made_up", "letter": "A", "verdict": "READY", "why": ""},
    ],
    "profile": "Makes software.",
    "thesis": "Margins hold.",
    "kill_triggers": [
        {"kind": "dilution_above", "threshold": 4},
        {"kind": "dilution_above", "threshold": 9},
        {"kind": "insider_selling_cluster", "threshold": 1},
        {"kind": "guidance_cut", "threshold": None},
    ],
    "facts": [{"kind": "one_off", "value": 5, "accn": "x", "quote": "q"}],
}


def test_a_good_reply_parses_name_by_name() -> None:
    reply = parse_reply("```json\n" + json.dumps(GOOD) + "\n```", REQ)
    assert reply is not None
    assert [(c.list_name, c.letter, c.verdict) for c in reply.lists] == [
        ("deep_value", "C", "READY")
    ]
    assert reply.lists[0].why == "cheap and healthy"  # one line
    assert reply.lists[0].reasons == ["Item 7", "fcf_ttm"]  # short ids, once each
    assert [(t.kind, t.threshold) for t in reply.kill_triggers] == [
        ("dilution_above", 4.0),
        ("guidance_cut", None),
    ]
    assert reply.facts == []  # facts come from a filing read only


def test_a_malformed_or_verdictless_reply_means_no_notes() -> None:
    assert parse_reply("not json", REQ) is None
    assert parse_reply(json.dumps({"lists": []}), REQ) is None
    bad = {"lists": [{"list": "deep_value", "letter": "C", "verdict": "BUY"}]}
    assert parse_reply(json.dumps(bad), REQ) is None
    # an X letter does not rescue a verdict outside the four: the list is dropped, so no reply
    for verdict in ("BUY", "ready", "", None, 3):
        bad_x = {"lists": [{"list": "deep_value", "letter": "X", "verdict": verdict}]}
        assert parse_reply(json.dumps(bad_x), REQ) is None, verdict
    good_x = {"lists": [{"list": "deep_value", "letter": "X", "verdict": "READY"}]}
    reply = parse_reply(json.dumps(good_x), REQ)
    assert reply is not None and [(c.letter, c.verdict) for c in reply.lists] == [("X", "READY")]


def _letter(raw: object, **extra: object):
    body = {"list": "deep_value", "verdict": "WAIT", "why": "", **extra}
    if raw is not _MISSING:
        body["letter"] = raw
    reply = parse_reply(json.dumps({"lists": [body]}), REQ)
    assert reply is not None
    return reply.lists[0].letter


_MISSING = object()


def test_a_letter_on_the_menu_is_kept_and_anything_else_is_x() -> None:
    for ok in ("A", "B", "C", "D", "X"):
        assert _letter(ok) == ok
    # E is on the menu but Python dropped it (no value), so it cannot be chosen
    assert _letter("E") == "X"
    # outside the menu, a number in place of a letter, text, a bool, a list, lower case, a missing
    # letter and a letter on a list with no menu at all: every one is X (Python's baseline)
    for bad in ("F", "Z", "d", " D", "DD", "", 12.5, 3, 0, True, None, ["D"], {"letter": "D"}):
        assert _letter(bad) == "X", bad
    assert _letter(_MISSING) == "X"
    nomenu = parse_reply(
        json.dumps({"lists": [{"list": "quality_growth", "letter": "C", "verdict": "WAIT"}]}), REQ
    )
    assert nomenu is not None and nomenu.lists[0].letter == "X"


def test_a_number_in_the_reply_is_never_read() -> None:
    """The reply has no numeric field for a list: a ``drivers`` object, a ``fair_value`` and a
    ``value`` are ignored, and nothing on the parsed ``ListCall`` can hold one."""
    reply = parse_reply(
        json.dumps(
            {
                "lists": [
                    {
                        "list": "deep_value",
                        "letter": "B",
                        "verdict": "READY",
                        "why": "",
                        "drivers": {"growth": 9.9, "terminal": 0.5, "discount": 0.01, "margin": 7},
                        "fair_value": 999.0,
                        "value": 999.0,
                    }
                ]
            }
        ),
        REQ,
    )
    assert reply is not None
    call = reply.lists[0]
    assert call.letter == "B"
    assert set(type(call).model_fields) == {"list_name", "verdict", "why", "letter", "reasons"}
    assert "9.9" not in call.model_dump_json() and "999" not in call.model_dump_json()


def test_a_review_needs_a_state_and_a_filing_read_keeps_only_facts() -> None:
    review = REQ.model_copy(update={"kind": "review"})
    assert parse_reply(json.dumps(GOOD), review) is None
    ok = parse_reply(json.dumps({**GOOD, "review_state": "BROKEN", "review_why": "x"}), review)
    assert ok is not None and ok.review_state == "BROKEN"
    filing = REQ.model_copy(update={"kind": "filing"})
    facts = parse_reply(json.dumps(GOOD), filing)
    assert facts is not None and facts.lists == [] and facts.kill_triggers == []
    assert [(f.kind, f.value) for f in facts.facts] == [("one_off", 5.0)]


def test_the_prompt_shows_the_menu_and_the_kill_menu_and_asks_for_no_number() -> None:
    text = build_prompt(REQ, AnalystContext(headlines=["2026-10-30 · a story · 3 source(s)"]))
    # each item with its letter, drivers and Python's value; the dropped one marked; X explained
    assert "deep_value: Python's baseline fair value $46.85 a share" in text
    assert (
        "A bear: $10.68 a share · growth 0.020 · terminal 0.000 · discount 0.117 · margin 0.114"
        in text
    )
    assert "D constructive: $50.94 a share" in text
    assert "E bull: not available (Python dropped it)" in text
    assert "X no view: Python's baseline value; your verdict still applies" in text
    assert "X means Python's own baseline fair value, and your verdict applies" in text
    assert "drivers (fractions" not in text.lower() and "DRIVER BOUNDS" not in text
    assert "inside its bound" not in text and "clamped" not in text
    assert "you choose a" in text and "letter from the scenario menu" in text
    assert "A|B|C|D|E|X" in text
    assert "dilution_above: threshold in 1..10" in text and "guidance_cut (no threshold" in text
    assert "a story" in text and "(no dossier for this name)" in text
    fields = set(OUTPUT_SCHEMA["properties"]) | set(
        OUTPUT_SCHEMA["properties"]["lists"]["items"]["properties"]
    )
    assert not fields & {"fair_value", "price", "strike", "size", "limit", "drivers", "value"}
    assert OUTPUT_SCHEMA["properties"]["lists"]["items"]["properties"]["letter"]["enum"] == [
        "A",
        "B",
        "C",
        "D",
        "E",
        "X",
    ]
    filing = REQ.model_copy(
        update={
            "kind": "filing",
            "sections": [FilingSection(accn="a1", form="10-K", section="Item 7", text="MD&A")],
        }
    )
    assert "VERBATIM quote" in build_prompt(filing, AnalystContext())


def _analyst(run, *, ollama: bool = False, only: bool = False) -> tuple[Analyst, list[dict]]:
    calls: list[dict] = []

    async def fake_run(prompt: str, **kwargs) -> CliResult:
        calls.append({"prompt": prompt, **kwargs})
        return run()

    async def fake_ollama(prompt: str, **kwargs) -> CliResult:
        calls.append({"ollama": True, **kwargs})
        return CliResult(json.dumps(GOOD), None, 50)

    settings = OllamaSettings("http://localhost:11434", "qwen3.5:4b", "5m", 0.1, 8192)
    return (
        Analyst(
            cli_command="claude",
            disallowed_tools="Bash",
            workdir=Path("/tmp/value-ai-test"),
            ollama=settings if ollama or only else None,
            ollama_only=only,
            run=fake_run,
            ollama_run=fake_ollama,
            context=lambda symbol, now, n: AnalystContext(),
        ),
        calls,
    )


def test_a_cli_read_is_labelled_cli_and_runs_slim_from_the_workdir() -> None:
    analyst, calls = _analyst(lambda: CliResult(json.dumps(GOOD), None, 900, 0.01))
    out = asyncio.run(analyst.read(REQ, NOW))
    assert out.reply is not None and out.call.backend == "cli" and out.call.error is None
    assert out.call.prompt_version == "value-v2" and out.call.cost_usd == 0.01
    (call,) = calls
    assert call["cwd"] == Path("/tmp/value-ai-test") and call["slim"] is True
    assert call["usage_kind"] == "value_standard" and call["model"] == "claude-sonnet-4-6"


def test_a_failed_cli_falls_back_to_ollama_labelled_and_a_timeout_does_not() -> None:
    analyst, _ = _analyst(lambda: CliResult(None, "cli_error", 100), ollama=True)
    out = asyncio.run(analyst.read(REQ, NOW))
    assert out.reply is not None and out.call.backend == "ollama"
    assert out.call.model == "ollama:qwen3.5:4b"
    # a local model's reply is stored and never effective: it chooses no scenario either
    assert [c.letter for c in out.reply.lists] == ["X"]
    slow, calls = _analyst(lambda: CliResult(None, "timeout", 240000), ollama=True)
    out = asyncio.run(slow.read(REQ, NOW))
    assert out.reply is None and out.call.error == "timeout" and len(calls) == 1
    only, calls = _analyst(lambda: CliResult(None, "cli_error", 1), only=True)
    out = asyncio.run(only.read(REQ, NOW))
    assert out.call.backend == "ollama" and all(c.get("ollama") for c in calls)


def test_an_unreadable_reply_is_no_notes_with_the_error_named() -> None:
    analyst, _ = _analyst(lambda: CliResult("I think it is cheap.", None, 10))
    out = asyncio.run(analyst.read(REQ, NOW))
    assert out.reply is None and out.call.error == "unparseable"
    assert out.call.raw == "I think it is cheap."


def test_context_without_news_db_says_so(monkeypatch, tmp_path) -> None:
    import src.news.store.readonly as ro

    monkeypatch.setattr(ro, "_resolve_path", lambda: str(tmp_path / "absent.db"))
    ro.reset_engine()
    assert gather("STDY", NOW, 5).unavailable == ["news"]
    ro.reset_engine()


def test_the_skill_reads_the_same_schema_the_headless_prompt_uses() -> None:
    """Spec §8.6: .claude/skills/value/reference/output-schema.json is generated from the prompts
    (regenerate it with the plan's one-liner when OUTPUT_SCHEMA changes)."""
    root = Path(__file__).resolve().parents[1]
    path = root / ".claude" / "skills" / "value" / "reference" / "output-schema.json"
    assert json.loads(path.read_text(encoding="utf-8")) == OUTPUT_SCHEMA


def test_the_filing_prompt_offers_exactly_the_units_grounding_can_scale() -> None:
    """Review Minor 4a: a unit the prompt offers but grounding cannot scale drops the fact."""
    from src.common.value_ai_types import FACT_UNITS
    from src.value.grounding import SCALE

    filing = REQ.model_copy(update={"kind": "filing"})
    text = build_prompt(filing, AnalystContext())
    assert '"unit": "' + "|".join(FACT_UNITS) + '"' in text
    assert {u for u in FACT_UNITS if u.startswith("USD")} == set(SCALE)
    assert {"USD_millions", "pct", "count"} <= set(FACT_UNITS)
