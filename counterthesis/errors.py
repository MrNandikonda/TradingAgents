"""API errors: one exception type that renders as the API.md error envelope.

Every layer below the HTTP routes raises :class:`ApiError` (or the contracts'
``ValidationError`` / ``EngineError``); ``counterthesis.api.errors`` turns them
into ``{"error": {"code", "message", "field"}}`` with the matching status.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional


class ApiError(Exception):
    """A failure with an HTTP status and a message that is safe to show."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        field: Optional[str] = None,
        extra: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field = field
        self.extra: Dict[str, Any] = dict(extra or {})
        self.headers: Dict[str, str] = dict(headers or {})

    def body(self) -> Dict[str, Any]:
        return error_body(self.code, self.message, field=self.field, extra=self.extra)


def error_body(
    code: str,
    message: str,
    *,
    field: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """The error envelope. ``field`` is present only when the input is known.

    ``extra`` entries (``feature`` on ``pro_required``) are written both inside
    ``error`` and beside it, so a client finds them in either place.
    """
    error: Dict[str, Any] = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    body: Dict[str, Any] = {"error": error}
    for key, value in (extra or {}).items():
        error.setdefault(key, value)
        body.setdefault(key, value)
    return body


def validation_error(message: str, field: Optional[str] = None, *, code: str = "validation_error") -> ApiError:
    return ApiError(400, code, message, field=field)


def auth_required(message: str = "Sign in to continue.") -> ApiError:
    return ApiError(401, "auth_required", message)


def pro_required(feature: str) -> ApiError:
    return ApiError(
        402,
        "pro_required",
        "This feature needs a Pro licence or an active trial.",
        extra={"feature": feature},
    )


def forbidden(message: str) -> ApiError:
    return ApiError(403, "forbidden", message)


def not_found(message: str = "Not found.") -> ApiError:
    return ApiError(404, "not_found", message)


def conflict(message: str) -> ApiError:
    return ApiError(409, "conflict", message)


def rate_limited(message: str, retry_after: Optional[int] = None) -> ApiError:
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return ApiError(429, "rate_limited", message, headers=headers)


def unavailable(message: str) -> ApiError:
    return ApiError(503, "unavailable", message)
