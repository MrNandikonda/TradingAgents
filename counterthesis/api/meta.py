"""Health, the meta document the app boots from, and sign-in."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, TypeVar

from fastapi import APIRouter, Body, Depends, Request
from starlette.responses import Response

from counterthesis import BRAND_NAME, BRAND_TAGLINE, DISCLAIMER_SHORT, __version__
from counterthesis.api.auth import Authenticator, Caller, session_cookie
from counterthesis.api.deps import JsonObject, get_caller, get_ctx
from counterthesis.app_context import AppContext
from counterthesis.contracts import (
    ANALYST_AGENT,
    ANALYST_SECTION,
    ANALYSTS,
    DEPTH_PRESETS,
    RATINGS,
    SECTIONS,
    TEAMS,
)
from counterthesis.errors import ApiError
from counterthesis.security import SESSION_COOKIE, SESSION_TTL_SECONDS

router = APIRouter()

ENGINE_UNKNOWN: Dict[str, Any] = {"name": "TradingAgents", "version": None, "license": "Apache-2.0"}

T = TypeVar("T")


@router.get("/health", response_model=None)
def health() -> JsonObject:
    return {"status": "ok", "version": __version__}


@router.get("/meta", response_model=None)
def meta(ctx: AppContext = Depends(get_ctx), caller: Caller = Depends(get_caller)) -> JsonObject:
    # Without sign-in the document says what the product is, not what this
    # install holds: no key status and no licence holder.
    trusted = caller.authenticated
    tickers = _or(lambda: ctx.engine.demo_tickers(), [])
    license_state = dict(ctx.gate.state())
    if not trusted:
        license_state["holder"] = ""
    return {
        "brand": {"name": BRAND_NAME, "tagline": BRAND_TAGLINE, "version": __version__},
        "engine": _or(lambda: ctx.engine.engine_info(), ENGINE_UNKNOWN),
        "auth": {"required": ctx.config.auth_required, "authenticated": trusted},
        "disclaimer": DISCLAIMER_SHORT,
        "analysts": [
            {"id": analyst, "agent": ANALYST_AGENT[analyst], "section": ANALYST_SECTION[analyst]}
            for analyst in ANALYSTS
        ],
        "teams": [{"name": name, "agents": list(agents)} for name, agents in TEAMS],
        "sections": [{"key": s.key, "title": s.title, "agent": s.agent} for s in SECTIONS],
        "ratings": list(RATINGS),
        "depth_presets": dict(DEPTH_PRESETS),
        "providers": _or(lambda: _providers(ctx, trusted), []),
        "demo": {"available": bool(tickers), "tickers": tickers},
        "license": license_state,
        "checkout": {
            "pro_url": ctx.vendor["checkout"]["pro_url"],
            "team_url": ctx.vendor["checkout"]["team_url"],
            "pricing_url": ctx.vendor["pricing_url"],
            "support_url": ctx.vendor["support_url"],
        },
    }


def _providers(ctx: AppContext, with_key_status: bool) -> List[JsonObject]:
    providers = [dict(provider) for provider in ctx.engine.list_providers()]
    if not with_key_status:
        return providers
    statuses = {status["name"]: status for status in ctx.settings.key_statuses()}
    for provider in providers:
        status = statuses.get(provider["id"])
        provider["key_configured"] = bool(status and status["configured"])
        provider["key_source"] = status["source"] if status else None
    return providers


def _or(read: Callable[[], T], fallback: T) -> T:
    """``read()``, or ``fallback`` when the engine cannot be loaded: the app must still open."""
    try:
        return read()
    except ApiError:
        return fallback


@router.post("/auth/login", status_code=204, response_model=None)
def login(request: Request, body: JsonObject = Body(...), ctx: AppContext = Depends(get_ctx)) -> Response:
    token = _authenticator(request).login(_client_of(request), body.get("password"))
    response = Response(status_code=204)
    if token is not None:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=SESSION_TTL_SECONDS,
            path="/",
            httponly=True,
            samesite="strict",
            secure=_is_https(request, ctx),
        )
    return response


@router.post("/auth/logout", status_code=204, response_model=None)
def logout(request: Request, ctx: AppContext = Depends(get_ctx)) -> Response:
    _authenticator(request).logout(session_cookie(request.headers))
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="strict", secure=_is_https(request, ctx)
    )
    return response


def _authenticator(request: Request) -> Authenticator:
    authenticator: Authenticator = request.app.state.authenticator
    return authenticator


def _client_of(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _is_https(request: Request, ctx: AppContext) -> bool:
    """Whether the browser reaches this server over TLS, directly or through a proxy."""
    return request.url.scheme == "https" or (ctx.config.base_url or "").startswith("https://")
