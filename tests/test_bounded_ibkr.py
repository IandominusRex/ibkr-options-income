"""Bounded IBKR requests (audit 2026-12-15, O4-F05 / A4-F05 / O4-F10, plan Task 14).

``ib_async``'s ``RequestTimeout`` does not apply to the ``*Async`` calls, so a Gateway that stays
connected but stops answering parks an awaiting cycle forever (the 2026-12-12 intraday stall).
Every qualify and account request goes through ``src/ibkr/contracts.py``'s helpers or an
``asyncio.wait_for``; a request that times out takes the path an empty answer already takes.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import src.ibkr.contracts as contracts

SRC = Path(__file__).resolve().parent.parent / "src"
GUARDED = {"qualifyContractsAsync", "reqSecDefOptParamsAsync", "accountSummaryAsync"}
# The calls that may wrap one: a bound is what makes an await safe.
BOUNDS = {"wait_for", "bounded"}
ALLOWED_FILE = SRC / "ibkr" / "contracts.py"


class _NeverAnswers:
    """An IBKR connection that stays up and never replies."""

    def __init__(self) -> None:
        self.calls = 0
        self.cancelled = 0

    async def _hang(self) -> Any:
        self.calls += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise

    async def qualifyContractsAsync(self, *c: Any) -> Any:
        return await self._hang()

    async def reqSecDefOptParamsAsync(self, *a: Any) -> Any:
        return await self._hang()

    async def accountSummaryAsync(self, *a: Any) -> Any:
        return await self._hang()


async def test_qualify_one_returns_none_when_ibkr_never_answers() -> None:
    ib = _NeverAnswers()
    out = await asyncio.wait_for(
        contracts.qualify_one_async(ib, SimpleNamespace(symbol="X"), timeout=0.1), timeout=5
    )
    assert out is None
    assert ib.calls == 1 and ib.cancelled == 1  # the hung request is cancelled, not leaked


async def test_qualify_one_returns_the_first_qualified_contract_in_place() -> None:
    c = SimpleNamespace(symbol="X", conId=0)

    class IB:
        async def qualifyContractsAsync(self, *args: Any) -> list[Any]:
            args[0].conId = 77
            return [args[0]]

    out = await contracts.qualify_one_async(IB(), c, timeout=1)
    assert out is c and c.conId == 77


@pytest.mark.parametrize("answer", [[], [None]])
async def test_qualify_one_returns_none_for_an_empty_answer(answer: list[Any]) -> None:
    class IB:
        async def qualifyContractsAsync(self, *args: Any) -> list[Any]:
            return answer

    assert await contracts.qualify_one_async(IB(), SimpleNamespace(), timeout=1) is None


async def test_qualify_one_lets_a_broker_error_through() -> None:
    class IB:
        async def qualifyContractsAsync(self, *args: Any) -> list[Any]:
            raise RuntimeError("not connected")

    with pytest.raises(RuntimeError):
        await contracts.qualify_one_async(IB(), SimpleNamespace(), timeout=1)


async def test_bounded_returns_the_value_none_on_timeout_and_raises_otherwise() -> None:
    async def ok() -> int:
        return 3

    async def hang() -> int:
        await asyncio.Event().wait()
        return 1

    async def boom() -> int:
        raise ValueError("x")

    assert await contracts.bounded(ok(), timeout=1, what="ok") == 3
    assert await contracts.bounded(hang(), timeout=0.05, what="hang") is None
    with pytest.raises(ValueError):
        await contracts.bounded(boom(), timeout=1, what="boom")


async def test_qualify_stock_async_is_bounded() -> None:
    ib = _NeverAnswers()
    with pytest.raises(ValueError, match="Could not qualify stock contract"):
        await asyncio.wait_for(contracts.qualify_stock_async(ib, "AAPL", timeout=0.1), timeout=5)
    assert ib.cancelled == 1


async def test_the_default_bound_is_the_module_constant(monkeypatch: pytest.MonkeyPatch) -> None:
    """Call sites pass no timeout; one constant bounds them (and tests can shorten it)."""
    monkeypatch.setattr(contracts, "QUALIFY_TIMEOUT_SECONDS", 0.05)
    ib = _NeverAnswers()
    assert await asyncio.wait_for(contracts.qualify_one_async(ib, object()), timeout=5) is None


def _is_bound_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    return name in BOUNDS


def _bare_calls(path: Path) -> list[int]:
    tree = ast.parse(path.read_text())
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    bad: list[int] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in GUARDED:
            continue
        up = parents.get(node)
        # ``wait_for(ib.qualifyContractsAsync(...), ...)``: the call is a direct argument of a bound.
        if up is not None and _is_bound_call(up):
            continue
        bad.append(node.lineno)
    return bad


def test_no_bare_ibkr_awaits_remain() -> None:
    """No ``qualifyContractsAsync`` / ``reqSecDefOptParamsAsync`` / ``accountSummaryAsync`` call
    anywhere under ``src/`` is left without a timeout, bar the helpers' own module."""
    found = {
        str(p.relative_to(SRC)): lines
        for p in sorted(SRC.rglob("*.py"))
        if p != ALLOWED_FILE and (lines := _bare_calls(p))
    }
    assert found == {}, f"unbounded IBKR requests (use src/ibkr/contracts.py's helpers): {found}"


def test_the_bare_call_check_catches_a_bare_call(tmp_path: Path) -> None:
    """The scan itself must fail on what it exists to catch (and pass what is bounded)."""
    bare = tmp_path / "bare.py"
    bare.write_text("async def f(ib, c):\n    return await ib.qualifyContractsAsync(c)\n")
    assert _bare_calls(bare) == [2]
    wrapped = tmp_path / "wrapped.py"
    wrapped.write_text(
        "import asyncio\n"
        "async def f(ib, c):\n"
        "    a = await asyncio.wait_for(ib.qualifyContractsAsync(c), timeout=1)\n"
        "    b = await bounded(ib.accountSummaryAsync('x'), timeout=1, what='x')\n"
        "    return a, b\n"
    )
    assert _bare_calls(wrapped) == []
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text(
        "import asyncio\n"
        "async def f(ib, c):\n"
        "    return await asyncio.wait_for(asyncio.sleep(1, ib.reqSecDefOptParamsAsync(c)), 1)\n"
    )
    assert _bare_calls(sneaky) == [3]


def test_the_account_log_line_does_not_carry_the_account_id() -> None:
    """O4-F10: the account id and balances were logged at INFO on every fetch."""
    src = (SRC / "ibkr" / "portfolio.py").read_text()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"info", "warning"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and "NetLiq" in node.args[0].value
        ):
            raise AssertionError(f"balances logged above DEBUG at line {node.lineno}")


# --------------------------------------------------------------------------- #
# 2026-12-25: silence is not a "no". An unanswered lookup is a timeout, so the
# scan's breaker sees it (the hung Gateway of 2026-12-24 reset it 14 times).
# --------------------------------------------------------------------------- #


class _SaysNothing:
    """IBKR answered: there is no such contract."""

    async def qualifyContractsAsync(self, *c: Any) -> Any:
        return [None]


async def test_an_unanswered_stock_qualify_is_a_timeout_not_a_refusal() -> None:
    with pytest.raises(contracts.NoAnswerError, match="timed out") as err:
        await contracts.qualify_stock_async(_NeverAnswers(), "AAPL", timeout=0.05)
    assert isinstance(err.value, TimeoutError)
    assert isinstance(err.value, ValueError)  # callers that catch the old error still do


async def test_an_answered_unknown_symbol_is_not_a_timeout() -> None:
    with pytest.raises(ValueError, match="Could not qualify stock contract") as err:
        await contracts.qualify_stock_async(_SaysNothing(), "NOPE", timeout=1)
    assert not isinstance(err.value, TimeoutError)


async def test_silent_option_qualification_raises_only_when_asked_to() -> None:
    option = contracts.build_option("AAPL", date(2027, 1, 15), 100.0, "P")
    kw: dict[str, Any] = {"chunk_timeout_seconds": 0.05, "throttle_seconds": 0, "cache": None}
    assert await contracts.qualify_options_async(_NeverAnswers(), [option], **kw) == []
    with pytest.raises(contracts.NoAnswerError):
        await contracts.qualify_options_async(
            _NeverAnswers(), [option], raise_if_silent=True, **kw
        )
    # an answer of "no such contract" is an answer
    assert (
        await contracts.qualify_options_async(
            _SaysNothing(), [option], raise_if_silent=True, **kw
        )
        == []
    )


async def test_silent_chain_parameters_raise_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.ibkr.market_data as md

    stock = SimpleNamespace(symbol="AAPL", secType="STK", conId=1)

    async def _stock(ib: Any, symbol: str) -> Any:
        return stock

    async def _spot(ib: Any, s: Any, symbol: str) -> float:
        return 100.0

    monkeypatch.setattr(md, "qualify_stock_async", _stock)
    monkeypatch.setattr(md, "_resolve_spot_async", _spot)
    monkeypatch.setattr(md, "REQUEST_TIMEOUT_SECONDS", 0.05)
    with pytest.raises(contracts.NoAnswerError, match="chain parameters"):
        await md.get_option_chain_quotes_async(_NeverAnswers(), "AAPL")
