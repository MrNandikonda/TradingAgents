"""Builds the FastAPI application."""

from __future__ import annotations

import inspect
import logging
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.telemetry import TelemetryConfig
from starlette.concurrency import run_in_threadpool

from counterthesis import BRAND_NAME, __version__
from counterthesis.api import demo, license, meta, quotes, runs, settings
from counterthesis.api.auth import Authenticator
from counterthesis.api.errors import install_error_handlers
from counterthesis.api.fallback import Fallback
from counterthesis.api.middleware import SecurityMiddleware
from counterthesis.app_context import AppContext, Hook, create_context
from counterthesis.config import Config
from counterthesis.engine_port import EnginePort
from counterthesis.plugins import load_plugins

logger = logging.getLogger(__name__)

API_PREFIX = "/api"

# FastAPI can export OpenTelemetry data on its own. It stays off: nothing about
# a request leaves this machine.
TELEMETRY_OFF: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}


def create_app(config: Config | None = None, engine: EnginePort | None = None) -> FastAPI:
    """The Counterthesis server for ``config`` (read from ``CT_*`` when omitted).

    ``engine`` replaces the adapter to ``counterthesis.engine``; tests pass a
    fake with the same methods. The services are on ``app.state.ctx``.
    """
    ctx = create_context(config or Config.from_env(), engine)
    app = FastAPI(
        title=BRAND_NAME,
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan(ctx),
        telemetry=TELEMETRY_OFF,
    )
    authenticator = Authenticator(ctx)
    app.state.ctx = ctx
    app.state.authenticator = authenticator
    install_error_handlers(app)
    for module in (meta, runs, demo, quotes, settings, license):
        app.include_router(module.router, prefix=API_PREFIX)
    load_plugins(app, ctx)
    # The fallback of the router, not a mount: API routes always win, in
    # whatever order they were added.
    app.router.default = Fallback(ctx)
    app.add_middleware(SecurityMiddleware, ctx=ctx, authenticator=authenticator)
    return app


def _lifespan(ctx: AppContext) -> Callable[[FastAPI], Any]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await run_in_threadpool(ctx.runs.start)
        await _run_hooks(ctx.startup_hooks, "startup")
        try:
            yield
        finally:
            await _run_hooks(reversed(ctx.shutdown_hooks), "shutdown")
            await run_in_threadpool(ctx.runs.shutdown)
            ctx.db.close()

    return lifespan


async def _run_hooks(hooks: Iterable[Hook], phase: str) -> None:
    """Call each hook on the event loop; one that fails is logged and the rest still run."""
    for hook in list(hooks):
        try:
            result = hook()
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception("A %s hook failed", phase)
