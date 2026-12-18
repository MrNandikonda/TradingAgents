"""Process configuration, read from ``CT_*`` environment variables.

A :class:`Config` is valid by construction: it refuses to describe a server
that would listen beyond this machine without a password, unless the operator
explicitly accepted that with ``CT_ALLOW_NO_AUTH=1``.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple
from urllib.parse import urlsplit

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_MAX_CONCURRENT_RUNS = 2
MAX_CONCURRENT_RUNS_LIMIT = 16
LOG_LEVELS = ("debug", "info", "warning", "error", "critical")

_TRUE = ("1", "true", "yes", "on")
_FALSE = ("0", "false", "no", "off", "")


class ConfigError(ValueError):
    """The environment describes a configuration the server will not start with."""


def is_loopback_host(host: str) -> bool:
    """True for names and addresses that only this machine can reach."""
    name = host.strip().strip("[]").rstrip(".").lower()
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def default_data_dir() -> Path:
    return Path.home() / ".counterthesis"


@dataclass(frozen=True)
class Config:
    data_dir: Path = field(default_factory=default_data_dir)
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    password: Optional[str] = None
    allow_no_auth: bool = False
    allowed_hosts: Tuple[str, ...] = ()
    base_url: Optional[str] = None
    max_concurrent_runs: int = DEFAULT_MAX_CONCURRENT_RUNS
    demo_speed: float = 1.0
    log_level: str = "info"
    allow_private_webhooks: bool = False
    checkout_pro_url: Optional[str] = None
    checkout_team_url: Optional[str] = None
    pricing_url: Optional[str] = None
    support_url: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser())
        object.__setattr__(self, "password", self.password or None)
        object.__setattr__(self, "allowed_hosts", tuple(_clean_host(h) for h in self.allowed_hosts if h.strip()))
        if not 0 <= self.port <= 65535:
            raise ConfigError("CT_PORT must be a port number between 0 and 65535.")
        if not 1 <= self.max_concurrent_runs <= MAX_CONCURRENT_RUNS_LIMIT:
            raise ConfigError(
                f"CT_MAX_CONCURRENT_RUNS must be between 1 and {MAX_CONCURRENT_RUNS_LIMIT}."
            )
        if self.demo_speed < 0:
            raise ConfigError("CT_DEMO_SPEED must be zero or a positive number.")
        if self.log_level not in LOG_LEVELS:
            raise ConfigError(f"CT_LOG_LEVEL must be one of: {', '.join(LOG_LEVELS)}.")
        if not self.is_loopback and not self.password and not self.allow_no_auth:
            raise ConfigError(
                f"Refusing to listen on {self.host or 'all interfaces'} without a password: "
                "anyone who can reach this address could use your API keys. "
                "Set CT_PASSWORD to a long passphrase to require sign-in, "
                "or set CT_ALLOW_NO_AUTH=1 if another layer (a VPN, or a reverse proxy with its own login) "
                "already protects this server. To keep it private to this machine, use CT_HOST=127.0.0.1."
            )

    @property
    def is_loopback(self) -> bool:
        return is_loopback_host(self.host)

    @property
    def auth_required(self) -> bool:
        return self.password is not None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "counterthesis.db"

    @property
    def engine_dir(self) -> Path:
        """Writable directory handed to the engine (caches, logs, memory log)."""
        return self.data_dir / "engine"

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None, **overrides: Any) -> "Config":
        """Build a config from ``CT_*`` variables.

        ``overrides`` (for example command-line options) win over the
        environment; an override of ``None`` means "not given".
        """
        env = os.environ if env is None else env
        values: dict = {
            "data_dir": _path(env, "CT_DATA_DIR"),
            "host": _text(env, "CT_HOST"),
            "port": _integer(env, "CT_PORT"),
            "password": _text(env, "CT_PASSWORD", strip=False),
            "allow_no_auth": _boolean(env, "CT_ALLOW_NO_AUTH"),
            "allowed_hosts": _host_list(env, "CT_ALLOWED_HOSTS"),
            "base_url": _url(env, "CT_BASE_URL"),
            "max_concurrent_runs": _integer(env, "CT_MAX_CONCURRENT_RUNS"),
            "demo_speed": _number(env, "CT_DEMO_SPEED"),
            "log_level": _lower(env, "CT_LOG_LEVEL"),
            "allow_private_webhooks": _boolean(env, "CT_ALLOW_PRIVATE_WEBHOOKS"),
            "checkout_pro_url": _url(env, "CT_CHECKOUT_PRO_URL"),
            "checkout_team_url": _url(env, "CT_CHECKOUT_TEAM_URL"),
            "pricing_url": _url(env, "CT_PRICING_URL"),
            "support_url": _url(env, "CT_SUPPORT_URL"),
        }
        values.update({key: value for key, value in overrides.items() if value is not None})
        return cls(**{key: value for key, value in values.items() if value is not None})


def _raw(env: Mapping[str, str], name: str) -> Optional[str]:
    value = env.get(name)
    return value if value is not None and value.strip() != "" else None


def _text(env: Mapping[str, str], name: str, *, strip: bool = True) -> Optional[str]:
    value = _raw(env, name)
    if value is None:
        return None
    return value.strip() if strip else value


def _lower(env: Mapping[str, str], name: str) -> Optional[str]:
    value = _text(env, name)
    return value.lower() if value is not None else None


def _path(env: Mapping[str, str], name: str) -> Optional[Path]:
    value = _text(env, name)
    return Path(value).expanduser() if value is not None else None


def _integer(env: Mapping[str, str], name: str) -> Optional[int]:
    value = _text(env, name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {value!r}.") from None


def _number(env: Mapping[str, str], name: str) -> Optional[float]:
    value = _text(env, name)
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {value!r}.") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise ConfigError(f"{name} must be a finite number.")
    return number


def _boolean(env: Mapping[str, str], name: str) -> Optional[bool]:
    value = env.get(name)
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in _TRUE:
        return True
    if normalized in _FALSE:
        return False
    raise ConfigError(f"{name} must be 1 or 0 (also accepted: true/false, yes/no, on/off).")


def _host_list(env: Mapping[str, str], name: str) -> Optional[Tuple[str, ...]]:
    value = _text(env, name)
    if value is None:
        return None
    return tuple(part for part in (item.strip() for item in value.split(",")) if part)


def _url(env: Mapping[str, str], name: str) -> Optional[str]:
    value = _text(env, name)
    if value is None:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(f"{name} must be an http:// or https:// URL.")
    return value.rstrip("/") if name == "CT_BASE_URL" else value


def _clean_host(value: str) -> str:
    """Normalise an allowed-host entry to a bare lower-case host name."""
    host = value.strip().lower()
    if host == "*":
        return host
    if "://" in host:
        host = urlsplit(host).hostname or ""
    elif host.startswith("["):
        host = host[1 : host.find("]")] if "]" in host else host.strip("[]")
    elif host.count(":") == 1:
        host = host.split(":", 1)[0]
    return host.rstrip(".")
