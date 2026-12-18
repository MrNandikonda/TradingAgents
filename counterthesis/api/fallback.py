"""What answers a request that no route claimed.

Outside the API that is the browser app. Inside it, the address of a paid
feature answers 402 ``pro_required`` while this install may not use the
feature (the community edition has none of those routes), so a client can tell
"this needs Pro" from "there is nothing here".
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

from counterthesis.api.static import WebApp
from counterthesis.app_context import AppContext
from counterthesis.errors import pro_required
from counterthesis.features import feature_of_path


class Fallback:
    def __init__(self, ctx: AppContext, web: ASGIApp | None = None) -> None:
        # The gate is read from the context on each request: the commercial package replaces it.
        self._ctx = ctx
        self._web: ASGIApp = web or WebApp()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            feature = feature_of_path(scope["path"])
            if feature is not None and not self._ctx.gate.allows(feature):
                raise pro_required(feature)
        await self._web(scope, receive, send)
