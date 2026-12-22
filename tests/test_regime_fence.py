"""The regime / size-cut fence (market-picture spec sections 9 and 12; CLAUDE.md).

Three promises, each checked by parsing imports and assignments rather than by grepping text:

* the deterministic regime, ladder and sizing modules never read the enrichment tier (a sentiment,
  macro or news term there would let news tone reject or resize a trade);
* the engine / strategies / execution path imports nothing from the reasoning layer or the news
  package; and
* the one narrow exception to "no LLM value reaches the broker" really is narrow: Claude's
  `max_contracts` reaches a contract count only through `engine.regime_limits.claude_cut`, the
  spreads book cannot reach the regime limits, and the news process only ever reads the regime
  record, never writes it.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests.test_spreads_fence import imported_modules

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

# The enrichment tier and the reasoning layer: none of it may feed the deterministic modules.
ENRICHMENT = (
    "src.claude",
    "src.news",
    "src.spreads_ai",
    "src.analytics.market_conditions",
    "src.analytics.sentiment",
    "src.analytics.sector_context",
    # Mastermind B2 Task 2: the brief is enrichment; the trading side reads it only through
    # src/common/plan_view.py
    "src.mastermind",
)
# The deterministic regime, ladder and sizing modules (the plan's Global Constraints list).
# `breakout.py` arrives with the covered-call timing work; it is picked up when it exists.
DETERMINISTIC = sorted(
    {
        *(
            SRC / "analytics" / f"{n}.py"
            for n in (
                "regime",
                "support_levels",
                "scale_in",
                "bottoming",
                "seasonality",
                "breakout",
                # risk-envelope Task 10a: the breadth oscillator and the Leveraged Entry Signal
                "breadth",
                "leveraged_entry",
                # risk-envelope Task 11: the pure shock engine
                "shock",
                # Task 12: its inputs (betas, stored IV, the BookLine builder)
                "shock_inputs",
                # Mastermind B1 Task 8: the MARKET STATE fact block (stored data only)
                "market_state",
            )
        ),
        SRC / "common" / "envelope_types.py",
        # Task 13: the envelope and its stored state
        SRC / "engine" / "envelope.py",
        SRC / "storage" / "envelope_state.py",
        # Task 30: the book-repair builder and its table
        SRC / "engine" / "repair.py",
        SRC / "storage" / "repair_proposals.py",
        # Tasks 31, 32a: the stock order path and the LES share orders (no enrichment reaches them)
        SRC / "execution" / "stock_orders.py",
        SRC / "execution" / "les.py",
        *(SRC / "regime").glob("*.py"),
        # Task 16: the hedge package (quote capture; the order path arrives in Tasks 33-36)
        *(SRC / "hedge").glob("*.py"),
        # Task 33: everyone else's read-only window onto the hedge book
        SRC / "common" / "hedge_view.py",
        SRC / "storage" / "regime_state.py",
        SRC / "storage" / "les_state.py",
        SRC / "data" / "breadth_backend.py",
        SRC / "engine" / "regime_limits.py",
        # Run 2 foundations Task 1: the run boundary store
        SRC / "storage" / "run_boundary.py",
        # Run 2 foundations Task 11: share origin (read by the reporting tier and the budget)
        SRC / "storage" / "share_origin.py",
        # Task 13: the daily mandate state and its plain type (the scoreboard itself is the
        # reporting tier, fenced by tests/test_web_fence.py)
        SRC / "storage" / "stabilisation.py",
        SRC / "common" / "scoreboard_types.py",
        # Task 16: the daily gate canaries (synthetic openings against the pure validators)
        SRC / "engine" / "canaries.py",
        # Task 17: the activation ledger and the process start records
        SRC / "storage" / "activation.py",
        SRC / "storage" / "process_starts.py",
        # Task 18: the P7 stabilisation gate's pure rule
        SRC / "engine" / "stabilisation.py",
        # Task 19: the P5 (b) escalation's state
        SRC / "storage" / "escalation.py",
        # Task 20: the unintended-position alarm (P8)
        SRC / "execution" / "position_audit.py",
        # Task 21: the discretionary intents' table (the manual stock source's state)
        SRC / "storage" / "discretionary.py",
        # Task 22: the operator's /buy and /sell through the stock order path
        SRC / "execution" / "discretionary_orders.py",
        # Mastermind B1 Task 23: Claude's rungs (the engine reads one only as a plain bool)
        SRC / "storage" / "claude_rungs.py",
        # Mastermind B2 Task 5: the trading path's read-only view of the plan
        SRC / "common" / "plan_view.py",
        # Mastermind B2 Task 6: the plan input's availability log
        SRC / "storage" / "plan_caps.py",
        # Mastermind B2 Task 11: the intraday triggers the trading process writes
        SRC / "storage" / "mastermind_triggers.py",
        # Mastermind B2 Task 20: the paper put budget's state
        SRC / "storage" / "hp_state.py",
        # The premium trial (2026-12-08): its rules and its read-only record
        SRC / "engine" / "premium_trial.py",
        SRC / "storage" / "premium_trial.py",
        # The robust-RV premium lane (week review W-16): its rules and its record
        SRC / "engine" / "vrp_lane.py",
        SRC / "storage" / "vrp_lane.py",
    }
)


def _reaches(modules: set[str], prefix: str) -> bool:
    return any(m == prefix or m.startswith(prefix + ".") for m in modules)


def test_the_deterministic_list_is_not_empty_and_exists() -> None:
    existing = [p for p in DETERMINISTIC if p.exists()]
    assert len(existing) >= 9, "the fence must cover the regime modules it names"
    for must in ("regime.py", "scale_in.py", "regime_limits.py", "regime_state.py", "context.py"):
        assert any(p.name == must for p in existing), must


def test_the_les_modules_exist_and_are_on_the_deterministic_list() -> None:
    for rel in (
        "analytics/breadth.py",
        "analytics/leveraged_entry.py",
        "storage/les_state.py",
        "data/breadth_backend.py",
    ):
        assert (SRC / rel).exists(), rel
        assert SRC / rel in DETERMINISTIC, rel


def test_the_envelope_modules_exist_and_are_on_the_deterministic_list() -> None:
    """Risk-envelope Tasks 11-13: the shock engine, its types, its inputs and the envelope."""
    for rel in (
        "analytics/shock.py",
        "common/envelope_types.py",
        "analytics/shock_inputs.py",
        "engine/envelope.py",
        "storage/envelope_state.py",
    ):
        assert (SRC / rel).exists(), rel
        assert SRC / rel in DETERMINISTIC, rel


def test_the_repair_modules_are_on_the_deterministic_list() -> None:
    """Risk-envelope Task 30: the repair builder and its store import no enrichment."""
    for rel in ("engine/repair.py", "storage/repair_proposals.py"):
        assert (SRC / rel).exists(), rel
        assert SRC / rel in DETERMINISTIC, rel


def test_the_hedge_modules_are_on_the_deterministic_list() -> None:
    """Risk-envelope Task 16: every `src/hedge/` module is fenced from the enrichment tier."""
    for rel in ("hedge/__init__.py", "hedge/capture.py", "hedge/menu.py", "hedge/store.py"):
        assert (SRC / rel).exists(), rel
        assert SRC / rel in DETERMINISTIC, rel


def test_the_breadth_backend_is_reachable_only_through_the_data_factory() -> None:
    """The thetrading.tools fetch is a data backend: callers ask `get_breadth_provider()`."""
    offenders = []
    for p in sorted(SRC.rglob("*.py")):
        if p.name in ("breadth_backend.py", "factory.py") and p.parent == SRC / "data":
            continue
        if _reaches(imported_modules(p), "src.data.breadth_backend"):
            offenders.append(str(p.relative_to(ROOT)))
    for p in sorted((ROOT / "scripts").glob("*.py")):
        if _reaches(imported_modules(p), "src.data.breadth_backend"):
            offenders.append(str(p.relative_to(ROOT)))
    assert offenders == []


def test_regime_modules_never_import_enrichment() -> None:
    offenders = [
        f"{p.relative_to(ROOT)} -> {m}"
        for p in DETERMINISTIC
        if p.exists()
        for m in ENRICHMENT
        if _reaches(imported_modules(p), m)
    ]
    assert offenders == []


def test_engine_still_imports_nothing_from_claude_or_news() -> None:
    offenders: list[str] = []
    for pkg in ("engine", "strategies"):
        for p in sorted((SRC / pkg).rglob("*.py")):
            mods = imported_modules(p)
            offenders += [
                f"{p.relative_to(ROOT)} -> {m}"
                for m in ("src.claude", "src.news", "src.spreads_ai")
                if _reaches(mods, m)
            ]
    # Execution has one documented, one-way exception: it records fill outcomes for later scans
    # through src.claude.memory (execution informs Claude; nothing flows back).
    for p in sorted((SRC / "execution").rglob("*.py")):
        mods = imported_modules(p)
        offenders += [
            f"{p.relative_to(ROOT)} -> {m}"
            for m in sorted(mods)
            if (_reaches({m}, "src.claude") and not _reaches({m}, "src.claude.memory"))
            or _reaches({m}, "src.news")
            or _reaches({m}, "src.spreads_ai")
        ]
    assert offenders == []


def _calls_claude_cut(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "claude_cut"
    )


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}


def test_claude_cut_is_the_only_llm_value_reaching_contracts() -> None:
    """In the auto branch (src/notify/sender.py) a review's ``max_contracts`` is read in exactly
    one way, as an argument to ``claude_cut``, and every write of a candidate's ``contracts`` takes
    its value from a name that ``claude_cut`` produced."""
    path = SRC / "notify" / "sender.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents = _parents(tree)

    # 1. Every read of `.max_contracts` is an argument of a claude_cut(...) call.
    reads = [
        n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "max_contracts"
    ]
    assert reads, "the auto branch no longer reads the review's size suggestion"
    for node in reads:
        parent = parents[node]
        assert _calls_claude_cut(parent) and node in parent.args, ast.unparse(parent)

    # 2. Every write of `contracts` (a model_copy update key or an attribute assignment) comes
    #    from a plain name whose only assignment in its function is claude_cut(...).
    def assigned_from_claude_cut(name: str, scope: ast.AST) -> bool:
        values = [
            n.value
            for n in ast.walk(scope)
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)
        ]
        return bool(values) and all(_calls_claude_cut(v) for v in values)

    def enclosing_function(node: ast.AST) -> ast.AST:
        while node in parents:
            node = parents[node]
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                return node
        return tree

    writes: list[tuple[ast.AST, ast.AST]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "contracts":
                    writes.append((node, value))
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == "contracts":
                    writes.append((node, node.value))
    assert writes, "the auto branch no longer writes a cut size"
    for node, value in writes:
        assert isinstance(value, ast.Name), ast.unparse(node)
        assert assigned_from_claude_cut(value.id, enclosing_function(node)), ast.unparse(node)


def test_no_module_outside_the_sender_and_its_card_reads_a_reviews_size_suggestion() -> None:
    """The review's size fields reach exactly two places: the auto branch (the cut) and the card
    line that shows the suggestion (which asks ``claude_cut`` whether it would be honoured)."""
    allowed = {SRC / "notify" / "sender.py", SRC / "notify" / "formatters.py"}
    spreads = (SRC / "spreads", SRC / "spreads_ai")  # a separate system with its own sizing
    offenders = []
    for p in sorted(SRC.rglob("*.py")):
        if p in allowed or any(s in p.parents for s in spreads):
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in ("max_contracts", "size_reason"):
                # The engine's own capital function and the config key share the name; only an
                # attribute read of a review matters, and none exists outside the two files.
                offenders.append(f"{p.relative_to(ROOT)}:{node.lineno} .{node.attr}")
    assert offenders == []


def test_spreads_sizing_cannot_reach_regime_limits() -> None:
    offenders = []
    for pkg in ("spreads", "spreads_ai"):
        for p in sorted((SRC / pkg).rglob("*.py")):
            mods = imported_modules(p)
            offenders += [
                f"{p.relative_to(ROOT)} -> {m}"
                for m in ("src.engine.regime_limits", "src.regime", "src.storage.regime_state")
                if _reaches(mods, m)
            ]
    assert offenders == []


_REGIME_WRITERS = {
    "save_regime_state",
    "update_regime_state",
    "suspend_regime",
    "resume_regime",
    "mark_changes_sent",
}


def test_news_reads_only_regime_state_and_portfolio_snapshots_from_storage() -> None:
    offenders: list[str] = []
    for p in sorted((SRC / "news").rglob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for m in imported_modules(p):
            if m == "src.storage" or m.startswith("src.storage."):
                ok = m in (
                    "src.storage.regime_state",
                    "src.storage.portfolio_snapshots",
                ) or m.startswith(("src.storage.regime_state.", "src.storage.portfolio_snapshots."))
                if not ok:
                    offenders.append(f"{p.relative_to(ROOT)} imports {m}")
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            else:
                continue
            for name in names:
                if name in _REGIME_WRITERS:
                    offenders.append(f"{p.relative_to(ROOT)}:{node.lineno} uses {name}")
    assert offenders == []


# What a review's size cut may read: the number, the backend (a local model's number is never
# applied) and the reason (written to the record). Nothing else a review holds - its
# recommendation, priority, confidence, prose or evidence - may be read where an order is made.
_CUT_FIELDS = {"max_contracts", "size_reason", "backend"}
# Words from the covered-call event hold that decision 34 removed (spec section 17): no part of
# the system lets Claude hold a covered call, so none of these may come back.
_REMOVED_CC_HOLD_WORDS = (
    "cc_hold",
    "cc_event",
    "CcHold",
    "ccholds",
    "claude_cc_hold",
    "cc_action",
    "cc_reason",
)


def _review_reads(path: Path, fields: set[str], base: Path = ROOT) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        f"{path.relative_to(base)}:{n.lineno} .{n.attr}"
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and n.attr in fields
    ]


def test_no_llm_value_reaches_a_covered_call() -> None:
    """Task 20 (Claude's covered-call event hold) was removed by decision 34: nothing an LLM
    produces holds, moves or sizes a covered call. On the order path - the sender that queues
    orders and everything under ``src/engine`` - the only parts of a ``ClaudeReview`` that are
    read are the CSP size cut's inputs (`max_contracts` goes through ``claude_cut``, checked
    above), and the review schema and the code carry no covered-call hold at all."""
    from src.common.schemas import ClaudeReview

    others = set(ClaudeReview.model_fields) - _CUT_FIELDS - {"candidate_id"}
    files = [SRC / "notify" / "sender.py", *sorted((SRC / "engine").rglob("*.py"))]
    offenders = [hit for p in files for hit in _review_reads(p, others)]
    assert offenders == [], "a review field other than the CSP size cut is read on the order path"

    assert not {"cc_action", "cc_event", "cc_reason"} & set(ClaudeReview.model_fields)
    named = [
        f"{p.relative_to(ROOT)}: {word}"
        for p in sorted(SRC.rglob("*.py"))
        for word in _REMOVED_CC_HOLD_WORDS
        if word in p.read_text(encoding="utf-8")
    ]
    assert named == [], "the removed covered-call hold has crept back"


def test_the_review_read_checker_sees_a_planted_read(tmp_path) -> None:
    planted = tmp_path / "sender.py"
    planted.write_text("def f(review):\n    return review.recommendation == 'wait'\n")
    assert _review_reads(planted, {"recommendation"}, base=tmp_path) == [
        "sender.py:2 .recommendation"
    ]
    clean = tmp_path / "clean.py"
    clean.write_text("def f(review):\n    return review.max_contracts\n")
    assert _review_reads(clean, {"recommendation"}, base=tmp_path) == []


def test_the_fence_catches_what_it_claims_to(tmp_path) -> None:
    """The checkers themselves: a planted violation is seen, a clean file is not."""
    bad = tmp_path / "bad.py"
    bad.write_text("from src.analytics.sentiment import SentimentScorer\nimport src.news.store\n")
    mods = imported_modules(bad, "tmp.bad")
    assert _reaches(mods, "src.analytics.sentiment") and _reaches(mods, "src.news")
    good = tmp_path / "good.py"
    good.write_text("from src.common.schemas import MarketRegime\n")
    assert not any(_reaches(imported_modules(good, "tmp.good"), m) for m in ENRICHMENT)
