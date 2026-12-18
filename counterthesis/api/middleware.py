"""The security layer every request passes through.

In order: the ``Host`` check (DNS rebinding), the remote-client check of an
open server, the request size limit, authentication, the cross-site request
checks for anything that changes state, and sign-in for the API. Every
response leaves with the security headers, and API responses are never cached.

It is a plain ASGI middleware, so it also covers streamed responses and static
files, and it is the last stop for an exception nothing else handled.
"""

from __future__ import annotations

import ipaddress
import logging
from typing import Optional, Tuple
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from counterthesis.api.auth import TOKEN, Authenticator
from counterthesis.api.errors import error_response, internal_error_response
from counterthesis.app_context import AppContext
from counterthesis.config import Config
from counterthesis.errors import ApiError, auth_required, forbidden, validation_error
from counterthesis.security import SECURITY_HEADERS, host_allowed, origin_allowed, split_host_port

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 1024 * 1024
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PUBLIC_API_PATHS = frozenset({"/api/health", "/api/meta", "/api/auth/login", "/api/auth/logout"})
JSON_MEDIA_TYPE = "application/json"
WEBSOCKET_POLICY_VIOLATION = 1008

TOO_LARGE_MESSAGE = "The request is too large. The limit is 1 MB."
CROSS_SITE_MESSAGE = (
    "This request came from another site, so it was refused. "
    "If this server is behind a reverse proxy, set CT_BASE_URL to its public address."
)


def is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, *, ctx: AppContext, authenticator: Authenticator) -> None:
        self._app = app
        self._config = ctx.config
        self._authenticator = authenticator
        self._known_hosts = _known_hosts(ctx.config)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            # The app has no WebSocket endpoints; none may open unchecked.
            await send({"type": "websocket.close", "code": WEBSOCKET_POLICY_VIOLATION})
            return
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        api = is_api_path(scope["path"])
        started = False

        async def send_secured(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS:
                    headers[name] = value
                if api:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self._admit(scope, api)
            await self._app(scope, _size_limited(receive), send_secured)
            return
        except ApiError as exc:
            if started:
                raise
            response = error_response(exc)
        except Exception:
            if started:
                raise
            logger.exception("Unhandled error while answering %s %s", scope["method"], scope["path"])
            response = internal_error_response()
        await response(scope, receive, send_secured)

    async def _admit(self, scope: Scope, api: bool) -> None:
        """Raise the right ``ApiError`` unless this request may go ahead."""
        headers = Headers(scope=scope)
        self._check_host(headers.get("host"))
        self._check_client(scope)
        _check_declared_size(headers.get("content-length"))
        caller = await self._authenticator.identify(headers)
        scope.setdefault("state", {})["caller"] = caller
        if scope["method"] in UNSAFE_METHODS and caller.kind != TOKEN:
            self._check_same_site(headers)
        if api and not caller.authenticated and scope["path"] not in PUBLIC_API_PATHS:
            raise auth_required()

    def _check_host(self, host_header: Optional[str]) -> None:
        """Refuse a ``Host`` this server was not told about.

        Without sign-in this is what stops DNS rebinding: a hostile page can
        point its own name at this machine, but cannot change the ``Host`` the
        browser sends. A bare IP address cannot be rebound, so a server that
        was opened to the network on purpose also answers to those. With
        sign-in the session cookie already binds the browser to one host, and
        the check applies only when ``CT_ALLOWED_HOSTS`` is set.
        """
        config = self._config
        if config.auth_required and not config.allowed_hosts:
            return
        if host_allowed(host_header, self._known_hosts):
            return
        host = split_host_port(host_header)[0] if host_header else ""
        if not config.auth_required and not config.is_loopback and _is_ip_address(host):
            return
        raise forbidden(
            f"This server does not answer to the host name {host[:100] or '(none)'}. "
            "To allow it, add it to CT_ALLOWED_HOSTS and restart."
        )

    def _check_client(self, scope: Scope) -> None:
        """An open, loopback-only server answers this computer alone."""
        config = self._config
        if config.auth_required or config.allow_no_auth:
            return
        client = scope.get("client")
        if client and _is_ip_address(client[0]) and not ipaddress.ip_address(client[0]).is_loopback:
            raise forbidden(
                "This server only answers requests from the computer it runs on. "
                "Set CT_PASSWORD to require sign-in before opening it to other machines."
            )

    def _check_same_site(self, headers: Headers) -> None:
        """Cross-site request forgery checks for requests that change state."""
        if _has_body(headers) and _media_type(headers.get("content-type")) != JSON_MEDIA_TYPE:
            raise forbidden("Send the request body as JSON, with the header Content-Type: application/json.")
        origin = headers.get("origin")
        if origin is not None and not origin_allowed(origin, headers.get("host"), self._config.base_url):
            raise forbidden(CROSS_SITE_MESSAGE)
        if headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
            raise forbidden(CROSS_SITE_MESSAGE)


def _known_hosts(config: Config) -> Tuple[str, ...]:
    """The names this server answers to besides loopback ones: ``CT_ALLOWED_HOSTS`` and the host of ``CT_BASE_URL``."""
    base_host = urlsplit(config.base_url).hostname if config.base_url else None
    return (*config.allowed_hosts, *([base_host.lower()] if base_host else []))


def _check_declared_size(content_length: Optional[str]) -> None:
    if content_length is None:
        return
    try:
        declared = int(content_length)
    except ValueError:
        raise validation_error("The Content-Length header is not a number.") from None
    if declared > MAX_BODY_BYTES:
        raise ApiError(413, "payload_too_large", TOO_LARGE_MESSAGE)


def _size_limited(receive: Receive) -> Receive:
    """Stop reading a body that outgrows the limit without declaring its size."""
    seen = 0

    async def limited() -> Message:
        nonlocal seen
        message = await receive()
        if message["type"] == "http.request":
            seen += len(message.get("body", b""))
            if seen > MAX_BODY_BYTES:
                # An HTTPException, so that it passes through the framework's
                # body parsing and reaches the error handlers unchanged.
                raise HTTPException(status_code=413, detail=TOO_LARGE_MESSAGE)
        return message

    return limited


def _has_body(headers: Headers) -> bool:
    return "transfer-encoding" in headers or headers.get("content-length", "0").strip() not in ("", "0")


def _media_type(content_type: Optional[str]) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def _is_ip_address(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True
