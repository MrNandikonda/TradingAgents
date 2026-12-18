"""Secrets at rest, sign-in sessions and request-origin checks.

Nothing here logs or returns a secret value. Stored keys are encrypted with a
Fernet key kept in ``<data_dir>/secret.key`` (owner-only); sessions are signed
with a separate random secret in ``<data_dir>/session.key``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import stat
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from counterthesis.config import is_loopback_host
from counterthesis.contracts import iso_now
from counterthesis.db import Database

logger = logging.getLogger(__name__)

SECRET_KEY_FILE = "secret.key"
SESSION_KEY_FILE = "session.key"
SESSION_COOKIE = "ct_session"
SESSION_TTL_SECONDS = 14 * 24 * 60 * 60
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 5 * 60
MIN_HINT_SOURCE_LENGTH = 12

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS: Tuple[Tuple[str, str], ...] = (
    ("Content-Security-Policy", CONTENT_SECURITY_POLICY),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
)


class SecretKeyError(RuntimeError):
    """The key file in the data directory cannot be used."""


# -- files -------------------------------------------------------------------


def _chmod(path: Path, mode: int) -> None:
    """Restrict a path to its owner. A no-op where the platform has no modes."""
    try:
        if stat.S_IMODE(path.stat().st_mode) != mode:
            path.chmod(mode)
    except OSError:
        logger.debug("Could not set permissions on %s", path, exc_info=True)


def secure_mkdir(path: Path) -> None:
    """Create a directory only its owner can enter."""
    path.mkdir(parents=True, exist_ok=True)
    _chmod(path, 0o700)


def read_or_create_secret(path: Path, factory: Callable[[], bytes]) -> bytes:
    """Return the secret stored at ``path``, creating it (mode 0600) if absent."""
    existing = _read_secret(path)
    if existing:
        _chmod(path, 0o600)
        return existing
    data = factory()
    binary = getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary, 0o600)
    except FileExistsError:
        # Another process is creating it right now, or a previous start died
        # before writing. Give the other writer a moment, then take over.
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            existing = _read_secret(path)
            if existing:
                return existing
            time.sleep(0.02)
        fd = os.open(str(path), os.O_WRONLY | os.O_TRUNC | binary)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    _chmod(path, 0o600)
    return data


def _read_secret(path: Path) -> bytes:
    try:
        return path.read_bytes().strip()
    except FileNotFoundError:
        return b""


# -- stored secrets ----------------------------------------------------------


def mask_hint(value: str) -> str:
    """Display form of a secret: its last four characters, or nothing if it is short."""
    return f"…{_hint_tail(value)}"


def _hint_tail(value: str) -> str:
    return value[-4:] if len(value) >= MIN_HINT_SOURCE_LENGTH else ""


class SecretStore:
    """Encrypted name -> value storage in the ``secrets`` table."""

    def __init__(self, db: Database, key: bytes) -> None:
        self._db = db
        try:
            self._fernet = Fernet(key)
        except (ValueError, TypeError) as exc:
            raise SecretKeyError(
                f"The encryption key file {SECRET_KEY_FILE} in the data directory is damaged. "
                "Restore it from a backup, or delete it and enter your API keys again."
            ) from exc
        self._unreadable: Set[str] = set()

    @classmethod
    def open(cls, db: Database, data_dir: Path) -> "SecretStore":
        return cls(db, read_or_create_secret(data_dir / SECRET_KEY_FILE, Fernet.generate_key))

    def set(self, name: str, value: str) -> None:
        ciphertext = self._fernet.encrypt(value.encode("utf-8"))
        self._db.execute(
            "INSERT INTO secrets (name, ciphertext, hint, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (name) DO UPDATE SET ciphertext = excluded.ciphertext, "
            "hint = excluded.hint, updated_at = excluded.updated_at",
            (name, ciphertext, _hint_tail(value), iso_now()),
        )
        self._unreadable.discard(name)

    def get(self, name: str) -> Optional[str]:
        row = self._db.query_one("SELECT ciphertext FROM secrets WHERE name = ?", (name,))
        if row is None:
            return None
        try:
            return self._fernet.decrypt(bytes(row["ciphertext"])).decode("utf-8")
        except InvalidToken:
            if name not in self._unreadable:
                self._unreadable.add(name)
                logger.warning(
                    "The stored secret %s cannot be decrypted with the current %s; enter it again.",
                    name,
                    SECRET_KEY_FILE,
                )
            return None

    def hint(self, name: str) -> Optional[str]:
        """Masked display form (``…a1B2``) of a stored secret, never the value."""
        tail = self._db.scalar("SELECT hint FROM secrets WHERE name = ?", (name,))
        return None if tail is None else f"…{tail}"

    def delete(self, name: str) -> bool:
        self._unreadable.discard(name)
        return self._db.execute("DELETE FROM secrets WHERE name = ?", (name,)).rowcount > 0

    def names(self, prefix: str = "") -> List[str]:
        rows = self._db.query("SELECT name FROM secrets ORDER BY name")
        return [row["name"] for row in rows if row["name"].startswith(prefix)]


# -- password and sessions ---------------------------------------------------


def password_matches(candidate: str, expected: str) -> bool:
    """Constant-time comparison that does not leak the length of either side."""
    return hmac.compare_digest(
        hashlib.sha256(candidate.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


class SessionSigner:
    """Issues and checks the signed, expiring ``ct_session`` cookie value.

    The signing key mixes the server secret with the password, so changing
    ``CT_PASSWORD`` signs everyone out. Signing out revokes the session id
    until it would have expired anyway.
    """

    _REVOKED_META_KEY = "revoked_sessions"

    def __init__(
        self,
        secret: bytes,
        password: str,
        db: Database,
        *,
        ttl_seconds: int = SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key = hmac.new(secret, b"ct-session-v1\x00" + password.encode("utf-8"), hashlib.sha256).digest()
        self._db = db
        self._clock = clock
        self._lock = threading.Lock()
        self.ttl_seconds = ttl_seconds
        self._revoked: Dict[str, int] = self._load_revoked()

    @classmethod
    def open(cls, db: Database, data_dir: Path, password: str) -> "SessionSigner":
        secret = read_or_create_secret(data_dir / SESSION_KEY_FILE, lambda: secrets.token_hex(32).encode("ascii"))
        return cls(secret, password, db)

    def issue(self) -> str:
        expires = int(self._clock()) + self.ttl_seconds
        payload = f"v1.{expires}.{secrets.token_urlsafe(12)}"
        return f"{payload}.{self._sign(payload)}"

    def verify(self, token: Optional[str]) -> bool:
        parsed = self._parse(token)
        if parsed is None:
            return False
        session_id, _ = parsed
        with self._lock:
            return session_id not in self._revoked

    def revoke(self, token: Optional[str]) -> None:
        parsed = self._parse(token)
        if parsed is None:
            return
        session_id, expires = parsed
        now = int(self._clock())
        with self._lock:
            self._revoked = {sid: exp for sid, exp in self._revoked.items() if exp > now}
            self._revoked[session_id] = expires
            snapshot = dict(self._revoked)
        self._db.set_meta(self._REVOKED_META_KEY, json.dumps(snapshot))

    def _sign(self, payload: str) -> str:
        digest = hmac.new(self._key, payload.encode("ascii"), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

    def _parse(self, token: Optional[str]) -> Optional[Tuple[str, int]]:
        """Return ``(session_id, expires)`` for a well-signed, unexpired token."""
        if not token or len(token) > 256 or not token.isascii():
            return None
        parts = token.split(".")
        if len(parts) != 4 or parts[0] != "v1" or not parts[1].isdigit():
            return None
        payload = ".".join(parts[:3])
        if not hmac.compare_digest(self._sign(payload), parts[3]):
            return None
        expires = int(parts[1])
        if expires <= self._clock():
            return None
        return parts[2], expires

    def _load_revoked(self) -> Dict[str, int]:
        raw = self._db.get_meta(self._REVOKED_META_KEY)
        if not raw:
            return {}
        try:
            stored = json.loads(raw)
        except ValueError:
            return {}
        now = int(self._clock())
        return {str(sid): int(exp) for sid, exp in stored.items() if isinstance(exp, int) and exp > now}


class LoginRateLimiter:
    """Blocks a client after too many wrong passwords in a sliding window."""

    _MAX_CLIENTS = 10_000

    def __init__(
        self,
        max_failures: int = LOGIN_MAX_FAILURES,
        window_seconds: float = LOGIN_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._window = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: Dict[str, Deque[float]] = {}

    def retry_after(self, client: str) -> int:
        """Seconds until ``client`` may try again; 0 when it is not blocked."""
        with self._lock:
            attempts = self._recent(client)
            if len(attempts) < self._max_failures:
                return 0
            return max(1, int(attempts[0] + self._window - self._clock()) + 1)

    def record_failure(self, client: str) -> None:
        with self._lock:
            attempts = self._recent(client)
            attempts.append(self._clock())
            self._failures[client] = attempts
            if len(self._failures) > self._MAX_CLIENTS:
                self._evict()

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def _recent(self, client: str) -> Deque[float]:
        attempts = self._failures.get(client)
        if attempts is None:
            return deque()
        cutoff = self._clock() - self._window
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            self._failures.pop(client, None)
        return attempts

    def _evict(self) -> None:
        for client in list(self._failures):
            self._recent(client)
        while len(self._failures) > self._MAX_CLIENTS:
            self._failures.pop(next(iter(self._failures)))


# -- host and origin ---------------------------------------------------------

_DEFAULT_PORTS = {"http": 80, "https": 443}


def split_host_port(value: str) -> Tuple[str, Optional[str]]:
    """Split a ``Host`` header into a lower-case host and an optional port."""
    text = value.strip().lower()
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return text.strip("[]"), None
        rest = text[end + 1 :]
        return text[1:end], rest[1:] if rest.startswith(":") and len(rest) > 1 else None
    if text.count(":") == 1:
        host, port = text.split(":")
        return host.rstrip("."), port or None
    return text.rstrip("."), None


def host_allowed(host_header: Optional[str], extra_hosts: Sequence[str]) -> bool:
    """True when the ``Host`` header names this machine or a configured host.

    Loopback names always pass. ``extra_hosts`` entries are exact names,
    ``.example.com`` suffixes, or ``*`` for any host.
    """
    if not host_header:
        return False
    host, _ = split_host_port(host_header)
    if not host:
        return False
    if is_loopback_host(host):
        return True
    for pattern in extra_hosts:
        if pattern == "*" or host == pattern:
            return True
        if pattern.startswith(".") and (host.endswith(pattern) or host == pattern[1:]):
            return True
    return False


def origin_allowed(origin: str, host_header: Optional[str], base_url: Optional[str]) -> bool:
    """True when an ``Origin`` header refers to this server.

    The origin must match the request's ``Host`` header, or the public
    ``CT_BASE_URL`` for servers behind a proxy that rewrites ``Host``.
    """
    parts = urlsplit(origin.strip())
    if parts.scheme not in _DEFAULT_PORTS or not parts.hostname:
        return False
    try:
        origin_port = parts.port
    except ValueError:
        return False
    origin_host = parts.hostname.rstrip(".").lower()
    if base_url:
        base = urlsplit(base_url)
        same_port = (base.port or _DEFAULT_PORTS.get(base.scheme)) == (origin_port or _DEFAULT_PORTS[parts.scheme])
        if base.scheme == parts.scheme and (base.hostname or "").lower() == origin_host and same_port:
            return True
    if not host_header:
        return False
    host, port = split_host_port(host_header)
    if host != origin_host:
        return False
    if port is None:
        return origin_port is None
    return port == str(origin_port or _DEFAULT_PORTS[parts.scheme])
