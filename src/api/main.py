"""FastAPI application factory.

This process holds NO broker-API connection and therefore no clientId. It cannot reach IBKR,
by construction — see design §4.2, enforced by tests/test_web_fence.py.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routers import (
    claude_context,
    commands,
    community,
    discretionary,
    envelope,
    ledger,
    meta,
    news,
    options,
    pnl,
    portfolio,
    research,
    scoreboard,
    spreads,
    system,
    universe,
    value,
    watchlist,
)
from src.common.config import get_config

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    cfg = get_config()
    app = FastAPI(
        title="IBKR Income System — Web API",
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.research.api.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(404)
    async def _not_found(_request: Request, _exc: Exception) -> JSONResponse:
        """JSON, never HTML: the client parses every response as JSON."""
        return JSONResponse(status_code=404, content={"detail": "Not found"})

    app.include_router(meta.router)
    app.include_router(research.router)
    app.include_router(options.router)
    app.include_router(system.router)
    app.include_router(portfolio.router, prefix="/portfolio")
    app.include_router(pnl.router, prefix="/pnl")
    app.include_router(ledger.router)
    app.include_router(news.router)
    app.include_router(claude_context.router)
    app.include_router(spreads.router)
    app.include_router(value.router)
    app.include_router(universe.router)
    app.include_router(watchlist.router)
    app.include_router(envelope.router)
    app.include_router(discretionary.router)
    app.include_router(scoreboard.router)
    app.include_router(community.router)
    app.include_router(commands.router)
    return app
