"""Dependencies shared by the routers (and by the commercial package's routers).

The ``Annotated`` aliases are how a route asks for them::

    @router.get("/things", response_model=None)
    def list_things(ctx: Ctx, caller: SignedIn) -> JsonObject: ...
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Body, Depends, Request

from counterthesis.api.auth import ANONYMOUS, Caller
from counterthesis.app_context import AppContext
from counterthesis.errors import auth_required, pro_required

JsonObject = dict[str, Any]


def get_ctx(request: Request) -> AppContext:
    """The application context created by ``create_app``."""
    ctx: AppContext = request.app.state.ctx
    return ctx


def get_caller(request: Request) -> Caller:
    """Who is calling, as worked out by the security middleware."""
    caller: Caller = getattr(request.state, "caller", ANONYMOUS)
    return caller


Ctx = Annotated[AppContext, Depends(get_ctx)]
CurrentCaller = Annotated[Caller, Depends(get_caller)]


def require_auth(caller: CurrentCaller) -> Caller:
    """401 unless the caller is signed in (or the server needs no sign-in)."""
    if not caller.authenticated:
        raise auth_required()
    return caller


SignedIn = Annotated[Caller, Depends(require_auth)]
# The request body, which must be a JSON object.
JsonBody = Annotated[JsonObject, Body()]


def require_feature(name: str) -> Callable[..., None]:
    """A dependency that answers 402 ``pro_required`` unless the licence allows ``name``."""

    def dependency(ctx: Ctx, caller: SignedIn) -> None:
        if not ctx.gate.allows(name):
            raise pro_required(name)

    return dependency
