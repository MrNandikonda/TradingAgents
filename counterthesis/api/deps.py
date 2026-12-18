"""Dependencies shared by the routers (and by the commercial package's routers)."""

from __future__ import annotations

from typing import Any, Callable, Dict

from fastapi import Depends, Request

from counterthesis.api.auth import ANONYMOUS, Caller
from counterthesis.app_context import AppContext
from counterthesis.errors import auth_required, pro_required

JsonObject = Dict[str, Any]


def get_ctx(request: Request) -> AppContext:
    """The application context created by ``create_app``."""
    ctx: AppContext = request.app.state.ctx
    return ctx


def get_caller(request: Request) -> Caller:
    """Who is calling, as worked out by the security middleware."""
    caller: Caller = getattr(request.state, "caller", ANONYMOUS)
    return caller


def require_auth(caller: Caller = Depends(get_caller)) -> Caller:
    """401 unless the caller is signed in (or the server needs no sign-in)."""
    if not caller.authenticated:
        raise auth_required()
    return caller


def require_feature(name: str) -> Callable[..., None]:
    """A dependency that answers 402 ``pro_required`` unless the licence allows ``name``."""

    def dependency(ctx: AppContext = Depends(get_ctx), caller: Caller = Depends(require_auth)) -> None:
        if not ctx.gate.allows(name):
            raise pro_required(name)

    return dependency
