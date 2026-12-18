"""The one place where a failure becomes an HTTP response.

Every error leaves the server as ``{"error": {"code", "message", "field"}}``
(API.md) with a matching status. Messages are written for the person using the
app; the details of an unexpected failure go to the log and never to the client.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from http import HTTPStatus
from typing import Any, TypeVar, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.routing import Match
from starlette.types import ExceptionHandler

from counterthesis.contracts import EngineError, ValidationError
from counterthesis.errors import ApiError, error_body, validation_error
from counterthesis.runs import ENGINE_FAILURE_CODE

logger = logging.getLogger(__name__)

E = TypeVar("E", bound=Exception)

INTERNAL_CODE = "internal_error"
INTERNAL_MESSAGE = "The server hit an unexpected problem. The details are in its log."

_CODES = {
    400: "validation_error",
    401: "auth_required",
    402: "pro_required",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    429: "rate_limited",
}
_MESSAGES = {
    400: "The server could not read this request.",
    401: "Sign in to continue.",
    402: "This feature needs a Pro licence or an active trial.",
    403: "This request is not allowed.",
    404: "There is nothing at this address.",
    405: "This address does not accept {method} requests.",
    409: "That is no longer possible because the state has changed.",
    413: "The request is too large.",
    429: "Too many requests. Wait a moment, then try again.",
}
# The framework's wording for a body it could not decode at all (not UTF-8, say).
_FRAMEWORK_DETAILS = {"There was an error parsing the body": "The request body is not valid JSON."}
_INPUT_LOCATIONS = ("body", "query", "path", "header", "cookie")
_BODYLESS_STATUSES = (204, 304)
_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")


def error_response(exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=exc.status, headers=exc.headers or None)


def internal_error_response() -> JSONResponse:
    return JSONResponse(error_body(INTERNAL_CODE, INTERNAL_MESSAGE), status_code=500)


def install_error_handlers(app: FastAPI) -> None:
    _handle(app, ApiError, _on_api_error)
    _handle(app, ValidationError, _on_validation_error)
    _handle(app, EngineError, _on_engine_error)
    _handle(app, RequestValidationError, _on_request_validation_error)
    _handle(app, HTTPException, _on_http_exception)


def _handle(app: FastAPI, kind: type[E], handler: Callable[[Request, E], Awaitable[Response]]) -> None:
    # The framework types a handler as taking any exception; it calls each only with its own kind.
    app.add_exception_handler(kind, cast(ExceptionHandler, handler))


async def _on_api_error(request: Request, exc: ApiError) -> Response:
    return error_response(exc)


async def _on_validation_error(request: Request, exc: ValidationError) -> Response:
    return error_response(validation_error(exc.message, exc.field))


async def _on_engine_error(request: Request, exc: EngineError) -> Response:
    """An engine failure during a request: its message is written for the user."""
    status = 500 if exc.code == ENGINE_FAILURE_CODE else 400
    return JSONResponse(error_body(exc.code, exc.message), status_code=status)


async def _on_request_validation_error(request: Request, exc: RequestValidationError) -> Response:
    return error_response(request_validation_error(exc.errors()))


async def _on_http_exception(request: Request, exc: HTTPException) -> Response:
    status = exc.status_code
    headers: dict[str, str] = dict(exc.headers or {})
    if status < 400 or status in _BODYLESS_STATUSES:
        return Response(status_code=status, headers=headers)
    if status >= 500:
        return JSONResponse(error_body(INTERNAL_CODE, INTERNAL_MESSAGE), status_code=status, headers=headers)
    if status == 405:
        allowed = _allowed_methods(request)
        if allowed:
            headers["Allow"] = ", ".join(allowed)
    if _is_custom_detail(status, exc.detail):
        message = _FRAMEWORK_DETAILS.get(exc.detail, exc.detail)
    else:
        message = _default_message(status, request.method)
    return JSONResponse(error_body(_code_for(status), message), status_code=status, headers=headers)


def _allowed_methods(request: Request) -> list[str]:
    """Every method some route accepts at this path.

    The router answers 405 from the first route that knows the path, which
    names only that route's methods; ``Allow`` should list them all.
    """
    routes = request.app.router.routes
    return [
        method
        for method in _METHODS
        if any(route.matches({**request.scope, "method": method})[0] == Match.FULL for route in routes)
    ]


def request_validation_error(errors: Sequence[Any]) -> ApiError:
    """Describe the first problem FastAPI found, without echoing the input."""
    first: Mapping[str, Any] = errors[0] if errors and isinstance(errors[0], Mapping) else {}
    location = tuple(first.get("loc") or ())
    if first.get("type") == "json_invalid":
        return validation_error("The request body is not valid JSON.")
    if location == ("body",):
        return validation_error(
            "Send a JSON object in the request body, with the header Content-Type: application/json."
        )
    names = location[1:] if location and location[0] in _INPUT_LOCATIONS else location
    field = ".".join(str(name) for name in names) or None
    return validation_error(_plain_reason(field, str(first.get("msg") or "The value is not valid.")), field)


def _plain_reason(field: str | None, reason: str) -> str:
    if field is None:
        return reason
    if reason == "Field required":
        return f"{field} is required."
    if reason.startswith("Input should be "):
        return f"{field} should be {reason[len('Input should be '):]}."
    return f"{field}: {reason}"


def _code_for(status: int) -> str:
    try:
        return _CODES.get(status) or HTTPStatus(status).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "validation_error"


def _default_message(status: int, method: str) -> str:
    return _MESSAGES.get(status, _MESSAGES[400]).format(method=method)


def _is_custom_detail(status: int, detail: Any) -> bool:
    """True when a route supplied its own text rather than the bare HTTP phrase."""
    if not isinstance(detail, str) or not detail.strip():
        return False
    try:
        return detail != HTTPStatus(status).phrase
    except ValueError:
        return True
