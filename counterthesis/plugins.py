"""Loading the commercial package, when one is installed.

``counterthesis_pro`` (a separately installed distribution) is tried first,
then ``counterthesis.ee`` (shipped inside this package). The first one found
has its ``register(app, ctx)`` called. A package that fails to import or to
register is logged and undone, and the app starts as the community edition.
"""

from __future__ import annotations

import importlib
import logging
from types import ModuleType
from typing import Any, Optional, Tuple

from counterthesis.app_context import AppContext

logger = logging.getLogger(__name__)

PLUGIN_MODULES: Tuple[str, ...] = ("counterthesis_pro", "counterthesis.ee")


def load_plugins(app: Any, ctx: AppContext) -> Optional[str]:
    """Register the first commercial package found. Returns its module name."""
    for name in PLUGIN_MODULES:
        try:
            module = _find(name)
        except Exception:
            logger.exception("The commercial package %s failed to load; starting as community edition", name)
            return None
        if module is None:
            continue
        snapshot = _Snapshot(app, ctx)
        try:
            module.register(app, ctx)
        except Exception:
            snapshot.restore()
            logger.exception("The commercial package %s failed to register; starting as community edition", name)
            return None
        logger.info("Loaded the commercial package %s", name)
        return name
    logger.info("Community edition: no commercial package is installed")
    return None


def _find(name: str) -> Optional[ModuleType]:
    """Import ``name``; ``None`` when it simply is not installed."""
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        missing = exc.name or ""
        if name == missing or name.startswith(f"{missing}."):
            return None
        raise  # the package exists but one of its own imports is missing
    if getattr(module, "__file__", None) is None and not hasattr(module, "register"):
        return None  # an empty directory imports as a namespace package
    return module


class _Snapshot:
    """What a plugin may change, so a failed registration can be undone."""

    def __init__(self, app: Any, ctx: AppContext) -> None:
        self._app = app
        self._ctx = ctx
        self._routes = list(app.router.routes)
        self._exception_handlers = dict(app.exception_handlers)
        self._middleware = list(app.user_middleware)
        self._gate = ctx.gate
        self._token_verifier = ctx.token_verifier
        self._exporters = dict(ctx.exporters)
        self._startup_hooks = list(ctx.startup_hooks)
        self._shutdown_hooks = list(ctx.shutdown_hooks)
        self._listeners = list(ctx.runs.listeners)

    def restore(self) -> None:
        self._app.router.routes[:] = self._routes
        self._app.exception_handlers.clear()
        self._app.exception_handlers.update(self._exception_handlers)
        self._app.user_middleware[:] = self._middleware
        self._ctx.gate = self._gate
        self._ctx.token_verifier = self._token_verifier
        self._ctx.exporters.clear()
        self._ctx.exporters.update(self._exporters)
        self._ctx.startup_hooks[:] = self._startup_hooks
        self._ctx.shutdown_hooks[:] = self._shutdown_hooks
        self._ctx.runs.listeners[:] = self._listeners
