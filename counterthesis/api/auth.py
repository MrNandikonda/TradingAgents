"""Who is calling: open access, a signed-in browser session or an API token."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import cookie_parser

from counterthesis.app_context import AppContext
from counterthesis.contracts import ValidationError
from counterthesis.errors import auth_required, rate_limited
from counterthesis.security import (
    SESSION_COOKIE,
    LoginRateLimiter,
    SessionSigner,
    password_matches,
)

logger = logging.getLogger(__name__)

BEARER_PREFIX = "bearer "
TOKEN_PREFIX = "ct_"

OPEN = "open"
SESSION = "session"
TOKEN = "token"


@dataclass(frozen=True)
class Caller:
    """How a request was authenticated.

    ``kind`` is ``"open"`` on a server that needs no sign-in, ``"session"``
    for a signed-in browser, ``"token"`` for an API token and ``None`` for a
    caller who has not signed in.
    """

    kind: Optional[str] = None

    @property
    def authenticated(self) -> bool:
        return self.kind is not None


ANONYMOUS = Caller()


class Authenticator:
    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        password = ctx.config.password
        self._sessions = SessionSigner.open(ctx.db, ctx.config.data_dir, password) if password else None
        self._limiter = LoginRateLimiter()

    async def identify(self, headers: Headers) -> Caller:
        """Work out who sent these request headers. 401 for a bad API token."""
        token = _api_token(headers.get("authorization"))
        if token is not None:
            verifier = self._ctx.token_verifier
            if verifier is None or not await run_in_threadpool(verifier, token):
                raise auth_required("This API token is not valid.")
            return Caller(TOKEN)
        if self._sessions is None:
            return Caller(OPEN)
        if self._sessions.verify(session_cookie(headers)):
            return Caller(SESSION)
        return ANONYMOUS

    def login(self, client: str, password: Any) -> Optional[str]:
        """Check the password; return a new session token (``None`` when no sign-in is needed).

        ``client`` identifies the caller for rate limiting: five wrong
        passwords within five minutes lock it out until the oldest one ages.
        """
        expected = self._ctx.config.password
        if expected is None or self._sessions is None:
            return None
        wait = self._limiter.retry_after(client)
        if wait:
            minutes = max(1, round(wait / 60))
            raise rate_limited(
                f"Too many wrong passwords. Try again in about {minutes} minute{'s' if minutes != 1 else ''}.",
                retry_after=wait,
            )
        if not isinstance(password, str) or not password:
            raise ValidationError("password", "Enter the password.")
        if not password_matches(password, expected):
            self._limiter.record_failure(client)
            logger.warning("A sign-in attempt from %s used a wrong password", client)
            raise auth_required("That password is not correct.")
        self._limiter.reset(client)
        return self._sessions.issue()

    def logout(self, token: Optional[str]) -> None:
        """End the session ``token`` belongs to, on every device that holds it."""
        if self._sessions is not None:
            self._sessions.revoke(token)


def session_cookie(headers: Headers) -> Optional[str]:
    raw = headers.get("cookie")
    return cookie_parser(raw).get(SESSION_COOKIE) if raw else None


def _api_token(authorization: Optional[str]) -> Optional[str]:
    """The Counterthesis token of an ``Authorization`` header, if it carries one.

    Other schemes and foreign bearer tokens (a proxy's own sign-in, say) are
    not ours to judge and are ignored.
    """
    if not authorization or not authorization[: len(BEARER_PREFIX)].lower() == BEARER_PREFIX:
        return None
    token = authorization[len(BEARER_PREFIX) :].strip()
    return token if token.startswith(TOKEN_PREFIX) else None
